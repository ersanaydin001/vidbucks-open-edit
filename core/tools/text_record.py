"""text_record.py - reads <video>.text.json, the on-screen text a render wrote about itself (src/TextRecord.tsx,
tools/render_parts.mjs). A record is used only when it belongs to this file: same shape, same length, not older."""
import json, pathlib


def path_for(video): return pathlib.Path(video).with_suffix("").with_name(pathlib.Path(video).with_suffix("").name + ".text.json")


def load(video, width, height, duration):
    """(record, None) or (None, why not)"""
    p, v = path_for(video), pathlib.Path(video)
    if not p.exists(): return None, "no text record"
    try: r = json.loads(p.read_text(encoding="utf-8"))
    except ValueError: return None, "text record unreadable"
    if r.get("version") != 1 or not r.get("samples"): return None, "text record empty"
    if abs(r["width"] / r["height"] - width / height) > 0.01: return None, "text record is of another shape"
    if abs(r["frames"] / r["fps"] - duration) > 0.15: return None, "text record is of another length"
    if p.stat().st_mtime < v.stat().st_mtime - 2: return None, "text record is older than the video"
    return r, None


def spans(r):
    """[{"text", "start", "end", "box"}]: each text over the time it stays, for the number check"""
    out, step = [], r["every"] / r["fps"]
    for s in r["samples"]:
        t = s["frame"] / r["fps"]
        for x in s["texts"]:
            if x["opacity"] < 0.3: continue
            last = next((o for o in reversed(out) if o["text"] == x["text"] and t - o["end"] <= step * 1.5), None)
            if last: last["end"] = round(t, 2)
            else: out.append({"text": x["text"], "start": round(t, 2), "end": round(t, 2), "box": None})
    return out
