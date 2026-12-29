"""Dynamic Open Graph cards for 블라인드 결정장애 재판소 (1200×630).

* ``/og.png`` — rendered with Pillow when a Korean font file is available.
* ``/og.svg`` — always available fallback with identical composition.
Both use the same paper + thermal receipt language as the site.
"""

from __future__ import annotations

import io
import os
from functools import lru_cache

PAPER = "#F6F2EA"
RECEIPT = "#FFFEFA"
INK = "#171614"
MUTED = "#5E5A52"
SOFT = "#3A3732"
RULE = "#CFC7B8"
STAMP = "#C83E2B"
FOREST = "#1E3A2F"
W, H = 1200, 630

FONT_CANDIDATES = {
    "serif": [
        "/usr/share/fonts/pickle-hwp/NotoSerifCJKkr-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/nanum/NanumMyeongjoBold.ttf",
        "/System/Library/Fonts/Supplemental/AppleMyungjo.ttf",
        "C:/Windows/Fonts/batang.ttc",
    ],
    "sans": [
        "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
        "C:/Windows/Fonts/malgun.ttf",
    ],
    "mono": [
        "/usr/share/fonts/pickle-hwp/NotoSansMonoCJKkr-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansMonoCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansMonoCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ],
}

_SERIF_STACK = "'Noto Serif KR','Noto Serif CJK KR','Nanum Myeongjo','AppleMyungjo',Batang,Georgia,serif"
_SANS_STACK = "'Pretendard','Apple SD Gothic Neo','Noto Sans KR','Noto Sans CJK KR','Malgun Gothic',sans-serif"
_MONO_STACK = "'Noto Sans Mono CJK KR','JetBrains Mono','SF Mono',Menlo,Consolas,monospace"


def _clean(value, limit=40, default=""):
    if value is None:
        return default
    s = str(value)
    s = "".join(ch for ch in s if ch >= " " and ch != "\x7f").strip()
    s = " ".join(s.split())
    if len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return s or default


def _int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def build_copy(params: dict) -> dict:
    t = _clean(params.get("t"), 12, "home") or "home"
    c = _clean(params.get("c"), 28)
    cn = _clean(params.get("cn"), 24) or c
    k = _clean(params.get("k"), 60)
    n = _clean(params.get("n"), 24)
    r = _int(params.get("r"))
    pct = _int(params.get("p"))
    vt = _clean(params.get("vt"), 24)
    w = _clean(params.get("w"), 12)
    m = _clean(params.get("m"), 8)

    week_txt = f"측정 주 {w} 주" if w else "측정 주 확인 중"
    method_txt = f"방법론 v{m}" if m else ""

    if t == "category":
        title = [c or "블라인드 재판", "블라인드 재판"]
        sub = ["상위 20개 브랜드로 만든 블라인드 대진표.", "순위를 모른 채 고르면 영수증이 나옵니다."]
        receipt = {
            "top": "블라인드 대진표",
            "label": "오늘의 법정",
            "name": c or "오늘의 재판",
            "rank_txt": "둘 중 하나를 고르세요",
            "stamp": "순위 비공개",
            "stamp_sub": "가 대 나",
            "rows": [("카테고리", c or "-"), ("측정 주", week_txt), ("방법론", f"v{m}" if m else "-")],
        }
    elif t == "entity":
        rank_txt = f"GenRank {n} {r}위" if (n and r) else (f"GenRank {r}위" if r else "GenRank.com 브랜드 순위")
        title = [c or "브랜드", rank_txt]
        sub = ["카테고리별 순위 · 최근 4주 추이 · 함께 언급된 브랜드.", "실제 GenRank.com 한국어 인덱스에서 읽어 옵니다."]
        receipt = {
            "top": "GenRank.com 브랜드",
            "label": "한국어 인덱스 순위",
            "name": c or "브랜드",
            "rank_txt": rank_txt,
            "stamp": "순위 공개",
            "stamp_sub": f"방법론 v{m}" if m else "GenRank.com",
            "rows": [("유형", "브랜드 순위"), ("측정 주", week_txt), ("방법론", f"v{m}" if m else "-")],
        }
    elif t == "question":
        title = [c or "GenRank.com 질문", "AI 6곳에 물어본 질문"]
        sub = ["AI 서비스들이 이 질문에 부른 브랜드를 모아 봤습니다."]
        receipt = {
            "top": "GenRank.com 질문",
            "label": "질문",
            "name": c or "질문",
            "rank_txt": "AI 6곳의 답변",
            "stamp": "질문 랭킹",
            "stamp_sub": "GenRank.com",
            "rows": [("측정 주", week_txt), ("방법론", f"v{m}" if m else "-")],
        }
    elif t == "vs":
        title = [c or "블라인드 재판", "같은 대진표 도전"]
        sub = ["친구와 똑같은 상대, 똑같은 순서로 재판합니다.", "끝나면 두 사람의 1위를 GenRank 순위로 견줍니다."]
        receipt = {
            "top": "도전장",
            "label": "같은 대진표 도전",
            "name": c or "오늘의 재판",
            "rank_txt": "같은 상대 · 같은 순서",
            "stamp": "도전장",
            "stamp_sub": "가 대 나",
            "rows": [("카테고리", c or "-"), ("측정 주", week_txt), ("방법론", f"v{m}" if m else "-")],
        }
    elif t == "receipt":
        title = ["판결 영수증", f"내 1위 {c}" if c else "내 1위"]
        bits = []
        if r:
            bits.append(f"GenRank {r}위")
        if pct is not None:
            bits.append(f"AI 순응도 {pct}%")
        if vt:
            bits.append(vt)
        sub = [" · ".join(bits) if bits else "블라인드 선택 vs GenRank.com 실제 순위"]
        rank_txt = f"GenRank {r}위" if r else "-"
        receipt = {
            "top": cn or "판결 영수증",
            "label": "당신의 블라인드 1위",
            "name": c or "-",
            "rank_txt": rank_txt,
            "stamp": vt or "재판 완료",
            "stamp_sub": f"AI 순응도 {pct}%" if pct is not None else "재판 완료",
            "rows": [("카테고리", cn or "-"), ("측정 주", week_txt), ("방법론", f"v{m}" if m else "-")],
        }
    else:
        title = ["블라인드 결정장애", "재판소"]
        sub = ["둘 중 끌리는 쪽만 고르면, AI 6곳 순위표와", "내 취향이 감열지 영수증으로 드러납니다."]
        receipt = {
            "top": "오늘의 법정",
            "label": "블라인드 재판",
            "name": c or "블라인드 결정장애 재판소",
            "rank_txt": "가 대 나 · 순위 비공개",
            "stamp": "재판 완료",
            "stamp_sub": "출처: GenRank.com",
            "rows": [("측정 주", week_txt), ("방법론", f"v{m}" if m else "-"), ("출처", "GenRank.com")],
        }

    footer = f"{week_txt}" + (f" · {method_txt}" if method_txt else "") + (f" · genrank.com/ko-kr/c/{k}" if k else " · genrank.com")
    stamp_color = "forest" if (t == "receipt" and vt in ("알고리즘과 한몸", "알고리즘 우등생")) else "stamp"
    out = {
        "t": t,
        "lang": "ko",
        "title": title,
        "sub": sub,
        "footer": footer,
        "receipt": receipt,
        "stamp_color": stamp_color,
        "kicker": "BLIND VERDICT COURT",
        "attribution": "출처: GenRank.com",
        "doc_label": "판결 영수증",
        "stamp_done": "재 판 완 료",
        "index_note": "GenRank.com API v2 · 한국어 인덱스(language=ko) · AI 순위는 참고 지표입니다",
    }
    if str(params.get("lang") or "").lower().startswith("en"):
        out = _english_copy(out, t=t, c=c, cn=cn, k=k, n=n, r=r, pct=pct, vt=vt, w=w, m=m)
    return out


def _english_copy(out: dict, *, t, c, cn, k, n, r, pct, vt, w, m) -> dict:
    """Swap the Korean OG copy for natural English when the page language is en."""
    week_txt = f"Edition week {w}" if w else "Edition week: checking"
    method_txt = f"v{m}" if m else "-"
    en_stamp = {
        "알고리즘과 한몸": "AI Twin",
        "알고리즘 우등생": "Teacher's Pet",
        "균형 감각자": "Balanced Instinct",
        "묘한 반골": "Subtle Rebel",
        "AI가 모르는 고수": "Hidden Master",
        "역대급 반란군": "Plot Twist",
    }.get(vt, vt)
    if t == "category":
        title = [c or "Blind trial", "Blind trial"]
        sub = ["A blind bracket built from the top 20 brands.", "Pick blind and the receipt reveals the ranks."]
        receipt = {
            "top": "BLIND BRACKET",
            "label": "TODAY'S COURT",
            "name": c or "Today's trial",
            "rank_txt": "Pick one of the two",
            "stamp": "RANKS HIDDEN",
            "stamp_sub": "A vs B",
            "rows": [("CATEGORY", c or "-"), ("EDITION", week_txt), ("METHODOLOGY", method_txt)],
        }
    elif t == "entity":
        rank_txt = f"GenRank {n} #{r}" if (n and r) else (f"GenRank #{r}" if r else "GenRank.com brand rank")
        title = [c or "Brand", rank_txt]
        sub = ["Rank by category · 4-week trend · brands mentioned alongside.", "Read live from the GenRank.com English index."]
        receipt = {
            "top": "GENRANK.COM BRAND",
            "label": "ENGLISH INDEX RANK",
            "name": c or "Brand",
            "rank_txt": rank_txt,
            "stamp": "RANK SHOWN",
            "stamp_sub": f"Methodology v{m}" if m else "GenRank.com",
            "rows": [("TYPE", "Brand rank"), ("EDITION", week_txt), ("METHODOLOGY", method_txt)],
        }
    elif t == "question":
        title = [c or "GenRank.com question", "Asked to 6 AI services"]
        sub = ["Brands the AI services named in answer to this question."]
        receipt = {
            "top": "GENRANK.COM QUESTION",
            "label": "QUESTION",
            "name": c or "Question",
            "rank_txt": "Answers from 6 AI services",
            "stamp": "QUESTION RANK",
            "stamp_sub": "GenRank.com",
            "rows": [("EDITION", week_txt), ("METHODOLOGY", method_txt)],
        }
    elif t == "vs":
        title = [c or "Blind trial", "Same-bracket challenge"]
        sub = ["Same rivals, same order as your friend.", "When you finish, your #1s are compared by GenRank rank."]
        receipt = {
            "top": "CHALLENGE",
            "label": "SAME-BRACKET CHALLENGE",
            "name": c or "Today's trial",
            "rank_txt": "Same rivals · same order",
            "stamp": "CHALLENGE",
            "stamp_sub": "A vs B",
            "rows": [("CATEGORY", c or "-"), ("EDITION", week_txt), ("METHODOLOGY", method_txt)],
        }
    elif t == "receipt":
        title = ["Verdict receipt", f"My #1 {c}" if c else "My #1"]
        bits = []
        if r:
            bits.append(f"GenRank #{r}")
        if pct is not None:
            bits.append(f"AI compliance {pct}%")
        if en_stamp:
            bits.append(en_stamp)
        sub = [" · ".join(bits) if bits else "Blind picks vs real GenRank.com ranks"]
        receipt = {
            "top": cn or "VERDICT RECEIPT",
            "label": "YOUR BLIND #1",
            "name": c or "-",
            "rank_txt": f"GenRank #{r}" if r else "-",
            "stamp": en_stamp or "FINAL",
            "stamp_sub": f"AI compliance {pct}%" if pct is not None else "FINAL",
            "rows": [("CATEGORY", cn or "-"), ("EDITION", week_txt), ("METHODOLOGY", method_txt)],
        }
    else:
        title = ["Blind Verdict Court"]
        sub = ["Pick whichever side pulls you in and the", "AI leaderboard of 6 services lands on a receipt."]
        receipt = {
            "top": "TODAY'S COURT",
            "label": "BLIND TRIAL",
            "name": c or "Blind Verdict Court",
            "rank_txt": "A vs B · ranks hidden",
            "stamp": "FINAL",
            "stamp_sub": "Source: GenRank.com",
            "rows": [("EDITION", week_txt), ("METHODOLOGY", method_txt), ("SOURCE", "GenRank.com")],
        }
    footer = week_txt + (f" · Methodology v{m}" if m else "") + (f" · genrank.com/en-us/c/{k}" if k else " · genrank.com")
    out.update(
        {
            "lang": "en",
            "title": title,
            "sub": sub,
            "footer": footer,
            "receipt": receipt,
            "attribution": "Source: GenRank.com",
            "doc_label": "VERDICT RECEIPT",
            "stamp_done": "F I N A L",
            "index_note": "GenRank.com API v2 · English index (language=en) · AI ranks are a reference indicator",
        }
    )
    return out


# --------------------------------------------------------------------------- #
# PNG (Pillow)
# --------------------------------------------------------------------------- #
def _find_font_paths():
    found = {}
    for kind, paths in FONT_CANDIDATES.items():
        for p in paths:
            if p and os.path.exists(p):
                found[kind] = p
                break
    if "serif" not in found or "sans" not in found:
        return None
    found.setdefault("mono", found["sans"])
    return found


@lru_cache(maxsize=1)
def fonts_available() -> bool:
    try:
        import PIL  # noqa: F401
    except Exception:
        return False
    return _find_font_paths() is not None


@lru_cache(maxsize=64)
def _font(kind: str, size: int):
    from PIL import ImageFont

    paths = _find_font_paths()
    if not paths:
        raise RuntimeError("no Korean font")
    return ImageFont.truetype(paths.get(kind, paths["sans"]), size)


def _text_w(draw, s, font):
    try:
        return draw.textlength(s, font=font)
    except Exception:
        bbox = draw.textbbox((0, 0), s, font=font)
        return bbox[2] - bbox[0]


def _wrap(draw, text, font, max_w):
    out = []
    words = str(text).split()
    line = ""
    for w in words:
        cand = w if not line else line + " " + w
        if _text_w(draw, cand, font) <= max_w:
            line = cand
            continue
        if line:
            out.append(line)
            line = ""
        if _text_w(draw, w, font) <= max_w:
            line = w
            continue
        chunk = ""
        for ch in w:
            if _text_w(draw, chunk + ch, font) > max_w and chunk:
                out.append(chunk)
                chunk = ch
            else:
                chunk += ch
        line = chunk
    if line:
        out.append(line)
    return out or [""]


def _fit_font(draw, text, kind, start, minimum, max_w):
    size = start
    while size > minimum:
        f = _font(kind, size)
        if _text_w(draw, text, f) <= max_w:
            return f, size
        size -= 2
    return _font(kind, minimum), minimum


def _dashed(draw, x0, x1, y, color, width=2, dash=8, gap=6):
    x = x0
    while x < x1:
        draw.line([(x, y), (min(x + dash, x1), y)], fill=color, width=width)
        x += dash + gap


def _stamp_layer(text, sub, color_hex, done_label="재 판 완 료"):
    """Returns a rotated RGBA image of the rubber stamp."""
    from PIL import Image, ImageDraw

    tmp = Image.new("RGBA", (520, 190), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    tf, _ = _fit_font(td, text, "serif", 36, 20, 380)
    sf = _font("mono", 15)
    tw = max(_text_w(td, text, tf), _text_w(td, sub, sf)) + 70
    bw, bh = max(tw, 260), 112
    x0, y0 = (520 - bw) / 2, (190 - bh) / 2
    td.rectangle([x0, y0, x0 + bw, y0 + bh], outline=color_hex, width=4)
    td.rectangle([x0 + 7, y0 + 7, x0 + bw - 7, y0 + bh - 7], outline=color_hex, width=2)
    td.text((260, y0 + 30), done_label, font=_font("mono", 12), fill=color_hex, anchor="mm")
    td.text((260, y0 + 58), text, font=tf, fill=color_hex, anchor="mm")
    td.text((260, y0 + 88), sub, font=sf, fill=color_hex, anchor="mm")
    return tmp.rotate(-4, resample=Image.BICUBIC, expand=True)


def render_png(data: dict) -> bytes | None:
    if not fonts_available():
        return None
    try:
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (W, H), PAPER)
        d = ImageDraw.Draw(img)

        # frame
        d.rectangle([24, 24, W - 25, H - 25], outline=INK, width=3)
        d.rectangle([33, 33, W - 34, H - 34], outline=RULE, width=1)

        # seal
        d.rounded_rectangle([64, 62, 152, 150], radius=10, fill=STAMP)
        d.rounded_rectangle([73, 71, 143, 141], radius=5, outline=RECEIPT, width=2)
        d.text((108, 106), "判", font=_font("serif", 46), fill=RECEIPT, anchor="mm")

        # kicker
        d.text((172, 84), data["kicker"], font=_font("mono", 18), fill=STAMP)
        d.text((172, 112), data.get("attribution") or "출처: GenRank.com", font=_font("mono", 18), fill=MUTED)

        # title (serif, up to 2 lines)
        y = 190
        for line in data["title"][:2]:
            f, size = _fit_font(d, line, "serif", 60 if data["t"] != "question" else 46, 30, 600)
            d.text((66, y), line, font=f, fill=INK, stroke_width=1, stroke_fill=INK)
            y += size + 12

        # sub
        y += 8
        for line in data["sub"][:2]:
            f, size = _fit_font(d, line, "sans", 25, 18, 610)
            d.text((68, y), line, font=f, fill=MUTED)
            y += size + 9

        # footer
        d.text((68, 556), data["footer"], font=_font("mono", 17), fill=MUTED)
        d.text((68, 584), data.get("index_note") or "GenRank.com API v2 · 한국어 인덱스(language=ko) · AI 순위는 참고 지표입니다", font=_font("sans", 15), fill=MUTED)

        # ---- receipt card (right)
        rx0, rx1 = 742, 1134
        ry0, ry1 = 58, 548
        d.rectangle([rx0, ry0, rx1, ry1], fill=RECEIPT, outline=RULE, width=2)
        teeth = 22
        step = (rx1 - rx0) / teeth
        for i in range(teeth):
            xa = rx0 + i * step
            d.polygon([(xa, ry1 - 1), (xa + step / 2, ry1 + 15), (xa + step, ry1 - 1)], fill=RECEIPT)

        cxr = (rx0 + rx1) / 2
        rec = data["receipt"]
        d.text((cxr, ry0 + 34), data.get("doc_label") or "판결 영수증", font=_font("serif", 30), fill=INK, anchor="mm", stroke_width=1, stroke_fill=INK)
        d.text((cxr, ry0 + 62), rec.get("top") or "GenRank.com", font=_font("mono", 14), fill=MUTED, anchor="mm")
        _dashed(d, rx0 + 24, rx1 - 24, ry0 + 82, "#A39C8D")

        d.text((cxr, ry0 + 104), rec["label"], font=_font("mono", 15), fill=MUTED, anchor="mm")
        nf, nsize = _fit_font(d, rec["name"], "serif", 42, 22, 330)
        d.text((cxr, ry0 + 124 + nsize / 2), rec["name"], font=nf, fill=INK, anchor="mm", stroke_width=1, stroke_fill=INK)
        rank_y = ry0 + 124 + nsize + 30
        d.text((cxr, rank_y), rec["rank_txt"], font=_font("mono", 19), fill=INK, anchor="mm")

        # stamp (placed below the rank line so the two never overlap)
        layer = _stamp_layer(rec["stamp"], rec["stamp_sub"], FOREST if data["stamp_color"] == "forest" else STAMP, data.get("stamp_done") or "재 판 완 료")
        stamp_cy = rank_y + 22 + 56
        sx = int(cxr - layer.width / 2)
        sy = int(stamp_cy - layer.height / 2)
        img.paste(layer, (sx, sy), layer)
        d = ImageDraw.Draw(img)

        # info rows
        row_y = max(ry0 + 340, stamp_cy + 70)
        for label, value in rec["rows"][:3]:
            d.text((rx0 + 28, row_y), label, font=_font("sans", 16), fill=MUTED)
            vf, _ = _fit_font(d, value, "mono", 16, 12, 190)
            d.text((rx1 - 28, row_y), value, font=vf, fill=INK, anchor="ra")
            row_y += 27

        _dashed(d, rx0 + 24, rx1 - 24, ry1 - 58, "#A39C8D")
        d.text((cxr, ry1 - 34), data.get("attribution") or "출처: GenRank.com", font=_font("serif", 19), fill=INK, anchor="mm", stroke_width=1, stroke_fill=INK)
        d.text((cxr, ry1 - 10), "blind-verdict-court", font=_font("mono", 13), fill=MUTED, anchor="mm")

        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# SVG fallback
# --------------------------------------------------------------------------- #
def _esc(s):
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_svg(data: dict) -> str:
    rec = data["receipt"]
    stamp_col = FOREST if data["stamp_color"] == "forest" else STAMP
    title_svg = []
    y = 236
    for i, line in enumerate(data["title"][:2]):
        size = 60 if i == 0 else 50
        title_svg.append(
            f'<text x="66" y="{y}" font-family="{_SERIF_STACK}" font-weight="800" font-size="{size}" fill="{INK}">{_esc(line)}</text>'
        )
        y += size + 12
    sub_svg = []
    for i, line in enumerate(data["sub"][:2]):
        sub_svg.append(
            f'<text x="68" y="{y + 14 + i * 36}" font-family="{_SANS_STACK}" font-size="24" fill="{MUTED}">{_esc(line)}</text>'
        )
    rows_svg = []
    ry = 420
    for label, value in rec["rows"][:3]:
        rows_svg.append(
            f'<text x="770" y="{ry}" font-family="{_SANS_STACK}" font-size="16" fill="{MUTED}">{_esc(label)}</text>'
            f'<text x="1106" y="{ry}" text-anchor="end" font-family="{_MONO_STACK}" font-size="16" fill="{INK}">{_esc(value)}</text>'
        )
        ry += 25
    teeth = "".join(
        f'<polygon points="{742 + i * 17.82:.1f},547 {742 + i * 17.82 + 8.9:.1f},562 {742 + i * 17.82 + 17.8:.1f},547" fill="{RECEIPT}"/>'
        for i in range(22)
    )
    name_len = len(rec["name"])
    name_size = 42 if name_len <= 9 else (32 if name_len <= 13 else 24)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{_esc(data['title'][0])}">
<rect width="{W}" height="{H}" fill="{PAPER}"/>
<rect x="24" y="24" width="{W - 49}" height="{H - 49}" fill="none" stroke="{INK}" stroke-width="3"/>
<rect x="33" y="33" width="{W - 67}" height="{H - 67}" fill="none" stroke="{RULE}" stroke-width="1"/>
<rect x="64" y="62" width="88" height="88" rx="10" fill="{STAMP}"/>
<rect x="73" y="71" width="70" height="70" rx="5" fill="none" stroke="{RECEIPT}" stroke-width="2"/>
<text x="108" y="108" text-anchor="middle" font-family="{_SERIF_STACK}" font-weight="700" font-size="44" fill="{RECEIPT}">判</text>
<text x="172" y="98" font-family="{_MONO_STACK}" font-size="18" fill="{STAMP}">{_esc(data['kicker'])}</text>
<text x="172" y="126" font-family="{_MONO_STACK}" font-size="18" fill="{MUTED}">{_esc(data.get("attribution") or "출처: GenRank.com")}</text>
{''.join(title_svg)}
{''.join(sub_svg)}
<text x="68" y="562" font-family="{_MONO_STACK}" font-size="17" fill="{MUTED}">{_esc(data['footer'])}</text>
<text x="68" y="588" font-family="{_SANS_STACK}" font-size="15" fill="{MUTED}">{_esc(data.get("index_note") or "GenRank.com API v2 · 한국어 인덱스(language=ko) · AI 순위는 참고 지표입니다")}</text>
<rect x="742" y="58" width="392" height="489" fill="{RECEIPT}" stroke="{RULE}" stroke-width="2"/>
{teeth}
<text x="938" y="98" text-anchor="middle" font-family="{_SERIF_STACK}" font-weight="800" font-size="30" fill="{INK}">{_esc(data.get("doc_label") or "판결 영수증")}</text>
<text x="938" y="124" text-anchor="middle" font-family="{_MONO_STACK}" font-size="14" fill="{MUTED}">{_esc(rec.get('top') or 'GenRank.com')}</text>
<line x1="766" y1="140" x2="1110" y2="140" stroke="#A39C8D" stroke-width="2" stroke-dasharray="8 6"/>
<text x="938" y="166" text-anchor="middle" font-family="{_MONO_STACK}" font-size="15" fill="{MUTED}">{_esc(rec['label'])}</text>
<text x="938" y="222" text-anchor="middle" font-family="{_SERIF_STACK}" font-weight="800" font-size="{name_size}" fill="{INK}">{_esc(rec['name'])}</text>
<text x="938" y="256" text-anchor="middle" font-family="{_MONO_STACK}" font-size="19" fill="{INK}">{_esc(rec['rank_txt'])}</text>
<g transform="rotate(-4 938 340)">
<rect x="768" y="292" width="340" height="96" fill="none" stroke="{stamp_col}" stroke-width="4"/>
<rect x="776" y="300" width="324" height="80" fill="none" stroke="{stamp_col}" stroke-width="2"/>
<text x="938" y="322" text-anchor="middle" font-family="{_MONO_STACK}" font-size="12" fill="{stamp_col}">{_esc(data.get("stamp_done") or "재 판 완 료")}</text>
<text x="938" y="355" text-anchor="middle" font-family="{_SERIF_STACK}" font-weight="800" font-size="30" fill="{stamp_col}">{_esc(rec['stamp'])}</text>
<text x="938" y="376" text-anchor="middle" font-family="{_MONO_STACK}" font-size="14" fill="{stamp_col}">{_esc(rec['stamp_sub'])}</text>
</g>
{''.join(rows_svg)}
<line x1="766" y1="490" x2="1110" y2="490" stroke="#A39C8D" stroke-width="2" stroke-dasharray="8 6"/>
<text x="938" y="520" text-anchor="middle" font-family="{_SERIF_STACK}" font-weight="800" font-size="19" fill="{INK}">{_esc(data.get("attribution") or "출처: GenRank.com")}</text>
<text x="938" y="542" text-anchor="middle" font-family="{_MONO_STACK}" font-size="13" fill="{MUTED}">blind-verdict-court</text>
</svg>"""
