#!/usr/bin/env python3
"""Drive Chrome on the phone like a user and log every step.

Opens five tabs, scrolls each one by touch gestures, switches tabs 15 times,
types into a search field, takes a screenshot and closes everything. Run on
the phone as the session user. Uses a throw-away profile and a DevTools port
bound to 127.0.0.1 only; extra arguments are passed to Chrome.
"""

import base64
import contextlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request

PORT = 9222
URLS = [
    "https://de.wikipedia.org/wiki/Linux",
    "https://www.google.com/",
    "https://www.heise.de/",
    "https://www.youtube.com/",
    "https://get.webgl.org/",
]


def say(*a):
    """Print a line with the wall clock and the phone's uptime."""
    with open("/proc/uptime") as f:
        up = f.read().split()[0]
    print(time.strftime("%H:%M:%S"), f"up={up}", *a, flush=True)


def import_session_env():
    """Copy the Wayland, XDG, D-Bus and display variables of the running phosh process."""
    pid = (
        subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "phosh"])
        .split()[0]
        .decode()
    )
    with open(f"/proc/{pid}/environ", "rb") as f:
        for line in f.read().split(b"\0"):
            k, _, v = line.decode().partition("=")
            if k.startswith(("WAYLAND", "XDG_", "DBUS_SESSION", "DISPLAY")):
                os.environ[k] = v


class DevTools:
    """Minimal DevTools client over a raw WebSocket (no extra packages on the phone)."""

    def __init__(self, ws_url):
        path = ws_url.split(str(PORT), 1)[1]
        self.sock = socket.create_connection(("127.0.0.1", PORT), timeout=40)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            (
                f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        self.stream = self.sock.makefile("rb")
        while self.stream.readline() not in (b"\r\n", b""):
            pass
        self.serial = 0

    def call(self, method, session=None, **params):
        """Send one DevTools command and return its result; raise RuntimeError on an error reply."""
        self.serial += 1
        msg = {"id": self.serial, "method": method, "params": params}
        if session:
            msg["sessionId"] = session
        data = json.dumps(msg).encode()
        mask = os.urandom(4)
        n = len(data)
        head = bytes([0x81]) + (
            bytes([0x80 | n]) if n < 126 else bytes([0xFE]) + struct.pack(">H", n)
        )
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        buf = b""
        while True:
            b0, b1 = self.stream.read(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self.stream.read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self.stream.read(8))[0]
            buf += self.stream.read(n)
            if not b0 & 0x80:
                continue
            reply, buf = json.loads(buf), b""
            if reply.get("id") == msg["id"]:
                if "error" in reply:
                    raise RuntimeError(method + ": " + reply["error"]["message"])
                return reply["result"]


def main():
    """Run the smoke test with a throw-away profile and exit 1 unless every step passed."""
    import_session_env()
    profile = tempfile.mkdtemp(prefix="chrome-test-")
    try:
        result = run(profile)
    except (OSError, RuntimeError, ValueError, KeyError) as e:
        result = {"passed": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    say("RESULT:", ", ".join(f"{k}={v}" for k, v in result.items()))
    if not result["passed"]:
        sys.exit(1)


def run(profile):
    """Run all steps with a Chrome on the given profile and return what each step produced."""
    result = {}
    with open("/tmp/chrome-test.log", "w") as log:
        chrome = subprocess.Popen(
            [
                "/usr/local/bin/a51-chrome",
                f"--remote-debugging-port={PORT}",
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
                *sys.argv[1:],
                "about:blank",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    say("chrome started")
    for _ in range(60):
        try:
            info = json.load(
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2)
            )
            break
        except OSError:
            time.sleep(1)
    else:
        chrome.kill()
        chrome.wait()
        return {"passed": False, "error": "no devtools port"}
    say(info["Browser"])

    dt = DevTools(info["webSocketDebuggerUrl"])
    call = dt.call

    gpu = call("SystemInfo.getInfo")["gpu"]
    wanted = ("gpu_compositing", "rasterization", "webgl", "video_decode")
    say(
        "gpu",
        gpu["devices"][0].get("deviceString"),
        {k: v for k, v in gpu["featureStatus"].items() if k in wanted},
    )

    def js(session, expr):
        return call("Runtime.evaluate", session, expression=expr, returnByValue=True)["result"].get(
            "value"
        )

    tabs = []
    for number, url in enumerate(URLS, 2):
        say(f"open tab {number}", url)
        target = call("Target.createTarget", url=url)["targetId"]
        session = call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        tabs.append((target, session, url))
        time.sleep(12)
        say(
            "  title:", repr(js(session, "document.title"))[:70], js(session, "document.readyState")
        )
        size = js(
            session,
            "[innerWidth, outerWidth, screen.width, devicePixelRatio,"
            " document.documentElement.scrollWidth].join('/')",
        )
        say("  window", size, "(inner/outer/screen/dpr/page width)")
        positions = []
        for distance in (-1200, -1200, 1200):
            call(
                "Input.synthesizeScrollGesture",
                session,
                x=200,
                y=400,
                yDistance=distance,
                speed=1500,
                gestureSourceType="touch",
            )
            positions.append(js(session, "Math.round(scrollY)"))
        say("  scroll positions down/down/up:", positions)
    result["tabs"] = len(tabs)

    say("switch tabs 15 times")
    for i in range(15):
        target, session, _ = tabs[i % len(tabs)]
        call("Target.activateTarget", targetId=target)
        time.sleep(1.5)
        js(session, "document.title")
    say("switching done")

    target, session, _ = tabs[1]  # Google: has a real text field
    call("Target.activateTarget", targetId=target)
    time.sleep(2)
    say("type into the search field")
    focus = (
        "(()=>{const f=document.querySelector('textarea[name=q],input[name=q],input[type=search]');"
        "if(f){f.focus();return true}return false})()"
    )
    typed = None
    if js(session, focus):
        call("Input.insertText", session, text="Samsung Galaxy")
        time.sleep(3)
        typed = js(session, "document.activeElement.value")
        say("  field value:", typed)
    result["typed"] = typed == "Samsung Galaxy"
    shot = subprocess.run(
        [
            "gdbus",
            "call",
            "--session",
            "--dest",
            "org.gnome.Shell.Screenshot",
            "--object-path",
            "/org/gnome/Shell/Screenshot",
            "--method",
            "org.gnome.Shell.Screenshot.Screenshot",
            "false",
            "false",
            "/tmp/chrome-test.png",
        ],
        stdout=subprocess.DEVNULL,
    )
    result["screenshot"] = shot.returncode == 0
    for target, _, url in tabs:
        say("close", url)
        call("Target.closeTarget", targetId=target)
        time.sleep(2)
    say("quit chrome")
    # Chrome closes the socket before it answers Browser.close.
    with contextlib.suppress(OSError, RuntimeError, ValueError):
        call("Browser.close")
    try:
        result["chrome_exit"] = chrome.wait(timeout=20)
    except subprocess.TimeoutExpired:
        chrome.kill()
        chrome.wait()
        result["chrome_exit"] = "timeout"
    result["passed"] = (
        result["tabs"] == len(URLS)
        and result["typed"]
        and result["screenshot"]
        and result["chrome_exit"] == 0
    )
    return result


if __name__ == "__main__":
    main()
