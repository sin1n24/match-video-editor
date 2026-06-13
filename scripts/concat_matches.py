#!/usr/bin/env python3
"""
タイトル・演出・ロゴ・テロップ・音声付きで試合動画を1本に連結する。

  タイトル(title.png + タイトルBGM) →
  各試合[ slate(+slate音) → 動画(テロップ+右上ロゴ) → advance(+advance音) → progress(無音) ] →
  演出が足りない末尾の試合（エキシビション等）は動画のみ

全セグメントを W×H / FPS CFR / yuv420p / AAC48k stereo に統一してから concat する。
大会フォルダ直下を自動検出する。対応づけ(PLAN)は実行時に表示されるので、スレート画像
（*_slate_mNN/0040.png）と照合し、ずれていればこのファイルの AUTODETECT 部か手書きの
PLAN で上書きすること。

Usage:
  python concat_matches.py "<大会フォルダ>"
"""
import sys, os, re, subprocess, tempfile
from pathlib import Path

# ===== 規格・見た目の設定 =============================================
W, H, FPS   = 1920, 864, 30
TITLE_SEC   = 3.5     # タイトルの表示秒数
OVERLAY_SEC = 4.0     # テロップを出す冒頭秒数
TELOP_FS    = 96      # テロップ文字サイズ
LOGO_H      = 120     # 右上ロゴの高さ
FONT        = r"C:/Windows/Fonts/NotoSansJP-Regular.ttf"

# 音声ファイル名（部分一致で探す）
AUDIO_TITLE_KEY   = "pastel"      # タイトルBGM
AUDIO_SLATE_KEY   = "yattaze"     # slate 効果音
AUDIO_ADVANCE_KEY = "tumazuku"    # advance 効果音

ENC_V = ["-c:v", "libx264", "-preset", "fast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-r", str(FPS), "-video_track_timescale", "30000"]
ENC_A = ["-c:a", "aac", "-ar", "48000", "-ac", "2"]
# =====================================================================

folder = Path(sys.argv[1])
OUT    = folder / "output"
WORK   = OUT / "_build"

LOGO_OVERLAY = (
    f"[0:v]scale={W}:{H}[bg];[1:v]scale=-1:{LOGO_H}[lg];"
    f"[bg][lg]overlay=W-w-40:40,setsar=1[v]"
)


# ---- 自動検出 -------------------------------------------------------
def find_one(folder: Path, pattern: str):
    hits = sorted(folder.glob(pattern))
    return hits[0] if hits else None


def find_audio(folder: Path, key: str):
    for p in sorted(folder.glob("*.mp3")):
        if key.lower() in p.name.lower():
            return p
    return None


def match_no(name: str) -> int:
    m = re.match(r"第(\d+)試合", name)
    return int(m.group(1)) if m else 9999


TITLE_IMG = folder / "title.png"
# ロゴ: title.png 以外の png（*Day*.png を優先）
LOGO_IMG  = (find_one(folder, "*Day*.png") or
             next((p for p in sorted(folder.glob("*.png")) if p.name != "title.png"), None))
AUDIO_TITLE   = find_audio(folder, AUDIO_TITLE_KEY)
AUDIO_SLATE   = find_audio(folder, AUDIO_SLATE_KEY)
AUDIO_ADVANCE = find_audio(folder, AUDIO_ADVANCE_KEY)
FX            = find_one(folder, "serval_effects*")


def build_plan():
    """カット済み動画を『第N試合』でグループ化し、演出 m01.. を登場順に割り当てる。"""
    videos = sorted((p for p in OUT.glob("*.mp4")), key=lambda p: (match_no(p.name), p.name))
    groups = {}
    for v in videos:
        groups.setdefault(match_no(v.name), []).append(v)
    ordered = [groups[k] for k in sorted(groups)]

    # 演出タグ m01, m02 … を抽出
    tags = []
    if FX:
        tags = sorted({m.group(0) for d in FX.iterdir() if d.is_dir()
                       for m in [re.search(r"m(\d+)", d.name)] if m})

    def fx_dir(tag: str, kind: str):
        return find_one(FX, f"*_{kind}_{tag}") if FX else None

    plan = []
    for i, vids in enumerate(ordered):
        tag = tags[i] if i < len(tags) else None
        if tag:
            plan.append((tag, fx_dir(tag, "slate"), fx_dir(tag, "advance"),
                         fx_dir(tag, "progress"), vids))
        else:
            plan.append((None, None, None, None, vids))   # 演出なし
    return plan


# ---- ffmpeg ヘルパ --------------------------------------------------
def ff_path(p) -> str:
    s = str(p).replace("\\", "/")
    s = s[:2].replace(":", "\\:") + s[2:]
    return s.replace(" ", "\\ ")


def write_text(text: str) -> Path:
    fd, path = tempfile.mkstemp(suffix=".txt", prefix="telop_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return Path(path)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("FFMPEG ERROR:\n" + (r.stderr or "")[-2000:])
        raise SystemExit(1)


def make_title(out: Path):
    print("  タイトル生成")
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,"
          f"crop={W}:{H},setsar=1")
    audio_in = (["-i", str(AUDIO_TITLE)] if AUDIO_TITLE
                else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
    afilt = "[1:a]apad[a]" if AUDIO_TITLE else "anullsrc=r=48000:cl=stereo[a]"
    run(["ffmpeg", "-y", "-loop", "1", "-i", str(TITLE_IMG), *audio_in,
         "-filter_complex", f"[0:v]{vf}[v];{afilt}",
         "-map", "[v]", "-map", "[a]", "-t", str(TITLE_SEC), *ENC_V, *ENC_A, str(out)])


def make_effect(folder_seq: Path, out: Path, audio=None):
    print(f"  演出 {folder_seq.name}  音声={audio.name if audio else '(無音)'}")
    audio_in = (["-i", str(audio)] if audio
                else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
    fc = LOGO_OVERLAY + ";[2:a]apad[a]"
    run(["ffmpeg", "-y", "-framerate", str(FPS), "-i", str(folder_seq / "%04d.png"),
         "-i", str(LOGO_IMG), *audio_in,
         "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
         "-shortest", *ENC_V, *ENC_A, str(out)])


def telop_name(fname: str) -> str:
    name = Path(fname).stem
    return name[:-4] if name.endswith("_cut") else name


def make_segment(src: Path, telop: str, out: Path):
    print(f"  動画+テロップ+ロゴ: {telop}")
    tmp = write_text(telop)
    fc = (
        f"[0:v]scale={W}:{H}[bg0];[1:v]scale=-1:{LOGO_H}[lg];"
        f"[bg0][lg]overlay=W-w-40:40[bg];"
        f"[bg]drawtext=fontfile='{ff_path(Path(FONT))}':textfile='{ff_path(tmp)}':"
        f"fontcolor=white:fontsize={TELOP_FS}:borderw=4:bordercolor=black@0.85:"
        f"x=w-text_w-40:y=h-text_h-40:enable='lt(t,{OVERLAY_SEC})',"
        f"setsar=1[v]"
    )
    run(["ffmpeg", "-y", "-i", str(src), "-i", str(LOGO_IMG),
         "-filter_complex", fc, "-map", "[v]", "-map", "0:a",
         *ENC_V, *ENC_A, str(out)])
    tmp.unlink(missing_ok=True)


def concat(segs, out: Path):
    lst = WORK / "_list.txt"
    with lst.open("w", encoding="utf-8") as f:
        for p in segs:
            f.write(f"file '{p.resolve().as_posix()}'\n")
    print(f"\n連結 ({len(segs)} セグメント) → {out.name}")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])


def main():
    print("=== 自動検出 ===")
    print(f"  title : {TITLE_IMG.name if TITLE_IMG.exists() else '(無し!)'}")
    print(f"  logo  : {LOGO_IMG.name if LOGO_IMG else '(無し!)'}")
    print(f"  fx    : {FX.name if FX else '(無し)'}")
    print(f"  音声  : title={AUDIO_TITLE and AUDIO_TITLE.name} / "
          f"slate={AUDIO_SLATE and AUDIO_SLATE.name} / advance={AUDIO_ADVANCE and AUDIO_ADVANCE.name}")

    plan = build_plan()
    print("\n=== 対応づけ（スレートと照合すること）===")
    for tag, slate, adv, prog, vids in plan:
        names = ", ".join(v.name for v in vids)
        print(f"  {tag or '(演出なし)'}: {names}")
    print()

    WORK.mkdir(exist_ok=True)
    segs = []
    title = WORK / "000_title.mp4"; make_title(title); segs.append(title)

    for gi, (tag, slate, adv, prog, vids) in enumerate(plan):
        print(f"\n[{tag or f'group{gi}'}]")
        if tag and slate:
            s = WORK / f"{gi:02d}_{tag}_1slate.mp4"; make_effect(slate, s, AUDIO_SLATE); segs.append(s)
        for vi, v in enumerate(vids):
            seg = WORK / f"{gi:02d}_2vid{vi}.mp4"
            make_segment(v, telop_name(v.name), seg); segs.append(seg)
        if tag and adv:
            a = WORK / f"{gi:02d}_{tag}_3adv.mp4";  make_effect(adv, a, AUDIO_ADVANCE); segs.append(a)
        if tag and prog:
            p = WORK / f"{gi:02d}_{tag}_4prog.mp4"; make_effect(prog, p, None);          segs.append(p)

    final = folder / f"{folder.name}_結合.mp4"
    concat(segs, final)
    print(f"\n完成 → {final}")


if __name__ == "__main__":
    main()
