// The text a render draws, read from the page itself: every line of HTML / SVG text with its box, size and opacity.
// OCR guesses this back from pixels and needs an OCR engine; the page knows it exactly. tools/render_parts.mjs collects
// the samples (Remotion artifacts) into <video>.text.json and tools/text_check.py reads that file before any OCR.
// It does NOT see text inside pictures, clips or a canvas.
// Idea and measuring method after VEED open-edit cli/src/render/text-sampler.ts (Apache-2.0); written for Remotion.
import React from "react";
import { Artifact, continueRender, delayRender, useCurrentFrame, useVideoConfig } from "remotion";

export type TextLine = { text: string; box: [number, number, number, number]; size: number; opacity: number; svg?: true };
export const RECORD_PREFIX = "text-record/";

const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "TITLE", "OPTION"]);

/** visible text under `root`, one entry per drawn line; boxes in composition pixels [x, y, w, h], clipped to the frame */
export function readText(root: HTMLElement, width: number, height: number): TextLine[] {
  const base = root.getBoundingClientRect(), k = base.width / width || 1;      // Remotion may scale the canvas
  const opacity = new Map<Element, number>(), clips = new Map<Element, number[] | null>();
  const opacityOf = (el: Element): number => {
    let o = opacity.get(el);
    if (o === undefined) { o = parseFloat(getComputedStyle(el).opacity) * (el !== root && el.parentElement ? opacityOf(el.parentElement) : 1); opacity.set(el, o); }
    return o;
  };
  const clipOf = (el: Element): number[] | null => {                          // what the overflow of the ancestors leaves visible
    if (clips.has(el)) return clips.get(el)!;
    let c = el !== root && el.parentElement ? clipOf(el.parentElement) : null;
    const cs = getComputedStyle(el);
    if (el !== root && (cs.overflowX !== "visible" || cs.overflowY !== "visible") && cs.display !== "inline" && !(el instanceof SVGElement)) {
      const r = el.getBoundingClientRect();
      c = c ? [Math.max(c[0], r.left), Math.max(c[1], r.top), Math.min(c[2], r.right), Math.min(c[3], r.bottom)] : [r.left, r.top, r.right, r.bottom];
    }
    clips.set(el, c); return c;
  };
  const blockOf = (el: Element): Element => { let b = el; while (b !== root && b.parentElement && getComputedStyle(b).display.startsWith("inline")) b = b.parentElement; return b; };
  type Line = { l: number; t: number; r: number; b: number; text: string; size: number; opacity: number; block: Element; svg: boolean };
  const lines: Line[] = [], range = document.createRange();
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode() as Text | null; n; n = walk.nextNode() as Text | null) {
    const el = n.parentElement;
    if (!el || SKIP.has(el.tagName) || !/\S/.test(n.data)) continue;
    const cs = getComputedStyle(el), o = opacityOf(el);
    if (cs.visibility !== "visible" || o < 0.05 || cs.color === "transparent") continue;
    const svg = el instanceof SVGElement, block = svg ? el : blockOf(el), clip = clipOf(el);
    const own = svg ? 1 : (el as HTMLElement).offsetHeight ? el.getBoundingClientRect().height / (el as HTMLElement).offsetHeight : k;
    const size = parseFloat(cs.fontSize) * (svg ? Math.hypot(((el as unknown as SVGGraphicsElement).getScreenCTM?.()?.c ?? 0), ((el as unknown as SVGGraphicsElement).getScreenCTM?.()?.d ?? 1)) : own) / k;
    for (const m of n.data.matchAll(/\S+/g)) {                                  // word by word, so a wrapped node gives its real lines
      range.setStart(n, m.index!); range.setEnd(n, m.index! + m[0].length);
      const q = range.getBoundingClientRect();
      if (q.width <= 0 || q.height <= 0) continue;
      const w = { l: Math.max(q.left, clip?.[0] ?? -1e9), t: Math.max(q.top, clip?.[1] ?? -1e9), r: Math.min(q.right, clip?.[2] ?? 1e9), b: Math.min(q.bottom, clip?.[3] ?? 1e9) };
      if (w.r - w.l < 1 || w.b - w.t < 1) continue;
      const word = cs.textTransform === "uppercase" ? m[0].toUpperCase() : cs.textTransform === "lowercase" ? m[0].toLowerCase() : m[0];
      const last = lines[lines.length - 1], h = q.height;
      const joins = last && last.block === block && Math.abs((last.t + last.b) / 2 - (w.t + w.b) / 2) < h * 0.5 && w.l >= last.l && w.l - last.r < h * 1.5;
      if (joins) { last.text += (w.l - last.r > h * 0.08 ? " " : "") + word; last.r = Math.max(last.r, w.r); last.t = Math.min(last.t, w.t); last.b = Math.max(last.b, w.b); last.size = Math.max(last.size, size); last.opacity = Math.min(last.opacity, o); }
      else lines.push({ ...w, text: word, size, opacity: o, block, svg });
    }
  }
  // text behind an opaque box (a card or a cutaway laid over it) is in the page but not on screen
  const alpha = (css: string) => { const m = /rgba?\(([^)]*)\)/.exec(css); const p = m ? m[1].split(/[\s,/]+/).filter(Boolean) : []; return m ? (p.length > 3 ? parseFloat(p[3]) : 1) : 0; };
  const hidden = (q: Line) => [0.2, 0.5, 0.8].every((fx) => {
    for (const el of document.elementsFromPoint(q.l + (q.r - q.l) * fx, (q.t + q.b) / 2)) {
      if (el.contains(q.block) || q.block.contains(el)) return false;
      if (alpha(getComputedStyle(el).backgroundColor) * opacityOf(el) > 0.97) return true;
    }
    return false;
  });
  const r1 = (v: number) => Math.round(v * 10) / 10, out: TextLine[] = [];
  for (const q of lines) {
    const x0 = Math.max(0, (q.l - base.left) / k), y0 = Math.max(0, (q.t - base.top) / k), x1 = Math.min(width, (q.r - base.left) / k), y1 = Math.min(height, (q.b - base.top) / k);
    if (x1 - x0 < 1 || y1 - y0 < 1 || hidden(q)) continue;
    out.push({ text: q.text, box: [r1(x0), r1(y0), r1(x1 - x0), r1(y1 - y0)], size: r1(q.size), opacity: Math.round(q.opacity * 100) / 100, ...(q.svg ? { svg: true as const } : {}) });
  }
  return out;
}

/** true when tools/render_parts.mjs asked for the record; a normal render or the studio pays nothing */
const wanted = () => typeof process !== "undefined" && process.env?.REMOTION_TEXT_RECORD === "1";

const Recorder: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const f = useCurrentFrame(), { fps, width, height } = useVideoConfig(), ref = React.useRef<HTMLDivElement>(null);
  const every = Math.max(1, Math.round(fps / 10)), due = f % every === 0;        // ten samples a second
  const [got, setGot] = React.useState<{ f: number; json: string } | null>(null);
  React.useLayoutEffect(() => {
    if (!due) return;
    const h = delayRender(`text record, frame ${f}`); let live = true;
    const tick = () => new Promise<void>((r) => requestAnimationFrame(() => r()));
    (async () => {                                                              // a tab's first frame is laid out late: read until the page is sized and two reads agree
      await document.fonts.ready;
      let json = "", last = "?";
      for (let i = 0; i < 60 && live && json !== last; i++) {
        await tick(); last = json || "?";
        json = ref.current && ref.current.offsetWidth === width ? JSON.stringify({ frame: f, texts: readText(ref.current, width, height) }) : "";
      }
      if (live && json) setGot({ f, json });
    })().finally(() => continueRender(h));
    return () => { live = false; };
  }, [f, due, width, height]);
  return (
    <>
      <div ref={ref} style={{ position: "absolute", inset: 0 }}>{children}</div>
      {due && got && got.f === f ? <Artifact filename={`${RECORD_PREFIX}${f}.json`} content={got.json} /> : null}
    </>
  );
};

/** wrap a composition's component so its on-screen text can be recorded */
export function withTextRecord<P extends object>(C: React.FC<P>): React.FC<P> {
  const W: React.FC<P> = (p) => (wanted() ? <Recorder><C {...p} /></Recorder> : <C {...p} />);
  W.displayName = `TextRecord(${C.displayName || C.name || "Component"})`;
  return W;
}
