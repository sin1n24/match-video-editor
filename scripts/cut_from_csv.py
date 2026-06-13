#!/usr/bin/env python3
"""
detection.csv の確定区間を ffmpeg で個別カットする。
（whisper を再実行しないので高速。検出結果を確認・修正した後に使う）

Usage:
  python cut_from_csv.py "<フォルダパス>"
"""
import sys, csv, subprocess
from pathlib import Path

folder = Path(sys.argv[1])
out_dir = folder / "output"
csv_path = out_dir / "detection.csv"

with csv_path.open(encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

print(f"カット対象: {len(rows)} 区間\n")
for r in rows:
    src = folder / r["ファイル"]
    start = float(r["開始(秒)"])
    end = float(r["終了(秒)"])
    out = out_dir / r["出力名"]
    print(f"  {r['出力名']}  {r['開始(HH:MM:SS)']} → {r['終了(HH:MM:SS)']}  ({r['尺(秒)']}s)")
    subprocess.run([
        "ffmpeg", "-y",
        "-ss", str(start), "-to", str(end), "-i", str(src),
        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
        "-c:a", "aac",
        str(out)
    ], check=True, capture_output=True)

print(f"\n完了 → {out_dir}")
