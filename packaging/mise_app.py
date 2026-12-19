"""Entry point of the Windows app (Mise.exe)."""
import os
import sys

if sys.stdout is None:          # a windowed app has no console: give prints somewhere harmless to go
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

if "--self-test" in sys.argv:
    from mise.selftest import run
    i = sys.argv.index("--self-test")
    sys.exit(run(sys.argv[i + 1] if len(sys.argv) > i + 1 else "mise-selftest.txt"))

from mise.__main__ import main  # noqa: E402

main()
