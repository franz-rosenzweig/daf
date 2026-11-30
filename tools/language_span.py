#!/usr/bin/python3
"""language_span.py FILE LANG [--model small] [--threads 4]
Where in an audio file one language is spoken, by faster-whisper's language guess on ten-second windows, then on
two-second ones at the edges. Prints JSON {"start": s, "end": e} (or {"error": ...}). For a bulletin that a podcast
host wraps in advertisements in another language (ride.py): the news is the stretch in its own language.
Run in Daf's environment, like whisper_segments.py."""
import argparse
import json
import subprocess
import sys

ap = argparse.ArgumentParser()
ap.add_argument("file")
ap.add_argument("lang")
ap.add_argument("--model", default="small")
ap.add_argument("--threads", type=int, default=4)
a = ap.parse_args()


def main():
    import numpy as np
    from faster_whisper import WhisperModel
    raw = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", a.file, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, timeout=600).stdout
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    total = len(audio) / 16000
    model = WhisperModel(a.model, device="cpu", compute_type="int8", cpu_threads=a.threads)

    def lang(s, n):
        seg = audio[int(s * 16000):int((s + n) * 16000)]
        return model.detect_language(seg)[0] if len(seg) > 16000 * 1.5 else None

    coarse = [s for s in range(0, max(1, int(total) - 2), 10) if lang(s, 10) == a.lang]
    if not coarse:
        return {"error": f"no {a.lang} in it"}
    lo, hi = coarse[0], min(total, coarse[-1] + 10)
    start = next((s for s in np.arange(max(0, lo - 10), lo + 10, 2) if lang(s, 2) == a.lang), lo)
    end = next((min(total, s + 2) for s in np.arange(hi + 8, hi - 12, -2) if 0 <= s < total and lang(s, 2) == a.lang), hi)
    return {"start": round(float(start), 1), "end": round(float(end), 1), "total": round(total, 1)}


try:
    print(json.dumps(main()))
except Exception as e:  # noqa: BLE001
    print(json.dumps({"error": str(e)[:300]}))
    sys.exit(0)
