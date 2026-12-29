"""v2.1 tests — zero-crop portrait framing + real-data AI Jury Agents.

Covers:
* framing rules in ``media._fit_for`` (portrait / near-square / wide / logo / unknown dims
  -> contain; landscape photos only use top-biased cover outside portrait categories)
* stale cache entries recompute ``fit`` on read, and the category reaches ``image_for``
* card HTML/CSS classes (``has-mat`` + ``is-contain`` vs ``is-portrait-safe``)
* AI Jury grounding: every juror number equals the model's own rows in the real
  ``/entities/{slug}/overview`` payload (EN Beatles fixture + KO Maltese fixture)
* no fabrication: without per-model rows every juror ABSTAINS and only aggregate
  leaderboard signals are quoted
* HTTP: /api/verdict + SSR /r/ page render the jury (EN + KO), the blind bracket
  and the duel stage never contain jury data, entity overview is fetched only
  after the duel ends, zero key leak.
"""

import hashlib
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import court as C  # noqa: E402
import media as MEDIA  # noqa: E402
import server  # noqa: E402
import templates as T  # noqa: E402
from genrank_client import GenRankClient  # noqa: E402

DATA = ROOT / "data"
FIX = Path(__file__).resolve().parent / "fixtures"
EN_FIX = FIX / "en"
KO_FIX = FIX / "ko"
SENTINEL = "grk_V21_SECRET_SENTINEL_55667788"
HAVE_DATA = (DATA / "categories.json").exists() and any((DATA / "rankings").glob("*.json"))
HAVE_EN = (EN_FIX / "categories.json").exists() and (EN_FIX / "overview_the-beatles.json").exists()
HAVE_KO = (KO_FIX / "models.json").exists() and (KO_FIX / "overview_maltese.json").exists()


def _json(obj, status=200, etag=None):
    hdrs = {"content-type": "application/json"}
    if etag:
        hdrs["etag"] = etag
    return status, hdrs, json.dumps(obj, ensure_ascii=False).encode("utf-8")


class FakeTransport:
    """GenRank.com stand-in that records every call (language-aware handlers)."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, headers, timeout=15):
        parts = urlsplit(url)
        path = parts.path
        if path.startswith("/api/v2"):
            path = path[len("/api/v2"):]
        params = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.calls.append({"path": path, "params": params, "headers": {k.lower(): v for k, v in headers.items()}, "url": url})
        handler = self.routes.get(path)
        if handler is None:
            return _json({"error": "not found", "code": "NOT_FOUND"}, 404)
        return handler(params, headers)


def en_routes(overview_slug="the-beatles", overview_lang="en"):
    rankings_dir = EN_FIX / "rankings"
    cats = json.loads((EN_FIX / "categories.json").read_text(encoding="utf-8"))
    runs = json.loads((EN_FIX / "runs.json").read_text(encoding="utf-8"))
    models = json.loads((EN_FIX / "models.json").read_text(encoding="utf-8"))
    ov = json.loads((EN_FIX / "overview_the-beatles.json").read_text(encoding="utf-8"))
    routes = {}

    def need_en(p):
        return p.get("language") == "en"

    routes["/runs"] = lambda p, h: _json(runs, etag='"en-runs"') if need_en(p) else _json({"code": "NOT_FOUND"}, 404)
    routes["/categories"] = lambda p, h: _json(cats, etag='"en-cats"') if need_en(p) else _json({"code": "NOT_FOUND"}, 404)
    routes["/models"] = lambda p, h: _json(models) if need_en(p) else _json({"models": []})
    for f in rankings_dir.glob("*.json"):
        body = json.loads(f.read_text(encoding="utf-8"))
        routes[f"/categories/{f.stem}/rankings"] = (lambda b: (lambda p, h: _json(b, etag=f'"en-{b["category"]["key"]}"')))(body)
    if overview_slug:
        routes[f"/entities/{overview_slug}/overview"] = lambda p, h: _json(ov, etag='"en-ov"') if p.get("language") == overview_lang else _json({"code": "NOT_FOUND"}, 404)
    return routes


# --------------------------------------------------------------------------- #
# Upgrade 1 — framing rules
# --------------------------------------------------------------------------- #
class FramingRulesTests(unittest.TestCase):
    def test_portrait_and_near_square_are_contain_any_category(self):
        # Beyoncé's real thumbnail: 900x1200 portrait -> always contain (never slice the forehead)
        self.assertEqual(MEDIA._fit_for(900, 1200, "https://upload.wikimedia.org/x.jpg", "content-music"), "contain")
        self.assertEqual(MEDIA._fit_for(900, 1200, "https://upload.wikimedia.org/x.jpg", "products-vehicles-cars"), "contain")
        # h/w == 0.80 boundary (w/h == 1.25) is still "near-square" -> contain
        self.assertEqual(MEDIA._fit_for(1000, 800, "https://upload.wikimedia.org/x.jpg", "places-travel"), "contain")
        # square
        self.assertEqual(MEDIA._fit_for(800, 800, "https://upload.wikimedia.org/x.jpg", "products-food-coffee"), "contain")

    def test_wide_group_shot_is_contain(self):
        # BTS real thumbnail 960x377 (w/h 2.55) -> contain in any category
        self.assertEqual(MEDIA._fit_for(960, 377, "https://upload.wikimedia.org/bts.jpg", "content-music"), "contain")
        self.assertEqual(MEDIA._fit_for(1200, 700, "https://upload.wikimedia.org/x.jpg", "places-travel"), "contain")  # w/h 1.71 >= 1.65

    def test_landscape_photos_only_use_cover_outside_portrait_categories(self):
        # 1200x800 (w/h 1.5) landscape
        for key in ("content-music", "content-music-pop", "content-film", "people", "people-entertainment", "animals-dogs"):
            self.assertEqual(MEDIA._fit_for(1200, 800, "https://upload.wikimedia.org/x.jpg", key), "contain", key)
        for key in ("products-vehicles-cars", "places-travel", "products-food-coffee", "content-gaming", ""):
            self.assertEqual(MEDIA._fit_for(1200, 800, "https://upload.wikimedia.org/x.jpg", key), "cover", key)

    def test_logo_and_unknown_dimensions_are_contain(self):
        self.assertEqual(MEDIA._fit_for(1200, 800, "https://upload.wikimedia.org/Apple_logo.png", "products-vehicles-cars"), "contain")
        self.assertEqual(MEDIA._fit_for(None, None, "https://upload.wikimedia.org/x.jpg", "places-travel"), "contain")
        self.assertEqual(MEDIA._fit_for(0, 0, "", ""), "contain")
        self.assertEqual(MEDIA._fit_for("abc", "def", "", ""), "contain")

    def test_is_portrait_category(self):
        self.assertTrue(MEDIA.is_portrait_category("people"))
        self.assertTrue(MEDIA.is_portrait_category("people-arts"))
        self.assertTrue(MEDIA.is_portrait_category("content-music"))
        self.assertTrue(MEDIA.is_portrait_category("content-film"))
        self.assertTrue(MEDIA.is_portrait_category("animals-dogs"))
        self.assertFalse(MEDIA.is_portrait_category("products-vehicles-cars"))
        self.assertFalse(MEDIA.is_portrait_category(""))
        self.assertFalse(MEDIA.is_portrait_category(None))

    def test_old_cache_entry_fit_is_upgraded_on_read(self):
        """A v2 cache entry (fit=cover for Beyoncé 900x1200) must return contain under v2.1 rules."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        r = MEDIA.MediaResolver(tmp.name, allow_network=False)
        key = r._key("Beyoncé", "en")
        entry = {
            "name": "Beyoncé",
            "lang": "en",
            "status": "ok",
            "checked_at": 9_999_999_999,
            "result": {
                "url": "https://upload.wikimedia.org/wikipedia/commons/beyonce.jpg",
                "width": 900,
                "height": 1200,
                "fit": "cover",  # stale v2 value
                "title": "Beyoncé",
                "page": "https://en.wikipedia.org/wiki/Beyoncé",
                "credit": "Wikipedia",
                "source": "wikipedia",
            },
        }
        (Path(tmp.name) / f"{key}.json").write_text(json.dumps(entry), encoding="utf-8")
        res = r.lookup("Beyoncé", "en")
        self.assertEqual(res["fit"], "contain")

    def test_image_for_applies_category_and_returns_dims(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        def fetch(url, headers, timeout):
            return 200, json.dumps({"query": {"pages": [{"title": "Landscape Thing", "thumbnail": {"source": "https://upload.wikimedia.org/pic.jpg", "width": 1200, "height": 800}}]}}).encode("utf-8")

        r = MEDIA.MediaResolver(tmp.name, allow_network=True, fetcher=fetch)
        ent = {"name": "Landscape Thing", "slug": "landscape-thing"}
        a = r.image_for(ent, "en", category_key="products-vehicles-cars")
        b = r.image_for(ent, "en", category_key="content-music")
        self.assertEqual(a["fit"], "cover")
        self.assertEqual(b["fit"], "contain")
        self.assertEqual(b["width"], 1200)
        self.assertEqual(b["height"], 800)

    def test_public_bracket_passes_category_to_img_for(self):
        if not HAVE_DATA:
            self.skipTest("no local data")
        info = C.category_info_from_rankings(json.loads((DATA / "rankings" / "places-cafes.json").read_text(encoding="utf-8")))
        br = C.build_bracket(info["rows"], "places-cafes", 42, 5)
        seen = []

        def img_for(ent, lang, category_key=None):
            seen.append(category_key)
            return {"url": "https://upload.wikimedia.org/a.jpg", "width": 900, "height": 1200, "fit": "contain", "credit": "Wikipedia"}

        C.public_bracket(br, info, lang="en", img_for=img_for)
        self.assertTrue(seen)
        self.assertTrue(all(k == "places-cafes" for k in seen))

        # legacy 2-argument img_for keeps working
        def img_for2(ent, lang):
            return {"url": "https://upload.wikimedia.org/a.jpg", "width": 900, "height": 1200, "fit": "contain", "credit": "Wikipedia"}

        pub = C.public_bracket(br, info, lang="en", img_for=img_for2)
        self.assertEqual(pub["matchups"][0]["a"]["img"]["fit"], "contain")

    def test_option_html_framing_classes(self):
        ent_contain = {"name": "Beyoncé", "img": {"src": "https://upload.wikimedia.org/b.jpg", "art": "/api/card-art.svg?x", "fit": "contain", "credit": "Wikipedia"}}
        html = T._option_html(ent_contain, "a", "en")
        self.assertIn('class="option-art has-mat"', html)
        self.assertIn('class="option-img is-contain"', html)
        self.assertNotIn("is-portrait-safe", html)

        ent_cover = {"name": "Toyota Corolla", "img": {"src": "https://upload.wikimedia.org/t.jpg", "art": "/api/card-art.svg?x", "fit": "cover", "credit": "Wikipedia"}}
        html2 = T._option_html(ent_cover, "b", "en")
        self.assertIn('class="option-art"', html2)
        self.assertIn('class="option-img is-portrait-safe"', html2)
        self.assertNotIn("has-mat", html2)

    def test_css_has_mat_frame_and_top_biased_cover(self):
        css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
        self.assertIn(".option-art.has-mat", css)
        self.assertIn(".option-img.is-portrait-safe", css)
        self.assertIn("object-position: center 15%", css)
        self.assertIn(".jury[data-jury-state=\"sealed\"] .juror", css)
        self.assertNotIn("gradient", css.lower())  # archival flat-ink design house rule
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("is-portrait-safe", js)
        self.assertIn("has-mat", js)
        self.assertIn("initJury", js)


# --------------------------------------------------------------------------- #
# Upgrade 2 — AI Jury grounding (pure court.build_ai_jury)
# --------------------------------------------------------------------------- #
def _manual_stats(overview, panel):
    """Recompute each model's stats straight from the raw fixture (independent of court.py)."""
    qs = [q for q in overview["questions"] if isinstance(q.get("models"), list)]
    active = [q for q in qs if str(q.get("status") or "").lower() == "active"]
    used = active or qs
    out = {}
    for m in panel:
        trials = mentions = 0
        w = 0.0
        n = 0
        qm = 0
        for q in used:
            for row in q["models"]:
                if row.get("model_id") == m["model_id"]:
                    t = int(row.get("trials") or 0)
                    k = int(row.get("mentions") or 0)
                    trials += t
                    mentions += k
                    if k > 0 and row.get("mean_rank") is not None:
                        w += float(row["mean_rank"]) * k
                        n += k
                        qm += 1
        # aggregate benchmark from questions[].mean_rank
        out[m["model_id"]] = {
            "trials": trials,
            "mentions": mentions,
            "mean_rank": round(w / n, 2) if n else None,
            "questions_mentioned": qm,
        }
    wsum = 0.0
    wtot = 0
    for q in used:
        mr = q.get("mean_rank")
        if mr is None:
            continue
        tot = sum(int(r.get("mentions") or 0) for r in q["models"])
        if tot:
            wsum += float(mr) * tot
            wtot += tot
    return out, (round(wsum / wtot, 2) if wtot else None), used


class JuryGroundingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.en_ov = json.loads((EN_FIX / "overview_the-beatles.json").read_text(encoding="utf-8"))
        cls.en_models = json.loads((EN_FIX / "models.json").read_text(encoding="utf-8"))["models"]
        cls.ko_ov = json.loads((KO_FIX / "overview_maltese.json").read_text(encoding="utf-8"))
        cls.ko_models = json.loads((KO_FIX / "models.json").read_text(encoding="utf-8"))["models"]

    def test_en_per_model_jury_numbers_come_from_real_rows(self):
        champ = {"slug": "the-beatles", "name": "The Beatles", "rank": 1, "score": 661.9, "total": 2343}
        jury = C.build_ai_jury(champ, {"key": "content-music", "total": 2343}, overview=self.en_ov, models=self.en_models, lang="en", top_entity={"name": "The Beatles", "rank": 1})
        self.assertEqual(jury["grounded"], "per_model")
        panel = C.jury_panel(self.en_models)
        self.assertEqual(len(jury["jurors"]), 6)
        self.assertEqual([j["model_id"] for j in jury["jurors"]], [m["model_id"] for m in panel])
        self.assertEqual([j["name"] for j in jury["jurors"]][0], "Google AI Overviews")  # highest weight first
        expected, agg_rank, used = _manual_stats(self.en_ov, panel)
        self.assertEqual(jury["panel_mean_rank"], agg_rank)
        self.assertEqual(jury["question_count"], len(used))
        tally = {k: 0 for k in C.JURY_STANCE_IDS}
        tally["panel"] = 6
        for j in jury["jurors"]:
            exp = expected[j["model_id"]]
            self.assertTrue(j["has_data"])
            self.assertEqual(j["trials"], exp["trials"])
            self.assertEqual(j["mentions"], exp["mentions"])
            self.assertEqual(j["mean_rank"], exp["mean_rank"])
            self.assertEqual(j["questions_mentioned"], exp["questions_mentioned"])
            self.assertEqual(j["mention_rate_pct"], round(100.0 * exp["mentions"] / exp["trials"], 1))
            # stance: model mean_rank vs the aggregate mean rank published in questions[].mean_rank
            if exp["mentions"] == 0:
                self.assertEqual(j["stance"], "no_mention")
            elif exp["mean_rank"] <= agg_rank:
                self.assertEqual(j["stance"], "backed")
            else:
                self.assertEqual(j["stance"], "dissent")
            tally[j["stance"]] += 1
            # every line quotes that juror's own real figures — never another model's
            self.assertIn(f"{exp['mentions']} of {exp['trials']} trials", j["line"])
            self.assertIn("The Beatles", j["line"])
        self.assertEqual(jury["tally"], tally)
        self.assertEqual(jury["tally"]["backed"], 4)
        self.assertEqual(jury["tally"]["dissent"], 2)
        self.assertIn("4", jury["headline"])
        self.assertIn("6", jury["headline"])
        self.assertEqual(jury["top_question"]["slug"], "greatest-rock-bands-all-time")
        self.assertEqual(jury["top_question"]["inclusion_rate_pct"], 100.0)
        self.assertIn("no juror line is generated or invented", jury["note"].lower())
        for f in ("questions[].models[].trials", "questions[].models[].mentions", "questions[].models[].mean_rank", "models[].weight"):
            self.assertIn(f, jury["source"]["fields"])

    def test_ko_per_model_jury_uses_ko_models_and_korean_copy(self):
        champ = {"slug": "말티즈", "name": "말티즈", "rank": 2, "score": 290.1, "total": 72}
        jury = C.build_ai_jury(champ, {"key": "animals-dogs", "total": 72}, overview=self.ko_ov, models=self.ko_models, lang="ko", top_entity={"name": "푸들", "rank": 1})
        self.assertEqual(jury["grounded"], "per_model")
        names = [j["name"] for j in jury["jurors"]]
        self.assertIn("Naver AI Briefing", names)
        self.assertIn("Naver AI Tab", names)
        self.assertEqual(len(jury["jurors"]), 6)
        panel = C.jury_panel(self.ko_models)
        expected, agg_rank, used = _manual_stats(self.ko_ov, panel)
        self.assertEqual(jury["panel_mean_rank"], agg_rank)
        for j in jury["jurors"]:
            exp = expected[j["model_id"]]
            self.assertEqual(j["mentions"], exp["mentions"])
            self.assertEqual(j["trials"], exp["trials"])
            self.assertEqual(j["mean_rank"], exp["mean_rank"])
            self.assertIn("말티즈", j["line"])
            self.assertIn(f"{exp['trials']}회 중 {exp['mentions']}회", j["line"])
            self.assertRegex(j["line"], r"[가-힣]")
        self.assertEqual(sum(jury["tally"][k] for k in ("backed", "dissent", "no_mention", "no_record")), 6)
        self.assertEqual(jury["tally"]["backed"], 3)
        self.assertEqual(jury["tally"]["dissent"], 3)
        self.assertIn("배심원단", jury["headline"])
        self.assertIn("종합 평균", jury["note"])

    def test_no_per_model_rows_means_every_juror_abstains_and_no_fabricated_score(self):
        # strip the per-model rows: questions keep only aggregate fields
        stripped = json.loads(json.dumps(self.en_ov))
        for q in stripped["questions"]:
            q.pop("models", None)
        champ = {"slug": "the-beatles", "name": "The Beatles", "rank": 1, "score": 661.9, "total": 2343}
        jury = C.build_ai_jury(champ, {"key": "content-music", "total": 2343}, overview=stripped, models=self.en_models, lang="en", top_entity={"name": "The Beatles", "rank": 1})
        self.assertEqual(jury["grounded"], "aggregate")
        self.assertEqual(jury["tally"]["abstain"], 6)
        self.assertEqual(sum(v for k, v in jury["tally"].items() if k != "panel" and k != "abstain"), 0)
        for j in jury["jurors"]:
            self.assertEqual(j["stance"], "abstain")
            self.assertFalse(j["has_data"])
            self.assertIsNone(j["mentions"])
            self.assertIsNone(j["trials"])
            self.assertIsNone(j["mean_rank"])
            self.assertIsNone(j["mention_rate_pct"])
            self.assertIn("abstain", j["line"].lower())
            self.assertIn("aggregate", j["line"].lower())
            self.assertNotIn("trials", j["line"].lower())  # no invented individual-model trial counts
        self.assertIn("no per-model breakdown", jury["headline"].lower())
        self.assertIn("no individual model score is claimed", jury["note"])
        for f in ("questions[].models[].mentions",):
            self.assertIn(f, jury["source"]["fields"])  # field list describes what was looked for

    def test_missing_overview_or_empty_panel_never_crashes(self):
        champ = {"slug": "x", "name": "X", "rank": 5, "score": 10.0, "total": 100}
        jury = C.build_ai_jury(champ, {"key": "places-cafes", "total": 100}, overview=None, models=self.ko_models, lang="ko", top_entity={"name": "Top", "rank": 1})
        self.assertEqual(jury["grounded"], "aggregate")
        self.assertEqual(jury["tally"]["abstain"], 6)
        self.assertIn("종합", jury["headline"])
        # empty panel -> no jurors, render_ai_jury returns "" (no crash)
        jury2 = C.build_ai_jury(champ, {"key": "places-cafes"}, overview=None, models=[], lang="en")
        self.assertTrue(jury2["ok"])
        self.assertEqual(jury2["jurors"], [])
        self.assertEqual(T.render_ai_jury({"lang": "en", "jury": jury2}), "")

    def test_jury_render_en_contains_all_agents_and_no_korean(self):
        champ = {"slug": "the-beatles", "name": "The Beatles", "rank": 1, "score": 661.9, "total": 2343}
        jury = C.build_ai_jury(champ, {"key": "content-music", "total": 2343}, overview=self.en_ov, models=self.en_models, lang="en", top_entity={"name": "The Beatles", "rank": 1})
        html = T.render_ai_jury({"lang": "en", "champion": champ, "jury": jury})
        for needle in ["data-jury", "AI Jury Deliberation", "Run Jury Deliberation", "juror-line", "data-jury-run", "The Beatles", "Google AI Overviews", "Claude Haiku 5.5", "BACKED", "DISSENTED", "aggregate mean rank"]:
            self.assertIn(needle, html, needle)
        self.assertEqual(html.count('class="juror '), 6)
        self.assertNotRegex(html, r"[가-힣]")
        self.assertNotIn("배심원", html)

    def test_jury_render_ko_contains_korean_copy(self):
        champ = {"slug": "말티즈", "name": "말티즈", "rank": 2, "score": 290.1, "total": 72}
        jury = C.build_ai_jury(champ, {"key": "animals-dogs", "total": 72}, overview=self.ko_ov, models=self.ko_models, lang="ko", top_entity={"name": "푸들", "rank": 1})
        html = T.render_ai_jury({"lang": "ko", "champion": champ, "jury": jury})
        for needle in ["AI 배심원단 토론실", "배심원단 평결 열기", "평결 다시 보기", "Naver AI Briefing", "지지", "반대", "종합 평균 순위"]:
            self.assertIn(needle, html, needle)
        self.assertEqual(html.count('class="juror '), 6)


# --------------------------------------------------------------------------- #
# HTTP: verdict + receipt carry the jury; duel/bracket never do
# --------------------------------------------------------------------------- #
@unittest.skipUnless(HAVE_DATA and HAVE_EN and HAVE_KO, "fixtures missing")
class JuryHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.transport = FakeTransport(en_routes("the-beatles", "en"))
        cls.client = GenRankClient(api_key=SENTINEL, cache_dir=cls.tmp.name, fixture_dir=DATA, transport=cls.transport, language="en")
        cls.app = server.make_app(client=cls.client, base_url="http://test.local")
        cls.httpd = server.CourtHTTPServer(("127.0.0.1", 0), cls.app)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.bodies = []

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def req(self, path, method="GET", data=None):
        body = None
        h = {"Accept-Language": "en-US,en;q=0.9"}
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = "application/json"
        r = urllib.request.Request(self.base + path, data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                status, raw = resp.status, resp.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        self.bodies.append(raw)
        return status, raw

    def text(self, path, **kw):
        st, raw = self.req(path, **kw)
        return st, raw.decode("utf-8", "replace")

    def jget(self, path, **kw):
        st, raw = self.req(path, **kw)
        return st, json.loads(raw.decode("utf-8"))

    def _entity_calls(self):
        return [c for c in self.transport.calls if c["path"].startswith("/entities/")]

    def test_blind_stage_never_contains_jury(self):
        # v2.3: the active court section stays blind; the AI jury only appears on the
        # sample receipt of ANOTHER category (and on a finished verdict receipt).
        st, html = self.text("/c/content-music?seed=1&lang=en")
        self.assertEqual(st, 200)
        court_start = html.index('<section class="court" id="court"')
        court_end = html.index("</section>", court_start) + len("</section>")
        court_html = html[court_start:court_end]
        for forbidden in ("data-jury", "AI Jury", "Jury Deliberation", "juror", "data-receipt", "배심원"):
            self.assertNotIn(forbidden, court_html, forbidden)
        # the sample receipt is built from a DIFFERENT category than the active duel
        sample_at = html.index('id="sample-receipt"')
        self.assertNotIn('data-cat="content-music"', html[sample_at : sample_at + 300])
        self.assertIn("SAMPLE VERDICT RECEIPT", html)
        # the bracket API itself stays blind and never calls an entity overview
        before = len(self._entity_calls())
        st, d = self.jget("/api/bracket?category=content-music&seed=1&rounds=5&lang=en")
        self.assertEqual(st, 200)
        blob = json.dumps(d, ensure_ascii=False)
        self.assertNotIn("jury", blob.lower())
        self.assertNotIn("data-jury", blob)
        self.assertEqual(len(self._entity_calls()), before)

    def test_1_verdict_api_builds_per_model_jury_only_after_finish(self):
        before = len(self._entity_calls())
        st, d = self.jget("/api/verdict", method="POST", data={"category": "content-music", "seed": 1, "rounds": 5, "picks": "aaaab", "lang": "en"})
        self.assertEqual(st, 200)
        v = d["verdict"]
        self.assertEqual(v["champion"]["slug"], "the-beatles")
        jury = v["jury"]
        self.assertEqual(jury["grounded"], "per_model")
        self.assertEqual(len(jury["jurors"]), 6)
        self.assertEqual(jury["tally"]["panel"], 6)
        html = d["jury_html"]
        for needle in ["data-jury", "AI Jury Deliberation", "Run Jury Deliberation", "The Beatles", "Google AI Overviews", "Claude Haiku 5.5", "BACKED", "DISSENTED", "questions[].models[]"]:
            self.assertIn(needle, html, needle)
        self.assertNotIn("data-jury", d["receipt_html"])  # jury is its own section, not inside the thermal receipt
        # exactly one entity overview call, authorised by header only
        ent = self._entity_calls()
        self.assertEqual(len(ent), before + 1)
        self.assertEqual(ent[-1]["path"], "/entities/the-beatles/overview")
        self.assertEqual(ent[-1]["params"].get("language"), "en")
        self.assertEqual(ent[-1]["headers"].get("authorization"), "Bearer " + SENTINEL)
        self.assertNotIn(SENTINEL, ent[-1]["url"])

    def test_receipt_ssr_page_renders_jury_and_uses_cache(self):
        st, html = self.text("/r/content-music?seed=1&pick=aaaab&lang=en")
        self.assertEqual(st, 200)
        for needle in ["data-jury", "AI Jury Deliberation", "Run Jury Deliberation", "Google AI Overviews", "data-jury-live", "jury-note"]:
            self.assertIn(needle, html, needle)
        jury_part = html[html.index("<section class=\"jury\""):]
        self.assertNotRegex(jury_part, r"[가-힣]")
        calls = len(self._entity_calls())
        st2, html2 = self.text("/r/content-music?seed=1&pick=aaaab&lang=en")
        self.assertEqual(st2, 200)
        # served from the 30-min jury cache / disk cache -> no extra entity call
        self.assertEqual(len(self._entity_calls()), calls)

    def test_missing_entity_overview_falls_back_to_honest_aggregate_jury(self):
        st, d = self.jget("/api/verdict", method="POST", data={"category": "content-music", "seed": 777, "rounds": 5, "picks": "ababa", "lang": "en"})
        self.assertEqual(st, 200)
        v = d["verdict"]
        self.assertEqual(v["champion"]["slug"], "miles-davis")  # no overview fixture for Miles Davis -> 404
        jury = v["jury"]
        self.assertEqual(jury["grounded"], "aggregate")
        self.assertEqual(jury["tally"]["abstain"], 6)
        self.assertEqual(sum(jury["tally"][k] for k in ("backed", "dissent", "no_mention", "no_record")), 0)
        for j in jury["jurors"]:
            self.assertEqual(j["stance"], "abstain")
            self.assertIsNone(j["mentions"])
        html = d["jury_html"]
        self.assertIn("ABSTAIN", html)
        self.assertIn("no per-model breakdown", html.lower())
        self.assertIn("Miles Davis", html)
        # the aggregate line quotes the real leaderboard rank/total
        self.assertIn(f"#{v['champion']['rank']} of {v['champion']['total']}", html)

    def test_ko_jury_render_via_ssr_style_html(self):
        # Korean copy + Korean model list through the real renderer
        ov = json.loads((KO_FIX / "overview_maltese.json").read_text(encoding="utf-8"))
        models = json.loads((KO_FIX / "models.json").read_text(encoding="utf-8"))["models"]
        champ = {"slug": "말티즈", "name": "말티즈", "rank": 2, "score": 290.13, "total": 72, "entity_path": "/e/말티즈", "genrank_url": "https://www.genrank.com/ko-kr/e/말티즈"}
        info = C.category_info_from_rankings(json.loads((DATA / "rankings" / "animals-dogs.json").read_text(encoding="utf-8")) if (DATA / "rankings" / "animals-dogs.json").exists() else {"category": {"key": "animals-dogs", "name_ko": "강아지"}, "rankings": [], "total": 72}, "ko")
        verdict = {"lang": "ko", "champion": champ, "category": {"key": "animals-dogs", "name": "강아지", "total": 72}, "top_entity": {"name": "푸들", "rank": 1}}
        verdict["jury"] = C.build_ai_jury(champ, info, overview=ov, models=models, lang="ko", top_entity={"name": "푸들", "rank": 1})
        html = T.render_ai_jury(verdict)
        for needle in ["AI 배심원단 토론실", "배심원단 평결 열기", "평결 다시 보기", "Naver AI Briefing", "Naver AI Tab", "GPT-6 Luna", "Claude Haiku 5.5", "지지", "반대"]:
            self.assertIn(needle, html, needle)
        self.assertNotIn("Run Jury Deliberation", html)
        self.assertNotIn("BACKED", html)
        self.assertEqual(html.count('class="juror '), 6)

    def test_zz_no_key_leak_in_any_v21_response(self):
        for raw in self.bodies:
            self.assertNotIn(SENTINEL.encode("utf-8"), raw)
            self.assertNotIn(b"Bearer ", raw)
        for c in self.transport.calls:
            self.assertNotIn(SENTINEL, c["url"])
            if c["headers"].get("authorization"):
                self.assertEqual(c["headers"]["authorization"], "Bearer " + SENTINEL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
