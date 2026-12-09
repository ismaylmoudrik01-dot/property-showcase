"""Análisis automático de defectos visuales de una foto. Solo mide, no modifica."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import cv2
import numpy as np


@dataclass
class Analysis:
    width: int
    height: int
    brightness: float          # mediana de luminancia 0-255
    clipped_shadows: float     # % de píxeles casi negros
    clipped_highlights: float  # % de píxeles quemados
    color_cast: float          # distancia del gris neutro en Lab (0 = neutro)
    sharpness: float           # varianza del laplaciano
    tilt_deg: float            # inclinación media de las verticales (grados)
    score: int = 0             # 0-100, más alto = mejor foto
    defects: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def load(path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"No se puede leer la imagen: {path}")
    return img


def vertical_tilt(img: np.ndarray) -> float:
    """Ángulo medio (grados) de las líneas casi verticales. Positivo = inclinadas a la derecha."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    scale = 1000 / max(gray.shape)
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    edges = cv2.Canny(gray, 50, 150)
    min_len = gray.shape[0] // 6
    lines = cv2.HoughLinesP(edges, 1, np.pi / 360, threshold=60, minLineLength=min_len, maxLineGap=8)
    if lines is None:
        return 0.0
    angles, weights = [], []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        dx, dy = x2 - x1, y2 - y1
        if dy == 0:
            continue
        if dy < 0:
            dx, dy = -dx, -dy
        angle = np.degrees(np.arctan2(dx, dy))  # 0 = vertical perfecta
        if abs(angle) <= 10:
            angles.append(angle)
            weights.append(np.hypot(dx, dy))
    if not angles:
        return 0.0
    return float(np.average(angles, weights=weights))


def analyze(img: np.ndarray) -> Analysis:
    h, w = img.shape[:2]
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    L = lab[:, :, 0].astype(np.float32) * 100 / 255
    a = lab[:, :, 1].astype(np.float32) - 128
    b = lab[:, :, 2].astype(np.float32) - 128
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # Dominante de color medida en tonos medios (evita sombras y cielos quemados)
    mid = (L > 25) & (L < 85)
    cast = float(np.hypot(a[mid].mean(), b[mid].mean())) if mid.any() else 0.0

    res = Analysis(
        width=w,
        height=h,
        brightness=float(np.median(gray)),
        clipped_shadows=float((gray < 8).mean() * 100),
        clipped_highlights=float((gray > 247).mean() * 100),
        color_cast=round(cast, 2),
        sharpness=float(cv2.Laplacian(gray, cv2.CV_64F).var()),
        tilt_deg=round(vertical_tilt(img), 2),
    )

    score = 100
    if res.brightness < 90:
        res.defects.append("subexpuesta")
        score -= min(30, (90 - res.brightness) / 2)
    elif res.brightness > 190:
        res.defects.append("sobreexpuesta")
        score -= min(30, (res.brightness - 190) / 2)
    if res.clipped_highlights > 5:
        res.defects.append("zonas quemadas")
        score -= min(15, res.clipped_highlights)
    if res.clipped_shadows > 5:
        res.defects.append("sombras empastadas")
        score -= min(15, res.clipped_shadows)
    if res.color_cast > 6:
        res.defects.append("dominante de color")
        score -= min(20, res.color_cast)
    if res.sharpness < 60:
        res.defects.append("poco nítida")
        score -= 15
    if abs(res.tilt_deg) > 0.7:
        res.defects.append("verticales inclinadas")
        score -= min(15, abs(res.tilt_deg) * 4)
    if max(w, h) < 1600:
        res.defects.append("resolución baja para portales")
        score -= 10
    res.score = int(max(0, round(score)))
    return res
