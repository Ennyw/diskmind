"""Safety tests for DiskMind's core. No AI models needed: run with  python -m unittest discover tests"""
import os as _os
import tempfile as _tempfile

# Never touch the real ~/.diskmind (or move a real ~/.mise) from the tests: use a throwaway home.
_os.environ["DISKMIND_HOME"] = _os.environ.get("DISKMIND_TEST_HOME") or _tempfile.mkdtemp(prefix="diskmind-test-")

import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from diskmind import core


def write(root, name, data=b"x", age_days=0):
    p = os.path.join(root, name)
    with open(p, "wb") as f:
        f.write(data)
    t = time.time() - age_days * 86400
    os.utime(p, (t, t))
    return p


def read_bytes(p):
    with open(p, "rb") as f:
        return f.read()


def snapshot(root):
    out = {}
    for dp, _, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            out[os.path.relpath(p, root)] = read_bytes(p)
    return out



def _ai_or_skip(test):
    """the AI module, or skip: it needs numpy and Pillow, which the safety tests don't"""
    try:
        from diskmind import ai
        return ai
    except ImportError:
        test.skipTest("numpy and Pillow aren't installed")

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="diskmind-test-")
        self.root = os.path.join(self.tmp, "Downloads")
        os.makedirs(self.root)
        self.hist = mock.patch.object(core, "HISTORY", os.path.join(self.tmp, "history"))
        self.hist.start()

    def tearDown(self):
        self.hist.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def plan(self):
        return core.make_plan(self.root, use_ai=False)

    def dest(self, plan, src):
        return next(m["dest"] for m in plan["moves"] if m["src"] == src)


class Planning(Base):
    def test_sorts_by_type_and_changes_nothing(self):
        write(self.root, "report.pdf", b"pdf")
        write(self.root, "song.mp3", b"mp3")
        write(self.root, "setup.exe", b"exe")
        before = snapshot(self.root)
        p = self.plan()
        self.assertEqual(snapshot(self.root), before, "planning must not touch the disk")
        self.assertEqual(self.dest(p, "report.pdf"), "Documents/report.pdf")
        self.assertEqual(self.dest(p, "song.mp3"), "Audio/song.mp3")
        self.assertEqual(self.dest(p, "setup.exe"), "Installers/setup.exe")

    def test_common_types_have_a_drawer(self):
        want = {"trip.avif": "Images/Other images", "IMG_1.CR2": "Images/Photos", "app.ico": "Images/Logos & icons",
                "novel.epub": "Books", "rig.fbx": "3D", "film.srt": "Videos", "film.mkv": "Videos", "dentist.ics": "Calendar & contacts",
                "linux.torrent": "Torrents", "Inter.ttf": "Fonts", "note.eml": "Emails", "budget.xlsm": "Spreadsheets",
                "setup.msix": "Installers", "plan.dwg": "Design/CAD", "odd.zzz": "Other"}
        for i, n in enumerate(want):
            write(self.root, n, bytes([i]) * (i + 1))
        p = self.plan()
        self.assertEqual({n: self.dest(p, n).rsplit("/", 1)[0] for n in want}, want)

    def test_files_an_app_opens_by_their_path_stay_put(self):
        for n in ("Outlook.pst", "Passwords.kdbx", "machine.vdi"):
            write(self.root, n)
        self.assertEqual(self.plan()["moves"], [])

    def test_only_loose_files_and_skips_hidden_and_system(self):
        os.makedirs(os.path.join(self.root, "Already sorted"))
        write(os.path.join(self.root, "Already sorted"), "keep.pdf")
        write(self.root, "desktop.ini")
        write(self.root, ".hidden")
        write(self.root, "~$lockfile.docx")
        write(self.root, "a.txt")
        self.assertEqual([m["src"] for m in self.plan()["moves"]], ["a.txt"])

    def test_duplicates_keep_the_oldest_original(self):
        write(self.root, "photo.png", b"same", age_days=5)
        write(self.root, "photo (1).png", b"same", age_days=1)
        p = self.plan()
        self.assertTrue(self.dest(p, "photo (1).png").startswith("_Duplicates/"))
        self.assertFalse(self.dest(p, "photo.png").startswith("_Duplicates/"))

    def test_duplicate_tie_prefers_the_clean_name(self):
        a = write(self.root, "logo (1).png", b"same")
        b = write(self.root, "logo.png", b"same")
        t = os.path.getmtime(a)
        os.utime(b, (t, t))
        p = self.plan()
        self.assertTrue(self.dest(p, "logo (1).png").startswith("_Duplicates/"))

    def test_same_size_different_content_is_not_a_duplicate(self):
        write(self.root, "a.txt", b"aaaa")
        write(self.root, "b.txt", b"bbbb")
        self.assertFalse(any(m["dest"].startswith("_Duplicates") for m in self.plan()["moves"]))

    def test_generic_names_without_a_label_keep_their_name_and_copy_suffixes_go(self):
        write(self.root, "download (3).png", b"1")
        write(self.root, "holiday (1).jpg", b"2")
        p = self.plan()
        self.assertEqual(self.dest(p, "download (3).png"), "Images/Other images/download.png")     # no date for nothing
        self.assertEqual(self.dest(p, "holiday (1).jpg"), "Images/Other images/holiday.jpg")

    def test_name_clashes_get_a_number_never_overwrite(self):
        write(self.root, "notes.txt", b"1")
        write(self.root, "notes (1).txt", b"2")
        os.makedirs(os.path.join(self.root, "Documents"))
        write(os.path.join(self.root, "Documents"), "notes.txt", b"existing")
        dests = sorted(m["dest"] for m in self.plan()["moves"])
        self.assertEqual(dests, ["Documents/notes (1).txt", "Documents/notes (2).txt"])   # the copy never takes the original's name

    def test_design_sources_stay_with_their_exports(self):
        write(self.root, "Poster.psd", b"psd")
        write(self.root, "Poster.png", b"png")
        write(self.root, "Poster.jpg.png", b"png2")
        write(self.root, "other.png", b"o")
        p = self.plan()
        for f in ("Poster.psd", "Poster.png", "Poster.jpg.png"):
            self.assertTrue(self.dest(p, f).startswith("Design projects/Poster/"), f)
        self.assertEqual(self.dest(p, "other.png"), "Images/Other images/other.png")

    def test_project_folder_names_are_windows_safe(self):
        write(self.root, "ido pass .prproj", b"p")
        write(self.root, "ido pass .mp4", b"v")
        p = self.plan()
        self.assertIsNone(core.bad_dest(self.dest(p, "ido pass .prproj")))

    def test_screenshots_by_name(self):
        write(self.root, "Screenshot 2026-01-01 120000.png", b"s")
        self.assertTrue(self.dest(self.plan(), "Screenshot 2026-01-01 120000.png").startswith("Images/Screenshots/"))


class SafeNames(unittest.TestCase):
    def test_bad_destinations_are_rejected(self):
        for d in ["", "file.txt", "../escape/file.txt", "Docs/../../x.txt", "C:/Windows/x.txt", "/abs/x.txt",
                  "Docs /x.txt", "Docs./x.txt", "Do<cs/x.txt", "CON/x.txt", "Docs//x.txt", "Docs/nul.txt"]:
            self.assertIsNotNone(core.bad_dest(d), d)

    def test_good_destinations_pass(self):
        for d in ["Documents/a.pdf", "Images/Logos & icons/logo.png", "Uni/Year 2/essay (2).docx"]:
            self.assertIsNone(core.bad_dest(d), d)

    def test_safe_part(self):
        self.assertEqual(core.safe_part('  my: "draft"?. '), "my draft")
        self.assertEqual(core.safe_part("aux"), "Untitled")
        self.assertEqual(core.safe_part("..."), "Untitled")
        self.assertIsNone(core.bad_dest(core.safe_part("a" * 119 + " b") + "/x.txt"))      # cut on a space


class ApplyAndUndo(Base):
    def fill(self):
        write(self.root, "a.pdf", b"a", 3)
        write(self.root, "b.png", b"b", 2)
        write(self.root, "b (1).png", b"b", 1)
        write(self.root, "download.zip", b"z", 1)
        write(self.root, "Logo.psd", b"p")
        write(self.root, "Logo.png", b"l")

    def test_round_trip_restores_everything_exactly(self):
        self.fill()
        before = snapshot(self.root)
        r = core.apply(self.root, self.plan()["moves"])
        self.assertEqual(len(r["done"]), 6)
        self.assertFalse(any(os.path.isfile(os.path.join(self.root, f)) for f in before), "files should have moved")
        self.assertEqual(sorted(snapshot(self.root).values()), sorted(before.values()), "no content lost or changed")
        res = core.undo(r["id"])
        self.assertEqual(res["restored"], 6)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual([e.name for e in os.scandir(self.root) if e.is_dir()], [], "created folders are removed")

    def test_undo_keeps_folders_that_hold_other_files(self):
        os.makedirs(os.path.join(self.root, "Documents"))
        write(os.path.join(self.root, "Documents"), "mine.pdf", b"m")
        write(self.root, "new.pdf", b"n")
        r = core.apply(self.root, self.plan()["moves"])
        core.undo(r["id"])
        self.assertTrue(os.path.isfile(os.path.join(self.root, "Documents", "mine.pdf")))

    def test_undo_twice_is_refused(self):
        write(self.root, "a.pdf")
        r = core.apply(self.root, self.plan()["moves"])
        core.undo(r["id"])
        with self.assertRaises(core.SortError):
            core.undo(r["id"])

    def test_undo_never_overwrites_a_file_put_back_by_hand(self):
        write(self.root, "a.pdf", b"original")
        r = core.apply(self.root, self.plan()["moves"])
        write(self.root, "a.pdf", b"new file with the same name")
        res = core.undo(r["id"])
        self.assertEqual(res["skipped"], ["a.pdf"])
        self.assertEqual(read_bytes(os.path.join(self.root, "a.pdf")), b"new file with the same name")
        self.assertEqual(read_bytes(os.path.join(self.root, "Documents", "a.pdf")), b"original")

    def test_refuses_if_a_file_changed_since_the_scan(self):
        write(self.root, "a.pdf", b"one")
        p = self.plan()
        write(self.root, "a.pdf", b"changed!")
        before = snapshot(self.root)
        with self.assertRaises(core.SortError):
            core.apply(self.root, p["moves"])
        self.assertEqual(snapshot(self.root), before)

    def test_refuses_if_destination_appeared(self):
        write(self.root, "a.pdf", b"one")
        p = self.plan()
        os.makedirs(os.path.join(self.root, "Documents"))
        write(os.path.join(self.root, "Documents"), "a.pdf", b"someone else's")
        with self.assertRaises(core.SortError):
            core.apply(self.root, p["moves"])
        self.assertTrue(os.path.isfile(os.path.join(self.root, "a.pdf")))

    def test_refuses_edits_that_escape_or_collide(self):
        write(self.root, "a.pdf", b"a")
        write(self.root, "b.pdf", b"b")
        for bad in ("../outside/a.pdf", "C:/Windows/a.pdf", "Docs /a.pdf"):
            moves = self.plan()["moves"]
            moves[0]["dest"] = bad
            with self.assertRaises(core.SortError, msg=bad):
                core.apply(self.root, moves)
        moves = self.plan()["moves"]
        moves[1]["dest"] = moves[0]["dest"].upper()
        with self.assertRaises(core.SortError):
            core.apply(self.root, moves)
        self.assertEqual(sorted(os.listdir(self.root)), ["a.pdf", "b.pdf"])

    def test_skipped_files_stay_put(self):
        write(self.root, "a.pdf")
        write(self.root, "b.pdf", b"b")
        moves = self.plan()["moves"]
        moves[0]["skip"] = True
        core.apply(self.root, moves)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "a.pdf")))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "Documents", "b.pdf")))

    def test_failure_part_way_rolls_everything_back(self):
        self.fill()
        before = snapshot(self.root)
        real, calls = core.move_file, []

        def flaky(a, b):
            calls.append(a)
            if len(calls) == 4:
                raise OSError("disk unplugged")
            return real(a, b)
        with mock.patch.object(core, "move_file", side_effect=flaky):
            with self.assertRaises(core.SortError) as cm:
                core.apply(self.root, self.plan()["moves"])
        self.assertIn("put back", str(cm.exception))
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual([e.name for e in os.scandir(self.root) if e.is_dir()], [])
        self.assertEqual(core.history(self.root), [], "a rolled-back run isn't recorded")

    def test_history_lists_runs_for_a_folder(self):
        write(self.root, "a.pdf")
        r = core.apply(self.root, self.plan()["moves"])
        h = core.history(self.root)
        self.assertEqual([x["id"] for x in h], [r["id"]])
        self.assertEqual(core.read_json(os.path.join(core.HISTORY, r["id"] + ".json"))["done"][0]["src"], "a.pdf")


class Learning(Base):
    def test_only_real_corrections_are_learned(self):
        moves = [
            {"src": "a.png", "dest": "Images/Photos/a.png", "proposed": "Images/Other images/a.png", "kind": "image",
             "emb": [0.1, 0.2], "size": 1},
            {"src": "b.png", "dest": "Images/Memes/b.png", "proposed": "Images/Memes/b.png", "kind": "image", "emb": [0.3], "size": 1},
            {"src": "c.png", "dest": "Images/Memes/renamed.png", "proposed": "Images/Memes/c.png", "kind": "image", "emb": [0.3], "size": 1},
            {"src": "d.zip", "dest": "Stuff/d.zip", "proposed": "Archives/d.zip", "kind": "type", "size": 1},
            {"src": "e.png", "dest": "Uni/e.png", "proposed": "Images/e.png", "kind": "image", "emb": [0.5], "size": 1, "skip": True},
        ]
        saved = {}
        fake = mock.MagicMock()
        fake.load_memory.return_value = {"image": [], "doc": []}
        fake.save_memory.side_effect = lambda m: saved.update(m)
        with mock.patch.dict("sys.modules", {"diskmind.ai": fake}), mock.patch("diskmind.ai", fake, create=True):
            from diskmind import core as c
            n = c.learn_from(moves)
        self.assertEqual(n, 1)
        self.assertEqual([x["label"] for x in saved["image"]], ["Images/Photos"])

    def test_a_drawer_in_pictures_is_the_same_drawer_elsewhere(self):
        move = {"src": "a.png", "dest": "Screenshots/a.png", "proposed": "Photos/a.png", "kind": "image", "emb": [0.1], "size": 1}
        fake = mock.MagicMock()
        fake.load_memory.return_value = mem = {"image": [], "doc": []}
        with mock.patch.dict("sys.modules", {"diskmind.ai": fake}), mock.patch("diskmind.ai", fake, create=True):
            core.learn_from([move])
        self.assertEqual([x["label"] for x in mem["image"]], ["Images/Screenshots"])


class AutoScanRules(unittest.TestCase):
    def test_half_downloaded_and_hidden_files_are_not_loose(self):
        for name in ("movie.mp4.crdownload", "setup.exe.part", "a.tmp", "~$report.docx", ".DS_Store", "desktop.ini",
                     "DiskMind.lnk", "Spotify.url"):
            self.assertFalse(core.loose(name), name)
        for name in ("movie.mp4", "report.docx", "photo.jpg"):
            self.assertTrue(core.loose(name), name)

    def test_autopilot_runs_are_marked_in_history(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        root = os.path.join(tmp, "box")
        os.makedirs(root)
        with open(os.path.join(root, "notes.txt"), "w") as fh:
            fh.write("hello")
        with mock.patch.object(core, "HISTORY", os.path.join(tmp, "history")):
            plan = core.make_plan(root, use_ai=False)
            run = core.apply(root, plan["moves"], auto=True)
            self.assertTrue(core.read_json(os.path.join(tmp, "history", run["id"] + ".json"))["auto"])
            core.undo(run["id"])
        self.assertTrue(os.path.exists(os.path.join(root, "notes.txt")))


class TryingToBreakIt(Base):
    """the worst cases: crashes, files in use, odd names. Nothing may be lost, overwritten or left unrecoverable."""

    def files(self):
        for i, n in enumerate(["a.pdf", "b.mp3", "c.zip", "d.txt"]):
            write(self.root, n, bytes([i]) * (i + 1), age_days=1)
        return snapshot(self.root)

    def test_a_crash_mid_run_can_still_be_undone(self):
        before = self.files()
        real, calls = core.move_file, [0]

        def crash_on_third(a, b):
            calls[0] += 1
            if calls[0] == 3:
                raise KeyboardInterrupt("power cut")      # not an ordinary error: no rollback runs
            real(a, b)
        with mock.patch.object(core, "move_file", crash_on_third):
            with self.assertRaises(KeyboardInterrupt):
                core.apply(self.root, self.plan()["moves"])
        runs = core.history()
        self.assertEqual(len(runs), 1)                   # the record was written before anything moved
        self.assertFalse(runs[0]["finished"])
        core.undo(runs[0]["id"])
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(sorted(os.listdir(self.root)), sorted(before))   # and no empty drawers left behind

    def test_a_file_in_use_stops_a_manual_tidy_and_changes_nothing(self):
        before = self.files()
        real = core.move_file

        def locked(a, b):
            if os.path.basename(a) == "c.zip":
                raise PermissionError(32, "The file is being used by another process")
            real(a, b)
        with mock.patch.object(core, "move_file", locked):
            with self.assertRaises(core.SortError):
                core.apply(self.root, self.plan()["moves"])
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(sorted(os.listdir(self.root)), sorted(before))   # no empty folders left behind
        self.assertEqual(core.history(), [])

    def test_autopilot_skips_a_file_in_use_and_moves_the_rest(self):
        before = self.files()
        real = core.move_file

        def locked(a, b):
            if os.path.basename(a) == "c.zip":
                raise PermissionError(32, "The file is being used by another process")
            real(a, b)
        with mock.patch.object(core, "move_file", locked):
            r = core.apply(self.root, self.plan()["moves"], auto=True, best_effort=True)
        self.assertEqual([x["src"] for x in r["failed"]], ["c.zip"])
        self.assertTrue(os.path.exists(os.path.join(self.root, "c.zip")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "Archives")))   # its folder wasn't left empty
        core.undo(r["id"])
        self.assertEqual(snapshot(self.root), before)

    def test_autopilot_skips_a_file_that_changed_since_the_scan(self):
        self.files()
        plan = self.plan()
        write(self.root, "d.txt", b"edited just now")
        r = core.apply(self.root, plan["moves"], auto=True, best_effort=True)
        self.assertEqual([x["src"] for x in r["failed"]], ["d.txt"])
        self.assertEqual(read_bytes(os.path.join(self.root, "d.txt")), b"edited just now")

    def test_odd_names_survive_a_round_trip(self):
        names = ["café résumé ☕.pdf", "a" * 150 + ".txt", "report.final.v2.docx", "no extension", "#1 & co's (draft).pdf"]
        for i, n in enumerate(names):
            write(self.root, n, bytes([i]) * 3, age_days=1)
        before = snapshot(self.root)
        r = core.apply(self.root, self.plan()["moves"])
        self.assertEqual(len(r["done"]), len(names))
        core.undo(r["id"])
        self.assertEqual(snapshot(self.root), before)

    def test_undo_never_overwrites_a_new_file_in_the_old_spot(self):
        self.files()
        r = core.apply(self.root, self.plan()["moves"])
        write(self.root, "a.pdf", b"a different new file")
        res = core.undo(r["id"])
        self.assertIn("a.pdf", res["skipped"])
        self.assertEqual(read_bytes(os.path.join(self.root, "a.pdf")), b"a different new file")
        self.assertEqual(read_bytes(os.path.join(self.root, *self.dest_of(r, "a.pdf").split("/"))), bytes([0]))

    def lock(self, name):
        """name is open in another program: it can't be moved from anywhere"""
        real = core.move_file

        def locked(a, b):
            if os.path.basename(a) == name:
                raise PermissionError(13, "The file is being used by another process")
            real(a, b)
        return mock.patch.object(core, "move_file", locked)

    def test_undo_carries_on_past_a_file_in_use_and_can_be_finished_later(self):
        before = self.files()
        r = core.apply(self.root, self.plan()["moves"])
        with self.lock("c.zip"):
            res = core.undo(r["id"])
        self.assertEqual((res["restored"], res["stuck"]), (3, ["c.zip"]))
        self.assertFalse(core.history()[0]["undone"])            # still there to finish
        self.assertEqual(core.undo(r["id"])["restored"], 1)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(set(core.put_back(self.root)), set(before))

    def test_a_tidy_that_cannot_be_fully_put_back_stays_in_history(self):
        before = self.files()
        real, fail = core.move_file, [False]

        def bad(a, b):
            if os.path.basename(a) == "c.zip":
                fail[0] = True
            if fail[0] and os.path.basename(a) in ("c.zip", "a.pdf"):       # c.zip stops the tidy; a.pdf then won't go back
                raise PermissionError(13, "in use")
            real(a, b)
        with mock.patch.object(core, "move_file", bad):
            with self.assertRaises(core.SortError) as cm:
                core.apply(self.root, self.plan()["moves"])
        self.assertNotIn("Everything was put back", str(cm.exception))
        runs = core.history()
        self.assertEqual([m["src"] for m in runs[0]["done"]], ["a.pdf"])
        core.undo(runs[0]["id"])
        self.assertEqual(snapshot(self.root), before)

    def test_a_full_disk_never_costs_the_undo_record(self):
        before = self.files()
        real, calls = core.write_json, [0]

        def full(path, data, indent=None):
            calls[0] += 1
            if calls[0] > 1:
                raise OSError(28, "No space left on device")
            real(path, data, indent)
        with mock.patch.object(core, "write_json", full):
            r = core.apply(self.root, self.plan()["moves"])
        core.undo(r["id"])
        self.assertEqual(snapshot(self.root), before)

    def test_nothing_moves_if_the_undo_record_cannot_be_written(self):
        before = self.files()
        with mock.patch.object(core, "write_json", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(core.SortError):
                core.apply(self.root, self.plan()["moves"])
        self.assertEqual(snapshot(self.root), before)

    def test_a_half_written_file_never_replaces_a_whole_one(self):
        p = os.path.join(self.tmp, "x.json")
        core.write_json(p, {"a": 1})
        with self.assertRaises(TypeError):
            core.write_json(p, {"a": object()})
        self.assertEqual(core.read_json(p), {"a": 1})
        self.assertEqual([n for n in os.listdir(self.tmp) if n.endswith(".tmp")], [])

    def test_undo_waits_for_an_unplugged_drive(self):
        before = self.files()
        r = core.apply(self.root, self.plan()["moves"])
        os.rename(self.root, self.root + "-away")
        with self.assertRaises(core.SortError):
            core.undo(r["id"])
        os.rename(self.root + "-away", self.root)
        core.undo(r["id"])
        self.assertEqual(snapshot(self.root), before)

    def test_moving_never_replaces_a_file_that_appears_at_the_last_moment(self):
        a, b = write(self.root, "a.pdf", b"a"), write(self.root, "b.pdf", b"b")
        with mock.patch.object(core.os.path, "lexists", return_value=False):      # it wasn't there a moment ago
            with self.assertRaises(OSError):
                core.move_file(a, b)
        self.assertEqual((read_bytes(a), read_bytes(b)), (b"a", b"b"))

    def test_a_file_named_like_a_drawer_does_not_block_the_tidy(self):
        write(self.root, "Documents", b"a file, not a folder")
        write(self.root, "a.pdf", b"a")
        before = snapshot(self.root)
        r = core.apply(self.root, self.plan()["moves"])
        self.assertEqual(self.dest_of(r, "a.pdf"), "Documents (2)/a.pdf")
        core.undo(r["id"])
        self.assertEqual(snapshot(self.root), before)

    def test_links_and_downloads_in_progress_stay_put(self):
        write(self.root, "film.mkv", b"half a film")
        write(self.root, "film.mkv.aria2", b"progress")
        write(self.root, "report.pdf", b"")                      # Firefox: an empty stand-in...
        write(self.root, "xY3kQ.pdf.part", b"half a report")     # ...while the real thing arrives
        real = write(self.root, "real.txt", b"r")
        try:
            os.symlink(real, os.path.join(self.root, "link.txt"))
        except OSError:
            pass                                                 # Windows without the right to make links
        self.assertEqual([m["src"] for m in self.plan()["moves"]], ["real.txt"])

    def test_a_locked_file_does_not_stop_the_scan(self):
        write(self.root, "a.zip", b"1234")
        write(self.root, "b.zip", b"1234")
        with mock.patch.object(core, "sha256", side_effect=PermissionError(13, "in use")):
            self.assertEqual(len(self.plan()["moves"]), 2)

    def test_a_long_number_in_a_name_does_not_hang_the_scan(self):
        t = time.time()
        self.assertFalse(core.generic("file-1700000000000-1234567890123456789 a"))
        self.assertTrue(core.generic("image (12) - copy") is False and core.generic("image_20240101-12 (3)"))
        self.assertLess(time.time() - t, 1)

    def dest_of(self, record, src):
        return next(m["dest"] for m in record["done"] if m["src"] == src)

    def test_cloud_only_files_are_recognised(self):
        class St: st_file_attributes = 0x400000
        class Local: st_file_attributes = 0x20
        self.assertTrue(core.cloud_only(St()))
        self.assertFalse(core.cloud_only(Local()))


class LearningAndVision(unittest.TestCase):
    """the parts of the AI that need no model: what DiskMind learns from you, and how it prepares a picture"""

    def setUp(self):
        try:
            import numpy  # noqa: F401
            from PIL import Image  # noqa: F401
            os.environ.setdefault("DISKMIND_BACKEND", "onnx")       # don't load PyTorch just for this
            from diskmind import ai
            self.ai = ai
        except ImportError:
            self.skipTest("numpy and Pillow aren't installed")

    def test_learns_two_folders_from_a_few_examples(self):
        import numpy as np
        rnd = np.random.default_rng(1)
        a, b = self.ai.normalize(rnd.normal(size=512)), self.ai.normalize(rnd.normal(size=512))
        X = [self.ai.normalize(v + rnd.normal(scale=.02, size=512)) for v in [a] * 4 + [b] * 4]
        clf = self.ai.learned_classifier([{"emb": list(x), "label": lab} for x, lab in zip(X, ["Art"] * 4 + ["Memes"] * 4)])
        p = clf.predict_proba([self.ai.normalize(a + rnd.normal(scale=.02, size=512))])[0]
        self.assertEqual(clf.classes_[p.argmax()], "Art")
        self.assertGreater(p.max(), .6)                           # sure enough to be used (core needs 60%)

    def test_needs_two_folders_with_three_examples(self):
        self.assertIsNone(self.ai.learned_classifier([{"emb": [1.0, 0.0], "label": "Art"}] * 5))

    def test_picture_is_prepared_like_clip_expects(self):
        from PIL import Image
        x = self.ai.clip_pixels(Image.new("RGB", (1280, 720), (255, 255, 255)))
        self.assertEqual(x.shape, (3, 224, 224))
        self.assertAlmostEqual(float(x[0, 0, 0]), (1 - 0.48145466) / 0.26862954, places=4)


class UserFolders(unittest.TestCase):
    """Windows can keep Desktop/Documents in OneDrive while an empty C:\\Users\\you\\Desktop still exists"""

    def setUp(self):
        from diskmind import server
        self.server = server
        self.tmp = tempfile.mkdtemp(prefix="diskmind-test-")
        self.empty, self.real, self.dl = (os.path.join(self.tmp, n) for n in ("Desktop", "OneDrive-Desktop", "Downloads"))
        for d in (self.empty, self.real, self.dl):
            os.makedirs(d)
        self.cfg = os.path.join(self.tmp, "config.json")
        legacy = {"Desktop": self.empty, "Downloads": self.dl}
        real = {"Desktop": self.real, "Downloads": self.dl}
        self.patches = [mock.patch.object(server, "CONFIG", self.cfg),
                        mock.patch.object(server, "legacy_place", legacy.get),
                        mock.patch.object(server, "unix_folder", lambda name: None),
                        mock.patch.object(server, "windows_folder", real.get)]
        for pt in self.patches:
            pt.start()

    def tearDown(self):
        for pt in self.patches:
            pt.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_first_run_watches_the_real_desktop(self):
        self.assertEqual(self.server.watched(), [self.dl, self.real])

    def test_a_1_0_0_config_moves_to_the_real_desktop(self):
        with open(self.cfg, "w") as f:
            json.dump({"watch": [self.dl, self.empty], "autopilot": [self.empty]}, f)
        self.assertEqual(self.server.watched(), [self.dl, self.real])
        cfg = self.server.load_config()
        self.assertNotIn("autopilot", cfg)                 # per-folder Autopilot became one "Keep it tidy" switch
        self.assertFalse(cfg["keep_tidy"]["on"])           # it reaches more places now, so it starts off

    def test_folders_you_chose_are_kept_and_everyday_places_join_them(self):
        other = os.path.join(self.tmp, "Projects")
        os.makedirs(other)
        with open(self.cfg, "w") as f:
            json.dump({"watch": [other]}, f)
        self.assertEqual(self.server.watched(), [other, self.dl, self.real])

    def test_an_everyday_place_you_turned_off_stays_off(self):
        with open(self.cfg, "w") as f:
            json.dump({"watch": [self.dl], "skipped": [self.real]}, f)
        self.assertEqual(self.server.watched(), [self.dl])

    def test_keep_tidy_only_touches_files_that_arrive_after_it_is_on(self):
        from diskmind import server
        now = time.time()
        moves = [{"src": "old.png", "dest": "Images/old.png", "mtime": now - 3600, "arrived": now - 3600, "size": 1, "unsure": False},
                 {"src": "new.png", "dest": "Images/new.png", "mtime": now - 120, "arrived": now - 120, "size": 1, "unsure": False}]
        f = {"path": self.dl, "name": "Downloads", "plan": {"moves": moves}}
        with open(self.cfg, "w") as fh:
            json.dump({"watch": [self.dl], "keep_tidy": {"on": True, "since": now - 600}}, fh)
        seen = {}
        with mock.patch.object(server.core, "apply", side_effect=lambda root, ms, **kw: seen.setdefault("ms", ms) and
                               {"id": "x", "done": [m for m in ms if not m["skip"]], "failed": []}), \
                mock.patch.object(server, "enqueue"):
            server.auto_put_away(f)
        self.assertEqual({m["src"]: m["skip"] for m in seen["ms"]}, {"old.png": True, "new.png": False})

    def test_known_places_has_no_repeats(self):
        self.assertEqual(self.server.known_places(), [self.dl, self.real])


class TimeLeft(unittest.TestCase):
    """the 'About 2 minutes left' estimate shown while a big folder is scanned"""

    def setUp(self):
        from diskmind import eta
        self.eta, self.now = eta, [0.0]
        self.clock = eta.Eta({"Looking at images": 0.1, eta.WAKE: 5.0}, clock=lambda: self.now[0])

    def test_first_guess_uses_remembered_speeds(self):
        self.clock.update("Reading files", 0, 1000, work={"Looking at images": 1000, self.eta.WAKE: 1})
        self.assertAlmostEqual(self.clock.left(), 5.0 + 100.0)

    def test_live_speed_takes_over(self):
        self.clock.update("Reading files", work={"Looking at images": 1000})
        self.clock.update("Looking at images", 0, 1000)
        self.now[0] = 10.0
        self.clock.update("Looking at images", 200, 1000)      # really 0.05 s an image, not 0.1
        self.assertAlmostEqual(self.clock.left(), 800 * 0.05)

    def test_items_done_before_a_step_starts_dont_count_as_instant(self):
        self.clock.update("Reading files", work={"Looking at images": 1000})
        self.clock.update("Looking at images", 100, 1000)       # the first batch finished while the AI woke up
        self.now[0] = 10.0
        self.clock.update("Looking at images", 300, 1000)
        self.assertAlmostEqual(self.clock.left(), 700 * 0.05)

    def test_waking_counts_down(self):
        self.clock.update("Reading files", work={self.eta.WAKE: 1})
        self.clock.update(self.eta.WAKE)
        self.now[0] = 3.0
        self.assertAlmostEqual(self.clock.left(), 2.0)

    def test_unknown_step_says_nothing(self):
        self.clock.update("Downloading the AI models (first run only, about 700 MB)")
        self.assertIsNone(self.clock.left())

    def test_learns_this_computers_speed(self):
        self.clock.update("Reading files", work={"Looking at images": 100})
        self.clock.update("Looking at images", 0, 100)
        self.now[0] = 30.0
        self.clock.update("Looking at images", 100, 100)
        self.clock.update("Done")
        self.assertAlmostEqual(self.clock.learned()["Looking at images"], 0.5 * 0.1 + 0.5 * 0.3)

    def test_plain_words(self):
        w = self.eta.words
        self.assertEqual([w(None), w(2), w(23), w(70), w(130), w(4000), w(11000)],
                         [None, "Almost done", "About 25 seconds left", "About a minute left",
                          "About 2 minutes left", "About an hour left", "About 3 hours left"])

    def test_planner_reports_its_work(self):
        tmp = tempfile.mkdtemp(prefix="diskmind-test-")
        try:
            for n, name in enumerate(("a.png", "b.jpg", "c.pdf", "d.zip")):
                write(tmp, name, b"x" * (10 + n))
            write(tmp, "e.png", b"same")
            write(tmp, "f.png", b"same")
            seen = []
            core.make_plan(tmp, progress=lambda st, d=0, t=0, **kw: seen.append(kw.get("work")), use_ai=False)
            self.assertEqual(next(x for x in seen if x), {"Checking for duplicates": 2})
            by_size = {}
            for e in os.scandir(tmp):
                by_size.setdefault(e.stat().st_size, []).append(e)
            self.assertEqual(core.expected_work(by_size, True),
                             {"Checking for duplicates": 2, "Looking at images": 4, "Sorting images": 4,
                              "Reading documents": 1, "Waking up the AI": 1})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class StaysOutOfTheWay(Base):
    """found by planning every folder on a whole PC: system files, program folders and very long paths"""

    @unittest.skipUnless(os.name == "nt", "Windows file flags")
    def test_hidden_and_system_files_are_never_moved(self):
        import ctypes
        for name, flag in (("bootmgr", 0x2 | 0x4), ("secret.txt", 0x2)):
            write(self.root, name, b"boot")
            ctypes.windll.kernel32.SetFileAttributesW(os.path.join(self.root, name), flag)
        write(self.root, "photo.png", b"png")
        self.assertEqual([m["src"] for m in core.make_plan(self.root, use_ai=False)["moves"]], ["photo.png"])

    @unittest.skipUnless(os.name == "nt", "Windows system folders")
    def test_windows_and_program_folders_are_refused(self):
        sysroot = os.path.join(self.tmp, "Windows")
        os.makedirs(os.path.join(sysroot, "System32"))
        write(os.path.join(sysroot, "System32"), "kernel.txt")
        with mock.patch.dict(os.environ, {"SystemRoot": sysroot}):
            self.assertIsNotNone(core.protected(os.path.join(sysroot, "System32")))
            with self.assertRaises(core.SortError):
                core.make_plan(os.path.join(sysroot, "System32"), use_ai=False)
            with self.assertRaises(core.SortError):
                core.validate(os.path.join(sysroot, "System32"), [])

    @unittest.skipIf(os.name == "nt", "macOS and Linux folders")
    def test_unix_system_and_settings_folders_are_refused(self):
        home = os.path.join(self.tmp, "home")
        with mock.patch.dict(os.environ, {"HOME": home}), mock.patch.object(core.tempfile, "gettempdir", lambda: "/nowhere"), \
                mock.patch.object(core, "SYSTEM_TOPS", ("/usr", "/etc", "/private/etc")):
            for d in ("/", "/usr/lib", "/etc", os.path.join(home, ".config", "app"), os.path.join(home, "Library", "Mail"),
                      os.path.join(home, "Pictures", "Photos Library.photoslibrary", "originals")):
                self.assertIsNotNone(core.protected(d), d)
            for d in ("Downloads", "Library/Mobile Documents/com~apple~CloudDocs"):
                self.assertIsNone(core.protected(os.path.join(home, d)), d)

    @unittest.skipIf(os.name == "nt", "Windows can't hold these names")
    def test_names_windows_could_not_hold_can_be_tidied(self):
        for i, n in enumerate(("Lunch 12:30?.txt", "trailing .", 'say "hi".pdf')):
            write(self.root, n, bytes([i]))
        before = snapshot(self.root)
        r = core.apply(self.root, self.plan()["moves"])
        self.assertEqual(len(r["done"]), 3)
        core.undo(r["id"])
        self.assertEqual(snapshot(self.root), before)

    def test_program_and_code_folders_are_refused(self):
        write(self.root, "game.exe")
        write(self.root, "engine.dll")
        self.assertIn("program", core.protected(self.root))
        os.remove(os.path.join(self.root, "engine.dll"))
        os.makedirs(os.path.join(self.root, ".git"))
        self.assertIn("code project", core.protected(self.root))

    def test_downloads_is_fine(self):
        write(self.root, "a.pdf")
        self.assertIsNone(core.protected(self.root))

    def test_long_names_are_shortened_to_fit(self):
        long = "q" * 200 + ".pdf"
        write(self.root, long)
        m = core.make_plan(self.root, use_ai=False)["moves"][0]
        full = os.path.join(self.root, *m["dest"].split("/"))
        self.assertLessEqual(len(full), core.MAX_PATH)
        self.assertTrue(m["dest"].endswith(".pdf"))
        before = snapshot(self.root)
        core.apply(self.root, [m])
        self.assertEqual(sorted(snapshot(self.root).values()), sorted(before.values()))

    def test_a_folder_too_deep_for_any_new_path_is_left_alone(self):
        deep = self.root
        while len(deep) < 240:                 # 240 + "\\Documents\\x.pdf" leaves no room for a name
            deep = os.path.join(deep, "d" * max(1, min(20, 239 - len(deep))))
        try:
            os.makedirs(deep)
            write(deep, "x.pdf")
        except OSError:
            self.skipTest("this file system won't make a path that deep")
        self.assertEqual(core.make_plan(deep, use_ai=False)["moves"], [])

    def test_too_long_destination_is_refused(self):
        write(self.root, "a.pdf")
        m = core.make_plan(self.root, use_ai=False)["moves"][0]
        m["dest"] = "Documents/" + "z" * 250 + ".pdf"
        with self.assertRaises(core.SortError):
            core.validate(self.root, [m])

    def test_design_project_grouping_never_makes_a_clash(self):
        moves = [{"src": "logo.psd", "dest": "Design/Photoshop/logo.psd"},
                 {"src": "logo.png", "dest": "Images/A/logo.png"},
                 {"src": "logo (1).png", "dest": "Images/B/logo.png"}]
        for m in moves:
            m.update(why="", unsure=False)
        core.group_projects(moves, self.root)
        dests = [m["dest"].lower() for m in moves]
        self.assertEqual(len(set(dests)), len(dests))


class SmarterSorting(unittest.TestCase):
    def hint(self, name):
        import re
        return next((c for rx, c in core.NAME_HINTS if re.search(rx, name, re.I)), None)

    def test_name_clues(self):
        self.assertEqual(self.hint("Screen_Shot_2022-07-11_at_2.47.30_PM.png"), "Images/Screenshots")
        self.assertEqual(self.hint("OLDMONEY PFP.png"), "Images/Characters & avatars")
        self.assertEqual(self.hint("hLImoxES_400x400.jpg"), "Images/Characters & avatars")
        self.assertEqual(self.hint("blue wallpaper 4k.jpg"), "Images/Backgrounds & textures")
        self.assertEqual(self.hint("DALL·E 2023-11-16 19.08.58 - a cartoon.png"), "Images/Artwork")
        self.assertEqual(self.hint("RFLXT Mock 2.png"), "Images/Artwork")

    def test_no_clue_from_ordinary_names(self):
        for name in ("banner_728x090.png", "holiday 2019.jpg", "IMG_1234.jpg", "partner.png"):
            self.assertNotEqual(self.hint(name), "Images/Characters & avatars", name)
        self.assertIsNone(self.hint("holiday 2019.jpg"))

    def test_every_drawer_has_a_word_for_names(self):
        ai = _ai_or_skip(self)
        for cat in ai.IMAGE_CATS:
            self.assertIn(cat.split("/")[1], core.CAT_WORD)

    def test_nearest_finds_the_twin(self):
        ai = _ai_or_skip(self)
        import numpy as np
        refs = [np.array([1.0, 0, 0]), np.array([0, 1.0, 0])]
        q = ai.normalize(np.array([0.1, 0.99, 0]))
        (j, sim), = ai.nearest([q], refs)
        self.assertEqual(j, 1)
        self.assertGreater(sim, core.LOOKALIKE)


class Naming(Base):
    """new names read like a person wrote them: what it is, then the day it arrived"""

    def test_a_copy_never_takes_the_originals_name(self):
        write(self.root, "Booking.webp", b"1")
        write(self.root, "Booking (1).webp", b"22")
        p = core.make_plan(self.root, use_ai=False)
        names = {m["src"]: m["dest"].rsplit("/", 1)[1] for m in p["moves"]}
        self.assertEqual(names, {"Booking.webp": "Booking.webp", "Booking (1).webp": "Booking (1).webp"})

    def test_labelled_names(self):
        t = time.mktime((2022, 8, 24, 12, 0, 0, 0, 0, -1))
        self.assertEqual(core.labelled("website screenshot", t, ".jpg"), "Website screenshot, 24 Aug 2022.jpg")

    def test_what_counts_as_a_name_that_says_nothing(self):
        for stem in ("download (3)", "Untitled design", "Untitled (1600 \u00d7 900px) (1600 \u00d7 600px)", "image0", "copy",
                     "Untitled-1", "unnamed", "Untitled (1920 x 480 px)"):
            self.assertTrue(core.generic(stem), stem)
        for stem in ("IMG_2396", "DSC_0042", "PXL_20230101_120000", "holiday", "tax return 2023", "Booking"):
            self.assertFalse(core.generic(stem), stem)

    def test_browser_full_page_captures_get_the_sites_name(self):
        write(self.root, "screencapture-booking-index-en-gb-html-2022-09-24-18_10_12.png", b"x")
        dest = core.make_plan(self.root, use_ai=False)["moves"][0]["dest"]
        self.assertRegex(dest, r"/Booking screenshot, \d{1,2} \w{3} \d{4}\.png$")

    def test_image_labels(self):
        lab = core.image_label
        self.assertEqual(lab({"subject": "zombie", "subject_conf": 0.43}, "Images/Characters & avatars"), "zombie character")
        self.assertEqual(lab({"subject": "jacket", "subject_conf": 0.29}, "Images/Characters & avatars"), "character")
        self.assertEqual(lab({"subject": "thumbnail", "subject_conf": 0.9}, "Images/Memes"), "meme")
        self.assertEqual(lab({"subject": "invoice", "subject_conf": 0.41}, "Images/Documents & receipts"), "invoice photo")
        self.assertEqual(lab({"subject": "money", "subject_conf": 0.85}, "Images/Other images"), "money")
        self.assertEqual(core.an("artwork"), "an artwork")

    def test_design_project_files_keep_matching_names(self):
        moves = [{"src": "Untitled-1.psd", "dest": "Design/Photoshop/Untitled-1.psd"},
                 {"src": "Untitled-1.png", "dest": "Images/Memes/Meme, 29 Oct 2022.png"}]
        for m in moves:
            m.update(why="", unsure=False)
        core.group_projects(moves, self.root)
        self.assertEqual([m["dest"] for m in moves],
                         ["Design projects/Untitled-1/Untitled-1.psd", "Design projects/Untitled-1/Untitled-1.png"])


class EverydayPlaces(Base):
    def test_in_pictures_image_drawers_sit_at_the_top(self):
        write(self.root, "Screenshot 2024-01-01.png", b"\x89PNG\r\n\x1a\n" + b"0" * 30)
        write(self.root, "clip.mp4", b"v")
        dests = sorted(m["dest"] for m in core.make_plan(self.root, use_ai=False, place_kind="Pictures")["moves"])
        self.assertEqual(dests, ["Screenshots/Screenshot 2024-01-01.png", "Videos/clip.mp4"])

    def test_videos_in_videos_and_music_in_music_stay_put(self):
        write(self.root, "clip.mp4", b"v")
        write(self.root, "song.mp3", b"a")
        write(self.root, "notes.txt", b"n")
        self.assertEqual(sorted(m["src"] for m in core.make_plan(self.root, use_ai=False, place_kind="Videos")["moves"]),
                         ["notes.txt", "song.mp3"])
        self.assertEqual(sorted(m["src"] for m in core.make_plan(self.root, use_ai=False, place_kind="Music")["moves"]),
                         ["clip.mp4", "notes.txt"])

    def test_plan_ids_match_their_position(self):
        for n in ("a.mp4", "b.txt", "c.mp4", "d.pdf"):
            write(self.root, n, n.encode())
        ms = core.make_plan(self.root, use_ai=False, place_kind="Videos")["moves"]
        self.assertEqual([m["id"] for m in ms], list(range(len(ms))))


if __name__ == "__main__":
    unittest.main()
