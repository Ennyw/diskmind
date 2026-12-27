"""Space, Apps and Find. Nothing here deletes, uninstalls or opens anything for real."""
import os as _os
import tempfile as _tempfile

# Never touch the real ~/.diskmind (or move a real ~/.mise) from the tests: use a throwaway home.
_os.environ["DISKMIND_HOME"] = _os.environ.get("DISKMIND_TEST_HOME") or _tempfile.mkdtemp(prefix="diskmind-test-")

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from diskmind import apps, core, find, space


def write(path, size=10):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * size)
    return path


class Space(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="diskmind-space-")
        self.keep = mock.patch.object(space, "KEEP", 100)
        self.keep.start()
        space.Scan.drives, space.Scan.top, space.Scan.found, space.Scan.stop = {}, [], [], False

    def tearDown(self):
        self.keep.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def walk(self):
        heap, found = [], []
        node, size, count = space._walk(self.tmp, heap, found, [])
        return node, size, count, heap, found

    def test_sizes_add_up_and_small_things_are_summed(self):
        write(os.path.join(self.tmp, "big", "a.bin"), 500)
        write(os.path.join(self.tmp, "big", "b.bin"), 50)
        write(os.path.join(self.tmp, "tiny", "c.txt"), 20)
        node, size, count, heap, _ = self.walk()
        self.assertEqual((size, count), (570, 3))
        self.assertEqual([d["name"] for d in node["dirs"]], ["big"])          # tiny is under KEEP
        self.assertEqual(node["small"], 20)
        self.assertEqual(node["dirs"][0]["files"][0]["name"], "a.bin")
        self.assertEqual([os.path.basename(p) for _, p in heap], ["a.bin"])

    @unittest.skipUnless(os.name == "nt", "junctions are a Windows thing")
    def test_a_junction_is_not_counted_twice(self):
        write(os.path.join(self.tmp, "real", "a.bin"), 500)
        subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(self.tmp, "link"), os.path.join(self.tmp, "real")],
                       check=True, capture_output=True)
        _, size, count, _, _ = self.walk()
        self.assertEqual((size, count), (500, 1))

    def test_a_mixed_folder_of_your_own_files_is_found(self):
        mess = os.path.join(self.tmp, "Stuff")
        for i in range(8):
            write(os.path.join(mess, f"p{i}.jpg"))
            write(os.path.join(mess, f"d{i}.pdf"))
        _, _, _, _, found = self.walk()
        self.assertEqual([f["path"] for f in found], [mess])

    def test_one_kind_of_file_is_an_album_not_a_mess(self):
        for i in range(30):
            write(os.path.join(self.tmp, "Holiday", f"p{i}.jpg"))
        self.assertEqual(self.walk()[4], [])

    def test_folders_inside_an_app_are_never_offered(self):
        game = os.path.join(self.tmp, "Game")
        write(os.path.join(game, "engine.dll"))
        for i in range(8):
            write(os.path.join(game, "art", f"p{i}.png"))
            write(os.path.join(game, "art", f"d{i}.pdf"))
            write(os.path.join(self.tmp, "steamapps", "x", f"p{i}.png"))
            write(os.path.join(self.tmp, "steamapps", "x", f"d{i}.pdf"))
        self.assertEqual(self.walk()[4], [])

    def test_node_and_forgetting_a_deleted_file(self):
        write(os.path.join(self.tmp, "big", "a.bin"), 500)
        write(os.path.join(self.tmp, "big", "b.bin"), 300)
        node, _, _, heap, _ = self.walk()
        root = self.tmp + os.sep
        space.Scan.drives, space.Scan.top = {root: node}, sorted(heap, reverse=True)
        n = space.node(os.path.join(self.tmp, "big"))
        self.assertEqual([k["name"] for k in n["kids"]], ["a.bin", "b.bin"])
        self.assertEqual(n["crumbs"][-1]["name"], "big")
        space._forget(os.path.join(self.tmp, "big", "a.bin"), 500)
        self.assertEqual(space.node(os.path.join(self.tmp, "big"))["size"], 300)
        self.assertEqual(space.Scan.drives[root]["size"], 300)
        self.assertNotIn("a.bin", [os.path.basename(p) for _, p in space.Scan.top])


class Deleting(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="diskmind-del-")
        self.tops = mock.patch.object(space, "system_tops", lambda: [])     # the temp folder lives in AppData
        self.tops.start()

    def tearDown(self):
        self.tops.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_refuses_what_would_hurt(self):
        home = os.path.expanduser("~")
        if os.name == "nt":                        # drive letters are a Windows thing
            self.assertIn("whole drive", space.deletable(os.path.splitdrive(home)[0] + "\\"))
        self.assertIn("user folder", space.deletable(home))
        self.assertIn("Your own files", space.deletable(os.path.dirname(home)))
        self.assertIn("isn't there", space.deletable(os.path.join(self.tmp, "nope")))
        self.assertIn("DiskMind needs", space.deletable(core.HOME) if os.path.exists(core.HOME) else "DiskMind needs")

    def test_refuses_windows_and_program_folders(self):
        self.tops.stop()
        try:
            win = os.environ.get("SystemRoot")
            if win:
                self.assertIn("uninstall", space.deletable(os.path.join(win, "notepad.exe")))
        finally:
            self.tops.start()

    def test_refuses_part_of_an_app_or_game(self):
        game = os.path.join(self.tmp, "MyGame")
        write(os.path.join(game, "engine.dll"))
        data = write(os.path.join(game, "data", "level1.pak"), 100)
        other = write(os.path.join(game, "data", "readme.txt"), 100)
        self.assertIn("installed app or game", space.deletable(data))
        self.assertIn("installed app or game", space.deletable(other))

    def test_refuses_a_folder_an_installed_app_lives_in(self):
        games = os.path.join(self.tmp, "Games")
        inside = write(os.path.join(games, "Thing", "data.bin"))
        other = write(os.path.join(self.tmp, "mine.zip"))
        with mock.patch.dict(space._places, {"at": time.time(), "dirs": [os.path.join(games, "Thing"), os.path.expanduser("~")]}):
            self.assertIn("installed app", space.deletable(games))
            self.assertIn("installed app", space.deletable(inside))
            self.assertIsNone(space.deletable(other) if not space.part_of_app(other) else None)

    def test_an_everyday_place_itself_is_refused(self):
        from diskmind import server
        place = os.path.join(self.tmp, "Downloads")
        os.makedirs(place)
        with mock.patch.object(server, "known_places", lambda: [place]):
            self.assertIn("everyday places", space.deletable(place))
            self.assertIn("everyday places", space.deletable(self.tmp))
            self.assertIsNone(space.deletable(write(os.path.join(place, "old.zip"))))

    def test_recycle_goes_through_the_bin_and_updates_the_map(self):
        f = write(os.path.join(self.tmp, "old.iso"), 300)
        with mock.patch.object(space, "_recycle", side_effect=lambda p: os.remove(p)) as bin_, \
                mock.patch.object(space, "save"), mock.patch.object(space, "part_of_app", lambda p: None):  # Temp holds program files
            space.recycle(f)
        bin_.assert_called_once_with(f)
        self.assertFalse(os.path.exists(f))

    def test_nothing_is_touched_when_refused(self):
        game = os.path.join(self.tmp, "G")
        write(os.path.join(game, "x.dll"))
        f = write(os.path.join(game, "big.pak"), 300)
        with mock.patch.object(space, "_recycle") as bin_:
            with self.assertRaises(core.SortError):
                space.recycle(f)
        bin_.assert_not_called()
        self.assertTrue(os.path.exists(f))


class Apps(unittest.TestCase):
    def test_reads_uninstall_commands_like_windows(self):
        self.assertEqual(apps.split_command('"C:\\Program Files\\App\\unins000.exe" /SILENT'),
                         ("C:\\Program Files\\App\\unins000.exe", "/SILENT"))
        self.assertEqual(apps.split_command("C:\\Apps\\Tool\\uninstall.exe --remove"), ("C:\\Apps\\Tool\\uninstall.exe", "--remove"))
        self.assertEqual(apps.split_command("C:\\Program Files\\Old App\\uninst.exe"), ("C:\\Program Files\\Old App\\uninst.exe", ""))

    def test_windows_installer_apps_get_remove_not_repair(self):
        g = "{40A5C2D7-B73F-3683-AD00-4B6A1B2C3D4E}"
        self.assertEqual(apps.split_command(f"MsiExec.exe /I{g}", msi=True), ("msiexec.exe", f"/X{g}"))
        self.assertEqual(apps.split_command(f"MsiExec.exe /X{g}"), ("msiexec.exe", f"/X{g}"))

    @unittest.skipUnless(os.name == "nt", "Windows uninstallers")
    def test_uninstall_starts_only_the_chosen_apps_own_uninstaller(self):
        app = {"id": "abc", "name": "Thing", "cmd": '"C:\\T\\unins000.exe"', "msi": False}
        with mock.patch.object(apps, "installed", lambda: [app]), \
                mock.patch("ctypes.windll.shell32.ShellExecuteW", return_value=42) as run:
            apps.uninstall("abc")
        run.assert_called_once_with(None, "open", "C:\\T\\unins000.exe", None, None, 1)
        with mock.patch.object(apps, "installed", lambda: [app]):
            with self.assertRaises(LookupError):
                apps.uninstall("not-an-app")

    @unittest.skipUnless(os.name == "nt", "the list comes from the Windows registry")
    def test_the_list_reads(self):
        for a in apps.installed():
            self.assertTrue(a["name"] and a["cmd"] and a["id"])


class Find(unittest.TestCase):
    def setUp(self):
        now = time.time()
        f = lambda name, kind, days, **kw: {"path": "C:\\x\\" + name, "name": name, "where": "Downloads", "size": 1,
                                            "mtime": now - days * 86400, "kind": kind, "cloud": False, "was": None,
                                            "moved": None, "label": None, **kw}
        there = mock.patch.object(find.os.path, "lexists", return_value=True)       # made-up files, so nobody looks for them
        there.start()
        self.addCleanup(there.stop)
        self.files = [
            f("Zombie character, 24 Sep 2022.png", "Images", 3, was="download (3).png", label="Looks like a zombie character"),
            f("Booking.pdf", "Documents", 40, label="Hotel booking confirmation. Check-in 3pm"),
            f("holiday.mp4", "Videos", 2),
            f("notes.txt", "Documents", 400),
        ]
        self.patch = mock.patch.multiple(find.Index, files=self.files, emb=None)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def names(self, q):
        return [r["name"] for r in find.search(q)]

    def test_a_file_that_is_gone_is_not_shown(self):
        with mock.patch.object(find.os.path, "lexists", return_value=False):
            self.assertEqual(self.names("zombie"), [])

    def test_words_find_what_the_ai_saw_and_the_old_name(self):
        self.assertEqual(self.names("zombie"), ["Zombie character, 24 Sep 2022.png"])
        self.assertEqual(self.names("download (3)"), ["Zombie character, 24 Sep 2022.png"])
        self.assertEqual(self.names("hotel booking"), ["Booking.pdf"])

    def test_a_kind_of_file_means_only_that_kind(self):
        self.assertEqual(self.names("video"), ["holiday.mp4"])
        self.assertEqual(self.names("zombie video"), [])

    def test_a_time_filters(self):
        import datetime as dt
        when = find._when

        def names_on(now, q):                       # a fixed day, so the result doesn't depend on when the tests run
            for f, days in zip(self.files, (3, 40, 2, 400)):
                f["mtime"] = (now - dt.timedelta(days=days)).timestamp()
            with mock.patch.object(find, "_when", lambda text: when(text, now)):
                return self.names(q)

        friday, monday = dt.datetime(2026, 12, 18, 15, 0), dt.datetime(2026, 12, 21, 15, 0)
        recent = ["holiday.mp4", "Zombie character, 24 Sep 2022.png"]
        self.assertEqual(names_on(friday, "documents from this year"), ["Booking.pdf"])
        self.assertEqual(names_on(friday, "this week"), recent)
        self.assertEqual(names_on(monday, "this week"), [])  # the week starts on Monday
        self.assertEqual(names_on(monday, "last week"), recent)

    def test_the_reason_says_what_it_was_called(self):
        r = find.search("zombie")[0]
        self.assertIn("Was called download (3).png", r["why"])
        self.assertIn("zombie character", r["why"])

    def test_short_words_match_whole_words(self):
        self.files.append(dict(self.files[3], name="Cardano whitepaper.pdf", path="C:\\x\\c.pdf"))
        self.files.append(dict(self.files[3], name="old car insurance.pdf", path="C:\\x\\i.pdf"))
        self.assertEqual(self.names("car"), ["old car insurance.pdf"])

    def test_pictures_are_found_by_what_they_show_and_nothing_is_forced(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy isn't installed")

        class Fake:                                  # a tiny "CLIP": each phrase and picture is a direction
            ctxt = True
            def clip_text(self, texts):
                vec = {"cat": [1, 0, 0], "dog": [0, 1, 0]}
                out = []
                for t in texts:
                    v = next((vec[k] for k in vec if k in t), [0, 0.2, 1])
                    out.append(np.array(v, np.float32) / np.linalg.norm(v))
                return np.stack(out)
        fake = Fake()
        img = np.zeros((len(self.files), 3), np.float16)
        img[2] = [1, 0, 0]                           # holiday.mp4 isn't a picture, so put the cat on a new one
        self.files.append(dict(self.files[0], name="IMG_0042.jpg", path="C:\\x\\p.jpg", label=None, was=None))
        img = np.vstack([img, np.array([[0.98, 0.05, 0.1]], np.float16)])
        has = np.array([False] * (len(self.files) - 1) + [True])
        with mock.patch.multiple(find.Index, img=img, has_img=has, bank=None), \
                mock.patch("diskmind.ai.models", lambda: fake), mock.patch("diskmind.ai.can_search_images", lambda: True), \
                mock.patch.object(find, "BANK", ["a photo of a dog", "a plain background"]):
            self.assertIn("IMG_0042.jpg", self.names("cat"))
            self.assertEqual(self.names("dog"), [])  # nothing shows a dog, so nothing is shown
            r = [x for x in find.search("cat") if x["name"] == "IMG_0042.jpg"][0]
            self.assertIn("picture matches", r["why"])

    def test_reading_times(self):
        import datetime as dt
        now = dt.datetime(2026, 12, 19, 15, 0)
        a, b, _ = find._when("receipt from march", now)
        self.assertEqual((dt.datetime.fromtimestamp(a).month, dt.datetime.fromtimestamp(a).year), (3, 2026))
        a, b, _ = find._when("photos from 2023", now)
        self.assertEqual(dt.datetime.fromtimestamp(a).year, 2023)
        self.assertIsNone(find._when("may i find my cv", now))
        self.assertIsNone(find._when("cat picture", now))


class RenamedHome(unittest.TestCase):
    """DiskMind was called Mise: its ~/.mise folder must move to ~/.diskmind with everything in it."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old, self.new = os.path.join(self.tmp, ".mise"), os.path.join(self.tmp, ".diskmind")
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop("DISKMIND_HOME", None)
        os.environ.pop("MISE_HOME", None)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_old_folder_moves_with_its_history(self):
        from diskmind import home
        os.makedirs(os.path.join(self.old, "history"))
        with open(os.path.join(self.old, "history", "run1.json"), "w") as f:
            f.write("{}")
        self.assertEqual(home.find_home(self.old, self.new), self.new)
        self.assertTrue(os.path.isfile(os.path.join(self.new, "history", "run1.json")))
        self.assertFalse(os.path.exists(self.old))

    def test_existing_new_folder_is_never_overwritten(self):
        from diskmind import home
        os.makedirs(self.old)
        os.makedirs(self.new)
        self.assertEqual(home.find_home(self.old, self.new), self.new)
        self.assertTrue(os.path.isdir(self.old))

    def test_old_folder_in_use_keeps_working(self):
        from diskmind import home
        os.makedirs(self.old)
        with mock.patch("os.rename", side_effect=OSError("in use")):
            self.assertEqual(home.find_home(self.old, self.new), self.old)

    def test_fresh_install(self):
        from diskmind import home
        self.assertEqual(home.find_home(self.old, self.new), self.new)


class Indexing(unittest.TestCase):
    def test_the_index_forgets_files_that_are_gone(self):
        tmp = tempfile.mkdtemp(prefix="diskmind-find-")
        self.addCleanup(shutil.rmtree, tmp, True)
        keep = write(os.path.join(tmp, "Downloads", "keep.pdf"))
        st = os.stat(keep)
        labels = {keep: [st.st_size, st.st_mtime, "Kept"], os.path.join(tmp, "gone.pdf"): [1, 1, "Private words from a deleted letter"]}
        with mock.patch.multiple(find.Index, files=[], emb=None, labels=labels, words={}, pics={}, img=None, has_img=None, seen={}, built=1.0), \
                mock.patch.object(find, "INDEX", os.path.join(tmp, "find")), mock.patch.dict("sys.modules", {"diskmind.ai": None}):
            find.build([os.path.join(tmp, "Downloads")])
        with open(os.path.join(tmp, "find.json"), encoding="utf-8") as f:
            saved = f.read()
        self.assertIn("Kept", saved)
        self.assertNotIn("deleted letter", saved)


class WordsInPictures(unittest.TestCase):
    """Find reads the text inside screenshots and scans; a stand-in does the reading, as Windows does in the app"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="diskmind-ocr-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "Pictures")
        self.shot = write(os.path.join(self.root, "Screenshot 1.png"))
        write(os.path.join(self.root, "beach.jpg"))
        self.read = []

        def read_file(path):
            self.read.append(os.path.basename(path))
            return "Lloyds Bank\nYour overdraft fee of 35.00 is due" if path == self.shot else ""
        from diskmind import ocr
        for p in (mock.patch.multiple(find.Index, files=[], emb=None, labels={}, words={}, pics={}, img=None, has_img=None, seen={}, built=0.0),
                  mock.patch.object(find, "INDEX", os.path.join(self.tmp, "find")), mock.patch.dict("sys.modules", {"diskmind.ai": None}),
                  mock.patch.object(ocr, "available", lambda: True), mock.patch.object(ocr, "read_file", read_file)):
            p.start()
            self.addCleanup(p.stop)
        find.build([self.root])

    def test_words_only_inside_a_screenshot_find_it(self):
        self.assertEqual(find.search("overdraft"), [])
        self.assertEqual(find.read_pictures(), 0)
        got = find.search("overdraft fee")
        self.assertEqual([r["name"] for r in got], ["Screenshot 1.png"])
        self.assertIn("overdraft fee of 35", got[0]["why"])

    def test_each_picture_is_read_once_even_after_a_restart(self):
        self.assertEqual(find.read_pictures(1), 1)
        self.assertEqual(find.read_pictures(1), 0)
        find.Index.words, find.Index.files, find.Index.built = {}, [], 0.0
        find.build([self.root])
        self.assertEqual(find.read_pictures(), 0)
        self.assertEqual(sorted(self.read), ["Screenshot 1.png", "beach.jpg"])
        self.assertEqual(len(find.search("overdraft")), 1)
        write(self.shot, 50)                                     # changed: read again
        find.build([self.root])
        find.read_pictures()
        self.assertEqual(len(self.read), 3)

    def test_the_real_reader(self):
        from diskmind import ocr
        mock.patch.stopall()
        ocr._tried = False
        if ocr.engine() is None:
            self.skipTest("this computer has no text reader")
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (900, 200), (255, 255, 255))
        ImageDraw.Draw(im).text((40, 60), "Overdraft 4471", fill=(0, 0, 0), font_size=60)
        self.assertIn("4471", ocr.read(im))


class LocalServer(unittest.TestCase):
    """the app's own web server, asked the way its window and a hostile website would"""

    @classmethod
    def setUpClass(cls):
        import threading
        from http.server import ThreadingHTTPServer
        from diskmind import server
        cls.server = server
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="diskmind-http-")
        self.root = os.path.join(self.tmp, "Downloads")
        os.makedirs(self.root)
        s = self.server
        for p in (mock.patch.object(core, "HISTORY", os.path.join(self.tmp, "history")),
                  mock.patch.object(s, "CONFIG", os.path.join(self.tmp, "config.json")),
                  mock.patch.object(s, "enqueue"), mock.patch.dict(s.Desk.folders, clear=True)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def ask(self, path, body=None, host=None, token=True):
        import http.client
        import json
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=10)
        self.addCleanup(c.close)
        head = {"Host": host or f"127.0.0.1:{self.httpd.server_port}"}
        if token:
            head["X-DiskMind-Token"] = self.server.TOKEN
        c.request("POST" if body is not None else "GET", path, body if isinstance(body, str) else json.dumps(body) if body is not None else None, head)
        res = c.getresponse()
        raw = res.read()
        return res.status, json.loads(raw) if "json" in (res.getheader("Content-Type") or "") else raw

    def scan(self):
        plan = core.make_plan(self.root, use_ai=False)
        self.server.folder(self.root).update(plan=plan, status="ready")
        return plan

    def test_a_website_using_its_own_name_for_this_computer_gets_nothing(self):
        token = self.server.TOKEN
        status, page = self.ask("/")
        self.assertEqual((status, token.encode() in page), (200, True))
        for path in ("/", "/app.js", "/api/desk", f"/api/thumb?t={token}&root=x&src=y"):
            status, reply = self.ask(path, host="evil.example:8765")
            self.assertEqual((path, status), (path, 403))
            self.assertNotIn(token, str(reply))

    @unittest.skipIf(os.name == "nt", "how Linux names its places")
    def test_places_in_another_language_are_found(self):
        dl = os.path.join(self.tmp, "Téléchargements")
        os.makedirs(dl)
        os.makedirs(os.path.join(self.tmp, ".config"))
        with open(os.path.join(self.tmp, ".config", "user-dirs.dirs"), "w", encoding="utf-8") as f:
            f.write('# made by xdg-user-dirs\nXDG_DOWNLOAD_DIR="$HOME/Téléchargements"\nXDG_MUSIC_DIR="$HOME/"\n')
        with mock.patch.dict(os.environ, {"HOME": self.tmp, "XDG_CONFIG_HOME": ""}), mock.patch.object(self.server.sys, "platform", "linux"):
            self.assertEqual(self.server.unix_folder("Downloads"), dl)
            self.assertIsNone(self.server.unix_folder("Music"))

    def test_space_and_apps_are_only_offered_on_windows(self):
        with mock.patch.object(self.server, "WINDOWS", False):
            self.assertEqual(self.ask("/api/apps")[0], 404)
            self.assertEqual(self.ask("/api/recycle", {"root": self.root})[0], 404)
            self.assertIn(b'data-system="other"', self.ask("/")[1])

    def test_no_token_no_answer(self):
        self.assertEqual(self.ask("/api/desk", token=False)[0], 403)
        self.assertEqual(self.ask("/api/undo", {"id": "x"}, token=False)[0], 403)

    def test_a_mistake_gets_a_reason_not_a_dropped_connection(self):
        self.assertEqual(self.ask("/api/undo", "[1]")[0], 400)
        with mock.patch.object(core, "undo", side_effect=RuntimeError("odd")):
            status, reply = self.ask("/api/undo", {"id": "x"})
        self.assertEqual((status, "odd" in reply["error"]), (500, True))

    def test_choices_follow_the_file_when_the_folder_was_scanned_again(self):
        write(os.path.join(self.root, "b.pdf"))
        shown = self.scan()["moves"]
        write(os.path.join(self.root, "a.zip"))                 # arrives while you're choosing, and takes b.pdf's old number
        self.scan()
        chosen = [{"src": m["src"], "size": m["size"], "mtime": m["mtime"], "dest": "Bills/March.pdf", "skip": False} for m in shown]
        status, reply = self.ask("/api/apply", {"root": self.root, "moves": chosen})
        self.assertEqual((status, reply["left"]), (200, 0))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "Bills", "March.pdf")))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "a.zip")), "a file you haven't seen stays put")

    def test_a_file_that_changed_since_you_chose_stays_put(self):
        f = write(os.path.join(self.root, "b.pdf"))
        m = self.scan()["moves"][0]
        write(f, 99)
        self.scan()
        status, _ = self.ask("/api/apply", {"root": self.root, "moves": [{"src": "b.pdf", "size": m["size"], "mtime": m["mtime"], "dest": m["dest"]}]})
        self.assertEqual(status, 409)
        self.assertTrue(os.path.isfile(f))

    def test_keep_it_tidy_leaves_alone_what_you_undid(self):
        s = self.server
        f = write(os.path.join(self.root, "b.pdf"))
        old = time.time() - 300
        os.utime(f, (old, old))
        s.save_config({"watch": [self.root], "keep_tidy": {"on": True, "since": old - 60}})
        self.scan()
        s.auto_put_away(s.folder(self.root))
        self.assertFalse(os.path.exists(f))
        core.undo(core.history()[0]["id"])
        self.scan()
        s.auto_put_away(s.folder(self.root))
        self.assertTrue(os.path.exists(f), "you undid that, so it stays")

    def test_damaged_settings_and_a_damaged_running_note_do_not_stop_it(self):
        from diskmind import window
        for text in ("", "[]", '{"port": '):
            with open(self.server.CONFIG, "w") as f:
                f.write(text)
            self.assertEqual(self.server.load_config(), {})
            with mock.patch.object(window, "RUNNING", self.server.CONFIG):
                with open(self.server.CONFIG, "w") as f:
                    f.write(text)
                self.assertIsNone(window.already_running())
                window.mark_stopped()


@unittest.skipIf(find.np is None, "needs numpy")
class SkyMap(unittest.TestCase):
    """Sky lays files out by what they're about. Made-up embeddings: three subjects, no AI needed."""

    def setUp(self):
        from diskmind import sky
        self.sky, np = sky, find.np
        self.np, rng = np, np.random.default_rng(0)
        middles = np.eye(3, 384)
        self.kind = np.repeat([0, 1, 2], 30)
        self.emb = (middles[self.kind] + rng.normal(0, .02, (90, 384))).astype(np.float16)
        words = ("recipe", "invoice", "holiday")
        self.files = [{"path": f"/x/{i}", "name": f"{words[k]} {i}.txt", "where": "Documents", "kind": "Documents", "size": 5, "mtime": 1000 + i}
                      for i, k in enumerate(self.kind)]
        self.keep = (find.Index.files, find.Index.emb, find.Index.built)
        find.Index.files, find.Index.emb, find.Index.built = self.files, self.emb, 1.0
        sky.Sky.built, sky.Sky.stars, sky.Sky.groups = None, [], []

    def tearDown(self):
        find.Index.files, find.Index.emb, find.Index.built = self.keep
        self.sky.Sky.built, self.sky.Sky.stars, self.sky.Sky.groups = None, [], []

    def together(self, y):
        """share of files whose nearest neighbour is about the same thing"""
        d = ((y[:, None] - y[None]) ** 2).sum(2)
        self.np.fill_diagonal(d, self.np.inf)
        return float((self.kind[d.argmin(1)] == self.kind).mean())

    def test_files_about_the_same_thing_sit_together_and_get_its_name(self):
        self.sky.build()
        s = self.sky.state()
        self.assertTrue(s["ready"])
        self.assertEqual(len(s["stars"]), 90)
        self.assertEqual({g["name"] for g in s["groups"]}, {"Recipe", "Invoice", "Holiday"})
        self.assertEqual({g["n"] for g in s["groups"]}, {30})
        self.assertTrue(all(abs(x[k]) <= 1.0001 for x in s["stars"] for k in "xy"))

    def test_each_group_gets_a_figure_that_joins_only_its_own_stars(self):
        self.sky.build()
        s = self.sky.state()
        kind = [x["name"].split()[0] for x in s["stars"]]
        for g in s["groups"]:
            ends = {i for line in g["lines"] for i in line}
            self.assertEqual({kind[i] for i in ends}, {g["name"].lower()})
            self.assertEqual(len(g["lines"]), len(ends) - 1)        # joined up, with no loops
            self.assertTrue(4 <= len(ends) <= 11)
            self.assertEqual({s["groups"][s["stars"][i]["g"]]["name"] for i in ends}, {g["name"]})
        same = self.np.zeros((5, 2))
        self.assertEqual(self.sky._constellation(same, range(5)), [])

    def test_the_same_files_always_make_the_same_sky(self):
        x = self.emb.astype(self.np.float32)
        a = self.sky._place(x)
        self.assertTrue(self.np.allclose(a, self.sky._place(x)))
        self.assertEqual(self.together(a), 1.0)

    def test_more_files_than_it_lays_out_exactly_still_land_with_their_own(self):
        x = self.emb.astype(self.np.float32)
        x /= self.np.linalg.norm(x, axis=1, keepdims=True)
        with mock.patch.object(self.sky, "LANDMARKS", 45):
            self.assertGreater(self.together(self.sky._place(x)), .95)

    def test_without_the_ai_it_says_so_and_a_few_files_do_not_break_it(self):
        find.Index.emb = None
        self.sky.build()
        self.assertFalse(self.sky.state()["ready"])
        self.assertFalse(self.sky.state()["ai"])
        for n in (1, 2, 3, 4, 7):
            y = self.sky._place(self.emb[:n].astype(self.np.float32))
            self.assertEqual(y.shape, (n, 2))
            self.assertTrue(self.np.isfinite(y).all())

    def test_only_the_newest_are_shown_when_there_are_too_many(self):
        with mock.patch.object(self.sky, "MAX_STARS", 60):
            self.sky.build()
        s = self.sky.state()
        self.assertEqual((len(s["stars"]), s["left_out"]), (60, 30))
        self.assertGreater(min(x["mtime"] for x in s["stars"]), 1029)


if __name__ == "__main__":
    unittest.main()
