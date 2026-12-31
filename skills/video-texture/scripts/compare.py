# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""元の画像・テクスチャ・差分を並べ、誤差を文字の所とそれ以外に分けて測る。

元の画像は、地の色の明るさのむら(照明)を平面で近似して割り、地が白になるように直してから比べる。
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def read(path: Path) -> np.ndarray:
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR).astype(np.float32)


def flatten(photo: np.ndarray, texture: np.ndarray) -> np.ndarray:
    """テクスチャで白い所を地とみなし、写真のその所の明るさに平面を当てはめて割る。"""
    ground = cv2.erode(np.uint8(texture.min(axis=2) >= 254), np.ones((25, 25), np.uint8)) > 0
    y, x = np.nonzero(ground)
    y, x = y[::50], x[::50]
    basis = np.stack([np.ones_like(x), x, y, x * x, y * y, x * y], 1).astype(np.float64)
    gy, gx = np.mgrid[0 : photo.shape[0], 0 : photo.shape[1]].astype(np.float64)
    out = np.empty_like(photo)
    for k in range(3):
        c = np.linalg.lstsq(basis, photo[y, x, k].astype(np.float64), rcond=None)[0]
        light = c[0] + c[1] * gx + c[2] * gy + c[3] * gx * gx + c[4] * gy * gy + c[5] * gx * gy
        out[..., k] = photo[..., k] * (255 / light)
    return out.clip(0, 255)


def stats(diff: np.ndarray, mask: np.ndarray) -> dict:
    d = diff[mask]
    return {"mean": round(float(d.mean()), 2), "over30_percent": round(float((d > 30).mean() * 100), 2)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("photo", type=Path, help="正面化した合成画像")
    p.add_argument("trace", type=Path, help="trace.py の出力フォルダー")
    p.add_argument("out", type=Path)
    a = p.parse_args()
    result = json.loads((a.trace / "result.json").read_text("utf-8"))
    photo, traced, texture = read(a.photo), read(a.trace / "traced.png"), read(a.trace / "texture.png")
    h, w = photo.shape[:2]
    text = np.zeros((h, w), bool)
    pad = 24  # ぼけと字形の違いが及ぶ幅
    for e in result["elements"]:
        if e["type"] == "text":
            x0, y0, x1, y1 = (int(v) for v in e["box"])
            text[max(y0 - pad, 0) : y1 + pad, max(x0 - pad, 0) : x1 + pad] = True
    sigma = result["blur"]
    flat = flatten(photo, texture)
    report = {}
    for name, ref, img in (("shape_photo_color", photo, traced), ("texture", flat, texture)):
        diff = np.abs(ref - cv2.GaussianBlur(img, (0, 0), sigma)).mean(axis=2)
        report[name] = {"all": stats(diff, np.ones_like(text)), "without_text": stats(diff, ~text), "text_only": stats(diff, text)}
    def sheet(path: Path, images: list, ref: np.ndarray, img: np.ndarray) -> None:
        """images を縦に並べ、最後に ref と img の差分(4倍)を付ける。"""
        diff = np.abs(ref - cv2.GaussianBlur(img, (0, 0), sigma)).mean(axis=2)
        heat = cv2.applyColorMap(np.uint8(np.clip(diff * 4, 0, 255)), cv2.COLORMAP_INFERNO)
        rows = []
        for label, part in [*images, ("difference x4", heat)]:
            bar = np.zeros((60, w, 3), np.uint8)
            cv2.putText(bar, label, (12, 44), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 3)
            rows += [bar, part.astype(np.uint8)]
        cv2.imencode(".png", np.vstack(rows))[1].tofile(path)

    sheet(a.out, [("original", photo), ("original (light corrected)", flat), ("texture", texture)], flat, texture)
    # 色を差し替える前(写真と色を合わせたトレース)を、直していない元の画像と比べる
    matched = a.out.with_name(a.out.stem + "_matched.png")
    sheet(matched, [("original", photo), ("trace (colors matched to photo)", traced)], photo, traced)
    # 利用者に見せる4枚: 元の画像・色を合わせたトレース・テクスチャ・1と2の差分を縦に並べる
    four = a.out.with_name(a.out.stem + "_four.png")
    sheet(four, [("1. original", photo), ("2. trace (photo colors)", traced), ("3. texture", texture)], photo, traced)
    a.out.with_suffix(".json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
