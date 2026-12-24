"""Find, pair, keep connected, and play through the Bluetooth speaker.

Talks to the host's BlueZ with `bluetoothctl` and to PulseAudio with
`pactl`/`paplay`. PulseAudio creates a `bluez_sink.*` once the speaker is
connected over A2DP.
"""
import logging
import re
import subprocess
import time

log = logging.getLogger("speaker")

DEVICE_LINE = re.compile(r"Device ([0-9A-F:]{17}) (.+)")


def btctl(*args: str, timeout: float = 20) -> str:
    try:
        out = subprocess.run(
            ["bluetoothctl", *args], capture_output=True, text=True, timeout=timeout
        )
        return out.stdout + out.stderr
    except subprocess.TimeoutExpired as e:
        return (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")


def parse_devices(text: str) -> dict[str, str]:
    return {m[1]: m[2].strip() for m in DEVICE_LINE.finditer(text)}


def find_by_name(devices: dict[str, str], needle: str) -> str | None:
    for mac, name in devices.items():
        if needle.lower() in name.lower():
            return mac
    return None


class Speaker:
    def __init__(self, mac: str | None, name: str):
        self.mac = mac
        self.name = name

    # --- discovery / pairing -------------------------------------------
    def discover(self) -> str | None:
        """Return the speaker MAC, pairing it if needed. None if not found yet."""
        if self.mac:
            return self.mac
        mac = find_by_name(parse_devices(btctl("devices", "Paired")), self.name)
        if mac:
            log.info("using paired speaker %s", mac)
            self.mac = mac
            return mac
        log.info("scanning for a speaker named like %r (put it in pairing mode)", self.name)
        btctl("--timeout", "15", "scan", "on", timeout=25)
        mac = find_by_name(parse_devices(btctl("devices")), self.name)
        if not mac:
            return None
        log.info("found %s, pairing", mac)
        btctl("pairable", "on")
        log.info(btctl("pair", mac, timeout=30).strip()[-200:])
        btctl("trust", mac)
        self.mac = mac
        return mac

    # --- connection ------------------------------------------------------
    def is_connected(self) -> bool:
        return bool(self.mac) and "Connected: yes" in btctl("info", self.mac)

    def sink(self) -> str | None:
        out = subprocess.run(["pactl", "list", "short", "sinks"], capture_output=True, text=True).stdout
        for line in out.splitlines():
            fields = line.split("\t")
            if len(fields) > 1 and fields[1].startswith("bluez_"):
                return fields[1]
        return None

    def ensure_connected(self, wait_s: float = 10) -> str | None:
        """Connect if needed and return the PulseAudio sink name, or None."""
        if not self.discover():
            return None
        if not self.is_connected():
            log.info("connecting to %s", self.mac)
            btctl("connect", self.mac, timeout=20)
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            sink = self.sink()
            if sink:
                return sink
            time.sleep(0.5)
        log.warning("speaker %s has no audio sink yet", self.mac)
        return None

    # --- playback ----------------------------------------------------------
    def play(self, path) -> bool:
        sink = self.ensure_connected()
        if not sink:
            log.error("cannot play %s: speaker not connected", path)
            return False
        result = subprocess.run(["paplay", f"--device={sink}", str(path)], capture_output=True, text=True)
        if result.returncode != 0:
            log.error("paplay failed: %s", result.stderr.strip())
            return False
        return True
