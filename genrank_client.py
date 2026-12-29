"""GenRank.com API v2 client for 블라인드 결정장애 재판소 (Blind Verdict Court).

Design notes
------------
* The API key is read **only** from ``os.environ.get("GENRANK_API_KEY")`` (or an
  explicit ``api_key`` argument used by tests). It is never logged, never put in
  a URL, never serialised into cache metadata and never returned by ``stats()``.
* Every successful response is stored on disk under ``data/cache/`` (git-ignored)
  together with its strong ETag, so the next check can send ``If-None-Match`` and
  accept a cheap ``304 Not Modified``.
* Freshness follows the GenRank.com editions: ``GET /runs?language=ko&weeks=2``
  tells us the latest *completed* Korean week. A cached ranking from an older
  week is revalidated immediately instead of waiting for its TTL.
* When the API is unreachable / rate limited (429) / 5xx and a cached copy
  exists, the cached copy is served instead of failing (``self.last_stale`` is
  set to True for the current call). Daily quota exhaustion pauses network calls
  until ``retry_at``.
* Without ``GENRANK_API_KEY`` (and without an injected transport) the client runs
  in ``fixture`` mode and reads the small local sample files in ``data/`` so the
  app still boots for local demos and tests.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_URL = "https://www.genrank.com/api/v2"
USER_AGENT = "blind-verdict-court/2.0 (GenRank.com API v2 client)"
DEFAULT_LANGUAGE = "ko"
DEFAULT_TIMEOUT = 15
# How many weekly runs to ask for per language. The English national run is
# published less often than the Korean one, so look further back (the latest
# *completed* week is picked from the list either way).
RUNS_WEEKS = {"ko": 2, "en": 12}


def _msg(lang: str, en: str, ko: str) -> str:
    return en if lang == "en" else ko

_SAFE_CATEGORY_KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
_SAFE_SLUG = re.compile(r"^[^\x00-\x1f/?&#%]{1,120}$")


# --------------------------------------------------------------------------- #
# errors
# --------------------------------------------------------------------------- #
class GenRankError(Exception):
    """Base error. ``message`` is safe to show to end users (Korean)."""

    code = "GENRANK_ERROR"
    status = 502

    def __init__(self, message, *, code=None, status=None, retry_after=None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status is not None:
            self.status = status
        self.retry_after = retry_after


class GenRankConfigError(GenRankError):
    code = "UNAUTHORIZED"
    status = 503


class GenRankNotFound(GenRankError):
    code = "NOT_FOUND"
    status = 404


class GenRankGone(GenRankError):
    code = "GONE"
    status = 410


class GenRankRateLimited(GenRankError):
    code = "RATE_LIMITED"
    status = 429


class GenRankUnavailable(GenRankError):
    code = "UNAVAILABLE"
    status = 503


class GenRankResponseError(GenRankError):
    code = "INTERNAL_ERROR"
    status = 502


class TransportError(Exception):
    """Raised by a transport when the network itself fails."""


# --------------------------------------------------------------------------- #
# transport
# --------------------------------------------------------------------------- #
class UrllibTransport:
    """Tiny GET-only transport built on the standard library."""

    def get(self, url, headers, timeout=DEFAULT_TIMEOUT):
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, hdrs, resp.read()
        except urllib.error.HTTPError as exc:
            body = b""
            try:
                body = exc.read()
            except Exception:  # pragma: no cover - defensive
                pass
            hdrs = {}
            try:
                hdrs = {k.lower(): v for k, v in exc.headers.items()}
            except Exception:  # pragma: no cover - defensive
                pass
            return exc.code, hdrs, body
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TransportError(str(exc)) from exc


# --------------------------------------------------------------------------- #
# client
# --------------------------------------------------------------------------- #
class GenRankClient:
    def __init__(
        self,
        api_key=None,
        *,
        cache_dir=None,
        fixture_dir=None,
        base_url=BASE_URL,
        transport=None,
        language=DEFAULT_LANGUAGE,
        revalidate_seconds=1800,
        runs_ttl_seconds=600,
        slow_ttl_seconds=21600,
        max_wait_seconds=1.5,
        timeout=DEFAULT_TIMEOUT,
    ):
        # The key comes from the environment only. Tests may inject one explicitly.
        if api_key is None:
            api_key = os.environ.get("GENRANK_API_KEY", "") or ""
        api_key = str(api_key).strip()
        self._key = api_key
        self.language = "en" if str(language).lower().startswith("en") else "ko"
        self.base_url = base_url.rstrip("/")
        self.revalidate_seconds = revalidate_seconds
        self.runs_ttl_seconds = runs_ttl_seconds
        self.slow_ttl_seconds = slow_ttl_seconds
        self.max_wait_seconds = max_wait_seconds
        self.timeout = timeout

        root = Path(cache_dir) if cache_dir else Path(__file__).resolve().parent / "data" / "cache"
        self.cache_dir = root
        self.fixture_dir = Path(fixture_dir) if fixture_dir else Path(__file__).resolve().parent / "data"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # live == True whenever a key exists (either the real HTTP transport or an injected fake one)
        self.live = bool(self._key)
        self._transport_explicit = transport is not None
        self._transport = transport or (UrllibTransport() if self._key else None)
        self._lock = threading.RLock()
        self._hour = []  # request timestamps within the last 60s
        self._per_minute = 30
        self._quota_blocked_until = 0.0
        self._last_request_ts = 0.0
        self._stats_calls = 0
        # per-public-call flag
        self.last_stale = False
        self.last_error_code = None

    # -- tiny helpers ------------------------------------------------------ #
    def __repr__(self):  # never reveal the key
        return f"<GenRankClient mode={'live' if self.live else 'fixture'} lang={self.language}>"

    def _m(self, en: str, ko: str) -> str:
        """Pick an error message in this client's language."""
        return _msg(self.language, en, ko)

    @property
    def transport_is_default(self) -> bool:
        """True when the client would talk to the real network (no test transport injected)."""
        return (not self._transport_explicit) and isinstance(self._transport, UrllibTransport)

    def clone_with_language(self, language: str) -> "GenRankClient":
        """A sibling client for another language sharing the same cache dir / transport / key."""
        other = GenRankClient(
            api_key=self._key,
            cache_dir=self.cache_dir,
            fixture_dir=self.fixture_dir,
            base_url=self.base_url,
            transport=self._transport,
            language=language,
            revalidate_seconds=self.revalidate_seconds,
            runs_ttl_seconds=self.runs_ttl_seconds,
            slow_ttl_seconds=self.slow_ttl_seconds,
            max_wait_seconds=self.max_wait_seconds,
            timeout=self.timeout,
        )
        other._transport_explicit = self._transport_explicit
        return other

    def _runs_weeks(self) -> int:
        return RUNS_WEEKS.get(self.language, 2)

    @property
    def mode(self):
        return "live" if self.live else "fixture"

    @property
    def has_api_key(self):
        return bool(self._key)

    def _now(self):
        return time.time()

    def _url(self, path, params):
        query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None})
        return f"{self.base_url}{path}" + (f"?{query}" if query else "")

    def _cache_path(self, name):
        return self.cache_dir / name

    def _load_entry(self, name):
        p = self._cache_path(name)
        if not p.exists():
            return None
        try:
            with p.open("r", encoding="utf-8") as fh:
                entry = json.load(fh)
            if isinstance(entry, dict) and isinstance(entry.get("body"), dict):
                return entry
        except (OSError, ValueError):
            return None
        return None

    def _save_entry(self, name, entry):
        p = self._cache_path(name)
        tmp = p.with_suffix(p.suffix + ".tmp")
        try:
            with tmp.open("w", encoding="utf-8") as fh:
                json.dump(entry, fh, ensure_ascii=False)
            os.replace(tmp, p)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass

    @staticmethod
    def _entity_cache_name(slug, language, prefix="entity"):
        digest = hashlib.sha1(slug.encode("utf-8")).hexdigest()[:16]
        return f"{prefix}_{digest}_{language}.json"

    # -- fixtures ---------------------------------------------------------- #
    def _fixture_categories(self):
        p = self.fixture_dir / "categories.json"
        if not p.exists():
            raise GenRankUnavailable(
                self._m("Sample data is missing. Set GENRANK_API_KEY to load live data from GenRank.com.", "예시 데이터가 없습니다. GENRANK_API_KEY를 설정하면 GenRank.com에서 바로 불러옵니다."),
                code="FIXTURE_MISSING",
            )
        with p.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def _fixture_ranking(self, key):
        if not _SAFE_CATEGORY_KEY.match(key or ""):
            return None
        p = self.fixture_dir / "rankings" / f"{key}.json"
        if not p.exists():
            return None
        try:
            with p.open("r", encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return None

    def _fixture_edition(self):
        week, version = None, None
        rdir = self.fixture_dir / "rankings"
        if rdir.is_dir():
            for f in sorted(rdir.glob("*.json")):
                try:
                    with f.open("r", encoding="utf-8") as fh:
                        d = json.load(fh)
                except (OSError, ValueError):
                    continue
                w = d.get("week_start") or (d.get("meta") or {}).get("week_start")
                v = d.get("methodology_version") or (d.get("meta") or {}).get("methodology_version")
                if w and (week is None or w > week):
                    week = w
                if v and version is None:
                    version = v
        return {"week_start": week, "methodology_version": version, "in_progress": False, "source": "fixture"}

    # -- rate limit handling ----------------------------------------------- #
    def _throttle(self):
        now = self._now()
        self._hour = [t for t in self._hour if now - t < 60.0]
        if len(self._hour) >= self._per_minute:
            wait = 60.0 - (now - self._hour[0])
            if wait > self.max_wait_seconds:
                raise GenRankRateLimited(
                    self._m(f"GenRank.com is busy right now. Try again in {int(wait) + 1}s.", f"GenRank.com 요청이 잠시 몰렸습니다. {int(wait) + 1}초 뒤에 다시 시도해 주세요."),
                    code="RATE_LIMITED",
                    status=429,
                    retry_after=int(wait) + 1,
                )
            time.sleep(max(0.0, wait))
            now = self._now()
            self._hour = [t for t in self._hour if now - t < 60.0]
        self._hour.append(now)
        self._last_request_ts = now

    def _quota_blocked(self):
        return self._now() < self._quota_blocked_until

    @staticmethod
    def _parse_retry(headers, body):
        val = None
        if isinstance(body, dict):
            val = body.get("retry_after_seconds")
            if val is None and body.get("retry_at"):
                try:
                    ts = body["retry_at"].replace("Z", "+00:00")
                    import datetime as _dt

                    dt = _dt.datetime.fromisoformat(ts)
                    val = max(1, int((dt - _dt.datetime.now(_dt.timezone.utc)).total_seconds()))
                except ValueError:
                    val = None
        if val is None:
            raw = headers.get("retry-after")
            if raw:
                try:
                    val = int(float(raw))
                except ValueError:
                    val = None
        try:
            return int(val) if val is not None else None
        except (TypeError, ValueError):
            return None

    # -- core request ------------------------------------------------------ #
    def _request(self, path, params, *, cache_name, ttl, expected_week=None, allow_stale=True):
        """Return the JSON body for ``path`` using the disk cache + ETag revalidation."""
        with self._lock:
            entry = self._load_entry(cache_name)
            now = self._now()

            stale = entry is None or (now - float(entry.get("checked_at") or 0)) > ttl
            if expected_week and entry is not None:
                cached_week = entry.get("week_start")
                if cached_week and cached_week != expected_week:
                    stale = True

            if not stale:
                return entry["body"]

            if self._quota_blocked():
                if entry is not None and allow_stale:
                    self.last_stale = True
                    return entry["body"]
                raise GenRankRateLimited(
                    self._m("Today's GenRank.com request limit is used up. Data refreshes after midnight KST.", "GenRank.com 오늘 요청 한도를 다 썼습니다. 한국 시간 자정 이후에 다시 불러옵니다."),
                    code="QUOTA_EXCEEDED",
                    status=429,
                    retry_after=int(max(1, self._quota_blocked_until - now)),
                )

            url = self._url(path, params)
            headers = {
                "Authorization": "Bearer " + self._key,
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            }
            if entry is not None and entry.get("etag"):
                headers["If-None-Match"] = entry["etag"]

            try:
                self._throttle()
            except GenRankRateLimited:
                if entry is not None and allow_stale:
                    self.last_stale = True
                    return entry["body"]
                raise

            try:
                status, hdrs, raw = self._transport.get(url, headers, self.timeout)
            except TransportError as exc:
                if entry is not None and allow_stale:
                    self.last_stale = True
                    return entry["body"]
                raise GenRankUnavailable(
                    self._m("Could not reach the GenRank.com API. Please try again shortly.", "GenRank.com API에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요."),
                    code="NETWORK_ERROR",
                ) from exc

            self._stats_calls += 1
            try:
                limit = int(hdrs.get("x-ratelimit-limit") or 0)
                if limit > 0:
                    self._per_minute = limit
            except (TypeError, ValueError):
                pass

            if status == 304 and entry is not None:
                entry["checked_at"] = self._now()
                self._save_entry(cache_name, entry)
                return entry["body"]

            body = None
            if raw:
                try:
                    body = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    body = None

            if status == 200 and isinstance(body, dict):
                meta = body.get("meta") if isinstance(body.get("meta"), dict) else {}
                new_entry = {
                    "path": path,
                    "params": params or {},
                    "etag": hdrs.get("etag"),
                    "fetched_at": self._now(),
                    "checked_at": self._now(),
                    "week_start": body.get("week_start") or meta.get("week_start"),
                    "body": body,
                }
                self._save_entry(cache_name, new_entry)
                return body

            code = (body or {}).get("code") if isinstance(body, dict) else None
            api_message = (body or {}).get("error") if isinstance(body, dict) else None

            if status == 429:
                retry = self._parse_retry(hdrs, body)
                if code == "QUOTA_EXCEEDED":
                    wait = retry or 3600
                    self._quota_blocked_until = self._now() + min(max(wait, 30), 900)
                if entry is not None and allow_stale:
                    self.last_stale = True
                    self.last_error_code = code or "RATE_LIMITED"
                    return entry["body"]
                wait_txt = self._m(f" in {retry}s.", " in a moment.") if retry else self._m(" in a moment.", " 잠시 뒤에")
                raise GenRankRateLimited(
                    self._m(f"GenRank.com rate limit hit.{wait_txt} Please try again.", f"GenRank.com 요청 한도에 걸렸습니다.{wait_txt} 다시 시도해 주세요."),
                    code=code or "RATE_LIMITED",
                    status=429,
                    retry_after=retry,
                )

            if status in (401, 403):
                self.last_error_code = code or "UNAUTHORIZED"
                raise GenRankConfigError(
                    self._m("The GenRank.com API key is missing or invalid. Check GENRANK_API_KEY on the server.", "GenRank.com API 키가 없거나 사용할 수 없습니다. 서버의 GENRANK_API_KEY 설정을 확인해 주세요."),
                    code=code or "UNAUTHORIZED",
                    status=503,
                )

            if status == 404:
                self.last_error_code = code or "NOT_FOUND"
                raise GenRankNotFound(
                    self._m("That item does not exist on GenRank.com.", "GenRank.com에 해당 항목이 없습니다."),
                    code=code or "NOT_FOUND",
                    status=404,
                )

            if status == 410:
                self.last_error_code = code or "GONE"
                raise GenRankGone(
                    self._m("This item was removed from the GenRank.com index.", "GenRank.com 인덱스에서 제거된 항목입니다."),
                    code=code or "GONE",
                    status=410,
                )

            if status >= 500 or status == 0:
                if entry is not None and allow_stale:
                    self.last_stale = True
                    self.last_error_code = code or "UNAVAILABLE"
                    return entry["body"]
                raise GenRankUnavailable(
                    self._m("The GenRank.com API is not responding right now. Please try again shortly.", "GenRank.com API가 지금 응답하지 않습니다. 잠시 뒤 다시 시도해 주세요."),
                    code=code or "UNAVAILABLE",
                    status=503,
                )

            self.last_error_code = code or f"HTTP_{status}"
            raise GenRankResponseError(
                api_message or self._m(f"GenRank.com API returned an unexpected response ({status}).", f"GenRank.com API가 예상치 못한 응답을 보냈습니다 ({status})."),
                code=code or f"HTTP_{status}",
                status=502,
            )

    # -- public API -------------------------------------------------------- #
    def _live_guard(self):
        if not self._transport:
            return False
        return self.live

    def get_categories(self):
        """GET /categories?language=ko&limit=1000 — full flat Korean category tree."""
        self.last_stale = False
        if not self._live_guard():
            return self._fixture_categories()
        return self._request(
            "/categories",
            {"language": self.language, "limit": "1000"},
            cache_name=f"categories_{self.language}.json",
            ttl=self.slow_ttl_seconds,
        )

    def get_category_rankings(self, key, limit=20):
        """GET /categories/{key}/rankings?language=ko&limit=20 — top rows of the latest kept edition."""
        self.last_stale = False
        if not _SAFE_CATEGORY_KEY.match(key or ""):
            raise GenRankNotFound(self._m("That category does not exist.", "그런 카테고리가 없습니다."), code="NOT_FOUND", status=404)
        if not self._live_guard():
            body = self._fixture_ranking(key)
            if body is None:
                raise GenRankUnavailable(
                    self._m("No local sample exists for this category. Set GENRANK_API_KEY to load it from GenRank.com.", "이 카테고리의 순위는 로컬 예시 데이터에 없습니다. GENRANK_API_KEY를 설정하면 GenRank.com에서 불러옵니다."),
                    code="FIXTURE_MISSING",
                )
            return body

        week = None
        try:
            week = self.latest_edition().get("week_start")
        except GenRankError:
            week = None
        params = {"language": self.language, "limit": str(max(1, min(int(limit), 100)))}
        cache_name = f"rankings_{key}_{self.language}.json"
        try:
            return self._request(
                f"/categories/{key}/rankings",
                params,
                cache_name=cache_name,
                ttl=self.revalidate_seconds,
                expected_week=week,
            )
        except GenRankError as exc:
            # last resort: a local fixture of the same category keeps the demo alive
            fx = self._fixture_ranking(key)
            if fx is not None and isinstance(exc, (GenRankUnavailable, GenRankConfigError)):
                self.last_stale = True
                return fx
            raise

    def cached_ranking(self, key):
        """Return the cached (or fixture) ranking body for a category without any network call, or None."""
        if not _SAFE_CATEGORY_KEY.match(key or ""):
            return None
        entry = self._load_entry(f"rankings_{key}_{self.language}.json")
        if entry is not None:
            return entry["body"]
        return self._fixture_ranking(key)

    def get_entity_overview(self, slug):
        """GET /entities/{slug}/overview?language=ko — one call for the entity page."""
        self.last_stale = False
        if not slug or not _SAFE_SLUG.match(slug):
            raise GenRankNotFound(self._m("That brand does not exist.", "그런 브랜드가 없습니다."), code="NOT_FOUND", status=404)
        if not self._live_guard():
            raise GenRankUnavailable(
                self._m("Brand pages open only with a GenRank.com API key.", "브랜드 페이지는 GenRank.com API 키가 있어야 열립니다."),
                code="FIXTURE_MISSING",
            )
        quoted = urllib.parse.quote(slug, safe="")
        return self._request(
            f"/entities/{quoted}/overview",
            {"language": self.language},
            cache_name=self._entity_cache_name(slug, self.language, "entity"),
            ttl=self.revalidate_seconds,
        )

    def get_question_results(self, slug):
        """GET /questions/{slug}/results?language=ko — answers per AI service for one question."""
        self.last_stale = False
        if not slug or not _SAFE_SLUG.match(slug):
            raise GenRankNotFound(self._m("That question does not exist.", "그런 질문이 없습니다."), code="NOT_FOUND", status=404)
        if not self._live_guard():
            raise GenRankUnavailable(
                self._m("Question pages open only with a GenRank.com API key.", "질문 페이지는 GenRank.com API 키가 있어야 열립니다."),
                code="FIXTURE_MISSING",
            )
        quoted = urllib.parse.quote(slug, safe="")
        return self._request(
            f"/questions/{quoted}/results",
            {"language": self.language},
            cache_name=self._entity_cache_name(slug, self.language, "question"),
            ttl=self.slow_ttl_seconds,
        )

    def get_models(self):
        """GET /models?language=ko — the AI panel (name + weight). Non-fatal on failure."""
        self.last_stale = False
        if not self._live_guard():
            return {"models": []}
        try:
            return self._request(
                "/models",
                {"language": self.language},
                cache_name=f"models_{self.language}.json",
                ttl=self.slow_ttl_seconds,
            )
        except GenRankError:
            return {"models": []}

    def latest_edition(self):
        """GET /runs?language=xx&weeks=N — latest *completed* national week for this language."""
        self.last_stale = False
        if not self._live_guard():
            return self._fixture_edition()
        weeks = self._runs_weeks()
        body = self._request(
            "/runs",
            {"language": self.language, "weeks": str(weeks)},
            cache_name=f"runs_{self.language}_w{weeks}.json",
            ttl=self.runs_ttl_seconds,
        )
        runs = body.get("runs") or []
        completed, running = [], False
        for r in runs:
            if not isinstance(r, dict):
                continue
            if r.get("scope", "national") not in ("national", None):
                continue
            if r.get("language") not in (self.language, None):
                continue
            if r.get("status") == "completed" and r.get("week_start"):
                completed.append(r["week_start"])
            elif r.get("status") == "running":
                running = True
        return {
            "week_start": max(completed) if completed else None,
            "in_progress": running,
            "source": "genrank-api",
        }

    # -- read-only summaries (no network) ---------------------------------- #
    def cached_edition(self):
        """Latest week / methodology visible in local cache or fixtures, without any API call."""
        week, version = None, None
        try:
            runs_entry = self._load_entry(f"runs_{self.language}_w{self._runs_weeks()}.json")
            if runs_entry:
                body = runs_entry.get("body") or {}
                for r in body.get("runs") or []:
                    if (
                        isinstance(r, dict)
                        and r.get("status") == "completed"
                        and r.get("scope", "national") == "national"
                        and r.get("language") in (self.language, None)
                        and r.get("week_start")
                    ):
                        if week is None or r["week_start"] > week:
                            week = r["week_start"]
        except Exception:  # pragma: no cover - defensive
            pass
        try:
            for f in sorted(self.cache_dir.glob(f"rankings_*_{self.language}.json")):
                try:
                    with f.open("r", encoding="utf-8") as fh:
                        e = json.load(fh)
                except (OSError, ValueError):
                    continue
                w = e.get("week_start")
                if w and (week is None or w > week):
                    week = w
                b = e.get("body") or {}
                v = b.get("methodology_version") or (b.get("meta") or {}).get("methodology_version")
                if v and version is None:
                    version = v
        except Exception:  # pragma: no cover - defensive
            pass
        if week is None or version is None:
            # Fixture fallback only applies to the Korean samples (the English
            # index has no local samples).
            if self.language == "ko":
                fx = self._fixture_edition()
                week = week or fx.get("week_start")
                version = version or fx.get("methodology_version")
        return {"week_start": week, "methodology_version": version}

    def rankings_cached_count(self):
        names = set()
        for f in self.cache_dir.glob(f"rankings_*_{self.language}.json"):
            names.add(f.name)
        rdir = self.fixture_dir / "rankings"
        if rdir.is_dir():
            for f in rdir.glob("*.json"):
                names.add(f"rankings_{f.stem}_{self.language}.json")
        return len(names)

    def stats(self):
        """Public, key-free health summary."""
        ed = self.cached_edition()
        return {
            "mode": self.mode,
            "has_api_key": self.has_api_key,
            "latest_week": ed.get("week_start"),
            "methodology_version": ed.get("methodology_version"),
            "rankings_cached": self.rankings_cached_count(),
            "api_calls_this_process": self._stats_calls,
            "last_error_code": self.last_error_code,
        }
