# Breath

A pause with no content in it, given to the model at moments picked from outside: mid-work by its own load, at a stop, and once
after a compaction. For thoroughness, not review. The pause names nothing, and finding nothing is a fine answer.

What it is, what was measured and what failed: https://github.com/ryanbakerhere/breath

```
/plugin install breath --marketplace ryanbakerhere/breath
```

## Files

| file | what it is |
|---|---|
| `hooks/hooks.json` | registers one script on four events: `PostToolUse`, `Stop`, `SessionStart` (after a compaction only), `UserPromptSubmit` |
| `scripts/breath.py` | the hook. Python's standard library only; calls no model; sends nothing off the machine |
| `scripts/status.py` | lists every pause given: when, where, how large the window was, whether it found anything |
| `wording.md` | the three wordings of the pause. Edit freely. One rule: name kinds of things and never a thing, and leave room to find nothing |

## Settings

Per project, in `.claude/breath.json`. The first five below are also the plugin's own options (`/plugin configure breath@breath`);
the project file wins. The rest are set in the project file only.

```json
{ "pace": 40000, "finish": true }
```

| setting | default | meaning |
|---|---|---|
| `pace` | 24000 | the starting interval, in characters of the model's own work (about 6,000 tokens) |
| `mid_work` | true | pauses between steps; `false` gives them at stops only |
| `finish` | false | also pause every time the model is about to stop after real work |
| `clock` | true | one line beside each message for the model: the time, and how long the session has run |
| `subagents` | true | pace helpers too, each by its own work |
| `at_stop` | true | pauses at a stop; `false` never wakes the model as it stops (mid-work pauses still come) |
| `after_compact` | true | the pause after a compaction |
| `handback` | 0 | each time a helper hands its work back, add this share of the interval to the main conversation's count |
| `summary` | false | at a stop, one line for you: how many pauses this session, how many to helpers, how many found something |
| `skip_small` | false | give no pauses to a model whose name contains "haiku" |
| `after_remark` | false | a pause two steps after you speak mid-work; tried, and it changed no outcome |
| `off` | false | switch it off for this project |

`BREATH_OFF=1` in the environment switches it off for one process. `BREATH_NO_STOP=1` switches off only the pauses at a stop,
for a pipeline stage whose last message is its output.

## See what it did

```
python scripts/status.py /path/to/project --data ~/.claude/plugins/data/breath-breath
python scripts/status.py --all --data ~/.claude/plugins/data/breath-breath
```

(`breath-breath` is the data folder of an install from this marketplace; loaded with `--plugin-dir` it is `breath-inline`. On
Windows the folder is `%USERPROFILE%\.claude\plugins\data\breath-breath`.)
