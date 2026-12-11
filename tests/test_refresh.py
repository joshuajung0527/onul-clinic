import unittest
from datetime import date
from unittest.mock import Mock

from scripts.refresh import refresh_section


class ClinicalOutageTests(unittest.TestCase):
    def test_failure_keeps_articles_and_original_success_time(self):
        previous = {
            "articles": [{"id": "123"}],
            "status": {"clinical": {"state": "ok", "verified_at": "2026-12-09T06:17:00+09:00"}},
        }
        articles, status = refresh_section(Mock(side_effect=TimeoutError), "articles", "clinical",
                                          date(2026, 12, 11), "2026-12-11T06:17:00+09:00", previous)
        self.assertEqual(articles, previous["articles"])
        self.assertEqual(status, {"state": "stale", "verified_at": "2026-12-09T06:17:00+09:00"})

    def test_failure_without_a_saved_edition_is_unavailable(self):
        articles, status = refresh_section(Mock(return_value=[]), "articles", "clinical",
                                          date(2026, 12, 11), "2026-12-11T06:17:00+09:00", {})
        self.assertEqual(articles, [])
        self.assertEqual(status, {"state": "unavailable", "verified_at": None})
