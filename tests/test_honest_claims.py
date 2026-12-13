"""What Prometheus tells the model (and the owner) about itself must match what the code does.

* The system prompt must not claim unrestricted operating-system authority, and every tool the code
  holds for confirmation (DANGEROUS_TOOLS) must be named in the prompt's confirmation rule.
* Without a sourced, dated price list there are no money figures: usage is reported in tokens only.
"""
import json
import os
import tempfile
import unittest

from test_desktop_core import run  # imports prometheus in a fresh interpreter (its import has side effects)


class SystemPromptIsHonest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as ws:
            cls.r = run(
                """
                import json, prometheus as p
                print(json.dumps({"prompt": p.SYSTEM_PROMPT, "dangerous": sorted(p.DANGEROUS_TOOLS)}))
                """,
                PROMETHEUS_HOME=home, PROMETHEUS_WORKSPACE=ws,
            )

    def test_no_claim_of_unrestricted_authority(self):
        prompt = self.r["prompt"].lower()
        for claim in ("full os-level authority", "omni-capable", "sovereign", "multi-agent multi-threaded"):
            self.assertNotIn(claim, prompt)
        self.assertIn("do not have unrestricted access", prompt)

    def test_identity_is_stated(self):
        # The sibling link (ATLAS's integration test) recognises Prometheus's own prompt by this name.
        self.assertTrue(self.r["prompt"].startswith("PROMETHEUS\nYou are Prometheus"))

    def test_every_gated_tool_is_named_as_needing_confirmation(self):
        rule = self.r["prompt"].split("Consequential tools", 1)[1]
        for tool in self.r["dangerous"]:
            self.assertIn(tool, rule, f"{tool} is held for confirmation by the code but not named in the prompt")


class NoUnsourcedPrices(unittest.TestCase):
    def test_usage_is_reported_in_tokens_not_money(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as ws:
            with open(os.path.join(home, "usage_log.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"ts": "2026-12-13T10:00:00", "provider": "groq", "prompt_tokens": 120, "completion_tokens": 30}) + "\n")
            r = run(
                """
                import json, prometheus as p
                print(json.dumps({"has_table": hasattr(p, "APPROX_COST_PER_MILLION_TOKENS"),
                                  "log": p.parse_usage_log(), "live": p.llm_router.usage_summary()}))
                """,
                PROMETHEUS_HOME=home, PROMETHEUS_WORKSPACE=ws,
            )
        self.assertFalse(r["has_table"])
        text = json.dumps(r["log"]) + json.dumps(r["live"])
        self.assertNotIn("cost_usd", text)
        self.assertEqual(r["log"]["providers"]["groq"]["prompt_tokens"], 120)


if __name__ == "__main__":
    unittest.main()
