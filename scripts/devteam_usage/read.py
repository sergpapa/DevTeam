"""Reads local Claude Code transcripts into one de-duplicated corpus.

Claude Code writes one assistant record per content block, each repeating the
same `message.id` and `usage`, and a forked session copies earlier records
into a new file. So messages are keyed by message id, prompts and hook
records by record uuid, and tool calls by tool-use id: every count downstream
sees each thing once, however many lines repeat it.
"""
import datetime as dt
import glob
import json
import os
import re

REFUTER_PROMPT = re.compile(r"agents[\\/]+refuter\.md")


def parse_ts(value):
    """A timezone-aware datetime, or None for a missing or malformed timestamp."""
    if not isinstance(value, str):
        return None
    try:
        t = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def repo_key(cwd):
    """One key per repository: worktrees of a repo share their main checkout's key."""
    key = str(cwd).replace("\\", "/").rstrip("/").lower()
    cut = key.find("/.claude/worktrees/")
    return key[:cut] if cut >= 0 else key


def typed_text(rec):
    """The text a person typed, or None for tool results, notifications and injected records."""
    if rec.get("isMeta") or rec.get("isCompactSummary") or rec.get("isSidechain"):
        return None
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, str):
        texts = [content]
    elif isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        texts = [b.get("text") or "" for b in content if isinstance(b, dict) and b.get("type") == "text"]
    else:
        return None
    texts = [t for t in texts if t.strip() and not t.lstrip().startswith("<")]
    return "\n".join(texts) if texts else None


def first_text(rec):
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text") or "" for b in content if isinstance(b, dict))
    return ""


class Corpus:
    """Everything the counters need from one transcript root and window."""

    def __init__(self):
        self.skipped = 0
        self.messages = {}       # message id -> dict(usage, model, skill, agent_type, sub, session, ts, path, tools)
        self.prompts = {}        # record uuid -> dict(session, ts, text, cwd, path)
        self.skill_calls = {}    # tool id -> dict(skill, session, ts, cwd)
        self.tool_calls = {}     # tool id -> tool name
        self.hooks = {}          # record uuid -> attachment
        self.agent_files = {}    # subagent path -> dict(first_prompt, type, times, messages)
        self.alive = {}          # repo key -> session -> [ts, ...]
        self.first_seen = {}     # main session -> (earliest ts, repo key): a session's project
        self.cost_states = {}    # json text -> modelUsage
        self.models = set()

    @property
    def sessions(self):
        return set(self.first_seen)

    @property
    def projects(self):
        return {key for _, key in self.first_seen.values()}


def transcript_files(root):
    base = glob.escape(root)
    main = sorted(glob.glob(os.path.join(base, "*", "*.jsonl")))
    subs = sorted(glob.glob(os.path.join(base, "*", "*", "subagents", "*.jsonl")))
    return [(p, False) for p in main] + [(p, True) for p in subs]


def records(path, corpus):
    with open(path, encoding="utf-8", errors="replace") as f:
        for number, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                corpus.skipped += 1
                continue
            if not isinstance(rec, dict):
                corpus.skipped += 1
                continue
            yield number, rec


def load(root, start, end):
    """Read every transcript under `root`, keeping timestamped records with start <= ts <= end."""
    corpus = Corpus()
    for path, sub in transcript_files(root):
        agent = corpus.agent_files.setdefault(path, {"first_prompt": None, "type": None, "times": [],
                                                     "messages": []}) if sub else None
        for number, rec in records(path, corpus):
            kind = rec.get("type")
            if kind == "cost-state" and isinstance(rec.get("modelUsage"), dict):
                corpus.cost_states[json.dumps(rec["modelUsage"], sort_keys=True)] = rec["modelUsage"]
                continue
            if sub and agent["first_prompt"] is None and kind == "user":
                agent["first_prompt"] = first_text(rec)
            t = parse_ts(rec.get("timestamp"))
            if t is None or not start <= t <= end:
                continue
            take(rec, rec.get("uuid") or "%s:%d" % (path, number), kind, t, path, sub, agent, corpus)
    for path in [p for p, a in corpus.agent_files.items() if not a["times"]]:
        del corpus.agent_files[path]
    return corpus


def take(rec, key, kind, t, path, sub, agent, corpus):
    """File one in-window record; `key` is its uuid, or its file and line when it has none."""
    session, cwd = rec.get("sessionId"), rec.get("cwd")
    if isinstance(session, str) and isinstance(cwd, str):
        corpus.alive.setdefault(repo_key(cwd), {}).setdefault(session, []).append(t)
        first = corpus.first_seen.get(session)
        if not sub and (first is None or t < first[0]):
            corpus.first_seen[session] = (t, repo_key(cwd))
    if sub:
        agent["times"].append(t)
    if kind == "assistant":
        take_assistant(rec, t, path, sub, agent, corpus)
    elif kind == "user" and not sub:
        text = typed_text(rec)
        if text is not None:
            corpus.prompts[key] = {"session": session, "ts": t, "text": text,
                                                          "cwd": cwd or "", "path": path}
    elif kind == "attachment" and isinstance(rec.get("attachment"), dict):
        att = rec["attachment"]
        if isinstance(att.get("command"), str):
            corpus.hooks[key] = att


def take_assistant(rec, t, path, sub, agent, corpus):
    msg = rec.get("message")
    if not isinstance(msg, dict):
        return
    mid = msg.get("id") or rec.get("requestId") or rec.get("uuid")
    entry = corpus.messages.get(mid)
    if entry is None:
        entry = {"usage": msg.get("usage") if isinstance(msg.get("usage"), dict) else {},
                 "model": msg.get("model"), "skill": rec.get("attributionSkill"),
                 "agent_type": rec.get("attributionAgent"), "sub": sub, "session": rec.get("sessionId"),
                 "ts": t, "path": path, "tools": {}}
        corpus.messages[mid] = entry
        if entry["model"]:
            corpus.models.add(entry["model"])
        if sub:
            agent["messages"].append(mid)
            agent["type"] = agent["type"] or entry["agent_type"]
    for block in msg.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id"):
            take_tool(block, rec, t, entry, corpus)


def take_tool(block, rec, t, entry, corpus):
    tid, name = block["id"], block.get("name")
    entry["tools"][tid] = block
    corpus.tool_calls[tid] = name
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    if name == "Skill" and isinstance(inp.get("skill"), str):
        corpus.skill_calls[tid] = {"skill": inp["skill"], "session": rec.get("sessionId"), "ts": t,
                                   "cwd": rec.get("cwd") or ""}


def agent_name(agent):
    """The agent type of a subagent file; a run told to act as agents/refuter.md is the refuter."""
    if agent["type"] == "devteam:refuter" or REFUTER_PROMPT.search(agent["first_prompt"] or ""):
        return "devteam:refuter"
    return agent["type"] or "unknown"
