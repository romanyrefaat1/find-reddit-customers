#!/usr/bin/env python3
"""
lead_finder.py  (v7.3 - Real Subreddit Discovery + Gemini + Cloudflare Workers AI Fallback)
Paste a product link + who it's for. The agent:
1. loads GEMINI_API_KEY and CLOUDFLARE_* credentials from .env (if present) and reads the product site,
2. works out the SPECIFIC situation a buyer is in, generates realistic "dream buyer posts",
   and automatically critiques & sharpens its own plan if the problem is too broad,
3. validates LLM-suggested subreddits AND discovers real, high-member subreddits via
   Arctic Shift /subreddits/search so dead/hallucinated subreddits never waste a run,
4. pulls recent posts from the last 30 days (paginated without brittle keyword filters),
5. ranks posts by semantic similarity using Gemini (gemini-embedding-001) by default,
   resuming from the exact unembedded posts on fallback without re-embedding or mixing vector spaces,
6. judges top candidates in two passes:
   - Pass 1: batched (10 posts/request, 2 concurrent batches) with inclusive recall
     (gemini-3.5-flash-lite -> @cf/zai-org/glm-4.7-flash),
   - Pass 2: individual strict buyer verification (gemini-3.8-flash -> @cf/google/gemma-4-26b-a4b-it),
7. if fewer than 2 confirmed buyers are found (and screening did not fail), automatically pivots to fresh real subreddits,
8. saves a run log to data/<startup-name>/log.md and top results to data/<startup-name>/results.md.

Setup:
    python3 -m venv .venv && source .venv/bin/activate
    pip install requests
    # Put GEMINI_API_KEY=... and CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID in .env
    python agent.py
    python agent.py "https://x.com freelance designers who can't find clients r/freelance"
Flags: --brain auto|gemini|cloudflare   --gemini-model gemini-3.8-flash
       --subs a,b   --max 100   --pages 2   --page page.txt   --yes   --name startup   --data-dir data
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
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urlparse

from audit_trail import RunAuditTrail
from product_profile import (
    detect_competitors_in_text,
    generate_structured_queries,
    load_editable_competitors,
    normalize_competitor_database,
    normalize_product_profile,
    save_product_and_competitors,
)
from providers import (
    ObservableArcticClient,
    build_comment_candidates,
    google_bing_reddit_search,
    pullpush_global_search,
    select_threads_for_comments,
)
from qualification import (
    assign_priority_tier,
    enforce_author_signal_grounding,
    build_final_lead_record,
    build_pass1_prompt,
    build_pass2_prompt,
    compute_freshness,
    rank_qualified_leads,
)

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

# Pass 1 permanent batching & concurrency configuration
PASS1_BATCH_SIZE = 10
PASS1_CONCURRENCY = 2

ARCTIC = "https://arctic-shift.photon-reddit.com/api"
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
DAYS = 30
MIN_SCORE = 6
MIN_MEMBERS = 3000       # ignore tiny subreddits the model hallucinated
MAX_SUBS = 12
PULLPUSH = "https://api.pullpush.io/reddit/search/submission/"
PASS2_CONCURRENCY = 2
PASS2_RETRY_WAIT_SEC = 35.0
THIN_PAGE = 400          # fewer readable characters than this = ask the user to paste the page
GOOD_INTENTS = {"asking_for_help", "complaining", "comparing_tools"}
FIELDS = "id,title,selftext,subreddit,author,created_utc,score,num_comments,url"
SENSITIVE = re.compile(
    r"\b(cancer|chemo\w*|heart failure|diagnos\w+|terminal(ly)?|hospice|suicid\w+|self[- ]harm|"
    r"depress(ed|ion)|funeral|passed away|died|bereave\w*|grie(f|ving)|divorc\w+|bankrupt\w*|"
    r"evict\w+|homeless|abus(e|ed|ive)|assault\w*|rehab|addict\w*|overdose|miscarriage)\b", re.I)

ACTIVE_BRAIN = "gemini"
ACTIVE_GEMINI_MODEL = GEMINI_MODEL
_LLM_STATE_LOCK = threading.Lock()

_LIVE_LOGGER = None
_CURRENT_AUDIT = None


class LiveRunLogger:
    """Thread-safe incremental writer for data/<run>/log.md during the run."""

    def __init__(self, log_path: Path, run_id: str, url: str, audience: str) -> None:
        self.log_path = Path(log_path)
        self._lock = threading.Lock()
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        header = (
            f"# Lead Finder Log — {run_id}\n\n"
            f"## Live Run — {now_str}\n"
            f"- **URL:** {url}\n"
            f"- **Audience:** {audience}\n\n"
            f"### Live Progress\n"
        )
        with self._lock:
            with self.log_path.open("w", encoding="utf-8") as f:
                f.write(header)
                f.flush()

    def append(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        with self._lock:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(f"- `{ts}` {message}\n")
                f.flush()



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


_PAIR_COOLDOWN = {}   # (key_name, model_name) -> unix timestamp when usable again
_DEAD_MODELS = set()  # model names returning 404/unsupported


def _parse_retry_after(resp):
    """Extract wait seconds from a 429 response (Retry-After header, retryDelay, or message)."""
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
    est_out = max_tokens or (450 if task == "pass1" else 350)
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
    """
    Embeds `texts` batch by batch, returning (partial_vecs, err, wait_s).
    If batch N fails mid-run, `partial_vecs` preserves all vectors from batches 0..N-1!
    """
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
    """
    Attempts to embed `anchors + posts` on a single Gemini embedding model,
    resuming from the exact unembedded index across multiple Gemini keys or short cooldowns!
    Returns (model_used, anchor_vecs, embedded_posts_with_vecs, remaining_posts, last_err).
    """
    keys = _gemini_keys()
    if ACTIVE_BRAIN != "gemini" or not keys:
        return None, None, [], list(posts), "gemini_disabled"

    with _LLM_STATE_LOCK:
        dead = set(_DEAD_MODELS)
    models = [m for m in GEMINI_EMBED_MODELS if m not in dead]
    last_err = None

    for mname in models:
        # Track partial progress within THIS specific Gemini model's vector space
        anchor_vecs = None
        embedded_post_vecs = []
        cursor = 0  # number of posts already embedded in `mname`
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

        # If we have a short wait <= 60s on this model, wait once and resume from `cursor`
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

        # If this model embedded at least some posts (with anchors), preserve that partial partition!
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
    """Backward-compatible helper for flat text lists."""
    if not texts:
        return None
    keys = _gemini_keys()
    if ACTIVE_BRAIN == "gemini" and keys:
        with _LLM_STATE_LOCK:
            dead = set(_DEAD_MODELS)
        for mname in [m for m in GEMINI_EMBED_MODELS if m not in dead]:
            for key_name, api_key in keys:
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
    """Returns (text, problem). problem is None when the page was read properly."""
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
    raw_search_q = _as_list(plan.get("search_queries", []), r"[,;\n]+")
    search_queries = [q.strip() for q in dict.fromkeys(raw_search_q) if len(q.strip()) >= 4]

    raw_profile = plan.get("product_profile") if isinstance(plan.get("product_profile"), dict) else {}
    if not raw_profile:
        raw_profile = {
            "product_description": plan.get("product", ""),
            "core_capabilities": plan.get("core_capabilities") or [],
            "features": plan.get("features") or [],
            "problems_by_feature": plan.get("problems_by_feature") or {},
            "relevant_workflows": plan.get("relevant_workflows") or [],
            "ideal_customer_profiles": plan.get("ideal_customer_profiles") or [],
            "potential_buyer_roles": plan.get("potential_buyer_roles") or [plan.get("buyer", "")],
            "not_buyers": _as_list(plan.get("not_buyers", []))[:6],
        }
    profile = normalize_product_profile(raw_profile)
    if not profile["product_description"]:
        profile["product_description"] = str(plan.get("product", "")).strip()
    if not profile["not_buyers"]:
        profile["not_buyers"] = _as_list(plan.get("not_buyers", []))[:6]

    competitors = normalize_competitor_database(plan.get("competitors") or [], own_product_name=str(plan.get("product") or ""))
    generated = generate_structured_queries(profile, competitors)
    if not search_queries:
        if generated["all_queries"]:
            print("  [warning] Plan had 0 search_queries; using structured capability/competitor fallback queries.")
            search_queries = generated["all_queries"]

    return {
        "product": str(plan.get("product") or profile["product_description"]).strip(),
        "buyer": str(plan.get("buyer", "")).strip(),
        "specific_problem": str(plan.get("specific_problem", "")).strip(),
        "not_buyers": profile["not_buyers"],
        "generic": truthy(plan.get("generic")),
        "subreddits": [s for s in dict.fromkeys(subs) if s],
        "subreddit_queries": [q for q in dict.fromkeys(sub_queries) if len(q) >= 3][:6],
        "search_queries": search_queries[:14],
        "query_breakdown": generated,
        "example_posts": examples[:4],
        "product_profile": profile,
        "competitors": competitors,
        "_refinements": list(plan.get("_refinements") or []),
    }


def make_plan(page_text, audience, correction=""):
    system = "You build structured B2B/B2C product intelligence, competitor lists, and Reddit search plans. Reply with JSON only."
    fix = f"\nUSER CORRECTION (follow this): {correction}" if correction else ""
    user = f"""PRODUCT PAGE:
{page_text or '(none)'}

WHO IT'S FOR (user's words): {audience}{fix}

Return JSON with keys:
"product": concise product summary,
"buyer": primary buyer role + situation,
"specific_problem": core workflow pain this product solves,
"not_buyers": JSON array of 4 strings describing people who would NOT buy,
"generic": true only if the target problem is vague/unsearchable, otherwise false,
"product_profile": {{
  "product_description": "...",
  "core_capabilities": [
    {{"name": "...", "description": "...", "problems_solved": ["..."], "buyer_phrases": ["what a buyer actually types on Reddit"]}}
  ],
  "features": ["..."],
  "relevant_workflows": ["..."],
  "ideal_customer_profiles": ["..."],
  "potential_buyer_roles": ["..."]
}},
"competitors": [
  {{"name": "CompetitorName", "category": "direct"|"adjacent", "aliases": ["..."], "relevant_capabilities": ["..."]}}
],
"subreddits": JSON array of 12 real, active subreddit names (no "r/"). Never invent compound names,
"subreddit_queries": JSON array of 5 short 1-word terms to discover subreddits,
"search_queries": JSON array of 8-12 natural-language Reddit search queries covering product capabilities, buyer intent (e.g. "best <category> tools", "looking for <capability>"), and competitor alternatives (e.g. "alternatives to <competitor>", "<competitor> issues"),
"example_posts": JSON array of 4 realistic Reddit posts (title + 2-3 casual sentences) a real buyer would write."""
    plan = llm_json(system, user, num_predict=1400, task="plan")
    if not plan or not plan.get("subreddits") or not plan.get("specific_problem"):
        sys.exit("The model didn't return a usable plan. Try again or rephrase the audience.")
    return _normalize_plan(plan)


def sharpen_plan(page_text, audience, plan, max_rounds=2):
    """Agentic self-critique: narrow overly broad plans while preserving search_queries, profile, and competitors."""
    history = []
    for round_idx in range(1, max_rounds + 1):
        if not plan["generic"] and len(plan["example_posts"]) >= 3 and len(plan.get("search_queries", [])) >= 3:
            break
        print(f"  [agent] Plan needs sharpening/queries ('{plan['specific_problem'][:65]}...'). Round {round_idx}...")
        system = ("You are a sharp Reddit lead-gen strategist. Fix broad buyer problems into concrete triggers "
                  "and ensure rich natural-language search_queries exist. JSON only.")
        user = f"""PRODUCT PAGE:
{page_text or '(none)'}

AUDIENCE: {audience}

CURRENT PLAN:
- Product: {plan['product']}
- Buyer: {plan['buyer']}
- Specific situation: {plan['specific_problem']}
- Subreddits: {', '.join(plan['subreddits'])}
- Current search_queries: {plan.get('search_queries', [])}
- Known competitors: {[c['name'] for c in plan.get('competitors', [])]}

Rewrite/enrich the plan so it targets concrete high-intent buyer situations and includes 8-12 specific search_queries
(capability queries, buyer-intent queries, and competitor-alternative queries).
Return JSON with keys:
"product", "buyer", "specific_problem", "not_buyers", "generic", "subreddits", "subreddit_queries", "search_queries", "example_posts"."""
        refined = llm_json(system, user, num_predict=1100, task="critique")
        if not refined or not refined.get("subreddits") or not refined.get("specific_problem"):
            break
        # Preserve structured product_profile & competitors from initial plan if refined omits them
        refined.setdefault("product_profile", plan.get("product_profile"))
        refined.setdefault("competitors", plan.get("competitors"))
        if not refined.get("search_queries") and plan.get("search_queries"):
            refined["search_queries"] = plan["search_queries"]
        history.append(f"Round {round_idx}: \"{plan['specific_problem']}\" -> \"{refined['specific_problem']}\"")
        plan = _normalize_plan(refined)
    plan["_refinements"] = history
    if not plan.get("search_queries"):
        print("  [warning] Plan still has 0 search_queries after sharpening; synthesizing fallback queries.")
        plan["search_queries"] = generate_structured_queries(plan["product_profile"], plan["competitors"])["all_queries"]
    return plan


def pivot_plan(page_text, audience, plan, searched_subs, found_count):
    """Agentic second-pass pivot when the first search yields too few leads."""
    print(f"\n  [agent] Only {found_count} confirmed lead(s) found. Pivoting to fresh subreddits and a sharper angle...")
    system = ("You are an autonomous lead-finder agent. Your first Reddit search yielded too few buyers. "
              "Pivot to a different, sharper buyer angle and fresh REAL subreddits not yet searched. JSON only.")
    user = f"""PRODUCT PAGE:
{page_text or '(none)'}

AUDIENCE: {audience}
PREVIOUS ANGLE:
- Buyer: {plan['buyer']}
- Specific situation: {plan['specific_problem']}
- Already searched subreddits (DO NOT repeat these): {', '.join(searched_subs)}

Propose a DIFFERENT concrete buyer angle or competitor-alternative angle for this exact product, 12 NEW REAL
active subreddits (excluding already-searched ones), and 6 fresh search_queries.
Return JSON with keys:
"product", "buyer", "specific_problem", "not_buyers", "generic", "subreddits", "subreddit_queries", "search_queries", "example_posts"."""
    refined = llm_json(system, user, num_predict=1000, task="pivot")
    if not refined or not refined.get("subreddits") or not refined.get("specific_problem"):
        return None
    refined.setdefault("product_profile", plan.get("product_profile"))
    refined.setdefault("competitors", plan.get("competitors"))
    norm = _normalize_plan(refined)
    excluded = {s.lower() for s in searched_subs}
    norm["subreddits"] = [s for s in norm["subreddits"] if s.lower() not in excluded]
    if not norm["subreddits"] and not norm["subreddit_queries"]:
        return None
    return norm


def print_plan(plan):
    print(f"\nProduct:  {plan['product']}")
    print(f"Buyer:    {plan['buyer']}")
    print(f"Looking for people in this situation: \"{plan['specific_problem']}\"")
    print(f"Not counted: {'; '.join(plan['not_buyers'])}")
    print(f"Subreddits to try: {', '.join('r/' + s for s in plan['subreddits'])}")
    if plan.get("subreddit_queries"):
        print(f"Directory discovery terms: {', '.join(plan['subreddit_queries'])}")
    if plan.get("_refinements"):
        print(f"Auto-refined {len(plan['_refinements'])}x to sharpen targeting.")
    if plan["generic"]:
        print("\n  ! WARNING: this problem is still broad. Expect fewer high-precision leads.")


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
        self.s.headers["User-Agent"] = "lead-finder/0.7.3 (personal research script)"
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
        """Members, 0 if not in the archive, None if the lookup failed."""
        data = self._get("/subreddits/search", {"subreddit": name, "limit": 1}, tries=2)
        if data is None:
            return None
        items = data.get("data", []) if isinstance(data, dict) else data
        return (items[0].get("subscribers") or 1) if items else 0

    def search_subreddits(self, prefix, limit=15):
        """Discover real subreddits matching a prefix/term in Arctic Shift."""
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
        """Fetch recent posts from a subreddit without keyword filtering."""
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
    """Validate LLM-suggested subreddits and auto-discover real active ones if too few exist."""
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



REDDIT_POST_URL_RE = re.compile(
    r"https?://(?:www\.|old\.)?reddit\.com/r/([^/]+)/comments/([a-z0-9]+)", re.I
)


def _pullpush_search(queries, errors_set, limit_per_query=25):
    """Global Reddit submission search via PullPush with explicit error tracking."""
    cutoff = int(time.time() - DAYS * 86400)
    session = requests.Session()
    session.headers["User-Agent"] = "lead-finder/0.7.4 (personal research script)"
    items = []
    for q in queries:
        q = (q or "").strip()
        if not q:
            continue
        for attempt in range(3):
            try:
                r = session.get(
                    PULLPUSH,
                    params={"q": q, "after": cutoff, "size": limit_per_query, "sort": "desc"},
                    timeout=20,
                )
                if r.status_code in (429, 500, 502, 503, 504):
                    wait = min(30.0, 3.0 * (attempt + 1))
                    time.sleep(wait)
                    continue
                if r.status_code != 200:
                    errors_set.add(f"pullpush HTTP {r.status_code} ({q})")
                    break
                data = r.json().get("data", [])
                if isinstance(data, list):
                    for d in data:
                        d["_source"] = "pullpush"
                    items.extend(data)
                break
            except Exception as exc:
                if attempt == 2:
                    errors_set.add(f"pullpush error ({q}): {exc.__class__.__name__}")
                else:
                    time.sleep(2.0 * (attempt + 1))
    return items


def _google_bing_reddit_search(queries, arc, errors_set, limit_per_query=10):
    """
    Runs site:reddit.com/r/ queries on Bing (and Google fallback), extracts post IDs,
    and hydrates full post records via Arctic Shift /posts/ids.
    """
    session = requests.Session()
    session.headers["User-Agent"] = BROWSER_UA
    post_ids = []

    for q in queries:
        q = (q or "").strip()
        if not q:
            continue
        scoped = f"site:reddit.com/r/ {q}"
        found = []
        for engine_name, engine_url in [
            ("bing", "https://www.bing.com/search"),
            ("google", "https://www.google.com/search"),
        ]:
            for attempt in range(2):
                try:
                    r = session.get(
                        engine_url,
                        params={"q": scoped, "count": limit_per_query},
                        timeout=15,
                    )
                    if r.status_code in (429, 503):
                        time.sleep(4.0 * (attempt + 1))
                        continue
                    if r.status_code != 200:
                        errors_set.add(f"{engine_name} HTTP {r.status_code} ({q})")
                        break
                    matches = REDDIT_POST_URL_RE.findall(r.text)
                    if matches:
                        found = [pid for _sub, pid in matches[:limit_per_query]]
                    break
                except Exception as exc:
                    if attempt == 1:
                        errors_set.add(f"{engine_name} error ({q}): {exc.__class__.__name__}")
                    else:
                        time.sleep(2.0)
            if found:
                break
        post_ids.extend(found)

    unique_ids = list(dict.fromkeys(post_ids))
    if not unique_ids:
        return []

    hydrated = []
    for i in range(0, len(unique_ids), 50):
        chunk = unique_ids[i:i + 50]
        data = arc._get("/posts/ids", {"ids": ",".join(chunk)}, tries=2)
        items = data.get("data", []) if isinstance(data, dict) else (data or [])
        if isinstance(items, list):
            for d in items:
                d["_source"] = "google_bing"
            hydrated.extend(items)
    return hydrated


def collect(arc, plan, own_host, forced, pages=2, seen_ids=None, already_searched=None, fetch_comments=True):
    """Pull recent posts from Arctic Shift + PullPush + Google/Bing, then discover comments on prioritized threads."""
    cutoff = time.time() - DAYS * 86400
    posts, searched, seen = {}, [], set(seen_ids or set())
    newly_seen = set()
    raw_posts_all = []
    filtered_out_count = 0
    duplicate_count = 0
    provider_counts = {"arctic_shift": 0, "pullpush": 0, "google_bing": 0}

    def add(items, default_provider="arctic_shift"):
        nonlocal filtered_out_count, duplicate_count
        for d in items:
            raw_posts_all.append(d)
            pid = d.get("id")
            if not pid:
                continue
            prov = d.get("_provider", default_provider)
            provider_counts[prov] = provider_counts.get(prov, 0) + 1
            if pid in seen:
                duplicate_count += 1
                if _CURRENT_AUDIT:
                    _CURRENT_AUDIT.update_journey(
                        pid, source_type="post",
                        stage_updates={"fetched": True, "normalized": True},
                        rejection_reason="duplicate_post",
                    )
                continue
            body = d.get("selftext") or ""
            title = d.get("title") or ""
            if d.get("created_utc", 0) < cutoff or d.get("author") in (None, "[deleted]", "AutoModerator") or body in ("[removed]", "[deleted]"):
                filtered_out_count += 1
                if _CURRENT_AUDIT:
                    _CURRENT_AUDIT.update_journey(
                        pid, source_type="post",
                        stage_updates={"fetched": True, "normalized": True},
                        rejection_reason="stale_or_deleted_or_automod",
                    )
                continue
            if len(f"{title} {body}".strip()) < 25:
                filtered_out_count += 1
                if _CURRENT_AUDIT:
                    _CURRENT_AUDIT.update_journey(
                        pid, source_type="post",
                        stage_updates={"fetched": True, "normalized": True},
                        rejection_reason="post_too_short",
                    )
                continue
            text_l = f"{title} {body} {d.get('url', '')}".lower()
            if own_host and own_host in text_l:
                filtered_out_count += 1
                if _CURRENT_AUDIT:
                    _CURRENT_AUDIT.update_journey(
                        pid, source_type="post",
                        stage_updates={"fetched": True, "normalized": True},
                        rejection_reason="own_host_mention",
                    )
                continue
            norm = {
                "id": pid,
                "source_id": pid,
                "source_type": "post",
                "title": title,
                "body": body,
                "subreddit": d.get("subreddit", ""),
                "author": d.get("author", ""),
                "created": float(d.get("created_utc", 0) or 0),
                "num_comments": int(d.get("num_comments") or 0),
                "post_score": int(d.get("score") or 0),
                "sim": 0.0,
                "url": f"https://www.reddit.com/comments/{pid}/",
                "source_provider": prov,
            }
            posts[pid] = norm
            if _CURRENT_AUDIT:
                _CURRENT_AUDIT.update_journey(
                    pid, source_type="post",
                    stage_updates={"fetched": True, "normalized": True, "deduplicated": True},
                )

    print("\nChecking & discovering active subreddits in the archive...")
    targets = discover_subreddits(arc, plan, forced, already_searched=already_searched)
    for sub, members, _ in targets:
        label = f" ({members:,} members)" if members else ""
        fetched = arc.posts_paginated(sub, pages=pages)
        newly_seen.update(d.get("id") for d in fetched if d.get("id"))
        before = len(posts)
        add(fetched, default_provider="arctic_shift")
        seen.update(newly_seen)
        searched.append(sub)
        added = len(posts) - before
        print(f"  r/{sub}{label}: {added} posts collected")
        if _LIVE_LOGGER:
            _LIVE_LOGGER.append(f"Discovery `r/{sub}`: **{added}** valid posts ({len(fetched)} fetched)")

    global_queries = list(dict.fromkeys(
        (plan.get("search_queries") or []) + (plan.get("subreddit_queries") or [])
    ))[:8]
    if global_queries:
        print(f"\nRunning global Reddit search (PullPush + Google/Bing) for {len(global_queries)} queries...")
        pp_items = pullpush_global_search(global_queries, DAYS, arc.errors, audit=_CURRENT_AUDIT)
        newly_seen.update(d.get("id") for d in pp_items if d.get("id"))
        before_pp = len(posts)
        add(pp_items, default_provider="pullpush")
        seen.update(newly_seen)
        pp_added = len(posts) - before_pp
        print(f"  PullPush global: {pp_added} new posts ({len(pp_items)} raw)")
        if _LIVE_LOGGER:
            _LIVE_LOGGER.append(f"Discovery `PullPush global`: **{pp_added}** new posts ({len(pp_items)} raw)")

        gb_items = google_bing_reddit_search(global_queries, arc, arc.errors, audit=_CURRENT_AUDIT)
        newly_seen.update(d.get("id") for d in gb_items if d.get("id"))
        before_gb = len(posts)
        add(gb_items, default_provider="google_bing")
        seen.update(newly_seen)
        gb_added = len(posts) - before_gb
        print(f"  Google/Bing Reddit search: {gb_added} new posts ({len(gb_items)} hydrated)")
        if _LIVE_LOGGER:
            _LIVE_LOGGER.append(f"Discovery `Google/Bing`: **{gb_added}** new posts ({len(gb_items)} hydrated)")

    post_list = list(posts.values())
    raw_comments, comment_list = [], []
    if fetch_comments and post_list:
        comp_db = plan.get("competitors") or []
        threads = select_threads_for_comments(post_list, comp_db, max_threads=30)
        if threads:
            print(f"\nRetrieving comments from {len(threads)} prioritized discussion threads...")
            raw_comments, comment_list = build_comment_candidates(
                arc, threads, own_host=own_host, audit=_CURRENT_AUDIT, pages_per_thread=1
            )
            print(f"  Comments collected: {len(comment_list)} valid ({len(raw_comments)} raw)")
            if _LIVE_LOGGER:
                _LIVE_LOGGER.append(f"Discovery `Comments`: **{len(comment_list)}** valid comments from {len(threads)} threads")

    if _CURRENT_AUDIT:
        _CURRENT_AUDIT.append_jsonl_many("retrieval/raw_posts.jsonl", raw_posts_all)
        _CURRENT_AUDIT.append_jsonl_many("retrieval/fetched_posts.jsonl", raw_posts_all)
        _CURRENT_AUDIT.append_jsonl_many("processing/normalized_posts.jsonl", post_list)
        _CURRENT_AUDIT.append_jsonl_many("retrieval/raw_comments.jsonl", raw_comments)
        _CURRENT_AUDIT.append_jsonl_many("retrieval/fetched_comments.jsonl", raw_comments)
        _CURRENT_AUDIT.append_jsonl_many("processing/normalized_comments.jsonl", comment_list)
        combined = post_list + comment_list
        _CURRENT_AUDIT.append_jsonl_many("processing/deduplicated_records.jsonl", combined)
        _CURRENT_AUDIT.log_event("retrieval_completed", {
            "posts_fetched": len(raw_posts_all),
            "posts_valid": len(post_list),
            "comments_fetched": len(raw_comments),
            "comments_valid": len(comment_list),
            "duplicates": duplicate_count,
            "filtered_out": filtered_out_count,
        })

    plan["_searched"], plan["_seen"] = searched, len(newly_seen)
    plan["_seen_ids"] = seen
    plan["_retrieval_stats"] = {
        "posts_fetched": len(raw_posts_all),
        "comments_fetched": len(raw_comments),
        "duplicates": duplicate_count,
        "filtered_out": filtered_out_count,
        "provider_counts": provider_counts,
    }
    return post_list + comment_list


# --------------------------------------------------- semantic & judging ----
def profile_block(plan, audience):
    return (f"PRODUCT: {plan['product']}\nBUYER: {plan['buyer']}\n"
            f"SPECIFIC SITUATION: {plan['specific_problem']}\n"
            f"NOT BUYERS: {'; '.join(plan['not_buyers'])}\nAUDIENCE (user's words): {audience}")


def _score_partition(anchor_vecs, post_vec_pairs):
    """Score and rank posts strictly within a single consistent embedding model space."""
    if not anchor_vecs or not post_vec_pairs:
        return []
    dims = {len(v) for v in anchor_vecs} | {len(pv) for _, pv in post_vec_pairs}
    if len(dims) != 1:
        return []
    scored = []
    for p, pv in post_vec_pairs:
        p["sim"] = max(cosine_sim(pv, av) for av in anchor_vecs)
        scored.append(p)
    scored.sort(key=lambda p: (-p["sim"], -p["created"]))
    return scored


def rank_semantic(plan, posts, embed_model, max_posts):
    """
    Rank posts by semantic similarity without ever mixing incompatible vector spaces:
    1. Try Gemini embeddings (resuming across keys/short waits on the same model).
    2. If Gemini stops mid-run, keep Partition A (Gemini-ranked) and embed ONLY the remaining
       unembedded posts + anchors on Cloudflare (Partition B).
    3. Merge Partition A and Partition B proportionally to their sizes (percentile-equivalent),
       preserving Partition A even if Cloudflare fails/hits budget on Partition B!
    """
    if not posts:
        return []
    anchors = [plan["specific_problem"]] + plan.get("example_posts", [])
    active_emb_label = (
        f"{GEMINI_EMBED_MODEL} (fallback: {CF_MODEL_EMBED})"
        if ACTIVE_BRAIN == "gemini"
        else CF_MODEL_EMBED
    )
    print(f"\nEmbedding {len(posts)} posts + {len(anchors)} intent anchors with {active_emb_label} ...")

    partitions = []  # list of ranked post lists, each ranked inside its own model space
    remaining_posts = list(posts)

    if ACTIVE_BRAIN == "gemini" and _gemini_keys():
        gem_model, gem_anchors, gem_pairs, remaining_posts, gem_err = _gemini_embed_partition(
            anchors, remaining_posts, batch_size=50
        )
        if gem_anchors and gem_pairs:
            part_a = _score_partition(gem_anchors, gem_pairs)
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
            part_b = _score_partition(cf_anchor_vecs, cf_pairs)
            if part_b:
                partitions.append(part_b)

    if not partitions:
        print("  [error] Embedding failed across both Gemini and Cloudflare. Stopping embedding-dependent screening.")
        return None

    if len(partitions) == 1:
        ranked = partitions[0][:max_posts] if max_posts else partitions[0]
    else:
        total_embedded = sum(len(part) for part in partitions)
        ranked = []
        seen_ids = set()
        remaining_slots = max_posts or total_embedded
        for idx, part in enumerate(partitions):
            if idx == len(partitions) - 1:
                take = remaining_slots
            else:
                take = max(1, min(len(part), round((max_posts or total_embedded) * len(part) / total_embedded)))
                remaining_slots -= take
            for p in part[:take]:
                if p["id"] not in seen_ids:
                    seen_ids.add(p["id"])
                    ranked.append(p)
        if len(ranked) < (max_posts or total_embedded):
            for part in partitions:
                for p in part:
                    if len(ranked) >= (max_posts or total_embedded):
                        break
                    if p["id"] not in seen_ids:
                        seen_ids.add(p["id"])
                        ranked.append(p)

    if _CURRENT_AUDIT:
        _CURRENT_AUDIT.write_json("embeddings/embedding_manifest.json", {
            "total_candidates": len(posts),
            "partitions": [{"partition": idx, "count": len(part)} for idx, part in enumerate(partitions)],
        })
        _CURRENT_AUDIT.write_json("embeddings/ranking_partitions.json", {
            f"partition_{idx}": [p["id"] for p in part] for idx, part in enumerate(partitions)
        })
        _CURRENT_AUDIT.append_jsonl_many("embeddings/semantic_rankings.jsonl", [
            {"rank": i + 1, "id": p["id"], "source_type": p.get("source_type", "post"), "sim": round(float(p.get("sim", 0.0)), 4)}
            for i, p in enumerate(ranked)
        ])
    return ranked


def _parse_pass1_batch_response(out, expected_ids):
    """Validate batch Pass 1 JSON: requires exact 1:1 mapping for every expected post ID."""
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
    profile = plan.get("product_profile") or normalize_product_profile({"product": plan.get("product", "")})
    comp_db = plan.get("competitors") or []
    system, user = build_pass1_prompt(profile, comp_db, audience, batch)
    expected = [str(p["id"]) for p in batch]
    out = llm_json(system, user, num_predict=1400, task="pass1")
    parsed = _parse_pass1_batch_response(out, expected)
    if _CURRENT_AUDIT:
        _CURRENT_AUDIT.log_model_usage(
            stage="pass1",
            provider=ACTIVE_BRAIN,
            model=ACTIVE_GEMINI_MODEL if ACTIVE_BRAIN == "gemini" else CF_MODEL_PASS1,
            record_id=",".join(expected[:5]),
            prompt_preview=user[:400],
            raw_response=out,
            parsed_ok=(parsed is not None),
            parse_error="" if parsed is not None else "invalid_or_missing_batch_json",
            outcome="ok" if parsed is not None else "failed",
        )
    return parsed


def stage1_batch_with_recovery(plan, audience, batch):
    """Run Pass 1 batch with automatic bisection on truncation/parse failure."""
    decisions = _call_pass1_batch(plan, audience, batch)
    if decisions is not None:
        return decisions, False

    if len(batch) > 1:
        mid = len(batch) // 2
        d_left, f_left = stage1_batch_with_recovery(plan, audience, batch[:mid])
        d_right, f_right = stage1_batch_with_recovery(plan, audience, batch[mid:])
        merged = {}
        merged.update(d_left)
        merged.update(d_right)
        return merged, (f_left or f_right)

    pid = str(batch[0]["id"])
    print(f"\n  [warning] Pass 1 failed for post {pid} even after single-item recovery.")
    return {pid: False}, True


def stage2(plan, audience, post):
    profile = plan.get("product_profile") or normalize_product_profile({"product": plan.get("product", "")})
    comp_db = plan.get("competitors") or []
    system, user = build_pass2_prompt(profile, comp_db, audience, post)
    out = llm_json(system, user, num_predict=550, task="pass2")
    if _CURRENT_AUDIT:
        _CURRENT_AUDIT.log_model_usage(
            stage="pass2",
            provider=ACTIVE_BRAIN,
            model=ACTIVE_GEMINI_MODEL if ACTIVE_BRAIN == "gemini" else CF_MODEL_PASS2,
            record_id=str(post["id"]),
            prompt_preview=user[:400],
            raw_response=out,
            parsed_ok=isinstance(out, dict),
            parse_error="" if isinstance(out, dict) else "empty_or_malformed_json",
            outcome="ok" if isinstance(out, dict) else "unavailable",
        )
    if not isinstance(out, dict):
        return None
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
    """
    Verify quoted evidence comes from the candidate's OWN text (never parent post text for comments).
    Accepts exact >=4-word contiguous match in title or body.
    """
    raw_ev = (evidence or "").strip().strip('"').strip("'")
    if not raw_ev:
        return False

    norm_ev = _normalize_quote_text(raw_ev)
    ev_tokens = _tokens(raw_ev)
    if len(ev_tokens) < 4:
        return False

    ev_tokens_str = " ".join(ev_tokens)
    fields = (post.get("body", ""),) if post.get("source_type") == "comment" else (post.get("title", ""), post.get("body", ""))
    for field in fields:
        if norm_ev and norm_ev in _normalize_quote_text(field):
            return True
        if ev_tokens_str and ev_tokens_str in " ".join(_tokens(field)):
            return True
    return False


def screen_candidates(plan, audience, candidates, max_posts, embed_model, label="", pass1_limit=None):
    """
    Phase 4 & 7:
    - Embeddings compute relevance signals across ALL candidates without a top-100 hard cutoff.
    - All eligible, deduplicated posts & comments go through cheap Pass 1 qualification.
    - Pass 2 extracts structured buying signals and deterministic P1/P2/P3 priority tiers.
    """
    safe = []
    n_sensitive = 0
    for p in candidates:
        if SENSITIVE.search(p.get("title", "") + " " + p.get("body", "")[:1500]):
            n_sensitive += 1
            if _CURRENT_AUDIT:
                _CURRENT_AUDIT.update_journey(
                    p["id"], source_type=p.get("source_type", "post"),
                    rejection_reason="sensitive_content_excluded",
                )
        else:
            safe.append(p)

    # Run dual-partition embeddings as relevance signals across ALL eligible candidates (no top-100 gate!)
    ranked_all = rank_semantic(plan, safe, embed_model, max_posts=len(safe))
    if ranked_all is None:
        # Preserve all eligible candidates for Pass 1 even if embedding providers failed
        ranked_all = list(safe)
    else:
        for p in ranked_all:
            if _CURRENT_AUDIT:
                _CURRENT_AUDIT.update_journey(p["id"], source_type=p.get("source_type", "post"), stage_updates={"embedded": True})

    # Optional explicit budget cap (never silent!)
    eligible = ranked_all
    if pass1_limit and pass1_limit > 0 and len(ranked_all) > pass1_limit:
        eligible = ranked_all[:pass1_limit]
        for excluded in ranked_all[pass1_limit:]:
            if _CURRENT_AUDIT:
                _CURRENT_AUDIT.update_journey(
                    excluded["id"], source_type=excluded.get("source_type", "post"),
                    rejection_reason="pass1_budget_cap",
                )

    if _CURRENT_AUDIT:
        _CURRENT_AUDIT.append_jsonl_many("processing/candidate_records.jsonl", eligible)
        _CURRENT_AUDIT.append_jsonl_many("qualification/pass1_input.jsonl", [
            {"id": c["id"], "source_type": c.get("source_type", "post"), "sim": c.get("sim", 0.0), "title": c.get("title", "")}
            for c in eligible
        ])

    batches = [
        eligible[i:i + PASS1_BATCH_SIZE]
        for i in range(0, len(eligible), PASS1_BATCH_SIZE)
    ]
    tag = f" ({label})" if label else ""
    p1_label = "gemini-3.5-flash-lite" if ACTIVE_BRAIN == "gemini" else CF_MODEL_PASS1
    print(
        f"\nPass 1{tag}: screening ALL {len(eligible)} eligible candidates in {len(batches)} batch(es) "
        f"({PASS1_BATCH_SIZE}/batch, concurrency={PASS1_CONCURRENCY}, primary: {p1_label}) ..."
    )
    if _CURRENT_AUDIT:
        _CURRENT_AUDIT.log_event("pass1_started", {"eligible_count": len(eligible), "batches": len(batches)})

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

    passed = []
    for p in eligible:
        ok = decisions.get(str(p["id"])) is True
        if _CURRENT_AUDIT:
            _CURRENT_AUDIT.update_journey(
                p["id"], source_type=p.get("source_type", "post"),
                stage_updates={"pass1_evaluated": True, "pass1_accepted": ok},
                rejection_reason=None if ok else "pass1_no_buying_signal",
            )
            _CURRENT_AUDIT.append_jsonl("qualification/pass1_output.jsonl", {"id": p["id"], "accepted": ok})
            _CURRENT_AUDIT.append_all_log("pass1_decision", {"id": p["id"], "accepted": ok})
            if not ok:
                _CURRENT_AUDIT.append_jsonl("qualification/pass1_rejections.jsonl", {"id": p["id"], "reason": "pass1_no_buying_signal"})
        if ok:
            passed.append(p)

    print(f"\n  {len(passed)}/{len(eligible)} showed potential buying signals")
    if _LIVE_LOGGER:
        _LIVE_LOGGER.append(f"Pass 1{tag} complete: **{len(passed)}/{len(eligible)}** passed to Pass 2")
    if _CURRENT_AUDIT:
        _CURRENT_AUDIT.log_event("pass1_completed", {"evaluated": len(eligible), "accepted": len(passed)})
        _CURRENT_AUDIT.append_jsonl_many("qualification/pass2_input.jsonl", [
            {"id": c["id"], "source_type": c.get("source_type", "post"), "title": c.get("title", "")}
            for c in passed
        ])

    p2_label = ACTIVE_GEMINI_MODEL if ACTIVE_BRAIN == "gemini" else CF_MODEL_PASS2
    print(f"Pass 2{tag}: structured buying-signal extraction on {len(passed)} candidates (primary: {p2_label}) ...")
    if _CURRENT_AUDIT:
        _CURRENT_AUDIT.log_event("pass2_started", {"count": len(passed)})

    leads, n_unverified, unavailable = [], 0, []
    comp_db = plan.get("competitors") or []

    def _evaluate_verdict(post_obj, verdict):
        nonlocal n_unverified
        if truthy(verdict.get("sensitive")):
            if _CURRENT_AUDIT:
                _CURRENT_AUDIT.update_journey(post_obj["id"], source_type=post_obj.get("source_type", "post"), stage_updates={"pass2_evaluated": True, "pass2_accepted": False}, rejection_reason="sensitive_in_pass2")
                _CURRENT_AUDIT.append_jsonl("qualification/pass2_rejections.jsonl", {"id": post_obj["id"], "reason": "sensitive_in_pass2"})
            return

        # Enforce author-level attribution & self-brand exclusion before tiering
        verdict = enforce_author_signal_grounding(
            post_obj, verdict, comp_db,
            own_product_name=plan.get("product", ""),
        )
        # Deterministic competitor fallback detection strictly on author's own text
        if not verdict.get("competitor_name"):
            author_own_text = post_obj.get("body", "") if post_obj.get("source_type") == "comment" else f"{post_obj.get('title', '')} {post_obj.get('body', '')}"
            found_comps = detect_competitors_in_text(author_own_text, comp_db)
            if found_comps:
                verdict["competitor_name"] = found_comps[0]["name"]
                verdict["competitor_usage"] = True

        tier, signals_detected, rule_reason = assign_priority_tier(verdict)
        if _CURRENT_AUDIT:
            _CURRENT_AUDIT.append_jsonl("ranking/extracted_signals.jsonl", {"id": post_obj["id"], "signals": verdict})
            _CURRENT_AUDIT.append_all_log("pass2_extracted_signals", {"id": post_obj["id"], "signals": verdict})
            _CURRENT_AUDIT.append_jsonl("ranking/priority_assignments.jsonl", {"id": post_obj["id"], "priority_tier": tier, "signals_detected": signals_detected, "rule_reason": rule_reason})

        if tier == "Rejected":
            rej = verdict.get("rejection_reason") or rule_reason
            if _CURRENT_AUDIT:
                _CURRENT_AUDIT.update_journey(post_obj["id"], source_type=post_obj.get("source_type", "post"), stage_updates={"pass2_evaluated": True, "pass2_accepted": False}, rejection_reason=rej)
                _CURRENT_AUDIT.append_jsonl("qualification/pass2_rejections.jsonl", {"id": post_obj["id"], "reason": rej})
            return

        ev_valid = evidence_ok(verdict.get("evidence"), post_obj)
        if not ev_valid:
            n_unverified += 1
            if _CURRENT_AUDIT:
                _CURRENT_AUDIT.update_journey(post_obj["id"], source_type=post_obj.get("source_type", "post"), stage_updates={"pass2_evaluated": True, "pass2_accepted": False}, rejection_reason="unverified_quote")
                _CURRENT_AUDIT.append_jsonl("qualification/pass2_rejections.jsonl", {"id": post_obj["id"], "reason": "unverified_quote", "evidence": verdict.get("evidence", "")})
            return

        freshness = compute_freshness(post_obj.get("created", 0))
        lead_rec = build_final_lead_record(
            post_obj, verdict, tier, signals_detected, freshness, validation_status="verified_verbatim"
        )
        leads.append(lead_rec)
        if _CURRENT_AUDIT:
            _CURRENT_AUDIT.update_journey(post_obj["id"], source_type=post_obj.get("source_type", "post"), stage_updates={"pass2_evaluated": True, "pass2_accepted": True, "final_lead": True}, priority_tier=tier)
            _CURRENT_AUDIT.append_jsonl("qualification/pass2_output.jsonl", lead_rec)
            _CURRENT_AUDIT.append_jsonl("ranking/freshness_rankings.jsonl", {"id": post_obj["id"], **freshness, "priority_tier": tier})

    for i, p in enumerate(passed, 1):
        print(f"\r  {i}/{len(passed)}", end="", flush=True)
        if i > 1:
            time.sleep(0.35)
        v = stage2(plan, audience, p)
        if v is None:
            if _CF_BUDGET.circuit_open:
                print("\n  [warning] Pass 2 stopped early due to Cloudflare quota/budget limit; preserving confirmed leads.")
                if _LIVE_LOGGER:
                    _LIVE_LOGGER.append(f"Pass 2{tag} stopped at {i}/{len(passed)}: Cloudflare budget circuit open.")
                screening_failed = True
                break
            unavailable.append(p)
            continue
        _evaluate_verdict(p, v)

    if unavailable and not _CF_BUDGET.circuit_open:
        print(f"\n  [retry] Waiting {PASS2_RETRY_WAIT_SEC:.0f}s before retrying {len(unavailable)} Pass 2 provider_unavailable candidates...")
        if _LIVE_LOGGER:
            _LIVE_LOGGER.append(f"Pass 2{tag}: waiting **{PASS2_RETRY_WAIT_SEC:.0f}s** to retry **{len(unavailable)}** `provider_unavailable` candidates")
        time.sleep(PASS2_RETRY_WAIT_SEC)
        still_unavailable = 0
        for j, p in enumerate(unavailable, 1):
            if _CF_BUDGET.circuit_open:
                still_unavailable += len(unavailable) - j + 1
                screening_failed = True
                break
            if j > 1:
                time.sleep(0.5)
            v = stage2(plan, audience, p)
            if v is None:
                still_unavailable += 1
                if _CURRENT_AUDIT:
                    _CURRENT_AUDIT.update_journey(p["id"], source_type=p.get("source_type", "post"), stage_updates={"pass2_evaluated": True, "pass2_accepted": False}, rejection_reason="pass2_provider_unavailable")
                continue
            _evaluate_verdict(p, v)
        recovered = len(unavailable) - still_unavailable
        print(f"  [retry] Recovered {recovered}/{len(unavailable)} Pass 2 candidates.")
        if _LIVE_LOGGER:
            _LIVE_LOGGER.append(f"Pass 2{tag} retry complete: recovered **{recovered}/{len(unavailable)}**")

    leads = rank_qualified_leads(leads)
    if _CURRENT_AUDIT:
        _CURRENT_AUDIT.append_jsonl_many("ranking/final_rankings.jsonl", leads)
        _CURRENT_AUDIT.log_event("pass2_completed", {"evaluated": len(passed), "qualified": len(leads), "unverified": n_unverified})
    print()
    return leads, n_sensitive, len(eligible), len(passed), n_unverified, screening_failed


# ---------------------------------------------------------- markdown I/O ---
def startup_slug(own_host, custom_name=None):
    raw = custom_name or (own_host.rsplit(".", 1)[0] if "." in own_host else own_host)
    slug = re.sub(r"[^a-z0-9_-]+", "-", raw.lower()).strip("-")
    return slug or "startup"


def lead_tier(score):
    if score >= 9:
        return "high"
    if score >= 7:
        return "medium"
    return "low"


def overall_demand_tier(leads, seen_count=0):
    """Honest end-of-run assessment based strictly on P1/P2 buyers (never low-priority/adjacent noise)."""
    qualified = [l for l in (leads or []) if l.get("priority_tier") in ("P1", "P2") or l.get("score", 0) >= 7]
    n = len(qualified)
    if n == 0:
        return "none", "0 high/medium-priority (P1/P2) buyers found in the scanned subreddits."
    p1_cnt = sum(1 for l in qualified if l.get("priority_tier") == "P1" or l.get("score", 0) >= 9)
    if p1_cnt >= 3 or n >= 8:
        return "high", f"{n} P1/P2 buyers ({p1_cnt} P1 strong buyers) — strong active Reddit demand."
    if p1_cnt >= 1 or n >= 3:
        return "medium", f"{n} P1/P2 buyers ({p1_cnt} P1 strong buyers) — real but moderate Reddit demand."
    return "low", f"Only {n} P1/P2 buyer(s) across {seen_count} scanned posts — sparse Reddit demand for this angle."


def _format_lead_md(lead, rank=None):
    date = datetime.fromtimestamp(lead["created"], timezone.utc).strftime("%Y-%m-%d")
    prefix = f"#{rank} — " if rank is not None else ""
    tier = lead_tier(lead["score"]).upper()
    sim_txt = f" | **Semantic Sim:** {lead['sim']:.3f}" if lead.get("sim") else ""
    lines = [
        f"### {prefix}[{lead['score']}/10 | {tier}] {lead['title']}",
        f"- **Subreddit:** r/{lead['subreddit']} | **Date:** {date} | **Author:** u/{lead['author']} | **Intent:** `{lead.get('intent', '')}`{sim_txt}",
        f"- **Who:** {lead.get('who', '')}",
        f"- **Reason:** {lead.get('reason', '')}",
        f"- **Evidence:** \"{lead.get('evidence', '')}\"",
    ]
    if lead.get("outreach_angle"):
        lines.append(f"- **Outreach Angle:** {lead['outreach_angle']}")
    lines.extend([
        f"- **Link:** {lead['url']}",
        "",
    ])
    return "\n".join(lines)


def save_markdown_outputs(
    startup_name, url, audience, plan, stats, leads, errors, embed_model, data_dir="data", telemetry_summary=None
):
    out_dir = Path(data_dir) / startup_name
    out_dir.mkdir(parents=True, exist_ok=True)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    top_two = leads[:2]
    t_sum = telemetry_summary or _TELEMETRY.summary(_CF_BUDGET)
    models_label = ", ".join(t_sum["actual_models_used"]) or (
        ACTIVE_GEMINI_MODEL if ACTIVE_BRAIN == "gemini" else CF_MODEL_PASS2
    )

    log_path = out_dir / "log.md"
    log_lines = [""]
    if not log_path.exists():
        log_lines = [f"# Lead Finder Log — {startup_name}\n"]
    tier, tier_reason = overall_demand_tier(leads, stats.get("seen", 0))
    log_lines.extend([
        f"## Run — {now_str}",
        f"- **Lead Tier:** `{tier.upper()}` — {tier_reason}",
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
        f"({stats['sensitive']} sensitive skipped) -> {stats['shortlisted']} semantic top matches -> "
        f"{stats['passed']} pass-1 matches -> {len(leads)} confirmed buyers "
        f"({stats['unverified']} dropped for unverified quotes)",
    ])
    if plan.get("_refinements"):
        log_lines.append(f"- **Auto-Refinements:** {' | '.join(plan['_refinements'])}")
    if stats.get("pivots"):
        log_lines.append(f"- **Agentic Pivots:** {' | '.join(stats['pivots'])}")
    if errors:
        log_lines.append(f"- **Archive Errors:** {'; '.join(sorted(errors))}")
    log_lines.append("")
    log_lines.append("### Top 2 Highest Potential Results")
    if top_two:
        for idx, lead in enumerate(top_two, 1):
            log_lines.append(_format_lead_md(lead, rank=idx))
    else:
        log_lines.append("_No confirmed leads found in this run._\n")
    log_lines.append("---\n")

    with open(log_path, "a", encoding="utf-8") as f:
        f.write("\n".join(log_lines))

    results_path = out_dir / "results.md"
    res_lines = [
        f"# Lead Finder Results — {startup_name}",
        f"- **Lead Tier:** `{tier.upper()}` — {tier_reason}",
        f"- **Updated:** {now_str}",
        f"- **URL:** {url}",
        f"- **Specific Situation:** \"{plan.get('specific_problem', '')}\"",
        f"- **Confirmed Buyers:** {len(leads)}",
        "",
        "## Two Highest Potential Results",
        "",
    ]
    if top_two:
        for idx, lead in enumerate(top_two, 1):
            res_lines.append(_format_lead_md(lead, rank=idx))
    else:
        res_lines.append("_No explicit demand found in the last 30 days in the searched subreddits._\n")

    if len(leads) > 2:
        res_lines.extend(["## Additional Confirmed Leads", ""])
        for idx, lead in enumerate(leads[2:], 3):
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
    global _LIVE_LOGGER
    own_host = urlparse(url).netloc.lower().removeprefix("www.")
    sname = startup_slug(own_host, startup_name)
    _LIVE_LOGGER = LiveRunLogger(Path(data_dir) / sname / "log.md", sname, url, audience)
    _LIVE_LOGGER.append("Reading target website...")

    page_text = get_page_text(url, page_file)
    _LIVE_LOGGER.append("Building & sharpening search plan...")
    print("\nBuilding & sharpening search plan...")
    plan = sharpen_plan(page_text, audience, make_plan(page_text, audience), max_rounds=2)
    plan = confirm_plan(page_text, audience, plan, interactive)
    _LIVE_LOGGER.append(f"Search plan ready: **{len(plan.get('subreddits', []))}** subreddits, **{len(plan.get('search_queries', []))}** queries")

    global _CURRENT_AUDIT
    run_out_dir = Path(data_dir) / sname
    _CURRENT_AUDIT = RunAuditTrail(Path(data_dir), sname, url=url, audience=audience, all_log_mirror=run_out_dir / "all.log", exact_run_dir=run_out_dir)
    _CURRENT_AUDIT.write_json("planning/product_profile.json", plan.get("product_profile", {}))
    _CURRENT_AUDIT.write_json("planning/competitor_database.json", plan.get("competitors", []))
    _CURRENT_AUDIT.write_json("planning/search_plan.json", {k: v for k, v in plan.items() if not k.startswith("_")})
    _CURRENT_AUDIT.write_json("planning/generated_queries.json", {
        "search_queries": plan.get("search_queries", []),
        "subreddit_queries": plan.get("subreddit_queries", []),
        "query_breakdown": plan.get("query_breakdown", {}),
    })
    _CURRENT_AUDIT.log_event("plan_generated", {"subreddits": len(plan.get("subreddits", [])), "search_queries": len(plan.get("search_queries", []))})
    arc = ObservableArcticClient(audit=_CURRENT_AUDIT, lookback_days=DAYS, min_members=MIN_MEMBERS)
    candidates = collect(arc, plan, own_host, subs, pages=pages)
    searched = list(plan.get("_searched", []))
    total_seen = plan.get("_seen", 0)
    seen_ids = set(plan.get("_seen_ids", set()))

    if not searched or not total_seen:
        print("\nNO POSTS RETRIEVED. This is NOT a 'no leads' result: the archive search failed or returned nothing.")
        if arc.errors:
            print("Errors seen:", "; ".join(sorted(arc.errors)))
        print("Check https://status.arctic-shift.photon-reddit.com and try again.")
        stats = {"searched": searched, "seen": total_seen, "candidates": len(candidates),
                 "sensitive": 0, "shortlisted": 0, "passed": 0, "unverified": 0, "pivots": []}
        t_sum = _TELEMETRY.summary(_CF_BUDGET)
        log_path, results_path = save_markdown_outputs(
            sname, url, audience, plan, stats, [], arc.errors, embed_model, data_dir, telemetry_summary=t_sum
        )
        _print_telemetry_summary(t_sum)
        print(f"Saved {log_path} and {results_path}")
        return

    leads, n_sensitive, n_shortlisted, n_passed, n_unverified, screening_failed = screen_candidates(
        plan, audience, candidates, max_posts, embed_model
    )
    total_candidates = len(candidates)
    pivots = []

    if auto_pivot and len(leads) < 2 and not screening_failed and not _CF_BUDGET.circuit_open:
        pivoted = pivot_plan(page_text, audience, plan, searched, len(leads))
        if pivoted:
            pivots.append(f"Pivoted to \"{pivoted['specific_problem']}\" across r/{', r/'.join(pivoted['subreddits'][:MAX_SUBS])}")
            p_candidates = collect(arc, pivoted, own_host, [], pages=pages, seen_ids=seen_ids, already_searched=searched)
            p_searched = pivoted.get("_searched", [])
            searched.extend(s for s in p_searched if s not in searched)
            total_seen += pivoted.get("_seen", 0)
            total_candidates += len(p_candidates)
            if p_candidates:
                p_leads, p_sens, p_short, p_pass, p_unv, _ = screen_candidates(
                    pivoted, audience, p_candidates, max_posts, embed_model, label="pivot"
                )
                n_sensitive += p_sens
                n_shortlisted += p_short
                n_passed += p_pass
                n_unverified += p_unv
                existing_ids = {l["id"] for l in leads}
                leads.extend(l for l in p_leads if l["id"] not in existing_ids)
    elif screening_failed:
        print("\n  [agent] Skipping automatic pivot because screening failed or hit quota limits.")

    leads = rank_qualified_leads(leads)
    print("\n" + "=" * 64)
    print(f"Scanned {total_seen} recent posts in {len(searched)} subreddits ({', '.join('r/' + s for s in searched)})")
    print(f"  -> {total_candidates} valid posts  ({n_sensitive} skipped as sensitive)")
    print(f"  -> {n_shortlisted} semantic shortlist  -> {n_passed} describe your specific situation")
    tier, tier_reason = overall_demand_tier(leads, total_seen)
    print(f"  -> {len(leads)} confirmed buyers  ({n_unverified} dropped: quote not found in the post)")
    print(f"  -> LEAD TIER: {tier.upper()} — {tier_reason}")
    print("=" * 64)

    if not leads:
        print("\nVERDICT: no explicit demand found in the last 30 days in these subreddits.")
        if plan["generic"]:
            print("The problem is broad, so people don't post about it in a way you can target. "
                  "Reddit is probably the wrong channel for this product.")
        else:
            print("Try other subreddits (--subs a,b or r/name in the line) or sharpen the audience description.")
    for l in leads:
        date = datetime.fromtimestamp(l["created"], timezone.utc).strftime("%Y-%m-%d")
        print(f"\n[{l['score']}/10 | sim {l.get('sim', 0.0):.2f}] r/{l['subreddit']}  {date}  u/{l['author']}  ({l['intent']})")
        print(f"  {l['title']}")
        print(f"  who: {l.get('who')}")
        print(f"  quote: \"{l.get('evidence')}\"")
        if l.get("outreach_angle"):
            print(f"  angle: {l['outreach_angle']}")
        print(f"  {l['url']}")
    if leads:
        by_sub = Counter(l["subreddit"] for l in leads)
        print("\nWhere they came from: " + ", ".join(f"r/{s} ({n})" for s, n in by_sub.most_common()))

    stats = {
        "searched": searched,
        "seen": total_seen,
        "candidates": total_candidates,
        "sensitive": n_sensitive,
        "shortlisted": n_shortlisted,
        "passed": n_passed,
        "unverified": n_unverified,
        "pivots": pivots,
    }
    t_sum = _TELEMETRY.summary(_CF_BUDGET)
    log_path, results_path = save_markdown_outputs(
        sname, url, audience, plan, stats, leads, arc.errors, embed_model, data_dir, telemetry_summary=t_sum
    )
    csv_path = Path(data_dir) / sname / "results.csv"
    csv_rows = [
        {
            **l,
            "lead_tier": lead_tier(l["score"]),
            "overall_tier": tier,
            "date": datetime.fromtimestamp(l["created"], timezone.utc).strftime("%Y-%m-%d"),
            "sim": round(l.get("sim", 0.0), 4),
        }
        for l in leads
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "rank", "priority_tier", "lead_tier", "overall_tier", "score", "sim",
                "date", "age_days", "freshness_category", "source_type", "subreddit", "author",
                "intent", "title", "body", "competitor_usage", "competitor_name", "frustration_severity",
                "switching_intent", "explicit_product_demand", "active_tool_evaluation",
                "matched_feature", "buying_signals_detected", "evidence_quality",
                "evidence", "who", "reason", "qualification_note", "outreach_angle", "url", "parent_post_url",
            ],
            extrasaction="ignore",
        )
        w.writeheader()
        w.writerows(csv_rows)
    if _CURRENT_AUDIT:
        rstats = plan.get("_retrieval_stats", {})
        tier_counts = {
            "P1": sum(1 for l in leads if l.get("priority_tier") == "P1"),
            "P2": sum(1 for l in leads if l.get("priority_tier") == "P2"),
            "P3": sum(1 for l in leads if l.get("priority_tier") == "P3"),
        }
        _CURRENT_AUDIT.write_csv("exports/all_fetched_posts.csv", [c for c in candidates if c.get("source_type") == "post"])
        _CURRENT_AUDIT.write_csv("exports/all_fetched_comments.csv", [c for c in candidates if c.get("source_type") == "comment"])
        _CURRENT_AUDIT.write_csv("exports/all_candidates.csv", candidates)
        _CURRENT_AUDIT.write_csv("exports/all_evaluations.csv", list(_CURRENT_AUDIT.journeys.values()))
        _CURRENT_AUDIT.write_csv(
            "exports/rejected_records.csv",
            [j for j in _CURRENT_AUDIT.journeys.values() if not j["stages"].get("final_lead")],
        )
        _CURRENT_AUDIT.write_csv("exports/final_leads.csv", leads)
        _CURRENT_AUDIT.write_json("exports/final_leads.json", leads)
        summary_p = _CURRENT_AUDIT.finalize(
            status="completed",
            product_name=plan.get("product", sname),
            search_queries=plan.get("search_queries", []),
            subreddits=searched,
            provider_counts=rstats.get("provider_counts", {}),
            funnel={
                "posts_fetched": rstats.get("posts_fetched", total_seen),
                "comments_fetched": rstats.get("comments_fetched", 0),
                "unique_records": total_candidates,
                "duplicates": rstats.get("duplicates", 0),
                "filtered_out": rstats.get("filtered_out", 0) + n_sensitive,
                "eligible_candidates": n_shortlisted,
                "pass1_evaluated": n_shortlisted,
                "pass1_accepted": n_passed,
                "pass1_rejected": max(0, n_shortlisted - n_passed),
                "pass2_evaluated": n_passed,
                "pass2_accepted": len(leads),
                "pass2_rejected": max(0, n_passed - len(leads)),
            },
            embedding_counts={"total_eligible": n_shortlisted},
            tier_counts=tier_counts,
            errors=sorted(arc.errors),
            telemetry_summary=t_sum,
        )
        print(f"Audit trail & exports saved to {_CURRENT_AUDIT.run_dir} ({summary_p.name})")

    _print_telemetry_summary(t_sum)
    print(f"Saved {csv_path}, {results_path}, and {log_path}")
    print("\nThe count only covers the subreddits above, so it's a lower bound. "
          "Open the top links and check them by hand before you send anyone a number.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="*", help="link + audience in plain words")
    ap.add_argument("--max", type=int, default=100, help="max semantic matches to screen per pass (default 100)")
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
    ap.add_argument("--no-auto-pivot", action="store_true", help="disable automatic second-pass pivot when < 2 leads found")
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
