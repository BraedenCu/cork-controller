# Built on the Pi itself (aarch64) by `balena push`.
FROM debian:trixie-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      pulseaudio pulseaudio-module-bluetooth pulseaudio-utils \
      bluez python3 python3-libgpiod ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Use the host's BlueZ over the system bus that balena mounts in.
ENV DBUS_SYSTEM_BUS_ADDRESS=unix:path=/host/run/dbus/system_bus_socket \
    PULSE_SERVER=unix:/run/pulse/native \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY pulse.pa start.sh voice_lines.json ./
COPY app/ ./
COPY sounds/ ./sounds/
CMD ["/app/start.sh"]
