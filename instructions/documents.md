## 文書の変換・出力

- markdown → docx／PDF は **`markdown-export` スキル経由**。pandoc を直接呼ばない
- md の印刷は PDF 化してから渡す（生 md を渡さない）
- 「HTMLにまとめて」と言われた資料は Artifact にせず、doctype から書いた単体の HTML を案件フォルダ（論文なら `papers/`）に置いてコミットし、`open` で開く。A4の `@page` を付け、枚数の指定があれば Chrome の PDF 出力で確かめる（Artifact が写しである理由は `slide-storage.md`）
- **相手が編集する可能性がある添付は docx で渡し、PDF にしない**（事務方・共同編集者へ回す起案文書・仕様書・証明書・契約書案など）。読ませるだけなら PDF でよい。元が Google Docs なら Drive API の docx エクスポートで体裁ごと渡す
- **CSV は BOM 付き UTF-8 で書き出す**（既定）。BOM 無しは Excel・Numbers が Shift-JIS と読んで化ける（`file -I` では気づけない）。BOM が邪魔なプログラム用の中間ファイルだけ例外。**メールに添付する CSV は例外なく BOM 付き**にし、他のツールが書き出したものも BOM 付きの写しに変えて添付する
- md の Google Docs 化は **`markdown-to-gdocs` スキルの3段パイプライン**。**docx の Drive への直アップロード（`files.create`/`files.update` media）は体裁が崩れるので禁止**。内容を変えたら3段を再実行して新Docを作り、旧Docは Drive API でゴミ箱へ

## 会話の記録・保存

まとまった知見・決定・手順が出たら `.md` 保存を提案してよい。

- 置き場はプロジェクト固有ならそのプロジェクトの `docs/`、環境・設定の知見なら自分の環境設定ドキュメント（無ければ作る）。ファイル名は英語ケバブケース（例 `mcp-setup-guide.md`）
- 外部資料（Google Doc等）を読んだら内容を該当プロジェクトの**永続 md に保存**する。memory は索引に過ぎず、全文を残さない

## 会議録音の成果物を git に入れる範囲

`transcribe-meeting` の成果物のうち **git 管理するのは summary だけ**。transcript（逐語）・verbatim（ケバ取り）・`*_usage.json`・音声・チャンクは `attachments/<日付>/` 等に留め、プロジェクトの `.gitignore` で除外する（例 `*_transcript.txt`・`*_transcript.txt.bak`・`*_verbatim.txt`・`*_usage.json`・`*.m4a.txt`）。逐語には人物の状態・評価の生の発言（健康・メンタル・力量評価など）が残り、一度コミットすると private リポジトリでも履歴の書き換えと force push なしに消せないため（summary は要約で表現が整理される）。この規約より前にコミットされた逐語ファイルを見つけたら、`git rm --cached` で追跡から外すことを提案する（過去のコミットには残る旨も伝える）。
