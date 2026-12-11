"""Read dated headlines from KDCA's public monthly health information list."""

import re
from datetime import date
from html.parser import HTMLParser
from urllib.request import Request, urlopen


BASE = "https://health.kdca.go.kr/healthinfo/biz/health/ntcnInfo/healthSourc/thtimtCntnts/"
LIST_URL = BASE + "thtimtCntntsMain.do"
ARTICLE_URL = BASE + "thtimtCntntsView.do?thtimt_cntnts_sn="


class MonthlyList(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
        self.in_row = False
        self.article_id = ""
        self.field = ""
        self.parts = {}

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "tr":
            self.in_row = True
            self.article_id = self.field = ""
            self.parts = {"title": [], "published": []}
        elif self.in_row and tag == "a":
            # The public list opens the detail page through a form with this
            # numeric ID. Extract the ID only; never execute its JavaScript.
            match = re.match(r"""javascript:\s*fn_goView\(\s*['"](\d+)['"]\s*,""",
                             fields.get("href") or "", flags=re.I)
            if match:
                self.article_id = match[1]
                self.field = "title"
        elif self.in_row and tag == "td" and "col-regist-dt" in (fields.get("class") or "").split():
            self.field = "published"

    def handle_data(self, data):
        if self.field:
            self.parts[self.field].append(data)

    def handle_endtag(self, tag):
        if tag in ("a", "td"):
            self.field = ""
        if tag == "tr" and self.in_row:
            self.in_row = False
            title = " ".join("".join(self.parts["title"]).split())
            month = "".join(self.parts["published"]).strip()
            if self.article_id and title and re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", month):
                self.items.append({"title": title, "url": ARTICLE_URL + self.article_id,
                                   "published": month, "source": "질병관리청 국가건강정보포털"})


def fetch_health_readings(as_of: date) -> list[dict[str, str]]:
    """Return the newest three eligible official articles, retaining month precision."""
    request = Request(LIST_URL, headers={"User-Agent": "OnulClinicReading/1.0"})
    with urlopen(request, timeout=20) as response:
        html = response.read().decode(response.headers.get_content_charset() or "utf-8")
    parser = MonthlyList()
    parser.feed(html)
    parser.close()
    articles = sorted(parser.items, key=lambda item: item["published"], reverse=True)
    unique = {}
    for article in articles:
        if article["published"] <= as_of.strftime("%Y-%m"):
            unique.setdefault(article["url"], article)
    if not unique:
        raise ValueError("KDCA returned no eligible dated health articles")
    return list(unique.values())[:3]
