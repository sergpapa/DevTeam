# DevTeam peers: shared code for peers.sh (the hook) and devteam-session.sh
# (the helper CLI). Sourced, never run. Spec: docs/specs/parallel-sessions.md.
#
# Why builtins only: peers.sh runs on every prompt, Bash call and edit, and
# every process start costs tens of ms on Windows. Nothing here starts one
# except dt_now's last-resort `date`, which bash never reaches.

DT_LIVE=1800        # a record younger than this is a live session
DT_EXPIRE=86400     # prune removes records older than this
DT_LOCK_EXPIRE=7200 # prune removes a merge lock older than this
DT_BEAT=60          # hooks rewrite a heartbeat only when it is older than this

# Windows (Git Bash, MSYS, Cygwin): drive paths, and paths that ignore case.
DT_WIN=
case "${OSTYPE:-}:${SYSTEMROOT:+win}" in *msys*|*cygwin*|*:win) DT_WIN=1 ;; esac

# dt_now -> now (epoch seconds). DEVTEAM_NOW lets tests move the clock.
dt_now() {
  if [ -n "${DEVTEAM_NOW:-}" ]; then now=$DEVTEAM_NOW
  elif [ -n "${EPOCHSECONDS:-}" ]; then now=$EPOCHSECONDS
  else now=$(date +%s); fi
}

# dt_norm PATH -> np: `/` separators, no repeated `/`, `.` and `..` resolved,
# `/c/x` and `c:/x` both written `C:/x`. JSON-escaped `\\` collapses too,
# because every backslash becomes `/` before repeats are squeezed.
dt_norm() {
  np=$1; _o=
  while :; do case $np in *\\*) _o="$_o${np%%\\*}/"; np=${np#*\\} ;; *) break ;; esac; done
  np=$_o$np
  [ -n "$DT_WIN" ] && case $np in
    /[a-zA-Z]/*|/[a-zA-Z]) _d=${np#/}; np="${_d%%/*}:/${_d#?}"; np=${np%/} ;;
  esac
  case $np in
    [a-z]:*)
      _l=${np%%:*}
      for _p in aA bB cC dD eE fF gG hH iI jJ kK lL mM nN oO pP qQ rR sS tT uU vV wW xX yY zZ; do
        case $_p in "$_l"?) np="${_p#?}${np#?}"; break ;; esac
      done ;;
  esac
  case $np in
    [A-Z]:/*|[A-Z]:) _h=${np%%:*}:; _r=${np#??} ;;
    /*) _h=; _r=$np ;;
    *) return ;;
  esac
  _res=; _ifs=$IFS; IFS=/
  set -f
  for _s in $_r; do
    case $_s in
      ''|.) ;;
      ..) _res=${_res%/*} ;;
      *) _res="$_res/$_s" ;;
    esac
  done
  set +f
  IFS=$_ifs
  np="$_h${_res:-/}"
}

# dt_fold S -> fold: S lower-cased on Windows, where paths ignore case, and
# unchanged elsewhere. Git for Windows' sh is bash, so `${1,,}` needs no
# process; the eval keeps dash from parsing it.
dt_fold() {
  if [ -n "$DT_WIN" ] && [ -n "${BASH_VERSION:-}" ]; then eval 'fold=${1,,}'; else fold=$1; fi
}

# dt_find DIR -> dt_top (the worktree's top level) and dt_common (the git
# common dir that every worktree of the clone shares). Returns 1 outside git.
dt_find() {
  _d=$1; dt_top=; dt_common=
  while :; do
    if [ -d "$_d/.git" ]; then dt_top=$_d; dt_common=$_d/.git; return 0; fi
    if [ -f "$_d/.git" ]; then
      dt_top=$_d; _g=
      IFS= read -r _g < "$_d/.git" || [ -n "$_g" ] || return 1
      _g=${_g#gitdir: }
      case $_g in /*|[A-Za-z]:*) ;; *) _g=$_d/$_g ;; esac
      if [ -f "$_g/commondir" ]; then
        _c=; IFS= read -r _c < "$_g/commondir" || [ -n "$_c" ]
        case $_c in /*|[A-Za-z]:*) dt_common=$_c ;; *) dt_common=$_g/$_c ;; esac
      else
        dt_common=$_g
      fi
      dt_norm "$dt_common"; dt_common=$np
      return 0
    fi
    case $_d in */*) _p=${_d%/*} ;; *) return 1 ;; esac
    case $_p in ''|[A-Za-z]:) return 1 ;; esac
    [ "$_p" != "$_d" ] || return 1
    _d=$_p
  done
}

# dt_field KEY RECORD -> v: a string or number value from one record line.
# Records never hold `"` or `\` inside values (the CLI strips them).
dt_field() {
  case $2 in
    *"\"$1\":\""*) v=${2#*\"$1\":\"}; v=${v%%\"*} ;;
    *"\"$1\":"*) v=${2#*\"$1\":}; v=${v%%[,\}]*} ;;
    *) v= ;;
  esac
}

# dt_read FILE -> rec (the record's one line); returns 1 if unreadable.
dt_read() {
  rec=
  [ -f "$1" ] || return 1
  IFS= read -r rec < "$1" || [ -n "$rec" ] || return 1
}

# dt_age EPOCH -> age (seconds since EPOCH; 0 when EPOCH is not a number).
dt_age() {
  case $1 in ''|*[!0-9]*) age=0; return 1 ;; esac
  age=$((now - $1))
}
