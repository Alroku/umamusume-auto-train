# Grand Live / "Our Grand Concert" scenario helpers.
#
# Scenario rules (see gametora.com/umamusume/our-grand-concert):
# - Lessons are bought with performance tokens (Da/Pa/Vo/Vi/Me) from the Lessons button on the home screen.
#   They do not use up the turn, and the list of 3 lessons refreshes after each one, so several can be done per turn.
#   The game only shows the green "Learn" button for lessons that can be afforded ("Reserve" otherwise).
# - Song lessons raise the Hype gauge, 3 songs before a live guarantee a Great Success (raises stat caps).
#   Technique lessons give stats, energy, hints or skill points.
# - Promotional Lives happen every 6 months starting late December of the first year, then the Grand Live.
#   On those turns the home screen shows a Concert button which leads backstage to an ON STAGE button.
#
# Every flow here backs out to the home screen if an expected screen does not show up,
# so a layout difference can only cost a little time, never the turn.

import json
from PIL import Image
from rapidfuzz import fuzz

import core.config as config
import utils.constants as constants
import utils.device_action_wrapper as device_action
from utils.log import info, warning, debug, debug_window
from utils.tools import get_secs, sleep

LESSONS_BTN = "assets/grandlive/lessons_btn.png"
LESSONS_BTN_BIG = "assets/grandlive/lessons_btn_big.png"
LEARN_BTN = "assets/grandlive/learn_song.png"
CONCERT_BTN = "assets/grandlive/concert_btn.png"
ON_STAGE_BTN = "assets/grandlive/on_stage_btn.png"

TECHNIQUE_TEMPLATES = {
  "speed": "assets/grandlive/techniques/speed.png",
  "stamina": "assets/grandlive/techniques/stamina.png",
  "power": "assets/grandlive/techniques/power.png",
  "guts": "assets/grandlive/techniques/guts.png",
  "wit": "assets/grandlive/techniques/wit.png",
  "skill_pts": "assets/grandlive/techniques/skill_pts.png",
  "hint": "assets/grandlive/techniques/hint.png",
  "energy": "assets/grandlive/techniques/energy.png",
}
# technique icon name -> stat key used in config.PRIORITY_STAT
TECHNIQUE_STAT_KEYS = {"speed": "spd", "stamina": "sta", "power": "pwr", "guts": "guts", "wit": "wit"}

MAX_LESSONS_PER_VISIT = 8
LOW_ENERGY_THRESHOLD = 50
# A technique icon belongs to the Learn button below it within this many pixels (1080p space).
ICON_TO_BUTTON_MAX_DISTANCE = 220
# Number of lesson screens saved to logs/images per bot start, to help tune the templates.
DEBUG_SAVES_LEFT = 3

# Dates of the 4 Promotional Lives. Lessons done on a live's own turn still count for that live.
PROMO_LIVE_DATES = ["Junior Year Late Dec", "Classic Year Late Jun", "Classic Year Late Dec", "Senior Year Late Jun"]
LIVE_KEYS = ["promo_live_1", "promo_live_2", "promo_live_3", "promo_live_4", "grand_live"]
SONGS_FOR_FULL_HYPE = 3
SONG_MATCH_MIN_SCORE = 80

with open("data/grandlive_songs.json", "r", encoding="utf-8") as _f:
  SONG_NAMES = [song["name"] for song in json.load(_f)]

# Progress inside the current live period, reset when the next live comes up.
_current_live_index = 0
_songs_this_period = 0


def _settings():
  return getattr(config, "GRANDLIVE", None) or {}


def live_index_for_year(year):
  """0-3 = before Promotional Live 1-4, 4 = before the Grand Live. None if the date can't be placed."""
  if not year:
    return None
  if year not in constants.TIMELINE:
    # Finale turns and anything after the timeline come after the last Promotional Live.
    return 4 if "Finale" in year else None
  idx = constants.TIMELINE.index(year)
  return sum(1 for d in PROMO_LIVE_DATES if constants.TIMELINE.index(d) < idx)


def _update_period(year):
  global _current_live_index, _songs_this_period
  live_index = live_index_for_year(year)
  if live_index is not None and live_index != _current_live_index:
    debug(f"Grand Live: now before {LIVE_KEYS[live_index]}, resetting song count ({_songs_this_period} songs last period).")
    _current_live_index = live_index
    _songs_this_period = 0


def _song_priority_list():
  lists = _settings().get("songs_before_live", {}) or {}
  return list(lists.get(LIVE_KEYS[_current_live_index], []) or [])


def _identify_song(screenshot, band_ltrb):
  """Reads the song title on a lesson card with OCR and matches it to a known song name."""
  from core.ocr import extract_text
  left, top, right, bottom = band_ltrb
  crop = screenshot[top:bottom, left:right]
  if crop.size == 0:
    return None
  img = Image.fromarray(crop)
  img = img.resize((img.width * 2, img.height * 2))
  text = extract_text(img, allowlist="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-!.,'?& ")
  if not text:
    return None
  text_l = text.lower()
  best, best_score = None, 0
  for name in SONG_NAMES:
    score = fuzz.partial_ratio(name.lower(), text_l)
    if score > best_score or (score == best_score and best and len(name) > len(best)):
      best, best_score = name, score
  debug(f"Grand Live lesson OCR: {text!r} -> {best} ({best_score:.0f})")
  return best if best_score >= SONG_MATCH_MIN_SCORE else None


def _back_to_home():
  """Leaves a Grand Live sub screen. Safe to call when already home."""
  device_action.flush_screenshot_cache()
  if device_action.locate_and_click("assets/buttons/back_btn.png", min_search_time=get_secs(1), region_ltrb=constants.SCREEN_BOTTOM_BBOX):
    sleep(0.5)
  elif device_action.locate_and_click("assets/buttons/close_btn.png", min_search_time=get_secs(1)):
    sleep(0.5)
  device_action.flush_screenshot_cache()


def _find_learn_buttons(screenshot):
  boxes = device_action.match_template(LEARN_BTN, screenshot, threshold=0.85)
  return sorted(boxes, key=lambda b: b[1])


def _classify_lessons(screenshot, learn_buttons):
  """Returns a list of (button_box, kinds) where kinds is the set of technique icons in that lesson.
  A lesson with no technique icon is treated as a song lesson."""
  icon_matches = device_action.multi_match_templates(TECHNIQUE_TEMPLATES, screenshot, threshold=0.8)
  lessons = [(btn, set()) for btn in learn_buttons]
  for kind, boxes in icon_matches.items():
    for (ix, iy, iw, ih) in boxes:
      icon_cy = iy + ih // 2
      best, best_dist = None, None
      for i, (btn, _) in enumerate(lessons):
        btn_cy = btn[1] + btn[3] // 2
        dist = btn_cy - icon_cy
        # the icon is drawn left of / above the button in the same lesson card
        if -40 <= dist <= ICON_TO_BUTTON_MAX_DISTANCE and (best_dist is None or dist < best_dist):
          best, best_dist = i, dist
      if best is not None:
        lessons[best][1].add(kind)
  return lessons


def _lesson_score(kinds, energy_level, song_name=None):
  """Returns (score, label). Lessons with a score below 0 are never learned."""
  if not kinds:
    priority_songs = _song_priority_list()
    if song_name and song_name in priority_songs:
      return 200 - priority_songs.index(song_name), f"song: {song_name} (#{priority_songs.index(song_name) + 1} on list)"
    label = f"song: {song_name or 'unknown'} (not on list)"
    if _settings().get("fill_hype_with_any_song", True) and _songs_this_period < SONGS_FOR_FULL_HYPE:
      return 90, label + ", taken to fill Hype"
    return -1, label
  priority = list(getattr(config, "PRIORITY_STAT", []))
  best_score, best_kind = 0, None
  for kind in kinds:
    if kind in TECHNIQUE_STAT_KEYS:
      stat = TECHNIQUE_STAT_KEYS[kind]
      score = 50 - 5 * priority.index(stat) if stat in priority else 20
    elif kind == "energy":
      score = 80 if energy_level is not None and energy_level < LOW_ENERGY_THRESHOLD else 15
    elif kind == "skill_pts":
      score = 30
    elif kind == "hint":
      score = 25
    else:
      score = 10
    if score > best_score:
      best_score, best_kind = score, kind
  return best_score, f"technique: {best_kind}"


def _confirm_lesson():
  """Clicks through a confirmation dialog if the game shows one after pressing Learn."""
  for path in ("assets/buttons/confirm_btn.png", "assets/buttons/learn_btn.png", "assets/buttons/ok_btn.png"):
    if device_action.locate_and_click(path, min_search_time=get_secs(1), region_ltrb=constants.SCREEN_MIDDLE_BBOX):
      debug(f"Lesson confirmation clicked: {path}")
      sleep(0.5)
      return True
  return False


def _card_bands(learn_buttons, screen_width):
  """Area of each lesson card left of / above its Learn button, not overlapping the card above."""
  bands = []
  prev_bottom = 0
  for (x, y, w, h) in learn_buttons:
    top = max(y - ICON_TO_BUTTON_MAX_DISTANCE, prev_bottom + 5)
    bands.append((0, top, min(x + w, screen_width), y + h))
    prev_bottom = y + h
  return bands


def do_lessons(energy_level=None, year=None):
  """Buys every affordable lesson, best first. Returns the number of lessons learned."""
  global DEBUG_SAVES_LEFT, _songs_this_period
  _update_period(year)
  if not _settings().get("do_lessons", True):
    return 0

  device_action.flush_screenshot_cache()
  opened = device_action.locate_and_click(LESSONS_BTN, min_search_time=get_secs(1), region_ltrb=constants.SCREEN_BOTTOM_BBOX)
  if not opened:
    opened = device_action.locate_and_click(LESSONS_BTN_BIG, min_search_time=get_secs(1), region_ltrb=constants.SCREEN_BOTTOM_BBOX)
  if not opened:
    debug("Grand Live: Lessons button not found on the home screen.")
    return 0
  sleep(1.5)
  info(f"Grand Live: lessons before {LIVE_KEYS[_current_live_index]}, {_songs_this_period}/{SONGS_FOR_FULL_HYPE} songs learned so far.")

  learned = 0
  saved_this_visit = False
  for _ in range(MAX_LESSONS_PER_VISIT):
    device_action.flush_screenshot_cache()
    screenshot = device_action.screenshot()
    if not saved_this_visit and DEBUG_SAVES_LEFT > 0:
      debug_window(screenshot, save_name="grandlive_lessons", force_save=True)
      DEBUG_SAVES_LEFT -= 1
      saved_this_visit = True

    learn_buttons = _find_learn_buttons(screenshot)
    if not learn_buttons:
      debug("Grand Live: no affordable lesson (no Learn button).")
      break

    lessons = _classify_lessons(screenshot, learn_buttons)
    bands = _card_bands(learn_buttons, screenshot.shape[1])
    scored = []
    for (btn, kinds), band in zip(lessons, bands):
      song_name = _identify_song(screenshot, band) if not kinds else None
      (score, label) = _lesson_score(kinds, energy_level, song_name)
      scored.append((score, label, btn, not kinds))
    scored.sort(key=lambda s: s[0], reverse=True)
    debug(f"Grand Live lessons: {[(sc, lb) for sc, lb, _, _ in scored]}")

    score, label, (x, y, w, h), is_song = scored[0]
    if score < 0:
      info("Grand Live: only songs that aren't on the list are affordable and Hype is already full, skipping.")
      break

    region = constants.GAME_WINDOW_BBOX
    target = (x + w // 2 + region[0], y + h // 2 + region[1])
    info(f"Grand Live: learning {label}.")
    device_action.click(target=target, text=f"Grand Live: Learn ({label})")
    sleep(0.5)
    _confirm_lesson()
    learned += 1
    if is_song:
      _songs_this_period += 1
    sleep(1.5)

  _back_to_home()
  if learned:
    info(f"Grand Live: learned {learned} lesson(s) this turn, {_songs_this_period} song(s) before this live.")
  return learned


def is_live_day():
  return device_action.locate(CONCERT_BTN, min_search_time=get_secs(1), region_ltrb=constants.SCREEN_BOTTOM_BBOX) is not None


def handle_live_day(energy_level=None, year=None):
  """Runs a Promotional Live / the Grand Live if this turn is one. Returns True if the live was started."""
  if not is_live_day():
    return False
  info("Grand Live: live day detected.")

  # Last minute lessons can still raise the Hype gauge before going on stage.
  do_lessons(energy_level, year)

  if not device_action.locate_and_click(CONCERT_BTN, min_search_time=get_secs(3), region_ltrb=constants.SCREEN_BOTTOM_BBOX):
    warning("Grand Live: Concert button disappeared, continuing with a normal turn.")
    return False
  sleep(1.5)

  on_stage = None
  for _ in range(10):
    device_action.flush_screenshot_cache()
    on_stage = device_action.locate(ON_STAGE_BTN, min_search_time=get_secs(1))
    if on_stage:
      break
    # click through any intro dialogs in between
    if not device_action.locate_and_click("assets/buttons/next_btn.png", min_search_time=get_secs(0.5), region_ltrb=constants.SCREEN_BOTTOM_BBOX):
      device_action.locate_and_click("assets/buttons/ok_btn.png", min_search_time=get_secs(0.5))
  if not on_stage:
    debug_window(device_action.screenshot(), save_name="grandlive_no_on_stage", force_save=True)
    warning("Grand Live: ON STAGE button not found, going back. Please report this with the saved screenshot.")
    _back_to_home()
    return False

  debug_window(device_action.screenshot(), save_name="grandlive_backstage", force_save=True)
  device_action.click(target=on_stage, text="Grand Live: ON STAGE")
  sleep(2)

  # Skip the performance the same way races are skipped. Results screens are then handled by the main loop.
  from core.actions import find_skip_buttons, click_any_button
  for _ in range(6):
    skip_btn, skip_btn_big = find_skip_buttons(get_secs(3))
    if not click_any_button(skip_btn, skip_btn_big):
      break
    sleep(1)
  device_action.flush_screenshot_cache()
  return True
