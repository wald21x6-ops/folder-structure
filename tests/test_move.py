"""python tests/test_move.py   Runs move.py and scan.py on throwaway folders."""
import json, os, re, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MOVE = os.path.join(HERE, "..", "scripts", "move.py")
SCAN = os.path.join(HERE, "..", "scripts", "scan.py")


class T(unittest.TestCase):
    def setUp(self):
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
        rc, out = self.run_(MOVE, "check", p)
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
        rc, out = self.run_(SCAN, self.root, "--json")
        self.assertEqual(rc, 0, out)
        r = json.loads(out)[0]
        self.assertEqual(r["checks"][3]["detail"], "api/gone.js")
        self.assertEqual(r["checks"][2]["got"], 2)
        self.assertEqual(self.snap(), now)


if __name__ == "__main__":
    unittest.main()
