# copyright 2026 Dustin Massop, License: GPLv2
"""Tests for Night Boss ChoiceOfFates deduplication and idempotent Host-to-Client boss_rewards replication."""
# pylint: disable=wrong-import-position,wrong-import-order,no-member,protected-access

import os
import random
import socket
import time

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
import pytest

import constants
from engine.enemy import MeadowCensorBoss, RimecrestArbiterBoss, SlugBoss
from engine.game_state import GameState
from engine.loot import ChoiceOfFates, HealItem, TornPage, roll_drop
from engine.stats import StatisticsTracker
from engine.world import WeaponPickup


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


def _pick_free_lan_ports() -> tuple[int, int, int, int]:
    """Reserve consecutive LAN ports (P, P+1, P+2) plus two distinct Client UDP ports."""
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
            c1_udp = _pick_free_udp_port()
            while c1_udp in used:
                c1_udp = _pick_free_udp_port()
            used.add(c1_udp)
            c2_udp = _pick_free_udp_port()
            while c2_udp in used:
                c2_udp = _pick_free_udp_port()
            return base, base + 2, c1_udp, c2_udp
        except OSError:
            continue
        finally:
            for sock in socks:
                sock.close()
    raise RuntimeError("Could not reserve free LAN ports on 127.0.0.1")


@pytest.mark.parametrize("boss_cls", [MeadowCensorBoss, RimecrestArbiterBoss, SlugBoss])
def test_biome_night_boss_defeat_produces_single_choice_of_fates(boss_cls):
    """Biome Night Boss on_death() + roll_drop(1, ...) must spawn exactly 1 ChoiceOfFates (no duplicate)."""
    state = GameState(auto_load=False, offline_only=True, stats=StatisticsTracker())
    try:
        state.world.name = "generated_world"
        state.in_sanctuary = False
        state.current_act = 1
        state.loot = []

        boss = boss_cls(320.0, 280.0, hp=10.0)
        boss.on_death(state)
        roll_drop(1, (boss.x, boss.y), state)

        choices = [item for item in state.loot if isinstance(item, ChoiceOfFates)]
        assert len(choices) == 1, f"Expected 1 ChoiceOfFates for {boss_cls.__name__}, got {len(choices)}"
    finally:
        state.shutdown_save_worker(timeout=1.0)


def test_live_coop_night_boss_rewards_replication_idempotent_and_skips_waiting_scholar(monkeypatch):
    """Client lethal hit kills Host Night Boss; active Client gets all rewards once; Waiting Scholar gets none."""
    lan_port, host_udp, runner_udp, waiting_udp = _pick_free_lan_ports()

    host_state = GameState(
        auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=host_udp
    )
    runner_client = GameState(
        auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=runner_udp
    )
    waiting_client = GameState(
        auto_load=False, stats=StatisticsTracker(), lan_port=lan_port, local_udp_port=waiting_udp
    )

    try:
        # Deterministic tier-1 drops: 100% ChoiceOfFates + TornPage bundle + 2 HealItems
        monkeypatch.setattr(random, "random", lambda: 0.1)
        monkeypatch.setattr(random, "randint", lambda a, b: 30)

        # Configure Host active Act 1 Swamp Mire run with SlugBoss (drops 2 WeaponPickups on death)
        host_state.network_manager.identity = "RewardsHost"
        host_state.world.name = "generated_world"
        host_state.in_sanctuary = False
        host_state.host_in_run = True
        host_state.current_act = 1
        host_state.run_biomes = {"act1": "swamp_mire"}
        host_state.weather_manager.damage_enabled = False
        host_state.loot = []

        boss = SlugBoss(480.0, 360.0, hp=25.0)
        boss.network_id = 777
        host_state.enemies = [boss]
        host_state.network_manager.start_hosting()

        # Connect active runner Client in the same run
        runner_client.network_manager.identity = "RunnerClient"
        runner_client.world.name = "generated_world_client"
        runner_client.in_sanctuary = False
        runner_client.current_act = 1
        runner_client.run_biomes = {"act1": "swamp_mire"}
        runner_client.weather_manager.damage_enabled = False
        runner_client.loot = []
        assert runner_client.network_manager.connect_to_host("127.0.0.1") is True

        # Connect Waiting Scholar Client remaining in Sanctuary
        waiting_client.network_manager.identity = "WaitingScholar"
        waiting_client.on_enter_sanctuary()
        waiting_client.loot = []
        assert waiting_client.network_manager.connect_to_host("127.0.0.1") is True
        assert waiting_client.in_sanctuary is True

        pre_host_weapons = sum(1 for o in host_state.world.interactables if isinstance(o, WeaponPickup))
        pre_runner_weapons = sum(1 for o in runner_client.world.interactables if isinstance(o, WeaponPickup))
        pre_waiting_weapons = sum(1 for o in waiting_client.world.interactables if isinstance(o, WeaponPickup))

        # Active Client delivers lethal DAMAGE_EVENT to the Host's Night Boss over live TCP
        runner_client.network_manager.send_damage_event("enemy", 777, 150.0)

        # Pump Host & both Clients until boss dies on Host and rewards replicate over live UDP
        replicated = False
        for _ in range(50):
            host_state.update(0.05, {"move": (0, 0)})
            runner_client.drain_network_events()
            waiting_client.drain_network_events()
            if (
                host_state.pending_boss_rewards
                and runner_client._applied_boss_reward_ids
                and waiting_client._applied_boss_reward_ids
            ):
                replicated = True
                break
            time.sleep(0.04)

        assert replicated is True, "Night Boss rewards failed to replicate to Clients over live sockets"

        # 1. Host received exactly 1 ChoiceOfFates, Margin Scraps, TornPage, HealItems, and WeaponPickups
        expected_scraps = constants.SCRAPS_REWARD_NIGHT_BOSS_BASE
        assert host_state.stats.data["margin_scraps"] == expected_scraps
        host_choices = [i for i in host_state.loot if isinstance(i, ChoiceOfFates)]
        host_pages = [i for i in host_state.loot if isinstance(i, TornPage)]
        host_heals = [i for i in host_state.loot if isinstance(i, HealItem)]
        host_new_weapons = (
            sum(1 for o in host_state.world.interactables if isinstance(o, WeaponPickup)) - pre_host_weapons
        )
        assert len(host_choices) == 1
        assert len(host_pages) == 1 and host_pages[0].amount == 30
        assert len(host_heals) == 2
        assert host_new_weapons >= 1
        assert len(host_state.pending_boss_rewards) == 1

        # 2. Active runner Client received matching rewards + bloom banner
        assert runner_client.stats.data["margin_scraps"] == expected_scraps
        assert "NIGHT BOSS DEFEATED" in runner_client.bloom_text
        runner_choices = [i for i in runner_client.loot if isinstance(i, ChoiceOfFates)]
        runner_pages = [i for i in runner_client.loot if isinstance(i, TornPage)]
        runner_heals = [i for i in runner_client.loot if isinstance(i, HealItem)]
        runner_new_weapons = (
            sum(1 for o in runner_client.world.interactables if isinstance(o, WeaponPickup)) - pre_runner_weapons
        )
        assert len(runner_choices) == 1
        assert len(runner_pages) == 1 and runner_pages[0].amount == 30
        assert len(runner_heals) == 2
        assert runner_new_weapons == host_new_weapons

        # 3. Idempotency across repeated UDP heartbeats: rewards must NEVER double-apply
        for _ in range(15):
            host_state.drain_network_events()
            runner_client.drain_network_events()
            waiting_client.drain_network_events()
            time.sleep(0.03)

        assert runner_client.stats.data["margin_scraps"] == expected_scraps
        assert sum(1 for i in runner_client.loot if isinstance(i, ChoiceOfFates)) == 1
        assert sum(1 for i in runner_client.loot if isinstance(i, TornPage)) == 1
        assert sum(1 for i in runner_client.loot if isinstance(i, HealItem)) == 2
        assert (
            sum(1 for o in runner_client.world.interactables if isinstance(o, WeaponPickup)) - pre_runner_weapons
            == host_new_weapons
        )

        # 4. Waiting Scholar in Sanctuary received ZERO mid-run rewards
        assert waiting_client.stats.data["margin_scraps"] == 0
        assert not waiting_client.loot
        assert (
            sum(1 for o in waiting_client.world.interactables if isinstance(o, WeaponPickup))
            == pre_waiting_weapons
        )
    finally:
        waiting_client.network_manager.stop_network()
        runner_client.network_manager.stop_network()
        host_state.network_manager.stop_network()
        waiting_client.shutdown_save_worker(timeout=1.0)
        runner_client.shutdown_save_worker(timeout=1.0)
        host_state.shutdown_save_worker(timeout=1.0)
