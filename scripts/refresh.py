"""Build the Korean daily edition, preserving source dates across outages."""

import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from urllib.error import URLError
from xml.etree.ElementTree import ParseError
from http.client import HTTPException

from scripts import clinical, health, health_news, videos


DATA = Path(__file__).resolve().parents[1] / "static" / "data"
SEOUL = timezone(timedelta(hours=9))


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def write_json(path, data):
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def refresh_section(fetch, key, status_key, day, now, previous):
    try:
        records = fetch(day)
        if not records:
            raise ValueError("source returned no usable records")
        return records, {"state": "ok", "verified_at": now}
    except (OSError, URLError, HTTPException, ParseError, ValueError, KeyError, RuntimeError) as error:
        logging.warning("%s refresh failed: %s", status_key, error)
        cached = previous.get(key, [])
        last_success = previous.get("status", {}).get(status_key, {}).get("verified_at")
        return cached, {"state": "stale" if cached else "unavailable", "verified_at": last_success}


def channel_view(channel):
    return {
        "id": channel["id"],
        "name": channel["name"],
        "description": channel["fullName"],
        "url": channel["url"],
        "status": channel["status"],
        "verified_at": channel["lastSuccessAt"],
        "videos": [
            {"title": row["title"], "url": row["url"], "published": row["publishedAt"],
             "thumbnail": row["thumbnail"], "id": row["id"], "summary": row.get("summary")}
            for row in channel["videos"]
        ],
    }


def main():
    started = datetime.now(SEOUL)
    now = started.isoformat(timespec="seconds")
    day = started.date()
    previous = read_json(DATA / "digest.json", {})
    with ThreadPoolExecutor(max_workers=3) as pool:
        channel_task = pool.submit(videos.refresh_channels)
        health_task = pool.submit(refresh_section, health_news.fetch_health_readings,
                                  "health_readings", "health_readings", day, now, previous)
        fetch_articles = partial(clinical.fetch_articles, previous_articles=previous.get("articles", []))
        articles, clinical_status = refresh_section(fetch_articles, "articles", "clinical", day, now, previous)
        readings, health_status = health_task.result()
        channels = channel_task.result()
    video_state = "ok" if all(c["status"] == "ok" for c in channels) else "stale"
    if not any(c["videos"] for c in channels):
        video_state = "unavailable"
    # A shared verification time only applies when every channel has succeeded.
    last_checked = [c["lastSuccessAt"] for c in channels if c["lastSuccessAt"]]
    video_status = {"state": video_state,
                    "verified_at": min(last_checked) if len(last_checked) == len(channels) else None}
    digest = {
        "checked_at": now,
        "articles": articles,
        "tips": health.get_tips(day),
        "health_readings": readings,
        "practice_references": json.loads((DATA / "practice-references.json").read_text(encoding="utf-8")),
        "channels": [channel_view(c) for c in channels],
        "status": {"clinical": clinical_status, "videos": video_status, "health_readings": health_status},
    }
    DATA.mkdir(parents=True, exist_ok=True)
    write_json(DATA / "channels.json", channels)
    write_json(DATA / "digest.json", digest)
    report = [f"Edition {day} (Asia/Seoul)", f"PubMed: {clinical_status['state']} ({len(articles)})",
              f"KDCA: {health_status['state']} ({len(readings)})",
              f"진료 참고자료: {len(digest['practice_references'])}편"]
    for channel in channels:
        count = sum(bool((row.get("summary") or {}).get("points")) for row in channel["videos"])
        report.append(f"{channel['name']}: {channel['status']} · 핵심 내용 {count}/{len(channel['videos'])}편")
    print("\n".join(report))
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            output.write("\n".join("- " + line for line in report) + "\n")
    if any(source["state"] != "ok" for source in digest["status"].values()):
        print("::warning::A source could not be refreshed. Check the last-success times in the edition.")


if __name__ == "__main__":
    main()
