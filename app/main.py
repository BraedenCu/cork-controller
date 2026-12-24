"""Cork's buttons: GPIO press -> play that button's clip on the Bluetooth speaker.

    python3 main.py              run the button listener (the container's default)
    python3 main.py --play water play one voice line now (for testing without buttons)
"""
import logging
import queue
import sys
import threading
import time

import config
from cooldown import Cooldown
from sounds_api import Presses, SoundStore, serve
from speaker import Speaker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
log = logging.getLogger("cork")

KEEPALIVE_S = 30


def main() -> None:
    cfg = config.load()
    speaker = Speaker(cfg.speaker_mac, cfg.speaker_name)
    store = SoundStore(cfg.voice_lines, cfg.sounds_dir, cfg.custom_sounds_dir)

    if len(sys.argv) == 3 and sys.argv[1] == "--play":
        ok = speaker.play(store.path(sys.argv[2]))
        sys.exit(0 if ok else 1)

    for v in cfg.voice_lines:
        if not store.path(v.name).exists():
            log.warning("no sound file for voice line %d (%s)", v.id, v.name)

    plays: queue.Queue[str] = queue.Queue()
    cooldown = Cooldown(cfg.cooldown_s)
    presses = Presses()

    def player() -> None:  # one at a time, in press order
        while True:
            name = plays.get()
            log.info("playing %s", name)
            speaker.play(store.path(name))

    def keepalive() -> None:  # reconnect if the JBL dropped or auto-powered-off
        while True:
            try:
                speaker.ensure_connected(wait_s=5)
            except Exception:
                log.exception("keepalive failed")
            time.sleep(KEEPALIVE_S)

    threading.Thread(target=player, daemon=True).start()
    threading.Thread(target=serve, args=(store, plays.put, cfg.api_port, presses), daemon=True).start()
    threading.Thread(target=keepalive, daemon=True).start()

    # imported here so --play works without GPIO
    from datetime import timedelta

    import gpiod
    from gpiod.line import Bias, Edge

    by_pin = {b.pin: b.name for b in cfg.buttons}
    settings = gpiod.LineSettings(
        edge_detection=Edge.FALLING,  # pressed = pin pulled to GND
        bias=Bias.PULL_UP,
        debounce_period=timedelta(milliseconds=50),
    )
    with gpiod.request_lines(
        "/dev/gpiochip0", consumer="cork-buttons", config={tuple(by_pin): settings}
    ) as lines:
        for b in cfg.buttons:
            log.info("listening: %s on GPIO %d", b.name, b.pin)
        while True:
            for event in lines.read_edge_events():
                name = by_pin.get(event.line_offset)
                if not name:
                    continue
                played = cooldown.allow(name)
                presses.add(name, played)  # every press shows on the web page
                log.info("button %s pressed%s", name, "" if played else " (cooldown, not played)")
                if played:
                    plays.put(name)


if __name__ == "__main__":
    main()
