import unittest

from hookrun import bash, run

SCRIPT = "guard-colima-size.py"


class Refuses(unittest.TestCase):
    def test_size_flags(self):
        for sub in ("start", "restart"):
            for flag in ("--memory 8", "--memory=8", "-m 8", "--cpu 4", "--cpu=4", "-c 4", "--disk 100", "--disk=100", "-d 100"):
                cmd = f"colima {sub} {flag}"
                with self.subTest(cmd=cmd):
                    code, _, err = run(SCRIPT, bash(cmd))
                    self.assertEqual(code, 2)
                    self.assertIn("colima.yaml", err)
                    self.assertTrue(err.startswith("Refused:"))

    def test_inside_a_chain(self):
        for cmd in ("colima stop && colima start --cpu 4 --memory 8", "echo go; colima start -m 8", "FOO=1 colima start --disk 90"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run(SCRIPT, bash(cmd))[0], 2)


class Passes(unittest.TestCase):
    def test_plain_commands(self):
        for cmd in (
            "colima start",
            "colima start --vm-type vz --vz-rosetta",
            "colima restart",
            "colima list",
            "colima status --memory",
            "ls -c",
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(run(SCRIPT, bash(cmd))[0], 0)

    def test_only_mentions_the_words(self):
        for cmd in (
            "grep -rn 'colima start --memory 8' CLAUDE.md",
            'echo "colima start --memory 8"',
            "echo 'run colima restart -m 8; then wait'",
            "git commit -m 'colima start --cpu 4'",
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(run(SCRIPT, bash(cmd))[0], 0)

    def test_other_tools_pass(self):
        self.assertEqual(run(SCRIPT, {"tool_name": "Write", "tool_input": {"file_path": "/w/a.py"}})[0], 0)


if __name__ == "__main__":
    unittest.main()
