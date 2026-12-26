# Security

Please report security problems privately, through GitHub's
[private vulnerability reporting](https://github.com/Ennyw/diskmind/security/advisories/new),
not in a public issue. Include what you found and how to reproduce it.

Only the latest version on `main` gets fixes.

## How DiskMind is built to be safe

**Your files.** Tidying never deletes or overwrites a file; in Space, only what you choose goes, to the Recycle Bin. Every tidy is recorded before the first file moves,
so it can be undone even after a crash or power cut. A file that changed since the scan is refused. If any move
fails during a tidy you started, every move already made is reversed; any that can't be yet stay in History to undo. Autopilot only moves files DiskMind is sure
about, waits until a file has been untouched for 45 seconds, and leaves files that are open in another program
where they are. Shortcuts, hidden and system files, and downloads still in progress are never touched. These
rules are covered by [`tests/test_core.py`](tests/test_core.py).

**Your privacy.** The AI models run on your own computer. After the one-time model download DiskMind works
offline and makes no network requests. Files stored only in the cloud (OneDrive Files On-Demand) are never
opened, so DiskMind never causes them to download. What DiskMind learns from your corrections is stored in
`~/.diskmind/memory.json` and never leaves your computer. Find keeps short extracts of your documents, and the words
it read in pictures, in `~/.diskmind/find.json`, and drops them when the file is gone.

**The local app.** The interface is served on `127.0.0.1` only. Each launch makes a random token that every
request must carry, so other websites open in your browser can't talk to DiskMind. Requests for any other host name
are refused, so a site can't get in by pointing its own name at your PC. The app window is started with name lookups and
proxies turned off, so the browser engine can't contact anyone either. A strict Content-Security-Policy
stops the page loading anything from outside. Folder paths sent to the server are checked, and moves can only
go into subfolders of the folder being tidied.
