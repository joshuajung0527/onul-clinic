"""Check the external URLs collected by the reader's browser audit."""

import argparse
import html
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, unquote, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


LIMIT = 1_000_000
YT = "www.youtube.com"
CHALLENGE = re.compile(r"checking your browser|just a moment|captcha|access denied|verify (?:you are|you're) human|"
                       r"attention required|security checkpoint|robot (?:check|challenge)|browser verification", re.I)
MISSING = re.compile(r"^(?:404\b|410 gone|page (?:not found|unavailable)|not found\b|"
                     r"페이지를 찾을 수 없|존재하지 않는 페이지)", re.I)


def https_url(url):
    if not isinstance(url, str) or re.search(r"[\s\x00-\x1f\x7f\\]", url):
        return False
    try:
        parts = urlsplit(url)
        return bool(parts.scheme == "https" and parts.hostname and not parts.username and not parts.password
                    and parts.port in (None, 443))
    except ValueError:
        return False


class HttpsRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not https_url(newurl):
            raise ValueError("Unsafe redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass
class Response:
    status: int
    url: str
    kind: str = ""
    body: bytes = b""
    error: str = ""


class Client:
    """Each host has one serial queue, a request interval and a wall-clock budget."""
    def __init__(self):
        self.opener = build_opener(HttpsRedirect)
        self.deadline = time.monotonic() + 240
        self.last = 0.0
        self.limited = False

    def get(self, url):
        for attempt in range(2):
            if self.limited or time.monotonic() >= self.deadline:
                return Response(0, url, error="Host rate or time budget reached")
            time.sleep(max(0, self.last + (1.25 if attempt else .45) - time.monotonic()))
            self.last = time.monotonic()
            try:
                req = Request(url, headers={"User-Agent": "OnulClinic-LinkCheck/1.0 (+https://github.com/joshuajung0527/onul-clinic)"})
                timeout = 20 if urlsplit(url).hostname == "health.kdca.go.kr" else 9
                with self.opener.open(req, timeout=timeout) as res:
                    return Response(res.status, res.url, res.headers.get_content_type(), res.read(LIMIT + 1))
            except HTTPError as err:
                with err:
                    try:
                        body = err.read(24_000)
                    except (OSError, HTTPException):
                        body = b""
                    result = Response(err.code, err.url, err.headers.get_content_type(), body)
                self.limited = err.code == 429
                if err.code not in (500, 502, 503, 504):
                    return result
            except (OSError, HTTPException, ValueError) as err:
                cause = getattr(err, "reason", err)
                result = Response(0, url, error=f"{type(cause).__name__}: {str(cause)[:160]}")
        return result


class Page(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.meta, self.ids = {}, set()
        self.title, self.in_title = "", False
        self.feed(body.decode("utf-8", errors="replace"))

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            key = attr.get("name") or attr.get("itemprop") or attr.get("property")
            self.meta[key] = attr.get("content") or ""
        if "id" in attr or (tag == "a" and "name" in attr):
            self.ids.add(attr.get("id") or attr.get("name"))

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, text):
        if self.in_title:
            self.title += text


def pdf_page_count(body):
    # Fast path when the PDF declares its page count up front.
    header = re.search(rb"/Linearized\s+1\b(.{0,2000}?)endobj", body[:4096], re.S)
    count = re.search(rb"/N\s+(\d+)\b", header[1]) if header else None
    if count:
        return int(count[1])
    # Consult the actual catalog's page tree for complete, plain-object PDFs.
    # Compressed object streams and partial responses stay unverified.
    if len(body) > LIMIT or not body.rstrip().endswith(b"%%EOF"):
        return None
    def object_body(ref):
        start = rb"(?m)^" + ref[0] + rb"\s+" + ref[1] + rb"\s+obj\b"
        records = list(re.finditer(start, body))
        return body[records[-1].end():][:65_536].split(b"endobj", 1)[0] if records else b""
    roots = re.findall(rb"/Root\s+(\d+)\s+(\d+)\s+R\b", body)
    if roots:
        catalog = object_body(roots[-1])
        tree = re.search(rb"/Pages\s+(\d+)\s+(\d+)\s+R\b", catalog)
        if tree and re.search(rb"/Type\s*/Catalog\b", catalog):
            node = object_body(tree.groups())
            count = re.search(rb"/Count\s+(\d+)\b", node) if re.search(rb"/Type\s*/Pages\b", node) else None
            if count:
                return int(count[1])
    return None


def inspect_page(url, res):
    if res.error:
        return "unverified", res.error
    parts = urlsplit(url)
    page = Page(res.body) if "html" in res.kind or res.body.lstrip().lower().startswith(b"<!doctype html") else None
    if page and CHALLENGE.search(page.title):
        return "unverified", "Publisher returned a verification or access page"
    if res.status in (404, 410):
        return "broken", f"HTTP {res.status}"
    if res.status != 200:
        return "unverified", f"HTTP {res.status}"
    if parts.path.strip("/") and not urlsplit(res.url).path.strip("/"):
        return "unverified", "Deep link redirected to a homepage"
    if parts.hostname == "eutils.ncbi.nlm.nih.gov" and parts.path == "/entrez/eutils/efetch.fcgi":
        query = parse_qs(parts.query)
        if query.get("db") == ["pubmed"] and query.get("rettype") == ["abstract"] and query.get("retmode") == ["text"]:
            ids = query.get("id", [])
            if len(ids) != 1 or not re.fullmatch(r"[1-9]\d*", ids[0], re.ASCII):
                return "broken", "Invalid PubMed identifier"
            pmids = re.findall(rb"(?m)^PMID:[ \t]*(\d+)(?:[ \t]+\[[^\r\n\]]+\])?[ \t]*\r?$", res.body)
            if not pmids or res.kind != "text/plain" or not re.match(rb"\s*1\.\s+\S", res.body) or len(res.body.strip()) < 100:
                return "unverified", "NLM did not return a complete, identifiable text record"
            if pmids != [ids[0].encode()]:
                return "broken", "NLM returned a record with a different PMID"
            return "verified", "NLM text record matched the PubMed identifier"
    fragment = unquote(parts.fragment)
    if res.body.startswith(b"%PDF-"):
        if not fragment:
            return "verified", "PDF"
        if re.fullmatch(r"page=[1-9]\d*", fragment):
            count = pdf_page_count(res.body)
            if count is not None:
                return ("verified", "PDF page exists") if int(fragment[5:]) <= count else ("broken", "PDF page out of range")
            return "unverified", "PDF opened; its page count could not be established"
        return ("broken", "Invalid PDF page number") if fragment.startswith("page=") else ("unverified", "PDF fragment unconfirmed")
    if not page or not page.title.strip():
        return "unverified", "Missing document title or unrecognized response type"
    if MISSING.match(page.title.strip()):
        return "broken", "Publisher returned a not-found page"
    if parts.path.lower().endswith(".pdf") or res.kind == "application/pdf":
        return "unverified", "Response was not the linked PDF"
    if parts.hostname == "pubmed.ncbi.nlm.nih.gov" and parts.path.strip("/").isdigit():
        pmid = page.meta.get("citation_pmid")
        if not pmid:
            return "unverified", "PubMed did not provide article metadata"
        if pmid != parts.path.strip("/"):
            return "broken", "PubMed returned a different article"
    if parts.hostname == YT and parts.path.startswith("/channel/"):
        if page.meta.get("identifier") != parts.path.rsplit("/", 1)[-1]:
            return "unverified", "YouTube did not confirm the channel identity"
    if fragment and fragment not in page.ids:
        return "unverified", "HTML fragment not confirmed in the response"
    return "verified", "Publisher page"


def watch_target(url):
    parts = urlsplit(url)
    args = parse_qs(parts.query, keep_blank_values=True)
    ids = args.get("v", [])
    if len(ids) != 1 or not re.fullmatch(r"[\w-]{11}", ids[0], re.ASCII):
        raise ValueError("Invalid YouTube video identifier")
    offset = args.get("t")
    if offset is not None and (len(offset) != 1 or not re.fullmatch(r"\d{1,9}", offset[0], re.ASCII)):
        raise ValueError("Invalid YouTube timestamp")
    return ids[0], int(offset[0]) if offset else None


@lru_cache(maxsize=1)
def reviewed_durations():
    path = Path(__file__).with_name("reviewed_video_durations.json")
    return json.loads(path.read_text(encoding="utf-8"))


def current_duration(body, video_id):
    page = Page(body)
    if page.meta.get("identifier") == video_id:
        value = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", page.meta.get("duration", ""))
        if value and any(value.groups()):
            return sum(int(n or 0) * unit for n, unit in zip(value.groups(), (3600, 60, 1))) or None
    # Some YouTube watch pages use the public player document instead of duration meta tags.
    text = body.decode("utf-8", errors="replace")
    marker = re.search(r"\bytInitialPlayerResponse\s*=\s*", text)
    if marker:
        try:
            player, _ = json.JSONDecoder().raw_decode(text, marker.end())
            details = player["videoDetails"]
            seconds = int(details["lengthSeconds"])
            if details["videoId"] == video_id and seconds > 0:
                return seconds
        except (KeyError, TypeError, ValueError):
            pass  # A restriction page or partial response can omit the public player data.
    return None


def check_video(client, video_id, entries):
    watch = f"https://{YT}/watch?v={video_id}"
    res = client.get(f"https://{YT}/oembed?" + urlencode({"url": watch, "format": "json"}))
    try:
        data = json.loads(res.body) if res.status == 200 else {}
        confirmed = (isinstance(data, dict) and data.get("provider_name") == "YouTube" and data.get("title")
                     and re.search(r"/embed/" + re.escape(video_id) + r"[\"?]", str(data.get("html", ""))))
    except (ValueError, UnicodeError):
        confirmed = False
    if not confirmed:
        reason = res.error or f"oEmbed HTTP {res.status}; availability and embed permissions can differ"
        return [(url, "unverified", reason) for url, _ in entries]
    duration, recorded = None, {}
    if any(sec is not None for _, sec in entries):
        res = client.get(watch)
        if res.status == 200:
            duration = current_duration(res.body, video_id)
        if duration is None:
            observed = reviewed_durations()
            candidate = observed["videos"].get(video_id, {})
            if candidate.get("title") == data["title"]:
                recorded = candidate
    results = []
    for url, sec in entries:
        if sec is None:
            results.append((url, "verified", "YouTube oEmbed confirmed the video"))
        elif duration is None and recorded and sec < recorded["seconds"]:
            reason = (f"Video identity confirmed via oEmbed; offset {sec}s was within the {recorded['seconds']}s "
                      f"duration observed {observed['observed_on']}. Current duration unverified; videos can be trimmed.")
            results.append((url, "recorded", reason))
        elif duration is None:
            results.append((url, "unverified", "Video and offset format confirmed; public duration unavailable"))
        elif sec >= duration:
            results.append((url, "broken", f"Timestamp {sec}s falls outside the {duration}s video"))
        else:
            results.append((url, "verified", "Video and timestamp range confirmed against public duration"))
    return results


def check_host(urls):
    client, videos, results = Client(), defaultdict(list), []
    for url in urls:
        parts = urlsplit(url)
        if parts.hostname == YT and parts.path == "/watch":
            try:
                video_id, sec = watch_target(url)
                videos[video_id].append((url, sec))
            except ValueError as err:
                results.append((url, "broken", str(err)))
        else:
            base = urlunsplit(parts._replace(fragment=""))
            results.append((url, *inspect_page(url, client.get(base))))
    for vid, entries in videos.items():
        results.extend(check_video(client, vid, entries))
    return results


def main(path):
    urls = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(urls, list) or not urls or any(not isinstance(url, str) for url in urls):
        raise ValueError("Expected a nonempty JSON array of URL strings")
    groups, results = defaultdict(list), []
    for url in sorted(set(urls)):
        if https_url(url):
            groups[urlsplit(url).hostname].append(url)
        else:
            results.append((url, "broken", "Invalid HTTPS URL"))
    with ThreadPoolExecutor(max_workers=8) as pool:
        for batch in pool.map(check_host, groups.values()):
            results.extend(batch)
    counts = Counter(status for _, status, _ in results)
    timestamp_count = sum(reason == "Video and timestamp range confirmed against public duration" for _, _, reason in results)
    summary = (f"{len(results)} distinct external links: {counts['verified']} verified, {counts['broken']} broken, "
               f"{counts['unverified']} unverified, {counts['recorded']} checked against a prior duration only. "
               f"{timestamp_count} YouTube timestamps confirmed against currently available video duration.")
    if counts['recorded']:
        summary += f" Prior durations were observed on {reviewed_durations()['observed_on']}; those ranges have no live duration confirmation."
    print(summary)
    notes = []
    for url, status, reason in sorted(results):
        if status != "verified":
            print(f"{status}: {url!r} — {reason}")
            notes.append(f"<li><strong>{status}</strong> <code>{html.escape(ascii(url)[1:-1])}</code> — {html.escape(reason)}</li>")
    if output := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(output, "a", encoding="utf-8") as stream:
            stream.write("\n### External link checks\n\n" + summary + "\n\n")
            if notes:
                stream.write("<ul>\n" + "\n".join(notes) + "\n</ul>\n")
    return int(counts["broken"] > 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("urls", help="JSON array of external links from the rendered site")
    try:
        sys.exit(main(parser.parse_args().urls))
    except (OSError, ValueError) as err:
        sys.exit(str(err))
