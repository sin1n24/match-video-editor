# フェーズ② 連結の詳細

`concat_matches.py` がカット済み動画を演出付きで1本に連結する仕組みと仕様。

## 全体構成

```
[タイトル] → 各試合[ slate → 動画(複数可) → advance → progress ] → 演出なしの試合[ 動画のみ ]
```

- **タイトル**: `title.png` を 1920×864 に cover/crop（`force_original_aspect_ratio=increase`
  → `crop`）。16:9のタイトル画像でも画面いっぱいになる（上下が少し切れる）。BGMは
  `pastel color2.mp3`。表示 `TITLE_SEC`(3.5s)。
- **slate / advance / progress**: `serval_effects_*` 内の PNG連番フォルダから生成。
  - slate(2s)＝対戦カード紹介、advance(3s)＝勝ち上がり演出、progress(2.5s)＝トーナメント進行。
  - 音声: slate→`yattaze!1.mp3`、advance→`tumazuku kanzi1.mp3`、progress→無音。
- **動画**: 元音声を保持。右下にファイル名テロップ（白・`TELOP_FS`=96px・黒縁・冒頭
  `OVERLAY_SEC`=4s）、右上にロゴ。
- **ロゴ**: `*Day*.png`（無ければ title.png 以外の最初のpng）を高さ`LOGO_H`=120で右上に。
  **タイトル以外の全セグメントで常時表示**。

すべて **1920×864 / 30fps CFR / yuv420p / H.264 / AAC 48k stereo** に再エンコードしてから
concat demuxer (`-c copy`) で連結する。規格を完全に揃えるのが `-c copy` 連結が破綻しない鍵。

音声は `apad`（無音パディング）してから `-shortest` で映像尺に合わせる。これで効果音が
セグメントより短くても長くても破綻しない。

## 演出と試合の対応づけ（最重要・要確認）

`build_plan()` の自動割り当て:

1. `output/*.mp4` をファイル名で並べ、先頭の「**第N試合**」でグループ化（同じ試合の複数本を
   1グループに）。グループは試合番号順。
2. `serval_effects_*` から演出タグ `m01, m02, …` を抽出（試合番号が飛んでいてもタグは連番）。
3. **登場順**に グループ i ↔ タグ m(i+1) を対応。タグが足りない末尾グループ（エキシビション等）は
   **演出なし**（動画のみ）。

→ 試合番号が飛んでいても「登場順」で合うように設計してある（例: 第1,2,3,4,6試合＋m01〜m04
なら 第6試合だけ演出なし）。

**必ずスレート画像で照合する**。各 `serval_effects_*/*_slate_mNN/0040.png` を Read で開くと
試合名・対戦カードが表示される。動画グループの内容と一致するか確認すること。過去、動画の
ファイル名（例「準決勝」）とスレートの呼称（例「第2回戦」）がずれていた例がある。ずれて
いたら、`concat_matches.py` を編集して `build_plan()` の代わりに手書きの `PLAN`
（`(tag, slateフォルダ, advance, progress, [動画...])` のリスト）を渡すよう差し替える。

## テロップ文字＝ファイル名

テロップは動画のファイル名（拡張子と末尾`_cut`を除いたもの）をそのまま出す。だから
**フェーズ①の後にユーザーが試合名へリネームする**ことが前提（例:
`第4試合決勝戦1本目.mp4` → テロップ「第4試合決勝戦1本目」）。連結前に必ず `output/` を
再スキャンし、最新のファイル名で組む。

## 主要パラメータ（concat_matches.py 冒頭）

| 定数 | 既定 | 役割 |
|---|---|---|
| W, H, FPS | 1920, 864, 30 | 出力規格 |
| TITLE_SEC | 3.5 | タイトル秒数 |
| OVERLAY_SEC | 4.0 | テロップを出す冒頭秒数 |
| TELOP_FS | 96 | テロップ文字サイズ |
| LOGO_H | 120 | 右上ロゴの高さ |
| AUDIO_*_KEY | pastel/yattaze/tumazuku | 音声ファイルの部分一致キー |

ロゴ位置は `LOGO_OVERLAY` と `make_segment` の `overlay=W-w-40:40`（右上）。左上にしたい
場合は `40:40` に変える。テロップを動画全編に出したい場合は `enable='lt(t,…)'` を外す。

## 検証と後始末

- 連結後 `ffprobe -v error -show_entries format=duration -of csv=p=0 "<最終ファイル>"` で尺確認。
  ワイルドカード `*結合.mp4` は旧版にも当たることがあるので名指しが安全。
- 目視確認は、必要な時だけ `ffmpeg -ss <t> -i <final> -frames:v 1 C:/Users/<user>/chk.png`
  で抽出して Read（出力先は**非Japaneseパス**に。/tmp は git-bash で読めないことがある）。
- 中間ファイルは `output/_build/` に残る。再ビルドが速くなるので、ユーザーが消すと言うまで
  残してよい。`rm`/`Remove-Item` は権限拒否されやすいので削除はユーザー判断で。

## トラブルの早見表

- **Japaneseパスへの `> log` リダイレクトでツールがエラー** → ログを `C:/Users/<user>/…` に。
- **`!` 入りファイル名(yattaze!1.mp3) が bash で壊れる** → シングルクォート、または Python
  (subprocess) 経由。スクリプト内は subprocess なので問題ない。
- **`Path | None` で SyntaxError** → 古いPython。型注釈を外す（`def f(x=None):`）。
- **concat で映像が乱れる** → セグメントの規格不一致。全部 ENC_V/ENC_A と W×H/FPS に
  揃っているか確認。`setsar=1` と `-video_track_timescale` を全セグメントに付ける。
