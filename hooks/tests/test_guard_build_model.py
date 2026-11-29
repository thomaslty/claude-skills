import json
import os
import tempfile
import unittest

from hookrun import run, write_tool

SCRIPT = "guard-build-model.py"
CODE_FILES = ["a.py", "a.js", "a.jsx", "a.mjs", "a.cjs", "a.ts", "a.tsx", "a.sql", "a.css", "a.scss", "a.html", "a.cs", "a.sh"]


def entry(model, kind="assistant"):
    return {"type": kind, "message": {"model": model, "usage": {"input_tokens": 1}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.session = "sess1"
        self.main = os.path.join(self.dir.name, self.session + ".jsonl")

    def transcript(self, path, entries):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("\n".join(json.dumps(e) for e in entries) + "\n")

    def payload(self, path, tool="Write", agent_id=None):
        p = write_tool(path, tool)
        p["transcript_path"] = self.main
        p["session_id"] = self.session
        if agent_id:
            p["agent_id"] = agent_id
        return p

    def sub(self, agent_id, entries):
        self.transcript(os.path.join(self.dir.name, self.session, "subagents", f"agent-{agent_id}.jsonl"), entries)


class MainSession(Base):
    def test_fable_and_mythos_refused_for_every_code_extension(self):
        for model in ("claude-fable-5", "claude-mythos-5"):
            self.transcript(self.main, [entry("claude-opus-5-5"), entry(model)])
            for name in CODE_FILES:
                with self.subTest(model=model, name=name):
                    code, _, err = run(SCRIPT, self.payload("/w/src/" + name))
                    self.assertEqual(code, 2)
                    self.assertIn("/w/src/" + name, err)
                    self.assertIn(model, err)
                    self.assertIn("Sonnet or Opus agent", err)

    def test_every_file_tool_refused(self):
        self.transcript(self.main, [entry("claude-fable-5")])
        for tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            with self.subTest(tool=tool):
                self.assertEqual(run(SCRIPT, self.payload("/w/a.py", tool))[0], 2)

    def test_cheaper_models_pass(self):
        for model in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-4-5"):
            self.transcript(self.main, [entry(model)])
            with self.subTest(model=model):
                self.assertEqual(run(SCRIPT, self.payload("/w/a.py"))[0], 0)

    def test_the_last_assistant_entry_decides(self):
        self.transcript(self.main, [entry("claude-fable-5"), entry("claude-sonnet-5-5"), {"type": "system"}, {"type": "user"}])
        self.assertEqual(run(SCRIPT, self.payload("/w/a.py"))[0], 0)

    def test_other_file_types_pass(self):
        self.transcript(self.main, [entry("claude-fable-5")])
        for name in ("a.md", "a.json", "a.yaml", "Makefile", "a.txt", "a.ipynb", ".env.local"):
            with self.subTest(name=name):
                self.assertEqual(run(SCRIPT, self.payload("/w/" + name))[0], 0)

    def test_tmp_paths_pass(self):
        self.transcript(self.main, [entry("claude-fable-5")])
        for path in ("/tmp/a.py", "/private/tmp/x/a.sh"):
            with self.subTest(path=path):
                self.assertEqual(run(SCRIPT, self.payload(path))[0], 0)
        self.assertEqual(run(SCRIPT, self.payload("/var/folders/zz/T/a.py"), env={"TMPDIR": "/var/folders/zz/T/"})[0], 0)
        self.assertEqual(run(SCRIPT, self.payload("/var/folders/zz/T/a.py"))[0], 2)

    def test_unreadable_model_passes_silently(self):
        for payload in (
            {"tool_name": "Write", "tool_input": {"file_path": "/w/a.py"}},
            self.payload("/w/a.py"),  # transcript file does not exist yet
        ):
            code, out, err = run(SCRIPT, payload)
            self.assertEqual((code, out, err), (0, "", ""))
        self.transcript(self.main, [{"type": "user"}, {"type": "assistant", "message": {}}])
        self.assertEqual(run(SCRIPT, self.payload("/w/a.py")), (0, "", ""))
        with open(self.main, "w") as f:
            f.write("not json at all\n")
        self.assertEqual(run(SCRIPT, self.payload("/w/a.py")), (0, "", ""))

    def test_other_tools_pass(self):
        self.transcript(self.main, [entry("claude-fable-5")])
        p = self.payload("/w/a.py")
        p["tool_name"] = "Read"
        self.assertEqual(run(SCRIPT, p)[0], 0)


class Subagent(Base):
    def test_subagent_uses_its_own_transcript(self):
        self.transcript(self.main, [entry("claude-fable-5")])
        self.sub("abc", [entry("claude-sonnet-5-5")])
        self.assertEqual(run(SCRIPT, self.payload("/w/a.py", agent_id="abc"))[0], 0)

    def test_fable_subagent_refused(self):
        self.transcript(self.main, [entry("claude-sonnet-5-5")])
        self.sub("abc", [entry("claude-fable-5")])
        self.assertEqual(run(SCRIPT, self.payload("/w/a.py", agent_id="abc"))[0], 2)

    def test_missing_subagent_transcript_passes_not_the_parents_model(self):
        self.transcript(self.main, [entry("claude-fable-5")])
        self.assertEqual(run(SCRIPT, self.payload("/w/a.py", agent_id="nope")), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
