"""Línea de comandos: python -m showcase <comando>."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .samples import write_samples
from .studio import AuthorizationError, Studio


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="showcase", description="MVP local de producción de media inmobiliaria")
    p.add_argument("--data", type=Path, help="Directorio de datos (por defecto SHOWCASE_DATA_DIR o ./data)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("add-property", help="Registrar un inmueble")
    s.add_argument("code"); s.add_argument("--client", required=True); s.add_argument("--address", default="")

    s = sub.add_parser("authorize", help="Registrar la autorización de uso de las fotos")
    s.add_argument("code"); s.add_argument("--by", required=True, help="Quién autoriza")
    s.add_argument("--evidence", required=True, help="Referencia: email, contrato, formulario...")
    s.add_argument("--scope", default="edicion", help="edicion | edicion+portfolio")

    s = sub.add_parser("import", help="Importar fotos (exige autorización)")
    s.add_argument("code"); s.add_argument("src", type=Path)

    s = sub.add_parser("process", help="Analizar, corregir y pasar el control de calidad")
    s.add_argument("code"); s.add_argument("--provider", default="local-opencv")

    s = sub.add_parser("review", help="Abrir la galería local de revisión")
    s.add_argument("code"); s.add_argument("--port", type=int, default=8765)

    s = sub.add_parser("approve", help="Aprobar fotos por id (o 'all-passed')")
    s.add_argument("code"); s.add_argument("ids", nargs="+")

    s = sub.add_parser("reject", help="Rechazar fotos por id")
    s.add_argument("code"); s.add_argument("ids", nargs="+", type=int)

    s = sub.add_parser("video", help="Montar el vídeo con las fotos aprobadas")
    s.add_argument("code"); s.add_argument("--format", default="16x9", choices=["16x9", "9x16"])
    s.add_argument("--seconds", type=float, default=4.0)

    s = sub.add_parser("log-review", help="Anotar minutos de revisión humana")
    s.add_argument("code"); s.add_argument("minutes", type=float); s.add_argument("--note", default="")

    s = sub.add_parser("export", help="Generar el pack de entrega (ZIP)")
    s.add_argument("code")

    s = sub.add_parser("demo", help="Demo privada: 3-4 antes/después con marca de agua")
    s.add_argument("code"); s.add_argument("ids", nargs="*", type=int)

    s = sub.add_parser("purge", help="Borrar las fotos del inmueble (p. ej. si no hay interés)")
    s.add_argument("code"); s.add_argument("--yes", action="store_true", help="Confirmar el borrado")

    s = sub.add_parser("cost", help="Informe de coste del inmueble")
    s.add_argument("code")

    s = sub.add_parser("samples", help="Generar fotos sintéticas de prueba")
    s.add_argument("dest", type=Path); s.add_argument("-n", type=int, default=10)

    a = p.parse_args(argv)
    if a.cmd == "samples":
        for path in write_samples(a.dest, a.n):
            print(path)
        return 0

    st = Studio(a.data)
    try:
        if a.cmd == "add-property":
            print(st.add_property(a.code, a.client, a.address))
        elif a.cmd == "authorize":
            print(st.authorize(a.code, a.by, a.evidence, a.scope))
        elif a.cmd == "import":
            print(f"{len(st.import_photos(a.code, a.src))} fotos importadas")
        elif a.cmd == "process":
            for r in st.process(a.code, a.provider):
                flag = "OK " if r["qc_passed"] else "REVISAR"
                print(f"[{r['asset_id']:>4}] {flag} {r['file']}: {r['score_before']} -> {r['score_after']} {r['qc_reason']}")
        elif a.cmd == "review":
            from .review import serve
            serve(st, a.code, a.port)
        elif a.cmd == "approve":
            if a.ids == ["all-passed"]:
                ids = [r["id"] for r in st.assets(a.code, "edited") if json.loads(r["meta"])["qc"]["passed"]]
            else:
                ids = [int(i) for i in a.ids]
            for i in ids:
                st.set_status(i, "approved")
            print(f"{len(ids)} aprobadas")
        elif a.cmd == "reject":
            for i in a.ids:
                st.set_status(i, "rejected")
        elif a.cmd == "video":
            print(st.make_video(a.code, a.format, a.seconds))
        elif a.cmd == "log-review":
            st.log_review(a.code, a.minutes, a.note)
        elif a.cmd == "export":
            print(st.export(a.code))
        elif a.cmd == "demo":
            for path in st.demo(a.code, a.ids or None):
                print(path)
        elif a.cmd == "purge":
            if not a.yes:
                print("Añade --yes para confirmar el borrado", file=sys.stderr)
                return 1
            print(f"{st.purge(a.code)} archivos borrados")
        elif a.cmd == "cost":
            print(json.dumps(st.cost_report(a.code), ensure_ascii=False, indent=2))
    except (AuthorizationError, KeyError, ValueError, PermissionError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
