# copyright 2026 Dustin Massop, License: GPLv2
"""Unit tests for authoritative Sanctuary Chronicle warp (anti-split-brain), world filtering & Respite consensus."""
# pylint: disable=wrong-import-position,wrong-import-order,no-member,protected-access

import os

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
import pytest

import constants
from engine.actor import Actor
from engine.enemy import MarginWarden, SlugEnemy
from engine.game_state import GameState
from engine.world import Respite, WarpPortal
from rendering.renderer import Renderer
from ui.menu import draw_respite_menu


@pytest.fixture(scope="module", autouse=True)
def _init_pygame():
    pygame.init()
    yield
    pygame.quit()


class _SpyFont:
    """Minimal font stand-in recording rendered text strings and RGB colors."""

    def __init__(self):
        self.calls = []

    def render(self, text, antialias, color):
        del antialias
        self.calls.append((str(text), tuple(color)))
        return pygame.Surface((max(8, len(str(text)) * 7), 16), pygame.SRCALPHA)


def test_client_chronicle_warp_blocked_no_split_brain_and_clean_join_cleanup(monkeypatch):
    """Client interacting with Sanctuary Chronicle stays in Sanctuary and clears Sanctuary UI on Host run join."""
    state = GameState(auto_load=False, offline_only=True)
    try:
        state.on_enter_sanctuary()
        state.network_manager.network_mode = "CLIENT"
        state.network_manager.is_connected = True

        # Track whether local create_world("macro_world") is ever erroneously invoked
        create_world_calls = []
        import engine.maps as maps_mod

        orig_create_world = maps_mod.create_world

        def _spy_create_world(name, *args, **kwargs):
            create_world_calls.append(name)
            return orig_create_world(name, *args, **kwargs)

        monkeypatch.setattr(maps_mod, "create_world", _spy_create_world)

        # 1. start_warp(..., "macro_world") must block warp_controller and show Host-only prompt
        portal = WarpPortal("macro_world", 100, 100, (0, 0, 40, 40))
        started = state.start_warp(portal)
        assert started is False
        assert state.warp_controller.is_active() is False
        assert state.in_sanctuary is True
        assert state.world.name == "sanctuary"
        expected_wait_msg = "Waiting for the Host Scholar to read the Chronicle..."
        assert state.active_dialogue == {"speaker": "The Chronicle", "text": expected_wait_msg}
        assert state.bloom_text == expected_wait_msg
        assert not create_world_calls

        # 2. WarpPortal.apply_transfer() when fetch_host_map() fails must return early without split-brain
        monkeypatch.setattr(state, "fetch_host_map", lambda: False)
        portal.apply_transfer(state)
        assert state.in_sanctuary is True
        assert state.world.name == "sanctuary"
        assert not create_world_calls

        # 3. Open Sanctuary menus/dialogs & start an active warp_controller; join_host_active_run() clears them all
        state.chronicle_dialog = {"step": 1}
        state.binder_dialog = {"open": True}
        state.active_dialogue = {"speaker": "The Chronicle", "text": expected_wait_msg}
        state.active_respite = Respite((40, 40), (40, 40))
        state.warp_controller.start_warp(state.player, "sanctuary")
        assert state.warp_controller.is_active() is True

        def _fake_fetch_host_map():
            state.world.name = "generated_world_client"
            state.world.player_start = (200.0, 240.0)
            state.current_act = 1
            state.run_biomes = {"act1": "windy_ridge"}
            return True

        monkeypatch.setattr(state, "fetch_host_map", _fake_fetch_host_map)
        assert state.join_host_active_run() is True
        assert state.in_sanctuary is False
        assert state.world.name == "generated_world_client"
        assert state.chronicle_dialog is None
        assert state.binder_dialog is None
        assert state.active_dialogue is None
        assert state.active_respite is None
        assert state.warp_controller.is_active() is False
        assert state.player.alpha == 255
    finally:
        state.shutdown_save_worker(timeout=1.0)


def test_remote_player_world_biome_tagging_and_renderer_filtering():
    """Verify world/biome/act tags propagate in state packets and Renderer filters mismatched worlds."""
    screen = pygame.Surface((640, 360))
    renderer = Renderer(screen)
    host_state = GameState(auto_load=False, offline_only=True)
    client_state = GameState(auto_load=False, offline_only=True)
    try:
        # Configure Host in Act 1 Windy Ridge
        host_state.network_manager.network_mode = "HOST"
        host_state.world.name = "generated_world"
        host_state.in_sanctuary = False
        host_state.current_act = 1
        host_state.run_biomes = {"act1": "windy_ridge"}
        host_state.active_respite = Respite((100, 100), (40, 40))
        host_state.network_manager.remote_players["peer_guest"] = {
            "peer_id": "peer_guest",
            "identity": "Guest",
            "x": 200.0,
            "y": 160.0,
            "hp": 100.0,
            "in_sanctuary": False,
            "world_kind": "run",
            "active_biome": "windy_ridge",
            "current_act": 1,
            "in_respite_menu": True,
        }

        host_payload = host_state.get_local_state()
        assert host_payload["world_kind"] == "run"
        assert host_payload["active_biome"] == "windy_ridge"
        assert host_payload["current_act"] == 1
        assert host_payload["in_respite_menu"] is True
        assert len(host_payload["session_players"]) == 2
        assert host_payload["session_players"][0]["active_biome"] == "windy_ridge"
        assert host_payload["session_players"][0]["in_respite_menu"] is True
        assert host_payload["session_players"][1]["active_biome"] == "windy_ridge"
        assert host_payload["session_players"][1]["in_respite_menu"] is True

        # Client receives Host payload and propagates fields onto remote_players
        client_state.network_manager.network_mode = "CLIENT"
        client_state.world.name = "generated_world_client"
        client_state.in_sanctuary = False
        client_state.current_act = 1
        client_state.run_biomes = {"act1": "windy_ridge"}
        host_payload["peer_id"] = "peer_host"
        host_payload["identity"] = "Host"
        host_payload["session_players"][0]["peer_id"] = "peer_host"
        client_state.apply_remote_state(("127.0.0.1", 55557), host_payload)

        synced_host = client_state.network_manager.remote_players["peer_host"]
        assert synced_host["world_kind"] == "run"
        assert synced_host["active_biome"] == "windy_ridge"
        assert synced_host["current_act"] == 1
        assert synced_host["in_respite_menu"] is True

        # Renderer.draw_remote_players(): matching peer + legacy peer render; mismatched biome/act/sanctuary skip
        client_state.network_manager.remote_players = {
            "matching": {
                "peer_id": "matching",
                "identity": "SameWorld",
                "x": 160.0,
                "y": 140.0,
                "in_sanctuary": False,
                "world_kind": "run",
                "active_biome": "windy_ridge",
                "current_act": 1,
            },
            "legacy_omitted": {
                "peer_id": "legacy_omitted",
                "identity": "LegacyPeer",
                "x": 220.0,
                "y": 140.0,
                "in_sanctuary": False,
            },
            "wrong_biome": {
                "peer_id": "wrong_biome",
                "identity": "SwampPeer",
                "x": 260.0,
                "y": 140.0,
                "in_sanctuary": False,
                "world_kind": "run",
                "active_biome": "swamp_mire",
                "current_act": 1,
            },
            "wrong_act": {
                "peer_id": "wrong_act",
                "identity": "Act2Peer",
                "x": 300.0,
                "y": 140.0,
                "in_sanctuary": False,
                "world_kind": "run",
                "active_biome": "windy_ridge",
                "current_act": 2,
            },
            "in_sanctuary_peer": {
                "peer_id": "in_sanctuary_peer",
                "identity": "SanctuaryPeer",
                "x": 340.0,
                "y": 140.0,
                "in_sanctuary": True,
                "world_kind": "sanctuary",
                "active_biome": None,
                "current_act": 0,
            },
        }
        rendered_count = renderer.draw_remote_players(client_state, 0.0, 0.0)
        assert rendered_count == 2
    finally:
        client_state.shutdown_save_worker(timeout=1.0)
        host_state.shutdown_save_worker(timeout=1.0)


def test_coop_respite_consensus_gating_ui_input_and_host_authority():
    """Verify can_party_rest(), Respite UI grey-out, [R]/confirm blocking, and Host REST rejection."""
    host_state = GameState(auto_load=False, offline_only=True)
    try:
        # 1. Offline / solo always allows resting
        assert host_state.can_party_rest() == (True, "")

        # 2. Online co-op active run: blocked when remote active runner is outside Respite menu
        respite = Respite((120, 120), (40, 40))
        host_state.world.name = "generated_world"
        host_state.in_sanctuary = False
        host_state.world.interactables.append(respite)
        host_state.network_manager.network_mode = "HOST"
        host_state.active_respite = respite
        host_state.respite_selection_idx = 0
        host_state.player.hp = 40.0
        host_state.player.has_rested_this_session = False

        # One active runner NOT in respite, plus one Waiting Scholar in Sanctuary (must be ignored)
        host_state.network_manager.remote_players = {
            "peer_runner": {
                "peer_id": "peer_runner",
                "identity": "RunnerGuest",
                "x": 140.0,
                "y": 120.0,
                "hp": 55.0,
                "in_sanctuary": False,
                "in_respite_menu": False,
            },
            "peer_waiting": {
                "peer_id": "peer_waiting",
                "identity": "WaitingScholar",
                "x": 400.0,
                "y": 200.0,
                "hp": 100.0,
                "in_sanctuary": True,
                "in_respite_menu": False,
            },
        }

        assert host_state.can_party_rest() == (False, constants.RESPITE_WAIT_FOR_PARTY_MSG)

        # UI renders row 0 in COLOR_GREY with inline waiting status hint
        screen = pygame.Surface((960, 540))
        spy_font = _SpyFont()
        draw_respite_menu(screen, spy_font, host_state)
        rest_row_calls = [c for c in spy_font.calls if "[R] REST:" in c[0]]
        assert rest_row_calls and rest_row_calls[0][1] == constants.COLOR_GREY
        assert any(constants.RESPITE_WAIT_FOR_PARTY_MSG in text for text, _col in spy_font.calls)

        # Input handler blocks [R] (respite_rest) and confirm on row 0, triggering bloom instead
        host_state._handle_dialogue_ui({"respite_rest": True, "move": (0, 0)}, False, None)
        assert host_state.player.hp == pytest.approx(40.0)
        assert host_state.player.has_rested_this_session is False
        assert host_state.bloom_text == constants.RESPITE_WAIT_FOR_PARTY_MSG

        host_state.bloom_text = ""
        host_state.input_ratchet_latched = False
        host_state._handle_dialogue_ui({"move": (0, 0)}, True, None)
        assert host_state.player.hp == pytest.approx(40.0)
        assert host_state.player.has_rested_this_session is False
        assert host_state.bloom_text == constants.RESPITE_WAIT_FOR_PARTY_MSG

        # Host authoritative handler rejects premature REST when Host itself (or another peer) is outside Respite
        dead_slug = SlugEnemy(300, 300)
        dead_slug.hp = 0.0
        host_state.enemies = [dead_slug]
        host_state.active_respite = None
        host_state.network_manager.remote_players["peer_runner"]["in_respite_menu"] = True
        assert host_state.can_party_rest() == (False, constants.RESPITE_WAIT_FOR_PARTY_MSG)

        host_state.pending_remote_respite_actions.append(("peer_runner", "REST", 0, {"max_hp": 100.0}))
        host_state._process_pending_remote_actions()
        assert host_state.network_manager.remote_players["peer_runner"]["hp"] == pytest.approx(55.0)
        assert dead_slug.hp == pytest.approx(0.0)

        # UPGRADE still applies normally without requiring consensus rest check
        host_state.pending_remote_respite_actions.append(("peer_runner", "UPGRADE", 2, {"max_hp": 110.0}))
        host_state._process_pending_remote_actions()
        assert host_state.network_manager.remote_players["peer_runner"]["hp"] == pytest.approx(110.0)

        # 3. Once ALL active non-Sanctuary runners open Respite (Waiting Scholar still in Sanctuary), rest succeeds!
        host_state.active_respite = respite
        assert host_state.can_party_rest() == (True, "")

        host_state._handle_dialogue_ui({"respite_rest": True, "move": (0, 0)}, False, None)
        assert host_state.player.hp == pytest.approx(host_state.player.max_hp)
        assert host_state.player.has_rested_this_session is True
    finally:
        host_state.shutdown_save_worker(timeout=1.0)


def test_coop_respite_post_rest_ready_barrier_and_synchronized_exit():
    """Verify solo/un-rested close immediately, post-rest toggles ready, and Host+Client auto-close together."""
    host_state = GameState(auto_load=False, offline_only=True)
    client_state = GameState(auto_load=False, offline_only=True)
    try:
        respite = Respite((120, 120), (40, 40))
        screen = pygame.Surface((960, 540))

        # 1. Solo/offline post-rest still closes immediately and renders [ CLOSE MENU ]
        host_state.world.name = "generated_world"
        host_state.in_sanctuary = False
        host_state.active_respite = respite
        host_state.respite_rested_during_menu = True
        assert host_state.requires_party_respite_ready() is False
        assert host_state.is_party_respite_ready() is True

        spy_solo = _SpyFont()
        draw_respite_menu(screen, spy_solo, host_state)
        assert any("[ CLOSE MENU ]" in text for text, _col in spy_solo.calls)

        host_state._handle_dialogue_ui({"cancel": True, "move": (0, 0)}, False, None)
        assert host_state.active_respite is None

        # 2. Online co-op WITHOUT resting closes immediately on cancel
        host_state.network_manager.network_mode = "HOST"
        host_state.network_manager.peer_id = "peer_host"
        host_state.network_manager.identity = "HostScholar"
        client_state.network_manager.network_mode = "CLIENT"
        client_state.network_manager.peer_id = "peer_client"
        client_state.network_manager.identity = "ClientScholar"
        client_state.world.name = "generated_world_client"
        client_state.in_sanctuary = False

        host_state.active_respite = respite
        host_state.respite_rested_during_menu = False
        host_state.network_manager.remote_players = {
            "peer_client": {
                "peer_id": "peer_client",
                "identity": "ClientScholar",
                "x": 140.0,
                "y": 120.0,
                "hp": 100.0,
                "in_sanctuary": False,
                "in_respite_menu": True,
                "respite_ready": False,
            },
            "peer_waiting": {
                "peer_id": "peer_waiting",
                "identity": "WaitingScholar",
                "x": 400.0,
                "y": 200.0,
                "hp": 100.0,
                "in_sanctuary": True,
                "in_respite_menu": False,
                "respite_ready": False,
            },
        }
        assert host_state.requires_party_respite_ready() is False
        host_state._handle_dialogue_ui({"cancel": True, "move": (0, 0)}, False, None)
        assert host_state.active_respite is None

        # 3. Online co-op POST-REST: both Host and Client rested -> ready barrier engages
        host_state.active_respite = respite
        host_state.respite_rested_during_menu = True
        host_state.respite_ready = False
        host_state.respite_selection_idx = 5

        client_state.active_respite = respite
        client_state.respite_rested_during_menu = True
        client_state.respite_ready = False
        client_state.respite_selection_idx = 5

        assert host_state.requires_party_respite_ready() is True
        assert host_state.is_party_respite_ready() is False

        # Menu row 5 renders RESPITE_READY_LABEL before Host readies up
        spy_pre = _SpyFont()
        draw_respite_menu(screen, spy_pre, host_state)
        assert any(constants.RESPITE_READY_LABEL in text for text, _col in spy_pre.calls)

        # Pressing confirm on index 5 toggles Host respite_ready True (stays in menu, shows wait bloom)
        host_state.input_ratchet_latched = False
        host_state._handle_dialogue_ui({"move": (0, 0)}, True, None)
        assert host_state.active_respite is respite
        assert host_state.respite_ready is True
        assert host_state.bloom_text == constants.RESPITE_READY_WAIT_MSG

        # Menu row 5 now renders RESPITE_UNREADY_LABEL
        spy_ready = _SpyFont()
        draw_respite_menu(screen, spy_ready, host_state)
        assert any(constants.RESPITE_UNREADY_LABEL in text for text, _col in spy_ready.calls)

        # Pressing Escape toggles Host back to unready without closing
        host_state._handle_dialogue_ui({"cancel": True, "move": (0, 0)}, False, None)
        assert host_state.active_respite is respite
        assert host_state.respite_ready is False

        # Host readies up again and broadcasts state to Client
        host_state._handle_dialogue_ui({"cancel": True, "move": (0, 0)}, False, None)
        assert host_state.respite_ready is True
        host_pkt = host_state.get_local_state()
        assert host_pkt["respite_ready"] is True
        assert host_pkt["session_players"][0]["respite_ready"] is True

        host_pkt["peer_id"] = "peer_host"
        host_pkt["identity"] = "HostScholar"
        client_state.apply_remote_state(("127.0.0.1", 55557), host_pkt)
        assert client_state.network_manager.remote_players["peer_host"]["respite_ready"] is True
        assert client_state.active_respite is respite  # Client hasn't readied yet

        # Client readies up via index 5 -> Waiting Scholar is ignored -> Client auto-closes immediately!
        client_state.input_ratchet_latched = False
        client_state._handle_dialogue_ui({"move": (0, 0)}, True, None)
        assert client_state.active_respite is None
        assert client_state.respite_ready is False

        # Client's updated packet (in_respite_menu=False) arrives at Host -> Host auto-closes too!
        client_pkt = client_state.get_local_state()
        assert client_pkt["in_respite_menu"] is False
        assert client_pkt["respite_ready"] is False
        client_pkt["peer_id"] = "peer_client"
        client_pkt["identity"] = "ClientScholar"
        host_state.apply_remote_state(("127.0.0.1", 55558), client_pkt)
        assert host_state.active_respite is None
        assert host_state.respite_ready is False
    finally:
        client_state.shutdown_save_worker(timeout=1.0)
        host_state.shutdown_save_worker(timeout=1.0)


def test_respite_enemy_stasis_and_aggro_exclusion_for_resting_peers():
    """Verify resting peers are excluded from aggro and non-boss enemies stay in synced stasis until exit."""
    host_state = GameState(auto_load=False, offline_only=True)
    client_state = GameState(auto_load=False, offline_only=True)
    try:
        respite = Respite((120, 120), (40, 40))
        host_state.world.name = "generated_world"
        host_state.in_sanctuary = False
        host_state.weather_manager.damage_enabled = False
        host_state.network_manager.network_mode = "HOST"
        host_state.network_manager.peer_id = "peer_host"
        host_state.network_manager.identity = "HostScholar"
        host_state.player.x, host_state.player.y = 120.0, 120.0

        # One resting remote peer and one active non-resting remote peer
        host_state.network_manager.remote_players = {
            "peer_resting": {
                "peer_id": "peer_resting",
                "identity": "RestingGuest",
                "x": 240.0,
                "y": 180.0,
                "hp": 100.0,
                "in_sanctuary": False,
                "in_respite_menu": True,
                "respite_ready": False,
            },
            "peer_active": {
                "peer_id": "peer_active",
                "identity": "ActiveGuest",
                "x": 500.0,
                "y": 300.0,
                "hp": 100.0,
                "in_sanctuary": False,
                "in_respite_menu": False,
                "respite_ready": False,
            },
        }

        # 1. Actor.get_active_runner_positions() skips resting remote peers & resting local player
        host_state.active_respite = respite
        host_state.respite_rested_during_menu = True
        runners = Actor.get_active_runner_positions(host_state)
        assert runners == [(520.0, 320.0)]

        # 2. Host enemy stasis freezes standard enemies (SlugEnemy) while boss/miniboss still updates
        slug = SlugEnemy(300.0, 300.0)
        slug.network_id = 101
        boss = MarginWarden(600.0, 600.0)
        boss.network_id = 102
        slug_updates = []
        boss_updates = []
        slug.update = lambda dt, gs: slug_updates.append(dt)
        boss.update = lambda dt, gs: boss_updates.append(dt)
        host_state.enemies = [slug, boss]

        assert host_state.is_respite_enemy_stasis_active() is True
        host_state.update(0.05, {"move": (0, 0)})
        assert getattr(slug, "respite_stasis", False) is True
        assert getattr(boss, "respite_stasis", False) is False
        assert not slug_updates
        assert len(boss_updates) == 1

        # 3. Host serializes respite_stasis on enemies and Client mirrors it via _sync_enemies_from_host()
        pkt = host_state.get_local_state()
        slug_pkt = next(e for e in pkt["enemies"] if e["id"] == 101)
        boss_pkt = next(e for e in pkt["enemies"] if e["id"] == 102)
        assert slug_pkt["respite_stasis"] is True
        assert boss_pkt["respite_stasis"] is False

        client_state.network_manager.network_mode = "CLIENT"
        client_state.world.name = "generated_world_client"
        client_state.in_sanctuary = False
        client_state.enemies = []
        client_state._sync_enemies_from_host(pkt["enemies"])
        client_slug = next(e for e in client_state.enemies if getattr(e, "network_id", -1) == 101)
        client_boss = next(e for e in client_state.enemies if getattr(e, "network_id", -1) == 102)
        assert getattr(client_slug, "respite_stasis", False) is True
        assert getattr(client_boss, "respite_stasis", False) is False

        # 4. Once Host AND all remote runners exit the Respite menu, stasis clears & standard enemies resume
        host_state.close_respite_menu()
        host_state.network_manager.remote_players["peer_resting"]["in_respite_menu"] = False
        assert host_state.is_respite_enemy_stasis_active() is False

        host_state.update(0.05, {"move": (0, 0)})
        assert getattr(slug, "respite_stasis", False) is False
        assert len(slug_updates) == 1

        pkt_after = host_state.get_local_state()
        client_state._sync_enemies_from_host(pkt_after["enemies"])
        assert getattr(client_slug, "respite_stasis", False) is False
    finally:
        client_state.shutdown_save_worker(timeout=1.0)
        host_state.shutdown_save_worker(timeout=1.0)


def test_client_act2_catchup_warp_when_target_cleared_and_active_choice_cleaned(monkeypatch, tmp_path):
    """Client in Act 1 catches up to Act 2 on Host current_act==2 (act_warp_target=None) and clears active_choice."""
    monkeypatch.setattr(
        constants,
        "get_generated_world_path",
        lambda: str(tmp_path / "avoid_rain_generated_world.json"),
    )
    host_state = GameState(auto_load=False, offline_only=True)
    client_state = GameState(auto_load=False, offline_only=True)
    try:
        host_state.network_manager.network_mode = "HOST"
        host_state.start_two_act_run("windy_ridge", "swamp_mire")
        act2_world = host_state.act_worlds[2]

        # Configure Client still stranded in Act 1 with open ChoiceOfFates modal and missing act_worlds[2]
        client_state.network_manager.network_mode = "CLIENT"
        client_state.network_manager.is_connected = True
        client_state.in_sanctuary = False
        client_state.waiting_for_host_run = False
        client_state.world.name = "generated_world_client"
        client_state.current_act = 1
        client_state.run_biomes = dict(host_state.run_biomes)
        client_state.act_worlds = {}
        client_state.act2_world_data = None
        client_state.active_choice = {
            "options": [
                {"name": "Option A", "desc": "Buff A", "apply": lambda _gs: None},
                {"name": "Option B", "desc": "Buff B", "apply": lambda _gs: None},
            ],
            "selected_index": 0,
        }

        # 1. Transient fetch_host_map() failure is throttled by cooldown so repeated heartbeats don't spam TCP
        fetch_calls = []
        fake_clock = [100.0]
        monkeypatch.setattr("engine.game_state.time.time", lambda: fake_clock[0])

        def _failing_fetch():
            fetch_calls.append("fail")
            return False

        monkeypatch.setattr(client_state, "fetch_host_map", _failing_fetch)
        host_cleared_payload = {
            "current_act": 2,
            "act_warp_target": None,
            "empowered_act": True,
        }
        client_state.apply_remote_state(("127.0.0.1", 55557), host_cleared_payload)
        client_state.apply_remote_state(("127.0.0.1", 55557), host_cleared_payload)
        assert len(fetch_calls) == 1
        assert client_state.warp_controller.is_active() is False

        # 2. Once cooldown elapses and fetch_host_map() populates act_worlds[2], catch-up warp launches immediately
        fake_clock[0] += constants.NET_ACT_CATCHUP_FETCH_COOLDOWN + 0.1

        def _succeeding_fetch():
            fetch_calls.append("ok")
            client_state.act_worlds[2] = act2_world
            client_state.act2_world_data = act2_world
            return True

        monkeypatch.setattr(client_state, "fetch_host_map", _succeeding_fetch)
        client_state.apply_remote_state(("127.0.0.1", 55557), host_cleared_payload)
        assert len(fetch_calls) == 2
        assert client_state.warp_controller.is_active() is True
        assert client_state.warp_controller.target == "act2"

        # Complete the Ink & Fog warp -> transition_to_act(2) runs and clears active_choice
        for _ in range(180):
            if not client_state.warp_controller.is_active():
                break
            client_state.warp_controller.update(1.0 / 30.0, client_state)

        assert client_state.current_act == 2
        assert client_state.active_choice is None
        assert client_state._resolve_active_biome_key() == "swamp_mire"
    finally:
        client_state.shutdown_save_worker(timeout=1.0)
        host_state.shutdown_save_worker(timeout=1.0)


def test_coop_spawn_offset_host_client_slots_and_wall_fallback():
    """Verify _resolve_coop_spawn_position assigns slot 0 to Host, +28px to Client, and falls back when walled."""
    state = GameState(auto_load=False, offline_only=True)
    try:
        # Build a clean 12x12 open floor grid
        state.world.grid = [[constants.TILE_EMPTY for _ in range(12)] for _ in range(12)]
        state.world.interactables = []
        base_x, base_y = 200.0, 200.0

        # 1. Offline / solo returns exact base coordinates
        state.network_manager.network_mode = "OFFLINE"
        assert state._resolve_coop_spawn_position(base_x, base_y) == (base_x, base_y)

        # 2. Host always receives slot 0 (0, 0)
        state.network_manager.network_mode = "HOST"
        state.network_manager.peer_id = "peer_host"
        assert state._resolve_coop_spawn_position(base_x, base_y) == (base_x, base_y)

        # 3. Client excludes Host peer_id and takes slot 1 (+28px X)
        state.network_manager.network_mode = "CLIENT"
        state.network_manager.peer_id = "peer_client_a"
        state.network_manager.server_peer_id = "peer_host"
        state.network_manager.remote_players = {
            "peer_host": {"peer_id": "peer_host", "is_host": True, "x": base_x, "y": base_y},
        }
        assert state._resolve_coop_spawn_position(base_x, base_y) == (base_x + 28.0, base_y)

        # Second Client with higher peer_id takes slot 2 (-28px X)
        state.network_manager.peer_id = "peer_client_b"
        state.network_manager.remote_players["peer_client_a"] = {
            "peer_id": "peer_client_a",
            "is_host": False,
            "x": base_x + 28.0,
            "y": base_y,
        }
        assert state._resolve_coop_spawn_position(base_x, base_y) == (base_x - 28.0, base_y)

        # 4. Wall collision at candidate (+28, 0) falls back cleanly to (base_x, base_y)
        state.network_manager.peer_id = "peer_client_a"
        state.network_manager.remote_players.pop("peer_client_a", None)
        # Player at (200, 200) occupies tile col 5; +28px reaches x=268 -> tile col 6 (240..280)
        state.world.grid[5][6] = constants.TILE_WALL
        assert state._resolve_coop_spawn_position(base_x, base_y) == (base_x, base_y)
    finally:
        state.shutdown_save_worker(timeout=1.0)


def test_ysorted_scholar_rendering_and_overlapping_nameplate_offset():
    """Verify local + remote Scholars sort by foot Y (y + height) and overlapping nameplates stack vertically."""
    screen = pygame.Surface((640, 360))
    renderer = Renderer(screen)
    state = GameState(auto_load=False, offline_only=True)
    try:
        state.in_sanctuary = False
        state.current_act = 1
        state.run_biomes = {"act1": "windy_ridge"}
        state.world.name = "generated_world_client"
        state.network_manager.network_mode = "CLIENT"
        state.player.x, state.player.y = 200.0, 200.0

        # Remote Scholar north of local (smaller foot Y) must draw BEFORE local Scholar
        state.network_manager.remote_players = {
            "peer_north": {
                "peer_id": "peer_north",
                "identity": "NorthPeer",
                "x": 200.0,
                "y": 150.0,
                "in_sanctuary": False,
                "world_kind": "run",
                "active_biome": "windy_ridge",
                "current_act": 1,
            },
            "peer_south": {
                "peer_id": "peer_south",
                "identity": "SouthPeer",
                "x": 200.0,
                "y": 250.0,
                "in_sanctuary": False,
                "world_kind": "run",
                "active_biome": "windy_ridge",
                "current_act": 1,
            },
        }

        draw_order = []
        in_local_ghost = [False]
        orig_rig = renderer.draw_player_rig
        orig_ghost = renderer.draw_actor_ghost

        def _spy_rig(*args, **kwargs):
            if not in_local_ghost[0]:
                draw_rect = kwargs.get("draw_rect")
                draw_order.append(("remote", draw_rect.y if draw_rect else None))
            return orig_rig(*args, **kwargs)

        def _spy_ghost(actor, ox, oy, st):
            draw_order.append(("local", int(round(actor.y - oy))))
            in_local_ghost[0] = True
            try:
                return orig_ghost(actor, ox, oy, st)
            finally:
                in_local_ghost[0] = False

        renderer.draw_player_rig = _spy_rig
        renderer.draw_actor_ghost = _spy_ghost
        try:
            rendered = renderer.draw_remote_players(state, 0.0, 0.0, include_local=True)
        finally:
            renderer.draw_player_rig = orig_rig
            renderer.draw_actor_ghost = orig_ghost

        assert rendered == 2
        assert draw_order == [("remote", 150), ("local", 200), ("remote", 250)]

        # Overlapping remote nameplates (side-by-side at same Y) must be offset vertically so rects do not intersect
        state.network_manager.remote_players = {
            "peer_left": {
                "peer_id": "peer_left",
                "identity": "ScholarAlpha",
                "x": 200.0,
                "y": 180.0,
                "in_sanctuary": False,
                "world_kind": "run",
                "active_biome": "windy_ridge",
                "current_act": 1,
            },
            "peer_right": {
                "peer_id": "peer_right",
                "identity": "ScholarBeta",
                "x": 228.0,
                "y": 180.0,
                "in_sanctuary": False,
                "world_kind": "run",
                "active_biome": "windy_ridge",
                "current_act": 1,
            },
        }
        spy_font = _SpyFont()
        orig_font = renderer.small_font
        orig_draw_line = pygame.draw.line
        underline_segments = []

        def _spy_draw_line(surf, color, start_pos, end_pos, width=1):
            if color in (constants.NET_REMOTE_HOST_TRIM_COLOR, constants.NET_REMOTE_GUEST_TRIM_COLOR):
                underline_segments.append((start_pos, end_pos))
            return orig_draw_line(surf, color, start_pos, end_pos, width)

        renderer.small_font = spy_font
        renderer.draw_player_rig = lambda *a, **kw: None
        pygame.draw.line = _spy_draw_line
        try:
            assert renderer.draw_remote_players(state, 0.0, 0.0) == 2
        finally:
            pygame.draw.line = orig_draw_line
            renderer.draw_player_rig = orig_rig
            renderer.small_font = orig_font

        assert len(underline_segments) == 2
        first_start, first_end = underline_segments[0]
        second_start, second_end = underline_segments[1]
        first_rect = pygame.Rect(first_start[0], first_start[1] - 16, first_end[0] - first_start[0], 18)
        second_rect = pygame.Rect(second_start[0], second_start[1] - 16, second_end[0] - second_start[0], 18)
        assert second_rect.y < first_rect.y
        assert not first_rect.colliderect(second_rect)
    finally:
        state.shutdown_save_worker(timeout=1.0)
