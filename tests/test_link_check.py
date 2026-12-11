import json
import unittest
from unittest.mock import Mock, patch

from scripts.check_links import Response, check_video, current_duration, https_url, inspect_page, watch_target


class LinkChecks(unittest.TestCase):
    def test_soft_errors_and_pubmed_challenges(self):
        url = "https://pubmed.ncbi.nlm.nih.gov/123/"
        def status(title, meta=b"", code=200):
            body = b"<title>" + title + b"</title>" + meta
            return inspect_page(url, Response(code, url, "text/html", body))[0]
        self.assertEqual(status(b"Just a moment..."), "unverified")
        self.assertEqual(status(b"NCBI", code=403), "unverified")
        self.assertEqual(status(b"Page not found"), "broken")
        self.assertEqual(status(b"Article", b"<meta name='citation_pmid' content='321'>"), "broken")
        self.assertEqual(status(b"Article", b"<meta name='citation_pmid' content='123'>"), "verified")

    def test_pdf_and_html_fragments(self):
        url = "https://example.org/file"
        pdf = Response(200, url, "application/pdf", b"%PDF-1.7\n1 0 obj<</Linearized 1/L 500/N 3>>endobj")
        self.assertEqual(inspect_page(url + "#page=3", pdf)[0], "verified")
        self.assertEqual(inspect_page(url + "#page=4", pdf)[0], "broken")
        pdf.body = b"%PDF-1.7\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Count 16>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"
        self.assertEqual(inspect_page(url + "#page=16", pdf)[0], "verified")
        page = Response(200, url, "text/html", b"<title>Study</title><h2 id='group A'>Example</h2>")
        self.assertEqual(inspect_page(url + "#group%20A", page)[0], "verified")
        self.assertEqual(inspect_page(url + "#missing", page)[0], "unverified")

    def test_nlm_text_record_identity(self):
        url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=123&rettype=abstract&retmode=text"
        text = b"1. Journal. 2026.\n\nStudy title\n\n" + b"Research abstract. " * 10 + b"\n\nPMID: 123\r\n"
        for body, expected in [(text, "verified"), (text.replace(b"PMID: 123", b"PMID: 123 [Indexed for MEDLINE]"), "verified"),
                               (text.replace(b"PMID: 123", b"PMID: 4123"), "broken"),
                               (b"", "unverified"), (b"Error fetching PMID: 123", "unverified")]:
            self.assertEqual(inspect_page(url, Response(200, url, "text/plain", body))[0], expected)

    def test_oembed_and_timestamps_share_one_video_and_one_duration(self):
        vid = "1234567890a"
        url = "https://www.youtube.com/watch?v=" + vid
        entries = [(url, None), (url + "&t=0", 0), (url + "&t=90", 90)]
        data = {"title": "Video", "provider_name": "YouTube", "html": '<iframe src="https://www.youtube.com/embed/' + vid + '?x=1"></iframe>'}
        meta = f'<meta itemprop="identifier" content="{vid}"><meta itemprop="duration" content="PT1M30S">'
        client = Mock()
        client.get.side_effect = [Response(200, url, "application/json", json.dumps(data).encode()),
                                  Response(200, url, "text/html", meta.encode())]
        self.assertEqual([s for _, s, _ in check_video(client, vid, entries)], ["verified", "verified", "broken"])
        self.assertEqual(client.get.call_count, 2)
        client.get.side_effect = [Response(404, url)]
        self.assertTrue(all(s == "unverified" for _, s, _ in check_video(client, vid, entries)))
        client.get.side_effect = [Response(200, url, body=json.dumps(data).encode()), Response(403, url)]
        self.assertEqual([s for _, s, _ in check_video(client, vid, entries)], ["verified", "unverified", "unverified"])

    def test_invalid_offset_and_scheme(self):
        self.assertFalse(https_url("http://example.org/"))
        self.assertFalse(https_url("https://u:p@example.org/"))
        self.assertFalse(https_url("https://example.org:bad/path"))
        url = "https://www.youtube.com/watch?v=1234567890a"
        for suffix in ("&t=-1", "&t=1.1", "&t=0&t=4", "&t="):
            with self.assertRaises(ValueError):
                watch_target(url + suffix)

    def test_reviewed_duration_is_labelled_separately_and_bound_to_title_and_id(self):
        vid = "1234567890a"
        url = "https://www.youtube.com/watch?v=" + vid
        snapshot = {"observed_on": "2026-12-11", "videos": {vid: {"title": "Video", "seconds": 55}}}
        data = {"title": "Video", "provider_name": "YouTube", "html": f'<iframe src="/embed/{vid}"></iframe>'}
        client = Mock()
        entries = [(url, None), (url + "&t=30", 30), (url + "&t=55", 55)]
        with patch("scripts.check_links.reviewed_durations", return_value=snapshot):
            for title, expected in [("Video", "recorded"), ("Renamed", "unverified")]:
                data["title"] = title
                client.get.side_effect = [Response(200, url, body=json.dumps(data).encode()), Response(403, url)]
                result = check_video(client, vid, entries)
                self.assertEqual([r[1] for r in result], ["verified", expected, "unverified"])
                if expected == "recorded":
                    self.assertIn("2026-12-11", result[1][2])
                    self.assertIn("Current duration unverified", result[1][2])
        player = b'var ytInitialPlayerResponse = {"videoDetails":{"videoId":"1234567890a","lengthSeconds":"30"}};'
        self.assertEqual(current_duration(player, vid), 30)
        self.assertIsNone(current_duration(player, "other000000"))
