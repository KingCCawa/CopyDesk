import unittest

from core.live_report import LiveSeries


class LiveReportTests(unittest.TestCase):
    def setUp(self):
        self.series = LiveSeries()

    def add(self, stamp, value, scope=1, mode="live"):
        self.series.append(scope, {"mode": mode, "live_sample": (stamp, value),
                                   "curve": [{"equity": 999999}], "name": "private"})

    def test_never_replays_historical_paper_or_testnet_points(self):
        self.series.append(1, {"mode": "live", "curve": [{"equity": 120}, {"equity": 111}]})
        for mode in ("testnet", "watch", "dry-run"):
            self.add(1, 50, mode=mode)
        self.add(2, 100)
        self.assertIsNone(self.series.report(1))
        self.add(3, 120)
        self.add(4, 90)
        self.add(5, 180)
        report = self.series.report(1)
        self.assertEqual(len(report.points), 4)
        self.assertAlmostEqual(report.drawdown, .25)
        self.assertAlmostEqual(report.peak, .8)
        self.assertNotIn("private", repr(report))

    def test_account_change_and_restart_reset_the_series(self):
        self.add(1, 100)
        self.add(2, 120)
        self.assertIsNone(self.series.report(2))
        self.add(3, 200, scope=2)
        self.assertIsNone(self.series.report(1))
        self.assertIsNone(self.series.report(2))
        self.add(4, 180, scope=2)
        self.assertAlmostEqual(self.series.report(2).points[-1][1], -.1)
        self.series.reset()
        self.assertIsNone(self.series.report(2))

    def test_filter_before_normalizing_and_ignore_late_or_invalid_points(self):
        self.add(1, 0)
        self.add(2, 50)
        self.add(3, float("nan"))
        self.add(2, 900)
        self.add(86402, 75)
        self.assertIsNone(self.series.report(1))
        self.assertEqual(self.series.report(1, 1).points, ((2, 0), (86402, .5)))
