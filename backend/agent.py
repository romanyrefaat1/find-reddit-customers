#!/usr/bin/env python3
"""
lead_finder.py  (v8.1 - Qualification Accuracy, Independent Audit & Discovery Reliability)
Paste a product link + who it's for. The agent:
1. loads GEMINI_API_KEY and CLOUDFLARE_* credentials from .env (if present) and reads the product site,
2. builds Product Intelligence & Search Strategy (keywords, competitors, intent phrases, subreddits),
3. validates LLM-suggested subreddits AND discovers real, high-member subreddits via Arctic Shift,
4. pulls recent posts from the last 30 days (paginated without brittle keyword filters),
5. runs Level A Multi-Strategy Candidate Discovery (semantic + keyword + intent + competitor),
   preserving partial Gemini embeddings on fallback without mixing vector spaces,
6. runs Pass 1 inclusive batch screening (10 posts/request, 2 concurrent batches),
7. runs Level B Strict Qualification Gates (buyer, problem, solution, evidence, intent) +
   independent 5-dimension weighted scoring (25/30/25/15/5) + evidence consistency checks,
8. deduplicates posts and groups opportunities by Reddit author to distinguish qualified discussions
   from unique potential customers,
9. runs an adaptive discovery loop when coverage gaps exist and stops when new rounds stop yielding,
10. saves log.md, results.md, and results.csv with full qualification reasoning and telemetry.
"""
import argparse
import csv
import json
import math
import os
import re
import sys
import threading
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urlparse

import requests


def load_dotenv():
    """Load KEY=VALUE pairs from .env in cwd or script dir without external dependencies."""
    candidates = [Path.cwd() / ".env", Path(__file__).resolve().parent / ".env"]
    seen = set()
    for p in candidates:
        rp = p.resolve()
        if rp in seen or not rp.is_file():
            continue
        seen.add(rp)
        for raw in rp.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
                v = v[1:-1]
            if k:
                os.environ.setdefault(k, v)


load_dotenv()

# ---------------------------------------------------------------- Models ---
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_BRAIN_MODELS = [
    GEMINI_MODEL,
    "gemini-4-hydrogen",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
]
GEMINI_PASS1_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    GEMINI_MODEL,
    "gemini-4-hydrogen",
    "gemini-3.6-flash",
]
GEMINI_EMBED_MODELS = [
    os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001"),
    "gemini-embedding-2",
]
GEMINI_EMBED_MODEL = GEMINI_EMBED_MODELS[0]
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

# Cloudflare Workers AI models & centralized neuron rates (per 1M tokens)
CF_MODEL_EMBED = "@cf/qwen/qwen3-embedding-0.6b"
CF_MODEL_PASS1 = "@cf/zai-org/glm-4.7-flash"
CF_MODEL_PASS2 = "@cf/google/gemma-4-26b-a4b-it"

CLOUDFLARE_NEURON_RATES = {
    CF_MODEL_EMBED: {
        "input_per_1m": 1075,
        "output_per_1m": 0,
    },
    CF_MODEL_PASS1: {
        "input_per_1m": 5500,
        "output_per_1m": 36400,
    },
    CF_MODEL_PASS2: {
        "input_per_1m": 9091,
        "output_per_1m": 27273,
    },
}

DEFAULT_CF_DAILY_NEURON_BUDGET = 4000
CF_USAGE_FILE = Path(__file__).resolve().parent / ".cloudflare_usage.json"

# Retrieval, batching, and adaptive search configuration
DEFAULT_CANDIDATE_POOL = 250
SEMANTIC_POOL_RATIO = 0.70
PASS1_BATCH_SIZE = 10
PASS1_CONCURRENCY = 2
MAX_ADAPTIVE_ROUNDS = 2
VALID_INTENT_CLASSIFICATIONS = {"explicit", "strong_inferred", "weak_inferred"}

# Scoring weights (must sum to 1.00)
SCORING_WEIGHTS = {
    "buyer_fit": 0.25,
    "problem_relevance": 0.30,
    "buying_intent": 0.25,
    "solution_fit": 0.15,
    "recency": 0.05,
}

ARCTIC = "https://arctic-shift.photon-reddit.com/api"
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
DAYS = 30
MIN_SCORE = 6.0
MIN_MEMBERS = 3000
MAX_SUBS = 8
THIN_PAGE = 400
GOOD_INTENTS = {"asking_for_help", "complaining", "comparing_tools"}
FIELDS = "id,title,selftext,subreddit,author,created_utc,score,num_comments,url"
SENSITIVE = re.compile(
    r"\b(cancer|chemo\w*|heart failure|diagnos\w+|terminal(ly)?|hospice|suicid\w+|self[- ]harm|"
    r"depress(ed|ion)|funeral|passed away|died|bereave\w*|grie(f|ving)|divorc\w+|bankrupt\w*|"
    r"evict\w+|homeless|abus(e|ed|ive)|assault\w*|rehab|addict\w*|overdose|miscarriage)\b", re.I)

INTENT_SIGNAL_RE = re.compile(
    r"\b(looking for|alternative to|alternatives to|recommend|recommendation|anyone use|"
    r"what do you use|what fits|which tool|switched from|frustrated with|tired of|"
    r"hate using|struggling with|help me find|suggestions for)\b", re.I)

ACTIVE_BRAIN = "gemini"
ACTIVE_GEMINI_MODEL = GEMINI_MODEL
_LLM_STATE_LOCK = threading.Lock()


# -------------------------------------------------------- Telemetry & CF ---
class RunTelemetry:
    """Thread-safe tracker for individual HTTP AI requests without storing credentials or headers."""

    def __init__(self, run_id=None):
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.events = []
        self.cf_quota_interrupted = False
        self._lock = threading.Lock()

    def record(
        self,
        stage,
        provider,
        model,
        input_tokens=None,
        output_tokens=None,
        estimated_neurons=0.0,
        success=False,
        fallback_reason=None,
        tokens_estimated=False,
    ):
        with self._lock:
            self.events.append({
                "run_id": self.run_id,
                "stage": stage,
                "provider": provider,
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "tokens_estimated": tokens_estimated,
                "estimated_neurons": round(float(estimated_neurons or 0.0), 3),
                "success": bool(success),
                "fallback_reason": fallback_reason,
            })

    def mark_quota_interrupted(self):
        with self._lock:
            self.cf_quota_interrupted = True

    def summary(self, budget_tracker=None):
        with self._lock:
            events_copy = list(self.events)
            interrupted = self.cf_quota_interrupted
        gemini_reqs = [e for e in events_copy if e["provider"] == "gemini"]
        cf_reqs = [e for e in events_copy if e["provider"] == "cloudflare"]
        by_stage = Counter(e["stage"] for e in events_copy)
        actual_models = sorted({
            f"{e['provider']}:{e['model']}"
            for e in events_copy
            if e["success"] and e["model"]
        })
        in_tok = sum(e["input_tokens"] or 0 for e in events_copy)
        out_tok = sum(e["output_tokens"] or 0 for e in events_copy)
        cf_neurons = round(sum(e["estimated_neurons"] for e in cf_reqs), 2)
        remaining = budget_tracker.remaining() if budget_tracker else None
        return {
            "run_id": self.run_id,
            "gemini_requests": len(gemini_reqs),
            "cloudflare_requests": len(cf_reqs),
            "requests_per_stage": dict(by_stage),
            "actual_models_used": actual_models,
            "total_input_tokens": in_tok,
            "total_output_tokens": out_tok,
            "estimated_cloudflare_neurons": cf_neurons,
            "remaining_local_cf_budget": round(remaining, 2) if remaining is not None else None,
            "fell_back_to_cloudflare": any(e["success"] for e in cf_reqs),
            "interrupted_by_quota": interrupted,
        }


_TELEMETRY = RunTelemetry()


def reset_telemetry(run_id=None):
    global _TELEMETRY
    _TELEMETRY = RunTelemetry(run_id=run_id)
    return _TELEMETRY


def get_cf_daily_budget():
    raw = os.getenv("CLOUDFLARE_DAILY_NEURON_BUDGET", str(DEFAULT_CF_DAILY_NEURON_BUDGET)).strip()
    try:
        val = int(raw)
        return max(0, val)
    except ValueError:
        return DEFAULT_CF_DAILY_NEURON_BUDGET


def _cf_credentials():
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    return token, account_id


def _estimate_tokens_from_texts(texts):
    total_chars = sum(len(t or "") for t in texts)
    return max(1, math.ceil(total_chars / 4))


def estimate_cf_neurons(model_name, input_tokens, output_tokens=0):
    rates = CLOUDFLARE_NEURON_RATES.get(model_name)
    if not rates:
        return 0.0
    in_cost = (max(0, input_tokens) / 1_000_000.0) * rates["input_per_1m"]
    out_cost = (max(0, output_tokens) / 1_000_000.0) * rates["output_per_1m"]
    return in_cost + out_cost


class CloudflareBudgetTracker:
    """Thread-safe, fail-closed daily UTC neuron budget tracker with persistent pre-request reservations."""

    def __init__(self, path=CF_USAGE_FILE, budget=None):
        self.path = Path(path)
        self.budget = get_cf_daily_budget() if budget is None else max(0, int(budget))
        self.circuit_open = False
        self.corrupted = False
        self._lock = threading.Lock()
        self._state = self._load()

    @staticmethod
    def _utc_today():
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _load(self):
        today = self._utc_today()
        if not self.path.exists():
            return {"utc_date": today, "estimated_neurons": 0.0, "requests": 0}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "utc_date" not in data or "estimated_neurons" not in data:
                raise ValueError("Invalid usage file structure")
            float(data["estimated_neurons"])
            int(data.get("requests", 0))
            if data.get("utc_date") == today:
                return {
                    "utc_date": today,
                    "estimated_neurons": float(data["estimated_neurons"]),
                    "requests": int(data.get("requests", 0)),
                }
            return {"utc_date": today, "estimated_neurons": 0.0, "requests": 0}
        except (ValueError, TypeError, OSError):
            self.circuit_open = True
            self.corrupted = True
            print(
                f"\n  [cloudflare-budget] WARNING: {self.path.name} is corrupted or unreadable. "
                "Failing closed and blocking Cloudflare requests to protect your free quota."
            )
            return {"utc_date": today, "estimated_neurons": float(self.budget), "requests": 0}

    def _save_locked(self):
        if self.corrupted:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"{self.path.name}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(self._state, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def _ensure_today_locked(self):
        if self.corrupted:
            return
        today = self._utc_today()
        if self._state.get("utc_date") != today:
            self._state = {"utc_date": today, "estimated_neurons": 0.0, "requests": 0}
            self.circuit_open = False

    def used_today(self):
        with self._lock:
            self._ensure_today_locked()
            return float(self._state.get("estimated_neurons", 0.0))

    def remaining(self):
        with self._lock:
            if self.corrupted:
                return 0.0
            self._ensure_today_locked()
            return max(0.0, self.budget - float(self._state.get("estimated_neurons", 0.0)))

    def reserve(self, estimated_neurons):
        """Persistently reserve estimated neurons before an HTTP attempt. Returns True if allowed."""
        with self._lock:
            self._ensure_today_locked()
            if self.circuit_open or self.corrupted:
                return False
            used = float(self._state.get("estimated_neurons", 0.0))
            if used + float(estimated_neurons) > self.budget:
                self.circuit_open = True
                return False
            self._state["estimated_neurons"] = round(used + float(estimated_neurons), 4)
            self._state["requests"] = int(self._state.get("requests", 0)) + 1
            self._save_locked()
            return True

    def reconcile(self, reserved_neurons, actual_neurons):
        """Adjust a prior reservation once actual provider usage is known."""
        with self._lock:
            if self.corrupted:
                return
            self._ensure_today_locked()
            delta = float(actual_neurons) - float(reserved_neurons)
            updated = max(0.0, float(self._state.get("estimated_neurons", 0.0)) + delta)
            self._state["estimated_neurons"] = round(updated, 4)
            self._save_locked()

    def trip_circuit_breaker(self):
        with self._lock:
            self.circuit_open = True


_CF_BUDGET = CloudflareBudgetTracker()


def reset_cf_budget_tracker(path=CF_USAGE_FILE, budget=None):
    global _CF_BUDGET
    _CF_BUDGET = CloudflareBudgetTracker(path=path, budget=budget)
    return _CF_BUDGET


# ---------------------------------------------------------------- LLM ------
def check_backends(brain_pref="auto", gemini_model=GEMINI_MODEL):
    global ACTIVE_BRAIN, ACTIVE_GEMINI_MODEL
    ACTIVE_GEMINI_MODEL = gemini_model
    has_gemini = bool(_gemini_keys())
    cf_token, cf_account = _cf_credentials()
    has_cf = bool(cf_token and cf_account)

    if brain_pref == "gemini" and not has_gemini:
        sys.exit("GEMINI_API_KEY not found. Add GEMINI_API_KEY=... to your .env file or use --brain cloudflare.")
    if brain_pref == "cloudflare" and not has_cf:
        sys.exit("Cloudflare credentials missing. Add CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID to your .env file.")
    if not has_gemini and not has_cf:
        sys.exit("Neither GEMINI_API_KEY nor Cloudflare credentials (CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID) are configured.")

    use_gemini = (brain_pref == "gemini") or (brain_pref == "auto" and has_gemini)
    ACTIVE_BRAIN = "gemini" if use_gemini else "cloudflare"

    if ACTIVE_BRAIN == "gemini":
        brain_label = f"Gemini ({ACTIVE_GEMINI_MODEL}, fallback: Cloudflare Workers AI)"
        emb_label = f"Gemini ({GEMINI_EMBED_MODEL}, fallback: {CF_MODEL_EMBED})"
    else:
        brain_label = f"Cloudflare Workers AI ({CF_MODEL_PASS2})"
        emb_label = f"Cloudflare ({CF_MODEL_EMBED})"
    print(f"Brain: {brain_label} | Retrieval: {emb_label}")
    return CF_MODEL_EMBED if has_cf else None


def _gemini_keys():
    keys = []
    seen = set()
    for var in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        val = os.getenv(var, "").strip()
        if val and val not in seen:
            seen.add(val)
            keys.append((var, val))
    return keys


_PAIR_COOLDOWN = {}
_DEAD_MODELS = set()


def _parse_retry_after(resp):
    ra = resp.headers.get("Retry-After")
    if ra:
        try:
            return float(ra)
        except ValueError:
            pass
    text = ""
    try:
        body = resp.json()
        err = body.get("error", {}) if isinstance(body, dict) else {}
        text = err.get("message", "") or resp.text
        for d in err.get("details", []):
            if isinstance(d, dict) and d.get("retryDelay"):
                m = re.search(r"([\d.]+)s", str(d["retryDelay"]))
                if m:
                    return float(m.group(1))
    except ValueError:
        text = resp.text or ""
    m = re.search(r"retry\s+in\s+([\d.]+)\s*s", text, re.I)
    if m:
        return float(m.group(1))
    if re.search(r"(per[- ]day|daily|rpd|tpd)", text, re.I):
        return 3600.0
    if re.search(r"(per[- ]minute|minute|rpm|tpm|rate)", text, re.I):
        return 60.0
    return 60.0


def _gemini_json(system, user, model_name, api_key, max_tokens=None):
    if not api_key:
        return None, "missing_key", 0.0, None, None
    gen_cfg = {"temperature": 0.2, "responseMimeType": "application/json"}
    if max_tokens:
        gen_cfg["maxOutputTokens"] = max_tokens
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": gen_cfg,
    }
    url = f"{GEMINI_API_BASE}/{model_name}:generateContent?key={api_key}"
    try:
        r = requests.post(url, json=payload, timeout=120)
        if r.status_code == 429:
            return None, "rate_limit", _parse_retry_after(r), None, None
        if r.status_code in (400, 404):
            return None, f"bad_model_{r.status_code}", 0.0, None, None
        if r.status_code >= 400:
            return None, f"http_{r.status_code}", 0.0, None, None
        data = r.json()
        usage = data.get("usageMetadata") or {}
        in_tok = usage.get("promptTokenCount")
        out_tok = usage.get("candidatesTokenCount")
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0) if m else text), None, 0.0, in_tok, out_tok
    except (requests.RequestException, json.JSONDecodeError, KeyError, IndexError):
        return None, "error", 0.0, None, None


def _cf_model_for_task(task):
    if task == "pass1":
        return CF_MODEL_PASS1
    return CF_MODEL_PASS2


def _extract_json_object(text):
    cleaned = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    m = re.search(r"\{.*\}", cleaned, re.S)
    candidate = m.group(0) if m else cleaned
    return json.loads(candidate)


def _cloudflare_json(system, user, task="pass2", max_tokens=None, fallback_reason=None):
    token, account_id = _cf_credentials()
    model_name = _cf_model_for_task(task)
    if not token or not account_id:
        print("\n  [cloudflare] Missing CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID; cannot run Cloudflare fallback.")
        _TELEMETRY.record(
            stage=task, provider="cloudflare", model=model_name,
            success=False, fallback_reason="missing_cloudflare_credentials",
        )
        return None

    est_in = _estimate_tokens_from_texts([system, user])
    est_out = max_tokens or (450 if task == "pass1" else 550)
    reserved_neurons = estimate_cf_neurons(model_name, est_in, est_out)

    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "max_tokens": est_out,
    }

    for attempt in range(2):
        if not _CF_BUDGET.reserve(reserved_neurons):
            _TELEMETRY.mark_quota_interrupted()
            print(
                f"\n  [cloudflare-budget] Daily local neuron budget reached "
                f"({_CF_BUDGET.used_today():.1f}/{_CF_BUDGET.budget} neurons). Refusing further Cloudflare requests."
            )
            _TELEMETRY.record(
                stage=task, provider="cloudflare", model=model_name,
                input_tokens=est_in, output_tokens=0, estimated_neurons=0.0,
                success=False, fallback_reason="local_daily_budget_exhausted", tokens_estimated=True,
            )
            return None

        try:
            r = requests.post(url, headers=headers, json=payload, timeout=120)
            if r.status_code in (401, 403):
                print(f"\n  [cloudflare] Authentication failed (HTTP {r.status_code}). Check Cloudflare credentials.")
                _CF_BUDGET.trip_circuit_breaker()
                _TELEMETRY.record(
                    stage=task, provider="cloudflare", model=model_name,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                    success=False, fallback_reason=f"auth_http_{r.status_code}", tokens_estimated=True,
                )
                return None
            if r.status_code == 410:
                print(f"\n  [cloudflare] Model {model_name} returned HTTP 410 (deprecated/unavailable).")
                _TELEMETRY.record(
                    stage=task, provider="cloudflare", model=model_name,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                    success=False, fallback_reason="model_deprecated_410", tokens_estimated=True,
                )
                return None
            if r.status_code == 429:
                print("\n  [cloudflare] Quota/rate limit returned by Cloudflare (HTTP 429). Tripping circuit breaker.")
                _CF_BUDGET.trip_circuit_breaker()
                _TELEMETRY.mark_quota_interrupted()
                _TELEMETRY.record(
                    stage=task, provider="cloudflare", model=model_name,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                    success=False, fallback_reason="cloudflare_http_429", tokens_estimated=True,
                )
                return None
            if r.status_code >= 500:
                _TELEMETRY.record(
                    stage=task, provider="cloudflare", model=model_name,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                    success=False, fallback_reason=f"http_{r.status_code}", tokens_estimated=True,
                )
                if attempt == 0:
                    time.sleep(1.5)
                    continue
                return None
            if r.status_code >= 400:
                _TELEMETRY.record(
                    stage=task, provider="cloudflare", model=model_name,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                    success=False, fallback_reason=f"http_{r.status_code}", tokens_estimated=True,
                )
                return None

            data = r.json()
            usage = data.get("usage") or {}
            has_usage = "prompt_tokens" in usage or "completion_tokens" in usage
            in_tok = usage.get("prompt_tokens") if usage.get("prompt_tokens") is not None else est_in
            out_tok = usage.get("completion_tokens") if usage.get("completion_tokens") is not None else est_out
            actual_model = data.get("model") or model_name
            actual_neurons = estimate_cf_neurons(model_name, in_tok, out_tok)
            _CF_BUDGET.reconcile(reserved_neurons, actual_neurons)

            choices = data.get("choices") or []
            content = choices[0].get("message", {}).get("content", "") if choices else ""
            parsed = _extract_json_object(content)
            _TELEMETRY.record(
                stage=task, provider="cloudflare", model=actual_model,
                input_tokens=in_tok, output_tokens=out_tok,
                estimated_neurons=actual_neurons, success=True,
                fallback_reason=fallback_reason, tokens_estimated=not has_usage,
            )
            return parsed
        except (requests.RequestException, json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            _TELEMETRY.record(
                stage=task, provider="cloudflare", model=model_name,
                input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                success=False, fallback_reason=f"request_or_parse_error:{exc.__class__.__name__}",
                tokens_estimated=True,
            )
            if attempt == 0 and isinstance(exc, requests.RequestException):
                time.sleep(1.0)
                continue
            return None
    return None


def _pick_gemini_models(task="plan"):
    with _LLM_STATE_LOCK:
        dead = set(_DEAD_MODELS)
    if task == "pass1":
        ordered = list(GEMINI_PASS1_MODELS)
    else:
        ordered = [ACTIVE_GEMINI_MODEL] + [m for m in GEMINI_BRAIN_MODELS if m != ACTIVE_GEMINI_MODEL]
    return [m for m in dict.fromkeys(ordered) if m not in dead]


def llm_json(system, user, retries=2, num_predict=None, task="plan"):
    keys = _gemini_keys()
    fallback_reason = None
    if ACTIVE_BRAIN == "gemini" and keys:
        models = _pick_gemini_models(task)
        short_waits = []
        now = time.time()
        for key_name, api_key in keys:
            for mname in models:
                with _LLM_STATE_LOCK:
                    cooldown_until = _PAIR_COOLDOWN.get((key_name, mname), 0.0)
                if cooldown_until > now:
                    continue
                out, err, wait_s, in_tok, out_tok = _gemini_json(
                    system, user, mname, api_key, max_tokens=num_predict
                )
                if out is not None:
                    _TELEMETRY.record(
                        stage=task, provider="gemini", model=mname,
                        input_tokens=in_tok, output_tokens=out_tok,
                        estimated_neurons=0.0, success=True,
                    )
                    return out

                _TELEMETRY.record(
                    stage=task, provider="gemini", model=mname,
                    input_tokens=in_tok, output_tokens=out_tok,
                    estimated_neurons=0.0, success=False, fallback_reason=err,
                )
                if err in ("bad_model_400", "bad_model_404"):
                    with _LLM_STATE_LOCK:
                        _DEAD_MODELS.add(mname)
                    fallback_reason = err
                    continue
                if err == "rate_limit":
                    with _LLM_STATE_LOCK:
                        _PAIR_COOLDOWN[(key_name, mname)] = time.time() + max(wait_s, 15.0)
                    short_waits.append((wait_s, key_name, api_key, mname))
                    fallback_reason = "gemini_rate_limit"
                    continue
                fallback_reason = err or "gemini_error"

        if short_waits:
            wait_s, key_name, api_key, mname = min(short_waits, key=lambda x: x[0])
            if wait_s <= 60:
                sleep_s = min(max(wait_s, 1.0) + 1.0, 61.0)
                print(f"\n  [rate-limit] All Gemini models/keys busy (~{wait_s:.0f}s <= 60s); waiting {sleep_s:.0f}s for {mname}...")
                time.sleep(sleep_s)
                with _LLM_STATE_LOCK:
                    _PAIR_COOLDOWN.pop((key_name, mname), None)
                out2, err2, _, in_tok2, out_tok2 = _gemini_json(
                    system, user, mname, api_key, max_tokens=num_predict
                )
                _TELEMETRY.record(
                    stage=task, provider="gemini", model=mname,
                    input_tokens=in_tok2, output_tokens=out_tok2,
                    estimated_neurons=0.0, success=(out2 is not None), fallback_reason=err2,
                )
                if out2 is not None:
                    return out2

        print(f"\n  [fallback] Gemini exhausted for {task} -> switching to Cloudflare Workers AI...")
        return _cloudflare_json(
            system, user, task=task, max_tokens=num_predict,
            fallback_reason=fallback_reason or "gemini_exhausted",
        )

    return _cloudflare_json(system, user, task=task, max_tokens=num_predict, fallback_reason="cloudflare_primary")


# ----------------------------------------------------------- Embeddings ----
def _gemini_embed_partial(texts, model_name, api_key, batch_size=50):
    if not api_key or not texts:
        return [], "missing_key", 0.0
    url = f"{GEMINI_API_BASE}/{model_name}:batchEmbedContents?key={api_key}"
    vecs = []
    for i in range(0, len(texts), batch_size):
        chunk = texts[i:i + batch_size]
        est_in = _estimate_tokens_from_texts(chunk)
        reqs = [
            {
                "model": f"models/{model_name}",
                "content": {"parts": [{"text": t[:4000]}]},
                "taskType": "SEMANTIC_SIMILARITY",
            }
            for t in chunk
        ]
        try:
            r = requests.post(url, json={"requests": reqs}, timeout=60)
            if r.status_code == 429:
                _TELEMETRY.record(
                    stage="embeddings", provider="gemini", model=model_name,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=0.0,
                    success=False, fallback_reason="rate_limit", tokens_estimated=True,
                )
                return vecs, "rate_limit", _parse_retry_after(r)
            if r.status_code in (400, 404):
                _TELEMETRY.record(
                    stage="embeddings", provider="gemini", model=model_name,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=0.0,
                    success=False, fallback_reason=f"bad_model_{r.status_code}", tokens_estimated=True,
                )
                return vecs, f"bad_model_{r.status_code}", 0.0
            if r.status_code >= 400:
                _TELEMETRY.record(
                    stage="embeddings", provider="gemini", model=model_name,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=0.0,
                    success=False, fallback_reason=f"http_{r.status_code}", tokens_estimated=True,
                )
                return vecs, f"http_{r.status_code}", 0.0
            embs = [e.get("values") for e in r.json().get("embeddings", [])]
            if not embs or len(embs) != len(chunk) or any(not v for v in embs):
                _TELEMETRY.record(
                    stage="embeddings", provider="gemini", model=model_name,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=0.0,
                    success=False, fallback_reason="bad_response", tokens_estimated=True,
                )
                return vecs, "bad_response", 0.0
            _TELEMETRY.record(
                stage="embeddings", provider="gemini", model=model_name,
                input_tokens=est_in, output_tokens=0, estimated_neurons=0.0,
                success=True, tokens_estimated=True,
            )
            vecs.extend(embs)
        except (requests.RequestException, ValueError, KeyError):
            _TELEMETRY.record(
                stage="embeddings", provider="gemini", model=model_name,
                input_tokens=est_in, output_tokens=0, estimated_neurons=0.0,
                success=False, fallback_reason="error", tokens_estimated=True,
            )
            return vecs, "error", 0.0
    return vecs, None, 0.0


def _cloudflare_embed_texts(texts, batch_size=32, fallback_reason=None):
    token, account_id = _cf_credentials()
    if not token or not account_id:
        print("\n  [cloudflare] Missing CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID; cannot run embeddings.")
        _TELEMETRY.record(
            stage="embeddings", provider="cloudflare", model=CF_MODEL_EMBED,
            success=False, fallback_reason="missing_cloudflare_credentials",
        )
        return None
    if not texts:
        return []

    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/embeddings"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    vecs = []
    for i in range(0, len(texts), batch_size):
        chunk = [t[:4000] for t in texts[i:i + batch_size]]
        est_in = _estimate_tokens_from_texts(chunk)
        reserved_neurons = estimate_cf_neurons(CF_MODEL_EMBED, est_in, 0)
        if not _CF_BUDGET.reserve(reserved_neurons):
            _TELEMETRY.mark_quota_interrupted()
            print(
                f"\n  [cloudflare-budget] Daily local neuron budget reached "
                f"({_CF_BUDGET.used_today():.1f}/{_CF_BUDGET.budget} neurons). Stopping Cloudflare embeddings."
            )
            _TELEMETRY.record(
                stage="embeddings", provider="cloudflare", model=CF_MODEL_EMBED,
                input_tokens=est_in, output_tokens=0, estimated_neurons=0.0,
                success=False, fallback_reason="local_daily_budget_exhausted", tokens_estimated=True,
            )
            return vecs if vecs else None

        try:
            r = requests.post(
                url,
                headers=headers,
                json={"model": CF_MODEL_EMBED, "input": chunk},
                timeout=120,
            )
            if r.status_code in (401, 403):
                print(f"\n  [cloudflare] Embedding auth failed (HTTP {r.status_code}). Check Cloudflare credentials.")
                _CF_BUDGET.trip_circuit_breaker()
                _TELEMETRY.record(
                    stage="embeddings", provider="cloudflare", model=CF_MODEL_EMBED,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                    success=False, fallback_reason=f"auth_http_{r.status_code}", tokens_estimated=True,
                )
                return vecs if vecs else None
            if r.status_code == 410:
                print(f"\n  [cloudflare] Embedding model {CF_MODEL_EMBED} returned HTTP 410 (deprecated).")
                _TELEMETRY.record(
                    stage="embeddings", provider="cloudflare", model=CF_MODEL_EMBED,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                    success=False, fallback_reason="model_deprecated_410", tokens_estimated=True,
                )
                return vecs if vecs else None
            if r.status_code == 429:
                print("\n  [cloudflare] Embedding quota/rate limit (HTTP 429). Tripping circuit breaker.")
                _CF_BUDGET.trip_circuit_breaker()
                _TELEMETRY.mark_quota_interrupted()
                _TELEMETRY.record(
                    stage="embeddings", provider="cloudflare", model=CF_MODEL_EMBED,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                    success=False, fallback_reason="cloudflare_http_429", tokens_estimated=True,
                )
                return vecs if vecs else None
            if r.status_code >= 400:
                _TELEMETRY.record(
                    stage="embeddings", provider="cloudflare", model=CF_MODEL_EMBED,
                    input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                    success=False, fallback_reason=f"http_{r.status_code}", tokens_estimated=True,
                )
                return vecs if vecs else None

            data = r.json()
            usage = data.get("usage") or {}
            has_usage = "prompt_tokens" in usage or "total_tokens" in usage
            in_tok = usage.get("prompt_tokens") or usage.get("total_tokens") or est_in
            actual_model = data.get("model") or CF_MODEL_EMBED
            actual_neurons = estimate_cf_neurons(CF_MODEL_EMBED, in_tok, 0)
            _CF_BUDGET.reconcile(reserved_neurons, actual_neurons)

            items = sorted(data.get("data") or [], key=lambda d: d.get("index", 0))
            embs = [item.get("embedding") for item in items]
            if not embs or len(embs) != len(chunk) or any(not v for v in embs):
                _TELEMETRY.record(
                    stage="embeddings", provider="cloudflare", model=actual_model,
                    input_tokens=in_tok, output_tokens=0, estimated_neurons=actual_neurons,
                    success=False, fallback_reason="bad_embedding_response", tokens_estimated=not has_usage,
                )
                return vecs if vecs else None
            vecs.extend(embs)
            _TELEMETRY.record(
                stage="embeddings", provider="cloudflare", model=actual_model,
                input_tokens=in_tok, output_tokens=0, estimated_neurons=actual_neurons,
                success=True, fallback_reason=fallback_reason, tokens_estimated=not has_usage,
            )
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            _TELEMETRY.record(
                stage="embeddings", provider="cloudflare", model=CF_MODEL_EMBED,
                input_tokens=est_in, output_tokens=0, estimated_neurons=reserved_neurons,
                success=False, fallback_reason=f"embedding_request_error:{exc.__class__.__name__}",
                tokens_estimated=True,
            )
            return vecs if vecs else None
    return vecs


def _gemini_embed_partition(anchors, posts, batch_size=50):
    keys = _gemini_keys()
    if ACTIVE_BRAIN != "gemini" or not keys:
        return None, None, [], list(posts), "gemini_disabled"

    with _LLM_STATE_LOCK:
        dead = set(_DEAD_MODELS)
    models = [m for m in GEMINI_EMBED_MODELS if m not in dead]
    last_err = None

    for mname in models:
        anchor_vecs = None
        embedded_post_vecs = []
        cursor = 0
        short_waits = []
        now = time.time()

        for key_name, api_key in keys:
            with _LLM_STATE_LOCK:
                cooldown_until = _PAIR_COOLDOWN.get((key_name, mname), 0.0)
            if cooldown_until > now:
                continue

            if anchor_vecs is None:
                batch_inputs = list(anchors) + [f"{p['title']}\n{p['body'][:800]}" for p in posts[cursor:]]
                partial, err, wait_s = _gemini_embed_partial(batch_inputs, mname, api_key, batch_size=batch_size)
                if len(partial) >= len(anchors):
                    anchor_vecs = partial[:len(anchors)]
                    new_post_vecs = partial[len(anchors):]
                    embedded_post_vecs.extend(new_post_vecs)
                    cursor += len(new_post_vecs)
            else:
                batch_inputs = [f"{p['title']}\n{p['body'][:800]}" for p in posts[cursor:]]
                partial, err, wait_s = _gemini_embed_partial(batch_inputs, mname, api_key, batch_size=batch_size)
                embedded_post_vecs.extend(partial)
                cursor += len(partial)

            if cursor >= len(posts) and anchor_vecs is not None:
                return mname, anchor_vecs, list(zip(posts, embedded_post_vecs)), [], None

            last_err = err
            if err in ("bad_model_400", "bad_model_404"):
                with _LLM_STATE_LOCK:
                    _DEAD_MODELS.add(mname)
                break
            if err == "rate_limit":
                with _LLM_STATE_LOCK:
                    _PAIR_COOLDOWN[(key_name, mname)] = time.time() + max(wait_s, 15.0)
                short_waits.append((wait_s, key_name, api_key))

        if short_waits and cursor < len(posts):
            wait_s, key_name, api_key = min(short_waits, key=lambda x: x[0])
            if wait_s <= 60:
                sleep_s = min(max(wait_s, 1.0) + 1.0, 61.0)
                print(
                    f"  [rate-limit] Gemini {mname} busy at post {cursor}/{len(posts)} "
                    f"(~{wait_s:.0f}s <= 60s); waiting {sleep_s:.0f}s to resume..."
                )
                time.sleep(sleep_s)
                with _LLM_STATE_LOCK:
                    _PAIR_COOLDOWN.pop((key_name, mname), None)
                if anchor_vecs is None:
                    batch_inputs = list(anchors) + [f"{p['title']}\n{p['body'][:800]}" for p in posts[cursor:]]
                    partial, err2, _ = _gemini_embed_partial(batch_inputs, mname, api_key, batch_size=batch_size)
                    if len(partial) >= len(anchors):
                        anchor_vecs = partial[:len(anchors)]
                        new_post_vecs = partial[len(anchors):]
                        embedded_post_vecs.extend(new_post_vecs)
                        cursor += len(new_post_vecs)
                else:
                    batch_inputs = [f"{p['title']}\n{p['body'][:800]}" for p in posts[cursor:]]
                    partial, err2, _ = _gemini_embed_partial(batch_inputs, mname, api_key, batch_size=batch_size)
                    embedded_post_vecs.extend(partial)
                    cursor += len(partial)
                if cursor >= len(posts) and anchor_vecs is not None:
                    return mname, anchor_vecs, list(zip(posts, embedded_post_vecs)), [], None

        if anchor_vecs is not None and embedded_post_vecs:
            return (
                mname,
                anchor_vecs,
                list(zip(posts[:cursor], embedded_post_vecs)),
                list(posts[cursor:]),
                last_err or "gemini_partial_exhausted",
            )

    return None, None, [], list(posts), last_err or "gemini_embeddings_exhausted"


def embed_texts(texts, embed_model=None, batch_size=32):
    if not texts:
        return None
    keys = _gemini_keys()
    if ACTIVE_BRAIN == "gemini" and keys:
        with _LLM_STATE_LOCK:
            dead = set(_DEAD_MODELS)
        for mname in [m for m in GEMINI_EMBED_MODELS if m not in dead]:
            for _, api_key in keys:
                vecs, err, _ = _gemini_embed_partial(texts, mname, api_key)
                if err is None and len(vecs) == len(texts):
                    return vecs
    return _cloudflare_embed_texts(texts, batch_size=batch_size, fallback_reason="embed_texts")


def cosine_sim(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def truthy(v):
    return v is True or str(v).strip().lower() in ("true", "yes")


# ------------------------------------------------------------ website ------
def fetch_site(url):
    try:
        r = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=15)
    except requests.RequestException as e:
        return "", f"couldn't connect ({e.__class__.__name__})"
    if r.status_code >= 400:
        return "", f"the site answered HTTP {r.status_code}"
    html = r.text

    def meta(pat):
        m = re.search(pat, html, re.I | re.S)
        return unescape(m.group(1)).strip() if m else ""

    title = meta(r"<title[^>]*>(.*?)</title>")
    desc = (meta(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']')
            or meta(r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\'](.*?)["\']'))
    heads = " | ".join(
        re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", h))).strip()
        for h in re.findall(r"(?is)<h[1-3][^>]*>(.*?)</h[1-3]>", html))[:800]
    body = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", html)
    body = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", body))).strip()
    text = f"TITLE: {title}\nDESCRIPTION: {desc}\nHEADINGS: {heads}\nPAGE TEXT: {body[:4000]}"
    if len(body) < THIN_PAGE:
        return text, "the page has almost no readable text (it probably loads with JavaScript)"
    return text, None


def ask_paste(problem):
    print(f"\nI couldn't read the site properly: {problem}.")
    print("Open it in your browser, press Cmd+A then Cmd+C to copy the whole page,")
    print("paste it here, then type END on a new line and press Enter.")
    print("(Type END on its own to skip and continue without the page.)\n")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        line = re.sub(r"\x1b?\[20[01]~", "", line)
        if line.strip().upper() == "END":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def get_page_text(url, page_file=None):
    if page_file:
        return open(page_file, encoding="utf-8").read()[:6000]
    print(f"\nReading {url} ...")
    text, problem = fetch_site(url)
    if problem is None:
        return text
    pasted = ask_paste(problem)
    if pasted:
        return (text + "\nPASTED PAGE TEXT: " + pasted)[:7000]
    print("No page text. Continuing from your audience description only (results will be weaker).")
    return text


# --------------------------------------------------------------- plan -------
def _as_list(val, sep_re=r"[;\n]+"):
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str):
        return [x.strip() for x in re.split(sep_re, val) if x.strip()]
    return []


def _normalize_plan(plan):
    raw_subs = _as_list(plan.get("subreddits", []), r"[,;\s]+")
    subs = [re.sub(r"[^A-Za-z0-9_]", "", s.replace("r/", "")) for s in raw_subs]
    raw_ex = _as_list(plan.get("example_posts", []), r"\n\n+")
    examples = [e for e in raw_ex if len(e) >= 20]
    raw_sq = _as_list(plan.get("subreddit_queries", []), r"[,;\n]+")
    sub_queries = [re.sub(r"[^a-z0-9 ]", "", q.lower()).strip() for q in raw_sq]
    keywords = [k.lower() for k in _as_list(plan.get("keywords", []), r"[,;\n]+") if len(k.strip()) >= 3][:8]
    competitors = [c.lower() for c in _as_list(plan.get("competitors", []), r"[,;\n]+") if len(c.strip()) >= 2][:6]
    intent_phrases = [p.lower() for p in _as_list(plan.get("intent_phrases", []), r"[,;\n]+") if len(p.strip()) >= 4][:6]
    not_buyers = _as_list(plan.get("not_buyers", []))[:6]
    excluded_buyers = _as_list(plan.get("excluded_buyers", []))[:6] or not_buyers
    return {
        "product": str(plan.get("product", "")).strip(),
        "buyer": str(plan.get("buyer", "")).strip(),
        "specific_problem": str(plan["specific_problem"]).strip(),
        "capabilities": _as_list(plan.get("capabilities", []))[:8],
        "solved_problems": _as_list(plan.get("solved_problems", []))[:8],
        "intended_situations": _as_list(plan.get("intended_situations", []))[:6],
        "unsolved_problems": _as_list(plan.get("unsolved_problems", []))[:6],
        "excluded_buyers": excluded_buyers,
        "better_fit_use_cases": _as_list(plan.get("better_fit_use_cases", []))[:6],
        "not_buyers": not_buyers,
        "generic": truthy(plan.get("generic")),
        "subreddits": [s for s in dict.fromkeys(subs) if s],
        "subreddit_queries": [q for q in dict.fromkeys(sub_queries) if len(q) >= 3][:6],
        "example_posts": examples[:4],
        "keywords": list(dict.fromkeys(keywords)),
        "competitors": list(dict.fromkeys(competitors)),
        "intent_phrases": list(dict.fromkeys(intent_phrases)),
        "has_coverage_gaps": truthy(plan.get("has_coverage_gaps", True)),
        "gap_reason": str(plan.get("gap_reason", "")).strip(),
    }


def make_plan(page_text, audience, correction=""):
    system = "You help find people who currently have a problem a product solves. Reply with JSON only."
    fix = f"\nUSER CORRECTION (follow this): {correction}" if correction else ""
    user = f"""PRODUCT PAGE:
{page_text or '(none)'}

WHO IT'S FOR (user's words): {audience}{fix}

Return JSON with keys:
"product": what it does, one sentence,
"buyer": the specific person who would pay (role + situation),
"specific_problem": ONE common, realistic situation this buyer posts about on Reddit right before buying—include both problem complaints AND active fitment/recommendation questions (ignore any founder tech stack like Next.js, TypeScript, or Stripe),
"capabilities": JSON array of 3-6 specific product capabilities (concrete features, not generic benefits),
"solved_problems": JSON array of 3-6 specific problems directly solved by those capabilities,
"intended_situations": JSON array of 3-5 concrete situations where the intended buyer needs this product,
"unsolved_problems": JSON array of 3-5 adjacent problems this product does NOT solve (e.g. done-for-you agency services if it's self-serve software, or general business growth coaching),
"excluded_buyers": JSON array of 4-5 specific buyer types who would NOT buy this product,
"better_fit_use_cases": JSON array of 3-4 use cases where this product is genuinely a better fit than alternatives,
"not_buyers": JSON array of 4 strings describing people who would NOT buy,
"generic": true if the problem is so broad that thousands of unrelated people would say they have it
  (like "get more visibility" or "save money"), otherwise false,
"subreddits": JSON array of 12 real, well-known, active subreddit names (no "r/"). Include competitor/tool
  communities if users are fleeing a specific competitor—NEVER invent compound names,
"subreddit_queries": JSON array of 5 short 1-word search terms to discover real active subreddits in Reddit's directory,
"keywords": JSON array of 6 specific product/problem/fitment terms buyers actually write in posts,
"competitors": JSON array of 3-5 competing tools, brands, or clunky workarounds buyers complain about or replace,
"intent_phrases": JSON array of 5 short phrases buyers use when asking for recommendations, fitment, or alternatives,
"example_posts": JSON array of 4 realistic, natural Reddit posts (title + 2-3 casual sentences each) that a real
  buyer in this exact situation would write—using everyday language, NOT marketing buzzwords."""
    plan = llm_json(system, user, num_predict=1300, task="plan")
    if not plan or not plan.get("subreddits") or not plan.get("specific_problem"):
        sys.exit("The model didn't return a usable plan. Try again or rephrase the audience.")
    return _normalize_plan(plan)


def sharpen_plan(page_text, audience, plan, max_rounds=2):
    history = []
    for round_idx in range(1, max_rounds + 1):
        if not plan["generic"] and len(plan["example_posts"]) >= 3:
            break
        print(f"  [agent] Plan is too broad ('{plan['specific_problem'][:65]}...'). Auto-sharpening (round {round_idx})...")
        system = ("You are a sharp Reddit lead-gen strategist. Fix broad, unsearchable buyer problems "
                  "into concrete triggers people actually post about. JSON only.")
        user = f"""PRODUCT PAGE:
{page_text or '(none)'}

AUDIENCE: {audience}

CURRENT PLAN (TOO BROAD / GENERIC):
- Product: {plan['product']}
- Buyer: {plan['buyer']}
- Specific situation: {plan['specific_problem']}
- Capabilities: {'; '.join(plan.get('capabilities', []))}
- Subreddits: {', '.join(plan['subreddits'])}

Rewrite the plan so it targets a SPECIFIC, high-intent Reddit post situation (complaint, fitment question, or tool comparison) that directly points to this product.
Return the exact same JSON schema:
"product", "buyer", "specific_problem", "capabilities", "solved_problems", "intended_situations", "unsolved_problems", "excluded_buyers", "better_fit_use_cases", "not_buyers", "generic", "subreddits", "subreddit_queries", "keywords", "competitors", "intent_phrases", "example_posts"."""
        refined = llm_json(system, user, num_predict=1300, task="critique")
        if not refined or not refined.get("subreddits") or not refined.get("specific_problem"):
            break
        history.append(f"Round {round_idx}: \"{plan['specific_problem']}\" -> \"{refined['specific_problem']}\"")
        plan = _normalize_plan(refined)
    plan["_refinements"] = history
    return plan


def pivot_plan(page_text, audience, plan, searched_subs, found_count, discovery_history=None):
    """Adaptive discovery: analyze explored angles, yields, and coverage gaps for targeted expansion."""
    print(f"\n  [adaptive] {found_count} unique qualified prospect(s) so far. Analyzing coverage gaps for targeted expansion...")
    system = ("You are an autonomous customer-discovery strategist. Inspect explored angles, yields, and unsuccessful searches "
              "to decide if meaningful unexplored buyer angles or subreddits remain. JSON only.")
    history_lines = []
    for h in (discovery_history or []):
        history_lines.append(
            f"- Angle: \"{h.get('angle', '')}\" | Subs: {', '.join(h.get('subreddits', [])) or 'none'} | "
            f"Qualified: {h.get('qualified_count', 0)} | Unique new: {h.get('new_unique', 0)} | "
            f"Strategies: {h.get('strategy_counts', {})}"
        )
    history_block = "\n".join(history_lines) if history_lines else "(initial round only)"
    user = f"""PRODUCT PAGE:
{page_text or '(none)'}

AUDIENCE: {audience}
CURRENT PRODUCT INTELLIGENCE:
- Product: {plan['product']}
- Capabilities: {'; '.join(plan.get('capabilities', []))}
- Unsolved problems: {'; '.join(plan.get('unsolved_problems', []))}
- Already searched subreddits (DO NOT repeat these): {', '.join(searched_subs)}

EXPLORED ANGLES & YIELD HISTORY (including low/zero-yield angles):
{history_block}

Decide whether meaningful unexplored buyer angles or real active subreddits remain.
If NO meaningful coverage gaps remain, set "has_coverage_gaps": false and explain why in "gap_reason".
Otherwise set "has_coverage_gaps": true and propose an unexplored buyer problem angle, niche terminology, or competitor-alternative angle plus 12 NEW REAL active subreddits (excluding already-searched ones).
Return JSON with keys:
"has_coverage_gaps", "gap_reason", "product", "buyer", "specific_problem", "capabilities", "solved_problems", "intended_situations", "unsolved_problems", "excluded_buyers", "better_fit_use_cases", "not_buyers", "generic", "subreddits", "subreddit_queries", "keywords", "competitors", "intent_phrases", "example_posts"."""
    out = llm_json(system, user, num_predict=1300, task="pivot")
    if not out:
        return None
    if not truthy(out.get("has_coverage_gaps", True)):
        print(f"  [adaptive] No meaningful coverage gaps remain: {out.get('gap_reason', 'exhausted relevant angles')}")
        return None
    if not out.get("subreddits") or not out.get("specific_problem"):
        return None
    pivoted = _normalize_plan(out)
    already = {s.lower() for s in searched_subs}
    pivoted["subreddits"] = [s for s in pivoted["subreddits"] if s.lower() not in already]
    return pivoted if (pivoted["subreddits"] or pivoted["subreddit_queries"]) else None


def print_plan(plan):
    print(f"\nProduct:  {plan['product']}")
    print(f"Buyer:    {plan['buyer']}")
    print(f"Looking for people in this situation: \"{plan['specific_problem']}\"")
    if plan.get("capabilities"):
        print(f"Capabilities: {'; '.join(plan['capabilities'][:4])}")
    if plan.get("unsolved_problems"):
        print(f"Does not solve: {'; '.join(plan['unsolved_problems'][:3])}")
    print(f"Not counted: {'; '.join(plan['not_buyers'])}")
    print(f"Subreddits to try: {', '.join('r/' + s for s in plan['subreddits'])}")
    if plan.get("keywords"):
        print(f"Keywords: {', '.join(plan['keywords'])}")
    if plan.get("competitors"):
        print(f"Competitors/workarounds: {', '.join(plan['competitors'])}")
    if plan.get("_refinements"):
        print(f"Auto-refined {len(plan['_refinements'])}x to sharpen targeting.")


def confirm_plan(page_text, audience, plan, interactive):
    print_plan(plan)
    for _ in range(2):
        if not interactive:
            break
        fix = input("\nPress Enter to search, or type what's wrong (e.g. 'the real problem is ...') > ").strip()
        if not fix:
            break
        plan = sharpen_plan(page_text, audience, make_plan(page_text, audience, fix), max_rounds=1)
        print_plan(plan)
    return plan


# ------------------------------------------------------------- archive -----
class Archive:
    """Arctic Shift client. Free community service with no uptime guarantees: be gentle."""

    def __init__(self):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "lead-finder/0.8.0 (personal research script)"
        self.errors = set()

    def _get(self, path, params, tries=3):
        for attempt in range(tries):
            try:
                r = self.s.get(ARCTIC + path, params=params, timeout=60)
            except requests.RequestException as e:
                self.errors.add(f"network error: {e.__class__.__name__}")
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 429:
                try:
                    wait = float(r.headers.get("X-RateLimit-Reset", 5))
                except ValueError:
                    wait = 5
                time.sleep(min(wait, 30))
                continue
            try:
                data = r.json()
            except ValueError:
                self.errors.add(f"HTTP {r.status_code}, not JSON")
                return None
            err = data.get("error") if isinstance(data, dict) else None
            if r.status_code != 200 or err:
                msg = str(err or r.text)[:80]
                msg_l = msg.lower()
                if "timed out" in msg_l or "timeout" in msg_l or "slow down" in msg_l:
                    if attempt < tries - 1:
                        time.sleep(3 * (attempt + 1))
                        continue
                self.errors.add(f"HTTP {r.status_code}: {msg}")
                return None
            time.sleep(1.1)
            return data
        return None

    def sub_members(self, name):
        data = self._get("/subreddits/search", {"subreddit": name, "limit": 1}, tries=2)
        if data is None:
            return None
        items = data.get("data", []) if isinstance(data, dict) else data
        return (items[0].get("subscribers") or 1) if items else 0

    def search_subreddits(self, prefix, limit=15):
        data = self._get("/subreddits/search", {"subreddit_prefix": prefix, "limit": limit}, tries=2)
        if not data:
            return []
        items = data.get("data", []) if isinstance(data, dict) else data
        if not isinstance(items, list):
            return []
        out = []
        for it in items:
            name = it.get("display_name") or it.get("subreddit") or ""
            subs = it.get("subscribers") or 0
            if name and subs >= MIN_MEMBERS:
                out.append((name, subs))
        out.sort(key=lambda x: -x[1])
        return out

    def posts_paginated(self, sub, pages=2):
        cutoff = int(time.time() - DAYS * 86400)
        all_items = []
        before = None
        for _ in range(pages):
            params = {"subreddit": sub, "after": cutoff, "sort": "desc", "limit": 100, "fields": FIELDS}
            if before is not None:
                params["before"] = before
            data = self._get("/posts/search", params)
            items = data.get("data", []) if isinstance(data, dict) else (data or [])
            if not isinstance(items, list) or not items:
                break
            all_items.extend(items)
            oldest = min((d.get("created_utc", cutoff) for d in items), default=cutoff)
            if len(items) < 100 or oldest <= cutoff:
                break
            before = int(oldest) - 1
        return all_items


def discover_subreddits(arc, plan, forced, already_searched=None):
    excluded = {s.lower() for s in (already_searched or [])}
    verified = []
    seen_lower = set(excluded)

    def try_add(sub_name, is_forced=False):
        sl = sub_name.lower()
        if sl in seen_lower:
            return False
        members = arc.sub_members(sub_name)
        if members == 0:
            print(f"  skip r/{sub_name} (not found)")
            seen_lower.add(sl)
            return False
        if members is not None and members < MIN_MEMBERS and not is_forced:
            print(f"  skip r/{sub_name} (only {members:,} members)")
            seen_lower.add(sl)
            return False
        seen_lower.add(sl)
        verified.append((sub_name, members, is_forced))
        return True

    for sub in forced:
        try_add(sub, is_forced=True)
    for sub in plan["subreddits"]:
        if sum(1 for _, _, f in verified if not f) >= MAX_SUBS:
            break
        try_add(sub, is_forced=False)

    auto_count = sum(1 for _, _, f in verified if not f)
    if auto_count < MAX_SUBS and plan.get("subreddit_queries"):
        print("  [agent] Discovering real active subreddits from Arctic Shift directory...")
        for q in plan["subreddit_queries"]:
            if auto_count >= MAX_SUBS:
                break
            for name, subs in arc.search_subreddits(q, limit=12):
                if auto_count >= MAX_SUBS:
                    break
                if name.lower() not in seen_lower:
                    seen_lower.add(name.lower())
                    verified.append((name, subs, False))
                    auto_count += 1
                    print(f"  + discovered r/{name} ({subs:,} members)")
    return verified


def collect(arc, plan, own_host, forced, pages=2, seen_ids=None, already_searched=None):
    cutoff = time.time() - DAYS * 86400
    posts, searched, seen = {}, [], set(seen_ids or set())
    newly_seen = set()

    def add(items):
        for d in items:
            pid = d.get("id")
            if not pid or pid in seen:
                continue
            body = d.get("selftext") or ""
            title = d.get("title") or ""
            author_clean = (d.get("author") or "").strip()
            if d.get("created_utc", 0) < cutoff or not author_clean or author_clean in ("[deleted]", "AutoModerator"):
                continue
            if body in ("[removed]", "[deleted]"):
                continue
            if len(f"{title} {body}".strip()) < 25:
                continue
            text_l = f"{title} {body} {d.get('url', '')}".lower()
            if own_host and own_host in text_l:
                continue
            posts.setdefault(pid, {
                "id": pid, "title": title, "body": body,
                "subreddit": d.get("subreddit", ""), "author": author_clean,
                "created": d.get("created_utc", 0), "sim": 0.0,
                "retrieval_strategies": [],
                "url": f"https://www.reddit.com/comments/{pid}/",
            })

    print("\nChecking & discovering active subreddits in the archive...")
    targets = discover_subreddits(arc, plan, forced, already_searched=already_searched)
    for sub, members, _ in targets:
        label = f" ({members:,} members)" if members else ""
        fetched = arc.posts_paginated(sub, pages=pages)
        newly_seen.update(d.get("id") for d in fetched if d.get("id"))
        before = len(posts)
        add(fetched)
        seen.update(newly_seen)
        searched.append(sub)
        print(f"  r/{sub}{label}: {len(posts) - before} posts collected")
    plan["_searched"], plan["_seen"] = searched, len(newly_seen)
    plan["_seen_ids"] = seen
    return list(posts.values())


# ----------------------------------------- Level A: Multi-Strategy Pool ----
def profile_block(plan, audience):
    parts = [
        f"PRODUCT: {plan['product']}",
        f"BUYER: {plan['buyer']}",
        f"SPECIFIC SITUATION: {plan['specific_problem']}",
    ]
    if plan.get("capabilities"):
        parts.append(f"PRODUCT CAPABILITIES: {'; '.join(plan['capabilities'])}")
    if plan.get("solved_problems"):
        parts.append(f"PROBLEMS DIRECTLY SOLVED: {'; '.join(plan['solved_problems'])}")
    if plan.get("intended_situations"):
        parts.append(f"INTENDED BUYER SITUATIONS: {'; '.join(plan['intended_situations'])}")
    if plan.get("unsolved_problems"):
        parts.append(f"PROBLEMS PRODUCT DOES NOT SOLVE: {'; '.join(plan['unsolved_problems'])}")
    if plan.get("excluded_buyers"):
        parts.append(f"EXCLUDED BUYER TYPES: {'; '.join(plan['excluded_buyers'])}")
    if plan.get("competitors"):
        parts.append(f"COMPETITORS / ALTERNATIVES: {'; '.join(plan['competitors'])}")
    if plan.get("better_fit_use_cases"):
        parts.append(f"BETTER-FIT USE CASES: {'; '.join(plan['better_fit_use_cases'])}")
    parts.append(f"NOT BUYERS: {'; '.join(plan.get('not_buyers', []))}")
    parts.append(f"AUDIENCE (user's words): {audience}")
    return "\n".join(parts)


def _score_partition(anchor_vecs, post_vec_pairs, provider="unknown", model="unknown"):
    if not anchor_vecs or not post_vec_pairs:
        return []
    dims = {len(v) for v in anchor_vecs} | {len(pv) for _, pv in post_vec_pairs}
    if len(dims) != 1:
        return []
    scored = []
    for p, pv in post_vec_pairs:
        p["sim"] = max(cosine_sim(pv, av) for av in anchor_vecs)
        p["embedding_provider"] = provider
        p["embedding_model"] = model
        scored.append(p)
    scored.sort(key=lambda p: (-p["sim"], -p["created"]))
    n = len(scored)
    for idx, p in enumerate(scored):
        p["sim_percentile"] = 1.0 if n == 1 else round(1.0 - (idx / (n - 1)), 6)
    return scored


def rank_semantic(plan, posts, embed_model, max_posts):
    if not posts:
        return []
    anchors = [plan["specific_problem"]] + plan.get("example_posts", [])
    active_emb_label = (
        f"{GEMINI_EMBED_MODEL} (fallback: {CF_MODEL_EMBED})"
        if ACTIVE_BRAIN == "gemini"
        else CF_MODEL_EMBED
    )
    print(f"\nEmbedding {len(posts)} posts + {len(anchors)} intent anchors with {active_emb_label} ...")

    partitions = []
    remaining_posts = list(posts)

    if ACTIVE_BRAIN == "gemini" and _gemini_keys():
        gem_model, gem_anchors, gem_pairs, remaining_posts, gem_err = _gemini_embed_partition(
            anchors, remaining_posts, batch_size=50
        )
        if gem_anchors and gem_pairs:
            part_a = _score_partition(
                gem_anchors, gem_pairs, provider="gemini", model=gem_model or GEMINI_EMBED_MODEL
            )
            if part_a:
                partitions.append(part_a)
                if remaining_posts:
                    print(
                        f"  [partial-preserve] Gemini {gem_model} embedded {len(part_a)}/{len(posts)} posts "
                        f"before {gem_err}. Resuming remaining {len(remaining_posts)} posts on Cloudflare {CF_MODEL_EMBED}..."
                    )
        elif remaining_posts:
            print(f"  [fallback] Gemini embeddings unavailable ({gem_err}) -> switching to Cloudflare {CF_MODEL_EMBED}...")

    if remaining_posts:
        cf_inputs = anchors + [f"{p['title']}\n{p['body'][:800]}" for p in remaining_posts]
        cf_vecs = _cloudflare_embed_texts(cf_inputs, batch_size=32, fallback_reason="partition_b_or_primary")
        if cf_vecs and len(cf_vecs) > len(anchors):
            cf_anchor_vecs = cf_vecs[:len(anchors)]
            cf_post_vecs = cf_vecs[len(anchors):]
            cf_pairs = list(zip(remaining_posts[:len(cf_post_vecs)], cf_post_vecs))
            part_b = _score_partition(
                cf_anchor_vecs, cf_pairs, provider="cloudflare", model=CF_MODEL_EMBED
            )
            if part_b:
                partitions.append(part_b)

    if not partitions:
        print("  [error] Embedding failed across both Gemini and Cloudflare.")
        return None

    if len(partitions) == 1:
        return partitions[0][:max_posts]

    # Combine partitions using within-partition normalized percentiles (never comparing raw cosines across models)
    combined = []
    seen_ids = set()
    for part in partitions:
        for p in part:
            if p["id"] not in seen_ids:
                seen_ids.add(p["id"])
                combined.append(p)
    combined.sort(key=lambda p: (-p.get("sim_percentile", 0.0), -p.get("created", 0)))
    return combined[:max_posts]


def discover_candidate_pool(plan, safe_posts, embed_model, max_pool, semantic_ratio=SEMANTIC_POOL_RATIO):
    """
    Level A — Multi-Strategy Candidate Discovery:
    - Configurable semantic majority allocation (default 70%) + reserved non-semantic capacity (30%).
    - Prioritizes multi-strategy hits (competitor dissatisfaction, explicit intent, keyword).
    - Redistributes unused allocation without exceeding max_pool.
    - Deduplicates by canonical Reddit post ID.
    """
    if not safe_posts or max_pool <= 0:
        return [], {}, False

    keywords = [k.lower() for k in plan.get("keywords", []) if len(k) >= 3]
    competitors = [c.lower() for c in plan.get("competitors", []) if len(c) >= 2]
    intent_phrases = [p.lower() for p in plan.get("intent_phrases", []) if len(p) >= 4]

    for p in safe_posts:
        text_l = f"{p['title']} {p['body'][:1200]}".lower()
        strats = []
        if keywords and any(kw in text_l for kw in keywords):
            strats.append("keyword")
        if INTENT_SIGNAL_RE.search(text_l) or (intent_phrases and any(ph in text_l for ph in intent_phrases)):
            strats.append("intent")
        if competitors and any(comp in text_l for comp in competitors):
            strats.append("competitor")
        p["retrieval_strategies"] = strats
        p.setdefault("sim_percentile", 0.0)

    # Request up to max_pool from rank_semantic so unused non-semantic slots can be redistributed cleanly
    sem_ranked_all = rank_semantic(plan, safe_posts, embed_model, max_pool)
    embedding_failed = sem_ranked_all is None
    sem_ranked = sem_ranked_all or []

    for p in sem_ranked:
        if "semantic" not in p["retrieval_strategies"]:
            p["retrieval_strategies"] = ["semantic"] + p["retrieval_strategies"]

    # Non-semantic candidates prioritized by multi-strategy count, competitor/intent presence, percentile, recency
    def _non_sem_priority(p):
        strats = p.get("retrieval_strategies") or []
        non_sem_count = sum(1 for s in strats if s != "semantic")
        has_comp_or_intent = int(("competitor" in strats) or ("intent" in strats))
        return (-non_sem_count, -has_comp_or_intent, -p.get("sim_percentile", 0.0), -p.get("created", 0))

    non_sem_candidates = sorted(
        [p for p in safe_posts if any(s != "semantic" for s in (p.get("retrieval_strategies") or []))],
        key=_non_sem_priority,
    )

    if embedding_failed:
        non_sem_reserve = max_pool
        sem_target = 0
    else:
        non_sem_reserve = max(1, int(round(max_pool * (1.0 - semantic_ratio)))) if max_pool >= 2 else 0
        sem_target = max(0, max_pool - non_sem_reserve)

    pool_by_id = {}

    # 1. Fill reserved non-semantic slots first so competitor/intent hits are never crowded out
    for p in non_sem_candidates:
        if len(pool_by_id) >= non_sem_reserve:
            break
        if p["id"] not in pool_by_id:
            pool_by_id[p["id"]] = p

    # 2. Fill semantic allocation (plus any unused non-semantic reserve)
    remaining_for_sem = max_pool - len(pool_by_id)
    for p in sem_ranked:
        if len(pool_by_id) >= max_pool or remaining_for_sem <= 0:
            break
        if p["id"] not in pool_by_id:
            pool_by_id[p["id"]] = p
            remaining_for_sem -= 1

    # 3. Redistribute any remaining unused capacity to additional non-semantic hits
    if len(pool_by_id) < max_pool:
        for p in non_sem_candidates:
            if len(pool_by_id) >= max_pool:
                break
            if p["id"] not in pool_by_id:
                pool_by_id[p["id"]] = p

    final_pool = list(pool_by_id.values())[:max_pool]
    final_pool.sort(
        key=lambda p: (
            -len(p.get("retrieval_strategies") or []),
            -p.get("sim_percentile", 0.0),
            -p.get("sim", 0.0),
            -p.get("created", 0),
        )
    )

    strategy_counts = Counter()
    for p in final_pool:
        for st in p.get("retrieval_strategies") or []:
            strategy_counts[st] += 1

    print(
        f"  [discovery] Pool size: {len(final_pool)}/{len(safe_posts)} candidates "
        f"(strategies: {dict(strategy_counts)})"
    )
    return final_pool, dict(strategy_counts), embedding_failed


# ----------------------------------------- Level B: Qualification & Score --
def _parse_pass1_batch_response(out, expected_ids):
    if not isinstance(out, dict):
        return None
    raw_results = out.get("results")
    if not isinstance(raw_results, list):
        return None

    parsed = {}
    for item in raw_results:
        if not isinstance(item, dict):
            return None
        pid = item.get("id")
        if pid is None:
            return None
        pid_str = str(pid).strip()
        if pid_str not in expected_ids or pid_str in parsed:
            return None
        val = item.get("match")
        if not isinstance(val, bool) and str(val).strip().lower() not in ("true", "false"):
            return None
        parsed[pid_str] = truthy(val)

    if len(parsed) != len(expected_ids):
        return None
    return parsed


def _call_pass1_batch(plan, audience, batch):
    expected_ids = {str(p["id"]) for p in batch}
    posts_block = "\n\n".join(
        f"ID: {p['id']}\nSUBREDDIT: r/{p['subreddit']}\nTITLE: {p['title']}\nBODY: {p['body'][:600] or '(no body)'}"
        for p in batch
    )
    system = (
        "You perform broad Pass 1 relevance screening of Reddit posts. "
        "Your job is to avoid missing potential prospects—Pass 2 will handle strict qualification gates. "
        "Evaluate each post completely independently; never let one post influence another post's decision. "
        "Reply with JSON only."
    )
    user = (
        f"{profile_block(plan, audience)}\n\n"
        f"POSTS TO EVALUATE ({len(batch)} independent posts):\n\n{posts_block}\n\n"
        "Rules for each post:\n"
        "- Return match: true if the post plausibly matches the buyer's problem, asks for recommendations/fitment for PRODUCT, or fits AUDIENCE.\n"
        "- Return match: false only if clearly unrelated or clearly in EXCLUDED BUYER TYPES / NOT BUYERS.\n"
        "- When uncertain but plausibly relevant, return match: true.\n"
        "- Return EXACTLY one result per post, preserving the exact original post \"id\".\n\n"
        'Return JSON: {"results": [{"id": "<post_id>", "match": true}, ...]}'
    )
    max_tok = max(120, len(batch) * 45)
    out = llm_json(system, user, retries=1, num_predict=max_tok, task="pass1")
    if out is None:
        return None, "provider_unavailable"
    parsed = _parse_pass1_batch_response(out, expected_ids)
    if parsed is None:
        return None, "malformed_batch"
    return parsed, None


def stage1_batch_with_recovery(plan, audience, batch):
    if not batch:
        return {}, False

    parsed, err = _call_pass1_batch(plan, audience, batch)
    if parsed is not None:
        return parsed, False

    if err == "malformed_batch":
        parsed_retry, err_retry = _call_pass1_batch(plan, audience, batch)
        if parsed_retry is not None:
            return parsed_retry, False
        err = err_retry

    if err == "malformed_batch" and len(batch) > 1:
        mid = len(batch) // 2
        left_res, left_fail = stage1_batch_with_recovery(plan, audience, batch[:mid])
        right_res, right_fail = stage1_batch_with_recovery(plan, audience, batch[mid:])
        return {**left_res, **right_res}, (left_fail or right_fail)

    return {}, True


def _recency_score_from_created(created_utc):
    age_days = max(0.0, (time.time() - float(created_utc or 0)) / 86400.0)
    if age_days <= 3:
        return 10.0
    if age_days <= 7:
        return 8.0
    if age_days <= 14:
        return 6.0
    if age_days <= 21:
        return 4.0
    return 2.0


def _clamp_0_10(val, default=0.0):
    try:
        num = float(val)
        return max(0.0, min(10.0, num))
    except (TypeError, ValueError):
        return default


def compute_weighted_prospect_score(v, created_utc):
    """
    Independent 5-dimension scoring (never overrides qualification gates):
    Buyer fit (25%), Problem relevance (30%), Buying intent (25%), Solution fit (15%), Recency (5%).
    """
    buyer_fit = _clamp_0_10(v.get("buyer_fit_score"))
    problem_rel = _clamp_0_10(v.get("problem_relevance_score"))
    buying_intent = _clamp_0_10(v.get("buying_intent_score"))
    solution_fit = _clamp_0_10(v.get("solution_fit_score"))
    recency = _recency_score_from_created(created_utc)

    total = (
        buyer_fit * SCORING_WEIGHTS["buyer_fit"]
        + problem_rel * SCORING_WEIGHTS["problem_relevance"]
        + buying_intent * SCORING_WEIGHTS["buying_intent"]
        + solution_fit * SCORING_WEIGHTS["solution_fit"]
        + recency * SCORING_WEIGHTS["recency"]
    )
    return round(total, 2), {
        "buyer_fit": buyer_fit,
        "problem_relevance": problem_rel,
        "buying_intent": buying_intent,
        "solution_fit": solution_fit,
        "recency_score": recency,
    }


def stage2(plan, audience, post):
    """Level B Strict Qualification + Structured Evidence Extraction + Independent Dimension Scoring."""
    user = f"""{profile_block(plan, audience)}

POST in r/{post['subreddit']}
TITLE: {post['title']}
BODY: {post['body'][:1800] or '(no body)'}

Strictly evaluate this candidate across independent gates and dimensions. Never invent intent or product connections not present in the post.

Intent classification rules (strictly enforce):
- "explicit": Directly asking for recommendations, comparing solutions, looking for alternatives, expressing dissatisfaction with an existing tool, or asking about pricing/features/switching solutions.
- "strong_inferred": Clearly experiencing the exact problem PRODUCT solves, actively asking how to resolve that specific problem, and demonstrating a meaningful desire to change their current situation with a credible, specific product connection.
- "weak_inferred": Generally struggling to grow a business, looking for marketing/collaborator advice without a specific solution-related problem, simply being part of the target audience, discussing an adjacent problem, or expressing a problem PRODUCT might only theoretically help with.

Return JSON with keys:
"intent": one of "asking_for_help", "complaining", "comparing_tools", "promoting", "discussion", "unrelated",
"buyer_gate": true ONLY if the poster clearly matches the intended target buyer (NOT in EXCLUDED BUYER TYPES / NOT BUYERS),
"problem_gate": true ONLY if the poster is actually experiencing a problem in PROBLEMS DIRECTLY SOLVED (being in the target audience alone is FALSE; problems in PROBLEMS PRODUCT DOES NOT SOLVE must be FALSE),
"solution_gate": true ONLY if a specific capability of PRODUCT genuinely addresses that specific problem (reject generic connections like "struggling to grow -> marketing tool"),
"intent_gate": true ONLY if there is credible evidence in the post of wanting to solve that problem or consider a solution,
"sensitive": true if the post involves severe medical crisis, self-harm, abuse, or addiction,
"buyer_evidence": exact verbatim substring from title OR body (5-18 words) supporting buyer classification, or "" if none,
"problem_evidence": exact verbatim substring from title OR body (5-18 words) showing the actual problem experienced, or "" if none,
"intent_evidence": exact verbatim substring from title OR body (5-18 words) showing active buying/evaluation/solution-seeking intent, or "" if none (DO NOT invent),
"evidence_establishes": one concise sentence stating what the quotes explicitly establish,
"evidence_does_not_establish": one concise sentence stating what the quotes do NOT establish,
"evidence_strength": one of "strong", "weak", "insufficient",
"connection_type": "direct", "inferred", or "speculative",
"capability_matched": the exact capability from PRODUCT CAPABILITIES that solves the expressed problem (or "none"),
"product_connection": specific explanation of how capability_matched addresses the expressed problem,
"problem_experienced": their actual expressed problem in plain words,
"why_qualifies": specific explanation tied directly to the evidence,
"intent_classification": one of "explicit", "strong_inferred", "weak_inferred",
"opportunity_timing": one of "actionable", "monitor", "stale",
"outreach_recommendation": one of "engage", "monitor", "skip",
"confidence": one of "high", "medium", "low" (confidence in qualification, separate from score),
"who": who the poster is, max 12 words,
"reason": one sentence summary,
"outreach_angle": helpful, personalized reply referencing their actual post details (no generic pitch),
"buyer_fit_score": 0-10,
"problem_relevance_score": 0-10,
"buying_intent_score": 0-10,
"solution_fit_score": 0-10"""
    out = llm_json(
        "You strictly qualify potential Reddit prospects without inventing unsupported intent or generic product connections. JSON only.",
        user,
        num_predict=800,
        task="pass2",
    )
    if not out:
        return None
    weighted_score, dims = compute_weighted_prospect_score(out, post.get("created", 0))
    out["score"] = weighted_score
    out.update(dims)
    return out


def _normalize_quote_text(s):
    s = unescape(s or "")
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-")
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def _tokens(s):
    return re.sub(r"[^a-z0-9 ]+", " ", _normalize_quote_text(s)).split()


def evidence_ok(evidence, post):
    raw_ev = (evidence or "").strip().strip('"').strip("'")
    if not raw_ev:
        return False
    norm_ev = _normalize_quote_text(raw_ev)
    ev_tokens = _tokens(raw_ev)
    if len(ev_tokens) < 5:
        return False
    ev_tokens_str = " ".join(ev_tokens)
    for field in (post.get("title", ""), post.get("body", "")):
        if norm_ev and norm_ev in _normalize_quote_text(field):
            return True
        if ev_tokens_str and ev_tokens_str in " ".join(_tokens(field)):
            return True
    return False


def validate_structured_evidence(v, post):
    """
    Independently verifies buyer_evidence, problem_evidence, and intent_evidence against the post.
    Supports legacy single 'evidence' field if structured quotes are omitted in mocked/older inputs.
    """
    legacy_ev = (v.get("evidence") or "").strip()
    buyer_ev = (v.get("buyer_evidence") or "").strip()
    problem_ev = (v.get("problem_evidence") or "").strip() or legacy_ev
    intent_ev = (v.get("intent_evidence") or "").strip()

    buyer_ok = evidence_ok(buyer_ev, post) if buyer_ev else True
    problem_ok = evidence_ok(problem_ev, post) if problem_ev else False
    intent_ok = evidence_ok(intent_ev, post) if intent_ev else False

    # Reject if a provided quote is fabricated (fails substring check)
    if buyer_ev and not buyer_ok:
        return False, "unverified_quote", {"buyer": False, "problem": problem_ok, "intent": intent_ok}
    if not problem_ok:
        return False, "unverified_quote", {"buyer": buyer_ok, "problem": False, "intent": intent_ok}
    if intent_ev and not intent_ok:
        return False, "unverified_quote", {"buyer": buyer_ok, "problem": problem_ok, "intent": False}

    # Populate unified display quote from verified quotes
    v["buyer_evidence"] = buyer_ev
    v["problem_evidence"] = problem_ev
    v["intent_evidence"] = intent_ev
    v["evidence"] = intent_ev or problem_ev or buyer_ev
    return True, None, {"buyer": buyer_ok, "problem": problem_ok, "intent": intent_ok}


def passes_qualification_gates(v, post):
    """
    Enforces strict Level B gates, intent classification rules, and structured evidence checks
    independently of numerical score:
    - Weak intent cannot be compensated by buyer_fit.
    - Generic problems cannot be compensated by recency.
    - Weak product fit cannot be compensated by semantic similarity.
    Returns (outcome, reason) where outcome in {"qualified", "monitor", "reject"}.
    """
    if not v:
        return "reject", "empty_response"
    if truthy(v.get("sensitive")):
        return "reject", "sensitive"
    if v.get("intent") not in GOOD_INTENTS:
        return "reject", "non_buying_intent"

    ic = str(v.get("intent_classification", "")).strip().lower()
    if ic not in VALID_INTENT_CLASSIFICATIONS:
        ic = "weak_inferred"
    v["intent_classification"] = ic

    conn_type = str(v.get("connection_type", "direct")).strip().lower()
    if conn_type == "speculative":
        return "reject", "speculative_product_connection"

    ev_ok, ev_reason, ev_map = validate_structured_evidence(v, post)
    if not ev_ok:
        return "reject", ev_reason

    if str(v.get("opportunity_timing", "")).strip().lower() == "stale":
        return "reject", "stale_opportunity"
    if str(v.get("outreach_recommendation", "")).strip().lower() == "skip":
        return "reject", "outreach_skip"

    # Gate checks
    buyer_ok = truthy(v.get("buyer_gate"))
    problem_ok = truthy(v.get("problem_gate"))
    solution_ok = truthy(v.get("solution_gate"))
    intent_ok = truthy(v.get("intent_gate"))

    if not (buyer_ok and problem_ok and solution_ok):
        return "reject", "failed_qualification_gate"

    # Weak inferred intent MUST NOT qualify as high-intent or enter qualified prospects
    if ic == "weak_inferred":
        if v.get("solution_fit", 0.0) >= 6.0 and v.get("problem_relevance", 0.0) >= 6.0 and conn_type == "direct":
            v["outreach_recommendation"] = "monitor"
            return "monitor", "weak_inferred_monitor"
        return "reject", "weak_inferred_rejected"

    if not intent_ok:
        return "reject", "failed_qualification_gate"

    if str(v.get("evidence_strength", "")).strip().lower() != "strong":
        return "reject", "weak_or_insufficient_evidence"

    # Explicit intent requires verified intent_evidence (or explicit buying/tool-comparison signal) + strong buying_intent
    if ic == "explicit":
        has_intent_ev = bool((v.get("intent_evidence") or "").strip()) and ev_map["intent"]
        if not has_intent_ev or v.get("buying_intent", 0.0) < 6.5:
            # Downgrade unsupported explicit claim to strong_inferred if problem/solution fit is strong, else reject
            if v.get("problem_relevance", 0.0) >= 6.0 and v.get("solution_fit", 0.0) >= 5.5 and v.get("buying_intent", 0.0) >= 5.0:
                v["intent_classification"] = "strong_inferred"
            else:
                return "reject", "unsubstantiated_explicit_intent"

    # Dimension floors (prevents high buyer_fit or recency from compensating)
    if v.get("problem_relevance", 0.0) < 5.5 or v.get("buying_intent", 0.0) < 5.0 or v.get("solution_fit", 0.0) < 5.0:
        return "reject", "below_dimension_floor"

    if float(v.get("score", 0.0)) < MIN_SCORE:
        return "reject", "below_min_score"

    return "qualified", None


def audit_qualification(plan, audience, post, initial_verdict):
    """
    Independent Qualification Audit:
    Skeptically verifies buyer fit, problem fit, product connection, evidence consistency,
    and whether initial reasoning overstated intent.
    Returns (outcome, verified_intent_classification, audit_status, audit_reason).
    outcome in {"qualified", "monitor", "reject"}.
    audit_status in {"verified", "unavailable"}.
    """
    system = (
        "You are an independent qualification auditor. Do NOT blindly trust the first evaluator's "
        "why_qualifies, scores, or conclusions. Verify everything directly against the original Reddit post "
        "and product intelligence. Reject overstated or contradictory claims. JSON only."
    )
    user = f"""{profile_block(plan, audience)}

ORIGINAL REDDIT POST in r/{post['subreddit']}:
TITLE: {post['title']}
BODY: {post['body'][:1800] or '(no body)'}

EXTRACTED EVIDENCE QUOTES:
- buyer_evidence: "{initial_verdict.get('buyer_evidence', '')}"
- problem_evidence: "{initial_verdict.get('problem_evidence', '')}"
- intent_evidence: "{initial_verdict.get('intent_evidence', '')}"

INITIAL QUALIFICATION DECISION TO AUDIT:
- intent_classification: {initial_verdict.get('intent_classification')}
- connection_type: {initial_verdict.get('connection_type')}
- capability_matched: {initial_verdict.get('capability_matched', '')}
- product_connection: {initial_verdict.get('product_connection', '')}
- why_qualifies: {initial_verdict.get('why_qualifies', '')}
- evidence_establishes: {initial_verdict.get('evidence_establishes', '')}
- evidence_does_not_establish: {initial_verdict.get('evidence_does_not_establish', '')}

Audit this candidate independently on all 6 criteria:
1. Is this genuinely the intended buyer (not in EXCLUDED BUYER TYPES)?
2. Is the person experiencing a problem PRODUCT actually solves (not in PROBLEMS PRODUCT DOES NOT SOLVE, e.g. managed service vs software)?
3. Is the product connection direct and specific, or merely speculative/generic?
4. Does the evidence genuinely support the claimed intent_classification (and does evidence_does_not_establish contradict it)?
5. Is the original qualification reasoning overstated?
6. Should this candidate be "qualified", "monitor", or "reject"?

Return JSON with keys:
"genuine_buyer": true/false,
"real_problem": true/false,
"direct_connection": true/false,
"evidence_supports_intent": true/false,
"overstated": true/false,
"contradiction_found": true/false,
"verified_intent_classification": "explicit" | "strong_inferred" | "weak_inferred" | "none",
"verdict": "qualified" | "monitor" | "reject",
"audit_reason": one concise sentence explaining your independent decision"""
    out = llm_json(system, user, num_predict=450, task="audit")
    if not out or not isinstance(out, dict):
        return "qualified", initial_verdict.get("intent_classification", "strong_inferred"), "unavailable", "audit_provider_unavailable"

    verdict = str(out.get("verdict", "")).strip().lower()
    if verdict not in ("qualified", "monitor", "reject"):
        verdict = "reject"

    v_ic = str(out.get("verified_intent_classification", "")).strip().lower()
    if v_ic not in VALID_INTENT_CLASSIFICATIONS:
        v_ic = "weak_inferred" if verdict == "monitor" else initial_verdict.get("intent_classification", "strong_inferred")

    # Enforce strict consistency even on auditor output
    if truthy(out.get("contradiction_found")) and verdict == "qualified" and v_ic == "explicit":
        verdict = "reject"
    if not (truthy(out.get("genuine_buyer")) and truthy(out.get("real_problem"))):
        verdict = "reject"
    if v_ic == "weak_inferred" and verdict == "qualified":
        verdict = "monitor"

    return verdict, v_ic, "verified", str(out.get("audit_reason", "")).strip()


def screen_candidates(plan, audience, candidates, max_posts, embed_model, label=""):
    safe = [p for p in candidates if not SENSITIVE.search(p["title"] + " " + p["body"][:1500])]
    n_sensitive = len(candidates) - len(safe)

    shortlist, strategy_counts, embedding_failed = discover_candidate_pool(
        plan, safe, embed_model, max_posts
    )
    if not shortlist and embedding_failed:
        return {
            "prospects": [], "monitored": [], "n_sensitive": n_sensitive,
            "n_shortlisted": 0, "n_passed": 0, "n_unverified": 0,
            "n_rejected": 0, "n_monitored": 0, "n_audit_unavailable": 0,
            "screening_failed": True, "strategy_counts": {},
        }

    batches = [
        shortlist[i:i + PASS1_BATCH_SIZE]
        for i in range(0, len(shortlist), PASS1_BATCH_SIZE)
    ]
    tag = f" ({label})" if label else ""
    p1_label = "gemini-3.5-flash-lite" if ACTIVE_BRAIN == "gemini" else CF_MODEL_PASS1
    print(
        f"\nPass 1{tag}: screening {len(shortlist)} pool candidates in {len(batches)} batch(es) "
        f"({PASS1_BATCH_SIZE}/batch, concurrency={PASS1_CONCURRENCY}, primary: {p1_label}) ..."
    )

    decisions = {}
    screening_failed = False
    if batches:
        with ThreadPoolExecutor(max_workers=PASS1_CONCURRENCY) as pool:
            futures = {
                pool.submit(stage1_batch_with_recovery, plan, audience, b): idx
                for idx, b in enumerate(batches)
            }
            done_count = 0
            for fut in as_completed(futures):
                done_count += 1
                batch_decisions, batch_failed = fut.result()
                decisions.update(batch_decisions)
                if batch_failed:
                    screening_failed = True
                print(f"\r  batch {done_count}/{len(batches)}", end="", flush=True)

    passed = [p for p in shortlist if decisions.get(str(p["id"])) is True]
    print(f"\n  {len(passed)} passed Pass 1 broad recall")

    p2_label = ACTIVE_GEMINI_MODEL if ACTIVE_BRAIN == "gemini" else CF_MODEL_PASS2
    print(f"Pass 2{tag}: strict qualification gates + independent audit on {len(passed)} candidates (primary: {p2_label}) ...")
    prospects, monitored = [], []
    n_unverified, n_rejected, n_audit_unavailable = 0, 0, 0
    for i, p in enumerate(passed, 1):
        print(f"\r  {i}/{len(passed)}", end="", flush=True)
        v = stage2(plan, audience, p)
        if v is None:
            n_rejected += 1
            if _CF_BUDGET.circuit_open:
                print("\n  [warning] Pass 2 stopped early due to Cloudflare quota/budget limit; preserving qualified prospects.")
                screening_failed = True
                break
            continue

        gate_outcome, reject_reason = passes_qualification_gates(v, p)
        if gate_outcome == "reject":
            n_rejected += 1
            if reject_reason == "unverified_quote":
                n_unverified += 1
            continue
        if gate_outcome == "monitor":
            v["qualification_verification_status"] = "not_run"
            v["quote_validation_status"] = "verified"
            monitored.append({**p, **v})
            continue

        # Independent qualification audit for candidates passing initial gates
        audit_outcome, verified_ic, audit_status, audit_reason = audit_qualification(plan, audience, p, v)
        v["qualification_verification_status"] = audit_status
        v["quote_validation_status"] = "verified"
        v["audit_reason"] = audit_reason
        if audit_status == "unavailable":
            n_audit_unavailable += 1
        elif verified_ic in VALID_INTENT_CLASSIFICATIONS:
            v["intent_classification"] = verified_ic

        if audit_outcome == "reject":
            n_rejected += 1
            continue
        if audit_outcome == "monitor":
            v["outreach_recommendation"] = "monitor"
            monitored.append({**p, **v})
            continue

        prospects.append({**p, **v})
    print()
    return {
        "prospects": prospects,
        "monitored": monitored,
        "n_sensitive": n_sensitive,
        "n_shortlisted": len(shortlist),
        "n_passed": len(passed),
        "n_unverified": n_unverified,
        "n_rejected": n_rejected,
        "n_monitored": len(monitored),
        "n_audit_unavailable": n_audit_unavailable,
        "screening_failed": screening_failed,
        "strategy_counts": strategy_counts,
    }


# ------------------------------------ Identity & Opportunity Deduplication -
def deduplicate_opportunities(prospects):
    """
    1. Deduplicates identical Reddit post IDs.
    2. Groups qualified discussions by identifiable Reddit author (never grouping empty authors under 'unknown').
    3. Flags overlapping same-author discussions as `duplicate_flag=true` while preserving distinct problems.
    4. Separates unique qualified prospects into explicit-intent vs strong-inferred-intent counts
       (high numerical score NEVER counts as explicit buying intent).
    Returns (deduped_prospects, unique_customers_count, unique_explicit_count, unique_strong_inferred_count).
    """
    by_post = {}
    for p in prospects:
        pid = p["id"]
        if pid not in by_post or p["score"] > by_post[pid]["score"]:
            by_post[pid] = p

    ordered = sorted(by_post.values(), key=lambda x: (-x["score"], -x.get("sim", 0.0), -x["created"]))
    by_author = defaultdict(list)
    identifiable_authors = set()
    for p in ordered:
        raw_author = (p.get("author") or "").strip()
        if not raw_author or raw_author.lower() in ("[deleted]", "unknown"):
            author_key = f"__unidentifiable_{p['id']}"
        else:
            author_key = raw_author.lower()
            identifiable_authors.add(author_key)
        by_author[author_key].append(p)

    for author_key, group in by_author.items():
        seen_problems = []
        is_identifiable = author_key in identifiable_authors
        for idx, item in enumerate(group):
            item["author_post_count"] = len(group) if is_identifiable else 1
            item["author_group_id"] = f"author:{author_key}" if is_identifiable else f"post:{item['id']}"
            prob_tokens = set(_tokens(f"{item.get('problem_experienced') or ''} {item.get('title') or ''}"))
            is_overlap = False
            if is_identifiable and idx > 0 and prob_tokens:
                for prev_tokens in seen_problems:
                    union = len(prob_tokens | prev_tokens)
                    if union > 0 and (len(prob_tokens & prev_tokens) / union) >= 0.40:
                        is_overlap = True
                        break
            item["duplicate_flag"] = "true" if is_overlap else "false"
            if prob_tokens:
                seen_problems.append(prob_tokens)

    unique_explicit = {
        ak for ak in identifiable_authors
        if any(it.get("intent_classification") == "explicit" for it in by_author[ak])
    }
    unique_strong_inferred = {
        ak for ak in identifiable_authors
        if ak not in unique_explicit and any(it.get("intent_classification") == "strong_inferred" for it in by_author[ak])
    }
    return ordered, len(identifiable_authors), len(unique_explicit), len(unique_strong_inferred)


# ---------------------------------------------------------- markdown I/O ---
def startup_slug(own_host, custom_name=None):
    raw = custom_name or (own_host.rsplit(".", 1)[0] if "." in own_host else own_host)
    slug = re.sub(r"[^a-z0-9_-]+", "-", raw.lower()).strip("-")
    return slug or "startup"


def priority_tier(score):
    """Score-based outreach priority (distinct from buying intent classification)."""
    if score >= 8.5:
        return "high"
    if score >= 7.0:
        return "medium"
    return "low"


def overall_demand_tier(prospects, seen_count=0, unique_customers=None, unique_explicit=0, unique_strong_inferred=0):
    """
    Separates Opportunity Volume from Buying Intent:
    Never labels a run 'high-intent' solely from prospect count or numerical scores.
    """
    n = len(prospects)
    u = unique_customers if unique_customers is not None else n
    if n == 0:
        return "none", "0 qualified prospects found in the scanned subreddits."
    if unique_explicit >= 3 or (unique_explicit >= 2 and u >= 3 and (unique_explicit / max(1, u)) >= 0.4):
        return (
            "high-intent",
            f"{n} qualified discussions across {u} unique prospects ({unique_explicit} explicit-intent, "
            f"{unique_strong_inferred} strong-inferred) — strong explicit buying intent discovered.",
        )
    if u >= 5 and unique_explicit < 2:
        return (
            "high-volume-inferred",
            f"{n} qualified discussions across {u} unique prospects, but low explicit buying intent "
            f"({unique_explicit} explicit, {unique_strong_inferred} strong-inferred).",
        )
    if u >= 2 or unique_explicit >= 1:
        return (
            "potential",
            f"{n} qualified discussions across {u} unique prospects ({unique_explicit} explicit-intent, "
            f"{unique_strong_inferred} strong-inferred) — moderate opportunities discovered.",
        )
    return (
        "low",
        f"Only {n} qualified discussion(s) ({u} unique prospect(s), {unique_explicit} explicit-intent) "
        f"across {seen_count} scanned posts.",
    )


def _format_lead_md(lead, rank=None):
    date = datetime.fromtimestamp(lead["created"], timezone.utc).strftime("%Y-%m-%d")
    prefix = f"#{rank} — " if rank is not None else ""
    p_tier = priority_tier(lead["score"]).upper()
    sim_txt = f" | **Semantic Sim:** {lead['sim']:.3f}" if lead.get("sim") else ""
    dup_txt = " | **Note:** Same author has another overlapping discussion" if lead.get("duplicate_flag") == "true" else ""
    audit_st = lead.get("qualification_verification_status", "not_run")
    lines = [
        f"### {prefix}[{lead['score']:.2f}/10 | Priority: {p_tier} | Confidence: {lead.get('confidence', 'medium')} | Audit: {audit_st}] {lead['title']}",
        f"- **Subreddit:** r/{lead['subreddit']} | **Date:** {date} | **Author:** u/{lead['author']} | **Intent:** `{lead.get('intent', '')}` (`{lead.get('intent_classification', 'strong_inferred')}`){sim_txt}{dup_txt}",
        f"- **Who:** {lead.get('who', '')}",
        f"- **Problem Experienced:** {lead.get('problem_experienced', '')}",
        f"- **Why They Qualify:** {lead.get('why_qualifies') or lead.get('reason', '')}",
        f"- **Product Connection ({lead.get('connection_type', 'direct')} | {lead.get('capability_matched', '')}):** {lead.get('product_connection', '')}",
        f"- **Evidence (Problem):** \"{lead.get('problem_evidence') or lead.get('evidence', '')}\"",
    ]
    if lead.get("buyer_evidence"):
        lines.append(f"- **Evidence (Buyer):** \"{lead['buyer_evidence']}\"")
    if lead.get("intent_evidence"):
        lines.append(f"- **Evidence (Intent):** \"{lead['intent_evidence']}\"")
    lines.extend([
        f"- **Evidence Establishes:** {lead.get('evidence_establishes', '')}",
        f"- **Evidence Does Not Establish:** {lead.get('evidence_does_not_establish', '')}",
        f"- **Timing & Action:** `{lead.get('opportunity_timing', 'actionable')}` -> `{lead.get('outreach_recommendation', 'engage')}`",
    ])
    if lead.get("outreach_angle"):
        lines.append(f"- **Outreach Angle:** {lead['outreach_angle']}")
    lines.extend([
        f"- **Link:** {lead['url']}",
        "",
    ])
    return "\n".join(lines)


def save_markdown_outputs(
    startup_name, url, audience, plan, stats, prospects, errors, embed_model, data_dir="data", telemetry_summary=None
):
    out_dir = Path(data_dir) / startup_name
    out_dir.mkdir(parents=True, exist_ok=True)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    top_two = prospects[:2]
    t_sum = telemetry_summary or _TELEMETRY.summary(_CF_BUDGET)
    models_label = ", ".join(t_sum["actual_models_used"]) or (
        ACTIVE_GEMINI_MODEL if ACTIVE_BRAIN == "gemini" else CF_MODEL_PASS2
    )
    unique_cust = stats.get("unique_customers", len(prospects))
    unique_exp = stats.get("unique_explicit_intent", 0)
    unique_si = stats.get("unique_strong_inferred", 0)
    n_rejected = stats.get("rejected", 0)
    n_monitored = stats.get("monitored", 0)

    log_path = out_dir / "log.md"
    log_lines = []
    if not log_path.exists():
        log_lines.append(f"# FindRedditCustomers Log — {startup_name}\n")
    tier, tier_reason = overall_demand_tier(
        prospects, stats.get("seen", 0), unique_cust, unique_exp, unique_si
    )
    log_lines.extend([
        f"## Run — {now_str}",
        f"- **Opportunity Tier:** `{tier.upper()}` — {tier_reason}",
        f"- **URL:** {url}",
        f"- **Audience Input:** {audience}",
        f"- **Actual Models Used:** {models_label} | **Lookback:** {DAYS} days",
        f"- **Telemetry:** Gemini HTTP requests: {t_sum['gemini_requests']} | Cloudflare HTTP requests: {t_sum['cloudflare_requests']} | "
        f"Estimated CF neurons: {t_sum['estimated_cloudflare_neurons']} | Remaining local CF budget: {t_sum['remaining_local_cf_budget']} | "
        f"CF fallback: {t_sum['fell_back_to_cloudflare']} | Quota interrupted: {t_sum['interrupted_by_quota']}",
        f"- **Product:** {plan.get('product', '')}",
        f"- **Buyer:** {plan.get('buyer', '')}",
        f"- **Specific Situation:** \"{plan.get('specific_problem', '')}\"",
        f"- **Not Buyers:** {'; '.join(plan.get('not_buyers', []))}",
        f"- **Subreddits Searched:** {', '.join('r/' + s for s in stats['searched']) or 'none'}",
        f"- **Funnel:** {stats['seen']} posts fetched -> {stats['candidates']} valid posts "
        f"({stats['sensitive']} sensitive skipped) -> {stats['shortlisted']} multi-strategy pool -> "
        f"{stats['passed']} pass-1 matches -> {len(prospects)} qualified discussions "
        f"({unique_cust} unique qualified prospects: {unique_exp} explicit-intent, {unique_si} strong-inferred; "
        f"{n_monitored} monitored; {n_rejected} rejected; {stats['unverified']} unverified quotes)",
    ])
    if stats.get("audit_unavailable"):
        log_lines.append(f"- **Audit Unavailable:** {stats['audit_unavailable']} candidate(s) could not be independently audited.")
    if stats.get("strategy_counts"):
        log_lines.append(f"- **Retrieval Strategies:** {stats['strategy_counts']}")
    if plan.get("_refinements"):
        log_lines.append(f"- **Auto-Refinements:** {' | '.join(plan['_refinements'])}")
    if stats.get("pivots"):
        log_lines.append(f"- **Adaptive Discovery Rounds:** {' | '.join(stats['pivots'])}")
    if errors:
        log_lines.append(f"- **Archive Errors:** {'; '.join(sorted(errors))}")
    log_lines.append("")
    log_lines.append("### Top 2 Highest Potential Prospects")
    if top_two:
        for idx, lead in enumerate(top_two, 1):
            log_lines.append(_format_lead_md(lead, rank=idx))
    else:
        log_lines.append("_No qualified prospects found in this run._\n")
    log_lines.append("---\n")

    with open(log_path, "a", encoding="utf-8") as f:
        f.write("\n".join(log_lines))

    results_path = out_dir / "results.md"
    res_lines = [
        f"# FindRedditCustomers Results — {startup_name}",
        f"- **Opportunity Tier:** `{tier.upper()}` — {tier_reason}",
        f"- **Updated:** {now_str}",
        f"- **URL:** {url}",
        f"- **Specific Situation:** \"{plan.get('specific_problem', '')}\"",
        f"- **Qualified Discussions:** {len(prospects)} | **Unique Qualified Prospects:** {unique_cust} | "
        f"**Unique Explicit-Intent Prospects:** {unique_exp} | **Unique Strong-Inferred Prospects:** {unique_si} | "
        f"**Monitored:** {n_monitored} | **Rejected:** {n_rejected}",
        "",
        "## Two Highest Potential Prospects",
        "",
    ]
    if top_two:
        for idx, lead in enumerate(top_two, 1):
            res_lines.append(_format_lead_md(lead, rank=idx))
    else:
        res_lines.append("_No qualified opportunities found in the last 30 days in the searched subreddits._\n")

    if len(prospects) > 2:
        res_lines.extend(["## Additional Qualified Prospects", ""])
        for idx, lead in enumerate(prospects[2:], 3):
            res_lines.append(_format_lead_md(lead, rank=idx))

    with open(results_path, "w", encoding="utf-8") as f:
        f.write("\n".join(res_lines))

    return log_path, results_path


# --------------------------------------------------------------- main ------
URL_RE = re.compile(r"(?i)^(https?://\S+|(www\.)?[\w-]+(\.[\w-]+)*\.[a-z]{2,}(/\S*)?)$")


def parse_input(text):
    url, rest, subs = None, [], []
    for tok in text.split():
        clean = tok.strip(",;()<>")
        m = re.fullmatch(r"(?i)/?r/([A-Za-z0-9_]+)", clean)
        if m:
            subs.append(m.group(1))
        elif url is None and URL_RE.match(clean):
            url = clean if clean.startswith("http") else "https://" + clean
        else:
            rest.append(tok)
    return url, " ".join(rest).strip(" -—:,"), subs


def _print_telemetry_summary(t_sum):
    print("\n" + "-" * 64)
    print("AI Telemetry Summary (local estimates; check dash.cloudflare.com for account totals):")
    print(f"  Gemini HTTP requests: {t_sum['gemini_requests']} | Cloudflare HTTP requests: {t_sum['cloudflare_requests']}")
    print(f"  Requests per stage: {t_sum['requests_per_stage']}")
    print(f"  Actual models used: {', '.join(t_sum['actual_models_used']) or 'none'}")
    print(f"  Tokens (in/out): {t_sum['total_input_tokens']} / {t_sum['total_output_tokens']}")
    print(
        f"  Estimated Cloudflare neurons: {t_sum['estimated_cloudflare_neurons']} | "
        f"Remaining local daily budget: {t_sum['remaining_local_cf_budget']}"
    )
    print(
        f"  Fell back to Cloudflare: {t_sum['fell_back_to_cloudflare']} | "
        f"Interrupted by quota: {t_sum['interrupted_by_quota']}"
    )
    print("-" * 64)


def run(text, max_posts, extra_subs, embed_model, page_file=None, interactive=True,
        startup_name=None, data_dir="data", pages=2, auto_pivot=True):
    reset_telemetry()
    url, audience, subs = parse_input(text)
    subs = subs + extra_subs
    if not url:
        print("No link found. Paste something like: https://example.com freelance designers who can't find clients")
        return
    if not audience:
        audience = input("Who is it for (plain words)? > ").strip()
    own_host = urlparse(url).netloc.lower().removeprefix("www.")
    sname = startup_slug(own_host, startup_name)

    page_text = get_page_text(url, page_file)
    print("\nBuilding & sharpening search plan...")
    plan = sharpen_plan(page_text, audience, make_plan(page_text, audience), max_rounds=2)
    plan = confirm_plan(page_text, audience, plan, interactive)

    arc = Archive()
    candidates = collect(arc, plan, own_host, subs, pages=pages)
    searched = list(plan.get("_searched", []))
    total_seen = plan.get("_seen", 0)
    seen_ids = set(plan.get("_seen_ids", set()))

    if not searched or not total_seen:
        print("\nNO POSTS RETRIEVED. This is NOT a 'no opportunities' result: the archive search failed or returned nothing.")
        if arc.errors:
            print("Errors seen:", "; ".join(sorted(arc.errors)))
        print("Check https://status.arctic-shift.photon-reddit.com and try again.")
        stats = {
            "searched": searched, "seen": total_seen, "candidates": len(candidates),
            "sensitive": 0, "shortlisted": 0, "passed": 0, "unverified": 0,
            "rejected": 0, "monitored": 0, "audit_unavailable": 0, "pivots": [],
            "unique_customers": 0, "unique_explicit_intent": 0, "unique_strong_inferred": 0,
        }
        t_sum = _TELEMETRY.summary(_CF_BUDGET)
        log_path, results_path = save_markdown_outputs(
            sname, url, audience, plan, stats, [], arc.errors, embed_model, data_dir, telemetry_summary=t_sum
        )
        _print_telemetry_summary(t_sum)
        print(f"Saved {log_path} and {results_path}")
        return

    res = screen_candidates(plan, audience, candidates, max_posts, embed_model)
    prospects = res["prospects"]
    n_sensitive = res["n_sensitive"]
    n_shortlisted = res["n_shortlisted"]
    n_passed = res["n_passed"]
    n_unverified = res["n_unverified"]
    n_rejected = res["n_rejected"]
    n_monitored = res["n_monitored"]
    n_audit_unavailable = res["n_audit_unavailable"]
    screening_failed = res["screening_failed"]
    agg_strats = Counter(res["strategy_counts"])

    total_candidates = len(candidates)
    pivots = []
    _, initial_unique, _, _ = deduplicate_opportunities(prospects)
    discovery_history = [{
        "angle": plan["specific_problem"],
        "subreddits": list(searched),
        "qualified_count": len(prospects),
        "new_unique": initial_unique,
        "strategy_counts": dict(res["strategy_counts"]),
    }]

    # Adaptive Discovery Loop: driven by coverage gaps and marginal yield (no fixed 5-prospect cutoff)
    current_plan = plan
    for round_idx in range(1, MAX_ADAPTIVE_ROUNDS + 1):
        _, unique_cust, _, _ = deduplicate_opportunities(prospects)
        if not auto_pivot or screening_failed or _CF_BUDGET.circuit_open:
            if screening_failed:
                print("\n  [agent] Stopping adaptive discovery because screening failed or hit quota limits.")
            break

        pivoted = pivot_plan(
            page_text, audience, current_plan, searched, unique_cust, discovery_history=discovery_history
        )
        if not pivoted:
            break
        pivots.append(f"Round {round_idx}: \"{pivoted['specific_problem']}\" across r/{', r/'.join(pivoted['subreddits'][:MAX_SUBS])}")
        p_candidates = collect(arc, pivoted, own_host, [], pages=pages, seen_ids=seen_ids, already_searched=searched)
        p_searched = pivoted.get("_searched", [])
        searched.extend(s for s in p_searched if s not in searched)
        total_seen += pivoted.get("_seen", 0)
        total_candidates += len(p_candidates)
        if not p_candidates:
            discovery_history.append({
                "angle": pivoted["specific_problem"],
                "subreddits": p_searched,
                "qualified_count": 0,
                "new_unique": 0,
                "strategy_counts": {},
            })
            break

        p_res = screen_candidates(
            pivoted, audience, p_candidates, max_posts, embed_model, label=f"adaptive-{round_idx}"
        )
        n_sensitive += p_res["n_sensitive"]
        n_shortlisted += p_res["n_shortlisted"]
        n_passed += p_res["n_passed"]
        n_unverified += p_res["n_unverified"]
        n_rejected += p_res["n_rejected"]
        n_monitored += p_res["n_monitored"]
        n_audit_unavailable += p_res["n_audit_unavailable"]
        agg_strats.update(p_res["strategy_counts"])

        existing_ids = {l["id"] for l in prospects}
        new_added = [l for l in p_res["prospects"] if l["id"] not in existing_ids]
        prev_unique = unique_cust
        prospects.extend(new_added)
        _, after_unique, _, _ = deduplicate_opportunities(prospects)
        new_unique_yield = max(0, after_unique - prev_unique)

        discovery_history.append({
            "angle": pivoted["specific_problem"],
            "subreddits": p_searched,
            "qualified_count": len(new_added),
            "new_unique": new_unique_yield,
            "strategy_counts": dict(p_res["strategy_counts"]),
        })
        current_plan = pivoted
        if p_res["screening_failed"] or not new_added or new_unique_yield == 0:
            break

    prospects, unique_customers, unique_explicit, unique_strong_inferred = deduplicate_opportunities(prospects)

    print("\n" + "=" * 64)
    print(f"Scanned {total_seen} recent posts in {len(searched)} subreddits ({', '.join('r/' + s for s in searched)})")
    print(f"  -> {total_candidates} valid posts  ({n_sensitive} skipped as sensitive)")
    print(f"  -> {n_shortlisted} multi-strategy candidates  -> {n_passed} pass-1 matches")
    tier, tier_reason = overall_demand_tier(
        prospects, total_seen, unique_customers, unique_explicit, unique_strong_inferred
    )
    print(
        f"  -> {len(prospects)} qualified discussions across {unique_customers} unique qualified prospects "
        f"({unique_explicit} explicit-intent, {unique_strong_inferred} strong-inferred; "
        f"{n_monitored} monitored; {n_rejected} rejected; {n_unverified} unverified quotes)"
    )
    print(f"  -> OPPORTUNITY TIER: {tier.upper()} — {tier_reason}")
    print("=" * 64)

    for l in prospects:
        date = datetime.fromtimestamp(l["created"], timezone.utc).strftime("%Y-%m-%d")
        print(
            f"\n[{l['score']:.2f}/10 | priority:{priority_tier(l['score'])} | conf:{l.get('confidence','med')} | "
            f"intent:{l.get('intent_classification')}] r/{l['subreddit']}  {date}  u/{l['author']}"
        )
        print(f"  {l['title']}")
        print(f"  why: {l.get('why_qualifies') or l.get('reason')}")
        print(f"  quote: \"{l.get('evidence')}\"")
        if l.get("outreach_angle"):
            print(f"  angle: {l['outreach_angle']}")
        print(f"  {l['url']}")

    stats = {
        "searched": searched,
        "seen": total_seen,
        "candidates": total_candidates,
        "sensitive": n_sensitive,
        "shortlisted": n_shortlisted,
        "passed": n_passed,
        "unverified": n_unverified,
        "rejected": n_rejected,
        "monitored": n_monitored,
        "audit_unavailable": n_audit_unavailable,
        "pivots": pivots,
        "strategy_counts": dict(agg_strats),
        "unique_customers": unique_customers,
        "unique_explicit_intent": unique_explicit,
        "unique_strong_inferred": unique_strong_inferred,
    }
    t_sum = _TELEMETRY.summary(_CF_BUDGET)
    log_path, results_path = save_markdown_outputs(
        sname, url, audience, plan, stats, prospects, arc.errors, embed_model, data_dir, telemetry_summary=t_sum
    )
    csv_path = Path(data_dir) / sname / "results.csv"
    csv_rows = [
        {
            **l,
            "rank": idx,
            "priority_tier": priority_tier(l["score"]),
            "overall_tier": tier,
            "date": datetime.fromtimestamp(l["created"], timezone.utc).strftime("%Y-%m-%d"),
            "sim": round(l.get("sim", 0.0), 4),
            "retrieval_strategies": "; ".join(l.get("retrieval_strategies") or []),
            "quote_validation_status": l.get("quote_validation_status", "verified"),
            "qualification_verification_status": l.get("qualification_verification_status", "not_run"),
            "source_retrieval_status": "retrieved_from_arctic_shift",
        }
        for idx, l in enumerate(prospects, 1)
    ]
    fieldnames = [
        "rank", "priority_tier", "overall_tier", "score", "sim", "date", "subreddit", "author",
        "intent", "intent_classification", "confidence", "opportunity_timing",
        "outreach_recommendation", "title", "evidence", "buyer_evidence", "problem_evidence",
        "intent_evidence", "evidence_establishes", "evidence_does_not_establish", "who",
        "problem_experienced", "why_qualifies", "capability_matched", "product_connection",
        "connection_type", "reason", "outreach_angle", "audit_reason", "url",
        "buyer_fit", "problem_relevance", "buying_intent", "solution_fit", "recency_score",
        "retrieval_strategies", "embedding_provider", "embedding_model",
        "author_post_count", "duplicate_flag",
        "quote_validation_status", "qualification_verification_status", "source_retrieval_status",
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        w.writerows(csv_rows)
    _print_telemetry_summary(t_sum)
    print(f"Saved {csv_path}, {results_path}, and {log_path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="*", help="link + audience in plain words")
    ap.add_argument("--max", type=int, default=DEFAULT_CANDIDATE_POOL,
                    help=f"max multi-strategy candidates to screen per pass (default {DEFAULT_CANDIDATE_POOL})")
    ap.add_argument("--pages", type=int, default=2, help="recent archive pages (100 posts/page) per subreddit (default 2)")
    ap.add_argument("--subs", default="", help="extra subreddits, comma separated")
    ap.add_argument("--page", default=None, help="text file with the page content (skips fetching)")
    ap.add_argument("--yes", action="store_true", help="skip the plan check")
    ap.add_argument("--name", default=None, help="startup folder name under data/ (defaults to domain name)")
    ap.add_argument("--data-dir", default=os.getenv("LEAD_FINDER_DATA_DIR", "data"),
                    help="base directory for log.md and results.md (default: data)")
    ap.add_argument("--brain", choices=["auto", "gemini", "cloudflare"], default="auto",
                    help="LLM brain to use (default: auto = Gemini if GEMINI_API_KEY is set, else Cloudflare)")
    ap.add_argument("--gemini-model", default=GEMINI_MODEL,
                    help=f"Gemini model when using Gemini brain (default: {GEMINI_MODEL})")
    ap.add_argument("--no-auto-pivot", action="store_true", help="disable adaptive second-pass discovery")
    args = ap.parse_args()
    active_embed = check_backends(args.brain, args.gemini_model)
    extra = [s.strip().replace("r/", "") for s in args.subs.split(",") if s.strip()]
    if args.text:
        run(" ".join(args.text), args.max, extra, active_embed, args.page, interactive=not args.yes,
            startup_name=args.name, data_dir=args.data_dir, pages=args.pages, auto_pivot=not args.no_auto_pivot)
        return
    while True:
        try:
            text = input("\nlink + audience (empty to quit) > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            break
        run(text, args.max, extra, active_embed, args.page, interactive=not args.yes,
            startup_name=args.name, data_dir=args.data_dir, pages=args.pages, auto_pivot=not args.no_auto_pivot)


if __name__ == "__main__":
    main()
