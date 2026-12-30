#!/usr/bin/env python3
"""Blind Verdict Court (블라인드 결정장애 재판소) v2 — HTTP server.

Standard library only (http.server.ThreadingHTTPServer). Renders every page on
the server (SSR + per-page meta/OG/canonical), exposes a small JSON API that
proxies GenRank.com API v2 through ``genrank_client.GenRankClient`` (the API key
never leaves the server), serves per-language clients (en / ko), resolves
visual duel-card images (Wikipedia thumbnail + bespoke SVG poster fallback),
and serves /robots.txt, /sitemap.xml, /og.png, /og.svg, /api/card-art.svg.

Run:
    GENRANK_API_KEY=grk_... PORT=8000 PUBLIC_BASE_URL=https://example.com python3 server.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import sys
import threading
import time
import xml.sax.saxutils as xmlutils
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlsplit

import court as C
import i18n
import insights as INS
import media as MEDIA
import og as OG
import templates as T
from genrank_client import (
    GenRankClient,
    GenRankConfigError,
    GenRankError,
    GenRankGone,
    GenRankNotFound,
    GenRankRateLimited,
    GenRankUnavailable,
)

VERSION = "2.4.0"
SERVICE = "blind-verdict-court"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: https://upload.wikimedia.org https://thumb.wikimedia.org; style-src 'self'; script-src 'self'; "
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
# category index (one per language)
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

    def name(self, item: dict, lang: str) -> str:
        if lang == "en":
            return item.get("name_en") or item.get("name_ko") or item.get("key") or ""
        return item.get("name_ko") or item.get("name_en") or item.get("key") or ""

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
    def __init__(self, client: GenRankClient | None = None, base_url: str | None = None, *, clients: dict | None = None, media_resolver: MEDIA.MediaResolver | None = None):
        self.clients: dict[str, GenRankClient] = {}
        if clients:
            for k, v in clients.items():
                if v is not None:
                    self.clients["ko" if k == "ko" else "en"] = v
        if client is not None:
            self.clients.setdefault(client.language, client)
        if not self.clients:
            self.clients["en"] = GenRankClient(language="en")
            self.clients["ko"] = GenRankClient(language="ko")
        self.base_url = (base_url or os.environ.get("PUBLIC_BASE_URL") or "http://localhost:8000").rstrip("/")
        self._lock = threading.RLock()
        self._indexes: dict[str, tuple[CategoryIndex, float]] = {}
        self._models: dict[str, tuple[list[str], float]] = {}
        self._model_panels: dict[str, tuple[list[dict], float]] = {}
        self._jurors: dict[tuple, tuple[dict, float]] = {}
        self._insights: dict[tuple, tuple[dict, float]] = {}
        self._samples: dict[tuple, tuple[dict, float]] = {}
        self._og_cache: dict = {}
        self._og_cache_order: list = []
        if media_resolver is not None:
            self.media = media_resolver
        else:
            allow_net = any(c.live and c.transport_is_default for c in self.clients.values())
            # offline (fixture / injected test transport) -> memory-only resolver, never touches data/media_cache
            self.media = MEDIA.MediaResolver(allow_network=allow_net, memory_only=not allow_net)

    # -- clients ----------------------------------------------------------- #
    def client_for(self, lang: str) -> GenRankClient:
        lang = "ko" if lang == "ko" else "en"
        with self._lock:
            c = self.clients.get(lang)
            if c is None:
                # derive from any existing client so cache dir / transport / key settings carry over
                base = next(iter(self.clients.values()))
                c = base.clone_with_language(lang)
                self.clients[lang] = c
            return c

    def _any_live(self) -> bool:
        return any(c.live for c in self.clients.values())

    # -- cached index / models ------------------------------------------- #
    def index(self, lang: str) -> CategoryIndex:
        with self._lock:
            now = time.time()
            hit = self._indexes.get(lang)
            if hit is not None and (now - hit[1]) < 6 * 3600:
                return hit[0]
        body = self.client_for(lang).get_categories()
        idx = CategoryIndex(body)
        with self._lock:
            self._indexes[lang] = (idx, time.time())
        return idx

    def try_index(self, lang: str) -> CategoryIndex | None:
        try:
            return self.index(lang)
        except GenRankError:
            with self._lock:
                hit = self._indexes.get(lang)
                return hit[0] if hit else None

    def model_panel(self, lang: str) -> list[dict]:
        """Raw juror panel rows from ``GET /models?language=xx`` (cached 6h, non-fatal on failure)."""
        with self._lock:
            now = time.time()
            hit = self._model_panels.get(lang)
            if hit is not None and (now - hit[1]) < 6 * 3600:
                return hit[0]
        try:
            body = self.client_for(lang).get_models()
        except GenRankError:
            body = {"models": []}
        rows = [m for m in (body.get("models") or []) if isinstance(m, dict) and m.get("model_id")]
        with self._lock:
            self._model_panels[lang] = (rows, time.time())
        return rows

    def model_names(self, lang: str) -> list[str]:
        with self._lock:
            now = time.time()
            hit = self._models.get(lang)
            if hit is not None and (now - hit[1]) < 6 * 3600:
                return hit[0]
        names = [str(m.get("name")) for m in self.model_panel(lang) if m.get("name")]
        names.sort(key=lambda n: n)
        out = names[:6]
        with self._lock:
            self._models[lang] = (out, time.time())
        return out

    def ai_jury(self, lang: str, verdict: dict, info: dict) -> dict:
        """AI Jury payload for a finished verdict — real GenRank per-model data only (never raises).

        Uses ``GET /entities/{champion}/overview?language=xx`` (cached on disk / ETag)
        plus ``GET /models``. If the overview is unavailable or has no per-model
        rows, ``C.build_ai_jury`` returns the honest aggregate-only (abstain) jury.
        """
        champ = verdict.get("champion") or {}
        slug = str(champ.get("slug") or "")
        panel = self.model_panel(lang)
        ck = (
            lang,
            slug,
            champ.get("rank"),
            champ.get("total"),
            champ.get("score"),
            tuple((m.get("model_id"), m.get("weight")) for m in panel),
            (verdict.get("top_entity") or {}).get("slug"),
        )
        with self._lock:
            now = time.time()
            hit = self._jurors.get(ck)
            if hit is not None and (now - hit[1]) < 1800:
                return hit[0]
        overview = None
        if slug:
            try:
                overview = self.client_for(lang).get_entity_overview(slug)
            except GenRankError:
                overview = None
            except Exception:  # pragma: no cover - jury must never break a verdict
                overview = None
        jury = C.build_ai_jury(champ, info or {}, overview=overview, models=panel, lang=lang, top_entity=verdict.get("top_entity"))
        with self._lock:
            if len(self._jurors) >= 128:
                self._jurors.clear()
            self._jurors[ck] = (jury, time.time())
        return jury

    # -- v2.3 data discovery / insights + sample receipt -------------------- #
    def category_insights(self, lang: str, key: str, info: dict | None, *, limit: int = INS.INSIGHT_SAMPLE_LIMIT) -> dict | None:
        """Real-data discoveries for a category (model divergence, hidden underdog, top-3 dominance).

        Uses ``GET /categories/{key}/rankings`` (already loaded as *info*), then the
        per-model overview of the top ``limit`` brands via ``GET /entities/{slug}/overview``
        (disk cache + ETag in the client, 30-min memory cache here) and the panel
        from ``GET /models``. A failed overview never breaks the page: the payload
        simply reports fewer ``candidates_checked`` and the card shows an honest
        empty state. Never raises.
        """
        if not info or not info.get("rows"):
            try:
                return INS.build_insights(info or {"key": key, "rows": []}, self.model_panel(lang), {}, lang=lang, sample_limit=limit)
            except Exception:  # pragma: no cover - insights must never break a page
                return None
        rows = info.get("rows") or []
        sig = tuple(r.get("slug") for r in rows[:limit])
        ck = (lang, key, info.get("week_start"), sig, limit)
        with self._lock:
            now = time.time()
            hit = self._insights.get(ck)
            if hit is not None and (now - hit[1]) < INS.INSIGHT_TTL_SECONDS:
                return hit[0]
        cl = self.client_for(lang)
        overviews = {}
        failures = 0
        for row in rows[:limit]:
            slug = row.get("slug")
            if not slug:
                continue
            try:
                overviews[slug] = cl.get_entity_overview(slug)
            except GenRankError:
                failures += 1
            except Exception:  # pragma: no cover - defensive
                failures += 1
        try:
            payload = INS.build_insights(info, self.model_panel(lang), overviews, lang=lang, sample_limit=limit)
        except Exception:  # pragma: no cover - defensive
            return None
        payload["overview_failures"] = failures
        with self._lock:
            if len(self._insights) >= 64:
                self._insights.clear()
            self._insights[ck] = (payload, time.time())
        return payload

    def _featured_pool_keys(self, lang: str) -> list[str]:
        cl = self.client_for(lang)
        pool = C.featured_for(lang, live=cl.live)
        idx = self.try_index(lang)
        keys = []
        for f in pool:
            k = f.get("key")
            if not k or k in keys:
                continue
            if idx is not None:
                item = idx.by_key.get(k)
                if not item or not item["playable"]:
                    continue
            keys.append(k)
        if not keys:
            keys = [f["key"] for f in C.featured_for(lang, live=False)]
        return keys

    def _next_category(self, lang: str, current_key: str) -> dict:
        """The next topic to continue with after a verdict (featured pool, deterministic)."""
        keys = self._featured_pool_keys(lang)
        idx = self.try_index(lang)
        others = [k for k in keys if k != current_key] or list(keys)
        if not others:
            return {"key": "", "name": "", "path": "/#categories"}
        if current_key in keys:
            pick = others[(keys.index(current_key) + 1) % len(others)] if len(others) > 1 else others[0]
        else:
            pick = others[sum(ord(ch) for ch in str(current_key)) % len(others)]
        item = idx.by_key.get(pick) if idx else None
        if idx is not None and item is not None:
            name = idx.name(item, lang)
        else:
            pool = C.featured_for(lang, live=self.client_for(lang).live)
            match = next((f for f in pool if f.get("key") == pick), None) or {}
            name = match.get("name_en") if lang == "en" else (match.get("name_ko") or match.get("name_en"))
            name = name or pick
        return {"key": pick, "name": name, "path": C.local_category_path(pick)}

    def _sample_category_key(self, lang: str, exclude_key: str | None = None) -> str | None:
        """Pick a real featured category DIFFERENT from the active one for the sample receipt."""
        keys = [k for k in self._featured_pool_keys(lang) if k != exclude_key]
        if not keys:
            keys = [k for k in self._featured_pool_keys(lang)]
        if not keys:
            return None
        now = C.kst_now()
        return keys[now.timetuple().tm_yday % len(keys)]

    # -- v2.4 verdict finalizer: jury + reversal headline + 3-way showdown + handoff
    def _finalize_verdict(self, lang: str, verdict: dict, info: dict, bracket: dict, rival: dict | None = None, rival_stakes=None) -> dict:
        """Attach every v2.4 receipt block after C.grade(): jury, reversal, threeway, handoff."""
        verdict["jury"] = self.ai_jury(lang, verdict, info)
        verdict["next_category"] = self._next_category(lang, verdict["category"]["key"])
        verdict["reversal"] = C.build_reversal(verdict, verdict.get("jury"))
        verdict["handoff"] = C.handoff_links(verdict["category"]["key"], (verdict.get("champion") or {}).get("name") or "", lang)
        if rival and rival.get("pick"):
            verdict["threeway"] = C.three_way(
                bracket,
                verdict["picks"],
                rival,
                info,
                my_stakes=verdict.get("stakes"),
                rival_stakes=rival_stakes if rival_stakes is not None else rival.get("stakes"),
                my_by=verdict.get("by"),
                rival_by=rival.get("by"),
                jury=verdict.get("jury"),
                lang=lang,
            )
        return verdict

    def sample_verdict(self, lang: str, exclude_key: str | None = None) -> dict | None:
        """A real, complete verdict receipt from another category (never raises).

        Built with the same ``C.build_bracket`` -> ``C.grade`` -> ``ai_jury`` path as
        a player's own finish, on a different category than the active duel, so the
        landing page shows the real core result without spoiling the active bracket.
        """
        key = self._sample_category_key(lang, exclude_key)
        if not key:
            return None
        date_str = C.kst_date_str()
        ck = (lang, key, date_str)
        with self._lock:
            hit = self._samples.get(ck)
            if hit is not None and (time.time() - hit[1]) < 1800:
                return hit[0]
        rounds = C.ROUNDS_DEFAULT
        seed = C.daily_seed(key, date_str)
        picks = "ababa"
        # v2.4 sample: stake-weighted picks + a deterministic "friend" record so the
        # sample receipt and the home sample card showcase the 3-way showdown.
        stakes = "31121"
        rival = {"pick": "bbaba", "by": ("지민" if lang == "ko" else "Alex"), "stakes": "12131"}
        try:
            cl = self.client_for(lang)
            body = cl.get_category_rankings(key, limit=20)
            info = C.category_info_from_rankings(body, lang)
            bracket = C.build_bracket(info["rows"], key, seed, rounds, lang=lang)
            verdict = C.grade(bracket, picks, info, rival=rival, lang=lang, stakes=stakes, rival_stakes=rival["stakes"])
        except Exception:  # sample receipt is optional decoration; never break the page
            return None
        verdict["sample"] = True
        try:
            self._finalize_verdict(lang, verdict, info, bracket, rival=rival, rival_stakes=rival["stakes"])
        except Exception:  # pragma: no cover - defensive
            verdict["jury"] = {}
        with self._lock:
            if len(self._samples) >= 32:
                self._samples.clear()
            self._samples[ck] = (verdict, time.time())
        return verdict

    # -- template context -------------------------------------------------- #
    def ctx(self, lang: str, week=None, methodology=None) -> dict:
        cl = self.client_for(lang)
        ed = cl.cached_edition()
        now = C.kst_now()
        idx = self.try_index(lang)
        return {
            "lang": lang,
            "base": self.base_url,
            "week": week or ed.get("week_start"),
            "methodology": methodology or ed.get("methodology_version"),
            "today_label": i18n.date_label(lang, now),
            "today_iso": now.strftime("%Y-%m-%d"),
            "issue_no": f"{now.timetuple().tm_yday:03d}",
            "models": self.model_names(lang),
            "mode": cl.mode,
            "playable_count": len(idx.playable) if idx else 493,
        }

    def error_page(self, lang: str, status: int, title: str, message: str, detail: str | None = None, back_href: str = "/", back_label: str | None = None) -> Response:
        html_doc = T.error_page(ctx=self.ctx(lang), status=status, title=title, message=message, detail=detail, back_href=back_href, back_label=back_label)
        return html_response(html_doc, status=status)

    def client_error_response(self, exc: GenRankError, *, api: bool, lang: str = "ko"):
        status = exc.status if exc.status in (404, 410, 429, 503) else 503
        headers = {}
        if status == 429 and exc.retry_after:
            headers["Retry-After"] = str(int(exc.retry_after))
        if api:
            return error_json(status, exc.code, exc.message, headers)
        if isinstance(exc, GenRankNotFound):
            return self.error_page(lang, 404, i18n.L(lang, "Not found on GenRank.com", "GenRank.com에서 찾을 수 없습니다"), exc.message, detail=f"code: {exc.code}", back_href="/#categories", back_label=i18n.L(lang, "Find a category", "카테고리 찾기"))
        if isinstance(exc, GenRankGone):
            return self.error_page(lang, 410, i18n.L(lang, "Removed from the index", "인덱스에서 제거된 항목입니다"), exc.message, detail=f"code: {exc.code}")
        if isinstance(exc, GenRankRateLimited):
            return self.error_page(lang, 429, i18n.L(lang, "Requests are piling up", "요청이 잠시 몰렸습니다"), exc.message, detail=f"code: {exc.code}", back_href="/")
        title = (
            i18n.L(lang, "The GenRank.com API is not responding right now", "GenRank.com API가 지금 응답하지 않습니다")
            if isinstance(exc, (GenRankUnavailable, GenRankConfigError))
            else i18n.L(lang, "Something went wrong for a moment", "잠시 문제가 생겼습니다")
        )
        if isinstance(exc, GenRankConfigError):
            exc = GenRankError(
                i18n.L(lang, "A GenRank.com API configuration problem prevented loading the data.", "GenRank.com API 설정에 문제가 있어 데이터를 불러오지 못했습니다."),
                code="CONFIG_ERROR",
                status=503,
            )
            title = i18n.L(lang, "Could not load the data", "데이터를 불러오지 못했습니다")
        return self.error_page(lang, status, title, exc.message, detail=f"code: {exc.code}", back_href="/")

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    def _bracket_public(self, bracket: dict, info: dict, lang: str) -> dict:
        cat_name = C.category_name(info, lang)
        hint = cat_name if lang == "en" else ""
        try:
            self.media.resolve_many([p["name"] for p in bracket.get("players", [])], lang, hint=hint, category_key=info["key"])
        except Exception:  # pragma: no cover - images must never block the game
            pass

        def img_for(ent, l, category_key=None):
            return self.media.image_for(ent, l, hint=hint, category_key=category_key or info["key"])

        return C.public_bracket(bracket, info, lang=lang, img_for=img_for)

    def _featured_pick(self, lang: str, idx: CategoryIndex) -> dict:
        now = C.kst_now()
        cl = self.client_for(lang)
        pool = C.featured_for(lang, live=cl.live)
        if lang == "en" and cl.live:
            usable = [f for f in pool if (idx.by_key.get(f["key"]) or {}).get("playable")]
            pool = usable if len(usable) >= 3 else C.FEATURED_KO
        return pool[now.timetuple().tm_yday % len(pool)]

    def _chip(self, idx: CategoryIndex, key: str, fallback: dict | None, lang: str) -> dict | None:
        item = idx.by_key.get(key)
        if not item or not item["playable"]:
            if self.client_for(lang).live or lang == "en":
                return None
            return None
        return {"key": key, "name_ko": item["name_ko"], "name_en": item.get("name_en") or (fallback or {}).get("name_en") or ""}

    # ------------------------------------------------------------------ #
    # page handlers
    # ------------------------------------------------------------------ #
    def home(self, lang: str) -> Response:
        cl = self.client_for(lang)
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False, lang=lang)
        now = C.kst_now()
        date_str = C.kst_date_str(now)
        pick = self._featured_pick(lang, idx)
        key = pick["key"]
        item = idx.by_key.get(key) or {"key": key, "name_ko": pick.get("name_ko") or key, "name_en": pick.get("name_en") or "", "playable": True, "brands": 0, "questions": 0}
        seed = C.daily_seed(key, date_str)
        rounds = C.ROUNDS_DEFAULT
        info = None
        bracket_public = None
        court_error = None
        stale = False
        try:
            body = cl.get_category_rankings(key, limit=20)
            stale = bool(cl.last_stale)
            info = C.category_info_from_rankings(body, lang)
            br = C.build_bracket(info["rows"], key, seed, rounds, lang=lang)
            bracket_public = self._bracket_public(br, info, lang)
        except C.BracketError as exc:
            court_error = str(exc)
        except GenRankError as exc:
            court_error = exc.message
            stale = bool(cl.last_stale)
        insights = self.category_insights(lang, key, info) if info else None
        if cl.last_stale:
            stale = True
        sample = self.sample_verdict(lang, exclude_key=key)
        sample_showdown = (sample or {}).get("threeway") if sample else None

        ed = cl.cached_edition()
        cat_name = (C.category_name(info, lang) if info else "") or idx.name(item, lang)
        featured = {
            "category": {
                "key": key,
                "name": cat_name,
                "name_ko": (info or {}).get("name_ko") or item.get("name_ko") or key,
                "name_en": (info or {}).get("name_en") or item.get("name_en") or "",
                "week_start": (info or {}).get("week_start") or ed.get("week_start"),
                "methodology_version": (info or {}).get("methodology_version") or ed.get("methodology_version"),
                "total": (info or {}).get("total") or item.get("brands"),
            },
            "rows": (info or {}).get("rows") or [],
        }
        pool = C.featured_for(lang, live=cl.live)
        chips = [c for c in (self._chip(idx, f["key"], f, lang) for f in pool) if c]
        if not chips:
            chips = [{"key": f["key"], "name_ko": f.get("name_ko") or f["key"], "name_en": f.get("name_en") or ""} for f in C.FEATURED_KO]
        extra = []
        if cl.mode == "live":
            extra = [c for c in (self._chip(idx, e["key"], e, lang) for e in C.extra_chips_for(lang, live=True)) if c]
        page = T.home_page(
            ctx=self.ctx(lang, week=featured["category"]["week_start"], methodology=featured["category"]["methodology_version"]),
            featured=featured,
            bracket_public=bracket_public,
            court_error=court_error,
            seed=seed,
            rounds=rounds,
            chips=chips,
            extra_chips=extra,
            insights=insights,
            sample=sample,
            sample_showdown=sample_showdown,
            stale=stale,
        )
        return html_response(page)

    def category(self, lang: str, key: str, query: dict | None = None) -> Response:
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False, lang=lang)
        cat = idx.by_key.get(key)
        if not cat:
            return self.error_page(
                lang,
                404,
                i18n.L(lang, "Category not found", "그런 카테고리가 없습니다"),
                i18n.L(lang, f"‘{key}’ is not in the GenRank.com English index.", f"‘{key}’에 해당하는 카테고리가 GenRank.com 한국어 인덱스에 없습니다."),
                back_href="/#categories",
                back_label=i18n.L(lang, "Find a category", "카테고리 찾기"),
            )
        parent = idx.by_key.get(cat.get("parent_key")) if cat.get("parent_key") else None
        children = idx.children(key)
        # v2.3: honour ?seed= (like /vs and /r) so a deterministic duel like
        # /c/animals-dogs?seed=508224 (말티푸 vs 래브라도 리트리버) is reproducible.
        seed = C.parse_seed((query or {}).get("seed")) or C.daily_seed(key, C.kst_date_str())
        rounds = C.ROUNDS_DEFAULT
        cl = self.client_for(lang)
        info = None
        bracket_public = None
        court_error = None
        stale = False
        if cat["playable"]:
            try:
                body = cl.get_category_rankings(key, limit=20)
                stale = bool(cl.last_stale)
                info = C.category_info_from_rankings(body, lang)
                br = C.build_bracket(info["rows"], key, seed, rounds, lang=lang)
                bracket_public = self._bracket_public(br, info, lang)
            except C.BracketError as exc:
                court_error = str(exc)
            except GenRankError as exc:
                court_error = exc.message
                stale = bool(cl.last_stale)
        insights = self.category_insights(lang, key, info) if (cat["playable"] and info) else None
        if cl.last_stale:
            stale = True
        sample = self.sample_verdict(lang, exclude_key=key) if cat["playable"] else None
        sample_showdown = (sample or {}).get("threeway") if sample else None
        ed = cl.cached_edition()
        week = (info or {}).get("week_start") or ed.get("week_start")
        method = (info or {}).get("methodology_version") or ed.get("methodology_version")
        page = T.category_page(
            ctx=self.ctx(lang, week=week, methodology=method),
            cat=cat,
            parent=parent,
            children=children,
            info=info,
            bracket_public=bracket_public,
            court_error=court_error,
            seed=seed,
            rounds=rounds,
            insights=insights,
            sample=sample,
            sample_showdown=sample_showdown,
            stale=stale,
        )
        return html_response(page)

    def entity(self, lang: str, slug: str) -> Response:
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False, lang=lang)
        if not C.valid_slug(slug):
            return self.error_page(lang, 404, i18n.L(lang, "Brand not found", "그런 브랜드가 없습니다"), i18n.L(lang, "Please check the address again.", "주소를 다시 확인해 주세요."), back_href="/#categories", back_label=i18n.L(lang, "Find a category", "카테고리 찾기"))
        try:
            overview = self.client_for(lang).get_entity_overview(slug)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False, lang=lang)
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
            ctx=self.ctx(lang, week=meta.get("week_start"), methodology=meta.get("methodology_version")),
            overview=overview,
            playable_map=playable_map,
            primary_key=primary_key,
        )
        return html_response(page)

    def question(self, lang: str, slug: str) -> Response:
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False, lang=lang)
        if not C.valid_slug(slug):
            return self.error_page(lang, 404, i18n.L(lang, "Question not found", "그런 질문이 없습니다"), i18n.L(lang, "Please check the address again.", "주소를 다시 확인해 주세요."), back_href="/#categories", back_label=i18n.L(lang, "Find a category", "카테고리 찾기"))
        try:
            qres = self.client_for(lang).get_question_results(slug)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False, lang=lang)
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
            ctx=self.ctx(lang, week=qres.get("week_start"), methodology=qres.get("methodology_version")),
            qres=qres,
            playable_map=playable_map,
            primary_key=primary_key,
        )
        return html_response(page)

    def _load_bracket(self, lang: str, key: str, seed: int, rounds: int):
        body = self.client_for(lang).get_category_rankings(key, limit=20)
        info = C.category_info_from_rankings(body, lang)
        bracket = C.build_bracket(info["rows"], key, seed, rounds, lang=lang)
        return info, bracket

    def vs(self, lang: str, key: str, query: dict) -> Response:
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False, lang=lang)
        cat = idx.by_key.get(key)
        if not cat or not cat["playable"]:
            return self.error_page(
                lang,
                404,
                i18n.L(lang, "Category not found", "그런 카테고리가 없습니다"),
                i18n.L(lang, f"No bracket can be opened for ‘{key}’.", f"‘{key}’에서는 대진표를 열 수 없습니다."),
                back_href="/#categories",
                back_label=i18n.L(lang, "Find a category", "카테고리 찾기"),
            )
        seed = C.parse_seed(query.get("seed")) or C.daily_seed(key)
        rounds = C.parse_rounds(query.get("rounds"))
        pick_raw = (query.get("pick") or "").strip().lower()
        by = sanitize_name(query.get("by") or query.get("challenger"))
        fp_raw = (query.get("fp") or "").strip()
        fn = sanitize_name(query.get("fn"))
        blind = None
        if fp_raw:
            # v2.4 blind challenge: token holds the challenger's picks (+ stakes).
            # Decoded here only to validate; NEVER printed into the SSR HTML.
            dec = C.decode_challenge_token(fp_raw, rounds)
            if dec is not None:
                blind = {"fn": fn}
        rival = None
        if not blind and pick_raw:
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
            info, bracket = self._load_bracket(lang, key, seed, rounds)
            bracket_public = self._bracket_public(bracket, info, lang)
            if rival:
                rival_verdict = C.grade(bracket, rival["pick"], info, by=rival.get("by") or None, lang=lang)
        except C.BracketError as exc:
            court_error = str(exc)
        except C.PickError as exc:
            court_error = str(exc)
            rival = None
        except GenRankError as exc:
            court_error = exc.message
        ed = self.client_for(lang).cached_edition()
        page = T.vs_page(
            ctx=self.ctx(lang, week=(info or {}).get("week_start") or ed.get("week_start"), methodology=(info or {}).get("methodology_version") or ed.get("methodology_version")),
            category=cat,
            info=info,
            bracket_public=bracket_public,
            court_error=court_error,
            seed=seed,
            rounds=bracket["rounds"] if bracket else rounds,
            rival=rival,
            rival_verdict=rival_verdict,
            blind=blind,
        )
        return html_response(page)

    def receipt(self, lang: str, key: str, query: dict) -> Response:
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=False, lang=lang)
        cat = idx.by_key.get(key)
        if not cat:
            return self.error_page(
                lang,
                404,
                i18n.L(lang, "Category not found", "그런 카테고리가 없습니다"),
                i18n.L(lang, f"‘{key}’ is not a category.", f"‘{key}’에 해당하는 카테고리가 없습니다."),
                back_href="/#categories",
                back_label=i18n.L(lang, "Find a category", "카테고리 찾기"),
            )
        seed = C.parse_seed(query.get("seed"))
        picks = (query.get("pick") or "").strip().lower()
        back = C.local_category_path(key)
        if not seed or len(picks) not in (4, 5, 6) or any(ch not in "ab" for ch in picks):
            return self.error_page(
                lang,
                400,
                i18n.L(lang, "This receipt address is not valid", "영수증 주소가 올바르지 않습니다"),
                i18n.L(lang, "The address needs a bracket number and a picks record (4–6 letters). Start the trial again from this category.", "대진표 번호와 선택 기록(4~6글자)이 주소에 들어 있어야 합니다. 이 카테고리에서 재판을 다시 시작해 주세요."),
                detail="code: INVALID_RECEIPT",
                back_href=back,
                back_label=i18n.L(lang, "Back to this category's court", "이 카테고리 법정으로"),
            )
        rounds = len(picks)
        by = sanitize_name(query.get("by"))
        st = (query.get("st") or "").strip()
        vp = (query.get("vp") or "").strip().lower()
        vb = sanitize_name(query.get("vb"))
        vst = (query.get("vst") or "").strip()
        if vst and not (len(vst) == rounds and all(ch in "123" for ch in vst)):
            vst = ""
        rival = (
            {"pick": vp, "by": vb or None, "stakes": vst or None}
            if (len(vp) == rounds and all(ch in "ab" for ch in vp))
            else None
        )
        try:
            info, bracket = self._load_bracket(lang, key, seed, rounds)
            stale = bool(self.client_for(lang).last_stale)
            verdict = C.grade(
                bracket,
                picks,
                info,
                by=by or None,
                rival=rival,
                lang=lang,
                stakes=st or None,
                rival_stakes=vst or None,
            )
        except C.BracketError as exc:
            return self.error_page(lang, 422, i18n.L(lang, "Could not build the bracket", "대진표를 만들 수 없습니다"), str(exc), back_href=back, back_label=i18n.L(lang, "Back to this category's court", "이 카테고리 법정으로"))
        except C.PickError as exc:
            return self.error_page(lang, 400, i18n.L(lang, "This receipt address is not valid", "영수증 주소가 올바르지 않습니다"), str(exc), back_href=back, back_label=i18n.L(lang, "Back to this category's court", "이 카테고리 법정으로"))
        except GenRankError as exc:
            return self.client_error_response(exc, api=False, lang=lang)
        verdict = self._finalize_verdict(lang, verdict, info, bracket, rival=rival, rival_stakes=vst or None)
        page = T.receipt_page(ctx=self.ctx(lang, week=verdict["category"].get("week_start"), methodology=verdict["category"].get("methodology_version")), verdict=verdict, stale=stale)
        return html_response(page)

    # ------------------------------------------------------------------ #
    # JSON API
    # ------------------------------------------------------------------ #
    def api_health(self, lang: str = "ko") -> Response:
        cl = self.client_for(lang)
        stats = cl.stats()
        idx = self.try_index(lang)
        try:
            if cl.live:
                cl.latest_edition()  # cheap, cached 10 min; keeps latest_week fresh for EN & KO alike
        except GenRankError:
            pass
        ed = cl.cached_edition()
        by_lang = {}
        for code in ("en", "ko"):
            c = self.client_for(code)
            try:
                if c.live:
                    c.latest_edition()
            except GenRankError:
                pass
            i = self.try_index(code)
            e = c.cached_edition()
            by_lang[code] = {
                "mode": c.mode,
                "latest_week": e.get("week_start"),
                "methodology_version": e.get("methodology_version"),
                "categories_cached": len(i.by_key) if i else 0,
                "playable_categories": len(i.playable) if i else 0,
                "rankings_cached": c.stats()["rankings_cached"],
            }
        return json_response(
            {
                "ok": True,
                "service": SERVICE,
                "version": VERSION,
                "lang": lang,
                "mode": stats["mode"],
                "has_api_key": bool(stats["has_api_key"]),
                "latest_week": ed.get("week_start"),
                "methodology_version": ed.get("methodology_version"),
                "categories_cached": len(idx.by_key) if idx else 0,
                "playable_categories": len(idx.playable) if idx else 0,
                "rankings_cached": stats["rankings_cached"],
                "index_ready": idx is not None,
                "api_calls_this_process": stats["api_calls_this_process"],
                "languages": by_lang,
                "media_network": bool(getattr(self.media, "allow_network", False)),
                "source": "GenRank.com",
                "attribution": C.attribution(lang),
            }
        )

    def api_categories(self, lang: str, query: dict) -> Response:
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=True, lang=lang)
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
                "name": idx.name(c, lang),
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
                "lang": lang,
                "q": q,
                "total": total,
                "count": len(cats),
                "categories": cats,
                "attribution": C.attribution(lang),
                "source": "GenRank.com",
            },
            headers={"Cache-Control": "public, max-age=300"},
        )

    def api_bracket(self, lang: str, query: dict) -> Response:
        key = (query.get("category") or "").strip()
        if not key:
            return error_json(400, "VALIDATION_ERROR", i18n.L(lang, "The category parameter is required.", "category 파라미터가 필요합니다."))
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=True, lang=lang)
        cat = idx.by_key.get(key)
        if not cat:
            return error_json(404, "UNKNOWN_CATEGORY", i18n.L(lang, "That category does not exist.", "그런 카테고리가 없습니다."))
        if not cat["playable"]:
            return error_json(422, "CATEGORY_NOT_PLAYABLE", i18n.L(lang, "This category does not have enough ranked items to build a bracket.", "이 카테고리는 순위가 충분하지 않아 대진표를 만들 수 없습니다."))
        seed = C.parse_seed(query.get("seed"))
        if query.get("seed") not in (None, "") and seed is None:
            return error_json(400, "VALIDATION_ERROR", i18n.L(lang, "seed must be a 1–9 digit number.", "seed는 1~9자리 숫자여야 합니다."))
        if seed is None:
            seed = C.daily_seed(key)
        rounds = C.parse_rounds(query.get("rounds"))
        try:
            info, bracket = self._load_bracket(lang, key, seed, rounds)
            pub = self._bracket_public(bracket, info, lang)
        except C.BracketError as exc:
            return error_json(422, "NO_RANKING_DATA", str(exc))
        except GenRankError as exc:
            return self.client_error_response(exc, api=True, lang=lang)
        return json_response({"ok": True, "bracket": pub, "attribution": C.attribution(lang)}, headers={"Cache-Control": "public, max-age=60"})

    def api_verdict(self, raw_body: bytes, request_lang: str = "ko") -> Response:
        if not raw_body or len(raw_body) > 8192:
            return error_json(400, "VALIDATION_ERROR", i18n.L(request_lang, "The request body is empty or too large.", "요청 본문이 비어 있거나 너무 큽니다."))
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return error_json(400, "VALIDATION_ERROR", i18n.L(request_lang, "Could not read the JSON body.", "JSON 본문을 읽지 못했습니다."))
        if not isinstance(body, dict):
            return error_json(400, "VALIDATION_ERROR", i18n.L(request_lang, "A JSON object is required.", "JSON 객체가 필요합니다."))
        lang = i18n.normalize_lang(body.get("lang")) or request_lang
        key = str(body.get("category") or "").strip()
        seed = C.parse_seed(body.get("seed"))
        picks = body.get("picks")
        if not key:
            return error_json(400, "VALIDATION_ERROR", i18n.L(lang, "category is required.", "category가 필요합니다."))
        if not seed:
            return error_json(400, "VALIDATION_ERROR", i18n.L(lang, "seed is required.", "seed가 필요합니다."))
        if not isinstance(picks, str):
            return error_json(400, "VALIDATION_ERROR", i18n.L(lang, "picks must be an a/b string.", "picks는 a/b 문자열이어야 합니다."))
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=True, lang=lang)
        cat = idx.by_key.get(key)
        if not cat:
            return error_json(404, "UNKNOWN_CATEGORY", i18n.L(lang, "That category does not exist.", "그런 카테고리가 없습니다."))
        if not cat["playable"]:
            return error_json(422, "CATEGORY_NOT_PLAYABLE", i18n.L(lang, "This category cannot be played.", "이 카테고리에서는 재판을 할 수 없습니다."))
        raw_rounds = body.get("rounds")
        if raw_rounds is not None:
            try:
                rounds_val = int(raw_rounds)
            except (TypeError, ValueError):
                return error_json(400, "VALIDATION_ERROR", i18n.L(lang, "rounds must be an integer between 4 and 6.", "rounds는 4~6 사이의 정수여야 합니다."))
            if rounds_val not in (4, 5, 6):
                return error_json(400, "VALIDATION_ERROR", i18n.L(lang, "rounds must be 4, 5 or 6.", "rounds는 4, 5, 6 중 하나여야 합니다."))
            rounds = rounds_val
        else:
            rounds = len(picks.strip()) if len(picks.strip()) in (4, 5, 6) else C.ROUNDS_DEFAULT
        try:
            picks_norm = C.normalize_picks(picks, rounds, lang)
        except C.PickError as exc:
            return error_json(400, "INVALID_PICKS", str(exc))
        rival = None
        rival_in = body.get("rival")
        if isinstance(rival_in, dict) and rival_in.get("pick"):
            rp = str(rival_in.get("pick") or "").strip().lower()
            rb = sanitize_name(rival_in.get("by"), 20)
            rs = rival_in.get("stakes")
            if not (isinstance(rs, str) and len(rs) == rounds and all(ch in "123" for ch in rs)):
                rs = None
            if len(rp) == rounds and all(ch in "ab" for ch in rp):
                rival = {"pick": rp, "by": rb or None, "stakes": rs}
        stakes_in = body.get("stakes")
        if stakes_in is not None and not isinstance(stakes_in, (str, int)):
            return error_json(400, "INVALID_PICKS", i18n.L(lang, "The stakes record is not valid.", "배팅 기록이 올바르지 않습니다."))
        by = sanitize_name(body.get("by"), 20)
        try:
            info, bracket = self._load_bracket(lang, key, seed, rounds)
            verdict = C.grade(
                bracket,
                picks_norm,
                info,
                by=by or None,
                rival=rival,
                lang=lang,
                stakes=stakes_in,
                rival_stakes=(rival or {}).get("stakes"),
            )
        except C.BracketError as exc:
            return error_json(422, "NO_RANKING_DATA", str(exc))
        except C.PickError as exc:
            return error_json(400, "INVALID_PICKS", str(exc))
        except GenRankError as exc:
            return self.client_error_response(exc, api=True, lang=lang)
        verdict = self._finalize_verdict(lang, verdict, info, bracket, rival=rival, rival_stakes=(rival or {}).get("stakes"))
        receipt_html = T.render_receipt(verdict, base=self.base_url)
        actions_html = T.render_receipt_actions(verdict, base=self.base_url)
        jury_html = T.render_ai_jury(verdict)
        return json_response({"ok": True, "verdict": verdict, "receipt_html": receipt_html, "actions_html": actions_html, "jury_html": jury_html})

    def api_insights(self, lang: str, query: dict) -> Response:
        """GET /api/insights?category={key}&lang=xx — the v2.3 data-discovery payload (real API v2 only)."""
        key = (query.get("category") or "").strip()
        if not key:
            return error_json(400, "VALIDATION_ERROR", i18n.L(lang, "The category parameter is required.", "category 파라미터가 필요합니다."))
        try:
            idx = self.index(lang)
        except GenRankError as exc:
            return self.client_error_response(exc, api=True, lang=lang)
        cat = idx.by_key.get(key)
        if not cat:
            return error_json(404, "UNKNOWN_CATEGORY", i18n.L(lang, "That category does not exist.", "그런 카테고리가 없습니다."))
        if not cat["playable"]:
            return error_json(422, "CATEGORY_NOT_PLAYABLE", i18n.L(lang, "This category does not have enough ranked items for insights.", "이 카테고리는 순위가 충분하지 않아 분석을 계산할 수 없습니다."))
        try:
            body = self.client_for(lang).get_category_rankings(key, limit=20)
            info = C.category_info_from_rankings(body, lang)
            ins = self.category_insights(lang, key, info)
        except C.BracketError as exc:
            return error_json(422, "NO_RANKING_DATA", str(exc))
        except GenRankError as exc:
            return self.client_error_response(exc, api=True, lang=lang)
        if ins is None:
            return error_json(503, "INSIGHTS_UNAVAILABLE", i18n.L(lang, "Insights could not be computed right now.", "지금은 분석을 계산할 수 없습니다."))
        return json_response({"ok": True, "insights": ins, "attribution": C.attribution(lang), "source": "GenRank.com"}, headers={"Cache-Control": "public, max-age=60"})

    def api_reminder_ics(self, lang: str, query: dict) -> Response:
        """GET /api/reminder.ics?cat={key}&name={brand}&lang=xx — tiny RFC 5545 reminder."""
        cat_key = sanitize_name(query.get("cat"), 80)
        champ = sanitize_name(query.get("name"), 60)
        cat_label = cat_key
        idx = self.try_index(lang)
        item = idx.by_key.get(cat_key) if (idx and cat_key) else None
        if item:
            cat_label = idx.name(item, lang)
        now = C.kst_now()
        target = (now + _dt.timedelta(days=1)).replace(hour=20, minute=0, second=0, microsecond=0)
        fmt = lambda d: d.astimezone(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        def esc(s):
            return (
                str(s or "")
                .replace("\\", "\\\\")
                .replace(";", "\\;")
                .replace(",", "\\,")
                .replace("\r", " ")
                .replace("\n", " ")
            )

        if lang == "en":
            summary = f"Blind Verdict Court — try another {cat_label or 'topic'} trial"
            desc = f"Reminder: run another blind trial in {cat_label or 'the court'} (last #1: {champ or '—'}). Ranks and scores from GenRank.com."
        else:
            summary = f"블라인드 결정장애 재판소 — {cat_label or '다음 재판'} 다시 도전"
            desc = f"알림: {cat_label or '법정'}에서 블라인드 재판을 한 번 더 해 보세요 (지난 1위: {champ or '—'}). 순위·점수 출처: GenRank.com."
        page_url = self.base_url + (C.local_category_path(cat_key) if cat_key else "/")
        uid = hashlib.sha1(f"{cat_key}|{champ}|{target.strftime('%Y%m%d')}".encode("utf-8")).hexdigest()[:16] + "@blind-verdict-court"
        ics = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "PRODID:-//Blind Verdict Court//v2.4//" + ("EN" if lang == "en" else "KO"),
                "CALSCALE:GREGORIAN",
                "METHOD:PUBLISH",
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{fmt(now)}",
                f"DTSTART:{fmt(target)}",
                f"DTEND:{fmt(target + _dt.timedelta(minutes=15))}",
                f"SUMMARY:{esc(summary)}",
                f"DESCRIPTION:{esc(desc)}",
                f"URL:{page_url}",
                "BEGIN:VALARM",
                "TRIGGER:-PT10M",
                "ACTION:DISPLAY",
                "DESCRIPTION:" + esc(summary),
                "END:VALARM",
                "END:VEVENT",
                "END:VCALENDAR",
                "",
            ]
        )
        return Response(
            200,
            ics.encode("utf-8"),
            "text/calendar; charset=utf-8",
            {
                "Content-Disposition": 'attachment; filename="blind-verdict-reminder.ics"',
                "Cache-Control": "no-store",
            },
        )

    # ------------------------------------------------------------------ #
    # media endpoints
    # ------------------------------------------------------------------ #
    def card_art_svg(self, query: dict) -> Response:
        name = sanitize_name(query.get("name"), 90) or "?"
        cat = sanitize_name(query.get("cat"), 80)
        variant = sanitize_name(query.get("v"), 80)
        cat_name = sanitize_name(query.get("c"), 60)
        lang = i18n.normalize_lang(query.get("lang")) or "en"
        svg = MEDIA.poster_svg(name, cat, variant, lang, cat_name)
        return Response(200, svg.encode("utf-8"), "image/svg+xml; charset=utf-8", {"Cache-Control": "public, max-age=86400"})

    def api_media(self, lang: str, query: dict) -> Response:
        name = sanitize_name(query.get("name"), 90)
        cat = sanitize_name(query.get("cat"), 80)
        variant = sanitize_name(query.get("v"), 80)
        cat_name = sanitize_name(query.get("c"), 60)
        if not name:
            return error_json(400, "VALIDATION_ERROR", i18n.L(lang, "The name parameter is required.", "name 파라미터가 필요합니다."))
        hint = cat_name if lang == "en" else ""
        res = None
        try:
            res = self.media.lookup(name, lang, hint=hint, category_key=cat)
        except Exception:  # pragma: no cover
            res = None
        art = "/api/card-art.svg?" + "&".join(
            f"{k}={quote(str(v), safe='')}" for k, v in (("name", name), ("cat", cat), ("v", variant), ("lang", lang), ("c", cat_name)) if v
        )
        image = None
        if res:
            image = {"url": res["url"], "width": res.get("width"), "height": res.get("height"), "fit": res.get("fit"), "credit": res.get("credit")}
        return json_response({"ok": True, "name": name, "lang": lang, "image": image, "art": art})

    # ------------------------------------------------------------------ #
    # SEO + assets
    # ------------------------------------------------------------------ #
    def robots(self) -> Response:
        txt = f"User-agent: *\nAllow: /\nSitemap: {self.base_url}/sitemap.xml\n"
        return Response(200, txt.encode("utf-8"), "text/plain; charset=utf-8", {"Cache-Control": "public, max-age=3600"})

    def sitemap(self) -> Response:
        base = self.base_url
        ko = self.client_for("ko")
        ed = ko.cached_edition()
        lastmod = ed.get("week_start") or C.kst_date_str()
        rows = [("/", "1.0", "daily", lastmod), ("/?lang=en", "1.0", "daily", lastmod)]
        idx = self.try_index("ko")
        if idx:
            for c in idx.playable:
                rows.append((C.local_category_path(c["key"]), "0.7", "weekly", lastmod))
                rows.append((C.local_category_path(c["key"]) + "?lang=en", "0.6", "weekly", lastmod))
        else:
            for f in C.FEATURED:
                rows.append((C.local_category_path(f["key"]), "0.7", "weekly", lastmod))
        seen = set()
        for f in C.FEATURED:
            body = ko.cached_ranking(f["key"])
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
        keys = ("t", "c", "k", "n", "r", "p", "vt", "w", "m", "cn", "lang")
        p = {k: query.get(k) for k in keys}
        p["lang"] = i18n.normalize_lang(p.get("lang")) or "ko"
        ed = self.client_for(p["lang"]).cached_edition()
        if not p.get("w"):
            p["w"] = ed.get("week_start") or ""
        if not p.get("m"):
            p["m"] = ed.get("methodology_version") or ""
        idx = self.try_index(p["lang"])
        if idx and p.get("k"):
            item = idx.by_key.get(p["k"])
            if item:
                if not p.get("c") and p.get("t") in ("category", "vs", "home"):
                    p["c"] = idx.name(item, p["lang"])
                if not p.get("cn"):
                    p["cn"] = idx.name(item, p["lang"])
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
def flatten_query(qs: str) -> dict:
    from urllib.parse import parse_qs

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

    def _request_lang(self, query: dict) -> tuple[str, bool]:
        cookies = i18n.parse_cookie(self.headers.get("Cookie"))
        explicit = i18n.normalize_lang(query.get("lang"))
        lang = i18n.choose_lang(query.get("lang"), cookies.get(i18n.COOKIE_NAME), self.headers.get("Accept-Language"))
        return lang, bool(explicit)

    def _send(self, resp: Response):
        self._status = resp.status
        body = resp.body or b""
        self.send_response(resp.status)
        self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        if getattr(self, "_explicit_lang", None):
            self.send_header("Set-Cookie", f"{i18n.COOKIE_NAME}={self._explicit_lang}; Path=/; Max-Age=31536000; SameSite=Lax")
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
        self._explicit_lang = None
        try:
            resp = self._route_get()
        except Exception as exc:  # pragma: no cover - last resort
            sys.stderr.write(f"[error] {type(exc).__name__}: {exc}\n")
            resp = error_json(500, "INTERNAL_ERROR", "An unexpected server error occurred. Please try again shortly.")
        self._send(resp)

    def do_POST(self):
        self._explicit_lang = None
        try:
            parts = urlsplit(self.path)
            path = parts.path
            query = flatten_query(parts.query)
            lang, explicit = self._request_lang(query)
            self._explicit_lang = lang if explicit else None
            if path == "/api/verdict":
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0 or length > 16384:
                    self._send(error_json(400, "VALIDATION_ERROR", "The request body length is not valid."))
                    return
                raw = self.rfile.read(length) if length else b""
                self._send(self.app.api_verdict(raw, request_lang=lang))
                return
            if path.startswith("/api/"):
                self._send(error_json(405, "METHOD_NOT_ALLOWED", "This API only supports GET."))
                return
            self._send(self.app.error_page(lang, 405, i18n.L(lang, "Method not allowed", "허용되지 않는 요청입니다"), i18n.L(lang, "This address only accepts GET requests.", "이 주소는 GET 요청만 받습니다.")))
        except Exception as exc:  # pragma: no cover
            sys.stderr.write(f"[error] {type(exc).__name__}: {exc}\n")
            self._send(error_json(500, "INTERNAL_ERROR", "An unexpected server error occurred."))

    # -- routing ----------------------------------------------------------- #
    def _route_get(self) -> Response:
        parts = urlsplit(self.path)
        path = parts.path or "/"
        query = flatten_query(parts.query)
        app = self.app
        lang, explicit = self._request_lang(query)
        self._explicit_lang = lang if explicit else None

        if len(path) > 400 or "\x00" in path or ".." in path:
            return app.error_page(lang, 404, i18n.L(lang, "Not found", "찾을 수 없습니다"), i18n.L(lang, "Please check the address again.", "주소를 다시 확인해 주세요."))

        if path in ("/index.html", "/index.htm"):
            return Response(301, b"", "text/html; charset=utf-8", {"Location": "/"})

        # static + meta
        if path.startswith("/static/"):
            name = path[len("/static/"):]
            resp = app.static_file(name)
            if resp:
                return resp
            return app.error_page(lang, 404, i18n.L(lang, "Not found", "찾을 수 없습니다"), i18n.L(lang, "The requested file does not exist.", "요청한 파일이 없습니다."))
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

        if path == "/api/card-art.svg":
            return app.card_art_svg(query)

        # JSON API
        if path.startswith("/api/"):
            if path == "/api/health":
                return app.api_health(lang)
            if path == "/api/categories":
                return app.api_categories(lang, query)
            if path == "/api/insights":
                return app.api_insights(lang, query)
            if path == "/api/bracket":
                return app.api_bracket(lang, query)
            if path == "/api/media":
                return app.api_media(lang, query)
            if path == "/api/reminder.ics":
                return app.api_reminder_ics(lang, query)
            if path == "/api/verdict":
                return error_json(405, "METHOD_NOT_ALLOWED", i18n.L(lang, "Call this endpoint with POST.", "POST로 호출해 주세요."))
            return error_json(404, "NOT_FOUND", i18n.L(lang, "No such API path.", "그런 API 경로가 없습니다."))

        # pages
        if path == "/" or path == "":
            return app.home(lang)

        segs = [unquote(s) for s in path.strip("/").split("/") if s != ""]
        if len(segs) == 2:
            prefix, slug = segs[0], segs[1]
            if prefix == "c":
                return app.category(lang, slug.lower(), query)
            if prefix == "e":
                return app.entity(lang, slug)
            if prefix == "q":
                return app.question(lang, slug)
            if prefix == "vs":
                return app.vs(lang, slug.lower(), query)
            if prefix == "r":
                return app.receipt(lang, slug.lower(), query)
        return app.error_page(lang, 404, i18n.L(lang, "Not found", "찾을 수 없습니다"), i18n.L(lang, "There is no page at this address. Please check the address again.", "요청하신 주소의 페이지가 없습니다. 주소를 다시 확인해 주세요."), back_href="/", back_label=i18n.L(lang, "Back to the court home", "재판소 홈으로"))


class CourtHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, app: CourtApp, handler=CourtHandler):
        self.app = app
        super().__init__(addr, handler)


def make_app(client: GenRankClient | None = None, base_url: str | None = None, *, clients: dict | None = None, media_resolver=None) -> CourtApp:
    return CourtApp(client=client, base_url=base_url, clients=clients, media_resolver=media_resolver)


def create_server(host: str = "127.0.0.1", port: int = 8000, app: CourtApp | None = None) -> CourtHTTPServer:
    app = app or make_app()
    server = CourtHTTPServer((host, port), app)
    if not app.base_url or app.base_url.endswith(":8000"):
        bound_port = server.server_address[1]
        if bound_port != 8000 and os.environ.get("PUBLIC_BASE_URL") is None:
            app.base_url = f"http://localhost:{bound_port}"
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description="Blind Verdict Court server (v2)")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = parser.parse_args(argv)

    clients = {"en": GenRankClient(language="en"), "ko": GenRankClient(language="ko")}
    base_url = os.environ.get("PUBLIC_BASE_URL") or f"http://localhost:{args.port}"
    app = make_app(base_url=base_url, clients=clients)
    server = CourtHTTPServer((args.host, args.port), app)
    sys.stderr.write(
        f"Blind Verdict Court v2 listening on http://{args.host}:{args.port} "
        f"(en={clients['en'].mode}, ko={clients['ko'].mode}, api_key={'set' if clients['ko'].has_api_key else 'missing'}, media={'wiki' if app.media.allow_network else 'offline'})\n"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
