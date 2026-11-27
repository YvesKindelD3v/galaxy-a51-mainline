#!/usr/bin/env python3
"""Probe the Melfas MSS100 touch controller next to the running driver.

Switches the display sync off, then for 60 s reads the event info byte,
consumes alert packets and counts the bytes the driver delivers on the
input device. Shows whether the controller reports touches and whether an
alert is blocking them. Run as root while touching the screen.
"""

import fcntl
import os
import select
import time

I2C_BUS = "/dev/i2c-4"
I2C_ADDR = 0x48
I2C_SLAVE_FORCE = 0x0706
EVENT_DEV = "/dev/input/event0"
DURATION = 60.0


def main():
    """Probe the controller for DURATION seconds and print what it and the driver report."""
    fd = os.open(I2C_BUS, os.O_RDWR)
    fcntl.ioctl(fd, I2C_SLAVE_FORCE, I2C_ADDR)

    def rd(off, n):
        os.write(fd, bytes([2, off]))
        return os.read(fd, n)

    os.write(fd, bytes([6, 0x34, 0]))
    time.sleep(0.05)
    os.write(fd, bytes([6, 0x34]))
    print("display sync register now", os.read(fd, 1).hex())

    ev = os.open(EVENT_DEV, os.O_RDONLY | os.O_NONBLOCK)
    got = 0
    alerts = []
    infos = {}
    start = time.time()
    while time.time() - start < DURATION:
        try:
            info = rd(0x10, 1)[0]
            infos[info] = infos.get(info, 0) + 1
            if info & 0x80:
                data = rd(0x11, max(1, min(info & 0x7F, 16)))
                if len(alerts) < 12:
                    alerts.append(f"{time.time() - start:.1f}s {info:#x}:{data.hex(' ')}")
        except OSError as e:
            key = f"err{e.errno}"
            infos[key] = infos.get(key, 0) + 1
        if select.select([ev], [], [], 0.05)[0]:
            got += len(os.read(ev, 4096))
    print("alerts cleared:", alerts)
    print("info bytes seen:", infos)
    print("input bytes from driver:", got)


if __name__ == "__main__":
    main()
