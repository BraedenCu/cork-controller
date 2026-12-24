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

## Voice lines

`voice_lines.json` is the master list of every voice line, numbered 1, 2, 3, ... with no gaps.
Line *n* is recorded as `recordings/<n>.mp4` and played from `sounds/<n>.wav`.

| # | Name  | Says         | Plays when |
|---|-------|--------------|------------|
| 1 | dukey | "dukey"      | dukey button (GPIO 17) |
| 2 | water | "water"      | water button (GPIO 27) |
| 3 | food  | "food"       | food button (GPIO 22) |
| 4 | walk  | "walk"       | walk button (GPIO 23) |
| 5 | hello | "hello cork" | camera sees a dog, at most every 5 min |

To add a line: append it to `voice_lines.json` with the next number, add `recordings/<n>.mp4`,
and run the script below. `tests/test_logic.py` fails if the numbering has a gap or a file is missing.

The current recordings are text-to-speech placeholders. Two ways to replace one:

- **On the camera page** (http://192.168.86.104:8080): pick a file under *Voice lines* and click
  Upload. It's converted on the Pi and used immediately, no redeploy; *Reset* goes back to the
  built-in clip. Uploads are stored in the `sounds` volume on the Pi, not in git.
- **From the Mac**: overwrite `recordings/<n>.mp4` (or `.m4a`), then

  ```sh
  scripts/update-sounds.sh        # convert all -> sounds/*.wav, trim silence, level volume, deploy
  scripts/update-sounds.sh 4      # just voice line 4
  NO_DEPLOY=1 scripts/update-sounds.sh   # convert only
  ```

## Camera

A FLIR Firefly S (FFY-U3-04S2M, mono, 720×540) on a USB 3 port, read with
[Aravis](https://github.com/AravisProject/aravis) in the `camera` service.

- Live view: http://192.168.86.104:8080/
- Raw MJPEG stream: `/stream.mjpg`, single frame: `/snapshot.jpg`

Auto exposure and auto gain are turned on at start; the service reconnects if the camera is
unplugged. Optional variables: `CAMERA_FPS` (default 15), `CAMERA_JPEG_QUALITY` (80), `CAMERA_PORT` (8080).

### Dog detection

An off-the-shelf MobileNet-SSD v2 (COCO) model, run with OpenCV, looks for any dog about once a
second (`camera/detect.py`). Detections are boxed on the live view, logged as `dog seen` / `dog gone`,
reported at `/status`, and greeted with voice line 5 ("hello cork"):

```json
{"dog": true, "confidence": 0.82, "last_seen": "2026-12-24T09:15:02"}
```

`DOG_MIN_CONFIDENCE` (default 0.5) sets how sure it must be; `GREET_COOLDOWN_SECONDS` (300) how
often it may greet. The model is downloaded at build time.

## Settings (balena dashboard → device variables, all optional)

| Variable           | Default                          | Meaning |
|--------------------|----------------------------------|---------|
| `BUTTONS`          | `dukey:17,water:27,food:22,walk:23`| `name:gpio` pairs; name = a voice line name |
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
ssh -p 22222 root@192.168.86.104 'balena exec $(balena ps -q --filter name=cork) python3 /app/main.py --play hello'
```

The first time, put the JBL in pairing mode (hold its Bluetooth button until it flashes);
the app scans every 30 s, pairs, and reconnects whenever the speaker drops.
