"""回归检查：多镜头时长分配、字幕完整性和固定机位切分。"""
import re
import unittest
from unittest.mock import patch

from skills.pull_and_tag import split_shots
from skills.video_assemble import shot_windows, subtitle_cues


class EditingTests(unittest.TestCase):
    def test_short_narration_keeps_both_selected_shots_in_order(self):
        shots = [
            {"video_path": "blue.mp4", "start": 195.0, "end": 204.0},
            {"video_path": "red.mp4", "start": 24.0, "end": 36.0},
        ]
        windows = shot_windows(shots, 3.858458)
        self.assertEqual([s["video_path"] for s in windows], ["blue.mp4", "red.mp4"])
        lengths = [w["end"] - w["start"] for w in windows]
        self.assertTrue(all(1.8 < length < 2.1 for length in lengths))
        self.assertAlmostEqual(sum(lengths), 3.88)

    def test_short_source_clip_does_not_hold_back_remaining_video(self):
        shots = [{"start": 0, "end": 0.52}, {"start": 12, "end": 20}]
        windows = shot_windows(shots, 4)
        self.assertAlmostEqual(windows[0]["end"], 0.52)
        self.assertAlmostEqual(windows[1]["end"], 15.48)

    def test_long_subtitle_keeps_final_sentence_and_consecutive_numbers(self):
        text = "这是一段超过旧版六十字上限的测试旁白。" * 5 + "最后一句必须保留。"
        cues = subtitle_cues(text, 2.0, 7.0, 3)
        self.assertEqual(len(cues), 3)
        self.assertTrue(cues[0].startswith("3\n00:00:02,000 -->"))
        self.assertTrue(cues[-1].startswith("5\n"))
        self.assertIn(" --> 00:00:09,000\n", cues[-1])
        body = "".join(re.sub(r"\s", "", c.split("\n", 2)[-1]) for c in cues)
        self.assertEqual(body, text)

    @patch("skills.pull_and_tag.ff.detect_scene_changes", return_value=[])
    @patch("skills.pull_and_tag.ff.duration_of", return_value=12.0)
    def test_fixed_camera_uses_five_second_windows(self, _duration, _detect):
        self.assertEqual(
            split_shots("fixed-camera.mp4"),
            [{"start": 0.0, "end": 5.0}, {"start": 5.0, "end": 10.0}, {"start": 10.0, "end": 12.0}],
        )
