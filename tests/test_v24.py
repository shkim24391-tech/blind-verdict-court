"""v2.4 tests — Originality (3-way reversal court) · Weekly reversal news ·
Confidence stake · Real device features · Above-the-fold mobile/desktop layout.

Covers every v2.4 pillar against the real GenRank.com API v2 response shapes:

* **Confidence stake / 판결 베팅**: normalize_stakes validation, opaque blind
  challenge token (encode/decode), stake-weighted Rebellion/Conviction Score
  (Σ stake × rank gap on upset rounds), stake + rival stake encoded into the
  shareable receipt/challenge strings, `/api/verdict` stakes payload.
* **3-way showdown (나 vs 친구 vs AI 6곳)**: agreement math, who rebelled
  harder, stake-weighted conviction winner + tie-breaks, AI column from the
  real /models panel, and the blind rule — the /vs/{key}?fp=…&fn=… page must
  NEVER print the challenger's picks/token into HTML, canonical or JSON before
  the friend finishes.
* **Weekly reversal news headline**: computed from real `previous_rank` deltas
  (surge / drop), honest fallback to model rank inversion when the response has
  no delta field, and an honest empty card when nothing is available.
* **Map / shopping / search handoff links**: category-aware, URL-encoded,
  https-only allow-list.
* **Above-the-fold layout**: hook → `[data-court]` BEFORE the hero essay and
  streak bar on `/` and `/c/{key}`; stake bar + sound toggle in the SSR initial
  stage; CSS design tokens + `@media (max-width: 640px)` compact masthead.
* **Device features**: Web Audio gavel/stamp synthesizer + Vibration API +
  persisted sound toggle in `static/app.js`; Calendar `.ics` reminder route.
* **README evidence** near the top + fresh v2.4 screenshots in docs/screenshots.
* **Zero secret leaks** across every response.
"""

import itertools
import json
import re
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import court as C  # noqa: E402
import insights as INS  # noqa: E402
import server  # noqa: E402
import templates as T  # noqa: E402
import test_v23 as V23  # noqa: E402

DATA = ROOT / "data"
SENTINEL = V23.SENTINEL
HAVE_DATA = V23.HAVE_DATA
HAVE_EN = V23.HAVE_EN
MISSING = object()


def _rows(key):
    return json.loads((DATA / "rankings" / f"{key}.json").read_text(encoding="utf-8"))


def _info(key):
    return C.category_info_from_rankings(_rows(key), "ko")


def _bracket(key, seed, rounds=5):
    info = _info(key)
    return info, C.build_bracket(info["rows"], key, seed, rounds)


def _jury(backed=1, dissent=1, no_mention=3, no_record=1, panel=6):
    return {
        "grounded": "per_model",
        "tally": {
            "panel": panel,
            "backed": backed,
            "dissent": dissent,
            "no_mention": no_mention,
            "no_record": no_record,
            "abstain": 0,
        },
    }


# --------------------------------------------------------------------------- #
# 1. Confidence stake / 판결 베팅 + blind token
# --------------------------------------------------------------------------- #
class StakeTests(unittest.TestCase):
    def test_normalize_stakes(self):
        self.assertEqual(C.normalize_stakes(None, 5), "11111")
        self.assertEqual(C.normalize_stakes("", 5), "11111")
        self.assertEqual(C.normalize_stakes("31121", 5), "31121")
        self.assertEqual(C.normalize_stakes("222", 3), "222")
        self.assertEqual(C.normalize_stakes(31121, 5), "31121")
        for bad, rounds in [("3112", 5), ("311211", 5), ("31124", 5), ("3112a", 5), ("3 1 1", 5), ("abcde", 5), ([3, 1], 5)]:
            with self.assertRaises(C.PickError, msg=str(bad)):
                C.normalize_stakes(bad, rounds)

    def test_challenge_token_is_opaque_and_roundtrips(self):
        tok = C.encode_challenge_token("ababa", "31121")
        self.assertNotIn("ababa", tok)
        self.assertNotIn("31121", tok)
        self.assertRegex(tok, r"^[A-Za-z0-9_-]+$")
        self.assertEqual(C.decode_challenge_token(tok, 5), ("ababa", "31121"))
        self.assertEqual(C.decode_challenge_token(tok), ("ababa", "31121"))
        # default stakes are filled in
        tok2 = C.encode_challenge_token("bbaba")
        self.assertEqual(C.decode_challenge_token(tok2, 5), ("bbaba", "11111"))
        # plain legacy strings work too
        self.assertEqual(C.decode_challenge_token("ababa", 5), ("ababa", "11111"))
        self.assertEqual(C.decode_challenge_token("ababa:22222", 5), ("ababa", "22222"))
        # wrong length / garbage
        self.assertIsNone(C.decode_challenge_token(tok, 4))
        self.assertIsNone(C.decode_challenge_token("not-a-token!!"))
        self.assertIsNone(C.decode_challenge_token(""))

    def test_replay_and_grade_stake_weighted_rebellion_score(self):
        info, br = _bracket("animals-dogs", 2026)
        v1 = C.grade(br, "aaaaa", info, stakes="11111")
        v3 = C.grade(br, "aaaaa", info, stakes="31111")
        self.assertEqual(v1["stakes"], "11111")
        self.assertEqual(v3["stakes"], "31111")
        # per-round stake is kept on every rounds_detail row
        self.assertEqual([r["stake"] for r in v3["rounds_detail"]], [3, 1, 1, 1, 1])
        # AI compliance does not change with stakes
        self.assertEqual(v1["ai_compliance_pct"], v3["ai_compliance_pct"])
        self.assertEqual(v3["concordant"], 1)
        # Rebellion score = Σ stake × rank gap over upset rounds
        expected1 = sum(r["gap"] for r in v1["rounds_detail"] if r["upset"])
        expected3 = sum(r["gap"] * r["stake"] for r in v3["rounds_detail"] if r["upset"])
        self.assertEqual(v1["conviction"]["rebellion_score"], expected1)
        self.assertEqual(v3["conviction"]["rebellion_score"], expected3)
        # round 1 is the all-in upset: gap 12 × stake 3 = 36
        r1 = v3["rounds_detail"][0]
        self.assertTrue(r1["upset"])
        self.assertEqual(r1["conviction_points"], r1["gap"] * 3)
        self.assertEqual(v3["conviction"]["max_stake_upsets"], 1)
        self.assertEqual(v3["conviction"]["stake_total"], 7)
        self.assertEqual(v3["conviction"]["weighted_upset_stake"], 6)
        # levelling all stakes to 3× scales the upset part ×3
        vall = C.grade(br, "aaaaa", info, stakes="33333")
        self.assertEqual(vall["conviction"]["rebellion_score"], expected1 * 3)
        self.assertEqual(vall["conviction"]["stake_total"], 15)
        self.assertEqual(vall["conviction"]["max_stake_upsets"], 4)

    def test_share_links_encode_stakes_and_blind_token(self):
        info, br = _bracket("animals-dogs", 2026)
        rival = {"pick": "bbbbb", "by": "지민", "stakes": "12131"}
        v = C.grade(br, "aaaaa", info, by="성흥", rival=rival, stakes="31111", rival_stakes="12131")
        rp = parse_qs(urlsplit(v["share"]["receipt_path"]).query)
        self.assertEqual(rp["pick"], ["aaaaa"])
        self.assertEqual(rp["st"] , ["31111"])
        self.assertEqual(rp["vp"], ["bbbbb"])
        self.assertEqual(rp["vst"], ["12131"])
        self.assertEqual(rp["vb"], ["지민"])
        cp = parse_qs(urlsplit(v["share"]["challenge_path"]).query)
        self.assertNotIn("pick", cp)
        self.assertNotIn("aaaaa", v["share"]["challenge_path"])
        self.assertEqual(C.decode_challenge_token(cp["fp"][0], 5), ("aaaaa", "31111"))
        self.assertEqual(cp["fs"], ["31111"])
        self.assertEqual(cp["fn"], ["성흥"])
        # all-1× stakes are omitted from the URL for a clean link
        v_plain = C.grade(br, "aaaaa", info)
        cp_plain = parse_qs(urlsplit(v_plain["share"]["challenge_path"]).query)
        self.assertNotIn("fs", cp_plain)
        self.assertNotIn("st", parse_qs(urlsplit(v_plain["share"]["receipt_path"]).query))
        # duel carries each side's rebellion score
        self.assertTrue(v["duel"]["ok"])
        self.assertEqual(v["duel"]["me"]["rebellion_score"], v["conviction"]["rebellion_score"])
        self.assertIn("rebellion_score", v["duel"]["rival"])


# --------------------------------------------------------------------------- #
# 2. Three-way showdown math + reversal headline
# --------------------------------------------------------------------------- #
class ThreeWayUnitTests(unittest.TestCase):
    def test_agreement_rebeller_and_conviction_winner(self):
        info, br = _bracket("animals-dogs", 2026)
        rival = {"pick": "bbbbb", "by": "지민", "stakes": "12131"}
        tw = C.three_way(br, "aaaaa", rival, info, my_stakes="31111", jury=_jury(), lang="ko")
        self.assertTrue(tw["ok"])
        self.assertEqual(tw["rounds"], 5)
        # agreement: identical brand picked in the same round
        me_slugs = [r["picked"]["slug"] for r in tw["me"]["rounds"]]
        th_slugs = [r["picked"]["slug"] for r in tw["rival"]["rounds"]]
        expected_flags = [a == b for a, b in zip(me_slugs, th_slugs)]
        self.assertEqual(tw["agreement"]["per_round"], expected_flags)
        self.assertEqual(tw["agreement"]["same"], sum(expected_flags))
        self.assertEqual(tw["agreement"]["pct"], int(round(100.0 * sum(expected_flags) / 5)))
        # me: 4 upsets (rebelled harder) but rival wins on stake-weighted conviction
        self.assertEqual(tw["me"]["upsets"], 4)
        self.assertEqual(tw["rival"]["upsets"], 2)
        self.assertEqual(tw["rebeller"], "me")
        self.assertEqual(tw["me"]["rebellion_score"], 54)
        self.assertEqual(tw["rival"]["rebellion_score"], 66)
        self.assertEqual(tw["winner"], "rival")
        self.assertIn("지민", tw["headline"])
        self.assertIn("66", tw["headline"])
        # AI column uses the real #1 row and the panel tally
        rows = _rows("animals-dogs")["rankings"]
        top = next(r for r in rows if r["rank"] == 1)
        self.assertEqual(tw["ai"]["name"], top["name"])
        self.assertEqual(tw["ai"]["rank"], 1)
        self.assertEqual(tw["ai"]["grounded"], "per_model")
        self.assertEqual(tw["ai"]["panel"], 6)
        self.assertEqual(tw["ai"]["backed_for_me"], 1)
        self.assertEqual(tw["ai"]["silent_for_me"], 4)
        # rematch path is another blind token of MY picks
        rp = parse_qs(urlsplit(tw["rematch_path"]).query)
        self.assertEqual(C.decode_challenge_token(rp["fp"][0], 5), ("aaaaa", "31111"))

    def test_tie_breaks_identical_record_is_draw(self):
        info, br = _bracket("places-cafes", 123456)
        rival = {"pick": "ababa", "by": "지민", "stakes": "31321"}
        tw = C.three_way(br, "ababa", rival, info, my_stakes="31321", jury={"grounded": "aggregate", "tally": {}}, lang="ko")
        self.assertEqual(tw["agreement"]["same"], 5)
        self.assertEqual(tw["agreement"]["pct"], 100)
        self.assertEqual(tw["rebeller"], "draw")
        self.assertEqual(tw["winner"], "draw")
        self.assertIn("무승부", tw["headline"])
        self.assertIsNone(tw["ai"]["backed_for_me"])

    def test_malformed_rival_is_reported_not_raised(self):
        info, br = _bracket("places-cafes", 123456)
        tw = C.three_way(br, "ababa", {"pick": "zzzzz"}, info)
        self.assertFalse(tw["ok"])
        tw2 = C.three_way(br, "ababa", None, info)
        self.assertFalse(tw2["ok"])

    def test_reversal_allin_top1_grounded_headline(self):
        info, br = _bracket("animals-dogs", 2026)
        v = C.grade(br, "aaaaa", info, stakes="31111")
        rev = C.build_reversal(v, _jury(backed=1, dissent=1, no_mention=3, no_record=1))
        self.assertEqual(rev["kind"], "allin_top1")
        self.assertTrue(rev["dramatic"])
        top = v["top_entity"]
        self.assertTrue(rev["top_beaten"])
        self.assertIn(top["name"], rev["headline"])
        self.assertIn("올인", rev["headline"])
        self.assertIn("치와와", rev["headline"])
        self.assertIn("13위", rev["headline"])
        self.assertEqual(rev["silent_models"], 4)
        self.assertIn("AI 6곳 중 4곳", rev["sub"])
        self.assertEqual(rev["rebellion_score"], 54)
        self.assertTrue(any("푸들" in e for e in rev["evidence"]))
        # honest fallback without per-model jury: no fabricated "6곳 중 N곳" line
        rev_agg = C.build_reversal(v, None)
        self.assertNotIn("AI 6곳 중", rev_agg["sub"])
        self.assertIsNone(rev_agg["silent_models"])
        self.assertIn("반란 점수 54점", rev_agg["sub"])

    def test_reversal_conformist_and_upset_kinds(self):
        info, br = _bracket("places-cafes", 123456)
        # always pick the higher-ranked side (greedy) -> 0 upsets, conformist
        champ = None
        seq = []
        for i, m in enumerate(br["matchups"]):
            a, b = (m["a"], m["b"]) if i == 0 else (champ, m["challenger"])
            side = "a" if a["rank"] <= b["rank"] else "b"
            seq.append(side)
            champ = a if side == "a" else b
        ai_aligned = "".join(seq)
        v = C.grade(br, ai_aligned, info)
        self.assertEqual(v["upsets"], 0)
        self.assertEqual(v["ai_compliance_pct"], 100)
        rev = C.build_reversal(v, None)
        self.assertEqual(rev["kind"], "conformist")
        self.assertIn("AI 6곳과 같은 방향", rev["headline"])
        self.assertEqual(rev["rebellion_score"], 0)
        # 'ababa' has upsets but no 3× upset -> 'upset' kind
        v2 = C.grade(br, "ababa", info, stakes="11111")
        rev2 = C.build_reversal(v2, None)
        self.assertEqual(rev2["kind"], "upset")
        self.assertIn("반란 점수", rev2["headline"])
        # a 3× upset in a category where the overall #1 is not beaten -> 'allin_upset'
        info3, br3 = _bracket("products-health-sleep", 123456)
        v3 = C.grade(br3, "ababa", info3, stakes="31111")
        rev3 = C.build_reversal(v3, None)
        self.assertTrue(rev3["ok"])
        if rev3["allin_upsets"] and not rev3["top_beaten"]:
            self.assertEqual(rev3["kind"], "allin_upset")
            self.assertIn("올인 베팅", rev3["headline"])
        else:
            # the all-in round hit the overall #1 -> the top-1 kind instead
            self.assertIn(rev3["kind"], ("allin_top1", "upset", "conformist"))


# --------------------------------------------------------------------------- #
# 3. Weekly reversal headline (insights.py)
# --------------------------------------------------------------------------- #
class WeeklyReversalTests(unittest.TestCase):
    def test_real_fixture_surge_and_drop_exact_numbers(self):
        body = _rows("products-health-sleep")
        rows = body["rankings"]
        wr = INS.weekly_reversal(rows, week_start=body["week_start"], previous_week=body["previous_week"])
        self.assertTrue(wr["ok"])
        self.assertEqual(wr["kind"], "weekly_surge")
        self.assertFalse(wr["fallback"])
        ups = [r for r in rows if isinstance(r.get("previous_rank"), int) and r["previous_rank"] > r["rank"]]
        downs = [r for r in rows if isinstance(r.get("previous_rank"), int) and r["previous_rank"] < r["rank"]]
        best_up = max(ups, key=lambda r: r["previous_rank"] - r["rank"])
        best_down = max(downs, key=lambda r: r["rank"] - r["previous_rank"])
        self.assertEqual(wr["brand"]["name"], best_up["name"])
        self.assertEqual(wr["brand"]["slug"], best_up["slug"])
        self.assertEqual(wr["from_rank"], best_up["previous_rank"])
        self.assertEqual(wr["to_rank"], best_up["rank"])
        self.assertEqual(wr["rank_delta"], best_up["previous_rank"] - best_up["rank"])
        self.assertEqual(wr["down"]["name"], best_down["name"])
        self.assertEqual(wr["down"]["rank_delta"], best_down["previous_rank"] - best_down["rank"])
        self.assertLess(wr["down"]["rank_delta"], 0)
        self.assertEqual(wr["week_start"], "2026-12-27")
        self.assertEqual(wr["previous_week"], "2026-12-20")
        self.assertEqual(wr["rows_with_delta"], len(rows))

    def test_drop_dominant_and_new_entries(self):
        rows = [
            {"slug": "a", "name": "A", "rank": 1, "score": 50, "previous_rank": 1},
            {"slug": "b", "name": "B", "rank": 9, "score": 10, "previous_rank": 2},
            {"slug": "c", "name": "C", "rank": 4, "score": 20, "previous_rank": None},
        ]
        wr = INS.weekly_reversal(rows, week_start="2026-12-27", previous_week="2026-12-20")
        self.assertEqual(wr["kind"], "weekly_drop")
        self.assertEqual(wr["brand"]["name"], "B")
        self.assertEqual(wr["rank_delta"], -7)
        self.assertEqual(wr["from_rank"], 2)
        self.assertEqual(wr["to_rank"], 9)
        self.assertEqual(wr["new_count"], 1)
        self.assertIsNone(wr["up"])

    def test_honest_fallback_model_inversion_and_none(self):
        rows = [{"slug": f"e{i}", "name": f"E{i}", "rank": i, "score": 10 - i} for i in range(1, 6)]
        self.assertIsNone(INS.weekly_reversal(rows))
        profiles = [
            {"slug": "e1", "name": "E1", "rank": 1, "mean_rank": 1.2},
            {"slug": "e4", "name": "E4", "rank": 4, "mean_rank": 1.7, "score": 6.0},
        ]
        wr = INS.weekly_reversal(rows, profiles=profiles, week_start="2026-12-27")
        self.assertEqual(wr["kind"], "model_inversion")
        self.assertTrue(wr["fallback"])
        self.assertEqual(wr["brand"]["slug"], "e4")
        self.assertEqual(wr["aggregate_rank"], 4)
        self.assertEqual(wr["model_mean_rank"], 1.7)
        self.assertAlmostEqual(wr["gap"], 2.3, places=2)

    def test_build_insights_payload_includes_weekly_reversal(self):
        body = _rows("products-health-sleep")
        info = C.category_info_from_rankings(body, "ko")
        payload = INS.build_insights(info, [], {})
        wr = payload["weekly_reversal"]
        self.assertTrue(wr["ok"])
        self.assertEqual(wr["kind"], "weekly_surge")
        self.assertIn("rankings[].previous_rank", payload["source"]["fields"])

    def test_render_insights_weekly_news_card_and_honest_empty(self):
        body = _rows("products-health-sleep")
        info = C.category_info_from_rankings(body, "ko")
        payload = INS.build_insights(info, [], {})
        html = T.render_insights({"lang": "ko", "week": "2026-12-27", "methodology": "7.3"}, payload)
        self.assertIn('data-insight="weekly"', html)
        self.assertIn('data-kind="weekly_surge"', html)
        self.assertIn("이번 주 가장 큰 반전", html)
        self.assertIn(payload["weekly_reversal"]["brand"]["name"], html)
        self.assertIn("▲" + str(payload["weekly_reversal"]["rank_delta"]), html)
        self.assertIn("전주 " + str(payload["weekly_reversal"]["from_rank"]) + "위", html)
        self.assertIn("https://www.genrank.com/ko-kr/e/", html)
        self.assertIn("이번 주 가장 큰 하락", html)
        self.assertLess(html.index('data-insight="weekly"'), html.index('data-insight="divergence"'))
        # honest empty card when no delta / no profile exists
        empty_payload = INS.build_insights(C.category_info_from_rankings({"category": {"key": "x", "name_ko": "X"}, "week_start": "2026-12-27", "rankings": [{"slug": "a", "name": "A", "rank": 1, "score": 1}]}, "ko"), [], {})
        self.assertIsNone(empty_payload["weekly_reversal"])
        html2 = T.render_insights({"lang": "ko", "week": "2026-12-27", "methodology": "7.3"}, empty_payload)
        self.assertIn('data-insight="weekly"', html2)
        self.assertIn('data-kind="none"', html2)
        self.assertIn("지어내지 않습니다", html2)


# --------------------------------------------------------------------------- #
# 4. Map / shopping / search handoff links
# --------------------------------------------------------------------------- #
ALLOWED_HOSTS = {"map.naver.com", "search.shopping.naver.com", "search.naver.com", "www.google.com"}


class HandoffLinkTests(unittest.TestCase):
    def test_category_aware_kinds(self):
        self.assertEqual(C.handoff_kind("places-cafes"), "place")
        self.assertEqual(C.handoff_kind("places-travel-countries"), "place")
        self.assertEqual(C.handoff_kind("services-restaurant-brands"), "place")
        self.assertEqual(C.handoff_kind("products-health-sleep"), "product")
        self.assertEqual(C.handoff_kind("products-fashion-shoes"), "product")
        self.assertEqual(C.handoff_kind("software-ai-assistants"), "search")
        self.assertEqual(C.handoff_kind("content-tv-kdramas"), "search")
        self.assertEqual(C.handoff_kind("animals-dogs"), "search")

    def test_links_encoded_https_allow_listed(self):
        name = "컴포럽 프리미엄 암막 수면안대"
        h = C.handoff_links("products-health-sleep", name, "ko")
        self.assertEqual(h["kind"], "product")
        ids = [l["id"] for l in h["links"]]
        self.assertEqual(ids, ["naver_shopping", "google_search"])
        for l in h["links"]:
            u = urlsplit(l["url"])
            self.assertEqual(u.scheme, "https")
            self.assertIn(u.hostname, ALLOWED_HOSTS)
            self.assertNotIn(name, l["url"])
            self.assertNotIn(" ", l["url"])
            self.assertIn(quote_plus_enc(name), l["url"])

        hp = C.handoff_links("places-cafes", "태극당", "ko")
        self.assertEqual(hp["kind"], "place")
        self.assertEqual([l["id"] for l in hp["links"]], ["naver_map", "google_maps"])
        self.assertTrue(hp["links"][0]["url"].startswith("https://map.naver.com/p/search/"))
        self.assertTrue(hp["links"][1]["url"].startswith("https://www.google.com/maps/search/?api=1&query="))
        for l in hp["links"]:
            self.assertIn(quote_plus_enc("태극당"), l["url"])

        he = C.handoff_links("products-health-sleep", "Sleep Mask", "en")
        self.assertEqual([l["id"] for l in he["links"]], ["google_shopping", "google_search"])
        for l in he["links"]:
            self.assertEqual(urlsplit(l["url"]).scheme, "https")
            self.assertIn("Sleep+Mask", l["url"])

        hs = C.handoff_links("software-ai-assistants", "ChatGPT", "ko")
        self.assertEqual(hs["kind"], "search")
        self.assertEqual([l["id"] for l in hs["links"]], ["naver_search", "google_search"])
        for l in hs["links"]:
            self.assertIn(urlsplit(l["url"]).hostname, ALLOWED_HOSTS)

    def test_handoff_rendered_next_to_genrank_source_on_receipt(self):
        info, br = _bracket("places-cafes", 123456)
        v = C.grade(br, "ababa", info)
        v["reversal"] = C.build_reversal(v, None)
        v["handoff"] = C.handoff_links("places-cafes", v["champion"]["name"], "ko")
        html = T.render_receipt(v)
        i_src = html.index("출처: GenRank.com")
        i_hand = html.index('class="r-handoff"')
        self.assertGreater(i_hand, i_src, "handoff links must sit right next to the GenRank source line")
        self.assertIn('data-handoff="place"', html)
        self.assertIn("네이버 지도에서 찾기", html)
        self.assertIn("https://map.naver.com/p/search/" + quote_plus_enc(v["champion"]["name"]), html)
        self.assertIn("https://www.google.com/maps/search/?api=1&amp;query=" + quote_plus_enc(v["champion"]["name"]), html)
        actions = T.render_receipt_actions(v)
        self.assertIn('data-handoff="place"', actions)
        self.assertIn("data-action=\"ics\"", actions)
        self.assertIn("/api/reminder.ics?", actions)


def quote_plus_enc(s: str) -> str:
    from urllib.parse import quote_plus

    return quote_plus(s)


# --------------------------------------------------------------------------- #
# 5. HTTP tests against the real server (fixture-backed fake transport)
# --------------------------------------------------------------------------- #
class V24HttpTests(V23.AppHarness):
    def test_health_reports_version_240(self):
        st, d, _ = self.jget("/api/health?lang=ko")
        self.assertEqual(st, 200)
        self.assertEqual(d["version"], "2.4.0")

    def test_home_above_the_fold_ordering(self):
        st, html = self.text("/")
        self.assertEqual(st, 200)
        i_hook = html.index('data-hero-hook')
        i_court = html.index('data-court')
        i_hero = html.index('class="hero-intro hero-below"')
        i_streak = html.index('data-streak')
        i_disc = html.index('id="discovery"')
        i_show = html.index('id="sample-showdown"')
        i_sample = html.index('id="sample-receipt"')
        self.assertLess(i_hook, i_court, "hook must sit above the court")
        self.assertLess(i_court, i_hero, "the hero essay must come AFTER the live court")
        self.assertLess(i_court, i_streak, "the streak bar must come AFTER the live court")
        self.assertLess(i_hero, i_disc)
        self.assertLess(i_disc, i_show)
        self.assertLess(i_show, i_sample)
        # the long hero-when line exists but only inside the below-court block
        self.assertIn('class="hero-when" data-hero-when', html)
        self.assertGreater(html.index('class="hero-when"'), i_court)
        # one-line compact hook copy
        self.assertIn("순위 없이 고르면 AI 6곳 순위가 영수증으로 나옵니다", html)
        # SSR initial stage carries the stake bar + sound toggle + blind stage
        self.assertIn("data-sound-toggle", html)
        self.assertIn("소리 켜짐", html)
        self.assertIn('data-stake-bar', html)
        for n, label in [("1", "1×"), ("2", "2×"), ("3", "3×")]:
            self.assertIn(f'data-stake="{n}"', html)
        for word in ("보통", "확신", "올인"):
            self.assertIn(word, html)
        self.assertLess(html.index("data-sound-toggle"), html.index("data-stage"))
        self.assertLess(html.index("data-stake-bar"), html.index("data-pips"))
        # active court stays blind: no ranks/scores/jury inside [data-court] before finishing
        court_start = html.index('id="court"')
        court_end = html.index("</section>", court_start)
        court_html = html[court_start:court_end]
        for forbidden in ("data-jury", "data-receipt", "data-reversal", "data-threeway"):
            self.assertNotIn(forbidden, court_html, forbidden)

    def test_category_page_court_before_editorial(self):
        st, html = self.text("/c/places-cafes?seed=508224")
        self.assertEqual(st, 200)
        i_court = html.index('data-court')
        self.assertLess(i_court, html.index('data-streak'))
        self.assertLess(i_court, html.index('id="discovery"'))
        self.assertLess(html.index('id="discovery"'), html.index('id="sample-showdown"'))
        self.assertNotIn('class="hero-intro', html[:i_court])
        self.assertIn('data-stake-bar', html)
        self.assertIn("data-sound-toggle", html)

    def test_home_weekly_reversal_news_card_and_sample_showdown(self):
        st, html = self.text("/")
        self.assertEqual(st, 200)
        self.assertIn('data-insight="weekly"', html)
        self.assertIn("이번 주 가장 큰 반전", html)
        body = _rows(self.active_key())
        rows = body["rankings"]
        best_up = max(
            (r for r in rows if isinstance(r.get("previous_rank"), int) and r["previous_rank"] > r["rank"]),
            key=lambda r: r["previous_rank"] - r["rank"],
        )
        self.assertIn(best_up["name"], html)
        self.assertIn(f"전주 {best_up['previous_rank']}위 → 이번 주 {best_up['rank']}위", html)
        self.assertIn(f"▲{best_up['previous_rank'] - best_up['rank']}", html)
        # the 3 existing discovery cards stay intact below
        for needle in ("01 · AI 의견 분열 지수", "02 · 숨은 복병 · 과소평가 지수", "03 · AI 쏠림도 · TOP 3 독점률"):
            self.assertIn(needle, html)
        self.assertLess(html.index('data-insight="weekly"'), html.index("01 · AI 의견 분열 지수"))
        # sample 3-way showdown card + sample receipt both carry the 3-way court
        self.assertIn('id="sample-showdown"', html)
        self.assertIn("3자 역전 법정 · 도전자 대결 · 샘플 (실제 데이터)", html)
        self.assertIn("나 vs 친구 vs AI 6곳 — 법봉은 누구에게?", html)
        self.assertIn("data-threeway", html)
        self.assertEqual(html.count("data-threeway"), 2)  # sample card + sample receipt
        self.assertIn('data-winner="', html)
        self.assertIn("라운드별 일치율", html)
        self.assertIn("확신 베팅 반란 점수", html)
        self.assertIn("같은 대진표로 재대결 도전장 보내기", html)
        # sample receipt has a reversal headline + handoff links
        self.assertGreaterEqual(html.count("data-reversal"), 1)
        self.assertIn("data-handoff=", html)

    def test_api_insights_returns_weekly_reversal(self):
        st, d, _ = self.jget("/api/insights?category=products-health-sleep&lang=ko")
        self.assertEqual(st, 200)
        wr = d["insights"]["weekly_reversal"]
        self.assertTrue(wr["ok"])
        self.assertIn(wr["kind"], ("weekly_surge", "weekly_drop"))
        self.assertIsInstance(wr["rank_delta"], int)
        self.assertEqual(wr["week_start"], "2026-12-27")
        self.assertEqual(wr["previous_week"], "2026-12-20")
        self.assertIn("rankings[].previous_rank", d["insights"]["source"]["fields"])

    def test_vs_blind_challenge_never_leaks_challenger_picks(self):
        seed = 123456
        picks, stakes = "ababa", "31121"
        tok = C.encode_challenge_token(picks, stakes)
        st, html = self.text(f"/vs/places-cafes?seed={seed}&fp={tok}&fn=" + quote("지민"))
        self.assertEqual(st, 200)
        # blind card + attrs
        self.assertIn('data-blind-challenge="1"', html)
        self.assertIn('data-blind-name="지민"', html)
        self.assertIn("data-blind-card", html)
        self.assertIn("블라인드 도전장이 도착했습니다 · 선택 비공개", html)
        self.assertIn("지민", html)
        self.assertIn("3자 역전 법정", html)
        self.assertIn("AI 6곳", html)
        # the challenger's record must NOT be anywhere in the HTML
        self.assertNotIn("fp=", html)
        self.assertNotIn(tok, html)
        self.assertNotIn(picks, html)
        self.assertNotIn(stakes, html)
        self.assertNotIn("data-rival", html)
        self.assertNotIn("pick=", html)
        # canonical / og:url / lang switch stay blind-safe
        self.assertIn(f'rel="canonical" href="http://test.local/vs/places-cafes?seed={seed}"', html)
        self.assertIn(f'content="http://test.local/vs/places-cafes?seed={seed}"', html)
        # and the bracket API itself carries no challenger data
        st2, d, _ = self.jget(f"/api/bracket?category=places-cafes&seed={seed}&rounds=5")
        self.assertEqual(st2, 200)
        raw = json.dumps(d, ensure_ascii=False)
        self.assertNotIn(tok, raw)
        self.assertNotIn("rival", raw)
        self.assertNotIn("ababa", raw)
        self.assertNotIn("rank", d["bracket"]["matchups"][0]["a"])
        self.assertNotIn("score", d["bracket"]["matchups"][0]["a"])
        self.assertNotIn("rank", d["bracket"]["matchups"][0]["b"])
        for m in d["bracket"]["matchups"][1:]:
            self.assertNotIn("rank", m["challenger"])
            self.assertNotIn("score", m["challenger"])

    def test_vs_legacy_and_invite_still_work(self):
        st, html = self.text("/vs/places-cafes?seed=777")
        self.assertEqual(st, 200)
        self.assertNotIn("data-blind-challenge", html)
        self.assertNotIn("data-rival", html)
        self.assertIn("같은 대진표 도전", html)
        st, html = self.text("/vs/places-cafes?seed=123456&pick=ababa&by=" + quote("김성흥"))
        self.assertEqual(st, 200)
        self.assertIn("data-rival=", html)
        self.assertIn("김성흥", html)

    def test_api_verdict_with_stakes_and_three_way_showdown(self):
        payload = {
            "category": "places-cafes",
            "seed": 123456,
            "rounds": 5,
            "picks": "aabaa",
            "stakes": "31111",
            "by": "성흥",
            "rival": {"pick": "bbaba", "by": "지민", "stakes": "12131"},
        }
        st, d, _ = self.jget("/api/verdict", method="POST", data=payload)
        self.assertEqual(st, 200)
        v = d["verdict"]
        self.assertEqual(v["stakes"], "31111")
        info, br = _bracket("places-cafes", 123456)
        self.assertEqual(v["conviction"]["stake_total"], 7)
        self.assertEqual(v["conviction"]["rebellion_score"], sum(r["gap"] * r["stake"] for r in v["rounds_detail"] if r["upset"]))
        # reversal headline
        rev = v["reversal"]
        self.assertTrue(rev["ok"])
        self.assertTrue(rev["headline"])
        self.assertEqual(rev["rebellion_score"], v["conviction"]["rebellion_score"])
        # 3-way showdown
        tw = v["threeway"]
        self.assertTrue(tw["ok"])
        self.assertEqual(tw["by"], "지민")
        self.assertEqual(tw["rounds"], 5)
        self.assertEqual(tw["me"]["rebellion_score"], v["conviction"]["rebellion_score"])
        self.assertEqual(tw["me"]["ai_compliance_pct"], v["ai_compliance_pct"])
        self.assertEqual(tw["agreement"]["same"], sum(1 for a, b in zip(tw["me"]["rounds"], tw["rival"]["rounds"]) if a["picked"]["slug"] == b["picked"]["slug"]))
        mo = (tw["me"]["rebellion_score"], tw["me"]["upsets"], tw["me"]["weighted_upset_stake"])
        ro = (tw["rival"]["rebellion_score"], tw["rival"]["upsets"], tw["rival"]["weighted_upset_stake"])
        expected_winner = "me" if mo > ro else ("rival" if ro > mo else ("draw" if tw["me"]["champion"]["slug"] == tw["rival"]["champion"]["slug"] else ("me" if tw["me"]["champion"]["rank"] < tw["rival"]["champion"]["rank"] else "rival")))
        self.assertEqual(tw["winner"], expected_winner)
        # champion of aabaa is 메가커피 (rank 3, inside the synthetic top-5 overview) -> per-model AI column
        self.assertEqual(tw["ai"]["grounded"], "per_model")
        self.assertEqual(tw["ai"]["panel"], 6)
        self.assertIsNotNone(tw["ai"]["backed_for_me"])
        self.assertEqual(tw["ai"]["name"], v["top_entity"]["name"])
        # handoff links on the verdict + receipt HTML
        self.assertEqual(v["handoff"]["kind"], "place")
        self.assertIn("https://map.naver.com/p/search/", v["handoff"]["links"][0]["url"])
        rh = d["receipt_html"]
        self.assertIn("data-threeway", rh)
        self.assertIn("나 vs 친구 vs AI 6곳", rh)
        self.assertIn("지민", rh)
        self.assertIn("data-reversal", rh)
        self.assertIn('data-handoff="place"', rh)
        self.assertIn("3자 역전 법정 · 도전자 대결", rh)
        self.assertIn("라운드별 일치율", rh)
        self.assertIn("확신 베팅 반란 점수", rh)
        self.assertIn("같은 대진표로 재대결 도전장 보내기", rh)
        # the rematch link is a blind token of MY picks
        rem = parse_qs(urlsplit(tw["rematch_path"]).query)
        self.assertEqual(C.decode_challenge_token(rem["fp"][0], 5), ("aabaa", "31111"))
        self.assertNotIn("aabaa", tw["rematch_path"])
        # next actions: blind challenge base (token, no plaintext picks), handoff + ics
        ah = d["actions_html"]
        self.assertIn(f'data-challenge-base="/vs/places-cafes?seed=123456&amp;fp={C.encode_challenge_token("aabaa", "31111")}&amp;fs=31111"', ah)
        self.assertNotIn("/vs/places-cafes?seed=123456&amp;pick=", ah)
        self.assertIn("data-action=\"ics\"", ah)
        self.assertIn("/api/reminder.ics?", ah)
        self.assertIn("next-handoff", ah)

    def test_api_verdict_rejects_bad_stakes(self):
        st, err, _ = self.jget(
            "/api/verdict",
            method="POST",
            data={"category": "places-cafes", "seed": 123456, "rounds": 5, "picks": "ababa", "stakes": "99999"},
        )
        self.assertEqual(st, 400)
        self.assertFalse(err["ok"])
        st, err, _ = self.jget(
            "/api/verdict",
            method="POST",
            data={"category": "places-cafes", "seed": 123456, "rounds": 5, "picks": "ababa", "stakes": "311"},
        )
        self.assertEqual(st, 400)

    def test_receipt_ssr_with_stakes_three_way_and_ics(self):
        tok_url = f"/r/places-cafes?seed=123456&pick=aabaa&st=31111&by={quote('성흥')}&vp=bbaba&vb={quote('지민')}&vst=12131"
        st, html = self.text(tok_url)
        self.assertEqual(st, 200)
        for needle in [
            "판결 영수증",
            "data-threeway",
            "나 vs 친구 vs AI 6곳",
            "지민",
            "성흥",
            "data-reversal",
            'data-handoff="place"',
            "네이버 지도에서 찾기",
            "확신 베팅 합계",
            "data-stake=\"3\"",
            "반란 점수",
            "출처: GenRank.com",
        ]:
            self.assertIn(needle, html, needle)
        # invalid stakes in the receipt URL -> 400 invalid receipt page
        st, html = self.text("/r/places-cafes?seed=123456&pick=aabaa&st=99999")
        self.assertEqual(st, 400)
        self.assertIn("영수증 주소가 올바르지 않습니다", html)

    def test_reminder_ics_route(self):
        r = urllib.request.Request(
            self.base + "/api/reminder.ics?cat=places-cafes&name=" + quote("태극당") + "&lang=ko",
            headers={"Accept-Language": "ko-KR"},
        )
        with urllib.request.urlopen(r, timeout=20) as resp:
            self.assertEqual(resp.status, 200)
            self.assertTrue(resp.headers.get("Content-Type", "").startswith("text/calendar"))
            self.assertIn("attachment", resp.headers.get("Content-Disposition", ""))
            body = resp.read().decode("utf-8")
        self.assertIn("BEGIN:VCALENDAR", body)
        self.assertIn("BEGIN:VEVENT", body)
        self.assertIn("END:VEVENT", body)
        self.assertIn("SUMMARY:블라인드 결정장애 재판소", body)
        self.assertIn("DTSTART:", body)
        self.assertIn("GenRank.com", body)
        self.assertIn("URL:http://test.local/c/places-cafes", body)
        self.assertTrue(body.strip().endswith("END:VCALENDAR"))
        # CRLF injection via the name parameter is sanitized (no forged iCalendar line)
        r2 = urllib.request.Request(self.base + "/api/reminder.ics?cat=places-cafes&name=" + quote("a\r\nB"))
        with urllib.request.urlopen(r2, timeout=20) as resp2:
            b2 = resp2.read().decode("utf-8")
        self.assertNotIn("\r\nB:", b2)
        self.assertNotIn("\r\nB\r\n", b2)
        self.assertNotIn("a\r\nB", b2)
        self.assertIn("last #1: aB", b2)

    def test_readme_v24_evidence_and_screenshots(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        head = "\n".join(readme.splitlines()[:230])
        # design tokens + mobile spec near the top
        for token in ("--paper: #F6F2EA", "--ink: #171614", "--stamp: #C83E2B", "--forest: #1E3A2F", "@media (max-width: 640px)", "390×844"):
            self.assertIn(token, head, token)
        # 6 API v2 endpoints + verbatim ETag/new-week cache snippet
        for path in (
            "GET /categories?language=",
            "GET /categories/{key}/rankings?language=",
            "GET /entities/{slug}/overview?language=",
            "GET /questions/{slug}/results?language=",
            "GET /runs?language=",
            "GET /models?language=",
        ):
            self.assertIn(path, head, path)
        for snippet in ("If-None-Match", "expected_week", "cached_week != expected_week", "def _request(", "last_stale"):
            self.assertIn(snippet, head, snippet)
        # SSR routes + per-page meta evidence + empty-state proof
        for route in ("/c/{key}", "/e/{slug}", "/q/{slug}", "/vs/{key}", "/r/{key}"):
            self.assertIn(route, head, route)
        for meta in ("<title>", 'name="description"', 'property="og:image"'):
            self.assertIn(meta, head, meta)
        self.assertIn("empty_state()", head)
        self.assertIn("data-reload", head)
        # originality summary
        self.assertIn("3자 역전 법정", head)
        self.assertIn("나 vs 친구 vs AI 6곳", head)
        # docs screenshots: 6 fresh v2.4 JPEGs < 200KB each
        docs = ROOT / "docs" / "screenshots"
        wanted = [
            "v24-home-mobile-above-fold.jpg",
            "v24-home-desktop-duel.jpg",
            "v24-3way-verdict-desktop.jpg",
            "v24-3way-verdict-mobile.jpg",
            "v24-weekly-reversal-desktop.jpg",
            "v24-dogs-mobile-real-photos.jpg",
        ]
        for name in wanted:
            p = docs / name
            self.assertTrue(p.exists(), f"missing docs/screenshots/{name}")
            self.assertLess(p.stat().st_size, 200 * 1024, f"{name} is {p.stat().st_size} bytes")
            self.assertIn(f"docs/screenshots/{name}", readme, name)

    def test_english_home_v24_copy_without_korean_leak(self):
        st, html = self.text("/?lang=en", headers={"Accept-Language": "en-US,en;q=0.9"})
        self.assertEqual(st, 200)
        for needle in [
            "Pick blind — the 6-AI leaderboard prints on your receipt",
            "Confidence stake",
            "Sound on",
            "All-in",
            'data-insight="weekly"',
            "MODEL RANK INVERSION",
            "3-WAY REVERSAL COURT · CHALLENGER DUEL",
            "You vs a friend vs 6 AI panels — who takes the gavel?",
            "Round agreement",
            "Stake-weighted conviction score",
            'data-handoff-provider="google_',
            "Download .ics reminder",
            "data-handoff=",
        ]:
            self.assertIn(needle, html, needle)
        for ko in ["오늘의 법정", "출처: GenRank.com", "다음에 바로 할 일", "이 법정만의 발견", "판결 베팅", "소리 켜짐", "확신 베팅"]:
            self.assertNotIn(ko, html, ko)

    def test_app_js_sound_audio_vibration_and_blind_decode(self):
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        for needle in [
            "SOUND_KEY = 'blindcourt.sound.v1'",
            "window.AudioContext || window.webkitAudioContext",
            "createOscillator",
            "createBufferSource",
            "navigator.vibrate",
            "data-sound-toggle",
            "data-stake-bar",
            "data-stake",
            "decodeChallengeToken",
            "stakes: state.stakes.join('')",
            "dataset.blindChallenge",
            "dataset.blindName",
            "sfx.gavel()",
            "sfx.stamp()",
        ]:
            self.assertIn(needle, js, needle)
        # sound is created lazily from a user gesture (off-safe, no autoplay warnings)
        self.assertIn("['pointerdown', 'touchstart', 'keydown']", js)

    def test_css_v24_compact_mobile_and_tokens(self):
        css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
        for needle in [
            "--paper: #F6F2EA",
            "--receipt: #FFFEFA",
            "--ink: #171614",
            "--rule: #CFC7B8",
            "--stamp: #C83E2B",
            "--forest: #1E3A2F",
            "@media (max-width: 640px)",
            ".mast-meta { display: none; }",
            ".mast-main { flex-wrap: nowrap;",
            ".court-hook",
            ".stake-bar",
            ".sound-toggle",
            ".reversal",
            ".threeway",
            ".discover-news",
            ".r-handoff",
        ]:
            self.assertIn(needle, css, needle)

    def test_zz_no_key_leak_v24(self):
        for raw in self.bodies:
            self.assertNotIn(SENTINEL.encode("utf-8"), raw)
            self.assertNotIn(b"Bearer ", raw)
            self.assertNotIn(b"grk_", raw)
        for h in self.headers_seen:
            for v in h.values():
                self.assertNotIn(SENTINEL, v)
        for c in self.transport.calls:
            self.assertNotIn(SENTINEL, c["url"])
            if c["headers"].get("authorization"):
                self.assertEqual(c["headers"]["authorization"], "Bearer " + SENTINEL)


if __name__ == "__main__":
    unittest.main()
