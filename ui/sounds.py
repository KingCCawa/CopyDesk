"""Small, synthesized alerts. No audio files or third-party codecs required."""
from array import array
from functools import lru_cache
from io import BytesIO
from math import exp, pi, sin
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

from core.desktop import system_env
import wave

try:
    import winsound
except ImportError:
    winsound = None


# Caption, note spacing (ms), tail (ms), harmonic, notes (Hz).
TONES = {
    "classic": ("经典双音", 110, 135, 0.05, (880, 1320)),
    "glass": ("玻璃风铃", 95, 460, 0.23, (1046, 1318, 1568)),
    "drop": ("水滴", 135, 270, 0.08, (988, 659)),
    "wood": ("木琴", 110, 195, 0.34, (523, 784, 659)),
    "pulse": ("短脉冲", 100, 75, 0.12, (1175, 1175, 1175)),
    "dusk": ("暮色", 170, 435, 0.04, (392, 494, 587)),
}
DEFAULT = "classic"
RATE = 24000
_playing = threading.Lock()


@lru_cache(maxsize=len(TONES))
def render(name):
    _, gap, tail, harmonic, notes = TONES.get(name, TONES[DEFAULT])
    step = RATE * gap // 1000
    size = RATE * tail // 1000
    samples = [0.0] * (step * (len(notes) - 1) + size)
    for i, hz in enumerate(notes):
        for j in range(size):
            t = j / RATE
            envelope = min(1, t * 200, (size - 1 - j) / 300)
            if name != "classic":
                envelope *= exp(-4 * j / size)
            phase = 2 * pi * hz * t
            if name == "drop":
                phase += 1.6 * t * phase
            partial = 2.71 if name == "glass" else 2
            samples[i * step + j] += envelope * (sin(phase) + harmonic * sin(partial * phase))
    gain = 10500 / max(1, max(map(abs, samples)))
    stream = BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(array("h", (round(x * gain) for x in samples)).tobytes())
    return stream.getvalue()


def play(name):
    player = None
    if winsound is None:
        candidates = ("/usr/bin/afplay",) if sys.platform == "darwin" else ("pw-play", "paplay", "aplay")
        player = next((p for p in map(shutil.which, candidates) if p), None)
        if not player:
            return False
    if not _playing.acquire(False):
        return False

    def worker():
        try:
            if player:
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "tone.wav"
                    path.write_bytes(render(name))
                    subprocess.run([player, str(path)], env=system_env(), timeout=5,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            winsound.PlaySound(render(name), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except (RuntimeError, OSError, subprocess.SubprocessError):
            if player:
                return
            try:
                winsound.MessageBeep()
            except (RuntimeError, OSError):
                pass
        finally:
            _playing.release()

    threading.Thread(target=worker, daemon=True).start()
    return True
