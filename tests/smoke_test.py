"""Headless smoke tests for ASHCRYPT (no terminal needed, stdlib only).

Run:  python tests/smoke_test.py
"""
import contextlib
import importlib.util
import io
import json
import os
import random
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("ashcrypt", os.path.join(ROOT, "ashcrypt.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

tmp = tempfile.mkdtemp()
g.SCORES_FILE = os.path.join(tmp, "scores.json")
g.SAVE_FILE = os.path.join(tmp, "save.json")


def flat_room(st, px=3, py=3):
    for y in range(g.MAP_H):
        for x in range(g.MAP_W):
            st.grid[y][x] = "floor"
    st.trap_tiles, st.shrine_tiles, st.items, st.enemies = set(), set(), {}, []
    st.sx, st.sy = g.MAP_W - 2, g.MAP_H - 2
    st.grid[st.sy][st.sx] = "stairs"
    p = st.players[1]
    p.x, p.y = px, py
    return p


def test_daily_determinism():
    a = g.GameState(daily_seed=20261206)
    b = g.GameState(daily_seed=20261206)
    assert a.grid == b.grid
    assert [(e.x, e.y, e.kind) for e in a.enemies] == [(e.x, e.y, e.kind) for e in b.enemies]
    assert a.grid != g.GameState(daily_seed=20261207).grid


def test_fuzz_all_classes():
    kinds = set()
    for cls in g.CLASSES:
        for seed in range(4):
            random.seed(seed)
            st = g.GameState(host_class=cls)
            st.floor = 6
            st.generate_floor()
            ui = g.GameUI(1)
            for step in range(300):
                st.apply_action(1, random.choice([
                    {"type": "move", "dx": 1, "dy": 0}, {"type": "move", "dx": -1, "dy": 0},
                    {"type": "move", "dx": 0, "dy": 1}, {"type": "move", "dx": 0, "dy": -1},
                    {"type": "attack"}, {"type": "use_skill"}, {"type": "quick_heal"},
                    {"type": "lockpick_result", "success": True},
                ]))
                kinds.update(e.kind for e in st.enemies)
                st.players[1].hp = max(st.players[1].hp, 10)
                if step % 50 == 0:
                    emap = {(e.x, e.y): e.kind for e in st.enemies}
                    for ty in range(g.MAP_H):
                        for tx in range(g.MAP_W):
                            assert len(ui.sprite_for_tile(st, tx, ty, emap)) == g.SPRITE_H
                    with contextlib.redirect_stdout(io.StringIO()):
                        ui.draw_game(st, "x")
                        ui.draw_floor_map(st)
    assert {"bat", "archer"} <= kinds, kinds


def test_enemy_ai():
    st = g.GameState()
    p = flat_room(st)
    hp0 = p.hp
    st.enemies = [g.Enemy(3, 6, "archer", 20, 5, 0, 5)]
    st.enemy_turns()
    assert p.hp == hp0 - 4
    bat = g.Enemy(3, 9, "bat", 10, 3, 0, 5)
    st.enemies = [bat]
    st.enemy_turns()
    assert (bat.x, bat.y) == (3, 7), (bat.x, bat.y)  # bats move 2 tiles per turn


def test_save_load_and_scores():
    st = g.GameState(daily_seed=20261206)
    st.kills = 7
    st.run_stats = {"kills": 7, "kill_bat": 2}
    st.enemies.append(g.Enemy(5, 5, "bat", 5, 2, 0, 3))
    assert st.save_game(g.SAVE_FILE)
    st2 = g.GameState()
    assert st2.load_game(g.SAVE_FILE), st2.msg
    assert st2.kills == 7 and st2.daily_seed == 20261206 and st2.run_stats["kill_bat"] == 2
    assert any(e.kind == "bat" for e in st2.enemies)
    assert g.record_run(st) and g.record_run(st2)
    assert len(g.load_scores()) == 2


def test_quest_generation():
    assert g.generate_daily_quests("2026-12-06") == g.generate_daily_quests("2026-12-06")
    variants = {json.dumps(g.generate_daily_quests(f"2026-12-{d:02d}")) for d in range(1, 15)}
    assert len(variants) > 1
    for d in range(1, 29):
        qs = g.generate_daily_quests(f"2026-11-{d:02d}")
        assert len(qs) == 3 and len({q["type"] for q in qs}) == 3
        assert sum(q["type"] in ("kill_bat", "kill_archer") for q in qs) <= 1


def test_quest_progress_and_streak():
    path = os.path.join(tmp, "quests.json")
    q = g.QuestBoard(path=path)
    q.ensure_today()
    q.data["quests"] = [
        {"type": "kills", "key": "kills", "label": "Kills", "text": "Slay 3 monsters", "target": 3, "progress": 0, "done": False},
        {"type": "floor", "key": "", "label": "Floor", "text": "Descend to Floor 2", "target": 2, "progress": 0, "done": False},
        {"type": "chests", "key": "chests", "label": "Chests", "text": "Pick 1 chest", "target": 1, "progress": 0, "done": False},
    ]
    assert q.sync({}, 1) == []  # baseline only
    assert any("Slay 3" in m for m in q.sync({"kills": 3}, 1))
    assert any("Floor 2" in m for m in q.sync({"kills": 3}, 2))
    msgs = q.sync({"kills": 3, "chests": 1}, 2)
    assert any("ALL DAILY QUESTS DONE" in m for m in msgs)
    assert q.data["streak"] == 1 and q.data["total_points"] == 3 * g.QUEST_POINTS + g.QUEST_ALL_BONUS
    assert "Kills 3/3" in g.re.sub(r"\x1b\[[0-9;]*m", "", q.summary_line())
    q2 = g.QuestBoard(path=path)
    q2.ensure_today()
    assert q2.data["full_done"] and q2.streak_now() == 1
    # a huge jump (e.g. loading a save) must not complete quests
    q3 = g.QuestBoard(path=os.path.join(tmp, "q3.json"))
    q3.ensure_today()
    q3.data["quests"][0].update(type="kills", key="kills", target=5, progress=0, done=False)
    q3.reset_run(); q3.sync({"kills": 0}, 1)
    q3.sync({"kills": 50}, 1)
    assert q3.data["quests"][0]["progress"] == 0


def test_stats_hooks():
    st = g.GameState()
    p = flat_room(st)
    p.facing_dx, p.facing_dy = 1, 0
    st.enemies = [g.Enemy(4, 3, "slime", 1, 1, 0, 1)]
    st.apply_action(1, {"type": "attack"})
    assert st.run_stats.get("kills") == 1 and st.run_stats.get("kill_slime") == 1
    st.enemies = [g.Enemy(4, 3, "skeleton", 99, 1, 0, 1)]
    p.hp = p.max_hp
    st.apply_action(1, {"type": "use_skill"})
    assert st.run_stats.get("skills") == 1


def test_ui_and_misc():
    assert len(g.title_banner()) == 5
    assert g.enemy_sprite("skeleton", 5, 20) != g.PRE_SPRITES["skeleton"]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        g.draw_main_menu(0, False, "warrior", "Tester", "hi")
    assert "Daily Dungeon" in buf.getvalue() and "Daily Quests" in buf.getvalue()
    srv, cp = g.GameState(coop_mode=True), g.GameState(coop_mode=True)
    srv.run_stats = {"kills": 3}
    cp.apply_dict(srv.to_dict())
    assert cp.run_stats == {"kills": 3}
    ok, msg = g.apply_remote_update("http://example.com/x.py")
    assert not ok and "HTTPS" in msg


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                import traceback
                traceback.print_exc()
                print(f"FAIL {name}: {exc!r}")
    print("ALL TESTS PASSED" if not failed else f"{failed} TEST(S) FAILED")
    sys.exit(1 if failed else 0)
