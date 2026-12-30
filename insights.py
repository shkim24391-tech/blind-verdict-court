"""Data Discovery / Insight Engine (v2.3) for 블라인드 결정장애 재판소.

Everything here is computed from real GenRank.com API v2 responses — nothing
is hard-coded or invented:

* ``GET /categories/{key}/rankings?language=xx&limit=20``
      rows[].{slug, name, rank, score, previous_rank}
* ``GET /entities/{slug}/overview?language=xx``
      questions[].{slug, text, status, inclusion_rate_4w, mean_rank}
      questions[].models[].{model_id, trials, mentions, mean_rank, cited}
* ``GET /models?language=xx``
      models[].{model_id, name, provider, weight}

Three discoveries the raw leaderboard table hides:

1. **Model divergence index (AI 의견 분열 지수)** — among the active
   category's top brands, which brand splits the AI panel the most: the share
   of trials in which the most generous model named it vs the most skeptical
   model (exact ``mentions / trials`` and each model's ``mean_rank``).
2. **Hidden underdog (숨은 복병)** — a brand in the lower half of the panel's
   mention-rate ranking whose *mean rank when mentioned* is the strongest, plus
   the spread between the kindest and harshest model (``max - min mean_rank``).
3. **Top-3 dominance (AI 쏠림도)** — share of the TOP-20 score total held by
   the top 3 brands (and by #1 alone), straight from the ranking rows.

The module also carries the pure-Python twin of the browser "daily streak"
math (``streak_from_dates``) so the rule can be unit-tested without a browser;
``static/app.js`` implements the same rule over ``localStorage``.
"""

from __future__ import annotations

import datetime as _dt

import court as C

INSIGHT_SAMPLE_LIMIT = 5
INSIGHT_TTL_SECONDS = 1800


def _num(v, default=None):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if f != f:  # NaN
        return default
    return f


def _r1(v):
    return round(float(v), 1) if v is not None else None


def _r2(v):
    return round(float(v), 2) if v is not None else None


# --------------------------------------------------------------------------- #
# 3. Concentration / Top-3 dominance (rankings rows only)
# --------------------------------------------------------------------------- #
def concentration(rows, *, limit: int = 20) -> dict | None:
    """Exact share of the TOP-20 score total held by #1 and the top 3 brands."""
    clean = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        sc = _num(r.get("score"))
        if sc is None or sc < 0:
            continue
        clean.append(r)
        if len(clean) >= limit:
            break
    if not clean:
        return None
    total = sum(float(r["score"]) for r in clean)
    if total <= 0:
        return None

    def share(part: float) -> float:
        return round(100.0 * part / total, 1)

    def row_public(r: dict) -> dict:
        sc = float(r["score"])
        return {
            "slug": r.get("slug"),
            "name": r.get("name") or r.get("slug"),
            "rank": r.get("rank"),
            "score": _r2(sc),
            "share_pct": share(sc),
        }

    top3 = clean[:3]
    top5 = clean[:5]
    top3_sum = sum(float(r["score"]) for r in top3)
    top5_sum = sum(float(r["score"]) for r in top5)
    top1 = clean[0]
    return {
        "n_rows": len(clean),
        "score_sum": _r2(total),
        "top1": row_public(top1),
        "top3": [row_public(r) for r in top3],
        "top3_share_pct": share(top3_sum),
        "top5_share_pct": share(top5_sum),
        "rest_share_pct": round(100.0 - share(top3_sum), 1),
        "top1_lead_over_2_pct": (
            round(100.0 * (float(top1["score"]) - float(clean[1]["score"])) / float(top1["score"]), 1)
            if len(clean) > 1 and float(top1["score"]) > 0
            else None
        ),
    }


# --------------------------------------------------------------------------- #
# 0. Weekly reversal / surge headline (v2.4) — week-over-week rank deltas
# --------------------------------------------------------------------------- #
def weekly_reversal(rows, *, week_start=None, previous_week=None, profiles=None, lang: str = "ko") -> dict | None:
    """Biggest week-over-week rank reversal among the real ranking rows.

    Uses the genuine ``previous_rank`` / ``rank`` fields of
    ``GET /categories/{key}/rankings`` (plus the category's ``previous_week``
    and ``week_start``). When no row carries a delta field, it honestly falls
    back to the largest model-vs-aggregate rank inversion computed from the
    real per-model overviews (``profiles``) — never a fabricated number.
    """
    up = None
    down = None
    new_entries = []
    rows_with_delta = 0
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        rank = r.get("rank")
        prev = r.get("previous_rank")
        if not isinstance(rank, int):
            continue
        name = r.get("name") or r.get("slug") or ""
        score = _r2(_num(r.get("score")))
        if isinstance(prev, int):
            rows_with_delta += 1
            delta = prev - rank
            if delta > 0:
                cand = {
                    "slug": r.get("slug"),
                    "name": name,
                    "from_rank": prev,
                    "to_rank": rank,
                    "rank_delta": delta,
                    "score": score,
                    "direction": "up",
                }
                if up is None or (delta, score or 0) > (up["rank_delta"], up["score"] or 0):
                    up = cand
            elif delta < 0:
                cand = {
                    "slug": r.get("slug"),
                    "name": name,
                    "from_rank": prev,
                    "to_rank": rank,
                    "rank_delta": delta,
                    "score": score,
                    "direction": "down",
                }
                if down is None or (-delta, score or 0) > (-down["rank_delta"], down["score"] or 0):
                    down = cand
        elif prev is None and rank > 1:
            new_entries.append({"slug": r.get("slug"), "name": name, "rank": rank, "score": score})

    if up or down:
        if up and (not down or up["rank_delta"] >= abs(down["rank_delta"])):
            lead = up
            kind = "weekly_surge"
        else:
            lead = down
            kind = "weekly_drop"
        return {
            "ok": True,
            "kind": kind,
            "fallback": False,
            "brand": {"slug": lead["slug"], "name": lead["name"], "score": lead["score"]},
            "from_rank": lead["from_rank"],
            "to_rank": lead["to_rank"],
            "rank_delta": lead["rank_delta"],
            "week_start": week_start,
            "previous_week": previous_week,
            "up": up,
            "down": down,
            "new_entries": new_entries[:3],
            "new_count": len(new_entries),
            "rows_with_delta": rows_with_delta,
            "aggregate_rank": None,
            "model_mean_rank": None,
            "gap": None,
        }

    # honest fallback: no rank-delta field in the API response
    best = None
    for p in profiles or []:
        if not isinstance(p, dict):
            continue
        ar, mr = p.get("rank"), p.get("mean_rank")
        if not isinstance(ar, int) or mr is None:
            continue
        gap = round(abs(float(mr) - float(ar)), 2)
        if best is None or gap > best["gap"]:
            best = {
                "slug": p.get("slug"),
                "name": p.get("name") or p.get("slug") or "",
                "rank": ar,
                "mean_rank": _r2(mr),
                "gap": gap,
                "score": p.get("score"),
            }
    if best is not None:
        return {
            "ok": True,
            "kind": "model_inversion",
            "fallback": True,
            "brand": {"slug": best["slug"], "name": best["name"], "score": best["score"]},
            "from_rank": None,
            "to_rank": None,
            "rank_delta": None,
            "week_start": week_start,
            "previous_week": previous_week,
            "up": None,
            "down": None,
            "new_entries": new_entries[:3],
            "new_count": len(new_entries),
            "rows_with_delta": 0,
            "aggregate_rank": best["rank"],
            "model_mean_rank": best["mean_rank"],
            "gap": best["gap"],
        }
    return None


# --------------------------------------------------------------------------- #
# Per-entity model profile from GET /entities/{slug}/overview
# --------------------------------------------------------------------------- #
def _panel_from_questions(questions) -> list[dict]:
    """Fallback panel when /models gave no usable rows: use the model_ids in the overview."""
    seen = {}
    for q in questions or []:
        for row in q.get("models") or []:
            if not isinstance(row, dict):
                continue
            mid = row.get("model_id")
            if not mid or mid in seen:
                continue
            seen[mid] = {
                "model_id": str(mid),
                "name": str(mid).split("/")[-1],
                "provider": str(mid).split("/")[0] if "/" in str(mid) else "",
                "weight": 0.0,
                "weight_pct": None,
                "web_search": False,
                "collection": "",
            }
    out = list(seen.values())
    out.sort(key=lambda x: x["name"])
    return out


def entity_profile(row: dict, models, overview: dict, *, lang: str = "ko") -> dict | None:
    """Per-model mention rate / mean rank for one ranking row + its overview body."""
    if not isinstance(row, dict) or not isinstance(overview, dict):
        return None
    questions, active_only = C._jury_question_set(overview)
    if not questions:
        return None
    panel = C.jury_panel(models or [])
    if not panel:
        panel = _panel_from_questions(questions)
    stats = C._jury_model_stats(panel, questions)

    per_model = []
    tot_trials = 0
    tot_mentions = 0
    mr_w = 0.0
    mr_w_n = 0
    for m in panel:
        s = stats.get(m["model_id"]) or {"trials": 0, "mentions": 0, "mean_rank": None, "mention_rate_pct": None}
        tot_trials += int(s["trials"] or 0)
        tot_mentions += int(s["mentions"] or 0)
        if s.get("mentions") and s.get("mean_rank") is not None:
            mr_w += float(s["mean_rank"]) * int(s["mentions"])
            mr_w_n += int(s["mentions"])
        per_model.append(
            {
                "model_id": m["model_id"],
                "name": m.get("name") or str(m["model_id"]).split("/")[-1],
                "provider": m.get("provider") or "",
                "weight_pct": m.get("weight_pct"),
                "trials": int(s["trials"] or 0),
                "mentions": int(s["mentions"] or 0),
                "rate_pct": _r1(s.get("mention_rate_pct")),
                "mean_rank": _r2(s.get("mean_rank")),
            }
        )
    if tot_trials <= 0:
        return None
    weighted_mr = round(mr_w / mr_w_n, 2) if mr_w_n else None
    rates = [p["rate_pct"] for p in per_model if p["rate_pct"] is not None and p["trials"] > 0]
    ranked = [p for p in per_model if p["mentions"] > 0 and p["mean_rank"] is not None]
    spread = None
    kindest = harshest = None
    if len(ranked) >= 2:
        kindest = min(ranked, key=lambda p: (p["mean_rank"], -p["mentions"]))
        harshest = max(ranked, key=lambda p: (p["mean_rank"], -p["mentions"]))
        spread = _r2(harshest["mean_rank"] - kindest["mean_rank"])
    return {
        "slug": row.get("slug"),
        "name": row.get("name") or row.get("slug"),
        "rank": row.get("rank"),
        "score": _r2(_num(row.get("score"))),
        "trials": tot_trials,
        "mentions": tot_mentions,
        "mention_rate_pct": round(100.0 * tot_mentions / tot_trials, 1) if tot_trials else None,
        "mean_rank": weighted_mr,
        "panel_mean_rate_pct": round(sum(rates) / len(rates), 1) if rates else None,
        "rank_spread": spread,
        "kindest_model": (
            {"name": kindest["name"], "mean_rank": kindest["mean_rank"], "mentions": kindest["mentions"], "trials": kindest["trials"]}
            if kindest
            else None
        ),
        "harshest_model": (
            {"name": harshest["name"], "mean_rank": harshest["mean_rank"], "mentions": harshest["mentions"], "trials": harshest["trials"]}
            if harshest
            else None
        ),
        "models_with_data": len(ranked),
        "questions": len(questions),
        "active_only": active_only,
        "per_model": per_model,
    }


# --------------------------------------------------------------------------- #
# 1. Model divergence index
# --------------------------------------------------------------------------- #
def divergence(profiles: list[dict]) -> dict | None:
    """Brand + model pair with the widest mention-rate gap inside the panel."""
    best = None
    best_key = None
    for p in profiles or []:
        active = [m for m in p.get("per_model") or [] if m["trials"] > 0 and m["rate_pct"] is not None]
        if len(active) < 2:
            continue
        hi = max(active, key=lambda m: (m["rate_pct"], m["mentions"], m["name"]))
        lo = min(active, key=lambda m: (m["rate_pct"], -m["mentions"], m["name"]))
        gap = round(hi["rate_pct"] - lo["rate_pct"], 1)
        if gap <= 0:
            continue
        key = (gap, p.get("rank_spread") or 0, p.get("mentions") or 0)
        if best_key is None or key > best_key:
            best_key = key
            best = {
                "entity": {"slug": p["slug"], "name": p["name"], "rank": p.get("rank"), "score": p.get("score")},
                "high": {
                    "model_id": hi["model_id"],
                    "name": hi["name"],
                    "provider": hi.get("provider") or "",
                    "mentions": hi["mentions"],
                    "trials": hi["trials"],
                    "rate_pct": hi["rate_pct"],
                    "mean_rank": hi["mean_rank"],
                },
                "low": {
                    "model_id": lo["model_id"],
                    "name": lo["name"],
                    "provider": lo.get("provider") or "",
                    "mentions": lo["mentions"],
                    "trials": lo["trials"],
                    "rate_pct": lo["rate_pct"],
                    "mean_rank": lo["mean_rank"],
                },
                "gap_pp": gap,
                "rank_spread": p.get("rank_spread"),
                "kindest_model": p.get("kindest_model"),
                "harshest_model": p.get("harshest_model"),
                "entity_mean_rank": p.get("mean_rank"),
                "entity_mention_rate_pct": p.get("mention_rate_pct"),
                "questions": p.get("questions"),
                "active_only": p.get("active_only"),
                "trials_entity": p.get("trials"),
                "mentions_entity": p.get("mentions"),
                "models_with_data": p.get("models_with_data"),
            }
    return best


# --------------------------------------------------------------------------- #
# 2. Hidden underdog / efficiency gap
# --------------------------------------------------------------------------- #
def underdog(profiles: list[dict]) -> dict | None:
    """Lower-half mention rate + strongest mean rank when mentioned."""
    cands = [p for p in profiles or [] if p.get("mention_rate_pct") is not None and p.get("mean_rank") is not None]
    if len(cands) < 2:
        return None  # a "lower half" needs at least two profiles to compare
    # order by mention rate ascending -> "rarely named" first
    by_rate = sorted(cands, key=lambda p: (p["mention_rate_pct"], p["mentions"], str(p["slug"])))
    rates = [p["mention_rate_pct"] for p in by_rate]
    n = len(rates)
    median = rates[n // 2] if n % 2 == 1 else (rates[n // 2 - 1] + rates[n // 2]) / 2.0
    lower_half = [p for p in by_rate if p["mention_rate_pct"] <= median]
    if not lower_half:
        lower_half = by_rate[: max(1, (n + 1) // 2)]
    pick = min(lower_half, key=lambda p: (p["mean_rank"], p["mention_rate_pct"], str(p["slug"])))
    by_mr = sorted(cands, key=lambda p: (p["mean_rank"], -p["mention_rate_pct"], str(p["slug"])))
    rate_pos = 1 + sum(1 for p in cands if p["mention_rate_pct"] < pick["mention_rate_pct"])
    mr_pos = 1 + sum(1 for p in cands if p["mean_rank"] < pick["mean_rank"])
    return {
        "entity": {"slug": pick["slug"], "name": pick["name"], "rank": pick.get("rank"), "score": pick.get("score")},
        "mention_rate_pct": pick["mention_rate_pct"],
        "mentions": pick["mentions"],
        "trials": pick["trials"],
        "mean_rank": pick["mean_rank"],
        "rank_spread": pick.get("rank_spread"),
        "kindest_model": pick.get("kindest_model"),
        "harshest_model": pick.get("harshest_model"),
        "questions": pick.get("questions"),
        "active_only": pick.get("active_only"),
        "models_with_data": pick.get("models_with_data"),
        "candidates": len(cands),
        "rate_position": rate_pos,  # 1 = lowest mention rate of the candidates
        "mean_rank_position": mr_pos,  # 1 = best mean rank of the candidates
        "efficiency_gap": rate_pos - mr_pos,  # > 0 -> ranked higher than its mention frequency suggests
        "median_mention_rate_pct": round(median, 1),
        "window_rate_pct": [by_rate[0]["mention_rate_pct"], by_rate[-1]["mention_rate_pct"]],
    }


# --------------------------------------------------------------------------- #
# Full payload
# --------------------------------------------------------------------------- #
def build_insights(category_info: dict, models, overviews: dict, *, lang: str = "ko", sample_limit: int = INSIGHT_SAMPLE_LIMIT) -> dict:
    """Compute all three discoveries for one category from real API v2 bodies."""
    info = category_info or {}
    rows = [r for r in (info.get("rows") or []) if isinstance(r, dict)]
    lng = "ko" if lang == "ko" else "en"
    profiles = []
    candidates = []
    for r in rows[:sample_limit]:
        slug = r.get("slug")
        candidates.append(
            {
                "slug": slug,
                "name": r.get("name") or slug,
                "rank": r.get("rank"),
                "score": _r2(_num(r.get("score"))),
                "overview": bool((overviews or {}).get(slug)),
            }
        )
        ov = (overviews or {}).get(slug)
        if ov:
            prof = entity_profile(r, models, ov, lang=lng)
            if prof:
                profiles.append(prof)
    conc = concentration(rows)
    div = divergence(profiles)
    dog = underdog(profiles)
    weekly = weekly_reversal(
        rows,
        week_start=info.get("week_start"),
        previous_week=info.get("previous_week"),
        profiles=profiles,
        lang=lng,
    )
    compact = [
        {
            "slug": p["slug"],
            "name": p["name"],
            "rank": p["rank"],
            "mention_rate_pct": p["mention_rate_pct"],
            "mean_rank": p["mean_rank"],
            "trials": p["trials"],
            "mentions": p["mentions"],
            "rank_spread": p["rank_spread"],
            "questions": p["questions"],
        }
        for p in profiles
    ]
    return {
        "ok": True,
        "lang": lng,
        "category": {
            "key": info.get("key") or "",
            "name": C.category_name(info, lng) if info.get("key") else "",
            "name_ko": info.get("name_ko") or "",
            "name_en": info.get("name_en") or "",
            "week_start": info.get("week_start"),
            "methodology_version": info.get("methodology_version"),
            "total": info.get("total"),
        },
        "sample_limit": sample_limit,
        "candidates_total": len(candidates),
        "candidates_checked": len(profiles),
        "candidates": compact,
        "concentration": conc,
        "divergence": div,
        "underdog": dog,
        "weekly_reversal": weekly,
        "source": {
            "name": "GenRank.com",
            "attribution": C.attribution(lng),
            "endpoints": [
                f"/categories/{info.get('key') or ''}/rankings?language={lng}&limit=20",
                f"/entities/{{slug}}/overview?language={lng}",
                f"/models?language={lng}",
            ],
            "fields": [
                "rankings[].rank",
                "rankings[].score",
                "rankings[].previous_rank",
                "questions[].models[].trials",
                "questions[].models[].mentions",
                "questions[].models[].mean_rank",
                "models[].model_id",
                "models[].name",
            ],
        },
    }


# --------------------------------------------------------------------------- #
# Daily streak (pure-Python twin of static/app.js computeStreak)
# --------------------------------------------------------------------------- #
def streak_from_dates(days, today_iso: str) -> int:
    """Consecutive-day streak ending today — or yesterday if today has no verdict yet."""
    seen = set()
    for d in days or []:
        if isinstance(d, str) and len(d) >= 10:
            seen.add(d[:10])
    if not seen:
        return 0
    try:
        cur = _dt.date.fromisoformat(str(today_iso)[:10])
    except ValueError:
        return 0
    if cur.isoformat() not in seen:
        cur = cur - _dt.timedelta(days=1)
    n = 0
    while cur.isoformat() in seen:
        n += 1
        cur = cur - _dt.timedelta(days=1)
    return n


def streak_summary(log_entries, today_iso: str) -> dict:
    """Derive streak / day count / average AI compliance from client log entries."""
    days = []
    pcts = []
    for e in log_entries or []:
        if not isinstance(e, dict):
            continue
        ts = e.get("ts")
        date_str = e.get("date")
        if not date_str and isinstance(ts, (int, float)):
            try:
                dt = _dt.datetime.fromtimestamp(ts / 1000.0, _dt.timezone(_dt.timedelta(hours=9)))
                date_str = dt.strftime("%Y-%m-%d")
            except (OverflowError, OSError, ValueError):
                date_str = None
        if isinstance(date_str, str) and len(date_str) >= 10:
            days.append(date_str[:10])
        pct = e.get("pct")
        if isinstance(pct, (int, float)):
            pcts.append(float(pct))
    today = str(today_iso)[:10]
    return {
        "today": today,
        "played_today": today in set(days),
        "streak": streak_from_dates(days, today),
        "days_played": len(set(days)),
        "verdicts": len(pcts),
        "avg_compliance_pct": round(sum(pcts) / len(pcts), 1) if pcts else None,
    }
