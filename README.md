# Property Showcase · MVP local de producción

Pipeline local para mejorar fotos inmobiliarias y preparar packs de entrega sin
depender de APIs de pago. Conserva siempre los originales, exige autorización
de uso antes de procesar y no añade ni elimina elementos de las fotos.

Plan de negocio y decisiones: ver [ROADMAP.md](ROADMAP.md).

## Qué hace

1. **Importa** fotos solo si el inmueble tiene autorización registrada. Los originales quedan en solo lectura con su hash SHA-256.
2. **Analiza** cada foto: exposición, zonas quemadas, dominante de color, nitidez, inclinación de verticales y resolución (puntuación 0–100).
3. **Corrige** de forma determinista con OpenCV: balance de blancos, exposición, contraste local, enderezado (máx. 5°) y nitidez suave.
4. **Control de calidad**: compara la estructura de original y editada y marca las zonas con cambios (p. ej. una ventana borrada). Es orientativo: la aprobación final es manual.
5. **Vídeo** 16:9 y 9:16 con movimiento de cámara sobre las fotos aprobadas (FFmpeg). No genera contenido nuevo.
6. **Entrega**: ZIP con formatos portal (1920 px), Airbnb (2400 px), redes 4:5, originales, vídeos y `manifest.json` con las operaciones aplicadas.
7. **Costes**: cada paso registra tiempo y coste de API; los minutos de revisión humana se anotan aparte.

## Instalación

Requisitos: Python 3.11+ y FFmpeg en el PATH.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # opcional
```

En Windows, FFmpeg se instala con `winget install Gyan.FFmpeg`.

## Uso

```bash
python -m showcase add-property P001 --client "Agencia X" --address "C/ Mayor 1"
python -m showcase authorize P001 --by "Ana López (Agencia X)" --evidence "email 2026-12-09" --scope edicion+portfolio
python -m showcase import P001 ruta/a/fotos
python -m showcase process P001
python -m showcase review P001          # abre http://127.0.0.1:8765 para comparar y aprobar
python -m showcase video P001 --format 16x9
python -m showcase video P001 --format 9x16
python -m showcase log-review P001 25    # minutos de revisión humana
python -m showcase export P001
python -m showcase cost P001
python -m showcase demo P001 11 12 13    # demo privada con marca de agua (máx. 4 fotos)
python -m showcase purge P001 --yes      # borra las fotos si el cliente no sigue adelante
```

Para probar sin fotos reales: `python -m showcase samples carpeta_prueba` genera estancias sintéticas.
Sirven para probar el código, no como muestra de calidad ni para el portfolio.

## Proveedores

`showcase/providers.py` define una interfaz común. Hoy solo está activo `local-opencv`.
`fal-nano-banana-pro` está registrado pero desactivado: lanza un error hasta que se autorice el gasto
y se ponga la clave en `.env`. Cualquier proveedor generativo debe marcar `generative=True`, lo que
obliga a etiquetar el resultado en la entrega.

## Tests

```bash
python -m pytest -q
```

## Datos

Todo se guarda en `SHOWCASE_DATA_DIR` (por defecto `./data`, excluido de git): `showcase.sqlite3`
y una carpeta por inmueble con `originales/`, `editadas/`, `qc/`, `video/` y `entrega/`.
