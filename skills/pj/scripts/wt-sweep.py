#!/usr/bin/env python3
"""wt-sweep.py — 終了を宣言して統合した Orca の作業場を閉じて消す。

    python3 wt-sweep.py [--exclude <作業場のパス>] [--dry-run]

対象は、終了の手順の wt-finish.sh が印（その worktree の git-dir の中の `pj-ended`）を付けた作業場だけ。
印は「齋藤が終了を宣言し、統合が済み、その後に齋藤の発言が無い」ことを表す。終了の後に齋藤が何か
打てば、UserPromptSubmit のフック（hooks/pj-ended-reset.py）が印を消すので、続いている会話は対象にならない。
時間や待機の検出を閉じる合図にはしない（2026-12-08、待機の検出で閉じる片付けが、続いていた会話の作業場まで
閉じた）。次の確かめは、印のある作業場を誤って消さないための歯止めとしてだけ使う。

- 最後の動きから GRACE_MIN 分たっている（最後の返答を読む間）
- Orca が報告するエージェントが、作業中・許可待ち・入力待ちでない
- 未コミットの変更が無く、origin/<既定ブランチ> に無いコミットが無い
- git 管理外の原本が無い（pj-platform.sh の pj_ignored_originals。キャッシュやビルドの出力は数えない）

閉じ方は Orca の端末を閉じてから `orca worktree rm --delete-branch`（--force は使わない。Orca が未コミット等を
確かめ直す）。今のセッションの作業場は --exclude で外す（自分の端末を閉じると、最後の返答と競合する）。
そのため、ある作業場は「次に誰かが wt-finish.sh か pj で開く」ときに閉じる。呼ぶのは wt-finish.sh の最後と
pj-orca.sh の起動時。常駐は置かない。記録は ~/.cache/pj/wt-cleanup.log。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

GRACE_MIN = float(os.environ.get("PJ_SWEEP_GRACE_MIN", "10"))  # 試すときだけ環境変数で縮める
MARK = "pj-ended"
BUSY = {"working", "blocked", "waiting"}
HERE = Path(__file__).resolve().parent
LOG = Path.home() / ".cache" / "pj" / "wt-cleanup.log"
WS_ROOT = Path.home() / "orca" / "workspaces"
# 呼んだ端末の印を外す。残すと orca worktree rm が「呼び出し元の端末が消す作業場にある」と断ることがある
DROP_ENV = ("ORCA_TERMINAL_HANDLE", "ORCA_PANE_KEY", "ORCA_TAB_ID", "ORCA_WORKTREE_ID", "ORCA_WORKSPACE_ID",
            "ORCA_AGENT_PANE", "ORCA_AGENT_LAUNCH", "ORCA_AGENT_LAUNCH_TOKEN", "ORCA_AGENT_SESSION_ID")
ENV = {k: v for k, v in os.environ.items() if k not in DROP_ENV}


def note(path, msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    home = str(Path.home())
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {str(path).replace(home, '~', 1)} {msg}\n")


def run(args, cwd=None, timeout=60):
    try:
        r = subprocess.run(args, cwd=cwd, env=ENV, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout
    except Exception:
        return 1, ""


def git(path, *args, timeout=30):
    return run(["git", "-C", str(path), *args], timeout=timeout)


def find_orca():
    c = shutil.which("orca")
    for p in (c, "/Applications/Orca.app/Contents/Resources/bin/orca",
              str(Path.home() / "Applications/Orca.app/Contents/Resources/bin/orca")):
        if p and os.access(p, os.X_OK):
            return p
    return None


def marked(path):
    rc, gd = git(path, "rev-parse", "--absolute-git-dir")
    return rc == 0 and (Path(gd.strip()) / MARK).exists()


def blocker(path, fetched):
    """消してはいけない理由を1つ返す。無ければ None。"""
    rc, st = git(path, "status", "--porcelain")
    if rc != 0:
        return "git の状態が読めない"
    if st.strip():
        return "未コミットの変更がある"
    rc, cd = git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    rc2, ref = git(path, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    default = (ref.strip() or "origin/main").removeprefix("origin/")
    key = (cd.strip(), default)
    if key not in fetched:
        git(path, "fetch", "--quiet", "origin", default, timeout=60)
        fetched.add(key)
    rc, ahead = git(path, "log", "--oneline", f"origin/{default}..HEAD")
    if rc != 0:
        return "origin との差が読めない"
    if ahead.strip():
        return f"origin/{default} に無いコミットがある"
    rc, ign = run(["bash", "-c", 'source "$1"; pj_ignored_originals "$2"', "_",
                   str(HERE / "pj-platform.sh"), str(path)])
    if ign.strip():
        return "git 管理外の原本がある（" + " ".join(ign.split()[:3]) + "）"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    orca = find_orca()
    if not orca:
        return
    rc, out = run([orca, "worktree", "ps", "--json"], timeout=30)
    try:
        ws = json.loads(out)["result"]["worktrees"]
    except Exception:
        return
    excl = {os.path.realpath(p) for p in a.exclude}
    now = time.time() * 1000
    fetched = set()
    for w in ws:
        path = w.get("path") or ""
        if (w.get("hostId") != "local" or w.get("isMainWorktree") or w.get("workspaceKind") != "git"
                or not path.startswith(str(WS_ROOT) + os.sep) or os.path.realpath(path) in excl
                or not os.path.isdir(path) or not marked(path)):
            continue
        idle_min = (now - (w.get("lastActivityAt") or now)) / 60000
        why = None
        if idle_min < GRACE_MIN:
            why = f"最後の動きから {idle_min:.0f} 分"
        elif any(x.get("state") in BUSY for x in w.get("agents") or []):
            why = "エージェントが作業中か返事待ち"
        else:
            why = blocker(path, fetched)
        if why:
            print(f"残す\t{path}\t{why}")
            continue
        if a.dry_run:
            print(f"閉じる（dry-run）\t{path}")
            continue
        sel = f"path:{path}"
        run([orca, "terminal", "close", "--worktree", sel, "--all", "--json"], timeout=60)
        time.sleep(3)
        rc, out = run([orca, "worktree", "rm", "--worktree", sel, "--delete-branch", "--json"], timeout=120)
        if '"removed": true' in out.replace('":true', '": true'):
            note(path, "終了済みの作業場を閉じて消した")
            print(f"閉じた\t{path}")
        else:
            code = ""
            try:
                code = json.loads(out).get("error", {}).get("code", "")
            except Exception:
                pass
            note(path, f"終了済みの作業場を消せなかった（{code or '理由不明'}）")
            print(f"消せなかった\t{path}\t{code}")


if __name__ == "__main__":
    main()
