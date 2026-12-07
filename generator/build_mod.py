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
MOD_VERSION = "0.8.0"  # the release version (docs/releasing.md); the zip name and build-info.json use it
OLD_MOD_IDS = ["continuous-ages-test1"]
MOD_NAME = "Continuous Ages"
# Plain text in the modinfo, not text keys: the Steam Workshop uploader shows the modinfo's Name and
# Description as written (the game's Mods screen accepts both). No Steam markup: the Mods screen
# shows the same text.
MOD_DESCRIPTION = """One continuous game. Each civilization moves through the ages at its own pace, and nothing resets at an age transition. A strong civilization can keep its lead and snowball.

HOW IT WORKS
- Your own age: one joined tech tree with two Breakthrough techs. Research the Exploration Breakthrough and the Modern Breakthrough to enter the next age, when you are ready. A small banner shows "Your age / World age" (move or hide it in Options, Interface).
- Civics have their own Breakthroughs: the joined civic tree has an Exploration and a Modern Breakthrough too. Research them with culture to open the next age's civics, also before your tech Breakthrough. Culture always has a use.
- The world still moves on: the world age changes at the normal time. Crises, legacy paths, treasure fleets and victories start with the world age, as in the base game. Religion too: missionaries are trained only in the Exploration world, with no Breakthrough needed. One exception: a civilization that can cross the ocean can reach the Distant Lands (land, settle, meet their civilizations) before the world does.
- No reset: cities stay cities, armies keep all their units, gold is not capped, old resources stay, and your techs, civics, policies and buildings stay.
- Content waits for your age: later-age techs, units, buildings, unique items and civ abilities need that age's Breakthrough tech. Later-age civics need the civic Breakthrough. This stays true after the world moves on.
- Units upgrade across ages, for example Phalanx to Swordsman and Pikeman to Line Infantry.

CATCH-UP RESEARCH (OPTIONAL)
Set it in the game setup: Advanced Options, Game Options, Catch-up Research (below Age Transition Impact). Choose before the game starts; you cannot change it later.
- Off (default): no catch-up, full snowballing.
- +50%: after each world age transition, the techs and civics of earlier ages, and the Breakthrough into the new world age, cost two thirds.
- +100%: they cost half.
Only a civ that still needs those techs and civics gains from it, so it helps civs that are behind the world to catch up. AI civs get it too.

RECOMMENDED SETTINGS
- Age Transition Impact: Continuity.
- Start age: Antiquity.
- AI civ selection at age transition: Mirroring (default), or Current Civilization Persistence.

NEW IN 0.8.0
- The Distant Lands in the Antiquity age: your ships reach them from your Exploration Breakthrough, and you meet the civilizations there. Your land units can land and settle there once they can cross deep ocean (Shipbuilding mastered, or the Modern Breakthrough). Up to 0.7.0, units crossed the ocean but could not go ashore.
- AI civilizations use the Exploration age's own rules for the Distant Lands, also in the Antiquity age. In the tests they settled there in the Antiquity age only in games with fast research; so they'll seek to expand across the oceans given enough time and research.
- Treasure fleets, the Exploration legacy paths and victories still start with the world's Exploration age. All settlements founded in the Distant Lands earlier are kept at the age transition.
- Tonga's Tehina can go ashore in the Distant Lands too, as it crosses deep ocean before any Breakthrough.
- Games saved with 0.7.0 continue with 0.8.0. The change comes when the game loads.
- Built and tested for Civilization VII 1.5.1.41 (the same game version as 0.7.0).
- Known problem, also in earlier versions: when your civilization changes at an age transition, a unique unit of the old civilization that is packed in a commander (for example a Medjay) is lost. Unpack such units before the transition.

STATUS
Playable, in testing. Full AI games play through all three ages at all four game speeds in automated tests. Human play through has had less testing. Please report problems.

COMPATIBILITY
- Version {mod_version}, built for Civilization VII {game_version}, with the base game and DLC civilizations.
- Affects saved games: enable it before you start a new game. You can update the mod during a game from version 0.2.1.
- Replaces the game's age transition script. Other mods that change that script will conflict.
- Single player. Multiplayer is not tested.

Documentation, source and known limits: https://github.com/smithc/civ7-continuous-ages"""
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
        self.legacy_rewrites: list[tuple] = []  # rule 2l: triumph requirement sets that read the tags
        self.distant_ai_rows: list[str] = []  # rule 6d (distant_ai_rows), set by main() for the Antiquity world

    # -- content ---------------------------------------------------------------
    def copy_content(self, groups):
        for age, mod, grp in groups:
            for tag, paths in grp.actions:
                if tag != "UpdateDatabase":
                    continue
                for item in paths:
                    if excluded(mod.id, item):
                        self.log["skipped"].append((f"{mod.id}:{grp.id}", item))
                        continue
                    rel_item = f"data/{self.w}/{mod.id}/{item}"
                    self.copy_file(mod.folder / item, OUT / rel_item)
                    self.items.append(rel_item)

    def copy_file(self, src: Path, dest: Path):
        name = c.rel(src)
        sim = self.sim
        if src.suffix.lower() == ".sql":
            sim.apply_file(src)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            return
        root = ET.parse(src).getroot()
        changed = False
        if c.strip_ns(root.tag) == "GameEffects":
            for el in list(root):
                store = sim.modifiers if c.strip_ns(el.tag) == "Modifier" else sim.requirement_sets
                if el.get("id") in store:
                    root.remove(el)
                    changed = True
                    self.counters["dropped_effects"][name] += 1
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
                        else:
                            self.log["errors"].append((name, tname, issue.detail))
                if len(tbl_el) == 0:
                    root.remove(tbl_el)
        if changed:
            write_xml(root, dest)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)

    def copy_text(self, groups, mods):
        tags = set()
        for mod, grp in c.applicable_groups(mods, self.world):
            for tag, paths in grp.actions:
                if tag == "UpdateText":
                    for item in paths:
                        f = mod.folder / item
                        if "en_us" in item and f.exists():
                            tags |= {el.get("Tag") for el in ET.parse(f).iter() if el.get("Tag")}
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
        for age, mod, grp in groups:
            for tag, paths in grp.actions:
                if tag != "UpdateText":
                    continue
                for item in paths:
                    if "en_us" not in item or item.rsplit("/", 1)[-1] in TEXT_EXCLUDE:
                        continue
                    root = ET.parse(mod.folder / item).getroot()
                    for table in list(root):
                        for row in list(table):
                            key = row.get("Tag")
                            if key in tags or self.text_preferred.get(key, age) != age:
                                table.remove(row)
                            elif key:
                                tags.add(key)
                        if len(table) == 0:
                            root.remove(table)
                    rel_item = f"text/{self.w}/{mod.id}/{item}"
                    write_xml(root, OUT / rel_item)
                    self.text_items.append(rel_item)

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
        return lines, info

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
        sync = syncretism_modifiers(self.game)
        lines += ["-- 5j. Syncretism (legacy civ) of a later age also needs that age's Breakthrough tech, and only in that world age."]
        for node, base_id, m in sync:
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
        civs behind the world, and to any civ that skipped an old node."""
        earlier = [a for a in AGES if later(self.world, a)]
        if not earlier:
            return [], {}, {}
        rows = self.sim.db.execute(
            "SELECT n.ProgressionTreeNodeType, t.SystemType FROM ProgressionTreeNodes n JOIN ProgressionTrees t "
            f"ON t.ProgressionTreeType = n.ProgressionTree WHERE t.AgeType IN ({', '.join('?' * len(earlier))}) "
            "ORDER BY t.SystemType, n.ProgressionTree, n.ProgressionTreeNodeType", earlier).fetchall()
        nodes = defaultdict(list)
        for n, system in rows:
            if n not in removed:
                nodes[system].append(n)
        # The Breakthrough into the world age ends the lag, so it counts as the end of the age before.
        nodes["SYSTEM_TECH"] += [GATES[a] for a in GATES if not later(a, self.world)]
        nodes["SYSTEM_CULTURE"] += [CIVIC_GATES[a] for a in GATES if not later(a, self.world)]
        g = "{GameEffects}"
        defs, sql = [], {}
        for value, pct in CATCHUP.items():
            lines = [f"-- Catch-up research ({value}): +{pct}% toward the nodes of earlier ages, for every major player."]
            for system in sorted(nodes):
                for i in range(0, len(nodes[system]), CATCHUP_CHUNK):
                    mid = f"CA_CATCHUP_{pct}_{system[len('SYSTEM_'):]}_{i // CATCHUP_CHUNK}"
                    m = ET.Element(f"{g}Modifier", {"id": mid, "collection": "COLLECTION_MAJOR_PLAYERS",
                                                    "effect": "EFFECT_PLAYER_ADJUST_PROGRESSION_TREE_EFFICIENCY"})
                    ET.SubElement(m, f"{g}Argument", {"name": "SystemType"}).text = system
                    ET.SubElement(m, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = \
                        ",".join(nodes[system][i:i + CATCHUP_CHUNK])
                    ET.SubElement(m, f"{g}Argument", {"name": "Percent"}).text = str(pct)
                    defs.append(m)
                    lines.append(f"INSERT INTO GameModifiers (ModifierId) VALUES ('{mid}');")
            sql[value] = "\n".join(lines) + "\n"
        return defs, sql, {s: len(v) for s, v in nodes.items()}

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


def syncretism_modifiers(game: Path) -> list[tuple[str, str, ET.Element]]:
    """(node, modifier id, copy CA_<id>_<age>) for each later age's Test of Time node that unlocks the
    syncretic choice (EFFECT_PLAYER_GRANT_SYNCRETIC_CHOICE, a legacy civ), with that age's Breakthrough
    tech and that world age as extra owner requirements. One copy per age: the base modifier is shared
    by all ages."""
    g = "{GameEffects}"
    defs = {}
    for f in sorted((game / "Base" / "modules").glob("*/data/*gameeffects*.xml")):
        for el in ET.parse(f).getroot():
            if c.strip_ns(el.tag) == "Modifier" and el.get("effect") == "EFFECT_PLAYER_GRANT_SYNCRETIC_CHOICE":
                defs.setdefault(el.get("id"), el)
    out = []
    for age in GATES:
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
                    r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_PLAYER_HAS_COMPLETED_PROGRESSION_TREE_NODE"})
                    ET.SubElement(r, f"{g}Argument", {"name": "ProgressionTreeNodeType"}).text = GATES[age]
                    ET.SubElement(r, f"{g}Argument", {"name": "MinDepth"}).text = "1"
                    # In its own age only: in a later world the kept tree (rule 5i) applied it again at the
                    # load, with that world's legacy civs, a second legacy civ the base game does not give.
                    r = ET.SubElement(reqs, f"{g}Requirement", {"type": "REQUIREMENT_GAME_AGE_TYPE_MATCH"})
                    ET.SubElement(r, f"{g}Argument", {"name": "AgeType"}).text = age
                    out.append((row.get("ProgressionTreeNodeType"), mid, m))
    if len(out) != len(GATES):
        raise SystemExit(f"Expected one Syncretism node per later age, found {[n for n, _, _ in out]} (game patch?)")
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
        for value, item in b.catchup_items.items():
            cid = f"world-{b.w}-catchup-{CATCHUP[value]}"
            crit += (f'\n\t\t<Criteria id="{cid}">\n\t\t\t<AgeInUse>{b.world}</AgeInUse>\n'
                     f'\t\t\t<ConfigurationValueMatches>\n\t\t\t\t<Group>Game</Group>\n'
                     f'\t\t\t\t<ConfigurationId>{CATCHUP_KEY}</ConfigurationId>\n\t\t\t\t<Value>{value}</Value>\n'
                     f'\t\t\t</ConfigurationValueMatches>\n\t\t</Criteria>')
            groups.append(f"""		<ActionGroup id="ca-{b.w}-catchup-{CATCHUP[value]}" scope="game" criteria="{cid}">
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


def mastery_split_rule(sim, world: str, off: bool) -> tuple[list[str], list[ET.Element], list[dict]]:
    """Rule 2n for one world: SQL lines, the copies' definitions, and one record per row at risk (for the build report,
    the build check and scenarios/mastery_census.js). sim: the world as built so far (base game, DLC and the mod
    without this rule). off: the negative control (--disable-rule mastery): records only."""
    g = "{GameEffects}"
    lines, defs, info, unknown = [], [], [], []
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
        return ["", "-- NEGATIVE CONTROL mastery: a node above an unlock row's depth loses that row's modifier at a world transition."], [], info
    head = ["", "-- 2n. A node above an unlock row's depth keeps that row's modifier across a world transition (the engine",
            "--     attaches again only the unlocks of the node's current depth): a hidden row at the next depth names a",
            "--     copy. For an effect that counts twice when attached twice, the row itself names a copy that stops at",
            "--     the next depth. Grants, text rows and the settlement cap (the engine carries it) are left."]
    return head + lines, defs, info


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
    icons = modifier_icons(game, set(copies.values()))
    rows = [f'\t\t<Row ID="{low}" OtherID="{icons[orig]}"/>' for low, orig in sorted(copies.items()) if orig in icons]
    text = ('<?xml version="1.0" encoding="utf-8"?>\n<!-- Generated by build_mod.py (rule 2n). Do not edit. -->\n<Database>\n\t<IconAliases>\n'
            + "\n".join(rows) + ("\n" if rows else "") + "\t</IconAliases>\n</Database>\n")
    return text, len(rows), len(copies)


def check_mastery_rows(sim, world: str, info: list[dict]) -> None:
    """The build check of rule 2n, on the world as the game loads it: every modifier unlock row below its node's highest
    depth has its hidden row with the copy at the next depth (and, for an additive effect, names the copy that stops), or
    is a row that the rule leaves on purpose (a grant, a text line)."""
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
            if (r["node"], r["modifier"]) not in kept and (r["node"], r["modifier"]) not in left]
    if bad:
        raise SystemExit(f"world {world}, rule 2n: modifier unlock rows that a world transition would drop for a node at a higher "
                         f"depth: {bad}")


# The proof of each rule (docs/testing.md, "Keeping the tests current"): the check or scenario that fails when the rule
# breaks. The build stops when the rules SQL has a rule id ("-- 2i. ...") that is not here, so a new rule names its proof.
RULE_PROOFS = {
    "1": "continuity of techs and civics (STATE, AGEEND, CIVICS: CONTINUITY FAIL); TECHGATE and CIVICGATE",
    "2": "gate_content.js (an Exploration building needs no unlock after the gate); production by native age (report)",
    "2b": "units of a later age at a transition or in its first turn (LEAK FAIL)",
    "2c": "units kept at the reload (RELOADUNITS: DUPLICATE and LOST FAIL)",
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
    "3": "GOV-AGE (a government of another age: FAIL)",
    "4": "test setting",
    "5": "meet_distant.js (meeting flag); deep_ocean_turn.js and ocean_damage.js (ocean travel); BUILD and GATE (reports)",
    "5b": "the free ship before the gate (LEAK FAIL)",
    "5c": "policies by name (POLICIES: CONTINUITY FAIL); tools/savecompat.py (list positions of the ids)",
    "5e": "civ abilities at the reload (GATEMODS: ABILITY LEAK FAIL)",
    "5f": "techs and civics without their gate (FAIL)",
    "5i": "a Test of Time tree shown early (CIVICGATE FAIL); civic continuity (Persistence suites)",
    "5j": "legacy-civ items before the Breakthrough tech (LEAK FAIL)",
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


# Negative controls (build_mod.py --disable-rule NAME, test builds only): a build without a rule, to show that
# the rule's test fails without it (docs/testing.md, "A new check must fail once").
DISABLE_RULES = {"2i": "unique units block their base units again", "6b": "no deep-ocean damage in the Antiquity world",
                 "6c": "land units cannot enter deep ocean in the Antiquity world (up to 0.6.0)",
                 "6d": "no landing, settling or meeting in the Distant Lands in the Antiquity world, and no AI Distant Lands rows (up to 0.7.0)",
                 "army": "units packed in a commander come back unpacked, in the capital, after a world transition (up to 0.6.0)",
                 "meet": "no meeting flag at the Exploration Breakthrough", "civic-gate": "the 0.2.1 civic dead end",
                 "oldres": "kept resources of an earlier age have no effects and the first age's text (up to 0.4.0)",
                 "worldproj": "final projects can be built in every world age (up to 0.4.0)",
                 "achieve": "achievement projects have no once-per-game record and their triumphs read 'completed in this world' (up to 0.4.0)",
                 "religion": "religious units can be trained and are kept in every world age (up to 0.4.0)",
                 "mastery": "a node above an unlock row's depth loses that row's modifier at a world transition (up to 0.5.1)"}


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


def _dlc_set_problems(task: tuple) -> list[str]:
    """One DLC set of check_dlc_sets (top level, so that a worker process can run it)."""
    game, world, modinfo, label, dlc_paths = task
    base = c.load_base_modules(game, include_dlc=False)
    mods = base + c.order_by_dependencies([c.parse_modinfo(p) for p in dlc_paths], {m.id for m in base})
    config = {f"Game/{CATCHUP_KEY}": "CA_CATCHUP_100"}

    def load(ms):
        sim = c.Simulator(game)
        for path in c.database_items(c.applicable_groups(ms, world, config)):
            sim.apply_file(path)
        issues = {(i.table, i.kind, i.detail, tuple(sorted((i.values or {}).items()))) for i in sim.issues}
        return issues, fk_set(sim)

    i0, f0 = load(mods)
    i1, f1 = load(mods + [c.parse_modinfo(modinfo)])
    return ([f"{label}: {t} {k}: {d} {dict(v)}" for t, k, d, v in sorted(i1 - i0)]
            + [f"{label}: {t} -> {p}: {dict(v)}" for t, p, v in sorted(f1 - f0)])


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
    base, mod = c.load_base_modules(game, include_dlc=False), c.parse_modinfo(modinfo)
    config = {f"Game/{CATCHUP_KEY}": "CA_CATCHUP_100"}
    out = {}
    for w in worlds:
        control = len(c.database_items([(m, g) for m, g in c.applicable_groups(base + [mod], w, config) if m is mod]))
        out[w] = (control, [p for t, r in zip(tasks, results) if t[1] == w for p in r])
    return out


def prune_dangling(b: WorldBuild, violations) -> int:
    removed = 0
    for item in b.items:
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
    ap.add_argument("--out", type=Path, default=None, metavar="DIR",
                    help="build the mod in DIR/continuous-ages and the build report in DIR (default: build/). Parallel "
                         "games (iterate.py --worker N) each build in their own folder")
    args = ap.parse_args()
    game = _GAME_DIR = args.game_dir
    if args.package and (args.checks or args.fast_test is not None or args.age_points or args.probe or args.disable_rule or args.control):
        ap.error("--package makes a release build: leave out --checks, --fast-test, --age-points, --probe, --disable-rule and --control")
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
    religion = religious_units(dlc_sims)
    print("religious units, only in their world age (rule 2m): " + ", ".join(
        f"{u[5:]} ({'/'.join(NAME[a] for a in AGES if a in ages)})" for u, ages in religion.items()))
    for b in builds:
        b.kept_resources = kept[b.world]
        b.project_groups = projects
        b.religious_units = religion
        b.starters = starters
        b.civ_content = civ_content
        b.replace_gaps = gaps
        b.policy_unlocks = pol_unlocks
        b.civ_abilities = (abil_defs, abil_sql)
        b.cross_upgrades = upgrades
        world = b.world
        groups = other_age_groups(base_mods, world)
        b.copy_content(groups)
        b.copy_text(groups, all_mods)
        if b.world == "AGE_ANTIQUITY" and "6d" not in disabled_rules(args):
            b.distant_ai_rows = distant_ai_rows(game)
        sql, defs = b.rules()
        check_rule_proofs(sql, b.w)
        if args.probe:
            probe_defs, probe_sql, probe_units = probe_modifiers(args.probe)
            defs += probe_defs
            sql += f"\n-- PROBE {args.probe} (test build only).\n" + "\n".join(probe_sql) + "\n"
        (OUT / "data" / b.w).mkdir(parents=True, exist_ok=True)
        (OUT / "data" / b.w / "continuous-ages-rules.sql").write_text(sql, encoding="utf-8")
        catchup_defs, catchup_sql, b.catchup_nodes = b.catchup(set(b.info["tech"]["removed_repeatable"])
                                                               | set(b.info["civic"]["removed_repeatable"]))
        defs += catchup_defs
        b.catchup_items = {}
        for value, text in catchup_sql.items():
            b.catchup_items[value] = f"data/{b.w}/continuous-ages-catchup-{CATCHUP[value]}.sql"
            (OUT / b.catchup_items[value]).write_text(text, encoding="utf-8")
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
    (OUT / "scripts" / "age-transition-post-load.js").write_text(script, encoding="utf-8")
    (OUT / "ui").mkdir(parents=True, exist_ok=True)
    for f in ("ca-civ-age.js", "ca-tree-layout.js"):
        shutil.copyfile(Path(__file__).parent / "ui" / f, OUT / "ui" / f)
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

    # Rule 2n works on each world's final unlock table (the base game, the DLC, the content of the other ages and the
    # rules above): a first load of the built world gives it, and the rule's rows and copies are added to its files.
    mastery_off = "mastery" in disabled_rules(args)
    for b in builds:
        b.mastery = []
        if args.control:
            continue
        lines, new_defs, b.mastery = mastery_split_rule(validate(game, b.world), b.w, mastery_off)
        sql = "\n".join(lines) + "\n"
        check_rule_proofs(sql, b.w)
        rules_file = OUT / "data" / b.w / "continuous-ages-rules.sql"
        rules_file.write_text(rules_file.read_text(encoding="utf-8") + sql, encoding="utf-8")
        if new_defs:
            b.defs = b.defs + new_defs
            check_xrefs(game, b.defs, b.w)
            write_xml(b.effects_xml(b.defs), OUT / "data" / b.w / "continuous-ages-effects.xml")
    print("unlock rows below their node's highest depth (rule 2n): " + "; ".join(
        f"{b.w} {dict(Counter(e['kind'] if e['high'] or e['kind'] in ('once', 'text', 'carried') else 'not kept (negative control)' for e in b.mastery))}"
        for b in builds))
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
            check_mastery_rows(check, b.w, b.mastery)
        trees = check.db.execute("SELECT ProgressionTree, COUNT(*) FROM ProgressionTreeNodes WHERE ProgressionTree "
                                 "IN ('TREE_TECHS_AQ','TREE_CIVICS_AQ_MAIN') GROUP BY ProgressionTree").fetchall()
        unclassified = sorted({t for _, t, k, _ in b.log["systems"] if k == "unclassified"})
        b.result = {"issues": len(check.issues), "new_fk": len(new_fk), "trees": trees, "unclassified": unclassified,
                    "issue_samples": [f"{i.kind}: {c.rel(Path(i.file))} {i.table}: {i.detail}" for i in check.issues[:10]],
                    "fk_samples": [f"{t} -> {p}: {dict(v)}" for t, p, v in new_fk[:10]]}
        summary.append(f"  world {b.w}: files {len(b.items)}, text {len(b.text_items)}; validation: {len(check.issues)} load issues, "
                       f"{len(new_fk)} new foreign-key violations; joined trees {trees}; unclassified tables: {unclassified or 'none'}")
    # A player who owns only some DLC: after the loop, so that the check sees the mod files as pruned above.
    dlc_results = check_dlc_sets(game, [b.world for b in builds], sets)
    for b in builds:
        dlc_control, dlc_problems = dlc_results[b.world]
        if not dlc_control:
            dlc_problems.insert(0, "control: no mod file loaded with no DLC (the check saw no mod)")
        b.result.update({"dlc_sets": len(sets), "dlc_control": dlc_control, "dlc_problems": dlc_problems})
        summary.append(f"  world {b.w}: DLC sets (no DLC, all DLC, each DLC alone, linked pairs): {len(dlc_problems)} problems in "
                       f"{len(sets)} sets; {dlc_control} mod files load with no DLC")
        summary += [f"    DLC set problem: {p}" for p in dlc_problems[:10]]
    write_report(builds)
    print(f"Built {OUT}")
    print("\n".join(summary))
    print("catch-up nodes per world: " + "; ".join(f"{b.w} {b.catchup_nodes}" for b in builds if b.catchup_nodes))
    if args.package:
        bad = [b.w for b in builds if b.result["issues"] or b.result["new_fk"] or b.result["dlc_problems"]]
        if bad:
            raise SystemExit(f"Not packaged: validation issues in world {', '.join(bad)} (see {BUILD_REPORT})")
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
            "disable_rule": sorted(args.disable_rule or []), "game": str(game.resolve()), "version": game_version(game)}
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
                f"- Content files from other ages: {len(b.items)}; text files: {len(b.text_items)}",
                f"- Validation: {r['issues']} load issues, {r['new_fk']} new foreign-key violations",
                f"- DLC sets (no DLC, all DLC, each DLC alone, linked pairs): {len(r['dlc_problems'])} problems in {r['dlc_sets']} sets; "
                f"{r['dlc_control']} mod files load with no DLC",
                *[f"  - {p}" for p in r["dlc_problems"][:20]],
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
                           ("stripped", "Balance changes removed (Update/Delete/Replace)")]:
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
