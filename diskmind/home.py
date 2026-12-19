"""Where DiskMind keeps its settings, history and caches: ~/.diskmind (or DISKMIND_HOME).

DiskMind used to be called Mise, and kept everything in ~/.mise. The first time DiskMind starts, that
folder is moved here, so settings, what the AI has learned and every past tidy (still undoable) carry over.
If the move can't happen yet (an old copy still running holds a file open), the old folder is used as it
is and the move is tried again next time.
"""
import os

OLD = os.path.join(os.path.expanduser("~"), ".mise")
NEW = os.path.join(os.path.expanduser("~"), ".diskmind")


def find_home(old=OLD, new=NEW):
    env = os.environ.get("DISKMIND_HOME") or os.environ.get("MISE_HOME")
    if env:
        return env
    if not os.path.exists(new) and os.path.isdir(old):
        try:
            os.rename(old, new)
        except OSError:
            return old
    return new


HOME = find_home()
