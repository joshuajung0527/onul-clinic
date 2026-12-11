import io
import unittest
from unittest.mock import patch

from scripts import videos


class ChannelFeedTests(unittest.TestCase):
    def test_rejects_cross_channel_feed(self):
        xml = b'<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"><yt:channelId>wrong</yt:channelId></feed>'
        with patch.object(videos, "urlopen", return_value=io.BytesIO(xml)):
            with self.assertRaisesRegex(ValueError, "channel"):
                videos._fetch_videos(videos.CHANNELS[0][-1])

    def test_partial_outage_preserves_only_affected_channel(self):
        first, second, third = [channel[-1] for channel in videos.CHANNELS]
        previous = [{"channelId": first, "videos": [{"id": "old"}], "lastSuccessAt": "2026-12-01T00:00:00Z"}]

        def simulate_fetch(channel_id):
            if channel_id == second:
                return [{"id": "fresh"}]
            raise TimeoutError("offline")

        with (patch.object(videos, "_fetch_videos", side_effect=simulate_fetch),
              patch.object(videos.video_notes, "add_notes"),
              patch.object(videos.time, "sleep")):
            with self.assertLogs(level="WARNING"):
                rows = {row["channelId"]: row for row in videos.refresh_channels(previous)}
        self.assertEqual((rows[first]["status"], rows[first]["videos"]), ("stale", [{"id": "old"}]))
        self.assertEqual(rows[first]["lastSuccessAt"], previous[0]["lastSuccessAt"])
        self.assertEqual((rows[second]["status"], rows[second]["videos"]), ("ok", [{"id": "fresh"}]))
        self.assertEqual((rows[third]["status"], rows[third]["videos"]), ("unavailable", []))


if __name__ == "__main__":
    unittest.main()
