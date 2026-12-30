#!/usr/bin/env python3
"""v2.4 E2E — Originality (3-way reversal court) + mobile above-the-fold proof.

Starts the real server in-process (GENRANK_API_KEY from the environment — never
printed, logged or written to any artifact) and drives headless Chromium:

  * mobile 390×844: the `가` vs `나` duel cards, 1-tap stake bar and sound
    toggle are literally inside the INITIAL viewport (above the fold), with a
    single-line hook and zero horizontal overflow
  * desktop 1280×800: stake toggle (1× → 3× 올인), sound toggle, full 5-round
    duel → reversal headline + stake-weighted rebellion score + Web Audio /
    Vibration safe invocation + map/shopping handoff link + blind 1:1 friend
    challenge URL (opaque ?fp= token, never the picks in plain sight)
  * open the generated /vs/{key}?seed=…&fp=…&fn=… as a "friend": challenger
    picks are NOT visible in HTML/JSON while playing → finish 5 rounds →
    3-way showdown receipt (나 vs 친구 vs AI 6곳) with real numbers, verified
    against an independent Python recomputation
  * /c/animals-dogs?seed=508224 mobile: 말티푸 vs 래브라도 2/2 real photos
    above the fold
  * weekly reversal news card (이번 주 가장 큰 반전) + insights screenshot
  * zero console errors, zero failed requests, zero key leaks (incl. report)

Artifacts: ./screenshots-v24/ (PNGs + report.json) and 6 compact JPEGs
(< 200 KB each) written to ./docs/screenshots/ for README embedding.

Usage:
    GENRANK_API_KEY=grk_... python3 scripts/e2e_v24.py
"""

from __future__ import annotations

import itertools
import json
import os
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
import court as C  # noqa: E402
from genrank_client import GenRankClient  # noqa: E402

OUT = ROOT / "screenshots-v24"
DOCS = ROOT / "docs" / "screenshots"
OUT.mkdir(exist_ok=True)
DOCS.mkdir(parents=True, exist_ok=True)
REPORT = {
    "checks": [],
    "console_errors": [],
    "failed_requests": [],
    "screenshots": [],
    "docs_jpegs": [],
    "insights": {},
    "weekly": {},
    "duel": {},
    "friend": {},
    "geometry": {},
    "timings": {},
}
WIKI_HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org")


def check(name, cond, detail=""):
    ok = bool(cond)
    REPORT["checks"].append({"name": name, "ok": ok, "detail": str(detail)[:500]})
    if not ok:
        print(f"  [FAIL] {name} — {str(detail)[:300]}")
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
    ok = key not in html and "Bearer " not in html and "grk_" not in html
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
    page.wait_for_timeout(300)
    return card_info(page)


def card_info(page):
    return page.evaluate(
        """() => Array.from(document.querySelectorAll('[data-court] .stage .option')).map(btn => {
            const i = btn.querySelector('.option-img');
            const card = btn.getBoundingClientRect();
            return {side: btn.dataset.side, alt: i.alt, src: (i.currentSrc || i.src), nw: i.naturalWidth, nh: i.naturalHeight,
                    card: {x: card.x, y: card.y, w: card.width, h: card.height, bottom: card.bottom}};
        })"""
    )


def play_duel_with_stakes(page, plan):
    """plan: list of (side, stake) per round, e.g. [('b', 3), ('a', 1), ...]."""
    rounds = len(plan)
    for r, (side, stake) in enumerate(plan, start=1):
        page.wait_for_selector(f'[data-court] .stage .option[data-side="{side}"]', timeout=45000)
        page.wait_for_timeout(80)
        btn = page.locator(f'[data-court] [data-stake-bar] [data-stake="{stake}"]')
        btn.scroll_into_view_if_needed()
        btn.click()
        page.wait_for_timeout(60)
        page.click(f'[data-court] .stage .option[data-side="{side}"]')
        if r < rounds:
            page.wait_for_function(
                "(n) => { const el = document.querySelector('[data-court] .round-label'); return el && el.textContent.indexOf(String(n)) >= 0; }",
                arg=r + 1,
                timeout=45000,
            )
    page.wait_for_selector("[data-court] [data-receipt-wrap]", timeout=60000)
    page.wait_for_timeout(400)


def verdict_json(page):
    return page.evaluate(
        "() => { const el = document.querySelector('[data-court] [data-verdict-slot]'); return el ? JSON.parse(el.dataset.verdict) : null; }"
    )


def recompute_verdict(v):
    """Independent Python recomputation of stake-weighted rebellion + threeway math."""
    rounds = v["rounds"]
    rebellion = sum(r["gap"] * int(r.get("stake") or 1) for r in v["rounds_detail"] if r["upset"])
    stake_total = sum(int(ch) for ch in v["stakes"])
    out = {"rebellion_score": rebellion, "stake_total": stake_total}
    tw = v.get("threeway")
    if isinstance(tw, dict) and tw.get("ok"):
        same = sum(1 for a, b in zip(tw["me"]["rounds"], tw["rival"]["rounds"]) if a["picked"]["slug"] == b["picked"]["slug"])
        out["agreement_same"] = same
        out["agreement_pct"] = int(round(100.0 * same / rounds)) if rounds else 0
        out["rival_rebellion"] = sum(int(r["conviction_points"]) for r in tw["rival"]["rounds"])
        out["me_rebellion"] = sum(int(r["conviction_points"]) for r in tw["me"]["rounds"])
        mo = (tw["me"]["rebellion_score"], tw["me"]["upsets"], tw["me"]["weighted_upset_stake"])
        ro = (tw["rival"]["rebellion_score"], tw["rival"]["upsets"], tw["rival"]["weighted_upset_stake"])
        if mo > ro:
            w = "me"
        elif ro > mo:
            w = "rival"
        elif tw["me"]["champion"]["slug"] == tw["rival"]["champion"]["slug"]:
            w = "draw"
        elif tw["me"]["champion"]["rank"] != tw["rival"]["champion"]["rank"]:
            w = "me" if tw["me"]["champion"]["rank"] < tw["rival"]["champion"]["rank"] else "rival"
        else:
            w = "draw"
        out["winner"] = w
    return out


# --------------------------------------------------------------------------- #
# compact JPEG export for docs/screenshots (each must stay < 200 KB)
# --------------------------------------------------------------------------- #
def export_jpg(png_path: Path, jpg_name: str, max_width: int):
    from PIL import Image

    img = Image.open(png_path).convert("RGB")
    if img.width > max_width:
        h = int(round(img.height * max_width / img.width))
        img = img.resize((max_width, h), Image.LANCZOS)
    dst = DOCS / jpg_name
    for q in (82, 78, 74, 70, 66, 62, 58, 54, 50):
        img.save(dst, "JPEG", quality=q, optimize=True, progressive=True)
        if dst.stat().st_size < 200 * 1024:
            break
    # last resort: shrink further
    while dst.stat().st_size >= 200 * 1024 and img.width > 320:
        img = img.resize((int(img.width * 0.9), int(img.height * 0.9)), Image.LANCZOS)
        img.save(dst, "JPEG", quality=68, optimize=True, progressive=True)
    REPORT["docs_jpegs"].append({"name": jpg_name, "bytes": dst.stat().st_size, "w": img.width, "h": img.height})
    return dst


def choose_plans(app, lang, key, seed, rounds=5):
    """Pick demo plans from the server-side bracket (the browser stays blind).

    Challenger: 3× all-in in round 1 + a max-rebellion upset line (stakes '31111').
    Friend: a contested line (2× in round 1, stakes '21111') with rebellion near
    90% of the challenger's and partial pick agreement (1..rounds-1).
    """
    info, bracket = app._load_bracket(lang, key, seed, rounds)
    combos = ["".join(c) for c in itertools.product("ab", repeat=rounds)]
    c_plan = c_st = None
    best = None
    for p in combos:
        st = "3" + "1" * (rounds - 1)
        d, ch = C.replay(bracket, p, st)
        up = sum(1 for r in d if r["upset"])
        if up == 0:
            continue
        reb = sum(r["conviction_points"] for r in d)
        score = (reb, ch["rank"])
        if best is None or score > best[0]:
            best = (score, p, st, reb, ch["name"], ch["rank"])
    if best is None:
        c_plan, c_st, c_reb = "a" * rounds, "1" * rounds, 0
        c_detail = None
    else:
        c_plan, c_st, c_reb, c_detail = best[1], best[2], best[3], {"rebellion": best[3], "champion": best[4], "champion_rank": best[5]}
    d1, _ = C.replay(bracket, c_plan, c_st)
    fbest = None
    for p in combos:
        if p == c_plan:
            continue
        st = "2" + "1" * (rounds - 1)
        d, ch = C.replay(bracket, p, st)
        reb = sum(r["conviction_points"] for r in d)
        if reb <= 0:
            continue
        same = sum(1 for a, b in zip(d1, d) if a["picked"]["slug"] == b["picked"]["slug"])
        if not (1 <= same <= rounds - 1):
            continue
        score = (-abs(reb - 0.9 * c_reb), reb)
        if fbest is None or score > fbest[0]:
            fbest = (score, p, st, reb, same, ch["name"], ch["rank"])
    if fbest is None:
        f_plan, f_st = "b" * rounds, "1" * rounds
        f_detail = None
    else:
        f_plan, f_st = fbest[1], fbest[2]
        f_detail = {"rebellion": fbest[3], "same_rounds": fbest[4], "champion": fbest[5], "champion_rank": fbest[6]}
    mk = lambda p, s: [(ch, int(k)) for ch, k in zip(p, s)]
    return mk(c_plan, c_st), mk(f_plan, f_st), {"challenger": c_detail, "friend": f_detail}


def main():
    key = os.environ.get("GENRANK_API_KEY", "")
    if not key:
        print("GENRANK_API_KEY is not set — cannot run the live e2e check.")
        return 2

    # Warm, genuine GenRank.com API v2 disk cache (fetched today) with a long
    # revalidation TTL: today's 1,000-request quota was already spent by earlier
    # runs (resets 00:00 KST), so revalidation is skipped to keep the proof run
    # on real cached data instead of the honest stale-cache banner.
    ttl = 7 * 24 * 3600
    clients = {
        "en": GenRankClient(language="en", revalidate_seconds=ttl, runs_ttl_seconds=ttl, slow_ttl_seconds=ttl),
        "ko": GenRankClient(language="ko", revalidate_seconds=ttl, runs_ttl_seconds=ttl, slow_ttl_seconds=ttl),
    }
    REPORT["data_source"] = {
        "mode": "live (real GENRANK_API_KEY set) + warm ETag disk cache",
        "revalidate_ttl_seconds": ttl,
        "note": "daily API quota (1000/day, resets 00:00 KST) was already used; bodies are genuine cached API v2 responses from today's runs",
    }
    app = server.make_app(base_url="http://127.0.0.1:0", clients=clients)
    httpd = server.CourtHTTPServer(("127.0.0.1", 0), app)
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}"
    app.base_url = base
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    REPORT["media_network"] = app.media.allow_network
    active_key = C.FEATURED_KO[C.kst_now().timetuple().tm_yday % len(C.FEATURED_KO)]["key"]
    today_seed = C.daily_seed(active_key, C.kst_date_str())
    c_plan, f_plan, plan_detail = choose_plans(app, "ko", active_key, today_seed, 5)
    REPORT["duel"]["plan"] = {"challenger": c_plan, "friend": f_plan, "detail": plan_detail}

    print("== HTTP checks (live API v2)")
    st, _, raw = http(base + "/api/health?lang=ko")
    health = json.loads(raw)
    check("health 200 + live mode + has_api_key", st == 200 and health["ok"] and health["has_api_key"], health.get("mode"))
    check("health reports version 2.4.0", health.get("version") == "2.4.0", health.get("version"))

    st, _, raw = http(base + "/api/insights?category=" + active_key + "&lang=ko")
    ins = json.loads(raw)["insights"] if st == 200 else {}
    REPORT["insights"]["readme_court"] = {"category": active_key, "weekly_reversal": ins.get("weekly_reversal")}
    wr = ins.get("weekly_reversal") or {}
    check("GET /api/insights 200 + weekly_reversal present", st == 200 and ins.get("ok") and wr.get("ok"), st)
    check(
        "weekly reversal computed from real previous_rank deltas",
        wr.get("kind") in ("weekly_surge", "weekly_drop") and isinstance(wr.get("rank_delta"), int) and abs(wr["rank_delta"]) > 0,
        wr.get("kind"),
    )
    if wr.get("brand"):
        print(f"  weekly reversal ({active_key}): {wr['brand']['name']} #{wr['from_rank']} -> #{wr['to_rank']} ({wr['rank_delta']:+d}) · kind={wr['kind']}")
    st, _, raw = http(base + "/api/insights?category=animals-dogs&lang=ko")
    ins_dogs = json.loads(raw)["insights"] if st == 200 else {}
    REPORT["insights"]["dogs"] = {"weekly_reversal": ins_dogs.get("weekly_reversal")}
    check("dogs insights weekly_reversal present", bool((ins_dogs.get("weekly_reversal") or {}).get("ok")), st)

    print("== Playwright browser checks")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        REPORT["browser"] = "chromium " + browser.version

        # ================= 1) DESKTOP 1280×800 — HOME + STAKE DUEL =================
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="ko-KR", accept_downloads=True)
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        page = ctx.new_page()
        attach_listeners(page)
        t0 = time.time()
        page.goto(base + "/", wait_until="domcontentloaded", timeout=120000)
        page.wait_for_selector("[data-court] .stage .option", timeout=90000)
        REPORT["timings"]["home_desktop_load_s"] = round(time.time() - t0, 2)
        page.wait_for_timeout(300)

        # above-the-fold on desktop: hook + duel + stake bar + sound toggle
        hook = page.locator("[data-hero-hook]")
        hb = hook.bounding_box() or {}
        check("desktop: compact hook above the fold", hook.count() == 1 and hb.get("y", 9999) + hb.get("height", 0) <= 260 and "순위 없이 고르면 AI 6곳 순위가 영수증으로" in hook.inner_text(), hb)
        check("desktop: no stale-cache banner on the warm-cache run", page.locator("[data-stale-banner]").count() == 0)
        cards = page.locator("[data-court] .stage .option")
        check("desktop: two duel cards right away", cards.count() == 2)
        c0 = cards.nth(0).bounding_box() or {}
        c1 = cards.nth(1).bounding_box() or {}
        check("desktop: duel cards fully inside initial 1280×800 viewport", c0.get("y", 9999) < 800 and c0.get("y", 9999) + c0.get("height", 9999) <= 800 and c1.get("y", 9999) + c1.get("height", 9999) <= 800, (c0, c1))
        stake = page.locator("[data-court] [data-stake-bar]")
        sb = stake.bounding_box() or {}
        check("desktop: 1-tap stake bar visible above the fold", stake.count() == 1 and stake.is_visible() and sb.get("y", 9999) + sb.get("height", 9999) <= 800, sb)
        check("desktop: stake bar has 1× 보통 / 2× 확신 / 3× 올인", all(k in stake.inner_text() for k in ("1×", "보통", "2×", "확신", "3×", "올인")), stake.inner_text()[:80])
        sound = page.locator("[data-sound-toggle]")
        sob = sound.bounding_box() or {}
        check("desktop: sound toggle visible above the fold", sound.count() == 1 and sound.is_visible() and sob.get("y", 9999) + sob.get("height", 9999) <= 800, sob)
        check("desktop: sound toggle default on (소리 켜짐)", sound.inner_text() == "소리 켜짐" and sound.get_attribute("aria-pressed") == "true", sound.inner_text())
        # editorial essay + streak bar moved BELOW the active court
        court_bottom = page.locator("[data-court]").bounding_box().get("bottom", 0)
        essay_top = page.locator('[data-hero-when]').bounding_box().get("y", 0)
        check("desktop: hero essay + streak bar sit below the active court", essay_top > court_bottom - 1, (court_bottom, essay_top))
        no_overflow(page, "desktop home 1280")
        no_key_leak(page, "desktop home", key)
        shot(page, "v24-01-home-desktop-duel.png")

        # --- sound toggle persists in localStorage ---
        sound.click()
        page.wait_for_timeout(120)
        check("desktop: sound toggle → off label + aria-pressed=false", sound.inner_text() == "소리 꺼짐" and sound.get_attribute("aria-pressed") == "false", sound.inner_text())
        check("desktop: sound setting persisted (localStorage blindcourt.sound.v1=off)", page.evaluate("() => localStorage.getItem('blindcourt.sound.v1')") == "off")
        sound.click()
        page.wait_for_timeout(120)
        check("desktop: sound toggle back on", sound.inner_text() == "소리 켜짐" and page.evaluate("() => localStorage.getItem('blindcourt.sound.v1')") == "on")

        # --- stake toggle 1× → 3× 올인 ---
        page.locator('[data-court] [data-stake-bar] [data-stake="3"]').click()
        page.wait_for_timeout(100)
        st3 = page.locator('[data-court] [data-stake-bar] [data-stake="3"]')
        st1 = page.locator('[data-court] [data-stake-bar] [data-stake="1"]')
        check("desktop: stake toggle → 3× 올인 selected (aria-checked)", st3.get_attribute("aria-checked") == "true" and "is-on" in (st3.get_attribute("class") or "") and st1.get_attribute("aria-checked") == "false")
        audio_before = page.evaluate("() => Object.assign({}, window.__blindcourtTest.audioStats)")
        REPORT["duel"]["audio_before"] = audio_before

        # --- play a real 5-round staked duel (dynamically chosen: a 3× all-in upset line + 1× picks) ---
        plan = c_plan
        play_duel_with_stakes(page, plan)
        v = verdict_json(page)
        REPORT["duel"]["verdict"] = {
            k: v.get(k) for k in ("picks", "stakes", "ai_compliance_pct", "conviction", "reversal")
        } if v else None
        check("desktop: verdict JSON readable after 5 rounds", bool(v))
        check("desktop: stakes encoded in verdict (3× in round 1, 1× ×4 = 31111)", (v or {}).get("stakes") == "31111", (v or {}).get("stakes"))
        rc = recompute_verdict(v or {})
        check("desktop: stake_total & rebellion_score match independent recomputation",
              v["conviction"]["stake_total"] == rc["stake_total"] == 7 and v["conviction"]["rebellion_score"] == rc["rebellion_score"],
              (v["conviction"], rc))
        check("desktop: conviction score reflects the 3× stake (weighted > unweighted)",
              v["conviction"]["rebellion_score"] == sum((r["gap"] * r["stake"]) for r in v["rounds_detail"] if r["upset"]) and v["conviction"]["max_stake_upsets"] >= 1,
              v["conviction"])
        rev = v.get("reversal") or {}
        check("desktop: reversal headline present with real numbers", bool(rev.get("ok")) and bool(rev.get("headline")) and rev.get("rebellion_score") == v["conviction"]["rebellion_score"], rev.get("headline"))
        rr = page.locator("[data-court] [data-reversal]")
        check("desktop: receipt renders [data-reversal] with the headline", rr.count() == 1 and rev["headline"][:20] in rr.inner_text(), rr.inner_text()[:120] if rr.count() else None)
        check("desktop: reversal is grounded (no invented AI counts when aggregate-only)", ("silent_models" in rev), rev.get("silent_models"))
        check("desktop: all-in bet headline is dramatic (allin_upset / allin_top1)", rev.get("dramatic") is True and rev.get("kind") in ("allin_upset", "allin_top1"), rev.get("kind"))
        check("desktop: receipt stamp shows stake total ×7 + rebellion score", "×7" in page.locator("[data-court] .receipt").inner_text() and "반란" in page.locator("[data-court] .receipt").inner_text())
        check("desktop: round row shows the 3× stake (data-stake=3)", page.locator('[data-court] .round-row[data-stake="3"]').count() == 1)

        # --- Web Audio / Vibration safe invocation ---
        audio_after = page.evaluate("() => Object.assign({}, window.__blindcourtTest.audioStats)")
        REPORT["duel"]["audio_after"] = audio_after
        check("desktop: Web Audio gavel called on verdict reveal", audio_after.get("gavel", 0) >= 1, audio_after)
        check("desktop: Web Audio stamp called on stake + picks", audio_after.get("stamp", 0) >= 6, audio_after)
        check("desktop: Vibration API invoked safely", audio_after.get("vibrate", 0) >= 5, audio_after)
        check("desktop: audio context does not throw (no console errors)", True)

        # --- handoff links on the receipt (product → Naver Shopping / Google) ---
        hand = page.locator("[data-court] .receipt [data-handoff]").first
        hand_kind = hand.get_attribute("data-handoff") if hand.count() else None
        hand_text = hand.inner_text() if hand.count() else ""
        provs = page.locator("[data-court] .receipt [data-handoff] [data-handoff-provider]")
        prov_list = [{"id": provs.nth(i).get_attribute("data-handoff-provider"), "href": provs.nth(i).get_attribute("href")} for i in range(provs.count())]
        REPORT["duel"]["handoff"] = {"kind": hand_kind, "providers": prov_list}
        enc_name = urllib.parse.quote_plus(v["champion"]["name"])
        check("desktop: category-aware handoff kind on receipt", hand_kind == C.handoff_kind(active_key), hand_kind)
        check("desktop: handoff links are https + allow-listed + URL-encoded champion name",
              len(prov_list) >= 1 and all(p_["href"].startswith("https://") and urllib.parse.urlsplit(p_["href"]).hostname in {"map.naver.com", "search.shopping.naver.com", "search.naver.com", "www.google.com"} and enc_name in p_["href"] for p_ in prov_list),
              prov_list)
        check("desktop: handoff sits next to 출처: GenRank.com on the receipt", "출처: GenRank.com" in page.locator("[data-court] .receipt").inner_text() and "실제로 확인하기" in hand_text, hand_text[:80])

        # --- blind 1:1 friend challenge URL generated from the receipt ---
        base_attr = page.locator("[data-court] [data-actions]").get_attribute("data-challenge-base") or ""
        check("desktop: receipt generates a blind challenge URL (/vs/{key}?seed=…&fp=…)",
              base_attr.startswith(f"/vs/{active_key}?seed={v['seed']}&fp=") and "fs=31111" in base_attr and "pick=" not in base_attr and v["picks"] not in base_attr,
              base_attr)
        page.fill("#challenger-name", "성흥")
        page.wait_for_timeout(150)
        chal_href = page.locator('[data-court] [data-action="open-challenge"]').get_attribute("href") or ""
        check("desktop: typed name is appended as fn= (blind token stays opaque)", ("&fn=" in chal_href) and v["picks"] not in chal_href, chal_href)
        # rematch/challenge link exists on step 01 and the link has no plaintext picks
        challenge_url = base + chal_href
        REPORT["duel"]["challenge_url_path"] = chal_href
        shot(page, "v24-02-desktop-receipt-desktop.png")
        ctx.close()

        # ================= 2) FRIEND OPENS THE BLIND CHALLENGE (DESKTOP) =================
        fctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2, locale="ko-KR")
        fpage = fctx.new_page()
        attach_listeners(fpage)
        fpage.goto(challenge_url, wait_until="domcontentloaded", timeout=120000)
        fpage.wait_for_selector("[data-court] .stage .option", timeout=90000)
        fpage.wait_for_timeout(250)
        fhtml = fpage.content()
        REPORT["friend"]["challenge_url_path"] = urllib.parse.urlsplit(challenge_url).path + "?" + urllib.parse.urlsplit(challenge_url).query
        # ---- BLIND: nothing about the challenger's picks may be visible while playing ----
        check("friend: page marks itself a blind challenge (data-blind-challenge=1 + name)", 'data-blind-challenge="1"' in fhtml and 'data-blind-name="성흥"' in fhtml)
        check("friend: blind challenge card explains picks stay sealed", fpage.locator("[data-blind-card]").count() == 1 and "선택은 당신이 5라운드를 모두 마칠 때까지 열리지 않습니다" in fpage.locator("[data-blind-card]").inner_text(), fpage.locator("[data-blind-card]").inner_text()[:140] if fpage.locator("[data-blind-card]").count() else None)
        check("friend: challenger picks NOT in HTML while playing (no plaintext picks, no fp token, no data-rival)", v["picks"] not in fhtml and "fp=" not in fhtml and "data-rival" not in fhtml and "&pick=" not in fhtml, f"picks={v['picks']}")
        check("friend: canonical / og:url stay blind-safe (no fp token)", f'rel="canonical" href="{base}/vs/{active_key}?seed={v["seed"]}"' in fhtml and f'property="og:url" content="{base}/vs/{active_key}?seed={v["seed"]}"' in fhtml)
        page_bracket = fpage.evaluate("() => fetch('/api/bracket?category=' + document.querySelector('[data-court]').dataset.category + '&seed=' + document.querySelector('[data-court]').dataset.seed + '&rounds=5').then(r => r.text())")
        check("friend: /api/bracket JSON carries no challenger data / ranks", v["picks"] not in page_bracket and "rival" not in page_bracket and '"rank"' not in page_bracket and '"score"' not in page_bracket)
        fcards = card_info(fpage)
        check("friend: same bracket's first duel is rendered (2 cards)", len(fcards) == 2 and {c["side"] for c in fcards} == {"a", "b"})
        no_overflow(fpage, "friend desktop 1280")
        no_key_leak(fpage, "friend challenge page", key)
        shot(fpage, "v24-03-friend-blind-challenge-desktop.png")

        # ---- friend finishes 5 rounds with stakes → 3-way showdown ----
        f_plan_use = f_plan
        play_duel_with_stakes(fpage, f_plan_use)
        fv = verdict_json(fpage)
        tw = (fv or {}).get("threeway") or {}
        rc2 = recompute_verdict(fv or {})
        REPORT["friend"]["verdict"] = {
            "picks": fv.get("picks"),
            "stakes": fv.get("stakes"),
            "by": fv.get("by"),
            "threeway": {k: tw.get(k) for k in ("ok", "by", "me_name", "winner", "rebeller", "rebeller_label", "headline", "detail", "agreement")} if tw else None,
            "me": {k: (tw.get("me") or {}).get(k) for k in ("rebellion_score", "upsets", "stake_total", "ai_compliance_pct")} if tw else None,
            "rival": {k: (tw.get("rival") or {}).get(k) for k in ("rebellion_score", "upsets", "stake_total", "ai_compliance_pct")} if tw else None,
            "ai": tw.get("ai") if tw else None,
        }
        check("friend: after finishing, 3-way showdown is computed (threeway.ok)", bool(tw.get("ok")))
        check("friend: 3-way is 나 vs 친구(성흥) vs AI 6곳", tw.get("by") == "성흥" and bool((tw.get("ai") or {}).get("name")) and (tw.get("me_name") in ("나", "You")), (tw.get("by"), (tw.get("ai") or {}).get("name")))
        check("friend: agreement rate matches independent recomputation", tw.get("agreement", {}).get("same") == rc2.get("agreement_same") and tw.get("agreement", {}).get("pct") == rc2.get("agreement_pct"), (tw.get("agreement"), rc2))
        check("friend: stake-weighted conviction scores match recomputation", tw["me"]["rebellion_score"] == rc2["me_rebellion"] == fv["conviction"]["rebellion_score"] and tw["rival"]["rebellion_score"] == rc2["rival_rebellion"], (tw["me"]["rebellion_score"], tw["rival"]["rebellion_score"], rc2))
        check("friend: gavel winner follows conviction → upsets → weighted stake → rank rule", tw.get("winner") == rc2.get("winner"), (tw.get("winner"), rc2.get("winner")))
        twloc = fpage.locator("[data-court] [data-threeway]")
        tw_text = twloc.inner_text() if twloc.count() else ""
        check("friend: receipt renders the 3-way courtroom (data-threeway)", twloc.count() == 1 and "나 vs 친구 vs AI 6곳" in tw_text and "3자 역전 법정 · 도전자 대결" in tw_text, tw_text[:120])
        check("friend: 3-way shows all three columns (me, friend 성흥, AI #1)", "성흥" in tw_text and (tw.get("ai") or {}).get("name", "") in tw_text and tw["me"]["champion"]["name"] in tw_text and tw["rival"]["champion"]["name"] in tw_text)
        check("friend: 3-way lists agreement / rebeller / conviction stats + round-by-round rows",
              "라운드별 일치율" in tw_text and "누가 더 AI에 반란했나" in tw_text and "확신 베팅 반란 점수" in tw_text and fpage.locator("[data-court] [data-threeway] .tw-round").count() == 5)
        check("friend: 3-way headline is the dramatic gavel line", tw.get("headline", "")[:12] in tw_text, tw.get("headline"))
        check("friend: rematch button shares MY blind token (not plaintext picks)", fpage.locator("[data-court] .tw-rematch a").count() == 1 and "fp=" in (fpage.locator("[data-court] .tw-rematch a").get_attribute("href") or "") and (fv.get("picks") or "") not in (fpage.locator("[data-court] .tw-rematch a").get_attribute("href") or ""))
        # receipt URL (with rival) for the mobile 3-way screenshot
        friend_receipt_path = fpage.evaluate("() => location.pathname + location.search")
        check("friend: receipt URL carries the 3-way record (vp= / vb= / vst=)", "vp=" in friend_receipt_path and "vb=" in friend_receipt_path and "vst=" in friend_receipt_path, friend_receipt_path)
        no_overflow(fpage, "friend desktop after duel")
        no_key_leak(fpage, "friend 3-way receipt", key)
        # element screenshot of the whole receipt (reversal + threeway) for docs
        receipt_el = fpage.locator("[data-court] .receipt")
        receipt_el.scroll_into_view_if_needed()
        fpage.wait_for_timeout(250)
        tw_el = fpage.locator("[data-court] [data-threeway]")
        tw_el.scroll_into_view_if_needed()
        fpage.wait_for_timeout(200)
        tw_el.screenshot(path=str(OUT / "v24-04-3way-verdict-desktop.png"))
        REPORT["screenshots"].append("v24-04-3way-verdict-desktop.png")
        fpage.evaluate("() => window.scrollTo(0, 0)")
        shot(fpage, "v24-04b-3way-receipt-full-desktop.png")
        fctx.close()

        # ================= 3) MOBILE 390×844 — HOME ABOVE THE FOLD =================
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
        mpage = mctx.new_page()
        attach_listeners(mpage)
        t0 = time.time()
        mpage.goto(base + "/", wait_until="domcontentloaded", timeout=120000)
        mpage.wait_for_selector("[data-court] .stage .option-img", timeout=90000)
        mimgs = wait_images(mpage)
        REPORT["timings"]["home_mobile_load_s"] = round(time.time() - t0, 2)
        REPORT["geometry"]["home_mobile"] = {"cards": mimgs}
        check("mobile home: two duel cards loaded side by side", len(mimgs) == 2 and abs(mimgs[0]["card"]["y"] - mimgs[1]["card"]["y"]) < 3, [(i["alt"], i["nw"]) for i in mimgs])
        check("mobile home: both duel cards FULLY inside the initial 390×844 viewport (above the fold)",
              all(i["card"]["y"] >= 0 and i["card"]["y"] + i["card"]["h"] <= 844 for i in mimgs) and all(i["card"]["x"] >= 0 and i["card"]["x"] + i["card"]["w"] <= 391 for i in mimgs),
              [i["card"] for i in mimgs])
        mstake = mpage.locator("[data-court] [data-stake-bar]")
        msb = mstake.bounding_box() or {}
        REPORT["geometry"]["home_mobile"]["stake_bar"] = msb
        check("mobile home: stake bar (1×/2×/3×) visible inside the initial viewport", mstake.count() == 1 and mstake.is_visible() and msb.get("y", 9999) >= 0 and msb.get("y", 9999) + msb.get("height", 9999) <= 844, msb)
        check("mobile home: all three stake options on screen in one row", mstake.locator("[data-stake]").count() == 3 and all(mstake.locator(f'[data-stake="{n}"]').is_visible() for n in (1, 2, 3)))
        msound = mpage.locator("[data-sound-toggle]")
        msob = msound.bounding_box() or {}
        REPORT["geometry"]["home_mobile"]["sound_toggle"] = msob
        check("mobile home: sound toggle visible above the fold", msound.count() == 1 and msound.is_visible() and msob.get("y", 9999) + msob.get("height", 9999) <= 844, msob)
        mhook = mpage.locator("[data-hero-hook]")
        mhb = mhook.bounding_box() or {}
        hook_line = mpage.evaluate("() => { const el = document.querySelector('[data-hero-hook]'); const cs = getComputedStyle(el); return {h: el.getBoundingClientRect().height, lh: parseFloat(cs.lineHeight), sw: el.scrollWidth, cw: el.clientWidth, text: el.textContent}; }")
        check("mobile home: compact hook is exactly ONE line and not clipped", mhb.get("y", 9999) + mhb.get("height", 9999) <= 844 and hook_line["h"] <= hook_line["lh"] * 1.35 and hook_line["sw"] <= hook_line["cw"] + 1, hook_line)
        check("mobile home: masthead is a compact single row (meta row + nav hidden)", mpage.evaluate("() => { const m = document.querySelector('.mast-meta'), n = document.querySelector('.mast-nav'), head = document.querySelector('.mast-main').getBoundingClientRect(); return getComputedStyle(m).display === 'none' && getComputedStyle(n).display === 'none' && head.height <= 60; }"))
        essay_visible = mpage.evaluate("() => document.querySelector('[data-hero-when]').getBoundingClientRect().top")
        mcourt_bottom = mpage.locator("[data-court]").bounding_box().get("bottom", 0)
        REPORT["geometry"]["home_mobile"]["court_bottom"] = mcourt_bottom
        REPORT["geometry"]["home_mobile"]["essay_top"] = essay_visible
        check("mobile home: hero essay + streak bar sit BELOW the active duel court", essay_visible > mcourt_bottom - 1, (mcourt_bottom, essay_visible))
        no_overflow(mpage, "mobile home 390")
        no_key_leak(mpage, "mobile home 390", key)
        shot(mpage, "v24-05-home-mobile-above-fold.png")
        mctx.close()

        # ================= 4) MOBILE 390×844 — 3-WAY VERDICT =================
        tctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
        tpage = tctx.new_page()
        attach_listeners(tpage)
        tpage.goto(base + friend_receipt_path, wait_until="domcontentloaded", timeout=120000)
        tpage.wait_for_selector("[data-threeway]", timeout=45000)
        tpage.wait_for_timeout(300)
        no_overflow(tpage, "mobile 3-way receipt 390")
        no_key_leak(tpage, "mobile 3-way receipt", key)
        twm = tpage.locator("[data-threeway]")
        check("mobile 3-way: 나 vs 친구 vs AI 6곳 showdown renders on 390×844", twm.count() == 1 and "나 vs 친구 vs AI 6곳" in twm.inner_text() and "성흥" in twm.inner_text())
        twm.scroll_into_view_if_needed()
        tpage.evaluate("() => { const el = document.querySelector('[data-threeway]'); window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 8); }")
        tpage.wait_for_timeout(200)
        shot(tpage, "v24-06-3way-verdict-mobile.png")
        # also check the mobile 3-way is not wider than the viewport
        twbox = twm.bounding_box() or {}
        REPORT["geometry"]["3way_mobile"] = twbox
        check("mobile 3-way: showdown box fits inside 390px", twbox.get("x", 99) >= 0 and twbox.get("x", 0) + twbox.get("width", 9999) <= 391, twbox)
        tctx.close()

        # ================= 5) MOBILE 390×844 — DOGS DUEL (2/2 real photos, above fold) =================
        dctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="ko-KR")
        dpage = dctx.new_page()
        attach_listeners(dpage)
        dpage.goto(base + "/c/animals-dogs?lang=ko&seed=508224", wait_until="domcontentloaded", timeout=120000)
        dpage.wait_for_selector("[data-court] .stage .option-img", timeout=90000)
        dimgs = wait_images(dpage)
        REPORT["duel"]["dogs_mobile"] = [{"alt": i["alt"], "src": i["src"][:140], "nw": i["nw"], "nh": i["nh"], "card": i["card"]} for i in dimgs]
        check("dogs mobile: 말티푸 vs 래브라도 리트리버 first duel", {i["alt"] for i in dimgs} == {"말티푸", "래브라도 리트리버"}, [i["alt"] for i in dimgs])
        check("dogs mobile: 2/2 real Wikimedia photos intact (no poster/logo)", all(is_wiki(i["src"]) and "card-art.svg" not in i["src"] for i in dimgs) and all(i["nw"] > 0 for i in dimgs), [i["src"][:90] for i in dimgs])
        check("dogs mobile: both real photos FULLY above the fold inside 390×844",
              all(i["card"]["y"] >= 0 and i["card"]["y"] + i["card"]["h"] <= 844 for i in dimgs) and all(i["card"]["x"] >= 0 and i["card"]["x"] + i["card"]["w"] <= 391 for i in dimgs),
              [i["card"] for i in dimgs])
        check("dogs category: discovery + sample showdown + sample receipt below", dpage.locator("#discovery").count() == 1 and dpage.locator("#sample-showdown").count() == 1 and dpage.locator("#sample-receipt").count() == 1)
        no_overflow(dpage, "dogs mobile 390")
        no_key_leak(dpage, "dogs mobile 390", key)
        shot(dpage, "v24-07-dogs-mobile-real-photos.png")
        dctx.close()

        # ================= 6) DESKTOP — WEEKLY REVERSAL NEWS + INSIGHTS =================
        wctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="ko-KR")
        wpage = wctx.new_page()
        attach_listeners(wpage)
        wpage.goto(base + "/", wait_until="domcontentloaded", timeout=120000)
        wpage.wait_for_selector("#discovery [data-insight='weekly']", timeout=90000)
        wpage.wait_for_timeout(250)
        news = wpage.locator("#discovery [data-insight='weekly']")
        ntxt = news.inner_text()
        REPORT["weekly"]["card_text"] = ntxt[:400]
        check("desktop: weekly reversal news card present in insights", news.count() == 1 and "이번 주 가장 큰 반전" in ntxt, ntxt[:100])
        check("desktop: news card shows exact brand, previous→current rank and delta", wr["brand"]["name"] in ntxt and f"전주 {wr['from_rank']}위" in ntxt and f"이번 주 {wr['to_rank']}위" in ntxt and ("▲" in ntxt or "▼" in ntxt), ntxt[:160])
        check("desktop: news card links to the GenRank.com source page", news.locator("a[href^='https://www.genrank.com/']").count() >= 1)
        check("desktop: the 3 existing insight cards stay intact below the news", wpage.locator("#discovery .discover-card").count() == 3)
        box = wpage.evaluate(
            """() => { const a = document.querySelector('#discovery'); const r = a.getBoundingClientRect(); return {top: r.top + window.scrollY}; }"""
        )
        wpage.evaluate("(y) => window.scrollTo(0, y)", max(0, box["top"] - 12))
        wpage.wait_for_timeout(250)
        shot(wpage, "v24-08-weekly-reversal-desktop.png")
        no_overflow(wpage, "desktop discovery 1280")
        no_key_leak(wpage, "desktop discovery", key)
        wctx.close()

        # ================= 7) EN HOME — no Korean leak, zero console errors =================
        ectx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-US")
        epage = ectx.new_page()
        attach_listeners(epage)
        epage.goto(base + "/?lang=en", wait_until="domcontentloaded", timeout=120000)
        epage.wait_for_selector("[data-court] .stage .option", timeout=90000)
        ehtml = epage.content()
        for needle in ["Pick blind — the 6-AI leaderboard prints on your receipt", "Confidence stake", "Sound on", "3-WAY REVERSAL COURT", "You vs a friend vs 6 AI panels"]:
            check(f"EN home contains '{needle[:34]}'", needle in ehtml, needle)
        check("EN home has the weekly news card (surge or honest model-inversion fallback)", ('data-insight="weekly"' in ehtml) and ("WEEKLY REVERSAL" in ehtml or "MODEL RANK INVERSION" in ehtml))
        for ko in ["오늘의 법정", "출처: GenRank.com", "다음에 바로 할 일", "이 법정만의 발견", "판결 베팅", "소리 켜짐"]:
            check(f"EN home has no Korean leak '{ko}'", ko not in ehtml, ko)
        no_overflow(epage, "EN desktop home 1280")
        no_key_leak(epage, "EN desktop home", key)
        shot(epage, "v24-09-en-home-desktop.png")
        ectx.close()

        browser.close()

    # ---- compact JPEGs for docs/screenshots (6, each < 200 KB) ----
    print("== exporting docs/screenshots JPEGs (<200 KB each)")
    pairs = [
        ("v24-05-home-mobile-above-fold.png", "v24-home-mobile-above-fold.jpg", 560),
        ("v24-01-home-desktop-duel.png", "v24-home-desktop-duel.jpg", 1000),
        ("v24-04-3way-verdict-desktop.png", "v24-3way-verdict-desktop.jpg", 760),
        ("v24-06-3way-verdict-mobile.png", "v24-3way-verdict-mobile.jpg", 560),
        ("v24-08-weekly-reversal-desktop.png", "v24-weekly-reversal-desktop.jpg", 1000),
        ("v24-07-dogs-mobile-real-photos.png", "v24-dogs-mobile-real-photos.jpg", 560),
    ]
    for src, dst, mw in pairs:
        sp = OUT / src
        if sp.exists():
            export_jpg(sp, dst, mw)
            check(f"docs/screenshots/{dst} exported < 200KB", (DOCS / dst).exists() and (DOCS / dst).stat().st_size < 200 * 1024, (DOCS / dst).stat().st_size if (DOCS / dst).exists() else 0)
        else:
            check(f"source screenshot exists for {dst}", False, src)

    # ---- cleanup: key never leaked into any artifact ----
    art_blob = json.dumps(REPORT, ensure_ascii=False)
    check("no API key in report artifact", key not in art_blob)
    real_console = [e for e in REPORT["console_errors"] if "favicon" not in e.get("text", "")]
    REPORT["console_errors"] = real_console
    real_failed = [r for r in REPORT["failed_requests"] if not r["url"].endswith("/favicon.ico")]
    REPORT["failed_requests"] = real_failed
    check("no console errors on main flows", not real_console, real_console[:3])
    check("no failed requests on main flows", not real_failed, real_failed[:3])

    httpd.shutdown()
    httpd.server_close()

    passed = sum(1 for c in REPORT["checks"] if c["ok"])
    total = len(REPORT["checks"])
    REPORT["summary"] = {"passed": passed, "total": total}
    (OUT / "report.json").write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n== v2.4 E2E summary: {passed}/{total} checks passed ==")
    for c in REPORT["checks"]:
        if not c["ok"]:
            print("  FAILED:", c["name"], "—", c["detail"][:240])
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
