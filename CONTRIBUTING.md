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

## The launch film

`docs/video/film.html` is the launch film, drawn in code with a score made by Web Audio. Open it in a
browser to watch it, and run `python docs/video/record.py` to record `docs/Mise-launch.mp4` and the README
preview with Microsoft Edge. Nothing needs installing.
