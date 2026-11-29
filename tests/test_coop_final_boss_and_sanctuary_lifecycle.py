# copyright 2026 Dustin Massop, License: GPLv2
"""Tests for Co-op Final Boss (night_boss_arena) sync, victory parity, and Sanctuary return / death-loop fixes."""
# pylint: disable=wrong-import-position,wrong-import-order,no-member,protected-access,too-many-statements

import os
import socket
import time

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
import pytest

import constants
from engine.enemy import FinalAuthor
from engine.game_state import GameState
from engine.stats import StatisticsTracker
from engine.world import Respite


@pytest.fixture(scope="module", autouse=True)
def _init_pygame():
    pygame.init()
    yield
    pygame.quit()


def _pick_free_udp_port() -> int:
    """Allocate a free ephemeral UDP port on 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pick_free_lan_ports() -> tuple[int, int, int]:
    """Reserve consecutive LAN ports (P, P+1, P+2) plus a distinct Client UDP port."""
    for _ in range(40):
        base = _pick_free_udp_port()
        if base > 60000:
            continue
        socks = []
        try:
            s_disc = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s_disc.bind(("127.0.0.1", base))
            socks.append(s_disc)
            s_tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s_tcp.bind(("127.0.0.1", base + 1))
            socks.append(s_tcp)
            s_udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s_udp.bind(("127.0.0.1", base + 2))
            socks.append(s_udp)
            used = {base, base + 1, base + 2}
            c_udp = _pick_free_udp_port()
            while c_udp in used:
                c_udp = _pick_free_udp_port()
            return base, base + 2, c_udp
        except OSError:
            continue
        finally:
            for sock in socks:
                sock.close()
    raise RuntimeError("Could not reserve free LAN ports on 127.0.0.1")


def _pump_pair(
    host_state: GameState,
    client_state: GameState,
    predicate,
    max_iters: int = 80,
    dt: float = 0.05,
) -> bool:
    """Tick Host and Client over live sockets until predicate() becomes True or max_iters elapses."""
    idle = {"move": (0, 0), "attack": False}
    for _ in range(max_iters):
        host_state.update(dt, idle)
        client_state.update(dt, idle)
        if predicate():
            return True
        time.sleep(0.03)
    return bool(predicate())


def test_sync_enemies_from_host_maps_final_author_and_clears_empty_list():
    """_sync_enemies_from_host maps 'The Final Author' -> FinalAuthor, mirrors summon flags, and handles []."""
    client = GameState(auto_load=False, offline_only=True, stats=StatisticsTracker())
    try:
        client.network_manager.network_mode = "CLIENT"
        client.world.name = "night_boss_arena"
        client.in_sanctuary = False
        client.waiting_for_host_run = False
        client.enemies = []

        # 1. Dynamic spawn of "The Final Author" maps to FinalAuthor and mirrors dormant/emerge state
        client.apply_remote_state(
            ("127.0.0.1", 55557),
            {
                "enemies": [
                    {
                        "id": 42,
                        "name": "The Final Author",
                        "x": 1200.0,
                        "y": 900.0,
                        "hp": 320.0,
                        "state": 0,
                        "empowered": True,
                        "respite_stasis": False,
                        "dormant_boss_summon": True,
                        "summoning_emerge_timer": 0.45,
                    }
                ]
            },
        )
        assert len(client.enemies) == 1
        boss = client.enemies[0]
        assert isinstance(boss, FinalAuthor)
        assert boss.network_id == 42
        assert boss.dormant_boss_summon is True
        assert boss.summoning_emerge_timer == pytest.approx(0.45)

        # 2. Subsequent Host snapshot clears dormant/emerge state on existing instance
        client.apply_remote_state(
            ("127.0.0.1", 55557),
            {
                "enemies": [
                    {
                        "id": 42,
                        "name": "The Final Author",
                        "x": 1200.0,
                        "y": 900.0,
                        "hp": 260.0,
                        "state": 0,
                        "empowered": True,
                        "respite_stasis": False,
                        "dormant_boss_summon": False,
                        "summoning_emerge_timer": 0.0,
                    }
                ]
            },
        )
        assert len(client.enemies) == 1
        assert client.enemies[0] is boss
        assert boss.hp == pytest.approx(260.0)
        assert boss.dormant_boss_summon is False
        assert boss.summoning_emerge_timer == pytest.approx(0.0)

        # 3. Empty enemies: [] cleanly removes the sole boss on the Client
        client.apply_remote_state(("127.0.0.1", 55557), {"enemies": []})
        assert client.enemies == []
    finally:
        client.shutdown_save_worker(timeout=1.0)


def test_live_coop_act5_to_night_boss_arena_warp_spawn_offset_emergence_and_kill():
    """Live Host+Client Act 5 -> night_boss_arena warp verifies spawn offset, emergence, DAMAGE_EVENT, and [] sync."""
    lan_port, host_udp, client_udp = _pick_free_lan_ports()
    host = GameState(auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=host_udp)
    client = GameState(auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=client_udp)

    try:
        host.network_manager.identity = "ArenaHost"
        host.world.name = "generated_world"
        host.in_sanctuary = False
        host.host_in_run = True
        host.current_act = constants.MAX_ACTS
        host.weather_manager.damage_enabled = False
        host.enemies = []
        host.network_manager.start_hosting()

        client.network_manager.identity = "ArenaClient"
        client.world.name = "generated_world_client"
        client.in_sanctuary = False
        client.host_in_run = True
        client._last_host_in_run = True
        client.current_act = constants.MAX_ACTS
        client.weather_manager.damage_enabled = False
        client.enemies = []
        assert client.network_manager.connect_to_host("127.0.0.1") is True

        # Wait for Host & Client handshake/heartbeat registration
        assert _pump_pair(
            host,
            client,
            lambda: bool(host.network_manager.remote_players) and bool(client.network_manager.remote_players),
            max_iters=40,
        )

        # Trigger Act 5 -> night_boss_arena transition on Host via APPENDIX state
        host.weather_manager.bleed_state = "APPENDIX"
        assert _pump_pair(
            host,
            client,
            lambda: (
                host.world.name == "night_boss_arena"
                and client.world.name == "night_boss_arena"
                and not host.warp_controller.is_active()
                and not client.warp_controller.is_active()
            ),
            max_iters=100,
        ), "Host and Client failed to complete Act 5 -> night_boss_arena warp"

        # 1. Verify side-by-side co-op spawn offset (not stacked on the exact same pixel)
        base_x, base_y = host.world.player_start
        expected_dx, expected_dy = constants.COOP_SPAWN_OFFSETS[1]
        assert host.player.x == pytest.approx(float(base_x), abs=1.0)
        assert host.player.y == pytest.approx(float(base_y), abs=1.0)
        assert (client.player.x, client.player.y) != (host.player.x, host.player.y)
        assert client.player.x == pytest.approx(float(base_x) + float(expected_dx), abs=1.0)
        assert client.player.y == pytest.approx(float(base_y) + float(expected_dy), abs=1.0)

        # 2. Move Host & Client near FinalAuthor to trigger Host boss summon ritual and replicate emergence
        host_boss = next((e for e in host.enemies if isinstance(e, FinalAuthor)), None)
        assert host_boss is not None
        bx, by = host_boss.get_center()
        host.player.x, host.player.y = bx - 60.0, by
        client.player.x, client.player.y = bx + 60.0, by

        assert _pump_pair(
            host,
            client,
            lambda: (
                any(
                    isinstance(e, FinalAuthor)
                    and not getattr(e, "dormant_boss_summon", True)
                    and float(getattr(e, "summoning_emerge_timer", 1.0)) <= 0.0
                    for e in host.enemies
                )
                and any(
                    isinstance(e, FinalAuthor)
                    and not getattr(e, "dormant_boss_summon", True)
                    and float(getattr(e, "summoning_emerge_timer", 1.0)) <= 0.0
                    for e in client.enemies
                )
            ),
            max_iters=100,
            dt=0.06,
        ), "FinalAuthor failed to emerge and replicate to Client"

        # 3. Verify Client Boss HUD and final_reckoning.ogg audio track activate upon emergence
        client_boss = next(e for e in client.enemies if isinstance(e, FinalAuthor))
        hud_info = client.get_active_boss_hud_info()
        assert hud_info is not None
        assert "FINAL AUTHOR" in hud_info["name"].upper()
        client._update_audio_track(0.05)
        assert client.player.active_track_name == "final_reckoning.ogg"

        # 4. Client sends non-lethal DAMAGE_EVENT over live TCP; Host applies and syncs reduced HP back
        host_boss = next(e for e in host.enemies if isinstance(e, FinalAuthor))
        initial_hp = float(host_boss.hp)
        client.network_manager.send_damage_event("enemy", client_boss.network_id, 50.0)
        assert _pump_pair(
            host,
            client,
            lambda: (
                any(isinstance(e, FinalAuthor) and e.hp < initial_hp for e in host.enemies)
                and any(isinstance(e, FinalAuthor) and e.hp < initial_hp for e in client.enemies)
            ),
            max_iters=50,
        ), "Client DAMAGE_EVENT did not reduce FinalAuthor HP on Host and Client"

        # 5. Client delivers lethal DAMAGE_EVENT; Host kills boss and empty enemies: [] removes it on Client
        client.network_manager.send_damage_event("enemy", client_boss.network_id, float(host_boss.hp) + 500.0)
        assert _pump_pair(
            host,
            client,
            lambda: len(host.enemies) == 0 and len(client.enemies) == 0,
            max_iters=60,
        ), "Killing sole FinalAuthor did not clear client.enemies via empty enemies: [] sync"
    finally:
        client.network_manager.stop_network()
        host.network_manager.stop_network()
        client.shutdown_save_worker(timeout=1.0)
        host.shutdown_save_worker(timeout=1.0)


@pytest.mark.parametrize(
    ("stitch_ending", "expected_result", "expected_bloom"),
    [
        (False, "VICTORY", "CHAPTER COMPLETE"),
        (True, "STITCH_VICTORY", "THE INK-BLEED HALTED"),
    ],
)
def test_live_coop_final_boss_victory_parity_and_sanctuary_return(stitch_ending, expected_result, expected_bloom):
    """Host and active Client both receive Final Boss victory rewards, bloom, audio, and clean Sanctuary return."""
    lan_port, host_udp, client_udp = _pick_free_lan_ports()
    host = GameState(auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=host_udp)
    client = GameState(auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=client_udp)

    try:
        if stitch_ending:
            host.stats.data.setdefault("story_flags", {})["perfect_stitch_completed"] = True

        # Place both Host and active Client in night_boss_arena with an emerged FinalAuthor
        host.network_manager.identity = "VictoryHost"
        host.world.name = "night_boss_arena"
        host.in_sanctuary = False
        host.host_in_run = True
        host.current_act = constants.MAX_ACTS
        host.act_warp_target = "night_boss_arena"
        host.weather_manager.damage_enabled = False
        host.stats.data["last_run_result"] = "INIT"
        host_boss = FinalAuthor(500.0, 400.0, hp=40.0)
        host_boss.network_id = 505
        host_boss.dormant_boss_summon = False
        host_boss.summoning_emerge_timer = 0.0
        host.enemies = [host_boss]
        host.network_manager.start_hosting()

        client.network_manager.identity = "VictoryClient"
        client.world.name = "night_boss_arena"
        client.in_sanctuary = False
        client.host_in_run = True
        client._last_host_in_run = True
        client.current_act = constants.MAX_ACTS
        client.weather_manager.damage_enabled = False
        client.stats.data["last_run_result"] = "INIT"
        client_boss = FinalAuthor(500.0, 400.0, hp=40.0)
        client_boss.network_id = 505
        client_boss.dormant_boss_summon = False
        client_boss.summoning_emerge_timer = 0.0
        client.enemies = [client_boss]
        assert client.network_manager.connect_to_host("127.0.0.1") is True

        assert _pump_pair(
            host,
            client,
            lambda: bool(host.network_manager.remote_players) and bool(client.network_manager.remote_players),
            max_iters=40,
        )

        # Client strikes the lethal blow over TCP
        client.network_manager.send_damage_event("enemy", 505, 120.0)

        assert _pump_pair(
            host,
            client,
            lambda: (
                host.coop_victory_event is not None
                and bool(client._applied_victory_ids)
                and len(client.enemies) == 0
            ),
            max_iters=60,
        ), "Final Boss victory event failed to replicate to active Client"

        # 1. Verify exact parity on Host and active Client
        for state in (host, client):
            assert state.stats.data["margin_scraps"] == constants.SCRAPS_REWARD_FINAL_AUTHOR
            assert state.stats.data["lifetime_stats"]["wins_chapters_cleared"] == 1
            assert state.stats.data["last_run_result"] == expected_result
            assert state.bloom_text == expected_bloom
            state._update_audio_track(0.05)
            assert state.player.active_track_name == "victory_theme.ogg"
            if stitch_ending:
                assert state.stats.data.get("story_flags", {}).get("ink_bleed_halted") is True

        # 2. Idempotency across repeated UDP heartbeats
        for _ in range(12):
            host.drain_network_events()
            client.drain_network_events()
            time.sleep(0.03)
        assert client.stats.data["margin_scraps"] == constants.SCRAPS_REWARD_FINAL_AUTHOR
        assert client.stats.data["lifetime_stats"]["wins_chapters_cleared"] == 1

        # 3. Expire Host dilution timer so Host warps to Sanctuary and Client cleanly follows
        host.weather_manager.timer = 0.0
        assert _pump_pair(
            host,
            client,
            lambda: (
                host.in_sanctuary
                and client.in_sanctuary
                and not host.warp_controller.is_active()
                and not client.warp_controller.is_active()
            ),
            max_iters=100,
        ), "Host and Client failed to return cleanly to Sanctuary after Final Boss victory"

        for state in (host, client):
            assert state.in_sanctuary is True
            assert state.world.name == "sanctuary"
            assert state.host_in_run is False
            assert state.current_act == 0
            assert state.act_warp_target is None
            assert state.respite_ready is False
            assert state.coop_victory_event is None
            assert state.stats.data["last_run_result"] == expected_result
    finally:
        client.network_manager.stop_network()
        host.network_manager.stop_network()
        client.shutdown_save_worker(timeout=1.0)
        host.shutdown_save_worker(timeout=1.0)


def test_live_coop_dead_client_sanctuary_no_death_loop_and_mid_bleach_regroup():
    """Dead Client respawns in Sanctuary without re-dying on Host heartbeats, and regroups cleanly mid-death/menu."""
    lan_port, host_udp, client_udp = _pick_free_lan_ports()
    host = GameState(auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=host_udp)
    client = GameState(auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=client_udp)

    try:
        # Configure active Act 1 run on Host & Client
        host.network_manager.identity = "LoopHost"
        host.world.name = "generated_world"
        host.in_sanctuary = False
        host.host_in_run = True
        host.current_act = 1
        host.weather_manager.damage_enabled = False
        host.enemies = []
        host.network_manager.start_hosting()

        client.network_manager.identity = "LoopClient"
        client.world.name = "generated_world_client"
        client.in_sanctuary = False
        client.host_in_run = True
        client._last_host_in_run = True
        client.current_act = 1
        client.weather_manager.damage_enabled = False
        client.enemies = []
        assert client.network_manager.connect_to_host("127.0.0.1") is True

        assert _pump_pair(
            host,
            client,
            lambda: bool(host.network_manager.remote_players) and bool(client.network_manager.remote_players),
            max_iters=40,
        )

        # 1. Host kills Client mid-run (Host-authoritative HP == 0.0)
        client_peer_key = next(iter(host.network_manager.remote_players.keys()))
        host.network_manager.remote_players[client_peer_key]["hp"] = 0.0

        # Pump until Client receives hp == 0.0, runs death_timer, and respawns in Sanctuary
        assert _pump_pair(
            host,
            client,
            lambda: client.in_sanctuary and client.world.name == "sanctuary" and client.death_timer == 0.0,
            max_iters=120,
            dt=0.1,
        ), "Dead Client failed to respawn in Sanctuary"

        assert client.player.hp == pytest.approx(float(client.player.max_hp))

        # 2. Survive many live Host UDP heartbeats without re-triggering death; Host restores peer HP & Waiting Scholar
        idle = {"move": (0, 0), "attack": False}
        for _ in range(25):
            host.update(0.05, idle)
            client.update(0.05, idle)
            assert client.in_sanctuary is True
            assert client.player.hp > 0.0, "Client HP was overwritten back to 0.0 in Sanctuary (death loop!)"
            assert client.death_timer == 0.0, "Client re-entered death_timer while safe in Sanctuary!"
            time.sleep(0.03)

        assert host.network_manager.remote_players[client_peer_key]["hp"] > 0.0
        assert client.waiting_for_host_run is True
        assert host.waiting_scholars == 1

        # 3. Host returns to Sanctuary -> Waiting Scholar regroups cleanly
        host.return_party_to_sanctuary()
        assert _pump_pair(
            host,
            client,
            lambda: (
                host.in_sanctuary
                and client.in_sanctuary
                and not client.waiting_for_host_run
                and not client.host_in_run
            ),
            max_iters=50,
        )

        # 4. Mid-death-bleach & Respite-menu Client regroup when Host returns to Sanctuary
        host.world.name = "generated_world"
        host.in_sanctuary = False
        host.host_in_run = True
        host.current_act = 1
        host.network_manager.remote_players[client_peer_key]["hp"] = 0.0
        host.network_manager.remote_players[client_peer_key]["in_sanctuary"] = False

        client.world.name = "generated_world_client"
        client.in_sanctuary = False
        client.host_in_run = True
        client._last_host_in_run = True
        client.current_act = 1
        client.player.hp = 0.0
        client.death_timer = 1.5
        client.active_respite = Respite((120, 120), (40, 40))
        client.respite_rested_during_menu = True
        client.respite_ready = True
        client.active_dialogue = {"speaker": "Respite Anchor", "text": "Resting..."}
        client.active_choice = [{"label": "Mock Choice"}]
        client.chronicle_dialog = {"step": 1}
        client.binder_dialog = {"open": True}
        client.warp_controller.start_warp(client.player, "act2")
        assert client.warp_controller.is_active() is True

        # Host returns party to Sanctuary -> Client must immediately cancel death_timer, menus, & warp
        host.return_party_to_sanctuary()
        assert _pump_pair(
            host,
            client,
            lambda: client.in_sanctuary and client.world.name == "sanctuary",
            max_iters=50,
            dt=0.05,
        ), "Mid-death/menu Client failed to follow Host back to Sanctuary"

        assert client.death_timer == 0.0
        assert client.player.hp == pytest.approx(float(client.player.max_hp))
        assert client.active_respite is None
        assert client.respite_rested_during_menu is False
        assert client.respite_ready is False
        assert client.active_dialogue is None
        assert client.active_choice is None
        assert client.chronicle_dialog is None
        assert client.binder_dialog is None
        assert client.warp_controller.is_active() is False
        assert client.host_in_run is False
        assert client.waiting_for_host_run is False
        assert host.network_manager.remote_players[client_peer_key]["hp"] > 0.0
    finally:
        client.network_manager.stop_network()
        host.network_manager.stop_network()
        client.shutdown_save_worker(timeout=1.0)
        host.shutdown_save_worker(timeout=1.0)
