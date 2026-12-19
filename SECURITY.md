# Security

Please report security problems privately, through GitHub's
[private vulnerability reporting](https://github.com/Ennyw/mise/security/advisories/new),
not in a public issue. Include what you found and how to reproduce it.

Only the latest version on `main` gets fixes.

## How Mise is built to be safe

**Your files.** Mise never deletes or overwrites a file. Every tidy is recorded before the first file moves,
so it can be undone even after a crash or power cut. A file that changed since the scan is refused. If any move
fails during a tidy you started, every move already made is reversed. Autopilot only moves files Mise is sure
about, waits until a file has been untouched for 45 seconds, and leaves files that are open in another program
where they are. Shortcuts, hidden and system files, and downloads still in progress are never touched. These
rules are covered by [`tests/test_core.py`](tests/test_core.py).

**Your privacy.** The AI models run on your own computer. After the one-time model download Mise works
offline and makes no network requests. Files stored only in the cloud (OneDrive Files On-Demand) are never
opened, so Mise never causes them to download. What Mise learns from your corrections is stored in
`~/.mise/memory.json` and never leaves your computer.

**The local app.** The interface is served on `127.0.0.1` only. Each launch makes a random token that every
request must carry, so other websites open in your browser can't talk to Mise. A strict Content-Security-Policy
stops the page loading anything from outside. Folder paths sent to the server are checked, and moves can only
go into subfolders of the folder being tidied.
