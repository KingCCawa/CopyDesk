"""Mixed or damaged paper histories must never be replaced on startup."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from simulation.paper_store import backup_original, decode_ledger, fingerprint
from simulation.trial import Trial


class PaperStoreTests(TestCase):
    def setUp(self):
        self.rows = [Trial(str(123456789000+i), 1000, 1800000000).dump() for i in range(5)]

    def test_damaged_portfolio_keeps_other_records_in_order(self):
        records = list(self.rows)
        records[1] = dict(records[1], events=[None])
        records[3] = dict(records[3], recent="true")
        trials, skipped = decode_ledger(json.dumps(records).encode("utf-8-sig"))
        self.assertEqual([t.dump() for t in trials], self.rows[::2])
        self.assertEqual(skipped, 2)
        self.assertEqual(decode_ledger(b"[]"), ([], 0))

    def test_refuse_ambiguous_history_or_invalid_file(self):
        for invalid in (self.rows + [self.rows[0]], [None], None, {}, "broken",
                        self.rows[:1] + [dict(self.rows[1], capital=10)],
                        self.rows[:1] + [dict(self.rows[1], start=1900000000)]):
            with self.subTest(data=invalid), self.assertRaises(ValueError):
                decode_ledger(json.dumps(invalid).encode())
        with self.assertRaises(ValueError):
            decode_ledger(b'[{"capital":12')

    def test_byte_exact_duplicate_backups_and_intervening_edit(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "paper-trials.json"
            original = json.dumps(self.rows + [{"broken": 1}], indent=2).encode("utf-8-sig")
            path.write_bytes(original)
            first = backup_original(path, fingerprint(original))
            second = backup_original(path, fingerprint(original))
            self.assertNotEqual(first, second)
            self.assertEqual(first.read_bytes(), original)
            self.assertEqual(second.read_bytes(), original)
            self.assertEqual(path.read_bytes(), original)
            path.write_bytes(b"new")
            with self.assertRaises(ValueError):
                backup_original(path, fingerprint(original))
            self.assertEqual(len(list(path.parent.glob("*.bak"))), 2)
            self.assertEqual(path.read_bytes(), b"new")
