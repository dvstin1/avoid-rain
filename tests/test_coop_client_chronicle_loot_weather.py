# copyright 2026 Dustin Massop, License: GPLv2
"""Tests for LAN co-op Client Chronicle dialogue, Tier 2/3/4 loot replication, and weather dead-reckoning."""
# pylint: disable=wrong-import-position,wrong-import-order,no-member,protected-access

import os
import random
import socket
from types import SimpleNamespace

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
import pytest

import constants
from engine.game_state import GameState
from engine.loot import HealItem, TornPage, roll_drop
from engine.player import Player
from engine.stats import StatisticsTracker
from engine.weather import WeatherManager
from engine.world import WarpPortal, World
from rendering.renderer import Renderer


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


def test_client_chronicle_dialogue_displays_host_name_and_renders_safely(monkeypatch):
    """Client Chronicle interaction sets dict active_dialogue with Host name and renders without crashing."""
    screen = pygame.Surface((640, 360))
    renderer = Renderer(screen)
    state = GameState(auto_load=False, offline_only=True, stats=StatisticsTracker())
    try:
        state.on_enter_sanctuary()
        state.network_manager.network_mode = "CLIENT"
        state.network_manager.is_connected = True
        state.network_manager.server_address = "192.168.1.50"
        state.network_manager.server_peer_id = "host_peer_1"
        state.network_manager.server_identity = "FallbackHost"

        # 1. Default fallback when no remote_players entry exists uses server_identity
        assert state.get_host_display_name() == "FallbackHost"
        assert state.start_warp("macro_world") is False
        expected_fallback = "Waiting for FallbackHost to read the Chronicle..."
        assert state.active_dialogue == {"speaker": "The Chronicle", "text": expected_fallback}
        assert state.bloom_text == expected_fallback
        renderer.draw_dialogue_box(state)

        # 2. Match via remote_players entry (is_host / server_peer_id / server_address)
        state.network_manager.remote_players["host_peer_1"] = {
            "peer_id": "host_peer_1",
            "identity": "ArchivistDustin",
            "addr": "192.168.1.50",
            "is_host": True,
        }
        assert state.get_host_display_name() == "ArchivistDustin"
        portal = WarpPortal("macro_world", 100, 100, (0, 0, 40, 40))
        monkeypatch.setattr(state, "fetch_host_map", lambda: False)
        portal.apply_transfer(state)
        expected_remote = "Waiting for ArchivistDustin to read the Chronicle..."
        assert state.active_dialogue == {"speaker": "The Chronicle", "text": expected_remote}
        assert state.bloom_text == expected_remote
        renderer.draw_dialogue_box(state)

        # 3. Match via server_address when is_host is absent and server_peer_id differs
        state.network_manager.remote_players = {
            "other_key": {
                "peer_id": "different_peer",
                "identity": "AddrMatchedHost",
                "addr": "192.168.1.50",
                "is_host": False,
            }
        }
        assert state.get_host_display_name() == "AddrMatchedHost"

        # 4. Final fallback to "the Host Scholar" when both remote_players and server_identity are empty
        state.network_manager.remote_players = {}
        state.network_manager.server_identity = None
        assert state.get_host_display_name() == "the Host Scholar"

        # 5. Renderer defensive guard handles legacy raw str dialogue without AttributeError
        state.active_dialogue = constants.CHRONICLE_HOST_ONLY_MSG
        renderer.draw_dialogue_box(state)
    finally:
        state.shutdown_save_worker(timeout=1.0)


def test_tcp_handshake_captures_host_server_identity():
    """Live TCP handshake stores Host's identity on Client NetworkManager.server_identity."""
    lan_port, host_udp, client_udp = _pick_free_lan_ports()
    host_state = GameState(
        auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=host_udp
    )
    client_state = GameState(
        auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=client_udp
    )
    try:
        host_state.network_manager.identity = "HostChronicleKeeper"
        client_state.network_manager.identity = "GuestScholar"
        host_state.network_manager.start_hosting()
        assert client_state.network_manager.connect_to_host("127.0.0.1") is True
        assert client_state.network_manager.server_identity == "HostChronicleKeeper"
        assert client_state.get_host_display_name() == "HostChronicleKeeper"

        client_state.on_enter_sanctuary()
        assert client_state.start_warp("macro_world") is False
        assert client_state.active_dialogue == {
            "speaker": "The Chronicle",
            "text": "Waiting for HostChronicleKeeper to read the Chronicle...",
        }
    finally:
        client_state.network_manager.stop_network()
        host_state.network_manager.stop_network()
        client_state.shutdown_save_worker(timeout=1.0)
        host_state.shutdown_save_worker(timeout=1.0)


def test_tiered_loot_replication_idempotent_and_waiting_scholar_isolated(monkeypatch):
    """Host Tier 2/3/4 roll_drop() replicates idempotently to active Clients and skips Waiting Scholars."""
    host_state = GameState(auto_load=False, offline_only=True, stats=StatisticsTracker())
    active_client = GameState(auto_load=False, offline_only=True, stats=StatisticsTracker())
    waiting_client = GameState(auto_load=False, offline_only=True, stats=StatisticsTracker())
    try:
        # 1. Minimal SimpleNamespace stub remains unaffected by co-op loot logging
        stub = SimpleNamespace(loot=[])
        monkeypatch.setattr(random, "random", lambda: 0.01)
        monkeypatch.setattr(random, "randint", lambda a, b: a)
        roll_drop(2, (50, 60), stub)
        roll_drop(3, (70, 80), stub)
        roll_drop(4, (90, 100), stub)
        assert len(stub.loot) == 3

        # 2. Configure Host, active Client, and Waiting Scholar in Sanctuary
        host_state.network_manager.network_mode = "HOST"
        host_state.world.name = "generated_world"
        host_state.in_sanctuary = False
        host_state.host_in_run = True
        host_state.current_act = 1
        host_state.loot = []

        active_client.network_manager.network_mode = "CLIENT"
        active_client.world.name = "generated_world_client"
        active_client.in_sanctuary = False
        active_client.waiting_for_host_run = False
        active_client.current_act = 1
        active_client.loot = []

        waiting_client.network_manager.network_mode = "CLIENT"
        waiting_client.on_enter_sanctuary()
        waiting_client.waiting_for_host_run = True
        waiting_client.loot = []

        # Tier 2 (Miniboss -> TornPage), Tier 3 (Enemy -> TornPage), Tier 4 (Barrel -> TornPage and HealItem)
        roll_drop(2, (120.0, 220.0), host_state)
        roll_drop(3, (240.0, 320.0), host_state)
        # Tier 4 TornPage (first random < BARREL_DROP_CHANCE, second random < 0.5)
        roll_drop(4, (360.0, 420.0), host_state)
        # Tier 4 HealItem (first random < BARREL_DROP_CHANCE, second random >= 0.5)
        seq_vals = iter([0.05, 0.75])
        monkeypatch.setattr(random, "random", lambda: next(seq_vals))
        roll_drop(4, (480.0, 520.0), host_state)

        # Tier 1 Night Boss must NOT add to pending_loot_drops (handled by pending_boss_rewards)
        monkeypatch.setattr(random, "random", lambda: 0.01)
        roll_drop(1, (600.0, 600.0), host_state)

        assert len(host_state.pending_loot_drops) == 4
        kinds = [entry["kind"] for entry in host_state.pending_loot_drops]
        assert kinds == ["torn_page", "torn_page", "torn_page", "heal_item"]

        packet = host_state.get_local_state()
        assert "loot_drops" in packet
        assert len(packet["loot_drops"]) == 4

        # Apply twice to active Client -> idempotent materialization (3 TornPages + 1 HealItem)
        active_client.apply_remote_state("127.0.0.1", packet)
        active_client.apply_remote_state("127.0.0.1", packet)
        client_pages = [item for item in active_client.loot if isinstance(item, TornPage)]
        client_heals = [item for item in active_client.loot if isinstance(item, HealItem)]
        assert len(client_pages) == 3
        assert len(client_heals) == 1
        assert (client_pages[0].x, client_pages[0].y, client_pages[0].amount) == (120.0, 220.0, 20)
        assert (client_pages[1].x, client_pages[1].y, client_pages[1].amount) == (240.0, 320.0, 5)
        assert (client_pages[2].x, client_pages[2].y, client_pages[2].amount) == (360.0, 420.0, 1)
        assert (client_heals[0].x, client_heals[0].y) == (480.0, 520.0)

        # Apply to Waiting Scholar in Sanctuary -> IDs marked seen, ZERO loot spawned
        waiting_client.apply_remote_state("127.0.0.1", packet)
        assert len(waiting_client.loot) == 0
        assert len(waiting_client._applied_loot_drop_ids) == 4
        # Even if Waiting Scholar later leaves Sanctuary, already-seen IDs do not spawn stale loot
        waiting_client.in_sanctuary = False
        waiting_client.waiting_for_host_run = False
        waiting_client.apply_remote_state("127.0.0.1", packet)
        assert len(waiting_client.loot) == 0

        # Rolling cap of 48 entries on Host pending_loot_drops
        for idx in range(55):
            roll_drop(2, (float(idx * 10), 10.0), host_state)
        assert len(host_state.pending_loot_drops) == constants.NET_LOOT_DROP_LOG_MAX

        # Client roll_drop must not append to pending_loot_drops
        active_client.pending_loot_drops.clear()
        roll_drop(2, (10.0, 10.0), active_client)
        assert not active_client.pending_loot_drops

        # Lifecycle clearing checks
        host_state.on_enter_sanctuary()
        assert not host_state.pending_loot_drops
        assert not host_state._applied_loot_drop_ids
    finally:
        host_state.shutdown_save_worker(timeout=1.0)
        active_client.shutdown_save_worker(timeout=1.0)
        waiting_client.shutdown_save_worker(timeout=1.0)


def test_client_weather_dead_reckoning_no_false_rain_during_packet_gap():
    """Client WeatherManager dead-reckons smoothly during SHRINKING, holds steady after 2s, and never snaps/damages."""
    host_state = GameState(auto_load=False, offline_only=True, stats=StatisticsTracker())
    try:
        host_state.network_manager.network_mode = "HOST"
        host_state.world.name = "generated_world"
        host_state.in_sanctuary = False
        host_state.weather_manager.reset(boss_coords_list=[{"x": 100, "y": 100}])
        host_state.weather_manager.bleed_state = "GRACE_PERIOD"
        host_state.weather_manager.grace_timer = 1.0
        host_state.weather_manager.active_safe_radius = 2000.0
        host_state.weather_manager.target_radius = 2000.0
        host_state.weather_manager.rain_dps = 3.5

        host_pkt = host_state.get_local_state()
        w_pkt = host_pkt["weather"]
        assert w_pkt["radius"] == 2000.0
        assert w_pkt["target_radius"] == 2000.0
        assert w_pkt["state"] == "GRACE_PERIOD"
        assert w_pkt["grace_timer"] == 1.0
        assert w_pkt["step_idx"] == 0
        assert w_pkt["rain_dps"] == 3.5
        assert w_pkt["center"] == [100 * constants.TILE_SIZE, 100 * constants.TILE_SIZE]

        # Setup Client WeatherManager with empty boss_coords_list to verify _synced_weather_center fallback
        client_wm = WeatherManager(boss_coords_list=[])
        world = World("generated_world_client")
        world.grid = [[constants.TILE_EMPTY] * 10 for _ in range(10)]
        player = Player(100 * constants.TILE_SIZE, 100 * constants.TILE_SIZE)
        start_hp = player.hp

        # 1. GRACE_PERIOD across a 2.5s packet gap: must NOT transition to SHRINKING/CLAMPED or deal damage
        t = 100.0
        client_wm.sync_network_state(w_pkt, now=t)
        assert client_wm._synced_weather_center == (100 * constants.TILE_SIZE, 100 * constants.TILE_SIZE)
        for _ in range(25):
            t += 0.1
            client_wm.update(0.1, player, world, is_client=True, now=t)
        assert client_wm.bleed_state == "GRACE_PERIOD"
        assert client_wm.active_safe_radius == 2000.0
        assert client_wm.rain_audio_intensity == 0.0
        assert player.hp == start_hp
        assert player.is_exposed is False

        # 2. DILUTION across a 2.5s packet gap: must NOT transition to APPENDIX or trigger rain
        t = 200.0
        client_wm.sync_network_state(
            {
                "radius": 1000000.0,
                "target_radius": 1000000.0,
                "state": "DILUTION",
                "timer": 0.5,
                "grace_timer": 0.0,
                "step_idx": 3,
                "boss_idx": 0,
                "paused": False,
                "rain_dps": 2.0,
                "center": [4000.0, 4000.0],
            },
            now=t,
        )
        for _ in range(25):
            t += 0.1
            client_wm.update(0.1, player, world, is_client=True, now=t)
        assert client_wm.bleed_state == "DILUTION"
        assert client_wm.rain_audio_intensity == 0.0
        assert player.hp == start_hp

        # 3. SHRINKING across a 2.5s packet gap:
        # Shrink from 2000 -> 1000 over 10s (100 px/s). Over first 2.0s -> reaches 1800.0;
        # between 2.0s and 2.5s (> NET_WEATHER_DEAD_RECKON_MAX_SEC) -> holds steady at 1800.0 and stays SHRINKING.
        t0 = 300.0
        client_wm.sync_network_state(
            {
                "radius": 2000.0,
                "target_radius": 1000.0,
                "state": "SHRINKING",
                "timer": 10.0,
                "grace_timer": 0.0,
                "step_idx": 0,
                "boss_idx": 0,
                "paused": False,
                "rain_dps": 5.0,
                "center": [4000.0, 4000.0],
            },
            now=t0,
        )
        for step in range(1, 21):
            t = round(t0 + step * 0.1, 4)
            client_wm.update(0.1, player, world, is_client=True, now=t)
        radius_at_cap = client_wm.active_safe_radius
        assert radius_at_cap == pytest.approx(1800.0, abs=1.0)
        assert client_wm.bleed_state == "SHRINKING"

        # Continue another 0.5s past the 2.0s dead-reckoning cap -> must hold steady & never snap to CLAMPED
        for step in range(21, 26):
            t = round(t0 + step * 0.1, 4)
            client_wm.update(0.1, player, world, is_client=True, now=t)
        assert client_wm.active_safe_radius == pytest.approx(radius_at_cap, abs=1e-6)
        assert client_wm.bleed_state == "SHRINKING"
        assert player.hp == start_hp

        # 4. Move player outside the synced circle -> rain audio intensity activates via _synced_weather_center,
        # yet Host-authoritative rain damage is STILL never applied locally by Client WeatherManager.
        player.x = 4000.0 + 2500.0
        player.y = 4000.0
        assert client_wm.is_pos_safe(player.x, player.y) is False
        client_wm.update(0.1, player, world, is_client=True, now=t + 0.1)
        assert client_wm.rain_audio_intensity > 0.0
        assert player.hp == start_hp

        # 5. Clamping at target_radius when timer expires within dead-reckoning window (no state transition!)
        t = 400.0
        client_wm.sync_network_state(
            {
                "radius": 1050.0,
                "target_radius": 1000.0,
                "state": "SHRINKING",
                "timer": 0.5,
                "step_idx": 2,
                "boss_idx": 0,
                "paused": False,
                "center": [4000.0, 4000.0],
            },
            now=t,
        )
        for _ in range(10):
            t += 0.1
            client_wm.update(0.1, player, world, is_client=True, now=t)
        assert client_wm.active_safe_radius == pytest.approx(1000.0, abs=1e-6)
        assert client_wm.bleed_state == "SHRINKING"
        assert player.hp == start_hp
    finally:
        host_state.shutdown_save_worker(timeout=1.0)
