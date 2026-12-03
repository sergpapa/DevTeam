"""Command line for `scripts/usage.py`: count, report and runs.

Everything runs locally on transcripts already on disk. No command calls a
model or the network; `--replay-route-hint` and `--time-hooks` run this
repository's own hook scripts in throwaway sandboxes.
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys

from . import count, prices, read, replay, report, runs
from .hooktime import time_hooks

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LABEL = re.compile(r"^[a-z0-9-]+$")


def window_args(p):
    p.add_argument("--root", default=os.path.join(os.path.expanduser("~"), ".claude", "projects"),
                   help="transcript root (default ~/.claude/projects)")
    p.add_argument("--days", type=int, default=30, help="window length in days (default 30)")
    p.add_argument("--now", help="window end as ISO time (default: now)")


def parser():
    top = argparse.ArgumentParser(prog="usage.py", description="DevTeam usage from local Claude Code transcripts.")
    sub = top.add_subparsers(dest="command", required=True)
    c = sub.add_parser("count", help="count skills, agents, hooks and activity in the window")
    window_args(c)
    c.add_argument("--json", action="store_true", help="print the snapshot JSON instead of Markdown")
    c.add_argument("--label", help="machine label for the snapshot file, [a-z0-9-]+")
    c.add_argument("--out", help="directory to write <label>-<date>.json into")
    c.add_argument("--replay-route-hint", action="store_true", help="replay prompts through hooks/route-hint.sh")
    c.add_argument("--time-hooks", action="store_true", help="time every registered hook in a sandbox")
    c.add_argument("--plugin-root", default=PLUGIN_ROOT, help="plugin whose hooks to replay and time")
    r = sub.add_parser("report", help="merge snapshot files into Markdown tables")
    r.add_argument("files", nargs="+")
    u = sub.add_parser("runs", help="list the sessions that ran one skill, for reading locally")
    u.add_argument("skill")
    window_args(u)
    return top


def window(args, p):
    end = read.parse_ts(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    if end is None:
        p.error("--now must be an ISO time, got %r" % args.now)
    if args.days < 1:
        p.error("--days must be at least 1")
    return end - dt.timedelta(days=args.days), end


def need_sh(p):
    sh = shutil.which("sh")
    if not sh:
        p.error("--replay-route-hint and --time-hooks need sh on PATH (Git for Windows provides it)")
    return sh


def do_count(args, p):
    """Validate the label before any reading, build the snapshot, write it if asked, print it."""
    if args.out and args.label is None:
        p.error("--out needs --label")
    if args.label is not None and not LABEL.match(args.label):
        p.error("--label must match [a-z0-9-]+, got %r" % args.label)
    start, end = window(args, p)
    sh = need_sh(p) if (args.replay_route_hint or args.time_hooks) else None
    corpus = read.load(args.root, start, end) if os.path.isdir(args.root) else read.Corpus()
    priced = prices.solve(corpus.cost_states.values())
    snap = {"schema": 1, "label": args.label,
            "window": {"start": start.isoformat(timespec="seconds"), "end": end.isoformat(timespec="seconds"),
                       "days": args.days},
            "skipped_lines": corpus.skipped, "activity": count.activity(corpus), "prices": priced,
            "unpriced_models": count.unpriced(corpus, priced), "skills": count.skills(corpus, priced),
            "agents": count.agents(corpus, priced), "hooks_logged": count.hooks_logged(corpus),
            "route_hint_replay": replay.route_hint(corpus, args.plugin_root, sh) if args.replay_route_hint else None,
            "peers_overlap": replay.peers_overlap(corpus),
            "hook_timing": time_hooks(args.plugin_root, sh) if args.time_hooks else None}
    snap = round_floats(snap)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        path = os.path.join(args.out, "%s-%s.json" % (args.label, end.date().isoformat()))
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(snap, f, indent=1, sort_keys=True)
            f.write("\n")
    print(json.dumps(snap, indent=1, sort_keys=True) if args.json else report.render([report.prepare(snap)]))
    return 0


def round_floats(value):
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, dict):
        return {k: round_floats(v) for k, v in value.items()}
    if isinstance(value, list):
        return [round_floats(v) for v in value]
    return value


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = parser()
    args = p.parse_args(argv)
    if args.command == "count":
        return do_count(args, p)
    if args.command == "report":
        try:
            snaps = [report.load(f) for f in args.files]
        except report.NotASnapshot as e:
            print("usage.py report: %s" % e, file=sys.stderr)
            return 2
        print(report.render(snaps))
        return 0
    start, end = window(args, p)
    corpus = read.load(args.root, start, end) if os.path.isdir(args.root) else read.Corpus()
    print(runs.render(corpus, args.skill, prices.solve(corpus.cost_states.values())))
    return 0
