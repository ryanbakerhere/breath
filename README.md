# Breath

A Claude Code plugin that gives the model a pause with nothing in it, at moments picked from outside.

Deep in long work a model narrows onto what is in front of it. Things said earlier are still in its window and stop steering it:
a rule said once, a change mentioned in passing, a detail it filled in from memory and never checked. Most fixes hand the model
more content (the rules again, a summary, another model's review). Breath hands it a moment. The pause names nothing. It says, in
a few plain sentences, that this is a moment to let the whole conversation come back and to hold what was made up against it, and
that finding nothing is a fine answer. The model does the looking itself, with what it already has.

**It is for thoroughness, not review.** A review brings a second pair of eyes. Breath lets the first pair finish looking. It adds
no view the model does not have, calls no second model, and does not make a model right.

## What it looked like in use

One evening of real work: a large task handed to a session that gave it to nine helpers, with nobody watching most of them.
Fifteen pauses were given. After six of them the model named a real thing in one line and went to fix it: a gap between its plan
and the request, a wrong claim in a footnote, wording that overstated, a label that overstated, a link on the wrong slide. After
four it said in a line that it had looked and was on track. After five it said nothing and went on. Nobody asked for any of it.
(The six are the model's own lines; the fixes themselves were not checked afterwards.)

This is what the person sees when a pause is given, under a tool step:

```
PostToolUse:Bash says: breath · mid-work
```

and the model's next words in that session were: "I checked the plan against what you asked. One gap: …"

Everything else below was measured on made-up tasks. The whole record, with the tests that failed, is in [RESULTS.md](RESULTS.md).

## When the pause is given

| moment | what happens |
|---|---|
| mid-work | The model's own work is counted (what it writes and the steps it takes). When that passes the interval, the pause is given between two steps. |
| at a stop | The same count, read as the model stops. After real work the wording asks it to end with its final output, whole, so a pipeline that reads the last message still gets it. |
| before finishing (optional) | With `finish` on, every time the model is about to stop after three or more steps. For pipeline stages. |
| after a compaction | The model that wakes up is given the pause once. |

The interval tunes itself. After a pause that found something, the next comes sooner. After one that found nothing, it waits
longer. It never comes closer than half the starting interval or further than eight times it. So it is a rhythm that backs off
when it is not needed, and not an alarm: nothing here knows the moment something slips.

Helpers (subagents) are paced each by its own work, apart from the main conversation.

Beside each of your messages the model is also shown one line with the time and how long the session has run. That line is not
part of the pause and can be switched off (`clock`).

## The words

The three wordings are in [`breath/wording.md`](breath/wording.md) and can be edited. This is the mid-work one, whole:

> A pause, mid-work. Not a correction, and not a sign that anything is wrong.
>
> Before your next step, take a moment. Notice what you have been leaning into. Let the rest of this come back to you: what was
> asked at the start, what was said in passing, what changed along the way, what you have stated without having looked.
>
> Hold what you have made so far up against all of it. If something wants looking at again, look at it. If something needs to be
> checked against the files, the tools, or the person's own words, go and check it.
>
> If nothing needs anything, that is a fine answer too: say in one line that you looked. Then carry on from where you were.

One rule keeps the wording what it is: it may name kinds of things and never a thing, and it must leave room to find nothing.
Telling the model what it dropped is a different tool. Here the model has to be the one that brings it back.

## Install

Needs Python 3.8 or later on the PATH as `python3` or `python`. No packages. Nothing is downloaded when it runs, nothing leaves
the machine, and no model is called by the plugin.

Inside a session, in one step (Claude Code 2.1.275 or later):

```
/plugin install breath --marketplace ryanbakerhere/breath
```

Or from a shell, in two:

```
claude plugin marketplace add ryanbakerhere/breath
claude plugin install breath@breath
```

Add `--scope project` or `--scope local` to the install line to keep it to one project.

To try it for one session from a clone of this repository:

```
claude --plugin-dir /path/to/this/repository/breath
```

**Windows.** The hook's command is written for a POSIX shell. It works where Claude Code runs hooks through Git Bash (it does when
Git for Windows is installed). On a Windows with no Git Bash it will not start.

**Do not install it twice.** If a project already runs these hooks some other way, both will fire.

## Settings

Five are the plugin's own options (`/plugin configure breath@breath` in a session). All of them can be set per project in a
file `.claude/breath.json`, which wins:

```json
{ "pace": 40000, "finish": true }
```

| setting | default | meaning |
|---|---|---|
| `pace` | 24000 | the starting interval, in characters of the model's own work (about 6,000 tokens) |
| `mid_work` | true | pauses between steps; `false` gives them at stops only |
| `finish` | false | also pause every time the model is about to stop after real work |
| `clock` | true | the time line beside each message |
| `subagents` | true | pace helpers too |
| `at_stop` | true | pauses at a stop; `false` never wakes the model as it stops, and mid-work pauses still come (project file only) |
| `after_compact` | true | the pause after a compaction (project file only) |
| `handback` | 0 | each time a helper hands its work back, add this share of the interval to the main conversation's count (0.5 was tried); for a main conversation that only coordinates (project file only) |
| `summary` | false | at a stop, one line for you: how many pauses this session, how many went to helpers, how many found something (project file only) |
| `skip_small` | false | give no pauses to a small model, one whose name contains "haiku" (project file only) |
| `after_remark` | false | a pause two steps after you speak mid-work; built, tried, and it changed no outcome (project file only) |
| `off` | false | switch it off for this project (project file only) |

Use `true` and `false`, not quoted words.

## In a pipeline

A stage whose last message is its output, say a line of JSON the next stage reads, has three choices.

- **Let it be met at its stop.** With `finish` on, the pause before finishing ends "end with your final output, whole, as you
  would have given it". In every test run the model did: it looked, mended what it found, and gave its output again. The stage
  takes one more turn.
- **Never wake it at its stop.** Set `at_stop` to `false` in the project's file, or `BREATH_NO_STOP=1` in that one process's
  environment. Mid-work pauses still come; the stop is left alone and the first output is the output.
- **Switch it off for that process.** `BREATH_OFF=1` in the environment: no pauses of any kind.

One case to know if stops are left on without `finish`: a stage that passes the interval in fewer than three steps is given the
short wording at its stop, and that wording does not ask for the output again. For a stage like that, turn stops off. (This is
from reading the code. It has not been seen in a run.)

## See what it did

```
python breath/scripts/status.py /path/to/project --data ~/.claude/plugins/data/breath-breath
python breath/scripts/status.py --all --data ~/.claude/plugins/data/breath-breath
```

(`breath-breath` is the data folder of an install from this marketplace; loaded with `--plugin-dir` it is `breath-inline`. On
Windows the folder is `%USERPROFILE%\.claude\plugins\data\breath-breath`.)

Every pause: when, mid-work or at a stop, how large the window was, and whether it found anything. Helpers' pauses are listed
too; they do not show on your screen while they happen.

## What it reads and keeps

To count the model's work the hook reads the session's record, the file Claude Code already keeps on your disk, and each
helper's record the same way. The first time it meets a session that is already under way it reads up to the last 50 MB of the
record, once; after that, only what the file has gained since it last looked. It keeps one small state file a session under the
plugin's data folder (or, where Claude Code names none, in `.claude/breath/` inside the project): counts, times, the size of the
window at each pause, whether each pause found something, and the project's path. Until a pause's outcome
has been read it also holds the first 600 characters of what the model said after it. It writes nothing else and changes no
settings. If the hook itself fails it fails quietly: that pause is skipped and the session goes on untouched. If your workplace has a policy about tools that read session records, check it first.

## What has been measured

All of it in November 2026, on one machine, with Claude Haiku, Sonnet and Opus as Claude Code served them then. Apart from the
evening of real use above, every number is from a made-up task. Counts are small: three to six runs an arm is usual. Each test's
guess was written down before it ran, and many of the guesses were wrong; [RESULTS.md](RESULTS.md) has them.

**What the pause brings back**

- A buried conflict (a rule changed in passing, many turns earlier) was raised by the model after the pause in 6 conversations of
  6, and after an empty turn in 1 of 6. Nothing about the conflict was told to it.
- Six settings said once came back into view, unasked and all current, after the pause at four window sizes up to 857,000 tokens.
  After an empty turn, none did. (Asked outright, the model had them right either way. What was measured is whether they came
  back into view by themselves.)
- After the pause a model went back over its own earlier answers and withdrew details it had made up, at four window sizes up to
  879,000 tokens. After an empty turn it never did. This is one conversation read at four sizes.

**Before finishing a long piece of work** (a digest of forty files under "work only from what the file says")

- After the pause Sonnet found names it had added from outside the text in 3 runs of 3. It removed them in two; in the third the
  test's harness refused its edit, and it listed them and marked its output as needing attention. Opus went back and mended in 3
  runs of 3, and also corrected false statements in its own closing report. After a line that only held the output a moment:
  nothing, in 6 runs of 6.
- A later round found a limit. When the closing report itself holds claims that can be checked at a glance (counts, lists),
  Sonnet spent the pause there, often finding a real error in the report, and went back to the work in no run of ten. The finish
  wording now carries one more line ("Take it a part at a time…"), which sent it back to the work in four of ten. Opus went back
  to the work in three runs of four either way; with that line in the wording it took out 61% of what it had made up, and
  with the wording as it was before, 26%.

**Mid-work**

- The pause goes to the work. Sonnet went back to entries it had already written in six long runs of six (after half of the
  pauses), Opus in three of four. Several pauses found a write that had silently failed.
- Half to two thirds of the mid-work pauses draw no visible reply: the model goes straight on. From outside it cannot be told
  whether it looked.
- Between pauses the filling-in resumes. That is the case for a rhythm over a single pause.

**How hard the model looks decides how far the pause reaches**

On the same finished work, with only the effort setting of the pause's own turn changed:

| effort of the pause's turn | Sonnet: made-up names removed | Opus: made-up names removed |
|---|---|---|
| low | 8% | 0% |
| medium | 26% | 18% |
| default | 24% | not run |
| high | 20% | 52% |
| xhigh | 52% | 61% |
| max | 81% | not read cleanly (see RESULTS.md) |

The pause is worth most at the two highest settings and little at low; across the middle the steps are not ordered. It also
costs most at the top: on Sonnet the pause's turn took a quarter of a minute at low and six to fifteen minutes at max.

**What it costs**

- In every run counted, the look made up nothing of its own.
- It over-corrects a little. In most rounds one removal in eight to eighteen took out something the source did support,
  usually a first name the model decided to shorten; at max effort it was one in seven or eight.
- A pause is 100 to 180 words. One that finds nothing costs one short line back. The hook itself took about a tenth of a second
  at each step and stop on the test machine.
- A small model gets little from it: Haiku changed almost nothing after a pause.

**A main conversation that only coordinates** does little work of its own by this count and is paused rarely. With `handback`
set, a lead was paused as its helpers' work came back in four runs of four, and each time went and checked that work (mostly
what a command can check); without it, in none of four.

## What it does not do, and what was tried and dropped

- It does not know when something has slipped. Several ways of detecting that from outside were built and tested, and none
  earned a place in the plugin: reading the conversation by meaning, a small local model reading the work, a small local model
  learning the conversation as it went. The rhythm that backs off is what was left standing.
- It does not find everything. In a run where it goes back to the work it takes out about half to two thirds of what was made
  up in that run; in a run where it does not, nothing. Over all runs at default effort that came to a fifth to a quarter.
- After a compaction the pause is taken, costs a line, and does not stop the work: with a compaction forced mid-task or between
  two halves of a job, the model finished in 15 runs of 15, usually after one line saying it had looked. It has not been shown
  to change the work there. Nothing counted differed from runs handed nothing. (RESULTS.md, section 15.)
- On four real sessions, showing the model a reading of its own conversation beside the pause surfaced no more than the pause
  alone. (For plainly recalling things put off "for later", asking outright recalls more than the pause does. That is a
  different tool.)
- Telling the model it had "fallen asleep" was declined when a monitor said it. That wording is not in the plugin.
- A pause before agreeing with a person who pushes back showed nothing, because on the task tried the models did not give way.
- A pause right after the person speaks mid-work (`after_remark`) changed no outcome.

## Near this

Pausing before a finish is not new as a place: several tools review or gate at the Stop hook, and Anthropic's "think" tool gives
a model a step to consider what it has. What is particular here is what the pause says (nothing about content, with leave to
find nothing), who does the work (the model itself), and the timing (from outside, by the model's own load, tuned by what each
pause yields). The nearest research found is Ken Tsui's *Self-Correction Bench* (arXiv 2507.02778): models correct an error in
someone else's text and miss the same error in their own, and appending the single word "Wait" removes most of that gap.

## Tests

```
python -m unittest discover tests
```

Standard library only. They run the hook on made-up session records and call no model.

## Who made it

Breath is Ryan Baker's idea and design. It was built and tested with Claude (Anthropic) working under his direction: Claude wrote
the code, ran the tests and drafted this record; the idea, the design decisions and the rule the wording keeps are his.

The plugin (everything under `breath/`) and the tests are under Apache-2.0. This page and RESULTS.md are under CC BY 4.0. See
[LICENSE](LICENSE) and [NOTICE](NOTICE).
