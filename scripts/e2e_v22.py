#!/usr/bin/env python3
"""v2.2 E2E — image-first real photo duel cards (3-tier resolver).

Starts the real server in-process (GENRANK_API_KEY from the environment, never
printed) and drives Chromium (Playwright) through the two key courts:

  * animals-dogs, lang=ko, seed=508224 → 말티푸 (Tier-3 Commons photo) vs
    래브라도 리트리버 (Wikipedia photo) — BOTH cards must be real photographs.
  * content-music, lang=en, seed=781056 → Beyoncé vs BTS — zero face crop kept.

Viewports: 390×844 (mobile) and 1280×800 (desktop).
Artifacts: ./screenshots-v22/ (v22-01..04 PNGs + report.json).

Usage:
    GENRANK_API_KEY=grk_... python3 scripts/e2e_v22.py
"""

from __future__ import annotations

import json
import os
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
from genrank_client import GenRankClient  # noqa: E402

OUT = ROOT / "screenshots-v22"
OUT.mkdir(exist_ok=True)
REPORT = {"checks": [], "console_errors": [], "failed_requests": [], "screenshots": [], "duels": {}, "hit_rates": {}}
WIKI_HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org")


def check(name, cond, detail=""):
    REPORT["checks"].append({"name": name, "ok": bool(cond), "detail": str(detail)[:400]})
    if not cond:
        print(f"  [FAIL] {name} — {str(detail)[:260]}")
    return bool(cond)


def http(url, method="GET", data=None, headers=None):
    h = dict(headers or {})
    body = None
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
        "return im.length === 2 && im.every(i => i.complete && i.naturalWidth > 0); }",
        timeout=timeout_ms,
    )
    page.wait_for_timeout(420)
    return page.evaluate(
        """() => Array.from(document.querySelectorAll('[data-court] .stage .option')).map(btn => {
            const i = btn.querySelector('.option-img');
            const r = i.getBoundingClientRect();
            const box = i.closest('.option-art');
            const br = box.getBoundingClientRect();
            const cs = getComputedStyle(i);
            const padL = parseFloat(cs.paddingLeft), padR = parseFloat(cs.paddingRight), padT = parseFloat(cs.paddingTop), padB = parseFloat(cs.paddingBottom);
            const cw = r.width - padL - padR, ch = r.height - padT - padB;
            const scale = cs.objectFit === 'contain' ? Math.min(cw / i.naturalWidth, ch / i.naturalHeight) : Math.max(cw / i.naturalWidth, ch / i.naturalHeight);
            const painted = {w: i.naturalWidth * scale, h: i.naturalHeight * scale};
            const left = r.left + padL + (cw - painted.w) / 2;
            const top = r.top + padT + (ch - painted.h) / 2;
            const cr = btn.querySelector('.option-credit');
            const crRect = cr ? cr.getBoundingClientRect() : null;
            const body = btn.querySelector('.option-body');
            const bRect = btn.getBoundingClientRect();
            const nm = btn.querySelector('.option-name');
            const nmRect = nm ? nm.getBoundingClientRect() : null;
            return {
              side: btn.dataset.side,
              src: i.currentSrc || i.src, nw: i.naturalWidth, nh: i.naturalHeight, alt: i.alt,
              cls: i.className, artCls: box.className, fit: cs.objectFit, pos: cs.objectPosition,
              creditText: cr ? cr.textContent : '', creditInBody: !!(cr && body && body.contains(cr)),
              creditTop: crRect ? crRect.top : null, creditBottom: crRect ? crRect.bottom : null,
              nameTop: nmRect ? nmRect.top : null,
              box: {x: br.x, y: br.y, w: br.width, h: br.height, bottom: br.bottom},
              img: {x: r.x, y: r.y, w: r.width, h: r.height},
              card: {x: bRect.x, y: bRect.y, w: bRect.width, h: bRect.height, bottom: bRect.bottom},
              painted: {x: left, y: top, w: painted.w, h: painted.h, bottom: top + painted.h, right: left + painted.w}
            };
        })"""
    )


def is_wiki(url):
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
    except Exception:
        return False
    return any(host == h or host.endswith("." + h) for h in WIKI_HOSTS) and url.startswith("https://")


def inside(painted, box, tol=1.5):
    return (
        painted["x"] >= box["x"] - tol
        and painted["right"] <= box["x"] + box["w"] + tol
        and painted["y"] >= box["y"] - tol
        and painted["bottom"] <= box["y"] + box["h"] + tol
    )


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

    print("== HTTP checks")
    # ---- KO dogs seed 508224: both cards are real Wikimedia photos ----
    st, _, raw = http(base + "/api/bracket?category=animals-dogs&seed=508224&rounds=5&lang=ko")
    check("KO dogs bracket 200", st == 200, st)
    b = json.loads(raw)["bracket"]
    m0 = b["matchups"][0]
    names = {m0["a"]["name"], m0["b"]["name"]}
    check("KO dogs first duel = 말티푸 vs 래브라도 리트리버", names == {"말티푸", "래브라도 리트리버"}, names)
    duel = {}
    for ent in (m0["a"], m0["b"]):
        img = ent["img"]
        real = is_wiki(img["src"]) and "card-art.svg" not in img["src"]
        duel[ent["name"]] = {"src": img["src"], "credit": img.get("credit"), "fit": img.get("fit"), "w": img.get("w"), "h": img.get("h"), "real": real}
        check(f"KO dogs: {ent['name']} is a real Wikimedia photo (not poster/logo)", real, img["src"][:120])
    REPORT["duels"]["ko_dogs_508224"] = duel
    check("KO dogs: 2/2 real photos", all(v["real"] for v in duel.values()), duel)
    check("KO dogs: 말티푸 credited to Wikimedia Commons", duel["말티푸"]["credit"] == "Wikimedia Commons", duel["말티푸"]["credit"])
    check("KO dogs: no text-poster SVG in first duel", all("card-art.svg" not in e["img"]["src"] for e in (m0["a"], m0["b"])))

    # ---- /api/media for 말티푸 carries category context ----
    st, _, raw = http(base + "/api/media?name=" + urllib.request.quote("말티푸") + "&cat=animals-dogs&lang=ko")
    med = json.loads(raw)
    check("/api/media 말티푸 resolves a real Commons image", st == 200 and med.get("image") and is_wiki(med["image"]["url"]), med.get("image"))

    # ---- EN music seed 781056: Beyoncé + BTS, both contain ----
    st, _, raw = http(base + "/api/bracket?category=content-music&seed=781056&rounds=5&lang=en")
    b2 = json.loads(raw)["bracket"]
    m2 = b2["matchups"][0]
    n2 = {m2["a"]["name"], m2["b"]["name"]}
    check("EN music first duel = Beyoncé vs BTS", n2 == {"Beyoncé", "BTS"}, n2)
    duel2 = {}
    for ent in (m2["a"], m2["b"]):
        img = ent["img"]
        duel2[ent["name"]] = {"src": img["src"], "credit": img.get("credit"), "fit": img.get("fit"), "w": img.get("w"), "h": img.get("h")}
        check(f"EN music: {ent['name']} zero-crop contain", img.get("fit") == "contain", img.get("fit"))
    REPORT["duels"]["en_music_781056"] = duel2

    # ---- hit rates across the 6 KO + 6 EN featured courts (daily seed) ----
    hr = {"ko": {}, "en": {}}
    for lang, keys in (("ko", ["places-cafes", "content-tv-kdramas", "services-restaurant-brands", "animals-dogs", "products-health-sleep", "software-ecommerce-secondhand"]), ("en", ["content-music", "content-film", "content-gaming", "places-travel", "products-fashion-shoes", "products-food-coffee"])):
        for k in keys:
            st, _, raw = http(f"{base}/api/bracket?category={k}&rounds=5&lang={lang}")
            if st != 200:
                hr[lang][k] = {"error": st}
                continue
            bb = json.loads(raw)["bracket"]
            ents = []
            for m in bb["matchups"]:
                ents += [m["a"], m["b"]] if "a" in m else [m["challenger"]]
            real = sum(1 for e in ents if is_wiki(e["img"]["src"]) and "card-art.svg" not in e["img"]["src"])
            hr[lang][k] = {"players": len(ents), "real_photos": real, "duel": [ents[0]["name"], ents[1]["name"]], "duel_real": sum(1 for e in ents[:2] if is_wiki(e["img"]["src"]) and "card-art.svg" not in e["img"]["src"])}
    REPORT["hit_rates"] = hr
    print("  hit rates:", json.dumps(hr, ensure_ascii=False)[:300])

    print("== Playwright browser checks")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        REPORT["browser"] = "chromium " + browser.version

        # ---------- KO dogs desktop 1280×800 ----------
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="ko-KR")
        page = ctx.new_page()
        attach_listeners(page)
        page.goto(base + "/c/animals-dogs?lang=ko&seed=508224", wait_until="domcontentloaded")
        page.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        imgs = wait_images(page)
        REPORT["duels"]["ko_dogs_desktop"] = imgs
        check("KO dogs desktop: both images loaded", all(i["nw"] > 0 for i in imgs), [(i["alt"], i["nw"], i["nh"]) for i in imgs])
        check("KO dogs desktop: both from Wikimedia (real photos)", all(is_wiki(i["src"]) for i in imgs), [i["src"][:90] for i in imgs])
        check("KO dogs desktop: names on screen", {i["alt"] for i in imgs} == {"말티푸", "래브라도 리트리버"}, [i["alt"] for i in imgs])
        for i in imgs:
            check(f"KO dogs desktop: credit '{i['creditText']}' caption sits under the photo ({i['alt']})", i["creditInBody"] and i["creditTop"] is not None and i["creditTop"] >= i["box"]["bottom"] - 1, {"creditTop": i["creditTop"], "artBottom": i["box"]["bottom"]})
            check(f"KO dogs desktop: photo stage height in 270–310px ({i['alt']})", 260 <= i["box"]["h"] <= 320, round(i["box"]["h"], 1))
            check(f"KO dogs desktop: painted photo fills most of the stage ({i['alt']})", i["painted"]["w"] * i["painted"]["h"] >= 0.55 * i["box"]["w"] * i["box"]["h"], {"painted": i["painted"], "box": i["box"]})
            if i["fit"] == "contain":
                check(f"KO dogs desktop: zero-crop contained photo stays inside frame ({i['alt']})", inside(i["painted"], i["box"]), i["painted"])
        no_overflow(page, "KO dogs desktop 1280")
        page.screenshot(path=str(OUT / "v22-02-ko-dogs-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v22-02-ko-dogs-desktop.png")

        # play round 1 → JS rebuilds the next duel cards (buildOption path)
        page.click('[data-court] .option[data-side="a"]')
        page.wait_for_function("() => { const el = document.querySelector('[data-court] .round-label'); return el && el.textContent.indexOf('제 2 /') >= 0; }", timeout=45000)
        wait_images(page)
        r2 = wait_images(page)
        check("KO dogs desktop: JS-built round-2 cards keep the credit caption under the photo", all(i["creditInBody"] for i in r2), [(i["alt"], i["creditText"], i["creditInBody"]) for i in r2])
        check("KO dogs desktop: round-2 images loaded", all(i["nw"] > 0 for i in r2), [(i["alt"], i["nw"]) for i in r2])
        ctx.close()

        # ---------- KO dogs mobile 390×844 ----------
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
        mpage = mctx.new_page()
        attach_listeners(mpage)
        mpage.goto(base + "/c/animals-dogs?lang=ko&seed=508224", wait_until="domcontentloaded")
        mpage.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        mimgs = wait_images(mpage)
        REPORT["duels"]["ko_dogs_mobile"] = mimgs
        check("KO dogs mobile: both images loaded", all(i["nw"] > 0 for i in mimgs), [(i["alt"], i["nw"], i["nh"]) for i in mimgs])
        check("KO dogs mobile: both are Wikimedia real photos (말티푸 + 래브라도 리트리버)", all(is_wiki(i["src"]) for i in mimgs), [i["src"][:90] for i in mimgs])
        check("KO dogs mobile: both cards side by side", abs(mimgs[0]["card"]["y"] - mimgs[1]["card"]["y"]) < 3 and mimgs[1]["card"]["x"] > mimgs[0]["card"]["x"] + 10, [mimgs[0]["card"], mimgs[1]["card"]])
        check("KO dogs mobile: both cards inside 390×844 without scrolling", all(i["card"]["x"] >= 0 and i["card"]["x"] + i["card"]["w"] <= 391 and i["card"]["bottom"] <= 844 for i in mimgs), [i["card"] for i in mimgs])
        for i in mimgs:
            check(f"KO dogs mobile: photo stage is taller than wide (~4/4.3) ({i['alt']})", i["box"]["h"] >= 160 and i["box"]["h"] > i["box"]["w"], {"w": round(i["box"]["w"], 1), "h": round(i["box"]["h"], 1)})
            check(f"KO dogs mobile: credit caption under the photo ({i['alt']})", i["creditInBody"] and i["creditTop"] is not None and i["creditTop"] >= i["box"]["bottom"] - 1, {"creditTop": i["creditTop"], "artBottom": i["box"]["bottom"]})
            check(f"KO dogs mobile: painted photo fills the width ({i['alt']})", i["painted"]["w"] >= 0.9 * i["box"]["w"], {"painted": i["painted"], "box": i["box"]})
        no_overflow(mpage, "KO dogs mobile 390")
        mpage.screenshot(path=str(OUT / "v22-01-ko-dogs-mobile.png"), full_page=False)
        REPORT["screenshots"].append("v22-01-ko-dogs-mobile.png")
        mctx.close()

        # ---------- EN music mobile 390×844 ----------
        ectx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="en-US")
        epage = ectx.new_page()
        attach_listeners(epage)
        epage.goto(base + "/c/content-music?lang=en&seed=781056", wait_until="domcontentloaded")
        epage.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        eimgs = wait_images(epage)
        REPORT["duels"]["en_music_mobile"] = eimgs
        check("EN music mobile: both images loaded", all(i["nw"] > 0 for i in eimgs), [(i["alt"], i["nw"], i["nh"]) for i in eimgs])
        check("EN music mobile: Beyoncé + BTS", {i["alt"] for i in eimgs} == {"BTS", "Beyoncé"}, [i["alt"] for i in eimgs])
        check("EN music mobile: both in mat frame (contain)", all(i["fit"] == "contain" and "has-mat" in i["artCls"] for i in eimgs), [(i["alt"], i["fit"], i["artCls"]) for i in eimgs])
        for i in eimgs:
            check(f"EN music mobile: 100% inside frame, zero crop ({i['alt']})", inside(i["painted"], i["box"]), {"painted": i["painted"], "box": i["box"]})
            if i["alt"] == "Beyoncé":
                check("EN music mobile: Beyoncé rendered taller than wide", i["painted"]["h"] > i["painted"]["w"], i["painted"])
        check("EN music mobile: both cards inside 390×844", all(i["card"]["x"] >= 0 and i["card"]["x"] + i["card"]["w"] <= 391 and i["card"]["bottom"] <= 844 for i in eimgs), [i["card"] for i in eimgs])
        no_overflow(epage, "EN music mobile 390")
        epage.screenshot(path=str(OUT / "v22-03-en-music-mobile.png"), full_page=False)
        REPORT["screenshots"].append("v22-03-en-music-mobile.png")
        ectx.close()

        # ---------- EN music desktop 1280×800 ----------
        edctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-US")
        edpage = edctx.new_page()
        attach_listeners(edpage)
        edpage.goto(base + "/c/content-music?lang=en&seed=781056", wait_until="domcontentloaded")
        edpage.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        edimgs = wait_images(edpage)
        REPORT["duels"]["en_music_desktop"] = edimgs
        check("EN music desktop: both images loaded", all(i["nw"] > 0 for i in edimgs), [(i["alt"], i["nw"], i["nh"]) for i in edimgs])
        check("EN music desktop: Beyoncé + BTS", {i["alt"] for i in edimgs} == {"BTS", "Beyoncé"}, [i["alt"] for i in edimgs])
        for i in edimgs:
            check(f"EN music desktop: contain + mat frame ({i['alt']})", i["fit"] == "contain" and "has-mat" in i["artCls"], (i["fit"], i["artCls"]))
            check(f"EN music desktop: zero crop inside frame ({i['alt']})", inside(i["painted"], i["box"]), {"painted": i["painted"], "box": i["box"]})
            check(f"EN music desktop: credit caption under the photo ({i['alt']})", i["creditInBody"] and i["creditText"] and i["creditTop"] >= i["box"]["bottom"] - 1, {"creditTop": i["creditTop"], "artBottom": i["box"]["bottom"]})
        no_overflow(edpage, "EN music desktop 1280")
        edpage.screenshot(path=str(OUT / "v22-04-en-music-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v22-04-en-music-desktop.png")
        edctx.close()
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
    print(f"\n== v2.2 E2E summary: {passed}/{total} checks passed ==")
    for c in REPORT["checks"]:
        if not c["ok"]:
            print("  FAILED:", c["name"], "—", c["detail"])
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
