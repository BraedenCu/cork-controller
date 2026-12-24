import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from config import Button, parse_buttons  # noqa: E402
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
