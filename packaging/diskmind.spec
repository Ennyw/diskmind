# PyInstaller build of DiskMind.exe:  pyinstaller --noconfirm packaging/diskmind.spec
from PyInstaller.utils.hooks import collect_data_files

ROOT = SPECPATH + "/.."

a = Analysis(
    [ROOT + "/packaging/diskmind_app.py"],
    pathex=[ROOT],
    datas=[(ROOT + "/diskmind/web", "diskmind/web")] + collect_data_files("docx"),
    hiddenimports=["diskmind.server", "diskmind.window", "diskmind.ai", "diskmind.selftest", "diskmind.space", "diskmind.find", "diskmind.sky", "diskmind.apps", "onnxruntime", "tokenizers",
                   "pillow_heif", "pypdf", "docx", "diskmind.ocr", "winrt.windows.foundation", "winrt.windows.foundation.collections",
                   "winrt.windows.globalization", "winrt.windows.graphics.imaging", "winrt.windows.media.ocr",
                   "winrt.windows.storage.streams"],
    excludes=["torch", "transformers", "sklearn", "scipy", "tensorflow", "matplotlib", "pandas", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="DiskMind", icon=ROOT + "/diskmind/web/icon.ico",
          console=False, upx=False, version=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="DiskMind")
