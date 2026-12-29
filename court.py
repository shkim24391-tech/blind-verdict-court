"""Deterministic blind bracket + verdict grading for 블라인드 결정장애 재판소.

All numbers in a verdict come from the real GenRank.com API v2 ranking rows:
``rank``, ``score`` and ``previous_rank`` of the brands that took part.

Bracket shape ("king of the hill" gauntlet)
-------------------------------------------
* ``rounds`` (4-6, default 5) head-to-head duels. Total players = rounds + 1.
* Round 1: two blind players (가 / 나). Every later round: the brand the user
  kept so far ("챔피언") vs one brand they have never seen yet.
* The last surviving brand is the user's **blind #1 pick**.
* The player pool is mixed on purpose: 2 from the top tier (rank 1–3), 2 from
  the mid tier (rank 4–10) and the rest from the dark-horse tier (rank 11–20),
  picked and ordered by a seeded PRNG -> same (category, seed, rounds) always
  produces the exact same matchups, so a friend can replay the same bracket.
* The public bracket payload never contains ranks or scores; they are only
  revealed by POST /api/verdict after all picks are made.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import random
import re
import secrets
from urllib.parse import quote

import i18n

KST = _dt.timezone(_dt.timedelta(hours=9), "KST")

ROUNDS_DEFAULT = 5
ROUNDS_MIN = 4
ROUNDS_MAX = 6
MAX_POOL = 20

GENRANK_BASE = "https://www.genrank.com/ko-kr"
ATTR = "출처: GenRank.com"
# Aliases kept for backwards compatibility (Korean is the original language).
FEATURED_KO = [
    {"key": "places-cafes", "name_ko": "카페 및 베이커리", "line": "오늘 아침, 어느 카페를 갈지"},
    {"key": "content-tv-kdramas", "name_ko": "K-드라마", "line": "주말 밤, 정주행할 한 편"},
    {"key": "services-restaurant-brands", "name_ko": "외식 프랜차이즈", "line": "점심 메뉴를 30초 안에"},
    {"key": "animals-dogs", "name_ko": "강아지", "line": "평생 같이 살 한 마리"},
    {"key": "products-health-sleep", "name_ko": "수면 용품", "line": "어젯밤 뒤척인 이유"},
    {"key": "software-ecommerce-secondhand", "name_ko": "중고거래 앱", "line": "안 쓰는 물건 팔 앱 하나"},
]
# Featured courts (these six ship with local ranking samples, so they also work
# in fixture mode without an API key).
FEATURED = FEATURED_KO

EXTRA_CHIPS_KO = [
    {"key": "content-gaming-pc", "name_ko": "PC 게임"},
    {"key": "products-electronics-phones", "name_ko": "스마트폰 및 태블릿"},
    {"key": "places-travel-countries", "name_ko": "국가"},
    {"key": "services-financial-banks", "name_ko": "은행 및 뱅킹"},
    {"key": "software-ai-assistants", "name_ko": "AI 어시스턴트 및 챗봇"},
]
EXTRA_CHIPS = EXTRA_CHIPS_KO

# Global (language=en) featured courts — verified against the live GenRank.com
# English index: every key below is playable (level 2+, >= 20 ranked entities).
FEATURED_EN = [
    {"key": "content-music", "name_ko": "음악 아티스트", "name_en": "Music Artists", "line": "One artist to crown tonight"},
    {"key": "content-film", "name_ko": "영화 및 시네마", "name_en": "Film & Cinema", "line": "One movie to defend forever"},
    {"key": "content-gaming", "name_ko": "게임", "name_en": "Gaming", "line": "One game you'd replay this weekend"},
    {"key": "places-travel", "name_ko": "여행지 및 관광", "name_en": "Destinations & Tourism", "line": "One place to book next"},
    {"key": "products-fashion-shoes", "name_ko": "신발 및 스니커즈", "name_en": "Shoes & Sneakers", "line": "One pair to wear all year"},
    {"key": "products-food-coffee", "name_ko": "커피", "name_en": "Coffee", "line": "One bag to brew every morning"},
]

EXTRA_CHIPS_EN = [
    {"key": "software-ai-assistants", "name_en": "AI Assistants & Chatbots"},
    {"key": "products-electronics-phones", "name_en": "Smartphones & Tablets"},
    {"key": "content-tv", "name_en": "Television & Streaming"},
    {"key": "products-vehicles-cars", "name_en": "Cars & Sedans"},
    {"key": "animals-dogs", "name_en": "Dogs"},
    {"key": "content-tv-anime", "name_en": "Anime Series"},
]

_SLUG_RE = re.compile(r"^[^\x00-\x1f/?&#%]{1,120}$")
_SEED_RE = re.compile(r"^\d{1,9}$")


class BracketError(ValueError):
    """A bracket cannot be built from the supplied rows (message is user friendly)."""


class PickError(ValueError):
    """The picks string is malformed."""


# --------------------------------------------------------------------------- #
# URLs & small helpers
# --------------------------------------------------------------------------- #
def _lang(lang) -> str:
    return "ko" if lang == "ko" else "en"


def attribution(lang: str = "ko") -> str:
    return i18n.ATTR[_lang(lang)]


def genrank_category_url(key: str, lang: str = "ko") -> str:
    return f"{i18n.GENRANK_BASE[_lang(lang)]}/c/{quote(str(key), safe='')}"


def genrank_entity_url(slug: str, lang: str = "ko") -> str:
    return f"{i18n.GENRANK_BASE[_lang(lang)]}/e/{quote(str(slug), safe='')}"


def genrank_question_url(slug: str, lang: str = "ko") -> str:
    return f"{i18n.GENRANK_BASE[_lang(lang)]}/q/{quote(str(slug), safe='')}"


def category_name(category_info: dict, lang: str = "ko") -> str:
    """Display name of a category in the active language (falls back to the other)."""
    if _lang(lang) == "en":
        return category_info.get("name_en") or category_info.get("name_ko") or category_info.get("key") or ""
    return category_info.get("name_ko") or category_info.get("name_en") or category_info.get("key") or ""


def featured_for(lang: str, live: bool = True):
    """Featured courts for the language. Fixture mode has samples only for KO keys."""
    if _lang(lang) == "en" and live:
        return FEATURED_EN
    return FEATURED_KO


def extra_chips_for(lang: str, live: bool = True):
    if _lang(lang) == "en" and live:
        return EXTRA_CHIPS_EN
    return EXTRA_CHIPS_KO


def local_category_path(key: str) -> str:
    return f"/c/{quote(str(key), safe='')}"


def local_entity_path(slug: str) -> str:
    return f"/e/{quote(str(slug), safe='')}"


def local_question_path(slug: str) -> str:
    return f"/q/{quote(str(slug), safe='')}"


def valid_slug(slug) -> bool:
    return bool(slug) and bool(_SLUG_RE.match(str(slug)))


def kst_now() -> _dt.datetime:
    return _dt.datetime.now(KST)


def kst_date_str(now: _dt.datetime | None = None) -> str:
    return (now or kst_now()).strftime("%Y-%m-%d")


# --------------------------------------------------------------------------- #
# seeds
# --------------------------------------------------------------------------- #
def parse_seed(raw):
    """Return a positive int seed from a query string, or None."""
    if isinstance(raw, int):
        return raw if 0 < raw <= 999_999_999 else None
    if raw is None:
        return None
    s = str(raw).strip()
    if not _SEED_RE.match(s):
        return None
    val = int(s)
    return val if val > 0 else None


def daily_seed(category_key: str, date_str: str | None = None) -> int:
    """Stable 6-digit seed per category and KST date ('오늘의 대진표')."""
    date_str = date_str or kst_date_str()
    digest = hashlib.sha256(f"blind-verdict-court|v1|{category_key}|{date_str}".encode("utf-8")).hexdigest()
    return 100_000 + int(digest[:8], 16) % 900_000


def random_seed() -> int:
    return 100_000 + secrets.randbelow(900_000)


def parse_rounds(raw):
    """4, 5 or 6; anything else -> default 5."""
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError):
        return ROUNDS_DEFAULT
    return n if n in (4, 5, 6) else ROUNDS_DEFAULT


# --------------------------------------------------------------------------- #
# bracket build
# --------------------------------------------------------------------------- #
def _prepare_rows(rows):
    """Normalise ranking rows (API shape) into a clean, de-duplicated top pool."""
    clean = []
    seen = set()
    if not isinstance(rows, list):
        return clean
    sortable = [r for r in rows if isinstance(r, dict) and isinstance(r.get("rank"), int)]
    sortable.sort(key=lambda r: r["rank"])
    for r in sortable:
        slug = r.get("slug")
        name = r.get("name")
        if not slug or not name or slug in seen:
            continue
        seen.add(slug)
        prev = r.get("previous_rank")
        clean.append(
            {
                "id": r.get("id") or slug,
                "slug": str(slug),
                "name": str(name),
                "rank": int(r["rank"]),
                "score": float(r.get("score") or 0.0),
                "previous_rank": int(prev) if isinstance(prev, int) else None,
            }
        )
        if len(clean) >= MAX_POOL:
            break
    return clean


def tier_of(rank: int) -> str:
    if rank <= 3:
        return "top"
    if rank <= 10:
        return "mid"
    return "dark"


def _rng_for(category_key: str, seed: int, rounds: int) -> random.Random:
    material = f"blind-verdict-court|bracket|v1|{category_key}|{int(seed)}|{int(rounds)}".encode("utf-8")
    digest = hashlib.sha256(material).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def build_bracket(rows, category_key: str, seed: int, rounds: int = ROUNDS_DEFAULT, lang: str = "ko"):
    """Build the seeded gauntlet. Returns a dict that still contains ranks (server only)."""
    pool = _prepare_rows(rows)
    if len(pool) < ROUNDS_MIN + 1:
        raise BracketError(
            i18n.L(_lang(lang), f"This category has fewer than {ROUNDS_MIN + 1} ranked items, so no bracket can be built.", "이 카테고리는 순위가 5개 미만이라 대진표를 만들 수 없습니다.")
        )

    rounds = max(ROUNDS_MIN, min(int(rounds or ROUNDS_DEFAULT), ROUNDS_MAX, len(pool) - 1))
    total = rounds + 1
    rng = _rng_for(category_key, seed, rounds)

    tiers = {"top": [], "mid": [], "dark": []}
    for p in pool:
        tiers[tier_of(p["rank"])].append(p)

    quota = {"top": 2, "mid": 2, "dark": max(0, total - 4)}
    chosen = []
    used = set()
    for name in ("top", "mid", "dark"):
        candidates = [p for p in tiers[name] if p["slug"] not in used]
        rng.shuffle(candidates)
        for p in candidates[: quota[name]]:
            chosen.append(p)
            used.add(p["slug"])
    # top up if a tier was too small
    if len(chosen) < total:
        rest = [p for p in pool if p["slug"] not in used]
        rng.shuffle(rest)
        for p in rest[: total - len(chosen)]:
            chosen.append(p)
            used.add(p["slug"])

    rng.shuffle(chosen)
    players = chosen[:total]

    matchups = [{"round": 1, "a": players[0], "b": players[1]}]
    for i in range(2, total):
        matchups.append({"round": i, "challenger": players[i]})

    return {
        "category_key": category_key,
        "seed": int(seed),
        "rounds": rounds,
        "players": players,
        "matchups": matchups,
        "top_entity": pool[0],
        "lang": _lang(lang),
    }


def blind_art_path(name: str, category_key: str, slug: str, lang: str = "ko", category_name_: str = "") -> str:
    """Always-available editorial SVG poster card for one blind option (no rank/score inside)."""
    from urllib.parse import urlencode

    params = {"name": name, "cat": category_key, "v": slug, "lang": _lang(lang)}
    if category_name_:
        params["c"] = category_name_
    return "/api/card-art.svg?" + urlencode(params)


def _public_entity(p: dict, lang: str = "ko", category_key: str = "", img_for=None, category_name_: str = "") -> dict:
    art = blind_art_path(p["name"], category_key, p["slug"], lang, category_name_)
    img = None
    if img_for is not None:
        try:
            try:
                # v2.1: pass the category so the resolver can decide contain vs top-biased cover
                img = img_for(p, lang, category_key=category_key)
            except TypeError:
                img = img_for(p, lang)
        except Exception:  # pragma: no cover - image lookup must never break the game
            img = None
    if isinstance(img, dict) and img.get("url"):
        visual = {
            "src": img["url"],
            "art": art,
            "fit": img.get("fit") or "cover",
            "credit": img.get("credit") or "",
            "w": int(img.get("width") or 800),
            "h": int(img.get("height") or 600),
        }
    else:
        visual = {"src": art, "art": art, "fit": "contain", "credit": "", "w": 800, "h": 600}
    return {
        "id": p["id"],
        "slug": p["slug"],
        "name": p["name"],
        "entity_path": local_entity_path(p["slug"]),
        "genrank_url": genrank_entity_url(p["slug"], lang),
        "img": visual,
    }


def public_bracket(bracket: dict, category_info: dict, lang: str = "ko", img_for=None) -> dict:
    """Blind payload for the browser: names + neutral visuals only, never ranks or scores."""
    _lang_ = _lang(lang)
    cat_name = category_name(category_info, _lang_)
    key = category_info["key"]
    matchups = []
    for idx, m in enumerate(bracket["matchups"]):
        if idx == 0:
            matchups.append(
                {
                    "round": 1,
                    "a": _public_entity(m["a"], _lang_, key, img_for, cat_name),
                    "b": _public_entity(m["b"], _lang_, key, img_for, cat_name),
                }
            )
        else:
            matchups.append({"round": m["round"], "challenger": _public_entity(m["challenger"], _lang_, key, img_for, cat_name)})
    return {
        "category": {
            "key": key,
            "name_ko": category_info.get("name_ko") or key,
            "name_en": category_info.get("name_en") or "",
            "name": cat_name,
            "week_start": category_info.get("week_start"),
            "previous_week": category_info.get("previous_week"),
            "methodology_version": category_info.get("methodology_version"),
            "total": category_info.get("total"),
            "genrank_url": genrank_category_url(key, _lang_),
            "attribution": attribution(_lang_),
        },
        "seed": bracket["seed"],
        "rounds": bracket["rounds"],
        "matchups": matchups,
        "attribution": attribution(_lang_),
        "lang": _lang_,
    }


# --------------------------------------------------------------------------- #
# picks & replay
# --------------------------------------------------------------------------- #
def normalize_picks(raw, rounds: int, lang: str = "ko"):
    """Validate a picks string ('a'/'b' per round). Returns lowercase string or raises PickError."""
    if not isinstance(raw, str):
        raise PickError(i18n.L(_lang(lang), "No picks were sent.", "선택 기록이 없습니다."))
    p = raw.strip().lower()
    if len(p) != rounds:
        raise PickError(i18n.L(_lang(lang), f"The picks string must be {rounds} characters long.", f"선택 기록은 {rounds}글자여야 합니다."))
    if any(ch not in "ab" for ch in p):
        raise PickError(i18n.L(_lang(lang), "The picks string may only contain a and b.", "선택 기록은 a와 b로만 이루어져야 합니다."))
    return p


def replay(bracket: dict, picks: str):
    """Replay the gauntlet. Returns (detail_rows, champion)."""
    p = normalize_picks(picks, bracket["rounds"], bracket.get("lang", "ko"))
    champion = None
    detail = []
    for idx, m in enumerate(bracket["matchups"]):
        if idx == 0:
            a, b = m["a"], m["b"]
        else:
            a, b = champion, m["challenger"]
        side = p[idx]
        picked, other = (a, b) if side == "a" else (b, a)
        ai_side = "a" if a["rank"] <= b["rank"] else "b"
        concordant = side == ai_side
        gap = abs(int(picked["rank"]) - int(other["rank"]))
        detail.append(
            {
                "round": idx + 1,
                "side": side,
                "a": a,
                "b": b,
                "picked": picked,
                "other": other,
                "ai_side": ai_side,
                "concordant": concordant,
                "upset": not concordant,
                "gap": gap,
            }
        )
        champion = picked
    return detail, champion


# --------------------------------------------------------------------------- #
# verdict copy
# --------------------------------------------------------------------------- #
VERDICT_TIERS = [
    {"id": "algo_twin", "min": 99, "title": "알고리즘과 한몸", "stamp": "순응자", "title_en": "AI Twin", "stamp_en": "Conformist"},
    {"id": "algo_honor", "min": 70, "title": "알고리즘 우등생", "stamp": "순응자", "title_en": "Teacher's Pet", "stamp_en": "Conformist"},
    {"id": "balanced", "min": 50, "title": "균형 감각자", "stamp": "중도파", "title_en": "Balanced Instinct", "stamp_en": "Centrist"},
    {"id": "contrarian", "min": 30, "title": "묘한 반골", "stamp": "반란군", "title_en": "Subtle Rebel", "stamp_en": "Rebel"},
    {"id": "hidden_master", "min": 10, "title": "AI가 모르는 고수", "stamp": "반란군", "title_en": "Hidden Master", "stamp_en": "Rebel"},
    {"id": "rebel", "min": 0, "title": "역대급 반란군", "stamp": "반란군", "title_en": "Plot Twist", "stamp_en": "Rebel"},
]


def tier_for(pct: int) -> dict:
    for tier in VERDICT_TIERS:
        if pct >= tier["min"]:
            return tier
    return VERDICT_TIERS[-1]


def tier_title(tier: dict, lang: str = "ko") -> str:
    return tier["title_en"] if _lang(lang) == "en" else tier["title"]


def tier_stamp(tier: dict, lang: str = "ko") -> str:
    return tier["stamp_en"] if _lang(lang) == "en" else tier["stamp"]


def movement_of(rank: int, previous_rank, lang: str = "ko"):
    """Rank delta = previous_rank - rank (positive = climbed this week)."""
    en = _lang(lang) == "en"
    if not isinstance(previous_rank, int):
        return {"delta": None, "direction": "new", "arrow": "—", "label": "New this week" if en else "이번 주 신규 진입"}
    delta = previous_rank - rank
    if delta > 0:
        return {"delta": delta, "direction": "up", "arrow": "▲", "label": f"▲{delta} up" if en else f"▲{delta}계단 상승"}
    if delta < 0:
        return {"delta": delta, "direction": "down", "arrow": "▼", "label": f"▼{abs(delta)} down" if en else f"▼{abs(delta)}계단 하락"}
    return {"delta": 0, "direction": "same", "arrow": "—", "label": "Same rank as last week" if en else "전주와 같은 순위"}


def _comment(tier_id, *, rounds, concordant, upsets, champion, top_entity, lang="ko"):
    name = champion["name"]
    if _lang(lang) == "en":
        r = f"GenRank #{champion['rank']}"
        if tier_id == "algo_twin":
            return (
                f"{rounds} rounds in a row you picked the side the leaderboard rated higher. You followed exactly what the 6 AI panels agreed on. "
                f"Your #1, {name} ({r}), is the safest pick in this category."
            )
        if tier_id == "algo_honor":
            return (
                f"{concordant} of {rounds} picks matched the AI and {upsets} went against it. Most of your taste overlaps the leaderboard. "
                f"The brand you kept as #1 is {name} ({r})."
            )
        if tier_id == "balanced":
            return (
                f"Half leaderboard, half instinct. You sided with the AI {concordant} times and against it {upsets} times. "
                f"Your compromise champion is {name} ({r})."
            )
        if tier_id == "contrarian":
            return (
                f"You turned down the side the AI pushed {upsets} times. Instead of the popular pick, you held on to {name} ({r}) to the end. "
                f"Not wrong — just less known."
            )
        if tier_id == "hidden_master":
            top_name = top_entity["name"] if top_entity else None
            lead = f"While the AI was chanting '#1 {top_name}', " if top_name and top_name != name else ""
            return (
                f"In {upsets} of {rounds} rounds you dropped the side the leaderboard rated higher. {lead}your #1 is {name} ({r}). "
                f"A name pulled from where search doesn't easily reach."
            )
        return (
            f"You never once picked the side the AI rated higher. {rounds} rounds, {rounds} losses for the leaderboard — a rebellion for the ages. "
            f"The brand you crowned #1 is {name} ({r})."
        )
    r = f"GenRank {champion['rank']}위"
    if tier_id == "algo_twin":
        return (
            f"{rounds}번 내내 순위표가 높이 본 쪽을 그대로 골랐다. AI 6곳이 모은 답을 그대로 따라간 셈. "
            f"당신의 1위 {name}({r})은 이 카테고리에서 가장 안전한 선택이다."
        )
    if tier_id == "algo_honor":
        return (
            f"{rounds}번 중 {concordant}번은 AI와 같은 쪽, 반란은 {upsets}번. 취향의 대부분이 순위표와 겹친다. "
            f"당신이 1위로 남긴 {name}은 {r}."
        )
    if tier_id == "balanced":
        return (
            f"절반은 순위표, 절반은 본능. {concordant}번은 AI와 같은 쪽을, {upsets}번은 반대쪽을 골랐다. "
            f"당신의 절충안 {name}은 {r}."
        )
    if tier_id == "contrarian":
        return (
            f"AI가 더 높이 민 쪽을 {upsets}번 외면했다. 남들이 뽑는 대신 {name}({r})을 끝까지 지켜 낸 고집. "
            f"틀린 게 아니라 덜 알려진 것이다."
        )
    if tier_id == "hidden_master":
        top_name = top_entity["name"] if top_entity else None
        lead = f"AI가 '1위 {top_name}'를 부를 동안 " if top_name and top_name != name else ""
        return (
            f"{rounds}번 중 {upsets}번, 순위표가 높이 본 쪽을 버렸다. {lead}당신의 1위는 {name}({r}). "
            f"검색으로는 쉽게 닿지 않는 자리에서 꺼내 온 이름이다."
        )
    return (
        f"AI가 더 높이 본 쪽을 단 한 번도 고르지 않았다. {rounds}전 {rounds}패, 순위표가 울고 싶어지는 반란이다. "
        f"당신이 1위로 세운 {name}은 {r}."
    )


def _footnote(upsets, biggest, lang="ko"):
    if biggest is None:
        return i18n.L(
            _lang(lang),
            "You never went against the leaderboard. This trial ended in the same direction as the AI.",
            "순위표를 거스른 적이 없다. 이번 재판은 AI와 같은 방향으로 끝났다.",
        )
    p, o = biggest["picked"], biggest["other"]
    if _lang(lang) == "en":
        return (
            f"Biggest upset: chose {p['name']} (#{p['rank']}) over {o['name']} (#{o['rank']}) · "
            f"rank gap {biggest['gap']}"
        )
    return (
        f"최대 반란: {p['name']}({p['rank']}위)을 {o['name']}({o['rank']}위) 대신 고름 · "
        f"순위차 {biggest['gap']}계단"
    )


def _entity_full(p: dict, total=None, lang: str = "ko"):
    out = {
        "slug": p["slug"],
        "name": p["name"],
        "rank": p["rank"],
        "score": round(float(p["score"]), 1),
        "previous_rank": p.get("previous_rank"),
        "entity_path": local_entity_path(p["slug"]),
        "genrank_url": genrank_entity_url(p["slug"], _lang(lang)),
    }
    return out


def _round_detail_public(row: dict, lang: str = "ko") -> dict:
    picked, other = row["picked"], row["other"]
    return {
        "round": row["round"],
        "side": row["side"],
        "picked": _entity_full(picked, None, lang),
        "other": _entity_full(other, None, lang),
        "concordant": row["concordant"],
        "upset": row["upset"],
        "gap": row["gap"],
        "ai_pick_slug": (row["a"] if row["ai_side"] == "a" else row["b"])["slug"],
    }


# --------------------------------------------------------------------------- #
# grading
# --------------------------------------------------------------------------- #
def _category_summary(category_info: dict, lang: str = "ko") -> dict:
    key = category_info["key"]
    return {
        "key": key,
        "name_ko": category_info.get("name_ko") or key,
        "name_en": category_info.get("name_en") or "",
        "name": category_name(category_info, lang),
        "total": category_info.get("total"),
        "week_start": category_info.get("week_start"),
        "previous_week": category_info.get("previous_week"),
        "methodology_version": category_info.get("methodology_version"),
        "category_path": local_category_path(key),
        "genrank_url": genrank_category_url(key, _lang(lang)),
    }


def _receipt_no(seed: int, picks: str) -> str:
    return f"BV-{int(seed)}-{picks.upper()}"


def _q_for_path(**params) -> str:
    from urllib.parse import urlencode

    return urlencode({k: v for k, v in params.items() if v not in (None, "")})


def build_share_links(category_key, seed, rounds, picks, *, by=None, rival=None):
    receipt_params = {"seed": seed, "pick": picks}
    if by:
        receipt_params["by"] = by
    if rival:
        receipt_params["vp"] = rival.get("pick")
        if rival.get("by"):
            receipt_params["vb"] = rival.get("by")
    receipt_path = f"/r/{quote(category_key, safe='')}?{_q_for_path(**receipt_params)}"

    challenge_params = {"seed": seed, "pick": picks}
    if rounds != ROUNDS_DEFAULT:
        challenge_params["rounds"] = rounds
    if by:
        challenge_params["by"] = by
    challenge_path = f"/vs/{quote(category_key, safe='')}?{_q_for_path(**challenge_params)}"

    fresh_params = {"seed": random_seed()}
    if rounds != ROUNDS_DEFAULT:
        fresh_params["rounds"] = rounds
    new_bracket_path = f"/vs/{quote(category_key, safe='')}?{_q_for_path(**fresh_params)}"
    return {
        "receipt_path": receipt_path,
        "challenge_path": challenge_path,
        "new_bracket_path": new_bracket_path,
    }


def grade(bracket: dict, picks: str, category_info: dict, *, by=None, rival=None, lang: str = "ko") -> dict:
    """Grade blind picks against real GenRank ranks/scores -> receipt JSON."""
    lg = _lang(lang)
    en = lg == "en"
    detail, champion = replay(bracket, picks)
    p = normalize_picks(picks, bracket["rounds"], lg)
    rounds = bracket["rounds"]
    concordant = sum(1 for r in detail if r["concordant"])
    upsets = rounds - concordant
    pct = int(round(100.0 * concordant / rounds)) if rounds else 0

    tier = tier_for(pct)
    top_entity = bracket.get("top_entity")
    upsets_rows = [r for r in detail if r["upset"]]
    biggest = max(upsets_rows, key=lambda r: r["gap"]) if upsets_rows else None

    mov = movement_of(champion["rank"], champion.get("previous_rank"), lg)
    comment = _comment(
        tier["id"],
        rounds=rounds,
        concordant=concordant,
        upsets=upsets,
        champion=champion,
        top_entity=top_entity,
        lang=lg,
    )
    footnote = _footnote(upsets, biggest, lg)

    champ_full = _entity_full(champion, category_info.get("total"), lg)
    champ_full["movement"] = mov
    champ_full["total"] = category_info.get("total")

    category = _category_summary(category_info, lg)
    cat_name = category["name"]
    week = category_info.get("week_start")

    verdict = {
        "ok": True,
        "lang": lg,
        "receipt_no": _receipt_no(bracket["seed"], p),
        "issued_at": kst_now().strftime("%Y-%m-%d %H:%M KST"),
        "category": category,
        "seed": bracket["seed"],
        "rounds": rounds,
        "picks": p,
        "champion": champ_full,
        "ai_compliance_pct": pct,
        "concordant": concordant,
        "upsets": upsets,
        "verdict": {
            "tier": tier["id"],
            "title": tier_title(tier, lg),
            "stamp": tier_stamp(tier, lg),
            "comment": comment,
            "footnote": footnote,
        },
        "top_entity": _entity_full(top_entity, None, lg) if top_entity else None,
        "biggest_upset": (
            {
                "picked": _entity_full(biggest["picked"], None, lg),
                "other": _entity_full(biggest["other"], None, lg),
                "gap": biggest["gap"],
            }
            if biggest
            else None
        ),
        "rounds_detail": [_round_detail_public(r, lg) for r in detail],
        "labels": i18n.receipt_labels(lg, i18n.SITE[lg]["name"]),
        "source": {
            "name": "GenRank.com",
            "attribution": attribution(lg),
            "category_url": genrank_category_url(category_info["key"], lg),
            "week_label": (
                (f"Edition week: {week}" if en else f"측정 주: {week} 주") if week else ("Edition week unknown" if en else "측정 주 정보 없음")
            ),
            "week_start": week,
            "methodology_version": category_info.get("methodology_version"),
        },
    }

    if by:
        verdict["by"] = str(by)[:40]

    links = build_share_links(category_info["key"], bracket["seed"], rounds, p, by=by, rival=rival)
    verdict["share"] = links

    if rival and rival.get("pick"):
        verdict["duel"] = duel(bracket, p, rival, category_info, lang=lg)
    return verdict


def duel(bracket: dict, my_picks: str, rival: dict, category_info: dict, lang: str = "ko") -> dict:
    """Head-to-head between my receipt and the challenger's picks on the same bracket."""
    lg = _lang(lang)
    en = lg == "en"
    rival_pick = rival.get("pick")
    default_by = "Challenger" if en else "도전자"
    rival_by = (rival.get("by") or default_by).strip()[:30] or default_by
    try:
        r_detail, r_champion = replay(bracket, rival_pick)
    except PickError:
        return {"ok": False, "message": i18n.L(lg, "The challenger's picks record is not valid.", "도전자의 선택 기록이 올바르지 않습니다.")}
    my_detail, my_champion = replay(bracket, my_picks)
    my_conc = sum(1 for r in my_detail if r["concordant"])
    r_conc = sum(1 for r in r_detail if r["concordant"])
    rounds = bracket["rounds"]
    my_pct = int(round(100.0 * my_conc / rounds))
    r_pct = int(round(100.0 * r_conc / rounds))

    def side(champ, pct, detail):
        return {
            "champion": _entity_full(champ, None, lg),
            "ai_compliance_pct": pct,
            "verdict_title": tier_title(tier_for(pct), lg),
        }

    me = side(my_champion, my_pct, my_detail)
    them = side(r_champion, r_pct, r_detail)

    if my_champion["slug"] == r_champion["slug"]:
        winner = "draw"
        headline = "Same #1 — a draw" if en else "같은 1위, 무승부"
        detail_line = (
            f"You both crowned '{my_champion['name']}' as #1. Tastes aligned."
            if en
            else f"둘 다 '{my_champion['name']}'를 1위로 뽑았다. 취향이 통했다."
        )
    elif my_champion["rank"] < r_champion["rank"]:
        winner = "me"
        headline = "You win" if en else "내 판정승"
        if en:
            detail_line = (
                f"By GenRank rank: your #1 {my_champion['name']} (#{my_champion['rank']}) beats "
                f"{rival_by}'s #1 {r_champion['name']} (#{r_champion['rank']})."
            )
        else:
            detail_line = (
                f"GenRank 순위 기준: 내 1위 {my_champion['name']}({my_champion['rank']}위)가 "
                f"{rival_by} 님의 1위 {r_champion['name']}({r_champion['rank']}위)보다 위다."
            )
    else:
        winner = "rival"
        headline = f"{rival_by} wins" if en else f"{rival_by} 님의 판정승"
        if en:
            detail_line = (
                f"By GenRank rank: {rival_by}'s #1 {r_champion['name']} (#{r_champion['rank']}) beats "
                f"your #1 {my_champion['name']} (#{my_champion['rank']})."
            )
        else:
            detail_line = (
                f"GenRank 순위 기준: {rival_by} 님의 1위 {r_champion['name']}({r_champion['rank']}위)가 "
                f"내 1위 {my_champion['name']}({my_champion['rank']}위)보다 위다."
            )

    return {
        "ok": True,
        "by": rival_by,
        "me": me,
        "rival": them,
        "winner": winner,
        "headline": headline,
        "detail": detail_line,
    }


def category_info_from_rankings(ranking_body: dict, lang: str = "ko") -> dict:
    """Normalise a ``/categories/{key}/rankings`` response into the metadata we render."""
    cat = ranking_body.get("category") or {}
    meta = ranking_body.get("meta") or {}
    key = cat.get("key") or ""
    return {
        "key": key,
        "name_ko": cat.get("name_ko") or key,
        "name_en": cat.get("name_en") or "",
        "week_start": ranking_body.get("week_start") or meta.get("week_start"),
        "previous_week": ranking_body.get("previous_week"),
        "methodology_version": ranking_body.get("methodology_version") or meta.get("methodology_version"),
        "total": ranking_body.get("total"),
        "rows": ranking_body.get("rankings") or [],
        "genrank_url": genrank_category_url(key, lang),
    }


# --------------------------------------------------------------------------- #
# AI Jury Agents (v2.1) — grounded 100% in real GenRank.com API v2 fields
#
# Real fields used (never invented):
#   GET /models?language=xx
#       models[].{model_id, name, provider, weight, web_search, collection}
#   GET /entities/{slug}/overview?language=xx
#       questions[].{slug, text, status, inclusion_rate_4w, mean_rank}
#       questions[].models[].{model_id, trials, mentions, mean_rank, cited}
#       entity.score_summary.{inclusion_rate_4w, trials_4w, mentions_4w, questions}
#       categories[].{key, rank, total, score, mentions_4w, questions}
#
# Each juror's numbers are the sum of that model's own rows in
# questions[].models[] (mentions / trials, mention rate, mention-weighted
# mean_rank). The stance compares that juror's mean rank with the aggregate
# mean rank GenRank publishes for the entity (mention-weighted mean of
# questions[].mean_rank across the same questions):
#   BACKED      mentioned the entity and its own mean_rank <= aggregate mean rank
#   DISSENTED   mentioned the entity but its mean_rank > aggregate mean rank
#   NO MENTION  trials ran, mentions == 0
#   NO RECORD   no row for this model in the returned questions
# When the API returns no per-model rows for the entity, every juror is
# ABSTAIN and the line is explicitly labelled as derived from the aggregate
# leaderboard signals only (rank / total / score / gap to #1).
# --------------------------------------------------------------------------- #
JURY_STANCE_IDS = ("backed", "dissent", "no_mention", "no_record", "abstain")


def _num(v, default=None):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if f != f:  # NaN
        return default
    return f


def _fmt_int(v) -> str:
    try:
        return f"{int(round(float(v))):,}"
    except (TypeError, ValueError):
        return "—"


def _fmt_dec(v, digits: int = 1) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def _pct(part, whole) -> float | None:
    if not whole:
        return None
    try:
        return round(100.0 * float(part) / float(whole), 1)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def jury_panel(models) -> list[dict]:
    """Normalise ``GET /models`` rows into the active juror panel (weight order)."""
    out = []
    seen = set()
    for m in models or []:
        if not isinstance(m, dict):
            continue
        mid = m.get("model_id")
        if not mid or mid in seen:
            continue
        seen.add(mid)
        out.append(
            {
                "model_id": str(mid),
                "name": str(m.get("name") or str(mid).split("/")[-1]),
                "provider": str(m.get("provider") or ""),
                "weight": _num(m.get("weight"), 0.0) or 0.0,
                "web_search": bool(m.get("web_search")),
                "collection": str(m.get("collection") or ""),
            }
        )
    out.sort(key=lambda x: (-x["weight"], x["name"]))
    total_w = sum(x["weight"] for x in out)
    for x in out:
        x["weight_pct"] = round(100.0 * x["weight"] / total_w, 1) if total_w > 0 else None
    return out


def _jury_question_set(overview):
    """Questions & per-model rows from an entity overview body (active first)."""
    if not isinstance(overview, dict):
        return [], False
    qs = [q for q in (overview.get("questions") or []) if isinstance(q, dict) and isinstance(q.get("models"), list)]
    active = [q for q in qs if str(q.get("status") or "").lower() == "active"]
    if active:
        return active, True
    return qs, False


def _jury_model_stats(panel, questions):
    stats = {}
    for m in panel:
        rows = []
        for q in questions:
            for row in q.get("models") or []:
                if isinstance(row, dict) and row.get("model_id") == m["model_id"]:
                    rows.append((q, row))
        trials = 0
        mentions = 0
        mr_w = 0.0
        mr_n = 0
        q_mentioned = 0
        for q, row in rows:
            t = int(_num(row.get("trials"), 0) or 0)
            k = int(_num(row.get("mentions"), 0) or 0)
            mr = _num(row.get("mean_rank"))
            trials += t
            mentions += k
            if k > 0 and mr is not None:
                mr_w += mr * k
                mr_n += k
                q_mentioned += 1
        stats[m["model_id"]] = {
            "trials": trials,
            "mentions": mentions,
            "questions_with_data": len(rows),
            "questions_mentioned": q_mentioned,
            "mean_rank": round(mr_w / mr_n, 2) if mr_n else None,
            "mention_rate_pct": _pct(mentions, trials) if trials else None,
        }
    return stats


def _jury_aggregate_mean_rank(questions):
    """Mention-weighted mean of the real ``questions[].mean_rank`` field (the aggregate benchmark)."""
    wsum = 0.0
    w = 0
    for q in questions:
        mr = _num(q.get("mean_rank"))
        if mr is None:
            continue
        tot = 0
        for row in q.get("models") or []:
            if isinstance(row, dict):
                tot += int(_num(row.get("mentions"), 0) or 0)
        if tot > 0:
            wsum += mr * tot
            w += tot
    return round(wsum / w, 2) if w else None


def _top_question(questions):
    best = None
    best_key = None
    for q in questions:
        inc = _num(q.get("inclusion_rate_4w"), 0.0) or 0.0
        mr = _num(q.get("mean_rank"), 999.0) or 999.0
        key = (inc, -mr, str(q.get("slug") or ""))
        if best_key is None or key > best_key:
            best_key = key
            best = q
    if not best:
        return None
    return {
        "slug": best.get("slug"),
        "text": best.get("text") or best.get("slug") or "",
        "status": best.get("status"),
        "inclusion_rate_pct": round(100.0 * (_num(best.get("inclusion_rate_4w"), 0.0) or 0.0), 1),
        "mean_rank": _num(best.get("mean_rank")),
    }


def _plural(n, word_en: str) -> str:
    return f"{n} {word_en}" + ("" if int(n) == 1 else "s")


def _juror_line(lang: str, stance: str, ctx: dict) -> str:
    en = _lang(lang) == "en"
    name = ctx["name"]
    m = ctx["mentions"]
    t = ctx["trials"]
    qm = ctx["questions_mentioned"]
    qd = ctx["questions_with_data"]
    mr = ctx["mean_rank"]
    agg = ctx["agg_rank"]
    if stance == "backed":
        if en:
            return (
                f"Backed. I named {name} in {m} of {t} trials across {_plural(qm, 'question')} at an average rank of {_fmt_dec(mr)} — "
                f"higher than the aggregate mean rank of {_fmt_dec(agg)}. I back your #1."
            )
        return (
            f"지지. {name} — {qm}개 질문, {t}회 중 {m}회 언급(평균 {_fmt_dec(mr)}위). "
            f"종합 평균 {_fmt_dec(agg)}위보다 높아 1위를 지지한다."
        )
    if stance == "dissent":
        if en:
            return (
                f"Dissent. I named {name} in {m} of {t} trials across {_plural(qm, 'question')} at an average rank of {_fmt_dec(mr)} — "
                f"lower than the aggregate mean rank of {_fmt_dec(agg)}. I side against."
            )
        return (
            f"반대 의견. {name} — {qm}개 질문, {t}회 중 {m}회 언급(평균 {_fmt_dec(mr)}위). "
            f"종합 평균 {_fmt_dec(agg)}위보다 낮다."
        )
    if stance == "no_mention":
        if en:
            return f"In {t} trials across {_plural(qd, 'question')} I never named {name}. No mention — I have nothing to back."
        return f"{qd}개 질문, {t}회 시도에서 {name}을 한 번도 부르지 않았다. 언급 없음 — 지지할 근거가 없다."
    if stance == "no_record":
        if en:
            return f"The returned per-model record has no row for me on {name}. No record — I pass."
        return f"이번 회차 모델별 기록에 내 행이 없다. 기록 없음 — 기권한다."
    # abstain — aggregate fallback (explicitly not an individual model score)
    rank, total, score = ctx.get("rank"), ctx.get("total"), ctx.get("score")
    gap = ctx.get("gap")
    top_name = ctx.get("top_name")
    if en:
        score_txt = f" (score {_fmt_dec(score) if isinstance(score, float) and not float(score).is_integer() else _fmt_int(score)})" if score is not None else ""
        if rank == 1:
            gap_txt = ", already #1 on the leaderboard"
        elif isinstance(gap, int) and gap > 0 and top_name:
            gap_txt = f", {gap} place{'s' if gap != 1 else ''} behind #1 {top_name}"
        else:
            gap_txt = ""
        return (
            f"No per-model breakdown is published for {name} in this edition, so I abstain. "
            f"Aggregate signals only: GenRank #{rank} of {total}{score_txt}{gap_txt}."
        )
    score_txt = f", 점수 {_fmt_dec(score) if isinstance(score, float) and not float(score).is_integer() else _fmt_int(score)}" if score is not None else ""
    if rank == 1:
        gap_txt = ", 순위표 1위"
    elif isinstance(gap, int) and gap > 0 and top_name:
        gap_txt = f", 1위 {top_name}에 {gap}계단 뒤"
    else:
        gap_txt = ""
    return (
        f"이번 회차에는 {name}의 모델별 분해가 제공되지 않아 기권한다. "
        f"종합 신호만 보면 GenRank {total}개 중 {rank}위{score_txt}{gap_txt}."
    )


def _jury_headline(lang: str, grounded: str, tally: dict, name: str, *, rank=None, total=None, score=None) -> str:
    en = _lang(lang) == "en"
    n = tally.get("panel", 0)
    backed = tally.get("backed", 0)
    dissent = tally.get("dissent", 0)
    nom = tally.get("no_mention", 0)
    norec = tally.get("no_record", 0)
    if grounded != "per_model":
        if en:
            sc = f" (score {_fmt_dec(score) if isinstance(score, float) and not float(score).is_integer() else _fmt_int(score)})" if score is not None else ""
            return f"The jury abstains — GenRank publishes no per-model breakdown for {name}. The aggregate leaderboard reads #{rank} of {total}{sc}."
        sc = f", 점수 {_fmt_dec(score) if isinstance(score, float) and not float(score).is_integer() else _fmt_int(score)}" if score is not None else ""
        return f"배심원단 기권 — {name}의 모델별 분해가 GenRank에 없습니다. 종합 순위표는 {total}개 중 {rank}위{sc}."
    extra_en = (f", {norec} no record" if norec else "")
    extra_ko = (f" · 기록 없음 {norec}명" if norec else "")
    if en:
        if backed > 0 and backed * 2 > n:
            return f"The AI jury backs your #1 — {backed} of {n} agents back {name} ({dissent} dissent, {nom} never mention it{extra_en})."
        if backed == 0:
            return f"The AI jury dissents — no agent backs {name} above the aggregate mean rank ({dissent} dissent, {nom} never mention it{extra_en})."
        return f"A split jury — {backed} of {n} agents back {name}, {dissent} dissent, {nom} never mention it{extra_en}."
    if backed > 0 and backed * 2 > n:
        return f"AI 배심원단이 당신의 1위를 지지합니다 — {n}명 중 {backed}명이 {name} 지지 · 반대 {dissent}명 · 언급 없음 {nom}명{extra_ko}."
    if backed == 0:
        return f"AI 배심원단이 반대합니다 — {name}을 종합 평균 순위보다 높이 보는 모델이 없습니다 (반대 {dissent}명 · 언급 없음 {nom}명{extra_ko})."
    return f"배심원단이 갈렸습니다 — {n}명 중 {backed}명이 {name} 지지 · 반대 {dissent}명 · 언급 없음 {nom}명{extra_ko}."


def build_ai_jury(champion: dict, category_info: dict, *, overview: dict | None = None, models=None, lang: str = "en", top_entity: dict | None = None) -> dict:
    """Build the AI Jury Agents payload for a finished verdict (receipt only).

    Every number is read from GenRank.com API v2: ``/models`` for the panel and
    the champion's ``/entities/{slug}/overview`` for the per-model rows. When no
    per-model rows exist, all jurors ABSTAIN and only aggregate leaderboard
    figures are quoted. Nothing is fabricated.
    """
    lg = _lang(lang)
    en = lg == "en"
    champion = champion or {}
    category_info = category_info or {}
    name = str(champion.get("name") or champion.get("slug") or "")
    cat_key = str(category_info.get("key") or "")
    rank = champion.get("rank")
    total = champion.get("total") or category_info.get("total")
    score = champion.get("score")
    panel = jury_panel(models)
    questions, active_only = _jury_question_set(overview)
    stats = _jury_model_stats(panel, questions) if panel and questions else {}

    rates = [s["mention_rate_pct"] for s in stats.values() if s.get("mention_rate_pct") is not None]
    panel_rate = round(sum(rates) / len(rates), 1) if rates else None
    agg_rank = _jury_aggregate_mean_rank(questions) if questions else None
    per_model = bool(rates) and agg_rank is not None

    overview_entity = (overview or {}).get("entity") if isinstance(overview, dict) else None
    score_summary = (overview_entity or {}).get("score_summary") if isinstance(overview_entity, dict) else None
    ov_cat = None
    if isinstance(overview, dict):
        for c in overview.get("categories") or []:
            if isinstance(c, dict) and c.get("key") == cat_key:
                ov_cat = c
                break
    ss = score_summary if isinstance(score_summary, dict) else {}
    inc = _num(ss.get("inclusion_rate_4w"))
    questions_tracked = int(_num(ss.get("questions"), 0) or 0) or None
    top_name = None
    if isinstance(top_entity, dict):
        top_name = top_entity.get("name")
    gap = None
    if isinstance(rank, int) and isinstance(top_name, str) and top_name and name and top_name != name and rank > 1:
        gap = rank - 1

    jurors = []
    tally = {k: 0 for k in JURY_STANCE_IDS}
    tally["panel"] = len(panel)
    for i, m in enumerate(panel):
        s = stats.get(m["model_id"]) or {
            "trials": 0,
            "mentions": 0,
            "questions_with_data": 0,
            "questions_mentioned": 0,
            "mean_rank": None,
            "mention_rate_pct": None,
        }
        if not per_model:
            stance = "abstain"
        elif s["trials"] <= 0:
            stance = "no_record"
        elif s["mentions"] <= 0:
            stance = "no_mention"
        else:
            mr = s.get("mean_rank")
            ok_rank = (mr is not None and agg_rank is not None and mr <= agg_rank + 1e-9)
            stance = "backed" if ok_rank else "dissent"
        tally[stance] = tally.get(stance, 0) + 1
        line = _juror_line(
            lg,
            stance,
            {
                "name": name,
                "mentions": s["mentions"],
                "trials": s["trials"],
                "questions_mentioned": s["questions_mentioned"],
                "questions_with_data": s["questions_with_data"],
                "mean_rank": s["mean_rank"],
                "agg_rank": agg_rank,
                "rank": rank,
                "total": total,
                "score": score,
                "gap": gap,
                "top_name": top_name,
            },
        )
        jurors.append(
            {
                "seat": i + 1,
                "model_id": m["model_id"],
                "name": m["name"],
                "provider": m["provider"],
                "weight_pct": m["weight_pct"],
                "collection": m["collection"],
                "stance": stance,
                "has_data": bool(per_model and s["trials"] > 0),
                "mentions": s["mentions"] if per_model else None,
                "trials": s["trials"] if per_model else None,
                "mention_rate_pct": s["mention_rate_pct"] if per_model else None,
                "mean_rank": s["mean_rank"] if per_model else None,
                "questions_mentioned": s["questions_mentioned"] if per_model else None,
                "questions_with_data": s["questions_with_data"] if per_model else None,
                "line": line,
            }
        )

    if en:
        note = (
            "Every figure above is read from GenRank.com API v2 — /models for the panel and the "
            f"entity overview (questions[].models[]) for {name}. Each stance compares that model's own mean rank with the "
            "aggregate mean rank GenRank publishes for the returned questions. "
            "No juror line is generated or invented."
            if per_model
            else "GenRank.com API v2 returned no per-model breakdown for this entity, so every juror abstains. "
            "The lines quote aggregate leaderboard signals only — no individual model score is claimed."
        )
    else:
        note = (
            "위 수치는 모두 GenRank.com API v2에서 읽었습니다 — 배심원 명단은 /models, "
            f"{name}의 모델별 기록은 엔티티 개요(questions[].models[])입니다. 지지·반대는 각 모델의 평균 순위를 GenRank가 공개한 "
            "종합 평균 순위와 비교한 결과이며, 어떤 배심원 발언도 지어내지 않았습니다."
            if per_model
            else "GenRank.com API v2가 이 항목의 모델별 분해를 제공하지 않아 배심원 전원이 기권합니다. "
            "종합 순위표 신호만 인용했으며, 개별 모델의 점수를 지어내지 않았습니다."
        )

    return {
        "ok": True,
        "lang": lg,
        "grounded": "per_model" if per_model else "aggregate",
        "champion": {"slug": champion.get("slug"), "name": name, "rank": rank, "score": score, "total": total},
        "category_key": cat_key,
        "panel": [
            {"model_id": m["model_id"], "name": m["name"], "provider": m["provider"], "weight_pct": m["weight_pct"], "collection": m["collection"]}
            for m in panel
        ],
        "jurors": jurors,
        "tally": tally,
        "panel_mean_mention_rate_pct": panel_rate,
        "panel_mean_rank": agg_rank,
        "question_count": len(questions),
        "active_only": active_only,
        "questions_shown": len((overview or {}).get("questions") or []) if isinstance(overview, dict) else 0,
        "questions_tracked": questions_tracked,
        "entity_inclusion_rate_pct": round(100.0 * inc, 1) if inc is not None else None,
        "entity_mentions_4w": ss.get("mentions_4w"),
        "entity_trials_4w": ss.get("trials_4w"),
        "overview_category": (
            {
                "key": ov_cat.get("key"),
                "rank": ov_cat.get("rank"),
                "total": ov_cat.get("total"),
                "score": ov_cat.get("score"),
                "mentions_4w": ov_cat.get("mentions_4w"),
                "questions": ov_cat.get("questions"),
            }
            if ov_cat
            else None
        ),
        "top_question": _top_question(questions),
        "gap_to_top": gap,
        "top_name": top_name,
        "headline": _jury_headline(lg, "per_model" if per_model else "aggregate", tally, name, rank=rank, total=total, score=score),
        "note": note,
        "source": {
            "name": "GenRank.com API v2",
            "panel_endpoint": f"/models?language={lg}",
            "entity_endpoint": f"/entities/{champion.get('slug') or ''}/overview?language={lg}",
            "fields": [
                "models[].model_id",
                "models[].name",
                "models[].provider",
                "models[].weight",
                "questions[].slug",
                "questions[].text",
                "questions[].inclusion_rate_4w",
                "questions[].models[].model_id",
                "questions[].models[].trials",
                "questions[].models[].mentions",
                "questions[].models[].mean_rank",
            ],
        },
    }
