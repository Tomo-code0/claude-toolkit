# 作業ログ 2026-12-04（claude-toolkit-1204-042812）

作成日：2026-12-04
改訂日：2026-12-04

この worktree では、assistant の無人の入口（headless.mjs）で、サブエージェントの Bash が一時ファイルからの入力のリダイレクトを拒まれ、init が止まる問題を直した。

## 概要

- 12/4 03:00 の tesla の無人 init が、12/3 の Done（doc-done.mjs）を書けずに止まり、Log への移送（doc-log.mjs）も流れなかった
- 原因：`--permission-mode dontAsk` のもとで、サブエージェントの Bash が作業ディレクトリ（`--add-dir`）の外のファイルを `< file` で読むと拒まれる。本体のエージェントでは通る
- 対処：`claudeArgs()` の `--add-dir` に一時置き場（`os.tmpdir()`、Mac・Linux は `/tmp`・`/private/tmp`）を足した（c832b38）。理由は `claudeArgs()` の直前のコメントと `skills/assistant/docs/daily-and-update.md`「7.4. 道具の境界」に1行ずつ書いた

## 決定事項

- doc-done に `--file` を足す案、手順書で置き場を data/ に指定する案は採らない。モデルが選ぶ置き場に依存し、12/3 に data/ で通っても 12/4 に /tmp へ戻ったため

## 確かめたこと

- 入口と同じ引数（試運転の出力から組んだもの、モデルは haiku）で、Sonnet のサブエージェントに Write で /tmp へ書かせ、`doc-done.mjs --heading "2026/12/3 Thu" < /tmp/…`（dry-run）を流させた
- 修正前：`permission_denials` に Bash が記録された。修正後：空で、Bash が実行された（入力の1行目が `Done@` でないため doc-done の形式検査で終了コード1。権限とは無関係）
- tesla の `~/Projects/claude-toolkit` を pull し、planner の試運転で `--add-dir` に `/var/folders/…/T /tmp /private/tmp` が付くことを確かめた

## 作成・更新したファイル

- `skills/assistant/scripts/headless.mjs`
- `skills/assistant/docs/daily-and-update.md`

## 次回アクション

- 12/5 03:00 の無人 init が最後まで通ったかを `~/.local/state/morning-claude/morning-claude.log` で見る
