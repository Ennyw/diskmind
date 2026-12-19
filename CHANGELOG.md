# Changelog

## 1.0.0 (2026-12-19)

The first release, with a one-click Windows installer.

- **Mise-Setup.exe**: installs for you only, with no admin rights, Python or downloads needed. The AI
  comes with it, converted to ONNX and compressed, and runs on any processor through ONNX Runtime.
- **Every release is tested as you'd get it**: GitHub Actions installs it, sorts made-up files with the AI,
  tidies, undoes, checks every file is back byte for byte, and uninstalls. The compressed models only ship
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
