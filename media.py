"""Visual resolver for blind A-vs-B duel cards (v2.2 — 3-tier real photo lookup).

Two layers, both blind-safe (no rank, score, delta or #1 badge ever appears):

1. **Real photos** — resolved server-side and cached on disk under
   ``data/media_cache/`` (git-ignored). Only ``https://upload.wikimedia.org/...``
   / ``https://thumb.wikimedia.org/...`` HTTPS URLs are accepted. Three tiers:

   * **Tier 1 — native Wikipedia** (``ko`` or ``en``) pageimages / search,
     the original fast path (with the v2.1 zero-crop ``fit`` rules).
   * **Tier 2 — cross-language Wikipedia**: for Korean entries that miss the
     Korean Wikipedia (``말티푸`` …), map to the English title via the entity's
     English name, a compact KO→EN table, or ``ko.wikipedia`` langlinks, then
     resolve the English pageimage with category context (``dog``, ``coffee`` …).
   * **Tier 3 — Wikimedia Commons photo search**: ``generator=search`` in the
     File namespace, strictly filtered to real photographs (JPEG/PNG/WebP,
     ≥300px wide, sane aspect ratio, no SVG/PDF, no logos/icons/maps/flags).
2. **Editorial SVG poster card** — ``poster_svg()`` renders a bespoke
   cream/ink/vermilion/forest newspaper poster (big serif monogram + a
   category-specific line-art motif + halftone texture) so a card is never a
   broken image. Served by ``GET /api/card-art.svg``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

PAPER = "#F6F2EA"
PAPER_DEEP = "#EDE6D8"
RECEIPT = "#FFFEFA"
INK = "#171614"
RULE = "#CFC7B8"
STAMP = "#C83E2B"
FOREST = "#1E3A2F"

WIKI_USER_AGENT = "BlindVerdictCourt/2.0 (https://blind-verdict-capkp.sprites.app; blindcard@example.org) python-urllib/3.12"
WIKI_TIMEOUT = 6.0
WIKI_MIN_INTERVAL = 0.34  # polite pacing: ~3 requests/second across threads
OK_TTL = 14 * 86400
NONE_TTL = 3 * 86400
ERR_TTL = 2 * 3600
_ALLOWED_HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org")
_STOP = {"the", "a", "an", "of", "and", "&", "la", "le", "el", "de", "for", "with"}

# v2.2: cache schema version. v1 entries saved a plain "none" for a Tier-1-only
# miss (the text poster fallback); those are treated as stale and re-resolved
# through Tier 2/3 the next time they are read.
CACHE_VERSION = 2

# Tier 3 — Wikimedia Commons photo search guard rails.
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
COMMONS_OK_MIME = ("image/jpeg", "image/png", "image/webp")
COMMONS_MIN_WIDTH = 300
COMMONS_MIN_HEIGHT = 200
COMMONS_MIN_RATIO = 0.55  # width / height bounds (reject banners, strips, extreme panos)
COMMONS_MAX_RATIO = 2.6
_COMMONS_RESULTS = 6

# Logo / icon / map / flag style files are never real photos.
_NON_PHOTO_RE = re.compile(
    r"(?:^|[^a-z0-9])(logos?|icons?|maps?|flags?|emblems?|coat[ _-]of[ _-]arms|wordmarks?|seals?|symbols?|diagrams?|charts?|banners?|screenshots?)(?:[^a-z0-9]|$)",
    re.IGNORECASE,
)
# Commons-only extra rejects: documents, prints, banknotes, maps-of … not photographs.
_COMMONS_REJECT_RE = re.compile(
    r"(?:^|[^a-z0-9])(manuscripts?|posters?|banknotes?|coins?|proofs?|locator|orthographic|projections?|colones?)(?:[^a-z0-9]|$)",
    re.IGNORECASE,
)

# Compact KO → EN title table for popular breeds / brands / foods. Used as a
# Tier-2/Tier-3 query seed when the Korean name has no Korean Wikipedia page
# (e.g. 말티푸 has no ko article, en has no article either → Commons search).
_KO_EN_OVERRIDES = {
    # Dogs
    "말티푸": "Maltipoo",
    "말티즈": "Maltese dog",
    "비숑 프리제": "Bichon Frise",
    "비숑": "Bichon Frise",
    "포메라니안": "Pomeranian dog",
    "푸들": "Poodle",
    "토이 푸들": "Toy Poodle",
    "스탠다드 푸들": "Standard Poodle",
    "푸들 (토이 / 미니어처)": "Toy Poodle",
    "시추": "Shih Tzu",
    "치와와": "Chihuahua (dog breed)",
    "웰시 코기": "Welsh Corgi",
    "코기": "Welsh Corgi",
    "골든 리트리버": "Golden Retriever",
    "래브라도 리트리버": "Labrador Retriever",
    "진돗개": "Korean Jindo",
    "시바견": "Shiba Inu",
    "보더 콜리": "Border Collie",
    "믹스견": "Mixed-breed dog",
    "요크셔테리어": "Yorkshire Terrier",
    "요크셔 테리어": "Yorkshire Terrier",
    "캐벌리어 킹 찰스 스패니얼": "Cavalier King Charles Spaniel",
    "그레이트 데인": "Great Dane",
    "그레이트 데인 (개 품종)": "Great Dane",
    "꼬똥 드 툴레아": "Coton de Tulear",
    "달마시안": "Dalmatian (dog)",
    "불독": "Bulldog",
    "프렌치 불독": "French Bulldog",
    "복서": "Boxer (dog)",
    "도베르만": "Dobermann",
    "허스키": "Siberian Husky",
    "사모예드": "Samoyed dog",
    "비글": "Beagle",
    "뉴펀들랜드": "Newfoundland dog",
    "세인트 버나드": "St. Bernard (dog)",
    "미니어처 슈나우저": "Miniature Schnauzer",
    "슈나우저": "Schnauzer",
    "코카 스패니얼": "Cocker Spaniel",
    "폼스키": "Pomsky",
    "카바푸": "Cavapoo",
    "골든두들": "Goldendoodle",
    "래브라두들": "Labradoodle",
    # Cafes & bakeries
    "스타벅스": "Starbucks",
    "컴포즈커피": "Compose Coffee",
    "메가커피": "Mega Coffee",
    "메가엠지씨커피": "Mega MGC Coffee",
    "빽다방": "Paik's Coffee",
    "투썸": "A Twosome Place",
    "투썸플레이스": "A Twosome Place",
    "더벤티": "The Venti",
    "이디야": "Ediya Coffee",
    "뚜레쥬르": "Tous Les Jours",
    "파리바게뜨": "Paris Baguette",
    "블루보틀": "Blue Bottle Coffee",
    "폴바셋": "Paul Bassett",
    "테라로사": "Terarosa Coffee",
    "성심당": "Sungsimdang",
    "이성당": "Isungdang",
    "삼송빵집": "Samsong Bakery",
    "태극당": "Taegukdang",
    "노티드": "Knotted (bakery)",
    "맘모스베이커리": "Mammoth Bakery",
    "디저트39": "Dessert 39",
    # Restaurant chains
    "맘스터치": "Mom's Touch",
    "버거킹": "Burger King",
    "맥도날드": "McDonald's",
    "파파존스": "Papa John's",
    "도미노피자": "Domino's Pizza",
    "교촌치킨": "Kyochon",
    "교촌": "Kyochon",
    "bbq": "BBQ Chicken (restaurant)",
    "bhc": "BHC Chicken",
    "굽네치킨": "Goobne Chicken",
    "신전떡볶이": "Sinjeon Tteokbokki",
    "동대문 엽기떡볶이": "Yupdduk",
    "라화쿵푸": "Lahuagongfu",
    "탕화쿵푸마라탕": "Tanghuo Kungfu",
    "마왕족발": "Mawang Jokbal",
    "가장맛있는족발": "Gajang Matinnneun Jokbal",
    "처갓집양념치킨": "Cheogajip",
    "피자스쿨": "Pizza School",
    "청년다방": "Chungnyun Dabang",
    "샐러디": "Salady",
    # Secondhand marketplaces
    "번개장터": "Bungaejangter",
    "당근": "Karrot (company)",
    "당근마켓": "Karrot (company)",
    "중고나라": "Junggonara",
    "kream": "Kream",
    "솔드아웃": "Soldout",
    "구구스": "Gugus",
}

# English category context words — always appended to Tier-2/3 searches so a
# bare name like "말티푸" is searched as "Maltipoo dog" and never pulls a
# same-named café, ship or song photo.
_CATEGORY_CONTEXT = {
    "animals-dogs": "dog",
    "animals-cats": "cat",
    "animals-pets": "pet",
    "places-cafes": "cafe",
    "products-food-coffee": "coffee",
    "services-restaurant-brands": "restaurant",
    "content-music": "singer",
    "content-film": "film",
    "content-gaming": "video game",
    "places-travel": "country",
    "places-travel-countries": "country",
    "content-tv-kdramas": "drama",
    "content-tv": "television series",
    "products-fashion-shoes": "shoe",
    "products-health-sleep": "sleep",
    "software-ecommerce-secondhand": "marketplace",
    "software-ai-assistants": "AI assistant",
    "products-electronics-phones": "smartphone",
    "services-financial-banks": "bank",
    "products-vehicles-cars": "car",
}
# Korean words whose native Wikipedia article is about a different (generic)
# thing than the entity in our court: "당근" (carrot vs. the Karrot marketplace),
# "테라로사" (red soil vs. Terarosa Coffee), "모래시계" (hourglass vs. the drama),
# KREAM (a DJ vs. the resale app). Skip the Korean article for these and go
# straight to the English title table / Commons — a poster beats a wrong photo.
_SKIP_NATIVE_KO = {"당근", "당근마켓", "테라로사", "kream", "모래시계"}

# Some categories try a second context word when Commons has no hits for the
# first one (e.g. "new zealand landscape" is empty → "new zealand city").
_CONTEXT_CHAIN = {
    "places-travel": ("landscape", "city", "landmark"),
    "places-travel-countries": ("landscape", "city", "landmark"),
}


import threading

_PACE_LOCK = threading.Lock()
_PACE_LAST = [0.0]


def _pace():
    """Keep a global minimum interval between Wikipedia requests (shared by all threads)."""
    with _PACE_LOCK:
        wait = _PACE_LAST[0] + WIKI_MIN_INTERVAL - time.time()
        if wait > 0:
            time.sleep(wait)
        _PACE_LAST[0] = time.time()


def _now() -> float:
    return time.time()


class _TransportError(Exception):
    pass


def _urllib_fetch(url: str, headers: dict, timeout: float = WIKI_TIMEOUT):
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except Exception:  # pragma: no cover
            body = b""
        return exc.code, body
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise _TransportError(str(exc)) from exc


# --------------------------------------------------------------------------- #
# name normalisation / relevance
# --------------------------------------------------------------------------- #
def _norm(text: str) -> str:
    s = unicodedata.normalize("NFC", str(text or ""))
    # strip Latin diacritics on NFD, then recompose so Hangul syllables stay syllables
    s = "".join(ch for ch in unicodedata.normalize("NFD", s) if not unicodedata.combining(ch))
    s = unicodedata.normalize("NFC", s).lower()
    s = re.sub(r"[^0-9a-z\uac00-\ud7a3]+", " ", s)
    return " ".join(s.split())


def _tokens(text: str):
    return [t for t in _norm(text).split() if t and t not in _STOP]


def _relevant(name: str, title: str) -> bool:
    """Could the Wikipedia article *title* be about *name*?

    Deliberately strict (a wrong photo is worse than our poster card):
    the normalised title (minus a parenthetical disambiguator) must equal the
    name, or every title token must appear in the name tokens — e.g.
    "Lavazza" ⊂ "Lavazza Super Crema" or "Adidas Samba" ⊂ "Adidas Samba OG".
    A title that merely starts with the name ("Minecraft modding" for
    "Minecraft") is rejected.
    """
    n = _norm(name)
    t = _norm(title)
    if not n or not t:
        return False
    t_main = re.sub(r"\s*\([^)]*\)\s*", " ", t).strip()
    if n == t_main or n == t:
        return True
    nt, tt = _tokens(name), _tokens(t_main)
    if tt and all(tok in nt for tok in tt):
        return True
    return False


def _valid_thumb(url) -> bool:
    if not url or not isinstance(url, str):
        return False
    if not url.startswith("https://"):
        return False
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return False
    return any(host == h or host.endswith("." + h) for h in _ALLOWED_HOSTS)


def _has_hangul(text) -> bool:
    return any("\uac00" <= ch <= "\ud7a3" for ch in str(text or ""))


def _context_words(category_key, hint: str = ""):
    """English context words appended to Tier-2/3 queries ("dog", "coffee" …).

    Always returns at least [""] when nothing is known, and never a Korean hint
    (so a bare KO name is never searched without category context).
    """
    k = str(category_key or "").strip().lower()
    if k:
        if k in _CONTEXT_CHAIN:
            return list(_CONTEXT_CHAIN[k])
        if k in _CATEGORY_CONTEXT:
            return [_CATEGORY_CONTEXT[k]]
        for base in sorted(set(_CONTEXT_CHAIN) | set(_CATEGORY_CONTEXT), key=len, reverse=True):
            if k.startswith(base + "-"):
                return list(_CONTEXT_CHAIN.get(base) or [_CATEGORY_CONTEXT.get(base, "")])
    h = " ".join(str(hint or "").split())[:40]
    if h and re.search(r"[a-zA-Z]", h):
        return [h]
    return [""]


def _context_word(category_key, hint: str = "") -> str:
    """Primary English context word (first of ``_context_words``)."""
    words = _context_words(category_key, hint)
    return words[0] if words else ""


def _looks_like_non_photo(url, title: str = "") -> bool:
    """True for a flag, logo, coat of arms, map, SVG/PDF render … — not a real photo."""
    u = str(url or "").lower()
    t = str(title or "").lower()
    if ".svg" in u or ".pdf" in u:
        return True
    if _NON_PHOTO_RE.search(u) or _NON_PHOTO_RE.search(t):
        return True
    if any(word in u for word in _LOGO_WORDS):
        return True
    return False


def _commons_photo_ok(title: str, info: dict) -> bool:
    """Strict Tier-3 filter: real photograph only (no SVG/PDF/logo/flag/map/tiny)."""
    if not isinstance(info, dict):
        return False
    mime = str(info.get("mime") or "").strip().lower()
    if mime not in COMMONS_OK_MIME:
        return False
    url = str(info.get("thumburl") or info.get("url") or "").lower()
    if not url:
        return False
    if any(ext in url for ext in (".svg", ".pdf", ".tif", ".tiff", ".gif", ".webm", ".ogv", ".xcf")):
        return False
    try:
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
    except (TypeError, ValueError):
        return False
    if w < COMMONS_MIN_WIDTH or h < COMMONS_MIN_HEIGHT:
        return False
    ratio = w / h if h else 0
    if ratio < COMMONS_MIN_RATIO or ratio > COMMONS_MAX_RATIO:
        return False
    low = str(title or "").lower() + " " + url
    if _NON_PHOTO_RE.search(low) or _COMMONS_REJECT_RE.search(low):
        return False
    return True


# Categories where the thumbnail is usually a person, group, band or animal portrait:
# cropping a head here is unacceptable, so landscape photos get the mat treatment too.
PORTRAIT_CATEGORY_HINTS = (
    "people",
    "content-music",
    "content-film",
    "content-tv",
    "animals-dogs",
    "animals-pets",
    "celebrit",
)
_LOGO_WORDS = ("logo", "wordmark", "emblem", "seal_", "coat_of_arms")
# Framing thresholds on the *width / height* ratio (v2.1, zero-crop rule):
#   w/h <= 1.25  -> portrait or near-square (h/w >= 0.80) : contain
#   w/h >= 1.65  -> wide / panoramic / group shot          : contain
#   1.25 < w/h < 1.65 -> landscape photo: contain in portrait-prone categories,
#                        cover (top-biased, CSS object-position center 15%) otherwise
NEAR_SQUARE_W_OVER_H = 1.25
WIDE_W_OVER_H = 1.65


def is_portrait_category(category_key) -> bool:
    """True for categories whose images are usually faces, people, bands or pets."""
    k = str(category_key or "").strip().lower()
    if not k:
        return False
    return any(k == hint or k.startswith(hint + "-") or k.startswith(hint) for hint in PORTRAIT_CATEGORY_HINTS)


def _fit_for(width, height, url: str = "", category_key: str = "") -> str:
    """Framing rule (v2.1): contain = mat frame (100% visible), cover = top-biased crop.

    * wordmark / logo / emblem URLs -> ``contain``
    * unknown or invalid dimensions -> ``contain`` (never gamble on a crop)
    * portrait or near-square (h/w >= 0.80, i.e. w/h <= 1.25) -> ``contain``
    * wide / panoramic / group shots (w/h >= 1.65) -> ``contain``
    * landscape photos (1.25 < w/h < 1.65): ``contain`` when the category is
      portrait-prone (people, content-music, content-film, animals-dogs ...),
      otherwise ``cover`` (CSS top-biased ``object-position: center 15%`` via
      the ``is-portrait-safe`` class).
    """
    u = str(url or "").lower()
    if any(word in u for word in _LOGO_WORDS):
        return "contain"
    try:
        w, h = float(width), float(height)
    except (TypeError, ValueError):
        return "contain"
    if w <= 0 or h <= 0:
        return "contain"
    ratio = w / h
    if ratio <= NEAR_SQUARE_W_OVER_H or ratio >= WIDE_W_OVER_H:
        return "contain"
    if is_portrait_category(category_key):
        return "contain"
    return "cover"


# --------------------------------------------------------------------------- #
# resolver
# --------------------------------------------------------------------------- #
class MediaResolver:
    """Wikipedia thumbnail lookup with disk cache; never raises to callers."""

    def __init__(self, cache_dir=None, *, allow_network: bool = False, fetcher=None, timeout: float = WIKI_TIMEOUT, memory_only: bool = False):
        self.memory_only = bool(memory_only)
        root = Path(cache_dir) if cache_dir else Path(__file__).resolve().parent / "data" / "media_cache"
        self.cache_dir = root
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self.allow_network = bool(allow_network)
        self._fetch = fetcher or _urllib_fetch
        self.timeout = timeout
        self._mem: dict = {}
        self._ll_mem: dict = {}

    # -- cache ------------------------------------------------------------ #
    def _key(self, name: str, lang: str) -> str:
        return hashlib.sha1(f"{lang}|{_norm(name)}".encode("utf-8")).hexdigest()[:20]

    def _path(self, name: str, lang: str) -> Path:
        return self.cache_dir / f"{self._key(name, lang)}.json"

    @staticmethod
    def _stale_entry(entry: dict) -> bool:
        """v1 miss (poster-only) or a v1 non-photo (flag/logo) → re-resolve via Tier 2/3."""
        try:
            version = int(entry.get("v") or 1)
        except (TypeError, ValueError):
            version = 1
        if version >= CACHE_VERSION:
            return False
        if entry.get("status") != "ok":
            return True
        res = entry.get("result") if isinstance(entry.get("result"), dict) else {}
        return _looks_like_non_photo(res.get("url"), res.get("title") or "")

    def _load(self, name: str, lang: str):
        key = self._key(name, lang)
        if key in self._mem:
            return self._mem[key]
        if self.memory_only:
            return None
        p = self._path(name, lang)
        if not p.exists():
            return None
        try:
            with p.open("r", encoding="utf-8") as fh:
                entry = json.load(fh)
        except (OSError, ValueError):
            return None
        if not isinstance(entry, dict):
            return None
        if self._stale_entry(entry):
            return None
        self._mem[key] = entry
        return entry

    def _save(self, name: str, lang: str, entry: dict):
        key = self._key(name, lang)
        entry = dict(entry)
        entry["v"] = CACHE_VERSION
        entry["checked_at"] = _now()
        self._mem[key] = entry
        if self.memory_only:
            return
        p = self._path(name, lang)
        tmp = p.with_suffix(".tmp")
        try:
            with tmp.open("w", encoding="utf-8") as fh:
                json.dump(entry, fh, ensure_ascii=False)
            os.replace(tmp, p)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass

    def _ttl(self, status: str) -> float:
        return OK_TTL if status == "ok" else (ERR_TTL if status == "error" else NONE_TTL)

    @staticmethod
    def _decorate(result: dict, category_key: str = "") -> dict:
        """Recompute ``fit`` from stored dimensions so v2.1 framing rules apply to old cache entries."""
        out = dict(result)
        out["fit"] = _fit_for(out.get("width"), out.get("height"), out.get("url"), category_key)
        return out

    # -- network ---------------------------------------------------------- #
    def _get_json(self, url: str):
        status, raw = 0, b""
        for attempt in range(2):
            _pace()
            status, raw = self._fetch(url, {"User-Agent": WIKI_USER_AGENT, "Accept": "application/json"}, self.timeout)
            if status == 429:
                time.sleep(1.2 * (attempt + 1))
                continue
            break
        if status != 200:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None

    def _api(self, wiki_lang: str, params: dict):
        qs = urllib.parse.urlencode(params)
        return self._get_json(f"https://{wiki_lang}.wikipedia.org/w/api.php?{qs}")

    def _commons_api(self, params: dict):
        qs = urllib.parse.urlencode(params)
        return self._get_json(f"{COMMONS_API}?{qs}")

    def _search_wiki(self, name: str, wiki_lang: str, hint: str = "", strict: bool = False):
        """Return {url,width,height,title,page} or None.

        ``strict``: the direct title hit must be about *name* — used on Tier 2
        where an English title can redirect to a different article (e.g.
        "Maltipoo" → "List of dog crossbreeds", a Labradoodle photo).
        """
        # 1) direct title lookup (with redirects)
        data = self._api(
            wiki_lang,
            {
                "action": "query",
                "format": "json",
                "formatversion": "2",
                "redirects": "1",
                "prop": "pageimages",
                "piprop": "thumbnail",
                "pithumbsize": "800",
                "titles": name,
            },
        )
        page = None
        if isinstance(data, dict):
            pages = ((data.get("query") or {}).get("pages")) or []
            if pages and isinstance(pages[0], dict) and not pages[0].get("missing"):
                page = pages[0]
        if page is not None:
            page_title = str(page.get("title") or name)
            # a "List of …" round-up page is never about one specific entity
            if page_title.lower().startswith("list of") and not str(name).lower().startswith("list of"):
                page = None
            elif strict and not _relevant(name, page_title):
                page = None
        if page and page.get("thumbnail") and _valid_thumb((page.get("thumbnail") or {}).get("source")):
            th = page["thumbnail"]
            return {
                "url": th.get("source"),
                "width": th.get("width") or 800,
                "height": th.get("height") or 600,
                "title": page.get("title") or name,
                "page": "https://" + wiki_lang + ".wikipedia.org/wiki/" + urllib.parse.quote(str(page.get("title") or name).replace(" ", "_")),
            }

        # 2) search, then take the first relevant hit that has a thumbnail
        query = f"{name} {hint}".strip() if hint else name
        data = self._api(
            wiki_lang,
            {
                "action": "query",
                "format": "json",
                "formatversion": "2",
                "generator": "search",
                "gsrsearch": query,
                "gsrnamespace": "0",
                "gsrlimit": "4",
                "prop": "pageimages",
                "piprop": "thumbnail",
                "pithumbsize": "800",
            },
        )
        if not isinstance(data, dict):
            return None
        pages = ((data.get("query") or {}).get("pages")) or []
        pages = sorted([p for p in pages if isinstance(p, dict)], key=lambda p: p.get("index") or 99)
        for p in pages:
            title = p.get("title") or ""
            if not _relevant(name, title):
                continue
            th = p.get("thumbnail") or {}
            if not _valid_thumb(th.get("source")):
                continue
            return {
                "url": th.get("source"),
                "width": th.get("width") or 800,
                "height": th.get("height") or 600,
                "title": title,
                "page": "https://" + wiki_lang + ".wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
            }
        return None

    # -- Tier 2: cross-language Wikipedia --------------------------------- #
    def _langlinks_en(self, name: str):
        """English article titles linked from the Korean Wikipedia page for *name*."""
        key = _norm(name)
        if key in self._ll_mem:
            return self._ll_mem[key]
        data = self._api(
            "ko",
            {
                "action": "query",
                "format": "json",
                "formatversion": "2",
                "redirects": "1",
                "titles": name,
                "prop": "langlinks",
                "lllang": "en",
            },
        )
        out = []
        if isinstance(data, dict):
            pages = ((data.get("query") or {}).get("pages")) or []
            if pages and isinstance(pages[0], dict) and not pages[0].get("missing"):
                for ll in pages[0].get("langlinks") or []:
                    if isinstance(ll, dict) and ll.get("lang") == "en" and ll.get("title"):
                        out.append(str(ll["title"]))
        self._ll_mem[key] = out
        return out

    def _en_candidates(self, name: str, en_name=None, with_langlinks: bool = True):
        """English title candidates for a (usually Korean) entity name, best first."""
        out, seen = [], set()

        def add(title):
            t = " ".join(str(title or "").split())[:100]
            k = _norm(t)
            if t and k and k not in seen:
                seen.add(k)
                out.append(t)

        if en_name:
            add(en_name)
        override = _KO_EN_OVERRIDES.get(_norm(name))
        if override:
            add(override)
        if _has_hangul(name):
            if with_langlinks:
                for title in self._langlinks_en(name):
                    add(title)
        else:
            add(name)
        return out

    # -- Tier 3: Wikimedia Commons photo search --------------------------- #
    def _search_commons(self, subject: str, context: str = "", match_name: str = ""):
        """Search Commons File namespace for a real photograph. Returns dict or None."""
        subj = " ".join(str(subject or "").split())[:90]
        if not subj:
            return None
        # Commons CirrusSearch is case-sensitive on the first letter: "Maltipoo" → 0 hits, "maltipoo" → 55
        query = f"{subj} {context}".strip().lower()
        pages = []
        for attempt in range(2):
            data = self._commons_api(
                {
                    "action": "query",
                    "format": "json",
                    "formatversion": "2",
                    "generator": "search",
                    "gsrnamespace": "6",
                    "gsrsearch": query,
                    "gsrlimit": str(_COMMONS_RESULTS),
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                    "iiurlwidth": "640",
                }
            )
            if not isinstance(data, dict):
                pages = []
            else:
                pages = ((data.get("query") or {}).get("pages")) or []
                if isinstance(pages, dict):
                    pages = list(pages.values())
                pages = [p for p in pages if isinstance(p, dict)]
            if pages:
                break
            if attempt == 0:
                time.sleep(0.7)  # CirrusSearch occasionally answers an empty set under burst load
        if not pages:
            return None
        pages.sort(key=lambda p: p.get("index") or 99)
        subject_tokens = _tokens(match_name or subj)
        best = None
        for p in pages:
            info = (p.get("imageinfo") or [{}])[0]
            title = p.get("title") or ""
            if not _commons_photo_ok(title, info):
                continue
            file_title = re.sub(r"^file:", "", title.strip(), flags=re.IGNORECASE)
            file_title = re.sub(r"\.[a-z0-9]{2,5}$", "", file_title, flags=re.IGNORECASE)
            title_tokens = _tokens(file_title)
            if subject_tokens and not any(tok in title_tokens for tok in subject_tokens):
                continue  # file name never mentions the subject → wrong photo
            starts = 1 if title_tokens[: len(subject_tokens)] == subject_tokens else 0
            score = (starts, -int(p.get("index") or 99))
            if best is None or score > best[0]:
                best = (score, title, info)
        if best is None:
            return None
        _, title, info = best
        url = info.get("thumburl") or info.get("url") or ""
        if not _valid_thumb(url):
            url = info.get("url") or ""
        if not _valid_thumb(url):
            return None
        try:
            w = int(info.get("thumbwidth") or info.get("width") or 640)
            h = int(info.get("thumbheight") or info.get("height") or 480)
        except (TypeError, ValueError):
            w, h = 640, 480
        return {
            "url": url,
            "width": w,
            "height": h,
            "title": title,
            "page": info.get("descriptionurl") or "",
            "credit": "Wikimedia Commons",
            "source": "commons",
        }

    # -- 3-tier resolve --------------------------------------------------- #
    def _resolve(self, name: str, lang: str, hint: str, category_key: str, en_name=None):
        """Return (found, tier) where found is a raw dict or None. Raises _TransportError."""
        contexts = _context_words(category_key, hint)
        context = contexts[0] if contexts else ""
        native_hint = hint if lang == "en" else ""
        skip_native = lang == "ko" and _norm(name) in _SKIP_NATIVE_KO
        fallback = None

        # Tier 1 — native Wikipedia
        found = None
        if not skip_native:
            found = self._search_wiki(name, lang, native_hint)
            if found is not None:
                if not _looks_like_non_photo(found.get("url"), found.get("title")):
                    return found, "wikipedia"
                fallback = found  # a flag/logo: keep only if nothing better turns up

        # Tier 2 — cross-language Wikipedia
        if _has_hangul(name):
            en_titles = self._en_candidates(name, en_name, with_langlinks=not skip_native)
        else:
            en_titles = self._en_candidates(name, en_name)
        cross = []
        if _has_hangul(name):
            cross += [("en", t) for t in en_titles]
            if lang == "en":
                cross.append(("ko", name))
        else:
            if lang == "ko":
                cross.append(("en", name))  # Korean index entries are often Latin-script
            if en_name and _norm(en_name) != _norm(name):
                cross.append(("en", en_name))
        seen = set()
        for wiki_lang, title in cross:
            k = (wiki_lang, _norm(title))
            if not k[1] or k in seen:
                continue
            seen.add(k)
            got = self._search_wiki(title, wiki_lang, context if wiki_lang == "en" else "", strict=True)
            if got is None:
                continue
            if not _looks_like_non_photo(got.get("url"), got.get("title")):
                return got, "wikipedia"
            if fallback is None:
                fallback = got

        # Tier 3 — Wikimedia Commons photo search (category context always attached)
        if _has_hangul(name):
            subjects = en_titles
        else:
            subjects = [name] + ([en_name] if en_name and _norm(en_name) != _norm(name) else [])
        for subj in subjects:
            for ctx in contexts:
                got = self._search_commons(subj, ctx, subj)
                if got is not None:
                    return got, "commons"

        if fallback is not None:
            return fallback, "wikipedia"
        return None, None

    def lookup(self, name: str, lang: str = "en", hint: str = "", category_key: str = "", en_name=None):
        """Resolve a real photo for *name* (3 tiers). Returns dict or None. Never raises."""
        name = " ".join(str(name or "").split())[:120]
        lang = "ko" if lang == "ko" else "en"
        if not name:
            return None
        cached = self._load(name, lang)
        if cached is not None and (_now() - float(cached.get("checked_at") or 0)) < self._ttl(cached.get("status", "none")):
            return self._decorate(cached["result"]) if cached.get("status") == "ok" and isinstance(cached.get("result"), dict) else None
        if not self.allow_network:
            return self._decorate(cached["result"]) if (cached or {}).get("status") == "ok" and isinstance(cached.get("result"), dict) else None

        try:
            found, tier = self._resolve(name, lang, hint, category_key, en_name)
        except _TransportError:
            self._save(name, lang, {"name": name, "lang": lang, "status": "error", "result": None})
            return None
        except Exception:  # pragma: no cover - defensive
            self._save(name, lang, {"name": name, "lang": lang, "status": "error", "result": None})
            return None

        if not found:
            self._save(name, lang, {"name": name, "lang": lang, "status": "none", "result": None})
            return None
        result = {
            "url": found["url"],
            "width": int(found.get("width") or 800),
            "height": int(found.get("height") or 600),
            "fit": _fit_for(found.get("width"), found.get("height"), found.get("url")),
            "title": found.get("title") or name,
            "page": found.get("page") or "",
            "credit": found.get("credit") or "Wikipedia",
            "source": found.get("source") or (tier or "wikipedia"),
        }
        self._save(name, lang, {"name": name, "lang": lang, "status": "ok", "result": result})
        return result

    def resolve_many(self, names, lang: str = "en", hint: str = "", category_key: str = "") -> dict:
        """Resolve several names, hitting Wikipedia/Commons in parallel (bounded to 2 workers)."""
        uniq = []
        seen = set()
        for n in names:
            k = _norm(n)
            if k and k not in seen:
                seen.add(k)
                uniq.append(n)
        out = {n: self.lookup(n, lang, hint, category_key) for n in uniq if self._load(n, lang) is not None}
        todo = [n for n in uniq if n not in out]
        if todo and self.allow_network:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futs = {pool.submit(self.lookup, n, lang, hint, category_key): n for n in todo}
                for fut, n in futs.items():
                    try:
                        out[n] = fut.result()
                    except Exception:  # pragma: no cover
                        out[n] = None
        else:
            for n in todo:
                out[n] = None
        return out

    def image_for(self, entity: dict, lang: str = "en", hint: str = "", category_key: str = "") -> dict | None:
        """Adapter used by ``court.public_bracket(img_for=...)``.

        ``fit`` is decided here, with both the real thumbnail dimensions and the
        category, so a portrait in a music/people court is never sliced.
        """
        if not isinstance(entity, dict):
            return None
        en_name = entity.get("name_en") or entity.get("en_name") or entity.get("english_name")
        res = self.lookup(entity.get("name") or "", lang, hint=hint, category_key=category_key, en_name=en_name)
        if not res:
            return None
        fit = _fit_for(res.get("width"), res.get("height"), res.get("url"), category_key)
        return {
            "url": res["url"],
            "width": res.get("width") or 800,
            "height": res.get("height") or 600,
            "fit": fit,
            "credit": res.get("credit") or "Wikipedia",
        }


# --------------------------------------------------------------------------- #
# editorial SVG poster card (fallback, never broken)
# --------------------------------------------------------------------------- #
_MOTIFS = {
    "coffee": '<path d="M-30-18h48v34a14 14 0 0 1-14 14h-20a14 14 0 0 1-14-14z"/><path d="M18-8h10a10 10 0 0 1 0 20h-10"/><path d="M-22 42h48"/><path d="M-10-30c0-6 6-6 6-12M6-30c0-6 6-6 6-12"/>',
    "music": '<rect x="-11" y="-34" width="22" height="40" rx="11"/><path d="M-11-8h22M-6 6v18M6 6v18M-20 24h40M0 24v16"/><path d="M-26-20a26 20 0 0 0 52 0"/>',
    "film": '<path d="M-38-26h76v26H-38z"/><path d="M-38 0l76-14"/><path d="M-38 0h76v30h-76z"/><path d="M-24-26l10 12M-4-26l10 12M16-26l10 12M-14 2v26M6 2v26M26 2v26"/>',
    "game": '<path d="M-36-8a14 14 0 0 1 12-20h48a14 14 0 0 1 12 20l6 22a10 10 0 0 1-17 7l-9-11h-32l-9 11a10 10 0 0 1-17-7z"/><path d="M-22-14v12M-28-8h12"/><circle cx="20" cy="-10" r="3.5" fill="currentColor"/><circle cx="30" cy="-2" r="3.5" fill="currentColor"/>',
    "travel": '<path d="M-42 4l84-26-12 32 10 12-22-2-10 22-8-24-30 6z"/><path d="M-10-12l22 10"/>',
    "shoes": '<path d="M-38 12v-8c10 0 18-4 24-14l10-8 8 10c8 14 22 20 34 22v10h-76z"/><path d="M-10-2l8 6M0 4l8 6M10 10l8 5"/><path d="M-38 20h76"/>',
    "tech": '<rect x="-24" y="-40" width="48" height="80" rx="8"/><path d="M-6-30h12M-8 30h16"/>',
    "chip": '<rect x="-26" y="-26" width="52" height="52" rx="4"/><rect x="-10" y="-10" width="20" height="20"/><path d="M-18-38v12M0-38v12M18-38v12M-18 26v12M0 26v12M18 26v12M-38-18h12M-38 0h12M-38 18h12M26-18h12M26 0h12M26 18h12"/>',
    "pet": '<circle cx="-22" cy="-16" r="9"/><circle cx="-6" cy="-28" r="9"/><circle cx="12" cy="-28" r="9"/><circle cx="28" cy="-14" r="9"/><path d="M-26 8c0-12 12-18 24-18s24 6 24 18c0 14-12 24-24 24S-26 22-26 8z"/>',
    "food": '<path d="M-34-20a34 18 0 0 1 68 0z"/><path d="M-34-8h68"/><path d="M-32 8h64a32 14 0 0 1-64 0z"/><path d="M-30 26h60"/>',
    "car": '<path d="M-40 10l8-20 14-12h36l14 12 8 20v14h-80z"/><path d="M-22-8h44"/><circle cx="-24" cy="26" r="9"/><circle cx="24" cy="26" r="9"/>',
    "book": '<path d="M-40-24c14-6 26-6 40 2 14-8 26-8 40-2v48c-14-6-26-6-40 2-14-8-26-8-40-2z"/><path d="M0-22v48"/>',
    "beauty": '<rect x="-16" y="4" width="32" height="38" rx="6"/><path d="M-8 4v-18h16V4"/><path d="M-8-22h16v-12h-16z"/><path d="M-4 20h8"/>',
    "sport": '<path d="M-16-16h32v32h-32z"/><path d="M-16-8h-22v16h22M16-8h22v16H16"/><path d="M-38-24v48M38-24v48"/>',
    "health": '<path d="M18-34A36 36 0 1 0 34 20a28 28 0 0 1-16-54z"/><path d="M18-18l4 8 8 1-6 6 2 8-8-4-8 4 2-8-6-6 8-1z"/>',
    "finance": '<circle cx="0" cy="0" r="36"/><path d="M0-26v52M-10-14h14a8 8 0 0 1 0 16h-8a8 8 0 0 0 0 16h14"/>',
    "education": '<path d="M-42-10L0-30l42 20-42 20z"/><path d="M-24 2v18c10 8 38 8 48 0V2"/>',
    "home": '<path d="M-40 0L0-34 40 0"/><path d="M-28-8v34h56V-8"/><path d="M-8 26V6h16v20"/>',
    "baby": '<path d="M0-36l10 22 24 2-18 16 5 24L0 16l-21 12 5-24-18-16 24-2z"/>',
}
_MOTIF_RULES = [
    ("coffee", ("coffee", "cafe", "espresso")),
    ("music", ("music", "pop", "rock", "kpop", "jazz", "country", "ballad", "band")),
    ("film", ("film", "cinema", "movie", "tv", "drama", "anime", "podcast", "stream")),
    ("game", ("gaming", "esport", "game")),
    ("travel", ("travel", "place", "beach", "island", "country", "park", "mountain", "unesco", "destination")),
    ("shoes", ("shoe", "sneaker", "fashion", "denim", "bag", "cloth", "apparel")),
    ("tech", ("phone", "tablet", "electronics", "gadget", "television", "tv")),
    ("chip", ("ai", "software", "assistant", "chatbot", "coding", "app", "tech", "computer", "development")),
    ("pet", ("dog", "cat", "pet", "animal")),
    ("food", ("food", "restaurant", "burger", "pizza", "beverage", "wine", "beer", "snack", "noodle")),
    ("car", ("car", "vehicle", "truck", "ev", "motorcycle", "tire", "transport")),
    ("book", ("book", "literature", "fiction", "scifi", "comic", "romance", "thriller", "biography")),
    ("beauty", ("beauty", "skin", "hair", "suncare")),
    ("sport", ("sport", "gym", "fitness", "running", "cycling", "fishing", "golf", "camping", "racquet")),
    ("health", ("health", "sleep", "wellness", "medical")),
    ("finance", ("bank", "financial", "credit", "insurance", "invest")),
    ("education", ("education", "school", "learning", "course", "tutor")),
    ("home", ("home", "living", "garden", "furniture", "kitchen")),
    ("baby", ("baby", "toy", "kid", "game-board")),
]


def motif_for(category_key: str) -> str:
    k = str(category_key or "").lower()
    for name, needles in _MOTIF_RULES:
        if any(n in k for n in needles):
            return name
    return "scales"


_SCALES = '<path d="M0-36v68M-28-26h56"/><path d="M-28-26l-16 28h32z"/><path d="M28-26l-16 28h32z"/><path d="M-18 36h36"/>'


def monogram_for(name: str) -> str:
    raw = str(name or "").strip()
    if not raw:
        return "?"
    if any("\uac00" <= ch <= "\ud7a3" for ch in raw):
        chars = [ch for ch in raw if "\uac00" <= ch <= "\ud7a3"]
        return chars[0] if chars else "?"
    words = [w for w in re.split(r"[^0-9A-Za-z\u00c0-\u024f]+", raw) if w]
    words = [w for w in words if w.lower() not in _STOP] or words
    if len(words) >= 2:
        return (words[0][:1] + words[1][:1]).upper()
    w = words[0] if words else raw
    return w[:2].upper()


def _seed_int(*parts) -> int:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()
    return int(h[:8], 16)


def poster_svg(name: str, category_key: str = "", variant: str = "", lang: str = "en", category_name: str = "") -> str:
    """Bespoke editorial poster card (800×600) — blind-safe: name, category & motif only."""
    name = " ".join(str(name or "").split())[:90] or "?"
    cat_label = " ".join(str(category_name or category_key or "").split())[:48]
    is_ko = lang == "ko"
    seed = _seed_int(name, category_key, variant, lang)
    accent = STAMP if seed % 2 == 0 else FOREST
    motif_name = motif_for(category_key)
    motif = _MOTIFS.get(motif_name) or _SCALES
    mono = monogram_for(name)
    mono_size = 272 if len(mono) == 1 else 220
    mono_top = 348 if len(mono) == 1 else 316
    rot = -4 if seed % 3 == 0 else (3 if seed % 3 == 1 else -2)
    dots_x = 400 + (seed % 90)
    dots_y = 60 + (seed % 50)
    blind_tag = "순위 비공개" if is_ko else "BLIND PICK"
    brand = "블라인드 결정장애 재판소" if is_ko else "BLIND VERDICT COURT"
    # wrap the name onto at most two lines (~ 24 hangul / 30 latin chars per line)
    limit = 24 if any("\uac00" <= ch <= "\ud7a3" for ch in name) else 30
    words = name.split(" ")
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if len(cand) <= limit or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]
    if len(lines) == 2 and len(lines[1]) > limit + 6:
        lines[1] = lines[1][: limit + 5].rstrip() + "…"
    name_font = 32 if len(lines) == 1 else 27
    name_y0 = 508 if len(lines) == 1 else 494
    name_svg = "".join(
        f'<text x="46" y="{name_y0 + i * (name_font + 7)}" font-family="\'Noto Serif CJK KR\',\'Noto Serif KR\',\'Nanum Myeongjo\',Georgia,\'Batang\',serif" '
        f'font-size="{name_font}" font-weight="900" fill="{INK}">{escape(ln)}</text>'
        for i, ln in enumerate(lines)
    )
    cat_esc = escape(cat_label.upper() if not is_ko else cat_label)
    mono_esc = escape(mono)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 600" width="800" height="600" role="img" aria-label="{escape(name)}">
<defs>
<pattern id="ht" width="14" height="14" patternUnits="userSpaceOnUse">
<circle cx="2" cy="2" r="1.6" fill="{INK}" opacity="0.16"/>
</pattern>
<pattern id="ht2" width="10" height="10" patternUnits="userSpaceOnUse">
<circle cx="1.5" cy="1.5" r="1.2" fill="{accent}" opacity="0.5"/>
</pattern>
</defs>
<rect width="800" height="600" fill="{PAPER}"/>
<rect x="0" y="0" width="800" height="600" fill="url(#ht)" opacity="0.55"/>
<rect x="14" y="14" width="772" height="572" fill="none" stroke="{INK}" stroke-width="5"/>
<rect x="26" y="26" width="748" height="548" fill="none" stroke="{RULE}" stroke-width="1.6"/>
<rect x="{dots_x - 160}" y="{dots_y - 30}" width="330" height="230" fill="url(#ht2)" opacity="0.45" transform="rotate({rot} 420 120)"/>
<text x="46" y="66" font-family="'Noto Sans Mono CJK KR','JetBrains Mono',Menlo,Consolas,monospace" font-size="13" font-weight="600" letter-spacing="2.4" fill="{INK}">{escape(brand)}</text>
<g transform="translate(566 196) rotate({rot})">
<circle r="122" fill="{accent}"/>
<circle r="106" fill="none" stroke="{RECEIPT}" stroke-width="2" stroke-dasharray="3 7" opacity="0.75"/>
<g fill="none" stroke="{RECEIPT}" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round" color="{RECEIPT}" transform="scale(1.55)">{motif}</g></g>
<text x="42" y="{mono_top}" font-family="'Noto Serif CJK KR','Noto Serif KR','Nanum Myeongjo',Georgia,'Batang',serif" font-size="{mono_size}" font-weight="900" letter-spacing="-8" fill="{INK}">{mono_esc}</text>
<g transform="translate(62 428) rotate(-3)">
<rect x="-4" y="-26" width="176" height="38" fill="{RECEIPT}" stroke="{STAMP}" stroke-width="3"/>
<text x="84" y="0" text-anchor="middle" font-family="'Noto Sans Mono CJK KR','JetBrains Mono',Menlo,Consolas,monospace" font-size="18" font-weight="700" letter-spacing="3" fill="{STAMP}">{escape(blind_tag)}</text>
</g>
{name_svg}
<rect x="0" y="548" width="800" height="52" fill="{RECEIPT}"/>
<line x1="26" y1="548" x2="774" y2="548" stroke="{INK}" stroke-width="2.5"/>
<text x="46" y="582" font-family="'Noto Sans Mono CJK KR','JetBrains Mono',Menlo,Consolas,monospace" font-size="15" font-weight="600" letter-spacing="2.5" fill="{accent}">{cat_esc}</text>
<text x="754" y="582" text-anchor="end" font-family="'Noto Sans Mono CJK KR','JetBrains Mono',Menlo,Consolas,monospace" font-size="12.5" font-weight="600" letter-spacing="1.6" fill="{INK}">{escape(brand)}</text>
</svg>"""
