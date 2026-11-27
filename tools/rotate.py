#!/usr/bin/env python3
"""Rotate the phone screen from outside the Phosh session (over SSH).

Run as the session user; the session bus address is taken from the running
phosh process.
"""

import argparse
import os
import subprocess


def session_bus_from_phosh():
    """Copy DBUS_SESSION_BUS_ADDRESS from the running phosh process into this environment."""
    pid = (
        subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "phosh"])
        .split()[0]
        .decode()
    )
    with open(f"/proc/{pid}/environ") as f:
        for item in f.read().split("\0"):
            if item.startswith("DBUS_SESSION_BUS_ADDRESS="):
                os.environ["DBUS_SESSION_BUS_ADDRESS"] = item.split("=", 1)[1]


def main():
    """Apply the requested transform to the first monitor through Mutter's DisplayConfig."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "transform",
        type=int,
        choices=[0, 1, 2, 3],
        help="0 = portrait, 1 = landscape (90 degrees), 2 = 180, 3 = 270",
    )
    parser.add_argument(
        "method",
        type=int,
        nargs="?",
        default=1,
        choices=[1, 2],
        help="1 = temporary, 2 = persistent (default: %(default)s)",
    )
    args = parser.parse_args()
    transform, method = args.transform, args.method
    session_bus_from_phosh()

    from gi.repository import Gio, GLib

    bus = Gio.bus_get_sync(Gio.BusType.SESSION)

    def call(name, args):
        return bus.call_sync(
            "org.gnome.Mutter.DisplayConfig",
            "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig",
            name,
            args,
            None,
            0,
            10000,
            None,
        ).unpack()

    serial, monitors, logical, _ = call("GetCurrentState", None)
    print("before:", logical)
    connector = monitors[0][0][0]
    mode = next(m[0] for m in monitors[0][1] if m[6].get("is-current"))
    x, y, scale, _, primary = logical[0][:5]
    config = [(x, y, scale, transform, primary, [(connector, mode, {})])]
    call(
        "ApplyMonitorsConfig",
        GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, method, config, {})),
    )
    print("after:", call("GetCurrentState", None)[2])


if __name__ == "__main__":
    main()
