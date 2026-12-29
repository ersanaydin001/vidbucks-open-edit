#!/usr/bin/env python
"""speech_probe.py - where speech really starts, stops and pauses, measured from the sound instead of read off a transcript.

  python tools/speech_probe.py <video> [--gap 250] [--range 1.2:4.8] [--json]

A word time is not a cut point: Whisper can report a pause where the voice never stops, and it can start a line's first
word a few tenths early. The noise floor is measured per clip (a street is 20 dB above a quiet room), and a stretch under
floor + margin for at least --gap ms is a safe place to cut. footage.py render uses the same measurement for its edges.
Method after VEED open-edit cli/src/commands/speech-probe.ts (Apache-2.0), rewritten in Python."""
import argparse, json, subprocess
import numpy as np

RATE, WINDOW = 16000, 0.010          # 10 ms windows
MIN_RANGE_DB = 6.0                    # flatter than this: nobody talks, or one unbroken noise; no gap can be trusted


def envelope(pcm):
    """dBFS of every 10 ms window of 16-bit mono samples"""
    n = int(RATE * WINDOW); k = len(pcm) // n
    if not k: return np.zeros(0)
    x = np.asarray(pcm[:k * n], np.float64).reshape(k, n) / 32768.0
    return 20 * np.log10(np.maximum(np.sqrt((x ** 2).mean(axis=1)), 1e-5))


def analyse(env, gap=0.25, t0=0.0):
    """{speech, floor, peak, threshold, onset, decay, gaps: [(start, end)]}, times in seconds from the start of the file"""
    if not len(env): return {"speech": False, "gaps": [], "onset": None, "decay": None}
    floor, peak = float(np.percentile(env, 10)), float(env.max())
    thr = min(floor + 12, floor + (peak - floor) * 0.35)
    out = {"speech": peak - floor >= MIN_RANGE_DB, "floor": round(floor, 1), "peak": round(peak, 1), "threshold": round(thr, 1), "onset": None, "decay": None, "gaps": []}
    if not out["speech"]: return out
    loud = env >= thr; idx = np.flatnonzero(loud)
    out["onset"], out["decay"] = round(t0 + idx[0] * WINDOW, 3), round(t0 + (idx[-1] + 1) * WINDOW, 3)
    edge = np.flatnonzero(np.diff(np.r_[False, ~loud, False].astype(int)))
    need = int(np.ceil(gap / WINDOW - 1e-9))
    out["gaps"] = [(round(t0 + a * WINDOW, 3), round(t0 + b * WINDOW, 3)) for a, b in zip(edge[::2], edge[1::2]) if b - a >= need]
    return out


def probe_file(path, gap=0.25, span=None):
    cut = ["-ss", f"{span[0]}", "-t", f"{span[1] - span[0]}"] if span else []
    raw = subprocess.run(["ffmpeg", "-v", "error", *cut, "-i", str(path), "-map", "0:a:0?", "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], capture_output=True).stdout
    return analyse(envelope(np.frombuffer(raw[:len(raw) // 2 * 2], np.int16)), gap, span[0] if span else 0.0)


def refine(first, last, prev_end, next_start, gaps, pad):
    """in and out points for the words first..last. Each edge goes to the real pause between the kept word and its
    neighbour: start = just before the voice comes in, end = just after it dies away, never outside that pause.
    returns (start, end); an edge with no pause at it is None and the caller keeps the word time"""
    def pick(lo, hi, at):                             # the pause that separates the two words: overlaps lo..hi, nearest to `at`
        c = [g for g in gaps if g[1] > lo and g[0] < hi]
        return min(c, key=lambda g: max(g[0] - at, at - g[1], 0) - 0.001 * (g[1] - g[0]), default=None)
    mid = (first["s"] + first["e"]) / 2; lo = max(0.0, prev_end - 0.08) if prev_end is not None else max(0.0, first["s"] - 0.6)
    g = pick(lo, max(mid, first["s"] + 0.05), first["s"]); a = max(g[0], g[1] - pad[0]) if g else None
    mid = (last["s"] + last["e"]) / 2; hi = next_start + 0.08 if next_start is not None else last["e"] + 0.8
    g = pick(min(mid, last["e"] - 0.05), hi, last["e"]); b = min(g[1], g[0] + pad[1]) if g else None
    return a, b


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video"); ap.add_argument("--gap", type=float, default=250, help="ms"); ap.add_argument("--range"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args(); r = probe_file(a.video, a.gap / 1000, tuple(map(float, a.range.split(":"))) if a.range else None)
    if a.json: print(json.dumps(r))
    elif not r["speech"]: print("NO SPEECH FOUND: no sound, or the level never leaves its own floor; there is no pause here to cut in")
    else:
        print(f"floor {r['floor']} dBFS  peak {r['peak']}  threshold {r['threshold']}  speech {r['onset']}-{r['decay']} s")
        for s, e in r["gaps"]: print(f"  {s:8.3f} -> {e:8.3f}  ({(e - s) * 1000:.0f} ms)")
        if not r["gaps"]: print("  no pause this long: every cut here would be inside the voice")
