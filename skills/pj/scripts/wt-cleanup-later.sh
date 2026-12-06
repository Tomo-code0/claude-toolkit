#!/usr/bin/env bash
# wt-cleanup-later.sh — Windows で wt-finish.sh が裏で起動する、遅らせた片付け。
#
#   bash wt-cleanup-later.sh <worktree> <本体> <ブランチ> <既定ブランチ> [<待つ pid>...]
#
# Windows では動いているプロセスの作業フォルダを消せない。wt-finish.sh を呼んだ claude 自身と、
# Orca の端末のシェルが worktree の中に居るので、統合と push の直後には消せない。そこで、
# worktree の中の claude（<待つ pid>）がすべて終わるのを待ってから片付ける。
#
# 待っている間にその worktree で作業が続いた場合に備え、消す直前にもう一度確かめる。未コミットの
# 変更か、origin/<既定ブランチ> に無いコミットがあれば、何も消さずに終わる（統合されていない作業を
# 落とさない）。Orca の作業場（~/orca/workspaces/ の下）は Orca に消させ（端末のシェルも止まる）、
# pj の worktree（.claude/worktrees/ の下）は git で消す。
#
# 記録は ~/.cache/pj/wt-cleanup.log に1行ずつ足す。待つのは最長24時間。
set -uo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/pj-platform.sh"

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
  list="$(tasklist.exe //FO CSV //NH 2>/dev/null | cut -d, -f2 | tr -cd '0-9\n')"
  for p in "$@"; do grep -qx "$p" <<< "$list" && return 0; done
  return 1
}

deadline=$(( $(date +%s) + 86400 ))
while (( $# )) && alive "$@"; do
  (( $(date +%s) < deadline )) || { note "24時間待っても claude が終わらないので片付けない"; exit 0; }
  sleep 5
done
sleep 3   # 終わった claude の後始末（記録の書き出し）を待つ

[[ -d "$wt" ]] || { note "既に無い"; exit 0; }
if [[ -n "$(git -C "$wt" status --porcelain 2>/dev/null)" ]]; then
  note "未コミットの変更があるので片付けない"; exit 0
fi
git -C "$main" fetch --quiet origin "$default_branch" 2>/dev/null || true
if [[ -n "$(git -C "$wt" log --oneline "origin/$default_branch..HEAD" 2>/dev/null)" ]]; then
  note "origin/$default_branch に無いコミットがあるので片付けない"; exit 0
fi

if [[ "$wt" == "$HOME/orca/workspaces/"* ]] && orca="$(pj_find_orca)" && [[ -n "$orca" ]] \
   && "$orca" status --json 2>/dev/null | grep -q '"reachable": true'; then
  # 1回目は、Orca が止めた端末のシェルがまだフォルダを掴んでいて失敗することがある（2026-11-04 実測。
  # 中のファイルは消え、空のフォルダが残る）。間を置いて数回までやり直す
  ok=0 err=""
  for t in 1 2 3 4 5; do
    out="$("$orca" worktree rm --worktree "path:$(pj_win "$wt")" --force --json 2>&1)"
    if grep -q '"removed": true' <<< "$out"; then
      ok=1; break
    fi
    # 断られた理由を記録に残す（理由が見えないと、次に同じ失敗が続いても原因を辿れない）
    err="$(grep -m1 -o '"code": *"[^"]*"' <<< "$out" | sed 's/.*"\([^"]*\)"$/\1/')"
    sleep $(( t * 3 ))
  done
  (( ok )) || { note "Orca が作業場を消せなかった（5回。最後の理由: ${err:-不明}）"; exit 0; }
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
