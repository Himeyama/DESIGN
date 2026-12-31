# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///
"""動画をキーフレームから間引いて、時刻付きの小さい一覧画像にする。AIにはこれだけを読ませる。"""

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("video")
    p.add_argument("out", type=Path)
    p.add_argument("--step", type=float, default=4.0, help="何秒おきに取るか")
    p.add_argument("--width", type=int, default=216, help="回転後の1コマの幅")
    p.add_argument("--cols", type=int, default=8)
    p.add_argument("--rows", type=int, default=3)
    p.add_argument("--rotate", choices=["none", "cw", "ccw"], default="none", help="縦撮りで横倒しの動画を起こす")
    p.add_argument("--start", type=float, default=0.0)
    p.add_argument("--end", type=float)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        select = f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{a.step - 0.1})'"
        turn = {"none": "", "cw": "transpose=1,", "ccw": "transpose=2,"}[a.rotate]
        cmd = ["ffmpeg", "-hide_banner", "-hwaccel", "auto", "-skip_frame", "nokey", "-copyts"]
        cmd += ["-ss", str(a.start)]
        if a.end:
            cmd += ["-to", str(a.end)]
        cmd += ["-i", a.video, "-an", "-vf", f"{select},{turn}scale={a.width}:-2,showinfo"]
        cmd += ["-fps_mode", "passthrough", "-q:v", "4", f"{tmp}/%05d.jpg"]
        log = subprocess.run(cmd, capture_output=True, text=True, errors="replace", check=True).stderr
        times = [float(t) for t in re.findall(r"pts_time:\s*([\d.]+)", log)]
        files = sorted(Path(tmp).glob("*.jpg"))
        font = ImageFont.load_default(size=20)
        sheets = []
        per = a.cols * a.rows
        for n in range(0, len(files), per):
            chunk = list(zip(files[n : n + per], times[n : n + per]))
            w, h = Image.open(chunk[0][0]).size
            sheet = Image.new("RGB", (w * a.cols, h * a.rows), "black")
            for i, (f, t) in enumerate(chunk):
                x, y = i % a.cols * w, i // a.cols * h
                sheet.paste(Image.open(f), (x, y))
                d = ImageDraw.Draw(sheet)
                d.rectangle([x, y, x + 90, y + 26], fill="black")
                d.text((x + 4, y + 2), f"{t:.1f}s", fill="yellow", font=font)
            name = f"sheet_{n // per + 1:02d}.jpg"
            sheet.save(a.out / name, quality=80)
            sheets.append({"file": name, "from": chunk[0][1], "to": chunk[-1][1]})
    (a.out / "sheets.json").write_text(json.dumps(sheets, indent=1), encoding="utf-8")
    print(f"{len(files)} frames, {len(sheets)} sheets -> {a.out}")


if __name__ == "__main__":
    main()
