import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests
import agent


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, text="", headers=None):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text or (json.dumps(json_data) if json_data is not None else "")
        self.headers = headers or {}

    def json(self):
        if self._json_data is None:
            raise ValueError("No JSON")
        return self._json_data


class TestAgentV73Fixes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.usage_path = Path(self.tmp.name) / ".cf_usage.json"
        agent.reset_cf_budget_tracker(path=self.usage_path, budget=4000)
        agent.reset_telemetry("test-run")
        agent._PAIR_COOLDOWN.clear()
        agent._DEAD_MODELS.clear()
        agent.ACTIVE_BRAIN = "gemini"
        agent.ACTIVE_GEMINI_MODEL = "gemini-3.8-flash"

    def tearDown(self):
        self.tmp.cleanup()

    def _make_posts(self, n):
        return [
            {
                "id": f"post_{i}",
                "title": f"Need invoice tool {i}",
                "body": "My clients pay 40 days late every single month and I need help.",
                "subreddit": "freelance",
                "author": f"user_{i}",
                "created": 1700000000 + i,
                "sim": 0.0,
                "url": f"https://www.reddit.com/comments/post_{i}/",
            }
            for i in range(n)
        ]

    def test_01_archive_retries_on_422_timeout_slow_down(self):
        arc = agent.Archive()
        r_422 = FakeResponse(422, {"error": "Timeout. Maybe slow down a bit"})
        r_ok = FakeResponse(200, {"data": [{"id": "p1"}]})
        with patch.object(arc.s, "get", side_effect=[r_422, r_ok]) as mock_get, \
             patch("agent.time.sleep"):
            res = arc._get("/posts/search", {"subreddit": "ATV"}, tries=3)
            self.assertEqual(res, {"data": [{"id": "p1"}]})
            self.assertEqual(mock_get.call_count, 2)
            # Since retry succeeded, no permanent error was recorded
            self.assertEqual(len(arc.errors), 0)

    def test_02_pass1_prompt_includes_product_and_audience_fitment(self):
        posts = self._make_posts(2)
        plan = {
            "product": "Model-specific ATV cargo boxes",
            "buyer": "ATV rider",
            "specific_problem": "universal box slides around",
            "not_buyers": [],
            "generic": False,
            "subreddits": ["ATV"],
            "example_posts": [],
        }

        def fake_llm(system, user, retries=1, num_predict=None, task="plan"):
            self.assertIn("asks for recommendations/fitment for PRODUCT, or fits AUDIENCE", user)
            return {"results": [{"id": "post_0", "match": True}, {"id": "post_1", "match": False}]}

        with patch("agent.llm_json", side_effect=fake_llm):
            decisions, failed = agent.stage1_batch_with_recovery(plan, "ATV cargo box buyers", posts)
            self.assertFalse(failed)
            self.assertTrue(decisions["post_0"])

    def test_03_same_model_key_rotation_resumes_without_reembedding(self):
        posts = self._make_posts(60)
        plan = {
            "product": "InvoiceChaser",
            "buyer": "Freelancer",
            "specific_problem": "clients pay 40 days late",
            "not_buyers": [],
            "generic": False,
            "subreddits": ["freelance"],
            "example_posts": [],
        }

        call_sizes = []

        def fake_post(url, json=None, timeout=60, headers=None):
            reqs = json["requests"]
            call_sizes.append((url, len(reqs)))
            if "key=k1" in url and len(reqs) == 50:
                return FakeResponse(200, {"embeddings": [{"values": [1.0, 0.0]} for _ in range(50)]})
            if "key=k1" in url and len(reqs) == 11:
                return FakeResponse(429, {"error": {"message": "per-day quota"}})
            if "key=k2" in url:
                return FakeResponse(200, {"embeddings": [{"values": [0.9, 0.1]} for _ in range(len(reqs))]})
            raise AssertionError(f"Unexpected call: {url} len={len(reqs)}")

        with patch.dict(os.environ, {"GEMINI_API_KEY": "k1", "GEMINI_API_KEY_2": "k2"}), \
             patch("agent.requests.post", side_effect=fake_post):
            ranked = agent.rank_semantic(plan, posts, None, max_posts=20)
            self.assertEqual(len(ranked), 20)
            self.assertEqual([sz for _, sz in call_sizes], [50, 11, 11])

    def test_04_partial_gemini_plus_cloudflare_partition_no_reembedding(self):
        posts = self._make_posts(60)
        plan = {
            "product": "InvoiceChaser",
            "buyer": "Freelancer",
            "specific_problem": "clients pay 40 days late",
            "not_buyers": [],
            "generic": False,
            "subreddits": ["freelance"],
            "example_posts": [],
        }
        cf_input_counts = []

        def fake_post(url, json=None, timeout=60, headers=None):
            if "generativelanguage.googleapis.com" in url:
                reqs = json["requests"]
                if len(reqs) == 50:
                    return FakeResponse(200, {"embeddings": [{"values": [1.0, 0.0]} for _ in range(50)]})
                return FakeResponse(429, {"error": {"message": "per-day quota"}})
            inputs = json["input"]
            cf_input_counts.append(len(inputs))
            return FakeResponse(
                200,
                {
                    "model": agent.CF_MODEL_EMBED,
                    "data": [{"index": idx, "embedding": [0.5, 0.5, 0.5]} for idx in range(len(inputs))],
                    "usage": {"prompt_tokens": 200},
                },
            )

        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "k1",
                "CLOUDFLARE_API_TOKEN": "cf_tok",
                "CLOUDFLARE_ACCOUNT_ID": "cf_acct",
            },
        ), patch("agent.requests.post", side_effect=fake_post):
            ranked = agent.rank_semantic(plan, posts, None, max_posts=10)
            self.assertEqual(len(ranked), 10)
            self.assertEqual(cf_input_counts, [12])


if __name__ == "__main__":
    unittest.main()
