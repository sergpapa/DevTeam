#!/usr/bin/env python3
"""Measure what each DevTeam skill, agent and hook costs, from local Claude Code transcripts.

    python scripts/usage.py count --replay-route-hint --time-hooks --label pc1 --out docs/usage
    python scripts/usage.py report docs/usage/*.json
    python scripts/usage.py runs devteam:debug

Reads ~/.claude/projects only; no model call, no network. See docs/specs/free-measurement.md.
"""
import os
import sys

if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from devteam_usage.cli import main
    sys.exit(main(sys.argv[1:]))
