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

if not hasattr(config, "GRANDLIVE_DO_LESSONS"):
  config.GRANDLIVE_DO_LESSONS = True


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


def _lesson_score(kinds, energy_level):
  if not kinds:
    return 100, "song"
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
  return best_score, best_kind


def _confirm_lesson():
  """Clicks through a confirmation dialog if the game shows one after pressing Learn."""
  for path in ("assets/buttons/confirm_btn.png", "assets/buttons/learn_btn.png", "assets/buttons/ok_btn.png"):
    if device_action.locate_and_click(path, min_search_time=get_secs(1), region_ltrb=constants.SCREEN_MIDDLE_BBOX):
      debug(f"Lesson confirmation clicked: {path}")
      sleep(0.5)
      return True
  return False


def do_lessons(energy_level=None):
  """Buys every affordable lesson, best first. Returns the number of lessons learned."""
  global DEBUG_SAVES_LEFT
  if not config.GRANDLIVE_DO_LESSONS:
    return 0

  device_action.flush_screenshot_cache()
  opened = device_action.locate_and_click(LESSONS_BTN, min_search_time=get_secs(1), region_ltrb=constants.SCREEN_BOTTOM_BBOX)
  if not opened:
    opened = device_action.locate_and_click(LESSONS_BTN_BIG, min_search_time=get_secs(1), region_ltrb=constants.SCREEN_BOTTOM_BBOX)
  if not opened:
    debug("Grand Live: Lessons button not found on the home screen.")
    return 0
  sleep(1.5)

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
    scored = [(_lesson_score(kinds, energy_level), btn) for btn, kinds in lessons]
    scored.sort(key=lambda s: s[0][0], reverse=True)
    (score, kind), (x, y, w, h) = scored[0]
    debug(f"Grand Live lessons: {[(s[0], s[1][:2]) for s in scored]}")

    region = constants.GAME_WINDOW_BBOX
    target = (x + w // 2 + region[0], y + h // 2 + region[1])
    info(f"Grand Live: learning {kind} lesson.")
    device_action.click(target=target, text=f"Grand Live: Learn ({kind})")
    sleep(0.5)
    _confirm_lesson()
    learned += 1
    sleep(1.5)

  _back_to_home()
  if learned:
    info(f"Grand Live: learned {learned} lesson(s) this turn.")
  return learned


def is_live_day():
  return device_action.locate(CONCERT_BTN, min_search_time=get_secs(1), region_ltrb=constants.SCREEN_BOTTOM_BBOX) is not None


def handle_live_day(energy_level=None):
  """Runs a Promotional Live / the Grand Live if this turn is one. Returns True if the live was started."""
  if not is_live_day():
    return False
  info("Grand Live: live day detected.")

  # Last minute lessons can still raise the Hype gauge before going on stage.
  do_lessons(energy_level)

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
