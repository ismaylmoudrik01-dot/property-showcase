"""Proveedores de mejora intercambiables.

Cada proveedor recibe una imagen BGR y devuelve la imagen editada, la lista de
operaciones aplicadas y la transformación geométrica usada (para que el control
de calidad compare lo comparable). Los proveedores de pago se registran aquí
desactivados y solo se activan con autorización expresa y clave en .env.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .analyze import Analysis


@dataclass
class EnhanceResult:
    image: np.ndarray
    operations: list[dict] = field(default_factory=list)
    rotation_deg: float = 0.0     # rotación aplicada (geometría conocida)
    api_cost_eur: float = 0.0
    generative: bool = False      # True si el proveedor puede inventar contenido (exige etiqueta)


class Enhancer:
    name = "base"
    paid = False

    def enhance(self, img: np.ndarray, analysis: Analysis) -> EnhanceResult:  # pragma: no cover
        raise NotImplementedError


class LocalEnhancer(Enhancer):
    """Corrección determinista con OpenCV. No añade ni elimina elementos."""

    name = "local-opencv"

    def __init__(self, max_rotation_deg: float = 5.0):
        self.max_rotation_deg = max_rotation_deg

    @staticmethod
    def white_balance(img: np.ndarray, strength: float = 0.6) -> np.ndarray:
        """Neutraliza la dominante desplazando a/b de Lab hacia 0 en tonos medios."""
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
        L = lab[:, :, 0] * 100 / 255
        mid = (L > 25) & (L < 85)
        if not mid.any():
            return img
        for ch in (1, 2):
            offset = lab[:, :, ch][mid].mean() - 128
            lab[:, :, ch] -= offset * strength
        return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)

    @staticmethod
    def exposure(img: np.ndarray, low: float = 105, high: float = 175) -> tuple[np.ndarray, float]:
        """Gamma solo si la mediana de luminancia está fuera del rango correcto."""
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        med = float(np.clip(np.median(gray), 5, 250))
        if low <= med <= high:
            return img, 1.0
        target = low + 20 if med < low else high - 15
        gamma = float(np.clip(np.log(target / 255) / np.log(med / 255), 0.5, 2.0))
        lut = np.array([((i / 255) ** gamma) * 255 for i in range(256)], dtype=np.uint8)
        return cv2.LUT(img, lut), gamma

    @staticmethod
    def local_contrast(img: np.ndarray, clip: float = 1.3) -> np.ndarray:
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        clahe = cv2.createCLAHE(clipLimit=clip, tileGridSize=(8, 8))
        lab[:, :, 0] = clahe.apply(lab[:, :, 0])
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

    @staticmethod
    def rotate_and_crop(img: np.ndarray, angle_deg: float) -> np.ndarray:
        """Rota para enderezar verticales y recorta el borde vacío manteniendo proporción."""
        h, w = img.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h / 2), -angle_deg, 1.0)
        rotated = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        return crop_after_rotation(rotated, angle_deg)

    @staticmethod
    def sharpen(img: np.ndarray, amount: float = 0.35) -> np.ndarray:
        blur = cv2.GaussianBlur(img, (0, 0), 1.2)
        return cv2.addWeighted(img, 1 + amount, blur, -amount, 0)

    def enhance(self, img: np.ndarray, analysis: Analysis) -> EnhanceResult:
        ops: list[dict] = []
        out = img
        rotation = 0.0
        if analysis.color_cast > 3:
            out = self.white_balance(out)
            ops.append({"op": "balance_blancos", "dominante_inicial": analysis.color_cast})
        out, gamma = self.exposure(out)
        if abs(gamma - 1) > 0.03:
            ops.append({"op": "exposicion", "gamma": round(gamma, 3)})
        out = self.local_contrast(out)
        ops.append({"op": "contraste_local", "clahe_clip": 1.3})
        if 0.4 < abs(analysis.tilt_deg) <= self.max_rotation_deg:
            rotation = analysis.tilt_deg
            out = self.rotate_and_crop(out, rotation)
            ops.append({"op": "enderezar", "grados": round(rotation, 2)})
        if analysis.sharpness < 400:
            out = self.sharpen(out)
            ops.append({"op": "nitidez", "cantidad": 0.35})
        return EnhanceResult(image=out, operations=ops, rotation_deg=rotation)


def crop_after_rotation(img: np.ndarray, angle_deg: float) -> np.ndarray:
    """Recorta el mayor rectángulo centrado de misma proporción sin bordes inventados."""
    h, w = img.shape[:2]
    a = abs(np.radians(angle_deg))
    if a < 1e-6:
        return img
    # factor de escala para que el rectángulo rotado contenga el recorte
    s = 1 / (np.cos(a) + np.sin(a) * max(w / h, h / w))
    cw, ch = int(w * s), int(h * s)
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    crop = img[y0:y0 + ch, x0:x0 + cw]
    return cv2.resize(crop, (w, h), interpolation=cv2.INTER_CUBIC)


class DisabledPaidProvider(Enhancer):
    """Marcador de proveedor de pago. Falla a propósito hasta que se autorice."""

    paid = True

    def __init__(self, name: str, usd_per_image: float):
        self.name = name
        self.usd_per_image = usd_per_image

    def enhance(self, img, analysis):
        raise PermissionError(
            f"El proveedor '{self.name}' es de pago ({self.usd_per_image} $/imagen) y está desactivado. "
            "Requiere autorización expresa y una clave en .env."
        )


PROVIDERS: dict[str, Enhancer] = {
    "local-opencv": LocalEnhancer(),
    "fal-nano-banana-pro": DisabledPaidProvider("fal-nano-banana-pro", 0.15),
}


def get_provider(name: str) -> Enhancer:
    if name not in PROVIDERS:
        raise KeyError(f"Proveedor desconocido: {name}. Disponibles: {', '.join(PROVIDERS)}")
    return PROVIDERS[name]
