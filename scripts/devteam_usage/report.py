"""Merges snapshots from one or more machines into Markdown tables.

Each machine's counts are turned into a per-30-day rate before they are added,
because two machines' windows rarely have the same length. Hook time per 30
days is the median milliseconds measured on that machine times the number of
events the hook runs on there: prompts, sessions, or the tool calls its
matcher covers.
"""
import json
import os

SHELL_TOOLS = ("Bash", "PowerShell")
FILE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")


class NotASnapshot(Exception):
    pass


def load(path):
    """A schema-1 snapshot, or NotASnapshot naming the file."""
    name = os.path.basename(path)
    try:
        with open(path, encoding="utf-8") as f:
            snap = json.load(f)
    except (OSError, ValueError) as e:
        raise NotASnapshot("%s: cannot read a snapshot (%s)" % (path, e.__class__.__name__)) from None
    ok = (isinstance(snap, dict) and snap.get("schema") == 1 and isinstance(snap.get("window"), dict)
          and isinstance(snap["window"].get("days"), (int, float)) and snap["window"]["days"] > 0
          and all(isinstance(snap.get(k), dict) for k in ("skills", "agents", "activity", "hooks_logged")))
    if not ok:
        raise NotASnapshot("%s: not a schema-1 snapshot (%s)" % (path, name))
    snap = prepare(snap)
    try:
        render([snap])
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise NotASnapshot("%s: a row lacks a field the report reads (%s: %s)" % (path, e.__class__.__name__, e)) from None
    return snap


def prepare(snap):
    """A snapshot with a label to head its column; an unlabelled count is 'this-machine'."""
    snap["label"] = snap.get("label") or "this-machine"
    return snap


def fmt(x):
    """Integers from 10 up (half up), one decimal below 10, a trailing .0 dropped; '-' for no value."""
    if x is None:
        return "-"
    if x >= 10:
        return str(int(x + 0.5))
    return ("%.1f" % x).rstrip("0").rstrip(".") or "0"


def per30(snap):
    return 30 / snap["window"]["days"]


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]


def usage_table(snaps, section, first, count_key, usd_of, tokens_of):
    """One row per name across machines; totals add per-30-day rates because windows differ."""
    names = sorted({n for s in snaps for n in s[section]})
    rows = []
    for name in names:
        counts = [s[section].get(name, {}).get(count_key, 0) for s in snaps]
        rate = sum(c * per30(s) for c, s in zip(counts, snaps))
        usd = sum(usd_of(s[section][name]) * per30(s) for s in snaps if name in s[section])
        toks = sum(tokens_of(s[section][name]) * per30(s) for s in snaps if name in s[section])
        rows.append(["`%s`" % name] + [str(c) for c in counts] + [str(sum(counts)), fmt(rate), fmt(usd), fmt(toks)])
    header = [first] + [s["label"] for s in snaps] + ["total", "per 30 days", "usd per 30 days", "tokens per 30 days"]
    return table(header, rows)


def tok(acc):
    return acc["input"] + acc["cache_write"] + acc["cache_read"] + acc["output"]


def events(snap, run):
    """Events per 30 days that this timed hook runs on, or None for an event the snapshot does not count."""
    act = snap["activity"]
    covered = set(run["matcher"].split("|")) if run.get("matcher") else None
    if run["event"] == "UserPromptSubmit":
        n = act.get("prompts", 0)
    elif run["event"] in ("SessionStart", "SessionEnd"):
        n = act.get("sessions", 0)
    elif run.get("tool") in ("Bash", "Edit"):
        tools = SHELL_TOOLS if run["tool"] == "Bash" else FILE_TOOLS
        n = sum(act.get("tool_calls", {}).get(t, 0) for t in tools if covered is None or t in covered)
    else:
        return None
    return n * per30(snap)


def hook_tables(snaps):
    rows, baselines = [], []
    for s in snaps:
        timing = s.get("hook_timing")
        if not timing:
            continue
        baselines.append("%s %s ms" % (s["label"], fmt(timing["baseline_ms"])))
        for run in timing["runs"]:
            n = events(s, run)
            secs = None if n is None else run["ms_median"] * n / 1000
            event = run["event"] + (" " + run["tool"] if run.get("tool") else "")
            rows.append(["`%s`" % run["script"], event, s["label"], fmt(run["ms_median"]), fmt(n), fmt(secs),
                         str(run.get("failures", "-"))])
    out = []
    if rows:
        out += ["", "Measured hook time (bare `sh -c 'exit 0'`: %s)." % ", ".join(baselines), ""]
        out += table(["hook", "event", "machine", "ms", "events per 30 days", "seconds per 30 days", "failures"], rows)
    logged = [["`%s`" % name, s["label"], r["success"], r["cancelled"], r["error"], fmt(r["ms_median"]),
               fmt(r["ms_p90"]), fmt(r["ms_max"])] for s in snaps for name, r in sorted(s["hooks_logged"].items())]
    out += ["", "Logged hook runs. Silent runs are not logged: these rows hold only runs that printed, "
                "timed out or failed.", ""]
    out += table(["logged hook", "machine", "success", "cancelled", "error", "ms median", "ms p90", "ms max"], logged)
    return out


def replay_lines(snaps):
    out = []
    for s in snaps:
        rep = s.get("route_hint_replay")
        if rep:
            out.append("- %s route-hint replay: %d prompts (%d slash), %s ms per prompt." % (
                s["label"], rep["prompts"], rep["slash"], fmt(rep["ms_per_prompt"])))
            for skill, r in sorted(rep["hints"].items()):
                out.append("  - `%s`: %d hints, %d named a skill the session called anyway." % (
                    skill, r["hints"], r["used_anyway"]))
        peers = s.get("peers_overlap") or {}
        out.append("- %s peer overlap: %d prompts in %d sessions had a live peer on the same repository." % (
            s["label"], peers.get("prompts_with_live_peer", 0), peers.get("sessions_with_live_peer", 0)))
    return out


def render(snaps):
    """The Markdown report for a list of snapshots."""
    out = ["# DevTeam usage", ""]
    for s in snaps:
        a = s["activity"]
        priced = ", ".join(sorted(s.get("prices", {}))) or "none"
        out.append("- %s: %s days to %s; %d sessions, %d projects, %d prompts, %d tool calls; priced: %s; "
                   "skipped lines: %d." % (s["label"], fmt(s["window"]["days"]), s["window"]["end"][:10],
                                           a["sessions"], a["projects"], a["prompts"],
                                           sum(a.get("tool_calls", {}).values()), priced, s.get("skipped_lines", 0)))
    out += ["", "## Skills", ""]
    out += usage_table(snaps, "skills", "skill", "calls", lambda r: r["main"]["usd"] + r["subagents"]["usd"],
                       lambda r: tok(r["main"]) + tok(r["subagents"]))
    out += ["", "## Agents", ""]
    out += usage_table(snaps, "agents", "agent", "runs", lambda r: r["tokens"]["usd"], lambda r: tok(r["tokens"]))
    out += ["", "## Hooks"] + hook_tables(snaps)
    out += ["", "## Unrun hooks, judged by replay", ""] + replay_lines(snaps)
    return "\n".join(out) + "\n"
