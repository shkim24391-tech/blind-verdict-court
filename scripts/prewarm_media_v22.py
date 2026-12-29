#!/usr/bin/env python3
"""v2.2 media pre-warm — 3-tier real photo resolution for the featured courts.

1. Clears stale v1 cache entries (poster-only misses and non-photo flags/logos)
   so they get re-resolved through Tier 2 (cross-language Wikipedia) and Tier 3
   (Wikimedia Commons photo search).
2. Resolves every entity of the six KO featured courts (local samples in
   data/rankings/*.json) and the six EN featured courts (data/cache/rankings_*_en.json),
   which covers every matchup of every seed — including animals-dogs seed
   508224 (말티푸 vs 래브라도 리트리버) and content-music seed 781056
   (Beyoncé vs BTS).
3. Writes the after hit-rate into screenshots-v22/before_after.json (the
   "before" numbers were recorded with the v2.1 code + v2.1 cache).

Usage:
    python3 scripts/prewarm_media_v22.py            # resolve with the real cache
    PREWARM_BUDGET=240 python3 scripts/prewarm_media_v22.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import court as C  # noqa: E402
import media as MEDIA  # noqa: E402

CACHE = ROOT / "data" / "media_cache"
OUT = ROOT / "screenshots-v22"
REPORT = OUT / "before_after.json"

KO = ["places-cafes", "content-tv-kdramas", "services-restaurant-brands", "animals-dogs", "products-health-sleep", "software-ecommerce-secondhand"]
EN = ["content-music", "content-film", "content-gaming", "places-travel", "products-fashion-shoes", "products-food-coffee"]


def load_rows(key: str, lang: str):
    if lang == "ko":
        p = ROOT / "data" / "rankings" / f"{key}.json"
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))
    p = ROOT / "data" / "cache" / f"rankings_{key}_en.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))["body"]


def featured_items():
    items = []
    for lang, keys in (("ko", KO), ("en", EN)):
        for key in keys:
            body = load_rows(key, lang)
            if not body:
                continue
            info = C.category_info_from_rankings(body)
            cat_name = C.category_name(info, lang)
            hint = cat_name if lang == "en" else ""
            items.append({"lang": lang, "key": key, "info": info, "hint": hint, "names": [r["name"] for r in info["rows"]]})
    return items


def measure(resolver: MEDIA.MediaResolver, items, *, write_key: str):
    """Hit rates on the v2.1 baseline seeds (daily seed per court) + all players."""
    out = {}
    for it in items:
        lang, key, info, hint = it["lang"], it["key"], it["info"], it["hint"]
        seed = C.daily_seed(key)
        bracket = C.build_bracket(info["rows"], key, seed, C.ROUNDS_DEFAULT, lang=lang)
        names = [p["name"] for p in bracket["players"]]
        imgs = {n: resolver.image_for({"name": n}, lang, hint=hint, category_key=key) for n in names}
        m0 = bracket["matchups"][0]
        duel = [m0["a"]["name"], m0["b"]["name"]]
        photos = 0
        real_photos = 0
        for n, img in imgs.items():
            if img and img.get("url"):
                photos += 1
                if not MEDIA._looks_like_non_photo(img["url"], ""):
                    real_photos += 1
        duel_photos = sum(1 for n in duel if imgs.get(n))
        duel_real = sum(1 for n in duel if imgs.get(n) and not MEDIA._looks_like_non_photo(imgs[n]["url"], ""))
        out[key] = {
            "seed": seed,
            "duel": duel,
            "duel_photos": duel_photos,
            "duel_real_photos": duel_real,
            "players_photos": photos,
            "players_real_photos": real_photos,
            "players_total": len(names),
            "detail": {
                n: (None if not imgs[n] else {"credit": imgs[n].get("credit", ""), "real": not MEDIA._looks_like_non_photo(imgs[n]["url"], ""), "url": imgs[n]["url"][:140]})
                for n in names
            },
        }
    return out


def main() -> int:
    budget = float(os.environ.get("PREWARM_BUDGET", "240"))
    started = time.time()
    OUT.mkdir(exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)

    # 1) clear stale v1 miss / non-photo entries
    cleared = 0
    for f in sorted(CACHE.glob("*.json")):
        try:
            entry = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if MEDIA.MediaResolver._stale_entry(entry):
            f.unlink()
            cleared += 1
    print(f"cleared {cleared} stale v1 miss/non-photo cache entries")

    items = featured_items()
    resolver = MEDIA.MediaResolver(CACHE, allow_network=True)

    # 2) resolve every player of every featured court (Tier 1 → 2 → 3)
    todo = [(it, n) for it in items for n in it["names"]]
    resolved = skipped = 0
    for it, name in todo:
        if time.time() - started > budget:
            print(f"budget reached after {resolved} lookups ({skipped} already cached); re-run to continue")
            break
        entry = resolver._load(name, it["lang"])
        if entry is not None:
            skipped += 1
            continue
        res = resolver.lookup(name, it["lang"], hint=it["hint"], category_key=it["key"])
        resolved += 1
        if res:
            print(f"  [{it['lang']}] {it['key']:30s} {name:28s} → {res.get('credit')} ({res.get('width')}×{res.get('height')})")
        else:
            print(f"  [{it['lang']}] {it['key']:30s} {name:28s} → poster (no Wikimedia photo)")
    print(f"lookups this run: {resolved}, already cached: {skipped}")

    # 2b) upgrade pass: featured names that still point at a flag/logo (a Tier-1
    #     fallback) are retried once with their category context
    upgrades = []
    for it in items:
        for name in it["names"]:
            entry = resolver._load(name, it["lang"])
            res = (entry or {}).get("result") or {}
            if entry and entry.get("status") == "ok" and MEDIA._looks_like_non_photo(res.get("url"), res.get("title") or ""):
                upgrades.append((it, name))
    for it, name in upgrades:
        if time.time() - started > budget:
            print("budget reached during upgrade pass; re-run to continue")
            break
        try:
            resolver._path(name, it["lang"]).unlink()
        except OSError:
            pass
        resolver._mem.pop(resolver._key(name, it["lang"]), None)
        res = resolver.lookup(name, it["lang"], hint=it["hint"], category_key=it["key"])
        print(f"  [upgrade] [{it['lang']}] {it['key']:26s} {name:28s} → {res.get('credit') if res else 'poster'} {res.get('title') if res else ''}")

    # 3) after hit-rate (from the cache)
    offline = MEDIA.MediaResolver(CACHE, allow_network=False)
    after = {"ko": {}, "en": {}}
    for lang in ("ko", "en"):
        sub = [it for it in items if it["lang"] == lang]
        m = measure(offline, sub, write_key="after")
        after[lang] = m
        print(f"== after [{lang}]")
        for key, row in m.items():
            print(f"  {key:30s} duel {row['duel'][0]}={'PHOTO' if row['duel_photos'] >= 1 else 'POSTER'} / {row['duel'][1]}  duel real={row['duel_real_photos']}/2 players {row['players_photos']}/{row['players_total']} (real {row['players_real_photos']})")

    data = {}
    if REPORT.exists():
        try:
            data = json.loads(REPORT.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
    data["after"] = after
    data["after_summary"] = {
        lang: {
            "duel_photos": sum(r["duel_photos"] for r in after[lang].values()),
            "duel_total": 2 * len(after[lang]),
            "duel_real_photos": sum(r["duel_real_photos"] for r in after[lang].values()),
            "players_photos": sum(r["players_photos"] for r in after[lang].values()),
            "players_real_photos": sum(r["players_real_photos"] for r in after[lang].values()),
            "players_total": sum(r["players_total"] for r in after[lang].values()),
        }
        for lang in ("ko", "en")
    }
    data["after_generated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    REPORT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", REPORT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
