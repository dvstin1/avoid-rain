# copyright 2026 Dustin Massop, License: GPLv2
"""Unit tests for configurable Night Boss damage scaling across all Night Bosses and Acts."""

import math
from types import SimpleNamespace

import pytest

import constants
from engine.enemy import (
    FinalAuthor,
    FlutterEnemy,
    GaleVaneRaptorBoss,
    GlassKilnBasiliskBoss,
    MarginWarden,
    MeadowCensorBoss,
    Miniboss,
    MinibossM2,
    MinibossM3,
    NightBoss,
    PunctuationWolfEnemy,
    RimecrestArbiterBoss,
    SlugBoss,
    SlugEnemy,
    SluiceGateLeviathanBoss,
    SmearEnemy,
    TypesetterAutomatonBoss,
)


class _DummyPlayer:
    """Minimal headless player stub capturing exact raw damage dealt by boss attacks."""

    def __init__(self, x=100.0, y=100.0, hp=500.0):
        self.x = float(x)
        self.y = float(y)
        self.width = 40.0
        self.height = 40.0
        self.hp = float(hp)
        self.damage_log = []
        self.frost_hits = []

    @property
    def rect(self):
        """Return AABB tuple matching Player.rect."""
        return (self.x, self.y, self.width, self.height)

    def get_center(self):
        """Return world center coordinates."""
        return (self.x + self.width * 0.5, self.y + self.height * 0.5)

    def take_damage(self, amount, bypass_stagger=False, audio_manager=None, game_state=None):
        """Record incoming damage and subtract from hp."""
        _ = (bypass_stagger, audio_manager, game_state)
        self.damage_log.append(float(amount))
        self.hp = max(0.0, self.hp - float(amount))

    def apply_frost_exposure(self, amount):
        """Record chill exposure hits."""
        self.frost_hits.append(float(amount))


def _make_state(player=None, spawn_slime_pool=None, current_act=1):
    """Build a lightweight headless state namespace for boss attack tests."""
    return SimpleNamespace(
        player=player,
        world=None,
        enemies=[],
        audio_manager=None,
        network_manager=SimpleNamespace(network_mode="OFFLINE", remote_players={}),
        active_respite=None,
        in_sanctuary=False,
        death_timer=0.0,
        current_act=current_act,
        empowered_act=False,
        spawn_slime_pool=spawn_slime_pool,
    )


NIGHT_BOSS_SPECS = (
    (NightBoss, constants.MINIBOSS_DAMAGE, constants.NIGHT_BOSS_MAX_HP),
    (SlugBoss, constants.MINIBOSS_DAMAGE, constants.NIGHT_BOSS_MAX_HP),
    (MeadowCensorBoss, constants.MINIBOSS_DAMAGE, constants.MEADOW_CENSOR_HP),
    (RimecrestArbiterBoss, constants.RIMECREST_ARBITER_DAMAGE, constants.RIMECREST_ARBITER_HP),
    (GaleVaneRaptorBoss, constants.MINIBOSS_DAMAGE, constants.NIGHT_BOSS_MAX_HP),
    (TypesetterAutomatonBoss, constants.MINIBOSS_DAMAGE, constants.NIGHT_BOSS_MAX_HP),
    (GlassKilnBasiliskBoss, constants.MINIBOSS_DAMAGE, constants.NIGHT_BOSS_MAX_HP),
    (SluiceGateLeviathanBoss, constants.MINIBOSS_DAMAGE, constants.NIGHT_BOSS_MAX_HP),
)


@pytest.mark.parametrize("boss_cls,base_dmg,expected_hp", NIGHT_BOSS_SPECS)
def test_all_night_bosses_default_damage_scale_and_unchanged_hp(boss_cls, base_dmg, expected_hp):
    """Every Night Boss subclass starts at 0.25x damage_multiplier and melee damage with unchanged max_hp."""
    assert constants.NIGHT_BOSS_DAMAGE_SCALE_DEFAULT == pytest.approx(0.25)
    assert constants.NIGHT_BOSS_DAMAGE_SCALES[boss_cls.__name__] == pytest.approx(0.25)

    boss = boss_cls(200.0, 200.0)
    assert boss.damage_multiplier == pytest.approx(0.25)
    assert boss.damage == pytest.approx(float(base_dmg) * 0.25)
    assert boss.max_hp == pytest.approx(float(expected_hp))
    assert boss.hp == pytest.approx(float(expected_hp))

    # Anti-cheese ink bolts inherit 0.25x scaling
    state = _make_state()
    assert boss._fire_ink_bolt(200.0, 200.0, 400.0, 200.0, state)  # pylint: disable=protected-access
    assert boss.ink_bolts[-1]["damage"] == pytest.approx(float(constants.BOSS_BOLT_DAMAGE) * 0.25)


def test_classic_night_boss_secondary_attacks_scaled_to_quarter():
    """SlugBoss slime pools, MeadowCensorBoss tar geysers, and RimecrestArbiterBoss breath scale by 0.25x."""
    scale = constants.NIGHT_BOSS_DAMAGE_SCALE_DEFAULT

    # 1. SlugBoss slime pools
    slug_pools = []
    slug_boss = SlugBoss(200.0, 200.0)
    slug_boss._release_slime_pools(  # pylint: disable=protected-access
        _make_state(spawn_slime_pool=lambda *args, **kwargs: slug_pools.append(kwargs["damage"]))
    )
    assert len(slug_pools) == constants.SLUG_BOSS_SLIME_POOL_COUNT
    assert all(d == pytest.approx(constants.SLUG_BOSS_SLIME_POOL_DAMAGE * scale) for d in slug_pools)

    # 2. MeadowCensorBoss tar geysers (normal + TypeError fallback)
    tar_pools = []
    censor = MeadowCensorBoss(200.0, 200.0)
    censor._release_tar_geysers(  # pylint: disable=protected-access
        _make_state(spawn_slime_pool=lambda x, y, radius, duration, damage, style="tar": tar_pools.append(damage))
    )
    assert len(tar_pools) == constants.MEADOW_CENSOR_TAR_POOL_COUNT
    assert all(d == pytest.approx(constants.SLUG_BOSS_SLIME_POOL_DAMAGE * scale) for d in tar_pools)

    tar_fallback_pools = []
    censor._tar_released = False  # pylint: disable=protected-access
    censor._release_tar_geysers(  # pylint: disable=protected-access
        _make_state(spawn_slime_pool=lambda x, y, radius, duration, damage: tar_fallback_pools.append(damage))
    )
    assert len(tar_fallback_pools) == constants.MEADOW_CENSOR_TAR_POOL_COUNT
    assert all(d == pytest.approx(constants.SLUG_BOSS_SLIME_POOL_DAMAGE * scale) for d in tar_fallback_pools)

    # 3. RimecrestArbiterBoss frost breath tick
    arbiter = RimecrestArbiterBoss(200.0, 200.0)
    arbiter.facing = (1.0, 0.0)
    acx, acy = arbiter.get_center()
    player_frost = _DummyPlayer(x=acx + 60.0 - 20.0, y=acy - 20.0)
    arbiter._apply_frost_breath_tick(0.5, _make_state(player=player_frost))  # pylint: disable=protected-access
    assert player_frost.damage_log == [pytest.approx(constants.RIMECREST_ARBITER_BREATH_DPS * scale * 0.5)]


def test_raptor_and_typesetter_secondary_attacks_scaled_to_quarter():
    """GaleVaneRaptorBoss dashes/volleys and TypesetterAutomatonBoss shockwaves/volleys scale by 0.25x."""
    scale = constants.NIGHT_BOSS_DAMAGE_SCALE_DEFAULT

    # GaleVaneRaptorBoss wind shear volley & crosswind dive dash contact
    raptor = GaleVaneRaptorBoss(200.0, 200.0)
    raptor._fire_wind_shear_volley(420.0, 250.0, _make_state())  # pylint: disable=protected-access
    assert raptor.ink_bolts
    assert all(b["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE * scale) for b in raptor.ink_bolts)

    player_dash = _DummyPlayer(x=220.0, y=220.0)
    raptor.attack_mode = "crosswind_dive"
    raptor.dive_substate = "dash"
    raptor.dash_dir = (1.0, 0.0)
    raptor.mode_timer = 0.25
    raptor.dash_hit_applied = False
    raptor.update(0.016, _make_state(player=player_dash))
    assert player_dash.damage_log == [pytest.approx(constants.GALE_RAPTOR_DASH_DAMAGE * scale)]

    # TypesetterAutomatonBoss slug volley, platen stamp radial bolts, and shockwave ring
    typesetter = TypesetterAutomatonBoss(200.0, 200.0)
    typesetter._fire_type_slug_volley(450.0, 250.0, _make_state())  # pylint: disable=protected-access
    assert typesetter.ink_bolts
    assert all(b["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE * scale) for b in typesetter.ink_bolts)

    typesetter.ink_bolts.clear()
    typesetter._execute_platen_stamp_impact(_make_state())  # pylint: disable=protected-access
    assert typesetter.ink_bolts
    assert all(b["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE * scale) for b in typesetter.ink_bolts)

    tcx, tcy = typesetter.get_center()
    player_ring = _DummyPlayer(x=tcx + 89.5 - 20.0, y=tcy - 20.0)
    typesetter.shockwave_rings = [{
        "x": float(tcx),
        "y": float(tcy),
        "radius": 24.0,
        "max_radius": 155.0,
        "life": 0.52,
        "max_life": 0.52,
        "hit_player": False,
        "stamp_index": 1,
    }]
    typesetter._update_shockwave_rings(0.26, _make_state(player=player_ring))  # pylint: disable=protected-access
    assert player_ring.damage_log == [pytest.approx(constants.TYPESETTER_STAMP_RING_DAMAGE * scale)]


def test_basilisk_and_leviathan_secondary_attacks_scaled_to_quarter():
    """GlassKilnBasiliskBoss beams/volleys and SluiceGateLeviathanBoss wave arcs/volleys scale by 0.25x."""
    scale = constants.NIGHT_BOSS_DAMAGE_SCALE_DEFAULT

    # GlassKilnBasiliskBoss prism bolt volley & solar refraction beam
    basilisk = GlassKilnBasiliskBoss(200.0, 200.0)
    basilisk._fire_prism_bolt_volley(450.0, 250.0, _make_state())  # pylint: disable=protected-access
    assert basilisk.ink_bolts
    assert all(b["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE * scale) for b in basilisk.ink_bolts)

    bcx, bcy = basilisk.get_center()
    player_beam = _DummyPlayer(x=bcx + 120.0 - 20.0, y=bcy - 20.0)
    basilisk.beam_active = True
    basilisk.beam_hit_cooldown = 0.0
    basilisk.beam_angle_rad = 0.0
    basilisk._check_refraction_beam_damage(_make_state(player=player_beam))  # pylint: disable=protected-access
    assert player_beam.damage_log == [pytest.approx(constants.GLASS_BASILISK_BEAM_DAMAGE * scale)]

    # SluiceGateLeviathanBoss water jet volley, tidal slam radial bolts, and hydraulic wave arc
    leviathan = SluiceGateLeviathanBoss(200.0, 200.0)
    leviathan._fire_water_jet_volley(450.0, 250.0, _make_state())  # pylint: disable=protected-access
    assert leviathan.ink_bolts
    assert all(b["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE * scale) for b in leviathan.ink_bolts)

    leviathan.ink_bolts.clear()
    leviathan.surge_dir = (1.0, 0.0)
    leviathan._execute_tidal_slam_impact(_make_state())  # pylint: disable=protected-access
    assert leviathan.ink_bolts
    assert all(b["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE * scale) for b in leviathan.ink_bolts)

    lcx, lcy = leviathan.get_center()
    player_wave = _DummyPlayer(x=lcx + 88.0 - 20.0, y=lcy - 20.0)
    leviathan.wave_arcs = [{
        "x": float(lcx),
        "y": float(lcy),
        "angle": 0.0,
        "radius": 26.0,
        "max_radius": 150.0,
        "life": 0.50,
        "max_life": 0.50,
        "hit_player": False,
        "slam_index": 1,
    }]
    leviathan._update_wave_arcs(0.25, _make_state(player=player_wave))  # pylint: disable=protected-access
    assert player_wave.damage_log == [pytest.approx(constants.SLUICE_LEVIATHAN_WAVE_DAMAGE * scale)]


def test_per_boss_override_only_affects_target_boss_and_keeps_others_unchanged(monkeypatch):
    """Overriding one NIGHT_BOSS_DAMAGE_SCALES entry scales only that boss, not peers or FinalAuthor."""
    monkeypatch.setitem(constants.NIGHT_BOSS_DAMAGE_SCALES, "SlugBoss", 0.6)

    slug_boss = SlugBoss(200.0, 200.0)
    assert slug_boss.damage_multiplier == pytest.approx(0.6)
    assert slug_boss.damage == pytest.approx(constants.MINIBOSS_DAMAGE * 0.6)

    pools = []
    state = _make_state(
        spawn_slime_pool=lambda x, y, radius, duration, damage: pools.append(damage),
        current_act=1,
    )
    slug_boss._release_slime_pools(state)  # pylint: disable=protected-access
    assert len(pools) == constants.SLUG_BOSS_SLIME_POOL_COUNT
    assert all(d == pytest.approx(constants.SLUG_BOSS_SLIME_POOL_DAMAGE * 0.6) for d in pools)

    assert slug_boss._fire_ink_bolt(200.0, 200.0, 400.0, 200.0, state)  # pylint: disable=protected-access
    assert slug_boss.ink_bolts[-1]["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE * 0.6)

    # Other Night Bosses stay at 0.25
    for peer_cls, base_dmg in (
        (MeadowCensorBoss, constants.MINIBOSS_DAMAGE),
        (RimecrestArbiterBoss, constants.RIMECREST_ARBITER_DAMAGE),
        (GaleVaneRaptorBoss, constants.MINIBOSS_DAMAGE),
    ):
        peer = peer_cls(200.0, 200.0)
        assert peer.damage_multiplier == pytest.approx(0.25)
        assert peer.damage == pytest.approx(float(base_dmg) * 0.25)

    # FinalAuthor and non-NightBoss Minibosses remain at 1.0
    author = FinalAuthor(200.0, 200.0)
    assert author.damage_multiplier == pytest.approx(1.0)
    assert author._fire_ink_bolt(200.0, 200.0, 400.0, 200.0, state)  # pylint: disable=protected-access
    assert author.ink_bolts[-1]["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE)

    for mb_cls in (Miniboss, MinibossM2, MinibossM3, MarginWarden):
        mb = mb_cls(200.0, 200.0)
        assert mb.damage_multiplier == pytest.approx(1.0)
        assert mb.damage == pytest.approx(constants.MINIBOSS_DAMAGE)
        assert mb._fire_ink_bolt(200.0, 200.0, 400.0, 200.0, state)  # pylint: disable=protected-access
        assert mb.ink_bolts[-1]["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE)


def test_phase2_summoned_minions_remain_unscaled(monkeypatch):
    """Phase-2 summoned minions keep 1.0x damage even when Night Boss damage scales are overridden."""
    monkeypatch.setitem(constants.NIGHT_BOSS_DAMAGE_SCALES, "SlugBoss", 0.6)

    slug_state = _make_state(current_act=1)
    SlugBoss(200.0, 200.0)._summon_phase2_minions(slug_state)  # pylint: disable=protected-access
    summoned_slugs = [e for e in slug_state.enemies if isinstance(e, SlugEnemy)]
    assert len(summoned_slugs) == constants.SLUG_BOSS_MINION_COUNT
    assert all(m.damage_multiplier == pytest.approx(1.0) for m in summoned_slugs)
    assert all(m.damage == pytest.approx(constants.SLUG_DAMAGE) for m in summoned_slugs)

    censor_state = _make_state(current_act=1)
    MeadowCensorBoss(200.0, 200.0)._summon_phase2_wolves(censor_state)  # pylint: disable=protected-access
    summoned_wolves = [e for e in censor_state.enemies if isinstance(e, PunctuationWolfEnemy)]
    assert len(summoned_wolves) == constants.MEADOW_CENSOR_MINION_COUNT
    assert all(w.damage_multiplier == pytest.approx(1.0) for w in summoned_wolves)
    assert all(w.damage == pytest.approx(constants.WOLF_DAMAGE) for w in summoned_wolves)

    arbiter_state = _make_state(current_act=1)
    RimecrestArbiterBoss(200.0, 200.0)._summon_phase2_vanguard(arbiter_state)  # pylint: disable=protected-access
    summoned_vanguard = [e for e in arbiter_state.enemies if isinstance(e, (SmearEnemy, FlutterEnemy))]
    assert len(summoned_vanguard) == constants.RIMECREST_ARBITER_MINION_COUNT
    for minion in summoned_vanguard:
        assert minion.damage_multiplier == pytest.approx(1.0)
        expected = constants.SMEAR_DAMAGE if isinstance(minion, SmearEnemy) else constants.FLUTTER_DAMAGE
        assert minion.damage == pytest.approx(expected)


def test_rimecrest_override_scales_melee_and_breath(monkeypatch):
    """Overriding NIGHT_BOSS_DAMAGE_SCALES['RimecrestArbiterBoss'] scales both halberd damage and frost breath."""
    monkeypatch.setitem(constants.NIGHT_BOSS_DAMAGE_SCALES, "RimecrestArbiterBoss", 0.5)
    arbiter = RimecrestArbiterBoss(200.0, 200.0)
    assert arbiter.damage_multiplier == pytest.approx(0.5)
    assert arbiter.damage == pytest.approx(constants.RIMECREST_ARBITER_DAMAGE * 0.5)

    arbiter.facing = (1.0, 0.0)
    acx, acy = arbiter.get_center()
    player = _DummyPlayer(x=acx + 50.0 - 20.0, y=acy - 20.0)
    arbiter._apply_frost_breath_tick(0.25, _make_state(player=player))  # pylint: disable=protected-access
    assert player.damage_log == [pytest.approx(constants.RIMECREST_ARBITER_BREATH_DPS * 0.5 * 0.25)]


@pytest.mark.parametrize("act_num", (2, 3, 4, 5))
def test_apply_act_scaling_composes_with_night_boss_damage_multiplier(act_num):
    """apply_act_scaling() composes 0.25 * dmg_m across Acts 2-5 for melee and secondary attacks."""
    sat = constants.get_act_saturation(act_num)
    dmg_m = float(sat["damage_multiplier"])
    hp_m = float(sat["hp_multiplier"])
    expected_mult = 0.25 * dmg_m

    slug_boss = SlugBoss(200.0, 200.0)
    slug_boss.apply_act_scaling(hp_multiplier=hp_m, damage_multiplier=dmg_m)
    assert slug_boss.damage_multiplier == pytest.approx(expected_mult)
    assert slug_boss.damage == pytest.approx(constants.MINIBOSS_DAMAGE * expected_mult)
    assert slug_boss.max_hp == pytest.approx(constants.NIGHT_BOSS_MAX_HP * hp_m)

    pools = []
    state = _make_state(spawn_slime_pool=lambda x, y, radius, duration, damage: pools.append(damage))
    slug_boss._release_slime_pools(state)  # pylint: disable=protected-access
    assert all(d == pytest.approx(constants.SLUG_BOSS_SLIME_POOL_DAMAGE * expected_mult) for d in pools)
    assert slug_boss._fire_ink_bolt(200.0, 200.0, 400.0, 200.0, state)  # pylint: disable=protected-access
    assert slug_boss.ink_bolts[-1]["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE * expected_mult)

    arbiter = RimecrestArbiterBoss(200.0, 200.0)
    arbiter.apply_act_scaling(hp_multiplier=hp_m, damage_multiplier=dmg_m)
    assert arbiter.damage_multiplier == pytest.approx(expected_mult)
    assert arbiter.damage == pytest.approx(constants.RIMECREST_ARBITER_DAMAGE * expected_mult)
    assert math.isclose(arbiter.max_hp, constants.RIMECREST_ARBITER_HP * hp_m)

    raptor = GaleVaneRaptorBoss(200.0, 200.0)
    raptor.apply_act_scaling(hp_multiplier=hp_m, damage_multiplier=dmg_m)
    assert raptor.damage_multiplier == pytest.approx(expected_mult)
    raptor._fire_wind_shear_volley(420.0, 250.0, state)  # pylint: disable=protected-access
    assert all(b["damage"] == pytest.approx(constants.BOSS_BOLT_DAMAGE * expected_mult) for b in raptor.ink_bolts)
