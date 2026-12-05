from __future__ import annotations

import re
import time
from typing import Any, Optional
import requests

from product_profile import detect_competitors_in_text

ARCTIC_BASE = "https://arctic-shift.photon-reddit.com/api"
PULLPUSH_SUB_URL = "https://api.pullpush.io/reddit/search/submission/"
PULLPUSH_COMMENT_URL = "https://api.pullpush.io/reddit/search/comment/"

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
POST_FIELDS = "id,title,selftext,subreddit,author,created_utc,score,num_comments,url"
COMMENT_FIELDS = "id,author,body,created_utc,score,parent_id,link_id,subreddit,permalink"
REDDIT_POST_URL_RE = re.compile(
    r"https?://(?:www\.|old\.)?reddit\.com/r/([^/]+)/comments/([a-z0-9]+)", re.I
)
BUYER_INTENT_HINT_RE = re.compile(
    r"\b(looking for|recommend|alternative|switching|switch from|best tool|frustrated|hate|ban|restricted|anyone using|what tool)\b",
    re.I,
)


def _clean_link_id(raw_link_id: str) -> str:
    s = str(raw_link_id or "").strip()
    return s[3:] if s.startswith("t3_") else s


def _clean_parent_id(raw_parent_id: str) -> tuple[str, str]:
    s = str(raw_parent_id or "").strip()
    if s.startswith("t1_"):
        return "comment", s[3:]
    if s.startswith("t3_"):
        return "post", s[3:]
    return "unknown", s


class ObservableArcticClient:
    """Arctic Shift client with full request/retry/pagination/empty-vs-error logging."""

    def __init__(self, audit: Any = None, lookback_days: int = 30, min_members: int = 3000) -> None:
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "lead-finder/0.8 (research script)"
        self.audit = audit
        self.lookback_days = lookback_days
        self.min_members = min_members
        self.errors: set[str] = set()
        self._resp_seq = 0

    def _log_activity(self, **kwargs: Any) -> None:
        if self.audit is not None:
            self.audit.log_provider_activity(kwargs)

    def _save_snapshot(self, label: str, payload: Any) -> None:
        if self.audit is not None:
            self._resp_seq += 1
            self.audit.save_provider_response(f"{self._resp_seq:04d}_{label}", payload)

    def _get(
        self,
        path: str,
        params: dict[str, Any],
        tries: int = 3,
        target_label: str = "",
        pagination_cursor: str = "",
    ) -> Optional[Any]:
        for attempt in range(tries):
            status_code = None
            try:
                r = self.s.get(ARCTIC_BASE + path, params=params, timeout=60)
                status_code = r.status_code
            except requests.RequestException as exc:
                err_msg = f"network error: {exc.__class__.__name__}"
                self.errors.add(err_msg)
                self._log_activity(
                    provider="arctic_shift",
                    endpoint=path,
                    target=target_label,
                    http_status=None,
                    outcome="failed",
                    response_count=0,
                    pagination_cursor=pagination_cursor,
                    retry_attempt=attempt,
                    fallback_decision="retry" if attempt < tries - 1 else "abort",
                    error_message=err_msg,
                )
                time.sleep(2 * (attempt + 1))
                continue

            if r.status_code == 429:
                try:
                    wait = float(r.headers.get("X-RateLimit-Reset", 5))
                except ValueError:
                    wait = 5.0
                self._log_activity(
                    provider="arctic_shift",
                    endpoint=path,
                    target=target_label,
                    http_status=429,
                    outcome="failed",
                    response_count=0,
                    pagination_cursor=pagination_cursor,
                    retry_attempt=attempt,
                    fallback_decision=f"wait_{min(wait, 30):.0f}s_and_retry",
                    error_message="rate_limit_429",
                )
                time.sleep(min(wait, 30.0))
                continue

            try:
                data = r.json()
            except ValueError:
                err_msg = f"HTTP {r.status_code}, not JSON"
                self.errors.add(err_msg)
                self._log_activity(
                    provider="arctic_shift",
                    endpoint=path,
                    target=target_label,
                    http_status=status_code,
                    outcome="failed",
                    response_count=0,
                    pagination_cursor=pagination_cursor,
                    retry_attempt=attempt,
                    fallback_decision="abort",
                    error_message=err_msg,
                )
                return None

            err = data.get("error") if isinstance(data, dict) else None
            if r.status_code != 200 or err:
                msg = str(err or r.text)[:120]
                msg_l = msg.lower()
                will_retry = ("timed out" in msg_l or "timeout" in msg_l or "slow down" in msg_l) and attempt < tries - 1
                self._log_activity(
                    provider="arctic_shift",
                    endpoint=path,
                    target=target_label,
                    http_status=status_code,
                    outcome="failed",
                    response_count=0,
                    pagination_cursor=pagination_cursor,
                    retry_attempt=attempt,
                    fallback_decision="retry" if will_retry else "abort",
                    error_message=msg,
                )
                if will_retry:
                    time.sleep(3 * (attempt + 1))
                    continue
                self.errors.add(f"HTTP {r.status_code}: {msg}")
                return None

            items = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            count = len(items) if isinstance(items, list) else (1 if items else 0)
            self._log_activity(
                provider="arctic_shift",
                endpoint=path,
                target=target_label,
                http_status=status_code,
                outcome="ok_with_results" if count > 0 else "ok_empty",
                response_count=count,
                pagination_cursor=pagination_cursor,
                retry_attempt=attempt,
                fallback_decision="none",
                error_message="",
            )
            self._save_snapshot(f"arctic_{path.strip('/').replace('/', '_')}_{target_label}", {"params": params, "count": count, "sample": items[:5] if isinstance(items, list) else items})
            time.sleep(1.0)
            return data
        return None

    def sub_members(self, name: str) -> Optional[int]:
        data = self._get("/subreddits/search", {"subreddit": name, "limit": 1}, tries=2, target_label=f"sub:{name}")
        if data is None:
            return None
        items = data.get("data", []) if isinstance(data, dict) else data
        return (items[0].get("subscribers") or 1) if items else 0

    def search_subreddits(self, prefix: str, limit: int = 15) -> list[tuple[str, int]]:
        data = self._get("/subreddits/search", {"subreddit_prefix": prefix, "limit": limit}, tries=2, target_label=f"prefix:{prefix}")
        if not data:
            return []
        items = data.get("data", []) if isinstance(data, dict) else data
        if not isinstance(items, list):
            return []
        out = []
        for it in items:
            name = it.get("display_name") or it.get("subreddit") or ""
            subs = it.get("subscribers") or 0
            if name and subs >= self.min_members:
                out.append((name, subs))
        out.sort(key=lambda x: -x[1])
        return out

    def posts_paginated(self, sub: str, pages: int = 2) -> list[dict[str, Any]]:
        cutoff = int(time.time() - self.lookback_days * 86400)
        all_items: list[dict[str, Any]] = []
        before: Optional[int] = None
        for page_idx in range(pages):
            params: dict[str, Any] = {
                "subreddit": sub,
                "after": cutoff,
                "sort": "desc",
                "limit": 100,
                "fields": POST_FIELDS,
            }
            if before is not None:
                params["before"] = before
            data = self._get(
                "/posts/search",
                params,
                target_label=f"r/{sub}:p{page_idx + 1}",
                pagination_cursor=str(before or "initial"),
            )
            items = data.get("data", []) if isinstance(data, dict) else (data or [])
            if not isinstance(items, list) or not items:
                break
            for it in items:
                it["_provider"] = "arctic_shift"
            all_items.extend(items)
            oldest = min((d.get("created_utc", cutoff) for d in items), default=cutoff)
            if len(items) < 100 or oldest <= cutoff:
                break
            before = int(oldest) - 1
        return all_items

    def comments_for_post(self, post_id: str, pages: int = 2, limit: int = 100) -> list[dict[str, Any]]:
        """Retrieve comments for a specific submission via Arctic Shift /comments/search (requires t3_ prefix)."""
        clean_id = str(post_id or "").strip()
        fullname = clean_id if clean_id.startswith("t3_") else f"t3_{clean_id}"
        all_items: list[dict[str, Any]] = []
        before: Optional[int] = None
        for page_idx in range(pages):
            params: dict[str, Any] = {
                "link_id": fullname,
                "sort": "desc",
                "limit": limit,
            }
            if before is not None:
                params["before"] = before
            data = self._get(
                "/comments/search",
                params,
                tries=2,
                target_label=f"comments:{post_id}:p{page_idx + 1}",
                pagination_cursor=str(before or "initial"),
            )
            items = data.get("data", []) if isinstance(data, dict) else (data or [])
            if not isinstance(items, list) or not items:
                break
            for it in items:
                it["_provider"] = "arctic_shift"
            all_items.extend(items)
            if len(items) < limit:
                break
            oldest = min((d.get("created_utc", 0) for d in items if d.get("created_utc")), default=0)
            if not oldest:
                break
            before = int(oldest) - 1
        return all_items


def pullpush_global_search(
    queries: list[str],
    lookback_days: int,
    errors_set: set[str],
    audit: Any = None,
    limit_per_query: int = 25,
) -> list[dict[str, Any]]:
    cutoff = int(time.time() - lookback_days * 86400)
    session = requests.Session()
    session.headers["User-Agent"] = "lead-finder/0.8 (research script)"
    items: list[dict[str, Any]] = []

    for q in queries:
        q = (q or "").strip()
        if not q:
            continue
        for attempt in range(3):
            try:
                r = session.get(
                    PULLPUSH_SUB_URL,
                    params={"q": q, "after": cutoff, "size": limit_per_query, "sort": "desc"},
                    timeout=20,
                )
                if r.status_code in (429, 500, 502, 503, 504):
                    if audit:
                        audit.log_provider_activity({
                            "provider": "pullpush",
                            "endpoint": "/reddit/search/submission/",
                            "target": q,
                            "http_status": r.status_code,
                            "outcome": "failed",
                            "response_count": 0,
                            "retry_attempt": attempt,
                            "fallback_decision": "retry" if attempt < 2 else "fallback_to_google_bing",
                            "error_message": f"HTTP {r.status_code}",
                        })
                    if attempt < 2:
                        time.sleep(min(30.0, 3.0 * (attempt + 1)))
                        continue
                    errors_set.add(f"pullpush HTTP {r.status_code} ({q})")
                    break
                if r.status_code != 200:
                    err = f"pullpush HTTP {r.status_code} ({q})"
                    errors_set.add(err)
                    if audit:
                        audit.log_provider_activity({
                            "provider": "pullpush",
                            "endpoint": "/reddit/search/submission/",
                            "target": q,
                            "http_status": r.status_code,
                            "outcome": "failed",
                            "response_count": 0,
                            "retry_attempt": attempt,
                            "fallback_decision": "fallback_to_google_bing",
                            "error_message": err,
                        })
                    break

                data = r.json().get("data", [])
                count = len(data) if isinstance(data, list) else 0
                if audit:
                    audit.log_provider_activity({
                        "provider": "pullpush",
                        "endpoint": "/reddit/search/submission/",
                        "target": q,
                        "http_status": 200,
                        "outcome": "ok_with_results" if count > 0 else "ok_empty",
                        "response_count": count,
                        "retry_attempt": attempt,
                        "fallback_decision": "none" if count > 0 else "continue_with_google_bing",
                        "error_message": "",
                    })
                if isinstance(data, list):
                    for d in data:
                        d["_provider"] = "pullpush"
                    items.extend(data)
                break
            except Exception as exc:
                err = f"pullpush error ({q}): {exc.__class__.__name__}"
                if audit:
                    audit.log_provider_activity({
                        "provider": "pullpush",
                        "endpoint": "/reddit/search/submission/",
                        "target": q,
                        "http_status": None,
                        "outcome": "failed",
                        "response_count": 0,
                        "retry_attempt": attempt,
                        "fallback_decision": "retry" if attempt < 2 else "fallback_to_google_bing",
                        "error_message": err,
                    })
                if attempt == 2:
                    errors_set.add(err)
                else:
                    time.sleep(2.0 * (attempt + 1))
    return items


def google_bing_reddit_search(
    queries: list[str],
    arc: ObservableArcticClient,
    errors_set: set[str],
    audit: Any = None,
    limit_per_query: int = 10,
) -> list[dict[str, Any]]:
    session = requests.Session()
    session.headers["User-Agent"] = BROWSER_UA
    post_ids: list[str] = []

    for q in queries:
        q = (q or "").strip()
        if not q:
            continue
        scoped = f"site:reddit.com/r/ {q}"
        found: list[str] = []
        for engine_name, engine_url in [
            ("bing", "https://www.bing.com/search"),
            ("google", "https://www.google.com/search"),
        ]:
            for attempt in range(2):
                try:
                    r = session.get(engine_url, params={"q": scoped, "count": limit_per_query}, timeout=15)
                    if r.status_code in (429, 503):
                        if audit:
                            audit.log_provider_activity({
                                "provider": engine_name,
                                "endpoint": "/search",
                                "target": q,
                                "http_status": r.status_code,
                                "outcome": "failed",
                                "response_count": 0,
                                "retry_attempt": attempt,
                                "fallback_decision": "retry" if attempt == 0 else "next_engine",
                                "error_message": f"HTTP {r.status_code}",
                            })
                        if attempt == 0:
                            time.sleep(4.0)
                            continue
                        errors_set.add(f"{engine_name} HTTP {r.status_code} ({q})")
                        break
                    if r.status_code != 200:
                        errors_set.add(f"{engine_name} HTTP {r.status_code} ({q})")
                        if audit:
                            audit.log_provider_activity({
                                "provider": engine_name,
                                "endpoint": "/search",
                                "target": q,
                                "http_status": r.status_code,
                                "outcome": "failed",
                                "response_count": 0,
                                "retry_attempt": attempt,
                                "fallback_decision": "next_engine",
                                "error_message": f"HTTP {r.status_code}",
                            })
                        break
                    matches = REDDIT_POST_URL_RE.findall(r.text)
                    found = [pid for _sub, pid in matches[:limit_per_query]] if matches else []
                    if audit:
                        audit.log_provider_activity({
                            "provider": engine_name,
                            "endpoint": "/search",
                            "target": q,
                            "http_status": 200,
                            "outcome": "ok_with_results" if found else "ok_empty",
                            "response_count": len(found),
                            "retry_attempt": attempt,
                            "fallback_decision": "none" if found else "next_engine",
                            "error_message": "",
                        })
                    break
                except Exception as exc:
                    err = f"{engine_name} error ({q}): {exc.__class__.__name__}"
                    if audit:
                        audit.log_provider_activity({
                            "provider": engine_name,
                            "endpoint": "/search",
                            "target": q,
                            "http_status": None,
                            "outcome": "failed",
                            "response_count": 0,
                            "retry_attempt": attempt,
                            "fallback_decision": "retry" if attempt == 0 else "next_engine",
                            "error_message": err,
                        })
                    if attempt == 1:
                        errors_set.add(err)
                    else:
                        time.sleep(2.0)
            if found:
                break
        post_ids.extend(found)

    unique_ids = list(dict.fromkeys(post_ids))
    if not unique_ids:
        return []

    hydrated: list[dict[str, Any]] = []
    for i in range(0, len(unique_ids), 50):
        chunk = unique_ids[i:i + 50]
        data = arc._get("/posts/ids", {"ids": ",".join(chunk)}, tries=2, target_label=f"hydrate:{len(chunk)}")
        items = data.get("data", []) if isinstance(data, dict) else (data or [])
        if isinstance(items, list):
            for d in items:
                d["_provider"] = "google_bing"
            hydrated.extend(items)
    return hydrated


def select_threads_for_comments(
    posts: list[dict[str, Any]],
    competitor_db: list[dict[str, Any]],
    max_threads: int = 30,
) -> list[dict[str, Any]]:
    """
    Prioritize threads for comment retrieval based on:
    1. Competitor mentions, 2. Buying intent / explicit demand,
    3. Relevant product problem discussion, 4. Comment activity (num_comments).
    Does NOT require the parent post itself to pass qualification first.
    """
    scored: list[tuple[float, dict[str, Any]]] = []
    for p in posts:
        num_comments = int(p.get("num_comments") or 0)
        if num_comments <= 0:
            continue
        text = f"{p.get('title', '')} {p.get('body', '')[:1200]}"
        comp_hits = detect_competitors_in_text(text, competitor_db)
        intent_hits = len(BUYER_INTENT_HINT_RE.findall(text))
        priority = (
            (3.0 if comp_hits else 0.0)
            + min(3.0, intent_hits * 1.5)
            + min(2.0, num_comments / 20.0)
            + (1.0 if "?" in (p.get("title") or "") else 0.0)
        )
        if priority > 0.5 or num_comments >= 5:
            scored.append((priority, p))

    scored.sort(key=lambda x: (-x[0], -(x[1].get("created") or 0)))
    return [p for _, p in scored[:max_threads]]


def build_comment_candidates(
    arc: ObservableArcticClient,
    threads: list[dict[str, Any]],
    own_host: str = "",
    audit: Any = None,
    pages_per_thread: int = 1,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Fetch comments for prioritized threads, retain parent post + ancestor context,
    preserve commenter identity & timestamp independently, and return (raw_comments, normalized_comments).
    """
    raw_comments: list[dict[str, Any]] = []
    normalized_comments: list[dict[str, Any]] = []
    seen_cids: set[str] = set()

    for post in threads:
        post_id = str(post["id"])
        fetched = arc.comments_for_post(post_id, pages=pages_per_thread)
        if not fetched:
            continue
        raw_comments.extend(fetched)

        by_id = {str(c.get("id")): c for c in fetched if c.get("id")}
        for c in fetched:
            cid = str(c.get("id") or "").strip()
            if not cid or cid in seen_cids:
                continue
            seen_cids.add(cid)

            author = str(c.get("author") or "").strip()
            body = str(c.get("body") or "").strip()
            if author in ("", "[deleted]", "AutoModerator") or body in ("", "[removed]", "[deleted]"):
                if audit:
                    audit.update_journey(
                        f"c_{cid}",
                        source_type="comment",
                        stage_updates={"fetched": True, "normalized": True},
                        rejection_reason="deleted_or_removed_comment",
                    )
                continue
            if len(body) < 20:
                if audit:
                    audit.update_journey(
                        f"c_{cid}",
                        source_type="comment",
                        stage_updates={"fetched": True, "normalized": True},
                        rejection_reason="comment_too_short",
                    )
                continue
            if own_host and own_host in body.lower():
                if audit:
                    audit.update_journey(
                        f"c_{cid}",
                        source_type="comment",
                        stage_updates={"fetched": True, "normalized": True},
                        rejection_reason="own_host_mention",
                    )
                continue

            parent_kind, parent_id = _clean_parent_id(c.get("parent_id", ""))
            ancestor_text = ""
            if parent_kind == "comment" and parent_id in by_id:
                anc = by_id[parent_id]
                ancestor_text = f"u/{anc.get('author', 'unknown')}: {str(anc.get('body', ''))[:400]}"

            permalink = c.get("permalink") or f"/r/{post.get('subreddit', '')}/comments/{post_id}/_/{cid}/"
            if permalink.startswith("/"):
                comment_url = f"https://www.reddit.com{permalink}"
            else:
                comment_url = str(permalink)

            created_ts = float(c.get("created_utc") or 0)
            norm = {
                "id": f"c_{cid}",
                "source_id": cid,
                "source_type": "comment",
                "parent_post_id": post_id,
                "parent_post_url": post.get("url") or f"https://www.reddit.com/comments/{post_id}/",
                "parent_post_title": post.get("title", ""),
                "parent_post_body": str(post.get("body", ""))[:1000],
                "parent_post_author": post.get("author", ""),
                "parent_post_created": float(post.get("created") or 0),
                "parent_comment_id": parent_id if parent_kind == "comment" else "",
                "ancestor_context": ancestor_text,
                "title": f"[Comment on] {post.get('title', '')}",
                "body": body,
                "subreddit": c.get("subreddit") or post.get("subreddit", ""),
                "author": author,
                "created": created_ts,
                "score_reddit": c.get("score", 0),
                "sim": 0.0,
                "url": comment_url,
                "source_provider": c.get("_provider", "arctic_shift"),
            }
            normalized_comments.append(norm)
            if audit:
                audit.update_journey(
                    norm["id"],
                    source_type="comment",
                    stage_updates={"fetched": True, "normalized": True, "deduplicated": True},
                )

    return raw_comments, normalized_comments
