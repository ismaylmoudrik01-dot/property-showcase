import json
import os
import stat
import subprocess
import zipfile

import cv2
import pytest

from showcase.analyze import analyze
from showcase.providers import LocalEnhancer, get_provider
from showcase.qc import compare
from showcase.samples import degrade, synthetic_room, write_samples
from showcase.studio import AuthorizationError, Studio


@pytest.fixture
def studio(tmp_path):
    st = Studio(tmp_path / "data")
    st.add_property("P001", client="Agencia Prueba")
    return st


@pytest.fixture
def photos(tmp_path):
    return write_samples(tmp_path / "in", n=3)


def test_import_requires_authorization(studio, photos):
    with pytest.raises(AuthorizationError):
        studio.import_photos("P001", photos[0].parent)


def test_import_keeps_originals_read_only_and_deduplicates(studio, photos):
    studio.authorize("P001", "Propietario", "email 2026-12-09")
    ids = studio.import_photos("P001", photos[0].parent)
    assert len(ids) == 3
    assert studio.import_photos("P001", photos[0].parent) == []
    for r in studio.assets("P001", "original"):
        assert not os.stat(r["path"]).st_mode & stat.S_IWUSR


def test_analysis_detects_defects():
    photo = degrade(synthetic_room(1), tilt_deg=2.0)
    a = analyze(photo)
    assert "dominante de color" in a.defects
    assert "verticales inclinadas" in a.defects
    assert 1.5 < a.tilt_deg < 2.5


def test_enhancement_improves_score_and_passes_qc():
    photo = degrade(synthetic_room(2), tilt_deg=-1.5)
    before = analyze(photo)
    res = LocalEnhancer().enhance(photo, before)
    after = analyze(res.image)
    assert after.score > before.score
    assert after.color_cast < before.color_cast
    assert abs(after.tilt_deg) < 0.5
    qc, _ = compare(photo, res.image, res.rotation_deg)
    assert qc.passed, qc.reason


def test_qc_flags_removed_window():
    photo = degrade(synthetic_room(3), tilt_deg=0)
    res = LocalEnhancer().enhance(photo, analyze(photo))
    tampered = res.image.copy()
    h, w = tampered.shape[:2]
    wall = tuple(int(x) for x in tampered[int(h * 0.3), int(w * 0.5)])
    cv2.rectangle(tampered, (int(w * 0.10), int(h * 0.13)), (int(w * 0.36), int(h * 0.57)), wall, -1)
    qc, _ = compare(photo, tampered, res.rotation_deg)
    assert not qc.passed


def test_paid_provider_is_disabled():
    with pytest.raises(PermissionError):
        get_provider("fal-nano-banana-pro").enhance(None, None)


def test_full_pack(studio, photos):
    studio.authorize("P001", "Propietario", "email 2026-12-09")
    studio.import_photos("P001", photos[0].parent)
    results = studio.process("P001")
    assert len(results) == 3 and all(r["qc_passed"] for r in results)
    for r in results:
        studio.set_status(r["asset_id"], "approved")
    video = studio.make_video("P001", seconds=2.0)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True)
    assert 4.0 < float(probe.stdout) < 6.5
    studio.log_review("P001", 12)
    zip_path = studio.export("P001")
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        manifest = json.loads(z.read("manifest.json"))
    assert sum(n.startswith("portal/") for n in names) == 3
    assert sum(n.startswith("originales/") for n in names) == 3
    assert any(n.startswith("video/") for n in names)
    assert len(manifest["fotos"]) == 3
    report = studio.cost_report("P001")
    assert report["coste_api_eur"] == 0
    assert report["coste_mano_obra_eur"] == 4.0


def test_demo_and_purge(studio, photos):
    studio.authorize("P001", "Gestor BV", "email: acepta prueba gratis")
    studio.import_photos("P001", photos[0].parent)
    studio.process("P001")
    demos = studio.demo("P001")
    assert len(demos) == 3
    img = cv2.imread(str(demos[0]))
    assert img.shape[1] == 1600
    assert studio.purge("P001") > 0
    assert not studio.pdir("P001").exists()
    assert studio.assets("P001") == []
    assert studio.is_authorized(studio.property_id("P001"))
