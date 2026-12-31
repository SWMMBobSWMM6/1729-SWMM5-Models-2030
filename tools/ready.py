#!/usr/bin/env python3
"""Checks a model folder and prepares its pull request.

    python tools/ready.py models/my-model      run, check, write expected.json and pull-request.md
    python tools/ready.py --check              check every folder, change nothing (what GitHub runs)
    python tools/ready.py --check models/a     check some folders, change nothing
    python tools/ready.py --swmm6 PATH ...     also run OpenSWMM 6 and list where it differs

Needs Python 3.9 or later and `pip install -r tools/requirements.txt`, which brings EPA SWMM 5.2.4.
Results are read with EPA's own output library (in swmm-toolkit), never with a parser of our own.
"""
import argparse, hashlib, json, os, re, subprocess, sys, tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = "5.2.4"
MAX_KB = 1000          # a starter model is small enough to read
CONTINUITY = 5.0       # percent. Above it, model.json has to say why
SAME = 1e-3            # relative difference allowed between machines, for the same engine version
FLOOR = {"node_depth": 0.01, "link_flow": 0.01, "subcatchment_runoff": 0.01}  # in the model's own units: smaller peaks are noise
APART = 0.01           # SWMM6 peaks further than this from SWMM5 are listed
NEEDED = {"title": str, "question": str, "features": list, "source": str, "license": str, "by": str, "added": str}
SECTIONS = {"JUNCTIONS": "junctions", "OUTFALLS": "outfalls", "STORAGE": "storage", "DIVIDERS": "dividers", "CONDUITS": "conduits", "PUMPS": "pumps",
            "ORIFICES": "orifices", "WEIRS": "weirs", "OUTLETS": "outlets", "SUBCATCHMENTS": "subcatchments", "LID_USAGE": "lid_usages",
            "POLLUTANTS": "pollutants", "AQUIFERS": "aquifers"}


# ---------------------------------------------------------------- the engines
def _child(inp, rpt, out):
    from swmm.toolkit import solver
    try:
        solver.swmm_run(inp, rpt, out)
    except Exception as e:  # the report says more than the exception does
        print(e, file=sys.stderr); sys.exit(3)


def run(inp, folder, exe=None, name="a", timeout=300):
    """Runs one engine in a process of its own, so a crash or an endless loop is a finding and not the end of the check."""
    rpt, out = Path(folder) / f"{name}.rpt", Path(folder) / f"{name}.out"
    cmd = [exe, str(inp), str(rpt), str(out)] if exe else [sys.executable, str(Path(__file__).resolve()), "--child", str(inp), str(rpt), str(out)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, cwd=Path(inp).parent)
    except subprocess.TimeoutExpired:
        return rpt, out, [f"the engine didn't finish within {timeout} seconds"]
    text = rpt.read_text(errors="replace") if rpt.exists() else ""
    errors = [" ".join(e.split()) for e in re.findall(r"^\s*ERROR \d+:.*", text, re.M)]
    if p.returncode and not errors:
        errors = [f"the engine stopped with code {p.returncode}. {p.stderr.strip()[-200:]}"]
    if not errors and not out.exists():
        errors = ["the engine wrote no results"]
    return rpt, out, errors


def continuity(rpt):
    """The continuity errors in percent, by the name of their table in the report."""
    found, table = {}, None
    for line in Path(rpt).read_text(errors="replace").splitlines():
        m = re.match(r"\s+(Runoff Quantity|Runoff Quality|Groundwater|Flow Routing|Quality Routing|LID \w+) Continuity", line)
        if m: table = m[1]
        m = re.match(r"\s+Continuity Error \(%\)[ .]+(.*)", line)
        if m and table:
            found[table] = max((float(v) for v in m[1].split()), key=abs); table = None
    return found


def peaks(out):
    """The largest value of each element over all reporting periods, read by EPA's output library."""
    from swmm.toolkit import output, shared_enum as e
    h = output.init(); output.open(h, str(out))
    try:
        subs, nodes, links = output.get_proj_size(h)[:3]
        n = output.get_times(h, e.Time.NUM_PERIODS)
        def top(kind, count, series, attribute, size):
            return {output.get_elem_name(h, kind, i): max((size(v) for v in series(h, i, attribute, 0, n - 1)), default=0.0) for i in range(count)}
        return {"periods": n,
                "node_depth": top(e.ElementType.NODE, nodes, output.get_node_series, e.NodeAttribute.INVERT_DEPTH, float),
                "link_flow": top(e.ElementType.LINK, links, output.get_link_series, e.LinkAttribute.FLOW_RATE, abs),
                "subcatchment_runoff": top(e.ElementType.SUBCATCH, subs, output.get_subcatch_series, e.SubcatchAttribute.RUNOFF_RATE, float)}
    finally:
        output.close(h)


def apart(a, b, limit):
    """Where two sets of peaks differ by more than `limit` of the first one. Peaks under the floor in both are noise. A missing element always counts."""
    rows = []
    for kind, floor in FLOOR.items():
        for name in sorted(set(a[kind]) | set(b[kind])):
            x, y = a[kind].get(name), b[kind].get(name)
            if x is None or y is None: rows.append((kind, name, x, y, None))
            elif max(abs(x), abs(y)) >= floor and abs(x - y) > limit * max(abs(x), floor): rows.append((kind, name, x, y, (y - x) / max(abs(x), floor)))
    return sorted(rows, key=lambda r: -abs(r[4]) if r[4] is not None else -1e9)


# ---------------------------------------------------------------- reading a model
def sections(text):
    found, now = {}, None
    for line in text.splitlines():
        line = line.split(";")[0].strip() if not line.lstrip().startswith(";") else ""
        if line.startswith("["): now = line.strip("[]").upper(); found.setdefault(now, [])
        elif line and now: found[now].append(line.split())
    return found


def census(sec):
    """What the model holds, counted from the input file."""
    opts = {w[0].upper(): w[1].upper() for w in sec.get("OPTIONS", []) if len(w) > 1}
    counts = {v: len(sec[k]) for k, v in SECTIONS.items() if sec.get(k)}
    if "conduits" in counts: counts["shapes"] = sorted({w[1].upper() for w in sec.get("XSECTIONS", []) if len(w) > 1})
    rules = sum(1 for w in sec.get("CONTROLS", []) if w[0].upper() == "RULE")
    if rules: counts["control_rules"] = rules
    return {"flow_units": opts.get("FLOW_UNITS", "CFS"), "routing": opts.get("FLOW_ROUTING", "KINWAVE"), **counts}


def fingerprint(text):
    """The same for two copies of a model whose comments, title, map or spacing differ."""
    skip = {"TITLE", "MAP", "COORDINATES", "VERTICES", "POLYGONS", "SYMBOLS", "LABELS", "BACKDROP", "TAGS", "REPORT", "PROFILES"}
    parts = [f"[{k}]" + "|".join(" ".join(w).upper() for w in v) for k, v in sorted(sections(text).items()) if k not in skip and v]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def quoted_files(text):
    """Every file that the model reads or writes."""
    lines = [l for l in text.splitlines() if not l.lstrip().startswith(";")]
    return [a or b for l in lines for a, b in re.findall(r'(?:\bFILE\s+|^\s*(?:USE|SAVE)\s+\S+\s+)(?:"([^"]+)"|(\S+))', l, re.I) if "[" not in l and not l.lstrip().startswith("$") and "DATA FILE" not in l.upper()]


def in_repository(path):
    """Whether a file is in this repository, also when it wasn't downloaded. Without Git there is no telling, so the answer is yes."""
    if (ROOT / path).exists(): return True
    try: p = subprocess.run(["git", "ls-tree", "--name-only", "HEAD", "--", path], cwd=ROOT, capture_output=True, text=True)
    except OSError: return True
    return p.returncode != 0 or bool(p.stdout.strip())


# ---------------------------------------------------------------- the check
def check(folder, write=False, swmm6=None):
    """Returns (problems, notes, facts). A problem has to be fixed. A note is for the reader."""
    folder, bad, note = Path(folder).resolve(), [], []
    if not folder.is_dir(): return [f"there is no folder {folder.name}"], [], {}
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", folder.name): bad.append("name the folder with small letters, digits and single dashes, such as extran4-weir")
    inp, about = folder / "model.inp", folder / "model.json"
    if not inp.exists() or not about.exists(): return bad + ["a model needs model.inp and model.json"], [], {}
    try: j = json.loads(about.read_text(encoding="utf-8"))
    except ValueError as e: return bad + [f"model.json can't be read: {e}"], [], {}
    for k, kind in NEEDED.items():
        if not isinstance(j.get(k), kind) or not j.get(k): bad.append(f'model.json needs "{k}"')
    where = j.get("source") if isinstance(j.get("source"), str) else ""
    if where and not where.startswith("http") and "own work" not in where.lower() and not in_repository(where):
        bad.append(f'"source" is neither a web page, a file in this repository nor "Own work": {where}')
    if j.get("by", "").startswith("@"): bad.append('write "by" without the @')
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(j.get("added", ""))): bad.append('write "added" as 2026-12-31')
    size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) / 1024
    if size > MAX_KB: bad.append(f"the folder holds {size:,.0f} KB. The most is {MAX_KB} KB")
    for f in folder.iterdir():
        if f.suffix.lower() in (".out", ".rpt", ".hsf"): bad.append(f"{f.name} is a result. Leave it out, because the check makes it again")
    text = inp.read_text(encoding="utf-8", errors="replace")
    if re.search(r"[A-Za-z]:\\Users\\|/Users/|/home/", text): bad.append("model.inp names a folder on somebody's computer")
    if re.search(r"[\w.+-]{2,}@[\w-]+\.(com|org|net|edu|gov)\b", text): bad.append("model.inp has an email address")
    for f in quoted_files(text):
        if re.match(r"[A-Za-z]:|[\\/]", f) or not (folder / f).exists(): bad.append(f"model.inp uses {f}, which has to be in the folder and named without a path")
    sec = sections(text)
    if any(w[0].upper() == "SAVE" for w in sec.get("FILES", [])): bad.append("model.inp saves a file. Take the SAVE line out of [FILES], because a run may only write its results")
    known = {"model.inp", "model.json", "expected.json", "LESSONS.md", *quoted_files(text)}
    for f in folder.rglob("*"):
        if f.is_file() and f.relative_to(folder).as_posix() not in known and f.suffix.lower() not in (".out", ".rpt", ".hsf"): bad.append(f"nothing uses {f.name}")
    if bad: return bad, note, {}

    with tempfile.TemporaryDirectory() as t:
        rpt, out, errors = run(inp, t)
        if errors: return [f"EPA SWMM {ENGINE}: {e}" for e in errors], note, {}
        version = re.search(r"VERSION ([\d.]+)", rpt.read_text(errors="replace"))
        if not version or version[1] not in (ENGINE, ENGINE.rsplit(".", 1)[0]): bad.append(f"the engine says it is version {version and version[1]}, not {ENGINE}")
        _, again, _ = run(inp, t, name="b")
        if out.read_bytes() != again.read_bytes(): bad.append("two runs of the same model gave different results, so nothing can be compared with it")
        ce, top = continuity(rpt), peaks(out)
        warnings = sorted({" ".join(w.split()) for w in re.findall(r"^\s*WARNING \d+:.*", rpt.read_text(errors="replace"), re.M)})
        facts = {"census": census(sec), "continuity": ce, "warnings": warnings, "peaks": top}
        c = facts["census"]
        for kind, have in (("node_depth", sum(c.get(k, 0) for k in ("junctions", "outfalls", "storage", "dividers"))), ("link_flow", sum(c.get(k, 0) for k in ("conduits", "pumps", "orifices", "weirs", "outlets"))), ("subcatchment_runoff", c.get("subcatchments", 0))):
            if len(top[kind]) != have: bad.append(f"the results hold {len(top[kind])} of {have} for {kind}. Write SUBCATCHMENTS ALL, NODES ALL and LINKS ALL under [REPORT]")
        for k, v in ce.items():
            if abs(v) > CONTINUITY:
                if j.get("continuity_note"): note.append(f"{k} continuity is {v} %: {j['continuity_note']}")
                else: bad.append(f'{k} continuity is {v} %. Fix the model, or say why in "continuity_note"')
        if swmm6:
            r6, o6, errors = run(inp, t, exe=str(Path(swmm6).resolve()), name="six")
            if errors: facts["swmm6"] = {"errors": errors}; note += [f"OpenSWMM 6: {e}" for e in errors]
            else:
                p6 = peaks(o6); rows = apart(top, p6, APART); v6 = re.search(r"VERSION[ :]+([^\s)]+)", r6.read_text(errors="replace"))
                facts["swmm6"] = {"version": v6[1] if v6 else "unknown", "compared": sum(len(top[k]) for k in FLOOR), "apart": rows, "identical": not apart(top, p6, 0)}
    kept = folder / "expected.json"
    record = {"engine": f"EPA SWMM {ENGINE}", "census": facts["census"], "continuity": facts["continuity"], "warnings": warnings,
              "peaks": {k: ({n: round(v, 6) for n, v in top[k].items()} if k != "periods" else top[k]) for k in top}}
    if write: kept.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    elif not kept.exists(): bad.append(f"expected.json is missing. Run python tools/ready.py models/{folder.name}")
    else:
        was = json.loads(kept.read_text(encoding="utf-8")); rows = apart(was["peaks"], top, SAME)
        if rows: bad.append(f"{len(rows)} peaks differ from expected.json, most of all {rows[0][0]} of {rows[0][1]}: {rows[0][2]} is now {rows[0][3]}. If you meant to change the model, run python tools/ready.py models/{folder.name}")
        if was["census"] != facts["census"]: bad.append("the model holds something else than expected.json says. Run the command again")
    return bad, note, facts


def twins(folders):
    """Folders whose models are the same but for comments, title and map."""
    seen, found = {}, []
    for f in folders:
        p = Path(f) / "model.inp"
        if p.exists():
            k = fingerprint(p.read_text(encoding="utf-8", errors="replace"))
            if k in seen: found.append((seen[k], Path(f).name))
            seen.setdefault(k, Path(f).name)
    return found


def describe(folder, facts, note):
    """The text of the pull request."""
    folder = Path(folder); j = json.loads((folder / "model.json").read_text(encoding="utf-8")); c = facts["census"]; p = facts["peaks"]
    holds = ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in c.items() if isinstance(v, int))
    big = lambda kind: max(p[kind].items(), key=lambda t: t[1], default=None)
    s = f"## {j['title']}\n\n**Question it answers:** {j['question']}\n\n- **Holds:** {holds}. {c['flow_units']}, {c['routing']}.\n- **Source:** {j['source']}\n- **License:** {j['license']}\n"
    s += f"\n## Checked with EPA SWMM {ENGINE}\n\n" + "".join(f"- {k} continuity: {v} %\n" for k, v in facts["continuity"].items())
    for kind, unit in (("node_depth", "deepest node"), ("link_flow", "largest flow"), ("subcatchment_runoff", "largest runoff")):
        if big(kind): s += f"- {unit.capitalize()}: {big(kind)[0]}, {big(kind)[1]:.4g}\n"
    s += "- Two runs gave the same results, byte for byte\n" + "".join(f"- {w}\n" for w in facts["warnings"])
    if "swmm6" in facts:
        x = facts["swmm6"]; s += f"\n## OpenSWMM 6\n\n"
        if x.get("errors"): s += "".join(f"- {e}\n" for e in x["errors"])
        else: s += f"- Version {x['version']}: {len(x['apart'])} of {x['compared']} peaks are more than {APART:.0%} from SWMM5\n" + "".join(f"- {k} of {n}: {a} and {b}\n" for k, n, a, b, _ in x["apart"][:5])
    s += "".join(f"- Note: {n}\n" for n in note)
    return s + "\n## What this does not show\n\nContinuity and repeat runs say that the engine worked, not that the model matches a real place. No measured flows were compared.\n\n## AI use\n\nSay which AI you used and for what, or write \"none\".\n"


def main():
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows can't print a check mark otherwise
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0]); a.add_argument("folders", nargs="*"); a.add_argument("--check", action="store_true"); a.add_argument("--swmm6", default=os.environ.get("SWMM6"))
    o = a.parse_args()
    every = sorted(p for p in (ROOT / "models").iterdir() if p.is_dir()); folders = [Path(f) for f in o.folders] or every
    if not o.check and not o.folders: a.error("name a folder, such as models/extran4-weir, or add --check for all of them")
    try: import swmm.toolkit  # noqa: F401
    except ImportError: print("EPA SWMM isn't installed here. Run: pip install -r tools/requirements.txt"); return 2
    failed = 0
    for f in folders:
        bad, note, facts = check(f, write=not o.check, swmm6=o.swmm6)
        x = facts.get("swmm6", {})
        six = "" if not x else "  SWMM6: error" if x.get("errors") else f"  SWMM6: {'identical' if x['identical'] else str(len(x['apart'])) + ' of ' + str(x['compared']) + ' peaks over ' + format(APART, '.0%')}"
        print(("✗ " if bad else "✓ ") + Path(f).name + ("" if bad else "  " + ", ".join(f"{k} {v} %" for k, v in facts["continuity"].items()) + six))
        for b in bad: print("    " + b)
        for n in note: print("    ! " + n)
        failed += bool(bad)
        if not bad and not o.check:
            (ROOT / "pull-request.md").write_text(describe(f, facts, note), encoding="utf-8"); print("    The text for the pull request is in pull-request.md")
    same = twins(sorted(set(every) | {Path(f).resolve() for f in folders}))
    for x, y in same: print(f"✗ {y} is the same model as {x}")
    if failed or same: print("\nFix the lines above, then run it again."); return 1
    print("\nEverything passes."); return 0


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--child": _child(*sys.argv[2:])
    else: sys.exit(main())
