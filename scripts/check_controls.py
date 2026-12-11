"""Exercise the published reading controls in a fresh browser and list their external links."""

import argparse
import json
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright


def check_edition(page, url):
    # Read the exact payload used by the page, including when a new edition is being deployed.
    with page.expect_response(lambda r: urlsplit(r.url).path.endswith("/data/digest.json")) as response:
        page.goto(url, wait_until="domcontentloaded")
    response = response.value
    assert response.ok, f"Edition request returned HTTP {response.status}"
    edition = response.json()
    expect(page.locator("#article-count")).to_have_text(f"{len(edition['articles'])}편")
    return edition


def check_navigation(page):
    for link in page.locator(".main-nav a:visible, .cover-actions a, #practice-shortcut:visible, .brand, .footer-brand").all():
        target = link.get_attribute("href")
        assert target and target.startswith("#") and page.locator(target).count() == 1
        link.click()
        expect(page).to_have_url(urljoin(page.url, target))
        active = "#brief" if target == "#top" else target
        expect(page.locator(".main-nav [aria-current]")).to_have_attribute("href", active)


def check_articles(page, articles):
    rows = page.locator("#articles .article")
    filters = page.locator("#article-filters button")
    if page.locator("#article-filters").is_visible():
        for index, button in enumerate(filters.all()):
            button.click()
            topic = button.inner_text()
            expected = articles if index == 0 else [
                row for row in articles if row.get("topic") == topic
            ]
            expect(page.locator("#article-count")).to_have_text(f"{len(expected)}편")
            expect(button).to_have_attribute("aria-pressed", "true")
        filters.first.click()
    search = page.locator("#article-search")
    picker = page.locator("#procedure-filter")
    if articles:
        for group in sorted({a["procedure_group"] for a in articles if a.get("procedure_group")}):
            picker.select_option(group)
            matches = [a for a in articles if a.get("procedure_group") == group]
            expect(page.locator("#article-count")).to_have_text(f"{len(matches)}편")
            sample = matches[0]
            search.fill(group)
            expect(page.locator("#article-count")).to_have_text(f"{len(matches)}편")
            search.fill(sample["id"])
            expect(rows).to_have_count(1)
            expect(rows.first).to_have_attribute("data-paper", sample["id"])
            search.fill("")
        page.locator("#article-search").fill("__no_matching_paper__")
        expect(rows).to_have_count(0)
        page.locator("#clear-search").click()
        expect(search).to_be_focused()
        expect(page.locator("#article-count")).to_have_text(f"{len(articles)}편")
        # English and Korean titles should both find the same paper.
        for key in ["title", "title_ko"]:
            if articles[0].get(key):
                search.fill(articles[0][key])
                expect(rows.first).to_have_attribute("data-paper", articles[0]["id"])
        page.locator("#clear-search").click()
    more = page.locator("#more-articles")
    while more.is_visible():
        before = rows.count()
        more.click()
        assert before < rows.count() <= len(articles), "Show more did not reveal additional papers"
    expect(rows).to_have_count(len(articles))
    for card, article in zip(rows.all(), articles):
        expect(card.locator("h3 a")).to_have_attribute("href", article["url"])
        expect(card.locator(".article-links a")).to_have_attribute("href", article["url"])
        details = card.locator("details")
        if details.count():
            details.locator("summary").click()
            expect(details.locator(".original-title")).to_have_text(article["title"])
            details.locator("summary").click()


def check_bookmarks(page, url, has_articles):
    open_library, dialog = page.locator("#open-library"), page.locator("#library")
    if has_articles:
        save = page.locator("#articles .save-button").first
        save.click()
        expect(save).to_have_attribute("aria-pressed", "true")
        check_edition(page, url)
        expect(page.locator("#saved-count")).to_have_text("1")
    open_library.click()
    expect(dialog).to_be_visible()
    if has_articles:
        remove = dialog.locator(".save-button")
        expect(remove).to_have_count(1)
        remove.click()
        expect(page.locator("#saved-count")).to_be_hidden()
    expect(dialog.locator(".empty")).to_be_visible()
    page.locator("#close-library").click()
    expect(dialog).to_be_hidden()


def check_tips(page, tips, links):
    controls = page.locator("#tip-controls")
    if not tips:
        expect(controls).to_be_hidden()
        return
    for tip in tips:
        expect(page.locator("#tip-content h3")).to_have_text(tip["title"])
        source = page.locator("#tip-content a")
        expect(source).to_have_attribute("href", tip["url"])
        links.add(source.get_attribute("href"))
        if len(tips) > 1:
            page.locator("#tip-next").click()
    if len(tips) > 1:
        expect(page.locator("#tip-content h3")).to_have_text(tips[0]["title"])
        page.locator("#tip-prev").click()
        expect(page.locator("#tip-content h3")).to_have_text(tips[-1]["title"])
    else:
        expect(controls).to_be_hidden()


def check_channels(page, channels):
    cards = page.locator(".channel-card")
    expect(cards).to_have_count(len(channels))
    for card, channel in zip(cards.all(), channels):
        expect(card.locator(".channel-top a")).to_have_attribute("href", channel["url"])
        videos = channel.get("videos", [])
        more = card.locator(".additional-videos summary")
        if len(videos) > 1:
            more.click()
        rows = card.locator(".video-item:visible")
        expect(rows).to_have_count(len(videos))
        for row, video in zip(rows.all(), videos):
            expect(row.locator(".video-title")).to_have_attribute("href", video["url"])
            summary = video.get("summary") or {}
            points = summary.get("points", [])
            expect(row.locator(".video-points li")).to_have_count(len(points))
            if points and summary.get("basis"):
                expect(row.locator(".summary-basis a")).to_have_attribute("href", summary.get("source_url") or video["url"])
            if points and summary.get("context") and summary.get("context_url"):
                expect(row.locator(".video-context a")).to_have_attribute("href", summary["context_url"])
            segments = row.locator(".video-segment").evaluate_all("xs => xs.map(a => a.href)")
            offsets = [s for s in (summary.get("start_seconds") or [])[:len(points)] if type(s) is int and s >= 0]
            assert len(segments) == len(offsets), f"Missing timestamps in {video['url']}"
            for href, seconds in zip(segments, offsets):
                params = parse_qs(urlsplit(href).query)
                assert params.get("v") == [video["id"]] and params.get("t") == [str(seconds)], href
        if len(videos) > 1:
            more.click()
            expect(rows).to_have_count(1)


def run(url):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(locale="ko-KR", reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        edition = check_edition(page, url)
        check_navigation(page)
        check_articles(page, edition["articles"])
        links = set()
        check_tips(page, edition["tips"], links)
        news = page.locator("#health-reading-list a").evaluate_all("xs => xs.map(a => a.getAttribute('href'))")
        assert news == [item["url"] for item in edition.get("health_readings", [])], "Health reading link mismatch"
        references = edition.get("practice_references", [])
        practice = page.locator("#practice-list .practice-card")
        expect(practice).to_have_count(len(references))
        for card, ref in zip(practice.all(), references):
            expect(card.locator("h3 a")).to_have_attribute("href", ref["url"])
            expect(card.locator(".practice-note")).to_have_text(ref["note"])
        check_channels(page, edition["channels"])
        # Include collapsed disclosures and all expanded paper cards before reloading for bookmarks.
        anchors = page.locator('a[href]:not([href^="#"])')
        for href, target, rel in anchors.evaluate_all("xs => xs.map(a => [a.href, a.target, a.rel])"):
            assert urlsplit(href).scheme == "https" and target == "_blank" and "noopener" in rel.split(), href
            links.add(href)
        check_bookmarks(page, url, bool(edition["articles"]))
        browser.close()
        assert not errors, errors
    return sorted(links)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("output", nargs="?", type=Path, help="Write unique external destinations as a JSON list")
    args = parser.parse_args()
    links = run(args.url)
    if args.output:
        args.output.write_text(json.dumps(links, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Reading controls passed; {len(links)} unique external destinations.")
