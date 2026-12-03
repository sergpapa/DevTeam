#!/bin/sh
# DevTeam peers hook (SessionStart, UserPromptSubmit, PreToolUse).
#
# Why: two sessions the user opened on one project cannot see each other, so
# each acts as the only orchestrator. This hook is how a session learns, with
# no model call, that a peer exists, and the floor under the protocol when it
# is ignored. Spec: docs/specs/parallel-sessions.md (criteria A and C).
#
# What it does, by event:
# - SessionStart, UserPromptSubmit: refresh this session's heartbeat; print one
#   line per live peer in the same clone (nothing when there is none).
# - PreToolUse Bash/PowerShell: refresh the heartbeat only, so a long turn
#   with no prompts does not look dead.
# - PreToolUse Write/Edit/MultiEdit: refresh, then ask (never deny) when the
#   file lies in a worktree a live peer has registered.
# - SessionEnd: remove this session's record, claims and merge lock.
#
# Contract: reads the hook JSON on stdin, prints a line, an ask decision, or
# nothing, and always exits 0. It never creates a record; devteam-session.sh
# does that. Builtins only on the hot paths (see peers-lib.sh); a heartbeat
# rewrite (at most once a minute) and SessionEnd may start `mv` / `rm`.

case $0 in */*|*\\*) here=${0%[/\\]*} ;; *) here=. ;; esac
. "$here/peers-lib.sh" || exit 0

input=
while IFS= read -r line || [ -n "$line" ]; do input="$input$line"; done

# json KEY -> v: the raw string value of the first "KEY":"..." in the payload.
json() {
  case $input in
    *"\"$1\":\""*) v=${input#*\"$1\":\"} ;;
    *"\"$1\": \""*) v=${input#*\"$1\": \"} ;;
    *) v=; return ;;
  esac
  v=${v%%\"*}
}

json session_id; sid=$v
case $sid in ''|*[!A-Za-z0-9_-]*) exit 0 ;; esac
json hook_event_name
case $v in
  UserPromptSubmit|SessionStart) mode=presence ;;
  SessionEnd) mode=end ;;
  PreToolUse)
    json tool_name
    case $v in
      Bash|PowerShell) mode=beat ;;
      Write|Edit|MultiEdit) mode=guard ;;
      *) exit 0 ;;
    esac ;;
  *) exit 0 ;;
esac
json cwd; [ -n "$v" ] || exit 0
dt_norm "$v"; cwd=$np
dt_find "$cwd" || exit 0
sessions=$dt_common/devteam/sessions
[ -d "$sessions" ] || exit 0
dt_now

me=$sessions/$sid.json
if dt_read "$me"; then
  dt_field heartbeat "$rec"
  # Write beside, then rename: a reader must never see a truncated record, or
  # a peer's `claim` would take this live session's slice.
  if dt_age "$v" && [ "$age" -ge "$DT_BEAT" ]; then
    tmp=$sessions/.$sid.hb.$$
    printf '%s"heartbeat":%s}\n' "${rec%\"heartbeat\":*}" "$now" > "$tmp" 2>/dev/null &&
      mv -f "$tmp" "$me" 2>/dev/null || rm -f "$tmp" 2>/dev/null
  fi
fi
[ "$mode" != beat ] || exit 0

if [ "$mode" = end ]; then
  # The session is closing: drop its record and whatever it holds, so the
  # next session does not see a ghost peer for 30 minutes.
  reg=${sessions%/sessions}
  for d in "$reg"/claims/* "$reg"/merge.lock; do
    [ -f "$d/owner" ] || continue
    own=; IFS= read -r own < "$d/owner" || :
    [ "$own" = "$sid" ] && rm -rf "$d"
  done
  rm -f "$me"
  exit 0
fi

if [ "$mode" = presence ]; then
  for f in "$sessions"/*.json; do
    [ "$f" != "$me" ] && dt_read "$f" || continue
    dt_field heartbeat "$rec"; dt_age "$v" || continue
    [ "$age" -lt "$DT_LIVE" ] || continue
    dt_field name "$rec"; name=$v
    dt_field slice "$rec"; slice=$v
    dt_field stage "$rec"; stage=$v
    dt_field worktree "$rec"
    printf 'DevTeam peer: %s is working on slice %s (stage %s) in %s. Run the Peers step of /devteam:feature before claiming work.\n' \
      "$name" "$slice" "$stage" "$v"
  done
  exit 0
fi

# guard: which worktree owns the file? The longest containing path wins,
# because the desktop app nests worktrees inside the repo.
json file_path; [ -n "$v" ] || exit 0
case $v in
  /*|[A-Za-z]:*|\\\\*) dt_norm "$v" ;;
  *) dt_norm "$cwd/$v" ;;
esac
dt_fold "$np"; file=$fold

best=-1; owners=
consider() { # consider WORKTREE PEER_LABEL (empty label: this session)
  dt_fold "$1"; w=$fold
  case $file in "$w"|"$w"/*) ;; *) return ;; esac
  if [ "${#w}" -gt "$best" ]; then best=${#w}; owners=; fi
  if [ "${#w}" -eq "$best" ] && [ -n "$2" ]; then owners="$owners${owners:+, }$2"; fi
}
consider "$dt_top" ""
for f in "$sessions"/*.json; do
  dt_read "$f" || continue
  dt_field heartbeat "$rec"; dt_age "$v" || continue
  [ "$age" -lt "$DT_LIVE" ] || continue
  dt_field worktree "$rec"; wt=$v
  [ -n "$wt" ] || continue
  if [ "$f" = "$me" ]; then consider "$wt" ""; continue; fi
  dt_field name "$rec"; name=$v
  dt_field slice "$rec"
  consider "$wt" "$name (slice $v, in $wt)"
done
[ -n "$owners" ] || exit 0

shown=$np
while :; do case $shown in *\"*) shown="${shown%%\"*}'${shown#*\"}" ;; *) break ;; esac; done
printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"DevTeam peer guard: `%s` is in a worktree another session is working in: %s. Two sessions editing one worktree overwrite each other. Approve only if you meant to edit that session'"'"'s files; otherwise deny, and this session should build in its own worktree (the Peers step of /devteam:feature)."}}\n' \
  "$shown" "$owners"
exit 0
