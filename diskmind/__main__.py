"""DiskMind: put a folder in order.

  python -m diskmind                      open the app in its own window
  python -m diskmind --browser            open it in a normal browser tab instead
  python -m diskmind shortcut             add DiskMind to the Start Menu and Desktop (Windows)
  python -m diskmind plan  <folder>       print what would move where (changes nothing)
  python -m diskmind apply <folder>       scan and move in one go, then print how to undo
  python -m diskmind undo  [run-id]       undo the most recent run (or a specific one)
  python -m diskmind history              list past runs
  python -m diskmind learn <folder>       learn from how files are already arranged in a folder's subfolders
  add --no-ai to plan/apply to sort by file type only
"""
import os
import sys
import time
from collections import Counter

from . import core


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    use_ai = "--no-ai" not in args
    tab = "--browser" in args
    args = [a for a in args if a not in ("--no-ai", "--browser")]
    if not args or args[0] in ("ui", "app"):
        from .server import serve
        port = int(args[1]) if len(args) > 1 and args[0] in ("ui", "app") else 8765
        return serve(port, app=not tab)
    cmd = args[0]
    if cmd == "shortcut":
        from .window import make_shortcuts
        for p in make_shortcuts(desktop="--no-desktop" not in sys.argv):
            print("Made", p)
        return
    try:
        if cmd in ("plan", "apply") and len(args) == 2:
            last = [None]

            def progress(stage, done=0, total=0, **kw):
                if stage != last[0]:
                    print(f"  {stage}...", file=sys.stderr)
                    last[0] = stage
            plan = core.make_plan(args[1], progress=progress, use_ai=use_ai)
            folders = Counter(m["dest"].rsplit("/", 1)[0].split("/")[0] for m in plan["moves"])
            for m in plan["moves"]:
                new = m["dest"]
                flag = "  (not sure)" if m.get("unsure") else ""
                print(f"{m['src']}  ->  {new}{flag}\n    {m['why']}")
            print(f"\n{len(plan['moves'])} files into {len(folders)} folders: " +
                  ", ".join(f"{k} {v}" for k, v in folders.most_common()))
            if cmd == "apply":
                r = core.apply(plan["root"], plan["moves"])
                print(f"\nMoved {len(r['done'])} files. Undo with: python -m diskmind undo {r['id']}")
        elif cmd == "undo":
            runs = [r for r in core.history() if not r.get("undone")]
            rid = args[1] if len(args) > 1 else (runs[0]["id"] if runs else None)
            if not rid:
                sys.exit("Nothing to undo.")
            res = core.undo(rid)
            print(f"Put back {res['restored']} files in {res['root']}" +
                  (f"; skipped {len(res['skipped'])} that were already back or missing" if res["skipped"] else "") +
                  (f"; {len(res['stuck'])} still in use, so run undo again once they're closed" if res["stuck"] else ""))
        elif cmd == "history":
            for r in core.history():
                state = "undone" if r.get("undone") else "can undo"
                print(f"{r['id']}  {time.strftime('%d %b %H:%M', time.localtime(r['when']))}  "
                      f"{len(r['done']):4d} files  {r['root']}  [{state}]")
        elif cmd == "learn" and len(args) == 2:
            imgs, docs = core.learn_folder(args[1])
            print(f"DiskMind now remembers {imgs} images and {docs} documents.")
        else:
            sys.exit(__doc__)
    except core.SortError as e:
        sys.exit(f"Stopped: {e}")


if __name__ == "__main__":
    main()
