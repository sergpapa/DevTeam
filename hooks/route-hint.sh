#!/bin/sh
# DevTeam routing hint (UserPromptSubmit hook).
#
# Why: the model picks a skill by reading the skill descriptions, and it misses
# some (/retro, /adopt and /edge went 30 days without a call). This hook reads
# the prompt first and, when a phrase from route-hint.tsv matches, adds one line
# naming the skill. No model call, no network. A wrong hint misroutes a session
# while silence costs nothing, so the table is tuned for precision.
# Spec: docs/specs/routing-hint.md.
#
# Silent when: DEVTEAM_ROUTE_HINT=off, the prompt starts with '/', nothing
# matches, or this session was already hinted toward the matched skill. State is
# one file per session id under DEVTEAM_ROUTE_HINT_DIR (default:
# $XDG_CACHE_HOME or $HOME/.cache, then devteam/route-hint), one skill per line;
# an id that is not [A-Za-z0-9_-], or a record that is a symlink, gets a hint
# and no record.
# Always exits 0 and never writes stderr: a hint is never worth a broken prompt.

[ "${DEVTEAM_ROUTE_HINT:-on}" = off ] && exit 0
case $0 in */*|*\\*) here=${0%[/\\]*} ;; *) here=. ;; esac
table=$here/route-hint.tsv
[ -f "$table" ] || exit 0

# The matcher, kept in this file so the hook runs from wherever it is copied
# with only its phrase table beside it. It reads the payload (JSON) on stdin and
# prints the session id, the skill and the matched text, one per line (the
# prompt's whitespace is already collapsed, so none holds a newline), for the first table row that
# matches, or nothing. It runs under LC_ALL=C and lowercases ASCII only, so
# non-ASCII bytes match as typed. The JSON walk tracks nesting depth, skips
# every string with its escapes, and reads only the top-level "prompt" and
# "session_id" keys, so trigger text in cwd, transcript_path or a nested object
# never counts. Malformed input prints nothing.
prog='
{ buf = buf $0 "\n" }

function hexval(h,    k, v, d) {
  v = 0
  for (k = 1; k <= length(h); k++) {
    d = index("0123456789abcdef", tolower(substr(h, k, 1)))
    if (d == 0) return -1
    v = v * 16 + d - 1
  }
  return v
}

# A \uXXXX escape as UTF-8 bytes; control characters become a space.
function uchar(h,    v) {
  v = hexval(h)
  if (v < 0) { bad = 1; return "" }
  if (v < 32) return " "
  if (v < 128) return sprintf("%c", v)
  if (v < 2048) return sprintf("%c%c", 192 + int(v / 64), 128 + v % 64)
  return sprintf("%c%c%c", 224 + int(v / 4096), 128 + int(v / 64) % 64, 128 + v % 64)
}

# Decode the string whose opening quote is at i; leaves i just past its closing quote.
function parse_string(    out, win, c, e) {
  out = ""
  i++
  while (i <= n) {
    win = substr(buf, i, 4096)
    if (!match(win, /["\\]/)) {
      out = out win
      i += length(win)
      continue
    }
    out = out substr(win, 1, RSTART - 1)
    i += RSTART - 1
    c = substr(buf, i, 1)
    if (c == "\"") { i++; return out }
    e = substr(buf, i + 1, 1)
    if (e == "u") { out = out uchar(substr(buf, i + 2, 4)); i += 6 }
    else if (e == "n" || e == "t" || e == "r" || e == "b" || e == "f") { out = out " "; i += 2 }
    else if (e == "") { bad = 1; return "" }
    else { out = out e; i += 2 }
    if (bad) return ""
  }
  bad = 1
  return ""
}

function skip_space() {
  while (i <= n && index(" \t\r\n", substr(buf, i, 1))) i++
}

END {
  n = length(buf)
  i = 1
  depth = 0
  have = 0
  sid = ""
  while (i <= n) {
    c = substr(buf, i, 1)
    if (c == "\"") {
      s = parse_string()
      if (bad) exit
      if (depth != 1) continue
      skip_space()
      if (substr(buf, i, 1) != ":") continue
      i++
      skip_space()
      if (s != "prompt" && s != "session_id") continue
      if (substr(buf, i, 1) == "\"") {
        v = parse_string()
        if (bad) exit
        if (s == "prompt") { prompt = v; have = 1 } else sid = v
      } else if (s == "prompt") have = 0
      else sid = ""
      continue
    }
    if (c == "{" || c == "[") depth++
    else if (c == "}" || c == "]") depth--
    i++
  }
  if (!have) exit

  p = prompt
  gsub(/[ \t\r\n\f\v]+/, " ", p)
  sub(/^ /, "", p)
  sub(/ $/, "", p)
  if (p == "" || substr(p, 1, 1) == "/") exit
  if (sid !~ /^[A-Za-z0-9_-]+$/) sid = ""
  # ASCII-only lowercase. tolower() is not safe here: some gawk builds map
  # Latin-1 bytes even under LC_ALL=C, turning the UTF-8 lead byte of "é" into
  # another byte. A same-length map keeps match offsets valid for the quote.
  low = p
  upper = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
  for (k = 1; k <= 26; k++) gsub(substr(upper, k, 1), substr("abcdefghijklmnopqrstuvwxyz", k, 1), low)

  table = ENVIRON["ROUTE_HINT_TABLE"]
  while ((getline line < table) > 0) {
    sub(/\r$/, "", line)
    if (line ~ /^#/ || index(line, "\t") == 0) continue
    skill = substr(line, 1, index(line, "\t") - 1)
    pat = substr(line, index(line, "\t") + 1)
    if (skill == "" || pat == "") continue
    if (match(low, pat)) {
      printf "%s\n%s\n%s\n", sid, skill, substr(p, RSTART, RLENGTH)
      exit
    }
  }
}
'

# The table path goes through the environment, not awk -v: -v expands backslash
# escapes, which mangles a Windows path such as C:\Users\...
nl='
'
out=$(ROUTE_HINT_TABLE=$table LC_ALL=C awk "$prog" 2>/dev/null) || exit 0
[ -n "$out" ] || exit 0
sid=${out%%"$nl"*}
rest=${out#*"$nl"}
skill=${rest%%"$nl"*}
quote=${rest#*"$nl"}

# State is per user, never in a shared temp dir: another local user could plant
# a symlink there and have the append below write into one of your files.
# HOME must already exist: Git for Windows rewrites an empty HOME to
# "<cwd>/=", which would otherwise put state inside the user's project.
if [ -n "${DEVTEAM_ROUTE_HINT_DIR:-}" ]; then state=$DEVTEAM_ROUTE_HINT_DIR
elif [ -n "${XDG_CACHE_HOME:-}" ]; then state=$XDG_CACHE_HOME/devteam/route-hint
elif [ -n "${HOME:-}" ] && [ -d "$HOME" ]; then state=$HOME/.cache/devteam/route-hint
else state=
fi
record=
case $sid in ''|*[!A-Za-z0-9_-]*) ;; *) [ -n "$state" ] && record=$state/$sid ;; esac
if [ -n "$record" ] && [ -L "$record" ]; then record=; fi
if [ -n "$record" ] && [ -f "$record" ]; then
  while IFS= read -r seen || [ -n "$seen" ]; do
    [ "$seen" = "$skill" ] && exit 0
  done < "$record"
fi

printf 'DevTeam hint: this prompt reads like /devteam:%s (matched "%s"). Use it if it fits; ignore this line if not.\n' \
  "$skill" "$quote"
if [ -n "$record" ]; then
  { { [ -d "$state" ] || mkdir -p "$state"; } && printf '%s\n' "$skill" >> "$record"; } 2>/dev/null
fi
exit 0
