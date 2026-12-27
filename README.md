<div align="center">

<img src="diskmind/web/icon.svg" alt="" width="84">

# DiskMind

**Offline AI file organizer and disk cleaner for Windows.**

Find any file by describing it, like *bank letter from March* or *someone wearing sunglasses*. Tidy your Desktop, Downloads, Documents, Pictures, Videos and Music by what's actually inside each file. See what's filling your disk, and remove what you don't need. The AI runs on your own computer: nothing is uploaded, there's no account, tidying never deletes anything, and every move can be undone.

<sub>DiskMind was called Mise until version 1.7. Upgrading keeps your settings and history.</sub>

[![Download for Windows](https://img.shields.io/badge/%E2%AC%87%20Download%20for%20Windows-DiskMind--Setup.exe-111111?style=for-the-badge)](https://github.com/Ennyw/diskmind/releases/latest/download/DiskMind-Setup.exe)
[![Watch the film](https://img.shields.io/badge/%E2%96%B6%20Watch%20the%2048%20second%20film-555555?style=for-the-badge)](https://cdn.jsdelivr.net/gh/Ennyw/diskmind@main/docs/DiskMind-launch.mp4)

[![tests](https://github.com/Ennyw/diskmind/actions/workflows/ci.yml/badge.svg)](https://github.com/Ennyw/diskmind/actions/workflows/ci.yml)
[![windows app](https://github.com/Ennyw/diskmind/actions/workflows/release.yml/badge.svg)](https://github.com/Ennyw/diskmind/actions/workflows/release.yml)
![on-device AI](https://img.shields.io/badge/AI-on--device-black)
![works offline](https://img.shields.io/badge/works-offline-black)
![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-black)
![license](https://img.shields.io/badge/license-MIT-black)

<a href="https://cdn.jsdelivr.net/gh/Ennyw/diskmind@main/docs/DiskMind-launch.mp4"><img src="docs/launch-preview.gif" alt="From the launch film: a pile of 244 files streams into seven drawers while a counter of loose files drops to two" width="760"></a>

<sub>From the launch film: 244 files put away in seconds. Click for the whole film, with sound. Every file name in it is made up.</sub>

[Why DiskMind](#why-diskmind) · [How the AI works](#how-the-ai-works) · [Safety](#built-so-it-cant-lose-a-file) · [Install](#install) · [FAQ](#faq) · [Under the hood](#under-the-hood)

</div>

## Why DiskMind

Your Downloads folder is a pile because sorting it is boring, and file-type rules can't tell a screenshot from a holiday photo or an invoice from a CV. DiskMind can, because it reads what's inside.

| | |
|---|---|
| **On-device AI** | Two proven open models run on your processor through ONNX Runtime. No account, no API key, no cloud, no graphics card needed. The installer brings everything, so it works offline from the first minute. |
| **Understands content** | Images are sorted into screenshots, photos, memes, characters and avatars, logos, artwork, thumbnails, product shots, backgrounds and photos of documents. Documents into invoices, CVs, tickets, bank letters, coursework, scripts and more. |
| **Learns from you** | Move a file to a different drawer and DiskMind remembers. After a few examples, a classifier trained on your choices sorts the next ones your way. It trains on your PC in a fraction of a second. |
| **Shows you the whole sky** | Every file as a star, with files about the same thing close together. Search and the matches light up where they are. |
| **Names things properly** | `download (2).png` becomes `Website screenshot, 14 Dec 2026.png`. `document (3).pdf` becomes `Train ticket, 5 Dec 2026.pdf`. Good names, and camera names like `IMG_1234`, are left alone. |
| **One button** | Every loose file on your PC, in one place. *Tidy everything* puts away the ones DiskMind is sure about; the rest wait for you, with its three best guesses as one-click answers. |
| **Keep it tidy** | One switch. From then on, new files DiskMind is sure about put themselves away. Files that were already there wait for you. |
| **Find anything** | Type what you're looking for in your own words: *bank letter from March*, *someone wearing sunglasses*, *the zip I downloaded last week*. DiskMind searches every place at once by what's actually in each picture, the words inside screenshots and scans, what each document says, what a file was called before it was tidied, and when it arrived. If nothing matches, it says so rather than guessing. |
| **Finds the mess for you** | It looks through every folder on your drives and offers the ones where you keep a jumble of your own files. Folders inside apps and games are never offered. |
| **Space** | A map of every drive: the biggest folders and files as blocks you can click into, plus the largest files anywhere. Delete what you don't need, straight to the Recycle Bin. |
| **Apps** | Every installed app, biggest first, with its real size. Uninstall opens the app's own uninstaller, the same one Windows uses. |
| **Can't lose a file** | Tidying never deletes or overwrites, records every tidy before the first move, and undoes anything, even after a crash. [Details below.](#built-so-it-cant-lose-a-file) |

## Sky

![Sky: 426 files as glowing stars in named groups such as Recipe, Ticket, Bank and Sunset](docs/sky.jpg)

Folders tell you where a file is. Sky shows you what your files are about. DiskMind already reads each file to make search work, and Sky lays that out as a map: recipes in one place, bank letters in another, beach photos in a third, whatever folder they're in. Every file name in the picture is made up.

Each group is a constellation. *Save as wallpaper* gives you the whole sky the size of your screen, stars and lines only, so nobody learns a file name from it.

![A wallpaper made from the same files: blue, yellow, pink and orange constellations on a night sky](docs/wallpaper.jpg)

## How the AI works

```mermaid
flowchart LR
  A[New file] --> B{Exact copy<br>of another?}
  B -- yes --> D[Duplicates drawer]
  B -- no --> C{What kind?}
  C -- image --> E[CLIP ViT-B/32<br>looks at the picture]
  C -- document --> F[Text extracted<br>from PDF, Word, notes] --> G[MiniLM reads<br>the meaning]
  C -- anything else --> H[Drawer by file type]
  E --> I{Your own classifier<br>at least 60% sure?}
  G --> I
  I -- yes --> J[Your drawer]
  I -- no --> K{Model confident?}
  K -- yes --> L[Best drawer<br>and a better name]
  K -- no --> M[Needs you:<br>three one-click guesses]
```

1. **Zero-shot image understanding.** [CLIP](https://huggingface.co/openai/clip-vit-base-patch32) turns a picture into an embedding: a list of numbers that captures what it shows. DiskMind compares that with embeddings of short descriptions such as *"a screenshot of a website"* or *"a meme with text on top of a picture"*, and the closest description wins. No training on your files is needed for this. The same trick finds a one-word subject (*sunset*, *invoice*, *dog*) for naming.
2. **Semantic document understanding.** Text from the first pages of a PDF, Word file or note is embedded with [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) and matched against descriptions of each kind of document. The title for the new name comes from the document itself.
3. **Look-alikes go together.** If DiskMind is unsure about an image that is nearly identical to one it is sure about (a crop, another size, a re-save), the two embeddings are compared and the unsure one follows its twin.
4. **Few-shot learning from your corrections.** Every file you move to a different drawer is saved as an example: its embedding and where you put it, in `~/.diskmind/memory.json`. Once two drawers have three examples each, a small logistic-regression classifier is trained on them. When it's at least 60% sure, it overrules the general model.
5. **Search by what's in a picture.** CLIP's text encoder puts your words in the same space as the pictures, so *red car at the beach* can find a photo nobody ever named. Each match is judged against about 150 everyday descriptions (*a photo of a dog*, *a screenshot*, *a plain background*): a picture only counts if your words describe it better than those do, so a search with no real match returns nothing instead of the most average pictures.
6. **Reading words in pictures.** Find also reads the text inside screenshots, photographed receipts and scanned PDFs, using the text reader built into Windows, on your PC and in the languages Windows is set up for. It works through your pictures in the background, newest first, and reads each one once.
7. **Knowing when it doesn't know.** If no answer clearly wins, the file goes under *Needs you* instead of being guessed.

### The models

| Model | Job | In the app | Runs on |
|---|---|---|---|
| CLIP ViT-B/32 image encoder (OpenAI) | What a picture shows | 352 MB | Any 64-bit processor, through ONNX Runtime |
| CLIP ViT-B/32 text encoder (OpenAI) | Finding pictures from your words | 65 to 254 MB | Any 64-bit processor, through ONNX Runtime |
| all-MiniLM-L6-v2 (Sentence Transformers) | What a document is about | 90 MB | Any 64-bit processor, through ONNX Runtime |
| Your classifier | Sorting like you do | A few KB | Plain NumPy, trained on your PC |

The models are converted from the originals by [`tools/export_models.py`](tools/export_models.py) on every release. The release build checks that the converted models give the same answers as the originals on a mixed test set of screenshots, pages of text, captioned pictures, logos and photos, and on a dozen kinds of document. To keep the download small, their weights are stored at 8 bits and widened back to 32 when the app loads them, so they run at full speed. The smaller files ship only if they give the same answer on every test; if one didn't, that model would go out at a higher precision instead. The full report is attached to each release as `model-report.json`.

On a real 244-file, 1.2 GB desktop folder, DiskMind sorted everything into 60 folders in about 20 seconds, and undo restored every file byte for byte.

## Built so it can't lose a file

| DiskMind will never | Because |
|---|---|
| Delete anything by itself | Tidying never deletes: duplicates go to a drawer you check yourself. In Space, only what you choose is deleted, after you confirm, and it goes to the Recycle Bin so you can put it back |
| Delete what Windows or an app needs | Space refuses Windows, Program Files and app-data folders, anything inside an installed app or game, folders that hold one, your everyday places themselves and DiskMind's own files. Apps are removed only by their own uninstaller |
| Overwrite anything | Clashing names get a number: `notes (2).txt` |
| Move a file you didn't approve | Nothing moves until you click Tidy, unless you turned on Keep it tidy, and even then only new files it's sure about that have sat untouched for 45 seconds |
| Leave a half-finished mess | The undo record is written before the first file moves, so even a crash or power cut can be undone. If a move fails during a tidy you started, everything already moved goes back. If a file is in use when you undo, the rest go back and you can undo again for that one |
| Get stuck on a file you're using | Keep it tidy leaves files that are open in another program where they are and tidies the rest |
| Act on stale information | If a file changed since the scan, DiskMind refuses to move it |
| Touch what isn't loose | Folders, shortcuts, links, hidden and system files, and downloads still in progress stay where they are. So do Outlook, KeePass and virtual machine files, which their apps open by full path |
| Break Windows or a program | It refuses Windows, Program Files and app-data folders, the top of your Windows drive, program folders and code projects, and keeps every new path short enough for Windows |
| Download your cloud files | Files that live only in OneDrive are sorted by type without being opened |
| Send your files anywhere | The models run on your PC, and Find searches on your PC too. DiskMind makes no network requests and has no analytics, and its window is started so that it can't reach any address but DiskMind's own |

Every tidy is in History with an Undo button. These rules are covered by [the tests](tests/test_core.py), including ones that simulate a crash mid-tidy and a file locked by another program, and every release is tested by installing it, sorting made-up files with the AI, undoing, and uninstalling. DiskMind has also planned every folder on a whole PC, 2.5 million files in 287,000 folders, without one clash or overwrite.

## Install

**Windows 10 or 11 (64-bit):** download [**DiskMind-Setup.exe**](https://github.com/Ennyw/diskmind/releases/latest/download/DiskMind-Setup.exe) (about 220 MB) and run it. It installs for you only, without asking for admin rights, and adds DiskMind to the Start Menu and, unless you untick it, the Desktop. DiskMind opens straight away and starts reading your Desktop, Downloads, Documents, Pictures, Videos and Music. Reading changes nothing.

### Windows protected your PC

This appears because DiskMind isn't code-signed yet. To continue, choose **More info**, then **Run anyway**.

To check your download first, leave the installer closed and follow these steps:

1. Open the [release](https://github.com/Ennyw/diskmind/releases) for the
   exact version you downloaded. Save `SHA256SUMS.txt` beside `DiskMind-Setup.exe`.
2. Open PowerShell in that folder and run:

   ```powershell
   (Get-FileHash -Algorithm SHA256 -LiteralPath .\DiskMind-Setup.exe).Hash
   Select-String -SimpleMatch 'DiskMind-Setup.exe' -Path .\SHA256SUMS.txt
   ```

3. Compare all 64 characters against the installer entry, ignoring letter
   case. If the entry is missing or the hashes differ, stop and check the
   release and filename. A match confirms the file matches the published
   checksum. It does not verify the publisher's identity.
4. If you trust the release and choose to proceed, open the installer and
   select **More info → Run anyway**. Leave SmartScreen enabled.

Uninstalling removes the app but keeps `%USERPROFILE%\.diskmind` (settings, history and what DiskMind has learned), so past tidies can still be undone if you reinstall.

### From source (Windows, macOS, Linux)

You need Python 3.10 or newer.

```powershell
git clone https://github.com/Ennyw/diskmind
cd diskmind
pip install -r requirements.txt
python -m diskmind
```

From source, DiskMind runs the original models with PyTorch, downloading them once (about 700 MB). To run the converted ONNX versions instead (no PyTorch needed), unzip `diskmind-models.zip` from the [latest release](https://github.com/Ennyw/diskmind/releases/latest) into `~/.diskmind/models` and `pip install onnxruntime tokenizers`. Without any AI packages DiskMind still works, sorting by file type.

On macOS and Linux, tidying, undo and Find work the same. Space, Apps and reading the words in pictures are only on Windows.

`python -m diskmind shortcut` adds it to the Start Menu and Desktop. To try it on fake files first: `python demo/make_demo.py "C:\Temp\Messy Downloads"`, then *Add another folder* at the bottom of the home screen.

<details>
<summary><b>Command line</b></summary>

```powershell
python -m diskmind plan  "C:\Users\you\Downloads"     # show what would move where; changes nothing
python -m diskmind apply "C:\Users\you\Downloads"     # scan and move in one go
python -m diskmind undo                               # undo the most recent run
python -m diskmind history                            # list past runs
python -m diskmind learn "D:\Photos sorted by hand"   # learn from folders you've already organised
```

Add `--no-ai` to `plan` or `apply` to sort by file type only. Set `DISKMIND_HOME` to keep settings and history somewhere else.

</details>

## FAQ

**Does it need a graphics card?** No. The app runs both models on the processor. From source, PyTorch uses an NVIDIA card if you have one.

**Does it send my files anywhere?** No. Everything happens on your PC. The installed app makes no network requests at all.

**What if it gets something wrong?** Change it before tidying with one click, or undo afterwards. Either way DiskMind learns from the correction.

**Which folders does it touch?** Your everyday places (Desktop, Downloads, Documents, Pictures, Videos, Music) plus any you add, and only loose files at the top of them. Open a place and choose *Stop looking after* to leave it out. In Pictures, image drawers sit at the top (Pictures\Screenshots), and videos in Videos or music in Music stay put. It creates subfolders there and moves files into them.

**Why "DiskMind"?** It's an AI that understands what's on your disk: what each file is, where it belongs, and what's taking up the space. Until version 1.7 it was called Mise.

![DiskMind in dark mode: 27 loose files in Downloads flowing into 9 drawers, the newest image, and the Keep it tidy switch](docs/flow.jpg)

<table>
<tr>
<td width="50%"><img src="docs/drawers.jpg" alt="Drawers open to show each file, its new name and why it's going there"><br><sub><b>Every move explained.</b> Each file shows its new name and why the AI chose that drawer.</sub></td>
<td width="50%"><img src="docs/tidy.jpg" alt="A folder after tidying, in the light theme"><br><sub><b>Light and dark themes.</b> A folder after tidying.</sub></td>
</tr>
</table>

## Under the hood

```
diskmind/
  core.py        planning, safe apply, rollback, undo, history, learning (standard library only)
  ai.py          CLIP + MiniLM on ONNX Runtime or PyTorch, and the classifier that learns from you
  ocr.py         reads the words inside pictures, with Windows' own text reader
  server.py      local app server on 127.0.0.1: folder watcher, scan queue, Keep it tidy, per-launch token
  window.py      the app window, one copy at a time, shortcuts
  selftest.py    end-to-end check every release runs: AI, tidy, undo
  web/           the interface: plain HTML, CSS and JavaScript, no build step, nothing from a CDN
tools/           model conversion and accuracy check
packaging/       Windows app (PyInstaller) and installer (Inno Setup)
tests/           safety tests that need no AI models
docs/video/      the launch film, drawn in code and rendered frame by frame
```

The interface only listens on `127.0.0.1`. Each launch makes a random token that every request must carry, so other websites in your browser can't talk to DiskMind, it answers only to this computer's own address, and a strict Content-Security-Policy stops the page loading anything from outside. Releases are built and tested by [GitHub Actions](.github/workflows/release.yml) from this repository.

```powershell
python -m unittest discover tests
```

## Contributing

Bug reports and ideas are welcome in [Issues](https://github.com/Ennyw/diskmind/issues). See [CONTRIBUTING.md](CONTRIBUTING.md) to run DiskMind from source and [SECURITY.md](SECURITY.md) to report a security problem privately. Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Licence

[MIT](LICENSE). CLIP is released by OpenAI under the MIT licence and all-MiniLM-L6-v2 under Apache 2.0.
