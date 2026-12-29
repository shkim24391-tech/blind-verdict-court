"""v2.3 tests — Score-Maximizing Upgrade.

Covers every v2.3 addition against the real GenRank.com API v2 response shapes:

* **Insights engine** (`insights.py`): exact top-3 dominance shares, per-model
  entity profiles from the real overview fixture, the widest model-divergence
  pair, the hidden-underdog pick (lower-half mention rate + strongest mean
  rank), the full payload, and the API endpoint `/api/insights`.
* **Daily streak**: the pure-Python twin (`insights.streak_from_dates` /
  `streak_summary`) plus the browser rule hooks/keys in `static/app.js`.
* **Home / category pages**: who-when opening line, daily-court + streak bar,
  "What the raw table hides" discovery cards with real numbers & GenRank links,
  the real sample verdict receipt from ANOTHER category (the active court
  stays blind), and the 5-step Next Actions bar.
* **Verdict API / receipt page**: `next_category`, checklist copy text,
  `data-receipt-unit` wrapper, Next Actions on every real receipt.
* **States**: stale-cache banner (API error + cached fallback), empty-state
  cards (0 rows) with reload buttons, slow-response / timeout client code.
* **EN copy**: who-when line, discovery, sample receipt, Next Actions, with no
  Korean leaking into the English page.
* **README top** documents the 6 exact API v2 paths, SSR routes, UI states and
  `docs/screenshots/` images (< 200 KB each).
* **Zero key leak** across every v2.3 response.
"""

import json
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import court as C  # noqa: E402
import insights as INS  # noqa: E402
import server  # noqa: E402
import templates as T  # noqa: E402
from genrank_client import GenRankClient  # noqa: E402

DATA = ROOT / "data"
FIX = Path(__file__).resolve().parent / "fixtures"
KO_FIX = FIX / "ko"
EN_FIX = FIX / "en"
SENTINEL = "grk_V23_SECRET_SENTINEL_55667788"
HAVE_DATA = (DATA / "categories.json").exists() and any((DATA / "rankings").glob("*.json"))
HAVE_EN = (EN_FIX / "categories.json").exists() and (EN_FIX / "rankings" / "content-music.json").exists()
FEATURED_KEYS = [
    "places-cafes",
    "content-tv-kdramas",
    "services-restaurant-brands",
    "animals-dogs",
    "products-health-sleep",
    "software-ecommerce-secondhand",
]
FEATURED_KEYS_EN = ["content-music", "content-film", "content-gaming", "places-travel", "products-fashion-shoes", "products-food-coffee"]

PANEL_KO = [
    {"model_id": "openai/gpt-6-luna", "name": "GPT-6 Luna", "provider": "OpenAI", "weight": 0.25},
    {"model_id": "serpapi/naver-ai-overview", "name": "Naver AI Briefing", "provider": "Naver", "weight": 0.23},
    {"model_id": "anthropic/claude-haiku-5.5", "name": "Claude Haiku 5.5", "provider": "Anthropic", "weight": 0.19},
    {"model_id": "google/gemini-3.5-flash-lite", "name": "Gemini 3.5 Flash-Lite", "provider": "Google", "weight": 0.16},
    {"model_id": "serpapi/google-ai-overview", "name": "Google AI Overviews", "provider": "Google", "weight": 0.09},
    {"model_id": "serpapi/naver-ai-mode", "name": "Naver AI Tab", "provider": "Naver", "weight": 0.08},
]

# Per leaderboard slot (0 = rank 1 … 4 = rank 5): (mentions, trials, mean_rank)
# for the 6 models of PANEL_KO, in the same order.
#   slot 0: 75.8% mention rate, gap 25pp
#   slot 1: 68.3% mention rate, gap 50pp  -> biggest divergence (Naver AI Briefing 100% vs 50%)
#   slot 2: 63.3% mention rate
#   slot 3: 35.8% mention rate, mean rank 1.86 -> hidden underdog
#   slot 4: 26.7% mention rate, mean rank 4.16
SLOT_STATS = {
    0: [(16, 20, 2.1), (15, 20, 2.4), (14, 20, 1.8), (15, 20, 1.6), (18, 20, 2.0), (13, 20, 2.2)],
    1: [(10, 20, 1.9), (20, 20, 2.6), (10, 20, 2.1), (13, 20, 1.7), (14, 20, 1.8), (15, 20, 2.5)],
    2: [(11, 20, 3.0), (15, 20, 3.4), (12, 20, 2.4), (12, 20, 2.2), (13, 20, 2.8), (13, 20, 3.1)],
    3: [(5, 20, 1.6), (10, 20, 2.2), (8, 20, 1.9), (8, 20, 1.7), (5, 20, 1.4), (7, 20, 2.0)],
    4: [(4, 20, 4.0), (8, 20, 4.6), (6, 20, 3.8), (5, 20, 4.2), (4, 20, 3.6), (5, 20, 4.4)],
}


def _json(obj, status=200, etag=None):
    hdrs = {"content-type": "application/json"}
    if etag:
        hdrs["etag"] = etag
    return status, hdrs, json.dumps(obj, ensure_ascii=False).encode("utf-8")


class FakeTransport:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, headers, timeout=15):
        parts = urlsplit(url)
        path = parts.path
        if path.startswith("/api/v2"):
            path = path[len("/api/v2") :]
        from urllib.parse import unquote as _unq

        path = _unq(path)
        params = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.calls.append({"path": path, "params": params, "headers": {k.lower(): v for k, v in headers.items()}, "url": url})
        handler = self.routes.get(path)
        if handler is None:
            return _json({"error": "not found", "code": "NOT_FOUND"}, 404)
        if callable(handler):
            return handler(params, headers)
        return handler


# --------------------------------------------------------------------------- #
# synthetic-but-real-shaped overview + routes
# --------------------------------------------------------------------------- #
def make_overview(slug, name, cat_key, rank, slot, *, panel=None, lang="ko"):
    panel = panel or PANEL_KO
    models = []
    for i, m in enumerate(panel):
        stats_i = min(i, len(SLOT_STATS[slot]) - 1)
        mentions, trials, mean_rank = SLOT_STATS[slot][stats_i]
        models.append({"model_id": m["model_id"], "trials": trials, "mentions": mentions, "mean_rank": mean_rank, "cited": None})
    tot_mentions = sum(x["mentions"] for x in models)
    tot_trials = sum(x["trials"] for x in models)
    q_text = f"Question about {name}" if lang == "en" else f"{name} 질문"
    return {
        "meta": {"api_version": "v2", "language": lang, "methodology_version": "7.3", "week_start": "2026-12-27"},
        "entity": {
            "slug": slug,
            "name": name,
            "type": "brand",
            "score_summary": {"inclusion_rate_4w": round(tot_mentions / tot_trials, 4), "trials_4w": tot_trials, "mentions_4w": tot_mentions, "questions": 1},
        },
        "categories": [{"key": cat_key, "name_ko": cat_key, "name_en": cat_key, "rank": rank, "total": 60, "score": 50.0, "mentions_4w": tot_mentions, "questions": 1}],
        "questions": [
            {
                "slug": f"q-{cat_key}-{rank}",
                "text": q_text,
                "status": "active",
                "inclusion_rate_4w": 0.5,
                "mean_rank": 2.5,
                "models": models,
            }
        ],
        "co_mentions": [],
        "trend": [],
        "sources": [],
        "regions": [],
        "runs": [],
        "partial": False,
    }


def build_v23_routes(week="2026-12-27", empty_rows=False):
    """Language-aware API v2 routes for both the KO (data/) and EN (tests/fixtures/en) indexes."""
    lang_bodies = {"ko": {}, "en": {}}
    ko_runs = {
        "meta": {"api_version": "v2", "language": "ko"},
        "runs": [
            {"id": "r1", "week_start": week, "scope": "national", "language": "ko", "status": "completed", "questions_total": 500, "questions_completed": 500},
            {"id": "r0", "week_start": "2026-12-20", "scope": "national", "language": "ko", "status": "completed"},
        ],
    }
    lang_bodies["ko"]["/runs"] = (ko_runs, '"etag-runs-ko"')
    lang_bodies["ko"]["/categories"] = (json.loads((DATA / "categories.json").read_text(encoding="utf-8")), '"etag-cats-ko"')
    lang_bodies["ko"]["/models"] = ({"meta": {"api_version": "v2"}, "models": PANEL_KO}, '"etag-models-ko"')
    for key in FEATURED_KEYS:
        body = json.loads((DATA / "rankings" / f"{key}.json").read_text(encoding="utf-8"))
        if empty_rows:
            body = json.loads(json.dumps(body))
            body["rankings"] = []
            body["total"] = 0
        lang_bodies["ko"][f"/categories/{key}/rankings"] = (body, f'"etag-ko-{key}"')
        for slot, row in enumerate((body.get("rankings") or [])[:5]):
            ov = make_overview(row["slug"], row["name"], key, row["rank"], slot, panel=PANEL_KO, lang="ko")
            lang_bodies["ko"][f"/entities/{row['slug']}/overview"] = (ov, f'"etag-ko-ov-{slot}"')
    if HAVE_EN:
        lang_bodies["en"]["/runs"] = (json.loads((EN_FIX / "runs.json").read_text(encoding="utf-8")), '"etag-runs-en"')
        lang_bodies["en"]["/categories"] = (json.loads((EN_FIX / "categories.json").read_text(encoding="utf-8")), '"etag-cats-en"')
        en_models_doc = json.loads((EN_FIX / "models.json").read_text(encoding="utf-8"))
        panel_en = en_models_doc.get("models") or []
        lang_bodies["en"]["/models"] = (en_models_doc, '"etag-models-en"')
        for key in FEATURED_KEYS_EN:
            f = EN_FIX / "rankings" / f"{key}.json"
            if not f.exists():
                continue
            body = json.loads(f.read_text(encoding="utf-8"))
            if empty_rows:
                body = json.loads(json.dumps(body))
                body["rankings"] = []
                body["total"] = 0
            lang_bodies["en"][f"/categories/{key}/rankings"] = (body, f'"etag-en-{key}"')
            for slot, row in enumerate((body.get("rankings") or [])[:5]):
                ov = make_overview(row["slug"], row["name"], key, row["rank"], slot, panel=panel_en, lang="en")
                lang_bodies["en"][f"/entities/{row['slug']}/overview"] = (ov, f'"etag-en-ov-{slot}"')
    routes = {}
    all_paths = set(lang_bodies["ko"]) | set(lang_bodies["en"])
    for path in all_paths:
        def make_handler(p=path):
            def handler(params, headers):
                lang = "en" if params.get("language") == "en" else "ko"
                hit = lang_bodies[lang].get(p)
                if hit is None:
                    return _json({"error": "not found", "code": "NOT_FOUND"}, 404)
                body, etag = hit
                return _json(body, etag=etag)
            return handler
        routes[path] = make_handler(path)
    return routes


class AppHarness(unittest.TestCase):
    routes_factory = staticmethod(build_v23_routes)
    revalidate_seconds = 1800

    @classmethod
    def setUpClass(cls):
        if not HAVE_DATA:
            raise unittest.SkipTest("로컬 샘플 데이터(data/)가 없어 건너뜁니다")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.transport = FakeTransport(cls.routes_factory())
        cls.client = GenRankClient(
            api_key=SENTINEL,
            cache_dir=cls.tmp.name,
            fixture_dir=DATA,
            transport=cls.transport,
            revalidate_seconds=cls.revalidate_seconds,
        )
        cls.app = server.make_app(client=cls.client, base_url="http://test.local")
        cls.httpd = server.CourtHTTPServer(("127.0.0.1", 0), cls.app)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.bodies = []
        cls.headers_seen = []

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def req(self, path, method="GET", data=None, headers=None):
        body = None
        h = dict(headers or {})
        h.setdefault("Accept-Language", "ko-KR,ko;q=0.9")
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
        r = urllib.request.Request(self.base + path, data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                status, hdrs, raw = resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
        except urllib.error.HTTPError as e:
            status, hdrs, raw = e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
        self.bodies.append(raw)
        self.headers_seen.append(hdrs)
        return status, hdrs, raw

    def text(self, path, **kw):
        st, h, raw = self.req(path, **kw)
        return st, raw.decode("utf-8", "replace")

    def jget(self, path, **kw):
        st, h, raw = self.req(path, **kw)
        return st, json.loads(raw.decode("utf-8")), h

    def active_key(self):
        return C.FEATURED_KO[C.kst_now().timetuple().tm_yday % len(C.FEATURED_KO)]["key"]


# --------------------------------------------------------------------------- #
# 1. Insight engine unit tests
# --------------------------------------------------------------------------- #
class InsightUnitTests(unittest.TestCase):
    def test_concentration_exact_shares(self):
        rows = [
            {"slug": "a", "name": "A", "rank": 1, "score": 50.0},
            {"slug": "b", "name": "B", "rank": 2, "score": 30.0},
            {"slug": "c", "name": "C", "rank": 3, "score": 20.0},
            {"slug": "d", "name": "D", "rank": 4, "score": 10.0},
            {"slug": "e", "name": "E", "rank": 5, "score": 5.0},
        ]
        conc = INS.concentration(rows)
        self.assertEqual(conc["n_rows"], 5)
        self.assertAlmostEqual(conc["score_sum"], 115.0, places=2)
        self.assertAlmostEqual(conc["top3_share_pct"], 87.0, places=1)  # 100 / 115
        self.assertAlmostEqual(conc["rest_share_pct"], 13.0, places=1)  # 15 / 115
        self.assertAlmostEqual(conc["top1"]["share_pct"], 43.5, places=1)  # 50 / 115
        self.assertAlmostEqual(conc["top1_lead_over_2_pct"], 40.0, places=1)  # (50-30)/50
        self.assertEqual([t["name"] for t in conc["top3"]], ["A", "B", "C"])
        self.assertEqual(conc["top1"]["slug"], "a")

    def test_concentration_handles_empty_or_zero_scores(self):
        self.assertIsNone(INS.concentration([]))
        self.assertIsNone(INS.concentration([{"slug": "a", "score": 0}, {"slug": "b", "score": 0}]))

    def test_entity_profile_from_real_overview_fixture(self):
        ov = json.loads((KO_FIX / "overview_maltese.json").read_text(encoding="utf-8"))
        models = json.loads((KO_FIX / "models.json").read_text(encoding="utf-8"))["models"]
        row = {"slug": "말티즈", "name": "말티즈", "rank": 2, "score": 290.13}
        prof = INS.entity_profile(row, models, ov, lang="ko")
        self.assertIsNotNone(prof)
        # manual aggregation over the active questions' per-model rows
        qs = [q for q in ov["questions"] if q.get("status") == "active" and isinstance(q.get("models"), list)]
        per_model = {}
        for q in qs:
            for r in q["models"]:
                d = per_model.setdefault(r["model_id"], {"trials": 0, "mentions": 0, "w": 0.0, "n": 0})
                k = int(r.get("mentions") or 0)
                t = int(r.get("trials") or 0)
                d["trials"] += t
                d["mentions"] += k
                if k and r.get("mean_rank") is not None:
                    d["w"] += float(r["mean_rank"]) * k
                    d["n"] += k
        exp_trials = sum(d["trials"] for d in per_model.values())
        exp_mentions = sum(d["mentions"] for d in per_model.values())
        self.assertEqual(prof["trials"], exp_trials)
        self.assertEqual(prof["mentions"], exp_mentions)
        self.assertAlmostEqual(prof["mention_rate_pct"], round(100.0 * exp_mentions / exp_trials, 1), places=1)
        w = sum(d["w"] for d in per_model.values())
        n = sum(d["n"] for d in per_model.values())
        self.assertAlmostEqual(prof["mean_rank"], round(w / n, 2), places=2)
        self.assertEqual(prof["active_only"], True)
        self.assertGreaterEqual(prof["models_with_data"], 2)
        self.assertIsNotNone(prof["rank_spread"])
        self.assertGreaterEqual(prof["rank_spread"], 0.0)
        # every per-model row matches the manual math
        for pm in prof["per_model"]:
            d = per_model.get(pm["model_id"])
            self.assertIsNotNone(d, pm["model_id"])
            self.assertEqual(pm["trials"], d["trials"])
            self.assertEqual(pm["mentions"], d["mentions"])
            if d["n"]:
                self.assertAlmostEqual(pm["mean_rank"], round(d["w"] / d["n"], 2), places=2)

    def test_divergence_picks_widest_gap_with_exact_evidence(self):
        ov_a = make_overview("a", "A", "cat", 1, 0)
        ov_b = make_overview("b", "B", "cat", 2, 1)  # 50pp gap
        ov_c = make_overview("c", "C", "cat", 3, 2)  # 20pp gap
        profs = [
            INS.entity_profile({"slug": "a", "name": "A", "rank": 1, "score": 50}, PANEL_KO, ov_a, lang="ko"),
            INS.entity_profile({"slug": "b", "name": "B", "rank": 2, "score": 40}, PANEL_KO, ov_b, lang="ko"),
            INS.entity_profile({"slug": "c", "name": "C", "rank": 3, "score": 30}, PANEL_KO, ov_c, lang="ko"),
        ]
        div = INS.divergence(profs)
        self.assertIsNotNone(div)
        self.assertEqual(div["entity"]["slug"], "b")
        self.assertEqual(div["entity"]["name"], "B")
        self.assertAlmostEqual(div["gap_pp"], 50.0, places=1)
        self.assertEqual(div["high"]["name"], "Naver AI Briefing")
        self.assertEqual((div["high"]["mentions"], div["high"]["trials"]), (20, 20))
        self.assertAlmostEqual(div["high"]["rate_pct"], 100.0, places=1)
        self.assertAlmostEqual(div["high"]["mean_rank"], 2.6, places=2)
        self.assertIn(div["low"]["name"], ("Claude Haiku 5.5", "GPT-6 Luna"))
        self.assertEqual((div["low"]["mentions"], div["low"]["trials"]), (10, 20))
        self.assertAlmostEqual(div["low"]["rate_pct"], 50.0, places=1)
        self.assertEqual(div["questions"], 1)
        self.assertEqual(div["active_only"], True)
        self.assertIsNotNone(div["rank_spread"])

    def test_divergence_none_when_no_per_model_rows(self):
        self.assertIsNone(INS.divergence([]))
        self.assertIsNone(INS.divergence([{"per_model": [{"trials": 20, "mentions": 5, "rate_pct": 25.0, "mean_rank": 2.0}], "slug": "x"}]))

    def test_underdog_requires_two_candidates_and_picks_lower_half_best_rank(self):
        profs = []
        for i, (rate, mr) in enumerate([(90.0, 2.0), (80.0, 3.0), (30.0, 1.5), (20.0, 4.0)]):
            profs.append({"slug": f"s{i}", "name": f"S{i}", "rank": i + 1, "score": 1.0, "mention_rate_pct": rate, "mean_rank": mr, "mentions": int(rate), "trials": 100, "rank_spread": 1.0, "kindest_model": None, "harshest_model": None, "questions": 1, "active_only": True, "models_with_data": 3})
        dog = INS.underdog(profs)
        self.assertIsNotNone(dog)
        # mention rates ascending: S3 (20), S2 (30) | S1 (80), S0 (90); median 55
        # lower half = {S3, S2}; best mean rank in that half = S2 (1.5)
        self.assertEqual(dog["entity"]["slug"], "s2")
        self.assertAlmostEqual(dog["mean_rank"], 1.5)
        self.assertAlmostEqual(dog["mention_rate_pct"], 30.0)
        self.assertEqual(dog["rate_position"], 2)  # S3 has the lower rate
        self.assertEqual(dog["mean_rank_position"], 1)
        self.assertEqual(dog["efficiency_gap"], 1)
        self.assertAlmostEqual(dog["median_mention_rate_pct"], 55.0)
        self.assertEqual(dog["candidates"], 4)

    def test_underdog_none_with_single_profile(self):
        self.assertIsNone(INS.underdog([]))
        self.assertIsNone(INS.underdog([{"slug": "x", "name": "X", "rank": 1, "mention_rate_pct": 50.0, "mean_rank": 2.0, "mentions": 10, "trials": 20}]))

    def test_build_insights_full_payload(self):
        info = {
            "key": "animals-dogs",
            "name_ko": "강아지",
            "name_en": "Dogs",
            "week_start": "2026-12-27",
            "methodology_version": "7.3",
            "total": 72,
            "rows": [
                {"slug": "s1", "name": "S1", "rank": 1, "score": 100.0},
                {"slug": "s2", "name": "S2", "rank": 2, "score": 60.0},
                {"slug": "s3", "name": "S3", "rank": 3, "score": 40.0},
                {"slug": "s4", "name": "S4", "rank": 4, "score": 20.0},
                {"slug": "s5", "name": "S5", "rank": 5, "score": 10.0},
            ],
        }
        ovs = {f"s{i+1}": make_overview(f"s{i+1}", f"S{i+1}", "animals-dogs", i + 1, i) for i in range(5)}
        payload = INS.build_insights(info, PANEL_KO, ovs, lang="ko")
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["candidates_total"], 5)
        self.assertEqual(payload["candidates_checked"], 5)
        self.assertEqual(payload["divergence"]["entity"]["slug"], "s2")
        self.assertEqual(payload["underdog"]["entity"]["slug"], "s4")
        self.assertAlmostEqual(payload["underdog"]["mean_rank"], 1.86, places=2)
        self.assertAlmostEqual(payload["concentration"]["top3_share_pct"], round(100.0 * 200.0 / 230.0, 1), places=1)
        self.assertEqual(payload["category"]["name"], "강아지")
        self.assertIn("/categories/animals-dogs/rankings?language=ko&limit=20", payload["source"]["endpoints"][0])
        self.assertEqual(payload["source"]["attribution"], "출처: GenRank.com")

    def test_build_insights_without_overviews_keeps_concentration_only(self):
        info = {"key": "x", "name_ko": "X", "rows": [{"slug": "a", "name": "A", "rank": 1, "score": 10.0}, {"slug": "b", "name": "B", "rank": 2, "score": 5.0}]}
        payload = INS.build_insights(info, PANEL_KO, {}, lang="ko")
        self.assertIsNotNone(payload["concentration"])
        self.assertIsNone(payload["divergence"])
        self.assertIsNone(payload["underdog"])
        self.assertEqual(payload["candidates_checked"], 0)


# --------------------------------------------------------------------------- #
# 2. Daily streak rule (Python twin + browser hooks)
# --------------------------------------------------------------------------- #
class StreakRuleTests(unittest.TestCase):
    def test_streak_counts_today_and_yesterday(self):
        self.assertEqual(INS.streak_from_dates([], "2026-12-30"), 0)
        self.assertEqual(INS.streak_from_dates(["2026-12-30"], "2026-12-30"), 1)
        self.assertEqual(INS.streak_from_dates(["2026-12-28", "2026-12-29", "2026-12-30"], "2026-12-30"), 3)
        # today has no verdict yet -> streak is still alive from yesterday
        self.assertEqual(INS.streak_from_dates(["2026-12-28", "2026-12-29"], "2026-12-30"), 2)
        # a gap breaks the streak; older days do not count
        self.assertEqual(INS.streak_from_dates(["2026-12-27", "2026-12-28"], "2026-12-30"), 0)
        self.assertEqual(INS.streak_from_dates(["2026-12-26", "2026-12-27", "2026-12-29", "2026-12-30"], "2026-12-30"), 2)
        # duplicates, month boundary, invalid input
        self.assertEqual(INS.streak_from_dates(["2026-11-30", "2026-12-01", "2026-12-01"], "2026-12-01"), 2)
        self.assertEqual(INS.streak_from_dates(["2026-12-30"], "not-a-date"), 0)

    def test_streak_summary_from_log_entries(self):
        # 2026-12-30 06:00 KST == 2026-12-29 21:00 UTC
        import datetime as dt

        kst = dt.timezone(dt.timedelta(hours=9))
        ts29 = int(dt.datetime(2026, 12, 29, 20, 0, tzinfo=kst).timestamp() * 1000)
        ts30 = int(dt.datetime(2026, 12, 30, 1, 0, tzinfo=kst).timestamp() * 1000)
        log = [
            {"ts": ts30, "pct": 80},
            {"ts": ts29, "pct": 40},
            {"ts": ts29 - 1000, "pct": 60},  # same day as ts29
        ]
        out = INS.streak_summary(log, "2026-12-30")
        self.assertEqual(out["today"], "2026-12-30")
        self.assertTrue(out["played_today"])
        self.assertEqual(out["streak"], 2)
        self.assertEqual(out["days_played"], 2)
        self.assertEqual(out["verdicts"], 3)
        self.assertAlmostEqual(out["avg_compliance_pct"], 60.0)
        empty = INS.streak_summary([], "2026-12-30")
        self.assertEqual(empty["streak"], 0)
        self.assertFalse(empty["played_today"])
        self.assertIsNone(empty["avg_compliance_pct"])

    def test_app_js_implements_same_streak_rule_and_test_hooks(self):
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        for needle in [
            "STREAK_KEY = 'blindcourt.streak.v1'",
            "function computeStreak(days, todayStr)",
            "function recordVerdictDay(pct, todayStr)",
            "function renderStreak()",
            "window.__blindcourtTest",
            "recordVerdictDay(v.ai_compliance_pct)",
            "data-streak-days",
            "data-streak-avg",
        ]:
            self.assertIn(needle, js, needle)


# --------------------------------------------------------------------------- #
# 3. HTTP pages / API
# --------------------------------------------------------------------------- #
class V23HttpTests(AppHarness):
    def test_home_has_who_when_tagline(self):
        st, html = self.text("/")
        self.assertEqual(st, 200)
        expected = "외출·쇼핑·카페 가기 직전 10초 — 두 후보 앞에서 리뷰 보기 지칠 때, 순위를 가리고 고른 뒤 AI 6곳의 편향과 실제 순위 차이를 한 장 영수증으로 검증하세요."
        self.assertIn(expected, html)
        self.assertIn('class="hero-when"', html)
        self.assertIn("언제 · 누구", html)

    def test_home_has_daily_court_badge_and_streak_bar(self):
        st, html = self.text("/")
        self.assertEqual(st, 200)
        for needle in [
            "오늘의 법정 · 매일 새 주제 + 연속 재판 기록",
            "data-streak",
            f'data-today="{C.kst_date_str()}"',
            "오늘의 주제",
            "내 연속 기록",
            "data-streak-days",
            "data-streak-count",
            "data-streak-avg",
            "지난 판결 보기",
        ]:
            self.assertIn(needle, html, needle)

    def test_home_discovery_insights_real_numbers_and_links(self):
        st, html = self.text("/")
        self.assertEqual(st, 200)
        key = self.active_key()
        for needle in [
            'id="discovery"',
            "이 법정만의 발견 · AI 추천 편향 &amp; 숨은 복병",
            "순위표만 봐서는 안 보이는 세 가지",
            "01 · AI 의견 분열 지수",
            "02 · 숨은 복병 · 과소평가 지수",
            "03 · AI 쏠림도 · TOP 3 독점률",
            "50%p",
            "100% · 20/20회",
            "50% · 10/20회",
            "Naver AI Briefing",
            "언급 시 평균",
            "후보 5곳 중 언급률",
            "후보 5곳 중 1번째로 높음",
            "GET /categories/" + key + "/rankings",
            "GET /entities/{slug}/overview",
            "GET /models",
            f"https://www.genrank.com/ko-kr/c/{key}",
            "출처: GenRank.com",
            "2026-12-27",
            "v7.3",
            "상위 5개 브랜드 중 5개 개요 확인",
        ]:
            self.assertIn(needle, html, needle)
        # divergence card links to the real GenRank entity page of the rank-2 brand
        rows = json.loads((DATA / "rankings" / f"{key}.json").read_text(encoding="utf-8"))["rankings"]
        rank2 = rows[1]
        self.assertIn(f'<h3 class="discover-title">{rank2["name"]}, 모델에 따라 언급률이 50%p 갈립니다</h3>', html)
        self.assertIn(f'href="https://www.genrank.com/ko-kr/e/{quote(rank2["slug"])}"', html.replace("&amp;", "&"))
        # underdog is the rank-4 brand (slot 3: 35.8% mention rate, mean rank 1.86 -> shown as 1.9)
        rank4 = rows[3]
        self.assertIn(f"{rank4['name']} — 언급률은 35.8%인데, 언급되면 평균 1.9위", html)
        self.assertIn("<strong>1.9위</strong>", html)
        self.assertIn("후보 5곳 중 1번째로 높음", html)

    def test_home_sample_receipt_is_real_and_from_another_category(self):
        st, html = self.text("/")
        self.assertEqual(st, 200)
        active = self.active_key()
        self.assertIn('id="sample-receipt"', html)
        self.assertIn("판결이 끝나면 이런 영수증을 받습니다 · 실제 데이터 예시", html)
        self.assertIn("완성 영수증 예시", html)
        # locate the sample section and check its category is NOT the active one
        start = html.index('id="sample-receipt"')
        sample_html = html[start:]
        m = re.search(r'data-sample-receipt data-cat="([^"]+)"', html)
        self.assertIsNotNone(m, "sample receipt category attribute missing")
        sample_cat = m.group(1)
        self.assertNotEqual(sample_cat, active)
        self.assertIn(sample_cat, FEATURED_KEYS)
        # the completed receipt is in the sample section (Korean labels)
        for needle in [
            "판결 영수증 · BLIND VERDICT RECEIPT",
            "당신의 블라인드 1위",
            "AI 순응도",
            "라운드별 판정",
            "출처: GenRank.com",
            "NO. BV-",
            "AI 배심원단 토론실",
            "data-jury-summary",
            "영수증에서 배심원 6명 전체 토론 보기",
            "이 예시 영수증을 그대로 열어 보기",
        ]:
            self.assertIn(needle, sample_html, needle)
        # the active court section itself stays blind: no receipt / jury hooks inside
        court_start = html.index('<section class="court" id="court"')
        court_end = html.index("</section>", court_start) + len("</section>")
        court_html = html[court_start:court_end]
        for forbidden in ("data-jury", "data-receipt", "data-actions", "당신의 블라인드 1위", "AI 순응도"):
            self.assertNotIn(forbidden, court_html, forbidden)
        # the sample receipt's verdict JSON is embedded for the PNG button
        self.assertIn("data-verdict=", sample_html)

    def test_sample_receipt_has_five_next_actions_with_working_controls(self):
        st, html = self.text("/")
        self.assertEqual(st, 200)
        start = html.index('id="sample-receipt"')
        sample_html = html[start:]
        for needle in [
            "다음에 바로 할 일",
            "친구에게 도전장 보내기",
            'data-action="share-challenge"',
            'data-action="save-png"',
            "1위 vs AI 1위 GenRank.com 원문 비교",
            'data-action="copy-checklist"',
            "내 구매/방문 체크리스트 복사",
            'data-next="5"',
            "예시 영수증입니다 — 위 버튼은 모두 실제로 동작합니다.",
        ]:
            self.assertIn(needle, sample_html, needle)
        # step 3: GenRank source links open in a new tab
        self.assertIn('target="_blank" rel="noopener">내 1위', sample_html)
        self.assertIn('target="_blank" rel="noopener">', sample_html)
        self.assertIn("GenRank 원문 ↗", sample_html)
        # step 4: the checklist copy text is a clean 3-line summary
        m = re.search(r'data-action="copy-checklist" data-copy-text="([^"]+)"', sample_html)
        self.assertIsNotNone(m)
        raw = m.group(1)
        import html as _h

        text = _h.unescape(raw).replace("&quot;", '"')
        lines = text.split("\n")
        self.assertEqual(len(lines), 3, lines)
        self.assertIn("1. 내가 고른 1위:", lines[0])
        self.assertIn("GenRank", lines[0])
        self.assertIn("2. AI 순응도", lines[1])
        self.assertIn("3. GenRank 원문: https://www.genrank.com/ko-kr/e/", lines[2])
        # step 5: "continue on another topic" points to the deterministic next category
        sample_cat = re.search(r'data-sample-receipt data-cat="([^"]+)"', html).group(1)
        nxt = self.app._next_category("ko", sample_cat)
        self.assertIn(f'href="{nxt["path"]}"', sample_html)
        self.assertIn(nxt["name"], sample_html)

    def test_category_page_has_discovery_and_sample_from_other_category(self):
        key = "animals-dogs"
        st, html = self.text(f"/c/{key}")
        self.assertEqual(st, 200)
        self.assertIn('id="discovery"', html)
        self.assertIn("이 법정만의 발견 · AI 추천 편향 &amp; 숨은 복병", html)
        self.assertIn(f"GET /categories/{key}/rankings", html)
        self.assertIn('id="sample-receipt"', html)
        sample_cat = re.search(r'data-sample-receipt data-cat="([^"]+)"', html).group(1)
        self.assertNotEqual(sample_cat, key)
        self.assertIn("다음에 바로 할 일", html)
        self.assertIn("data-streak", html)
        # discovery renders the dogs numbers (slot 1 = rank 2 말티즈 divergence 50%p)
        self.assertIn("말티즈, 모델에 따라 언급률이 50%p 갈립니다", html)

    def test_category_page_honours_seed_query(self):
        st, html = self.text("/c/animals-dogs?seed=508224")
        self.assertEqual(st, 200)
        self.assertIn('data-seed="508224"', html)
        self.assertIn('data-category="animals-dogs"', html)
        # deterministic first duel for seed 508224: 말티푸 vs 래브라도 리트리버
        court = html[html.index('<section class="court" id="court"') : html.index("</section>", html.index('<section class="court" id="court"'))]
        self.assertIn('alt="말티푸"', court)
        self.assertIn('alt="래브라도 리트리버"', court)

    def test_verdict_api_next_actions_next_category_and_receipt_page(self):
        st, d, _ = self.jget("/api/verdict", method="POST", data={"category": "animals-dogs", "seed": 777, "rounds": 5, "picks": "ababa", "lang": "ko"})
        self.assertEqual(st, 200)
        v = d["verdict"]
        self.assertEqual(v["next_category"]["key"], "software-ecommerce-secondhand")
        self.assertEqual(v["next_category"]["path"], "/c/software-ecommerce-secondhand")
        actions = d["actions_html"]
        for needle in [
            "다음에 바로 할 일",
            'data-action="share-challenge"',
            'data-action="save-png"',
            "1위 vs AI 1위 GenRank.com 원문 비교",
            'data-action="copy-checklist"',
            'data-action="copy-challenge"',
            'data-action="copy-link"',
            'data-action="open-challenge"',
            "도전장에 적을 내 이름 (선택)",
            'href="/c/software-ecommerce-secondhand"',
            "중고거래 앱 법정으로 →",
            "같은 주제 새 대진표 →",
        ]:
            self.assertIn(needle, actions, needle)
        self.assertNotIn("예시 영수증입니다", actions)  # real verdict, not the sample
        # receipt page wraps receipt + actions in one data-receipt-unit
        st, html = self.text(f"/r/animals-dogs?seed=777&pick=ababa")
        self.assertEqual(st, 200)
        self.assertIn("data-receipt-unit", html)
        self.assertIn("다음에 바로 할 일", html)
        self.assertIn("data-jury", html)
        self.assertIn('data-action="copy-checklist"', html)
        self.assertIn('href="/c/software-ecommerce-secondhand"', html)

    def test_api_insights_endpoint(self):
        key = "animals-dogs"
        st, d, _ = self.jget(f"/api/insights?category={key}&lang=ko")
        self.assertEqual(st, 200)
        self.assertTrue(d["ok"])
        ins = d["insights"]
        self.assertEqual(ins["category"]["key"], key)
        self.assertEqual(ins["candidates_checked"], 5)
        self.assertAlmostEqual(ins["divergence"]["gap_pp"], 50.0)
        self.assertEqual(ins["divergence"]["entity"]["rank"], 2)
        self.assertEqual(ins["underdog"]["entity"]["rank"], 4)
        self.assertAlmostEqual(ins["underdog"]["mean_rank"], 1.86, places=2)
        self.assertGreater(ins["concentration"]["top3_share_pct"], 0)
        self.assertEqual(d["attribution"], "출처: GenRank.com")
        self.assertEqual(d["source"], "GenRank.com")
        # validation errors
        st, err, _ = self.jget("/api/insights?lang=ko")
        self.assertEqual(st, 400)
        st, err, _ = self.jget("/api/insights?category=definitely-not-real&lang=ko")
        self.assertEqual(st, 404)

    def test_readme_and_docs_screenshots(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        head = "\n".join(readme.splitlines()[:130])
        for path in [
            "GET /categories?language=",
            "GET /categories/{key}/rankings?language=",
            "GET /entities/{slug}/overview?language=",
            "GET /questions/{slug}/results?language=",
            "GET /runs?language=",
            "GET /models?language=",
        ]:
            self.assertIn(path, head, path)
        self.assertLess(readme.index("GET /categories/{key}/rankings"), readme.index("## v2.2"), "endpoints must sit above the v2.2 notes")
        for route in ["`/`", "`/c/{key}`", "`/e/{slug}`", "`/q/{slug}`", "`/vs/{key}`", "`/r/{key}`", "`/robots.txt`", "`/sitemap.xml`"]:
            self.assertIn(route, head if route in ("`/`", "`/c/{key}`") else readme, route)
        self.assertIn("/api/insights", head)
        for state in ["stage-slow", "empty-state", "notice-stale", "data-reload"]:
            self.assertIn(state, readme, state)
        self.assertIn("docs/screenshots/", readme)
        shots = list((ROOT / "docs" / "screenshots").glob("*")) if (ROOT / "docs" / "screenshots").is_dir() else []
        self.assertGreaterEqual(len(shots), 3, "docs/screenshots needs 3 key shots")
        for p in shots:
            self.assertLess(p.stat().st_size, 200 * 1024, f"{p.name} is {p.stat().st_size} bytes")
        self.assertTrue(any("mobile" in p.name for p in shots))
        self.assertTrue(any("desktop" in p.name for p in shots))

    def test_english_home_has_v23_copy_without_korean_leak(self):
        st, html = self.text("/?lang=en", headers={"Accept-Language": "en-US,en;q=0.9"})
        self.assertEqual(st, 200)
        for needle in [
            "10 seconds before you pick a café, gift, or trip — hide the rankings, trust your gut across 5 duels, and expose where 6 AI models diverge with one receipt.",
            "Today&#x27;s court · new topic every day + daily streak record",
            "What the Raw Table Hides · AI Divergence &amp; Underdogs",
            "Three facts the raw leaderboard hides",
            "01 · MODEL DIVERGENCE INDEX",
            "02 · HIDDEN UNDERDOG",
            "03 · TOP-3 DOMINANCE",
            "SAMPLE VERDICT RECEIPT (REAL DATA)",
            "Finish your blind trial and this receipt prints",
            "NEXT ACTIONS",
            "Send a challenge to a friend",
            "Copy my checklist",
            "Compare my #1 vs AI #1 on GenRank.com",
            "AI JURY ROOM · SUMMARY",
            "Source: GenRank.com",
        ]:
            self.assertIn(needle, html, needle)
        for ko in ["오늘의 법정", "출처: GenRank.com", "내 판결 기록", "카테고리 찾기", "다음에 바로 할 일", "이 법정만의 발견", "판결이 봉투"]:
            self.assertNotIn(ko, html, ko)

    def test_zz_no_key_leak(self):
        for raw in self.bodies:
            self.assertNotIn(SENTINEL.encode("utf-8"), raw)
            self.assertNotIn(b"Bearer ", raw)
        for h in self.headers_seen:
            for v in h.values():
                self.assertNotIn(SENTINEL, v)
        for c in self.transport.calls:
            self.assertNotIn(SENTINEL, c["url"])
            if c["headers"].get("authorization"):
                self.assertEqual(c["headers"]["authorization"], "Bearer " + SENTINEL)


# --------------------------------------------------------------------------- #
# 4. States: stale cache banner, empty results, slow/timeout client code
# --------------------------------------------------------------------------- #
class StaleCacheBannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HAVE_DATA:
            raise unittest.SkipTest("로컬 샘플 데이터(data/)가 없어 건너뜁니다")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.routes = build_v23_routes()
        cls.state = {"fail": False}
        cls.active = C.FEATURED_KO[C.kst_now().timetuple().tm_yday % len(C.FEATURED_KO)]["key"]
        ok_body = json.loads((DATA / "rankings" / f"{cls.active}.json").read_text(encoding="utf-8"))

        def rankings(params, headers):
            if cls.state["fail"]:
                return _json({"error": "rate limited", "code": "RATE_LIMITED", "retry_after_seconds": 9}, 429)
            return _json(ok_body, etag='"etag-active"')

        cls.routes[f"/categories/{cls.active}/rankings"] = rankings
        cls.transport = FakeTransport(cls.routes)
        cls.client = GenRankClient(api_key=SENTINEL, cache_dir=cls.tmp.name, fixture_dir=DATA, transport=cls.transport, revalidate_seconds=0)
        cls.app = server.make_app(client=cls.client, base_url="http://test.local")
        cls.httpd = server.CourtHTTPServer(("127.0.0.1", 0), cls.app)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def _get(self, path):
        r = urllib.request.Request(self.base + path, headers={"Accept-Language": "ko-KR,ko;q=0.9"})
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8")

    def test_home_shows_stale_cache_banner_when_api_fails(self):
        st, html = self._get("/")
        self.assertEqual(st, 200)
        self.assertNotIn("data-stale-banner", html)
        self.state["fail"] = True
        st, html = self._get("/")
        self.assertEqual(st, 200)
        self.assertIn("data-stale-banner", html)
        self.assertIn("캐시 데이터", html)
        self.assertIn("GenRank.com API가 지금 응답하지 않아", html)
        # the page still renders the court + insights from the cached copy
        self.assertIn("data-court", html)
        self.assertIn('id="discovery"', html)
        # category page also shows the banner
        st, html2 = self._get(f"/c/{self.active}")
        self.assertEqual(st, 200)
        self.assertIn("data-stale-banner", html2)


class EmptyResultStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HAVE_DATA:
            raise unittest.SkipTest("로컬 샘플 데이터(data/)가 없어 건너뜁니다")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.transport = FakeTransport(build_v23_routes(empty_rows=True))
        cls.client = GenRankClient(api_key=SENTINEL, cache_dir=cls.tmp.name, fixture_dir=DATA, transport=cls.transport, revalidate_seconds=1800)
        cls.app = server.make_app(client=cls.client, base_url="http://test.local")
        cls.httpd = server.CourtHTTPServer(("127.0.0.1", 0), cls.app)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def _get(self, path):
        r = urllib.request.Request(self.base + path, headers={"Accept-Language": "ko-KR,ko;q=0.9"})
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8")

    def test_home_zero_rows_shows_empty_state_card_with_reload(self):
        st, html = self._get("/")
        self.assertEqual(st, 200)
        self.assertIn("data-empty-state", html)
        self.assertIn("data-reload", html)
        self.assertIn("아직 보여 줄 순위 행이 없습니다", html)
        self.assertIn("다시 불러오기", html)
        # insights cards show honest empties instead of invented numbers
        self.assertIn('id="discovery"', html)
        self.assertIn("모델별 개요를 아직 불러오지 못했습니다", html)
        self.assertIn("순위표 데이터를 불러오지 못했습니다", html)
        # no sample receipt can be built from 0 rows -> section is omitted cleanly
        self.assertNotIn('id="sample-receipt"', html)

    def test_category_zero_rows_shows_empty_state_card_with_reload(self):
        st, html = self._get("/c/places-cafes")
        self.assertEqual(st, 200)
        self.assertIn("data-empty-state", html)
        self.assertIn("data-reload", html)
        self.assertIn("다시 불러오기", html)
        self.assertIn("순위 행이 돌아오지 않았습니다", html)


class SlowTimeoutUiTests(unittest.TestCase):
    def test_client_implements_slow_and_timeout_states(self):
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        for needle in [
            "function fetchJsonTimed(url, opts)",
            "function markSlow()",
            "setAttribute('data-slow', '')",
            "setAttribute('data-slow-retry', '')",
            "err.message === 'TIMEOUT'",
            "T.timeoutMsg",
            "T.slowMsg",
            "window.__COURT_TIMING",
            "window.__blindcourtTest",
        ]:
            self.assertIn(needle, js, needle)
        for lang_key in ("slowMsg:", "timeoutMsg:", "copiedChecklist:", "checklistFail:", "searchEmptyTitle:", "searchShowAll:", "streakToday:"):
            self.assertGreaterEqual(js.count(lang_key), 2, lang_key)  # EN + KO

    def test_client_implements_empty_search_card_and_reload(self):
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        for needle in ["function showEmpty(q)", "data-empty-state", "T.searchShowAll", "closest('[data-reload]')", "window.location.reload()"]:
            self.assertIn(needle, js, needle)

    def test_runtime_empty_state_template_renders_reload_button(self):
        html = T.empty_state({"lang": "ko"}, title="빈 결과", message="0행", back_href="/c/x", back_label="법정으로")
        self.assertIn("data-empty-state", html)
        self.assertIn("data-reload", html)
        self.assertIn("다시 불러오기", html)
        self.assertIn('href="/c/x"', html)
        en = T.empty_state({"lang": "en"}, title="Empty", message="0 rows")
        self.assertIn("Reload", en)
        self.assertNotIn("다시", en)


# --------------------------------------------------------------------------- #
# 5. Fixture mode still boots with v2.3 sections
# --------------------------------------------------------------------------- #
class FixtureModeV23Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HAVE_DATA:
            raise unittest.SkipTest("로컬 샘플 데이터(data/)가 없어 건너뜁니다")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.client = GenRankClient(api_key="", cache_dir=cls.tmp.name, fixture_dir=DATA)
        cls.app = server.make_app(client=cls.client, base_url="http://test.local")
        cls.httpd = server.CourtHTTPServer(("127.0.0.1", 0), cls.app)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def _get(self, path):
        r = urllib.request.Request(self.base + path, headers={"Accept-Language": "ko-KR,ko;q=0.9"})
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8")

    def test_home_works_without_key_and_shows_v23_sections(self):
        st, html = self._get("/")
        self.assertEqual(st, 200)
        self.assertIn("외출·쇼핑·카페 가기 직전 10초", html)
        self.assertIn('id="discovery"', html)
        # no overview data in fixture mode -> honest empty cards, concentration still computed
        self.assertIn("AI 쏠림도 · TOP 3 독점률", html)
        self.assertIn('id="sample-receipt"', html)
        self.assertIn("다음에 바로 할 일", html)
        self.assertNotIn("grk_", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
