#!/usr/bin/env python3
"""
試合動画の不要部分カット（個別出力版）

faster-whisper で審判の合図を検出し、
  開始合図(はじめ/かいし/スタート等)の 1秒前   〜   終了合図(それまで/やめ/場外/ストップ/終了等)の 1秒後
を残して ffmpeg で切り出す。審判が言い忘れた場合は動画の頭/末尾で代替する。

Usage:
  python cut_matches.py "<フォルダパス>"          # 検出のみ（detection.csv + 文字起こし）
  python cut_matches.py "<フォルダパス>" --cut     # 個別カット実行（output/ に出力）
"""

import sys, os, csv, subprocess, tempfile
from pathlib import Path
from faster_whisper import WhisperModel
import jaconv

# =====================================================================
# 設定
# =====================================================================
MODEL_SIZE   = "large-v3"
DEVICE       = "cpu"
COMPUTE_TYPE = "int8"

# キーワードは norm_text（カタカナ→ひらがな + NFKC + 句読点除去）と同じ正規化で比較される。
# そのためカタカナ語はひらがなで記述する（スタート→すたーと）。漢字はそのまま。
START_KEYWORDS = [
    "はじめ", "始め", "かいし", "開始", "試合開始",
    "すたーと",                        # スタート
]
END_KEYWORDS = [
    "それまで", "そこまで", "やめ",
    "これまで", "ここまで",            # 審判が「やめ」の代わりにこう言う
    "じょうがい", "場外",
    "すとっぷ",                        # ストップ
    "しゅうりょう", "終了",
    "とれまで", "取れまで",            # 「それまで」の誤認識対策
]

PAD_HEAD = 1.0    # 開始合図の何秒前から残すか
PAD_TAIL = 1.0    # 終了合図の何秒後まで残すか
MIN_SEC  = 3.0    # これ未満の区間は誤検出として除外

VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".mts", ".m2ts", ".MP4", ".MOV"}
# =====================================================================


def norm_text(s: str) -> str:
    return jaconv.normalize(jaconv.kata2hira(s)).strip("、。・！？!? 　")


def probe_duration(video: Path) -> float:
    r = subprocess.run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "csv=p=0", str(video)
    ], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def extract_audio(video: Path, wav: Path):
    subprocess.run([
        "ffmpeg", "-y", "-i", str(video),
        "-vn", "-ar", "16000", "-ac", "1", str(wav)
    ], check=True, capture_output=True)


def transcribe(wav: Path, model: WhisperModel):
    segments, _ = model.transcribe(
        str(wav), language="ja",
        word_timestamps=True, vad_filter=True
    )
    return [(w.start, w.end, norm_text(w.word))
            for seg in segments for w in seg.words]


def find_keywords(words: list, keywords: list) -> list:
    text = ""
    char2idx = []
    for i, (s, e, t) in enumerate(words):
        text += t
        char2idx += [i] * len(t)

    hits = []
    for kw in keywords:
        pos = text.find(kw)
        while pos != -1:
            wi = char2idx[pos]
            wj = char2idx[pos + len(kw) - 1]
            hits.append((words[wi][0], words[wj][1], kw))
            pos = text.find(kw, pos + 1)
    hits.sort(key=lambda x: x[0])
    return hits


def dedup_last(hits: list, gap: float = 5.0) -> list:
    """クラスタ内の最後を残す（「よーい、はじめ」のように合図が最後に来るため）"""
    result = []
    for h in hits:
        if result and h[0] - result[-1][0] <= gap:
            result[-1] = h
        else:
            result.append(h)
    return result


def dedup_first(hits: list, gap: float = 3.0) -> list:
    """クラスタ内の最初を残す（最初の終了信号を採用）"""
    result = []
    for h in hits:
        if not result or h[0] - result[-1][0] > gap:
            result.append(h)
    return result


def pair_matches(starts: list, ends: list, duration: float) -> list:
    """
    開始/終了をペアリング。言い忘れにも対応:
      - 開始ありで対応する終了が無い → 動画末尾まで
      - 終了が先頭にあり対応する開始が無い → 動画の頭(0)から
    戻り値: [(clip_start, clip_end, start_kw, end_kw), ...]
    """
    matches = []
    si = ei = 0
    n_s, n_e = len(starts), len(ends)

    # 先頭に「開始より前の終了」があるケース（開始言い忘れ）→ 頭から
    while ei < n_e and (si >= n_s or ends[ei][0] < starts[si][0] if n_s else True):
        e = ends[ei]
        matches.append((0.0, e[1] + PAD_TAIL, "(頭)", e[2]))
        ei += 1
        break  # 頭の補完は1回だけ

    while si < n_s:
        st = starts[si]
        # この開始より後にある最初の終了
        nxt = None
        while ei < n_e:
            if ends[ei][0] > st[0]:
                nxt = ends[ei]
                ei += 1
                break
            ei += 1
        if nxt is not None:
            matches.append((max(0.0, st[0] - PAD_HEAD), nxt[1] + PAD_TAIL, st[2], nxt[2]))
        else:
            # 終了言い忘れ → 末尾まで
            matches.append((max(0.0, st[0] - PAD_HEAD), duration, st[2], "(末尾)"))
        si += 1

    # 長さフィルタ
    return [m for m in matches if (m[1] - m[0]) >= MIN_SEC]


def sec_to_hms(s: float) -> str:
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    return f"{h:02d}:{m:02d}:{s % 60:06.3f}"


def cut_clip(src: Path, start: float, end: float, out: Path):
    subprocess.run([
        "ffmpeg", "-y",
        "-ss", str(start), "-to", str(end), "-i", str(src),
        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
        "-c:a", "aac",
        str(out)
    ], check=True)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    folder   = Path(sys.argv[1])
    do_cut   = "--cut"   in sys.argv
    do_debug = "--debug" in sys.argv or not do_cut  # 検出時は文字起こしも残す

    videos = sorted(
        p for p in folder.iterdir()
        if p.suffix in VIDEO_EXTS and not p.name.startswith("_")
    )
    if not videos:
        print(f"動画ファイルが見つかりません: {folder}")
        sys.exit(1)

    out_dir = folder / "output"
    out_dir.mkdir(exist_ok=True)

    print(f"フォルダ : {folder}")
    print(f"動画     : {len(videos)} 本")
    print(f"モデル   : {MODEL_SIZE}  ({DEVICE}/{COMPUTE_TYPE})")
    print(f"余白     : 前 {PAD_HEAD}s / 後 {PAD_TAIL}s")
    print(f"モード   : {'個別カット実行' if do_cut else '検出のみ ← --cut で切り出し'}\n")

    print("モデル読み込み中...")
    model = WhisperModel(MODEL_SIZE, device=DEVICE, compute_type=COMPUTE_TYPE)

    csv_path = out_dir / "detection.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["ファイル", "区間#", "開始合図", "終了合図",
                    "開始(秒)", "終了(秒)",
                    "開始(HH:MM:SS)", "終了(HH:MM:SS)", "尺(秒)", "出力名"])

        for video in videos:
            print(f"\n▼ {video.name}")
            duration = probe_duration(video)
            wav = out_dir / (video.stem + "_tmp.wav")

            print("  音声抽出...")
            extract_audio(video, wav)

            print("  文字起こし中...")
            words = transcribe(wav, model)

            starts  = dedup_last(find_keywords(words, START_KEYWORDS))
            ends    = dedup_first(find_keywords(words, END_KEYWORDS))
            matches = pair_matches(starts, ends, duration)

            print(f"  開始×{len(starts)}  終了×{len(ends)}  → 区間×{len(matches)}  (長さ {duration:.1f}s)")

            if do_debug:
                txt_path = out_dir / (video.stem + "_transcript.txt")
                with txt_path.open("w", encoding="utf-8") as tf:
                    for ws, we, wt in words:
                        tf.write(f"[{ws:7.2f}s] {wt}\n")

            for i, (s, e, skw, ekw) in enumerate(matches, 1):
                out_name = f"{video.stem}_{i:02d}.mp4" if len(matches) > 1 else f"{video.stem}_cut.mp4"
                w.writerow([video.name, i, skw, ekw,
                            f"{s:.2f}", f"{e:.2f}",
                            sec_to_hms(s), sec_to_hms(e), f"{e-s:.1f}", out_name])
                print(f"    区間{i}: [{skw}→{ekw}] {sec_to_hms(s)} → {sec_to_hms(e)}  ({e-s:.1f}s)")

                if do_cut:
                    out = out_dir / out_name
                    cut_clip(video, s, e, out)

            wav.unlink(missing_ok=True)

    print(f"\n検出結果 → {csv_path}")
    if not do_cut:
        print("CSV と *_transcript.txt を確認し、問題なければ --cut を付けて再実行してください。")
    else:
        print(f"個別カット完了 → {out_dir}")


if __name__ == "__main__":
    main()
