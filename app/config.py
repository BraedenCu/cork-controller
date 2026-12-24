"""Configuration, read from environment variables (set them in the balena dashboard)."""
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BUTTONS = "dukey:17,water:27,food:22,walk:23"


@dataclass(frozen=True)
class Button:
    name: str  # also the sound file name: sounds/<name>.wav
    pin: int   # BCM GPIO number; button wired between this pin and GND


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
    sounds_dir: Path
    speaker_mac: str | None   # pin to one speaker; otherwise found by name
    speaker_name: str         # substring matched against Bluetooth names
    cooldown_s: float         # ignore repeat presses of the same button


def load() -> Config:
    env = os.environ
    return Config(
        buttons=parse_buttons(env.get("BUTTONS", DEFAULT_BUTTONS)),
        sounds_dir=Path(env.get("SOUNDS_DIR", "/app/sounds")),
        speaker_mac=(env.get("SPEAKER_MAC") or "").strip().upper() or None,
        speaker_name=env.get("SPEAKER_NAME", "JBL"),
        cooldown_s=float(env.get("COOLDOWN_SECONDS", "3")),
    )
