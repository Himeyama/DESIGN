# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""原寸フレームの切り出し(frames)、座標を読むための縮小画像(preview)、正面化と複数フレーム合成(front)。"""

import argparse
import json
import subprocess
import warnings
from pathlib import Path

import cv2
import numpy as np

TURN = {"none": "", "cw": ",transpose=1", "ccw": ",transpose=2"}


def read(path: Path) -> np.ndarray:
    # 日本語のパスは cv2.imread が読めない
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit(f"読めません: {path}")
    return img


def write(path: Path, img: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imencode(path.suffix, img)[1].tofile(path)


def frames(a: argparse.Namespace) -> None:
    a.out.mkdir(parents=True, exist_ok=True)
    rate = a.count / a.span
    cmd = ["ffmpeg", "-v", "error", "-hwaccel", "auto", "-ss", str(max(a.t - a.span / 2, 0))]
    cmd += ["-t", str(a.span), "-i", a.video, "-an", "-vf", f"fps={rate}{TURN[a.rotate]}"]
    cmd += ["-frames:v", str(a.count), "-y", str(a.out / "f%03d.png")]
    subprocess.run(cmd, check=True)
    scores = {}
    for path in sorted(a.out.glob("f*.png")):
        grey = cv2.resize(cv2.cvtColor(read(path), cv2.COLOR_BGR2GRAY), None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
        scores[path.name] = round(float(cv2.Laplacian(grey, cv2.CV_32F).var()), 1)
    ranked = sorted(scores, key=scores.get, reverse=True)
    print(f"{len(scores)} frames -> {a.out}")
    print("鮮明な順:", ", ".join(f"{n}={scores[n]}" for n in ranked[:4]))


def preview(a: argparse.Namespace) -> None:
    """座標の目盛りは原寸の画素。AIは目盛りから四隅を読む。"""
    img = read(a.image)
    x0, y0, x1, y1 = a.crop or (0, 0, img.shape[1], img.shape[0])
    part = img[y0:y1, x0:x1]
    s = a.size / max(part.shape[:2])
    small = cv2.resize(part, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    step = max(1, round((max(x1 - x0, y1 - y0)) / 10 / 100)) * 100
    for axis, lo, hi in ((0, x0, x1), (1, y0, y1)):
        for v in range((lo // step + 1) * step, hi, step):
            p = int((v - lo) * s)
            ends = [(p, 0), (p, small.shape[0])] if axis == 0 else [(0, p), (small.shape[1], p)]
            cv2.line(small, *ends, (0, 255, 255), 1)
            org = (p + 2, 14) if axis == 0 else (2, p - 3)
            cv2.putText(small, str(v), org, cv2.FONT_HERSHEY_PLAIN, 1, (0, 0, 0), 3)
            cv2.putText(small, str(v), org, cv2.FONT_HERSHEY_PLAIN, 1, (0, 255, 255), 1)
    if a.quad:
        q = np.int32((np.float32(a.quad).reshape(4, 2) - [x0, y0]) * s)
        cv2.polylines(small, [q], True, (255, 0, 255), 1)
    write(a.out, small)


def true_aspect(quad: np.ndarray, w: int, h: int, focal: float) -> float:
    """四隅の遠近から実物の幅/高さを求める(Zhang & He)。focal は焦点距離(画像の長辺に対する比)。

    焦点距離を1枚から推定すると、遠近が一方向にしか付かないときに大きく外れる。固定して計算する。
    """
    c = np.array([w / 2, h / 2])
    m1, m2, m4, m3 = (np.append(p - c, 1.0) for p in quad)  # 左上, 右上, 右下, 左下
    k2 = np.cross(m1, m4) @ m3 / (np.cross(m2, m4) @ m3)
    k3 = np.cross(m1, m4) @ m2 / (np.cross(m3, m4) @ m2)
    n2, n3 = k2 * m2 - m1, k3 * m3 - m1
    f2 = (focal * max(w, h)) ** 2
    d = np.array([1 / f2, 1 / f2, 1.0])
    return float(np.sqrt((n2 * d) @ n2 / ((n3 * d) @ n3)))


def sharpness(img: np.ndarray, mask: np.ndarray) -> float:
    # ならしてから測る。そのままだと、雑音の多いコマが鮮明と判定される
    grey = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (0, 0), 1.5)
    lap = cv2.Laplacian(grey, cv2.CV_32F)
    return float(lap[mask > 0].var())


def plausible(H: np.ndarray, quad: np.ndarray) -> bool:
    """基準の四隅が、相手のフレームでも大きさの近い凸四角形になるか。"""
    src = cv2.perspectiveTransform(quad[None], np.linalg.inv(H))[0]
    ratio = cv2.contourArea(src) / cv2.contourArea(quad)
    return bool(cv2.isContourConvex(src) and 0.3 < ratio < 3)


def align(k, d, base_k, base_d, least: int):
    pairs = cv2.BFMatcher().knnMatch(d, base_d, k=2)
    good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]
    # 基準の1点に多数が対応すると、全体を1点につぶす行列が選ばれる。1対1にする
    good = list({m.trainIdx: m for m in sorted(good, key=lambda m: -m.distance)}.values())
    if len(good) < least:
        return None
    src = np.float32([k[m.queryIdx].pt for m in good])
    tgt = np.float32([base_k[m.trainIdx].pt for m in good])
    H, inl = cv2.findHomography(src, tgt, cv2.USAC_MAGSAC, 2.0)
    if H is None or int(inl.sum()) < least:
        return None
    return H, int(inl.sum())


def noise(img: np.ndarray) -> float:
    """平らな所の細かいばらつき。小さいほど雑音が少ない。"""
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return round(float(np.median(np.abs(grey - cv2.GaussianBlur(grey, (0, 0), 2)))), 3)


def edge_strips(img: np.ndarray) -> list[str]:
    """端に、内側と明るさの違う帯があるか。外枠や背景が四隅の内側に入ったときに出る。"""
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    found = []
    for name, side in (("上", grey), ("下", grey[::-1]), ("左", grey.T), ("右", grey.T[::-1])):
        lines = np.median(side, axis=1)
        n = max(2, len(lines) // 25)
        bad = np.flatnonzero(np.abs(lines[:n] - np.median(lines[n : n * 3])) > 30)
        if len(bad):
            found.append(f"{name}端 {bad.max() + 1}px")
    return found


def front(a: argparse.Namespace) -> None:
    files = sorted(a.frames.glob("f*.png"))
    ref_path = a.frames / a.ref
    ref = read(ref_path)
    h, w = ref.shape[:2]
    quad = np.float32(a.quad).reshape(4, 2)  # 左上, 右上, 右下, 左下 (基準フレームの原寸画素)
    aspect = a.aspect or true_aspect(quad.astype(float), w, h, a.focal)
    top = (np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2
    side = (np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2
    ow = int(round(max(top, side * aspect)))
    oh = int(round(ow / aspect))
    dst = np.float32([[0, 0], [ow, 0], [ow, oh], [0, oh]])
    to_front = cv2.getPerspectiveTransform(quad, dst)

    # 特徴点は対象の面のまわりだけで合わせる(奥や手前の物に引っ張られないように)
    mask = np.zeros((h, w), np.uint8)
    centre = quad.mean(0)
    cv2.fillConvexPoly(mask, np.int32(centre + (quad - centre) * (1 + a.margin)), 255)
    sift = cv2.SIFT_create(nfeatures=8000, contrastThreshold=0.01)
    grey = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY)
    ref_k, ref_d = sift.detectAndCompute(grey, mask)
    ref_front = cv2.warpPerspective(ref, to_front, (ow, oh), flags=cv2.INTER_LANCZOS4)
    full = np.full((oh, ow), 255, np.uint8)

    layers, valid, report = [], [], []
    # 基準に近い時刻から順に合わせる。直接は合わないコマは、合わせ済みの隣のコマを経由する
    mid = files.index(ref_path)
    solved = [(mid, np.eye(3), ref_k, ref_d)]
    for index in sorted(range(len(files)), key=lambda i: abs(i - mid)):
        path = files[index]
        info = {"file": path.name}
        report.append(info)
        if path == ref_path:
            warped, cover = ref_front, full
        else:
            img = read(path)
            k, d = sift.detectAndCompute(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), None)
            H = None
            near = sorted(solved[1:], key=lambda s: abs(s[0] - index))[:2]
            for _, base, base_k, base_d in [solved[0], *near]:
                found = align(k, d, base_k, base_d, a.min_inliers)
                if found is not None and plausible(base @ found[0], quad):
                    H, info["inliers"] = base @ found[0], found[1]
                    break
            if H is None:
                info["skip"] = "位置合わせに失敗"
                continue
            M = to_front @ H
            warped = cv2.warpPerspective(img, M, (ow, oh), flags=cv2.INTER_LANCZOS4)
        # 残った小さいずれをオプティカルフローで詰める
        if path != ref_path:
            s = min(1.0, 1600 / max(ow, oh))
            g0 = cv2.resize(cv2.cvtColor(ref_front, cv2.COLOR_BGR2GRAY), None, fx=s, fy=s)
            g1 = cv2.resize(cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY), None, fx=s, fy=s)
            flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(g0, g1, None)
            flow = cv2.GaussianBlur(cv2.resize(flow, (ow, oh)), (0, 0), 8) / s
            np.clip(flow, -12, 12, out=flow)
            gx, gy = np.meshgrid(np.arange(ow, dtype=np.float32), np.arange(oh, dtype=np.float32))
            # ずれも座標に足してから、原寸の画素を一度だけ再標本化する
            pts = np.stack([gx + flow[..., 0], gy + flow[..., 1]], -1).reshape(-1, 1, 2)
            back = cv2.perspectiveTransform(pts, np.linalg.inv(M)).reshape(oh, ow, 2)
            warped = cv2.remap(img, back, None, cv2.INTER_LANCZOS4)
            cover = cv2.remap(np.full(img.shape[:2], 255, np.uint8), back, None, cv2.INTER_NEAREST)
            diff = cv2.absdiff(warped, ref_front)[cover > 0]
            info["diff"] = round(float(diff.mean()), 2)
            if info["diff"] > a.max_diff:
                info["skip"] = "基準と違いすぎる"
                continue
            # 経由に使うのは、面の上の特徴点だけ
            poly = cv2.perspectiveTransform(quad[None], np.linalg.inv(H))[0]
            on = [i for i, p in enumerate(k) if cv2.pointPolygonTest(poly, p.pt, False) >= 0]
            if len(on) >= a.min_inliers:
                solved.append((index, H, [k[i] for i in on], d[on]))
        info["sharp"] = round(sharpness(warped, cover), 1)
        layers.append(warped)
        valid.append(cover > 0)

    used = [r for r in report if "skip" not in r]
    best = max(r["sharp"] for r in used)
    keep = [i for i, r in enumerate(used) if r["sharp"] >= best * a.min_sharp]
    out = np.zeros((oh, ow, 3), np.uint8)
    for y in range(0, oh, 256):  # メモリを抑えるため帯ごとに処理する
        stack = np.stack([layers[i][y : y + 256] for i in keep]).astype(np.float32)
        ok = np.stack([valid[i][y : y + 256] for i in keep])
        stack[~ok] = np.nan
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            # 中央値から外れた値(通る人、映り込み)を捨てて平均する。中央値だけより雑音が減る
            med = np.nanmedian(stack, axis=0)
            spread = np.maximum(np.nanmedian(np.abs(stack - med), axis=0) * 1.4826, 3)
            stack[np.abs(stack - med) > 2.5 * spread] = np.nan
            mean = np.nanmean(stack, axis=0)
        mean = np.where(np.isnan(mean), ref_front[y : y + 256], mean)
        out[y : y + 256] = mean.round().clip(0, 255)
    write(a.out, out)
    write(a.out.with_name(a.out.stem + "_single.png"), ref_front)
    # 確認用: 左が基準1枚、右が合成。中央の等倍と全体の縮小を並べる
    s = min(1.0, 700 / max(ow, oh))
    whole = np.hstack([cv2.resize(i, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) for i in (ref_front, out)])
    cw, ch = min(700, ow), min(500, oh)
    cx, cy = (ow - cw) // 2, (oh - ch) // 2
    zoom = np.hstack([i[cy : cy + ch, cx : cx + cw] for i in (ref_front, out)])
    write(a.out.with_name(a.out.stem + "_check.jpg"), whole)
    write(a.out.with_name(a.out.stem + "_zoom.jpg"), zoom)
    summary = {"size": [ow, oh], "aspect": round(aspect, 4), "used": len(keep), "of": len(files), "noise_single": noise(ref_front), "noise_merged": noise(out), "edge_strips": edge_strips(out), "frames": report}
    a.out.with_suffix(".json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "frames"}, ensure_ascii=False))
    if summary["edge_strips"]:
        print("警告: 端に帯があります。外枠や背景が入っていないか確かめ、四隅を内側へ直してください:", summary["edge_strips"])


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(required=True)
    f = sub.add_parser("frames")
    f.add_argument("video")
    f.add_argument("out", type=Path)
    f.add_argument("--t", type=float, required=True, help="中心の時刻(秒)")
    f.add_argument("--span", type=float, default=1.0)
    f.add_argument("--count", type=int, default=12)
    f.add_argument("--rotate", choices=TURN, default="none")
    f.set_defaults(run=frames)
    v = sub.add_parser("preview")
    v.add_argument("image", type=Path)
    v.add_argument("out", type=Path)
    v.add_argument("--size", type=int, default=900)
    v.add_argument("--crop", type=int, nargs=4)
    v.add_argument("--quad", type=float, nargs=8)
    v.set_defaults(run=preview)
    r = sub.add_parser("front")
    r.add_argument("frames", type=Path)
    r.add_argument("out", type=Path)
    r.add_argument("--quad", type=float, nargs=8, required=True)
    r.add_argument("--ref", default="f006.png")
    r.add_argument("--aspect", type=float, help="実物の幅/高さ。分かるなら指定する")
    r.add_argument("--focal", type=float, default=0.7, help="焦点距離/画像の長辺。スマホの標準レンズの動画は約0.7")
    r.add_argument("--margin", type=float, default=0.05)
    r.add_argument("--min-inliers", type=int, default=25)
    r.add_argument("--max-diff", type=float, default=25)
    r.add_argument("--min-sharp", type=float, default=0.6)
    r.set_defaults(run=front)
    a = p.parse_args()
    a.run(a)


if __name__ == "__main__":
    main()
