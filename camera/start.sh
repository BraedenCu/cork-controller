#!/bin/sh
# USB3 Vision cameras need more USB transfer memory than the 16 MB default.
echo 256 > /sys/module/usbcore/parameters/usbfs_memory_mb 2>/dev/null || true
# libcamera discovers the ribbon camera through udev.
/lib/systemd/systemd-udevd --daemon 2>/dev/null && udevadm trigger && udevadm settle --timeout=10 || true
exec python3 /stream.py
