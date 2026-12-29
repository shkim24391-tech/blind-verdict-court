#!/usr/bin/env python3
"""블라인드 결정장애 재판소 (Blind Verdict Court) — HTTP server.

Standard library only (http.server.ThreadingHTTPServer). Renders every page on
the server (SSR + per-page meta/OG/canonical), exposes a small JSON API that
proxies GenRank.com API v2 through ``genrank_client.GenRankClient`` (the API key
never leaves the server), and serves /robots.txt, /sitemap.xml, /og.png, /og.svg.

Run:
    GENRANK_API_KEY=grk_... PORT=8000 PUBLIC_BASE_URL=https://example.com python3 server.py
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import threading
import time
import xml.sax.saxutils as xmlutils
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

import court as C
import og as OG
import templates as T
from genrank_client import (
    GenRankClient,
    GenRankConfigError,
    GenRankError,
    GenRankGone,
    GenRankNotFound,
    GenRankRateLimited,
    GenRankResponseError,
    GenRankUnavailable,
)

VERSION = "1.0.0"
SERVICE = "blind-verdict-court"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


class Response:
    __slots__ = ("status", "body", "content_type", "headers")

    def __init__(self, status=200, body: bytes = b"", content_type="text/html; charset=utf-8", headers=None):
        self.status = status
        self.body = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.content_type = content_type
        self.headers = dict(headers or {})


def html_response(text: str, status: int = 200, headers=None) -> Response:
    return Response(status, text.encode("utf-8"), "text/html; charset=utf-8", headers)


def json_response(payload, status: int = 200, headers=None) -> Response:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    h = {"Cache-Control": "no-store"}
    if headers:
        h.update(headers)
    return Response(status, body, "application/json; charset=utf-8", h)


def error_json(status: int, code: str, message: str, headers=None) -> Response:
    return json_response({"ok": False, "error": {"code": code, "message": message}}, status=status, headers=headers)


def sanitize_name(raw, limit: int = 20) -> str:
    if raw is None:
        return ""
    s = _CTRL_RE.sub("", str(raw)).strip()
    s = " ".join(s.split())
    return s[:limit]


# --------------------------------------------------------------------------- #
# category index
# --------------------------------------------------------------------------- #
class CategoryIndex:
    def __init__(self, body: dict):
        self.meta = body.get("meta") or {}
        self.by_key: dict[str, dict] = {}
        for c in body.get("categories") or []:
            if not isinstance(c, dict):
                continue
            key = c.get("key")
            if not key:
                continue
            brands = c.get("brands") or 0
            questions = c.get("questions") or 0
            level = c.get("level") or 0
            playable = bool(brands >= 8 and level >= 2 and questions >= 1)
            leaders = []
            for l in c.get("leaders") or []:
                if isinstance(l, dict) and l.get("slug"):
                    leaders.append({"slug": l.get("slug"), "name": l.get("name") or l.get("slug"), "score": l.get("score")})
            self.by_key[key] = {
                "key": key,
                "name_ko": c.get("name_ko") or key,
                "name_en": c.get("name_en") or "",
                "level": level,
                "brands": brands,
                "questions": questions,
                "parent_key": c.get("parent_key"),
                "playable": playable,
                "leaders": leaders[:3],
            }
        self.playable = [c for c in self.by_key.values() if c["playable"]]
        self.playable.sort(key=lambda c: (-c["brands"], c["name_ko"]))

    def children(self, key: str):
        kids = [c for c in self.playable if c.get("parent_key") == key]
        kids.sort(key=lambda c: (-c["brands"], c["name_ko"]))
        return kids

    def search(self, q: str, limit: int = 24, offset: int = 0):
        ql = q.lower().strip()
        scored = []
        for c in self.playable:
            name = c["name_ko"].lower()
            en = (c.get("name_en") or "").lower()
            key = c["key"].lower()
            leaders = " ".join(l["name"] for l in c["leaders"]).lower()
            if ql in name:
                rank = 0 if name == ql else (1 if name.startswith(ql) else 2)
            elif ql in en or ql in key:
                rank = 3
            elif ql in leaders:
                rank = 4
            else:
                continue
            scored.append((rank, -c["brands"], c["name_ko"], c))
        scored.sort(key=lambda t: (t[0], t[1], t[2]))
        total = len(scored)
        items = [t[3] for t in scored[offset : offset + limit]]
        return items, total


# --------------------------------------------------------------------------- #
# application
# --------------------------------------------------------------------------- #
class CourtApp:
    def __init__(self, client: GenRankClient | None = None, base_url: str | None = None):
        self.client = client or GenRankClient()
        self.base_url = (base_url or os.environ.get("PUBLIC_BASE_URL") or "http://localhost:8000").rstrip("/")
        self._lock = threading.RLock()
        self._index: CategoryIndex | None = None
        self._index_at = 0.0
        self._models: list[str] | None = None
        self._models_at = 0.0
        self._og_cache: dict = {}
        self._og_cache_order: list = []

    # -- cached index / models ------------------------------------------- #
    def index(self) -> CategoryIndex:
        with self._lock:
            now = time.time()
            if self._index is not None and (now - self._index_at) < 6 * 3600:
                return self._index
            body = self.client.get_categories()
            self._index = CategoryIndex(body)
            self._index_at = now
            return self._index

    def try_index(self) -> CategoryIndex | None:
        try:
            return self.index()
        except GenRankError:
            with self._lock:
                return self._index

    def model_names(self) -> list[str]:
        with self._lock:
            now = time.time()
            if self._models is not None and (now - self._models_at) < 6 * 3600:
                return self._models
        try:
            body = self.client.get_models()
        except GenRankError:
            body = {"models": []}
        names = [str(m.get("name")) for m in (body.get("models") or []) if isinstance(m, dict) and m.get("name")]
        names.sort(key=lambda n: n)
        with self._lock:
            self._models = names[:6]
            self._models_at = time.time()
        return self._models

    # -- template context -------------------------------------------------- #
    def ctx(self, week=None, methodology=None) -> dict:
        ed = self.client.cached_edition()
        now = C.kst_now()
        weekday = "월화수목금토일"[now.weekday()]
        idx = self.try_index()
        return {
            "base": self.base_url,
            "week": week or ed.get("week_start"),
            "methodology": methodology or ed.get("methodology_version"),
            "today_label": f"{now.year}년 {now.month}월 {now.day}일 {weekday}요일",
            "today_iso": now.strftime("%Y-%m-%d"),
            "issue_no": f"{now.timetuple().tm_yday:03d}",
            "models": self.model_names(),
            "mode": self.client.mode,
            "playable_count": len(idx.playable) if idx else 493,
        }

    def error_page(self, status: int, title: str, message: str, detail: str | None = None, back_href: str = "/", back_label: str = "재판소 홈으로") -> Response:
        html_doc = T.error_page(ctx=self.ctx(), status=status, title=title, message=message, detail=detail, back_href=back_href, back_label=back_label)
        return html_response(html_doc, status=status)

    def client_error_response(self, exc: GenRankError, *, api: bool):
        status = exc.status if exc.status in (404, 410, 429, 503) else 503
        headers = {}
        if status == 429 and exc.retry_after:
            headers["Retry-After"] = str(int(exc.retry_after))
        if api:
            return error_json(status, exc.code, exc.message, headers)
        if isinstance(exc, GenRankNotFound):
            return self.error_page(404, "GenRank.com에서 찾을 수 없습니다", exc.message, detail=f"code: {exc.code}")
        if isinstance(exc, GenRankGone):
            return self.error_page(410, "인덱스에서 제거된 항목입니다", exc.message, detail=f"code: {exc.code}")
        if isinstance(exc, GenRankRateLimited):
            return self.error_page(429, "요청이 잠시 몰렸습니다", exc.message, detail=f"code: {exc.code}", back_href="/")
        title = "GenRank.com API가 지금 응답하지 않습니다" if isinstance(exc, (GenRankUnavailable, GenRankConfigError)) else "잠시 문제가 생겼습니다"
        if isinstance(exc, GenRankConfigError):
            exc = GenRankError("GenRank.com API 설정에 문제가 있어 데이터를 불러오지 못했습니다.", code="CONFIG_ERROR", status=503)
            title = "데이터를 불러오지 못했습니다"
        return self.error_page(status, title, exc.message, detail=f"code: {exc.code}", back_href="/")

    # ------------------------------------------------------------------ #
    # page handlers
    # ------------------------------------------------------------------ #
    def home(self) -> Response:
        try:
            idx = self.index()
        except GenRankError as exc:
            return self.client_error_response(exc, api=False)
        now = C.kst_now()
        date_str = C.kst_date_str(now)
        pick = C.FEATURED[now.timetuple().tm_yday % len(C.FEATURED)]
        key = pick["key"]
        item = idx.by_key.get(key) or {"key": key, "name_ko": pick["name_ko"], "playable": True, "brands": 0, "questions": 0}
        seed = C.daily_seed(key, date_str)
        rounds = C.ROUNDS_DEFAULT
        info = None
        bracket_public = None
        court_error = None
        try:
            body = self.client.get_category_rankings(key, limit=20)
            info = C.category_info_from_rankings(body)
            br = C.build_bracket(info["rows"], key, seed, rounds)
            bracket_public = C.public_bracket(br, info)
        except C.BracketError as exc:
            court_error = str(exc)
        except GenRankError as exc:
            court_error = exc.message

        ed = self.client.cached_edition()
        featured = {
            "category": {
                "key": key,
                "name_ko": (info or {}).get("name_ko") or item["name_ko"],
                "name_en": (info or {}).get("name_en") or "",
                "week_start": (info or {}).get("week_start") or ed.get("week_start"),
                "methodology_version": (info or {}).get("methodology_version") or ed.get("methodology_version"),
                "total": (info or {}).get("total") or item.get("brands"),
            },
            "rows": (info or {}).get("rows") or [],
        }
        chips = [{"key": f["key"], "name_ko": (idx.by_key.get(f["key"]) or {}).get("name_ko") or f["name_ko"]} for f in C.FEATURED]
        extra = [{"key": e["key"], "name_ko": (idx.by_key.get(e["key"]) or {}).get("name_ko") or e["name_ko"]} for e in C.EXTRA_CHIPS] if self.client.mode == "live" else []
        extra = [e for e in extra if e["key"] in idx.by_key and idx.by_key[e["key"]]["playable"]]
        page = T.home_page(
            ctx=self.ctx(week=featured["category"]["week_start"], methodology=featured["category"]["methodology_version"]),
            featured=featured,
            bracket_public=bracket_public,
            court_error=court_error,
            seed=seed,
            rounds=rounds,
            chips=chips,
            extra_chips=extra,
        )
        return html_response(page)

    def category(self, key: str) -> Response:
        try:
            idx = self.index()
        except GenRankError as exc:
            return self.client_error_response(exc, api=False)
        cat = idx.by_key.get(key)
        if not cat:
            return self.error_page(404, "그런 카테고리가 없습니다", f"‘{key}’에 해당하는 카테고리가 GenRank.com 한국어 인덱스에 없습니다.", back_href="/#categories", back_label="카테고리 찾기")
        parent = idx.by_key.get(cat.get("parent_key")) if cat.get("parent_key") else None
        children = idx.children(key)
        seed = C.daily_seed(key, C.kst_date_str())
        rounds = C.ROUNDS_DEFAULT
        info = None
        bracket_public = None
        court_error = None
        if cat["playable"]:
            try:
                body = self.client.get_category_rankings(key, limit=20)
                info = C.category_info_from_rankings(body)
                br = C.build_bracket(info["rows"], key, seed, rounds)
                bracket_public = C.public_bracket(br, info)
            except C.BracketError as exc:
                court_error = str(exc)
            except GenRankError as exc:
                court_error = exc.message
        ed = self.client.cached_edition()
        week = (info or {}).get("week_start") or ed.get("week_start")
        method = (info or {}).get("methodology_version") or ed.get("methodology_version")
        page = T.category_page(
            ctx=self.ctx(week=week, methodology=method),
            cat=cat,
            parent=parent,
            children=children,
            info=info,
            bracket_public=bracket_public,
            court_error=court_error,
            seed=seed,
            rounds=rounds,
        )
        return html_response(page)

    def entity(self, slug: str) -> Response:
        try:
            idx = self.index()
        except GenRankError as exc:
            return self.client_error_response(exc, api=False)
        if not C.valid_slug(slug):
            return self.error_page(404, "그런 브랜드가 없습니다", "주소를 다시 확인해 주세요.", back_href="/#categories", back_label="카테고리 찾기")
        try:
            overview = self.client.get_entity_overview(slug)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False)
        cats = overview.get("categories") or []
        playable_map = {}
        for c in cats:
            item = idx.by_key.get(c.get("key"))
            if item and item["playable"]:
                playable_map[c.get("key")] = item
        primary_key = None
        for c in sorted(cats, key=lambda x: (x.get("rank") or 10**6)):
            if c.get("key") in playable_map:
                primary_key = c.get("key")
                break
        meta = overview.get("meta") or {}
        page = T.entity_page(
            ctx=self.ctx(week=meta.get("week_start"), methodology=meta.get("methodology_version")),
            overview=overview,
            playable_map=playable_map,
            primary_key=primary_key,
        )
        return html_response(page)

    def question(self, slug: str) -> Response:
        try:
            idx = self.index()
        except GenRankError as exc:
            return self.client_error_response(exc, api=False)
        if not C.valid_slug(slug):
            return self.error_page(404, "그런 질문이 없습니다", "주소를 다시 확인해 주세요.", back_href="/#categories", back_label="카테고리 찾기")
        try:
            qres = self.client.get_question_results(slug)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False)
        q = qres.get("question") or {}
        playable_map = {}
        primary_key = None
        for ck in q.get("categories") or []:
            item = idx.by_key.get(ck)
            if item and item["playable"]:
                playable_map[ck] = item
                if primary_key is None:
                    primary_key = ck
        page = T.question_page(
            ctx=self.ctx(week=qres.get("week_start"), methodology=qres.get("methodology_version")),
            qres=qres,
            playable_map=playable_map,
            primary_key=primary_key,
        )
        return html_response(page)

    def _load_bracket(self, key: str, seed: int, rounds: int):
        body = self.client.get_category_rankings(key, limit=20)
        info = C.category_info_from_rankings(body)
        bracket = C.build_bracket(info["rows"], key, seed, rounds)
        return info, bracket

    def vs(self, key: str, query: dict) -> Response:
        try:
            idx = self.index()
        except GenRankError as exc:
            return self.client_error_response(exc, api=False)
        cat = idx.by_key.get(key)
        if not cat or not cat["playable"]:
            return self.error_page(404, "그런 카테고리가 없습니다", f"‘{key}’에서는 대진표를 열 수 없습니다.", back_href="/#categories", back_label="카테고리 찾기")
        seed = C.parse_seed(query.get("seed")) or C.daily_seed(key)
        rounds = C.parse_rounds(query.get("rounds"))
        pick_raw = (query.get("pick") or "").strip().lower()
        by = sanitize_name(query.get("by") or query.get("challenger"))
        rival = None
        if pick_raw:
            if len(pick_raw) in (4, 5, 6) and all(ch in "ab" for ch in pick_raw):
                rounds = len(pick_raw)
                rival = {"pick": pick_raw, "by": by or ""}
            else:
                rival = None
        info = None
        bracket_public = None
        court_error = None
        rival_verdict = None
        bracket = None
        try:
            info, bracket = self._load_bracket(key, seed, rounds)
            bracket_public = C.public_bracket(bracket, info)
            if rival:
                rival_verdict = C.grade(bracket, rival["pick"], info, by=rival.get("by") or None)
        except C.BracketError as exc:
            court_error = str(exc)
        except C.PickError as exc:
            court_error = str(exc)
            rival = None
        except GenRankError as exc:
            court_error = exc.message
        ed = self.client.cached_edition()
        page = T.vs_page(
            ctx=self.ctx(week=(info or {}).get("week_start") or ed.get("week_start"), methodology=(info or {}).get("methodology_version") or ed.get("methodology_version")),
            category=cat,
            info=info,
            bracket_public=bracket_public,
            court_error=court_error,
            seed=seed,
            rounds=bracket["rounds"] if bracket else rounds,
            rival=rival,
            rival_verdict=rival_verdict,
        )
        return html_response(page)

    def receipt(self, key: str, query: dict) -> Response:
        try:
            idx = self.index()
        except GenRankError as exc:
            return self.client_error_response(exc, api=False)
        cat = idx.by_key.get(key)
        if not cat:
            return self.error_page(404, "그런 카테고리가 없습니다", f"‘{key}’에 해당하는 카테고리가 없습니다.", back_href="/#categories", back_label="카테고리 찾기")
        seed = C.parse_seed(query.get("seed"))
        picks = (query.get("pick") or "").strip().lower()
        back = C.local_category_path(key)
        if not seed or len(picks) not in (4, 5, 6) or any(ch not in "ab" for ch in picks):
            return self.error_page(400, "영수증 주소가 올바르지 않습니다", "대진표 번호와 선택 기록(4~6글자)이 주소에 들어 있어야 합니다. 이 카테고리에서 재판을 다시 시작해 주세요.", detail="code: INVALID_RECEIPT", back_href=back, back_label="이 카테고리 법정으로")
        rounds = len(picks)
        by = sanitize_name(query.get("by"))
        vp = (query.get("vp") or "").strip().lower()
        vb = sanitize_name(query.get("vb"))
        rival = {"pick": vp, "by": vb or "도전자"} if (len(vp) == rounds and all(ch in "ab" for ch in vp)) else None
        try:
            info, bracket = self._load_bracket(key, seed, rounds)
            verdict = C.grade(bracket, picks, info, by=by or None, rival=rival)
        except C.BracketError as exc:
            return self.error_page(422, "대진표를 만들 수 없습니다", str(exc), back_href=back, back_label="이 카테고리 법정으로")
        except C.PickError as exc:
            return self.error_page(400, "영수증 주소가 올바르지 않습니다", str(exc), back_href=back, back_label="이 카테고리 법정으로")
        except GenRankError as exc:
            return self.client_error_response(exc, api=False)
        page = T.receipt_page(ctx=self.ctx(week=verdict["category"].get("week_start"), methodology=verdict["category"].get("methodology_version")), verdict=verdict)
        return html_response(page)

    # ------------------------------------------------------------------ #
    # JSON API
    # ------------------------------------------------------------------ #
    def api_health(self) -> Response:
        stats = self.client.stats()
        idx = self.try_index()
        ed = self.client.cached_edition()
        return json_response(
            {
                "ok": True,
                "service": SERVICE,
                "version": VERSION,
                "mode": stats["mode"],
                "has_api_key": bool(stats["has_api_key"]),
                "latest_week": ed.get("week_start"),
                "methodology_version": ed.get("methodology_version"),
                "categories_cached": len(idx.by_key) if idx else 0,
                "playable_categories": len(idx.playable) if idx else 0,
                "rankings_cached": stats["rankings_cached"],
                "index_ready": idx is not None,
                "api_calls_this_process": stats["api_calls_this_process"],
                "source": "GenRank.com",
                "attribution": C.ATTR,
            }
        )

    def api_categories(self, query: dict) -> Response:
        try:
            idx = self.index()
        except GenRankError as exc:
            return self.client_error_response(exc, api=True)
        q = (query.get("q") or "").strip()[:60]
        try:
            limit = int(query.get("limit") or 24)
        except ValueError:
            limit = 24
        try:
            offset = int(query.get("offset") or 0)
        except ValueError:
            offset = 0
        limit = max(1, min(limit, 60))
        offset = max(0, min(offset, 2000))
        if q:
            items, total = idx.search(q, limit=limit, offset=offset)
        else:
            total = len(idx.playable)
            items = idx.playable[offset : offset + limit]
        cats = [
            {
                "key": c["key"],
                "name_ko": c["name_ko"],
                "name_en": c["name_en"],
                "level": c["level"],
                "brands": c["brands"],
                "questions": c["questions"],
                "parent_key": c["parent_key"],
                "leaders": c["leaders"],
                "court_url": C.local_category_path(c["key"]),
            }
            for c in items
        ]
        return json_response(
            {
                "ok": True,
                "q": q,
                "total": total,
                "count": len(cats),
                "categories": cats,
                "attribution": C.ATTR,
                "source": "GenRank.com",
            },
            headers={"Cache-Control": "public, max-age=300"},
        )

    def api_bracket(self, query: dict) -> Response:
        key = (query.get("category") or "").strip()
        if not key:
            return error_json(400, "VALIDATION_ERROR", "category 파라미터가 필요합니다.")
        try:
            idx = self.index()
        except GenRankError as exc:
            return self.client_error_response(exc, api=True)
        cat = idx.by_key.get(key)
        if not cat:
            return error_json(404, "UNKNOWN_CATEGORY", "그런 카테고리가 없습니다.")
        if not cat["playable"]:
            return error_json(422, "CATEGORY_NOT_PLAYABLE", "이 카테고리는 순위가 충분하지 않아 대진표를 만들 수 없습니다.")
        seed = C.parse_seed(query.get("seed"))
        if query.get("seed") not in (None, "") and seed is None:
            return error_json(400, "VALIDATION_ERROR", "seed는 1~9자리 숫자여야 합니다.")
        if seed is None:
            seed = C.daily_seed(key)
        rounds = C.parse_rounds(query.get("rounds"))
        try:
            info, bracket = self._load_bracket(key, seed, rounds)
            pub = C.public_bracket(bracket, info)
        except C.BracketError as exc:
            return error_json(422, "NO_RANKING_DATA", str(exc))
        except GenRankError as exc:
            return self.client_error_response(exc, api=True)
        return json_response({"ok": True, "bracket": pub, "attribution": C.ATTR}, headers={"Cache-Control": "public, max-age=60"})

    def api_verdict(self, raw_body: bytes) -> Response:
        if not raw_body or len(raw_body) > 8192:
            return error_json(400, "VALIDATION_ERROR", "요청 본문이 비어 있거나 너무 큽니다.")
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return error_json(400, "VALIDATION_ERROR", "JSON 본문을 읽지 못했습니다.")
        if not isinstance(body, dict):
            return error_json(400, "VALIDATION_ERROR", "JSON 객체가 필요합니다.")
        key = str(body.get("category") or "").strip()
        seed = C.parse_seed(body.get("seed"))
        picks = body.get("picks")
        if not key:
            return error_json(400, "VALIDATION_ERROR", "category가 필요합니다.")
        if not seed:
            return error_json(400, "VALIDATION_ERROR", "seed가 필요합니다.")
        if not isinstance(picks, str):
            return error_json(400, "VALIDATION_ERROR", "picks는 a/b 문자열이어야 합니다.")
        try:
            idx = self.index()
        except GenRankError as exc:
            return self.client_error_response(exc, api=True)
        cat = idx.by_key.get(key)
        if not cat:
            return error_json(404, "UNKNOWN_CATEGORY", "그런 카테고리가 없습니다.")
        if not cat["playable"]:
            return error_json(422, "CATEGORY_NOT_PLAYABLE", "이 카테고리에서는 재판을 할 수 없습니다.")
        raw_rounds = body.get("rounds")
        if raw_rounds is not None:
            try:
                rounds_val = int(raw_rounds)
            except (TypeError, ValueError):
                return error_json(400, "VALIDATION_ERROR", "rounds는 4~6 사이의 정수여야 합니다.")
            if rounds_val not in (4, 5, 6):
                return error_json(400, "VALIDATION_ERROR", "rounds는 4, 5, 6 중 하나여야 합니다.")
            rounds = rounds_val
        else:
            rounds = len(picks.strip()) if len(picks.strip()) in (4, 5, 6) else C.ROUNDS_DEFAULT
        try:
            picks_norm = C.normalize_picks(picks, rounds)
        except C.PickError as exc:
            return error_json(400, "INVALID_PICKS", str(exc))
        rival = None
        rival_in = body.get("rival")
        if isinstance(rival_in, dict) and rival_in.get("pick"):
            rp = str(rival_in.get("pick") or "").strip().lower()
            rb = sanitize_name(rival_in.get("by"), 20)
            if len(rp) == rounds and all(ch in "ab" for ch in rp):
                rival = {"pick": rp, "by": rb or "도전자"}
        by = sanitize_name(body.get("by"), 20)
        try:
            info, bracket = self._load_bracket(key, seed, rounds)
            verdict = C.grade(bracket, picks_norm, info, by=by or None, rival=rival)
        except C.BracketError as exc:
            return error_json(422, "NO_RANKING_DATA", str(exc))
        except C.PickError as exc:
            return error_json(400, "INVALID_PICKS", str(exc))
        except GenRankError as exc:
            return self.client_error_response(exc, api=True)
        receipt_html = T.render_receipt(verdict, base=self.base_url)
        actions_html = T.render_receipt_actions(verdict, base=self.base_url)
        return json_response({"ok": True, "verdict": verdict, "receipt_html": receipt_html, "actions_html": actions_html})

    # ------------------------------------------------------------------ #
    # SEO + assets
    # ------------------------------------------------------------------ #
    def robots(self) -> Response:
        txt = f"User-agent: *\nAllow: /\nSitemap: {self.base_url}/sitemap.xml\n"
        return Response(200, txt.encode("utf-8"), "text/plain; charset=utf-8", {"Cache-Control": "public, max-age=3600"})

    def sitemap(self) -> Response:
        base = self.base_url
        ed = self.client.cached_edition()
        lastmod = ed.get("week_start") or C.kst_date_str()
        rows = [("", "1.0", "daily", lastmod)]
        idx = self.try_index()
        if idx:
            for c in idx.playable:
                rows.append((C.local_category_path(c["key"]), "0.7", "weekly", lastmod))
        else:
            for f in C.FEATURED:
                rows.append((C.local_category_path(f["key"]), "0.7", "weekly", lastmod))
        seen = set()
        for f in C.FEATURED:
            body = self.client.cached_ranking(f["key"])
            if not body:
                continue
            for r in (body.get("rankings") or [])[:10]:
                slug = r.get("slug")
                if not slug or slug in seen:
                    continue
                seen.add(slug)
                rows.append((C.local_entity_path(slug), "0.5", "weekly", body.get("week_start") or lastmod))
        parts = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for path, prio, freq, mod in rows:
            loc = base + (quote(path, safe="/?=&") or "/")
            parts.append(
                "<url>"
                f"<loc>{xmlutils.escape(loc)}</loc>"
                f"<lastmod>{xmlutils.escape(str(mod))}</lastmod>"
                f"<changefreq>{freq}</changefreq>"
                f"<priority>{prio}</priority>"
                "</url>"
            )
        parts.append("</urlset>")
        body = "\n".join(parts)
        return Response(200, body.encode("utf-8"), "application/xml; charset=utf-8", {"Cache-Control": "public, max-age=1800"})

    def og_params(self, query: dict) -> dict:
        keys = ("t", "c", "k", "n", "r", "p", "vt", "w", "m", "cn")
        p = {k: query.get(k) for k in keys}
        ed = self.client.cached_edition()
        if not p.get("w"):
            p["w"] = ed.get("week_start") or ""
        if not p.get("m"):
            p["m"] = ed.get("methodology_version") or ""
        idx = self.try_index()
        if idx and p.get("k"):
            item = idx.by_key.get(p["k"])
            if item:
                if not p.get("c") and p.get("t") in ("category", "vs", "home"):
                    p["c"] = item["name_ko"]
                if not p.get("cn"):
                    p["cn"] = item["name_ko"]
        return p

    def og_image(self, query: dict, fmt: str) -> Response:
        p = self.og_params(query)
        cache_key = (fmt,) + tuple(sorted((k, str(v or "")) for k, v in p.items()))
        with self._lock:
            cached = self._og_cache.get(cache_key)
        if cached is not None:
            return cached
        data = OG.build_copy(p)
        headers = {"Cache-Control": "public, max-age=3600"}
        resp = None
        if fmt == "png":
            png = OG.render_png(data)
            if png:
                resp = Response(200, png, "image/png", headers)
            else:
                svg = OG.render_svg(data).encode("utf-8")
                resp = Response(200, svg, "image/svg+xml; charset=utf-8", headers)
        else:
            svg = OG.render_svg(data).encode("utf-8")
            resp = Response(200, svg, "image/svg+xml; charset=utf-8", headers)
        with self._lock:
            if len(self._og_cache_order) >= 64:
                old = self._og_cache_order.pop(0)
                self._og_cache.pop(old, None)
            self._og_cache[cache_key] = resp
            self._og_cache_order.append(cache_key)
        return resp

    def static_file(self, name: str) -> Response | None:
        base_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        allowed = {
            "style.css": ("style.css", "text/css; charset=utf-8"),
            "app.js": ("app.js", "application/javascript; charset=utf-8"),
        }
        if name not in allowed:
            return None
        fname, ctype = allowed[name]
        path = os.path.join(base_dir, fname)
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            return None
        return Response(200, data, ctype, {"Cache-Control": "public, max-age=300"})


# --------------------------------------------------------------------------- #
# HTTP plumbing
# --------------------------------------------------------------------------- #
def _first(query: dict, key: str, default: str = "") -> str:
    vals = query.get(key)
    if not vals:
        return default
    return vals[0]


def flatten_query(qs: str) -> dict:
    parsed = parse_qs(qs, keep_blank_values=True)
    return {k: v[0] for k, v in parsed.items() if v}


class CourtHandler(BaseHTTPRequestHandler):
    server_version = "BlindVerdictCourt/" + VERSION
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # quiet logs: never log headers or query strings that could carry anything private
    def log_message(self, fmt, *args):  # noqa: A002
        try:
            ts = time.strftime("%H:%M:%S")
            sys.stderr.write(f"[{ts}] {self.command} {self.path.split('?')[0]} {getattr(self, '_status', '-')}\n")
        except Exception:
            pass

    @property
    def app(self) -> CourtApp:
        return self.server.app  # type: ignore[attr-defined]

    def _send(self, resp: Response):
        self._status = resp.status
        body = resp.body or b""
        self.send_response(resp.status)
        self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        for k, v in (resp.headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            resp = self._route_get()
        except Exception as exc:  # pragma: no cover - last resort
            sys.stderr.write(f"[error] {type(exc).__name__}: {exc}\n")
            resp = error_json(500, "INTERNAL_ERROR", "서버에서 예상치 못한 오류가 발생했습니다. 잠시 뒤 다시 시도해 주세요.")
        self._send(resp)

    def do_POST(self):
        try:
            parts = urlsplit(self.path)
            path = parts.path
            if path == "/api/verdict":
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0 or length > 16384:
                    self._send(error_json(400, "VALIDATION_ERROR", "요청 본문 길이가 올바르지 않습니다."))
                    return
                raw = self.rfile.read(length) if length else b""
                self._send(self.app.api_verdict(raw))
                return
            if path.startswith("/api/"):
                self._send(error_json(405, "METHOD_NOT_ALLOWED", "이 API는 GET만 지원합니다."))
                return
            self._send(self.app.error_page(405, "허용되지 않는 요청입니다", "이 주소는 GET 요청만 받습니다."))
        except Exception as exc:  # pragma: no cover
            sys.stderr.write(f"[error] {type(exc).__name__}: {exc}\n")
            self._send(error_json(500, "INTERNAL_ERROR", "서버에서 예상치 못한 오류가 발생했습니다."))

    # -- routing ----------------------------------------------------------- #
    def _route_get(self) -> Response:
        parts = urlsplit(self.path)
        path = parts.path or "/"
        query = flatten_query(parts.query)
        app = self.app

        if len(path) > 400 or "\x00" in path or ".." in path:
            return app.error_page(404, "찾을 수 없습니다", "주소를 다시 확인해 주세요.")

        if path in ("/index.html", "/index.htm"):
            return Response(301, b"", "text/html; charset=utf-8", {"Location": "/"})

        # static + meta
        if path.startswith("/static/"):
            name = path[len("/static/"):]
            resp = app.static_file(name)
            if resp:
                return resp
            return app.error_page(404, "찾을 수 없습니다", "요청한 파일이 없습니다.")
        if path == "/favicon.svg":
            return Response(200, T.FAVICON_SVG.encode("utf-8"), "image/svg+xml; charset=utf-8", {"Cache-Control": "public, max-age=86400"})
        if path == "/favicon.ico":
            return Response(302, b"", "text/plain; charset=utf-8", {"Location": "/favicon.svg"})
        if path == "/robots.txt":
            return app.robots()
        if path == "/sitemap.xml":
            return app.sitemap()
        if path == "/og.png":
            return app.og_image(query, "png")
        if path == "/og.svg":
            return app.og_image(query, "svg")

        # JSON API
        if path.startswith("/api/"):
            if path == "/api/health":
                return app.api_health()
            if path == "/api/categories":
                return app.api_categories(query)
            if path == "/api/bracket":
                return app.api_bracket(query)
            if path == "/api/verdict":
                return error_json(405, "METHOD_NOT_ALLOWED", "POST로 호출해 주세요.")
            return error_json(404, "NOT_FOUND", "그런 API 경로가 없습니다.")

        # pages
        if path == "/" or path == "":
            return app.home()

        segs = [unquote(s) for s in path.strip("/").split("/") if s != ""]
        if len(segs) == 2:
            prefix, slug = segs[0], segs[1]
            if prefix == "c":
                return app.category(slug.lower())
            if prefix == "e":
                return app.entity(slug)
            if prefix == "q":
                return app.question(slug)
            if prefix == "vs":
                return app.vs(slug.lower(), query)
            if prefix == "r":
                return app.receipt(slug.lower(), query)
        return app.error_page(404, "찾을 수 없습니다", "요청하신 주소의 페이지가 없습니다. 주소를 다시 확인해 주세요.", back_href="/", back_label="재판소 홈으로")


class CourtHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, app: CourtApp, handler=CourtHandler):
        self.app = app
        super().__init__(addr, handler)


def make_app(client: GenRankClient | None = None, base_url: str | None = None) -> CourtApp:
    return CourtApp(client=client, base_url=base_url)


def create_server(host: str = "127.0.0.1", port: int = 8000, app: CourtApp | None = None) -> CourtHTTPServer:
    app = app or make_app()
    server = CourtHTTPServer((host, port), app)
    if not app.base_url or app.base_url.endswith(":8000"):
        # keep PUBLIC_BASE_URL when provided, otherwise derive from the bound port for local runs
        bound_port = server.server_address[1]
        if bound_port != 8000 and os.environ.get("PUBLIC_BASE_URL") is None:
            app.base_url = f"http://localhost:{bound_port}"
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description="블라인드 결정장애 재판소 (Blind Verdict Court) server")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = parser.parse_args(argv)

    client = GenRankClient()
    base_url = os.environ.get("PUBLIC_BASE_URL") or f"http://localhost:{args.port}"
    app = make_app(client=client, base_url=base_url)
    server = CourtHTTPServer((args.host, args.port), app)
    mode = client.mode
    sys.stderr.write(f"블라인드 결정장애 재판소 listening on http://{args.host}:{args.port} (mode={mode}, api_key={'set' if client.has_api_key else 'missing'})\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
