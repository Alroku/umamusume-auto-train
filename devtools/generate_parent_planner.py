"""Builds data/parent_planner.json for the web UI's Parent Planner.

Run from the devtools folder after generate_presets.py:  python generate_parent_planner.py

Uses GameTora's data files (the same ones its compatibility tool loads):
- succession_relation / succession_relation_member (Global): compatibility groups. The UI computes
  affinity from them: two characters share sum(points of groups containing both), a
  trainee-parent-grandparent trio sum(points of groups containing all three).
- character-cards, characters, skills, factors: aptitudes, unique skills and white skill sparks.
Spark recommendations come from each trainee's built-in preset (presets/builtin/index.json).
"""
import json
import os
import re

import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "data", "parent_planner.json")
PRESET_INDEX = os.path.join(ROOT, "presets", "builtin", "index.json")
RACES = os.path.join(ROOT, "data", "races.json")
BASE = "https://gametora.com/data"

GRADES = {"S": 8, "A": 7, "B": 6, "C": 5, "D": 4, "E": 3, "F": 2, "G": 1}
DISTANCES = ["Sprint", "Mile", "Medium", "Long"]
STYLES = ["front", "pace", "late", "end"]
STYLE_NAMES = {"front": "Front Runner", "pace": "Pace Chaser", "late": "Late Surger", "end": "End Closer"}
# Game condition codes: distance_type 1-4 = sprint..long, running_style 1-4 = front..end, ground_type 1 turf 2 dirt
DISTANCE_CODE = {d.lower(): i + 1 for i, d in enumerate(DISTANCES)}
STYLE_CODE = {s: i + 1 for i, s in enumerate(STYLES)}
SURFACE_CODE = {"Turf": 1, "Dirt": 2}

BLUE = {
  "sprint": ["Speed", "Power"],
  "mile": ["Speed", "Power"],
  "medium": ["Speed", "Stamina"],
  "long": ["Stamina", "Speed"],
}
RECOVERY_WEIGHT = {"sprint": 0.25, "mile": 0.4, "medium": 0.7, "long": 1.0}
SPEED_EFFECTS = {21, 22, 27}
ACCEL_EFFECT = 31
RECOVERY_EFFECT = 9


def fetch(session, manifest, key):
  return session.get(f"{BASE}/umamusume/{key}.{manifest[key]}.json", timeout=60).json()


def conditions_of(skill):
  return " | ".join(g.get("condition", "") for g in skill.get("condition_groups", []))


def fits(skill, distance, style, surface):
  """False if the skill only works at another distance, running style or surface."""
  cond = conditions_of(skill)
  for key, wanted in (("distance_type", DISTANCE_CODE[distance]), ("running_style", STYLE_CODE[style]), ("ground_type", SURFACE_CODE[surface])):
    codes = {int(c) for c in re.findall(rf"{key}==(\d)", cond)}
    if codes and wanted not in codes:
      return False
  return True


# Rough share of the field (order_rate, 0 = leading) each running style races in.
STYLE_BAND = {"front": (0, 12), "pace": (12, 50), "late": (45, 75), "end": (70, 100)}


def group_fits_position(cond, style):
  """Uses order / order_rate / distance-to-leader conditions to tell whether a condition can trigger
  for this running style (front runners usually lead, so "not 1st" conditions rarely fire for them)."""
  lo_band, hi_band = STYLE_BAND[style]
  lo, hi = 0, 100
  if re.search(r"distance_diff_top>=?[1-9]", cond):
    lo = max(lo, 15)
  for op, val in re.findall(r"order_rate(<=|>=|<|>)(\d+)", cond):
    val = int(val)
    if op in ("<=", "<"):
      hi = min(hi, val)
    else:
      lo = max(lo, val)
  for op, val in re.findall(r"(?<!_)order(==|<=|>=|<|>)(\d+)", cond):
    val = int(val)
    if op == "==":
      lo, hi = max(lo, (val - 1) * 10), min(hi, val * 10)
    elif op in ("<=", "<"):
      hi = min(hi, val * 10 + 5)
    else:
      lo = max(lo, (val - 1) * 10)
  overlap = min(hi, hi_band) - max(lo, lo_band)
  return overlap >= 0.4 * (hi_band - lo_band)


def position_fits(skill, style):
  groups = [g.get("condition", "") for g in skill.get("condition_groups", [])] or [""]
  return any(group_fits_position(cond, style) for cond in groups)


def is_specific(skill, distance, style, surface):
  cond = conditions_of(skill)
  return (f"distance_type=={DISTANCE_CODE[distance]}" in cond or f"running_style=={STYLE_CODE[style]}" in cond
          or (surface == "Dirt" and "ground_type==2" in cond))


def effect_score(skill, distance, style=None):
  """Best condition group's effect size times duration, relative to a 3 second skill (groups are
  alternative versions, e.g. a stronger one when an extra condition is met). Speed and acceleration
  per 0.1 unit, recovery per 1.5% stamina weighted by how much the distance needs it.
  With a style, groups that can't trigger in that style's position are ignored."""
  best, best_kinds = 0.0, set()
  for group in skill.get("condition_groups", []):
    if style and not group_fits_position(group.get("condition", ""), style):
      continue
    duration = (group.get("base_time") or 30000) / 30000
    score, kinds = 0.0, set()
    for effect in group.get("effects", []):
      value = effect.get("value", 0)
      if value <= 0:
        continue
      if effect["type"] in SPEED_EFFECTS:
        score += value / 1000 * duration
        kinds.add("speed")
      elif effect["type"] == ACCEL_EFFECT:
        score += value / 1000 * duration
        kinds.add("acceleration")
      elif effect["type"] == RECOVERY_EFFECT:
        score += value / 150 * RECOVERY_WEIGHT[distance]
        kinds.add("recovery")
    if score > best:
      best, best_kinds = score, kinds
  return best, best_kinds


def main():
  session = requests.Session()
  manifest = session.get(f"{BASE}/manifests/umamusume.json", timeout=60).json()
  relations = fetch(session, manifest, "en/db-files/succession_relation")
  members = fetch(session, manifest, "en/db-files/succession_relation_member")
  cards = fetch(session, manifest, "character-cards")
  characters = fetch(session, manifest, "characters")
  skills = {s["id"]: s for s in fetch(session, manifest, "skills")}
  factors = fetch(session, manifest, "factors")
  with open(PRESET_INDEX, encoding="utf-8") as f:
    trainee_index = json.load(f)["presets"]
  with open(RACES, encoding="utf-8") as f:
    races = {name: r for year in json.load(f).values() for name, r in year.items()}

  # Characters released on Global (they can be parents or grandparents).
  global_cards = [c for c in cards if c.get("release_en")]
  global_char_ids = {c["char_id"] for c in global_cards}
  char_names = {c["char_id"]: c["name_en"] for c in characters}
  planner_chars = []
  for char_id in sorted(global_char_ids, key=lambda i: char_names.get(i, "")):
    own = sorted([c for c in global_cards if c["char_id"] == char_id], key=lambda c: c["release_en"])
    planner_chars.append({
      "char_id": char_id,
      "name": char_names.get(char_id, str(char_id)),
      "image_url": f"https://gametora.com/images/umamusume/characters/thumb/chara_stand_{char_id}_{own[0]['card_id']}.png",
      "cards": [{"card_id": c["card_id"], "title": c.get("title_en_gl") or c.get("title") or ""} for c in own],
    })

  # Compatibility groups, only Global characters, only groups that can still connect two of them.
  points = {r["relation_type"]: r["relation_point"] for r in relations}
  group_members = {}
  for m in members:
    if m["chara_id"] in global_char_ids:
      group_members.setdefault(m["relation_type"], []).append(m["chara_id"])
  groups = [[points[t], sorted(ids)] for t, ids in sorted(group_members.items()) if len(ids) >= 2 and t in points]

  # Unique skills a parent passes on (their inherited version).
  uniques = []
  for card in global_cards:
    for skill_id in card.get("skills_unique", [])[:1]:
      skill = skills.get(skill_id)
      if skill and skill.get("gene_version"):
        uniques.append((card, skill["gene_version"], skill.get("name_en") or skill.get("enname")))

  # White skill sparks (skill hints passed by parents).
  white = []
  for factor in factors.get("skill", []):
    effect = (factor.get("effects") or [{}])[0]
    skill_ids = effect.get("value_1") or []
    skill = skills.get(skill_ids[0]) if skill_ids else None
    # sparks without a Global name aren't in the Global game yet
    if skill and factor.get("name_en_gl"):
      white.append((factor["name_en_gl"], skill))

  trainees = {}
  for t in trainee_index:
    distance, style, surface = t["archetype"], t["style"], t["surface"]
    apt = t["aptitude"]
    main_distance = distance.capitalize()

    needed, nice = [], []
    if GRADES[apt[main_distance]] < GRADES["A"]:
      needed.append({"spark": main_distance, "why": f"main distance, aptitude {apt[main_distance]}"})
    if GRADES[apt[surface]] < GRADES["A"]:
      needed.append({"spark": surface, "why": f"main surface, aptitude {apt[surface]}"})
    if GRADES[apt[style]] < GRADES["A"]:
      needed.append({"spark": STYLE_NAMES[style], "why": f"running style, aptitude {apt[style]}"})
    seen = {n["spark"] for n in needed}
    for race_name in t["objective_races"]:
      race = races.get(race_name)
      if not race:
        continue
      for spark, grade in ((race["distance"]["type"], apt[race["distance"]["type"]]), (race["terrain"], apt[race["terrain"]])):
        if GRADES["C"] <= GRADES[grade] < GRADES["A"] and spark not in seen:
          needed.append({"spark": spark, "why": f"objective {race_name}, aptitude {grade}"})
          seen.add(spark)
    if apt[main_distance] == "A":
      nice.append({"spark": main_distance, "why": "A to S raises speed at the main distance"})
    if apt[style] == "A":
      nice.append({"spark": STYLE_NAMES[style], "why": "A to S for the running style"})

    green = []
    for card, gene, name in uniques:
      if card["char_id"] == int(str(t["id"])[:4]) or not fits(gene, distance, style, surface) or not position_fits(gene, style):
        continue
      score, kinds = effect_score(gene, distance, style)
      if score <= 0:
        continue
      title = card.get("title_en_gl") or ""
      green.append({"score": round(score, 2), "skill": name, "card_id": card["card_id"], "char_id": card["char_id"],
                    "card": f"{char_names.get(card['char_id'], '')} {title}".strip(),
                    "effect": ", ".join(sorted(kinds)), "desc": gene.get("desc_en", "")})
    green.sort(key=lambda g: -g["score"])

    whites = []
    for name, skill in white:
      if not is_specific(skill, distance, style, surface) or not fits(skill, distance, style, surface) or not position_fits(skill, style):
        continue
      score, kinds = effect_score(skill, distance, style)
      if score <= 0:
        continue
      whites.append({"score": round(score, 2), "skill": name, "effect": ", ".join(sorted(kinds)), "desc": skill.get("desc_en", "")})
    whites.sort(key=lambda w: -w["score"])
    # one entry per skill name (factors exist per star level)
    unique_whites, names = [], set()
    for w in whites:
      if w["skill"] not in names:
        names.add(w["skill"])
        unique_whites.append(w)

    trainees[t["id"]] = {
      "name": t["name"], "char_id": int(str(t["id"])[:4]), "image_url": t["image_url"],
      "archetype": distance, "style": style, "surface": surface, "aptitude": apt,
      "blue": BLUE[distance], "pink_needed": needed, "pink_nice": nice,
      "green": green[:15], "white": unique_whites[:10],
    }

  out = {"generated": trainee_index and __import__("time").strftime("%Y-%m-%d"), "characters": planner_chars,
         "groups": groups, "trainees": trainees}
  with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
  print(f"{len(planner_chars)} Global characters, {len(groups)} compatibility groups, {len(trainees)} trainees -> {OUT}")


if __name__ == "__main__":
  main()
