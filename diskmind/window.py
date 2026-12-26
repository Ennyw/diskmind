"""DiskMind as an app: its own window, one copy at a time, and shortcuts to start it.

The window is the browser engine already on the computer (Edge ships with Windows) opened in app mode:
no tabs, no address bar, its own profile, nothing installed. Closing the window stops DiskMind.
"""
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

from . import core

RUNNING = os.path.join(core.HOME, "running.json")
PROFILE = os.path.join(core.HOME, "window")
HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "web", "icon.ico")


# A browser talks to its maker by itself: updates, safe-browsing lists, sync. In DiskMind's window it can't: no name
# resolves and no proxy is used, so the only address it can reach is DiskMind's own.
OFFLINE = ["--no-first-run", "--no-default-browser-check", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
           "--no-proxy-server", "--disable-background-networking", "--disable-component-update", "--disable-sync",
           "--disable-domain-reliability", "--disable-breakpad", "--no-pings", "--disable-features=Translate"]


def find_engine():
    """a Chromium-based browser that can open a page as an app window"""
    env = os.environ
    cands = []
    if os.name == "nt":
        for base in (env.get("PROGRAMFILES(X86)"), env.get("PROGRAMFILES"), env.get("LOCALAPPDATA")):
            if base:
                cands += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                          os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                          os.path.join(base, "BraveSoftware", "Brave-Browser", "Application", "brave.exe")]
    elif sys.platform == "darwin":
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                  "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]
    for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser", "brave-browser"):
        p = shutil.which(name)
        if p:
            cands.append(p)
    return next((c for c in cands if c and os.path.isfile(c)), None)


def open_window(url):
    """open DiskMind in its own window; returns the process, or None if it fell back to a browser tab"""
    exe = find_engine()
    if not exe:
        webbrowser.open(url)
        return None
    os.makedirs(PROFILE, exist_ok=True)
    return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={PROFILE}", "--window-size=1400,920", *OFFLINE],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def watch_window(proc, on_close):
    """stop DiskMind when its window closes. If the browser handed the window to a running copy and returned at once,
    there's nothing to watch, so DiskMind keeps running until stopped another way."""
    if proc is None:
        return

    def wait():
        t0 = time.time()
        proc.wait()
        if time.time() - t0 > 5:
            on_close()
    threading.Thread(target=wait, daemon=True, name="diskmind-window").start()


def already_running():
    """the address of a DiskMind that's already running for this user, if any"""
    try:
        url = f"http://127.0.0.1:{int(core.read_json(RUNNING)['port'])}/"
    except (OSError, ValueError, KeyError, TypeError):       # never started, or a power cut left the note half written
        return None
    try:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # our own server: never by way of a proxy
        with direct.open(url, timeout=1.5) as r:
            if b"diskmind-token" in r.read(4000):
                return url
    except OSError:
        pass
    return None


def mark_running(port):
    core.write_json(RUNNING, {"port": port, "pid": os.getpid()})


def mark_stopped():
    try:
        if (core.read_json(RUNNING) or {}).get("pid") == os.getpid():
            os.remove(RUNNING)
    except (OSError, ValueError, AttributeError):
        pass


def make_shortcuts(desktop=True):
    """Start Menu (and Desktop) shortcuts that open DiskMind with no console window. Windows only."""
    if os.name != "nt":
        sys.exit("Shortcuts are only made on Windows. Run: python -m diskmind")
    exe = sys.executable
    if getattr(sys, "frozen", False):              # the installed app: DiskMind.exe itself
        target, args, workdir = exe, "", os.path.dirname(exe)
    else:
        quiet = os.path.join(os.path.dirname(exe), "pythonw.exe")
        target, args, workdir = (quiet if os.path.isfile(quiet) else exe), "-m diskmind", os.path.dirname(HERE)
    places = [os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")]
    if desktop:
        places.append(desktop_dir())
    made = []
    for place in places:
        if not place or not os.path.isdir(place):
            continue
        old = os.path.join(place, "Mise.lnk")              # from before the rename
        if os.path.isfile(old):
            try:
                os.remove(old)
            except OSError:
                pass
        lnk = os.path.join(place, "DiskMind.lnk")
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:DISKMIND_LNK);"
              "$s.TargetPath=$env:DISKMIND_TARGET;$s.Arguments=$env:DISKMIND_ARGS;$s.WorkingDirectory=$env:DISKMIND_DIR;"
              "$s.IconLocation=$env:DISKMIND_ICON;$s.Description='DiskMind: every file in its place';$s.Save()")
        env = dict(os.environ, DISKMIND_LNK=lnk, DISKMIND_TARGET=target, DISKMIND_ARGS=args, DISKMIND_DIR=workdir, DISKMIND_ICON=ICON)
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env, check=True,
                       stdout=subprocess.DEVNULL)
        made.append(lnk)
    return made


def desktop_dir():
    home = os.path.expanduser("~")
    for p in (os.path.join(home, "OneDrive", "Desktop"), os.path.join(home, "Desktop")):
        if os.path.isdir(p):
            return p
    return None
