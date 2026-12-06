# ASHCRYPT

[![Test & Build](https://github.com/matt559912/ashcrypt/actions/workflows/build.yml/badge.svg)](https://github.com/matt559912/ashcrypt/actions/workflows/build.yml)

**A colorful roguelike dungeon crawler that runs entirely in your terminal — solo or co-op for up to 50 players.**
Pure Python, no dependencies, one file.

🇺🇦 [Українська версія](README.uk.md)

<!-- Add a gameplay GIF here, it is the single best thing you can do for this page:
![ASHCRYPT gameplay](docs/demo.gif) -->

## Features

- **6 classes** with unique skills: Warrior, Rogue, Mage, Paladin, Ranger, Berserker
- **Procedural dungeons** with traps, healing shrines, secret rooms, a duel arena and a boss every 3rd floor
- **Torch-lit crypt** drawn in 24-bit color pixel art, fog of war and line of sight, enemy HP bars
- **Enemies that behave differently:** slimes, skeletons, fast **Cave Bats**, ranged **Bone Archers**, the Crypt Warden boss
- **Daily Dungeon:** everybody gets the *same* map each day — compare scores with friends
- **Daily Quests:** 3 new quests every day, quest points and a streak counter
- **Co-op lobby** (up to 50 players over TCP), signals/pings, chat with profanity filter and anti-spam, player-voted admins
- **Optional PvP** and a gold-wager Duel Arena
- **Closed-loop economy:** the world has exactly 1200 gold — none is ever created out of thin air
- Loot, weapons, amulets, shop & forge, lockpicking minigame, save/load, local high scores

## Quick start

### Option A — download (no Python needed)

Grab the file for your system from the [latest release](https://github.com/YOUR_USER/ashcrypt/releases/latest):

| System  | File                         | How to run |
|---------|------------------------------|------------|
| Windows | `ashcrypt-windows.exe`       | Double-click, or run it from **Windows Terminal** (recommended). If SmartScreen warns you, choose *More info → Run anyway* (the exe is not code-signed). |
| Linux   | `ashcrypt-linux.tar.gz`      | `tar xzf ashcrypt-linux.tar.gz && ./ashcrypt-linux` |
| macOS   | `ashcrypt-macos.tar.gz`      | `tar xzf ashcrypt-macos.tar.gz && ./ashcrypt-macos` (if blocked: `xattr -d com.apple.quarantine ashcrypt-macos`) |

### Option B — from source (Python 3.10+)

```bash
python ashcrypt.py
```

### Terminal requirements

- A terminal with **24-bit color and UTF-8** (Windows Terminal, iTerm2, GNOME Terminal, Kitty, Alacritty, …).
- The map is drawn at full size, so it is **large**: **zoom the terminal out** (Ctrl + mouse wheel, or Ctrl + `-`) until the whole map fits on screen.

## Controls

| Key | Action |
|-----|--------|
| `W A S D` / arrows | Move (walking into an enemy attacks it) |
| `Space` / left click | Attack · pick a chest lock (minigame: press `Space` in the green zone) |
| `E` | Class skill |
| `H` | Quick heal (potion) |
| `I` / `B` / `M` | Inventory / Shop & forge / Floor map |
| `T` | Chat (`/vote <nick>` starts an admin vote) |
| `1`–`4` | Quick pings ("Follow me!", "Need healing!", …) |
| `G` | Give 10 gold to a nearby ally |
| `O` / `Y` | Start admin vote / vote yes |
| `L` | Duel strike (inside the Arena) |
| `P` | Toggle PvP (host / solo only) |
| `V` | Mute / unmute nearest player (admins) |
| `K` or `F5` / `X` or `F9` | Save / Load (host / solo only) |
| `Esc` | Back to main menu |

## Classes

| Class | HP | ATK | Skill `[E]` |
|-------|----|-----|-------------|
| Warrior | 38 | 6 | **Cleave** — hits all adjacent foes |
| Rogue | 30 | 5 | **Shadow Blink** — dash 2 tiles and strike |
| Mage | 28 | 7 | **Arcane Nova** — 2-tile area blast |
| Paladin | 42 | 5 | **Holy Light** — heals you and nearby allies |
| Ranger | 32 | 6 | **Piercing Shot** — 4-tile ranged arrow |
| Berserker | 36 | 8 | **Blood Rage** — pay 4 HP for a double-damage strike |

## Daily Dungeon & Daily Quests

- **Daily Dungeon** (`D` in the main menu) seeds the map from today's date, so every player gets the same floors. Finish a run and share the line the game prints, e.g.
  `ASHCRYPT v1.10.0 Daily 20261206: Mage reached floor 7, 41 kills, score 1370. #ashcrypt`
- **Daily Quests** (`J` in the main menu) — three quests per day (kill monsters, open chests, reach a floor, defeat the boss, …). Each gives **10 QP**, finishing all three gives **+20 QP** and extends your streak. Quests are identical for everyone and reset at your local midnight. Progress counts in Solo and when you host a co-op game.

## Playing co-op

1. One player chooses **Host Game** (TCP port **5555**) and tells the others their IP.
2. Everyone else chooses **Join Game** and enters it.
3. Over the internet: forward TCP port 5555 on the router, or use a virtual LAN / tunnel (Tailscale, ZeroTier, Radmin VPN, playit.gg, …).

> ⚠️ The protocol has **no encryption or authentication**. Play with people you trust and don't leave a host running on the open internet.

## Files the game creates

Next to the script/exe: `ashcrypt_save.json` (savegame), `ashcrypt_scores.json` (high scores), `ashcrypt_quests.json` (daily quests), `ashcrypt_moderation.log` (co-op moderation log).

## Build the executable yourself

```bash
pip install pyinstaller
python build.py --clean     # result: dist/ashcrypt-<your-os>
```

Releases are built automatically by GitHub Actions — see [`.github/workflows/build.yml`](.github/workflows/build.yml).
To publish one: `git tag v1.10.0 && git push origin v1.10.0`.

## Tests

```bash
python tests/smoke_test.py
```

## Contributing

Bug reports, ideas and pull requests are welcome. Please run the smoke tests before opening a PR.

## License

[MIT](LICENSE)
