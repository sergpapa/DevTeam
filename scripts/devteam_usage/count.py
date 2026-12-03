"""Aggregates a corpus into the snapshot's skill, agent, hook and activity sections.

Names pass through `public_*` before they become keys, so the stdout JSON and
the committed snapshot carry only DevTeam names, `code-review`, built-in agent
types and built-in tool names. Everything else is folded into `other`: the
snapshot goes to a public repository, and a user's own skill, agent, hook or
MCP server names say what they work on.
"""
import datetime as dt
import math
import re
import statistics

from .prices import dollars, split
from .read import agent_name, repo_key

DEVTEAM = re.compile(r"^devteam:[a-z0-9-]+$")
BUILTIN_AGENTS = {"general-purpose", "Explore", "Plan", "claude", "statusline-setup",
                  "claude-code-guide", "web-fetch"}
PLUGIN_HOOK = re.compile(r"CLAUDE_PLUGIN_ROOT\}?\"?/hooks/([A-Za-z0-9_-]+\.sh)\b")
BUILTIN_TOOL = re.compile(r"^[A-Z][A-Za-z]{1,40}$")
GAP_CAP = dt.timedelta(minutes=5)
HOOK_KINDS = {"hook_success": "success", "hook_cancelled": "cancelled"}


def public_skill(name):
    return name if isinstance(name, str) and (DEVTEAM.match(name) or name == "code-review") else "other"


def public_agent(name):
    return name if isinstance(name, str) and (DEVTEAM.match(name) or name in BUILTIN_AGENTS) else "other"


def hook_script(command):
    m = PLUGIN_HOOK.search(command or "")
    return m.group(1) if m else "other"


def zero():
    return {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "usd": 0.0}


def add(acc, usage, model, prices):
    i, o, r, w5, w1 = split(usage)
    acc["input"] += i
    acc["output"] += o
    acc["cache_read"] += r
    acc["cache_write"] += w5 + w1
    acc["usd"] += dollars(usage, model, prices)


def tokens(acc):
    return acc["input"] + acc["cache_write"] + acc["cache_read"] + acc["output"]


def skills(corpus, prices):
    """Per public skill name: calls, sessions, projects, turns, active minutes and tokens.

    A message counts toward the skill Claude Code attributed it to, which stays the
    last skill loaded until another loads, so a skill's cost is an upper bound.
    Active minutes are kept per real skill name, then folded, so two private skills
    never share one timeline.
    """
    rows = {}

    def row(name):
        return rows.setdefault(public_skill(name), {"calls": 0, "sessions": set(), "projects": set(), "turns": 0,
                                                    "active_minutes": 0.0, "main": zero(), "subagents": zero()})
    for call in corpus.skill_calls.values():
        r = row(call["skill"])
        r["calls"] += 1
        r["sessions"].add(call["session"])
        r["projects"].add(repo_key(call["cwd"]))
    times = {}
    for m in corpus.messages.values():
        if not m["skill"]:
            continue
        r = row(m["skill"])
        r["turns"] += 1
        add(r["subagents" if m["sub"] else "main"], m["usage"], m["model"], prices)
        if not m["sub"]:
            times.setdefault((m["skill"], m["session"]), []).append(m["ts"])
    for (name, _), stamps in times.items():
        stamps.sort()
        gaps = [min(b - a, GAP_CAP) for a, b in zip(stamps, stamps[1:])]
        rows[public_skill(name)]["active_minutes"] += sum(g.total_seconds() for g in gaps) / 60
    for r in rows.values():
        r["sessions"], r["projects"] = len(r["sessions"]), len(r["projects"])
        r["active_minutes"] = round(r["active_minutes"], 3)
    return rows


def agents(corpus, prices):
    """Per agent type: runs (one per subagent file), tokens and dollars, and minutes per run."""
    runs = {}
    for agent in corpus.agent_files.values():
        acc = zero()
        for mid in agent["messages"]:
            m = corpus.messages[mid]
            add(acc, m["usage"], m["model"], prices)
        minutes = (max(agent["times"]) - min(agent["times"])).total_seconds() / 60
        runs.setdefault(public_agent(agent_name(agent)), []).append((acc, minutes))
    rows = {}
    for name, items in runs.items():
        total = zero()
        for acc, _ in items:
            for k in total:
                total[k] += acc[k]
        rows[name] = {"runs": len(items), "tokens": total,
                      "usd_median": statistics.median(acc["usd"] for acc, _ in items),
                      "minutes_median": round(statistics.median(m for _, m in items), 3),
                      "minutes_total": round(sum(m for _, m in items), 3)}
    return rows


def hooks_logged(corpus):
    """Outcomes and durations of the hook runs Claude Code logged.

    Only runs that printed, timed out or failed are logged, so these durations
    skew slow; `hooktime` measures the silent common case.
    """
    rows = {}
    for att in corpus.hooks.values():
        kind = HOOK_KINDS.get(att.get("type")) or ("error" if "error" in str(att.get("type")) else None)
        if kind is None:
            continue
        r = rows.setdefault(hook_script(att["command"]), {"success": 0, "cancelled": 0, "error": 0, "ms": []})
        r[kind] += 1
        if isinstance(att.get("durationMs"), (int, float)):
            r["ms"].append(att["durationMs"])
    for r in rows.values():
        ms = sorted(r.pop("ms"))
        r["ms_median"] = statistics.median(ms) if ms else None
        r["ms_p90"] = ms[math.ceil(0.9 * len(ms)) - 1] if ms else None
        r["ms_max"] = ms[-1] if ms else None
    return rows


def activity(corpus):
    """The event counts hooks run on: sessions, projects, typed prompts and tool calls per tool."""
    tools = {}
    for name in corpus.tool_calls.values():
        key = name if isinstance(name, str) and BUILTIN_TOOL.match(name) else "other"
        tools[key] = tools.get(key, 0) + 1
    return {"sessions": len(corpus.sessions), "projects": len(corpus.projects),
            "prompts": len(corpus.prompts), "tool_calls": tools}


def unpriced(corpus, prices):
    """Claude models seen in the window whose prices could not be solved; their dollars are left out."""
    seen = set(corpus.models)
    for usage in corpus.cost_states.values():
        seen.update(usage)
    return sorted(m for m in seen if m not in prices and isinstance(m, str) and m.startswith("claude-"))
