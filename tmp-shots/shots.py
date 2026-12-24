import ctypes, os, subprocess, sys, time
from ctypes import wintypes as w
from PIL import ImageGrab
u = ctypes.windll.user32; u.SetProcessDPIAware()
OUT = "shots"; os.makedirs(OUT, exist_ok=True)
def wins():
    r = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
    def cb(h, _):
        if u.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(300); u.GetWindowTextW(h, b, 300)
            c = ctypes.create_unicode_buffer(100); u.GetClassNameW(h, c, 100)
            if b.value: r.append((h, b.value, c.value))
        return True
    u.EnumWindows(cb, 0); return r
n = 0
def shot(name, h=None):
    global n; n += 1
    ImageGrab.grab().save(f"{OUT}/{n:02d}-{name}-full.png")
    if h:
        q = w.RECT(); u.GetWindowRect(h, ctypes.byref(q))
        ImageGrab.grab((max(q.left,0), max(q.top,0), q.right, q.bottom)).save(f"{OUT}/{n:02d}-{name}.png")
    print(n, name, [x[1:] for x in wins()], flush=True)
def find(t, cls=None, wait=60):
    end = time.time() + wait
    while time.time() < end:
        for h, a, c in wins():
            if t in a and (cls is None or cls in c): return h
        time.sleep(.3)
def text(h):
    out = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
    def cb(k, _):
        if u.IsWindowVisible(k):
            b = ctypes.create_unicode_buffer(600); u.GetWindowTextW(k, b, 600)
            if b.value: out.append((k, b.value))
        return True
    u.EnumChildWindows(h, cb, 0); return out
def press(h, *labels):
    for k, t in text(h):
        if t.replace("&", "").strip() in labels:
            print("press", t, flush=True); u.PostMessageW(k, 0x00F5, 0, 0); return True
t0 = time.time()
subprocess.Popen([sys.argv[1]])
h = find("Setup", "TWizardForm", 90); print("wizard after %.1fs" % (time.time() - t0)); time.sleep(1.5)
seen = None; started = None
for i in range(900):
    h = find("Setup", "TWizardForm", 3)
    if not h: break
    lab = [t for _, t in text(h)]
    key = tuple(t for t in lab if "\\" not in t)
    if key != seen:
        seen = key; u.SetForegroundWindow(h); time.sleep(.7); print(lab); shot("setup", h)
        if press(h, "Next >", "Next"): pass
        elif press(h, "Install"): started = time.time()
        elif press(h, "Finish"): print("installed after %.1fs" % (time.time() - (started or t0))); break
    time.sleep(.5)
t1 = time.time()
for i, d in enumerate((.5, 1, 1.5, 2, 3, 4, 6, 10, 20, 30)):
    time.sleep(d); a = find("DiskMind", "Chrome", 1)
    if a: u.ShowWindow(a, 3); u.SetForegroundWindow(a); time.sleep(.5)
    print("app +%.0fs" % (time.time() - t1), bool(a)); shot("app", a)
