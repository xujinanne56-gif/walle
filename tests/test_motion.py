import unittest

from shared.motion import MotionFilter


class MotionTest(unittest.TestCase):
    def test_all_splits(self):
        source = "今天[MOTION:empathetic,-12,8]很好。"
        for split in range(len(source) + 1):
            f = MotionFilter()
            self.assertEqual(
                f.feed(source[:split]) + f.feed(source[split:]) + f.finish(), "今天很好。"
            )
            self.assertEqual(
                f.motions, [dict(eye_expression="empathetic", head_pitch_deg=-12, head_yaw_deg=8)]
            )
            self.assertEqual(f.dropped, 0)

    def test_ordinary_brackets_and_clamps(self):
        f = MotionFilter()
        source = "[备注]和[Monday] [MOTION:happy,200,-980]真好。"
        self.assertEqual(
            "".join(f.feed(c) for c in source) + f.finish(), "[备注]和[Monday] 真好。"
        )
        self.assertEqual(
            f.motions, [dict(eye_expression="happy", head_pitch_deg=15, head_yaw_deg=-25)]
        )

    def test_malformed_and_oversize(self):
        f = MotionFilter()
        source = (
            "甲[MOTION:admin,4,5]乙[MOTION:happy,?" + "0" * 10000 + ",-6]丙[MOTION:neutral,x,4]丁"
        )
        self.assertEqual("".join(f.feed(c) for c in source) + f.finish(), "甲乙丙丁")
        self.assertEqual(f.dropped, 3)
        self.assertEqual(f.motions, [])

    def test_unclosed_and_repeated_finish(self):
        for tag in ["[MOT", "[MOTION:happy,-10,", "[MOTION:" + "a" * 5000]:
            f = MotionFilter()
            self.assertEqual(f.feed("开始" + tag) + f.finish() + f.finish(), "开始")
            self.assertEqual(f.dropped, 1)
            self.assertEqual(f.motions, [])
