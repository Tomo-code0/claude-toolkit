# statusline

Claude Codeのターミナル下部に、現在のモデル・コンテキスト使用率・レート制限・作業フォルダ・ログインアカウントをリアルタイム表示するステータスライン。

```
  Sonnet 5  ctx ○ 10%  5h(14:40) ○ 1%  7d(4/29) ○ 12%  my-project  work
```

| 項目 | 内容 |
|---|---|
| `Sonnet 5` | 現在使用中のモデル名 |
| `ctx ○ 10%` | コンテキストウィンドウの使用率 |
| `5h(14:40) ○ 1%` | 5時間レート制限の使用率（リセット時刻） |
| `7d(4/29) ○ 12%` | 7日間レート制限の使用率（リセット日） |
| `my-project` | 現在の作業フォルダ名（basename） |
| `work` | 現在のClaudeログインアカウント（`~/.claude/.current-account` 等から取得したメールをラベル変換） |

インジケーター（○◔◑◕●）は使用率に応じて変化し、色も緑→黄→赤のグラデーションで変わる。

## セットアップ

Python標準ライブラリのみ使用（追加インストール不要）。日付フォーマット・キャッシュ更新方式はスクリプト内で自動的にOS判定するため、Mac/Windowsとも同じファイルでよい。

**Mac / Linux：**

```bash
ln -sf <このディレクトリ>/statusline.py ~/.claude/statusline.py
chmod +x ~/.claude/statusline.py
```

**Windows（PowerShell、Windows Terminal推奨）：**

```powershell
Copy-Item "<このディレクトリ>\statusline.py" "$env:USERPROFILE\.claude\statusline.py"
```

`~/.claude/settings.json`（Windowsは `%USERPROFILE%\.claude\settings.json`）のトップレベルに `statusLine` キーを追加する（既存のキーは保持）：

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 ~/.claude/statusline.py"
  }
}
```

Windowsで `python3` コマンドがない場合は `"command": "python ~/.claude/statusline.py"` にする。

## アカウント表示のラベル設定

任意設定。

`~/.claude/.account-labels.json` にメール→表示ラベルのマッピングを定義すると、フルアドレスの代わりに短いラベルが表示される：

```json
{
  "example@work-domain.example.com": "work",
  "example@gmail.com": "personal"
}
```

マッピングにないメールは `@` 前の部分をそのまま表示する。

## agy（Antigravity CLI）での使用

`agy_statusline.py` を agy の status line に指定すると、同じ見た目で出る（agy 1.5.20 で確認）。agy の状態の JSON を Claude Code の形に読み替えて `statusline.py` に渡すだけで、見た目は `statusline.py` が持つ。

```
  Gemini 4 Hydrogen high  ctx ○ 3%  7d(12/8) ◔ 26%  my-project  work
```

- agy は残りの割合（`remaining_fraction`）を渡すので、使った割合に直して出す。週の枠は `7d`、5時間の枠があれば `5h` に出る
- アカウント欄は agy のログイン中のメールを、上のラベル設定で変換する
- `~/.gemini/antigravity-cli/settings.json` のトップレベルに次を足す。パスは置いた場所の絶対パスにする（`~` が展開されるかは確かめていない）

```json
"statusLine": {
  "type": "command",
  "command": "python3 /Users/<you>/.gemini/antigravity-cli/statusline.py"
}
```

## Codex CLI での使用

`codex_statusline.py` を Codex の status line の provider にすると、同じ見た目で出る（Codex 0.172.0 で確認）。Codex は status line を MCP の stdio サーバーから受け取る（実験機能）。このスクリプトは Codex の状態を Claude Code の形に読み替えて `statusline.py` に渡し、返った色付きの文字を Codex の UI tree に直す。

- 5時間・週の枠は Codex のアカウントの使用率、アカウント欄は `~/.codex/auth.json` のログイン中のメールを上のラベル設定で変換する
- `ctx` は Codex が文脈の使用率を渡したときだけ出る（起動直後は出ない）
- `~/.codex/config.toml` に次を足す（パスは置いた場所の絶対パス）。Codex を起動し直すと出る

```toml
[features]
tui_extensions_statusline = true

[tui]
status_line_provider = { server = "statusline", tool = "statusline" }

[mcp_servers.statusline]
command = "python3"
args = ["-u", "/Users/<you>/.../tools/statusline/codex_statusline.py"]
```

## 動作しない場合のチェックリスト

- `~/.claude/statusline.py` が存在するか（Mac/Linuxは実行権限も）：`ls -la ~/.claude/statusline.py`
- Python 3 が使えるか：`python3 --version`（Windowsは `python --version` または `py --version`）
- `settings.json` が正しい JSON か：`python3 -m json.tool ~/.claude/settings.json`
- ターミナルがステータスライン表示に対応しているか（Mac: iTerm2推奨。Windows: Windows Terminal必須、cmd.exeは非対応）
- 記号が文字化けする場合、ターミナルのフォント設定でNerd Fontまたは等幅フォントを使用する
