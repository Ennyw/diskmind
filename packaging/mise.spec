# PyInstaller build of Mise.exe:  pyinstaller --noconfirm packaging/mise.spec
from PyInstaller.utils.hooks import collect_data_files

ROOT = SPECPATH + "/.."

a = Analysis(
    [ROOT + "/packaging/mise_app.py"],
    pathex=[ROOT],
    datas=[(ROOT + "/mise/web", "mise/web")] + collect_data_files("docx"),
    hiddenimports=["mise.server", "mise.window", "mise.ai", "mise.selftest", "mise.space", "mise.find", "mise.apps", "onnxruntime", "tokenizers",
                   "pillow_heif", "pypdf", "docx"],
    excludes=["torch", "transformers", "sklearn", "scipy", "tensorflow", "matplotlib", "pandas", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Mise", icon=ROOT + "/mise/web/icon.ico",
          console=False, upx=False, version=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Mise")
