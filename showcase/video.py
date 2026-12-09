"""Vídeo promocional con movimiento de cámara sobre fotos reales (FFmpeg).

No genera contenido nuevo: solo acerca y desplaza el encuadre sobre cada
fotografía aprobada y encadena las tomas con fundidos.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

FORMATS = {
    "16x9": (1920, 1080),
    "9x16": (1080, 1920),
}


def _clip_filter(index: int, w: int, h: int, seconds: float, fps: int) -> str:
    frames = int(seconds * fps)
    # Alterna acercamiento y alejamiento con un ligero barrido lateral
    if index % 2 == 0:
        zoom = "min(1+0.0009*on,1.12)"
        x = "iw/2-(iw/zoom/2)+on*0.15"
    else:
        zoom = "max(1.12-0.0009*on,1.0)"
        x = "iw/2-(iw/zoom/2)-on*0.15"
    y = "ih/2-(ih/zoom/2)"
    # Escala grande previa para evitar temblor en zoompan, recorte al formato
    return (
        f"[{index}:v]scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,"
        f"crop={w * 2}:{h * 2},"
        f"zoompan=z='{zoom}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={fps},"
        f"setsar=1,format=yuv420p[v{index}]"
    )


def build_video(images: list[Path], out: Path, fmt: str = "16x9", seconds: float = 4.0,
                fade: float = 0.6, fps: int = 30) -> Path:
    if not images:
        raise ValueError("No hay fotos aprobadas para montar el vídeo")
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("FFmpeg no está instalado")
    w, h = FORMATS[fmt]
    out.parent.mkdir(parents=True, exist_ok=True)

    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for img in images:
        cmd += ["-i", str(img)]  # un solo fotograma: zoompan genera la toma

    parts = [_clip_filter(i, w, h, seconds, fps) for i in range(len(images))]
    last = "v0"
    offset = seconds - fade
    for i in range(1, len(images)):
        label = f"x{i}"
        parts.append(f"[{last}][v{i}]xfade=transition=fade:duration={fade}:offset={offset:.2f}[{label}]")
        last = label
        offset += seconds - fade
    cmd += ["-filter_complex", ";".join(parts), "-map", f"[{last}]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out
