"""Build the Continuous Ages mod for all ages and all world ages.

The world age is the engine's global age (Antiquity, Exploration or Modern). It advances
through the game's own age transition, which the mod keeps but without the reset. Each civ
also has its own age: the last breakthrough tech it has researched.

For each world age W the mod loads, in addition to W's own data (loaded by the game):
  * the content of the other ages, through the content allow list (classification.py),
  * rules (SQL): one joined tech tree and one joined civic tree with the same ids in every
    world age, the Exploration and Modern breakthrough gates, the building-age rule, and
    the baseline adapters for ages ahead of W.
Systems (engine behaviour, transition setup) stay with their own age and start when the
world reaches it. See the design doc, "Core rule: content per civ, systems per world".

Usage: python build_mod.py [--install] [--package] [--checks] [--fast-test [F]] [--age-points N]
"""
from __future__ import annotations

import argparse
import atexit
import copy
import fnmatch
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from xml.sax.saxutils import escape
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import civ7data as c
import classification as cls
from build_test1 import transition_script, write_xml, EXCLUDE_PATTERNS, TEXT_EXCLUDE

MOD_ID = "continuous-ages"
MOD_VERSION = "0.12.0"  # the release version (docs/releasing.md); the zip name and build-info.json use it
OLD_MOD_IDS = ["continuous-ages-test1"]
MOD_NAME = "Continuous Ages"
# Plain text in the modinfo, not text keys: the Steam Workshop uploader shows the modinfo's Name and
# Description as written (the game's Mods screen accepts both). No Steam markup: the Mods screen
# shows the same text. Keep it short: the Mods screen shows it as one line, without line breaks.
# The full player text and the release notes are in workshop/description.bbcode.
MOD_DESCRIPTION = ("One continuous game: each civilization moves through the ages at its own pace, and nothing "
                   "resets at an age transition. Version {mod_version}, for Civilization VII {game_version}. "
                   "Enable it before you start a new game.")
# CIV7_REPO_ROOT: a regression set builds from a copy of generator/ (regression.py); the output stays in the repo.
REPO = Path(os.environ["CIV7_REPO_ROOT"]).resolve() if os.environ.get("CIV7_REPO_ROOT") else Path(__file__).resolve().parent.parent
OUT = REPO / "build" / MOD_ID
BUILD_REPORT = REPO / "build" / f"{MOD_ID}-build-report.md"  # for the developer; not in the mod folder
MODS_DIR = (Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            / "Firaxis Games" / "Sid Meier's Civilization VII" / "Mods")

AGES = ["AGE_ANTIQUITY", "AGE_EXPLORATION", "AGE_MODERN"]
SHORT = {"AGE_ANTIQUITY": "AQ", "AGE_EXPLORATION": "EX", "AGE_MODERN": "MO"}
NAME = {"AGE_ANTIQUITY": "Antiquity", "AGE_EXPLORATION": "Exploration", "AGE_MODERN": "Modern"}

# One joined tree per system, with the same id in every world age (so completed nodes have the
# best chance to survive the transition reload).
TECH_TREES = ["TREE_TECHS_AQ", "TREE_TECHS_EX", "TREE_TECHS_MO"]
CIVIC_TREES = ["TREE_CIVICS_AQ_MAIN", "TREE_CIVICS_EX_MAIN", "TREE_CIVICS_MO_MAIN"]
GATES = {"AGE_EXPLORATION": "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH", "AGE_MODERN": "NODE_TECH_CA_MODERN_BREAKTHROUGH"}
GATE_MODIFIER = {a: f"MOD_CA_{NAME[a].upper()}_BREAKTHROUGH" for a in GATES}
# The civic tree's own Breakthrough of each age, researched with culture. Two gates, one per tree: the
# tech Breakthrough opens the techs and sets the civ's age (its content: units, abilities, baseline);
# the civic Breakthrough opens the civics and the civ's unique civic trees.
CIVIC_GATES = {a: f"NODE_CIVIC_CA_{NAME[a].upper()}_BREAKTHROUGH" for a in GATES}
CIVIC_GATE_MODIFIER = {a: f"MOD_CA_{NAME[a].upper()}_CIVICS" for a in GATES}
GATE_COST_FACTOR = 1.2
# Catch-up research (game setup option): every node of an age before the world age, and the
# Breakthrough into the world age, costs 1 / (1 + Percent/100): +50% two thirds, +100% half
# (getNodeCost, iterations 20261025-170959 and 171708).
CATCHUP_KEY = "CaCatchUp"
CATCHUP = {"CA_CATCHUP_50": 50, "CA_CATCHUP_100": 100}
CATCHUP_CHUNK = 40  # nodes per modifier (the base game's longest list has 7; keep each list short)

# Rule 2t: the shadow classes of aircraft (tag -> the script's unit for such a shadow). A shadow tells only the class, so
# three classes and not one (UNIT_CLASS_AIRCRAFT): a Bomber and a Biplane of two commanders do not change places.
AIR_DOMAIN, AIR_CORE = "DOMAIN_AIR", "CORE_CLASS_MILITARY"
AIR_SHADOWS = {"UNIT_CLASS_AIR_FIGHTER": "UNIT_BIPLANE", "UNIT_CLASS_GROUND_ATTACKER": "UNIT_TRENCH_FIGHTER",
               "UNIT_CLASS_BOMBER": "UNIT_BOMBER"}

# Shared civ-age files of another age: the civ abilities of other-age civs in that age.
EXCLUDE_MODULE_PATTERNS: list[str] = []

# Baseline adapters (design doc, rules 3 and 4): the civ's own age baseline arrives at its gate,
# while the world is behind that age. Chosen with the design owner: the ocean group and the
# age-balance group. Delta entries: (Exploration or Modern definition, argument overrides).
BASELINE = {
    "AGE_EXPLORATION": {
        "as_is": ["MOD_TECH_OCEAN_TRAVEL", "MOD_EXPLORATION_EMBARKATION", "MOD_EX_DEEP_OCEAN_TRADE",
                  "TRAIT_MOD_BAZAAR_RESOURCE_CAP", "TRAIT_MOD_WHARF_RESOURCE_CAP",
                  "TRAIT_MOD_EXPLORATION_CIV_DIPLOMACY_TOKENS", "TRAIT_COMBAT_FLANKING", "TRAIT_AI_SIGHT",
                  "TRAIT_MOD_TOWN_TRADE_PROJECT", "TRAIT_MOD_ORTOO_RESTORE_MOVEMENT", "TERRACE_FARM_MOD_BUILDING_GOLD"],
        "delta": {"TRAIT_MOD_GOLD_UNASSIGNED_RESOURCE": {"Amount": "1"},       # 1 -> 2
                  "TRAIT_MOD_HAPPINESS_UNASSIGNED_RESOURCE": {"Amount": "1"},  # 1 -> 2
                  "TRAIT_INITIAL_SETTLEMENT_CAP": None},                      # minimum 8
        # Definitions of the mod's own (id: collection, effect). In the Antiquity world the engine does not let
        # a civ meet the civs of the Distant Lands; the per-player effect that lifts it is used only by Tonga
        # (DLC tonga, MOD_TONGA_MEET_DISTANT_LAND_CIVS), the one Antiquity civ that can cross deep ocean.
        # A civ with ocean travel saw the cities of distant civs but never met them (a player report of
        # 2026-10-30). The Exploration and Modern worlds let every civ meet them.
        "new": {"CA_EX_MEET_DISTANT_LAND_CIVS": ("COLLECTION_OWNER", "EFFECT_PLAYER_CAN_MEET_DISTANT_LAND_CIVS")},
    },
    "AGE_MODERN": {
        "as_is": ["MOD_MODERN_OCEAN_TRAVEL", "MOD_MODERN_EMBARKATION", "MOD_TECH_MO_EMBARKATION",
                  "TRAIT_MOD_DEPARTMENT_STORE_RESOURCE_CAP", "TRAIT_MOD_PORT_RESOURCE_CAP",
                  "TRAIT_MOD_FACTORY_RESOURCE_CAP", "TRAIT_MOD_MODERN_CIV_DIPLOMACY_TOKENS",
                  "TRAIT_MOD_TOWN_FACTORY_PROJECT", "DIPLOMACY_MOD_UNLOCK_COUNTER_SPY"],
        "delta": {"TRAIT_MOD_GOLD_UNASSIGNED_RESOURCE": {"Amount": "1"},       # 2 -> 3
                  "TRAIT_MOD_HAPPINESS_UNASSIGNED_RESOURCE": {"Amount": "1"},  # 2 -> 3
                  "TRAIT_INITIAL_SETTLEMENT_CAP": None},                      # minimum 16
    },
}
# Traits that carry each age's baseline in the base game.
BASELINE_TRAITS = ("TRAIT_ANTIQUITY_CIV", "TRAIT_EXPLORATION_CIV", "TRAIT_MODERN_CIV", "TRAIT_ANACHRONISTIC_CIV")

ET.register_namespace("", "GameEffects")


def later(a: str, b: str) -> bool:
    return AGES.index(a) > AGES.index(b)


def excluded(module: str, item: str) -> bool:
    name = item.rsplit("/", 1)[-1]
    return (any(fnmatch.fnmatch(name, p) for p in EXCLUDE_PATTERNS)
            or any(fnmatch.fnmatch(f"{module}/{item}", p) for p in EXCLUDE_MODULE_PATTERNS))


def other_age_groups(mods, world: str):
    """Groups that load in some other age but not in the world age, oldest age first."""
    in_world = {(m.id, g.id) for m, g in c.applicable_groups(mods, world)}
    seen, out = set(), []
    for age in AGES:
        if age == world:
            continue
        for m, g in c.applicable_groups(mods, age):
            key = (m.id, g.id)
            if key not in in_world and key not in seen:
                seen.add(key)
                out.append((age, m, g))
    return out


DLC_AGE_CRITERIA = {"AgeInUse", "AgeAtOrBefore", "AgeEverInUse", "AgeWasUsed"}
# DLC files that are not copied to the other worlds (the base copies keep theirs: 0.8.0 saves name their modifier ids).
# The narrative stories are a system (their tables stay with their age), so their game effects would only be
# definitions that nothing attaches: 2.57 of the 3.67 MB of DLC copies (measured 2026-12-06, game 1.5.1.41).
DLC_EXCLUDE_PATTERNS = ["*narrative-stories*gameeffects*.xml"]


def dlc_gate(mod, grp) -> tuple[str, ...] | None:
    """The DLC modules that a copied group needs (None for a base module): its own module and the
    modules its criteria name (ModInUse, for example Bulgaria's genghis-khan group). The copy loads
    only when they are in use, so a player without that DLC loads none of it. A DLC's own content of
    an earlier age (Assyria's Magarru, Bulgaria's Boyars and their UnitReplaces rows) was missing in
    the later worlds up to version 0.3.0: at a transition the game converted or removed such a unit,
    and the shadow step made an extra unit (iterations 20261029-204508, 20261031-121009).
    The age criteria of the DLC group do not matter: the copy's own criteria name the world age. Game 1.5.1
    has 24 DLC groups with AgeAtOrBefore and any="true" ("persist": an age and the later ones, for
    example asia-wonders:exploration-age-persist-asia-wonders). Any other criterion, or any="true" with
    ModInUse (one DLC or another), stops the build: such a group needs a new gate form."""
    if mod.id in c.BASE_MODULES:
        return None
    any_, conds = mod.criteria[grp.criteria]
    tags = {t for t, _ in conds}
    if tags - DLC_AGE_CRITERIA - {"ModInUse"} or (any_ and "ModInUse" in tags):
        raise SystemExit(f"{mod.id}:{grp.id}: criteria {conds} not handled for a copy (game patch or new DLC?)")
    return tuple(sorted({mod.id} | {v for t, v in conds if t == "ModInUse"}))


def dlc_gate_id(gate: tuple[str, ...]) -> str:
    return "dlc-" + "--".join(gate)


def english_text(mod, item: str) -> ET.Element | None:
    """The root of an English text file of a module, or None. The base game keeps English text in
    text/en_us; a DLC also in text/*.xml (EnglishText), with the other languages in l10n/."""
    f = mod.folder / item
    if not f.exists() or (mod.id not in c.BASE_MODULES and item.startswith("l10n/")):
        return None
    if mod.id in c.BASE_MODULES:
        return ET.parse(f).getroot() if "en_us" in item else None
    root = ET.parse(f).getroot()
    return root if any(c.strip_ns(t.tag) == "EnglishText" for t in root) else None


class WorldBuild:
    """Everything the mod loads when the world age is `world`."""

    def __init__(self, game: Path, world: str, args):
        self.game, self.world, self.args = game, world, args
        self.w = SHORT[world]
        self.log = defaultdict(list)
        self.counters = defaultdict(Counter)
        self.sim = c.simulate(game, world, include_dlc=True)
        # Traits whose abilities the world age defines itself: its version wins.
        self.native_traits = {r[0] for r in self.sim.db.execute("SELECT DISTINCT TraitType FROM TraitModifiers")}
        self.items: list[str] = []
        self.text_items: list[str] = []
        self.kept_resources: list[dict] = []  # rule 2j (kept_resources), set by main()
        self.text_preferred: dict[str, str] = {}  # rule 2j tooltips: tag -> the age whose text is used
        self.project_groups: dict[str, dict] = {}  # rules 2k and 2l (project_groups), set by main()
        self.religious_units: dict[str, set[str]] = {}  # rule 2m (religious_units), set by main()
        self.inventory_units: list[str] = []  # the unit inventory's narrative tags (inventory_classes), set by main()
        self.legacy_rewrites: list[tuple] = []  # rule 2l: triumph requirement sets that read the tags
        self.distant_ai_rows: list[str] = []  # rule 6d (distant_ai_rows), set by main() for the Antiquity world
        # Copies of DLC files, per DLC gate (dlc_gate): each gate has its own action groups.
        self.dlc_items: dict[tuple[str, ...], list[str]] = {}
        self.dlc_text_items: dict[tuple[str, ...], list[str]] = {}
        self.dlc_nodes: dict[tuple[str, ...], set[str]] = {}  # tree nodes that each gate's copies add (catch-up)
        # The DLC groups that each gate's copies come from: (their own age, module, group); check_dlc_scope.
        self.dlc_sources: dict[tuple[str, ...], set[tuple[str, str, str]]] = {}
        # What each gate's copies leave out because the world (or an earlier copy) already has its key: ("row", table,
        # values), ("effect", Modifier or RequirementSet, id), ("text", "", tag). check_dlc_own_rows checks that the key
        # is there with the gate's DLC alone; a key that only another DLC has would be lost without it.
        self.dlc_dropped: dict[tuple[str, ...], list[tuple]] = {}
        self.mastery_dlc_items: dict[tuple[str, ...], list[str]] = {}  # rule 2n for copied DLC nodes, per gate (main())
        # Rule 2p: the treasure-fleet units (set by main()), the age of the group being copied, and the copied effects
        # that got the age requirement: (modifier, effect, age, file).
        self.treasure_units: set[str] = set()
        self._copy_age: str | None = None
        self.world_system: list[tuple[str, str, str, str]] = []
        self.world_rows: list[dict] = []  # rule 2p's victory point rows (main())

    def all_items(self) -> list[str]:
        return self.items + [i for items in self.dlc_items.values() for i in items]

    def _skip_item(self, done: dict, mod, grp, item, world_files) -> tuple[bool, tuple[str, ...] | None]:
        """(skip, gate) for one item of a copied group. A DLC file can be in two groups (Nepal's
        constructibles-antiquity.xml loads in every age) or also in a group of the world age."""
        gate = dlc_gate(mod, grp)
        key = (mod.id, item)
        if key in world_files:
            return True, gate
        if key in done:
            if done[key] != gate:
                raise SystemExit(f"{mod.id}/{item}: in groups with different DLC criteria ({done[key]}, {gate})")
            return True, gate
        done[key] = gate
        return False, gate

    # -- content ---------------------------------------------------------------
    def copy_content(self, groups, mods):
        """Copies the database files of `groups` (other_age_groups). main() copies the base game's groups
        first, then the DLC's, so that the base game's rows win a conflict. mods: all modules (to skip
        the files that the world loads itself)."""
        world_files = {(m.id, i) for m, g in c.applicable_groups(mods, self.world)
                       for tag, paths in g.actions if tag == "UpdateDatabase" for i in paths}
        done = {}
        for age, mod, grp in groups:
            for tag, paths in grp.actions:
                if tag != "UpdateDatabase":
                    continue
                for item in paths:
                    skip, gate = self._skip_item(done, mod, grp, item, world_files)
                    if skip:
                        continue
                    if excluded(mod.id, item):
                        self.log["skipped"].append((f"{mod.id}:{grp.id}", item))
                        continue
                    if gate is not None and any(fnmatch.fnmatch(item.rsplit("/", 1)[-1], p) for p in DLC_EXCLUDE_PATTERNS):
                        self.counters["dlc_left_out"]["narrative-story game effects (a system)"] += 1
                        continue
                    rel_item = f"data/{self.w}/{mod.id}/{item}"
                    nodes = self._node_set() if gate is not None else None
                    self._copy_age = age  # rule 2p: the world age of the copied data
                    rows = self.copy_file(mod.folder / item, OUT / rel_item, gate=gate)
                    self._copy_age = None
                    if gate is not None and rows == 0:
                        # Only system tables, or rows that the world already has: the copy would load nothing.
                        (OUT / rel_item).unlink()
                        self.counters["dlc_left_out"]["no row left"] += 1
                        continue
                    (self.items if gate is None else self.dlc_items.setdefault(gate, [])).append(rel_item)
                    if gate is not None:
                        self.dlc_nodes.setdefault(gate, set()).update(self._node_set() - nodes)
                        self.dlc_sources.setdefault(gate, set()).add((age, mod.id, grp.id))

    def _node_set(self) -> set[str]:
        return {r[0] for r in self.sim.db.execute("SELECT ProgressionTreeNodeType FROM ProgressionTreeNodes")}

    def _keep_dlc_delete(self, name: str, tname: str, table: str | None, op) -> bool:
        """A DLC can change the content of its age with a Delete and a new row: Assyria's Antiquity data
        deletes the codex unlocks of the Antiquity techs and adds its own (MOD_AQ_CODEX_REDUX, for every
        civ but Assyria); its Exploration data does the same with the relics. Without the Delete a later
        world would have both rows: two codices. The Delete stays when it removes only copied rows of
        another age (applied here and kept in the copy), never a row of the world's own data (Sengoku's
        Antiquity data deletes the Exploration Himeji unlock, which the Exploration world keeps), and
        never a Types or Modifiers row (ids that a saved game names)."""
        if table is None or tname in ("Types", "Modifiers"):
            return False
        try:
            where = self.sim._row_values(table, op)
        except KeyError:
            return False
        if not where:
            return False
        cond = " AND ".join(f'"{k}" = ?' for k in where)
        count = lambda sim: sim.db.execute(f'SELECT COUNT(*) FROM "{table}" WHERE {cond}', list(where.values())).fetchone()[0]
        here = count(self.sim)
        if here == 0 or count(self.native) > 0:
            return False
        self.sim.db.execute(f'DELETE FROM "{table}" WHERE {cond}', list(where.values()))
        self.counters["dlc_deletes"][f"{name} {tname}"] += here
        return True

    def copy_file(self, src: Path, dest: Path, gate: tuple[str, ...] | None = None) -> int | None:
        """Copies one database file without what the world must not get. Returns the number of rows (effects in a
        GameEffects file) left in the copy, or None for an SQL file. gate: the DLC gate of a DLC file's copy; a row or
        effect that it leaves out because the world already has its key is recorded (dlc_dropped)."""
        name = c.rel(src)
        sim = self.sim
        dlc = gate is not None
        if src.suffix.lower() == ".sql":
            sim.apply_file(src)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            return None
        root = ET.parse(src).getroot()
        changed = False
        if c.strip_ns(root.tag) == "GameEffects":
            for el in list(root):
                store = sim.modifiers if c.strip_ns(el.tag) == "Modifier" else sim.requirement_sets
                if el.get("id") in store:
                    root.remove(el)
                    changed = True
                    self.counters["dropped_effects"][name] += 1
                    if dlc:
                        self.dlc_dropped.setdefault(gate, []).append(("effect", c.strip_ns(el.tag), el.get("id")))
            # Rule 2p: an effect of a world system (treasure fleets) in another age's data counts only in that age's world.
            if self._copy_age and self._copy_age != self.world and "worldsys" not in disabled_rules(self.args):
                for el in root:
                    if c.strip_ns(el.tag) == "Modifier" and treasure_effect(el, self.treasure_units):
                        add_age_requirement(el, self._copy_age, "the treasure-fleet modifier")
                        changed = True
                        self.world_system.append((el.get("id"), el.get("effect"), self._copy_age, name))
            sim.apply_game_effects(name, root)
        else:
            for tbl_el in list(root):
                tname = c.strip_ns(tbl_el.tag)
                table = sim._table(tname)
                klass = cls.table_class(tname, src.name)
                if klass != "content":
                    self.log["systems"].append((name, tname, klass, len(tbl_el)))
                    root.remove(tbl_el)
                    changed = True
                    continue
                for op in list(tbl_el):
                    otag = c.strip_ns(op.tag)
                    if otag == "Delete" and dlc and self._keep_dlc_delete(name, tname, table, op):
                        continue
                    if otag in ("Update", "Delete", "Replace"):
                        tbl_el.remove(op)
                        changed = True
                        self.counters["stripped"][f"{name} {tname} {otag}"] += 1
                        continue
                    if tname == "TraitModifiers":
                        trait = op.get("TraitType") or (op.findtext("TraitType") or "").strip()
                        owners = sim.db.execute(
                            "SELECT (SELECT COUNT(*) FROM CivilizationTraits WHERE TraitType = ?) + "
                            "(SELECT COUNT(*) FROM LeaderTraits WHERE TraitType = ?)", (trait, trait)).fetchone()[0]
                        reason = ("shared trait (age baseline)" if owners != 1 else
                                  "world-age version of this civ's abilities wins" if trait in self.native_traits else None)
                        if reason:
                            tbl_el.remove(op)
                            changed = True
                            self.counters["trait_rows"][f"{trait}: {reason}"] += 1
                            continue
                    if tname == "Types":
                        kind = op.get("Kind") or (op.findtext("Kind") or "").strip() or None
                        if not cls.type_is_content(kind):
                            tbl_el.remove(op)
                            changed = True
                            self.counters["system_types"][kind] += 1
                            continue
                    if table is None:
                        self.log["errors"].append((name, tname, "unknown table"))
                        continue
                    before = len(sim.issues)
                    mode = "OR IGNORE" if otag == "InsertOrIgnore" else ""
                    try:
                        values = sim._row_values(table, op)
                    except KeyError as e:
                        self.log["errors"].append((name, tname, str(e)))
                        continue
                    if not sim.insert(name, table, values, mode):
                        issue = sim.issues[before]
                        tbl_el.remove(op)
                        changed = True
                        if issue.kind == "conflict":
                            self.counters["dropped_rows"][f"{name} {tname}"] += 1
                            if dlc:
                                self.dlc_dropped.setdefault(gate, []).append(("row", table, tuple(sorted(values.items()))))
                        else:
                            self.log["errors"].append((name, tname, issue.detail))
                if len(tbl_el) == 0:
                    root.remove(tbl_el)
        if changed:
            write_xml(root, dest)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        return len(root) if c.strip_ns(root.tag) == "GameEffects" else sum(len(t) for t in root)

    def copy_text(self, groups, mods):
        """English text of the copied groups, without the tags that the world's text (base game and
        DLC) or an earlier copy already has. A DLC group's text goes with its DLC gate."""
        tags = set()
        world_files = set()
        for mod, grp in c.applicable_groups(mods, self.world):
            for tag, paths in grp.actions:
                if tag == "UpdateText":
                    for item in paths:
                        world_files.add((mod.id, item))
                        root = english_text(mod, item)
                        if root is not None:
                            tags |= {el.get("Tag") for el in root.iter() if el.get("Tag")}
        # Rule 2j: a kept resource's tooltip comes from its last valid age, when that age's text has it. Otherwise the
        # first age's copy won (the Antiquity "+2 Food" of Dates in the Modern world; Cloves "attainable in the next age").
        want = ({} if "oldres" in disabled_rules(self.args) else
                {e["tooltip"]: e["last"] for e in self.kept_resources if e["tooltip"] and e["tooltip"] not in tags})
        defined = set()
        for age, mod, grp in groups:
            for tag, paths in grp.actions:
                if tag == "UpdateText" and want:
                    for item in paths:
                        if "en_us" in item and item.rsplit("/", 1)[-1] not in TEXT_EXCLUDE:
                            defined |= {(age, el.get("Tag")) for el in ET.parse(mod.folder / item).iter() if el.get("Tag") in want}
        self.text_preferred = {k: a for k, a in want.items() if (a, k) in defined}
        done = {}
        for age, mod, grp in groups:
            for tag, paths in grp.actions:
                if tag != "UpdateText":
                    continue
                for item in paths:
                    skip, gate = self._skip_item(done, mod, grp, item, world_files)
                    if skip or item.rsplit("/", 1)[-1] in TEXT_EXCLUDE:
                        continue
                    root = english_text(mod, item)
                    if root is None:
                        continue
                    for table in list(root):
                        for row in list(table):
                            key = row.get("Tag")
                            if key in tags or self.text_preferred.get(key, age) != age:
                                table.remove(row)
                                if gate is not None and key in tags:
                                    self.dlc_dropped.setdefault(gate, []).append(("text", "", key))
                            elif key:
                                tags.add(key)
                        if len(table) == 0:
                            root.remove(table)
                    if gate is not None and len(root) == 0:  # every tag already defined: the copy would load nothing
                        self.counters["dlc_left_out"]["text: no row left"] += 1
                        continue
                    rel_item = f"text/{self.w}/{mod.id}/{item}"
                    write_xml(root, OUT / rel_item)
                    (self.text_items if gate is None else self.dlc_text_items.setdefault(gate, [])).append(rel_item)
                    if gate is not None:
                        self.dlc_sources.setdefault(gate, set()).add((age, mod.id, grp.id))

    # -- rules -----------------------------------------------------------------
    def project_unlockers(self, projects: list[str]) -> list[tuple[str, str]]:
        """Rule 2k's block holds only while no effect unlocks the project (EFFECT_CITY_UNLOCK_PROJECT): (modifier, project)
        pairs of this world's data that would undo it."""
        wanted = set(projects)
        out = []
        for mid in sorted(self.sim.modifiers) if wanted else []:
            el = modifier_definition(self.sim, mid)
            if el is not None and el.get("effect") == "EFFECT_CITY_UNLOCK_PROJECT":
                out += [(mid, p) for p in argument_values(el, "ProjectType") if p in wanted]
        return out

    def achievement_rules(self, achievements: list[str]) -> tuple[list[str], list[ET.Element], list[tuple]]:
        """Rule 2l for this world: SQL, definitions, and the rewritten triumph requirement sets (id, copy id, projects)."""
        g = "{GameEffects}"

        def req(parent, rtype, args, inverse=False):
            r = ET.SubElement(parent, f"{g}Requirement", {"type": rtype, **({"inverse": "true"} if inverse else {})})
            for k, v in args.items():
                ET.SubElement(r, f"{g}Argument", {"name": k}).text = str(v)
            return r

        lines, defs = [], []
        for p in achievements:
            info, short = self.project_groups[p], p.removeprefix("PROJECT_")
            exists = f"WHERE EXISTS (SELECT 1 FROM Projects WHERE ProjectType = '{p}')"
            lines += [f"INSERT OR IGNORE INTO Types (Type, Kind) VALUES ('{info['tag']}', 'KIND_NARRATIVE_TAG');",
                      f"INSERT OR IGNORE INTO NarrativeTags (NarrativeTagType) VALUES ('{info['tag']}');",
                      f"UPDATE Projects SET RequiresUnlock = 1 WHERE ProjectType = '{p}';",
                      f"INSERT INTO ProjectCompletionModifiers (ProjectType, ModifierId) SELECT '{p}', 'CA_ONCE_TAG_{short}' {exists};",
                      f"INSERT INTO TraitModifiers (TraitType, ModifierId) SELECT 'TRAIT_LEADER_MAJOR_CIV', 'CA_ONCE_UNLOCK_{short}' {exists};"]
            m = ET.Element(f"{g}Modifier", {"id": f"CA_ONCE_TAG_{short}", "collection": "COLLECTION_OWNER",
                                            "effect": "EFFECT_PLAYER_GRANT_NARRATIVE_TAG", "permanent": "true"})
            ET.SubElement(m, f"{g}Argument", {"name": "NarrativeTagType"}).text = info["tag"]
            ET.SubElement(m, f"{g}Argument", {"name": "Amount"}).text = "1"
            u = ET.Element(f"{g}Modifier", {"id": f"CA_ONCE_UNLOCK_{short}", "collection": "COLLECTION_PLAYER_CITIES",
                                            "effect": "EFFECT_CITY_UNLOCK_PROJECT"})
            owner = ET.SubElement(u, f"{g}OwnerRequirements")
            req(owner, "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE",
                {"ProgressionTreeNodeType": info["node"], "MinDepth": info["depth"]})
            req(owner, "REQUIREMENT_PLAYER_HAS_AT_LEAST_NUM_NARRATIVE_TAGS", {"NarrativeTagType": info["tag"], "Amount": 1}, inverse=True)
            ET.SubElement(u, f"{g}Argument", {"name": "ProjectType"}).text = p
            defs += [m, u]
        # Every check of this world age that a civ "completed" an achievement project (triumphs, legacy cards such as the
        # Modern CARD_AT_MO_SCIENTIFIC_4, narrative stories) reads "done": completed in this world OR the tag. The tag
        # carries a completion of an earlier world; "completed" keeps a completion that left no tag (a game of 0.4.0,
        # updated during a world age) and the order of the completion modifiers (the tag may come after the check).
        # One set CA_ONCE_DONE_<project> ("any of") for each project; a copy of each set or modifier that holds such a
        # requirement, with REQUIREMENT_REQUIREMENTSET_IS_MET on CA_ONCE_DONE_<project> in its place; every row that
        # names the original points to the copy. The build stops when a requirement is inverse, mixes achievement and
        # other projects, or lists several projects in an "any of" set (the meaning of the list would change).
        rewrites, kept = [], []
        wanted = set(achievements)
        if not wanted:
            return lines, defs, rewrites
        for p in achievements:
            done = ET.Element(f"{g}RequirementSet", {"id": f"CA_ONCE_DONE_{p.removeprefix('PROJECT_')}", "type": "REQUIREMENTSET_TEST_ANY"})
            req(done, "REQUIREMENT_PLAYER_HAS_COMPLETED_PROJECT", {"ProjectType": p})
            req(done, "REQUIREMENT_PLAYER_HAS_AT_LEAST_NUM_NARRATIVE_TAGS", {"NarrativeTagType": self.project_groups[p]["tag"], "Amount": 1})
            defs.append(done)
        text_cols = [(t, col) for (t,) in self.sim.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
                     for (_, col, ctype, *_r) in self.sim.db.execute(f'PRAGMA table_info("{t}")') if "TEXT" in (ctype or "TEXT").upper()]
        set_cols = [(t, col) for t, col in text_cols if col.lower() == "requirementsetid"
                    and t not in ("RequirementSets", "RequirementSetRequirements")]  # the definitions themselves
        mod_cols = [(t, col) for t, col in text_cols if t not in ("Modifiers", "ModifierArguments", "DynamicModifiers", "ModifierStrings")]
        is_met = set()  # sets that another set or modifier names through REQUIREMENT_REQUIREMENTSET_IS_MET
        for f in sorted(set(self.sim.requirement_sets.values()) | set(self.sim.modifiers.values())):
            for r in ET.parse(effect_file(f)).getroot().iter():
                if c.strip_ns(r.tag) == "Requirement" and r.get("type") == "REQUIREMENT_REQUIREMENTSET_IS_MET":
                    is_met.update(argument_values(r, "RequirementSetId"))

        def project_reqs(container):
            return [r for r in container if c.strip_ns(r.tag) == "Requirement" and r.get("type") == "REQUIREMENT_PLAYER_HAS_COMPLETED_PROJECT"
                    and set(argument_values(r, "ProjectType")) & wanted]

        def rewritable(container, preqs):
            any_of = (container.get("type") or "REQUIREMENTSET_TEST_ALL") == "REQUIREMENTSET_TEST_ANY"
            return all(r.get("inverse") != "true" and set(argument_values(r, "ProjectType")) <= wanted
                       and not (any_of and len(argument_values(r, "ProjectType")) > 1) for r in preqs)

        def rewrite(container):
            for r in project_reqs(container):
                at = list(container).index(r)
                container.remove(r)
                for k, p in enumerate(argument_values(r, "ProjectType")):
                    n = ET.Element(f"{g}Requirement", {"type": "REQUIREMENT_REQUIREMENTSET_IS_MET"})
                    ET.SubElement(n, f"{g}Argument", {"name": "RequirementSetId"}).text = f"CA_ONCE_DONE_{p.removeprefix('PROJECT_')}"
                    container.insert(at + k, n)

        def users(ident, cols):
            return [(t, col) for t, col in cols if self.sim.db.execute(f'SELECT COUNT(*) FROM "{t}" WHERE "{col}" = ?', (ident,)).fetchone()[0]]

        def dlc_reader(ident, f, used, projects):
            """A definition of a DLC file is not copied: the mod's effects load also without that DLC, and a copy can
            name the DLC's own rows (the Babylon narrative REQSET_11242A_NARRATIVE: xref REQ_STORY_CIVILIZATION_BABYLON;
            without the DLC the gameplay database failed validation and the game crashed at a load, 2026-11-07).
            Only a narrative story is left as it is (reported); any other DLC reader stops the build."""
            if not Path(effect_file(f)).resolve().is_relative_to((_GAME_DIR / "DLC").resolve()):
                return False
            if {t for t, _ in used} <= {"NarrativeStories"}:
                rewrites.append((ident, "not rewritten (a DLC narrative story)", projects, [t for t, _ in used]))
            else:
                kept.append(f"{ident} (DLC)")
            return True

        for sid, f in sorted(self.sim.requirement_sets.items()):
            el = next((e for e in ET.parse(effect_file(f)).getroot() if c.strip_ns(e.tag) == "RequirementSet" and e.get("id") == sid), None)
            preqs = project_reqs(el) if el is not None else []
            if not preqs:
                continue
            used = users(sid, set_cols)
            if sid in is_met or (used and not rewritable(el, preqs)):
                kept.append(sid)
                continue
            if not used:  # another age's set, loaded with its definitions but not used in this world
                continue
            if dlc_reader(sid, f, used, sorted({p for r in preqs for p in argument_values(r, "ProjectType")})):
                continue
            copy = ET.fromstring(ET.tostring(el))
            copy.set("id", f"CA_ONCE_{sid}")
            rewrite(copy)
            defs.append(copy)
            lines += [f'UPDATE "{t}" SET "{col}" = \'CA_ONCE_{sid}\' WHERE "{col}" = \'{sid}\';' for t, col in used]
            rewrites.append((sid, f"CA_ONCE_{sid}", sorted({p for r in preqs for p in argument_values(r, "ProjectType")}), [t for t, _ in used]))
        for mid in sorted(self.sim.modifiers):
            el = modifier_definition(self.sim, mid)
            conts = [x for x in (el if el is not None else []) if c.strip_ns(x.tag) in ("SubjectRequirements", "OwnerRequirements")]
            preqs = {id(x): project_reqs(x) for x in conts}
            if not any(preqs.values()):
                continue
            used = users(mid, mod_cols)
            if not used:
                continue
            if dlc_reader(mid, self.sim.modifiers[mid], used, sorted({p for v in preqs.values() for r in v for p in argument_values(r, "ProjectType")})):
                continue
            if not all(rewritable(x, preqs[id(x)]) for x in conts):
                kept.append(mid)
                continue
            copy = ET.fromstring(ET.tostring(el))
            copy.set("id", f"CA_ONCE_{mid}")
            for x in copy:
                if c.strip_ns(x.tag) in ("SubjectRequirements", "OwnerRequirements"):
                    rewrite(x)
            defs.append(copy)
            lines += [f'UPDATE "{t}" SET "{col}" = \'CA_ONCE_{mid}\' WHERE "{col}" = \'{mid}\';' for t, col in used]
            rewrites.append((mid, f"CA_ONCE_{mid}", sorted({p for v in preqs.values() for r in v for p in argument_values(r, "ProjectType")}),
                             [t for t, _ in used]))
        if kept:
            raise SystemExit(f"rule 2l: requirement sets or modifiers in world {self.w} that check an achievement project and that "
                             f"the rule cannot rewrite: {kept} (game patch?)")
        return lines, defs, rewrites

    def tree_chain(self, trees: list[str], gates: dict, gate_modifier: dict, prefix: str):
        """SQL that joins the main trees of all ages into trees[0], in age order. A gate node sits
        between the ages: it needs the previous age's last nodes, and the age's first nodes need it.
        No prereq goes to another tree: the engine never opens one. Before, the first civics needed the
        Breakthrough tech; no civ ever had an Exploration or Modern civic (a player report of
        2026-10-29; iterations 20261029-141650 and 142316)."""
        q = lambda sql, *a: self.sim.db.execute(sql, a).fetchall()
        canon = trees[0]
        nodes = {t: [r[0] for r in q("SELECT ProgressionTreeNodeType FROM ProgressionTreeNodes "
                                      "WHERE ProgressionTree = ?", t)] for t in trees}
        repeatable = {r[0] for r in q("SELECT ProgressionTreeNodeType FROM ProgressionTreeNodes WHERE Repeatable = 1")}
        prereqs = q("SELECT Node, PrereqNode FROM ProgressionTreePrereqs")
        lines, info = [], {}
        # Each age's repeatable "future" node is removed, except the last age's.
        removed = [n for t in trees[:-1] for n in nodes[t] if n in repeatable]
        for i in range(1, len(trees)):
            prev = [n for n in nodes[trees[i - 1]] if n not in repeatable]
            cur = [n for n in nodes[trees[i]] if n not in repeatable]
            used = {p for n, p in prereqs if n in prev}
            leaves = sorted(n for n in prev if n not in used)
            has = {n for n, p in prereqs}
            roots = sorted(n for n in cur if n not in has)
            age = AGES[i]
            gate = gates[age]
            cost = q(f"SELECT MAX(Cost) FROM ProgressionTreeNodes WHERE ProgressionTree = ? "
                     f"AND Repeatable = 0", trees[i - 1])[0][0] or 100
            gate_cost = int(round(cost * GATE_COST_FACTOR / 5.0) * 5)
            icon = q("SELECT IconString FROM ProgressionTreeNodes WHERE Repeatable = 1 AND ProgressionTree = ?",
                     trees[i - 1])
            icon = icon[0][0] if icon else "tech_futuretech"
            lines += [f"-- {NAME[age]} Breakthrough gate of the {prefix} (cost {gate_cost}).",
                      f"INSERT INTO Types (Type, Kind) VALUES ('{gate}', 'KIND_TREE_NODE');",
                      "INSERT INTO ProgressionTreeNodes (ProgressionTreeNodeType, ProgressionTree, Cost, Name, Description, IconString) "
                      f"VALUES ('{gate}', '{canon}', {gate_cost}, 'LOC_{gate}_NAME', 'LOC_{gate}_DESCRIPTION', '{icon}');",
                      "-- A node needs one unlock level, or it is not drawn and is researched again every turn.",
                      "INSERT INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, UnlockDepth) "
                      f"VALUES ('{gate}', 'KIND_MODIFIER', '{gate_modifier[age]}', 1);"]
            lines += [f"INSERT INTO ProgressionTreePrereqs (Node, PrereqNode) VALUES ('{gate}', '{n}');" for n in leaves]
            lines += [f"INSERT INTO ProgressionTreePrereqs (Node, PrereqNode) VALUES ('{n}', '{gate}');" for n in roots]
            info[age] = {"gate_cost": gate_cost, "leaves": leaves, "roots": roots}
        lines += [f"UPDATE ProgressionTreeNodes SET ProgressionTree = '{canon}', UILayoutColumn = NULL, UILayoutRow = NULL "
                  f"WHERE ProgressionTree IN ({', '.join(repr(t) for t in trees)});"]
        for n in removed:
            lines += [f"DELETE FROM ProgressionTreePrereqs WHERE Node = '{n}' OR PrereqNode = '{n}';",
                      f"DELETE FROM ProgressionTreeNodeUnlocks WHERE ProgressionTreeNodeType = '{n}';",
                      f"DELETE FROM ProgressionTreeNodes WHERE ProgressionTreeNodeType = '{n}';",
                      f"DELETE FROM TypeQuotes WHERE Type = '{n}';",
                      f"DELETE FROM Types WHERE Type = '{n}';"]
        info["removed_repeatable"] = removed
        info["future"] = [n for n in nodes[trees[-1]] if n in repeatable]
        info["own_future"] = [n for n in nodes[trees[AGES.index(self.world)]] if n in repeatable]
        return lines, info

    def future_nodes(self, future: list[str], own: list[str]) -> list[str]:
        """Rule 2s: the repeatable Future Tech and Future Civic of a world before the last age are nodes of its own
        (NODE_TECH_CA_FUTURE_TECH_ANTIQUITY, ...), as in the base game, where each age has its own. At a world load the
        engine unlocks a repeatable node again once per earlier completion (RepeatedDepth) when the new world defines the
        node, and skips a node type that the new world does not define. With the Modern nodes in every world, the next
        world age started 10 points further for each completion of a human, and the attribute points came again (a player
        report of 2026-12-23). The new node takes the Modern node's row (its place at the end of the joined tree, its cost),
        prereqs, advisories and unlock rows, without the rows of a world system: no age progress (a Modern item does not
        move an earlier world's age), and the victory points of this age's own Future item (own) in place of the Modern
        ones (decided 2026-12-27). The Modern node's Types row stays, so that a save of 0.11.0 still finds the type."""
        q = lambda sql, *a: self.sim.db.execute(sql, a).fetchall()
        if len(future) != 2 or len(own) != 2:
            raise SystemExit(f"rule 2s: expected one Future Tech and one Future Civic in the last age and in {self.world}, "
                             f"found {future}, {own} (game patch?)")
        lines = []
        self.future_points = []  # the Modern victory point rows taken away here (future_ids_of_0110)
        for old, mine in zip(future, own):
            system = "TECH" if old.startswith("NODE_TECH_") else "CIVIC"
            new = f"NODE_{system}_CA_FUTURE_{system}_{NAME[self.world].upper()}"
            unlocks = [m for (m,) in q("SELECT TargetType FROM ProgressionTreeNodeUnlocks WHERE ProgressionTreeNodeType = ? "
                                       "AND TargetKind = 'KIND_MODIFIER'", old)]
            defs = {m: modifier_definition(self.sim, m) for m in unlocks}
            effects = {m: modifier_effects(self.sim, el) if el is not None else set() for m, el in defs.items()}
            system_rows = sorted(m for m, e in effects.items() if e & (WORLD_SYSTEM_GRANTS | {AGE_PROGRESS_EFFECT}))
            if (not any(AGE_PROGRESS_EFFECT in e for e in effects.values()) or not all(effects.values())
                    or len(system_rows) == len(unlocks)):
                raise SystemExit(f"rule 2s: the unlocks of {old} are not as expected: {effects} (game patch?)")
            self.future_points += [(old, m) for m in system_rows if effects[m] & WORLD_SYSTEM_GRANTS]
            points = [(m, d) for m, d in q("SELECT TargetType, UnlockDepth FROM ProgressionTreeNodeUnlocks WHERE "
                                           "ProgressionTreeNodeType = ? AND TargetKind = 'KIND_MODIFIER'", mine)
                      if (el := modifier_definition(self.sim, m)) is not None and modifier_effects(self.sim, el) & WORLD_SYSTEM_GRANTS]
            if len(points) != 1 or not mine.startswith(f"NODE_{system}_"):
                raise SystemExit(f"rule 2s: expected one victory point row on {mine}, found {points} (game patch?)")
            cols = [d[1] for d in q("PRAGMA table_info(ProgressionTreeNodes)") if d[1] != "ProgressionTreeNodeType"]
            names = ", ".join(cols)
            lines += [f"INSERT INTO Types (Type, Kind) VALUES ('{new}', 'KIND_TREE_NODE');",
                      f"INSERT INTO ProgressionTreeNodes (ProgressionTreeNodeType, {names}) SELECT '{new}', {names} "
                      f"FROM ProgressionTreeNodes WHERE ProgressionTreeNodeType = '{old}';",
                      f"DELETE FROM ProgressionTreeNodeUnlocks WHERE ProgressionTreeNodeType = '{old}' AND TargetType IN "
                      f"({', '.join(repr(m) for m in system_rows)});",
                      f"UPDATE ProgressionTreeNodeUnlocks SET ProgressionTreeNodeType = '{new}' WHERE ProgressionTreeNodeType = '{old}';",
                      "INSERT INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, UnlockDepth) "
                      f"VALUES ('{new}', 'KIND_MODIFIER', '{points[0][0]}', {points[0][1]});",
                      f"UPDATE ProgressionTreePrereqs SET Node = '{new}' WHERE Node = '{old}';",
                      f"UPDATE ProgressionTree_Advisories SET ProgressionTreeNodeType = '{new}' WHERE ProgressionTreeNodeType = '{old}';",
                      f"DELETE FROM ProgressionTreeNodes WHERE ProgressionTreeNodeType = '{old}';"]
        return lines

    def baseline_adapter(self):
        """Gate unlocks for the baseline of each age ahead of the world, and new definitions."""
        in_world = {r[0] for r in self.sim.db.execute(
            f"SELECT tm.ModifierId FROM TraitModifiers tm WHERE tm.TraitType IN "
            f"({','.join('?' * len(BASELINE_TRAITS))})", BASELINE_TRAITS)}
        lines, defs, report = [], [], []
        for age, spec in BASELINE.items():
            if not later(age, self.world):
                report.append((age, "the world provides this baseline (one source per baseline)"))
                continue
            gate = GATES[age]
            defs_by_id = {}
            for f in sorted((self.game / "Base" / "modules" / f"age-{NAME[age].lower()}" / "data").glob("*gameeffects*.xml")):
                for el in ET.parse(f).getroot():
                    if c.strip_ns(el.tag) == "Modifier":
                        defs_by_id.setdefault(el.get("id"), el)
            granted = []
            for mid in spec["as_is"]:
                if mid in in_world and age == self.world:
                    continue
                if mid not in self.sim.modifiers:
                    if mid in defs_by_id:  # defined only in that age's data: add the definition
                        defs.append(ET.fromstring(ET.tostring(defs_by_id[mid])))
                    else:
                        report.append((age, f"{mid}: no definition"))
                        continue
                granted.append(mid)
            for mid, overrides in spec["delta"].items():
                el = defs_by_id.get(mid)
                if el is None:
                    report.append((age, f"{mid}: no definition"))
                    continue
                copy = ET.fromstring(ET.tostring(el))
                new_id = f"CA_{SHORT[age]}_{mid}"
                copy.set("id", new_id)
                for arg in copy:
                    if c.strip_ns(arg.tag) == "Argument" and overrides and arg.get("name") in overrides:
                        arg.text = overrides[arg.get("name")]
                defs.append(copy)
                granted.append(new_id)
            for mid, (collection, effect) in spec.get("new", {}).items():
                if mid == "CA_EX_MEET_DISTANT_LAND_CIVS" and "meet" in disabled_rules(self.args):
                    continue  # negative control (test build): the meeting flag left out
                defs.append(ET.Element("{GameEffects}Modifier", {"id": mid, "collection": collection, "effect": effect}))
                granted.append(mid)
            lines += [f"-- {NAME[age]} baseline at the civ's {NAME[age]} Breakthrough (hidden unlocks)."]
            lines += [f"INSERT INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, UnlockDepth, Hidden) "
                      f"VALUES ('{gate}', 'KIND_MODIFIER', '{m}', 1, 1);" for m in granted]
            report.append((age, "granted: " + ", ".join(granted)))
        return lines, defs, report

    def rules(self):
        args = self.args
        lines = [f"-- Generated by build_mod.py for world age {self.world}. Do not edit; run the generator again.", ""]
        lines += ["-- 1. One joined tech tree and one joined civic tree, with the same ids in every world age.",
                  "UPDATE Ages SET MainTechProgressionTreeType = 'TREE_TECHS_AQ', "
                  "MainCultureProgressionTreeType = 'TREE_CIVICS_AQ_MAIN';"]
        # Test (2026-10-24): after a transition, items unlocked by later-age nodes were built without
        # those nodes. Hypothesis: the engine treats a tree of an earlier age as finished. The joined
        # trees therefore take the world age.
        lines += [f"UPDATE ProgressionTrees SET AgeType = '{self.world}' "
                  "WHERE ProgressionTreeType IN ('TREE_TECHS_AQ', 'TREE_CIVICS_AQ_MAIN');"]
        tech_lines, tech_info = self.tree_chain(TECH_TREES, GATES, GATE_MODIFIER, "techs")
        civic_lines, civic_info = self.tree_chain(CIVIC_TREES, CIVIC_GATES, CIVIC_GATE_MODIFIER, "civics")
        lines += tech_lines + [""] + civic_lines + [""]
        if self.world != AGES[-1] and "futurenode" not in disabled_rules(args):
            lines += ["-- 2s. The repeatable Future Tech and Future Civic of this world are nodes of its own, which the next world does",
                      "--     not define: at a world load the engine gives the unlocks of a repeatable node again, once per earlier",
                      "--     completion, when the new world defines the node. Without age progress (an item of a later age does not",
                      "--     move this world's age), and with the victory points of this age's own Future item."]
            lines += self.future_nodes(tech_info["future"] + civic_info["future"], tech_info["own_future"] + civic_info["own_future"]) + [""]
        lines += ["-- 2. Building-age rule: the earlier of the constructible's age and the world age."]
        later_ages = [a for a in AGES if later(a, self.world)]
        if later_ages:
            lines += [f"UPDATE Constructibles SET Age = '{self.world}' WHERE Age IN ({', '.join(repr(a) for a in later_ages)});"]
        lines += ["", "-- 2b. Starter items of a later age (no unlock in the base game) need that age's gate."]
        for age, kinds in self.starters.items():
            for kind, types in kinds.items():
                lines += [f"INSERT OR IGNORE INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, "
                          f"UnlockDepth) VALUES ('{GATES[age]}', '{kind}', '{t}', 1);" for t in types]
        lines += ["", "-- 2d. Civ content of a later age: the civ's unique items that have no unlock row need the",
                  "--     Breakthrough tech. (Guarded: the item may not be in this world's data.)"]
        # The later-age civic trees (unique, Test of Time, branches, ideologies) have no prereq gate. Their
        # first nodes needed the Breakthrough tech, but the engine never opens a prereq in another tree,
        # tech or civic: no civ ever researched them, ideologies included (iterations 20261029-141650,
        # 142802). Not RevealRequirementSetId either: a reveal set adds a tree, it does not hide one (all
        # civs saw the Exploration trees of other civs; iteration 20261029-142316). The trees come from
        # reveal modifiers instead: a unique tree's is a civ ability, gated by rule 5e (tech gate); the
        # Test of Time tree's by rule 5i (civic gate). Branch trees keep their own conditions.
        # A branch tree's reveal set can need a world age (Theology: the Exploration age). In a later world
        # the tree was gone, its civics counted as not complete, and rule 5c could not keep its policies
        # (Evangelism lost at the Modern load; iterations 20261029-144431, 150344). Without the age
        # requirement the tree stays, as the civ's other content does.
        lines += ["-- 2h. Civic trees do not need a world age to show (their other reveal requirements stay).",
                  "DELETE FROM RequirementSetRequirements WHERE RequirementSetId IN (SELECT RevealRequirementSetId FROM "
                  "ProgressionTrees WHERE RevealRequirementSetId IS NOT NULL) AND RequirementId IN (SELECT RequirementId "
                  "FROM Requirements WHERE RequirementType = 'REQUIREMENT_GAME_AGE_TYPE_MATCH');"]
        for age, content in self.civ_content.items():
            gate = GATES[age]
            for kind, types in content["items"].items():
                lines += [f"INSERT OR IGNORE INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, "
                          f"UnlockDepth) SELECT '{gate}', '{kind}', '{t}', 1 WHERE EXISTS (SELECT 1 FROM Types WHERE Type = '{t}');"
                          for t in types]
        # The engine does not enforce unlocks in a tree whose age is earlier than the world age (the reason
        # the joined trees take the world age). So in the Modern world an Exploration civ tree's items were
        # free for a civ still in Antiquity (Earth run 20261025-030928: Spain built both Casas without
        # Council of the Indies). Those items also get the Exploration Breakthrough, which is enforced.
        earlier_gated = [a for a in GATES if later(self.world, a)]
        for age in earlier_gated:
            trees = ", ".join(repr(t) for t in self.civ_content[age]["trees"])
            if trees:
                lines += [f"-- 2f. {NAME[age]} civ trees are earlier than this world: their items need the {NAME[age]} Breakthrough.",
                          "INSERT OR IGNORE INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, UnlockDepth) "
                          f"SELECT DISTINCT '{GATES[age]}', u.TargetKind, u.TargetType, 1 FROM ProgressionTreeNodeUnlocks u "
                          "JOIN ProgressionTreeNodes n ON n.ProgressionTreeNodeType = u.ProgressionTreeNodeType "
                          f"WHERE n.ProgressionTree IN ({trees}) AND u.TargetKind IN ('KIND_UNIT', 'KIND_CONSTRUCTIBLE');"]
        # A UnitReplaces row blocks the base unit even while rule 2d locks the unique unit, so the civ had
        # neither (replace_gaps). The row goes; a modifier on the civ's trait disables the base unit at the gate.
        lines += ["", "-- 2i. A unique unit that waits for its Breakthrough does not block the base unit it replaces",
                  "--     until then (the base unit is of an earlier age). At the gate the base unit is disabled",
                  "--     for the civ (modifier CA_REPLACE_<unique unit> on its trait), as the replacement did."]
        for uu, base, trait, _age in ([] if "2i" in disabled_rules(args) else self.replace_gaps):
            lines += [f"DELETE FROM UnitReplaces WHERE CivUniqueUnitType = '{uu}' AND ReplacesUnitType = '{base}';",
                      f"INSERT OR IGNORE INTO TraitModifiers (TraitType, ModifierId) SELECT '{trait}', 'CA_REPLACE_{uu}' "
                      f"WHERE EXISTS (SELECT 1 FROM Units WHERE UnitType = '{uu}') AND EXISTS (SELECT 1 FROM Traits WHERE TraitType = '{trait}');"]
        # world_trait_locks: the base game keeps such a unit out of an earlier world with a trait that only one leader
        # has (TRAIT_UNLOCK_FLEET_COMMANDER: Yi Sun-sin, who keeps his early unlock through his own Discipline row).
        locks = [] if "traitlock" in disabled_rules(args) else self.trait_locks
        if locks:
            lines += ["", "-- 2q. A unit that the base game locks with a trait only in an earlier world (the Fleet Commander in",
                      "--     the Antiquity world) has no trait lock: its later age's unlock in the joined tree opens it."]
            lines += [f"UPDATE Units SET TraitType = NULL WHERE UnitType = '{u}' AND TraitType = '{t}';" for u, t in locks]
        # world_deleted_types: the second way the base game keeps a unit out of an earlier world. Before rule 2c, whose
        # retain rows then cover the restored units too.
        restore = [] if "worlddelete" in disabled_rules(args) else self.deleted_types
        if restore:
            lines += ["", "-- 2r. A type that this world's own data deletes while another world defines it (the Squadron, Carrier and",
                      "--     Aerodrome Commanders: base-standard defines them, the Antiquity and Exploration data delete them) is",
                      "--     defined again with its rows from that world: its unlocks in the joined tree (and the Airfield's grant) work."]
            for t, kind, src, rows in restore:
                lines += [f"--     {t} ({kind}), rows of the {NAME[src]} data: " + ", ".join(f"{tb} {len(r)}" for tb, r in sorted(rows.items()))]
                lines += restore_sql(t, rows)
            lines += ["--     Their Civilopedia pages, which this world's data hides (civilopedia-antiquity.xml, -exploration.xml), show again."]
            lines += [f"DELETE FROM CivilopediaPageExcludes WHERE PageID = '{t}';" for t, *_ in restore]
        # (Removed: rule 2h, which locked each later-age civ behind its age's Breakthrough so that a civ
        # behind its gate would keep its civ. The AI then took a locked civ or a civ of another age
        # (Persia -> Nepal, a Modern civ, in the Exploration world; iterations 20261025-040432, 043636).)
        lines += ["", "-- 2g. Upgrades across ages: the last unit of each class upgrades to the next age's base unit of",
                  "--     that class (the engine still needs the civ to be able to build the target: its gate)."]
        lines += [f"INSERT OR IGNORE INTO UnitUpgrades (Unit, UpgradeUnit) SELECT '{u}', '{v}' WHERE EXISTS "
                  f"(SELECT 1 FROM Units WHERE UnitType = '{u}') AND EXISTS (SELECT 1 FROM Units WHERE UnitType = '{v}');"
                  for u, v in self.cross_upgrades]
        lines += ["", "-- 2c. Units: every unit is kept as it is at a world transition (type and position).",
                  "--     Without this the engine keeps only commanders (with their promotions; only commanders",
                  "--     have promotions) and remakes other military units as the new age's type for their class",
                  "--     (Unit_ShadowReplacements); a civ that cannot build that type (behind its gate) lost the unit.",
                  "INSERT OR IGNORE INTO Unit_TransitionRetains (UnitType) SELECT UnitType FROM Units;"]
        # The engine writes a shadow at the age end only for a unit of a class in Unit_TransitionShadows, and the
        # transition script finds a packed unit's commander by its shadow (caRepackKeptUnit). The base game has aircraft
        # only in its last age, so no class is an air class: packed aircraft came back in the capital (a player report of
        # 2026-12-23). In every world: the ending world's table writes the shadow, the new world's tables read it.
        if "aircraft" not in disabled_rules(args):
            if self.sim.db.execute("SELECT 1 FROM Unit_TransitionShadows WHERE Domain = ?", (AIR_DOMAIN,)).fetchone():
                raise SystemExit(f"rule 2t: the game data has a {AIR_DOMAIN} shadow class now (game patch?)")
            classes: dict[str, list[str]] = {}
            for u, t in self.sim.db.execute("SELECT u.UnitType, t.Tag FROM Units u LEFT JOIN TypeTags t ON t.Type = u.UnitType "
                                            "WHERE u.Domain = ? AND u.CoreClass = ?", (AIR_DOMAIN, AIR_CORE)):
                classes.setdefault(u, []).extend([t] if t in AIR_SHADOWS else [])
            wrong = {u: ts for u, ts in classes.items() if len(ts) != 1}
            if wrong or not set(AIR_SHADOWS.values()) <= set(classes):
                raise SystemExit(f"rule 2t: each aircraft needs one class of AIR_SHADOWS: {wrong or sorted(classes)} (game patch or DLC?)")
            lines += ["-- 2t. Aircraft have shadow classes, as land units and ships do: the transition script puts them back into",
                      "--     their commander (Aerodrome, Squadron or Carrier Commander)."]
            for tag, unit in AIR_SHADOWS.items():
                lines += [f"INSERT INTO Unit_TransitionShadows (Tag, CoreClass, Domain) VALUES ('{tag}', '{AIR_CORE}', '{AIR_DOMAIN}');",
                          "INSERT INTO Unit_ShadowReplacements (Tag, UnitType, CoreClass, Domain) "
                          f"VALUES ('{tag}', '{unit}', '{AIR_CORE}', '{AIR_DOMAIN}');"]
        # The unit inventory (ui/ca-civ-age.js writes it at the age end, the transition script reads it at the load):
        # one hidden narrative tag per unit type of every age and DLC, and a stamp. The pattern of rule 2l's tags.
        inv = [f"NARRATIVE_TAG_CA_INV_{u.removeprefix('UNIT_')}" for u in self.inventory_units] + ["NARRATIVE_TAG_CA_INVSTAMP"]
        # And 8 commander slots of 5 tags (level, XP and promotions of the unique commanders: ui/ca-civ-age.js).
        inv += [f"NARRATIVE_TAG_CA_CMD{k}_{c}" for k in range(8) for c in "ABCDE"]
        lines += ["--     The unit inventory: a hidden narrative tag per unit type (its count at the age end), a stamp, and 8",
                  "--     unique-commander slots of 5 tags (level, XP, promotions)."]
        for i in range(0, len(inv), 100):
            part = inv[i:i + 100]
            lines += ["INSERT OR IGNORE INTO Types (Type, Kind) VALUES " + ", ".join(f"('{t}', 'KIND_NARRATIVE_TAG')" for t in part) + ";",
                      "INSERT OR IGNORE INTO NarrativeTags (NarrativeTagType) VALUES " + ", ".join(f"('{t}')" for t in part) + ";"]
        # (Removed: rule 2e, ObsoletesTraditionType = NULL. It did not stop the Modern-load policy loss
        # (iteration 20261025-001907) and made about 100 tradition upgrades stack inside each age.)
        lines += ["", "-- 3. Governments: the chooser lists every StartingGovernments row; offer the world age's.",
                  f"DELETE FROM StartingGovernments WHERE AgeType != '{self.world}';"]
        # The AI does not use StartingGovernments: it takes its civ's GovernmentBiases favourite, whatever its age.
        # In the base game a bias toward another age's government points at a type that is not loaded; here all
        # governments are loaded, so civs took them (105 of 105 runs had a civ with an older-age government in a
        # later world, for example Egypt with Oligarchy in the Modern world, 20261029-202958; Mughal took
        # Bureaucratic Monarchy in Antiquity, 20261031-121009). Without those biases the AI picks as in the base game.
        lines += ["--    The AI's government biases toward governments that this world does not offer are removed (as in the base game).",
                  "DELETE FROM AiFavoredItems WHERE ListType IN (SELECT ListType FROM AiLists WHERE System = 'GovernmentBiases') "
                  "AND Item IN (SELECT GovernmentType FROM Governments) AND Item NOT IN (SELECT GovernmentType FROM StartingGovernments);", ""]
        # The world age ends as in the base game (the transition is kept, without the reset),
        # unless a test sets the length.
        if args.age_points:
            points = args.age_points
            lines += [f"-- 4. Age length (test setting): the world age ends at {points} points.",
                      f"UPDATE AgeProgressions SET MaxPoints_Abbreviated = {points}, MaxPoints_Standard = {points}, "
                      f"MaxPoints_Long = {points} WHERE AgeType = '{self.world}';", ""]
        baseline_lines, defs, baseline_report = self.baseline_adapter()
        defs += [] if "2i" in disabled_rules(args) else replace_gap_modifiers(self.replace_gaps)  # rule 2i
        # Resources of an earlier age stay on the map (TRANSITION_EDITS), but their effects are GameModifiers of each age's
        # resources.xml (system data), so in a later world they gave only their base yield and their text described an
        # effect they did not have (a player report of 2026-11-01). See kept_resources().
        lines += ["-- 2j. Resources of an earlier age that stay on the map (not valid in this world) keep the effects of",
                  "--     their last valid age: copies CA_RES_<id> of that age's definitions (another age can use the same id)."]
        for e in ([] if "oldres" in disabled_rules(args) else self.kept_resources):
            for m in e["effects"]:
                lines += [f"INSERT INTO GameModifiers (ModifierId) VALUES ('{m.get('id')}');",
                          f"INSERT OR IGNORE INTO ModifierMetadatas (ModifierID, FieldName, String) "
                          f"VALUES ('{m.get('id')}', 'ResourceType', '{e['resource']}');"]
                defs.append(m)
        lines += [""]
        # Projects whose purpose is a world system (victory points, a legacy path) stay with their world age, like the
        # system they feed. See world_projects(). The block is the one a live probe proved: a project that needs an
        # unlock which no effect gives cannot be started (2026-11-07, worker 1).
        lines += ["-- 2k. Projects that feed a world system (victory points, a legacy path) are built only in their own",
                  "--     world age: here they need an unlock that no effect gives, and their tech unlock is hidden."]
        # On this branch rule 2k blocks only the FINAL projects (project_groups); the achievements follow rule 2l.
        groups = self.project_groups
        blocked = [] if "worldproj" in disabled_rules(args) else [
            p for p, g in groups.items() if g["final"] and self.world not in g["ages"]]
        achievements = [] if "achieve" in disabled_rules(args) else [p for p, g in groups.items() if not g["final"]]
        unlockers = self.project_unlockers(blocked + achievements)
        if unlockers:
            raise SystemExit(f"rules 2k/2l: an effect unlocks a project that the rules gate, in world {self.w}: {unlockers} (game patch?)")
        for p in blocked:
            lines += [f"UPDATE Projects SET RequiresUnlock = 1 WHERE ProjectType = '{p}';",
                      f"UPDATE ProgressionTreeNodeUnlocks SET Hidden = 1 WHERE TargetKind = 'KIND_PROJECT' AND TargetType = '{p}';"]
        lines += [""]
        # Achievement projects (Chart the Stars, Heliocentric Model, ...): content again, built at the civ's own age in any
        # world, but once per game. The game forgets project completions at a world transition, so the record is a
        # narrative tag (player.Identity), which the base game's data reads across ages; no screen shows it.
        a_lines, a_defs, self.legacy_rewrites = self.achievement_rules(achievements)
        lines += ["-- 2l. Achievement projects (victory points, a triumph of their age; not final): built at the civ's own age",
                  "--     in any world, once per game. Completion grants a narrative tag (NARRATIVE_TAG_CA_ONCE_<project>); a city",
                  "--     can start the project only while its owner has the tech and not the tag; every check of 'completed' in",
                  "--     this world (triumphs, legacy cards) reads CA_ONCE_DONE_<project>: completed here or the tag (copies",
                  "--     CA_ONCE_<requirement set or modifier>)."] + a_lines + [""]
        defs += a_defs
        # Religious units follow religion, a world system (religious_units()). After rule 2c (every unit kept), so that
        # the retain rows of these units can go: the game then removes them at the load into a world that does not
        # define them, as the base game does.
        off = "religion" in disabled_rules(args)
        rel = [] if off else [u for u, ages in self.religious_units.items() if self.world not in ages]
        lines += ["-- 2m. Religious units are trained, bought and kept only in the world age that defines them (religion is a",
                  "--     world system): here they cannot be trained or bought."]
        lines += [f"UPDATE Units SET CanTrain = 0, CanPurchase = 0 WHERE UnitType = '{u}';" for u in rel]
        # The engine reads Unit_TransitionRetains of the world that ENDS: each age's base list names its own unique
        # commanders (Antiquity: Hazarapatis, Legatus; Exploration: Noyan; Modern: Mwami). A row deleted in the Modern data
        # did not remove a missionary at the Modern load (live test 20261107-204942-w1). So the row goes in the world before
        # the one that does not define the unit, and the game removes the unit when that world ends.
        nxt = AGES[AGES.index(self.world) + 1] if self.world != AGES[-1] else None
        leave = [] if off or nxt is None else [u for u, ages in self.religious_units.items() if nxt not in ages]
        lines += ["--     Not kept into the next world when that world does not define them (the game removes them, as the base game does)."]
        lines += [f"DELETE FROM Unit_TransitionRetains WHERE UnitType = '{u}';" for u in leave]
        # In their own world they follow the system, not the civ's age: the base game gives them no tech (they need a
        # Temple and the civ's founded religion), so the Breakthrough unlock that rules 2b and 2d add goes (a civ behind
        # its tech Breakthrough had no missionaries while religions spread around it).
        native = [] if "religion" in disabled_rules(args) else [u for u, ages in self.religious_units.items() if self.world in ages]
        gates = ", ".join(f"'{GATES[a]}'" for a in GATES)
        lines += ["--     In their own world they need no Breakthrough (as in the base game: a Temple and a founded religion)."]
        lines += [f"DELETE FROM ProgressionTreeNodeUnlocks WHERE TargetKind = 'KIND_UNIT' AND TargetType = '{u}' "
                  f"AND ProgressionTreeNodeType IN ({gates});" for u in native]
        lines += [""]
        lines += ["-- 5. Baseline adapters."] + baseline_lines + [""]
        # The Exploration civ trait's free Cog came at the world transition to civs still in Antiquity,
        # and a second time to civs that got it at their gate (iteration 20261024-224137). One source:
        # the trait's grant, which now also needs the Exploration Breakthrough.
        # The engine drops some policies at a load although the civic that unlocked them stays completed
        # (U-POLICY: Drama and Poetry; U-POLICY-2: Castes, Conscription, Oratory, Priesthood, Survey at the
        # Modern load). No reset: a game modifier unlocks each main-tree policy again for every major
        # player that has completed its civic (EFFECT_PLAYER_UNLOCK_TRADITION, as the base game's crisis
        # stories use it).
        keep = policy_keep_modifiers(self.policy_unlocks)
        lines += ["-- 5c. Policies stay: each main-tree and branch-tree policy is unlocked again for a player that has its civic."]
        lines += [f"INSERT INTO GameModifiers (ModifierId) VALUES ('{m.get('id')}');" for m in keep]
        lines += [""]
        defs += keep
        # (Removed: rule 5d, a hidden unlock on each civ-tree civic that attached a modifier granting the
        # civic again after a reset. The engine rebuilds attached modifiers from the node states at a
        # load, so a civic the load resets loses its modifier too (iterations 052602, 053834).)
        # Half swap: a civ behind its gate still takes a new civ at a world transition (the engine's
        # choice). Its civ abilities wait for the civ's own Breakthrough: each modifier of a civ-only
        # trait of a later-age civ is a copy with that age's Breakthrough as an owner requirement.
        abil, abil_sql = self.civ_abilities
        lines += ["-- 5e. Civ abilities of a later-age civ need that age's Breakthrough (copies CA_GATE_<id>)."]
        lines += abil_sql + [""]
        defs += abil
        # Legacy cards at a world transition can grant a node of the new age (Modern: Academics, Steam
        # Engine, Military Science, three main-tree civics; Exploration: five). A civ behind its gate
        # got it at the load (iteration 20261025-075443: Maya, civ age Exploration, a Modern tech at
        # Modern turn 1). The card's modifier is a copy with that age's Breakthrough of the node's tree
        # (tech or civic) as an owner requirement; run once, it grants the node when the civ reaches it.
        cards = card_grant_modifiers(self.game)
        lines += ["-- 5f. Legacy cards that grant a node of the new age wait for that age's Breakthrough (tech or civic)."]
        lines += [f"UPDATE AdvancedStartCardEffects SET EffectType = '{m.get('id')}' WHERE EffectType = '{m.get('id')[len('CA_CARD_'):]}';" for m in cards]
        lines += [""]
        defs += cards
        ships = free_ship_modifiers(self.game)
        lines += ["-- 5b. Free ship: once per civ, at the later of its Exploration Breakthrough and the Exploration world."]
        lines += [f"UPDATE TraitModifiers SET ModifierId = '{m.get('id')}' WHERE ModifierId = '{m.get('id')[3:]}';" for m in ships]
        lines += [""]
        defs += ships
        # The Test of Time tree of each later age comes from a modifier of the shared anachronistic trait
        # (a civ that keeps its civ), which rule 5e leaves out. Its civics unlocked later-age wonders for a
        # civ behind both gates (Rome: Notre Dame and Taj Mahal, iteration 20261029-152811), and each
        # age's data attaches only its own tree, so the previous tree and its completed civics were gone
        # at the next load (Egypt 28 -> 22 civics). The copy needs the civic Breakthrough of the tree's
        # age, and later worlds attach it too, so the tree stays while the civ keeps its civ.
        tot = tot_reveal_modifiers(self.game)
        lines += ["-- 5i. Test of Time civic trees: after the civ's civic Breakthrough of that age; kept in later worlds."]
        for age, (trait, base_id, m) in tot.items():
            if age == self.world:
                lines.append(f"UPDATE TraitModifiers SET ModifierId = '{m.get('id')}' WHERE TraitType = '{trait}' AND ModifierId = '{base_id}';")
            elif later(self.world, age):
                lines.append(f"INSERT OR IGNORE INTO TraitModifiers (TraitType, ModifierId) SELECT '{trait}', '{m.get('id')}' "
                             f"WHERE EXISTS (SELECT 1 FROM Traits WHERE TraitType = '{trait}');")
            defs.append(m)
        # The Test of Time civic Syncretism lets the civ adopt a legacy civ of that age, with its traits
        # (EFFECT_PLAYER_GRANT_SYNCRETIC_CHOICE). Its unique buildings and improvements then came before
        # the civ's Breakthrough tech (U-LEGACY-ITEMS: 106 started in iteration 20261029-164407). A
        # legacy civ is civ content, so the grant also needs the Breakthrough tech of the tree's age.
        # A Test of Time tree kept in a later world (rule 5i) applied its completed Syncretism again at the load,
        # and the later world's data lists that world's legacy civs: Modern legacy buildings came with civ and
        # civic age Exploration (iteration 20261029-170027). So the grant also needs its own world age: one
        # legacy civ per age, from that age's Syncretism, as in the base game.
        # The Antiquity node too, but only in the later worlds (the Antiquity world keeps the base game's row): its tree
        # comes back there, and its Syncretism gave a second legacy civ of that world (syncretism_modifiers).
        sync = syncretism_modifiers(self.game)
        lines += ["-- 5j. Syncretism (legacy civ) of a later age also needs that age's Breakthrough tech, and only in that world age.",
                  "--     The Antiquity Syncretism gives a legacy civ only in the Antiquity world (in a later world its tree comes back)."]
        for node, base_id, m, age in sync:
            if age == "AGE_ANTIQUITY" and (self.world == age or "aqsync" in disabled_rules(args)):
                continue
            lines.append(f"UPDATE ProgressionTreeNodeUnlocks SET TargetType = '{m.get('id')}' "
                         f"WHERE ProgressionTreeNodeType = '{node}' AND TargetType = '{base_id}';")
            defs.append(m)
        lines += [""]
        if self.world == "AGE_ANTIQUITY":
            lines += ["-- 6. Exploration ocean movement rule (deep ocean ends the turn until Shipbuilding).",
                      "--    Only units that may enter deep ocean are affected: civs past their breakthrough."]
            src = self.game / "Base" / "modules" / "age-exploration" / "data" / "unit-movement.xml"
            for tbl in ET.parse(src).getroot():
                if c.strip_ns(tbl.tag) == "UnitMovementClassObstacles":
                    for row in tbl:
                        cols = ", ".join(row.attrib)
                        vals = ", ".join("1" if v == "true" else "0" if v == "false" else f"'{v}'" for v in row.attrib.values())
                        lines.append(f"INSERT OR IGNORE INTO UnitMovementClassObstacles ({cols}) VALUES ({vals});")
            # Deep-ocean damage: the amount is a world value (GlobalParameters) that only the Exploration data
            # sets, so in the Antiquity world nothing took damage and Shipbuilding protected against nothing (a
            # player report of 2026-10-30; RandCalls.csv: 0 "Ocean Damage" rolls in every Antiquity world). Only
            # units on deep ocean roll, and in the Antiquity world only civs past their gate can be there. A civ
            # behind its gate keeps the base game's Antiquity: full protection (Tonga's Tehina may enter deep
            # ocean in Antiquity). Shipbuilding (in the joined tree) protects the others, as in Exploration.
        if self.world == "AGE_ANTIQUITY" and "6b" not in disabled_rules(args):
            lines += ["", "-- 6b. Exploration deep-ocean damage for civs past their gate (until Shipbuilding).",
                      "--     Civs behind the gate are fully protected (CA_AQ_WATER_PROTECTION_BEFORE_GATE)."]
            src = self.game / "Base" / "modules" / "age-exploration" / "data" / "gameplay-systems.xml"
            water = {}
            for tbl in ET.parse(src).getroot():
                if c.strip_ns(tbl.tag) == "GlobalParameters":
                    for row in tbl:
                        if (row.get("name") or "").startswith("PLOT_WATER_DAMAGE_"):
                            water[row.get("name")] = row.get("value")
            if set(water) != {"PLOT_WATER_DAMAGE_BASE", "PLOT_WATER_DAMAGE_RAND"}:
                raise SystemExit(f"Exploration water damage parameters not found as expected: {water} (game patch?)")
            lines += [f"INSERT OR REPLACE INTO GlobalParameters (Name, Value) VALUES ('{k}', '{v}');" for k, v in sorted(water.items())]
            m = ET.Element("{GameEffects}Modifier", {"id": "CA_AQ_WATER_PROTECTION_BEFORE_GATE", "collection": "COLLECTION_PLAYER_UNITS",
                                                    "effect": "EFFECT_ADJUST_UNIT_WATER_DAMAGE_PROTECTION"})
            reqs = ET.SubElement(m, "{GameEffects}OwnerRequirements")
            r = ET.SubElement(reqs, "{GameEffects}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE", "inverse": "true"})
            ET.SubElement(r, "{GameEffects}Argument", {"name": "ProgressionTreeNodeType"}).text = GATES["AGE_EXPLORATION"]
            ET.SubElement(r, "{GameEffects}Argument", {"name": "MinDepth"}).text = "1"
            ET.SubElement(m, "{GameEffects}Argument", {"name": "WaterDamage"}).text = "100"
            defs.append(m)
            lines.append("INSERT INTO TraitModifiers (TraitType, ModifierId) VALUES ('TRAIT_LEADER_MAJOR_CIV', 'CA_AQ_WATER_PROTECTION_BEFORE_GATE');")
            lines.append("")
        # 6c. Land units on deep ocean. The Antiquity data makes deep ocean invalid terrain for every unit of every player
        # (AGE_ANTIQUITY_MOD_OCEAN_TERRAIN_INVALID, a PlayerModifiers row). The Exploration rule that opens it again
        # (MOD_TECH_OCEAN_TRAVEL, at the gate in the baseline) names naval units only, so a land unit with deep-water
        # embarkation (the Modern Breakthrough, or Shipbuilding's mastery) still could not leave the coast in the
        # Antiquity world (a player report of 2026-11-21: "Scouts do not cross the ocean until the main game reaches
        # Exploration, even when I have reached Modern"). The Exploration and Modern worlds have no such block: there the
        # embarkation type decides. This copy for land units does the same at the civ's Exploration Breakthrough.
        if self.world == "AGE_ANTIQUITY" and "6c" not in disabled_rules(args):
            if not self.sim.db.execute("SELECT 1 FROM Modifiers WHERE ModifierId = 'AGE_ANTIQUITY_MOD_OCEAN_TERRAIN_INVALID'").fetchone():
                raise SystemExit("rule 6c: AGE_ANTIQUITY_MOD_OCEAN_TERRAIN_INVALID not found in the Antiquity data (game patch?)")
            m = ET.Element("{GameEffects}Modifier", {"id": "CA_AQ_LAND_OCEAN_TRAVEL", "collection": "COLLECTION_PLAYER_UNITS",
                                                    "effect": "EFFECT_ADJUST_UNIT_VALID_TERRAIN"})
            reqs = ET.SubElement(m, "{GameEffects}SubjectRequirements")
            r = ET.SubElement(reqs, "{GameEffects}Requirement", {"type": "REQUIREMENT_UNIT_DOMAIN_MATCHES"})
            ET.SubElement(r, "{GameEffects}Argument", {"name": "UnitDomain"}).text = "DOMAIN_LAND"
            ET.SubElement(m, "{GameEffects}Argument", {"name": "TerrainType"}).text = "TERRAIN_OCEAN"
            ET.SubElement(m, "{GameEffects}Argument", {"name": "Valid"}).text = "true"
            defs.append(m)
            lines += ["-- 6c. Deep ocean is valid terrain for land units of a civ past its Exploration Breakthrough (Antiquity world);",
                      "--     the embarkation type then decides, as in the Exploration world.",
                      "INSERT INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, UnlockDepth, Hidden) "
                      f"VALUES ('{GATES['AGE_EXPLORATION']}', 'KIND_MODIFIER', 'CA_AQ_LAND_OCEAN_TRAVEL', 1, 1);", ""]
        # 6d. Reaching the Distant Lands is content (docs/vision.md: the one system part that is treated as content). The
        # Antiquity world blocks every civ from landing, settling and meeting there: the engine reads the world age's
        # Ages.NoVictoriesSecondaryHemisphere (true only for Antiquity; static disassembly of game 1.5.1.41, live tests
        # 2026-12-03), with no per-civ exception for movement. With rule 6c a leading civ crossed the ocean but could not
        # go ashore (a player report of 2026-12-03). Only civs past their Exploration Breakthrough can cross deep ocean in
        # the Antiquity world (no map of the game setup links the hemispheres by land or shallow water), so the gate stays
        # per civ. The AI gets the Exploration world's own Distant Lands rows, as the game defines them (distant_ai_rows).
        # The Distant Lands' systems (treasure fleets, the Exploration legacy paths, victories) stay with the world.
        if self.world == "AGE_ANTIQUITY" and "6d" not in disabled_rules(args):
            if "NoVictoriesSecondaryHemisphere" not in [d[1] for d in self.sim.db.execute("PRAGMA table_info(Ages)")]:
                raise SystemExit("rule 6d: Ages.NoVictoriesSecondaryHemisphere not found (game patch?)")
            lines += ["-- 6d. The Distant Lands are reachable in the Antiquity world: a civ that can cross the ocean can land,",
                      "--     settle and meet there; the AI gets the Exploration world's Distant Lands rows.",
                      "UPDATE Ages SET NoVictoriesSecondaryHemisphere = 0 WHERE AgeType = 'AGE_ANTIQUITY';",
                      *self.distant_ai_rows, ""]
        if "civic-gate" in disabled_rules(args):
            # Negative control (test build): the 0.2.1 dead end again. A prereq in another tree never opens, so no
            # civ can research the Exploration civic Breakthrough; the BANK and CIVICGATE checks must fail.
            lines += ["-- NEGATIVE CONTROL civic-gate: the Exploration civic Breakthrough needs the Breakthrough tech (never opens).",
                      f"INSERT INTO ProgressionTreePrereqs (Node, PrereqNode) VALUES ('{CIVIC_GATES['AGE_EXPLORATION']}', '{GATES['AGE_EXPLORATION']}');", ""]
        if args.fast_test is not None:
            # Civics too, so a short run reaches the civic gates (with techs only, no civ finished the
            # Antiquity civics in 80 turns; iteration 20261029-141102).
            lines += [f"-- 7. Fast test: all techs and main civics of the joined trees cost {args.fast_test:g} x normal (minimum 1).",
                      f"UPDATE ProgressionTreeNodes SET Cost = MAX(1, CAST(Cost * {args.fast_test} AS INTEGER)) "
                      "WHERE ProgressionTree IN ('TREE_TECHS_AQ', 'TREE_CIVICS_AQ_MAIN');", ""]
        self.info = {"tech": tech_info, "civic": civic_info, "baseline": baseline_report}
        return "\n".join(lines), defs

    def catchup(self, removed: set[str]):
        """Catch-up research for the setup option: modifier definitions (always loaded, harmless
        when not attached) and, per option value, the SQL that attaches them to every major player.
        No requirement on the player: a civ that has the nodes gains nothing, so the bonus goes to
        civs behind the world, and to any civ that skipped an old node.
        The nodes of copied DLC trees (self.dlc_nodes) get modifiers of their own per DLC gate, defined and attached
        only with that DLC (catchup_dlc_files), so that a game without the DLC has no modifier that names its nodes.
        The base modifiers keep the node lists of 0.8.0 (a saved game names a modifier by its list position).
        Returns (defs, sql per option value, node counts, {gate: (defs, sql per option value)})."""
        earlier = [a for a in AGES if later(self.world, a)]
        if not earlier:
            return [], {}, {}, {}
        rows = self.sim.db.execute(
            "SELECT n.ProgressionTreeNodeType, t.SystemType FROM ProgressionTreeNodes n JOIN ProgressionTrees t "
            f"ON t.ProgressionTreeType = n.ProgressionTree WHERE t.AgeType IN ({', '.join('?' * len(earlier))}) "
            "ORDER BY t.SystemType, n.ProgressionTree, n.ProgressionTreeNodeType", earlier).fetchall()
        gate_of = {n: gate for gate, ns in self.dlc_nodes.items() for n in ns}
        nodes, dlc_nodes = defaultdict(list), defaultdict(lambda: defaultdict(list))
        for n, system in rows:
            if n not in removed:
                (nodes if n not in gate_of else dlc_nodes[gate_of[n]])[system].append(n)
        # The Breakthrough into the world age ends the lag, so it counts as the end of the age before.
        nodes["SYSTEM_TECH"] += [GATES[a] for a in GATES if not later(a, self.world)]
        nodes["SYSTEM_CULTURE"] += [CIVIC_GATES[a] for a in GATES if not later(a, self.world)]
        g = "{GameEffects}"

        def modifiers(lists: dict, tag: str) -> tuple[list[ET.Element], dict[str, str]]:
            defs, sql = [], {}
            for value, pct in CATCHUP.items():
                lines = [f"-- Catch-up research ({value}): +{pct}% toward the nodes of earlier ages, for every major player"
                         + (f" (nodes of DLC {tag[1:]})." if tag else ".")]
                for system in sorted(lists):
                    for i in range(0, len(lists[system]), CATCHUP_CHUNK):
                        mid = f"CA_CATCHUP_{pct}_{system[len('SYSTEM_'):]}{tag}_{i // CATCHUP_CHUNK}"
                        m = ET.Element(f"{g}Modifier", {"id": mid, "collection": "COLLECTION_MAJOR_PLAYERS",
                                                        "effect": "EFFECT_PLAYER_ADJUST_PROGRESSION_TREE_EFFICIENCY"})
                        ET.SubElement(m, f"{g}Argument", {"name": "SystemType"}).text = system
                        ET.SubElement(m, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = \
                            ",".join(lists[system][i:i + CATCHUP_CHUNK])
                        ET.SubElement(m, f"{g}Argument", {"name": "Percent"}).text = str(pct)
                        defs.append(m)
                        lines.append(f"INSERT INTO GameModifiers (ModifierId) VALUES ('{mid}');")
                sql[value] = "\n".join(lines) + "\n"
            return defs, sql

        defs, sql = modifiers(nodes, "")
        per_gate = {gate: modifiers(lists, "_" + re.sub(r"[^A-Z0-9]+", "_", dlc_gate_id(gate).upper()))
                    for gate, lists in sorted(dlc_nodes.items())}
        counts = {s: len(v) for s, v in nodes.items()}
        for lists in dlc_nodes.values():
            for s, v in lists.items():
                counts[f"{s} (DLC)"] = counts.get(f"{s} (DLC)", 0) + len(v)
        return defs, sql, counts, per_gate

    def effects_xml(self, defs) -> ET.Element:
        root = ET.Element("{GameEffects}GameEffects")
        markers = [GATE_MODIFIER[a] for a in GATES] + [CIVIC_GATE_MODIFIER[a] for a in GATES]
        for mid in markers:
            m = ET.SubElement(root, "{GameEffects}Modifier", {"id": mid, "collection": "COLLECTION_OWNER",
                                                             "effect": "EFFECT_DO_NOTHING"})
            s = ET.SubElement(m, "{GameEffects}String", {"context": "Description"})
            s.text = f"LOC_{mid}_DESCRIPTION"
        known = set(markers)
        for el in defs:
            if el.get("id") not in known:
                known.add(el.get("id"))
                root.append(el)
        return root


def cross_age_upgrades(sims: dict) -> list[tuple[str, str]]:
    """(unit, upgrade) links from the last military unit of each class in one age to the next age's
    base unit of that class (the next age's Unit_ShadowReplacements). The base game has no upgrade
    across ages because the transition remakes units; with every unit kept, an old army would stay
    at its old tier (units at the end of a chain in every run: Phalanx, Archer, Pikeman...).
    sims: the base game with DLC per age."""
    out = []
    for age, nxt in (("AGE_ANTIQUITY", "AGE_EXPLORATION"), ("AGE_EXPLORATION", "AGE_MODERN")):
        q = lambda sql: sims[age].db.execute(sql).fetchall()
        target = dict(sims[nxt].db.execute("SELECT Tag, UnitType FROM Unit_ShadowReplacements "
                                           "WHERE CoreClass = 'CORE_CLASS_MILITARY'").fetchall())
        has_up = {r[0] for r in q("SELECT Unit FROM UnitUpgrades")}
        tags = {}
        for typ, tag in q("SELECT Type, Tag FROM TypeTags ORDER BY Tag"):
            if tag in target:
                tags.setdefault(typ, tag)
        later_units = {r[0] for w, s in sims.items() if later(w, age) for r in s.db.execute("SELECT UnitType FROM Units")}
        for (unit,) in q("SELECT UnitType FROM Units WHERE CanTrain = 1 AND CoreClass = 'CORE_CLASS_MILITARY'"):
            if unit in has_up or unit in later_units or unit not in tags:
                continue  # has an upgrade, or the unit also belongs to a later age's data
            if target[tags[unit]] != unit:
                out.append((unit, target[tags[unit]]))
    return sorted(set(out))


def policy_unlocks(sims: dict) -> list[tuple[str, str, int]]:
    """(civic node, policy, unlock depth) of all ages: the policy slot traditions that a main-tree or
    branch-tree civic unlocks (crisis policies left out). Branch trees (Theology, ideologies) are in
    since civs can reach them: the Modern load dropped Evangelism (iteration 20261029-144431). The
    depth matters: 17 policies need the civic's mastery (UnlockDepth 2), and depth 1 would give them
    early (gotcha checker review 5). sims: the base game with DLC per age."""
    out = {}
    for sim in sims.values():
        for node, trad, depth in sim.db.execute(
                "SELECT u.ProgressionTreeNodeType, u.TargetType, u.UnlockDepth FROM ProgressionTreeNodeUnlocks u "
                "JOIN Traditions t ON t.TraditionType = u.TargetType WHERE u.TargetKind = 'KIND_TRADITION' "
                "AND t.CultureSlotType = 'POLICY_CULTURE_SLOT' AND t.IsCrisis = 0 "
                "AND (u.ProgressionTreeNodeType LIKE 'NODE_CIVIC_%_MAIN_%' OR u.ProgressionTreeNodeType LIKE 'NODE_CIVIC_%_BRANCH_%')"):
            out.setdefault((node, trad, int(depth or 1)), None)
    # Main-tree rows first, in the order of 0.2.1: the list position is part of each modifier id
    # (policy_keep_modifiers), and the ids are game modifiers in saved games, so they must not change.
    # The branch-tree rows (new in 0.3.0) come after them.
    return sorted(k for k in out if "_MAIN_" in k[0]) + sorted(k for k in out if "_MAIN_" not in k[0])


def policy_keep_modifiers(pairs: list[tuple[str, str, int]]) -> list[ET.Element]:
    g = "{GameEffects}"
    out = []
    for i, (node, trad, depth) in enumerate(pairs):
        m = ET.Element(f"{g}Modifier", {"id": f"CA_KEEP_{trad}_{i}", "collection": "COLLECTION_MAJOR_PLAYERS",
                                        "effect": "EFFECT_PLAYER_UNLOCK_TRADITION", "permanent": "true"})
        reqs = ET.SubElement(m, f"{g}SubjectRequirements")
        r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE"})
        ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = node
        ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = str(depth)
        ET.SubElement(m, f"{g}Argument", {"name": "Tradition"}).text = trad
        out.append(m)
    return out


def card_grant_modifiers(game: Path) -> list[ET.Element]:
    """Copies (CA_CARD_<id>) of the card modifiers (advanced start and transition legacy cards) that
    grant a named Exploration or Modern node (EFFECT_PLAYER_GRANT_PROGRESSION, NODE_SPECIFIC), with
    that age's Breakthrough of the node's tree (tech or civic) as an extra owner requirement."""
    g = "{GameEffects}"
    out = []
    for age, short in (("AGE_EXPLORATION", "EX"), ("AGE_MODERN", "MO")):
        data = game / "Base" / "modules" / age.lower().replace("_", "-") / "data"
        for f in (data / "advanced-start-gameeffects.xml", data / "age-transition-gameeffects.xml"):
          for el in ET.parse(f).getroot():
            if c.strip_ns(el.tag) != "Modifier" or el.get("effect") != "EFFECT_PLAYER_GRANT_PROGRESSION":
                continue
            args = {a.get("name"): a.text for a in el if c.strip_ns(a.tag) == "Argument"}
            # Boosts (AgeTransitionBoostableNodes) complete nothing; only grants of a named node.
            if args.get("FreeProgressionType") != "FREE_PROGRESSION_NODE_SPECIFIC" or f"_{short}_" not in (args.get("NodeType") or ""):
                continue
            m = ET.fromstring(ET.tostring(el))
            m.set("id", f"CA_CARD_{el.get('id')}")
            reqs = next((ch for ch in m if c.strip_ns(ch.tag) == "OwnerRequirements"), None)
            if reqs is None:
                reqs = ET.Element(f"{g}OwnerRequirements")
                m.insert(0, reqs)
            r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE"})
            gate = CIVIC_GATES[age] if args["NodeType"].startswith("NODE_CIVIC_") else GATES[age]
            ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = gate
            ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = "1"
            out.append(m)
    return out


def civ_ability_modifiers(game: Path, sims: dict) -> tuple[list[ET.Element], list[str], list[str]]:
    """Copies (CA_GATE_<id>) of the modifiers of each trait that only one Exploration or Modern civ has,
    with that age's Breakthrough as an extra owner requirement; the TraitModifiers updates; and the
    modifier ids left out (not found in the game effects files, or an owner set that tests ANY).
    sims: the base game with DLC per age."""
    g = "{GameEffects}"
    found = {}
    files = sorted((game / "Base" / "modules").glob("*/data/**/*.xml")) + sorted((game / "DLC").glob("*/modules/**/*.xml"))
    for f in files:
        try:
            root = ET.parse(f).getroot()
        except ET.ParseError:
            continue
        if c.strip_ns(root.tag) != "GameEffects":
            continue
        for el in root:
            if c.strip_ns(el.tag) == "Modifier" and el.get("id"):
                found.setdefault(el.get("id"), el)
    out, sql, skipped, done = [], [], [], set()
    for age in ("AGE_EXPLORATION", "AGE_MODERN"):
        db = sims[age].db
        civs = {r[0] for r in db.execute("SELECT CivilizationType FROM LegacyCivilizations WHERE Age = ?", (age,))}
        pairs = db.execute("SELECT CivilizationType, TraitType FROM CivilizationTraits").fetchall()
        uses = {}
        for civ, trait in pairs:
            uses[trait] = uses.get(trait, 0) + 1
        traits = sorted({t for civ, t in pairs if civ in civs and uses[t] == 1})
        for trait, mid in db.execute("SELECT TraitType, ModifierId FROM TraitModifiers WHERE TraitType IN (%s)"
                                     % ",".join("?" * len(traits)), traits).fetchall():
            el = found.get(mid)
            reqs = None if el is None else next((ch for ch in el if c.strip_ns(ch.tag) == "OwnerRequirements"), None)
            if el is None or (reqs is not None and reqs.get("type", "REQUIREMENTSET_TEST_ALL") != "REQUIREMENTSET_TEST_ALL"):
                skipped.append(mid)
                continue
            if mid not in done:
                done.add(mid)
                m = ET.fromstring(ET.tostring(el))
                m.set("id", f"CA_GATE_{mid}")
                reqs = next((ch for ch in m if c.strip_ns(ch.tag) == "OwnerRequirements"), None)
                if reqs is None:
                    reqs = ET.Element(f"{g}OwnerRequirements")
                    m.insert(0, reqs)
                r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE"})
                ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = GATES[age]
                ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = "1"
                out.append(m)
            sql.append(f"UPDATE TraitModifiers SET ModifierId = 'CA_GATE_{mid}' WHERE TraitType = '{trait}' AND ModifierId = '{mid}';")
    return out, sql, sorted(set(skipped))


# The Exploration civ trait's free ship, in the base game and as the Pirate Republic DLC changes it.
FREE_SHIPS = ["TRAIT_MOD_FREE_SHIP", "TRAIT_MOD_FREE_SHIP_REDUX", "TRAIT_MOD_FREE_SLOOP"]


def free_ship_modifiers(game: Path) -> list[ET.Element]:
    """Copies (id CA_<id>) of each free-ship modifier found in the Exploration and DLC game effects,
    with the Exploration Breakthrough as an extra owner requirement."""
    g = "{GameEffects}"
    files = sorted((game / "Base" / "modules" / "age-exploration" / "data").glob("*gameeffects*.xml"))
    files += sorted((game / "DLC").glob("*/modules/data/*gameeffects*.xml"))
    found = {}
    for f in files:
        for el in ET.parse(f).getroot():
            if c.strip_ns(el.tag) == "Modifier" and el.get("id") in FREE_SHIPS:
                found.setdefault(el.get("id"), el)
    out = []
    for mid, el in found.items():
        m = ET.fromstring(ET.tostring(el))
        m.set("id", f"CA_{mid}")
        reqs = next((ch for ch in m if c.strip_ns(ch.tag) == "OwnerRequirements"), None)
        if reqs is None:
            reqs = ET.Element(f"{g}OwnerRequirements")
            m.insert(0, reqs)
        r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE"})
        ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = GATES["AGE_EXPLORATION"]
        ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = "1"
        out.append(m)
    return out


def tot_reveal_modifiers(game: Path) -> dict[str, tuple[str, str, ET.Element]]:
    """Age -> (trait, modifier id, copy CA_<id>) for the modifier that reveals the age's Test of Time
    civic tree (EFFECT_PLAYER_REVEAL_CULTURE_TREE on a *_TEST_OF_TIME tree, attached to a trait in
    that age's data), with the civic Breakthrough of that age as an extra owner requirement."""
    g = "{GameEffects}"
    out = {}
    for age in GATES:
        data = game / "Base" / "modules" / age.lower().replace("_", "-") / "data"
        defs = {}
        for f in sorted(data.glob("*gameeffects*.xml")):
            for el in ET.parse(f).getroot():
                args = {a.get("name"): a.text for a in el if c.strip_ns(a.tag) == "Argument"}
                if (c.strip_ns(el.tag) == "Modifier" and el.get("effect") == "EFFECT_PLAYER_REVEAL_CULTURE_TREE"
                        and (args.get("ProgressionTreeType") or "").endswith("_TEST_OF_TIME")):
                    defs[el.get("id")] = el
        for f in sorted(data.glob("civilizations-*.xml")):
            for table in ET.parse(f).getroot():
                if c.strip_ns(table.tag) != "TraitModifiers":
                    continue
                for row in table:
                    mid = row.get("ModifierId")
                    if mid in defs and age not in out:
                        m = ET.fromstring(ET.tostring(defs[mid]))
                        m.set("id", f"CA_{mid}")
                        reqs = ET.Element(f"{g}OwnerRequirements")
                        m.insert(0, reqs)
                        r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE"})
                        ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = CIVIC_GATES[age]
                        ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = "1"
                        out[age] = (row.get("TraitType"), mid, m)
        if age not in out:
            raise SystemExit(f"No Test of Time tree reveal found for {age} (game patch?)")
    return out


def syncretism_modifiers(game: Path) -> list[tuple[str, str, ET.Element, str]]:
    """(node, modifier id, copy CA_<id>_<age>, age) for each age's Test of Time node that unlocks the syncretic
    choice (EFFECT_PLAYER_GRANT_SYNCRETIC_CHOICE, a legacy civ), with that world age as an extra owner requirement,
    and for a later age also that age's Breakthrough tech. One copy per age: the base modifier is shared by all
    ages. The Antiquity copy (Antiquity has no Breakthrough) is used only in the later worlds (rule 5j): there the
    Antiquity Test of Time tree comes back (its reveal is in the joined civic tree), and its Syncretism, completed
    again or applied again at a transition load, gave a second legacy civ of that world before the civ's
    Breakthrough (Spain, the French Empire's Formal Garden 77 turns before its Modern Breakthrough,
    20261217-011954-w4; 26 starts in the runs of 2026-12-07 to 2026-12-17)."""
    g = "{GameEffects}"
    defs = {}
    for f in sorted((game / "Base" / "modules").glob("*/data/*gameeffects*.xml")):
        for el in ET.parse(f).getroot():
            if c.strip_ns(el.tag) == "Modifier" and el.get("effect") == "EFFECT_PLAYER_GRANT_SYNCRETIC_CHOICE":
                defs.setdefault(el.get("id"), el)
    out = []
    for age in AGES:
        for f in sorted((game / "Base" / "modules" / age.lower().replace("_", "-") / "data").glob("progression-trees-*.xml")):
            for table in ET.parse(f).getroot():
                if c.strip_ns(table.tag) != "ProgressionTreeNodeUnlocks":
                    continue
                for row in table:
                    mid = row.get("TargetType")
                    if mid not in defs:
                        continue
                    m = ET.fromstring(ET.tostring(defs[mid]))
                    m.set("id", f"CA_{mid}_{SHORT[age]}")
                    reqs = ET.Element(f"{g}OwnerRequirements")
                    m.insert(0, reqs)
                    if age in GATES:
                        r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE"})
                        ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = GATES[age]
                        ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = "1"
                    # In its own age only: in a later world the kept tree (rule 5i) applied it again at the
                    # load, with that world's legacy civs, a second legacy civ the base game does not give.
                    r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_GAME_AGE_TYPE_MATCH"})
                    ET.SubElement(r, f"{g}Argument", {"name": "AgeType"}).text = age
                    out.append((row.get("ProgressionTreeNodeType"), mid, m, age))
    if sorted(a for *_, a in out) != sorted(AGES):
        raise SystemExit(f"Expected one Syncretism node per age, found {[(n, a) for n, _, _, a in out]} (game patch?)")
    return out


def text_xml() -> str:
    rows = []
    for age, gate in GATES.items():
        rows += [(f"LOC_{gate}_NAME", f"{NAME[age]} Breakthrough"),
                 (f"LOC_{gate}_DESCRIPTION", f"Your civilization enters the {NAME[age]} Age. Opens the {NAME[age]} technologies."),
                 (f"LOC_{GATE_MODIFIER[age]}_DESCRIPTION", f"Enter the {NAME[age]} Age. Opens the {NAME[age]} technologies.")]
        rows += [(f"LOC_{CIVIC_GATES[age]}_NAME", f"{NAME[age]} Breakthrough"),
                 (f"LOC_{CIVIC_GATES[age]}_DESCRIPTION",
                  f"Your culture enters the {NAME[age]} Age. Opens the {NAME[age]} civics and your civilization's "
                  f"{NAME[age]} civic tree. The {NAME[age]} technologies need the {NAME[age]} Breakthrough technology."),
                 (f"LOC_{CIVIC_GATE_MODIFIER[age]}_DESCRIPTION", f"Opens the {NAME[age]} civics.")]
    rows += [("LOC_CA_YOUR_AGE", "Your age"), ("LOC_CA_WORLD_AGE", "World age")]
    # The age banner's position (Options > Interface; ui/ca-civ-age.js).
    rows += [("LOC_OPTIONS_GROUP_CONTINUOUS_AGES", "Continuous Ages"),
             ("LOC_CA_OPTION_BANNER_POSITION", "Age banner position"),
             ("LOC_CA_OPTION_BANNER_POSITION_DESCRIPTION",
              "Where the banner with your age and the world age shows. Choose another place if it covers the banner of another mod."),
             ("LOC_CA_BANNER_TOP_CENTER", "Top center"), ("LOC_CA_BANNER_TOP_CENTER_LOWER", "Top center lower"),
             ("LOC_CA_BANNER_TOP_LEFT", "Top left"), ("LOC_CA_BANNER_TOP_RIGHT", "Top right"),
             ("LOC_CA_BANNER_BOTTOM_LEFT", "Bottom left"), ("LOC_CA_BANNER_BOTTOM_CENTER", "Bottom center"),
             ("LOC_CA_BANNER_BOTTOM_RIGHT", "Bottom right"), ("LOC_CA_BANNER_HIDDEN", "Hidden")]
    rows += [("LOC_CA_CATCHUP_NAME", "Catch-up Research"),
             ("LOC_CA_CATCHUP_DESCRIPTION",
              "Continuous Ages: after each world age transition, all techs and civics of earlier ages, and the "
              "Breakthrough into the world age, are easier to research for every civilization."),
             ("LOC_CA_CATCHUP_OFF_NAME", "Off"),
             ("LOC_CA_CATCHUP_OFF_DESCRIPTION", "No change to research."),
             ("LOC_CA_CATCHUP_50_NAME", "+50%"),
             ("LOC_CA_CATCHUP_50_DESCRIPTION", "These nodes cost two thirds (about a third fewer turns)."),
             ("LOC_CA_CATCHUP_100_NAME", "+100%"),
             ("LOC_CA_CATCHUP_100_DESCRIPTION", "These nodes cost half (half the turns).")]
    # Rule 2s: the Civilopedia finds a page's history by the node's name. The own Future nodes show the Modern nodes' text.
    rows += [(f"LOC_PEDIA_PAGE_NODE_{s}_CA_FUTURE_{s}_{NAME[age].upper()}_CHAPTER_HISTORY_PARA_1",
              f"{{LOC_PEDIA_PAGE_{modern}_CHAPTER_HISTORY_PARA_1}}")
             for age in AGES[:-1] for s, modern in (("TECH", "NODE_TECH_MO_FUTURE_TECH"), ("CIVIC", "NODE_CIVIC_MO_MAIN_FUTURE_CIVIC"))]
    body = "\n".join(f'\t\t<Row Tag="{t}">\n\t\t\t<Text>{v}</Text>\n\t\t</Row>' for t, v in rows)
    return f'<?xml version="1.0" encoding="utf-8"?>\n<Database>\n\t<EnglishText>\n{body}\n\t</EnglishText>\n</Database>\n'


def config_xml() -> str:
    """The Catch-up Research setup option (game setup, Game Options)."""
    values = [("CA_CATCHUP_OFF", "LOC_CA_CATCHUP_OFF")] + [(v, f"LOC_{v}") for v in CATCHUP]
    rows = "\n".join(f'\t\t<Row Domain="CaCatchUpValues" Value="{v}" Name="{loc}_NAME" Description="{loc}_DESCRIPTION" '
                     f'SortIndex="{i}"/>' for i, (v, loc) in enumerate(values))
    return f"""<?xml version="1.0" encoding="utf-8"?>
<Database>
	<Parameters>
		<Row ParameterID="{CATCHUP_KEY}" Name="LOC_CA_CATCHUP_NAME" Description="LOC_CA_CATCHUP_DESCRIPTION" Domain="CaCatchUpValues" Hash="0" DefaultValue="CA_CATCHUP_OFF" ConfigurationGroup="Game" ConfigurationKey="{CATCHUP_KEY}" GroupId="GameOptions" ChangeableAfterGameStart="0" SortIndex="148"/>
	</Parameters>
	<DomainValues>
{rows}
	</DomainValues>
</Database>
"""


def item_lines(items, indent=5):
    return "\n".join("\t" * indent + f"<Item>{i}</Item>" for i in items)


def modinfo_xml(builds: list[WorldBuild], checks: bool, fast, game: Path) -> str:
    name = MOD_NAME if fast is None else f"{MOD_NAME} (FAST TEST: techs at {fast:.0%} cost)"
    crit = "\n".join(f'\t\t<Criteria id="world-{b.w}">\n\t\t\t<AgeInUse>{b.world}</AgeInUse>\n\t\t</Criteria>' for b in builds)
    groups = []
    for b in builds:
        # The catch-up of copied DLC trees (catchup): with the option value and the DLC gate's modules.
        dlc_catchup = [((value, gate), item, f"-{dlc_gate_id(gate)}", "".join(f"\n\t\t\t<ModInUse>{m}</ModInUse>" for m in gate))
                       for (value, gate), item in b.catchup_dlc_items.items()]
        for key, item, suffix, mods in [(value, item, "", "") for value, item in b.catchup_items.items()] + dlc_catchup:
            value = key[0] if isinstance(key, tuple) else key
            cid = f"world-{b.w}-catchup-{CATCHUP[value]}{suffix}"
            crit += (f'\n\t\t<Criteria id="{cid}">\n\t\t\t<AgeInUse>{b.world}</AgeInUse>\n'
                     f'\t\t\t<ConfigurationValueMatches>\n\t\t\t\t<Group>Game</Group>\n'
                     f'\t\t\t\t<ConfigurationId>{CATCHUP_KEY}</ConfigurationId>\n\t\t\t\t<Value>{value}</Value>\n'
                     f'\t\t\t</ConfigurationValueMatches>{mods}\n\t\t</Criteria>')
            groups.append(f"""		<ActionGroup id="ca-{b.w}-catchup-{CATCHUP[value]}{suffix}" scope="game" criteria="{cid}">
			<Properties><LoadOrder>210</LoadOrder></Properties>
			<Actions>
				<UpdateDatabase>
					<Item>{item}</Item>
				</UpdateDatabase>
			</Actions>
		</ActionGroup>""")
        groups.append(f"""		<ActionGroup id="ca-{b.w}-content" scope="game" criteria="world-{b.w}">
			<Properties><LoadOrder>100</LoadOrder></Properties>
			<Actions>
				<UpdateDatabase>
{item_lines(b.items)}
				</UpdateDatabase>
			</Actions>
		</ActionGroup>
		<ActionGroup id="ca-{b.w}-rules" scope="game" criteria="world-{b.w}">
			<Properties><LoadOrder>200</LoadOrder></Properties>
			<Actions>
				<UpdateDatabase>
					<Item>data/{b.w}/continuous-ages-effects.xml</Item>
					<Item>data/{b.w}/continuous-ages-rules.sql</Item>
				</UpdateDatabase>
			</Actions>
		</ActionGroup>
		<ActionGroup id="ca-{b.w}-text" scope="game" criteria="world-{b.w}">
			<Actions>
				<UpdateText>
{item_lines(b.text_items)}
				</UpdateText>
			</Actions>
		</ActionGroup>""")
        # DLC content of the other ages: only with its DLC (dlc_gate), after the base game's copies.
        for gate in list(b.dlc_items) + [g for g in b.dlc_text_items if g not in b.dlc_items]:
            cid = f"world-{b.w}-{dlc_gate_id(gate)}"
            mods = "".join(f"\n\t\t\t<ModInUse>{m}</ModInUse>" for m in gate)
            crit += f'\n\t\t<Criteria id="{cid}">\n\t\t\t<AgeInUse>{b.world}</AgeInUse>{mods}\n\t\t</Criteria>'
            actions = ""
            if b.dlc_items.get(gate):
                actions += f"\t\t\t\t<UpdateDatabase>\n{item_lines(b.dlc_items[gate])}\n\t\t\t\t</UpdateDatabase>\n"
            if b.dlc_text_items.get(gate):
                actions += f"\t\t\t\t<UpdateText>\n{item_lines(b.dlc_text_items[gate])}\n\t\t\t\t</UpdateText>\n"
            groups.append(f"""		<ActionGroup id="ca-{b.w}-{dlc_gate_id(gate)}" scope="game" criteria="{cid}">
			<Properties><LoadOrder>110</LoadOrder></Properties>
			<Actions>
{actions}			</Actions>
		</ActionGroup>""")
            # Rule 2n for the nodes of this gate's copied trees: with the rules (after the copies), only with the DLC.
            if b.mastery_dlc_items.get(gate):
                groups.append(f"""		<ActionGroup id="ca-{b.w}-mastery-{dlc_gate_id(gate)}" scope="game" criteria="{cid}">
			<Properties><LoadOrder>200</LoadOrder></Properties>
			<Actions>
				<UpdateDatabase>
{item_lines(b.mastery_dlc_items[gate])}
				</UpdateDatabase>
			</Actions>
		</ActionGroup>""")
    checks_group = """
		<ActionGroup id="ca-checks" scope="game" criteria="always">
			<Actions>
				<UIScripts>
					<Item>ui/ca-checks.js</Item>
				</UIScripts>
			</Actions>
		</ActionGroup>""" if checks else ""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<Mod id="{MOD_ID}" version="1" xmlns="ModInfo">
	<Properties>
		<Name>{name}</Name>
		<Description>{escape(MOD_DESCRIPTION.format(mod_version=MOD_VERSION, game_version=game_version(game)["product_version"] or "(unknown version)"))}</Description>
		<Authors>Continuous Ages project</Authors>
		<AffectsSavedGames>1</AffectsSavedGames>
	</Properties>
	<Dependencies>
		<Mod id="base-standard" title="LOC_MODULE_BASE_STANDARD_NAME" />
	</Dependencies>
	<References>
		<Mod id="age-antiquity" title="LOC_MODULE_AGE_ANTIQUITY_NAME" />
		<Mod id="age-exploration" title="LOC_MODULE_AGE_EXPLORATION_NAME" />
		<Mod id="age-modern" title="LOC_MODULE_AGE_MODERN_NAME" />
	</References>
	<ActionCriteria>
{crit}
		<Criteria id="always">
			<AlwaysMet></AlwaysMet>
		</Criteria>
	</ActionCriteria>
	<ActionGroups>
{chr(10).join(groups)}
		<ActionGroup id="ca-ui" scope="game" criteria="always">
			<Actions>
				<UIScripts>
					<Item>ui/ca-civ-age.js</Item>
					<Item>ui/ca-tree-layout.js</Item>
				</UIScripts>
			</Actions>
		</ActionGroup>
		<ActionGroup id="ca-icons" scope="game" criteria="always">
			<Actions>
				<UpdateIcons>
					<Item>{MASTERY_ICONS}</Item>
				</UpdateIcons>
			</Actions>
		</ActionGroup>
		<ActionGroup id="ca-transition" scope="game" criteria="always">
			<Actions>
				<ImportFiles>
					<Item>scripts/age-transition-post-load.js</Item>
				</ImportFiles>
			</Actions>
		</ActionGroup>{checks_group}
		<ActionGroup id="ca-text" scope="game" criteria="always">
			<Actions>
				<UpdateText>
					<Item>text/en_us/ContinuousAgesText.xml</Item>
				</UpdateText>
			</Actions>
		</ActionGroup>
		<ActionGroup id="ca-shell-text" scope="shell" criteria="always">
			<Actions>
				<UpdateDatabase>
					<Item>config/continuous-ages-config.xml</Item>
				</UpdateDatabase>
				<UpdateText>
					<Item>text/en_us/ContinuousAgesText.xml</Item>
				</UpdateText>
			</Actions>
		</ActionGroup>
	</ActionGroups>
</Mod>
"""


def control_modinfo_xml(age_points: int | None = None) -> str:
    """A control build (build_mod.py --control, test only): the base game with the mod's logging and the automation
    test, and none of its data, rules or transition script. A run with it shows what the base game does in the same
    setup (for example the AI's civ choice at a transition with Time-Tested civs). With --age-points, the one data
    change is the age length (data/control-age-points.sql), so that a test reaches a world transition quickly."""
    age_group = ""
    if age_points:
        (OUT / "data").mkdir(parents=True, exist_ok=True)
        (OUT / "data" / "control-age-points.sql").write_text(
            f"-- Control build, test setting: each world age ends at {age_points} points.\n"
            f"UPDATE AgeProgressions SET MaxPoints_Abbreviated = {age_points}, MaxPoints_Standard = {age_points}, "
            f"MaxPoints_Long = {age_points};\n", encoding="utf-8")
        age_group = """
		<ActionGroup id="ca-control-age-points" scope="game" criteria="always">
			<Properties><LoadOrder>200</LoadOrder></Properties>
			<Actions>
				<UpdateDatabase>
					<Item>data/control-age-points.sql</Item>
				</UpdateDatabase>
			</Actions>
		</ActionGroup>"""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<Mod id="{MOD_ID}" version="1" xmlns="ModInfo">
	<Properties>
		<Name>{MOD_NAME} - CONTROL (base game rules)</Name>
		<Description>Test build: logging only, no rules.</Description>
		<Authors>Continuous Ages project</Authors>
		<AffectsSavedGames>0</AffectsSavedGames>
	</Properties>
	<Dependencies>
		<Mod id="base-standard" title="LOC_MODULE_BASE_STANDARD_NAME" />
	</Dependencies>
	<ActionCriteria>
		<Criteria id="always">
			<AlwaysMet></AlwaysMet>
		</Criteria>
	</ActionCriteria>
	<ActionGroups>
		<ActionGroup id="ca-ui" scope="game" criteria="always">
			<Actions>
				<UIScripts>
					<Item>ui/ca-civ-age.js</Item>
					<Item>ui/ca-checks.js</Item>
				</UIScripts>
				<UpdateText>
					<Item>text/en_us/ContinuousAgesText.xml</Item>
				</UpdateText>
			</Actions>
		</ActionGroup>{age_group}
	</ActionGroups>
</Mod>
"""


def age_starter_items(sims: dict) -> dict:
    """Generic units and buildings that a later age makes available at its start (no unlock row).
    With all ages loaded, every civ could build them from turn 1, so they get their age's gate
    as their unlock. Civ-unique items stay as they are: their civ's trait gates them.
    sims: the base game (no mod) per world age, before any content is added."""
    def items(sim):
        q = lambda sql: {r[0] for r in sim.db.execute(sql)}
        unlocked = q("SELECT TargetType FROM ProgressionTreeNodeUnlocks")
        units = q("SELECT UnitType FROM Units WHERE CanTrain = 1 AND TraitType IS NULL")
        buildings = q("SELECT c.ConstructibleType FROM Constructibles c JOIN Buildings b USING (ConstructibleType) "
                      "WHERE c.ConstructibleClass = 'BUILDING' AND b.TraitType IS NULL")
        return {"KIND_UNIT": units - unlocked, "KIND_CONSTRUCTIBLE": buildings - unlocked,
                "all": q("SELECT UnitType FROM Units UNION SELECT ConstructibleType FROM Constructibles")}
    per_age = {a: items(s) for a, s in sims.items()}
    out = {}
    for age in GATES:
        # New in this age: not in any earlier age's data. (A later age can keep an older item,
        # for example the Modern data keeps the Exploration Bazaar.)
        earlier = set().union(*(per_age[o]["all"] for o in AGES[:AGES.index(age)]))
        out[age] = {k: sorted(per_age[age][k] - earlier) for k in ("KIND_UNIT", "KIND_CONSTRUCTIBLE")}
    return out


def civ_age_content(sims: dict) -> dict:
    """Civ content of the later ages: the civic trees of that age other than the main tree (each
    civ's unique tree, the Test of Time tree, the branch trees; rule 2f uses them), and the unique
    units, buildings and improvements of that age's civs that have no unlock row. A civ's age is
    the age of its unique tree (TREE_CIVICS_<age>_<civ>). At a world transition a civ behind its
    gate still gets a civ of the new age, or keeps its civ and gets the Test of Time tree and
    another civ's tree (Rome: Norman, then Great Britain), so the items need the gate of that age
    (iterations 20261024-205920 and 20261024-214035).
    sims: the base game with DLC (no mod) per age."""
    out = {}
    for age in GATES:
        q = lambda sql, *a: sims[age].db.execute(sql, a).fetchall()
        civs = {r[0] for r in q("SELECT CivilizationType FROM Civilizations")}
        all_trees = [r[0] for r in q("SELECT ProgressionTreeType FROM ProgressionTrees WHERE SystemType = "
                                     "'SYSTEM_CULTURE' AND AgeType = ?", age) if r[0] not in CIVIC_TREES]
        trees = {}
        for tree in all_trees:
            civ = "CIVILIZATION_" + tree[len(f"TREE_CIVICS_{SHORT[age]}_"):]
            if tree.startswith(f"TREE_CIVICS_{SHORT[age]}_") and civ in civs:
                trees[tree] = civ
        # A trait of exactly one civ of this age.
        civ_list = ", ".join(repr(v) for v in trees.values())
        traits = {r[0] for r in q(f"SELECT TraitType FROM CivilizationTraits WHERE CivilizationType IN ({civ_list}) "
                                  "AND TraitType IN (SELECT TraitType FROM CivilizationTraits GROUP BY TraitType "
                                  "HAVING COUNT(*) = 1)")}
        unlocked = {r[0] for r in q("SELECT TargetType FROM ProgressionTreeNodeUnlocks")}
        items = {"KIND_UNIT": set(), "KIND_CONSTRUCTIBLE": set()}
        for table, key, kind in (("Units", "UnitType", "KIND_UNIT"), ("Buildings", "ConstructibleType", "KIND_CONSTRUCTIBLE"),
                                 ("Improvements", "ConstructibleType", "KIND_CONSTRUCTIBLE")):
            items[kind] |= {t for t, tr in q(f"SELECT {key}, TraitType FROM {table} WHERE TraitType IS NOT NULL")
                            if tr in traits and t not in unlocked}
        out[age] = {"trees": sorted(all_trees), "items": {k: sorted(v) for k, v in items.items()}}
    return out


def world_trait_locks(sims: dict) -> dict[str, list[tuple[str, str]]]:
    """Rule 2q: {world: [(unit, trait)]} for each unit that the base game locks with a trait in that world's data
    while the data of a later age has the same unit with no trait. The base game uses such a trait to keep a unit
    out of an earlier world (age-antiquity/data/units.xml: UNIT_FLEET_COMMANDER has TRAIT_UNLOCK_FLEET_COMMANDER,
    which only Yi Sun-sin has). With the joined tree the later age's unlock is in the earlier world too, but the
    trait still blocked the unit: no civ trained a Fleet Commander in the Antiquity world after its Exploration
    Breakthrough and Astronomy (player report of 2026-12-15; scenarios/fleet_commander.js, 20261215-101623-w1).
    sims: the base game with DLC (no mod) per age."""
    traits = {age: dict(sims[age].db.execute("SELECT UnitType, TraitType FROM Units")) for age in AGES}
    out = {}
    for age in AGES:
        out[age] = sorted((u, t) for u, t in traits[age].items() if t and any(
            later(nxt, age) and u in traits[nxt] and traits[nxt][u] is None for nxt in AGES))
    return out


# Rule 2r: the rows of a deleted type that the restore copies. Content tables (classification.py) and the transition
# retains (rule 2c adds them for every unit anyway); a cascade row in another table is left out and printed.
RESTORE_EXTRA_TABLES = {"Unit_TransitionRetains"}


def cascade_rows(sim: c.Simulator, type_: str) -> dict[str, list[dict]]:
    """{table: [row]}: the rows that the schema's delete triggers remove with the Types row of type_ (the rows keyed by
    it: Units, Unit_Stats, TypeTags, ...), found by deleting it in a copy of the database. Hash columns are left out
    (the insert triggers fill them). A BOOLEAN value that the simulator keeps as text ('TRUE': base-standard's
    WMDCapable="TRUE") becomes 1 or 0, as the game's XML loader stores it. The build stops when the delete changes rows
    without removing them (an ON DELETE SET NULL trigger): the restore would not put such a value back."""
    copy_db = sqlite3.connect(":memory:")
    sim.db.backup(copy_db)
    tables = [n for (n,) in copy_db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    count = lambda db, n: db.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0]
    before = {n: count(copy_db, n) for n in tables}
    changes = copy_db.total_changes
    copy_db.execute("DELETE FROM Types WHERE Type = ?", (type_,))
    changed = copy_db.total_changes - changes  # rows deleted, updated or inserted, by the statement and its triggers
    deleted = sum(before[n] - count(copy_db, n) for n in tables)
    if changed != deleted:
        raise SystemExit(f"rule 2r: deleting {type_} changes {changed - deleted} row(s) without removing them (a SET NULL "
                         f"trigger?): the restore would not put those values back (review the case)")
    out = {}
    for n in tables:
        if count(copy_db, n) == before[n]:
            continue
        info = list(copy_db.execute(f'PRAGMA table_info("{n}")'))
        cols = [r[1] for r in info]
        boolean = {r[1] for r in info if (r[2] or "").upper() == "BOOLEAN"}
        value = lambda k, v: ({"true": 1, "false": 0}.get(v.lower(), v) if k in boolean and isinstance(v, str) else v)
        gone = set(sim.db.execute(f'SELECT * FROM "{n}"')) - set(copy_db.execute(f'SELECT * FROM "{n}"'))
        out[n] = [{k: value(k, v) for k, v in zip(cols, r) if k != "Hash"} for r in sorted(gone, key=repr)]
    copy_db.close()
    return out


def world_deleted_types(game: Path, sims: dict) -> dict[str, list[tuple[str, str, str, dict]]]:
    """Rule 2r: {world: [(type, kind, source world, {table: [row]})]} for each content type (classification.py) that a
    file of the world's own load inserts and the same load deletes again, while another world's base data keeps it.
    The base game keeps such a type out of an earlier world this way: base-standard/data/units.xml defines the Squadron,
    Carrier and Aerodrome Commanders for every world, and age-antiquity/data/units.xml:4-6 and
    age-exploration/data/units.xml:4-6 delete them. The joined tree still has their Modern unlocks (Flight,
    Mobilization; the Airfield's grant), so a civ ahead of the world could not train or get them (player report of
    2026-12-18). The rows come from the nearest world that defines the type, without DLC: a DLC's own rows for the
    type are left out (they would need the DLC's gate), and a type that only a DLC defines stops the build (review such
    a case first). The second form of rule 2q's question (a trait lock); tools/worldaccount.py lists both forms.
    sims: the base game with DLC (no mod) per age."""
    mods = c.load_base_modules(game, include_dlc=True)
    types = {a: dict(sims[a].db.execute("SELECT Type, Kind FROM Types")) for a in AGES}
    plain = {}
    out = {}
    for age in AGES:
        inserted = {}
        for path in c.database_items(c.applicable_groups(mods, age)):
            if path.suffix.lower() != ".xml":
                continue
            for tbl in ET.parse(path).getroot():
                if c.strip_ns(tbl.tag) != "Types":
                    continue
                for op in tbl:
                    if c.strip_ns(op.tag) in ("Row", "InsertOrIgnore", "Replace"):
                        t = op.get("Type") or (op.findtext("Type") or "").strip()
                        if t:
                            inserted[t] = op.get("Kind") or (op.findtext("Kind") or "").strip()
        out[age] = []
        for t, kind in sorted(inserted.items()):
            if t in types[age] or not cls.type_is_content(kind):
                continue
            sources = [a for a in AGES if a != age and t in types[a]]
            if not sources:
                continue  # deleted in every world: not content of any age
            src = min(sources, key=lambda a: (abs(AGES.index(a) - AGES.index(age)), AGES.index(a)))
            if src not in plain:
                plain[src] = c.simulate(game, src, include_dlc=False)
            if plain[src].db.execute("SELECT 1 FROM Types WHERE Type = ?", (t,)).fetchone() is None:
                raise SystemExit(f"rule 2r: {t} ({kind}) is deleted in the {NAME[age]} world, and only a DLC defines it in the "
                                 f"{NAME[src]} world: its rows need the DLC's gate (review the case)")
            rows = cascade_rows(plain[src], t)
            left = {tb: len(r) for tb, r in rows.items() if tb not in cls.CONTENT_TABLES and tb not in RESTORE_EXTRA_TABLES}
            if left:
                print(f"rule 2r: {t}: cascade rows left out (not content tables): {left}")
            rows = {tb: r for tb, r in rows.items() if tb not in left}
            if not rows.get("Types"):
                raise SystemExit(f"rule 2r: {t}: no Types row in the {NAME[src]} data (the copy found nothing)")
            out[age].append((t, kind, src, rows))
    return out


def sql_literal(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


def restore_sql(type_: str, rows: dict[str, list[dict]]) -> list[str]:
    """Rule 2r: INSERT OR IGNORE statements for the rows of one type, parents first (Types, then the item's table)."""
    order = lambda tb: (0 if tb == "Types" else 1 if tb in ("Units", "Constructibles", "Projects") else 2, tb)
    out = []
    for tb in sorted(rows, key=order):
        for r in rows[tb]:
            cols = ", ".join(f'"{k}"' for k in r)
            out.append(f'INSERT OR IGNORE INTO "{tb}" ({cols}) VALUES ({", ".join(sql_literal(v) for v in r.values())});')
    return out


def check_restored_types(sim: c.Simulator, world: str, restored: list[tuple[str, str, str, dict]]) -> list[str]:
    """Rule 2r's build check: every row that the rule restores is in the built world (a row lost to a conflict or a
    later delete would leave the unit half defined), and no Civilopedia exclude hides its page. Returns the problems."""
    problems = []
    for t, _kind, _src, rows in restored:
        if sim.db.execute("SELECT 1 FROM CivilopediaPageExcludes WHERE PageID = ?", (t,)).fetchone():
            problems.append(f"{t}: CivilopediaPageExcludes still hides its page")
        for tb, rs in rows.items():
            for r in rs:
                cond = " AND ".join(f'"{k}" IS ?' for k in r)
                if sim.db.execute(f'SELECT 1 FROM "{tb}" WHERE {cond}', list(r.values())).fetchone() is None:
                    problems.append(f"{t}: {tb} {r}")
    return problems


def named_absent_types(game: Path, sim: c.Simulator, world: str, sims: dict) -> list[str]:
    """Build check (with rule 2r): a content type (classification.py) that another world's base data defines, that the
    built world lacks, and that the built world still names: in any column of its database (an unlock row, a unit's
    building) or in a GameEffects file that it loads (a modifier argument: the Airfield's grant of the Aerodrome
    Commander). Such a reference points at nothing: the item cannot be trained or given (player report of 2026-12-18).
    Returns the problems."""
    have = {t for (t,) in sim.db.execute("SELECT Type FROM Types")}
    absent = {}
    for a in AGES:
        if a == world:
            continue
        for t, kind in sims[a].db.execute("SELECT Type, Kind FROM Types"):
            if t not in have and cls.type_is_content(kind):
                absent.setdefault(t, kind)
    where = defaultdict(set)
    for (tname,) in sim.db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        for r in sim.db.execute(f'SELECT * FROM "{tname}"'):
            for v in r:
                if isinstance(v, str):
                    for part in v.split(","):
                        if part.strip() in absent:
                            where[part.strip()].add(tname)
    mods = c.load_base_modules(game, include_dlc=True) + [c.parse_modinfo(OUT / f"{MOD_ID}.modinfo")]
    token = re.compile(r"[A-Z][A-Z0-9_]{3,}")
    for path in c.database_items(c.applicable_groups(mods, world, {f"Game/{CATCHUP_KEY}": "CA_CATCHUP_100"})):
        if path.suffix.lower() != ".xml":
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        if "<GameEffects" not in text:
            continue
        for t in set(token.findall(text)) & set(absent):
            where[t].add("GameEffects " + (path.relative_to(OUT).as_posix() if OUT in path.parents else c.rel(path)))
    return [f"{t} ({absent[t]}): named in {sorted(where[t])[:4]}" for t in sorted(where)]


def replace_gaps(sims: dict, civ_content: dict) -> list[tuple[str, str, str, str]]:
    """(unique unit, base unit, trait, age) for each UnitReplaces row that rule 2d turns into a gap: the
    unique unit waits for its age's Breakthrough tech, but the base unit it replaces is in the data of an
    earlier age, so the base game gives it before that Breakthrough. A UnitReplaces row blocks the base
    unit for the civ at all times (the table has no condition), so the civ had neither unit: Mughal had no
    Settler in Antiquity (Zamindar; a player report of 2026-10-30), Mongolia no Army Commander before its
    Breakthrough (Noyan; 34 runs). Rows where the base unit is of the unique unit's age are not gaps.
    Left out: pairs whose base unit the game keeps at a transition (Unit_TransitionRetains: the commanders).
    Such a unit leaves no shadow; at a civ change the game converts the old civ's unique commander to the base
    commander through the UnitReplaces row, with its promotions. Without the row the game removed it (Noyan
    lost in 20261031-155019 and 161244; converted in 23 of 26 transitions before rule 2i). So these civs keep
    the 0.3.0 behavior: no base commander before the gate (docs/known-limits.md, U-COMMANDER-GAP).
    sims: the base game with DLC (no mod) per age."""
    first_age = {}
    retained = set()
    for age in AGES:
        for (unit,) in sims[age].db.execute("SELECT UnitType FROM Units"):
            first_age.setdefault(unit, age)
        retained |= {u for (u,) in sims[age].db.execute("SELECT UnitType FROM Unit_TransitionRetains")}
    out = []
    for age in GATES:
        gated = set(civ_content[age]["items"]["KIND_UNIT"])
        for uu, base, trait in sims[age].db.execute(
                "SELECT r.CivUniqueUnitType, r.ReplacesUnitType, u.TraitType FROM UnitReplaces r "
                "JOIN Units u ON u.UnitType = r.CivUniqueUnitType ORDER BY r.CivUniqueUnitType"):
            if uu in gated and trait and later(age, first_age.get(base, age)) and base not in retained:
                out.append((uu, base, trait, age))
    return sorted(set(out))


def replace_gap_modifiers(gaps) -> list[ET.Element]:
    """Rule 2i: one modifier per gap (CA_REPLACE_<unique unit>), on the unique unit's trait. It disables
    the base unit once the civ has the Breakthrough tech of the unique unit's age, so after the gate the
    civ trains only the unique unit, as the UnitReplaces row did in the base game (the pattern of the base
    game's MOD_PLAYER_RESPAWN_BLOCK_SETTLERS and the Sengoku DLC's MOD_CIV_SENGOKU_NO_MAN).
    Dynamic, without PermanentlyDisabled: with that argument a non-permanent modifier disabled nothing (Ming
    trained Merchants after its gate, iteration 20261031-121009; live probe scenarios/probe_disable_gate.js:
    isBuildDisabled stayed false), while the dynamic form disabled the unit in the turn the gate was granted.
    The dynamic form also ends with the trait: a civ that takes a new civ gets the base unit back."""
    g = "{GameEffects}"
    out = []
    for uu, base, _trait, age in gaps:
        m = ET.Element(f"{g}Modifier", {"id": f"CA_REPLACE_{uu}", "collection": "COLLECTION_OWNER",
                                        "effect": "EFFECT_PLAYER_DISABLE_BUILD_UNIT"})
        reqs = ET.SubElement(m, f"{g}OwnerRequirements")
        r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE"})
        ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = GATES[age]
        ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = "1"
        ET.SubElement(m, f"{g}Argument", {"name": "UnitType"}).text = base
        out.append(m)
    return out


_EFFECT_FILES: dict[str, dict] = {}
_GAME_DIR: Path = c.DEFAULT_GAME_DIR  # set by main() (--game-dir)


def effect_file(f: str) -> str:
    """The path of a file that a simulation loaded: copied content is named relative to Base/modules (c.rel)."""
    return f if Path(f).is_absolute() else str(_GAME_DIR / "Base" / "modules" / f)


def modifier_definition(sim, mid: str) -> ET.Element | None:
    """The Modifier element that the simulation loaded for id `mid`, read from its source file (cached)."""
    f = sim.modifiers.get(mid)
    if f is None:
        return None
    f = effect_file(f)
    if f not in _EFFECT_FILES:
        _EFFECT_FILES[f] = {el.get("id"): el for el in ET.parse(f).getroot() if c.strip_ns(el.tag) == "Modifier"}
    return _EFFECT_FILES[f].get(mid)


def argument_values(el: ET.Element, name: str, deep: bool = False) -> list[str]:
    """The values of Argument `name` (a comma list in the game data): the element's own arguments, or with `deep` also
    those of its nested requirements."""
    return [v.strip() for a in (el.iter() if deep else el) if c.strip_ns(a.tag) == "Argument" and a.get("name") == name
            for v in (a.text or "").split(",") if v.strip()]


def world_projects(sims: dict) -> dict[str, set[str]]:
    """Rule 2k: the projects that feed a world system, with the world ages whose own data defines them. A project feeds a
    world system when it grants victory points (a ProjectModifiers or ProjectCompletionModifiers row whose modifier is
    EFFECT_PLAYER_GRANT_VICTORY_TRACKER_POINTS) or when a legacy path or a victory of its age requires it
    (REQUIREMENT_PLAYER_HAS_COMPLETED_PROJECT in that age's legacy or victory files; Operation Ivy: the Modern military
    victory and a Modern legacy milestone). Victories, legacy paths and triumphs are
    world systems, and the game forgets project completions at a world transition, so as content such a project was built
    again in each later world (Chart the Stars, Spherical Earth: a player report of 2026-11-01) and early by a leading civ
    (Heliocentric Model in the Antiquity world, Launch Satellite in the Exploration world). A project that every age
    defines is left out."""
    out: dict[str, set[str]] = defaultdict(set)
    for age in AGES:
        sim = sims[age]
        native = {r[0] for r in sim.db.execute("SELECT ProjectType FROM Projects")}
        legacy = set()
        for f in sorted(set(sim.requirement_sets.values()) | set(sim.modifiers.values())):
            if any(k in Path(f).name.lower() for k in ("legac", "victor")):
                for el in ET.parse(f).getroot().iter():
                    if c.strip_ns(el.tag) == "Requirement" and el.get("type") == "REQUIREMENT_PLAYER_HAS_COMPLETED_PROJECT":
                        legacy |= set(argument_values(el, "ProjectType"))
        points = set()
        for table in ("ProjectModifiers", "ProjectCompletionModifiers"):
            for project, mid in sim.db.execute(f"SELECT ProjectType, ModifierId FROM {table}"):
                el = modifier_definition(sim, mid)
                if el is not None and el.get("effect") == "EFFECT_PLAYER_GRANT_VICTORY_TRACKER_POINTS":
                    points.add(project)
        for project in (legacy | points) & native:
            out[project].add(age)
    return {p: ages for p, ages in sorted(out.items()) if len(ages) < len(AGES)}


def religious_units(sims: dict) -> dict[str, set[str]]:
    """Rule 2m: religious units (TypeTags UNIT_CLASS_RELIGIOUS, or SpreadCharges > 0) and the world ages whose own data
    defines them (today the Exploration age: the Missionary, Hawaii's Kahuna, Majapahit's Pedanda, Shawnee's
    Hoceepkileni). Religion is a world system: religions are founded and spread, with their beliefs, only in the
    Exploration world; the Modern data removes the religion screen (CAPABILITY_RELIGION_UI) and has no beliefs. As
    content of every world these units were trained in the Antiquity world before any religion could exist, and in the
    Modern world, where their conversions earn nothing but change the cities that the founder's Modern legacy cards
    count (a player report of 2026-11-01). A unit that every age defines is left out."""
    out: dict[str, set[str]] = defaultdict(set)
    for age, sim in sims.items():
        for (u,) in sim.db.execute("SELECT UnitType FROM Units WHERE SpreadCharges > 0 OR UnitType IN "
                                   "(SELECT Type FROM TypeTags WHERE Tag = 'UNIT_CLASS_RELIGIOUS')"):
            out[u].add(age)
    return {u: ages for u, ages in sorted(out.items()) if len(ages) < len(AGES)}


def project_groups(sims: dict, projects: dict[str, set[str]]) -> dict[str, dict]:
    """Rules 2k and 2l: each project of world_projects() is FINAL (it stays with its world age, rule 2k) or an
    ACHIEVEMENT (built at the civ's own age, once per game, rule 2l). Final, from the project's own age data:
      - a victory requires it (REQUIREMENT_PLAYER_HAS_COMPLETED_PROJECT in a victory file: Launch Rocket, Operation Ivy);
      - it grants legacy path points itself (EFFECT_PLAYER_GRANT_VICTORY_POINT), or needs a completed legacy path
        (RequireCompletedLegacyPathType): a legacy path exists only in its world age;
      - it can be repeated (MaxPlayerInstances not 1): "once per game" does not apply;
      - it does not have exactly one tech unlock (rule 2l keeps the tech as the gate);
      - a triumph of its age in the default triumph set needs it and has one winner (FirstPlayerOnly: the Modern
        science triumph of Break the Sound Barrier). Built early, every civ with the tag would qualify on the same turn
        at the world start, and the engine, not the first to complete it, would pick the winner.
    Each entry: ages, final, why (the first reason), node and depth of the tech unlock, tag (rule 2l's record)."""
    out = {}
    one_winner = {}  # age -> projects that a one-winner default triumph of that age needs
    for age, sim in sims.items():
        needs = defaultdict(set)  # requirement set -> projects that its HAS_COMPLETED_PROJECT requirements name
        for f in sorted(set(sim.requirement_sets.values())):
            if "legac" in Path(f).name.lower():
                for rs in ET.parse(effect_file(f)).getroot():
                    if c.strip_ns(rs.tag) == "RequirementSet":
                        for r in rs.iter():
                            if c.strip_ns(r.tag) == "Requirement" and r.get("type") == "REQUIREMENT_PLAYER_HAS_COMPLETED_PROJECT":
                                needs[rs.get("id")] |= set(argument_values(r, "ProjectType"))
        rows = sim.db.execute("SELECT m.RequirementSetID FROM LegacyModifiers m JOIN Legacies l ON l.LegacyType = m.LegacyType "
                              "JOIN Legacy_LegacySets s ON s.LegacyType = m.LegacyType "
                              "WHERE s.LegacySetType = 'LEGACY_SET_DEFAULT' AND l.FirstPlayerOnly IN (1, 'true')").fetchall()
        one_winner[age] = {p for (sid,) in rows for p in needs.get(sid, ())}
    for p, ages in projects.items():
        sim = sims[min(ages, key=AGES.index)]
        why = []
        if any(p in one_winner[a] for a in ages):
            why.append("a one-winner triumph needs it")
        for f in sorted(set(sim.requirement_sets.values()) | set(sim.modifiers.values())):
            if "victor" in Path(f).name.lower() and any(
                    c.strip_ns(el.tag) == "Requirement" and el.get("type") == "REQUIREMENT_PLAYER_HAS_COMPLETED_PROJECT"
                    and p in argument_values(el, "ProjectType") for el in ET.parse(f).getroot().iter()):
                why.append("a victory requires it")
                break
        row = sim.db.execute("SELECT MaxPlayerInstances, RequireCompletedLegacyPathType FROM Projects WHERE ProjectType = ?", (p,)).fetchone()
        if row[1]:
            why.append(f"needs the completed legacy path {row[1]}")
        for table in ("ProjectModifiers", "ProjectCompletionModifiers"):
            for (mid,) in sim.db.execute(f"SELECT ModifierId FROM {table} WHERE ProjectType = ?", (p,)):
                el = modifier_definition(sim, mid)
                if el is not None and el.get("effect") == "EFFECT_PLAYER_GRANT_VICTORY_POINT":
                    why.append("grants legacy path points")
        if row[0] != 1:
            why.append("can be repeated")
        unlocks = sim.db.execute("SELECT ProgressionTreeNodeType, UnlockDepth FROM ProgressionTreeNodeUnlocks "
                                 "WHERE TargetKind = 'KIND_PROJECT' AND TargetType = ?", (p,)).fetchall()
        if len(unlocks) != 1:
            why.append(f"{len(unlocks)} tech unlocks")
        node, depth = unlocks[0] if len(unlocks) == 1 else (None, 0)
        out[p] = {"ages": ages, "final": bool(why), "why": why[0] if why else "achievement", "node": node,
                  "depth": depth or 1, "tag": f"NARRATIVE_TAG_CA_ONCE_{p.removeprefix('PROJECT_')}"}
    return out


def kept_resources(sims: dict) -> dict[str, list[dict]]:
    """Rule 2j, per world age: the resources that can stay on the map from an earlier world although they are not valid
    in this one (the base game removes them at the transition: removeObsoleteResources). For each: its last valid age,
    copies (id CA_RES_<id>) of that age's resource effects, and its tooltip tag. An effect is a GameModifiers row of
    that age whose definition has the resource in its ResourceType argument. The copy comes from the definition in that
    age's own files: the mod also loads other ages' definitions, and the first one loaded wins an id (Dates: the
    Antiquity +2 in the Modern world, not the Exploration +3). A resource with no such row (Camels: BonusResourceSlots
    on its own row) gets none. Resource classes stay the world's (a system; Treasure does not exist in Modern)."""
    valid = defaultdict(set)
    for sim in sims.values():
        for res, age in sim.db.execute("SELECT ResourceType, AgeType FROM Resource_ValidAges"):
            valid[res].add(age)
    out = {}
    for i, world in enumerate(AGES):
        entries = []
        for res in sorted(valid):
            earlier = [a for a in AGES[:i] if a in valid[res]]
            if world in valid[res] or not earlier:
                continue
            last = earlier[-1]
            sim = sims[last]
            effects = []
            for (mid,) in sim.db.execute("SELECT ModifierId FROM GameModifiers ORDER BY ModifierId"):
                el = modifier_definition(sim, mid)
                if el is not None and res in argument_values(el, "ResourceType"):
                    copy = ET.fromstring(ET.tostring(el))
                    copy.set("id", f"CA_RES_{mid}")
                    effects.append(copy)
            row = sim.db.execute("SELECT Tooltip FROM Resources WHERE ResourceType = ?", (res,)).fetchone()
            entries.append({"resource": res, "last": last, "tooltip": row[0] if row else None, "effects": effects})
        out[world] = entries
    return out


# Rule 2n. At the load of a new world the engine attaches again only the KIND_MODIFIER unlocks of a node's CURRENT
# depth: a node mastered (depth 2) before the transition loses its depth-1 modifiers (a player report of 2026-11-10:
# Shipbuilding mastered in the Antiquity world, deep-ocean damage in the Exploration world; runs 20261111-114432-w1 and
# 20261111-120817-w1). The base game never has this case (its trees do not live across ages). The rule adds a hidden
# unlock row at the next depth that names a copy of the modifier (as the original), so the copy is attached at the
# mastery and again at every world load. Two other forms were tried on 2026-11-11 with probe builds (removed since; the
# records are in docs/testing.md and build/player-reports/2026-11-11.md): a copy on every major civ (TraitModifiers) with
# the requirement "has completed the node" worked in a new game (20261111-121338-w1), but such a row does not attach in
# a game saved by an older version (20261111-121754-w1), so a node completed after an update would give nothing until
# the next world. A second row for the same modifier is not possible (the table's key is node + target). What happens
# to the row itself depends on the effect:
#   switch   (on or off: twice is the same as once) the row stays as the base game has it. In the world of the mastery
#            the original and the copy are both attached; after a transition only the copy.
#   additive (twice counts twice: one modifier id gives +1 settlement cap per node that unlocks it) the row names a
#            second copy that stops when the node goes deeper (owner requirement: NOT completed at the next depth; not
#            permanent, so that it can stop). So one copy counts at every depth. The base game uses each of these
#            effects without "permanent" too (effectforms.py, 2026-11-11).
#   carried  the engine keeps the value itself across a transition (the settlement cap: the base game gives each age a
#            minimum, not a reset). A mastered node keeps its amount without any modifier, so the row is left. The
#            other case is a known limit, not this rule's subject: a node AT the row's depth gets the row attached
#            again at each load, on top of the carried value (+1 per such row and transition; census runs
#            20261111-130218-w1 to 130900-w1: the cap rose at each transition by the number of cap rows at their node's
#            depth, and by nothing else).
# An effect in no set stops the build (a game patch or a DLC added one): decide its set, and test it.
MASTERY_ADDITIVE = {"EFFECT_ADJUST_UNIT_STRENGTH_MODIFIER", "EFFECT_CITY_ADJUST_WORKER_CAP", "EFFECT_PLAYER_GRANT_TRADITION_SLOTS"}
MASTERY_CARRIED = {"EFFECT_PLAYER_ADJUST_SETTLEMENT_CAP"}
MASTERY_SWITCH = {"EFFECT_ADJUST_UNIT_WATER_DAMAGE_PROTECTION", "EFFECT_GRANT_COMBAT_ADJACENCY", "EFFECT_PLAYER_ACTIVATE_VICTORY_POINT_TRACKER",
                  "EFFECT_PLAYER_OPEN_ARCHAEOLOGY", "EFFECT_PLAYER_UNLOCK_PANTHEON", "EFFECT_UNIT_ADJUST_IGNORE_MOVEMENT_OBSTACLE"}
# A grant: left as it is. So is a run-once modifier of an additive or switch effect (a tracker switched on once). Whether
# the engine gives a grant again at a world load is an open check (docs/known-limits.md).
MASTERY_ONCE = {"EFFECT_CITY_GRANT_UNIT", "EFFECT_PLAYER_GRANT_VICTORY_TRACKER_POINTS"}
MASTERY_TEXT = {"EFFECT_DO_NOTHING"}  # a line of text in the tree: left as it is


def mastery_kind(sim, el: ET.Element, above: tuple = ()) -> str | None:
    """The kind of a modifier for rule 2n (the sets above), or None for an effect that the rule does not know.
    A run-once modifier of an additive or switch effect is "once" (a tracker switched on once). A modifier that attaches
    others (EFFECT_ATTACH_MODIFIERS) takes the kind of what it attaches: "once" when all of them are grants or run-once
    (the Wheel: two trackers switched on once), "additive" when all of them last (a second attachment would count an
    additive one twice), and None when one of them is unknown or when grants and lasting effects are mixed."""
    effect = el.get("effect")
    if effect == "EFFECT_ATTACH_MODIFIERS":
        kinds = set()
        for mid in argument_values(el, "ModifierId"):
            child = modifier_definition(sim, mid) if mid not in above else None
            kinds.add(mastery_kind(sim, child, above + (el.get("id"),)) if child is not None else None)
        kinds.discard("text")
        if not kinds or None in kinds or "carried" in kinds or (kinds - {"once"} and "once" in kinds):
            return None
        return "once" if kinds == {"once"} else "additive"
    kind = ("text" if effect in MASTERY_TEXT else "once" if effect in MASTERY_ONCE
            else "additive" if effect in MASTERY_ADDITIVE else "switch" if effect in MASTERY_SWITCH
            else "carried" if effect in MASTERY_CARRIED else None)
    if el.get("run-once") == "true" and kind in ("additive", "switch"):
        kind = "once"
    return kind


def mastery_rows(sim) -> list[dict]:
    """The KIND_MODIFIER unlock rows below the highest unlock depth of their node: the rows whose modifier a world
    transition drops for a node at a higher depth."""
    return [{"node": n, "modifier": t, "depth": int(d), "top": int(top)} for n, t, d, top in sim.db.execute(
        "SELECT u.ProgressionTreeNodeType, u.TargetType, u.UnlockDepth, (SELECT MAX(x.UnlockDepth) FROM ProgressionTreeNodeUnlocks x "
        "WHERE x.ProgressionTreeNodeType = u.ProgressionTreeNodeType) FROM ProgressionTreeNodeUnlocks u "
        "WHERE u.TargetKind = 'KIND_MODIFIER' ORDER BY 1, 2") if int(d) < int(top)]


def mastery_split_rule(sim, world: str, off: bool, gate_of: dict | None = None
                       ) -> tuple[list[str], list[ET.Element], list[dict], dict[tuple, tuple[list[str], list[ET.Element]]]]:
    """Rule 2n for one world: SQL lines, the copies' definitions, and one record per row at risk (for the build report,
    the build check and scenarios/mastery_census.js). sim: the world as built so far (base game, DLC and the mod
    without this rule). off: the negative control (--disable-rule mastery): records only.
    gate_of: node -> DLC gate for the nodes of copied DLC trees (WorldBuild.dlc_nodes). Their lines and copies are
    returned per gate (the last value), for files that load only with the DLC: a game without the DLC then has no copy
    that names its nodes. The other lines and copies are as before (0.8.0 saves name them)."""
    g = "{GameEffects}"
    info, unknown = [], []
    gate_of = gate_of or {}
    out = defaultdict(lambda: ([], []))  # gate (None: every game) -> (lines, defs)
    node_effects = defaultdict(list)  # node -> the effects of all its modifier unlock rows (any depth)
    for n, t in sim.db.execute("SELECT ProgressionTreeNodeType, TargetType FROM ProgressionTreeNodeUnlocks WHERE TargetKind = 'KIND_MODIFIER'"):
        d = modifier_definition(sim, t)
        node_effects[n].append(d.get("effect") if d is not None else None)
    for row in mastery_rows(sim):
        el = modifier_definition(sim, row["modifier"])
        if el is None:
            raise SystemExit(f"world {world}, rule 2n: no definition found for the modifier of the unlock row {row}")
        effect = el.get("effect")
        kind = mastery_kind(sim, el)
        if kind is None:  # also for a run-once modifier: a new effect is looked at before it is left
            unknown.append(f"{row['node']} {row['modifier']}: {effect}"
                           + (f" of {argument_values(el, 'ModifierId')}" if effect == "EFFECT_ATTACH_MODIFIERS" else ""))
            continue
        # alone: no other modifier unlock of the node has this effect (a scenario can then read the row's value by itself).
        entry = {**row, "effect": effect, "kind": kind, "low": None, "high": None, "amount": (argument_values(el, "Amount") or [None])[0],
                 "alone": node_effects[row["node"]].count(effect) == 1}
        info.append(entry)
        if kind not in ("additive", "switch") or off:
            continue
        node, depth = row["node"], row["depth"]
        lines, defs = out[gate_of.get(node)]
        if row["top"] != depth + 1:
            raise SystemExit(f"world {world}, rule 2n: {node} has unlocks {row['top'] - depth} depths above {row['modifier']} "
                             "(the rule knows one depth above; extend it)")
        base = f"{node.removeprefix('NODE_')}_{row['modifier']}"
        high = copy.deepcopy(el)
        high.set("id", f"CA_UNLOCK_D{depth + 1}_{base}")
        defs.append(high)
        entry["high"] = high.get("id")
        target = row["modifier"]  # the target of the row at the row's depth, from which the hidden row takes its columns
        if kind == "additive":
            low = copy.deepcopy(el)
            low.set("id", f"CA_UNLOCK_D{depth}_{base}")
            low.attrib.pop("permanent", None)
            reqs = next((ch for ch in low if c.strip_ns(ch.tag) == "OwnerRequirements"), None)
            if reqs is None:
                reqs = ET.Element(f"{g}OwnerRequirements")
                low.insert(0, reqs)
            elif reqs.attrib and reqs.attrib != {"type": "REQUIREMENTSET_TEST_ALL"}:
                raise SystemExit(f"world {world}, rule 2n: {row['modifier']} has owner requirements with {reqs.attrib} (not an "
                                 "'all' set: the rule cannot add its requirement)")
            r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE", "inverse": "true"})
            ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = node
            ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = str(depth + 1)
            defs.append(low)
            entry["low"] = target = low.get("id")
            lines.append(f"UPDATE ProgressionTreeNodeUnlocks SET TargetType = '{target}' WHERE ProgressionTreeNodeType = '{node}' "
                         f"AND TargetKind = 'KIND_MODIFIER' AND TargetType = '{row['modifier']}' AND UnlockDepth = {depth};")
        lines.append("INSERT INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, UnlockDepth, Hidden, "
                     "AIIgnoreUnlockValue, NotTraitType, RequiredGovernmentType, RequiredTraitType) "
                     f"SELECT ProgressionTreeNodeType, TargetKind, '{entry['high']}', {depth + 1}, 1, 1, NotTraitType, RequiredGovernmentType, "
                     f"RequiredTraitType FROM ProgressionTreeNodeUnlocks WHERE ProgressionTreeNodeType = '{node}' AND TargetType = '{target}';")
    if unknown:
        raise SystemExit(f"world {world}, rule 2n: modifier unlocks below their node's highest depth with an effect that the rule "
                         f"does not know (add it to MASTERY_ADDITIVE, MASTERY_SWITCH, MASTERY_CARRIED, MASTERY_ONCE or MASTERY_TEXT in "
                         f"build_mod.py, and test it): {unknown}")
    if off:
        return ["", "-- NEGATIVE CONTROL mastery: a node above an unlock row's depth loses that row's modifier at a world transition."], [], info, {}
    head = ["", "-- 2n. A node above an unlock row's depth keeps that row's modifier across a world transition (the engine",
            "--     attaches again only the unlocks of the node's current depth): a hidden row at the next depth names a",
            "--     copy. For an effect that counts twice when attached twice, the row itself names a copy that stops at",
            "--     the next depth. Grants, text rows and the settlement cap (the engine carries it) are left."]
    lines, defs = out[None]
    per_gate = {gate: (["-- 2n. Rule 2n for the nodes of the copied trees of DLC " + ", ".join(gate) + " (rule 2o)."] + gl, gd)
                for gate, (gl, gd) in out.items() if gate is not None and (gl or gd)}
    return head + lines, defs, info, per_gate


def modifier_icons(game: Path, ids: set[str]) -> dict[str, str]:
    """The icon id of each modifier in `ids`, from the icon files of the base game and the DLC: the OtherID of its
    IconAliases row, or its own id when it has an IconDefinitions row. The tree screens take a modifier unlock's icon by
    the modifier's id (UI.getIconURL(TargetType), else the generic bonus icon), so a copy with a new id needs an alias."""
    out = {}
    files = sorted((game / "Base" / "modules").glob("*/data/icons/*.xml")) + sorted((game / "DLC").glob("*/modules/data/icons/*.xml"))
    for f in files:
        try:
            root = ET.parse(f).getroot()
        except ET.ParseError:
            continue
        for table in root:
            tag = c.strip_ns(table.tag)
            for row in table:
                rid = row.get("ID") or next((ch.text for ch in row if c.strip_ns(ch.tag) == "ID"), None)
                if rid not in ids:
                    continue
                if tag == "IconAliases" and row.get("OtherID"):
                    out[rid] = row.get("OtherID")
                elif tag == "IconDefinitions":
                    out.setdefault(rid, rid)
    return out


MASTERY_ICONS = "data/icons/continuous-ages-icons.xml"


def mastery_icons_xml(game: Path, builds) -> tuple[str, int, int]:
    """Rule 2n: the icon aliases of the copies that an unlock row names now (the "low" copies; the hidden rows show no
    icon). Returns the file's text, the number of aliases and the number of copies."""
    copies = {e["low"]: e["modifier"] for b in builds for e in getattr(b, "mastery", []) if e["low"]}
    copies.update({e["copy"]: e["modifier"] for b in builds for e in getattr(b, "world_rows", []) if e["copy"]})  # rule 2p
    icons = modifier_icons(game, set(copies.values()))
    rows = [f'\t\t<Row ID="{low}" OtherID="{icons[orig]}"/>' for low, orig in sorted(copies.items()) if orig in icons]
    text = ('<?xml version="1.0" encoding="utf-8"?>\n<!-- Generated by build_mod.py (rule 2n). Do not edit. -->\n<Database>\n\t<IconAliases>\n'
            + "\n".join(rows) + ("\n" if rows else "") + "\t</IconAliases>\n</Database>\n")
    return text, len(rows), len(copies)


def check_mastery_rows(sim, world: str, info: list[dict], renamed: dict | None = None) -> None:
    """The build check of rule 2n, on the world as the game loads it: every modifier unlock row below its node's highest
    depth has its hidden row with the copy at the next depth (and, for an additive effect, names the copy that stops), or
    is a row that the rule leaves on purpose (a grant, a text line). renamed: (node, copy) -> original modifier for the
    rows that rule 2p points at a copy (Social Class's victory points: a grant that rule 2n leaves)."""
    renamed = renamed or {}
    have = {(n, t, int(d)) for n, t, d in sim.db.execute(
        "SELECT ProgressionTreeNodeType, TargetType, UnlockDepth FROM ProgressionTreeNodeUnlocks WHERE TargetKind = 'KIND_MODIFIER'")}
    kept = {(e["node"], e["low"] or e["modifier"]): e for e in info if e["high"]}  # by the row's target as it is now
    left = {(e["node"], e["modifier"]) for e in info if e["kind"] in ("once", "text", "carried")}
    bad = [f"{e['node']} {e['modifier']}: its rows {e['low'] or e['modifier']} (depth {e['depth']}) and {e['high']} (depth {e['depth'] + 1}) "
           "are not both there" for e in kept.values()
           if (e["node"], e["low"] or e["modifier"], e["depth"]) not in have or (e["node"], e["high"], e["depth"] + 1) not in have]
    bad += [f"{e['node']} {e['modifier']}: an additive effect whose row was not changed to its copy" for e in info
            if e["kind"] == "additive" and not e["low"]]
    bad += [f"{e['node']} {e['modifier']}: the copy {mid} has no definition in the loaded world" for e in info
            for mid in (e["low"], e["high"]) if mid and mid not in sim.modifiers]
    bad += [f"{r['node']} {r['modifier']} (depth {r['depth']} of {r['top']})" for r in mastery_rows(sim)
            if (r["node"], r["modifier"]) not in kept
            and (r["node"], renamed.get((r["node"], r["modifier"]), r["modifier"])) not in left]
    if bad:
        raise SystemExit(f"world {world}, rule 2n: modifier unlock rows that a world transition would drop for a node at a higher "
                         f"depth: {bad}")


# Rule 2p. Effects of a world system count only in their own world age. In the base game a world system (the victory
# points of a tree, treasure fleets) lives in one world age: its rows do not exist in the other worlds. The mod puts
# content of every age into every world, and its joined trees live across worlds, so two effects counted where the base
# game never counts them (the victory point entries of the Modern test saves of 0.3.0 to 0.7.0; world_system.js):
#   victory points of a tree node: at the load of a new world the engine attaches again the unlock rows of each node's
#            current depth, and a victory point grant is a one-shot add that lands in the new world's empty tracker
#            (the carried points are in a separate carry-over tracker, so the grant's ReplacePoints cannot see them).
#            Every Modern test save of 0.3.0 to 0.7.0 has Literacy three times (its turn in Antiquity, turn 1 of the
#            Exploration world, turn 1 of the Modern world) and the mastered Exploration techs twice. The rule points each
#            such row at a copy with the owner requirement "the world age is the node's own age" (the base game guards
#            its persistent wonder grants the same way, with IsCurrentAge). A node done in its own world gives its points
#            once; a node done in an earlier world gives them at the load of its own world; a node done in a later world
#            gives none (as in the base game, where the tree is gone by then).
#   treasure fleets: the effects that make treasure fleets, in the Exploration data copied into the other worlds, get
#            the same requirement with the age of the data they come from (WorldBuild.copy_file). The yields of
#            treasure resources (the Haven's gold, rule 2j's kept resources) are not effects of this list and stay.
# Effects by type, so that a new DLC's rows are found: an effect whose name looks like one of these systems but is in no
# set below stops the build (decide its set, and test it).
WORLD_SYSTEM_GRANTS = {"EFFECT_PLAYER_GRANT_VICTORY_TRACKER_POINTS", "EFFECT_PLAYER_GRANT_VICTORY_POINT", "EFFECT_PLAYER_GRANT_LEGACY_POINTS"}
# Victory and legacy effects on tree rows that are not a one-shot add: each has a remove in the engine (the vtables of
# 2026-12-06), so a second attachment at a load changes nothing.
WORLD_SYSTEM_GRANT_KEPT = {"EFFECT_PLAYER_ACTIVATE_VICTORY_POINT_TRACKER", "EFFECT_PLAYER_GRANT_VICTORY_POINT_TRACKER_BONUS"}
WORLD_SYSTEM_GRANT_NAMES = re.compile(r"VICTORY|LEGACY|TRIUMPH")
# The world age's progress is a world system too (rule 2s: the Future nodes of an earlier world do not give it).
AGE_PROGRESS_EFFECT = "EFFECT_PLAYER_ADJUST_AGE_PROGRESS"
# The effects that make treasure fleets (and the belief that turns them into relics). A modifier whose UnitType argument
# is a treasure-fleet unit (TypeTags UNIT_CLASS_NAVAL_TREASURE: narrative rewards, the Mandarin) is one too.
WORLD_SYSTEM_TREASURE = {"EFFECT_ADJUST_CITY_AUTO_TREASURE_FLEET", "EFFECT_ADJUST_CITY_TREASURE_FLEET_MOD",
                         "EFFECT_DAE_ESPIONAGE_SPAWN_TREASURE_FLEET", "EFFECT_ADJUST_PLAYER_RELIC_CONVERTING_TREASURE_FLEETS"}
WORLD_SYSTEM_TREASURE_TAG = "UNIT_CLASS_NAVAL_TREASURE"


def add_age_requirement(el: ET.Element, age: str, what: str) -> None:
    """Adds the owner requirement "the world age is `age`" (REQUIREMENT_GAME_AGE_TYPE_MATCH, the base game's form: 119 of
    its uses are owner requirements) to a modifier definition, in the element's own XML namespace."""
    ns = el.tag[:el.tag.index("}") + 1] if el.tag.startswith("{") else ""
    reqs = next((ch for ch in el if c.strip_ns(ch.tag) == "OwnerRequirements"), None)
    if reqs is None:
        reqs = ET.Element(f"{ns}OwnerRequirements")
        el.insert(0, reqs)
    elif reqs.attrib and reqs.attrib != {"type": "REQUIREMENTSET_TEST_ALL"}:
        raise SystemExit(f"rule 2p: {what} {el.get('id')} has owner requirements with {reqs.attrib} (not an 'all' set: the rule "
                         "cannot add its requirement)")
    r = ET.SubElement(reqs, f"{ns}Requirement", {"type": "REQUIREMENT_GAME_AGE_TYPE_MATCH"})
    ET.SubElement(r, f"{ns}Argument", {"name": "AgeType"}).text = age


def treasure_effect(el: ET.Element, units: set[str]) -> bool:
    """True for a modifier that makes treasure fleets (rule 2p); stops the build on an effect that names treasure but is
    in no set."""
    effect = el.get("effect") or ""
    if effect in WORLD_SYSTEM_TREASURE or set(argument_values(el, "UnitType")) & units:
        return True
    if "TREASURE" in effect:
        raise SystemExit(f"rule 2p: the effect {effect} of {el.get('id')} names treasure but is not in WORLD_SYSTEM_TREASURE "
                         "(build_mod.py): decide whether it makes treasure fleets, and test it")
    return False


def modifier_effects(sim, el: ET.Element, above: tuple = ()) -> set:
    """The effects of a modifier: its own, or for EFFECT_ATTACH_MODIFIERS those of what it attaches (recursively)."""
    if el.get("effect") != "EFFECT_ATTACH_MODIFIERS":
        return {el.get("effect")}
    out = set()
    for mid in argument_values(el, "ModifierId"):
        child = modifier_definition(sim, mid) if mid not in above else None
        if child is not None:
            out |= modifier_effects(sim, child, above + (el.get("id"),))
    return out


def node_native_ages(sims: dict) -> dict[str, set[str]]:
    """Tree node -> the world ages whose own data (base game and DLC, without the mod) defines it."""
    out = defaultdict(set)
    for age, sim in sims.items():
        for (n,) in sim.db.execute("SELECT ProgressionTreeNodeType FROM ProgressionTreeNodes"):
            out[n].add(age)
    return out


def world_system_rule(sim, world: str, off: bool, node_ages: dict[str, set[str]], gate_of: dict | None = None
                      ) -> tuple[list[str], list[ET.Element], list[dict]]:
    """Rule 2p for the tree rows of one world: SQL lines, the copies' definitions, and one record per victory point row
    (build report, build check, scenarios). sim: the world as built so far (as rule 2n's). off: the negative control
    (--disable-rule worldsys): records only."""
    lines, defs, info, unknown = [], [], [], []
    rows = sim.db.execute("SELECT ProgressionTreeNodeType, TargetType, UnlockDepth FROM ProgressionTreeNodeUnlocks "
                          "WHERE TargetKind = 'KIND_MODIFIER' ORDER BY 1, 2").fetchall()
    for node, mid, depth in rows:
        el = modifier_definition(sim, mid)
        if el is None:
            continue
        effects = modifier_effects(sim, el)
        unknown += [f"{node} {mid}: {e}" for e in sorted(effects - WORLD_SYSTEM_GRANTS - WORLD_SYSTEM_GRANT_KEPT)
                    if e and WORLD_SYSTEM_GRANT_NAMES.search(e)]
        if not effects & WORLD_SYSTEM_GRANTS:
            continue
        ages = node_ages.get(node, set())
        entry = {"node": node, "modifier": mid, "depth": int(depth), "effects": sorted(effects), "age": None, "copy": None,
                 "points": (argument_values(el, "Points") or argument_values(el, "Amount") or [None])[0]}
        info.append(entry)
        if len(ages) != 1:  # a node of every age (attribute trees) or the mod's own node: no world age of its own
            entry["why"] = f"defined in {sorted(ages) or 'no'} world ages' data"
            continue
        entry["age"] = next(iter(ages))
        if gate_of and node in gate_of:
            raise SystemExit(f"world {world}, rule 2p: the victory point row {node} {mid} is on a node of a copied DLC tree "
                             f"({gate_of[node]}): extend the rule (files per DLC gate, as rule 2n's)")
        if off:
            continue
        cp = copy.deepcopy(el)
        cp.set("id", f"CA_WORLD_{node.removeprefix('NODE_')}_{mid}")
        add_age_requirement(cp, entry["age"], "the victory point modifier")
        defs.append(cp)
        entry["copy"] = cp.get("id")
        lines.append(f"UPDATE ProgressionTreeNodeUnlocks SET TargetType = '{entry['copy']}' WHERE ProgressionTreeNodeType = '{node}' "
                     f"AND TargetKind = 'KIND_MODIFIER' AND TargetType = '{mid}' AND UnlockDepth = {depth};")
    if unknown:
        raise SystemExit(f"world {world}, rule 2p: tree unlocks with a victory, legacy or triumph effect that the rule does not know "
                         f"(add it to WORLD_SYSTEM_GRANTS or WORLD_SYSTEM_GRANT_KEPT in build_mod.py, and test it): {unknown}")
    if off:
        return ["", "-- NEGATIVE CONTROL worldsys: victory point rows of the trees are given again at each world load, and "
                "treasure fleets are made in every world."], [], info
    head = ["", "-- 2p. Effects of a world system count only in their own world age: each victory point row of a tree names",
            "--     a copy with the owner requirement 'the world age is the node's own age' (the engine attaches the rows",
            "--     again at each world load, and a victory point grant adds again)."]
    return head + lines, defs, info


def future_ids_of_0110(sim, rows: list[tuple[str, str]]) -> list[ET.Element]:
    """The definitions that rule 2p made up to 0.11.0 for the Modern Future items in an earlier world, with the same ids. Rule
    2s took their unlock rows away, so nothing attaches them; a save of 0.11.0 with a completed item names them, and a
    modifier that a save names must stay defined (tools/savecompat.py)."""
    defs = []
    for node, mid in rows:
        cp = copy.deepcopy(modifier_definition(sim, mid))
        cp.set("id", f"CA_WORLD_{node.removeprefix('NODE_')}_{mid}")
        add_age_requirement(cp, AGES[-1], "the victory point modifier")
        defs.append(cp)
    return defs


def _age_requirements(el: ET.Element) -> list[str]:
    """The AgeType of each REQUIREMENT_GAME_AGE_TYPE_MATCH (not inverse) in a modifier's requirements."""
    return [a.text.strip() for r in el.iter() if c.strip_ns(r.tag) == "Requirement" and r.get("type") == "REQUIREMENT_GAME_AGE_TYPE_MATCH"
            and r.get("inverse") != "true" for a in r if c.strip_ns(a.tag) == "Argument" and a.get("name") == "AgeType" and a.text]


def check_world_system_treasure(sim, world: str, natives: dict, units: set[str]) -> tuple[dict, list[str]]:
    """Rule 2p's treasure part, on the world as the game loads it (all DLC): every modifier that the world's own data
    lacks and exactly one other world age's data defines (a copy of another age) is compared with that definition. A
    treasure-fleet effect (treasure_effect) must carry one more "the world age is <its own age>" requirement than the
    original; any other copied effect (the Haven's gold per Treasure resource among them) must carry none more. A DLC
    set loads a subset of the same copy files, so the all-DLC load covers the copies of every set. Returns the counts
    (treasure copies, other copies, other copies with the Treasure resource class) and the problems."""
    files: dict[str, dict] = {}

    def loaded(mid):  # the definition as the built world loads it, read now (modifier_definition caches files)
        f = effect_file(sim.modifiers[mid])
        if f not in files:
            files[f] = {x.get("id"): x for x in ET.parse(f).getroot() if c.strip_ns(x.tag) == "Modifier"}
        return files[f].get(mid)
    own = natives[world].modifiers
    counts, bad = Counter(), []
    for mid in sorted(sim.modifiers):
        if mid in own:
            continue
        ages = [a for a, s in natives.items() if a != world and mid in s.modifiers]
        if len(ages) != 1:
            continue
        orig, el = modifier_definition(natives[ages[0]], mid), loaded(mid)
        if orig is None or el is None:
            continue
        added = _age_requirements(el).count(ages[0]) - _age_requirements(orig).count(ages[0])
        if treasure_effect(orig, units):
            counts["treasure"] += 1
            if added != 1:
                bad.append(f"{mid} ({orig.get('effect')}, {NAME[ages[0]]} data): {added:+d} requirements 'the world age is "
                           f"{ages[0]}' (want +1)")
        else:
            counts["other"] += 1
            counts["treasure resource"] += "RESOURCECLASS_TREASURE" in argument_values(orig, "ResourceClassType")
            if added != 0:
                bad.append(f"{mid} ({orig.get('effect')}, {NAME[ages[0]]} data): {added:+d} requirements 'the world age is "
                           f"{ages[0]}' (not a treasure-fleet effect: want +0)")
    if world != "AGE_EXPLORATION" and not counts["treasure"]:
        bad.insert(0, "control: no copied treasure-fleet effect in this world (the check saw nothing)")
    return dict(counts), bad


def check_world_system_rows(sim, world: str, info: list[dict], natives: dict | None = None, units: set[str] | None = None) -> list[str]:
    """The build check of rule 2p, on the world as the game loads it: every victory point row of a node of one world age
    names its copy, and the copy is defined with the age requirement; with natives (each world age's own data) and
    units (the treasure-fleet units), also the treasure part (check_world_system_treasure). Returns the problems: main()
    stops the build on one; a negative-control build (--disable-rule worldsys) prints them instead."""
    have = {(n, t) for n, t in sim.db.execute(
        "SELECT ProgressionTreeNodeType, TargetType FROM ProgressionTreeNodeUnlocks WHERE TargetKind = 'KIND_MODIFIER'")}
    bad = [f"{e['node']} {e['modifier']}: no copy" for e in info if e["age"] and not e["copy"]]
    bad += [f"{e['node']}: the row does not name {e['copy']}" for e in info if e["copy"] and (e["node"], e["copy"]) not in have]
    bad += [f"{e['node']}: the original {e['modifier']} is still named" for e in info if e["copy"] and (e["node"], e["modifier"]) in have]
    for e in info:
        el = None
        if e["copy"] and e["copy"] in sim.modifiers:  # read the file as written now (modifier_definition caches files)
            el = next((x for x in ET.parse(effect_file(sim.modifiers[e["copy"]])).getroot()
                       if c.strip_ns(x.tag) == "Modifier" and x.get("id") == e["copy"]), None)
        if e["copy"] and (el is None or e["age"] not in argument_values(el, "AgeType", deep=True)):
            bad.append(f"{e['node']}: the copy {e['copy']} is not defined with the requirement of {e['age']}")
    bad = [f"victory point row {p}" for p in bad]
    if natives is not None:
        counts, treasure_bad = check_world_system_treasure(sim, world, natives, units or set())
        print(f"rule 2p check, world {SHORT[world]}: {len(info)} victory point rows; copied effects of another age: {counts}")
        bad += [f"treasure: {p}" for p in treasure_bad]
    return bad


# The proof of each rule (docs/testing.md, "Keeping the tests current"): the check or scenario that fails when the rule
# breaks. The build stops when the rules SQL has a rule id ("-- 2i. ...") that is not here, so a new rule names its proof.
RULE_PROOFS = {
    "1": "continuity of techs and civics (STATE, AGEEND, CIVICS: CONTINUITY FAIL); TECHGATE and CIVICGATE",
    "2": "gate_content.js (an Exploration building needs no unlock after the gate); production by native age (report)",
    "2b": "units of a later age at a transition or in its first turn (LEAK FAIL)",
    "2c": "units kept at the reload (RELOADUNITS: DUPLICATE and LOST FAIL; with the unit inventory a unit off by class "
          "fails, and INVENTORY FAIL when the age-end record is missing, not used or a unit is not made); the unit inventory: "
          "inventory_store.js (every major's age-end record survives the load, is read and cleared), inventory_restore.js "
          "(a recorded unit with no shadow is made), army_transition.js CAPack=MEDJAY+SLINGER (a removed packed unique unit "
          "comes back in its army); negative control --disable-rule inventory (inventory_store.js and inventory_restore.js "
          "fail); the shadow plan: army_transition.js CAPack=MEDJAY+SLINGER CANoInventory=1, negative control --disable-rule "
          "shadowplot (the Medjay is lost); commander promotions: commander_promos.js (a lost Legatus, recorded by a test "
          "hook, comes back on its plot with its level, XP and both promotions; CMDRESTORE and CMDPROMO records; COMMANDER "
          "FAIL in whole games), negative control --disable-rule cmdpromo (the test form fails; CAExpect=none passes there); "
          "the type after a civ change: inventory_convert.js (a lost Keshig and tier-2 Keshig come back as a Heavy Archer "
          "and a Crossbowman), negative control --disable-rule invconvert (CAExpect=first); a promotion call refused with no "
          "reason keeps its slot: commander_promos.js CAPromoRetry=1, negative control --disable-rule promoretry "
          "(CAExpect=cleared)",
    "2d": "production and purchase leaks, units held at the age end (LEAK FAIL); gate_content.js",
    "2f": "production leaks of Exploration civ-tree items in the Modern world (LEAK FAIL)",
    "2g": "upgrade_across_ages.js",
    "2h": "civic and policy continuity (CONTINUITY FAIL); a later-age civic tree shown early (CIVICGATE FAIL)",
    "2i": "rule_2i.js (Ming, Mughal); REPLACE (FAIL); base unit started after the gate (FAIL); kept base unit converted (LEAK FAIL)",
    "2j": "old_resources.js (an Antiquity resource assigned in the Exploration world gives its Antiquity effect)",
    "2k": "project_achievements.js (finals Prep and Break the Sound Barrier blocked in the Exploration world, with placed buildings); world_projects.js",
    "2l": "project_achievements.js (once per game across a world transition; the triumph reads the tag); world_projects.js",
    "2m": "religious_units.js (Antiquity), religion_modern.js (removed at the Modern load, blocked there), religion_lagging.js "
          "(no Breakthrough needed in the Exploration world); RELOADUNITS (rule 2m removals named, others still fail)",
    "2n": "mastery_unlocks.js (Currency's specialist cap, Shipbuilding's deep-ocean protection and its move across deep ocean, "
          "mastered by research, across a transition; a control run at depth 1); mastery_census.js (every kept row on the joined "
          "trees: the active copy by depth, in each world; the values of specialist cap and tradition slots; the copies' icons); "
          "update_051.js (a game saved with 0.5.1); the build stops on an effect it does not know or a row left at risk "
          "(check_mastery_rows)",
    "2o": "dlc_units_transition.js (a DLC civ's unique units of an earlier age through a civ change: no extra unit, none "
          "lost, the types in the new world's data; the keep-civ rows, CAExpectCase=kept, are in the list but have no pass "
          "yet); dlc_wonder_world.js (the Battersea Power Station in "
          "the Exploration world: locked before the Modern Breakthrough, free after it and Electricity's mastery; the "
          "Mausoleum at Halicarnassus after Iron Working); iterate.py U-DLC-EARLIER CASE lines (DUPLICATE and LOST UNITS "
          "FAIL with the copies); dlc_node_depth.js (Iron Working mastered in the "
          "Antiquity world with the Gauls DLC keeps depth 2 at the Exploration load); negative control --disable-rule "
          "dlccopy (dlc_node_depth.js CAExpect=lost: the node is reset); build checks check_dlc_scope, check_dlc_own_rows "
          "and check_node_depths (--package refuses a problem)",
    "2p": "victory points: world_system.js (Literacy researched in the Antiquity world gives its science victory points "
          "once, and the Exploration load does not give them again: the victory point steps of 20261207-011543-w1 and "
          "012612-w1, whose reports failed on the treasure steps of that form, since removed); negative control "
          "--disable-rule worldsys (the points come again: 011941-w1, 012901-w1); the whole games 20261207-005944-w4 and -w5 "
          "(no victory point entry repeated in the Modern autosaves); the build stops on a victory, legacy or triumph effect "
          "it does not know and on a victory point row left without its copy (check_world_system_rows). Treasure fleets: the "
          "build check check_world_system_treasure (in check_world_system_rows): in each world every copied treasure-fleet "
          "effect of another age carries its own age's requirement, and no other copied effect (the Haven's gold per "
          "Treasure resource) gets one; it found both defects injected into a finished build (2026-12-07) and reports the "
          "11 copies per Antiquity and Modern world on the negative control; an unknown treasure effect stops the build. "
          "No game step can read it (the active modifier list never showed the effect, also in the Exploration world)",
    "2q": "fleet_commander.js (in the Antiquity world a coastal civ trains a Fleet Commander after its Exploration "
          "Breakthrough and Astronomy, not before; the Exploration world as the reference); negative control "
          "--disable-rule traitlock (the unit stays locked: CAExpect=blocked passes there); update_090.js (a game saved "
          "with the rules of 0.9.0, Astronomy before the update: trainable after the load; fails on traitlock); "
          "army_transition.js CAFleet=1 in the Antiquity world (ships, level and promotions kept across the transition)",
    "2r": "modern_commanders.js (in the Exploration and Antiquity worlds a Modern civ with Flight and Mobilization trains "
          "Squadron and Carrier Commanders, and its Airfield gives an Aerodrome Commander; the Modern world as the "
          "reference); update_0100.js (a game saved with the rules of 0.10.0: both commanders can be trained after the "
          "load; an Airfield built before the update gets no Aerodrome Commander); negative control --disable-rule "
          "worlddelete (the types do not exist: CAExpect=blocked passes there); the build checks check_restored_types "
          "(also: no Civilopedia exclude of a restored type) and named_absent_types",
    "2s": "future_replay.js (Future Tech and Future Civic researched in the Antiquity and Exploration worlds: no age progress "
          "there, one attribute point and that age's Future victory points each, and nothing again at the next load); "
          "CAExpect=none is the baseline with no Future item; update_0110.js (games saved with the rules of 0.11.0 in the "
          "Antiquity and Exploration worlds); negative control --disable-rule futurenode (CAExpect=replay passes there: +10 "
          "for each completion, again at the load)",
    "2t": "aircraft_transition.js (the aircraft of an Aerodrome and a Carrier Commander are in them after the load, those of a "
          "Squadron Commander on the first turn, one plot away; CAStack=1: an empty Squadron Commander on the plot of a full "
          "Aerodrome Commander; CASquadron=2: no free plot next to the Squadron Commander; CASquadron=1: the known limit of "
          "an AI civ); negative control --disable-rule aircraft (all in the capital)",
    "3": "GOV-AGE (a government of another age: FAIL)",
    "4": "test setting",
    "5": "meet_distant.js (meeting flag); deep_ocean_turn.js and ocean_damage.js (ocean travel); BUILD and GATE (reports)",
    "5b": "the free ship before the gate (LEAK FAIL)",
    "5c": "policies by name (POLICIES: CONTINUITY FAIL); tools/savecompat.py (list positions of the ids)",
    "5e": "civ abilities at the reload (GATEMODS: ABILITY LEAK FAIL)",
    "5f": "techs and civics without their gate (FAIL)",
    "5i": "a Test of Time tree shown early (CIVICGATE FAIL); civic continuity (Persistence suites)",
    "5j": "legacy-civ items before the Breakthrough tech (LEAK FAIL); aq_syncretism.js (the Antiquity node: no choice in "
          "the Exploration and Modern worlds, one in the Antiquity world; the world's own Syncretism as the control) and "
          "aq_syncretism_load.js (no choice again at the Exploration load), negative control --disable-rule aqsync; the "
          "build check that each re-targeted node grants only its gated copy",
    "6": "deep_ocean_turn.js",
    "6b": "ocean_damage.js",
    "6c": "ocean_land.js (a Scout on the coast enters deep ocean with the Modern Breakthrough, or with Shipbuilding mastered; "
          "with the Exploration Breakthrough only it does not; the same in the Exploration world)",
    "6d": "distant_land.js (a Scout, Settler and Merchant go ashore in the Distant Lands in the Antiquity world; with "
          "--disable-rule 6d they stay on the water; the Exploration world as the reference); meet_distant.js (both builds); "
          "distant_transition.js (a town founded there in Antiquity is kept through the Exploration transition); Tonga's "
          "Tehina before the gate (distant_land.js Tonga entries); the AI rows load and the AI picks the operation up (report "
          "section 'Distant Lands (rule 6d)': DISTANT AI FAIL; AI settlements informational)",
    "7": "test setting",
}


def check_rule_proofs(sql: str, world: str) -> None:
    missing = sorted(set(re.findall(r"(?m)^-- (\d+[a-z]?)\. ", sql)) - set(RULE_PROOFS))
    if missing:
        raise SystemExit(f"world {world}: rule(s) {', '.join(missing)} have no proof in RULE_PROOFS (build_mod.py; docs/testing.md)")


def inventory_classes(sims: dict, air: bool = True) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """The unit inventory's class of each unit type of every age and DLC, as caInvClass in the transition script computes
    it: "DOMAIN/COMMANDER" for a commander (TypeTags UNIT_CLASS_COMMAND), else "DOMAIN/CORE_CLASS/TAG" with the first
    Unit_TransitionShadows row (rowid order, the engine's table) of the type's domain and core class whose tag the type
    has, else "DOMAIN/CORE_CLASS/none". A unique unit takes the class of the base type it replaces (UnitReplaces): the
    game converts it to that type at a civ change. Returns (classes, bases: unique -> base, the unique units whose own
    class differs from their base's, named in the build output). The transition script uses both maps, also for a type
    that its world does not define (DLC content of an earlier age: U-DLC-EARLIER) or whose UnitReplaces row rule 2i
    deletes. sims: the base game with DLC (no mod) per age. air: with the shadow classes that rule 2t adds."""
    rows = sims[AGES[-1]].db.execute("SELECT Domain, CoreClass, Tag FROM Unit_TransitionShadows ORDER BY rowid").fetchall()
    if air:
        rows += [(AIR_DOMAIN, AIR_CORE, tag) for tag in AIR_SHADOWS]
    own, bases = {}, {}
    for age in AGES:
        db = sims[age].db
        tags: dict[str, set[str]] = {}
        for t, tag in db.execute("SELECT Type, Tag FROM TypeTags"):
            tags.setdefault(t, set()).add(tag)
        for unit, dom, core in db.execute("SELECT UnitType, Domain, CoreClass FROM Units"):
            if unit in own:
                continue
            have = tags.get(unit, set())
            row = next((r for r in rows if r[0] == dom and r[1] == core and r[2] in have), None)
            own[unit] = f"{dom}/COMMANDER" if "UNIT_CLASS_COMMAND" in have else f"{dom}/{core}/{row[2] if row else 'none'}"
        for uu, base in db.execute("SELECT CivUniqueUnitType, ReplacesUnitType FROM UnitReplaces"):
            bases.setdefault(uu, base)
    if not own or not rows:
        raise SystemExit("unit inventory: no unit types or no Unit_TransitionShadows rows (game patch?)")
    classes = {u: own.get(bases[u], c) if u in bases else c for u, c in own.items()}
    changed = sorted(f"{u[5:]} ({own[u]}) -> {bases[u][5:]} ({own[bases[u]]})" for u in bases
                     if u in own and bases[u] in own and own[u] != own[bases[u]])
    return classes, bases, changed


# Negative controls (build_mod.py --disable-rule NAME, test builds only): a build without a rule, to show that
# the rule's test fails without it (docs/testing.md, "A new check must fail once").
DISABLE_RULES = {"2i": "unique units block their base units again", "6b": "no deep-ocean damage in the Antiquity world",
                 "6c": "land units cannot enter deep ocean in the Antiquity world (up to 0.6.0)",
                 "6d": "no landing, settling or meeting in the Distant Lands in the Antiquity world, and no AI Distant Lands rows (up to 0.7.0)",
                 "army": "units packed in a commander come back unpacked, in the capital, after a world transition (up to 0.6.0)",
                 "shadowplot": "where no unit inventory decides, the unit step counts two shadows per unit of a unique type or its base type (up to 0.8.0)",
                 "inventory": "the unit step does not use the unit inventory of the age end (only the shadow plan)",
                 "cmdpromo": "a unique commander that the unit inventory makes again has no level, XP or promotions",
                 "promoretry": "a commander promotion that the game refuses with no reason (before the UI's startup) is lost: its slot is cleared (up to 0.9.0)",
                 "invconvert": "after a civ change the unit inventory restores the first recorded type of a class (up to 0.9.0: a tier-2 Keshig came back as a Heavy Archer)",
                 "traitlock": "units keep the trait lock of an earlier world: no Fleet Commander in the Antiquity world (up to 0.9.0)",
                 "aqsync": "the Antiquity Syncretism gives a legacy civ in every world: done again in a later world, or "
                           "applied again at a transition load (up to 0.10.0)",
                 "worlddelete": "types that a world's own data deletes stay deleted: no Squadron, Carrier or Aerodrome Commander "
                                "in the Antiquity and Exploration worlds (up to 0.10.0)",
                 "meet": "no meeting flag at the Exploration Breakthrough", "civic-gate": "the 0.2.1 civic dead end",
                 "oldres": "kept resources of an earlier age have no effects and the first age's text (up to 0.4.0)",
                 "worldproj": "final projects can be built in every world age (up to 0.4.0)",
                 "achieve": "achievement projects have no once-per-game record and their triumphs read 'completed in this world' (up to 0.4.0)",
                 "religion": "religious units can be trained and are kept in every world age (up to 0.4.0)",
                 "mastery": "a node above an unlock row's depth loses that row's modifier at a world transition (up to 0.5.1)",
                 "dlccopy": "DLC content of the other ages is not copied into a world: a DLC civ's earlier units, trees and "
                            "wonders are missing in the later worlds, its later content in the earlier ones (up to 0.8.0)",
                 "aircraft": "aircraft leave their commanders at a world transition and come back in the capital (up to 0.11.0)",
                 "squadronbase": "a human's Squadron Commander gets no order to base again on the first turn of a world: its "
                                 "aircraft stay on its plot, as an AI's do",
                 "squadronplot": "the plots next to a human's Squadron Commander count as not free for its base on the first "
                                 "turn of a world: it must use one farther away",
                 "futurenode": "the Modern Future Tech and Future Civic are in every world: each completion counts again at the next "
                               "world load (+10 age progress for a human, the attribute point) and moves an earlier world's age (up to 0.11.0)",
                 "worldsys": "effects of a world system count in every world age: the victory points of a tree node are given "
                             "again at each world load, and treasure fleets are made in every world (up to 0.8.0)"}


def disabled_rules(args) -> set:
    return set(getattr(args, "disable_rule", None) or [])


# Probes (build_mod.py --probe NAME, test builds only): test modifiers that answer one engine question in a
# short observed run. ca-checks.js logs the engine's answer for the local player's capital each turn
# ([CA-CHECK][PROBE]). Each entry: (modifier id, attributes, unit argument, extra arguments, MinGameTurn).
PROBES = {
    # Which form of EFFECT_PLAYER_DISABLE_BUILD_UNIT works with a requirement (rule 2i)? In iteration
    # 20261031-121009 a non-permanent one with PermanentlyDisabled=true did not stop Merchants after the gate.
    # The base game's working uses are permanent (Sengoku, a civic unlock) and permanent run-once with
    # PermanentlyDisabled (Pirate Republic, a trait); the one with requirements and no permanent is commented out.
    "disable": [
        ("CA_PROBE_DYNAMIC", {}, "UNIT_SCOUT", {}, 3),
        ("CA_PROBE_PERMANENT", {"permanent": "true"}, "UNIT_WARRIOR", {}, 3),
        ("CA_PROBE_PERMANENT_RUNONCE_PD", {"permanent": "true", "run-once": "true"}, "UNIT_SETTLER", {"PermanentlyDisabled": "true"}, 3),
    ],
    # The same forms with rule 2i's requirement: the Exploration Breakthrough tech completed (scenario
    # scenarios/probe_disable_gate.js grants it with the debug operation GRANT_TREE_NODE).
    "disable_gate": [
        ("CA_PROBE_GATE_DYNAMIC", {}, "UNIT_SCOUT", {}, "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH"),
        ("CA_PROBE_GATE_DYNAMIC_PD", {}, "UNIT_WARRIOR", {"PermanentlyDisabled": "true"}, "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH"),
        ("CA_PROBE_GATE_PERMANENT_RUNONCE_PD", {"permanent": "true", "run-once": "true"}, "UNIT_SETTLER", {"PermanentlyDisabled": "true"},
         "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH"),
    ],
    # Does a GameModifiers row of the mod attach when a save of an earlier version loads (a TraitModifiers row did not:
    # update_040.js, 2026-11-07)? An unlock of Spherical Earth in every city, with no requirement.
    "attach": [],
    # Negative control of ocean_cross_world.js: Shipbuilding does not give its deep-ocean protection (SQL only).
    "ocean_unprotected": [],
    # Does the game load a script of the modinfo action ScenarioScripts, and which events reach it (a gameplay writer of
    # the unit inventory, for multiplayer)? checks/ca-probe-scenario.js under ScenarioScripts and, as the parse control,
    # under UIScripts. It only logs [CA-CHECK][PROBE] records; it changes no game state.
    "scenarioscript": [],
}

# Rule 6d: the Exploration AI's Distant Lands rows, copied into the Antiquity world as the game defines them: the AI
# operation "Distant Lands" (a naval team with a Settler), its city strategy for coastal Distant Lands settlements, and
# the settlement score of the other hemisphere ("Default Exploration Settlement Plot Evaluations": Foreign Hemisphere
# +200; ai-exploration.xml). Without the score the AI did not settle there in Antiquity (2026-12-03: 0 colonies in run
# 20261203-225057-w3, 2 with it in 225048-w2; 8 in the Exploration world, 224021-w2). A row is found by one of these
# values in the Exploration data and copied when the Antiquity world lacks it.
DISTANT_AI_KEYS = ("Distant Lands", "DISTANT_LANDS_EXPLORATION", "TARGET_DISTANT_LANDS", "Naval Explorers",
                   "CITY_STRATEGY_COASTAL_DISTANT_LAND", "Default Exploration Settlement Plot Evaluations")
DISTANT_AI_TABLES = ("AiListTypes", "TargetTypes", "AiOperationTypes", "AiTeams", "Strategies", "AiLists", "AiFavoredItems",
                     "AllowedOperations", "AiOperationDefs", "AiOperationTeams", "OpTeamRequirements", "StrategyConditions",
                     "Strategy_Priorities")


def distant_ai_rows(game: Path) -> list[str]:
    """Rule 6d's AI rows: INSERT statements for the Antiquity world. Read from the base game without DLC, so that no row
    names a DLC's data (a game without that DLC would then fail to load: the 2026-11-07 Babylon xref). A row whose list
    the Antiquity world lacks is left out (Strategy_Priorities CityStrategyBuildingsBiases, a building-bias list)."""
    ex = c.simulate(game, "AGE_EXPLORATION", include_dlc=False).db
    aq = c.simulate(game, "AGE_ANTIQUITY", include_dlc=False).db
    lists = {r[0] for r in aq.execute("SELECT ListType FROM AiListTypes")}
    out = []
    for t in DISTANT_AI_TABLES:
        cols = [d[1] for d in ex.execute(f"PRAGMA table_info([{t}])")]
        if not cols or cols != [d[1] for d in aq.execute(f"PRAGMA table_info([{t}])")]:
            raise SystemExit(f"rule 6d: the AI table {t} differs between the Exploration and Antiquity data (game patch?)")
        where = " AND ".join(f"[{k}] IS ?" for k in cols)
        for row in ex.execute(f"SELECT * FROM [{t}]"):
            if not any(isinstance(v, str) and v in DISTANT_AI_KEYS for v in row):
                continue
            if aq.execute(f"SELECT 1 FROM [{t}] WHERE {where}", row).fetchone():
                continue
            rec = dict(zip(cols, row))
            if t == "AiListTypes":
                lists.add(rec["ListType"])
            elif t == "AllowedOperations":
                # Its lists ('Major Civ Operations') are not AiListTypes rows: the Antiquity world must use the list here.
                # (A first form tested every ListType against AiListTypes, dropped this row, and no AI civ started the
                # operation: run 20261203-233048-w2.)
                if not aq.execute("SELECT 1 FROM AllowedOperations WHERE ListType = ?", (rec["ListType"],)).fetchone():
                    continue
            elif "ListType" in rec and rec["ListType"] not in lists:
                continue
            vals = ", ".join("NULL" if v is None else str(v) if isinstance(v, (int, float)) else "'" + str(v).replace("'", "''") + "'"
                             for v in row)
            out.append(f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({vals});")
    text = "\n".join(out)
    for need in ("INSERT INTO AiOperationDefs", "INSERT INTO AllowedOperations", "'Foreign Hemisphere'",
                 "INSERT INTO OpTeamRequirements", "INSERT INTO AiOperationTeams"):
        if need not in text:
            raise SystemExit(f"rule 6d: the Exploration AI's Distant Lands rows were not found ({need}; game patch?)")
    return out


def probe_modifiers(name: str) -> tuple[list[ET.Element], list[str], list[str]]:
    """Definitions, SQL (attached to every major civ) and the probed units of probe `name`."""
    g = "{GameEffects}"
    defs, sql, units = [], [], []
    if name == "attach":
        m = ET.Element(f"{g}Modifier", {"id": "CA_PROBE_GAME_UNLOCK", "collection": "COLLECTION_ALL_CITIES", "effect": "EFFECT_CITY_UNLOCK_PROJECT"})
        ET.SubElement(m, f"{g}Argument", {"name": "ProjectType"}).text = "PROJECT_SPHERICAL_EARTH"
        return [m], ["INSERT INTO GameModifiers (ModifierId) VALUES ('CA_PROBE_GAME_UNLOCK');"], [{"id": "CA_PROBE_GAME_UNLOCK"}]
    if name == "scenarioscript":
        return [], [], []  # a script and a modinfo group, added in main()
    if name == "ocean_unprotected":
        return [], ["DELETE FROM ProgressionTreeNodeUnlocks WHERE TargetKind = 'KIND_MODIFIER' AND TargetType = 'MOD_TECH_EX_NO_OCEAN_DAMAGE';"], []
    for mid, attrs, unit, extra, turn in PROBES[name]:
        m = ET.Element(f"{g}Modifier", {"id": mid, "collection": "COLLECTION_OWNER", "effect": "EFFECT_PLAYER_DISABLE_BUILD_UNIT", **attrs})
        reqs = ET.SubElement(m, f"{g}OwnerRequirements")
        if isinstance(turn, int):  # from that game turn
            r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_GAME_TURN_ATLEAST"})
            ET.SubElement(r, f"{g}Argument", {"name": "MinGameTurn"}).text = str(turn)
        else:  # once the player has completed that node
            r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE"})
            ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = turn
            ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = "1"
        ET.SubElement(m, f"{g}Argument", {"name": "UnitType"}).text = unit
        for k, v in extra.items():
            ET.SubElement(m, f"{g}Argument", {"name": k}).text = v
        defs.append(m)
        sql.append(f"INSERT INTO TraitModifiers (TraitType, ModifierId) VALUES ('TRAIT_LEADER_MAJOR_CIV', '{mid}');")
        units.append({"id": mid, "unit": unit, "fromTurn": turn})
    return defs, sql, units


_BASE_REQUIREMENTS: set[str] = set()


def check_xrefs(game: Path, defs: list[ET.Element], w: str) -> None:
    """Every <Requirement xref="..."> in the mod's effects names a requirement of the base game or of the mod itself.
    The mod's effects load in every game, also without a DLC; a requirement of a DLC is missing then, the gameplay
    database fails validation and the game crashed at a load (2026-11-07). The simulation does not model requirement
    rows, so its foreign-key check cannot see this."""
    if not _BASE_REQUIREMENTS:
        for f in sorted((game / "Base" / "modules").glob("*/data/**/*.xml")):
            try:
                _BASE_REQUIREMENTS.update(el.get("id") for el in ET.parse(f).getroot().iter()
                                          if c.strip_ns(el.tag) == "Requirement" and el.get("id"))
            except ET.ParseError:
                pass
    own = {el.get("id") for d in defs for el in d.iter() if c.strip_ns(el.tag) == "Requirement" and el.get("id")}
    bad = sorted({el.get("xref") for d in defs for el in d.iter() if c.strip_ns(el.tag) == "Requirement" and el.get("xref")}
                 - _BASE_REQUIREMENTS - own)
    if bad:
        raise SystemExit(f"world {w}: the mod's effects name requirements that only a DLC defines: {bad}")


def fk_set(sim):
    return {(t, p, tuple(sorted(v.items()))) for t, p, v in sim.foreign_key_violations()}


def validate(game, world):
    sim = c.Simulator(game)
    mods = c.load_base_modules(game, include_dlc=True) + [c.parse_modinfo(OUT / f"{MOD_ID}.modinfo")]
    # With the Catch-up Research option on, so that its rules are validated too (both values have the same rows).
    config = {f"Game/{CATCHUP_KEY}": "CA_CATCHUP_100"}
    for path in c.database_items(c.applicable_groups(mods, world, config)):
        sim.apply_file(path)
    return sim


def dlc_sets(game: Path) -> list[tuple[str, list[Path]]]:
    """The DLC sets of check_dlc_sets, as modinfo paths: no DLC, all DLC, each DLC module alone with the DLC it
    depends on, and each pair of DLC that a DLC's ModInUse criterion links (54 on game 1.5.1.41: content that loads
    only when both DLC are present, for example a leader's unlocks for a civ, or a narrative story). No DLC finds
    every mod row that needs a DLC's rows (they are all absent); all DLC, each DLC alone and each pair find rows that
    clash with a DLC's rows, or that need one side of a pair. Not every combination (2^41): a failure that needs
    another exact mix of DLC is not seen."""
    paths = sorted((game / "DLC").glob("*/modules/*.modinfo"))
    dlc = {p: c.parse_modinfo(p) for p in paths}
    by_id = {m.id: m for m in dlc.values()}

    def closure(ids):
        want, todo = set(), list(ids)
        while todo:
            x = todo.pop()
            if x not in want and x in by_id:
                want.add(x)
                todo += by_id[x].dependencies
        return [q for q in paths if dlc[q].id in want]

    out = [("no DLC", []), ("all DLC", paths)]
    out += [(f"only {m.id}", closure([m.id])) for m in dlc.values()]
    pairs = sorted({tuple(sorted((m.id, text))) for m in dlc.values() for _, conds in m.criteria.values()
                    for tag, text in conds if tag in ("ModInUse", "ModIsEnabled") and text in by_id and text != m.id})
    out += [(f"pair {a}+{b}", closure([a, b])) for a, b in pairs]
    return out


def _dlc_set_problems(task: tuple) -> tuple[list[str], dict[str, int]]:
    """One DLC set of check_dlc_sets (top level, so that a worker process can run it): the problems, and each tree
    node's max depth with the mod (node_max_depths, for check_node_depths)."""
    game, world, modinfo, label, dlc_paths = task
    base = c.load_base_modules(game, include_dlc=False)
    mods = base + c.order_by_dependencies([c.parse_modinfo(p) for p in dlc_paths], {m.id for m in base})
    config = {f"Game/{CATCHUP_KEY}": "CA_CATCHUP_100"}

    def load(ms):
        sim = c.Simulator(game)
        for path in c.database_items(c.applicable_groups(ms, world, config)):
            sim.apply_file(path)
        issues = {(i.table, i.kind, i.detail, tuple(sorted((i.values or {}).items()))) for i in sim.issues}
        return issues, fk_set(sim), sim

    i0, f0, _ = load(mods)
    i1, f1, sim = load(mods + [c.parse_modinfo(modinfo)])
    return ([f"{label}: {t} {k}: {d} {dict(v)}" for t, k, d, v in sorted(i1 - i0)]
            + [f"{label}: {t} -> {p}: {dict(v)}" for t, p, v in sorted(f1 - f0)]), node_max_depths(sim)


def node_max_depths(sim) -> dict[str, int]:
    """Each progression tree node's max depth: the highest UnlockDepth of its unlock rows (the schema has no column for
    it; rule 2n reads it the same way). A node with no unlock row has depth 1. Repeatable nodes (Future Tech) are left
    out. In game the CATCHUP records' max agreed with this (Iron Working: 2 in the Antiquity world with the Gauls DLC, 1
    in the later worlds of 0.8.0; runs 20261206-220345-w3 and -w5)."""
    out = {n: 1 for (n,) in sim.db.execute("SELECT ProgressionTreeNodeType FROM ProgressionTreeNodes WHERE NOT Repeatable")}
    for n, d in sim.db.execute("SELECT ProgressionTreeNodeType, MAX(UnlockDepth) FROM ProgressionTreeNodeUnlocks GROUP BY 1"):
        if n in out:
            out[n] = max(1, int(d))
    return out


# (DLC set label, world) -> node -> max depth, with the mod: filled by check_dlc_sets for check_node_depths.
DLC_SET_DEPTHS: dict[tuple[str, str], dict[str, int]] = {}


def check_node_depths(worlds: list[str], sets: list[tuple[str, list[Path]]]) -> tuple[int, list[tuple[str, str]], list[str]]:
    """No progression tree node may have a lower max depth in a later world than in an earlier one, in any DLC set of
    check_dlc_sets. At a world load the engine resets a node whose depth is above the new world's max depth to depth 0
    (the Gauls DLC adds Iron Working's only depth-2 row, WONDER_VIX, to the Antiquity world; up to 0.8.0 the later worlds
    had max depth 1, and every civ that had mastered Iron Working lost the node at the Exploration load: runs
    20261206-220345-w3 and -w5). Returns the number of (set, node, pair of worlds) compared (a control), the problems,
    and every difference between worlds (higher too), for the report."""
    order = [w for w in AGES if w in worlds]
    compared, problems, diffs = 0, [], []
    for label, _ in sets:
        depth = {w: DLC_SET_DEPTHS.get((label, w), {}) for w in order}
        for i, early in enumerate(order):
            for late in order[i + 1:]:
                for n in sorted(set(depth[early]) & set(depth[late])):
                    compared += 1
                    a, b = depth[early][n], depth[late][n]
                    if a != b:
                        diffs.append(f"{label}: {n}: max depth {a} in {NAME[early]}, {b} in {NAME[late]}")
                        if b < a:
                            problems.append((late, f"{label}: {n}: max depth {a} in {NAME[early]}, only {b} in {NAME[late]} "
                                                   "(a civ with the higher depth loses the node at the load)"))
    return compared, problems, diffs


def check_dlc_sets(game: Path, worlds: list[str], sets: list[tuple[str, list[Path]]]) -> dict[str, tuple[int, list[str]]]:
    """Load issues and foreign-key violations that the mod adds to the database of each world for each DLC set (a
    player who owns only some DLC). The game loads only the DLC that the account owns; a broken mod row then fails
    the database validation and the game crashes at a load (2026-11-07). The validation above loads all DLC only.
    Returns per world the number of mod files that load with no DLC (a control: 0 means the check saw no mod) and
    the problems. Requirement rows are not modelled: check_xrefs covers them. The sets run in parallel processes
    (about 37 s per world in one process)."""
    from concurrent.futures import ProcessPoolExecutor
    modinfo = OUT / f"{MOD_ID}.modinfo"
    tasks = [(game, w, modinfo, label, paths) for w in worlds for label, paths in sets]
    with ProcessPoolExecutor(max_workers=max(1, min(len(tasks), (os.cpu_count() or 2) - 1, 16))) as pool:
        results = list(pool.map(_dlc_set_problems, tasks))
    for t, (_, depths) in zip(tasks, results):
        DLC_SET_DEPTHS[(t[3], t[1])] = depths
    results = [r for r, _ in results]
    base, mod = c.load_base_modules(game, include_dlc=False), c.parse_modinfo(modinfo)
    config = {f"Game/{CATCHUP_KEY}": "CA_CATCHUP_100"}
    out = {}
    for w in worlds:
        control = len(c.database_items([(m, g) for m, g in c.applicable_groups(base + [mod], w, config) if m is mod]))
        out[w] = (control, [p for t, r in zip(tasks, results) if t[1] == w for p in r])
    return out


def check_dlc_scope(builds: list[WorldBuild], sets: list[tuple[str, list[Path]]]) -> dict[str, tuple[int, int, list[str]]]:
    """The mod's DLC groups that each DLC set loads, from the built modinfo (no database load). A DLC group of the mod
    (a gate's copies, or the catch-up of its trees in each option value) must apply exactly when every module of its
    gate is in the set, and exactly when the DLC groups it was copied from apply in their own age with that set: so a
    game sees a DLC's content of another age when, and only when, it sees that content in the DLC's own age. Every group
    of the mod with a ModInUse criterion must be one of these. Returns per world the number of (set, group, option
    value) states seen on and off (a control: a check that saw no group on, or none off, proves nothing) and the
    problems."""
    game = builds[0].game
    mod = c.parse_modinfo(OUT / f"{MOD_ID}.modinfo")
    base = c.load_base_modules(game, include_dlc=False)
    parsed = {p: c.parse_modinfo(p) for _, paths in sets for p in paths}
    expected = {}  # world -> {group id: (gate, option value or None, sources)}
    for b in builds:
        exp = {f"ca-{b.w}-{dlc_gate_id(gate)}": (gate, None, b.dlc_sources.get(gate, set()))
               for gate in set(b.dlc_items) | set(b.dlc_text_items)}
        exp.update({f"ca-{b.w}-catchup-{CATCHUP[value]}-{dlc_gate_id(gate)}": (gate, value, b.dlc_sources.get(gate, set()))
                    for value, gate in b.catchup_dlc_items})
        exp.update({f"ca-{b.w}-mastery-{dlc_gate_id(gate)}": (gate, None, b.dlc_sources.get(gate, set()))
                    for gate in b.mastery_dlc_items})
        expected[b.world] = exp
    out = {b.world: [0, 0, []] for b in builds}
    known = {gid for exp in expected.values() for gid in exp}
    group_ids = {g.id for g in mod.groups}
    first = builds[0].world
    for g in mod.groups:
        if any(t == "ModInUse" for t, _ in mod.criteria.get(g.criteria, (False, []))[1]) and g.id not in known:
            out[first][2].append(f"group {g.id}: a ModInUse criterion, but not a DLC gate of the build")
    for b in builds:
        for gid, (gate, _, sources) in expected[b.world].items():
            if gid not in group_ids:
                out[b.world][2].append(f"{gid}: not in the modinfo")
            if not sources:
                out[b.world][2].append(f"{gid}: no DLC group copied into it")
    for label, paths in sets:
        dl = c.order_by_dependencies([parsed[p] for p in paths], {m.id for m in base})
        ids = {m.id for m in dl}
        own_age = {a: {(m.id, g.id) for m, g in c.applicable_groups(base + dl, a)} for a in AGES}
        for b in builds:
            for value in [None, *CATCHUP]:
                config = {f"Game/{CATCHUP_KEY}": value} if value else {}
                on = {g.id for m, g in c.applicable_groups(base + dl + [mod], b.world, config) if m is mod}
                for gid, (gate, gvalue, sources) in expected[b.world].items():
                    want = set(gate) <= ids and gvalue in (None, value)
                    out[b.world][0 if gid in on else 1] += 1
                    if (gid in on) != want:
                        out[b.world][2].append(f"{label}, option {value}: {gid} {'applies' if gid in on else 'does not apply'} "
                                               f"(gate {', '.join(gate)})")
                    src = {(m_id, g_id) in own_age[age] for age, m_id, g_id in sources}
                    if value is None and src and src != {set(gate) <= ids}:
                        out[b.world][2].append(f"{label}: {gid}: its DLC groups {'apply' if True in src else 'do not apply'} in "
                                               f"their own age{' (not all)' if len(src) > 1 else ''}, the copy "
                                               f"{'does' if set(gate) <= ids else 'does not'}")
    for w, (n_on, n_off, problems) in out.items():
        if expected[w] and (not n_on or not n_off):
            problems.insert(0, f"control: DLC groups seen on {n_on} times, off {n_off} times (the check saw no change)")
    return {w: tuple(v) for w, v in out.items()}


# The tables of a DLC's content whose rows check_dlc_own_rows compares, as one text per row ('>' and '@' separate the
# values; a row is the DLC's when one value is one of its own names, dlc_own_names). Not compared as tables: Modifiers
# and RequirementSets of GameEffects files (the offline database has only their ids; their definitions, with arguments
# and requirements, are compared as "Modifier definitions" and "RequirementSet definitions") and text (not in the
# database; compared as "Text" from the UpdateText files that load).
OWN_ROW_QUERIES = {
    "Units": "SELECT UnitType FROM Units",
    "Constructibles": "SELECT ConstructibleType FROM Constructibles",
    "ProgressionTreeNodes": "SELECT ProgressionTreeNodeType FROM ProgressionTreeNodes",
    "ProgressionTreeNodeUnlocks": "SELECT ProgressionTreeNodeType || '>' || TargetType || '@' || UnlockDepth FROM ProgressionTreeNodeUnlocks",
    "UnitReplaces": "SELECT CivUniqueUnitType || '>' || ReplacesUnitType FROM UnitReplaces",
    "TraitModifiers": "SELECT TraitType || '>' || ModifierId FROM TraitModifiers",
    "Unit_TransitionRetains": "SELECT UnitType FROM Unit_TransitionRetains",
    "TypeTags": "SELECT Type || '>' || Tag FROM TypeTags",
    "Requirements": "SELECT RequirementId || '>' || RequirementType FROM Requirements",
    "RequirementArguments": "SELECT RequirementId || '>' || Name || '>' || Value FROM RequirementArguments",
    "RequirementSetRequirements": "SELECT RequirementSetId || '>' || RequirementId FROM RequirementSetRequirements",
}
# Id columns whose values in a DLC's own Database files are its own names (besides Types).
OWN_ID_COLUMNS = {"Types": "Type", "Modifiers": "ModifierId", "Requirements": "RequirementId", "RequirementSets": "RequirementSetId"}


def dlc_own_names(mod) -> set[str]:
    """A DLC module's own names: the Types, modifier, requirement and requirement-set ids that its own database files
    define (XML; its SQL files define none on 1.5.1.41), and the tags of its English text."""
    out = set()
    for grp in mod.groups:
        for tag, paths in grp.actions:
            for item in paths if tag in ("UpdateDatabase", "UpdateText") else []:
                f = mod.folder / item
                if f.suffix.lower() != ".xml" or not f.exists():
                    continue
                if tag == "UpdateText":
                    root = english_text(mod, item)
                    out |= {el.get("Tag") for el in root.iter() if el.get("Tag")} if root is not None else set()
                    continue
                root = ET.parse(f).getroot()
                if c.strip_ns(root.tag) == "GameEffects":
                    out |= {el.get("id") for el in root if el.get("id")}
                    continue
                for tbl in root:
                    col = OWN_ID_COLUMNS.get(c.strip_ns(tbl.tag))
                    if col:
                        out |= {op.get(col) or (op.findtext(col) or "").strip() for op in tbl} - {""}
    return out


_DEFS_CACHE: dict[str, dict[str, str]] = {}
_TEXT_CACHE: dict[str, set[str]] = {}


def _definitions(path: str) -> dict[str, str]:
    """id -> a hash of the definition (arguments, requirements, strings) of each effect of a GameEffects file."""
    if path not in _DEFS_CACHE:
        root = ET.parse(path).getroot()
        for el in root.iter():  # layout (indentation, the text after an element) is not part of a definition
            el.tail = None
            el.text = (el.text or "").strip() or None
        _DEFS_CACHE[path] = {el.get("id"): hashlib.sha1(ET.tostring(el)).hexdigest()[:12] for el in root if el.get("id")}
    return _DEFS_CACHE[path]


def _text_tags(mods, world: str, config: dict) -> set[str]:
    """The English text tags that load in this world with these modules (the mod's copies included)."""
    tags = set()
    for m, g in c.applicable_groups(mods, world, config):
        for tag, paths in g.actions:
            for item in paths if tag == "UpdateText" else []:
                key = str(m.folder / item)
                if key not in _TEXT_CACHE:
                    if m.id == MOD_ID:
                        f = m.folder / item
                        root = ET.parse(f).getroot() if f.exists() else None
                    else:
                        root = english_text(m, item)
                    _TEXT_CACHE[key] = {el.get("Tag") for el in root.iter() if el.get("Tag")} if root is not None else set()
                tags |= _TEXT_CACHE[key]
    return tags


def _own_rows(task: tuple) -> tuple[dict, dict, list]:
    """The rows of one world and DLC set that check_dlc_own_rows compares, without and with the mod, as {kind: set of
    texts} (only the rows that name one of `names`), and the dropped copy keys of `drops` that are missing with the mod
    (top level, for a worker process)."""
    game, world, modinfo, dlc_paths, names, drops = task
    base = c.load_base_modules(game, include_dlc=False)
    mods = base + c.order_by_dependencies([c.parse_modinfo(p) for p in dlc_paths], {m.id for m in base})
    config = {f"Game/{CATCHUP_KEY}": "CA_CATCHUP_100"}
    mine = lambda rows: {r for r in rows if names & set(re.split(r"[>@]", str(r)))}

    def load(ms):
        sim = c.Simulator(game)
        for path in c.database_items(c.applicable_groups(ms, world, config)):
            sim.apply_file(path)
        rows = {t: mine(r[0] for r in sim.db.execute(q)) for t, q in OWN_ROW_QUERIES.items()}
        rows["Modifier definitions"] = {f"{i}>{_definitions(f).get(i)}" for i, f in sim.modifiers.items() if i in names}
        rows["RequirementSet definitions"] = {f"{i}>{_definitions(f).get(i)}" for i, f in sim.requirement_sets.items() if i in names}
        rows["Text"] = _text_tags(ms, world, config) & names
        return sim, rows

    _, without = load(mods)
    sim, with_mod = load(mods + [c.parse_modinfo(modinfo)])
    missing = []
    text = with_mod["Text"] | (_text_tags(mods + [c.parse_modinfo(modinfo)], world, config) if drops else set())
    for kind, table, key in drops:
        if kind == "text":
            ok = key in text
        elif kind == "effect":
            ok = key in (sim.modifiers if table == "Modifier" else sim.requirement_sets)
        else:
            values = dict(key)
            pk = [r[1] for r in sim.db.execute(f'PRAGMA table_info("{table}")') if r[5]]
            cols = pk if pk and all(k in values for k in pk) else list(values)
            ok = sim.db.execute(f'SELECT 1 FROM "{table}" WHERE ' + " AND ".join(f'"{k}" IS ?' for k in cols),
                                [values[k] for k in cols]).fetchone() is not None
        if not ok:
            missing.append((kind, table, key))
    return without, with_mod, missing


def dlc_closure(ids, all_paths: list[Path]) -> list[Path]:
    """The modinfo paths of these DLC modules and the DLC they depend on."""
    dlc = {p: c.parse_modinfo(p) for p in all_paths}
    by_id = {m.id: m for m in dlc.values()}
    want, todo = set(), list(ids)
    while todo:
        x = todo.pop()
        if x not in want and x in by_id:
            want.add(x)
            todo += by_id[x].dependencies
    return [p for p in all_paths if dlc[p].id in want]


def check_dlc_own_rows(builds: list[WorldBuild], sets: list[tuple[str, list[Path]]]) -> dict[str, tuple[int, int, list[str]]]:
    """For each DLC gate of the copies, in each world, with only the gate's DLC (and the DLC they depend on) against all
    DLC:
    1. The rows that the mod adds and that name the DLC's own names (dlc_own_names) are the same: the tables of
       OWN_ROW_QUERIES, the definitions of its game effects (arguments and requirements) and its English text. This
       finds copies that load only with more DLC.
    2. Each key that the build left out of the gate's copies because the world already had it (dlc_dropped: a row, a
       modifier or requirement set, a text tag) is there with only the gate's DLC. Point 1 cannot see this: with all DLC
       the other DLC's own row is there, without it the row is missing with and without the mod.
    check_dlc_sets cannot see a missing row. Rows that the game's own data has only with more DLC (a pair of DLC) are
    left out of point 1: the measure is what the mod adds. Returns per world the number of rows of point 1 with only
    the gate's DLC and the number of keys of point 2 (controls: none of point 1 means the check compared nothing), and
    the problems."""
    from concurrent.futures import ProcessPoolExecutor
    game = builds[0].game
    modinfo = OUT / f"{MOD_ID}.modinfo"
    all_paths = dict(sets)["all DLC"]
    dlc = {m.id: m for m in (c.parse_modinfo(p) for p in all_paths)}
    gates = sorted({g for b in builds for g in b.dlc_sources})
    own = {g: set().union(*(dlc_own_names(dlc[m]) for m in g)) for g in gates}
    every = set().union(*own.values()) if own else set()
    worlds = [b.world for b in builds]
    drops = {(b.world, g): sorted(set(v), key=repr) for b in builds for g, v in b.dlc_dropped.items()}
    tasks = [(game, w, modinfo, all_paths, every, []) for w in worlds]
    tasks += [(game, w, modinfo, dlc_closure(g, all_paths), own[g], drops.get((w, g), [])) for g in gates for w in worlds]
    with ProcessPoolExecutor(max_workers=max(1, min(len(tasks), (os.cpu_count() or 2) - 1, 16))) as pool:
        results = list(pool.map(_own_rows, tasks))
    full = {w: r[:2] for w, r in zip(worlds, results)}
    out = {w: [0, 0, []] for w in worlds}
    by_kind = {w: Counter() for w in worlds}
    for (_, w, _, _, names, dropped), (part_base, part_mod, missing), g in zip(
            tasks[len(worlds):], results[len(worlds):], [g for g in gates for _ in worlds]):
        full_base, full_mod = full[w]
        label = f"only {'+'.join(g)}"
        for kind in part_mod:
            added_full = {r for r in full_mod[kind] - full_base[kind] if names & set(re.split(r"[>@]", r))}
            added_part = part_mod[kind] - part_base[kind]
            out[w][0] += len(added_part)
            by_kind[w][kind] += len(added_part)
            lost = sorted(added_full - added_part)
            if lost:
                out[w][2].append(f"{label}: {kind}: {len(lost)} rows that the mod adds with all DLC are missing: {lost[:6]}")
        out[w][1] += len(dropped)
        if missing:
            out[w][2].append(f"{label}: {len(missing)} keys that the copies left out (the world had them) are missing with "
                             f"only this DLC: {[(k, t, x if k != 'row' else dict(x)) for k, t, x in missing[:4]]}")
    for w in worlds:
        if gates and not out[w][0]:
            out[w][2].insert(0, "control: the mod adds no row of a DLC's own names in any only-DLC set (the check compared nothing)")
        print(f"DLC own rows, world {SHORT[w]}, with a DLC alone, per kind: {dict(sorted(by_kind[w].items()))}")
    return {w: tuple(v) for w, v in out.items()}


def prune_dangling(b: WorldBuild, violations) -> int:
    removed = 0
    for item in b.all_items():
        path = OUT / item
        if path.suffix.lower() != ".xml":
            continue
        root = ET.parse(path).getroot()
        if c.strip_ns(root.tag) != "Database":
            continue
        changed = False
        for tbl_el in list(root):
            for table, parent, values in violations:
                if c.strip_ns(tbl_el.tag).lower() != table.lower():
                    continue
                for op in list(tbl_el):
                    attrs = {k.lower(): v for k, v in op.attrib.items()}
                    if all(str(attrs.get(k.lower())) == str(v) for k, v in values):
                        tbl_el.remove(op)
                        changed = True
                        removed += 1
                        b.counters["dangling"][f"{table} -> {parent}"] += 1
            if len(tbl_el) == 0:
                root.remove(tbl_el)
        if changed:
            write_xml(root, path)
    return removed


def main() -> None:
    global OUT, BUILD_REPORT, _GAME_DIR  # --out, --game-dir
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", type=Path, default=c.DEFAULT_GAME_DIR)
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--checks", action="store_true", help="add the in-game check script and the automation test")
    ap.add_argument("--fast-test", nargs="?", const=0.1, type=float, metavar="FACTOR")
    ap.add_argument("--age-points", type=int, default=None, metavar="N",
                    help="each world age ends at N age-progress points (test setting)")
    ap.add_argument("--package", action="store_true",
                    help="release build: write build-info.json and zip the mod to build/dist (refused with test settings)")
    ap.add_argument("--probe", choices=sorted(PROBES), default=None,
                    help="test build: add the test modifiers of a probe (needs --checks; see PROBES)")
    ap.add_argument("--disable-rule", action="append", choices=sorted(DISABLE_RULES), default=None,
                    help="test build: a negative control without this rule (repeatable; see DISABLE_RULES)")
    ap.add_argument("--control", action="store_true",
                    help="test build: the base game with the mod's logging and automation test only (needs --checks)")
    ap.add_argument("--no-dlc-checks", action="store_true",
                    help="test build: leave out the checks of each DLC set (check_dlc_sets, check_node_depths, "
                         "check_dlc_scope, check_dlc_own_rows: up to 16 processes, about a minute of CPU on all cores). "
                         "The test runners (live.py install, iterate.py) use it; the release build (--package) and the "
                         "offline check (verify.py: build_mod.py --checks) run them")
    ap.add_argument("--out", type=Path, default=None, metavar="DIR",
                    help="build the mod in DIR/continuous-ages and the build report in DIR (default: build/). Parallel "
                         "games (iterate.py --worker N) each build in their own folder")
    args = ap.parse_args()
    game = _GAME_DIR = args.game_dir
    if args.package and (args.checks or args.fast_test is not None or args.age_points or args.probe or args.disable_rule or args.control
                         or args.no_dlc_checks):
        ap.error("--package makes a release build: leave out --checks, --fast-test, --age-points, --probe, --disable-rule, "
                 "--control and --no-dlc-checks")
    if args.no_dlc_checks and not args.checks:
        ap.error("--no-dlc-checks is for test builds: add --checks")
    if args.package and args.out:
        ap.error("--package builds in build/continuous-ages: leave out --out")
    if args.out:
        OUT = args.out.resolve() / MOD_ID
        BUILD_REPORT = args.out.resolve() / f"{MOD_ID}-build-report.md"
    if args.control and not args.checks:
        ap.error("--control makes a test build: add --checks")
    if args.disable_rule and not args.checks:
        ap.error("--disable-rule makes a test build: add --checks")
    if args.probe and not args.checks:
        ap.error("--probe needs --checks (the check script logs the probe's answers)")

    OUT.mkdir(parents=True, exist_ok=True)
    key = cache_key(args, game)
    cache = cache_claim(key) if key else "off"
    if cache == "hit":
        cache_restore(key)
        if args.install:
            install()
        return
    if cache == "save":
        tee = sys.stdout = _Tee(sys.stdout)
    for child in OUT.iterdir():
        shutil.rmtree(child) if child.is_dir() else child.unlink()

    base_mods = c.load_base_modules(game)
    all_mods = c.load_base_modules(game, include_dlc=True)
    builds = [WorldBuild(game, world, args) for world in AGES]
    starters = age_starter_items({b.world: b.sim for b in builds})
    dlc_sims = {a: c.simulate(game, a, include_dlc=True) for a in AGES}
    civ_content = civ_age_content({a: dlc_sims[a] for a in GATES})
    gaps = replace_gaps(dlc_sims, civ_content)
    print(f"unique units that no longer block their base unit before the gate (rule 2i): {[f'{u}>{b}' for u, b, _, _ in gaps]}")
    trait_locks = world_trait_locks(dlc_sims)
    print("units without the trait lock of an earlier world (rule 2q): " + "; ".join(
        f"{NAME[w]} {[u[5:] for u, _ in v]}" for w, v in trait_locks.items() if v))
    deleted_types = world_deleted_types(game, dlc_sims)
    print("types that a world's own data deletes, defined again from another world (rule 2r): " + "; ".join(
        f"{NAME[w]} {[t for t, *_ in v]}" for w, v in deleted_types.items() if v))
    pol_unlocks = policy_unlocks(dlc_sims)
    abil_defs, abil_sql, abil_skipped = civ_ability_modifiers(game, dlc_sims)
    print(f"civ abilities gated: {len(abil_defs)} modifiers, {len(abil_sql)} trait rows; left out: {abil_skipped}")
    upgrades = cross_age_upgrades(dlc_sims)
    kept = kept_resources(dlc_sims)
    print("kept resources with the effects of their last valid age (rule 2j): " + "; ".join(
        f"{NAME[w]} {[(e['resource'][9:], len(e['effects'])) for e in v]}" for w, v in kept.items() if v))
    projects = project_groups(dlc_sims, world_projects(dlc_sims))
    print("final projects, with their world age (rule 2k): " + ", ".join(
        f"{p[8:]} ({i['why']})" for p, i in projects.items() if i["final"]))
    print("achievement projects, once per game (rule 2l): " + ", ".join(p[8:] for p, i in projects.items() if not i["final"]))
    inventory, inventory_bases, inventory_changed = inventory_classes(dlc_sims, air="aircraft" not in disabled_rules(args))
    print("unit inventory: unique units of another class than the base type they replace (counted as the base's class): "
          + ("; ".join(inventory_changed) or "none"))
    religion = religious_units(dlc_sims)
    print("religious units, only in their world age (rule 2m): " + ", ".join(
        f"{u[5:]} ({'/'.join(NAME[a] for a in AGES if a in ages)})" for u, ages in religion.items()))
    treasure_units = {t for s in dlc_sims.values() for (t,) in s.db.execute(
        "SELECT Type FROM TypeTags WHERE Tag = ?", (WORLD_SYSTEM_TREASURE_TAG,))}
    if not treasure_units:
        raise SystemExit(f"rule 2p: no unit has the tag {WORLD_SYSTEM_TREASURE_TAG} in the game data (a game patch?)")
    node_ages = node_native_ages(dlc_sims)
    for b in builds:
        b.treasure_units = treasure_units
        b.kept_resources = kept[b.world]
        b.project_groups = projects
        b.religious_units = religion
        b.inventory_units = sorted(inventory)
        b.starters = starters
        b.civ_content = civ_content
        b.replace_gaps = gaps
        b.trait_locks = trait_locks[b.world]
        b.deleted_types = deleted_types[b.world]
        b.policy_unlocks = pol_unlocks
        b.civ_abilities = (abil_defs, abil_sql)
        b.cross_upgrades = upgrades
        b.native = dlc_sims[b.world]  # the world's own data (base game and DLC), not changed by the copies
        world = b.world
        groups = other_age_groups(base_mods, world)
        b.copy_content(groups, all_mods)
        # Then the DLC's content of the other ages, each file only with its DLC (dlc_gate). Negative control (test build):
        # --disable-rule dlccopy leaves them out, as up to 0.8.0.
        base_keys = {(m.id, g.id) for _, m, g in groups}
        dlc_groups = [] if "dlccopy" in disabled_rules(args) else [
            t for t in other_age_groups(all_mods, world) if (t[1].id, t[2].id) not in base_keys]
        b.copy_content(dlc_groups, all_mods)
        b.copy_text(groups + dlc_groups, all_mods)
        if b.world == "AGE_ANTIQUITY" and "6d" not in disabled_rules(args):
            b.distant_ai_rows = distant_ai_rows(game)
        sql, defs = b.rules()
        if b.world_system:  # rule 2p, treasure fleets (WorldBuild.copy_file changed the copied definitions)
            by_age = Counter(age for _, _, age, _ in b.world_system)
            sql += ("\n-- 2p. Effects of a world system count only in their own world age: the treasure-fleet effects of the "
                    + ", ".join(f"{NAME[a]} data ({n})" for a, n in sorted(by_age.items()))
                    + "\n--     copied into this world have the owner requirement 'the world age is the age of their data'.\n")
        if b.dlc_items or b.dlc_text_items:  # rule 2o's marker (its rows are the DLC groups of the modinfo, not this file)
            sql += ("\n-- 2o. The DLC's content of the other ages is in this world too, each copy only with its DLC (dlc_gate): "
                    f"{len(set(b.dlc_items) | set(b.dlc_text_items))} DLC groups\n--     of the modinfo; their catch-up and "
                    "rule 2n rows are in files of those groups.\n")
        check_rule_proofs(sql, b.w)
        if args.probe:
            probe_defs, probe_sql, probe_units = probe_modifiers(args.probe)
            defs += probe_defs
            sql += f"\n-- PROBE {args.probe} (test build only).\n" + "\n".join(probe_sql) + "\n"
        (OUT / "data" / b.w).mkdir(parents=True, exist_ok=True)
        (OUT / "data" / b.w / "continuous-ages-rules.sql").write_text(sql, encoding="utf-8")
        catchup_defs, catchup_sql, b.catchup_nodes, catchup_dlc = b.catchup(set(b.info["tech"]["removed_repeatable"])
                                                                            | set(b.info["civic"]["removed_repeatable"]))
        defs += catchup_defs
        b.catchup_items = {}
        for value, text in catchup_sql.items():
            b.catchup_items[value] = f"data/{b.w}/continuous-ages-catchup-{CATCHUP[value]}.sql"
            (OUT / b.catchup_items[value]).write_text(text, encoding="utf-8")
        # The catch-up of copied DLC trees: definitions in the DLC gate's own group, attachments per option value
        # in a group that also needs the DLC (modinfo_xml).
        b.catchup_dlc_items = {}
        for gate, (gate_defs, gate_sql) in catchup_dlc.items():
            check_xrefs(game, gate_defs, b.w)
            item = f"data/{b.w}/continuous-ages-catchup-{dlc_gate_id(gate)}.xml"
            root = ET.Element("{GameEffects}GameEffects")
            root.extend(gate_defs)
            write_xml(root, OUT / item)
            b.dlc_items[gate].append(item)
            for value, text in gate_sql.items():
                b.catchup_dlc_items[(value, gate)] = f"data/{b.w}/continuous-ages-catchup-{CATCHUP[value]}-{dlc_gate_id(gate)}.sql"
                (OUT / b.catchup_dlc_items[(value, gate)]).write_text(text, encoding="utf-8")
        check_xrefs(game, defs, b.w)
        b.defs = defs  # rule 2n adds its copies below, after a first load of the built world
        write_xml(b.effects_xml(defs), OUT / "data" / b.w / "continuous-ages-effects.xml")

    (OUT / "text" / "en_us").mkdir(parents=True, exist_ok=True)
    (OUT / "text" / "en_us" / "ContinuousAgesText.xml").write_text(text_xml(), encoding="utf-8")
    (OUT / "config").mkdir(parents=True, exist_ok=True)
    (OUT / "config" / "continuous-ages-config.xml").write_text(config_xml(), encoding="utf-8")
    (OUT / "scripts").mkdir(parents=True, exist_ok=True)
    script = transition_script(game)
    if "army" in disabled_rules(args):
        # Negative control (test build): kept packed units are not put back into their army (up to 0.6.0).
        marker = "var g_caRepackArmies = true; // CA_REPACK_ARMIES"
        if marker not in script:
            raise SystemExit("--disable-rule army: the marker CA_REPACK_ARMIES is not in the transition script")
        script = script.replace(marker, "var g_caRepackArmies = false; // CA_REPACK_ARMIES")
    # Negative controls of the unit step (test builds): its switch in the transition script is off.
    for rule, switch in (("shadowplot", "g_caShadowPlot"), ("inventory", "g_caInventory"), ("cmdpromo", "g_caCmdPromo"),
                         ("invconvert", "g_caInvConvert")):
        marker = f"var {switch} = true; // CA_"
        if rule in disabled_rules(args):
            if script.count(marker) != 1:
                raise SystemExit(f"--disable-rule {rule}: the switch {switch} is not in the transition script once")
            script = script.replace(marker, f"var {switch} = false; // CA_")
    # The unit inventory's classes, also of the types that a world does not define (inventory_classes).
    for var, name, value in (("g_caInvClasses", "CA_INV_CLASSES", inventory), ("g_caInvBases", "CA_INV_BASES", inventory_bases)):
        marker = f"var {var} = {{}}; // {name}"
        if script.count(marker) != 1:
            raise SystemExit(f"the transition script has no {name} line")
        script = script.replace(marker, f"var {var} = {json.dumps(value, separators=(',', ':'))}; // {name}")
    (OUT / "scripts" / "age-transition-post-load.js").write_text(script, encoding="utf-8")
    (OUT / "ui").mkdir(parents=True, exist_ok=True)
    for f in ("ca-civ-age.js", "ca-tree-layout.js"):
        shutil.copyfile(Path(__file__).parent / "ui" / f, OUT / "ui" / f)
    if "promoretry" in disabled_rules(args):
        # Negative control (test build): a promotion refused with no reason clears its slot (up to 0.9.0).
        ui_js = OUT / "ui" / "ca-civ-age.js"
        marker = "var g_caCmdPromoRetry = true; // CA_CMD_PROMO_RETRY"
        text = ui_js.read_text(encoding="utf-8")
        if text.count(marker) != 1:
            raise SystemExit("--disable-rule promoretry: the switch g_caCmdPromoRetry is not in ui/ca-civ-age.js once")
        ui_js.write_text(text.replace(marker, "var g_caCmdPromoRetry = false; // CA_CMD_PROMO_RETRY"), encoding="utf-8")
    for rule, value in (("squadronbase", "false"), ("squadronplot", '"far"')):
        if rule not in disabled_rules(args):
            continue
        # Test builds: a human's Squadron Commander as an AI's (no order), or as one with no free plot next to it.
        ui_js = OUT / "ui" / "ca-civ-age.js"
        marker = "var g_caSquadronRebase = true; // CA_SQUADRON_REBASE"
        text = ui_js.read_text(encoding="utf-8")
        if text.count(marker) != 1:
            raise SystemExit(f"--disable-rule {rule}: the switch g_caSquadronRebase is not in ui/ca-civ-age.js once")
        ui_js.write_text(text.replace(marker, f"var g_caSquadronRebase = {value}; // CA_SQUADRON_REBASE"), encoding="utf-8")
    if not args.checks:
        # The scenarios' test hooks (CA_TEST_HOOK_BEGIN ... END in ui/ca-civ-age.js) are not in the player's build.
        ui_js = OUT / "ui" / "ca-civ-age.js"
        text = re.sub(r"(?ms)^[ \t]*// CA_TEST_HOOK_BEGIN.*?^[ \t]*// CA_TEST_HOOK_END[^\n]*\n", "", ui_js.read_text(encoding="utf-8"))
        if "TestExtra" in text or "CA_TEST_HOOK" in text:
            raise SystemExit("ui/ca-civ-age.js: a test hook is left in a build without --checks")
        ui_js.write_text(text, encoding="utf-8")
    if args.checks:
        for f in ("ca-checks.js", "ca-automation.js", "ca-ui-test.js", "ca-live.js"):
            shutil.copyfile(Path(__file__).parent / "checks" / f, OUT / "ui" / f)
        # The check of rule 2i needs the gap pairs (the rows are gone from the game's UnitReplaces).
        checks_js = OUT / "ui" / "ca-checks.js"
        marker = "const CA_REPLACE_GAPS = []; // CA_REPLACE_GAPS (filled by build_mod.py)"
        text = checks_js.read_text(encoding="utf-8")
        if marker not in text:
            raise SystemExit("ca-checks.js: the CA_REPLACE_GAPS line is missing")
        text = text.replace(marker, f"const CA_REPLACE_GAPS = {json.dumps([list(g) for g in gaps])};")
        wp_marker = "const CA_WORLD_PROJECTS = {}; // CA_WORLD_PROJECTS (filled by build_mod.py)"
        if wp_marker not in text:
            raise SystemExit("ca-checks.js: the CA_WORLD_PROJECTS line is missing")
        text = text.replace(wp_marker, "const CA_WORLD_PROJECTS = " + json.dumps(
            {p: {"ages": sorted(i["ages"]), "final": i["final"], "why": i["why"], "node": i["node"], "depth": i["depth"], "tag": i["tag"]}
             for p, i in projects.items()}) + ";")
        probe_marker = "const CA_PROBE = null; // CA_PROBE (filled by build_mod.py --probe)"
        if probe_marker not in text:
            raise SystemExit("ca-checks.js: the CA_PROBE line is missing")
        if args.probe:
            text = text.replace(probe_marker, f"const CA_PROBE = {json.dumps({'name': args.probe, 'items': probe_modifiers(args.probe)[2]})};")
        checks_js.write_text(text, encoding="utf-8")
    (OUT / f"{MOD_ID}.modinfo").write_text(control_modinfo_xml(args.age_points) if args.control else
                                            modinfo_xml(builds, args.checks, args.fast_test, game), encoding="utf-8")
    if args.probe == "scenarioscript":
        # Probe build only (--package refuses --probe): the probe script under ScenarioScripts and UIScripts.
        shutil.copyfile(Path(__file__).parent / "checks" / "ca-probe-scenario.js", OUT / "scripts" / "ca-probe-scenario.js")
        info = (OUT / f"{MOD_ID}.modinfo").read_text(encoding="utf-8")
        group = ('\t\t<ActionGroup id="ca-probe-scenarioscript" scope="game" criteria="always">\n\t\t\t<Actions>\n'
                 '\t\t\t\t<ScenarioScripts>\n\t\t\t\t\t<Item>scripts/ca-probe-scenario.js</Item>\n\t\t\t\t</ScenarioScripts>\n'
                 '\t\t\t\t<UIScripts>\n\t\t\t\t\t<Item>scripts/ca-probe-scenario.js</Item>\n\t\t\t\t</UIScripts>\n'
                 '\t\t\t</Actions>\n\t\t</ActionGroup>\n')
        if info.count("\t</ActionGroups>") != 1:
            raise SystemExit("--probe scenarioscript: the modinfo has no single </ActionGroups>")
        (OUT / f"{MOD_ID}.modinfo").write_text(info.replace("\t</ActionGroups>", group + "\t</ActionGroups>"), encoding="utf-8")

    # Rule 2n works on each world's final unlock table (the base game, the DLC, the content of the other ages and the
    # rules above): a first load of the built world gives it, and the rule's rows and copies are added to its files.
    mastery_off = "mastery" in disabled_rules(args)
    for b in builds:
        b.mastery = []
        if args.control:
            continue
        gate_of = {n: gate for gate, ns in b.dlc_nodes.items() for n in ns}
        loaded = validate(game, b.world)
        lines, new_defs, b.mastery, per_gate = mastery_split_rule(loaded, b.w, mastery_off, gate_of)
        # Rule 2p on the same unlock table: the victory point rows of the trees (rule 2n leaves them: grants).
        ws_lines, ws_defs, b.world_rows = world_system_rule(loaded, b.w, "worldsys" in disabled_rules(args), node_ages, gate_of)
        lines, new_defs = lines + ws_lines, new_defs + ws_defs + future_ids_of_0110(loaded, getattr(b, "future_points", []))
        # Rule 2n for the nodes of copied DLC trees: in a group that loads only with the DLC (modinfo_xml), so that a
        # game without it has no copy that names the DLC's nodes.
        for gate, (gate_lines, gate_defs) in per_gate.items():
            gate_sql = "\n".join(gate_lines) + "\n"
            check_rule_proofs(gate_sql, b.w)
            check_xrefs(game, gate_defs, b.w)
            stem = f"data/{b.w}/continuous-ages-mastery-{dlc_gate_id(gate)}"
            root = ET.Element("{GameEffects}GameEffects")
            root.extend(gate_defs)
            write_xml(root, OUT / f"{stem}.xml")
            (OUT / f"{stem}.sql").write_text(gate_sql, encoding="utf-8")
            b.mastery_dlc_items[gate] = [f"{stem}.xml", f"{stem}.sql"]
        sql = "\n".join(lines) + "\n"
        check_rule_proofs(sql, b.w)
        rules_file = OUT / "data" / b.w / "continuous-ages-rules.sql"
        rules_file.write_text(rules_file.read_text(encoding="utf-8") + sql, encoding="utf-8")
        if new_defs:
            b.defs = b.defs + new_defs
            check_xrefs(game, b.defs, b.w)
            write_xml(b.effects_xml(b.defs), OUT / "data" / b.w / "continuous-ages-effects.xml")
    if any(b.mastery_dlc_items for b in builds):  # the modinfo names the DLC groups of rule 2n
        (OUT / f"{MOD_ID}.modinfo").write_text(modinfo_xml(builds, args.checks, args.fast_test, game), encoding="utf-8")
    print("unlock rows below their node's highest depth (rule 2n): " + "; ".join(
        f"{b.w} {dict(Counter(e['kind'] if e['high'] or e['kind'] in ('once', 'text', 'carried') else 'not kept (negative control)' for e in b.mastery))}"
        for b in builds))
    print("effects of a world system, only in their own world age (rule 2p): " + "; ".join(
        f"{b.w} victory point rows {sum(1 for e in b.world_rows if e['copy'])} of {len(b.world_rows)}"
        f" (by node age {dict(Counter(SHORT[e['age']] for e in b.world_rows if e['age']))}), treasure-fleet effects "
        f"{len(b.world_system)}" for b in builds if not args.control))
    if not args.control:  # the modinfo names the file: it is written also when it has no row (the negative control)
        icons_text, aliases, copies = mastery_icons_xml(game, builds)
        (OUT / MASTERY_ICONS).parent.mkdir(parents=True, exist_ok=True)
        (OUT / MASTERY_ICONS).write_text(icons_text, encoding="utf-8")
        print(f"icon aliases for the copies that unlock rows name (rule 2n): {aliases} of {copies} copies (the others have no icon of their own)")
    if args.checks:
        checks_js = OUT / "ui" / "ca-checks.js"
        ms_marker = "const CA_MASTERY_SPLIT = {}; // CA_MASTERY_SPLIT (filled by build_mod.py)"
        text = checks_js.read_text(encoding="utf-8")
        if ms_marker not in text:
            raise SystemExit("ca-checks.js: the CA_MASTERY_SPLIT line is missing")
        checks_js.write_text(text.replace(ms_marker, "const CA_MASTERY_SPLIT = " + json.dumps({b.world: b.mastery for b in builds}) + ";"),
                             encoding="utf-8")

    # Validate each world age: base modules + DLC + the mod, in load order.
    summary = []
    sets = dlc_sets(game)
    for b in builds:
        baseline_fk = fk_set(c.simulate(game, b.world, include_dlc=True))
        check = validate(game, b.world)
        new_fk = sorted(fk_set(check) - baseline_fk)
        for _ in range(8):
            if not new_fk or not prune_dangling(b, [(t, p, v) for t, p, v in new_fk]):
                break
            check = validate(game, b.world)
            new_fk = sorted(fk_set(check) - baseline_fk)
        if not args.control and not mastery_off:
            check_mastery_rows(check, b.w, b.mastery, {(e["node"], e["copy"]): e["modifier"] for e in b.world_rows if e["copy"]})
        # Rule 2p's check (victory point rows and treasure copies). A control build (--control: the base game) has no
        # copies. The negative control (--disable-rule worldsys) must build: its problems are printed, not fatal.
        ws_problems = [] if args.control else check_world_system_rows(check, b.world, b.world_rows, dlc_sims, treasure_units)
        if ws_problems and "worldsys" in disabled_rules(args):
            print(f"rule 2p check, world {b.w}, negative control (expected): {len(ws_problems)} problems, for example {ws_problems[:3]}")
        elif ws_problems:
            raise SystemExit(f"world {b.w}, rule 2p: effects of a world system that count outside their own world age: {ws_problems}")
        # Rule 5j: each Syncretism node that the rule re-targets grants only its gated copy in the built world (an UPDATE
        # that matches no row would leave the base grant: the Antiquity node in a later world, up to 0.10.0).
        if not args.control:
            bad = []
            for node, mid, m, age in syncretism_modifiers(game):
                if age == "AGE_ANTIQUITY" and (b.world == age or "aqsync" in disabled_rules(args)):
                    continue
                q = "SELECT COUNT(*) FROM ProgressionTreeNodeUnlocks WHERE ProgressionTreeNodeType = ? AND TargetType = ?"
                if check.db.execute(q, (node, mid)).fetchone()[0] or not check.db.execute(q, (node, m.get("id"))).fetchone()[0]:
                    bad.append(node)
            if bad:
                raise SystemExit(f"world {b.w}, rule 5j: Syncretism nodes that still grant the base modifier, or lack the gated copy: {bad}")
        # Rule 2r's rows are all in the built world, and no reference points at a content type the world lacks. A
        # negative control must build: its problems are printed. worlddelete takes the restored types away, and other
        # rules can too (dlccopy: the DLC types that AiFavoredItems names; set 20261219-111256, live2). Not on a
        # control build. A release build (--package) refuses --disable-rule, so it always stops here.
        if not args.control:
            off = "worlddelete" in disabled_rules(args)
            missing_rows = [] if off else check_restored_types(check, b.world, b.deleted_types)
            if missing_rows:
                raise SystemExit(f"world {b.w}, rule 2r: restored rows missing in the built world: {missing_rows[:5]}")
            named = named_absent_types(game, check, b.world, dlc_sims)
            if named and disabled_rules(args):
                print(f"named-type check, world {b.w}, negative control {sorted(disabled_rules(args))} (printed): {named}")
            elif named:
                raise SystemExit(f"world {b.w}: content types that this world lacks but still names (a rule like 2r is "
                                 f"missing): {named}")
        trees = check.db.execute("SELECT ProgressionTree, COUNT(*) FROM ProgressionTreeNodes WHERE ProgressionTree "
                                 "IN ('TREE_TECHS_AQ','TREE_CIVICS_AQ_MAIN') GROUP BY ProgressionTree").fetchall()
        unclassified = sorted({t for _, t, k, _ in b.log["systems"] if k == "unclassified"})
        b.result = {"issues": len(check.issues), "new_fk": len(new_fk), "trees": trees, "unclassified": unclassified,
                    "issue_samples": [f"{i.kind}: {c.rel(Path(i.file))} {i.table}: {i.detail}" for i in check.issues[:10]],
                    "fk_samples": [f"{t} -> {p}: {dict(v)}" for t, p, v in new_fk[:10]]}
        dlc_files = len(b.all_items()) - len(b.items)
        dlc_text = sum(len(v) for v in b.dlc_text_items.values())
        summary.append(f"  world {b.w}: files {len(b.items)} + DLC {dlc_files} ({len(set(b.dlc_items) | set(b.dlc_text_items))} DLC groups), "
                       f"text {len(b.text_items)} + DLC {dlc_text}; validation: {len(check.issues)} load issues, "
                       f"{len(new_fk)} new foreign-key violations; joined trees {trees}; unclassified tables: {unclassified or 'none'}")
    # A player who owns only some DLC: after the loop, so that the check sees the mod files as pruned above. A test build
    # for a game (--no-dlc-checks: live.py install, iterate.py) leaves out this check and the three that follow; each
    # took up to 16 processes at every new test build, next to the games of the other workers (2026-12-16).
    if args.no_dlc_checks:
        sets = []
        for b in builds:
            b.result.update({"dlc_skipped": True, "dlc_sets": 0, "dlc_control": 0, "dlc_problems": [], "depth_problems": [],
                             "depth_diffs": [], "dlc_scope": (0, 0), "dlc_own_rows": 0, "dlc_drops": 0, "dlc_copy_problems": []})
        summary.append("  DLC-set, DLC-copy and node-depth checks: left out (--no-dlc-checks, a test build; --package and "
                       "verify.py's offline build run them)")
    dlc_results = check_dlc_sets(game, [b.world for b in builds], sets) if sets else {}
    for b in builds:
        if b.world not in dlc_results:
            continue
        dlc_control, dlc_problems = dlc_results[b.world]
        if not dlc_control:
            dlc_problems.insert(0, "control: no mod file loaded with no DLC (the check saw no mod)")
        b.result.update({"dlc_sets": len(sets), "dlc_control": dlc_control, "dlc_problems": dlc_problems})
        summary.append(f"  world {b.w}: DLC sets (no DLC, all DLC, each DLC alone, linked pairs): {len(dlc_problems)} problems in "
                       f"{len(sets)} sets; {dlc_control} mod files load with no DLC")
        summary += [f"    DLC set problem: {p}" for p in dlc_problems[:10]]
    # No node may lose depths at a world load, in any DLC set (the depths come from check_dlc_sets' loads). A control
    # build (--control: the base game) is not checked.
    depth_compared, depth_problems, depth_diffs = (0, [], []) if args.control or not sets else \
        check_node_depths([b.world for b in builds], sets)
    for b in builds:
        if not sets:
            continue
        b.result["depth_problems"] = [p for w, p in depth_problems if w == b.world]
        b.result["depth_diffs"] = [d for d in depth_diffs if d.endswith(f"in {NAME[b.world]}")]
    if not args.control and sets and not depth_compared:
        builds[-1].result["depth_problems"].insert(0, "control: no node compared between worlds (the check saw nothing)")
    if sets:
        summary.append(f"  node max depths between worlds, {len(sets)} DLC sets: {depth_compared} compared, "
                       f"{len(depth_problems)} lower in a later world, {len(depth_diffs)} different")
        summary += [f"    node depth problem: {p}" for _, p in depth_problems[:10]]
    # The DLC copies (dlc_gate): each DLC set loads exactly its gates, and a DLC alone keeps all of its copied rows. A
    # control build (--control) has no copies in its modinfo.
    scope = {} if args.control or not sets else check_dlc_scope(builds, sets)
    own_rows = {} if args.control or not sets else check_dlc_own_rows(builds, sets)
    for b in builds:
        if not sets:
            continue
        n_on, n_off, scope_problems = scope.get(b.world, (0, 0, []))
        n_rows, n_drops, own_problems = own_rows.get(b.world, (0, 0, []))
        b.result.update({"dlc_scope": (n_on, n_off), "dlc_own_rows": n_rows, "dlc_drops": n_drops,
                         "dlc_copy_problems": scope_problems + own_problems})
        summary.append(f"  world {b.w}: DLC copies: {len(scope_problems)} gate problems (group states on {n_on}, off {n_off}), "
                       f"{len(own_problems)} own-row problems ({n_rows} rows of a DLC alone, {n_drops} keys left out of "
                       "the copies)")
        summary += [f"    DLC copy problem: {p}" for p in (scope_problems + own_problems)[:10]]
    write_report(builds)
    print(f"Built {OUT}")
    print("\n".join(summary))
    print("catch-up nodes per world: " + "; ".join(f"{b.w} {b.catchup_nodes}" for b in builds if b.catchup_nodes))
    if args.package:
        bad = [b.w for b in builds if b.result["issues"] or b.result["new_fk"] or b.result["dlc_problems"]
               or b.result["dlc_copy_problems"] or b.result["depth_problems"]]
        if bad:
            raise SystemExit(f"Not packaged: validation, DLC-set, DLC-copy or node-depth problems in world {', '.join(bad)} "
                             f"(see {BUILD_REPORT})")
        print(f"Packaged {package(game)}")
    if cache == "save":
        sys.stdout = tee.stream
        cache_save(key, "".join(tee.parts))
    if args.install:
        install()


def install() -> None:
    for old in [MOD_ID] + OLD_MOD_IDS:
        if (MODS_DIR / old).exists():
            shutil.rmtree(MODS_DIR / old)
    shutil.copytree(OUT, MODS_DIR / MOD_ID)
    # The local copy has the same mod id as the Workshop copy; the name tells them apart in the
    # Mods screen. Only the installed copy changes, so the release zip keeps the plain name.
    modinfo = MODS_DIR / MOD_ID / f"{MOD_ID}.modinfo"
    modinfo.write_text(modinfo.read_text(encoding="utf-8").replace(
        f"<Name>{MOD_NAME}", f"<Name>{MOD_NAME} - DEV", 1), encoding="utf-8")
    print(f"Installed to {MODS_DIR / MOD_ID}")


# -- Build cache (test builds only) ---------------------------------------------------------------------------
# A test build (--checks) takes about 2 minutes alone and up to 3.4 next to 5 other games. The regression set of
# 2026-11-25 made 29 of them (each item, each save load, each build change of the live list) of only 6 kinds. The
# cache keeps a build under a key of all its inputs: generator/*.py, ui/ and checks/ (cache_key), the build
# options and the game (folder, executable version, Steam build, DLC folders). A build with the same key is copied
# from the cache (seconds) and prints the same output. Release builds (--package) never use it; CIV7_BUILD_CACHE=0
# turns it off. Two processes that need the same new build: the first builds, the other waits for it.
CACHE_DIR = REPO / "build" / "build-cache"
CACHE_KEEP = 16  # builds (about 10 MB each); the least recently used go first
CACHE_WAIT = 900  # seconds to wait for the same build in another process (then build without the cache)
CACHE_STALE = 1800  # a lock older than this is from a process that was closed


class _Tee:
    """Writes to the stream and keeps a copy (the build output that a cache hit prints again)."""

    def __init__(self, stream):
        self.stream, self.parts = stream, []

    def write(self, s: str) -> int:
        self.parts.append(s)
        return self.stream.write(s)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def cache_key(args, game: Path) -> str | None:
    if args.package or not args.checks or os.environ.get("CIV7_BUILD_CACHE") == "0":
        return None
    here = Path(__file__).resolve().parent
    h = hashlib.sha256()
    # The build's inputs in generator/: the Python modules (this file imports build_test1, civ7data and
    # classification; all of them, to be safe) and the ui/ and checks/ files it copies. Not scenarios/, autoplay/
    # or tools/: a new scenario file needs no new build.
    files = sorted(here.glob("*.py")) + sorted(p for d in ("ui", "checks") for p in (here / d).rglob("*")
                                               if p.is_file() and "__pycache__" not in p.parts)
    for p in files:
        h.update(p.relative_to(here).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    opts = {"fast_test": args.fast_test, "age_points": args.age_points, "probe": args.probe, "control": args.control,
            "disable_rule": sorted(args.disable_rule or []), "game": str(game.resolve()), "version": game_version(game),
            **({"no_dlc_checks": True} if args.no_dlc_checks else {})}  # keys of earlier builds stay the same
    h.update(json.dumps(opts, sort_keys=True).encode())
    return h.hexdigest()[:24]


def cache_claim(key: str) -> str:
    """'hit' (the build is in the cache), 'save' (this process builds it and saves it), or 'off' (another process
    still builds it after CACHE_WAIT: build without the cache)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    lock, deadline, said = CACHE_DIR / f"{key}.lock", time.time() + CACHE_WAIT, False
    while True:
        if (CACHE_DIR / key / "output.txt").exists():
            return "hit"
        try:
            lock.mkdir()
            atexit.register(shutil.rmtree, lock, True)  # also after an error (SystemExit)
            return "save"
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > CACHE_STALE:
                    shutil.rmtree(lock, ignore_errors=True)
                    continue
            except OSError:
                continue
        if time.time() > deadline:
            print(f"build cache: build {key} still runs in another process after {CACHE_WAIT} s; building without the cache")
            return "off"
        if not said:
            print(f"build cache: the same build ({key}) runs in another process; waiting for it")
            said = True
        time.sleep(2)


def cache_restore(key: str) -> None:
    src = CACHE_DIR / key
    for child in OUT.iterdir():
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    shutil.copytree(src / MOD_ID, OUT, dirs_exist_ok=True)
    shutil.copyfile(src / "build-report.md", BUILD_REPORT)
    os.utime(src)  # recently used
    built = datetime.fromtimestamp((src / "output.txt").stat().st_mtime)
    print(f"build cache: copied build {key} of {built:%Y-%m-%d %H:%M} ({src}; same generator files, options and game; "
          "CIV7_BUILD_CACHE=0 builds again)")
    text = (src / "output.txt").read_text(encoding="utf-8")
    print(text.replace("<BUILD_REPORT>", str(BUILD_REPORT)).replace("<OUT>", str(OUT)), end="")


def cache_save(key: str, text: str) -> None:
    tmp = CACHE_DIR / f"{key}.tmp{os.getpid()}"
    try:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(OUT, tmp / MOD_ID)
        shutil.copyfile(BUILD_REPORT, tmp / "build-report.md")
        (tmp / "output.txt").write_text(text.replace(str(BUILD_REPORT), "<BUILD_REPORT>").replace(str(OUT), "<OUT>"),
                                        encoding="utf-8")
        os.replace(tmp, CACHE_DIR / key)
    except OSError as e:  # the build itself is good: only the cache copy failed
        print(f"build cache: not saved ({e})")
        shutil.rmtree(tmp, ignore_errors=True)
        return
    kept = sorted((d for d in CACHE_DIR.iterdir() if d.is_dir() and re.fullmatch(r"[0-9a-f]{24}", d.name)),
                  key=lambda d: d.stat().st_mtime, reverse=True)
    for old in kept[CACHE_KEEP:]:
        shutil.rmtree(old, ignore_errors=True)


def game_version(game: Path) -> dict:
    """The installed game's version: the executable's product version (Windows), the Steam build id,
    and the DLC folders the build saw."""
    info = {"product_version": None, "steam_build": None,
            "dlc": sorted(d.name for d in (game / "DLC").iterdir() if d.is_dir()) if (game / "DLC").exists() else []}
    exe = game / "Base" / "Binaries" / "Win64" / "Civ7_Win64_DX12_FinalRelease.exe"
    if os.name == "nt" and exe.exists():
        import ctypes
        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(str(exe), None)
        if size:
            buf = ctypes.create_string_buffer(size)
            ver.GetFileVersionInfoW(str(exe), 0, size, buf)
            ptr, n = ctypes.c_void_p(), ctypes.c_uint()
            if ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(n)):
                ms, ls = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint32))[2:4]  # VS_FIXEDFILEINFO file version
                info["product_version"] = f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    manifest = game.parent.parent / "appmanifest_1295660.acf"
    if manifest.exists():
        found = re.search(r'"buildid"\s+"(\d+)"', manifest.read_text(encoding="utf-8", errors="replace"))
        info["steam_build"] = found.group(1) if found else None
    return info


def package(game: Path) -> Path:
    """Writes build-info.json into the mod and zips the mod folder to build/dist (the folder a player
    puts in the Mods folder, and the folder to upload to the Steam Workshop)."""
    repo = Path(__file__).resolve().parent.parent
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout.strip()
    version = game_version(game)
    info = {"mod": MOD_ID, "mod_version": MOD_VERSION, "game": version,
            "git_commit": git("rev-parse", "--short", "HEAD") or None,
            "git_dirty": bool(git("status", "--porcelain", "generator")),
            "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    (OUT / "build-info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    dist = OUT.parent / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    zip_path = dist / f"{MOD_ID}-{MOD_VERSION}-civ7-{version['product_version'] or 'unknown'}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        # The zip holds the whole mod folder, as the Workshop uploader does; so the build report is not in it.
        for f in sorted(OUT.rglob("*")):
            if f.is_file():
                z.write(f, Path(MOD_ID) / f.relative_to(OUT))
    if info["git_dirty"]:
        print("Warning: the generator has uncommitted changes (build-info.json: git_dirty)")
    return zip_path


def write_report(builds) -> None:
    out = [f"# {MOD_NAME}: build report", ""]
    for b in builds:
        r = b.result
        out += [f"## World age {NAME[b.world]}", "",
                f"- Content files from other ages: {len(b.items)} of the base game, {len(b.all_items()) - len(b.items)} of DLC "
                f"(each loaded only with its DLC: {', '.join(dlc_gate_id(g) for g in b.dlc_items) or 'none'}); "
                f"text files: {len(b.text_items)} + {sum(len(v) for v in b.dlc_text_items.values())} of DLC",
                f"- Validation: {r['issues']} load issues, {r['new_fk']} new foreign-key violations",
                *(["- NOT CHECKED in this test build (--no-dlc-checks): DLC sets, DLC copies, node max depths. The release "
                   "build (--package) and verify.py's offline build check them."] if r.get("dlc_skipped") else []),
                f"- DLC sets (no DLC, all DLC, each DLC alone, linked pairs): {len(r['dlc_problems'])} problems in {r['dlc_sets']} sets; "
                f"{r['dlc_control']} mod files load with no DLC",
                *[f"  - {p}" for p in r["dlc_problems"][:20]],
                f"- DLC copies (each DLC set loads exactly its gates; a DLC alone keeps its copied rows): "
                f"{len(r['dlc_copy_problems'])} problems; group states seen on {r['dlc_scope'][0]}, off {r['dlc_scope'][1]}; "
                f"{r['dlc_own_rows']} rows of a DLC alone compared; {r['dlc_drops']} keys left out of the copies checked",
                *[f"  - {p}" for p in r["dlc_copy_problems"][:40]],
                f"- Node max depths, lower here than in an earlier world (check_node_depths, every DLC set): "
                f"{len(r['depth_problems'])}; different from an earlier world: {len(r['depth_diffs'])}",
                *[f"  - {p}" for p in r["depth_problems"][:40]],
                *[f"  - different: {p}" for p in r["depth_diffs"][:40]],
                f"- Joined trees: {r['trees']}",
                f"- Unclassified tables (not loaded; review): {', '.join(r['unclassified']) or 'none'}"]
        for system in ("tech", "civic"):
            for age, i in b.info[system].items():
                if age in GATES:
                    out.append(f"- {NAME[age]} {system} gate: cost {i['gate_cost']}; needs {', '.join(i['leaves'])}; "
                               f"opens {', '.join(i['roots'])}")
        out.append(f"- Removed repeatable nodes: techs {b.info['tech']['removed_repeatable']}, civics {b.info['civic']['removed_repeatable']}")
        out += [f"- Baseline {NAME[a]}: {t}" for a, t in b.info["baseline"]]
        out += [f"- {NAME[a]} civ content: {len(v['trees'])} civic trees without a prereq gate (shown by rules 5e, 5i); "
                f"items without unlock: {', '.join(v['items']['KIND_UNIT'] + v['items']['KIND_CONSTRUCTIBLE']) or 'none'}"
                for a, v in b.civ_content.items()]
        blocked = [p for p, i in b.project_groups.items() if i["final"] and b.world not in i["ages"]]
        out.append(f"- Final projects of another world age (rule 2k; blocked here): {', '.join(blocked) or 'none'}")
        out.append(f"- Achievement projects (rule 2l; any world, once per game): "
                   f"{', '.join(p for p, i in b.project_groups.items() if not i['final']) or 'none'}")
        out.append(f"- Religious units of another world age (rule 2m; not trained, bought or kept here): "
                   f"{', '.join(u for u, ages in b.religious_units.items() if b.world not in ages) or 'none'}")
        out += [f"- Reads done = completed or tag (rule 2l): {sid} -> {copy} ({', '.join(ps)}; used by {', '.join(legacy)})"
                for sid, copy, ps, legacy in b.legacy_rewrites]
        for e in b.kept_resources:
            src = NAME[b.text_preferred[e["tooltip"]]] if e["tooltip"] in b.text_preferred else "first age that has it, or this world"
            out.append(f"- Kept resource (rule 2j) {e['resource']}: last valid age {NAME[e['last']]}, effects "
                       f"{', '.join(m.get('id') for m in e['effects']) or 'none'}; tooltip {e['tooltip']} from {src}")
        kept = [e for e in b.mastery if e["high"]]
        out.append(f"- Modifier unlocks below their node's highest depth, kept across a transition by a hidden copy at the next depth "
                   f"(rule 2n): {len(kept)} on {len({e['node'] for e in kept})} nodes: "
                   + (", ".join(f"{e['node'].removeprefix('NODE_')} {e['modifier']} ({e['kind']})" for e in kept) or "none"))
        out.append("- The same, left as they are (rule 2n): " + (", ".join(
            f"{e['node'].removeprefix('NODE_')} {e['modifier']} ({e['kind'] if e['kind'] in ('once', 'text', 'carried') else 'not kept: negative control'})"
            for e in b.mastery if not e["high"]) or "none"))
        out += [f"- Issue: {s}" for s in r["issue_samples"]] + [f"- Broken reference: {s}" for s in r["fk_samples"]]
        for key, title in [("trait_rows", "Trait-modifier rows left out"), ("dropped_rows", "Rows whose key exists (kept the world's)"),
                           ("system_types", "System types left with their age"), ("dangling", "Rows pointing to content not loaded"),
                           ("stripped", "Balance changes removed (Update/Delete/Replace)"),
                           ("dlc_deletes", "DLC changes to copied content of another age kept (rows deleted)"),
                           ("dlc_left_out", "DLC files of other ages not copied")]:
            if b.counters[key]:
                total = sum(b.counters[key].values())
                out += ["", f"### {title} ({total})", ""] + [f"- {k}: {n}" for k, n in b.counters[key].most_common(25)]
        sys_rows = Counter()
        for f, t, k, n in b.log["systems"]:
            sys_rows[t] += n
        out += ["", f"### System tables left with their age ({sum(sys_rows.values())} rows)", "",
                ", ".join(f"{t} {n}" for t, n in sorted(sys_rows.items())), ""]
        if b.log["errors"]:
            out += ["### Errors", ""] + [f"- {f} {t}: {e}" for f, t, e in b.log["errors"][:30]] + [""]
    # Next to the mod folder, not in it: the Workshop uploader publishes every file in the mod folder
    # (the 0.3.0 Workshop item has the report of its build).
    BUILD_REPORT.write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
