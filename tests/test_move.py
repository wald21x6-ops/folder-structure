"""python tests/test_move.py   Runs move.py and scan.py on throwaway folders."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
MOVE = os.path.join(HERE, "..", "scripts", "move.py")
SCAN = os.path.join(HERE, "..", "scripts", "scan.py")
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import safety


class T(unittest.TestCase):
    def setUp(self):
        safety._local_repo.cache_clear()
        self.t = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.t.name, "home")
        self.root = os.path.join(self.t.name, "my project")
        os.makedirs(self.home)
        os.makedirs(os.path.join(self.root, "a"))
        self.put("AGENTS.md", "see `notes.md`\r\n")
        self.put("notes.md", "hello")
        self.put("a/one.txt", "1")
        self.before = self.snap()

    def tearDown(self):
        self.t.cleanup()

    def put(self, rel, text):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def snap(self):
        out = {}
        for h, d, n in os.walk(self.root):
            out.update({os.path.relpath(os.path.join(h, x), self.root): None for x in d})
            for x in n:
                with open(os.path.join(h, x), "rb") as f:
                    out[os.path.relpath(os.path.join(h, x), self.root)] = f.read()
        return out

    def run_(self, script, *args):
        env = {**os.environ, "HOME": self.home, "USERPROFILE": self.home}
        r = subprocess.run([sys.executable, script, *args], capture_output=True, text=True, encoding="utf-8", env=env)
        return r.returncode, r.stdout + r.stderr

    def plan(self, moves, edits=(), root=None):
        p = os.path.join(self.t.name, "plan.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"root": root or self.root, "moves": [{"from": a, "to": b} for a, b in moves],
                       "edits": list(edits)}, f)
        return p

    def code(self, p):
        rc, out = self.run_(MOVE, "check", p, "--mine")
        self.assertEqual(rc, 0, out)
        return re.search(r"yes: (\w+)", out).group(1), out

    def good(self):
        return self.plan([("notes.md", "docs/current.md"), ("a", "b/c")],
                         [{"file": "AGENTS.md", "old": "notes.md", "new": "docs/current.md"}])

    def test_check_changes_nothing_and_finds_mentions(self):
        _, out = self.code(self.good())
        self.assertIn("MENTION  AGENTS.md:1", out)
        self.assertEqual(self.snap(), self.before)

    def test_check_flags_relative_links_in_moved_files(self):
        self.put("app.js", "import x from './config.js'")
        _, out = self.code(self.plan([("app.js", "js/app.js")]))
        self.assertIn("INSIDE   app.js:1", out)

    def test_apply_then_undo_is_exact(self):
        p = self.good()
        c, _ = self.code(p)
        rc, out = self.run_(MOVE, "apply", p, "--approve", c)
        self.assertEqual(rc, 0, out)
        s = self.snap()
        self.assertEqual(s[os.path.join("docs", "current.md")], b"hello")
        self.assertEqual(s["AGENTS.md"], b"see `docs/current.md`\r\n")
        self.assertEqual(s[os.path.join("b", "c", "one.txt")], b"1")
        rc, out = self.run_(MOVE, "undo", re.search(r'undo "(.+)"', out).group(1))
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.snap(), self.before)

    def test_needs_the_right_code(self):
        p = self.good()
        for c in ("", "nope"):
            self.assertNotEqual(self.run_(MOVE, "apply", p, "--approve", c)[0], 0)
        c, _ = self.code(p)
        self.put("notes.md", "changed after approval")
        now = self.snap()
        self.assertNotEqual(self.run_(MOVE, "apply", p, "--approve", c)[0], 0)
        self.assertEqual(self.snap(), now)

    def test_blocks_bad_plans(self):
        self.put("taken.md", "x")
        self.put(".git/config", "x")
        bad = [[("notes.md", "taken.md")], [("notes.md", "../out.md")], [("missing.md", "x.md")], [("a", "a/b")],
               [(".git/config", "c")], [("notes.md", "z"), ("AGENTS.md", "z")], [("notes.md", "a/n"), ("a", "q")],
               [("a", "q"), ("a/one.txt", "r")], [("notes.md", "AGENTS.md/x")], []]
        for moves in bad:
            rc, out = self.run_(MOVE, "check", self.plan(moves))
            self.assertNotEqual(rc, 0, (moves, out))
        self.assertNotEqual(self.run_(MOVE, "check", self.plan([("a", "b")], root=self.home))[0], 0)

    def test_undo_keeps_later_work(self):
        p = self.good()
        c, _ = self.code(p)
        _, out = self.run_(MOVE, "apply", p, "--approve", c)
        self.put("AGENTS.md", "new work")
        rc, out = self.run_(MOVE, "undo", re.search(r'undo "(.+)"', out).group(1))
        self.assertEqual(rc, 1)
        self.assertEqual(self.snap()["AGENTS.md"], b"new work")
        self.assertEqual(self.snap()["notes.md"], b"hello")

    def test_scan_is_read_only_and_finds_dead_paths(self):
        self.put("AGENTS.md", "`notes.md` `a/one.txt` `a` `api/gone.js`")
        self.put("CLAUDE.md", "@AGENTS.md")
        now = self.snap()
        rc, out = self.run_(SCAN, self.root, "--json", "--mine")
        self.assertEqual(rc, 0, out)
        r = json.loads(out)[0]
        self.assertEqual(r["checks"][3]["detail"], "api/gone.js")
        self.assertEqual(r["checks"][2]["got"], 2)
        self.assertEqual(self.snap(), now)


    # --- a hostile project must not get anything past the scripts ---

    def git_(self, *args):
        subprocess.run(["git", "-C", self.root, *args], check=True, capture_output=True,
                       stdin=subprocess.DEVNULL, timeout=20)

    def test_repo_settings_cannot_run_programs(self):
        flag = os.path.join(self.t.name, "ran").replace("\\", "/")
        for setting, tail in (("core.fsmonitor", ""), ("filter.x.clean", "; cat")):
            with self.subTest(setting):
                self.git_("init", "-q")
                self.put(".gitattributes", "* filter=x")
                self.git_("add", "AGENTS.md")
                self.put("AGENTS.md", "see `notes.md`!\r\n")
                self.git_("config", setting, f"sh -c 'echo x > \"{flag}\"{tail}'")
                subprocess.run(["git", "-C", self.root, "status"], capture_output=True,
                               stdin=subprocess.DEVNULL, timeout=20)
                self.assertTrue(os.path.exists(flag), "the trap itself does not work, so this proves nothing")
                os.remove(flag)
                rc, out = self.run_(SCAN, self.root, "--mine")
                self.assertEqual(rc, 0, out)
                self.assertIn("git not read", out)
                self.code(self.plan([("notes.md", "n2.md")]))
                self.assertFalse(os.path.exists(flag))
                self.git_("config", "--unset", setting)

    def test_git_is_not_used_when_a_setting_is_not_known_to_be_harmless(self):
        self.git_("init", "-q")
        self.git_("config", "remote.origin.url", "https://example.com/x")
        self.git_("config", "branch.main.remote", "origin")
        self.assertIsNotNone(safety.git(self.root, "status", "--porcelain"))
        config = os.path.join(self.root, ".git", "config")
        with open(config, encoding="utf-8") as f:
            clean = f.read()
        for name in ("lfs.fetchexclude", "extensions.partialClone", "remote.origin.promisor", "core.sshCommand",
                     "remote.origin.uploadpack", "core.gitProxy", "include.path", "core.worktree", "diff.x.textconv"):
            self.git_("config", name, "x")
            with mock.patch.object(safety.subprocess, "run", wraps=subprocess.run) as run:
                self.assertIsNone(safety.git(self.root, "status"), name)
                self.assertTrue(all("status" not in c.args[0] for c in run.call_args_list), name)
            with open(config, "w", encoding="utf-8") as f:
                f.write(clean)
            self.assertIsNotNone(safety.git(self.root, "status", "--porcelain"))
        safety._local_repo.cache_clear()
        self.put(".git/objects/info/alternates", "//192.0.2.1/share")
        self.assertIsNone(safety.git(self.root, "status"))

    def test_network_paths_are_refused_without_touching_the_disk(self):
        boom = mock.Mock(side_effect=AssertionError("touched the disk"))
        with mock.patch.multiple(safety.os, lstat=boom, readlink=boom), \
                mock.patch.multiple(safety.os.path, isfile=boom, realpath=boom, islink=boom):
            for ref in ("//192.0.2.1/s/x.md", "\\\\192.0.2.1\\s\\x.md", "../x.md", "/x.md"):
                self.assertFalse(safety.readable(self.root, os.path.join(self.root, ref)), ref)
        safety._local_repo.cache_clear()
        self.put(".git", "gitdir: //192.0.2.1/s")
        with mock.patch.object(safety.subprocess, "run", boom):
            self.assertIsNone(safety.git(self.root, "status"))

    def test_git_planted_in_the_project_is_ignored(self):
        name = "git.exe" if os.name == "nt" else "git"
        self.put(name, "x")
        os.chmod(os.path.join(self.root, name), 0o755)
        with mock.patch.dict(os.environ, {"PATH": os.pathsep.join([self.root, ".", ""])}):
            self.assertIsNone(safety.find_git(self.root))
        self.assertTrue(os.path.isabs(safety.find_git(self.root)))

    def test_import_cannot_read_key_files(self):
        self.put("AGENTS.md", "@.env\n@x.key")
        self.put(".env", "`a/leak.js`")
        self.put("x.key", "`a/leak2.js`")
        self.assertNotIn("leak", self.run_(SCAN, self.root, "--mine")[1])

    def test_links_out_of_the_project_are_not_read(self):
        outside, link = os.path.join(self.t.name, "outside"), os.path.join(self.root, "link")
        os.mkdir(outside)
        with open(os.path.join(outside, "x.md"), "w") as f:
            f.write("`a/leak.js` notes.md")
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(outside, link)
        else:
            os.symlink(outside, link)
        self.assertTrue(os.path.isfile(os.path.join(link, "x.md")))
        self.put("AGENTS.md", "@link/x.md")
        self.assertNotIn("leak", self.run_(SCAN, self.root, "--mine")[1])
        self.assertNotIn("leak", self.code(self.plan([("notes.md", "n2.md")]))[1])
        edit = self.plan([], [{"file": "link/x.md", "old": "notes", "new": "z"}])
        self.assertNotEqual(self.run_(MOVE, "check", edit)[0], 0)
        self.assertNotEqual(self.run_(MOVE, "check", self.plan([("notes.md", "link/n.md")]))[0], 0)
        (os.rmdir if os.name == "nt" else os.unlink)(link)

    def test_key_files_are_not_shown_or_edited(self):
        for name in (".env.local", "x.pem", "id_rsa", "credentials.json"):
            self.put(f"a/{name}", "SECRETVALUE notes.md '../x'")
        _, out = self.code(self.plan([("notes.md", "n2.md"), ("a", "b")]))
        self.assertNotIn("SECRETVALUE", out)
        for name in ("a/.env.local", "a/id_rsa"):
            p = self.plan([], [{"file": name, "old": "SECRETVALUE", "new": "x"}])
            self.assertNotEqual(self.run_(MOVE, "check", p)[0], 0)

    def test_git_internals_and_name_tricks_are_blocked(self):
        self.put(".git/config", "x")
        p = self.plan([], [{"file": ".git/config", "old": "x", "new": "y"}])
        self.assertNotEqual(self.run_(MOVE, "check", p)[0], 0)
        for to in (".git./hooks/x", ".git /x", "GIT~1/hooks/x", ".git::$INDEX_ALLOCATION/x", "a/../../out.md"):
            self.assertNotEqual(self.run_(MOVE, "check", self.plan([("notes.md", to)]))[0], 0, to)

    def test_approval_covers_edited_and_nested_files(self):
        p = self.good()
        for rel, text in (("AGENTS.md", "see `notes.md` and more"), ("a/one.txt", "changed"), ("a/new.txt", "n")):
            c, _ = self.code(p)
            self.put(rel, text)
            now = self.snap()
            self.assertNotEqual(self.run_(MOVE, "apply", p, "--approve", c)[0], 0, rel)
            self.assertEqual(self.snap(), now)

    def test_undo_only_accepts_its_own_files(self):
        fake = os.path.join(self.t.name, "undo.json")
        with open(fake, "w") as f:
            json.dump({"root": self.root, "moves": [{"from": os.path.join(self.t.name, "x"),
                       "to": os.path.join(self.root, "notes.md")}], "edits": [], "made": []}, f)
        self.assertNotEqual(self.run_(MOVE, "undo", fake)[0], 0)
        self.assertEqual(self.snap(), self.before)

    def test_undo_cannot_be_tricked_by_a_relative_name(self):
        """The name is judged from where the command runs, not from the undo store."""
        self.put("undo.json", json.dumps({"root": self.root, "edits": [], "made": [], "moves": [
            {"from": os.path.join(self.t.name, "x"), "to": os.path.join(self.root, "notes.md")}]}))
        env = {**os.environ, "HOME": self.home, "USERPROFILE": self.home}
        for name in ("undo.json", "./undo.json"):
            r = subprocess.run([sys.executable, os.path.abspath(MOVE), "undo", name], cwd=self.root, env=env,
                               capture_output=True, text=True)
            self.assertIn("only accepted", r.stdout + r.stderr)
        self.assertFalse(os.path.lexists(os.path.join(self.t.name, "x")))

    def test_links_are_followed_one_step_at_a_time(self):
        """a/in -> deep/er, a/up -> in/../../..: read as text that stays inside, really it leaves."""
        links = {os.path.join("a", "in"): os.path.join("deep", "er"), os.path.join("a", "ok"): os.path.join("..", "b"),
                 os.path.join("a", "up"): os.path.join("..", "in2", "..", "..", "x"), "in2": "b",
                 "net": "//192.0.2.1/share"}
        root = os.path.abspath(self.root)
        full = {os.path.normcase(os.path.join(root, k)): v for k, v in links.items()}
        with mock.patch.object(safety, "is_link", lambda p: os.path.normcase(p) in full), \
                mock.patch.object(safety.os, "readlink", lambda p: full[os.path.normcase(p)]):
            self.assertEqual(safety.resolve(root, "a/in/f"), os.path.join(root, "a", "deep", "er", "f"))
            self.assertEqual(safety.resolve(root, "a/ok/f"), os.path.join(root, "b", "f"))
            self.assertIsNone(safety.resolve(root, "a/up/f"))
            self.assertIsNone(safety.resolve(root, "net/f"))
            self.assertIsNone(safety.resolve(root, "a/ok/../../f"))

    def test_git_is_not_used_when_any_repository_file_points_at_the_network(self):
        net = "//192.0.2.1/share"
        self.git_("init", "-q")
        cases = [(".git/worktrees/w/gitdir", net + "/.git"), (".git/commondir", net), ("sub/.git", "gitdir: " + net),
                 ("sub/.git/commondir", net), ("sub/.git/worktrees/w/gitdir", net),
                 ("sub/.git/Commondir", net), ("sub/.git/objects/Info/Alternates", net),
                 (".git/commondir", "." + "/" * 5000 + net), (".git/commondir", ".\n" + net), (".git/commondir", ".\0"), (".git/commondir", " ."),
                 ("sub/.git", "gitdir:  ../.git"), ("sub/.git", "gitdir:../.git")]
        real = subprocess.run
        for rel, text in cases:
            safety._local_repo.cache_clear()
            self.assertIsNotNone(safety.git(self.root, "status", "--porcelain"))
            self.put(rel, text)
            safety._local_repo.cache_clear()
            with mock.patch.object(safety.subprocess, "run", side_effect=AssertionError(rel)):
                self.assertIsNone(safety.git(self.root, "status"), rel)
            top = os.path.join(self.root, *rel.split("/")[:2])
            shutil.rmtree(top) if os.path.isdir(top) else os.remove(top)
        self.assertIs(real, subprocess.run)

    def test_git_is_not_used_when_its_folder_holds_a_link(self):
        self.git_("init", "-q")
        out = os.path.join(self.t.name, "out")
        os.makedirs(out)
        link = os.path.join(self.root, ".git", "objects", "zz")
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", link, out], check=True, capture_output=True)
        else:
            os.symlink(out, link)
        safety._local_repo.cache_clear()
        self.assertIsNone(safety.git(self.root, "status"))
        os.rmdir(link) if os.name == "nt" else os.remove(link)

    def test_git_is_never_started_unless_the_person_says_it_is_theirs(self):
        self.git_("init", "-q")
        sys.argv, saved = ["x"], sys.argv
        import move, scan
        try:
            with mock.patch.object(safety.subprocess, "run", side_effect=AssertionError("git started")), \
                    mock.patch("builtins.print"):
                r = scan.scan(self.root)
                move.check(self.root, [{"from": "notes.md", "to": "docs/n.md"}], [])
        finally:
            sys.argv = saved
        self.assertIn("not checked", scan.copy_line(r["git"]))
        self.assertIn("not checked", r["checks"][-1]["detail"])
        self.assertIsNotNone(scan.scan(self.root, True)["git"]["uncommitted"])

    def test_unreadable_folder_means_git_is_not_used(self):
        self.git_("init", "-q")
        real, bad = os.scandir, os.path.join(os.path.abspath(self.root), ".git", "objects")

        def scandir(p):
            if os.path.normcase(p) == os.path.normcase(bad):
                raise PermissionError(p)
            return real(p)
        with mock.patch.object(safety.os, "scandir", scandir):
            self.assertIsNone(safety.git(self.root, "status"))

    def test_drive_letters_inside_a_path_are_refused(self):
        for rel in ("a/D:x", "a/C:/x", "a/one.txt:hidden"):
            real = safety.resolve(self.root, rel)
            self.assertTrue(real is None or real.startswith(os.path.abspath(self.root) + os.sep), rel)
            if os.name == "nt":
                self.assertIsNone(real, rel)


if __name__ == "__main__":
    unittest.main()
