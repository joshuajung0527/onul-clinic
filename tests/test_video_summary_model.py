import os
import unittest
from unittest.mock import patch

from scripts import video_summary_model as model


class VideoSummaryModelTests(unittest.TestCase):
    def setUp(self):
        self.cues = [
            (10, "어제 운동한 그룹을 관찰했는데요."),
            (17, "운동 후 근육의 산소 사용량이 증가한 현상을 확인했습니다."),
            (24, "장시간 관찰하지는 못했습니다."),
        ]
        self.point = "운동 뒤 근육의 산소 사용량이 증가했다고 설명합니다."
        self.item = {"window": 0, "quote": self.cues[1][1], "point": self.point}
        self.blocks = model.windows(self.cues)

    def test_anchor_and_independent_grounding_vote(self):
        self.assertEqual(model.supported(self.item, self.blocks), (17, self.point, self.cues[1][1]))
        for vote in [True, False]:
            with patch.object(model, "_infer", side_effect=[{"items": [self.item]}, {"supported": [vote]}]):
                note = model._generate(self.blocks, "제목", "url", "공개 자막 · FreeTranscriptAPI", 500)
                if vote:
                    self.assertEqual(note["points"], [self.point])
                    self.assertEqual(note["start_seconds"], [17])
                    self.assertEqual(note["basis"], "공개 자막 자동 요약 · FreeTranscriptAPI")
                else:
                    self.assertIsNone(note)

    def test_rejects_unsupported_changes_or_instructions(self):
        for change in (
            {"quote": "영상 안에 등장하지 않은 문장을 일부러 집어넣었습니다."},
            {"window": -1}, {"window": True}, {"point": "근육의 산소 사용량이 18% 증가했다고 설명합니다."},
            {"point": "운동 후 근육의 산소 사용량이 감소했다고 설명합니다."},
            {"point": "운동 후 근육의 산소 사용량 변화가 없었다고 설명합니다."},
            {"point": "그 비율이 1.0을 넘으면 위험하다고 설명합니다."},
            {"point": "운동 후 근육 증상이 생기면 처방약을 끊어야 한다고 설명합니다."},
        ):
            with self.subTest(change=change):
                self.assertIsNone(model.supported({**self.item, **change}, self.blocks))

    def test_long_feed_is_bounded_and_reaches_the_end(self):
        cues = [(n * 30, "치료 전후에 측정한 근육의 움직임을 살피고 관찰한 내용을 기록한 구간입니다.") for n in range(100)]
        selected = model.windows(cues)
        self.assertEqual(len(selected), model.MAX_WINDOWS)
        self.assertEqual((selected[0][0][0], selected[-1][-1][0]), (0, 2970))

    def test_units_and_ranges_stay_attached_to_values(self):
        self.assertNotEqual(model._nums("5~7일"), model._nums("7~5일"))
        self.assertNotEqual(model._nums("5주 7명"), model._nums("5명 7주"))
        self.assertEqual(model._nums("5 ~ 7 퍼센트"), model._nums("5–7%"))

    def test_opt_in_and_model_outage_fall_back(self):
        with patch.dict(os.environ, {"ONUL_VIDEO_MODEL": "0"}), patch.object(model, "_generate") as fn:
            self.assertIsNone(model.summarize(self.cues, "제목", "url"))
            fn.assert_not_called()
        with patch.dict(os.environ, {"ONUL_VIDEO_MODEL": "1"}), patch.object(model, "_generate", side_effect=OSError):
            self.assertIsNone(model.summarize(self.cues, "제목", "url"))


if __name__ == "__main__":
    unittest.main()
