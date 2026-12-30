"""Unit tests for court.py — bracket determinism, grading math, verdict copy, share links."""

import json
import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import court as C  # noqa: E402

RANKING_FILES = sorted((ROOT / "data" / "rankings").glob("*.json"))
HAVE_DATA = bool(RANKING_FILES)


def load_info(key="places-cafes"):
    path = ROOT / "data" / "rankings" / f"{key}.json"
    if not path.exists():
        raise unittest.SkipTest("data/rankings 샘플이 없어 건너뜁니다 (README의 로컬 샘플 데이터 안내 참고)")
    body = json.loads(path.read_text(encoding="utf-8"))
    return C.category_info_from_rankings(body)


def ai_aligned_picks(bracket):
    """Pick the higher-ranked (lower rank number) side every round."""
    picks = []
    champion = None
    for idx, m in enumerate(bracket["matchups"]):
        a, b = (m["a"], m["b"]) if idx == 0 else (champion, m["challenger"])
        side = "a" if a["rank"] <= b["rank"] else "b"
        picks.append(side)
        champion = a if side == "a" else b
    return "".join(picks)


def anti_ai_picks(bracket):
    picks = []
    champion = None
    for idx, m in enumerate(bracket["matchups"]):
        a, b = (m["a"], m["b"]) if idx == 0 else (champion, m["challenger"])
        side = "b" if a["rank"] <= b["rank"] else "a"
        picks.append(side)
        champion = a if side == "a" else b
    return "".join(picks)


@unittest.skipUnless(HAVE_DATA, "data/rankings 샘플 없음")
class BracketTests(unittest.TestCase):
    def setUp(self):
        self.info = load_info("places-cafes")
        self.rows = self.info["rows"]

    def test_bracket_is_deterministic(self):
        b1 = C.build_bracket(self.rows, "places-cafes", 424242, 5)
        b2 = C.build_bracket(self.rows, "places-cafes", 424242, 5)
        self.assertEqual([p["slug"] for p in b1["players"]], [p["slug"] for p in b2["players"]])
        self.assertEqual(
            json.dumps(C.public_bracket(b1, self.info), ensure_ascii=False),
            json.dumps(C.public_bracket(b2, self.info), ensure_ascii=False),
        )

    def test_different_seeds_change_matchups(self):
        seen = set()
        for seed in range(1, 25):
            b = C.build_bracket(self.rows, "places-cafes", seed, 5)
            seen.add(tuple(p["slug"] for p in b["players"]))
        self.assertGreater(len(seen), 12)

    def test_different_category_same_seed_differs(self):
        other = load_info("content-tv-kdramas")
        a = C.build_bracket(self.rows, "places-cafes", 777, 5)
        b = C.build_bracket(other["rows"], "content-tv-kdramas", 777, 5)
        self.assertNotEqual([p["slug"] for p in a["players"]], [p["slug"] for p in b["players"]])

    def test_rounds_4_5_6_shapes_and_tier_mix(self):
        for rounds in (4, 5, 6):
            for seed in (11, 2026, 99999):
                b = C.build_bracket(self.rows, "places-cafes", seed, rounds)
                self.assertEqual(b["rounds"], rounds)
                self.assertEqual(len(b["players"]), rounds + 1)
                self.assertEqual(len(b["matchups"]), rounds)
                slugs = [p["slug"] for p in b["players"]]
                self.assertEqual(len(slugs), len(set(slugs)), "players must be distinct")
                ranks = [p["rank"] for p in b["players"]]
                self.assertTrue(all(1 <= r <= 20 for r in ranks))
                top = [r for r in ranks if r <= 3]
                mid = [r for r in ranks if 4 <= r <= 10]
                dark = [r for r in ranks if r >= 11]
                self.assertEqual(len(top), 2)
                self.assertEqual(len(mid), 2)
                self.assertEqual(len(dark), rounds + 1 - 4)
                # first matchup carries two players, later rounds one challenger
                self.assertIn("a", b["matchups"][0])
                self.assertIn("b", b["matchups"][0])
                for m in b["matchups"][1:]:
                    self.assertIn("challenger", m)
                    self.assertNotIn("a", m)

    def test_rounds_shrink_when_pool_is_small(self):
        small = self.rows[:5]
        b = C.build_bracket(small, "places-cafes", 1, 6)
        self.assertEqual(b["rounds"], 4)
        self.assertEqual(len(b["players"]), 5)

    def test_too_small_pool_raises(self):
        with self.assertRaises(C.BracketError):
            C.build_bracket(self.rows[:4], "places-cafes", 1, 5)

    def test_public_bracket_never_exposes_ranks_or_scores(self):
        b = C.build_bracket(self.rows, "places-cafes", 31337, 5)
        pub = C.public_bracket(b, self.info)
        blob = json.dumps(pub, ensure_ascii=False)
        for forbidden in ('"rank"', '"score"', '"previous_rank"', '"players"'):
            self.assertNotIn(forbidden, blob)
        allowed = {"id", "slug", "name", "entity_path", "genrank_url", "img"}
        for m in pub["matchups"]:
            ents = [m["a"], m["b"]] if "a" in m else [m["challenger"]]
            for e in ents:
                self.assertEqual(set(e.keys()), allowed)
                self.assertEqual(e["genrank_url"], C.genrank_entity_url(e["slug"]))
                self.assertTrue(e["genrank_url"].startswith("https://www.genrank.com/ko-kr/e/"))
                self.assertEqual(e["entity_path"], C.local_entity_path(e["slug"]))
                # image payload is blind-safe: only neutral visual fields, no rank/score keys
                img = e["img"]
                self.assertEqual(set(img.keys()), {"src", "art", "fit", "credit", "w", "h"})
                self.assertEqual(img["fit"], "contain")
                self.assertTrue(img["src"].startswith("/api/card-art.svg?"))
                self.assertTrue(img["art"].startswith("/api/card-art.svg?"))
                self.assertNotIn("rank", img["src"].lower())
                self.assertNotIn("score", img["src"].lower())
        self.assertEqual(pub["attribution"], "출처: GenRank.com")
        self.assertEqual(pub["category"]["genrank_url"], "https://www.genrank.com/ko-kr/c/places-cafes")

    def test_every_seed_has_two_top_and_a_dark_horse(self):
        for seed in range(100, 130):
            b = C.build_bracket(self.rows, "places-cafes", seed, 5)
            ranks = [p["rank"] for p in b["players"]]
            self.assertTrue(any(r <= 3 for r in ranks))
            self.assertTrue(any(r >= 11 for r in ranks))


@unittest.skipUnless(HAVE_DATA, "data/rankings 샘플 없음")
class GradingTests(unittest.TestCase):
    def setUp(self):
        self.info = load_info("places-cafes")
        self.bracket = C.build_bracket(self.info["rows"], "places-cafes", 123456, 5)

    def test_ai_aligned_picks_score_100(self):
        picks = ai_aligned_picks(self.bracket)
        v = C.grade(self.bracket, picks, self.info)
        self.assertEqual(v["ai_compliance_pct"], 100)
        self.assertEqual(v["upsets"], 0)
        self.assertEqual(v["concordant"], 5)
        self.assertEqual(v["verdict"]["title"], "알고리즘과 한몸")
        self.assertEqual(v["verdict"]["stamp"], "순응자")
        self.assertIsNone(v["biggest_upset"])
        self.assertEqual(v["champion"]["rank"], 1, "AI-aligned gauntlet should end on the #1 brand")
        self.assertEqual(v["champion"]["slug"], self.info["rows"][0]["slug"])

    def test_anti_ai_picks_score_0(self):
        picks = anti_ai_picks(self.bracket)
        v = C.grade(self.bracket, picks, self.info)
        self.assertEqual(v["ai_compliance_pct"], 0)
        self.assertEqual(v["upsets"], 5)
        self.assertEqual(v["verdict"]["title"], "역대급 반란군")
        self.assertIsNotNone(v["biggest_upset"])
        self.assertGreater(v["champion"]["rank"], 1)

    def test_grading_math_matches_replay(self):
        picks = "ababa"
        detail, champion = C.replay(self.bracket, picks)
        v = C.grade(self.bracket, picks, self.info)
        concordant = sum(1 for r in detail if r["concordant"])
        self.assertEqual(v["concordant"], concordant)
        self.assertEqual(v["upsets"], 5 - concordant)
        self.assertEqual(v["ai_compliance_pct"], int(round(100.0 * concordant / 5)))
        self.assertEqual(v["champion"]["slug"], champion["slug"])
        self.assertEqual(len(v["rounds_detail"]), 5)
        for row, d in zip(v["rounds_detail"], detail):
            self.assertEqual(row["picked"]["slug"], d["picked"]["slug"])
            self.assertEqual(row["other"]["slug"], d["other"]["slug"])
            self.assertEqual(row["gap"], abs(d["picked"]["rank"] - d["other"]["rank"]))
            self.assertEqual(row["concordant"], d["concordant"])
            self.assertEqual(row["upset"], not d["concordant"])
            # the AI pick is always the better (lower) rank of the two
            self.assertEqual(row["ai_pick_slug"], d["a"]["slug"] if d["a"]["rank"] <= d["b"]["rank"] else d["b"]["slug"])

    def test_champion_numbers_come_from_real_rows(self):
        raw = {r["slug"]: r for r in self.info["rows"]}
        v = C.grade(self.bracket, "babab", self.info)
        ch = v["champion"]
        src = raw[ch["slug"]]
        self.assertEqual(ch["rank"], src["rank"])
        self.assertEqual(ch["score"], round(float(src["score"]), 1))
        self.assertEqual(ch["previous_rank"], src["previous_rank"])
        expected_delta = src["previous_rank"] - src["rank"]
        self.assertEqual(ch["movement"]["delta"], expected_delta)
        if expected_delta > 0:
            self.assertEqual(ch["movement"]["direction"], "up")
        elif expected_delta < 0:
            self.assertEqual(ch["movement"]["direction"], "down")
        else:
            self.assertEqual(ch["movement"]["direction"], "same")

    def test_verdict_tier_boundaries(self):
        cases = {100: "algo_twin", 99: "algo_twin", 80: "algo_honor", 70: "algo_honor", 69: "balanced", 50: "balanced",
                 49: "contrarian", 30: "contrarian", 29: "hidden_master", 10: "hidden_master", 9: "rebel", 0: "rebel"}
        for pct, expected in cases.items():
            self.assertEqual(C.tier_for(pct)["id"], expected, pct)

    def test_all_tiers_reachable_in_a_five_round_bracket(self):
        titles = set()
        for picks in ("aaaaa", "bbbbb", "ababa", "babab", "aabba", "bbaaa", "aaabb", "abbba", "baaab", "abbbb"):
            v = C.grade(self.bracket, picks, self.info)
            titles.add(v["verdict"]["title"])
        self.assertGreaterEqual(len(titles), 3)

    def test_comment_mentions_real_champion_and_numbers(self):
        v = C.grade(self.bracket, "ababb", self.info)
        c = v["verdict"]["comment"]
        self.assertIn(v["champion"]["name"], c)
        self.assertIn(f"GenRank {v['champion']['rank']}위", c)
        self.assertIn("출처: GenRank.com", v["source"]["attribution"])
        self.assertTrue(v["verdict"]["footnote"])

    def test_verdict_source_urls(self):
        v = C.grade(self.bracket, "ababa", self.info, by="김성흥")
        self.assertEqual(v["source"]["category_url"], "https://www.genrank.com/ko-kr/c/places-cafes")
        self.assertEqual(v["champion"]["genrank_url"], C.genrank_entity_url(v["champion"]["slug"]))
        self.assertTrue(v["champion"]["genrank_url"].startswith("https://www.genrank.com/ko-kr/e/"))
        for r in v["rounds_detail"]:
            for side in ("picked", "other"):
                self.assertTrue(r[side]["genrank_url"].startswith("https://www.genrank.com/ko-kr/e/"))
                self.assertTrue(r[side]["entity_path"].startswith("/e/"))
        self.assertIn("2026-12-27", v["source"]["week_label"])
        self.assertEqual(v["source"]["methodology_version"], "7.3")
        self.assertEqual(v["category"]["week_start"], "2026-12-27")
        self.assertEqual(v["category"]["previous_week"], "2026-12-20")
        self.assertEqual(v["by"], "김성흥")

    def test_share_links_round_trip(self):
        v = C.grade(self.bracket, "ababa", self.info, by="김성흥")
        parts = urlsplit(v["share"]["receipt_path"])
        self.assertEqual(parts.path, "/r/places-cafes")
        q = parse_qs(parts.query)
        self.assertEqual(q["seed"], ["123456"])
        self.assertEqual(q["pick"], ["ababa"])
        self.assertEqual(q["by"], ["김성흥"])
        ch = urlsplit(v["share"]["challenge_path"])
        self.assertEqual(ch.path, "/vs/places-cafes")
        qc = parse_qs(ch.query)
        self.assertEqual(qc["seed"], ["123456"])
        # v2.4: the challenge link is blind — picks travel as an opaque token in ?fp=
        self.assertNotIn("pick", qc)
        self.assertNotIn("ababa", ch.query)
        self.assertEqual(qc["fp"], [C.encode_challenge_token("ababa", "11111")])
        self.assertEqual(C.decode_challenge_token(qc["fp"][0], 5), ("ababa", "11111"))
        self.assertEqual(qc["fn"], ["김성흥"])
        nb = urlsplit(v["share"]["new_bracket_path"])
        self.assertEqual(nb.path, "/vs/places-cafes")
        self.assertNotEqual(parse_qs(nb.query)["seed"], ["123456"])

    def test_share_links_include_rounds_when_not_default(self):
        b6 = C.build_bracket(self.info["rows"], "places-cafes", 55, 6)
        v = C.grade(b6, "ababab", self.info)
        qc = parse_qs(urlsplit(v["share"]["challenge_path"]).query)
        self.assertEqual(qc["rounds"], ["6"])
        self.assertEqual(qc["fp"], [C.encode_challenge_token("ababab", "111111")])
        self.assertEqual(C.decode_challenge_token(qc["fp"][0], 6), ("ababab", "111111"))
        qr = parse_qs(urlsplit(v["share"]["receipt_path"]).query)
        self.assertNotIn("rounds", qr)  # the receipt path derives rounds from len(pick)

    def test_pick_validation(self):
        with self.assertRaises(C.PickError):
            C.normalize_picks("abab", 5)
        with self.assertRaises(C.PickError):
            C.normalize_picks("abcde", 5)
        with self.assertRaises(C.PickError):
            C.normalize_picks(None, 5)
        self.assertEqual(C.normalize_picks(" ABABA ", 5), "ababa")

    def test_movement_math(self):
        up = C.movement_of(7, 11)
        self.assertEqual((up["delta"], up["direction"], up["arrow"]), (4, "up", "▲"))
        down = C.movement_of(9, 7)
        self.assertEqual((down["delta"], down["direction"]), (-2, "down"))
        same = C.movement_of(5, 5)
        self.assertEqual((same["delta"], same["direction"]), (0, "same"))
        new = C.movement_of(4, None)
        self.assertEqual((new["delta"], new["direction"]), (None, "new"))

    def test_duel_identical_picks_is_draw(self):
        v = C.grade(self.bracket, "ababb", self.info, rival={"pick": "ababb", "by": "친구"})
        self.assertTrue(v["duel"]["ok"])
        self.assertEqual(v["duel"]["winner"], "draw")
        self.assertIn("무승부", v["duel"]["headline"])

    def test_duel_ai_aligned_beats_anti_ai(self):
        me = ai_aligned_picks(self.bracket)
        rival = anti_ai_picks(self.bracket)
        v = C.grade(self.bracket, me, self.info, rival={"pick": rival, "by": "반골"})
        d = v["duel"]
        self.assertTrue(d["ok"])
        self.assertEqual(d["winner"], "me")
        self.assertEqual(d["me"]["champion"]["rank"], 1)
        self.assertGreater(d["rival"]["champion"]["rank"], 1)
        self.assertEqual(d["by"], "반골")
        # and the other way round
        v2 = C.grade(self.bracket, rival, self.info, rival={"pick": me, "by": "순응"})
        self.assertEqual(v2["duel"]["winner"], "rival")

    def test_duel_with_malformed_rival_pick_is_reported_not_raised(self):
        v = C.grade(self.bracket, "ababa", self.info, rival={"pick": "zz", "by": "x"})
        self.assertFalse(v["duel"]["ok"])

    def test_seed_parsing_and_daily_seed(self):
        self.assertEqual(C.parse_seed("123456"), 123456)
        self.assertEqual(C.parse_seed(123), 123)
        for bad in ("abc", "12x", "-5", "0", "", None, "12.3", "1" * 12):
            self.assertIsNone(C.parse_seed(bad), bad)
        a = C.daily_seed("places-cafes", "2026-12-29")
        b = C.daily_seed("places-cafes", "2026-12-29")
        self.assertEqual(a, b)
        self.assertTrue(100000 <= a <= 999999)
        self.assertNotEqual(a, C.daily_seed("places-cafes", "2026-12-30"))
        self.assertNotEqual(a, C.daily_seed("animals-dogs", "2026-12-29"))
        for _ in range(20):
            s = C.random_seed()
            self.assertTrue(100000 <= s <= 999999)

    def test_parse_rounds(self):
        self.assertEqual(C.parse_rounds("4"), 4)
        self.assertEqual(C.parse_rounds("6"), 6)
        self.assertEqual(C.parse_rounds("5"), 5)
        for bad in ("3", "7", "abc", None, ""):
            self.assertEqual(C.parse_rounds(bad), 5)

    def test_entity_url_quoting(self):
        self.assertEqual(C.genrank_entity_url("갯마을-차차차"), "https://www.genrank.com/ko-kr/e/%EA%B0%AF%EB%A7%88%EC%9D%84-%EC%B0%A8%EC%B0%A8%EC%B0%A8")
        self.assertEqual(C.genrank_category_url("places-cafes"), "https://www.genrank.com/ko-kr/c/places-cafes")
        self.assertEqual(C.genrank_question_url("cafes-best-general"), "https://www.genrank.com/ko-kr/q/cafes-best-general")
        self.assertTrue(C.valid_slug("스타벅스"))
        self.assertFalse(C.valid_slug("a/b"))
        self.assertFalse(C.valid_slug(""))


class NoDataTests(unittest.TestCase):
    def test_tier_copy_without_data(self):
        # copy generation is pure; it must work for every tiers id
        for tier in C.VERDICT_TIERS:
            self.assertTrue(tier["title"])
            self.assertTrue(tier["stamp"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
