"""speech_probe, snap (cut edges), silent clips in footage.py render, caption_place, text_record and text_check's exit codes."""
import argparse, contextlib, io, json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
from . import _path
import numpy as np
import caption_place as CP, footage as F, speech_probe as SP, text_record as TR


def ff(*a): subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)
def W(w, s, e): return {"w": w, "s": s, "e": e}


class SpeechProbe(unittest.TestCase):
    def env(self, *spans, total=4.0):
        e = np.full(int(total * 100), -60.0)
        for a, b in spans: e[int(a * 100):int(b * 100)] = -15.0
        return e

    def test_onset_decay_gaps(self):
        r = SP.analyse(self.env((1.0, 2.0), (2.5, 3.5)), 0.25)
        self.assertEqual((r["onset"], r["decay"]), (1.0, 3.5)); self.assertEqual(r["gaps"], [(0.0, 1.0), (2.0, 2.5), (3.5, 4.0)])

    def test_flat_sound_has_no_gap(self):
        r = SP.analyse(np.full(300, -30.0), 0.05); self.assertFalse(r["speech"]); self.assertEqual(r["gaps"], [])

    def test_no_sound(self): self.assertFalse(SP.analyse(np.zeros(0))["speech"])


class Snap(unittest.TestCase):
    words = [W("one", 0.6, 1.4), W("two", 1.4, 1.9), W("three", 2.2, 3.0), W("four", 3.0, 3.4)]
    gaps = [(0.0, 1.0), (2.0, 2.5), (3.5, 4.0)]

    def test_early_word_time_is_corrected(self):
        a, b, inside = F.snap({"start": 0.6, "end": 1.9}, self.words, [0.05, 0.08], self.gaps, 4.0)
        self.assertAlmostEqual(a, 0.95); self.assertAlmostEqual(b, 2.08); self.assertEqual(len(inside), 2)

    def test_edge_inside_the_voice_keeps_word_time_and_is_reported(self):
        seg = {"start": 0.6, "end": 1.4}; a, b, _ = F.snap(seg, self.words, [0.05, 0.08], self.gaps, 4.0)
        self.assertEqual(seg["_voiced"], ["end"]); self.assertLess(b, 1.4)

    def test_without_gaps_as_before(self):
        a, b, _ = F.snap({"start": 0.6, "end": 1.9}, self.words, [0.05, 0.08]); self.assertAlmostEqual(a, 0.55); self.assertAlmostEqual(b, 1.98)

    def test_silent_parts(self):
        self.assertEqual(F.snap({"start": 1, "end": 9}, [], [0.05, 0.08], None, 4.0)[:2], (1, 4.0))
        with self.assertRaises(SystemExit): F.snap({"start": 3.6, "end": 3.9}, self.words, [0.05, 0.08], self.gaps, 4.0)
        self.assertEqual(F.snap({"start": 3.6, "end": 3.9, "silent": True}, self.words, [0.05, 0.08], self.gaps, 4.0)[:2], (3.6, 3.9))


class Render(unittest.TestCase):
    def project(self, d, edl, clips):
        t = d / "edit/transcripts"; t.mkdir(parents=True)
        for name, words in clips.items():
            st = (d / f"{name}.mp4").stat(); (t / f"{name}.json").write_text(json.dumps({"size": st.st_size, "mtime": int(st.st_mtime), "words": words}), encoding="utf-8")
        (d / "edit/edl.json").write_text(json.dumps({"sources": {n: f"{n}.mp4" for n in clips}, "segments": edl}), encoding="utf-8")

    def render(self, d):
        with contextlib.redirect_stdout(io.StringIO()):
            F.cmd_render(argparse.Namespace(dir=str(d), edl=None, out=None, preview=False, lufs=-16.0, aspect=None))
        return json.loads((d / "edit/cut.json").read_text(encoding="utf-8")), F.probe(d / "edit/cut.mp4")

    def test_silent_clip_beside_a_talking_one(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t)
            ff("-f", "lavfi", "-i", "color=red:s=320x180:r=25:d=3", "-f", "lavfi", "-i", "sine=300:d=1", "-filter_complex", "[1]adelay=1000,apad=whole_dur=3[a]", "-map", "0:v", "-map", "[a]", d / "talk.mp4")
            ff("-f", "lavfi", "-i", "color=blue:s=320x180:r=25:d=2", d / "mute.mp4")
            self.project(d, [{"src": "talk", "start": 0.7, "end": 1.9}, {"src": "mute", "start": 0.5, "end": 1.5}], {"talk": [W("hello", 0.7, 1.9)], "mute": []})
            meta, p = self.render(d)
            self.assertTrue(p["audio"]); self.assertAlmostEqual(meta["segments"][0]["in"], 0.95, delta=0.03)
            self.assertGreaterEqual(meta["words"][0]["s"], 0); self.assertAlmostEqual(p["duration"], meta["duration"], delta=0.1)

    def test_only_silent_clips(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t); ff("-f", "lavfi", "-i", "testsrc=s=320x180:r=25:d=2", d / "mute.mp4")
            self.project(d, [{"src": "mute", "start": 0, "end": 1}], {"mute": []}); self.assertAlmostEqual(self.render(d)[1]["duration"], 1, delta=0.1)


class Parts(unittest.TestCase):
    def test_a_changed_overlay_changes_only_its_stretch(self):
        meta = {"size": [1920, 1080], "fps": 30, "duration": 10, "words": [], "segments": [{"seg": 0, "id": "x", "at": 0, "in": 0, "out": 10}]}
        k = lambda text: F.part_keys(None, meta, [{"kind": "lower", "at": 6, "dur": 2, "text": text}], [], "none", pathlib.Path("."))
        a, b = k("Ada"), k("Eda"); self.assertEqual([x["from"] for x, y in zip(a, b) if x != y], [5.9])


class Captions(unittest.TestCase):
    words = [W(w, i * 0.3, i * 0.3 + 0.28) for i, w in enumerate("we opened the harbour early this morning".split())]

    def zones(self, face, overlays=(), shots=((0, 2.1),)):
        return CP.place(list(shots), [(i / 4, [face] if face else []) for i in range(17)], self.words, list(overlays), "sentence", 1080, 1920)

    def test_usual_height_when_clear(self): self.assertEqual(self.zones((0.3, 0.2, 0.7, 0.45))[0]["y"], 0.70)

    def test_moves_off_a_face(self):
        face = (0.3, 0.6, 0.7, 0.85); z = self.zones(face)[0]; w, h = CP.caption_box(self.words, "sentence", 1080, 1920)
        self.assertEqual(z["why"], "moved off a face"); self.assertEqual(CP.covered(z["y"], w, h, [face]), 0); self.assertLessEqual(z["y"] + h, 0.821)

    def test_nowhere_clear_is_said(self): self.assertTrue(self.zones((0.0, 0.0, 1.0, 1.0))[0]["why"].startswith("no clear"))

    def test_face_under_a_cutaway_does_not_count(self):
        self.assertEqual(self.zones((0.3, 0.6, 0.7, 0.85), [{"kind": "broll", "at": 0, "dur": 5, "mode": "full"}])[0]["y"], 0.70)


class TextGate(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.v = pathlib.Path(self.t.name) / "a.mp4"
        ff("-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=2", "-vf", "drawbox=x=100:y=100:w=200:h=8:color=0x202020:t=fill", self.v)

    def tearDown(self): self.t.cleanup()

    def record(self, **k):
        s = [{"frame": f, "texts": [{"text": "Hello", "box": [100, 90, 200, 30], "size": 30, "opacity": 1}]} for f in range(0, 60, 3)]
        TR.path_for(self.v).write_text(json.dumps({"version": 1, "width": 640, "height": 360, "fps": 30, "frames": 60, "every": 3, "samples": s, **k}), encoding="utf-8")

    def run_check(self, env=None):
        return subprocess.run([sys.executable, str(_path.TOOLS / "text_check.py"), str(self.v)], capture_output=True, text=True, env=env)

    def test_record_is_used_and_finds_low_contrast(self):
        self.record(); r = self.run_check(); self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("CONTRAST", r.stdout); self.assertIn("from the render", r.stdout)

    def test_wrong_or_old_record_is_refused(self):
        self.record(frames=300); self.assertIsNone(TR.load(self.v, 640, 360, 2.0)[0])
        self.record(); os.utime(TR.path_for(self.v), (1, 1)); self.assertIsNone(TR.load(self.v, 640, 360, 2.0)[0])

    @unittest.skipIf(sys.platform in ("win32", "darwin"), "needs a PATH without OCR")
    def test_unreadable_is_not_a_pass(self):
        b = pathlib.Path(self.t.name) / "bin"; b.mkdir()
        for x in ("ffmpeg", "ffprobe"): os.symlink(shutil.which(x), b / x)
        r = self.run_check({**os.environ, "PATH": str(b)}); self.assertEqual(r.returncode, 2); self.assertIn("NOT CHECKED", r.stderr)


if __name__ == "__main__":
    unittest.main()
