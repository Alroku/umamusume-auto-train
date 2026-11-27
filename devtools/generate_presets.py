"""Generates one built-in preset per Uma from GameTora data.

Run from the devtools folder:  python generate_presets.py
Writes ../presets/builtin/<card_id>.json and ../presets/builtin/index.json.

Each preset is the config template with these fields derived from the Uma's own data:
- archetype (sprint / mile / medium / long): the longest distance among the Uma's career
  objectives that it has at least B aptitude in, otherwise its best distance aptitude.
  It sets priority_stat order and stat_caps.
- preferred_position: the Uma's best running style aptitude.
- race_schedule: the Uma's career objective races plus G1s on surfaces/distances it has A or S
  aptitude in, keeping at least MIN_TURN_GAP turns between all scheduled races.
- grandlive song lists: ranked for this Uma's stat priority.
These are data-driven starting points, not tested "best" builds.
"""
import json
import os
import re
import time

import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT_DIR = os.path.join(ROOT, "presets", "builtin")
TEMPLATE = os.path.join(ROOT, "config.template.json")
RACES = os.path.join(ROOT, "data", "races.json")
SONGS = os.path.join(ROOT, "data", "grandlive_songs.json")
CHARACTERS = os.path.join(os.path.dirname(__file__), "characters.json")

SETUP_KEYS = ["sleep_time_multiplier", "use_adb", "window_name", "device_id", "ocr_use_gpu", "notifications_enabled",
              "info_notification", "error_notification", "success_notification", "notification_volume", "preset_id"]

GRADES = {"S": 8, "A": 7, "B": 6, "C": 5, "D": 4, "E": 3, "F": 2, "G": 1}
SURFACES = ["Turf", "Dirt"]
DISTANCES = ["Sprint", "Mile", "Medium", "Long"]
STYLES = ["front", "pace", "late", "end"]
# Tie-break when two styles share the best aptitude.
STYLE_TIEBREAK = ["pace", "late", "front", "end"]
YEARS = ["Junior Year", "Classic Year", "Senior Year"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MIN_TURN_GAP = 3

ARCHETYPES = {
  "sprint": {"priority_stat": ["spd", "pwr", "wit", "guts", "sta"],
             "stat_caps": {"spd": 1200, "sta": 400, "pwr": 1000, "guts": 600, "wit": 800}},
  "mile":   {"priority_stat": ["spd", "pwr", "wit", "sta", "guts"],
             "stat_caps": {"spd": 1200, "sta": 600, "pwr": 1000, "guts": 500, "wit": 800}},
  "medium": {"priority_stat": ["spd", "sta", "wit", "pwr", "guts"],
             "stat_caps": {"spd": 1150, "sta": 900, "pwr": 850, "guts": 600, "wit": 900}},
  "long":   {"priority_stat": ["spd", "sta", "wit", "pwr", "guts"],
             "stat_caps": {"spd": 1100, "sta": 1100, "pwr": 800, "guts": 600, "wit": 900}},
}

SONG_STAT_KEYS = {"Speed": "spd", "Stamina": "sta", "Power": "pwr", "Guts": "guts", "Wit": "wit", "Skill Pt": "skill"}
LIVE_KEYS = ["promo_live_1", "promo_live_2", "promo_live_3", "promo_live_4", "grand_live"]
# How many more lives' worth of trainings a permanent training-gain song still has left.
LIVE_REMAINING = [4, 3, 2, 1, 0.5]


def guess_slug(card_id, name):
  """GameTora character URLs are <card id>-<base name slug>, e.g. 101902-agnes-digital."""
  base = re.sub(r"\s*\(.*\)\s*$", "", name).lower()
  base = re.sub(r"[^a-z0-9 -]", "", base)
  return f"{card_id}-" + re.sub(r"[\s-]+", "-", base).strip("-")


def distance_type(meters):
  if meters <= 1400:
    return "Sprint"
  if meters <= 1800:
    return "Mile"
  if meters <= 2400:
    return "Medium"
  return "Long"


def turn_of(year, date):
  half, month = date.split(" ")
  return YEARS.index(year) * 24 + MONTHS.index(month) * 2 + (0 if half == "Early" else 1) + 1


def year_date_of(turn):
  t = turn - 1
  return YEARS[t // 24], f"{'Early' if t % 2 == 0 else 'Late'} {MONTHS[(t % 24) // 2]}"


def aptitudes(raw):
  # GameTora order: turf, dirt, sprint, mile, medium, long, front, pace, late, end
  return {
    "surface": dict(zip(SURFACES, raw[0:2])),
    "distance": dict(zip(DISTANCES, raw[2:6])),
    "style": dict(zip(STYLES, raw[6:10])),
  }


def best_style(apt):
  best = max(GRADES[g] for g in apt["style"].values())
  return next(s for s in STYLE_TIEBREAK if GRADES[apt["style"][s]] == best)


def objective_races(objectives, races_by_turn):
  """Specific dated objective races, matched to the bot's race list by date, surface and distance."""
  picked = []
  for obj in objectives:
    if len(obj.get("races") or []) != 1 or not obj.get("turn"):
      continue
    race = obj["races"][0]
    if race.get("grade") == 900:  # Make Debut / maiden races are handled by the bot itself
      continue
    surface = "Turf" if race.get("terrain") == 1 else "Dirt"
    dist = distance_type(race.get("distance", 0))
    candidates = [r for r in races_by_turn.get(obj["turn"], []) if r["terrain"] == surface and r["distance"] == dist]
    if not candidates:
      continue
    if len(candidates) > 1:
      norm = lambda s: re.sub(r"[^a-z]", "", s.lower())
      candidates.sort(key=lambda r: 0 if norm(r["name"])[:6] == norm(race.get("name_en", ""))[:6] else 1)
    picked.append({**candidates[0], "objective": True, "distance_m": race.get("distance", 0)})
  return picked


def archetype_for(apt, objectives_picked):
  """Most common distance among objectives the Uma is A/S in (ties go to the longer one).
  Falls back to B-aptitude objectives, then to the best distance aptitude."""
  for min_grade in ("A", "B"):
    counts = {}
    for r in objectives_picked:
      if GRADES[apt["distance"][r["distance"]]] >= GRADES[min_grade]:
        counts[r["distance"]] = counts.get(r["distance"], 0) + 1
    if counts:
      best = max(counts.values())
      return [d for d in DISTANCES if counts.get(d) == best][-1].lower()
  best = max(GRADES[g] for g in apt["distance"].values())
  return [d for d in DISTANCES if GRADES[apt["distance"][d]] == best][-1].lower()


# Stamina cap needed to win races of this distance when they're longer than the archetype.
STAMINA_FOR_DISTANCE = {"Sprint": 400, "Mile": 600, "Medium": 800, "Long": 950}


def stamina_cap(archetype, apt, objectives_picked):
  """Only objectives the Uma has at least B aptitude for count, e.g. Haru Urara's Arima Kinen
  objective is just to take part, so it shouldn't push her stamina cap up."""
  base = ARCHETYPES[archetype]["stat_caps"]["sta"]
  usable = [r for r in objectives_picked if GRADES[apt["distance"][r["distance"]]] >= GRADES["B"]]
  longest = max((DISTANCES.index(r["distance"]) for r in usable), default=0)
  return max(base, STAMINA_FOR_DISTANCE[DISTANCES[longest]])


def schedule(apt, objective_list, g1_races):
  chosen = sorted(objective_list, key=lambda r: r["turn"])
  taken = [r["turn"] for r in chosen]
  for race in sorted(g1_races, key=lambda r: r["turn"]):
    if GRADES[apt["surface"][race["terrain"]]] < GRADES["A"] or GRADES[apt["distance"][race["distance"]]] < GRADES["A"]:
      continue
    if any(abs(race["turn"] - t) < MIN_TURN_GAP for t in taken):
      continue
    chosen.append(race)
    taken.append(race["turn"])
  chosen.sort(key=lambda r: r["turn"])
  return chosen


def rank_songs(songs, priority_stat):
  weight = {stat: w for stat, w in zip(priority_stat, [1.0, 0.8, 0.6, 0.4, 0.25])}
  weight["skill"] = 0.5
  lists = {}
  for live_index, key in enumerate(LIVE_KEYS):
    pool = [s for s in songs if s["promo_req"] <= min(live_index, 3)]
    scored = []
    for s in pool:
      gain = re.match(r"Training (.+) Gain \+(\d+)", s["effect_1"])
      flat = re.match(r"(.+) \+(\d+)$", s["effect_1"])
      if gain:
        stat = SONG_STAT_KEYS.get(gain.group(1), "")
        score = int(gain.group(2)) * weight.get(stat, 0.3) * LIVE_REMAINING[live_index] * 10
      elif flat:
        stat = SONG_STAT_KEYS.get(flat.group(1), "")
        friendship = re.search(r"\+(\d+)%", s["effect_2"])
        score = int(flat.group(2)) / 22 * weight.get(stat, 0.3) * 6 + (int(friendship.group(1)) if friendship else 0)
      else:
        score = 0
      scored.append((score, s["name"]))
    scored.sort(key=lambda x: -x[0])
    lists[key] = [name for _, name in scored]
  return lists


def main():
  with open(TEMPLATE, encoding="utf-8") as f:
    template = {k: v for k, v in json.load(f).items() if k not in SETUP_KEYS}
  with open(RACES, encoding="utf-8") as f:
    races_data = json.load(f)
  with open(SONGS, encoding="utf-8") as f:
    songs = json.load(f)
  with open(CHARACTERS, encoding="utf-8") as f:
    characters = json.load(f)

  all_races = []
  for year, races in races_data.items():
    for name, r in races.items():
      all_races.append({"name": name, "year": year, "date": r["date"], "grade": r["grade"], "terrain": r["terrain"],
                        "distance": r["distance"]["type"], "turn": turn_of(year, r["date"])})
  races_by_turn = {}
  for r in all_races:
    races_by_turn.setdefault(r["turn"], []).append(r)
  g1_races = [r for r in all_races if r["grade"] == "G1"]

  session = requests.Session()
  list_html = session.get("https://gametora.com/umamusume/characters", timeout=30).text
  build_id = re.search(r'"buildId"\s*:\s*"([^"]+)"', list_html).group(1)
  slugs = {m.split("-")[0]: m for m in set(re.findall(r"/umamusume/characters/(\d+-[a-z0-9-]+)", list_html))}

  os.makedirs(OUT_DIR, exist_ok=True)
  index = []
  for card_id, char in characters.items():
    slug = slugs.get(card_id) or guess_slug(card_id, char["name"])
    url = f"https://gametora.com/_next/data/{build_id}/umamusume/characters/{slug}.json"
    try:
      props = session.get(url, timeout=30).json()["pageProps"]
      item = props["itemData"]
      assert str(item["card_id"]) == str(card_id)
    except Exception as e:
      print(f"skip {card_id} {char.get('name')}: could not load {slug} ({e})")
      continue
    apt = aptitudes(item["aptitude"])
    objectives = objective_races(props.get("objectiveData") or [], races_by_turn)
    archetype = archetype_for(apt, objectives)
    style = best_style(apt)
    races = schedule(apt, objectives, g1_races)
    arch = ARCHETYPES[archetype]

    preset = json.loads(json.dumps(template))
    preset["config_name"] = char["name"]
    preset["priority_stat"] = arch["priority_stat"]
    preset["stat_caps"] = {**arch["stat_caps"], "sta": stamina_cap(archetype, apt, objectives)}
    preset["preferred_position"] = style
    preset["position_selection_enabled"] = True
    preset["enable_positions_by_race"] = False
    preset["positions_by_race"] = {d.lower(): style for d in DISTANCES}
    preset["use_race_schedule"] = True
    preset["race_schedule"] = [{"name": r["name"], "year": r["year"], "date": r["date"]} for r in races]
    preset["grandlive"]["songs_before_live"] = rank_songs(songs, arch["priority_stat"])

    with open(os.path.join(OUT_DIR, f"{card_id}.json"), "w", encoding="utf-8") as f:
      json.dump(preset, f, indent=2, ensure_ascii=False)
      f.write("\n")

    index.append({
      "id": card_id,
      "name": char["name"],
      "image_url": char.get("image_url", ""),
      "archetype": archetype,
      "surface": "Dirt" if GRADES[apt["surface"]["Dirt"]] > GRADES[apt["surface"]["Turf"]] else "Turf",
      "style": style,
      "aptitude": {k: v for group in apt.values() for k, v in group.items()},
      "stat_bonus": dict(zip(["spd", "sta", "pwr", "guts", "wit"], item.get("stat_bonus", []))),
      "objective_races": [r["name"] for r in objectives],
      "extra_g1s": [r["name"] for r in races if not r.get("objective")],
    })
    print(f"{char['name']}: {archetype}, {style}, {len(objectives)} objective + {len(races) - len(objectives)} G1 races")
    time.sleep(0.5)

  index.sort(key=lambda e: e["name"])
  with open(os.path.join(OUT_DIR, "index.json"), "w", encoding="utf-8") as f:
    json.dump({"generated": time.strftime("%Y-%m-%d"), "presets": index}, f, indent=2, ensure_ascii=False)
    f.write("\n")
  print(f"Wrote {len(index)} presets to {OUT_DIR}")


if __name__ == "__main__":
  main()
