"""Record the DiskMind launch film to docs/DiskMind-launch.mp4, and a short preview GIF for the README.

Uses only what is already on a Windows PC: Microsoft Edge opens docs/video/film.html headless, draws every
frame at an exact time, encodes it with WebCodecs (H.264 video, AAC audio from an offline render of the score)
and sends the samples here; mp4.py writes them into an MP4. No frames are dropped, however slow the PC.

    python docs/video/record.py            # video and GIF (a few minutes)
    python docs/video/record.py --gif      # GIF only
"""
import base64
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import struct
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mp4  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.dirname(HERE)
EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]
GIF = dict(start=19.8, end=26.8, fps=12, width=640)
frames, done = {}, threading.Event()


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=DOCS, **k)

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.startswith("/encoded"):
            n = struct.unpack(">I", body[:4])[0]
            head = json.loads(body[4:4 + n])
            data, pos, video, audio = body[4 + n:], 0, [], []
            for size, _ in head["video"]:
                video.append(data[pos:pos + size]); pos += size
            for size in head["audio"]:
                audio.append(data[pos:pos + size]); pos += size
            if head["reordered"]:
                print("the encoder reordered frames, which this writer doesn't support")
            else:
                head["keys"] = [k for _, k in head["video"]]
                head["vdesc"] = base64.b64decode(head["vdesc"])
                # AAC-LC, 48 kHz, stereo, if the encoder didn't say
                head["adesc"] = base64.b64decode(head["adesc"]) if head["adesc"] else bytes([0x11, 0x90])
                out = os.path.join(DOCS, "DiskMind-launch.mp4")
                secs = mp4.write(out, head, video, audio)
                print(f"saved docs/DiskMind-launch.mp4 ({os.path.getsize(out) / 1e6:.1f} MB, {secs:.1f} s, "
                      f"{len(video)} frames at {head['fps']} fps)")
                if os.path.getsize(out) > 10e6:
                    print("The README plays the film through jsDelivr, which has a size limit. Before committing, "
                          "shrink it with ffmpeg, in two passes at -b:v 1380k with -b:a 128k")
            done.set()
        elif self.path.startswith("/error"):
            print("the film page failed:", body.decode(errors="replace"))
            done.set()
        elif self.path.startswith("/frame"):
            frames[int(self.path.split("=")[1])] = body
        self.send_response(204)
        self.end_headers()


def run(query, timeout):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    edge = next(p for p in EDGE if os.path.exists(p))
    profile = tempfile.mkdtemp(prefix="diskmind-film-")
    url = f"http://127.0.0.1:{srv.server_port}/video/film.html?{query}"
    proc = subprocess.Popen([edge, "--headless=new", f"--user-data-dir={profile}", "--window-size=1920,1080",
                             "--disable-background-timer-throttling",
                             "--disable-renderer-backgrounding", "--disable-features=CalculateNativeWinOcclusion",
                             "--no-first-run", url])
    try:
        if query == "render":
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
        run("render", 900)
    make_gif()
