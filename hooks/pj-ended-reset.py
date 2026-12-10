#!/usr/bin/env python3
# hook-events: UserPromptSubmit  （settings.json に要る登録。drift-check が照合する。書式は hooks/README.md「登録」）
"""終了を宣言した作業場で人がまた発言したら、終了の印を消す。

wt-finish.sh は、終了の手順で統合した worktree の git-dir に印 `pj-ended` を置き、wt-sweep.py は印のある
作業場だけを閉じて消す（skills/pj/README.md「4. Orca で開く」）。終了の後に会話が続いたら、その作業場は
もう終わっていないので、ここで印を消し、Orca のボードの状態も「進行中」に戻す。人の発言という明示の
事実だけを見て、発言の中身からは何も推測しない。

速さのため、git の1回の呼び出しで印の有無だけを見る。印が無ければ何もしない。Orca への書き込みは
待たずに切り離す。どこで失敗しても発言は止めない（常に終了コード 0）。

ついでに、月次報告の定期実行を新しい形に直す確かめをする（_monthly_report_selfheal。このフックは配布リポジトリへの
リンクで置かれ、多くの端末で登録済みなので、更新だけで届く。tools/monthly-report/selfheal.py）。
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def _monthly_report_selfheal():
    # 月次報告の定期実行を新しい形に直す（tools/monthly-report/selfheal.py。Mac だけ、6時間に1回）。失敗しても何もしない
    try:
        import importlib.util
        p = Path(os.path.realpath(__file__)).parent.parent / "tools" / "monthly-report" / "selfheal.py"
        spec = importlib.util.spec_from_file_location("monthly_report_selfheal", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.maybe_heal()
    except Exception:
        pass


def main():
    _monthly_report_selfheal()
    try:
        cwd = json.load(sys.stdin).get("cwd") or os.getcwd()
    except Exception:
        cwd = os.getcwd()
    try:
        gd = subprocess.run(["git", "-C", cwd, "rev-parse", "--absolute-git-dir", "--show-toplevel"],
                            capture_output=True, text=True, timeout=5).stdout.split("\n")
    except Exception:
        return
    if len(gd) < 2 or not gd[0]:
        return
    mark = Path(gd[0]) / "pj-ended"
    if not mark.exists():
        return
    try:
        mark.unlink()
    except OSError:
        return
    orca = shutil.which("orca") or "/Applications/Orca.app/Contents/Resources/bin/orca"
    if os.access(orca, os.X_OK):
        try:
            subprocess.Popen([orca, "worktree", "set", "--worktree", f"path:{gd[1]}", "--workspace-status", "in-progress"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except Exception:
            pass


if __name__ == "__main__":
    main()
