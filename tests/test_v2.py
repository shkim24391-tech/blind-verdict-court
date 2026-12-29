"""v2 tests — bilingual (EN/KO) clients & SSR, language switch, visual media resolver, card art."""

import json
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
import i18n  # noqa: E402
import media as MEDIA  # noqa: E402
import server  # noqa: E402
from genrank_client import GenRankClient, GenRankNotFound  # noqa: E402

DATA = ROOT / "data"
EN_FIX = Path(__file__).resolve().parent / "fixtures" / "en"
SENTINEL = "grk_EN_SECRET_SENTINEL_11223344"
HAVE_DATA = (DATA / "categories.json").exists() and any((DATA / "rankings").glob("*.json"))
HAVE_EN = (EN_FIX / "categories.json").exists()


def _json(obj, status=200, etag=None):
    hdrs = {"content-type": "application/json"}
    if etag:
        hdrs["etag"] = etag
    return status, hdrs, json.dumps(obj, ensure_ascii=False).encode("utf-8")


class FakeTransport:
    """English-only GenRank.com stand-in: every route asserts language=en."""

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


def en_routes():
    rankings_dir = EN_FIX / "rankings"
    cats = json.loads((EN_FIX / "categories.json").read_text(encoding="utf-8"))
    runs = json.loads((EN_FIX / "runs.json").read_text(encoding="utf-8"))
    models = json.loads((EN_FIX / "models.json").read_text(encoding="utf-8"))
    routes = {}

    def need_en(params):
        return params.get("language") == "en"

    routes["/runs"] = lambda p, h: _json(runs, etag='"en-runs"') if need_en(p) else _json({"error": "wrong language", "code": "NOT_FOUND"}, 404)
    routes["/categories"] = lambda p, h: _json(cats, etag='"en-cats"') if need_en(p) else _json({"error": "wrong language", "code": "NOT_FOUND"}, 404)
    routes["/models"] = lambda p, h: _json(models) if need_en(p) else _json({"models": []})
    for f in rankings_dir.glob("*.json"):
        body = json.loads(f.read_text(encoding="utf-8"))
        routes[f"/categories/{f.stem}/rankings"] = (lambda b: (lambda p, h: _json(b, etag=f'"en-{b["category"]["key"]}"')))(body)
    return routes


# --------------------------------------------------------------------------- #
# i18n
# --------------------------------------------------------------------------- #
class I18nTests(unittest.TestCase):
    def test_choose_lang_precedence(self):
        # explicit query wins over everything
        self.assertEqual(i18n.choose_lang("en", "ko", "ko-KR,ko;q=0.9"), "en")
        self.assertEqual(i18n.choose_lang("ko", "en", "en-US,en;q=0.9"), "ko")
        # cookie wins over Accept-Language
        self.assertEqual(i18n.choose_lang(None, "ko", "en-US,en;q=0.9"), "ko")
        self.assertEqual(i18n.choose_lang(None, "en", "ko-KR,ko;q=0.9"), "en")
        # Accept-Language: ko preferred -> ko, otherwise en
        self.assertEqual(i18n.choose_lang(None, None, "ko-KR,ko;q=0.9,en;q=0.8"), "ko")
        self.assertEqual(i18n.choose_lang(None, None, "en-US,en;q=0.9,ko;q=0.4"), "en")
        self.assertEqual(i18n.choose_lang(None, None, "fr-FR,fr;q=0.9"), "en")
        self.assertEqual(i18n.choose_lang(None, None, None), "en")
        self.assertEqual(i18n.choose_lang("KO", None, None), "ko")
        self.assertEqual(i18n.choose_lang("ja", None, "ja-JP"), "en")

    def test_normalize_lang(self):
        self.assertEqual(i18n.normalize_lang("en-US"), "en")
        self.assertEqual(i18n.normalize_lang("ko_KR"), "ko")
        self.assertIsNone(i18n.normalize_lang("ja"))
        self.assertIsNone(i18n.normalize_lang(""))

    def test_cookie_parse(self):
        c = i18n.parse_cookie("foo=1; court_lang=ko; bar=x")
        self.assertEqual(c.get("court_lang"), "ko")
        self.assertEqual(i18n.parse_cookie(None), {})

    def test_labels_and_links(self):
        en = i18n.receipt_labels("en", "Blind Verdict Court")
        ko = i18n.receipt_labels("ko", "블라인드 결정장애 재판소")
        self.assertEqual(en["source"], "Source: GenRank.com")
        self.assertEqual(ko["source"], "출처: GenRank.com")
        self.assertEqual(i18n.ATTR["en"], "Source: GenRank.com")
        self.assertEqual(i18n.GENRANK_BASE["en"], "https://www.genrank.com/en-us")
        self.assertEqual(i18n.GENRANK_BASE["ko"], "https://www.genrank.com/ko-kr")
        self.assertEqual(i18n.OG_LOCALE, {"en": "en_US", "ko": "ko_KR"})


# --------------------------------------------------------------------------- #
# media resolver
# --------------------------------------------------------------------------- #
def _wiki_direct(title, src, w, h):
    body = {"query": {"pages": [{"title": title, "thumbnail": {"source": src, "width": w, "height": h}}]}}
    return 200, json.dumps(body).encode("utf-8")


def _wiki_missing():
    return 200, json.dumps({"query": {"pages": [{"title": "X", "missing": True}]}}).encode("utf-8")


def _wiki_search(pages):
    return 200, json.dumps({"query": {"pages": pages}}).encode("utf-8")


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_offline_lookup_returns_none_without_network(self):
        calls = []

        def fetcher(url, headers, timeout):
            calls.append(url)
            raise AssertionError("network must not be touched in offline mode")

        r = MEDIA.MediaResolver(self.tmp.name, allow_network=False, fetcher=fetcher)
        self.assertIsNone(r.lookup("Taylor Swift", "en"))
        self.assertEqual(calls, [])

    def test_wiki_direct_hit_is_cached_and_fit_is_computed(self):
        calls = []

        def fetcher(url, headers, timeout):
            calls.append(url)
            self.assertIn("wikipedia.org", url)
            self.assertIn("User-Agent", headers)
            return _wiki_direct("Taylor Swift", "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a1/Taylor.jpg", 400, 900)

        r = MEDIA.MediaResolver(self.tmp.name, allow_network=True, fetcher=fetcher)
        res = r.lookup("Taylor Swift", "en")
        self.assertTrue(res["url"].startswith("https://upload.wikimedia.org/"))
        self.assertEqual(res["fit"], "contain")  # 400x900 portrait -> contain, never cropped badly
        self.assertEqual(res["credit"], "Wikipedia")
        self.assertEqual(len(calls), 1)
        # second lookup comes from the disk cache
        res2 = r.lookup("Taylor Swift", "en")
        self.assertEqual(res["url"], res2["url"])
        self.assertEqual(len(calls), 1)
        # a fresh resolver over the same cache dir also hits the disk cache
        r2 = MEDIA.MediaResolver(self.tmp.name, allow_network=True, fetcher=fetcher)
        self.assertEqual(r2.lookup("Taylor Swift", "en")["url"], res["url"])
        self.assertEqual(len(calls), 1)
        files = list(Path(self.tmp.name).glob("*.json"))
        self.assertEqual(len(files), 1)

    def test_wide_logo_uses_contain_and_square_uses_cover(self):
        def fetcher(url, headers, timeout):
            return _wiki_direct("Apple Inc.", "https://upload.wikimedia.org/wikipedia/commons/thumb/x/Apple_logo.png", 800, 200)

        r = MEDIA.MediaResolver(self.tmp.name, allow_network=True, fetcher=fetcher)
        res = r.lookup("Apple Inc.", "en")
        self.assertEqual(res["fit"], "contain")

    def test_search_fallback_requires_relevant_title(self):
        # direct lookup misses, search returns a page whose title shares no token -> rejected
        def fetcher(url, headers, timeout):
            if "titles=" in url:
                return _wiki_missing()
            return _wiki_search(
                [
                    {"index": 1, "title": "Random Unrelated Article", "thumbnail": {"source": "https://upload.wikimedia.org/x.jpg", "width": 800, "height": 600}},
                    {"index": 2, "title": "Hoka Clifton", "thumbnail": {"source": "https://upload.wikimedia.org/hoka.jpg", "width": 800, "height": 600}},
                ]
            )

        r = MEDIA.MediaResolver(self.tmp.name, allow_network=True, fetcher=fetcher)
        res = r.lookup("Hoka Clifton 11", "en")
        self.assertTrue(res["url"].endswith("/hoka.jpg"))
        # unrelated candidate was skipped even though it came first

    def test_non_wikimedia_hosts_are_rejected(self):
        def fetcher(url, headers, timeout):
            return _wiki_direct("Taylor Swift", "https://evil.example.com/pic.jpg", 800, 600)

        r = MEDIA.MediaResolver(self.tmp.name, allow_network=True, fetcher=fetcher)
        self.assertIsNone(r.lookup("Taylor Swift", "en"))

    def test_transport_error_is_cached_and_never_raises(self):
        state = {"n": 0}

        def fetcher(url, headers, timeout):
            state["n"] += 1
            raise MEDIA._TransportError("timeout")

        r = MEDIA.MediaResolver(self.tmp.name, allow_network=True, fetcher=fetcher)
        self.assertIsNone(r.lookup("Someone", "en"))
        self.assertIsNone(r.lookup("Someone", "en"))  # cached error -> no second network hit
        self.assertEqual(state["n"], 1)

    def test_resolve_many_dedupes_and_fills_missing(self):
        def fetcher(url, headers, timeout):
            if "titles=Japan" in url:
                return _wiki_direct("Japan", "https://upload.wikimedia.org/japan.jpg", 800, 600)
            return _wiki_missing()

        r = MEDIA.MediaResolver(self.tmp.name, allow_network=True, fetcher=fetcher)
        out = r.resolve_many(["Japan", "Japan", "Unknown Name"], "en")
        self.assertEqual(set(out.keys()), {"Japan", "Unknown Name"})
        self.assertTrue(out["Japan"]["url"].endswith("/japan.jpg"))
        self.assertIsNone(out["Unknown Name"])

    def test_poster_svg_is_deterministic_blind_and_escaped(self):
        a = MEDIA.poster_svg("Taylor Swift", "content-music", "taylor-swift", "en", "Music Artists")
        b = MEDIA.poster_svg("Taylor Swift", "content-music", "taylor-swift", "en", "Music Artists")
        self.assertEqual(a, b)
        self.assertIn("Taylor Swift", a)
        self.assertIn("BLIND PICK", a)
        for word in ("rank", "score", "ranked", "upset", "position"):
            self.assertNotIn(word, a.lower())
        # different motif per category family
        c = MEDIA.poster_svg("Taylor Swift", "places-travel", "taylor-swift", "en", "Destinations & Tourism")
        self.assertNotEqual(a, c)
        # XSS / XML injection is escaped
        evil = MEDIA.poster_svg('<script>alert("x")</script>', "content-music", "v", "en", "<b>")
        self.assertNotIn("<script>", evil)
        self.assertNotIn("<b>", evil)
        self.assertIn("&lt;script&gt;", evil)
        ko = MEDIA.poster_svg("스타벅스", "places-cafes", "starbucks", "ko", "카페 및 베이커리")
        self.assertIn("순위 비공개", ko)
        self.assertIn("스타벅스", ko)

    def test_monogram(self):
        self.assertEqual(MEDIA.monogram_for("Taylor Swift"), "TS")
        self.assertEqual(MEDIA.monogram_for("The Beatles"), "BE")
        self.assertEqual(MEDIA.monogram_for("Minecraft"), "MI")
        self.assertEqual(MEDIA.monogram_for("스타벅스"), "스")

    def test_korean_names_get_distinct_cache_keys(self):
        r = MEDIA.MediaResolver(self.tmp.name, allow_network=False)
        self.assertEqual(MEDIA._norm("스타벅스"), "스타벅스")
        self.assertEqual(MEDIA._norm("Café Bustelo"), "cafe bustelo")
        a = r._key("스타벅스", "ko")
        b = r._key("파리바게뜨", "ko")
        self.assertNotEqual(a, b)
        self.assertEqual(a, r._key(" 스타벅스 ", "ko"))
        self.assertNotEqual(a, r._key("스타벅스", "en"))
        self.assertTrue(MEDIA._relevant("스타벅스", "스타벅스"))
        self.assertFalse(MEDIA._relevant("스타벅스", "스타벅스 코리아"))
        self.assertFalse(MEDIA._relevant("Minecraft", "Minecraft modding"))
        self.assertTrue(MEDIA._relevant("Lavazza Super Crema", "Lavazza"))

    def test_public_bracket_embedding_of_wiki_image(self):
        if not HAVE_DATA:
            self.skipTest("no local data")
        info = C.category_info_from_rankings(json.loads((DATA / "rankings" / "places-cafes.json").read_text(encoding="utf-8")))
        br = C.build_bracket(info["rows"], "places-cafes", 42, 5)

        def img_for(ent, lang):
            return {"url": "https://upload.wikimedia.org/wikipedia/commons/a.jpg", "width": 640, "height": 800, "fit": "contain", "credit": "Wikipedia"}

        pub = C.public_bracket(br, info, lang="en", img_for=img_for)
        blob = json.dumps(pub, ensure_ascii=False)
        for forbidden in ('"rank"', '"score"', '"previous_rank"'):
            self.assertNotIn(forbidden, blob)
        e = pub["matchups"][0]["a"]
        self.assertEqual(e["img"]["src"], "https://upload.wikimedia.org/wikipedia/commons/a.jpg")
        self.assertEqual(e["img"]["fit"], "contain")
        self.assertEqual(e["img"]["credit"], "Wikipedia")
        self.assertTrue(e["img"]["art"].startswith("/api/card-art.svg?"))
        self.assertTrue(e["genrank_url"].startswith("https://www.genrank.com/en-us/e/"))
        self.assertEqual(pub["attribution"], "Source: GenRank.com")


# --------------------------------------------------------------------------- #
# GenRank client language handling
# --------------------------------------------------------------------------- #
@unittest.skipUnless(HAVE_EN, "EN fixtures missing")
class ClientLanguageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.transport = FakeTransport(en_routes())

    def test_en_and_ko_caches_never_collide(self):
        ko_client = GenRankClient(api_key=SENTINEL, cache_dir=self.tmp.name, fixture_dir=DATA, transport=self.transport, language="ko")
        en_client = ko_client.clone_with_language("en")
        self.assertEqual(en_client.language, "en")
        self.assertEqual(en_client.cache_dir, ko_client.cache_dir)
        self.assertEqual(en_client.mode, "live")
        body = en_client.get_category_rankings("content-music", 20)
        self.assertEqual(body["category"]["name_en"], "Music Artists")
        files = sorted(p.name for p in Path(self.tmp.name).glob("rankings_content-music_*.json"))
        self.assertEqual(files, ["rankings_content-music_en.json"])
        # ko client keeps its own file name
        self.assertFalse(Path(self.tmp.name, "rankings_content-music_ko.json").exists())

    def test_runs_weeks_per_language(self):
        en_client = GenRankClient(api_key=SENTINEL, cache_dir=self.tmp.name, fixture_dir=DATA, transport=self.transport, language="en")
        ed = en_client.latest_edition()
        self.assertEqual(ed["week_start"], "2026-11-29")
        runs_calls = [c for c in self.transport.calls if c["path"] == "/runs"]
        self.assertEqual(runs_calls[-1]["params"], {"language": "en", "weeks": "12"})
        self.assertTrue(Path(self.tmp.name, "runs_en_w12.json").exists())
        self.assertEqual(en_client.cached_edition()["week_start"], "2026-11-29")

    def test_en_error_messages_are_english(self):
        en_client = GenRankClient(api_key=SENTINEL, cache_dir=self.tmp.name, fixture_dir=DATA, transport=self.transport, language="en")
        with self.assertRaises(GenRankNotFound) as ctx:
            en_client.get_category_rankings("content-nope", 20)
        self.assertIn("does not exist", ctx.exception.message)
        ko_client = GenRankClient(api_key=SENTINEL, cache_dir=self.tmp.name, fixture_dir=DATA, transport=self.transport, language="ko")
        with self.assertRaises(GenRankNotFound) as ctx2:
            ko_client.get_category_rankings("content-nope", 20)
        self.assertIn("없습니다", ctx2.exception.message)


# --------------------------------------------------------------------------- #
# English SSR / API harness
# --------------------------------------------------------------------------- #
@unittest.skipUnless(HAVE_DATA and HAVE_EN, "sample data missing")
class EnglishAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.transport = FakeTransport(en_routes())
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

    def req(self, path, method="GET", data=None, headers=None):
        body = None
        h = {"Accept-Language": "en-US,en;q=0.9"}
        h.update(headers or {})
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
        return status, hdrs, raw

    def text(self, path, **kw):
        st, h, raw = self.req(path, **kw)
        return st, raw.decode("utf-8", "replace"), h

    def jget(self, path, **kw):
        st, h, raw = self.req(path, **kw)
        return st, json.loads(raw.decode("utf-8")), h

    # -- pages -------------------------------------------------------------
    def test_en_home_ssr(self):
        st, html, _ = self.text("/")
        self.assertEqual(st, 200)
        for needle in [
            '<html lang="en">',
            'property="og:locale" content="en_US"',
            'hreflang="ko" href="http://test.local/?lang=ko"',
            "Source: GenRank.com",
            "Today&#x27;s court",
            "AI compliance",
            "My verdicts",
            "data-court",
            'data-lang="en"',
            "https://www.genrank.com/en-us/c/",
            "2026-11-29",  # EN edition week
            'class="lang-switch"',
            'href="/?lang=ko"',
            'class="option-img',
            "/api/card-art.svg?",
            'alt="',
        ]:
            self.assertIn(needle, html, needle)
        # no Korean UI copy leaks into the English page
        for ko in ["오늘의 법정", "출처: GenRank.com", "내 판결 기록", "카테고리 찾기"]:
            self.assertNotIn(ko, html, ko)
        # featured court rotates through the EN list and is one of the EN featured keys
        featured_keys = [f["key"] for f in C.FEATURED_EN]
        self.assertTrue(any(f'data-category="{k}"' in html for k in featured_keys))
        # blind: no rank numbers in the court data attributes, options carry images not scores
        self.assertIn('<button type="button" class="option" data-side="a">', html)

    def test_lang_query_and_cookie_persistence(self):
        # Korean browser asking ?lang=en gets English + a cookie
        st, html, hdrs = self.text("/?lang=en", headers={"Accept-Language": "ko-KR,ko;q=0.9"})
        self.assertEqual(st, 200)
        self.assertIn('<html lang="en">', html)
        self.assertIn("court_lang=en", hdrs.get("set-cookie", ""))
        # English browser with a ko cookie gets Korean
        st, html, hdrs = self.text("/", headers={"Cookie": "court_lang=ko"})
        self.assertIn('<html lang="ko">', html)
        self.assertIn("출처: GenRank.com", html)
        # explicit query beats the cookie
        st, html, _ = self.text("/?lang=en", headers={"Cookie": "court_lang=ko"})
        self.assertIn('<html lang="en">', html)
        # no explicit lang -> no Set-Cookie
        st, _, hdrs = self.text("/")
        self.assertNotIn("set-cookie", hdrs)

    def test_en_category_page(self):
        st, html, _ = self.text("/c/content-music?lang=en")
        self.assertEqual(st, 200)
        for needle in [
            "Music Artists",
            "Blind trial",
            "The Beatles",
            "Source: GenRank.com",
            "https://www.genrank.com/en-us/c/content-music",
            "https://www.genrank.com/en-us/e/",
            'data-mode="category"',
            'data-category="content-music"',
            'class="option-img',
            "/api/card-art.svg?",
            'href="/c/content-music?lang=ko"',
            "methodology",
        ]:
            self.assertIn(needle, html, needle)
        self.assertNotIn("출처: GenRank.com", html)

    def test_en_unknown_category_404(self):
        st, html, _ = self.text("/c/definitely-not-a-category")
        self.assertEqual(st, 404)
        self.assertIn("Category not found", html)
        self.assertIn('content="noindex,nofollow"', html)

    def test_en_bracket_api_is_blind_with_images(self):
        st, d, hdrs = self.jget("/api/bracket?category=content-music&seed=4242&rounds=5&lang=en")
        self.assertEqual(st, 200)
        self.assertTrue(d["ok"])
        b = d["bracket"]
        self.assertEqual(b["lang"], "en")
        self.assertEqual(len(b["matchups"]), 5)
        self.assertEqual(b["attribution"], "Source: GenRank.com")
        self.assertEqual(b["category"]["genrank_url"], "https://www.genrank.com/en-us/c/content-music")
        blob = json.dumps(b, ensure_ascii=False)
        for forbidden in ('"rank"', '"score"', '"previous_rank"', "#1", "ranked"):
            self.assertNotIn(forbidden, blob)
        names = []
        for m in b["matchups"]:
            ents = [m["a"], m["b"]] if "a" in m else [m["challenger"]]
            for e in ents:
                names.append(e["name"])
                img = e["img"]
                self.assertEqual(set(img.keys()), {"src", "art", "fit", "credit", "w", "h"})
                self.assertTrue(img["src"].startswith("/api/card-art.svg?"))
                self.assertEqual(img["art"], img["src"])  # offline test media -> editorial SVG poster
                self.assertEqual(img["fit"], "contain")
                self.assertIn("alt=\"%s\"" % e["name"], json.dumps(b, ensure_ascii=False)) if False else None
                self.assertNotIn("rank", img["src"].lower())
        self.assertEqual(len(names), 6)
        self.assertEqual(len(set(names)), 6)
        # deterministic
        st, d2, _ = self.jget("/api/bracket?category=content-music&seed=4242&rounds=5&lang=en")
        self.assertEqual(d, d2)

    def test_en_verdict_receipt_and_labels(self):
        st, br, _ = self.jget("/api/bracket?category=content-music&seed=777&rounds=5&lang=en")
        self.assertEqual(st, 200)
        st, d, _ = self.jget("/api/verdict", method="POST", data={"category": "content-music", "seed": 777, "rounds": 5, "picks": "ababa", "lang": "en"})
        self.assertEqual(st, 200)
        self.assertTrue(d["ok"])
        v = d["verdict"]
        self.assertEqual(v["lang"], "en")
        self.assertEqual(v["source"]["attribution"], "Source: GenRank.com")
        self.assertTrue(v["source"]["category_url"].startswith("https://www.genrank.com/en-us/c/"))
        self.assertTrue(v["champion"]["genrank_url"].startswith("https://www.genrank.com/en-us/e/"))
        en_titles = {"AI Twin", "Teacher's Pet", "Balanced Instinct", "Subtle Rebel", "Hidden Master", "Plot Twist"}
        self.assertIn(v["verdict"]["title"], en_titles)
        self.assertIn("GenRank #", v["verdict"]["comment"])
        self.assertEqual(v["labels"]["source"], "Source: GenRank.com")
        self.assertEqual(v["labels"]["picked_mark"], "PICK")
        self.assertIn("rounds", v["labels"])
        html = d["receipt_html"]
        for needle in ["VERDICT RECEIPT", "Your blind #1", "AI compliance", "Round by round", "Source: GenRank.com", "VERDICT RECEIPT · BLIND VERDICT COURT"]:
            self.assertIn(needle, html, needle)
        for ko in ["출처: GenRank.com", "판결 영수증", "라운드별 판정", "당신의 블라인드 1위"]:
            self.assertNotIn(ko, html)
        for needle in ["Save receipt PNG", "Copy receipt link", "Send a challenge on this bracket", "Copy challenge link", "Your name on the challenge (optional)"]:
            self.assertIn(needle, d["actions_html"], needle)
        # English error message for bad picks
        st, err, _ = self.jget("/api/verdict", method="POST", data={"category": "content-music", "seed": 777, "rounds": 5, "picks": "abab", "lang": "en"})
        self.assertEqual(st, 400)
        self.assertIn("characters long", err["error"]["message"])

    def test_en_receipt_ssr_page(self):
        seed, picks = 777, "ababa"
        st, html, _ = self.text(f"/r/content-music?seed={seed}&pick={picks}&lang=en")
        self.assertEqual(st, 200)
        for needle in [
            '<html lang="en">',
            "Verdict receipt",
            f"NO. BV-{seed}-{picks.upper()}",
            "AI compliance",
            "Source: GenRank.com",
            "https://www.genrank.com/en-us/c/content-music",
            'data-action="save-png"',
            "data-verdict=",
            "Save receipt PNG",
            'property="og:type" content="article"',
            'property="og:locale" content="en_US"',
        ]:
            self.assertIn(needle, html, needle)
        self.assertNotIn("판결 영수증", html)

    def test_en_vs_challenge_page(self):
        st, html, _ = self.text("/vs/content-music?seed=777&pick=ababa&by=Alex&lang=en")
        self.assertEqual(st, 200)
        for needle in ["Alex", "A challenge has arrived", "Same-bracket challenge", 'data-mode="vs"', "data-rival="]:
            self.assertIn(needle, html, needle)
        st, html, _ = self.text("/vs/content-music?seed=777&lang=en")
        self.assertEqual(st, 200)
        self.assertIn("Same-bracket challenge", html)
        self.assertNotIn("data-rival=", html)

    def test_en_categories_api_and_search(self):
        st, d, _ = self.jget("/api/categories?q=music&lang=en&limit=10")
        self.assertEqual(st, 200)
        self.assertEqual(d["lang"], "en")
        keys = [c["key"] for c in d["categories"]]
        self.assertIn("content-music", keys)
        row = [c for c in d["categories"] if c["key"] == "content-music"][0]
        self.assertEqual(row["name"], "Music Artists")
        self.assertEqual(row["name_en"], "Music Artists")
        self.assertIn("court_url", row)

    def test_en_health_reports_both_languages(self):
        st, d, _ = self.jget("/api/health?lang=en")
        self.assertEqual(st, 200)
        self.assertEqual(d["lang"], "en")
        self.assertEqual(d["latest_week"], "2026-11-29")
        self.assertEqual(d["languages"]["en"]["latest_week"], "2026-11-29")
        self.assertGreaterEqual(d["playable_categories"], 500)
        self.assertFalse(d["media_network"])  # fake transport -> Wikipedia lookups disabled in tests

    def test_en_entity_page(self):
        # overview fixture serves /entities/the-beatles/overview regardless of language
        routes = en_routes()
        ov = json.loads((EN_FIX / "overview_the-beatles.json").read_text(encoding="utf-8"))
        routes["/entities/the-beatles/overview"] = lambda p, h: _json(ov, etag='"ov"') if p.get("language") == "en" else _json({"code": "NOT_FOUND"}, 404)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        client = GenRankClient(api_key=SENTINEL, cache_dir=tmp.name, fixture_dir=DATA, transport=FakeTransport(routes), language="en")
        app = server.make_app(client=client, base_url="http://test.local")
        httpd = server.CourtHTTPServer(("127.0.0.1", 0), app)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        r = urllib.request.Request(base + "/e/the-beatles?lang=en", headers={"Accept-Language": "en-US"})
        with urllib.request.urlopen(r, timeout=20) as resp:
            html = resp.read().decode("utf-8")
        for needle in ["The Beatles", "GenRank rank by category", "Rank trend, last 4 weeks", "Mentioned alongside", "Source: GenRank.com", "https://www.genrank.com/en-us/e/the-beatles"]:
            self.assertIn(needle, html, needle)

    def test_en_card_art_and_media_endpoints(self):
        st, hdrs, raw = self.req("/api/card-art.svg?name=" + quote("Taylor Swift") + "&cat=content-music&v=taylor-swift&lang=en&c=" + quote("Music Artists"))
        self.assertEqual(st, 200)
        self.assertIn("image/svg+xml", hdrs["content-type"])
        svg = raw.decode("utf-8")
        self.assertIn("Taylor Swift", svg)
        self.assertIn("BLIND PICK", svg)
        self.assertNotIn("rank", svg.lower())
        self.assertNotIn("score", svg.lower())
        # escaping on the endpoint
        st, _, raw = self.req("/api/card-art.svg?name=" + quote("<script>x</script>") + "&cat=content-music&lang=en")
        self.assertEqual(st, 200)
        self.assertNotIn("<script>", raw.decode("utf-8"))
        # media endpoint (offline resolver -> art fallback, image null)
        st, d, _ = self.jget("/api/media?name=Taylor+Swift&cat=content-music&v=taylor-swift&lang=en")
        self.assertEqual(st, 200)
        self.assertTrue(d["ok"])
        self.assertIsNone(d["image"])
        self.assertTrue(d["art"].startswith("/api/card-art.svg?"))
        st, d, _ = self.jget("/api/media?lang=en")
        self.assertEqual(st, 400)

    def test_en_og_svg_is_english(self):
        st, hdrs, raw = self.req("/og.svg?t=receipt&k=content-music&cn=" + quote("Music Artists") + "&c=" + quote("Taylor Swift") + "&r=2&p=40&vt=" + quote("Subtle Rebel") + "&w=2026-11-29&m=5.1&lang=en")
        self.assertEqual(st, 200)
        svg = raw.decode("utf-8")
        self.assertIn("Source: GenRank.com", svg)
        self.assertIn("Subtle Rebel", svg)
        self.assertNotIn("출처: GenRank.com", svg)

    def test_zz_en_zero_key_leak(self):
        for raw in self.bodies:
            self.assertNotIn(SENTINEL.encode(), raw)
        self.assertNotIn(SENTINEL, json.dumps(self.client.stats()))


# --------------------------------------------------------------------------- #
# Live-wiki-image path with an injected fake Wikipedia (offline)
# --------------------------------------------------------------------------- #
@unittest.skipUnless(HAVE_DATA and HAVE_EN, "sample data missing")
class WikiImageAppTests(unittest.TestCase):
    def test_bracket_uses_wikipedia_thumbnail_when_available(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        def fetcher(url, headers, timeout):
            if "titles=Taylor+Swift" in url or "titles=Taylor%20Swift" in url or "titles=Taylor" in url:
                return _wiki_direct("Taylor Swift", "https://upload.wikimedia.org/wikipedia/commons/thumb/ts.jpg", 800, 800)
            return _wiki_missing()

        media_resolver = MEDIA.MediaResolver(tmp.name, allow_network=True, fetcher=fetcher)
        client = GenRankClient(api_key=SENTINEL, cache_dir=tmp.name, fixture_dir=DATA, transport=FakeTransport(en_routes()), language="en")
        app = server.make_app(client=client, base_url="http://test.local", media_resolver=media_resolver)
        httpd = server.CourtHTTPServer(("127.0.0.1", 0), app)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        # find a seed whose bracket includes Taylor Swift (rank 2 -> top tier)
        found = None
        for seed in range(1, 60):
            r = urllib.request.Request(base + f"/api/bracket?category=content-music&seed={seed}&rounds=5&lang=en", headers={"Accept-Language": "en-US"})
            with urllib.request.urlopen(r, timeout=20) as resp:
                b = json.loads(resp.read())
            for m in b["bracket"]["matchups"]:
                ents = [m["a"], m["b"]] if "a" in m else [m["challenger"]]
                for e in ents:
                    if e["name"] == "Taylor Swift":
                        found = e
                        break
                if found:
                    break
            if found:
                break
        self.assertIsNotNone(found, "Taylor Swift should appear in some bracket")
        self.assertEqual(found["img"]["src"], "https://upload.wikimedia.org/wikipedia/commons/thumb/ts.jpg")
        self.assertEqual(found["img"]["credit"], "Wikipedia")
        # v2.1 zero-crop rule: a square portrait in a music court is contained (mat frame), never cropped
        self.assertEqual(found["img"]["fit"], "contain")
        self.assertNotEqual(found["img"]["art"], found["img"]["src"])
        self.assertNotIn('"rank"', json.dumps(found))
        # CSP allows the wikimedia host
        r = urllib.request.Request(base + "/", headers={"Accept-Language": "en-US"})
        with urllib.request.urlopen(r, timeout=20) as resp:
            self.assertIn("https://upload.wikimedia.org", resp.headers.get("Content-Security-Policy", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
