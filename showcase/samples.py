"""Genera estancias sintéticas para pruebas (sin derechos de terceros).

Sirven para probar el pipeline y el control de calidad; no son material de
portfolio. Para demos comerciales hay que usar fotos reales autorizadas.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def synthetic_room(seed: int = 0, size: tuple[int, int] = (2000, 1333)) -> np.ndarray:
    rng = np.random.default_rng(seed)
    w, h = size
    img = np.zeros((h, w, 3), np.uint8)
    horizon = int(h * 0.68)
    wall = np.array([200, 205, 210]) - rng.integers(0, 30, 3)
    img[:horizon] = wall
    img[horizon:] = (90, 120, 150)  # suelo de madera (BGR)
    for y in range(horizon, h, 18):     # tablas del suelo
        cv2.line(img, (0, y), (w, y), (70, 95, 120), 2)
    # Ventana con marco y vista luminosa
    wx, wy, ww, wh = int(w * 0.12), int(h * 0.15), int(w * 0.22), int(h * 0.40)
    cv2.rectangle(img, (wx, wy), (wx + ww, wy + wh), (235, 225, 200), -1)
    cv2.rectangle(img, (wx, wy), (wx + ww, wy + wh), (60, 60, 60), 10)
    cv2.line(img, (wx + ww // 2, wy), (wx + ww // 2, wy + wh), (60, 60, 60), 8)
    # Puerta
    dx = int(w * 0.72)
    cv2.rectangle(img, (dx, int(h * 0.22)), (dx + int(w * 0.13), horizon), (60, 90, 130), -1)
    cv2.circle(img, (dx + int(w * 0.11), int(h * 0.47)), 10, (40, 180, 220), -1)
    # Sofá y cuadro
    cv2.rectangle(img, (int(w * 0.38), int(h * 0.55)), (int(w * 0.64), int(h * 0.75)), (110, 80, 60), -1)
    cv2.rectangle(img, (int(w * 0.43), int(h * 0.22)), (int(w * 0.58), int(h * 0.40)), (50, 120, 70), -1)
    # Textura y ruido para que parezca una foto
    noise = rng.normal(0, 6, img.shape)
    return np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def degrade(img: np.ndarray, tilt_deg: float = 2.0, gamma: float = 1.8,
            cast_bgr: tuple[float, float, float] = (0.85, 1.0, 1.15)) -> np.ndarray:
    """Simula una foto de móvil: oscura, con dominante cálida e inclinada."""
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), tilt_deg, 1.0)
    out = cv2.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REFLECT)
    out = np.clip(out.astype(np.float32) * np.array(cast_bgr), 0, 255)
    out = ((out / 255) ** gamma) * 255
    return out.astype(np.uint8)


def write_samples(dest: Path, n: int = 10) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(n):
        room = synthetic_room(seed=i)
        photo = degrade(room, tilt_deg=(-1) ** i * (0.8 + 0.3 * (i % 4)), gamma=1.4 + 0.1 * (i % 5))
        p = dest / f"estancia_{i + 1:02d}.jpg"
        cv2.imwrite(str(p), photo, [cv2.IMWRITE_JPEG_QUALITY, 92])
        paths.append(p)
    return paths
