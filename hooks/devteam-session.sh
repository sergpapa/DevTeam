#!/bin/sh
# DevTeam session registry CLI: register, heartbeat, claim, release, status,
# lock, unlock, prune.
#
# Why: sessions the user opened on one project coordinate through files in the
# git common dir (shared by every worktree of the clone, never committed).
# A claim or the merge lock is a directory made with `mkdir`, which either
# succeeds or fails, so exactly one of N racing sessions gets it. /feature
# runs this script; peers.sh reads what it writes.
# Spec: docs/specs/parallel-sessions.md.
#
# Exit codes: 0 done; 1 refused (held by a live session, or no record yet);
# 2 bad use (unknown subcommand, missing flag, bad slug, no session id).
# Identity: DEVTEAM_SESSION_ID, else CLAUDE_CODE_SESSION_ID.

case $0 in */*|*\\*) here=${0%[/\\]*} ;; *) here=. ;; esac
. "$here/peers-lib.sh"

usage='usage: devteam-session.sh register --name N --slice S --stage T | heartbeat [--stage T] | claim S | release S | status | lock | unlock | prune [--dead NAME...]'
die() { printf 'devteam-session: %s\n' "$2" >&2; exit "$1"; }

sid=${DEVTEAM_SESSION_ID:-${CLAUDE_CODE_SESSION_ID:-}}
[ -n "$sid" ] || die 2 "no session id: set CLAUDE_CODE_SESSION_ID or DEVTEAM_SESSION_ID"
case $sid in *[!A-Za-z0-9_-]*) die 2 "bad session id: $sid" ;; esac
cmd=${1:-}; [ $# -gt 0 ] && shift
case $cmd in
  register|heartbeat|claim|release|status|lock|unlock|prune) ;;
  *) die 2 "$usage" ;;
esac

common=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || die 2 "not inside a git repository"
reg=$common/devteam
sessions=$reg/sessions
claims=$reg/claims
lockdir=$reg/merge.lock
me=$sessions/$sid.json
dt_now

# clean S -> c: S without `"`, `\` and control characters, so a record stays
# one valid JSON line whatever ListAgents names a session.
clean() { c=$(printf '%s' "$1" | tr -d '\000-\037\177"\\'); }

slug_ok() {
  case $1 in ''|.|..|*[!A-Za-z0-9._-]*) die 2 "bad slice slug: '$1' (use letters, digits, . _ -)" ;; esac
}

# write_record SID NAME WORKTREE BRANCH SLICE STAGE HEARTBEAT (atomic: tmp + mv)
write_record() {
  mkdir -p "$sessions" "$claims" || die 2 "cannot create $sessions"
  printf '{"session_id":"%s","name":"%s","worktree":"%s","branch":"%s","slice":"%s","stage":"%s","heartbeat":%s}\n' \
    "$1" "$2" "$3" "$4" "$5" "$6" "$7" > "$sessions/.$1.tmp" && mv -f "$sessions/.$1.tmp" "$sessions/$1.json"
}

# load FILE -> r_name r_worktree r_branch r_slice r_stage r_hb
load() {
  dt_read "$1" || return 1
  dt_field name "$rec"; r_name=$v
  dt_field worktree "$rec"; r_worktree=$v
  dt_field branch "$rec"; r_branch=$v
  dt_field slice "$rec"; r_slice=$v
  dt_field stage "$rec"; r_stage=$v
  dt_field heartbeat "$rec"; r_hb=$v
}

# need_record -> m_* (this session's fields). Copied out of r_*, which every
# later load (prune, liveness checks) overwrites.
need_record() {
  load "$me" || die 1 "no record for this session: run \`register\` first"
  m_name=$r_name; m_worktree=$r_worktree; m_branch=$r_branch; m_slice=$r_slice; m_stage=$r_stage
}

# is_live SID: a record exists and its heartbeat is under DT_LIVE old.
is_live() { load "$sessions/$1.json" && dt_age "$r_hb" && [ "$age" -lt "$DT_LIVE" ]; }

name_of() { if load "$sessions/$1.json"; then nm=$r_name; else nm=$1; fi; }

owner_of() { # owner_of DIR -> own ("" while the winner is still writing it)
  own=; [ -f "$1/owner" ] && { IFS= read -r own < "$1/owner" || :; }
}

# take DIR LABEL: claim DIR for this session, atomically. 0 won, 1 held.
take() {
  mkdir -p "${1%/*}"
  if mkdir "$1" 2>/dev/null; then
    printf '%s\n' "$sid" > "$1/owner" && printf '%s\n' "$now" > "$1/created" && return 0
    return 1
  fi
  owner_of "$1"
  [ "$own" = "$sid" ] && return 0
  held=0
  if [ -z "$own" ]; then held=1
  elif [ -f "$sessions/$own.json" ] && ! load "$sessions/$own.json"; then held=1  # mid-rewrite
  elif is_live "$own"; then
    held=1
    if [ "$1" = "$lockdir" ]; then
      created=; IFS= read -r created < "$1/created" 2>/dev/null || :
      dt_age "$created" && [ "$age" -gt "$DT_LOCK_EXPIRE" ] && held=0
    fi
  fi
  if [ "$held" = 1 ]; then name_of "$own"; printf '%s is held by %s\n' "$2" "$nm"; return 1; fi
  # Take over from a dead holder: rename the old dir away (only one racer's
  # rename succeeds), check it was the dead holder's, then make a fresh one.
  stale=$reg/.stale-$sid-$$
  mv "$1" "$stale" 2>/dev/null || { printf '%s changed hands; retry\n' "$2"; return 1; }
  dead=$own; owner_of "$stale"
  if [ "$own" != "$dead" ]; then mv "$stale" "$1" 2>/dev/null; printf '%s changed hands; retry\n' "$2"; return 1; fi
  rm -rf "$stale"
  take "$1" "$2"
}

# old_dir DIR: DIR was last changed over 2 minutes ago (real clock: the
# question is whether a racer could still be writing its owner file).
old_dir() { [ -n "$(find "$1" -maxdepth 0 -mmin +2 2>/dev/null)" ]; }

prune() {
  for f in "$sessions"/*.json; do
    [ "$f" != "$me" ] && load "$f" || continue
    if dt_age "$r_hb" && [ "$age" -gt "$DT_EXPIRE" ]; then
      rm -f "$f" && printf 'removed: session %s (no heartbeat for over 24 h)\n' "$r_name"; continue
    fi
    for d in "$@"; do
      clean "$d"
      if [ "$c" = "$r_name" ]; then rm -f "$f" && printf 'removed: session %s (not running)\n' "$r_name"; break; fi
    done
  done
  for d in "$claims"/*; do
    [ -d "$d" ] || continue
    owner_of "$d"
    if [ -n "$own" ] && [ ! -f "$sessions/$own.json" ]; then
      rm -rf "$d" && printf 'removed: claim %s (its session is gone)\n' "${d##*/}"
    elif [ -z "$own" ] && old_dir "$d"; then
      rm -rf "$d" && printf 'removed: claim %s (no owner; its session died while claiming)\n' "${d##*/}"
    fi
  done
  if [ -d "$lockdir" ]; then
    owner_of "$lockdir"; created=; IFS= read -r created < "$lockdir/created" 2>/dev/null || :
    if [ -n "$own" ] && { [ ! -f "$sessions/$own.json" ] || { dt_age "$created" && [ "$age" -gt "$DT_LOCK_EXPIRE" ]; }; }; then
      rm -rf "$lockdir" && printf 'removed: merge lock (holder gone or lock over 2 h old)\n'
    elif [ -z "$own" ] && old_dir "$lockdir"; then
      rm -rf "$lockdir" && printf 'removed: merge lock (no owner; its session died while locking)\n'
    fi
  fi
  prune_branches
}

main_branch() {
  if git show-ref --verify --quiet refs/heads/main; then mainb=main
  elif git show-ref --verify --quiet refs/heads/master; then mainb=master
  else mainb=; fi
}

main_checkout() { mainwt=$(git worktree list --porcelain | sed -n '1s/^worktree //p'); }

# Merged slice/* worktrees and branches with no live owner go; unmerged work
# and uncommitted changes stay, listed as `kept:`.
prune_branches() {
  main_branch; [ -n "$mainb" ] || return 0
  git worktree prune 2>/dev/null
  main_checkout
  map=$(git worktree list --porcelain | awk '/^worktree /{w=substr($0,10)} /^branch refs\/heads\//{print substr($0,19) "\t" w}')
  # Protected: the branch of every record still on disk (an idle session is
  # still open until its record expires or is pruned --dead), and
  # slice/<slug> for every claim (a session setting up its worktree).
  protected=
  for f in "$sessions"/*.json; do
    load "$f" && protected="$protected
$r_branch"
  done
  for d in "$claims"/*; do
    [ -d "$d" ] && protected="$protected
slice/${d##*/}"
  done
  git for-each-ref --format='%(refname:short)' refs/heads/slice/ | while IFS= read -r b; do
    case "$protected
" in *"
$b
"*) continue ;; esac
    wt=$(printf '%s\n' "$map" | awk -F '\t' -v b="$b" '$1 == b { print $2; exit }')
    [ -n "$wt" ] && [ "$wt" = "$mainwt" ] && continue
    if ! git merge-base --is-ancestor "$b" "$mainb" 2>/dev/null; then
      printf 'kept: %s (unmerged)\n' "${wt:-$b}"; continue
    fi
    if [ -n "$wt" ]; then
      # A branch that never had a commit of its own is an ancestor of main the
      # moment it is created: that is a session setting up, not finished work.
      if [ "$(git reflog show --format=%H "refs/heads/$b" -- 2>/dev/null | wc -l)" -le 1 ]; then
        printf 'kept: %s (no commits yet)\n' "$wt"; continue
      fi
      if [ -n "$(git -C "$wt" status --porcelain 2>/dev/null)" ]; then
        printf 'kept: %s (uncommitted changes)\n' "$wt"; continue
      fi
      git worktree remove "$wt" 2>/dev/null || { printf 'kept: %s (git worktree remove failed)\n' "$wt"; continue; }
      printf 'removed: worktree %s\n' "$wt"
    fi
    # Merged into the main branch (checked above), so -D loses nothing; -d
    # would wrongly refuse when this session's own HEAD is another branch.
    git branch -D -q "$b" && printf 'removed: branch %s (merged into %s)\n' "$b" "$mainb"
  done
}

case $cmd in
  register)
    n=; s=; t=; have_n=; have_s=; have_t=
    while [ $# -gt 0 ]; do
      case $1 in
        --name) [ $# -ge 2 ] || die 2 "$usage"; n=$2; have_n=1; shift 2 ;;
        --slice) [ $# -ge 2 ] || die 2 "$usage"; s=$2; have_s=1; shift 2 ;;
        --stage) [ $# -ge 2 ] || die 2 "$usage"; t=$2; have_t=1; shift 2 ;;
        *) die 2 "$usage" ;;
      esac
    done
    [ -n "$have_n" ] && [ -n "$have_s" ] && [ -n "$have_t" ] || die 2 "$usage"
    clean "$n"; n=$c; clean "$s"; s=$c; clean "$t"; t=$c
    [ -n "$n" ] || die 2 "--name is empty"
    top=$(git rev-parse --show-toplevel) || die 2 "no worktree here"
    dt_norm "$top"; top=$np
    branch=$(git symbolic-ref --short -q HEAD) || branch=HEAD
    prune
    write_record "$sid" "$n" "$top" "$branch" "$s" "$t" "$now" || die 2 "cannot write record"
    printf 'registered %s\n' "$n" ;;
  heartbeat)
    need_record
    [ "${1:-}" = --stage ] && [ $# -ge 2 ] && { clean "$2"; m_stage=$c; }
    write_record "$sid" "$m_name" "$m_worktree" "$m_branch" "$m_slice" "$m_stage" "$now" ;;
  claim)
    slug_ok "${1-}"; need_record; prune; need_record
    take "$claims/$1" "slice $1" || exit 1
    write_record "$sid" "$m_name" "$m_worktree" "$m_branch" "$1" "$m_stage" "$now"
    printf 'claimed %s\n' "$1" ;;
  release)
    slug_ok "${1-}"
    [ -d "$claims/$1" ] || exit 0
    owner_of "$claims/$1"
    if [ "$own" = "$sid" ]; then rm -rf "$claims/$1"; printf 'released %s\n' "$1"; exit 0; fi
    name_of "$own"; die 1 "slice $1 is held by $nm"
    ;;
  lock)
    need_record; prune
    take "$lockdir" "the merge lock" || exit 1
    printf 'locked\n' ;;
  unlock)
    [ -d "$lockdir" ] || exit 0
    owner_of "$lockdir"
    if [ "$own" = "$sid" ]; then rm -rf "$lockdir"; printf 'unlocked\n'; exit 0; fi
    name_of "$own"; die 1 "the merge lock is held by $nm"
    ;;
  status)
    peers=0
    for f in "$sessions"/*.json; do
      [ "$f" != "$me" ] && load "$f" && dt_age "$r_hb" && [ "$age" -lt "$DT_LIVE" ] || continue
      peers=1
      printf 'peer %s slice=%s stage=%s branch=%s worktree=%s\n' "$r_name" "$r_slice" "$r_stage" "$r_branch" "$r_worktree"
    done
    [ "$peers" = 1 ] || printf 'no peers\n'
    for d in "$claims"/*; do
      [ -d "$d" ] || continue
      owner_of "$d"; name_of "${own:-?}"
      printf 'claim %s %s\n' "${d##*/}" "$nm"
    done
    if [ -d "$lockdir" ]; then owner_of "$lockdir"; name_of "${own:-?}"; printf 'lock %s\n' "$nm"; fi
    main_checkout; dt_norm "$mainwt"
    printf 'main %s\n' "$np" ;;
  prune)
    [ "${1:-}" = --dead ] && shift
    prune "$@" ;;
esac
exit 0
