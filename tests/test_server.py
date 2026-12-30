"""Integration tests for server.py — SSR meta/OG/source links, JSON API, errors, cache, zero key leakage.

Every HTTP request in this suite goes through an in-memory FakeTransport, so no
real GenRank.com quota is used. A fake sentinel key is injected and asserted to
never appear in any response body or header.
"""

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import court as C  # noqa: E402
import og as OG  # noqa: E402
import server  # noqa: E402
from genrank_client import GenRankClient  # noqa: E402

DATA = ROOT / "data"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SENTINEL = "grk_TEST_SECRET_SENTINEL_9f8e7d6c5b4a"
HAVE_DATA = (DATA / "categories.json").exists() and any((DATA / "rankings").glob("*.json"))
FEATURED_KEYS = ["places-cafes", "content-tv-kdramas", "services-restaurant-brands", "animals-dogs", "products-health-sleep", "software-ecommerce-secondhand"]


def _json(obj, status=200, etag=None, extra=None):
    hdrs = {"content-type": "application/json"}
    if etag:
        hdrs["etag"] = etag
    if extra:
        hdrs.update(extra)
    return status, hdrs, json.dumps(obj, ensure_ascii=False).encode("utf-8")


class FakeTransport:
    """In-memory stand-in for the GenRank.com API v2 server."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, headers, timeout=15):
        parts = urlsplit(url)
        path = parts.path
        if path.startswith("/api/v2"):
            path = path[len("/api/v2"):]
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


def base_routes(week="2026-12-27"):
    runs = {
        "meta": {"api_version": "v2", "language": "ko"},
        "runs": [
            {"id": "r1", "week_start": week, "scope": "national", "language": "ko", "status": "completed", "questions_total": 500, "questions_completed": 500},
            {"id": "r0", "week_start": "2026-12-20", "scope": "national", "language": "ko", "status": "completed"},
            {"id": "r2", "week_start": week, "scope": "national", "language": "ko", "status": "failed"},
        ],
    }
    routes = {
        "/runs": lambda p, h: _json(runs, etag='"etag-runs"'),
        "/categories": lambda p, h: _json(json.loads((DATA / "categories.json").read_text(encoding="utf-8")), etag='"etag-cats"'),
        "/models": lambda p, h: _json({"models": [{"name": "GPT-6 Luna"}, {"name": "Claude Haiku 5.5"}, {"name": "Naver AI Briefing"}]}),
    }
    for key in FEATURED_KEYS:
        body = json.loads((DATA / "rankings" / f"{key}.json").read_text(encoding="utf-8"))
        routes[f"/categories/{key}/rankings"] = (lambda b: (lambda p, h: _json(b, etag=f'"etag-{b["category"]["key"]}"')))(body)
    overview = json.loads((FIXTURES / "overview_sample.json").read_text(encoding="utf-8"))
    routes["/entities/스타벅스/overview"] = lambda p, h: _json(overview, etag='"etag-starbucks"')
    qres = json.loads((FIXTURES / "question_sample.json").read_text(encoding="utf-8"))
    routes["/questions/cafes-best-general/results"] = lambda p, h: _json(qres, etag='"etag-q"')
    return routes


class AppHarness(unittest.TestCase):
    routes_factory = staticmethod(base_routes)
    revalidate_seconds = 1800
    api_key = SENTINEL

    @classmethod
    def setUpClass(cls):
        if not HAVE_DATA:
            raise unittest.SkipTest("로컬 샘플 데이터(data/)가 없어 건너뜁니다 — README의 로컬 샘플 안내 참고")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.transport = FakeTransport(cls.routes_factory())
        cls.client = GenRankClient(
            api_key=cls.api_key,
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
        # KO harness: behave like a Korean browser unless a test overrides it.
        h.setdefault("Accept-Language", "ko-KR,ko;q=0.9")
        if data is not None:
            if isinstance(data, (dict, list)):
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                h.setdefault("Content-Type", "application/json")
            elif isinstance(data, str):
                body = data.encode("utf-8")
            else:
                body = data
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

    # ------------------------------------------------------------------ #
    # SSR pages
    # ------------------------------------------------------------------ #
    def test_home_ssr_meta_and_source_links(self):
        st, html = self.text("/")
        self.assertEqual(st, 200)
        for needle in [
            '<html lang="ko">',
            "<title>",
            'name="description"',
            'property="og:title"',
            'property="og:description"',
            'property="og:image" content="http://test.local/og.png?',
            'property="og:url" content="http://test.local/"',
            'rel="canonical" href="http://test.local/"',
            'name="twitter:card" content="summary_large_image"',
            "출처: GenRank.com",
            "https://www.genrank.com/ko-kr/c/",
            "2026-12-27",
            "v7.3",
            "data-court",
            "data-seed=",
            'data-rounds="5"',
            'data-mode="home"',
            "오늘의 법정",
            "AI 순응도",
            "내 판결 기록",
        ]:
            self.assertIn(needle, html, needle)
        # the featured court rotates by KST day-of-year
        pick = C.FEATURED[C.kst_now().timetuple().tm_yday % len(C.FEATURED)]
        self.assertIn(f'data-category="{pick["key"]}"', html)
        self.assertIn(f"/c/{pick['key']}", html)
        # blind first round: names are rendered server-side, ranks are not in the court payload
        self.assertIn('<button type="button" class="option" data-side="a">', html)
        # quick chips for all featured courts + category search block
        for key in FEATURED_KEYS:
            self.assertIn(f'href="/c/{key}"', html)
        self.assertIn("data-cat-search", html)
        # «출처: GenRank.com» is contiguous visible text in the footer (not only an attribute)
        self.assertIn(">출처: GenRank.com</a>", html)

    def test_category_ssr_meta_and_content(self):
        st, html = self.text("/c/places-cafes")
        self.assertEqual(st, 200)
        for needle in [
            "카페 및 베이커리",
            "블라인드 재판",
            'rel="canonical" href="http://test.local/c/places-cafes"',
            'property="og:image" content="http://test.local/og.png?',
            "t=category",
            "https://www.genrank.com/ko-kr/c/places-cafes",
            "https://www.genrank.com/ko-kr/e/",
            "컴포즈커피",
            "2026-12-27",
            "v7.3",
            'data-mode="category"',
            'data-category="places-cafes"',
            "/e/",
            "출처: GenRank.com",
            "방법론",
        ]:
            self.assertIn(needle, html, needle)
        self.assertIn("<h1", html)

    def test_category_unknown_returns_clean_404(self):
        st, html = self.text("/c/definitely-not-a-category")
        self.assertEqual(st, 404)
        self.assertIn("그런 카테고리가 없습니다", html)
        self.assertIn('name="robots" content="noindex,nofollow"', html)
        self.assertIn("재판소 홈", html)

    def test_level1_root_shows_children(self):
        st, html = self.text("/c/products")
        self.assertEqual(st, 200)
        self.assertIn("court-static", html)
        self.assertIn("하위 카테고리", html)
        self.assertGreater(html.count('href="/c/products-'), 3)

    def test_entity_ssr_page(self):
        st, html = self.text("/e/" + quote("스타벅스"))
        self.assertEqual(st, 200)
        for needle in [
            "스타벅스",
            "카테고리별 GenRank 순위",
            "최근 4주 순위 추이",
            "함께 언급된 브랜드",
            "자주 나오는 질문",
            "https://www.genrank.com/ko-kr/e/",
            "출처:",
            "GenRank.com",
            "측정 주",
            'rel="canonical" href="http://test.local/e/',
            "t=entity",
            "블라인드 재판 시작",
            "/c/products-food-coffee",
            "/q/cafes-best-general",
        ]:
            self.assertIn(needle, html, needle)

    def test_entity_404_and_410(self):
        st, html = self.text("/e/" + quote("없는브랜드"))
        self.assertEqual(st, 404)
        self.assertIn("찾을 수 없습니다", html)
        self.assertIn('content="noindex,nofollow"', html)
        # 410 route injected for this test only
        self.transport.routes["/entities/삭제된브랜드/overview"] = _json({"error": "gone", "code": "GONE"}, 410)
        st, html = self.text("/e/" + quote("삭제된브랜드"))
        self.assertEqual(st, 410)
        self.assertIn("제거된 항목", html)

    def test_question_ssr_page(self):
        st, html = self.text("/q/cafes-best-general")
        self.assertEqual(st, 200)
        for needle in ["카페 프랜차이즈 순위 알려줘", "AI 서비스들이 이 질문에 부른 브랜드", "서비스별 답변", "https://www.genrank.com/ko-kr/q/cafes-best-general", "/c/places-cafes", "출처:"]:
            self.assertIn(needle, html, needle)

    def test_vs_page_with_rival_pick(self):
        seed = 123456
        info = C.category_info_from_rankings(json.loads((DATA / "rankings" / "places-cafes.json").read_text(encoding="utf-8")))
        bracket = C.build_bracket(info["rows"], "places-cafes", seed, 5)
        _, rival_champ = C.replay(bracket, "ababa")
        st, html = self.text(f"/vs/places-cafes?seed={seed}&pick=ababa&by=" + quote("김성흥"))
        self.assertEqual(st, 200)
        for needle in ["김성흥", "도전장", f'data-seed="{seed}"', 'data-mode="vs"', "data-rival=", rival_champ["name"], "같은 대진표", 'property="og:title"']:
            self.assertIn(needle, html, needle)
        self.assertNotIn('data-venue', html.lower())

    def test_vs_page_without_rival(self):
        st, html = self.text("/vs/places-cafes?seed=777")
        self.assertEqual(st, 200)
        self.assertIn('data-seed="777"', html)
        self.assertNotIn("data-rival=", html)
        self.assertIn("같은 대진표 도전", html)

    def test_vs_page_unknown_category(self):
        st, html = self.text("/vs/nope-nope?seed=1")
        self.assertEqual(st, 404)

    def test_receipt_ssr_page(self):
        seed, picks = 123456, "ababa"
        info = C.category_info_from_rankings(json.loads((DATA / "rankings" / "places-cafes.json").read_text(encoding="utf-8")))
        bracket = C.build_bracket(info["rows"], "places-cafes", seed, 5)
        expected = C.grade(bracket, picks, info)
        st, html = self.text(f"/r/places-cafes?seed={seed}&pick={picks}")
        self.assertEqual(st, 200)
        for needle in [
            "판결 영수증",
            f"NO. BV-{seed}-{picks.upper()}",
            expected["champion"]["name"],
            f"{expected['champion']['rank']}위",
            "AI 순응도",
            f"{expected['ai_compliance_pct']}%",
            expected["verdict"]["title"],
            "출처: GenRank.com",
            "라운드별 판정",
            "영수증 PNG 저장",
            "영수증 링크 복사",
            "같은 대진표로 도전장 보내기",
            f"/vs/places-cafes?seed={seed}&amp;fp={C.encode_challenge_token(picks, '11111')}",
            "https://www.genrank.com/ko-kr/c/places-cafes",
            "https://www.genrank.com/ko-kr/e/",
            "t=receipt",
            "측정 주",
            'property="og:type" content="article"',
            "data-verdict=",
            'data-action="save-png"',
            'data-action="copy-challenge"',
        ]:
            self.assertIn(needle, html, needle)

    def test_receipt_page_with_duel(self):
        st, html = self.text("/r/places-cafes?seed=123456&pick=ababa&vp=bbbbb&vb=" + quote("반골"))
        self.assertEqual(st, 200)
        self.assertIn("도전자 대결", html)
        self.assertIn("반골", html)

    def test_receipt_page_invalid_queries(self):
        for qs in ["seed=abc&pick=ababa", "seed=123&pick=zzzzz", "seed=123&pick=ab", "pick=ababa", "seed=123&pick=ababaab"]:
            st, html = self.text(f"/r/places-cafes?{qs}")
            self.assertEqual(st, 400, qs)
            self.assertIn("영수증 주소가 올바르지 않습니다", html)
            self.assertIn('content="noindex,nofollow"', html)
        st, html = self.text("/r/nope-nope?seed=123&pick=ababa")
        self.assertEqual(st, 404)

    # ------------------------------------------------------------------ #
    # API
    # ------------------------------------------------------------------ #
    def test_api_health(self):
        st, data, hdrs = self.jget("/api/health")
        self.assertEqual(st, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["mode"], "live")
        self.assertTrue(data["has_api_key"])
        self.assertEqual(data["latest_week"], "2026-12-27")
        self.assertEqual(data["methodology_version"], "7.3")
        self.assertGreaterEqual(data["categories_cached"], 600)
        self.assertGreaterEqual(data["playable_categories"], 493)
        self.assertGreaterEqual(data["rankings_cached"], 6)
        self.assertEqual(data["source"], "GenRank.com")

    def test_api_categories_search(self):
        st, data, _ = self.jget("/api/categories?q=" + quote("카페"))
        self.assertEqual(st, 200)
        keys = [c["key"] for c in data["categories"]]
        self.assertIn("places-cafes", keys)
        self.assertIn("places-cafes", [c["key"] for c in data["categories"] if c["key"] == "places-cafes"][:1])
        self.assertEqual(data["categories"][0]["key"], "places-cafes")
        self.assertIn("court_url", data["categories"][0])
        st, data, _ = self.jget("/api/categories?q=zzzzzzzz")
        self.assertEqual(st, 200)
        self.assertEqual(data["total"], 0)
        self.assertEqual(data["categories"], [])
        st, data, _ = self.jget("/api/categories?limit=10")
        self.assertEqual(len(data["categories"]), 10)
        brands = [c["brands"] for c in data["categories"]]
        self.assertEqual(brands, sorted(brands, reverse=True))
        # leaders never include blocked level-1 roots
        self.assertTrue(all(c["level"] >= 2 for c in data["categories"]))

    def test_api_bracket_blind_and_deterministic(self):
        st, d1, _ = self.jget("/api/bracket?category=places-cafes&seed=777&rounds=5")
        self.assertEqual(st, 200)
        self.assertTrue(d1["ok"])
        b = d1["bracket"]
        self.assertEqual(b["seed"], 777)
        self.assertEqual(b["rounds"], 5)
        self.assertEqual(len(b["matchups"]), 5)
        self.assertEqual(b["category"]["key"], "places-cafes")
        self.assertEqual(b["category"]["week_start"], "2026-12-27")
        self.assertEqual(b["attribution"], "출처: GenRank.com")
        blob = json.dumps(b, ensure_ascii=False)
        for forbidden in ('"rank"', '"score"', '"previous_rank"'):
            self.assertNotIn(forbidden, blob)
        st, d2, _ = self.jget("/api/bracket?category=places-cafes&seed=777&rounds=5")
        self.assertEqual(d1["bracket"], d2["bracket"])
        st, d3, _ = self.jget("/api/bracket?category=places-cafes&seed=778&rounds=5")
        self.assertNotEqual(
            [m.get("a", m.get("challenger", {})).get("slug") for m in d1["bracket"]["matchups"]],
            [m.get("a", m.get("challenger", {})).get("slug") for m in d3["bracket"]["matchups"]],
        )

    def test_api_bracket_validation_and_errors(self):
        st, d, _ = self.jget("/api/bracket")
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "VALIDATION_ERROR")
        st, d, _ = self.jget("/api/bracket?category=nope-nope")
        self.assertEqual(st, 404)
        self.assertEqual(d["error"]["code"], "UNKNOWN_CATEGORY")
        st, d, _ = self.jget("/api/bracket?category=places-cafes&seed=abc")
        self.assertEqual(st, 400)
        st, d, _ = self.jget("/api/bracket?category=products")
        self.assertEqual(st, 422)
        self.assertEqual(d["error"]["code"], "CATEGORY_NOT_PLAYABLE")
        st, d, _ = self.jget("/api/bracket?category=places-cafes&seed=1&rounds=9")
        self.assertEqual(st, 200)
        self.assertEqual(d["bracket"]["rounds"], 5)  # unknown rounds falls back to default

    def test_api_verdict_grades_with_real_data(self):
        payload = {"category": "places-cafes", "seed": 123456, "rounds": 5, "picks": "ababa"}
        st, d, _ = self.jget("/api/verdict", method="POST", data=payload)
        self.assertEqual(st, 200)
        self.assertTrue(d["ok"])
        v = d["verdict"]
        info = C.category_info_from_rankings(json.loads((DATA / "rankings" / "places-cafes.json").read_text(encoding="utf-8")))
        bracket = C.build_bracket(info["rows"], "places-cafes", 123456, 5)
        expected = C.grade(bracket, "ababa", info)
        self.assertEqual(v["champion"]["slug"], expected["champion"]["slug"])
        self.assertEqual(v["ai_compliance_pct"], expected["ai_compliance_pct"])
        self.assertEqual(v["verdict"]["title"], expected["verdict"]["title"])
        self.assertEqual(v["champion"]["genrank_url"], C.genrank_entity_url(expected["champion"]["slug"]))
        self.assertEqual(v["source"]["attribution"], "출처: GenRank.com")
        self.assertIn("출처: GenRank.com", d["receipt_html"])
        self.assertIn(expected["champion"]["name"], d["receipt_html"])
        self.assertIn('data-action="save-png"', d["actions_html"])
        self.assertIn(f"/vs/places-cafes?seed=123456&amp;fp={C.encode_challenge_token('ababa', '11111')}", d["actions_html"])
        self.assertNotIn("/vs/places-cafes?seed=123456&amp;pick=", d["actions_html"])

    def test_rounds_4_and_6_flow(self):
        # 6-round bracket + verdict + SSR receipt
        st, d, _ = self.jget("/api/bracket?category=places-cafes&seed=55&rounds=6")
        self.assertEqual(st, 200)
        self.assertEqual(d["bracket"]["rounds"], 6)
        st, d, _ = self.jget("/api/verdict", method="POST", data={"category": "places-cafes", "seed": 55, "rounds": 6, "picks": "ababab"})
        self.assertEqual(st, 200)
        self.assertEqual(d["verdict"]["rounds"], 6)
        self.assertEqual(len(d["verdict"]["rounds_detail"]), 6)
        st, html = self.text("/r/places-cafes?seed=55&pick=ababab")
        self.assertEqual(st, 200)
        self.assertIn("NO. BV-55-ABABAB", html)
        # 4-round bracket: rounds can be omitted in /api/verdict — derived from len(picks)
        st, d, _ = self.jget("/api/bracket?category=places-cafes&seed=77&rounds=4")
        self.assertEqual(d["bracket"]["rounds"], 4)
        st, d, _ = self.jget("/api/verdict", method="POST", data={"category": "places-cafes", "seed": 77, "picks": "baba"})
        self.assertEqual(st, 200)
        self.assertEqual(d["verdict"]["rounds"], 4)
        self.assertIn("seed=77", d["actions_html"])
        self.assertIn("rounds=4", d["actions_html"])  # non-default rounds kept in the challenge link

    def test_api_verdict_with_rival(self):
        payload = {"category": "places-cafes", "seed": 123456, "rounds": 5, "picks": "ababa", "rival": {"pick": "bbbbb", "by": "반골"}}
        st, d, _ = self.jget("/api/verdict", method="POST", data=payload)
        self.assertEqual(st, 200)
        self.assertTrue(d["verdict"]["duel"]["ok"])
        self.assertIn(d["verdict"]["duel"]["winner"], ("me", "rival", "draw"))
        self.assertIn("도전자 대결", d["receipt_html"])
        self.assertIn("반골", d["receipt_html"])

    def test_api_verdict_errors(self):
        st, d, _ = self.jget("/api/verdict", method="POST", data={})
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "VALIDATION_ERROR")
        st, d, _ = self.jget("/api/verdict", method="POST", data="{not json", headers={"Content-Type": "application/json"})
        self.assertEqual(st, 400)
        st, d, _ = self.jget("/api/verdict", method="POST", data={"category": "places-cafes", "seed": 123, "rounds": 5, "picks": "abab"})
        self.assertEqual(st, 400)
        self.assertEqual(d["error"]["code"], "INVALID_PICKS")
        st, d, _ = self.jget("/api/verdict", method="POST", data={"category": "places-cafes", "seed": 123, "rounds": 5, "picks": "abcde"})
        self.assertEqual(st, 400)
        st, d, _ = self.jget("/api/verdict", method="POST", data={"category": "unknown-cat", "seed": 123, "rounds": 5, "picks": "ababa"})
        self.assertEqual(st, 404)
        st, d, _ = self.jget("/api/verdict", method="POST", data={"category": "places-cafes", "seed": 123, "rounds": 3, "picks": "aba"})
        self.assertEqual(st, 400)
        st, d, _ = self.jget("/api/verdict")
        self.assertEqual(st, 405)
        st, d, _ = self.jget("/api/unknown")
        self.assertEqual(st, 404)

    def test_api_page_get_on_post_only_route(self):
        st, d, _ = self.jget("/api/verdict")
        self.assertEqual(st, 405)
        self.assertEqual(d["error"]["code"], "METHOD_NOT_ALLOWED")

    # ------------------------------------------------------------------ #
    # SEO + assets
    # ------------------------------------------------------------------ #
    def test_robots_txt(self):
        st, h, raw = self.req("/robots.txt")
        self.assertEqual(st, 200)
        text = raw.decode("utf-8")
        self.assertIn("User-agent: *", text)
        self.assertIn("Allow: /", text)
        self.assertIn("Sitemap: http://test.local/sitemap.xml", text)
        self.assertNotIn("Disallow: /", text)

    def test_sitemap_xml(self):
        st, h, raw = self.req("/sitemap.xml")
        self.assertEqual(st, 200)
        self.assertIn("xml", h["content-type"])
        root = ET.fromstring(raw)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [el.text for el in root.findall("s:url/s:loc", ns)]
        self.assertIn("http://test.local/", locs)
        self.assertIn("http://test.local/c/places-cafes", locs)
        self.assertIn("http://test.local/c/content-tv-kdramas", locs)
        self.assertGreater(len(locs), 500)
        self.assertTrue(any("/e/" in loc for loc in locs))

    def test_og_png_and_svg(self):
        st, h, raw = self.req("/og.png?t=category&k=places-cafes&c=" + quote("카페 및 베이커리") + "&w=2026-12-27&m=7.3")
        self.assertEqual(st, 200)
        if OG.fonts_available():
            self.assertEqual(h["content-type"], "image/png")
            self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
            self.assertGreater(len(raw), 20000)
        else:
            self.assertIn("image/svg+xml", h["content-type"])
        st, h, raw = self.req("/og.svg?t=receipt&k=places-cafes&cn=" + quote("카페 및 베이커리") + "&c=" + quote("테라로사") + "&r=16&p=40&vt=" + quote("묘한 반골") + "&w=2026-12-27&m=7.3")
        self.assertEqual(st, 200)
        svg = raw.decode("utf-8")
        self.assertIn("image/svg+xml", h["content-type"])
        self.assertIn("테라로사", svg)
        self.assertIn("출처: GenRank.com", svg)
        # query injection must be escaped in SVG text
        st, h, raw = self.req("/og.svg?t=category&c=" + quote("<script>alert(1)</script>"))
        self.assertEqual(st, 200)
        self.assertNotIn("<script>", raw.decode("utf-8"))
        self.assertIn("&lt;script&gt;", raw.decode("utf-8"))

    def test_og_png_defaults(self):
        st, h, raw = self.req("/og.png")
        self.assertEqual(st, 200)
        self.assertIn(h["content-type"], ("image/png", "image/svg+xml; charset=utf-8"))

    def test_static_files_and_favicon(self):
        st, h, raw = self.req("/static/style.css")
        self.assertEqual(st, 200)
        self.assertIn("text/css", h["content-type"])
        self.assertIn(b"--paper: #F6F2EA", raw)
        st, h, raw = self.req("/static/app.js")
        self.assertEqual(st, 200)
        self.assertIn("javascript", h["content-type"])
        self.assertIn(b"initCourt", raw)
        st, h, raw = self.req("/favicon.svg")
        self.assertEqual(st, 200)
        self.assertIn("image/svg+xml", h["content-type"])
        # traversal attempts are rejected
        for bad in ["/static/../server.py", "/static/%2e%2e/server.py", "/static/unknown.txt"]:
            st, h, raw = self.req(bad)
            self.assertEqual(st, 404, bad)

    def test_unknown_routes_and_head(self):
        st, h, raw = self.req("/no-such-page")
        self.assertEqual(st, 404)
        self.assertIn("text/html", h["content-type"])
        self.assertIn("찾을 수 없습니다", raw.decode("utf-8"))
        st, h, raw = self.req("/", method="HEAD")
        self.assertEqual(st, 200)
        self.assertEqual(raw, b"")
        self.assertGreater(int(h["content-length"]), 1000)
        st, h, raw = self.req("/index.html")
        self.assertIn(st, (200, 301))

    def test_security_headers(self):
        st, h, raw = self.req("/")
        self.assertEqual(h.get("x-content-type-options"), "nosniff")
        self.assertEqual(h.get("x-frame-options"), "DENY")
        csp = h.get("content-security-policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)

    def test_no_design_slop_markers_in_html(self):
        for path in ["/", "/c/places-cafes", "/vs/places-cafes?seed=777"]:
            st, html = self.text(path)
            self.assertEqual(st, 200, path)
            self.assertNotIn("linear-gradient", html)
            self.assertNotIn("인사이트", html)
            self.assertNotIn("한눈에", html)
            self.assertNotIn("AI 기반", html)
            self.assertNotIn("스마트한", html)
        st, h, css = self.req("/static/style.css")
        css_text = css.decode("utf-8")
        self.assertNotIn("gradient", css_text.lower())
        self.assertNotIn("backdrop-filter", css_text)

    def test_zz_zero_key_leakage_in_every_response(self):
        # every body and header recorded during this test run must be free of the sentinel key
        self.assertGreater(len(self.bodies), 20)
        for raw in self.bodies:
            self.assertNotIn(SENTINEL.encode("utf-8"), raw)
            self.assertNotIn(b"Bearer ", raw)
        for hdrs in self.headers_seen:
            for v in hdrs.values():
                self.assertNotIn(SENTINEL, str(v))
        self.assertNotIn(SENTINEL, repr(self.client))
        self.assertNotIn(SENTINEL, json.dumps(self.client.stats(), ensure_ascii=False))
        # outbound API calls always put the key in the Authorization header only
        auth_calls = [c for c in self.transport.calls if "authorization" in c["headers"]]
        self.assertTrue(auth_calls)
        for c in auth_calls:
            self.assertEqual(c["headers"]["authorization"], "Bearer " + SENTINEL)
            self.assertNotIn(SENTINEL, c["url"])


# --------------------------------------------------------------------------- #
# error / rate-limit / cache behaviour (separate Apps)
# --------------------------------------------------------------------------- #
class ErrorHandlingTests(unittest.TestCase):
    def _serve(self, routes, **client_kwargs):
        tmp = tempfile.TemporaryDirectory()
        client = GenRankClient(api_key=SENTINEL, cache_dir=tmp.name, fixture_dir=DATA, transport=FakeTransport(routes), **client_kwargs)
        app = server.make_app(client=client, base_url="http://test.local")
        httpd = server.CourtHTTPServer(("127.0.0.1", 0), app)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"

        def stop():
            httpd.shutdown()
            httpd.server_close()
            tmp.cleanup()

        self.addCleanup(stop)
        return base, client, routes

    def _call(self, url, method="GET", data=None):
        body = json.dumps(data).encode("utf-8") if isinstance(data, dict) else data
        hdrs = {"Accept-Language": "ko-KR,ko;q=0.9"}
        if body:
            hdrs["Content-Type"] = "application/json"
        r = urllib.request.Request(url, data=body, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(r, timeout=20) as resp:
                return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()

    @unittest.skipUnless(HAVE_DATA, "로컬 샘플 데이터 없음")
    def test_429_without_cache_returns_429_json_with_retry_after(self):
        routes = base_routes()
        routes["/categories/content-gaming-pc/rankings"] = _json(
            {"error": "Too many requests this minute", "code": "RATE_LIMITED", "retry_after_seconds": 17}, 429, extra={"retry-after": "17"}
        )
        base, client, _ = self._serve(routes)
        st, hdrs, raw = self._call(base + "/api/bracket?category=content-gaming-pc&seed=5")
        self.assertEqual(st, 429)
        d = json.loads(raw)
        self.assertFalse(d["ok"])
        self.assertEqual(d["error"]["code"], "RATE_LIMITED")
        self.assertIn("한도", d["error"]["message"])
        self.assertEqual(hdrs.get("retry-after"), "17")
        self.assertNotIn(SENTINEL.encode(), raw)
        # the category page still renders with a clean Korean error state inside the court
        st, hdrs, raw = self._call(base + "/c/content-gaming-pc")
        self.assertEqual(st, 200)
        html = raw.decode("utf-8")
        self.assertIn("대진표를 열지 못했습니다", html)
        self.assertIn("한도", html)

    @unittest.skipUnless(HAVE_DATA, "로컬 샘플 데이터 없음")
    def test_quota_exceeded_message(self):
        routes = base_routes()
        routes["/categories/content-gaming-pc/rankings"] = _json(
            {"error": "daily quota", "code": "QUOTA_EXCEEDED", "retry_after_seconds": 3600}, 429
        )
        base, client, _ = self._serve(routes)
        st, hdrs, raw = self._call(base + "/api/bracket?category=content-gaming-pc&seed=5")
        self.assertEqual(st, 429)
        d = json.loads(raw)
        self.assertEqual(d["error"]["code"], "QUOTA_EXCEEDED")
        # client remembers the quota block: a second call must not hit the transport again
        calls_before = len(client._transport.calls)
        st2, _, _ = self._call(base + "/api/bracket?category=content-gaming-pc&seed=6")
        self.assertEqual(st2, 429)
        self.assertEqual(len(client._transport.calls), calls_before)

    @unittest.skipUnless(HAVE_DATA, "로컬 샘플 데이터 없음")
    def test_503_returns_clean_json_and_page_state(self):
        routes = base_routes()
        routes["/categories/content-gaming-pc/rankings"] = _json({"error": "index unavailable", "code": "UNAVAILABLE"}, 503, extra={"retry-after": "30"})
        base, client, _ = self._serve(routes)
        st, hdrs, raw = self._call(base + "/api/bracket?category=content-gaming-pc&seed=5")
        self.assertEqual(st, 503)
        d = json.loads(raw)
        self.assertEqual(d["error"]["code"], "UNAVAILABLE")
        self.assertIn("응답하지 않습니다", d["error"]["message"])
        st, h, raw = self._call(base + "/c/content-gaming-pc")
        self.assertEqual(st, 200)
        self.assertIn("대진표를 열지 못했습니다", raw.decode("utf-8"))
        # POST /api/verdict on the same failing category
        st, h, raw = self._call(base + "/api/verdict", "POST", {"category": "content-gaming-pc", "seed": 1, "rounds": 5, "picks": "ababa"})
        self.assertEqual(st, 503)

    @unittest.skipUnless(HAVE_DATA, "로컬 샘플 데이터 없음")
    def test_network_failure_message(self):
        from genrank_client import TransportError

        routes = base_routes()

        def boom(params, headers):
            raise TransportError("connection refused")

        routes["/categories/content-gaming-pc/rankings"] = boom
        base, client, _ = self._serve(routes)
        st, h, raw = self._call(base + "/api/bracket?category=content-gaming-pc&seed=5")
        self.assertEqual(st, 503)
        d = json.loads(raw)
        self.assertEqual(d["error"]["code"], "NETWORK_ERROR")
        self.assertIn("연결하지 못했습니다", d["error"]["message"])

    @unittest.skipUnless(HAVE_DATA, "로컬 샘플 데이터 없음")
    def test_invalid_api_key_maps_to_clean_503(self):
        routes = {
            "/runs": _json({"error": "no key", "code": "UNAUTHORIZED"}, 401),
            "/categories": _json({"error": "no key", "code": "UNAUTHORIZED"}, 401),
        }
        base, client, _ = self._serve(routes)
        st, h, raw = self._call(base + "/")
        self.assertEqual(st, 503)
        html = raw.decode("utf-8")
        self.assertIn("데이터를 불러오지 못했습니다", html)
        self.assertIn('content="noindex,nofollow"', html)
        self.assertNotIn("UNAUTHORIZED", html)  # raw API codes are not shown to visitors as the main copy
        st, h, raw = self._call(base + "/api/health")
        self.assertEqual(st, 200)
        d = json.loads(raw)
        self.assertFalse(d["index_ready"])
        self.assertNotIn(SENTINEL, raw.decode("utf-8"))

    @unittest.skipUnless(HAVE_DATA, "로컬 샘플 데이터 없음")
    def test_cache_etag_304_and_weekly_refresh(self):
        routes = base_routes(week="2026-12-27")
        calls = {"n": 0}

        def rankings(params, headers):
            calls["n"] += 1
            body = json.loads((DATA / "rankings" / "places-cafes.json").read_text(encoding="utf-8"))
            if headers.get("If-None-Match") == '"etag-places"':
                return 304, {"etag": '"etag-places"'}, b""
            return _json(body, etag='"etag-places"')

        routes["/categories/places-cafes/rankings"] = rankings
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        transport = FakeTransport(routes)
        client = GenRankClient(api_key=SENTINEL, cache_dir=tmp.name, fixture_dir=DATA, transport=transport, revalidate_seconds=0)
        b1 = client.get_category_rankings("places-cafes", 20)
        b2 = client.get_category_rankings("places-cafes", 20)
        self.assertEqual(b1, b2)
        self.assertEqual(calls["n"], 2)
        rank_calls = [c for c in transport.calls if c["path"] == "/categories/places-cafes/rankings"]
        self.assertEqual(len(rank_calls), 2)
        self.assertNotIn("if-none-match", rank_calls[0]["headers"])
        self.assertEqual(rank_calls[1]["headers"].get("if-none-match"), '"etag-places"')
        # the 304 must not count as a full API payload call: body kept from disk
        self.assertEqual(rank_calls[1]["params"]["language"], "ko")

    @unittest.skipUnless(HAVE_DATA, "로컬 샘플 데이터 없음")
    def test_new_week_triggers_revalidation_even_within_ttl(self):
        # 1) cached ranking is from 2026-12-27
        routes = base_routes(week="2026-12-27")
        state = {"week": "2026-12-27"}
        body_v1 = json.loads((DATA / "rankings" / "places-cafes.json").read_text(encoding="utf-8"))
        body_v2 = json.loads(json.dumps(body_v1))
        body_v2["week_start"] = "2027-01-03"
        body_v2["rankings"][0]["name"] = "새주간1위"

        def rankings(params, headers):
            body = body_v1 if state["week"] == "2026-12-27" else body_v2
            return _json(body, etag=f'"etag-{state["week"]}"')

        def runs(params, headers):
            return _json(
                {
                    "runs": [
                        {"week_start": state["week"], "scope": "national", "language": "ko", "status": "completed"},
                        {"week_start": "2026-12-27", "scope": "national", "language": "ko", "status": "completed"},
                    ]
                },
                etag=f'"etag-runs-{state["week"]}"',
            )

        routes["/categories/places-cafes/rankings"] = rankings
        routes["/runs"] = runs
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        transport = FakeTransport(routes)
        # long TTL: normally the cache would stay fresh for 30 minutes
        client = GenRankClient(api_key=SENTINEL, cache_dir=tmp.name, fixture_dir=DATA, transport=transport, revalidate_seconds=1800, runs_ttl_seconds=600)
        first = client.get_category_rankings("places-cafes", 20)
        self.assertEqual(first["week_start"], "2026-12-27")
        calls_after_first = len(transport.calls)
        # same week -> cache hit, no network
        again = client.get_category_rankings("places-cafes", 20)
        self.assertEqual(again["week_start"], "2026-12-27")
        self.assertEqual(len(transport.calls), calls_after_first)
        # 2) a new completed week appears -> the cached (still TTL-fresh) ranking must be re-read
        state["week"] = "2027-01-03"
        # force the runs check to happen again in this process by clearing only the in-memory throttle window is unnecessary:
        # simulate a later process by constructing a new client over the same cache directory
        client2 = GenRankClient(api_key=SENTINEL, cache_dir=tmp.name, fixture_dir=DATA, transport=transport, revalidate_seconds=1800, runs_ttl_seconds=0)
        updated = client2.get_category_rankings("places-cafes", 20)
        self.assertEqual(updated["week_start"], "2027-01-03")
        self.assertEqual(updated["rankings"][0]["name"], "새주간1위")
        last = [c for c in transport.calls if c["path"] == "/categories/places-cafes/rankings"][-1]
        self.assertEqual(last["headers"].get("if-none-match"), '"etag-2026-12-27"')

    @unittest.skipUnless(HAVE_DATA, "로컬 샘플 데이터 없음")
    def test_429_with_cache_serves_stale_copy(self):
        routes = base_routes()
        state = {"fail": False}

        def rankings(params, headers):
            if state["fail"]:
                return _json({"error": "rate limited", "code": "RATE_LIMITED", "retry_after_seconds": 9}, 429)
            body = json.loads((DATA / "rankings" / "places-cafes.json").read_text(encoding="utf-8"))
            return _json(body, etag='"etag-p"')

        routes["/categories/places-cafes/rankings"] = rankings
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        client = GenRankClient(api_key=SENTINEL, cache_dir=tmp.name, fixture_dir=DATA, transport=FakeTransport(routes), revalidate_seconds=0)
        first = client.get_category_rankings("places-cafes", 20)
        state["fail"] = True
        second = client.get_category_rankings("places-cafes", 20)
        self.assertEqual(first, second)
        self.assertTrue(client.last_stale)


class FixtureModeTests(unittest.TestCase):
    """No API key: the app still boots from local sample files (data/)."""

    @classmethod
    def setUpClass(cls):
        if not HAVE_DATA:
            raise unittest.SkipTest("로컬 샘플 데이터 없음")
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

    def _get(self, path, data=None, lang="ko"):
        hdrs = {"Accept-Language": "ko-KR,ko;q=0.9"}
        if data:
            hdrs["Content-Type"] = "application/json"
        if lang:
            hdrs["Accept-Language"] = "en-US,en;q=0.9" if lang == "en" else "ko-KR,ko;q=0.9"
        r = urllib.request.Request(self.base + path, data=json.dumps(data).encode() if data else None, headers=hdrs)
        try:
            with urllib.request.urlopen(r, timeout=20) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_health_reports_fixture_mode_without_key(self):
        st, raw = self._get("/api/health")
        self.assertEqual(st, 200)
        d = json.loads(raw)
        self.assertEqual(d["mode"], "fixture")
        self.assertFalse(d["has_api_key"])
        self.assertNotIn("grk_", raw.decode("utf-8"))

    def test_home_and_featured_category_work(self):
        st, raw = self._get("/")
        self.assertEqual(st, 200)
        self.assertIn("출처: GenRank.com", raw.decode("utf-8"))
        st, raw = self._get("/api/bracket?category=places-cafes&seed=42")
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(raw)["ok"])
        st, raw = self._get("/api/verdict", data={"category": "places-cafes", "seed": 42, "rounds": 5, "picks": "ababa"})
        self.assertEqual(st, 200)

    def test_category_without_fixture_reports_clean_korean_state(self):
        st, raw = self._get("/api/bracket?category=content-gaming-pc&seed=42")
        self.assertEqual(st, 503)
        d = json.loads(raw)
        self.assertEqual(d["error"]["code"], "FIXTURE_MISSING")
        self.assertIn("GENRANK_API_KEY", d["error"]["message"])
        st, raw = self._get("/c/content-gaming-pc")
        self.assertEqual(st, 200)
        html = raw.decode("utf-8")
        self.assertIn("대진표를 열지 못했습니다", html)
        self.assertIn("GENRANK_API_KEY", html)

    def test_entity_page_without_key_is_clean(self):
        st, raw = self._get("/e/" + quote("스타벅스"))
        self.assertEqual(st, 503)
        html = raw.decode("utf-8")
        self.assertIn("API 키", html)
        self.assertIn("noindex", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
