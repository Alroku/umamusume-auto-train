# Umamusume Auto Train

Like the title says, this is a simple auto training for Umamusume.

To support the creator and the current contributors, use these links:
  - Give thanks to the creator of project [Samsul Panjul](https://ko-fi.com/samsulpanjul)
  - Give thanks to the current maintainer and developer [CrazyIvanTR](https://buymeacoffee.com/crazyivantr)

We do not expect compensation but it helps motivate the development to see people join the Discord, present new ideas, give thanks and support monetarily.

This project is inspired by [shiokaze/UmamusumeAutoTrainer](https://github.com/shiokaze/UmamusumeAutoTrainer)

Join our [discord server](https://discord.gg/vKKmYUNZuk)

[Demo video](https://youtu.be/CXSYVD-iMJk)

## About this fork

This is a fork of [samsulpanjul/umamusume-auto-train](https://github.com/samsulpanjul/umamusume-auto-train), built on its `unity_cup_beta` branch. All credit for the bot itself goes to the original creator and maintainers above. This fork adds:

- **Ultrawide and high resolution support (Steam):** 2560x1440, 3840x2160 and 21:9 screens such as 3440x1440 are scaled to the bot's 1080p coordinates.
- **Up-to-date event data:** training events refreshed from GameTora on 2026-11-27 (116 characters, 267 support cards), and the event scraper in `devtools/` updated for GameTora's current page layout.
- **Grand Concert (Grand Live) support (experimental):** buys lessons every turn and plays Promotional Lives, with a **Grand Concert** settings tab to set the song priority before each live.
- **Built-in presets:** a starting preset for every Uma (stat priority and caps, running style, race schedule, Grand Concert songs) under **Manage → Built-in Presets** in the web UI.
- **Parent Planner:** a web UI tab that recommends sparks for a trainee and ranks parents and grandparents by compatibility, matching the game's affinity calculation.

Grand Concert support and the presets have not been fully tested in-game yet; please report problems with your `logs/log_debug.txt`.

![Screenshot](screenshot.png)

# ⚠️ USE IT AT YOUR OWN RISK ⚠️

We are not responsible for any issues, account bans, or losses that may occur from using it.
Use responsibly and at your own discretion.
- [License and disclaimer.](./LICENSE_AND_DISCLAIMER.md)

### If you are a new player, it is recommended to learn the game's systems before using the bot.
- For game guides visit [this link](./readmes/GUIDES.md).

## Features

- Automatically trains Uma
- Keeps racing until fan count meets the goal, and always picks races with matching aptitude
- Checks mood
- Handle debuffs
- Rest
- Selectable G1 races in the race schedule
- Stat target feature, if a stat already hits the target, skip training that one
- Auto-purchase skill (should soon be ported)
- Web Interface for easier configuration
- Select running style position
- Select events you want to select
- Hunt for hints (per card type like speed power etc not per specific card)
- Play claw machine
- Ultrawide / high resolution screens on Steam (this fork)
- Grand Concert lessons and lives, with per-live song priority (this fork, experimental)
- Built-in preset for every Uma (this fork)
- Parent Planner for sparks and compatibility (this fork)

## Getting Started

### Requirements

- [Python Versions 3.10 to 3.13](https://www.python.org/downloads/)
- [Windows Installer 64-bit direct link](https://www.python.org/ftp/python/3.13.11/python-3.13.11-amd64.exe)
  - You need to scroll down and download one of these. (3.13 is always tested, the others will be supported but not guaranteed to immediately work, ask on Discord or issues if things don't work for you)
  - <img width="445" height="141" alt="image" src="https://github.com/user-attachments/assets/36f7f078-9fce-4bd8-b92c-7ff5c5a5eb8d" />
- [Build Tools for C++ for Windows](https://visualstudio.microsoft.com/visual-cpp-build-tools/)
  - After you run the downloaded file, this needs to be checked.
  - <img width="427" height="137" alt="image" src="https://github.com/user-attachments/assets/49398a08-3586-44d0-ab6d-b882a767a961" />

### Quick Setup
For a step by step guide go to [bot guide](./readmes/BOT_GUIDE.md)

#### Clone repository

```
git clone https://github.com/Alroku/umamusume-auto-train.git
cd umamusume-auto-train
```

The original project is at [samsulpanjul/umamusume-auto-train](https://github.com/samsulpanjul/umamusume-auto-train).

#### Install dependencies

```
pip install -r requirements.txt
```

### Built-in presets

The web UI's **Manage → Built-in Presets** has a starting preset for every Uma (stat priority and caps, running style, race schedule with the Uma's objectives and fitting G1s, and Grand Concert song order). They are generated from GameTora data with:

```
cd devtools
python generate_presets.py
```

These are data-driven starting points, adjust them to your deck and parents.

### Parent Planner

The web UI's **Parent Planner** tab helps plan legacies for a trainee: which blue, pink, green and white sparks to look for, the best parents by compatibility, and a family builder (parents + grandparents) that shows the total compatibility and ◎/○/△ result the same way the game calculates it. Its data is built from GameTora with:

```
cd devtools
python generate_parent_planner.py
```

### BEFORE YOU START

Make sure these requirements are met.
- Turn off all confirmation pop-ups in game settings
- The game must be in the career lobby screen (the one with the Tazuna hint icon)
- Game's graphics must be set to standard

For steam version:
- Monitor resolution must be 1920x1080 or larger (e.g. 2560x1440, 3840x2160, ultrawide 3440x1440). Larger screens are scaled down to 1080p internally; ultrawide screens assume the game shows a centered 16:9 picture with black bars on the sides
- Windows display scaling should be 100%
- The game should be in fullscreen and on your primary monitor

Emulator without ADB:
- Monitor resolution must be 1920x1080
- The emulator should be on your primary monitor (will auto full-screen)
- Set custom display size of 800x1080 and DPI to 160.
- Make sure to set the window name in the config to match your emulator’s window title exactly. (case-sensitive)

Emulator with ADB:
- Set custom display size of 800x1080.
- Minimum DPI is 160, recommended is 240.
- Check your ADB address and port in the emulator.
- Apply settings in web UI after running the bot (use adb enabled and address:port entered)

### Start
For a step by step guide go to [bot guide](./readmes/BOT_GUIDE.md)

Run:
```
python main.py
```

Start:
press `f1` to start/stop the bot.

### Configuration

Open your browser and go to: `http://127.0.0.1:8000/` to easily edit the bot's configuration.

Note: multiple bots can work on one machine, they will have the same config templates but they will hook to different function keys for start / stop and ports for web UI. Though they will share the config.json used in the bot folder, so they will all be using the same logic.

### Check FAQ for common problems and problem reporting

[FAQ](./readmes/FAQ.md)

### Training Logic

Training logics are explained in detail in [training explanation document](./readmes/LOGIC.md)

Basically, if you change nothing in the config, bot will go for max friendships first then go for most rainbows.

### Additional Tools

#### Auto Misc
This should work from the main menu or at almost any point in the CM or TT screens 
Notes: this doesn't work if you have an in progress CM from the main menu, like done 1/5 etc. In that case just go into the screen with the match button and start there. It will also skip the shops, not going to implement that since it's a bigger hassle than just putting some buttons in a list.
`py auto_misc.py --cm` for automatically doing ALL of CM races (will use 30 carat for last race).
`py auto_misc.py --tt` for automatically doing all TT races. You can do `py auto_misc.py --tt hard/medium/easy` to pick difficulty.

#### Independent Training
`py independent_train.py` launches an independent training career and continuously re-runs after completion.

Options:
- `--card "Card Name"` — use the name of the card you want to borrow. If omitted, a random card will be borrowed instead.
- `--agenda #` — which agenda to load. Only first 3 agendas are supported, defaults to 1.

Example: `py independent_train.py --card "Planned Perfection" --agenda 3`

#### Migrate old localStorage presets to config files

If you used an older web UI that stored presets in browser localStorage, you can migrate them into `config/*.json` with following steps:

Click on Manage in the UI, click on Export Old Configs. The file should be downloaded as `old_configs.json` into your default download folder.

You can either cut and paste the file into the bot folder and run this:
```py migrate_local_storage_presets.py ./old_configs.json```

or you can specify where the file is with:

```py migrate_local_storage_presets.py "C:\path\to\file.json"```

if you add the `--dry-run` option to the end it will say what it will do like this:

```py migrate_local_storage_presets.py "C:\path\to\file.json" --dry-run```

### How to change branches / install bot / use github desktop video guide
- Watch video https://www.youtube.com/watch?v=iOuoJI1q1hk
- Do not install latest python version. Supported versions are above (3.10 to 3.13)
  - If you need later versions for something, install lower version and use `py -3.13 <rest of the command>` to specify version
- On the step where emulator branch is chosen, choose any other branch you want to use.

### Known Issues

- OCR might misread some values and do trainings otherwise it shouldn't do.

### Contribute

Problems with the features this fork adds (resolution scaling, Grand Concert, built-in presets, Parent Planner) belong in this fork's issues, not the original project's.

For the bot in general, the original project welcomes issues and contributions: see its [dev](https://github.com/samsulpanjul/umamusume-auto-train/tree/dev) branch and the Discord linked above.
