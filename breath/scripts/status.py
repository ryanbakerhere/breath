"""What Breath has done: every pause given, when, how large the window was, and whether it found anything.

  python status.py <project folder>          pauses recorded for that project
  python status.py --all                     every project the plugin's data folder knows (needs CLAUDE_PLUGIN_DATA, or --data <folder>)
"""
import glob, hashlib, json, os, sys

KINDS = {"PACE": "mid-work", "FINISH": "before finishing", "HINT": "at a stop"}


def show(folder, label):
    files = sorted(glob.glob(os.path.join(folder, "pace_*.json")), key=os.path.getmtime)
    if not files:
        return False
    print(label)
    for f in files:
        try:
            st = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        b = st.get("breaths", []); who = os.path.basename(f)[5:-5]
        if "_" in who and not b:                                         # a helper that was never given a pause: not worth a line
            continue
        name = ("helper " + who.split("_")[1] + " of session " + who.split("_")[0]) if "_" in who else "session " + who
        print(f"  {name}: {len(b)} pauses; found something in {sum(1 for x in b if x.get('yield'))}; work since the last one {st.get('work', 0):,} of {round(st.get('interval', 0)):,}")
        for x in b:
            y = "found something" if x.get("yield") else "nothing" if "yield" in x else "(not read yet)"
            print(f"     {x.get('t', '')}  {KINDS.get(x.get('block'), x.get('event', '')):16s}  window {(x.get('window') or 0) // 1000:>4}K  after {x.get('work', 0):>7,} characters of its own work  -> {y}")
    return True


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    data = (a[a.index("--data") + 1] if "--data" in a else None) or os.environ.get("CLAUDE_PLUGIN_DATA")
    if "--all" in a:
        dirs = sorted(glob.glob(os.path.join(data, "projects", "*"))) if data else []
        if not any([show(d, open(os.path.join(d, "project.txt"), encoding="utf-8").read().strip() if os.path.exists(os.path.join(d, "project.txt")) else d) for d in dirs]):
            print("no pauses recorded" + ("" if data else " (the plugin's data folder is not known here: pass --data <folder>)"))
        sys.exit()
    proj = os.path.abspath(next((x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] != "--data")), "."))
    places = [os.path.join(proj, ".claude", "breath")]
    if data:
        places.append(os.path.join(data, "projects", hashlib.sha1(os.path.normcase(proj).encode("utf-8")).hexdigest()[:12]))
    if not any([show(p, proj) for p in places]):
        print("no pauses recorded for", proj)
