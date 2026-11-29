# copyright 2026 Dustin Massop, License: GPLv2
"""Unit & two-process loopback integration tests for local LAN co-op, flask SFX, loot rates & boss pacing."""
# pylint: disable=wrong-import-position,wrong-import-order,no-member,protected-access

import json
import math
import os
import random
import socket
import subprocess
import sys
import time

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pytest

import constants
import generate_sfx
import main as game_main
from engine.enemy import (
    GaleVaneRaptorBoss,
    GlassKilnBasiliskBoss,
    SluiceGateLeviathanBoss,
    TypesetterAutomatonBoss,
)
from engine.game_state import GameState
from engine.loot import HealItem, TornPage, roll_drop


def _pick_free_port(sock_type=socket.SOCK_DGRAM):
    """Allocate a free ephemeral port on 127.0.0.1."""
    with socket.socket(socket.AF_INET, sock_type) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pick_free_lan_base_port():
    """Find a base LAN port P where P (UDP), P+1 (TCP), and P+2 (UDP) are all available."""
    for _ in range(40):
        candidate = _pick_free_port(socket.SOCK_DGRAM)
        if candidate > 60000:
            continue
        socks = []
        try:
            s_disc = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s_disc.bind(("127.0.0.1", candidate))
            socks.append(s_disc)
            s_tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s_tcp.bind(("127.0.0.1", candidate + 1))
            socks.append(s_tcp)
            s_udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s_udp.bind(("127.0.0.1", candidate + 2))
            socks.append(s_udp)
            return candidate
        except OSError:
            continue
        finally:
            for s in socks:
                s.close()
    raise RuntimeError("Could not reserve 3 consecutive free LAN ports on 127.0.0.1")


def test_flask_use_ding_quiet_and_ogg_verified():
    """Verify flask_use.ogg uses tink_level=0.15 (0.3x default) and decodes cleanly."""
    preset_name, overrides = generate_sfx.SOUND_RECIPES["flask_use.ogg"]
    assert preset_name == "splash"
    assert overrides["tink"] is True
    assert overrides["tink_time"] == pytest.approx(0.42)
    assert overrides["tink_level"] == pytest.approx(0.15)
    assert overrides["slosh_level"] == pytest.approx(0.8)
    assert overrides["burst_level"] == pytest.approx(0.3)
    assert overrides["bubble_count"] == 3

    sfx_path = os.path.join("assets", "audio", "sfx", "flask_use.ogg")
    assert os.path.exists(sfx_path)
    duration = generate_sfx.verify_ogg(sfx_path)
    assert 0.45 <= duration <= 1.0
    assert generate_sfx.find_missing_sfx(".") == {}


def test_increased_enemy_and_barrel_page_drop_rates():
    """Verify roll_drop() honors ENEMY_PAGE_DROP_CHANCE (0.09) and BARREL_DROP_CHANCE (0.18)."""
    assert constants.ENEMY_PAGE_DROP_CHANCE == pytest.approx(0.09)
    assert constants.BARREL_DROP_CHANCE == pytest.approx(0.18)

    state = GameState(auto_load=False, offline_only=True)
    try:
        # Tier 3 regular enemy: 0.08 drops a TornPage; 0.10 does not
        state.loot = []
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(random, "random", lambda: 0.08)
            mp.setattr(random, "randint", lambda a, b: 6)
            roll_drop(3, (120, 120), state)
        assert len(state.loot) == 1
        assert isinstance(state.loot[0], TornPage)

        state.loot = []
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(random, "random", lambda: 0.10)
            roll_drop(3, (120, 120), state)
        assert not state.loot

        # Tier 4 barrel: 0.17 drops TornPage/HealItem; 0.19 does not
        state.loot = []
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(random, "random", lambda: 0.17)
            mp.setattr(random, "randint", lambda a, b: 2)
            roll_drop(4, (140, 140), state)
        assert len(state.loot) == 1
        assert isinstance(state.loot[0], (TornPage, HealItem))

        state.loot = []
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(random, "random", lambda: 0.19)
            roll_drop(4, (140, 140), state)
        assert not state.loot
    finally:
        state.shutdown_save_worker(timeout=1.0)


def test_windy_ridge_and_new_biome_bosses_fairer_pacing():
    """Verify GaleVaneRaptorBoss and new biome bosses have fairer speeds, telegraphs, and punish windows."""
    # 1. Windy Ridge (GaleVaneRaptorBoss)
    assert constants.GALE_RAPTOR_BOLT_SPEED_MULT == pytest.approx(0.82)
    assert constants.GALE_RAPTOR_STALL_DURATION == pytest.approx(2.50)
    assert constants.GALE_RAPTOR_STALL_STUN_DURATION == pytest.approx(0.55)
    assert constants.GALE_RAPTOR_SPEED == pytest.approx(98.0)
    assert constants.GALE_RAPTOR_STRAFE_SPEED == pytest.approx(78.0)
    assert constants.GALE_RAPTOR_DASH_SPEED == pytest.approx(275.0)
    assert constants.GALE_RAPTOR_TELEGRAPH_DURATION == pytest.approx(0.80)
    assert constants.GALE_RAPTOR_VOLLEY_INTERVAL == pytest.approx(1.75)

    state = GameState(auto_load=False, offline_only=True)
    try:
        raptor = GaleVaneRaptorBoss(200.0, 200.0)
        assert raptor.speed == pytest.approx(98.0)
        raptor._fire_wind_shear_volley(420.0, 200.0, state)
        assert len(raptor.ink_bolts) == constants.GALE_RAPTOR_BOLT_COUNT_P1
        bolt_spd = math.hypot(raptor.ink_bolts[0]["vx"], raptor.ink_bolts[0]["vy"])
        assert bolt_spd == pytest.approx(constants.BOSS_BOLT_SPEED * constants.GALE_RAPTOR_BOLT_SPEED_MULT)
    finally:
        state.shutdown_save_worker(timeout=1.0)

    # 2. Tech Tower, Vitreous Basin & Sunlit Aqueducts bosses
    assert constants.TYPESETTER_BOILER_VENT_DURATION == pytest.approx(2.15)
    assert constants.TYPESETTER_VENT_STUN_DURATION == pytest.approx(0.52)
    assert constants.TYPESETTER_STAMP_LIFT_DURATION_P1 == pytest.approx(0.72)
    assert constants.TYPESETTER_STAMP_LIFT_DURATION_P2 == pytest.approx(0.56)
    assert constants.TYPESETTER_SLUG_INTERVAL == pytest.approx(1.45)
    assert TypesetterAutomatonBoss(0, 0).speed == pytest.approx(constants.TYPESETTER_SPEED)
    assert constants.TYPESETTER_SPEED < 90.0

    assert constants.GLASS_BASILISK_KILN_CRACK_DURATION == pytest.approx(2.20)
    assert constants.GLASS_BASILISK_CRACK_STUN_DURATION == pytest.approx(0.52)
    assert constants.GLASS_BASILISK_REFRACTION_CHARGE_P1 == pytest.approx(0.84)
    assert constants.GLASS_BASILISK_REFRACTION_CHARGE_P2 == pytest.approx(0.64)
    assert constants.GLASS_BASILISK_VOLLEY_INTERVAL == pytest.approx(1.50)
    assert GlassKilnBasiliskBoss(0, 0).speed == pytest.approx(constants.GLASS_BASILISK_SPEED)
    assert constants.GLASS_BASILISK_SPEED < 110.0

    assert constants.SLUICE_LEVIATHAN_BREACH_DURATION == pytest.approx(2.15)
    assert constants.SLUICE_LEVIATHAN_BREACH_STUN_DURATION == pytest.approx(0.52)
    assert constants.SLUICE_LEVIATHAN_SLAM_TELEGRAPH_P1 == pytest.approx(0.68)
    assert constants.SLUICE_LEVIATHAN_SLAM_TELEGRAPH_P2 == pytest.approx(0.54)
    assert constants.SLUICE_LEVIATHAN_VOLLEY_INTERVAL == pytest.approx(1.45)
    assert SluiceGateLeviathanBoss(0, 0).speed == pytest.approx(constants.SLUICE_LEVIATHAN_SPEED)
    assert constants.SLUICE_LEVIATHAN_SPEED < 96.0
    assert constants.SLUICE_LEVIATHAN_SLAM_LUNGE_SPEED < 220.0


def test_cli_flags_and_offline_precedence():
    """Verify --lan-port, --udp-port, --auto-host, --auto-join parsing and --offline precedence."""
    defaults = game_main.parse_args([])
    assert defaults.lan_port == constants.LAN_PORT
    assert defaults.udp_port is None
    assert defaults.auto_host is False
    assert defaults.auto_join is None
    assert defaults.offline is False

    host_args = game_main.parse_args(["--lan-port", "56100", "--udp-port", "56110", "--auto-host"])
    assert (host_args.lan_port, host_args.udp_port, host_args.auto_host, host_args.auto_join) == (
        56100,
        56110,
        True,
        None,
    )

    join_args = game_main.parse_args(["--lan-port", "56100", "--udp-port", "56111", "--auto-join", "127.0.0.1"])
    assert (join_args.lan_port, join_args.udp_port, join_args.auto_host, join_args.auto_join) == (
        56100,
        56111,
        False,
        "127.0.0.1",
    )

    # --offline retains strict precedence over --auto-host and --auto-join
    for argv in (["--offline", "--auto-host"], ["--offline", "--auto-join", "127.0.0.1"]):
        args = game_main.parse_args(argv)
        state = GameState(
            auto_load=False,
            offline_only=args.offline,
            lan_port=args.lan_port,
            local_udp_port=args.udp_port,
        )
        try:
            in_title = game_main.configure_auto_coop_session(args, state)
            assert in_title is True
            assert state.offline_only is True
            assert state.network_manager.network_mode == "OFFLINE"
            assert state.network_manager.is_hosting is False
            assert state.network_manager.is_connected is False
        finally:
            state.shutdown_save_worker(timeout=1.0)


_HOST_WORKER_CODE = r"""
import json, sys, time
import main as game_main
from engine.game_state import GameState

lan_port, udp_port = int(sys.argv[1]), int(sys.argv[2])
args = game_main.parse_args(["--lan-port", str(lan_port), "--udp-port", str(udp_port), "--auto-host"])
state = GameState(
    auto_load=False,
    offline_only=args.offline,
    lan_port=args.lan_port,
    local_udp_port=args.udp_port,
)
state.network_manager.identity = "LocalHost"
state.network_manager.host_map_provider = lambda: {
    "name": "sanctuary",
    "biome": "sanctuary",
    "width": 16,
    "height": 12,
}
try:
    in_title = game_main.configure_auto_coop_session(args, state)
    assert in_title is False
    assert state.network_manager.network_mode == "HOST"
    state.player.x, state.player.y = 420.0, 260.0
    print("EVENT:" + json.dumps({"event": "HOST_READY", "tcp_port": state.network_manager.tcp_port}), flush=True)

    deadline = time.time() + 10.0
    synced = None
    while time.time() < deadline:
        state.drain_network_events()
        for peer_data in state.network_manager.remote_players.values():
            if peer_data.get("identity") == "LocalGuest" and abs(float(peer_data.get("x", 0.0)) - 510.0) < 2.0:
                synced = peer_data
                break
        if synced is not None:
            print("EVENT:" + json.dumps({"event": "HOST_SYNCED", "peer": synced}), flush=True)
            # Keep hosting briefly so the client finishes receiving host UDP frames cleanly
            keep_until = time.time() + 0.6
            while time.time() < keep_until:
                state.drain_network_events()
                time.sleep(0.03)
            break
        time.sleep(0.03)
    if synced is None:
        print("EVENT:" + json.dumps({"event": "HOST_TIMEOUT"}), flush=True)
        sys.exit(2)
finally:
    state.network_manager.stop_network()
    state.shutdown_save_worker(timeout=1.0)
"""

_CLIENT_WORKER_CODE = r"""
import json, sys, time
import main as game_main
from engine.game_state import GameState

lan_port, udp_port = int(sys.argv[1]), int(sys.argv[2])
args = game_main.parse_args(["--lan-port", str(lan_port), "--udp-port", str(udp_port), "--auto-join", "127.0.0.1"])
state = GameState(
    auto_load=False,
    offline_only=args.offline,
    lan_port=args.lan_port,
    local_udp_port=args.udp_port,
)
state.network_manager.identity = "LocalGuest"
try:
    in_title = game_main.configure_auto_coop_session(args, state)
    assert in_title is False
    assert state.network_manager.is_connected is True
    assert state.network_manager.network_mode == "CLIENT"
    state.player.x, state.player.y = 510.0, 310.0

    map_payload = state.network_manager.request_map()
    assert isinstance(map_payload, dict) and map_payload.get("name") == "sanctuary"

    deadline = time.time() + 10.0
    synced = None
    while time.time() < deadline:
        state.drain_network_events()
        for peer_data in state.network_manager.remote_players.values():
            if peer_data.get("identity") == "LocalHost" and abs(float(peer_data.get("x", 0.0)) - 420.0) < 2.0:
                synced = peer_data
                break
        if synced is not None:
            print(
                "EVENT:"
                + json.dumps({"event": "CLIENT_SYNCED", "map_name": map_payload.get("name"), "peer": synced}),
                flush=True,
            )
            time.sleep(0.3)
            break
        time.sleep(0.03)
    if synced is None:
        print("EVENT:" + json.dumps({"event": "CLIENT_TIMEOUT"}), flush=True)
        sys.exit(3)
finally:
    state.network_manager.stop_network()
    state.shutdown_save_worker(timeout=1.0)
"""


def _read_event_line(proc, expected_event, timeout_s=10.0):
    """Read lines from proc.stdout until an EVENT:<json> matching expected_event arrives."""
    deadline = time.time() + timeout_s
    seen = []
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            time.sleep(0.02)
            continue
        stripped = line.strip()
        seen.append(stripped)
        if stripped.startswith("EVENT:"):
            payload = json.loads(stripped[len("EVENT:"):])
            if payload.get("event") == expected_event:
                return payload
    raise AssertionError(f"Did not receive {expected_event} within {timeout_s}s; output={seen!r}")


def test_two_process_local_lan_coop_handshake_map_and_udp_sync():
    """Spawn two isolated processes on 127.0.0.1 and verify TCP handshake, map sync, and bidirectional UDP sync."""
    lan_port = _pick_free_lan_base_port()
    host_udp_port = _pick_free_port(socket.SOCK_DGRAM)
    client_udp_port = _pick_free_port(socket.SOCK_DGRAM)
    while client_udp_port in (host_udp_port, lan_port, lan_port + 1, lan_port + 2):
        client_udp_port = _pick_free_port(socket.SOCK_DGRAM)

    env = dict(os.environ)
    env["SDL_VIDEODRIVER"] = "dummy"
    env["SDL_AUDIODRIVER"] = "dummy"
    env["PYTHONUNBUFFERED"] = "1"

    host_proc = None
    client_proc = None
    try:
        host_proc = subprocess.Popen(
            [sys.executable, "-c", _HOST_WORKER_CODE, str(lan_port), str(host_udp_port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        ready_ev = _read_event_line(host_proc, "HOST_READY", timeout_s=10.0)
        assert ready_ev["tcp_port"] == lan_port + 1

        client_proc = subprocess.Popen(
            [sys.executable, "-c", _CLIENT_WORKER_CODE, str(lan_port), str(client_udp_port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )

        host_sync = _read_event_line(host_proc, "HOST_SYNCED", timeout_s=10.0)
        client_sync = _read_event_line(client_proc, "CLIENT_SYNCED", timeout_s=10.0)

        assert host_sync["peer"]["identity"] == "LocalGuest"
        assert host_sync["peer"]["x"] == pytest.approx(510.0, abs=1.0)
        assert host_sync["peer"]["y"] == pytest.approx(310.0, abs=1.0)

        assert client_sync["map_name"] == "sanctuary"
        assert client_sync["peer"]["identity"] == "LocalHost"
        assert client_sync["peer"]["x"] == pytest.approx(420.0, abs=1.0)
        assert client_sync["peer"]["y"] == pytest.approx(260.0, abs=1.0)

        assert host_proc.wait(timeout=5.0) == 0
        assert client_proc.wait(timeout=5.0) == 0
    finally:
        for proc in (client_proc, host_proc):
            if proc is not None:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=2.0)
                if proc.stdout is not None:
                    proc.stdout.close()


_ACT1_HOST_WORKER_CODE = r"""
import json, os, sys, time
import main as game_main
from engine.game_state import GameState

lan_port = int(sys.argv[1])
udp_port = int(sys.argv[2])
warp_flag_path = sys.argv[3]
snapshot_path = sys.argv[4]

def _capture_world_snapshot(st):
    enemies = sorted(
        (
            [type(e).__name__, str(getattr(e, "name", "")), round(float(e.x), 1), round(float(e.y), 1)]
            for e in st.enemies
        )
    )
    interactables = sorted(
        (
            [type(o).__name__, str(getattr(o, "name", "")), round(float(o.x), 1), round(float(o.y), 1)]
            for o in st.world.interactables
        )
    )
    return {
        "in_sanctuary": bool(st.in_sanctuary),
        "world_name": str(getattr(st.world, "name", "")),
        "active_biome": str(st._resolve_active_biome_key()),
        "grid_height": len(st.world.grid),
        "grid_width": len(st.world.grid[0]) if st.world.grid else 0,
        "grid": [list(row) for row in st.world.grid],
        "boss_coords_list": list(getattr(st.world, "boss_coords_list", []) or []),
        "player_start": [float(st.world.player_start[0]), float(st.world.player_start[1])],
        "enemies": enemies,
        "interactables": interactables,
    }

args = game_main.parse_args(["--lan-port", str(lan_port), "--udp-port", str(udp_port), "--auto-host"])
state = GameState(
    auto_load=False,
    offline_only=args.offline,
    lan_port=args.lan_port,
    local_udp_port=args.udp_port,
)
state.network_manager.identity = "Act1Host"
try:
    in_title = game_main.configure_auto_coop_session(args, state)
    assert in_title is False
    assert state.in_sanctuary is True
    assert state.world.name == "sanctuary"
    assert state.network_manager.network_mode == "HOST"
    state.player.x, state.player.y = 420.0, 260.0
    print("EVENT:" + json.dumps({"event": "HOST_READY", "tcp_port": state.network_manager.tcp_port}), flush=True)

    # Stage 1: Wait for Client handshake & Sanctuary remote_players visibility
    deadline = time.time() + 15.0
    sanctuary_peer = None
    while time.time() < deadline:
        state.drain_network_events()
        for peer_data in state.network_manager.remote_players.values():
            if peer_data.get("identity") == "Act1Guest":
                sanctuary_peer = dict(peer_data)
                break
        if sanctuary_peer is not None and len(state.network_manager.connected_peers) >= 1:
            break
        time.sleep(0.03)
    assert sanctuary_peer is not None, "Host never saw Act1Guest in Sanctuary"
    stage1_info = {
        "in_sanctuary": bool(state.in_sanctuary),
        "world_name": str(state.world.name),
        "connected_peer_count": len(state.network_manager.connected_peers),
        "peer_identity": sanctuary_peer.get("identity"),
    }
    print("EVENT:" + json.dumps({"event": "HOST_SANCTUARY_SYNCED"}), flush=True)

    # Wait for parent signal after BOTH Host and Client finish Stage 1
    flag_deadline = time.time() + 15.0
    while time.time() < flag_deadline and not os.path.exists(warp_flag_path):
        state.drain_network_events()
        time.sleep(0.03)
    assert os.path.exists(warp_flag_path), "Host timed out waiting for warp_flag_path"

    # Stage 2: Launch Chronicle Act 1 run (Windy Ridge)
    state.start_two_act_run("windy_ridge", "swamp_mire")
    assert state.in_sanctuary is False
    assert state.world.name == "generated_world"
    act1_snap = _capture_world_snapshot(state)
    start_x, start_y = act1_snap["player_start"]
    target_host_x, target_host_y = round(start_x + 80.0, 1), round(start_y + 40.0, 1)
    target_client_x, target_client_y = round(start_x - 60.0, 1), round(start_y + 70.0, 1)
    state.player.x, state.player.y = target_host_x, target_host_y
    print("EVENT:" + json.dumps({"event": "HOST_ACT1_LAUNCHED"}), flush=True)

    # Stage 3: Pump network until Client warps into Act 1 and sends updated Act 1 UDP position
    sync_deadline = time.time() + 25.0
    act1_peer = None
    while time.time() < sync_deadline:
        state.drain_network_events()
        for peer_data in state.network_manager.remote_players.values():
            if (
                peer_data.get("identity") == "Act1Guest"
                and not bool(peer_data.get("in_sanctuary", True))
                and abs(float(peer_data.get("x", 0.0)) - target_client_x) < 2.0
                and abs(float(peer_data.get("y", 0.0)) - target_client_y) < 2.0
            ):
                act1_peer = dict(peer_data)
                break
        if act1_peer is not None:
            keep_until = time.time() + 0.6
            while time.time() < keep_until:
                state.drain_network_events()
                time.sleep(0.03)
            break
        time.sleep(0.03)
    assert act1_peer is not None, "Host never received Client Act 1 UDP position"

    payload = {
        "stage1": stage1_info,
        "act1": act1_snap,
        "act1_remote_peer": {
            "identity": act1_peer.get("identity"),
            "x": float(act1_peer.get("x", 0.0)),
            "y": float(act1_peer.get("y", 0.0)),
            "in_sanctuary": bool(act1_peer.get("in_sanctuary", True)),
        },
        "expected_host_pos": [target_host_x, target_host_y],
        "expected_client_pos": [target_client_x, target_client_y],
    }
    with open(snapshot_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    print("EVENT:" + json.dumps({"event": "HOST_DONE"}), flush=True)
finally:
    state.network_manager.stop_network()
    state.shutdown_save_worker(timeout=1.0)
"""

_ACT1_CLIENT_WORKER_CODE = r"""
import json, sys, time
import main as game_main
from engine.game_state import GameState

lan_port = int(sys.argv[1])
udp_port = int(sys.argv[2])
snapshot_path = sys.argv[3]

def _capture_world_snapshot(st):
    enemies = sorted(
        (
            [type(e).__name__, str(getattr(e, "name", "")), round(float(e.x), 1), round(float(e.y), 1)]
            for e in st.enemies
        )
    )
    interactables = sorted(
        (
            [type(o).__name__, str(getattr(o, "name", "")), round(float(o.x), 1), round(float(o.y), 1)]
            for o in st.world.interactables
        )
    )
    return {
        "in_sanctuary": bool(st.in_sanctuary),
        "world_name": str(getattr(st.world, "name", "")),
        "active_biome": str(st._resolve_active_biome_key()),
        "grid_height": len(st.world.grid),
        "grid_width": len(st.world.grid[0]) if st.world.grid else 0,
        "grid": [list(row) for row in st.world.grid],
        "boss_coords_list": list(getattr(st.world, "boss_coords_list", []) or []),
        "player_start": [float(st.world.player_start[0]), float(st.world.player_start[1])],
        "enemies": enemies,
        "interactables": interactables,
    }

args = game_main.parse_args(["--lan-port", str(lan_port), "--udp-port", str(udp_port), "--auto-join", "127.0.0.1"])
state = GameState(
    auto_load=False,
    offline_only=args.offline,
    lan_port=args.lan_port,
    local_udp_port=args.udp_port,
)
state.network_manager.identity = "Act1Guest"
try:
    in_title = game_main.configure_auto_coop_session(args, state)
    assert in_title is False
    assert state.in_sanctuary is True
    assert state.world.name == "sanctuary"
    assert state.network_manager.is_connected is True
    assert state.network_manager.network_mode == "CLIENT"
    state.player.x, state.player.y = 510.0, 310.0

    # Stage 1: Wait for mutual Sanctuary visibility and _seen_host_in_sanctuary
    deadline = time.time() + 15.0
    sanctuary_peer = None
    while time.time() < deadline:
        state.drain_network_events()
        for peer_data in state.network_manager.remote_players.values():
            if peer_data.get("identity") == "Act1Host":
                sanctuary_peer = dict(peer_data)
                break
        if sanctuary_peer is not None and state._seen_host_in_sanctuary:
            break
        time.sleep(0.03)
    assert sanctuary_peer is not None and state._seen_host_in_sanctuary
    stage1_info = {
        "in_sanctuary": bool(state.in_sanctuary),
        "world_name": str(state.world.name),
        "seen_host_in_sanctuary": bool(state._seen_host_in_sanctuary),
        "peer_identity": sanctuary_peer.get("identity"),
    }
    print("EVENT:" + json.dumps({"event": "CLIENT_SANCTUARY_SYNCED"}), flush=True)

    # Stage 2: Pump until Host launches Act 1 and Client auto-runs join_host_active_run() -> MAP_RESPONSE
    warp_deadline = time.time() + 25.0
    while time.time() < warp_deadline:
        state.drain_network_events()
        if not state.in_sanctuary and state.world.name == "generated_world_client":
            break
        time.sleep(0.03)
    assert state.in_sanctuary is False, "Client failed to transition out of Sanctuary"
    assert state.world.name == "generated_world_client"
    act1_snap = _capture_world_snapshot(state)
    start_x, start_y = act1_snap["player_start"]
    target_host_x, target_host_y = round(start_x + 80.0, 1), round(start_y + 40.0, 1)
    target_client_x, target_client_y = round(start_x - 60.0, 1), round(start_y + 70.0, 1)
    state.player.x, state.player.y = target_client_x, target_client_y
    print("EVENT:" + json.dumps({"event": "CLIENT_ACT1_WARPED"}), flush=True)

    # Stage 3: Verify bidirectional Act 1 20Hz UDP position sync from Host
    sync_deadline = time.time() + 20.0
    act1_peer = None
    while time.time() < sync_deadline:
        state.drain_network_events()
        for peer_data in state.network_manager.remote_players.values():
            if (
                peer_data.get("identity") == "Act1Host"
                and not bool(peer_data.get("in_sanctuary", True))
                and abs(float(peer_data.get("x", 0.0)) - target_host_x) < 2.0
                and abs(float(peer_data.get("y", 0.0)) - target_host_y) < 2.0
            ):
                act1_peer = dict(peer_data)
                break
        if act1_peer is not None:
            time.sleep(0.35)
            break
        time.sleep(0.03)
    assert act1_peer is not None, "Client never received Host Act 1 UDP position"

    payload = {
        "stage1": stage1_info,
        "act1": act1_snap,
        "act1_remote_peer": {
            "identity": act1_peer.get("identity"),
            "x": float(act1_peer.get("x", 0.0)),
            "y": float(act1_peer.get("y", 0.0)),
            "in_sanctuary": bool(act1_peer.get("in_sanctuary", True)),
        },
    }
    with open(snapshot_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    print("EVENT:" + json.dumps({"event": "CLIENT_DONE"}), flush=True)
finally:
    state.network_manager.stop_network()
    state.shutdown_save_worker(timeout=1.0)
"""


def test_two_process_sanctuary_to_act1_warp_and_map_parity(tmp_path):
    """End-to-end two-process LAN co-op: Sanctuary join -> Chronicle Act 1 warp -> identical 440x440 map parity."""
    lan_port = _pick_free_lan_base_port()
    host_udp_port = _pick_free_port(socket.SOCK_DGRAM)
    client_udp_port = _pick_free_port(socket.SOCK_DGRAM)
    while client_udp_port in (host_udp_port, lan_port, lan_port + 1, lan_port + 2):
        client_udp_port = _pick_free_port(socket.SOCK_DGRAM)

    warp_flag = tmp_path / "launch_act1.flag"
    host_snapshot_path = tmp_path / "host_snapshot.json"
    client_snapshot_path = tmp_path / "client_snapshot.json"

    env = dict(os.environ)
    env["SDL_VIDEODRIVER"] = "dummy"
    env["SDL_AUDIODRIVER"] = "dummy"
    env["PYTHONUNBUFFERED"] = "1"
    env["TMPDIR"] = str(tmp_path)

    host_proc = None
    client_proc = None
    try:
        host_proc = subprocess.Popen(
            [
                sys.executable,
                "-c",
                _ACT1_HOST_WORKER_CODE,
                str(lan_port),
                str(host_udp_port),
                str(warp_flag),
                str(host_snapshot_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        ready_ev = _read_event_line(host_proc, "HOST_READY", timeout_s=15.0)
        assert ready_ev["tcp_port"] == lan_port + 1

        client_proc = subprocess.Popen(
            [
                sys.executable,
                "-c",
                _ACT1_CLIENT_WORKER_CODE,
                str(lan_port),
                str(client_udp_port),
                str(client_snapshot_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )

        # Stage 1: Verify both processes completed Sanctuary join & mutual visibility
        _read_event_line(host_proc, "HOST_SANCTUARY_SYNCED", timeout_s=15.0)
        _read_event_line(client_proc, "CLIENT_SANCTUARY_SYNCED", timeout_s=15.0)

        # Stage 2: Trigger Host Chronicle Act 1 launch and await coordinated warp
        warp_flag.write_text("launch", encoding="utf-8")
        _read_event_line(host_proc, "HOST_ACT1_LAUNCHED", timeout_s=25.0)
        _read_event_line(client_proc, "CLIENT_ACT1_WARPED", timeout_s=25.0)

        # Stage 3: Await Act 1 bidirectional UDP sync & JSON snapshot dumps
        _read_event_line(host_proc, "HOST_DONE", timeout_s=25.0)
        _read_event_line(client_proc, "CLIENT_DONE", timeout_s=25.0)

        assert host_proc.wait(timeout=5.0) == 0
        assert client_proc.wait(timeout=5.0) == 0

        host_data = json.loads(host_snapshot_path.read_text(encoding="utf-8"))
        client_data = json.loads(client_snapshot_path.read_text(encoding="utf-8"))

        # Stage 1 assertions
        assert host_data["stage1"]["in_sanctuary"] is True
        assert host_data["stage1"]["world_name"] == "sanctuary"
        assert host_data["stage1"]["connected_peer_count"] >= 1
        assert host_data["stage1"]["peer_identity"] == "Act1Guest"

        assert client_data["stage1"]["in_sanctuary"] is True
        assert client_data["stage1"]["world_name"] == "sanctuary"
        assert client_data["stage1"]["seen_host_in_sanctuary"] is True
        assert client_data["stage1"]["peer_identity"] == "Act1Host"

        # Stage 2 assertions
        host_act1 = host_data["act1"]
        client_act1 = client_data["act1"]
        assert host_act1["in_sanctuary"] is False
        assert client_act1["in_sanctuary"] is False
        assert host_act1["world_name"] == "generated_world"
        assert client_act1["world_name"] == "generated_world_client"

        # Stage 3 assertions: Exact 440x440 Act 1 map, biome, boss coords, enemies & interactables parity
        assert host_act1["grid_height"] == 440
        assert host_act1["grid_width"] == 440
        assert client_act1["grid_height"] == 440
        assert client_act1["grid_width"] == 440
        assert host_act1["grid"] == client_act1["grid"]

        assert host_act1["active_biome"] == "windy_ridge"
        assert client_act1["active_biome"] == host_act1["active_biome"]
        assert host_act1["boss_coords_list"]
        assert client_act1["boss_coords_list"] == host_act1["boss_coords_list"]

        assert host_act1["enemies"]
        assert len(client_act1["enemies"]) == len(host_act1["enemies"])
        assert client_act1["enemies"] == host_act1["enemies"]

        assert host_act1["interactables"]
        assert client_act1["interactables"] == host_act1["interactables"]
        host_respites = [p for p in host_act1["interactables"] if p[0] == "Respite"]
        client_respites = [p for p in client_act1["interactables"] if p[0] == "Respite"]
        assert host_respites
        assert client_respites == host_respites

        key_prop_classes = {"Respite", "Wellspring", "LoreFragment", "DestructibleProp"}
        host_key_props = [p for p in host_act1["interactables"] if p[0] in key_prop_classes]
        client_key_props = [p for p in client_act1["interactables"] if p[0] in key_prop_classes]
        assert host_key_props
        assert client_key_props == host_key_props

        # Continued bidirectional 20 Hz UDP position updates inside Act 1
        exp_host_x, exp_host_y = host_data["expected_host_pos"]
        exp_client_x, exp_client_y = host_data["expected_client_pos"]
        assert host_data["act1_remote_peer"]["identity"] == "Act1Guest"
        assert host_data["act1_remote_peer"]["in_sanctuary"] is False
        assert host_data["act1_remote_peer"]["x"] == pytest.approx(exp_client_x, abs=2.0)
        assert host_data["act1_remote_peer"]["y"] == pytest.approx(exp_client_y, abs=2.0)

        assert client_data["act1_remote_peer"]["identity"] == "Act1Host"
        assert client_data["act1_remote_peer"]["in_sanctuary"] is False
        assert client_data["act1_remote_peer"]["x"] == pytest.approx(exp_host_x, abs=2.0)
        assert client_data["act1_remote_peer"]["y"] == pytest.approx(exp_host_y, abs=2.0)
    finally:
        for proc in (client_proc, host_proc):
            if proc is not None:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=2.0)
                if proc.stdout is not None:
                    proc.stdout.close()


_ACT2_HOST_WORKER_CODE = r"""
import json, os, sys, time
import main as game_main
from engine.game_state import GameState

lan_port = int(sys.argv[1])
udp_port = int(sys.argv[2])
boss_flag_path = sys.argv[3]
done_flag_path = sys.argv[4]
snapshot_path = sys.argv[5]

def _capture_world_snapshot(st):
    enemies = sorted(
        (
            [type(e).__name__, str(getattr(e, "name", "")), round(float(e.x), 1), round(float(e.y), 1)]
            for e in st.enemies
        )
    )
    interactables = sorted(
        (
            [type(o).__name__, str(getattr(o, "name", "")), round(float(o.x), 1), round(float(o.y), 1)]
            for o in st.world.interactables
        )
    )
    return {
        "current_act": int(st.current_act),
        "in_sanctuary": bool(st.in_sanctuary),
        "world_name": str(getattr(st.world, "name", "")),
        "active_biome": str(st._resolve_active_biome_key()),
        "grid_height": len(st.world.grid),
        "grid_width": len(st.world.grid[0]) if st.world.grid else 0,
        "grid": [list(row) for row in st.world.grid],
        "boss_coords_list": list(getattr(st.world, "boss_coords_list", []) or []),
        "enemies": enemies,
        "interactables": interactables,
        "active_choice_cleared": st.active_choice is None,
    }

args = game_main.parse_args(["--lan-port", str(lan_port), "--udp-port", str(udp_port), "--auto-host"])
state = GameState(
    auto_load=False,
    offline_only=args.offline,
    lan_port=args.lan_port,
    local_udp_port=args.udp_port,
)
state.network_manager.identity = "Act2Host"
try:
    in_title = game_main.configure_auto_coop_session(args, state)
    assert in_title is False
    assert state.network_manager.network_mode == "HOST"
    print("EVENT:" + json.dumps({"event": "HOST_READY", "tcp_port": state.network_manager.tcp_port}), flush=True)

    # Wait for Client handshake in Sanctuary
    deadline = time.time() + 15.0
    while time.time() < deadline:
        state.drain_network_events()
        if len(state.network_manager.connected_peers) >= 1 and any(
            p.get("identity") == "Act2Guest" for p in state.network_manager.remote_players.values()
        ):
            break
        time.sleep(0.03)
    assert len(state.network_manager.connected_peers) >= 1, "Client failed to connect to Host"

    # Launch Chronicle Act 1 (windy_ridge) -> Act 2 (swamp_mire)
    state.start_two_act_run("windy_ridge", "swamp_mire")
    assert state.current_act == 1
    assert state.in_sanctuary is False
    print("EVENT:" + json.dumps({"event": "HOST_ACT1_LAUNCHED"}), flush=True)

    # Wait for parent signal confirming Client is in Act 1
    wait_deadline = time.time() + 25.0
    while time.time() < wait_deadline and not os.path.exists(boss_flag_path):
        state.drain_network_events()
        time.sleep(0.03)
    assert os.path.exists(boss_flag_path), "Host timed out waiting for Client Act 1 readiness"

    # Simulate Act 1 Night Boss defeat -> 10s DILUTION countdown -> APPENDIX -> transition_to_act(2)
    state.enemies = []
    state.active_boss_summons = []
    state.night_boss_spawned = True
    last_boss_idx = max(0, len(state.weather_manager.boss_coords_list) - 1)
    state.weather_manager.current_boss_idx = last_boss_idx
    state.weather_manager.bleed_state = "BOSS_PHASE"
    state.update(0.1, {"move": (0, 0)})
    assert state.weather_manager.bleed_state == "DILUTION", f"Expected DILUTION, got {state.weather_manager.bleed_state}"
    saw_dilution = True
    saw_appendix = False

    warp_deadline = time.time() + 25.0
    while time.time() < warp_deadline and state.current_act < 2:
        step_dt = 0.5 if state.weather_manager.bleed_state == "DILUTION" else 0.1
        state.update(step_dt, {"move": (0, 0)})
        if state.weather_manager.bleed_state == "APPENDIX":
            saw_appendix = True
        time.sleep(0.02)
    assert state.current_act == 2, f"Host failed to reach Act 2; current_act={state.current_act}"
    assert saw_dilution and saw_appendix

    # Capture initial Act 2 snapshot immediately (enemies frozen at initial spawn positions)
    act2_snap = _capture_world_snapshot(state)
    print("EVENT:" + json.dumps({"event": "HOST_ACT2_WARPED"}), flush=True)

    # Keep pumping network heartbeats until Client finishes Act 2 transition
    done_deadline = time.time() + 25.0
    while time.time() < done_deadline and not os.path.exists(done_flag_path):
        state.drain_network_events()
        time.sleep(0.03)
    assert os.path.exists(done_flag_path), "Host timed out waiting for Client Act 2 completion"

    payload = {
        "saw_dilution": saw_dilution,
        "saw_appendix": saw_appendix,
        "act2": act2_snap,
    }
    with open(snapshot_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    print("EVENT:" + json.dumps({"event": "HOST_DONE"}), flush=True)
finally:
    state.network_manager.stop_network()
    state.shutdown_save_worker(timeout=1.0)
"""

_ACT2_CLIENT_WORKER_CODE = r"""
import json, sys, time
import main as game_main
from engine.game_state import GameState

lan_port = int(sys.argv[1])
udp_port = int(sys.argv[2])
snapshot_path = sys.argv[3]

def _capture_world_snapshot(st):
    enemies = sorted(
        (
            [type(e).__name__, str(getattr(e, "name", "")), round(float(e.x), 1), round(float(e.y), 1)]
            for e in st.enemies
        )
    )
    interactables = sorted(
        (
            [type(o).__name__, str(getattr(o, "name", "")), round(float(o.x), 1), round(float(o.y), 1)]
            for o in st.world.interactables
        )
    )
    return {
        "current_act": int(st.current_act),
        "in_sanctuary": bool(st.in_sanctuary),
        "world_name": str(getattr(st.world, "name", "")),
        "active_biome": str(st._resolve_active_biome_key()),
        "grid_height": len(st.world.grid),
        "grid_width": len(st.world.grid[0]) if st.world.grid else 0,
        "grid": [list(row) for row in st.world.grid],
        "boss_coords_list": list(getattr(st.world, "boss_coords_list", []) or []),
        "enemies": enemies,
        "interactables": interactables,
        "active_choice_cleared": st.active_choice is None,
    }

args = game_main.parse_args(["--lan-port", str(lan_port), "--udp-port", str(udp_port), "--auto-join", "127.0.0.1"])
state = GameState(
    auto_load=False,
    offline_only=args.offline,
    lan_port=args.lan_port,
    local_udp_port=args.udp_port,
)
state.network_manager.identity = "Act2Guest"
try:
    in_title = game_main.configure_auto_coop_session(args, state)
    assert in_title is False
    assert state.network_manager.network_mode == "CLIENT"
    assert state.network_manager.is_connected is True

    # Stage 1: Wait until Client auto-joins Host Act 1 via MAP_RESPONSE
    join_deadline = time.time() + 25.0
    while time.time() < join_deadline:
        state.drain_network_events()
        if not state.in_sanctuary and state.world.name == "generated_world_client" and state.current_act == 1:
            break
        time.sleep(0.03)
    assert state.in_sanctuary is False and state.current_act == 1, "Client failed to join Act 1"

    # Open ChoiceOfFates modal on Client so we verify Act 2 transition clears it cleanly
    state.active_choice = {
        "options": [
            {"name": "Blessing A", "desc": "A", "apply": lambda _gs: None},
            {"name": "Blessing B", "desc": "B", "apply": lambda _gs: None},
        ],
        "selected_index": 0,
    }
    print("EVENT:" + json.dumps({"event": "CLIENT_ACT1_READY"}), flush=True)

    # Stage 2: Pump update() until Host finishes Dilution -> Appendix -> Act 2 and Client warps to Act 2
    act2_deadline = time.time() + 30.0
    while time.time() < act2_deadline:
        state.update(0.1, {"move": (0, 0)})
        if state.current_act == 2 and not state.warp_controller.is_active():
            break
        time.sleep(0.02)
    assert state.current_act == 2, f"Client failed to warp into Act 2; current_act={state.current_act}"
    assert state.active_choice is None, "Client active_choice was not cleared on Act 2 transition"

    act2_snap = _capture_world_snapshot(state)
    with open(snapshot_path, "w", encoding="utf-8") as fh:
        json.dump({"act2": act2_snap}, fh)
    print("EVENT:" + json.dumps({"event": "CLIENT_ACT2_WARPED"}), flush=True)
    print("EVENT:" + json.dumps({"event": "CLIENT_DONE"}), flush=True)
finally:
    state.network_manager.stop_network()
    state.shutdown_save_worker(timeout=1.0)
"""


def test_two_process_act1_to_act2_night_boss_warp_and_map_parity(tmp_path):
    """Live two-process test: Act 1 Night Boss defeat -> Dilution -> Appendix -> Act 2 warp & 440x440 map parity."""
    lan_port = _pick_free_lan_base_port()
    host_udp_port = _pick_free_port(socket.SOCK_DGRAM)
    client_udp_port = _pick_free_port(socket.SOCK_DGRAM)
    while client_udp_port in (host_udp_port, lan_port, lan_port + 1, lan_port + 2):
        client_udp_port = _pick_free_port(socket.SOCK_DGRAM)

    boss_flag = tmp_path / "defeat_act1_boss.flag"
    done_flag = tmp_path / "client_act2_done.flag"
    host_snapshot_path = tmp_path / "host_act2_snapshot.json"
    client_snapshot_path = tmp_path / "client_act2_snapshot.json"

    env = dict(os.environ)
    env["SDL_VIDEODRIVER"] = "dummy"
    env["SDL_AUDIODRIVER"] = "dummy"
    env["PYTHONUNBUFFERED"] = "1"
    env["TMPDIR"] = str(tmp_path)

    host_proc = None
    client_proc = None
    try:
        host_proc = subprocess.Popen(
            [
                sys.executable,
                "-c",
                _ACT2_HOST_WORKER_CODE,
                str(lan_port),
                str(host_udp_port),
                str(boss_flag),
                str(done_flag),
                str(host_snapshot_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        ready_ev = _read_event_line(host_proc, "HOST_READY", timeout_s=15.0)
        assert ready_ev["tcp_port"] == lan_port + 1

        client_proc = subprocess.Popen(
            [
                sys.executable,
                "-c",
                _ACT2_CLIENT_WORKER_CODE,
                str(lan_port),
                str(client_udp_port),
                str(client_snapshot_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )

        _read_event_line(host_proc, "HOST_ACT1_LAUNCHED", timeout_s=25.0)
        _read_event_line(client_proc, "CLIENT_ACT1_READY", timeout_s=25.0)

        # Trigger Host Night Boss defeat -> Dilution -> Appendix -> Act 2 warp
        boss_flag.write_text("defeat", encoding="utf-8")
        _read_event_line(host_proc, "HOST_ACT2_WARPED", timeout_s=25.0)
        _read_event_line(client_proc, "CLIENT_ACT2_WARPED", timeout_s=30.0)
        done_flag.write_text("done", encoding="utf-8")

        _read_event_line(host_proc, "HOST_DONE", timeout_s=15.0)
        _read_event_line(client_proc, "CLIENT_DONE", timeout_s=15.0)

        assert host_proc.wait(timeout=5.0) == 0
        assert client_proc.wait(timeout=5.0) == 0

        host_data = json.loads(host_snapshot_path.read_text(encoding="utf-8"))
        client_data = json.loads(client_snapshot_path.read_text(encoding="utf-8"))
        assert host_data["saw_dilution"] is True
        assert host_data["saw_appendix"] is True

        host_act2 = host_data["act2"]
        client_act2 = client_data["act2"]

        assert host_act2["current_act"] == 2
        assert client_act2["current_act"] == 2
        assert host_act2["in_sanctuary"] is False
        assert client_act2["in_sanctuary"] is False
        assert client_act2["active_choice_cleared"] is True

        assert host_act2["grid_height"] == 440
        assert host_act2["grid_width"] == 440
        assert client_act2["grid_height"] == 440
        assert client_act2["grid_width"] == 440
        assert host_act2["grid"] == client_act2["grid"]

        assert host_act2["active_biome"] == "swamp_mire"
        assert client_act2["active_biome"] == host_act2["active_biome"]
        assert host_act2["boss_coords_list"]
        assert client_act2["boss_coords_list"] == host_act2["boss_coords_list"]

        assert host_act2["enemies"]
        assert client_act2["enemies"] == host_act2["enemies"]

        assert host_act2["interactables"]
        assert client_act2["interactables"] == host_act2["interactables"]
    finally:
        for proc in (client_proc, host_proc):
            if proc is not None:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=2.0)
                if proc.stdout is not None:
                    proc.stdout.close()
