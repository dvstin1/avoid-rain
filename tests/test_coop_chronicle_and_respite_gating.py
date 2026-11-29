# copyright 2026 Dustin Massop, License: GPLv2
"""Unit tests for authoritative Sanctuary Chronicle warp (anti-split-brain), world filtering & Respite consensus."""
# pylint: disable=wrong-import-position,wrong-import-order,no-member,protected-access

import os

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
import pytest

import constants
from engine.enemy import SlugEnemy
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
        assert state.active_dialogue == constants.CHRONICLE_HOST_ONLY_MSG
        assert state.bloom_text == constants.CHRONICLE_HOST_ONLY_MSG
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
        state.active_dialogue = constants.CHRONICLE_HOST_ONLY_MSG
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
