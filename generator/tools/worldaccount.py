"""Accounting of what a world's own data removes or changes of another world's content, in a mod build.

The base game keeps later content out of an earlier world through that world's own data: a trait lock (the Fleet
Commander in the Antiquity data, rule 2q) or a delete (the Squadron, Carrier and Aerodrome Commanders, which
base-standard defines and the Antiquity and Exploration data delete, rule 2r). The mod keeps each world's own data,
so such a change also hits the content that the joined tree brings in. Run this after a game patch or DLC to see
whether a new case appeared (the build's check named_absent_types stops only on a type that is named but absent).

For each world the mod's database load is replayed op by op (all DLC). Every Delete and Update of the game's own XML
data, and every row that a game SQL file removes from a content table, is recorded with the rows it touched. Then:

  Part 1, types: each type that another world's base data defines, that the mod's database of this world lacks,
    with the tables and GameEffects files of that database that still name it, and whether this world's own data
    deleted it. A content type (classification.py) that is deleted here and named is a problem.
  Part 2, rows: each content row touched by such an op whose key exists in another world's base data with other
    values. "restored" when the mod's final row equals that row (rule 2q). Most are world baselines of shared items
    (Palace yields, resource classes, Migrant moves): read them, they are not problems by themselves.

Usage (in generator/, after `python build_mod.py`):
    python tools/worldaccount.py [--mod <mod dir>] [--json <file>]
Exit code 0: no problem in part 1. 1: a content type that a world's own data deletes is still named (a rule like 2r
is missing). About 3 minutes.
"""
import argparse
import json
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import civ7data as c  # noqa: E402
import classification as cls  # noqa: E402

REPO = Path(__file__).resolve().parent.parent.parent
AGES = ("AGE_ANTIQUITY", "AGE_EXPLORATION", "AGE_MODERN")
AB = {"AGE_ANTIQUITY": "AQ", "AGE_EXPLORATION": "EX", "AGE_MODERN": "MO"}
TOKEN = re.compile(r"[A-Z][A-Z0-9_]{3,}")


def short(path) -> str:
    s = str(path).replace("\\", "/")
    for k in ("/Base/modules/", "/DLC/", "continuous-ages/"):
        if k in s:
            return s.split(k, 1)[1]
    return s


class Recorder(c.Simulator):
    """A simulator that records each Delete and Update of the game's own data (not the mod's) with the rows it
    touches, and the content rows that a game SQL file removes."""

    def __init__(self, mod_dir: Path):
        super().__init__()
        self.mod_dir = str(mod_dir.resolve()).replace("\\", "/").lower()
        self.ops = []  # (file, table, op, [row dicts before the op])

    def is_mod(self, path) -> bool:
        return self.mod_dir in str(Path(path).resolve()).replace("\\", "/").lower()

    def rows_where(self, table, where):
        sql = f'SELECT * FROM "{table}"' + (" WHERE " + " AND ".join(f'"{k}"=?' for k in where) if where else "")
        cur = self.db.execute(sql, list(where.values()))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur]

    def apply_database_xml(self, file, root, filter_op=None):
        if self.is_mod(file):
            return super().apply_database_xml(file, root, filter_op)
        for tbl_el in list(root):
            table = self._table(c.strip_ns(tbl_el.tag))
            for op in list(tbl_el):
                otag = c.strip_ns(op.tag)
                if table and otag in ("Update", "Delete"):
                    try:
                        src = op if otag == "Delete" else op.find("Where")
                        before = self.rows_where(table, self._row_values(table, src) if src is not None else {})
                    except (KeyError, sqlite3.Error):
                        before = []
                    if before:
                        self.ops.append((file, table, otag, before))
                mini = ET.Element("Database")
                ET.SubElement(mini, tbl_el.tag).append(op)
                super().apply_database_xml(file, mini, filter_op)
        return root

    def snapshot(self):
        return {t: set(self.db.execute(f'SELECT * FROM "{t}"')) for t in (self._table(n) for n in sorted(cls.CONTENT_TABLES)) if t}

    def apply_file(self, path):
        if path.suffix.lower() == ".sql" and not self.is_mod(path):
            snap = self.snapshot()
            super().apply_file(path)
            after = self.snapshot()
            for table, rows in snap.items():
                gone = rows - after.get(table, set())
                if gone:
                    cols = [r[1] for r in self.db.execute(f'PRAGMA table_info("{table}")')]
                    self.ops.append((str(path), table, "SQL", [dict(zip(cols, r)) for r in gone]))
            return
        super().apply_file(path)


def load_list(age, mod_dir=None):
    mods = c.load_base_modules(include_dlc=True)
    if mod_dir:
        mods = mods + [c.parse_modinfo(mod_dir / "continuous-ages.modinfo")]
    return c.database_items(c.applicable_groups(mods, age))


def pk_cols(db, table):
    info = list(db.execute(f'PRAGMA table_info("{table}")'))
    return [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5] > 0] or [r[1] for r in info]


def get_row(db, table, key):
    cur = db.execute(f'SELECT * FROM "{table}" WHERE ' + " AND ".join(f'"{k}" IS ?' for k in key), list(key.values()))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur]


def account(mod_dir: Path) -> dict:
    base = {}
    for a in AGES:
        s = c.Simulator()
        for p in load_list(a):
            s.apply_file(p)
        base[a] = s
    base_types = {a: dict(base[a].db.execute("SELECT Type, Kind FROM Types")) for a in AGES}
    report = {}
    for w in AGES:
        paths = load_list(w, mod_dir)
        sim = Recorder(mod_dir)
        for p in paths:
            sim.apply_file(p)
        have = {t for (t,) in sim.db.execute("SELECT Type FROM Types")}
        others = [a for a in AGES if a != w]
        deleted_here = {}
        for f, table, _op, rows in sim.ops:
            if table == "Types":
                for r in rows:
                    deleted_here.setdefault(r["Type"], short(f))
        missing = {}
        for o in others:
            for t, k in base_types[o].items():
                if t not in have:
                    missing.setdefault(t, [k, []])[1].append(AB[o])
        refs = defaultdict(set)
        for (tname,) in sim.db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            for r in sim.db.execute(f'SELECT * FROM "{tname}"'):
                for v in r:
                    if isinstance(v, str):
                        for part in v.split(","):
                            if part.strip() in missing:
                                refs[part.strip()].add(tname)
        for p in paths:
            if p.suffix.lower() != ".xml":
                continue
            text = p.read_text(encoding="utf-8-sig", errors="replace")
            if "<GameEffects" in text:
                for tok in set(TOKEN.findall(text)) & set(missing):
                    refs[tok].add("GameEffects:" + short(p))
        part1 = [{"type": t, "kind": k, "in": ws, "deleted_here": deleted_here.get(t), "content_kind": cls.type_is_content(k),
                  "refs": sorted(refs.get(t, []))} for t, (k, ws) in sorted(missing.items(), key=lambda x: (x[1][0], x[0]))]
        part2, seen = [], set()
        for f, table, otag, rows in sim.ops:
            if table not in cls.CONTENT_TABLES:
                continue
            pk = pk_cols(sim.db, table)
            for r in rows:
                key = {k: r[k] for k in pk}
                sig = (table, tuple(key.items()))
                if sig in seen:
                    continue
                seen.add(sig)
                final = get_row(sim.db, table, key)
                fin = final[0] if final else None
                for o in others:
                    orow = get_row(base[o].db, table, key)
                    if not orow:
                        continue
                    orow = orow[0]
                    reftypes = {v for v in orow.values() if isinstance(v, str) and v in base_types[o]}
                    part2.append({"table": table, "key": key, "op": otag, "file": short(f), "other": AB[o],
                                  "status": "restored" if fin == orow else ("lost" if fin is None else "changed"),
                                  "absent_types": sorted(t for t in reftypes if t not in have),
                                  "diff": None if fin is None else {k: [fin[k], orow[k]] for k in orow if fin.get(k) != orow[k]}})
        report[AB[w]] = {"ops": len(sim.ops), "part1": part1, "part2": part2}
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mod", type=Path, default=REPO / "build" / "continuous-ages", help="the built mod folder")
    ap.add_argument("--json", type=Path, help="write every finding to this file")
    args = ap.parse_args()
    report = account(args.mod)
    problems = 0
    for w, d in report.items():
        print(f"\n== world {w}: {d['ops']} deletes and updates of the game's own data")
        bad = [x for x in d["part1"] if x["content_kind"] and x["deleted_here"] and x["refs"]]
        problems += len(bad)
        kinds = Counter(x["kind"] for x in d["part1"])
        print(f"  part 1: {len(d['part1'])} types of other worlds absent ({dict(sorted(kinds.items()))})")
        print(f"    deleted by this world's own data: {[(x['type'], x['kind']) for x in d['part1'] if x['deleted_here']]}")
        for x in bad:
            print(f"    PROBLEM: {x['type']} ({x['kind']}) deleted by {x['deleted_here']}, still named in {x['refs'][:4]}")
        print("  part 2: content rows of the world's own data that differ from another world (status, table, key, diff):")
        for x in d["part2"]:
            if not x["absent_types"]:
                print(f"    {x['status']:8} {x['table']} {','.join(str(v) for v in x['key'].values())} vs {x['other']}: {x['diff']}")
    if args.json:
        args.json.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(f"\nRESULT: {'no problem' if not problems else f'{problems} problem(s)'} in part 1")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
