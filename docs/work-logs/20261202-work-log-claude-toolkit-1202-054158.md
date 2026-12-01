# 作業ログ 2026-12-02（dedup-rm の台帳の push）

この worktree では、dedup-rm.py が削除台帳への追記を未コミットで残し、朝の無人 init の同期を止める件を直した。

## 概要

- 原因：`scripts/dedup-rm.py` の `record()` が `DEDUP_RM_LEDGER` の台帳に追記するだけで commit・push しなかった。12/1・12/2 と、assistant の init が「手元の未コミットの変更と取り込む変更が重なる」で止まった
- 直し方：台帳が git で追跡され上流があれば、上流の最新の台帳に追記分を足した commit を一時の index で作って上流へ直接 push し、手元の台帳を HEAD の版に戻して fast-forward する（`publish_ledger()`）。手元のブランチで commit して `pull --rebase` する形は、他の未コミットの変更があると積み直せず「分岐」で init を止めるので採らなかった
- 同時追記：push を先に越されたら fetch して作り直し、3回まで試す。ai-environment には `merge=union` の `.gitattributes` が既にある
- 試験：一時の bare リポジトリと clone で、上流が先行＋手元が dirty、手元だけの commit あり、2つの clone から4回ずつ同時、追跡外の台帳、の4通りを確かめた

## 決定事項

- 台帳の commit は手元のブランチを経ずに上流へ直接作る（rebase・stash を作業コピーに残さない）
- push に失敗しても削除は止めず、追記を未コミットで残して1行で知らせる

## 作成・更新したファイル

- claude-toolkit：`scripts/dedup-rm.py`、`hooks/README.md`（「削除の台帳」の節）、6e6aa3f
- ai-environment：`docs/multi-device/unison-safe-operation.md`（7ef8218）。musashi2 の clone の未コミットの台帳380行と gemini-cost 4行を、上流へ追随した後に足し直して push（7caa705）。手元だけの wifi-autoswitch の commit も積み直して push（bf458c4）
- tesla と musashi2 の `~/Projects/claude-toolkit` を 6e6aa3f へ pull した

## 次回アクション

- なし
