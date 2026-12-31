"""trace.html を画面なしの Edge で開き、spec.json を写真に合わせて描いた結果を受け取る。

python -I trace.py spec.json 合成画像.png 出力フォルダー
"""

import argparse
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONT = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "NotoSansJP-VF.ttf"
EDGE = [
    Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("PROGRAMFILES", "")) / "Google/Chrome/Application/chrome.exe",
]


def check_edges(spec: Path, target: Path) -> None:
    """端に張り付いた細い図形は、写り込んだ外枠をなぞったもの。テクスチャに入れない。"""
    head = target.read_bytes()[16:24]
    w, h = int.from_bytes(head[:4]), int.from_bytes(head[4:])
    for i, e in enumerate(json.loads(spec.read_text("utf-8"))["elements"]):
        if e.get("edge"):
            continue  # 表示面の模様として確かめたもの
        pts = e.get("points") or [e["box"][:2], e["box"][2:]]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        if max(ys) < h * 0.05 or min(ys) > h * 0.95 or max(xs) < w * 0.02 or min(xs) > w * 0.98:
            raise SystemExit(f"elements[{i}] は端の細い図形です。外枠なら消す。表示面の模様なら \"edge\": true を付ける")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("spec", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--timeout", type=float, default=900)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    check_edges(a.spec, a.target)
    files = {"/": HERE / "trace.html", "/spec.json": a.spec, "/target.png": a.target, "/font/jp": FONT}
    types = {"/": "text/html; charset=utf-8", "/spec.json": "application/json", "/target.png": "image/png", "/font/jp": "font/ttf"}
    saved = {"traced.png", "compare.png", "overlay.png", "texture.png", "result.json"}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path not in files:
                self.send_error(404)
                return
            body = files[self.path].read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", types[self.path])
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            name = self.path.removeprefix("/save/")
            if name in saved:
                (a.out / name).write_bytes(body)
            self.send_response(204)
            self.end_headers()
            if name == "done":
                done.set()

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = next((b for b in EDGE if b.is_file()), None) or shutil.which("msedge")
    profile = tempfile.mkdtemp(prefix="trace-")
    proc = subprocess.Popen(
        [str(browser), "--headless=new", f"--user-data-dir={profile}", "--no-first-run",
         f"http://127.0.0.1:{server.server_port}/"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        if not done.wait(a.timeout):
            raise SystemExit("時間内に終わりませんでした。spec.json の書き間違いを確かめてください")
    finally:
        # このスクリプトが起動したプロセスの木だけを止める
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        server.shutdown()
        shutil.rmtree(profile, ignore_errors=True)
    print((a.out / "result.json").read_text("utf-8").splitlines()[2].strip())


if __name__ == "__main__":
    main()
