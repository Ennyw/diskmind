"""Apps: what's installed, how much room each takes, and its own uninstaller.

The list comes from the same place Windows Settings reads it (the Uninstall keys in the registry). DiskMind
never removes an app's files itself: Uninstall starts the uninstaller the app was installed with, so
the app and Windows ask you to confirm, and an app that needs admin rights shows the usual prompt.
"""
import hashlib
import html
import os
import re

KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
SHARED = re.compile(r"redistributable|runtime|\.net\b|directx|webview2|microsoft edge\b|driver|chipset|"
                    r"visual c\+\+|vc\+\+|physx|framework|sdk\b|update helper", re.I)


def _views():
    import winreg
    return [(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, "machine"),
            (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, "machine32"),
            (winreg.HKEY_CURRENT_USER, 0, "user")]


def _val(k, name):
    import winreg
    try:
        return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def installed():
    """[{id, name, publisher, version, size, installed, location, shared, cmd}], biggest first. Updates,
    parts of other apps and hidden system components are left out, as Windows Settings does."""
    if os.name != "nt":
        return []
    import winreg
    out, seen = [], set()
    for hive, view, label in _views():
        try:
            root = winreg.OpenKey(hive, KEY, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    k = winreg.OpenKey(root, sub, 0, winreg.KEY_READ | view)
                except OSError:
                    continue
                with k:
                    name = html.unescape(str(_val(k, "DisplayName") or "")).strip()
                    cmd = _val(k, "UninstallString")
                    if not name or not cmd or _val(k, "SystemComponent") == 1 or _val(k, "ParentKeyName"):
                        continue
                    if str(_val(k, "ReleaseType") or "").lower() in ("update", "hotfix", "security update") or re.match(r"KB\d+", name):
                        continue
                    version = str(_val(k, "DisplayVersion") or "")
                    key = (name.lower(), version)
                    if key in seen:
                        continue
                    seen.add(key)
                    kb = _val(k, "EstimatedSize")
                    date = str(_val(k, "InstallDate") or "")
                    out.append({
                        "id": hashlib.sha1(f"{label}\\{sub}".encode()).hexdigest()[:12],
                        "name": name, "publisher": html.unescape(str(_val(k, "Publisher") or "")), "version": version,
                        "size": int(kb) * 1024 if isinstance(kb, int) and kb > 0 else None,
                        "installed": f"{date[:4]}-{date[4:6]}-{date[6:8]}" if re.fullmatch(r"\d{8}", date) else None,
                        "location": str(_val(k, "InstallLocation") or "").strip('" ') or None,
                        "shared": bool(SHARED.search(name)),
                        "msi": _val(k, "WindowsInstaller") == 1,
                        "cmd": str(cmd),
                    })
    out.sort(key=lambda a: (-(a["size"] or 0), a["name"].lower()))
    return out


def split_command(cmd, msi=False):
    """(program, arguments) from an uninstall command line, the way Windows reads it.
    Windows Installer apps get /X (remove) rather than /I (change or repair)."""
    cmd = cmd.strip()
    guid = re.search(r"\{[0-9A-Fa-f-]{36}\}", cmd)
    if re.match(r'^"?(?:[a-z]:\\[^"]*\\)?msiexec(\.exe)?"?\s', cmd, re.I) or (msi and guid and "msiexec" in cmd.lower()):
        return "msiexec.exe", f"/X{guid.group(0)}" if guid else cmd.split(None, 1)[1]
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        if end > 0:
            return cmd[1:end], cmd[end + 1:].strip()
    m = re.match(r"^(.+?\.exe)(\s.*)?$", cmd, re.I)
    if m:
        return m.group(1), (m.group(2) or "").strip()
    parts = cmd.split(None, 1)
    return parts[0], parts[1] if len(parts) > 1 else ""


def uninstall(app_id):
    """start the chosen app's own uninstaller; it and Windows ask the person to confirm"""
    app = next((a for a in installed() if a["id"] == app_id), None)
    if not app:
        raise LookupError("That app isn't installed any more.")
    exe, args = split_command(app["cmd"], app["msi"])
    import ctypes
    rc = ctypes.windll.shell32.ShellExecuteW(None, "open", exe, args or None, None, 1)
    if rc <= 32:
        raise OSError(f"Windows couldn't start {app['name']}'s uninstaller.")
    return app


def open_store_apps():
    """apps from the Microsoft Store aren't in this list: Windows Settings handles them"""
    os.startfile("ms-settings:appsfeatures")
