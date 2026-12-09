# copyright 2026 Dustin Massop, License: GPLv2
"""Regression tests for the Zoned, Lived-In Scriptorium Interior Redesign in Sanctuary.

Verifies:
- Registered SANCTUARY_FLAVOR_PROP_SPECS dimensions/solidity and LevelLoader parsing.
- Presence of all five interior zones (NW Archive, NE Bindery, Central Nave seating & runner,
  SW Scholar's Sleeping Quarters, SE Hearth & Provisions Alcove) in both maps/sanctuary.json
  and generate_sanctuary(), with non-empty storytelling descriptions and zero AABB overlaps.
- Full BFS walkable connectivity from player_start (38, 14) to COOP_SPAWN_OFFSETS, The Chronicle,
  Chronicler (including waypoint (44, 12)), Binder, Wellspring, LoreFragment, cots, hearth/provisions,
  and the south exit (38, 21).
- Wide-prop footprint expansion for 80x40 Sanctuary FlavorProps in generate_maps.py.
- Woven runner gating on wood_floor and clean headless rendering with cached procedural sprites.
"""
# pylint: disable=no-member,protected-access,too-many-locals

from collections import deque
import json
import os

import pygame

import constants
from engine.game_state import GameState
from engine.maps import create_world
from engine.stats import StatisticsTracker
from engine.world import (
    Binder,
    Chronicler,
    FlavorProp,
    LevelLoader,
    LoreFragment,
    PatrolPoint,
    WarpPortal,
    Wellspring,
)
from generate_maps import (
    SYMBOL_BENCH,
    SYMBOL_BOOKCASE,
    SYMBOL_FLOOR,
    SYMBOL_STRUCTURE,
    SYMBOL_WALL,
    _get_solid_prop_footprint,
    _get_wide_prop_cells,
    generate_sanctuary,
    validate_wide_prop_clearances,
)
from rendering.renderer import Renderer


def _ensure_pygame_dummy():
    if "SDL_VIDEODRIVER" not in os.environ and not pygame.display.get_init():
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    if "SDL_AUDIODRIVER" not in os.environ:
        os.environ["SDL_AUDIODRIVER"] = "dummy"
    pygame.init()


def _rects_overlap(rect_a, rect_b) -> bool:
    ax, ay, aw, ah = rect_a
    bx, by, bw, bh = rect_b
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


def _bfs_reachable(walkable, start):
    """Return all 4-connected walkable tiles reachable from start."""
    if start not in walkable:
        return set()
    visited = {start}
    queue = deque([start])
    while queue:
        cx, cy = queue.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (cx + dx, cy + dy)
            if nxt in walkable and nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return visited


def _has_reachable_neighbor(reachable, cells) -> bool:
    """Return True if at least one tile in cells (or a 4-adjacent neighbor) is in reachable."""
    for tx, ty in cells:
        if (tx, ty) in reachable:
            return True
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (tx + dx, ty + dy) in reachable:
                return True
    return False


def _assert_five_zones_present(grid, entities, zones, label):
    """Verify all five Scriptorium interior zones, partial dividers, benches, and props."""
    # Partial interior divider walls: SW (y=15, x=29..32) and SE (y=15, x=45..48)
    for dx in range(29, 33):
        assert grid[15][dx] == SYMBOL_WALL, f"{label}: missing SW divider wall at ({dx}, 15)"
    for dx in range(33, 36):
        assert grid[15][dx] == SYMBOL_FLOOR, f"{label}: SW opening blocked at ({dx}, 15)"
    for dx in range(45, 49):
        assert grid[15][dx] == SYMBOL_WALL, f"{label}: missing SE divider wall at ({dx}, 15)"
    for dx in range(42, 44):
        assert grid[15][dx] == SYMBOL_FLOOR, f"{label}: SE opening blocked at ({dx}, 15)"

    # 1. NW Archive & Chronicler's Study
    for bx, by in ((30, 8), (34, 8), (30, 10)):
        assert grid[by][bx] == SYMBOL_BOOKCASE, f"{label}: missing NW bookcase at ({bx},{by})"
    assert grid[12][32] == SYMBOL_STRUCTURE
    assert entities["32,12"]["prop_type"] == "scriptorium_desk"
    assert len(entities["32,12"].get("dialogue", "").strip()) > 15

    # 2. NE Bindery & Folio Stacks
    for bx, by in ((41, 8), (45, 8), (46, 10)):
        assert grid[by][bx] == SYMBOL_BOOKCASE, f"{label}: missing NE bookcase at ({bx},{by})"
    assert grid[12][42] == SYMBOL_STRUCTURE
    assert entities["42,12"]["prop_type"] == "scriptorium_desk"
    assert len(entities["42,12"].get("dialogue", "").strip()) > 15
    assert grid[12][44] == "2", f"{label}: Chronicler waypoint '2' at (44,12) must remain unobstructed"

    # 3. Central Nave seating & woven runner
    assert grid[16][35] == SYMBOL_BENCH and entities["35,16"]["facing"] == "east"
    assert grid[17][35] == SYMBOL_FLOOR
    assert grid[16][41] == SYMBOL_BENCH and entities["41,16"]["facing"] == "west"
    assert grid[17][41] == SYMBOL_FLOOR
    assert grid[16][38] == "W"
    assert grid[14][38] == "P"
    for cx, cy in ((37, 14), (39, 14), (38, 15)):
        assert grid[cy][cx] == SYMBOL_FLOOR, f"{label}: co-op spawn neighbor ({cx},{cy}) must be open floor"
    assert "woven_runner" in zones and len(zones["woven_runner"]) == 1
    runner = zones["woven_runner"][0]
    assert (runner["x"], runner["y"], runner["w"], runner["h"]) == (37, 13, 3, 8)

    # 4. SW Scholar's Sleeping Quarters
    for cot_xy in ((29, 16), (29, 18)):
        cx, cy = cot_xy
        assert grid[cy][cx] == SYMBOL_STRUCTURE, f"{label}: missing scholar_cot at {cot_xy}"
        meta = entities[f"{cx},{cy}"]
        assert meta["prop_type"] == "scholar_cot"
        assert len(meta.get("dialogue", "").strip()) > 15
    assert grid[19][29] == "d"
    assert grid[19][31] == SYMBOL_BENCH and entities["31,19"]["facing"] == "north"

    # 5. SE Hearth & Provisions Alcove
    assert grid[16][47] == SYMBOL_STRUCTURE
    assert entities["47,16"]["prop_type"] == "hearth_kettle"
    assert len(entities["47,16"].get("dialogue", "").strip()) > 15
    assert grid[17][44] == SYMBOL_STRUCTURE
    assert entities["44,17"]["prop_type"] == "provisions_table"
    assert len(entities["44,17"].get("dialogue", "").strip()) > 15
    assert grid[19][48] == "d"
    assert grid[19][45] == SYMBOL_BENCH and entities["45,19"]["facing"] == "north"

    # Floor book stacks present across zones with storytelling dialogue
    book_stacks = [
        (key, meta)
        for key, meta in entities.items()
        if isinstance(meta, dict) and meta.get("prop_type") == "floor_book_stack"
    ]
    assert len(book_stacks) >= 4, f"{label}: expected floor_book_stack props across zones"
    for key, meta in book_stacks:
        assert len(meta.get("dialogue", "").strip()) > 15, f"{label}: empty dialogue on floor_book_stack@{key}"


def test_sanctuary_five_zones_alignment_and_zero_aabb_overlaps():
    """Both maps/sanctuary.json and generate_sanctuary() include all 5 zones with zero AABB overlap."""
    with open("maps/sanctuary.json", "r", encoding="utf-8") as handle:
        static_data = json.load(handle)

    fresh = generate_sanctuary(seed=108)
    static_grid = [list(row) for row in static_data["grid"]]

    _assert_five_zones_present(static_grid, static_data["entities"], static_data["zones"], "maps/sanctuary.json")
    _assert_five_zones_present(fresh.grid, fresh.entities, fresh.zones, "generate_sanctuary(seed=108)")

    # Static map and default-seed generator stay 100% aligned
    assert static_grid == fresh.grid
    assert static_data["entities"] == fresh.entities
    assert static_data["zones"] == fresh.zones

    # Loaded FlavorProps match SANCTUARY_FLAVOR_PROP_SPECS and have zero AABB overlap with walls/interactables
    grid, interactables, *_rest = LevelLoader.load_json_map("maps/sanctuary.json")
    ts = constants.TILE_SIZE

    flavor_props = [
        obj for obj in interactables
        if isinstance(obj, FlavorProp) and getattr(obj, "prop_type", None) in constants.SANCTUARY_FLAVOR_PROP_SPECS
    ]
    seen_types = {obj.prop_type for obj in flavor_props}
    assert seen_types == set(constants.SANCTUARY_FLAVOR_PROP_SPECS.keys())

    for prop in flavor_props:
        exp_w, exp_h, exp_solid = constants.SANCTUARY_FLAVOR_PROP_SPECS[prop.prop_type]
        assert (prop.width, prop.height) == (float(exp_w), float(exp_h))
        assert prop.is_solid is exp_solid
        assert prop.is_interactive is True
        assert isinstance(prop.dialogue_text, str) and len(prop.dialogue_text.strip()) > 15

        # Zero overlap with any wall tile
        px, py, pw, ph = prop.rect
        x0, y0 = int(px // ts), int(py // ts)
        x1, y1 = int((px + pw - 1) // ts), int((py + ph - 1) // ts)
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                assert grid[ty][tx] == constants.TILE_EMPTY, (
                    f"{prop.prop_type}@({x0},{y0}) overlaps wall tile at ({tx},{ty})"
                )

        # Zero AABB overlap with any other interactable
        for other in interactables:
            if other is not prop:
                assert not _rects_overlap(prop.rect, other.rect), (
                    f"{prop.prop_type}@({x0},{y0}) overlaps {other.name}@{other.rect}"
                )


def test_sanctuary_full_bfs_connectivity_to_all_zones_and_coop_spawns():
    """Verify full BFS walkable connectivity from (38,14) to all zones, NPCs, props, and south exit."""
    with open("maps/sanctuary.json", "r", encoding="utf-8") as handle:
        data = json.load(handle)

    grid = [list(row) for row in data["grid"]]
    entities = data["entities"]
    h_grid, w_grid = len(grid), len(grid[0])

    # Check single-component connectivity both with entities (wide 80x40 T expansion & non-solid book stacks)
    # and without entities (legacy fallback signature).
    for ent_arg in (entities, None):
        impassable, _ = _get_solid_prop_footprint(grid, entities=ent_arg)
        walkable = {(x, y) for y in range(h_grid) for x in range(w_grid) if (x, y) not in impassable}
        start = (38, 14)
        assert start in walkable
        reachable = _bfs_reachable(walkable, start)
        assert reachable == walkable, f"Disconnected walkable tiles (entities={ent_arg is not None})"

        # Co-op spawn offsets & south exit directly walkable
        for direct_pt in ((37, 14), (39, 14), (38, 15), (38, 21), (31, 12), (44, 12), (43, 17), (46, 14)):
            assert direct_pt in reachable, f"Expected {direct_pt} directly walkable and reachable"

        # All key stations, NPCs, sleeping cots, desks, hearth, provisions table reachable
        world = create_world("sanctuary")
        ts = constants.TILE_SIZE
        for obj in world.interactables:
            if isinstance(obj, (WarpPortal, Chronicler, Binder, Wellspring, LoreFragment, PatrolPoint)):
                cells = [(int(obj.x // ts), int(obj.y // ts))]
                assert _has_reachable_neighbor(reachable, cells), f"Unreachable {obj.name}@{cells}"
            elif getattr(obj, "prop_type", None) in constants.SANCTUARY_FLAVOR_PROP_SPECS:
                cells = constants.get_sanctuary_flavor_prop_footprint_tiles(
                    int(obj.x // ts), int(obj.y // ts), obj.prop_type
                )
                assert _has_reachable_neighbor(reachable, cells), f"Unreachable {obj.prop_type}@{cells}"


def test_wide_sanctuary_flavor_prop_footprint_and_clearance_validation():
    """Verify _get_wide_prop_cells and validate_wide_prop_clearances handle 80x40 Sanctuary FlavorProps."""
    entities = {
        "3,1": {"prop_type": "hearth_kettle"},
        "6,1": {"prop_type": "provisions_table"},
        "3,3": {"prop_type": "scriptorium_desk"},
        "6,3": {"prop_type": "scholar_cot"},
        "8,3": {"prop_type": "floor_book_stack"},
    }
    assert _get_wide_prop_cells(SYMBOL_STRUCTURE, 3, 1, entities) == ((3, 1), (4, 1))
    assert _get_wide_prop_cells(SYMBOL_STRUCTURE, 6, 1, entities) == ((6, 1), (7, 1))
    assert _get_wide_prop_cells(SYMBOL_STRUCTURE, 3, 3, entities) == ((3, 3), (4, 3))
    assert _get_wide_prop_cells(SYMBOL_STRUCTURE, 6, 3, entities) == ((6, 3),)
    assert _get_wide_prop_cells(SYMBOL_STRUCTURE, 8, 3, entities) == ((8, 3),)

    # Clipping 80x40 hearth_kettle hitting wall on its secondary tile gets cleared cleanly
    clip_grid = [
        list("##########"),
        list("#..T#....#"),  # (3,1) hearth_kettle secondary (4,1) hits '#'
        list("#..T.....#"),  # (3,2) scriptorium_desk valid at (3,2),(4,2)
        list("##########"),
    ]
    clip_ents = {
        "3,1": {"prop_type": "hearth_kettle"},
        "3,2": {"prop_type": "scriptorium_desk"},
    }
    cleared = validate_wide_prop_clearances(clip_grid, entities=clip_ents)
    assert cleared == 1
    assert clip_grid[1][3] == SYMBOL_FLOOR
    assert "3,1" not in clip_ents
    assert clip_grid[2][3] == SYMBOL_STRUCTURE
    assert "3,2" in clip_ents


def test_sanctuary_interior_rendering_woven_runner_gating_and_dialogue():
    """Verify dummy SDL rendering, cached procedural sprites, runner wood_floor gating, and dialogue."""
    _ensure_pygame_dummy()
    screen = pygame.Surface((constants.SCREEN_WIDTH, constants.SCREEN_HEIGHT))
    renderer = Renderer(screen)

    # All 5 procedural sprites pre-cached at exact dimensions without touching assets/
    for ptype, (exp_w, exp_h, _solid) in constants.SANCTUARY_FLAVOR_PROP_SPECS.items():
        ckey = constants.SANCTUARY_FLAVOR_PROP_CACHE_KEYS[ptype]
        assert ckey in renderer.prop_cache, f"Missing cached procedural sprite {ckey}"
        surf = renderer.prop_cache[ckey]
        assert surf.get_size() == (exp_w, exp_h)

    state = GameState(auto_load=False, stats=StatisticsTracker())
    try:
        state.network_manager.stop_network()
        # Woven runner is gated on wood_floor and leaves get_sanctuary_zone_type == 'wood_floor'
        assert state.world.get_sanctuary_zone_type(38, 14) == "wood_floor"
        assert state.world.is_on_sanctuary_woven_runner(38, 14) is True
        assert state.world.is_on_sanctuary_woven_runner(37, 13) is True
        assert state.world.is_on_sanctuary_woven_runner(39, 20) is True
        assert state.world.is_on_sanctuary_woven_runner(36, 14) is False
        assert state.world.is_on_sanctuary_woven_runner(38, 21) is False

        # Synthetic Sanctuary grid with no wood_floor zone must NOT render runner tiles
        synthetic = GameState(auto_load=False, stats=StatisticsTracker())
        try:
            synthetic.network_manager.stop_network()
            synthetic.world.name = "sanctuary"
            synthetic.world.sanctuary_zones = {}
            assert synthetic.world.is_on_sanctuary_woven_runner(38, 14) is False
        finally:
            synthetic.shutdown_save_worker(timeout=1.0)

        # Render full redesigned Sanctuary interior cleanly (inside view)
        renderer.sanctuary_interior_alpha = 1.0
        state.camera.instant_center((38 * constants.TILE_SIZE, 15 * constants.TILE_SIZE))
        renderer.render(state)

        # Verify hearth subtle ember glow surface cached during render
        assert any(k[0] == "hearth_ember_glow" for k in renderer._fx_surface_cache)

        # Verify every new FlavorProp type delivers storytelling dialogue with zero mechanical reward
        state.player.hp = 65.0
        state.player.flask_charges = 1
        for ptype in constants.SANCTUARY_FLAVOR_PROP_SPECS:
            prop = next(o for o in state.world.interactables if getattr(o, "prop_type", None) == ptype)
            state.active_dialogue = None
            prop.execute_interaction(state)
            assert isinstance(state.active_dialogue, dict)
            assert state.active_dialogue["speaker"] == prop.name
            assert len(state.active_dialogue["text"].strip()) > 15
            assert state.player.hp == 65.0
            assert state.player.flask_charges == 1
    finally:
        state.shutdown_save_worker(timeout=1.0)
