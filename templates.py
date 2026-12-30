"""Server-side rendered HTML templates for Blind Verdict Court (v2, EN/KO bilingual).

Design language: archival newsprint masthead + thermal receipt paper + bold
visual duel cards. No external fonts/CDNs, no emoji icons, no purple/blue
gradients. Every dynamic string that comes from GenRank.com passes through
``_e()``.

Every page reads ``ctx["lang"]`` ("en" or "ko"); inline copy goes through
``_t(lang, en, ko)``.
"""

from __future__ import annotations

import hashlib
import html
import json
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

import court as C
import i18n

SITE_NAME = i18n.SITE["ko"]["name"]
SITE_SUB = "BLIND VERDICT COURT"
SITE_DESC = i18n.SITE["ko"]["desc"]
GENRANK_HOME = i18n.GENRANK_HOME


def _e(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _lang(ctx_or_lang) -> str:
    if isinstance(ctx_or_lang, dict):
        return ctx_or_lang.get("lang") or "en"
    return "ko" if ctx_or_lang == "ko" else "en"


def _t(lang, en: str, ko: str) -> str:
    return i18n.L(_lang(lang), en, ko)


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


def _site(lang: str) -> dict:
    return i18n.SITE[_lang(lang)]


# --------------------------------------------------------------------------- #
# inline SVG pieces
# --------------------------------------------------------------------------- #
SEAL_SVG = (
    '<svg class="seal" viewBox="0 0 64 64" role="img" aria-label="court seal">'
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
        w = slot * (0.42 + ((byte >> (i % 5)) & 3) * 0.14)
        if i % 2 == 0:
            parts.append(f'<rect x="{x:.2f}" y="0" width="{w:.2f}" height="{height}"/>')
        x += slot
    return (
        f'<svg class="barcode" viewBox="0 0 220 {height}" preserveAspectRatio="none" role="img" '
        f'aria-label="receipt barcode" focusable="false">'
        f'<g fill="#171614">{"".join(parts)}</g></svg>'
    )


def _torn_edge() -> str:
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
# language switch
# --------------------------------------------------------------------------- #
def _lang_switch(ctx: dict) -> str:
    lang = _lang(ctx)
    path = ctx.get("page_path") or "/"
    base_path, _, qs = path.partition("?")
    keep = []
    for pair in qs.split("&"):
        if not pair:
            continue
        key = pair.split("=", 1)[0]
        if key == "lang":
            continue
        keep.append(pair)
    q = "&".join(keep)
    href = {k: f"{base_path}?{q + '&' if q else ''}lang={k}" for k in ("en", "ko")}

    def opt(code, label):
        active = code == lang
        cls = "lang-opt is-active" if active else "lang-opt"
        cur = ' aria-current="true"' if active else ""
        return f'<a class="{cls}" href="{_e(href[code])}" hreflang="{code}" lang="{code}" data-lang="{code}"{cur}>{label}</a>'

    return (
        '<nav class="lang-switch" aria-label="Language / 언어">'
        + opt("en", "EN")
        + '<span class="lang-sep" aria-hidden="true">/</span>'
        + opt("ko", "KO")
        + "</nav>"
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
    lang = _lang(ctx)
    base = ctx["base"]
    site = _site(lang)
    canonical = canonical or (base + path)
    og_title = og_title or title
    og_description = og_description or description
    og_image = base + (og_image_path or "/og.png")
    robots = "noindex,nofollow" if noindex else "index,follow"
    ld = ""
    if json_ld:
        ld_json = json.dumps(json_ld, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        ld = f'<script type="application/ld+json">{ld_json}</script>'

    # hreflang alternates: same clean path with explicit ?lang=
    clean = path.split("?", 1)[0]
    qsep = "&" if "?" in path else "?"
    alt_en = base + path + (qsep + "lang=en" if "lang=" not in path else "")
    alt_ko = base + path + (qsep + "lang=ko" if "lang=" not in path else "")
    if "lang=" in path:
        parts = []
        for pair in path.split("?", 1)[1].split("&"):
            if pair and not pair.startswith("lang="):
                parts.append(pair)
        clean_q = "&".join(parts)
        alt_en = base + clean + "?" + (clean_q + "&" if clean_q else "") + "lang=en"
        alt_ko = base + clean + "?" + (clean_q + "&" if clean_q else "") + "lang=ko"
    ctx.setdefault("page_path", path)

    return f"""<!doctype html>
<html lang="{i18n.HTML_LANG[lang]}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{_e(title)}</title>
<meta name="description" content="{_e(description)}">
<meta name="robots" content="{robots}">
<link rel="canonical" href="{_e(canonical)}">
<link rel="alternate" hreflang="en" href="{_e(alt_en)}">
<link rel="alternate" hreflang="ko" href="{_e(alt_ko)}">
<link rel="alternate" hreflang="x-default" href="{_e(alt_en)}">
<meta property="og:site_name" content="{_e(site['name'])}">
<meta property="og:type" content="{_e(og_type)}">
<meta property="og:locale" content="{i18n.OG_LOCALE[lang]}">
<meta property="og:locale:alternate" content="{i18n.OG_LOCALE['ko' if lang == 'en' else 'en']}">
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
    lang = _lang(ctx)
    site = _site(lang)
    brand_tag = "h1" if home else "p"
    meta_left = _t(lang, f"Taste trial record · Issue No. {ctx.get('issue_no', '1')}", f"취향 재판 기록 · 제 {ctx.get('issue_no', '1')}호")
    brand_aria = _e(site['name']) + (" 홈" if lang == "ko" else " home")
    return f"""<a class="skip-link" href="#main">{_t(lang, "Skip to content", "본문으로 건너뛰기")}</a>
<header class="mast">
  <div class="mast-meta">
    <span>{_e(meta_left)}</span>
    <time datetime="{_e(ctx.get('today_iso', ''))}">{_e(ctx.get('today_label', ''))}</time>
  </div>
  <div class="mast-main">
    <a class="brand" href="/" aria-label="{brand_aria}">
      {SEAL_SVG}
      <span class="brand-text">
        <{brand_tag} class="brand-kor">{_e(site['name'])}</{brand_tag}>
        <span class="brand-sub">{SITE_SUB}</span>
      </span>
    </a>
    <div class="mast-side">
      {_lang_switch(ctx)}
      <nav class="mast-nav" aria-label="{_t(lang, "Main menu", "주요 메뉴")}">
        <a href="/#categories">{_t(lang, "Categories", "카테고리")}</a>
        <a href="/#rules">{_t(lang, "Rules", "재판 규칙")}</a>
        <a href="/#my-log">{_t(lang, "My verdicts", "내 판결 기록")}</a>
      </nav>
    </div>
  </div>
  <div class="mast-rule" aria-hidden="true"></div>
</header>"""


def footer(ctx: dict, *, week: str | None = None, methodology: str | None = None) -> str:
    lang = _lang(ctx)
    week = week or ctx.get("week")
    methodology = methodology or ctx.get("methodology")
    week_txt = i18n.week_label(lang, week)
    method_txt = i18n.method_label(lang, methodology)
    models = ctx.get("models") or []
    panel = ""
    if models:
        names = " · ".join(_e(m) for m in models[:6])
        panel = f'<p class="foot-panel">{_t(lang, f"Panel of {len(models)} AI services measured", f"측정 패널 {len(models)}곳")}: {names}</p>'
    idx_label = _t(lang, "English index (language=en)", "한국어 인덱스(language=ko)") if lang == "en" else "한국어 인덱스(language=ko)"
    notes = _t(
        lang,
        "GenRank.com ranks are built by asking AI services the same questions and counting the brands mentioned in their answers. Blind Verdict Court is an independent project and is not operated or endorsed by GenRank.com; every screen that shows ranks or scores also shows the matching GenRank.com page and edition week.",
        "GenRank.com 순위는 AI 서비스에 같은 질문을 던져 답변에 언급된 브랜드를 집계한 결과입니다. 이 재판소는 GenRank.com이 운영하거나 보증하지 않는 별도 서비스이며, 순위와 점수를 보여 주는 모든 화면에 해당 GenRank.com 페이지와 측정 주를 함께 적습니다.",
    )
    contest = _t(lang, "GenRank.com contest", "GenRank.com 공모전")
    terms = _t(lang, "Data usage", "데이터 이용 안내")
    sitemap = _t(lang, "Sitemap", "사이트맵")
    # v2.3: visible footer navigation — confirms one route per page kind:
    # / · /c/{key} · /e/{slug} · /q/{slug} · /r/{key} · /vs/{key} · /robots.txt · /sitemap.xml
    nav_items = [
        ("/", _t(lang, "Today's court", "오늘의 법정")),
        ("/#discovery", _t(lang, "Insights", "이 법정만의 발견")),
        ("/#categories", _t(lang, "Categories", "카테고리")),
        ("/#rules", _t(lang, "Rules", "재판 규칙")),
        ("/#my-log", _t(lang, "My verdicts", "내 판결 기록")),
        ("/robots.txt", "robots.txt"),
        ("/sitemap.xml", sitemap),
    ]
    foot_nav = " · ".join(f'<a href="{_e(href)}">{_e(label)}</a>' for href, label in nav_items)
    return f"""<footer class="foot" id="site-foot">
  <div class="foot-grid">
    <div class="foot-attrib">
      <p class="attrib"><a href="{GENRANK_HOME}" target="_blank" rel="noopener">{_e(i18n.ATTR[lang])}</a></p>
      <p class="foot-week">{_e(week_txt)} · {_e(method_txt)} · {_e(idx_label)}</p>
    </div>
    <div class="foot-notes">
      <p>{_e(notes)}</p>
      {panel}
      <nav class="foot-nav" aria-label="{_t(lang, "Site directory", "사이트 길잡이")}">{foot_nav}</nav>
      <p class="foot-links"><a href="https://www.genrank.com/ko-kr/contest" target="_blank" rel="noopener">{_e(contest)}</a> · <a href="https://www.genrank.com/terms#data-license" target="_blank" rel="noopener">{_e(terms)}</a> · <a href="/sitemap.xml">{_e(sitemap)}</a></p>
    </div>
  </div>
</footer>"""


# --------------------------------------------------------------------------- #
# court stage (blind, playable, image cards)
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


def _option_html(ent: dict, side: str, lang: str) -> str:
    img = ent.get("img") or {}
    src = img.get("src") or img.get("art") or ""
    art = img.get("art") or src
    fit = img.get("fit") or "cover"
    credit = img.get("credit") or ""
    key = _t(lang, "A" if side == "a" else "B", "가" if side == "a" else "나")
    stamp = _t(lang, "PICK", "선택")
    # v2.2 image-first framing: contain -> tight editorial mat (100% of the face/group
    # visible); cover is reserved for wide-enough landscape photos and gets top-biased
    # object-position. The credit is a tiny caption below the photo, never over the subject.
    if fit == "contain":
        art_cls = "option-art has-mat"
        img_cls = "option-img is-contain"
    else:
        art_cls = "option-art"
        img_cls = "option-img is-portrait-safe"
    credit_html = f'<span class="option-credit">{_e(credit)}</span>' if credit else ""
    return (
        f'<button type="button" class="option" data-side="{side}">'
        f'<span class="{art_cls}">'
        f'<img class="{img_cls}" src="{_e(src)}" data-art="{_e(art)}" alt="{_e(ent["name"])}" width="800" height="600" loading="eager" decoding="async">'
        f'<span class="option-key" aria-hidden="true">{_e(key)}</span>'
        f'<span class="option-stamp" aria-hidden="true">{_e(stamp)}</span>'
        f"</span>"
        f'<span class="option-body">'
        f'<span class="option-name">{_e(ent["name"])}</span>'
        f"{credit_html}"
        f"</span>"
        f"</button>"
    )


def _stake_bar(lang: str = "ko") -> str:
    """v2.4 Confidence Stake / 판결 베팅 — fast 1-tap toggle right under the duel cards."""
    en = _lang(lang) == "en"
    label = "Confidence stake" if en else "판결 베팅"
    opts = [
        ("1", "1×", "Normal" if en else "보통", "×1 normal" if en else "×1 보통"),
        ("2", "2×", "Sure" if en else "확신", "×2 sure" if en else "×2 확신"),
        ("3", "3×", "All-in" if en else "올인", "×3 all-in" if en else "×3 올인"),
    ]
    btns = []
    for val, mult, sub, aria in opts:
        on = " is-on" if val == "1" else ""
        checked = "true" if val == "1" else "false"
        btns.append(
            f'<button type="button" class="stake-btn{on}" data-stake="{val}" role="radio" aria-checked="{checked}" aria-label="{_e(aria)}">'
            f'<strong class="mono">{_e(mult)}</strong><span class="stake-sub">{_e(sub)}</span></button>'
        )
    return (
        f'<div class="stake-bar" data-stake-bar role="radiogroup" aria-label="{_e(label)}">'
        f'<span class="stake-label mono">{_e(label)}</span>' + "".join(btns) + "</div>"
    )


def _sound_toggle(lang: str = "ko") -> str:
    en = _lang(lang) == "en"
    on_l, off_l = ("Sound on", "Sound off") if en else ("소리 켜짐", "소리 꺼짐")
    aria = "Sound on/off" if en else "소리 켜기/끄기"
    return (
        f'<button type="button" class="sound-toggle" data-sound-toggle aria-pressed="true" aria-label="{_e(aria)}" '
        f'data-on="{_e(on_l)}" data-off="{_e(off_l)}">{_e(on_l)}</button>'
    )


def court_hook(ctx: dict) -> str:
    """v2.4 compact 1-line opening hook — sits between the masthead and the duel."""
    lang = _lang(ctx)
    return (
        '<p class="court-hook" data-hero-hook>'
        + _e(_t(lang, "Pick blind — the 6-AI leaderboard prints on your receipt", "순위 없이 고르면 AI 6곳 순위가 영수증으로 나옵니다"))
        + "</p>"
    )


def render_initial_stage(bracket_public: dict, lang: str = "ko") -> str:
    m0 = bracket_public["matchups"][0]
    rounds = bracket_public["rounds"]
    round_txt = _t(lang, f"Round 1 / {rounds}", f"제 1 / {rounds} 회")
    blind_txt = _t(lang, "Rankings hidden", "순위 비공개")
    vs_txt = _t(lang, "VS", "대")
    return f"""<div class="stage" data-stage>
  <div class="stage-top">
    <span class="round-label mono">{_e(round_txt)}</span>
    <span class="blind-tag">{_e(blind_txt)}</span>
  </div>
  <div class="duel">
    {_option_html(m0['a'], 'a', lang)}
    <span class="duel-vs" aria-hidden="true">{_e(vs_txt)}</span>
    {_option_html(m0['b'], 'b', lang)}
  </div>
  {_stake_bar(lang)}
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
    blind: dict | None = None,
    heading_tag: str = "h1",
    lang: str = "ko",
) -> str:
    rival_attr = ""
    if rival:
        rival_attr = ' data-rival="' + _e(json.dumps(rival, ensure_ascii=False, separators=(",", ":"))) + '"'
    blind_attr = ""
    if blind:
        # v2.4 BLIND challenge: the challenger's name is shown, never the picks.
        blind_attr = ' data-blind-challenge="1" data-blind-name="' + _e(blind.get("fn") or "") + '"'

    if bracket_public:
        body = render_initial_stage(bracket_public, lang)
        hint = _t(
            lang,
            "Ranks and scores stay hidden until the end. Tap the side that pulls you in — keys 1/2 or ←/→ work too.",
            "순위와 점수는 끝까지 숨겨져 있습니다. 끌리는 쪽을 누르세요. 숫자키 1·2 또는 ←·→ 키로도 고를 수 있습니다.",
        )
    else:
        msg = court_error or _t(lang, "The bracket for this category could not be loaded right now.", "지금은 이 카테고리의 대진표를 불러오지 못했습니다.")
        body = f"""<div class="court-error" role="alert">
  <p class="court-error-title">{_t(lang, "Could not open the bracket", "대진표를 열지 못했습니다")}</p>
  <p>{_e(msg)}</p>
  <p class="court-error-links"><a class="link-arrow" href="{_e(C.local_category_path(category['key']))}">{_t(lang, "Try again →", "다시 시도 →")}</a> <a class="link-arrow" href="/#categories">{_t(lang, "Pick another category →", "다른 카테고리 고르기 →")}</a></p>
</div>"""
        hint = _t(lang, "As soon as data comes back you can start the trial right here.", "데이터가 돌아오면 이 자리에서 바로 재판을 시작할 수 있습니다.")

    noscript = _t(
        lang,
        "Turn on JavaScript to play the trial. The two names of the first duel are already printed above.",
        "재판을 진행하려면 브라우저의 자바스크립트를 켜 주세요. 첫 대결의 두 이름은 위에 그대로 적혀 있습니다.",
    )
    return f"""<section class="court" id="court" data-court data-category="{_e(category['key'])}" data-seed="{int(seed)}" data-rounds="{int(rounds)}" data-mode="{_e(mode)}" data-lang="{_e(lang)}"{rival_attr}{blind_attr}>
  <header class="court-head">
    <div class="court-top">
      <p class="kicker">{_e(kicker)}</p>
      {_sound_toggle(lang)}
    </div>
    <{heading_tag} class="court-title">{title_html}</{heading_tag}>
    <p class="court-sub">{sub_html}</p>
  </header>
  <div class="court-body" data-court-body>
{body}
  </div>
  <p class="court-hint">{_e(hint)}</p>
  <noscript><p class="notice">{_e(noscript)}</p></noscript>
  <div class="sr-only" aria-live="polite" data-announcer></div>
</section>"""


def court_error_panel(message: str, lang: str = "ko") -> str:
    return f"""<div class="court-error" role="alert">
  <p class="court-error-title">{_t(lang, "Could not open the bracket", "대진표를 열지 못했습니다")}</p>
  <p>{_e(message)}</p>
 </div>"""


# --------------------------------------------------------------------------- #
# receipt (SSR for /r/ pages and returned as receipt_html by POST /api/verdict)
# --------------------------------------------------------------------------- #
def _delta_block(champ: dict, lang: str = "ko") -> str:
    mov = champ.get("movement") or {}
    direction = mov.get("direction", "new")
    prev = champ.get("previous_rank")
    rank = champ["rank"]
    if direction in ("up", "down"):
        detail = _t(lang, f"last week #{prev} → this week #{rank}", f"전주 {prev}위 → 이번 주 {rank}위")
    elif direction == "same":
        detail = _t(lang, f"still #{prev} as last week", f"전주 {prev}위 그대로")
    else:
        detail = _t(lang, "not on last week's leaderboard", "지난주 순위표에 없던 이름")
    return f'<p class="r-delta delta-{_e(direction)}"><span class="delta-arrow" aria-hidden="true">{_e(mov.get("arrow", "—"))}</span> {_e(mov.get("label", ""))} <span class="delta-detail">{_e(detail)}</span></p>'


def _meter(rounds: int, detail: list, lang: str = "ko") -> str:
    pips = []
    for r in detail:
        cls = "meter-pip is-upset" if r["upset"] else "meter-pip is-concord"
        label = _t(lang, "Upset", "반란") if r["upset"] else _t(lang, "Aligned", "순응")
        rnd = _t(lang, f"Round {r['round']} {label}", f"{r['round']}회 {label}")
        pips.append(f'<span class="{cls}" title="{_e(rnd)}"></span>')
    conc = sum(1 for r in detail if r["concordant"])
    aria = _t(lang, f"Aligned in {conc} of {rounds} rounds", f"{rounds}회 중 {conc}회 순응")
    return f'<div class="meter" role="img" aria-label="{_e(aria)}">{"".join(pips)}</div>'


def _rounds_html(verdict: dict, lang: str = "ko") -> str:
    rows = []
    for r in verdict["rounds_detail"]:
        p, o = r["picked"], r["other"]
        stake = int(r.get("stake") or 1)
        pts = int(r.get("conviction_points") or 0)
        if r["upset"]:
            if stake > 1:
                tag = f'<span class="tag tag-upset">{_t(lang, "Upset", "반란")} +{r["gap"]}×{stake}={pts}</span>'
            else:
                tag = f'<span class="tag tag-upset">{_t(lang, "Upset", "반란")} +{r["gap"]}</span>'
            cls = "round-row is-upset"
        else:
            tag = f'<span class="tag tag-concord">{_t(lang, "Aligned", "순응")}</span>'
            if stake > 1:
                tag += f' <span class="tag tag-stake mono">×{stake}</span>'
            cls = "round-row is-concord"
        stake_attr = f' data-stake="{stake}"'
        pick_mark = _t(lang, "Pick", "택")
        other_mark = _t(lang, "VS", "대")
        rank_txt = lambda n: _t(lang, f"#{n}", f"{n}위")
        aria_g = _t(lang, "on GenRank.com", "GenRank.com에서")
        rows.append(
            f"""<li class="{cls}"{stake_attr}>
  <span class="round-no mono">{r['round']:02d}</span>
  <div class="round-pair">
    <p class="round-picked"><span class="mark mark-pick" aria-label="{_e(_t(lang, "picked", "고른 쪽"))}">{_e(pick_mark)}</span> <a href="{_e(p['entity_path'])}">{_e(p['name'])}</a> <span class="rank mono">{_e(rank_txt(p['rank']))}</span> <a class="rn-mini" href="{_e(p['genrank_url'])}" target="_blank" rel="noopener" aria-label="{_e(aria_g)} {_e(p['name'])}">GenRank ↗</a></p>
    <p class="round-other"><span class="mark mark-other" aria-label="{_e(_t(lang, "other", "상대"))}">{_e(other_mark)}</span> <a href="{_e(o['entity_path'])}">{_e(o['name'])}</a> <span class="rank mono">{_e(rank_txt(o['rank']))}</span> <a class="rn-mini" href="{_e(o['genrank_url'])}" target="_blank" rel="noopener" aria-label="{_e(aria_g)} {_e(o['name'])}">GenRank ↗</a></p>
  </div>
  {tag}
</li>"""
        )
    return "".join(rows)


def _duel_html(duel: dict, lang: str = "ko") -> str:
    if not duel or not duel.get("ok"):
        return ""
    me, them = duel["me"], duel["rival"]
    cls = {"me": "duel-me", "rival": "duel-rival", "draw": "duel-draw"}.get(duel["winner"], "duel-draw")
    rank_txt = lambda n: _t(lang, f"#{n}", f"{n}위")
    aria_g = _t(lang, "on GenRank.com", "GenRank.com에서")
    return f"""<section class="duelbox {cls}" aria-label="{_e(_t(lang, "Challenger result", "도전자 대결 결과"))}">
  <p class="r-label">{_t(lang, "Same bracket · challenger duel", "같은 대진표 도전자 대결")}</p>
  <div class="duelbox-grid">
    <div class="duelbox-side">
      <p class="duelbox-who">{_t(lang, "Me", "나")}</p>
      <p class="duelbox-name">{_e(me['champion']['name'])}</p>
      <p class="duelbox-meta mono">{_e(rank_txt(me['champion']['rank']))} · {_t(lang, "AI compliance", "AI 순응도")} {me['ai_compliance_pct']}% · <a class="rn-mini" href="{_e(me['champion']['genrank_url'])}" target="_blank" rel="noopener" aria-label="{_e(aria_g)} {_e(me['champion']['name'])}">GenRank ↗</a></p>
    </div>
    <span class="duelbox-vs" aria-hidden="true">{_e(_t(lang, "VS", "대"))}</span>
    <div class="duelbox-side">
      <p class="duelbox-who">{_t(lang, "Challenger", "도전자")} {_e(duel['by'])}</p>
      <p class="duelbox-name">{_e(them['champion']['name'])}</p>
      <p class="duelbox-meta mono">{_e(rank_txt(them['champion']['rank']))} · {_t(lang, "AI compliance", "AI 순응도")} {them['ai_compliance_pct']}% · <a class="rn-mini" href="{_e(them['champion']['genrank_url'])}" target="_blank" rel="noopener" aria-label="{_e(aria_g)} {_e(them['champion']['name'])}">GenRank ↗</a></p>
    </div>
  </div>
  <p class="duelbox-verdict"><strong>{_e(duel['headline'])}</strong> · {_e(duel['detail'])}</p>
</section>"""


def _reversal_html(rev: dict | None, lang: str = "ko") -> str:
    """v2.4 dramatic reversal headline on the receipt — grounded in real API numbers."""
    if not isinstance(rev, dict) or not rev.get("ok"):
        return ""
    dramatic = bool(rev.get("dramatic"))
    cls = "reversal is-dramatic" if dramatic else "reversal"
    ev = "".join(f"<li>{_e(x)}</li>" for x in (rev.get("evidence") or []))
    return f'''<section class="{cls}" data-reversal data-kind="{_e(rev.get('kind'))}" aria-label="{_e(_t(lang, "Reversal headline", "역전 헤드라인"))}">
  <p class="reversal-tag mono">{_t(lang, "REVERSAL HEADLINE · REAL DATA", "역전 헤드라인 · 실제 데이터")}</p>
  <p class="reversal-headline">{_e(rev.get('headline') or '')}</p>
  <p class="reversal-sub">{_e(rev.get('sub') or '')}</p>
  <ul class="reversal-evidence">{ev}</ul>
</section>'''


def _handoff_html(category_key: str, name: str, lang: str = "ko") -> str:
    """v2.4 map / shopping / search handoff links next to the GenRank source line."""
    h = C.handoff_links(category_key, name, lang)
    en = _lang(lang) == "en"
    kicker = "Check it for real" if en else "실제로 확인하기"
    kind_word = {
        "place": ("maps handoff" if en else "지도 연결"),
        "product": ("shopping handoff" if en else "쇼핑 연결"),
        "search": ("search handoff" if en else "검색 연결"),
    }[h["kind"]]
    links = " · ".join(
        f'<a class="handoff-link" data-handoff-provider="{_e(l["id"])}" href="{_e(l["url"])}" target="_blank" rel="noopener">{_e(l["label"])} ↗</a>'
        for l in h["links"]
    )
    return (
        f'<p class="r-handoff" data-handoff="{_e(h["kind"])}">'
        f'<span class="handoff-kicker mono">{_e(kicker)} · {_e(kind_word)}</span> {links}'
        f' <span class="handoff-note">{_e(h["note"])}</span></p>'
    )


def _threeway_html(tw: dict | None, lang: str = "ko", *, compact: bool = False, sample: bool = False) -> str:
    """v2.4 3-way courtroom showdown: 나 vs 친구 vs AI 6곳."""
    if not isinstance(tw, dict) or not tw.get("ok"):
        return ""
    en = _lang(lang) == "en"
    me, them, ai = tw["me"], tw["rival"], tw.get("ai") or {}
    name_f = tw.get("by") or ("Friend" if en else "친구")
    name_me = tw.get("me_name") or ("You" if en else "나")
    rounds = int(tw.get("rounds") or 0)
    agree = tw.get("agreement") or {}
    winner = tw.get("winner")
    cls = {"me": "tw-win-me", "rival": "tw-win-rival", "draw": "tw-draw"}.get(winner, "tw-draw")
    rank_txt = lambda n: _t(lang, f"#{n}", f"{n}위")
    rebeller = tw.get("rebeller_label") or ""

    def ai_meta() -> str:
        bits = [f'{_t(lang, "GenRank #1", "GenRank 1위")} · {_t(lang, "score", "점수")} {ai.get("score")}']
        if ai.get("grounded") == "per_model" and ai.get("panel"):
            bits.append(
                _t(
                    lang,
                    f'{ai.get("backed_for_me")} of {ai.get("panel")} models back my #1 {ai.get("champion_name") or me["champion"]["name"]}',
                    f'내 1위 {ai.get("champion_name") or me["champion"]["name"]}에게 AI {ai.get("panel")}곳 중 {ai.get("backed_for_me")}곳 지지',
                )
            )
        return " · ".join(bits)

    rounds_html = ""
    if not compact:
        rlis = []
        for i in range(rounds):
            a = me["rounds"][i]
            b = them["rounds"][i]
            same = bool((agree.get("per_round") or [False] * rounds)[i])

            def flag(row: dict) -> str:
                st = int(row.get("stake") or 1)
                if row.get("upset"):
                    return f'<span class="tag tag-upset">{_t(lang, "Upset", "반란")} +{row.get("gap")}' + (f"×{st}" if st > 1 else "") + "</span>"
                return f'<span class="tag tag-concord">{_t(lang, "Aligned", "순응")}</span>' + (f' <span class="tag tag-stake mono">×{st}</span>' if st > 1 else "")

            rlis.append(
                f'<li class="tw-round {"is-same" if same else "is-diff"}">'
                f'<span class="tw-rno mono">{i + 1:02d}</span>'
                f'<div class="tw-rcell tw-rme"><span class="tw-rwho">{_e(name_me)}</span> <strong>{_e(a["picked"]["name"])}</strong> <span class="mono">{_e(rank_txt(a["picked"]["rank"]))}</span> {flag(a)}</div>'
                f'<div class="tw-rcell tw-rfriend"><span class="tw-rwho">{_e(name_f)}</span> <strong>{_e(b["picked"]["name"])}</strong> <span class="mono">{_e(rank_txt(b["picked"]["rank"]))}</span> {flag(b)}</div>'
                f'<span class="tw-same">{_t(lang, "same pick", "같은 선택") if same else _t(lang, "different pick", "다른 선택")}</span>'
                "</li>"
            )
        rounds_html = f'<ol class="tw-rounds" aria-label="{_e(_t(lang, "Round by round, me vs friend", "라운드별 나 vs 친구"))}">{"".join(rlis)}</ol>'

    kicker = _t(lang, "3-WAY REVERSAL COURT · CHALLENGER DUEL · ME vs FRIEND vs 6 AI PANELS", "3자 역전 법정 · 도전자 대결 · 나 vs 친구 vs AI 6곳")
    if sample:
        kicker = _t(lang, "3-WAY REVERSAL COURT · CHALLENGER DUEL · SAMPLE (REAL DATA)", "3자 역전 법정 · 도전자 대결 · 샘플 (실제 데이터)")
    elif compact:
        pass

    col_friend = _t(lang, "Friend", "친구")
    col_ai = _t(lang, "6 AI panels", "AI 6곳")

    stats = (
        '<dl class="tw-stats">'
        f'<div><dt>{_t(lang, f'Round agreement ({name_me} ↔ {name_f})', f'라운드별 일치율 ({name_me} ↔ {name_f})')}</dt>'
        f'<dd class="mono">{agree.get("same", 0)}/{rounds} ({agree.get("pct", 0)}%)</dd></div>'
        f'<div><dt>{_t(lang, "Who rebelled harder against the AI consensus", "누가 더 AI에 반란했나")}</dt>'
        f'<dd>{_e(rebeller)} <span class="mono">({_t(lang, "upsets", "반란")} {me["upsets"]} : {them["upsets"]})</span></dd></div>'
        f'<div><dt>{_t(lang, "Stake-weighted conviction score (rebellion)", "확신 베팅 반란 점수")}</dt>'
        f'<dd class="mono">{_e(name_me)} {me["rebellion_score"]}{_t(lang, " pts", "점")} (×{me["stake_total"]}) · {_e(name_f)} {them["rebellion_score"]}{_t(lang, " pts", "점")} (×{them["stake_total"]})</dd></div>'
        f'<div><dt>{_t(lang, "AI compliance", "AI 순응도")}</dt>'
        f'<dd class="mono">{_e(name_me)} {me["ai_compliance_pct"]}% · {_e(name_f)} {them["ai_compliance_pct"]}% · AI #{ai.get("rank", 1)} {_e(ai.get("name") or "")}</dd></div>'
        '</dl>'
    )

    rematch = tw.get("rematch_path") or ""
    cta_label = (
        _t(lang, "Send a rematch challenge on this bracket →", "같은 대진표로 재대결 도전장 보내기 →")
        if not sample
        else _t(lang, "Open this bracket as a friend challenge →", "이 대진표로 친구 도전장 열기 →")
    )
    cta = f'<p class="tw-rematch"><a class="btn btn-stamp" data-action="rematch" href="{_e(rematch)}">{_e(cta_label)}</a></p>' if rematch else ""

    return f'''<section class="threeway {cls}{' is-compact' if compact else ''}" data-threeway data-winner="{_e(winner)}" aria-label="{_e(_t(lang, "3-way showdown: me vs friend vs 6 AI panels", "3자 역전 법정: 나 vs 친구 vs AI 6곳"))}">
  <p class="r-label">{_e(kicker)}</p>
  <h3 class="threeway-headline">{_e(tw.get('headline') or '')}</h3>
  <p class="threeway-detail">{_e(tw.get('detail') or '')}</p>
  <div class="threeway-grid">
    <div class="tw-side tw-me">
      <p class="tw-who mono">{_e(name_me)}</p>
      <p class="tw-name">{_e(me['champion']['name'])}</p>
      <p class="tw-meta mono">{_e(rank_txt(me['champion']['rank']))} · {_t(lang, "AI compliance", "AI 순응도")} {me['ai_compliance_pct']}% · {_t(lang, "rebellion", "반란")} {me['rebellion_score']}{_t(lang, " pts", "점")}</p>
    </div>
    <span class="tw-vs" aria-hidden="true">{_e(_t(lang, "VS", "대"))}</span>
    <div class="tw-side tw-friend">
      <p class="tw-who mono">{_e(col_friend)} {_e(name_f)}</p>
      <p class="tw-name">{_e(them['champion']['name'])}</p>
      <p class="tw-meta mono">{_e(rank_txt(them['champion']['rank']))} · {_t(lang, "AI compliance", "AI 순응도")} {them['ai_compliance_pct']}% · {_t(lang, "rebellion", "반란")} {them['rebellion_score']}{_t(lang, " pts", "점")}</p>
    </div>
    <span class="tw-vs" aria-hidden="true">{_e(_t(lang, "VS", "대"))}</span>
    <div class="tw-side tw-ai">
      <p class="tw-who mono">{_e(col_ai)}</p>
      <p class="tw-name">{_e(ai.get('name') or '')}</p>
      <p class="tw-meta mono">{_e(ai_meta())}</p>
    </div>
  </div>
  {stats}
  {rounds_html}
  {cta}
</section>'''


def render_receipt(verdict: dict, *, base: str = "") -> str:
    lang = verdict.get("lang") or "ko"
    cat = verdict["category"]
    champ = verdict["champion"]
    v = verdict["verdict"]
    rounds = verdict["rounds"]
    pct = verdict["ai_compliance_pct"]
    week = cat.get("week_start")
    method = cat.get("methodology_version")
    cat_name = cat.get("name") or cat.get("name_ko") or cat.get("key")
    week_txt = i18n.week_label(lang, week)
    method_txt = i18n.method_label(lang, method)
    total_txt = _t(lang, f"of {cat['total']} ranked", f"전체 {cat['total']}개 중") if cat.get("total") else ""
    genrank_e = champ["genrank_url"]
    genrank_c = cat["genrank_url"]
    rank_txt = _t(lang, f"#{champ['rank']}", f"{champ['rank']}위")
    score_txt = _t(lang, f"score {champ['score']}", f"점수 {champ['score']}")
    top_entity = verdict.get("top_entity")
    top_line = ""
    if top_entity:
        top_line = (
            f'<p class="r-ai-top">{_t(lang, "AI overall #1 in this category: ", "이 카테고리 AI 종합 1위: ")}'
            f'<a href="{_e(top_entity["entity_path"])}">{_e(top_entity["name"])}</a> '
            f'<span class="mono">({_e(_t(lang, "#" + str(top_entity["rank"]), str(top_entity["rank"]) + "위"))} · {top_entity["score"]})</span></p>'
        )
    view_champ = _t(lang, f"View {champ['name']} on GenRank.com →", f"GenRank.com에서 {champ['name']} 보기 →")
    view_cat = _t(lang, f"See the full {cat_name} ranking on GenRank.com →", f"GenRank.com에서 {cat_name} 전체 순위 보기 →")
    disclaimer = _t(
        lang,
        "GenRank.com ranks aggregate brand mentions in answers from 6 AI services. Blind Verdict Court is independent from GenRank.com.",
        "GenRank.com 순위는 AI 서비스 6곳의 답변에서 브랜드 언급을 집계한 결과이며, 이 재판소는 GenRank.com과 별개입니다.",
    )
    return f"""<div class="receipt-wrap" data-receipt-wrap>
<article class="receipt" data-receipt aria-label="{_e(cat_name)} {_e(_t(lang, "blind verdict receipt", "블라인드 판결 영수증"))}">
  <header class="receipt-top">
    <p class="receipt-court">{_e(_site(lang)['name'])}</p>
    <p class="receipt-doc mono">{_t(lang, "VERDICT RECEIPT · BLIND VERDICT COURT", "판결 영수증 · BLIND VERDICT RECEIPT")}</p>
    <p class="receipt-no mono">NO. {_e(verdict['receipt_no'])}</p>
  </header>
  <hr class="dash">
  <dl class="receipt-meta">
    <div><dt>{_t(lang, "Category", "카테고리")}</dt><dd>{_e(cat_name)}</dd></div>
    <div><dt>{_t(lang, "Edition week", "측정 주")}</dt><dd class="mono">{_e(week or _t(lang, "checking", "확인 중"))}</dd></div>
    <div><dt>{_t(lang, "Methodology", "방법론")}</dt><dd class="mono">{_e(method_txt or _t(lang, "checking", "확인 중"))}</dd></div>
    <div><dt>{_t(lang, "Bracket", "대진표")}</dt><dd class="mono">#{verdict['seed']} · {_t(lang, f"{rounds} rounds", f"{rounds}전 {rounds}선")}</dd></div>
    <div><dt>{_t(lang, "Issued", "판결 시각")}</dt><dd class="mono">{_e(verdict['issued_at'])}</dd></div>
    {f'<div><dt>{_t(lang, "Challenger", "도전자")}</dt><dd>{_e(verdict.get("by"))}</dd></div>' if verdict.get('by') else ''}
  </dl>
  <hr class="dash">
  <section class="receipt-hero">
    <p class="r-label">{_t(lang, "Your blind #1", "당신의 블라인드 1위")}</p>
    <p class="r-champion"><a href="{_e(champ['entity_path'])}">{_e(champ['name'])}</a></p>
    <p class="r-rank"><strong>{_e(rank_txt)}</strong> <span class="r-total">{_e(total_txt)}</span> <span class="r-score mono">{_e(score_txt)}</span></p>
    {_delta_block(champ, lang)}
    {top_line}
    <p class="r-links"><a class="link-arrow" href="{_e(genrank_e)}" target="_blank" rel="noopener">{_e(view_champ)}</a></p>
  </section>
  <hr class="dash">
  <section class="verdict" aria-label="{_e(_t(lang, "Verdict", "판정"))}">
    <div class="stamp stamp-{_e(v['tier'])}">
      <span class="stamp-judge">{_t(lang, "Trial closed", "재판 완료")}</span>
      <span class="stamp-title">{_e(v['title'])}</span>
      <span class="stamp-sub mono">{_e(v['stamp'])} · {_t(lang, "AI compliance", "AI 순응도")} {pct}% · {_t(lang, "rebellion", "반란")} {(verdict.get('conviction') or {}).get('rebellion_score', 0)}{_t(lang, " pts", "점")}</span>
    </div>
    <p class="verdict-comment">{_e(v['comment'])}</p>
    <div class="verdict-meter">
      <p class="r-label">{_t(lang, "AI compliance", "AI 순응도")} <strong class="mono">{pct}%</strong> <span class="mono">({verdict['concordant']} / {rounds}{_t(lang, " rounds", "회")})</span> · {_t(lang, "stake total", "확신 베팅 합계")} <strong class="mono">×{(verdict.get('conviction') or {}).get('stake_total', 1)}</strong></p>
      {_meter(rounds, verdict['rounds_detail'], lang)}
      <p class="verdict-formula">{_t(lang, "AI compliance = share of rounds where you picked the higher-ranked GenRank.com brand. The other rounds count as upsets against the leaderboard.", "AI 순응도 = 둘 중 GenRank.com 순위가 더 높은 브랜드를 고른 비율. 남은 횟수는 순위표를 거스른 반란으로 셉니다.")} {_t(lang, "Rebellion score = Σ stake (×1/×2/×3) × rank gap over upset rounds.", "반란 점수 = 반란 라운드의 (순위차 × 베팅 배수 1·2·3) 합계입니다.")}</p>
    </div>
    <p class="verdict-foot">{_e(v['footnote'])}</p>
  </section>
  {_reversal_html(verdict.get('reversal'), lang)}
  <hr class="dash">
  <section class="receipt-rounds" aria-label="{_e(_t(lang, "Round by round", "라운드별 판정"))}">
    <p class="r-label">{_t(lang, "Round by round", "라운드별 판정")}</p>
    <ol class="rounds">
      {_rounds_html(verdict, lang)}
    </ol>
  </section>
  {_threeway_html(verdict.get('threeway'), lang) or _duel_html(verdict.get('duel'), lang)}
  <hr class="dash">
  <footer class="receipt-foot">
    <p class="receipt-attrib"><strong>{_e(i18n.ATTR[lang])}</strong></p>
    {_handoff_html(cat['key'], champ['name'], lang)}
    <p class="mono">{_e(week_txt)} · {_e(method_txt)}</p>
    <p><a class="link-arrow" href="{_e(genrank_c)}" target="_blank" rel="noopener">{_e(view_cat)}</a></p>
    <p class="receipt-disclaim">{_e(disclaimer)}</p>
    {barcode_svg(verdict['receipt_no'])}
    <p class="receipt-tail mono">[{_e(verdict['picks'])}] · #{verdict['seed']} · {_e(cat['key'])}</p>
  </footer>
</article>
{_torn_edge()}
</div>"""


def _checklist_text(verdict: dict) -> str:
    """3-line plain-text checklist for notes/chat: pick, rank + AI backing, source link."""
    lang = verdict.get("lang") or "ko"
    cat = verdict["category"]
    cat_name = cat.get("name") or cat.get("name_ko") or cat.get("key") or ""
    champ = verdict["champion"]
    total = champ.get("total") or cat.get("total") or ""
    score = champ.get("score")
    jury = verdict.get("jury") or {}
    tally = jury.get("tally") or {}
    panel_n = int(tally.get("panel") or 0)
    backed = int(tally.get("backed") or 0)
    dissent = int(tally.get("dissent") or 0)
    if jury.get("grounded") == "per_model" and panel_n:
        backing = _t(
            lang,
            f"AI jury {backed}/{panel_n} backed, {dissent} dissent",
            f"AI 배심원 {panel_n}명 중 {backed}명 지지 · {dissent}명 반대",
        )
    else:
        backing = _t(lang, "AI jury: aggregate leaderboard only", "AI 배심원: 종합 순위표만 인용")
    verdict_title = verdict["verdict"]["title"]
    rebellion = (verdict.get("conviction") or {}).get("rebellion_score", 0)
    pct = verdict["ai_compliance_pct"]
    vtitle = verdict_title
    champ_name = champ.get("name") or ""
    rank = champ.get("rank")
    url = champ.get("genrank_url") or ""
    tag = _t(lang, "Rebellion score", "반란 점수")
    if lang == "en":
        l1 = f"[{cat_name}] 1. My pick: {champ_name} - GenRank #{rank} of {total} (score {score})"
        l2 = f"2. AI compliance {pct}% · {tag} {rebellion} pts - {vtitle} - {backing}"
        l3 = f"3. GenRank source: {url}"
    else:
        l1 = f"[{cat_name}] 1. 내가 고른 1위: {champ_name} - GenRank {rank}위/{total}개 (점수 {score})"
        l2 = f"2. AI 순응도 {pct}% · {tag} {rebellion}점 - {vtitle} - {backing}"
        l3 = f"3. GenRank 원문: {url}"
    return "\n".join([l1, l2, l3])


def render_receipt_actions(verdict: dict, *, base: str = "") -> str:
    """v2.3 Next-Actions bar: 5 numbered, working follow-up steps right on the receipt."""
    lang = verdict.get("lang") or "ko"
    share = verdict["share"]
    cat = verdict["category"]
    cat_key = cat["key"]
    cat_name = cat.get("name") or cat.get("name_ko") or cat_key
    champ = verdict["champion"]
    top = verdict.get("top_entity") or None
    nxt = verdict.get("next_category") or None
    receipt_abs = base + share["receipt_path"] if base else share["receipt_path"]
    _chal = urlsplit(share["challenge_path"])
    _cq = [(k, v) for k, v in parse_qsl(_chal.query, keep_blank_values=False) if k != "fn"]
    challenge_base = _chal.path + "?" + urlencode(_cq)
    name_ph = _t(lang, "e.g. Alex", "예: 성흥")
    checklist = _checklist_text(verdict)

    kicker = _t(lang, "NEXT ACTIONS", "다음에 바로 할 일")
    sub = _t(lang, "Don't stop at reading the receipt — continue right here.", "영수증을 읽고 끝내지 말고, 여기서 바로 이어서 하세요.")
    l1_title = _t(lang, "Send a challenge to a friend", "친구에게 도전장 보내기")
    l1_desc = _t(lang, "Shares the exact same bracket (Web Share on phones, clipboard otherwise).", "같은 대진표 링크를 공유하거나 클립보드로 복사합니다.")
    l2_title = _t(lang, "Save receipt PNG", "영수증 PNG 저장")
    l2_desc = _t(lang, "Downloads this receipt as a thermal-paper PNG image.", "이 영수증을 감열지 PNG 이미지로 내려받습니다.")
    l3_title = _t(lang, "Compare my #1 vs AI #1 on GenRank.com", "1위 vs AI 1위 GenRank.com 원문 비교")
    l4_title = _t(lang, "Copy my checklist", "내 구매/방문 체크리스트 복사")
    l4_desc = _t(lang, "3 lines — your pick, rank, AI backing, source link — for notes or chat.", "내 선택 1위·순위·AI 배심 지지·원문 링크 3줄 요약을 메모나 채팅에 붙여 넣습니다.")
    l5_title = _t(lang, "Continue the trial on another topic", "다른 주제로 재판 이어가기")
    sample_note = _t(lang, "Sample receipt — every button above works for real.", "예시 영수증입니다 — 위 버튼은 모두 실제로 동작합니다.") if verdict.get("sample") else ""

    champ_name = champ.get("name") or ""
    champ_rank = champ.get("rank")
    champ_genrank = champ.get("genrank_url") or C.genrank_entity_url(champ.get("slug") or "", lang)
    my_label = _t(lang, f"My #1 {champ_name} on GenRank.com ↗", f"내 1위 {champ_name} GenRank 원문 ↗")
    cat_genrank = cat.get("genrank_url") or C.genrank_category_url(cat_key, lang)
    cat_label = _t(lang, f"{cat_name} full ranking on GenRank.com ↗", f"{cat_name} 전체 순위 GenRank 원문 ↗")
    ai_link = ""
    if top and top.get("slug") != champ.get("slug"):
        top_name = top.get("name") or ""
        top_rank = top.get("rank")
        ai_label = _t(lang, f"AI #1 {top_name} on GenRank.com ↗", f"AI 1위 {top_name} GenRank 원문 ↗")
        compare_note = _t(
            lang,
            f"Your #1 {champ_name} (#{champ_rank}) vs AI overall #1 {top_name} (#{top_rank}) — open both source pages side by side.",
            f"내 1위 {champ_name}({champ_rank}위) vs AI 종합 1위 {top_name}({top_rank}위) — 원문 두 장을 나란히 열어 비교하세요.",
        )
        ai_link = f'<a class="btn btn-sm" href="{_e(top.get("genrank_url"))}" target="_blank" rel="noopener">{_e(ai_label)}</a>'
    else:
        compare_note = _t(lang, "Your #1 is also the AI overall #1 in this category.", "내 1위가 곧 이 카테고리 AI 종합 1위입니다.")

    next_path = (nxt or {}).get("path") or "/#categories"
    next_name = (nxt or {}).get("name") or ""
    if next_name:
        next_label = _t(lang, f"Play {next_name} →", f"{next_name} 법정으로 →")
    else:
        next_label = _t(lang, "Pick another category →", "다른 카테고리 고르기 →")
    handoff = C.handoff_links(cat_key, champ_name, lang)
    handoff_links_html = " · ".join(
        f'<a class="btn btn-sm handoff-btn" data-handoff-provider="{_e(l["id"])}" href="{_e(l["url"])}" target="_blank" rel="noopener">{_e(l["label"])} ↗</a>'
        for l in handoff["links"]
    )
    ics_href = "/api/reminder.ics?" + urlencode({"cat": cat_key, "name": champ_name, "lang": lang})
    ics_label = _t(lang, "Download .ics reminder →", "다음 재판 알림(.ics) 받기 →")

    return f"""<div class="receipt-actions next-actions" data-actions data-challenge-base="{_e(challenge_base)}">
  <div class="next-head">
    <p class="kicker">{_e(kicker)}</p>
    <p class="next-sub">{_e(sub)}</p>
  </div>
  <ol class="next-list">
    <li class="next-item" data-next="1">
      <span class="next-no mono">01</span>
      <div class="next-body">
        <button type="button" class="btn btn-stamp" data-action="share-challenge">{_e(l1_title)}</button>
        <p class="next-desc">{_e(l1_desc)}</p>
      </div>
    </li>
    <li class="next-item" data-next="2">
      <span class="next-no mono">02</span>
      <div class="next-body">
        <button type="button" class="btn btn-ink" data-action="save-png">{_e(l2_title)}</button>
        <p class="next-desc">{_e(l2_desc)}</p>
      </div>
    </li>
    <li class="next-item" data-next="3">
      <span class="next-no mono">03</span>
      <div class="next-body">
        <p class="next-title">{_e(l3_title)}</p>
        <p class="next-compare">
          <a class="btn btn-sm" href="{_e(champ_genrank)}" target="_blank" rel="noopener">{_e(my_label)}</a>
          {ai_link}
          <a class="btn btn-sm" href="{_e(cat_genrank)}" target="_blank" rel="noopener">{_e(cat_label)}</a>
        </p>
        <p class="next-desc">{_e(compare_note)}</p>
        <p class="next-handoff" data-handoff="{_e(handoff['kind'])}">{handoff_links_html} <span class="handoff-note">{_e(handoff['note'])}</span></p>
      </div>
    </li>
    <li class="next-item" data-next="4">
      <span class="next-no mono">04</span>
      <div class="next-body">
        <button type="button" class="btn" data-action="copy-checklist" data-copy-text="{_e(checklist)}">{_e(l4_title)}</button>
        <p class="next-desc">{_e(l4_desc)}</p>
      </div>
    </li>
    <li class="next-item" data-next="5">
      <span class="next-no mono">05</span>
      <div class="next-body">
        <a class="btn btn-ink" href="{_e(next_path)}">{_e(next_label)}</a>
        <p class="next-desc"><a class="link-arrow" href="{_e(share['new_bracket_path'])}">{_t(lang, "New bracket on this topic →", "같은 주제 새 대진표 →")}</a> · <a class="link-arrow" href="{_e(receipt_abs)}" data-action="copy-link" data-copy="{_e(receipt_abs)}">{_t(lang, "Copy receipt link", "영수증 링크 복사")}</a> · <a class="link-arrow" href="{_e(C.local_category_path(cat_key))}">{_t(lang, "See the real leaderboard →", "실제 순위표 보기 →")}</a> · <a class="link-arrow" data-action="ics" href="{_e(ics_href)}">{_e(ics_label)}</a></p>
      </div>
    </li>
  </ol>
  <div class="actions-challenge">
    <label class="name-field" for="challenger-name">{_t(lang, "Your name on the challenge (optional)", "도전장에 적을 내 이름 (선택)")}
      <input id="challenger-name" type="text" maxlength="20" data-challenger-name placeholder="{_e(name_ph)}" autocomplete="nickname">
    </label>
    <a class="btn" href="{_e(share['challenge_path'])}" data-action="open-challenge">{_t(lang, "Send a challenge on this bracket", "같은 대진표로 도전장 보내기")}</a>
    <button type="button" class="btn" data-action="copy-challenge">{_t(lang, "Copy challenge link", "도전장 링크 복사")}</button>
  </div>
  <div class="actions-sub">
    <a class="link-arrow" href="/#categories">{_t(lang, "Pick another category →", "다른 카테고리 고르기 →")}</a>
    <a class="link-arrow" href="{_e(receipt_abs)}">{_t(lang, "Open the shareable receipt page →", "공유용 영수증 페이지 열기 →")}</a>
  </div>
  {f'<p class="next-sample-note mono">{_e(sample_note)}</p>' if sample_note else ''}
  <p class="copy-status" role="status" data-copy-status></p>
</div>"""

def verdict_json_attr(verdict: dict) -> str:
    raw = json.dumps(verdict, ensure_ascii=False, separators=(",", ":"))
    return _e(raw)


# --------------------------------------------------------------------------- #
# AI Jury Agents (v2.1) — deliberation panel, rendered ONLY on the verdict /
# receipt (never during rounds 1–5; the blind payload never carries it).
# --------------------------------------------------------------------------- #
_JURY_STANCE_LABELS = {
    "en": {"backed": "BACKED", "dissent": "DISSENTED", "no_mention": "NO MENTION", "no_record": "NO RECORD", "abstain": "ABSTAIN"},
    "ko": {"backed": "지지", "dissent": "반대", "no_mention": "언급 없음", "no_record": "기록 없음", "abstain": "기권"},
}
_GAVEL_SVG = (
    '<svg class="jury-gavel" viewBox="0 0 64 64" aria-hidden="true" focusable="false">'
    '<g fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="9" y="14" width="26" height="14" rx="2" transform="rotate(-35 22 21)"/>'
    '<path d="M32 25l16 22"/><path d="M22 50h26"/><path d="M17 50h6"/>'
    '<path d="M12 9l-3-3M40 11l3-3M38 32l4 1"/>'
    "</g></svg>"
)


def _jury_dec(v) -> str:
    if v is None:
        return "—"
    try:
        s = f"{float(v):.2f}".rstrip("0").rstrip(".")
        return s or "0"
    except (TypeError, ValueError):
        return "—"


def render_ai_jury(verdict: dict) -> str:
    """Interactive AI Jury Deliberation section (EN / KO) from ``verdict['jury']``.

    Progressive enhancement: without JS every juror card and the tally are
    readable as-is; app.js only adds the sealed state + sequential gavel reveal.
    """
    lang = verdict.get("lang") or "ko"
    en = lang != "ko"
    jury = verdict.get("jury") or {}
    if not isinstance(jury, dict) or not jury.get("jurors"):
        return ""
    champ = jury.get("champion") or {}
    name = champ.get("name") or (verdict.get("champion") or {}).get("name") or ""
    grounded = jury.get("grounded") or "aggregate"
    per_model = grounded == "per_model"
    jurors = jury.get("jurors") or []
    tally = jury.get("tally") or {}
    labels = _JURY_STANCE_LABELS["en" if en else "ko"]
    n = len(jurors)
    trials = [j.get("trials") for j in jurors if j.get("trials")]
    max_trials = max(trials) if trials else 0
    q_count = jury.get("question_count") or 0
    rate = jury.get("panel_mean_mention_rate_pct")
    prank = jury.get("panel_mean_rank")
    tracked = jury.get("questions_tracked")
    active_only = jury.get("active_only")

    if en:
        kicker = "AI JURY AGENTS · GENRANK API v2 PER-MODEL RECORD" if per_model else "AI JURY AGENTS · GENRANK API v2 AGGREGATE SIGNALS"
        title = "⚖️ AI Jury Deliberation"
        sub = (
            f"{n} AI juror agents review your blind #1 <strong>{_e(name)}</strong> against GenRank.com's real per-model coverage."
            if per_model
            else f"GenRank.com returned no per-model breakdown for <strong>{_e(name)}</strong>, so the {n} jurors abstain and cite the aggregate leaderboard only."
        )
        run_label = "⚖️ Run Jury Deliberation"
        replay_label = "↻ Replay deliberation"
        live_init = f"{n} jurors are seated. Open the deliberation to hear each one."
        live_running = "The gavel falls — the jury is delivering its verdicts…"
        live_done = "Deliberation closed. Every figure is from GenRank.com API v2."
        vote_word = "vote"
        q_label = "ON RECORD · TOP QUESTION"
        mentions_l, rate_l, rank_l = "Mentions", "Mention rate", "Mean rank"
        nodata = "NO PER-MODEL ROW · AGGREGATE ONLY"
        aria = f"AI jury deliberation for {name}"
        source_txt = (
            f"{q_count} question{'s' if q_count != 1 else ''}{' (active)' if active_only else ''} · {max_trials} trials per model · aggregate mean rank {_jury_dec(prank)} · panel mean mention rate {_jury_dec(rate)}%"
            if per_model
            else f"Aggregate signals only · GenRank #{champ.get('rank')} of {champ.get('total')} · score {_jury_dec(champ.get('score'))}"
        )
        if tracked and jury.get("questions_shown"):
            source_txt += f" · {jury.get('questions_shown')} of {tracked} tracked questions returned"
    else:
        kicker = "AI 배심원단 · GenRank API v2 모델별 기록" if per_model else "AI 배심원단 · GenRank API v2 종합 신호"
        title = "⚖️ AI 배심원단 토론실"
        sub = (
            f"AI 배심원 {n}명이 GenRank.com의 실제 모델별 기록으로 당신의 블라인드 1위 <strong>{_e(name)}</strong>을 심사합니다."
            if per_model
            else f"GenRank.com이 <strong>{_e(name)}</strong>의 모델별 분해를 제공하지 않아 배심원 {n}명이 기권하고 종합 순위표만 인용합니다."
        )
        run_label = "⚖️ 배심원단 평결 열기"
        replay_label = "↻ 평결 다시 보기"
        live_init = f"배심원 {n}명이 착석했습니다. 평결을 열면 한 명씩 발언합니다."
        live_running = "법봉이 내려갑니다 — 배심원들이 잇달아 평결을 말합니다…"
        live_done = "토론 종료. 모든 수치는 GenRank.com API v2에서 읽었습니다."
        vote_word = "표"
        q_label = "기록된 대표 질문"
        mentions_l, rate_l, rank_l = "언급", "언급률", "평균 순위"
        nodata = "모델별 기록 없음 · 종합 집계만"
        aria = f"{name} AI 배심원단 토론실"
        source_txt = (
            f"질문 {q_count}개{' (활성)' if active_only else ''} · 모델당 {max_trials}회 시도 · 종합 평균 순위 {_jury_dec(prank)}위 · 배심 평균 언급률 {_jury_dec(rate)}%"
            if per_model
            else f"종합 신호만 · GenRank {champ.get('total')}개 중 {champ.get('rank')}위 · 점수 {_jury_dec(champ.get('score'))}"
        )
        if tracked and jury.get("questions_shown"):
            source_txt += f" · 추적 질문 {tracked}개 중 {jury.get('questions_shown')}개 반환"

    top_q = jury.get("top_question")
    top_html = ""
    if isinstance(top_q, dict) and top_q.get("text"):
        inc = _jury_dec(top_q.get("inclusion_rate_pct"))
        mr = _jury_dec(top_q.get("mean_rank"))
        if en:
            top_html = f'<p class="jury-question"><span class="mono">{_e(q_label)}</span> “{_e(top_q["text"])}” <span class="mono">· mention {_e(inc)}% · mean rank {_e(mr)}</span></p>'
        else:
            top_html = f'<p class="jury-question"><span class="mono">{_e(q_label)}</span> “{_e(top_q["text"])}” <span class="mono">· 언급률 {_e(inc)}% · 평균 순위 {_e(mr)}위</span></p>'

    cards = []
    for i, j in enumerate(jurors):
        stance = j.get("stance") or "abstain"
        stance_txt = labels.get(stance, stance)
        seat = f"JUROR {int(j.get('seat') or i + 1):02d}" if en else f"배심원 {int(j.get('seat') or i + 1):02d}"
        meta_bits = [b for b in (j.get("provider"), (f"weight {_jury_dec(j.get('weight_pct'))}%" if en else f"가중치 {_jury_dec(j.get('weight_pct'))}%")) if b]
        meta = " · ".join(meta_bits)
        if j.get("has_data"):
            m_txt = f"{int(j.get('mentions') or 0)} / {int(j.get('trials') or 0)}"
            r_txt = f"{_jury_dec(j.get('mention_rate_pct'))}%"
            k_txt = _jury_dec(j.get("mean_rank"))
            stats_html = (
                "<dl class=\"juror-stats\">"
                f'<div><dt>{_e(mentions_l)}</dt><dd class="mono">{_e(m_txt)}</dd></div>'
                f'<div><dt>{_e(rate_l)}</dt><dd class="mono">{_e(r_txt)}</dd></div>'
                f'<div><dt>{_e(rank_l)}</dt><dd class="mono">{_e(k_txt)}</dd></div>'
                "</dl>"
            )
        else:
            stats_html = f'<p class="juror-nodata mono">{_e(nodata)}</p>'
        cards.append(
            f'<li class="juror juror-{_e(stance)}" data-juror="{i}" data-stance="{_e(stance)}" data-stance-label="{_e(stance_txt)}">'
            f'<div class="juror-top"><span class="juror-seat mono">{_e(seat)}</span><span class="juror-stance">{_e(stance_txt)}</span></div>'
            f'<h3 class="juror-name">{_e(j.get("name") or "")}</h3>'
            f'<p class="juror-meta mono">{_e(meta)}</p>'
            f"{stats_html}"
            f'<p class="juror-line">“{_e(j.get("line") or "")}”</p>'
            f"</li>"
        )

    count_keys = ["backed", "dissent", "no_mention", "no_record", "abstain"]
    count_bits = []
    for k in count_keys:
        c = int(tally.get(k) or 0)
        if k == "abstain" and per_model:
            continue
        if k == "no_record" and not c:
            continue
        count_bits.append(f'<span class="jc jc-{k}"><strong class="mono">{c}</strong> {_e(labels.get(k, k))}</span>')
    counts_html = ' <span class="jc-sep" aria-hidden="true">·</span> '.join(count_bits)

    return f"""<section class="jury" id="jury" data-jury data-grounded="{_e(grounded)}" data-run-label="{_e(run_label)}" data-replay-label="{_e(replay_label)}" data-live-init="{_e(live_init)}" data-live-running="{_e(live_running)}" data-live-done="{_e(live_done)}" aria-label="{_e(aria)}">
  <header class="jury-head">
    <p class="kicker">{_e(kicker)}</p>
    <h2 class="jury-title">{_e(title)}</h2>
    <p class="jury-sub">{sub}</p>
  </header>
  <div class="jury-bench">
    <span class="jury-gavel-wrap">{_GAVEL_SVG}</span>
    <div class="jury-controls">
      <button type="button" class="btn btn-stamp jury-run" data-jury-run aria-expanded="true">{_e(run_label)}</button>
      <p class="jury-live mono" data-jury-live role="status" aria-live="polite">{_e(live_init)}</p>
    </div>
  </div>
  <p class="jury-source mono">{_e(source_txt)}</p>
  {top_html}
  <ol class="jury-grid">
    {''.join(cards)}
  </ol>
  <div class="jury-tally" data-jury-tally>
    <p class="jury-headline">{_e(jury.get('headline') or '')}</p>
    <p class="jury-counts">{counts_html}</p>
  </div>
  <p class="jury-note">{_e(jury.get('note') or '')}</p>
</section>"""


# --------------------------------------------------------------------------- #
# shared blocks
# --------------------------------------------------------------------------- #
def ranking_rows_html(rows: list, *, limit: int | None = None, start: int = 0, lang: str = "ko") -> str:
    items = []
    subset = rows[start : start + limit] if limit else rows[start:]
    for r in subset:
        mov = C.movement_of(r["rank"], r.get("previous_rank"), lang)
        prev = r.get("previous_rank")
        prev_lbl = _t(lang, f"last week #{prev}", f"전주 {prev}위")
        if mov["direction"] == "new":
            delta = f'<span class="rk-delta is-new mono">{_t(lang, "NEW", "신규")}</span>'
        elif mov["direction"] == "up":
            delta = f'<span class="rk-delta is-up mono" title="{_e(prev_lbl)}">▲{mov["delta"]}</span>'
        elif mov["direction"] == "down":
            delta = f'<span class="rk-delta is-down mono" title="{_e(prev_lbl)}">▼{abs(mov["delta"])}</span>'
        else:
            delta = f'<span class="rk-delta is-same mono" title="{_e(_t(lang, "same as last week", "전주와 같은 순위"))}">—</span>'
        aria_g = _t(lang, "on GenRank.com", "GenRank.com에서")
        items.append(
            f"""<li class="rk-row">
  <span class="rk-rank mono">{r['rank']}</span>
  <a class="rk-name" href="{_e(C.local_entity_path(r['slug']))}">{_e(r['name'])}</a>
  <span class="rk-score mono">{float(r.get('score') or 0):.1f}</span>
  {delta}
  <a class="rk-out" href="{_e(C.genrank_entity_url(r['slug'], lang))}" target="_blank" rel="noopener" aria-label="{_e(aria_g)} {_e(r['name'])}">GenRank ↗</a>
</li>"""
        )
    return "".join(items)


def _cat_display(c: dict, lang: str) -> str:
    if _lang(lang) == "en":
        return c.get("name_en") or c.get("name_ko") or c.get("key") or ""
    return c.get("name_ko") or c.get("name_en") or c.get("key") or ""


def quick_chips(chips: list, *, active_key: str | None = None, lang: str = "ko") -> str:
    out = []
    for c in chips:
        cls = "chip is-active" if active_key and c["key"] == active_key else "chip"
        out.append(f'<a class="{cls}" href="{_e(C.local_category_path(c["key"]))}">{_e(_cat_display(c, lang))}</a>')
    return "".join(out)


def category_search_block(ctx: dict) -> str:
    lang = _lang(ctx)
    count = ctx.get("playable_count", 493)
    return f"""<form class="cat-search" role="search" data-cat-search autocomplete="off">
  <label class="cat-search-label" for="cat-q">{_t(lang, "Find a category", "카테고리 찾기")} <span class="mono">{_t(lang, f"{count}+ total", f"전체 {count}+개")}</span></label>
  <div class="cat-search-row">
    <input id="cat-q" name="q" type="search" inputmode="search" placeholder="{_e(_t(lang, "coffee, film, dogs, AI, travel…", "커피, 드라마, 강아지, 은행, 국가…"))}" maxlength="40" data-cat-input aria-controls="cat-results">
    <span class="cat-search-mark mono" aria-hidden="true">{_t(lang, "Search", "검색")}</span>
  </div>
  <div class="cat-results" id="cat-results" data-cat-results aria-live="polite">
    <p class="cat-results-hint">{_t(lang, "Search by name or keyword to open that category's bracket right away.", "이름이나 키워드로 찾으면 그 카테고리의 대진표가 바로 열립니다.")}</p>
  </div>
</form>"""


# --------------------------------------------------------------------------- #
# v2.3 — shared status pieces: stale-cache banner, daily streak, empty state
# --------------------------------------------------------------------------- #
def _num1(v) -> str:
    if v is None:
        return "—"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "—"
    return f"{f:.0f}" if abs(f - round(f)) < 0.05 else f"{f:.1f}"


def _ptxt(v) -> str:
    return "—" if v is None else _num1(v) + "%"


def stale_banner(ctx: dict) -> str:
    """Banner shown when a page is served from the saved cache because the API failed."""
    lang = _lang(ctx)
    week = ctx.get("week") or _t(lang, "last saved week", "마지막 저장 주")
    if lang == "en":
        text = (
            f"The GenRank.com API is not responding right now, so this page shows the last cached copy "
            f"(edition week {week}). Refresh in a moment and it switches back to live data."
        )
        tag = "Cached data"
    else:
        text = (
            f"GenRank.com API가 지금 응답하지 않아 마지막으로 저장해 둔 캐시 데이터(측정 주 {week} 주)를 보여 주고 있습니다. "
            "잠시 뒤 새로고침하면 새 데이터로 바뀝니다."
        )
        tag = "캐시 데이터"
    return f'<div class="notice notice-stale" role="status" data-stale-banner><strong>{_e(tag)}</strong> · {_e(text)}</div>'


def streak_bar(ctx: dict, *, category_name: str = "") -> str:
    """Visible daily-court badge + per-browser streak bar (values filled by app.js from localStorage)."""
    lang = _lang(ctx)
    today = ctx.get("today_iso") or ""
    if lang == "en":
        badge = "Today's court · new topic every day + daily streak record"
        topic_l = "Today's topic"
        streak_l = "My streak"
        verdicts_l = "Verdicts"
        avg_l = "Avg AI compliance"
        days_l = "d"
        state_l = "no verdict yet today"
        past_l = "Past verdicts →"
    else:
        badge = "오늘의 법정 · 매일 새 주제 + 연속 재판 기록"
        topic_l = "오늘의 주제"
        streak_l = "내 연속 기록"
        verdicts_l = "내 판결"
        avg_l = "평균 AI 순응도"
        days_l = "일"
        state_l = "오늘 아직 재판 전"
        past_l = "지난 판결 보기 →"
    cat_bit = f'<span class="streak-item">{topic_l} <strong>{_e(category_name)}</strong></span>' if category_name else ""
    days_val = "0" + days_l
    return f'''<div class="streak-bar" data-streak data-today="{_e(today)}" data-days-suffix="{_e(days_l)}">
  <p class="streak-badge"><span class="streak-seal" aria-hidden="true">判</span>{_e(badge)}</p>
  <div class="streak-items">
    {cat_bit}
    <span class="streak-item">{_e(streak_l)} <strong class="mono" data-streak-days>{_e(days_val)}</strong></span>
    <span class="streak-item">{_e(verdicts_l)} <strong class="mono" data-streak-count>0</strong></span>
    <span class="streak-item">{_e(avg_l)} <strong class="mono" data-streak-avg>—</strong></span>
    <span class="streak-state" data-streak-state>{_e(state_l)}</span>
    <a class="link-arrow" href="/#my-log">{_e(past_l)}</a>
  </div>
</div>'''


def empty_state(ctx: dict, *, title: str, message: str, back_href: str | None = None, back_label: str | None = None, retry_label: str | None = None) -> str:
    """Helpful empty-result card (0 rows) with a working reload button."""
    lang = _lang(ctx)
    retry = retry_label or _t(lang, "Reload", "다시 불러오기")
    back = ""
    if back_href:
        back = f' <a class="btn" href="{_e(back_href)}">{_e(back_label or _t(lang, "Find a category", "카테고리 찾기"))}</a>'
    return f'''<div class="empty-state" role="status" data-empty-state>
  <p class="empty-state-title">{_e(title)}</p>
  <p class="empty-state-msg">{_e(message)}</p>
  <p class="empty-state-actions"><button type="button" class="btn btn-ink" data-reload>{_e(retry)}</button>{back}</p>
</div>'''


# --------------------------------------------------------------------------- #
# v2.3 — Data Discovery / Insight Engine cards: "What the raw table hides"
# --------------------------------------------------------------------------- #
def _model_stats_txt(lang: str, m: dict) -> str:
    rate = _ptxt(m.get("rate_pct"))
    mr = m.get("mean_rank")
    mentions = int(m.get("mentions") or 0)
    trials = int(m.get("trials") or 0)
    if lang == "en":
        if mr is None:
            return f"{rate} · {mentions}/{trials} trials · never named"
        return f"{rate} · {mentions}/{trials} trials · mean rank {_num1(mr)} when named"
    if mr is None:
        return f"{rate} · {mentions}/{trials}회 언급 · 한 번도 언급하지 않음"
    return f"{rate} · {mentions}/{trials}회 언급 · 언급 시 평균 {_num1(mr)}위"


def _gap_txt(v) -> str:
    return _num1(v)


def render_insights(ctx: dict, ins: dict | None) -> str:
    """Editorial card: model divergence index, hidden underdog, top-3 dominance.

    Every figure comes from ``insights.build_insights`` (real GenRank.com API v2
    responses). When the per-model overview is unavailable the card honestly
    shows an empty state instead of inventing a number.
    """
    if not ins:
        return ""
    lang = _lang(ctx)
    en = lang == "en"
    cat = ins.get("category") or {}
    cat_name = cat.get("name") or cat.get("name_ko") or cat.get("key") or ""
    key = cat.get("key") or ""
    week = cat.get("week_start") or ctx.get("week") or ""
    method = cat.get("methodology_version") or ctx.get("methodology") or ""
    week_disp = week or _t(lang, "checking", "확인 중")
    method_disp = f"v{method}" if method else _t(lang, "checking", "확인 중")
    checked = int(ins.get("candidates_checked") or 0)
    cand_total = int(ins.get("candidates_total") or 0)
    conc = ins.get("concentration") or None
    div = ins.get("divergence") or None
    dog = ins.get("underdog") or None
    genrank_cat = C.genrank_category_url(key, lang) if key else GENRANK_HOME

    kicker = "What the Raw Table Hides · AI Divergence & Underdogs" if en else "이 법정만의 발견 · AI 추천 편향 & 숨은 복병"
    title = "Three facts the raw leaderboard hides" if en else "순위표만 봐서는 안 보이는 세 가지"
    if en:
        sub = (
            f"Computed by this court from the GenRank.com API v2 responses for the top {cand_total} brands of "
            f"<strong>{_e(cat_name)}</strong> (edition week <span class=\"mono\">{_e(week_disp)}</span>, methodology "
            f"<span class=\"mono\">{_e(method_disp)}</span>). Every card carries its evidence and a GenRank.com link."
        )
    else:
        sub = (
            f"<strong>{_e(cat_name)}</strong> 상위 {cand_total}개 브랜드의 GenRank.com API v2 응답(측정 주 "
            f"<span class=\"mono\">{_e(week_disp)}</span> 주 · 방법론 <span class=\"mono\">{_e(method_disp)}</span>)을 "
            "이 재판소가 직접 교차 계산했습니다. 각 카드에 근거 수치와 GenRank.com 원문 링크가 붙습니다."
        )
    reload_btn = f'<button type="button" class="btn btn-quiet btn-sm" data-reload>{_t(lang, "Recalculate", "다시 계산")}</button>'

    # ---- 00 · weekly reversal / surge headline (v2.4) --------------------- #
    weekly = ins.get("weekly_reversal") or None
    news_html = ""
    wk = weekly.get("kind") if isinstance(weekly, dict) else None
    if isinstance(weekly, dict) and weekly.get("ok"):
        wname = (weekly.get("brand") or {}).get("name") or ""
        wslug = (weekly.get("brand") or {}).get("slug") or ""
        wurl = C.genrank_entity_url(wslug, lang) if wslug else genrank_cat
        up, down = weekly.get("up"), weekly.get("down")
        prev_w = weekly.get("previous_week") or _t(lang, "last week", "전주")
        cur_w = weekly.get("week_start") or week or _t(lang, "this week", "이번 주")
        other_html = ""
        if wk == "weekly_surge":
            delta = int(weekly.get("rank_delta") or 0)
            if en:
                w_tag = "WEEKLY REVERSAL · BIGGEST SURGE"
                w_title = f"{wname} surges {delta} places in one week — #{weekly['from_rank']} to #{weekly['to_rank']}"
                w_big = f"▲{delta}"
                w_meta = f"week {prev_w} #{weekly['from_rank']} → week {cur_w} #{weekly['to_rank']} · score {_num1((weekly.get('brand') or {}).get('score'))}"
            else:
                w_tag = "이번 주 가장 큰 반전 · 최대 급상승"
                w_title = f"{wname}, 전주 {weekly['from_rank']}위 → 이번 주 {weekly['to_rank']}위 — ▲{delta}계단"
                w_big = f"▲{delta}"
                w_meta = f"측정 주 {prev_w} {weekly['from_rank']}위 → {cur_w} {weekly['to_rank']}위 · 점수 {_num1((weekly.get('brand') or {}).get('score'))}"
            if down:
                other_html = (
                    f'<p class="news-other">Biggest drop this week: <strong>{_e(down["name"])}</strong> <span class="mono">#{down["from_rank"]} → #{down["to_rank"]} (▼{abs(int(down["rank_delta"]))})</span></p>'
                    if en
                    else f'<p class="news-other">이번 주 가장 큰 하락: <strong>{_e(down["name"])}</strong> <span class="mono">{down["from_rank"]}위 → {down["to_rank"]}위 (▼{abs(int(down["rank_delta"]))}계단)</span></p>'
                )
        elif wk == "weekly_drop":
            delta = abs(int(weekly.get("rank_delta") or 0))
            if en:
                w_tag = "WEEKLY REVERSAL · BIGGEST DROP"
                w_title = f"{wname} plunges {delta} places in one week — #{weekly['from_rank']} to #{weekly['to_rank']}"
                w_big = f"▼{delta}"
                w_meta = f"week {prev_w} #{weekly['from_rank']} → week {cur_w} #{weekly['to_rank']} · score {_num1((weekly.get('brand') or {}).get('score'))}"
            else:
                w_tag = "이번 주 가장 큰 반전 · 최대 급하강"
                w_title = f"{wname}, 전주 {weekly['from_rank']}위 → 이번 주 {weekly['to_rank']}위 — ▼{delta}계단"
                w_big = f"▼{delta}"
                w_meta = f"측정 주 {prev_w} {weekly['from_rank']}위 → {cur_w} {weekly['to_rank']}위 · 점수 {_num1((weekly.get('brand') or {}).get('score'))}"
            if up:
                other_html = (
                    f'<p class="news-other">Biggest surge this week: <strong>{_e(up["name"])}</strong> <span class="mono">#{up["from_rank"]} → #{up["to_rank"]} (▲{int(up["rank_delta"])})</span></p>'
                    if en
                    else f'<p class="news-other">이번 주 가장 큰 상승: <strong>{_e(up["name"])}</strong> <span class="mono">{up["from_rank"]}위 → {up["to_rank"]}위 (▲{int(up["rank_delta"])}계단)</span></p>'
                )
        else:  # honest fallback: model rank inversion (no delta field in the API row)
            gap = weekly.get("gap")
            if en:
                w_tag = "MODEL RANK INVERSION · NO DELTA FIELD IN THIS RESPONSE"
                w_title = f"{wname} — GenRank aggregate #{weekly.get('aggregate_rank')} but a mean rank of {_num1(weekly.get('model_mean_rank'))} whenever the AI models name it"
                w_big = f"{_num1(gap)}"
                w_meta = f"gap {_num1(gap)} places · aggregate rank vs mention-weighted model mean rank (edition week {cur_w})"
            else:
                w_tag = "모델 순위 역전 · 이 응답에는 previous_rank 델타 필드가 없음"
                w_title = f"{wname} — GenRank 종합 {weekly.get('aggregate_rank')}위인데, 언급될 때 AI 모델 평균 순위는 {_num1(weekly.get('model_mean_rank'))}위"
                w_big = f"역전 {_num1(gap)}계단"
                w_meta = f"격차 {_num1(gap)}계단 · 종합 순위 vs 언급 가중 모델 평균 순위 (측정 주 {cur_w})"
        if wk == "model_inversion":
            src_line = (
                f'<a class="rn-out" href="{_e(wurl)}" target="_blank" rel="noopener">{_t(lang, "GenRank.com source ↗", "GenRank.com 원문 ↗")}</a>'
            )
        else:
            src_line = (
                f'<a class="rn-out" href="{_e(wurl)}" target="_blank" rel="noopener">{_t(lang, "GenRank.com source ↗", "GenRank.com 원문 ↗")}</a>'
            )
        news_html = f'''<article class="discover-news" data-insight="weekly" data-kind="{_e(wk)}">
  <p class="discover-tag mono">{_e(w_tag)}</p>
  <h3 class="news-headline">{_e(w_title)}</h3>
  <p class="news-big mono">{_e(w_big)}</p>
  <p class="news-meta mono">{_e(w_meta)} · {src_line}</p>
  {other_html}
</article>'''
    else:
        news_html = f'''<article class="discover-news discover-card-empty" data-insight="weekly" data-kind="none">
  <p class="discover-tag mono">{_t(lang, "WEEKLY REVERSAL · BIGGEST SURGE / DROP", "이번 주 가장 큰 반전 · 최대 급상승/하락")}</p>
  <h3 class="news-headline">{_t(lang, "No week-over-week delta or model profile returned yet", "이번 주 순위 변화 데이터를 아직 불러오지 못했습니다")}</h3>
  <p class="news-meta">{_t(lang, "The ranking response carried no previous_rank delta and no model profile was available, so no reversal number is claimed.", "순위 응답에 previous_rank 델타가 없고 모델별 개요도 없어 반전 수치를 지어내지 않습니다.")}</p>
  <p class="discover-links">{reload_btn} <a class="rn-out" href="{_e(genrank_cat)}" target="_blank" rel="noopener">{_t(lang, "See it on GenRank.com ↗", "GenRank.com에서 직접 보기 ↗")}</a></p>
</article>'''

    cards = []

    # ---- 01 · model divergence ------------------------------------------- #
    if div:
        ent = div["entity"]
        hi = div["high"]
        lo = div["low"]
        gap_txt = _gap_txt(div.get("gap_pp"))
        unit = "pp" if en else "%p"
        if en:
            c_title = f"{ent['name']} splits the AI panel by {gap_txt} {unit} in mention rate"
        else:
            c_title = f"{ent['name']}, 모델에 따라 언급률이 {gap_txt}{unit} 갈립니다"
        enc = C.local_entity_path(ent["slug"]) if ent.get("slug") else "/#categories"
        g_ent = C.genrank_entity_url(ent["slug"], lang) if ent.get("slug") else genrank_cat
        ev = []
        ev.append(f'<li><strong>{_e(hi["name"])}</strong> — {_e(_model_stats_txt(lang, hi))}</li>')
        ev.append(f'<li><strong>{_e(lo["name"])}</strong> — {_e(_model_stats_txt(lang, lo))}</li>')
        kindest, harshest, spread = div.get("kindest_model"), div.get("harshest_model"), div.get("rank_spread")
        if kindest and harshest and spread is not None:
            if en:
                ev.append(f'<li>Rank spread across models: <strong>{_num1(spread)} places</strong> — kindest {_e(kindest["name"])} #{_num1(kindest["mean_rank"])} ↔ harshest {_e(harshest["name"])} #{_num1(harshest["mean_rank"])}</li>')
            else:
                ev.append(f'<li>모델별 평균 순위 폭: <strong>{_num1(spread)}계단</strong> — 가장 후한 {_e(kindest["name"])} {_num1(kindest["mean_rank"])}위 ↔ 가장 박한 {_e(harshest["name"])} {_num1(harshest["mean_rank"])}위</li>')
        if en:
            ev.append(f'<li>Based on {div.get("questions") or 0} questions per brand (active) · {div.get("models_with_data") or 0} models · {_e(cat_name)} overall #{ent.get("rank")} · entity mention rate {_e(_ptxt(div.get("entity_mention_rate_pct")))}</li>')
            lag_hi = "most generous"
            lag_lo = "most skeptical"
        else:
            ev.append(f'<li>브랜드별 질문 {div.get("questions") or 0}개(활성) · 모델 {div.get("models_with_data") or 0}곳 · {_e(cat_name)} 종합 {ent.get("rank")}위 · 브랜드 전체 언급률 {_e(_ptxt(div.get("entity_mention_rate_pct")))}</li>')
            lag_hi = "가장 후한 모델"
            lag_lo = "가장 박한 모델"
        links = (
            f'<a class="link-arrow" href="{_e(enc)}">{_t(lang, "Open brand page →", "브랜드 개요 보기 →")}</a> '
            f'<a class="rn-out" href="{_e(g_ent)}" target="_blank" rel="noopener">{_t(lang, "GenRank.com source ↗", "GenRank.com 원문 ↗")}</a>'
        )
        cards.append(f'''<article class="discover-card" data-insight="divergence">
  <p class="discover-tag mono">{_t(lang, "01 · MODEL DIVERGENCE INDEX", "01 · AI 의견 분열 지수")}</p>
  <h3 class="discover-title">{_e(c_title)}</h3>
  <p class="discover-big mono">{_e(gap_txt)}<span class="discover-big-unit">{_e(unit)}</span></p>
  <div class="disc-bars">
    <div class="disc-bar-row">
      <span class="disc-model">{_e(hi["name"])} <small>{_e(lag_hi)}</small></span>
      <progress class="disc-bar is-high" max="100" value="{_e(hi["rate_pct"])}" aria-label="{_e(hi["name"])} {_e(_ptxt(hi["rate_pct"]))}"></progress>
      <span class="disc-val mono">{_e(_ptxt(hi["rate_pct"]))} · {int(hi["mentions"])}/{int(hi["trials"])}{_t(lang, " trials", "회")}</span>
    </div>
    <div class="disc-bar-row">
      <span class="disc-model">{_e(lo["name"])} <small>{_e(lag_lo)}</small></span>
      <progress class="disc-bar is-low" max="100" value="{_e(lo["rate_pct"])}" aria-label="{_e(lo["name"])} {_e(_ptxt(lo["rate_pct"]))}"></progress>
      <span class="disc-val mono">{_e(_ptxt(lo["rate_pct"]))} · {int(lo["mentions"])}/{int(lo["trials"])}{_t(lang, " trials", "회")}</span>
    </div>
  </div>
  <ul class="discover-evidence">{''.join(ev)}</ul>
  <p class="discover-links">{links}</p>
</article>''')
    else:
        empty_title = _t(lang, "No per-model breakdown returned yet", "모델별 개요를 아직 불러오지 못했습니다")
        empty_msg = _t(
            lang,
            f"The entity overviews (GET /entities/{{slug}}/overview) for the top {cand_total} brands of this category were not available just now, so no divergence number is claimed.",
            f"이 카테고리 상위 {cand_total}개 브랜드의 엔티티 개요(GET /entities/{{slug}}/overview)를 지금 불러오지 못해 분열 지수를 계산하지 못했습니다. 수치를 지어내지 않습니다.",
        )
        cards.append(f'''<article class="discover-card discover-card-empty" data-insight="divergence">
  <p class="discover-tag mono">{_t(lang, "01 · MODEL DIVERGENCE INDEX", "01 · AI 의견 분열 지수")}</p>
  <h3 class="discover-title">{_e(empty_title)}</h3>
  <p class="discover-empty-msg">{_e(empty_msg)}</p>
  <p class="discover-links">{reload_btn} <a class="rn-out" href="{_e(genrank_cat)}" target="_blank" rel="noopener">{_t(lang, "See it on GenRank.com ↗", "GenRank.com에서 직접 보기 ↗")}</a></p>
</article>''')

    # ---- 02 · hidden underdog -------------------------------------------- #
    if dog:
        ent = dog["entity"]
        if en:
            c_title = f"{ent['name']} — mean rank #{_num1(dog['mean_rank'])} whenever an AI names it, on only {_e(_ptxt(dog['mention_rate_pct']))} mention rate"
        else:
            c_title = f"{ent['name']} — 언급률은 {_e(_ptxt(dog['mention_rate_pct']))}인데, 언급되면 평균 {_num1(dog['mean_rank'])}위"
        enc = C.local_entity_path(ent["slug"]) if ent.get("slug") else "/#categories"
        g_ent = C.genrank_entity_url(ent["slug"], lang) if ent.get("slug") else genrank_cat
        ev = []
        if en:
            ev.append(f'<li>Mention rate {_e(_ptxt(dog["mention_rate_pct"]))} ({int(dog["mentions"])}/{int(dog["trials"])} trials) — {dog["rate_position"]} of {dog["candidates"]} candidates, lowest first</li>')
            ev.append(f'<li>Mean rank when named: <strong>{_num1(dog["mean_rank"])}</strong> — {dog["mean_rank_position"]} of {dog["candidates"]} candidates, best first (candidate median mention rate {_e(_ptxt(dog["median_mention_rate_pct"]))})</li>')
        else:
            ev.append(f'<li>언급률 {_e(_ptxt(dog["mention_rate_pct"]))}({int(dog["mentions"])}/{int(dog["trials"])}회) — 후보 {dog["candidates"]}곳 중 언급률 {dog["rate_position"]}번째로 낮음</li>')
            ev.append(f'<li>언급될 때 평균 순위 <strong>{_num1(dog["mean_rank"])}위</strong> — 후보 {dog["candidates"]}곳 중 {dog["mean_rank_position"]}번째로 높음 (후보 언급률 중앙값 {_e(_ptxt(dog["median_mention_rate_pct"]))})</li>')
        kindest, harshest, spread = dog.get("kindest_model"), dog.get("harshest_model"), dog.get("rank_spread")
        if kindest and harshest and spread is not None:
            if en:
                ev.append(f'<li>Model rank spread {_num1(spread)} places: kindest {_e(kindest["name"])} #{_num1(kindest["mean_rank"])} ↔ harshest {_e(harshest["name"])} #{_num1(harshest["mean_rank"])}</li>')
            else:
                ev.append(f'<li>모델별 순위 폭 {_num1(spread)}계단: 가장 후한 {_e(kindest["name"])} {_num1(kindest["mean_rank"])}위 ↔ 가장 박한 {_e(harshest["name"])} {_num1(harshest["mean_rank"])}위</li>')
        if en:
            ev.append(f'<li>{_e(cat_name)} overall #{ent.get("rank")} · score {_num1(ent.get("score"))} · {dog.get("questions") or 0} active questions · {dog.get("models_with_data") or 0} models</li>')
        else:
            ev.append(f'<li>{_e(cat_name)} 종합 {ent.get("rank")}위 · 점수 {_num1(ent.get("score"))} · 활성 질문 {dog.get("questions") or 0}개 · 모델 {dog.get("models_with_data") or 0}곳</li>')
        links = (
            f'<a class="link-arrow" href="{_e(enc)}">{_t(lang, "Open brand page →", "브랜드 개요 보기 →")}</a> '
            f'<a class="rn-out" href="{_e(g_ent)}" target="_blank" rel="noopener">{_t(lang, "GenRank.com source ↗", "GenRank.com 원문 ↗")}</a>'
        )
        cards.append(f'''<article class="discover-card" data-insight="underdog">
  <p class="discover-tag mono">{_t(lang, "02 · HIDDEN UNDERDOG", "02 · 숨은 복병 · 과소평가 지수")}</p>
  <h3 class="discover-title">{_e(c_title)}</h3>
  <p class="discover-big mono">{_num1(dog["mean_rank"])}<span class="discover-big-unit">{_t(lang, " rank", "위")}</span></p>
  <p class="discover-cap">{_t(lang, "mean rank when named, while mention rate stays low", "언급될 때의 평균 순위 · 언급률은 낮은 편")}</p>
  <ul class="discover-evidence">{''.join(ev)}</ul>
  <p class="discover-links">{links}</p>
</article>''')
    else:
        empty_title = _t(lang, "Not enough per-model profiles yet", "복병을 가릴 만큼 개요가 모이지 않았습니다")
        empty_msg = _t(
            lang,
            "The underdog index needs the per-model overviews of at least two candidate brands. They were not available just now, so no number is claimed.",
            "숨은 복병 지수는 후보 브랜드 두 곳 이상의 모델별 개요가 있어야 계산됩니다. 지금은 개요를 불러오지 못해 수치를 지어내지 않습니다.",
        )
        cards.append(f'''<article class="discover-card discover-card-empty" data-insight="underdog">
  <p class="discover-tag mono">{_t(lang, "02 · HIDDEN UNDERDOG", "02 · 숨은 복병 · 과소평가 지수")}</p>
  <h3 class="discover-title">{_e(empty_title)}</h3>
  <p class="discover-empty-msg">{_e(empty_msg)}</p>
  <p class="discover-links">{reload_btn} <a class="rn-out" href="{_e(genrank_cat)}" target="_blank" rel="noopener">{_t(lang, "See it on GenRank.com ↗", "GenRank.com에서 직접 보기 ↗")}</a></p>
</article>''')

    # ---- 03 · concentration / top-3 dominance --------------------------- #
    if conc:
        top1 = conc["top1"]
        # "40%" big number; percentage glyph is part of the unit span
        big = _num1(conc["top3_share_pct"])
        if en:
            c_title = f"The top 3 brands hold {_ptxt(conc['top3_share_pct'])} of the TOP-{conc['n_rows']} score total"
            big_unit = "%"
        else:
            c_title = f"상위 3개 브랜드가 TOP {conc['n_rows']} 점수 합계의 {_ptxt(conc['top3_share_pct'])}를 차지합니다"
            big_unit = "%"
        ev = []
        if en:
            ev.append(f'<li>Score total of TOP {conc["n_rows"]}: <strong>{_e(_num1(conc["score_sum"]))}</strong> · #1 {_e(top1["name"])} alone holds {_e(_ptxt(top1["share_pct"]))} ({_e(_num1(top1["score"]))} pts)</li>')
            if conc.get("top1_lead_over_2_pct") is not None:
                ev.append(f'<li>#1 leads #2 by {_e(_ptxt(conc["top1_lead_over_2_pct"]))} of its own score</li>')
            ev.append(f'<li>The other {max(0, conc["n_rows"] - 3)} brands share the remaining {_e(_ptxt(conc["rest_share_pct"]))} (top 5 together: {_e(_ptxt(conc["top5_share_pct"]))})</li>')
        else:
            ev.append(f'<li>TOP {conc["n_rows"]} 점수 합계 <strong>{_e(_num1(conc["score_sum"]))}</strong>점 · 1위 {_e(top1["name"])} 혼자 {_e(_ptxt(top1["share_pct"]))} ({_e(_num1(top1["score"]))}점) 차지</li>')
            if conc.get("top1_lead_over_2_pct") is not None:
                ev.append(f'<li>1위가 2위에게 앞선 비율: 자기 점수의 {_e(_ptxt(conc["top1_lead_over_2_pct"]))}</li>')
            ev.append(f'<li>나머지 {max(0, conc["n_rows"] - 3)}개 브랜드 합계 {_e(_ptxt(conc["rest_share_pct"]))} (상위 5곳 합계 {_e(_ptxt(conc["top5_share_pct"]))})</li>')
        rows3 = "".join(
            f'<li><span class="mono">{r["rank"]}</span> <strong>{_e(r["name"])}</strong> <span class="mono">{_e(_ptxt(r["share_pct"]))}</span></li>'
            for r in (conc.get("top3") or [])
        )
        cards.append(f'''<article class="discover-card" data-insight="concentration">
  <p class="discover-tag mono">{_t(lang, "03 · TOP-3 DOMINANCE", "03 · AI 쏠림도 · TOP 3 독점률")}</p>
  <h3 class="discover-title">{_e(c_title)}</h3>
  <p class="discover-big mono">{_e(big)}<span class="discover-big-unit">{_e(big_unit)}</span></p>
  <ol class="disc-top3">{rows3}</ol>
  <ul class="discover-evidence">{''.join(ev)}</ul>
  <p class="discover-links"><a class="rn-out" href="{_e(genrank_cat)}" target="_blank" rel="noopener">{_t(lang, "Full ranking on GenRank.com ↗", "GenRank.com 전체 순위 보기 ↗")}</a> <a class="link-arrow" href="{_e(C.local_category_path(key))}">{_t(lang, "Court page →", "법정 페이지 →")}</a></p>
</article>''')
    else:
        cards.append(
            f'''<article class="discover-card discover-card-empty" data-insight="concentration">
  <p class="discover-tag mono">{_t(lang, "03 · TOP-3 DOMINANCE", "03 · AI 쏠림도 · TOP 3 독점률")}</p>
  <h3 class="discover-title">{_t(lang, "The ranking rows were not available", "순위표 데이터를 불러오지 못했습니다")}</h3>
  {empty_state(ctx, title=_t(lang, "No rows to compute", "계산할 순위 행이 없습니다"), message=_t(lang, "The category ranking returned no rows just now. Reload to try again.", "지금 카테고리 순위 응답에 행이 없습니다. 다시 불러와 보세요."))}
</article>'''
        )

    src_line = _t(
        lang,
        f"Computed from GET /categories/{key}/rankings · GET /entities/{{slug}}/overview · GET /models · checked {checked} of {cand_total} top-brand overviews · Source: GenRank.com · edition week {week_disp} · methodology {method_disp}",
        f"계산 근거: GET /categories/{key}/rankings · GET /entities/{{slug}}/overview · GET /models · 상위 {cand_total}개 브랜드 중 {checked}개 개요 확인 · 출처: GenRank.com · 측정 주 {week_disp} 주 · 방법론 {method_disp}",
    )
    return f'''<section class="section discovery" id="discovery" data-insights data-cat="{_e(key)}">
  <div class="section-head">
    <p class="kicker">{_e(kicker)}</p>
    <h2 class="section-title">{_e(title)}</h2>
    <p class="section-sub">{sub}</p>
  </div>
  {news_html}
  <div class="discover-grid">
    {''.join(cards)}
  </div>
  <p class="discover-source mono">{_e(src_line)}</p>
</section>'''


def render_jury_summary(verdict: dict) -> str:
    """Compact AI-jury summary shown under the sample receipt (full room lives on /r/)."""
    lang = verdict.get("lang") or "ko"
    en = lang == "en"
    jury = verdict.get("jury") or {}
    if not isinstance(jury, dict) or not jury.get("jurors"):
        return ""
    jurors = jury.get("jurors") or []
    tally = jury.get("tally") or {}
    labels = _JURY_STANCE_LABELS["en" if en else "ko"]
    count_keys = ["backed", "dissent", "no_mention", "no_record", "abstain"]
    bits = []
    for k in count_keys:
        c = int(tally.get(k) or 0)
        if not c:
            continue
        bits.append(f'<span class="jc jc-{k}"><strong class="mono">{c}</strong> {_e(labels.get(k, k))}</span>')
    counts = ' <span class="jc-sep" aria-hidden="true">·</span> '.join(bits)
    lines = []
    for j in jurors[:3]:
        stance = j.get("stance") or "abstain"
        lines.append(
            f'<li><strong>{_e(j.get("name") or "")}</strong> <span class="js-stance js-{_e(stance)}">{_e(labels.get(stance, stance))}</span> — “{_e(j.get("line") or "")}”</li>'
        )
    receipt_path = (verdict.get("share") or {}).get("receipt_path") or "#"
    if en:
        kicker = "AI JURY ROOM · SUMMARY"
        title = "AI Jury Deliberation"
        more = f"Open all {len(jurors)} jurors on the receipt →"
    else:
        kicker = "AI 배심원단 토론실 · 요약"
        title = "AI 배심원단 토론실"
        more = f"영수증에서 배심원 {len(jurors)}명 전체 토론 보기 →"
    return f'''<div class="jury-summary" data-jury-summary>
  <p class="kicker">{_e(kicker)}</p>
  <h3 class="jury-summary-title">{_e(title)}</h3>
  <p class="jury-headline">{_e(jury.get("headline") or "")}</p>
  <p class="jury-counts">{counts}</p>
  <ul class="jury-summary-lines">{''.join(lines)}</ul>
  <p class="jury-summary-more"><a class="link-arrow" href="{_e(receipt_path)}">{_e(more)}</a></p>
</div>'''


def render_sample_receipt(ctx: dict, verdict: dict | None, *, active_category_name: str = "") -> str:
    """A real, complete verdict receipt from ANOTHER category (never the active duel's bracket)."""
    if not verdict:
        return ""
    lang = _lang(ctx)
    en = lang == "en"
    cat = verdict["category"]
    cat_name = cat.get("name") or cat.get("name_ko") or cat.get("key") or ""
    week = cat.get("week_start") or ""
    method = cat.get("methodology_version") or ""
    week_disp = week or _t(lang, "checking", "확인 중")
    method_disp = f"v{method}" if method else _t(lang, "checking", "확인 중")
    if en:
        kicker = "SAMPLE VERDICT RECEIPT (REAL DATA)"
        title = "Finish your blind trial and this receipt prints"
        sub = (
            f"The live duel above stays blind — ranks hidden until your last pick. Below is a completed receipt from another court, "
            f"<strong>{_e(cat_name)}</strong>, built from real GenRank.com data (edition week <span class=\"mono\">{_e(week_disp)}</span>, "
            f"bracket <span class=\"mono\">#{verdict['seed']}</span>): AI compliance, upsets, round-by-round ranks and the AI jury, exactly as you would get it."
        )
        badge = "SAMPLE · REAL DATA"
    else:
        kicker = "판결이 끝나면 이런 영수증을 받습니다 · 실제 데이터 예시"
        title = "끝까지 고르면, 이 영수증이 나옵니다"
        sub = (
            f"위 법정의 진행 중인 대결은 그대로 순위 비공개입니다. 아래는 다른 법정 — <strong>{_e(cat_name)}</strong> — 의 실제 GenRank.com 데이터"
            f"(측정 주 <span class=\"mono\">{_e(week_disp)}</span> 주 · 대진표 <span class=\"mono\">#{verdict['seed']}</span>)로 만든 "
            "<strong>완성 영수증 예시</strong>입니다. AI 순응도·반란·라운드별 순위·AI 배심원단까지 실제 응답 그대로 보여 드립니다."
        )
        badge = "예시 · 실제 데이터"
    receipt = render_receipt(verdict, base=ctx.get("base") or "")
    actions = render_receipt_actions(verdict, base=ctx.get("base") or "")
    jury = render_jury_summary(verdict)
    share = verdict.get("share") or {}
    open_path = share.get("receipt_path") or "#"
    return f'''<section class="section sample-receipt" id="sample-receipt" data-sample-receipt data-cat="{_e(cat.get("key") or "")}">
  <div class="section-head">
    <p class="kicker">{_e(kicker)}</p>
    <h2 class="section-title">{_e(title)}</h2>
    <p class="section-sub">{sub}</p>
  </div>
  <div class="receipt-unit sample-unit" data-receipt-unit>
    <p class="sample-badge mono">{_e(badge)}</p>
    <div class="receipt-slot" data-verdict-slot data-verdict="{verdict_json_attr(verdict)}">
      {receipt}
    </div>
    {actions}
  </div>
  {jury}
  <p class="sample-open"><a class="link-arrow" href="{_e(open_path)}">{_t(lang, "Open this sample receipt page as-is →", "이 예시 영수증을 그대로 열어 보기 →")}</a></p>
</section>'''


def render_sample_showdown(ctx: dict, tw: dict | None) -> str:
    """v2.4 sample 3-way showdown card — the unique 나 vs 친구 vs AI 6곳 mechanic at a glance."""
    if not isinstance(tw, dict) or not tw.get("ok"):
        return ""
    lang = _lang(ctx)
    en = lang == "en"
    if en:
        kicker = "3-WAY REVERSAL COURT · SAMPLE (REAL DATA)"
        title = "You vs a friend vs 6 AI panels — who takes the gavel?"
        sub = (
            "One blind challenge link is all it takes. Your friend plays the exact same bracket without seeing your picks; "
            "only after their last pick does the 3-way showdown open: round agreement, who rebelled harder, and whose "
            "stake-weighted conviction score wins the gavel."
        )
    else:
        kicker = "3자 역전 법정 · 샘플 (실제 데이터)"
        title = "나 vs 친구 vs AI 6곳 — 법봉은 누구에게?"
        sub = (
            "도전장 링크 하나면 됩니다. 친구는 내 선택을 보지 못한 채 같은 대진표를 5번 고르고, 마지막 선택이 끝나는 순간 "
            "세 사람의 대결이 열립니다: 라운드별 일치율 · 누가 더 반란했는지 · 확신 베팅 반란 점수로 법봉의 주인이 가려집니다."
        )
    card = _threeway_html(tw, lang, compact=True, sample=True)
    return f'''<section class="section sample-showdown" id="sample-showdown" data-sample-showdown>
  <div class="section-head">
    <p class="kicker">{_e(kicker)}</p>
    <h2 class="section-title">{_e(title)}</h2>
    <p class="section-sub">{_e(sub)}</p>
  </div>
  {card}
</section>'''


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
    insights: dict | None = None,
    sample: dict | None = None,
    sample_showdown: dict | None = None,
    stale: bool = False,
) -> str:
    lang = _lang(ctx)
    site = _site(lang)
    cat = featured["category"]
    cat_name = cat.get("name") or _cat_display(cat, lang)
    rows = featured["rows"]
    top10 = ranking_rows_html(rows, limit=10, lang=lang)
    rest = ranking_rows_html(rows, start=10, limit=20, lang=lang)
    if rows:
        ranking_block = f'''<ol class="rk-list" aria-label="{_e(cat_name)} GenRank top 10">{top10}</ol>
    <details class="rk-more">
      <summary>{_t(lang, "Show #11–#20", "11위~20위도 보기")}</summary>
      <ol class="rk-list" start="11">{rest}</ol>
    </details>'''
    else:
        ranking_block = empty_state(
            ctx,
            title=_t(lang, "No ranking rows to show yet", "아직 보여 줄 순위 행이 없습니다"),
            message=_t(
                lang,
                "The category ranking returned no rows just now. Reload to try again, or open the category directly on GenRank.com.",
                "지금 카테고리 순위 응답에 행이 없습니다. 다시 불러와 보거나 GenRank.com에서 직접 확인하세요.",
            ),
            back_href=C.genrank_category_url(cat["key"], lang),
            back_label=_t(lang, "Open it directly on GenRank.com →", "GenRank.com에서 직접 보기 →"),
        )
    week = cat.get("week_start")
    method = cat.get("methodology_version")
    if lang == "en":
        title = f"{site['name']} · Pick blind, reveal the GenRank leaderboard on a receipt"
        desc = (
            f"Pick between two options across {ctx.get('playable_count', 493)} GenRank.com categories "
            "(music, film, gaming, travel, sneakers, coffee…). After 4–6 blind choices your #1 pick's real GenRank rank and your AI compliance score land on a thermal-paper receipt."
        )
    else:
        title = f"{site['name']} · 고르면 GenRank 순위표가 드러나는 반전 영수증"
        desc = (
            f"카페·K-드라마·강아지 등 GenRank.com 한국어 순위 {ctx.get('playable_count', 493)}개 카테고리에서 "
            "둘 중 끌리는 쪽만 고르세요. 4~6번의 블라인드 선택 끝에 내 1위의 실제 GenRank 순위와 AI 순응도를 감열지 영수증으로 판정합니다."
        )
    og_q = urlencode({"t": "home", "k": cat["key"], "c": cat_name, "w": week or "", "m": method or "", "lang": lang})
    json_ld = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": site["name"],
        "url": ctx["base"] + "/",
        "applicationCategory": "GameApplication",
        "operatingSystem": "Any",
        "inLanguage": "en-US" if lang == "en" else "ko-KR",
        "description": desc,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD" if lang == "en" else "KRW"},
    }
    week_disp = week or _t(lang, "checking", "확인 중")
    if lang == "en":
        sub = (
            f'GenRank edition week <span class="mono">{_e(week_disp)}</span> · <span class="mono">{_e(cat.get("total") or 0)}</span> ranked brands · '
            f'methodology <span class="mono">v{_e(method or "—")}</span> · bracket <span class="mono">#{seed}</span>'
        )
        kicker = f"Today's court · {ctx.get('today_label', '')}"
    else:
        sub = (
            f'GenRank 측정 주 <span class="mono">{_e(week_disp)}</span> 주 · 전체 <span class="mono">{_e(cat.get("total") or 0)}</span>개 브랜드 · '
            f'방법론 <span class="mono">v{_e(method or "—")}</span> · 대진표 <span class="mono">#{seed}</span>'
        )
        kicker = f"오늘의 법정 · {ctx.get('today_label', '')}"
    court = court_section(
        category={"key": cat["key"]},
        seed=seed,
        rounds=rounds,
        mode="home",
        kicker=kicker,
        title_html=f'<a href="{_e(C.local_category_path(cat["key"]))}">{_e(cat_name)}</a>',
        sub_html=sub,
        bracket_public=bracket_public,
        court_error=court_error,
        heading_tag="h2",
        lang=lang,
    )
    chips_html = quick_chips(chips, active_key=cat["key"], lang=lang)
    extra_html = ""
    if extra_chips:
        extra_html = (
            f'<div class="chip-group"><p class="chip-label">{_t(lang, "More courts", "이런 재판도 있습니다")}</p>'
            f'<div class="chips">{quick_chips(extra_chips, lang=lang)}</div></div>'
        )

    if lang == "en":
        verdict_rule = (
            f"The last surviving brand is your blind #1. The receipt lists its real GenRank rank, score and week-over-week move, plus how each round's pick compared with the real ranks. Every number is read live from the <a href=\"{GENRANK_HOME}\" target=\"_blank\" rel=\"noopener\">GenRank.com</a> API v2 English index (edition week <span class=\"mono\">{_e(week_disp)}</span>, methodology <span class=\"mono\">v{_e(method or '—')}</span>)."
        )
    else:
        verdict_rule = (
            f"마지막까지 남은 브랜드가 당신의 블라인드 1위입니다. 영수증에는 그 브랜드의 실제 GenRank 순위·점수·전주 대비 순위 변화와, 라운드별 선택이 실제 순위와 어떻게 어긋났는지가 적힙니다. 모든 수치는 <a href=\"{GENRANK_HOME}\" target=\"_blank\" rel=\"noopener\">GenRank.com</a> API v2의 한국어 인덱스(측정 주 <span class=\"mono\">{_e(week_disp)}</span> 주, 방법론 <span class=\"mono\">v{_e(method or '—')}</span>)에서 실시간으로 읽어 옵니다."
        )
    rules = [
        (
            _t(lang, "Blind bracket", "블라인드 대진표"),
            _t(
                lang,
                "From each category's GenRank.com top 20 we mix <strong>top 3 · mid 4–10 · dark horses 11–20</strong> (2 · 2 · the rest). Round 1 pits two brands against each other; from round 2 on, the brand you kept (your champion) faces one new challenger each round. Ranks and scores stay hidden to the end.",
                "카테고리마다 GenRank.com 이번 주 상위 20개 브랜드에서 <strong>상위 3위·중위 4~10위·후보 11~20위</strong>를 고루 뽑아 대진표를 만듭니다. 1회전은 두 브랜드 중 하나, 2회전부터는 앞서 당신이 지켜 낸 브랜드(챔피언)에게 도전자가 한 명씩 붙는 방식입니다. 순위·점수는 끝까지 숨겨져 있습니다.",
            ),
        ),
        (
            _t(lang, "AI compliance", "AI 순응도"),
            _t(
                lang,
                "If you picked the brand with the higher GenRank.com rank (the lower number) that round counts as <strong>aligned</strong>; picking the lower-ranked side counts as an <strong>upset</strong>. AI compliance = aligned rounds ÷ total rounds.",
                "각 라운드에서 둘 중 GenRank.com 순위가 더 높은 브랜드를 골랐다면 <strong>순응</strong>, 더 낮은 쪽을 골랐다면 <strong>반란</strong>으로 셉니다. AI 순응도는 순응한 라운드 수 ÷ 전체 라운드 수로 계산합니다.",
            ),
        ),
        (
            _t(lang, "Verdict & source", "판결과 출처"),
            verdict_rule,
        ),
        (
            _t(lang, "Same bracket with friends", "친구와 같은 대진표"),
            _t(
                lang,
                "The same bracket number (seed) replays the exact same matchups in the same order. Send the receipt's challenge link and a friend plays the same bracket; we then compare your #1s by GenRank rank.",
                "대진표 번호(seed)가 같으면 상대와 순서가 똑같이 재현됩니다. 영수증의 ‘도전장’을 보내면 친구도 같은 대진표로 재판한 뒤 두 사람의 1위를 GenRank 순위로 견줍니다.",
            ),
        ),
    ]
    rule_items = "".join(
        f'<li><span class="rule-no mono">{mark}</span><div><h3>{h}</h3><p>{body}</p></div></li>'
        for mark, (h, body) in zip(("I", "II", "III", "IV"), rules)
    )

    when_line = _t(
        lang,
        "10 seconds before you pick a café, gift, or trip — hide the rankings, trust your gut across 5 duels, and expose where 6 AI models diverge with one receipt.",
        "외출·쇼핑·카페 가기 직전 10초 — 두 후보 앞에서 리뷰 보기 지칠 때, 순위를 가리고 고른 뒤 AI 6곳의 편향과 실제 순위 차이를 한 장 영수증으로 검증하세요.",
    )
    when_tag = _t(lang, "WHEN · WHO", "언제 · 누구")
    stale_html = stale_banner(ctx) if stale else ""
    streak_html = streak_bar(ctx, category_name=cat_name)
    insights_html = render_insights(ctx, insights) if insights else ""
    sample_html = render_sample_receipt(ctx, sample, active_category_name=cat_name) if sample else ""
    showdown_html = render_sample_showdown(ctx, sample_showdown) if sample_showdown else ""
    hook_html = court_hook(ctx)
    body = f"""{masthead(ctx, home=True)}
<main id="main">
  {stale_html}
  {hook_html}
  {court}

  <section class="hero-intro hero-below" id="editorial">
    <p class="hero-when" data-hero-when><span class="hero-when-tag mono">{_e(when_tag)}</span> {_e(when_line)}</p>
    <p class="hero-lead">{_t(lang, "Pick the side that pulls you in. <strong>The AI leaderboard of 6 services</strong> only shows up on the final receipt.", "둘 중 끌리는 쪽만 고르세요. <strong>AI 6곳의 순위표</strong>는 마지막 영수증에서 드러납니다.")}</p>
    <p class="hero-sub">{_t(lang, "After 4–6 blind picks we print how close your taste sits to GenRank.com's real ranks and scores as a <em>verdict receipt</em>. Ranks are never shown during the trial.", "4~6번의 블라인드 선택이 끝나면 GenRank.com의 실제 순위·점수와 내 취향이 얼마나 닿아 있는지 <em>판결 영수증</em>으로 뽑아 드립니다. 순위는 재판 중에 절대 보여 주지 않습니다.")}</p>
    {streak_html}
  </section>

  {insights_html}

  {showdown_html}

  {sample_html}

  <section class="section" id="categories">
    <div class="section-head">
      <p class="kicker">{_t(lang, "Pick a court", "법정 고르기")}</p>
      <h2 class="section-title">{_t(lang, "What should we put on trial?", "어떤 주제로 재판할까요")}</h2>
    </div>
    <div class="chip-group">
      <p class="chip-label">{_t(lang, "Featured courts", "대표 법정")}</p>
      <div class="chips">{chips_html}</div>
    </div>
    {extra_html}
    {category_search_block(ctx)}
  </section>

  <section class="section" id="ranking-preview">
    <div class="section-head">
      <p class="kicker">{_t(lang, "This week's real leaderboard", "이번 주 실제 순위표")} · {_e(cat_name)}</p>
      <h2 class="section-title">{_t(lang, "The leaderboard revealed after the trial", "재판이 끝나면 드러나는 순위표")}</h2>
      <p class="section-sub">{_t(lang, "Below is the real ranking GenRank.com measured this week. During the blind trial we never show these numbers.", "아래는 GenRank.com이 이번 주 측정한 실제 순위입니다. 블라인드 재판 중에는 이 숫자를 보여 주지 않습니다.")}</p>
    </div>
    {ranking_block}
    <p class="source-line">
      <a href="{_e(C.genrank_category_url(cat['key'], lang))}" target="_blank" rel="noopener">{_e(i18n.ATTR[lang])}</a> · {_e(cat_name)} {_t(lang, "full ranking", "전체 순위")} ·
      {_t(lang, "edition week", "측정 주")} <span class="mono">{_e(week_disp)}</span> · {_t(lang, "methodology", "방법론")} <span class="mono">v{_e(method or '—')}</span> · <a href="{_e(C.local_category_path(cat['key']))}">{_t(lang, "Play this category →", "이 카테고리로 재판하기 →")}</a>
    </p>
  </section>

  <section class="section" id="my-log">
    <div class="section-head">
      <p class="kicker">{_t(lang, "Saved in this browser only", "이 브라우저에만 저장됩니다")}</p>
      <h2 class="section-title">{_t(lang, "My verdicts", "내 판결 기록")}</h2>
      <p class="section-sub">{_t(lang, "When you finish a trial, a receipt summary stacks up in this browser. Nothing is stored on the server.", "재판을 마치면 영수증 요약이 이 브라우저에 쌓입니다. 서버에는 저장하지 않습니다.")}</p>
    </div>
    <div data-my-log>
      <p class="log-empty" data-log-empty>{_t(lang, "No verdicts yet. Start your first trial in the court above.", "아직 판결 기록이 없습니다. 위 법정에서 첫 재판을 시작해 보세요.")}</p>
      <ol class="log-list" data-log-list></ol>
    </div>
    <button type="button" class="btn btn-quiet" data-log-clear hidden>{_t(lang, "Clear history", "기록 비우기")}</button>
  </section>

  <section class="section" id="rules">
    <div class="section-head">
      <p class="kicker">{_t(lang, "Rules of the court", "재판 규칙")}</p>
      <h2 class="section-title">{_t(lang, "How the verdict is reached", "어떻게 판정하나요")}</h2>
    </div>
    <ol class="rules">
      {rule_items}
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
        og_title=_t(lang, f"{site['name']} — today's court: {cat_name}", f"{site['name']} — {cat_name} 오늘의 법정"),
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
    insights: dict | None = None,
    sample: dict | None = None,
    sample_showdown: dict | None = None,
    stale: bool = False,
) -> str:
    lang = _lang(ctx)
    site = _site(lang)
    key = cat["key"]
    name = _cat_display(cat, lang)
    week = (info or {}).get("week_start")
    method = (info or {}).get("methodology_version")
    total = (info or {}).get("total") or cat.get("brands")
    playable = bool(cat.get("playable"))
    rows = (info or {}).get("rows") or []
    path = C.local_category_path(key)
    week_disp = week or _t(lang, "checking", "확인 중")

    if playable and info:
        if lang == "en":
            title = f"{name} blind trial — GenRank leaderboard receipt | {site['name']}"
            desc = (
                f"A blind bracket built from the GenRank.com {name} top {min(len(rows), 20)}. "
                f"Pick whichever side appeals to you and get your #1's real rank (edition week {week}) and AI compliance on a receipt."
            )
        else:
            title = f"{name} 블라인드 재판 — GenRank 순위 반전 영수증 | {site['name']}"
            desc = (
                f"{name} GenRank.com 상위 {min(len(rows), 20)}개 브랜드로 블라인드 대진표를 만들었습니다. "
                f"둘 중 끌리는 쪽만 고르면 내 1위의 실제 순위(측정 주 {week} 주)와 AI 순응도가 영수증으로 나옵니다."
            )
    else:
        if lang == "en":
            title = f"{name} — GenRank rankings & subcategories | {site['name']}"
            desc = f"The '{name}' category of the GenRank.com English index ({cat.get('brands', 0)} brands). Pick a subcategory to start a blind trial."
        else:
            title = f"{name} — GenRank 순위와 하위 카테고리 | {site['name']}"
            desc = f"GenRank.com 한국어 인덱스의 ‘{name}’ 카테고리(브랜드 {cat.get('brands', 0)}개). 하위 카테고리를 골라 블라인드 재판을 시작하세요."

    og_q = urlencode({"t": "category", "k": key, "c": name, "w": week or "", "m": method or "", "lang": lang})
    canonical = ctx["base"] + path
    ctx = dict(ctx)
    ctx["page_path"] = path

    parent_name = _cat_display(parent, lang) if parent else ""
    breadcrumb = f'<nav class="crumbs" aria-label="{_e(_t(lang, "Breadcrumb", "위치"))}"><a href="/">{_t(lang, "Court home", "재판소 홈")}</a><span aria-hidden="true">/</span>'
    if parent:
        breadcrumb += f'<a href="{_e(C.local_category_path(parent["key"]))}">{_e(parent_name)}</a><span aria-hidden="true">/</span>'
    breadcrumb += f'<span aria-current="page">{_e(name)}</span></nav>'

    court = ""
    if playable:
        if lang == "en":
            sub = (
                f'GenRank edition week <span class="mono">{_e(week_disp)}</span> · <span class="mono">{_e(total or 0)}</span> ranked brands · '
                f'methodology <span class="mono">v{_e(method or "—")}</span> · bracket <span class="mono">#{seed}</span>'
            )
            kicker = f"Blind trial · {name}"
            title_html = f"{_e(name)} — what takes #1?"
        else:
            sub = (
                f'GenRank 측정 주 <span class="mono">{_e(week_disp)}</span> 주 · 전체 <span class="mono">{_e(total or 0)}</span>개 브랜드 · '
                f'방법론 <span class="mono">v{_e(method or "—")}</span> · 대진표 <span class="mono">#{seed}</span>'
            )
            kicker = f"블라인드 재판 · {_e(name)}"
            title_html = f"{_e(name)}, 무엇이 1위일까"
        court = court_section(
            category={"key": key},
            seed=seed,
            rounds=rounds,
            mode="category",
            kicker=kicker,
            title_html=title_html,
            sub_html=sub,
            bracket_public=bracket_public,
            court_error=court_error,
            heading_tag="h1",
            lang=lang,
        )
    else:
        kid_chips = quick_chips(children, lang=lang) if children else ""
        court = f"""<section class="court court-static">
  <header class="court-head">
    <p class="kicker">{_t(lang, "Blind trial", "블라인드 재판")}</p>
    <h1 class="court-title">{_e(name)}</h1>
    <p class="court-sub">{_t(lang, "This category is too broad, so trials open in its subcategories.", "이 카테고리는 너무 넓어서 하위 카테고리에서 재판을 엽니다.")}</p>
  </header>
  <div class="court-body">
    <div class="cat-children">
      <p class="chip-label">{_t(lang, "Start in a subcategory", "하위 카테고리에서 시작하기")}</p>
      <div class="chips">{kid_chips or '<p class="notice">No subcategories. Try the search to find another topic.</p>'}</div>
    </div>
  </div>
</section>"""

    ranking_sec = ""
    if rows:
        top10 = ranking_rows_html(rows, limit=10, lang=lang)
        rest = ranking_rows_html(rows, start=10, limit=20, lang=lang)
        ranking_sec = f"""<section class="section" id="ranking">
  <div class="section-head">
    <p class="kicker">{_t(lang, "Real leaderboard", "실제 순위표")} · {_e(name)}</p>
    <h2 class="section-title">GenRank.com {_e(name)} TOP 20</h2>
    <p class="section-sub">{_t(lang, "Once the blind trial ends, the receipt shows how your picks diverged from this leaderboard.", "블라인드 재판이 끝나면 당신의 선택이 이 순위표와 어떻게 어긋났는지 영수증으로 보여 드립니다.")}</p>
  </div>
  <ol class="rk-list" aria-label="{_e(name)} GenRank top 10">{top10}</ol>
  <details class="rk-more">
    <summary>{_t(lang, "Show #11–#20", "11위~20위도 보기")}</summary>
    <ol class="rk-list" start="11">{rest}</ol>
  </details>
  <p class="source-line">
    <a href="{_e(C.genrank_category_url(key, lang))}" target="_blank" rel="noopener">{_e(i18n.ATTR[lang])}</a> · {_e(name)} {_t(lang, "full ranking", "전체 순위")} ·
    {_t(lang, "edition week", "측정 주")} <span class="mono">{_e(week_disp)}</span> · {_t(lang, "methodology", "방법론")} <span class="mono">v{_e(method or '—')}</span> ·
    {_t(lang, "questions", "질문")} <span class="mono">{_e(cat.get('questions', 0))}</span> · {_t(lang, "brands", "브랜드")} <span class="mono">{_e(cat.get('brands', 0))}</span>
  </p>
</section>"""
    elif playable:
        ranking_sec = f"""<section class="section" id="ranking">
  <div class="section-head">
    <p class="kicker">{_t(lang, "Real leaderboard", "실제 순위표")}</p>
    <h2 class="section-title">{_t(lang, "Ranking data could not be loaded yet", "순위 데이터를 아직 불러오지 못했습니다")}</h2>
    <p class="section-sub">{_t(lang, "This screen appears when the GenRank.com API is briefly unavailable or rate limited. Refresh in a moment to retry.", "GenRank.com API가 잠시 응답하지 않거나 요청 한도에 걸렸을 때 나오는 화면입니다. 잠시 뒤 새로고침하면 다시 시도합니다.")}</p>
  </div>
  {empty_state(ctx, title=_t(lang, "No ranking rows returned", "순위 행이 돌아오지 않았습니다"), message=_t(lang, "The category ranking returned 0 rows. Reload to try again, or open GenRank.com directly.", "카테고리 순위 응답에 행이 0개입니다. 다시 불러와 보거나 GenRank.com에서 직접 확인하세요."), back_href=C.genrank_category_url(key, lang), back_label=_t(lang, "Open it directly on GenRank.com →", "GenRank.com에서 직접 보기 →"))}
  <p class="source-line"><a href="{_e(C.genrank_category_url(key, lang))}" target="_blank" rel="noopener">{_e(i18n.ATTR[lang])}</a> · {_e(name)} · {_t(lang, "questions", "질문")} <span class="mono">{_e(cat.get('questions', 0))}</span> · {_t(lang, "brands", "브랜드")} <span class="mono">{_e(cat.get('brands', 0))}</span></p>
</section>"""

    kids_sec = ""
    if children and playable:
        kids_sec = f"""<section class="section section-tight" id="children">
  <div class="section-head">
    <p class="kicker">{_t(lang, "Keep going", "이어서 재판할 주제")}</p>
    <h2 class="section-title">{_t(lang, f"Smaller courts inside {name}", f"{_e(name)} 안의 작은 법정")}</h2>
  </div>
  <div class="chips">{quick_chips(children[:24], lang=lang)}</div>
</section>"""

    ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": _t(lang, "Court home", "재판소 홈"), "item": ctx["base"] + "/"},
            {"@type": "ListItem", "position": 2, "name": name, "item": canonical},
        ],
    }

    stale_html = stale_banner(ctx) if stale else ""
    streak_html = streak_bar(ctx, category_name=name) if playable else ""
    insights_html = render_insights(ctx, insights) if (insights and playable) else ""
    sample_html = render_sample_receipt(ctx, sample, active_category_name=name) if sample else ""
    showdown_html = render_sample_showdown(ctx, sample_showdown) if (sample_showdown and playable) else ""
    body = f"""{masthead(ctx)}
<main id="main">
  {stale_html}
  {breadcrumb}
  {court}
  {streak_html}
  {insights_html}
  {showdown_html}
  {sample_html}
  {ranking_sec}
  {kids_sec}
  <section class="section section-tight">
    <p class="section-more"><a class="link-arrow" href="/#categories">{_t(lang, "Find another category →", "다른 카테고리 찾기 →")}</a> <a class="link-arrow" href="/#rules">{_t(lang, "See the rules →", "재판 규칙 보기 →")}</a></p>
  </section>
</main>
{footer(ctx, week=week, methodology=method)}"""
    return page(
        ctx=ctx,
        title=title,
        description=desc,
        path=path,
        body=body,
        og_title=_t(lang, f"{name} blind trial — {site['name']}", f"{name} 블라인드 재판 — {site['name']}"),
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
    lang = _lang(ctx)
    site = _site(lang)
    p = _overview_parts(overview)
    ent = p["entity"]
    name = ent.get("name") or _t(lang, "Brand", "브랜드")
    slug = ent.get("slug") or ""
    path = C.local_entity_path(slug)
    ctx = dict(ctx)
    ctx["page_path"] = path
    top_cat = p["cats"][0] if p["cats"] else None
    top_cat_name = _cat_display(top_cat, lang) if top_cat else ""
    rank_word = lambda n: _t(lang, f"#{n}", f"{n}위")
    top_rank_txt = f"{top_cat_name} {rank_word(top_cat['rank'])}" if top_cat else "GenRank"
    week = (overview.get("meta") or {}).get("week_start") or ctx.get("week")
    method = (overview.get("meta") or {}).get("methodology_version") or ctx.get("methodology")
    week_disp = week or _t(lang, "checking", "확인 중")

    title = (
        f"{name} GenRank ranking — {top_rank_txt} | {site['name']}"
        if lang == "en"
        else f"{name} GenRank 순위 — {top_rank_txt} | {site['name']}"
    )
    desc_bits = []
    if ent.get("type"):
        desc_bits.append(f"{ent['type']}")
    if top_cat:
        if lang == "en":
            desc_bits.append(
                f"ranked #{top_cat['rank']} of {top_cat['total']} in the GenRank.com {top_cat_name} category (score {round(float(top_cat.get('score') or 0), 1)})"
            )
        else:
            desc_bits.append(
                f"GenRank.com 한국어 인덱스 {top_cat_name} 카테고리 {top_cat['total']}개 중 {top_cat['rank']}위(점수 {round(float(top_cat.get('score') or 0), 1)})"
            )
    desc = (", ".join(desc_bits) + f". {ent.get('description') or ''}".strip())[:155]
    og_q = urlencode(
        {
            "t": "entity",
            "c": name,
            "n": top_cat_name,
            "r": top_cat["rank"] if top_cat else "",
            "k": primary_key or (top_cat["key"] if top_cat else ""),
            "w": week or "",
            "m": method or "",
            "lang": lang,
        }
    )
    canonical = ctx["base"] + path

    cat_links = []
    for c in p["cats"][:8]:
        key = c["key"]
        play = key in playable_map
        cname = _cat_display(c, lang)
        local = (
            f'<a class="cat-rank-name" href="{_e(C.local_category_path(key))}">{_e(cname)}</a>'
            if play
            else f'<span class="cat-rank-name">{_e(cname)}</span>'
        )
        cta = f'<a class="link-arrow" href="{_e(C.local_category_path(key))}">{_t(lang, "Play →", "재판하기 →")}</a>' if play else ""
        cat_links.append(
            f"""<li class="cat-rank">
  <div class="cat-rank-main">
    {local}
    <span class="cat-rank-num mono"><strong>{_e(rank_word(c['rank']))}</strong> / {c['total']}</span>
  </div>
  <div class="cat-rank-sub mono">{_t(lang, "score", "점수")} {round(float(c.get('score') or 0), 1)} · {_t(lang, "4-week mentions", "4주 언급")} {c.get('mentions_4w', 0)} · {_t(lang, "questions", "질문")} {c.get('questions', 0)}</div>
  <div class="cat-rank-links">{cta} <a class="rn-out" href="{_e(C.genrank_category_url(key, lang))}" target="_blank" rel="noopener">{_t(lang, "View on GenRank.com ↗", "GenRank.com에서 보기 ↗")}</a></div>
</li>"""
        )
    cats_html = "".join(cat_links) if cat_links else f'<li class="notice">{_t(lang, "No ranked categories yet.", "아직 순위가 기록된 카테고리가 없습니다.")}</li>'

    trend_html = ""
    for t in p["trend"][:2]:
        tc = t.get("category") or {}
        pts = t.get("points") or []
        tname = _cat_display(tc, lang)
        cells = "".join(
            f'<li><span class="mono">{_e(pt.get("week_start"))}</span><strong class="mono">{_e(rank_word(pt.get("rank")))}</strong><span class="mono">/{_e(pt.get("total"))} · v{_e(pt.get("methodology_version"))}</span></li>'
            for pt in pts
        )
        trend_html += f"""<div class="trend-card">
  <p class="trend-cat"><a href="{_e(C.local_category_path(tc.get('key', '')))}">{_e(tname)}</a> {_t(lang, "rank over the last 4 weeks", "최근 4주 순위")}</p>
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
                f'<span class="q-meta mono">{_t(lang, "mention rate", "언급률")} {rate_txt} · {_t(lang, "avg", "평균")} {q.get("mean_rank") if q.get("mean_rank") is not None else "—"}</span>'
                f' <a class="rn-out" href="{_e(C.genrank_question_url(q.get("slug", ""), lang))}" target="_blank" rel="noopener">GenRank ↗</a></li>'
            )
        q_html = f'<ol class="q-list">{"".join(lis)}</ol>'
    else:
        q_html = f'<p class="notice">{_t(lang, "No frequently mentioned questions yet.", "자주 언급된 질문이 아직 없습니다.")}</p>'

    co_html = ""
    if p["co"]:
        chips = "".join(
            f'<a class="chip" href="{_e(C.local_entity_path(c.get("slug", "")))}">{_e(c.get("name", ""))}</a>'
            for c in p["co"][:10]
        )
        co_html = f'<div class="chips">{chips}</div>'
    else:
        co_html = f'<p class="notice">{_t(lang, "No brands mentioned alongside yet.", "함께 언급된 브랜드가 아직 없습니다.")}</p>'

    aliases = ", ".join(ent.get("aliases") or [])
    website = ent.get("website")
    site_html = (
        f' <a class="rn-out" href="https://{_e(website)}" target="_blank" rel="noopener nofollow">{_t(lang, "Official site", "공식 사이트")} {_e(website)} ↗</a>'
        if website
        else ""
    )

    primary_cat = playable_map.get(primary_key) if primary_key else None
    cta = ""
    if primary_cat:
        pcname = _cat_display(primary_cat, lang)
        if lang == "en":
            line = f"‘{pcname}’ brackets may pit {name} against a rival. Pick blind and check the receipt."
            btn = f"Start a {pcname} blind trial"
        else:
            line = f"‘{pcname}’ 대진표에 {name}{_josa(name, '이', '가')} 나올 수도 있습니다. 순위를 모른 채 골라서 영수증으로 확인해 보세요."
            btn = f"{pcname} 블라인드 재판 시작"
        cta = f"""<div class="entity-cta">
  <p class="kicker">{_t(lang, "The court this brand appears in", "이 브랜드가 나오는 법정")}</p>
  <p class="entity-cta-line">{_e(line)}</p>
  <a class="btn btn-stamp" href="{_e(C.local_category_path(primary_cat['key']))}">{_e(btn)}</a>
</div>"""

    crumbs = f'<nav class="crumbs" aria-label="{_e(_t(lang, "Breadcrumb", "위치"))}"><a href="/">{_t(lang, "Court home", "재판소 홈")}</a><span aria-hidden="true">/</span>'
    if primary_cat:
        crumbs += f'<a href="{_e(C.local_category_path(primary_cat["key"]))}">{_e(_cat_display(primary_cat, lang))}</a><span aria-hidden="true">/</span>'
    crumbs += f'<span aria-current="page">{_e(name)}</span></nav>'

    ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": _t(lang, "Court home", "재판소 홈"), "item": ctx["base"] + "/"},
            {"@type": "ListItem", "position": 2, "name": name, "item": canonical},
        ],
    }
    q_title = (
        f"Frequently asked questions about {name}" if lang == "en" else f"{name}{_josa(name, '이', '가')} 자주 나오는 질문"
    )

    body = f"""{masthead(ctx)}
<main id="main">
  {crumbs}
  <article class="entity">
    <header class="entity-head">
      <p class="kicker">{_t(lang, "GenRank.com English index · brand", "GenRank.com 한국어 인덱스 · 브랜드") if lang == "en" else "GenRank.com 한국어 인덱스 · 브랜드"}</p>
      <h1 class="entity-title">{_e(name)}</h1>
      <p class="entity-type">{_e(ent.get('type') or '')}{site_html}</p>
      <p class="entity-desc">{_e(ent.get('description') or '')}</p>
      {f'<p class="entity-aliases">{_t(lang, "Also known as", "다른 이름")}: {_e(aliases)}</p>' if aliases else ''}
      <p class="entity-source"><a href="{_e(C.genrank_entity_url(slug, lang))}" target="_blank" rel="noopener">{_e(i18n.ATTR[lang])}</a> · {_e(name)} · {_t(lang, "edition week", "측정 주")} <span class="mono">{_e(week_disp)}</span> · {_t(lang, "methodology", "방법론")} <span class="mono">v{_e(method or '—')}</span></p>
    </header>

    <section class="section section-tight">
      <h2 class="section-title">{_t(lang, "GenRank rank by category", "카테고리별 GenRank 순위")}</h2>
      <ol class="cat-rank-list">{cats_html}</ol>
    </section>

    {f'<section class="section section-tight"><h2 class="section-title">{_t(lang, "Rank trend, last 4 weeks", "최근 4주 순위 추이")}</h2>{trend_html}</section>' if trend_html else ''}

    {cta}

    <section class="section section-tight">
      <h2 class="section-title">{_t(lang, "Mentioned alongside", "함께 언급된 브랜드")}</h2>
      {co_html}
      <p class="section-note">{_t(lang, f"Ordered by how often each brand appeared next to {name} in the same AI answers.", f"같은 AI 답변에서 {_e(name)}과 나란히 언급된 횟수가 많은 순서입니다.")}</p>
    </section>

    <section class="section section-tight">
      <h2 class="section-title">{_e(q_title)}</h2>
      {q_html}
      <p class="section-note">{_t(lang, "Mention rate and average rank follow GenRank.com measurements over the last 4 weeks.", "언급률과 평균 순위는 최근 4주 GenRank.com 측정 기준입니다.")}</p>
    </section>
  </article>
  <section class="section section-tight">
    <p class="source-line"><a href="{_e(C.genrank_entity_url(slug, lang))}" target="_blank" rel="noopener">{_e(i18n.ATTR[lang])}</a> · {_e(name)} · {_t(lang, "edition week", "측정 주")} <span class="mono">{_e(week_disp)}</span> · {_t(lang, "methodology", "방법론")} <span class="mono">v{_e(method or '—')}</span></p>
  </section>
</main>
{footer(ctx, week=week, methodology=method)}"""
    return page(
        ctx=ctx,
        title=title,
        description=desc,
        path=path,
        body=body,
        og_title=f"{name} — {top_rank_txt} | {site['name']}",
        og_description=desc,
        og_image_path=f"/og.png?{og_q}",
        json_ld=ld,
    )


# --------------------------------------------------------------------------- #
# QUESTION
# --------------------------------------------------------------------------- #
def question_page(*, ctx: dict, qres: dict, playable_map: dict, primary_key: str | None) -> str:
    lang = _lang(ctx)
    site = _site(lang)
    q = qres.get("question") or {}
    slug = q.get("slug") or ""
    text = q.get("text") or _t(lang, "Question", "질문")
    week = qres.get("week_start") or ctx.get("week")
    method = qres.get("methodology_version") or ctx.get("methodology")
    models = {m.get("model_id"): m for m in (qres.get("models") or [])}
    responses = qres.get("responses") or []
    path = C.local_question_path(slug)
    ctx = dict(ctx)
    ctx["page_path"] = path
    week_disp = week or _t(lang, "checking", "확인 중")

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
        w_txt = f"{_t(lang, 'weight', '가중치')} {round(float(weight) * 100)}%" if isinstance(weight, (int, float)) else ""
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
  <div class="chips">{ent_chips or '<span class="notice">' + _e(_t(lang, "This service returned no brands in this week's answer.", "이 서비스는 이번 주 답변에서 브랜드를 뽑지 못했습니다.")) + '</span>'}</div>
  {f'<ul class="answer-cites">' + _e(_t(lang, "Citations", "인용 출처")) + f': {cite_html}</ul>' if cite_html else ''}
</article>"""
        )

    faq_answer = _t(
        lang,
        "GenRank.com asked 6 AI services this question and counted the brands mentioned in their answers.",
        "GenRank.com 한국어 인덱스가 AI 서비스 6곳에 이 질문을 던져 답변에 언급된 브랜드를 집계한 결과입니다.",
    )
    ld = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": text, "acceptedAnswer": {"@type": "Answer", "text": faq_answer}}
        ],
    }

    top_items = []
    for i, e in enumerate(ranked):
        hits_txt = _t(lang, f"mentioned by {e['hits']} services", f"{e['hits']}개 서비스 언급")
        top_items.append(
            f'<li class="rk-row"><span class="rk-rank mono">{i + 1}</span><a class="rk-name" href="{_e(C.local_entity_path(e["slug"]))}">{_e(e["name"])}</a><span class="rk-score mono">{_e(hits_txt)}</span><a class="rk-out" href="{_e(C.genrank_entity_url(e["slug"], lang))}" target="_blank" rel="noopener" aria-label="{_e(_t(lang, "on GenRank.com", "GenRank.com에서"))} {_e(e["name"])}">GenRank ↗</a></li>'
        )
    top_ents = "".join(top_items)

    primary_cat = playable_map.get(primary_key) if primary_key else None
    cta = ""
    if primary_cat:
        pcname = _cat_display(primary_cat, lang)
        if lang == "en":
            line = f"See the ranking inside the AI's head for ‘{text}’ through a blind trial."
            btn = f"Start a {pcname} blind trial"
        else:
            line = f"‘{text}’에 답한 AI들의 머릿속 순위를, 블라인드 재판으로 직접 확인해 보세요."
            btn = f"{pcname} 블라인드 재판 시작"
        cta = f"""<div class="entity-cta">
  <p class="kicker">{_t(lang, "The court this question belongs to", "이 질문이 속한 법정")}</p>
  <p class="entity-cta-line">{_e(line)}</p>
  <a class="btn btn-stamp" href="{_e(C.local_category_path(primary_cat['key']))}">{_e(btn)}</a>
</div>"""

    if lang == "en":
        desc = (
            f"What GenRank.com found when it asked {len(responses)} AI services ‘{text}’. "
            f"{ranked[0]['name'] if ranked else 'Brands'} and {max(0, len(ranked) - 1)} more were mentioned (edition week {week})."
        )[:155]
        page_title = f"“{text}” — brands named by 6 AI services | {site['name']}"
        q_kicker = "GenRank.com question · asked to 6 AI services"
        top_title = "Brands the AI services named for this question"
        top_note = "A brand mentioned several times in one answer still counts once. Ordered by the number of AI services that named it."
        answer_title = "Rank order pulled from each service's answer"
        answer_note = f"Full answers and citations are on the <a href=\"{_e(C.genrank_question_url(slug, lang))}\" target=\"_blank\" rel=\"noopener\">GenRank.com question page</a>."
    else:
        desc = (
            f"‘{text}’에 대해 GenRank.com이 AI 서비스 {len(responses)}곳의 답변에서 브랜드를 집계한 결과. "
            f"{ranked[0]['name'] if ranked else '브랜드'} 등 {len(ranked)}개가 언급됐습니다(측정 주 {week} 주)."
        )[:155]
        page_title = f"“{text}” — AI 6곳이 부른 브랜드 | {site['name']}"
        q_kicker = "GenRank.com 질문 · AI 6곳에 물어본 진짜 질문"
        top_title = "AI 서비스들이 이 질문에 부른 브랜드"
        top_note = "한 답변에서 같은 브랜드가 여러 번 나와도 한 번으로 셉니다. 언급한 AI 서비스 수가 많은 순서입니다."
        answer_title = "서비스별 답변에서 뽑힌 순서"
        answer_note = f"답변 원문과 인용 출처는 <a href=\"{_e(C.genrank_question_url(slug, lang))}\" target=\"_blank\" rel=\"noopener\">GenRank.com 질문 페이지</a>에서 볼 수 있습니다."

    body = f"""{masthead(ctx)}
<main id="main">
  <nav class="crumbs" aria-label="{_e(_t(lang, "Breadcrumb", "위치"))}"><a href="/">{_t(lang, "Court home", "재판소 홈")}</a><span aria-hidden="true">/</span>{f'<a href="{_e(C.local_category_path(primary_cat["key"]))}">{_e(_cat_display(primary_cat, lang))}</a><span aria-hidden="true">/</span>' if primary_cat else ''}<span aria-current="page">{_t(lang, "Question", "질문")}</span></nav>
  <article class="question">
    <header class="entity-head">
      <p class="kicker">{_e(q_kicker)}</p>
      <h1 class="entity-title">“{_e(text)}”</h1>
      <p class="entity-source"><a href="{_e(C.genrank_question_url(slug, lang))}" target="_blank" rel="noopener">{_e(i18n.ATTR[lang])}</a> · {_t(lang, "question page", "질문 페이지")} · {_t(lang, "edition week", "측정 주")} <span class="mono">{_e(week_disp)}</span> · {_t(lang, "methodology", "방법론")} <span class="mono">v{_e(method or '—')}</span></p>
    </header>

    <section class="section section-tight">
      <h2 class="section-title">{_e(top_title)}</h2>
      <ol class="rk-list">{top_ents or '<li class="notice">' + _e(_t(lang, "No brands counted yet.", "아직 집계된 브랜드가 없습니다.")) + '</li>'}</ol>
      <p class="section-note">{_e(top_note)}</p>
    </section>

    {cta}

    <section class="section section-tight">
      <h2 class="section-title">{_e(answer_title)}</h2>
      <div class="answer-grid">{''.join(answer_cards) or '<p class="notice">' + _e(_t(lang, "No answer records this week.", "이번 주 답변 기록이 없습니다.")) + '</p>'}</div>
      <p class="section-note">{answer_note}</p>
    </section>
  </article>
</main>
{footer(ctx, week=week, methodology=method)}"""
    return page(
        ctx=ctx,
        title=page_title,
        description=desc,
        path=path,
        body=body,
        og_title=f"“{text}” — GenRank.com question",
        og_description=desc,
        og_image_path="/og.png?" + urlencode({"t": "question", "c": text[:28], "k": primary_key or "", "w": week or "", "m": method or "", "lang": lang}),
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
    blind: dict | None = None,
) -> str:
    lang = _lang(ctx)
    site = _site(lang)
    key = category["key"]
    name = _cat_display(category, lang)
    by = (rival or {}).get("by")
    week = (info or {}).get("week_start")
    method = (info or {}).get("methodology_version")
    ctx = dict(ctx)
    if blind:
        # v2.4 BLIND challenge (?seed=&fp=<token>&fn=<name>): the challenger's picks
        # must never appear in the HTML, canonical, og:url or any link on this page.
        fn = (blind.get("fn") or "").strip()[:20]
        path = f"/vs/{quote(key, safe='')}?seed={seed}" + (f"&rounds={rounds}" if rounds != C.ROUNDS_DEFAULT else "")
    else:
        fn = ""
        path = f"/vs/{quote(key, safe='')}?" + urlencode({k: v for k, v in {"seed": seed, "pick": (rival or {}).get("pick"), "by": by}.items() if v})
    ctx["page_path"] = path
    week_disp = week or _t(lang, "checking", "확인 중")

    if lang == "en":
        if blind:
            who = fn or "A friend"
            title = f"{who}'s blind challenge: the same {name} bracket | {site['name']}"
            desc = f"Bracket #{seed}: {who} finished first, picks hidden. Finish all {rounds} rounds to open the 3-way showdown — you vs {who} vs 6 AI panels."
        elif by:
            title = f"{by}'s challenge: the same {name} bracket | {site['name']}"
            desc = f"Bracket #{seed}: {by} finished first. Take on the exact same matchups in the same order and compare your #1s."
        else:
            title = f"{name} challenge · same bracket #{seed} | {site['name']}"
            desc = f"Play the same {name} blind trial as a friend on bracket #{seed}: same rivals, same order."
    else:
        if blind:
            who = fn or "친구"
            title = f"{who} 님의 블라인드 도전장: {name} 같은 대진표 | {site['name']}"
            desc = f"대진표 #{seed}로 {who} 님이 먼저 판결했습니다. 선택은 비공개 — {rounds}라운드를 모두 마치면 나 vs {who} vs AI 6곳 3자 대결이 열립니다."
        elif by:
            title = f"{by} 님의 도전장: {name} 같은 대진표 도전 | {site['name']}"
            desc = f"대진표 #{seed}로 {by} 님이 먼저 판결했습니다. 똑같은 상대와 순서로 블라인드 재판에 도전하고 두 사람의 1위를 견줘 보세요."
        else:
            title = f"{name} 도전장 · 같은 대진표 #{seed} | {site['name']}"
            desc = f"대진표 #{seed}로 친구와 똑같은 {name} 블라인드 재판을 해 보세요. 같은 상대, 같은 순서로 진행됩니다."

    rank_txt = lambda n: _t(lang, f"#{n}", f"{n}위")
    rival_html = ""
    if blind:
        who = fn or _t(lang, "친구", "친구")
        if lang == "en":
            line = f"<strong>{_e(who)}</strong> answered this bracket first. Their picks stay sealed until you finish all {rounds} rounds."
            note = f"Then the 3-way courtroom opens: round agreement, who rebelled harder against the AI consensus, and whose stake-weighted conviction score takes the gavel. (You vs {_e(who)} vs the 6 AI panels.)"
            bkicker = "A blind challenge has arrived · picks sealed"
        else:
            line = f"<strong>{_e(who)}</strong> 님이 이 대진표에 먼저 답했습니다. 선택은 당신이 {rounds}라운드를 모두 마칠 때까지 열리지 않습니다."
            note = f"끝까지 고르면 3자 역전 법정이 열립니다: 라운드별 일치율, 누가 더 AI에 반란했는지, 확신 베팅 반란 점수로 법봉의 주인이 가려집니다. (나 vs {_e(who)} vs AI 6곳)"
            bkicker = "블라인드 도전장이 도착했습니다 · 선택 비공개"
        rival_html = f"""<section class="challenge-card challenge-card-blind" data-blind-card aria-label="{_e(_t(lang, "Blind challenge", "블라인드 도전장"))}">
  <p class="kicker">{_e(bkicker)}</p>
  <p class="challenge-line">{line}</p>
  <p class="challenge-note">{note}</p>
</section>"""
    elif rival and rival.get("pick") and rival_verdict:
        rv = rival_verdict["champion"]
        if lang == "en":
            rv_line = f"<strong>{_e(by or 'The first player')}</strong> crowned <strong>{_e(rv['name'])}</strong> as #1 on this bracket."
        else:
            rv_line = f"<strong>{_e(by or '먼저 판결한 사람')}</strong> 님이 이 대진표에서 <strong>{_e(rv['name'])}</strong>{_josa(rv['name'], '을', '를')} 1위로 뽑았습니다."
        rival_html = f"""<section class="challenge-card" aria-label="{_e(_t(lang, "Challenge", "도전장"))}">
  <p class="kicker">{_t(lang, "A challenge has arrived", "도전장이 도착했습니다")}</p>
  <p class="challenge-line">{rv_line}</p>
  <p class="challenge-meta mono">GenRank {_e(rank_txt(rv['rank']))} / {rival_verdict['category'].get('total') or '—'} · {_t(lang, "AI compliance", "AI 순응도")} {rival_verdict['ai_compliance_pct']}% · {_e(rival_verdict['verdict']['title'])} · <a class="rn-mini" href="{_e(rv['genrank_url'])}" target="_blank" rel="noopener" aria-label="{_e(_t(lang, "on GenRank.com", "GenRank.com에서"))} {_e(rv['name'])}">GenRank.com ↗</a></p>
  <p class="challenge-note">{_t(lang, f"The same {rival_verdict['rounds']} rounds are waiting for you. Copy the picks, or go the exact opposite way.", f"당신에게는 똑같은 {rival_verdict['rounds']}번의 대결이 기다리고 있습니다. 같은 선택을 해도 되고, 정반대로 가도 됩니다.")}</p>
</section>"""
    else:
        if lang == "en":
            line = f"Bracket <strong>#{seed}</strong> · {rounds} rounds. Whoever receives this address plays the exact same rivals in the exact same order as you."
            note = "When you finish, copy the challenge link from your receipt and send it to a friend. They play the same bracket and we compare your #1s by GenRank rank."
            kicker = "Same-bracket challenge"
        else:
            line = f"대진표 <strong>#{seed}</strong> · {rounds}번의 대결. 이 주소를 받은 사람은 누구나 당신과 똑같은 상대, 똑같은 순서로 재판합니다."
            note = "재판을 마치면 영수증에서 ‘도전장 링크’를 복사해 친구에게 보내 보세요. 친구가 같은 대진표로 재판하면 두 사람의 1위를 GenRank 순위로 견줍니다."
            kicker = "같은 대진표 도전"
        rival_html = f"""<section class="challenge-card challenge-card-open" aria-label="{_e(_t(lang, "Bracket info", "대진표 안내"))}">
  <p class="kicker">{_e(kicker)}</p>
  <p class="challenge-line">{line}</p>
  <p class="challenge-note">{_e(note)}</p>
</section>"""

    if lang == "en":
        sub = (
            f'GenRank edition week <span class="mono">{_e(week_disp)}</span> · <span class="mono">{_e((info or {}).get("total") or category.get("brands") or 0)}</span> ranked brands · '
            f'methodology <span class="mono">v{_e(method or "—")}</span> · bracket <span class="mono">#{seed}</span>'
        )
        court_kicker = f"Same-bracket challenge · {name}"
        court_title = f"{_e(name)} — {rounds} rounds of the challenge"
    else:
        sub = (
            f'GenRank 측정 주 <span class="mono">{_e(week_disp)}</span> 주 · 전체 <span class="mono">{_e((info or {}).get("total") or category.get("brands") or 0)}</span>개 브랜드 · '
            f'방법론 <span class="mono">v{_e(method or "—")}</span> · 대진표 <span class="mono">#{seed}</span>'
        )
        court_kicker = f"같은 대진표 도전 · {_e(name)}"
        court_title = f"{_e(name)}, 도전장의 {rounds}번"
    court = court_section(
        category={"key": key},
        seed=seed,
        rounds=rounds,
        mode="vs",
        kicker=court_kicker,
        title_html=court_title,
        sub_html=sub,
        bracket_public=bracket_public,
        court_error=court_error,
        rival=rival if (rival and rival.get("pick") and not blind) else None,
        blind=blind,
        heading_tag="h1",
        lang=lang,
    )

    body = f"""{masthead(ctx)}
<main id="main">
  <nav class="crumbs" aria-label="{_e(_t(lang, "Breadcrumb", "위치"))}"><a href="/">{_t(lang, "Court home", "재판소 홈")}</a><span aria-hidden="true">/</span><a href="{_e(C.local_category_path(key))}">{_e(name)}</a><span aria-hidden="true">/</span><span aria-current="page">{_t(lang, "Challenge", "도전장")}</span></nav>
  {rival_html}
  {court}
  <section class="section section-tight">
    <p class="source-line"><a href="{_e(C.genrank_category_url(key, lang))}" target="_blank" rel="noopener">{_e(i18n.ATTR[lang])}</a> · {_e(name)} · {_t(lang, "edition week", "측정 주")} <span class="mono">{_e(week_disp)}</span> · {_t(lang, "methodology", "방법론")} <span class="mono">v{_e(method or '—')}</span></p>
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
        og_image_path="/og.png?" + urlencode({"t": "vs", "k": key, "w": week or "", "c": name, "m": method or "", "lang": lang}),
    )


# --------------------------------------------------------------------------- #
# RECEIPT page
# --------------------------------------------------------------------------- #
def receipt_page(*, ctx: dict, verdict: dict, stale: bool = False) -> str:
    lang = verdict.get("lang") or _lang(ctx)
    ctx = dict(ctx)
    ctx["lang"] = lang
    site = _site(lang)
    cat = verdict["category"]
    champ = verdict["champion"]
    v = verdict["verdict"]
    key = cat["key"]
    cat_name = cat.get("name") or cat.get("name_ko") or key
    path = verdict["share"]["receipt_path"]
    ctx["page_path"] = path
    rank_txt = _t(lang, f"#{champ['rank']}", f"{champ['rank']}위")
    if lang == "en":
        title = f"{cat_name} verdict: your #1 is {champ['name']} (GenRank {rank_txt}) · {v['title']} | {site['name']}"
        desc = (
            f"Result of {verdict['rounds']} blind picks. Your #1 {champ['name']} is GenRank.com {cat_name} {rank_txt}, "
            f"AI compliance {verdict['ai_compliance_pct']}% · verdict ‘{v['title']}’."
        )[:155]
    else:
        title = f"{cat_name} 재판 결과: 내 1위 {champ['name']} (GenRank {champ['rank']}위) · {v['title']} | {site['name']}"
        desc = (
            f"블라인드 {verdict['rounds']}번의 선택 결과. 당신의 1위 {champ['name']}은 GenRank.com {cat_name} {champ['rank']}위, "
            f"AI 순응도 {verdict['ai_compliance_pct']}% · 판정 ‘{v['title']}’."
        )[:155]
    og_q = urlencode(
        {
            "t": "receipt",
            "k": key,
            "cn": cat_name,
            "c": champ["name"],
            "r": champ["rank"],
            "p": verdict["ai_compliance_pct"],
            "vt": v["title"],
            "w": cat.get("week_start") or "",
            "m": cat.get("methodology_version") or "",
            "lang": lang,
        }
    )
    receipt = render_receipt(verdict, base=ctx["base"])
    actions = render_receipt_actions(verdict, base=ctx["base"])
    jury_html = render_ai_jury(verdict)
    week_disp = cat.get("week_start") or _t(lang, "checking", "확인 중")
    stale_html = stale_banner(ctx) if stale else ""

    body = f"""{masthead(ctx)}
<main id="main">
  {stale_html}
  <nav class="crumbs" aria-label="{_e(_t(lang, "Breadcrumb", "위치"))}"><a href="/">{_t(lang, "Court home", "재판소 홈")}</a><span aria-hidden="true">/</span><a href="{_e(C.local_category_path(key))}">{_e(cat_name)}</a><span aria-hidden="true">/</span><span aria-current="page">{_t(lang, "Verdict receipt", "판결 영수증")}</span></nav>
  <section class="receipt-page">
    <header class="receipt-page-head">
      <p class="kicker">{_e(cat_name)} · {_t(lang, f"bracket #{verdict['seed']} · {verdict['rounds']} rounds", f"대진표 #{verdict['seed']} · {verdict['rounds']}전 {verdict['rounds']}선")}</p>
      <h1 class="receipt-page-title">{_t(lang, "Verdict receipt", "판결 영수증")}</h1>
      <p class="receipt-page-sub">{_t(lang, "The picks live in this address, so the same result replays for anyone you send it to.", "이 영수증은 주소에 선택이 그대로 담겨 있어 누구에게 보내도 같은 결과가 재현됩니다.")}</p>
    </header>
    <div class="receipt-unit" data-receipt-unit>
      <div class="receipt-slot" data-verdict-slot data-verdict="{verdict_json_attr(verdict)}">
        {receipt}
      </div>
      {actions}
    </div>
    {jury_html}
  </section>
  <section class="section section-tight">
    <p class="source-line"><a href="{_e(C.genrank_category_url(key, lang))}" target="_blank" rel="noopener">{_e(i18n.ATTR[lang])}</a> · {_e(cat_name)} · {_t(lang, "edition week", "측정 주")} <span class="mono">{_e(week_disp)}</span> · {_t(lang, "methodology", "방법론")} <span class="mono">v{_e(cat.get('methodology_version') or '—')}</span></p>
    <p class="section-more"><a class="link-arrow" href="{_e(C.local_category_path(key))}">{_e(cat_name)} {_t(lang, "page →", "페이지로 →")}</a> <a class="link-arrow" href="/#categories">{_t(lang, "Play another category →", "다른 카테고리로 재판하기 →")}</a></p>
  </section>
</main>
{footer(ctx, week=cat.get('week_start'), methodology=cat.get('methodology_version'))}"""
    return page(
        ctx=ctx,
        title=title,
        description=desc,
        path=path,
        body=body,
        og_title=_t(lang, f"My #1 {champ['name']} ({rank_txt}) · {v['title']} — {site['name']}", f"내 1위 {champ['name']} ({champ['rank']}위) · {v['title']} — {site['name']}"),
        og_description=desc,
        og_image_path=f"/og.png?{og_q}",
        og_type="article",
        canonical=ctx["base"] + path,
    )


# --------------------------------------------------------------------------- #
# ERROR PAGE
# --------------------------------------------------------------------------- #
def error_page(*, ctx: dict, status: int, title: str, message: str, detail: str | None = None, back_href: str = "/", back_label: str | None = None) -> str:
    lang = _lang(ctx)
    labels = {
        "en": {400: "Bad request", 404: "Not found", 405: "Method not allowed", 410: "Removed item", 429: "Rate limit", 500: "Server error", 503: "Temporary outage"},
        "ko": {400: "요청 오류", 404: "찾을 수 없음", 405: "허용되지 않는 요청", 410: "제거된 항목", 429: "요청 한도", 500: "서버 오류", 503: "일시적 장애"},
    }[lang]
    label = labels.get(status, _t(lang, "Error", "오류"))
    if back_label is None:
        back_label = _t(lang, "Back to the court home", "재판소 홈으로")
    body = f"""{masthead(ctx)}
<main id="main">
  <section class="error-page">
    <p class="kicker">{_e(label)} · {status}</p>
    <h1 class="error-title">{_e(title)}</h1>
    <p class="error-msg">{_e(message)}</p>
    {f'<p class="error-detail mono">{_e(detail)}</p>' if detail else ''}
    <p class="error-links"><a class="btn btn-ink" href="{_e(back_href)}">{_e(back_label)}</a> <a class="btn" href="/#categories">{_t(lang, "Find a category", "카테고리 찾기")}</a> <a class="btn" href="/">{_t(lang, "Today's court", "오늘의 법정")}</a></p>
  </section>
</main>
{footer(ctx)}"""
    return page(ctx=ctx, title=f"{title} | {_site(lang)['name']}", description=message[:150], path="/", body=body, noindex=True)
