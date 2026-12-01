"""Tests for the hook, on made-up session records. Standard library only.

    python -m unittest discover tests

Each test runs the hook the way Claude Code does: one process per event, the event's JSON on stdin. The session records are written
as compact JSON lines, which is how Claude Code writes them (the hook looks for `"type":"user"` and `"type":"assistant"` in a line).
Nothing here calls a model.
"""
import json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(os.path.dirname(HERE), "breath")
HOOK = os.path.join(PLUGIN, "scripts", "breath.py")
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))
import breath  # noqa: E402  (for the word rule and the wording)

SID = "0123456789abcdef"


def line(o):
    return json.dumps(o, separators=(",", ":")) + "\n"


def person(text, **more):
    return line(dict({"type": "user", "message": {"role": "user", "content": text}, "timestamp": "2026-01-01T10:00:00Z"}, **more))


def step(ident, size=10, **more):
    """One tool step by the model, whose input is about `size` characters long."""
    return line(dict({"type": "assistant", "timestamp": "2026-01-01T10:01:00Z",
                      "message": {"role": "assistant", "usage": {"input_tokens": 1200},
                                  "content": [{"type": "tool_use", "id": ident, "name": "Write", "input": {"content": "x" * size}}]}}, **more))


def says(text, **more):
    return line(dict({"type": "assistant", "timestamp": "2026-01-01T10:02:00Z",
                      "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}, **more))


class Session:
    """A made-up project folder, a made-up session record, and the plugin's data folder, all in one temporary place."""

    def __init__(self, tmp, **project_settings):
        self.proj = os.path.join(tmp, "proj"); self.data = os.path.join(tmp, "data")
        os.makedirs(os.path.join(self.proj, ".claude")); os.makedirs(self.data)
        self.record = os.path.join(tmp, "session.jsonl")
        if project_settings:
            with open(os.path.join(self.proj, ".claude", "breath.json"), "w", encoding="utf-8") as f:
                json.dump(project_settings, f)

    def add(self, *lines, to=None):
        with open(to or self.record, "a", encoding="utf-8", newline="\n") as f:
            f.write("".join(lines))

    def fire(self, event, env=None, raw=None, **more):
        ev = dict({"hook_event_name": event, "session_id": SID, "transcript_path": self.record, "cwd": self.proj}, **more)
        e = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_PLUGIN_") and k not in ("BREATH_OFF", "BREATH_NO_STOP")}
        e.update({"CLAUDE_PLUGIN_DATA": self.data, "CLAUDE_PROJECT_DIR": self.proj}); e.update(env or {})
        r = subprocess.run([sys.executable, HOOK], input=raw if raw is not None else json.dumps(ev), capture_output=True, text=True, encoding="utf-8", env=e)
        self.code = r.returncode
        return r.stdout

    def state(self, helper=None):
        import glob
        name = "pace_" + SID[:12] + ("_" + helper[:12] if helper else "") + ".json"
        found = glob.glob(os.path.join(self.data, "projects", "*", name))
        if not found:
            return None
        with open(found[0], encoding="utf-8") as f:
            return json.load(f)

    def begin(self, env=None):
        """The person's first message, and the hook's first sight of the session (which counts its length and none of its work)."""
        self.add(person("Please write the report."))
        return self.fire("UserPromptSubmit", env=env)


class BreathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def session(self, **settings):
        return Session(self.tmp.name, **settings)

    # ---- the wording --------------------------------------------------------------------------------------------------------

    def test_three_wordings_exist_and_name_no_thing(self):
        for name in ("HINT", "FINISH", "PACE"):
            w = breath.wording(name)
            self.assertTrue(w.startswith("A pause"), name)
            self.assertIn("that is a fine answer too", w, name)          # leave to find nothing

    # ---- the time line ------------------------------------------------------------------------------------------------------

    def test_first_message_gets_the_time(self):
        s = self.session()
        out = s.fire("UserPromptSubmit", transcript_path=os.path.join(self.tmp.name, "not-yet.jsonl"))
        self.assertTrue(out.startswith("The clock: "))
        self.assertIn("just beginning", out)

    def test_time_line_counts_the_session(self):
        s = self.session()
        out = s.begin()
        self.assertIn("1 messages from the person", out)
        self.assertIn("0 tool results", out)

    def test_time_line_can_be_switched_off(self):
        s = self.session(clock=False)
        self.assertEqual(s.begin(), "")

    # ---- after a compaction -------------------------------------------------------------------------------------------------

    def test_pause_after_a_compaction_and_not_at_an_ordinary_start(self):
        s = self.session()
        self.assertEqual(s.fire("SessionStart", source="compact"), breath.wording("HINT"))
        self.assertEqual(s.fire("SessionStart", source="startup"), "")
        self.assertEqual(self.session_off_after_compact(), "")

    def session_off_after_compact(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        return Session(t.name, after_compact=False).fire("SessionStart", source="compact")

    # ---- mid-work -----------------------------------------------------------------------------------------------------------

    def test_no_pause_before_the_interval(self):
        s = self.session(pace=2000); s.begin()
        s.add(step("a", 500))
        self.assertEqual(s.fire("PostToolUse"), "")

    def test_pause_mid_work_once_the_interval_is_passed(self):
        s = self.session(pace=2000); s.begin()
        s.add(step("a", 3000))
        out = json.loads(s.fire("PostToolUse"))
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], breath.wording("PACE"))
        self.assertEqual(out["systemMessage"], "breath · mid-work")
        b = s.state()["breaths"]
        self.assertEqual(len(b), 1)
        self.assertEqual((b[0]["block"], b[0]["why"], b[0]["window"]), ("PACE", "load", 1200))
        s.add(step("b", 10))                                             # the count starts again after a pause
        self.assertEqual(s.fire("PostToolUse"), "")

    def test_mid_work_off_gives_it_at_the_stop_instead(self):
        s = self.session(pace=2000, mid_work=False); s.begin()
        s.add(step("a", 3000))
        self.assertEqual(s.fire("PostToolUse"), "")
        out = json.loads(s.fire("Stop"))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], breath.wording("HINT"))   # fewer than three steps: after talk

    def test_a_session_met_part_way_counts_none_of_its_earlier_work(self):
        s = self.session(pace=2000)
        s.add(person("Please write the report."), step("a", 9000), step("b", 9000))   # all of this before the plugin first saw the session
        self.assertEqual(s.fire("PostToolUse"), "")
        self.assertEqual(s.state()["work"], 0)

    # ---- the interval tunes itself ------------------------------------------------------------------------------------------

    def paused(self, **settings):
        s = self.session(pace=2000, **settings); s.begin()
        s.add(step("a", 3000)); self.assertTrue(s.fire("PostToolUse"))
        return s

    def test_after_a_pause_that_found_nothing_the_next_waits_longer(self):
        s = self.paused()
        s.add(says("I looked. Nothing needs changing."), *[step("n%d" % i) for i in range(4)])
        s.fire("PostToolUse")
        st = s.state()
        self.assertIs(st["breaths"][0]["yield"], False)
        self.assertEqual(round(st["interval"]), 3000)

    def test_after_a_pause_that_found_something_the_next_comes_sooner(self):
        s = self.paused()
        s.add(says("One count in entry 3 is wrong. Fixing it."), *[step("f%d" % i) for i in range(4)])
        s.fire("PostToolUse")
        st = s.state()
        self.assertIs(st["breaths"][0]["yield"], True)
        self.assertIs(st["breaths"][0]["told"], True)
        self.assertEqual(round(st["interval"]), 1340)

    def test_the_interval_stays_between_half_and_eight_times_the_start(self):
        s = self.session(pace=2000); s.begin()
        for n in range(12):                                              # twelve pauses in a row that find nothing
            s.add(step("big%d" % n, 40000)); self.assertTrue(s.fire("PostToolUse"), n)
            s.add(says("Looked again (%d). Nothing needs changing." % n), *[step("s%d_%d" % (n, i)) for i in range(4)])
            s.fire("PostToolUse")
        self.assertEqual(round(s.state()["interval"]), 16000)
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        s = Session(t.name, pace=2000); s.begin()
        for n in range(6):                                               # six in a row that find something
            s.add(step("big%d" % n, 40000)); self.assertTrue(s.fire("PostToolUse"), n)
            s.add(says("Found a wrong label (%d). Fixing it." % n), *[step("s%d_%d" % (n, i)) for i in range(4)])
            s.fire("PostToolUse")
        self.assertEqual(round(s.state()["interval"]), 1000)

    def test_the_word_rule_for_a_find(self):
        for text in ("One gap: decks for the other projects are deferred, and I'll say so at the end.",
                     "The append failed, so the file has only sections 01-10.",
                     "Two labels overstated what the file says. Fixing them.",
                     "Nothing else stands out, but the footnote on slide 4 is wrong.",
                     "I found nothing wrong in the first ten, but entry 12 has a wrong year."):
            self.assertTrue(breath.found_said(text), text)
        for text in ("I looked. Nothing needs changing.", "I checked the plan against what you asked; it still holds.",
                     "Found nothing wrong.", "No errors in the last batch.", ""):
            self.assertFalse(breath.found_said(text), text)

    # ---- at a stop ----------------------------------------------------------------------------------------------------------

    def test_finish_option_gives_the_finish_wording_after_real_work(self):
        s = self.session(finish=True); s.begin()
        s.add(step("a"), step("b"), step("c"), says("Done. The report is in report.md."))
        out = json.loads(s.fire("Stop"))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], breath.wording("FINISH"))
        self.assertEqual(out["systemMessage"], "breath · before finishing")
        self.assertEqual(s.state()["breaths"][0]["why"], "finish")

    def test_finish_option_leaves_a_short_answer_alone(self):
        s = self.session(finish=True); s.begin()
        s.add(step("a"), says("It is in report.md."))
        self.assertEqual(s.fire("Stop"), "")

    def test_no_second_pause_while_the_first_is_being_answered(self):
        s = self.session(finish=True); s.begin()
        s.add(step("a"), step("b"), step("c"))
        self.assertEqual(s.fire("Stop", stop_hook_active=True), "")

    def test_a_session_met_at_its_first_message_has_its_first_step_counted(self):
        s = self.session(finish=True)
        s.fire("UserPromptSubmit")                                                           # before any record exists, as in a new session
        s.add(person("Write three files, then one line of JSON."), step("a"), step("b"), step("c"), says('{"status": "done"}'))
        s.fire("PostToolUse")
        out = json.loads(s.fire("Stop"))                                                     # all three steps are its own: this is a finish
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], breath.wording("FINISH"))

    def test_at_stop_off_never_wakes_the_model_as_it_stops(self):
        s = self.session(pace=2000, finish=True, at_stop=False); s.begin()
        s.add(step("a", 900), step("b", 900), step("c", 900), says('{"status": "done"}'))    # past the interval, after real work, finish on
        self.assertEqual(s.fire("Stop"), "")
        self.assertEqual(s.state()["breaths"], [])
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        s = Session(t.name, pace=2000, at_stop=False); s.begin()
        s.add(step("a", 3000))
        self.assertTrue(s.fire("PostToolUse"))                                               # mid-work pauses still come

    def test_no_stop_for_one_process(self):
        s = self.session(pace=2000, finish=True); s.begin()
        s.add(step("a", 900), step("b", 900), step("c", 900), says('{"status": "done"}'))
        self.assertEqual(s.fire("Stop", env={"BREATH_NO_STOP": "1"}), "")
        self.assertTrue(s.fire("Stop"))                                                      # without it, the same stop is met

    def test_summary_line_is_for_the_person(self):
        s = self.session(finish=True, summary=True); s.begin()
        s.add(step("a"), step("b"), step("c"))
        out = json.loads(s.fire("Stop"))
        self.assertIn("breath · this session: 1 pause, 0 found something", out["systemMessage"])

    # ---- helpers (subagents) ------------------------------------------------------------------------------------------------

    def test_a_helper_is_paced_by_its_own_work(self):
        s = self.session(pace=2000); s.begin()
        helper = os.path.join(self.tmp.name, "helper.jsonl")
        s.add(person("Digest files 01 to 10.", isSidechain=True), to=helper)
        s.fire("PostToolUse", agent_id="helper-one", agent_transcript_path=helper)          # the hook's first sight of the helper
        s.add(step("h1", 3000, isSidechain=True), to=helper)
        s.add(step("h1", 3000, isSidechain=True))                                           # the main record may hold the helper's steps too
        out = json.loads(s.fire("PostToolUse", agent_id="helper-one", agent_transcript_path=helper))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], breath.wording("PACE"))
        self.assertEqual(len(s.state(helper="helper-one")["breaths"]), 1)
        self.assertEqual(s.fire("PostToolUse"), "")                                         # the main conversation did none of that work
        self.assertEqual((s.state()["work"], s.state()["breaths"]), (0, []))

    def test_helpers_can_be_left_out(self):
        s = self.session(pace=2000, subagents=False); s.begin()
        helper = os.path.join(self.tmp.name, "helper.jsonl")
        s.add(person("Digest files 01 to 10.", isSidechain=True), to=helper)
        s.fire("PostToolUse", agent_id="helper-one", agent_transcript_path=helper)
        s.add(step("h1", 3000, isSidechain=True), to=helper)
        self.assertEqual(s.fire("PostToolUse", agent_id="helper-one", agent_transcript_path=helper), "")

    def test_handback_counts_work_coming_back_and_not_a_launch(self):
        s = self.session(pace=2000, handback=0.5); s.begin()
        s.add(step("launch"))
        s.fire("PostToolUse", tool_name="Agent", tool_response={"status": "async_launched", "isAsync": True})
        self.assertEqual(s.state().get("handbacks", 0), 0)
        s.add(step("ran"))
        s.fire("PostToolUse", tool_name="Agent", tool_response={"status": "completed"})
        st = s.state()
        self.assertEqual(st["handbacks"], 1)
        self.assertGreaterEqual(st["work"], 1000)                                           # half an interval added to the lead's count
        s.add(person("<task-notification>\n<task-id>abc123</task-id>\n<status>completed</status>\n</task-notification>"))
        s.fire("PostToolUse"); s.fire("PostToolUse")                                        # the same notice read twice is one hand-back
        self.assertEqual(s.state()["handbacks"], 2)

    # ---- off, and never in the way ------------------------------------------------------------------------------------------

    def test_off_switches(self):
        s = self.session(pace=2000); s.begin()
        s.add(step("a", 3000))
        self.assertEqual(s.fire("PostToolUse", env={"BREATH_OFF": "1"}), "")
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        s = Session(t.name, pace=2000, off=True)
        self.assertEqual(s.begin(), "")

    def test_plugin_options_arrive_from_the_environment_and_the_project_file_wins(self):
        option = {"CLAUDE_PLUGIN_OPTION_PACE": "2000"}                                      # as set with the plugin's own options
        s = self.session(); s.begin(env=option)
        s.add(step("a", 3000))
        self.assertTrue(s.fire("PostToolUse", env=option))
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        s = Session(t.name, pace=50000); s.begin(env=option)
        s.add(step("a", 3000))
        self.assertEqual(s.fire("PostToolUse", env=option), "")

    def test_a_broken_event_never_breaks_the_session(self):
        s = self.session()
        self.assertEqual(s.fire("PostToolUse", raw="this is not json"), "")
        self.assertEqual(s.code, 0)
        self.assertEqual(s.fire("PostToolUse", transcript_path=None), "")
        self.assertEqual(s.code, 0)


if __name__ == "__main__":
    unittest.main()
