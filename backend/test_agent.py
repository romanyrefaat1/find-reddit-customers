import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import agent


class TestAgentV81(unittest.TestCase):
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

    def _make_post(self, pid, title, body, author="alice", age_days=2, subreddit="saas"):
        return {
            "id": pid,
            "title": title,
            "body": body,
            "subreddit": subreddit,
            "author": author,
            "created": time.time() - age_days * 86400,
            "sim": 0.0,
            "sim_percentile": 0.0,
            "retrieval_strategies": [],
            "url": f"https://www.reddit.com/comments/{pid}/",
        }

    def _make_plan(self):
        return {
            "product": "FindRedditCustomers — automated Reddit customer discovery software",
            "buyer": "SaaS founder or indie maker looking for early customers",
            "specific_problem": "Manually scanning Reddit threads for prospects who want an alternative or need a solution",
            "capabilities": ["Multi-strategy Reddit thread discovery", "AI buyer-intent qualification"],
            "solved_problems": ["Finding high-intent Reddit buyers without manual scrolling"],
            "intended_situations": ["Founder tired of manual Reddit search or overpriced monitoring tools"],
            "unsolved_problems": ["Done-for-you outreach agency services", "Hiring a marketing cofounder"],
            "excluded_buyers": ["People hiring agencies or freelancers to run outreach for them"],
            "better_fit_use_cases": ["Self-serve founders wanting fast Reddit prospect qualification"],
            "not_buyers": ["People hiring agencies or marketing cofounders"],
            "generic": False,
            "subreddits": ["saas"],
            "keywords": ["reddit", "customers"],
            "competitors": ["CompetitorX", "ToolY"],
            "intent_phrases": ["alternative to", "looking for"],
            "example_posts": [],
        }

    # Case A: Strong competitor dissatisfaction -> Qualified, explicit intent
    def test_case_a_strong_competitor_dissatisfaction(self):
        post = self._make_post(
            "case_a",
            "CompetitorX pricing doubled — looking for an alternative",
            "I run a B2B SaaS and we are tired of CompetitorX missing relevant Reddit threads while charging $200/mo. Looking for an alternative tool.",
            author="founder_a",
        )
        verdict = {
            "intent": "comparing_tools",
            "buyer_gate": True,
            "problem_gate": True,
            "solution_gate": True,
            "intent_gate": True,
            "sensitive": False,
            "buyer_evidence": "I run a B2B SaaS",
            "problem_evidence": "tired of CompetitorX missing relevant Reddit threads while charging $200/mo",
            "intent_evidence": "Looking for an alternative tool",
            "evidence_establishes": "SaaS founder dissatisfied with CompetitorX and actively seeking an alternative.",
            "evidence_does_not_establish": "Exact budget ceiling.",
            "evidence_strength": "strong",
            "connection_type": "direct",
            "capability_matched": "Multi-strategy Reddit thread discovery",
            "product_connection": "Replaces CompetitorX with multi-strategy Reddit discovery.",
            "problem_experienced": "Dissatisfied with CompetitorX pricing and missed threads",
            "why_qualifies": "Explicitly seeking an alternative to CompetitorX.",
            "intent_classification": "explicit",
            "opportunity_timing": "actionable",
            "outreach_recommendation": "engage",
            "confidence": "high",
            "buyer_fit_score": 9.0,
            "problem_relevance_score": 9.0,
            "buying_intent_score": 9.5,
            "solution_fit_score": 9.0,
        }
        verdict["score"], dims = agent.compute_weighted_prospect_score(verdict, post["created"])
        verdict.update(dims)
        outcome, reason = agent.passes_qualification_gates(verdict, post)
        self.assertEqual(outcome, "qualified", reason)
        self.assertEqual(verdict["intent_classification"], "explicit")

    # Case B: Generic business growth -> Not qualified (or monitor), never high-intent
    def test_case_b_generic_business_growth_rejected_or_monitored(self):
        post = self._make_post(
            "case_b",
            "Struggling to grow my startup",
            "I am a SaaS founder with a few users, just struggling to grow revenue and get more visibility overall.",
            author="founder_b",
        )
        verdict = {
            "intent": "asking_for_help",
            "buyer_gate": True,
            "problem_gate": True,
            "solution_gate": True,
            "intent_gate": True,
            "sensitive": False,
            "buyer_evidence": "I am a SaaS founder with a few users",
            "problem_evidence": "just struggling to grow revenue and get more visibility overall",
            "intent_evidence": "",
            "evidence_establishes": "Founder wants general growth.",
            "evidence_does_not_establish": "Any interest in Reddit discovery software.",
            "evidence_strength": "weak",
            "connection_type": "inferred",
            "capability_matched": "none",
            "product_connection": "Might help with marketing.",
            "problem_experienced": "Generic growth struggle",
            "why_qualifies": "Belongs to target audience.",
            "intent_classification": "weak_inferred",
            "opportunity_timing": "monitor",
            "outreach_recommendation": "engage",
            "confidence": "low",
            "buyer_fit_score": 9.0,
            "problem_relevance_score": 6.5,
            "buying_intent_score": 7.0,
            "solution_fit_score": 6.5,
        }
        verdict["score"], dims = agent.compute_weighted_prospect_score(verdict, post["created"])
        verdict.update(dims)
        outcome, _ = agent.passes_qualification_gates(verdict, post)
        self.assertIn(outcome, ("reject", "monitor"))
        self.assertNotEqual(outcome, "qualified")

    # Case C: Managed service versus software -> Rejected by independent audit
    def test_case_c_managed_service_vs_software_rejected_by_audit(self):
        post = self._make_post(
            "case_c",
            "Hiring someone to run our Reddit outreach",
            "I'm looking for someone to build prospect lists and handle outreach for our B2B SaaS.",
            author="founder_c",
        )
        initial_verdict = {
            "intent": "asking_for_help",
            "buyer_gate": True,
            "problem_gate": True,
            "solution_gate": True,
            "intent_gate": True,
            "sensitive": False,
            "buyer_evidence": "handle outreach for our B2B SaaS",
            "problem_evidence": "looking for someone to build prospect lists and handle outreach",
            "intent_evidence": "looking for someone to build prospect lists and handle outreach",
            "evidence_establishes": "Wants a managed prospecting service.",
            "evidence_does_not_establish": "Wants self-serve prospecting software.",
            "evidence_strength": "strong",
            "connection_type": "inferred",
            "capability_matched": "Multi-strategy Reddit thread discovery",
            "product_connection": "Could automate list building.",
            "problem_experienced": "Needs prospect lists and outreach",
            "why_qualifies": "Looking for prospecting help.",
            "intent_classification": "explicit",
            "opportunity_timing": "actionable",
            "outreach_recommendation": "engage",
            "confidence": "medium",
            "buyer_fit_score": 8.0,
            "problem_relevance_score": 7.0,
            "buying_intent_score": 8.0,
            "solution_fit_score": 7.0,
        }
        initial_verdict["score"], dims = agent.compute_weighted_prospect_score(initial_verdict, post["created"])
        initial_verdict.update(dims)

        audit_mock = {
            "genuine_buyer": True,
            "real_problem": False,
            "direct_connection": False,
            "evidence_supports_intent": False,
            "overstated": True,
            "contradiction_found": True,
            "verified_intent_classification": "weak_inferred",
            "verdict": "reject",
            "audit_reason": "Poster wants a done-for-you outreach service, not self-serve software.",
        }
        with patch("agent.llm_json", side_effect=[initial_verdict, audit_mock]):
            with patch("agent.discover_candidate_pool", return_value=([post], {"intent": 1}, False)):
                with patch("agent.stage1_batch_with_recovery", return_value=({post["id"]: True}, False)):
                    res = agent.screen_candidates(self._make_plan(), "SaaS founders", [post], 10, None)
        self.assertEqual(len(res["prospects"]), 0)
        self.assertEqual(res["n_rejected"], 1)

    # Case D: Strong problem, weak buying intent -> Not explicit or high-intent; strong_inferred only when supported
    def test_case_d_strong_problem_weak_intent_not_explicit(self):
        post = self._make_post(
            "case_d",
            "Spending 3 hours a day scrolling Reddit for leads",
            "I am a SaaS founder and I waste 3 hours every day manually scrolling Reddit threads trying to spot people with this problem.",
            author="founder_d",
        )
        verdict = {
            "intent": "complaining",
            "buyer_gate": True,
            "problem_gate": True,
            "solution_gate": True,
            "intent_gate": True,
            "sensitive": False,
            "buyer_evidence": "I am a SaaS founder and I waste 3 hours",
            "problem_evidence": "waste 3 hours every day manually scrolling Reddit threads trying to spot people",
            "intent_evidence": "",  # No explicit tool-seeking quote!
            "evidence_establishes": "Experiences exact manual Reddit discovery pain.",
            "evidence_does_not_establish": "Explicitly shopping for software today.",
            "evidence_strength": "strong",
            "connection_type": "direct",
            "capability_matched": "Multi-strategy Reddit thread discovery",
            "product_connection": "Automates manual Reddit thread scanning.",
            "problem_experienced": "Manual Reddit lead scanning takes 3 hours daily",
            "why_qualifies": "Exact problem match with clear desire to stop wasting time.",
            "intent_classification": "explicit",  # Optimistic claim by model without intent_evidence
            "opportunity_timing": "actionable",
            "outreach_recommendation": "engage",
            "confidence": "medium",
            "buyer_fit_score": 9.0,
            "problem_relevance_score": 9.0,
            "buying_intent_score": 5.5,
            "solution_fit_score": 8.5,
        }
        verdict["score"], dims = agent.compute_weighted_prospect_score(verdict, post["created"])
        verdict.update(dims)
        outcome, _ = agent.passes_qualification_gates(verdict, post)
        self.assertEqual(outcome, "qualified")
        # Must be downgraded from explicit to strong_inferred because intent_evidence is missing & buying_intent < 6.5
        self.assertEqual(verdict["intent_classification"], "strong_inferred")

    # Case E: Existing solution comparison -> Qualified when product genuinely addresses dissatisfaction
    def test_case_e_existing_solution_comparison(self):
        post = self._make_post(
            "case_e",
            "CompetitorX vs ToolY for Reddit lead gen?",
            "Comparing CompetitorX vs ToolY. ToolY is noisy and CompetitorX misses half the threads. Anything better for SaaS?",
            author="founder_e",
        )
        verdict = {
            "intent": "comparing_tools",
            "buyer_gate": True,
            "problem_gate": True,
            "solution_gate": True,
            "intent_gate": True,
            "sensitive": False,
            "buyer_evidence": "ToolY is noisy and CompetitorX misses half",
            "problem_evidence": "ToolY is noisy and CompetitorX misses half the threads",
            "intent_evidence": "Comparing CompetitorX vs ToolY. ToolY is noisy",
            "evidence_establishes": "Actively comparing tools and dissatisfied with noise/recall.",
            "evidence_does_not_establish": "Team size.",
            "evidence_strength": "strong",
            "connection_type": "direct",
            "capability_matched": "AI buyer-intent qualification",
            "product_connection": "Filters noise with strict qualification gates and multi-strategy recall.",
            "problem_experienced": "Noisy and incomplete Reddit lead tools",
            "why_qualifies": "Active tool comparison with stated dissatisfaction.",
            "intent_classification": "explicit",
            "opportunity_timing": "actionable",
            "outreach_recommendation": "engage",
            "confidence": "high",
            "buyer_fit_score": 8.5,
            "problem_relevance_score": 9.0,
            "buying_intent_score": 9.0,
            "solution_fit_score": 9.0,
        }
        verdict["score"], dims = agent.compute_weighted_prospect_score(verdict, post["created"])
        verdict.update(dims)
        outcome, _ = agent.passes_qualification_gates(verdict, post)
        self.assertEqual(outcome, "qualified")
        self.assertEqual(verdict["intent_classification"], "explicit")

    # Case F: Contradictory evidence -> Rejected or downgraded after independent verification
    def test_case_f_contradictory_evidence_rejected_by_audit(self):
        post = self._make_post(
            "case_f",
            "Thoughts on cold email vs Reddit?",
            "Just curious how other founders think about cold email versus posting on Reddit.",
            author="founder_f",
        )
        initial_verdict = {
            "intent": "asking_for_help",
            "buyer_gate": True,
            "problem_gate": True,
            "solution_gate": True,
            "intent_gate": True,
            "sensitive": False,
            "buyer_evidence": "how other founders think about cold email",
            "problem_evidence": "cold email versus posting on Reddit",
            "intent_evidence": "how other founders think about cold email versus posting on Reddit",
            "evidence_establishes": "General curiosity about marketing channels.",
            "evidence_does_not_establish": "Interest in buying Reddit prospecting software.",
            "evidence_strength": "strong",
            "connection_type": "inferred",
            "capability_matched": "Multi-strategy Reddit thread discovery",
            "product_connection": "Helps with Reddit.",
            "problem_experienced": "Channel comparison",
            "why_qualifies": "Asking about Reddit.",
            "intent_classification": "explicit",
            "opportunity_timing": "actionable",
            "outreach_recommendation": "engage",
            "confidence": "low",
            "buyer_fit_score": 8.0,
            "problem_relevance_score": 6.5,
            "buying_intent_score": 7.0,
            "solution_fit_score": 6.5,
        }
        initial_verdict["score"], dims = agent.compute_weighted_prospect_score(initial_verdict, post["created"])
        initial_verdict.update(dims)

        audit_mock = {
            "genuine_buyer": True,
            "real_problem": False,
            "direct_connection": False,
            "evidence_supports_intent": False,
            "overstated": True,
            "contradiction_found": True,
            "verified_intent_classification": "weak_inferred",
            "verdict": "reject",
            "audit_reason": "Evidence_does_not_establish explicitly states no software interest; channel discussion only.",
        }
        with patch("agent.llm_json", side_effect=[initial_verdict, audit_mock]):
            with patch("agent.discover_candidate_pool", return_value=([post], {"intent": 1}, False)):
                with patch("agent.stage1_batch_with_recovery", return_value=({post["id"]: True}, False)):
                    res = agent.screen_candidates(self._make_plan(), "SaaS founders", [post], 10, None)
        self.assertEqual(len(res["prospects"]), 0)
        self.assertEqual(res["n_rejected"], 1)

    # Case G: Same author, two different problems -> Preserve both, count 1 unique customer
    def test_case_g_same_author_two_different_problems(self):
        p1 = {
            **self._make_post("g1", "CompetitorX pricing doubled", "Need alternative to CompetitorX", author="FounderBob"),
            "problem_experienced": "CompetitorX pricing doubled and need alternative",
            "score": 9.1,
            "intent_classification": "explicit",
        }
        p2 = {
            **self._make_post("g2", "Need cargo box for Polaris", "Rigid rear storage box for Polaris", author="FounderBob"),
            "problem_experienced": "Need rigid rear storage box for Polaris Sportsman 570",
            "score": 8.2,
            "intent_classification": "strong_inferred",
        }
        deduped, unique_cust, unique_exp, unique_si = agent.deduplicate_opportunities([p1, p2])
        self.assertEqual(len(deduped), 2)
        self.assertEqual(unique_cust, 1)
        self.assertEqual(unique_exp, 1)
        self.assertEqual(unique_si, 0)
        self.assertEqual(deduped[0]["duplicate_flag"], "false")
        self.assertEqual(deduped[1]["duplicate_flag"], "false")

    # Case H: Same author, same problem -> Preserve best, flag overlap, count 1 unique customer
    def test_case_h_same_author_same_problem(self):
        p1 = {
            **self._make_post("h1", "CompetitorX is too expensive", "Need alternative to CompetitorX", author="FounderBob"),
            "problem_experienced": "CompetitorX pricing doubled and need alternative",
            "score": 9.1,
            "intent_classification": "explicit",
        }
        p2 = {
            **self._make_post("h2", "Switching away from CompetitorX", "Need alternative to CompetitorX", author="FounderBob"),
            "problem_experienced": "CompetitorX pricing doubled and need alternative tool",
            "score": 8.4,
            "intent_classification": "explicit",
        }
        deduped, unique_cust, unique_exp, unique_si = agent.deduplicate_opportunities([p1, p2])
        by_id = {p["id"]: p for p in deduped}
        self.assertEqual(unique_cust, 1)
        self.assertEqual(unique_exp, 1)
        self.assertEqual(by_id["h1"]["duplicate_flag"], "false")
        self.assertEqual(by_id["h2"]["duplicate_flag"], "true")

    # Additional reliability tests
    def test_high_score_does_not_inflate_explicit_intent_or_overall_tier(self):
        prospects = [
            {
                **self._make_post(f"s{i}", f"Post {i}", "Body text", author=f"author_{i}"),
                "problem_experienced": f"Unique problem {i}",
                "score": 8.8,
                "intent_classification": "strong_inferred",
            }
            for i in range(8)
        ]
        deduped, unique_cust, unique_exp, unique_si = agent.deduplicate_opportunities(prospects)
        self.assertEqual(unique_cust, 8)
        self.assertEqual(unique_exp, 0)
        self.assertEqual(unique_si, 8)
        tier, reason = agent.overall_demand_tier(deduped, 500, unique_cust, unique_exp, unique_si)
        self.assertNotEqual(tier, "high-intent")
        self.assertEqual(tier, "high-volume-inferred")
        self.assertIn("low explicit buying intent", reason)

    def test_empty_authors_never_grouped_under_unknown(self):
        p1 = {**self._make_post("e1", "Post 1", "Body 1", author=""), "problem_experienced": "Problem A", "score": 8.0, "intent_classification": "explicit"}
        p2 = {**self._make_post("e2", "Post 2", "Body 2", author=""), "problem_experienced": "Problem B", "score": 7.5, "intent_classification": "explicit"}
        deduped, unique_cust, unique_exp, _ = agent.deduplicate_opportunities([p1, p2])
        self.assertEqual(len(deduped), 2)
        self.assertEqual(unique_cust, 0)
        self.assertEqual(unique_exp, 0)
        self.assertNotEqual(deduped[0]["author_group_id"], deduped[1]["author_group_id"])

    def test_multi_strategy_70_30_allocation_and_redistribution(self):
        sem_posts = [self._make_post(f"sem_{i}", f"Semantic {i}", "General discussion") for i in range(8)]
        comp_posts = [
            self._make_post(f"comp_{i}", f"CompetitorX issue {i}", "Looking for an alternative to CompetitorX")
            for i in range(4)
        ]
        all_posts = sem_posts + comp_posts
        with patch("agent.rank_semantic", return_value=sem_posts):
            pool, counts, failed = agent.discover_candidate_pool(self._make_plan(), all_posts, None, max_pool=10)
            self.assertFalse(failed)
            self.assertEqual(len(pool), 10)
            pool_ids = {p["id"] for p in pool}
            # All 3 reserved non-semantic slots must contain competitor/intent hits
            self.assertGreaterEqual(sum(1 for cid in ("comp_0", "comp_1", "comp_2", "comp_3") if cid in pool_ids), 3)

    def test_audit_unavailable_recorded_honestly(self):
        post = self._make_post(
            "aud_unavail",
            "CompetitorX pricing doubled",
            "Looking for an alternative tool to CompetitorX because pricing doubled.",
            author="founder_u",
        )
        initial_verdict = {
            "intent": "comparing_tools",
            "buyer_gate": True,
            "problem_gate": True,
            "solution_gate": True,
            "intent_gate": True,
            "sensitive": False,
            "buyer_evidence": "Looking for an alternative tool to CompetitorX",
            "problem_evidence": "alternative tool to CompetitorX because pricing doubled",
            "intent_evidence": "Looking for an alternative tool to CompetitorX",
            "evidence_establishes": "Seeking CompetitorX alternative.",
            "evidence_does_not_establish": "Team size.",
            "evidence_strength": "strong",
            "connection_type": "direct",
            "capability_matched": "Multi-strategy Reddit thread discovery",
            "product_connection": "Replaces CompetitorX.",
            "problem_experienced": "CompetitorX too expensive",
            "why_qualifies": "Explicit alternative search.",
            "intent_classification": "explicit",
            "opportunity_timing": "actionable",
            "outreach_recommendation": "engage",
            "confidence": "high",
            "buyer_fit_score": 8.5,
            "problem_relevance_score": 9.0,
            "buying_intent_score": 9.0,
            "solution_fit_score": 8.5,
        }
        initial_verdict["score"], dims = agent.compute_weighted_prospect_score(initial_verdict, post["created"])
        initial_verdict.update(dims)

        with patch("agent.llm_json", side_effect=[initial_verdict, None]):
            with patch("agent.discover_candidate_pool", return_value=([post], {"competitor": 1}, False)):
                with patch("agent.stage1_batch_with_recovery", return_value=({post["id"]: True}, False)):
                    res = agent.screen_candidates(self._make_plan(), "SaaS founders", [post], 10, None)
        self.assertEqual(res["n_audit_unavailable"], 1)
        self.assertEqual(res["prospects"][0]["qualification_verification_status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
