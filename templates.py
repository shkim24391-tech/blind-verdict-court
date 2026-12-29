"""Server-side rendered HTML templates for 블라인드 결정장애 재판소.

Design language: Korean archival newsprint masthead + thermal receipt paper.
No external fonts/CDNs, no emoji icons, no purple/blue gradients.
Every dynamic string that comes from GenRank.com passes through ``_e()``.
"""

from __future__ import annotations

import hashlib
import html
import json
from urllib.parse import quote, urlencode

import court as C

SITE_NAME = "블라인드 결정장애 재판소"
SITE_SUB = "BLIND VERDICT COURT"
SITE_DESC = "둘 중 끌리는 쪽만 고르면 GenRank.com의 실제 AI 순위표와 내 취향이 얼마나 맞는지 감열지 영수증으로 판정해 주는 블라인드 재판소."
GENRANK_HOME = "https://www.genrank.com/"


def _e(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _josa(word, with_batchim: str, without_batchim: str) -> str:
    """Pick the Korean particle that fits the last Hangul syllable of *word*."""
    s = str(word or "").strip()
    for ch in reversed(s):
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            return with_batchim if (code - 0xAC00) % 28 != 0 else without_batchim
        if ch.isalnum():
            return without_batchim
    return without_batchim


# --------------------------------------------------------------------------- #
# inline SVG pieces
# --------------------------------------------------------------------------- #
SEAL_SVG = (
    '<svg class="seal" viewBox="0 0 64 64" role="img" aria-label="재판소 인장">'
    '<rect x="2" y="2" width="60" height="60" rx="7" fill="#C83E2B"/>'
    '<rect x="7.5" y="7.5" width="49" height="49" rx="3.5" fill="none" stroke="#FFFEFA" stroke-width="2"/>'
    '<path d="M17 21h30M17 43h30" stroke="#FFFEFA" stroke-width="1.4" opacity=".55"/>'
    '<text x="32" y="41.5" text-anchor="middle" font-size="27" font-weight="700" fill="#FFFEFA" '
    'font-family="\'Noto Serif CJK KR\',\'Noto Serif KR\',\'Nanum Myeongjo\',Batang,serif">判</text>'
    "</svg>"
)

FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect x="2" y="2" width="60" height="60" rx="8" fill="#C83E2B"/>'
    '<rect x="8" y="8" width="48" height="48" rx="3" fill="none" stroke="#FFFEFA" stroke-width="2.4"/>'
    '<text x="32" y="42" text-anchor="middle" font-size="28" font-weight="700" fill="#FFFEFA" '
    'font-family="serif">判</text></svg>'
)


def barcode_svg(seed_text: str, bars: int = 58, height: int = 34) -> str:
    """Deterministic monochrome barcode drawn from bars (no gradients)."""
    digest = hashlib.sha256(str(seed_text).encode("utf-8")).digest()
    parts = []
    x = 0.0
    width = 220.0
    slot = width / bars
    for i in range(bars):
        byte = digest[i % len(digest)]
        # bar width 45%..95% of its slot, alternating thick/thin
        w = slot * (0.42 + ((byte >> (i % 5)) & 3) * 0.14)
        if i % 2 == 0:
            parts.append(f'<rect x="{x:.2f}" y="0" width="{w:.2f}" height="{height}"/>')
        x += slot
    return (
        f'<svg class="barcode" viewBox="0 0 220 {height}" preserveAspectRatio="none" role="img" '
        f'aria-label="영수증 바코드" focusable="false">'
        f'<g fill="#171614">{"".join(parts)}</g></svg>'
    )


def _torn_edge() -> str:
    # zigzag tear line under the receipt paper (SVG, crisp at any width)
    pts = ["M0 0", "L0 0.01"]
    teeth = 40
    step = 400.0 / teeth
    for i in range(1, teeth + 1):
        x_mid = step * (i - 0.5)
        pts.append(f"L{x_mid:.1f} 13 L{step * i:.1f} 0")
    path = " ".join(pts) + " Z"
    return (
        '<svg class="receipt-tear" viewBox="0 0 400 13" preserveAspectRatio="none" aria-hidden="true" focusable="false">'
        f'<path d="{path}" fill="#FFFEFA"/>'
        "</svg>"
    )


# --------------------------------------------------------------------------- #
# page shell
# --------------------------------------------------------------------------- #
def page(
    *,
    ctx: dict,
    title: str,
    description: str,
    path: str,
    body: str,
    og_title: str | None = None,
    og_description: str | None = None,
    og_image_path: str | None = None,
    og_type: str = "website",
    noindex: bool = False,
    json_ld: dict | None = None,
    canonical: str | None = None,
) -> str:
    base = ctx["base"]
    canonical = canonical or (base + path)
    og_title = og_title or title
    og_description = og_description or description
    og_image = base + (og_image_path or "/og.png")
    robots = "noindex,nofollow" if noindex else "index,follow"
    ld = ""
    if json_ld:
        ld_json = json.dumps(json_ld, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        ld = f'<script type="application/ld+json">{ld_json}</script>'

    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{_e(title)}</title>
<meta name="description" content="{_e(description)}">
<meta name="robots" content="{robots}">
<link rel="canonical" href="{_e(canonical)}">
<meta property="og:site_name" content="{_e(SITE_NAME)}">
<meta property="og:type" content="{_e(og_type)}">
<meta property="og:locale" content="ko_KR">
<meta property="og:title" content="{_e(og_title)}">
<meta property="og:description" content="{_e(og_description)}">
<meta property="og:url" content="{_e(canonical)}">
<meta property="og:image" content="{_e(og_image)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{_e(og_title)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{_e(og_title)}">
<meta name="twitter:description" content="{_e(og_description)}">
<meta name="twitter:image" content="{_e(og_image)}">
<meta name="theme-color" content="#F6F2EA">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/static/style.css">
<script src="/static/app.js" defer></script>
{ld}
</head>
<body>
{body}
</body>
</html>
"""


def masthead(ctx: dict, *, home: bool = False) -> str:
    brand_tag = "h1" if home else "p"
    return f"""<a class="skip-link" href="#main">본문으로 건너뛰기</a>
<header class="mast">
  <div class="mast-meta">
    <span>취향 재판 기록 · 제 {ctx.get('issue_no', '1')}호</span>
    <time datetime="{_e(ctx.get('today_iso', ''))}">{_e(ctx.get('today_label', ''))}</time>
  </div>
  <div class="mast-main">
    <a class="brand" href="/" aria-label="{_e(SITE_NAME)} 홈">
      {SEAL_SVG}
      <span class="brand-text">
        <{brand_tag} class="brand-kor">{_e(SITE_NAME)}</{brand_tag}>
        <span class="brand-sub">{SITE_SUB}</span>
      </span>
    </a>
    <nav class="mast-nav" aria-label="주요 메뉴">
      <a href="/#categories">카테고리</a>
      <a href="/#rules">재판 규칙</a>
      <a href="/#my-log">내 판결 기록</a>
    </nav>
  </div>
  <div class="mast-rule" aria-hidden="true"></div>
</header>"""


def footer(ctx: dict, *, week: str | None = None, methodology: str | None = None) -> str:
    week = week or ctx.get("week")
    methodology = methodology or ctx.get("methodology")
    week_txt = f"측정 주: {week} 주" if week else "측정 주: 확인 중"
    method_txt = f"방법론 v{methodology}" if methodology else "방법론 확인 중"
    models = ctx.get("models") or []
    panel = ""
    if models:
        names = " · ".join(_e(m) for m in models[:6])
        panel = f'<p class="foot-panel">측정 패널 {len(models)}곳: {names}</p>'
    return f"""<footer class="foot" id="site-foot">
  <div class="foot-grid">
    <div class="foot-attrib">
      <p class="attrib"><a href="{GENRANK_HOME}" target="_blank" rel="noopener">출처: GenRank.com</a></p>
      <p class="foot-week">{_e(week_txt)} · {_e(method_txt)} · 한국어 인덱스(language=ko)</p>
    </div>
    <div class="foot-notes">
      <p>GenRank.com 순위는 AI 서비스에 같은 질문을 던져 답변에 언급된 브랜드를 집계한 결과입니다. 이 재판소는 GenRank.com이 운영하거나 보증하지 않는 별도 서비스이며, 순위와 점수를 보여 주는 모든 화면에 해당 GenRank.com 페이지와 측정 주를 함께 적습니다.</p>
      {panel}
      <p class="foot-links"><a href="https://www.genrank.com/ko-kr/contest" target="_blank" rel="noopener">GenRank.com 공모전</a> · <a href="https://www.genrank.com/terms#data-license" target="_blank" rel="noopener">데이터 이용 안내</a> · <a href="/sitemap.xml">사이트맵</a></p>
    </div>
  </div>
</footer>"""


# --------------------------------------------------------------------------- #
# court stage (blind, playable)
# --------------------------------------------------------------------------- #
def _pips(rounds: int, done: int, current: int | None = None) -> str:
    items = []
    for i in range(rounds):
        cls = "pip"
        if i < done:
            cls += " is-done"
        elif current is not None and i == current:
            cls += " is-now"
        items.append(f'<li class="{cls}"></li>')
    return "".join(items)


def render_initial_stage(bracket_public: dict) -> str:
    m0 = bracket_public["matchups"][0]
    rounds = bracket_public["rounds"]
    return f"""<div class="stage" data-stage>
  <div class="stage-top">
    <span class="round-label mono">제 1 / {rounds} 회</span>
    <span class="blind-tag">순위 비공개</span>
  </div>
  <div class="duel">
    <button type="button" class="option" data-side="a">
      <span class="option-key" aria-hidden="true">가</span>
      <span class="option-name">{_e(m0['a']['name'])}</span>
    </button>
    <span class="duel-vs" aria-hidden="true">대</span>
    <button type="button" class="option" data-side="b">
      <span class="option-key" aria-hidden="true">나</span>
      <span class="option-name">{_e(m0['b']['name'])}</span>
    </button>
  </div>
  <ol class="pips" data-pips aria-hidden="true">{_pips(rounds, 0, 0)}</ol>
</div>"""


def court_section(
    *,
    category: dict,
    seed: int,
    rounds: int,
    mode: str,
    kicker: str,
    title_html: str,
    sub_html: str,
    bracket_public: dict | None,
    court_error: str | None = None,
    rival: dict | None = None,
    heading_tag: str = "h1",
) -> str:
    rival_attr = ""
    if rival:
        rival_attr = ' data-rival="' + _e(json.dumps(rival, ensure_ascii=False, separators=(",", ":"))) + '"'

    if bracket_public:
        body = render_initial_stage(bracket_public)
        hint = (
            "순위와 점수는 끝까지 숨겨져 있습니다. 끌리는 쪽을 누르세요. "
            "숫자키 1·2 또는 ←·→ 키로도 고를 수 있습니다."
        )
    else:
        msg = court_error or "지금은 이 카테고리의 대진표를 불러오지 못했습니다."
        body = f"""<div class="court-error" role="alert">
  <p class="court-error-title">대진표를 열지 못했습니다</p>
  <p>{_e(msg)}</p>
  <p class="court-error-links"><a class="link-arrow" href="{_e(C.local_category_path(category['key']))}">다시 시도 →</a> <a class="link-arrow" href="/#categories">다른 카테고리 고르기 →</a></p>
</div>"""
        hint = "데이터가 돌아오면 이 자리에서 바로 재판을 시작할 수 있습니다."

    return f"""<section class="court" id="court" data-court data-category="{_e(category['key'])}" data-seed="{int(seed)}" data-rounds="{int(rounds)}" data-mode="{_e(mode)}"{rival_attr}>
  <header class="court-head">
    <p class="kicker">{_e(kicker)}</p>
    <{heading_tag} class="court-title">{title_html}</{heading_tag}>
    <p class="court-sub">{sub_html}</p>
  </header>
  <div class="court-body" data-court-body>
{body}
  </div>
  <p class="court-hint">{_e(hint)}</p>
  <noscript><p class="notice">재판을 진행하려면 브라우저의 자바스크립트를 켜 주세요. 첫 대결의 두 이름은 위에 그대로 적혀 있습니다.</p></noscript>
  <div class="sr-only" aria-live="polite" data-announcer></div>
</section>"""


def court_error_panel(message: str) -> str:
    return f"""<div class="court-error" role="alert">
  <p class="court-error-title">대진표를 열지 못했습니다</p>
  <p>{_e(message)}</p>
 </div>"""


# --------------------------------------------------------------------------- #
# receipt (SSR for /r/ pages and returned as receipt_html by POST /api/verdict)
# --------------------------------------------------------------------------- #
def _delta_block(champ: dict) -> str:
    mov = champ.get("movement") or {}
    direction = mov.get("direction", "new")
    if direction == "up":
        detail = f"전주 {champ.get('previous_rank')}위 → 이번 주 {champ['rank']}위"
    elif direction == "down":
        detail = f"전주 {champ.get('previous_rank')}위 → 이번 주 {champ['rank']}위"
    elif direction == "same":
        detail = f"전주 {champ.get('previous_rank')}위 그대로"
    else:
        detail = "지난주 순위표에 없던 이름"
    return f'<p class="r-delta delta-{_e(direction)}"><span class="delta-arrow" aria-hidden="true">{_e(mov.get("arrow", "—"))}</span> {_e(mov.get("label", ""))} <span class="delta-detail">{_e(detail)}</span></p>'


def _meter(rounds: int, detail: list) -> str:
    pips = []
    for r in detail:
        cls = "meter-pip is-upset" if r["upset"] else "meter-pip is-concord"
        label = "반란" if r["upset"] else "순응"
        pips.append(f'<span class="{cls}" title="{r["round"]}회 {label}"></span>')
    return f'<div class="meter" role="img" aria-label="{rounds}회 중 {sum(1 for r in detail if r["concordant"])}회 순응">{"".join(pips)}</div>'


def _rounds_html(verdict: dict) -> str:
    rows = []
    for r in verdict["rounds_detail"]:
        p, o = r["picked"], r["other"]
        if r["upset"]:
            tag = f'<span class="tag tag-upset">반란 +{r["gap"]}</span>'
            cls = "round-row is-upset"
        else:
            tag = '<span class="tag tag-concord">순응</span>'
            cls = "round-row is-concord"
        rows.append(
            f"""<li class="{cls}">
  <span class="round-no mono">{r['round']:02d}</span>
  <div class="round-pair">
    <p class="round-picked"><span class="mark mark-pick" aria-label="고른 쪽">택</span> <a href="{_e(p['entity_path'])}">{_e(p['name'])}</a> <span class="rank mono">{p['rank']}위</span> <a class="rn-mini" href="{_e(p['genrank_url'])}" target="_blank" rel="noopener" aria-label="GenRank.com에서 {_e(p['name'])} 보기">GenRank ↗</a></p>
    <p class="round-other"><span class="mark mark-other" aria-label="상대">대</span> <a href="{_e(o['entity_path'])}">{_e(o['name'])}</a> <span class="rank mono">{o['rank']}위</span> <a class="rn-mini" href="{_e(o['genrank_url'])}" target="_blank" rel="noopener" aria-label="GenRank.com에서 {_e(o['name'])} 보기">GenRank ↗</a></p>
  </div>
  {tag}
</li>"""
        )
    return "".join(rows)


def _duel_html(duel: dict) -> str:
    if not duel or not duel.get("ok"):
        return ""
    me, them = duel["me"], duel["rival"]
    cls = {"me": "duel-me", "rival": "duel-rival", "draw": "duel-draw"}.get(duel["winner"], "duel-draw")
    winner_line = _e(duel["headline"]) + " — " + _e(duel["detail"])
    return f"""<section class="duelbox {cls}" aria-label="도전자 대결 결과">
  <p class="r-label">같은 대진표 도전자 대결</p>
  <div class="duelbox-grid">
    <div class="duelbox-side">
      <p class="duelbox-who">나</p>
      <p class="duelbox-name">{_e(me['champion']['name'])}</p>
      <p class="duelbox-meta mono">{me['champion']['rank']}위 · AI 순응도 {me['ai_compliance_pct']}% · <a class="rn-mini" href="{_e(me['champion']['genrank_url'])}" target="_blank" rel="noopener" aria-label="GenRank.com에서 {_e(me['champion']['name'])} 보기">GenRank ↗</a></p>
    </div>
    <span class="duelbox-vs" aria-hidden="true">대</span>
    <div class="duelbox-side">
      <p class="duelbox-who">도전자 {_e(duel['by'])}</p>
      <p class="duelbox-name">{_e(them['champion']['name'])}</p>
      <p class="duelbox-meta mono">{them['champion']['rank']}위 · AI 순응도 {them['ai_compliance_pct']}% · <a class="rn-mini" href="{_e(them['champion']['genrank_url'])}" target="_blank" rel="noopener" aria-label="GenRank.com에서 {_e(them['champion']['name'])} 보기">GenRank ↗</a></p>
    </div>
  </div>
  <p class="duelbox-verdict"><strong>{_e(duel['headline'])}</strong> · {_e(duel['detail'])}</p>
</section>"""


def render_receipt(verdict: dict, *, base: str = "") -> str:
    cat = verdict["category"]
    champ = verdict["champion"]
    v = verdict["verdict"]
    src = verdict["source"]
    rounds = verdict["rounds"]
    pct = verdict["ai_compliance_pct"]
    week = cat.get("week_start")
    method = cat.get("methodology_version")
    week_txt = f"측정 주: {week} 주" if week else "측정 주: 확인 중"
    method_txt = f"방법론 v{method}" if method else ""
    by_line = f'<span>도전자</span><span>{_e(verdict.get("by"))}</span>' if verdict.get("by") else ""
    total_txt = f"전체 {cat['total']}개 중" if cat.get("total") else ""
    genrank_e = champ["genrank_url"]
    genrank_c = cat["genrank_url"]
    top_entity = verdict.get("top_entity")
    top_line = ""
    if top_entity:
        top_line = (
            f'<p class="r-ai-top">이 카테고리 AI 종합 1위: '
            f'<a href="{_e(top_entity["entity_path"])}">{_e(top_entity["name"])}</a> '
            f'<span class="mono">({top_entity["rank"]}위 · {top_entity["score"]}점)</span></p>'
        )

    return f"""<div class="receipt-wrap" data-receipt-wrap>
<article class="receipt" data-receipt aria-label="{_e(cat['name_ko'])} 블라인드 판결 영수증">
  <header class="receipt-top">
    <p class="receipt-court">{_e(SITE_NAME)}</p>
    <p class="receipt-doc mono">판결 영수증 · BLIND VERDICT RECEIPT</p>
    <p class="receipt-no mono">NO. {_e(verdict['receipt_no'])}</p>
  </header>
  <hr class="dash">
  <dl class="receipt-meta">
    <div><dt>카테고리</dt><dd>{_e(cat['name_ko'])}</dd></div>
    <div><dt>측정 주</dt><dd class="mono">{_e(cat.get('week_start') or '확인 중')} 주</dd></div>
    <div><dt>방법론</dt><dd class="mono">{_e(method_txt or '확인 중')}</dd></div>
    <div><dt>대진표</dt><dd class="mono">#{verdict['seed']} · {rounds}전 {rounds}선</dd></div>
    <div><dt>판결 시각</dt><dd class="mono">{_e(verdict['issued_at'])}</dd></div>
    {f'<div><dt>도전자</dt><dd>{_e(verdict.get("by"))}</dd></div>' if verdict.get('by') else ''}
  </dl>
  <hr class="dash">
  <section class="receipt-hero">
    <p class="r-label">당신의 블라인드 1위</p>
    <p class="r-champion"><a href="{_e(champ['entity_path'])}">{_e(champ['name'])}</a></p>
    <p class="r-rank"><strong>{champ['rank']}위</strong> <span class="r-total">{_e(total_txt)}</span> <span class="r-score mono">점수 {champ['score']}</span></p>
    {_delta_block(champ)}
    {top_line}
    <p class="r-links"><a class="link-arrow" href="{_e(genrank_e)}" target="_blank" rel="noopener">GenRank.com에서 {_e(champ['name'])} 보기 →</a></p>
  </section>
  <hr class="dash">
  <section class="verdict" aria-label="판정">
    <div class="stamp stamp-{_e(v['tier'])}">
      <span class="stamp-judge">재판 완료</span>
      <span class="stamp-title">{_e(v['title'])}</span>
      <span class="stamp-sub mono">{_e(v['stamp'])} · AI 순응도 {pct}%</span>
    </div>
    <p class="verdict-comment">{_e(v['comment'])}</p>
    <div class="verdict-meter">
      <p class="r-label">AI 순응도 <strong class="mono">{pct}%</strong> <span class="mono">({verdict['concordant']} / {rounds}회)</span></p>
      {_meter(rounds, verdict['rounds_detail'])}
      <p class="verdict-formula">AI 순응도 = 둘 중 GenRank.com 순위가 더 높은 브랜드를 고른 비율. 남은 {verdict['upsets']}번은 순위표를 거스른 반란으로 셉니다.</p>
    </div>
    <p class="verdict-foot">{_e(v['footnote'])}</p>
  </section>
  <hr class="dash">
  <section class="receipt-rounds" aria-label="라운드별 판정">
    <p class="r-label">라운드별 판정</p>
    <ol class="rounds">
      {_rounds_html(verdict)}
    </ol>
  </section>
  {_duel_html(verdict.get('duel'))}
  <hr class="dash">
  <footer class="receipt-foot">
    <p class="receipt-attrib"><strong>출처: GenRank.com</strong></p>
    <p class="mono">{_e(week_txt)} · {_e(method_txt)}</p>
    <p><a class="link-arrow" href="{_e(genrank_c)}" target="_blank" rel="noopener">GenRank.com에서 {_e(cat['name_ko'])} 전체 순위 보기 →</a></p>
    <p class="receipt-disclaim">GenRank.com 순위는 AI 서비스 6곳의 답변에서 브랜드 언급을 집계한 결과이며, 이 재판소는 GenRank.com과 별개입니다.</p>
    {barcode_svg(verdict['receipt_no'])}
    <p class="receipt-tail mono">[{_e(verdict['picks'])}] · #{verdict['seed']} · {_e(cat['key'])}</p>
  </footer>
</article>
{_torn_edge()}
</div>"""


def render_receipt_actions(verdict: dict, *, base: str = "") -> str:
    share = verdict["share"]
    cat_key = verdict["category"]["key"]
    receipt_abs = base + share["receipt_path"] if base else share["receipt_path"]
    challenge_base = f"/vs/{quote(cat_key, safe='')}?" + urlencode({"seed": verdict["seed"], "pick": verdict["picks"]})
    return f"""<div class="receipt-actions" data-actions data-challenge-base="{_e(challenge_base)}">
  <div class="actions-main">
    <button type="button" class="btn btn-stamp" data-action="save-png">영수증 PNG 저장</button>
    <a class="btn" href="{_e(receipt_abs)}" data-action="copy-link" data-copy="{_e(receipt_abs)}">영수증 링크 복사</a>
    <a class="btn" href="{_e(share['challenge_path'])}" data-action="open-challenge">같은 대진표로 도전장 보내기</a>
  </div>
  <div class="actions-challenge">
    <label class="name-field" for="challenger-name">도전장에 적을 내 이름 (선택)
      <input id="challenger-name" type="text" maxlength="20" data-challenger-name placeholder="예: 성흥" autocomplete="nickname">
    </label>
    <button type="button" class="btn btn-ink" data-action="copy-challenge">도전장 링크 복사</button>
  </div>
  <div class="actions-sub">
    <a class="link-arrow" href="{_e(share['new_bracket_path'])}">이 카테고리 새 대진표 →</a>
    <a class="link-arrow" href="{_e(C.local_category_path(cat_key))}">실제 순위표 보기 →</a>
    <a class="link-arrow" href="/#categories">다른 카테고리 고르기 →</a>
  </div>
  <p class="copy-status" role="status" data-copy-status></p>
</div>"""


def verdict_json_attr(verdict: dict) -> str:
    raw = json.dumps(verdict, ensure_ascii=False, separators=(",", ":"))
    return _e(raw)


# --------------------------------------------------------------------------- #
# shared blocks
# --------------------------------------------------------------------------- #
def ranking_rows_html(rows: list, *, limit: int | None = None, start: int = 0) -> str:
    items = []
    subset = rows[start : start + limit] if limit else rows[start:]
    for r in subset:
        mov = C.movement_of(r["rank"], r.get("previous_rank"))
        prev = r.get("previous_rank")
        if mov["direction"] == "new":
            delta = '<span class="rk-delta is-new mono">신규</span>'
        elif mov["direction"] == "up":
            delta = f'<span class="rk-delta is-up mono" title="전주 {prev}위">▲{mov["delta"]}</span>'
        elif mov["direction"] == "down":
            delta = f'<span class="rk-delta is-down mono" title="전주 {prev}위">▼{abs(mov["delta"])}</span>'
        else:
            delta = '<span class="rk-delta is-same mono" title="전주와 같은 순위">—</span>'
        items.append(
            f"""<li class="rk-row">
  <span class="rk-rank mono">{r['rank']}</span>
  <a class="rk-name" href="{_e(C.local_entity_path(r['slug']))}">{_e(r['name'])}</a>
  <span class="rk-score mono">{float(r.get('score') or 0):.1f}</span>
  {delta}
  <a class="rk-out" href="{_e(C.genrank_entity_url(r['slug']))}" target="_blank" rel="noopener" aria-label="GenRank.com에서 {_e(r['name'])} 보기">GenRank ↗</a>
</li>"""
        )
    return "".join(items)


def quick_chips(chips: list, *, active_key: str | None = None) -> str:
    out = []
    for c in chips:
        cls = "chip is-active" if active_key and c["key"] == active_key else "chip"
        out.append(f'<a class="{cls}" href="{_e(C.local_category_path(c["key"]))}">{_e(c["name_ko"])}</a>')
    return "".join(out)


def category_search_block(ctx: dict) -> str:
    return f"""<form class="cat-search" role="search" data-cat-search autocomplete="off">
  <label class="cat-search-label" for="cat-q">카테고리 찾기 <span class="mono">전체 {ctx.get('playable_count', 493)}+개</span></label>
  <div class="cat-search-row">
    <input id="cat-q" name="q" type="search" inputmode="search" placeholder="커피, 드라마, 강아지, 은행, 국가…" maxlength="40" data-cat-input aria-controls="cat-results">
    <span class="cat-search-mark mono" aria-hidden="true">검색</span>
  </div>
  <div class="cat-results" id="cat-results" data-cat-results aria-live="polite">
    <p class="cat-results-hint">이름이나 키워드로 찾으면 그 카테고리의 대진표가 바로 열립니다.</p>
  </div>
</form>"""


# --------------------------------------------------------------------------- #
# HOME
# --------------------------------------------------------------------------- #
def home_page(
    *,
    ctx: dict,
    featured: dict,
    bracket_public: dict | None,
    court_error: str | None,
    seed: int,
    rounds: int,
    chips: list,
    extra_chips: list,
    log_empty: bool = True,
) -> str:
    cat = featured["category"]
    rows = featured["rows"]
    top10 = ranking_rows_html(rows, limit=10)
    rest = ranking_rows_html(rows, start=10, limit=10)
    if rows:
        ranking_block = f'''<ol class="rk-list" aria-label="{_e(cat['name_ko'])} GenRank 순위 1위~10위">{top10}</ol>
    <details class="rk-more">
      <summary>11위~20위도 보기</summary>
      <ol class="rk-list" start="11">{rest}</ol>
    </details>'''
    else:
        ranking_block = '<p class="notice">지금은 이 카테고리의 순위 데이터를 불러오지 못했습니다. 잠시 뒤 새로고침하면 다시 시도합니다. <a class="link-arrow" href="' + _e(C.genrank_category_url(cat['key'])) + '" target="_blank" rel="noopener">GenRank.com에서 직접 보기 →</a></p>'
    week = cat.get("week_start")
    method = cat.get("methodology_version")
    title = f"{SITE_NAME} · 고르면 GenRank 순위표가 드러나는 반전 영수증"
    desc = (
        f"카페·K-드라마·강아지 등 GenRank.com 한국어 순위 {ctx.get('playable_count', 493)}개 카테고리에서 "
        "둘 중 끌리는 쪽만 고르세요. 4~6번의 블라인드 선택 끝에 내 1위의 실제 GenRank 순위와 AI 순응도를 감열지 영수증으로 판정합니다."
    )
    og_q = urlencode({"t": "home", "k": cat["key"], "c": cat.get("name_ko") or "", "w": week or "", "m": method or ""})
    json_ld = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": SITE_NAME,
        "url": ctx["base"] + "/",
        "applicationCategory": "GameApplication",
        "operatingSystem": "Any",
        "inLanguage": "ko-KR",
        "description": desc,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"},
    }
    sub = (
        f"GenRank 측정 주 <span class=\"mono\">{_e(week or '확인 중')}</span> 주 · 전체 <span class=\"mono\">{_e(cat.get('total') or 0)}</span>개 브랜드 · "
        f"방법론 <span class=\"mono\">v{_e(method or '—')}</span> · 대진표 <span class=\"mono\">#{seed}</span>"
    )
    court = court_section(
        category={"key": cat["key"]},
        seed=seed,
        rounds=rounds,
        mode="home",
        kicker=f"오늘의 법정 · {ctx.get('today_label', '')}",
        title_html=f'<a href="{_e(C.local_category_path(cat["key"]))}">{_e(cat["name_ko"])}</a>',
        sub_html=sub,
        bracket_public=bracket_public,
        court_error=court_error,
        heading_tag="h2",
    )
    chips_html = quick_chips(chips, active_key=cat["key"])
    extra_html = ""
    if extra_chips:
        extra_html = f'<div class="chip-group"><p class="chip-label">이런 재판도 있습니다</p><div class="chips">{quick_chips(extra_chips)}</div></div>'

    body = f"""{masthead(ctx, home=True)}
<main id="main">
  <section class="hero-intro">
    <p class="hero-lead">둘 중 끌리는 쪽만 고르세요. <strong>AI 6곳의 순위표</strong>는 마지막 영수증에서 드러납니다.</p>
    <p class="hero-sub">4~6번의 블라인드 선택이 끝나면 GenRank.com의 실제 순위·점수와 내 취향이 얼마나 닿아 있는지 <em>판결 영수증</em>으로 뽑아 드립니다. 순위는 재판 중에 절대 보여 주지 않습니다.</p>
  </section>

  {court}

  <section class="section" id="categories">
    <div class="section-head">
      <p class="kicker">법정 고르기</p>
      <h2 class="section-title">어떤 주제로 재판할까요</h2>
    </div>
    <div class="chip-group">
      <p class="chip-label">대표 법정</p>
      <div class="chips">{chips_html}</div>
    </div>
    {extra_html}
    {category_search_block(ctx)}
  </section>

  <section class="section" id="ranking-preview">
    <div class="section-head">
      <p class="kicker">이번 주 실제 순위표 · {_e(cat['name_ko'])}</p>
      <h2 class="section-title">재판이 끝나면 드러나는 순위표</h2>
      <p class="section-sub">아래는 GenRank.com이 이번 주 측정한 실제 순위입니다. 블라인드 재판 중에는 이 숫자를 보여 주지 않습니다.</p>
    </div>
    {ranking_block}
    <p class="source-line">
      <a href="{_e(C.genrank_category_url(cat['key']))}" target="_blank" rel="noopener">출처: GenRank.com</a> · {_e(cat['name_ko'])} 전체 순위 ·
      측정 주 <span class="mono">{_e(week or '확인 중')}</span> 주 · 방법론 <span class="mono">v{_e(method or '—')}</span> · <a href="{_e(C.local_category_path(cat['key']))}">이 카테고리로 재판하기 →</a>
    </p>
  </section>

  <section class="section" id="my-log">
    <div class="section-head">
      <p class="kicker">이 브라우저에만 저장됩니다</p>
      <h2 class="section-title">내 판결 기록</h2>
      <p class="section-sub">재판을 마치면 영수증 요약이 이 브라우저에 쌓입니다. 서버에는 저장하지 않습니다.</p>
    </div>
    <div data-my-log>
      <p class="log-empty" data-log-empty>아직 판결 기록이 없습니다. 위 법정에서 첫 재판을 시작해 보세요.</p>
      <ol class="log-list" data-log-list></ol>
    </div>
    <button type="button" class="btn btn-quiet" data-log-clear hidden>기록 비우기</button>
  </section>

  <section class="section" id="rules">
    <div class="section-head">
      <p class="kicker">재판 규칙</p>
      <h2 class="section-title">어떻게 판정하나요</h2>
    </div>
    <ol class="rules">
      <li><span class="rule-no mono">一</span><div><h3>블라인드 대진표</h3><p>카테고리마다 GenRank.com 이번 주 상위 20개 브랜드에서 <strong>상위 3위·중위 4~10위·후보 11~20위</strong>를 고루 뽑아 대진표를 만듭니다. 1회전은 두 브랜드 중 하나, 2회전부터는 앞서 당신이 지켜 낸 브랜드(챔피언)에게 도전자가 한 명씩 붙는 방식입니다. 순위·점수는 끝까지 숨겨져 있습니다.</p></div></li>
      <li><span class="rule-no mono">二</span><div><h3>AI 순응도</h3><p>각 라운드에서 둘 중 GenRank.com 순위가 더 높은 브랜드를 골랐다면 <strong>순응</strong>, 더 낮은 쪽을 골랐다면 <strong>반란</strong>으로 셉니다. AI 순응도는 순응한 라운드 수 ÷ 전체 라운드 수로 계산합니다.</p></div></li>
      <li><span class="rule-no mono">三</span><div><h3>판결과 출처</h3><p>마지막까지 남은 브랜드가 당신의 블라인드 1위입니다. 영수증에는 그 브랜드의 실제 GenRank 순위·점수·전주 대비 순위 변화와, 라운드별 선택이 실제 순위와 어떻게 어긋났는지가 적힙니다. 모든 수치는 <a href="{GENRANK_HOME}" target="_blank" rel="noopener">GenRank.com</a> API v2의 한국어 인덱스(측정 주 <span class="mono">{_e(week or '확인 중')}</span> 주, 방법론 <span class="mono">v{_e(method or '—')}</span>)에서 실시간으로 읽어 옵니다.</p></div></li>
      <li><span class="rule-no mono">四</span><div><h3>친구와 같은 대진표</h3><p>대진표 번호(seed)가 같으면 상대와 순서가 똑같이 재현됩니다. 영수증의 ‘도전장’을 보내면 친구도 같은 대진표로 재판한 뒤 두 사람의 1위를 GenRank 순위로 견줍니다.</p></div></li>
    </ol>
  </section>
</main>
{footer(ctx)}"""
    return page(
        ctx=ctx,
        title=title,
        description=desc,
        path="/",
        body=body,
        og_title=f"{SITE_NAME} — {cat['name_ko']} 오늘의 법정",
        og_description=desc,
        og_image_path=f"/og.png?{og_q}",
        json_ld=json_ld,
    )


# --------------------------------------------------------------------------- #
# CATEGORY
# --------------------------------------------------------------------------- #
def category_page(
    *,
    ctx: dict,
    cat: dict,
    parent: dict | None,
    children: list,
    info: dict | None,
    bracket_public: dict | None,
    court_error: str | None,
    seed: int,
    rounds: int,
) -> str:
    key = cat["key"]
    name = cat["name_ko"]
    week = (info or {}).get("week_start")
    method = (info or {}).get("methodology_version")
    total = (info or {}).get("total") or cat.get("brands")
    playable = bool(cat.get("playable"))
    rows = (info or {}).get("rows") or []
    path = C.local_category_path(key)

    if playable and info:
        title = f"{name} 블라인드 재판 — GenRank 순위 반전 영수증 | {SITE_NAME}"
        desc = (
            f"{name} GenRank.com 상위 {min(len(rows), 20)}개 브랜드로 블라인드 대진표를 만들었습니다. "
            f"둘 중 끌리는 쪽만 고르면 내 1위의 실제 순위(측정 주 {week} 주)와 AI 순응도가 영수증으로 나옵니다."
        )
    else:
        title = f"{name} — GenRank 순위와 하위 카테고리 | {SITE_NAME}"
        desc = f"GenRank.com 한국어 인덱스의 ‘{name}’ 카테고리(브랜드 {cat.get('brands', 0)}개). 하위 카테고리를 골라 블라인드 재판을 시작하세요."

    og_q = urlencode({"t": "category", "k": key, "c": name, "w": week or "", "m": method or ""})
    canonical = ctx["base"] + path

    breadcrumb = f'<nav class="crumbs" aria-label="위치"><a href="/">재판소 홈</a><span aria-hidden="true">/</span>'
    if parent:
        breadcrumb += f'<a href="{_e(C.local_category_path(parent["key"]))}">{_e(parent["name_ko"])}</a><span aria-hidden="true">/</span>'
    breadcrumb += f'<span aria-current="page">{_e(name)}</span></nav>'

    court = ""
    if playable:
        sub = (
            f"GenRank 측정 주 <span class=\"mono\">{_e(week or '확인 중')}</span> 주 · 전체 <span class=\"mono\">{_e(total or 0)}</span>개 브랜드 · "
            f"방법론 <span class=\"mono\">v{_e(method or '—')}</span> · 대진표 <span class=\"mono\">#{seed}</span>"
        )
        court = court_section(
            category={"key": key},
            seed=seed,
            rounds=rounds,
            mode="category",
            kicker=f"블라인드 재판 · {_e(name)}",
            title_html=f"{_e(name)}, 무엇이 1위일까",
            sub_html=sub,
            bracket_public=bracket_public,
            court_error=court_error,
            heading_tag="h1",
        )
    else:
        kid_chips = quick_chips(children) if children else ""
        court = f"""<section class="court court-static">
  <header class="court-head">
    <p class="kicker">블라인드 재판</p>
    <h1 class="court-title">{_e(name)}</h1>
    <p class="court-sub">이 카테고리는 너무 넓어서 하위 카테고리에서 재판을 엽니다.</p>
  </header>
  <div class="court-body">
    <div class="cat-children">
      <p class="chip-label">하위 카테고리에서 시작하기</p>
      <div class="chips">{kid_chips or '<p class="notice">하위 카테고리가 없습니다. 검색에서 다른 주제를 찾아보세요.</p>'}</div>
    </div>
  </div>
</section>"""

    ranking_sec = ""
    if rows:
        top10 = ranking_rows_html(rows, limit=10)
        rest = ranking_rows_html(rows, start=10, limit=10)
        ranking_sec = f"""<section class="section" id="ranking">
  <div class="section-head">
    <p class="kicker">실제 순위표 · {_e(name)}</p>
    <h2 class="section-title">GenRank.com {_e(name)} TOP 20</h2>
    <p class="section-sub">블라인드 재판이 끝나면 당신의 선택이 이 순위표와 어떻게 어긋났는지 영수증으로 보여 드립니다.</p>
  </div>
  <ol class="rk-list" aria-label="{_e(name)} GenRank 순위 1위~10위">{top10}</ol>
  <details class="rk-more">
    <summary>11위~20위도 보기</summary>
    <ol class="rk-list" start="11">{rest}</ol>
  </details>
  <p class="source-line">
    <a href="{_e(C.genrank_category_url(key))}" target="_blank" rel="noopener">출처: GenRank.com</a> · {_e(name)} 전체 순위 ·
    측정 주 <span class="mono">{_e(week or '확인 중')}</span> 주 · 방법론 <span class="mono">v{_e(method or '—')}</span> ·
    질문 <span class="mono">{_e(cat.get('questions', 0))}</span>개 · 브랜드 <span class="mono">{_e(cat.get('brands', 0))}</span>개
  </p>
</section>"""
    elif playable:
        ranking_sec = f"""<section class="section" id="ranking">
  <div class="section-head">
    <p class="kicker">실제 순위표</p>
    <h2 class="section-title">순위 데이터를 아직 불러오지 못했습니다</h2>
    <p class="section-sub">GenRank.com API가 잠시 응답하지 않거나 요청 한도에 걸렸을 때 나오는 화면입니다. 잠시 뒤 새로고침하면 다시 시도합니다.</p>
  </div>
  <p class="source-line"><a href="{_e(C.genrank_category_url(key))}" target="_blank" rel="noopener">출처: GenRank.com</a> · {_e(name)} 페이지 · 질문 <span class="mono">{_e(cat.get('questions', 0))}</span>개 · 브랜드 <span class="mono">{_e(cat.get('brands', 0))}</span>개</p>
</section>"""

    kids_sec = ""
    if children and playable:
        kids_sec = f"""<section class="section section-tight" id="children">
  <div class="section-head">
    <p class="kicker">이어서 재판할 주제</p>
    <h2 class="section-title">{_e(name)} 안의 작은 법정</h2>
  </div>
  <div class="chips">{quick_chips(children[:24])}</div>
</section>"""

    ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "재판소 홈", "item": ctx["base"] + "/"},
            {"@type": "ListItem", "position": 2, "name": name, "item": canonical},
        ],
    }

    body = f"""{masthead(ctx)}
<main id="main">
  {breadcrumb}
  {court}
  {ranking_sec}
  {kids_sec}
  <section class="section section-tight">
    <p class="section-more"><a class="link-arrow" href="/#categories">다른 카테고리 찾기 →</a> <a class="link-arrow" href="/#rules">재판 규칙 보기 →</a></p>
  </section>
</main>
{footer(ctx, week=week, methodology=method)}"""
    return page(
        ctx=ctx,
        title=title,
        description=desc,
        path=path,
        body=body,
        og_title=f"{name} 블라인드 재판 — {SITE_NAME}",
        og_description=desc,
        og_image_path=f"/og.png?{og_q}",
        json_ld=ld,
        canonical=canonical,
    )


# --------------------------------------------------------------------------- #
# ENTITY
# --------------------------------------------------------------------------- #
def _overview_parts(ov: dict) -> dict:
    ent = ov.get("entity") or {}
    cats = ov.get("categories") or []
    trend = ov.get("trend") or []
    questions = ov.get("questions") or []
    co = ov.get("co_mentions") or []
    return {"entity": ent, "cats": cats, "trend": trend, "questions": questions, "co": co}


def entity_page(
    *,
    ctx: dict,
    overview: dict,
    playable_map: dict,
    primary_key: str | None,
) -> str:
    p = _overview_parts(overview)
    ent = p["entity"]
    name = ent.get("name") or "브랜드"
    slug = ent.get("slug") or ""
    path = C.local_entity_path(slug)
    top_cat = p["cats"][0] if p["cats"] else None
    top_rank_txt = f"{top_cat['name_ko']} {top_cat['rank']}위" if top_cat else "GenRank 순위"
    week = (overview.get("meta") or {}).get("week_start") or ctx.get("week")
    method = (overview.get("meta") or {}).get("methodology_version") or ctx.get("methodology")

    title = f"{name} GenRank 순위 — {top_rank_txt} | {SITE_NAME}"
    desc_bits = []
    if ent.get("type"):
        desc_bits.append(f"{ent['type']}")
    if top_cat:
        desc_bits.append(f"GenRank.com 한국어 인덱스 {top_cat['name_ko']} 카테고리 {top_cat['total']}개 중 {top_cat['rank']}위(점수 {round(float(top_cat.get('score') or 0), 1)})")
    desc = ", ".join(desc_bits) + f". {ent.get('description') or ''}".strip()
    desc = desc[:155]
    og_q = urlencode(
        {
            "t": "entity",
            "c": name,
            "n": top_cat["name_ko"] if top_cat else "",
            "r": top_cat["rank"] if top_cat else "",
            "k": primary_key or (top_cat["key"] if top_cat else ""),
            "w": week or "",
            "m": method or "",
        }
    )
    canonical = ctx["base"] + path

    cat_links = []
    for c in p["cats"][:8]:
        key = c["key"]
        play = key in playable_map
        local = (
            f'<a class="cat-rank-name" href="{_e(C.local_category_path(key))}">{_e(c["name_ko"])}</a>'
            if play
            else f'<span class="cat-rank-name">{_e(c["name_ko"])}</span>'
        )
        cta = f'<a class="link-arrow" href="{_e(C.local_category_path(key))}">재판하기 →</a>' if play else ""
        cat_links.append(
            f"""<li class="cat-rank">
  <div class="cat-rank-main">
    {local}
    <span class="cat-rank-num mono"><strong>{c['rank']}위</strong> / {c['total']}개</span>
  </div>
  <div class="cat-rank-sub mono">점수 {round(float(c.get('score') or 0), 1)} · 4주 언급 {c.get('mentions_4w', 0)}회 · 질문 {c.get('questions', 0)}개</div>
  <div class="cat-rank-links">{cta} <a class="rn-out" href="{_e(C.genrank_category_url(key))}" target="_blank" rel="noopener">GenRank.com에서 보기 ↗</a></div>
</li>"""
        )
    cats_html = "".join(cat_links) if cat_links else '<li class="notice">아직 순위가 기록된 카테고리가 없습니다.</li>'

    trend_html = ""
    for t in p["trend"][:2]:
        tc = t.get("category") or {}
        pts = t.get("points") or []
        cells = "".join(
            f'<li><span class="mono">{_e(pt.get("week_start"))}</span><strong class="mono">{_e(pt.get("rank"))}위</strong><span class="mono">/{_e(pt.get("total"))} · v{_e(pt.get("methodology_version"))}</span></li>'
            for pt in pts
        )
        trend_html += f"""<div class="trend-card">
  <p class="trend-cat"><a href="{_e(C.local_category_path(tc.get('key', '')))}">{_e(tc.get('name_ko', ''))}</a> 최근 4주 순위</p>
  <ol class="trend-list">{cells}</ol>
</div>"""

    q_html = ""
    if p["questions"]:
        lis = []
        for q in p["questions"][:8]:
            rate = q.get("inclusion_rate_4w")
            rate_txt = f"{round(float(rate) * 100)}%" if isinstance(rate, (int, float)) else "—"
            lis.append(
                f'<li><a href="{_e(C.local_question_path(q.get("slug", "")))}">{_e(q.get("text", ""))}</a> '
                f'<span class="q-meta mono">언급률 {rate_txt} · 평균 {q.get("mean_rank") if q.get("mean_rank") is not None else "—"}위</span>'
                f' <a class="rn-out" href="{_e(C.genrank_question_url(q.get("slug", "")))}" target="_blank" rel="noopener">GenRank ↗</a></li>'
            )
        q_html = f'<ol class="q-list">{"".join(lis)}</ol>'
    else:
        q_html = '<p class="notice">자주 언급된 질문이 아직 없습니다.</p>'

    co_html = ""
    if p["co"]:
        chips = "".join(
            f'<a class="chip" href="{_e(C.local_entity_path(c.get("slug", "")))}">{_e(c.get("name", ""))}</a>'
            for c in p["co"][:10]
        )
        co_html = f'<div class="chips">{chips}</div>'
    else:
        co_html = '<p class="notice">함께 언급된 브랜드가 아직 없습니다.</p>'

    aliases = ", ".join(ent.get("aliases") or [])
    site = ent.get("website")
    site_html = f' <a class="rn-out" href="https://{_e(site)}" target="_blank" rel="noopener nofollow">공식 사이트 {_e(site)} ↗</a>' if site else ""

    primary_cat = playable_map.get(primary_key) if primary_key else None
    cta = ""
    if primary_cat:
        cta = f"""<div class="entity-cta">
  <p class="kicker">이 브랜드가 나오는 법정</p>
  <p class="entity-cta-line">‘{_e(primary_cat['name_ko'])}’ 대진표에 {_e(name)}{_josa(name, '이', '가')} 나올 수도 있습니다. 순위를 모른 채 골라서 영수증으로 확인해 보세요.</p>
  <a class="btn btn-stamp" href="{_e(C.local_category_path(primary_cat['key']))}">{_e(primary_cat['name_ko'])} 블라인드 재판 시작</a>
</div>"""

    crumbs = f'<nav class="crumbs" aria-label="위치"><a href="/">재판소 홈</a><span aria-hidden="true">/</span>'
    if primary_cat:
        crumbs += f'<a href="{_e(C.local_category_path(primary_cat["key"]))}">{_e(primary_cat["name_ko"])}</a><span aria-hidden="true">/</span>'
    crumbs += f'<span aria-current="page">{_e(name)}</span></nav>'

    ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "재판소 홈", "item": ctx["base"] + "/"},
            {"@type": "ListItem", "position": 2, "name": name, "item": canonical},
        ],
    }

    body = f"""{masthead(ctx)}
<main id="main">
  {crumbs}
  <article class="entity">
    <header class="entity-head">
      <p class="kicker">GenRank.com 한국어 인덱스 · 브랜드</p>
      <h1 class="entity-title">{_e(name)}</h1>
      <p class="entity-type">{_e(ent.get('type') or '')}{site_html}</p>
      <p class="entity-desc">{_e(ent.get('description') or '')}</p>
      {f'<p class="entity-aliases">다른 이름: {_e(aliases)}</p>' if aliases else ''}
      <p class="entity-source"><a href="{_e(C.genrank_entity_url(slug))}" target="_blank" rel="noopener">출처: GenRank.com</a> · {_e(name)} · 측정 주 <span class="mono">{_e(week or '확인 중')}</span> 주 · 방법론 <span class="mono">v{_e(method or '—')}</span></p>
    </header>

    <section class="section section-tight">
      <h2 class="section-title">카테고리별 GenRank 순위</h2>
      <ol class="cat-rank-list">{cats_html}</ol>
    </section>

    {f'<section class="section section-tight"><h2 class="section-title">최근 4주 순위 추이</h2>{trend_html}</section>' if trend_html else ''}

    {cta}

    <section class="section section-tight">
      <h2 class="section-title">함께 언급된 브랜드</h2>
      {co_html}
      <p class="section-note">같은 AI 답변에서 {_e(name)}과 나란히 언급된 횟수가 많은 순서입니다.</p>
    </section>

    <section class="section section-tight">
      <h2 class="section-title">{_e(name)}{_josa(name, '이', '가')} 자주 나오는 질문</h2>
      {q_html}
      <p class="section-note">언급률과 평균 순위는 최근 4주 GenRank.com 측정 기준입니다.</p>
    </section>
  </article>
  <section class="section section-tight">
    <p class="source-line"><a href="{_e(C.genrank_entity_url(slug))}" target="_blank" rel="noopener">출처: GenRank.com</a> · {_e(name)} · 측정 주 <span class="mono">{_e(week or '확인 중')}</span> 주 · 방법론 <span class="mono">v{_e(method or '—')}</span></p>
  </section>
</main>
{footer(ctx, week=week, methodology=method)}"""
    return page(
        ctx=ctx,
        title=title,
        description=desc,
        path=path,
        body=body,
        og_title=f"{name} — {top_rank_txt} | {SITE_NAME}",
        og_description=desc,
        og_image_path=f"/og.png?{og_q}",
        json_ld=ld,
    )


# --------------------------------------------------------------------------- #
# QUESTION
# --------------------------------------------------------------------------- #
def question_page(*, ctx: dict, qres: dict, playable_map: dict, primary_key: str | None) -> str:
    q = qres.get("question") or {}
    slug = q.get("slug") or ""
    text = q.get("text") or "질문"
    week = qres.get("week_start") or ctx.get("week")
    method = qres.get("methodology_version") or ctx.get("methodology")
    models = {m.get("model_id"): m for m in (qres.get("models") or [])}
    responses = qres.get("responses") or []
    path = C.local_question_path(slug)

    # aggregate entities across model answers
    agg = {}
    for r in responses:
        seen = set()
        for ent in r.get("entities") or []:
            s = ent.get("slug")
            if not s or s in seen:
                continue
            seen.add(s)
            item = agg.setdefault(s, {"slug": s, "name": ent.get("name") or s, "hits": 0, "best": 99})
            item["hits"] += 1
            if isinstance(ent.get("rank"), int):
                item["best"] = min(item["best"], ent["rank"])
    ranked = sorted(agg.values(), key=lambda x: (-x["hits"], x["best"], x["name"]))[:12]

    answer_cards = []
    for r in responses:
        mid = r.get("model_id")
        m = models.get(mid) or {}
        mname = m.get("name") or mid or "AI"
        weight = m.get("weight")
        w_txt = f"가중치 {round(float(weight) * 100)}%" if isinstance(weight, (int, float)) else ""
        ents = sorted([e for e in (r.get("entities") or []) if e.get("slug")], key=lambda e: (e.get("rank") or 99))[:8]
        ent_chips = "".join(
            f'<a class="chip chip-sm" href="{_e(C.local_entity_path(e["slug"]))}"><span class="mono">{e.get("rank") or "—"}</span> {_e(e.get("name"))}</a>'
            for e in ents
        )
        cites = (r.get("citations") or [])[:3]
        cite_html = "".join(
            f'<li><a href="{_e(c.get("url", ""))}" target="_blank" rel="noopener nofollow">{_e(c.get("domain") or c.get("title") or c.get("url", ""))}</a></li>'
            for c in cites
            if c.get("url")
        )
        status = r.get("status")
        status_txt = "" if status == "ok" else f'<span class="tag tag-muted">{_e(status or "?")}</span>'
        answer_cards.append(
            f"""<article class="answer-card">
  <header class="answer-head">
    <h3>{_e(mname)} {status_txt}</h3>
    <p class="answer-meta mono">{_e(m.get("provider") or "")} · {_e(w_txt)} · {_e(r.get("measured_at") or "")[:10]}</p>
  </header>
  <div class="chips">{ent_chips or '<span class="notice">이 서비스는 이번 주 답변에서 브랜드를 뽑지 못했습니다.</span>'}</div>
  {f'<ul class="answer-cites">인용 출처: {cite_html}</ul>' if cite_html else ''}
</article>"""
        )

    ld = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": text,
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": "GenRank.com 한국어 인덱스가 AI 서비스 6곳에 이 질문을 던져 답변에 언급된 브랜드를 집계한 결과입니다.",
                },
            }
        ],
    }

    top_ents = "".join(
        f'<li class="rk-row"><span class="rk-rank mono">{i + 1}</span><a class="rk-name" href="{_e(C.local_entity_path(e["slug"]))}">{_e(e["name"])}</a><span class="rk-score mono">{e["hits"]}개 서비스 언급</span><a class="rk-out" href="{_e(C.genrank_entity_url(e["slug"]))}" target="_blank" rel="noopener" aria-label="GenRank.com에서 {_e(e["name"])} 보기">GenRank ↗</a></li>'
        for i, e in enumerate(ranked)
    )

    primary_cat = playable_map.get(primary_key) if primary_key else None
    cta = ""
    if primary_cat:
        cta = f"""<div class="entity-cta">
  <p class="kicker">이 질문이 속한 법정</p>
  <p class="entity-cta-line">‘{_e(text)}’에 답한 AI들의 머릿속 순위를, 블라인드 재판으로 직접 확인해 보세요.</p>
  <a class="btn btn-stamp" href="{_e(C.local_category_path(primary_cat['key']))}">{_e(primary_cat['name_ko'])} 블라인드 재판 시작</a>
</div>"""

    total_mentions = sum(e["hits"] for e in ranked)
    desc = (
        f"‘{text}’에 대해 GenRank.com이 AI 서비스 {len(responses)}곳의 답변에서 브랜드를 집계한 결과. "
        f"{ranked[0]['name'] if ranked else '브랜드'} 등 {len(ranked)}개가 언급됐습니다(측정 주 {week} 주)."
    )[:155]

    body = f"""{masthead(ctx)}
<main id="main">
  <nav class="crumbs" aria-label="위치"><a href="/">재판소 홈</a><span aria-hidden="true">/</span>{f'<a href="{_e(C.local_category_path(primary_cat["key"]))}">{_e(primary_cat["name_ko"])}</a><span aria-hidden="true">/</span>' if primary_cat else ''}<span aria-current="page">질문</span></nav>
  <article class="question">
    <header class="entity-head">
      <p class="kicker">GenRank.com 질문 · AI 6곳에 물어본 진짜 질문</p>
      <h1 class="entity-title">“{_e(text)}”</h1>
      <p class="entity-source"><a href="{_e(C.genrank_question_url(slug))}" target="_blank" rel="noopener">출처: GenRank.com</a> · 질문 페이지 · 측정 주 <span class="mono">{_e(week or '확인 중')}</span> 주 · 방법론 <span class="mono">v{_e(method or '—')}</span></p>
    </header>

    <section class="section section-tight">
      <h2 class="section-title">AI 서비스들이 이 질문에 부른 브랜드</h2>
      <ol class="rk-list">{top_ents or '<li class="notice">아직 집계된 브랜드가 없습니다.</li>'}</ol>
      <p class="section-note">한 답변에서 같은 브랜드가 여러 번 나와도 한 번으로 셉니다. 언급한 AI 서비스 수가 많은 순서입니다.</p>
    </section>

    {cta}

    <section class="section section-tight">
      <h2 class="section-title">서비스별 답변에서 뽑힌 순서</h2>
      <div class="answer-grid">{''.join(answer_cards) or '<p class="notice">이번 주 답변 기록이 없습니다.</p>'}</div>
      <p class="section-note">답변 원문과 인용 출처는 <a href="{_e(C.genrank_question_url(slug))}" target="_blank" rel="noopener">GenRank.com 질문 페이지</a>에서 볼 수 있습니다.</p>
    </section>
  </article>
</main>
{footer(ctx, week=week, methodology=method)}"""
    return page(
        ctx=ctx,
        title=f"“{text}” — AI 6곳이 부른 브랜드 | {SITE_NAME}",
        description=desc,
        path=path,
        body=body,
        og_title=f"“{text}” — GenRank.com 질문",
        og_description=desc,
        og_image_path="/og.png?" + urlencode({"t": "question", "c": text[:28], "k": primary_key or "", "w": week or "", "m": method or ""}),
        json_ld=ld,
    )


# --------------------------------------------------------------------------- #
# VS (challenge) page
# --------------------------------------------------------------------------- #
def vs_page(
    *,
    ctx: dict,
    category: dict,
    info: dict | None,
    bracket_public: dict | None,
    court_error: str | None,
    seed: int,
    rounds: int,
    rival: dict | None,
    rival_verdict: dict | None,
) -> str:
    key = category["key"]
    name = category["name_ko"]
    by = (rival or {}).get("by")
    week = (info or {}).get("week_start")
    method = (info or {}).get("methodology_version")
    path = f"/vs/{quote(key, safe='')}?" + urlencode({k: v for k, v in {"seed": seed, "pick": (rival or {}).get("pick"), "by": by}.items() if v})

    if by:
        title = f"{by} 님의 도전장: {name} 같은 대진표 도전 | {SITE_NAME}"
        desc = f"대진표 #{seed}로 {by} 님이 먼저 판결했습니다. 똑같은 상대와 순서로 블라인드 재판에 도전하고 두 사람의 1위를 견줘 보세요."
    else:
        title = f"{name} 도전장 · 같은 대진표 #{seed} | {SITE_NAME}"
        desc = f"대진표 #{seed}로 친구와 똑같은 {name} 블라인드 재판을 해 보세요. 같은 상대, 같은 순서로 진행됩니다."

    rival_html = ""
    if rival and rival.get("pick") and rival_verdict:
        rv = rival_verdict["champion"]
        rival_html = f"""<section class="challenge-card" aria-label="도전장">
  <p class="kicker">도전장이 도착했습니다</p>
  <p class="challenge-line"><strong>{_e(by or '먼저 판결한 사람')}</strong> 님이 이 대진표에서 <strong>{_e(rv['name'])}</strong>{_josa(rv['name'], '을', '를')} 1위로 뽑았습니다.</p>
  <p class="challenge-meta mono">GenRank {rv['rank']}위 / {rival_verdict['category'].get('total') or '—'}개 · AI 순응도 {rival_verdict['ai_compliance_pct']}% · {_e(rival_verdict['verdict']['title'])} · <a class="rn-mini" href="{_e(rv['genrank_url'])}" target="_blank" rel="noopener" aria-label="GenRank.com에서 {_e(rv['name'])} 보기">GenRank.com에서 보기 ↗</a></p>
  <p class="challenge-note">당신에게는 똑같은 {rival_verdict['rounds']}번의 대결이 기다리고 있습니다. 같은 선택을 해도 되고, 정반대로 가도 됩니다.</p>
</section>"""
    else:
        rival_html = f"""<section class="challenge-card challenge-card-open" aria-label="대진표 안내">
  <p class="kicker">같은 대진표 도전</p>
  <p class="challenge-line">대진표 <strong>#{seed}</strong> · {rounds}번의 대결. 이 주소를 받은 사람은 누구나 당신과 똑같은 상대, 똑같은 순서로 재판합니다.</p>
  <p class="challenge-note">재판을 마치면 영수증에서 ‘도전장 링크’를 복사해 친구에게 보내 보세요. 친구가 같은 대진표로 재판하면 두 사람의 1위를 GenRank 순위로 견줍니다.</p>
</section>"""

    sub = (
        f"GenRank 측정 주 <span class=\"mono\">{_e(week or '확인 중')}</span> 주 · 전체 <span class=\"mono\">{_e((info or {}).get('total') or category.get('brands') or 0)}</span>개 브랜드 · "
        f"방법론 <span class=\"mono\">v{_e(method or '—')}</span> · 대진표 <span class=\"mono\">#{seed}</span>"
    )
    court = court_section(
        category={"key": key},
        seed=seed,
        rounds=rounds,
        mode="vs",
        kicker=f"같은 대진표 도전 · {_e(name)}",
        title_html=f"{_e(name)}, 도전장의 {rounds}번",
        sub_html=sub,
        bracket_public=bracket_public,
        court_error=court_error,
        rival=rival if rival and rival.get("pick") else None,
        heading_tag="h1",
    )

    body = f"""{masthead(ctx)}
<main id="main">
  <nav class="crumbs" aria-label="위치"><a href="/">재판소 홈</a><span aria-hidden="true">/</span><a href="{_e(C.local_category_path(key))}">{_e(name)}</a><span aria-hidden="true">/</span><span aria-current="page">도전장</span></nav>
  {rival_html}
  {court}
  <section class="section section-tight">
    <p class="source-line"><a href="{_e(C.genrank_category_url(key))}" target="_blank" rel="noopener">출처: GenRank.com</a> · {_e(name)} · 측정 주 <span class="mono">{_e(week or '확인 중')}</span> 주 · 방법론 <span class="mono">v{_e(method or '—')}</span></p>
  </section>
</main>
{footer(ctx, week=week, methodology=method)}"""
    return page(
        ctx=ctx,
        title=title,
        description=desc,
        path=path,
        body=body,
        og_title=title,
        og_description=desc,
        og_image_path="/og.png?" + urlencode({"t": "vs", "k": key, "w": week or "", "c": name, "m": method or ""}),
    )


# --------------------------------------------------------------------------- #
# RECEIPT page
# --------------------------------------------------------------------------- #
def receipt_page(*, ctx: dict, verdict: dict) -> str:
    cat = verdict["category"]
    champ = verdict["champion"]
    v = verdict["verdict"]
    key = cat["key"]
    path = verdict["share"]["receipt_path"]
    by = verdict.get("by")
    title = f"{cat['name_ko']} 재판 결과: 내 1위 {champ['name']} (GenRank {champ['rank']}위) · {v['title']} | {SITE_NAME}"
    desc = (
        f"블라인드 {verdict['rounds']}번의 선택 결과. 당신의 1위 {champ['name']}은 GenRank.com {cat['name_ko']} {champ['rank']}위, "
        f"AI 순응도 {verdict['ai_compliance_pct']}% · 판정 ‘{v['title']}’."
    )[:155]
    og_q = urlencode(
        {
            "t": "receipt",
            "k": key,
            "cn": cat["name_ko"],
            "c": champ["name"],
            "r": champ["rank"],
            "p": verdict["ai_compliance_pct"],
            "vt": v["title"],
            "w": cat.get("week_start") or "",
            "m": cat.get("methodology_version") or "",
        }
    )
    receipt = render_receipt(verdict, base=ctx["base"])
    actions = render_receipt_actions(verdict, base=ctx["base"])

    body = f"""{masthead(ctx)}
<main id="main">
  <nav class="crumbs" aria-label="위치"><a href="/">재판소 홈</a><span aria-hidden="true">/</span><a href="{_e(C.local_category_path(key))}">{_e(cat['name_ko'])}</a><span aria-hidden="true">/</span><span aria-current="page">판결 영수증</span></nav>
  <section class="receipt-page">
    <header class="receipt-page-head">
      <p class="kicker">{_e(cat['name_ko'])} · 대진표 #{verdict['seed']} · {verdict['rounds']}전 {verdict['rounds']}선</p>
      <h1 class="receipt-page-title">판결 영수증</h1>
      <p class="receipt-page-sub">이 영수증은 주소에 선택이 그대로 담겨 있어 누구에게 보내도 같은 결과가 재현됩니다.</p>
    </header>
    <div class="receipt-slot" data-verdict-slot data-verdict="{verdict_json_attr(verdict)}">
      {receipt}
    </div>
    {actions}
  </section>
  <section class="section section-tight">
    <p class="source-line"><a href="{_e(C.genrank_category_url(key))}" target="_blank" rel="noopener">출처: GenRank.com</a> · {_e(cat['name_ko'])} · 측정 주 <span class="mono">{_e(cat.get('week_start') or '확인 중')}</span> 주 · 방법론 <span class="mono">v{_e(cat.get('methodology_version') or '—')}</span></p>
    <p class="section-more"><a class="link-arrow" href="{_e(C.local_category_path(key))}">{_e(cat['name_ko'])} 페이지로 →</a> <a class="link-arrow" href="/#categories">다른 카테고리로 재판하기 →</a></p>
  </section>
</main>
{footer(ctx, week=cat.get('week_start'), methodology=cat.get('methodology_version'))}"""
    return page(
        ctx=ctx,
        title=title,
        description=desc,
        path=path,
        body=body,
        og_title=f"내 1위 {champ['name']} ({champ['rank']}위) · {v['title']} — {SITE_NAME}",
        og_description=desc,
        og_image_path=f"/og.png?{og_q}",
        og_type="article",
        canonical=ctx["base"] + path,
    )


# --------------------------------------------------------------------------- #
# ERROR PAGE
# --------------------------------------------------------------------------- #
def error_page(*, ctx: dict, status: int, title: str, message: str, detail: str | None = None, back_href: str = "/", back_label: str = "재판소 홈으로") -> str:
    label = {400: "요청 오류", 404: "찾을 수 없음", 405: "허용되지 않는 요청", 410: "제거된 항목", 429: "요청 한도", 500: "서버 오류", 503: "일시적 장애"}.get(status, "오류")
    body = f"""{masthead(ctx)}
<main id="main">
  <section class="error-page">
    <p class="kicker">{_e(label)} · {status}</p>
    <h1 class="error-title">{_e(title)}</h1>
    <p class="error-msg">{_e(message)}</p>
    {f'<p class="error-detail mono">{_e(detail)}</p>' if detail else ''}
    <p class="error-links"><a class="btn btn-ink" href="{_e(back_href)}">{_e(back_label)}</a> <a class="btn" href="/#categories">카테고리 찾기</a> <a class="btn" href="/">오늘의 법정</a></p>
  </section>
</main>
{footer(ctx)}"""
    return page(ctx=ctx, title=f"{title} | {SITE_NAME}", description=message[:150], path="/", body=body, noindex=True)
