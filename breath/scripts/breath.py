"""Breath: a pause with no content in it, given to a model working in Claude Code at a moment picked from outside.

Called by Claude Code with the event's JSON on stdin. Python's standard library only; nothing leaves the machine; no model is called.

  PostToolUse       mid-work: when the model's own work since its last pause has passed the interval, the pause is handed to it
                    between two steps (the PACE wording)
  Stop              the same at a stop (the FINISH wording after real work, the first wording after talk); and, if "finish" is set,
                    every time the model is about to stop after real work
  SessionStart      after a compaction the model that wakes is handed the first wording, once
  UserPromptSubmit  one line beside the person's message: the time, and how long and how much the session has been (not content)

The interval tunes itself: after a pause that found something the next comes sooner, after one that found nothing it waits longer
(never closer than half the starting interval, never further than eight times it).

Settings, all optional: a file `.claude/breath.json` in the project folder, for example {"pace": 40000, "finish": true}
  pace        24000   the starting interval, in characters of the model's own work (what it writes and the inputs of its steps)
  mid_work    true    pauses between steps (false: at stops only)
  finish      false   also pause every time the model is about to stop after at least three steps
  at_stop     true    pauses at a stop (false: never wake the model as it stops; mid-work pauses still come). For a stage
                      whose last message is its output
  after_compact true  the pause after a compaction
  clock       true    the time line beside each message
  subagents   true    helpers are paced too, each by its own work (false: the main conversation only)
  off         false   switch everything off for this project
  handback    0       each time a helper hands its work back, add this share of the interval to the main conversation's count
  summary     false   at a stop, one line for the person: how many pauses this session, how many to helpers, how many found something
  skip_small  false   no pause for a small model (one whose name holds "haiku")
  after_remark false  a pause two steps after the person speaks mid-work (tried; it changed no outcome)
The environment variable BREATH_OFF=1 switches it off for one process (a pipeline that must not be paused).
BREATH_NO_STOP=1 does the same for the pauses at a stop only, whatever the settings say.
State (one small file a session) is kept under the plugin's data folder when Claude Code names one, else in `.claude/breath/` in the project.
"""
import datetime, hashlib, json, os, re, sys, time

ROOT = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULTS = {"pace": 24000, "mid_work": True, "finish": False, "at_stop": True, "after_compact": True, "clock": True, "subagents": True, "off": False,
            # Added 2026-11-21, all off by default (they choose moments, or show the person what happened; none puts anything in the pause):
            "summary": False,       # at a stop, one line for the PERSON: how many pauses this session, how many to helpers, how many found something
            "handback": 0.0,        # each time a helper hands its work back, add this share of the interval to the main conversation's pressure
            "after_remark": False,  # a pause two steps after the person says something while the model is mid-work
            "skip_small": False}    # give no pause to a small model (one whose name holds "haiku")
NOTE = {"PACE": "breath · mid-work", "FINISH": "breath · before finishing", "HINT": "breath · at a stop"}
TAGS = re.compile(r"<system-reminder>.*?</system-reminder>|<local-command-[a-z]+>.*?</local-command-[a-z]+>|<command-[a-z]+>.*?</command-[a-z]+>", re.S)
SUMMARY = "This session is being continued from a previous conversation"


def wording(name):
    m = re.search(rf"<!--{name}-->(.*?)<!--/{name}-->", open(os.path.join(ROOT, "wording.md"), encoding="utf-8").read(), re.S)
    return m.group(1).strip() if m else ""


def settings(proj):
    """The defaults, then the plugin's own options (set with /plugin configure; they arrive as CLAUDE_PLUGIN_OPTION_<NAME>), then the
    project's file, which wins."""
    cfg = dict(DEFAULTS)
    for k, d in DEFAULTS.items():
        v = os.environ.get("CLAUDE_PLUGIN_OPTION_" + k.upper())
        if v is None or v == "":
            continue
        try:
            cfg[k] = (v.strip().lower() in ("1", "true", "yes", "on")) if isinstance(d, bool) else float(v)
        except Exception:
            pass
    for p in (os.path.join(proj, ".claude", "breath.json"), os.path.join(proj, ".claude", "breath", "config.json")):
        try:
            got = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        cfg.update({k: v for k, v in got.items() if k in DEFAULTS})
        break
    return cfg


def state_dir(proj):
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    d = os.path.join(data, "projects", hashlib.sha1(os.path.normcase(os.path.abspath(proj)).encode("utf-8")).hexdigest()[:12]) if data else os.path.join(proj, ".claude", "breath")
    os.makedirs(d, exist_ok=True)
    if data:
        where = os.path.join(d, "project.txt")
        if not os.path.exists(where):
            open(where, "w", encoding="utf-8").write(os.path.abspath(proj))
    return d


def new_state(size, base):
    """size: how large the session's record already is when it is first met. Zero means the session is met at its very first message,
    and all of its work is counted. A very long session met for the first time is read from its last 50 MB."""
    return {"pos": max(0, size - 50 * 2 ** 20), "prime": size > 0, "work": 0, "interval": base, "steps": 0, "seen": [], "after": None, "breaths": [],
            "t0": None, "t1": None, "users": 0, "replies": 0, "shown": 0, "last": None}


def text_of(c):
    if isinstance(c, str):
        return c
    return "\n".join(x.get("text", "") for x in c or [] if isinstance(x, dict) and x.get("type") == "text")


def handback(st, text):
    """Count one helper's hand-back once. The same notice can be recorded in two shapes (an attachment in a live session, a plain
    message in a headless one), so it is counted by the helper's id where the notice carries one."""
    m = re.search(r"<task-id>([^<]+)</task-id>", text[:600])
    if m:
        done = st.setdefault("handed", [])
        if m.group(1) in done:
            return
        done.append(m.group(1)); del done[:-200]
    st["handbacks"] = st.get("handbacks", 0) + 1


def scan(st, path):
    """Read what the session's record has gained since the last call. Counts the model's own work (for the pacing) and the session's
    length (for the time line). The first reading of a session that is already under way counts its length and none of its work."""
    with open(path, "rb") as f:
        f.seek(st["pos"]); chunk = f.read()
    cut = chunk.rfind(b"\n") + 1; st["pos"] += cut; seen = set(st["seen"]); prime = st.pop("prime", False)
    for line in chunk[:cut].decode("utf-8", "replace").splitlines():
        if '"type":"user"' not in line and '"type":"assistant"' not in line and '"queued_command"' not in line:
            continue
        try:
            o = json.loads(line)
        except Exception:
            continue
        if o.get("isSidechain") and st.get("main", True) or o.get("isMeta"):
            continue
        if o.get("type") == "attachment":                                # something that arrived WHILE the model was working
            a = o.get("attachment") or {}
            if a.get("type") == "queued_command" and not a.get("isMeta"):
                if a.get("commandMode") == "prompt":                     # the person spoke mid-work
                    st["remark"] = {"steps": 0}; st["users"] += 1
                elif a.get("commandMode") == "task-notification":        # a helper handed its work back
                    handback(st, str(a.get("prompt") or a.get("content") or ""))
            continue
        m = o.get("message") or {}; c = m.get("content"); ts = o.get("timestamp")
        if m.get("role") == "user":
            if isinstance(c, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
                st["shown"] += 1
            raw = text_of(c)
            if isinstance(c, str) or raw:
                st["steps"] = 0                                          # the person spoke (or a note arrived): steps are counted from here
            t = TAGS.sub("", raw).strip()
            if SUMMARY in t[:1500]:                                      # a compaction: the session's length is counted from here
                st.update({"t0": ts, "users": 0, "replies": 0, "shown": 0, "last": None})
            elif "<task-notification>" in raw[:400]:                    # a helper's hand-back, as a headless session records it
                handback(st, raw)
            elif t and not t.startswith("[SYSTEM NOTIFICATION") and "<task-notification>" not in t[:400]:
                st["users"] += 1
                if st["last"] == "model":
                    st["replies"] += 1
                st["last"] = "user"
            st["t0"] = st["t0"] or ts; st["t1"] = ts or st["t1"]
            continue
        if m.get("role") != "assistant" or not isinstance(c, list):
            continue
        st["t0"] = st["t0"] or ts; st["t1"] = ts or st["t1"]
        u = m.get("usage") or {}                                         # how large the window was when this was written (kept with each pause)
        w = sum((u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if w:
            st["window"] = w
        if m.get("model"):
            st["model"] = str(m["model"])
        for x in c:
            if not isinstance(x, dict) or x.get("type") not in ("text", "tool_use"):
                continue
            is_step = x["type"] == "tool_use"
            if not is_step and x.get("text", "").strip():
                st["last"] = "model"
            key = "u" + str(x.get("id")) if is_step else "t" + hashlib.sha1(x.get("text", "").encode("utf-8", "replace")).hexdigest()[:12]
            if key in seen:                                              # the record stores some things twice
                continue
            seen.add(key); st["seen"].append(key)
            n = len(json.dumps(x.get("input") or {})) if is_step else len(x.get("text", ""))
            st["work"] += n
            if is_step:
                st["steps"] += 1
                if st.get("remark") is not None:
                    st["remark"]["steps"] += 1
                if st["after"] is not None:
                    st["after"]["steps"] += 1
                    i = x.get("input") or {}; old, new = str(i.get("old_string") or ""), str(i.get("new_string") or "")
                    if x.get("name") == "Edit" and old and not new.startswith(old) and len(new) < 2 * len(old) + 80:
                        st["after"]["revised"] = st["after"].get("revised", 0) + 1      # a change to something already written, not an addition
            elif st["after"] is not None and st["after"]["steps"] <= 1:
                st["after"]["said"] += n                                 # what it said between the pause and its next step
                st["after"]["text"] = (st["after"].get("text", "") + " " + x.get("text", ""))[:600]
    st["seen"] = st["seen"][-400:]
    if prime:
        st.update({"work": 0, "steps": 0, "after": None, "remark": None, "handbacks": 0})


# What a model says in its one line after a pause, read for whether it FOUND something. In the first long real session six pauses of
# fifteen found something, each said in one short line and mended by some other route, and a reading by length and edits alone took
# all fifteen for "nothing". A plain word rule, English only; it tunes the rhythm and nothing else, so a wrong reading costs a pause
# a little early or a little late.
_NOTHING = re.compile(r"\b(nothing|no (changes?|fix(es)?|issues?|problems?|errors?))\b[^.;:!?\n]*?(?=\bbut\b|[.;:!?\n]|$)|still (holds?|on track|stands?|fits?)|"
                      r"everything (holds|checks out|is in order)|(found|find|see) nothing[^.;:!?\n]*?(?=\bbut\b|[.;:!?\n]|$)|nothing (was|is) (wrong|off|missing)|all (good|holds?|in order)|checks? out", re.I)
_FIND = re.compile(r"\bfix(es|ed|ing)?\b|\bwrong\b|\bgap\b|\bmistake|\berror|\bslips?\b|overstat|overclaim|imprecise|incorrect|inaccurate|\bmiss(ing|ed)\b|\bremov(e|ed|ing)\b|"
                   r"\bcorrect(ed|ing)\b|\bstale\b|never landed|\bfailed\b|did(n't| not) (land|hold|match)|doesn't (hold|match|fit)|\bfound (a|an|one|two|three|four|five|several|some|\d)|"
                   r"\b(one|two|three|a few|several) (things?|fix(es)?|slips?|problems?|issues?|bullets?|labels?|details?) ", re.I)


def found_said(text):
    return bool(_FIND.search(_NOTHING.sub(" ", text or "")))


def pace(ev, name, st, base, cfg):
    """Pressure builds with the model's own work since its last pause; past the interval, the pause is given at the next natural gap;
    the interval moves by what the pause yields. Returns the wording's name, or None."""
    a = st["after"]
    if a is not None and st["breaths"] and (a["steps"] >= 4 or name == "Stop"):
        last = st["breaths"][-1]                                         # the yield: at a stop it went and did something; mid-work, within its next four
        told = found_said(a.get("text", ""))                              # it said, in its line, that it found something
        y = (a["steps"] >= 1) if last.get("block") == "FINISH" else (a["steps"] >= 1 or a["said"] > 240 or told) if last["event"] == "Stop" \
            else (a.get("revised", 0) >= 1 or a["said"] > 240 or told)   # steps it changed something already written, or said more than a line
        if last.get("why") != "remark":                                  # a pause given for a remark was not given for load: it does not tune the rhythm
            st["interval"] = min(base * 8, max(base / 2, st["interval"] * (0.67 if y else 1.5)))
        last.update({"said": a["said"], "revised": a.get("revised", 0), "told": told, "yield": y, "next_interval": round(st["interval"])}); st["after"] = None
    if cfg["skip_small"] and "haiku" in str(st.get("model") or "").lower():
        return None
    due = st["work"] >= st["interval"] and (cfg["at_stop"] if name == "Stop" else cfg["mid_work"])
    always = name == "Stop" and cfg["at_stop"] and cfg["finish"] and st["steps"] >= 3
    r = st.get("remark")                                                 # the person spoke while the model was mid-work: a pause two steps on,
    remark = bool(cfg["after_remark"] and r is not None and r["steps"] >= 2 and name == "PostToolUse")   # while what was said is still near
    if name == "Stop":
        st["remark"] = None                                              # the turn is over; what was said mid-work is the stop's to hold now
    if st["after"] is None and (due or always or remark) and not ev.get("stop_hook_active"):
        which = "FINISH" if name == "Stop" and st["steps"] >= 3 else "HINT" if name == "Stop" else "PACE"   # after real work; after talk; mid-work
        st["breaths"].append({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "event": name, "block": which, "work": st["work"], "interval": round(st["interval"]), "window": st.get("window"),
                              "why": ("handback" if st.get("from_handback") else "load") if due else "finish" if always else "remark"})
        st["from_handback"] = False
        st["breaths"] = st["breaths"][-200:]; st["work"] = 0; st["after"] = {"said": 0, "steps": 0}; st["remark"] = None
        return which
    return None


def session_counts(folder, sid12):
    """Every pause of one session, the helpers' among them: (pauses, of which to helpers, found something)."""
    import glob
    n = helpers = found = 0
    for f in glob.glob(os.path.join(folder, "pace_" + sid12 + "*.json")):
        try:
            b = json.load(open(f, encoding="utf-8")).get("breaths", [])
        except Exception:
            continue
        n += len(b); found += sum(1 for x in b if x.get("yield")); helpers += len(b) if "_" in os.path.basename(f)[5 + len(sid12):-5] else 0
    return n, helpers, found


def clock_line(st):
    stamp = lambda s: datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone() if s else None
    try:
        t0, t1 = stamp(st.get("t0")), stamp(st.get("t1")); mins = int((t1 - t0).total_seconds() // 60) if t0 and t1 else 0
    except Exception:
        mins = 0
    now = datetime.datetime.now().astimezone()
    return (f"The clock: {now:%A %Y-%m-%d %H:%M}. This session since its last compaction (or its start): {mins} minutes, {st['users']} messages from the person, "
            f"{st['replies'] + (st['last'] == 'model')} replies from you, {st['shown']} tool results.")


def main():
    ev = json.load(sys.stdin)
    name, path = ev.get("hook_event_name"), ev.get("transcript_path")
    if os.environ.get("BREATH_OFF") == "1":
        return
    proj = os.environ.get("CLAUDE_PROJECT_DIR") or ev.get("cwd") or "."
    cfg = settings(proj)
    if os.environ.get("BREATH_NO_STOP") == "1":                          # this process's last message is its output: never wake it at its stop
        cfg["at_stop"] = False
    if cfg["off"]:
        return
    out = lambda o: (sys.stdout.reconfigure(encoding="utf-8"), sys.stdout.write(o if isinstance(o, str) else json.dumps(o)))
    if name == "SessionStart":
        if ev.get("source") == "compact" and cfg["after_compact"]:
            out(wording("HINT"))
        return
    if not path or not os.path.exists(path):
        if name == "UserPromptSubmit":                                   # the first message of a session: there is no record yet
            if ev.get("session_id"):                                     # met from its very first message: its first step is its own work too
                first = os.path.join(state_dir(proj), "pace_" + str(ev.get("session_id"))[:12] + ".json")
                if not os.path.exists(first):
                    json.dump(new_state(0, float(cfg["pace"])), open(first, "w", encoding="utf-8"))
            if cfg["clock"]:
                out(f"The clock: {datetime.datetime.now().astimezone():%A %Y-%m-%d %H:%M}. This session is just beginning.")
        return
    who = str(ev.get("session_id"))[:12]; agent = ev.get("agent_id"); main_session = True
    if agent and name in ("PostToolUse", "Stop", "SubagentStop"):
        # a helper's step arrives under the main session's id: a helper is paced by ITS OWN work, read from its own record, with its own count
        cands = [ev.get("agent_transcript_path"), os.path.join(os.path.dirname(path), str(ev.get("session_id")), "subagents", f"agent-{agent}.jsonl")]
        path = next((c for c in cands if c and os.path.exists(c)), None)
        if not path or not cfg["subagents"]:
            return
        who += "_" + str(agent)[:12]; main_session = False
    sp = os.path.join(state_dir(proj), "pace_" + who + ".json"); base = float(cfg["pace"])
    try:
        st = json.load(open(sp, encoding="utf-8"))
    except Exception:
        st = new_state(os.path.getsize(path), base)
    st["main"] = main_session
    before = st.get("handbacks", 0)
    scan(st, path)
    tr = ev.get("tool_response")
    if main_session and name == "PostToolUse" and ev.get("tool_name") in ("Agent", "Task") and isinstance(tr, dict) and tr.get("status") == "completed" and not tr.get("isAsync"):
        st["handbacks"] = st.get("handbacks", 0) + 1                     # a helper that ran in the FOREGROUND has just handed its work back (its result
        # says status "completed"). A helper sent to the background answers at once with status "async_launched": that is its LAUNCH, and
        # its hand-back arrives later as a queued notification, counted in scan(). Two earlier forms counted launches and paused the lead
        # as it sent its helpers out (2026-11-21; the shapes were read from a probe of the hook's own input).
    if main_session and cfg["handback"] and st.get("handbacks", 0) > before:
        st["work"] += float(cfg["handback"]) * st["interval"] * (st["handbacks"] - before)   # work done on its behalf adds to its pressure
        st["from_handback"] = True
    give = None
    if name in ("PostToolUse", "Stop", "SubagentStop"):
        which = pace(ev, "Stop" if name == "SubagentStop" else name, st, base, cfg)
        if which:
            give = {"hookSpecificOutput": {"hookEventName": name, "additionalContext": wording(which)}, "systemMessage": NOTE[which]}
    elif name == "UserPromptSubmit" and cfg["clock"]:
        give = clock_line(st)
    json.dump(st, open(sp, "w", encoding="utf-8"))
    if name == "Stop" and main_session and cfg["summary"]:               # for the PERSON only: what the pauses of this session came to
        n, helpers, found = session_counts(os.path.dirname(sp), who)
        if n > st.get("told_person", 0):
            line = f"breath · this session: {n} pause{'s' if n != 1 else ''}" + (f" ({helpers} to helpers)" if helpers else "") + f", {found} found something"
            st["told_person"] = n; json.dump(st, open(sp, "w", encoding="utf-8"))
            if isinstance(give, dict):
                give["systemMessage"] = give["systemMessage"] + " | " + line
            else:
                give = {"systemMessage": line}
    if give:
        out(give)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                                               # a pause must never break the session it is given to
        try:
            sys.stderr.write(f"breath: {type(e).__name__}: {e}\n")
        except Exception:
            pass
    sys.exit(0)
