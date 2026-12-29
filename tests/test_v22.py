"""v2.2 tests — 3-tier real photo lookup + image-first duel card layout.

Covers:
* Tier 2 cross-language Wikipedia: KO name → English title via the compact
  KO→EN table, via ko.wikipedia langlinks, or via an entity's English name;
  strict relevance blocks redirects to a different article ("Maltipoo" →
  "List of dog crossbreeds" must NOT be used as the photo of 말티푸).
* Tier 3 Wikimedia Commons photo search: strict filter (reject SVG/PDF/GIF,
  logos/icons/maps/flags, tiny images, extreme ratios, files whose name never
  mentions the subject), accept real JPEG/PNG/WebP, pick the best hit.
* Cache versioning: stale v1 poster-only misses and v1 flag/logo entries are
  re-resolved; fresh v2 entries stay cached.
* Category context ("dog", "coffee"…) always accompanies Tier-2/3 queries.
* Image-first duel cards: credit caption sits under the photo inside the body,
  key badge stays on the photo, CSS makes the photo stage tall on mobile &
  desktop with a tight mat (no double-line inset frame).
* Server passes the category key into resolve_many / image_for / /api/media.
"""

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import media as MEDIA  # noqa: E402
import server  # noqa: E402
import templates as T  # noqa: E402
from genrank_client import GenRankClient  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
EN_FIX = FIX / "en"
HAVE_EN = (EN_FIX / "categories.json").exists() and (EN_FIX / "rankings" / "content-music.json").exists()
SENTINEL = "grk_V22_SECRET_SENTINEL_11223344"


def _json(obj, status=200):
    return status, json.dumps(obj, ensure_ascii=False).encode("utf-8")


def _wiki_url(url):
    parts = urlsplit(url)
    params = {k: v[0] for k, v in parse_qs(parts.query).items()}
    return parts.hostname or "", params


def _photo_page(index, title, w=1600, h=1100, mime="image/jpeg", thumb_name=None, host="https://upload.wikimedia.org/wikipedia/commons/a/ab/"):
    name = thumb_name or title.split(":")[-1].replace(" ", "_")
    return {
        "index": index,
        "title": title,
        "imageinfo": [
            {
                "mime": mime,
                "width": w,
                "height": h,
                "thumbwidth": 640,
                "thumbheight": int(round(640 * h / w)),
                "thumburl": f"{host}{quote(name)}",
                "url": f"{host}{quote(name)}",
                "descriptionurl": "https://commons.wikimedia.org/wiki/" + quote(title.replace(" ", "_")),
            }
        ],
    }


class _Router:
    """Fake Wikipedia/Commons transport that routes by host + query params."""

    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def __call__(self, url, headers, timeout):
        host, params = _wiki_url(url)
        self.calls.append({"host": host, "params": params, "url": url})
        return self.handler(host, params)


class TierTestsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._interval = MEDIA.WIKI_MIN_INTERVAL
        MEDIA.WIKI_MIN_INTERVAL = 0.0
        self.addCleanup(setattr, MEDIA, "WIKI_MIN_INTERVAL", self._interval)

    def resolver(self, handler, **kw):
        fetch = _Router(handler)
        r = MEDIA.MediaResolver(self.tmp.name, allow_network=True, fetcher=fetch, **kw)
        return r, fetch


# --------------------------------------------------------------------------- #
# Tier 3 filter + helper units
# --------------------------------------------------------------------------- #
class CommonsFilterTests(unittest.TestCase):
    def test_accepts_real_photo_mimes_only(self):
        ok = {"mime": "image/jpeg", "width": 1600, "height": 1100, "thumburl": "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/Maltipoo.jpg/640px-Maltipoo.jpg"}
        self.assertTrue(MEDIA._commons_photo_ok("File:Maltipoo (95574).jpg", ok))
        for mime, title in (("image/svg+xml", "File:Maltipoo.svg"), ("application/pdf", "File:Maltipoo.pdf"), ("image/gif", "File:Maltipoo.gif"), ("video/webm", "File:Maltipoo.webm")):
            bad = dict(ok, mime=mime)
            self.assertFalse(MEDIA._commons_photo_ok(title, bad), mime)
        # PNG and WebP photos are fine
        for mime in ("image/png", "image/webp"):
            self.assertTrue(MEDIA._commons_photo_ok("File:Maltipoo dog.png", dict(ok, mime=mime)), mime)

    def test_rejects_logos_icons_maps_flags_documents(self):
        info = {"mime": "image/jpeg", "width": 1200, "height": 800, "thumburl": "https://upload.wikimedia.org/wikipedia/commons/a/ab/x.jpg"}
        for title in (
            "File:Maltipoo logo.jpg",
            "File:Flag of Maltipoo.svg.png",
            "File:Map of Maltipoo (dog).jpg",
            "File:Icon maltipoo.jpg",
            "File:Seal of the city.jpg",
            "File:Coat of arms.jpg",
            "File:Maltipoo manuscript cropped.jpg",
            "File:Maltipoo banknote.jpg",
        ):
            self.assertFalse(MEDIA._commons_photo_ok(title, info), title)
        # the URL path can also reveal a non-photo (rendered SVG thumbnail)
        bad_url = dict(info, thumburl="https://thumb.wikimedia.org/wikipedia/commons/thumb/3/3e/Flag_of_Spain.svg/960px-Flag_of_Spain.svg.png")
        self.assertFalse(MEDIA._commons_photo_ok("File:Spain.jpg", bad_url))

    def test_rejects_tiny_and_extreme_ratio_images(self):
        base = {"mime": "image/jpeg", "thumburl": "https://upload.wikimedia.org/wikipedia/commons/a/ab/dog.jpg"}
        self.assertFalse(MEDIA._commons_photo_ok("File:Dog.jpg", dict(base, width=299, height=300)))
        self.assertTrue(MEDIA._commons_photo_ok("File:Dog.jpg", dict(base, width=300, height=300)))
        self.assertFalse(MEDIA._commons_photo_ok("File:Dog banner.jpg", dict(base, width=2000, height=120)))  # ratio 16.7
        self.assertFalse(MEDIA._commons_photo_ok("File:Dog strip.jpg", dict(base, width=200, height=900)))  # ratio 0.22

    def test_looks_like_non_photo(self):
        self.assertTrue(MEDIA._looks_like_non_photo("https://thumb.wikimedia.org/wikipedia/commons/thumb/3/3e/Flag_of_New_Zealand.svg/960px-Flag_of_New_Zealand.svg.png"))
        self.assertTrue(MEDIA._looks_like_non_photo("https://upload.wikimedia.org/wikipedia/commons/e/ea/New_Balance_logo.svg"))
        self.assertTrue(MEDIA._looks_like_non_photo("https://upload.wikimedia.org/wikipedia/commons/7/73/Burger_King_2020.png", "Burger King logo"))
        self.assertFalse(MEDIA._looks_like_non_photo("https://upload.wikimedia.org/wikipedia/commons/2/26/YellowLabradorLooking_new.jpg", "Labrador Retriever"))

    def test_context_words_always_english_and_category_scoped(self):
        self.assertEqual(MEDIA._context_word("animals-dogs", ""), "dog")
        self.assertEqual(MEDIA._context_word("animals-dogs", "강아지"), "dog")  # Korean hint is never used for EN search
        self.assertEqual(MEDIA._context_word("animals-dogs-puppies"), "dog")  # prefix match
        self.assertEqual(MEDIA._context_word("products-food-coffee", ""), "coffee")
        self.assertEqual(MEDIA._context_word("places-travel", ""), "landscape")
        self.assertIn("city", MEDIA._context_words("places-travel", ""))
        self.assertEqual(MEDIA._context_word("", "Music Artists"), "Music Artists")
        self.assertEqual(MEDIA._context_word("", "음악"), "")

    def test_ko_en_table_has_brief_examples(self):
        expect = {
            "말티푸": "Maltipoo",
            "비숑 프리제": "Bichon Frise",
            "말티즈": "Maltese dog",
            "포메라니안": "Pomeranian dog",
            "푸들": "Poodle",
            "시추": "Shih Tzu",
            "치와와": "Chihuahua (dog breed)",
            "웰시 코기": "Welsh Corgi",
            "골든 리트리버": "Golden Retriever",
            "래브라도 리트리버": "Labrador Retriever",
            "진돗개": "Korean Jindo",
            "시바견": "Shiba Inu",
        }
        for ko, en in expect.items():
            self.assertEqual(MEDIA._KO_EN_OVERRIDES.get(ko), en, ko)


# --------------------------------------------------------------------------- #
# Tier 2 + Tier 3 resolution flow
# --------------------------------------------------------------------------- #
class MaltipooTierFlowTests(TierTestsBase):
    """말티푸: no ko article, en redirects to a list page → Tier 3 Commons photo."""

    def _handler(self, host, params):
        q = params.get("gsrsearch") or ""
        if host == "ko.wikipedia.org":
            if "titles" in params and params.get("prop") == "langlinks":
                return _json({"query": {"pages": [{"title": "말티푸", "missing": True}]}})
            if params.get("generator") == "search":
                return _json({"query": {"pages": []}})
            return _json({"query": {"pages": [{"title": "말티푸", "missing": True}]}})
        if host == "en.wikipedia.org":
            if "titles" in params:
                # "Maltipoo" redirects to the crossbreed list — wrong photo, must be refused
                return _json({"query": {"pages": [{"title": "List of dog crossbreeds", "thumbnail": {"source": "https://upload.wikimedia.org/wikipedia/en/d/db/Labradoodle_Assistance_Dogs.jpg", "width": 640, "height": 412}}]}})
            return _json({"query": {"pages": [
                {"index": 1, "title": "List of dog crossbreeds", "thumbnail": {"source": "https://upload.wikimedia.org/wikipedia/en/d/db/Labradoodle_Assistance_Dogs.jpg", "width": 640, "height": 412}},
                {"index": 2, "title": "Maltese dog", "thumbnail": {"source": "https://upload.wikimedia.org/wikipedia/commons/9/94/Maltese_600.jpg", "width": 600, "height": 600}},
            ]}})
        if host == "commons.wikimedia.org":
            return _json({"query": {"pages": [
                _photo_page(1, "File:Maltipoo logo.svg", 512, 512, "image/svg+xml"),
                _photo_page(2, "File:Tiny maltipoo.jpg", 220, 180),
                _photo_page(3, "File:Cavapoo dog chasing a maltipoo with a ball.jpg", 1200, 800, thumb_name="Cavapoo.jpg"),
                _photo_page(4, "File:Maltipoo (95574).jpg", 1600, 1086, thumb_name="Maltipoo_(95574).jpg"),
            ]}})
        return _json({}, 404)

    def test_maltipoo_resolves_to_commons_real_photo(self):
        r, fetch = self.resolver(self._handler)
        res = r.lookup("말티푸", "ko", category_key="animals-dogs")
        self.assertIsNotNone(res)
        self.assertEqual(res["credit"], "Wikimedia Commons")
        self.assertEqual(res["source"], "commons")
        self.assertEqual(res["title"], "File:Maltipoo (95574).jpg")  # skips SVG/tiny/chasing-dog, prefers title starting with the subject
        self.assertTrue(res["url"].startswith("https://upload.wikimedia.org/"))
        self.assertEqual((res["width"], res["height"]), (640, 434))
        # every Commons query carried the category context "dog" and lowercase subject
        commons_q = [c["params"].get("gsrsearch") for c in fetch.calls if c["host"] == "commons.wikimedia.org"]
        self.assertEqual(commons_q, ["maltipoo dog"])
        # the English search kept category context too, and never accepted the list page photo
        self.assertNotIn("Labradoodle", res["url"])
        # cached on disk with v2
        entry = json.loads(Path(r._path("말티푸", "ko")).read_text(encoding="utf-8"))
        self.assertEqual(entry["v"], MEDIA.CACHE_VERSION)
        self.assertEqual(entry["result"]["source"], "commons")

    def test_maltipoo_cached_after_first_lookup(self):
        r, fetch = self.resolver(self._handler)
        first = r.lookup("말티푸", "ko", category_key="animals-dogs")
        n = len(fetch.calls)
        second = r.lookup("말티푸", "ko", category_key="animals-dogs")
        self.assertEqual(first["url"], second["url"])
        self.assertEqual(len(fetch.calls), n)

    def test_category_context_is_attached_for_coffee_names(self):
        # same name, a different category context ("coffee") must reach Commons
        seen = []

        def handler(host, params):
            if host == "commons.wikimedia.org":
                seen.append(params.get("gsrsearch"))
                return _json({"query": {"pages": [_photo_page(1, "File:Maltipoo coffee shop.jpg")]}})
            if params.get("generator") == "search":
                return _json({"query": {"pages": []}})
            return _json({"query": {"pages": [{"title": params.get("titles", ""), "missing": True}]}})

        r, _ = self.resolver(handler)
        r.lookup("말티푸", "ko", category_key="places-cafes")
        self.assertEqual(seen, ["maltipoo cafe"])


class CrossLanguageWikipediaTests(TierTestsBase):
    def test_ko_langlinks_finds_english_pageimage(self):
        def handler(host, params):
            if host == "ko.wikipedia.org":
                if params.get("prop") == "langlinks":
                    return _json({"query": {"pages": [{"title": "치와와", "langlinks": [{"lang": "en", "title": "Chihuahua (dog breed)"}]}]}})
                if params.get("generator") == "search":
                    return _json({"query": {"pages": []}})
                # ko article exists but has no pageimage
                return _json({"query": {"pages": [{"title": "치와와"}]}})
            if host == "en.wikipedia.org":
                return _json({"query": {"pages": [{"title": "Chihuahua (dog breed)", "thumbnail": {"source": "https://upload.wikimedia.org/wikipedia/commons/4/4c/Chihuahua1_bvdb.jpg", "width": 370, "height": 322}}]}})
            return _json({}, 404)

        r, fetch = self.resolver(handler)
        res = r.lookup("치와와", "ko", category_key="animals-dogs")
        self.assertIsNotNone(res)
        self.assertEqual(res["credit"], "Wikipedia")
        self.assertEqual(res["title"], "Chihuahua (dog breed)")
        self.assertEqual(res["url"], "https://upload.wikimedia.org/wikipedia/commons/4/4c/Chihuahua1_bvdb.jpg")
        en_titles = [c["params"].get("titles") for c in fetch.calls if c["host"] == "en.wikipedia.org"]
        self.assertIn("Chihuahua (dog breed)", en_titles)

    def test_entity_english_name_is_tried_first(self):
        def handler(host, params):
            if host == "en.wikipedia.org" and "titles" in params:
                if params.get("titles") == "Maine Coon":
                    return _json({"query": {"pages": [{"title": "Maine Coon", "thumbnail": {"source": "https://upload.wikimedia.org/wikipedia/commons/9/9d/Maine_Coon.jpg", "width": 800, "height": 600}}]}})
                return _json({"query": {"pages": [{"title": params.get("titles"), "missing": True}]}})
            if host == "en.wikipedia.org":
                return _json({"query": {"pages": []}})
            if host == "ko.wikipedia.org" and params.get("prop") == "langlinks":
                return _json({"query": {"pages": [{"title": "똑똑한고양이", "missing": True}]}})
            return _json({"query": {"pages": [{"title": params.get("titles", "x"), "missing": True}]}})

        r, fetch = self.resolver(handler)
        img = r.image_for({"name": "똑똑한고양이", "name_en": "Maine Coon"}, "ko", category_key="animals-cats")
        self.assertIsNotNone(img)
        self.assertEqual(img["url"], "https://upload.wikimedia.org/wikipedia/commons/9/9d/Maine_Coon.jpg")
        en_titles = [c["params"].get("titles") for c in fetch.calls if c["host"] == "en.wikipedia.org" and "titles" in c["params"]]
        self.assertEqual(en_titles[0], "Maine Coon")  # entity English name comes before any other candidate

    def test_tier3_when_wikipedia_has_nothing(self):
        def handler(host, params):
            if host == "commons.wikimedia.org":
                return _json({"query": {"pages": [_photo_page(1, "File:Maltipoo dog (11995).jpg", 1200, 900)]}})
            if params.get("generator") == "search":
                return _json({"query": {"pages": []}})
            if params.get("prop") == "langlinks":
                return _json({"query": {"pages": [{"title": params.get("titles"), "missing": True}]}})
            return _json({"query": {"pages": [{"title": params.get("titles", "x"), "missing": True}]}})

        r, _ = self.resolver(handler)
        res = r.lookup("말티푸", "ko", category_key="animals-dogs")
        self.assertEqual(res["source"], "commons")
        self.assertEqual(res["credit"], "Wikimedia Commons")

    def test_non_wikimedia_host_from_commons_is_rejected(self):
        def handler(host, params):
            if host == "commons.wikimedia.org":
                return _json({"query": {"pages": [_photo_page(1, "File:Maltipoo.jpg", thumb_name="../x.jpg", host="https://evil.example.com/")]}})
            if params.get("generator") == "search":
                return _json({"query": {"pages": []}})
            return _json({"query": {"pages": [{"title": params.get("titles", "x"), "missing": True}]}})

        r, _ = self.resolver(handler)
        self.assertIsNone(r.lookup("말티푸", "ko", category_key="animals-dogs"))


# --------------------------------------------------------------------------- #
# Cache versioning (stale v1 misses / non-photos re-resolved)
# --------------------------------------------------------------------------- #
class StaleCacheTests(TierTestsBase):
    def _write(self, r, name, lang, entry):
        Path(r._path(name, lang)).write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")

    def _commons_handler(self, host, params):
        if host == "commons.wikimedia.org":
            return _json({"query": {"pages": [_photo_page(1, "File:Maltipoo (95574).jpg", 1600, 1086)]}})
        if params.get("generator") == "search":
            return _json({"query": {"pages": []}})
        if params.get("prop") == "langlinks":
            return _json({"query": {"pages": [{"title": params.get("titles"), "missing": True}]}})
        return _json({"query": {"pages": [{"title": params.get("titles", "x"), "missing": True}]}})

    def test_v1_poster_miss_is_re_resolved(self):
        r, fetch = self.resolver(self._commons_handler)
        # v1 cache: fresh NONE_TTL but poster-only miss, no "v"
        self._write(r, "말티푸", "ko", {"name": "말티푸", "lang": "ko", "status": "none", "result": None, "checked_at": 9_999_999_999})
        res = r.lookup("말티푸", "ko", category_key="animals-dogs")
        self.assertIsNotNone(res, "stale v1 miss must be retried through Tier 2/3")
        self.assertEqual(res["source"], "commons")
        self.assertTrue(any(c["host"] == "commons.wikimedia.org" for c in fetch.calls))

    def test_v1_flag_entry_is_re_resolved_to_photo(self):
        r, fetch = self.resolver(self._commons_handler)
        flag = "https://thumb.wikimedia.org/wikipedia/commons/thumb/3/3e/Flag_of_New_Zealand.svg/960px-Flag_of_New_Zealand.svg.png"
        self._write(r, "New Zealand", "en", {"name": "New Zealand", "lang": "en", "status": "ok", "checked_at": 9_999_999_999, "result": {"url": flag, "width": 800, "height": 400, "title": "New Zealand", "credit": "Wikipedia", "source": "wikipedia"}})

        def handler(host, params):
            if host == "en.wikipedia.org" and "titles" in params:
                return _json({"query": {"pages": [{"title": "New Zealand", "thumbnail": {"source": flag, "width": 800, "height": 400}}]}})
            if host == "commons.wikimedia.org":
                return _json({"query": {"pages": [_photo_page(1, "File:Lyttelton Harbour, New Zealand.jpg", 1600, 1000)]}})
            return _json({"query": {"pages": []}})

        r2, _ = self.resolver(handler)
        self._write(r2, "New Zealand", "en", {"name": "New Zealand", "lang": "en", "status": "ok", "checked_at": 9_999_999_999, "result": {"url": flag, "width": 800, "height": 400, "title": "New Zealand", "credit": "Wikipedia", "source": "wikipedia"}})
        res = r2.lookup("New Zealand", "en", category_key="places-travel")
        self.assertIsNotNone(res)
        self.assertEqual(res["source"], "commons")
        self.assertIn("Lyttelton", res["title"])

    def test_fresh_v2_miss_is_not_retried(self):
        r, fetch = self.resolver(self._commons_handler)
        self._write(r, "말티푸", "ko", {"v": MEDIA.CACHE_VERSION, "name": "말티푸", "lang": "ko", "status": "none", "result": None, "checked_at": 9_999_999_999})
        self.assertIsNone(r.lookup("말티푸", "ko", category_key="animals-dogs"))
        self.assertEqual(fetch.calls, [])

    def test_offline_ignores_stale_entries(self):
        r = MEDIA.MediaResolver(self.tmp.name, allow_network=False)
        self._write(r, "말티푸", "ko", {"name": "말티푸", "lang": "ko", "status": "none", "result": None, "checked_at": 9_999_999_999})
        self.assertIsNone(r.lookup("말티푸", "ko", category_key="animals-dogs"))


# --------------------------------------------------------------------------- #
# Image-first card markup + CSS
# --------------------------------------------------------------------------- #
class ImageFirstCardTests(unittest.TestCase):
    def test_credit_is_a_caption_under_the_photo_not_on_it(self):
        ent = {"name": "말티푸", "img": {"src": "https://upload.wikimedia.org/x.jpg", "art": "/api/card-art.svg?x", "fit": "contain", "credit": "Wikimedia Commons"}}
        html = T._option_html(ent, "a", "ko")
        art_start = html.index('class="option-art has-mat"')
        art_end = html.index('class="option-body"')
        art_chunk = html[art_start:art_end]
        body_chunk = html[art_end:]
        self.assertNotIn("option-credit", art_chunk)
        self.assertIn("option-key", art_chunk)  # side badge stays on the photo
        self.assertIn("option-credit", body_chunk)
        self.assertLess(body_chunk.index("option-name"), body_chunk.index("option-credit"))
        self.assertIn(">Wikimedia Commons<", body_chunk)

    def test_cover_card_keeps_cover_classes(self):
        ent = {"name": "Toyota Corolla", "img": {"src": "https://upload.wikimedia.org/t.jpg", "art": "/api/card-art.svg?x", "fit": "cover", "credit": "Wikipedia"}}
        html = T._option_html(ent, "b", "en")
        self.assertIn('class="option-art"', html)
        self.assertIn('class="option-img is-portrait-safe"', html)

    def test_css_image_first_stage(self):
        css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
        # desktop: fixed tall photo stage 270–310px instead of the old 16/11 crop box
        self.assertIn("height: clamp(270px, 23vw, 310px);", css)
        # mobile: 4/4.3 tall stage and cover cards use a landscape-ish 4/3.4 stage
        self.assertIn("aspect-ratio: 4 / 4.3;", css)
        self.assertIn("aspect-ratio: 4 / 3.4;", css)
        # tight mat: single hairline at the edge, no double-line inset frame
        self.assertIn(".option-art.has-mat::before", css)
        mat_block = css[css.index(".option-art.has-mat::before"): css.index("}", css.index(".option-art.has-mat::before"))]
        self.assertIn("inset: 0;", mat_block)
        self.assertNotIn("inset: 7px;", mat_block)
        self.assertNotIn("inset: 5px;", mat_block)
        # contain photos use almost no padding
        self.assertIn("padding: 3%;", css)
        # credit is no longer an absolute badge stamped over the photo
        credit_block = css[css.index(".option-credit {"): css.index("}", css.index(".option-credit {"))]
        self.assertNotIn("position: absolute", credit_block)
        # key badge shrunk (22px desktop / 19px mobile)
        key_block = css[css.index(".option-key {"): css.index("}", css.index(".option-key {"))]
        self.assertIn("width: 22px;", key_block)
        self.assertIn("width: 19px;", css)
        # zero-crop rules kept
        self.assertIn(".option-img.is-portrait-safe", css)
        self.assertIn("object-position: center 15%", css)

    def test_app_js_builds_credit_in_body_and_removes_it_on_poster_fallback(self):
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("bodyEl.appendChild(cr);", js)
        self.assertNotIn("artBox.appendChild(cr);", js)
        self.assertIn("img.closest('.option')", js)


# --------------------------------------------------------------------------- #
# Server passes category_key through to the media resolver
# --------------------------------------------------------------------------- #
def _en_routes():
    cats = json.loads((EN_FIX / "categories.json").read_text(encoding="utf-8"))
    runs = json.loads((EN_FIX / "runs.json").read_text(encoding="utf-8"))
    models = json.loads((EN_FIX / "models.json").read_text(encoding="utf-8"))
    music = json.loads((EN_FIX / "rankings" / "content-music.json").read_text(encoding="utf-8"))
    dogs = json.loads((EN_FIX / "rankings" / "animals-dogs.json").read_text(encoding="utf-8"))
    routes = {
        "/runs": lambda p, h: _json(runs),
        "/categories": lambda p, h: _json(cats),
        "/models": lambda p, h: _json(models),
        "/categories/content-music/rankings": lambda p, h: _json(music),
        "/categories/animals-dogs/rankings": lambda p, h: _json(dogs),
    }
    return routes


class _DummyTransport:
    def __init__(self, routes):
        self.routes = routes

    def get(self, url, headers, timeout=15):
        parts = urlsplit(url)
        path = parts.path
        if path.startswith("/api/v2"):
            path = path[len("/api/v2"):]
        params = {k: v[0] for k, v in parse_qs(parts.query).items()}
        handler = self.routes.get(path)
        if handler is None:
            return _json({"error": "not found", "code": "NOT_FOUND"}, 404)
        body = handler(params, headers)
        if isinstance(body, tuple) and len(body) == 2 and isinstance(body[0], int):
            # routes return (status, bytes) -> normalise to (status, headers, bytes)
            return body[0], {"content-type": "application/json"}, body[1]
        return 200, {"content-type": "application/json"}, body


class _SpyMedia:
    allow_network = False

    def __init__(self):
        self.many = []
        self.one = []
        self.lookups = []

    def resolve_many(self, names, lang="en", hint="", category_key=""):
        self.many.append({"names": list(names), "lang": lang, "hint": hint, "category_key": category_key})
        return {}

    def image_for(self, ent, l, hint="", category_key=""):
        self.one.append({"name": ent.get("name"), "lang": l, "hint": hint, "category_key": category_key})
        return None

    def lookup(self, name, lang="en", hint="", category_key="", en_name=None):
        self.lookups.append({"name": name, "lang": lang, "hint": hint, "category_key": category_key})
        return None


@unittest.skipUnless(HAVE_EN, "EN fixtures missing")
class ServerCategoryContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.spy = _SpyMedia()
        client = GenRankClient(api_key=SENTINEL, cache_dir=self.tmp.name, fixture_dir=EN_FIX, transport=_DummyTransport(_en_routes()), language="en")
        app = server.make_app(client=client, base_url="http://test.local", media_resolver=self.spy)
        httpd = server.CourtHTTPServer(("127.0.0.1", 0), app)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        self.base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def _get(self, path):
        req = urllib.request.Request(self.base + path, headers={"Accept-Language": "en-US"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read())

    def test_api_bracket_passes_category_key_and_hint(self):
        body = self._get("/api/bracket?category=content-music&seed=781056&rounds=5&lang=en")
        self.assertTrue(body["ok"])
        self.assertTrue(self.spy.many)
        call = self.spy.many[-1]
        self.assertEqual(call["category_key"], "content-music")
        self.assertEqual(call["lang"], "en")
        self.assertEqual(call["hint"], "Music Artists")
        self.assertTrue(self.spy.one)
        self.assertTrue(all(c["category_key"] == "content-music" for c in self.spy.one))

    def test_api_media_passes_category_key(self):
        body = self._get("/api/media?name=Taylor+Swift&cat=content-music&v=taylor-swift&lang=en")
        self.assertTrue(body["ok"])
        self.assertTrue(self.spy.lookups)
        self.assertEqual(self.spy.lookups[-1]["category_key"], "content-music")

    def test_zz_no_key_leak(self):
        raw = json.dumps(self._get("/api/bracket?category=content-music&seed=781056&rounds=5&lang=en"))
        self.assertNotIn(SENTINEL, raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
