#!/usr/bin/env python3
"""
lead_finder.py  (v7 - Real Subreddit Discovery + Gemini Embeddings + Local Fallback)
Paste a product link + who it's for. The agent:
1. loads GEMINI_API_KEY from .env (if present) and reads the product site,
2. works out the SPECIFIC situation a buyer is in, generates realistic "dream buyer posts",
   and automatically critiques & sharpens its own plan if the problem is too broad,
3. validates LLM-suggested subreddits AND discovers real, high-member subreddits via
   Arctic Shift /subreddits/search so dead/hallucinated subreddits never waste a run,
4. pulls recent posts from the last 30 days (paginated without brittle keyword filters),
5. ranks posts by semantic similarity using Gemini (gemini-embedding-001) by default,
   falling back immediately to local Ollama (qwen3-embedding:4b) if rate-limited,
6. judges top candidates in two strict passes using Gemini (gemini-3.8-flash, falling back
   to gemini-3.5-flash-lite / local qwen3:8b on rate limits),
7. if fewer than 2 confirmed buyers are found, automatically pivots to fresh real subreddits,
8. saves a run log to data/<startup-name>/log.md and top results to data/<startup-name>/results.md.

Setup:
    python3 -m venv .venv && source .venv/bin/activate
    pip install requests
    # Put GEMINI_API_KEY=... in .env for fast Gemini brain + embeddings
    # Local fallback: ollama pull qwen3-embedding:4b && ollama pull qwen3:8b
    python lead_finder.py
    python lead_finder.py "https://x.com freelance designers who can't find clients r/freelance"
Flags: --brain auto|gemini|ollama   --gemini-model gemini-3.8-flash   --embed-model qwen3-embedding:4b
       --subs a,b   --max 100   --pages 2   --page page.txt   --yes   --name startup   --data-dir data
"""
import argparse
import csv
import json
import math
import os
import re
import sys
import time
from collections import Counter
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

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")
EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "qwen3-embedding:4b")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_BRAIN_MODELS = [
    GEMINI_MODEL,
    "gemini-4-hydrogen",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
]
GEMINI_SCREEN_MODELS = [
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
ARCTIC = "https://arctic-shift.photon-reddit.com/api"
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
DAYS = 30
MIN_SCORE = 6
MIN_MEMBERS = 3000       # ignore tiny subreddits the model hallucinated
MAX_SUBS = 8
THIN_PAGE = 400          # fewer readable characters than this = ask the user to paste the page
GOOD_INTENTS = {"asking_for_help", "complaining", "comparing_tools"}
FIELDS = "id,title,selftext,subreddit,author,created_utc,score,num_comments,url"
# Posts about these are never pitched to, whatever the product is.
SENSITIVE = re.compile(
    r"\b(cancer|chemo\w*|heart failure|diagnos\w+|terminal(ly)?|hospice|suicid\w+|self[- ]harm|"
    r"depress(ed|ion)|funeral|passed away|died|bereave\w*|grie(f|ving)|divorc\w+|bankrupt\w*|"
    r"evict\w+|homeless|abus(e|ed|ive)|assault\w*|rehab|addict\w*|overdose|miscarriage)\b", re.I)

ACTIVE_BRAIN = "ollama"
ACTIVE_GEMINI_MODEL = GEMINI_MODEL
_GEMINI_COOLDOWN_UNTIL = 0.0
_GEMINI_EMBED_COOLDOWN_UNTIL = 0.0


# ---------------------------------------------------------------- LLM ------
def check_backends(brain_pref="auto", requested_embed=EMBED_MODEL, gemini_model=GEMINI_MODEL):
    global ACTIVE_BRAIN, ACTIVE_GEMINI_MODEL
    ACTIVE_GEMINI_MODEL = gemini_model
    has_gemini = bool(_gemini_keys())

    if brain_pref == "gemini" and not has_gemini:
        sys.exit("GEMINI_API_KEY not found. Add GEMINI_API_KEY=... to your .env file or use --brain ollama.")

    use_gemini = (brain_pref == "gemini") or (brain_pref == "auto" and has_gemini)
    ACTIVE_BRAIN = "gemini" if use_gemini else "ollama"

    ollama_ok = False
    names = []
    try:
        tags = requests.get(f"{OLLAMA_URL}/api/tags", timeout=5).json()
        names = [m.get("name", "") for m in tags.get("models", [])]
        ollama_ok = True
    except requests.RequestException:
        if ACTIVE_BRAIN == "ollama":
            sys.exit("Can't reach Ollama and no GEMINI_API_KEY is set. Start `ollama serve` or add GEMINI_API_KEY to .env.")

    if ollama_ok and ACTIVE_BRAIN == "ollama" and not any(n == MODEL or n.startswith(MODEL) for n in names):
        print(f"Warning: model '{MODEL}' not found. Installed: {', '.join(names) or 'none'}")

    embed_found = None
    if ollama_ok:
        for candidate in (requested_embed, "qwen3-embedding:4b", "embeddinggemma:latest", "nomic-embed-text"):
            if candidate and any(n == candidate or n.startswith(candidate.split(":")[0]) for n in names):
                embed_found = next(n for n in names if n == candidate or n.startswith(candidate.split(":")[0]))
                break

    brain_label = f"Gemini ({ACTIVE_GEMINI_MODEL})" if ACTIVE_BRAIN == "gemini" else f"Ollama ({MODEL})"
    if ACTIVE_BRAIN == "gemini":
        emb_label = f"Gemini ({GEMINI_EMBED_MODEL}, fallback: {embed_found or 'triage'})"
    else:
        emb_label = embed_found or "LLM batch triage"
    print(f"Brain: {brain_label} | Retrieval: {emb_label}")
    return embed_found


def _gemini_keys():
    keys = []
    for var in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        val = os.getenv(var, "").strip()
        if val and val not in keys:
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
        return None, "missing_key", 0.0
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
            return None, "rate_limit", _parse_retry_after(r)
        if r.status_code in (400, 404):
            return None, f"bad_model_{r.status_code}", 0.0
        if r.status_code >= 400:
            return None, f"http_{r.status_code}", 0.0
        data = r.json()
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0) if m else text), None, 0.0
    except (requests.RequestException, json.JSONDecodeError, KeyError, IndexError):
        return None, "error", 0.0


def _ollama_json(system, user, retries=2, num_predict=None):
    opts = {"temperature": 0.2, "num_ctx": 8192}
    if num_predict:
        opts["num_predict"] = num_predict
    for attempt in range(retries + 1):
        try:
            r = requests.post(
                f"{OLLAMA_URL}/api/chat",
                json={"model": MODEL,
                      "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                      "stream": False, "think": False, "format": "json", "options": opts},
                timeout=300,
            )
            r.raise_for_status()
            text = re.sub(r"<think>.*?</think>", "", r.json()["message"]["content"], flags=re.S).strip()
            m = re.search(r"\{.*\}", text, re.S)
            return json.loads(m.group(0) if m else text)
        except (requests.RequestException, json.JSONDecodeError, KeyError):
            if attempt == retries:
                return None
            time.sleep(1)


def _pick_gemini_models(task="brain"):
    base = GEMINI_SCREEN_MODELS if task == "screen" else GEMINI_BRAIN_MODELS
    ordered = [ACTIVE_GEMINI_MODEL] + [m for m in base if m != ACTIVE_GEMINI_MODEL] if task != "screen" else list(base)
    return [m for m in dict.fromkeys(ordered) if m not in _DEAD_MODELS]


def llm_json(system, user, retries=2, num_predict=None, task="brain"):
    keys = _gemini_keys()
    if ACTIVE_BRAIN == "gemini" and keys:
        models = _pick_gemini_models(task)
        short_waits = []
        now = time.time()
        for key_name, api_key in keys:
            for mname in models:
                if _PAIR_COOLDOWN.get((key_name, mname), 0.0) > now:
                    continue
                out, err, wait_s = _gemini_json(system, user, mname, api_key, max_tokens=num_predict)
                if out is not None:
                    return out
                if err in ("bad_model_400", "bad_model_404"):
                    _DEAD_MODELS.add(mname)
                    continue
                if err == "rate_limit":
                    _PAIR_COOLDOWN[(key_name, mname)] = time.time() + max(wait_s, 15.0)
                    short_waits.append((wait_s, key_name, api_key, mname))
                    continue

        # All (key, model) pairs hit limits or are cooling down; wait if <= 60s
        if short_waits:
            wait_s, key_name, api_key, mname = min(short_waits, key=lambda x: x[0])
            if wait_s <= 60:
                sleep_s = min(max(wait_s, 1.0) + 1.0, 61.0)
                print(f"\n  [rate-limit] All Gemini models/keys busy (~{wait_s:.0f}s <= 60s); waiting {sleep_s:.0f}s for {mname}...")
                time.sleep(sleep_s)
                _PAIR_COOLDOWN.pop((key_name, mname), None)
                out2, _, _ = _gemini_json(system, user, mname, api_key, max_tokens=num_predict)
                if out2 is not None:
                    return out2

        print("\n  [fallback] Gemini models/keys exhausted -> switching to local Ollama...")
        return _ollama_json(system, user, retries=1, num_predict=num_predict)
    return _ollama_json(system, user, retries=retries, num_predict=num_predict)


def _gemini_embed_texts(texts, model_name, api_key, batch_size=50):
    if not api_key or not texts:
        return None, "missing_key", 0.0
    url = f"{GEMINI_API_BASE}/{model_name}:batchEmbedContents?key={api_key}"
    vecs = []
    for i in range(0, len(texts), batch_size):
        chunk = texts[i:i + batch_size]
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
                return None, "rate_limit", _parse_retry_after(r)
            if r.status_code in (400, 404):
                return None, f"bad_model_{r.status_code}", 0.0
            if r.status_code >= 400:
                return None, f"http_{r.status_code}", 0.0
            embs = [e.get("values") for e in r.json().get("embeddings", [])]
            if not embs or len(embs) != len(chunk) or any(not v for v in embs):
                return None, "bad_response", 0.0
            vecs.extend(embs)
        except (requests.RequestException, ValueError, KeyError):
            return None, "error", 0.0
    return vecs, None, 0.0


def _ollama_embed_texts(texts, embed_model, batch_size=32):
    if not embed_model or not texts:
        return None
    vecs = []
    for i in range(0, len(texts), batch_size):
        chunk = texts[i:i + batch_size]
        try:
            r = requests.post(
                f"{OLLAMA_URL}/api/embed",
                json={"model": embed_model, "input": chunk},
                timeout=180,
            )
            r.raise_for_status()
            embs = r.json().get("embeddings")
            if not embs or len(embs) != len(chunk):
                return None
            vecs.extend(embs)
        except (requests.RequestException, ValueError, KeyError):
            return None
    return vecs


def embed_texts(texts, embed_model, batch_size=32):
    """Rotate Gemini embedding models & keys first; wait if <= 60s, else fall back to local Ollama."""
    if not texts:
        return None
    keys = _gemini_keys()
    if ACTIVE_BRAIN == "gemini" and keys:
        short_waits = []
        now = time.time()
        for key_name, api_key in keys:
            for mname in [m for m in GEMINI_EMBED_MODELS if m not in _DEAD_MODELS]:
                if _PAIR_COOLDOWN.get((key_name, mname), 0.0) > now:
                    continue
                vecs, err, wait_s = _gemini_embed_texts(texts, mname, api_key)
                if vecs is not None:
                    return vecs
                if err in ("bad_model_400", "bad_model_404"):
                    _DEAD_MODELS.add(mname)
                    continue
                if err == "rate_limit":
                    _PAIR_COOLDOWN[(key_name, mname)] = time.time() + max(wait_s, 15.0)
                    short_waits.append((wait_s, key_name, api_key, mname))
                    continue

        if short_waits:
            wait_s, key_name, api_key, mname = min(short_waits, key=lambda x: x[0])
            if wait_s <= 60:
                sleep_s = min(max(wait_s, 1.0) + 1.0, 61.0)
                print(f"  [rate-limit] Gemini embeddings busy (~{wait_s:.0f}s <= 60s); waiting {sleep_s:.0f}s for {mname}...")
                time.sleep(sleep_s)
                _PAIR_COOLDOWN.pop((key_name, mname), None)
                vecs, _, _ = _gemini_embed_texts(texts, mname, api_key)
                if vecs is not None:
                    return vecs

        print(f"  [fallback] Gemini embeddings exhausted -> switching to local {embed_model or 'batch triage'}...")
    return _ollama_embed_texts(texts, embed_model, batch_size=batch_size)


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
        line = re.sub(r"\x1b?\[20[01]~", "", line)   # terminal paste markers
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
    return {
        "product": str(plan.get("product", "")).strip(),
        "buyer": str(plan.get("buyer", "")).strip(),
        "specific_problem": str(plan["specific_problem"]).strip(),
        "not_buyers": _as_list(plan.get("not_buyers", []))[:5],
        "generic": truthy(plan.get("generic")),
        "subreddits": [s for s in dict.fromkeys(subs) if s],
        "subreddit_queries": [q for q in dict.fromkeys(sub_queries) if len(q) >= 3][:6],
        "example_posts": examples[:4],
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
"specific_problem": ONE concrete situation this person is in right before buying, written the way they'd
  describe it in a Reddit post (e.g. "my clients pay 40+ days late and I waste hours chasing them"),
"not_buyers": JSON array of 4 strings describing people who would NOT buy,
"generic": true if the problem is so broad that thousands of unrelated people would say they have it
  (like "get more visibility" or "save money"), otherwise false,
"subreddits": JSON array of 12 real, well-known, active subreddit names (no "r/"). Include competitor/tool
  communities if users are fleeing a specific competitor—NEVER invent
  compound names like AIandMemory or AIChatExperiences,
"subreddit_queries": JSON array of 5 short 1-word search terms (e.g. "character", "companion", "replika") to
  discover real active subreddits in Reddit's directory,
"example_posts": JSON array of 4 realistic, natural Reddit posts (title + 2-3 casual sentences each) that a real
  buyer in this exact situation would write—using everyday language, NOT marketing buzzwords."""
    plan = llm_json(system, user)
    if not plan or not plan.get("subreddits") or not plan.get("specific_problem"):
        sys.exit("The model didn't return a usable plan. Try again or rephrase the audience.")
    return _normalize_plan(plan)


def sharpen_plan(page_text, audience, plan, max_rounds=2):
    """Agentic self-critique: if the plan is too broad/generic, automatically narrow it to a concrete trigger."""
    history = []
    for round_idx in range(1, max_rounds + 1):
        if not plan["generic"] and len(plan["example_posts"]) >= 3:
            break
        print(f"  [agent] Plan is too broad ('{plan['specific_problem'][:65]}...'). Auto-sharpening (round {round_idx})...")
        system = ("You are a sharp Reddit lead-gen strategist. Fix broad, unsearchable buyer problems "
                  "into concrete, niche triggers people actually post about. JSON only.")
        user = f"""PRODUCT PAGE:
{page_text or '(none)'}

AUDIENCE: {audience}

CURRENT PLAN (TOO BROAD / GENERIC):
- Product: {plan['product']}
- Buyer: {plan['buyer']}
- Specific situation: {plan['specific_problem']}
- Subreddits: {', '.join(plan['subreddits'])}

Why this fails: people on Reddit rarely post generic wishes like "I need more visibility" or "I want to save money"
in a way that fits a specific tool. Instead, they post about a CONCRETE trigger, workaround, competitor complaint,
or experiment they are actively trying.

Rewrite the plan so it targets a SPECIFIC, high-intent Reddit post situation that directly points to this product.
Only list REAL, well-known active subreddits (including competitor communities where users complain or ask for
alternatives). Never invent compound subreddit names.
Return the exact same JSON schema:
"product", "buyer", "specific_problem", "not_buyers", "generic", "subreddits", "subreddit_queries", "example_posts"."""
        refined = llm_json(system, user)
        if not refined or not refined.get("subreddits") or not refined.get("specific_problem"):
            break
        history.append(f"Round {round_idx}: \"{plan['specific_problem']}\" -> \"{refined['specific_problem']}\"")
        plan = _normalize_plan(refined)
    plan["_refinements"] = history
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

Propose a DIFFERENT concrete buyer angle or competitor-alternative angle for this exact product, and 12 NEW REAL
active subreddits (excluding the already-searched ones) where those people ask for help, compare tools, or complain.
Return JSON with keys:
"product", "buyer", "specific_problem", "not_buyers", "generic", "subreddits", "subreddit_queries", "example_posts"."""
    out = llm_json(system, user)
    if not out or not out.get("subreddits") or not out.get("specific_problem"):
        return None
    pivoted = _normalize_plan(out)
    already = {s.lower() for s in searched_subs}
    pivoted["subreddits"] = [s for s in pivoted["subreddits"] if s.lower() not in already]
    return pivoted if (pivoted["subreddits"] or pivoted["subreddit_queries"]) else None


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
        self.s.headers["User-Agent"] = "lead-finder/0.7 (personal research script)"
        self.errors = set()

    def _get(self, path, params, tries=3):
        for _ in range(tries):
            try:
                r = self.s.get(ARCTIC + path, params=params, timeout=60)
            except requests.RequestException as e:
                self.errors.add(f"network error: {e.__class__.__name__}")
                time.sleep(2)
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
                self.errors.add(f"HTTP {r.status_code}: {msg}")
                if "timed out" in msg.lower():
                    time.sleep(2)
                    continue
                return None
            time.sleep(0.4)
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

    # If LLM hallucinated dead subreddits, auto-discover real active ones from Arctic Shift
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
    """Pull recent posts from verified active subreddits without brittle keyword gating."""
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
            if d.get("created_utc", 0) < cutoff or d.get("author") in (None, "[deleted]", "AutoModerator"):
                continue
            if body in ("[removed]", "[deleted]"):
                continue
            if len(f"{title} {body}".strip()) < 25:
                continue
            text_l = f"{title} {body} {d.get('url', '')}".lower()
            if own_host and own_host in text_l:
                continue                                   # the founder's own promo post
            posts.setdefault(pid, {
                "id": pid, "title": title, "body": body,
                "subreddit": d.get("subreddit", ""), "author": d.get("author", ""),
                "created": d.get("created_utc", 0), "sim": 0.0,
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


# --------------------------------------------------- semantic & judging ----
def profile_block(plan, audience):
    return (f"PRODUCT: {plan['product']}\nBUYER: {plan['buyer']}\n"
            f"SPECIFIC SITUATION: {plan['specific_problem']}\n"
            f"NOT BUYERS: {'; '.join(plan['not_buyers'])}\nAUDIENCE (user's words): {audience}")


def rank_semantic(plan, posts, embed_model, max_posts):
    """Rank posts by semantic similarity using a single consistent embedding space."""
    if not posts or (not embed_model and ACTIVE_BRAIN != "gemini"):
        return None
    anchors = [plan["specific_problem"]] + plan.get("example_posts", [])
    post_texts = [f"{p['title']}\n{p['body'][:800]}" for p in posts]
    all_texts = anchors + post_texts
    active_emb_label = f"{GEMINI_EMBED_MODEL} (fallback: {embed_model or 'triage'})" if ACTIVE_BRAIN == "gemini" else embed_model
    print(f"\nEmbedding {len(posts)} posts + {len(anchors)} intent anchors with {active_emb_label} ...")
    all_vecs = embed_texts(all_texts, embed_model)
    if not all_vecs or len(all_vecs) != len(all_texts):
        return None
    dims = {len(v) for v in all_vecs}
    if len(dims) != 1:
        return None
    anchor_vecs = all_vecs[:len(anchors)]
    post_vecs = all_vecs[len(anchors):]
    for p, pv in zip(posts, post_vecs):
        p["sim"] = max(cosine_sim(pv, av) for av in anchor_vecs)
    ranked = sorted(posts, key=lambda p: (-p["sim"], -p["created"]))
    return ranked[:max_posts]


def batch_triage(plan, audience, posts, max_posts, batch_size=20):
    """Fallback when no embedding model is available: score batches of titles+snippets with the LLM."""
    brain_name = ACTIVE_GEMINI_MODEL if ACTIVE_BRAIN == "gemini" else MODEL
    print(f"\nBatch-triaging {len(posts)} posts with {brain_name} ...")
    scored = []
    for i in range(0, len(posts), batch_size):
        chunk = posts[i:i + batch_size]
        listing = "\n".join(
            f"{idx}. [r/{p['subreddit']}] {p['title']} — {p['body'][:160].replace(chr(10), ' ')}"
            for idx, p in enumerate(chunk)
        )
        user = (f"{profile_block(plan, audience)}\n\nPOSTS:\n{listing}\n\n"
                "Return JSON with key \"keep\": list of 0-based indices of posts where the author "
                "might be in the SPECIFIC SITUATION or looking for a related solution.")
        out = llm_json("You triage batches of Reddit posts. JSON only.", user, retries=1, task="screen")
        keep = set()
        if out and isinstance(out.get("keep"), list):
            for k in out["keep"]:
                try:
                    keep.add(int(k))
                except (TypeError, ValueError):
                    pass
        scored.extend(chunk[k] for k in sorted(keep) if 0 <= k < len(chunk))
    return scored[:max_posts]


def stage1(plan, audience, post):
    """Fast strict screen on title + start of body."""
    user = (f"{profile_block(plan, audience)}\n\nPOST in r/{post['subreddit']}\nTITLE: {post['title']}\n"
            f"BODY: {post['body'][:600] or '(no body)'}\n\n"
            "Is the poster themself experiencing the core problem or looking for an alternative/solution "
            "described in SPECIFIC SITUATION / PRODUCT above? Exclude people in NOT BUYERS. "
            "Return JSON with the key \"match\" set to true or false.")
    out = llm_json("You screen Reddit posts. JSON only.", user, retries=1, num_predict=60, task="screen")
    return bool(out) and truthy(out.get("match"))


def stage2(plan, audience, post):
    user = f"""{profile_block(plan, audience)}

POST in r/{post['subreddit']}
TITLE: {post['title']}
BODY: {post['body'][:1800] or '(no body)'}

Judge this post fairly. Return JSON with keys:
"intent": one of "asking_for_help", "complaining", "comparing_tools", "promoting", "discussion", "unrelated",
"matches_specific_problem": true if the poster describes the core pain or need in SPECIFIC SITUATION (even if they don't hit every single detail),
"is_buyer": true ONLY if the poster has an unsolved need/frustration and would plausibly try a new tool. False for users praising/happy with their current tool, subreddit meta posts ("why was my post removed"), people selling, advising, recruiting, or in NOT BUYERS,
"sensitive": true if the post involves severe medical crisis, self-harm, abuse, or addiction,
"evidence": an exact verbatim substring copied from the post (5-18 words) that shows their need or pain, or "" if none,
"who": who the poster is, max 12 words,
"reason": one sentence,
"outreach_angle": one sentence on how to reply helpfully without sounding spammy,
"score": 0-10. 9-10 = states the exact problem AND is actively looking for a tool/alternative. 7-8 = clearly has the problem or frustration with a competitor. 6 = strong indirect fit. 5 or less = weak/unrelated."""
    out = llm_json("You judge whether a Reddit post shows a real potential buyer. JSON only.", user)
    if not out:
        return None
    try:
        out["score"] = int(out.get("score", 0))
    except (TypeError, ValueError):
        out["score"] = 0
    return out


def _tokens(s):
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split()


def evidence_ok(evidence, post):
    """The quoted evidence must really be in the post (stops the model inventing reasons)."""
    ev = _tokens(evidence or "")
    if len(ev) < 3:
        return False
    text = _tokens(post["title"] + " " + post["body"])
    if " ".join(ev) in " ".join(text):
        return True
    pool = set(text)
    return sum(t in pool for t in ev) / len(ev) >= 0.70


def screen_candidates(plan, audience, candidates, max_posts, embed_model, label=""):
    safe = [p for p in candidates if not SENSITIVE.search(p["title"] + " " + p["body"][:1500])]
    n_sensitive = len(candidates) - len(safe)

    shortlist = rank_semantic(plan, safe, embed_model, max_posts)
    if shortlist is None:
        shortlist = batch_triage(plan, audience, safe, max_posts)

    brain_name = ACTIVE_GEMINI_MODEL if (ACTIVE_BRAIN == "gemini" and time.time() >= _GEMINI_COOLDOWN_UNTIL) else MODEL
    tag = f" ({label})" if label else ""
    print(f"\nPass 1{tag}: screening top {len(shortlist)} semantic matches with {brain_name} ...")
    passed = []
    for i, p in enumerate(shortlist, 1):
        print(f"\r  {i}/{len(shortlist)}", end="", flush=True)
        if stage1(plan, audience, p):
            passed.append(p)
    print(f"\n  {len(passed)} describe your specific situation")

    print(f"Pass 2{tag}: strict check of {len(passed)} posts ...")
    leads, n_unverified = [], 0
    for i, p in enumerate(passed, 1):
        print(f"\r  {i}/{len(passed)}", end="", flush=True)
        v = stage2(plan, audience, p)
        if not v or v.get("intent") not in GOOD_INTENTS or v["score"] < MIN_SCORE:
            continue
        if not (truthy(v.get("matches_specific_problem")) and truthy(v.get("is_buyer"))) or truthy(v.get("sensitive")):
            continue
        if not evidence_ok(v.get("evidence"), p):
            n_unverified += 1
            continue
        leads.append({**p, **v})
    print()
    return leads, n_sensitive, len(shortlist), len(passed), n_unverified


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
    """Honest end-of-run assessment: high, medium, low, or none."""
    n = len(leads)
    if n == 0:
        return "none", "0 confirmed buyers found in the scanned subreddits."
    high_cnt = sum(1 for l in leads if l["score"] >= 9)
    strong_cnt = sum(1 for l in leads if l["score"] >= 8)
    if n >= 8 or (n >= 5 and strong_cnt >= 3):
        return "high", f"{n} confirmed buyers ({strong_cnt} scoring 8+/10) — strong active Reddit demand."
    if n >= 3 or (n >= 2 and high_cnt >= 1) or strong_cnt >= 2:
        return "medium", f"{n} confirmed buyers ({strong_cnt} scoring 8+/10) — real but moderate Reddit demand."
    return "low", f"Only {n} confirmed buyer(s) across {seen_count} scanned posts — sparse Reddit demand for this angle."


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
    startup_name, url, audience, plan, stats, leads, errors, embed_model, data_dir="data"
):
    out_dir = Path(data_dir) / startup_name
    out_dir.mkdir(parents=True, exist_ok=True)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    top_two = leads[:2]
    brain_name = ACTIVE_GEMINI_MODEL if ACTIVE_BRAIN == "gemini" else MODEL
    emb_used = GEMINI_EMBED_MODEL if ACTIVE_BRAIN == "gemini" else (embed_model or "batch-triage")

    # 1. Append run entry to log.md
    log_path = out_dir / "log.md"
    log_lines = []
    if not log_path.exists():
        log_lines.append(f"# Lead Finder Log — {startup_name}\n")
    tier, tier_reason = overall_demand_tier(leads, stats.get("seen", 0))
    log_lines.extend([
        f"## Run — {now_str}",
        f"- **Lead Tier:** `{tier.upper()}` — {tier_reason}",
        f"- **URL:** {url}",
        f"- **Audience Input:** {audience}",
        f"- **Models:** `{brain_name}` (brain) | `{emb_used}` (retrieval) | **Lookback:** {DAYS} days",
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

    # 2. Write results.md featuring the two highest potential results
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


def run(text, max_posts, extra_subs, embed_model, page_file=None, interactive=True,
        startup_name=None, data_dir="data", pages=2, auto_pivot=True):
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
        print("\nNO POSTS RETRIEVED. This is NOT a 'no leads' result: the archive search failed or returned nothing.")
        if arc.errors:
            print("Errors seen:", "; ".join(sorted(arc.errors)))
        print("Check https://status.arctic-shift.photon-reddit.com and try again.")
        stats = {"searched": searched, "seen": total_seen, "candidates": len(candidates),
                 "sensitive": 0, "shortlisted": 0, "passed": 0, "unverified": 0, "pivots": []}
        log_path, results_path = save_markdown_outputs(
            sname, url, audience, plan, stats, [], arc.errors, embed_model, data_dir
        )
        print(f"Saved {log_path} and {results_path}")
        return

    leads, n_sensitive, n_shortlisted, n_passed, n_unverified = screen_candidates(
        plan, audience, candidates, max_posts, embed_model
    )
    total_candidates = len(candidates)
    pivots = []

    # Agentic second pass if < 2 leads were found
    if auto_pivot and len(leads) < 2:
        pivoted = pivot_plan(page_text, audience, plan, searched, len(leads))
        if pivoted:
            pivots.append(f"Pivoted to \"{pivoted['specific_problem']}\" across r/{', r/'.join(pivoted['subreddits'][:MAX_SUBS])}")
            p_candidates = collect(arc, pivoted, own_host, [], pages=pages, seen_ids=seen_ids, already_searched=searched)
            p_searched = pivoted.get("_searched", [])
            searched.extend(s for s in p_searched if s not in searched)
            total_seen += pivoted.get("_seen", 0)
            total_candidates += len(p_candidates)
            if p_candidates:
                p_leads, p_sens, p_short, p_pass, p_unv = screen_candidates(
                    pivoted, audience, p_candidates, max_posts, embed_model, label="pivot"
                )
                n_sensitive += p_sens
                n_shortlisted += p_short
                n_passed += p_pass
                n_unverified += p_unv
                existing_ids = {l["id"] for l in leads}
                leads.extend(l for l in p_leads if l["id"] not in existing_ids)

    leads.sort(key=lambda l: (-l["score"], -l.get("sim", 0.0), -l["created"]))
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
    log_path, results_path = save_markdown_outputs(
        sname, url, audience, plan, stats, leads, arc.errors, embed_model, data_dir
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
            fieldnames=["lead_tier", "overall_tier", "score", "sim", "date", "subreddit", "author", "intent", "title", "evidence", "who", "reason", "outreach_angle", "url"],
            extrasaction="ignore",
        )
        w.writeheader()
        w.writerows(csv_rows)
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
    ap.add_argument("--brain", choices=["auto", "gemini", "ollama"], default="auto",
                    help="LLM brain to use (default: auto = Gemini if GEMINI_API_KEY is set, else Ollama)")
    ap.add_argument("--gemini-model", default=GEMINI_MODEL,
                    help=f"Gemini model when using Gemini brain (default: {GEMINI_MODEL})")
    ap.add_argument("--embed-model", default=EMBED_MODEL,
                    help=f"Local Ollama fallback embedding model (default: {EMBED_MODEL})")
    ap.add_argument("--no-auto-pivot", action="store_true", help="disable automatic second-pass pivot when < 2 leads found")
    args = ap.parse_args()
    active_embed = check_backends(args.brain, args.embed_model, args.gemini_model)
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
