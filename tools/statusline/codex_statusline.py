#!/usr/bin/env python3
"""Codex CLI の status line を、Claude Code の statusline.py と同じ見た目で出す。

Codex（0.172.0 で確認）は status line を MCP の stdio サーバー（statusline provider）から受け取る。
Codex は1秒ごとに resources/read を呼び、params._meta["com.openai/codex-statusline-state"] に
表示中のスレッドの状態を渡す。こちらは文字と色の木（UI tree）を JSON で返す。

見た目の正本は同じフォルダの statusline.py の1つだけにする。ここでは Codex の状態を
Claude Code の形に読み替えて statusline.py に渡し、返ってきた ANSI の色付きの文字を
UI tree に直すだけ。

    gpt-6.1-sol medium  ctx ○ 12%  5h(14:40) ○ 3%  7d(12/8) ◔ 30%  my-project  work

読み替え：
- thread.model.display_name・reasoning_level → model.display_name・effort.level
- thread.usage.context.used_percentage → context_window.used_percentage
- account.rate_limits の窓（used_percent・resets_at）→ rate_limits。窓の長さが6時間以下なら
  five_hour、それより長ければ seven_day。limit_id が codex の組を優先する
- thread.workspace.cwd → workspace.project_dir
- ~/.codex/auth.json の id_token の email → account_email（読めなければ "-"）

有効にするには、MCP サーバーとして登録し（`codex mcp add statusline -- python3 -u <このファイル>`）、
config.toml の [features] に tui_extensions_statusline = true、[tui] に
status_line_provider = { server = "statusline", tool = "statusline" } を置く。
"""
import base64
import json
import os
import re
import subprocess
import sys

URI = "ui://statusline/footer"
STATUSLINE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "statusline.py")
TOOL = {
    "name": "statusline",
    "title": "Claude Code 風の status line",
    "description": "Codex の画面下の status line を描く（モデルからは呼ばない）。",
    "inputSchema": {"type": "object", "properties": {}},
    "_meta": {"openai/ui": {"entrypoints": [{"type": "statusline", "resourceUri": URI}]}},
}


def account_email():
    path = os.path.join(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"), "auth.json")
    try:
        token = json.load(open(path))["tokens"]["id_token"]
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload)).get("email")
    except (OSError, KeyError, IndexError, TypeError, ValueError):
        return None


def convert(state):
    thread = state.get("thread") or {}
    model = thread.get("model") or {}
    out = {
        "model": {"display_name": model.get("display_name") or "Codex"},
        "workspace": {"project_dir": (thread.get("workspace") or {}).get("cwd", "")},
    }
    if model.get("reasoning_level"):
        out["effort"] = {"level": model["reasoning_level"]}
    ctx = ((thread.get("usage") or {}).get("context") or {}).get("used_percentage")
    if ctx is not None:
        out["context_window"] = {"used_percentage": ctx}
    limits = (state.get("account") or {}).get("rate_limits") or []
    limits = sorted(limits, key=lambda s: s.get("limit_id") != "codex")
    rate = {}
    for snap in limits:
        for win in (snap.get("primary_limit"), snap.get("secondary_limit")):
            if not win or win.get("used_percent") is None:
                continue
            minutes = win.get("window_minutes") or 0
            key = "five_hour" if minutes and minutes <= 360 else "seven_day"
            rate.setdefault(key, {"used_percentage": win["used_percent"], "resets_at": win.get("resets_at")})
    if rate:
        out["rate_limits"] = rate
    # 無いときも "-" を渡す。渡さないと statusline.py が Claude のログインを表示してしまう
    out["account_email"] = account_email() or "-"
    return out


SGR = re.compile(r"\033\[([0-9;]*)m")


def ansi_spans(text):
    """statusline.py の出力（太字・薄字・24bit 色）を (文字, props) の並びに直す。"""
    spans, bold, dim, color, pos = [], False, False, None, 0

    def emit(s):
        if not s:
            return
        props = {}
        if color:
            props["color"] = color
        elif dim:
            props["color"] = "status-metadata"
        if bold:
            props["weight"] = "bold"
        spans.append((s, props))

    for m in SGR.finditer(text):
        emit(text[pos:m.start()])
        pos = m.end()
        codes = [int(c) for c in m.group(1).split(";") if c] or [0]
        i = 0
        while i < len(codes):
            c = codes[i]
            if c == 0:
                bold, dim, color = False, False, None
            elif c == 1:
                bold = True
            elif c == 2:
                dim = True
            elif c == 38 and codes[i + 1:i + 2] == [2] and len(codes) >= i + 5:
                color = "#%02X%02X%02X" % tuple(codes[i + 2:i + 5])
                i += 4
            i += 1
    emit(text[pos:])
    return spans


def ansi_to_tree(text):
    """UI tree にする。Codex は空白だけの文字や端の空白を落とすので、区切りは row の gap で出す。

    statusline.py は項目の間を空白2つ、項目の中（モデル名と effort など）を空白1つで区切る。
    項目の並びを gap 2 の row、項目の中を gap 1 の row にする。"""
    items, tokens = [], []
    for s, props in ansi_spans(text):
        for k, part in enumerate(re.split(r"( +)", s)):
            if k % 2 == 1:  # 空白の並び
                if tokens and len(part) >= 2:
                    items.append(tokens)
                    tokens = []
                continue
            if part:
                tokens.append({"type": "text", "props": props, "children": [part]} if props else part)
    if tokens:
        items.append(tokens)
    if not items:
        return None
    rows = [t[0] if len(t) == 1 else {"type": "row", "props": {"gap": 1}, "children": t} for t in items]
    return {"type": "row", "props": {"gap": 2, "wrap": "wrap"}, "children": rows}


def render(state):
    # エラーを返すと Codex は読み取りをやめてしまうので、描けないときは空の表示で返す
    try:
        r = subprocess.run([sys.executable, STATUSLINE], input=json.dumps(convert(state)),
                           capture_output=True, text=True, encoding="utf-8", timeout=0.8)
        return ansi_to_tree(r.stdout.strip("\n"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def respond(method, params):
    if method == "initialize":
        return {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "statusline", "version": "1.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        if params.get("name") != TOOL["name"]:
            raise ValueError("Unknown tool name")
        return {"content": [{"type": "text", "text": f"The statusline resource is {URI}."}]}
    if method == "resources/list":
        return {"resources": [{"name": "footer", "uri": URI, "mimeType": "application/json"}]}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        if params.get("uri") != URI:
            raise ValueError("Unknown resource URI")
        state = (params.get("_meta") or {}).get("com.openai/codex-statusline-state") or {}
        return {"contents": [{"uri": URI, "mimeType": "application/json",
                              "text": json.dumps(render(state), ensure_ascii=False)}]}
    raise KeyError(method)


def main():
    for line in sys.stdin.buffer:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or not isinstance(request.get("method"), str):
                reply["error"] = {"code": -32600, "message": "Invalid request"}
            elif "id" not in request:
                continue
            else:
                reply["id"] = request["id"]
                reply["result"] = respond(request["method"], request.get("params") or {})
        except json.JSONDecodeError:
            reply["error"] = {"code": -32700, "message": "Parse error"}
        except KeyError:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        except (TypeError, ValueError, AttributeError):
            reply["error"] = {"code": -32602, "message": "Invalid parameters"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
