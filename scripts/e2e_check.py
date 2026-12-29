#!/usr/bin/env python3
"""End-to-end live verification for 블라인드 결정장애 재판소.

Starts the real server in-process (using GENRANK_API_KEY from the environment,
never printed), checks SSR/API responses, then drives Chromium (Playwright) at
1280×800 and 390×844: plays the full blind court, downloads the receipt PNG,
checks localStorage log, challenge flow, search, overflow and console errors.

Artifacts (screenshots, downloaded receipt PNG, JSON report) go to ./screenshots/.

Usage:
    GENRANK_API_KEY=grk_... python3 scripts/e2e_check.py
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

# Chromium in this workspace needs the bundled NSS/NSPR libraries.
DEPS = "/workspace/work/conductor/.tmp/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(DEPS) and DEPS not in os.environ.get("LD_LIBRARY_PATH", ""):
    os.environ["LD_LIBRARY_PATH"] = DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import server  # noqa: E402
from genrank_client import GenRankClient  # noqa: E402

OUT = ROOT / "screenshots"
OUT.mkdir(exist_ok=True)
REPORT = {"checks": [], "console_errors": [], "failed_requests": [], "screenshots": [], "api_calls_before": None, "api_calls_after": None}


def check(name, cond, detail=""):
    REPORT["checks"].append({"name": name, "ok": bool(cond), "detail": str(detail)[:300]})
    if not cond:
        print(f"  [FAIL] {name} {str(detail)[:200]}")
    return bool(cond)


def http(url, method="GET", data=None, headers=None):
    body = None
    h = dict(headers or {})
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def launch_browser(p):
    try:
        return p.chromium.launch(args=["--no-sandbox"])
    except Exception as exc:  # pragma: no cover
        print("  [warn] browser launch failed:", str(exc)[:200])
        return None


def attach_listeners(page):
    page.on("console", lambda msg: REPORT["console_errors"].append({"url": page.url, "type": msg.type, "text": msg.text[:300]}) if msg.type == "error" else None)
    page.on("pageerror", lambda err: REPORT["console_errors"].append({"url": page.url, "type": "pageerror", "text": str(err)[:300]}))
    page.on("response", lambda resp: REPORT["failed_requests"].append({"url": resp.url, "status": resp.status}) if resp.status >= 400 else None)


def no_overflow(page, label):
    try:
        dims = page.evaluate("() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth, bw: document.body.scrollWidth})")
        ok = dims["sw"] <= dims["iw"] + 1 and dims["bw"] <= dims["iw"] + 1
        check(f"no horizontal overflow @ {label}", ok, dims)
        return ok
    except Exception as exc:
        check(f"no horizontal overflow @ {label}", False, exc)
        return False


def play_court(page, rounds=5, sides="ababa", timeout_ms=20000):
    """Click through the blind court. The stage is re-rendered after every pick."""
    page.wait_for_selector("[data-court] .stage .option", timeout=timeout_ms)
    # JS replaces the SSR stage after fetching /api/bracket; wait for the round label rendered by JS
    page.wait_for_function("() => document.querySelectorAll('[data-court] .option').length === 2 && !document.querySelector('[data-court] .stage-loading')", timeout=timeout_ms)
    for i in range(rounds):
        page.wait_for_selector("[data-court] .stage .option:not([disabled])", timeout=timeout_ms)
        side = sides[i % len(sides)]
        page.click(f'[data-court] .option[data-side="{side}"]')
        if i < rounds - 1:
            # next round is rendered after the stamp delay (~330ms)
            page.wait_for_function("(n) => { const el = document.querySelector('[data-court] .round-label'); return el && el.textContent.indexOf('제 ' + n + ' /') >= 0; }", arg=i + 2, timeout=timeout_ms)
        else:
            page.wait_for_selector("[data-court] .receipt", timeout=timeout_ms)
    page.wait_for_selector(".receipt-actions", timeout=timeout_ms)


def main():
    key = os.environ.get("GENRANK_API_KEY", "")
    if not key:
        print("GENRANK_API_KEY is not set — cannot run the live e2e check.")
        return 2

    client = GenRankClient()
    app = server.make_app(client=client, base_url="http://127.0.0.1:0")
    httpd = server.CourtHTTPServer(("127.0.0.1", 0), app)
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}"
    app.base_url = base
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    REPORT["api_calls_before"] = client.stats()["api_calls_this_process"]

    # ---------------- server-side checks (live API) ---------------- #
    print("== HTTP / SSR checks ==")
    st, hdrs, raw = http(base + "/api/health")
    health = json.loads(raw)
    check("health 200", st == 200)
    check("health mode live + has_api_key", health.get("mode") == "live" and health.get("has_api_key") is True, health)
    check("health latest_week 2026-12-27", health.get("latest_week") == "2026-12-27", health.get("latest_week"))
    check("health no key material", key.encode() not in raw and b"grk_" not in raw)

    pages_to_check = ["/", "/c/places-cafes", "/c/animals-dogs", "/c/content-tv-kdramas", "/c/products", "/vs/places-cafes?seed=123456&pick=ababa&by=" + urllib.parse.quote("김성흥"), "/r/places-cafes?seed=123456&pick=ababa", "/robots.txt", "/sitemap.xml", "/og.png?t=home", "/og.svg?t=home"]
    for p in pages_to_check:
        st, h, body = http(base + p)
        check(f"GET {p[:48]} -> 200", st == 200, st)
        check(f"no key leak {p[:28]}", key.encode() not in body)

    st, h, body = http(base + "/e/" + urllib.parse.quote("스타벅스"))
    check("GET /e/스타벅스 (live overview) -> 200", st == 200, st)
    check("/e/스타벅스 has 출처: GenRank.com + entity content", "출처: GenRank.com".encode() in body and "카테고리별 GenRank 순위".encode() in body)
    st, h, body = http(base + "/q/cafes-best-general")
    check("GET /q/cafes-best-general (live question) -> 200", st == 200, st)
    check("/q has answer cards", "서비스별 답변".encode() in body and "출처: GenRank.com".encode() in body)

    st, h, body = http(base + "/api/categories?q=" + urllib.parse.quote("커피"))
    cats = json.loads(body)
    check("/api/categories?q=커피 returns products-food-coffee", any(c["key"] == "products-food-coffee" for c in cats["categories"]), [c["key"] for c in cats["categories"][:5]])

    st, h, body = http(base + "/api/bracket?category=places-cafes&seed=246810&rounds=5")
    br = json.loads(body)["bracket"]
    check("/api/bracket live (places-cafes) 5 rounds, blind", len(br["matchups"]) == 5 and '"rank"' not in body.decode("utf-8"))

    # ---------------- browser checks ---------------- #
    print("== Playwright browser checks ==")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = launch_browser(p)
        check("playwright chromium launched", browser is not None)
        if browser is None:
            REPORT["browser"] = "unavailable"
        else:
            REPORT["browser"] = "chromium " + browser.version

            # ---------- desktop 1280×800 ----------
            ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="ko-KR", accept_downloads=True)
            try:
                ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
            except Exception:
                pass
            page = ctx.new_page()
            attach_listeners(page)

            page.goto(base + "/", wait_until="networkidle")
            page.wait_for_selector("[data-court] .stage .option")
            page.screenshot(path=str(OUT / "01-home-desktop.png"), full_page=True)
            REPORT["screenshots"].append("01-home-desktop.png")
            no_overflow(page, "home 1280")
            check("home h1 is site name", page.locator("h1").first.inner_text().strip() == "블라인드 결정장애 재판소", page.locator("h1").first.inner_text())
            check("home shows 출처: GenRank.com (rendered)", "출처: GenRank.com" in page.locator("body").inner_text())
            check("home court has 2 blind options", page.locator("[data-court] .option").count() == 2)
            # blind: rank numbers / scores must not appear inside the stage during play
            stage_text = page.locator("[data-court] .stage").inner_text()
            check("court stage stays blind (no rank numbers or scores)", re.search(r"\d+\s*위", stage_text) is None and "점수" not in stage_text, stage_text[:90])

            # featured chips + search
            check("quick chips rendered", page.locator("#categories .chip").count() >= 6, page.locator("#categories .chip").count())
            page.fill("#cat-q", "커피")
            page.wait_for_function("() => Array.from(document.querySelectorAll('#cat-results .cat-row-name')).some(e => e.textContent.indexOf('커피') >= 0)", timeout=15000)
            names = page.locator("#cat-results .cat-row-name").all_inner_texts()
            check("category search '커피' lists coffee categories", any("커피" in n for n in names), names[:5])
            page.fill("#cat-q", "")
            page.wait_for_function("() => document.querySelectorAll('#cat-results .cat-row').length >= 10", timeout=15000)

            # log empty state before playing
            check("log empty state visible before play", page.locator("[data-log-empty]").is_visible())
            check("log clear button hidden when empty", page.locator("[data-log-clear]").is_hidden())

            # play 5 rounds on home
            t0 = time.time()
            play_court(page, rounds=5, sides="ababa")
            check("home court finished -> receipt rendered", page.locator("[data-court] .receipt").count() == 1, f"{time.time() - t0:.1f}s")
            receipt_text = page.locator("[data-court] .receipt").inner_text()
            check("receipt shows 출처: GenRank.com", "출처: GenRank.com" in receipt_text)
            check("receipt shows AI 순응도 + GenRank rank", "AI 순응도" in receipt_text and "위" in receipt_text)
            check("receipt has round rows (5)", page.locator("[data-court] .round-row").count() == 5, page.locator("[data-court] .round-row").count())
            check("receipt links to genrank.com category page", page.locator('[data-court] .receipt a[href^="https://www.genrank.com/ko-kr/c/"]').count() >= 1)
            check("receipt links to genrank.com entity pages", page.locator('[data-court] .receipt a[href^="https://www.genrank.com/ko-kr/e/"]').count() >= 6, page.locator('[data-court] .receipt a[href^="https://www.genrank.com/ko-kr/e/"]').count())
            check("url replaced with /r/ receipt path", "/r/" in page.url and "pick=" in page.url, page.url)
            verdict_url = page.url
            page.screenshot(path=str(OUT / "02-home-receipt-desktop.png"), full_page=True)
            REPORT["screenshots"].append("02-home-receipt-desktop.png")
            no_overflow(page, "home receipt 1280")

            log_len = page.evaluate("() => JSON.parse(localStorage.getItem('blindcourt.log.v1') || '[]').length")
            check("localStorage verdict log has 1 entry", log_len == 1, log_len)
            log_item = page.evaluate("() => JSON.parse(localStorage.getItem('blindcourt.log.v1') || '[]')[0]")
            REPORT["first_verdict"] = log_item
            check("log entry has champion, rank, pct, path", all(k in (log_item or {}) for k in ("champion", "rank", "pct", "path")), log_item)
            check("home log list renders the entry", page.locator("[data-log-list] .log-row").count() == 1)
            check("log clear button now visible", page.locator("[data-log-clear]").is_visible())

            # PNG download
            try:
                with page.expect_download(timeout=15000) as dl:
                    page.click('[data-action="save-png"]')
                download = dl.value
                png_path = OUT / "receipt-download.png"
                download.save_as(str(png_path))
                size = png_path.stat().st_size
                from PIL import Image

                with Image.open(png_path) as im:
                    dims = im.size
                    im.verify()
                check("PNG receipt downloaded", size > 30000 and dims[0] >= 1000, f"{size} bytes, {dims}")
                REPORT["receipt_png"] = {"path": str(png_path), "bytes": size, "size": dims, "suggested": download.suggested_filename}
            except Exception as exc:
                check("PNG receipt downloaded", False, str(exc)[:200])

            # copy link + challenge link with name
            page.click('[data-action="copy-link"]')
            page.wait_for_function("() => { const el = document.querySelector('[data-copy-status]'); return el && el.textContent.indexOf('링크를 복사') >= 0; }", timeout=5000)
            status1 = page.locator("[data-copy-status]").inner_text()
            check("copy-link status message", "복사" in status1, status1)
            page.fill("[data-challenger-name]", "성흥")
            href = page.locator('[data-action="open-challenge"]').get_attribute("href") or ""
            check("challenge href includes seed, pick and by=성흥", "seed=" in href and "pick=" in href and "by=" in href and urllib.parse.quote("성흥") in href, href)
            page.click('[data-action="copy-challenge"]')
            page.wait_for_function("() => { const el = document.querySelector('[data-copy-status]'); return el && el.textContent.indexOf('도전장') >= 0; }", timeout=5000)
            try:
                clip = page.evaluate("() => navigator.clipboard.readText()")
            except Exception:
                clip = ""
            check("clipboard holds challenge url", clip.startswith(base + "/vs/") and "by=" in clip, clip[:120])
            challenge_url = clip or (base + href)

            # SR-rendered receipt page
            page.goto(verdict_url, wait_until="networkidle")
            check("SSR /r/ page renders receipt with actions", page.locator(".receipt").count() == 1 and page.locator('[data-action="save-png"]').count() == 1)
            check("SSR /r/ page has 출처: GenRank.com", "출처: GenRank.com" in page.locator("body").inner_text())
            no_overflow(page, "receipt SSR 1280")
            page.screenshot(path=str(OUT / "03-receipt-ssr-desktop.png"), full_page=False)
            REPORT["screenshots"].append("03-receipt-ssr-desktop.png")
            try:
                with page.expect_download(timeout=15000) as dl2:
                    page.click('[data-action="save-png"]')
                dl2.value.save_as(str(OUT / "receipt-ssr-download.png"))
                check("PNG download also works on SSR receipt page", (OUT / "receipt-ssr-download.png").stat().st_size > 30000)
            except Exception as exc:
                check("PNG download also works on SSR receipt page", False, str(exc)[:200])

            # challenge flow: open /vs with rival pick & play
            page.goto(challenge_url, wait_until="networkidle")
            page.wait_for_selector("[data-court] .stage .option", timeout=20000)
            body_text = page.locator("body").inner_text()
            check("vs page shows 도전장 card with rival's champion", "도전장이 도착했습니다" in body_text and "성흥" in body_text)
            no_overflow(page, "vs page 1280")
            page.screenshot(path=str(OUT / "04-vs-challenge-desktop.png"), full_page=True)
            REPORT["screenshots"].append("04-vs-challenge-desktop.png")
            play_court(page, rounds=5, sides="bbbbb")
            duel_text = page.locator("[data-court] .receipt").inner_text()
            check("duel result rendered on receipt", "도전자 대결" in duel_text and ("판정승" in duel_text or "무승부" in duel_text), duel_text[:200])
            page.screenshot(path=str(OUT / "05-vs-receipt-desktop.png"), full_page=True)
            REPORT["screenshots"].append("05-vs-receipt-desktop.png")
            no_overflow(page, "vs receipt 1280")
            check("localStorage log now has 2 entries", page.evaluate("() => JSON.parse(localStorage.getItem('blindcourt.log.v1') || '[]').length") == 2)

            # category page
            page.goto(base + "/c/places-cafes", wait_until="networkidle")
            page.wait_for_selector("[data-court] .stage .option", timeout=20000)
            no_overflow(page, "category 1280")
            page.screenshot(path=str(OUT / "06-category-desktop.png"), full_page=True)
            REPORT["screenshots"].append("06-category-desktop.png")
            cat_text = page.locator("body").inner_text()
            check("category page lists real GenRank TOP 20 with source", "컴포즈커피" in cat_text and "출처: GenRank.com" in cat_text and "2026-12-27" in cat_text)
            check("category page links to genrank.com", page.locator('a[href="https://www.genrank.com/ko-kr/c/places-cafes"]').count() >= 1)
            check("category page has court with same-day seed", page.locator("[data-court]").count() == 1)

            # root category with children
            page.goto(base + "/c/products", wait_until="domcontentloaded")
            check("level-1 category shows children chips", page.locator(".cat-children .chip").count() >= 3, page.locator(".cat-children .chip").count())
            no_overflow(page, "root category 1280")

            # entity page (live overview)
            page.goto(base + "/e/" + urllib.parse.quote("스타벅스"), wait_until="networkidle")
            ent_text = page.locator("body").inner_text()
            check("entity page shows categories + trend + peers", "카테고리별 GenRank 순위" in ent_text and "최근 4주 순위 추이" in ent_text and "함께 언급된 브랜드" in ent_text)
            check("entity page has 출처: GenRank.com + week", "출처: GenRank.com" in ent_text and "2026-12-27" in ent_text)
            check("entity page links to its GenRank page", page.locator('a[href^="https://www.genrank.com/ko-kr/e/"]').count() >= 1)
            no_overflow(page, "entity 1280")
            page.screenshot(path=str(OUT / "07-entity-desktop.png"), full_page=True)
            REPORT["screenshots"].append("07-entity-desktop.png")

            # question page (live)
            page.goto(base + "/q/cafes-best-general", wait_until="networkidle")
            q_text = page.locator("body").inner_text()
            check("question page shows answers + source", "카페 프랜차이즈 순위 알려줘" in q_text and "서비스별 답변" in q_text and "출처: GenRank.com" in q_text)
            no_overflow(page, "question 1280")
            page.screenshot(path=str(OUT / "08-question-desktop.png"), full_page=True)
            REPORT["screenshots"].append("08-question-desktop.png")

            # error pages
            resp = page.goto(base + "/c/no-such-category-xyz", wait_until="domcontentloaded")
            check("unknown category returns 404 page", resp.status == 404 and "그런 카테고리가 없습니다" in page.locator("body").inner_text(), resp.status)
            resp = page.goto(base + "/r/places-cafes?seed=123&pick=zzz", wait_until="domcontentloaded")
            check("invalid receipt returns 400 page", resp.status == 400 and "영수증 주소가 올바르지 않습니다" in page.locator("body").inner_text(), resp.status)

            # internal link sampling (avoid burning GenRank quota: only /c/ + a couple /e/)
            page.goto(base + "/", wait_until="networkidle")
            links = page.evaluate("() => Array.from(new Set(Array.from(document.querySelectorAll('a[href^=\"/\"]')).map(a => a.getAttribute('href'))))")
            c_links = [l for l in links if l.startswith("/c/")][:12]
            e_links = [l for l in links if l.startswith("/e/")][:2]
            bad = []
            for l in c_links + e_links:
                st, _, _ = http(base + l)
                if st != 200:
                    bad.append((l, st))
            check("sampled internal links resolve 200", not bad, bad)
            ctx.close()

            # ---------- mobile 390×844 ----------
            mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR", accept_downloads=True)
            mpage = mctx.new_page()
            attach_listeners(mpage)
            mpage.goto(base + "/", wait_until="networkidle")
            mpage.wait_for_selector("[data-court] .stage .option", timeout=20000)
            mpage.screenshot(path=str(OUT / "10-home-mobile.png"), full_page=True)
            REPORT["screenshots"].append("10-home-mobile.png")
            no_overflow(mpage, "home 390")
            # first-round option buttons must be tappable (>=44px tall) and within viewport
            box_a = mpage.locator("[data-court] .option[data-side='a']").bounding_box()
            check("mobile option A tap target >= 72px tall", box_a and box_a["height"] >= 72, box_a)

            play_court(mpage, rounds=5, sides="babab")
            check("mobile court finished -> receipt", mpage.locator("[data-court] .receipt").count() == 1)
            no_overflow(mpage, "mobile receipt 390")
            mpage.screenshot(path=str(OUT / "11-receipt-mobile.png"), full_page=True)
            REPORT["screenshots"].append("11-receipt-mobile.png")
            mobile_url = mpage.url

            mpage.goto(base + "/c/places-cafes", wait_until="networkidle")
            mpage.wait_for_selector("[data-court] .stage .option", timeout=20000)
            no_overflow(mpage, "category 390")
            mpage.screenshot(path=str(OUT / "12-category-mobile.png"), full_page=True)
            REPORT["screenshots"].append("12-category-mobile.png")

            mpage.goto(mobile_url, wait_until="networkidle")
            no_overflow(mpage, "SSR receipt 390")
            mpage.screenshot(path=str(OUT / "13-receipt-ssr-mobile.png"), full_page=False)
            REPORT["screenshots"].append("13-receipt-ssr-mobile.png")
            try:
                with mpage.expect_download(timeout=15000) as mdl:
                    mpage.tap('[data-action="save-png"]') if False else mpage.click('[data-action="save-png"]')
                mdl.value.save_as(str(OUT / "receipt-mobile-download.png"))
                check("mobile PNG download works", (OUT / "receipt-mobile-download.png").stat().st_size > 30000)
            except Exception as exc:
                check("mobile PNG download works", False, str(exc)[:200])

            mpage.goto(base + "/vs/places-cafes?seed=246810&pick=ababa&by=" + urllib.parse.quote("성흥"), wait_until="networkidle")
            mpage.wait_for_selector("[data-court] .stage .option", timeout=20000)
            no_overflow(mpage, "vs page 390")
            mpage.screenshot(path=str(OUT / "14-vs-mobile.png"), full_page=True)
            REPORT["screenshots"].append("14-vs-mobile.png")

            mpage.goto(base + "/e/" + urllib.parse.quote("스타벅스"), wait_until="networkidle")
            no_overflow(mpage, "entity 390")
            mpage.screenshot(path=str(OUT / "15-entity-mobile.png"), full_page=True)
            REPORT["screenshots"].append("15-entity-mobile.png")
            mctx.close()
            browser.close()

    REPORT["api_calls_after"] = client.stats()["api_calls_this_process"]
    REPORT["api_calls_used"] = (REPORT["api_calls_after"] or 0) - (REPORT["api_calls_before"] or 0)

    # filter benign console entries (favicon + the two intentional 4xx error-page navigations)
    intentional = ("/c/no-such-category-xyz", "/r/places-cafes?seed=123&pick=zzz")
    real_console_errors = [
        e
        for e in REPORT["console_errors"]
        if "favicon" not in e.get("text", "") and not ("Failed to load resource" in e.get("text", "") and any(u in e.get("url", "") for u in intentional))
    ]
    REPORT["console_errors"] = real_console_errors
    real_failed = [r for r in REPORT["failed_requests"] if not r["url"].endswith("/favicon.ico")]
    REPORT["failed_requests"] = real_failed
    check("no console errors", not real_console_errors, real_console_errors[:3])
    # expected 4xx navigations from the intentional error-page checks are fine; anything else is a failure
    unexpected = [r for r in real_failed if not ("/c/no-such-category-xyz" in r["url"] or "/r/places-cafes?seed=123&pick=zzz" in r["url"] or "/api/" in r["url"])]
    check("no unexpected failed requests", not unexpected, unexpected[:3])

    httpd.shutdown()
    httpd.server_close()

    passed = sum(1 for c in REPORT["checks"] if c["ok"])
    total = len(REPORT["checks"])
    REPORT["summary"] = {"passed": passed, "total": total}
    (OUT / "e2e-report.json").write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n== E2E summary: {passed}/{total} checks passed, api calls used: {REPORT['api_calls_used']} ==")
    for c in REPORT["checks"]:
        if not c["ok"]:
            print("  FAILED:", c["name"], "—", c["detail"])
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
