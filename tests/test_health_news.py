from datetime import date
from email.message import Message
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from scripts.health_news import fetch_health_readings


def row(sn, month, title="새 <strong>건강</strong> &amp; 소식"):
    return (f"""<tr><td><a href="javascript:fn_goView('{sn}', '제목');">{title}</a></td>"""
            f"""<td class="col-regist-dt">{month}</td></tr>""")


def fetch(rows):
    response = BytesIO(("<table>" + rows + "</table>").encode("utf-8"))
    response.headers = Message()
    with patch("scripts.health_news.urlopen", return_value=response):
        return fetch_health_readings(date(2026, 12, 11))


class MonthlyHealthTest(TestCase):
    def test_list_normalizes_titles_and_preserves_real_months_and_ids(self):
        rows = "".join(row(sn, month) for sn, month in [
            (1, "2026-10"), (2, "2026-11"), (3, "2027-01"), (1, "2026-10"),
            (4, "2026-09"), (5, "2026-08"), (6, "2026-00")])
        articles = fetch(rows)
        self.assertEqual([a["published"] for a in articles], ["2026-11", "2026-10", "2026-09"])
        self.assertEqual(articles[0]["title"], "새 건강 & 소식")
        self.assertTrue(articles[0]["url"].endswith("thtimtCntntsView.do?thtimt_cntnts_sn=2"))

    def test_unrecognized_markup_surfaces_failure_for_cache_fallback(self):
        with self.assertRaises(ValueError):
            fetch(row("broken", "2026-12"))
