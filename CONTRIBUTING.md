# Contributing

Thanks for helping. Mise is small on purpose: plain Python, plain HTML, CSS and JavaScript, no build step.

## Run it from source

```powershell
git clone https://github.com/Ennyw/mise
cd mise
pip install -r requirements.txt     # optional: without it Mise sorts by file type only
python -m mise
```

Never test on your real folders. Make a folder of fake messy files and point Mise at it, with its settings
kept apart from yours:

```powershell
python demo/make_demo.py "C:\Temp\Messy Downloads"
$env:MISE_HOME = "C:\Temp\mise-home"
python -m mise
```

## Before you open a pull request

```powershell
python -m unittest discover tests
```

The tests need no AI models. Anything that changes how files are moved needs a test that shows nothing can be
lost, overwritten or left unrecoverable: see the `TryingToBreakIt` tests for the style.

## Ground rules

- Mise never deletes a file, never overwrites one, and never moves anything without a way back.
- Nothing leaves the user's computer. No analytics, no update pings, no remote fonts or scripts.
- Write interface text in plain words, in sentence case, saying what will happen.

## The AI

`mise/ai.py` runs the same two models in one of two ways: ONNX Runtime with the converted models (what the
Windows app ships), or PyTorch with the originals (running from source). To change what Mise asks the
models, edit `IMAGE_CATS`, `SUBJECTS` or `DOC_CATS`; the converted models carry a fingerprint of those
questions and refuse to load until they are converted again with `python tools/export_models.py`.

## The Windows app

`.github/workflows/release.yml` builds and tests the installer on every pull request that touches the AI or
packaging. Pushing a tag such as `v1.0.1` (matching `mise/__init__.py`) publishes it as a release. The files
are in `packaging/`: PyInstaller for `Mise.exe`, Inno Setup for `Mise-Setup.exe`.

## The launch film

`docs/video/film.html` is the launch film, drawn in code with a score made by Web Audio. Open it in a
browser to watch it, and run `python docs/video/record.py` to record `docs/Mise-launch.mp4` and the README
preview with Microsoft Edge. Nothing needs installing.
