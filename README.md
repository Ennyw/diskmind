<div align="center">

<img src="mise/web/icon.svg" alt="" width="84">

# Mise

**Every file in its place, without lifting a finger.**
Mise watches your Downloads and Desktop, looks inside each new file with AI that runs on your own computer, and puts it where it belongs. Every move can be undone.

Free and open source. Nothing is uploaded: after a one-time model download it works offline.

[![Watch the launch film](https://img.shields.io/badge/%E2%96%B6%20Watch%20the%2048%20second%20film-111111?style=for-the-badge)](docs/Mise-launch.mp4)
[![Try it](https://img.shields.io/badge/Try%20it-python%20--m%20mise-555555?style=for-the-badge)](#try-it)

[![tests](https://github.com/Ennyw/mise/actions/workflows/ci.yml/badge.svg)](https://github.com/Ennyw/mise/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-black)
![runs offline](https://img.shields.io/badge/runs-offline-black)
![license](https://img.shields.io/badge/license-MIT-black)

<a href="docs/Mise-launch.mp4"><img src="docs/launch-preview.gif" alt="From the launch film: a pile of 244 files sweeps into seven drawers while a counter of loose files drops to two" width="760"></a>

<sub>From the launch film: 244 files put away in seconds. Click for the whole film, with sound. Every file name in it is made up.</sub>

[What it does](#what-it-does) · [Safety](#what-it-will-never-do) · [Try it](#try-it) · [How it decides](#how-it-decides) · [Under the hood](#under-the-hood)

</div>

The name comes from *mise en place*, the kitchen habit of having everything in its place before you start.

![Mise in dark mode: 27 loose files in Downloads flowing into 9 drawers, the newest image, one file that needs a decision and the Autopilot switch](docs/flow.jpg)

## What it does

- **Watches for you.** Mise keeps an eye on Downloads and Desktop (or any folder you add) and scans new files as they land. Half-finished downloads and hidden system files are ignored.
- **Autopilot, if you want it.** Turn it on per folder and files Mise is sure about get put away by themselves, once they've sat untouched for 45 seconds. Files it isn't sure about wait for you. Each autopilot run shows up with an Undo button and in History.
- **Reads images.** A local [CLIP](https://huggingface.co/openai/clip-vit-base-patch32) model sorts pictures into screenshots, photos, logos, artwork, memes, thumbnails, product shots and photos of documents.
- **Reads documents.** Text from PDFs, Word files and notes is matched with [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) to invoices, CVs, tickets, bank letters, school work, scripts and more.
- **Fixes useless names.** `download (2).png` becomes `2026-12-14 website screenshot.png`, and `document (3).pdf` becomes `2026-12-05 Train ticket.pdf`. Good names are left alone.
- **Keeps design projects together.** `logo.psd` and its exports `logo.png` and `logo.jpg.png` land in one project folder instead of being split by file type.
- **Finds exact duplicates** by content, keeps the original, and sets the copies aside in a `_Duplicates` drawer for you to check. Nothing is deleted.
- **Learns from you.** When you move a file to a different drawer before putting things away, Mise remembers and sorts similar files your way next time.
- **Asks only when it has to.** Files it isn't sure about are listed under *Needs you*, each with its three best guesses as one-click buttons. They stay where they are until you choose.

![Drawers open to show each file, its new name and why it's going there](docs/drawers.jpg)

## What it will never do

| | |
|---|---|
| Delete anything | Duplicates go to a drawer you check yourself |
| Overwrite anything | Clashing names get a number: `notes (2).txt` |
| Move a file you didn't approve | Nothing moves until you click Tidy, unless you turned Autopilot on for that folder. Even then, only files Mise is sure about move |
| Leave a half-finished mess | If a move fails part-way, every move already made is reversed. The undo record is written before the first file moves, so even a crash or power cut can be undone |
| Get stuck on a file you're using | Autopilot leaves files that are open in another program where they are and tidies the rest |
| Download your cloud files | Files that live only in OneDrive (Files On-Demand) are sorted by type without being opened |
| Act on stale information | If a file changed since the scan, Mise refuses and asks you to scan again |
| Send your files anywhere | The models run locally; after the one-time model download it works offline |

Every applied run is logged in `~/.mise/history` and can be undone from the History panel or with `python -m mise undo`. These rules are covered by the tests in [`tests/test_core.py`](tests/test_core.py).

## Try it

You need Python 3.10 or newer.

```powershell
git clone https://github.com/Ennyw/mise
cd mise
pip install -r requirements.txt
python -m mise
```

Mise opens in its own window and starts looking through Downloads and Desktop straight away. Looking changes nothing. Close the window and Mise stops.

To start it like any other app, add it to the Start Menu and Desktop:

```powershell
python -m mise shortcut
```

Or double-click `Mise.bat`. Add `--browser` to open it in a normal browser tab instead.

**Why a window and not an installer?** Mise's interface is plain HTML drawn by the browser engine already on your computer (Edge comes with Windows), opened in app mode: no tabs, no address bar, its own separate profile. That keeps Mise to a few hundred kilobytes with nothing to install beyond Python, and the same code runs on Windows, macOS and Linux. Only one copy runs at a time: starting it again brings back the open window. Shortcuts already on your Desktop are always left where they are.

The first scan downloads the two models (about 700 MB, once). To keep them off drive C:, create `~/.mise/config.json` containing `{"hf_home": "D:/models"}`. Without the AI packages installed, Mise still works and sorts by file type.

**Try it on fake files first.** This makes a folder of 27 messy made-up files to experiment on. Add it with *Add a folder*, and remove Downloads and Desktop with *Stop watching* if you only want to play:

```powershell
python demo/make_demo.py "C:\Temp\Messy Downloads"
```

Folders to watch and autopilot settings live in `~/.mise/config.json`. Set the `MISE_HOME` environment variable to keep Mise's settings and history somewhere else.

![A folder after tidying, in the light theme](docs/tidy.jpg)

### From the command line

```powershell
python -m mise plan  "C:\Users\you\Downloads"     # show what would move where; changes nothing
python -m mise apply "C:\Users\you\Downloads"     # scan and move in one go
python -m mise undo                               # undo the most recent run
python -m mise history                            # list past runs
python -m mise learn "D:\Photos sorted by hand"   # learn from folders you've already organised
```

Add `--no-ai` to `plan` or `apply` to sort by file type only.

## How it decides

For each loose file in the folder (subfolders are left alone):

1. **Duplicates.** Files with the same size are hashed (SHA-256). Identical ones keep the oldest copy, and on a tie the name without `(1)` or `copy`.
2. **File type** gives the starting drawer: Images, Documents, Videos, Design/Photoshop and so on.
3. **Images and documents** are looked at by the models. Their choice is used in this order:
   - a drawer learned from your corrections, if that classifier is at least 60% sure;
   - a clear hint in the filename (`logo`, `thumbnail`, `invoice`, …);
   - the model's guess, if confident;
   - otherwise *Not sure*, left in a general drawer for you to place.
4. **Design projects.** Files sharing a name with a design source file (`.psd`, `.aep`, `.prproj`, `.ai`, `.blend`, `.fig`, `.xd`) are grouped into `Design projects/<name>`.
5. **Names.** Only generic names (`download`, `untitled`, `IMG_1234`, `image (4)`) are renamed, to `date + what it is`.

Learning uses a small logistic-regression classifier over the model embeddings of files you corrected. It switches on once it has at least 3 examples in each of 2 drawers. The examples are stored in `~/.mise/memory.json` and never leave your computer.

## Under the hood

```
mise/
  core.py      planning, safe apply, rollback, undo, history, learning (stdlib only)
  ai.py        CLIP + MiniLM: image and document understanding, the learned classifier
  server.py    local web app on 127.0.0.1: folder watcher, scan queue, autopilot, per-launch access token
  window.py    the app window, one copy at a time, Start Menu and Desktop shortcuts
  web/         the interface: plain HTML, CSS and JavaScript, no build step, no CDN
tests/         safety tests that need no AI models
demo/          generator for a folder of fake messy files
docs/video/    the launch film: drawn in code, recorded with Edge (see CONTRIBUTING.md)
```

The web app only listens on `127.0.0.1`. Each launch creates a random token that every request must carry, so other websites open in your browser can't talk to it. A strict Content-Security-Policy stops the page from loading anything from outside.

On a real 244-file, 1.2 GB desktop folder, a GTX 1050 Ti scanned and sorted everything into 60 folders in about 20 seconds, and undo restored every file byte for byte.

```powershell
python -m unittest discover tests
```

## Contributing

Bug reports and ideas are welcome in [Issues](https://github.com/Ennyw/mise/issues). See [CONTRIBUTING.md](CONTRIBUTING.md) to run Mise from source, and [SECURITY.md](SECURITY.md) to report a security problem privately. Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Licence

[MIT](LICENSE)
