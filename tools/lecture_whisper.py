#!/usr/bin/env python3
"""Transcripts for lectures that came without subtitles, from a Whisper helper on another machine.

    DAF_WHISPER_HELPER=http://<helper>:8765 tools/lecture_whisper.py [--dry] <course folder>...

Each video in the folder (relative to DAF_LECTURES) with no subtitles beside it and no transcript kept
by Daf yet: its sound goes to the helper (Tamlil's tools/whisper-gpu server: POST /transcribe, one job
at a time on its card) and the answer is kept as `<COURSE_EXTRA>/<folder>/<name>.en.srt`, never in the
course's own folder. When a course is done, Daf is asked to read it again (POST /api/courses), which
turns the transcripts into the lectures' text. Run it through `heavy`: ffmpeg cuts the sound here.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from daf import auth, config, lectures  # noqa: E402

DAF = os.environ.get("DAF_URL", "http://127.0.0.1:8440")
SETTINGS = {"beam": 5, "model": "large-v3-turbo", "model_he": "ivrit-ai/whisper-large-v3-turbo-ct2"}


def stamp(ms):
    h, ms = divmod(int(ms), 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def srt(segments):
    return "".join(f"{i}\n{stamp(x['start_ms'])} --> {stamp(x['end_ms'])}\n{x['text'].strip()}\n\n"
                   for i, x in enumerate(segments, 1) if x.get("text", "").strip())


def sound(video, out):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                    "-c:a", "libopus", "-b:a", "24k", str(out)], check=True)


def helper_code(base):
    return json.load(urllib.request.urlopen(base + "/health", timeout=20))["code"]


def transcribe(base, audio, prompt):
    data = Path(audio).read_bytes()
    q = urllib.parse.urlencode({"lang": "en", "ext": ".opus", "prompt": prompt[:220]})
    req = urllib.request.Request(f"{base}/transcribe?{q}", data=data, method="POST",
                                 headers={"X-Tamlil-Code": helper_code(base), "X-Tamlil-Settings": json.dumps(SETTINGS),
                                          "Content-Type": "application/octet-stream"})
    last = None
    with urllib.request.urlopen(req, timeout=6 * 3600) as r:
        for line in r:
            last = json.loads(line)
            if "error" in last:
                raise RuntimeError(last["error"])
    if not last or "segments" not in last:
        raise RuntimeError("no answer")
    return last["segments"]


def read_again(folder):
    req = urllib.request.Request(DAF + "/api/courses", data=json.dumps({"folder": folder}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Cookie": auth.COOKIE + "=" + auth.make_cookie()})
    return json.load(urllib.request.urlopen(req, timeout=600))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    base = (os.environ.get("DAF_WHISPER_HELPER") or "").rstrip("/")
    if not base and not a.dry:
        sys.exit("DAF_WHISPER_HELPER isn't set")
    root = lectures.root()
    work = Path(config.COURSE_EXTRA) / ".work"
    work.mkdir(parents=True, exist_ok=True)
    for folder in a.folders:
        d = lectures.inside(root / folder)
        if not d or not d.is_dir():
            print("not a lectures folder:", folder, flush=True)
            continue
        ex = lectures.extra(folder)
        videos = sorted((p for p in d.iterdir() if p.suffix.lower() in lectures.VIDEO), key=lambda p: lectures.order_key(p.name))
        made = 0
        for v in videos:
            if lectures._subtitles(v):
                continue
            out = lectures.kept_srt(v)
            print(f"{time.strftime('%H:%M')} {folder} · {v.name}", flush=True)
            if a.dry:
                continue
            words = " ".join(x for x in (ex.get("title"), d.parent.name, v.stem.split(" - ")[0]) if x)
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                audio = Path(tmp) / "a.opus"
                t = time.time()
                sound(v, audio)
                try:
                    segs = transcribe(base, audio, words)
                except Exception as e:
                    print("  failed:", e, flush=True)
                    continue
            out.parent.mkdir(parents=True, exist_ok=True)
            part = out.with_suffix(".part")
            part.write_text(srt(segs), encoding="utf-8")
            part.replace(out)
            made += 1
            print(f"  {len(segs)} lines in {time.time() - t:.0f} s", flush=True)
        if made:
            r = read_again(folder)
            print(f"  read again: {r.get('lectures')} lectures", flush=True)


if __name__ == "__main__":
    main()
