#!/bin/sh
# USB3 Vision cameras need more USB transfer memory than the 16 MB default.
echo 256 > /sys/module/usbcore/parameters/usbfs_memory_mb 2>/dev/null || true
exec python3 /stream.py
