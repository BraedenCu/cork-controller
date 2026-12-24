# cork-controller

Dog buttons: press a button wired to the Raspberry Pi 4, hear a voice clip on a Bluetooth JBL speaker.

Runs as one container on balenaOS (device `artsy-tree`, fleet `christmas`, 192.168.86.104).
PulseAudio in the container streams to the speaker through the host's BlueZ.

## Wiring

Each button goes between a GPIO pin and any GND pin (internal pull-ups, no resistors needed).

| Button | GPIO (BCM) | Physical pin |
|--------|-----------|--------------|
| dukey  | 17        | 11           |
| water  | 27        | 13           |
| food   | 22        | 15           |
| walk   | 23        | 16           |

GND pins: 9, 14, 20, 25 (buttons can share one). Never wire a button to 3.3V/5V (pins 1, 2, 4, 17).

## Sounds

Record one clip per button (Voice Memos is fine) and save it as `recordings/<button>.mp4`
(or `.m4a`), e.g. `recordings/walk.mp4`, overwriting the placeholder. Then:

```sh
scripts/update-sounds.sh        # convert all recordings -> sounds/*.wav, trim silence, level volume, deploy
scripts/update-sounds.sh walk   # just the walk button
NO_DEPLOY=1 scripts/update-sounds.sh   # convert only
```

The current recordings are text-to-speech placeholders (each says its button name).

## Camera

A FLIR Firefly S (FFY-U3-04S2M, mono, 720×540) on a USB 3 port, read with
[Aravis](https://github.com/AravisProject/aravis) in the `camera` service.

- Live view: http://192.168.86.104:8080/
- Raw MJPEG stream: `/stream.mjpg`, single frame: `/snapshot.jpg`

Auto exposure and auto gain are turned on at start; the service reconnects if the camera is
unplugged. Optional variables: `CAMERA_FPS` (default 15), `CAMERA_JPEG_QUALITY` (80), `CAMERA_PORT` (8080).

## Settings (balena dashboard → device variables, all optional)

| Variable           | Default                          | Meaning |
|--------------------|----------------------------------|---------|
| `BUTTONS`          | `dukey:17,water:27,food:22,walk:23`| `name:gpio` pairs; name = sound file |
| `SPEAKER_NAME`     | `JBL`                            | Bluetooth name to look for when pairing |
| `SPEAKER_MAC`      | *(unset)*                        | Pin a specific speaker instead |
| `COOLDOWN_SECONDS` | `3`                              | Ignore repeat presses of the same button |

## Develop

```sh
balena push 192.168.86.104          # build on the Pi (device is in local mode), live-syncs edits
uvx pytest -q tests                 # unit tests on the Mac
```

Play a clip without pressing a button:

```sh
ssh -p 22222 root@192.168.86.104 'balena exec $(balena ps -q --filter name=cork) python3 /app/main.py --play water'
```

The first time, put the JBL in pairing mode (hold its Bluetooth button until it flashes);
the app scans every 30 s, pairs, and reconnects whenever the speaker drops.
