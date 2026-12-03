"""Hostile input for the routing-hint hook (docs/specs/routing-hint.md criterion 8).

Claude Code sends compact JSON with raw UTF-8, but the hook must also survive
spaced, pretty and ASCII-escaped JSON, values that are not strings, other
fields that contain trigger text, and session ids that try to escape the state
directory. It always exits 0 with nothing on stderr, and a session id it cannot
trust gets a hint without a record.
"""
import json
import os

from routehint.harness import DEBUG, HookCase


class Payloads(HookCase):
    def assertSilentExit0(self, stdin):
        out = self.run_raw(stdin)
        self.assertEqual((out.returncode, out.stdout, out.stderr), (0, b"", b""), repr(stdin)[:80])

    def test_empty_stdin(self):
        self.assertSilentExit0("")

    def test_not_json(self):
        self.assertSilentExit0("this is not json { at all")

    def test_truncated_json(self):
        self.assertSilentExit0('{"session_id":"x","prompt":"The build broke and I cannot')

    def test_json_without_prompt(self):
        self.assertSilentExit0(json.dumps({"session_id": "x", "hook_event_name": "UserPromptSubmit"}))

    def test_prompt_that_is_not_a_string(self):
        for value in [None, 42, ["The build broke and I cannot tell why."], {"a": 1}]:
            with self.subTest(value=value):
                self.assertSilentExit0(json.dumps({"session_id": "x", "prompt": value}))

    def test_empty_and_whitespace_prompts(self):
        for value in ["", "   ", "\n\t"]:
            with self.subTest(value=value):
                self.assertSilentExit0(json.dumps({"session_id": "x", "prompt": value}))

    def test_trigger_text_in_other_fields_is_ignored(self):
        body = self.payload("Rename getUser to fetchUser.", "sid")
        body.update(session_id="the build broke and i cannot tell why", cwd="/the build broke and i cannot tell why",
                    transcript_path="/no idea why/randomly.jsonl", note='"prompt":"' + DEBUG + '"')
        self.assertSilentExit0(json.dumps(body, separators=(",", ":")))

    def test_a_nested_prompt_key_before_the_real_one_is_ignored(self):
        quiet_real = {"session_id": "n1", "meta": {"prompt": DEBUG}, "prompt": "Rename getUser to fetchUser."}
        self.assertSilentExit0(json.dumps(quiet_real, separators=(",", ":")))
        loud_real = {"session_id": "n2", "meta": {"prompt": "Rename it."}, "prompt": DEBUG}
        out = self.run_raw(json.dumps(loud_real, separators=(",", ":")))
        self.assertEqual(self.skill_of(out.stdout.decode("utf-8"), DEBUG), "debug")

    def test_prompt_as_the_last_or_first_key(self):
        for body in [{"session_id": "a1", "prompt": DEBUG}, {"prompt": DEBUG, "session_id": "a2"}]:
            with self.subTest(keys=list(body)):
                out = self.run_raw(json.dumps(body, separators=(",", ":")))
                self.assertEqual(self.skill_of(out.stdout.decode("utf-8"), DEBUG), "debug")

    def test_spaced_pretty_and_ascii_escaped_json(self):
        styles = {"spaced": lambda b: json.dumps(b),
                  "pretty": lambda b: json.dumps(b, indent=2),
                  "ascii": lambda b: json.dumps(b, ensure_ascii=True)}
        prompt = "Café: " + DEBUG
        for name, dumps in styles.items():
            with self.subTest(style=name):
                self.assertEqual(self.skill_of(self.run_hook(prompt, dumps=dumps), prompt), "debug")

    def test_escaped_quote_does_not_end_the_prompt_early(self):
        prompt = 'Quote: "x" then: ' + DEBUG
        self.assertEqual(self.skill_of(self.run_hook(prompt), prompt), "debug")

    def test_a_phrase_spanning_a_newline_or_tab_matches(self):
        for prompt in ["The build broke and I\ncannot tell why.", "The build broke and I\tcannot tell why."]:
            with self.subTest(prompt=prompt):
                self.assertEqual(self.skill_of(self.run_hook(prompt), prompt), "debug")

    def test_nul_escape_and_very_long_prompt(self):
        nul = "a\u0000b " + DEBUG
        self.assertEqual(self.skill_of(self.run_hook(nul)), "debug", "a NUL escape does not cut the prompt short")
        long_prompt = ("filler words here. " * 6000) + DEBUG
        self.assertEqual(self.skill_of(self.run_hook(long_prompt), long_prompt), "debug")


class SessionIds(HookCase):
    HOSTILE = ["../escape", "a/b", "has space", "..", "/abs", "$(touch pwn)", "`touch pwn`", "a;b", "*", ""]

    def test_hostile_ids_hint_without_recording_anything(self):
        cwd_before = set(os.listdir(os.getcwd()))
        for sid in self.HOSTILE:
            with self.subTest(sid=sid):
                self.assertEqual(self.skill_of(self.run_hook(DEBUG, sid)), "debug")
                self.assertEqual(self.skill_of(self.run_hook(DEBUG, sid)), "debug", "never recorded, so hinted again")
        self.assertFalse(os.path.isdir(self.statedir) and os.listdir(self.statedir),
                         "nothing recorded: %r" % (os.listdir(self.statedir) if os.path.isdir(self.statedir) else None))
        self.assertEqual(set(os.listdir(self.state)) - {"dir"}, set())
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.state), "escape")))
        self.assertEqual(set(os.listdir(os.getcwd())) - cwd_before, set(), "no file such as 'pwn' was created")

    def test_a_uuid_shaped_id_is_recorded(self):
        sid = "123e4567-e89b-12d3-a456-426614174000_x"
        self.assertEqual(self.skill_of(self.run_hook(DEBUG, sid)), "debug")
        self.assertEqual(self.recorded(sid), ["debug"])

    def test_missing_or_non_string_session_id_still_hints(self):
        for body in [{"prompt": DEBUG}, {"session_id": None, "prompt": DEBUG}, {"session_id": 7, "prompt": DEBUG}]:
            with self.subTest(body=body):
                out = self.run_raw(json.dumps(body, separators=(",", ":")))
                self.assertEqual((out.returncode, out.stderr), (0, b""))
                self.assertEqual(self.skill_of(out.stdout.decode("utf-8")), "debug")

    def test_unwritable_state_dir_still_hints(self):
        blocker = os.path.join(self.state, "file")
        with open(blocker, "w") as f:
            f.write("x")
        out = self.run_hook(DEBUG, "abc", env_extra={"DEVTEAM_ROUTE_HINT_DIR": blocker})
        self.assertEqual(self.skill_of(out), "debug")
