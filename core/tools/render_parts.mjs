// render_parts.mjs - render a composition in parts that are kept, so a change re-renders only the parts it touches.
//
//   node tools/render_parts.mjs <CompositionId> out/x.mp4 [--props p.json] [--keys k.json] [--part 4] [--from s --to s]
//                               [--muted] [--crf 17] [--concurrency 4] [--force] [--browser-executable p] [--chrome-mode m]
//
// Kept in <out>.parts/ (video-only parts + manifest.json). A part is reused when its key is the same: the code in src/, the
// size/fps/crf, and what the part shows. What it shows comes from --keys ([{from, to, key}] in seconds, written by a tool that
// knows the film, e.g. footage.py finish); without --keys it is ALL the props, so any prop change renders everything.
// --from/--to (patch): render the parts overlapping that range and reuse the others even though the code or props changed.
// Before a reused part is trusted in a patch, one frame of it is drawn again and compared: a part that changed is rendered too.
// Parts are joined by stream copy, the frame count of the join is checked, and the sound is rendered once for the whole film
// (--muted: no sound). Also writes <out minus .mp4>.text.json: the text on screen (src/TextRecord.tsx) for text_check.py.
// Idea after VEED open-edit cli/src/commands/render.ts (Apache-2.0); written from scratch for Remotion.
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { execFileSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const FLAGS = new Set(["muted", "force"]), opt = {}, pos = [];
const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i++) {
  if (!argv[i].startsWith("--")) { pos.push(argv[i]); continue; }
  const [k, v] = argv[i].slice(2).split("="); opt[k] = v ?? (FLAGS.has(k) ? true : argv[++i]);
}
const [id, outArg] = pos;
if (!id || !outArg) { console.error("usage: node tools/render_parts.mjs <CompositionId> <out.mp4> [--props p.json] [--from s --to s]"); process.exit(2); }
const out = path.resolve(outArg), dir = `${out}.parts`, manifestPath = path.join(dir, "manifest.json");
const sha = (x) => crypto.createHash("sha1").update(x).digest("hex");
const readJson = (p) => JSON.parse(fs.readFileSync(p, "utf8"));

function hashTree(d, h) {
  for (const e of fs.readdirSync(d, { withFileTypes: true }).sort((a, b) => (a.name < b.name ? -1 : 1))) {
    const p = path.join(d, e.name);
    if (e.isDirectory()) hashTree(p, h); else h.update(path.relative(root, p).split(path.sep).join("/")).update(fs.readFileSync(p));
  }
  return h;
}
const codeHash = hashTree(path.join(root, "src"), crypto.createHash("sha1")).update(fs.readFileSync(path.join(root, "package-lock.json"))).digest("hex");

const inputProps = opt.props ? readJson(opt.props) : {};
const keys = opt.keys ? readJson(opt.keys) : null;
const browser = { browserExecutable: opt["browser-executable"] || process.env.VIDBUCKS_CHROME || null, chromeMode: opt["chrome-mode"] || process.env.VIDBUCKS_CHROME_MODE || "headless-shell" };
const envVariables = { REMOTION_TEXT_RECORD: "1" }, logLevel = "error";
const serveUrl = await bundle({ entryPoint: path.join(root, "src/index.ts"), rspack: true });
const composition = await selectComposition({ serveUrl, id, inputProps, envVariables, logLevel, ...browser });
const { fps, durationInFrames: total, width, height } = composition;
const crf = Number(opt.crf ?? 17), concurrency = Math.min(Number(opt.concurrency ?? 4), os.cpus().length), step = Math.max(1, Math.round(Number(opt.part ?? 4) * fps));
const patch = opt.from !== undefined || opt.to !== undefined;
const f0 = Math.floor(Number(opt.from ?? 0) * fps), f1 = Math.ceil(Number(opt.to ?? total / fps) * fps);
const shape = `${width}x${height}@${fps} crf${crf} part${step} total${total}`;

let old = { parts: [] };
try { old = readJson(manifestPath); } catch { /* first render */ }
if (patch && (!old.parts.length || old.shape !== shape || old.id !== id)) {
  console.log("render_parts: nothing to patch (no kept parts of this size, length and composition): rendering everything");
}
fs.mkdirSync(dir, { recursive: true });
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "vb-parts-"));
const still = async (frame) => {                                                // the look of one frame, as a hash
  const output = path.join(tmp, "still.png");
  await renderStill({ composition, serveUrl, inputProps, frame, output, imageFormat: "png", scale: 0.25, overwrite: true, envVariables, logLevel, ...browser });
  return sha(fs.readFileSync(output));
};

const parts = []; let rendered = 0, reused = 0;
for (let a = 0, i = 0; a < total; a += step, i++) {
  const b = Math.min(total, a + step), t0 = a / fps, t1 = b / fps, mid = Math.floor((a + b - 1) / 2);
  const shows = keys ? keys.filter((k) => k.from < t1 && k.to > t0).map((k) => k.key).join("|") : JSON.stringify(inputProps);
  const key = sha([codeHash, id, shape, a, b, shows].join("\n"));
  const kept = old.shape === shape && old.id === id ? old.parts.find((p) => p.a === a && p.b === b && fs.existsSync(path.join(dir, p.file))) : null;
  const touched = patch && a < f1 && b > f0;
  let use = null;
  if (kept && !opt.force && !touched) {
    if (kept.key === key) use = kept;
    else if (patch) {
      if ((await still(mid)) === kept.look) use = { ...kept, key: kept.key, trusted: "one frame compared" };
      else console.log(`render_parts: ${t0.toFixed(1)}-${t1.toFixed(1)} s is outside the range but changed too: rendering it`);
    }
  }
  if (use) { parts.push(use); reused++; continue; }
  const texts = [], file = `part-${String(i).padStart(4, "0")}-${key.slice(0, 10)}.mp4`;
  await renderMedia({
    composition, serveUrl, inputProps, codec: "h264", crf, muted: true, frameRange: [a, b - 1], concurrency, overwrite: true, outputLocation: path.join(dir, file),
    imageFormat: "jpeg", pixelFormat: "yuv420p", envVariables, logLevel, ...browser,
    onArtifact: (x) => { if (x.filename.startsWith("text-record/")) texts.push(JSON.parse(typeof x.content === "string" ? x.content : Buffer.from(x.content).toString("utf8"))); },
  });
  parts.push({ a, b, key, file, look: await still(mid), texts: texts.sort((p, q) => p.frame - q.frame) }); rendered++;
}

// join: stream copy, then count the frames, because a join that drops one shifts every caption after it
const list = path.join(tmp, "list.txt");
fs.writeFileSync(list, parts.map((p) => `file '${path.join(dir, p.file).split(path.sep).join("/").replace(/'/g, "'\\''")}'`).join("\n"));
const silent = path.join(tmp, "video.mp4"), ff = (...x) => execFileSync("ffmpeg", ["-v", "error", "-y", ...x], { stdio: ["ignore", "inherit", "inherit"] });
ff("-f", "concat", "-safe", "0", "-i", list, "-map", "0:v:0", "-c", "copy", "-movflags", "+faststart", silent);
const frames = Number(execFileSync("ffprobe", ["-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", silent], { encoding: "utf8" }).trim().replace(/,/g, ""));
if (frames !== total) { console.error(`render_parts: the join has ${frames} frames, the film ${total}; nothing written. Run again with --force.`); process.exit(1); }
fs.mkdirSync(path.dirname(out), { recursive: true });
if (opt.muted) fs.copyFileSync(silent, out);
else {
  const sound = path.join(tmp, "sound.wav");
  await renderMedia({ composition, serveUrl, inputProps, codec: "wav", concurrency, overwrite: true, outputLocation: sound, enforceAudioTrack: true, envVariables: {}, logLevel, ...browser });
  ff("-i", silent, "-i", sound, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", out);
}
fs.writeFileSync(manifestPath, JSON.stringify({ version: 1, id, shape, parts: parts.map(({ trusted, ...p }) => p) }));
for (const f of fs.readdirSync(dir)) if (f.startsWith("part-") && !parts.some((p) => p.file === f)) fs.rmSync(path.join(dir, f));
fs.writeFileSync(out.replace(/\.mp4$/i, "") + ".text.json", JSON.stringify({ version: 1, width, height, fps, frames: total, every: Math.max(1, Math.round(fps / 10)), samples: parts.flatMap((p) => p.texts) }));
fs.rmSync(tmp, { recursive: true, force: true }); fs.rmSync(serveUrl, { recursive: true, force: true });
console.log(`render_parts: ${out}  ${total} frames, ${parts.length} parts: ${rendered} rendered, ${reused} reused`);
process.exit(0);
