import unittest

from simulation.insights import Sample, compare
from simulation.trial import Result, Trade, Trial


def fill(t, price, pnl=None, side="LONG", symbol="ETH", qty=1):
    return Trade(t, symbol, side, "OPEN" if pnl is None else "CLOSE", qty, price, pnl)


def sample(*fills, start=1, end=100, capital=100):
    return Sample("demo", capital, start, end, False, fills)


class PaperInsightsTests(unittest.TestCase):
    def test_partial_exits_and_underwater_adds(self):
        row, = compare([sample(fill(2, 20), fill(4, 10), fill(5, 22, 7),
                               fill(8, 10, -5), fill(10, 25, side="SHORT", symbol="SOL"),
                               fill(11, 35, side="SHORT", symbol="SOL"),
                               fill(12, 32, -4, side="SHORT", symbol="SOL", qty=2))])
        self.assertEqual((row.exits, row.wins, row.streak, row.adds, row.adverse), (3, 1, 2, 2, 2))
        self.assertAlmostEqual(row.factor, 7/9)
        self.assertAlmostEqual(row.average_seconds, (2+5+1.5)/3)
        self.assertEqual(row.largest, "SOL")
        self.assertAlmostEqual(row.concentration, 2/3)
        self.assertAlmostEqual(row.long_share, 1/3)
        self.assertAlmostEqual(row.drawdown, 9/107)
        self.assertAlmostEqual(row.gain, -.02)

    def test_compare_only_overlap(self):
        a = sample(fill(1, 15), fill(3, 10, -5), fill(4, 9), fill(6, 8),
                   fill(7, 9, 1, qty=2), fill(8, 40), fill(9, 60, 20))
        b = sample(fill(6, 1), fill(8, 5, 4), start=6, end=8, capital=400)
        x, y = compare([a, b])
        self.assertEqual(x.points, ((6, 0.), (7, .01), (8, .01)))
        self.assertEqual(x.adverse, 1)
        self.assertEqual(x.average_seconds, 2)
        self.assertEqual(x.gain, y.gain)
        self.assertIsNone(x.factor)
        self.assertEqual(compare([a, sample(start=100, end=200)]), [])
        self.assertFalse(compare([]))

    def test_trailing_window_and_no_closes(self):
        row, = compare([sample(fill(1, 10), fill(2, 11, 1), end=900000)], 7)
        self.assertEqual(row.points[0], (900000-7*86400, 0.))
        self.assertEqual(row.exits, 0)
        self.assertIsNone(row.win_rate)
        self.assertIsNone(row.average_seconds)
        self.assertIsNone(row.concentration)

    def test_frozen_recent_observations(self):
        trial = Trial("1234567890123456", 1000., 20., recent=True, last=40.)
        result = Result(trades=[fill(1, 10), fill(2, 11, 1)], unmatched=1)
        saved = Sample.capture(trial, result)
        result.trades.clear()
        trial.last = 50.
        self.assertEqual((saved.start, saved.end, len(saved.trades)), (1, 40, 2))
        self.assertTrue(saved.incomplete)
