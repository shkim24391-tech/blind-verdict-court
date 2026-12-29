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

KST = _dt.timezone(_dt.timedelta(hours=9), "KST")

ROUNDS_DEFAULT = 5
ROUNDS_MIN = 4
ROUNDS_MAX = 6
MAX_POOL = 20

GENRANK_BASE = "https://www.genrank.com/ko-kr"
ATTR = "출처: GenRank.com"

# Featured courts (these six ship with local ranking samples, so they also work
# in fixture mode without an API key).
FEATURED = [
    {"key": "places-cafes", "name_ko": "카페 및 베이커리", "line": "오늘 아침, 어느 카페를 갈지"},
    {"key": "content-tv-kdramas", "name_ko": "K-드라마", "line": "주말 밤, 정주행할 한 편"},
    {"key": "services-restaurant-brands", "name_ko": "외식 프랜차이즈", "line": "점심 메뉴를 30초 안에"},
    {"key": "animals-dogs", "name_ko": "강아지", "line": "평생 같이 살 한 마리"},
    {"key": "products-health-sleep", "name_ko": "수면 용품", "line": "어젯밤 뒤척인 이유"},
    {"key": "software-ecommerce-secondhand", "name_ko": "중고거래 앱", "line": "안 쓰는 물건 팔 앱 하나"},
]

EXTRA_CHIPS = [
    {"key": "content-gaming-pc", "name_ko": "PC 게임"},
    {"key": "products-electronics-phones", "name_ko": "스마트폰 및 태블릿"},
    {"key": "places-travel-countries", "name_ko": "국가"},
    {"key": "services-financial-banks", "name_ko": "은행 및 뱅킹"},
    {"key": "software-ai-assistants", "name_ko": "AI 어시스턴트 및 챗봇"},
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
def genrank_category_url(key: str) -> str:
    return f"{GENRANK_BASE}/c/{quote(str(key), safe='')}"


def genrank_entity_url(slug: str) -> str:
    return f"{GENRANK_BASE}/e/{quote(str(slug), safe='')}"


def genrank_question_url(slug: str) -> str:
    return f"{GENRANK_BASE}/q/{quote(str(slug), safe='')}"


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


def build_bracket(rows, category_key: str, seed: int, rounds: int = ROUNDS_DEFAULT):
    """Build the seeded gauntlet. Returns a dict that still contains ranks (server only)."""
    pool = _prepare_rows(rows)
    if len(pool) < ROUNDS_MIN + 1:
        raise BracketError("이 카테고리는 순위가 5개 미만이라 대진표를 만들 수 없습니다.")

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
    }


def _public_entity(p: dict) -> dict:
    return {
        "id": p["id"],
        "slug": p["slug"],
        "name": p["name"],
        "entity_path": local_entity_path(p["slug"]),
        "genrank_url": genrank_entity_url(p["slug"]),
    }


def public_bracket(bracket: dict, category_info: dict) -> dict:
    """Blind payload for the browser: names only, never ranks or scores."""
    matchups = []
    for idx, m in enumerate(bracket["matchups"]):
        if idx == 0:
            matchups.append({"round": 1, "a": _public_entity(m["a"]), "b": _public_entity(m["b"])})
        else:
            matchups.append({"round": m["round"], "challenger": _public_entity(m["challenger"])})
    return {
        "category": {
            "key": category_info["key"],
            "name_ko": category_info.get("name_ko") or category_info["key"],
            "name_en": category_info.get("name_en") or "",
            "week_start": category_info.get("week_start"),
            "previous_week": category_info.get("previous_week"),
            "methodology_version": category_info.get("methodology_version"),
            "total": category_info.get("total"),
            "genrank_url": genrank_category_url(category_info["key"]),
            "attribution": ATTR,
        },
        "seed": bracket["seed"],
        "rounds": bracket["rounds"],
        "matchups": matchups,
        "attribution": ATTR,
    }


# --------------------------------------------------------------------------- #
# picks & replay
# --------------------------------------------------------------------------- #
def normalize_picks(raw, rounds: int):
    """Validate a picks string ('a'/'b' per round). Returns lowercase string or raises PickError."""
    if not isinstance(raw, str):
        raise PickError("선택 기록이 없습니다.")
    p = raw.strip().lower()
    if len(p) != rounds:
        raise PickError(f"선택 기록은 {rounds}글자여야 합니다.")
    if any(ch not in "ab" for ch in p):
        raise PickError("선택 기록은 a와 b로만 이루어져야 합니다.")
    return p


def replay(bracket: dict, picks: str):
    """Replay the gauntlet. Returns (detail_rows, champion)."""
    p = normalize_picks(picks, bracket["rounds"])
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
    {"id": "algo_twin", "min": 99, "title": "알고리즘과 한몸", "stamp": "순응자"},
    {"id": "algo_honor", "min": 70, "title": "알고리즘 우등생", "stamp": "순응자"},
    {"id": "balanced", "min": 50, "title": "균형 감각자", "stamp": "중도파"},
    {"id": "contrarian", "min": 30, "title": "묘한 반골", "stamp": "반란군"},
    {"id": "hidden_master", "min": 10, "title": "AI가 모르는 고수", "stamp": "반란군"},
    {"id": "rebel", "min": 0, "title": "역대급 반란군", "stamp": "반란군"},
]


def tier_for(pct: int) -> dict:
    for tier in VERDICT_TIERS:
        if pct >= tier["min"]:
            return tier
    return VERDICT_TIERS[-1]


def movement_of(rank: int, previous_rank):
    """Rank delta = previous_rank - rank (positive = climbed this week)."""
    if not isinstance(previous_rank, int):
        return {"delta": None, "direction": "new", "arrow": "—", "label": "이번 주 신규 진입"}
    delta = previous_rank - rank
    if delta > 0:
        return {"delta": delta, "direction": "up", "arrow": "▲", "label": f"▲{delta}계단 상승"}
    if delta < 0:
        return {"delta": delta, "direction": "down", "arrow": "▼", "label": f"▼{abs(delta)}계단 하락"}
    return {"delta": 0, "direction": "same", "arrow": "—", "label": "전주와 같은 순위"}


def _comment(tier_id, *, rounds, concordant, upsets, champion, top_entity):
    name = champion["name"]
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


def _footnote(upsets, biggest):
    if biggest is None:
        return "순위표를 거스른 적이 없다. 이번 재판은 AI와 같은 방향으로 끝났다."
    p, o = biggest["picked"], biggest["other"]
    return (
        f"최대 반란: {p['name']}({p['rank']}위)을 {o['name']}({o['rank']}위) 대신 고름 · "
        f"순위차 {biggest['gap']}계단"
    )


def _entity_full(p: dict, total=None):
    out = {
        "slug": p["slug"],
        "name": p["name"],
        "rank": p["rank"],
        "score": round(float(p["score"]), 1),
        "previous_rank": p.get("previous_rank"),
        "entity_path": local_entity_path(p["slug"]),
        "genrank_url": genrank_entity_url(p["slug"]),
    }
    return out


def _round_detail_public(row: dict) -> dict:
    picked, other = row["picked"], row["other"]
    return {
        "round": row["round"],
        "side": row["side"],
        "picked": _entity_full(picked),
        "other": _entity_full(other),
        "concordant": row["concordant"],
        "upset": row["upset"],
        "gap": row["gap"],
        "ai_pick_slug": (row["a"] if row["ai_side"] == "a" else row["b"])["slug"],
    }


# --------------------------------------------------------------------------- #
# grading
# --------------------------------------------------------------------------- #
def _category_summary(category_info: dict) -> dict:
    key = category_info["key"]
    return {
        "key": key,
        "name_ko": category_info.get("name_ko") or key,
        "name_en": category_info.get("name_en") or "",
        "total": category_info.get("total"),
        "week_start": category_info.get("week_start"),
        "previous_week": category_info.get("previous_week"),
        "methodology_version": category_info.get("methodology_version"),
        "category_path": local_category_path(key),
        "genrank_url": genrank_category_url(key),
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


def grade(bracket: dict, picks: str, category_info: dict, *, by=None, rival=None) -> dict:
    """Grade blind picks against real GenRank ranks/scores -> receipt JSON."""
    detail, champion = replay(bracket, picks)
    p = normalize_picks(picks, bracket["rounds"])
    rounds = bracket["rounds"]
    concordant = sum(1 for r in detail if r["concordant"])
    upsets = rounds - concordant
    pct = int(round(100.0 * concordant / rounds)) if rounds else 0

    tier = tier_for(pct)
    top_entity = bracket.get("top_entity")
    upsets_rows = [r for r in detail if r["upset"]]
    biggest = max(upsets_rows, key=lambda r: r["gap"]) if upsets_rows else None

    mov = movement_of(champion["rank"], champion.get("previous_rank"))
    comment = _comment(
        tier["id"],
        rounds=rounds,
        concordant=concordant,
        upsets=upsets,
        champion=champion,
        top_entity=top_entity,
    )
    footnote = _footnote(upsets, biggest)

    champ_full = _entity_full(champion, category_info.get("total"))
    champ_full["movement"] = mov
    champ_full["total"] = category_info.get("total")

    category = _category_summary(category_info)

    verdict = {
        "ok": True,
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
            "title": tier["title"],
            "stamp": tier["stamp"],
            "comment": comment,
            "footnote": footnote,
        },
        "top_entity": _entity_full(top_entity) if top_entity else None,
        "biggest_upset": (
            {
                "picked": _entity_full(biggest["picked"]),
                "other": _entity_full(biggest["other"]),
                "gap": biggest["gap"],
            }
            if biggest
            else None
        ),
        "rounds_detail": [_round_detail_public(r) for r in detail],
        "source": {
            "name": "GenRank.com",
            "attribution": ATTR,
            "category_url": genrank_category_url(category_info["key"]),
            "week_label": (f"측정 주: {category_info.get('week_start')} 주" if category_info.get("week_start") else "측정 주 정보 없음"),
            "week_start": category_info.get("week_start"),
            "methodology_version": category_info.get("methodology_version"),
        },
    }

    if by:
        verdict["by"] = str(by)[:40]

    links = build_share_links(category_info["key"], bracket["seed"], rounds, p, by=by, rival=rival)
    verdict["share"] = links

    if rival and rival.get("pick"):
        verdict["duel"] = duel(bracket, p, rival, category_info)
    return verdict


def duel(bracket: dict, my_picks: str, rival: dict, category_info: dict) -> dict:
    """Head-to-head between my receipt and the challenger's picks on the same bracket."""
    rival_pick = rival.get("pick")
    rival_by = (rival.get("by") or "도전자").strip()[:30] or "도전자"
    try:
        r_detail, r_champion = replay(bracket, rival_pick)
    except PickError:
        return {"ok": False, "message": "도전자의 선택 기록이 올바르지 않습니다."}
    my_detail, my_champion = replay(bracket, my_picks)
    my_conc = sum(1 for r in my_detail if r["concordant"])
    r_conc = sum(1 for r in r_detail if r["concordant"])
    rounds = bracket["rounds"]
    my_pct = int(round(100.0 * my_conc / rounds))
    r_pct = int(round(100.0 * r_conc / rounds))

    def side(champ, pct, detail):
        return {
            "champion": _entity_full(champ),
            "ai_compliance_pct": pct,
            "verdict_title": tier_for(pct)["title"],
        }

    me = side(my_champion, my_pct, my_detail)
    them = side(r_champion, r_pct, r_detail)

    if my_champion["slug"] == r_champion["slug"]:
        winner = "draw"
        headline = "같은 1위, 무승부"
        detail_line = f"둘 다 '{my_champion['name']}'를 1위로 뽑았다. 취향이 통했다."
    elif my_champion["rank"] < r_champion["rank"]:
        winner = "me"
        headline = "내 판정승"
        detail_line = (
            f"GenRank 순위 기준: 내 1위 {my_champion['name']}({my_champion['rank']}위)가 "
            f"{rival_by} 님의 1위 {r_champion['name']}({r_champion['rank']}위)보다 위다."
        )
    else:
        winner = "rival"
        headline = f"{rival_by} 님의 판정승"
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


def category_info_from_rankings(ranking_body: dict) -> dict:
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
        "genrank_url": genrank_category_url(key),
    }
