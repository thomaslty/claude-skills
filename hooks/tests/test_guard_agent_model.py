import unittest

from hookrun import run

SCRIPT = "guard-agent-model.py"
PLAN = "Follow plan/my-feature/plan.md step 3."


def agent(subagent_type, prompt=PLAN, model=None):
    tool_input = {"description": "d", "prompt": prompt, "subagent_type": subagent_type}
    if model is not None:
        tool_input["model"] = model
    return {"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": tool_input}


class ModelParameter(unittest.TestCase):
    def test_wrong_family_refused(self):
        for kind, model in (
            ("dev-researcher", "opus"),
            ("dev-researcher", "claude-haiku-4-5"),
            ("dev-reviewer", "sonnet"),
            ("dev-reviewer", "fable"),
            ("dev-implementer", "sonnet"),
            ("dev-implementer", "haiku"),
        ):
            with self.subTest(kind=kind, model=model):
                code, _, err = run(SCRIPT, agent(kind, model=model))
                self.assertEqual(code, 2)
                self.assertIn("drop the model parameter", err.lower())

    def test_right_family_or_absent_passes(self):
        for kind, model in (
            ("dev-researcher", "sonnet"),
            ("dev-researcher", "claude-sonnet-5-5"),
            ("dev-reviewer", "opus"),
            ("dev-implementer", "claude-opus-5-5"),
            ("dev-reviewer", None),
            ("dev-researcher", None),
            ("dev-implementer", ""),
        ):
            with self.subTest(kind=kind, model=model):
                self.assertEqual(run(SCRIPT, agent(kind, model=model))[0], 0)


class PlanPath(unittest.TestCase):
    def test_missing_plan_refused(self):
        for kind in ("dev-implementer", "dev-reviewer"):
            for prompt in ("Implement the feature.", "see plan.md", "plan/x/ticket.md only"):
                with self.subTest(kind=kind, prompt=prompt):
                    code, _, err = run(SCRIPT, agent(kind, prompt=prompt))
                    self.assertEqual(code, 2)
                    self.assertIn("plan/<slug>/plan.md", err)

    def test_plan_named_passes(self):
        for kind in ("dev-implementer", "dev-reviewer"):
            with self.subTest(kind=kind):
                self.assertEqual(run(SCRIPT, agent(kind, prompt="Review against /w/plan/a-b/plan.md"))[0], 0)

    def test_researcher_needs_no_plan(self):
        self.assertEqual(run(SCRIPT, agent("dev-researcher", prompt="Look up X"))[0], 0)


class Untouched(unittest.TestCase):
    def test_other_calls_pass(self):
        self.assertEqual(run(SCRIPT, agent("general-purpose", prompt="x", model="haiku"))[0], 0)
        self.assertEqual(run(SCRIPT, agent("Explore", prompt="x"))[0], 0)
        self.assertEqual(run(SCRIPT, {"tool_name": "Bash", "tool_input": {"command": "ls"}})[0], 0)
        self.assertEqual(run(SCRIPT, {"tool_name": "Agent", "tool_input": {"prompt": "x"}})[0], 0)


if __name__ == "__main__":
    unittest.main()
