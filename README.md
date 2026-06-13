# match-video-editor

ロボット競技（JRRF ミニかわロボ等）の試合動画を編集する [Claude Code スキル](https://docs.claude.com/en/docs/claude-code/skills)。
審判の合図を音声認識で検出して各試合を個別にカットし、タイトル・スレート/勝ち上がり演出・
ロゴ・テロップ・BGM を付けて 1 本に連結する、2 段階のワークフローをまとめたもの。

> [!WARNING]
> **スキル化後は未テストです。**
> 同梱スクリプトの元になったコードは JRRF2026 Day1 / Day2 の実作業で動作実績がありますが、
> このリポジトリに収めるにあたり以下を**汎用化（一般化）しており、その状態での実行検証は
> 行っていません**:
> - `concat_matches.py` … 特定フォルダ向けのハードコードを、フォルダ自動検出＋演出と試合の
>   自動対応づけに書き換え（**新規・未実行**）
> - 検出/カット系は引数化済みだが、本リポジトリ構成での通し実行は未確認
>
> 初回利用時は少数の動画で挙動を確認し、特に「演出と試合の対応づけ」をスレート画像で
> 必ず照合してください。

## 構成

```
match-video-editor/
├── SKILL.md                  # 全体ワークフロー＋トリガー記述（Claudeが読む本体）
├── scripts/
│   ├── cut_matches.py        # faster-whisperで合図検出 → detection.csv ＋ 文字起こし
│   ├── cut_from_csv.py       # detection.csv の確定区間を ffmpeg でカット（whisper不要・高速）
│   └── concat_matches.py     # タイトル/演出/ロゴ/テロップ/音声付きで連結（汎用化・未テスト）
└── references/
    ├── detection.md          # キーワード・言い忘れ・複数本勝負・CSV確認の観点
    └── concat.md             # 演出対応づけ・テロップ・エンコード規格・トラブル早見表
```

## ワークフロー概要

**① 検出・個別カット**
1. `python scripts/cut_matches.py "<大会フォルダ>"` — 審判の合図（はじめ／それまで等）を
   検出し、開始合図の1秒前〜終了合図の1秒後で `output/detection.csv` を作る。言い忘れも補完。
2. CSV と文字起こしを確認・修正（誤検出の削除、取りこぼしの修正、複数本勝負の分割など）。
3. `python scripts/cut_from_csv.py "<大会フォルダ>"` — CSV から各試合を `output/` に切り出す。
4. （多くの場合）`output/` の動画を取捨選択し、試合名にリネーム（テロップに使われる）。

**② タイトル・演出付き連結**
- `python scripts/concat_matches.py "<大会フォルダ>"` —
  `タイトル → 各試合[slate→動画→advance→progress] → 演出なしの試合[動画のみ]` を連結。
- 規格は **1920×864 / 30fps / H.264 yuv420p / AAC 48k stereo** に統一。

## 前提環境

- Windows / ffmpeg・ffprobe（v8 系で確認）/ Python 3.9 以上
- Python 依存: `faster-whisper`, `jaconv`（検出フェーズのみ。連結は ffmpeg だけ）
- 演出 `serval_effects_*`（PNG 連番）は外部ソフトが生成する前提（このリポジトリには含まない）

## インストール（Claude Code 個人スキルとして）

`~/.claude/skills/match-video-editor/` に配置すると、Claude Code が自動的にスキル候補として認識する。

## ライセンス

個人用途のワークフロー記録。利用は自己責任で。
