# cork-controller

Dog buttons: press a button wired to the Raspberry Pi 4, hear a voice clip on a Bluetooth JBL speaker.

Runs as one container on balenaOS (device `artsy-tree`, fleet `christmas`, 192.168.86.104).
PulseAudio in the container streams to the speaker through the host's BlueZ.

## Wiring

Each button goes between a GPIO pin and any GND pin (internal pull-ups, no resistors needed).

| Button  | GPIO (BCM) | Physical pin |
|---------|-----------|--------------|
| water   | 17        | 11           |
| food    | 27        | 13           |
| outside | 22        | 15           |

## Sounds

`sounds/<button>.wav`, one per button. The current files are text-to-speech placeholders;
replace them with your own recordings (WAV, any common sample rate).

## Settings (balena dashboard → device variables, all optional)

| Variable           | Default                          | Meaning |
|--------------------|----------------------------------|---------|
| `BUTTONS`          | `water:17,food:27,outside:22`    | `name:gpio` pairs; name = sound file |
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
