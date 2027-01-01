import json
import re
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

from django.test import TestCase, override_settings

from content.models import ArtistProfile, Post
from portfolio.models import ArtWork
from translations.services import set_source_language, save_draft, approve_draft, source_hash, version


class Head(HTMLParser):
    def __init__(self, response):
        super().__init__()
        self.links = []
        self.meta = {}
        self.in_title = False
        self.title = ""
        self.feed(response.content.decode())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link":
            self.links.append(attrs)
        if tag == "meta":
            self.meta[attrs.get("name") or attrs.get("property")] = attrs.get("content")
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data

    @property
    def canon(self):
        return [a["href"] for a in self.links if a.get("rel") == "canonical"]

    @property
    def alternates(self):
        return {a["hreflang"]: a["href"] for a in self.links if a.get("rel") == "alternate"}


@override_settings(SEO_SITE_ORIGIN="https://example.com", SEO_INDEXABLE=True)
class SEOTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ArtistProfile.objects.create(full_name="Azam", short_bio="<p>Artist profile</p>")
        cls.art = ArtWork.objects.create(title="An artwork", slug="art",
                                        image="artworks/sample.jpg", description="<p>First</p><p>Second</p>")
        ArtWork.objects.create(title="Hidden", slug="hidden", image="artworks/hidden.jpg",
                               description="Do not show", is_published=False)
        Post.objects.create(title="Event", slug="event", body="Event body",
                            start_date="2027-01-22", location_name="Québec")
        Post.objects.create(title="News", slug="news", body="News body", post_type="news")
        Post.objects.create(title="Draft", slug="draft", body="Private", is_published=False)
        for field, text in [("title", "اثر فارسی"), ("description", "<p>توضیح فارسی</p>")]:
            original = getattr(cls.art, field)
            set_source_language(cls.art, field, "en", source_hash("", original))
            fp = source_hash("en", original)
            row = save_draft(cls.art, field, "fa", text, fp, "")
            approve_draft(cls.art, field, "fa", fp, version(row))

    def test_all_public_pages_have_correct_reciprocal_metadata(self):
        for path in ("/", "/gallery/", "/c/about/", "/c/events/", "/c/blog/",
                     "/m/contact/", "/artwork/art/", "/c/events/event/", "/c/blog/news/"):
            expected = {code: "https://example.com" + prefix + path
                        for code, prefix in (("fr", ""), ("en", "/en"), ("fa", "/fa"))}
            expected["x-default"] = expected["fr"]
            for code, prefix in (("fr", ""), ("en", "/en"), ("fa", "/fa")):
                with self.subTest(path=path, lang=code):
                    response = self.client.get(prefix + path + "?utm_source=test")
                    self.assertEqual(response.status_code, 200)
                    head = Head(response)
                    self.assertEqual(head.canon, [expected[code]])
                    self.assertEqual(head.alternates, expected)
                    self.assertTrue(head.title)
                    self.assertTrue(head.meta["description"])
                    self.assertEqual(head.meta["og:url"], expected[code])
                    self.assertEqual(head.meta["og:title"], head.title)
                    self.assertNotIn("X-Robots-Tag", response.headers)
                    self.assertNotIn("utm_source", head.meta["og:url"])

    def test_persian_dynamic_metadata_uses_approved_content_not_draft(self):
        response = self.client.get("/fa/artwork/art/")
        head = Head(response)
        self.assertIn("اثر فارسی", head.title)
        self.assertEqual(head.meta["description"], "توضیح فارسی")
        self.assertEqual(head.meta["og:image"], "https://example.com/media/artworks/sample.jpg")
        fp = source_hash("en", self.art.description)
        from translations.models import FieldTranslation
        row = FieldTranslation.objects.get(source__object_id=self.art.pk, source__field_name="description", language="fa")
        save_draft(self.art, "description", "fa", "Unapproved draft", fp, version(row))
        self.assertEqual(Head(self.client.get("/fa/artwork/art/")).meta["description"], "توضیح فارسی")
        self.assertEqual(Head(self.client.get("/en/artwork/art/")).meta["description"], "First Second")

    def test_news_event_alias_canonicalizes_to_blog(self):
        head = Head(self.client.get("/fa/c/events/news/"))
        self.assertEqual(head.canon, ["https://example.com/fa/c/blog/news/"])
        self.assertEqual(head.alternates["fr"], "https://example.com/c/blog/news/")
        self.assertContains(self.client.get("/"), 'href="/c/blog/news/"')

    def test_sitemap_includes_only_published_canonical_urls_and_alternates(self):
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9", "x": "http://www.w3.org/1999/xhtml"}
        root = ET.fromstring(response.content)
        urls = root.findall("s:url", ns)
        self.assertEqual(len(urls), 27)
        locations = {entry.find("s:loc", ns).text for entry in urls}
        for entry in urls:
            loc = entry.find("s:loc", ns).text
            links = {link.get("hreflang"): link.get("href") for link in entry.findall("x:link", ns)}
            self.assertEqual(set(links), {"fr", "en", "fa", "x-default"})
            self.assertIn(loc, links.values())
            self.assertIn(links["fr"], locations)
            self.assertEqual(links["fr"], links["x-default"])
            self.assertTrue(set(links.values()) <= locations)
        self.assertFalse(any("hidden" in x or "draft" in x or "/events/news/" in x or "/admin/" in x for x in locations))
        self.assertContains(self.client.get("/robots.txt"), "Sitemap: https://example.com/sitemap.xml")
        self.assertEqual(self.client.get("/artwork/hidden/").status_code, 404)

    def test_structured_data_valid_and_script_injection_escaped(self):
        from config.seo import json_ld
        payload = {"name": "</script><script>alert(1)</script>&"}
        encoded = str(json_ld(payload))
        self.assertNotIn("<", encoded)
        self.assertEqual(json.loads(encoded), payload)
        for path, expected in (("/", "Person"), ("/artwork/art/", "VisualArtwork"),
                               ("/c/about/", "Person"), ("/c/events/event/", "Event"),
                               ("/c/blog/news/", "BlogPosting")):
            body = self.client.get(path).content.decode()
            data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', body, re.S).group(1))
            self.assertIn(expected, [obj["@type"] for obj in data["@graph"]])

    def test_non_public_and_local_noindex(self):
        for path in ("/admin/login/", "/healthz/", "/does-not-exist/", "/artwork/hidden/"):
            self.assertEqual(self.client.get(path).headers["X-Robots-Tag"], "noindex")
        with override_settings(SEO_INDEXABLE=False, SEO_SITE_ORIGIN=""):
            response = self.client.get("/fa/")
            self.assertEqual(response.headers["X-Robots-Tag"], "noindex")
            self.assertEqual(Head(response).canon, ["http://testserver/fa/"])
            self.assertContains(self.client.get("/robots.txt"), "Disallow: /")
