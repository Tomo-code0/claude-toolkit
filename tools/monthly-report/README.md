# AI活用の月次報告

作成日：2026-11-13
改訂日：2026-12-08

## 1. 何をするか

メンバーの各端末で、前月の Claude Code の使い方を Claude が自動でまとめ、組織の Box の `<月次報告のフォルダ>/<YYYY-MM>/<氏名>.md` に置く。報告は組織の業務メンバー全員が読む前提で書かせ、人事評価には使わない。メンバーの手作業は、初回に氏名を入れることと、Box にログインすることだけ。

どの組織で使うかは、組織の配布リポジトリが持つ設定（profile）で決める。道具はこのフォルダの1つだけで、組織ごとに写さない。

## 2. 組織の設定

`profile.example.json` を写して組織の配布リポジトリに置く。項目は次のとおり。

- `id`：英小文字の識別子。各自の設定と報告を `~/.config/<id>/` に置き、定期実行の名前（Mac の launchd は `jp.<id>.monthly-report`）にも使う
- `org`・`orgFull`：組織の略称と正式名。報告の指示に差し込み、載せる範囲（その組織の業務だけ）の判定にも使う。Windows のタスク名は「`<org>` AI活用 月次報告」
- `reader`：報告をまとめて読む人の役職（例：センター長）
- `boxAccount`：box（`tools/box`）のアカウント名。メンバーが `box login <boxAccount>` でログインする名前
- `boxFolder`・`boxPath`：月次報告を置く Box のフォルダの ID と、表示用のパス。メンバー全員に編集者の権限が要る
- `firstMonth`：定期実行で作る最初の月（`YYYY-MM`）。これより前の月は `--month` で指定したときだけ作る
- `githubIssue`（任意）：`{ "repo": "owner/name", "assignee": "login", "labels": ["..."] }`。書くと、端末の分の報告を作るたびに、その全文を GitHub の Issue にして知らせる。環境を整える人が Box を読めなくても、報告の「Harness の問題」がすぐ届くようにするため。メンバーの端末の `gh` がそのリポジトリに Issue を作れること。送れなかった月は次の実行でやり直し、`--no-issue` で止める
- `installLabel`（任意）：組織のインストーラが claude-toolkit の `install.py` に渡す `--label`（例：`crpc-tools`）。端末の環境の点検（4.2）で、配布リポジトリを入れたかを判定するのに使い、点検の結果の項目名にもなる（`<installLabel>導入`）。省くとその項目は「未確認」
- `envBoxFolder`（任意）：端末の環境の点検の結果を置く Box のフォルダの ID。月次報告のフォルダとは別にし、メンバーにはアップローダー（置けるが見えない）の権限だけを付ける。省くと Box には置かず、手元に書くだけにする
- `setupHint`：設定が無いときに出す案内（例：インストーラをもう一度実行してください）。省くと register.py の実行を案内する

## 3. 入れ方

前提は Claude Code・Node.js・Python と、box へのログイン（`box login <boxAccount>`。手順は `tools/box/README.md`）。組織のインストーラから、または単独で次を実行する。途中で「月次報告に使う氏名」を聞かれたら、漢字で空白なしに入れる（2回目以降は聞かれない）。

```
python <claude-toolkit>/tools/monthly-report/register.py --profile <組織の設定.json>
```

画面で入力できないとき（Claude から実行するときなど）は `--name <氏名>` を付ける。これで毎日 10:00 の定期実行が登録される（Windows はタスク スケジューラ、Mac は launchd）。外すときは同じコマンドに `--off` を付ける。Box にログインしていなくても報告は手元に作り、ログインした後の実行でまとめて置く。

## 4. 動き

- 定期実行は毎日動き、前月の報告がまだ無ければ作る。同じ月は1回しか作らない。月初めに端末が起動していなかったときも、次に動いたときに作る
- 作り方：`collect.mjs` が `~/.claude/projects` の記録から、前月のプロジェクト（作業フォルダの名前）ごとの時間と依頼の数と、依頼の文の抜粋を集める。それを `prompt.md` の指示と一緒に、ツールを使えない `claude -p` に渡して報告を書かせる。抜粋は書き終えたら消す
- 載せる範囲と書き方の決まりは `prompt.md` が正本
- 手で動かすときは Claude Code で `/monthly-claude-report`（`--status` で状態を見る。スキルは `skills/monthly-claude-report`）
- 各自の設定は `~/.config/<id>/monthly-report.json`、報告と記録（`run.log`）は `~/.config/<id>/monthly-report/`
- 報告を作る処理そのものはセッションの記録を残さない（`--no-session-persistence`）ので、翌月の報告に数えられない

### 4.1. 複数の端末を使う人

- 各端末は自分の分を `<月次報告のフォルダ>/<YYYY-MM>/devices/<氏名>_<端末名>.md` に置く。端末名はその PC のホスト名
- どれかの端末が動いたとき、`devices/` にある同じ氏名の分をすべて読み、`claude -p` で1つにまとめて `<YYYY-MM>/<氏名>.md` に置く。まとめ方の指示は `merge-prompt.md`。端末が1台なら、その分がそのまま `<氏名>.md` になる
- 使った日数は端末間の重なりを除いて数える。そのため端末の分の末尾に、載せたプロジェクトだけの集計（日はその月の何日目かのビット、セッション・時間・依頼の数）を HTML のコメントで付けている。依頼の文と日付の一覧は付けない
- `<氏名>.md` の Box の説明欄に、まとめた端末の分の指紋を書く。端末の分が増えたり作り直されたりして指紋が変わったときだけ、まとめ直す。前月の分は毎日確かめるので、後から動いた端末の分も数日のうちに入る。報告を手で直すなら、端末の分がそろってから直す（後から別の端末の分が置かれると、まとめ直しで上書きされる）
- 試験には環境変数 `MONTHLY_REPORT_HOME`（設定と状態の置き場）・`MONTHLY_REPORT_HOST`（端末名）・`MONTHLY_REPORT_BOX_PARENT`（置き先のフォルダ）を使う

### 4.2. 端末の環境の点検

組織の一覧（メンバーごとの環境の表）を人が聞いて回らずに埋めるため、各端末の環境を月に1回点検して JSON に書き出す。

- 定期実行が前月の報告を作って置いた後に、その月の点検がまだなら `envcheck.mjs` で点検する。手元の `~/.config/<id>/monthly-report/env/<氏名>_<端末名>.json` に書き、profile に `envBoxFolder` があれば、そのフォルダへ `<氏名>_<端末名>_<YYYYMMDD-HHMM>.json` として置く。アップローダーは同じ名前に上書きできないので毎回別の名前にし、集める側が氏名と端末名ごとに最も新しいものを読む。置けなかった月は次の実行でやり直し、`--env` で点検をやり直す
- 点検は読み取りだけで、設定の変更・インストール・削除・ネットワークへの接続をしない。書き出すのは氏名・端末名・点検の時刻と、項目ごとの値と判定の手がかりの種類だけで、ファイルや会話の中身、認証情報、トークン、パス、MCP サーバーの名前は入れない
- 単独で `node envcheck.mjs --profile <組織の設定.json>` と動かすと、標準出力に出す
- 手がかりで確かに決められない項目は「未確認」にし、推測で埋めない。項目と判定の手がかりは次のとおり（細かい条件は `envcheck.mjs` の各関数の上が正本）
  - OS：Mac／Windows。端末は自分の OS だけを出し、複数の端末を1行にまとめるのは集める側
  - 主な入口：前月のセッションの記録の `entrypoint` を人の依頼の数で数え、`cli`（端末・Orca）と `claude-vscode` の多いほう。どちらも無く自動実行などだけなら「Claude Code（種別未確認）」、記録が無ければ「未確認」。Cowork と claude.ai の画面は端末の記録に残らないので出さない
  - ClaudeCode導入：月次報告の設定・PATH・`~/.local/bin` の claude、VS Code の拡張のどれかがあれば「済」、どれも無く `~/.claude` も無ければ「未」
  - `<installLabel>`導入：`~/.claude/.wired-by`（claude-toolkit の install.py が書く配線元）の label が `installLabel` と同じなら「済」、記録が無ければ「未」、別の配線元なら「未確認」
  - Orca導入：Orca.app（Mac）・`%LOCALAPPDATA%\Programs\orca`（Windows）・PATH の orca のどれかがあれば「済」
  - Google接続：Claude Code に登録した MCP サーバーに Google 系があれば「自前MCP」、`~/.claude.json` の `claudeAiMcpEverConnected`（claude.ai のコネクタを Claude Code で使った記録）に Google 系があれば「組織コネクタ」、どちらも無ければ「無」。コネクタは使った記録で、今つながっているかは確かめない
  - Box接続：`~/.config/box` にアカウントの設定があれば「box（claude-toolkit）」、PATH の box が npm の `@box/cli` を指すか `~/.box` があれば「旧Box CLI」、`claudeAiMcpEverConnected` に claude.ai Box があれば「組織コネクタ」。複数あればこの順で先のものを値にし、手がかりにはすべて書く
  - 月次報告_直近提出月：この端末が自分の分を Box に置いた最も新しい月（`YYYY/MM`）。無ければ空
- 点検だけをやり直すときは `run.mjs --env-only`（報告を作らず、報告を Box に置かない）

### 4.3. 点検の結果を一覧へ書く

`collect-env.mjs` を1か所（`envBoxFolder` を読める人の端末）で動かす。メンバーの端末では動かさない。

- Box の `envBoxFolder` から、氏名と端末名ごとに最も新しい点検を読み、氏名ごとにまとめる。OS は端末の OS を合わせ（`Mac・Windows`）、導入の列はどれかの端末で「済」なら済、接続の列は経路の順位の高いもの、直近提出月は最も新しい月にする。細かい規則は `collect-env.mjs` の「2.」が正本
- 一覧の行は、見出しの `nameColumn`（氏名）の値で突き合わせる。書くのは `columns` の列だけで、値が null か「未確認」ならシートの値を上書きしない。シートに無い氏名は書かずに知らせる
- 既定は差を出すだけで書かない。`--write` で差のあるセルを書き、読み戻して一致を確かめる。`--only <氏名>` でその行だけを扱う
- profile の `envSheet`：`spreadsheetId`・`tab`・`nameColumn`・`columns`（書く列の見出し）・`credential`（トークンのファイル名）
- Google の認証は assistant（`skills/assistant`）と同じ仕組みを使う。`~/.config/gdrive-mcp/credentials.json` に OAuth のクライアント（Desktop 型。作り方は `skills/assistant/README.md`「3.2. 資格情報」）を置き、`node skills/assistant/scripts/auth-google.mjs <credential> spreadsheets --hint <アドレス>` でトークンを取る。そのアカウントに一覧の編集権限が要る
