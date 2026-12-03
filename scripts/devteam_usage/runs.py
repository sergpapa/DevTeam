"""`runs SKILL`: the sessions that ran one skill, for reading them by hand.

The output names local transcript paths, so it is printed only and never
written to a snapshot. Edits and test commands made while the skill was
attributed are counted, which is enough to tell a /debug run that reproduced
and tested from one that only talked.
"""
import re

from .count import add, tokens, zero

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
SEGMENT = re.compile(r"&&|\|\||;|\|")
PREFIX = r"^(?:\w+=\S*\s+)*(?:(?:python3?|py)\s+-m\s+|npx\s+|bundle\s+exec\s+|uv\s+run\s+|poetry\s+run\s+)?"
RUNNER = re.compile(PREFIX + r"(?:"
                    r"(?:\S*/)?(?:pytest|unittest|jest|vitest|mocha|rspec|phpunit)\b"
                    r"|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b"
                    r"|(?:go|cargo|dotnet)\s+test\b"
                    r"|node\s+--test\b"
                    r"|(?:(?:sh|bash)\s+)?(?:\S*/)?(?:tests?/\S*\.sh|\S*\.test\.sh)\b)")


def is_test_command(command):
    """True when any segment of a shell command starts by running a test runner."""
    return any(RUNNER.match(segment.strip()) for segment in SEGMENT.split(command or ""))


def render(corpus, skill, prices):
    sessions = {}
    for m in sorted(corpus.messages.values(), key=lambda m: m["ts"]):
        if m["skill"] != skill or m["sub"]:
            continue
        s = sessions.setdefault(m["session"], {"date": m["ts"].date().isoformat(), "path": m["path"],
                                               "turns": 0, "acc": zero(), "edits": 0, "tests": 0})
        s["turns"] += 1
        add(s["acc"], m["usage"], m["model"], prices)
        for block in m["tools"].values():
            inp = block.get("input") if isinstance(block.get("input"), dict) else {}
            if block.get("name") in EDIT_TOOLS:
                s["edits"] += 1
            elif block.get("name") in SHELL_TOOLS and is_test_command(inp.get("command")):
                s["tests"] += 1
    lines = ["Sessions that ran %s: %d" % (skill, len(sessions))]
    for s in sorted(sessions.values(), key=lambda s: s["date"]):
        lines.append("%s turns=%d tokens=%d usd=%.2f edits=%d tests=%d %s" % (
            s["date"], s["turns"], tokens(s["acc"]), s["acc"]["usd"], s["edits"], s["tests"], s["path"]))
    return "\n".join(lines)
