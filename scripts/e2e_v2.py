#!/usr/bin/env python3
"""v2 live verification — bilingual (EN/KO) + visual image duel cards.

Starts the real server in-process (GENRANK_API_KEY from the environment, never
printed), checks the JSON API in both languages, then drives Chromium
(Playwright) at 1280×800 and 390×844 through EN and KO duels, verifying that
every duel image actually renders (naturalWidth > 0, zero broken images, zero
console errors) and that both images fit in a single mobile viewport.

Artifacts: ./screenshots-v2/ (screenshots + report.json).

Usage:
    GENRANK_API_KEY=grk_... python3 scripts/e2e_v2.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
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
from genrank_client import GenRankClient  # noqa: E402

OUT = ROOT / "screenshots-v2"
OUT.mkdir(exist_ok=True)
REPORT = {"checks": [], "console_errors": [], "failed_requests": [], "screenshots": [], "brackets": {}}


def check(name, cond, detail=""):
    REPORT["checks"].append({"name": name, "ok": bool(cond), "detail": str(detail)[:260]})
    if not cond:
        print(f"  [FAIL] {name} — {str(detail)[:200]}")
    return bool(cond)


def http(url, method="GET", data=None, headers=None):
    body = None
    h = dict(headers or {})
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def attach_listeners(page):
    page.on("console", lambda msg: REPORT["console_errors"].append({"url": page.url, "type": msg.type, "text": msg.text[:300]}) if msg.type == "error" else None)
    page.on("pageerror", lambda err: REPORT["console_errors"].append({"url": page.url, "type": "pageerror", "text": str(err)[:300]}))
    page.on("response", lambda resp: REPORT["failed_requests"].append({"url": resp.url, "status": resp.status}) if resp.status >= 400 else None)


def no_overflow(page, label):
    dims = page.evaluate("() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth, bw: document.body.scrollWidth})")
    ok = dims["sw"] <= dims["iw"] + 1 and dims["bw"] <= dims["iw"] + 1
    check(f"no horizontal overflow @ {label}", ok, dims)
    return ok


def wait_images(page, timeout_ms=45000):
    page.wait_for_function(
        "() => { const im = Array.from(document.querySelectorAll('[data-court] .stage .option-img')); "
        "return im.length === 2 && im.every(i => i.complete); }",
        timeout=timeout_ms,
    )
    page.wait_for_timeout(380)  # let the .stage fade-in animation finish before screenshots
    return page.evaluate(
        "() => Array.from(document.querySelectorAll('[data-court] .stage .option-img')).map(i => ({src: i.currentSrc || i.src, nw: i.naturalWidth, nh: i.naturalHeight, alt: i.alt, cls: i.className}))"
    )


def play_court(page, lang="en", rounds=5, sides="ababa", timeout_ms=45000):
    wait_images(page)
    for i in range(rounds):
        page.wait_for_selector("[data-court] .stage .option:not([disabled])", timeout=timeout_ms)
        # make sure this round's images finished loading before clicking
        wait_images(page, timeout_ms)
        side = sides[i % len(sides)]
        page.click(f'[data-court] .option[data-side="{side}"]')
        if i < rounds - 1:
            n = i + 2
            if lang == "ko":
                page.wait_for_function("(n) => { const el = document.querySelector('[data-court] .round-label'); return el && el.textContent.indexOf('제 ' + n + ' /') >= 0; }", arg=n, timeout=timeout_ms)
            else:
                page.wait_for_function("(n) => { const el = document.querySelector('[data-court] .round-label'); return el && el.textContent.trim().indexOf('Round ' + n + ' /') === 0; }", arg=n, timeout=timeout_ms)
        else:
            page.wait_for_selector("[data-court] .receipt", timeout=timeout_ms)
    page.wait_for_selector(".receipt-actions", timeout=timeout_ms)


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

    # ---------------- server-side checks ---------------- #
    print("== HTTP / SSR checks (EN + KO) ==")
    st, _, raw = http(base + "/api/health?lang=en")
    en_health = json.loads(raw)
    st, _, raw = http(base + "/api/health?lang=ko")
    ko_health = json.loads(raw)
    REPORT["health"] = {"en": en_health.get("languages", {}).get("en"), "ko": ko_health.get("languages", {}).get("ko")}
    check("EN health live + edition 2026-11-29", en_health.get("mode") == "live" and en_health.get("latest_week") == "2026-11-29", en_health.get("latest_week"))
    check("KO health live + edition 2026-12-27", ko_health.get("mode") == "live" and ko_health.get("latest_week") == "2026-12-27", ko_health.get("latest_week"))
    check("EN playable categories >= 500", en_health.get("playable_categories", 0) >= 500, en_health.get("playable_categories"))
    check("no key material in health", key.encode() not in raw and b"grk_" not in raw)

    # bracket coverage: wiki images vs editorial poster art for the EN featured courts
    coverage = {}
    for cat in ["content-music", "content-film", "content-gaming", "places-travel", "products-fashion-shoes", "products-food-coffee", "software-ai-assistants", "products-vehicles-cars"]:
        st, _, raw = http(base + f"/api/bracket?category={cat}&seed=424242&rounds=5&lang=en")
        check(f"EN bracket {cat} 200", st == 200, st)
        b = json.loads(raw)["bracket"]
        ents = []
        for m in b["matchups"]:
            ents += [m["a"], m["b"]] if "a" in m else [m["challenger"]]
        wiki = [e["name"] for e in ents if e["img"]["src"].startswith("https://upload.wikimedia.org") or e["img"]["src"].startswith("https://thumb.wikimedia.org")]
        coverage[cat] = {"wiki": wiki, "art": [e["name"] for e in ents if e["name"] not in wiki], "names": [e["name"] for e in ents]}
        blob = raw.decode("utf-8")
        check(f"EN bracket {cat} blind (no rank/score fields)", '"rank"' not in blob and '"score"' not in blob)
    REPORT["brackets"]["en_coverage"] = coverage
    REPORT["brackets"]["en_wiki_total"] = sum(len(v["wiki"]) for v in coverage.values())
    REPORT["brackets"]["en_art_total"] = sum(len(v["art"]) for v in coverage.values())
    print("  EN image coverage:", {k: (len(v["wiki"]), len(v["art"])) for k, v in coverage.items()})

    ko_cov = {}
    for cat in ["places-cafes", "content-tv-kdramas", "animals-dogs", "services-restaurant-brands"]:
        st, _, raw = http(base + f"/api/bracket?category={cat}&seed=424242&rounds=5&lang=ko")
        b = json.loads(raw)["bracket"]
        ents = []
        for m in b["matchups"]:
            ents += [m["a"], m["b"]] if "a" in m else [m["challenger"]]
        wiki = [e["name"] for e in ents if e["img"]["src"].startswith("https://upload.wikimedia.org") or e["img"]["src"].startswith("https://thumb.wikimedia.org")]
        ko_cov[cat] = {"wiki": wiki, "art": [e["name"] for e in ents if e["name"] not in wiki]}
        REPORT["brackets"]["ko_coverage"] = ko_cov
    print("  KO image coverage:", {k: (len(v["wiki"]), len(v["art"])) for k, v in ko_cov.items()})

    for p in ["/?lang=en", "/?lang=ko", "/c/content-music?lang=en", "/c/places-cafes?lang=ko", "/robots.txt", "/sitemap.xml"]:
        st, h, body = http(base + p, headers={"Accept-Language": "en-US"})
        check(f"GET {p} -> 200", st == 200, st)
        check(f"no key leak {p}", key.encode() not in body)

    # ---------------- browser checks ---------------- #
    print("== Playwright browser checks ==")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        REPORT["browser"] = "chromium " + browser.version

        # ---------- EN desktop 1280×800 ----------
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-US", accept_downloads=True)
        page = ctx.new_page()
        attach_listeners(page)
        page.goto(base + "/?lang=en", wait_until="networkidle")
        wait_images(page)
        page.screenshot(path=str(OUT / "v2-00-home-en-desktop.png"), full_page=True)
        REPORT["screenshots"].append("v2-00-home-en-desktop.png")
        no_overflow(page, "EN home 1280")
        check("EN home: html lang=en", page.evaluate("() => document.documentElement.lang") == "en")
        check("EN home: featured court renders 2 image options", page.locator("[data-court] .option-img").count() == 2)

        page.goto(base + "/c/content-music?lang=en", wait_until="domcontentloaded")
        page.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        imgs = wait_images(page)
        REPORT["brackets"]["en_duel_first_round"] = imgs
        check("EN duel: both images loaded (naturalWidth > 0)", all(i["nw"] > 0 for i in imgs), imgs)
        check("EN duel: alt text is just the name (blind)", all(i["alt"] and "#" not in i["alt"] and "rank" not in i["alt"].lower() for i in imgs), [i["alt"] for i in imgs])
        stage_text = page.locator("[data-court] .stage").inner_text()
        check("EN duel stage stays blind (no #rank / score)", "#" not in stage_text and "score" not in stage_text.lower(), stage_text[:100])
        check("EN duel: 2 side-by-side cards on desktop", page.evaluate("() => { const a=document.querySelector('.option[data-side=a]').getBoundingClientRect(); const b=document.querySelector('.option[data-side=b]').getBoundingClientRect(); return Math.abs(a.top-b.top) < 4 && b.left > a.right; }"))
        page.screenshot(path=str(OUT / "v2-01-en-duel-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v2-01-en-duel-desktop.png")
        # hover a card to show the PICK stamp
        page.hover(".option[data-side=a] .option-art")
        page.wait_for_timeout(200)
        page.screenshot(path=str(OUT / "v2-02-en-duel-hover-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v2-02-en-duel-hover-desktop.png")

        play_court(page, lang="en", rounds=5, sides="ababa")
        rec_text = page.locator("[data-court] .receipt").inner_text()
        check("EN receipt: Source: GenRank.com + AI compliance + #rank", "Source: GenRank.com" in rec_text and "AI compliance" in rec_text and "#" in rec_text)
        check("EN receipt: no Korean copy", not re.search(r"[가-힣]", rec_text), rec_text[:120])
        check("EN receipt: 5 round rows", page.locator("[data-court] .round-row").count() == 5)
        check("EN receipt: links to genrank.com/en-us", page.locator('[data-court] .receipt a[href^="https://www.genrank.com/en-us/"]').count() >= 7)
        check("EN receipt: URL switched to /r/", "/r/content-music" in page.url and "pick=" in page.url, page.url)
        verdict_url = page.url
        page.screenshot(path=str(OUT / "v2-03-en-receipt-desktop.png"), full_page=True)
        REPORT["screenshots"].append("v2-03-en-receipt-desktop.png")
        no_overflow(page, "EN receipt 1280")
        try:
            with page.expect_download(timeout=20000) as dl:
                page.click('[data-action="save-png"]')
            dl.value.save_as(str(OUT / "v2-receipt-en-download.png"))
            size = (OUT / "v2-receipt-en-download.png").stat().st_size
            from PIL import Image

            with Image.open(OUT / "v2-receipt-en-download.png") as im:
                dims = im.size
            check("EN receipt PNG downloaded", size > 30000 and dims[0] >= 1000, f"{size} bytes {dims}")
            REPORT["receipt_png_en"] = {"bytes": size, "size": dims}
        except Exception as exc:
            check("EN receipt PNG downloaded", False, str(exc)[:200])

        # EN art-fallback duel (coffee: mostly editorial poster cards)
        page.goto(base + "/c/products-food-coffee?lang=en", wait_until="domcontentloaded")
        page.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        imgs = wait_images(page)
        check("EN coffee duel: both images loaded", all(i["nw"] > 0 for i in imgs), imgs)
        page.screenshot(path=str(OUT / "v2-04-en-art-cards-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v2-04-en-art-cards-desktop.png")

        # language toggle: EN -> KO keeps the same path
        page.goto(base + "/c/content-music?lang=en", wait_until="domcontentloaded")
        page.click('.lang-switch a[data-lang="ko"]')
        page.wait_for_load_state("domcontentloaded")
        check("language toggle EN→KO switches html lang", page.evaluate("() => document.documentElement.lang") == "ko", page.url)
        check("language toggle keeps path", "/c/content-music" in page.url, page.url)
        page.goto(base + "/c/content-music", wait_until="domcontentloaded")
        check("cookie keeps KO on a clean URL", page.evaluate("() => document.documentElement.lang") == "ko")
        ctx.close()

        # ---------- KO desktop 1280×800 ----------
        kctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="ko-KR", accept_downloads=True)
        kpage = kctx.new_page()
        attach_listeners(kpage)
        kpage.goto(base + "/?lang=ko", wait_until="networkidle")
        wait_images(kpage)
        kpage.screenshot(path=str(OUT / "v2-05-home-ko-desktop.png"), full_page=True)
        REPORT["screenshots"].append("v2-05-home-ko-desktop.png")
        no_overflow(kpage, "KO home 1280")
        kpage.goto(base + "/c/places-cafes?lang=ko", wait_until="domcontentloaded")
        kpage.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        kimgs = wait_images(kpage)
        REPORT["brackets"]["ko_duel_first_round"] = kimgs
        check("KO duel: both images loaded", all(i["nw"] > 0 for i in kimgs), kimgs)
        kpage.screenshot(path=str(OUT / "v2-06-ko-duel-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v2-06-ko-duel-desktop.png")
        play_court(kpage, lang="ko", rounds=5, sides="babab")
        krec = kpage.locator("[data-court] .receipt").inner_text()
        check("KO receipt: 출처: GenRank.com + AI 순응도", "출처: GenRank.com" in krec and "AI 순응도" in krec)
        kpage.screenshot(path=str(OUT / "v2-07-ko-receipt-desktop.png"), full_page=True)
        REPORT["screenshots"].append("v2-07-ko-receipt-desktop.png")
        no_overflow(kpage, "KO receipt 1280")
        try:
            with kpage.expect_download(timeout=20000) as dl:
                kpage.click('[data-action="save-png"]')
            dl.value.save_as(str(OUT / "v2-receipt-ko-download.png"))
            size = (OUT / "v2-receipt-ko-download.png").stat().st_size
            check("KO receipt PNG downloaded", size > 30000, size)
        except Exception as exc:
            check("KO receipt PNG downloaded", False, str(exc)[:200])
        kctx.close()

        # ---------- EN mobile 390×844 ----------
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="en-US", accept_downloads=True)
        mpage = mctx.new_page()
        attach_listeners(mpage)
        mpage.goto(base + "/c/content-music?lang=en", wait_until="domcontentloaded")
        mpage.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        mimgs = wait_images(mpage)
        check("EN mobile duel: both images loaded", all(i["nw"] > 0 for i in mimgs), mimgs)
        no_overflow(mpage, "EN mobile duel 390")
        geo = mpage.evaluate(
            "() => { const a=document.querySelector('.option[data-side=a]').getBoundingClientRect(); "
            "const b=document.querySelector('.option[data-side=b]').getBoundingClientRect(); "
            "const ia=document.querySelector('.option[data-side=a] .option-img').getBoundingClientRect(); "
            "const ib=document.querySelector('.option[data-side=b] .option-img').getBoundingClientRect(); "
            "return {vw: innerWidth, vh: innerHeight, a:{x:a.x,y:a.y,w:a.width,h:a.height}, b:{x:b.x,y:b.y,w:b.width,h:b.height}, ia:{x:ia.x,y:ia.y,w:ia.width,h:ia.height}, ib:{x:ib.x,y:ib.y,w:ib.width,h:ib.height}}; }"
        )
        REPORT["brackets"]["mobile_layout"] = geo
        both_visible = (
            geo["ia"]["w"] >= 80 and geo["ib"]["w"] >= 80
            and geo["ia"]["x"] >= 0 and geo["ib"]["x"] + geo["ib"]["w"] <= geo["vw"] + 1
            and geo["ia"]["y"] >= 0 and geo["ib"]["y"] + geo["ib"]["h"] <= geo["vh"]
        )
        check("EN mobile: both A and B images fit in one viewport without scrolling", both_visible, geo)
        check("EN mobile: A and B images are side by side", abs(geo["ia"]["y"] - geo["ib"]["y"]) < 3 and geo["ib"]["x"] > geo["ia"]["x"] + geo["ia"]["w"] - 2, [geo["ia"], geo["ib"]])
        mpage.screenshot(path=str(OUT / "v2-08-en-duel-mobile.png"), full_page=False)
        REPORT["screenshots"].append("v2-08-en-duel-mobile.png")
        # tap through on mobile
        play_court(mpage, lang="en", rounds=5, sides="bbabb")
        check("EN mobile: receipt rendered", mpage.locator("[data-court] .receipt").count() == 1)
        no_overflow(mpage, "EN mobile receipt 390")
        mpage.screenshot(path=str(OUT / "v2-09-en-receipt-mobile.png"), full_page=False)
        REPORT["screenshots"].append("v2-09-en-receipt-mobile.png")
        mpage.goto(verdict_url, wait_until="networkidle")
        no_overflow(mpage, "EN SSR receipt 390")
        mpage.screenshot(path=str(OUT / "v2-10-en-receipt-ssr-mobile.png"), full_page=False)
        REPORT["screenshots"].append("v2-10-en-receipt-ssr-mobile.png")
        mctx.close()

        # ---------- KO mobile 390×844 ----------
        kmctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
        kmpage = kmctx.new_page()
        attach_listeners(kmpage)
        kmpage.goto(base + "/c/places-cafes?lang=ko", wait_until="domcontentloaded")
        kmpage.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        kimgs = wait_images(kmpage)
        check("KO mobile duel: both images loaded", all(i["nw"] > 0 for i in kimgs), kimgs)
        no_overflow(kmpage, "KO mobile duel 390")
        kgeo = kmpage.evaluate(
            "() => { const ia=document.querySelector('.option[data-side=a] .option-img').getBoundingClientRect(); "
            "const ib=document.querySelector('.option[data-side=b] .option-img').getBoundingClientRect(); return {vw: innerWidth, vh: innerHeight, ia:{x:ia.x,y:ia.y,w:ia.width,h:ia.height}, ib:{x:ib.x,y:ib.y,w:ib.width,h:ib.height}}; }"
        )
        check("KO mobile: both images fit in one viewport", kgeo["ia"]["y"] >= 0 and kgeo["ib"]["y"] + kgeo["ib"]["h"] <= kgeo["vh"] and kgeo["ib"]["x"] + kgeo["ib"]["w"] <= kgeo["vw"] + 1, kgeo)
        kmpage.screenshot(path=str(OUT / "v2-11-ko-duel-mobile.png"), full_page=False)
        REPORT["screenshots"].append("v2-11-ko-duel-mobile.png")
        kmctx.close()
        browser.close()

    real_console = [e for e in REPORT["console_errors"] if "favicon" not in e.get("text", "")]
    REPORT["console_errors"] = real_console
    real_failed = [r for r in REPORT["failed_requests"] if not r["url"].endswith("/favicon.ico")]
    REPORT["failed_requests"] = real_failed
    check("no console errors", not real_console, real_console[:3])
    check("no failed requests", not real_failed, real_failed[:3])

    httpd.shutdown()
    httpd.server_close()

    passed = sum(1 for c in REPORT["checks"] if c["ok"])
    total = len(REPORT["checks"])
    REPORT["summary"] = {"passed": passed, "total": total}
    (OUT / "report.json").write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n== v2 E2E summary: {passed}/{total} checks passed ==")
    for c in REPORT["checks"]:
        if not c["ok"]:
            print("  FAILED:", c["name"], "—", c["detail"])
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
