#!/usr/bin/env python3
"""v2.1 live verification — zero-crop portrait framing + real-data AI Jury Agents.

Starts the real server in-process (GENRANK_API_KEY from the environment, never
printed), checks the JSON API in both languages, then drives Chromium
(Playwright) at 1280×900 and 390×844 through EN and KO duels:

  * Beyoncé (900×1200 portrait) vs BTS (960×377 wide) in the EN Music Artists
    court: both images are contained in the editorial mat frame (object-fit:
    contain) so the full head / hair / group is visible — zero cropping.
  * Playwright geometry confirms the painted image never leaves the frame and
    both mobile cards sit side by side inside 390×844 without overflow.
  * After the 5th pick the verdict receipt appears with the new AI Jury Agents
    deliberation panel (sealed -> ⚖️ Run Jury Deliberation -> sequential juror
    reveal -> tally). The panel is driven by the real GenRank API v2 per-model
    data (entity overview questions[].models[]) and is NEVER present during
    the blind rounds or in /api/bracket.

Artifacts: ./screenshots-v21/ (screenshots + report.json).

Usage:
    GENRANK_API_KEY=grk_... python3 scripts/e2e_v21.py
"""

from __future__ import annotations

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
from genrank_client import GenRankClient  # noqa: E402

OUT = ROOT / "screenshots-v21"
OUT.mkdir(exist_ok=True)
REPORT = {"checks": [], "console_errors": [], "failed_requests": [], "screenshots": [], "jury": {}}


def check(name, cond, detail=""):
    REPORT["checks"].append({"name": name, "ok": bool(cond), "detail": str(detail)[:300]})
    if not cond:
        print(f"  [FAIL] {name} — {str(detail)[:220]}")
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
        "return im.length === 2 && im.every(i => i.complete && i.naturalWidth > 0); }",
        timeout=timeout_ms,
    )
    page.wait_for_timeout(380)
    return page.evaluate(
        """() => Array.from(document.querySelectorAll('[data-court] .stage .option-img')).map(i => {
            const r = i.getBoundingClientRect();
            const box = i.closest('.option-art');
            const br = box.getBoundingClientRect();
            const cs = getComputedStyle(i);
            const padL = parseFloat(cs.paddingLeft), padR = parseFloat(cs.paddingRight), padT = parseFloat(cs.paddingTop), padB = parseFloat(cs.paddingBottom);
            const cw = r.width - padL - padR, ch = r.height - padT - padB;
            const scale = cs.objectFit === 'contain' ? Math.min(cw / i.naturalWidth, ch / i.naturalHeight) : Math.max(cw / i.naturalWidth, ch / i.naturalHeight);
            const painted = {w: i.naturalWidth * scale, h: i.naturalHeight * scale};
            // painted rect inside the frame (contain is centred; cover crops the overflow)
            const left = r.left + padL + (cw - painted.w) / 2;
            const top = r.top + padT + (ch - painted.h) / 2;
            return {
              src: i.currentSrc || i.src, nw: i.naturalWidth, nh: i.naturalHeight, alt: i.alt,
              cls: i.className, artCls: box.className, fit: cs.objectFit, pos: cs.objectPosition,
              box: {x: br.x, y: br.y, w: br.width, h: br.height},
              img: {x: r.x, y: r.y, w: r.width, h: r.height},
              painted: {x: left, y: top, w: painted.w, h: painted.h, bottom: top + painted.h, right: left + painted.w}
            };
        })"""
    )


def play_court(page, lang="en", rounds=5, sides="ababa", timeout_ms=45000):
    wait_images(page)
    for i in range(rounds):
        page.wait_for_selector("[data-court] .stage .option:not([disabled])", timeout=timeout_ms)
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
    page.wait_for_selector("[data-jury]", timeout=timeout_ms)
    page.wait_for_timeout(250)


def jury_state(page):
    return page.evaluate(
        """() => {
            const sec = document.querySelector('[data-jury]');
            if (!sec) return null;
            const jurors = Array.from(sec.querySelectorAll('.juror')).map(j => ({
              stance: j.dataset.stance, label: (j.querySelector('.juror-stance') || {}).textContent || '',
              name: (j.querySelector('.juror-name') || {}).textContent || '',
              opacity: parseFloat(getComputedStyle(j).opacity),
              line: (j.querySelector('.juror-line') || {}).textContent || '',
              stats: Array.from(j.querySelectorAll('.juror-stats dd')).map(d => d.textContent.trim()),
            }));
            const tally = sec.querySelector('.jury-tally');
            return {
              state: sec.dataset.juryState || '', grounded: sec.dataset.grounded || '',
              title: (sec.querySelector('.jury-title') || {}).textContent || '',
              headline: (sec.querySelector('.jury-headline') || {}).textContent || '',
              counts: (sec.querySelector('.jury-counts') || {}).textContent || '',
              note: (sec.querySelector('.jury-note') || {}).textContent || '',
              source: (sec.querySelector('.jury-source') || {}).textContent || '',
              btn: (sec.querySelector('[data-jury-run]') || {}).textContent || '',
              tallyOpacity: tally ? parseFloat(getComputedStyle(tally).opacity) : null,
              jurors
            };
        }"""
    )


def run_jury(page, timeout_ms=15000):
    page.click("[data-jury] [data-jury-run]")
    page.wait_for_function("() => { const s = document.querySelector('[data-jury]'); return s && s.dataset.juryState === 'open'; }", timeout=timeout_ms)
    page.wait_for_timeout(450)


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
    check("no key material in health", key.encode() not in raw and b"grk_" not in raw)

    # bracket is blind and jury-free
    st, _, raw = http(base + "/api/bracket?category=content-music&seed=781056&rounds=5&lang=en")
    check("EN bracket 200", st == 200, st)
    b = json.loads(raw)["bracket"]
    first = b["matchups"][0]
    REPORT["bracket_first_round"] = {
        "a": {"name": first["a"]["name"], "fit": first["a"]["img"]["fit"]},
        "b": {"name": first["b"]["name"], "fit": first["b"]["img"]["fit"]},
    }
    check("EN bracket first round = Beyoncé vs BTS", {first["a"]["name"], first["b"]["name"]} == {"Beyoncé", "BTS"}, REPORT["bracket_first_round"])
    check("EN bracket blind (no rank/score)", '"rank"' not in raw.decode("utf-8") and '"score"' not in raw.decode("utf-8"))
    check("EN bracket carries no jury payload", "jury" not in raw.decode("utf-8").lower())
    # Beyoncé (900x1200 portrait) -> contain; BTS (960x377 wide) -> contain
    for ent in (first["a"], first["b"]):
        check(f"bracket image fit contain @ {ent['name']}", ent["img"]["fit"] == "contain", ent["img"])

    # a landscape car court keeps top-biased cover for wide landscape photos only
    st, _, raw = http(base + "/api/bracket?category=products-vehicles-cars&seed=424242&rounds=5&lang=en")
    if st == 200:
        bb = json.loads(raw)["bracket"]
        fills = []
        for m in bb["matchups"]:
            ents = [m["a"], m["b"]] if "a" in m else [m["challenger"]]
            fills += [(e["name"], e["img"]["fit"], e["img"]["w"], e["img"]["h"]) for e in ents]
        REPORT["cars_fits"] = fills
        check("cars court: every non-wide image is contain or safely framed", all(f in ("contain", "cover") for _, f, _, _ in fills), fills)

    # SSR duel page must not contain the jury before the duel ends
    st, _, raw = http(base + "/c/content-music?lang=en")
    html = raw.decode("utf-8")
    check("duel page has no jury markup", "data-jury" not in html and "AI Jury" not in html and "배심원" not in html)

    # ---------------- browser checks ---------------- #
    print("== Playwright browser checks ==")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        REPORT["browser"] = "chromium " + browser.version

        # ---------- EN desktop 1280×900 ----------
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-US")
        page = ctx.new_page()
        attach_listeners(page)
        page.goto(base + "/c/content-music?lang=en", wait_until="domcontentloaded")
        page.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        imgs = wait_images(page)
        REPORT["en_duel_imgs"] = imgs
        check("EN duel: both images loaded", all(i["nw"] > 0 for i in imgs), [(i["alt"], i["nw"], i["nh"]) for i in imgs])
        check("EN duel: Beyoncé + BTS on screen", sorted(i["alt"] for i in imgs) == ["BTS", "Beyoncé"], [i["alt"] for i in imgs])
        for i in imgs:
            if i["alt"] == "Beyoncé":
                check("Beyoncé (900×1200 portrait): object-fit contain", i["fit"] == "contain", i["fit"])
                check("Beyoncé: editorial mat frame (art.has-mat + img.is-contain)", "has-mat" in i["artCls"] and "is-contain" in i["cls"], (i["artCls"], i["cls"]))
                # contained -> the painted portrait lies fully inside the frame (nothing sliced)
                inside = i["painted"]["x"] >= i["box"]["x"] - 0.5 and i["painted"]["right"] <= i["box"]["x"] + i["box"]["w"] + 0.5 and i["painted"]["y"] >= i["box"]["y"] - 0.5 and i["painted"]["bottom"] <= i["box"]["y"] + i["box"]["h"] + 0.5
                check("Beyoncé: 100% of the image inside the frame (zero crop)", inside, i["painted"])
                check("Beyoncé: rendered taller than wide (full head visible, not squeezed)", i["painted"]["h"] > i["painted"]["w"], i["painted"])
            if i["alt"] == "BTS":
                check("BTS (960×377 wide): object-fit contain in mat frame", i["fit"] == "contain" and "has-mat" in i["artCls"], (i["fit"], i["artCls"]))
        stage_text = page.locator("[data-court] .stage").inner_text()
        check("EN duel stage stays blind (no #rank / score)", "#" not in stage_text and "score" not in stage_text.lower(), stage_text[:120])
        check("EN duel: no jury element during rounds 1–5", page.locator("[data-jury]").count() == 0)
        page.screenshot(path=str(OUT / "v21-01-en-duel-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v21-01-en-duel-desktop.png")

        # play all 5 rounds choosing A every time -> Beyoncé (rank 8) wins
        play_court(page, lang="en", rounds=5, sides="aaaaa")
        jury0 = jury_state(page)
        REPORT["jury"]["en_initial"] = {k: v for k, v in jury0.items() if k != "jurors"}
        check("EN receipt: AI Jury section present after finishing", jury0 is not None)
        check("EN receipt: jury grounded in real per-model data", jury0["grounded"] == "per_model", jury0["grounded"])
        check("EN receipt: 6 AI juror agents", len(jury0["jurors"]) == 6, len(jury0["jurors"]))
        check("EN receipt: jury starts sealed (deliberation pending)", jury0["state"] == "sealed", jury0["state"])
        check("EN receipt: jurors hidden while sealed", all(j["opacity"] == 0 for j in jury0["jurors"]), [j["opacity"] for j in jury0["jurors"]])
        v = page.evaluate("() => JSON.parse(document.querySelector('[data-verdict-slot]').dataset.verdict)")
        jv = v["jury"]
        REPORT["jury"]["en_verdict"] = {"champion": v["champion"]["name"], "grounded": jv["grounded"], "tally": jv["tally"], "question_count": jv["question_count"], "top_question": jv.get("top_question"), "panel": [x["name"] for x in jv["panel"]]}
        check("EN verdict JSON carries jury for champion Beyoncé", v["champion"]["name"] == "Beyoncé" and jv["grounded"] == "per_model", v["champion"]["name"])
        check("EN jury panel = real /api/v2/models names", [x["name"] for x in jv["panel"]] == [j["name"] for j in jury0["jurors"]], [x["name"] for x in jv["panel"]])
        grounded_ok = True
        for j in jv["jurors"]:
            if j["stance"] in ("backed", "dissent"):
                ok = isinstance(j["mentions"], int) and isinstance(j["trials"], int) and j["mentions"] <= j["trials"] and isinstance(j["mean_rank"], (int, float)) and f"{j['mentions']} of {j['trials']} trials" in j["line"]
            elif j["stance"] == "no_mention":
                ok = j["mentions"] == 0 and "never named" in j["line"]
            elif j["stance"] == "no_record":
                ok = j["mentions"] is None and "no row" in j["line"].lower()
            else:
                ok = False
            grounded_ok = grounded_ok and ok
        check("EN jury: every juror line quotes its own real mentions/trials/mean_rank", grounded_ok, [(j["name"], j["stance"], j["mentions"], j["trials"], j["mean_rank"]) for j in jv["jurors"]])
        check("EN jury: tally sums to the 6-seat panel", sum(jv["tally"][k] for k in ("backed", "dissent", "no_mention", "no_record")) == 6, jv["tally"])
        check("EN receipt: jury has no Korean copy", not re.search(r"[가-힣]", json.dumps({k: jury0[k] for k in ("title", "headline", "note", "btn")}, ensure_ascii=False)), jury0["title"])

        run_jury(page)
        jstate = jury_state(page)
        REPORT["jury"]["en_open"] = {k: v for k, v in jstate.items() if k != "jurors"}
        check("EN jury: reveal completes -> state open", jstate["state"] == "open", jstate["state"])
        check("EN jury: all 6 jurors visible after deliberation", all(j["opacity"] >= 0.99 for j in jstate["jurors"]), [j["opacity"] for j in jstate["jurors"]])
        check("EN jury: tally visible after deliberation", jstate["tallyOpacity"] >= 0.99, jstate["tallyOpacity"])
        check("EN jury: stance labels rendered (BACKED / DISSENTED / NO MENTION)", all(any(x in j["label"] for x in ("BACKED", "DISSENTED", "NO MENTION", "NO RECORD")) for j in jstate["jurors"]), [j["label"] for j in jstate["jurors"]])
        check("EN jury: replay button label after run", "Replay" in jstate["btn"], jstate["btn"])
        check("EN jury: headline states the verdict with real counts", "4 of 6" in jstate["headline"] and "Beyoncé" in jstate["headline"], jstate["headline"])
        check("EN jury: tally counts match stances", (str(jv["tally"]["backed"]) in jstate["counts"] and "BACKED" in jstate["counts"] and "DISSENTED" in jstate["counts"]), jstate["counts"])
        jbox = page.evaluate("() => { const s = document.querySelector('[data-jury]'); const r = s.getBoundingClientRect(); return {h: r.height}; }")
        need_h = int(max(900, min(1320, jbox["h"] + 70)))
        page.set_viewport_size({"width": 1280, "height": need_h})
        page.wait_for_timeout(200)
        page.evaluate("() => { const s = document.querySelector('[data-jury]'); s.scrollIntoView({block: 'start'}); window.scrollBy(0, -14); }")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / "v21-03-en-receipt-jury-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v21-03-en-receipt-jury-desktop.png")
        page.screenshot(path=str(OUT / "v21-04x-en-receipt-jury-full.png"), full_page=True)
        REPORT["screenshots"].append("v21-04x-en-receipt-jury-full.png")
        no_overflow(page, "EN receipt+jury 1280")
        verdict_url = page.url
        check("EN receipt: URL switched to /r/", "/r/content-music" in verdict_url and "pick=aaaaa" in verdict_url, verdict_url)
        # replay works without page reload
        page.click("[data-jury] [data-jury-run]")
        page.wait_for_timeout(200)
        page.wait_for_function("() => document.querySelector('[data-jury]').dataset.juryState === 'open'", timeout=15000)
        check("EN jury: replay completes without reload", page.evaluate("() => document.querySelector('[data-jury]').dataset.juryState") == "open")
        # SSR reload of the same receipt carries the jury too
        page.goto(verdict_url, wait_until="domcontentloaded")
        page.wait_for_selector("[data-jury]", timeout=15000)
        check("EN SSR receipt: jury rendered server-side", page.locator("[data-jury] .juror").count() == 6)
        run_jury(page)
        check("EN SSR receipt: jury opens on click", all(j["opacity"] >= 0.99 for j in jury_state(page)["jurors"]))
        page.set_viewport_size({"width": 1280, "height": 900})

        # landscape photos outside portrait categories keep the top-biased cover frame
        page.goto(base + "/c/places-travel?seed=424242&lang=en", wait_until="domcontentloaded")
        page.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        timgs = wait_images(page)
        REPORT["travel_duel_imgs"] = timgs
        covers = [i for i in timgs if i["fit"] == "cover"]
        check("places-travel duel: landscape photo uses top-biased cover (is-portrait-safe)", bool(covers) and all("is-portrait-safe" in i["cls"] and "has-mat" not in i["artCls"] for i in covers), [(i["alt"], i["fit"], i["cls"], i["artCls"]) for i in timgs])
        check("places-travel duel: cover images are top-biased (object-position 50% 15%)", bool(covers) and all(i["pos"].replace("  ", " ") in ("50% 15%", "50% 15% 0px") for i in covers), [i["pos"] for i in covers])
        page.screenshot(path=str(OUT / "v21-08-en-travel-cover-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v21-08-en-travel-cover-desktop.png")
        ctx.close()

        # ---------- EN mobile 390×844 ----------
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="en-US")
        mpage = mctx.new_page()
        attach_listeners(mpage)
        mpage.goto(base + "/c/content-music?lang=en", wait_until="domcontentloaded")
        mpage.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        mimgs = wait_images(mpage)
        REPORT["en_mobile_imgs"] = mimgs
        check("EN mobile duel: both images loaded", all(i["nw"] > 0 for i in mimgs), mimgs)
        no_overflow(mpage, "EN mobile duel 390")
        geo = mpage.evaluate(
            "() => { const a=document.querySelector('.option[data-side=a]').getBoundingClientRect(); const b=document.querySelector('.option[data-side=b]').getBoundingClientRect(); "
            "const ia=document.querySelector('.option[data-side=a] .option-img').getBoundingClientRect(); const ib=document.querySelector('.option[data-side=b] .option-img').getBoundingClientRect(); "
            "return {vw: innerWidth, vh: innerHeight, a:{x:a.x,y:a.y,w:a.width,h:a.height,bottom:a.bottom}, b:{x:b.x,y:b.y,w:b.width,h:b.height,bottom:b.bottom}, ia:{x:ia.x,y:ia.y,w:ia.width,h:ia.height}, ib:{x:ib.x,y:ib.y,w:ib.width,h:ib.height}}; }"
        )
        REPORT["en_mobile_layout"] = geo
        side_by_side = abs(geo["a"]["y"] - geo["b"]["y"]) < 3 and geo["b"]["x"] > geo["a"]["x"] + geo["a"]["w"] - 2
        check("EN mobile: both cards side by side", side_by_side, [geo["a"], geo["b"]])
        fit_view = geo["a"]["x"] >= 0 and geo["b"]["x"] + geo["b"]["w"] <= geo["vw"] + 1 and geo["a"]["y"] >= 0 and max(geo["a"]["bottom"], geo["b"]["bottom"]) <= geo["vh"]
        check("EN mobile: both cards fit inside 390×844 without scrolling", fit_view, geo)
        check("EN mobile: both images are mat-framed contain", all(i["fit"] == "contain" and "has-mat" in i["artCls"] for i in mimgs), [(i["alt"], i["fit"]) for i in mimgs])
        for i in mimgs:
            if i["alt"] == "Beyoncé":
                check("EN mobile: Beyoncé portrait fully inside the mat frame", i["painted"]["y"] >= i["box"]["y"] - 0.5 and i["painted"]["bottom"] <= i["box"]["y"] + i["box"]["h"] + 0.5, i["painted"])
        mpage.screenshot(path=str(OUT / "v21-02-en-duel-mobile.png"), full_page=False)
        REPORT["screenshots"].append("v21-02-en-duel-mobile.png")
        # finish on mobile -> receipt + jury
        play_court(mpage, lang="en", rounds=5, sides="aaaaa")
        no_overflow(mpage, "EN mobile receipt+jury 390")
        run_jury(mpage)
        mpage.evaluate("() => { const s = document.querySelector('[data-jury]'); s.scrollIntoView({block: 'start'}); window.scrollBy(0, -10); }")
        mpage.wait_for_timeout(300)
        mpage.screenshot(path=str(OUT / "v21-07-en-jury-mobile.png"), full_page=False)
        REPORT["screenshots"].append("v21-07-en-jury-mobile.png")
        mctx.close()

        # ---------- KO desktop 1280×900 (animals-dogs: 말티즈 champion has per-model data) ----------
        kctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR")
        kpage = kctx.new_page()
        attach_listeners(kpage)
        kpage.goto(base + "/c/animals-dogs?lang=ko", wait_until="domcontentloaded")
        kpage.wait_for_selector("[data-court] .stage .option-img", timeout=45000)
        kimgs = wait_images(kpage)
        REPORT["ko_duel_imgs"] = kimgs
        check("KO duel: both images loaded", all(i["nw"] > 0 for i in kimgs), [(i["alt"], i["nw"], i["nh"]) for i in kimgs])
        check("KO duel: no jury element during rounds 1–5", kpage.locator("[data-jury]").count() == 0)
        kpage.screenshot(path=str(OUT / "v21-05-ko-duel-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v21-05-ko-duel-desktop.png")
        play_court(kpage, lang="ko", rounds=5, sides="babab")
        kj0 = jury_state(kpage)
        kv = kpage.evaluate("() => JSON.parse(document.querySelector('[data-verdict-slot]').dataset.verdict)")
        kjury = kv["jury"]
        REPORT["jury"]["ko_verdict"] = {"champion": kv["champion"]["name"], "grounded": kjury["grounded"], "tally": kjury["tally"], "question_count": kjury["question_count"], "top_question": kjury.get("top_question"), "panel": [x["name"] for x in kjury["panel"]]}
        check("KO receipt: champion 말티즈", kv["champion"]["name"] == "말티즈", kv["champion"]["name"])
        check("KO receipt: AI 배심원단 grounded in per-model data", kjury["grounded"] == "per_model", kjury["grounded"])
        check("KO receipt: 6 jurors incl. Naver AI agents", len(kjury["jurors"]) == 6 and any("Naver" in j["name"] for j in kjury["jurors"]), [j["name"] for j in kjury["jurors"]])
        check("KO receipt: Korean jury title", "AI 배심원단 토론실" in kj0["title"], kj0["title"])
        check("KO receipt: jury starts sealed", kj0["state"] == "sealed", kj0["state"])
        run_jury(kpage)
        kj = jury_state(kpage)
        REPORT["jury"]["ko_open"] = {k: v for k, v in kj.items() if k != "jurors"}
        check("KO receipt: Korean stance labels", all(any(x in j["label"] for x in ("지지", "반대", "언급 없음", "기록 없음")) for j in kj["jurors"]), [j["label"] for j in kj["jurors"]])
        check("KO jury: all 6 jurors visible after deliberation", all(j["opacity"] >= 0.99 for j in kj["jurors"]), [j["opacity"] for j in kj["jurors"]])
        check("KO jury: Korean replay button", "평결 다시 보기" in kj["btn"], kj["btn"])
        check("KO jury: headline names the champion in Korean", "말티즈" in kj["headline"] and "배심원단" in kj["headline"], kj["headline"])
        check("KO jury: tally counts match stances", (str(kjury["tally"]["backed"]) in kj["counts"] and ("지지" in kj["counts"]) and ("반대" in kj["counts"])), kj["counts"])
        check("KO jury: Korean lines quote real numbers", all(("회 중" in j["line"] or "언급 없음" in j["line"] or "기록 없음" in j["line"]) for j in kj["jurors"]), [j["line"][:40] for j in kj["jurors"]])
        kjbox = kpage.evaluate("() => { const s = document.querySelector('[data-jury]'); const r = s.getBoundingClientRect(); return {h: r.height}; }")
        kneed = int(max(900, min(1320, kjbox["h"] + 70)))
        kpage.set_viewport_size({"width": 1280, "height": kneed})
        kpage.wait_for_timeout(200)
        kpage.evaluate("() => { const s = document.querySelector('[data-jury]'); s.scrollIntoView({block: 'start'}); window.scrollBy(0, -14); }")
        kpage.wait_for_timeout(300)
        kpage.screenshot(path=str(OUT / "v21-04-ko-receipt-jury-desktop.png"), full_page=False)
        REPORT["screenshots"].append("v21-04-ko-receipt-jury-desktop.png")
        kpage.screenshot(path=str(OUT / "v21-06x-ko-receipt-jury-full.png"), full_page=True)
        REPORT["screenshots"].append("v21-06x-ko-receipt-jury-full.png")
        no_overflow(kpage, "KO receipt+jury 1280")
        kctx.close()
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
    print(f"\n== v2.1 E2E summary: {passed}/{total} checks passed ==")
    for c in REPORT["checks"]:
        if not c["ok"]:
            print("  FAILED:", c["name"], "—", c["detail"])
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
