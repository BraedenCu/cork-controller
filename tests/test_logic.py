import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from config import DEFAULT_BUTTONS, Button, load_voice_lines, parse_buttons  # noqa: E402
from cooldown import Cooldown  # noqa: E402
from speaker import find_by_name, parse_devices  # noqa: E402


def test_parse_buttons():
    assert parse_buttons("water:17, food:27,") == [Button("water", 17), Button("food", 27)]


@pytest.mark.parametrize("bad", ["water", "water:x", ":17", "a:17,b:17"])
def test_parse_buttons_rejects(bad):
    with pytest.raises(ValueError):
        parse_buttons(bad)


def test_cooldown():
    t = [0.0]
    c = Cooldown(3, clock=lambda: t[0])
    assert c.allow("water")
    assert c.allow("food")
    t[0] = 2.9
    assert not c.allow("water")
    t[0] = 3.0
    assert c.allow("water")


def test_find_speaker_by_name():
    out = "Device 5F:9A:72:58:8C:B5 5F-9A-72-58-8C-B5\nDevice AA:BB:CC:DD:EE:FF JBL Flip 6\n"
    devices = parse_devices(out)
    assert find_by_name(devices, "jbl") == "AA:BB:CC:DD:EE:FF"
    assert find_by_name(devices, "sonos") is None


def test_dog_detector_finds_dog_in_grayscale():
    """Needs the model files; run with MODEL_DIR=<dir with model + dog.jpg>."""
    import os
    model_dir = os.environ.get("MODEL_DIR")
    if not model_dir:
        pytest.skip("MODEL_DIR not set")
    cv2 = pytest.importorskip("cv2")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "camera"))
    from detect import DogDetector
    gray = cv2.imread(os.path.join(model_dir, "dog.jpg"), cv2.IMREAD_GRAYSCALE)
    dogs = DogDetector(model_dir).detect(gray)
    assert len(dogs) == 1 and dogs[0][0] > 0.5


ROOT = Path(__file__).resolve().parent.parent


def test_voice_lines_numbered_with_files():
    """voice_lines.json is the master list: ids 1..N, each with a recording and a clip."""
    lines = load_voice_lines(ROOT / "voice_lines.json")
    for v in lines:
        assert (ROOT / "recordings" / f"{v.id}.mp4").exists(), f"missing recordings/{v.id}.mp4 ({v.name})"
        assert (ROOT / "sounds" / f"{v.id}.wav").exists(), f"missing sounds/{v.id}.wav ({v.name})"
    n = len(lines)
    extra = [f.name for d, ext in (("recordings", "mp4"), ("sounds", "wav"))
             for f in (ROOT / d).glob(f"*.{ext}") if not (f.stem.isdigit() and 1 <= int(f.stem) <= n)]
    assert not extra, f"files not in voice_lines.json: {extra}"
    names = {v.name for v in lines}
    assert {b.name for b in parse_buttons(DEFAULT_BUTTONS)} <= names
    assert "hello" in names


def test_voice_lines_reject_gaps(tmp_path):
    f = tmp_path / "v.json"
    f.write_text('[{"id": 1, "name": "a"}, {"id": 3, "name": "b"}]')
    with pytest.raises(ValueError):
        load_voice_lines(f)


def test_camera_script_parses():
    # stream.py needs Aravis to import, so just check it compiles (e.g. no non-ASCII in bytes literals)
    import ast
    ast.parse((Path(__file__).resolve().parent.parent / "camera" / "stream.py").read_text())
