"""Configuration, read from environment variables (set them in the balena dashboard)."""
import json
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BUTTONS = "dukey:17,water:27,food:22,walk:23"


@dataclass(frozen=True)
class Button:
    name: str  # a voice line name from voice_lines.json
    pin: int   # BCM GPIO number; button wired between this pin and GND


@dataclass(frozen=True)
class VoiceLine:
    id: int          # recordings/<id>.mp4 -> sounds/<id>.wav
    name: str
    says: str
    plays_when: str


def load_voice_lines(path: Path) -> list[VoiceLine]:
    """Read voice_lines.json; ids must run 1, 2, 3, ... with no gaps."""
    lines = [VoiceLine(int(v["id"]), v["name"], v.get("says", ""), v.get("plays_when", ""))
             for v in json.loads(Path(path).read_text())]
    ids = [v.id for v in lines]
    if ids != list(range(1, len(lines) + 1)):
        raise ValueError(f"voice line ids must be 1..{len(lines)} in order, got {ids}")
    names = [v.name for v in lines]
    if len(names) != len(set(names)):
        raise ValueError(f"duplicate voice line name in {names}")
    return lines


def parse_buttons(spec: str) -> list[Button]:
    """Parse "water:17,food:27" into Button objects."""
    buttons = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        name, sep, pin = part.partition(":")
        if not sep or not name.strip() or not pin.strip().isdigit():
            raise ValueError(f"bad button entry {part!r}, expected name:pin")
        buttons.append(Button(name.strip(), int(pin)))
    pins = [b.pin for b in buttons]
    if len(pins) != len(set(pins)):
        raise ValueError(f"duplicate GPIO pin in {spec!r}")
    return buttons


@dataclass(frozen=True)
class Config:
    buttons: list[Button]
    voice_lines: list[VoiceLine]
    sounds_dir: Path
    custom_sounds_dir: Path   # uploaded clips (persistent volume); override sounds_dir
    api_port: int
    speaker_mac: str | None   # pin to one speaker; otherwise found by name
    speaker_name: str         # substring matched against Bluetooth names
    cooldown_s: float         # ignore repeat presses of the same button


def load() -> Config:
    env = os.environ
    voice_lines = load_voice_lines(Path(env.get("VOICE_LINES", "/app/voice_lines.json")))
    buttons = parse_buttons(env.get("BUTTONS", DEFAULT_BUTTONS))
    unknown = {b.name for b in buttons} - {v.name for v in voice_lines}
    if unknown:
        raise ValueError(f"buttons with no voice line in voice_lines.json: {sorted(unknown)}")
    return Config(
        buttons=buttons,
        voice_lines=voice_lines,
        sounds_dir=Path(env.get("SOUNDS_DIR", "/app/sounds")),
        custom_sounds_dir=Path(env.get("CUSTOM_SOUNDS_DIR", "/data/sounds")),
        api_port=int(env.get("SOUNDS_API_PORT", "8081")),
        speaker_mac=(env.get("SPEAKER_MAC") or "").strip().upper() or None,
        speaker_name=env.get("SPEAKER_NAME", "JBL"),
        cooldown_s=float(env.get("COOLDOWN_SECONDS", "3")),
    )
