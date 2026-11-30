# 作業ログ 2026-11-30（worktree claude-toolkit-1130-070451）

この worktree で、秘書の仕組み（skills/assistant）の today.md に「今日の見立て」と答え合わせの仕組みを足し、別の端末で今日の today.md を開く入口を作った。

## 概要

- today.md の構成を、今日の見立て → 受信トレイ → 下書き → やること → 2分で済むこと にした。メール由来の項目は自分の節だけに置き、やることに重ねない
- collect.mjs が受信トレイ・下書き（宛先のあるものだけ）・予約送信の状態を付ける
- 見立ては最大7件で理由の種類を付け、predictions/YYYY-MM-DD.md に記録。翌朝の init が実績と照らして的中率を CSV に積み、月次の理由別の的中率で重みを調整する
- 作業用文書の当日欄の Plan: ブロックを読み、今日着手する節と答え合わせの正解データに使う
- open-today.mjs：インスタンスを fast-forward で最新にしてから today.md を開く。更新できないときは止まる

## 決定事項

- 朝のざっくりした予定は Kyo 文書の当日欄に Plan: として書く。タグは付けない（齋藤の承認）
- 答え合わせには1日の最後の Plan: を使う
- 受信トレイ・下書きの上限は既定 10（齋藤の回答は未了。todayLayout で変更可）

## 作成・更新したファイル（skills/assistant/）

- scripts: collect.mjs・check-today.mjs・today-refs.mjs・evidence.mjs・close-items.mjs・doc-done.mjs・deadline-tasks.mjs・dispatch.mjs・linkify-today.mjs・headless.mjs・session-start.mjs・lib/instance.mjs
- 新規: scripts/predictions.mjs・scripts/open-today.mjs・scripts/lib/forecast.mjs・scripts/lib/csv.mjs
- docs/design.md・docs/daily-and-update.md・README.md

## 次回アクション

- planner 側で features.forecast と features.mailSections を有効にし、見立ての書式と下書き項目のリンクを直す（planner の未コミット変更は別セッションのもの）
- overview.md に見立ての重みの節を足す
- musashi2 の開き方を open-today.mjs に差し替える
- 他の持ち主の台帳に「この機能を使うか」の行を置く（README 6章）
- 週1問の質問の仕組みは設計のみ。実装は後
