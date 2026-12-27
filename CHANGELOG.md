# Changelog

## Unreleased

**Sky: see everything you have at once.** Every file is a star, and files about the same thing sit together, named
after what they share. Type in the search box and the matches light up where they are. Click a star to see the file, or
press *Watch it fill up* to see your files arrive in the order you got them. It uses what Find already knows, so it's
ready in seconds, works offline and moves nothing.
Each group is drawn as a constellation, and *Save as wallpaper* turns your sky into a picture for your desktop, with no
file names on it.

## 1.8.0 (2026-12-26)

**Find reads the words inside your pictures.** Search for something that only appears in a screenshot, a
photographed receipt or a scanned PDF and it turns up, with the words quoted. It uses the text reader built into
Windows, on your PC, in the languages Windows is set up for.

**Safer tidying and undo**
- If a new file arrived while you were choosing drawers, your choices could be applied to the wrong file, giving
  one file another's name. Choices now follow the file itself, and files you haven't seen stay put.
- Undo carries on past a file that's open in another program, and the rest can be undone later. It used to stop
  there with no explanation. It also waits for an unplugged drive instead of using itself up.
- A full disk or power cut at the wrong moment could destroy the undo record. It's now replaced in one step.
- *Keep it tidy* leaves files alone once you've undone moving them. It used to move them straight back.
- A long number in a file name, as in `file-1700000000000-1234567890 a.png`, could freeze a scan for minutes.
- Links stay put, and so do Outlook, KeePass and virtual machine files, because apps open those by their full path.
- Files a browser or download manager is still filling in are left until they're finished.
- Space refuses a folder that has an installed app anywhere inside it.

**Safer all round**
- The libraries that open your pictures and PDFs are up to date. The old ones had many known security holes.
- DiskMind's window can't reach the internet at all now. The browser engine inside it could contact its maker.
- A website pointing its own address at your PC can no longer read DiskMind's page or thumbnails.
- Find forgets what was in a file once the file is gone.

**Also new**
- Drawers for books, fonts, emails, calendars, torrents, disk images and CAD drawings, and many more file types in the
  existing ones, camera raw photos included (#2).
- The Space map works from the keyboard: Tab to it, arrows to move, Enter to go inside, Backspace to go up (#3).
- From source, tidying and Find run on macOS and Linux, and the tests run on both (#5).
- DiskMind says so when the AI isn't running. The newest `tokenizers` package had been turning it off silently for
  people running from source; both old and new versions work now.
- Thumbnails no longer show the wrong picture after a rescan, and a stray "null" is gone from Space.

## 1.7.2 (2026-12-24)

- The installer adds a Desktop shortcut unless you untick it, and shows DiskMind's own icon.
- The download is half the size: about 220 MB instead of 442 MB. The AI models' weights are now stored at 8 bits and widened back when DiskMind
  loads them, so sorting and searching run at the same speed. The release build ships them only if they
  give the same answer as the originals on every test picture, document and search.
- The *Keep it tidy* switch and the icon on the orange card sit in the corner again, not over the text.
- Running from source without the AI packages works again: Find no longer needs numpy to start, and
  searches names, places and dates until the AI is installed. (The Windows app always includes numpy,
  so it wasn't affected.)
- The tests run twice on every push: once with nothing installed, to prove DiskMind works without AI,
  and once with numpy and Pillow, so the AI's own logic is tested too.

## 1.7.1 (2026-12-19)

- Upgrading from Mise with its window still open now moves your settings and history straight away. The
  installer closes the app's window as well as the app (only that window: your own Edge is never touched),
  because an open window kept `~/.mise` in use and DiskMind carried on from the old folder until a restart.
- The release build's upgrade test now leaves the old app window open, the way people really upgrade.

## 1.7.0 (2026-12-19)

**Mise is now DiskMind.**

The old name clashed with a popular developer tool, so people searching for it couldn't find it. DiskMind
says what it is: an AI that understands what's on your disk.

- Upgrading just works. The installer replaces Mise with DiskMind, removes the old program folder and
  shortcuts, and your settings, what the AI has learned and every past tidy (still undoable) move from
  `~/.mise` to `~/.diskmind` the first time DiskMind starts.
- The release build now tests that upgrade: it installs the real Mise 1.6.0, adds history, upgrades to
  DiskMind, and checks the old folder is gone and the history moved.
- New screenshots and a re-rendered launch film, with demo files only.
- `tools/screenshots.py` retakes the README screenshots by clicking through the app in a headless Edge,
  with nothing to install.

Entries below are from when it was called Mise.

## 1.6.0 (2026-12-19)

**A glass look.**

- Panels are frosted glass: translucent, blurred, lit along the top edge, so the background shows
  through instead of sitting behind flat boxes.
- A new background graphic: loose files gather on the left and fan out into drawers on the right, the
  thing Mise does, drawn as ribbons of colour and fine lines. It is hidden if Windows is set to reduce
  transparency.
- The Space map's blocks are tinted glass panes, and the coloured cards carry soft rings.
- Line icons on the tabs and on every button: Tidy, Undo, Delete, Show in folder, Open, Uninstall and
  more. Still no emojis anywhere.
- Find compares pictures with a wider set of descriptions, so a search like *invoice* no longer picks
  website screenshots.

## 1.5.0 (2026-12-19)

**Find pictures by what's in them.**

- Mise now ships CLIP's text encoder, the other half of the model that already looks at your pictures.
  Find compares your words with what's actually in each image, so *someone wearing sunglasses*,
  *a monkey* or *money* finds the right pictures even when they're called `IMG_0042.jpg`.
- A search with no real match finds nothing, rather than whichever pictures are most average: each
  match has to beat about 150 everyday descriptions of pictures.
- Short words match whole words, so *car* no longer finds *Cardano* and *cat* no longer finds *Catalyst*.
- Each picture's embedding is kept between runs, so pictures are only looked at once.
- The release build checks the converted text encoder ranks pictures exactly as the original does, and
  ships the smaller 8-bit version only if it does. The installed app's self-test checks picture search too.

## 1.4.0 (2026-12-19)

**Find anything, see what's taking up room, and clear it out.**

- **Find:** type what you're looking for in your own words (*bank letter from March*, *cat picture*,
  *zip from last week*) in the box at the top. Mise searches every place at once by what the AI saw in each
  file, its name now and before it was tidied, and when it arrived. Kinds of file ("video", "pdf") and
  times ("last month", "2023") narrow the results. It runs on your PC like everything else.
- **Mise finds the mess for you:** once a day it looks through every folder on your drives (names and
  sizes only, in about a minute) and offers folders where you keep a jumble of your own files. Folders
  inside apps and games are never offered.
- **Space:** a map of each drive, biggest first, that you can click into, plus the largest files anywhere.
  Delete moves what you choose to the Recycle Bin after you confirm. Windows, program and app-data folders,
  anything inside an installed app or game, your everyday places themselves and Mise's own files are refused.
- **Apps:** every installed app with its size (measured from the drive map when the app doesn't say).
  Uninstall opens the app's own uninstaller; apps from the Microsoft Store open in Windows Settings.
- Tidying itself still never deletes anything.

## 1.3.0 (2026-12-19)

**Nothing to set up. One button.**

- Mise now finds your everyday places by itself: Desktop, Downloads, Documents, Pictures, Videos and
  Music, wherever Windows keeps them (OneDrive included). No more adding folders. Places Mise must not
  sort, like a code project, are skipped quietly.
- A new home screen shows every loose file on your PC at once, with one **Tidy everything** button.
  Open any place to check where each file is going first, if you like.
- Per-folder Autopilot is now one **Keep it tidy** switch. It only puts away files that arrive after you
  turn it on; files already there wait for *Tidy everything*. It starts off, including for anyone who
  had Autopilot on, because it now reaches more places.
- In Pictures, image drawers sit at the top (`Pictures\Screenshots`, not `Pictures\Images\Screenshots`).
  Videos already in Videos and music already in Music stay put.
- A place you stop looking after stays off, even though it's an everyday place. *Add another folder*
  is still there, at the bottom.

## 1.2.0 (2026-12-19)

**Names that read like a person wrote them.**

- `download (3).png` becomes `Zombie character, 24 Sep 2022.png`: what it is, then the day it arrived,
  rather than `2022-09-24 zombie character.png`.
- The one-word subject is only used when the AI is fairly sure of it, so no more `jacket character` or
  `thumbnail meme`. Otherwise it's just `Character` or `Meme`.
- A copy never takes the original's name: `Booking (1).webp` no longer becomes `Booking.webp` while the
  original becomes `Booking (2).webp`.
- No date is added when there's nothing better to call a file, and camera names (`IMG_1234`, `DSC_0042`,
  `PXL_…`) are left alone.
- Canva's `Untitled design` and `Untitled (1600 × 900px)` count as names that say nothing, and get a
  real name.
- Browser full-page captures (`screencapture-booking-…`) become `Booking screenshot, 24 Sep 2022.png`.
- Files kept together as a design project keep matching names.
- The reason shown for each file reads better: "Looks like a cat character", not "a character of a cat".

## 1.1.0 (2026-12-19)

**Fewer files it isn't sure about.** On a real 304-file test set the pile that needs you went from 33
files to 14, and the files it is sure about are more often right.

- **Two new drawers:** *Characters & avatars* (profile pictures, cartoon and pixel-art characters, NFT art)
  and *Backgrounds & textures* (patterns, wallpapers, paper and marble, skies). Most of the unsure images
  were one of these, with no drawer to go to.
- **Clearer descriptions** for the image model: famous-face memes, tweet and chat screenshots, everyday
  photos, AI art, posters, circular and text logos.
- **Better name clues:** `Screen_Shot_…`, `pfp`, `avatar`, X profile-picture sizes, `wallpaper`,
  `texture`, `DALL·E`, `Midjourney`.
- **Look-alikes go together:** an unsure image that is nearly identical to one Mise is sure about follows it.

## 1.0.4 (2026-12-19)

Found by having Mise plan every folder on a whole PC (2.5 million files in 287,000 folders) without
moving anything. It never planned an overwrite or a clash; these are the gaps it did find.

- **Hidden and system files are left alone.** At the top of a drive Mise would have planned to move
  Windows boot and swap files. Anything Windows marks hidden or system is now never touched.
- **Won't tidy where it shouldn't.** Windows, Program Files, ProgramData and app-data folders, the top of
  your Windows drive, a program's own folder (one with .dll files) and code projects are refused, with
  the reason shown.
- **Paths always fit.** A long file name in a deep folder could make a new path longer than Windows
  allows, which stopped the whole Tidy (safely: everything was put back). Mise now shortens such names
  to fit, and leaves a file be if no name would fit.

## 1.0.3 (2026-12-19)

- **A better first time estimate.** Before Mise has measured your computer, it now guesses from how fast
  the installed app really runs, rather than a faster developer setup, so the very first big scan
  doesn't promise less time than it takes.

## 1.0.2 (2026-12-19)

- **Time left while scanning.** A big folder now shows "About 2 minutes left" under the progress bar and
  in the corner. Mise remembers how fast your computer handled each step last time, so even the first
  guess fits your machine, and it corrects itself as the scan goes. Short scans never flash it.

## 1.0.1 (2026-12-19)

- **Finds your real Desktop and Documents.** When Windows keeps them in OneDrive, 1.0.0 could pick the
  empty `C:\Users\you\Desktop` instead and find nothing to tidy. Mise now asks Windows where each folder
  really is, and moves an existing 1.0.0 setup over by itself.
- Tested on copies of real folders: tidied with the AI and undone, every file back byte for byte, and a
  file held open by another program leaves everything where it was.

## 1.0.0 (2026-12-19)

The first release, with a one-click Windows installer.

- **Mise-Setup.exe**: installs for you only, with no admin rights, Python or downloads needed. The AI
  comes with it, converted to ONNX, and runs on any processor through ONNX Runtime.
- **Every release is tested as you'd get it**: GitHub Actions installs it, sorts made-up files with the AI,
  tidies, undoes, checks every file is back byte for byte, and uninstalls. The converted models only ship
  if they sort test images and documents the same way as the originals.
- **Watches Downloads and Desktop** and scans new files as they arrive. Add any other folder.
- **Looks inside files** with two AI models running on your own computer: CLIP for images, MiniLM
  for documents. Nothing is uploaded.
- **Tidy in one click**, with every move shown first, as a flow from loose files into drawers.
- **Autopilot** per folder: files Mise is sure about are put away by themselves once they've settled.
- **Better names** for files called `download (2)` or `IMG_1234`, **exact duplicates** set aside,
  **design projects** kept together, and **learning** from every correction.
- **Undo anything** from History, even after a crash mid-tidy.
- **Its own window**, one copy at a time, with Start Menu and Desktop shortcuts.
- **An opening animation**: the pile of files sweeps into a folder. Skipped by a click or a key, and
  never shown with reduced motion.
- **Safe with OneDrive**: cloud-only files are never opened, so they are never downloaded.
- Dark and light themes, keyboard navigation, reduced motion respected.
