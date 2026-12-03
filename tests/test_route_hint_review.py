"""Slice 7 /code-review findings, as confirmed by the refuter (docs/specs/routing-hint.md, slice record).

The six over-broad phrases are pinned as rows of tests/router/quiet.tsv. This
module pins the rest: a per-user default state directory, no write through a
symlink, the measured latency and the plugin descriptions in the docs, and the
refuter's rule for a finding that is only partly true.
"""
import json
import os
import re
import unittest

from routehint.harness import DEBUG, ROOT, HookCase
from test_retro_contract import Pins, read


class DefaultStateDir(HookCase):
    def env(self, **extra):
        home = os.path.join(self.state, "home")
        os.makedirs(home, exist_ok=True)
        env = {"HOME": home, "XDG_CACHE_HOME": "", "TMPDIR": os.path.join(self.state, "tmp")}
        env.update(extra)
        return home, env


    def test_default_state_lives_under_the_users_cache_not_a_shared_temp_dir(self):
        home, env = self.env()
        out = self.run_raw(json.dumps({"session_id": "u1", "prompt": DEBUG}, separators=(",", ":")),
                           dict(env, DEVTEAM_ROUTE_HINT_DIR=""))
        self.assertIn("/devteam:debug", out.stdout.decode("utf-8"))
        record = os.path.join(home, ".cache", "devteam", "route-hint", "u1")
        self.assertTrue(os.path.isfile(record), "state goes to $HOME/.cache/devteam/route-hint")
        self.assertFalse(os.path.exists(os.path.join(self.state, "tmp", "devteam-route-hint")), "not the temp dir")

    def test_xdg_cache_home_wins_over_home(self):
        home, env = self.env()
        xdg = os.path.join(self.state, "xdg")
        self.run_raw(json.dumps({"session_id": "u2", "prompt": DEBUG}, separators=(",", ":")),
                     dict(env, XDG_CACHE_HOME=xdg, DEVTEAM_ROUTE_HINT_DIR=""))
        self.assertTrue(os.path.isfile(os.path.join(xdg, "devteam", "route-hint", "u2")))

    def test_no_home_still_hints_without_recording(self):
        out = self.run_raw(json.dumps({"session_id": "u3", "prompt": DEBUG}, separators=(",", ":")),
                           {"HOME": "", "XDG_CACHE_HOME": "", "DEVTEAM_ROUTE_HINT_DIR": ""})
        self.assertEqual((out.returncode, out.stderr), (0, b""))
        self.assertIn("/devteam:debug", out.stdout.decode("utf-8"))

    def test_a_symlinked_record_is_never_written_through(self):
        os.makedirs(self.statedir)
        victim = os.path.join(self.state, "victim.txt")
        with open(victim, "w") as f:
            f.write("keep\n")
        try:
            os.symlink(victim, os.path.join(self.statedir, "evil"))
        except (OSError, NotImplementedError) as e:
            self.skipTest("cannot create a symlink on this machine: %s" % e)
        self.assertIn("/devteam:debug", self.run_hook(DEBUG, "evil"))
        with open(victim) as f:
            self.assertEqual(f.read(), "keep\n")


class Docs(Pins):
    def test_readme_row_states_the_measured_latency(self):
        row = re.search(r"(?m)^\| `route-hint` \| hook \|.*$", read("README.md")).group(0)
        self.assertRegex(row, r"\d+ ms")
        self.assertRegex(row, r"DEVTEAM_ROUTE_HINT=off")

    def test_plugin_descriptions_name_the_routing_hint(self):
        for name in ("plugin.json", "marketplace.json"):
            self.assertRegex(read(".claude-plugin", name), r"(?i)routing[- ]hint", name)


class RefuterPartlyTrue(Pins):
    def test_a_partly_true_finding_gets_one_of_the_three_verdicts(self):
        body = read("agents", "refuter.md")
        self.assertPositiveRule(body, "a partly true finding is confirmed for the part that holds",
                                r"partly true", r"`confirmed`", r"part that holds", r"which part")


if __name__ == "__main__":
    unittest.main()
