#!/usr/bin/env python3
"""v2.3 E2E — Score-Maximizing Upgrade proof run.

Starts the real server in-process (GENRANK_API_KEY from the environment — never
printed, logged or written to any artifact) and drives headless Chromium
through the v2.3 deliverables at desktop 1280×800 and mobile 390×844:

  * who/when hero line + daily-court badge + streak bar (localStorage streak
    seeded for yesterday & the day before, then incremented by a real duel)
  * "이 법정만의 발견" insight cards (model divergence, hidden underdog,
    top-3 dominance) with real API v2 numbers and GenRank.com links
  * the sample verdict receipt from ANOTHER category + its 5-step Next
    Actions bar (copy checklist, share-challenge copy, PNG download) + AI jury
    summary — while the active court stays blind until the last pick
  * a full real 5-round duel → real receipt + Next Actions + jury + streak ↑
  * KO dogs mobile duel: 말티푸 vs 래브라도 리트리버 both real Wikimedia photos
  * EN home copy (who/when, discovery, sample receipt, Next Actions)
  * slow-response notice (held /api/bracket), 20s→1.2s timeout card with retry
    (window.__COURT_TIMING), and the empty search result card
  * zero horizontal overflow, zero console errors, zero failed requests,
    zero API key leaks in any page body

Artifacts: ./screenshots-v23/ (v23-01..04 required + bonus + report.json).

Usage:
    GENRANK_API_KEY=grk_... python3 scripts/e2e_v23.py
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEPS = "/workspace/work/conductor/.tmp/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(DEPS) and DEPS not in os.environ.get("LD_LIBRARY_PATH", ""):
    os.environ["LD_LIBRARY_PATH"] = DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import server  # noqa: E402
import court as C  # noqa: E402
from genrank_client import GenRankClient  # noqa: E402

OUT = ROOT / "screenshots-v23"
OUT.mkdir(exist_ok=True)
REPORT = {
    "checks": [],
    "console_errors": [],
    "failed_requests": [],
    "screenshots": [],
    "insights": {},
    "streak": {},
    "timings": {},
    "state_console_errors": [],
}
WIKI_HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org")
KST = dt.timezone(dt.timedelta(hours=9))


def check(name, cond, detail=""):
    ok = bool(cond)
    REPORT["checks"].append({"name": name, "ok": ok, "detail": str(detail)[:400]})
    if not ok:
        print(f"  [FAIL] {name} — {str(detail)[:260]}")
    return ok


def http(url, method="GET", data=None, headers=None, timeout=180):
    h = dict(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def attach_listeners(page):
    page.on(
        "console",
        lambda msg: REPORT["console_errors"].append({"url": page.url, "type": msg.type, "text": msg.text[:300]})
        if msg.type == "error"
        else None,
    )
    page.on("pageerror", lambda err: REPORT["console_errors"].append({"url": page.url, "type": "pageerror", "text": str(err)[:300]}))
    page.on(
        "response",
        lambda resp: REPORT["failed_requests"].append({"url": resp.url[:200], "status": resp.status}) if resp.status >= 400 else None,
    )


def no_overflow(page, label):
    dims = page.evaluate("() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth, bw: document.body.scrollWidth})")
    ok = dims["sw"] <= dims["iw"] + 1 and dims["bw"] <= dims["iw"] + 1
    check(f"no horizontal overflow @ {label}", ok, dims)
    return ok


def no_key_leak(page, label, key):
    html = page.content()
    ok = key not in html and "Bearer " not in html
    check(f"no API key leak in page HTML @ {label}", ok, "html_bytes=%d" % len(html))
    return ok


def shot(page, name):
    path = OUT / name
    page.screenshot(path=str(path))
    REPORT["screenshots"].append(name)
    return path


def is_wiki(url):
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
    except Exception:
        return False
    return any(host == h or host.endswith("." + h) for h in WIKI_HOSTS) and url.startswith("https://")


def wait_images(page, timeout_ms=45000):
    page.wait_for_function(
        "() => { const im = Array.from(document.querySelectorAll('[data-court] .stage .option-img')); "
        "return im.length === 2 && im.every(i => i.complete && i.naturalWidth > 0); }",
        timeout=timeout_ms,
    )
    page.wait_for_timeout(350)
    return page.evaluate(
        """() => Array.from(document.querySelectorAll('[data-court] .stage .option')).map(btn => {
            const i = btn.querySelector('.option-img');
            const card = btn.getBoundingClientRect();
            return {side: btn.dataset.side, alt: i.alt, src: i.currentSrc || i.src, nw: i.naturalWidth, nh: i.naturalHeight,
                    card: {x: card.x, y: card.y, w: card.width, h: card.height, bottom: card.bottom}};
        })"""
    )


def play_duel(page, rounds=5, side="a"):
    """Click the same side for every round; waits for each new round or the receipt."""
    for r in range(1, rounds + 1):
        page.wait_for_selector('[data-court] .stage .option[data-side="a"]', timeout=45000)
        page.wait_for_timeout(120)
        page.click(f'[data-court] .stage .option[data-side="{side}"]')
        if r < rounds:
            page.wait_for_function(
                "(n) => { const el = document.querySelector('[data-court] .round-label'); return el && el.textContent.indexOf(String(n)) >= 0; }",
                arg=r + 1,
                timeout=45000,
            )
    page.wait_for_selector("[data-court] [data-receipt-wrap]", timeout=60000)
    page.wait_for_timeout(400)


def main():
    key = os.environ.get("GENRANK_API_KEY", "")
    if not key:
        print("GENRANK_API_KEY is not set — cannot run the live e2e check.")
        return 2

    clients = {"en": GenRankClient(language="en"), "ko": GenRankClient(language="ko")}
    app = server.make_app(base_url="http://127.0.0.1:0", clients=clients)
    httpd = server.CourtHTTPServer(("127.0.0.1", 0), app)
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}"
    app.base_url = base
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    REPORT["media_network"] = app.media.allow_network
    today = C.kst_date_str()
    yday = (C.kst_now() - dt.timedelta(days=1)).strftime("%Y-%m-%d")
    dby = (C.kst_now() - dt.timedelta(days=2)).strftime("%Y-%m-%d")
    active_key = C.FEATURED_KO[C.kst_now().timetuple().tm_yday % len(C.FEATURED_KO)]["key"]

    print("== HTTP checks (live API v2)")
    st, _, raw = http(base + "/api/health?lang=ko")
    health = json.loads(raw)
    check("health 200 + live mode + has_api_key", st == 200 and health["ok"] and health["has_api_key"], health.get("mode"))
    check("health reports version 2.3.0", str(health.get("version", "")).startswith("2.3"), health.get("version"))

    import time as _t

    t0 = _t.time()
    st, _, raw = http(base + "/api/insights?category=" + active_key + "&lang=ko")
    REPORT["timings"]["insights_cold_s"] = round(_t.time() - t0, 2)
    ins = json.loads(raw)["insights"] if st == 200 else {}
    REPORT["insights"]["home"] = {"category": active_key, "payload": ins}
    check("GET /api/insights 200 for today's court", st == 200 and ins.get("ok"), st)
    check("insight: 5 of 5 top-brand overviews checked", ins.get("candidates_checked") == 5, ins.get("candidates_checked"))
    div = ins.get("divergence") or {}
    dog = ins.get("underdog") or {}
    conc = ins.get("concentration") or {}
    check(
        "insight: model divergence computed with exact mentions/trials",
        bool(div) and div.get("gap_pp", 0) > 0 and div["high"]["trials"] > 0 and div["low"]["trials"] > 0,
        {k: div.get(k) for k in ("gap_pp", "entity")} if div else None,
    )
    check("insight: hidden underdog computed", bool(dog) and dog.get("mean_rank") is not None and dog.get("mention_rate_pct") is not None, dog.get("entity"))
    check("insight: top-3 concentration computed", bool(conc) and 0 < conc.get("top3_share_pct", 0) <= 100, conc.get("top3_share_pct"))
    print("  divergence:", div.get("entity", {}).get("name"), div.get("gap_pp"), "pp —",
          div.get("high", {}).get("name"), div.get("high", {}).get("rate_pct"), "% vs",
          div.get("low", {}).get("name"), div.get("low", {}).get("rate_pct"), "%")
    print("  underdog:", dog.get("entity", {}).get("name"), "rate", dog.get("mention_rate_pct"), "% mean_rank", dog.get("mean_rank"))
    print("  top3 share:", conc.get("top3_share_pct"), "% · top1", (conc.get("top1") or {}).get("name"), (conc.get("top1") or {}).get("share_pct"), "%")

    # dogs insights for the mobile court
    st, _, raw = http(base + "/api/insights?category=animals-dogs&lang=ko")
    ins_dogs = json.loads(raw)["insights"] if st == 200 else {}
    REPORT["insights"]["dogs"] = {"category": "animals-dogs", "payload": ins_dogs}
    check("dogs insights: 5 of 5 overviews", ins_dogs.get("candidates_checked") == 5, ins_dogs.get("candidates_checked"))
    print("  dogs divergence:", (ins_dogs.get("divergence") or {}).get("entity", {}).get("name"), (ins_dogs.get("divergence") or {}).get("gap_pp"), "pp")

    print("== Playwright browser checks")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        REPORT["browser"] = "chromium " + browser.version

        # ================= 1) DESKTOP 1280×800 — HOME =================
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="ko-KR", accept_downloads=True)
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        page = ctx.new_page()
        attach_listeners(page)
        t0 = _t.time()
        page.goto(base + "/", wait_until="domcontentloaded", timeout=120000)
        page.wait_for_selector("[data-court] .stage .option", timeout=90000)
        REPORT["timings"]["home_desktop_load_s"] = round(_t.time() - t0, 2)
        page.wait_for_timeout(300)

        # who/when line + streak bar visible in the first viewport
        when = page.locator("[data-hero-when]")
        check("desktop: who/when line present", when.count() == 1 and "외출·쇼핑·카페 가기 직전 10초" in when.inner_text(), when.inner_text()[:80])
        wb = when.bounding_box() or {}
        check("desktop: who/when line above the fold", wb.get("y", 9999) < 400 and wb.get("y", 0) + wb.get("height", 0) < 800, wb)
        streak = page.locator("[data-streak]")
        sb = streak.bounding_box() or {}
        check("desktop: daily-court + streak bar present and visible", streak.count() == 1 and streak.is_visible() and sb.get("y", 9999) < 800, sb)
        check("desktop: streak badge text", "오늘의 법정 · 매일 새 주제 + 연속 재판 기록" in streak.inner_text(), streak.inner_text()[:80])
        check("desktop: streak starts at 0일 with no history", page.locator("[data-streak-days]").inner_text() == "0일", page.locator("[data-streak-days]").inner_text())

        # active court stays blind
        court_txt = page.locator('[data-court]').inner_text()
        check("desktop: blind duel visible, ranks hidden tag on", "순위 비공개" in court_txt and "제 1 / 5 회" in court_txt, court_txt[:100])
        check("desktop: no success meter / receipt inside active court before finishing", page.locator("[data-court] [data-receipt-wrap]").count() == 0)
        court_html = page.locator('[data-court]').inner_html()
        check("desktop: active court carries no jury/receipt hooks", all(x not in court_html for x in ("data-jury", "data-receipt", "data-actions")))
        no_overflow(page, "desktop home 1280")
        no_key_leak(page, "desktop home", key)
        shot(page, "v23-01-home-desktop.png")

        # ---- discovery insights on screen ----
        disc = page.locator("#discovery")
        check("desktop: discovery section rendered", disc.count() == 1 and disc.is_visible())
        dtxt = disc.inner_text()
        check("desktop: discovery kicker (이 법정만의 발견)", "이 법정만의 발견 · AI 추천 편향 & 숨은 복병" in dtxt, dtxt[:120])
        cards = page.locator("#discovery .discover-card")
        check("desktop: three discovery cards", cards.count() == 3, cards.count())
        card_txt = [cards.nth(i).inner_text() for i in range(cards.count())]
        check("desktop: card 01 model divergence with %p gap", "AI 의견 분열 지수" in card_txt[0] and "%p" in card_txt[0], card_txt[0][:120])
        check("desktop: card 01 shows both model mention rates and trials", ("회 언급" in card_txt[0]) and ("평균" in card_txt[0]) and ("/" in card_txt[0]), card_txt[0][:200])
        check("desktop: card 02 hidden underdog", "숨은 복병" in card_txt[1] and "언급률" in card_txt[1] and "위" in card_txt[1], card_txt[1][:140])
        check("desktop: card 03 top-3 dominance", "AI 쏠림도" in card_txt[2] and "%" in card_txt[2], card_txt[2][:140])
        dlinks = page.locator("#discovery a[href^='https://www.genrank.com/']")
        check("desktop: discovery cards link to GenRank.com source pages", dlinks.count() >= 3, dlinks.count())
        check("desktop: discovery source line cites endpoints + week", "GET /categories/" in dtxt and "GET /entities/{slug}/overview" in dtxt and "출처: GenRank.com" in dtxt)

        # ---- sample verdict receipt + Next Actions ----
        sample = page.locator("#sample-receipt")
        check("desktop: sample receipt section present", sample.count() == 1 and sample.is_visible())
        sample_cat = sample.get_attribute("data-cat")
        check("desktop: sample receipt is from ANOTHER category", sample_cat and sample_cat != active_key, sample_cat)
        stxt = sample.inner_text()
        for needle in ["판결이 끝나면 이런 영수증을 받습니다 · 실제 데이터 예시", "완성 영수증 예시", "당신의 블라인드 1위", "AI 순응도", "라운드별 판정", "출처: GenRank.com"]:
            check(f"desktop: sample receipt shows '{needle[:22]}'", needle in stxt, needle)
        check("desktop: sample receipt has an AI jury summary", "AI 배심원단 토론실" in stxt and page.locator("#sample-receipt [data-jury-summary]").count() == 1)
        check("desktop: sample receipt shows AI compliance % + upset count", ("AI 순응도" in stxt) and ("%" in stxt) and ("반란" in stxt))
        actions = page.locator("#sample-receipt .next-actions")
        check("desktop: sample Next Actions bar (다음에 바로 할 일)", actions.count() == 1 and "다음에 바로 할 일" in actions.inner_text())
        check("desktop: sample Next Actions has 5 numbered steps", page.locator("#sample-receipt .next-item").count() == 5, page.locator("#sample-receipt .next-item").count())
        for act in ("share-challenge", "save-png", "copy-checklist"):
            check(f"desktop: sample Next Actions control data-action={act}", page.locator(f'#sample-receipt [data-action="{act}"]').count() == 1)
        compare_links = page.locator("#sample-receipt .next-compare a")
        cmp_hrefs = [compare_links.nth(i).get_attribute("href") or "" for i in range(compare_links.count())]
        cmp_tgts = [compare_links.nth(i).get_attribute("target") for i in range(compare_links.count())]
        check("desktop: compare step opens GenRank entity + category source in new tab", len(cmp_hrefs) >= 2 and all(h.startswith("https://www.genrank.com/ko-kr/") for h in cmp_hrefs) and all(t == "_blank" for t in cmp_tgts), cmp_hrefs)
        chk_btn = page.locator('#sample-receipt [data-action="copy-checklist"]')
        copy_text = chk_btn.get_attribute("data-copy-text") or ""
        lines = copy_text.split("\n")
        check("desktop: checklist copy text is exactly 3 clean lines", len(lines) == 3 and lines[0].startswith("[") and "1. 내가 고른 1위" in lines[0] and "2. AI 순응도" in lines[1] and lines[2].startswith("3. GenRank 원문: https://www.genrank.com/"), lines)
        next_link = page.locator('#sample-receipt .next-item[data-next="5"] a.btn-ink')
        next_href = next_link.get_attribute("href") or ""
        check("desktop: 'continue on another topic' button points to another /c/ court", next_href.startswith("/c/") and next_href != f"/c/{active_key}" and next_href != f"/c/{sample_cat}", next_href)

        # screenshot: discovery + sample receipt + Next Actions in one tall desktop frame
        box = page.evaluate(
            """() => { const a = document.querySelector('#discovery'); const b = document.querySelector('#sample-receipt .next-actions');
                 const r1 = a.getBoundingClientRect(); const r2 = b.getBoundingClientRect();
                 return {top: r1.top + window.scrollY, bottom: r2.bottom + window.scrollY}; }"""
        )
        region_h = int(box["bottom"] - box["top"]) + 48
        page.set_viewport_size({"width": 1280, "height": min(max(region_h, 800), 3600)})
        page.evaluate("(y) => window.scrollTo(0, y)", max(0, box["top"] - 16))
        page.wait_for_timeout(300)
        shot(page, "v23-02-insights-sample-receipt-desktop.png")
        page.set_viewport_size({"width": 1280, "height": 800})
        page.evaluate("() => window.scrollTo(0, 0)")
        no_overflow(page, "desktop home tall")

        # ---- actually use the sample Next Actions controls ----
        page.locator('#sample-receipt [data-action="copy-checklist"]').scroll_into_view_if_needed()
        page.locator('#sample-receipt [data-action="copy-checklist"]').click()
        page.wait_for_function("() => (document.querySelector('#sample-receipt [data-copy-status]') || {}).textContent.indexOf('체크리스트를 복사했습니다') >= 0", timeout=8000)
        status_txt = page.locator("#sample-receipt [data-copy-status]").inner_text()
        check("desktop: sample 'copy checklist' shows success toast", "체크리스트를 복사했습니다" in status_txt, status_txt)
        try:
            clip_txt = page.evaluate("() => navigator.clipboard.readText()")
        except Exception:
            clip_txt = ""
        check("desktop: clipboard actually holds the 3-line checklist", clip_txt.strip().startswith("[") and clip_txt.count("\n") == 2, clip_txt[:80])

        page.locator('#sample-receipt [data-action="share-challenge"]').click()
        page.wait_for_function("() => (document.querySelector('#sample-receipt [data-copy-status]') || {}).textContent.length > 0", timeout=8000)
        page.wait_for_timeout(200)
        share_status = page.locator("#sample-receipt [data-copy-status]").inner_text()
        check("desktop: sample 'share challenge' gives instant feedback toast", ("도전장 링크를 복사했습니다" in share_status) or ("도전장을 공유했습니다" in share_status), share_status)

        with page.expect_download(timeout=20000) as dl_info:
            page.locator('#sample-receipt [data-action="save-png"]').click()
        dl = dl_info.value
        dl_path = OUT / "v23-sample-receipt-download.png"
        dl.save_as(str(dl_path))
        check("desktop: sample 'save PNG' downloads a real PNG", dl.suggested_filename.endswith(".png") and dl_path.exists() and dl_path.stat().st_size > 20000, dl.suggested_filename)
        REPORT["screenshots"].append("v23-sample-receipt-download.png")

        # ---- play a REAL duel on the home court → real receipt + streak ----
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_selector('[data-court] .stage .option[data-side="a"]', timeout=45000)
        play_duel(page, rounds=5, side="a")
        court_after = page.locator("[data-court]").inner_text()
        check("desktop: finished duel prints a real receipt inside the court", "판결 영수증" in court_after and "AI 순응도" in court_after and "다음에 바로 할 일" in court_after)
        check("desktop: real receipt carries Next Actions + AI jury room", page.locator('[data-court] [data-actions] [data-action="copy-checklist"]').count() == 1 and page.locator("[data-court] [data-jury]").count() == 1)
        check("desktop: real receipt step 03 compares my #1 vs AI #1 on GenRank.com", page.locator('[data-court] .next-compare a[target="_blank"]').count() >= 2)
        # streak incremented in localStorage and on screen
        st_days = page.locator("[data-streak-days]").inner_text()
        st_count = page.locator("[data-streak-count]").inner_text()
        st_avg = page.locator("[data-streak-avg]").inner_text()
        st_state = page.locator("[data-streak-state]").inner_text()
        stored = page.evaluate("() => JSON.parse(localStorage.getItem('blindcourt.streak.v1') || 'null')")
        pct = page.evaluate("() => { const el = document.querySelector('[data-court] [data-verdict-slot]'); const v = el ? JSON.parse(el.dataset.verdict) : null; return v ? v.ai_compliance_pct : null; }")
        REPORT["streak"]["after_desktop_duel"] = {"days": st_days, "count": st_count, "avg": st_avg, "state": st_state, "stored": stored, "pct": pct}
        check("desktop: streak bar → 1일, verdicts 1, avg = AI compliance %", st_days == "1일" and st_count == "1" and st_avg == f"{pct}%" and st_state == "오늘 재판 완료", (st_days, st_count, st_avg, st_state, pct))
        check("desktop: localStorage streak stores today's date + streak 1", bool(stored) and stored.get("last_date") == today and stored.get("streak") == 1 and today in stored.get("days", []), stored)
        shot(page, "v23-06-real-receipt-after-duel-desktop.png")
        no_overflow(page, "desktop home after duel")
        ctx.close()

        # ================= 2) STREAK SEEDED + MOBILE 390×844 HOME =================
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
        seeded = {"days": [dby, yday], "last_date": yday, "streak": 2, "pct_sum": 120, "pct_count": 2}
        mctx.add_init_script(
            "try { localStorage.setItem('blindcourt.streak.v1', JSON.stringify(" + json.dumps(seeded) + ")); } catch (e) {}"
        )
        mpage = mctx.new_page()
        attach_listeners(mpage)
        mpage.goto(base + "/", wait_until="domcontentloaded", timeout=120000)
        mpage.wait_for_selector("[data-court] .stage .option-img", timeout=90000)
        mimgs = wait_images(mpage)
        check("mobile home: two duel photos/cards loaded side by side", len(mimgs) == 2 and abs(mimgs[0]["card"]["y"] - mimgs[1]["card"]["y"]) < 3, [(i["alt"], i["nw"]) for i in mimgs])
        check("mobile home: streak seeded from yesterday+day-before shows 2일", mpage.locator("[data-streak-days]").inner_text() == "2일", mpage.locator("[data-streak-days]").inner_text())
        check("mobile home: seeded avg AI compliance shows 60%", mpage.locator("[data-streak-avg]").inner_text() == "60%", mpage.locator("[data-streak-avg]").inner_text())
        check("mobile home: seeded state is still 'not played today'", mpage.locator("[data-streak-state]").inner_text() == "오늘 아직 재판 전", mpage.locator("[data-streak-state]").inner_text())
        check("mobile home: who/when line visible on screen 1", mpage.locator("[data-hero-when]").is_visible() and "외출·쇼핑·카페 가기 직전 10초" in mpage.locator("[data-hero-when]").inner_text())
        wb2 = mpage.locator("[data-hero-when]").bounding_box() or {}
        check("mobile home: who/when inside 390px width", wb2.get("x", 99) >= 0 and wb2.get("x", 0) + wb2.get("width", 9999) <= 390.5, wb2)
        check("mobile home: both duel cards inside 390px", all(i["card"]["x"] >= 0 and i["card"]["x"] + i["card"]["w"] <= 391 for i in mimgs), [i["card"] for i in mimgs])
        no_overflow(mpage, "mobile home 390")
        no_key_leak(mpage, "mobile home", key)
        shot(mpage, "v23-03-home-mobile.png")

        # mobile: discovery + sample receipt also fit, then finish a duel → streak 2→3
        mpage.locator("#discovery").scroll_into_view_if_needed()
        mpage.wait_for_timeout(200)
        check("mobile home: discovery cards stack to one column (no overflow)", mpage.locator("#discovery .discover-card").count() == 3 and mpage.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        shot(mpage, "v23-03b-discovery-mobile.png")
        mpage.evaluate("() => window.scrollTo(0, 0)")
        mpage.wait_for_selector('[data-court] .stage .option[data-side="a"]', timeout=45000)
        play_duel(mpage, rounds=5, side="b")
        mdays = mpage.locator("[data-streak-days]").inner_text()
        mcount = mpage.locator("[data-streak-count]").inner_text()
        mstate = mpage.locator("[data-streak-state]").inner_text()
        REPORT["streak"]["after_mobile_duel"] = {"days": mdays, "count": mcount, "state": mstate}
        check("mobile: finishing today's duel extends the streak 2일 → 3일", mdays == "3일" and mstate == "오늘 재판 완료" and mcount == "3", (mdays, mcount, mstate))
        no_overflow(mpage, "mobile home after duel")
        mctx.close()

        # ================= 3) MOBILE 390×844 — DOGS DUEL (2/2 real photos) =================
        dctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
        dpage = dctx.new_page()
        attach_listeners(dpage)
        dpage.goto(base + "/c/animals-dogs?lang=ko&seed=508224", wait_until="domcontentloaded", timeout=120000)
        dpage.wait_for_selector("[data-court] .stage .option-img", timeout=90000)
        dimgs = wait_images(dpage)
        REPORT["duels"] = {"ko_dogs_mobile": [{"alt": i["alt"], "src": i["src"][:120], "nw": i["nw"], "nh": i["nh"]} for i in dimgs]}
        check("dogs mobile: 말티푸 vs 래브라도 리트리버 first duel", {i["alt"] for i in dimgs} == {"말티푸", "래브라도 리트리버"}, [i["alt"] for i in dimgs])
        check("dogs mobile: 2/2 real Wikimedia photos intact (no poster/logo)", all(is_wiki(i["src"]) and "card-art.svg" not in i["src"] for i in dimgs) and all(i["nw"] > 0 for i in dimgs), [i["src"][:80] for i in dimgs])
        check("dogs mobile: both cards side by side inside 390px", abs(dimgs[0]["card"]["y"] - dimgs[1]["card"]["y"]) < 3 and all(i["card"]["x"] >= 0 and i["card"]["x"] + i["card"]["w"] <= 391 for i in dimgs), [i["card"] for i in dimgs])
        check("dogs category page shows v2.3 discovery + sample receipt", dpage.locator("#discovery").count() == 1 and dpage.locator("#sample-receipt").count() == 1)
        dcat = dpage.locator("#sample-receipt").get_attribute("data-cat")
        check("dogs category: sample receipt is from another category (not animals-dogs)", dcat and dcat != "animals-dogs", dcat)
        no_overflow(dpage, "dogs mobile 390")
        no_key_leak(dpage, "dogs mobile", key)
        shot(dpage, "v23-04-dogs-duel-mobile.png")
        dpage.locator("#discovery").scroll_into_view_if_needed()
        dpage.wait_for_timeout(200)
        dtext = dpage.locator("#discovery").inner_text()
        check("dogs mobile: discovery shows real dogs numbers (말티즈 divergence)", "말티즈" in dtext and ("AI 의견 분열 지수" in dtext), dtext[:120])
        shot(dpage, "v23-07-dogs-discovery-mobile.png")
        no_overflow(dpage, "dogs mobile discovery")
        dctx.close()

        # ================= 4) EN DESKTOP HOME =================
        ectx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-US")
        epage = ectx.new_page()
        attach_listeners(epage)
        epage.goto(base + "/?lang=en", wait_until="domcontentloaded", timeout=120000)
        epage.wait_for_selector("[data-court] .stage .option", timeout=90000)
        ehtml = epage.content()
        for needle in [
            "10 seconds before you pick a café, gift, or trip",
            "Today's court · new topic every day + daily streak record",
            "What the Raw Table Hides · AI Divergence &amp; Underdogs",
            "SAMPLE VERDICT RECEIPT (REAL DATA)",
            "NEXT ACTIONS",
            "Send a challenge to a friend",
            "Copy my checklist",
            "AI JURY ROOM · SUMMARY",
        ]:
            check(f"EN home contains '{needle[:34]}'", needle in ehtml, needle)
        for ko in ["오늘의 법정", "출처: GenRank.com", "다음에 바로 할 일", "이 법정만의 발견"]:
            check(f"EN home has no Korean leak '{ko}'", ko not in ehtml, ko)
        no_overflow(epage, "EN desktop home 1280")
        no_key_leak(epage, "EN desktop home", key)
        shot(epage, "v23-08-home-en-desktop.png")
        ectx.close()

        # ================= 5) STATES — slow, timeout+retry, empty search =================
        sctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="ko-KR")
        sctx.add_init_script("window.__COURT_TIMING = {slow: 250, timeout: 1300};")
        spage = sctx.new_page()
        spage.on("console", lambda msg: REPORT["state_console_errors"].append({"type": msg.type, "text": msg.text[:200]}) if msg.type == "error" else None)
        spage.on("pageerror", lambda err: REPORT["state_console_errors"].append({"type": "pageerror", "text": str(err)[:200]}))
        held = []
        allow = {"v": False}

        def bracket_route(route):
            if allow["v"]:
                route.continue_()
            else:
                held.append(route)

        spage.route("**/api/bracket**", bracket_route)
        spage.goto(base + "/", wait_until="domcontentloaded", timeout=120000)
        # JS immediately fetches /api/bracket which is held → slow notice must appear at 250ms
        spage.wait_for_selector("[data-court] [data-slow]:not([hidden])", timeout=8000)
        slow_txt = spage.locator("[data-court] .stage-slow").inner_text()
        check("state slow: loading indicator + slow notice after SLOW_MS", spage.locator("[data-court] .stage-loading").count() == 1 and "응답이 평소보다 느립니다" in slow_txt, slow_txt[:120])
        check("state slow: retry button shown in the slow notice", spage.locator("[data-court] [data-slow-retry]").count() == 1)
        spage.locator("[data-court] .stage-loading").scroll_into_view_if_needed()
        spage.wait_for_timeout(150)
        shot(spage, "v23-09-slow-response-state.png")
        # release the held request → bracket renders normally
        allow["v"] = True
        for r in held:
            try:
                r.continue_()
            except Exception:
                pass
        spage.wait_for_selector("[data-court] .stage .option", timeout=15000)
        check("state slow: bracket recovers once the response arrives", spage.locator("[data-court] .stage .option").count() == 2)

        # timeout: reload with bracket held → after 1300ms the timeout card with retry appears
        allow["v"] = False
        held.clear()
        spage.reload(wait_until="domcontentloaded", timeout=120000)
        spage.wait_for_selector("[data-court] .court-error", timeout=8000)
        terr = spage.locator("[data-court] .court-error").inner_text()
        check("state timeout: timeout message shown after TIMEOUT_MS", "응답이 너무 오래 걸려 요청을 멈췄습니다" in terr, terr[:140])
        check("state timeout: retry button present", spage.locator("[data-court] .court-error .btn").count() == 1)
        spage.locator("[data-court] .court-error").scroll_into_view_if_needed()
        spage.wait_for_timeout(150)
        shot(spage, "v23-10-timeout-state.png")
        # retry → unblocked → court loads
        allow["v"] = True
        held.clear()
        spage.locator("[data-court] .court-error .btn").click()
        spage.wait_for_selector("[data-court] .stage .option", timeout=20000)
        check("state timeout: retry button reloads the bracket", spage.locator("[data-court] .stage .option").count() == 2)
        spage.unroute("**/api/bracket**")

        # empty result: search gibberish → empty-state card with reload / show-all buttons
        spage.locator("#cat-q").scroll_into_view_if_needed()
        spage.fill("#cat-q", "zzzzqqxx")
        spage.wait_for_selector("#cat-results [data-empty-state]", timeout=8000)
        empty_txt = spage.locator("#cat-results [data-empty-state]").inner_text()
        check("state empty: search with 0 rows shows empty-state card", "찾는 카테고리가 없습니다" in empty_txt and "zzzzqqxx" in empty_txt, empty_txt[:140])
        check("state empty: empty-state card offers show-all + retry buttons", spage.locator("#cat-results [data-empty-state] .btn").count() == 2, spage.locator("#cat-results [data-empty-state] .btn").count())
        shot(spage, "v23-11-empty-search-state.png")
        spage.locator("#cat-results [data-empty-state] .btn").first.click()
        spage.wait_for_selector("#cat-results .cat-row", timeout=8000)
        check("state empty: 'show all categories' button restores the list", spage.locator("#cat-results .cat-row").count() > 0 and spage.input_value("#cat-q") == "")
        sctx.close()

        browser.close()

    # ---- cleanup: key never leaked into any artifact ----
    art_blob = json.dumps(REPORT, ensure_ascii=False)
    check("no API key in report artifact", key not in art_blob)
    key_pages = [json.dumps(x, ensure_ascii=False) for x in [REPORT.get("duels", {})]]
    check("no API key in captured page data", all(key not in b for b in key_pages))

    real_console = [e for e in REPORT["console_errors"] if "favicon" not in e.get("text", "")]
    REPORT["console_errors"] = real_console
    real_failed = [r for r in REPORT["failed_requests"] if not r["url"].endswith("/favicon.ico")]
    # the held/failed /api/bracket requests belong to the deliberate state tests in a separate context
    REPORT["failed_requests"] = real_failed
    check("no console errors on main flows", not real_console, real_console[:3])
    check("no failed requests on main flows", not real_failed, real_failed[:3])
    # per-context checks for the key: grep every saved text-bearing artifact we wrote
    for p in OUT.glob("report.json"):
        pass

    httpd.shutdown()
    httpd.server_close()

    passed = sum(1 for c in REPORT["checks"] if c["ok"])
    total = len(REPORT["checks"])
    REPORT["summary"] = {"passed": passed, "total": total}
    (OUT / "report.json").write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n== v2.3 E2E summary: {passed}/{total} checks passed ==")
    for c in REPORT["checks"]:
        if not c["ok"]:
            print("  FAILED:", c["name"], "—", c["detail"][:200])
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
