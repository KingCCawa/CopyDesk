"""Read paper portfolios individually, without guessing how to merge conflicting lists."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from simulation.trial import Trial


def decode_ledger(raw):
    saved = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(saved, list):
        raise ValueError("Expected paper portfolios")
    trials = []
    for entry in saved:
        try:
            trial = Trial.restore(entry)
            # Check that the record can be saved again (including valid Unicode).
            trial.encoded()
        except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError):
            continue
        trials.append(trial)
    if (saved and not trials) or len({t.pid for t in trials}) != len(trials) or len({
            (t.capital, t.start, t.recent) for t in trials}) > 1:
        raise ValueError("Unrecoverable or conflicting portfolios")
    return trials, len(saved) - len(trials)


def fingerprint(raw):
    return hashlib.sha256(raw).digest()


def backup_original(path, expected):
    """Create a private, byte-identical copy only after the user confirms."""
    raw = path.read_bytes()
    if fingerprint(raw) != expected:
        raise ValueError("Paper history changed since preview")
    with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".bak",
                            delete=False) as dest:
        dest.write(raw)
        dest.flush()
        os.fsync(dest.fileno())
        backup = Path(dest.name)
    if backup.read_bytes() != raw or path.read_bytes() != raw:
        raise OSError("Paper history changed during recovery")
    return backup
