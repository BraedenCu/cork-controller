#!/bin/sh
set -e
# Run PulseAudio as root (not --system): system mode drops to a 'pulse' user
# that the host's D-Bus won't answer, which breaks Bluetooth.
export HOME=/root XDG_RUNTIME_DIR=/run/user/0
mkdir -p "$XDG_RUNTIME_DIR" /run/pulse
pulseaudio --daemonize=no --disallow-exit --exit-idle-time=-1 \
  --disable-shm=yes -n -F /app/pulse.pa &
# wait for PulseAudio to accept clients
for i in $(seq 1 50); do pactl info >/dev/null 2>&1 && break; sleep 0.2; done
exec python3 /app/main.py
