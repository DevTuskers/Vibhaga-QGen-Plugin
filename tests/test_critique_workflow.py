import asyncio
import json
import os
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/generate/critique-workflow.py"


class WorkflowAgentError(Exception):
    pass


class CritiqueWorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.critic = self.root / "wt/test/critic"
        self.config = self.root / "wt/current-critique.json"
        self.config.parent.mkdir()
        self.script = self.root / "skills/generate/critique-workflow.py"
        self.script.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPT, self.script)
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "run-gates.py").touch()
        self.events = []
        self.logs = []
        self.fails = None
        env = patch.dict(os.environ, {"HOME": temp.name})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("VIBHAGA_QGEN_ROOT", None)

    def run_round(self, config):
        self.config.write_text(json.dumps({"plugin": str(self.root), **config}), encoding="utf-8")

        async def register(meta):
            self.events.append("register")

        async def agent(prompt, **kwargs):
            self.events.append((prompt, kwargs))
            if self.fails and kwargs["label"].startswith(self.fails):
                raise WorkflowAgentError("critic timed out")
            props = kwargs["schema"]["properties"]
            return {key: {"string": "", "integer": 0, "array": []}[spec["type"]]
                    for key, spec in props.items()} | {"verdict": "SATISFIED"}

        async def parallel(calls):
            self.events.append("parallel")
            return await asyncio.gather(*(call() for call in calls))

        runpy.run_path(str(self.script), init_globals={
            "register_workflow": register, "agent": agent, "parallel": parallel,
            "log": self.logs.append, "WorkflowAgentError": WorkflowAgentError,
        })

    def batch(self, figures):
        return {
            "stage": "batch", "round": 2, "batch_id": "example",
            "corpus": "/test/corpus", "db_env": "/test/db.env", "vc": "/test/vc", "figures": figures,
            "chunks": [{
                "questions": [13, 24],
                "reports": {kind: str(self.critic / f"{kind}/r2.md") for kind in ("content", "diagram")},
                "previous": {"diagram": {"report": "/test/previous.md", "rows": "/test/hashes.txt"}},
            }],
        }

    def test_plan_uses_one_shared_agent_with_plan_inputs(self):
        self.run_round({
            "stage": "plan", "round": 1, "reports": {"plan": str(self.critic / "plan-r1.md")},
            "run_inputs": "/test/run-inputs.md",
            "plan": {"items": "/test/plan.yaml", "similar": "/test/similar.json",
                     "dedup": "/test/dedup.md", "signals": "/test/signals.md", "cards": ["/test/card.yaml"]},
        })
        registered, (prompt, kwargs) = self.events
        self.assertEqual(registered, "register")
        self.assertIn('Mode: plan\n', prompt)
        self.assertIn('cards ["/test/card.yaml"]', prompt)
        self.assertIn("Run inputs path: /test/run-inputs.md.", prompt)
        self.assertIn("replace", kwargs["schema"]["required"])
        self.assertEqual(kwargs["vm_mode"], "shared")
        self.assertNotIn("mode", kwargs)

    def test_plan_without_signals_says_none(self):
        self.run_round({
            "stage": "plan", "round": 1,
            "reports": {"plan": str(self.critic / "plan-r1.md"),
                        "accessibility": str(self.critic / "access/plan-access-r1.md")},
            "plan": {"items": "/test/plan.yaml", "similar": "/test/similar.json",
                     "dedup": "/test/dedup.md", "cards": ["/test/card.yaml"]},
        })
        for prompt, _ in self.events[2:]:
            self.assertIn("signals none; ", prompt)

    def test_figures_dispatch_both_critics_in_parallel(self):
        self.run_round(self.batch(figures=True))
        registered, parallel, (content, content_args), (diagram, diagram_args) = self.events
        self.assertEqual((registered, parallel), ("register", "parallel"))
        self.assertIn("qgen-critic.md", content)
        self.assertIn("qgen-diagram-critic.md", diagram)
        self.assertIn("Chunk: questions 13..24. Previous report: /test/previous.md. "
                      "Previous rows: /test/hashes.txt.", diagram)
        self.assertEqual((content_args["vm_mode"], diagram_args["vm_mode"]), ("shared", "shared"))

    def test_figureless_batch_dispatches_only_content(self):
        self.run_round(self.batch(figures=False))
        self.assertEqual(len(self.events), 2)
        self.assertIn("qgen-critic.md", self.events[1][0])

    def test_gloss_critic_dispatches_with_gloss_flag(self):
        config = self.batch(figures=False)
        config["gloss"] = True
        config["chunks"][0]["reports"]["gloss"] = str(self.critic / "chunk/gloss/r1.md")
        self.run_round(config)
        registered, parallel, (content, content_args), (gloss, gloss_args) = self.events
        self.assertEqual((registered, parallel), ("register", "parallel"))
        self.assertIn("qgen-critic.md", content)
        self.assertIn("qgen-term-gloss-critic.md", gloss)
        self.assertIn("Audit Sinhala technical terms and English glosses", gloss)
        self.assertEqual(gloss_args["vm_mode"], "shared")

    def test_plan_dispatches_accessibility_critic_in_parallel(self):
        self.run_round({
            "stage": "plan", "round": 1,
            "reports": {"plan": str(self.critic / "plan-r1.md"),
                        "accessibility": str(self.critic / "access/plan-access-r1.md")},
            "plan": {"items": "/test/plan.yaml", "similar": "/test/similar.json",
                     "dedup": "/test/dedup.md", "signals": "/test/signals.md",
                     "cards": ["/test/card.yaml"], "notes": "/test/notes.md"},
            "previous": {"accessibility": {"report": "/test/previous-access.md"}},
        })
        registered, parallel, (plan, plan_args), (access, access_args) = self.events
        self.assertEqual((registered, parallel), ("register", "parallel"))
        self.assertIn("qgen-critic.md", plan)
        self.assertIn("qgen-accessibility-critic.md", access)
        self.assertIn("Mode: plan", access)
        self.assertIn("notes /test/notes.md", access)
        self.assertIn("accessibility per your profile", access)
        self.assertIn("Previous report: /test/previous-access.md.", access)
        self.assertIn("replace", access_args["schema"]["required"])
        self.assertEqual((plan_args["vm_mode"], access_args["vm_mode"]), ("shared", "shared"))

    def test_split_batch_carries_one_diagram_critic(self):
        config = self.batch(figures=True)
        first = {
            "questions": [1, 12],
            "critics": ["content"],
            "reports": {"content": str(self.critic / "first/content/r2.md")},
            "previous": {"content": {"report": "/test/first/previous.md", "rows": "/test/first/rows"}},
        }
        config["chunks"].insert(0, first)
        self.run_round(config)
        registered, parallel, (first_content, _), (second_content, _), (second_diagram, _) = self.events
        self.assertEqual((registered, parallel), ("register", "parallel"))
        self.assertIn("Chunk: questions 1..12. Previous report: /test/first/previous.md. "
                      "Previous rows: /test/first/rows.", first_content)
        self.assertIn("qgen-critic.md", first_content)
        self.assertIn("qgen-critic.md", second_content)
        self.assertIn("qgen-diagram-critic.md", second_diagram)
        self.assertIn("Chunk: questions 13..24.", second_diagram)

    def test_detached_copy_uses_home_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            checkout = home / "repos/Vibhaga-QGen-Plugin"
            checkout.parent.mkdir()
            shutil.move(self.root / "wt", checkout / "wt")
            self.root = checkout
            self.config = checkout / "wt/current-critique.json"
            self.critic = checkout / "wt/test/critic"
            self.script = home / "tmp/critique-workflow.py"
            self.script.parent.mkdir()
            shutil.copyfile(SCRIPT, self.script)
            with patch.dict(os.environ, {"HOME": directory}):
                self.run_round(self.batch(figures=True))
        self.assertEqual(self.events[:2], ["register", "parallel"])

    def test_detached_copy_can_use_explicit_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            self.script = Path(directory) / "critique-workflow.py"
            shutil.copyfile(SCRIPT, self.script)
            with patch.dict(os.environ, {"VIBHAGA_QGEN_ROOT": str(self.root)}):
                self.run_round(self.batch(figures=False))
        self.assertEqual(len(self.events), 2)

    def test_mismatched_checkout_stops_before_agents(self):
        with self.assertRaisesRegex(ValueError, "plugin path must match"):
            self.run_round({**self.batch(figures=False), "plugin": str(self.root / "other")})
        self.assertEqual(self.events, ["register"])

    def test_agent_error_logged_and_fails_round(self):
        self.fails = "diagram"
        with self.assertRaisesRegex(RuntimeError, "Critique agent failed"):
            self.run_round(self.batch(figures=True))
        content, diagram = json.loads(self.logs[-1])["results"]
        self.assertEqual(content["verdict"], "SATISFIED")
        self.assertEqual(diagram["error"], "critic timed out")

    def test_round_cap_prevents_agent_calls(self):
        with self.assertRaisesRegex(ValueError, "plan critique round limit exceeded"):
            self.run_round({"stage": "plan", "round": 3})
        self.assertEqual(self.events, ["register"])

    def test_explicit_owner_approval_allows_only_third_plan_round(self):
        config = {
            "stage": "plan", "round": 3, "owner_approved_plan_round_3": True,
            "reports": {"plan": str(self.critic / "plan-r3.md")},
            "plan": {"items": "/test/replacements.yaml", "similar": "/test/similar.json",
                     "dedup": "/test/dedup.md", "signals": "/test/signals.md", "cards": []},
        }
        self.run_round(config)
        self.assertEqual(len(self.events), 2)
        self.assertIn("/test/replacements.yaml", self.events[1][0])
        for changes in ({"round": 4}, {"stage": "batch"}, {"owner_approved_plan_round_3": "true"}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "owner_approved_plan_round_3"):
                self.run_round({**config, **changes})

    def test_plan_without_accessibility_report_runs_plan_only(self):
        self.run_round({
            "stage": "plan", "round": 1, "reports": {"plan": str(self.critic / "plan-r1.md")},
            "plan": {"items": "/test/plan.yaml", "similar": "/test/similar.json",
                     "dedup": "/test/dedup.md", "signals": "/test/signals.md", "cards": []},
        })
        self.assertEqual(len(self.events), 2)
        self.assertIn("Mode: plan", self.events[1][0])
