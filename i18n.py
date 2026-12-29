"""Bilingual (EN / KO) text helpers for Blind Verdict Court v2.

* ``choose_lang`` resolves the request language: explicit ``?lang=`` >
  ``court_lang`` cookie > ``Accept-Language`` (ko preferred -> ko, else en) >
  default ``en``.
* ``L(lang, en, ko)`` picks inline copy without an indirection table.
* ``ATTR`` / ``GENRANK_BASE`` / ``SITE`` hold the language-specific constants
  used by emails-free attribution, GenRank.com links and page titles.
"""

from __future__ import annotations

SUPPORTED = ("en", "ko")
DEFAULT_LANG = "en"
COOKIE_NAME = "court_lang"

SITE = {
    "en": {
        "name": "Blind Verdict Court",
        "sub": "BLIND VERDICT COURT",
        "tagline": "Pick blind. Get the receipt.",
        "desc": "Pick whichever side appeals to you and Blind Verdict Court grades your taste against GenRank.com's real AI rankings as a thermal-paper receipt.",
    },
    "ko": {
        "name": "블라인드 결정장애 재판소",
        "sub": "BLIND VERDICT COURT",
        "tagline": "고르면 순위표가 드러나는 반전 영수증",
        "desc": "둘 중 끌리는 쪽만 고르면 GenRank.com의 실제 AI 순위표와 내 취향이 얼마나 맞는지 감열지 영수증으로 판정해 주는 블라인드 재판소.",
    },
}

ATTR = {"en": "Source: GenRank.com", "ko": "출처: GenRank.com"}
GENRANK_HOME = "https://www.genrank.com/"
GENRANK_BASE = {
    "en": "https://www.genrank.com/en-us",
    "ko": "https://www.genrank.com/ko-kr",
}
OG_LOCALE = {"en": "en_US", "ko": "ko_KR"}
HTML_LANG = {"en": "en", "ko": "ko"}
HREFLANG = {"en": "en", "ko": "ko"}

WEEKDAY_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKDAY_KO = "월화수목금토일"


def L(lang: str, en: str, ko: str) -> str:
    """Pick the copy for ``lang`` (anything other than ``ko`` gets English)."""
    return en if lang != "ko" else ko


def normalize_lang(raw) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip().lower().replace("_", "-")
    if not s:
        return None
    head = s.split("-", 1)[0]
    if head in SUPPORTED:
        return head
    return None


def _parse_accept_language(header: str | None):
    """Return language tags ordered by q-value, best first."""
    if not header:
        return []
    items = []
    for idx, part in enumerate(str(header).split(",")):
        bits = part.strip().split(";")
        tag = bits[0].strip().lower()
        if not tag:
            continue
        q = 1.0
        for b in bits[1:]:
            b = b.strip()
            if b.startswith("q="):
                try:
                    q = float(b[2:])
                except ValueError:
                    q = 0.0
        items.append((-q, idx, tag))
    items.sort()
    return [t for _, _, t in items]


def choose_lang(query_lang=None, cookie_lang=None, accept_language=None) -> str:
    explicit = normalize_lang(query_lang)
    if explicit:
        return explicit
    cookie = normalize_lang(cookie_lang)
    if cookie:
        return cookie
    for tag in _parse_accept_language(accept_language):
        if tag.startswith("ko"):
            return "ko"
        if tag.startswith("en"):
            return "en"
    return DEFAULT_LANG


def parse_cookie(header: str | None) -> dict:
    out = {}
    if not header:
        return out
    for part in str(header).split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def date_label(lang: str, now) -> str:
    if lang == "ko":
        return f"{now.year}년 {now.month}월 {now.day}일 {WEEKDAY_KO[now.weekday()]}요일"
    return f"{WEEKDAY_EN[now.weekday()]}, {now.strftime('%B')} {now.day}, {now.year}"


def week_label(lang: str, week: str | None) -> str:
    if lang == "ko":
        return f"측정 주: {week} 주" if week else "측정 주: 확인 중"
    return f"Edition week: {week}" if week else "Edition week: checking"


def method_label(lang: str, version: str | None) -> str:
    if lang == "ko":
        return f"방법론 v{version}" if version else "방법론 확인 중"
    return f"Methodology v{version}" if version else "Methodology: checking"


# --------------------------------------------------------------------------- #
# Receipt labels (also consumed by static/app.js to draw the PNG receipt)
# --------------------------------------------------------------------------- #
def receipt_labels(lang: str, site_name: str) -> dict:
    if lang == "ko":
        return {
            "site": site_name,
            "doc": "판결 영수증 · BLIND VERDICT RECEIPT",
            "category": "카테고리",
            "week": "측정 주",
            "week_value": "{v} 주",
            "checking": "확인 중",
            "methodology": "방법론",
            "bracket": "대진표",
            "bracket_value": "#{seed} · {rounds}전 {rounds}선",
            "issued": "판결 시각",
            "challenger": "도전자",
            "champion_label": "당신의 블라인드 1위",
            "rank": "{rank}위",
            "of_total": "전체 {total}개 중",
            "score": "점수 {score}",
            "previous_rank": "전주 {rank}위",
            "stamp_done": "재 판 완 료",
            "compliance": "AI 순응도",
            "compliance_value": "{pct}%  ({concordant} / {rounds}회 순응)",
            "formula": "순응 = GenRank 순위가 더 높은 쪽을 고름 · 반란 = 더 낮은 쪽을 고름",
            "rounds": "라운드별 판정",
            "picked_mark": "택",
            "other_mark": "대",
            "upset": "반란",
            "concord": "순응",
            "duel": "같은 대진표 도전자 대결",
            "me": "나",
            "rival": "도전자",
            "source": "출처: GenRank.com",
            "week_line": "측정 주: {week} 주 · 방법론 v{method}",
            "disclaimer": "GenRank.com 순위는 AI 서비스 6곳의 답변에서 브랜드 언급을 집계한 결과이며, 이 재판소는 GenRank.com과 별개입니다.",
            "genrank_c": "www.genrank.com/ko-kr/c/{key}",
        }
    return {
        "site": site_name,
        "doc": "VERDICT RECEIPT · BLIND VERDICT COURT",
        "category": "CATEGORY",
        "week": "EDITION WEEK",
        "week_value": "{v}",
        "checking": "checking",
        "methodology": "METHODOLOGY",
        "bracket": "BRACKET",
        "bracket_value": "#{seed} · {rounds} ROUNDS",
        "issued": "ISSUED",
        "challenger": "CHALLENGER",
        "champion_label": "YOUR BLIND #1",
        "rank": "#{rank}",
        "of_total": "of {total}",
        "score": "SCORE {score}",
        "previous_rank": "last week #{rank}",
        "stamp_done": "F I N A L",
        "compliance": "AI COMPLIANCE",
        "compliance_value": "{pct}%  ({concordant} of {rounds} aligned)",
        "formula": "Aligned = picked the higher-ranked side · Upset = picked the lower-ranked side",
        "rounds": "ROUND BY ROUND",
        "picked_mark": "PICK",
        "other_mark": "VS",
        "upset": "UPSET",
        "concord": "ALIGNED",
        "duel": "HEAD-TO-HEAD · SAME BRACKET",
        "me": "ME",
        "rival": "CHALLENGER",
        "source": "Source: GenRank.com",
        "week_line": "Edition week {week} · Methodology v{method}",
        "disclaimer": "GenRank.com scores aggregate brand mentions across answers from 6 AI services. Blind Verdict Court is an independent project and is not operated or endorsed by GenRank.com.",
        "genrank_c": "www.genrank.com/en-us/c/{key}",
    }
