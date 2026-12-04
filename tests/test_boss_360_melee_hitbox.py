# copyright 2026 Dustin Massop, License: GPLv2
"""
Unit tests for 360-degree oriented melee hitboxes, SAT collision, and
rotated telegraph polygon rendering across Boss subclasses.
"""
# pylint: disable=wrong-import-position,no-member,protected-access,too-many-locals

import math
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

import constants
from engine.actor import ActorState
from engine.enemy import (
    FinalAuthor,
    MarginWarden,
    MeadowCensorBoss,
    Miniboss,
    MinibossM2,
    MinibossM3,
    NightBoss,
    RimecrestArbiterBoss,
    SlugBoss,
    _oriented_box_overlaps_aabb,
)
from engine.game_state import GameState
from engine.physics import check_aabb_collision
from engine.stats import StatisticsTracker
from rendering.renderer import Renderer


BOSS_CLASSES = (
    Miniboss,
    MinibossM2,
    MinibossM3,
    MarginWarden,
    NightBoss,
    FinalAuthor,
)

DIAGONAL_ANGLES_DEG = (45.0, 135.0, 225.0, 315.0)
DIAGONAL_DISTANCES_PX = (75.0, 115.0)
MELEE_ATTACK_TYPES = ("THRUST", "SWING")


def _make_state():
    """Create a headless offline GameState with disk writes disabled."""
    pygame.init()
    state = GameState(stats=StatisticsTracker(), auto_load=False, offline_only=True)
    state.network_manager.stop_network()
    state.save_stats = lambda wait=False: None
    state.in_sanctuary = False
    return state


def _place_player_center(player, cx, cy):
    """Position player so its center lies at (cx, cy)."""
    player.x = cx - player.width / 2.0
    player.y = cy - player.height / 2.0


@pytest.mark.parametrize("boss_cls", BOSS_CLASSES)
@pytest.mark.parametrize("attack_type", MELEE_ATTACK_TYPES)
@pytest.mark.parametrize("angle_deg", DIAGONAL_ANGLES_DEG)
@pytest.mark.parametrize("dist_px", DIAGONAL_DISTANCES_PX)
def test_boss_diagonal_360_melee_hits_all_classes(boss_cls, attack_type, angle_deg, dist_px):
    """All melee Boss subclasses hit a player at 45/135/225/315 deg diagonals at 75px and 115px."""
    state = _make_state()
    boss = boss_cls(400.0, 400.0)
    boss.damage = 20.0
    boss.attack_type = attack_type
    boss.state = ActorState.STRIKE

    rad = math.radians(angle_deg)
    ux, uy = math.cos(rad), math.sin(rad)
    boss.facing = (ux, uy)

    bcx, bcy = boss.get_center()
    _place_player_center(state.player, bcx + ux * dist_px, bcy + uy * dist_px)
    state.player.hp = 100.0
    state.enemies = [boss]

    hit = boss.attempt_damage_player(state)
    assert hit is True, (
        f"{boss_cls.__name__} {attack_type} at {angle_deg} deg ({dist_px}px) should hit player"
    )
    assert state.player.hp < 100.0


@pytest.mark.parametrize("boss_cls", BOSS_CLASSES)
@pytest.mark.parametrize("angle_deg", DIAGONAL_ANGLES_DEG)
def test_thrust_sat_rejects_aabb_corner_false_positives(boss_cls, angle_deg):
    """A player offset > 40px perpendicular to a 45-degree THRUST is NOT falsely hit by AABB corners."""
    state = _make_state()
    boss = boss_cls(400.0, 400.0)
    boss.damage = 20.0
    boss.attack_type = "THRUST"
    boss.state = ActorState.STRIKE

    rad = math.radians(angle_deg)
    ux, uy = math.cos(rad), math.sin(rad)
    px, py = -uy, ux
    boss.facing = (ux, uy)

    box_cx, box_cy, _ux, _uy, _hl, _hw = boss.get_attack_oriented_box()
    # Place player 48px (> 40px) perpendicular to the narrow 30px THRUST center:
    # outside the true rotated corridor (15 + 20*sqrt(2) ~= 43.28px) yet inside the rotated AABB!
    perp_offset = 48.0
    _place_player_center(state.player, box_cx + px * perp_offset, box_cy + py * perp_offset)
    state.player.hp = 100.0
    state.enemies = [boss]

    # Sanity check: naive AABB check would have falsely hit here, proving SAT is doing real work.
    assert check_aabb_collision(boss.get_attack_hitbox(), state.player.rect) is True
    assert _oriented_box_overlaps_aabb(*boss.get_attack_oriented_box(), state.player.rect) is False

    hit = boss.attempt_damage_player(state)
    assert hit is False, f"{boss_cls.__name__} SAT should reject perpendicular offset outside narrow THRUST"
    assert state.player.hp == 100.0


def test_boss_oriented_box_polygon_and_cardinal_hitbox_compatibility():
    """Verify unconditional IDLE geometry, zero-vector fallback, perimeter polygon, and exact cardinal AABBs."""
    boss = Miniboss(100.0, 100.0, hp=100)
    assert boss.state == ActorState.IDLE

    # Near-zero facing defaults cleanly to (1.0, 0.0)
    boss.facing = (0.0, 0.0)
    boss.attack_type = "THRUST"
    box = boss.get_attack_oriented_box()
    assert box == pytest.approx((224.0, 132.0, 1.0, 0.0, 50.0, 15.0))
    assert boss.get_attack_hitbox() == (174.0, 117.0, 100.0, 30.0)

    # Cardinal left THRUST
    boss.facing = (-1.0, 0.0)
    assert boss.get_attack_hitbox() == (-10.0, 117.0, 100.0, 30.0)

    # Cardinal right SWING
    boss.facing = (1.0, 0.0)
    boss.attack_type = "SWING"
    assert boss.get_attack_hitbox() == (169.0, 72.0, 50.0, 120.0)

    # Diagonal polygon has 4 distinct corners whose bounds match get_attack_hitbox()
    boss.facing = (1.0, 1.0)
    poly = boss.get_attack_polygon()
    assert len(poly) == 4
    hx, hy, hw, hh = boss.get_attack_hitbox()
    xs = [pt[0] for pt in poly]
    ys = [pt[1] for pt in poly]
    assert hx == pytest.approx(min(xs))
    assert hy == pytest.approx(min(ys))
    assert hw == pytest.approx(max(xs) - min(xs))
    assert hh == pytest.approx(max(ys) - min(ys))


def test_boss_parry_body_contact_dormant_and_remote_mitigation_preserved():
    """Verify parry, body_rect contact, dormant guard, and remote Scholar mitigation still work."""
    state = _make_state()
    boss = Miniboss(300.0, 300.0)
    boss.damage = 20.0
    boss.attack_type = "THRUST"
    boss.state = ActorState.STRIKE
    boss.facing = (1.0, 1.0)
    rad = math.radians(45.0)
    ux, uy = math.cos(rad), math.sin(rad)
    bcx, bcy = boss.get_center()

    # 1. Dormant guard suppresses all hits
    boss.dormant_boss_summon = True
    _place_player_center(state.player, bcx + ux * 85.0, bcy + uy * 85.0)
    state.player.hp = 100.0
    assert boss.attempt_damage_player(state) is False
    assert state.player.hp == 100.0
    boss.dormant_boss_summon = False

    # 2. Parry during diagonal STRIKE staggers boss without damaging player
    boss.is_parryable = True
    state.player.is_parry_active = lambda: True
    assert boss.attempt_damage_player(state) is True
    assert state.player.hp == 100.0
    assert boss.state == ActorState.RECOVERY
    assert boss.stagger_timer > 0.0

    # 3. Body contact damage works even when not in STRIKE state
    state.player.is_parry_active = lambda: False
    boss.state = ActorState.CHASE
    _place_player_center(state.player, bcx, bcy)
    state.player.hp = 100.0
    assert boss.attempt_damage_player(state) is True
    assert state.player.hp < 100.0

    # 4. Remote player damage via diagonal STRIKE applies BINDER_MAX_DAMAGE_MITIGATION cap
    _place_player_center(state.player, 50.0, 50.0)  # Local player far away
    boss.state = ActorState.STRIKE
    boss.facing = (ux, uy)
    rem_x = bcx + ux * 95.0 - constants.PLAYER_WIDTH / 2.0
    rem_y = bcy + uy * 95.0 - constants.PLAYER_HEIGHT / 2.0
    state.network_manager.remote_players = {
        ("127.0.0.1", 55556): {
            "x": rem_x,
            "y": rem_y,
            "hp": 100.0,
            "script_modifiers": {"damage_mitigation": 0.99},
        }
    }
    assert boss.attempt_damage_player(state) is True
    expected_hp = 100.0 - boss.damage * (1.0 - constants.BINDER_MAX_DAMAGE_MITIGATION)
    assert state.network_manager.remote_players[("127.0.0.1", 55556)]["hp"] == pytest.approx(expected_hp)


def test_custom_hitbox_night_bosses_retain_overridden_hitboxes():
    """SlugBoss, MeadowCensorBoss, and RimecrestArbiterBoss preserve their custom get_attack_hitbox overrides."""
    slug = SlugBoss(200.0, 200.0)
    slug.state = ActorState.STRIKE
    slug.attack_mode = "CHARGE"
    assert slug.get_attack_hitbox()[2:] == (
        float(constants.SLUG_BOSS_CHARGE_HITBOX_SIZE),
        float(constants.SLUG_BOSS_CHARGE_HITBOX_SIZE),
    )

    meadow = MeadowCensorBoss(200.0, 200.0)
    meadow.state = ActorState.STRIKE
    meadow.attack_mode = "SCYTHE"
    assert meadow.get_attack_hitbox()[2:] == (144.0, 144.0)

    rime = RimecrestArbiterBoss(200.0, 200.0)
    rime.state = ActorState.STRIKE
    rime.attack_mode = "FROST_BREATH"
    assert rime.get_attack_hitbox() == (200.0, 200.0, 0.0, 0.0)
    assert not rime.get_attack_polygon()


def test_renderer_draws_rotated_360_telegraph_polygon_and_aabb_fallback():
    """_draw_actor_ghost_content draws rotated telegraph polygons in dummy SDL and keeps AABB fallback."""
    state = _make_state()
    screen = pygame.Surface((constants.SCREEN_WIDTH, constants.SCREEN_HEIGHT))
    renderer = Renderer(screen)

    boss = Miniboss(300.0, 300.0)
    boss.facing = (1.0, 1.0)
    boss.attack_type = "THRUST"

    bg = (0, 0, 0)
    for actor_state in (ActorState.WIND_UP, ActorState.STRIKE):
        boss.state = actor_state
        screen.fill(bg)
        renderer._draw_actor_ghost_content(boss, 0.0, 0.0, state)

        # Center of the rotated THRUST corridor should be tinted by the translucent grey polygon
        box_cx, box_cy, ux, uy, _hl, _hw = boss.get_attack_oriented_box()
        px, py = -uy, ux
        inside_px = screen.get_at((int(round(box_cx)), int(round(box_cy))))[:3]
        assert inside_px[0] > 0 and inside_px == (inside_px[0], inside_px[0], inside_px[0])

        # Point outside the narrow 30px rotated corridor (perpendicular +30px) but inside its AABB stays black
        out_x = int(round(box_cx + px * 30.0))
        out_y = int(round(box_cy + py * 30.0))
        hx, hy, hw, hh = boss.get_attack_hitbox()
        assert hx <= out_x <= hx + hw and hy <= out_y <= hy + hh
        assert screen.get_at((out_x, out_y))[:3] == bg

    # Verify fallback path for an actor defining only get_attack_hitbox() (no get_attack_polygon())
    class _LegacyHitboxActor:
        name = "Legacy Sentinel"
        x = 500.0
        y = 300.0
        width = 64
        height = 64
        facing = (1.0, 0.0)

        def get_visual_packet(self):
            """Return minimal STRIKE visual packet for legacy AABB fallback test."""
            return {
                "base": "STRIKE",
                "posture": "NORMAL",
                "overlays": [],
                "facing": self.facing,
                "timer": 0.1,
                "anim_timer": 0.0,
                "color_hint": (120, 120, 120),
            }

        def get_attack_hitbox(self):
            """Return fixed AABB attack hitbox for fallback verification."""
            return (620.0, 320.0, 80.0, 40.0)

    legacy = _LegacyHitboxActor()
    screen.fill(bg)
    renderer._draw_actor_ghost_content(legacy, 0.0, 0.0, state)
    fallback_px = screen.get_at((660, 340))[:3]
    assert fallback_px[0] > 0 and fallback_px == (fallback_px[0], fallback_px[0], fallback_px[0])
