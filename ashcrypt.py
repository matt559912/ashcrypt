from collections import deque
from datetime import datetime
import json
import os
import random
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request

if os.name == "nt":
    os.system("")

GAME_TITLE = "ASHCRYPT"
GAME_VERSION = "1.10.0"
FROZEN = bool(getattr(sys, "frozen", False))
# Self-update rewrites the .py file, which makes no sense inside a packaged .exe.
UPDATE_URL = "" if FROZEN else os.environ.get("ASHCRYPT_UPDATE_URL", "").strip()
UPDATE_CHECK_INTERVAL_SEC = 120
MAX_OFFENSES_BEFORE_BAN = 5

RESET = "\x1b[0m"
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"
CLEAR_SCREEN = "\x1b[2J\x1b[H"
MOVE_HOME = "\x1b[H"
ENABLE_MOUSE = "\x1b[?1000h\x1b[?1006h"
DISABLE_MOUSE = "\x1b[?1000l\x1b[?1006l"

SPRITE_W = 6
SPRITE_H = 6
MAP_W = 24
MAP_H = 13
VISION_RADIUS = 4
ENEMY_AGGRO_RANGE = 8
DEFAULT_PORT = 5555
MAX_PLAYERS = 50
ACTION_MIN_INTERVAL = 0.08
DUEL_WAGER = 15

# Strict closed-loop economy (zero gold created out of thin air)
WORLD_TOTAL_GOLD = 1200
INITIAL_SHOP_RESERVE = 300
INITIAL_PLAYER_GOLD = 15

# In a packaged build, keep saves next to the .exe (not in the temp unpack folder).
BASE_DIR = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
SAVE_FILE = os.path.join(BASE_DIR, "ashcrypt_save.json")
MOD_LOG_FILE = os.path.join(BASE_DIR, "ashcrypt_moderation.log")
SCORES_FILE = os.path.join(BASE_DIR, "ashcrypt_scores.json")
QUESTS_FILE = os.path.join(BASE_DIR, "ashcrypt_quests.json")
MAX_SCORES = 10

PLAYER_COLORS = [
    (75, 195, 235),
    (175, 85, 220),
    (245, 190, 65),
    (85, 215, 130),
    (235, 95, 115),
    (95, 145, 245),
    (240, 135, 65),
    (215, 110, 195),
]

CLASSES = {
    "warrior": {
        "id": "warrior",
        "name": "Warrior",
        "max_hp": 38,
        "base_atk": 6,
        "potion_heal": 16,
        "loot_bonus": 0,
        "starter_weapon_idx": 1,
        "skill_name": "Cleave",
        "skill_cd": 4,
        "desc": "38 HP, 6 ATK | Skill [E]: Cleave (hits all adjacent foes).",
    },
    "rogue": {
        "id": "rogue",
        "name": "Rogue",
        "max_hp": 30,
        "base_atk": 5,
        "potion_heal": 16,
        "loot_bonus": 2,
        "starter_weapon_idx": 0,
        "skill_name": "Shadow Blink",
        "skill_cd": 4,
        "desc": "30 HP, 5 ATK | Skill [E]: Shadow Blink (dash 2 tiles & strike).",
    },
    "mage": {
        "id": "mage",
        "name": "Mage",
        "max_hp": 28,
        "base_atk": 7,
        "potion_heal": 22,
        "loot_bonus": 0,
        "starter_weapon_idx": 0,
        "skill_name": "Arcane Nova",
        "skill_cd": 5,
        "desc": "28 HP, 7 ATK | Skill [E]: Arcane Nova (2-tile AoE blast).",
    },
    "paladin": {
        "id": "paladin",
        "name": "Paladin",
        "max_hp": 42,
        "base_atk": 5,
        "potion_heal": 18,
        "loot_bonus": 0,
        "starter_weapon_idx": 1,
        "skill_name": "Holy Light",
        "skill_cd": 5,
        "desc": "42 HP, 5 ATK | Skill [E]: Holy Light (heals self & nearby allies +12 HP).",
    },
    "ranger": {
        "id": "ranger",
        "name": "Ranger",
        "max_hp": 32,
        "base_atk": 6,
        "potion_heal": 16,
        "loot_bonus": 1,
        "starter_weapon_idx": 0,
        "skill_name": "Piercing Shot",
        "skill_cd": 3,
        "desc": "32 HP, 6 ATK | Skill [E]: Piercing Shot (4-tile ranged arrow).",
    },
    "berserker": {
        "id": "berserker",
        "name": "Berserker",
        "max_hp": 36,
        "base_atk": 8,
        "potion_heal": 14,
        "loot_bonus": 0,
        "starter_weapon_idx": 2,
        "skill_name": "Blood Rage",
        "skill_cd": 4,
        "desc": "36 HP, 8 ATK | Skill [E]: Blood Rage (costs 4 HP for 2x ATK strike).",
    },
}

AMULETS = [
    {"id": "iron_ward", "base_name": "Iron Ward", "level": 1, "max_hp_bonus": 8, "lifesteal": 0, "gold_mult": 1.0, "cd_reduc": 0, "desc": "+8 Max HP"},
    {"id": "vampiric_fang", "base_name": "Vampiric Fang", "level": 1, "max_hp_bonus": 0, "lifesteal": 2, "gold_mult": 1.0, "cd_reduc": 0, "desc": "Heal +2 HP on hit"},
    {"id": "midas_charm", "base_name": "Midas Charm", "level": 1, "max_hp_bonus": 0, "lifesteal": 0, "gold_mult": 1.25, "cd_reduc": 0, "desc": "+25% gold loot"},
    {"id": "swift_talisman", "base_name": "Swift Talisman", "level": 1, "max_hp_bonus": 0, "lifesteal": 0, "gold_mult": 1.0, "cd_reduc": 1, "desc": "-1 skill cooldown"},
]


def format_amulet_name(a: dict) -> str:
    base = a.get("base_name") or a.get("name", "Amulet")
    lvl = max(1, min(10, int(a.get("level", 1))))
    return f"{base} +{lvl - 1}" if lvl > 1 else base


def format_amulet_desc(a: dict) -> str:
    hp_b = int(a.get("max_hp_bonus", 0))
    ls = int(a.get("lifesteal", 0))
    gm = float(a.get("gold_mult", 1.0))
    cd = int(a.get("cd_reduc", 0))
    parts = []
    if hp_b > 0:
        parts.append(f"+{hp_b} Max HP")
    if ls > 0:
        parts.append(f"Heal +{ls} on hit")
    if gm > 1.0:
        parts.append(f"+{int(round((gm - 1.0) * 100))}% gold")
    if cd > 0:
        parts.append(f"-{cd} skill CD")
    return ", ".join(parts) if parts else str(a.get("desc", ""))


SIGNALS = {
    "1": "Follow me!",
    "2": "Need healing!",
    "3": "Enemy ahead!",
    "4": "Stairs found!",
}

PROFANITY_ROOTS = [
    # English roots
    r"f+u+c+k+",
    r"s+h+i+t+",
    r"b+i+t+c+h+",
    r"a+s+s+h+o+l+e+",
    r"b+a+s+t+a+r+d+",
    r"c+u+n+t+",
    r"d+i+c+k+",
    r"c+o+c+k+",
    r"p+u+s+s+y+",
    r"w+h+o+r+e+",
    r"s+l+u+t+",
    r"n+i+g+g+",
    r"f+a+g+",
    r"r+e+t+a+r+d+",
    r"i+d+i+o+t+",
    r"m+o+r+o+n+",
    # Ukrainian / Cyrillic roots
    r"х+у+й+",
    r"х+у+л+е+",
    r"х+у+я+",
    r"х+у+є+",
    r"п+и+з+д+",
    r"п+і+з+д+",
    r"п+е+з+д+",
    r"е+б+а+н+",
    r"є+б+а+н+",
    r"е+б+л+о+",
    r"є+б+л+о+",
    r"е+б+а+т+",
    r"є+б+а+т+",
    r"д+о+л+б+о+е+б+",
    r"д+о+в+б+о+й+о+б+",
    r"б+л+я+д+",
    r"б+л+я+т+",
    r"б+л+я+х+",
    r"с+у+к+а+",
    r"с+у+ч+к+",
    r"с+у+ч+а+р+",
    r"ш+л+ю+х+",
    r"п+і+д+о+р+",
    r"п+е+д+и+к+",
    r"м+у+д+а+к+",
    r"м+у+д+и+л+",
    r"д+е+б+і+л+",
    r"і+д+і+о+т+",
]

LEET_MAP = str.maketrans({
    "@": "a",
    "4": "a",
    "3": "e",
    "є": "e",
    "1": "i",
    "!": "i",
    "і": "i",
    "0": "o",
    "$": "s",
    "5": "s",
    "7": "t",
})


def _compile_profanity_patterns() -> list[re.Pattern]:
    compiled = []
    sep = r"[\W_]*"
    for root in PROFANITY_ROOTS:
        letters = [ch for ch in root if ch != "+"]
        parts = []
        idx = 0
        while idx < len(letters):
            ch = letters[idx]
            if idx + 1 < len(letters) and letters[idx + 1] == "+":
                parts.append(f"{re.escape(ch)}+")
                idx += 2
            else:
                parts.append(re.escape(ch))
                idx += 1
        pattern_str = r"(?<!\w)" + sep.join(parts) + r"\w*(?!\w)"
        compiled.append(re.compile(pattern_str, re.IGNORECASE | re.UNICODE))
    return compiled


PROFANITY_PATTERNS = _compile_profanity_patterns()


def sanitize_text(text: str) -> tuple[str, bool]:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return "", False

    triggered = False

    def _mask_match(match: re.Match) -> str:
        nonlocal triggered
        triggered = True
        token = match.group(0)
        return "*" * max(3, len(token))

    normalized = cleaned.lower().translate(LEET_MAP)
    for pat in PROFANITY_PATTERNS:
        if pat.search(normalized):
            triggered = True
        cleaned = pat.sub(_mask_match, cleaned)

    if triggered and "*" not in cleaned:
        cleaned = "***"
    return cleaned, triggered


def write_mod_log(event: str):
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {event}\n"
    try:
        with open(MOD_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass


def parse_version_tuple(ver: str) -> tuple[int, ...]:
    nums = [int(part) for part in re.findall(r"\d+", ver or "0")]
    return tuple(nums) if nums else (0,)


def check_remote_update(update_url: str) -> tuple[str, str, str]:
    if not update_url:
        return "not_configured", GAME_VERSION, "ASHCRYPT_UPDATE_URL is not configured."

    try:
        req = urllib.request.Request(
            update_url,
            headers={"User-Agent": f"{GAME_TITLE}/{GAME_VERSION}", "Cache-Control": "no-cache"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8", errors="replace")

        stripped = raw.lstrip()
        if stripped.startswith("{"):
            data = json.loads(stripped)
            remote_ver = str(data.get("version", "")).strip()
            dl_url = str(data.get("url", update_url)).strip()
            if not remote_ver:
                return "error", GAME_VERSION, "Manifest missing 'version' field."
            if parse_version_tuple(remote_ver) > parse_version_tuple(GAME_VERSION):
                return "update_available", remote_ver, dl_url
            return "up_to_date", remote_ver, "Up to date."

        m = re.search(r'GAME_VERSION\s*=\s*["\']([^"\']+)["\']', raw)
        remote_ver = m.group(1).strip() if m else ""
        if not remote_ver:
            return "error", GAME_VERSION, "Could not detect remote version."
        if parse_version_tuple(remote_ver) > parse_version_tuple(GAME_VERSION):
            return "update_available", remote_ver, update_url
        return "up_to_date", remote_ver, "Up to date."

    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError) as exc:
        return "error", GAME_VERSION, f"Check failed: {exc}"


def apply_remote_update(download_url: str) -> tuple[bool, str]:
    if not download_url.lower().startswith("https://"):
        return False, "Refusing to auto-update over a non-HTTPS URL."
    try:
        req = urllib.request.Request(
            download_url,
            headers={"User-Agent": f"{GAME_TITLE}/{GAME_VERSION}", "Cache-Control": "no-cache"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            code_bytes = resp.read()

        text = code_bytes.decode("utf-8", errors="replace")
        if "def main(" not in text or "class GameState" not in text:
            return False, "Downloaded file failed integrity check."

        target_path = os.path.abspath(__file__)
        tmp_path = f"{target_path}.upd.tmp"
        with open(tmp_path, "wb") as f:
            f.write(code_bytes)
        os.replace(tmp_path, target_path)
        return True, "Update installed!"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return False, f"Download failed: {exc}"


def restart_process():
    sys.stdout.write(DISABLE_MOUSE + SHOW_CURSOR + RESET + "\n")
    sys.stdout.flush()
    os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])


def bg(r: int, g: int, b: int) -> str:
    return f"\x1b[48;2;{r};{g};{b}m  "


def fg(r: int, g: int, b: int) -> str:
    return f"\x1b[38;2;{r};{g};{b}m"


def hp_bar(hp: int, max_hp: int, width: int = 8) -> str:
    max_hp = max(1, max_hp)
    ratio = max(0.0, min(1.0, hp / max_hp))
    filled = int(round(ratio * width))
    if hp > 0:
        filled = max(1, filled)
    col = fg(70, 215, 120) if ratio > 0.5 else (fg(245, 160, 60) if ratio > 0.25 else fg(235, 70, 80))
    return f"{col}[{chr(9608) * filled}{fg(70, 72, 84)}{chr(9617) * (width - filled)}{col}]{RESET}"


P = {
    ".": None,
    "K": bg(18, 18, 24),
    "D": bg(42, 38, 52),
    "F": bg(62, 56, 76),
    "L": bg(84, 76, 102),
    "W": bg(95, 102, 122),
    "B": bg(135, 142, 165),
    "S": bg(60, 65, 82),
    "R": bg(220, 55, 65),
    "O": bg(240, 140, 45),
    "Y": bg(245, 215, 70),
    "G": bg(65, 205, 110),
    "E": bg(35, 130, 68),
    "C": bg(75, 195, 235),
    "U": bg(45, 110, 185),
    "M": bg(175, 85, 220),
    "V": bg(110, 45, 150),
    "I": bg(235, 238, 245),
    "T": bg(145, 95, 55),
}

P_DIM = {
    ".": None,
    "K": bg(8, 8, 12),
    "D": bg(18, 17, 24),
    "F": bg(26, 24, 34),
    "L": bg(35, 32, 44),
    "W": bg(38, 41, 50),
    "B": bg(52, 55, 65),
    "S": bg(24, 26, 34),
    "R": bg(82, 24, 28),
    "O": bg(88, 52, 20),
    "Y": bg(92, 80, 30),
    "G": bg(26, 76, 44),
    "E": bg(16, 50, 28),
    "C": bg(30, 72, 88),
    "U": bg(20, 44, 72),
    "M": bg(66, 34, 82),
    "V": bg(42, 18, 58),
    "I": bg(86, 88, 94),
    "T": bg(54, 36, 22),
}

SPRITES = {
    "hidden": ["KKKKKK"] * 6,
    "floor": ["FFFFFF", "FFLFFF", "FFFFFF", "FFFDFF", "FFFFFF", "FFFFFF"],
    "arena_floor": ["DDDDDD", "DDRRDD", "DDDDDD", "DDYYDD", "DDDDDD", "DDDDDD"],
    "trap": ["FFFFFF", ".R..R.", "..II..", ".R..R.", "..II..", "FFFFFF"],
    "shrine": ["..CC..", ".CYYC.", ".CGG..", "..II..", ".IIII.", "BBBBBB"],
    "secret_wall": ["BBBBBB", "BWWWWB", "BWMMWB", "BWWWWB", "BWWWWB", "SSSSSS"],
    "wall": ["BBBBBB", "BWWWWB", "BWWWWB", "BWWWWB", "BWWWWB", "SSSSSS"],
    "warrior": [".BBBB.", "BBIIBB", "BWWWWB", "TTBBBT", ".WWWW.", ".T..T."],
    "rogue": [".EEEE.", "EEIIEE", "EGGGEG", "TTGGGT", ".GGGG.", ".T..T."],
    "mage": ["..MM..", ".MMMM.", "MMIIIM", "TTVVVT", ".VVVV.", ".T..T."],
    "paladin": [".YYYY.", "YYIIYY", "YIIIIY", "TTYYYT", ".IIII.", ".Y..Y."],
    "ranger": [".GGGG.", "GGIIIG", "GTTTTG", "CCGGGC", ".TTTT.", ".T..T."],
    "berserker": [".RRRR.", "RRIIIR", "ROOOOR", "TTRRRT", ".OOOO.", ".T..T."],
    "duelist_bot": [".OOOO.", "OOIIOO", "ORRRRO", "TTYYYT", ".RRRR.", ".T..T."],
    "slime": ["......", "..GG..", ".GGGG.", "GGEGGG", "GGGGGG", ".EEEE."],
    "bat": ["......", "V....V", "VMIIMV", ".VMMV.", "..VV..", "......"],
    "archer": [".EEEE.", "EEIIEE", ".EEEE.", "TEEEEI", ".EEEE.", ".T..T."],
    "floor2": ["FFFFFF", "FFFFFF", "FDFFLF", "FFFFFF", "FFDFFF", "FFFFFF"],
    "floor3": ["FFFFFF", "FFEFFF", "FFFFFF", "FFFEFF", "FEFFFF", "FFFFFF"],
    "torch_a": ["BBBBBB", "BWWOWB", "BWOYOB", "BWWTWB", "BWWTWB", "SSSSSS"],
    "torch_b": ["BBBBBB", "BWOWWB", "BWYOWB", "BWWTWB", "BWWTWB", "SSSSSS"],
    "skeleton": [".IIII.", "IIKIKK", ".IIII.", ".WIIW.", "..II..", ".I..I."],
    "boss": [".YOOY.", "RRRRRR", "RKIIKR", "RRRRRR", "ORRRRO", ".R..R."],
    "chest": ["......", ".YYYY.", "YTTTTY", "YYOOYY", "YTTTTY", ".YYYY."],
    "potion": ["......", "..II..", "..CC..", ".G..G.", ".GGGG.", "..GG.."],
    "weapon": ["....II", "...II.", "..II..", ".IT...", "YT....", "......"],
    "amulet": ["..YY..", ".YMMY.", ".YMMY.", "..YY..", "...O..", "......"],
    "map_scroll": ["......", ".IIII.", "ICCCCI", "IYYYYI", "IIIIII", "......"],
    "stairs": ["BBBBBB", "BKKKKB", "BKYYKB", "BKKKKB", "BKKKKB", "SSSSSS"],
}

WEAPONS = [
    {"id": "dagger", "base_name": "Rusty Dagger", "bonus": 2, "tier": 1, "upgrades": 0, "base_value": 10},
    {"id": "sword", "base_name": "Hunter Sword", "bonus": 5, "tier": 2, "upgrades": 0, "base_value": 24},
    {"id": "axe", "base_name": "Battle Axe", "bonus": 8, "tier": 3, "upgrades": 0, "base_value": 42},
    {"id": "runeblade", "base_name": "Runeblade", "bonus": 12, "tier": 4, "upgrades": 0, "base_value": 70},
]


def format_weapon_name(w: dict) -> str:
    base = w.get("base_name") or w.get("name", "Weapon")
    upg = max(0, min(20, int(w.get("upgrades", 0))))
    return f"{base} +{upg}" if upg > 0 else base


def weapon_sell_value(w: dict) -> int:
    base_val = int(w.get("base_value", int(w.get("tier", 1)) * 12))
    upg = int(w.get("upgrades", 0))
    return max(5, (base_val // 2) + upg * 12)


def get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def render_sprite(
    rows: list[str],
    base_rows: list[str] | None = None,
    palette: dict[str, str | None] = P,
    fallback_key: str = "F",
) -> list[str]:
    out = []
    fallback = palette.get(fallback_key, P["F"])
    for y in range(SPRITE_H):
        line_parts = []
        for x in range(SPRITE_W):
            ch = rows[y][x]
            color = palette.get(ch)
            if color is None and base_rows is not None:
                color = palette.get(base_rows[y][x], fallback)
            elif color is None:
                color = fallback
            line_parts.append(color)
        line_parts.append(RESET)
        out.append("".join(line_parts))
    return out


PRE_SPRITES = {
    "hidden": render_sprite(SPRITES["hidden"], palette=P, fallback_key="K"),
    "floor": render_sprite(SPRITES["floor"], palette=P, fallback_key="F"),
    "arena_floor": render_sprite(SPRITES["arena_floor"], palette=P, fallback_key="D"),
    "trap": render_sprite(SPRITES["trap"], SPRITES["floor"], palette=P, fallback_key="F"),
    "shrine": render_sprite(SPRITES["shrine"], SPRITES["floor"], palette=P, fallback_key="F"),
    "secret_wall": render_sprite(SPRITES["secret_wall"], palette=P, fallback_key="W"),
    "wall": render_sprite(SPRITES["wall"], palette=P, fallback_key="W"),
    "stairs": render_sprite(SPRITES["stairs"], SPRITES["wall"], palette=P, fallback_key="W"),
    "warrior": render_sprite(SPRITES["warrior"], SPRITES["floor"], palette=P, fallback_key="F"),
    "rogue": render_sprite(SPRITES["rogue"], SPRITES["floor"], palette=P, fallback_key="F"),
    "mage": render_sprite(SPRITES["mage"], SPRITES["floor"], palette=P, fallback_key="F"),
    "paladin": render_sprite(SPRITES["paladin"], SPRITES["floor"], palette=P, fallback_key="F"),
    "ranger": render_sprite(SPRITES["ranger"], SPRITES["floor"], palette=P, fallback_key="F"),
    "berserker": render_sprite(SPRITES["berserker"], SPRITES["floor"], palette=P, fallback_key="F"),
    "duelist_bot": render_sprite(SPRITES["duelist_bot"], SPRITES["arena_floor"], palette=P, fallback_key="D"),
    "slime": render_sprite(SPRITES["slime"], SPRITES["floor"], palette=P, fallback_key="F"),
    "bat": render_sprite(SPRITES["bat"], SPRITES["floor"], palette=P, fallback_key="F"),
    "archer": render_sprite(SPRITES["archer"], SPRITES["floor"], palette=P, fallback_key="F"),
    "floor2": render_sprite(SPRITES["floor2"], palette=P, fallback_key="F"),
    "floor3": render_sprite(SPRITES["floor3"], palette=P, fallback_key="F"),
    "torch_a": render_sprite(SPRITES["torch_a"], palette=P, fallback_key="W"),
    "torch_b": render_sprite(SPRITES["torch_b"], palette=P, fallback_key="W"),
    "skeleton": render_sprite(SPRITES["skeleton"], SPRITES["floor"], palette=P, fallback_key="F"),
    "boss": render_sprite(SPRITES["boss"], SPRITES["floor"], palette=P, fallback_key="F"),
    "chest": render_sprite(SPRITES["chest"], SPRITES["floor"], palette=P, fallback_key="F"),
    "potion": render_sprite(SPRITES["potion"], SPRITES["floor"], palette=P, fallback_key="F"),
    "weapon": render_sprite(SPRITES["weapon"], SPRITES["floor"], palette=P, fallback_key="F"),
    "amulet": render_sprite(SPRITES["amulet"], SPRITES["floor"], palette=P, fallback_key="F"),
    "map_scroll": render_sprite(SPRITES["map_scroll"], SPRITES["floor"], palette=P, fallback_key="F"),
}

PRE_SPRITES_DIM = {
    "floor": render_sprite(SPRITES["floor"], palette=P_DIM, fallback_key="F"),
    "arena_floor": render_sprite(SPRITES["arena_floor"], palette=P_DIM, fallback_key="D"),
    "floor2": render_sprite(SPRITES["floor2"], palette=P_DIM, fallback_key="F"),
    "floor3": render_sprite(SPRITES["floor3"], palette=P_DIM, fallback_key="F"),
    "trap": render_sprite(SPRITES["trap"], SPRITES["floor"], palette=P_DIM, fallback_key="F"),
    "shrine": render_sprite(SPRITES["shrine"], SPRITES["floor"], palette=P_DIM, fallback_key="F"),
    "secret_wall": render_sprite(SPRITES["wall"], palette=P_DIM, fallback_key="W"),
    "wall": render_sprite(SPRITES["wall"], palette=P_DIM, fallback_key="W"),
    "stairs": render_sprite(SPRITES["stairs"], SPRITES["wall"], palette=P_DIM, fallback_key="W"),
}


_ENEMY_BAR_CACHE: dict[tuple[str, int], list[str]] = {}


def enemy_sprite(kind: str, hp: int, max_hp: int) -> list[str]:
    if kind not in SPRITES or hp >= max_hp or max_hp <= 0:
        return PRE_SPRITES.get(kind, PRE_SPRITES["slime"])
    filled = max(1, -(-hp * SPRITE_W // max_hp))
    key = (kind, filled)
    cached = _ENEMY_BAR_CACHE.get(key)
    if cached is None:
        rows = list(SPRITES[kind])
        rows[0] = "R" * filled + "K" * (SPRITE_W - filled)
        base = SPRITES["arena_floor"] if kind == "duelist_bot" else SPRITES["floor"]
        cached = render_sprite(rows, base, palette=P, fallback_key="F")
        _ENEMY_BAR_CACHE[key] = cached
    return cached


def tile_hash(x: int, y: int) -> int:
    return ((x * 73856093) ^ (y * 19349663)) % 997


def key_available() -> bool:
    if os.name == "nt":
        import msvcrt

        return msvcrt.kbhit()
    else:
        import select

        rlist, _, _ = select.select([sys.stdin], [], [], 0.0)
        return bool(rlist)


def _parse_mouse_event(seq: str) -> str:
    m = re.match(r"^\[<(\d+);(\d+);(\d+)([Mm])$", seq)
    if not m:
        return ""
    btn = int(m.group(1))
    col = int(m.group(2))
    row = int(m.group(3))
    ev = m.group(4)
    if btn == 0 and ev == "M":
        return f"mouse:{col}:{row}"
    return ""


def read_key() -> str:
    if os.name == "nt":
        import msvcrt

        ch = msvcrt.getch()
        if ch in (b"\r", b"\n"):
            return "enter"
        if ch == b" ":
            return "space"
        if ch == b"\x1b":
            return "esc"
        if ch == b"\x08":
            return "backspace"
        if ch == b"\t":
            return "tab"
        if ch in (b"\x00", b"\xe0"):
            ch2 = msvcrt.getch()
            arrows = {b"H": "w", b"P": "s", b"K": "a", b"M": "d"}
            fn_keys = {b"?": "f5", b"C": "f9"}
            return arrows.get(ch2) or fn_keys.get(ch2, "")
        return ch.decode("utf-8", errors="ignore").lower()
    else:
        import select
        import termios
        import tty

        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            ch = sys.stdin.read(1)
            if ch in ("\r", "\n"):
                return "enter"
            if ch == " ":
                return "space"
            if ch in ("\x7f", "\x08"):
                return "backspace"
            if ch == "\t":
                return "tab"
            if ch == "\x1b":
                rlist, _, _ = select.select([fd], [], [], 0.02)
                if not rlist:
                    return "esc"
                seq = sys.stdin.read(1)
                if seq == "[":
                    buf = "["
                    while len(buf) < 24:
                        r2, _, _ = select.select([fd], [], [], 0.01)
                        if not r2:
                            break
                        nxt = sys.stdin.read(1)
                        buf += nxt
                        if nxt in ("A", "B", "C", "D", "M", "m", "~"):
                            break
                    arrows = {"[A": "w", "[B": "s", "[D": "a", "[C": "d"}
                    if buf in arrows:
                        return arrows[buf]
                    if buf.startswith("[<"):
                        return _parse_mouse_event(buf)
                    if buf == "[15~":
                        return "f5"
                    if buf == "[19~":
                        return "f9"
                    return ""
                if seq == "O":
                    code = sys.stdin.read(1)
                    return {"Q": "f5", "T": "f9"}.get(code, "")
                return "esc"
            return ch.lower()
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)


def prompt_line(title: str, label: str, default: str = "", allow_spaces: bool = False, max_len: int = 120) -> str | None:
    buf = list(default)
    while True:
        sys.stdout.write(MOVE_HOME)
        sys.stdout.write(f" {fg(245, 215, 70)}=== {title} ==={RESET}\n\n")
        sys.stdout.write(f" {label}: {fg(85, 200, 240)}{''.join(buf)}_{RESET}          \n\n")
        sys.stdout.write(f" {fg(155, 162, 180)}Enter: Confirm  |  Esc: Cancel{RESET}\n")
        sys.stdout.flush()

        k = read_key()
        if k.startswith("mouse:"):
            continue
        if k == "enter":
            return "".join(buf).strip()
        if k == "esc":
            return None
        if k == "backspace":
            if buf:
                buf.pop()
        elif len(buf) < max_len:
            if allow_spaces and k == " ":
                buf.append(" ")
            elif len(k) == 1 and (k.isalnum() or k in (".", ":", "-", "_", "!", "?", ",", "'", "/")):
                buf.append(k)


def choose_class_ui(current_class: str = "warrior") -> str | None:
    order = ["warrior", "rogue", "mage", "paladin", "ranger", "berserker"]
    idx = order.index(current_class) if current_class in order else 0
    while True:
        sys.stdout.write(MOVE_HOME)
        sys.stdout.write(f" {fg(245, 215, 70)}=== SELECT CHARACTER CLASS ==={RESET}\n\n")
        for i, cid in enumerate(order):
            cinfo = CLASSES[cid]
            marker = f" {fg(245, 215, 70)}>>{RESET}" if i == idx else "   "
            lines_col = fg(85, 200, 240) if i == idx else fg(225, 230, 240)
            sys.stdout.write(f"{marker} [{i + 1}] {lines_col}{cinfo['name']:<10}{RESET} - {cinfo['desc']}\n")
        sys.stdout.write(f"\n {fg(155, 162, 180)}W/S: Navigate  |  Enter or 1-6: Confirm  |  Esc: Back{RESET}\n")
        sys.stdout.flush()

        k = read_key()
        if k.startswith("mouse:"):
            continue
        if k == "esc":
            return None
        if k == "w":
            idx = (idx - 1) % len(order)
        elif k == "s":
            idx = (idx + 1) % len(order)
        elif k in ("1", "2", "3", "4", "5", "6"):
            return order[int(k) - 1]
        elif k == "enter":
            return order[idx]


def run_lockpick_minigame(chest_gold: int) -> bool:
    target_start = random.randint(10, 28)
    target_width = 7
    target_end = target_start + target_width
    bar_width = 40
    pos = 0
    direction = 1
    deadline = time.monotonic() + 4.5

    while time.monotonic() < deadline:
        rem = max(0.0, deadline - time.monotonic())
        bar_chars = []
        for i in range(bar_width):
            if target_start <= i < target_end:
                bar_chars.append(f"{fg(70, 215, 120)}#{RESET}")
            else:
                bar_chars.append(f"{fg(110, 115, 130)}-{RESET}")
        if 0 <= pos < bar_width:
            bar_chars[pos] = f"{fg(245, 215, 70)}|{RESET}"

        sys.stdout.write(MOVE_HOME)
        sys.stdout.write(f" {fg(245, 215, 70)}=== LOCKPICK MINIGAME (Chest: {chest_gold}g) ==={RESET}\n\n")
        sys.stdout.write(f" Time left: {fg(85, 200, 240)}{rem:.1f}s{RESET}\n")
        sys.stdout.write(f" Lock: [{''.join(bar_chars)}]\n\n")
        sys.stdout.write(f" {fg(155, 162, 180)}Press SPACE or ENTER when | is inside green zone (#)! Esc to abort.{RESET}\n")
        sys.stdout.flush()

        if key_available():
            k = read_key()
            if k in ("space", "enter"):
                return target_start <= pos < target_end
            if k == "esc":
                return False

        pos += direction
        if pos >= bar_width - 1:
            pos = bar_width - 1
            direction = -1
        elif pos <= 0:
            pos = 0
            direction = 1
        time.sleep(0.045)

    return False


def update_wait_screen(update_url: str):
    while True:
        status, remote_ver, info = check_remote_update(update_url)
        if status == "update_available":
            ok, msg = apply_remote_update(info)
            sys.stdout.write(CLEAR_SCREEN)
            if ok:
                sys.stdout.write(f" {fg(70, 215, 120)}{msg} Restarting to v{remote_ver}...{RESET}\n")
                sys.stdout.flush()
                time.sleep(1.0)
                restart_process()
            else:
                sys.stdout.write(f" {fg(235, 70, 80)}{msg}{RESET}\n")
                sys.stdout.flush()
                time.sleep(2.0)
                return

        remaining = UPDATE_CHECK_INTERVAL_SEC
        while remaining > 0:
            mins, secs = divmod(remaining, 60)
            sys.stdout.write(MOVE_HOME)
            sys.stdout.write(f" {fg(245, 215, 70)}=== WAITING FOR UPDATE ==={RESET}\n\n")
            sys.stdout.write(f" Current version: {fg(85, 200, 240)}{GAME_VERSION}{RESET}\n")
            sys.stdout.write(f" Check status:    {fg(210, 215, 225)}{info}{RESET}\n")
            sys.stdout.write(f" Next check in:   {fg(70, 215, 120)}{mins:02d}:{secs:02d}{RESET}\n\n")
            sys.stdout.write(f" {fg(155, 162, 180)}R: Check now  |  Esc/M: Back to menu{RESET}\n")
            sys.stdout.flush()

            step = min(1, remaining)
            for _ in range(step * 10):
                if key_available():
                    k = read_key()
                    if k in ("esc", "m"):
                        return
                    if k == "r":
                        remaining = 0
                        break
                time.sleep(0.1)
            else:
                remaining -= step


class Player:
    def __init__(
        self,
        slot: int,
        nickname: str,
        char_class: str = "warrior",
        x: int = 1,
        y: int = 1,
        start_gold: int = 0,
        is_admin: bool = False,
    ):
        cinfo = CLASSES.get(char_class, CLASSES["warrior"])
        self.slot = slot
        clean_nick, _ = sanitize_text(nickname)
        self.nickname = clean_nick[:14] if clean_nick else f"Player{slot}"
        self.char_class = cinfo["id"]
        self.is_admin = bool(is_admin)
        self.x = x
        self.y = y
        self.facing_dx = 1
        self.facing_dy = 0
        self.skill_cd_left = 0
        self.has_map = False
        self.muted_until = 0.0
        self.offenses = 0
        self.last_msg_ts = 0.0
        self.last_msg_norm = ""
        self.spam_strikes = 0
        self.level = 1
        self.xp = 0
        self.next_xp = 25
        self.base_max_hp = int(cinfo["max_hp"]) + (10 if self.is_admin else 0)
        self.hp = self.base_max_hp
        self.base_atk = int(cinfo["base_atk"]) + (3 if self.is_admin else 0)
        self.potion_heal = int(cinfo["potion_heal"])
        self.loot_bonus = int(cinfo["loot_bonus"])
        self.gold = max(0, start_gold)

        starter_weapon = dict(WEAPONS[int(cinfo["starter_weapon_idx"])])
        starter_weapon["name"] = format_weapon_name(starter_weapon)
        self.equipped_weapon: dict | None = starter_weapon
        self.equipped_amulet: dict | None = None
        self.inventory: list[dict] = [
            {"kind": "potion", "name": "Healing Potion", "heal": self.potion_heal},
            {"kind": "weapon", **starter_weapon},
        ]

    def grant_admin_perks(self):
        if not self.is_admin:
            self.is_admin = True
            self.base_max_hp += 10
            self.base_atk += 3
            self.hp = min(self.max_hp, self.hp + 10)

    @property
    def is_muted(self) -> bool:
        return time.monotonic() < self.muted_until

    @property
    def mute_remaining_sec(self) -> int:
        rem = self.muted_until - time.monotonic()
        return max(0, int(rem + 0.99)) if rem > 0 else 0

    def apply_mute(self, duration_sec: float):
        now = time.monotonic()
        self.muted_until = max(self.muted_until, now + max(1.0, duration_sec))

    def clear_mute(self):
        self.muted_until = 0.0

    @property
    def label(self) -> str:
        adm = " [ADMIN]" if self.is_admin else ""
        return f"{self.nickname}#P{self.slot}{adm}"

    @property
    def class_name(self) -> str:
        return CLASSES.get(self.char_class, CLASSES["warrior"])["name"]

    @property
    def skill_name(self) -> str:
        return CLASSES.get(self.char_class, CLASSES["warrior"])["skill_name"]

    @property
    def skill_max_cd(self) -> int:
        base_cd = int(CLASSES.get(self.char_class, CLASSES["warrior"])["skill_cd"])
        reduc = int(self.equipped_amulet.get("cd_reduc", 0)) if self.equipped_amulet else 0
        return max(1, base_cd - reduc)

    @property
    def max_hp(self) -> int:
        bonus = int(self.equipped_amulet.get("max_hp_bonus", 0)) if self.equipped_amulet else 0
        return max(10, min(600, self.base_max_hp + bonus))

    @property
    def lifesteal(self) -> int:
        return int(self.equipped_amulet.get("lifesteal", 0)) if self.equipped_amulet else 0

    @property
    def gold_mult(self) -> float:
        return float(self.equipped_amulet.get("gold_mult", 1.0)) if self.equipped_amulet else 1.0

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def atk(self) -> int:
        bonus = int(self.equipped_weapon["bonus"]) if self.equipped_weapon else 0
        synergy = 2 if (self.equipped_amulet and self.equipped_amulet.get("id") == "vampiric_fang" and self.char_class == "berserker") else 0
        return max(1, min(999, self.base_atk + bonus + synergy))

    @property
    def potions_count(self) -> int:
        return sum(1 for item in self.inventory if item.get("kind") == "potion")

    def tick_cooldown(self):
        if self.skill_cd_left > 0:
            self.skill_cd_left -= 1

    def add_potion(self, count: int = 1):
        count = max(1, min(20, count))
        for _ in range(count):
            self.inventory.append({"kind": "potion", "name": "Healing Potion", "heal": self.potion_heal})

    def add_weapon(self, weapon: dict):
        w_copy = dict(weapon)
        w_copy["upgrades"] = max(0, min(20, int(w_copy.get("upgrades", 0))))
        w_copy["bonus"] = max(0, min(200, int(w_copy.get("bonus", 0))))
        w_copy["base_name"] = str(w_copy.get("base_name") or w_copy.get("name", "Weapon"))[:32]
        w_copy["name"] = format_weapon_name(w_copy)
        for item in self.inventory:
            if item.get("kind") == "weapon" and item.get("id") == w_copy.get("id"):
                if int(w_copy["bonus"]) > int(item.get("bonus", 0)):
                    item.update(w_copy)
                return
        self.inventory.append({"kind": "weapon", **w_copy})

    def add_amulet(self, amulet: dict):
        a_copy = dict(amulet)
        a_copy["level"] = max(1, min(10, int(a_copy.get("level", 1))))
        a_copy["base_name"] = str(a_copy.get("base_name") or a_copy.get("name", "Amulet"))[:32]
        a_copy["name"] = format_amulet_name(a_copy)
        a_copy["desc"] = format_amulet_desc(a_copy)
        for item in self.inventory:
            if item.get("kind") == "amulet" and item.get("id") == a_copy.get("id"):
                if int(a_copy["level"]) > int(item.get("level", 1)):
                    item.update(a_copy)
                return
        self.inventory.append({"kind": "amulet", **a_copy})

    def to_dict(self) -> dict:
        rem_mute = max(0.0, self.muted_until - time.monotonic())
        return {
            "slot": self.slot,
            "nickname": self.nickname,
            "char_class": self.char_class,
            "is_admin": self.is_admin,
            "x": self.x,
            "y": self.y,
            "facing_dx": self.facing_dx,
            "facing_dy": self.facing_dy,
            "skill_cd_left": self.skill_cd_left,
            "has_map": self.has_map,
            "mute_rem": rem_mute,
            "offenses": self.offenses,
            "level": self.level,
            "xp": self.xp,
            "next_xp": self.next_xp,
            "hp": self.hp,
            "base_max_hp": self.base_max_hp,
            "base_atk": self.base_atk,
            "potion_heal": self.potion_heal,
            "loot_bonus": self.loot_bonus,
            "gold": self.gold,
            "equipped_weapon": self.equipped_weapon,
            "equipped_amulet": self.equipped_amulet,
            "inventory": self.inventory,
        }

    @classmethod
    def from_dict(cls, data: dict, fallback_slot: int = 1, fallback_nick: str = "Hero") -> "Player":
        c_id = str(data.get("char_class", "warrior"))
        if c_id not in CLASSES:
            c_id = "warrior"
        cinfo = CLASSES[c_id]
        p = cls(
            slot=max(1, min(MAX_PLAYERS, int(data.get("slot", fallback_slot)))),
            nickname=str(data.get("nickname", fallback_nick))[:14],
            char_class=c_id,
            x=max(0, min(MAP_W - 1, int(data.get("x", 1)))),
            y=max(0, min(MAP_H - 1, int(data.get("y", 1)))),
            start_gold=max(0, min(999999, int(data.get("gold", 0)))),
            is_admin=bool(data.get("is_admin", False)),
        )
        p.facing_dx = max(-1, min(1, int(data.get("facing_dx", 1))))
        p.facing_dy = max(-1, min(1, int(data.get("facing_dy", 0))))
        if p.facing_dx == 0 and p.facing_dy == 0:
            p.facing_dx = 1
        p.skill_cd_left = max(0, min(20, int(data.get("skill_cd_left", 0))))
        p.has_map = bool(data.get("has_map", False))
        mute_rem = max(0.0, min(3600.0, float(data.get("mute_rem", 0.0))))
        p.muted_until = time.monotonic() + mute_rem if mute_rem > 0 else 0.0
        p.offenses = max(0, min(100, int(data.get("offenses", 0))))
        p.level = max(1, min(100, int(data.get("level", 1))))
        p.xp = max(0, int(data.get("xp", 0)))
        p.next_xp = max(10, int(data.get("next_xp", 25)))
        p.base_max_hp = max(10, min(500, int(data.get("base_max_hp", data.get("max_hp", cinfo["max_hp"])))))
        p.base_atk = max(1, min(200, int(data.get("base_atk", cinfo["base_atk"]))))
        p.potion_heal = max(5, min(200, int(data.get("potion_heal", cinfo["potion_heal"]))))
        p.loot_bonus = max(0, min(50, int(data.get("loot_bonus", cinfo["loot_bonus"]))))

        eq_a = data.get("equipped_amulet")
        if isinstance(eq_a, dict):
            a_copy = dict(eq_a)
            a_copy["level"] = max(1, min(10, int(a_copy.get("level", 1))))
            a_copy["base_name"] = str(a_copy.get("base_name") or a_copy.get("name", "Amulet"))[:32]
            a_copy["name"] = format_amulet_name(a_copy)
            a_copy["desc"] = format_amulet_desc(a_copy)
            p.equipped_amulet = a_copy
        else:
            p.equipped_amulet = None

        p.hp = max(0, min(p.max_hp, int(data.get("hp", p.max_hp))))

        eq = data.get("equipped_weapon")
        if isinstance(eq, dict):
            eq_copy = dict(eq)
            eq_copy["upgrades"] = max(0, min(20, int(eq_copy.get("upgrades", 0))))
            eq_copy["bonus"] = max(0, min(200, int(eq_copy.get("bonus", 0))))
            eq_copy["base_name"] = str(eq_copy.get("base_name") or eq_copy.get("name", "Weapon"))[:32]
            eq_copy["name"] = format_weapon_name(eq_copy)
            p.equipped_weapon = eq_copy
        else:
            p.equipped_weapon = None

        inv = data.get("inventory")
        restored_inv: list[dict] = []
        if isinstance(inv, list):
            for x in inv[:50]:
                if isinstance(x, dict):
                    item_copy = dict(x)
                    if item_copy.get("kind") == "weapon":
                        item_copy["upgrades"] = max(0, min(20, int(item_copy.get("upgrades", 0))))
                        item_copy["bonus"] = max(0, min(200, int(item_copy.get("bonus", 0))))
                        item_copy["base_name"] = str(item_copy.get("base_name") or item_copy.get("name", "Weapon"))[:32]
                        item_copy["name"] = format_weapon_name(item_copy)
                    elif item_copy.get("kind") == "amulet":
                        item_copy["level"] = max(1, min(10, int(item_copy.get("level", 1))))
                        item_copy["base_name"] = str(item_copy.get("base_name") or item_copy.get("name", "Amulet"))[:32]
                        item_copy["name"] = format_amulet_name(item_copy)
                        item_copy["desc"] = format_amulet_desc(item_copy)
                    restored_inv.append(item_copy)
        p.inventory = restored_inv
        return p


class Enemy:
    def __init__(self, x: int, y: int, kind: str, hp: int, atk: int, gold: int, xp: int, max_hp: int | None = None):
        self.x = x
        self.y = y
        self.kind = kind
        self.hp = hp
        self.max_hp = max_hp if max_hp is not None else hp
        self.atk = atk
        self.gold = max(0, gold)
        self.xp = xp

    @property
    def display_name(self) -> str:
        if self.kind == "boss":
            return "Crypt Warden (BOSS)"
        if self.kind == "duelist_bot":
            return "Arena Sparring Bot"
        if self.kind == "skeleton":
            return "Skeleton"
        if self.kind == "bat":
            return "Cave Bat"
        if self.kind == "archer":
            return "Bone Archer"
        return "Slime"

    def to_dict(self) -> dict:
        return {
            "x": self.x,
            "y": self.y,
            "kind": self.kind,
            "hp": self.hp,
            "max_hp": self.max_hp,
            "atk": self.atk,
            "gold": self.gold,
            "xp": self.xp,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Enemy":
        hp = max(1, min(5000, int(data["hp"])))
        max_hp = max(hp, min(5000, int(data.get("max_hp", hp))))
        kind = str(data.get("kind", "slime"))
        if kind not in ("slime", "skeleton", "boss", "duelist_bot", "bat", "archer"):
            kind = "slime"
        return cls(
            x=max(0, min(MAP_W - 1, int(data["x"]))),
            y=max(0, min(MAP_H - 1, int(data["y"]))),
            kind=kind,
            hp=hp,
            max_hp=max_hp,
            atk=max(1, min(300, int(data["atk"]))),
            gold=max(0, min(99999, int(data["gold"]))),
            xp=max(0, min(99999, int(data["xp"]))),
        )


class GameState:
    def __init__(self, coop_mode: bool = False, host_class: str = "warrior", host_nick: str = "Host", daily_seed: int | None = None):
        self.coop_mode = coop_mode
        self.pvp_enabled = False
        self.floor = 1
        self.kills = 0
        self.run_stats: dict[str, int] = {}
        self.daily_seed = daily_seed

        p1_start = min(INITIAL_PLAYER_GOLD, WORLD_TOTAL_GOLD)
        self.shop_treasury = min(INITIAL_SHOP_RESERVE, WORLD_TOTAL_GOLD - p1_start)
        self.dungeon_treasury = WORLD_TOTAL_GOLD - p1_start - self.shop_treasury

        self.players: dict[int, Player] = {
            1: Player(1, host_nick, char_class=host_class, start_gold=p1_start, is_admin=True)
        }
        self.banned_slots: set[int] = set()
        self.pending_kicks: list[int] = []
        self.vote_target_slot: int | None = None
        self.vote_voters: set[int] = set()

        self.grid: list[list[str]] = []
        self.arena_tiles: set[tuple[int, int]] = set()
        self.trap_tiles: set[tuple[int, int]] = set()
        self.shrine_tiles: set[tuple[int, int]] = set()
        self.secret_walls: set[tuple[int, int]] = set()
        self.explored: list[list[bool]] = []
        self.items: dict[tuple[int, int], dict] = {}
        self.enemies: list[Enemy] = []
        self.chat_log: list[str] = []
        self.sx = MAP_W - 2
        self.sy = MAP_H - 2
        self.msg = (
            f"Lobby ({MAX_PLAYERS} slots) | Closed Gold Pool: {WORLD_TOTAL_GOLD}g."
            if coop_mode
            else f"Solo Run | Closed Economy: {WORLD_TOTAL_GOLD}g total in world."
        )
        self.generate_floor()

    def _stat(self, player: "Player", key: str, n: int = 1):
        # Quest counters follow the local player (slot 1 = solo player / co-op host).
        if player.slot == 1:
            self.run_stats[key] = self.run_stats.get(key, 0) + n

    def total_circulating_gold(self) -> int:
        in_players = sum(p.gold for p in self.players.values())
        in_enemies = sum(e.gold for e in self.enemies)
        in_chests = sum(int(obj.get("gold", 0)) for obj in self.items.values() if obj.get("kind") == "chest")
        return self.dungeon_treasury + self.shop_treasury + in_players + in_enemies + in_chests

    def _allocate_from_dungeon_treasury(self, desired: int) -> int:
        if desired <= 0 or self.dungeon_treasury <= 0:
            return 0
        taken = min(desired, self.dungeon_treasury)
        self.dungeon_treasury -= taken
        return taken

    def _reclaim_uncollected_floor_gold(self):
        for e in self.enemies:
            self.dungeon_treasury += e.gold
            e.gold = 0
        for obj in self.items.values():
            if obj.get("kind") == "chest":
                self.dungeon_treasury += int(obj.get("gold", 0))
                obj["gold"] = 0

    def _reinvest_shop_to_dungeon(self):
        reserve_target = 140
        if self.shop_treasury > reserve_target:
            transfer = (self.shop_treasury - reserve_target) * 2 // 3
            if transfer > 0:
                self.shop_treasury -= transfer
                self.dungeon_treasury += transfer

    def _append_chat(self, line: str):
        self.chat_log.append(line)
        if len(self.chat_log) > 6:
            self.chat_log = self.chat_log[-6:]

    def next_free_slot(self) -> int | None:
        for slot in range(1, MAX_PLAYERS + 1):
            if slot not in self.players and slot not in self.banned_slots:
                return slot
        return None

    def add_coop_player(self, char_class: str = "warrior", nickname: str = "Hero") -> Player | None:
        slot = self.next_free_slot()
        if slot is None:
            return None
        p1 = self.players.get(1)
        spawn_x = p1.x if p1 else 1
        spawn_y = p1.y if p1 else 1

        occupied = {(p.x, p.y) for p in self.players.values()} | {(e.x, e.y) for e in self.enemies}
        found_spawn = False
        for radius in range(1, 8):
            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    tx, ty = spawn_x + dx, spawn_y + dy
                    if (
                        0 <= tx < MAP_W
                        and 0 <= ty < MAP_H
                        and self.grid[ty][tx] not in ("wall", "secret_wall")
                        and (tx, ty) != (self.sx, self.sy)
                        and (tx, ty) not in occupied
                    ):
                        spawn_x, spawn_y = tx, ty
                        found_spawn = True
                        break
                if found_spawn:
                    break
            if found_spawn:
                break

        start_gold = self._allocate_from_dungeon_treasury(INITIAL_PLAYER_GOLD)
        if start_gold < INITIAL_PLAYER_GOLD and self.shop_treasury > 0:
            extra = min(INITIAL_PLAYER_GOLD - start_gold, self.shop_treasury)
            self.shop_treasury -= extra
            start_gold += extra

        player = Player(slot, nickname, char_class=char_class, x=spawn_x, y=spawn_y, start_gold=start_gold)
        self.players[slot] = player
        self.reveal_around_players()
        self.msg = f"{player.label} ({player.class_name}) joined ({len(self.players)}/{MAX_PLAYERS})."
        self._append_chat(f"[System] {player.label} ({player.class_name}) joined with {start_gold}g.")
        write_mod_log(f"JOIN {player.label} class={player.class_name}")
        return player

    def remove_coop_player(self, slot: int, reason: str = "left"):
        if slot in self.players and slot != 1:
            p = self.players.pop(slot)
            if p.gold > 0:
                self.dungeon_treasury += p.gold
            self.vote_voters.discard(slot)
            if self.vote_target_slot == slot:
                self.vote_target_slot = None
                self.vote_voters.clear()
            self.msg = f"{p.label} {reason} ({p.gold}g returned to treasury)."
            self._append_chat(f"[System] {p.label} {reason}; {p.gold}g returned to treasury.")
            write_mod_log(f"{reason.upper()} {p.label} gold_returned={p.gold}")

    def _start_admin_vote(self, initiator: Player, query: str = ""):
        candidates = [p for s, p in self.players.items() if s != initiator.slot and not p.is_admin]
        if not candidates:
            self.msg = "No non-admin candidates available for admin vote."
            return
        target = None
        q = query.strip().lower()
        if q:
            if q.isdigit():
                target = next((p for p in candidates if p.slot == int(q)), None)
            if not target:
                target = next((p for p in candidates if p.nickname.lower() == q or q in p.nickname.lower()), None)
        if not target:
            target = candidates[0]

        self.vote_target_slot = target.slot
        self.vote_voters = {initiator.slot}
        line = f"[VOTE] {initiator.label} started admin vote for {target.label} (1/{self._required_votes()}). Press Y to vote!"
        self._append_chat(line)
        self.msg = line
        write_mod_log(f"VOTE_START by={initiator.label} target={target.label}")
        self._check_vote_outcome()

    def _required_votes(self) -> int:
        total = max(1, len(self.players))
        if total <= 2:
            return 2
        return max(2, (total // 2) + 1)

    def _cast_admin_vote(self, voter: Player):
        if self.vote_target_slot is None:
            self.msg = "No active admin vote. Use /vote <nick_or_slot> or O to start."
            return
        target = self.players.get(self.vote_target_slot)
        if not target or target.is_admin:
            self.vote_target_slot = None
            self.vote_voters.clear()
            self.msg = "Vote target no longer eligible."
            return
        if voter.slot in self.vote_voters:
            self.msg = f"{voter.label}: you already voted for {target.label}."
            return
        self.vote_voters.add(voter.slot)
        req = self._required_votes()
        line = f"[VOTE] {voter.label} voted for {target.label} ({len(self.vote_voters)}/{req})."
        self._append_chat(line)
        self.msg = line
        write_mod_log(f"VOTE_CAST voter={voter.label} target={target.label} count={len(self.vote_voters)}/{req}")
        self._check_vote_outcome()

    def _check_vote_outcome(self):
        if self.vote_target_slot is None:
            return
        target = self.players.get(self.vote_target_slot)
        if not target:
            self.vote_target_slot = None
            self.vote_voters.clear()
            return
        req = self._required_votes()
        if len(self.vote_voters) >= req:
            target.grant_admin_perks()
            self.vote_target_slot = None
            self.vote_voters.clear()
            line = f"[ADMIN] {target.label} won the vote and gained ADMIN (+3 ATK, +10 HP, Mute [V])!"
            self._append_chat(line)
            self.msg = line
            write_mod_log(f"ADMIN_GRANTED target={target.label}")

    def any_alive(self) -> bool:
        return any(p.alive for p in self.players.values())

    def potion_buy_price(self) -> int:
        return 20 + self.floor * 5

    def potion_sell_price(self) -> int:
        return max(8, self.potion_buy_price() // 2)

    def upgrade_price(self, player: Player) -> int:
        if not player.equipped_weapon:
            return 35 + self.floor * 6
        bonus = int(player.equipped_weapon.get("bonus", 0))
        return 30 + bonus * 8 + self.floor * 6

    def amulet_upgrade_price(self, player: Player) -> int:
        if not player.equipped_amulet:
            return 28 + self.floor * 5
        lvl = int(player.equipped_amulet.get("level", 1))
        return 25 + lvl * 14 + self.floor * 5

    def is_walkable_tile(self, x: int, y: int) -> bool:
        if not (0 <= x < MAP_W and 0 <= y < MAP_H):
            return False
        return self.grid[y][x] not in ("wall", "secret_wall")

    def player_at(self, x: int, y: int, ignore_slot: int | None = None) -> Player | None:
        for slot, p in self.players.items():
            if slot == ignore_slot or not p.alive:
                continue
            if p.x == x and p.y == y:
                return p
        return None

    def find_next_step(self, start_x: int, start_y: int, target_x: int, target_y: int) -> tuple[int, int] | None:
        if (start_x, start_y) == (target_x, target_y):
            return None

        occupied_enemies = {(e.x, e.y) for e in self.enemies if not (e.x == start_x and e.y == start_y)}
        occupied_players = {(p.x, p.y) for p in self.players.values() if p.alive and (p.x, p.y) != (target_x, target_y)}
        queue: deque[tuple[int, int]] = deque([(start_x, start_y)])
        parent: dict[tuple[int, int], tuple[int, int] | None] = {(start_x, start_y): None}

        directions = [(0, -1), (0, 1), (-1, 0), (1, 0)]
        random.shuffle(directions)

        found = False
        while queue:
            cx, cy = queue.popleft()
            if (cx, cy) == (target_x, target_y):
                found = True
                break

            for dx, dy in directions:
                nx, ny = cx + dx, cy + dy
                nxt = (nx, ny)
                if nxt in parent:
                    continue
                if not self.is_walkable_tile(nx, ny):
                    continue
                if nxt != (target_x, target_y) and (
                    nxt in occupied_enemies or nxt in occupied_players or nxt == (self.sx, self.sy)
                ):
                    continue
                parent[nxt] = (cx, cy)
                queue.append(nxt)

        if not found:
            return None

        path: list[tuple[int, int]] = []
        cur: tuple[int, int] | None = (target_x, target_y)
        while cur is not None and cur != (start_x, start_y):
            path.append(cur)
            cur = parent.get(cur)

        path.reverse()
        if not path or len(path) > ENEMY_AGGRO_RANGE:
            return None

        first_step = path[0]
        if first_step == (target_x, target_y):
            return None
        return first_step

    def has_line_of_sight(self, x0: int, y0: int, x1: int, y1: int) -> bool:
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy

        cx, cy = x0, y0
        while True:
            if (cx, cy) == (x1, y1):
                return True
            if (cx, cy) != (x0, y0) and self.grid[cy][cx] in ("wall", "secret_wall"):
                return False
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                cx += sx
            if e2 < dx:
                err += dx
                cy += sy

    def is_visible_from(self, px: int, py: int, x: int, y: int) -> bool:
        if (x, y) == (px, py):
            return True
        if (abs(x - px) + abs(y - py)) > VISION_RADIUS:
            return False
        return self.has_line_of_sight(px, py, x, y)

    def is_visible(self, x: int, y: int) -> bool:
        for p in self.players.values():
            if p.alive and self.is_visible_from(p.x, p.y, x, y):
                return True
        return False

    def reveal_around_players(self):
        for y in range(MAP_H):
            for x in range(MAP_W):
                if self.is_visible(x, y):
                    self.explored[y][x] = True

    def reveal_full_map_for_player(self, player: Player):
        player.has_map = True
        for y in range(MAP_H):
            for x in range(MAP_W):
                self.explored[y][x] = True

    def roll_weapon(self, min_tier: int = 1) -> dict:
        max_tier = min(len(WEAPONS), max(min_tier, 1 + (self.floor + 1) // 2))
        pool = [w for w in WEAPONS if min_tier <= w["tier"] <= max_tier] or WEAPONS
        weights = [w["tier"] for w in pool]
        chosen = dict(random.choices(pool, weights=weights, k=1)[0])
        chosen["name"] = format_weapon_name(chosen)
        return chosen

    def roll_amulet(self) -> dict:
        chosen = dict(random.choice(AMULETS))
        chosen["level"] = 1
        chosen["name"] = format_amulet_name(chosen)
        chosen["desc"] = format_amulet_desc(chosen)
        return chosen

    def gain_xp(self, player: Player, amount: int):
        player.xp += max(0, amount)
        leveled = False
        while player.xp >= player.next_xp:
            player.xp -= player.next_xp
            player.level += 1
            player.next_xp = int(player.next_xp * 1.45) + 10
            player.base_atk += 2
            player.base_max_hp += 8
            player.hp = player.max_hp
            leveled = True
        if leveled:
            self.msg += f" | {player.label} reached LVL {player.level}!"

    def generate_floor(self):
        if self.daily_seed is None:
            self._generate_floor_impl()
            return
        saved_state = random.getstate()
        random.seed(int(self.daily_seed) * 1000 + self.floor)
        try:
            self._generate_floor_impl()
        finally:
            random.setstate(saved_state)

    def _generate_floor_impl(self):
        self._reclaim_uncollected_floor_gold()
        self._reinvest_shop_to_dungeon()

        self.grid = [["wall" for _ in range(MAP_W)] for _ in range(MAP_H)]
        self.explored = [[False for _ in range(MAP_W)] for _ in range(MAP_H)]
        self.arena_tiles = set()
        self.trap_tiles = set()
        self.shrine_tiles = set()
        self.secret_walls = set()

        rooms = []
        for _ in range(45):
            if len(rooms) >= 7:
                break
            rw = random.randint(4, 6)
            rh = random.randint(3, 4)
            rx = random.randint(1, MAP_W - rw - 1)
            ry = random.randint(1, MAP_H - rh - 1)

            overlap = False
            for ox, oy, ow, oh in rooms:
                if not (rx + rw + 1 < ox or rx - 1 > ox + ow or ry + rh + 1 < oy or ry - 1 > oy + oh):
                    overlap = True
                    break
            if overlap:
                continue

            rooms.append((rx, ry, rw, rh))
            for y in range(ry, ry + rh):
                for x in range(rx, rx + rw):
                    self.grid[y][x] = "floor"

        for i in range(1, len(rooms)):
            x1 = rooms[i - 1][0] + rooms[i - 1][2] // 2
            y1 = rooms[i - 1][1] + rooms[i - 1][3] // 2
            x2 = rooms[i][0] + rooms[i][2] // 2
            y2 = rooms[i][1] + rooms[i][3] // 2

            cx, cy = x1, y1
            while cx != x2:
                self.grid[cy][cx] = "floor"
                cx += 1 if cx < x2 else -1
            while cy != y2:
                self.grid[cy][cx] = "floor"
                cy += 1 if cy < y2 else -1
            self.grid[y2][x2] = "floor"

        if len(rooms) >= 3:
            ax, ay, aw, ah = rooms[len(rooms) // 2]
            for y in range(ay, ay + ah):
                for x in range(ax, ax + aw):
                    self.arena_tiles.add((x, y))

        secret_room = None
        for _ in range(30):
            srw, srh = 3, 3
            srx = random.randint(2, MAP_W - srw - 2)
            sry = random.randint(2, MAP_H - srh - 2)
            if any(self.grid[y][x] == "floor" for y in range(sry - 1, sry + srh + 1) for x in range(srx - 1, srx + srw + 1)):
                continue
            secret_room = (srx, sry, srw, srh)
            for y in range(sry, sry + srh):
                for x in range(srx, srx + srw):
                    self.grid[y][x] = "floor"
            swx, swy = srx - 1, sry + 1
            if 1 <= swx < MAP_W - 1 and 1 <= swy < MAP_H - 1:
                self.grid[swy][swx] = "secret_wall"
                self.secret_walls.add((swx, swy))
            break

        r0 = rooms[0]
        base_x = r0[0] + r0[2] // 2
        base_y = r0[1] + r0[3] // 2

        all_floor_tiles = [
            (x, y)
            for y in range(1, MAP_H - 1)
            for x in range(1, MAP_W - 1)
            if self.grid[y][x] == "floor"
        ]
        all_floor_tiles.sort(key=lambda pos: abs(pos[0] - base_x) + abs(pos[1] - base_y))

        for idx, slot in enumerate(sorted(self.players.keys())):
            px, py = all_floor_tiles[idx % len(all_floor_tiles)]
            self.players[slot].x, self.players[slot].y = px, py

        last = rooms[-1]
        self.sx = last[0] + last[2] // 2
        self.sy = last[1] + last[3] // 2
        self.grid[self.sy][self.sx] = "stairs"

        spawn_coords = {(p.x, p.y) for p in self.players.values()}
        secret_coords = set()
        if secret_room:
            srx, sry, srw, srh = secret_room
            secret_coords = {(x, y) for y in range(sry, sry + srh) for x in range(srx, srx + srw)}

        free_tiles = [
            pos for pos in all_floor_tiles
            if pos not in spawn_coords and pos != (self.sx, self.sy) and pos not in self.arena_tiles and pos not in secret_coords
        ]
        random.shuffle(free_tiles)

        if free_tiles:
            s_pos = free_tiles.pop()
            self.shrine_tiles.add(s_pos)
            self.grid[s_pos[1]][s_pos[0]] = "shrine"

        trap_cnt = min(3 + self.floor // 2, 7, len(free_tiles))
        for _ in range(trap_cnt):
            t_pos = free_tiles.pop()
            self.trap_tiles.add(t_pos)
            self.grid[t_pos[1]][t_pos[0]] = "trap"

        player_count = len(self.players)
        self.items = {}
        chest_count = min(4 + player_count // 4, 10, len(free_tiles))
        for _ in range(chest_count):
            pos = free_tiles.pop()
            desired_chest_gold = random.randint(14, 24) + self.floor * 5
            actual_chest_gold = self._allocate_from_dungeon_treasury(desired_chest_gold)
            self.items[pos] = {"kind": "chest", "gold": actual_chest_gold}

        if secret_coords:
            s_free = list(secret_coords)
            random.shuffle(s_free)
            s_chest = s_free.pop()
            s_gold = self._allocate_from_dungeon_treasury(28 + self.floor * 7)
            self.items[s_chest] = {"kind": "chest", "gold": s_gold}
            if s_free:
                self.items[s_free.pop()] = {"kind": "amulet", **self.roll_amulet()}

        potion_count = min(3 + player_count // 3, 12, len(free_tiles))
        for _ in range(potion_count):
            pos = free_tiles.pop()
            self.items[pos] = {"kind": "potion", "name": "Healing Potion", "heal": 16}

        weapon_drops = min(1 + player_count // 5, 5, len(free_tiles))
        for _ in range(weapon_drops):
            pos = free_tiles.pop()
            w = self.roll_weapon()
            self.items[pos] = {"kind": "weapon", **w}

        if free_tiles:
            pos = free_tiles.pop()
            self.items[pos] = {"kind": "amulet", **self.roll_amulet()}

        if free_tiles:
            pos = free_tiles.pop()
            self.items[pos] = {"kind": "map_scroll", "name": "Floor Map Scroll"}

        self.enemies = []

        arena_candidates = [pos for pos in sorted(self.arena_tiles) if pos not in spawn_coords and pos != (self.sx, self.sy)]
        if arena_candidates:
            ax, ay = arena_candidates[len(arena_candidates) // 2]
            bot_gold = self._allocate_from_dungeon_treasury(DUEL_WAGER * 2)
            self.enemies.append(Enemy(ax, ay, "duelist_bot", 26 + self.floor * 4, 3 + self.floor, bot_gold, 15 + self.floor * 4))

        if self.floor % 3 == 0 and free_tiles:
            free_tiles.sort(key=lambda pos: abs(pos[0] - self.sx) + abs(pos[1] - self.sy))
            bx, by = free_tiles.pop(0)
            random.shuffle(free_tiles)
            boss_hp = 45 + self.floor * 12 + player_count * 6
            boss_atk = 6 + self.floor * 2
            boss_gold = self._allocate_from_dungeon_treasury(45 + self.floor * 10)
            self.enemies.append(Enemy(bx, by, "boss", boss_hp, boss_atk, boss_gold, 40 + self.floor * 10))
            self._append_chat(f"[BOSS] Crypt Warden guards Floor {self.floor}!")

        num_enemies = min(5 + self.floor + player_count // 2, len(free_tiles), 24)
        for _ in range(num_enemies):
            ex, ey = free_tiles.pop()
            roll = random.random()
            if self.floor >= 2 and roll < 0.14:
                enemy_gold = self._allocate_from_dungeon_treasury(6 + self.floor * 2)
                self.enemies.append(Enemy(ex, ey, "bat", 8 + self.floor * 2, 2 + self.floor, enemy_gold, 9 + self.floor * 3))
            elif self.floor >= 3 and roll < 0.28:
                enemy_gold = self._allocate_from_dungeon_treasury(12 + self.floor * 3)
                self.enemies.append(Enemy(ex, ey, "archer", 12 + self.floor * 3, 3 + self.floor, enemy_gold, 14 + self.floor * 4))
            elif roll < 0.66:
                hp = 10 + self.floor * 3
                atk = 2 + self.floor
                enemy_gold = self._allocate_from_dungeon_treasury(8 + self.floor * 3)
                self.enemies.append(Enemy(ex, ey, "slime", hp, atk, enemy_gold, 10 + self.floor * 3))
            else:
                hp = 16 + self.floor * 4
                atk = 4 + self.floor
                enemy_gold = self._allocate_from_dungeon_treasury(14 + self.floor * 4)
                self.enemies.append(Enemy(ex, ey, "skeleton", hp, atk, enemy_gold, 16 + self.floor * 4))

        for p in self.players.values():
            if p.has_map:
                self.reveal_full_map_for_player(p)
        self.reveal_around_players()

    def enemy_at(self, x: int, y: int) -> Enemy | None:
        for e in self.enemies:
            if e.x == x and e.y == y:
                return e
        return None

    def _damage_enemy(self, player: Player, enemy: Enemy, dmg: int, is_duel: bool = False) -> str:
        enemy.hp -= dmg
        ls = player.lifesteal
        if ls > 0 and player.alive:
            player.hp = min(player.max_hp, player.hp + ls)
        if enemy.hp <= 0:
            raw_loot = enemy.gold
            enemy.gold = 0
            bonus_gold = int(round(raw_loot * (player.gold_mult - 1.0)))
            total_loot = raw_loot
            if bonus_gold > 0:
                extra = self._allocate_from_dungeon_treasury(bonus_gold)
                total_loot += extra
            player.gold += total_loot
            was_boss = enemy.kind == "boss"
            self.kills += 1
            self._stat(player, "kills")
            self._stat(player, f"kill_{enemy.kind}")
            if enemy in self.enemies:
                self.enemies.remove(enemy)
            if was_boss:
                boss_w = self.roll_weapon(min_tier=2)
                player.add_weapon(boss_w)
                player.add_amulet(self.roll_amulet())
                self.gain_xp(player, enemy.xp)
                return f"{player.label} slew {enemy.display_name}! +{total_loot}g, +{enemy.xp} XP & {boss_w['name']}!"
            tag = "[DUEL] " if is_duel else ""
            gold_note = f"+{total_loot}g" if total_loot > 0 else "0g (treasury empty)"
            self.gain_xp(player, enemy.xp)
            return f"{tag}{player.label} defeated {enemy.display_name}! {gold_note}, +{enemy.xp} XP."
        return f"{player.label} hits {enemy.display_name} for {dmg} ({enemy.hp}/{enemy.max_hp} HP)."

    def _damage_player_pvp(self, attacker: Player, target: Player, dmg: int, is_arena_duel: bool = False) -> str:
        target.hp = max(0, target.hp - dmg)
        if target.hp <= 0:
            if is_arena_duel:
                wager = min(DUEL_WAGER, target.gold)
                target.gold -= wager
                attacker.gold += wager
                target.hp = max(1, target.max_hp // 2)
                self._append_chat(f"[DUEL] {attacker.label} won {wager}g against {target.label} on the Arena!")
                return f"[DUEL] {attacker.label} defeated {target.label} and claimed {wager}g!"
            loot = target.gold // 2
            target.gold -= loot
            attacker.gold += loot
            self._append_chat(f"[PvP] {attacker.label} defeated {target.label} and claimed {loot}g!")
            return f"[PvP] {attacker.label} killed {target.label}! Looted {loot}g."
        return f"{attacker.label} hits {target.label} for {dmg} ({target.hp}/{target.max_hp} HP)."

    def _in_arena(self, x: int, y: int) -> bool:
        return (x, y) in self.arena_tiles

    def _perform_primary_attack(self, player: Player, target_x: int | None = None, target_y: int | None = None):
        if target_x is not None and target_y is not None:
            if not (0 <= target_x < MAP_W and 0 <= target_y < MAP_H):
                return
            dist = abs(target_x - player.x) + abs(target_y - player.y)
            if dist == 0:
                self.msg = f"{player.label}: swing at an adjacent tile or enemy."
                return
            if dist > 1:
                self.msg = f"{player.label}: target is out of melee reach (1 tile)."
                return
            dx = max(-1, min(1, target_x - player.x))
            dy = max(-1, min(1, target_y - player.y))
            if dx != 0:
                dy = 0
            player.facing_dx, player.facing_dy = dx, dy
            tx, ty = player.x + dx, player.y + dy
        else:
            tx, ty = player.x + player.facing_dx, player.y + player.facing_dy

        if not (0 <= tx < MAP_W and 0 <= ty < MAP_H):
            self.msg = f"{player.label}: swing misses into edge."
            return

        if (tx, ty) in self.secret_walls:
            self.secret_walls.remove((tx, ty))
            self.grid[ty][tx] = "floor"
            self.explored[ty][tx] = True
            self.msg = f"{player.label} uncovered a SECRET PASSAGE at ({tx},{ty})!"
            self._append_chat(f"[Secret] {player.label} opened a hidden passage!")
            return

        player.tick_cooldown()
        enemy = self.enemy_at(tx, ty)
        if enemy:
            in_ar = self._in_arena(player.x, player.y) and self._in_arena(tx, ty)
            if in_ar and enemy.kind == "duelist_bot":
                wager = min(DUEL_WAGER, enemy.gold)
                enemy.gold -= wager
                player.gold += wager
                dmg = max(1, player.atk // 2 + 2)
                self.msg = f"[DUEL] {player.label} struck Sparring Bot for {dmg} & claimed {wager}g!"
                if enemy.hp - dmg <= 0:
                    if enemy in self.enemies:
                        self.enemies.remove(enemy)
                    self.gain_xp(player, enemy.xp)
                else:
                    enemy.hp -= dmg
                self.enemy_turns()
                return
            self.msg = self._damage_enemy(player, enemy, player.atk, is_duel=in_ar)
            self.enemy_turns()
            return

        other = self.player_at(tx, ty, ignore_slot=player.slot)
        if other:
            both_in_arena = self._in_arena(player.x, player.y) and self._in_arena(other.x, other.y)
            if both_in_arena or self.pvp_enabled:
                self.msg = self._damage_player_pvp(player, other, player.atk, is_arena_duel=both_in_arena)
                self.enemy_turns()
            else:
                self.msg = f"{player.label}: PvP is OFF (enter the Duel Arena or enable PvP)."
            return

        self.msg = f"{player.label} swings at ({tx},{ty}) — no target."
        self.enemy_turns()

    def _challenge_duel(self, player: Player):
        if not self._in_arena(player.x, player.y):
            self.msg = f"{player.label}: stand inside the Duel Arena (red/gold floor) to duel!"
            return
        rivals = [
            p for p in self.players.values()
            if p.slot != player.slot and p.alive and self._in_arena(p.x, p.y) and (abs(p.x - player.x) + abs(p.y - player.y)) <= 2
        ]
        if rivals:
            rival = min(rivals, key=lambda p: abs(p.x - player.x) + abs(p.y - player.y))
            if player.gold < DUEL_WAGER or rival.gold < DUEL_WAGER:
                self.msg = f"Duel requires {DUEL_WAGER}g from both fighters ({player.gold}g vs {rival.gold}g)."
                return
            dmg = max(1, player.atk // 2 + 2)
            self.msg = self._damage_player_pvp(player, rival, dmg, is_arena_duel=True)
            return

        bots = [e for e in self.enemies if e.kind == "duelist_bot" and self._in_arena(e.x, e.y) and (abs(e.x - player.x) + abs(e.y - player.y)) <= 2]
        if bots:
            bot = bots[0]
            wager = min(DUEL_WAGER, bot.gold)
            bot.gold -= wager
            player.gold += wager
            dmg = max(1, player.atk // 2 + 2)
            bot.hp -= dmg
            if bot.hp <= 0:
                if bot in self.enemies:
                    self.enemies.remove(bot)
                self.gain_xp(player, bot.xp)
                self.msg = f"[DUEL] {player.label} won {wager}g & defeated {bot.display_name}!"
            else:
                self.msg = f"[DUEL] {player.label} won {wager}g off {bot.display_name} ({bot.hp}/{bot.max_hp} HP)!"
            return

        self.msg = f"{player.label}: no rival or Sparring Bot nearby in the Arena."

    def _punish_behavior(self, player: Player, reason: str) -> str:
        player.offenses += 1
        write_mod_log(f"OFFENSE player={player.label} reason={reason} offenses={player.offenses}")
        if player.offenses >= MAX_OFFENSES_BEFORE_BAN:
            if self.coop_mode and player.slot != 1:
                self.banned_slots.add(player.slot)
                self.pending_kicks.append(player.slot)
                line = f"[BAN] {player.label} auto-banned after {player.offenses} offenses ({reason})."
                self._append_chat(line)
                write_mod_log(f"AUTOBAN player={player.label} offenses={player.offenses}")
                return line
            player.apply_mute(300.0)
            line = f"[MUTE 300s] {player.label} hit max offenses ({player.offenses}/{MAX_OFFENSES_BEFORE_BAN})."
            self._append_chat(line)
            return line

        durations = {1: 15.0, 2: 45.0}
        dur = durations.get(player.offenses, 120.0)
        player.apply_mute(dur)
        line = f"[MUTE] {player.label} muted for {int(dur)}s ({reason}, offense {player.offenses}/{MAX_OFFENSES_BEFORE_BAN})."
        self._append_chat(line)
        write_mod_log(f"MUTE player={player.label} sec={int(dur)} reason={reason}")
        return line

    def _mod_toggle_mute_nearest(self, actor: Player):
        if not actor.is_admin and actor.slot != 1:
            self.msg = f"{actor.label}: only admins/host can mute players."
            return
        candidates = [p for s, p in self.players.items() if s != actor.slot]
        if not candidates:
            self.msg = "No other players in lobby to mute/unmute."
            return
        target = min(candidates, key=lambda p: abs(p.x - actor.x) + abs(p.y - actor.y))
        if target.is_muted:
            target.clear_mute()
            line = f"[Mod] {actor.label} unmuted {target.label}."
            write_mod_log(f"UNMUTE by={actor.label} target={target.label}")
        else:
            target.apply_mute(60.0)
            line = f"[Mod] {actor.label} muted {target.label} for 60s."
            write_mod_log(f"MOD_MUTE by={actor.label} target={target.label} sec=60")
        self._append_chat(line)
        self.msg = line

    def apply_action(self, slot: int, action: dict):
        if not isinstance(action, dict):
            return
        kind = action.get("type")

        if kind == "save" and slot == 1:
            self.save_game()
            return
        if kind == "load" and slot == 1:
            self.load_game()
            return
        if kind == "toggle_pvp" and slot == 1:
            self.pvp_enabled = not self.pvp_enabled
            state_str = "ENABLED" if self.pvp_enabled else "DISABLED"
            self.msg = f"PvP is now {state_str}!"
            self._append_chat(f"[System] Host {state_str} PvP.")
            return

        if kind == "restart" and slot == 1:
            keep_slots = {s: (p.char_class, p.nickname, p.is_admin) for s, p in self.players.items()}
            self.floor = 1
            self.kills = 0
            self.run_stats = {}
            total_player_alloc = min(len(keep_slots) * INITIAL_PLAYER_GOLD, WORLD_TOTAL_GOLD - INITIAL_SHOP_RESERVE)
            per_player = total_player_alloc // max(1, len(keep_slots))
            self.players = {
                s: Player(s, nick, char_class=c, start_gold=per_player, is_admin=adm)
                for s, (c, nick, adm) in keep_slots.items()
            }
            used_by_players = sum(p.gold for p in self.players.values())
            self.shop_treasury = INITIAL_SHOP_RESERVE
            self.dungeon_treasury = max(0, WORLD_TOTAL_GOLD - used_by_players - self.shop_treasury)
            self.chat_log = []
            self.vote_target_slot = None
            self.vote_voters.clear()
            self.msg = f"New run started! World Gold Pool: {WORLD_TOTAL_GOLD}g."
            self.generate_floor()
            return

        player = self.players.get(slot)
        if not player:
            return

        if kind == "mod_mute_nearest":
            self._mod_toggle_mute_nearest(player)
            return

        if kind == "start_admin_vote":
            self._start_admin_vote(player, str(action.get("query", "")))
            return

        if kind == "cast_admin_vote":
            self._cast_admin_vote(player)
            return

        if kind == "chat":
            raw_text = str(action.get("text", ""))[:120]
            if raw_text.strip().lower().startswith("/vote"):
                parts = raw_text.strip().split(maxsplit=1)
                q = parts[1] if len(parts) > 1 else ""
                self._start_admin_vote(player, q)
                return

            if player.is_muted:
                self.msg = f"{player.label}: you are MUTED for {player.mute_remaining_sec}s!"
                return

            clean_text, filtered = sanitize_text(raw_text)
            if filtered:
                self.msg = self._punish_behavior(player, "profanity")
                return
            if not clean_text:
                return

            now = time.monotonic()
            norm_msg = clean_text.lower()
            is_duplicate = (norm_msg == player.last_msg_norm and (now - player.last_msg_ts) < 12.0)
            is_too_fast = ((now - player.last_msg_ts) < 1.2)
            player.last_msg_ts = now
            player.last_msg_norm = norm_msg

            if is_duplicate or is_too_fast:
                player.spam_strikes += 1
                reason = "duplicate spam" if is_duplicate else "fast spam"
                if player.spam_strikes >= 2:
                    player.spam_strikes = 0
                    self.msg = self._punish_behavior(player, reason)
                    return
                self.msg = f"{player.label}: slow down ({reason} warning {player.spam_strikes}/2)."
                return
            player.spam_strikes = 0

            prefix = f"{player.label}: {clean_text}"
            self._append_chat(prefix)
            self.msg = f"[Chat] {prefix}"
            return

        if kind == "signal":
            if player.is_muted:
                self.msg = f"{player.label}: muted signals for {player.mute_remaining_sec}s."
                return
            code = str(action.get("code", "1"))
            sig_text = SIGNALS.get(code)
            if sig_text:
                line = f"[Ping {player.label} ({player.x},{player.y})]: {sig_text}"
                self._append_chat(line)
                self.msg = line
            return

        if not player.alive:
            self.msg = f"{player.label} is dead — wait for an ally to reach the stairs."
            return

        if kind == "transfer_gold":
            amount = int(action.get("amount", 10))
            if amount <= 0 or player.gold < amount:
                self.msg = f"{player.label}: not enough gold to transfer."
                return
            allies = [
                p for p in self.players.values()
                if p.slot != player.slot and p.alive and (abs(p.x - player.x) + abs(p.y - player.y)) <= 2
            ]
            if not allies:
                self.msg = f"{player.label}: no ally within 2 tiles."
                return
            target = min(allies, key=lambda p: abs(p.x - player.x) + abs(p.y - player.y))
            player.gold -= amount
            target.gold += amount
            line = f"{player.label} gave {amount}g to {target.label}."
            self._append_chat(f"[Trade] {line}")
            self.msg = line
            return

        if kind == "duel_strike":
            self._challenge_duel(player)
            return

        if kind == "attack":
            tx = action.get("tx")
            ty = action.get("ty")
            if tx is not None and ty is not None:
                self._perform_primary_attack(player, int(tx), int(ty))
            else:
                self._perform_primary_attack(player)
            return

        if kind == "lockpick_result":
            success = bool(action.get("success", False))
            candidates = [(player.x, player.y)] + [
                (player.x + dx, player.y + dy)
                for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))
            ]
            chest_pos = next((pos for pos in candidates if self.items.get(pos, {}).get("kind") == "chest"), None)
            if chest_pos is None:
                self.msg = f"{player.label}: no chest nearby to pick."
                return
            obj = self.items[chest_pos]
            if not success:
                self.msg = f"{player.label}: lockpick slipped! Chest stays locked."
                self.enemy_turns()
                return
            self.items.pop(chest_pos, None)
            self._stat(player, "chests")
            base_loot = int(obj.get("gold", 0))
            bonus_loot = int(round(base_loot * (player.gold_mult - 1.0))) + 3
            extra_from_treasury = self._allocate_from_dungeon_treasury(bonus_loot)
            total_loot = base_loot + extra_from_treasury
            player.gold += total_loot
            weapon_chance = min(0.9, 0.5 + player.loot_bonus * 0.12)
            if random.random() < weapon_chance:
                w = self.roll_weapon()
                player.add_weapon(w)
                self.msg = f"{player.label} picked the lock! +{total_loot}g & {w['name']}!"
            else:
                am = self.roll_amulet()
                player.add_amulet(am)
                self.msg = f"{player.label} picked the lock! +{total_loot}g & found {am['name']}!"
            self.enemy_turns()
            return

        if kind == "move":
            dx = int(action.get("dx", 0))
            dy = int(action.get("dy", 0))
            if abs(dx) + abs(dy) != 1:
                self._append_chat(f"[Anti-Cheat] Rejected invalid step from {player.label}.")
                return
            player.facing_dx, player.facing_dy = dx, dy
            self._move_player(player, dx, dy)

        elif kind == "use_skill":
            cd_before = player.skill_cd_left
            self._activate_skill(player)
            if cd_before == 0 and player.skill_cd_left > 0:
                self._stat(player, "skills")

        elif kind == "quick_heal":
            for idx, item in enumerate(player.inventory):
                if item.get("kind") == "potion":
                    if self._use_item_at(player, idx):
                        self.enemy_turns()
                    return
            self.msg = f"{player.label}: no potions in inventory!"

        elif kind == "use_item":
            idx = int(action.get("idx", -1))
            if self._use_item_at(player, idx):
                self.enemy_turns()

        elif kind == "buy_potion":
            price = self.potion_buy_price()
            if player.gold < price:
                self.msg = f"{player.label}: need {price}g (have {player.gold}g)."
            else:
                player.gold -= price
                self.shop_treasury += price
                self._reinvest_shop_to_dungeon()
                player.add_potion(1)
                self.msg = f"{player.label} bought Healing Potion for {price}g (Shop: {self.shop_treasury}g)."

        elif kind == "upgrade_weapon":
            if not player.equipped_weapon:
                self.msg = f"{player.label}: no weapon equipped."
                return
            price = self.upgrade_price(player)
            if player.gold < price:
                self.msg = f"{player.label}: need {price}g (have {player.gold}g)."
                return
            player.gold -= price
            self.shop_treasury += price
            self._reinvest_shop_to_dungeon()
            gain = 2
            player.equipped_weapon["bonus"] = int(player.equipped_weapon.get("bonus", 0)) + gain
            player.equipped_weapon["upgrades"] = int(player.equipped_weapon.get("upgrades", 0)) + 1
            player.equipped_weapon["name"] = format_weapon_name(player.equipped_weapon)

            for item in player.inventory:
                if item.get("kind") == "weapon" and item.get("id") == player.equipped_weapon["id"]:
                    item["bonus"] = player.equipped_weapon["bonus"]
                    item["upgrades"] = player.equipped_weapon["upgrades"]
                    item["name"] = player.equipped_weapon["name"]

            self.msg = f"{player.label} forged {player.equipped_weapon['name']} for {price}g!"

        elif kind == "upgrade_amulet":
            if not player.equipped_amulet:
                self.msg = f"{player.label}: equip an amulet first to upgrade it."
                return
            cur_lvl = int(player.equipped_amulet.get("level", 1))
            if cur_lvl >= 6:
                self.msg = f"{player.label}: {player.equipped_amulet['name']} is already max level."
                return
            price = self.amulet_upgrade_price(player)
            if player.gold < price:
                self.msg = f"{player.label}: need {price}g to upgrade amulet (have {player.gold}g)."
                return
            player.gold -= price
            self.shop_treasury += price
            self._reinvest_shop_to_dungeon()

            am = player.equipped_amulet
            am["level"] = cur_lvl + 1
            if int(am.get("max_hp_bonus", 0)) > 0:
                am["max_hp_bonus"] = int(am["max_hp_bonus"]) + 4
            if int(am.get("lifesteal", 0)) > 0:
                am["lifesteal"] = int(am["lifesteal"]) + 1
            if float(am.get("gold_mult", 1.0)) > 1.0:
                am["gold_mult"] = round(float(am["gold_mult"]) + 0.15, 2)
            if int(am.get("cd_reduc", 0)) > 0:
                am["cd_reduc"] = min(2, int(am["cd_reduc"]) + 1)
            am["name"] = format_amulet_name(am)
            am["desc"] = format_amulet_desc(am)
            player.hp = min(player.max_hp, player.hp + 4)

            for item in player.inventory:
                if item.get("kind") == "amulet" and item.get("id") == am["id"]:
                    item.update(am)

            self.msg = f"{player.label} empowered {am['name']} ({am['desc']}) for {price}g!"

        elif kind == "sell_item":
            idx = int(action.get("idx", -1))
            self._sell_item_at(player, idx)

    def _sell_item_at(self, player: Player, idx: int):
        if not (0 <= idx < len(player.inventory)):
            self.msg = f"{player.label}: invalid item slot."
            return
        item = player.inventory[idx]
        if item.get("kind") == "potion":
            value = self.potion_sell_price()
            if self.shop_treasury < value:
                self.msg = f"Merchant lacks gold ({self.shop_treasury}g / {value}g needed)."
                return
            player.inventory.pop(idx)
            self.shop_treasury -= value
            player.gold += value
            self.msg = f"{player.label} sold Healing Potion for {value}g (Shop: {self.shop_treasury}g)."
            return

        if item.get("kind") == "amulet":
            if player.equipped_amulet and player.equipped_amulet.get("id") == item.get("id"):
                self.msg = f"{player.label}: unequip {item['name']} before selling."
                return
            value = 18 + (int(item.get("level", 1)) - 1) * 10
            if self.shop_treasury < value:
                self.msg = f"Merchant lacks gold ({self.shop_treasury}g / {value}g needed)."
                return
            player.inventory.pop(idx)
            self.shop_treasury -= value
            player.gold += value
            self.msg = f"{player.label} sold {item['name']} for {value}g (Shop: {self.shop_treasury}g)."
            return

        if item.get("kind") == "weapon":
            if player.equipped_weapon and player.equipped_weapon.get("id") == item.get("id"):
                self.msg = f"{player.label}: unequip or switch weapons before selling {item['name']}."
                return
            value = weapon_sell_value(item)
            if self.shop_treasury < value:
                self.msg = f"Merchant lacks gold ({self.shop_treasury}g / {value}g needed)."
                return
            player.inventory.pop(idx)
            self.shop_treasury -= value
            player.gold += value
            self.msg = f"{player.label} sold {item['name']} for {value}g (Shop: {self.shop_treasury}g)."

    def _activate_skill(self, player: Player):
        if player.skill_cd_left > 0:
            self.msg = f"{player.label}: {player.skill_name} on cooldown ({player.skill_cd_left} turns)."
            return

        cid = player.char_class
        if cid == "warrior":
            targets = [e for e in list(self.enemies) if max(abs(e.x - player.x), abs(e.y - player.y)) == 1]
            if not targets:
                self.msg = f"{player.label}: no adjacent enemies for Cleave."
                return
            player.skill_cd_left = player.skill_max_cd
            dmg = player.atk + 2
            logs = [self._damage_enemy(player, e, dmg) for e in targets]
            self.msg = "[Cleave] " + " | ".join(logs[:2])
            self.enemy_turns()

        elif cid == "mage":
            targets = [e for e in list(self.enemies) if (abs(e.x - player.x) + abs(e.y - player.y)) <= 2]
            if not targets:
                self.msg = f"{player.label}: no targets in 2-tile range for Arcane Nova."
                return
            player.skill_cd_left = player.skill_max_cd
            dmg = player.atk
            logs = [self._damage_enemy(player, e, dmg) for e in targets]
            self.msg = "[Arcane Nova] " + " | ".join(logs[:2])
            self.enemy_turns()

        elif cid == "paladin":
            healed_names = []
            for p in self.players.values():
                if p.alive and (abs(p.x - player.x) + abs(p.y - player.y)) <= 2:
                    before = p.hp
                    p.hp = min(p.max_hp, p.hp + 12)
                    if p.hp > before:
                        healed_names.append(f"{p.nickname}(+{p.hp - before})")
            if not healed_names:
                self.msg = f"{player.label}: everyone nearby is already at full HP."
                return
            player.skill_cd_left = player.skill_max_cd
            self.msg = f"[Holy Light] Restored HP: {', '.join(healed_names)}."
            self.enemy_turns()

        elif cid == "ranger":
            dx, dy = player.facing_dx, player.facing_dy
            hit_enemy = None
            hit_player = None
            for step in range(1, 5):
                tx, ty = player.x + dx * step, player.y + dy * step
                if not (0 <= tx < MAP_W and 0 <= ty < MAP_H) or self.grid[ty][tx] in ("wall", "secret_wall"):
                    break
                e = self.enemy_at(tx, ty)
                if e:
                    hit_enemy = e
                    break
                op = self.player_at(tx, ty, ignore_slot=player.slot)
                if op and (self.pvp_enabled or (self._in_arena(player.x, player.y) and self._in_arena(op.x, op.y))):
                    hit_player = op
                    break
            if not hit_enemy and not hit_player:
                self.msg = f"{player.label}: Piercing Shot found no target ahead."
                return
            player.skill_cd_left = player.skill_max_cd
            dmg = player.atk + 1
            if hit_enemy:
                self.msg = f"[Piercing Shot] {self._damage_enemy(player, hit_enemy, dmg)}"
            elif hit_player:
                both_ar = self._in_arena(player.x, player.y) and self._in_arena(hit_player.x, hit_player.y)
                self.msg = f"[Piercing Shot] {self._damage_player_pvp(player, hit_player, dmg, is_arena_duel=both_ar)}"
            self.enemy_turns()

        elif cid == "rogue":
            dx, dy = player.facing_dx, player.facing_dy
            x1, y1 = player.x + dx, player.y + dy
            x2, y2 = player.x + dx * 2, player.y + dy * 2
            if not self.is_walkable_tile(x1, y1) or self.enemy_at(x1, y1) or self.player_at(x1, y1, ignore_slot=player.slot):
                self.msg = f"{player.label}: path blocked for Shadow Blink."
                return
            player.skill_cd_left = player.skill_max_cd
            if self.is_walkable_tile(x2, y2):
                e2 = self.enemy_at(x2, y2)
                p2 = self.player_at(x2, y2, ignore_slot=player.slot)
                if e2:
                    player.x, player.y = x1, y1
                    self.reveal_around_players()
                    self.msg = f"[Shadow Blink] {self._damage_enemy(player, e2, player.atk + 3)}"
                    self.enemy_turns()
                    return
                if p2 and (self.pvp_enabled or (self._in_arena(player.x, player.y) and self._in_arena(p2.x, p2.y))):
                    player.x, player.y = x1, y1
                    self.reveal_around_players()
                    both_ar = self._in_arena(player.x, player.y) and self._in_arena(p2.x, p2.y)
                    self.msg = f"[Shadow Blink] {self._damage_player_pvp(player, p2, player.atk + 2, is_arena_duel=both_ar)}"
                    self.enemy_turns()
                    return
                if not p2 and (x2, y2) != (self.sx, self.sy):
                    player.x, player.y = x2, y2
                    self.reveal_around_players()
                    self.msg = f"[Shadow Blink] {player.label} dashed forward!"
                    self.enemy_turns()
                    return
            player.x, player.y = x1, y1
            self.reveal_around_players()
            self.msg = f"[Shadow Blink] {player.label} blinked 1 tile."
            self.enemy_turns()

        elif cid == "berserker":
            if player.hp <= 4:
                self.msg = f"{player.label}: not enough HP for Blood Rage!"
                return
            tx, ty = player.x + player.facing_dx, player.y + player.facing_dy
            e = self.enemy_at(tx, ty)
            op = self.player_at(tx, ty, ignore_slot=player.slot)
            can_hit_op = op and (self.pvp_enabled or (self._in_arena(player.x, player.y) and self._in_arena(op.x, op.y)))
            if not e and not can_hit_op:
                self.msg = f"{player.label}: face an enemy before using Blood Rage."
                return
            player.hp -= 4
            player.skill_cd_left = player.skill_max_cd
            dmg = player.atk * 2
            if e:
                self.msg = f"[Blood Rage -4 HP] {self._damage_enemy(player, e, dmg)}"
            elif op and can_hit_op:
                both_ar = self._in_arena(player.x, player.y) and self._in_arena(op.x, op.y)
                self.msg = f"[Blood Rage -4 HP] {self._damage_player_pvp(player, op, dmg, is_arena_duel=both_ar)}"
            self.enemy_turns()

    def _move_player(self, player: Player, dx: int, dy: int):
        nx, ny = player.x + dx, player.y + dy
        if not (0 <= nx < MAP_W and 0 <= ny < MAP_H):
            return

        if (nx, ny) in self.secret_walls:
            self.secret_walls.remove((nx, ny))
            self.grid[ny][nx] = "floor"
            self.explored[ny][nx] = True
            self.msg = f"{player.label} pushed open a SECRET PASSAGE!"
            self._append_chat(f"[Secret] {player.label} found a secret room!")
            return

        if self.grid[ny][nx] == "wall":
            self.explored[ny][nx] = True
            self.msg = f"{player.label}: wall blocks the path."
            return

        other = self.player_at(nx, ny, ignore_slot=player.slot)
        if other:
            both_ar = self._in_arena(player.x, player.y) and self._in_arena(other.x, other.y)
            if both_ar or self.pvp_enabled:
                player.tick_cooldown()
                self.msg = self._damage_player_pvp(player, other, player.atk, is_arena_duel=both_ar)
                self.enemy_turns()
            else:
                self.msg = f"{player.label}: tile occupied by {other.label} (press Space to swing or L in Arena)."
            return

        enemy = self.enemy_at(nx, ny)
        if enemy:
            player.tick_cooldown()
            self.msg = self._damage_enemy(player, enemy, player.atk)
            self.reveal_around_players()
            self.enemy_turns()
            return

        player.tick_cooldown()
        player.x, player.y = nx, ny
        self.reveal_around_players()

        if (nx, ny) in self.shrine_tiles:
            self.shrine_tiles.remove((nx, ny))
            self.grid[ny][nx] = "floor"
            healed = min(18, player.max_hp - player.hp)
            player.hp = min(player.max_hp, player.hp + 18)
            self.msg = f"{player.label} prayed at a Healing Shrine (+{healed} HP)!"

        if (nx, ny) in self.trap_tiles:
            trap_dmg = 4 + self.floor
            player.hp = max(0, player.hp - trap_dmg)
            self.msg = f"[TRAP] {player.label} stepped on spikes (-{trap_dmg} HP)!"
            if not player.alive:
                return

        if (nx, ny) in self.items:
            obj = self.items.get((nx, ny), {})
            kind = obj.get("kind")
            if kind == "chest":
                self.msg = f"{player.label} stands beside a Chest — press Space/F to pick lock!"
            elif kind == "potion":
                self.items.pop((nx, ny), None)
                player.add_potion(1)
                self.msg = f"{player.label} picked up a Healing Potion."
            elif kind == "weapon":
                self.items.pop((nx, ny), None)
                player.add_weapon(obj)
                self.msg = f"{player.label} picked up {obj['name']} (+{obj['bonus']} ATK)."
            elif kind == "amulet":
                self.items.pop((nx, ny), None)
                player.add_amulet(obj)
                self.msg = f"{player.label} picked up Amulet: {obj['name']} ({obj.get('desc', '')})."
            elif kind == "map_scroll":
                self.items.pop((nx, ny), None)
                self.reveal_full_map_for_player(player)
                self.msg = f"{player.label} unrolled a Floor Map Scroll! Full floor revealed."

        if (nx, ny) == (self.sx, self.sy):
            self.floor += 1
            revived = []
            for p in self.players.values():
                if p.alive:
                    p.hp = min(p.max_hp, p.hp + 8)
                else:
                    p.hp = max(1, p.max_hp // 2)
                    revived.append(p.label)
            extra = f" Revived: {', '.join(revived)}!" if revived else ""
            self.msg = f"Descended to Floor {self.floor}!{extra}"
            self.generate_floor()
            return

        self.enemy_turns()

    def _use_item_at(self, player: Player, idx: int) -> bool:
        if not (0 <= idx < len(player.inventory)):
            return False
        item = player.inventory[idx]
        if item.get("kind") == "potion":
            if player.hp >= player.max_hp:
                self.msg = f"{player.label}: HP is already full."
                return False
            healed = max(1, min(100, int(item.get("heal", player.potion_heal))))
            player.hp = min(player.max_hp, player.hp + healed)
            player.inventory.pop(idx)
            player.tick_cooldown()
            self.msg = f"{player.label} drank potion: +{healed} HP."
            return True

        if item.get("kind") == "weapon":
            player.equipped_weapon = {
                "id": str(item.get("id", "dagger")),
                "base_name": str(item.get("base_name") or item.get("name", "Weapon")),
                "name": format_weapon_name(item),
                "bonus": max(0, min(200, int(item.get("bonus", 0)))),
                "tier": max(1, min(10, int(item.get("tier", 1)))),
                "upgrades": max(0, min(20, int(item.get("upgrades", 0)))),
                "base_value": int(item.get("base_value", 12)),
            }
            self.msg = f"{player.label} equipped {player.equipped_weapon['name']} (ATK {player.atk})."
            return True

        if item.get("kind") == "amulet":
            am = dict(item)
            am["level"] = max(1, min(10, int(am.get("level", 1))))
            am["base_name"] = str(am.get("base_name") or am.get("name", "Amulet"))
            am["name"] = format_amulet_name(am)
            am["desc"] = format_amulet_desc(am)
            player.equipped_amulet = am
            player.hp = min(player.max_hp, player.hp)
            self.msg = f"{player.label} equipped Amulet: {am['name']} ({am['desc']})."
            return True

        return False

    def enemy_turns(self):
        alive_players = [p for p in self.players.values() if p.alive]
        if not alive_players:
            return

        for e in list(self.enemies):
            if e.kind == "duelist_bot" and not self._in_arena(e.x, e.y):
                continue
            nearest = min(alive_players, key=lambda p: abs(e.x - p.x) + abs(e.y - p.y))
            if e.kind == "duelist_bot" and not (self._in_arena(e.x, e.y) and self._in_arena(nearest.x, nearest.y)):
                continue
            dist = abs(e.x - nearest.x) + abs(e.y - nearest.y)
            if (
                e.kind == "archer"
                and 2 <= dist <= 4
                and (e.x == nearest.x or e.y == nearest.y)
                and self.has_line_of_sight(e.x, e.y, nearest.x, nearest.y)
            ):
                shot = max(1, e.atk - 1)
                nearest.hp = max(0, nearest.hp - shot)
                self.msg += f" | {e.display_name} shoots {nearest.label} for -{shot} HP!"
                alive_players = [p for p in self.players.values() if p.alive]
                if not alive_players:
                    return
                continue
            if dist == 1:
                nearest.hp = max(0, nearest.hp - e.atk)
                self.msg += f" | {e.display_name} hits {nearest.label} for -{e.atk} HP!"
                alive_players = [p for p in self.players.values() if p.alive]
                if not alive_players:
                    return
            else:
                for _step in range(2 if e.kind == "bat" else 1):
                    next_pos = self.find_next_step(e.x, e.y, nearest.x, nearest.y)
                    if next_pos is None:
                        break
                    e.x, e.y = next_pos
        self.reveal_around_players()

    def to_dict(self) -> dict:
        serialized_items = []
        for (x, y), obj in self.items.items():
            serialized_items.append({"x": x, "y": y, "item": obj})

        return {
            "version": 11,
            "coop_mode": self.coop_mode,
            "pvp_enabled": self.pvp_enabled,
            "map_w": MAP_W,
            "map_h": MAP_H,
            "floor": self.floor,
            "kills": self.kills,
            "run_stats": dict(self.run_stats),
            "daily_seed": self.daily_seed,
            "dungeon_treasury": self.dungeon_treasury,
            "shop_treasury": self.shop_treasury,
            "players": {str(slot): p.to_dict() for slot, p in sorted(self.players.items())},
            "banned_slots": sorted(self.banned_slots),
            "vote_target_slot": self.vote_target_slot,
            "vote_voters": sorted(self.vote_voters),
            "sx": self.sx,
            "sy": self.sy,
            "grid": self.grid,
            "arena_tiles": [[x, y] for x, y in sorted(self.arena_tiles)],
            "trap_tiles": [[x, y] for x, y in sorted(self.trap_tiles)],
            "shrine_tiles": [[x, y] for x, y in sorted(self.shrine_tiles)],
            "secret_walls": [[x, y] for x, y in sorted(self.secret_walls)],
            "explored": self.explored,
            "items": serialized_items,
            "enemies": [e.to_dict() for e in self.enemies],
            "chat_log": self.chat_log[-6:],
            "msg": self.msg,
        }

    def apply_dict(self, data: dict):
        self.coop_mode = bool(data.get("coop_mode", self.coop_mode))
        self.pvp_enabled = bool(data.get("pvp_enabled", False))
        self.floor = max(1, min(999, int(data.get("floor", 1))))
        self.kills = max(0, int(data.get("kills", 0)))
        _rs = data.get("run_stats")
        self.run_stats = (
            {str(k)[:24]: max(0, int(v)) for k, v in list(_rs.items())[:30]} if isinstance(_rs, dict) else {}
        )
        _ds = data.get("daily_seed")
        self.daily_seed = int(_ds) if _ds is not None else None
        self.dungeon_treasury = max(0, int(data.get("dungeon_treasury", 0)))
        self.shop_treasury = max(0, int(data.get("shop_treasury", 0)))
        self.banned_slots = {int(s) for s in data.get("banned_slots", []) if str(s).isdigit()}
        v_target = data.get("vote_target_slot")
        self.vote_target_slot = int(v_target) if v_target is not None else None
        self.vote_voters = {int(s) for s in data.get("vote_voters", []) if str(s).isdigit()}
        self.sx = max(0, min(MAP_W - 1, int(data.get("sx", MAP_W - 2))))
        self.sy = max(0, min(MAP_H - 1, int(data.get("sy", MAP_H - 2))))
        self.grid = [[str(cell) for cell in row] for row in data["grid"]]

        def _load_coord_set(key: str) -> set[tuple[int, int]]:
            raw = data.get(key, [])
            return {
                (int(pair[0]), int(pair[1]))
                for pair in raw
                if isinstance(pair, (list, tuple)) and len(pair) == 2
            }

        self.arena_tiles = _load_coord_set("arena_tiles")
        self.trap_tiles = _load_coord_set("trap_tiles")
        self.shrine_tiles = _load_coord_set("shrine_tiles")
        self.secret_walls = _load_coord_set("secret_walls")

        saved_explored = data.get("explored")
        if (
            isinstance(saved_explored, list)
            and len(saved_explored) == MAP_H
            and all(isinstance(row, list) and len(row) == MAP_W for row in saved_explored)
        ):
            self.explored = [[bool(cell) for cell in row] for row in saved_explored]
        else:
            self.explored = [[False for _ in range(MAP_W)] for _ in range(MAP_H)]

        raw_players = data.get("players", {})
        restored_players: dict[int, Player] = {}
        if isinstance(raw_players, dict):
            for s_key, pdata in raw_players.items():
                if isinstance(pdata, dict):
                    slot = max(1, min(MAX_PLAYERS, int(s_key)))
                    restored_players[slot] = Player.from_dict(pdata, slot, f"Hero{slot}")
        elif isinstance(raw_players, list):
            for idx, pdata in enumerate(raw_players[:MAX_PLAYERS]):
                if isinstance(pdata, dict):
                    slot = max(1, min(MAX_PLAYERS, int(pdata.get("slot", idx + 1))))
                    restored_players[slot] = Player.from_dict(pdata, slot, f"Hero{slot}")
        if not restored_players:
            restored_players[1] = Player(1, "Host", is_admin=True)
        self.players = restored_players

        restored_items: dict[tuple[int, int], dict] = {}
        for entry in data.get("items", []):
            if isinstance(entry, dict) and isinstance(entry.get("item"), dict):
                ix, iy = int(entry["x"]), int(entry["y"])
                if 0 <= ix < MAP_W and 0 <= iy < MAP_H:
                    restored_items[(ix, iy)] = dict(entry["item"])
        self.items = restored_items

        restored_enemies: list[Enemy] = []
        for edata in data.get("enemies", []):
            if isinstance(edata, dict) and int(edata.get("hp", 0)) > 0:
                restored_enemies.append(Enemy.from_dict(edata))
        self.enemies = restored_enemies

        raw_chat = data.get("chat_log", [])
        if isinstance(raw_chat, list):
            self.chat_log = [str(line)[:140] for line in raw_chat[-6:]]
        else:
            self.chat_log = []

        self.msg = str(data.get("msg", ""))[:120]
        self.reveal_around_players()

    def save_game(self, path: str = SAVE_FILE) -> bool:
        try:
            payload = self.to_dict()
            tmp_path = f"{path}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, path)
            self.msg = f"Saved to {os.path.basename(path)} (Floor {self.floor})."
            return True
        except OSError as exc:
            self.msg = f"Save failed: {exc}"
            return False

    def load_game(self, path: str = SAVE_FILE) -> bool:
        if not os.path.exists(path):
            self.msg = f"Save file {os.path.basename(path)} not found."
            return False
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or "grid" not in data:
                self.msg = "Corrupted save file."
                return False
            saved_grid = data["grid"]
            if (
                not isinstance(saved_grid, list)
                or len(saved_grid) != MAP_H
                or any(not isinstance(row, list) or len(row) != MAP_W for row in saved_grid)
            ):
                self.msg = "Map dimensions mismatch in save file."
                return False

            keep_coop = self.coop_mode
            existing_meta = {s: (p.char_class, p.nickname, p.is_admin) for s, p in self.players.items()}
            self.apply_dict(data)
            self.coop_mode = keep_coop
            if keep_coop:
                for s, (c_id, nick, adm) in existing_meta.items():
                    if s != 1 and s not in self.players and s not in self.banned_slots:
                        p = self.add_coop_player(c_id, nick)
                        if p and adm:
                            p.grant_admin_perks()
            self.msg = f"Loaded {os.path.basename(path)} (Floor {self.floor})."
            return True
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            self.msg = f"Load failed: {exc}"
            return False


class CoopServer:
    def __init__(self, state: GameState, host: str = "0.0.0.0", port: int = DEFAULT_PORT):
        self.state = state
        self.host = host
        self.port = port
        self.lock = threading.Lock()
        self.clients: dict[int, socket.socket] = {}
        self.last_action_ts: dict[int, float] = {}
        self.running = False
        self.server_sock: socket.socket | None = None
        self.local_ip = get_local_ip()

    def start(self):
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_sock.bind((self.host, self.port))
        self.server_sock.listen(MAX_PLAYERS)
        self.server_sock.settimeout(0.5)
        self.running = True
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def stop(self):
        self.running = False
        if self.server_sock:
            try:
                self.server_sock.close()
            except OSError:
                pass
        with self.lock:
            for conn in list(self.clients.values()):
                try:
                    conn.close()
                except OSError:
                    pass
            self.clients.clear()

    def _send_json(self, conn: socket.socket, payload: dict):
        raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        conn.sendall(raw)

    def _flush_pending_kicks_locked(self):
        kicks = list(self.state.pending_kicks)
        self.state.pending_kicks.clear()
        for k_slot in kicks:
            conn = self.clients.pop(k_slot, None)
            if conn:
                try:
                    self._send_json(conn, {"type": "error", "message": "Auto-banned after 5 chat/behavior offenses."})
                    conn.close()
                except OSError:
                    pass
            self.state.remove_coop_player(k_slot, reason="banned")

    def broadcast_state(self):
        self._flush_pending_kicks_locked()
        snapshot = {"type": "state", "state": self.state.to_dict()}
        dead_slots: list[int] = []
        for slot, conn in list(self.clients.items()):
            try:
                self._send_json(conn, snapshot)
            except OSError:
                dead_slots.append(slot)
        for slot in dead_slots:
            conn = self.clients.pop(slot, None)
            if conn:
                try:
                    conn.close()
                except OSError:
                    pass
            self.state.remove_coop_player(slot)

    def _is_rate_limited(self, slot: int, action_type: str) -> bool:
        if action_type == "chat":
            return False
        now = time.monotonic()
        prev = self.last_action_ts.get(slot, 0.0)
        if now - prev < ACTION_MIN_INTERVAL:
            return True
        self.last_action_ts[slot] = now
        return False

    def handle_local_action(self, slot: int, action: dict):
        with self.lock:
            if self._is_rate_limited(slot, str(action.get("type", ""))):
                return
            self.state.apply_action(slot, action)
            self.broadcast_state()

    def _accept_loop(self):
        while self.running and self.server_sock:
            try:
                conn, _addr = self.server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            char_class = "warrior"
            nickname = "Hero"
            buf = b""
            try:
                conn.settimeout(2.0)
                while b"\n" not in buf and len(buf) < 1024:
                    chunk = conn.recv(1024)
                    if not chunk:
                        break
                    buf += chunk
                conn.settimeout(None)
                if b"\n" in buf:
                    first_line, _ = buf.split(b"\n", 1)
                    hello = json.loads(first_line.decode("utf-8"))
                    if isinstance(hello, dict) and hello.get("type") == "hello":
                        req_cls = str(hello.get("char_class", "warrior"))
                        if req_cls in CLASSES:
                            char_class = req_cls
                        req_nick = str(hello.get("nickname", "Hero"))[:14]
                        clean_nick, _ = sanitize_text(req_nick)
                        if clean_nick:
                            nickname = clean_nick
            except (OSError, ValueError, json.JSONDecodeError):
                pass

            with self.lock:
                if len(self.state.players) >= MAX_PLAYERS:
                    try:
                        self._send_json(conn, {"type": "error", "message": f"Lobby full (max {MAX_PLAYERS} players)."})
                        conn.close()
                    except OSError:
                        pass
                    continue

                player = self.state.add_coop_player(char_class=char_class, nickname=nickname)
                if player is None:
                    try:
                        self._send_json(conn, {"type": "error", "message": "No free slots available or slot banned."})
                        conn.close()
                    except OSError:
                        pass
                    continue

                slot = player.slot
                self.clients[slot] = conn
                try:
                    self._send_json(conn, {"type": "welcome", "slot": slot, "state": self.state.to_dict()})
                    self.broadcast_state()
                except OSError:
                    self.clients.pop(slot, None)
                    self.state.remove_coop_player(slot)
                    continue

            threading.Thread(target=self._client_loop, args=(slot, conn), daemon=True).start()

    def _client_loop(self, slot: int, conn: socket.socket):
        buf = b""
        try:
            while self.running:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                if len(buf) > 16384:
                    break
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if isinstance(msg, dict) and msg.get("type") == "action":
                        act = msg.get("action")
                        if isinstance(act, dict):
                            with self.lock:
                                if self._is_rate_limited(slot, str(act.get("type", ""))):
                                    continue
                                self.state.apply_action(slot, act)
                                self.broadcast_state()
        except OSError:
            pass
        finally:
            with self.lock:
                self.clients.pop(slot, None)
                self.state.remove_coop_player(slot)
                self.broadcast_state()
            try:
                conn.close()
            except OSError:
                pass


class CoopClient:
    def __init__(self, host: str, port: int = DEFAULT_PORT, char_class: str = "warrior", nickname: str = "Hero"):
        self.host = host
        self.port = port
        self.char_class = char_class
        self.nickname = nickname
        self.sock: socket.socket | None = None
        self.slot = 2
        self.state = GameState(coop_mode=True)
        self.lock = threading.Lock()
        self.connected = False
        self.disconnect_reason = ""

    def connect(self) -> tuple[bool, str]:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(4.0)
            sock.connect((self.host, self.port))
            sock.settimeout(None)
            self.sock = sock

            hello = (
                json.dumps(
                    {"type": "hello", "char_class": self.char_class, "nickname": self.nickname},
                    ensure_ascii=False,
                )
                + "\n"
            ).encode("utf-8")
            sock.sendall(hello)

            buf = b""
            while b"\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    return False, "Server closed connection."
                buf += chunk
            first_line, rest = buf.split(b"\n", 1)
            msg = json.loads(first_line.decode("utf-8"))
            if msg.get("type") == "error":
                sock.close()
                return False, str(msg.get("message", "Server rejected connection."))
            if msg.get("type") != "welcome":
                sock.close()
                return False, "Unexpected handshake response."

            self.slot = int(msg.get("slot", 2))
            with self.lock:
                self.state.apply_dict(msg["state"])
            self.connected = True
            threading.Thread(target=self._recv_loop, args=(rest,), daemon=True).start()
            return True, f"Connected as {self.nickname}#P{self.slot}!"
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            return False, f"Connection error: {exc}"

    def send_action(self, action: dict):
        if not self.connected or not self.sock:
            return
        try:
            raw = (json.dumps({"type": "action", "action": action}, ensure_ascii=False) + "\n").encode("utf-8")
            self.sock.sendall(raw)
        except OSError:
            self.connected = False
            self.disconnect_reason = "Lost connection to host."

    def close(self):
        self.connected = False
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def _recv_loop(self, initial_buf: bytes):
        buf = initial_buf
        try:
            while self.connected and self.sock:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if isinstance(msg, dict):
                        if msg.get("type") == "error":
                            self.disconnect_reason = str(msg.get("message", "Kicked/banned by server."))
                            self.connected = False
                            break
                        if msg.get("type") == "state" and isinstance(msg.get("state"), dict):
                            with self.lock:
                                self.state.apply_dict(msg["state"])
        except OSError:
            pass
        finally:
            self.connected = False
            if not self.disconnect_reason:
                self.disconnect_reason = "Host closed the session."


class GameUI:
    def __init__(self, my_slot: int = 1):
        self.my_slot = my_slot
        self.modal_mode: str | None = None
        self.inv_cursor = 0
        self.shop_tab = "buy"
        self.shop_cursor = 0
        self.map_start_row = 4
        self.quest_line = ""
        self.toast_text = ""
        self.toast_until = 0.0

    def sprite_for_tile(self, st: GameState, tx: int, ty: int, enemy_map: dict[tuple[int, int], str]) -> list[str]:
        alive_at_tile = [p for p in st.players.values() if p.alive and (p.x, p.y) == (tx, ty)]
        if alive_at_tile:
            me = next((p for p in alive_at_tile if p.slot == self.my_slot), alive_at_tile[0])
            return PRE_SPRITES.get(me.char_class, PRE_SPRITES["warrior"])

        base_floor = "arena_floor" if (tx, ty) in st.arena_tiles else "floor"
        if base_floor == "floor":
            hv = tile_hash(tx, ty) % 11
            if hv == 0:
                base_floor = "floor2"
            elif hv == 1:
                base_floor = "floor3"
        is_torch = (
            st.grid[ty][tx] == "wall"
            and tile_hash(tx, ty) % 9 == 0
            and ty + 1 < MAP_H
            and st.grid[ty + 1][tx] not in ("wall", "secret_wall")
        )

        if st.is_visible(tx, ty):
            if (tx, ty) in enemy_map:
                en = st.enemy_at(tx, ty)
                if en:
                    return enemy_sprite(en.kind, en.hp, en.max_hp)
                return PRE_SPRITES[enemy_map[(tx, ty)]]
            if (tx, ty) in st.items:
                kind = st.items[(tx, ty)]["kind"]
                return PRE_SPRITES.get(kind, PRE_SPRITES["chest"])
            t = st.grid[ty][tx]
            if is_torch:
                return PRE_SPRITES["torch_a" if int(time.monotonic() * 3) % 2 == 0 else "torch_b"]
            return PRE_SPRITES.get(base_floor if t == "floor" else t, PRE_SPRITES["floor"])

        if st.explored[ty][tx]:
            t = st.grid[ty][tx]
            return PRE_SPRITES_DIM.get(base_floor if t == "floor" else t, PRE_SPRITES_DIM["floor"])

        return PRE_SPRITES["hidden"]

    def format_player_hud(self, p: Player) -> str:
        you_tag = f" {fg(245, 215, 70)}(YOU){RESET}" if p.slot == self.my_slot else ""
        mute_tag = f" {fg(235, 70, 80)}[MUTED {p.mute_remaining_sec}s]{RESET}" if p.is_muted else ""
        off_tag = f" {fg(240, 140, 45)}[W:{p.offenses}/{MAX_OFFENSES_BEFORE_BAN}]{RESET}" if p.offenses > 0 else ""
        rgb = PLAYER_COLORS[(p.slot - 1) % len(PLAYER_COLORS)]
        name_col = fg(*rgb)
        w_name = p.equipped_weapon["name"] if p.equipped_weapon else "Fists"
        a_name = p.equipped_amulet["name"] if p.equipped_amulet else "No Amulet"
        cd_txt = f"CD:{p.skill_cd_left}" if p.skill_cd_left > 0 else "READY"
        cd_col = fg(245, 160, 60) if p.skill_cd_left > 0 else fg(70, 215, 120)
        status = "" if p.alive else f" {fg(220, 60, 70)}[DEAD]{RESET}"
        return (
            f" {name_col}{p.label} [{p.class_name}]{RESET}{you_tag}{mute_tag}{off_tag}{status}: "
            f"{fg(185, 110, 235)}LVL {p.level} ({p.xp}/{p.next_xp}){RESET} | "
            f"{hp_bar(p.hp, p.max_hp)} {fg(220, 60, 70)}{p.hp}/{p.max_hp}{RESET} | "
            f"{fg(245, 160, 60)}ATK {p.atk}{RESET} ({w_name} | {a_name}) | "
            f"{cd_col}[E] {p.skill_name} ({cd_txt}){RESET} | "
            f"{fg(245, 215, 70)}{p.gold}g{RESET}"
        )

    def draw_game(self, st: GameState, net_banner: str = ""):
        lines = [MOVE_HOME]
        flr_txt = f"{fg(85, 200, 240)}Floor: {st.floor}{RESET} {fg(235, 120, 120)}Kills: {st.kills}{RESET}"
        pvp_txt = f"{fg(235, 70, 80)}PvP: ON{RESET}" if st.pvp_enabled else f"{fg(70, 215, 120)}PvP: OFF{RESET}"
        mode_txt = net_banner if net_banner else f"{fg(155, 162, 180)}Solo{RESET}"
        econ_txt = (
            f"{fg(245, 215, 70)}Economy -> Treasury: {st.dungeon_treasury}g | Shop: {st.shop_treasury}g | "
            f"World Supply: {st.total_circulating_gold()}g{RESET}"
        )

        lines.append(f" {flr_txt} | {mode_txt} | {pvp_txt} | {fg(210, 215, 225)}{st.msg[:58]:<58}{RESET}")
        lines.append(f" {econ_txt}")
        toast = self.toast_text if time.monotonic() < self.toast_until else ""
        lines.append(f" {fg(120, 230, 150)}{toast[:110]:<110}{RESET}")
        lines.append(self.quest_line or (" " + " " * 100))

        if st.vote_target_slot is not None and st.vote_target_slot in st.players:
            cand = st.players[st.vote_target_slot]
            req = st._required_votes()
            lines.append(
                f" {fg(245, 215, 70)}[ACTIVE ADMIN VOTE] Candidate: {cand.label} | Votes: {len(st.vote_voters)}/{req} | Press [Y] to vote!{RESET}"
            )

        me = st.players.get(self.my_slot)
        if me:
            lines.append(self.format_player_hud(me))
            others = [p for s, p in st.players.items() if s != self.my_slot]
            others.sort(key=lambda p: abs(p.x - me.x) + abs(p.y - me.y))
            for ally in others[:3]:
                lines.append(self.format_player_hud(ally))
            if len(others) > 3:
                alive_cnt = sum(1 for p in st.players.values() if p.alive)
                lines.append(
                    f" {fg(155, 162, 180)}... and {len(others) - 3} more players in lobby (alive: {alive_cnt}/{len(st.players)}){RESET}"
                )
        lines.append("")
        self.map_start_row = len(lines) + 1

        enemy_map = {(e.x, e.y): e.kind for e in st.enemies}
        for ty in range(MAP_H):
            for py in range(SPRITE_H):
                row_buf = [" "]
                for tx in range(MAP_W):
                    sprite = self.sprite_for_tile(st, tx, ty, enemy_map)
                    row_buf.append(sprite[py])
                lines.append("".join(row_buf))

        lines.append("")
        lines.append(f" {fg(145, 195, 235)}Lobby Chat, Votes & Pings:{RESET}")
        if st.chat_log:
            for c_line in st.chat_log[-3:]:
                lines.append(f"  {fg(220, 225, 235)}{c_line[:110]}{RESET}")
        else:
            lines.append(f"  {fg(120, 125, 140)}T: Chat (/vote <nick>) | O: Start Admin Vote | Y: Vote Yes | G: Give 10g{RESET}")

        lines.append("")
        adm_hint = " | V: Mute/Unmute" if (me and (me.is_admin or self.my_slot == 1)) else ""
        host_hint = " | P: PvP" if self.my_slot == 1 else ""
        lines.append(
            f" {fg(155, 162, 180)}WASD: Move | Space/Click: Attack/Chest | E: Skill | O: Vote Admin | Y: Vote Yes | T: Chat{host_hint}{adm_hint} | Esc: Menu{RESET}"
        )
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()

    def draw_floor_map(self, st: GameState):
        lines = [CLEAR_SCREEN]
        lines.append(f" {fg(245, 215, 70)}=== FLOOR {st.floor} OVERVIEW MAP ==={RESET}")
        lines.append(f" Legend: {fg(85, 200, 240)}@{RESET}=You  {fg(70, 215, 120)}P{RESET}=Ally  {fg(220, 60, 70)}E/B{RESET}=Enemy/Boss  {fg(245, 215, 70)}${RESET}=Chest  {fg(235, 90, 90)}A{RESET}=Arena  {fg(235, 140, 60)}^{RESET}=Trap  {fg(75, 195, 235)}+{RESET}=Shrine  {fg(245, 190, 65)}S{RESET}=Stairs")
        lines.append("")

        enemy_positions = {(e.x, e.y): ("B" if e.kind == "boss" else "E") for e in st.enemies}
        player_positions = {(p.x, p.y): p for p in st.players.values() if p.alive}

        for y in range(MAP_H):
            row = ["  "]
            for x in range(MAP_W):
                if (x, y) in player_positions:
                    p = player_positions[(x, y)]
                    if p.slot == self.my_slot:
                        row.append(f"{fg(85, 200, 240)}@{RESET}")
                    else:
                        row.append(f"{fg(70, 215, 120)}P{RESET}")
                elif not st.explored[y][x]:
                    row.append(f"{fg(50, 52, 62)}.{RESET}")
                elif st.grid[y][x] in ("wall", "secret_wall"):
                    row.append(f"{fg(135, 142, 165)}#{RESET}")
                elif (x, y) == (st.sx, st.sy):
                    row.append(f"{fg(245, 190, 65)}S{RESET}")
                elif (x, y) in enemy_positions:
                    ch = enemy_positions[(x, y)]
                    row.append(f"{fg(235, 70, 80)}{ch}{RESET}")
                elif (x, y) in st.items:
                    row.append(f"{fg(245, 215, 70)}${RESET}")
                elif (x, y) in st.shrine_tiles:
                    row.append(f"{fg(75, 195, 235)}+{RESET}")
                elif (x, y) in st.trap_tiles:
                    row.append(f"{fg(235, 140, 60)}^{RESET}")
                elif (x, y) in st.arena_tiles:
                    row.append(f"{fg(220, 90, 90)}A{RESET}")
                else:
                    row.append(f"{fg(90, 84, 108)},{RESET}")
            lines.append("".join(row))

        lines.append("")
        lines.append(f" {fg(155, 162, 180)}Press M or Esc to close map.{RESET}")
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()

    def draw_shop(self, st: GameState):
        player = st.players.get(self.my_slot)
        if not player:
            return
        lines = [CLEAR_SCREEN]
        w_name = player.equipped_weapon["name"] if player.equipped_weapon else "None"
        w_bonus = int(player.equipped_weapon["bonus"]) if player.equipped_weapon else 0
        a_name = player.equipped_amulet["name"] if player.equipped_amulet else "None"
        p_price = st.potion_buy_price()
        u_price = st.upgrade_price(player)
        au_price = st.amulet_upgrade_price(player)

        lines.append(
            f" {fg(245, 215, 70)}=== MERCHANT & FORGE — {player.label} ({player.class_name}) | Your Gold: {player.gold}g ==={RESET}"
        )
        lines.append(
            f" Weapon: {fg(85, 200, 240)}{w_name} (+{w_bonus} ATK){RESET} | Amulet: {fg(195, 115, 245)}{a_name}{RESET} | "
            f"Shop: {fg(245, 215, 70)}{st.shop_treasury}g{RESET}"
        )

        buy_tab_lbl = f"{fg(70, 215, 120)}[BUY]{RESET}" if self.shop_tab == "buy" else f"{fg(140, 145, 160)} BUY {RESET}"
        sell_tab_lbl = f"{fg(245, 190, 65)}[SELL]{RESET}" if self.shop_tab == "sell" else f"{fg(140, 145, 160)} SELL {RESET}"
        lines.append(f" Mode: {buy_tab_lbl}   {sell_tab_lbl}   {fg(155, 162, 180)}(Press Tab or A/D to switch){RESET}")
        lines.append("")

        if self.shop_tab == "buy":
            self.shop_cursor %= 3
            m1 = f"{fg(245, 215, 70)}>{RESET}" if self.shop_cursor == 0 else " "
            m2 = f"{fg(245, 215, 70)}>{RESET}" if self.shop_cursor == 1 else " "
            m3 = f"{fg(245, 215, 70)}>{RESET}" if self.shop_cursor == 2 else " "

            p_color = fg(70, 215, 120) if player.gold >= p_price else fg(220, 70, 80)
            u_color = fg(70, 215, 120) if player.equipped_weapon and player.gold >= u_price else fg(220, 70, 80)
            au_color = fg(70, 215, 120) if player.equipped_amulet and player.gold >= au_price else fg(220, 70, 80)

            lines.append(f" {m1} [1] Buy Healing Potion (+{player.potion_heal} HP) — {p_color}{p_price}g{RESET}")
            if player.equipped_weapon:
                lines.append(f" {m2} [2] Upgrade Weapon: {w_name} (+2 ATK) — {u_color}{u_price}g{RESET}")
            else:
                lines.append(f" {m2} [2] Upgrade Weapon — {fg(140, 140, 150)}no weapon equipped{RESET}")
            if player.equipped_amulet:
                lines.append(f" {m3} [3] Upgrade Amulet: {a_name} — {au_color}{au_price}g{RESET}")
            else:
                lines.append(f" {m3} [3] Upgrade Amulet — {fg(140, 140, 150)}no amulet equipped{RESET}")
        else:
            if not player.inventory:
                lines.append(" Your inventory is empty.")
            else:
                self.shop_cursor %= len(player.inventory)
                for i, item in enumerate(player.inventory):
                    marker = f"{fg(245, 215, 70)}>{RESET}" if i == self.shop_cursor else " "
                    if item.get("kind") == "potion":
                        val = st.potion_sell_price()
                        can_afford = st.shop_treasury >= val
                        v_col = fg(70, 215, 120) if can_afford else fg(220, 70, 80)
                        lines.append(f" {marker} [{i + 1}] Sell Healing Potion — {v_col}+{val}g{RESET}")
                    elif item.get("kind") == "amulet":
                        val = 18 + (int(item.get("level", 1)) - 1) * 10
                        is_eq = player.equipped_amulet and player.equipped_amulet.get("id") == item.get("id")
                        if is_eq:
                            lines.append(f" {marker} [{i + 1}] {item['name']} — {fg(140, 145, 160)}[EQUIPPED - unequip to sell]{RESET}")
                        else:
                            can_afford = st.shop_treasury >= val
                            v_col = fg(70, 215, 120) if can_afford else fg(220, 70, 80)
                            lines.append(f" {marker} [{i + 1}] Sell Amulet: {item['name']} — {v_col}+{val}g{RESET}")
                    else:
                        val = weapon_sell_value(item)
                        is_eq = player.equipped_weapon and player.equipped_weapon.get("id") == item.get("id")
                        if is_eq:
                            lines.append(f" {marker} [{i + 1}] {item['name']} (+{item['bonus']} ATK) — {fg(140, 145, 160)}[EQUIPPED - unequip to sell]{RESET}")
                        else:
                            can_afford = st.shop_treasury >= val
                            v_col = fg(70, 215, 120) if can_afford else fg(220, 70, 80)
                            lines.append(f" {marker} [{i + 1}] Sell {item['name']} (+{item['bonus']} ATK) — {v_col}+{val}g{RESET}")

        lines.append("")
        lines.append(f" {fg(210, 215, 225)}{st.msg}{RESET}")
        lines.append(f" {fg(155, 162, 180)}W/S: Select | Tab/A/D: Buy/Sell Tab | Enter: Confirm | B/Esc: Back{RESET}")
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()

    def draw_inventory(self, st: GameState):
        player = st.players.get(self.my_slot)
        if not player:
            return
        lines = [CLEAR_SCREEN]
        lines.append(
            f" {fg(245, 215, 70)}=== INVENTORY — {player.label} ({player.class_name}) | LVL {player.level} | HP {player.hp}/{player.max_hp} | ATK {player.atk} ==={RESET}"
        )
        eq_name = player.equipped_weapon["name"] if player.equipped_weapon else "None"
        eq_am = f"{player.equipped_amulet['name']} ({player.equipped_amulet.get('desc', '')})" if player.equipped_amulet else "None"
        lines.append(f" Weapon: {fg(85, 200, 240)}{eq_name}{RESET} | Amulet: {fg(195, 115, 245)}{eq_am}{RESET}")
        lines.append("")

        if not player.inventory:
            lines.append(" Inventory is empty.")
        else:
            if self.inv_cursor >= len(player.inventory):
                self.inv_cursor = max(0, len(player.inventory) - 1)
            for i, item in enumerate(player.inventory):
                marker = f"{fg(245, 215, 70)}>{RESET}" if i == self.inv_cursor else " "
                kind = item.get("kind")
                if kind == "weapon":
                    equipped_tag = (
                        f" {fg(70, 215, 120)}[EQUIPPED]{RESET}"
                        if player.equipped_weapon and player.equipped_weapon.get("id") == item.get("id")
                        else ""
                    )
                    desc = f"Weapon: {item['name']} (+{item['bonus']} ATK){equipped_tag}"
                elif kind == "amulet":
                    equipped_tag = (
                        f" {fg(70, 215, 120)}[EQUIPPED]{RESET}"
                        if player.equipped_amulet and player.equipped_amulet.get("id") == item.get("id")
                        else ""
                    )
                    desc = f"Amulet: {item['name']} ({item.get('desc', '')}){equipped_tag}"
                else:
                    desc = f"Item: {item['name']} (+{item.get('heal', player.potion_heal)} HP)"
                lines.append(f" {marker} [{i + 1}] {desc}")

        lines.append("")
        lines.append(f" {fg(210, 215, 225)}{st.msg}{RESET}")
        lines.append(f" {fg(155, 162, 180)}W/S: Select | Enter or 1-9: Use/Equip | I/Esc: Back{RESET}")
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()


def daily_seed_today() -> int:
    return int(datetime.now().strftime("%Y%m%d"))


def _score_of(entry: dict) -> int:
    try:
        return int(entry.get("score", 0))
    except (TypeError, ValueError):
        return 0


def load_scores() -> list[dict]:
    try:
        with open(SCORES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [d for d in data if isinstance(d, dict)]
    except (OSError, ValueError):
        pass
    return []


def run_score(st: "GameState") -> int:
    return st.floor * 100 + st.kills * 15 + sum(p.gold for p in st.players.values())


def record_run(st: "GameState") -> list[str]:
    host = st.players.get(1) or next(iter(st.players.values()))
    score = run_score(st)
    entry = {
        "name": host.nickname,
        "class": host.class_name,
        "floor": st.floor,
        "kills": st.kills,
        "score": score,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "daily": st.daily_seed,
    }
    scores = load_scores()
    scores.append(entry)
    scores.sort(key=_score_of, reverse=True)
    rank = next((i + 1 for i, e in enumerate(scores) if e is entry), None)
    scores = scores[:MAX_SCORES]
    try:
        tmp = f"{SCORES_FILE}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(scores, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SCORES_FILE)
    except OSError:
        pass
    daily = f" Daily {st.daily_seed}" if st.daily_seed else ""
    share = f"ASHCRYPT v{GAME_VERSION}{daily}: {host.class_name} reached floor {st.floor}, {st.kills} kills, score {score}. #ashcrypt"
    rank_txt = f"  (rank #{rank})" if rank and rank <= MAX_SCORES else ""
    return [
        f" {fg(245, 215, 70)}Run score: {score}{RESET}{rank_txt}  |  Floor {st.floor}  |  Kills {st.kills}",
        f" {fg(155, 162, 180)}Share it: {share}{RESET}",
    ]


def show_highscores():
    scores = load_scores()
    lines = [CLEAR_SCREEN, f" {fg(245, 215, 70)}=== HIGH SCORES (top {MAX_SCORES}) ==={RESET}", ""]
    if not scores:
        lines.append(" No runs recorded yet. Go die gloriously!")
    for i, e in enumerate(scores[:MAX_SCORES], 1):
        tag = f" {fg(85, 200, 240)}[Daily {e.get('daily')}]{RESET}" if e.get("daily") else ""
        lines.append(
            f" {i:>2}. {fg(245, 215, 70)}{_score_of(e):>6}{RESET}  {str(e.get('name', '?')):<14} "
            f"{str(e.get('class', '?')):<10} floor {e.get('floor', '?'):<3} kills {e.get('kills', '?'):<4} {e.get('date', '')}{tag}"
        )
    lines += ["", f" {fg(155, 162, 180)}Press any key to go back.{RESET}"]
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()
    while True:
        k = read_key()
        if not k.startswith("mouse:"):
            break


BANNER_FONT = {
    "A": [" ### ", "#   #", "#####", "#   #", "#   #"],
    "S": [" ####", "#    ", " ### ", "    #", "#### "],
    "H": ["#   #", "#   #", "#####", "#   #", "#   #"],
    "C": [" ####", "#    ", "#    ", "#    ", " ####"],
    "R": ["#### ", "#   #", "#### ", "#  # ", "#   #"],
    "Y": ["#   #", " # # ", "  #  ", "  #  ", "  #  "],
    "P": ["#### ", "#   #", "#### ", "#    ", "#    "],
    "T": ["#####", "  #  ", "  #  ", "  #  ", "  #  "],
}


def title_banner(text: str = GAME_TITLE) -> list[str]:
    out = []
    top, bottom = (250, 215, 70), (225, 60, 65)
    for row in range(5):
        t = row / 4
        col = fg(*(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
        parts = []
        for ch in text:
            glyph = BANNER_FONT.get(ch, ["     "] * 5)
            parts.append(glyph[row].replace("#", chr(9608)))
        out.append(f"   {col}{' '.join(parts)}{RESET}")
    return out


QUEST_POOL = [
    # (type, stat key, label, long text template, min target, max target)
    ("kills", "kills", "Kills", "Slay {n} monsters", 8, 18),
    ("kill_slime", "kill_slime", "Slimes", "Slay {n} Slimes", 4, 8),
    ("kill_skeleton", "kill_skeleton", "Skeletons", "Slay {n} Skeletons", 3, 6),
    ("kill_bat", "kill_bat", "Bats", "Slay {n} Cave Bats", 2, 3),
    ("kill_archer", "kill_archer", "Archers", "Slay {n} Bone Archers", 2, 3),
    ("chests", "chests", "Chests", "Pick the lock of {n} chests", 2, 4),
    ("skills", "skills", "Skills", "Use your class skill {n} times", 5, 10),
    ("floor", "", "Floor", "Descend to Floor {n}", 3, 6),
    ("boss", "kill_boss", "Warden", "Defeat the Crypt Warden", 1, 1),
]
QUEST_POINTS = 10
QUEST_ALL_BONUS = 20
QUEST_MAX_DELTA = 12  # per-sync cap: ignores huge jumps caused by loading a save


def generate_daily_quests(date_str: str) -> list[dict]:
    """Same 3 quests for everybody on a given date (deterministic)."""
    rng = random.Random(int(date_str.replace("-", "")) * 7919)
    pool = list(QUEST_POOL)
    rng.shuffle(pool)
    picked, ranged = [], 0
    for qtype, key, label, text, lo, hi in pool:
        if len(picked) >= 3:
            break
        if qtype in ("kill_bat", "kill_archer"):
            if ranged >= 1:
                continue
            ranged += 1
        n = rng.randint(lo, hi)
        picked.append(
            {"type": qtype, "key": key, "label": label, "text": text.format(n=n), "target": n, "progress": 0, "done": False}
        )
    return picked


class QuestBoard:
    def __init__(self, path: str | None = None):
        self.path = path or QUESTS_FILE
        self.data: dict | None = None
        self._last: dict[str, int] | None = None
        self._last_floor = 1

    @staticmethod
    def today() -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _fresh(self, date_str: str, old: dict | None = None) -> dict:
        old = old or {}
        return {
            "date": date_str,
            "quests": generate_daily_quests(date_str),
            "full_done": False,
            "streak": int(old.get("streak", 0)),
            "last_full_date": str(old.get("last_full_date", "")),
            "total_points": int(old.get("total_points", 0)),
        }

    def _load_file(self) -> dict | None:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("quests"), list) and d.get("date"):
                for q in d["quests"]:
                    q["target"] = max(1, int(q.get("target", 1)))
                    q["progress"] = max(0, min(q["target"], int(q.get("progress", 0))))
                    q["done"] = bool(q.get("done", False))
                return d
        except (OSError, ValueError, TypeError):
            pass
        return None

    def save(self):
        if not self.data:
            return
        try:
            tmp = f"{self.path}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def ensure_today(self):
        today = self.today()
        if self.data is None:
            self.data = self._load_file()
        if self.data is None or self.data.get("date") != today:
            self.data = self._fresh(today, self.data)
            self._last = None
            self.save()

    def reset_run(self):
        """Call when a play session starts: the next sync() only records a baseline."""
        self._last = None

    def streak_now(self) -> int:
        self.ensure_today()
        assert self.data is not None
        last = str(self.data.get("last_full_date", ""))
        yesterday = datetime.fromtimestamp(time.time() - 86400).strftime("%Y-%m-%d")
        return int(self.data.get("streak", 0)) if last in (self.today(), yesterday) else 0

    def sync(self, stats: dict, floor: int) -> list[str]:
        self.ensure_today()
        assert self.data is not None
        msgs: list[str] = []
        if self._last is None:
            self._last = dict(stats)
            self._last_floor = floor
            return msgs
        changed = False
        for q in self.data["quests"]:
            if q["done"]:
                continue
            before = q["progress"]
            if q["type"] == "floor":
                if floor == self._last_floor + 1:
                    q["progress"] = min(q["target"], max(q["progress"], floor))
            else:
                key = q["key"]
                delta = int(stats.get(key, 0)) - int(self._last.get(key, 0))
                if 0 < delta <= QUEST_MAX_DELTA:
                    q["progress"] = min(q["target"], q["progress"] + delta)
            if q["progress"] != before:
                changed = True
            if q["progress"] >= q["target"]:
                q["done"] = True
                self.data["total_points"] = int(self.data.get("total_points", 0)) + QUEST_POINTS
                msgs.append(f"QUEST COMPLETE: {q['text']} (+{QUEST_POINTS} QP)")
                changed = True
        if all(q["done"] for q in self.data["quests"]) and not self.data.get("full_done"):
            self.data["full_done"] = True
            yesterday = datetime.fromtimestamp(time.time() - 86400).strftime("%Y-%m-%d")
            if self.data.get("last_full_date") == yesterday:
                self.data["streak"] = int(self.data.get("streak", 0)) + 1
            else:
                self.data["streak"] = 1
            self.data["last_full_date"] = self.today()
            self.data["total_points"] = int(self.data.get("total_points", 0)) + QUEST_ALL_BONUS
            msgs.append(f"ALL DAILY QUESTS DONE! +{QUEST_ALL_BONUS} QP | streak {self.data['streak']} day(s)")
            changed = True
        self._last = dict(stats)
        self._last_floor = floor
        if changed:
            self.save()
        return msgs

    def summary_line(self, width: int = 118) -> str:
        self.ensure_today()
        assert self.data is not None
        parts, plain_len = [], len(" Daily Quests: ")
        for q in self.data["quests"]:
            mark = "x" if q["done"] else " "
            plain = f"[{mark}] {q['label']} {q['progress']}/{q['target']}"
            col = fg(70, 215, 120) if q["done"] else fg(215, 220, 235)
            parts.append(f"{col}{plain}{RESET}")
            plain_len += len(plain) + 2
        pad = " " * max(0, width - plain_len)
        return f" {fg(145, 195, 235)}Daily Quests:{RESET} " + "  ".join(parts) + pad


QUESTS = QuestBoard()


def show_quests():
    QUESTS.ensure_today()
    d = QUESTS.data or {}
    lines = [CLEAR_SCREEN, f" {fg(245, 215, 70)}=== DAILY QUESTS — {d.get('date', '')} ==={RESET}", ""]
    for q in d.get("quests", []):
        filled = int(round(10 * q["progress"] / max(1, q["target"])))
        bar = f"{fg(70, 215, 120)}{chr(9608) * filled}{fg(70, 72, 84)}{chr(9617) * (10 - filled)}{RESET}"
        status = f"{fg(70, 215, 120)}DONE{RESET}" if q["done"] else f"{q['progress']}/{q['target']}"
        lines.append(f"  [{'x' if q['done'] else ' '}] {q['text']:<34} {bar}  {status}")
    lines += [
        "",
        f"  Quest points: {fg(245, 215, 70)}{d.get('total_points', 0)} QP{RESET}   |   Daily streak: {fg(85, 200, 240)}{QUESTS.streak_now()}{RESET} day(s)",
        f"  Rewards: +{QUEST_POINTS} QP per quest, +{QUEST_ALL_BONUS} QP bonus for finishing all three.",
        f"  {fg(155, 162, 180)}Quests are the same for everyone and reset at local midnight.",
        f"  Progress counts in Solo and when you HOST a co-op lobby.{RESET}",
        "",
        f" {fg(155, 162, 180)}Press any key to go back.{RESET}",
    ]
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()
    while True:
        k = read_key()
        if not k.startswith("mouse:"):
            break


def draw_main_menu(cursor: int, has_save: bool, chosen_class: str, nickname: str, status_msg: str = ""):
    lines = [MOVE_HOME]
    cls_name = CLASSES.get(chosen_class, CLASSES["warrior"])["name"]
    lines.append("")
    lines.extend(title_banner())
    lines.append(f" {fg(85, 200, 240)}   v{GAME_VERSION} — MAIN MENU  |  Hero: {nickname} ({cls_name}){RESET}")
    lines.append(f" {fg(245, 215, 70)}======================================================================={RESET}")
    lines.append("")

    options = [
        ("1", "New Game: Solo Run (1 Player)"),
        ("2", f"Co-op Lobby (up to {MAX_PLAYERS} Players): Host Game (Port {DEFAULT_PORT})"),
        ("3", "Co-op Lobby: Join Game via IP"),
        ("D", f"Daily Dungeon (same map for everyone today: {daily_seed_today()})"),
        ("N", f"Set Nickname (current: {nickname})"),
        ("C", f"Choose Class (current: {cls_name})"),
        ("L", "Load Savegame (ashcrypt_save.json)" + ("" if has_save else " [no save found]")),
        ("H", "High Scores"),
        ("J", "Daily Quests (3 new every day)"),
        ("U", "Check for Updates / Wait for Auto-Update"),
        ("Q", "Quit"),
    ]

    for idx, (hotkey, label) in enumerate(options):
        marker = f" {fg(245, 215, 70)}>>{RESET}" if idx == cursor else "   "
        col = fg(235, 240, 250) if idx != 6 or has_save else fg(120, 125, 140)
        lines.append(f"{marker} [{hotkey}] {col}{label}{RESET}")

    lines.append("")
    lines.append(f" {fg(145, 195, 235)}Highlights:{RESET}")
    lines.append(f"  * Admin voting [O / /vote], anti-spam, auto-ban after {MAX_OFFENSES_BEFORE_BAN} offenses & mod log.")
    lines.append(f"  * Admin perks (+3 ATK, +10 HP, Mute [V]) & closed-loop {WORLD_TOTAL_GOLD}g economy.")
    lines.append(f"  * NEW: Daily Dungeon [D], Daily Quests [J], Cave Bats & Bone Archers, HP bars, high scores [H].")

    if status_msg:
        lines.append("")
        lines.append(f" {fg(245, 160, 60)}{status_msg}{RESET}")

    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()


def _near_chest(st: GameState, player: Player) -> bool:
    for dx, dy in ((0, 0), (0, -1), (0, 1), (-1, 0), (1, 0)):
        if st.items.get((player.x + dx, player.y + dy), {}).get("kind") == "chest":
            return True
    return False


def run_session(
    solo_state: GameState | None = None,
    server: CoopServer | None = None,
    client: CoopClient | None = None,
) -> str:
    my_slot = client.slot if client else 1
    ui = GameUI(my_slot=my_slot)
    if not client:
        QUESTS.ensure_today()
        QUESTS.reset_run()
    sys.stdout.write(ENABLE_MOUSE)
    sys.stdout.flush()

    def dispatch(action: dict):
        if server:
            server.handle_local_action(my_slot, action)
        elif client:
            client.send_action(action)
        elif solo_state:
            solo_state.apply_action(my_slot, action)

    def get_snapshot() -> tuple[GameState, str]:
        if server:
            with server.lock:
                copy_st = GameState(coop_mode=True)
                copy_st.apply_dict(server.state.to_dict())
                p_count = len(server.state.players)
            banner = f"{fg(70, 215, 120)}HOST {server.local_ip}:{server.port} ({p_count}/{MAX_PLAYERS}){RESET}"
            return copy_st, banner
        if client:
            with client.lock:
                copy_st = GameState(coop_mode=True)
                copy_st.apply_dict(client.state.to_dict())
                p_count = len(client.state.players)
            banner = f"{fg(195, 115, 245)}CLIENT P{client.slot} ({p_count}/{MAX_PLAYERS}){RESET}"
            return copy_st, banner
        assert solo_state is not None
        if solo_state.daily_seed:
            return solo_state, f"{fg(85, 200, 240)}DAILY {solo_state.daily_seed}{RESET}"
        return solo_state, f"{fg(155, 162, 180)}Solo{RESET}"

    try:
        while True:
            if client and not client.connected:
                return client.disconnect_reason or "Disconnected from server."

            st, banner = get_snapshot()

            if not client:
                for quest_msg in QUESTS.sync(st.run_stats, st.floor):
                    ui.toast_text = quest_msg
                    ui.toast_until = time.monotonic() + 7.0
                ui.quest_line = QUESTS.summary_line()

            if ui.modal_mode == "shop":
                ui.draw_shop(st)
            elif ui.modal_mode == "inv":
                ui.draw_inventory(st)
            elif ui.modal_mode == "map":
                ui.draw_floor_map(st)
            else:
                ui.draw_game(st, banner)

            if not st.any_alive():
                print(f"\n {fg(235, 70, 80)}The entire party fell on Floor {st.floor}!{RESET}")
                if not client:
                    for summary_line in record_run(st):
                        print(summary_line)
                if client:
                    print(" Wait for the host to restart, or press M / Esc to return to menu.")
                else:
                    print(" Press R to restart run, L to load savegame, or Esc for main menu.")

                while True:
                    if client and not client.connected:
                        return client.disconnect_reason or "Disconnected from server."
                    st_check, _ = get_snapshot()
                    if st_check.any_alive():
                        sys.stdout.write(CLEAR_SCREEN)
                        break
                    if key_available():
                        k = read_key()
                        if k == "esc":
                            return ""
                        if not client and k == "r":
                            sys.stdout.write(CLEAR_SCREEN)
                            dispatch({"type": "restart"})
                            break
                        if not client and k in ("l", "f9"):
                            sys.stdout.write(CLEAR_SCREEN)
                            dispatch({"type": "load"})
                            break
                    time.sleep(0.05)
                continue

            if not key_available():
                time.sleep(0.04)
                continue

            key = read_key()

            if ui.modal_mode == "map":
                if key in ("m", "esc", "q", "enter", "space"):
                    ui.modal_mode = None
                    sys.stdout.write(CLEAR_SCREEN)
                continue

            if ui.modal_mode == "shop":
                player = st.players.get(my_slot)
                if key in ("b", "esc", "q"):
                    ui.modal_mode = None
                    sys.stdout.write(CLEAR_SCREEN)
                elif key in ("tab", "a", "d"):
                    ui.shop_tab = "sell" if ui.shop_tab == "buy" else "buy"
                    ui.shop_cursor = 0
                elif ui.shop_tab == "buy":
                    if key == "w":
                        ui.shop_cursor = (ui.shop_cursor - 1) % 3
                    elif key == "s":
                        ui.shop_cursor = (ui.shop_cursor + 1) % 3
                    elif key == "enter":
                        act_map = {0: "buy_potion", 1: "upgrade_weapon", 2: "upgrade_amulet"}
                        dispatch({"type": act_map.get(ui.shop_cursor, "buy_potion")})
                    elif key == "1":
                        dispatch({"type": "buy_potion"})
                    elif key == "2":
                        dispatch({"type": "upgrade_weapon"})
                    elif key == "3":
                        dispatch({"type": "upgrade_amulet"})
                else:
                    inv_len = len(player.inventory) if player else 0
                    if key == "w" and inv_len > 0:
                        ui.shop_cursor = (ui.shop_cursor - 1) % inv_len
                    elif key == "s" and inv_len > 0:
                        ui.shop_cursor = (ui.shop_cursor + 1) % inv_len
                    elif key == "enter" and inv_len > 0:
                        dispatch({"type": "sell_item", "idx": ui.shop_cursor})
                    elif key.isdigit() and key != "0":
                        idx = int(key) - 1
                        if 0 <= idx < inv_len:
                            dispatch({"type": "sell_item", "idx": idx})
                continue

            if ui.modal_mode == "inv":
                player = st.players.get(my_slot)
                inv_len = len(player.inventory) if player else 0
                if key in ("i", "esc", "q"):
                    ui.modal_mode = None
                    sys.stdout.write(CLEAR_SCREEN)
                elif key == "w" and inv_len > 0:
                    ui.inv_cursor = (ui.inv_cursor - 1) % inv_len
                elif key == "s" and inv_len > 0:
                    ui.inv_cursor = (ui.inv_cursor + 1) % inv_len
                elif key == "enter" and inv_len > 0:
                    dispatch({"type": "use_item", "idx": ui.inv_cursor})
                    ui.modal_mode = None
                    sys.stdout.write(CLEAR_SCREEN)
                elif key.isdigit() and key != "0":
                    idx = int(key) - 1
                    if 0 <= idx < inv_len:
                        dispatch({"type": "use_item", "idx": idx})
                        ui.modal_mode = None
                        sys.stdout.write(CLEAR_SCREEN)
                continue

            if key == "esc":
                return ""
            elif key.startswith("mouse:"):
                parts = key.split(":")
                if len(parts) == 3:
                    col, row = int(parts[1]), int(parts[2])
                    tx = (col - 2) // (SPRITE_W * 2)
                    ty = (row - ui.map_start_row) // SPRITE_H
                    if 0 <= tx < MAP_W and 0 <= ty < MAP_H:
                        me = st.players.get(my_slot)
                        if me and me.alive and _near_chest(st, me) and st.items.get((tx, ty), {}).get("kind") == "chest":
                            gold_amt = int(st.items[(tx, ty)].get("gold", 0))
                            ok = run_lockpick_minigame(gold_amt)
                            sys.stdout.write(CLEAR_SCREEN)
                            dispatch({"type": "lockpick_result", "success": ok})
                        else:
                            dispatch({"type": "attack", "tx": tx, "ty": ty})
            elif key == "space":
                me = st.players.get(my_slot)
                if me and me.alive and _near_chest(st, me):
                    gold_amt = 15
                    for dx, dy in ((0, 0), (0, -1), (0, 1), (-1, 0), (1, 0)):
                        it = st.items.get((me.x + dx, me.y + dy))
                        if it and it.get("kind") == "chest":
                            gold_amt = int(it.get("gold", 0))
                            break
                    ok = run_lockpick_minigame(gold_amt)
                    sys.stdout.write(CLEAR_SCREEN)
                    dispatch({"type": "lockpick_result", "success": ok})
                else:
                    dispatch({"type": "attack"})
            elif key == "f":
                dispatch({"type": "lockpick_result", "success": True})
            elif key == "l":
                dispatch({"type": "duel_strike"})
            elif key == "m":
                ui.modal_mode = "map"
                sys.stdout.write(CLEAR_SCREEN)
            elif key == "o":
                sys.stdout.write(CLEAR_SCREEN)
                cand_q = prompt_line("ADMIN VOTE", "Candidate slot or nickname (blank = first)", default="", allow_spaces=False, max_len=20)
                sys.stdout.write(CLEAR_SCREEN)
                if cand_q is not None:
                    dispatch({"type": "start_admin_vote", "query": cand_q})
            elif key == "y":
                dispatch({"type": "cast_admin_vote"})
            elif key == "t":
                me_p = st.players.get(my_slot)
                if me_p and me_p.is_muted:
                    dispatch({"type": "chat", "text": ""})
                else:
                    sys.stdout.write(CLEAR_SCREEN)
                    msg_txt = prompt_line("LOBBY CHAT", "Message (/vote <nick>)", allow_spaces=True, max_len=120)
                    sys.stdout.write(CLEAR_SCREEN)
                    if msg_txt:
                        dispatch({"type": "chat", "text": msg_txt})
            elif key in ("1", "2", "3", "4"):
                dispatch({"type": "signal", "code": key})
            elif key == "g":
                dispatch({"type": "transfer_gold", "amount": 10})
            elif key == "e":
                dispatch({"type": "use_skill"})
            elif key == "p" and not client:
                dispatch({"type": "toggle_pvp"})
            elif key == "v":
                me_p = st.players.get(my_slot)
                if me_p and (me_p.is_admin or not client):
                    dispatch({"type": "mod_mute_nearest"})
            elif key == "w":
                dispatch({"type": "move", "dx": 0, "dy": -1})
            elif key == "s":
                dispatch({"type": "move", "dx": 0, "dy": 1})
            elif key == "a":
                dispatch({"type": "move", "dx": -1, "dy": 0})
            elif key == "d":
                dispatch({"type": "move", "dx": 1, "dy": 0})
            elif key == "h":
                dispatch({"type": "quick_heal"})
            elif key == "i":
                ui.inv_cursor = 0
                ui.modal_mode = "inv"
            elif key == "b":
                ui.shop_tab = "buy"
                ui.shop_cursor = 0
                ui.modal_mode = "shop"
            elif key in ("k", "f5") and not client:
                dispatch({"type": "save"})
            elif key in ("x", "f9") and not client:
                sys.stdout.write(CLEAR_SCREEN)
                dispatch({"type": "load"})
    finally:
        sys.stdout.write(DISABLE_MOUSE)
        sys.stdout.flush()


def main():
    sys.stdout.write(HIDE_CURSOR + CLEAR_SCREEN)
    menu_cursor = 0
    menu_status = ""
    chosen_class = "warrior"
    nickname = "Ashwalker"

    if UPDATE_URL:
        status, remote_ver, info = check_remote_update(UPDATE_URL)
        if status == "update_available":
            ok, msg = apply_remote_update(info)
            if ok:
                sys.stdout.write(f" {fg(70, 215, 120)}{msg} Restarting to v{remote_ver}...{RESET}\n")
                sys.stdout.flush()
                time.sleep(0.8)
                restart_process()
            else:
                menu_status = msg

    try:
        while True:
            has_save = os.path.exists(SAVE_FILE)
            draw_main_menu(menu_cursor, has_save, chosen_class, nickname, menu_status)
            key = read_key()
            menu_status = ""

            if key.startswith("mouse:"):
                continue
            if key == "w":
                menu_cursor = (menu_cursor - 1) % 11
            elif key == "s":
                menu_cursor = (menu_cursor + 1) % 11
            elif key == "q":
                return
            else:
                chosen = None
                if key == "1":
                    chosen = 0
                elif key == "2":
                    chosen = 1
                elif key == "3":
                    chosen = 2
                elif key == "d":
                    chosen = 3
                elif key == "n":
                    chosen = 4
                elif key == "c":
                    chosen = 5
                elif key in ("l", "f9"):
                    chosen = 6
                elif key == "h":
                    chosen = 7
                elif key == "j":
                    chosen = 8
                elif key == "u":
                    chosen = 9
                elif key == "enter":
                    chosen = menu_cursor

                if chosen == 0:
                    sys.stdout.write(CLEAR_SCREEN)
                    solo = GameState(coop_mode=False, host_class=chosen_class, host_nick=nickname)
                    menu_status = run_session(solo_state=solo)
                    sys.stdout.write(CLEAR_SCREEN)

                elif chosen == 1:
                    host_state = GameState(coop_mode=True, host_class=chosen_class, host_nick=nickname)
                    srv = CoopServer(host_state, port=DEFAULT_PORT)
                    try:
                        srv.start()
                        sys.stdout.write(CLEAR_SCREEN)
                        menu_status = run_session(server=srv)
                    except OSError as exc:
                        menu_status = f"Failed to start server on port {DEFAULT_PORT}: {exc}"
                    finally:
                        srv.stop()
                        sys.stdout.write(CLEAR_SCREEN)

                elif chosen == 2:
                    sys.stdout.write(CLEAR_SCREEN)
                    ip = prompt_line("JOIN CO-OP LOBBY", "Host IP address", default="127.0.0.1", allow_spaces=False)
                    sys.stdout.write(CLEAR_SCREEN)
                    if ip:
                        cli = CoopClient(host=ip, port=DEFAULT_PORT, char_class=chosen_class, nickname=nickname)
                        ok, msg = cli.connect()
                        if ok:
                            menu_status = run_session(client=cli)
                            cli.close()
                        else:
                            menu_status = msg
                        sys.stdout.write(CLEAR_SCREEN)

                elif chosen == 4:
                    sys.stdout.write(CLEAR_SCREEN)
                    new_nick = prompt_line("SET NICKNAME", "Enter nickname (max 14 chars)", default=nickname, allow_spaces=False, max_len=14)
                    sys.stdout.write(CLEAR_SCREEN)
                    if new_nick:
                        clean_nick, filtered = sanitize_text(new_nick)
                        if clean_nick:
                            nickname = clean_nick[:14]
                            menu_status = f"Nickname set to: {nickname}" + (" (profanity filtered)" if filtered else "")

                elif chosen == 5:
                    sys.stdout.write(CLEAR_SCREEN)
                    picked = choose_class_ui(chosen_class)
                    sys.stdout.write(CLEAR_SCREEN)
                    if picked:
                        chosen_class = picked
                        menu_status = f"Selected class: {CLASSES[chosen_class]['name']}."

                elif chosen == 6:
                    solo = GameState(coop_mode=False, host_class=chosen_class, host_nick=nickname)
                    if solo.load_game():
                        sys.stdout.write(CLEAR_SCREEN)
                        menu_status = run_session(solo_state=solo)
                        sys.stdout.write(CLEAR_SCREEN)
                    else:
                        menu_status = solo.msg

                elif chosen == 9:
                    sys.stdout.write(CLEAR_SCREEN)
                    update_wait_screen(UPDATE_URL)
                    sys.stdout.write(CLEAR_SCREEN)

                elif chosen == 3:
                    sys.stdout.write(CLEAR_SCREEN)
                    daily = GameState(coop_mode=False, host_class=chosen_class, host_nick=nickname, daily_seed=daily_seed_today())
                    menu_status = run_session(solo_state=daily)
                    sys.stdout.write(CLEAR_SCREEN)

                elif chosen == 7:
                    show_highscores()
                    sys.stdout.write(CLEAR_SCREEN)

                elif chosen == 8:
                    show_quests()
                    sys.stdout.write(CLEAR_SCREEN)

                elif chosen == 10:
                    return

            time.sleep(0.01)
    finally:
        sys.stdout.write(DISABLE_MOUSE + SHOW_CURSOR + RESET + "\n")


if __name__ == "__main__":
    main()