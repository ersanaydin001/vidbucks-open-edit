#!/usr/bin/env python3
"""video_review.py - the last look at a finished film: measure it, lay every shot out, and list what to fix.

  python tools/video_review.py out/film.mp4 [--timing timing.json | --speech --lang es] [--lufs -15] [--out DIR] [--strict]
Works on any MP4, whatever drew it. Writes <video>.review/ : findings.json + report.txt (what was measured), first30.jpg (one frame
a second), shots_N.jpg (one frame of EVERY shot, with its start time), repeats.jpg (footage that comes back), words.txt (what is said
when, from timing.json, or heard with Whisper when --speech). LA_CAZA_SABLON/3_video/birlestir.py runs it after every full assembly.
It finds what can be measured; the hook, the story, a wrong animal or an unreadable word are found by LOOKING at the sheets
(skill vidbucks-video-review). The repeat list is a lower bound: other moments of the same camera shot are often missed.
Exit code: 0, or 1 with --strict when a FAIL is open. Needs ffmpeg, numpy, pillow, opencv-python."""
import argparse, glob, json, os, pathlib, re, shutil, subprocess, sys
import cv2, numpy as np
from PIL import Image, ImageDraw

MAX_SHOT, MAX_USES, MIN_GAP = 6.5, 3, 60          # seconds, uses of one shot in a film, seconds between two uses


def ff(*x):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-y", *map(str, x)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode: sys.exit("ffmpeg failed:\n" + r.stderr[-800:])
    return r.stderr


def tc(t): return f"{int(t // 60)}:{int(t % 60):02d}"


def features(im):
    g = np.asarray(im.convert("L")); h = g.shape[0]
    return cv2.ORB_create(500).detectAndCompute(g[int(h * .08):int(h * .86)], None)


def same_shot(a, b):
    """the same picture, also when cropped or zoomed: matched details must agree on one plausible camera move"""
    (k1, d1), (k2, d2) = a, b
    if d1 is None or d2 is None or min(len(k1), len(k2)) < 30: return False
    m = [p[0] for p in cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(d1, d2, k=2) if len(p) == 2 and p[0].distance < .75 * p[1].distance]
    if len(m) < 15: return False
    p1 = np.float32([k1[p.queryIdx].pt for p in m]); p2 = np.float32([k2[p.trainIdx].pt for p in m])
    T, ok = cv2.estimateAffinePartial2D(p1, p2, ransacReprojThreshold=4)
    if T is None: return False
    z = np.hypot(T[0, 0], T[1, 0]); ok = ok.ravel() > 0
    return bool(.6 < z < 1.7 and abs(T[1, 0]) < .12 * z and ok.sum() >= 15 and ok.mean() > .35 and all(q[ok].std(0).min() > 18 for q in (p1, p2)))


def group_shots(feats):
    G = []
    for i, f in enumerate(feats):
        for q in G:
            if any(same_shot(f, feats[j]) for j in q[-6:]): q.append(i); break
        else: G.append([i])
    return sorted((q for q in G if len(q) > 1), key=len, reverse=True)


def sheet(items, path, cols, w=320):
    h = round(w * items[0][1].height / items[0][1].width); W = Image.new("RGB", (cols * w, -(-len(items) // cols) * (h + 18))); d = ImageDraw.Draw(W)
    for i, (lab, im) in enumerate(items):
        x, y = i % cols * w, i // cols * (h + 18); W.paste(im.resize((w, h)), (x, y + 18)); d.text((x + 4, y + 3), lab, fill="yellow")
    W.save(path, quality=88)


def spoken(path):
    """timing.json -> [(start, text)]: the script's own paragraphs when they are there (the words are what Whisper heard)"""
    J = json.loads(pathlib.Path(path).read_text(encoding="utf-8")); W, out, cur = J.get("words", []), [], []
    if J.get("paras") and all(p.get("text") for p in J["paras"]): return [(p["start"], p["text"]) for p in J["paras"]]
    for w in W:
        cur.append(w)
        if re.search(r"[.?!:]$", str(w["w"])) or len(cur) > 22: out.append((cur[0]["s"], " ".join(str(x["w"]) for x in cur))); cur = []
    if cur: out.append((cur[0]["s"], " ".join(str(x["w"]) for x in cur)))
    return out


def heard(video, out, lang):
    import soundfile as sf
    from faster_whisper import WhisperModel
    ff("-i", video, "-vn", "-ac", 1, "-ar", 16000, out / "voice.wav"); x, _ = sf.read(out / "voice.wav", dtype="float32")
    return [(s.start, s.text.strip()) for s in WhisperModel("small", device="cpu", compute_type="int8").transcribe(x, language=lang, beam_size=1)[0]]


def review(video, out, timing=None, speech=False, lang=None, lufs=-15.0):
    out = pathlib.Path(out); shutil.rmtree(out / "frames", ignore_errors=True); (out / "frames").mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.jpg"): f.unlink()
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video"); audio = any(s["codec_type"] == "audio" for s in info["streams"])
    D = float(info["format"]["duration"]); F, lines = [], [f"{tc(D)}  {v['width']}x{v['height']}  {v['r_frame_rate']} fps"]
    add = lambda level, kind, t, note: F.append({"level": level, "kind": kind, "at": [round(float(x), 2) for x in t], "note": note})
    log = ff("-i", video, "-filter_complex", "[0:v]split=3[a][b][c];[a]scale=320:-2,select='gt(scene,0.25)',showinfo[x];[b]scale=640:-2,freezedetect=n=0.001:d=2,blackdetect=d=0.4[y];[c]fps=2:round=down,scale=480:-2[z]",
             "-map", "[x]", "-f", "null", "-", "-map", "[y]", "-f", "null", "-", "-map", "[z]", "-q:v", 4, out / "frames/%05d.jpg")
    cuts = [0.0]
    for t in map(float, re.findall(r"pts_time:([0-9.]+)", log)):
        if t - cuts[-1] > .4 and D - t > .2: cuts.append(t)
    S = list(zip(cuts, cuts[1:] + [D])); L = [b - a for a, b in S]
    lines.append(f"shots {len(S)}  mean {np.mean(L):.1f} s  median {np.median(L):.1f} s")
    lines.append("cuts per minute: " + " ".join(str(sum(m * 60 <= c < m * 60 + 60 for c in cuts[1:])) for m in range(int(D // 60) + 1)))
    for t in map(float, re.findall(r"black_start:([0-9.]+)", log)):
        if .5 < t < D - 3: add("FAIL", "black", [t], "black picture in the middle of the film")
    for t in map(float, re.findall(r"freeze_start: ([0-9.]+)", log)):
        if t < D - 3: add("WARN", "frozen", [t], "nothing moves for 2 s or more")
    for a, b in S:
        if b - a > MAX_SHOT and b < D - 1: add("WARN", "long-shot", [a], f"no cut for {b - a:.1f} s (look: a drawn scene that keeps changing is fine)")
    vd = float(v.get("duration") or D)
    if D - vd > .5: add("FAIL", "short-picture", [vd], f"the picture ends {D - vd:.1f} s before the sound")
    if not audio: add("FAIL", "sound", [0], "the file has no sound")
    else:
        e = ff("-i", video, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"); s = e[e.rfind("Summary:"):]
        num = lambda p: float((re.search(p, s) or [0, "nan"])[1])
        I, P, R = num(r"I:\s+(-?[\d.]+) LUFS"), num(r"Peak:\s+(-?[\d.]+) dBFS"), num(r"LRA:\s+([\d.]+) LU")
        lines.append(f"sound {I:.1f} LUFS  peak {P:.1f} dBFS  range {R:.1f} LU")
        if not abs(I - lufs) <= 1.5: add("FAIL", "loudness", [0], f"{I:.1f} LUFS, the target is {lufs:g}")
        if P > -1: add("FAIL", "peak", [0], f"true peak {P:.1f} dBFS, the limit is -1")
        q = ff("-i", video, "-vn", "-af", "silencedetect=n=-38dB:d=0.7", "-f", "null", "-"); lines.append("silences: " + (", ".join(tc(float(x)) for x in re.findall(r"silence_start: (-?[0-9.]+)", q)) or "none"))
    files = sorted(glob.glob(str(out / "frames/*.jpg"))); fr = lambda t: Image.open(files[min(len(files) - 1, max(0, int(t * 2)))]).convert("RGB")
    sheet([(f"{t} s", fr(t + .01)) for t in range(int(min(30, max(1, D))))], out / "first30.jpg", 5, 480)
    mid = [(a + b) / 2 for a, b in S]
    for k in range(0, len(S), 48): sheet([(f"{i + 1}  {tc(S[i][0])}", fr(mid[i])) for i in range(k, min(k + 48, len(S)))], out / f"shots_{k // 48 + 1}.jpg", 6)
    rep = []
    for q in group_shots([features(fr(m)) for m in mid]):
        t = [S[i][0] for i in q]; close = any(b - a < MIN_GAP for a, b in zip(t, t[1:]))
        if len(q) > MAX_USES or (close and len(q) > 2):
            rep.append(q); add("WARN", "repeat", t, f"the same picture {len(q)} times: " + ", ".join(map(tc, t)) + " (a drawn symbol that returns on purpose is fine)")
    if rep: sheet([(tc(S[i][0]), fr(mid[i])) if i is not None else ("", Image.new("RGB", fr(0).size)) for q in rep[:15] for i in (q[:8] + [None] * 8)[:8]], out / "repeats.jpg", 8)
    words = spoken(timing) if timing else heard(video, out, lang) if speech and audio else []
    (out / "words.txt").write_text("\n".join(f"{tc(t)} {x}" for t, x in words), encoding="utf-8")
    if not words: lines.append("words: NOT read (no --timing and no --speech)")
    F.sort(key=lambda f: (f["level"] != "FAIL", f["at"][0]))
    lines += ["", f"FAIL {sum(f['level'] == 'FAIL' for f in F)}  WARN {sum(f['level'] == 'WARN' for f in F)}"] + [f"{f['level']}  {tc(f['at'][0])}  {f['kind']}: {f['note']}" for f in F]
    lines += ["", "Now LOOK: first30.jpg, every shots_*.jpg, repeats.jpg, words.txt (skill vidbucks-video-review)."]
    (out / "report.txt").write_text("\n".join(lines), encoding="utf-8")
    (out / "findings.json").write_text(json.dumps({"video": str(video), "duration": D, "shots": len(S), "findings": F}, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(out / "frames", ignore_errors=True)
    return F, lines


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video"); ap.add_argument("--out"); ap.add_argument("--timing", help="timing.json with the spoken words")
    ap.add_argument("--speech", action="store_true", help="no timing.json: hear the words with Whisper"); ap.add_argument("--lang")
    ap.add_argument("--lufs", type=float, default=-15.0); ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    if not os.path.exists(a.video): sys.exit(f"no such file: {a.video}")
    d = pathlib.Path(a.out or os.path.splitext(a.video)[0] + ".review"); F, lines = review(a.video, d, a.timing, a.speech, a.lang, a.lufs)
    print("\n".join(lines)); print(f"-> {d}")
    sys.exit(1 if a.strict and any(f["level"] == "FAIL" for f in F) else 0)
