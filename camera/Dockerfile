FROM debian:trixie-slim

# FLIR Firefly S is a USB3 Vision camera: Aravis speaks that protocol over libusb.
RUN apt-get update && apt-get install -y --no-install-recommends \
      gir1.2-aravis-0.8 python3-gi python3-pil \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1
COPY stream.py start.sh /
CMD ["/start.sh"]
