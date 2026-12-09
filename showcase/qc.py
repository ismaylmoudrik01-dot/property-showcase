"""Control de calidad: detecta cambios de estructura entre original y editada.

Se aplica al original la misma geometría conocida (rotación y recorte) y se
comparan las estructuras tras normalizar el tono, de modo que los cambios de
luz y color no cuenten y sí cuenten ventanas, puertas o muebles añadidos o
borrados. El resultado automático es orientativo: la aprobación final es manual.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import cv2
import numpy as np
from skimage.metrics import structural_similarity

from .providers import LocalEnhancer

WORK_SIZE = 768
GRID = 12


@dataclass
class QCResult:
    passed: bool
    global_ssim: float
    changed_area_pct: float
    flagged_cells: list[tuple[int, int]] = field(default_factory=list)
    reason: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["flagged_cells"] = [list(c) for c in self.flagged_cells]
        return d


def _normalize(img: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    scale = WORK_SIZE / max(gray.shape)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.equalizeHist(gray)
    return cv2.GaussianBlur(gray, (0, 0), 1.5)


def compare(original: np.ndarray, edited: np.ndarray, rotation_deg: float = 0.0,
            cell_threshold: float = 0.45, max_changed_pct: float = 2.0) -> tuple[QCResult, np.ndarray]:
    """Devuelve el resultado y un mapa de calor (BGR) con las zonas sospechosas."""
    ref = original
    if rotation_deg:
        ref = LocalEnhancer.rotate_and_crop(original, rotation_deg)
    if ref.shape[:2] != edited.shape[:2]:
        ref = cv2.resize(ref, (edited.shape[1], edited.shape[0]), interpolation=cv2.INTER_AREA)

    a, b = _normalize(ref), _normalize(edited)
    score, ssim_map = structural_similarity(a, b, full=True, data_range=255)

    h, w = ssim_map.shape
    flagged = []
    ch, cw = h // GRID, w // GRID
    for gy in range(GRID):
        for gx in range(GRID):
            cell = ssim_map[gy * ch:(gy + 1) * ch, gx * cw:(gx + 1) * cw]
            if cell.size and float(cell.mean()) < cell_threshold:
                flagged.append((gy, gx))
    changed = len(flagged) / (GRID * GRID) * 100
    passed = changed <= max_changed_pct
    reason = "" if passed else f"{len(flagged)} zonas con cambios estructurales ({changed:.1f} % de la imagen)"

    heat = cv2.cvtColor(b, cv2.COLOR_GRAY2BGR)
    for gy, gx in flagged:
        cv2.rectangle(heat, (gx * cw, gy * ch), ((gx + 1) * cw - 1, (gy + 1) * ch - 1), (0, 0, 255), 2)

    return QCResult(passed, round(float(score), 4), round(changed, 2), flagged, reason), heat
