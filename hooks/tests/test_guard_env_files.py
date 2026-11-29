import unittest

from hookrun import bash, run, write_tool

SCRIPT = "guard-env-files.py"


class WriteTool(unittest.TestCase):
    def test_refuses_env_files(self):
        for name in (".env", ".env.dev5"):
            for tool in ("Write", "Edit", "MultiEdit"):
                with self.subTest(name=name, tool=tool):
                    code, _, err = run(SCRIPT, write_tool("/w/" + name, tool))
                    self.assertEqual(code, 2)
                    self.assertTrue(err.startswith("Refused:"))

    def test_passes_env_local_files(self):
        for name in (".env.local", ".env.local.dev5"):
            with self.subTest(name=name):
                self.assertEqual(run(SCRIPT, write_tool("/w/" + name))[0], 0)

    def test_passes_example_files(self):
        for name in (".env.example", ".env.dev5.example"):
            for tool in ("Write", "Edit", "MultiEdit"):
                with self.subTest(name=name, tool=tool):
                    self.assertEqual(run(SCRIPT, write_tool("/w/" + name, tool))[0], 0)

    def test_passes_other_files(self):
        self.assertEqual(run(SCRIPT, write_tool("/w/app.py"))[0], 0)


class BashTool(unittest.TestCase):
    def test_redirect_into_env_refused(self):
        for cmd in ("echo X=1 > .env", "echo X=1 >> .env.dev5"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run(SCRIPT, bash(cmd))[0], 2)

    def test_redirect_into_env_local_passes(self):
        self.assertEqual(run(SCRIPT, bash("echo X=1 > .env.local.dev5"))[0], 0)

    def test_writing_example_passes(self):
        for cmd in ("echo X=1 > .env.example", "cp /tmp/x .env.example"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run(SCRIPT, bash(cmd))[0], 0)

    def test_reading_passes(self):
        for cmd in ("cat .env", "grep X .env.dev5", "cp .env.example .env.local"):
            with self.subTest(cmd=cmd):
                self.assertEqual(run(SCRIPT, bash(cmd))[0], 0)


if __name__ == "__main__":
    unittest.main()
