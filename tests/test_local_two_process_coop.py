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
