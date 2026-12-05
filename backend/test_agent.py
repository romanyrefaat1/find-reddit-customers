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
            self.assertIn("Signal C: Active tool evaluation", user)
            self.assertIn("PRODUCT:", user)
            self.assertIn("AUDIENCE:", user)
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




from unittest import mock
import tempfile
import json
import time

from audit_trail import RunAuditTrail, redact_secrets
from product_profile import (
    detect_competitors_in_text,
    generate_structured_queries,
    normalize_competitor_database,
    normalize_product_profile,
)
from providers import ObservableArcticClient, build_comment_candidates, google_bing_reddit_search, pullpush_global_search
from qualification import assign_priority_tier, compute_freshness, rank_qualified_leads


class Phase2Through11Tests(unittest.TestCase):
    def test_search_plan_preserves_queries_across_sharpen(self):
        raw_plan = {
            "product": "Expandi",
            "buyer": "Sales Manager",
            "specific_problem": "Manual LinkedIn outreach",
            "generic": True,
            "subreddits": ["sales", "leadgeneration"],
            "subreddit_queries": ["outbound"],
            "search_queries": ["best linkedin automation tools", "alternatives to dripify"],
            "competitors": [{"name": "Dripify", "category": "direct"}],
            "example_posts": ["Looking for a linkedin automation tool for my team?"],
        }
        norm = agent._normalize_plan(raw_plan)
        self.assertIn("best linkedin automation tools", norm["search_queries"])
        refined_resp = {
            "product": "Expandi",
            "buyer": "Sales Manager",
            "specific_problem": "Coordinating LinkedIn and email sequences",
            "generic": False,
            "subreddits": ["sales", "b2bmarketing"],
            "subreddit_queries": ["outbound"],
            "search_queries": ["linkedin and cold email automation", "alternatives to dripify"],
            "example_posts": ["p1 " * 10, "p2 " * 10, "p3 " * 10],
        }
        with mock.patch("agent.llm_json", return_value=refined_resp):
            sharpened = agent.sharpen_plan("page", "sales teams", norm, max_rounds=1)
        self.assertTrue(len(sharpened["search_queries"]) >= 2)
        self.assertEqual(sharpened["competitors"][0]["name"], "Dripify")

    def test_competitor_ambiguity_and_detection(self):
        db = normalize_competitor_database([
            {"name": "Dripify", "category": "direct"},
            {"name": "Clay", "category": "adjacent"},
        ])
        self.assertEqual(detect_competitors_in_text("I am making pottery with clay today", db), [])
        hits = detect_competitors_in_text("We use Clay for outbound enrichment automation", db)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["name"], "Clay")
        hits2 = detect_competitors_in_text("Dripify banned my account again", db)
        self.assertEqual(hits2[0]["name"], "Dripify")

    def test_provider_failures_logged_separately_from_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit = RunAuditTrail(Path(tmp), "prov-test", "https://expandi.io", "sales")
            class FailResp:
                status_code = 503
                text = "unavailable"
                headers = {}
                def json(self): return {}
            class EmptyResp:
                status_code = 200
                text = '{"data": []}'
                headers = {}
                def json(self): return {"data": []}
            errs = set()
            with mock.patch("providers.requests.Session.get", side_effect=[FailResp(), FailResp(), FailResp(), EmptyResp()]),                  mock.patch("providers.time.sleep", return_value=None):
                pullpush_global_search(["q_fail", "q_empty"], 30, errs, audit=audit)
            act_lines = [json.loads(l) for l in (audit.run_dir / "retrieval/provider_activity.jsonl").read_text().splitlines()]
            outcomes = [a["outcome"] for a in act_lines]
            self.assertIn("failed", outcomes)
            self.assertIn("ok_empty", outcomes)

    def test_all_eligible_posts_reach_pass1_without_top100_cutoff(self):
        posts = [
            {"id": f"p{i}", "source_type": "post", "title": f"Post {i}", "body": "Looking for outbound tool " * 3, "subreddit": "sales", "author": f"u{i}", "created": time.time(), "sim": 0.0, "url": f"https://www.reddit.com/comments/p{i}/"}
            for i in range(125)
        ]
        seen_in_pass1 = []
        def fake_p1(plan, audience, batch):
            seen_in_pass1.extend(x["id"] for x in batch)
            return ({str(x["id"]): False for x in batch}, False)
        plan = {"product": "Expandi", "buyer": "Sales", "specific_problem": "Outreach", "not_buyers": [], "example_posts": []}
        with mock.patch("agent.rank_semantic", return_value=posts),              mock.patch("agent.stage1_batch_with_recovery", side_effect=fake_p1):
            agent.screen_candidates(plan, "sales", posts, max_posts=100, embed_model="embed")
        self.assertEqual(len(seen_in_pass1), 125)

    def test_comment_discovery_pagination_nesting_and_author_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit = RunAuditTrail(Path(tmp), "comm-test", "https://expandi.io", "sales")
            arc = ObservableArcticClient(audit=audit)
            page1 = [
                {"id": "c1", "author": "commenter_alice", "body": "I have been using Dripify for 3 months and hate it, looking for an alternative.", "created_utc": time.time() - 86400, "score": 5, "parent_id": "t3_p1", "link_id": "t3_p1", "subreddit": "sales", "permalink": "/r/sales/comments/p1/_/c1/"},
                {"id": "c2", "author": "commenter_bob", "body": "Same here, Dripify follow-ups keep breaking for our team too.", "created_utc": time.time() - 3600, "score": 3, "parent_id": "t1_c1", "link_id": "t3_p1", "subreddit": "sales", "permalink": "/r/sales/comments/p1/_/c2/"},
                {"id": "c3", "author": "[deleted]", "body": "[removed]", "created_utc": time.time(), "score": 1, "parent_id": "t3_p1", "link_id": "t3_p1", "subreddit": "sales"},
            ]
            parent_post = {"id": "p1", "title": "What is the best LinkedIn automation software?", "body": "Curious what people use.", "subreddit": "sales", "author": "post_owner_dave", "created": time.time() - 180 * 86400, "num_comments": 3, "url": "https://www.reddit.com/comments/p1/"}
            with mock.patch.object(arc, "comments_for_post", return_value=page1):
                raw, norm = build_comment_candidates(arc, [parent_post], audit=audit)
            self.assertEqual(len(raw), 3)
            self.assertEqual(len(norm), 2)
            self.assertEqual(norm[0]["author"], "commenter_alice")
            self.assertEqual(norm[0]["parent_post_author"], "post_owner_dave")
            self.assertEqual(norm[1]["parent_comment_id"], "c1")
            self.assertIn("commenter_alice", norm[1]["ancestor_context"])
            # Evidence from parent post must NOT validate comment
            self.assertFalse(agent.evidence_ok("What is the best LinkedIn automation software?", norm[0]))
            self.assertTrue(agent.evidence_ok("using Dripify for 3 months and hate it", norm[0]))
            # Comment freshness uses its own timestamp (1 day old = Very fresh), not parent post (180 days old = Stale)
            f = compute_freshness(norm[0]["created"])
            self.assertEqual(f["freshness_category"], "Very fresh")

    def test_deterministic_priority_tiers_and_recency_ranking(self):
        # P1: Competitor dissatisfaction
        t1, sig1, _ = assign_priority_tier({
            "competitor_usage": True, "firsthand_experience": True, "frustration": "strong",
            "concrete_unmet_need": True, "switching_intent": True, "product_fit": "strong", "buyer_fit": "high",
        })
        self.assertEqual(t1, "P1")
        self.assertIn("Signal A: Competitor Usage & Friction", sig1)

        # P2: Active tool evaluation
        t2, sig2, _ = assign_priority_tier({
            "active_tool_evaluation": True, "product_fit": "moderate", "buyer_fit": "medium",
        })
        self.assertEqual(t2, "P2")

        # Rejected: Generic discussion
        t_rej, _, _ = assign_priority_tier({
            "product_fit": "weak", "buyer_fit": "low",
        })
        self.assertEqual(t_rej, "Rejected")

        # Recency orders within tier, but P1 older beats P2 fresher
        leads = [
            {"id": "p2_fresh", "priority_tier": "P2", "product_fit": "strong", "buyer_fit": "high", "age_days": 1.0, "evidence_quality": "high", "sim": 0.8},
            {"id": "p1_older", "priority_tier": "P1", "product_fit": "strong", "buyer_fit": "high", "age_days": 20.0, "evidence_quality": "high", "sim": 0.6},
            {"id": "p1_fresh", "priority_tier": "P1", "product_fit": "strong", "buyer_fit": "high", "age_days": 2.0, "evidence_quality": "high", "sim": 0.5},
        ]
        ranked = rank_qualified_leads(leads)
        self.assertEqual([l["id"] for l in ranked], ["p1_fresh", "p1_older", "p2_fresh"])

    def test_audit_trail_secret_redaction_and_interruption_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit = RunAuditTrail(Path(tmp), "sec-test", "https://expandi.io", "sales")
            audit.log_error("test", "Failed with Authorization: Bearer secret123 and ?key=AIzaSyDummySecretValue1234567890")
            audit.append_jsonl("retrieval/fetched_posts.jsonl", {"id": "x1", "api_key": "supersecret"})
            # Simulate interruption before finalize()
            err_text = (audit.run_dir / "logs/errors.jsonl").read_text(encoding="utf-8")
            post_text = (audit.run_dir / "retrieval/fetched_posts.jsonl").read_text(encoding="utf-8")
            self.assertNotIn("secret123", err_text)
            self.assertNotIn("AIzaSyDummy", err_text)
            self.assertNotIn("supersecret", post_text)
            self.assertIn("[REDACTED]", post_text)


    def test_strict_boundaries_crosspost_dedup_and_overall_tier(self):
        from qualification import deduplicate_records
        t_oos, _, _ = assign_priority_tier({
            "explicit_product_demand": True, "product_fit": "strong", "buyer_fit": "high",
            "product_boundary_fit": "out_of_scope", "matched_feature": "none",
        })
        self.assertEqual(t_oos, "Rejected")

        r1 = {"id": "a1", "source_type": "post", "author": "founder1", "title": "Best LinkedIn tool?", "created": 1700000000}
        r2 = {"id": "b2", "source_type": "post", "author": "Founder1", "title": "Best LinkedIn tool", "created": 1700000100}
        uniq, dups = deduplicate_records([r1, r2])
        self.assertEqual(len(uniq), 1)
        self.assertEqual(len(dups), 1)

        low_only = [{"score": 6, "priority_tier": "P3"} for _ in range(40)]
        tier_lbl, _ = agent.overall_demand_tier(low_only, seen_count=1000)
        self.assertEqual(tier_lbl, "none")


    def test_comments_for_post_uses_t3_prefix(self):
        arc = ObservableArcticClient()
        seen_params = []
        def fake_get(path, params, tries=2, target_label="", pagination_cursor=""):
            seen_params.append((path, params))
            return {"data": []}
        with mock.patch.object(arc, "_get", side_effect=fake_get):
            arc.comments_for_post("1y0fhpq")
        self.assertEqual(seen_params[0][0], "/comments/search")
        self.assertEqual(seen_params[0][1]["link_id"], "t3_1y0fhpq")


    def test_all_log_captures_posts_and_llm_responses(self):
        with tempfile.TemporaryDirectory() as tmp:
            mirror = Path(tmp) / "data" / "r1" / "all.log"
            audit = RunAuditTrail(Path(tmp) / "runs", "r1", "https://expandi.io", "sales", all_log_mirror=mirror)
            audit.append_jsonl_many("retrieval/raw_posts.jsonl", [{"id": "p1", "title": "Need LinkedIn tool"}])
            audit.log_model_usage(stage="pass1", provider="gemini", model="gemini-3.5-flash-lite", record_id="p1", raw_response={"results": [{"id": "p1", "match": True}]})
            audit.log_model_usage(stage="pass2", provider="gemini", model="gemini-3.8-flash", record_id="p1", raw_response={"explicit_product_demand": True})
            txt = mirror.read_text(encoding="utf-8")
            self.assertIn("Need LinkedIn tool", txt)
            self.assertIn("llm:pass1:gemini", txt)
            self.assertIn("llm:pass2:gemini", txt)


    def test_author_level_competitor_grounding_and_body_field(self):
        from qualification import build_final_lead_record, compute_freshness, enforce_author_signal_grounding
        post = {
            "id": "1y0fhpq", "source_type": "post", "author": "RochestieRouzet22",
            "title": "What's the cheapest stack that runs LinkedIn and cold email together right now?",
            "body": "Missed a warm LinkedIn reply for 4 days because I only checked Gmail.",
            "subreddit": "GrowthHacking", "created": time.time() - 86400, "url": "https://www.reddit.com/comments/1y0fhpq/",
        }
        comp_db = normalize_competitor_database(
            [{"name": "Expandi", "category": "direct"}, {"name": "Dripify", "category": "direct"}],
            own_product_name="Expandi", own_host="expandi.io",
        )
        self.assertEqual([c["name"] for c in comp_db], ["Dripify"])

        # Case 1: LLM hallucinates own product 'Expandi'
        v1 = enforce_author_signal_grounding(
            post,
            {"competitor_usage": True, "competitor_name": "Expandi", "switching_intent": True, "frustration": "moderate"},
            comp_db, own_product_name="Expandi", own_host="expandi.io",
        )
        self.assertFalse(v1["competitor_usage"])
        self.assertEqual(v1["competitor_name"], "")
        self.assertFalse(v1["switching_intent"])

        # Case 2: LLM attributes 'Dripify' from another comment to the post author
        v2 = enforce_author_signal_grounding(
            post,
            {"competitor_usage": True, "competitor_name": "Dripify", "switching_intent": True, "frustration": "moderate"},
            comp_db, own_product_name="Expandi", own_host="expandi.io",
        )
        self.assertFalse(v2["competitor_usage"])
        self.assertEqual(v2["competitor_name"], "")
        self.assertFalse(v2["switching_intent"])

        # Lead record includes body
        lead = build_final_lead_record(post, v2, "P2", ["Signal B: Explicit Product Demand"], compute_freshness(post["created"]), "verified_verbatim")
        self.assertEqual(lead["body"], post["body"])


    def test_everything_stays_in_data_runid(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            run_dir = data_dir / "run-123"
            audit = RunAuditTrail(data_dir, "run-123", "https://expandi.io", "sales", all_log_mirror=run_dir / "all.log", exact_run_dir=run_dir)
            audit.append_jsonl_many("retrieval/raw_posts.jsonl", [{"id": "p1", "title": "Need tool"}])
            self.assertTrue((run_dir / "manifest.json").is_file())
            self.assertTrue((run_dir / "all.log").is_file())
            self.assertTrue((run_dir / "retrieval" / "raw_posts.jsonl").is_file())
            self.assertFalse((Path(tmp) / "runs").exists())

if __name__ == "__main__":
    unittest.main()
