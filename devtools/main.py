# from deprecated import deprecated
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.common.exceptions import NoSuchElementException, ElementClickInterceptedException, WebDriverException
from selenium.webdriver.remote.webelement import WebElement
import json
import re
import time
import logging
import os
from typing import List, Dict
from difflib import SequenceMatcher
import bisect
import requests
from bs4 import BeautifulSoup, Tag

IS_DELTA = True
DELTA_BACKLOG_COUNT = 5

# Event name patterns that belong to the "After a Race" section.
AFTER_RACE_EVENT_PATTERNS = [
    "Victory! (G1)",
    "Victory! (G2/G3)",
    "Victory! (Pre/OP)",
    "Solid Showing (G1)",
    "Solid Showing (G2/G3)",
    "Solid Showing (Pre/OP)",
    "Defeat (G1)",
    "Defeat (G2/G3)",
    "Defeat (Pre/OP)",
    "Etsuko's Elated Coverage (G1)",
    "Etsuko's Elated Coverage (G2/G3)",
    "Etsuko's Elated Coverage (Pre/OP)",
    "Etsuko's Exhaustive Coverage (G1)",
    "Etsuko's Exhaustive Coverage (G2/G3)",
    "Etsuko's Exhaustive Coverage (Pre/OP)",
]


# Training events shared by every character/card (or copied separately), never scraped per item.
EVENT_IGNORE_PREFIXES = (
    "Failed training",
    "Extra Training",
    "Acupuncture",
    "Victory!",
    "Solid Showing",
    "Defeat",
    "Etsuko's Elated Coverage",
    "Etsuko's Exhaustive Coverage",
)
# Event groups on the page that are not scraped.
EVENT_SKIP_GROUPS = ("Events Without Choices", "After a Race")


def _normalize_text(text: str) -> str:
    return " ".join(text.split())


def _child_divs(element) -> list:
    return [c for c in element.children if isinstance(c, Tag) and c.name == "div"]


def _event_option_text(outcome_div) -> str:
    """Joins the outcome lines of one event choice into a single string."""
    fragments = [_normalize_text(d.get_text(" ")) for d in outcome_div.find_all("div") if not d.find("div")]
    fragments = [f for f in fragments if f]

    # Handle events where it offers random outcomes.
    if fragments and fragments[0] == "Randomly either":
        groups, current_group = [], []
        for fragment in fragments[1:]:
            if fragment == "or":
                groups.append(current_group)
                current_group = []
            else:
                current_group.append(fragment)
        if current_group:
            groups.append(current_group)
        option_text = "Randomly either " + " or ".join(", ".join(g) for g in groups)
    else:
        option_text = ", ".join(fragments)

    return option_text.replace("Wisdom", "Wit")


def parse_training_events(html: str) -> Dict[str, List[str]]:
    """Parses the "Training Events" section of a GameTora character/support page.

    Layout: group header <div> followed by a <div> of <section>s. Each section is
    section > div > [title block with <h3>, content block > [conditions?, choices]],
    and choices > div > rows, where each row is [label (Top/Mid/Bot)?, outcomes].

    Returns:
        A dictionary of event names to their options.
    """
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find("h2", string=lambda s: s and s.strip() == "Training Events")
    if heading is None:
        logging.warning("No \"Training Events\" section found on the page.")
        return {}

    events: Dict[str, List[str]] = {}
    for section in heading.parent.find_all("section"):
        title_tag = section.find("h3")
        if title_tag is None:
            continue

        grid = section.find_parent("div")
        header = grid.find_previous_sibling("div") if grid else None
        if header is not None and _normalize_text(header.get_text(" ")) in EVENT_SKIP_GROUPS:
            continue

        title = _normalize_text(title_tag.get_text(" "))
        for bad in ["(❯) ", "(❯❯) ", "(❯❯❯) ", "(❯❯❯❯) ", "(❯❯❯❯❯) "]:
            title = title.replace(bad, "")
        if title.endswith("Dating starts"):
            title = title[:-len("Dating starts")].rstrip()

        wrapper = _child_divs(section)
        parts = _child_divs(wrapper[0]) if wrapper else []
        if len(parts) < 2:
            continue
        blocks = _child_divs(parts[-1])
        if not blocks:
            continue
        rows = [row for group in _child_divs(blocks[-1]) for row in _child_divs(group)]
        options = [_event_option_text(_child_divs(row)[-1]) for row in rows if _child_divs(row)]
        options = [o for o in options if o]
        if options and title not in events:
            events[title] = options
    return events


def load_after_race_events() -> Dict[str, List[str]]:
    """Load "After a Race" events from characters.json.

    These events are identical across all characters, so we only need to read
    them from the first character's data.

    Returns:
        A dictionary of event names to their options.
    """
    after_race_events: Dict[str, List[str]] = {}

    characters_file = os.path.join(os.path.dirname(__file__), "characters.json")
    if not os.path.exists(characters_file):
        logging.warning("characters.json not found. Cannot load \"After a Race\" events.")
        return after_race_events

    try:
        with open(characters_file, "r", encoding="utf-8") as f:
            characters_data = json.load(f)

        # Get the first character's data only.
        if not characters_data:
            logging.warning("characters.json is empty. Cannot load \"After a Race\" events.")
            return after_race_events

        first_character_events = next(iter(characters_data.values()))

        # Extract only events that match the "After a Race" patterns.
        for event_name, options in first_character_events.items():
            for pattern in AFTER_RACE_EVENT_PATTERNS:
                if event_name.startswith(pattern):
                    after_race_events[event_name] = options
                    break

        logging.info(f"Loaded {len(after_race_events)} \"After a Race\" events from characters.json.")

    except (json.JSONDecodeError, KeyError) as e:
        logging.warning(f"Failed to load \"After a Race\" events from characters.json: {e}")

    return after_race_events


def create_chromedriver():
    """Creates the Chrome driver for scraping.

    Returns:
        The Chrome driver.
    """
    driver = uc.Chrome(version_main=150, headless=True, use_subprocess=True)
    return driver


def calculate_turn_number(date_string: str) -> int:
    """Calculates the turn number for a race based on its date string.

    This function parses race date strings in the format "Senior Class January, Second Half"
    and converts them to turn numbers using the same logic as the Kotlin GameDate.

    Args:
        date_string: The date string to parse (e.g., "Senior Class January, Second Half").

    Returns:
        The calculated turn number for the race.
    """
    if not date_string or date_string.strip() == "":
        logging.warning("Received empty date string, defaulting to Senior Year Early Jan (turn 49).")
        return 49

    # Handle Pre-Debut dates (though they shouldn't appear in race data).
    if "debut" in date_string.lower():
        logging.warning("Pre-Debut date detected in race data, this shouldn't happen.")
        return 1

    # Define mappings for years and months.
    years = {"Junior Class": 1, "Classic Class": 2, "Senior Class": 3}

    months = {
        "January": 1,
        "Jan": 1,
        "February": 2,
        "Feb": 2,
        "March": 3,
        "Mar": 3,
        "April": 4,
        "Apr": 4,
        "May": 5,
        "June": 6,
        "Jun": 6,
        "July": 7,
        "Jul": 7,
        "August": 8,
        "Aug": 8,
        "September": 9,
        "Sep": 9,
        "October": 10,
        "Oct": 10,
        "November": 11,
        "Nov": 11,
        "December": 12,
        "Dec": 12,
    }

    # Parse the date string.
    # Expected format: "Senior Class January, Second Half"
    parts = date_string.strip().split()
    if len(parts) < 3:
        logging.warning(f"Invalid date string format: {date_string}, defaulting to Senior Year Early Jan (turn 49).")
        return 49

    # Extract year part (first two words).
    year_part = f"{parts[0]} {parts[1]}"
    month_part = parts[2].rstrip(",")  # Remove trailing comma if present.

    # Extract phase part (last two words combined).
    phase_part = f"{parts[-2]} {parts[-1]}"  # "First Half" or "Second Half"

    # Find the best match for year using similarity scoring.
    year = years.get(year_part)
    if year is None:
        best_year_score = 0.0
        best_year = 3  # Default to Senior Year.

        for year_key in years.keys():
            score = SequenceMatcher(None, year_part, year_key).ratio()
            if score > best_year_score:
                best_year_score = score
                best_year = years[year_key]

        logging.info(f"Year not found in mapping, using best match: {year_part} -> {best_year}")
        year = best_year

    # Find the best match for month using similarity scoring.
    month = months.get(month_part)
    if month is None:
        best_month_score = 0.0
        best_month = 1  # Default to January.

        for month_key in months.keys():
            score = SequenceMatcher(None, month_part, month_key).ratio()
            if score > best_month_score:
                best_month_score = score
                best_month = months[month_key]

        logging.info(f"Month not found in mapping, using best match: {month_part} -> {best_month}")
        month = best_month

    # Determine phase (Early = First Half, Late = Second Half).
    phase = "Early" if "First" in phase_part else "Late"

    # Calculate the turn number.
    # Each year has 24 turns (12 months x 2 phases each).
    # Each month has 2 turns (Early and Late).
    turn_number = ((year - 1) * 24) + ((month - 1) * 2) + (1 if phase == "Early" else 2)

    return turn_number


class BaseScraper:
    """Base class for scraping data from the website.

    Args:
        url (str): The URL to scrape.
        output_filename (str): The filename to save the scraped data to.
    """

    def __init__(self, url: str, output_filename: str):
        self.url = url
        self.output_filename = output_filename
        self.data = self.load_existing_data()
        self.initial_data_count = len(self.data) if IS_DELTA else 0
        self.cookie_accepted = False

    def safe_click(self, driver: uc.Chrome, element: WebElement, retries: int = 3, delay: float = 0.5):
        """Try clicking an element normally and falls back to JS click if blocked by ads/overlays.

        Args:
            driver (uc.Chrome): The Chrome driver.
            element (WebElement): The web element to interact with.
            retries (int, optional): How many times to retry if intercepted.
            delay (float, optional): Seconds to wait between retries
        """
        for _ in range(retries):
            try:
                element.click()
                return True
            except ElementClickInterceptedException:
                # Fallback to scrolling + JS click.
                try:
                    driver.execute_script("arguments[0].scrollIntoView(true);", element)
                    driver.execute_script("arguments[0].click();", element)
                    return True
                except WebDriverException as _:
                    # If JS click fails, wait a bit and retry.
                    time.sleep(delay)
        return False

    def load_existing_data(self):
        """Loads existing JSON data from the output file if delta scraping is enabled.

        Returns:
            The loaded data dictionary, or an empty dictionary if the file doesn't exist or delta scraping is disabled.
        """
        if not IS_DELTA:
            return {}

        if not os.path.exists(self.output_filename):
            logging.info(f"Output file {self.output_filename} does not exist. Starting with empty data.")
            return {}

        try:
            with open(self.output_filename, "r", encoding="utf-8") as f:
                existing_data = json.load(f)
                logging.info(f"Loaded {len(existing_data)} existing items from {self.output_filename} for delta merge.")
                return existing_data
        except json.JSONDecodeError as e:
            logging.warning(f"Failed to parse existing JSON file {self.output_filename}: {e}. Starting with empty data.")
            return {}
        except Exception as e:
            logging.warning(f"Failed to load existing data from {self.output_filename}: {e}. Starting with empty data.")
            return {}

    def save_data(self):
        """Saves the scraped data to a file."""
        # Sort keys alphabetically to maintain consistent ordering.
        from datetime import datetime
        # Newest → oldest
        self.data = dict(
            sorted(
                self.data.items(),
                key=lambda kv: datetime.strptime(kv[1].get("implemented", "2000-01-01"), "%Y-%m-%d"),
                reverse=True                     # <‑‑ flip the order
            )
        )

        with open(self.output_filename, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=4)

        if IS_DELTA and self.initial_data_count > 0:
            new_or_updated = len(self.data) - self.initial_data_count
            logging.info(
                f"Saved {len(self.data)} items to {self.output_filename} (delta merge: {self.initial_data_count} existing + {new_or_updated} new/updated)."
            )
        else:
            logging.info(f"Saved {len(self.data)} items to {self.output_filename}.")

    def handle_cookie_consent(self, driver: uc.Chrome):
        """Handles the cookie consent.

        Args:
            driver (uc.Chrome): The Chrome driver.
        """
        if not self.cookie_accepted:
            try:
                cookie_consent_button = driver.find_element(By.XPATH, "//button[contains(@class, 'legal_cookie_banner_button')]")
                if cookie_consent_button:
                    cookie_consent_button.click()
                    time.sleep(0.5)
                    self.cookie_accepted = True
                    logging.info("Cookie consent accepted.")
            except NoSuchElementException:
                logging.info("No cookie consent button found.")
                self.cookie_accepted = True

    def handle_ad_banner(self, driver: uc.Chrome, skip=False):
        if not skip:
            try:
                ad_banner_button = driver.find_element(By.XPATH, "//div[contains(@class, 'publift-widget-sticky_footer-button')]")
                if ad_banner_button and ad_banner_button.is_displayed():
                    ad_banner_button.click()
                    time.sleep(0.5)
                    logging.info("Ad banner dismissed.")
                    return True
            except NoSuchElementException:
                logging.info("No ad banner found.")
            return False
        else:
            return True

    def show_common_events(self, driver: uc.Chrome):
        """Ticks the "Show common events" checkbox on a character/support page, if present."""
        try:
            checkbox = driver.find_element(By.XPATH, "//label[.//span[normalize-space()='Show common events']]//input[@type='checkbox']")
            if not checkbox.is_selected():
                label = checkbox.find_element(By.XPATH, "./ancestor::label[1]")
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", label)
                driver.execute_script("arguments[0].click();", label)
                time.sleep(1.5)
        except NoSuchElementException:
            logging.info("No \"Show common events\" toggle found.")

    def process_training_events(self, driver: uc.Chrome, item_name: str, data_dict: Dict[str, List[str]], include_after_race_events: bool = False):
        """Processes the training events for the given item.

        GameTora shows every training event inline as a <section> (title in <h3>, one row per choice),
        grouped under headers such as "Events With Choices". The page is parsed from its HTML so the
        scraper does not depend on the site's generated CSS class names.

        Args:
            driver (uc.Chrome): The Chrome driver.
            item_name (str): The name of the item.
            data_dict (Dict[str, List[str]]): The data dictionary to modify.
            include_after_race_events (bool): Whether to include 'After a Race' events (only for characters).
        """
        self.show_common_events(driver)
        events = parse_training_events(driver.page_source)
        logging.info(f"Found {len(events)} training events with outcomes for {item_name}.")

        if include_after_race_events:
            # These events are identical across all characters, so we copy them from characters.json.
            data_dict.update(self.after_race_events)
            logging.info(f"Copied {len(self.after_race_events)} \"After a Race\" events for {item_name}.")

        for j, (title, options) in enumerate(events.items()):
            if title.startswith(EVENT_IGNORE_PREFIXES):
                logging.info(f"Training event {title} ({j + 1}/{len(events)}) is ignored. Skipping this...")
                continue
            if title in data_dict:
                logging.info(f"Training event {title} ({j + 1}/{len(events)}) was already scraped. Skipping this...")
                continue
            logging.info(f"Found {len(options)} options for training event {title} ({j + 1}/{len(events)}).")
            data_dict[title] = options

    def _sort_by_value(self, driver: uc.Chrome, value_key: str):
        """Sorts the list elements by the given value key.

        Args:
            driver (uc.Chrome): The Chrome driver.
            value_key (str): The key to sort by.
        """
        # Click on the "Sort by" dropdown and select the value key.
        #print(driver.page_source)
        sort_by_dropdown = driver.find_element(By.XPATH, f"//select[option[@value='{value_key}']]")
        #sort_by_dropdown = driver.find_element(By.XPATH, "//select[contains(@id, ':r')]")
        sort_by_dropdown.click()
        time.sleep(0.5)
        value_option = sort_by_dropdown.find_element(By.XPATH, f".//option[@value='{value_key}']")
        value_option.click()
        time.sleep(0.5)


class CharacterScraper(BaseScraper):
    """Scrapes the characters from the website.

    Args:
        after_race_events (Dict[str, List[str]]): Preloaded "After a Race" events to copy to each character.
    """

    def __init__(self, after_race_events: Dict[str, List[str]]):
        super().__init__("https://gametora.com/umamusume/characters", "characters.json")
        self.after_race_events = after_race_events

    def start(self):
        """Starts the scraping process."""
        driver = create_chromedriver()
        driver.get(self.url)
        time.sleep(5)

        self.handle_cookie_consent(driver)

        # Sort the characters by release date descending order.
        self._sort_by_value(driver, "implemented")

        #Get buildId
        page_source = driver.page_source
        match = re.search(r'"buildId"\s*:\s*"([^"]+)"', page_source)
        if match:
            build_id = match.group(1)
            logging.info(f"buildId: {build_id}")
        else:
            logging.info(f"buildId not found")

        # Get all character links.
        all_character_items = [
            a for a in driver.find_elements(By.CSS_SELECTOR, "main a[href^='/umamusume/characters/']")
            if re.search(r"/umamusume/characters/\d+-", a.get_attribute("href") or "")
        ]
        # Filter out hidden elements using Selenium's is_displayed() method.
        # character_items = [item for item in all_character_items if item.is_displayed()]

        # logging.info(f"Found {len(character_items)} characters.")
        # character_links = [item.get_attribute("href") for item in character_items]

        # Filter out hidden elements and extract details
        character_details = []
        for item in all_character_items:
            if item.is_displayed():
                try:
                    # The <a> tag is the parent of the item div
                    link = item.get_attribute("href")
                    
                    # Find the <img> tag within the <div> item to get the source
                    img_tag = item.find_element(By.TAG_NAME, "img")
                    img_src = img_tag.get_attribute("src")
                    
                    character_details.append({
                        "link": link,
                        "img_src": img_src
                    })
                except NoSuchElementException:
                    logging.warning("Could not find link or image source for a visible item.")
        
        logging.info(f"Found {len(character_details)} visible character to process.")
        character_details.reverse()
        existing_count = 0

        # Iterate through each character.
        for i, details in enumerate(character_details):
            link      = details['link']
            img_src   = details['img_src']

            # Extract support_id from the URL
            support_id = link.rstrip('/').split('/')[-1].split('-')[0]

            # Skip if we already have this character
            if str(support_id) in self.data:
                existing_count += 1
                if not self.data[str(support_id)].get("implemented"):
                    # Navigate to the page
                    logging.info(f"Navigating to {link} ({i + 1}/{len(character_details)})")
                    driver.get(link)
                    time.sleep(3)

                    # Get the displayed name
                    character_name_raw = driver.find_element(
                        By.XPATH, "//main//h1"
                    ).text

                    # Build JSON endpoint and fetch extra data
                    url_name   = link.split("/")[-1]
                    final_url  = f"https://gametora.com/_next/data/{build_id}/umamusume/characters/{url_name}.json"
                    response   = requests.get(final_url)
                    data       = response.json()
                    time.sleep(5)
                    item       = data["pageProps"]["itemData"]
                    self.data[str(support_id)]["implemented"] = item.get("release_en")

                    logging.info(
                        f"Update implemented date {support_id} {self.data[str(support_id)]['name']} — already exists ({existing_count}) in JSON."
                    )
                else:
                    logging.info(
                        f"Skipping {support_id} {self.data[str(support_id)]['name']} — already exists ({existing_count}) in JSON."
                    )
                    continue

            # Navigate to the page
            logging.info(f"Navigating to {link} ({i + 1}/{len(character_details)})")
            driver.get(link)
            time.sleep(3)

            # Get the displayed name
            character_name_raw = driver.find_element(
                By.XPATH, "//main//h1"
            ).text

            # Build JSON endpoint and fetch extra data
            url_name   = link.split("/")[-1]
            final_url  = f"https://gametora.com/_next/data/{build_id}/umamusume/characters/{url_name}.json"
            response   = requests.get(final_url)
            data       = response.json()
            time.sleep(5)

            item       = data["pageProps"]["itemData"]
            char_id    = item.get("char_id")
            char_name  = item.get("name_en")
            type_      = item.get("type")
            rarity_num = item.get("rarity")
            implemented = item.get("release_en")

            # Normalise rarity
            rarity = {3: "SSR", 2: "SR"}.get(rarity_num, "R")

            # Initialise the record
            self.data = {str(support_id): {}} | self.data
            self.data[str(support_id)].update({
                'id'        : str(support_id),
                'name'      : character_name_raw,
                'rarity'    : rarity,
                'image_url' : img_src,
                'implemented' : implemented
            })

            # Scrape training events and save
            self.process_training_events(
                driver,
                character_name_raw,
                self.data[str(support_id)],
                include_after_race_events=True,
            )
            self.save_data()

        
        driver.quit()


class SupportCardScraper(BaseScraper):
    """Scrapes the support cards from the website."""

    def __init__(self):
        super().__init__("https://gametora.com/umamusume/supports", "supports.json")

    def start(self):
        """Starts the scraping process."""
        driver = create_chromedriver()
        driver.get(self.url)
        time.sleep(5)

        self.handle_cookie_consent(driver)

        # Sort the support cards by release date descending order.
        self._sort_by_value(driver, "implemented")

        #Get buildId
        page_source = driver.page_source
        match = re.search(r'"buildId"\s*:\s*"([^"]+)"', page_source)
        if match:
            build_id = match.group(1)
            logging.info(f"buildId: {build_id}")
        else:
            logging.info(f"buildId not found")

        # Get all support card links.
        all_support_card_items = [
            a for a in driver.find_elements(By.CSS_SELECTOR, "main a[href^='/umamusume/supports/']")
            if re.search(r"/umamusume/supports/\d+-", a.get_attribute("href") or "")
        ]
        # Filter out hidden elements using Selenium's is_displayed() method.
        # filtered_support_card_items = [item for item in all_support_card_items if item.is_displayed()]

        # logging.info(f"Found {len(filtered_support_card_items)} support cards.")
        # support_card_links = [item.get_attribute("href") for item in filtered_support_card_items]
        card_details = []
        for item in all_support_card_items:
            if item.is_displayed():
                try:
                    # The <a> tag is the parent of the item div
                    link = item.get_attribute("href")
                    
                    # Find the <img> tag within the <div> item to get the source
                    img_tag = item.find_element(By.TAG_NAME, "img")
                    img_src = img_tag.get_attribute("src")
                    
                    card_details.append({
                        "link": link,
                        "img_src": img_src
                    })
                except NoSuchElementException:
                    logging.warning("Could not find link or image source for a visible item.")

        logging.info(f"Found {len(card_details)} visible support cards to process.")
        card_details.reverse()
        existing_count = 0
        # Iterate through each support card.
        for i, details in enumerate(card_details):
            link    = details['link']
            img_src = details['img_src']

            # Extract the support_id from the URL (format: …/supports/<support_id>-<slug>)
            support_id = link.rstrip('/').split('/')[-1].split('-')[0]

            # Skip if this support card is already stored
            if str(support_id) in self.data:
                existing_count += 1
                if not self.data[str(support_id)].get("implemented"):
                    # Navigate to the page
                    logging.info(f"Navigating to {link} ({i + 1}/{len(card_details)})")
                    driver.get(link)
                    time.sleep(3)

                    # Get the displayed name and clean it
                    support_card_name = driver.find_element(By.XPATH, "//main//h1").text
                    support_card_name = support_card_name.replace("Support Card", "").strip()

                    # Extract rarity from the name
                    rarity_match = re.search(r"\((SSR|SR|R)\)", support_card_name)
                    if rarity_match:
                        support_card_rarity = rarity_match.group(1)
                        support_card_name = support_card_name.replace(
                            f" ({support_card_rarity})", ""
                        ).strip()
                    else:
                        # Fallback – take the last token inside parentheses
                        support_card_rarity = (
                            support_card_name.split(" ")[-1]
                            .replace(")", "")
                            .replace("(", "")
                            .strip()
                        )

                    # Build the JSON endpoint and fetch extra data
                    url_name  = link.split("/")[-1]
                    final_url = f"https://gametora.com/_next/data/{build_id}/umamusume/supports/{url_name}.json"
                    response = requests.get(final_url)
                    data     = response.json()
                    time.sleep(3)

                    item = data["pageProps"]["itemData"]
                    self.data[str(support_id)]["implemented"] = item.get("release_en")

                    logging.info(
                        f"Update implemented date {support_id} {self.data[str(support_id)]['name']} — already exists ({existing_count}) in JSON."
                    )
                else:
                    logging.info(
                        f"Skipping {support_id} {self.data[str(support_id)]['name']} — already exists ({existing_count}) in JSON."
                    )
                    continue

            # Navigate to the page
            logging.info(f"Navigating to {link} ({i + 1}/{len(card_details)})")
            driver.get(link)
            time.sleep(3)

            # Get the displayed name and clean it
            support_card_name = driver.find_element(By.XPATH, "//main//h1").text
            support_card_name = support_card_name.replace("Support Card", "").strip()

            # Extract rarity from the name
            rarity_match = re.search(r"\((SSR|SR|R)\)", support_card_name)
            if rarity_match:
                support_card_rarity = rarity_match.group(1)
                support_card_name = support_card_name.replace(
                    f" ({support_card_rarity})", ""
                ).strip()
            else:
                # Fallback – take the last token inside parentheses
                support_card_rarity = (
                    support_card_name.split(" ")[-1]
                    .replace(")", "")
                    .replace("(", "")
                    .strip()
                )

            # Build the JSON endpoint and fetch extra data
            url_name  = link.split("/")[-1]
            final_url = f"https://gametora.com/_next/data/{build_id}/umamusume/supports/{url_name}.json"
            response = requests.get(final_url)
            data     = response.json()
            time.sleep(3)

            item = data["pageProps"]["itemData"]
            char_id   = item.get("char_id")
            char_name = item.get("char_name")
            type_raw  = item.get("type")
            implemented = item.get("release_en")

            # Normalise the type field
            type_map = {
                "speed":        "SPD",
                "power":        "POW",
                "friend":       "PAL",
                "stamina":      "STA",
                "intelligence": "WIT",
                "guts":         "GUTS",
                "group":        "GRP",
            }
            type__ = type_map.get(type_raw, type_raw)

            # Initialise the record for the new card
            self.data = {str(support_id): {}} | self.data
            self.data[str(support_id)].update({
                'id'        : str(support_id),
                'name'      : f"{support_card_name} ({support_card_rarity}) ({type__})",
                'image_url' : img_src,
                'rarity'    : support_card_rarity,
                'type'      : type__,
                'implemented' : implemented
            })

            # Scrape training events and save
            self.process_training_events(driver, support_card_name, self.data[str(support_id)])
            self.save_data()

        driver.quit()

def parse_outcome(text):
    """
    Handles normal and random outcomes:
    - Normal → [("-", text)]
    - Randomly either A or B with (~xx%) → success/fail
    - Randomly either A or B without % but has "chance" → ("Chance <percent>", ...)
    - Randomly either A or B without % or chance → ("Chance", ...)
    """
    original_text = text.strip()

    # Normal outcome
    if not original_text.lower().startswith("randomly either"):
        return [("-", original_text)]

    # Remove prefix
    text = original_text.replace("Randomly either", "", 1).strip()

    # Split into two outcomes
    parts = [p.strip().strip(",") for p in text.split(" or ")]

    # Check if percentages present (~90%)
    percent_pattern = r"\(~\d+%\)"
    has_percent = any(re.search(percent_pattern, p) for p in parts)

    # Check if chance appears (e.g. "50% chance")
    chance_match = re.search(r"(\d+%)\s*chance", original_text.lower())
    chance_value = chance_match.group(1) if chance_match else None

    results = []

    for idx, part in enumerate(parts):
        match = re.search(percent_pattern, part)

        if match:
            # Existing percent → success/fail
            percent = match.group(0)
            clean_text = part.replace(percent, "").strip().strip(",")
            success_type = ("Success " if idx == 0 else "Fail ") + percent

        else:
            clean_text = part

            if not has_percent:
                # Use detected chance amount
                if chance_value:
                    success_type = f"Chance {chance_value}"
                else:
                    success_type = "Chance"
            else:
                success_type = "-"

        results.append((success_type.strip(), clean_text))

    return results


def convert_all(char_file, support_file, output_file):
    with open(char_file, "r", encoding="utf-8") as f:
        characters_json = json.load(f)

    with open(support_file, "r", encoding="utf-8") as f:
        supports_json = json.load(f)


        scenario_extra = [
            {
            "char_id": "x1",
            "event_name": "Best Foot Forward!",
            "character_name": "URA Finale",
            "choice_text": "",
            "choice_number": "1",
            "relation": "URA Finale",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "-10 Energy;20 Power;20 Guts;Beeline Burst +1 Skill Hint"
            },
            {
            "char_id": "x1",
            "event_name": "Best Foot Forward!",
            "character_name": "URA Finale",
            "choice_text": "",
            "choice_number": "2",
            "relation": "URA Finale",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "30 Energy;20 Stamina;Breath of Fresh Air +1 Skill Hint"
            },
            {
            "char_id": "x1",
            "event_name": "A Trainer's Knowledge",
            "character_name": "URA Finale",
            "choice_text": "",
            "choice_number": "1",
            "relation": "URA Finale",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "10 Power;Estuko Otonahi Friendship +5"
            },
            {
            "char_id": "x1",
            "event_name": "A Trainer's Knowledge",
            "character_name": "URA Finale",
            "choice_text": "",
            "choice_number": "2",
            "relation": "URA Finale",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "10 Speed;Estuko Otonahi Friendship +5"
            },
            {
            "char_id": "x1",
            "event_name": "Exhilarating! What a Scoop!",
            "character_name": "URA Finale",
            "choice_text": "",
            "choice_number": "1",
            "relation": "URA Finale",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "10 Stamina;Estuko Otonahi Friendship +5"
            },
            {
            "char_id": "x1",
            "event_name": "Exhilarating! What a Scoop!",
            "character_name": "URA Finale",
            "choice_text": "",
            "choice_number": "2",
            "relation": "URA Finale",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "10 Guts;Estuko Otonahi Friendship +5"
            }, 
            {
            "char_id": "x0",
            "event_name": "Get Well Soon!",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~92%)",
            "all_outcomes": "Mood -1, Last trained stat -5"
            },
            {
            "char_id": "x0",
            "event_name": "Get Well Soon!",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~8%)",
            "all_outcomes": "Mood -1, Last trained stat -5, Get Practice Poor status"
            },
            {
            "char_id": "x0",
            "event_name": "Get Well Soon!",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~30%)",
            "all_outcomes": "Mood -1, Last trained stat -10, "
            },
            {
            "char_id": "x0",
            "event_name": "Get Well Soon!",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~55%)",
            "all_outcomes": "Mood -1, Last trained stat -10, Get Practice Poor status"
            },
            {
            "char_id": "x0",
            "event_name": "Get Well Soon!",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~15%)",
            "all_outcomes": "Get Practice Perfect ○ status"
            },
            {
            "char_id": "x0",
            "event_name": "Don't Overdo It!",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~50%)",
            "all_outcomes": "Energy +10, Mood -2, Last trained stat -10, 2 random stats -10, "
            },
            {
            "char_id": "x0",
            "event_name": "Don't Overdo It!",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~50%)",
            "all_outcomes": "Energy +10, Mood -2, Last trained stat -10, 2 random stats -10, Get Practice Poor status"
            },
            {
            "char_id": "x0",
            "event_name": "Don't Overdo It!",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~97%)",
            "all_outcomes": "Mood -3, Last trained stat -10, 2 random stats -10, Get Practice Poor status"
            },
            {
            "char_id": "x0",
            "event_name": "Don't Overdo It!",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~3%)",
            "all_outcomes": "Energy +10, Get Practice Perfect ○ status"
            },
            {
            "char_id": "x0",
            "event_name": "Extra Training",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~94%)",
            "all_outcomes": "Energy -5, Last trained stat +5, Yayoi Akikawa bond +5"
            },
            {
            "char_id": "x0",
            "event_name": "Extra Training",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Chance (~6%)",
            "all_outcomes": "Energy -5, Last trained stat +5, Heal a negative status effect, Yayoi Akikawa bond +5"
            },
            {
            "char_id": "x0",
            "event_name": "Extra Training",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy +5"
            },
            {
            "char_id": "x0",
            "event_name": "Just an Acupuncturist, No Worries! ☆",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Success (~30%)",
            "all_outcomes": " All stats +20"
            },
            {
            "char_id": "x0",
            "event_name": "Just an Acupuncturist, No Worries! ☆",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Fail (~70%)",
            "all_outcomes": " Mood -2, All stats -15, Get Night Owl status"
            },
            {
            "char_id": "x0",
            "event_name": "Just an Acupuncturist, No Worries! ☆",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Success (~45%)",
            "all_outcomes": " Obtain Corner Recovery ○ skill, Obtain Straightaway Recovery skill"
            },
            {
            "char_id": "x0",
            "event_name": "Just an Acupuncturist, No Worries! ☆",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Fail (~55%)",
            "all_outcomes": " Energy -20, Mood -2"
            },
            {
            "char_id": "x0",
            "event_name": "Just an Acupuncturist, No Worries! ☆",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "3",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Success (~70%)",
            "all_outcomes": " Maximum Energy +12, Energy +40, Heal all negative status effects"
            },
            {
            "char_id": "x0",
            "event_name": "Just an Acupuncturist, No Worries! ☆",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "3",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Fail (~30%)",
            "all_outcomes": " Energy -20, Mood -2, Get Practice Poor status"
            },
            {
            "char_id": "x0",
            "event_name": "Just an Acupuncturist, No Worries! ☆",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "4",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Success (~85%)",
            "all_outcomes": " Energy +20, Mood +1, Get Charming ○ status"
            },
            {
            "char_id": "x0",
            "event_name": "Just an Acupuncturist, No Worries! ☆",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "4",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "Fail (~15%)",
            "all_outcomes": " Energy -10/-20, Mood -1, (random) Get Practice Poor status"
            },
            {
            "char_id": "x0",
            "event_name": "Just an Acupuncturist, No Worries! ☆",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "5",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy +10"
            },
            {
            "char_id": "x0",
            "event_name": "Victory! (G1)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -15, 1 random stat +10, Skill points +45, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Victory! (G1)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -5/-20, 1 random stat +10, Skill points +45, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Victory! (G2/G3)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -15, 1 random stat +8, Skill points +35, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Victory! (G2/G3)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -5/-20, 1 random stat +8, Skill points +35, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Victory! (Pre/OP)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -15, 1 random stat +5, Skill points +30, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Victory! (Pre/OP)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -5/-20, 1 random stat +5, Skill points +30, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Solid Showing (G1)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -20, 1 random stat +8, Skill points +45, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Solid Showing (G1)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -10/-30, 1 random stat +8, Skill points +45, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Solid Showing (G2/G3)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -20, 1 random stat +5, Skill points +35, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Solid Showing (G2/G3)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -10/-30, 1 random stat +5, Skill points +35, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Solid Showing (Pre/OP)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -20, 1 random stat +3, Skill points +30, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Solid Showing (Pre/OP)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -10/-30, 1 random stat +3, Skill points +30, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Defeat (G1)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -25, 1 random stat +4, Skill points +25, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Defeat (G1)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -15/-35, 1 random stat +4, Skill points +25, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Defeat (G2/G3)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -25, 1 random stat +3, Skill points +20, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Defeat (G2/G3)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -15/-35, 1 random stat +3, Skill points +20, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Defeat (Pre/OP)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -25, Skill points +10, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Defeat (Pre/OP)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -15/-35, Skill points +10, (random) Hint for a skill related to the race"
            },
            {
            "char_id": "x0",
            "event_name": "Etsuko's Exhaustive Coverage (G1)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -25, Mood -1, 1 random stat +4, Skill points +25, Etsuko Otonashi bond -10"
            },
            {
            "char_id": "x0",
            "event_name": "Etsuko's Exhaustive Coverage (G1)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -15, Mood +1, 1 random stat +4, Skill points +25, Etsuko Otonashi bond +15"
            },
            {
            "char_id": "x0",
            "event_name": "Etsuko's Exhaustive Coverage (G1)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -20, 1 random stat +4, Skill points +25, Etsuko Otonashi bond +10"
            },
            {
            "char_id": "x0",
            "event_name": "Etsuko's Exhaustive Coverage (G2/G3)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -25, Mood -1, 1 random stat +3, Skill points +20, Etsuko Otonashi bond -10"
            },
            {
            "char_id": "x0",
            "event_name": "Etsuko's Exhaustive Coverage (G2/G3)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -15, Mood +1, 1 random stat +3, Skill points +20, Etsuko Otonashi bond +15"
            },
            {
            "char_id": "x0",
            "event_name": "Etsuko's Exhaustive Coverage (G2/G3)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -20, 1 random stat +3, Skill points +20, Etsuko Otonashi bond +10"
            },
            {
            "char_id": "x0",
            "event_name": "Etsuko's Exhaustive Coverage (Pre/OP)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -25, Mood -1, Skill points +10, Etsuko Otonashi bond -10"
            },
            {
            "char_id": "x0",
            "event_name": "Etsuko's Exhaustive Coverage (Pre/OP)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "1",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -15, Mood +1, Skill points +10, Etsuko Otonashi bond +15"
            },
            {
            "char_id": "x0",
            "event_name": "Etsuko's Exhaustive Coverage (Pre/OP)",
            "character_name": "All Umamusume",
            "choice_text": "",
            "choice_number": "2",
            "relation": "All Umamusume",
            "relation_type": "Umamusume",
            "success_type": "-",
            "all_outcomes": "Energy -20, Skill points +10, Etsuko Otonashi bond +10"
            },
            {
            "char_id": "x2",
            "event_name": "A Team at Last",
            "character_name": "Unity Cup",
            "choice_text": "Happy Hoppers (Taiki Shuttle)",
            "choice_number": "1",
            "relation": "Unity Cup",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "Mile Maven +1 (Awarded upon clearing Unity Cup) Skill Hint"
            },
            {
            "char_id": "x2",
            "event_name": "A Team at Last",
            "character_name": "Unity Cup",
            "choice_text": "Sunny Runners (Fukukitaru)",
            "choice_number": "2",
            "relation": "Unity Cup",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "Clairvoyance +1 (Awarded upon clearing Unity Cup) Skill Hint"
            },
            {
            "char_id": "x2",
            "event_name": "A Team at Last",
            "character_name": "Unity Cup",
            "choice_text": "Carrot Pudding (Haru Urara)",
            "choice_number": "3",
            "relation": "Unity Cup",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "Indomitable +1 (Awarded upon clearing Unity Cup) Skill Hint"
            },
            {
            "char_id": "x2",
            "event_name": "A Team at Last",
            "character_name": "Unity Cup",
            "choice_text": "Blue Bloom (Rice Shower)",
            "choice_number": "4",
            "relation": "Unity Cup",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "Cooldown +1 (Awarded upon clearing Unity Cup) Skill Hint"
            },
            {
            "char_id": "x2",
            "event_name": "A Team at Last",
            "character_name": "Unity Cup",
            "choice_text": "Team Carrot",
            "choice_number": "5",
            "relation": "Unity Cup",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "No Stopping Me! +1 (Awarded upon clearing Unity Cup) Skill Hint"
            },
            {
            "char_id": "x2",
            "event_name": "Tutorial",
            "character_name": "Unity Cup",
            "choice_text": "Yes, please.",
            "choice_number": "1",
            "relation": "Unity Cup",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "Show unity cup tutorial."
            },
            {
            "char_id": "x2",
            "event_name": "Tutorial",
            "character_name": "Unity Cup",
            "choice_text": "No, thank you.",
            "choice_number": "2",
            "relation": "Unity Cup",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "Skip unity cup tutorial."
            },
            {
            "char_id": "x3",
            "event_name": "main event thingy wingy",
            "character_name": "Grand Concert",
            "choice_text": "Smart Falcon",
            "choice_number": "1",
            "relation": "Grand Concert",
            "relation_type": "Scenario",
            "success_type": "-",
            "all_outcomes": "beep boop this text will change later"
            },
        ]

    choices_output = []
    character_output = []
    support_output = []
    row_id = 1

    # =======================
    # PROCESS CHARACTERS.JSON
    # =======================
    for char_id, data in characters_json.items():
        character_output.append({
            "id": char_id,
            "name": data.get("name"),
            "rarity": data.get("rarity"),
            "image_url": data.get("image_url")
        })

        char_name = data.get("name")
        ignore_keys = {"id", "name", "rarity", "image_url","implemented"}

        event_keys = [k for k in data.keys() if k not in ignore_keys]

        for event_name in event_keys:
            choices = data[event_name]

            # ⛔ SKIP EVENTS WITH ONLY 1 CHOICE
            if len(choices) <= 1:
                continue

            for idx, choice in enumerate(choices):
                parsed_outcomes = parse_outcome(choice)

                for success_type, outcome_text in parsed_outcomes:
                    choices_output.append({
                        # "id": str(row_id),
                        "char_id": char_id,
                        "event_name": event_name,
                        "character_name": char_name,
                        "choice_text": "",
                        "choice_number": str(idx + 1),
                        "relation": char_name,
                        "relation_type": "Umamusume",
                        "success_type": success_type,
                        "all_outcomes": outcome_text
                    })
                    row_id += 1

    # =======================
    # PROCESS SUPPORTS.JSON
    # =======================
    for support_id, data in supports_json.items():
        rarity_rank = {"SSR": 3, "SR": 2, "R": 1}

        # When adding a new support
        new_support = {
            "id": support_id,
            "name": data.get("name"),
            "image_url": data.get("image_url"),
            "rarity": data.get("rarity"),
            "type": data.get("type")
        }

        # Find the correct index to insert so the list stays sorted
        insert_index = 0
        for i, s in enumerate(support_output):
            # If existing support has lower rarity, insert before it
            if rarity_rank.get(new_support["rarity"], 0) > rarity_rank.get(s["rarity"], 0):
                break
            insert_index += 1

        support_output.insert(insert_index, new_support)

        support_name = data.get("name")
        support_type = data.get("type")
        ignore_keys = {"id", "name", "rarity", "image_url", "type","implemented"}

        event_keys = [k for k in data.keys() if k not in ignore_keys]

        for event_name in event_keys:
            choices = data[event_name]

            # ⛔ SKIP EVENTS WITH ONLY 1 CHOICE
            if len(choices) <= 1:
                continue

            for idx, choice in enumerate(choices):
                parsed_outcomes = parse_outcome(choice)

                for success_type, outcome_text in parsed_outcomes:
                    choices_output.append({
                        # "id": str(row_id),
                        "char_id": support_id,
                        "event_name": event_name,
                        "character_name": support_name,
                        "type": support_type,
                        "choice_text": "",
                        "choice_number": str(idx + 1),
                        "relation": support_name,
                        "relation_type": "Support Card",
                        "success_type": success_type,
                        "all_outcomes": outcome_text
                    })
                    row_id += 1

    # =======================
    # ADD SCENARIO EVENTS
    # =======================
    for entry in scenario_extra:
        choices_output.append({
            # "id": str(row_id),
            "char_id": entry["char_id"],
            "event_name": entry["event_name"],
            "character_name": entry["character_name"],
            "choice_text": entry["choice_text"],
            "choice_number": entry["choice_number"],
            "relation": entry["relation"],
            "relation_type": entry["relation_type"],
            "success_type": entry["success_type"],
            "all_outcomes": entry["all_outcomes"]
            })
        row_id += 1

    # =======================
    # FINAL OUTPUT FORMAT
    # =======================
    final_output = {
        "choiceArraySchema": {
            "choices": choices_output
        },
        "characterArraySchema": {
            "characters": character_output
        },
        "supportCardArraySchema": {
            "supportCards": support_output
        },
        "scenarios": [
            {
                "name": "URA Finale",
                "image_url": "https://gametora.com/images/umamusume/scenarios/bnr_ico_001.png"
            },
            {
                "name": "Unity Cup",
                "image_url": "https://gametora.com/images/umamusume/scenarios/bnr_ico_002.png"
            },
            {
                "name": "Grand Concert",
                "image_url": "https://gametora.com/images/umamusume/scenarios/bnr_ico_003.png"
            }

        ]
    }

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(final_output, f, indent=2, ensure_ascii=False)

    logging.info(f"Conversion complete! Output saved to '{output_file}'.")


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s - %(levelname)s - %(message)s", level=logging.INFO)
    start_time = time.time()

    after_race_events = load_after_race_events()
    character_scraper = CharacterScraper(after_race_events)
    character_scraper.start()

    support_card_scraper = SupportCardScraper()
    support_card_scraper.start()

    convert_all("characters.json", "supports.json", "../data/events.json")

    end_time = round(time.time() - start_time, 2)
    logging.info(f"Total time for processing all applications: {end_time} seconds or {round(end_time / 60, 2)} minutes.")
