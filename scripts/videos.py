"""Refresh the requested creators' public YouTube Atom feeds."""

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

if __package__:
    from . import video_notes
else:
    import video_notes


CHANNELS = (
    ("dr-cho", "닥터조", "닥터조의 건강이야기", "@drjoshuacho", "UCvJweEBlMAB4DrcxJYZHXAA"),
    ("dr-three", "닥터쓰리", "닥터쓰리 - 한미일의사의 쉬운 의학", "@doctor333", "UCkpAw1Z13syiCKj_igxK_xA"),
    ("dr-duk", "닥터덕", "닥터덕 Dr Duk", "@DrDuk", "UC9NCnL0ZJmx33uL5GtkvsyQ"),
)
SNAPSHOT = Path(__file__).resolve().parents[1] / "static" / "data" / "channels.json"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def _fetch_videos(channel_id):
    url = "https://www.youtube.com/feeds/videos.xml?channel_id=" + channel_id
    request = Request(url, headers={"User-Agent": "OnulClinic/1.0", "Accept-Language": "ko"})
    with urlopen(request, timeout=15) as response:
        feed = ElementTree.fromstring(response.read(1024 * 1024))
    # YouTube currently omits the UC prefix from the feed header but includes it on each entry.
    if feed.findtext("yt:channelId", namespaces=NS) not in (channel_id, channel_id[2:]):
        raise ValueError("Unexpected YouTube channel in feed header")
    videos = {}
    for entry in feed.findall("a:entry", NS):
        if entry.findtext("yt:channelId", namespaces=NS) != channel_id:
            raise ValueError("Unexpected YouTube channel on a video")
        video_id = entry.findtext("yt:videoId", default="", namespaces=NS)
        title = entry.findtext("a:title", default="", namespaces=NS).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) or not title:
            continue
        date = entry.findtext("a:published", default="", namespaces=NS)
        try:
            published = datetime.fromisoformat(date.replace("Z", "+00:00"))
        except ValueError:
            continue
        if published.tzinfo is None:
            continue
        videos[video_id] = {
            "id": video_id,
            "title": title,
            "url": "https://www.youtube.com/watch?v=" + video_id,
            "publishedAt": published.astimezone(timezone.utc).isoformat(timespec="seconds"),
            "thumbnail": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            "_description": entry.findtext("{http://search.yahoo.com/mrss/}group/{http://search.yahoo.com/mrss/}description") or "",
        }
    if not videos:
        raise ValueError("No usable videos in channel feed")
    return sorted(videos.values(), key=lambda row: row["publishedAt"], reverse=True)[:8]


def refresh_channels(previous=None):
    """Return per-channel snapshots, retaining each channel's last successful read on error."""
    if previous is None:
        previous = json.loads(SNAPSHOT.read_text(encoding="utf-8")) if SNAPSHOT.is_file() else []
    cached = {row["channelId"]: row for row in previous}
    reviewed = video_notes.load_reviewed_notes()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def refresh(channel):
        key, name, full_name, handle, channel_id = channel
        record = {
            "id": key, "channelId": channel_id, "name": name, "fullName": full_name,
            "handle": handle, "url": "https://www.youtube.com/channel/" + channel_id,
            "checkedAt": now,
        }
        old = cached.get(channel_id, {})
        for attempt in range(2):
            try:
                videos = _fetch_videos(channel_id)
            except (OSError, HTTPException, URLError, ElementTree.ParseError, ValueError) as exc:
                if attempt == 0:
                    time.sleep(1)
                else:
                    logging.warning("YouTube %s: %s", handle, exc)
            else:
                video_notes.add_notes(videos, reviewed, old.get("videos", []))
                return {**record, "status": "ok", "lastSuccessAt": now, "videos": videos}
        videos = old.get("videos", [])
        video_notes.add_notes(videos, reviewed, videos, fresh=False)
        return {
            **record, "status": "stale" if videos else "unavailable",
            "lastSuccessAt": old.get("lastSuccessAt"), "videos": videos,
        }

    with ThreadPoolExecutor(max_workers=len(CHANNELS)) as executor:
        return list(executor.map(refresh, CHANNELS))


if __name__ == "__main__":
    channels = refresh_channels()
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    temporary = SNAPSHOT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(channels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(SNAPSHOT)
    print(", ".join(f"{row['handle']}: {row['status']} ({len(row['videos'])})" for row in channels))
