"""
reddit_sources.py — PullPush global Reddit search (with Bing/Google site:reddit.com fallback)
+ Arctic Shift subreddit pagination & comment discovery + SSRF-safe website crawling.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import quote_plus, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from security import safe_fetch_url, validate_safe_url

ARCTIC = "https://arctic-shift.photon-reddit.com/api"
PULLPUSH_SUBMISSIONS = "https://api.pullpush.io/reddit/search/submission/"
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
DEFAULT_USER_AGENT = os.getenv("REDDIT_USER_AGENT", "findredditcustomers/0.9.0 (research engine)")
FIELDS = "id,title,selftext,subreddit,author,created_utc,score,num_comments,url"
COMMENT_FIELDS = "id,author,body,created_utc,link_id,parent_id,subreddit,score"

_REDDIT_COMMENT_URL_RE = re.compile(r"https?://(?:www\.|old\.)?reddit\.com/r/([A-Za-z0-9_]+)/comments/([a-z0-9]+)/", re.I)

_PRIORITY_PATH_KEYWORDS = (
    "pricing",
    "price",
    "plans",
    "feature",
    "product",
    "use-case",
    "usecase",
    "solution",
    "doc",
    "integration",
    "compare",
    "vs",
    "alternative",
    "faq",
)

_PROMO_PROHIBITED_RE = re.compile(
    r"\b(no self[- ]?promotion|no promotion|no spam|no advertising|no affiliate|self[- ]?promotion is not allowed)\b",
    re.I,
)
_PROMO_RESTRICTED_RE = re.compile(
    r"\b(self[- ]?promotion|promo|advertising).{0,40}\b(limit|ratio|10%|saturday|thread|flair|mod approval|only if)\b",
    re.I,
)
_SOLVED_RE = re.compile(r"\b(solved|fixed it|ended up going with|we chose|switched to|found a solution)\b", re.I)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_html_text(html: str) -> tuple[str, str, str, str, list[str]]:
    soup = BeautifulSoup(html or "", "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    desc = ""
    meta_desc = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)}) or soup.find(
        "meta", attrs={"property": re.compile(r"^og:description$", re.I)}
    )
    if meta_desc and meta_desc.get("content"):
        desc = str(meta_desc["content"]).strip()

    headings = " | ".join(
        h.get_text(" ", strip=True) for h in soup.find_all(["h1", "h2", "h3"])[:20]
    )[:800]
    links = [str(a["href"]).strip() for a in soup.find_all("a", href=True)]

    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    body = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    return title, desc, headings, body, links


def _render_js_optional(url: str) -> tuple[Optional[str], str]:
    """Optional Playwright rendering adapter; never fabricates JS rendering when unavailable."""
    if importlib.util.find_spec("playwright") is None:
        return None, "playwright_not_installed"
    ok, reason = validate_safe_url(url)
    if not ok:
        return None, f"ssrf_blocked:{reason}"
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(user_agent=BROWSER_UA)
            page.goto(url, wait_until="networkidle", timeout=15000)
            html = page.content()
            browser.close()
            return html, "playwright_rendered"
    except Exception as exc:
        return None, f"playwright_error:{exc.__class__.__name__}"


def crawl_product_site(
    url: str,
    max_pages: int = 5,
    thin_page_chars: int = 400,
    use_headless: bool = False,
    cache=None,
) -> dict[str, Any]:
    """
    SSRF-safe, relevance-prioritized multi-page same-domain crawl.
    Never blocks on terminal input(); returns explicit ingestion_status.
    """
    if cache is not None:
        ckey = cache.make_key("site_crawl_v1", url, max_pages)
        cached = cache.get(ckey, ttl_seconds=3600)
        if cached:
            return cached

    parsed_root = urlparse(url)
    root_host = (parsed_root.hostname or "").lower()
    html, err, final_url = safe_fetch_url(url, user_agent=BROWSER_UA)
    if err or not html:
        return {
            "text": "",
            "ingestion_status": f"fetch_failed:{err or 'empty'}",
            "pages_crawled": [],
            "js_rendered": False,
        }

    title, desc, heads, body, raw_links = _extract_html_text(html)
    js_rendered = False
    ingestion_status = "ok"

    if len(body) < thin_page_chars:
        if use_headless:
            rendered_html, r_status = _render_js_optional(final_url)
            if rendered_html:
                title, desc, heads, body, raw_links = _extract_html_text(rendered_html)
                js_rendered = True
                ingestion_status = "ok_js_rendered"
            else:
                ingestion_status = f"static_only_js_suspected:{r_status}"
        else:
            ingestion_status = "static_only_js_suspected"

    pages_crawled = [final_url]
    sections = [
        f"PAGE ({final_url}):\nTITLE: {title}\nDESCRIPTION: {desc}\nHEADINGS: {heads}\nTEXT: {body[:3500]}"
    ]

    candidates = []
    seen_urls = {final_url.rstrip("/")}
    for href in raw_links:
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        abs_url = urljoin(final_url, href).split("#", 1)[0]
        p = urlparse(abs_url)
        if p.scheme not in ("http", "https") or (p.hostname or "").lower() != root_host:
            continue
        norm = abs_url.rstrip("/")
        if norm in seen_urls:
            continue
        seen_urls.add(norm)
        path_l = p.path.lower()
        score = sum(2 for kw in _PRIORITY_PATH_KEYWORDS if kw in path_l)
        if score > 0:
            candidates.append((score, abs_url))

    candidates.sort(key=lambda x: -x[0])
    for _, sub_url in candidates[: max(0, max_pages - 1)]:
        sub_html, sub_err, sub_final = safe_fetch_url(sub_url, user_agent=BROWSER_UA)
        if sub_err or not sub_html:
            continue
        stitle, sdesc, sheads, sbody, _ = _extract_html_text(sub_html)
        if len(sbody) < 100:
            continue
        pages_crawled.append(sub_final)
        sections.append(
            f"PAGE ({sub_final}):\nTITLE: {stitle}\nDESCRIPTION: {sdesc}\nHEADINGS: {sheads}\nTEXT: {sbody[:2200]}"
        )

    result = {
        "text": "\n\n".join(sections)[:12000],
        "ingestion_status": ingestion_status,
        "pages_crawled": pages_crawled,
        "js_rendered": js_rendered,
    }
    if cache is not None:
        cache.set(cache.make_key("site_crawl_v1", url, max_pages), result)
    return result


class Archive:
    """
    Hybrid Reddit discovery client:
    - PullPush (primary global Reddit search)
    - Bing/Google site:reddit.com (fallback global search)
    - Arctic Shift (subreddit pagination, subreddit discovery, comments, author context)
    """

    def __init__(self, cache=None) -> None:
        self.s = requests.Session()
        self.s.headers["User-Agent"] = DEFAULT_USER_AGENT
        self.errors: set[str] = set()
        self.cache = cache
        self.comments_supported: Optional[bool] = None
        self.pullpush_supported: Optional[bool] = None

    def _get(self, path: str, params: dict[str, Any], tries: int = 3) -> tuple[Optional[Any], Optional[str]]:
        for attempt in range(tries):
            try:
                r = self.s.get(ARCTIC + path, params=params, timeout=45)
            except requests.RequestException as e:
                err_msg = f"network error: {e.__class__.__name__}"
                self.errors.add(err_msg)
                time.sleep(1.5 * (attempt + 1))
                if attempt == tries - 1:
                    return None, err_msg
                continue
            if r.status_code == 429:
                try:
                    wait = float(r.headers.get("X-RateLimit-Reset", 5))
                except ValueError:
                    wait = 5
                time.sleep(min(wait, 20))
                continue
            try:
                data = r.json()
            except ValueError:
                err_msg = f"HTTP {r.status_code}, not JSON"
                self.errors.add(err_msg)
                return None, err_msg
            err = data.get("error") if isinstance(data, dict) else None
            if r.status_code != 200 or err:
                msg = str(err or r.text)[:100]
                msg_l = msg.lower()
                if "timed out" in msg_l or "timeout" in msg_l or "slow down" in msg_l:
                    if attempt < tries - 1:
                        time.sleep(2.5 * (attempt + 1))
                        continue
                err_msg = f"HTTP {r.status_code}: {msg}"
                self.errors.add(err_msg)
                return None, err_msg
            time.sleep(0.9)
            return data, None
        return None, "max_retries_exceeded"

    def sub_members(self, name: str) -> Optional[int]:
        data, _ = self._get("/subreddits/search", {"subreddit": name, "limit": 1}, tries=2)
        if data is None:
            return None
        items = data.get("data", []) if isinstance(data, dict) else data
        return (items[0].get("subscribers") or 1) if items else 0

    def search_subreddits(self, prefix: str, limit: int = 15, min_members: int = 3000) -> list[tuple[str, int]]:
        data, _ = self._get("/subreddits/search", {"subreddit_prefix": prefix, "limit": limit}, tries=2)
        if not data:
            return []
        items = data.get("data", []) if isinstance(data, dict) else data
        if not isinstance(items, list):
            return []
        out = []
        for it in items:
            name = it.get("display_name") or it.get("subreddit") or ""
            subs = it.get("subscribers") or 0
            if name and subs >= min_members:
                out.append((name, subs))
        out.sort(key=lambda x: -x[1])
        return out

    def _search_pullpush(
        self,
        query: str,
        lookback_days: int = 30,
        max_pages: int = 2,
        max_posts_cap: int = 150,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if self.pullpush_supported is False:
            return [], ["pullpush_unavailable"]

        now_ts = time.time()
        cutoff = int(now_ts - lookback_days * 86400)
        before = None
        all_items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        errors: list[str] = []

        for _ in range(max_pages):
            if len(all_items) >= max_posts_cap:
                break
            params: dict[str, Any] = {
                "q": query,
                "after": cutoff,
                "size": 100,
                "sort": "desc",
                "sort_type": "created_utc",
            }
            if before is not None:
                params["before"] = before
            try:
                r = self.s.get(PULLPUSH_SUBMISSIONS, params=params, timeout=30)
                if r.status_code == 429:
                    errors.append("pullpush_http_429")
                    break
                if r.status_code >= 500:
                    self.pullpush_supported = False
                    errors.append(f"pullpush_http_{r.status_code}")
                    break
                if r.status_code >= 400:
                    errors.append(f"pullpush_http_{r.status_code}")
                    break
                data = r.json()
                items = data.get("data", []) if isinstance(data, dict) else (data or [])
                if not isinstance(items, list) or not items:
                    break
                for it in items:
                    pid = str(it.get("id") or "")
                    if pid and pid not in seen_ids:
                        seen_ids.add(pid)
                        all_items.append(it)
                oldest = min((float(d.get("created_utc", cutoff) or cutoff) for d in items), default=cutoff)
                if len(items) < 100 or oldest <= cutoff:
                    break
                before = int(oldest) - 1
                time.sleep(0.8)
            except (requests.RequestException, ValueError) as exc:
                errors.append(f"pullpush_error:{exc.__class__.__name__}")
                break

        return all_items[:max_posts_cap], errors

    def _search_pullpush_subreddit(
        self,
        sub: str,
        lookback_days: int = 30,
        max_pages: int = 2,
        max_posts_cap: int = 200,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if self.pullpush_supported is False:
            return [], ["pullpush_unavailable"]
        cutoff = int(time.time() - lookback_days * 86400)
        before = None
        all_items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        errors: list[str] = []
        for _ in range(max_pages):
            if len(all_items) >= max_posts_cap:
                break
            params: dict[str, Any] = {
                "subreddit": sub,
                "after": cutoff,
                "size": 100,
                "sort": "desc",
                "sort_type": "created_utc",
            }
            if before is not None:
                params["before"] = before
            try:
                r = self.s.get(PULLPUSH_SUBMISSIONS, params=params, timeout=30)
                if r.status_code >= 400:
                    errors.append(f"pullpush_sub_http_{r.status_code}")
                    break
                data = r.json()
                items = data.get("data", []) if isinstance(data, dict) else (data or [])
                if not isinstance(items, list) or not items:
                    break
                for it in items:
                    pid = str(it.get("id") or "")
                    if pid and pid not in seen_ids:
                        seen_ids.add(pid)
                        all_items.append(it)
                oldest = min((float(d.get("created_utc", cutoff) or cutoff) for d in items), default=cutoff)
                if len(items) < 100 or oldest <= cutoff:
                    break
                before = int(oldest) - 1
                time.sleep(0.8)
            except (requests.RequestException, ValueError) as exc:
                errors.append(f"pullpush_sub_error:{exc.__class__.__name__}")
                break
        return all_items[:max_posts_cap], errors

    def _search_web_reddit_fallback(self, query: str, lookback_days: int = 30) -> tuple[list[dict[str, Any]], list[str]]:
        """
        Fallback global search via Bing / Google `site:reddit.com` using SSRF-safe fetcher.
        Extracts Reddit post IDs and enriches via Arctic Shift where available.
        """
        q_enc = quote_plus(f"site:reddit.com {query}")
        endpoints = [
            ("bing", f"https://www.bing.com/search?q={q_enc}"),
            ("google", f"https://www.google.com/search?q={q_enc}"),
        ]
        found_posts: dict[str, dict[str, Any]] = {}
        errors: list[str] = []
        now_ts = time.time()

        for engine, url in endpoints:
            html, err, _ = safe_fetch_url(url, user_agent=BROWSER_UA)
            if err or not html:
                errors.append(f"{engine}:{err or 'empty'}")
                continue
            soup = BeautifulSoup(html, "html.parser")
            for a in soup.find_all("a", href=True):
                href = str(a["href"])
                m = _REDDIT_COMMENT_URL_RE.search(href)
                if not m:
                    continue
                sub, pid = m.group(1), m.group(2)
                if pid in found_posts:
                    continue
                title = a.get_text(" ", strip=True) or f"Reddit discussion in r/{sub}"
                found_posts[pid] = {
                    "id": pid,
                    "title": title[:240],
                    "selftext": title,
                    "subreddit": sub,
                    "author": "web_discovered",
                    "created_utc": now_ts - 86400,
                    "score": 0,
                    "num_comments": 0,
                    "url": f"https://www.reddit.com/r/{sub}/comments/{pid}/",
                }
            if found_posts:
                break

        # Attempt Arctic Shift enrichment for discovered IDs if supported
        if found_posts:
            ids_param = ",".join(list(found_posts.keys())[:25])
            data, err = self._get("/posts/search", {"ids": ids_param, "fields": FIELDS}, tries=1)
            if data and not err:
                items = data.get("data", []) if isinstance(data, dict) else (data or [])
                for it in items:
                    pid = str(it.get("id") or "")
                    if pid in found_posts and (it.get("author") or "").strip():
                        found_posts[pid] = it

        return list(found_posts.values()), errors

    def search_posts_global(
        self,
        query: str,
        lookback_days: int = 30,
        max_pages: int = 2,
        max_posts_cap: int = 150,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """
        Global Reddit search: tries PullPush first, then falls back to Bing/Google site:reddit.com
        (enriched with Arctic Shift when possible).
        """
        now_ts = time.time()
        items, pp_errors = self._search_pullpush(
            query, lookback_days=lookback_days, max_pages=max_pages, max_posts_cap=max_posts_cap
        )
        provider_used = "pullpush"
        all_errors = list(pp_errors)

        if not items:
            web_items, web_errors = self._search_web_reddit_fallback(query, lookback_days=lookback_days)
            if web_items:
                items = web_items
                provider_used = "web_search_arctic_shift"
            all_errors.extend(web_errors)

        latest_ts = max((float(d.get("created_utc", 0) or 0) for d in items), default=0.0)
        oldest_ts = min((float(d.get("created_utc", 0) or 0) for d in items), default=0.0)
        covered_span = (now_ts - oldest_ts) if oldest_ts else 0.0
        coverage_pct = min(100.0, round((covered_span / max(1.0, lookback_days * 86400)) * 100.0, 1)) if items else 0.0
        freshness_status = (
            "unavailable" if all_errors and not items
            else "empty" if not items
            else "stale" if (now_ts - latest_ts) > 7 * 86400
            else "fresh"
        )
        freshness = {
            "provider": provider_used,
            "target": f"global_query:{query}",
            "last_successful_retrieval": _utc_now_iso() if items else None,
            "latest_post_ts": latest_ts or None,
            "requested_window_days": lookback_days,
            "actual_coverage_pct": coverage_pct,
            "errors": all_errors,
            "freshness_status": freshness_status,
            "items_returned": len(items),
        }
        return items[:max_posts_cap], freshness

    def posts_paginated(
        self,
        sub: str,
        lookback_days: int = 30,
        max_pages: int = 4,
        max_posts_cap: int = 400,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Time-aware pagination for a subreddit via Arctic Shift up to cutoff or safety cap."""
        now_ts = time.time()
        cutoff = int(now_ts - lookback_days * 86400)
        all_items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        before = None
        sub_errors: list[str] = []

        for _ in range(max_pages):
            if len(all_items) >= max_posts_cap:
                break
            params: dict[str, Any] = {
                "subreddit": sub,
                "after": cutoff,
                "sort": "desc",
                "limit": 100,
                "fields": FIELDS,
            }
            if before is not None:
                params["before"] = before
            data, err = self._get("/posts/search", params)
            if err:
                sub_errors.append(err)
                break
            items = data.get("data", []) if isinstance(data, dict) else (data or [])
            if not isinstance(items, list) or not items:
                break
            for it in items:
                pid = it.get("id")
                if pid and pid not in seen_ids:
                    seen_ids.add(pid)
                    all_items.append(it)
            oldest = min((d.get("created_utc", cutoff) for d in items), default=cutoff)
            if len(items) < 100 or oldest <= cutoff:
                break
            before = int(oldest) - 1

        provider_used = "arctic_shift"
        if not all_items and sub_errors:
            # Fallback to PullPush subreddit search when Arctic Shift is down (e.g. HTTP 530)
            pp_items, pp_errs = self._search_pullpush_subreddit(
                sub, lookback_days=lookback_days, max_pages=min(2, max_pages), max_posts_cap=max_posts_cap
            )
            if pp_items:
                all_items = pp_items
                provider_used = "pullpush_sub_fallback"
            sub_errors.extend(pp_errs)

        latest_ts = max((d.get("created_utc", 0) for d in all_items), default=0)
        oldest_ts = min((d.get("created_utc", 0) for d in all_items), default=0)
        covered_span = (now_ts - oldest_ts) if oldest_ts else 0.0
        coverage_pct = min(100.0, round((covered_span / max(1.0, lookback_days * 86400)) * 100.0, 1)) if all_items else 0.0
        freshness_status = (
            "unavailable" if sub_errors and not all_items
            else "empty" if not all_items
            else "stale" if (now_ts - latest_ts) > 7 * 86400
            else "fresh"
        )
        freshness = {
            "provider": provider_used,
            "target": f"r/{sub}",
            "last_successful_retrieval": _utc_now_iso() if all_items else None,
            "latest_post_ts": latest_ts or None,
            "requested_window_days": lookback_days,
            "actual_coverage_pct": coverage_pct,
            "errors": sub_errors,
            "freshness_status": freshness_status,
            "items_returned": len(all_items),
        }
        return all_items[:max_posts_cap], freshness

    def fetch_comments_for_post(
        self, post_id: str, limit: int = 25
    ) -> tuple[list[dict[str, Any]], str]:
        if self.comments_supported is False:
            return [], "comments_endpoint_unsupported"

        if self.cache is not None:
            ckey = self.cache.make_key("comments_v1", post_id, limit)
            cached = self.cache.get(ckey, ttl_seconds=3600)
            if cached is not None:
                return cached, "cached"

        data, err = self._get(
            "/comments/search",
            {"link_id": f"t3_{post_id}", "limit": limit, "sort": "desc", "fields": COMMENT_FIELDS},
            tries=2,
        )
        if err and ("404" in err or "422" in err):
            data, err = self._get(
                "/comments/search",
                {"link_id": post_id, "limit": limit, "sort": "desc", "fields": COMMENT_FIELDS},
                tries=1,
            )
        if err:
            if "404" in err:
                self.comments_supported = False
                return [], "comments_endpoint_unsupported"
            return [], f"comments_error:{err}"

        self.comments_supported = True
        items = data.get("data", []) if isinstance(data, dict) else (data or [])
        if not isinstance(items, list):
            items = []
        if self.cache is not None:
            self.cache.set(self.cache.make_key("comments_v1", post_id, limit), items)
        return items, "ok"

    def fetch_author_context(self, author: str, limit: int = 8) -> dict[str, Any]:
        clean_author = (author or "").strip()
        if not clean_author or clean_author in ("[deleted]", "AutoModerator", "web_discovered"):
            return {"author": clean_author, "status": "unavailable", "signals": [], "references": []}

        if self.cache is not None:
            ckey = self.cache.make_key("author_ctx_v1", clean_author.lower(), limit)
            cached = self.cache.get(ckey, ttl_seconds=21600)
            if cached is not None:
                return cached

        data, err = self._get(
            "/posts/search",
            {"author": clean_author, "sort": "desc", "limit": limit, "fields": "id,title,selftext,subreddit,created_utc"},
            tries=1,
        )
        if err or not data:
            return {"author": clean_author, "status": "unavailable", "signals": [], "references": []}

        items = data.get("data", []) if isinstance(data, dict) else (data or [])
        signals: list[str] = []
        refs: list[dict[str, str]] = []
        promo_hits = 0
        agency_hits = 0
        for it in items[:limit]:
            pid = it.get("id", "")
            text = f"{it.get('title', '')} {it.get('selftext', '')[:400]}".lower()
            if any(w in text for w in ("our agency", "we help clients", "dm me", "book a call", "my saas", "i built")):
                promo_hits += 1
            if any(w in text for w in ("freelance", "consulting", "done-for-you", "retainer")):
                agency_hits += 1
            if pid:
                refs.append({"id": pid, "subreddit": it.get("subreddit", ""), "title": (it.get("title") or "")[:120]})

        if promo_hits >= 2:
            signals.append("repeated_self_promotion")
        if agency_hits >= 2:
            signals.append("agency_or_consultant_activity")

        ctx = {
            "author": clean_author,
            "status": "ok",
            "recent_post_count": len(items),
            "signals": signals,
            "references": refs[:5],
        }
        if self.cache is not None:
            self.cache.set(self.cache.make_key("author_ctx_v1", clean_author.lower(), limit), ctx)
        return ctx

    def fetch_subreddit_rules(self, subreddit: str) -> dict[str, Any]:
        sub = (subreddit or "").strip().replace("r/", "")
        if not sub:
            return {
                "subreddit": "",
                "promotion_policy": "unknown",
                "required_flair": "",
                "rule_summary": "",
                "rule_source": "",
                "last_checked": _utc_now_iso(),
            }

        if self.cache is not None:
            ckey = self.cache.make_key("sub_rules_v1", sub.lower())
            cached = self.cache.get(ckey, ttl_seconds=86400)
            if cached is not None:
                return cached

        rules_url = f"https://www.reddit.com/r/{sub}/about/rules.json"
        text, err, _ = safe_fetch_url(rules_url, user_agent=BROWSER_UA)
        policy = "unknown"
        summary_parts: list[str] = []
        if text and not err:
            try:
                rules = (json.loads(text) or {}).get("rules") or []
                for r in rules[:10]:
                    short = str(r.get("short_name") or "").strip()
                    desc = str(r.get("description") or "").strip()
                    combined = f"{short}: {desc}"
                    if _PROMO_PROHIBITED_RE.search(combined):
                        policy = "prohibited"
                    elif _PROMO_RESTRICTED_RE.search(combined) and policy != "prohibited":
                        policy = "restricted"
                    if short:
                        summary_parts.append(short)
                if rules and policy == "unknown":
                    policy = "allowed"
            except (ValueError, TypeError):
                policy = "unknown"

        result = {
            "subreddit": sub,
            "promotion_policy": policy,
            "required_flair": "",
            "rule_summary": "; ".join(summary_parts[:5]),
            "rule_source": rules_url if not err else "",
            "last_checked": _utc_now_iso(),
        }
        if self.cache is not None:
            self.cache.set(self.cache.make_key("sub_rules_v1", sub.lower()), result)
        return result


def analyze_thread_state(post: dict[str, Any], comments: list[dict[str, Any]]) -> dict[str, Any]:
    op = (post.get("author") or "").strip().lower()
    op_solved = False
    competitor_answered = False
    for c in comments:
        c_author = (c.get("author") or "").strip().lower()
        c_body = (c.get("body") or "").lower()
        if c_author and c_author == op and _SOLVED_RE.search(c_body):
            op_solved = True
        if any(w in c_body for w in ("we built", "check out our", "i'm the founder of", "try our tool")):
            competitor_answered = True
    return {
        "comment_count": len(comments),
        "op_solved": op_solved,
        "competitor_answered": competitor_answered,
        "still_actionable": not op_solved,
    }
