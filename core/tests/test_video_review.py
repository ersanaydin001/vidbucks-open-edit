"""video_review.py on small synthetic films with known faults."""
import pathlib, subprocess, tempfile, unittest
try:
    import cv2, numpy as np
    from PIL import Image
    from tests import _path  # noqa: F401
    import video_review as V
except ImportError as e:
    V, WHY = None, str(e)


def ff(*x): subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, x)], check=True)


@unittest.skipIf(V is None, "needs opencv-python, numpy and pillow")
class Review(unittest.TestCase):
    def pics(self, d, n):
        for i in range(n):      # busy, distinct pictures
            r = np.random.default_rng(i); g = np.zeros((360, 640, 3), np.uint8)
            for _ in range(90):
                x, y = r.integers(0, 600), r.integers(0, 330); cv2.rectangle(g, (int(x), int(y)), (int(x + r.integers(8, 60)), int(y + r.integers(8, 50))), [int(c) for c in r.integers(0, 255, 3)], -1)
            Image.fromarray(g).save(d / f"p{i}.png")

    def film(self, d, order, audio="sine=300:d=60", gain="-3dB", sec=2):
        (d / "l.txt").write_text("".join(f"file 'p{i}.png'\nduration {sec}\n" if i is not None else f"file 'k.png'\nduration {sec}\n" for i in [*order, order[-1]]), encoding="utf-8")
        Image.new("RGB", (640, 360)).save(d / "k.png")
        ff("-f", "concat", "-safe", 0, "-i", d / "l.txt", "-f", "lavfi", "-i", audio, "-vf", "fps=25,format=yuv420p", "-af", f"volume={gain}", "-t", sec * len(order), d / "f.mp4")
        return V.review(d / "f.mp4", d / "r", lufs=-15)[0]

    def test_faults_are_found(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t); self.pics(d, 4); F = self.film(d, [0, 1, 0, 2, None, 0, 3, 0, 1], gain="-30dB"); K = {f["kind"]: f for f in F}
            self.assertEqual(K["black"]["level"], "FAIL"); self.assertAlmostEqual(K["black"]["at"][0], 8, delta=.2)
            self.assertEqual(K["loudness"]["level"], "FAIL"); self.assertEqual(len(K["repeat"]["at"]), 4)
            self.assertTrue((d / "r/shots_1.jpg").exists() and (d / "r/repeats.jpg").exists())

    def test_different_shots_are_not_repeats(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t); self.pics(d, 6); self.assertNotIn("repeat", {f["kind"] for f in self.film(d, range(6))})

    def test_words_from_timing(self):
        with tempfile.TemporaryDirectory() as t:
            p = pathlib.Path(t) / "timing.json"; p.write_text('{"words":[{"w":"Este","s":0,"e":1},{"w":"niño.","s":1,"e":2},{"w":"Sí.","s":70,"e":71}]}', encoding="utf-8")
            self.assertEqual(V.spoken(p), [(0, "Este niño."), (70, "Sí.")])
