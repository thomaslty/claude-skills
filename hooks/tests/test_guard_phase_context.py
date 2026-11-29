import json
import os
import tempfile
import unittest

from hookrun import run

SCRIPT = "guard-phase-context.py"


def entry(inp=0, read=0, created=0, kind="assistant"):
    return {"type": kind, "message": {"model": "claude-opus-5-5", "usage": {
        "input_tokens": inp, "cache_read_input_tokens": read, "cache_creation_input_tokens": created, "output_tokens": 9}}}


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "s.jsonl")

    def transcript(self, entries):
        with open(self.path, "w") as f:
            f.write("\n".join(json.dumps(e) for e in entries) + "\n")

    def prompt(self, text):
        return {"hook_event_name": "UserPromptSubmit", "prompt": text, "transcript_path": self.path}

    def test_big_context_refuses_the_two_phases(self):
        self.transcript([entry(1, 100000, 50000)])
        for text in ("/dev:2-implement", "/dev:3-review plan/x/plan.md", "  /dev:3-review", "/dev:2-implement\nmore"):
            with self.subTest(text=text):
                code, _, err = run(SCRIPT, self.prompt(text))
                self.assertEqual(code, 2)
                self.assertIn("/compact", err)
                self.assertIn("/clear", err)

    def test_small_context_passes(self):
        self.transcript([entry(1, 100000, 49998)])  # exactly 150,000
        self.assertEqual(run(SCRIPT, self.prompt("/dev:2-implement"))[0], 0)

    def test_sum_of_three_fields(self):
        self.transcript([entry(50001, 50000, 50000)])
        self.assertEqual(run(SCRIPT, self.prompt("/dev:3-review"))[0], 2)

    def test_last_assistant_entry_decides(self):
        self.transcript([entry(0, 400000, 0), entry(5, 20000, 0), {"type": "user"}])
        self.assertEqual(run(SCRIPT, self.prompt("/dev:2-implement"))[0], 0)

    def test_other_prompts_pass_whatever_the_context(self):
        self.transcript([entry(0, 400000, 0)])
        for text in ("hello", "/dev:1-design", "/dev:2-implementation", "please run /dev:2-implement", "/dev:3-reviewer"):
            with self.subTest(text=text):
                self.assertEqual(run(SCRIPT, self.prompt(text))[0], 0)

    def test_unreadable_transcript_passes(self):
        p = self.prompt("/dev:2-implement")
        p["transcript_path"] = os.path.join(self.dir.name, "missing.jsonl")
        self.assertEqual(run(SCRIPT, p), (0, "", ""))
        del p["transcript_path"]
        self.assertEqual(run(SCRIPT, p), (0, "", ""))
        with open(self.path, "w") as f:
            f.write("garbage\n")
        self.assertEqual(run(SCRIPT, self.prompt("/dev:2-implement")), (0, "", ""))
        self.transcript([{"type": "user"}])
        self.assertEqual(run(SCRIPT, self.prompt("/dev:2-implement")), (0, "", ""))

    def test_a_long_transcript_is_only_read_at_the_tail(self):
        big = {"type": "user", "message": "x" * 300000}
        self.transcript([entry(0, 400000, 0)] + [big] * 20 + [entry(1, 10, 0)])
        self.assertEqual(run(SCRIPT, self.prompt("/dev:2-implement"))[0], 0)


if __name__ == "__main__":
    unittest.main()
