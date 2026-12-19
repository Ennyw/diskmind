"""Record the Mise launch film to docs/Mise-launch.mp4, and a short preview GIF for the README.

Uses only what is already on a Windows PC: Microsoft Edge renders docs/video/film.html headless and
records it (canvas and Web Audio) with MediaRecorder; this script serves the page and saves the result.

    python docs/video/record.py            # video and GIF (about two minutes)
    python docs/video/record.py --gif      # GIF only
"""
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.dirname(HERE)
EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]
GIF = dict(start=19.6, end=27.0, fps=12, width=720)
frames, done = {}, threading.Event()


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=DOCS, **k)

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.startswith("/save"):
            raw = os.path.join(tempfile.gettempdir(), "mise-film-raw.mp4")
            with open(raw, "wb") as f:
                f.write(body)
            # browsers write fragmented MP4, which many players can't seek; rebuild it as a plain one
            sys.path.insert(0, HERE)
            from remux import remux
            out = os.path.join(DOCS, "Mise-launch.mp4")
            secs, counts = remux(raw, out)
            os.remove(raw)
            print(f"saved docs/Mise-launch.mp4 ({os.path.getsize(out) / 1e6:.1f} MB, {secs:.1f} s, "
                  f"{counts[1] / secs:.0f} fps)")
            done.set()
        elif self.path.startswith("/frame"):
            frames[int(self.path.split("=")[1])] = body
        self.send_response(204)
        self.end_headers()


def run(query, timeout):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    edge = next(p for p in EDGE if os.path.exists(p))
    profile = tempfile.mkdtemp(prefix="mise-film-")
    url = f"http://127.0.0.1:{srv.server_port}/video/film.html?{query}"
    proc = subprocess.Popen([edge, "--headless=new", f"--user-data-dir={profile}", "--window-size=1920,1080",
                             "--autoplay-policy=no-user-gesture-required", "--disable-background-timer-throttling",
                             "--disable-renderer-backgrounding", "--disable-features=CalculateNativeWinOcclusion",
                             "--no-first-run", url])
    try:
        if query == "record":
            done.wait(timeout)
        else:
            import time
            want = int((GIF["end"] - GIF["start"]) * GIF["fps"]) + 1
            t0 = time.time()
            while len(frames) < want and time.time() - t0 < timeout:
                time.sleep(.5)
    finally:
        proc.terminate()
        srv.shutdown()
        shutil.rmtree(profile, ignore_errors=True)


def make_gif():
    from PIL import Image
    import io
    q = f"stills&from={GIF['start']}&to={GIF['end']}&fps={GIF['fps']}&w={GIF['width']}"
    run(q, 300)
    imgs = [Image.open(io.BytesIO(frames[i])).convert("RGB") for i in sorted(frames)]
    pal = imgs[len(imgs) // 2].quantize(colors=128, method=Image.Quantize.MEDIANCUT)
    out = [im.quantize(palette=pal, dither=Image.Dither.NONE) for im in imgs]
    path = os.path.join(DOCS, "launch-preview.gif")
    out[0].save(path, save_all=True, append_images=out[1:], duration=int(1000 / GIF["fps"]), loop=0, optimize=True)
    print(f"saved docs/launch-preview.gif ({len(out)} frames, {os.path.getsize(path) / 1e6:.1f} MB)")


if __name__ == "__main__":
    if "--gif" not in sys.argv:
        run("record", 120)
    make_gif()
