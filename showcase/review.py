"""Galería local de revisión: antes/después, QC y aprobar/rechazar.

Servidor mínimo de la biblioteca estándar, solo en 127.0.0.1. Sirve únicamente
archivos registrados en la base de datos.
"""
from __future__ import annotations

import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .studio import Studio

PAGE = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Revisión · {code}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:24px;background:#f6f6f4;color:#222}}
h1{{font-size:20px}} .card{{background:#fff;border-radius:10px;padding:16px;margin:0 0 24px;box-shadow:0 1px 3px #0001}}
.ba{{position:relative;max-width:1000px}} .ba img{{width:100%;display:block}}
.ba .after{{position:absolute;inset:0;clip-path:inset(0 0 0 50%)}}
.ba input{{width:100%}} .tag{{display:inline-block;padding:2px 8px;border-radius:6px;font-size:12px;margin-right:6px}}
.ok{{background:#dff3e4}} .ko{{background:#fbe0e0}} .pend{{background:#eee}}
button{{padding:6px 14px;margin-right:8px;border-radius:6px;border:1px solid #888;cursor:pointer}}
small{{color:#666}} details{{margin-top:8px}}
</style></head><body>
<h1>Revisión del inmueble {code}</h1>
<p><small>Desliza para comparar original (izquierda) y editada (derecha). El control automático es orientativo: revisa siempre ventanas, puertas y distribución.</small></p>
{cards}
<script>
document.querySelectorAll('.ba input').forEach(r=>r.addEventListener('input',e=>{{
  e.target.parentNode.querySelector('.after').style.clipPath=`inset(0 0 0 ${{e.target.value}}%)`;}}));
async function setStatus(id,status){{
  const r=await fetch('/api/status',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{id,status}})}});
  if(r.ok){{document.getElementById('st'+id).textContent=status==='approved'?'Aprobada':'Rechazada';}}
}}
</script></body></html>"""

CARD = """<div class="card"><b>{name}</b>
<span class="tag {qc_cls}">QC automático: {qc_txt}</span>
<span class="tag pend" id="st{id}">{status}</span>
<span class="tag pend">Puntuación {sb} → {sa}</span>
<div class="ba"><img src="/file?id={orig_id}" alt="original"><img class="after" src="/file?id={id}" alt="editada">
<input type="range" min="0" max="100" value="50"></div>
<p><button onclick="setStatus({id},'approved')">Aprobar</button>
<button onclick="setStatus({id},'rejected')">Rechazar</button></p>
<details><summary>Detalle</summary><p><small>Defectos detectados: {defects}<br>Operaciones: {ops}<br>{qc_reason}</small></p>
<img src="/file?id={id}&qc=1" style="max-width:500px" alt="mapa QC"></details></div>"""

STATUS = {"approved": "Aprobada", "rejected": "Rechazada", "pending": "Pendiente"}


def render(studio: Studio, code: str) -> str:
    cards = []
    for r in studio.assets(code, "edited"):
        meta = json.loads(r["meta"])
        qc = meta["qc"]
        cards.append(CARD.format(
            name=html.escape(Path(r["path"]).name), id=r["id"], orig_id=r["parent_id"],
            qc_cls="ok" if qc["passed"] else "ko",
            qc_txt="sin cambios estructurales" if qc["passed"] else "REVISAR",
            status=STATUS[r["status"]],
            sb=meta["analysis_before"]["score"], sa=meta["analysis_after"]["score"],
            defects=html.escape(", ".join(meta["analysis_before"]["defects"]) or "ninguno"),
            ops=html.escape(", ".join(o["op"] for o in meta["operations"])),
            qc_reason=html.escape(qc["reason"]),
        ))
    return PAGE.format(code=html.escape(code), cards="\n".join(cards) or "<p>No hay fotos procesadas.</p>")


def serve(studio: Studio, code: str, port: int = 8765) -> None:
    pid = studio.property_id(code)

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body: bytes, ctype: str, code_: int = 200):
            self.send_response(code_)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                return self._send(render(studio, code).encode(), "text/html; charset=utf-8")
            if url.path == "/file":
                q = parse_qs(url.query)
                try:
                    aid = int(q.get("id", ["0"])[0])
                except ValueError:
                    return self._send(b"bad id", "text/plain", 400)
                row = studio.conn.execute("SELECT path FROM assets WHERE id=? AND property_id=?",
                                          (aid, pid)).fetchone()
                if not row:
                    return self._send(b"not found", "text/plain", 404)
                path = Path(row["path"])
                if "qc" in q:
                    path = path.parent.parent / "qc" / f"{path.stem}_qc.jpg"
                if not path.exists():
                    return self._send(b"not found", "text/plain", 404)
                ctype = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
                return self._send(path.read_bytes(), ctype)
            self._send(b"not found", "text/plain", 404)

        def do_POST(self):
            if self.path != "/api/status":
                return self._send(b"not found", "text/plain", 404)
            length = int(self.headers.get("Content-Length", 0))
            try:
                data = json.loads(self.rfile.read(length))
                aid, status = int(data["id"]), data["status"]
                row = studio.conn.execute("SELECT 1 FROM assets WHERE id=? AND property_id=? AND kind='edited'",
                                          (aid, pid)).fetchone()
                if not row:
                    raise KeyError(aid)
                studio.set_status(aid, status)
            except (ValueError, KeyError, TypeError):
                return self._send(b"bad request", "text/plain", 400)
            self._send(b'{"ok":true}', "application/json")

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Galería de revisión en http://127.0.0.1:{port}  (Ctrl+C para salir)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
