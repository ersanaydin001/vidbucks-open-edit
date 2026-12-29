#!/usr/bin/env python
"""caption_place.py - a height for the captions in every shot that keeps them off the faces (used by footage.py finish).

The captions keep one place through a shot and may move only at a cut. The usual height is kept whenever it is clear; if
not, the previous shot's height, else the nearest clear one between the top margin and the platform's own buttons. A face
much smaller than the largest beside it is someone in the background and does not count. Where nothing is clear the least
covered place is used and reported. Idea after VEED open-edit cli/src/captions (Apache-2.0); written for FootageEdit.
Not seen: text already burned into the footage, and faces the detector misses (profile, small, dark)."""

DEFAULT_Y = lambda ar: 0.70 if ar < 0.7 else 0.76 if ar < 0.9 else 0.80 if ar < 1.2 else 0.84      # FootageEdit capY
BOTTOM = lambda ar: 0.82 if ar < 0.7 else 0.965                    # 9:16: the platform's buttons start at 82 %
TOP, STEP = 0.07, 0.01


def caption_box(words, mode, W, H):
    """(width, height) as fractions of the frame, for the largest cue these words can make"""
    u = min(W, H) / 1080; n, fs = (3, (74 if W / H < 1.2 else 62) * u) if mode == "bold" else (7, 46 * u)
    chars = max((sum(len(w["w"]) + 1 for w in words[i:i + n]) for i in range(len(words))), default=1)
    text = chars * fs * (0.66 if mode == "bold" else 0.56); room = W * 0.84 - 48 * u
    lines = max(1, -(-int(text) // max(1, int(room))))
    return min(1.0, (min(text, room) + 48 * u) / W), (lines * fs * 1.15 + 24 * u) / H


def on_screen(face, t, overlays):
    """the face box as FootageEdit draws it at t (B-roll split pushes the picture down, a punch-in enlarges it), or None"""
    x0, y0, x1, y1 = face
    for o in overlays:
        if not o["at"] <= t < o["at"] + o["dur"]: continue
        if o["kind"] == "title" or (o["kind"] == "broll" and o.get("mode", "full") == "full"): return None
        if o["kind"] == "punch":
            z, ox, oy = o.get("scale", 1.25), o.get("x", 0.5), o.get("y", 0.4)
            x0, x1, y0, y1 = ox + (x0 - ox) * z, ox + (x1 - ox) * z, oy + (y0 - oy) * z, oy + (y1 - oy) * z
        if o["kind"] == "broll" and o.get("mode") == "split": y0, y1 = y0 + 0.27, y1 + 0.27
    return (x0, y0, x1, y1) if y0 < 1 and y1 > 0 else None


def obstacles(t0, t1, W, H, overlays):
    """name cards and side panels stay put, so moved captions must miss them too"""
    u, ar, out = min(W, H) / 1080, W / H, []
    for o in overlays:
        if o["at"] >= t1 or o["at"] + o["dur"] <= t0: continue
        if o["kind"] == "lower":
            y1 = DEFAULT_Y(ar) - 40 * u / H; n = max(len(o.get("text") or "") * 25, len(o.get("sub") or "") * 17) + 36
            out.append((70 * u / W, y1 - (130 if o.get("sub") else 70) * u / H, (70 + n) * u / W, y1))
        if o["kind"] == "broll" and o.get("mode") == "panel":
            pw = W - 120 * u if ar < 1.2 else W * 0.36; ph = pw / max(0.6, min(1.9, o.get("aspect", 1.5))); y = 0.09 if ar < 1.2 else 0.14
            x = 60 * u if ar < 1.2 else W - 70 * u - pw; out.append((x / W, y, (x + pw) / W, y + ph / H))
        if o["kind"] == "broll" and o.get("mode") == "split": out.append((0, 0, 1, 0.46))
    return out


def grow(b, m=0.08):
    w, h = b[2] - b[0], b[3] - b[1]
    return (b[0] - w * m, b[1] - h * m, b[2] + w * m, b[3] + h * m)


def covered(y, cw, ch, boxes):
    """share of the caption lying on the boxes, summed"""
    x0, x1 = 0.5 - cw / 2, 0.5 + cw / 2
    return sum(max(0, min(x1, b[2]) - max(x0, b[0])) * max(0, min(y + ch, b[3]) - max(y, b[1])) for b in boxes) / (cw * ch)


def place(shots, samples, words, overlays, mode, W, H):
    """shots [(t0, t1)], samples [(t, [face box in 0..1])] -> [{"from", "to", "y", "why"}]"""
    ar = W / H; usual = DEFAULT_Y(ar); out, prev = [], usual
    for t0, t1 in shots:
        said = [w for w in words if w["s"] < t1 and w["e"] > t0]; z = {"from": round(t0, 3), "to": round(t1, 3), "y": usual, "why": "usual"}; out.append(z)
        if not said or any(o["kind"] == "card" and o["at"] < t1 and o["at"] + o["dur"] > t0 for o in overlays):
            if said: z["why"] = "card on screen: usual place kept"
            continue
        cw, ch = caption_box(said, mode, W, H); boxes = []
        for t, faces in samples:
            if not t0 <= t < t1 or not any(w["s"] - 0.3 <= t <= w["e"] + 0.7 for w in said): continue
            tall = max((f[3] - f[1] for f in faces), default=0)
            boxes += [grow(b) for f in faces if f[3] - f[1] >= tall / 2 and (b := on_screen(f, t, overlays))]
        if not boxes or covered(usual, cw, ch, boxes) == 0: prev = usual; continue
        fixed = obstacles(t0, t1, W, H, overlays); n = int((BOTTOM(ar) - ch - TOP) / STEP)
        ys = [prev] + sorted((round(TOP + i * STEP, 3) for i in range(n + 1)), key=lambda y: abs(y - usual))
        ys = [y for y in ys if y + ch <= BOTTOM(ar) + 1e-6] or [usual]
        clear = next((y for y in ys if covered(y, cw, ch, boxes + fixed) == 0), None)
        if clear is not None: z.update(y=clear, why="moved off a face")
        else: z.update(y=min(ys, key=lambda y: covered(y, cw, ch, boxes) + 2 * covered(y, cw, ch, fixed)), why="no clear place: least covered")
        prev = z["y"]
    return out
