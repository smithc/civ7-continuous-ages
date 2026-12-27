"""Build the "Continuous Ages - Test 1" mod from the installed game files.

Test 1 checks the continuous core in an Antiquity game:
  * all Exploration content is loaded while the global age stays Antiquity,
  * the Exploration techs join the Antiquity tech tree behind one gate,
  * the age does not end.

The Exploration files are copied from the game, with three changes:
  * Update, Delete and Replace operations are removed (they are balance changes
    for the start of Exploration and would change Antiquity content),
  * rows whose key already exists in an Antiquity game are removed,
  * GameEffects entries with an id that already exists are removed.
Every change is listed in build/<mod>/REPORT.md.

Usage: python build_test1.py [--game-dir DIR] [--install] [--fast-test [FACTOR]]

--fast-test multiplies the cost of every tech in the joined tree by FACTOR
(default 0.1), so that a playtest reaches the gate in a short session.
"""
from __future__ import annotations

import argparse
import os
import fnmatch
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import civ7data as c
import classification as cls

MOD_ID = "continuous-ages-test1"
MOD_NAME = "Continuous Ages - Test 1"
REPO = Path(os.environ["CIV7_REPO_ROOT"]).resolve() if os.environ.get("CIV7_REPO_ROOT") else Path(__file__).resolve().parent.parent
OUT = REPO / "build" / MOD_ID
# The game scans this folder for user mods (see Modding.log: "Discovering new mods").
MODS_DIR = (Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            / "Firaxis Games" / "Sid Meier's Civilization VII" / "Mods")

GATE = "NODE_TECH_CA_EXPLORATION_BREAKTHROUGH"
GATE_MODIFIER = "MOD_CA_EXPLORATION_BREAKTHROUGH"
GATE_COST_FACTOR = 1.2   # gate cost = factor x most expensive Antiquity tech
NEVER_ENDS_POINTS = 100000

# Files that belong to the start of an age, not to its content.
EXCLUDE_PATTERNS = [
    "age-active.xml",            # sets Ages.Active for the age
    "advanced-start*.xml",       # legacy cards at an age start
    "age-transition*.xml",       # transition rules
    "advisory.xml",              # advisor text for the age
    "crisis-stages.xml",         # crises (test 3)
    "narrative-crises-*.xml",
    "metaprogression*.xml",      # per-age player challenges
    "goody-huts.xml",            # duplicate types with Antiquity
    "movies.xml",                # age intro movies
]

# Exploration-only text that belongs to the age start, not to its content.
TEXT_EXCLUDE = {"AdvisorText.xml", "AgeEndingWarning.xml", "TutorialText.xml"}

# Files matched with their module: the Exploration versions of civ abilities for
# civs of other ages (used when a civ persists into Exploration). In a continuous
# game these belong behind that civ's own breakthrough, not in every game.
EXCLUDE_MODULE_PATTERNS = [
    "age-antiquity/data/civilizations-exploration*.xml",
    "age-modern/data/civilizations-exploration*.xml",
]

ET.register_namespace("", "GameEffects")


def excluded(module: str, item: str) -> bool:
    name = item.rsplit("/", 1)[-1]
    return (any(fnmatch.fnmatch(name, p) for p in EXCLUDE_PATTERNS)
            or any(fnmatch.fnmatch(f"{module}/{item}", p) for p in EXCLUDE_MODULE_PATTERNS))


def exploration_only_groups(mods):
    aq = {(m.id, g.id) for m, g in c.applicable_groups(mods, "AGE_ANTIQUITY")}
    return [(m, g) for m, g in c.applicable_groups(mods, "AGE_EXPLORATION") if (m.id, g.id) not in aq]


def write_xml(root: ET.Element, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(root, space="\t")
    ET.ElementTree(root).write(dest, encoding="utf-8", xml_declaration=True)


def copy_transformed(sim: c.Simulator, src: Path, dest: Path, log: dict) -> None:
    """Apply src to the simulation and write a copy without the removed operations."""
    name = c.rel(src)
    if src.suffix.lower() == ".sql":
        sim.apply_file(src)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        return
    root = ET.parse(src).getroot()
    changed = False
    if c.strip_ns(root.tag) == "GameEffects":
        for el in list(root):
            ident = el.get("id")
            store = sim.modifiers if c.strip_ns(el.tag) == "Modifier" else sim.requirement_sets
            if ident in store:
                root.remove(el)
                changed = True
                log["dropped_effects"].append((name, c.strip_ns(el.tag), ident))
        sim.apply_game_effects(name, root)
    else:
        for tbl_el in list(root):  # a copy: empty table elements are removed below
            tname = c.strip_ns(tbl_el.tag)
            table = sim._table(tname)
            klass = cls.table_class(tname, src.name)
            if klass != "content":
                # Systems stay with their own age (content per civ, systems per world).
                log["systems"].append((name, tname, klass, len(tbl_el)))
                root.remove(tbl_el)
                changed = True
                continue
            for op in list(tbl_el):
                if tname == "TraitModifiers" and c.strip_ns(op.tag) in ("Row", "InsertOrIgnore"):
                    # Only real civ abilities are content. A trait shared by several civs or leaders
                    # (TRAIT_ANACHRONISTIC_CIV, attribute traits) carries the age baseline for all of
                    # them (for example ocean travel in Exploration), which is a system.
                    trait = op.get("TraitType") or (op.findtext("TraitType") or "").strip()
                    owners = sim.db.execute(
                        "SELECT (SELECT COUNT(*) FROM CivilizationTraits WHERE TraitType = ?) + "
                        "(SELECT COUNT(*) FROM LeaderTraits WHERE TraitType = ?)", (trait, trait)).fetchone()[0]
                    if owners != 1:
                        tbl_el.remove(op)
                        changed = True
                        log["shared_traits"][trait] += 1
                        continue
                if tname == "Types" and c.strip_ns(op.tag) in ("Row", "InsertOrIgnore"):
                    kind = op.get("Kind") or (op.findtext("Kind") or "").strip() or None
                    if not cls.type_is_content(kind):
                        tbl_el.remove(op)
                        changed = True
                        log["system_types"][kind] += 1
                        continue
                otag = c.strip_ns(op.tag)
                if otag in ("Update", "Delete", "Replace"):
                    tbl_el.remove(op)
                    changed = True
                    log["stripped"].append((name, tname, otag, ET.tostring(op, encoding="unicode").strip()))
                    continue
                if table is None:
                    log["errors"].append((name, tname, "unknown table"))
                    continue
                before = len(sim.issues)
                mode = "OR IGNORE" if otag == "InsertOrIgnore" else ""
                try:
                    values = sim._row_values(table, op)
                except KeyError as e:
                    log["errors"].append((name, tname, str(e)))
                    continue
                if not sim.insert(name, table, values, mode):
                    issue = sim.issues[before]
                    tbl_el.remove(op)
                    changed = True
                    if issue.kind == "conflict":
                        log["dropped_rows"].append((name, tname, values))
                    else:
                        log["errors"].append((name, tname, issue.detail))
            if len(tbl_el) == 0:
                root.remove(tbl_el)
    if changed:
        write_xml(root, dest)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)


def rules_sql(sim: c.Simulator, fast: float | None = None, age_points: int | None = None) -> str:
    """SQL that joins the Exploration tech tree to the Antiquity tree behind a gate."""
    q = lambda sql, *a: sim.db.execute(sql, a).fetchall()
    aq_future, ex_future = "NODE_TECH_AQ_FUTURE_TECH", "NODE_TECH_EX_FUTURE_TECH"
    aq = [r[0] for r in q("SELECT ProgressionTreeNodeType FROM ProgressionTreeNodes WHERE ProgressionTree='TREE_TECHS_AQ'")]
    ex = [r[0] for r in q("SELECT ProgressionTreeNodeType FROM ProgressionTreeNodes WHERE ProgressionTree='TREE_TECHS_EX'")]
    prereqs = q("SELECT Node, PrereqNode FROM ProgressionTreePrereqs")
    used_as_prereq = {p for n, p in prereqs if n in aq and n != aq_future}
    aq_leaves = sorted(n for n in aq if n != aq_future and n not in used_as_prereq)
    has_prereq = {n for n, p in prereqs}
    ex_roots = sorted(n for n in ex if n != ex_future and n not in has_prereq)
    max_cost = q("SELECT MAX(Cost) FROM ProgressionTreeNodes WHERE ProgressionTree='TREE_TECHS_AQ' "
                 "AND ProgressionTreeNodeType != ?", aq_future)[0][0]
    gate_cost = int(round(max_cost * GATE_COST_FACTOR / 5.0) * 5)
    icon = q("SELECT IconString FROM ProgressionTreeNodes WHERE ProgressionTreeNodeType=?", aq_future)[0][0]

    lines = [
        "-- Generated by build_test1.py. Do not edit; run the generator again.",
        "",
        "-- 1. The Exploration Breakthrough gate.",
        f"INSERT INTO Types (Type, Kind) VALUES ('{GATE}', 'KIND_TREE_NODE');",
        "INSERT INTO ProgressionTreeNodes (ProgressionTreeNodeType, ProgressionTree, Cost, Name, Description, IconString)",
        f"VALUES ('{GATE}', 'TREE_TECHS_AQ', {gate_cost}, 'LOC_{GATE}_NAME', 'LOC_{GATE}_DESCRIPTION', '{icon}');",
        "-- A tech needs at least one unlock. The tree screen draws one row per unlock level, and the engine",
        "-- did not count a node with no levels as researched: it was researched again every turn.",
        "-- This unlock only shows a line of text (EFFECT_DO_NOTHING), as Firaxis does for",
        "-- MOD_TECH_EX_NO_OCEAN_DAMAGE_CIVILLIAN_SUPPORT.",
        "INSERT INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, UnlockDepth)",
        f"VALUES ('{GATE}', 'KIND_MODIFIER', '{GATE_MODIFIER}', 1);",
        "-- The gate needs the last Antiquity techs.",
    ]
    lines += [f"INSERT INTO ProgressionTreePrereqs (Node, PrereqNode) VALUES ('{GATE}', '{n}');" for n in aq_leaves]
    lines += ["", "-- 2. The first Exploration techs need the gate."]
    lines += [f"INSERT INTO ProgressionTreePrereqs (Node, PrereqNode) VALUES ('{n}', '{GATE}');" for n in ex_roots]
    lines += [
        "",
        "-- 3. Move the Exploration techs into the Antiquity tree.",
        "UPDATE ProgressionTreeNodes SET ProgressionTree = 'TREE_TECHS_AQ' WHERE ProgressionTree = 'TREE_TECHS_EX';",
        "",
        "-- 4. Remove the Antiquity Future Tech; the Exploration Future Tech ends the joined tree.",
        f"DELETE FROM ProgressionTreePrereqs WHERE Node = '{aq_future}' OR PrereqNode = '{aq_future}';",
        f"DELETE FROM ProgressionTreeNodeUnlocks WHERE ProgressionTreeNodeType = '{aq_future}';",
        f"DELETE FROM ProgressionTreeNodes WHERE ProgressionTreeNodeType = '{aq_future}';",
        f"DELETE FROM TypeQuotes WHERE Type = '{aq_future}';",
        f"DELETE FROM Types WHERE Type = '{aq_future}';",
        "",
        "-- 5. The age does not end.",
        f"UPDATE AgeProgressions SET MaxPoints_Abbreviated = {age_points or NEVER_ENDS_POINTS}, "
        f"MaxPoints_Standard = {age_points or NEVER_ENDS_POINTS}, MaxPoints_Long = {age_points or NEVER_ENDS_POINTS};",
        "UPDATE AgeProgressions SET EndsAge = 0 WHERE AgeType != 'AGE_ANTIQUITY';",
        "",
        "-- 5b. Buildings, improvements and wonders: the engine offers only constructibles of the current",
        "--     world age (or with no age), plus civ-unique ones. Each gets the earlier of its own age and",
        "--     the world age, so later-age content is offered and its tech still decides who can build it.",
        "--     The database is rebuilt at each world-age transition, so older buildings can then be built over.",
        "UPDATE Constructibles SET Age = 'AGE_ANTIQUITY' WHERE Age IN ('AGE_EXPLORATION', 'AGE_MODERN');",
        "",
        "-- 6. Governments: the chooser lists every StartingGovernments row without an age filter.",
        "--    Test 1 offers only the Antiquity governments. (Final design: filter by the civ's own age.)",
        "DELETE FROM StartingGovernments WHERE AgeType != 'AGE_ANTIQUITY';",
        "",
    ]
    if fast is not None:
        lines += [
            f"-- 7. Fast test: all techs of the joined tree cost {fast:g} x normal (minimum 1).",
            f"UPDATE ProgressionTreeNodes SET Cost = MAX(1, CAST(Cost * {fast} AS INTEGER)) "
            "WHERE ProgressionTree = 'TREE_TECHS_AQ';",
            "",
        ]
    info = {"aq_leaves": aq_leaves, "ex_roots": ex_roots, "gate_cost": gate_cost, "ex_nodes": len(ex),
            "fast": fast}
    return "\n".join(lines), info


# Adapter: the civ's own Exploration baseline arrives at its own breakthrough.
# In the base game every civ gets these modifiers (trait TRAIT_EXPLORATION_CIV) when the world
# enters Exploration. Chosen with the design owner: the ocean group and the age-balance group.
# Left out: age-start gifts, victory trackers (world system), treasure counts, and the penalties
# whose values are defined elsewhere (review before adding).
BASELINE_AS_IS = [
    # Ocean
    "MOD_TECH_OCEAN_TRAVEL", "MOD_EXPLORATION_EMBARKATION", "MOD_EX_DEEP_OCEAN_TRADE", "TRAIT_MOD_FREE_SHIP",
    # Age balance
    "TRAIT_MOD_BAZAAR_RESOURCE_CAP", "TRAIT_MOD_WHARF_RESOURCE_CAP", "TRAIT_MOD_EXPLORATION_CIV_DIPLOMACY_TOKENS",
    "TRAIT_COMBAT_FLANKING", "TRAIT_AI_SIGHT", "TRAIT_MOD_TOWN_FARMING_PROJECT", "TRAIT_MOD_TOWN_FISHING_PROJECT",
    "TRAIT_MOD_TOWN_URBAN_CENTER_PROJECT", "TRAIT_MOD_TOWN_GROWTH_PROJECT", "TRAIT_MOD_TOWN_TRADE_PROJECT",
    "TRAIT_MOD_ORTOO_RESTORE_MOVEMENT", "TERRACE_FARM_MOD_BUILDING_GOLD",
]
# Same id in both ages: the civ already has the Antiquity version, so it gets a renamed copy of
# the Exploration definition with the difference (argument overrides) or as it is (None).
BASELINE_DELTA = {
    "TRAIT_MOD_GOLD_UNASSIGNED_RESOURCE": {"Amount": "1"},       # Antiquity 1, Exploration 2
    "TRAIT_MOD_HAPPINESS_UNASSIGNED_RESOURCE": {"Amount": "1"},  # Antiquity 1, Exploration 2
    "TRAIT_INITIAL_SETTLEMENT_CAP": None,                       # Exploration: minimum 8 (Antiquity: 3)
}
BASELINE_TRAITS_AQ = ("TRAIT_ANTIQUITY_CIV", "TRAIT_ANACHRONISTIC_CIV")


def exploration_definitions(game: Path) -> dict:
    """Modifier elements of the Exploration age module, by id."""
    out = {}
    for f in sorted((game / "Base" / "modules" / "age-exploration" / "data").glob("*gameeffects*.xml")):
        for el in ET.parse(f).getroot():
            if c.strip_ns(el.tag) == "Modifier":
                out.setdefault(el.get("id"), el)
    return out


def baseline_adapter(sim: c.Simulator, game: Path):
    """Modifiers that the gate unlocks (hidden), new delta definitions, and a report."""
    in_aq = {r[0] for r in sim.db.execute(
        f"SELECT ModifierId FROM TraitModifiers WHERE TraitType IN ({','.join('?' * len(BASELINE_TRAITS_AQ))})",
        BASELINE_TRAITS_AQ)}
    unlocks, skipped, new_defs = [], [], []
    for mid in BASELINE_AS_IS:
        if mid in in_aq:
            skipped.append((mid, "already in the Antiquity baseline"))
        elif mid not in sim.modifiers:
            skipped.append((mid, "not defined in this build"))
        else:
            unlocks.append(mid)
    ex_defs = exploration_definitions(game)
    for mid, overrides in BASELINE_DELTA.items():
        el = ex_defs.get(mid)
        if el is None:
            skipped.append((mid, "no Exploration definition"))
            continue
        copy = ET.fromstring(ET.tostring(el))
        copy.set("id", f"CA_EX_{mid}")
        for arg in copy:
            if c.strip_ns(arg.tag) == "Argument" and overrides and arg.get("name") in overrides:
                arg.text = overrides[arg.get("name")]
        new_defs.append(copy)
        unlocks.append(f"CA_EX_{mid}")
    return unlocks, new_defs, skipped


def adapter_sql(unlocks: list[str], game: Path) -> str:
    lines = ["", "-- 8. Adapter: the civ's own Exploration baseline arrives at its Exploration Breakthrough.",
             "--    Hidden unlocks of the gate (see BASELINE_AS_IS and BASELINE_DELTA in build_test1.py)."]
    lines += [f"INSERT INTO ProgressionTreeNodeUnlocks (ProgressionTreeNodeType, TargetKind, TargetType, UnlockDepth, Hidden) "
              f"VALUES ('{GATE}', 'KIND_MODIFIER', '{m}', 1, 1);" for m in unlocks]
    lines += ["", "--    Exploration ocean movement rule (deep ocean ends the turn until Shipbuilding).",
              "--    It only matters for units that may enter deep ocean, that is civs past their breakthrough."]
    src = game / "Base" / "modules" / "age-exploration" / "data" / "unit-movement.xml"
    for tbl in ET.parse(src).getroot():
        if c.strip_ns(tbl.tag) != "UnitMovementClassObstacles":
            continue
        for row in tbl:
            cols = ", ".join(row.attrib)
            vals = ", ".join("1" if v == "true" else "0" if v == "false" else f"'{v}'" for v in row.attrib.values())
            lines.append(f"INSERT OR IGNORE INTO UnitMovementClassObstacles ({cols}) VALUES ({vals});")
    return "\n".join(lines) + "\n"


# The transition without a reset: a copy of the base transition script with the reset steps
# removed. Each edit must match the installed script exactly, so a game patch that changes the
# script stops the build instead of producing a wrong copy.
TRANSITION_EDITS = [
    # Imports point at the base module, wherever the engine loads this copy from.
    ("from '../maps/", "from 'fs://game/base-standard/maps/"),
    ("from './", "from 'fs://game/base-standard/scripts/"),
    # Old-age resources stay on the map: civs in an earlier age still use them.
    ("const removedResourcePlots = removeObsoleteResources(aGeneratedResourceHashes);",
     "const removedResourcePlots = []; // Continuous Ages: old-age resources stay"),
    # Units: the Continuity steps for every setting. The other setting ("Original") moves commanders
    # to cities and makes free defenders, which are extra units when every unit is kept.
    ('  if (setting == "AGE_TRANSITION_SETTING_KEEP_MORE") {\n',
     '  if (true) { // Continuous Ages: every unit is kept, so the Continuity steps for every setting\n'),
    # Cities stay cities; gold and influence are not capped.
    ("const regressedCities = regressCitiesToTowns(iPlayer);",
     "const regressedCities = []; // Continuous Ages: cities stay cities"),
    ("    capGold(iPlayer);\n", "    // Continuous Ages: no gold cap\n"),
    ("    capInfluence(iPlayer);\n", "    // Continuous Ages: no influence cap\n"),
    # New-age resources skip tiles that already have a district or any constructible: placing one
    # there removes the district and its improvement (seen: one woodcutter, fishing boat or unique
    # improvement per civ; then Han's Great Wall, not in a district, iteration 20261024-224137).
    ("        const idx = y * iWidth + x;\n        const resourceIdx = GameplayMap.getResourceType(x, y);\n",
     "        const idx = y * iWidth + x;\n        const resourceIdx = GameplayMap.getResourceType(x, y);\n"
     "        if (MapCities.getDistrict(x, y) != null || (MapConstructibles.getConstructibles(x, y)?.length ?? 0) > 0) skipMask[idx] = 1; // Continuous Ages: keep improvements\n"),
    # Every unit is kept (Unit_TransitionRetains), and the engine still leaves a shadow for each
    # military unit, so each kept unit came back twice (iteration 20261024-214035: units 31 -> 74).
    # A shadow makes a unit only when the kept units of its domain and class are used up. Matching
    # on the plot as well still made units (iteration 20261024-220907: Egypt lost no military unit
    # and got 7 Swordsmen; packed units are not on their army's plot), and the engine already
    # replaces the previous civ's unique units itself (Persia: 12 Immortals -> 12 Spearmen).
    ("function createUnitFromShadowAtLocation(player, shadow, location) {\n",
     "function createUnitFromShadowAtLocation(player, shadow, location) {\n"
     "  try {\n"
     "    if (caShadowIsKept(player, shadow)) return null; // Continuous Ages: the unit itself was kept\n"
     "    // The unit inventory's type for this shadow: the recorded type when the civ may still have it (caRestoreType).\n"
     "    const plannedType = caPlannedType(player);\n"
     "    if (plannedType != null) {\n"
     "      const made = Units.create(player.id, { Type: plannedType, Location: location, Validate: true });\n"
     "      if (made?.Success && made.ID) return made.ID;\n"
     "    }\n"
     "    // A leftover shadow is that of a removed unique unit; its tag can name another class (or the class that the\n"
     "    // unit inventory gave this shadow).\n"
     "    const tagHash = caPlannedTag(player) ?? caLeftoverTag(player, shadow);\n"
     "    if (tagHash != shadow.tagHash) shadow = { domainHash: shadow.domainHash, coreClassHash: shadow.coreClassHash, tagHash,\n"
     "      activityType: shadow.activityType, location: shadow.location, isInCommander: shadow.isInCommander };\n"
     "  } catch (e) {\n"
     "    console.log(`[CA] shadow check error, player ${player.id}: ${e}`);\n"
     "  }\n"),
    # Game 1.5.1.32: getNumDefenders takes the player (city-states get half the defenders).
    ("function getNumDefenders(iPlayer) {\n",
     "// GameInfo tables in this script can be iterated but are not all arrays (iteration 20261025-003254:\n"
     "// Unit_ShadowReplacements.map is not a function).\n"
     "var g_caArrays = null;\n"
     "function caArray(name) {\n"
     "  g_caArrays ??= new Map();\n"
     "  if (!g_caArrays.has(name)) g_caArrays.set(name, Array.from(GameInfo[name]));\n"
     "  return g_caArrays.get(name);\n"
     "}\n"
     "var g_caKept = null;\n"
     "var g_caShadows = null;\n"
     "// The 0.8.0 count by unit type: the fallback of the shadow plan (caShadowIsKept) and its negative control.\n"
     "function caShadowIsKeptByType(player, shadow) {\n"
     "  g_caKept ??= new Map();\n"
     "  g_caShadows ??= new Map();\n"
     "  let kept = g_caKept.get(player.id);\n"
     "  if (kept == null) {\n"
     "    kept = new Map();\n"
     "    const double = caDoubleShadowTypes(player);\n"
     "    for (const id of player.Units?.getUnitIds() ?? []) {\n"
     "      const unit = Units.get(id);\n"
     "      const info = unit ? GameInfo.Units.lookup(unit.type) : null;\n"
     "      if (info == null) continue;\n"
     "      const key = `${Database.makeHash(info.Domain)},${Database.makeHash(info.CoreClass)},${caClassTag(info.UnitType)}`;\n"
     "      kept.set(key, (kept.get(key) ?? 0) + (double.has(info.UnitType) ? 2 : 1));\n"
     "    }\n"
     "    g_caKept.set(player.id, kept);\n"
     "    g_caShadows.get(player.id).keptBy = caNamedCounts(kept); // the shadows each unit type can take\n"
     "  }\n"
     "  const count = g_caShadows.get(player.id);\n"
     "  // The same class tag first (a removed melee unit comes back as melee), then any tag of the same\n"
     "  // domain and class (iteration 20261025-001907: Medjay removed, Catapult made).\n"
     "  const key = `${shadow.domainHash},${shadow.coreClassHash},${shadow.tagHash}`;\n"
     "  const prefix = `${shadow.domainHash},${shadow.coreClassHash},`;\n"
     "  // Last, the same domain and tag with another core class: the shadow of a unique unit can carry\n"
     "  // the core class of the unit it replaces (iteration 20261025-083254: Jaguar Slayer, a military\n"
     "  // unit replacing the Scout, left recon-class shadows, and 4 extra units were made).\n"
     "  const domainTag = (k) => k.startsWith(`${shadow.domainHash},`) && k.endsWith(`,${shadow.tagHash}`);\n"
     "  // Not the slot of a kept unit without a class tag (commander, trade unit): such a unit leaves no shadow.\n"
     "  // It took the shadow of a removed rule 2i unit (Sokeman, Mandarin), and no Settler or Merchant came\n"
     "  // back (iteration 20261031-152452; the engine cannot convert a gap-pair unit, its UnitReplaces row is gone).\n"
     "  const use = (kept.get(key) ?? 0) > 0 ? key : [...kept.keys()].find((k) => k.startsWith(prefix) && !k.endsWith(',0') && kept.get(k) > 0)\n"
     "    ?? (shadow.tagHash ? [...kept.keys()].find((k) => domainTag(k) && kept.get(k) > 0) : undefined);\n"
     "  if (use != null) {\n"
     "    kept.set(use, kept.get(use) - 1);\n"
     "    count.kept++;\n"
     "    if (use != key) count.otherTag = (count.otherTag ?? 0) + 1;\n"
     "    return true;\n"
     "  }\n"
     "  // Check record: which shadows had no kept unit (domain/class/tag names, in an army).\n"
     "  const name = caHashNames();\n"
     "  const what = `${name.get(shadow.domainHash)}/${name.get(shadow.coreClassHash)}/${name.get(shadow.tagHash)}${shadow.isInCommander ? '/army' : ''}`;\n"
     "  count.unmatched[what] = (count.unmatched[what] ?? 0) + 1;\n"
     "  // The rest are shadows of removed unique units, one for each (a kept or converted unique unit\n"
     "  // has two; a removed one has one: Egypt 2 removed Medjay -> 2 left, iteration 20261024-235610).\n"
     "  count.made++;\n"
     "  return false;\n"
     "}\n"
     "// The engine leaves two shadows for each unique unit of the civ's previous civ (iteration\n"
     "// 20261024-231716: Egypt 4 + 2 x 7 Medjay = 18 shadows, Persia 16 + 2 x 12 Immortals = 40), and\n"
     "// one for each other unit. It keeps the unique units of a civ that keeps its civ, and converts\n"
     "// them to their base type for a civ that changes (Immortal -> Spearman). So a kept unit of a\n"
     "// unique type of the current or the previous civ, or of the base type of such a unit, takes two.\n"
     "// previousOnly (the shadow plan): the previous civ's unique units and their base types, not the new civ's (a new\n"
     "// civ's unique unit at a load was made from a generic unit and leaves one shadow: Ghilman, 20261110-141728-w6).\n"
     "function caDoubleShadowTypes(player, previousOnly = false) {\n"
     "  const civs = new Set();\n"
     "  const add = (c) => { const t = GameInfo.Civilizations.lookup(c)?.CivilizationType; if (t) civs.add(t); };\n"
     "  // Configuration.getPlayer is UI-only (iteration 20261024-232636: not a function here).\n"
     "  const previous = player.previousAgeCivilizationType;\n"
     "  if (!previousOnly || GameInfo.Civilizations.lookup(previous) == null) add(player.civilizationType);\n"
     "  add(previous);\n"
     "  const changed = GameInfo.Civilizations.lookup(previous)?.CivilizationType != GameInfo.Civilizations.lookup(player.civilizationType)?.CivilizationType;\n"
     "  const traits = new Set(caArray('CivilizationTraits').filter((r) => civs.has(r.CivilizationType)).map((r) => r.TraitType));\n"
     "  const out = new Set(caArray('Units').filter((u) => u.TraitType != null && traits.has(u.TraitType)).map((u) => u.UnitType));\n"
     "  // Base types only for a civ that changed: the engine converts the old civ's unique units to them.\n"
     "  // For a civ that keeps its civ they would take shadows of units really removed (Egypt: 96 for 89).\n"
     "  if (previousOnly ? changed : civs.size > 1) for (const r of GameInfo.UnitReplaces) if (out.has(r.CivUniqueUnitType)) out.add(r.ReplacesUnitType);\n"
     "  const count = g_caShadows.get(player.id) ?? { kept: 0, made: 0, unmatched: {} };\n"
     "  const both = [player.civilizationType, previous].map((c) => GameInfo.Civilizations.lookup(c)?.CivilizationType).filter((c, i, a) => c && a.indexOf(c) == i);\n"
     "  count.civs = (previousOnly ? both : [...civs]).map((c) => c.replace('CIVILIZATION_', ''));\n"
     "  count.previousRaw = `${previous}`;\n"
     "  g_caShadows.set(player.id, count);\n"
     "  return out;\n"
     "}\n"
     "// U-SHADOW-CLASS: the engine tags some shadows of removed unique units with another class (Immortal\n"
     "// -> ranged, cavalry, siege, iteration 20261025-062542; Mamluk, Legion -> siege, 054526), and a shadow\n"
     "// has no unit type. The removed units are unique units the player had: its previous civ's (the same\n"
     "// civ when it keeps its civ). A leftover military shadow takes the class of those units of its\n"
     "// domain, unless its own tag is one of them (iteration 20261025-070342: with the new civ's Mamluk\n"
     "// in the set, Immortal shadows tagged cavalry stayed cavalry).\n"
     "var g_caUniqueTags = null;\n"
     "function caLeftoverTag(player, shadow) {\n"
     "  if (shadow.coreClassHash != Database.makeHash('CORE_CLASS_MILITARY')) return shadow.tagHash;\n"
     "  g_caUniqueTags ??= new Map();\n"
     "  let tags = g_caUniqueTags.get(player.id);\n"
     "  if (tags == null) {\n"
     "    const civs = new Set([player.previousAgeCivilizationType ?? player.civilizationType]\n"
     "      .map((c) => GameInfo.Civilizations.lookup(c)?.CivilizationType).filter((c) => c));\n"
     "    if (civs.size == 0) { const c = GameInfo.Civilizations.lookup(player.civilizationType)?.CivilizationType; if (c) civs.add(c); }\n"
     "    const traits = new Set(caArray('CivilizationTraits').filter((r) => civs.has(r.CivilizationType)).map((r) => r.TraitType));\n"
     "    tags = new Map();\n"
     "    for (const u of caArray('Units')) {\n"
     "      if (u.TraitType == null || !traits.has(u.TraitType) || u.CoreClass != 'CORE_CLASS_MILITARY') continue;\n"
     "      const t = caClassTag(u.UnitType);\n"
     "      if (!t) continue;\n"
     "      const d = Database.makeHash(u.Domain);\n"
     "      if (!tags.has(d)) tags.set(d, []);\n"
     "      if (!tags.get(d).includes(t)) tags.get(d).push(t);\n"
     "    }\n"
     "    g_caUniqueTags.set(player.id, tags);\n"
     "  }\n"
     "  const own = tags.get(shadow.domainHash) ?? [];\n"
     "  if (own.length == 0 || own.includes(shadow.tagHash)) return shadow.tagHash;\n"
     "  const count = g_caShadows?.get(player.id);\n"
     "  if (count) count.retagged = (count.retagged ?? 0) + 1;\n"
     "  return own[0];\n"
     "}\n"
     "var g_caHashNames = null;\n"
     "function caHashNames() {\n"
     "  if (g_caHashNames == null) {\n"
     "    g_caHashNames = new Map();\n"
     "    for (const u of GameInfo.Units) for (const v of [u.Domain, u.CoreClass]) g_caHashNames.set(Database.makeHash(v), v);\n"
     "    for (const t of GameInfo.TypeTags) g_caHashNames.set(Database.makeHash(t.Tag), t.Tag);\n"
     "  }\n"
     "  return g_caHashNames;\n"
     "}\n"
     "function caNamedCounts(kept) {\n"
     "  const name = caHashNames();\n"
     "  const out = {};\n"
     "  for (const [k, n] of kept) {\n"
     "    const [d, c, t] = k.split(',').map(Number);\n"
     "    out[`${name.get(d)}/${name.get(c)}/${name.get(t) ?? 'none'}`] = n;\n"
     "  }\n"
     "  return out;\n"
     "}\n"
     "// The unit's class tag as shadows carry it: its tag that names a row of Unit_ShadowReplacements.\n"
     "var g_caShadowTags = null;\n"
     "function caClassTag(unitType) {\n"
     "  g_caShadowTags ??= new Set(caArray('Unit_ShadowReplacements').map((r) => r.Tag));\n"
     "  const tag = caArray('TypeTags').find((t) => t.Type == unitType && g_caShadowTags.has(t.Tag));\n"
     "  return tag ? Database.makeHash(tag.Tag) : 0;\n"
     "}\n"
     "// Check records: the unit types and the settlement constructible types after the reload, before any\n"
     "// civ plays (the first check runs after each civ's first turn), in chunks (long lines are cut).\n"
     "function caLogTypes(iPlayer) {\n"
     "  try {\n"
     "    const player = Players.get(iPlayer);\n"
     "    const short = (t) => (t ?? '?').replace(/^(UNIT|BUILDING|IMPROVEMENT|WONDER)_/, '');\n"
     "    const units = (player?.Units?.getUnitIds() ?? []).map((u) => short(GameInfo.Units.lookup(Units.get(u)?.type)?.UnitType)).sort();\n"
     "    // Per settlement, as the age-end record counts them; the player list where that lookup is\n"
     "    // not in this script (the record says which).\n"
     "    const cons = [];\n"
     "    let source = 'city';\n"
     "    if (typeof Constructibles != 'undefined' && typeof Constructibles.getByComponentID == 'function') {\n"
     "      for (const c of player?.Cities?.getCityIds() ?? []) {\n"
     "        for (const id of Cities.get(c)?.Constructibles?.getIds() ?? []) {\n"
     "          const k = Constructibles.getByComponentID(id);\n"
     "          cons.push(short(k ? GameInfo.Constructibles.lookup(k.type)?.ConstructibleType : null));\n"
     "        }\n"
     "      }\n"
     "    } else {\n"
     "      source = 'player';\n"
     "      for (const k of player?.Constructibles?.getConstructibles() ?? []) cons.push(short(GameInfo.Constructibles.lookup(k.typeHash)?.ConstructibleType));\n"
     "    }\n"
     "    cons.sort();\n"
     "    for (const [kind, list] of [['RELOADUNITS', units], ['RELOADCONS', cons]]) {\n"
     "      for (let i = 0; i === 0 || i < list.length; i += 30) {\n"
     "        console.log(`[CA-CHECK][${kind}] ${JSON.stringify({ id: iPlayer, source, part: i / 30, types: list.slice(i, i + 30) })}`);\n"
     "      }\n"
     "    }\n"
     "  } catch (e) {\n"
     "    console.log(`[CA] reload types record error, player ${iPlayer}: ${e}`);\n"
     "  }\n"
     "}\n"
     "// The RELOAD record keeps only the shadow counts: long lines are cut in the log, and a cut record\n"
     "// cannot be read (iteration 20261025-010211: player 1's RELOAD lost). The detail goes to SHADOWS.\n"
     "function caShadowCounts(iPlayer) {\n"
     "  const s = g_caShadows?.get(iPlayer);\n"
     "  if (s == null) return null;\n"
     "  const out = {};\n"
     "  for (const k of ['kept', 'made', 'ownAge', 'lost', 'otherTag', 'unchecked', 'repacked', 'packedMade', 'armyMiss', 'toSquadron', 'civs', 'mode', 'restored', 'restoredLater']) if (s[k] != null) out[k] = s[k];\n"
     "  return out;\n"
     "}\n"
     "// Check record: military units by class tag after the reload.\n"
     "function caMilitaryByTag(player) {\n"
     "  try {\n"
     "    g_caShadowTags ??= new Set(caArray('Unit_ShadowReplacements').map((r) => r.Tag));\n"
     "    const out = {};\n"
     "    for (const id of player?.Units?.getUnitIds() ?? []) {\n"
     "      const info = GameInfo.Units.lookup(Units.get(id)?.type);\n"
     "      if (info?.CoreClass != 'CORE_CLASS_MILITARY') continue;\n"
     "      const tag = caArray('TypeTags').find((t) => t.Type == info.UnitType && g_caShadowTags.has(t.Tag))?.Tag ?? 'none';\n"
     "      out[tag] = (out[tag] ?? 0) + 1;\n"
     "    }\n"
     "    return out;\n"
     "  } catch (e) {\n"
     "    console.log(`[CA] military record error, player ${player?.id}: ${e}`);\n"
     "    return null;\n"
     "  }\n"
     "}\n"
     "// A unit type with unlock rows needs one of its nodes unlocked by this player: the shadow's\n"
     "// replacement is the new age's type, which a civ behind its gate may not have (iteration\n"
     "// 20261024-220907: Line Infantry for Exploration civs).\n"
     "function caCanHaveUnit(player, buildUnit) {\n"
     "  const count = g_caShadows?.get(player.id);\n"
     "  const type = GameInfo.Units.lookup(buildUnit)?.UnitType;\n"
     "  const nodes = caArray('ProgressionTreeNodeUnlocks').filter((u) => u.TargetKind == \"KIND_UNIT\" && u.TargetType == type);\n"
     "  if (nodes.length == 0) return true;\n"
     "  if (typeof Game.ProgressionTrees?.getNodeState != \"function\") {\n"
     "    if (count) count.unchecked = (count.unchecked ?? 0) + 1;\n"
     "    return true;\n"
     "  }\n"
     "  // Depth 1 counts: NODE_STATE_UNLOCKED is depth 1 with the mastery still open (gotcha review of 2026-10-29).\n"
     "  const S = typeof ProgressionTreeNodeState != \"undefined\" ? ProgressionTreeNodeState : null;\n"
     "  const fully = S ? S.NODE_STATE_FULLY_UNLOCKED : 5;\n"
     "  return nodes.some((u) => {\n"
     "    const s = Game.ProgressionTrees.getNodeState(player.id, Database.makeHash(u.ProgressionTreeNodeType));\n"
     "    return s >= fully || (S != null && s === S.NODE_STATE_UNLOCKED);\n"
     "  });\n"
     "}\n"
     "// Instead of the new age's type: the best generic unit of the shadow's domain, class and class tag\n"
     "// that the civ can have (its unique version when it has one), so a civ behind its gate keeps the\n"
     "// unit as a type of its own age. Best: the costliest unlock node (later techs cost more; Tier\n"
     "// restarts in each age), then Tier.\n"
     "function caOwnAgeUnit(player, shadow) {\n"
     "  const count = g_caShadows?.get(player.id);\n"
     "  const tagged = new Set(caArray('TypeTags').filter((t) => Database.makeHash(t.Tag) == shadow.tagHash).map((t) => t.Type));\n"
     "  const score = (u) => 10 * Math.max(0, ...caArray('ProgressionTreeNodeUnlocks')\n"
     "    .filter((x) => x.TargetKind == \"KIND_UNIT\" && x.TargetType == u.UnitType)\n"
     "    .map((x) => GameInfo.ProgressionTreeNodes.lookup(x.ProgressionTreeNodeType)?.Cost ?? 0)) + (u.Tier ?? 0);\n"
     "  let best = null, bestScore = -1;\n"
     "  for (const u of GameInfo.Units) {\n"
     "    if (!u.CanTrain || u.TraitType != null || !tagged.has(u.UnitType)) continue;\n"
     "    if (Database.makeHash(u.Domain) != shadow.domainHash || Database.makeHash(u.CoreClass) != shadow.coreClassHash) continue;\n"
     "    if (!caCanHaveUnit(player, u.UnitType)) continue;\n"
     "    const s = score(u);\n"
     "    if (s > bestScore) { best = u; bestScore = s; }\n"
     "  }\n"
     "  if (best == null) {\n"
     "    if (count) count.lost = (count.lost ?? 0) + 1;\n"
     "    return null;\n"
     "  }\n"
     "  const own = player.Units?.getBuildUnit(best.UnitType);\n"
     "  if (count) count.ownAge = (count.ownAge ?? 0) + 1;\n"
     "  return own != null && caCanHaveUnit(player, own) ? own : best.UnitType;\n"
     "}\n"
     "function getNumDefenders(iPlayer) {\n"),
    ("      const buildUnit = player.Units?.getBuildUnit(shadowOption.UnitType);\n      if (buildUnit != null) {\n",
     "      let buildUnit = player.Units?.getBuildUnit(shadowOption.UnitType);\n"
     "      if (buildUnit != null && !caCanHaveUnit(player, buildUnit)) buildUnit = caOwnAgeUnit(player, shadow); // Continuous Ages: the civ's own age\n"
     "      if (buildUnit != null) {\n"),
    # Earth map: the generic resource step (with the mod's rules above) for every map. The Earth step
    # has about 44 inline blocks that remove a rural district and clear its resource at fixed plots
    # (gotcha checker review 5); the guarded stamp below stays as a second line of defence.
    ('  if (mapName == "LOC_MAP_EARTH_NAME") {\n',
     '  if (false && mapName == "LOC_MAP_EARTH_NAME") { // Continuous Ages: the generic step on every map\n'),
    # Earth map: the base script stamps fixed resources instead of the generic step above, and it
    # removed rural districts (and their improvements). Skip plots with a district other than
    # wilderness or with a constructible; on open land the base update applies (iteration
    # 20261025-014844: skipping every plot with a resource left all 56 Exploration resources out).
    ("function stampResourceEarthHuge(xCoord, yCoord, resourceToBePlaced) {\n",
     "function stampResourceEarthHuge(xCoord, yCoord, resourceToBePlaced) {\n"
     "  // Continuous Ages: keep districts and improvements (on open land the base update applies).\n"
     "  const caDistrict = MapCities.getDistrict(xCoord, yCoord);\n"
     "  const caWhy = (caDistrict != null && Districts.get(caDistrict)?.typeHash != DistrictTypes.WILDERNESS) ? 'district'\n"
     "    : (MapConstructibles.getConstructibles(xCoord, yCoord)?.length ?? 0) > 0 ? 'constructible'\n"
     "    : GameInfo.Resources.lookup(GameplayMap.getResourceType(xCoord, yCoord))?.ResourceType == resourceToBePlaced ? 'same resource' : null;\n"
     "  if (caWhy != null) {\n"
     "    console.log(`[CA] Earth resource ${resourceToBePlaced} not placed at ${xCoord},${yCoord}: ${caWhy}`);\n"
     "    return;\n"
     "  }\n"),
    # Check record: each civ's gold after the reload, before any civ plays (Scripting.log). Influence
    # (the balance that capInfluence cuts), cities and towns (counted as the AGEEND record counts them):
    # the base game's resets of design goal 1, read by iterate.py reload_reset_report().
    ("    Players.AdvancedStart.get(iPlayer)?.dynamicCardsAddedComplete();\n",
     "    Players.AdvancedStart.get(iPlayer)?.dynamicCardsAddedComplete();\n"
     '    console.log(`[CA-CHECK][RELOAD] {"id":${iPlayer},"gold":${Math.round(Players.get(iPlayer)?.Treasury?.goldBalance ?? -1)},'
     '"influence":${Math.round(Players.get(iPlayer)?.DiplomacyTreasury?.diplomacyBalance ?? -1)},'
     '"cities":${(Players.get(iPlayer)?.Cities?.getCityIds() ?? []).filter((c) => !Cities.get(c)?.isTown).length},'
     '"towns":${(Players.get(iPlayer)?.Cities?.getCityIds() ?? []).filter((c) => Cities.get(c)?.isTown).length},'
     '"units":${Players.get(iPlayer)?.Units?.getUnitIds()?.length ?? -1},'
     '"military":${(Players.get(iPlayer)?.Units?.getUnitIds() ?? []).filter((u) => GameInfo.Units.lookup(Units.get(u)?.type)?.CoreClass == "CORE_CLASS_MILITARY").length},'
     '"militaryByTag":${JSON.stringify(caMilitaryByTag(Players.get(iPlayer)))},'
     '"cons":${(Players.get(iPlayer)?.Cities?.getCityIds() ?? []).reduce((n, c) => n + (Cities.get(c)?.Constructibles?.getIds()?.length ?? 0), 0)},'
     '"shadows":${JSON.stringify(caShadowCounts(iPlayer))}}`);\n'
     '    console.log(`[CA-CHECK][SHADOWS] {"id":${iPlayer},"detail":${JSON.stringify(g_caShadows?.get(iPlayer) ?? null)}}`);\n'
     '    caLogTypes(iPlayer); // Continuous Ages check record: unit and constructible types after the reload\n'
     '    caGateMods(iPlayer); // Continuous Ages check record: the gated and regrant modifiers per civ\n'),
    # Check record (gameplay context): the game effects library lists live modifiers here; GEPROBE logs
    # its call shapes once, GATEMODS counts the CA_GATE_ (rule 5e) and CA_REGRANT_ (rule 5d) modifiers.
    ("function caShadowCounts(iPlayer) {\n",
     "let g_caGeProbed = false, g_caGeOwnerLogged = false;\n"
     "function caGateMods(iPlayer) {\n"
     "  try {\n"
     "    const GE = typeof GameEffects !== 'undefined' ? GameEffects : null;\n"
     "    if (!g_caGeProbed) {\n"
     "      g_caGeProbed = true;\n"
     "      const pr = (k, f) => { let v; try { v = f(); v = JSON.stringify(v === undefined ? 'undefined' : v)?.slice(0, 700); } catch (e) { v = `error ${e}`; } console.log(`[CA-CHECK][GEPROBE] ${k}: ${v}`); };\n"
     "      const ms = (() => { try { return GE.getModifiers(); } catch (e) { return null; } })();\n"
     "      const m0 = Array.isArray(ms) ? ms[0] : null, id0 = m0?.id ?? m0;\n"
     "      pr('count', () => GE.getModifierCount());\n"
     "      pr('modifiers', () => Array.isArray(ms) ? [ms.length, ms[0], ms[1]] : typeof ms);\n"
     "      pr('definition', () => GE.getModifierDefinition(id0));\n"
     "      pr('owner', () => GE.getModifierOwner(id0));\n"
     "      pr('active', () => GE.getModifierActive(id0));\n"
     "    }\n"
     "    if (!GE || typeof GE.getModifiers !== 'function') return;\n"
     "    // getModifiers(): modifier ids; getModifierDefinition(id).ID: its name; getModifierOwner(id):\n"
     "    // an object id, its player from getObjectsPlayerId (run 20261025-053548).\n"
     "    const counts = {};\n"
     "    for (const id of GE.getModifiers() ?? []) {\n"
     "      let name = '';\n"
     "      try { name = String(GE.getModifierDefinition(id)?.ID ?? ''); } catch (e) {}\n"
     "      const kind = ['CA_GATE_', 'CA_ATTACH_REGRANT_', 'CA_REGRANT_'].find((k) => name.startsWith(k));\n"
     "      if (!kind) continue;\n"
     "      counts[`all ${kind}`] = (counts[`all ${kind}`] ?? 0) + 1;\n"
     "      let owner = null;\n"
     "      try { const o = GE.getModifierOwner(id); owner = GE.getObjectsPlayerId(o); if (!g_caGeOwnerLogged) { g_caGeOwnerLogged = true; console.log(`[CA-CHECK][GEPROBE] owner sample: ${name} ${o} ${owner} ${GE.getObjectString(o)} ${GE.getObjectType(o)}`); } } catch (e) { owner = `error ${e}`; }\n"
     "      if (owner != iPlayer) continue;\n"
     "      const e = counts[kind] ??= [0, 0];\n"
     "      e[0]++;\n"
     "      try { if (GE.getModifierActive(id)) e[1]++; } catch (e2) {}\n"
     "    }\n"
     "    console.log(`[CA-CHECK][GATEMODS] ${JSON.stringify({ id: iPlayer, counts })}`);\n"
     "  } catch (e) {\n"
     "    console.log(`[CA-CHECK][GEPROBE] error ${e}`);\n"
     "  }\n"
     "}\n"
     "function caShadowCounts(iPlayer) {\n"),
    # Check record (design goal 1, old resources stay): resource plots per type, map-wide, after the load
    # ('before', ahead of the map steps) and after the whole transition step ('after'). iterate.py compares
    # them with the age end's RESOURCES record (UI). Island plots are counted apart: the base game's
    # Exploration step (replaceIslandResources, MapIslandBehavior) replaces island resources with treasure
    # resources, 1 to 18 plots in 95 earlier runs.
    ("function caShadowCounts(iPlayer) {\n",
     "function caLogResources(when) {\n"
     "  try {\n"
     "    const counts = new Map();\n"
     "    const w = GameplayMap.getGridWidth(), h = GameplayMap.getGridHeight();\n"
     "    for (let y = 0; y < h; y++) {\n"
     "      for (let x = 0; x < w; x++) {\n"
     "        const r = GameplayMap.getResourceType(x, y);\n"
     "        if (r === ResourceTypes.NO_RESOURCE) continue;\n"
     "        const t = (GameInfo.Resources.lookup(r)?.ResourceType ?? `#${r}`).replace(/^RESOURCE_/, '');\n"
     "        const e = counts.get(t) ?? [0, 0];\n"
     "        e[0]++;\n"
     "        if (GameplayMap.hasPlotTag(x, y, PlotTags.PLOT_TAG_ISLAND)) e[1]++;\n"
     "        counts.set(t, e);\n"
     "      }\n"
     "    }\n"
     "    const age = GameInfo.Ages.lookup(Game.age)?.AgeType ?? null;\n"
     "    const list = [...counts].map(([t, [n, island]]) => [t, n, island]).sort((a, b) => (a[0] < b[0] ? -1 : 1));\n"
     "    // Parts of 20 (long lines are cut in the log).\n"
     "    for (let i = 0; i === 0 || i < list.length; i += 20) {\n"
     "      console.log(`[CA-CHECK][RELOADRES] ${JSON.stringify({ when, age, part: i / 20, plots: list.slice(i, i + 20) })}`);\n"
     "    }\n"
     "  } catch (e) {\n"
     "    console.log(`[CA] resource record error: ${e}`);\n"
     "  }\n"
     "}\n"
     "function caShadowCounts(iPlayer) {\n"),
    # Check record (game 1.5.1): the transition loop now takes city-states (minor players) too, and runs the unit
    # steps (positionUnits, with the shadow code above) for them. RELOADMINOR, before the unit steps ('before') and
    # after them ('after'): civ, leader and city names (the same player as at the age end?), tech nodes of the joined
    # tree, units, and shadows. iterate.py minor_players_report() pairs them with the MINORS age-end records.
    ("function caShadowCounts(iPlayer) {\n",
     "function caLogMinor(iPlayer, when) {\n"
     "  try {\n"
     "    const p = Players.get(iPlayer);\n"
     "    if (p == null || p.isMajor) return;\n"
     "    const nodes = { AQ: 0, EX: 0, MO: 0, gateEX: 0, gateMO: 0 };\n"
     "    if (typeof Game.ProgressionTrees?.getNodeState == 'function') {\n"
     "      const S = typeof ProgressionTreeNodeState != 'undefined' ? ProgressionTreeNodeState : null;\n"
     "      for (const n of GameInfo.ProgressionTreeNodes) {\n"
     "        if (n.ProgressionTree != 'TREE_TECHS_AQ') continue;\n"
     "        const s = Game.ProgressionTrees.getNodeState(iPlayer, Database.makeHash(n.ProgressionTreeNodeType));\n"
     "        if (!(S ? (s >= S.NODE_STATE_FULLY_UNLOCKED || s === S.NODE_STATE_UNLOCKED) : s >= 5)) continue;\n"
     "        const t = n.ProgressionTreeNodeType;\n"
     "        if (t == 'NODE_TECH_CA_EXPLORATION_BREAKTHROUGH') nodes.gateEX++;\n"
     "        else if (t == 'NODE_TECH_CA_MODERN_BREAKTHROUGH') nodes.gateMO++;\n"
     "        else if (t.startsWith('NODE_TECH_AQ_')) nodes.AQ++;\n"
     "        else if (t.startsWith('NODE_TECH_EX_')) nodes.EX++;\n"
     "        else if (t.startsWith('NODE_TECH_MO_')) nodes.MO++;\n"
     "      }\n"
     "    } else nodes.unavailable = true;\n"
     "    const all = (p.Units?.getUnitIds() ?? []).map((u) => (GameInfo.Units.lookup(Units.get(u)?.type)?.UnitType ?? '?').replace(/^UNIT_/, '')).sort();\n"
     "    const cityIds = p.Cities?.getCityIds() ?? [];\n"
     "    const rec = { when, age: GameInfo.Ages.lookup(Game.age)?.AgeType ?? null, id: iPlayer,\n"
     "      kind: p.isMinor ? 'cityState' : p.isIndependent ? 'independent' : 'other',\n"
     "      civ: (GameInfo.Civilizations.lookup(p.civilizationType)?.CivilizationType ?? `${p.civilizationType}`).replace(/^CIVILIZATION_/, ''),\n"
     "      leader: (GameInfo.Leaders.lookup(p.leaderType)?.LeaderType ?? `${p.leaderType}`).replace(/^LEADER_/, ''),\n"
     "      nCities: cityIds.length, cities: cityIds.slice(0, 3).map((c) => `${Cities.get(c)?.name ?? '?'}`.replace(/^LOC_CITY_NAME_/, '')),\n"
     "      nodes, nUnits: all.length, units: [...new Set(all)].slice(0, 12) };\n"
     "    if (when == 'before') rec.nShadows = p.Units?.getUnitShadows?.()?.length ?? null;\n"
     "    else rec.shadows = caShadowCounts(iPlayer);\n"
     "    console.log(`[CA-CHECK][RELOADMINOR] ${JSON.stringify(rec)}`);\n"
     "  } catch (e) {\n"
     "    console.log(`[CA] minor record error, player ${iPlayer}: ${e}`);\n"
     "  }\n"
     "}\n"
     "function caShadowCounts(iPlayer) {\n"),
    ("const regressedCities = []; // Continuous Ages: cities stay cities\n",
     "caLogMinor(iPlayer, 'before'); // Continuous Ages check record: a minor player before the unit steps\n"
     "    const regressedCities = []; // Continuous Ages: cities stay cities\n"),
    ("    if (player.isMajor) {\n",
     "    caLogMinor(iPlayer, 'after'); // Continuous Ages check record: a minor player after the unit steps\n"
     "    if (player.isMajor) {\n"),
    ("  doMapUpdates();\n",
     "  caLogResources('before'); // Continuous Ages check record: resource plots after the load\n"
     "  doMapUpdates();\n"),
    ("  }\n}\nfunction removeObsoleteResources(aGeneratedResourceHashes) {\n",
     "  }\n"
     "  caLogResources('after'); // Continuous Ages check record: resource plots after the transition step\n"
     "}\n"
     "function removeObsoleteResources(aGeneratedResourceHashes) {\n"),
    # Check record (a player report of 2026-11-13: units packed in commanders came back unpacked, in the capital):
    # each commander's army and plot, the units in an army, and the shadows of packed units (their plot), before
    # the unit step of the transition ('before') and after it ('after'). iterate.py army_report() reads them.
    ("function caShadowCounts(iPlayer) {\n",
     "var g_caArmyPlots = null;\n"
     "function caLogArmies(iPlayer, when) {\n"
     "  try {\n"
     "    const p = Players.get(iPlayer);\n"
     "    if (p == null || !p.isMajor) return;\n"
     "    const short = (u) => (GameInfo.Units.lookup(u?.type)?.UnitType ?? '?').replace(/^UNIT_/, '');\n"
     "    const at = (l) => `${l?.x},${l?.y}`;\n"
     "    const units = (p.Units?.getUnitIds() ?? []).map((id) => Units.get(id)).filter((u) => u != null);\n"
     "    const cmds = units.filter((u) => u.isCommanderUnit).map((u) => {\n"
     "      const a = Armies.get(u.armyId);\n"
     "      const inArmy = units.filter((v) => v !== u && !v.isCommanderUnit && v.armyId?.id >= 0 && v.armyId?.id == u.armyId?.id);\n"
     "      return { type: short(u), at: at(u.location), count: a?.unitCount ?? null, packed: inArmy.map((v) => short(v)).slice(0, 4) };\n"
     "    });\n"
     "    // 'after': every commander on a plot that had packed shadows (iterate.py army_report compares them), no cut.\n"
     "    g_caArmyPlots ??= new Map();\n"
     "    const plots = g_caArmyPlots.get(iPlayer) ?? new Set();\n"
     "    const listed = when == 'before' ? cmds.slice(0, 4) : cmds.filter((c) => plots.has(c.at));\n"
     "    const rec = { when, age: GameInfo.Ages.lookup(Game.age)?.AgeType ?? null, id: iPlayer, commanders: listed, nCommanders: cmds.length };\n"
     "    if (when == 'before') {\n"
     "      const sh = {};\n"
     "      const tags = {};\n"
     "      const ms = {};\n"
     "      const names = caHashNames();\n"
     "      for (const s of p.Units?.getUnitShadows?.() ?? []) {\n"
     "        if (s.isInCommander) {\n"
     "          sh[at(s.location)] = (sh[at(s.location)] ?? 0) + 1;\n"
     "          (tags[at(s.location)] ??= []).push((names.get(s.tagHash) ?? '?').replace(/^UNIT_CLASS_/, ''));\n"
     "        } else ms[at(s.location)] = (ms[at(s.location)] ?? 0) + 1;\n"
     "      }\n"
     "      g_caArmyPlots.set(iPlayer, new Set(Object.keys(sh)));\n"
     "      rec.armyShadows = sh;\n"
     "      rec.armyTags = Object.fromEntries(Object.entries(tags).map(([k, v]) => [k, v.sort().join(',')]));\n"
     "      // Information for a test game (a line longer than about 1000 characters is cut in the log): the first plots only.\n"
     "      rec.mapShadows = Object.fromEntries(Object.entries(ms).slice(0, 4));\n"
     "      rec.units = units.filter((u) => !u.isCommanderUnit).map((u) => `${short(u)}@${at(u.location)}`).slice(0, 4);\n"
     "    }\n"
     "    if (cmds.length > 0) console.log(`[CA-CHECK][ARMIES] ${JSON.stringify(rec)}`);\n"
     "  } catch (e) {\n"
     "    console.log(`[CA] army record error, player ${iPlayer}: ${e}`);\n"
     "  }\n"
     "}\n"
     "function caShadowCounts(iPlayer) {\n"),
    ("caLogMinor(iPlayer, 'before'); // Continuous Ages check record: a minor player before the unit steps\n",
     "caLogMinor(iPlayer, 'before'); // Continuous Ages check record: a minor player before the unit steps\n"
     "    caLogArmies(iPlayer, 'before'); // Continuous Ages check record: armies before the unit steps\n"),
    # Units packed in a commander stay packed (a player report of 2026-11-13). At the load the game keeps every unit
    # (Unit_TransitionRetains) but takes the packed ones out of their army and puts them in the capital; it leaves a
    # shadow with isInCommander on the commander's plot for each. The base game packs the units that it makes from
    # these shadows; the mod makes none (the unit itself was kept), so nothing was packed (live run
    # 20261124-221155-w1: an army of 2 Warriors came back empty, the Warriors in the capital). For each such shadow,
    # a kept unit of its class that no map shadow explains (a unit on the map has a shadow on its own plot) goes back
    # to the commander's plot and into its army. The base step's own packing looks the army up by the commander's
    # unit id, so this does the packing itself.
    ("          const unit = createUnitFromShadowAtLocation(player, shadow, shadow.location);\n",
     "          const unit = createUnitFromShadowAtLocation(player, shadow, shadow.location);\n"
     "          if (shadow.isInCommander) caRepackKeptUnit(player, shadow, unit); // Continuous Ages: packed units back into their army\n"),
    # The base step's own packing (for the units it made) is left out: caRepackKeptUnit packs them.
    ("          if (unit != null && shadow.isInCommander) {\n",
     "          if (false && unit != null && shadow.isInCommander) { // Continuous Ages: caRepackKeptUnit packs these\n"),
    ("function caShadowCounts(iPlayer) {\n",
     "var g_caRepackArmies = true; // CA_REPACK_ARMIES (false only in the negative-control build --disable-rule army)\n"
     "var g_caArmyPool = null;\n"
     "function caUnitKey(unit) {\n"
     "  const info = GameInfo.Units.lookup(unit.type);\n"
     "  return info ? `${Database.makeHash(info.Domain)},${Database.makeHash(info.CoreClass)},${caClassTag(info.UnitType)}` : null;\n"
     "}\n"
     "// A unit's domain and core class ('dc'), and all its class tags that shadows carry: a unit can have several, and the\n"
     "// game can tag its shadow with any of them (regression set 20261125-022213, human slot: a packed Carrack's shadow\n"
     "// was NAVAL, and caUnitKey, the first tag, did not match).\n"
     "function caUnitTags(unit) {\n"
     "  const info = GameInfo.Units.lookup(unit.type);\n"
     "  if (info == null) return null;\n"
     "  g_caShadowTags ??= new Set(caArray('Unit_ShadowReplacements').map((r) => r.Tag));\n"
     "  const tags = caArray('TypeTags').filter((t) => t.Type == info.UnitType && g_caShadowTags.has(t.Tag)).map((t) => Database.makeHash(t.Tag));\n"
     "  return { dc: `${Database.makeHash(info.Domain)},${Database.makeHash(info.CoreClass)}`, tags: tags.length > 0 ? tags : [0] };\n"
     "}\n"
     "// The kept units that can go back into an army: not a commander, not in an army, and not explained by a shadow\n"
     "// of a unit on the map (a shadow without isInCommander, on the unit's own plot, of the unit's class).\n"
     "// A unit type's production cost (Unit_Costs; the Units table has no cost column), 0 if none.\n"
     "function caUnitCost(type) {\n"
     "  const name = GameInfo.Units.lookup(type)?.UnitType;\n"
     "  return caArray('Unit_Costs').find((r) => r.UnitType == name && r.YieldType == 'YIELD_PRODUCTION')?.Cost ?? 0;\n"
     "}\n"
     "function caArmyPool(player) {\n"
     "  g_caArmyPool ??= new Map();\n"
     "  let pool = g_caArmyPool.get(player.id);\n"
     "  if (pool != null) return pool;\n"
     "  const onMap = new Map();\n"
     "  for (const s of player.Units?.getUnitShadows?.() ?? []) {\n"
     "    if (s.isInCommander) continue;\n"
     "    const k = `${s.location.x},${s.location.y}|${s.domainHash},${s.coreClassHash},${s.tagHash}`;\n"
     "    onMap.set(k, (onMap.get(k) ?? 0) + 1);\n"
     "  }\n"
     "  // The game puts the packed units on a city plot, stacked (more than one unit of one domain and core class on a\n"
     "  // plot, which play does not allow for military units). Rank 0: in such a stack on the capital's plot; 1: in a\n"
     "  // stack elsewhere; 2: alone, and no map shadow explains it; 3 (below): alone on a city's plot. Not taken: a unit\n"
     "  // alone in the field that a map shadow explains. A kept packed unit leaves only its shadow in the army (runs\n"
     "  // 20261124-224126-w1, 232919-w1); a unit converted from the previous civ's unique unit leaves two map shadows.\n"
     "  const free = (player.Units?.getUnitIds() ?? []).map((id) => [id, Units.get(id)]).filter(([, u]) => u != null && !u.isCommanderUnit\n"
     "    // Not in an army: in this context such a unit's army id is 4294967295 (live run 20261124-222646-w1).\n"
     "    && !(u.armyId != null && u.armyId.id >= 0 && u.armyId.id < 4294967295 && Armies.get(u.armyId) != null));\n"
     "  const stack = new Map();\n"
     "  const plotClass = (u, t) => `${u.location.x},${u.location.y}|${t.dc}`;\n"
     "  for (const [, u] of free) { const t = caUnitTags(u); if (t) stack.set(plotClass(u, t), (stack.get(plotClass(u, t)) ?? 0) + 1); }\n"
     "  const capital = (player.Cities?.getCityIds() ?? []).map((c) => Cities.get(c)).find((c) => c?.isCapital)?.location;\n"
     "  pool = [];\n"
     "  for (const [id, u] of free) {\n"
     "    const t = caUnitTags(u);\n"
     "    if (t == null) continue;\n"
     "    // Explained: a map shadow on its plot with one of its tags (each map shadow explains one unit).\n"
     "    const k = t.tags.map((tag) => `${u.location.x},${u.location.y}|${t.dc},${tag}`).find((x) => (onMap.get(x) ?? 0) > 0);\n"
     "    const explained = k != null;\n"
     "    if (explained) onMap.set(k, onMap.get(k) - 1);\n"
     "    const stacked = (stack.get(plotClass(u, t)) ?? 0) > 1;\n"
     "    const onCapital = capital != null && u.location.x == capital.x && u.location.y == capital.y;\n"
     "    // Rank 3: alone on a city's plot, also with a map shadow there. With more cities the game spreads the units it\n"
     "    // takes out of armies over the civ's cities, one each, and a unit it converts (a unique unit of the previous\n"
     "    // or an earlier civ) gets a map shadow on that plot (regression set 20261124-234913 and the replays\n"
     "    // 20261125-013453-w3, 011509-w7: Mamluks as Knights and Coursers in Qajar cities, Medjays as Swordsmen).\n"
     "    const onCity = MapCities.getCity(u.location.x, u.location.y) != null;\n"
     "    const rank = stacked ? (onCapital ? 0 : 1) : !explained ? 2 : onCity ? 3 : -1;\n"
     "    if (rank >= 0) pool.push({ id, dc: t.dc, tags: t.tags, location: u.location, rank, cost: caUnitCost(u.type) });\n"
     "  }\n"
     "  g_caArmyPool.set(player.id, pool);\n"
     "  return pool;\n"
     "}\n"
     "// Can this commander hold units of the domain? A commander holds units of its own domain; aircraft go into the commanders\n"
     "// with an air class (Aerodrome, Squadron, and the Carrier Commander, which is a sea unit).\n"
     "function caHoldsDomain(u, domainHash) {\n"
     "  const info = GameInfo.Units.lookup(u.type);\n"
     "  if (domainHash != Database.makeHash('DOMAIN_AIR')) return Database.makeHash(info?.Domain ?? '') == domainHash;\n"
     "  return caArray('TypeTags').some((t) => t.Type == info?.UnitType && (t.Tag == 'UNIT_CLASS_AERODROME_COMMANDER' || t.Tag == 'UNIT_CLASS_SQUADRON_COMMANDER'));\n"
     "}\n"
     "// For each shadow of a packed unit: the unit that the shadow step made (a removed unique unit's replacement), or else\n"
     "// a kept unit of the pool, goes back into the army of the commander of its domain on the shadow's plot.\n"
     "function caRepackKeptUnit(player, shadow, made) {\n"
     "  if (!g_caRepackArmies) return;\n"
     "  const count = g_caShadows?.get(player.id);\n"
     "  let pool = [];\n"
     "  try {\n"
     "    const at = shadow.location;\n"
     "    const cmds = (player.Units?.getUnitIds() ?? []).map((id) => Units.get(id))\n"
     "      .filter((u) => u != null && u.isCommanderUnit && u.location.x == at.x && u.location.y == at.y && caHoldsDomain(u, shadow.domainHash));\n"
     "    // Two air commanders can be on one plot (a Squadron Commander on an Airfield): the first that has room, a Squadron\n"
     "    // Commander last. It takes aircraft only after its order 'establish base', and a load ends that state: packUnit and\n"
     "    // the rebase order then do nothing (20261227-123527-w2, 125437-w4). So its aircraft go to its plot, and the UI does the\n"
     "    // rest on a human's first turn (caSquadronRebase in ui/ca-civ-age.js). For an AI they stay on the plot; at the turn's end\n"
     "    // the game puts them into another commander with room (125437-w4), or removes them when there is none (135912-w1; the\n"
     "    // same for aircraft in the capital, 140836-w1).\n"
     "    const squadron = (u) => u.isSquadronCommander && GameInfo.Units.lookup(u.type)?.Domain == 'DOMAIN_AIR';\n"
     "    const room = (u) => { const a = Armies.get(u.armyId); return a != null && a.unitCount < a.combatUnitCapacity; };\n"
     "    const cmd = cmds.find((u) => !squadron(u) && room(u)) ?? cmds.find(room) ?? cmds[0];\n"
     "    const army = cmd ? Armies.get(cmd.armyId) : null;\n"
     "    const miss = (why) => { if (count) { count.armyMiss = (count.armyMiss ?? 0) + 1; (count.armyMissWhy ??= []).length < 2 && count.armyMissWhy.push(why); } };\n"
     "    if (army == null || army.unitCount >= army.combatUnitCapacity) {\n"
     "      miss(cmd == null ? 'no commander' : army == null ? 'no army' : `full ${army.unitCount}/${army.combatUnitCapacity}`);\n"
     "      return;\n"
     "    }\n"
     "    let c = made != null ? { id: made } : null;\n"
     "    // Continuous Ages: the kept unit that the shadow plan matched to this army shadow (caShadowPlan, step 2).\n"
     "    const plan = caPlanFor(player);\n"
     "    if (c == null && plan != null) {\n"
     "      const id = plan.pick.get(caShadowKey(shadow))?.shift();\n"
     "      if (id != null) c = { id };\n"
     "    }\n"
     "    if (c == null) {\n"
     "      // A unit of the shadow's class only: another class took the unit of another army (regression set\n"
     "      // 20261124-234913, Persistence: a Horseman for an infantry shadow). Not a unit that the plan gave another army.\n"
     "      const dc = `${shadow.domainHash},${shadow.coreClassHash}`;\n"
     "      const fits = (t) => t != null && t.dc == dc && t.tags.includes(shadow.tagHash) && !plan?.picked?.has(`${t.id?.owner}:${t.id?.id}`);\n"
     "      const dist = (p) => GameplayMap.getPlotDistance(p.location.x, p.location.y, at.x, at.y);\n"
     "      pool = caArmyPool(player);\n"
     "      // In one rank, the stronger unit (higher cost) first, then the nearer one. Nothing on a kept unit tells a unit\n"
     "      // that the game took out of the army from a garrison of the same class on the same plot (live probes\n"
     "      // 20261125-110237-w1, 110433-w1: shadows have no unit id; plot order, health, activity are the same). Players pack\n"
     "      // their stronger units, so a packed Swordsman goes back before a Warrior garrison of the same class.\n"
     "      c = pool.filter(fits).sort((a, b) => (a.rank - b.rank) || (b.cost - a.cost) || (dist(a) - dist(b)))[0];\n"
     "      if (c == null) {\n"
     "        const names = caHashNames();\n"
     "        // The units of the shadow's class, nearest to the commander first: type@plot, distance, army id, map shadow.\n"
     "        const all = (player.Units?.getUnitIds() ?? []).map((id) => Units.get(id)).filter((u) => u && !u.isCommanderUnit && fits(caUnitTags(u)))\n"
     "          .map((u) => [GameplayMap.getPlotDistance(u.location.x, u.location.y, at.x, at.y),\n"
     "            `${(GameInfo.Units.lookup(u.type)?.UnitType ?? '?').slice(5)}@${u.location.x},${u.location.y}/d${GameplayMap.getPlotDistance(u.location.x, u.location.y, at.x, at.y)}/a${u.armyId?.id == 4294967295 ? '-' : u.armyId?.id}${MapCities.getCity(u.location.x, u.location.y) != null ? '/city' : ''}`])\n"
     "          .sort((a, b) => a[0] - b[0]).map((x) => x[1]);\n"
     "        miss(`no unit for ${(names.get(shadow.tagHash) ?? shadow.tagHash + '').replace('UNIT_CLASS_', '')}; pool ${pool.length}; class units ${all.slice(0, 8).join(' ')}`);\n"
     "        return;\n"
     "      }\n"
     "      pool.splice(pool.indexOf(c), 1);\n"
     "    }\n"
     "    // packUnit does nothing for a kept unit until its movement is restored (live runs 20261124-223330-w1 and\n"
     "    // 223625-w1: move then pack, and pack then move, failed; restore, move, pack worked). Each unit has its full\n"
     "    // movement at the new world's first turn anyway.\n"
     "    Units.restoreMovement(c.id);\n"
     "    Units.setLocation(c.id, at);\n"
     "    army.packUnit(c.id);\n"
     "    if (Units.get(c.id)?.armyId?.id == cmd.armyId?.id) { if (count) { if (made != null) count.packedMade = (count.packedMade ?? 0) + 1; else count.repacked = (count.repacked ?? 0) + 1; } }\n"
     "    else if (squadron(cmd)) { if (count) count.toSquadron = (count.toSquadron ?? 0) + 1; }\n"
     "    else miss('pack failed');\n"
     "  } catch (e) {\n"
     "    console.log(`[CA] army repack error, player ${player.id}: ${e}`);\n"
     "  }\n"
     "}\n"
     "function caShadowCounts(iPlayer) {\n"),
    ("    caLogMinor(iPlayer, 'after'); // Continuous Ages check record: a minor player after the unit steps\n",
     "    caLogMinor(iPlayer, 'after'); // Continuous Ages check record: a minor player after the unit steps\n"
     "    caLogArmies(iPlayer, 'after'); // Continuous Ages check record: armies after the unit steps\n"),
    # The shadow plan (2026-12-06): the unit step matches shadows to kept units by plot and army instead of counting two
    # shadows per unique type (lost a packed Medjay, 20261124-232601-w1, and a Keshig, 20261110-141728-w6). Without a unit
    # inventory, caShadowIsKept decides with the plan, or with the 0.8.0 count (caShadowIsKeptByType) after a plan error
    # for that player and in the negative control (build_mod.py --disable-rule shadowplot).
    ("function caShadowCounts(iPlayer) {\n",
     "// Continuous Ages: the shadow plan (which shadows the kept units explain, and which make units), by plot and army.\n"
     "// Up to 0.8.0 the step counted two shadows for every unit of a unique type of the current or previous civ or its base\n"
     "// type; an original Warrior (20261124-232601-w1) or a Ghilman made from a Cuirassier (20261110-141728-w6) leaves one,\n"
     "// and the spare took the shadow of a removed unit (a packed Medjay, a Keshig: lost). Without a unit inventory\n"
     "// (caInventoryRead) the plan decides; the negative control --disable-rule shadowplot keeps the 0.8.0 count\n"
     "// (caShadowIsKeptByType) for that case, and the inventory, when there is one, decides either way.\n"
     "// A shadow has no unit type or id (the engine's UnitShadows table: Domain, CoreClass, Tag, Owner, Plot, IsInCommander,\n"
     "// ActivityType), so the plot is the only link to a unit. Seen in the records: a unit on the map leaves one shadow on its\n"
     "// plot (20261124-224126-w1); a unique unit of the previous civ, kept or converted to its base type, leaves two on its\n"
     "// plot (20261125-011509-w7); a packed unit leaves one shadow in the army (isInCommander, the commander's plot) and none\n"
     "// on the map; a packed unique unit of the previous civ is removed and leaves only that one (20261124-232601-w1).\n"
     "var g_caShadowPlot = true; // CA_SHADOW_PLOT (false only in the negative-control build --disable-rule shadowplot)\n"
     "var g_caPlans = null;\n"
     "var g_caPlanFailed = new Set(); // players whose shadow plan failed: the 0.8.0 count for them, the others go on\n"
     "function caShadowIsKept(player, shadow) {\n"
     "  g_caShadows ??= new Map();\n"
     "  try {\n"
     "    const plan = caUnitsPlan(player);\n"
     "    if (plan.mode == \"inventory\" || (g_caShadowPlot && !g_caPlanFailed.has(player.id))) return caShadowIsKeptByPlan(player, shadow, plan);\n"
     "  } catch (e) {\n"
     "    console.log(`[CA] shadow plan error, player ${player.id}: ${e}`);\n"
     "    g_caPlanFailed.add(player.id);\n"
     "  }\n"
     "  return caShadowIsKeptByType(player, shadow);\n"
     "}\n"
     "// The plan of this player for the repack (null: the 0.8.0 pool alone).\n"
     "function caPlanFor(player) {\n"
     "  const plan = g_caPlans?.get(player.id);\n"
     "  return plan != null && (plan.mode == \"inventory\" || (g_caShadowPlot && !g_caPlanFailed.has(player.id))) ? plan : null;\n"
     "}\n"
     "function caShadowKey(s) {\n"
     "  return `${s.location.x},${s.location.y}|${s.domainHash},${s.coreClassHash},${s.tagHash}|${s.isInCommander ? 1 : 0}`;\n"
     "}\n"
     "// The record of a player's shadow step (SHADOWS detail), made once.\n"
     "function caShadowRecord(player) {\n"
     "  if (!g_caShadows.has(player.id)) g_caShadows.set(player.id, { kept: 0, made: 0, unmatched: {} });\n"
     "  return g_caShadows.get(player.id);\n"
     "}\n"
     "function caUnitsPlan(player) {\n"
     "  g_caShadows ??= new Map();\n"
     "  g_caPlans ??= new Map();\n"
     "  let plan = g_caPlans.get(player.id);\n"
     "  if (plan != null) return plan;\n"
     "  let planError = null;\n"
     "  try {\n"
     "    plan = caShadowPlan(player);\n"
     "  } catch (e) {\n"
     "    // No plan for this player: the 0.8.0 count decides its shadows; the inventory can still make its units (at the\n"
     "    // capital: no shadow is known to be free).\n"
     "    planError = `${e}`;\n"
     "    g_caPlanFailed.add(player.id);\n"
     "    plan = caEmptyPlan();\n"
     "  }\n"
     "  g_caPlans.set(player.id, plan);\n"
     "  const count = caShadowRecord(player);\n"
     "  // The units kept by the load, by inventory class, before any unit is made (UNITSTEP record).\n"
     "  let keptBefore = null;\n"
     "  try { keptBefore = caInventoryNow(player); } catch (e) { keptBefore = null; }\n"
     "  // The unit inventory of the age end, when there is one (caInventoryRead): plan.mode becomes \"inventory\".\n"
     "  if (g_caInventory) {\n"
     "    try {\n"
     "      plan.inv = caInventoryRead(player);\n"
     "      if (plan.inv.counts) caInventoryPlan(player, plan);\n"
     "    } catch (e) {\n"
     "      plan.inv = { why: `read error ${e}` };\n"
     "      plan.mode = \"plan\";\n"
     "      plan.make = new Map();\n"
     "    }\n"
     "  } else plan.inv = { why: \"rule off\" };\n"
     "  count.mode = g_caPlanFailed.has(player.id) && plan.mode != \"inventory\" ? \"type\" : !g_caShadowPlot && plan.mode != \"inventory\" ? \"type\" : plan.mode;\n"
     "  if (plan.n.otherTag) count.otherTag = plan.n.otherTag;\n"
     "  // A short record of its own (the SHADOWS line can be cut by the log at about 1000 characters).\n"
     "  const short = (cls) => `${cls}`.replace(/DOMAIN_|CORE_CLASS_|UNIT_CLASS_/g, \"\");\n"
     "  const kept = keptBefore ? Object.fromEntries([...keptBefore.byClass].slice(0, 20).map(([k, v]) => [short(k), v])) : null;\n"
     "  console.log(`[CA-CHECK][UNITSTEP] ${JSON.stringify({ world: GameInfo.Ages.lookup(Game.age)?.AgeType ?? null, id: player.id,\n"
     "    mode: count.mode, why: plan.inv?.why ?? null, planError, plan: plan.n, kept })}`);\n"
     "  return plan;\n"
     "}\n"
     "function caEmptyPlan() {\n"
     "  return { mode: \"plan\", shadows: [], keep: new Map(), pick: new Map(), picked: new Set(), make: new Map(), removed: [], lastTag: null,\n"
     "    n: { map: 0, army: 0, moved: 0, removedMap: 0, removedArmy: 0, dropped: 0, otherTag: 0 } };\n"
     "}\n"
     "function caShadowIsKeptByPlan(player, shadow, plan) {\n"
     "  const count = caShadowRecord(player);\n"
     "  const k = caShadowKey(shadow);\n"
     "  if (plan.mode == \"inventory\") {\n"
     "    const q = plan.make.get(k);\n"
     "    if (q != null && q.length > 0) {\n"
     "      const item = q.shift();\n"
     "      plan.lastTag = item.tag;\n"
     "      plan.lastType = item.type;\n"
     "      caUnmatched(count, shadow);\n"
     "      return false;\n"
     "    }\n"
     "    count.kept++;\n"
     "    return true;\n"
     "  }\n"
     "  if ((plan.keep.get(k) ?? 0) > 0) {\n"
     "    plan.keep.set(k, plan.keep.get(k) - 1);\n"
     "    count.kept++;\n"
     "    return true;\n"
     "  }\n"
     "  caUnmatched(count, shadow);\n"
     "  return false;\n"
     "}\n"
     "// The class tag that the inventory gave the shadow that is made now (null: caLeftoverTag decides).\n"
     "function caPlannedTag(player) {\n"
     "  const plan = g_caPlans?.get(player.id);\n"
     "  if (plan == null || plan.mode != \"inventory\" || plan.lastTag == null) return null;\n"
     "  const t = plan.lastTag;\n"
     "  plan.lastTag = null;\n"
     "  return t;\n"
     "}\n"
     "// The unit type that the inventory chose for the shadow that is made now (null: the shadow's class decides). Read once,\n"
     "// before caPlannedTag.\n"
     "function caPlannedType(player) {\n"
     "  const plan = g_caPlans?.get(player.id);\n"
     "  if (plan == null || plan.mode != \"inventory\" || plan.lastType == null) return null;\n"
     "  const t = plan.lastType;\n"
     "  plan.lastType = null;\n"
     "  return t;\n"
     "}\n"
     "function caUnmatched(count, shadow) {\n"
     "  const name = caHashNames();\n"
     "  const what = `${name.get(shadow.domainHash)}/${name.get(shadow.coreClassHash)}/${name.get(shadow.tagHash)}${shadow.isInCommander ? \"/army\" : \"\"}`;\n"
     "  count.unmatched[what] = (count.unmatched[what] ?? 0) + 1;\n"
     "  count.made++;\n"
     "}\n"
     "// The shadow plan: 1. map shadows to the kept units on their plot (one each, then a second); 2. army shadows to kept\n"
     "// units that the game took out of an army (no map shadow; or one map shadow on a city plot for a unique type of the\n"
     "// previous civ or its base type); 3. map shadows with no unit on their plot to such a unit left over (moved by the\n"
     "// game); 4. the rest are removed units: one unit for each army shadow, one for each plot and class of map shadows (a\n"
     "// removed unique unit leaves two on its plot: U-DLC-EARLIER, 20261029-204508).\n"
     "function caShadowPlan(player) {\n"
     "  const twoShadows = caDoubleShadowTypes(player, true);\n"
     "  const at = (p) => `${p.x},${p.y}`;\n"
     "  const shadows = (player.Units?.getUnitShadows?.() ?? []).map((s) => ({ s, at: at(s.location), dc: `${s.domainHash},${s.coreClassHash}`, taken: false }));\n"
     "  const units = [];\n"
     "  for (const id of player.Units?.getUnitIds() ?? []) {\n"
     "    const u = Units.get(id);\n"
     "    if (u == null || u.isCommanderUnit) continue;\n"
     "    const t = caUnitTags(u);\n"
     "    if (t == null || (t.tags.length == 1 && t.tags[0] == 0)) continue; // no shadow class: no shadow\n"
     "    units.push({ id, type: GameInfo.Units.lookup(u.type)?.UnitType, at: at(u.location), location: u.location, dc: t.dc,\n"
     "      domain: t.dc.split(\",\")[0], tags: t.tags, map: 0, army: false, cost: caUnitCost(u.type),\n"
     "      onCity: MapCities.getCity(u.location.x, u.location.y) != null });\n"
     "  }\n"
     "  const fit = (u, sh, level) => level == 0 ? u.dc == sh.dc && u.tags.includes(sh.s.tagHash)\n"
     "    : level == 1 ? u.dc == sh.dc && sh.s.tagHash != 0\n"
     "    : u.domain == `${sh.s.domainHash}` && sh.s.tagHash != 0 && u.tags.includes(sh.s.tagHash);\n"
     "  const plan = { mode: \"plan\", shadows, keep: new Map(), pick: new Map(), picked: new Set(), make: new Map(), removed: [], lastTag: null,\n"
     "    n: { map: 0, army: 0, moved: 0, removedMap: 0, removedArmy: 0, dropped: 0, otherTag: 0 } };\n"
     "  const keep = (sh, level, u) => {\n"
     "    sh.taken = true;\n"
     "    const k = caShadowKey(sh.s);\n"
     "    plan.keep.set(k, (plan.keep.get(k) ?? 0) + 1);\n"
     "    if (level > 0) plan.n.otherTag++;\n"
     "    if (u != null && sh.s.isInCommander) {\n"
     "      if (!plan.pick.has(k)) plan.pick.set(k, []);\n"
     "      plan.pick.get(k).push(u.id);\n"
     "      plan.picked.add(`${u.id.owner}:${u.id.id}`);\n"
     "    }\n"
     "  };\n"
     "  const byPlot = new Map();\n"
     "  for (const u of units) { if (!byPlot.has(u.at)) byPlot.set(u.at, []); byPlot.get(u.at).push(u); }\n"
     "  // 1. Map shadows on the units' plots.\n"
     "  for (const level of [0, 1, 2]) for (const cap of [1, 2]) for (const sh of shadows) {\n"
     "    if (sh.taken || sh.s.isInCommander) continue;\n"
     "    const u = (byPlot.get(sh.at) ?? []).find((v) => v.map < cap && fit(v, sh, level));\n"
     "    if (u) { u.map++; plan.n.map++; keep(sh, level, null); }\n"
     "  }\n"
     "  // 2. Army shadows. Rank 0: no map shadow; rank 1: one map shadow on a city plot and a type that leaves two.\n"
     "  const rank = (u) => u.map == 0 ? 0 : (u.map == 1 && u.onCity && twoShadows.has(u.type)) ? 1 : -1;\n"
     "  const dist = (u, s) => GameplayMap.getPlotDistance(u.location.x, u.location.y, s.location.x, s.location.y);\n"
     "  for (const level of [0, 1, 2]) for (const sh of shadows) {\n"
     "    if (sh.taken || !sh.s.isInCommander) continue;\n"
     "    const u = units.filter((v) => !v.army && rank(v) >= 0 && fit(v, sh, level))\n"
     "      .sort((a, b) => (rank(a) - rank(b)) || (b.cost - a.cost) || (dist(a, sh.s) - dist(b, sh.s)))[0];\n"
     "    if (u) { u.army = true; plan.n.army++; keep(sh, level, u); }\n"
     "  }\n"
     "  // 3. Map shadows with no unit on their plot: a unit that no shadow explains yet.\n"
     "  for (const level of [0, 1, 2]) for (const sh of shadows) {\n"
     "    if (sh.taken || sh.s.isInCommander) continue;\n"
     "    const u = units.filter((v) => !v.army && v.map == 0 && fit(v, sh, level)).sort((a, b) => dist(a, sh.s) - dist(b, sh.s))[0];\n"
     "    if (u) { u.army = true; u.map++; plan.n.moved++; keep(sh, level, null); }\n"
     "  }\n"
     "  // 4. Removed units: one unit per army shadow, one per plot and class of map shadows.\n"
     "  const seen = new Set();\n"
     "  for (const sh of shadows) {\n"
     "    if (sh.taken) continue;\n"
     "    if (sh.s.isInCommander) { plan.n.removedArmy++; plan.removed.push(sh); continue; }\n"
     "    const k = `${sh.at}|${sh.dc}`;\n"
     "    if (seen.has(k)) { keep(sh, 0, null); plan.n.dropped++; } else { seen.add(k); plan.n.removedMap++; plan.removed.push(sh); }\n"
     "  }\n"
     "  return plan;\n"
     "}\n"
     "function caShadowCounts(iPlayer) {\n"),
    # The unit inventory (2026-12-06): the UI's record of each player's units at the age end (ui/ca-civ-age.js, narrative
    # tags NARRATIVE_TAG_CA_INV_<unit>, build_mod.py) decides how many units of each class the step makes; the shadows
    # only where. Also a unit that left no shadow (the Mamluk, 20261107-222452-w2). Negative control: build_mod.py
    # --disable-rule inventory (the shadow plan alone).
    ("function caShadowCounts(iPlayer) {\n",
     "// Continuous Ages: the unit inventory. At the age end the UI writes each player's units per type into hidden narrative\n"
     "// tags (ui/ca-civ-age.js, caInventoryRecord; the engine carries narrative tag points across a load in its table\n"
     "// PlayerNarrativeTagPoints). Here the step makes exactly the units missing per class: at a shadow that no kept unit\n"
     "// explains (an army shadow first, so that the repack packs the unit), else at the capital. A unit that left no shadow\n"
     "// (the Mamluk, 20261107-222452-w2) comes back too, and a shadow left over makes nothing (U-TOT-SHADOW, U-DLC-EARLIER).\n"
     "// Without a record (multiplayer, a write that failed, --disable-rule inventory) the shadow plan decides.\n"
     "var g_caInventory = true; // CA_INVENTORY (false only in the negative-control build --disable-rule inventory)\n"
     "var g_caInvClasses = {}; // CA_INV_CLASSES (filled by build_mod.py): unit type -> class, also for types this world lacks\n"
     "var g_caInvBases = {}; // CA_INV_BASES (filled by build_mod.py): unique unit type -> the base type it replaces\n"
     "var CA_INV_PREFIX = \"NARRATIVE_TAG_CA_INV_\";\n"
     "var CA_INV_STAMP = \"NARRATIVE_TAG_CA_INVSTAMP\";\n"
     "var CA_AGES = [\"AGE_ANTIQUITY\", \"AGE_EXPLORATION\", \"AGE_MODERN\"];\n"
     "// The inventory class of a unit type: \"DOMAIN/CORE_CLASS/TAG\" (the first Unit_TransitionShadows row of the type's\n"
     "// domain and core class whose tag the type has, as the engine tags its shadows), \"DOMAIN/COMMANDER\", or\n"
     "// \"DOMAIN/CORE_CLASS/none\". A unique unit takes the class of the base type it replaces (UnitReplaces): the game\n"
     "// converts it to that type at a civ change, and a few have another class (Jaguar Slayer military, Scout support;\n"
     "// Chasqui recon; the build lists them). A type that this world does not define (DLC content of an earlier age) takes\n"
     "// the class that the build wrote. The same function in build_mod.py (inventory_classes) fills g_caInvClasses.\n"
     "var g_caInvClassCache = null;\n"
     "function caInvClass(typeName) {\n"
     "  g_caInvClassCache ??= new Map();\n"
     "  if (g_caInvClassCache.has(typeName)) return g_caInvClassCache.get(typeName);\n"
     "  // The build's class (from the data of every age and DLC, also the UnitReplaces rows that rule 2i deletes); this\n"
     "  // world's data for a type the build did not know.\n"
     "  const base = caInvBase(typeName);\n"
     "  const cls = g_caInvClasses[typeName] ?? (base != null ? caInvOwnClass(base) : null) ?? caInvOwnClass(typeName);\n"
     "  g_caInvClassCache.set(typeName, cls);\n"
     "  return cls;\n"
     "}\n"
     "// The base type that a unique unit replaces (the build's map, then this world's UnitReplaces), or null.\n"
     "function caInvBase(typeName) {\n"
     "  return g_caInvBases[typeName] ?? caArray(\"UnitReplaces\").find((r) => r.CivUniqueUnitType == typeName)?.ReplacesUnitType ?? null;\n"
     "}\n"
     "function caInvOwnClass(typeName) {\n"
     "  const info = GameInfo.Units.lookup(typeName);\n"
     "  if (info == null) return null;\n"
     "  const tags = new Set(caArray(\"TypeTags\").filter((t) => t.Type == typeName).map((t) => t.Tag));\n"
     "  if (tags.has(\"UNIT_CLASS_COMMAND\")) return `${info.Domain}/COMMANDER`;\n"
     "  const row = caArray(\"Unit_TransitionShadows\").find((r) => r.Domain == info.Domain && r.CoreClass == info.CoreClass && tags.has(r.Tag));\n"
     "  return `${info.Domain}/${info.CoreClass}/${row ? row.Tag : \"none\"}`;\n"
     "}\n"
     "// The record the UI wrote at the age end: { counts: Map(unit type -> n), stamp } or { why } when there is none.\n"
     "function caInventoryRead(player) {\n"
     "  const identity = player.Identity;\n"
     "  if (typeof identity?.getNarrativeTagPoints != \"function\") return { why: \"no Identity.getNarrativeTagPoints here\" };\n"
     "  const want = CA_AGES.indexOf(GameInfo.Ages.lookup(Game.age)?.AgeType); // the ending world's index + 1\n"
     "  const stamp = identity.getNarrativeTagPoints(Database.makeHash(CA_INV_STAMP));\n"
     "  if (want < 1 || stamp != want) return { why: `no record for this load (stamp ${stamp}, want ${want})`, stamp };\n"
     "  const counts = new Map();\n"
     "  for (const row of caArray(\"NarrativeTags\")) {\n"
     "    const tag = row.NarrativeTagType;\n"
     "    if (!tag.startsWith(CA_INV_PREFIX)) continue;\n"
     "    const v = identity.getNarrativeTagPoints(Database.makeHash(tag));\n"
     "    if (v > 0) counts.set(`UNIT_${tag.slice(CA_INV_PREFIX.length)}`, v);\n"
     "  }\n"
     "  if (counts.size == 0) return { why: \"empty record\", stamp };\n"
     "  return { counts, stamp };\n"
     "}\n"
     "// The units of a player by inventory class (all units: commanders and units without a shadow class too).\n"
     "function caInventoryNow(player) {\n"
     "  const byClass = new Map(), byType = new Map();\n"
     "  for (const id of player.Units?.getUnitIds() ?? []) {\n"
     "    const t = GameInfo.Units.lookup(Units.get(id)?.type)?.UnitType;\n"
     "    if (t == null) continue;\n"
     "    byType.set(t, (byType.get(t) ?? 0) + 1);\n"
     "    const cls = caInvClass(t);\n"
     "    if (cls != null) byClass.set(cls, (byClass.get(cls) ?? 0) + 1);\n"
     "  }\n"
     "  return { byClass, byType };\n"
     "}\n"
     "function caInventoryExpected(inv) {\n"
     "  const byClass = new Map(), unknown = [];\n"
     "  for (const [t, n] of inv.counts) {\n"
     "    const cls = caInvClass(t);\n"
     "    if (cls == null) { unknown.push(t); continue; }\n"
     "    byClass.set(cls, (byClass.get(cls) ?? 0) + n);\n"
     "  }\n"
     "  return { byClass, unknown };\n"
     "}\n"
     "// The recorded types that the load did not keep: { type -> n }. A kept unit first takes its own recorded type, then a\n"
     "// recorded type of the same base type, which the game converts to it at a civ change (Keshig -> Heavy Archer, a tier-2\n"
     "// Keshig -> Crossbowman, Noyan -> Army Commander). Without that second step, after Mongolia -> Qing both missing ranged\n"
     "// units came back as the first recorded type, a Keshig, so a tier-2 Keshig came back as a Heavy Archer\n"
     "// (20261216-141459-w5).\n"
     "var g_caInvConvert = true; // CA_INV_CONVERT (false only in the negative-control build --disable-rule invconvert)\n"
     "function caInvMissingTypes(counts, byType) {\n"
     "  const left = new Map(counts), extra = new Map();\n"
     "  if (!g_caInvConvert) { for (const [t, n] of byType) if (left.has(t)) left.set(t, left.get(t) - n); return left; }\n"
     "  for (const [t, n] of byType) {\n"
     "    const k = Math.min(left.get(t) ?? 0, n);\n"
     "    if (left.has(t)) left.set(t, left.get(t) - k);\n"
     "    if (n > k) extra.set(t, n - k);\n"
     "  }\n"
     "  const baseOf = (t) => caInvBase(t) ?? t;\n"
     "  for (const [t, n0] of extra) {\n"
     "    let n = n0;\n"
     "    for (const [r, m] of left) {\n"
     "      if (n <= 0) break;\n"
     "      if (m <= 0 || baseOf(r) != baseOf(t)) continue;\n"
     "      const d = Math.min(m, n);\n"
     "      left.set(r, m - d);\n"
     "      n -= d;\n"
     "    }\n"
     "  }\n"
     "  return left;\n"
     "}\n"
     "// Inventory mode: the deficit of each class goes to the shadows that no kept unit explains (army shadows first, then the\n"
     "// map shadows of removed units), first to a shadow of the class, then to one of the same domain and core class (the\n"
     "// engine can tag a removed unique unit's shadow with another class: U-SHADOW-CLASS). The rest is made at the end\n"
     "// (caInventoryFinish), where no shadow is left.\n"
     "function caInventoryPlan(player, plan) {\n"
     "  const exp = caInventoryExpected(plan.inv);\n"
     "  const now = caInventoryNow(player);\n"
     "  const deficit = new Map(), surplus = {};\n"
     "  for (const [cls, n] of exp.byClass) if (n > (now.byClass.get(cls) ?? 0)) deficit.set(cls, n - (now.byClass.get(cls) ?? 0));\n"
     "  for (const [cls, n] of now.byClass) if (n > (exp.byClass.get(cls) ?? 0)) surplus[cls] = n - (exp.byClass.get(cls) ?? 0);\n"
     "  plan.mode = \"inventory\";\n"
     "  plan.invExpected = exp;\n"
     "  plan.invDeficit = Object.fromEntries(deficit);\n"
     "  plan.invSurplus = surplus;\n"
     "  plan.invRestored = [];\n"
     "  const name = caHashNames();\n"
     "  // Commanders first, before the unit step packs units: a lost commander comes back on a plot with army shadows of its\n"
     "  // domain and no commander there (its army's plot), so that its army's units can pack into it; else at the capital.\n"
     "  const types = caInvMissingTypes(plan.inv.counts, now.byType);\n"
     "  // A Carrier Commander (a sea unit) also counts for the air shadows on its plot.\n"
     "  const cmdAt = new Set((player.Units?.getUnitIds() ?? []).map((id) => Units.get(id)).filter((u) => u?.isCommanderUnit)\n"
     "    .flatMap((u) => [GameInfo.Units.lookup(u.type)?.Domain, ...(caHoldsDomain(u, Database.makeHash('DOMAIN_AIR')) ? ['DOMAIN_AIR'] : [])]\n"
     "      .map((d) => `${u.location.x},${u.location.y}|${d}`)));\n"
     "  const armyAt = [...new Map(plan.shadows.filter((sh) => sh.s.isInCommander).map((sh) => [`${sh.at}|${name.get(sh.s.domainHash)}`, sh])).entries()];\n"
     "  // The commander slots of the record (caCmdSlots). Unit ids do not survive the load (20261207-013548-w1: the setup\n"
     "  // Legatus had id16 3 before it and 4 after it, and id16 3 then belonged to another Legatus), so each kept commander\n"
     "  // takes a slot of its domain: of its own type when the civ kept its civ, of any type of the same base commander when\n"
     "  // it changed (the engine converts: Noyan -> Soltan). Level is not a filter: the load can change it (20261207-021218-w1\n"
     "  // and its control 021719-w1: the kept Legatus was level 8 with 60 XP before it and level 9 with 15 XP after it, with\n"
     "  // its two promotions), and every kept commander must take a slot, since the count already counts it as kept. Order:\n"
     "  // the same type, the same promotion bits, the nearest level, the nearest plot, the nearest XP. A base commander\n"
     "  // counts only after a civ change (a converted unique one). The slots left are the lost commanders, given to the\n"
     "  // commanders made here by type.\n"
     "  plan.cmdSlots = caCmdSlots(player);\n"
     "  // The units the load kept (before any is made): the restore hook must change only a unit made here.\n"
     "  plan.keptKeys = new Set((player.Units?.getUnitIds() ?? []).map((id) => `${id.owner}:${id.id}`));\n"
     "  const changed = GameInfo.Civilizations.lookup(player.previousAgeCivilizationType)?.CivilizationType != GameInfo.Civilizations.lookup(player.civilizationType)?.CivilizationType;\n"
     "  const baseCmd = (t) => caInvBase(t) ?? t;\n"
     "  const widthKept = GameplayMap.getGridWidth();\n"
     "  const keptCmds = (player.Units?.getUnitIds() ?? []).map((id) => Units.get(id)).filter((u) => u?.isCommanderUnit)\n"
     "    .map((u) => ({ u, type: GameInfo.Units.lookup(u.type)?.UnitType, sig: caCmdSignature(u) }))\n"
     "    .filter((c) => caInvBase(c.type) != null || changed)\n"
     "    .sort((a, b) => b.sig.level - a.sig.level);\n"
     "  for (const c of keptCmds) {\n"
     "    const fits = plan.cmdSlots.filter((s) => !s.kept && s.naval == c.sig.naval\n"
     "      && (s.type == null || s.type == c.type || (changed && baseCmd(s.type) == baseCmd(c.type))));\n"
     "    const plotDist = (s) => s.plot < 0 ? 999 : GameplayMap.getPlotDistance(s.plot % widthKept, Math.floor(s.plot / widthKept), c.u.location.x, c.u.location.y);\n"
     "    const xpNow = c.u.Experience?.experiencePoints ?? 0;\n"
     "    const sameType = (s) => s.type == c.type ? 0 : 1;\n"
     "    const samePromos = (s) => c.sig.lo == null || (s.lo == c.sig.lo && s.hi == c.sig.hi) ? 0 : 1;\n"
     "    const s = fits.sort((a, b) => (sameType(a) - sameType(b)) || (samePromos(a) - samePromos(b))\n"
     "      || (Math.abs(a.level - c.sig.level) - Math.abs(b.level - c.sig.level)) || (plotDist(a) - plotDist(b))\n"
     "      || (Math.abs(a.xp - xpNow) - Math.abs(b.xp - xpNow)))[0];\n"
     "    if (s) { s.kept = true; s.by = c.type?.replace(/^UNIT_/, \"\") ?? \"kept\"; s.byLevel = c.sig.level; }\n"
     "  }\n"
     "  if (plan.cmdSlots.length) console.log(`[CA-CHECK][CMDSLOTS] ${JSON.stringify({ world: GameInfo.Ages.lookup(Game.age)?.AgeType ?? null, id: player.id,\n"
     "    slots: plan.cmdSlots.map((s) => ({ k: s.k, type: s.type?.replace(/^UNIT_/, \"\") ?? null, level: s.level, promotions: caBits(s.lo) + caBits(s.hi),\n"
     "      keptBy: s.by ?? false, keptLevel: s.byLevel ?? null })) })}`);\n"
     "  const width = GameplayMap.getGridWidth();\n"
     "  for (const [cls, n] of [...deficit]) {\n"
     "    if (!cls.endsWith(\"/COMMANDER\")) continue;\n"
     "    const domain = cls.split(\"/\")[0];\n"
     "    for (let i = 0; i < n; i++) {\n"
     "      const from = [...types].find(([t, m]) => m > 0 && caInvClass(t) == cls)?.[0] ?? null;\n"
     "      if (from != null) types.set(from, types.get(from) - 1);\n"
     "      // A free slot of the recorded type that is missing; else of the same base commander; else of the domain.\n"
     "      const freeSlots = plan.cmdSlots.filter((s) => !s.kept && !s.used && s.naval == (domain == \"DOMAIN_SEA\"));\n"
     "      const slot = freeSlots.find((s) => from != null && s.type == from) ?? freeSlots.find((s) => from != null && s.type != null && baseCmd(s.type) == baseCmd(from))\n"
     "        ?? freeSlots.find((s) => s.type == null) ?? (from == null ? freeSlots[0] : null) ?? null;\n"
     "      if (slot) slot.used = true;\n"
     "      // Its army's plot: the slot's recorded plot when army shadows are there, else a free army plot, else the recorded\n"
     "      // plot, else the capital.\n"
     "      const recAt = slot && slot.plot >= 0 ? `${slot.plot % width},${Math.floor(slot.plot / width)}|${domain}` : null;\n"
     "      const free = armyAt.find(([k]) => k == recAt && !cmdAt.has(k)) ?? armyAt.find(([k]) => k.endsWith(`|${domain}`) && !cmdAt.has(k));\n"
     "      const at = free ? { x: free[1].s.location.x, y: free[1].s.location.y, how: \"armyPlot\" }\n"
     "        : recAt ? { x: slot.plot % width, y: Math.floor(slot.plot / width), how: \"recordedPlot\" } : null;\n"
     "      const made = caInventoryMake(player, cls, from, at, slot);\n"
     "      if (made.how != \"failed\") { deficit.set(cls, deficit.get(cls) - 1); if (free) cmdAt.add(free[0]); }\n"
     "      plan.invRestored.push({ cls, from, ...made });\n"
     "    }\n"
     "  }\n"
     "  const shClass = (s) => `${name.get(s.domainHash)}/${name.get(s.coreClassHash)}/${name.get(s.tagHash) ?? \"none\"}`;\n"
     "  const removed = [...plan.removed].sort((a, b) => (b.s.isInCommander ? 1 : 0) - (a.s.isInCommander ? 1 : 0));\n"
     "  const assign = (sh, cls) => {\n"
     "    const k = caShadowKey(sh.s);\n"
     "    if (!plan.make.has(k)) plan.make.set(k, []);\n"
     "    // The recorded type that is missing (Rome kept its civ, its 2 packed Legions removed: 2 Legions again, run\n"
     "    // 20261206-220620-w1 made Warriors), or the engine's conversion of it; else the shadow's class decides.\n"
     "    const from = [...types].find(([t, m]) => m > 0 && caInvClass(t) == cls)?.[0] ?? null;\n"
     "    if (from != null) types.set(from, types.get(from) - 1);\n"
     "    const type = from != null ? caRestoreType(player, from) : null;\n"
     "    plan.make.get(k).push({ tag: Database.makeHash(cls.split(\"/\")[2]), type });\n"
     "    deficit.set(cls, deficit.get(cls) - 1);\n"
     "    sh.assigned = true;\n"
     "    plan.invRestored.push({ cls, from, type: type != null ? GameInfo.Units.lookup(type)?.UnitType ?? `${type}` : null, at: sh.at,\n"
     "      how: sh.s.isInCommander ? \"armyShadow\" : \"mapShadow\", planned: true });\n"
     "  };\n"
     "  for (const sh of removed) {\n"
     "    const cls = shClass(sh.s);\n"
     "    if ((deficit.get(cls) ?? 0) > 0) assign(sh, cls);\n"
     "  }\n"
     "  for (const sh of removed) {\n"
     "    if (sh.assigned) continue;\n"
     "    const dc = `${name.get(sh.s.domainHash)}/${name.get(sh.s.coreClassHash)}/`;\n"
     "    const cls = [...deficit.keys()].find((c) => c.startsWith(dc) && !c.endsWith(\"/none\") && deficit.get(c) > 0);\n"
     "    if (cls) { assign(sh, cls); plan.n.otherTag++; }\n"
     "  }\n"
     "  plan.invLater = Object.fromEntries([...deficit].filter(([, n]) => n > 0));\n"
     "}\n"
     "// After the unit step of a player: in inventory mode, make each unit still missing (no shadow left for it, or a unit\n"
     "// that could not be made at its shadow) at the capital or another city, then clear the record and log what was done.\n"
     "function caInventoryFinish(iPlayer) {\n"
     "  try {\n"
     "    const player = Players.get(iPlayer);\n"
     "    if (player == null) return;\n"
     "    const plan = caUnitsPlan(player);\n"
     "    const world = GameInfo.Ages.lookup(Game.age)?.AgeType ?? null;\n"
     "    const short = (cls) => `${cls}`.replace(/DOMAIN_|CORE_CLASS_|UNIT_CLASS_/g, \"\");\n"
     "    const shortMap = (m) => Object.fromEntries(Object.entries(m ?? {}).map(([k, v]) => [short(k), v]));\n"
     "    const rec = { world, id: iPlayer, mode: plan.mode, why: plan.inv?.why ?? null, stamp: plan.inv?.stamp ?? null };\n"
     "    if (plan.mode == \"inventory\") {\n"
     "      // The units made at shadows (planned in caInventoryPlan; the shadow step made them) and the commanders made first.\n"
     "      for (const r of plan.invRestored) console.log(`[CA-CHECK][INVRESTORE] ${JSON.stringify({ world, id: iPlayer, ...r, cls: short(r.cls) })}`);\n"
     "      const now = caInventoryNow(player);\n"
     "      const exp = plan.invExpected;\n"
     "      const recordedTypes = caInvMissingTypes(plan.inv.counts, now.byType);\n"
     "      const missingType = (cls) => [...recordedTypes].find(([t, n]) => n > 0 && caInvClass(t) == cls)?.[0] ?? null;\n"
     "      for (const [cls, want] of exp.byClass) {\n"
     "        for (let have = now.byClass.get(cls) ?? 0; have < want; have++) {\n"
     "          const from = missingType(cls);\n"
     "          if (from != null) recordedTypes.set(from, recordedTypes.get(from) - 1);\n"
     "          const made = caInventoryMake(player, cls, from);\n"
     "          plan.invRestored.push({ cls, from, ...made });\n"
     "          console.log(`[CA-CHECK][INVRESTORE] ${JSON.stringify({ world, id: iPlayer, cls: short(cls), from, ...made })}`);\n"
     "        }\n"
     "      }\n"
     "      rec.recorded = [...plan.inv.counts.values()].reduce((a, b) => a + b, 0);\n"
     "      rec.deficit = shortMap(plan.invDeficit);\n"
     "      rec.surplus = shortMap(plan.invSurplus);\n"
     "      rec.atShadows = plan.invRestored.filter((r) => r.planned).length;\n"
     "      rec.later = plan.invRestored.filter((r) => !r.planned).length;\n"
     "      rec.failed = plan.invRestored.filter((r) => r.how == \"failed\").length;\n"
     "      rec.unknownTypes = exp.unknown.slice(0, 5);\n"
     "      rec.cleared = caInventoryClear(player);\n"
     "      try { caCmdFinish(player, plan); } catch (e) { rec.cmdError = `${e}`; }\n"
     "    }\n"
     "    // RELOAD shadows: made = units the shadow step made (also those the inventory placed at a shadow); restored = all\n"
     "    // units the inventory made; restoredLater = those not made at a shadow (commanders first, the rest at the end).\n"
     "    const count = caShadowRecord(player);\n"
     "    count.restored = (plan.invRestored ?? []).filter((r) => r.how != \"failed\").length;\n"
     "    count.restoredLater = (plan.invRestored ?? []).filter((r) => !r.planned && r.how != \"failed\").length;\n"
     "    console.log(`[CA-CHECK][INVENTORY] ${JSON.stringify(rec)}`);\n"
     "  } catch (e) {\n"
     "    console.log(`[CA] inventory error, player ${iPlayer}: ${e}`);\n"
     "  }\n"
     "}\n"
     "// The traits of the player's current civ (a unique type of its own civ).\n"
     "function caOwnTraits(player) {\n"
     "  const civ = GameInfo.Civilizations.lookup(player.civilizationType)?.CivilizationType;\n"
     "  return new Set(caArray(\"CivilizationTraits\").filter((r) => r.CivilizationType == civ).map((r) => r.TraitType));\n"
     "}\n"
     "// The type to make again for a recorded type T that the load lost: T itself when the civ may still have it (a generic\n"
     "// type it can have, a unique unit of its own civ, or one that its build unit gives: a legacy civ's), else what the\n"
     "// engine's conversion gives (the civ's build unit of T's base type, else the base type), if the civ can have that.\n"
     "// null: the class decides (caOwnAgeUnit, the shadow's replacement).\n"
     "function caRestoreType(player, typeName) {\n"
     "  const info = GameInfo.Units.lookup(typeName);\n"
     "  const base = caInvBase(typeName);\n"
     "  if (info != null && caCanHaveUnit(player, typeName)) {\n"
     "    if (info.TraitType == null || caOwnTraits(player).has(info.TraitType)) return typeName;\n"
     "    const build = base != null ? player.Units?.getBuildUnit(base) : null;\n"
     "    if (build != null && GameInfo.Units.lookup(build)?.UnitType == typeName) return typeName;\n"
     "  }\n"
     "  if (base != null && GameInfo.Units.lookup(base) != null) {\n"
     "    const build = player.Units?.getBuildUnit(base);\n"
     "    if (build != null && caCanHaveUnit(player, build)) return build;\n"
     "    if (caCanHaveUnit(player, base)) return base;\n"
     "  }\n"
     "  return null;\n"
     "}\n"
     "// One unit of an inventory class at the plot given (at: {x, y, how}), else at the capital (or another city, or a plot\n"
     "// near one). Returns { how, type, at } or { how: \"failed\", why }.\n"
     "// A civ that kept its civ gets its own unique commander back (Legatus, Hazarapatis: the game removes them at almost\n"
     "// every load of such a civ, Legatus 63 of 64 in the records of 2026-12-06), also an AI civ, without promotions (the\n"
     "// scope the user chose on 2026-12-06). false: the base commander, as for a civ that changed civ.\n"
     "var g_caKeepOwnUniqueCommander = true;\n"
     "function caInventoryMake(player, cls, from, at = null, slot = null) {\n"
     "  const [domain, core, tag] = cls.split(\"/\");\n"
     "  const fromInfo = from != null ? GameInfo.Units.lookup(from) : null;\n"
     "  const base = from != null ? caInvBase(from) : null;\n"
     "  let type = null;\n"
     "  if (core == \"COMMANDER\") {\n"
     "    // A unique commander that the game removed (U-UNIQUE-COMMANDER). Else the build unit of the base commander, which\n"
     "    // the engine converts a kept one to (Noyan -> Army Commander -> Soltan for Qajar), if the civ can have it (a civ\n"
     "    // behind its gate gets no later-age unique commander), else the base commander.\n"
     "    // A recorded type that is not unique is its own base (an Aerodrome Commander is not an Army Commander).\n"
     "    const baseCmd = base ?? (fromInfo != null && !fromInfo.TraitType ? from : domain == \"DOMAIN_SEA\" ? \"UNIT_FLEET_COMMANDER\" : \"UNIT_ARMY_COMMANDER\");\n"
     "    const own = g_caKeepOwnUniqueCommander && fromInfo != null && caOwnTraits(player).has(fromInfo.TraitType);\n"
     "    if (own) type = from;\n"
     "    else {\n"
     "      const build = player.Units?.getBuildUnit(baseCmd);\n"
     "      type = build != null && caCanHaveUnit(player, build) ? build : baseCmd;\n"
     "    }\n"
     "  } else if (tag != \"none\") {\n"
     "    // The recorded type, or the engine's conversion of it (caRestoreType); else the best type of the class.\n"
     "    if (from != null) type = caRestoreType(player, from);\n"
     "    for (const row of type == null ? caArray(\"Unit_ShadowReplacements\") : []) {\n"
     "      if (row.Domain != domain || row.CoreClass != core || row.Tag != tag) continue;\n"
     "      let t = player.Units?.getBuildUnit(row.UnitType);\n"
     "      const shadow = { domainHash: Database.makeHash(domain), coreClassHash: Database.makeHash(core), tagHash: Database.makeHash(tag) };\n"
     "      if (t != null && !caCanHaveUnit(player, t)) t = caOwnAgeUnit(player, shadow);\n"
     "      if (t != null) { type = t; break; }\n"
     "    }\n"
     "    if (type == null) type = caOwnAgeUnit(player, { domainHash: Database.makeHash(domain), coreClassHash: Database.makeHash(core), tagHash: Database.makeHash(tag) });\n"
     "  } else if (from != null) {\n"
     "    // A class with no shadow tag (a trade unit, a civilian): the recorded type, or for a unique unit of another civ (a\n"
     "    // civ that changed civ) its base type, as the engine converts it; the civ's build unit of it if it can have that.\n"
     "    const own = fromInfo != null && (fromInfo.TraitType == null || caOwnTraits(player).has(fromInfo.TraitType));\n"
     "    const want = own ? from : base;\n"
     "    if (want != null && GameInfo.Units.lookup(want) != null) {\n"
     "      const build = player.Units?.getBuildUnit(want);\n"
     "      type = build != null && caCanHaveUnit(player, build) ? build : want;\n"
     "    }\n"
     "  }\n"
     "  if (type == null) return { how: \"failed\", why: `no type for ${cls}` };\n"
     "  const typeName = GameInfo.Units.lookup(type)?.UnitType ?? `${type}`;\n"
     "  for (const loc of [...(at ? [at] : []), ...caInventoryPlaces(player, domain)]) {\n"
     "    const result = Units.create(player.id, { Type: type, Location: loc, Validate: true });\n"
     "    if (result?.Success && result.ID) {\n"
     "      if (core == \"COMMANDER\") caRestoreCommanderPromotions(player, result.ID, from, slot);\n"
     "      return { how: loc.how, type: typeName, at: `${loc.x},${loc.y}` };\n"
     "    }\n"
     "  }\n"
     "  return { how: \"failed\", why: `no plot for ${typeName}` };\n"
     "}\n"
     "// Plots for a restored unit: the capital, the other cities, then plots near them (water plots for sea units).\n"
     "function caInventoryPlaces(player, domain) {\n"
     "  const cities = (player.Cities?.getCityIds() ?? []).map((c) => Cities.get(c)).filter((c) => c != null)\n"
     "    .sort((a, b) => (b.isCapital ? 1 : 0) - (a.isCapital ? 1 : 0));\n"
     "  const out = [];\n"
     "  const sea = domain == \"DOMAIN_SEA\";\n"
     "  if (!sea) for (const c of cities) out.push({ x: c.location.x, y: c.location.y, how: c.isCapital ? \"capital\" : \"city\" });\n"
     "  if (typeof GameplayMap.getPlotIndicesInRadius != \"function\") return out;\n"
     "  for (const c of cities.slice(0, 3)) {\n"
     "    for (const r of [1, 2]) {\n"
     "      for (const i of GameplayMap.getPlotIndicesInRadius(c.location.x, c.location.y, r)) {\n"
     "        const p = GameplayMap.getLocationFromIndex(i);\n"
     "        if (GameplayMap.isWater(p.x, p.y) == sea && !(p.x == c.location.x && p.y == c.location.y)) out.push({ x: p.x, y: p.y, how: \"nearCity\" });\n"
     "      }\n"
     "    }\n"
     "  }\n"
     "  return out.slice(0, 60);\n"
     "}\n"
     "// Commander promotions (ui/ca-civ-age.js writes the slots at the age end: caCommanderSlotValues, the layout there). A\n"
     "// commander that the inventory makes again gets its recorded level and XP back here (Units.changeExperience, which\n"
     "// gives one promotion point per level), before the repack; the local player's UI spends the points on the recorded\n"
     "// promotions on its turn (caCommanderPromotionsApply); an AI spends them itself. Negative control: build_mod.py\n"
     "// --disable-rule cmdpromo (no XP; the slots are cleared).\n"
     "var g_caCmdPromo = true; // CA_CMD_PROMO (false only in the negative-control build --disable-rule cmdpromo)\n"
     "var CA_CMD_SLOTS = 8;\n"
     "// The unique commander types, by their index + 1 in tag A bits 19-22 (0: another type). The same list as in\n"
     "// ui/ca-civ-age.js (CA_CMD_TYPES); a new type goes at the end of both (at most 15).\n"
     "var CA_CMD_TYPES = [\"UNIT_HAZARAPATIS\", \"UNIT_LEGATUS\", \"UNIT_TURTANU\", \"UNIT_BALIK\", \"UNIT_NOYAN\", \"UNIT_BUCCANEER\", \"UNIT_OTTRU\",\n"
     "  \"UNIT_BYEONGSA\", \"UNIT_MWAMI\", \"UNIT_SOLTAN\"];\n"
     "function caCmdTag(k, c) { return `NARRATIVE_TAG_CA_CMD${k}_${c}`; }\n"
     "// The recorded commander slots of a player: [{k, id16, naval, lo, hi, level, points, comm, xp, plot}] (valid ones).\n"
     "function caCmdSlots(player) {\n"
     "  const identity = player.Identity;\n"
     "  const out = [];\n"
     "  if (typeof identity?.getNarrativeTagPoints != \"function\" || GameInfo.NarrativeTags.lookup(caCmdTag(0, \"A\")) == null) return out;\n"
     "  for (let k = 0; k < CA_CMD_SLOTS; k++) {\n"
     "    const v = (c) => identity.getNarrativeTagPoints(Database.makeHash(caCmdTag(k, c))) ?? 0;\n"
     "    const a = v(\"A\");\n"
     "    if (!(Math.floor(a / 2 ** 17) & 1)) continue;\n"
     "    const c = v(\"C\");\n"
     "    out.push({ k, id16: a % 2 ** 16, type: CA_CMD_TYPES[Math.floor(a / 2 ** 19) % 16 - 1] ?? null,\n"
     "      naval: (Math.floor(a / 2 ** 16) & 1) == 1, lo: v(\"B\"), hi: c % 2 ** 12, level: Math.floor(c / 2 ** 12) % 64,\n"
     "      points: Math.floor(c / 2 ** 18) % 8, comm: Math.floor(c / 2 ** 21) % 4, xp: v(\"D\"), plot: v(\"E\") - 1 });\n"
     "  }\n"
     "  return out;\n"
     "}\n"
     "function caBits(n) { let c = 0; for (let x = n; x > 0; x = Math.floor(x / 2)) c += x % 2; return c; }\n"
     "// The ordered (discipline, promotion) list of a promotion class: the record's bit order (as caPromoList in the UI).\n"
     "var g_caPromoLists = null;\n"
     "function caPromoList(promotionClass) {\n"
     "  g_caPromoLists ??= new Map();\n"
     "  if (!g_caPromoLists.has(promotionClass)) {\n"
     "    const disc = new Set(caArray(\"UnitPromotionClassSets\").filter((r) => r.PromotionClassType == promotionClass).map((r) => r.UnitPromotionDisciplineType));\n"
     "    const seen = new Set(), out = [];\n"
     "    for (const r of caArray(\"UnitPromotionDisciplineDetails\")) {\n"
     "      const k = `${r.UnitPromotionDisciplineType}|${r.UnitPromotionType}`;\n"
     "      if (disc.has(r.UnitPromotionDisciplineType) && !seen.has(k)) { seen.add(k); out.push({ d: r.UnitPromotionDisciplineType, p: r.UnitPromotionType }); }\n"
     "    }\n"
     "    g_caPromoLists.set(promotionClass, out);\n"
     "  }\n"
     "  return g_caPromoLists.get(promotionClass);\n"
     "}\n"
     "// A kept commander's level and promotion bits, as the record holds them (lo null when this context cannot read them).\n"
     "function caCmdSignature(u) {\n"
     "  const info = GameInfo.Units.lookup(u.type);\n"
     "  const exp = u.Experience;\n"
     "  const out = { naval: info?.Domain == \"DOMAIN_SEA\", level: Math.min(63, exp?.getLevel ?? 0), lo: null, hi: null };\n"
     "  if (typeof exp?.hasPromotion != \"function\") return out;\n"
     "  out.lo = 0; out.hi = 0;\n"
     "  caPromoList(info?.PromotionClass).forEach((e, i) => {\n"
     "    if (!exp.hasPromotion(e.d, e.p)) return;\n"
     "    if (i < 23) out.lo += 2 ** i; else if (i < 35) out.hi += 2 ** (i - 23);\n"
     "  });\n"
     "  return out;\n"
     "}\n"
     "// The hook for a commander that the inventory made again: its recorded level and XP. Returns true when the level is\n"
     "// back. The CMDRESTORE record is also the probe of Units.changeExperience in this context (before, after, calls).\n"
     "function caRestoreCommanderPromotions(player, unitId, recordedType, slot = null) {\n"
     "  if (!g_caCmdPromo || slot == null) return false;\n"
     "  const exp = () => Units.get(unitId)?.Experience;\n"
     "  const state = () => ({ level: exp()?.getLevel ?? null, xp: exp()?.experiencePoints ?? null, toNext: exp()?.experienceToNextLevel ?? null,\n"
     "    points: exp()?.getStoredPromotionPoints ?? null });\n"
     "  const rec = { world: GameInfo.Ages.lookup(Game.age)?.AgeType ?? null, id: player.id, unit: unitId?.id ?? null, from: recordedType, slot: slot.k,\n"
     "    recorded: { level: slot.level, xp: slot.xp, points: slot.points, promotions: caBits(slot.lo) + caBits(slot.hi) },\n"
     "    api: typeof Units.changeExperience, before: state(), calls: 0 };\n"
     "  // Only the unit made just now (a new commander can start with levels from the civ's effects: \"before\" > 0).\n"
     "  const kept = g_caPlans?.get(player.id)?.keptKeys;\n"
     "  rec.fresh = !(kept?.has(`${unitId?.owner}:${unitId?.id}`) ?? false);\n"
     "  rec.unitType = GameInfo.Units.lookup(Units.get(unitId)?.type)?.UnitType ?? null;\n"
     "  if (!rec.fresh) { rec.ok = false; rec.why = \"not a unit made at this load\"; console.log(`[CA-CHECK][CMDRESTORE] ${JSON.stringify(rec)}`); return false; }\n"
     "  try {\n"
     "    if (typeof Units.changeExperience == \"function\") {\n"
     "      // Up to the recorded level: each call the XP to the next level (the unit's XP rate can make it more), at most 64.\n"
     "      while ((exp()?.getLevel ?? 0) < slot.level && rec.calls < 64) {\n"
     "        const s0 = state();\n"
     "        const need = s0.toNext != null && s0.xp != null ? Math.max(1, s0.toNext - s0.xp) : 50;\n"
     "        Units.changeExperience(unitId, need);\n"
     "        rec.calls++;\n"
     "        const s1 = state();\n"
     "        if (s1.level === s0.level && s1.xp === s0.xp) { rec.stuck = true; break; } // the unit earns no experience\n"
     "      }\n"
     "      const more = slot.xp - (exp()?.experiencePoints ?? 0);\n"
     "      if (more > 0 && !rec.stuck) { Units.changeExperience(unitId, more); rec.calls++; }\n"
     "    }\n"
     "    rec.after = state();\n"
     "    rec.ok = (rec.after.level ?? 0) >= slot.level;\n"
     "    slot.made16 = (unitId?.id ?? 0) % 2 ** 16;\n"
     "  } catch (e) {\n"
     "    rec.error = `${e}`;\n"
     "  }\n"
     "  console.log(`[CA-CHECK][CMDRESTORE] ${JSON.stringify(rec)}`);\n"
     "  return rec.ok === true;\n"
     "}\n"
     "// After the restore: a slot of a commander made again keeps its promotions with the new unit's id and the flag \"to\n"
     "// promote\" (the local player's UI applies them; for an AI the next age end writes the slot again); every other slot is\n"
     "// cleared. With --disable-rule cmdpromo every slot is cleared.\n"
     "function caCmdFinish(player, plan) {\n"
     "  const identity = player.Identity;\n"
     "  if (typeof identity?.changeNarrativeTagPoints != \"function\") return;\n"
     "  const set = (t, want) => { const h = Database.makeHash(t); const now = identity.getNarrativeTagPoints(h) ?? 0; if (now != want) identity.changeNarrativeTagPoints(h, want - now); };\n"
     "  for (const s of plan.cmdSlots ?? []) {\n"
     "    if (g_caCmdPromo && s.used && s.made16 != null) set(caCmdTag(s.k, \"A\"), s.made16 + (s.naval ? 2 ** 16 : 0) + 2 ** 17 + 2 ** 18);\n"
     "    else for (const c of \"ABCDE\") set(caCmdTag(s.k, c), 0);\n"
     "  }\n"
     "}\n"
     "// The record is used once: its counts go back to 0 (the stamp stays; the next age end writes a new one).\n"
     "function caInventoryClear(player) {\n"
     "  const identity = player.Identity;\n"
     "  if (typeof identity?.changeNarrativeTagPoints != \"function\") return \"no Identity.changeNarrativeTagPoints here\";\n"
     "  let left = 0;\n"
     "  for (const row of caArray(\"NarrativeTags\")) {\n"
     "    if (!row.NarrativeTagType.startsWith(CA_INV_PREFIX)) continue;\n"
     "    const h = Database.makeHash(row.NarrativeTagType);\n"
     "    const v = identity.getNarrativeTagPoints(h);\n"
     "    if (v) identity.changeNarrativeTagPoints(h, -v);\n"
     "    if (identity.getNarrativeTagPoints(h)) left++;\n"
     "  }\n"
     "  return left == 0 ? true : `${left} tags not cleared`;\n"
     "}\n"
     "function caShadowCounts(iPlayer) {\n"),
    # The inventory's last step, after the unit step of each player: the units still missing (no shadow for them).
    ("    caLogMinor(iPlayer, 'after'); // Continuous Ages check record: a minor player after the unit steps\n",
     "    caInventoryFinish(iPlayer); // Continuous Ages: the units still missing by the unit inventory, and its records\n"
     "    caLogMinor(iPlayer, 'after'); // Continuous Ages check record: a minor player after the unit steps\n"),
]


def transition_script(game: Path) -> str:
    src = (game / "Base" / "modules" / "base-standard" / "scripts" / "age-transition-post-load.js").read_text(encoding="utf-8")
    for old, new in TRANSITION_EDITS:
        if old not in src:
            raise SystemExit(f"Transition script changed (game patch?): cannot find {old!r}")
        src = src.replace(old, new)
    return 'console.log("[CA] continuous transition script loaded");\n' + src


def text_xml(fast: float | None) -> str:
    name = MOD_NAME if fast is None else f"{MOD_NAME} (FAST TEST: techs at {fast:.0%} cost)"
    return f"""<?xml version="1.0" encoding="utf-8"?>
<Database>
	<EnglishText>
		<Row Tag="LOC_{GATE}_NAME">
			<Text>Exploration Breakthrough</Text>
		</Row>
		<Row Tag="LOC_{GATE}_DESCRIPTION">
			<Text>Your civilization enters the Exploration Age. Opens the Exploration technologies.</Text>
		</Row>
		<Row Tag="LOC_{GATE_MODIFIER}_DESCRIPTION">
			<Text>Enter the Exploration Age. Opens the Exploration technologies.</Text>
		</Row>
		<Row Tag="LOC_MODULE_CONTINUOUS_AGES_TEST1_NAME">
			<Text>{name}</Text>
		</Row>
		<Row Tag="LOC_MODULE_CONTINUOUS_AGES_TEST1_DESCRIPTION">
			<Text>Test build. Loads Exploration content in an Antiquity game, joins the tech trees behind an Exploration Breakthrough, and stops the age from ending.</Text>
		</Row>
	</EnglishText>
</Database>
"""


EFFECTS_XML = f"""<?xml version="1.0" encoding="utf-8"?>
<GameEffects xmlns="GameEffects">
	<!-- Display-only unlock of the Exploration Breakthrough gate. -->
	<Modifier id="{GATE_MODIFIER}" collection="COLLECTION_OWNER" effect="EFFECT_DO_NOTHING">
		<String context="Description">LOC_{GATE_MODIFIER}_DESCRIPTION</String>
	</Modifier>
</GameEffects>
"""


def modinfo_xml(items: list[str], text_items: list[str], ui_items: list[str] = ()) -> str:
    content = "\n".join(f"\t\t\t\t\t<Item>{i}</Item>" for i in items)
    text_content = "\n".join(f"\t\t\t\t\t<Item>{i}</Item>" for i in text_items)
    ui_content = "".join(f"\t\t\t\t\t<Item>{i}</Item>\n" for i in ui_items)
    ui_group = "" if not ui_items else f"""		<ActionGroup id="ca-test1-checks" scope="game" criteria="always">
			<Actions>
				<UIScripts>
{ui_content}				</UIScripts>
			</Actions>
		</ActionGroup>
"""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<Mod id="{MOD_ID}" version="1" xmlns="ModInfo">
	<Properties>
		<Name>LOC_MODULE_CONTINUOUS_AGES_TEST1_NAME</Name>
		<Description>LOC_MODULE_CONTINUOUS_AGES_TEST1_DESCRIPTION</Description>
		<Authors>Continuous Ages project</Authors>
		<AffectsSavedGames>1</AffectsSavedGames>
	</Properties>
	<Dependencies>
		<Mod id="base-standard" title="LOC_MODULE_BASE_STANDARD_NAME" />
	</Dependencies>
	<References>
		<Mod id="age-antiquity" title="LOC_MODULE_AGE_ANTIQUITY_NAME" />
		<Mod id="age-exploration" title="LOC_MODULE_AGE_EXPLORATION_NAME" />
	</References>
	<ActionCriteria>
		<Criteria id="antiquity-age-current">
			<AgeInUse>AGE_ANTIQUITY</AgeInUse>
		</Criteria>
		<Criteria id="always">
			<AlwaysMet></AlwaysMet>
		</Criteria>
	</ActionCriteria>
	<ActionGroups>
		<ActionGroup id="ca-test1-exploration-content" scope="game" criteria="antiquity-age-current">
			<Properties>
				<LoadOrder>100</LoadOrder>
			</Properties>
			<Actions>
				<UpdateDatabase>
{content}
				</UpdateDatabase>
			</Actions>
		</ActionGroup>
		<ActionGroup id="ca-test1-rules" scope="game" criteria="antiquity-age-current">
			<Properties>
				<LoadOrder>200</LoadOrder>
			</Properties>
			<Actions>
				<UpdateDatabase>
					<Item>data/continuous-ages-effects.xml</Item>
					<Item>data/continuous-ages-rules.sql</Item>
				</UpdateDatabase>
			</Actions>
		</ActionGroup>
		<ActionGroup id="ca-test1-exploration-text" scope="game" criteria="antiquity-age-current">
			<Actions>
				<UpdateText>
{text_content}
				</UpdateText>
			</Actions>
		</ActionGroup>
{ui_group}		<ActionGroup id="ca-test1-transition" scope="game" criteria="always">
			<Actions>
				<ImportFiles>
					<Item>scripts/age-transition-post-load.js</Item>
				</ImportFiles>
				<AgeTransitionScripts>
					<Item>scripts/ca-transition-marker.js</Item>
				</AgeTransitionScripts>
			</Actions>
		</ActionGroup>
		<ActionGroup id="ca-test1-text" scope="game" criteria="always">
			<Actions>
				<UpdateText>
					<Item>text/en_us/ContinuousAgesText.xml</Item>
				</UpdateText>
			</Actions>
		</ActionGroup>
		<ActionGroup id="ca-test1-shell-text" scope="shell" criteria="always">
			<Actions>
				<UpdateText>
					<Item>text/en_us/ContinuousAgesText.xml</Item>
				</UpdateText>
			</Actions>
		</ActionGroup>
	</ActionGroups>
</Mod>
"""


def fk_set(sim):
    return {(t, p, tuple(sorted(v.items()))) for t, p, v in sim.foreign_key_violations()}


def validate(game, mods):
    check = c.Simulator(game)
    all_mods = mods + [c.parse_modinfo(OUT / f"{MOD_ID}.modinfo")]
    for path in c.database_items(c.applicable_groups(all_mods, "AGE_ANTIQUITY")):
        check.apply_file(path)
    return check


def prune_dangling(items: list[str], violations, log) -> int:
    """Remove copied rows whose foreign keys point to rows that do not exist."""
    removed = 0
    for item in items:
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
                        log["dangling"].append((item, table, parent, dict(values)))
            if len(tbl_el) == 0:
                root.remove(tbl_el)
        if changed:
            write_xml(root, path)
    return removed


def copy_exploration_text(groups, mods, log) -> list[str]:
    """Copy the English text that loads only in Exploration (for example the Exploration
    tech names), without the keys that an Antiquity game already defines."""
    aq_tags = set()
    for mod, grp in c.applicable_groups(mods, "AGE_ANTIQUITY"):
        for tag, paths in grp.actions:
            if tag == "UpdateText":
                for item in paths:
                    if "en_us" in item and (mod.folder / item).exists():
                        aq_tags |= {el.get("Tag") for el in ET.parse(mod.folder / item).iter() if el.get("Tag")}
    out = []
    for mod, grp in groups:
        for tag, paths in grp.actions:
            if tag != "UpdateText":
                continue
            for item in paths:
                if "en_us" not in item:
                    continue  # other languages: not needed for the test
                if item.rsplit("/", 1)[-1] in TEXT_EXCLUDE:
                    log["skipped"].append((f"{mod.id}:{grp.id}", item, 1))
                    continue
                root = ET.parse(mod.folder / item).getroot()
                dropped = 0
                for table in list(root):
                    for row in list(table):
                        key = row.get("Tag")
                        if key in aq_tags:
                            table.remove(row)
                            dropped += 1
                        elif key:
                            aq_tags.add(key)
                    if len(table) == 0:
                        root.remove(table)
                rel_item = f"text/{mod.id}/{item.split('/', 1)[1] if item.startswith('text/') else item}"
                write_xml(root, OUT / rel_item)
                out.append(rel_item)
                log["text"].append((rel_item, dropped))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--game-dir", type=Path, default=c.DEFAULT_GAME_DIR)
    ap.add_argument("--install", action="store_true", help=f"copy the mod to {MODS_DIR}")
    ap.add_argument("--checks", action="store_true",
                    help="add the in-game check script (checks/ca-checks.js) for autoplay tests")
    ap.add_argument("--age-points", type=int, default=None, metavar="N",
                    help="the age ends at N age-progress points (test of world transitions); default: never")
    ap.add_argument("--fast-test", nargs="?", const=0.1, type=float, metavar="FACTOR",
                    help="multiply all tech costs by FACTOR (default 0.1) to reach the gate quickly")
    args = ap.parse_args()
    if args.fast_test is not None and not 0 < args.fast_test <= 1:
        ap.error("--fast-test FACTOR must be greater than 0 and not more than 1")
    game = args.game_dir

    # Empty the output folder (not delete it: a shell may still have it open).
    OUT.mkdir(parents=True, exist_ok=True)
    for child in OUT.iterdir():
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    # Content comes from the base modules. Conflict checks and validation also
    # load the installed DLC, because an Antiquity game loads it too.
    groups = exploration_only_groups(c.load_base_modules(game))
    mods = c.load_base_modules(game, include_dlc=True)

    baseline = c.simulate(game, "AGE_ANTIQUITY", include_dlc=True)
    baseline_fk = fk_set(baseline)

    # Build the mod against a simulation of the Antiquity game.
    sim = c.simulate(game, "AGE_ANTIQUITY", include_dlc=True)
    log = {"stripped": [], "dropped_rows": [], "dropped_effects": [], "errors": [], "skipped": [],
           "dangling": [], "text": [], "systems": [],
           "system_types": Counter(), "shared_traits": Counter()}
    items = []
    text_items = copy_exploration_text(groups, mods, log)
    for mod, grp in groups:
        for tag, paths in grp.actions:
            if tag == "UpdateText":
                continue  # handled by copy_exploration_text
            if tag != "UpdateDatabase":
                if paths:
                    log["skipped"].append((f"{mod.id}:{grp.id}", tag, len(paths)))
                continue
            for item in paths:
                if excluded(mod.id, item):
                    log["skipped"].append((f"{mod.id}:{grp.id}", item, 1))
                    continue
                rel_item = f"data/{mod.id}/{item}"
                copy_transformed(sim, mod.folder / item, OUT / rel_item, log)
                items.append(rel_item)

    sql, info = rules_sql(sim, args.fast_test, args.age_points)
    baseline_unlocks, baseline_defs, baseline_skipped = baseline_adapter(sim, game)
    sql += adapter_sql(baseline_unlocks, game)
    info["baseline"] = (baseline_unlocks, baseline_skipped)
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    (OUT / "data" / "continuous-ages-rules.sql").write_text(sql, encoding="utf-8")
    effects = ET.fromstring(EFFECTS_XML.split("?>", 1)[1])
    for el in baseline_defs:
        effects.append(el)
    write_xml(effects, OUT / "data" / "continuous-ages-effects.xml")
    (OUT / "text" / "en_us").mkdir(parents=True, exist_ok=True)
    (OUT / "text" / "en_us" / "ContinuousAgesText.xml").write_text(text_xml(args.fast_test), encoding="utf-8")
    (OUT / "scripts").mkdir(parents=True, exist_ok=True)
    (OUT / "scripts" / "age-transition-post-load.js").write_text(transition_script(game), encoding="utf-8")
    (OUT / "scripts" / "ca-transition-marker.js").write_text(
        'console.log("[CA] AgeTransitionScripts item ran");\n', encoding="utf-8")
    ui_items = []
    if args.checks:
        (OUT / "ui").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(__file__).parent / "checks" / "ca-checks.js", OUT / "ui" / "ca-checks.js")
        # Automation test for world transitions; the autoplay suite loads it from the mod folder.
        shutil.copyfile(Path(__file__).parent / "checks" / "ca-automation.js", OUT / "ui" / "ca-automation.js")
        ui_items.append("ui/ca-checks.js")
    (OUT / f"{MOD_ID}.modinfo").write_text(modinfo_xml(items, text_items, ui_items), encoding="utf-8")

    # Validate: load the base modules plus the generated mod, in load order.
    # Copied rows that point to excluded content are removed, then validated again.
    check = validate(game, mods)
    new_fk = sorted(fk_set(check) - baseline_fk)
    for _ in range(8):
        if not new_fk or not prune_dangling(items, [(t, p, v) for t, p, v in new_fk], log):
            break
        check = validate(game, mods)
        new_fk = sorted(fk_set(check) - baseline_fk)
    tree = check.db.execute(
        "SELECT ProgressionTree, COUNT(*) FROM ProgressionTreeNodes WHERE ProgressionTree LIKE 'TREE_TECHS%' "
        "GROUP BY ProgressionTree").fetchall()

    write_report(log, info, check.issues, new_fk, tree, items)
    print(f"Built {OUT}")
    print(f"  files: {len(items)}  stripped ops: {len(log['stripped'])}  dropped rows: {len(log['dropped_rows'])}"
          f"  dropped effects: {len(log['dropped_effects'])}  dangling: {len(log['dangling'])}  errors: {len(log['errors'])}")
    unclassified = {t for _, t, k, _ in log["systems"] if k == "unclassified"}
    print(f"  systems left with their age: {sum(1 for x in log['systems'] if x[2] == 'system')} tables,"
          f" {sum(log['system_types'].values())} types; unclassified tables: {sorted(unclassified) or 'none'}")
    print(f"  validation: {len(check.issues)} load issues, {len(new_fk)} new foreign-key violations")
    print(f"  tech trees: {tree}")
    if args.install:
        dest = MODS_DIR / MOD_ID
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(OUT, dest)
        print(f"Installed to {dest}")


def write_report(log, info, issues, new_fk, tree, items) -> None:
    fast_text = "off" if info["fast"] is None else f"on, all tech costs x {info['fast']:g} (minimum 1)"
    out = [f"# {MOD_NAME}: build report", ""]
    out += ["## Result", "",
            f"- Copied files: {len(items)}",
            f"- Exploration tech nodes joined: {info['ex_nodes']}; gate cost: {info['gate_cost']}",
            f"- Fast test: {fast_text}",
            f"- Gate prerequisites (last Antiquity techs): {', '.join(info['aq_leaves'])}",
            f"- Techs that need the gate (first Exploration techs): {', '.join(info['ex_roots'])}",
            f"- Tech trees after load: {tree}",
            f"- Validation load issues: {len(issues)}",
            f"- New foreign-key violations: {len(new_fk)}", ""]
    if issues:
        out += ["## Validation load issues", ""] + [f"- {i.kind}: {c.rel(Path(i.file))} {i.table}: {i.detail}"
                                                       for i in issues] + [""]
    if new_fk:
        out += ["## New foreign-key violations", ""] + [f"- {t} -> {p}: {dict(v)}" for t, p, v in new_fk] + [""]
    out += ["## Skipped groups and files", ""] + [f"- {g}: {what} ({n})" for g, what, n in log["skipped"]] + [""]
    out += ["## Removed operations (Exploration balance changes)", ""]
    out += [f"- {f} `{t}` {op}: `{x[:200]}`" for f, t, op, x in log["stripped"]] + [""]
    counts = Counter((f, t) for f, t, _ in log["dropped_rows"])
    out += ["## Removed rows (key already exists in Antiquity)", ""]
    out += [f"- {f} `{t}`: {n}" for (f, t), n in sorted(counts.items())] + [""]
    out += ["## Removed GameEffects entries (id already exists)", ""]
    out += [f"- {f} {k} `{i}`" for f, k, i in log["dropped_effects"]] + [""]
    unclassified = sorted({(t, f) for f, t, k, _ in log["systems"] if k == "unclassified"})
    out += ["## Unclassified tables (not loaded; review: content or system?)", ""]
    out += [f"- **{t}** in {f}" for t, f in unclassified] or ["- none"]
    out += [""]
    sys_rows = Counter()
    for f, t, k, n in log["systems"]:
        if k == "system":
            sys_rows[t] += n
    out += ["## System tables left with their age (rows not loaded)", ""]
    out += [f"- {t}: {n}" for t, n in sorted(sys_rows.items())] + [""]
    out += ["## Shared-trait modifiers left with their age (age baselines, not civ abilities)", ""]
    out += [f"- {t}: {n}" for t, n in log["shared_traits"].most_common()] + [""]
    out += ["## System types left with their age (by kind)", ""]
    out += [f"- {k}: {n}" for k, n in log["system_types"].most_common()] + [""]
    unlocks, skipped = info["baseline"]
    out += ["## Adapter: Exploration baseline at the civ's breakthrough", "",
            f"- Granted by the gate (hidden): {', '.join(unlocks)}"]
    out += [f"- Not granted: {m} ({why})" for m, why in skipped] + [""]
    out += ["## Copied Exploration text (keys that Antiquity already defines are removed)", ""]
    out += [f"- {f}: {n} keys removed" for f, n in log["text"]] + [""]
    out += ["## Removed rows (reference to content that is not loaded)", ""]
    out += [f"- {f} `{t}` -> `{p}`: {v}" for f, t, p, v in log["dangling"]] + [""]
    if log["errors"]:
        out += ["## Errors", ""] + [f"- {f} `{t}`: {e}" for f, t, e in log["errors"]] + [""]
    (OUT / "REPORT.md").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
