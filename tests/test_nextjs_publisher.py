import io
import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "ez_writer"))

import internal_linking
import nextjs_publisher


def _make_sample_png_bytes():
    buf = io.BytesIO()
    img = Image.new("RGB", (800, 500), color=(111, 78, 55))
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestNextJsPublisher(unittest.TestCase):
    def setUp(self):
        self.config = {
            "nextjs_sites": [
                {
                    "name": "BurrPick",
                    "url": "https://burrpick.com/",
                    "api_key": "bp_test_secret_key_12345",
                }
            ],
            "selected_nextjs_site": 0,
        }

    def test_get_nextjs_site_config_strips_trailing_slash(self):
        site = nextjs_publisher.get_nextjs_site_config(self.config)
        self.assertEqual(site["name"], "BurrPick")
        self.assertEqual(site["url"], "https://burrpick.com")
        self.assertEqual(site["api_key"], "bp_test_secret_key_12345")

    @patch("nextjs_publisher.requests.get")
    def test_connection_success_and_401(self, mock_get):
        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {"ok": True, "site": "BurrPick", "version": "1.0.0"}
        mock_get.return_value = ok_resp

        res = nextjs_publisher.test_nextjs_connection("https://burrpick.com/", "bp_valid")
        self.assertTrue(res["success"])
        self.assertIn("BurrPick", res["message"])

        unauth_resp = MagicMock(status_code=401)
        mock_get.return_value = unauth_resp
        res_401 = nextjs_publisher.test_nextjs_connection("https://burrpick.com", "bp_bad")
        self.assertFalse(res_401["success"])
        self.assertIn("401", res_401["message"])

    @patch("nextjs_publisher.requests.post")
    def test_upload_image_bytes_converts_webp_and_caches_url(self, mock_post):
        resp = MagicMock(status_code=201)
        resp.json.return_value = {
            "id": 77,
            "key": "posts/2026/12/abcd-grinder.webp",
            "url": "https://media.burrpick.com/posts/2026/12/abcd-grinder.webp",
        }
        mock_post.return_value = resp

        uploaded = nextjs_publisher.upload_image_bytes(
            _make_sample_png_bytes(),
            filename="grinder.png",
            config=self.config,
            alt_text="Best Espresso Grinder",
        )
        self.assertIsNotNone(uploaded)
        self.assertEqual(uploaded["id"], 77)
        self.assertEqual(
            nextjs_publisher.get_media_url(77),
            "https://media.burrpick.com/posts/2026/12/abcd-grinder.webp",
        )
        # Verify Bearer header & WebP filename
        call_kwargs = mock_post.call_args.kwargs
        self.assertEqual(
            call_kwargs["headers"]["Authorization"], "Bearer bp_test_secret_key_12345"
        )
        self.assertEqual(call_kwargs["files"]["file"][0], "grinder.webp")
        self.assertEqual(call_kwargs["files"]["file"][2], "image/webp")

    def test_prepare_html_for_nextjs_cleans_toc_youtube_affiliate_and_faqs(self):
        hero_url = "https://media.burrpick.com/posts/2026/12/hero.webp"
        dirty_html = f"""
        <div style="text-align: center;"><img src="{hero_url}" alt="Hero"></div>
        <div style="background: #f0f9ff; padding: 20px;">
            <h2>📑 Table of Contents</h2>
            <ul><li><a href="#sec1">Section 1</a></li></ul>
        </div>
        <h2 id="sec1">Top Espresso Grinders</h2>
        <p>This is a detailed hands-on guide to flat burr and conical burr coffee grinders for home espresso setups.</p>
        <img src="https://media.burrpick.com/posts/2026/12/body.webp" alt="Body">
        <table style="background: white;"><tr><th>Model</th></tr><tr><td>DF64 Gen 2</td></tr></table>
        <a href="https://www.amazon.com/dp/B0C1234567?tag=mytag-20" rel="nofollow" style="background: orange;" onmouseover="x()">Check Price on Amazon</a>
        <div><iframe src="https://www.youtube.com/embed/coffeeVid99?rel=0"></iframe></div>
        <h2>Frequently Asked Questions</h2>
        <h3>1. What burr size is best?</h3>
        <p>64mm flat burrs offer great clarity and speed.</p>
        <h3>2. How often should I clean my grinder?</h3>
        <p>Every 2 to 4 weeks depending on bean roast level.</p>
        """

        prepared = nextjs_publisher.prepare_html_for_nextjs(
            dirty_html, featured_image_url=hero_url
        )
        out = prepared["content_html"]

        self.assertEqual(prepared["youtube_video_id"], "coffeeVid99")
        self.assertEqual(len(prepared["faqs"]), 2)
        self.assertEqual(prepared["faqs"][0]["question"], "What burr size is best?")
        self.assertNotIn("Table of Contents", out)
        self.assertNotIn("<iframe", out)
        self.assertNotIn(hero_url, out)
        self.assertNotIn("onmouseover", out)
        self.assertNotIn("Frequently Asked Questions", out)
        self.assertIn('class="abw-table-wrap"', out)
        self.assertIn('class="abw-cta-btn"', out)
        self.assertIn('nofollow sponsored noopener', out)
        self.assertIn('loading="lazy"', out)

    def test_build_products_payload_filters_invalid_and_normalizes_rating(self):
        raw = [
            {
                "asin": "B0C1234567",
                "title": "Turin DF64 Gen 2",
                "rating": "4.8 out of 5 stars",
                "image": "df64.jpg",
                "link": "https://www.amazon.com/dp/B0C1234567?tag=mytag-20",
            },
            {"asin": "BAD", "title": "Invalid Product"},
        ]
        built = nextjs_publisher.build_products_payload(
            raw, {"df64.jpg": "https://media.burrpick.com/posts/2026/12/df64.webp"}
        )
        self.assertEqual(len(built), 1)
        self.assertEqual(built[0]["asin"], "B0C1234567")
        self.assertEqual(built[0]["rating"], 4.8)
        self.assertEqual(
            built[0]["imageUrl"], "https://media.burrpick.com/posts/2026/12/df64.webp"
        )

    @patch("nextjs_publisher.requests.post")
    def test_publish_post_scheduled_sends_unix_timestamp(self, mock_post):
        resp = MagicMock(status_code=201)
        resp.json.return_value = {
            "id": 12,
            "slug": "best-espresso-grinders",
            "routePrefix": "best",
            "status": "scheduled",
            "url": "https://burrpick.com/best/best-espresso-grinders",
        }
        mock_post.return_value = resp

        future_dt = datetime.now() + timedelta(days=2)
        result = nextjs_publisher.publish_post(
            title="5 Best Espresso Grinders Under $500",
            content_html="<h2>Top Picks</h2><p>Detailed review of five espresso grinders tested hands-on for daily shots.</p>",
            post_type="roundup",
            config=self.config,
            status="schedule",
            scheduled_time=future_dt,
            categories=["Espresso Grinders"],
            keyword="best espresso grinders",
            delay_min=0,
            delay_max=0,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result["url"], "https://burrpick.com/best/best-espresso-grinders")
        sent_json = mock_post.call_args.kwargs["json"]
        self.assertEqual(sent_json["status"], "scheduled")
        self.assertEqual(sent_json["postType"], "roundup")
        self.assertIsInstance(sent_json["publishedAt"], int)
        self.assertGreater(sent_json["publishedAt"], int(datetime.now().timestamp()))

    @patch("internal_linking.requests.get")
    def test_internal_linking_excludes_static_and_legal_pages(self, mock_get):
        sitemap_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
            <url><loc>https://burrpick.com/</loc></url>
            <url><loc>https://burrpick.com/about</loc></url>
            <url><loc>https://burrpick.com/privacy-policy</loc></url>
            <url><loc>https://burrpick.com/category/espresso-grinders</loc></url>
            <url><loc>https://burrpick.com/best/espresso-grinders-under-500</loc></url>
            <url><loc>https://burrpick.com/reviews/turin-df64-gen-2</loc></url>
        </urlset>
        """
        resp = MagicMock(status_code=200, content=sitemap_xml, text=sitemap_xml.decode("utf-8"))
        mock_get.return_value = resp
        internal_linking.SITEMAP_CACHE.clear()

        links = internal_linking.fetch_sitemap_urls("https://burrpick.com/sitemap.xml")
        urls = [l["url"] for l in links]
        self.assertEqual(
            urls,
            [
                "https://burrpick.com/best/espresso-grinders-under-500",
                "https://burrpick.com/reviews/turin-df64-gen-2",
            ],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

