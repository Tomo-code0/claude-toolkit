#!/usr/bin/env bash
# wt-cleanup-later.sh — wt-finish.sh が裏で起動する、遅らせた片付け。
#
#   bash wt-cleanup-later.sh <worktree> <本体> <ブランチ> <既定ブランチ> [<待つ pid>...]
#
# 使う場面は2つ。
# - Orca の作業場（~/orca/workspaces/ の下。Mac・Windows とも）：git でフォルダを消しても Orca の
#   Navigator の項目は残る（中身の空のフォルダが一覧に残った）。Orca に消させるには、その作業場の
#   端末を閉じてから orca worktree rm を呼ぶ。ただ、wt-finish.sh を呼んだ claude はその端末の中に居るので、
#   その場で閉じると自分も止まる。そこで、セッションが終わるのを待ってから、端末の外のこのプロセスで消す
# - Windows の pj の worktree（.claude/worktrees/ の下）：動いているプロセスの作業フォルダは消せないので、
#   worktree の中の claude（<待つ pid>）が終わってから git で消す
#
# セッションの終わりは2通りで見る。<待つ pid> の claude がすべて終わったとき（Windows）か、Orca が
# その作業場のエージェントをすべて「done／idle」と報告したまま QUIET_SECS 続いたとき。Orca ではセッションを
# 終えても端末のタブは開いたままで claude が終わらないので、後者が無いと片付けが始まらない（2026-12-06、
# wt-cleanup.log の「24時間待っても claude が終わらない」）。QUIET_SECS は、最後の返答を読む間を残すため。
#
# 待っている間にその worktree で作業が続いた場合に備え、消す直前にもう一度確かめる。未コミットの
# 変更か、origin/<既定ブランチ> に無いコミットがあれば、何も消さずに終わる（統合されていない作業を
# 落とさない）。
#
# 記録は ~/.cache/pj/wt-cleanup.log に1行ずつ足す。待つのは最長24時間。
set -uo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/pj-platform.sh"

QUIET_SECS="${PJ_WT_QUIET_SECS:-120}"   # 試すときだけ環境変数で縮める

wt="$(pj_posix "${1:?worktree}")" main="$(pj_posix "${2:?本体}")" branch="${3:?ブランチ}" default_branch="${4:?既定ブランチ}"
shift 4
# wt-finish.sh は worktree の中から起動するので、このプロセスも worktree を作業フォルダとして
# 受け継ぐ。そのままでは自分が掴んだフォルダを消せず、Orca の作業場は毎回「削除に失敗しました」に
# なる（2026-11-29、311C4W991 の記録で16回中16回失敗）。最初に worktree の外へ出る
cd "$HOME" || cd /
# 同じく、起動元の Orca の端末の環境変数（どの端末・タブ・作業場から呼んだか）も受け継ぐ。orca worktree rm は
# 呼び出し元の端末が消す作業場に属していると、自分を止めることになるとして何も消さずに断る
# （caller_terminal_in_target_workspace）。claude が終わっても Orca の端末のシェルは残るので、毎回断られ、
# 作業場が Navigator に残った（2026-12-06、wt-cleanup.log の「消せなかった（5回）」の原因。Orca 1.4.291 の
# out/cli/workspaces/worktree-removal-caller-terminal-refusal.js で確認）。この片付けはどの端末の命令でもないので、
# 呼び出し元を示す変数を外す。Orca への接続に使う変数（ORCA_USER_DATA_PATH・ORCA_RUNTIME_SOURCE_* 等）は残す
unset ORCA_TERMINAL_HANDLE ORCA_PANE_KEY ORCA_TAB_ID ORCA_WORKTREE_ID ORCA_WORKSPACE_ID \
      ORCA_AGENT_PANE ORCA_AGENT_LAUNCH ORCA_AGENT_LAUNCH_TOKEN ORCA_AGENT_SESSION_ID
log="$HOME/.cache/pj/wt-cleanup.log"
mkdir -p "$(dirname "$log")"
note() { printf '%s %s %s\n' "$(date '+%F %T')" "${wt/#$HOME/~}" "$*" >> "$log"; }

alive() {  # 渡した pid のうち、まだ動いているものがあれば 0
  local p list
  if (( PJ_WIN )); then
    list="$(tasklist.exe //FO CSV //NH 2>/dev/null | cut -d, -f2 | tr -cd '0-9\n')"
    for p in "$@"; do grep -qx "$p" <<< "$list" && return 0; done
  else
    for p in "$@"; do kill -0 "$p" 2>/dev/null && return 0; done
  fi
  return 1
}

# Orca の作業場で、Orca が動いていれば Orca に消させる
orca="" wt_sel="path:$(pj_win "$wt")"
if [[ "$wt" == "$HOME/orca/workspaces/"* ]] && orca="$(pj_find_orca)" && [[ -n "$orca" ]] \
   && "$orca" status --json 2>/dev/null | grep -q '"reachable": true'; then
  :
else
  orca=""
fi

# Orca から見たその作業場の状態を1語で出す：gone（Orca に無い）／none（エージェントが居ない）／
# quiet（エージェントがすべて done・idle）／busy（それ以外。作業中・許可待ち・質問への回答待ち）／error（Orca に聞けない）
orca_state() {
  "$orca" worktree ps --json 2>/dev/null | python3 -c '
import json, sys
def norm(p): return p.replace("\\", "/").rstrip("/").lower()
try:
    d = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    ws = d["result"]["worktrees"]
except Exception:
    print("error"); sys.exit()
me = [w for w in ws if norm(w.get("path") or "") == norm(sys.argv[1])]
if not me:
    print("gone"); sys.exit()
states = [a.get("state") for a in me[0].get("agents") or []]
print("none" if not states else "quiet" if all(s in ("done", "idle") for s in states) else "busy")
' "$(pj_win "$wt")"
}

deadline=$(( $(date +%s) + 86400 ))
quiet_since=0
while :; do
  now=$(date +%s)
  (( now < deadline )) || { note "24時間待ってもセッションが終わらないので片付けない"; exit 0; }
  if (( $# )) && ! alive "$@"; then
    sleep 3   # 終わった claude の後始末（記録の書き出し）を待つ
    break
  fi
  if [[ -n "$orca" ]]; then
    st="$(orca_state)"
    # エージェントが居ないと報告されても、待つ claude が動いていれば Orca が見失っただけかもしれない。
    # 作業中のセッションの端末を閉じないよう、その claude が終わるのを待つ
    [[ "$st" == none ]] && (( $# )) && st=busy
    case "$st" in
      gone) break ;;
      quiet|none)
        (( quiet_since )) || quiet_since=$now
        (( now - quiet_since >= QUIET_SECS )) && break ;;
      *) quiet_since=0 ;;
    esac
  elif ! (( $# )); then
    break
  fi
  sleep 5
done

[[ -d "$wt" ]] || { note "既に無い"; exit 0; }
if [[ -n "$(git -C "$wt" status --porcelain 2>/dev/null)" ]]; then
  note "未コミットの変更があるので片付けない"; exit 0
fi
git -C "$main" fetch --quiet origin "$default_branch" 2>/dev/null || true
if [[ -n "$(git -C "$wt" log --oneline "origin/$default_branch..HEAD" 2>/dev/null)" ]]; then
  note "origin/$default_branch に無いコミットがあるので片付けない"; exit 0
fi

if [[ -n "$orca" && "$(orca_state)" != "gone" ]]; then
  # 端末を閉じてから消す（端末が残っていると orca worktree rm は止まったことを確かめられず断る）。
  # --force は使わない（未コミットのファイルを黙って捨て、端末が止まったことの確かめも飛ばすため）
  "$orca" terminal close --worktree "$wt_sel" --all --json >/dev/null 2>&1 || true
  sleep 5
  # Windows では、止めたプロセスがフォルダを手放すまでに間があり、その間は「open in another program」で
  # 失敗する（中のファイルの一部が消えて残る）。そのときだけ10秒おいてやり直す
  ok=0 err=""
  for t in 1 2 3 4 5 6; do
    out="$("$orca" worktree rm --worktree "$wt_sel" --json 2>&1)"
    if grep -q '"removed": *true' <<< "$out"; then
      ok=1; break
    fi
    # 断られた理由を記録に残す（理由が見えないと、次に同じ失敗が続いても原因を辿れない）
    err="$(grep -m1 -o '"code": *"[^"]*"' <<< "$out" | sed 's/.*"\([^"]*\)"$/\1/')"
    grep -q 'open in another program' <<< "$out" || break
    sleep 10
  done
  (( ok )) || { note "Orca が作業場を消せなかった（${t}回。最後の理由: ${err:-不明}）"; exit 0; }
  note "Orca の作業場を消した"
else
  git -C "$main" worktree remove "$wt" >/dev/null 2>&1 || { note "git worktree remove が失敗した"; exit 0; }
  note "worktree を消した"
fi
git -C "$main" worktree prune 2>/dev/null || true

if git -C "$main" show-ref --verify --quiet "refs/heads/$branch"; then
  if [[ -z "$(git -C "$main" log --oneline "origin/$default_branch..$branch" 2>/dev/null)" ]]; then
    git -C "$main" branch -D "$branch" >/dev/null 2>&1 && note "ブランチ $branch を消した"
  else
    note "ブランチ $branch は origin/$default_branch に未統合のコミットを持つので残した"
  fi
fi
