"""Retake the README and film screenshots (docs/flow.jpg, docs/drawers.jpg, docs/tidy.jpg). Demo data only.

    python demo/make_demo.py "C:/Temp/shots/Downloads"             # made-up files, never your own
    set DISKMIND_HOME=C:/Temp/shots/home                            # a scratch profile that watches only that
    python -c "from diskmind.server import serve; serve(8801, open_browser=False, app=False)"
    python tools/screenshots.py http://127.0.0.1:8801/ Downloads

It clicks through the app in a headless Microsoft Edge using the DevTools protocol, over a tiny WebSocket
client written with the standard library, so there is nothing to install. The last step presses Tidy, so
point it only at a folder of demo files.
"""
import base64
import io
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

from PIL import Image

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]
W, H, SCALE, PORT = 1280, 800, 2, 9333


class Socket:
    """just enough of a WebSocket client for the DevTools protocol"""

    def __init__(self, url):
        host, rest = url[len("ws://"):].split("/", 1)
        name, port = host.split(":")
        self.s = socket.create_connection((name, int(port)))
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{rest} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self.s.recv(1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise RuntimeError(head.decode(errors="replace"))
        self.n = 0

    def _read(self, n):
        out = b""
        while len(out) < n:
            got = self.s.recv(n - len(out))
            if not got:
                raise ConnectionError("Edge closed the connection")
            out += got
        return out

    def send(self, obj):
        data = json.dumps(obj).encode()
        head = bytes([0x81])
        if len(data) < 126:
            head += bytes([0x80 | len(data)])
        elif len(data) < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", len(data))
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", len(data))
        mask = os.urandom(4)
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        msg = b""
        while True:
            a, b = self._read(2)
            n = b & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            msg += self._read(n)
            if a & 0x80:
                return json.loads(msg)

    def call(self, method, **params):
        self.n += 1
        self.send({"id": self.n, "method": method, "params": params})
        while True:
            r = self.recv()
            if r.get("id") == self.n:
                if "error" in r:
                    raise RuntimeError(f"{method}: {r['error']}")
                return r.get("result", {})


def js(ws, expr):
    r = ws.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in r:
        raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", expr))
    return r.get("result", {}).get("value")


def wait_for(ws, expr, seconds=120):
    end = time.time() + seconds
    while time.time() < end:
        if js(ws, f"!!({expr})"):
            return
        time.sleep(0.5)
    raise TimeoutError(expr)


def shot(ws, name):
    time.sleep(1.2)                                   # let transitions settle
    data = base64.b64decode(ws.call("Page.captureScreenshot", format="png")["data"])
    im = Image.open(io.BytesIO(data)).convert("RGB").resize((W, H), Image.LANCZOS)
    im.save(os.path.join(DOCS, f"{name}.jpg"), quality=88)
    print("saved", name)


def main(url, place):
    edge = next(p for p in EDGE if os.path.isfile(p))
    profile = tempfile.mkdtemp(prefix="diskmind-shots-")
    proc = subprocess.Popen([edge, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}",
                             "--hide-scrollbars", "--no-first-run", f"--window-size={W},{H}", "about:blank"])
    try:
        for _ in range(60):
            try:
                pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=2))
                page = next(p for p in pages if p["type"] == "page")
                break
            except (OSError, StopIteration):
                time.sleep(0.5)
        ws = Socket(page["webSocketDebuggerUrl"])
        ws.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=SCALE, mobile=False)
        ws.call("Page.navigate", url=url)
        wait_for(ws, "document.querySelector('.drawer-row.spot')")
        js(ws, "sessionStorage.setItem('diskmind-intro','1'); localStorage.setItem('diskmind-theme','dark'); location.reload()")
        wait_for(ws, "document.querySelector('.drawer-row.spot')")
        js(ws, f"[...document.querySelectorAll('.drawer-row.spot')].find(b => b.textContent.includes({json.dumps(place)})).click()")
        wait_for(ws, "document.querySelector('.flow svg')")
        shot(ws, "flow")

        js(ws, "[...document.querySelectorAll('.drawer-row[aria-expanded=\"false\"]')].slice(0, 2).forEach(b => b.click())")
        wait_for(ws, "document.querySelector('.drawer-row[aria-expanded=\"true\"]')")
        js(ws, "const r = document.querySelector('.drawer-row[aria-expanded=\"true\"]').getBoundingClientRect();"
               "window.scrollBy(0, r.top - 90)")
        shot(ws, "drawers")

        js(ws, "window.scrollTo(0, 0); localStorage.setItem('diskmind-theme','light'); document.documentElement.dataset.theme='light'")
        js(ws, "document.getElementById('tidy').click()")
        wait_for(ws, "!document.querySelector('.flow svg') || /all tidy|in its place|nothing loose/i.test(document.querySelector('main').innerText)")
        shot(ws, "tidy")
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8801/", sys.argv[2] if len(sys.argv) > 2 else "Downloads")
