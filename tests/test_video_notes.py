import io
import json
import os
import unittest
from types import SimpleNamespace
from urllib.error import HTTPError
from unittest.mock import Mock, patch

from scripts import video_notes


class VideoNoteTests(unittest.TestCase):
    url = "https://www.youtube.com/watch?v=testvideo12"

    def setUp(self):
        self.env = patch.dict(os.environ, {"ONUL_VIDEO_MODEL": "0"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_caption_times_and_language(self):
        rows = ["0:00\n0초\n[음악]", "0:08\n8초\n이 연구에서는 일주일간 아침과 저녁 혈압을 비교했습니다.",
                "1:02\n1분 2초\n연구 결과 시간대별 혈압 측정값에 차이가 있었습니다."]
        cues = video_notes.visible_cues(rows[1:])
        note = video_notes._caption_excerpts(cues, self.url)
        self.assertEqual(note["basis"], "공개 자막 발췌")
        self.assertEqual(note["points"], [cue[1] for cue in cues])
        self.assertEqual(note["start_seconds"], [8, 62])

    def test_chapters_retain_meaningful_detail_and_times(self):
        description = "0:00 인트로\n0:10 자세에 따른 혈압 차이\n1:35 정확한 혈압 측정 시점\n2:40 수면과 혈압의 관계"
        note = video_notes.description_note(description, "혈압 이야기", self.url)
        self.assertEqual(note["basis"], "제작자 챕터 발췌")
        self.assertEqual(note["start_seconds"], [10, 95, 160])
        self.assertEqual(note["source_url"], self.url)

    def test_promotional_or_other_episodes_are_not_summaries(self):
        description = ("궁금하면 구독해 주세요!\n이영훈 3부 : 이전 연구는 다른 결과를 보였습니다.\n"
                       "닥터덕 추천영양제 : https://example.org\n다음 편은 월요일에 공개합니다.")
        self.assertIsNone(video_notes.description_note(description, "혈관 연구", self.url))
        self.assertIsNone(video_notes.description_note("LDL 수치는 얼마나 줄었을까요?", "LDL 수치", self.url))

    def test_excerpts_do_not_turn_drug_instructions_into_a_takeaway(self):
        risky = "혈압이 내려가면 다음 날부터 약을 끊으세요."
        self.assertIsNone(video_notes.description_note(risky, "혈압 설명", self.url))
        self.assertIsNone(video_notes._caption_excerpts([(8, risky)], self.url, "혈압 설명"))

    def test_incomplete_and_deictic_caption_segments_are_omitted(self):
        cues = [(0, "혈압 수치에 영향을 미치는"),
                (4, "이런 분들은 검사하면 여러 가지 방법이 있겠죠.")]
        self.assertIsNone(video_notes._caption_excerpts(cues[:1], self.url))
        self.assertIsNone(video_notes._caption_excerpts(cues[1:], self.url))
        self.assertIsNone(video_notes._caption_excerpts([(59, "그래서 1.0이 넘어가기 시작하면 위험합니다.")], self.url))

    def test_fresh_description_and_reviewed_note_take_effect(self):
        row = {"id": "testvideo12", "url": self.url, "title": "연구 소개",
               "_description": "비타민 섭취량과 질환 위험을 비교한 연구에서 유의한 차이가 없었습니다."}
        with (patch.dict("sys.modules", {"playwright.sync_api": None}),
              patch.object(video_notes, "provider_note", return_value=None)):
            video_notes.add_notes([row], {})
        self.assertEqual(row["summary"]["basis"], "제작자 설명 발췌")
        self.assertNotIn("_description", row)
        reviewed = {"basis": "자막 요약", "points": ["검토한 요약입니다."], "source_url": self.url}
        video_notes.add_notes([row], {row["id"]: reviewed}, [row], fresh=False)
        self.assertEqual(row["summary"], reviewed)

    def test_outage_keeps_old_note_without_exposing_transcript(self):
        old = {"basis": "공개 자막 발췌", "points": ["혈압 측정값은 시간대에 따라 차이가 났습니다."],
               "source_url": self.url, "start_seconds": [21]}
        row = {"id": "testvideo12", "url": self.url, "title": "혈압", "summary": old}
        video_notes.add_notes([row], {}, [row], fresh=False)
        self.assertEqual(row["summary"], old)
        row.pop("summary")
        video_notes.add_notes([row], {}, fresh=False)
        self.assertEqual(row["summary"]["points"], [])

    def test_anonymous_provider_checks_video_title_and_actual_language(self):
        data = {"title": "혈압 연구", "language": "ko", "transcript": [
            {"start": 21.4, "text": "이 연구에서는 일주일간 아침과 저녁의 혈압을 비교했습니다."}
        ]}
        for lang, title, expected in [("en", "혈압 연구", False), ("ko", "다른 영상", False), ("ko", "혈압  연구", True)]:
            with self.subTest(lang=lang, title=title):
                buffer = io.BytesIO(json.dumps({**data, "language": lang}).encode())
                buffer.headers = {"X-RateLimit-Remaining": "2"}
                with (patch.object(video_notes, "urlopen", return_value=buffer),
                      patch.object(video_notes, "_provider_remaining", 3)):
                    note = video_notes.provider_note("testvideo12", self.url, title)
                    self.assertEqual(bool(note), expected)
                    if note:
                        self.assertEqual(note["basis"], "공개 자막 발췌 · FreeTranscriptAPI")
                        self.assertEqual(note["start_seconds"], [21])

    def test_rate_limit_stops_all_further_anonymous_requests(self):
        error = HTTPError("https://example.com", 429, "rate limit", {}, None)
        with (patch.object(video_notes, "_provider_remaining", 3),
              patch.object(video_notes, "urlopen", side_effect=error) as fetch):
            for _ in range(2):
                self.assertIsNone(video_notes.provider_note("testvideo12", self.url, "혈압 연구"))
            self.assertEqual(fetch.call_count, 1)

    def test_model_uses_real_source_and_preserves_fallback(self):
        cues = [(8, "연구에서 아침과 저녁의 혈압 측정값 차이를 비교했습니다.")]
        summary = {"points": ["연구에서는 아침·저녁 혈압을 비교했다."], "source_url": self.url,
                   "start_seconds": [8], "basis": "공개 자막 자동 요약 · FreeTranscriptAPI"}
        summarize = Mock(return_value=summary)
        with (patch.dict(os.environ, {"ONUL_VIDEO_MODEL": "1"}),
              patch.dict("sys.modules", {"scripts.video_summary_model": SimpleNamespace(summarize=summarize)})):
            self.assertEqual(video_notes.note_from_cues(cues, self.url, "혈압", "공개 자막 · FreeTranscriptAPI"), summary)
            summarize.assert_called_once_with(cues, "혈압", self.url, source_label="공개 자막 · FreeTranscriptAPI")
            summarize.return_value = None
            self.assertEqual(video_notes.note_from_cues(cues, self.url, "혈압")["basis"], "공개 자막 발췌")

    def test_model_upgrade_keeps_cached_excerpt_and_does_not_retry_next_run(self):
        row = {"id": "testvideo12", "url": self.url, "title": "혈압"}
        old = {"basis": "공개 자막 발췌", "points": ["혈압 연구에서 아침과 저녁의 측정값을 비교했습니다."],
               "source_url": self.url}
        with (patch.dict(os.environ, {"ONUL_VIDEO_MODEL": "1"}),
              patch.dict("sys.modules", {"playwright.sync_api": None}),
              patch.object(video_notes, "provider_note", return_value=None) as provider):
            video_notes.add_notes([row], {}, [{**row, "summary": old}])
            self.assertEqual(row["summary"], old)
            self.assertIn("model_checked_on", row)
            video_notes.add_notes([dict(row)], {}, [row])
            self.assertEqual(provider.call_count, 1)
