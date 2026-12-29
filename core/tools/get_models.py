#!/usr/bin/env python
"""get_models.py - fetch the small local models the tools use, checked against a known hash.

  python tools/get_models.py            # face detection (YuNet, MIT, 230 KB): reframing on faces, captions off faces
  python tools/get_models.py --check    # exit 1 when it is missing
Without it footage.py still works: it frames on motion and leaves the captions at their usual height."""
import hashlib, pathlib, sys, urllib.request

YUNET = pathlib.Path(__file__).resolve().parents[1] / "models/yunet/face_detection_yunet_2023mar.onnx"
URL = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
SHA = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"


def good(): return YUNET.exists() and hashlib.sha256(YUNET.read_bytes()).hexdigest() == SHA


if __name__ == "__main__":
    if good(): print(f"yunet ready: {YUNET}"); sys.exit(0)
    if "--check" in sys.argv: print("yunet missing: python tools/get_models.py"); sys.exit(1)
    data = urllib.request.urlopen(URL, timeout=60).read()
    if hashlib.sha256(data).hexdigest() != SHA: sys.exit("the downloaded model does not match its known hash: not installed")
    YUNET.parent.mkdir(parents=True, exist_ok=True); YUNET.write_bytes(data); print(f"yunet installed: {YUNET}")
