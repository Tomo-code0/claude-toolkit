#!/usr/bin/env python3
"""agy（Antigravity CLI）の status line を、Claude Code の statusline.py と同じ見た目で出す。

agy が statusLine の command に渡す JSON（1.5.20 で実測）を Claude Code の形に読み替え、
同じフォルダの statusline.py に渡す。見た目の正本は statusline.py の1つだけにする。

    Gemini 4 Hydrogen high  ctx ○ 3%  7d(12/8) ◔ 26%  my-project  work

読み替え：
- model.display_name の「 (High)」を落とし、model.effort を effort.level へ
- context_window はそのまま（agy にも used_percentage がある）
- quota.<枠>.remaining_fraction（残りの割合）→ rate_limits の used_percentage（使った割合）。
  名前に weekly を含む枠を seven_day、5h・five_hour を含む枠を five_hour へ。
  同じ種類の枠が複数あるときは、名前が今のモデルの系統（gemini など）で始まるものを採る
- email → account_email（statusline.py はこれがあれば Claude のログインの代わりに使う。無ければ "-"）
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime

STATUSLINE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "statusline.py")


def epoch(iso):
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def pick_bucket(quota, kinds, family):
    found = [(name, q) for name, q in quota.items() if any(k in name.lower() for k in kinds)]
    found.sort(key=lambda nq: not nq[0].lower().startswith(family))
    return found[0][1] if found else None


def convert(data):
    model = data.get("model") or {}
    name = re.sub(r"\s*\([^)]*\)$", "", model.get("display_name") or "agy")
    family = name.split(" ")[0].lower()
    out = {
        "model": {"display_name": name},
        "workspace": data.get("workspace") or {},
        "cwd": data.get("cwd"),
    }
    if model.get("effort"):
        out["effort"] = {"level": model["effort"]}
    ctx = data.get("context_window") or {}
    if ctx.get("context_window_size"):
        out["context_window"] = {"used_percentage": ctx.get("used_percentage", 0)}
    quota = data.get("quota") or {}
    rate = {}
    for key, kinds in (("five_hour", ("5h", "five_hour")), ("seven_day", ("weekly",))):
        q = pick_bucket(quota, kinds, family)
        if q and q.get("remaining_fraction") is not None:
            rate[key] = {
                "used_percentage": (1 - q["remaining_fraction"]) * 100,
                "resets_at": epoch(q.get("reset_time") or ""),
            }
    if rate:
        out["rate_limits"] = rate
    # 無いときも "-" を渡す。渡さないと statusline.py が Claude のログインを表示してしまう
    out["account_email"] = data.get("email") or "-"
    return out


def main():
    # Windows はパイプへの出力が cp932 になり、印（◔◑◕）で落ちる。statusline.py と同じく UTF-8 に寄せる
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError, OSError):
        pass
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except ValueError:
        return
    r = subprocess.run([sys.executable, STATUSLINE], input=json.dumps(convert(data)),
                       capture_output=True, text=True, encoding="utf-8")
    sys.stdout.write(r.stdout)


if __name__ == "__main__":
    main()
