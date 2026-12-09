"""Orquestación del pipeline: importar, analizar, corregir, QC, vídeo y entrega."""
from __future__ import annotations

import hashlib
import json
import shutil
import stat
import time
import zipfile
from pathlib import Path

import cv2

from . import config, db
from .analyze import analyze, load
from .providers import get_provider
from .qc import compare
from .video import build_video

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}

# Formatos de exportación: (lado largo en px, recorte opcional ancho:alto)
EXPORTS = {
    "portal": (1920, None),        # idealista, Fotocasa, web
    "airbnb": (2400, None),        # alta resolución para alquiler vacacional
    "redes_4x5": (1350, (4, 5)),   # Instagram / Facebook
}


class AuthorizationError(Exception):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Studio:
    def __init__(self, root: Path | None = None):
        self.root = (root or config.data_dir()).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.conn = db.connect(self.root / "showcase.sqlite3")

    # ---------- inmuebles y autorizaciones ----------
    def add_property(self, code: str, client: str, address: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO properties(code, client, address, created_at) VALUES (?,?,?,?)",
            (code, client, address, db.now()))
        self.conn.commit()
        return cur.lastrowid

    def property_id(self, code: str) -> int:
        row = self.conn.execute("SELECT id FROM properties WHERE code=?", (code,)).fetchone()
        if not row:
            raise KeyError(f"Inmueble no encontrado: {code}")
        return row["id"]

    def authorize(self, code: str, granted_by: str, evidence: str, scope: str = "edicion") -> int:
        pid = self.property_id(code)
        cur = self.conn.execute(
            "INSERT INTO authorizations(property_id, granted_by, scope, evidence, granted_at) VALUES (?,?,?,?,?)",
            (pid, granted_by, scope, evidence, db.now()))
        self.conn.commit()
        return cur.lastrowid

    def is_authorized(self, pid: int) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM authorizations WHERE property_id=? AND revoked_at IS NULL", (pid,)
        ).fetchone() is not None

    def _require_auth(self, pid: int) -> None:
        if not self.is_authorized(pid):
            raise AuthorizationError(
                "Este inmueble no tiene autorización de uso de fotos registrada. "
                "Usa 'showcase authorize' antes de procesar.")

    def pdir(self, code: str) -> Path:
        return self.root / "properties" / code

    # ---------- registro de trabajos ----------
    def _job(self, pid: int, step: str, provider: str, t0: float, cpu0: float,
             api_cost: float = 0.0, notes: str = "") -> None:
        self.conn.execute(
            "INSERT INTO jobs(property_id, step, provider, started_at, finished_at, seconds, api_cost_eur, notes)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (pid, step, provider, time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t0)), db.now(),
             round(time.time() - t0, 2), api_cost, notes))
        self.conn.commit()

    def _add_asset(self, pid: int, kind: str, path: Path, parent: int | None = None,
                   meta: dict | None = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO assets(property_id, kind, path, sha256, parent_id, meta, created_at) VALUES (?,?,?,?,?,?,?)",
            (pid, kind, str(path), sha256(path), parent, json.dumps(meta or {}, ensure_ascii=False), db.now()))
        self.conn.commit()
        return cur.lastrowid

    def assets(self, code: str, kind: str | None = None):
        pid = self.property_id(code)
        q = "SELECT * FROM assets WHERE property_id=?"
        args: list = [pid]
        if kind:
            q += " AND kind=?"
            args.append(kind)
        return self.conn.execute(q + " ORDER BY id", args).fetchall()

    # ---------- 1. importar ----------
    def import_photos(self, code: str, src: Path) -> list[int]:
        pid = self.property_id(code)
        self._require_auth(pid)
        t0, cpu0 = time.time(), time.process_time()
        dest = self.pdir(code) / "originales"
        dest.mkdir(parents=True, exist_ok=True)
        files = sorted(p for p in Path(src).iterdir() if p.suffix.lower() in IMAGE_EXT)
        if not files:
            raise ValueError(f"No hay imágenes en {src}")
        known = {r["sha256"] for r in self.assets(code, "original")}
        ids = []
        for f in files:
            digest = sha256(f)
            if digest in known:
                continue
            target = dest / f.name
            shutil.copy2(f, target)
            target.chmod(stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)  # originales en solo lectura
            ids.append(self._add_asset(pid, "original", target))
            known.add(digest)
        self._job(pid, "import", "local", t0, cpu0, notes=f"{len(ids)} fotos")
        return ids

    # ---------- 2-4. analizar, corregir y QC ----------
    def process(self, code: str, provider_name: str = "local-opencv") -> list[dict]:
        pid = self.property_id(code)
        self._require_auth(pid)
        provider = get_provider(provider_name)
        out_dir = self.pdir(code) / "editadas"
        qc_dir = self.pdir(code) / "qc"
        out_dir.mkdir(parents=True, exist_ok=True)
        qc_dir.mkdir(parents=True, exist_ok=True)
        done = {r["parent_id"] for r in self.assets(code, "edited")}
        results = []
        for orig in self.assets(code, "original"):
            if orig["id"] in done:
                continue
            t0, cpu0 = time.time(), time.process_time()
            img = load(orig["path"])
            before = analyze(img)
            res = provider.enhance(img, before)
            after = analyze(res.image)
            qc, heat = compare(img, res.image, res.rotation_deg)
            name = Path(orig["path"]).stem
            out = out_dir / f"{name}.jpg"
            cv2.imwrite(str(out), res.image, [cv2.IMWRITE_JPEG_QUALITY, 93])
            cv2.imwrite(str(qc_dir / f"{name}_qc.jpg"), heat, [cv2.IMWRITE_JPEG_QUALITY, 80])
            meta = {
                "provider": provider.name,
                "generative": res.generative,
                "operations": res.operations,
                "analysis_before": before.to_dict(),
                "analysis_after": after.to_dict(),
                "qc": qc.to_dict(),
            }
            aid = self._add_asset(pid, "edited", out, parent=orig["id"], meta=meta)
            self._job(pid, "enhance+qc", provider.name, t0, cpu0, api_cost=res.api_cost_eur,
                      notes=f"asset {aid}")
            results.append({"asset_id": aid, "file": out.name, "score_before": before.score,
                            "score_after": after.score, "qc_passed": qc.passed, "qc_reason": qc.reason})
        return results

    # ---------- revisión manual ----------
    def set_status(self, asset_id: int, status: str) -> None:
        if status not in {"approved", "rejected", "pending"}:
            raise ValueError(status)
        self.conn.execute("UPDATE assets SET status=? WHERE id=?", (status, asset_id))
        self.conn.commit()

    def log_review(self, code: str, minutes: float, note: str = "") -> None:
        self.conn.execute("INSERT INTO reviews(property_id, minutes, note, created_at) VALUES (?,?,?,?)",
                          (self.property_id(code), minutes, note, db.now()))
        self.conn.commit()

    def approved(self, code: str):
        return [r for r in self.assets(code, "edited") if r["status"] == "approved"]

    # ---------- 5. vídeo ----------
    def make_video(self, code: str, fmt: str = "16x9", seconds: float = 4.0) -> Path:
        pid = self.property_id(code)
        self._require_auth(pid)
        imgs = [Path(r["path"]) for r in self.approved(code)]
        t0, cpu0 = time.time(), time.process_time()
        out = build_video(imgs, self.pdir(code) / "video" / f"{code}_{fmt}.mp4", fmt=fmt, seconds=seconds)
        self._add_asset(pid, "video", out, meta={"format": fmt, "source": "fotos aprobadas",
                                                 "generative": False, "clips": len(imgs)})
        self._job(pid, "video", "local-ffmpeg", t0, cpu0, notes=f"{fmt}, {len(imgs)} fotos")
        return out

    # ---------- 6. entrega ----------
    def export(self, code: str) -> Path:
        pid = self.property_id(code)
        self._require_auth(pid)
        approved = self.approved(code)
        if not approved:
            raise ValueError("No hay fotos aprobadas para entregar")
        t0, cpu0 = time.time(), time.process_time()
        out_dir = self.pdir(code) / "entrega"
        if out_dir.exists():
            shutil.rmtree(out_dir)
        manifest = {"inmueble": code, "fecha": db.now(), "fotos": [], "videos": [],
                    "nota": "Se incluyen los originales. Ninguna foto contiene elementos añadidos o eliminados."}
        for r in approved:
            src = Path(r["path"])
            img = load(src)
            meta = json.loads(r["meta"])
            if meta.get("generative"):
                manifest["nota"] = ("Algunas imágenes contienen contenido generado con IA y están "
                                    "etiquetadas. Mantén la etiqueta al publicarlas.")
            for fmt, (long_side, ratio) in EXPORTS.items():
                out = resize_for(img, long_side, ratio)
                p = out_dir / fmt / f"{src.stem}.jpg"
                p.parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(p), out, [cv2.IMWRITE_JPEG_QUALITY, 90])
            orig = self.conn.execute("SELECT path FROM assets WHERE id=?", (r["parent_id"],)).fetchone()
            (out_dir / "originales").mkdir(parents=True, exist_ok=True)
            shutil.copy2(orig["path"], out_dir / "originales" / Path(orig["path"]).name)
            manifest["fotos"].append({"archivo": src.name, "operaciones": meta["operations"]})
        for v in self.assets(code, "video"):
            (out_dir / "video").mkdir(parents=True, exist_ok=True)
            shutil.copy2(v["path"], out_dir / "video" / Path(v["path"]).name)
            manifest["videos"].append(Path(v["path"]).name)
        (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        zip_path = self.pdir(code) / f"{code}_pack.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(out_dir.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(out_dir))
        self.conn.execute("INSERT INTO deliveries(property_id, zip_path, sha256, created_at) VALUES (?,?,?,?)",
                          (pid, str(zip_path), sha256(zip_path), db.now()))
        self.conn.commit()
        self._job(pid, "export", "local", t0, cpu0, notes=zip_path.name)
        return zip_path

    # ---------- demo comercial ----------
    def demo(self, code: str, asset_ids: list[int] | None = None, width: int = 1600,
             label: str = "DEMO - not for publication",
             before_after: tuple[str, str] = ("BEFORE", "AFTER")) -> list[Path]:
        """Antes/después en baja resolución con marca de agua para enseñar en privado."""
        pid = self.property_id(code)
        self._require_auth(pid)
        edited = self.assets(code, "edited")
        if asset_ids:
            edited = [r for r in edited if r["id"] in set(asset_ids)]
        if not edited:
            raise ValueError("No hay fotos procesadas para la demo")
        t0 = time.time()
        out_dir = self.pdir(code) / "demo"
        out_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for r in edited[:4]:
            orig = self.conn.execute("SELECT path FROM assets WHERE id=?", (r["parent_id"],)).fetchone()
            before, after = load(orig["path"]), load(r["path"])
            half = width // 2
            h = int(after.shape[0] * half / after.shape[1])
            pair = cv2.hconcat([cv2.resize(before, (half, h), interpolation=cv2.INTER_AREA),
                                cv2.resize(after, (half, h), interpolation=cv2.INTER_AREA)])
            pair = watermark(pair, label)
            for x, text in ((12, before_after[0]), (half + 12, before_after[1])):
                cv2.putText(pair, text, (x, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 4, cv2.LINE_AA)
                cv2.putText(pair, text, (x, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
            p = out_dir / f"demo_{Path(r['path']).stem}.jpg"
            cv2.imwrite(str(p), pair, [cv2.IMWRITE_JPEG_QUALITY, 75])
            paths.append(p)
        self._job(pid, "demo", "local", t0, 0, notes=f"{len(paths)} imágenes")
        return paths

    # ---------- borrado si no hay interés ----------
    def purge(self, code: str) -> int:
        """Borra fotos y derivados del inmueble. Se conservan el registro de autorización y los trabajos."""
        pid = self.property_id(code)
        folder = self.pdir(code)
        n = 0
        if folder.exists():
            for f in folder.rglob("*"):
                if f.is_file():
                    f.chmod(stat.S_IWRITE | stat.S_IREAD)
                    n += 1
            shutil.rmtree(folder)
        self.conn.execute("DELETE FROM deliveries WHERE property_id=?", (pid,))
        self.conn.execute("UPDATE assets SET parent_id=NULL WHERE property_id=?", (pid,))
        self.conn.execute("DELETE FROM assets WHERE property_id=?", (pid,))
        self.conn.commit()
        self._job(pid, "purge", "local", time.time(), 0, notes=f"{n} archivos borrados")
        return n

    # ---------- costes ----------
    def cost_report(self, code: str) -> dict:
        pid = self.property_id(code)
        jobs = self.conn.execute(
            "SELECT step, provider, COUNT(*) n, ROUND(SUM(seconds), 1) segundos, SUM(api_cost_eur) api "
            "FROM jobs WHERE property_id=? GROUP BY step, provider", (pid,)).fetchall()
        minutes = self.conn.execute("SELECT COALESCE(SUM(minutes),0) m FROM reviews WHERE property_id=?",
                                    (pid,)).fetchone()["m"]
        api = sum(j["api"] or 0 for j in jobs)
        labour = minutes / 60 * config.hourly_rate_eur()
        return {
            "inmueble": code,
            "pasos": [dict(j) for j in jobs],
            "coste_api_eur": round(api, 2),
            "minutos_revision": minutes,
            "coste_mano_obra_eur": round(labour, 2),
            "coste_total_eur": round(api + labour, 2),
        }


def resize_for(img, long_side: int, ratio: tuple[int, int] | None):
    h, w = img.shape[:2]
    if ratio:
        rw, rh = ratio
        if w / h > rw / rh:
            nw = int(h * rw / rh)
            x0 = (w - nw) // 2
            img = img[:, x0:x0 + nw]
        else:
            nh = int(w * rh / rw)
            y0 = (h - nh) // 2
            img = img[y0:y0 + nh]
        h, w = img.shape[:2]
    scale = long_side / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return img


def watermark(img, text: str):
    """Marca de agua diagonal repetida, semitransparente."""
    overlay = img.copy()
    h, w = img.shape[:2]
    step = 260
    for y in range(-h, 2 * h, step):
        for x in range(-w, 2 * w, step * 2):
            cv2.putText(overlay, text, (x + (y // step) * 90, y), cv2.FONT_HERSHEY_SIMPLEX, 1.1,
                        (255, 255, 255), 2, cv2.LINE_AA)
    return cv2.addWeighted(overlay, 0.35, img, 0.65, 0)
