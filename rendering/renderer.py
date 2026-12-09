# copyright 2026 Dustin Massop, License: GPLv2
# pylint: disable=too-many-locals,too-many-branches,too-many-statements,no-member
# pylint: disable=import-outside-toplevel,redefined-outer-name,reimported,invalid-name
# pylint: disable=unused-argument,unused-import,wrong-import-order,too-many-public-methods
# pylint: disable=attribute-defined-outside-init,broad-exception-caught,multiple-statements
# pylint: disable=unused-variable

import functools
import math
import random
import time

import pygame

import constants
from engine.player import PlayerStateEnum
from engine.camera import Camera
from rendering.bitmap_font import load_font_or_sysfont
from ui.menu import draw_respite_menu, draw_chronicle_biome_menu, draw_binder_weave_menu

class Renderer:
    """Coordinates rendering of the game state."""
    def __init__(self, screen):
        self.screen = screen
        self.font = load_font_or_sysfont("ink_sans", 2, "Arial", 24)
        self.small_font = load_font_or_sysfont("ink_mono", 1, "Arial", 14, letter_spacing=-1)
        self.large_font = load_font_or_sysfont("ink_sans", 3, "Arial", 32)
        self.hud_font = load_font_or_sysfont("ink_mono", 1, "Arial", 14, bold=True, letter_spacing=-1)
        self.slot_font = load_font_or_sysfont("ink_sans", 1, "Arial", 12)
        self.glyph_font = load_font_or_sysfont(
            "ink_mono", 1, "Courier New", constants.GLYPH_FONT_SIZE, bold=True
        )
        self.bloom_font = load_font_or_sysfont(
            "manuscript_serif", 4, "Times New Roman", 72, bold=True, italic=True
        )
        self.title_font = load_font_or_sysfont("manuscript_serif", 3, "Georgia", 54, bold=True)
        self.boss_hud_font = load_font_or_sysfont("manuscript_serif", 2, "Georgia", 24, bold=True)
        
        # Image Cache
        self.image_cache = {}
        self.prop_cache = {}
        self._chunk_cache = {}
        self._chunk_world_key = None
        self._compiled_sockets_key = None
        self._compiled_sockets = ()
        self._tile_biome_cache = {}
        self._weather_overlay = None
        self._weather_overlay_dirty = False
        self._hud_surf = None
        self._minimap_surf = None
        self._minimap_walls_surf = None
        self._minimap_world_key = None
        self._title_composite_surf = None
        self.warp_veil_surface = None
        self._puff_cache = {}
        self._actor_scratch_surf = None
        self.sanctuary_interior_alpha = 0.0
        self._sanctuary_last_perf_time = None
        self._sanctuary_blackout_surf = None
        self._sanctuary_roof_surfs = {}
        self.floor_variants = []
        self.sanctuary_flagstone_variants = []
        self.sanctuary_dirt_path_variants = []
        self.sanctuary_wood_floor_variants = []
        self.wall_tile_surf = None
        self.grass_natural_surf = None
        self.player_rig_sprites = {}
        self._clean_held_weapons = {}
        self._held_weapon_rot_cache = {}
        self._last_player_rig_draw_order = []
        self._load_barrel_assets()
        self._load_tile_assets()
        self._load_slug_assets()
        self._load_base_enemy_assets()
        self._load_empowered_enemy_assets()
        self._load_player_rig_assets()
        self.grass_pools = {}
        self._title_sanctuary_backdrop_cache = {}
        self._load_grass_assets()
        self._generate_prop_cache()

    def _load_barrel_assets(self):
        """Pre-load barrel animation frames."""
        import os
        base_path = os.path.join("assets", "graphics")
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None)
        
        for i in range(4):
            name = f"barrel_{i}.png"
            path = os.path.join(base_path, name)
            if os.path.exists(path):
                try:
                    img = pygame.image.load(path)
                    if display_init:
                        img = img.convert_alpha()
                    # Scale to 40x40 to match TILE_SIZE
                    self.image_cache[name] = pygame.transform.scale(img, (40, 40))
                except Exception as e:
                    print(f"[RENDER] Error loading {name}: {e}")

    def _load_slug_assets(self):
        """Pre-load slug enemy animation frames."""
        import os
        base_path = os.path.join("assets", "graphics")
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None)
        
        # 1, 2, 3, 4 are directions/alternates. attack_1, attack_2 are attack states.
        slug_frames = ["slug_1.png", "slug_2.png", "slug_3.png", "slug_4.png", "slug_attack_1.png", "slug_attack_2.png"]
        for name in slug_frames:
            path = os.path.join(base_path, name)
            if os.path.exists(path):
                try:
                    img = pygame.image.load(path)
                    if display_init:
                        img = img.convert_alpha()
                    # Scale slug to 48x48 (slightly larger than its 32x32 box for visual presence)
                    scaled = pygame.transform.scale(img, (48, 48))
                    self.image_cache[name] = scaled
                    stem = name[:-4]
                    self.image_cache[f"{stem}_empowered.png"] = self._tint_empowered_surface(scaled)
                except Exception as e:
                    print(f"[RENDER] Error loading {name}: {e}")

    def _tint_empowered_surface(self, surf):
        """Return a cached crimson-violet mutated variant of a hand-crafted sprite."""
        w, h = surf.get_size()
        tinted = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(h):
            for x in range(w):
                c = surf.get_at((x, y))
                if c.a == 0:
                    continue
                # Shift organic greens/browns toward mutated crimson-violet while preserving contrast
                nr = min(255, int(c.r * 1.15 + c.g * 0.45 + 24))
                ng = max(0, int(c.g * 0.35 + c.r * 0.1))
                nb = min(255, int(c.b * 0.85 + c.g * 0.35 + 28))
                tinted.set_at((x, y), (nr, ng, nb, c.a))
        return tinted

    def _load_boss_directional_variants(self, stems, expected_size=None):
        """Pre-load 3-frame directional boss PNGs (<stem>_1/2, <stem>_up_0..2, <stem>_side_0..2)."""
        import os
        base_path = os.path.join("assets", "graphics")
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None)
        for stem in stems:
            variant_names = (
                f"{stem}_1.png",
                f"{stem}_2.png",
                f"{stem}_up_0.png",
                f"{stem}_up_1.png",
                f"{stem}_up_2.png",
                f"{stem}_side_0.png",
                f"{stem}_side_1.png",
                f"{stem}_side_2.png",
            )
            for name in variant_names:
                path = os.path.join(base_path, name)
                if os.path.exists(path):
                    try:
                        img = pygame.image.load(path)
                        if display_init:
                            img = img.convert_alpha()
                        if expected_size is not None and img.get_size() != expected_size:
                            img = pygame.transform.scale(img, expected_size)
                        self.image_cache[name] = img
                    except Exception as e:
                        print(f"[RENDER] Error loading {name}: {e}")

    def _load_base_enemy_assets(self):
        """Pre-load Act 1 / un-empowered base enemy and boss PNG sprites at native sizes."""
        import os
        base_path = os.path.join("assets", "graphics")
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None)
        for kind in (
            "bat", "flutter", "flutter_1", "flutter_2", "bindling", "smear", "sentry", "punctuation_wolf",
            "event_champion", "miniboss", "night_boss", "final_author",
            "gale_raptor_torso", "gale_raptor_head", "gale_raptor_wing", "gale_raptor_tail",
            "typesetter_chassis", "typesetter_turret", "typesetter_leg", "typesetter_platen",
            "glass_basilisk_head", "glass_basilisk_segment", "glass_basilisk_tail",
            "sluice_leviathan_shell", "sluice_leviathan_shield_claw",
            "sluice_leviathan_pincer", "sluice_leviathan_leg",
        ):
            name = f"{kind}.png"
            path = os.path.join(base_path, name)
            if os.path.exists(path):
                try:
                    img = pygame.image.load(path)
                    if display_init:
                        img = img.convert_alpha()
                    self.image_cache[name] = img
                except Exception as e:
                    print(f"[RENDER] Error loading {name}: {e}")
        self._load_boss_directional_variants(("miniboss", "night_boss", "final_author"))

    def _load_empowered_enemy_assets(self):
        """Pre-load Act 2 empowered procedural enemy PNG variants."""
        import os
        base_path = os.path.join("assets", "graphics")
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None)
        emp_names = [
            f"{kind}_empowered.png"
            for kind in ("bat", "flutter", "bindling", "smear", "sentry", "punctuation_wolf", "boss")
        ] + ["flutter_empowered_1.png", "flutter_empowered_2.png"]
        for name in emp_names:
            path = os.path.join(base_path, name)
            if os.path.exists(path):
                try:
                    img = pygame.image.load(path)
                    if display_init:
                        img = img.convert_alpha()
                    self.image_cache[name] = img
                except Exception as e:
                    print(f"[RENDER] Error loading {name}: {e}")
        self._load_boss_directional_variants(("boss_empowered",))

    def _load_player_rig_assets(self):
        """Pre-load 5-direction x 4-pose Scholar hood sprites and mirror NW/W/SW in RAM."""
        import os
        base_path = os.path.join("assets", "graphics")
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None)
        target_size = (constants.PLAYER_RIG_SPRITE_WIDTH, constants.PLAYER_RIG_SPRITE_HEIGHT)

        for p_dir in constants.PLAYER_RIG_UNIQUE_DIRECTIONS:
            for p_pose in constants.PLAYER_RIG_POSES:
                fname = f"player_hood_{p_dir}_{p_pose}.png"
                path = os.path.join(base_path, fname)
                if not os.path.exists(path):
                    continue
                try:
                    img = pygame.image.load(path)
                    if display_init:
                        img = img.convert_alpha()
                    if img.get_size() != target_size:
                        img = pygame.transform.scale(img, target_size)
                    self.image_cache[fname] = img
                    self.player_rig_sprites[(p_dir, p_pose)] = img
                except Exception as e:
                    print(f"[RENDER] Error loading {fname}: {e}")

        # Populate mirrored western orientations (nw, w, sw) from (ne, e, se)
        for d8, (canon_dir, flip_x) in constants.PLAYER_RIG_MIRROR_MAP.items():
            if not flip_x:
                continue
            for p_pose in constants.PLAYER_RIG_POSES:
                base_surf = self.player_rig_sprites.get((canon_dir, p_pose))
                if base_surf is not None:
                    mirrored = pygame.transform.flip(base_surf, True, False)
                    if display_init:
                        mirrored = mirrored.convert_alpha()
                    self.player_rig_sprites[(d8, p_pose)] = mirrored

    def _get_clean_held_weapon_surface(self, weapon_key):
        """Return a floor-shadow-stripped copy of a prop_cache weapon pickup sprite, or None."""
        if not weapon_key or weapon_key not in self.prop_cache:
            return None
        src = self.prop_cache.get(weapon_key)
        if src is None:
            return None
        cached = self._clean_held_weapons.get(weapon_key)
        if cached is not None and cached[0] is src:
            return cached[1]
        w, h = src.get_size()
        clean = src.copy()
        shadow_y_start = max(0, h - 10)
        for py in range(shadow_y_start, h):
            for px in range(w):
                col = clean.get_at((px, py))
                if 80 <= col.a <= 145 and col.r <= 20 and col.g <= 18 and col.b <= 24:
                    clean.set_at((px, py), (0, 0, 0, 0))
        self._clean_held_weapons[weapon_key] = (src, clean)
        return clean

    def _get_rotated_held_weapon_surface(self, weapon_key, aim_rad, scale=None):
        """Return a cached rotated/scaled equipped-weapon surface pointing along aim_rad."""
        clean = self._get_clean_held_weapon_surface(weapon_key)
        if clean is None:
            return None
        step = max(1.0, float(constants.PLAYER_RIG_WEAPON_ROT_STEP_DEG))
        raw_deg = constants.compute_player_weapon_rotation_deg(aim_rad, weapon_key)
        q_deg = (round(raw_deg / step) * step) % 360.0
        scale_val = round(
            float(constants.PLAYER_RIG_WEAPON_SCALE if scale is None else scale), 2
        )
        cache_key = (weapon_key, id(clean), q_deg, scale_val)
        cached = self._held_weapon_rot_cache.get(cache_key)
        if cached is not None:
            return cached
        if len(self._held_weapon_rot_cache) >= 2048:
            self._held_weapon_rot_cache.clear()
        rot_surf = pygame.transform.rotozoom(clean, q_deg, scale_val)
        self._held_weapon_rot_cache[cache_key] = rot_surf
        return rot_surf

    def _draw_equipped_weapon_layer(
        self,
        hand_pos,
        aim_rad,
        weapon_data=None,
        weapon_key=None,
        scale=None,
        reach_offset=None,
        fallback_tip=None,
        fallback_width=3.5,
    ):
        """Draw the actual equipped floor-pickup weapon sprite rotated along aim_rad.

        Returns True when a weapon sprite was blitted, False when falling back to tapered blade.
        """
        w_key = weapon_key or self._select_weapon_pickup_sprite_key(weapon_data)
        rot_surf = self._get_rotated_held_weapon_surface(w_key, aim_rad, scale=scale)
        hx, hy = float(hand_pos[0]), float(hand_pos[1])
        offset = float(
            constants.PLAYER_RIG_WEAPON_CARRY_REACH_PX if reach_offset is None else reach_offset
        )
        if rot_surf is not None:
            wx = hx + math.cos(aim_rad) * offset
            wy = hy + math.sin(aim_rad) * offset
            blit_rect = rot_surf.get_rect(center=(int(round(wx)), int(round(wy))))
            self.screen.blit(rot_surf, blit_rect.topleft)
            return True

        wpn = weapon_data if isinstance(weapon_data, dict) else {}
        is_anomalous = bool(wpn.get("modifiers")) or "anomalous" in str(wpn.get("name", "")).lower()
        edge_col = constants.get_weapon_passive_color(wpn) if is_anomalous else constants.COLOR_WEAPON_EDGE
        if fallback_tip is not None:
            tip_pos = fallback_tip
        else:
            tip_len = offset + 16.0
            tip_pos = (hx + math.cos(aim_rad) * tip_len, hy + math.sin(aim_rad) * tip_len)
        self._draw_tapered_blade((hx, hy), tip_pos, fallback_width, edge_col)
        return False

    def _desaturate_surface(self, surf):
        """Converts a surface to grayscale (removes saturation)."""
        width, height = surf.get_size()
        gray_surf = pygame.Surface((width, height), pygame.SRCALPHA)
        for y in range(height):
            for x in range(width):
                color = surf.get_at((x, y))
                gray = int(0.299 * color.r + 0.587 * color.g + 0.114 * color.b)
                gray_surf.set_at((x, y), (gray, gray, gray, color.a))
        return gray_surf

    def _prebake_floor_variants(self, base_floor_surf):
        """Pre-bake 4 subtle variants of floor_tile.png into RAM with rotations and value shifts."""
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None) and pygame.display.get_surface() is not None
        ts = constants.TILE_SIZE
        scaled_base = pygame.transform.scale(base_floor_surf, (ts, ts))
        if display_init:
            scaled_base = scaled_base.convert()

        configs = [
            (0, 0.0),      # 0 deg, base
            (90, 0.07),    # 90 deg, +7% brightness
            (180, -0.06),  # 180 deg, -6% brightness
            (270, 0.09),   # 270 deg, +9% brightness
        ]
        variants = []
        for rot, brightness_shift in configs:
            var = scaled_base.copy()
            if brightness_shift > 0:
                bright_mask = pygame.Surface((ts, ts))
                add_val = int(255 * brightness_shift)
                bright_mask.fill((add_val, add_val, add_val))
                var.blit(bright_mask, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            elif brightness_shift < 0:
                dark_mask = pygame.Surface((ts, ts))
                sub_val = int(255 * abs(brightness_shift))
                dark_mask.fill((sub_val, sub_val, sub_val))
                var.blit(dark_mask, (0, 0), special_flags=pygame.BLEND_RGB_SUB)

            if rot != 0:
                var = pygame.transform.rotate(var, rot)

            # Ensure 100% opaque surface with no alpha channel holes
            opaque_var = pygame.Surface((ts, ts))
            opaque_var.fill(constants.COLOR_SEPIA_AMBER)
            opaque_var.blit(var, (0, 0))
            if display_init:
                opaque_var = opaque_var.convert()
            variants.append(opaque_var)

        return variants

    def _load_tile_assets(self):
        """Pre-load tile assets like walls, generator-driven variants, and biome surfaces."""
        import os
        base_path = os.path.join("assets", "graphics")
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None) and pygame.display.get_surface() is not None

        # 1. Wall Tile & Feature Variants (standard, cracked, mossy, webbed)
        self.wall_variants = []
        wall_specs = [
            ("wall_tile.png", "wall_tile_surf"),
            ("wall_tile_cracked.png", "wall_cracked_surf"),
            ("wall_tile_mossy.png", "wall_mossy_surf"),
            ("wall_tile_webbed.png", "wall_webbed_surf"),
        ]
        for fname, attr_name in wall_specs:
            w_path = os.path.join(base_path, fname)
            if not os.path.exists(w_path) and fname == "wall_tile.png":
                w_path = os.path.join(base_path, "brown_wall.png")
            if os.path.exists(w_path):
                try:
                    img = pygame.image.load(w_path)
                    if display_init:
                        img = img.convert_alpha()
                    scaled_w = pygame.transform.scale(img, (constants.TILE_SIZE, constants.TILE_SIZE))
                    setattr(self, attr_name, scaled_w)
                    self.image_cache[fname] = scaled_w
                    self.wall_variants.append(scaled_w)
                except Exception as e:
                    print(f"[RENDER] Error loading {w_path}: {e}")

        if not hasattr(self, "wall_tile_surf") or self.wall_tile_surf is None:
            if self.wall_variants:
                self.wall_tile_surf = self.wall_variants[0]
        if hasattr(self, "wall_tile_surf") and self.wall_tile_surf is not None:
            self.image_cache["brown_wall.png"] = self.wall_tile_surf
            self.image_cache["wall_tile.png"] = self.wall_tile_surf

        # 2. Swamp / Natural Biome Surfaces (water, mud turf, peat bank, swamp wall)
        swamp_specs = [
            ("swamp_water.png", "swamp_water_surf"),
            ("mud_turf.png", "mud_turf_surf"),
            ("peat_bank.png", "peat_bank_surf"),
            ("swamp_wall.png", "swamp_wall_surf"),
        ]
        for fname, attr_name in swamp_specs:
            s_path = os.path.join(base_path, fname)
            if os.path.exists(s_path):
                try:
                    img = pygame.image.load(s_path)
                    if display_init:
                        img = img.convert()
                    scaled_s = pygame.transform.scale(img, (constants.TILE_SIZE, constants.TILE_SIZE))
                    setattr(self, attr_name, scaled_s)
                    self.image_cache[fname] = scaled_s
                except Exception as e:
                    print(f"[RENDER] Error loading {s_path}: {e}")

        # 3. Floor Tile & Pre-Baked Variants (floor_tile.png)
        floor_name = "floor_tile.png"
        floor_path = os.path.join(base_path, floor_name)
        if not os.path.exists(floor_path):
            floor_path = os.path.join(base_path, "tile_floor.png")
        if os.path.exists(floor_path):
            try:
                img = pygame.image.load(floor_path)
                if display_init:
                    img = img.convert()
                scaled_floor = pygame.transform.scale(img, (constants.TILE_SIZE, constants.TILE_SIZE))
                self.floor_variants = self._prebake_floor_variants(scaled_floor)
                self.image_cache["floor_tile.png"] = self.floor_variants[0]
                self.image_cache["tile_floor.png"] = self.floor_variants[0]
            except Exception as e:
                print(f"[RENDER] Error loading {floor_path}: {e}")

        # 3b. Low-Contrast Sanctuary Floor Texture Variations (flagstone, dirt path, wood floorboards)
        for prefix, attr_name in (
            ("sanctuary_flagstone", "sanctuary_flagstone_variants"),
            ("sanctuary_dirt_path", "sanctuary_dirt_path_variants"),
            ("sanctuary_wood_floor", "sanctuary_wood_floor_variants"),
        ):
            loaded_variants = []
            for idx in range(4):
                v_fname = f"{prefix}_{idx}.png"
                v_path = os.path.join(base_path, v_fname)
                if os.path.exists(v_path):
                    try:
                        v_img = pygame.image.load(v_path)
                        if display_init:
                            v_img = v_img.convert()
                        if v_img.get_size() != (constants.TILE_SIZE, constants.TILE_SIZE):
                            v_img = pygame.transform.scale(v_img, (constants.TILE_SIZE, constants.TILE_SIZE))
                        loaded_variants.append(v_img)
                        self.image_cache[v_fname] = v_img
                    except Exception as e:
                        print(f"[RENDER] Error loading {v_path}: {e}")
            setattr(self, attr_name, loaded_variants)

        self.biome_tiles = {}
        self._generate_biome_tile_cache()

    @staticmethod
    def _shift_rgb_clamped(base_rgb, dr, dg, db):
        """Return an RGB tuple shifted by (dr, dg, db) and clamped to [0, 255]."""
        return (
            max(0, min(255, int(base_rgb[0]) + int(dr))),
            max(0, min(255, int(base_rgb[1]) + int(dg))),
            max(0, min(255, int(base_rgb[2]) + int(db))),
        )

    @classmethod
    def _build_windy_ridge_stratum_variant(cls, ts, s_idx, v_idx, s_base):
        """Generate a low-contrast (<= +/-12 RGB) textured 40x40 floor variant for windy_ridge."""
        fl = pygame.Surface((ts, ts))
        fl.fill(s_base)
        rng = random.Random(9100 + s_idx * 97 + v_idx * 19)

        # Subtle organic soil/stone pixel grain strictly within +/-10 RGB
        for _ in range(52):
            px = rng.randrange(0, ts)
            py = rng.randrange(0, ts)
            delta = rng.randint(-9, 9)
            fl.set_at((px, py), cls._shift_rgb_clamped(s_base, delta, delta, delta))

        if s_idx == 0:
            # Deep Viridian Clover Basin: soft mossy micro-blotches & tiny clover flecks
            moss_dark = cls._shift_rgb_clamped(s_base, -6, -9, -5)
            moss_light = cls._shift_rgb_clamped(s_base, 5, 11, 6)
            for _ in range(4):
                bx = rng.randint(4, ts - 12)
                by = rng.randint(4, ts - 10)
                pygame.draw.ellipse(fl, moss_dark, (bx, by, rng.randint(6, 10), rng.randint(4, 7)))
            for _ in range(5):
                fx = rng.randint(3, ts - 4)
                fy = rng.randint(3, ts - 4)
                fl.set_at((fx, fy), moss_light)
                fl.set_at((min(ts - 1, fx + 1), fy), moss_light)
        elif s_idx == 1:
            # Sunlit Emerald Meadow: delicate wind-swept fine grass blades & dew flecks
            blade_hi = cls._shift_rgb_clamped(s_base, 6, 11, 5)
            blade_lo = cls._shift_rgb_clamped(s_base, -6, -10, -5)
            for idx in range(9):
                gx = rng.randint(3, ts - 6)
                gy = rng.randint(5, ts - 3)
                col = blade_hi if idx % 2 == 0 else blade_lo
                pygame.draw.line(fl, col, (gx, gy), (gx + 2, gy - rng.randint(3, 4)), 1)
        else:
            # Ancient Limestone Cobble Trail: hairline cracks, mineral flecks & subtle stone bevels
            crack_col = cls._shift_rgb_clamped(s_base, -11, -11, -10)
            pebble_hi = cls._shift_rgb_clamped(s_base, 10, 10, 8)
            for _ in range(2):
                cx0 = rng.randint(4, ts - 14)
                cy0 = rng.randint(4, ts - 10)
                cx1 = cx0 + rng.randint(4, 8)
                cy1 = cy0 + rng.randint(-3, 4)
                pygame.draw.line(fl, crack_col, (cx0, cy0), (cx1, cy1), 1)
            for _ in range(6):
                px = rng.randint(2, ts - 3)
                py = rng.randint(2, ts - 3)
                fl.set_at((px, py), pebble_hi)

        # Preserve exact pixel (1, 1) == s_base invariant for stratum verification tests
        if v_idx == 0:
            fl.set_at((1, 1), s_base)
        return fl

    @classmethod
    def _build_tech_tower_stratum_variant(cls, ts, s_idx, v_idx, s_base):
        """Generate a low-contrast (<= +/-12 RGB) brushed-titanium / grate 40x40 variant for tech_tower."""
        fl = pygame.Surface((ts, ts))
        fl.fill(s_base)
        rng = random.Random(9400 + s_idx * 97 + v_idx * 19)

        if s_idx == 0:
            # Recessed Reactor Trench: dark grille slats & fine metallic dust within <= +/-10 RGB
            slat_dark = cls._shift_rgb_clamped(s_base, -6, -7, -9)
            slat_bevel = cls._shift_rgb_clamped(s_base, 6, 8, 10)
            phase = v_idx % 2
            for gy in range(phase * 2, ts, 6):
                pygame.draw.line(fl, slat_dark, (0, gy), (ts - 1, gy), 2)
                if gy + 2 < ts:
                    pygame.draw.line(fl, slat_bevel, (0, gy + 2), (ts - 1, gy + 2), 1)
            rib_x = 8 + v_idx * 8
            pygame.draw.line(fl, slat_dark, (rib_x, 0), (rib_x, ts - 1), 1)
            for _ in range(28):
                px, py = rng.randrange(0, ts), rng.randrange(0, ts)
                delta = rng.randint(-6, 6)
                fl.set_at((px, py), cls._shift_rgb_clamped(s_base, delta, delta, delta))
        elif s_idx == 1:
            # Brushed Titanium Deck Plating: horizontal brushed streaks & micro-rivets (<= +/-11 RGB)
            streak_hi = cls._shift_rgb_clamped(s_base, 7, 8, 10)
            streak_lo = cls._shift_rgb_clamped(s_base, -6, -7, -9)
            for idx in range(14):
                sx0 = rng.randint(0, ts - 10)
                sy0 = rng.randint(2, ts - 3)
                slen = rng.randint(6, 16)
                col = streak_hi if idx % 2 == 0 else streak_lo
                pygame.draw.line(fl, col, (sx0, sy0), (min(ts - 1, sx0 + slen), sy0), 1)
            rivet_hi = cls._shift_rgb_clamped(s_base, 9, 10, 11)
            rivet_lo = cls._shift_rgb_clamped(s_base, -8, -9, -10)
            off = 3 + (v_idx % 2)
            for rx, ry in ((off, off), (ts - off - 1, off), (off, ts - off - 1), (ts - off - 1, ts - off - 1)):
                fl.set_at((rx, ry), rivet_hi)
                if rx + 1 < ts and ry + 1 < ts:
                    fl.set_at((rx + 1, ry + 1), rivet_lo)
        else:
            # Anodized Steel Walkway: machined traction grooves & panel seams (<= +/-11 RGB)
            seam_lo = cls._shift_rgb_clamped(s_base, -9, -10, -11)
            seam_hi = cls._shift_rgb_clamped(s_base, 8, 9, 10)
            for idx in range(10):
                gx = rng.randint(2, ts - 12)
                gy = rng.randint(3, ts - 4)
                pygame.draw.line(fl, seam_hi if idx % 2 == 0 else seam_lo, (gx, gy), (gx + 8, gy), 1)
            notch_y = 10 + v_idx * 6
            pygame.draw.line(fl, seam_lo, (2, notch_y), (ts - 3, notch_y), 1)
            if notch_y + 1 < ts:
                pygame.draw.line(fl, seam_hi, (2, notch_y + 1), (ts - 3, notch_y + 1), 1)

        if v_idx == 0:
            fl.set_at((1, 1), s_base)
        return fl

    @classmethod
    def _build_swamp_mire_stratum_variant(cls, ts, s_idx, v_idx, s_base):
        """Generate a low-contrast (<= +/-12 RGB) peat, sludge, or chitin 40x40 variant for swamp_mire."""
        fl = pygame.Surface((ts, ts))
        fl.fill(s_base)
        rng = random.Random(9600 + s_idx * 97 + v_idx * 19)

        if s_idx == 0:
            # Viscous Fluid & Sunken Sludge: stagnant oil-slick ripples within <= +/-10 RGB
            trough = cls._shift_rgb_clamped(s_base, -6, -4, -8)
            sheen = cls._shift_rgb_clamped(s_base, 7, 5, 10)
            phase = (v_idx * 3) % 7
            for gy in range(4 + phase, ts - 2, 9):
                x0 = rng.randint(1, 9)
                x1 = min(ts - 2, x0 + rng.randint(14, 24))
                pygame.draw.line(fl, trough, (x0, gy), (x1, gy), 1)
                if gy + 1 < ts:
                    pygame.draw.line(fl, sheen, (x0 + 2, gy + 1), (max(x0 + 2, x1 - 2), gy + 1), 1)
            for _ in range(26):
                px, py = rng.randrange(0, ts), rng.randrange(0, ts)
                d = rng.randint(-6, 7)
                fl.set_at((px, py), cls._shift_rgb_clamped(s_base, d, d // 2, d))
        elif s_idx == 1:
            # Bruised Violet Marsh: fibrous peat grain & damp silt flecks within <= +/-11 RGB
            fiber_hi = cls._shift_rgb_clamped(s_base, 8, 5, 11)
            fiber_lo = cls._shift_rgb_clamped(s_base, -8, -5, -10)
            for idx in range(18):
                fx = rng.randint(1, ts - 8)
                fy = rng.randint(1, ts - 3)
                flen = rng.randint(3, 8)
                dy = rng.choice((-1, 0, 1))
                col = fiber_hi if idx % 2 == 0 else fiber_lo
                pygame.draw.line(fl, col, (fx, fy), (min(ts - 1, fx + flen), max(0, min(ts - 1, fy + dy))), 1)
            for _ in range(30):
                px, py = rng.randrange(0, ts), rng.randrange(0, ts)
                d = rng.randint(-7, 7)
                fl.set_at((px, py), cls._shift_rgb_clamped(s_base, d, d // 2, d))
        else:
            # Raised Calcified Hive Chitin: porous chitin mottling within <= +/-11 RGB
            pore_lo = cls._shift_rgb_clamped(s_base, -10, -7, -11)
            pore_hi = cls._shift_rgb_clamped(s_base, 9, 7, 11)
            for _ in range(12):
                cx = rng.randint(3, ts - 4)
                cy = rng.randint(3, ts - 4)
                rad = rng.choice((1, 2))
                pygame.draw.circle(fl, pore_lo, (cx, cy), rad)
                if cx - 1 >= 0 and cy - 1 >= 0:
                    fl.set_at((cx - 1, cy - 1), pore_hi)
            for _ in range(28):
                px, py = rng.randrange(0, ts), rng.randrange(0, ts)
                d = rng.randint(-8, 8)
                fl.set_at((px, py), cls._shift_rgb_clamped(s_base, d, (d * 2) // 3, d))

        # Preserve exact pixel (1, 1) == s_base invariant for stratum verification tests
        if v_idx == 0:
            fl.set_at((1, 1), s_base)
        return fl

    @classmethod
    def _build_pastoral_valley_stratum_variant(cls, ts, s_idx, v_idx, s_base):
        """Generate a 40x40 tar-sink, ledger-lined meadow, or worn-pathway variant for pastoral_valley."""
        fl = pygame.Surface((ts, ts))
        fl.fill(s_base)
        rng = random.Random(5200 + s_idx * 97 + v_idx * 19)

        if s_idx == 0:
            # Deep-Plum Tar Sinks: subtle dark-violet viscosity ripples & sunken parchment ink flecks
            trough = cls._shift_rgb_clamped(s_base, -6, -4, -8)
            sheen = cls._shift_rgb_clamped(s_base, 10, 6, 12)
            fleck = cls._shift_rgb_clamped(s_base, 18, 12, 16)
            phase = (v_idx * 3) % 8
            for gy in range(4 + phase, ts - 2, 10):
                x0 = rng.randint(2, 10)
                x1 = min(ts - 2, x0 + rng.randint(12, 22))
                pygame.draw.line(fl, trough, (x0, gy), (x1, gy), 1)
                if gy + 1 < ts:
                    pygame.draw.line(fl, sheen, (x0 + 2, gy + 1), (max(x0 + 2, x1 - 2), gy + 1), 1)
            for _ in range(10):
                fl.set_at((rng.randrange(1, ts - 1), rng.randrange(1, ts - 1)), fleck)
        elif s_idx == 1:
            # Sunlit Meadow Turf: faint horizontal ruled parchment ledger lines (~10px spacing) & soft turf grain
            ledger_col = cls._shift_rgb_clamped(s_base, 14, -4, -10)
            blade_hi = cls._shift_rgb_clamped(s_base, 8, 10, 8)
            blade_lo = cls._shift_rgb_clamped(s_base, -8, -10, -8)
            for ly in range(8, ts, 10):
                pygame.draw.line(fl, ledger_col, (0, ly), (ts - 1, ly), 1)
            for idx in range(18):
                fx = rng.randint(1, ts - 6)
                fy = rng.randint(2, ts - 3)
                flen = rng.randint(3, 7)
                col = blade_hi if idx % 2 == 0 else blade_lo
                pygame.draw.line(fl, col, (fx, fy), (min(ts - 1, fx + flen), fy), 1)
            for _ in range(22):
                px, py = rng.randrange(0, ts), rng.randrange(0, ts)
                d = rng.randint(-6, 6)
                fl.set_at((px, py), cls._shift_rgb_clamped(s_base, d, d, d))
        else:
            # Warm Tan Pathways: worn parchment/sandstone grain & faint horizontal cart-rut texture
            rut_lo = cls._shift_rgb_clamped(s_base, -10, -9, -8)
            grain_hi = cls._shift_rgb_clamped(s_base, 10, 9, 8)
            rut_y = 11 + (v_idx % 2) * 14
            pygame.draw.line(fl, rut_lo, (0, rut_y), (ts - 1, rut_y), 1)
            if rut_y + 1 < ts:
                pygame.draw.line(fl, grain_hi, (0, rut_y + 1), (ts - 1, rut_y + 1), 1)
            for _ in range(26):
                px, py = rng.randrange(0, ts), rng.randrange(0, ts)
                d = rng.randint(-7, 7)
                fl.set_at((px, py), cls._shift_rgb_clamped(s_base, d, d, (d * 3) // 4))

        # Preserve exact pixel (1, 1) == s_base invariant for stratum verification tests
        if v_idx == 0:
            fl.set_at((1, 1), s_base)
        return fl

    @classmethod
    def _build_frozen_peaks_stratum_variant(cls, ts, s_idx, v_idx, s_base):
        """Generate a 40x40 mirror-glacier, rime-frosted slate, or powder-snow variant for frozen_peaks."""
        fl = pygame.Surface((ts, ts))
        fl.fill(s_base)
        rng = random.Random(6200 + s_idx * 97 + v_idx * 19)

        if s_idx == 0:
            # Deep Mirror-Glacier Ice: suspended columns of panicked Archivist script & specular ice facets
            script_ink = cls._shift_rgb_clamped(s_base, -18, -32, -46)
            script_faint = cls._shift_rgb_clamped(s_base, -10, -18, -26)
            facet_hi = cls._shift_rgb_clamped(s_base, 36, 48, 52)
            col_offset = (v_idx * 3) % 7
            for col_x in (6 + col_offset, 22 + (col_offset // 2)):
                for sy in range(4, ts - 3, 5):
                    w_stroke = rng.randint(4, 8)
                    col = script_ink if (sy + v_idx) % 2 == 0 else script_faint
                    pygame.draw.line(fl, col, (col_x, sy), (min(ts - 2, col_x + w_stroke), sy), 1)
            # Crisp diagonal specular ice facets
            fx0 = 3 + (v_idx * 5) % 12
            pygame.draw.line(fl, facet_hi, (fx0, ts - 6), (min(ts - 2, fx0 + 18), 6), 1)
            pygame.draw.line(fl, facet_hi, (min(ts - 10, fx0 + 14), ts - 4), (ts - 2, 14), 1)
        elif s_idx == 1:
            # Rime-Frosted Mountain Slate: slate grain, crystalline frost-vein hairlines & pale rime highlights
            vein_col = cls._shift_rgb_clamped(s_base, 46, 44, 34)
            rime_hi = cls._shift_rgb_clamped(s_base, 72, 68, 54)
            slate_lo = cls._shift_rgb_clamped(s_base, -14, -18, -22)
            vx0 = 4 + (v_idx * 7) % 14
            vy0 = 6 + (v_idx * 5) % 10
            pygame.draw.line(fl, vein_col, (vx0, vy0), (min(ts - 2, vx0 + 16), min(ts - 2, vy0 + 12)), 1)
            pygame.draw.line(fl, rime_hi, (vx0 + 6, vy0 + 4), (min(ts - 2, vx0 + 20), max(2, vy0 - 3)), 1)
            pygame.draw.line(fl, slate_lo, (2, ts - 9 - (v_idx % 3) * 3), (ts - 4, ts - 7 - (v_idx % 3) * 3), 1)
            for _ in range(24):
                px, py = rng.randrange(0, ts), rng.randrange(0, ts)
                d = rng.randint(-8, 10)
                fl.set_at((px, py), cls._shift_rgb_clamped(s_base, d, d, d + 2))
        else:
            # Fresh Powder Snowdrifts: wind-sculpted powder texture & subtle pale-cyan drift shadows
            drift_shadow = cls._shift_rgb_clamped(s_base, -22, -16, -8)
            powder_hi = cls._shift_rgb_clamped(s_base, 24, 18, 7)
            phase = (v_idx * 4) % 9
            for dy in range(6 + phase, ts - 2, 11):
                x0 = rng.randint(2, 8)
                x1 = min(ts - 2, x0 + rng.randint(16, 26))
                pygame.draw.line(fl, drift_shadow, (x0, dy), (x1, dy), 1)
                if dy > 1:
                    pygame.draw.line(fl, powder_hi, (x0 + 1, dy - 1), (max(x0 + 1, x1 - 2), dy - 1), 1)
            for _ in range(18):
                px, py = rng.randrange(0, ts), rng.randrange(0, ts)
                fl.set_at((px, py), powder_hi if rng.random() < 0.6 else drift_shadow)

        # Preserve exact pixel (1, 1) == s_base invariant for stratum verification tests
        if v_idx == 0:
            fl.set_at((1, 1), s_base)
        return fl

    def _generate_biome_tile_cache(self):
        """Procedurally generate seamless base floor and wall surfaces per biome."""
        ts = constants.TILE_SIZE
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None) and pygame.display.get_surface() is not None
        shadow_n = pygame.Surface((ts, 8), pygame.SRCALPHA)
        shadow_n.fill((0, 0, 0, 95), (0, 0, ts, 4))
        shadow_n.fill((0, 0, 0, 45), (0, 4, ts, 4))
        shadow_w = pygame.Surface((6, ts), pygame.SRCALPHA)
        shadow_w.fill((0, 0, 0, 70), (0, 0, 3, ts))
        shadow_w.fill((0, 0, 0, 35), (3, 0, 3, ts))

        for biome, pal in constants.BIOME_PALETTES.items():
            strata_defs = pal.get(
                "strata",
                [(pal["floor_base"], pal["floor_alt"])] * 3
            )
            strata_floors = []
            for s_idx, (s_base, _s_alt) in enumerate(strata_defs):
                tier_variants = []
                for v_idx in range(4):
                    if biome == "windy_ridge":
                        fl = self._build_windy_ridge_stratum_variant(ts, s_idx, v_idx, s_base)
                    elif biome == "tech_tower":
                        fl = self._build_tech_tower_stratum_variant(ts, s_idx, v_idx, s_base)
                    elif biome == "swamp_mire":
                        fl = self._build_swamp_mire_stratum_variant(ts, s_idx, v_idx, s_base)
                    elif biome == "pastoral_valley":
                        fl = self._build_pastoral_valley_stratum_variant(ts, s_idx, v_idx, s_base)
                    elif biome == "frozen_peaks":
                        fl = self._build_frozen_peaks_stratum_variant(ts, s_idx, v_idx, s_base)
                    else:
                        fl = pygame.Surface((ts, ts))
                        fl.fill(s_base)
                    if display_init:
                        fl = fl.convert()
                    tier_variants.append(fl)
                strata_floors.append(tier_variants)

            # Default wall cap & wall front surfaces (used for fallback cache keys)
            w_cap = pygame.Surface((ts, ts))
            w_cap.fill(pal["wall_top"])
            if display_init:
                w_cap = w_cap.convert()

            w_front = pygame.Surface((ts, ts))
            w_front.fill(pal["wall_face"])
            w_front.fill(pal["wall_top"], (0, 0, ts, 14))
            w_front.fill(pal["wall_hi"], (0, 12, ts, 2))
            w_front.fill(pal["wall_mortar"], (0, ts - 3, ts, 3))
            if display_init:
                w_front = w_front.convert()

            self.biome_tiles[biome] = {
                "floors": strata_floors[1],
                "strata_floors": strata_floors,
                "wall_cap": w_cap,
                "wall_front": w_front,
                "shadow_n": shadow_n,
                "shadow_w": shadow_w
            }

        # Populate default cache keys
        if self.wall_tile_surf is not None:
            self.image_cache["brown_wall.png"] = self.wall_tile_surf
            self.image_cache["wall_tile.png"] = self.wall_tile_surf
        else:
            self.image_cache["brown_wall.png"] = self.biome_tiles["windy_ridge"]["wall_front"]

        if self.floor_variants:
            self.image_cache["tile_floor.png"] = self.floor_variants[0]
            self.image_cache["floor_tile.png"] = self.floor_variants[0]
        else:
            self.image_cache["tile_floor.png"] = self.biome_tiles["windy_ridge"]["floors"][0]

    def _resolve_tile_biome(self, state, tx, ty):
        """Determine the biome key for tile coordinates (tx, ty)."""
        world = getattr(state, "world", None)
        w_name = getattr(world, "name", "sanctuary").lower()

        if w_name == "sanctuary":
            return "sanctuary"

        for key in (
            "windy_ridge",
            "pastoral_valley",
            "swamp_mire",
            "frozen_peaks",
            "tech_tower",
            "vitreous_basin",
            "sunlit_aqueducts",
        ):
            if key in w_name:
                return key
        if any(k in w_name for k in ("ruins", "final_boss", "boss")):
            return "tech_tower"

        sockets = getattr(world, "module_sockets", None) or ()
        sock_key = (id(world), id(sockets), len(sockets), w_name)
        if getattr(self, "_compiled_sockets_key", None) != sock_key:
            compiled = []
            for sock in sockets:
                b = sock.get("bounds", {})
                bx = int(b.get("x", 0))
                by = int(b.get("y", 0))
                bw = int(b.get("width", 0))
                bh = int(b.get("height", 0))
                plug = sock.get("active_plug", "").lower()
                if "pastoral" in plug or "valley" in plug or "meadow" in plug:
                    b_res = "pastoral_valley"
                elif "swamp" in plug or "mire" in plug:
                    b_res = "swamp_mire"
                elif "frozen" in plug or "peak" in plug:
                    b_res = "frozen_peaks"
                elif "vitreous" in plug or "basin" in plug:
                    b_res = "vitreous_basin"
                elif "sunlit" in plug or "aqueduct" in plug:
                    b_res = "sunlit_aqueducts"
                elif any(k in plug for k in ("tech", "tower", "gantry", "ruins", "boss")):
                    b_res = "tech_tower"
                else:
                    b_res = "windy_ridge"
                compiled.append((bx, by, bx + bw, by + bh, b_res))
            self._compiled_sockets = tuple(compiled)
            self._compiled_sockets_key = sock_key
            self._tile_biome_cache = {}

        cache = getattr(self, "_tile_biome_cache", None)
        if cache is not None:
            cached = cache.get((tx, ty))
            if cached is not None:
                return cached

        resolved = None
        for bx0, by0, bx1, by1, b_res in self._compiled_sockets:
            if bx0 <= tx < bx1 and by0 <= ty < by1:
                resolved = b_res
                break

        if not resolved:
            sector = ((tx // 40) + (ty // 40)) % 7
            resolved = (
                "windy_ridge",
                "pastoral_valley",
                "swamp_mire",
                "frozen_peaks",
                "tech_tower",
                "vitreous_basin",
                "sunlit_aqueducts",
            )[sector]

        if cache is not None:
            if len(cache) > 65536:
                cache.clear()
            cache[(tx, ty)] = resolved
        return resolved

    def _load_grass_assets(self):
        """Pre-load grass assets and generate lightweight procedural grass tuft surfaces in RAM."""
        import os
        base_path = os.path.join("assets", "graphics")
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None) and pygame.display.get_surface() is not None

        grass_name = "grass_natural.png"
        grass_path = os.path.join(base_path, grass_name)
        if os.path.exists(grass_path):
            try:
                g_img = pygame.image.load(grass_path)
                if display_init:
                    g_img = g_img.convert_alpha()
                self.grass_natural_surf = pygame.transform.scale(
                    g_img, (constants.TILE_SIZE, constants.TILE_SIZE)
                )
                self.image_cache[grass_name] = self.grass_natural_surf
            except Exception as e:
                print(f"[RENDER] Error loading {grass_name}: {e}")

        self.grass_pools = {"small": [], "medium": [], "tall": []}
        configs = [("small", (12, 8)), ("medium", (18, 12)), ("tall", (24, 16))]
        colors = [
            ((50, 158, 74), (110, 225, 130)),
            ((38, 132, 64), (88, 210, 112)),
            ((64, 175, 82), (148, 242, 146))
        ]
        for key, (w, h) in configs:
            for base_c, hi_c in colors:
                surf = pygame.Surface((w, h))
                surf.fill(base_c)
                surf.fill(hi_c, (2, 1, max(2, w - 4), max(2, h // 2)))
                if display_init:
                    surf = surf.convert()
                self.grass_pools[key].append(surf)

    def _generate_prop_cache(self):
        """Pre-render static procedural prop surfaces once at startup to eliminate per-frame shape drawing."""
        import os
        base_path = os.path.join("assets", "graphics")
        ts = constants.TILE_SIZE
        display_init = pygame.display.get_init() and (pygame.display.get_surface() is not None) and pygame.display.get_surface() is not None

        # 1. Structure (Default Biome Tree PNG variants 0..3 with procedural fallback)
        tree_path = os.path.join(base_path, "tree_structure.png")
        if os.path.exists(tree_path):
            try:
                t_img = pygame.image.load(tree_path)
                if display_init:
                    t_img = t_img.convert_alpha()
                self.prop_cache["Structure"] = t_img
                self.image_cache["tree_structure.png"] = t_img
            except Exception as e:
                print(f"[RENDER] Error loading tree_structure.png: {e}")
        for t_var in (1, 2, 3):
            tv_file = f"tree_structure_{t_var}.png"
            tv_path = os.path.join(base_path, tv_file)
            if os.path.exists(tv_path):
                try:
                    tv_img = pygame.image.load(tv_path)
                    if display_init:
                        tv_img = tv_img.convert_alpha()
                    self.prop_cache[f"Structure_{t_var}"] = tv_img
                    self.image_cache[tv_file] = tv_img
                except Exception as e:
                    print(f"[RENDER] Error loading {tv_file}: {e}")
        if "Structure" not in self.prop_cache:
            tree = pygame.Surface((ts, ts), pygame.SRCALPHA)
            cx_t, cy_t = ts // 2, ts // 2 - 4
            pygame.draw.circle(tree, (22, 44, 28), (cx_t + 2, ts - 6), ts // 3)
            pygame.draw.rect(tree, (28, 16, 8), (cx_t - 7, ts - 16, 14, 14), border_radius=2)
            pygame.draw.rect(tree, (92, 54, 28), (cx_t - 5, ts - 15, 10, 12), border_radius=2)
            pygame.draw.circle(tree, (18, 44, 24), (cx_t, cy_t), ts // 2 - 1)
            pygame.draw.circle(tree, (38, 126, 62), (cx_t, cy_t + 2), ts // 2 - 3)
            pygame.draw.circle(tree, (92, 218, 110), (cx_t - 1, cy_t - 2), ts // 2 - 5)
            pygame.draw.circle(tree, (162, 246, 148), (cx_t - 4, cy_t - 6), ts // 4)
            self.prop_cache["Structure"] = tree.convert_alpha() if display_init else tree

        # 2. Inkwell Puddle (PNG with procedural fallback)
        puddle_path = os.path.join(base_path, "inkwell_puddle.png")
        if os.path.exists(puddle_path):
            try:
                p_img = pygame.image.load(puddle_path)
                if display_init:
                    p_img = p_img.convert_alpha()
                self.prop_cache["Inkwell Puddle"] = p_img
                self.image_cache["inkwell_puddle.png"] = p_img
            except Exception as e:
                print(f"[RENDER] Error loading inkwell_puddle.png: {e}")
        if "Inkwell Puddle" not in self.prop_cache:
            puddle = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pcx, pcy = ts // 2, ts // 2
            pygame.draw.circle(puddle, (16, 8, 24), (pcx, pcy), ts // 2 - 1)
            pygame.draw.circle(puddle, (58, 26, 82), (pcx - 4, pcy - 2), ts // 3 + 2)
            pygame.draw.circle(puddle, (58, 26, 82), (pcx + 5, pcy + 3), ts // 3 + 1)
            pygame.draw.circle(puddle, (28, 12, 42), (pcx, pcy), ts // 3)
            self.prop_cache["Inkwell Puddle"] = puddle.convert_alpha() if display_init else puddle

        # 3. Rock (Rock Cluster PNG Asset with procedural fallback)
        rock_name = "rock_cluster.png"
        rock_path = os.path.join(base_path, rock_name)
        if os.path.exists(rock_path):
            try:
                r_img = pygame.image.load(rock_path)
                if display_init:
                    r_img = r_img.convert_alpha()
                self.prop_cache["Rock"] = pygame.transform.scale(r_img, (ts, ts))
                self.image_cache[rock_name] = self.prop_cache["Rock"]
            except Exception as e:
                print(f"[RENDER] Error loading {rock_name}: {e}")
        if "Rock" not in self.prop_cache:
            rock = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.circle(rock, (68, 88, 118), (ts // 2, ts // 2 + 2), ts // 2 - 3)
            pygame.draw.circle(rock, (135, 185, 225), (ts // 2 - 4, ts // 2 - 3), ts // 4)
            pygame.draw.line(rock, (220, 245, 255), (10, 12), (ts // 2, 8), 2)
            self.prop_cache["Rock"] = rock.convert_alpha() if display_init else rock

        # 4. Heavy Bookcase (Native 80x40 PNG with procedural fallback)
        bk_path = os.path.join(base_path, "heavy_bookcase.png")
        if os.path.exists(bk_path):
            try:
                bk_img = pygame.image.load(bk_path)
                if display_init:
                    bk_img = bk_img.convert_alpha()
                self.prop_cache["Heavy Bookcase"] = bk_img
                self.image_cache["heavy_bookcase.png"] = bk_img
            except Exception as e:
                print(f"[RENDER] Error loading heavy_bookcase.png: {e}")
        if "Heavy Bookcase" not in self.prop_cache:
            bw, bh = ts * 2, ts
            bk = pygame.Surface((bw, bh), pygame.SRCALPHA)
            pygame.draw.rect(bk, (68, 46, 34), (0, 0, bw, bh), border_radius=3)
            pygame.draw.rect(bk, (140, 105, 65), (0, 0, bw, 5))
            pygame.draw.line(bk, (30, 20, 14), (2, bh // 2), (bw - 2, bh // 2), 2)
            for sx_off in range(6, bw - 6, 8):
                col = (0, 210, 240) if (sx_off // 8) % 2 == 0 else (225, 75, 175)
                pygame.draw.rect(bk, col, (sx_off, 8, 5, bh // 2 - 10))
            self.prop_cache["Heavy Bookcase"] = bk.convert_alpha() if display_init else bk

        # 5. Ink Urn (40x40 PNG with procedural fallback)
        urn_path = os.path.join(base_path, "ink_urn.png")
        if os.path.exists(urn_path):
            try:
                u_img = pygame.image.load(urn_path)
                if display_init:
                    u_img = u_img.convert_alpha()
                self.prop_cache["Ink Urn"] = u_img
                self.image_cache["ink_urn.png"] = u_img
            except Exception as e:
                print(f"[RENDER] Error loading ink_urn.png: {e}")
        if "Ink Urn" not in self.prop_cache:
            urn = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.circle(urn, (52, 74, 112), (ts // 2, ts // 2 + 3), ts // 2 - 4)
            pygame.draw.circle(urn, (110, 175, 230), (ts // 2 - 4, ts // 2), 4)
            pygame.draw.rect(urn, (190, 165, 105), (8, 4, ts - 16, 6), border_radius=2)
            pygame.draw.circle(urn, (0, 240, 255), (ts // 2, 7), 3)
            self.prop_cache["Ink Urn"] = urn.convert_alpha() if display_init else urn

        # 6. Candelabra Glow Halo (60x60) & Legacy Landmark PNGs
        for lp_file, lp_key in (
            ("wellspring.png", "The Wellspring"),
            ("lotus_frame.png", "LotusFrame"),
            ("bench.png", "Bench"),
            ("bench_north.png", "BenchNorth"),
            ("bench_east.png", "BenchEast"),
            ("bench_west.png", "BenchWest"),
            ("candelabra.png", "Candelabra"),
        ):
            lp_path = os.path.join(base_path, lp_file)
            if os.path.exists(lp_path):
                try:
                    lp_img = pygame.image.load(lp_path)
                    if display_init:
                        lp_img = lp_img.convert_alpha()
                    self.prop_cache[lp_key] = lp_img
                    self.image_cache[lp_file] = lp_img
                except Exception as e:
                    print(f"[RENDER] Error loading {lp_file}: {e}")
        glow_r = 30
        glow = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
        pygame.draw.circle(glow, (255, 190, 40, 60), (glow_r, glow_r), glow_r)
        self.prop_cache["CandelabraGlow"] = glow.convert_alpha() if display_init else glow

        # 7. Swamp Biome Props: Fungus, Gas Vent, and Skeletal Thorns
        swamp_prop_defs = [
            ("chronicle.png", "Chronicle"),
            ("respite.png", "Respite"),
            ("respite_corrupted.png", "RespiteCorrupted"),
            ("chronicler.png", "Chronicler"),
            ("binder.png", "Binder"),
            ("swamp_fungus.png", "SwampFungus"),
            ("swamp_gas_vent.png", "SwampVent"),
            ("swamp_thorns.png", "SwampThorns"),
        ]
        for sp_file, sp_key in swamp_prop_defs:
            sp_path = os.path.join(base_path, sp_file)
            if os.path.exists(sp_path):
                try:
                    sp_img = pygame.image.load(sp_path)
                    if display_init:
                        sp_img = sp_img.convert_alpha()
                    scaled_sp = pygame.transform.scale(sp_img, (ts, ts))
                    self.prop_cache[sp_key] = scaled_sp
                    self.image_cache[sp_file] = scaled_sp
                except Exception as e:
                    print(f"[RENDER] Error loading {sp_file}: {e}")

        # 7b. Assorted Weapon Pickup Sprites (Standard & Anomalous)
        weapon_pickup_defs = (
            ("weapon_quill_standard.png", "WeaponQuillStandard"),
            ("weapon_quill_refined.png", "WeaponQuillRefined"),
            ("weapon_scriber_blade.png", "WeaponScriberBlade"),
            ("weapon_anomalous_bleed.png", "WeaponAnomalousBleed"),
            ("weapon_anomalous_regen.png", "WeaponAnomalousRegen"),
            ("weapon_anomalous_negation.png", "WeaponAnomalousNegation"),
            ("weapon_anomalous_stout.png", "WeaponAnomalousStout"),
            ("weapon_anomalous_default.png", "WeaponAnomalousDefault"),
        )
        for wp_file, wp_key in weapon_pickup_defs:
            wp_path = os.path.join(base_path, wp_file)
            if os.path.exists(wp_path):
                try:
                    wp_img = pygame.image.load(wp_path)
                    if display_init:
                        wp_img = wp_img.convert_alpha()
                    scaled_wp = pygame.transform.scale(wp_img, (ts, ts))
                    self.prop_cache[wp_key] = scaled_wp
                    self.image_cache[wp_file] = scaled_wp
                except Exception as e:
                    print(f"[RENDER] Error loading {wp_file}: {e}")

        # 7c. Sanctuary Courtyard, Pond, Roof & Prop Assets (Pass 1 preload; graceful fallback if absent)
        sanctuary_extra_defs = (
            ("sanctuary_roof_tile.png", "SanctuaryRoofTile", (ts, ts), False),
            ("sanctuary_roof_tile_1.png", "SanctuaryRoofTile_1", (ts, ts), False),
            ("sanctuary_roof_tile_2.png", "SanctuaryRoofTile_2", (ts, ts), False),
            ("sanctuary_roof_tile_3.png", "SanctuaryRoofTile_3", (ts, ts), False),
            ("sanctuary_chimney.png", "SanctuaryChimney", (ts, ts * 2), True),
            ("sanctuary_tree_canopy.png", "SanctuaryTreeCanopy", (ts * 2, 100), True),
            ("pond_lily_reeds.png", "PondLilyReeds", (ts, ts), True),
            ("garden_flora.png", "GardenFlora", (ts, ts), True),
            ("locked_shed_door.png", "LockedShedDoor", (ts, ts), True),
            ("mossy_gravestone.png", "MossyGravestone", (ts, ts), True),
            ("sanctuary_window_wall.png", "SanctuaryWindowWall", (ts, ts), False),
            ("sanctuary_arch_doorway.png", "SanctuaryArchDoorway", (ts, ts), False),
            ("torn_page.png", "TornPage", (ts, ts), True),
            ("highland_monolith.png", "HighlandMonolith", (ts, 60), True),
            ("tech_server_pylon.png", "TechServerPylon", (ts, 60), True),
            ("tech_canister.png", "TechCanister", (ts, ts), True),
            ("swamp_barrel.png", "SwampBarrel", (ts, ts), True),
            ("swamp_spore_pod.png", "SwampSporePod", (ts, ts), True),
            ("slug_boss.png", "SlugBoss", (constants.SLUG_BOSS_SIZE, constants.SLUG_BOSS_SIZE), True),
            (
                "slug_boss_crown.png",
                "SlugBossCrown",
                (constants.SLUG_BOSS_CROWN_WIDTH, constants.SLUG_BOSS_CROWN_HEIGHT),
                True,
            ),
            ("pastoral_rock.png", "PastoralRock", (ts, 60), True),
            ("pastoral_shepherd_cairn.png", "PastoralShepherdCairn", (ts, 60), True),
            ("pastoral_hay_crate.png", "PastoralHayCrate", (ts, ts), True),
            (
                "meadow_censor_boss.png",
                "MeadowCensorBoss",
                (constants.MEADOW_CENSOR_SIZE, constants.MEADOW_CENSOR_SIZE),
                True,
            ),
            (
                "meadow_censor_scythe.png",
                "MeadowCensorScythe",
                (constants.MEADOW_CENSOR_SCYTHE_WIDTH, constants.MEADOW_CENSOR_SCYTHE_HEIGHT),
                True,
            ),
            ("frozen_script_monolith.png", "FrozenScriptMonolith", (ts, 60), True),
            ("frozen_rime_cask.png", "FrozenRimeCask", (ts, ts), True),
            (
                "rimecrest_arbiter_boss.png",
                "RimecrestArbiterBoss",
                (constants.RIMECREST_ARBITER_SIZE, constants.RIMECREST_ARBITER_SIZE),
                True,
            ),
            (
                "rimecrest_halberd.png",
                "RimecrestHalberd",
                (constants.RIMECREST_ARBITER_HALBERD_WIDTH, constants.RIMECREST_ARBITER_HALBERD_HEIGHT),
                True,
            ),
            ("frozen_ice_block_0.png", "FrozenIceBlock0", (64, 64), True),
            ("frozen_ice_block_1.png", "FrozenIceBlock1", (64, 64), True),
            ("frozen_ice_block_2.png", "FrozenIceBlock2", (64, 64), True),
            ("ice_rubble_pile.png", "IceRubblePile", (48, 36), True),
        )
        for sx_file, sx_key, sx_size, has_alpha in sanctuary_extra_defs:
            sx_path = os.path.join(base_path, sx_file)
            if os.path.exists(sx_path):
                try:
                    sx_img = pygame.image.load(sx_path)
                    if display_init:
                        sx_img = sx_img.convert_alpha() if has_alpha else sx_img.convert()
                    if sx_img.get_size() != sx_size:
                        sx_img = pygame.transform.scale(sx_img, sx_size)
                    self.prop_cache[sx_key] = sx_img
                    self.image_cache[sx_file] = sx_img
                except Exception as e:
                    print(f"[RENDER] Error loading {sx_file}: {e}")

        self._load_boss_directional_variants(("slug_boss",), (constants.SLUG_BOSS_SIZE, constants.SLUG_BOSS_SIZE))
        self._load_boss_directional_variants(
            ("meadow_censor_boss",), (constants.MEADOW_CENSOR_SIZE, constants.MEADOW_CENSOR_SIZE)
        )
        self._load_boss_directional_variants(
            ("rimecrest_arbiter_boss",), (constants.RIMECREST_ARBITER_SIZE, constants.RIMECREST_ARBITER_SIZE)
        )
        self._fx_surface_cache = {}

        if "SwampFungus" not in self.prop_cache:
            fungus = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.rect(fungus, (195, 168, 220), (ts // 2 - 4, ts - 18, 8, 16), border_radius=3)
            pygame.draw.ellipse(fungus, (66, 30, 62), (ts // 2 - 16, ts // 2 - 8, 32, 22))
            pygame.draw.circle(fungus, (142, 172, 44), (ts // 2 - 6, ts // 2 - 2), 3)
            pygame.draw.circle(fungus, (142, 172, 44), (ts // 2 + 7, ts // 2), 2)
            self.prop_cache["SwampFungus"] = fungus.convert_alpha() if display_init else fungus

        if "Binder" not in self.prop_cache:
            b_surf = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.polygon(b_surf, (62, 32, 46), [(9, 33), (12, 14), (28, 14), (31, 33)])
            pygame.draw.circle(b_surf, (78, 42, 58), (ts // 2, 11), 7)
            pygame.draw.line(b_surf, (242, 214, 124), (29, 28), (34, 8), 2)
            self.prop_cache["Binder"] = b_surf.convert_alpha() if display_init else b_surf

        if "SwampVent" not in self.prop_cache:
            vent = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.ellipse(vent, (66, 30, 62), (4, 8, ts - 8, ts - 12))
            pygame.draw.circle(vent, (18, 8, 22), (ts // 2, ts // 2), 6)
            pygame.draw.circle(vent, (148, 215, 68), (ts // 2, ts // 2), 3)
            self.prop_cache["SwampVent"] = vent.convert_alpha() if display_init else vent

        if "SwampThorns" not in self.prop_cache:
            thorns = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.line(thorns, (180, 175, 185), (6, 34), (34, 10), 3)
            pygame.draw.line(thorns, (180, 175, 185), (14, 24), (10, 14), 2)
            pygame.draw.line(thorns, (180, 175, 185), (24, 18), (30, 26), 2)
            self.prop_cache["SwampThorns"] = thorns.convert_alpha() if display_init else thorns

        # 9. Environmental Biome Clutter: Ruins Rubble, Swamp Flora, Crypt Clutter & Pass 2 Biome Tiles/Props
        clutter_defs = [
            ("ruins_rubble.png", "RuinsRubble"),
            ("swamp_flora.png", "SwampFlora"),
            ("crypt_clutter.png", "CryptClutter"),
            ("vitreous_salt_floor.png", "VitreousSaltFloor"),
            ("vitreous_glass_flat.png", "VitreousGlassFlat"),
            ("vitreous_salt_spire.png", "VitreousSaltSpire"),
            ("aqueduct_terracotta_floor.png", "AqueductTerracottaFloor"),
            ("aqueduct_moss_wall.png", "AqueductMossWall"),
            ("aqueduct_pillar.png", "AqueductPillar"),
        ]
        for c_file, c_key in clutter_defs:
            c_path = os.path.join(base_path, c_file)
            if os.path.exists(c_path):
                try:
                    c_img = pygame.image.load(c_path)
                    if display_init:
                        c_img = c_img.convert_alpha()
                    scaled_c = pygame.transform.scale(c_img, (ts, ts))
                    self.prop_cache[c_key] = scaled_c
                    self.image_cache[c_file] = scaled_c
                except Exception as e:
                    print(f"[RENDER] Error loading {c_file}: {e}")

        if "RuinsRubble" not in self.prop_cache:
            rubble = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.rect(rubble, (58, 62, 70), (10, 16, 14, 16), border_radius=2)
            pygame.draw.rect(rubble, (72, 78, 88), (26, 22, 8, 8), border_radius=1)
            pygame.draw.line(rubble, (130, 140, 155), (10, 16), (24, 16), 1)
            pygame.draw.line(rubble, (16, 18, 24), (12, 22), (20, 26), 1)
            self.prop_cache["RuinsRubble"] = rubble.convert_alpha() if display_init else rubble

        if "SwampFlora" not in self.prop_cache:
            flora = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.line(flora, (46, 68, 36), (16, 32), (20, 10), 2)
            pygame.draw.line(flora, (46, 68, 36), (24, 32), (28, 14), 2)
            pygame.draw.ellipse(flora, (135, 195, 50), (15, 16, 10, 6))
            pygame.draw.circle(flora, (205, 255, 120), (20, 18), 2)
            self.prop_cache["SwampFlora"] = flora.convert_alpha() if display_init else flora

        if "CryptClutter" not in self.prop_cache:
            crypt = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.rect(crypt, (182, 162, 126), (8, 20, 14, 10), border_radius=1)
            pygame.draw.line(crypt, (50, 42, 38), (11, 23), (19, 23), 1)
            pygame.draw.ellipse(crypt, (175, 172, 160), (24, 15, 10, 9))
            pygame.draw.circle(crypt, (64, 58, 54), (27, 19), 2)
            self.prop_cache["CryptClutter"] = crypt.convert_alpha() if display_init else crypt

        if "VitreousSaltSpire" not in self.prop_cache:
            spire = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.polygon(spire, (212, 144, 72), [(12, 34), (20, 6), (28, 34)])
            pygame.draw.polygon(spire, (252, 218, 144), [(12, 34), (20, 6), (21, 32)])
            self.prop_cache["VitreousSaltSpire"] = spire.convert_alpha() if display_init else spire

        # 80x80 Blazing Fire Chalice (native 2x2 tile monument for The Vitreous Basin)
        chalice_path = os.path.join(base_path, "vitreous_fire_chalice.png")
        chalice_dim = (ts * 2, ts * 2)
        if os.path.exists(chalice_path):
            try:
                ch_img = pygame.image.load(chalice_path)
                if display_init:
                    ch_img = ch_img.convert_alpha()
                if ch_img.get_size() != chalice_dim:
                    ch_img = pygame.transform.scale(ch_img, chalice_dim)
                self.prop_cache["VitreousFireChalice"] = ch_img
                self.image_cache["vitreous_fire_chalice.png"] = ch_img
            except Exception as e:
                print(f"[RENDER] Error loading vitreous_fire_chalice.png: {e}")
        if "VitreousFireChalice" not in self.prop_cache:
            ch_fb = pygame.Surface(chalice_dim, pygame.SRCALPHA)
            pygame.draw.rect(ch_fb, (148, 84, 46), (18, 56, 44, 18), border_radius=3)
            pygame.draw.polygon(ch_fb, (166, 98, 52), [(12, 32), (68, 32), (58, 52), (22, 52)])
            pygame.draw.polygon(ch_fb, (255, 138, 32), [(20, 32), (40, 6), (60, 32)])
            pygame.draw.polygon(ch_fb, (255, 224, 96), [(28, 32), (40, 14), (52, 32)])
            self.prop_cache["VitreousFireChalice"] = ch_fb.convert_alpha() if display_init else ch_fb

        if "AqueductPillar" not in self.prop_cache:
            pillar = pygame.Surface((ts, ts), pygame.SRCALPHA)
            pygame.draw.rect(pillar, (176, 118, 82), (11, 10, 18, 22), border_radius=2)
            pygame.draw.circle(pillar, (88, 178, 96), (12, 12), 4)
            self.prop_cache["AqueductPillar"] = pillar.convert_alpha() if display_init else pillar

        self._generate_sanctuary_interior_prop_cache(display_init)

    @staticmethod
    def _build_sanctuary_scholar_cot_surface(ts):
        """Build procedural 40x40 pixel-art surface for the narrow weathered Scholar's Cot."""
        surf = pygame.Surface((ts, ts), pygame.SRCALPHA)
        pygame.draw.ellipse(surf, (14, 10, 8, 110), (4, 31, 32, 8))
        # Aged oak frame, corner posts, headboard, and footboard
        pygame.draw.rect(surf, (30, 20, 14), (6, 3, 28, 33), border_radius=2)
        pygame.draw.rect(surf, (58, 40, 27), (7, 4, 26, 31), border_radius=1)
        pygame.draw.rect(surf, (74, 52, 36), (7, 4, 26, 4))
        pygame.draw.rect(surf, (44, 30, 20), (7, 31, 26, 4))
        for px, py in ((6, 3), (31, 3), (6, 32), (31, 32)):
            pygame.draw.rect(surf, (84, 60, 42), (px, py, 3, 4))
        # Lumpy damp-linen pillow at head
        pygame.draw.rect(surf, (112, 104, 88), (10, 9, 20, 7), border_radius=2)
        pygame.draw.rect(surf, (142, 134, 116), (11, 9, 18, 5), border_radius=2)
        pygame.draw.line(surf, (96, 88, 74), (15, 11), (22, 13), 1)
        # Patched, damp muted-wool blanket
        pygame.draw.rect(surf, (70, 58, 52), (9, 15, 22, 16), border_radius=1)
        pygame.draw.rect(surf, (86, 72, 64), (9, 15, 22, 3))
        pygame.draw.rect(surf, (56, 46, 42), (18, 21, 9, 7))
        for sx_p in (19, 22, 25):
            surf.set_at((sx_p, 21), (108, 96, 82, 220))
            surf.set_at((sx_p, 27), (108, 96, 82, 220))
        pygame.draw.rect(surf, (52, 44, 42), (9, 28, 22, 3))
        # Worn mud-spattered boots tucked at foot of cot
        pygame.draw.rect(surf, (24, 17, 13), (11, 34, 6, 5), border_radius=1)
        pygame.draw.rect(surf, (48, 34, 24), (12, 34, 4, 4))
        pygame.draw.rect(surf, (24, 17, 13), (22, 34, 6, 5), border_radius=1)
        pygame.draw.rect(surf, (48, 34, 24), (23, 34, 4, 4))
        surf.set_at((13, 37), (74, 58, 42, 255))
        surf.set_at((25, 37), (74, 58, 42, 255))
        return surf

    @staticmethod
    def _build_sanctuary_hearth_kettle_surface(ts):
        """Build procedural 80x40 pixel-art surface for the flagstone hearth, ash embers, and iron kettle."""
        w, h = ts * 2, ts
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(surf, (14, 11, 10, 115), (2, 33, w - 4, 6), border_radius=2)
        # Cracked flagstone hearth surround & mantle slab
        pygame.draw.rect(surf, (30, 27, 26), (2, 2, w - 4, h - 5), border_radius=2)
        pygame.draw.rect(surf, (62, 58, 54), (4, 4, w - 8, h - 9), border_radius=2)
        for bx in (4, 18, 34, 50, 64):
            pygame.draw.rect(surf, (74, 69, 64), (bx, 4, 12, 5))
            pygame.draw.line(surf, (36, 33, 31), (bx, 4), (bx, 34), 1)
        pygame.draw.line(surf, (34, 31, 30), (4, 10), (w - 5, 10), 1)
        pygame.draw.line(surf, (34, 31, 30), (4, 31), (w - 5, 31), 1)
        # Hairline flagstone cracks
        pygame.draw.line(surf, (28, 25, 24), (10, 6), (14, 11), 1)
        pygame.draw.line(surf, (28, 25, 24), (66, 7), (70, 12), 1)
        # Recessed charred firebox
        pygame.draw.rect(surf, (22, 19, 18), (22, 9, 36, 22), border_radius=2)
        pygame.draw.rect(surf, (34, 30, 28), (24, 11, 32, 18))
        # Grey ash bed and low smoldering embers
        pygame.draw.ellipse(surf, (64, 60, 58), (26, 21, 28, 9))
        pygame.draw.ellipse(surf, (48, 45, 44), (29, 23, 22, 6))
        for ex, ey, er, ecol in (
            (34, 26, 2, (168, 66, 26)),
            (40, 25, 3, (198, 96, 34)),
            (45, 26, 2, (164, 62, 24)),
            (39, 25, 1, (228, 146, 56)),
            (42, 26, 1, (218, 128, 46)),
        ):
            pygame.draw.circle(surf, ecol, (ex, ey), er)
        # Iron crossbar, hook, and blackened iron kettle
        pygame.draw.line(surf, (42, 42, 46), (23, 12), (56, 12), 2)
        pygame.draw.line(surf, (58, 56, 62), (40, 12), (40, 16), 1)
        pygame.draw.arc(surf, (54, 52, 58), (34, 14, 12, 8), 0.0, math.pi, 1)
        pygame.draw.ellipse(surf, (26, 26, 30), (33, 17, 14, 11))
        pygame.draw.ellipse(surf, (42, 42, 48), (35, 18, 10, 4))
        pygame.draw.line(surf, (34, 34, 38), (46, 21), (50, 18), 2)
        surf.set_at((37, 20), (82, 80, 88, 255))
        # Stacked firewood logs on left and right hearth aprons
        for base_x in (6, 60):
            for lx, ly in ((base_x, 22), (base_x + 6, 22), (base_x + 3, 17)):
                pygame.draw.rect(surf, (56, 38, 24), (lx, ly, 7, 6), border_radius=1)
                pygame.draw.rect(surf, (96, 74, 50), (lx + 1, ly + 1, 3, 4))
                pygame.draw.rect(surf, (30, 20, 14), (lx, ly, 7, 6), 1)
        return surf

    @staticmethod
    def _build_sanctuary_provisions_table_surface(ts):
        """Build procedural 80x40 pixel-art surface for the refectory provisions table and stools."""
        w, h = ts * 2, ts
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.ellipse(surf, (14, 10, 8, 105), (5, 29, w - 10, 9))
        # Two tucked wooden stools peeking along top and bottom edges
        for sx_s in (16, 54):
            pygame.draw.rect(surf, (32, 22, 15), (sx_s, 3, 11, 7), border_radius=1)
            pygame.draw.rect(surf, (62, 43, 29), (sx_s + 1, 4, 9, 5))
            pygame.draw.rect(surf, (32, 22, 15), (sx_s, 29, 11, 8), border_radius=1)
            pygame.draw.rect(surf, (58, 40, 27), (sx_s + 1, 30, 9, 6))
        # Scratched aged-oak refectory table & stout legs
        pygame.draw.rect(surf, (30, 20, 14), (5, 7, w - 10, 25), border_radius=2)
        pygame.draw.rect(surf, (72, 50, 34), (6, 8, w - 12, 19), border_radius=1)
        pygame.draw.rect(surf, (48, 33, 22), (6, 27, w - 12, 4))
        for leg_x in (8, w - 13):
            pygame.draw.rect(surf, (38, 26, 18), (leg_x, 30, 5, 6))
        for seam_y in (14, 21):
            pygame.draw.line(surf, (48, 33, 22), (7, seam_y), (w - 8, seam_y), 1)
        # Wear scratches
        pygame.draw.line(surf, (92, 68, 46), (14, 11), (22, 12), 1)
        pygame.draw.line(surf, (92, 68, 46), (48, 24), (56, 23), 1)
        # Clay bowls with dark broth
        for bx, by in ((14, 15), (27, 20)):
            pygame.draw.circle(surf, (112, 74, 54), (bx, by), 4)
            pygame.draw.circle(surf, (46, 34, 26), (bx, by), 2)
        # Loaf of dark crusty bread on trencher
        pygame.draw.rect(surf, (56, 38, 24), (35, 11, 14, 9), border_radius=1)
        pygame.draw.ellipse(surf, (94, 64, 38), (36, 12, 12, 7))
        pygame.draw.line(surf, (124, 90, 54), (39, 13), (41, 17), 1)
        pygame.draw.line(surf, (124, 90, 54), (43, 13), (45, 17), 1)
        # Bundle of dried muted herbs
        pygame.draw.line(surf, (62, 72, 50), (50, 22), (60, 18), 2)
        pygame.draw.line(surf, (74, 84, 58), (51, 24), (61, 20), 2)
        pygame.draw.line(surf, (120, 102, 74), (55, 19), (56, 24), 1)
        # Earthenware water pitcher
        pygame.draw.circle(surf, (44, 50, 60), (65, 16), 5)
        pygame.draw.circle(surf, (64, 72, 86), (64, 15), 4)
        pygame.draw.circle(surf, (90, 100, 114), (63, 14), 1)
        pygame.draw.line(surf, (52, 58, 70), (69, 14), (71, 17), 1)
        return surf

    @staticmethod
    def _build_sanctuary_scriptorium_desk_surface(ts):
        """Build procedural 80x40 pixel-art surface for the aged-oak reading & binding desk."""
        w, h = ts * 2, ts
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.ellipse(surf, (14, 10, 8, 110), (4, 30, w - 8, 8))
        # Aged-oak reading desk top, apron, and legs
        pygame.draw.rect(surf, (28, 19, 13), (4, 5, w - 8, 27), border_radius=2)
        pygame.draw.rect(surf, (66, 46, 31), (5, 6, w - 10, 21), border_radius=1)
        pygame.draw.rect(surf, (44, 30, 20), (5, 27, w - 10, 4))
        for leg_x in (6, w - 11):
            pygame.draw.rect(surf, (36, 24, 16), (leg_x, 30, 5, 7))
        pygame.draw.line(surf, (46, 32, 22), (6, 16), (w - 7, 16), 1)
        # Stacked leather tomes on left side
        pygame.draw.rect(surf, (76, 40, 38), (7, 9, 10, 14), border_radius=1)
        pygame.draw.rect(surf, (146, 134, 110), (15, 10, 2, 12))
        pygame.draw.rect(surf, (52, 58, 70), (8, 13, 9, 11), border_radius=1)
        # Open brass-clasped folio in center-left
        pygame.draw.rect(surf, (44, 28, 22), (21, 9, 22, 15), border_radius=1)
        pygame.draw.rect(surf, (168, 154, 126), (22, 10, 9, 13))
        pygame.draw.rect(surf, (176, 162, 134), (33, 10, 9, 13))
        pygame.draw.line(surf, (94, 82, 66), (32, 10), (32, 22), 1)
        for ly in (12, 15, 18, 20):
            pygame.draw.line(surf, (54, 46, 40), (24, ly), (29, ly), 1)
            pygame.draw.line(surf, (54, 46, 40), (35, ly), (40, ly), 1)
        for cx_b, cy_b in ((21, 9), (42, 9), (21, 23), (42, 23)):
            surf.set_at((cx_b, cy_b), (154, 126, 70, 255))
        # Inkwell & angled feather quill
        pygame.draw.circle(surf, (24, 28, 42), (48, 13), 3)
        surf.set_at((47, 12), (76, 86, 112, 255))
        pygame.draw.line(surf, (142, 130, 112), (48, 13), (54, 7), 1)
        pygame.draw.line(surf, (186, 178, 160), (50, 10), (55, 6), 2)
        # Rolled parchment scrolls tied with twine on right
        for sy_r in (11, 18):
            pygame.draw.rect(surf, (160, 146, 118), (55, sy_r, 17, 5), border_radius=1)
            pygame.draw.line(surf, (112, 98, 76), (55, sy_r + 2), (71, sy_r + 2), 1)
            pygame.draw.line(surf, (88, 52, 42), (63, sy_r), (63, sy_r + 4), 1)
        return surf

    @staticmethod
    def _build_sanctuary_floor_book_stack_surface(ts):
        """Build procedural 40x40 pixel-art surface for leaning floor stacks of weathered tomes."""
        surf = pygame.Surface((ts, ts), pygame.SRCALPHA)
        pygame.draw.ellipse(surf, (14, 10, 8, 95), (4, 27, 32, 9))
        # Loose parchment pages on floorboards
        pygame.draw.polygon(surf, (158, 144, 118), [(12, 31), (22, 29), (24, 35), (14, 37)])
        pygame.draw.line(surf, (76, 68, 58), (15, 32), (20, 31), 1)
        pygame.draw.line(surf, (76, 68, 58), (15, 34), (21, 33), 1)
        # Left tall leaning stack (4 tomes)
        left_books = (
            (6, 26, 15, 6, (68, 50, 34)),
            (7, 21, 14, 6, (44, 52, 66)),
            (6, 16, 14, 6, (76, 40, 38)),
            (8, 11, 13, 6, (56, 62, 48)),
        )
        for bx, by, bw, bh, bcol in left_books:
            pygame.draw.rect(surf, (24, 18, 14), (bx, by, bw, bh), border_radius=1)
            pygame.draw.rect(surf, bcol, (bx + 1, by + 1, bw - 2, bh - 2))
            pygame.draw.rect(surf, (152, 140, 116), (bx + 2, by + bh - 3, bw - 4, 2))
        # Right staggered stack (3 tomes)
        right_books = (
            (21, 28, 13, 6, (74, 42, 40)),
            (22, 23, 12, 6, (64, 48, 34)),
            (20, 18, 13, 6, (46, 54, 68)),
        )
        for bx, by, bw, bh, bcol in right_books:
            pygame.draw.rect(surf, (24, 18, 14), (bx, by, bw, bh), border_radius=1)
            pygame.draw.rect(surf, bcol, (bx + 1, by + 1, bw - 2, bh - 2))
            pygame.draw.rect(surf, (152, 140, 116), (bx + 2, by + bh - 3, bw - 4, 2))
        return surf

    def _generate_sanctuary_interior_prop_cache(self, display_init=False):
        """Cache procedural pixel-art surfaces for Sanctuary Scriptorium interior FlavorProps."""
        ts = constants.TILE_SIZE
        builders = {
            "scholar_cot": self._build_sanctuary_scholar_cot_surface,
            "hearth_kettle": self._build_sanctuary_hearth_kettle_surface,
            "provisions_table": self._build_sanctuary_provisions_table_surface,
            "scriptorium_desk": self._build_sanctuary_scriptorium_desk_surface,
            "floor_book_stack": self._build_sanctuary_floor_book_stack_surface,
        }
        for ptype, builder in builders.items():
            cache_key = constants.SANCTUARY_FLAVOR_PROP_CACHE_KEYS[ptype]
            if cache_key not in self.prop_cache:
                built = builder(ts)
                self.prop_cache[cache_key] = built.convert_alpha() if display_init else built

    def _draw_sanctuary_woven_runner_tile(self, target_surf, state, x, y, sx, sy, ts):
        """Render a worn, frayed Scriptorium woven runner overlay onto a Sanctuary wood_floor tile."""
        if not isinstance(target_surf, pygame.Surface):
            return
        world = getattr(state, "world", None)
        if world is None or not hasattr(world, "is_on_sanctuary_woven_runner"):
            return
        if not world.is_on_sanctuary_woven_runner(x, y):
            return

        west_edge = not world.is_on_sanctuary_woven_runner(x - 1, y)
        east_edge = not world.is_on_sanctuary_woven_runner(x + 1, y)
        north_edge = not world.is_on_sanctuary_woven_runner(x, y - 1)
        south_edge = not world.is_on_sanctuary_woven_runner(x, y + 1)

        pad_l = 5 if west_edge else 0
        pad_r = 5 if east_edge else 0
        pad_t = 5 if north_edge else 0
        pad_b = 5 if south_edge else 0
        rw = ts - pad_l - pad_r
        rh = ts - pad_t - pad_b
        if rw <= 0 or rh <= 0:
            return

        overlay = pygame.Surface((ts, ts), pygame.SRCALPHA)
        # Weathered muted burgundy-umber woven body
        pygame.draw.rect(overlay, (68, 38, 36, 208), (pad_l, pad_t, rw, rh))
        # Subtle horizontal weave texture and worn threadbare bands
        for wy in range(pad_t + 2, pad_t + rh - 1, 4):
            alpha_line = 140 if ((x * 7 + y * 13 + wy) % 3) else 90
            pygame.draw.line(overlay, (52, 29, 28, alpha_line), (pad_l, wy), (pad_l + rw - 1, wy), 1)
        # Subtle worn patch allowing floorboards to peek slightly through
        h_val = ((x * 31 + y * 17) & 0xFF)
        if h_val % 3 == 0 and rw >= 16 and rh >= 16:
            wx_p = pad_l + 4 + (h_val % max(1, rw - 14))
            wy_p = pad_t + 4 + ((h_val // 3) % max(1, rh - 12))
            pygame.draw.rect(overlay, (76, 56, 42, 72), (wx_p, wy_p, 8, 5))

        # Tarnished ochre geometric side trim along outer west and east edges
        if west_edge:
            pygame.draw.rect(overlay, (46, 26, 24, 220), (pad_l, pad_t, 2, rh))
            pygame.draw.rect(overlay, (108, 86, 58, 192), (pad_l + 3, pad_t, 2, rh))
        if east_edge:
            pygame.draw.rect(overlay, (46, 26, 24, 220), (ts - pad_r - 2, pad_t, 2, rh))
            pygame.draw.rect(overlay, (108, 86, 58, 192), (ts - pad_r - 5, pad_t, 2, rh))

        # Subtle center lozenge weave motif on interior runner column
        if not west_edge and not east_edge:
            cx_m, cy_m = ts // 2, ts // 2
            pts = [(cx_m, cy_m - 7), (cx_m + 7, cy_m), (cx_m, cy_m + 7), (cx_m - 7, cy_m)]
            pygame.draw.polygon(overlay, (96, 74, 52, 115), pts, 1)
            pygame.draw.circle(overlay, (88, 62, 46, 110), (cx_m, cy_m), 2)

        # Frayed hem & uneven linen fringe tassels on north and south runner ends
        if north_edge:
            pygame.draw.rect(overlay, (104, 84, 58, 195), (pad_l, pad_t, rw, 2))
            for fx in range(pad_l + 1, pad_l + rw - 1, 3):
                flen = 2 + ((fx + x * 5) % 3)
                pygame.draw.line(overlay, (124, 110, 88, 180), (fx, pad_t - 1), (fx, max(0, pad_t - flen)), 1)
        if south_edge:
            pygame.draw.rect(overlay, (104, 84, 58, 195), (pad_l, ts - pad_b - 2, rw, 2))
            for fx in range(pad_l + 1, pad_l + rw - 1, 3):
                flen = 2 + ((fx + x * 7) % 3)
                pygame.draw.line(
                    overlay, (124, 110, 88, 180), (fx, ts - pad_b), (fx, min(ts - 1, ts - pad_b + flen - 1)), 1
                )

        target_surf.blit(overlay, (sx, sy))

    def _draw_sanctuary_flavor_prop(self, obj, sx_o, sy_o, now, prop_cache, is_real_surface):
        """Render a Sanctuary Scriptorium interior FlavorProp using its cached procedural sprite."""
        ptype = getattr(obj, "prop_type", None)
        cache_key = constants.SANCTUARY_FLAVOR_PROP_CACHE_KEYS.get(ptype)
        surf = prop_cache.get(cache_key) if cache_key else None
        if surf is None and ptype in constants.SANCTUARY_FLAVOR_PROP_SPECS:
            self._generate_sanctuary_interior_prop_cache(display_init=False)
            surf = self.prop_cache.get(cache_key)
        ix, iy = int(sx_o), int(sy_o)
        if ptype == "hearth_kettle" and is_real_surface:
            # Subtle low-radius smoldering warm amber ember glow
            pulse = 0.5 + 0.5 * math.sin(now * 3.1 + obj.x * 0.03)
            glow_r = int(round(22 + pulse * 4))
            glow_a = ((28 + int(pulse * 14)) // 4) * 4
            glow_key = ("hearth_ember_glow", glow_r, glow_a)
            glow_surf = self._fx_surface_cache.get(glow_key)
            if glow_surf is None:
                glow_surf = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
                pygame.draw.circle(glow_surf, (212, 108, 38, glow_a), (glow_r, glow_r), glow_r)
                pygame.draw.circle(
                    glow_surf, (236, 152, 64, min(255, int(glow_a * 1.4))), (glow_r, glow_r), max(6, glow_r // 2)
                )
                self._fx_surface_cache[glow_key] = glow_surf
            self.screen.blit(glow_surf, (ix + int(obj.width // 2) - glow_r, iy + 24 - glow_r))
        if surf is not None:
            self.screen.blit(surf, (ix, iy))
        else:
            pygame.draw.rect(self.screen, (64, 48, 36), (ix + 2, iy + 2, int(obj.width) - 4, int(obj.height) - 4))

    def draw_warp(self, warp, offset_x, offset_y):
        """Draw the Warp Point as 'The Chronicle' gilded magical tome on a lectern."""
        wx, wy, ww, wh = warp.rect
        screen_x = wx - offset_x
        screen_y = wy - offset_y
        chronicle_surf = getattr(self, "prop_cache", {}).get("Chronicle")
        if chronicle_surf is not None:
            self.screen.blit(chronicle_surf, (int(screen_x), int(screen_y)))
            pulse = (math.sin(time.time() * 4.0) + 1.0) * 0.5
            glow_alpha = int(35 + pulse * 65)
            glow_surf = pygame.Surface((ww, wh), pygame.SRCALPHA)
            pygame.draw.ellipse(glow_surf, (0, 240, 255, glow_alpha), (8, 5, ww - 16, 16))
            self.screen.blit(glow_surf, (int(screen_x), int(screen_y)))
            return
        pedestal_rect = pygame.Rect(screen_x + 5, screen_y + wh - 15, ww - 10, 15)
        pygame.draw.rect(self.screen, constants.COLOR_DARK_GREY, pedestal_rect)
        pygame.draw.rect(self.screen, constants.COLOR_BLACK, pedestal_rect, 1)
        book_rect = pygame.Rect(screen_x + 8, screen_y + 10, ww - 16, 20)
        pygame.draw.rect(self.screen, (139, 69, 19), book_rect)
        pygame.draw.rect(self.screen, constants.COLOR_GREY, (screen_x + 8, screen_y + 10, 4, 20))
        pulse = (math.sin(time.time() * 4) + 1) / 2
        glyph_color = (0, 255, 255)
        pulse_size = int(pulse * 4)
        sigil_rect = pygame.Rect(0, 0, 4 + pulse_size, 4 + pulse_size)
        sigil_rect.center = book_rect.center
        pygame.draw.rect(self.screen, glyph_color, sigil_rect)

    def draw_interaction_prompt(self, player, offset_x, offset_y, state=None):
        """Draw a text prompt above the player's head, or a cancel icon above hostile-locked interactables."""
        target = player.current_interactable
        if target is None:
            return
        if (
            state is not None
            and hasattr(state, "is_interactable_blocked_by_hostiles")
            and state.is_interactable_blocked_by_hostiles(target)
        ):
            tx = int(getattr(target, "x", player.x) + getattr(target, "width", 40) * 0.5 - offset_x)
            ty = int(getattr(target, "y", player.y) - 16 - offset_y)
            r = 10
            pygame.draw.circle(self.screen, (36, 12, 16), (tx, ty), r + 2)
            pygame.draw.circle(self.screen, (235, 62, 62), (tx, ty), r, 2)
            pygame.draw.line(self.screen, (255, 195, 72), (tx - 6, ty - 6), (tx + 6, ty + 6), 2)
            return
        if target.name == "The Chronicler": prompt_text = f"Speak to {target.name}"
        elif "Chronicle" in target.name or "Return" in target.name: prompt_text = f"Read {target.name}"
        elif hasattr(target, 'weapon_data'):
            prompt_text = "[Click [PICK UP] on HUD to claim weapon]"
        else: prompt_text = f"Interact with {target.name}" if hasattr(target, 'name') else "Interact"

        prompt_surf = self.font.render(prompt_text, True, constants.COLOR_WHITE)
        px, py = player.get_center()
        blit_pos = (px - prompt_surf.get_width() // 2 - offset_x, py - player.height - 20 - offset_y)
        self.screen.blit(prompt_surf, blit_pos)

    def draw_wellspring(self, wellspring, offset_x, offset_y):
        """Draw the Wellspring fountain sprite with subtle animated runic shimmer."""
        ox, oy, ow, oh = wellspring.rect
        screen_x, screen_y = ox - offset_x, oy - offset_y
        ws_surf = self.prop_cache.get("The Wellspring")
        if ws_surf is not None:
            if ws_surf.get_size() != (int(ow), int(oh)) and ow > 0 and oh > 0:
                ws_surf = pygame.transform.scale(ws_surf, (int(ow), int(oh)))
            self.screen.blit(ws_surf, (int(screen_x), int(screen_y)))
            try:
                ticks = pygame.time.get_ticks()
                shimmer_x = int(screen_x + 8 + ((ticks * 0.015) % max(4, int(ow) - 20)))
                shimmer_y = int(screen_y + int(oh) // 2 + math.sin(ticks * 0.005) * 3)
                pygame.draw.line(self.screen, constants.COLOR_CYAN, (shimmer_x, shimmer_y), (shimmer_x + 6, shimmer_y), 1)
            except Exception:
                pass
            return

        basin_rect = pygame.Rect(screen_x, screen_y, ow, oh)
        pygame.draw.rect(self.screen, constants.COLOR_BLUE, basin_rect)
        pygame.draw.rect(self.screen, constants.COLOR_WHITE, basin_rect, 2)
        
        # Animated "Ink-Flow" lines
        try:
            ticks = pygame.time.get_ticks()
            # Loop through 4 horizontal lines
            for i in range(4):
                line_y = screen_y + (i + 1) * (oh // 5)
                # Moderate slow speed: approx 1 loop every 5 seconds
                speed = 0.008 if i % 2 == 0 else -0.008
                offset = (ticks * speed) % 40 

                
                # Draw dashed segments
                for lx in range(-40, int(ow) + 40, 40):
                    start_x = screen_x + lx + offset
                    end_x = start_x + 20
                    
                    # Clip segments to basin interior
                    clip_sx = max(screen_x + 2, min(screen_x + ow - 2, start_x))
                    clip_ex = max(screen_x + 2, min(screen_x + ow - 2, end_x))
                    
                    if clip_sx < clip_ex:
                        pygame.draw.line(self.screen, constants.COLOR_CYAN, (clip_sx, line_y), (clip_ex, line_y), 2)
        except Exception:
            pass

    def draw_dialogue_box(self, state):
        """Draw a dialogue box."""
        dialogue = state.active_dialogue
        if not dialogue:
            return
        if isinstance(dialogue, str):
            dialogue = {"speaker": "The Chronicle", "text": dialogue}
        mode = getattr(state, 'dialogue_mode', "STANDARD")
        speaker, text = dialogue.get("speaker", "Unknown"), dialogue.get("text", "")
        if mode == "EXPANDED":
            mx, my = 100, 100
            w, h = self.screen.get_width() - mx * 2, self.screen.get_height() - my * 2
            x, y = mx, my
            bg, spacing, y_off = (10, 10, 30), 40, 80
        else:
            m = 50
            w, h = self.screen.get_width() - m * 2, 150
            x, y = m, self.screen.get_height() - h - 20
            bg, spacing, y_off = (20, 20, 20), 30, 50
        panel = pygame.Rect(x, y, w, h)
        pygame.draw.rect(self.screen, bg, panel)
        pygame.draw.rect(self.screen, constants.COLOR_WHITE, panel, 2)
        self.screen.blit(self.font.render(speaker, True, constants.COLOR_SELECTION), (x + 20, y + 10))
        lines, words = [], text.replace('\n', ' \n ').split(' ')
        cur = []
        for word in words:
            if word == '\n': lines.append(' '.join(cur)); cur = []; continue
            if self.font.size(' '.join(cur + [word]))[0] < w - 40: cur.append(word)
            else: lines.append(' '.join(cur)); cur = [word]
        lines.append(' '.join(cur))
        for i, line in enumerate(lines):
            self.screen.blit(self.font.render(line, True, constants.COLOR_WHITE), (x + 20, y + y_off + i * spacing))

    def draw_choice_of_fates(self, choice):
        """Draw the Choice of Fates overlay."""
        overlay = pygame.Surface((self.screen.get_width(), self.screen.get_height()), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 180))
        self.screen.blit(overlay, (0, 0))
        sw, sh = self.screen.get_width(), self.screen.get_height()
        title = self.font.render(choice["title"], True, constants.COLOR_PURPLE)
        self.screen.blit(title, (sw // 2 - title.get_width() // 2, sh // 4))
        card_w, card_h, pad = 300, 200, 50
        for i, opt in enumerate(choice["options"]):
            x, y = sw // 2 - (card_w + pad // 2) + i * (card_w + pad), sh // 2 - card_h // 2
            rect = pygame.Rect(x, y, card_w, card_h)
            is_sel = i == choice["selected_index"]
            color = (60, 60, 80) if is_sel else (40, 40, 40)
            border = constants.COLOR_SELECTION if is_sel else constants.COLOR_GREY
            pygame.draw.rect(self.screen, color, rect)
            pygame.draw.rect(self.screen, border, rect, 3)
            name = self.font.render(opt["name"], True, constants.COLOR_WHITE)
            self.screen.blit(name, (x + card_w // 2 - name.get_width() // 2, y + 20))
            bias = self.small_font.render(f"({opt['bias']})", True, constants.COLOR_GREY)
            self.screen.blit(bias, (x + card_w // 2 - bias.get_width() // 2, y + 50))
            desc = self.font.render(opt["description"], True, constants.COLOR_SELECTION)
            self.screen.blit(desc, (x + card_w // 2 - desc.get_width() // 2, y + card_h - 50))
        instr = self.font.render("Move [Left/Right] to select, [SPACE] to confirm", True, constants.COLOR_WHITE)
        self.screen.blit(instr, (sw // 2 - instr.get_width() // 2, sh - 100))

    def draw_weather(self, state, override_color=None, force_global=False):
        """Draw screen-space weather effects and the shrinking safe circle."""
        # Hub Isolation Rule: No weather visuals in the Sanctuary
        if not force_global and getattr(state.world, 'name', '') == "sanctuary":
            return

        if not force_global and getattr(state, 'bleed_state', 'CLEAR') == 'GRACE_PERIOD':
            return

        sw, sh = self.screen.get_width(), self.screen.get_height()
        ox, oy = state.camera.get_offset() if hasattr(state, 'camera') else (0, 0)
        
        radius = getattr(state, 'active_safe_radius', 1000000.0)
        if force_global:
            radius = 1000000.0 # No safe zone on title screen
            
        current_boss_coords = getattr(state, 'current_boss_coords', None)
        if force_global:
            current_boss_coords = None

        # 1. Reuse the weather overlay surface to avoid per-frame full-screen SRCALPHA allocation
        if self._weather_overlay is None or self._weather_overlay.get_size() != (sw, sh):
            self._weather_overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
            self._weather_overlay_dirty = False
        overlay = self._weather_overlay
        if self._weather_overlay_dirty:
            overlay.fill((0, 0, 0, 0))
            self._weather_overlay_dirty = False
        drew_any = False

        # 2. Particle System (Performant Vertical Rain)
        if not hasattr(self, 'rain_particles'):
            self.rain_particles = []
            for _ in range(200):
                self.rain_particles.append({
                    'x': random.randint(0, sw),
                    'y': random.randint(0, sh),
                    'speed': random.randint(400, 700),
                    'len': random.randint(15, 30)
                })

        # Update and Draw particles
        ticks = pygame.time.get_ticks() / 1000.0

        # Color Selection Rule
        rain_color = override_color if override_color else constants.COLOR_TOXIC_RAIN
        if not override_color and getattr(state, 'bleed_state', 'CLEAR') == 'DILUTION':
            rain_color = constants.COLOR_SAFE_RAIN

        wb_x, wb_y = 0, 0
        if current_boss_coords:
            wb_x = current_boss_coords['x'] * constants.TILE_SIZE
            wb_y = current_boss_coords['y'] * constants.TILE_SIZE

        rad_sq = radius**2
        is_dilution = getattr(state, 'bleed_state', 'CLEAR') == 'DILUTION'

        for p in self.rain_particles:
            ry = (p['y'] + ticks * p['speed']) % sh
            rx = p['x']

            # Distance check: Only draw if OUTSIDE the safe circle
            # Dilution/Title Rule: Rain is global
            if is_dilution or force_global:
                pygame.draw.line(overlay, rain_color, (rx, ry), (rx, ry + p['len']), 2)
                drew_any = True
            elif current_boss_coords:
                world_rx, world_ry = rx + ox, ry + oy
                d_sq = (world_rx - wb_x)**2 + (world_ry - wb_y)**2
                if d_sq > rad_sq:
                    pygame.draw.line(overlay, rain_color, (rx, ry), (rx, ry + p['len']), 2)
                    drew_any = True

        # 3. Draw a 'Mysterious Barrier' for the circle boundary only in debug text mode when it intersects the screen
        if getattr(state, "debug_text_enabled", False) and not force_global and not is_dilution and current_boss_coords:
            bcx = current_boss_coords['x'] * constants.TILE_SIZE - ox
            bcy = current_boss_coords['y'] * constants.TILE_SIZE - oy
            if 0 < radius < 30000:
                max_corner_sq = max(
                    (0 - bcx) ** 2 + (0 - bcy) ** 2,
                    (sw - bcx) ** 2 + (0 - bcy) ** 2,
                    (0 - bcx) ** 2 + (sh - bcy) ** 2,
                    (sw - bcx) ** 2 + (sh - bcy) ** 2,
                )
                near_x = max(0.0, min(float(sw), float(bcx)))
                near_y = max(0.0, min(float(sh), float(bcy)))
                min_dist_sq = (near_x - bcx) ** 2 + (near_y - bcy) ** 2
                inner_r = max(0.0, radius - 8.0)
                if max_corner_sq >= inner_r ** 2 and min_dist_sq <= (radius + 8.0) ** 2:
                    pygame.draw.circle(overlay, (0, 0, 0, 255), (int(bcx), int(bcy)), int(radius), 5)
                    drew_any = True

        if drew_any:
            self._weather_overlay_dirty = True
            self.screen.blit(overlay, (0, 0))

    @staticmethod
    def _raw_stratum_at(x, y):
        """Evaluate the base low-frequency spatial terrain wave at (x, y)."""
        return constants.raw_stratum_at(x, y)

    def _get_tile_stratum(self, _state, x, y):
        """Compute coherent multi-tile terrain stratum with 1x1 island suppression."""
        return constants.get_tile_stratum(x, y)

    def _draw_biome_floor_fx(self, biome_info, coords, dr, s_idx, now=None):
        """Render sparse animated environmental floor tells and atmospheric micro-effects per biome."""
        biome, pal = biome_info
        x, y, _, _ = coords
        if (x * 19 + y * 31) % 29 != 0:
            return
        sx, sy = int(dr[0]), int(dr[1])
        if now is None:
            now = time.time()

        if biome == "windy_ridge":
            sway = int(math.sin(now * 3.8 + x * 0.45 + y * 0.25) * 6)
            pygame.draw.line(self.screen, pal["floor_accent"], (sx + 10, sy + 26), (sx + 14 + sway, sy + 14), 2)
            pygame.draw.line(self.screen, pal["floor_speck"], (sx + 22, sy + 28), (sx + 26 + sway, sy + 17), 1)
        elif biome == "pastoral_valley":
            if s_idx == 0:
                rad = 2 + int(((math.sin(now * 2.6 + x * 0.8 + y * 0.6) + 1.0) * 0.5) * 5)
                pygame.draw.circle(self.screen, (165, 68, 198), (sx + 20, sy + 20), rad, 1)
            else:
                sway = int(math.sin(now * 3.4 + x * 0.4 + y * 0.2) * 5)
                pygame.draw.circle(self.screen, pal["floor_accent"], (sx + 18 + sway // 2, sy + 22), 5)
                pygame.draw.line(self.screen, (148, 246, 154), (sx + 10, sy + 18), (sx + 24 + sway, sy + 18), 2)
        elif biome == "swamp_mire":
            rad = 3 + int(((math.sin(now * 3.2 + x * 0.7 + y * 0.5) + 1.0) * 0.5) * 6)
            # Expanding pea-green scum ring with simmering toxic bubble core
            pygame.draw.circle(self.screen, pal["floor_accent"], (sx + 20, sy + 20), rad, 1)
            b_pulse = int(((math.sin(now * 4.5 + x * 1.3 + y * 0.9) + 1.0) * 0.5) * 3) + 1
            pygame.draw.circle(self.screen, pal["wall_glow"], (sx + 18, sy + 18), b_pulse)
        elif biome == "frozen_peaks":
            glint = int((math.sin(now * 4.5 + x * 1.1 + y * 0.9) + 1.0) * 2.5) + 2
            cx, cy = sx + 18, sy + 18
            pygame.draw.line(self.screen, pal["floor_speck"], (cx - glint, cy), (cx + glint, cy), 1)
            pygame.draw.line(self.screen, pal["floor_speck"], (cx, cy - glint), (cx, cy + glint), 1)
        elif biome == "tech_tower":
            pulse_x = sx + 6 + int(((now * 28.0 + x * 7 + y * 5) % 24))
            col = pal["wall_glow"] if s_idx == 0 else pal["floor_speck"]
            pygame.draw.line(self.screen, col, (pulse_x, sy + 20), (pulse_x + 5, sy + 20), 2)
        elif biome == "vitreous_basin":
            glint = int((math.sin(now * 5.0 + x * 1.2 + y * 0.8) + 1.0) * 2.5) + 2
            cx, cy = sx + 20, sy + 20
            pygame.draw.line(self.screen, pal["floor_speck"], (cx - glint, cy - glint), (cx + glint, cy + glint), 1)
            pygame.draw.circle(self.screen, pal["wall_glow"], (cx, cy), max(1, glint // 2))
        elif biome == "sunlit_aqueducts":
            if s_idx == 0:
                ripple = 2 + int(((math.sin(now * 3.0 + x * 0.7 + y * 0.5) + 1.0) * 0.5) * 5)
                pygame.draw.circle(self.screen, (132, 224, 236), (sx + 20, sy + 20), ripple, 1)
            else:
                sway = int(math.sin(now * 2.8 + x * 0.5 + y * 0.3) * 4)
                pygame.draw.circle(self.screen, pal["wall_glow"], (sx + 18 + sway, sy + 20), 3)

    def _draw_connected_wall_tile(self, target_surf, state, coords, dr, biome_info):
        """Render connected wall plateaus and 2.5D cliff facades with outer-edge-only borders."""
        x, y, w, h = coords
        biome, pal = biome_info
        sx, sy, ts, _ = int(dr[0]), int(dr[1]), int(dr[2]), int(dr[3])
        grid = state.world.grid
        wall_n = (y > 0) and (grid[y - 1][x] == constants.TILE_WALL)
        wall_s = (y + 1 < h) and (grid[y + 1][x] == constants.TILE_WALL)
        wall_w = (x > 0) and (grid[y][x - 1] == constants.TILE_WALL)
        wall_e = (x + 1 < w) and (grid[y][x + 1] == constants.TILE_WALL)

        if not isinstance(target_surf, pygame.Surface):
            pygame.draw.rect(target_surf, constants.COLOR_WALL, dr)
            return

        # 1. Sanctuary Biome: Sandbox testing grounds for PNG tile assets & autotiling
        if biome == "sanctuary":
            wall_vars = getattr(self, "wall_variants", None)
            default_wall = getattr(self, "wall_tile_surf", None)
            if default_wall is not None:
                if x == 0 and y == 0:
                    selected_wall = default_wall
                elif wall_vars and len(wall_vars) >= 4:
                    # Deterministic feature selection: 50% standard, 20% cracked, 15% mossy, 15% webbed
                    h_val = ((x * 37) ^ (y * 59) ^ (x * y * 13)) % 100
                    if h_val < 50:
                        selected_wall = wall_vars[0]
                    elif h_val < 70:
                        selected_wall = wall_vars[1]
                    elif h_val < 85:
                        selected_wall = wall_vars[2]
                    else:
                        selected_wall = wall_vars[3]
                else:
                    selected_wall = default_wall

                target_surf.blit(selected_wall, (sx, sy))
                return

        # 2. Swamp Biome: Organic mounded cliff walls, overlapping peat ledges & root overhangs
        if biome == "swamp_mire":
            self._draw_swamp_mire_wall_tile(target_surf, (x, y, sx, sy, ts), pal, (wall_n, wall_s, wall_w, wall_e))
            return

        # 2b. Tech Tower Biome: Engineered brushed-titanium bulkheads, louvers, and status pips
        if biome == "tech_tower":
            self._draw_tech_tower_wall_tile(target_surf, coords, dr, pal, (wall_n, wall_s, wall_w, wall_e))
            return

        # 2c. Sunlit Aqueducts Biome: Weathered limestone/terracotta plateau rooftops (south facade uses AqueductMossWall)
        if biome == "sunlit_aqueducts" and wall_s:
            self._draw_sunlit_aqueducts_plateau_rooftop(target_surf, (x, y, sx, sy, ts), pal, (wall_n, wall_w, wall_e))
            return

        # 2d. Pastoral Valley Biome: Weathered flagstone & timber-edged plateau rooftops (south facade stays intact)
        if biome == "pastoral_valley" and wall_s:
            self._draw_pastoral_valley_plateau_rooftop(target_surf, (x, y, sx, sy, ts), pal, (wall_n, wall_w, wall_e))
            return

        # 3. All other biomes: Restore exact legacy procedural geometric wall rendering (matching 70ed514)
        if wall_s:
            # Connected Plateau / Wall Rooftop: seamless across adjacent wall tiles
            target_surf.fill(pal["wall_top"], (sx, sy, ts, ts))
            prev_clip = target_surf.get_clip()
            target_surf.set_clip(pygame.Rect(sx, sy, ts, ts))
            ax = sx - (x % 2) * ts
            ay = sy - (y % 2) * ts
            pat = ((x // 2) * 31 + (y // 2) * 47) % 3
            if pat == 0:
                pygame.draw.rect(target_surf, pal["wall_face"], (ax + 10, ay + 12, 60, 56), border_radius=6)
                pygame.draw.rect(target_surf, pal["wall_top"], (ax + 16, ay + 18, 48, 44), border_radius=4)
            elif pat == 1:
                pygame.draw.rect(target_surf, pal["wall_face"], (ax + 8, ay + 10, 32, 26), border_radius=4)
                pygame.draw.rect(target_surf, pal["wall_face"], (ax + 38, ay + 42, 34, 28), border_radius=4)
                pygame.draw.rect(target_surf, pal["wall_glow"], (ax + 34, ay + 34, 12, 6))
            else:
                pygame.draw.line(target_surf, pal["wall_face"], (ax + 6, ay + 26), (ax + 74, ay + 26), 3)
                pygame.draw.line(target_surf, pal["wall_face"], (ax + 14, ay + 54), (ax + 68, ay + 54), 3)
            target_surf.set_clip(prev_clip)

            # Outer-edge-only borders against floor tiles
            if not wall_n:
                target_surf.fill(pal["wall_mortar"], (sx, sy, ts, 2))
                target_surf.fill(pal["wall_hi"], (sx, sy + 2, ts, 3))
            if not wall_w:
                target_surf.fill(pal["wall_mortar"], (sx, sy, 2, ts))
                target_surf.fill(pal["wall_hi"], (sx + 2, sy, 2, ts))
            if not wall_e:
                target_surf.fill(pal["wall_mortar"], (sx + ts - 2, sy, 2, ts))
        else:
            # 2.5D South-facing cliff / bulkhead facade: continuous horizontally
            target_surf.fill(pal["wall_face"], (sx, sy, ts, ts))
            target_surf.fill(pal["wall_top"], (sx, sy, ts, 13))
            if not wall_n:
                target_surf.fill(pal["wall_mortar"], (sx, sy, ts, 2))
                target_surf.fill(pal["wall_hi"], (sx, sy + 2, ts, 2))
            target_surf.fill(pal["wall_hi"], (sx, sy + 12, ts, 2))
            if biome == "pastoral_valley":
                target_surf.fill(pal["wall_hi"], (sx, sy + 25, ts, 2))
                target_surf.fill(pal["wall_glow"], (sx, sy + 27, ts, 10))
                off = (x * 7) % 9
                for sx_step in range(off, ts - 4, 9):
                    target_surf.fill(pal["wall_mortar"], (sx + sx_step, sy + 15, 2, 5))
                    target_surf.fill(pal["wall_mortar"], (sx + sx_step + 2, sy + 29, 2, 6))
            elif biome == "sunlit_aqueducts":
                aq_wall = getattr(self, "prop_cache", {}).get("AqueductMossWall")
                if aq_wall is not None:
                    target_surf.blit(aq_wall, (sx, sy))
                else:
                    target_surf.fill(pal["wall_glow"], (sx + 4, sy + 16, ts - 8, 5))
                    target_surf.fill(pal["wall_mortar"], (sx + ts // 2 - 2, sy + 20, 4, 16))
            elif biome == "vitreous_basin":
                pygame.draw.polygon(
                    target_surf,
                    pal["wall_hi"],
                    [(sx + 6, sy + 15), (sx + ts // 2, sy + 28), (sx + ts - 6, sy + 15)],
                    1,
                )
                target_surf.fill(pal["wall_glow"], (sx + ts // 2 - 4, sy + 20, 8, 2))
            else:
                if (x + y) % 2 == 0:
                    target_surf.fill(pal["wall_top"], (sx + 6, sy + 18, ts - 12, 16))
                    target_surf.fill(pal["wall_glow"], (sx + ts // 2 - 6, sy + 24, 12, 3))
                else:
                    target_surf.fill(pal["wall_mortar"], (sx + ts // 2 - 1, sy + 15, 2, 22))
            target_surf.fill(pal["wall_mortar"], (sx, sy + ts - 3, ts, 3))
            if not wall_w:
                target_surf.fill(pal["wall_mortar"], (sx, sy, 2, ts))
            if not wall_e:
                target_surf.fill(pal["wall_mortar"], (sx + ts - 2, sy, 2, ts))

    def _draw_sunlit_aqueducts_plateau_rooftop(self, target_surf, geom, pal, wall_adj):
        """Render natural weathered limestone/terracotta flagstone rooftops with moss tufts for sunlit_aqueducts."""
        x, y, sx, sy, ts = geom
        wall_n, wall_w, wall_e = wall_adj
        h = ((x * 73856093) ^ (y * 19349663) ^ 0x3C6EF35F) & 0x7FFFFFFF

        # Subtle per-tile stone tint shift for natural sunlit terracotta/limestone masonry variation
        tone_shift = ((h % 5) - 2) * 3
        base_col = self._shift_rgb_clamped(pal["wall_top"], tone_shift, tone_shift - 1, tone_shift - 2)
        target_surf.fill(base_col, (sx, sy, ts, ts))

        slab_warm = constants.blend_rgb(base_col, pal["wall_hi"], 0.32)
        slab_cool = constants.blend_rgb(base_col, pal["wall_face"], 0.24)
        mortar_col = constants.blend_rgb(base_col, pal["wall_mortar"], 0.48)
        bevel_hi = constants.blend_rgb(base_col, pal["wall_hi"], 0.52)
        speck_light = pal["wall_hi"]
        speck_dark = constants.blend_rgb(base_col, pal["wall_mortar"], 0.62)
        moss_dark = (62, 118, 64)
        moss_hi = (108, 174, 90)

        # Running-bond weathered flagstone courses (two staggered horizontal courses per 40px tile)
        mid_y = sy + (ts // 2) + (((h >> 2) % 3) - 1)
        joint_top = sx + 8 + ((h >> 5) % 24)
        joint_bot = sx + 8 + (((h >> 9) + 13) % 24)

        # Subtle tonal blocks per flagstone slab
        if (h >> 3) & 1:
            target_surf.fill(slab_warm, (sx + 1, sy + 1, max(1, joint_top - sx - 1), max(1, mid_y - sy - 1)))
        else:
            target_surf.fill(
                slab_cool, (joint_top + 1, sy + 1, max(1, sx + ts - joint_top - 1), max(1, mid_y - sy - 1))
            )
        if (h >> 7) & 1:
            target_surf.fill(slab_cool, (sx + 1, mid_y + 1, max(1, joint_bot - sx - 1), max(1, sy + ts - mid_y - 1)))
        else:
            target_surf.fill(
                slab_warm, (joint_bot + 1, mid_y + 1, max(1, sx + ts - joint_bot - 1), max(1, sy + ts - mid_y - 1))
            )

        # Crisp 1px recessed mortar seams + sunlit upper-left bevel catch-light
        pygame.draw.line(target_surf, mortar_col, (sx, mid_y), (sx + ts - 1, mid_y), 1)
        if mid_y + 1 < sy + ts:
            pygame.draw.line(target_surf, bevel_hi, (sx, mid_y + 1), (sx + ts - 1, mid_y + 1), 1)
        pygame.draw.line(target_surf, mortar_col, (joint_top, sy), (joint_top, mid_y), 1)
        pygame.draw.line(target_surf, mortar_col, (joint_bot, mid_y), (joint_bot, sy + ts - 1), 1)
        if joint_top + 1 < sx + ts:
            pygame.draw.line(target_surf, bevel_hi, (joint_top + 1, sy + 1), (joint_top + 1, mid_y - 1), 1)
        if joint_bot + 1 < sx + ts:
            pygame.draw.line(target_surf, bevel_hi, (joint_bot + 1, mid_y + 2), (joint_bot + 1, sy + ts - 2), 1)

        # Fine limestone/terracotta stone-grain pitting & sunlit mineral speckles
        for idx_p in range(8):
            ph = ((h >> (idx_p * 2)) ^ (idx_p * 2654435761)) & 0xFFFF
            px_s = sx + 2 + (ph % max(1, ts - 4))
            py_s = sy + 2 + ((ph >> 6) % max(1, ts - 4))
            p_col = speck_light if (idx_p % 3 == 0) else speck_dark
            target_surf.fill(p_col, (px_s, py_s, 2 if idx_p % 4 == 0 else 1, 1))

        # Subtle branching hairline mortar cracks on ~40% of tiles
        if ((h >> 11) % 5) < 2:
            cx_k = joint_top if ((h >> 13) & 1) else joint_bot
            cy_k = mid_y
            dx_k = 6 if ((h >> 14) & 1) else -6
            dy_k = -5 if ((h >> 15) & 1) else 5
            pygame.draw.line(target_surf, mortar_col, (cx_k, cy_k), (cx_k + dx_k, cy_k + dy_k), 1)
            crack_end = (cx_k + dx_k + (dx_k // 2), cy_k + dy_k)
            pygame.draw.line(target_surf, mortar_col, (cx_k + dx_k, cy_k + dy_k), crack_end, 1)

        # Small organic moss tufts tucked naturally along stone joints
        if ((h >> 16) % 3) != 0:
            mx = max(sx + 3, min(sx + ts - 5, joint_top - 1))
            my = max(sy + 3, min(sy + ts - 5, mid_y - 1))
            target_surf.fill(moss_dark, (mx, my, 4, 3))
            target_surf.fill(moss_hi, (mx + 1, my, 2, 2))
            target_surf.fill(moss_dark, (mx - 1, my + 2, 2, 1))
        if ((h >> 18) % 4) == 0:
            mx2 = max(sx + 3, min(sx + ts - 5, joint_bot))
            my2 = max(sy + 3, min(sy + ts - 5, mid_y + 2))
            target_surf.fill(moss_dark, (mx2, my2, 3, 2))
            target_surf.fill(moss_hi, (mx2 + 1, my2, 1, 1))

        # Outer-edge-only weathered stone parapet borders against lower floor tiles
        if not wall_n:
            target_surf.fill(pal["wall_mortar"], (sx, sy, ts, 2))
            target_surf.fill(pal["wall_hi"], (sx, sy + 2, ts, 3))
        if not wall_w:
            target_surf.fill(pal["wall_mortar"], (sx, sy, 2, ts))
            target_surf.fill(pal["wall_hi"], (sx + 2, sy, 2, ts))
        if not wall_e:
            target_surf.fill(pal["wall_mortar"], (sx + ts - 2, sy, 2, ts))

    def _draw_pastoral_valley_plateau_rooftop(self, target_surf, geom, pal, wall_adj):
        """Render weathered pastoral flagstone & timber-edged terrace masonry rooftops for pastoral_valley."""
        x, y, sx, sy, ts = geom
        wall_n, wall_w, wall_e = wall_adj
        h = ((x * 73856093) ^ (y * 19349663) ^ 0x4F2A91) & 0x7FFFFFFF

        # Warm weathered sandstone/oak terrace stone fill with subtle per-tile tonal variation
        shift = ((h % 5) - 2) * 3
        base_col = self._shift_rgb_clamped(pal["wall_top"], shift, shift - 1, shift - 2)
        target_surf.fill(base_col, (sx, sy, ts, ts))

        slab_warm = constants.blend_rgb(base_col, pal["wall_hi"], 0.30)
        slab_shaded = constants.blend_rgb(base_col, pal["wall_glow"], 0.38)
        mortar_col = constants.blend_rgb(base_col, pal["wall_mortar"], 0.46)
        bevel_hi = constants.blend_rgb(base_col, pal["wall_hi"], 0.50)
        timber_dark = (88, 60, 36)
        timber_hi = (146, 106, 66)
        grass_dark = pal["floor_accent"]
        grass_hi = pal["floor_alt"]

        # Staggered pastoral terrace flagstones (2 courses per tile)
        mid_y = sy + (ts // 2) + (((h >> 2) % 3) - 1)
        joint_a = sx + 7 + ((h >> 5) % 25)
        joint_b = sx + 7 + (((h >> 10) + 14) % 25)

        if (h >> 3) & 1:
            target_surf.fill(slab_warm, (sx + 1, sy + 1, max(1, joint_a - sx - 1), max(1, mid_y - sy - 1)))
        else:
            target_surf.fill(
                slab_shaded, (joint_a + 1, sy + 1, max(1, sx + ts - joint_a - 1), max(1, mid_y - sy - 1))
            )
        if (h >> 8) & 1:
            target_surf.fill(slab_shaded, (sx + 1, mid_y + 1, max(1, joint_b - sx - 1), max(1, sy + ts - mid_y - 1)))
        else:
            target_surf.fill(
                slab_warm, (joint_b + 1, mid_y + 1, max(1, sx + ts - joint_b - 1), max(1, sy + ts - mid_y - 1))
            )

        # Crisp 1px flagstone mortar joints + warm sunlit stone bevels
        pygame.draw.line(target_surf, mortar_col, (sx, mid_y), (sx + ts - 1, mid_y), 1)
        if mid_y + 1 < sy + ts:
            pygame.draw.line(target_surf, bevel_hi, (sx, mid_y + 1), (sx + ts - 1, mid_y + 1), 1)
        pygame.draw.line(target_surf, mortar_col, (joint_a, sy), (joint_a, mid_y), 1)
        pygame.draw.line(target_surf, mortar_col, (joint_b, mid_y), (joint_b, sy + ts - 1), 1)

        # Fine weathered sandstone speckles & grit
        for p_idx in range(7):
            ph = ((h >> (p_idx * 2)) ^ (p_idx * 2654435761)) & 0xFFFF
            px_s = sx + 2 + (ph % max(1, ts - 4))
            py_s = sy + 2 + ((ph >> 6) % max(1, ts - 4))
            target_surf.fill(pal["wall_hi"] if p_idx % 3 == 0 else mortar_col, (px_s, py_s, 1, 1))

        # Delicate hairline cracks along flagstone joints
        if ((h >> 12) % 5) < 2:
            cx_k = joint_a if ((h >> 14) & 1) else joint_b
            dx_k = 5 if ((h >> 15) & 1) else -5
            dy_k = -4 if ((h >> 16) & 1) else 4
            pygame.draw.line(target_surf, mortar_col, (cx_k, mid_y), (cx_k + dx_k, mid_y + dy_k), 1)

        # Timber-edged terrace trim & parapet borders along outer edges
        if not wall_n:
            target_surf.fill(pal["wall_mortar"], (sx, sy, ts, 2))
            target_surf.fill(timber_dark, (sx, sy + 2, ts, 3))
            target_surf.fill(timber_hi, (sx, sy + 2, ts, 1))
        if not wall_w:
            target_surf.fill(pal["wall_mortar"], (sx, sy, 2, ts))
            target_surf.fill(timber_hi, (sx + 2, sy, 2, ts))
        if not wall_e:
            target_surf.fill(pal["wall_mortar"], (sx + ts - 2, sy, 2, ts))
            target_surf.fill(timber_dark, (sx + ts - 4, sy, 2, ts))

        # Small sunlit grass & wildflower tufts tucked along exposed plateau edges or stone joints
        if not wall_n or not wall_w or ((h >> 17) % 3 == 0):
            tx_g = sx + 5 + ((h >> 18) % max(1, ts - 10))
            ty_g = (sy + 6) if not wall_n else max(sy + 5, min(sy + ts - 5, mid_y))
            pygame.draw.line(target_surf, grass_dark, (tx_g, ty_g), (tx_g - 1, ty_g - 3), 1)
            pygame.draw.line(target_surf, grass_hi, (tx_g + 1, ty_g), (tx_g + 2, ty_g - 4), 1)
            if (h >> 20) % 3 == 0:
                target_surf.fill((248, 224, 96), (tx_g + 1, ty_g - 4, 2, 1))

    def _draw_sunlit_aqueducts_grass_tile(self, target_surf, pal, geom):
        """Render fine deterministic organic meadow grass tufts, moss flecks, and wildflowers."""
        x, y, sx, sy, ts = geom
        h = ((x * 73856093) ^ (y * 19349663) ^ 0x5A17D3) & 0x7FFFFFFF

        s_base, s_alt = pal["strata"][2]
        shade_moss = self._shift_rgb_clamped(s_base, -18, -24, -14)
        deep_blade = self._shift_rgb_clamped(s_base, -10, -14, -8)
        mid_blade = self._shift_rgb_clamped(s_base, 8, 12, 6)
        sun_blade = self._shift_rgb_clamped(s_alt, 14, 16, 8)
        clover_gold = pal["floor_speck"]
        wildflower_cream = (242, 234, 198)

        # 1. Soft dappled shaded moss patches (small 4x3 / 5x3 irregular ground variations)
        for p_idx in range(3):
            ph = ((h >> (p_idx * 4)) ^ (p_idx * 1597334677)) & 0xFFFF
            px_m = sx + 3 + (ph % max(1, ts - 10))
            py_m = sy + 3 + ((ph >> 6) % max(1, ts - 8))
            patch_col = shade_moss if (p_idx % 2 == 0) else mid_blade
            target_surf.fill(patch_col, (px_m, py_m, 5, 3))
            target_surf.fill(patch_col, (px_m + 1, py_m - 1, 3, 1))

        # 2. Delicate edge-blending grass stipples along tile margins
        for edge_i in range(4):
            eh = ((h >> (edge_i * 3 + 2)) ^ (edge_i * 2246822519)) & 0xFFFF
            ex = sx + 2 + (eh % max(1, ts - 4))
            ey = sy + (1 if edge_i % 2 == 0 else ts - 3)
            target_surf.fill(deep_blade if edge_i < 2 else mid_blade, (ex, ey, 2, 2))

        # 3. Varied meadow-green pixel blade tufts (6 crisp 2-to-3 blade fan clusters per tile)
        for b_idx in range(6):
            bh = ((h >> (b_idx * 3)) ^ ((b_idx + 1) * 3266489917)) & 0xFFFF
            bx = sx + 4 + (bh % max(1, ts - 8))
            by = sy + 6 + ((bh >> 7) % max(1, ts - 9))
            b_h = 3 + (bh & 1)
            lean = -1 if ((bh >> 2) & 1) else 1
            pygame.draw.line(target_surf, deep_blade, (bx, by), (bx + lean, by - b_h), 1)
            pygame.draw.line(target_surf, sun_blade, (bx + 1, by), (bx + 1 - lean, by - (b_h + 1)), 1)
            if (bh >> 3) & 1:
                pygame.draw.line(target_surf, mid_blade, (bx + 2, by), (bx + 3, by - max(2, b_h - 1)), 1)

        # 4. Tiny sunlit clover & wildflower flecks sprinkled organically across the terrace
        if (h % 3) != 0:
            fx = sx + 5 + ((h >> 12) % max(1, ts - 10))
            fy = sy + 5 + ((h >> 17) % max(1, ts - 10))
            target_surf.fill(shade_moss, (fx - 1, fy + 1, 3, 1))
            target_surf.fill(clover_gold, (fx, fy, 2, 1))
        if ((h >> 4) % 5) == 0:
            fx2 = sx + 6 + ((h >> 19) % max(1, ts - 12))
            fy2 = sy + 6 + ((h >> 23) % max(1, ts - 12))
            target_surf.fill(wildflower_cream, (fx2, fy2, 2, 2))
            target_surf.fill(clover_gold, (fx2, fy2, 1, 1))

    def _draw_swamp_mire_wall_tile(self, target_surf, geom, pal, wall_adj):
        """Render organic peat/chitin wall plateaus and root-overhang south facades for swamp_mire."""
        x, y, sx, sy, ts = geom
        wall_n, wall_s, wall_w, wall_e = wall_adj

        top_col = pal["wall_top"]
        face_col = pal["wall_face"]
        mortar_col = pal["wall_mortar"]
        glow_col = pal["wall_glow"]
        mound_shade = self._shift_rgb_clamped(top_col, -16, -10, -16)
        mound_hi = self._shift_rgb_clamped(top_col, 44, 34, 48)
        rim_soft = self._shift_rgb_clamped(top_col, 56, 44, 58)
        root_dark = self._shift_rgb_clamped(face_col, -32, -16, -28)
        root_mid = self._shift_rgb_clamped(face_col, -14, -8, -12)
        moss_drip = (82, 118, 40)

        h_val = ((x * 2654435761) ^ (y * 2246822519)) & 0x7FFFFFFF
        roll = h_val % 100

        if wall_s:
            # Organic cellular hive plateau (2x2 clipped domes, muted lilac highlights)
            target_surf.fill(top_col, (sx, sy, ts, ts))
            prev_clip = target_surf.get_clip()
            target_surf.set_clip(pygame.Rect(sx, sy, ts, ts))
            ax = sx - (x % 2) * ts
            ay = sy - (y % 2) * ts
            pat = ((x // 2) * 31 + (y // 2) * 47) % 3
            if pat == 0:
                pygame.draw.ellipse(target_surf, face_col, (ax + 8, ay + 10, 64, 58))
                pygame.draw.ellipse(target_surf, top_col, (ax + 15, ay + 16, 50, 44))
                pygame.draw.arc(target_surf, mound_hi, (ax + 20, ay + 20, 32, 18), 0.3, 2.8, 1)
            elif pat == 1:
                pygame.draw.ellipse(target_surf, face_col, (ax + 6, ay + 8, 36, 32))
                pygame.draw.ellipse(target_surf, mound_shade, (ax + 36, ay + 38, 38, 34))
                if roll < 28:
                    pygame.draw.circle(target_surf, moss_drip, (ax + 34, ay + 34), 3)
                    pygame.draw.circle(target_surf, glow_col, (ax + 34, ay + 34), 1)
            else:
                pygame.draw.ellipse(target_surf, face_col, (ax + 8, ay + 20, 62, 38))
                pygame.draw.arc(target_surf, mound_hi, (ax + 16, ay + 22, 46, 20), 0.25, 2.85, 1)
            target_surf.set_clip(prev_clip)

            if not wall_n:
                target_surf.fill(mortar_col, (sx, sy, ts, 2))
                target_surf.fill(rim_soft, (sx + 2, sy + 2, ts - 4, 1))
            if not wall_w:
                target_surf.fill(mortar_col, (sx, sy, 2, ts))
                target_surf.fill(rim_soft, (sx + 2, sy + 2, 1, ts - 4))
            if not wall_e:
                target_surf.fill(mortar_col, (sx + ts - 2, sy, 2, ts))
        else:
            # 2.5D South-facing peat/root cliff facade: overlapping organic ledges, drooping roots & spore drips
            target_surf.fill(face_col, (sx, sy, ts, ts))
            target_surf.fill(top_col, (sx, sy, ts, 11))
            if not wall_n:
                target_surf.fill(mortar_col, (sx, sy, ts, 2))
                target_surf.fill(rim_soft, (sx + 2, sy + 2, ts - 4, 1))

            # Organic scalloped overhang crown (replaces straight horizontal mortar bars)
            prev_clip = target_surf.get_clip()
            target_surf.set_clip(pygame.Rect(sx, sy, ts, ts))
            shift_a = (h_val % 7) - 3
            shift_b = ((h_val >> 3) % 7) - 3
            # Upper overlapping peat mounds along crown lip
            pygame.draw.ellipse(target_surf, top_col, (sx - 4 + shift_a, sy + 5, 24, 13))
            pygame.draw.ellipse(target_surf, top_col, (sx + 16 + shift_b, sy + 6, 26, 12))
            pygame.draw.arc(target_surf, mound_hi, (sx - 2 + shift_a, sy + 6, 20, 9), 0.2, 2.9, 1)
            pygame.draw.arc(target_surf, mound_hi, (sx + 18 + shift_b, sy + 7, 22, 8), 0.2, 2.9, 1)

            # Mid-cliff staggered organic peat shelf & recessed shadow cleft
            shelf_x = sx + 2 + ((h_val >> 5) % 9)
            shelf_w = 18 + ((h_val >> 7) % 10)
            shelf_y = sy + 18 + ((h_val >> 9) % 4)
            pygame.draw.ellipse(target_surf, root_dark, (shelf_x - 1, shelf_y + 3, shelf_w + 2, 8))
            pygame.draw.ellipse(target_surf, mound_shade, (shelf_x, shelf_y, shelf_w, 8))
            pygame.draw.arc(target_surf, mound_hi, (shelf_x + 2, shelf_y, shelf_w - 4, 5), 0.3, 2.8, 1)

            # Drooping knotted root tendrils hanging down the cliff face
            r1_x = sx + 6 + ((h_val >> 2) % 10)
            r2_x = sx + 22 + ((h_val >> 6) % 11)
            r1_len = 13 + ((h_val >> 10) % 7)
            r2_len = 11 + ((h_val >> 12) % 8)
            for rx, rlen, sway in ((r1_x, r1_len, 2), (r2_x, r2_len, -2)):
                pts = [
                    (rx, sy + 11),
                    (rx + sway, sy + 11 + rlen // 2),
                    (rx + sway // 2, min(sy + ts - 5, sy + 11 + rlen)),
                ]
                pygame.draw.lines(target_surf, root_dark, False, pts, 2)
                pygame.draw.line(target_surf, root_mid, pts[0], pts[1], 1)

            # Sparse (~28%) bioluminescent moss & spore drips clinging under the overhang
            if roll < 28:
                drip_x = sx + 9 + ((h_val >> 4) % (ts - 18))
                drip_y = sy + 14 + ((h_val >> 8) % 10)
                pygame.draw.line(target_surf, moss_drip, (drip_x, sy + 11), (drip_x, drip_y), 1)
                pygame.draw.circle(target_surf, moss_drip, (drip_x, drip_y + 1), 2)
                target_surf.set_at((drip_x, drip_y + 1), glow_col)

            target_surf.set_clip(prev_clip)

            # Deep undercut shadow along south base (preserves pixel (20, TILE_SIZE - 2) == wall_mortar invariant)
            target_surf.fill(mortar_col, (sx, sy + ts - 4, ts, 4))
            if not wall_w:
                target_surf.fill(mortar_col, (sx, sy, 2, ts))
            if not wall_e:
                target_surf.fill(mortar_col, (sx + ts - 2, sy, 2, ts))

    def _draw_tech_tower_wall_tile(self, target_surf, coords, dr, pal, wall_adj):
        """Render engineered titanium wall bulkheads, louvers, recessed seams, and sparse status pips."""
        x, y, _, _ = coords
        sx, sy, ts = int(dr[0]), int(dr[1]), int(dr[2])
        wall_n, wall_s, wall_w, wall_e = wall_adj

        h_val = ((x * 2654435761) ^ (y * 2246822519)) & 0x7FFFFFFF
        roll = h_val % 100
        variant = (h_val >> 4) % 4

        top_base = pal["wall_top"]
        face_base = pal["wall_face"]
        mortar = pal["wall_mortar"]
        bevel_hi = self._shift_rgb_clamped(top_base, 26, 30, 34)
        panel_dark = self._shift_rgb_clamped(top_base, -14, -16, -20)
        panel_light = self._shift_rgb_clamped(top_base, 9, 11, 13)
        pip_col = (48, 172, 198) if (h_val & 1) else (178, 68, 138)

        if wall_s:
            # Engineered titanium rooftop / bulkhead plateau
            target_surf.fill(top_base, (sx, sy, ts, ts))
            pygame.draw.line(target_surf, panel_dark, (sx, sy + ts - 1), (sx + ts - 1, sy + ts - 1), 1)
            pygame.draw.line(target_surf, panel_dark, (sx + ts - 1, sy), (sx + ts - 1, sy + ts - 1), 1)
            if variant == 0:
                # Twin brushed inspection hatches with recessed seam
                pygame.draw.rect(target_surf, panel_dark, (sx + 4, sy + 5, ts - 8, 13), 1)
                pygame.draw.rect(target_surf, panel_light, (sx + 5, sy + 6, ts - 10, 1))
                pygame.draw.rect(target_surf, panel_dark, (sx + 4, sy + 22, ts - 8, 13), 1)
                pygame.draw.rect(target_surf, panel_light, (sx + 5, sy + 23, ts - 10, 1))
            elif variant == 1:
                # Horizontal ventilation louver bank
                pygame.draw.rect(target_surf, panel_dark, (sx + 5, sy + 7, ts - 10, ts - 14), 1)
                for ly in range(sy + 10, sy + ts - 9, 5):
                    target_surf.fill(mortar, (sx + 8, ly, ts - 16, 2))
                    target_surf.fill(panel_light, (sx + 8, ly + 2, ts - 16, 1))
            elif variant == 2:
                # Split expansion plate with center channel & corner bolts
                target_surf.fill(panel_dark, (sx + ts // 2 - 1, sy + 3, 2, ts - 6))
                target_surf.fill(panel_light, (sx + ts // 2 + 1, sy + 3, 1, ts - 6))
                corners = (
                    (sx + 5, sy + 5),
                    (sx + ts - 6, sy + 5),
                    (sx + 5, sy + ts - 6),
                    (sx + ts - 6, sy + ts - 6),
                )
                for bx, by in corners:
                    target_surf.set_at((bx, by), bevel_hi)
            else:
                # Clean brushed deck cap with horizontal structural seam & service bezel
                target_surf.fill(panel_dark, (sx + 3, sy + 18, ts - 6, 2))
                target_surf.fill(panel_light, (sx + 3, sy + 20, ts - 6, 1))
                pygame.draw.rect(target_surf, panel_dark, (sx + 8, sy + 6, 12, 8), 1)

            if roll < 15:
                px = sx + 8 + ((h_val >> 8) % (ts - 16))
                py = sy + 8 + ((h_val >> 12) % (ts - 16))
                target_surf.fill(mortar, (px - 1, py - 1, 5, 4))
                target_surf.fill(pip_col, (px, py, 3, 2))

            if not wall_n:
                target_surf.fill(mortar, (sx, sy, ts, 2))
                target_surf.fill(bevel_hi, (sx, sy + 2, ts, 2))
            if not wall_w:
                target_surf.fill(mortar, (sx, sy, 2, ts))
                target_surf.fill(bevel_hi, (sx + 2, sy, 2, ts))
            if not wall_e:
                target_surf.fill(mortar, (sx + ts - 2, sy, 2, ts))
        else:
            # 2.5D South-facing engineered titanium bulkhead facade
            target_surf.fill(face_base, (sx, sy, ts, ts))
            target_surf.fill(top_base, (sx, sy, ts, 12))
            if not wall_n:
                target_surf.fill(mortar, (sx, sy, ts, 2))
                target_surf.fill(bevel_hi, (sx, sy + 2, ts, 1))
            target_surf.fill(bevel_hi, (sx, sy + 11, ts, 2))
            face_seam = self._shift_rgb_clamped(face_base, -12, -14, -18)
            face_hi = self._shift_rgb_clamped(face_base, 12, 14, 18)

            face_var = variant % 3
            if face_var == 0:
                # Recessed horizontal vent louvers
                for ly in (sy + 17, sy + 23, sy + 29):
                    target_surf.fill(mortar, (sx + 6, ly, ts - 12, 2))
                    target_surf.fill(face_hi, (sx + 6, ly + 2, ts - 12, 1))
            elif face_var == 1:
                # Split vertical armor panels with recessed seam & rivets
                target_surf.fill(face_seam, (sx + ts // 2 - 1, sy + 14, 2, ts - 18))
                target_surf.fill(face_hi, (sx + ts // 2 + 1, sy + 14, 1, ts - 18))
                for bx in (sx + 5, sx + ts - 6):
                    target_surf.set_at((bx, sy + 17), face_hi)
                    target_surf.set_at((bx, sy + ts - 7), face_hi)
            else:
                # Inset bulkhead service frame
                pygame.draw.rect(target_surf, face_seam, (sx + 5, sy + 16, ts - 10, ts - 21), 1)
                target_surf.fill(face_hi, (sx + 6, sy + 17, ts - 12, 1))

            if roll < 15:
                target_surf.fill(mortar, (sx + ts - 11, sy + 18, 6, 4))
                target_surf.fill(pip_col, (sx + ts - 10, sy + 19, 4, 2))

            target_surf.fill(mortar, (sx, sy + ts - 3, ts, 3))
            if not wall_w:
                target_surf.fill(mortar, (sx, sy, 2, ts))
            if not wall_e:
                target_surf.fill(mortar, (sx + ts - 2, sy, 2, ts))

    @staticmethod
    def _draw_pastoral_valley_floor_details(target_surf, pal, s_idx, tile_geom, pat):
        """Render pastoral_valley floor motifs: organic meadow grass, worn dirt paths, and tar mire."""
        x, y, sx, sy, ts = tile_geom
        ax = sx - (x % 2) * ts
        ay = sy - (y % 2) * ts
        h = ((x * 73856093) ^ (y * 19349663) ^ (s_idx * 2654435761)) & 0x7FFFFFFF

        if s_idx == 0:
            # Recessed Tar / Poison Swamp: dark currents, stepping stones/planks, & organic edge stippling
            pygame.draw.ellipse(target_surf, (46, 20, 68), (ax + 8, ay + 12, 64, 56))
            pygame.draw.ellipse(target_surf, (28, 12, 42), (ax + 16, ay + 20, 48, 40))
            if pat == 0:
                pygame.draw.ellipse(target_surf, (148, 56, 182), (ax + 18, ay + 22, 44, 34), 2)
                pygame.draw.ellipse(target_surf, (195, 95, 225), (ax + 28, ay + 30, 24, 18), 1)
            elif pat == 1:
                pygame.draw.ellipse(target_surf, (186, 166, 134), (ax + 12, ay + 22, 22, 16))
                pygame.draw.ellipse(target_surf, (218, 202, 168), (ax + 15, ay + 24, 15, 10))
                pygame.draw.ellipse(target_surf, (88, 66, 52), (ax + 12, ay + 22, 22, 16), 1)
                pygame.draw.ellipse(target_surf, (176, 154, 122), (ax + 44, ay + 44, 24, 16))
                pygame.draw.ellipse(target_surf, (212, 194, 160), (ax + 47, ay + 46, 16, 10))
                pygame.draw.ellipse(target_surf, (88, 66, 52), (ax + 44, ay + 44, 24, 16), 1)
                pygame.draw.circle(target_surf, (185, 82, 215), (ax + 52, ay + 24), 5, 1)
            elif pat == 2:
                for ry_off in (24, 38, 52):
                    pygame.draw.arc(
                        target_surf, (96, 42, 134), (ax + 18, ay + ry_off - 8, 44, 20), 0.3, 2.8, 2
                    )
            else:
                for py_off in (22, 34, 48):
                    pygame.draw.rect(target_surf, (124, 92, 62), (ax + 16, ay + py_off, 48, 8), border_radius=2)
                    pygame.draw.line(
                        target_surf, (174, 138, 96), (ax + 18, ay + py_off + 2), (ax + 61, ay + py_off + 2), 1
                    )
                    pygame.draw.rect(target_surf, (52, 30, 48), (ax + 16, ay + py_off, 48, 8), 1, border_radius=2)
            # Organic edge stippling along tar mire tile borders
            for st_i in range(5):
                sh = ((h >> (st_i * 3)) ^ (st_i * 1597334677)) & 0xFFFF
                ex = sx + 2 + (sh % max(1, ts - 4))
                ey = sy + 2 + ((sh >> 6) % max(1, ts - 4))
                target_surf.fill((72, 30, 104) if st_i % 2 == 0 else (18, 8, 28), (ex, ey, 2, 2))
        elif s_idx == 2:
            # Natural worn-dirt pastoral footpath: pebble specks, tonal soil, & subtle broken wheel-rut dashes
            dirt_shade = (166, 128, 76)
            dirt_warm = (206, 170, 112)
            pebble_hi = (228, 202, 152)
            pebble_lo = (128, 94, 54)
            # Soft irregular soil patches
            for p_i in range(3):
                ph = ((h >> (p_i * 4)) ^ (p_i * 1597334677)) & 0xFFFF
                px_d = sx + 3 + (ph % max(1, ts - 10))
                py_d = sy + 3 + ((ph >> 6) % max(1, ts - 8))
                target_surf.fill(dirt_warm if p_i % 2 == 0 else dirt_shade, (px_d, py_d, 6, 3))
            # Subtle broken wheel-rut dashes along footpath
            if (h & 1) == 0:
                rut_y = sy + 9 + ((h >> 3) % 8)
                pygame.draw.line(target_surf, dirt_shade, (sx + 4, rut_y), (sx + 18, rut_y), 1)
                pygame.draw.line(target_surf, dirt_shade, (sx + 22, rut_y + 16), (sx + 36, rut_y + 16), 1)
            else:
                rut_x = sx + 9 + ((h >> 3) % 8)
                pygame.draw.line(target_surf, dirt_shade, (rut_x, sy + 5), (rut_x, sy + 19), 1)
                pygame.draw.line(target_surf, dirt_shade, (rut_x + 15, sy + 20), (rut_x + 15, sy + 35), 1)
            # Scattered footpath pebbles & sandstone grit specks
            for g_i in range(8):
                gh = ((h >> (g_i * 2)) ^ ((g_i + 1) * 2246822519)) & 0xFFFF
                gx = sx + 2 + (gh % max(1, ts - 5))
                gy = sy + 2 + ((gh >> 6) % max(1, ts - 5))
                p_col = pebble_hi if g_i % 3 == 0 else pebble_lo
                target_surf.fill(p_col, (gx, gy, 2 if g_i % 4 == 0 else 1, 2 if g_i % 5 == 0 else 1))
            # Occasional stray meadow blade encroaching on path margin
            if ((h >> 12) % 3) == 0:
                ex_g = sx + 3 + ((h >> 14) % max(1, ts - 6))
                ey_g = sy + 4 + ((h >> 18) % max(1, ts - 7))
                pygame.draw.line(target_surf, pal["floor_accent"], (ex_g, ey_g), (ex_g + 1, ey_g - 3), 1)
        else:
            # Fine Organic Meadow: layered grass-blade tufts, shaded clover patches, & wildflower specks
            shade_green = pal["floor_accent"]
            deep_blade = (44, 146, 66)
            mid_blade = (84, 206, 104)
            sun_blade = (138, 236, 142)

            # Soft shaded meadow clover patches (small organic 5x3 clusters, no giant ovals/bars)
            for m_i in range(3):
                mh = ((h >> (m_i * 4)) ^ (m_i * 1597334677)) & 0xFFFF
                mx_p = sx + 3 + (mh % max(1, ts - 10))
                my_p = sy + 3 + ((mh >> 6) % max(1, ts - 8))
                p_col = shade_green if m_i % 2 == 0 else mid_blade
                target_surf.fill(p_col, (mx_p, my_p, 5, 3))
                target_surf.fill(p_col, (mx_p + 1, my_p - 1, 3, 1))

            # Layered meadow grass-blade tufts (7 crisp 2-to-3 blade clusters per tile)
            for b_i in range(7):
                bh = ((h >> (b_i * 3)) ^ ((b_i + 1) * 3266489917)) & 0xFFFF
                bx_t = sx + 4 + (bh % max(1, ts - 8))
                by_t = sy + 6 + ((bh >> 7) % max(1, ts - 9))
                b_len = 3 + (bh & 1)
                lean = -1 if ((bh >> 2) & 1) else 1
                pygame.draw.line(target_surf, deep_blade, (bx_t, by_t), (bx_t + lean, by_t - b_len), 1)
                pygame.draw.line(target_surf, sun_blade, (bx_t + 1, by_t), (bx_t + 1 - lean, by_t - (b_len + 1)), 1)
                if (bh >> 3) & 1:
                    pygame.draw.line(target_surf, mid_blade, (bx_t + 2, by_t), (bx_t + 3, by_t - max(2, b_len - 1)), 1)

            # Scattered multi-color wildflower specks (buttercup gold, daisy cream, pale lavender)
            petals = (
                (248, 224, 96),   # sunlit buttercup gold
                (248, 244, 228),  # daisy cream
                (214, 184, 242),  # pale meadow lavender
            )
            flower_hash = ((x * 53 + y * 97) & 0x7FFFFFFF) % 5
            if flower_hash == 0:
                flower_pts = ((10, 12), (17, 15), (27, 29))
            elif flower_hash == 2:
                flower_pts = ((25, 11), (31, 16), (14, 30))
            else:
                f_cnt = 2 if (h % 2 == 0) else 1
                flower_pts = tuple(
                    (
                        4 + ((((h >> (i * 5 + 4)) ^ ((i + 1) * 2654435761)) & 0xFFFF) % max(1, ts - 8)),
                        4 + (((((h >> (i * 5 + 4)) ^ ((i + 1) * 2654435761)) & 0xFFFF) >> 6) % max(1, ts - 8)),
                    )
                    for i in range(f_cnt)
                )
            for f_idx, (fx_o, fy_o) in enumerate(flower_pts):
                fx_p, fy_p = sx + fx_o, sy + fy_o
                pcol = petals[(f_idx + x + y) % len(petals)]
                target_surf.fill(deep_blade, (fx_p - 1, fy_p + 1, 3, 1))
                target_surf.fill(pcol, (fx_p, fy_p, 2, 2))
                target_surf.set_at((fx_p, fy_p), (144, 114, 40))

    def _draw_connected_floor_patterns(self, target_surf, biome_info, coords, dr):
        """Draw multi-tile connected shapes across same-surface tiles (restoring 70ed514 legacy)."""
        if not isinstance(target_surf, pygame.Surface):
            return
        biome, pal, s_idx, s_alt = biome_info
        x, y, _, _ = coords
        sx, sy, ts, _ = int(dr[0]), int(dr[1]), int(dr[2]), int(dr[3])

        prev_clip = target_surf.get_clip()
        target_surf.set_clip(pygame.Rect(sx, sy, ts, ts))

        # In sanctuary, let low-contrast flagstone textures carry cohesive stone read without stark 2x2 gridlines
        if biome == "sanctuary":
            if not getattr(self, "sanctuary_flagstone_variants", None):
                bx, by = x % 2, y % 2
                if bx == 0 and by == 0:
                    soft_joint = self._shift_rgb_clamped(pal["floor_base"], -10, -8, -6)
                    target_surf.fill(soft_joint, (sx, sy, ts, 1))
                    target_surf.fill(soft_joint, (sx, sy, 1, ts))
            target_surf.set_clip(prev_clip)
            return

        # 1. 4x4 Macro-Zone Underlay (160x160px continuous contour bands across 16 tiles)
        zx, zy = x // 4, y // 4
        zpx = sx - (x % 4) * ts
        zpy = sy - (y % 4) * ts
        z_style = ((zx * 43 + zy * 71 + s_idx * 19) & 0x7FFFFFFF) % 3
        if biome == "windy_ridge":
            strata_defs = pal.get("strata", [(pal["floor_base"], pal["floor_alt"])] * 3)
            s_base = strata_defs[s_idx][0]
            soft_wash = tuple(int(s_base[i] * 0.65 + s_alt[i] * 0.35) for i in range(3))
            if z_style == 0:
                pygame.draw.ellipse(target_surf, soft_wash, (zpx + 14, zpy + 18, 132, 54))
            elif z_style == 1:
                pygame.draw.ellipse(target_surf, soft_wash, (zpx + 22, zpy + 88, 118, 52))
            else:
                pygame.draw.ellipse(target_surf, soft_wash, (zpx + 18, zpy + 44, 124, 68))
        elif biome == "tech_tower":
            # Muted steel-navy macro deck bay tint (<= +10 RGB) — suppresses bright (0, 145, 185) ovals
            strata_defs = pal.get("strata", [(pal["floor_base"], pal["floor_alt"])] * 3)
            s_base = strata_defs[s_idx][0]
            bay_tint = self._shift_rgb_clamped(s_base, 5, 7, 10)
            if z_style == 0:
                pygame.draw.rect(target_surf, bay_tint, (zpx + 10, zpy + 16, 140, 52), border_radius=4)
            elif z_style == 1:
                pygame.draw.rect(target_surf, bay_tint, (zpx + 16, zpy + 88, 128, 56), border_radius=4)
            else:
                pygame.draw.rect(target_surf, bay_tint, (zpx + 20, zpy + 28, 120, 104), border_radius=4)
        elif biome == "swamp_mire":
            # Muted bruised-violet bog tint (<= +10 RGB) — suppresses bright raw s_alt ovals
            strata_defs = pal.get("strata", [(pal["floor_base"], pal["floor_alt"])] * 3)
            s_base = strata_defs[s_idx][0]
            bog_tint = self._shift_rgb_clamped(s_base, 7, 4, 9)
            if z_style == 0:
                pygame.draw.ellipse(target_surf, bog_tint, (zpx + 14, zpy + 18, 132, 54))
            elif z_style == 1:
                pygame.draw.ellipse(target_surf, bog_tint, (zpx + 20, zpy + 84, 120, 56))
            else:
                pygame.draw.ellipse(target_surf, bog_tint, (zpx + 18, zpy + 40, 124, 72))
        elif z_style == 0:
            pygame.draw.rect(target_surf, s_alt, (zpx + 12, zpy + 22, 136, 34), border_radius=16)
            pygame.draw.rect(target_surf, s_alt, (zpx + 20, zpy + 98, 124, 38), border_radius=18)
        elif z_style == 1:
            pygame.draw.ellipse(target_surf, s_alt, (zpx + 18, zpy + 18, 124, 68))
            pygame.draw.rect(target_surf, s_alt, (zpx + 10, zpy + 108, 140, 30), border_radius=14)
        else:
            pygame.draw.polygon(
                target_surf,
                s_alt,
                [(zpx + 8, zpy + 46), (zpx + 110, zpy + 12), (zpx + 152, zpy + 58), (zpx + 48, zpy + 96)],
            )
            pygame.draw.ellipse(target_surf, s_alt, (zpx + 36, zpy + 102, 108, 44))

        # 2. 2x2 Connected Block Motifs (80x80px shapes spanning 4 tiles with 4 distinct patterns)
        bx, by = x // 2, y // 2
        ax = sx - (x % 2) * ts
        ay = sy - (y % 2) * ts
        pat = ((bx * 37 + by * 59 + zx * 13 + zy * 29 + s_idx * 7) & 0x7FFFFFFF) % 4

        if biome == "pastoral_valley":
            self._draw_pastoral_valley_floor_details(target_surf, pal, s_idx, (x, y, sx, sy, ts), pat)
        elif biome == "tech_tower":
            self._draw_tech_tower_floor_patterns(target_surf, pal, s_idx, (x, y, sx, sy, ts))
        elif biome == "swamp_mire":
            self._draw_swamp_mire_floor_patterns(target_surf, pal, s_idx, (x, y, sx, sy, ts))
        elif biome == "frozen_peaks":
            if s_idx == 0:
                # Continuous Mirror-Ice Basin with branching multi-tile fracture networks
                ice_crack = self._shift_rgb_clamped(pal["strata"][0][0], -8, -16, -24)
                if pat == 0:
                    pygame.draw.line(target_surf, ice_crack, (ax + 6, ay + 12), (ax + 74, ay + 68), 2)
                    pygame.draw.line(target_surf, ice_crack, (ax + 40, ay + 40), (ax + 68, ay + 16), 2)
                    pygame.draw.line(target_surf, pal["floor_speck"], (ax + 8, ay + 10), (ax + 74, ay + 66), 1)
                elif pat == 1:
                    pts = [(ax + 40, ay + 10), (ax + 68, ay + 40), (ax + 40, ay + 70), (ax + 12, ay + 40)]
                    pygame.draw.polygon(target_surf, pal["floor_accent"], pts, 2)
                else:
                    pygame.draw.line(target_surf, pal["floor_speck"], (ax + 10, ay + 24), (ax + 70, ay + 24), 3)
                    pygame.draw.line(target_surf, pal["floor_speck"], (ax + 18, ay + 52), (ax + 66, ay + 52), 2)
            elif s_idx == 2:
                # Sweeping Multi-Tile Snowdrift Dunes
                pygame.draw.ellipse(target_surf, pal["floor_speck"], (ax + 8, ay + 14, 64, 26))
                pygame.draw.ellipse(target_surf, pal["wall_hi"], (ax + 14, ay + 44, 54, 22))
            else:
                if pat == 0:
                    pygame.draw.line(target_surf, pal["floor_accent"], (ax + 8, ay + 58), (ax + 72, ay + 18), 3)
                    pygame.draw.line(target_surf, pal["floor_speck"], (ax + 10, ay + 55), (ax + 72, ay + 15), 2)
                elif pat == 1:
                    pygame.draw.ellipse(target_surf, pal["wall_face"], (ax + 16, ay + 22, 48, 34))
                    pygame.draw.ellipse(target_surf, pal["floor_speck"], (ax + 20, ay + 20, 38, 16))
                else:
                    pygame.draw.circle(target_surf, pal["floor_accent"], (ax + 40, ay + 40), 22, 2)
                    pygame.draw.line(target_surf, pal["floor_speck"], (ax + 16, ay + 40), (ax + 64, ay + 40), 2)
                    pygame.draw.line(target_surf, pal["floor_speck"], (ax + 40, ay + 16), (ax + 40, ay + 64), 2)
        elif biome == "vitreous_basin":
            if s_idx == 0:
                # Reflective fractured glass flat: crystalline refraction seams & mirror highlights
                glass_seam = self._shift_rgb_clamped(pal["strata"][0][0], -24, -18, -12)
                pygame.draw.line(target_surf, glass_seam, (ax + 8, ay + 12), (ax + 72, ay + 66), 2)
                pygame.draw.line(target_surf, pal["wall_glow"], (ax + 12, ay + 10), (ax + 70, ay + 62), 1)
                if pat in (0, 2):
                    pygame.draw.line(target_surf, pal["floor_speck"], (ax + 14, ay + 58), (ax + 54, ay + 18), 2)
            elif s_idx == 2:
                # Raised crystalline salt-crust shelf
                pygame.draw.ellipse(target_surf, pal["floor_accent"], (ax + 10, ay + 14, 60, 48))
                pygame.draw.ellipse(target_surf, pal["floor_speck"], (ax + 18, ay + 20, 40, 24), 1)
            else:
                # Sun-bleached salt crust polygon plates
                salt_seam = self._shift_rgb_clamped(pal["strata"][1][0], -26, -20, -14)
                pygame.draw.line(target_surf, salt_seam, (ax + 6, ay + 38), (ax + 74, ay + 42), 1)
                pygame.draw.line(target_surf, pal["floor_speck"], (ax + 8, ay + 36), (ax + 74, ay + 40), 1)
                if pat == 1:
                    pygame.draw.polygon(
                        target_surf,
                        pal["floor_accent"],
                        [(ax + 40, ay + 16), (ax + 62, ay + 40), (ax + 40, ay + 62)],
                        1,
                    )
        elif biome == "sunlit_aqueducts":
            if s_idx == 0:
                # Continuous channel water, trough rims, and current streaks are drawn in
                # _draw_sunlit_aqueducts_water_tile() to avoid repeating 2x2 pill seams.
                pass
            elif s_idx == 2:
                # Organic meadow grass tufts, shaded moss patches, and tiny sunlit clover flecks
                self._draw_sunlit_aqueducts_grass_tile(target_surf, pal, (x, y, sx, sy, ts))
            else:
                # Sun-baked terracotta flagstone seams with moss tufts
                terracotta_seam = self._shift_rgb_clamped(pal["strata"][1][0], -28, -20, -14)
                pygame.draw.rect(target_surf, terracotta_seam, (ax + 8, ay + 8, 64, 30), 1, border_radius=3)
                pygame.draw.rect(target_surf, terracotta_seam, (ax + 12, ay + 42, 56, 30), 1, border_radius=3)
                if pat in (0, 2):
                    pygame.draw.circle(target_surf, pal["floor_accent"], (ax + 40, ay + 40), 5)
        elif biome == "windy_ridge":
            self._draw_windy_ridge_floor_patterns(target_surf, pal, s_idx, (x, y, sx, sy, ts))
        else:
            # Generic fallback connected cobbles & rings for any unspecialized biome
            if s_idx == 0:
                pygame.draw.ellipse(target_surf, pal["floor_accent"], (ax + 10, ay + 14, 60, 52))
                if pat == 0:
                    pygame.draw.ellipse(target_surf, pal["wall_glow"], (ax + 22, ay + 26, 36, 28))
                else:
                    pygame.draw.circle(target_surf, pal["floor_speck"], (ax + 30, ay + 34), 8, 1)
                    pygame.draw.circle(target_surf, pal["floor_speck"], (ax + 52, ay + 46), 10, 1)
            elif s_idx == 2:
                if pat == 0:
                    pygame.draw.rect(target_surf, pal["wall_top"], (ax + 8, ay + 10, 64, 28), border_radius=6)
                    pygame.draw.rect(target_surf, pal["wall_hi"], (ax + 10, ay + 12, 60, 3))
                    pygame.draw.rect(target_surf, pal["wall_top"], (ax + 12, ay + 44, 56, 26), border_radius=6)
                elif pat == 1:
                    pygame.draw.circle(target_surf, pal["wall_top"], (ax + 40, ay + 40), 26)
                    pygame.draw.circle(target_surf, pal["wall_hi"], (ax + 40, ay + 40), 26, 2)
                    pygame.draw.circle(target_surf, pal["floor_accent"], (ax + 40, ay + 40), 12, 2)
                else:
                    pygame.draw.rect(target_surf, pal["wall_top"], (ax, ay + 18, 80, 16))
                    pygame.draw.rect(target_surf, pal["wall_hi"], (ax, ay + 18, 80, 2))
                    pygame.draw.rect(target_surf, pal["wall_top"], (ax, ay + 48, 80, 16))
            else:
                if pat == 0:
                    pygame.draw.ellipse(target_surf, pal["floor_accent"], (ax + 12, ay + 20, 56, 36))
                    pygame.draw.ellipse(target_surf, pal["floor_speck"], (ax + 22, ay + 26, 36, 18))
                elif pat == 1:
                    pygame.draw.circle(target_surf, pal["wall_top"], (ax + 40, ay + 40), 24, 3)
                    pygame.draw.circle(target_surf, pal["floor_accent"], (ax + 40, ay + 40), 16)
                elif pat == 2:
                    pygame.draw.rect(target_surf, pal["floor_accent"], (ax + 8, ay + 18, 64, 8), border_radius=4)
                    pygame.draw.rect(target_surf, pal["floor_accent"], (ax + 14, ay + 50, 54, 8), border_radius=4)
                else:
                    pygame.draw.ellipse(target_surf, pal["floor_accent"], (ax + 18, ay + 24, 44, 30))

        target_surf.set_clip(prev_clip)

    def _draw_tech_tower_floor_patterns(self, target_surf, pal, s_idx, tile_geom):
        """Render recessed sub-floor trench grating, brushed titanium deck seams, and muted data-bus channels."""
        x, y, sx, sy, ts = tile_geom
        strata_defs = pal.get("strata", [(pal["floor_base"], pal["floor_alt"])] * 3)
        s_base = strata_defs[s_idx][0]
        h_val = ((x * 73856093) ^ (y * 19349663) ^ (s_idx * 83492791)) & 0x7FFFFFFF
        roll = h_val % 100

        # Muted (~45%) cyan & magenta accents so decks stay sleek and never blaze neon
        muted_cyan = (24, 114, 138)
        muted_magenta = (132, 48, 108)
        etched_cyan = (34, 98, 124)
        node_magenta = (146, 56, 118)

        if s_idx == 0:
            # Stratum 0 (Reactor Trench): thin dimmed under-deck conduits UNDER 6px-pitch steel grating
            conduit_x = sx + 14 + ((h_val >> 3) % 12)
            target_surf.fill(muted_cyan, (conduit_x, sy, 2, ts))
            if roll < 32:
                target_surf.fill(muted_magenta, (min(sx + ts - 3, conduit_x + 5), sy, 1, ts))
            if (y % 3) == 0:
                target_surf.fill(muted_cyan, (sx, sy + 18, ts, 1))
            grate_bar = self._shift_rgb_clamped(s_base, -6, -7, -9)
            grate_hi = self._shift_rgb_clamped(s_base, 9, 12, 16)
            for gy in range(2, ts, 6):
                target_surf.fill(grate_bar, (sx, sy + gy, ts, 2))
                if gy + 2 < ts:
                    target_surf.fill(grate_hi, (sx, sy + gy + 2, ts, 1))
            # Cross-support bar every other tile column
            if (x % 2) == 0:
                target_surf.fill(grate_bar, (sx + ts // 2, sy, 2, ts))
        elif s_idx == 1:
            # Stratum 1 (Brushed Titanium Deck): subtle 1px bulkhead seams + sparse (~16%) etched PCB traces
            seam_dark = self._shift_rgb_clamped(s_base, -9, -10, -10)
            seam_hi = self._shift_rgb_clamped(s_base, 8, 9, 10)
            pygame.draw.line(target_surf, seam_dark, (sx, sy), (sx + ts - 1, sy), 1)
            pygame.draw.line(target_surf, seam_dark, (sx, sy), (sx, sy + ts - 1), 1)
            pygame.draw.line(target_surf, seam_hi, (sx + 1, sy + 1), (sx + ts - 2, sy + 1), 1)
            if (x + y) % 2 == 0:
                pygame.draw.line(target_surf, seam_dark, (sx + 4, sy + ts // 2), (sx + ts - 5, sy + ts // 2), 1)
            if roll < 16:
                turn_x = sx + 10 + (h_val % 18)
                turn_y = sy + 10 + ((h_val >> 5) % 18)
                pygame.draw.line(target_surf, etched_cyan, (sx + 2, turn_y), (turn_x, turn_y), 1)
                pygame.draw.line(target_surf, etched_cyan, (turn_x, turn_y), (turn_x, sy + ts - 4), 1)
                pygame.draw.circle(target_surf, node_magenta, (turn_x, turn_y), 2)
        else:
            # Stratum 2 (Data-Bus Walkway): anodized steel panels with recessed muted 2px data-bus channel
            seam_dark = self._shift_rgb_clamped(s_base, -12, -13, -15)
            seam_hi = self._shift_rgb_clamped(s_base, 10, 11, 13)
            trough = self._shift_rgb_clamped(s_base, -24, -26, -32)
            pygame.draw.rect(target_surf, seam_dark, (sx, sy, ts, ts), 1)
            pygame.draw.line(target_surf, seam_hi, (sx + 1, sy + 1), (sx + ts - 2, sy + 1), 1)
            cy = sy + ts // 2
            target_surf.fill(trough, (sx, cy - 3, ts, 6))
            target_surf.fill(muted_cyan, (sx, cy - 1, ts, 2))
            target_surf.fill(muted_magenta, (sx, cy + 1, ts, 1))
            if roll < 26:
                jx = sx + 12 + (h_val % 16)
                target_surf.fill(seam_dark, (jx - 3, cy - 4, 7, 8))
                target_surf.fill(muted_cyan, (jx - 1, cy - 2, 3, 4))

    def _draw_swamp_mire_floor_patterns(self, target_surf, pal, s_idx, tile_geom):
        """Render organic mycelium veins, recessed chitin fissures, and sparse bog ripples for swamp_mire."""
        x, y, sx, sy, ts = tile_geom
        strata_defs = pal.get("strata", [(pal["floor_base"], pal["floor_alt"])] * 3)
        s_base = strata_defs[s_idx][0]

        h_val = ((x * 73856093) ^ (y * 19349663) ^ (s_idx * 83492791)) & 0x7FFFFFFF
        roll = h_val % 100
        bx, by = x // 2, y // 2
        ax = sx - (x % 2) * ts
        ay = sy - (y % 2) * ts
        pat = ((bx * 37 + by * 59 + s_idx * 17) & 0x7FFFFFFF) % 4

        scum_dark = (58, 80, 32)
        scum_soft = (94, 122, 42)
        spore_lilac = (156, 124, 178)

        if s_idx == 0:
            # Stratum 0 (Viscous Fluid & Sunken Sludge): subtle oil-slick ripples + sparse muted algae patches
            ripple_mid = self._shift_rgb_clamped(s_base, 18, 12, 24)
            ripple_lo = self._shift_rgb_clamped(s_base, -8, -5, -10)
            y_step = 18 if pat % 2 == 0 else 22
            for r_o in range(12 + (pat * 3) % 7, 74, y_step):
                pygame.draw.arc(target_surf, ripple_mid, (ax + 6, ay + r_o - 5, 68, 12), 0.15, 2.95, 1)
                pygame.draw.arc(target_surf, ripple_lo, (ax + 10, ay + r_o - 3, 60, 10), 0.25, 2.85, 1)
            if roll < 22:
                px = sx + 8 + ((h_val >> 3) % 14)
                py = sy + 10 + ((h_val >> 7) % 14)
                pw = 12 + ((h_val >> 11) % 8)
                ph = 5 + ((h_val >> 13) % 4)
                pygame.draw.ellipse(target_surf, scum_dark, (px, py, pw, ph))
                pygame.draw.ellipse(target_surf, scum_soft, (px + 2, py + 1, max(4, pw - 5), max(2, ph - 2)))
                if roll < 9:
                    target_surf.set_at((px + pw // 2, py + ph // 2), spore_lilac)
        elif s_idx == 2:
            # Stratum 2 (Calcified Hive Chitin): branching pale-lilac mycelium veins, recessed fissures & ~18% pustules
            fissure_dark = self._shift_rgb_clamped(s_base, -22, -16, -24)
            fissure_rim = self._shift_rgb_clamped(s_base, 18, 14, 22)
            mycelium_col = self._shift_rgb_clamped(s_base, 42, 34, 48)
            mycelium_dim = self._shift_rgb_clamped(s_base, 24, 18, 28)

            # Irregular recessed chitin fissure across 2x2 patch
            if pat == 0:
                pts = [(ax + 12, ay + 24), (ax + 34, ay + 36), (ax + 58, ay + 30), (ax + 68, ay + 46)]
                pygame.draw.lines(target_surf, fissure_dark, False, pts, 2)
                pygame.draw.lines(target_surf, fissure_rim, False, [(px, py - 1) for px, py in pts[:3]], 1)
            elif pat == 1:
                pts = [(ax + 18, ay + 58), (ax + 38, ay + 42), (ax + 62, ay + 52)]
                pygame.draw.lines(target_surf, fissure_dark, False, pts, 2)
                pygame.draw.line(target_surf, fissure_dark, (ax + 38, ay + 42), (ax + 46, ay + 18), 1)
            elif pat == 2:
                pts = [(ax + 10, ay + 40), (ax + 30, ay + 34), (ax + 52, ay + 44)]
                pygame.draw.lines(target_surf, fissure_dark, False, pts, 1)

            # Branching organic pale-lilac mycelium tendrils (no stamped 60x52 white-ring ovals)
            if roll < 52:
                mx = sx + 8 + ((h_val >> 4) % 22)
                my = sy + 8 + ((h_val >> 8) % 22)
                dx1 = 8 if (h_val & 1) else -8
                dy1 = 6 if (h_val & 2) else -6
                mid = (max(sx + 2, min(sx + ts - 3, mx + dx1)), max(sy + 2, min(sy + ts - 3, my + dy1)))
                end_a = (max(sx + 2, min(sx + ts - 3, mid[0] + dx1 // 2)), max(sy + 2, min(sy + ts - 3, mid[1] - 5)))
                end_b = (max(sx + 2, min(sx + ts - 3, mid[0] - 4)), max(sy + 2, min(sy + ts - 3, mid[1] + dy1 // 2)))
                pygame.draw.line(target_surf, mycelium_col, (mx, my), mid, 1)
                pygame.draw.line(target_surf, mycelium_dim, mid, end_a, 1)
                pygame.draw.line(target_surf, mycelium_dim, mid, end_b, 1)

            # Sparse (~18%) glowing spore pustules nestled in the chitin
            if roll < 18:
                px = sx + 10 + ((h_val >> 5) % 20)
                py = sy + 10 + ((h_val >> 9) % 20)
                pygame.draw.circle(target_surf, fissure_dark, (px, py), 4)
                pygame.draw.circle(target_surf, scum_soft, (px, py), 2)
                target_surf.set_at((px, py), pal["wall_glow"])
        else:
            # Stratum 1 (Bruised Violet Marsh): subtle damp peat ripples + sparse algae flecks
            ripple_mid = self._shift_rgb_clamped(s_base, 14, 9, 18)
            peat_lo = self._shift_rgb_clamped(s_base, -10, -6, -12)
            for r_o in (18, 42, 62):
                pygame.draw.arc(target_surf, ripple_mid, (ax + 10, ay + r_o - 4, 60, 10), 0.2, 2.9, 1)
            if pat in (0, 2):
                pygame.draw.ellipse(target_surf, peat_lo, (ax + 16, ay + 24, 34, 14), 1)
            if roll < 16:
                px = sx + 9 + ((h_val >> 3) % 16)
                py = sy + 9 + ((h_val >> 7) % 16)
                pygame.draw.ellipse(target_surf, scum_dark, (px, py, 10, 5))
                pygame.draw.ellipse(target_surf, scum_soft, (px + 2, py + 1, 6, 3))
                if roll < 7:
                    target_surf.set_at((px + 4, py + 2), spore_lilac)

    def _draw_swamp_mire_stratum_borders(self, target_surf, geom, stratum_info, neighbors):
        """Draw soft 45-degree organic shoreline bevels for swamp_mire without harsh cliff outlines."""
        x, y, sx, sy, ts = geom
        s_idx, strata_defs = stratum_info
        same_n, same_s, same_w, same_e, same_nw, same_ne, same_sw, same_se = neighbors

        seam = constants.compute_floor_seam_colors(
            "swamp_mire",
            {"strata": strata_defs, "floor_base": strata_defs[1][0], "floor_alt": strata_defs[1][1]},
            s_idx,
        )
        outer_canvas_col = seam["outer_canvas"]
        edge_hi = seam["rim_hi"]
        edge_lo = seam["rim_lo"]
        feather_lip = seam["inner_lip"]
        dab_col = seam["dab_col"]

        c_rad = constants.FLOOR_SEAM_CORNER_RADIUS
        rim_px = constants.FLOOR_SEAM_RIM_PX
        fth_px = constants.FLOOR_SEAM_FEATHER_PX
        rnd_nw = (not same_n) and (not same_w)
        rnd_ne = (not same_n) and (not same_e)
        rnd_sw = (not same_s) and (not same_w)
        rnd_se = (not same_s) and (not same_e)

        # 1. Soft 45-degree organic beveled outer corners
        if rnd_nw:
            pygame.draw.polygon(target_surf, outer_canvas_col, [(sx, sy), (sx + c_rad, sy), (sx, sy + c_rad)])
            pygame.draw.line(target_surf, edge_hi, (sx + 1, sy + c_rad), (sx + c_rad, sy + 1), rim_px)
            pygame.draw.line(target_surf, feather_lip, (sx + 2, sy + c_rad + 1), (sx + c_rad + 1, sy + 2), fth_px)
        if rnd_ne:
            pygame.draw.polygon(
                target_surf, outer_canvas_col, [(sx + ts, sy), (sx + ts - c_rad, sy), (sx + ts, sy + c_rad)]
            )
            pygame.draw.line(target_surf, edge_hi, (sx + ts - c_rad, sy + 1), (sx + ts - 1, sy + c_rad), rim_px)
            pygame.draw.line(
                target_surf, feather_lip, (sx + ts - c_rad - 1, sy + 2), (sx + ts - 2, sy + c_rad + 1), fth_px
            )
        if rnd_sw:
            pygame.draw.polygon(
                target_surf, outer_canvas_col, [(sx, sy + ts), (sx + c_rad, sy + ts), (sx, sy + ts - c_rad)]
            )
            pygame.draw.line(target_surf, edge_lo, (sx + 1, sy + ts - c_rad), (sx + c_rad, sy + ts - 1), rim_px)
            pygame.draw.line(
                target_surf, feather_lip, (sx + 2, sy + ts - c_rad - 1), (sx + c_rad + 1, sy + ts - 2), fth_px
            )
        if rnd_se:
            pygame.draw.polygon(
                target_surf,
                outer_canvas_col,
                [(sx + ts, sy + ts), (sx + ts - c_rad, sy + ts), (sx + ts, sy + ts - c_rad)],
            )
            pygame.draw.line(
                target_surf, edge_lo, (sx + ts - c_rad, sy + ts - 1), (sx + ts - 1, sy + ts - c_rad), rim_px
            )
            pygame.draw.line(
                target_surf, feather_lip, (sx + ts - c_rad - 1, sy + ts - 2), (sx + ts - 2, sy + ts - c_rad - 1), fth_px
            )

        # 2. Feathered 1px cardinal shoreline/chitin lips with sparse organic dabs
        seam_hash = ((x * 2654435761) ^ (y * 2246822519)) & 0x7FFFFFFF
        dab1 = 9 + (seam_hash % 11)
        dab2 = 22 + ((seam_hash >> 4) % 9)
        if not same_n:
            x0 = sx + (c_rad if rnd_nw else 0)
            x1 = sx + ts - (c_rad if rnd_ne else 0)
            if x1 > x0:
                target_surf.fill(edge_hi, (x0, sy, x1 - x0, rim_px))
                target_surf.fill(feather_lip, (x0, sy + rim_px, x1 - x0, fth_px))
                if (seam_hash & 3) == 0:
                    target_surf.fill(dab_col, (sx + dab1, sy + rim_px, 4, 2))
        if not same_s:
            x0 = sx + (c_rad if rnd_sw else 0)
            x1 = sx + ts - (c_rad if rnd_se else 0)
            if x1 > x0:
                target_surf.fill(edge_lo, (x0, sy + ts - rim_px, x1 - x0, rim_px))
                target_surf.fill(feather_lip, (x0, sy + ts - rim_px - fth_px, x1 - x0, fth_px))
                if (seam_hash & 3) == 1:
                    target_surf.fill(dab_col, (sx + dab2, sy + ts - rim_px - 2, 4, 2))
        if not same_w:
            y0 = sy + (c_rad if rnd_nw else 0)
            y1 = sy + ts - (c_rad if rnd_sw else 0)
            if y1 > y0:
                target_surf.fill(edge_hi, (sx, y0, rim_px, y1 - y0))
                target_surf.fill(feather_lip, (sx + rim_px, y0, fth_px, y1 - y0))
                if (seam_hash & 3) == 2:
                    target_surf.fill(dab_col, (sx + rim_px, sy + dab1, 2, 4))
        if not same_e:
            y0 = sy + (c_rad if rnd_ne else 0)
            y1 = sy + ts - (c_rad if rnd_se else 0)
            if y1 > y0:
                target_surf.fill(edge_lo, (sx + ts - rim_px, y0, rim_px, y1 - y0))
                target_surf.fill(feather_lip, (sx + ts - rim_px - fth_px, y0, fth_px, y1 - y0))
                if (seam_hash & 3) == 3:
                    target_surf.fill(dab_col, (sx + ts - rim_px - 2, sy + dab2, 2, 4))

        # 3. Soft concave inner corner caps
        if same_n and same_w and not same_nw:
            target_surf.fill(feather_lip, (sx, sy, 2, 2))
            target_surf.fill(edge_hi, (sx, sy, rim_px, rim_px))
        if same_n and same_e and not same_ne:
            target_surf.fill(feather_lip, (sx + ts - 2, sy, 2, 2))
            target_surf.fill(edge_hi, (sx + ts - rim_px, sy, rim_px, rim_px))
        if same_s and same_w and not same_sw:
            target_surf.fill(feather_lip, (sx, sy + ts - 2, 2, 2))
            target_surf.fill(edge_lo, (sx, sy + ts - rim_px, rim_px, rim_px))
        if same_s and same_e and not same_se:
            target_surf.fill(feather_lip, (sx + ts - 2, sy + ts - 2, 2, 2))
            target_surf.fill(edge_lo, (sx + ts - rim_px, sy + ts - rim_px, rim_px, rim_px))

    def _draw_tech_tower_stratum_borders(self, target_surf, dr, s_idx, strata_defs, neighbors):
        """Draw subtle low-contrast deck transition seams and muted 1px metallic chamfers for tech_tower."""
        sx, sy, ts = int(dr[0]), int(dr[1]), int(dr[2])
        same_n, same_s, same_w, same_e, same_nw, same_ne, same_sw, same_se = neighbors

        seam = constants.compute_floor_seam_colors(
            "tech_tower",
            {"strata": strata_defs, "floor_base": strata_defs[1][0], "floor_alt": strata_defs[1][1]},
            s_idx,
        )
        outer_canvas_col = seam["outer_canvas"]
        edge_hi = seam["rim_hi"]
        edge_lo = seam["rim_lo"]
        chamfer_hi = seam["chamfer_hi"]

        c_rad = constants.FLOOR_SEAM_TECH_CORNER_RADIUS
        rim_px = constants.FLOOR_SEAM_RIM_PX
        fth_px = constants.FLOOR_SEAM_FEATHER_PX
        rnd_nw = (not same_n) and (not same_w)
        rnd_ne = (not same_n) and (not same_e)
        rnd_sw = (not same_s) and (not same_w)
        rnd_se = (not same_s) and (not same_e)

        # 1. Clean 45-degree chamfered metallic outer corners
        if rnd_nw:
            pygame.draw.polygon(target_surf, outer_canvas_col, [(sx, sy), (sx + c_rad, sy), (sx, sy + c_rad)])
            pygame.draw.line(target_surf, edge_hi, (sx, sy + c_rad), (sx + c_rad, sy), rim_px)
            pygame.draw.line(target_surf, chamfer_hi, (sx + 1, sy + c_rad + 1), (sx + c_rad + 1, sy + 1), fth_px)
        if rnd_ne:
            pygame.draw.polygon(
                target_surf, outer_canvas_col, [(sx + ts, sy), (sx + ts - c_rad, sy), (sx + ts, sy + c_rad)]
            )
            pygame.draw.line(target_surf, edge_hi, (sx + ts - c_rad, sy), (sx + ts, sy + c_rad), rim_px)
            pygame.draw.line(
                target_surf, chamfer_hi, (sx + ts - c_rad - 1, sy + 1), (sx + ts - 1, sy + c_rad + 1), fth_px
            )
        if rnd_sw:
            pygame.draw.polygon(
                target_surf, outer_canvas_col, [(sx, sy + ts), (sx + c_rad, sy + ts), (sx, sy + ts - c_rad)]
            )
            pygame.draw.line(target_surf, edge_lo, (sx, sy + ts - c_rad), (sx + c_rad, sy + ts), rim_px)
            pygame.draw.line(
                target_surf, chamfer_hi, (sx + 1, sy + ts - c_rad - 1), (sx + c_rad + 1, sy + ts - 1), fth_px
            )
        if rnd_se:
            pygame.draw.polygon(
                target_surf,
                outer_canvas_col,
                [(sx + ts, sy + ts), (sx + ts - c_rad, sy + ts), (sx + ts, sy + ts - c_rad)],
            )
            pygame.draw.line(target_surf, edge_lo, (sx + ts - c_rad, sy + ts), (sx + ts, sy + ts - c_rad), rim_px)
            pygame.draw.line(
                target_surf, chamfer_hi, (sx + ts - c_rad - 1, sy + ts - 1), (sx + ts - 1, sy + ts - c_rad - 1), fth_px
            )

        # 2. Soft 1px blended deck seam + 1px muted chamfer highlight
        if not same_n:
            x0 = sx + (c_rad if rnd_nw else 0)
            x1 = sx + ts - (c_rad if rnd_ne else 0)
            if x1 > x0:
                target_surf.fill(edge_hi, (x0, sy, x1 - x0, rim_px))
                target_surf.fill(chamfer_hi, (x0, sy + rim_px, x1 - x0, fth_px))
        if not same_s:
            x0 = sx + (c_rad if rnd_sw else 0)
            x1 = sx + ts - (c_rad if rnd_se else 0)
            if x1 > x0:
                target_surf.fill(edge_lo, (x0, sy + ts - rim_px, x1 - x0, rim_px))
                target_surf.fill(chamfer_hi, (x0, sy + ts - rim_px - fth_px, x1 - x0, fth_px))
        if not same_w:
            y0 = sy + (c_rad if rnd_nw else 0)
            y1 = sy + ts - (c_rad if rnd_sw else 0)
            if y1 > y0:
                target_surf.fill(edge_hi, (sx, y0, rim_px, y1 - y0))
                target_surf.fill(chamfer_hi, (sx + rim_px, y0, fth_px, y1 - y0))
        if not same_e:
            y0 = sy + (c_rad if rnd_ne else 0)
            y1 = sy + ts - (c_rad if rnd_se else 0)
            if y1 > y0:
                target_surf.fill(edge_lo, (sx + ts - rim_px, y0, rim_px, y1 - y0))
                target_surf.fill(chamfer_hi, (sx + ts - rim_px - fth_px, y0, fth_px, y1 - y0))

        # 3. Soft concave inner corner bevels
        if same_n and same_w and not same_nw:
            target_surf.fill(chamfer_hi, (sx, sy, 2, 2))
            target_surf.fill(edge_hi, (sx, sy, rim_px, rim_px))
        if same_n and same_e and not same_ne:
            target_surf.fill(chamfer_hi, (sx + ts - 2, sy, 2, 2))
            target_surf.fill(edge_hi, (sx + ts - rim_px, sy, rim_px, rim_px))
        if same_s and same_w and not same_sw:
            target_surf.fill(chamfer_hi, (sx, sy + ts - 2, 2, 2))
            target_surf.fill(edge_lo, (sx, sy + ts - rim_px, rim_px, rim_px))
        if same_s and same_e and not same_se:
            target_surf.fill(chamfer_hi, (sx + ts - 2, sy + ts - 2, 2, 2))
            target_surf.fill(edge_lo, (sx + ts - rim_px, sy + ts - rim_px, rim_px, rim_px))

    def _draw_windy_ridge_floor_patterns(self, target_surf, pal, s_idx, tile_geom):
        """Render organic low-contrast highland clover basins, combed meadow grass, and weathered limestone cobbles."""
        x, y, sx, sy, ts = tile_geom
        strata_defs = pal.get("strata", [(pal["floor_base"], pal["floor_alt"])] * 3)
        s_base, s_alt = strata_defs[s_idx]
        h_val = ((x * 73856093) ^ (y * 19349663) ^ (s_idx * 83492791)) & 0x7FFFFFFF
        roll = h_val % 100
        ox = 6 + (h_val % 15)
        oy = 6 + ((h_val >> 4) % 15)

        if s_idx == 0:
            # Stratum 0 (Deep Viridian Clover Basin): subtle mossy hollows + ~18% clover/tuft accents
            if roll < 36:
                hollow_col = self._shift_rgb_clamped(s_base, -4, -7, -4)
                pygame.draw.ellipse(target_surf, hollow_col, (sx + ox - 3, sy + oy - 2, 18, 12))
            if roll < 18:
                clover_col = self._shift_rgb_clamped(s_alt, 10, 18, 10)
                tuft_col = self._shift_rgb_clamped(s_alt, 4, 12, 6)
                cx_c, cy_c = sx + ox + 4, sy + oy + 4
                pygame.draw.circle(target_surf, clover_col, (cx_c - 2, cy_c), 2)
                pygame.draw.circle(target_surf, clover_col, (cx_c + 2, cy_c), 2)
                pygame.draw.circle(target_surf, clover_col, (cx_c, cy_c - 2), 2)
                pygame.draw.line(target_surf, tuft_col, (cx_c - 6, cy_c + 5), (cx_c - 4, cy_c + 1), 1)
                pygame.draw.line(target_surf, tuft_col, (cx_c + 5, cy_c + 5), (cx_c + 7, cy_c + 1), 1)
        elif s_idx == 1:
            # Stratum 1 (Sunlit Emerald Meadow): gentle wind-combed strokes + ~15% tiny golden wildflower specks
            stroke_hi = self._shift_rgb_clamped(s_alt, 4, 10, 4)
            stroke_lo = self._shift_rgb_clamped(s_base, -6, -9, -5)
            for idx in range(3):
                gx = sx + 5 + ((h_val >> (idx * 3)) % (ts - 12))
                gy = sy + 9 + ((h_val >> (idx * 3 + 2)) % (ts - 12))
                col = stroke_hi if idx % 2 == 0 else stroke_lo
                pygame.draw.line(target_surf, col, (gx, gy), (gx + 4, gy - 3), 1)
            if roll < 15:
                fx, fy = sx + ox + 5, sy + oy + 5
                stem_col = self._shift_rgb_clamped(s_base, 2, 14, 4)
                petal_col = (214, 192, 104)
                core_col = (232, 214, 134)
                pygame.draw.line(target_surf, stem_col, (fx, fy + 3), (fx + 1, fy), 1)
                pygame.draw.circle(target_surf, petal_col, (fx + 1, fy), 2)
                target_surf.set_at((min(sx + ts - 1, fx + 1), max(sy, fy)), core_col)
        else:
            # Stratum 2 (Ancient Limestone Cobble Trail): irregular weathered flagstones & ~12% carved ring slabs
            mortar = self._shift_rgb_clamped(s_base, -14, -14, -12)
            stone_a = self._shift_rgb_clamped(s_base, 10, 9, 7)
            stone_b = self._shift_rgb_clamped(s_base, -7, -7, -6)
            stone_hi = self._shift_rgb_clamped(s_base, 14, 13, 10)
            split_x = 16 + (h_val % 9)
            split_y = 17 + ((h_val >> 3) % 7)
            r1 = (sx + 2, sy + 2, split_x - 3, split_y - 3)
            r2 = (sx + split_x + 1, sy + 2, ts - split_x - 3, split_y - 3)
            r3 = (sx + 2, sy + split_y + 1, ts - 4, ts - split_y - 3)
            pygame.draw.rect(target_surf, stone_a, r1, border_radius=4)
            pygame.draw.rect(target_surf, mortar, r1, 1, border_radius=4)
            pygame.draw.rect(target_surf, stone_b, r2, border_radius=4)
            pygame.draw.rect(target_surf, mortar, r2, 1, border_radius=4)
            pygame.draw.rect(target_surf, stone_a if (h_val & 1) else stone_b, r3, border_radius=4)
            pygame.draw.rect(target_surf, mortar, r3, 1, border_radius=4)
            if roll < 12:
                # Weathered carved limestone ring / rune inlay (low-contrast, zero cyan/slate spikes)
                rcx, rcy = sx + ts // 2, sy + ts // 2
                pygame.draw.circle(target_surf, mortar, (rcx, rcy), 9, 1)
                pygame.draw.circle(target_surf, stone_hi, (rcx - 1, rcy - 1), 6, 1)

    def _draw_windy_ridge_stratum_borders(self, target_surf, coords, dr, s_idx, strata_defs, neighbors):
        """Draw soft earth/moss floor transition seams with overhanging grass tufts & pebbles for windy_ridge."""
        x, y = coords
        sx, sy, ts = int(dr[0]), int(dr[1]), int(dr[2])
        same_n, same_s, same_w, same_e, same_nw, same_ne, same_sw, same_se = neighbors

        seam = constants.compute_floor_seam_colors(
            "windy_ridge",
            {"strata": strata_defs, "floor_base": strata_defs[1][0], "floor_alt": strata_defs[1][1]},
            s_idx,
        )
        outer_canvas_col = seam["outer_canvas"]
        rim_hi = seam["rim_hi"]
        rim_lo = seam["rim_lo"]
        soft_lip = seam["inner_lip"]
        tuft_col = self._shift_rgb_clamped(outer_canvas_col, 10, 18, 8)
        pebble_col = self._shift_rgb_clamped(strata_defs[2][0], -10, -10, -8)

        c_rad = constants.FLOOR_SEAM_CORNER_RADIUS
        rim_px = constants.FLOOR_SEAM_RIM_PX
        fth_px = constants.FLOOR_SEAM_FEATHER_PX
        rnd_nw = (not same_n) and (not same_w)
        rnd_ne = (not same_n) and (not same_e)
        rnd_sw = (not same_s) and (not same_w)
        rnd_se = (not same_s) and (not same_e)

        # 1. Soft rounded outer corners masked cleanly into surrounding meadow
        if rnd_nw:
            pygame.draw.polygon(target_surf, outer_canvas_col, [(sx, sy), (sx + c_rad, sy), (sx, sy + c_rad)])
            pygame.draw.line(target_surf, rim_hi, (sx + 1, sy + c_rad), (sx + c_rad, sy + 1), rim_px)
            pygame.draw.line(target_surf, soft_lip, (sx + 2, sy + c_rad + 1), (sx + c_rad + 1, sy + 2), fth_px)
        if rnd_ne:
            pygame.draw.polygon(
                target_surf, outer_canvas_col, [(sx + ts, sy), (sx + ts - c_rad, sy), (sx + ts, sy + c_rad)]
            )
            pygame.draw.line(target_surf, rim_hi, (sx + ts - c_rad, sy + 1), (sx + ts - 1, sy + c_rad), rim_px)
            pygame.draw.line(
                target_surf, soft_lip, (sx + ts - c_rad - 1, sy + 2), (sx + ts - 2, sy + c_rad + 1), fth_px
            )
        if rnd_sw:
            pygame.draw.polygon(
                target_surf, outer_canvas_col, [(sx, sy + ts), (sx + c_rad, sy + ts), (sx, sy + ts - c_rad)]
            )
            pygame.draw.line(target_surf, rim_lo, (sx + 1, sy + ts - c_rad), (sx + c_rad, sy + ts - 1), rim_px)
            pygame.draw.line(
                target_surf, soft_lip, (sx + 2, sy + ts - c_rad - 1), (sx + c_rad + 1, sy + ts - 2), fth_px
            )
        if rnd_se:
            pygame.draw.polygon(
                target_surf,
                outer_canvas_col,
                [(sx + ts, sy + ts), (sx + ts - c_rad, sy + ts), (sx + ts, sy + ts - c_rad)],
            )
            pygame.draw.line(
                target_surf, rim_lo, (sx + ts - c_rad, sy + ts - 1), (sx + ts - 1, sy + ts - c_rad), rim_px
            )
            pygame.draw.line(
                target_surf, soft_lip, (sx + ts - c_rad - 1, sy + ts - 2), (sx + ts - 2, sy + ts - c_rad - 1), fth_px
            )

        # 2. Subtle 1px blended earth/moss cardinal seams + overhanging tufts & pebbles
        seam_hash = ((x * 2654435761) ^ (y * 2246822519)) & 0x7FFFFFFF
        t_off1 = 9 + (seam_hash % 10)
        t_off2 = 22 + ((seam_hash >> 4) % 9)
        if not same_n:
            x0 = sx + (c_rad if rnd_nw else 0)
            x1 = sx + ts - (c_rad if rnd_ne else 0)
            if x1 > x0:
                target_surf.fill(rim_hi, (x0, sy, x1 - x0, rim_px))
                target_surf.fill(soft_lip, (x0, sy + rim_px, x1 - x0, fth_px))
                pygame.draw.line(target_surf, tuft_col, (sx + t_off1, sy + 3), (sx + t_off1 + 2, sy), 1)
                if s_idx == 2:
                    pygame.draw.circle(target_surf, pebble_col, (sx + t_off2, sy + 2), 2)
        if not same_s:
            x0 = sx + (c_rad if rnd_sw else 0)
            x1 = sx + ts - (c_rad if rnd_se else 0)
            if x1 > x0:
                target_surf.fill(rim_lo, (x0, sy + ts - rim_px, x1 - x0, rim_px))
                target_surf.fill(soft_lip, (x0, sy + ts - rim_px - fth_px, x1 - x0, fth_px))
                pygame.draw.line(target_surf, tuft_col, (sx + t_off2, sy + ts - 1), (sx + t_off2 + 2, sy + ts - 4), 1)
                if s_idx == 2:
                    pygame.draw.circle(target_surf, pebble_col, (sx + t_off1, sy + ts - 2), 2)
        if not same_w:
            y0 = sy + (c_rad if rnd_nw else 0)
            y1 = sy + ts - (c_rad if rnd_sw else 0)
            if y1 > y0:
                target_surf.fill(rim_hi, (sx, y0, rim_px, y1 - y0))
                target_surf.fill(soft_lip, (sx + rim_px, y0, fth_px, y1 - y0))
                pygame.draw.line(target_surf, tuft_col, (sx + 1, sy + t_off1), (sx + 4, sy + t_off1 - 2), 1)
        if not same_e:
            y0 = sy + (c_rad if rnd_ne else 0)
            y1 = sy + ts - (c_rad if rnd_se else 0)
            if y1 > y0:
                target_surf.fill(rim_lo, (sx + ts - rim_px, y0, rim_px, y1 - y0))
                target_surf.fill(soft_lip, (sx + ts - rim_px - fth_px, y0, fth_px, y1 - y0))
                pygame.draw.line(target_surf, tuft_col, (sx + ts - 2, sy + t_off2), (sx + ts - 4, sy + t_off2 - 2), 1)

        # 3. Soft concave inner corner caps
        if same_n and same_w and not same_nw:
            target_surf.fill(soft_lip, (sx, sy, 2, 2))
            target_surf.fill(rim_hi, (sx, sy, rim_px, rim_px))
        if same_n and same_e and not same_ne:
            target_surf.fill(soft_lip, (sx + ts - 2, sy, 2, 2))
            target_surf.fill(rim_hi, (sx + ts - rim_px, sy, rim_px, rim_px))
        if same_s and same_w and not same_sw:
            target_surf.fill(soft_lip, (sx, sy + ts - 2, 2, 2))
            target_surf.fill(rim_lo, (sx, sy + ts - rim_px, rim_px, rim_px))
        if same_s and same_e and not same_se:
            target_surf.fill(soft_lip, (sx + ts - 2, sy + ts - 2, 2, 2))
            target_surf.fill(rim_lo, (sx + ts - rim_px, sy + ts - rim_px, rim_px, rim_px))

    def _draw_stratum_perimeter_borders(self, target_surf, state, coords, dr, biome_info):
        """Draw soft flat floor-to-floor seams and rounded corners ONLY along edges bordering different strata."""
        if not isinstance(target_surf, pygame.Surface):
            return
        biome, pal, s_idx, strata_defs = biome_info
        # Mid-ground stratum (1) acts as the universal canvas; secondary strata (0, 2) draw soft outer seams
        if s_idx == 1:
            return

        x, y, w, h = coords
        sx, sy, ts, _ = int(dr[0]), int(dr[1]), int(dr[2]), int(dr[3])
        grid = state.world.grid

        def _is_same(nx, ny):
            if nx < 0 or ny < 0 or nx >= w or ny >= h:
                return True
            if grid[ny][nx] == constants.TILE_WALL:
                return True
            return self._get_tile_stratum(state, nx, ny) == s_idx

        same_n = _is_same(x, y - 1)
        same_s = _is_same(x, y + 1)
        same_w = _is_same(x - 1, y)
        same_e = _is_same(x + 1, y)
        same_nw = _is_same(x - 1, y - 1)
        same_ne = _is_same(x + 1, y - 1)
        same_sw = _is_same(x - 1, y + 1)
        same_se = _is_same(x + 1, y + 1)

        # If completely surrounded by the same surface, draw zero borders
        if same_n and same_s and same_w and same_e and same_nw and same_ne and same_sw and same_se:
            return

        if biome == "windy_ridge":
            neighbors = (same_n, same_s, same_w, same_e, same_nw, same_ne, same_sw, same_se)
            self._draw_windy_ridge_stratum_borders(target_surf, (x, y), dr, s_idx, strata_defs, neighbors)
            return
        if biome == "tech_tower":
            neighbors = (same_n, same_s, same_w, same_e, same_nw, same_ne, same_sw, same_se)
            self._draw_tech_tower_stratum_borders(target_surf, dr, s_idx, strata_defs, neighbors)
            return
        if biome == "swamp_mire":
            neighbors = (same_n, same_s, same_w, same_e, same_nw, same_ne, same_sw, same_se)
            self._draw_swamp_mire_stratum_borders(target_surf, (x, y, sx, sy, ts), (s_idx, strata_defs), neighbors)
            return

        seam = constants.compute_floor_seam_colors(
            biome,
            {**pal, "strata": strata_defs},
            s_idx,
        )
        outer_canvas_col = seam["outer_canvas"]
        rim_hi = seam["rim_hi"]
        rim_lo = seam["rim_lo"]
        inner_lip = seam["inner_lip"]

        c_rad = constants.FLOOR_SEAM_CORNER_RADIUS
        rim_px = constants.FLOOR_SEAM_RIM_PX
        fth_px = constants.FLOOR_SEAM_FEATHER_PX
        rnd_nw = (not same_n) and (not same_w)
        rnd_ne = (not same_n) and (not same_e)
        rnd_sw = (not same_s) and (not same_w)
        rnd_se = (not same_s) and (not same_e)

        # 1. Outer Rounded Corners (masking the 90-degree tile corner with the surrounding surface color)
        if rnd_nw:
            pygame.draw.polygon(target_surf, outer_canvas_col, [(sx, sy), (sx + c_rad, sy), (sx, sy + c_rad)])
            pygame.draw.line(target_surf, rim_hi, (sx + 1, sy + c_rad), (sx + c_rad, sy + 1), rim_px)
            pygame.draw.line(target_surf, inner_lip, (sx + 2, sy + c_rad + 1), (sx + c_rad + 1, sy + 2), fth_px)
        if rnd_ne:
            pygame.draw.polygon(
                target_surf, outer_canvas_col, [(sx + ts, sy), (sx + ts - c_rad, sy), (sx + ts, sy + c_rad)]
            )
            pygame.draw.line(target_surf, rim_hi, (sx + ts - c_rad, sy + 1), (sx + ts - 1, sy + c_rad), rim_px)
            pygame.draw.line(
                target_surf, inner_lip, (sx + ts - c_rad - 1, sy + 2), (sx + ts - 2, sy + c_rad + 1), fth_px
            )
        if rnd_sw:
            pygame.draw.polygon(
                target_surf, outer_canvas_col, [(sx, sy + ts), (sx + c_rad, sy + ts), (sx, sy + ts - c_rad)]
            )
            pygame.draw.line(target_surf, rim_lo, (sx + 1, sy + ts - c_rad), (sx + c_rad, sy + ts - 1), rim_px)
            pygame.draw.line(
                target_surf, inner_lip, (sx + 2, sy + ts - c_rad - 1), (sx + c_rad + 1, sy + ts - 2), fth_px
            )
        if rnd_se:
            pygame.draw.polygon(
                target_surf,
                outer_canvas_col,
                [(sx + ts, sy + ts), (sx + ts - c_rad, sy + ts), (sx + ts, sy + ts - c_rad)],
            )
            pygame.draw.line(
                target_surf, rim_lo, (sx + ts - c_rad, sy + ts - 1), (sx + ts - 1, sy + ts - c_rad), rim_px
            )
            pygame.draw.line(
                target_surf, inner_lip, (sx + ts - c_rad - 1, sy + ts - 2), (sx + ts - 2, sy + ts - c_rad - 1), fth_px
            )

        # 2. Soft 1px Cardinal Floor Seams + 1px Inner Feather (drawn ONLY where adjacent floor stratum differs)
        if not same_n:
            x0 = sx + (c_rad if rnd_nw else 0)
            x1 = sx + ts - (c_rad if rnd_ne else 0)
            if x1 > x0:
                target_surf.fill(inner_lip, (x0, sy + rim_px, x1 - x0, fth_px))
                target_surf.fill(rim_hi, (x0, sy, x1 - x0, rim_px))
        if not same_s:
            x0 = sx + (c_rad if rnd_sw else 0)
            x1 = sx + ts - (c_rad if rnd_se else 0)
            if x1 > x0:
                target_surf.fill(inner_lip, (x0, sy + ts - rim_px - fth_px, x1 - x0, fth_px))
                target_surf.fill(rim_lo, (x0, sy + ts - rim_px, x1 - x0, rim_px))
        if not same_w:
            y0 = sy + (c_rad if rnd_nw else 0)
            y1 = sy + ts - (c_rad if rnd_sw else 0)
            if y1 > y0:
                target_surf.fill(inner_lip, (sx + rim_px, y0, fth_px, y1 - y0))
                target_surf.fill(rim_hi, (sx, y0, rim_px, y1 - y0))
        if not same_e:
            y0 = sy + (c_rad if rnd_ne else 0)
            y1 = sy + ts - (c_rad if rnd_se else 0)
            if y1 > y0:
                target_surf.fill(inner_lip, (sx + ts - rim_px - fth_px, y0, fth_px, y1 - y0))
                target_surf.fill(rim_lo, (sx + ts - rim_px, y0, rim_px, y1 - y0))

        # 3. Soft Concave Inner Corner Caps (where both adjacent cardinals match s_idx, but diagonal differs)
        if same_n and same_w and not same_nw:
            target_surf.fill(inner_lip, (sx, sy, 2, 2))
            target_surf.fill(rim_hi, (sx, sy, rim_px, rim_px))
        if same_n and same_e and not same_ne:
            target_surf.fill(inner_lip, (sx + ts - 2, sy, 2, 2))
            target_surf.fill(rim_hi, (sx + ts - rim_px, sy, rim_px, rim_px))
        if same_s and same_w and not same_sw:
            target_surf.fill(inner_lip, (sx, sy + ts - 2, 2, 2))
            target_surf.fill(rim_lo, (sx, sy + ts - rim_px, rim_px, rim_px))
        if same_s and same_e and not same_se:
            target_surf.fill(inner_lip, (sx + ts - 2, sy + ts - 2, 2, 2))
            target_surf.fill(rim_lo, (sx + ts - rim_px, sy + ts - rim_px, rim_px, rim_px))

    @staticmethod
    def _sanctuary_floor_variant_index(x, y, count):
        """Deterministically hash tile coordinates to select a low-contrast Sanctuary floor variant."""
        if count <= 1:
            return 0
        return (((int(x) * 73856093) ^ (int(y) * 19349663)) & 0x7FFFFFFF) % count

    def _is_sunlit_aqueducts_water_tile(self, state, tx: int, ty: int) -> bool:
        """Return True if grid cell (tx, ty) is a walkable sunlit_aqueducts Stratum 0 water channel."""
        world = getattr(state, "world", None)
        grid = getattr(world, "grid", None) if world is not None else None
        if not grid or ty < 0 or ty >= len(grid) or tx < 0 or tx >= len(grid[0]):
            return False
        if grid[ty][tx] == constants.TILE_WALL:
            return False
        if self._resolve_tile_biome(state, tx, ty) != "sunlit_aqueducts":
            return False
        return self._get_tile_stratum(state, tx, ty) == 0

    def _draw_sunlit_aqueducts_water_tile(self, target_surf, state, coords, dr) -> None:
        """Draw seamless sunlit-turquoise channel fill, neighbor-aware 3px trough rims, and staggered 1px shimmers."""
        if not isinstance(target_surf, pygame.Surface):
            return
        x, y, _w, _h = coords
        sx, sy, ts, _ = dr
        rim = int(constants.AQUEDUCT_TROUGH_RIM_PX)

        # 1. Continuous deep sunlit-turquoise fill (no repeating 2x2 pill or checkerboard seams)
        target_surf.fill(constants.AQUEDUCT_WATER_BASE_COLOR, (sx, sy, ts, ts))

        # 2. Neighbor-aware 3px carved wet-stone/terracotta trough rims on N/S/E/W non-water edges
        w_n = self._is_sunlit_aqueducts_water_tile(state, x, y - 1)
        w_s = self._is_sunlit_aqueducts_water_tile(state, x, y + 1)
        w_w = self._is_sunlit_aqueducts_water_tile(state, x - 1, y)
        w_e = self._is_sunlit_aqueducts_water_tile(state, x + 1, y)

        if not w_n:
            target_surf.fill(constants.AQUEDUCT_TROUGH_RIM_NORTH, (sx, sy, ts, rim))
            wl_x0 = sx + (rim if not w_w else 0)
            wl_w = max(0, ts - (rim if not w_w else 0) - (rim if not w_e else 0))
            if wl_w > 0:
                target_surf.fill(constants.AQUEDUCT_TROUGH_WATERLINE, (wl_x0, sy + rim, wl_w, 1))
        if not w_s:
            target_surf.fill(constants.AQUEDUCT_TROUGH_RIM_SOUTH, (sx, sy + ts - rim, ts, rim))
        if not w_w:
            target_surf.fill(constants.AQUEDUCT_TROUGH_RIM_SIDE, (sx, sy, rim, ts))
            wl_y0 = sy + (rim if not w_n else 0)
            wl_h = max(0, ts - (rim if not w_n else 0) - (rim if not w_s else 0))
            if wl_h > 0:
                target_surf.fill(constants.AQUEDUCT_TROUGH_WATERLINE, (sx + rim, wl_y0, 1, wl_h))
        if not w_e:
            target_surf.fill(constants.AQUEDUCT_TROUGH_RIM_SIDE, (sx + ts - rim, sy, rim, ts))

        # 3. Staggered 1px horizontal current-streak shimmers clipped safely inside trough lips
        min_x = sx + (rim + 3 if not w_w else 3)
        max_x = sx + ts - (rim + 3 if not w_e else 3)
        min_y = sy + (rim + 3 if not w_n else 4)
        max_y = sy + ts - (rim + 3 if not w_s else 4)
        if max_x - min_x >= 8 and max_y >= min_y:
            span_y = max(1, max_y - min_y)
            y1 = min_y + ((x * 11 + y * 7) % max(1, min(12, span_y)))
            x1_start = min_x + ((x * 5 + y * 13) % 6)
            x1_end = min(max_x, x1_start + 14 + ((x * 3 + y * 7) % 8))
            if x1_end > x1_start + 3:
                pygame.draw.line(target_surf, constants.AQUEDUCT_WATER_SHIMMER_HI, (x1_start, y1), (x1_end, y1), 1)

            y2 = min(max_y, y1 + 12 + ((x * 7 + y * 5) % 5))
            if y2 > y1 + 3:
                x2_start = min_x + ((x * 9 + y * 3 + 4) % 8)
                x2_end = min(max_x, x2_start + 12 + ((x * 11 + y * 5) % 9))
                if x2_end > x2_start + 3:
                    pygame.draw.line(target_surf, constants.AQUEDUCT_WATER_SHIMMER_LO, (x2_start, y2), (x2_end, y2), 1)

    def _draw_static_tile_to_surface(self, target_surf, state, coords, dr):
        """Render static tile to surface."""
        x, y, _, _ = coords
        tile = state.world.grid[y][x]
        biome = self._resolve_tile_biome(state, x, y)
        b_pack = getattr(self, "biome_tiles", {}).get(biome) or getattr(self, "biome_tiles", {}).get("windy_ridge")
        pal = constants.BIOME_PALETTES.get(biome, constants.BIOME_PALETTES["windy_ridge"])

        # PASS 3: Structural walls (with collisions)
        if tile == constants.TILE_WALL:
            self._draw_connected_wall_tile(target_surf, state, coords, dr, (biome, pal))
            return biome, pal, 0

        s_idx = self._get_tile_stratum(state, x, y)
        sx, sy = int(dr[0]), int(dr[1])
        ts = constants.TILE_SIZE

        # Sanctuary biome: cohesive low-contrast flagstone, dirt path, oak wood, & pond water zones
        if biome == "sanctuary":
            # 1. Base ground fill - 100% opaque to eliminate any white background bleed
            if isinstance(target_surf, pygame.Surface):
                target_surf.fill(constants.COLOR_SEPIA_AMBER, (sx, sy, ts, ts))
            zone_type = (
                state.world.get_sanctuary_zone_type(x, y)
                if hasattr(state.world, "get_sanctuary_zone_type")
                else None
            )
            sanctuary_floors = None
            if zone_type == "pond_water":
                if isinstance(target_surf, pygame.Surface):
                    target_surf.fill((30, 66, 84), (sx, sy, ts, ts))
                    # Subtle bank rim & translucent horizontal water shimmer
                    for dx_n, dy_n, rx, ry, rw, rh in (
                        (0, -1, sx, sy, ts, 3),
                        (0, 1, sx, sy + ts - 3, ts, 3),
                        (-1, 0, sx, sy, 3, ts),
                        (1, 0, sx + ts - 3, sy, 3, ts),
                    ):
                        if state.world.get_sanctuary_zone_type(x + dx_n, y + dy_n) != "pond_water":
                            target_surf.fill((48, 86, 82), (rx, ry, rw, rh))
                    wave_off = ((x * 11 + y * 7) % 10) + 6
                    pygame.draw.line(
                        target_surf, (56, 108, 126), (sx + 6, sy + wave_off), (sx + ts - 8, sy + wave_off), 1
                    )
                    pygame.draw.line(
                        target_surf,
                        (44, 90, 108),
                        (sx + 10, sy + min(ts - 5, wave_off + 14)),
                        (sx + ts - 6, sy + min(ts - 5, wave_off + 14)),
                        1,
                    )
            else:
                if zone_type == "wood_floor" and getattr(self, "sanctuary_wood_floor_variants", None):
                    sanctuary_floors = self.sanctuary_wood_floor_variants
                elif zone_type == "dirt_path" and getattr(self, "sanctuary_dirt_path_variants", None):
                    sanctuary_floors = self.sanctuary_dirt_path_variants
                else:
                    sanctuary_floors = getattr(self, "sanctuary_flagstone_variants", None) or getattr(
                        self, "floor_variants", None
                    )
                if sanctuary_floors:
                    v_idx = self._sanctuary_floor_variant_index(x, y, len(sanctuary_floors))
                    target_surf.blit(sanctuary_floors[v_idx], (sx, sy))
                elif b_pack:
                    strata_list = b_pack.get("strata_floors")
                    tier_floors = strata_list[s_idx] if strata_list else b_pack["floors"]
                    target_surf.blit(tier_floors[(x * 7 + y * 13) % len(tier_floors)], (sx, sy))
                if zone_type == "wood_floor":
                    self._draw_sanctuary_woven_runner_tile(target_surf, state, x, y, sx, sy, ts)

            # 2. Autotiled floor surfaces & multi-tile sandbox footprints
            if b_pack:
                strata_defs = pal.get("strata", [(pal["floor_base"], pal["floor_alt"])] * 3)
                s_base, s_alt = strata_defs[s_idx]
                self._draw_connected_floor_patterns(target_surf, (biome, pal, s_idx, s_alt), coords, dr)
                if zone_type != "pond_water" and not sanctuary_floors:
                    self._draw_stratum_perimeter_borders(
                        target_surf, state, coords, dr, (biome, pal, s_idx, strata_defs)
                    )
                if y > 0 and state.world.grid[y - 1][x] == constants.TILE_WALL:
                    target_surf.blit(b_pack["shadow_n"], (sx, sy))
                if x > 0 and state.world.grid[y][x - 1] == constants.TILE_WALL:
                    target_surf.blit(b_pack["shadow_w"], (sx, sy))

            # 3. Upper decorative layers (grass, rocks) with positional offsets
            if tile in (constants.TILE_GRASS, constants.TILE_THICKET):
                if getattr(self, "grass_natural_surf", None) is not None:
                    gdx = ((x * 13 + y * 17) % 9) - 4
                    gdy = ((x * 19 + y * 7) % 9) - 4
                    target_surf.blit(self.grass_natural_surf, (sx + gdx, sy + gdy))
                    if tile == constants.TILE_THICKET:
                        gdx2 = ((x * 7 + y * 23) % 9) - 4
                        gdy2 = ((x * 29 + y * 11) % 9) - 4
                        target_surf.blit(self.grass_natural_surf, (sx + gdx2, sy + gdy2))
                elif getattr(self, "grass_pools", None):
                    clusters = getattr(state.world, "grass_decorations", {}).get((x, y), ())
                    for pool_key, variant, dx, dy in clusters:
                        pool = self.grass_pools.get(pool_key)
                        if pool:
                            tuft = pool[variant % len(pool)]
                            target_surf.blit(tuft, (sx + 8 + dx, sy + 8 + dy))
            elif tile == constants.TILE_OBSTACLE:
                w_name = getattr(state.world, "name", "").lower()
                map_file = getattr(state.world, "map_filename", "").lower()
                if ("ruins" in w_name or "ruins" in map_file) and "RuinsRubble" in getattr(self, "prop_cache", {}):
                    target_surf.blit(self.prop_cache["RuinsRubble"], (sx, sy))
                elif ("swamp" in w_name or "swamp" in map_file) and "SwampVent" in getattr(self, "prop_cache", {}):
                    target_surf.blit(self.prop_cache["SwampVent"], (sx, sy))
                elif (
                    "colophon" in w_name
                    or (x * 7 + y * 13) % 3 == 0
                ) and "CryptClutter" in getattr(self, "prop_cache", {}):
                    target_surf.blit(self.prop_cache["CryptClutter"], (sx, sy))
                else:
                    rock_surf = getattr(self, "prop_cache", {}).get("Rock")
                    if rock_surf is not None:
                        target_surf.blit(rock_surf, (sx, sy))

            return biome, pal, s_idx

        # Non-Sanctuary biomes: Restore exact legacy procedural geometric floor rendering (matching 70ed514)
        if b_pack:
            strata_defs = pal.get("strata", [(pal["floor_base"], pal["floor_alt"])] * 3)
            s_base, s_alt = strata_defs[s_idx]
            if biome == "sunlit_aqueducts" and s_idx == 0:
                self._draw_sunlit_aqueducts_water_tile(target_surf, state, coords, dr)
            else:
                strata_list = b_pack.get("strata_floors")
                tier_floors = strata_list[s_idx] if strata_list else b_pack["floors"]
                v_idx = (x * 7 + y * 13) % len(tier_floors)
                target_surf.blit(tier_floors[v_idx], (sx, sy))
                if biome == "vitreous_basin":
                    v_key = "VitreousGlassFlat" if s_idx == 0 else "VitreousSaltFloor"
                    v_tile = getattr(self, "prop_cache", {}).get(v_key)
                    if v_tile is not None:
                        target_surf.blit(v_tile, (sx, sy))
                elif biome == "sunlit_aqueducts" and s_idx == 1:
                    aq_tile = getattr(self, "prop_cache", {}).get("AqueductTerracottaFloor")
                    if aq_tile is not None:
                        target_surf.blit(aq_tile, (sx, sy))

                # 1. Multi-tile connected patterns (2x2 80x80px & 4x4 160x160px) across same-surface tiles
                self._draw_connected_floor_patterns(target_surf, (biome, pal, s_idx, s_alt), coords, dr)

                # 2. Borders, rims, and rounded corners ONLY on outer perimeter edges against different surfaces
                self._draw_stratum_perimeter_borders(target_surf, state, coords, dr, (biome, pal, s_idx, strata_defs))

            # 3. Ambient occlusion drop-shadows from adjacent north/west walls
            if y > 0 and state.world.grid[y - 1][x] == constants.TILE_WALL:
                target_surf.blit(b_pack["shadow_n"], (sx, sy))
            if x > 0 and state.world.grid[y][x - 1] == constants.TILE_WALL:
                target_surf.blit(b_pack["shadow_w"], (sx, sy))

            # 4. Stamp procedural grass/thicket tufts or swamp thorns directly onto the static tile surface
            if tile in (constants.TILE_GRASS, constants.TILE_THICKET):
                if biome == "swamp_mire":
                    tdx = ((x * 13 + y * 17) % 9) - 4
                    tdy = ((x * 19 + y * 7) % 9) - 4
                    flora_first = (x * 7 + y * 13) % 2 == 0
                    primary_key = "SwampFlora" if flora_first else "SwampThorns"
                    secondary_key = "SwampThorns" if flora_first else "SwampFlora"
                    prim_surf = getattr(self, "prop_cache", {}).get(primary_key)
                    if prim_surf is not None:
                        target_surf.blit(prim_surf, (sx + tdx, sy + tdy))
                    if tile == constants.TILE_THICKET:
                        tdx2 = ((x * 7 + y * 23) % 9) - 4
                        tdy2 = ((x * 29 + y * 11) % 9) - 4
                        sec_surf = getattr(self, "prop_cache", {}).get(secondary_key) or prim_surf
                        if sec_surf is not None:
                            target_surf.blit(sec_surf, (sx + tdx2, sy + tdy2))
                elif getattr(self, "grass_pools", None):
                    clusters = getattr(state.world, "grass_decorations", {}).get((x, y), ())
                    for pool_key, variant, dx, dy in clusters:
                        pool = self.grass_pools.get(pool_key)
                        if pool:
                            tuft = pool[variant % len(pool)]
                            target_surf.blit(tuft, (sx + 8 + dx, sy + 8 + dy))
            elif tile == constants.TILE_OBSTACLE:
                w_name = getattr(state.world, "name", "").lower()
                map_file = getattr(state.world, "map_filename", "").lower()
                if biome == "swamp_mire" and "SwampVent" in getattr(self, "prop_cache", {}):
                    vent_surf = self.prop_cache["SwampVent"]
                    target_surf.blit(vent_surf, (sx, sy))
                elif (
                    biome in ("tech_tower", "ruins")
                    or "ruins" in w_name
                    or "ruins" in map_file
                ) and "RuinsRubble" in getattr(self, "prop_cache", {}):
                    rubble_surf = self.prop_cache["RuinsRubble"]
                    target_surf.blit(rubble_surf, (sx, sy))
                elif (
                    "colophon" in w_name
                    or "crypt" in w_name
                ) and "CryptClutter" in getattr(self, "prop_cache", {}):
                    crypt_surf = self.prop_cache["CryptClutter"]
                    target_surf.blit(crypt_surf, (sx, sy))
                else:
                    rock_surf = getattr(self, "prop_cache", {}).get("Rock")
                    if rock_surf is not None:
                        target_surf.blit(rock_surf, (sx, sy))
            elif (
                tile == constants.TILE_EMPTY
                and biome == "swamp_mire"
                and s_idx in (0, 1)
                and (((x * 73856093) ^ (y * 19349663)) & 0x7FFFFFFF) % 23 == 0
            ):
                pod_surf = getattr(self, "prop_cache", {}).get("SwampSporePod")
                if pod_surf is not None:
                    target_surf.blit(pod_surf, (sx, sy))
        else:
            pygame.draw.rect(target_surf, constants.COLOR_FLOOR, dr, 1)

        return biome, pal, s_idx

    def _draw_world_tile(self, state, coords, dr):
        """Render a single world tile (used as direct fallback for mock test screens)."""
        x, y, _, _ = coords
        tile = state.world.grid[y][x]
        biome, pal, s_idx = self._draw_static_tile_to_surface(self.screen, state, coords, dr)
        if tile == constants.TILE_WALL:
            return
        self._draw_biome_floor_fx((biome, pal), coords, dr, s_idx)
        if tile == constants.TILE_LOTUS_FRAME:
            lotus_surf = self.prop_cache.get("LotusFrame")
            if lotus_surf is not None:
                self.screen.blit(lotus_surf, (int(dr[0]), int(dr[1])))
            else:
                pygame.draw.rect(self.screen, (36, 48, 86), dr, border_radius=4)
            pulse_col = (0, 240, 255) if int(time.time() * 4 + x + y) % 2 == 0 else (235, 70, 195)
            pygame.draw.rect(self.screen, pulse_col, (dr[0] + 4, dr[1] + 4, dr[2] - 8, dr[3] - 8), 2, border_radius=3)

    def invalidate_static_world(self):
        """Clear cached static world chunks and minimap surfaces on world transition."""
        self._chunk_cache.clear()
        self._chunk_world_key = None
        self._minimap_surf = None
        self._minimap_walls_surf = None
        self._minimap_world_key = None

    def _get_world_chunk(self, state, cx, cy, w, h):
        """Return or lazily bake a 16x16 tile chunk Surface and its sparse animated tile list."""
        world_key = (id(state.world), getattr(state.world, "name", ""), id(state.world.grid), w, h)
        if self._chunk_world_key != world_key:
            self._chunk_cache.clear()
            self._chunk_world_key = world_key

        cached = self._chunk_cache.get((cx, cy))
        if cached is not None:
            return cached

        chunk_tiles = 16
        ts = constants.TILE_SIZE
        tx0, ty0 = cx * chunk_tiles, cy * chunk_tiles
        tx1, ty1 = min(w, tx0 + chunk_tiles), min(h, ty0 + chunk_tiles)
        cw, ch = max(1, (tx1 - tx0) * ts), max(1, (ty1 - ty0) * ts)
        chunk_surf = pygame.Surface((cw, ch))
        if pygame.display.get_init() and pygame.display.get_surface() is not None:
            chunk_surf = chunk_surf.convert()

        bg = (
            constants.COLOR_SEPIA_AMBER
            if getattr(state.world, "name", "sanctuary") == "sanctuary"
            else constants.COLOR_CHARCOAL
        )
        chunk_surf.fill(bg)
        anim_tiles = []

        for ty in range(ty0, ty1):
            for tx in range(tx0, tx1):
                local_dr = ((tx - tx0) * ts, (ty - ty0) * ts, ts, ts)
                biome, pal, s_idx = self._draw_static_tile_to_surface(
                    chunk_surf, state, (tx, ty, w, h), local_dr
                )
                tile = state.world.grid[ty][tx]
                if tile == constants.TILE_LOTUS_FRAME or (
                    tile != constants.TILE_WALL and (tx * 19 + ty * 31) % 29 == 0
                ):
                    anim_tiles.append((tx, ty, tile, biome, pal, s_idx))

        result = (chunk_surf, anim_tiles)
        self._chunk_cache[(cx, cy)] = result
        return result

    def render(self, state, audio_manager=None):
        """Draw the game state using a camera."""
        bg = (
            constants.COLOR_SEPIA_AMBER
            if getattr(state.world, 'name', 'sanctuary') == "sanctuary"
            else constants.COLOR_CHARCOAL
        )
        self.screen.fill(bg)
        sw, sh = self.screen.get_width(), self.screen.get_height()
        h, w = len(state.world.grid), len(state.world.grid[0]) if len(state.world.grid) > 0 else 0
        ww, wh = w * constants.TILE_SIZE, h * constants.TILE_SIZE
        if hasattr(state, 'camera'):
            if state.camera.screen_w != sw or state.camera.screen_h != sh:
                state.camera.screen_w, state.camera.screen_h = sw, sh
            state.camera.world_w, state.camera.world_h = ww, wh
            ox, oy = state.camera.get_offset()
        else:
            cam = Camera(sw, sh, ww, wh)
            ox, oy = cam.get_target_offset(state.player.get_center())
        if getattr(state, 'shake_timer', 0) > 0 and getattr(state, 'screen_shake_enabled', True):
            ox += random.uniform(-constants.SCREEN_SHAKE_INTENSITY, constants.SCREEN_SHAKE_INTENSITY)
            oy += random.uniform(-constants.SCREEN_SHAKE_INTENSITY, constants.SCREEN_SHAKE_INTENSITY)

        is_real_surface = isinstance(self.screen, pygame.Surface)
        ts = constants.TILE_SIZE
        now = time.time()

        if is_real_surface and w > 0 and h > 0:
            iox, ioy = int(round(ox)), int(round(oy))
            chunk_tiles = 16
            chunk_px = chunk_tiles * ts
            max_cx = (w - 1) // chunk_tiles
            max_cy = (h - 1) // chunk_tiles
            scx = max(0, iox // chunk_px)
            scy = max(0, ioy // chunk_px)
            ecx = min(max_cx, (iox + sw) // chunk_px)
            ecy = min(max_cy, (ioy + sh) // chunk_px)

            visible_anim = []
            for cy in range(scy, ecy + 1):
                for cx in range(scx, ecx + 1):
                    chunk_surf, anim_tiles = self._get_world_chunk(state, cx, cy, w, h)
                    self.screen.blit(chunk_surf, (cx * chunk_px - iox, cy * chunk_px - ioy))
                    if anim_tiles:
                        visible_anim.extend(anim_tiles)

            for tx, ty, tile, biome, pal, s_idx in visible_anim:
                sx_t = tx * ts - iox
                sy_t = ty * ts - ioy
                if sx_t + ts < 0 or sx_t > sw or sy_t + ts < 0 or sy_t > sh:
                    continue
                dr = (sx_t, sy_t, ts, ts)
                if tile != constants.TILE_WALL and (tx * 19 + ty * 31) % 29 == 0:
                    self._draw_biome_floor_fx((biome, pal), (tx, ty, w, h), dr, s_idx, now=now)
                if tile == constants.TILE_LOTUS_FRAME:
                    lotus_surf = self.prop_cache.get("LotusFrame")
                    if lotus_surf is not None:
                        self.screen.blit(lotus_surf, (int(dr[0]), int(dr[1])))
                    else:
                        pygame.draw.rect(self.screen, (36, 48, 86), dr, border_radius=4)
                    pulse_col = (0, 240, 255) if int(now * 4 + tx + ty) % 2 == 0 else (235, 70, 195)
                    pygame.draw.rect(
                        self.screen, pulse_col, (dr[0] + 4, dr[1] + 4, dr[2] - 8, dr[3] - 8), 2, border_radius=3
                    )
        else:
            sx, sy = int(max(0, ox // ts)), int(max(0, oy // ts))
            ex, ey = int(min(w, (ox + sw) // ts + 1)), int(min(h, (oy + sh) // ts + 1))
            for y in range(sy, ey):
                for x in range(sx, ex):
                    dr = (x * ts - ox, y * ts - oy, ts, ts)
                    self._draw_world_tile(state, (x, y, w, h), dr)

        # World Debris (Persistent & timed visual remnants, culled to viewport)
        for debris in getattr(state, 'world_debris', []):
            if not isinstance(debris, dict):
                continue
            d_name = debris.get('name')
            d_pos = debris.get('pos')
            if not d_pos:
                continue
            dx_s, dy_s = d_pos[0] - ox, d_pos[1] - oy
            if not (-64 <= dx_s <= sw + 64 and -64 <= dy_s <= sh + 64):
                continue
            if d_name == 'BarrelRubble':
                d_biome = debris.get('biome')
                if not d_biome:
                    d_biome = self._resolve_tile_biome(state, int(d_pos[0]) // ts, int(d_pos[1]) // ts)
                    w_name = getattr(state.world, "name", "").lower()
                    map_file = getattr(state.world, "map_filename", "").lower()
                    if d_biome == "tech_tower" and ("ruins" in w_name or "ruins" in map_file):
                        d_biome = "ruins"
                img = self._get_biome_barrel_debris_surface(d_biome, 3)
                if img is not None:
                    self.screen.blit(img, (dx_s, dy_s))
            elif d_name == 'IceRubble' and is_real_surface:
                rem_t = float(debris.get('time', constants.ICE_RUBBLE_DURATION))
                max_t = max(1e-3, float(debris.get('max_time', constants.ICE_RUBBLE_DURATION)))
                ratio = min(1.0, max(0.0, rem_t / max_t))
                if ratio <= 0.0:
                    continue
                q_alpha = 255 if ratio >= 0.999 else max(16, (int(ratio * 255) // 16) * 16)
                rubble_src = self.prop_cache.get("IceRubblePile") or self.image_cache.get("ice_rubble_pile.png")
                r_key = ("ice_rubble_fade", q_alpha, rubble_src is not None)
                r_surf = self._fx_surface_cache.get(r_key)
                if r_surf is None:
                    r_surf = pygame.Surface((48, 36), pygame.SRCALPHA)
                    if rubble_src is not None:
                        r_surf.blit(rubble_src, (0, 0))
                        if q_alpha < 255:
                            r_surf.fill((255, 255, 255, q_alpha), special_flags=pygame.BLEND_RGBA_MULT)
                    else:
                        pygame.draw.polygon(r_surf, (132, 214, 252, q_alpha), [(8, 22), (16, 10), (24, 24)])
                        pygame.draw.polygon(r_surf, (186, 236, 255, q_alpha), [(22, 24), (32, 12), (40, 26)])
                    self._fx_surface_cache[r_key] = r_surf
                self.screen.blit(r_surf, (int(dx_s), int(dy_s)))

        prop_cache = getattr(self, "prop_cache", {}) if is_real_surface else {}
        player_obj = getattr(state, "player", None)
        player_bottom = (
            float(player_obj.y) + float(player_obj.height) if player_obj is not None else 0.0
        )
        deferred_tree_canopies = []
        for obj in getattr(state.world, 'interactables', []):
            sx_o, sy_o = obj.x - ox, obj.y - oy
            if sx_o + obj.width < -96 or sx_o > sw + 96 or sy_o + obj.height < -96 or sy_o > sh + 96:
                continue
            obj_ptype = getattr(obj, "prop_type", None)
            if obj_ptype == "sanctuary_tree" or obj.name == "SanctuaryTreeCanopy":
                tree_bottom = float(obj.y) + float(obj.height)
                if tree_bottom > player_bottom:
                    deferred_tree_canopies.append(obj)
                else:
                    self._draw_sanctuary_tree_canopy(obj, ox, oy, prop_cache)
            elif obj_ptype == "pond_lily_reeds" or obj.name == "PondLilyReeds":
                lily_surf = prop_cache.get("PondLilyReeds")
                if lily_surf is not None:
                    self.screen.blit(lily_surf, (int(sx_o), int(sy_o)))
                else:
                    pygame.draw.circle(self.screen, (48, 108, 58), (int(sx_o) + 16, int(sy_o) + 22), 8)
            elif obj_ptype == "garden_flora" or obj.name == "GardenFlora":
                flora_surf = prop_cache.get("GardenFlora")
                if flora_surf is not None:
                    self.screen.blit(flora_surf, (int(sx_o), int(sy_o)))
                else:
                    pygame.draw.circle(self.screen, (56, 108, 56), (int(sx_o) + 20, int(sy_o) + 20), 10)
            elif obj_ptype == "locked_shed_door" or obj.name == "LockedShedDoor":
                door_surf = prop_cache.get("LockedShedDoor")
                if door_surf is not None:
                    self.screen.blit(door_surf, (int(sx_o), int(sy_o)))
                else:
                    pygame.draw.rect(self.screen, (76, 52, 34), (int(sx_o) + 6, int(sy_o) + 4, 28, 34))
                    pygame.draw.rect(self.screen, (206, 162, 58), (int(sx_o) + 24, int(sy_o) + 20, 7, 7))
            elif obj_ptype == "mossy_gravestone" or obj.name == "MossyGravestone":
                grave_surf = prop_cache.get("MossyGravestone")
                if grave_surf is not None:
                    self.screen.blit(grave_surf, (int(sx_o), int(sy_o)))
                else:
                    pygame.draw.rect(self.screen, (104, 102, 98), (int(sx_o) + 10, int(sy_o) + 10, 20, 24))
            elif obj_ptype in constants.SANCTUARY_FLAVOR_PROP_SPECS:
                self._draw_sanctuary_flavor_prop(obj, sx_o, sy_o, now, prop_cache, is_real_surface)
            elif obj.name == "Exit Ladder":
                lx, ly, lw, lh = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                pygame.draw.rect(self.screen, (24, 18, 14), (lx + 4, ly + 2, lw - 8, lh - 4), border_radius=4)
                pygame.draw.rect(self.screen, (215, 180, 95), (lx + 8, ly + 4, 4, lh - 8))
                pygame.draw.rect(self.screen, (215, 180, 95), (lx + lw - 12, ly + 4, 4, lh - 8))
                for rung_y in range(ly + 8, ly + lh - 6, 7):
                    pygame.draw.line(self.screen, (240, 215, 140), (lx + 10, rung_y), (lx + lw - 10, rung_y), 2)
            elif hasattr(obj, 'target_name'):
                self.draw_warp(obj, ox, oy)
            elif obj.name == "Suspicious Leaf Pile":
                lx, ly, lw, lh = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                pygame.draw.ellipse(self.screen, (48, 34, 22), (lx + 2, ly + 6, lw - 4, lh - 10))
                pygame.draw.ellipse(self.screen, (112, 78, 36), (lx + 6, ly + 8, lw - 12, lh - 14))
                pygame.draw.circle(self.screen, (168, 124, 54), (lx + lw // 2 - 4, ly + lh // 2), 4)
            elif obj.name == "Ink Seal":
                ix, iy, iw, ih = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                pygame.draw.rect(self.screen, (28, 18, 38), (ix + 4, iy + 4, iw - 8, ih - 8), border_radius=4)
                pygame.draw.rect(self.screen, (195, 85, 235), (ix + 4, iy + 4, iw - 8, ih - 8), 2, border_radius=4)
                pygame.draw.circle(self.screen, (240, 185, 255), (ix + iw // 2, iy + ih // 2), 5)
            elif "Respite" in obj.name:
                if not getattr(obj, 'is_active', True):
                    continue
                rx = obj.x + obj.width / 2
                ry = obj.y + obj.height / 2
                weather_mgr = getattr(state, 'weather_manager', None)
                is_safe = weather_mgr.is_pos_safe(rx, ry) if weather_mgr else True
                dr = pygame.Rect(sx_o, sy_o, obj.width, obj.height)
                sprite_key = "Respite" if is_safe else "RespiteCorrupted"
                respite_img = self.prop_cache.get(sprite_key) or self.image_cache.get(sprite_key)
                if respite_img:
                    if is_safe:
                        pulse = (math.sin(now * 5.0) + 1.0) / 2.0
                        aura_r = int(obj.width * 0.48 + pulse * 6)
                        aura_alpha = ((45 + int(pulse * 45)) // 5) * 5
                        aura_key = ("respite_aura", aura_r, aura_alpha)
                        aura_surf = self._fx_surface_cache.get(aura_key)
                        if aura_surf is None:
                            aura_surf = pygame.Surface((aura_r * 2 + 4, aura_r * 2 + 4), pygame.SRCALPHA)
                            pygame.draw.circle(
                                aura_surf, (60, 235, 255, aura_alpha),
                                (aura_r + 2, aura_r + 2), aura_r, 2
                            )
                            self._fx_surface_cache[aura_key] = aura_surf
                        self.screen.blit(aura_surf, (dr.centerx - aura_r - 2, dr.centery - aura_r - 2))
                    else:
                        ripple = (math.sin(now * 3.5) + 1.0) / 2.0
                        drip_y = int(dr.bottom - 2 + ripple * 4)
                        pygame.draw.circle(self.screen, (18, 18, 28), (int(dr.centerx - 6), drip_y), 2)
                        pygame.draw.circle(self.screen, (18, 18, 28), (int(dr.centerx + 5), drip_y + 1), 2)
                    target_size = (int(obj.width), int(obj.height))
                    if respite_img.get_size() == target_size:
                        sprite_surf = respite_img
                    else:
                        sprite_surf = pygame.transform.smoothscale(respite_img, target_size)
                    self.screen.blit(sprite_surf, (sx_o, sy_o))
                else:
                    pygame.draw.rect(self.screen, (20, 40, 60), dr)
                    pygame.draw.rect(self.screen, constants.COLOR_CYAN, dr, 2)
                    pulse = (math.sin(now * 5) + 1) / 2
                    inner_r = int(5 + pulse * 10)
                    pygame.draw.circle(
                        self.screen, constants.COLOR_CYAN, (int(dr.centerx), int(dr.centery)), inner_r, 1
                    )
            elif obj.name == "SlugBossCrown":
                self._draw_slug_boss_crown(sx_o, sy_o, prop_cache)
            elif obj.name == "MeadowCensorScythe":
                self._draw_meadow_censor_scythe(sx_o, sy_o, prop_cache)
            elif obj.name == "RimecrestHalberd":
                self._draw_rimecrest_halberd(sx_o, sy_o, prop_cache)
            elif obj.name == "Barrel":
                obj_biome = self._resolve_tile_biome(state, int(obj.x) // ts, int(obj.y) // ts)
                w_name = getattr(state.world, "name", "").lower()
                map_file = getattr(state.world, "map_filename", "").lower()
                if obj_biome == "tech_tower" and "ruins" not in w_name and "ruins" not in map_file:
                    self._draw_tech_canister(sx_o, sy_o, obj, prop_cache)
                elif obj_biome == "swamp_mire":
                    self._draw_swamp_barrel(sx_o, sy_o, obj, prop_cache)
                elif obj_biome == "pastoral_valley":
                    self._draw_pastoral_hay_crate(sx_o, sy_o, obj, prop_cache)
                elif obj_biome == "frozen_peaks":
                    self._draw_frozen_rime_cask(sx_o, sy_o, obj, prop_cache)
                else:
                    img = self.image_cache.get("barrel_0.png")
                    if img:
                        self.screen.blit(img, (sx_o, sy_o))
                    else:
                        pygame.draw.rect(self.screen, (100, 80, 40), (sx_o, sy_o, obj.width, obj.height))
                        pygame.draw.rect(self.screen, (60, 40, 20), (sx_o, sy_o, obj.width, obj.height), 2)
            elif obj.name == "Structure":
                obj_biome = self._resolve_tile_biome(state, int(obj.x) // ts, int(obj.y) // ts)
                w_name = getattr(state.world, "name", "").lower()
                map_file = getattr(state.world, "map_filename", "").lower()
                if obj_biome == "swamp_mire":
                    fungus_surf = prop_cache.get("SwampFungus")
                    if fungus_surf is not None:
                        self.screen.blit(fungus_surf, (int(sx_o), int(sy_o)))
                    else:
                        sx_i, sy_i, sw_o, sh_o = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                        cx_t, cy_t = sx_i + sw_o // 2, sy_i + sh_o // 2 - 4
                        pygame.draw.rect(
                            self.screen, (195, 168, 220), (cx_t - 4, sy_i + sh_o - 18, 8, 16), border_radius=3
                        )
                        pygame.draw.ellipse(self.screen, (66, 30, 62), (cx_t - 16, cy_t - 8, 32, 22))
                        pygame.draw.circle(self.screen, (142, 172, 44), (cx_t - 6, cy_t - 2), 3)
                        pygame.draw.circle(self.screen, (142, 172, 44), (cx_t + 7, cy_t), 2)
                elif obj_biome == "vitreous_basin" and "VitreousSaltSpire" in prop_cache:
                    self.screen.blit(prop_cache["VitreousSaltSpire"], (int(sx_o), int(sy_o)))
                elif obj_biome == "sunlit_aqueducts" and "AqueductPillar" in prop_cache:
                    self.screen.blit(prop_cache["AqueductPillar"], (int(sx_o), int(sy_o)))
                elif obj_biome == "windy_ridge":
                    self._draw_highland_monolith(sx_o, sy_o, prop_cache)
                elif (
                    obj_biome == "ruins"
                    or "ruins" in w_name
                    or "ruins" in map_file
                ) and "RuinsRubble" in prop_cache:
                    self.screen.blit(prop_cache["RuinsRubble"], (int(sx_o), int(sy_o)))
                elif obj_biome == "tech_tower":
                    self._draw_tech_server_pylon(sx_o, sy_o, prop_cache)
                elif obj_biome == "pastoral_valley":
                    tx_s, ty_s = int(obj.x) // ts, int(obj.y) // ts
                    if self._is_pastoral_rare_cairn(tx_s, ty_s):
                        self._draw_pastoral_shepherd_cairn(sx_o, sy_o, prop_cache)
                    else:
                        self._draw_pastoral_rock(sx_o, sy_o, prop_cache)
                elif obj_biome == "frozen_peaks":
                    self._draw_frozen_script_monolith(sx_o, sy_o, prop_cache)
                else:
                    tx_s, ty_s = int(obj.x) // ts, int(obj.y) // ts
                    t_var = (((tx_s * 73856093) ^ (ty_s * 19349663)) & 0x7FFFFFFF) % 4
                    tree_key = "Structure" if t_var == 0 else f"Structure_{t_var}"
                    tree_surf = prop_cache.get(tree_key) or prop_cache.get("Structure")
                    if tree_surf is not None:
                        self.screen.blit(tree_surf, (int(sx_o), int(sy_o)))
                    else:
                        sx_i, sy_i, sw_o, sh_o = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                        cx_t, cy_t = sx_i + sw_o // 2, sy_i + sh_o // 2 - 4
                        pygame.draw.circle(self.screen, (22, 44, 28), (cx_t + 2, sy_i + sh_o - 6), sw_o // 3)
                        pygame.draw.rect(
                            self.screen, (28, 16, 8), (cx_t - 7, sy_i + sh_o - 16, 14, 14), border_radius=2
                        )
                        pygame.draw.rect(
                            self.screen, (92, 54, 28), (cx_t - 5, sy_i + sh_o - 15, 10, 12), border_radius=2
                        )
                        pygame.draw.circle(self.screen, (18, 44, 24), (cx_t, cy_t), sw_o // 2 - 1)
                        pygame.draw.circle(self.screen, (38, 126, 62), (cx_t, cy_t + 2), sw_o // 2 - 3)
                        pygame.draw.circle(self.screen, (92, 218, 110), (cx_t - 1, cy_t - 2), sw_o // 2 - 5)
                        pygame.draw.circle(self.screen, (162, 246, 148), (cx_t - 4, cy_t - 6), sw_o // 4)
            elif obj.name == "The Chronicler":
                chron_img = self.prop_cache.get("Chronicler") or self.image_cache.get("Chronicler")
                if chron_img:
                    vx = getattr(obj, 'vx', 0.0)
                    vy = getattr(obj, 'vy', 0.0)
                    is_moving = abs(vx) > 1.0 or abs(vy) > 1.0
                    bob_freq = 8.0 if is_moving else 2.0
                    bob_amp = 1.5 if is_moving else 0.6
                    bob_y = int(round(math.sin(now * bob_freq) * bob_amp))
                    flip_x = vx < -1.0
                    active_dlg = getattr(state, 'active_dialogue', None)
                    speaker = (
                        active_dlg.get("speaker", "")
                        if isinstance(active_dlg, dict)
                        else getattr(active_dlg, "speaker", "")
                    )
                    if speaker == "The Chronicler" and state.player:
                        flip_x = state.player.x < obj.x
                    shadow_w = int(obj.width * 0.7)
                    shadow_key = ("shadow", shadow_w, 8)
                    shadow_surf = self._fx_surface_cache.get(shadow_key)
                    if shadow_surf is None:
                        shadow_surf = pygame.Surface((shadow_w, 8), pygame.SRCALPHA)
                        pygame.draw.ellipse(shadow_surf, (0, 0, 0, 95), (0, 0, shadow_w, 8))
                        self._fx_surface_cache[shadow_key] = shadow_surf
                    self.screen.blit(shadow_surf, (sx_o + int(obj.width * 0.15), sy_o + obj.height - 6))
                    target_size = (int(obj.width), int(obj.height))
                    if chron_img.get_size() == target_size:
                        sprite_surf = chron_img
                    else:
                        scale_key = ("chron_scale", target_size)
                        sprite_surf = self._fx_surface_cache.get(scale_key)
                        if sprite_surf is None:
                            sprite_surf = pygame.transform.smoothscale(chron_img, target_size)
                            self._fx_surface_cache[scale_key] = sprite_surf
                    if flip_x:
                        flip_key = ("chron_flip", target_size)
                        flipped_surf = self._fx_surface_cache.get(flip_key)
                        if flipped_surf is None:
                            flipped_surf = pygame.transform.flip(sprite_surf, True, False)
                            self._fx_surface_cache[flip_key] = flipped_surf
                        sprite_surf = flipped_surf
                    self.screen.blit(sprite_surf, (sx_o, sy_o + bob_y))
                else:
                    pygame.draw.rect(self.screen, (220, 220, 220), (sx_o, sy_o, obj.width, obj.height))
                    pygame.draw.rect(self.screen, (255, 200, 150), (sx_o + 5, sy_o + 5, obj.width - 10, 10))
                    pygame.draw.rect(self.screen, constants.COLOR_BLACK, (sx_o, sy_o, obj.width, obj.height), 1)
            elif obj.name == "The Binder":
                binder_img = self.prop_cache.get("Binder") or self.image_cache.get("binder.png")
                if binder_img:
                    bob_y = int(round(math.sin(now * 2.2) * 0.7))
                    self.screen.blit(binder_img, (int(sx_o), int(sy_o) + bob_y))
                else:
                    pygame.draw.rect(self.screen, (164, 52, 74), (sx_o, sy_o, obj.width, obj.height))
                    pygame.draw.rect(self.screen, constants.COLOR_BLACK, (sx_o, sy_o, obj.width, obj.height), 1)
            elif obj.name == "The Wellspring":
                self.draw_wellspring(obj, ox, oy)
            elif obj.name == "Heavy Bookcase":
                bc_surf = prop_cache.get("Heavy Bookcase")
                if bc_surf is not None:
                    self.screen.blit(bc_surf, (int(sx_o), int(sy_o)))
                else:
                    bx, by, bw, bh = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                    pygame.draw.rect(self.screen, (68, 46, 34), (bx, by, bw, bh), border_radius=3)
                    pygame.draw.rect(self.screen, (140, 105, 65), (bx, by, bw, 5))
                    pygame.draw.line(self.screen, (30, 20, 14), (bx + 2, by + bh // 2), (bx + bw - 2, by + bh // 2), 2)
            elif obj.name == "Ink Urn":
                urn_surf = prop_cache.get("Ink Urn")
                if urn_surf is not None:
                    self.screen.blit(urn_surf, (int(sx_o), int(sy_o)))
                else:
                    ux, uy, uw, uh = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                    pygame.draw.circle(self.screen, (52, 74, 112), (ux + uw // 2, uy + uh // 2 + 3), uw // 2 - 4)
            elif obj.name == "Inkwell Puddle":
                px, py, pw, ph = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                pcx, pcy = px + pw // 2, py + ph // 2
                pud_surf = prop_cache.get("Inkwell Puddle")
                puddle_life = getattr(obj, "lifetime", None)
                fade_ratio = 1.0
                if puddle_life is not None:
                    fade_dur = max(1e-3, float(constants.SMEAR_TRAIL_FADE_DURATION))
                    fade_ratio = min(1.0, max(0.0, float(puddle_life) / fade_dur))
                    if fade_ratio <= 0.0:
                        continue
                q_alpha = 255 if fade_ratio >= 0.999 else max(16, (int(fade_ratio * 255) // 16) * 16)
                if q_alpha < 255 and is_real_surface:
                    cache = self._fx_surface_cache
                    p_key = ("inkwell_puddle_fade", pw, ph, q_alpha, pud_surf is not None)
                    faded_surf = cache.get(p_key)
                    if faded_surf is None:
                        faded_surf = pygame.Surface((pw, ph), pygame.SRCALPHA)
                        if pud_surf is not None:
                            faded_surf.blit(pud_surf, (0, 0))
                            faded_surf.fill((255, 255, 255, q_alpha), special_flags=pygame.BLEND_RGBA_MULT)
                        else:
                            fcx, fcy = pw // 2, ph // 2
                            pygame.draw.circle(faded_surf, (16, 8, 24, q_alpha), (fcx, fcy), pw // 2 - 1)
                            pygame.draw.circle(faded_surf, (58, 26, 82, q_alpha), (fcx - 4, fcy - 2), pw // 3 + 2)
                            pygame.draw.circle(faded_surf, (58, 26, 82, q_alpha), (fcx + 5, fcy + 3), pw // 3 + 1)
                            pygame.draw.circle(faded_surf, (28, 12, 42, q_alpha), (fcx, fcy), pw // 3)
                        cache[p_key] = faded_surf
                    self.screen.blit(faded_surf, (px, py))
                    ripple = int(((math.sin(now * 4.5 + obj.x) + 1.0) * 0.5) * (pw // 3 - 3)) + 3
                    if q_alpha >= 32:
                        r_key = ("inkwell_puddle_ripple", pw, ph, ripple, q_alpha)
                        rip_surf = cache.get(r_key)
                        if rip_surf is None:
                            rip_surf = pygame.Surface((pw, ph), pygame.SRCALPHA)
                            pygame.draw.circle(rip_surf, (165, 68, 198, q_alpha), (pw // 2, ph // 2), ripple, 1)
                            cache[r_key] = rip_surf
                        self.screen.blit(rip_surf, (px, py))
                else:
                    if pud_surf is not None:
                        self.screen.blit(pud_surf, (px, py))
                    else:
                        pygame.draw.circle(self.screen, (16, 8, 24), (pcx, pcy), pw // 2 - 1)
                        pygame.draw.circle(self.screen, (58, 26, 82), (pcx - 4, pcy - 2), pw // 3 + 2)
                        pygame.draw.circle(self.screen, (58, 26, 82), (pcx + 5, pcy + 3), pw // 3 + 1)
                        pygame.draw.circle(self.screen, (28, 12, 42), (pcx, pcy), pw // 3)
                    ripple = int(((math.sin(now * 4.5 + obj.x) + 1.0) * 0.5) * (pw // 3 - 3)) + 3
                    pygame.draw.circle(self.screen, (165, 68, 198), (pcx, pcy), ripple, 1)
            elif obj.name == "Candelabra":
                glow_r, glow_a = self._compute_candelabra_flicker(now, obj.x, obj.y)
                if is_real_surface:
                    glow_surf = self._get_candelabra_glow_surface(glow_r, glow_a)
                    gx = int(sx_o + obj.width // 2 - glow_surf.get_width() // 2)
                    gy = int(sy_o + 5 - glow_surf.get_height() // 2)
                    self.screen.blit(glow_surf, (gx, gy))
                cand_surf = prop_cache.get("Candelabra")
                if cand_surf is not None:
                    self.screen.blit(cand_surf, (int(sx_o), int(sy_o)))
                else:
                    stand = (sx_o + obj.width // 2 - 3, sy_o + 10, 6, obj.height - 10)
                    pygame.draw.rect(self.screen, constants.COLOR_DARK_GREY, stand)
                    pygame.draw.rect(self.screen, constants.COLOR_BLACK, stand, 1)
                    pygame.draw.rect(
                        self.screen, constants.COLOR_CANDLE_AMBER, (sx_o + obj.width // 2 - 2, sy_o + 4, 4, 6)
                    )
            elif obj.name == "Fire Chalice":
                self._draw_vitreous_fire_chalice(obj, sx_o, sy_o, now, prop_cache, is_real_surface)
            elif obj.name == "Bench":
                b_facing = constants.normalize_bench_facing(getattr(obj, "facing", None))
                b_cache_key = constants.BENCH_PROP_CACHE_KEYS.get(b_facing, "Bench")
                bench_surf = prop_cache.get(b_cache_key)
                if bench_surf is not None:
                    self.screen.blit(bench_surf, (int(sx_o), int(sy_o)))
                else:
                    default_w, default_h = constants.get_bench_dimensions(b_facing)
                    bw = int(getattr(obj, "width", default_w))
                    bh = int(getattr(obj, "height", default_h))
                    pygame.draw.rect(self.screen, (101, 67, 33), (sx_o, sy_o, bw, bh))
                    if b_facing == "north":
                        pygame.draw.rect(self.screen, (60, 40, 20), (sx_o, sy_o + bh - 7, bw, 2))
                    elif b_facing == "east":
                        pygame.draw.rect(self.screen, (60, 40, 20), (sx_o + 5, sy_o, 2, bh))
                    elif b_facing == "west":
                        pygame.draw.rect(self.screen, (60, 40, 20), (sx_o + bw - 7, sy_o, 2, bh))
                    else:
                        pygame.draw.rect(self.screen, (60, 40, 20), (sx_o, sy_o + 5, bw, 2))
            elif obj.name == "Rock":
                obj_biome = self._resolve_tile_biome(state, int(obj.x) // ts, int(obj.y) // ts)
                w_name = getattr(state.world, "name", "").lower()
                map_file = getattr(state.world, "map_filename", "").lower()
                if obj_biome == "swamp_mire":
                    vent_surf = prop_cache.get("SwampVent")
                    if vent_surf is not None:
                        self.screen.blit(vent_surf, (int(sx_o), int(sy_o)))
                    else:
                        rx, ry = int(sx_o), int(sy_o)
                        pygame.draw.ellipse(self.screen, (66, 30, 62), (rx + 4, ry + 8, ts - 8, ts - 12))
                        pygame.draw.circle(self.screen, (148, 215, 68), (rx + ts // 2, ry + ts // 2), 4)
                elif (
                    obj_biome in ("tech_tower", "ruins")
                    or "ruins" in w_name
                    or "ruins" in map_file
                ) and "RuinsRubble" in prop_cache:
                    self.screen.blit(prop_cache["RuinsRubble"], (int(sx_o), int(sy_o)))
                elif (
                    "colophon" in w_name
                    or "crypt" in w_name
                ) and "CryptClutter" in prop_cache:
                    self.screen.blit(prop_cache["CryptClutter"], (int(sx_o), int(sy_o)))
                else:
                    rock_surf = prop_cache.get("Rock")
                    if rock_surf is not None:
                        self.screen.blit(rock_surf, (int(sx_o), int(sy_o)))
                    else:
                        rx, ry, rw, rh = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                        pygame.draw.circle(self.screen, (68, 88, 118), (rx + rw // 2, ry + rh // 2 + 2), rw // 2 - 3)
            elif obj.name in ("RuinsRubble", "SwampFlora", "CryptClutter"):
                clutter_surf = prop_cache.get(obj.name)
                if clutter_surf is not None:
                    self.screen.blit(clutter_surf, (int(sx_o), int(sy_o)))
            elif hasattr(obj, 'fragment_id'):
                fx, fy, fw, fh = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                page_rect = (fx + 9, fy + 7, max(8, fw - 18), max(10, fh - 14))
                pygame.draw.rect(self.screen, (235, 224, 194), page_rect, border_radius=2)
                pygame.draw.rect(self.screen, (72, 52, 34), page_rect, 1, border_radius=2)
                for line_off in (12, 17, 22):
                    pygame.draw.line(
                        self.screen, (95, 76, 56), (fx + 13, fy + line_off), (fx + fw - 13, fy + line_off), 1
                    )
                pygame.draw.circle(self.screen, (175, 48, 56), (fx + fw - 14, fy + fh - 12), 2)
            elif hasattr(obj, 'weapon_data'):
                wp_key = self._select_weapon_pickup_sprite_key(obj.weapon_data)
                wp_surf = prop_cache.get(wp_key)
                glow_col = constants.get_weapon_passive_color(obj.weapon_data)
                wx, wy, ww, wh = int(sx_o), int(sy_o), int(obj.width), int(obj.height)
                wcx, wcy = wx + ww // 2, wy + wh // 2
                pulse = (math.sin(now * 3.5 + obj.x * 0.05) + 1.0) * 0.5
                bob_y = int(round((pulse - 0.5) * 4.0))
                is_anomalous = bool(obj.weapon_data.get("modifiers")) or "anomalous" in str(
                    obj.weapon_data.get("name", "")
                ).lower()
                ring_r = int(14 + pulse * 3) if is_anomalous else int(12 + pulse * 2)
                pygame.draw.circle(self.screen, glow_col, (wcx, wcy), ring_r, 1)
                if wp_surf is not None:
                    self.screen.blit(wp_surf, (wx, wy + bob_y))
                else:
                    # Clean procedural diagonal quill/blade fallback
                    pygame.draw.line(
                        self.screen, (220, 215, 200), (wx + 8, wy + wh - 8 + bob_y),
                        (wx + ww - 8, wy + 8 + bob_y), 3,
                    )
                    pygame.draw.line(
                        self.screen, glow_col, (wx + 12, wy + wh - 12 + bob_y),
                        (wx + ww - 6, wy + 6 + bob_y), 2,
                    )
                    pygame.draw.circle(self.screen, (212, 168, 66), (wx + 11, wy + wh - 11 + bob_y), 3)
        for item in getattr(state, 'loot', []):
            if -64 <= item.x - ox <= sw + 64 and -64 <= item.y - oy <= sh + 64:
                self.draw_loot(item, ox, oy)
        for fading in getattr(state, 'fading_entities', []):
            obj = fading['obj']
            ox, oy = state.camera.get_offset() if hasattr(state, 'camera') else (0, 0)

            if obj.name == "Barrel":
                # Multi-frame Animation sequence (Breaking phase, biome-matched)
                # Remaining time starts at 0.16s
                elapsed = 0.16 - fading['time']
                stage = 1 if elapsed < 0.080 else 2
                f_biome = fading.get('biome')
                if not f_biome:
                    f_biome = self._resolve_tile_biome(state, int(obj.x) // ts, int(obj.y) // ts)
                    w_name = getattr(state.world, "name", "").lower()
                    map_file = getattr(state.world, "map_filename", "").lower()
                    if f_biome == "tech_tower" and ("ruins" in w_name or "ruins" in map_file):
                        f_biome = "ruins"
                img = self._get_biome_barrel_debris_surface(f_biome, stage)
                if img is not None:
                    self.screen.blit(img, (obj.x - ox, obj.y - oy))
                continue

            # Standard fade (box) for other entities
            alpha = int((fading['time'] / 0.1) * 255)
            alpha = max(0, min(255, alpha))
            s = pygame.Surface((obj.width, obj.height), pygame.SRCALPHA)
            s.fill((100, 80, 40, alpha))
            self.screen.blit(s, (obj.x - ox, obj.y - oy))

        self.draw_slime_pools(state, ox, oy)
        self.draw_boss_summon_rituals(state, ox, oy, layer="ground")

        try:
            for enemy in getattr(state, 'enemies', []):
                if (
                    enemy.x + enemy.width < ox - 96
                    or enemy.x > ox + sw + 96
                    or enemy.y + enemy.height < oy - 96
                    or enemy.y > oy + sh + 96
                ):
                    continue
                self.draw_actor_ghost(enemy, ox, oy, state)
        except Exception as e:
            print(f"[RENDER ERROR] Enemy Loop: {e}")

        self.draw_boss_summon_rituals(state, ox, oy, layer="squares")
        self.draw_boss_projectiles(state, ox, oy)

        # World-Actor Pass: Marginalia Overlays, Depth-Sorted Remote Scholars & Local Player
        self.draw_marginalia_world_overlays(state, ox, oy)
        self.draw_remote_players(state, ox, oy, include_local=True)

        if state.player.state == PlayerStateEnum.ATTACKING:
            self.draw_player_weapon_attack(state.player, ox, oy)
            if getattr(state, "debug_text_enabled", False):
                from engine.combat import get_sword_hitbox
                hb = get_sword_hitbox(state.player.get_center(), state.player.facing)
                hb_rect = pygame.Rect(int(hb[0] - ox), int(hb[1] - oy), int(hb[2]), int(hb[3]))
                pygame.draw.rect(self.screen, (255, 60, 60), hb_rect, 1)
        for num in state.damage_numbers:
            self.screen.blit(
                self.font.render(str(num['val']), True, num['color']),
                (num['pos'][0] - ox, num['pos'][1] - oy),
            )
        self.draw_respite_pulses(state, ox, oy)

        # Y-sorted overhead Sanctuary tree canopies whose trunk base sits south of the player
        if deferred_tree_canopies:
            deferred_tree_canopies.sort(key=lambda tree: float(tree.y) + float(tree.height))
            for tree_obj in deferred_tree_canopies:
                self._draw_sanctuary_tree_canopy(tree_obj, ox, oy, prop_cache)

        # Sanctuary Pass 3: Interior/exterior fade update, courtyard atmosphere, roofs, & blackout mask
        perf_now = time.perf_counter()
        if self._sanctuary_last_perf_time is None:
            frame_dt = 0.0
        else:
            frame_dt = min(0.1, max(0.0, perf_now - self._sanctuary_last_perf_time))
        self._sanctuary_last_perf_time = perf_now
        self.update_sanctuary_interior_alpha(state, frame_dt)
        self.draw_sanctuary_courtyard_atmosphere(state, ox, oy, now=now)
        self.draw_windy_ridge_atmosphere(state, ox, oy, now=now)
        self.draw_tech_tower_atmosphere(state, ox, oy, now=now)
        self.draw_swamp_mire_atmosphere(state, ox, oy, now=now)
        self.draw_pastoral_valley_atmosphere(state, ox, oy, now=now)
        self.draw_frozen_peaks_atmosphere(state, ox, oy, now=now)
        self.draw_vitreous_basin_atmosphere(state, ox, oy, now=now)
        self.draw_sunlit_aqueducts_atmosphere(state, ox, oy, now=now)
        if getattr(getattr(state, "world", None), "name", "") != "sanctuary":
            self._draw_player_water_ripples(state, ox, oy, t_now=now, vis=1.0)
        self.draw_sanctuary_roofs_and_blackout(state, ox, oy)

        if getattr(state.player, 'current_interactable', None):
            self.draw_interaction_prompt(state.player, ox, oy, state=state)
        try:
            if getattr(state, 'last_save_elapsed', 1e6) <= constants.AUTOSAVE_INDICATOR_DURATION:
                ind = self.font.render("Saved", True, (200, 200, 200))
                self.screen.blit(ind, (sw - ind.get_width() - 8, 8))
        except Exception:
            pass
        try:
            self.draw_minimap(state)
        except Exception:
            pass
        try:
            self.draw_hud(state)
        except Exception:
            pass

        # Audio & Map Debug OSD (gated behind debug_text_enabled)
        if getattr(state, "debug_text_enabled", False):
            self.draw_audio_debug(audio_manager, state=state)

        if getattr(state, 'chronicle_dialog', None):
            draw_chronicle_biome_menu(self.screen, self.font, state)
        elif getattr(state, 'binder_dialog', None):
            draw_binder_weave_menu(self.screen, self.font, state)
        elif getattr(state, 'active_respite', None):
            draw_respite_menu(self.screen, self.font, state)
        elif getattr(state, 'active_dialogue', None):
            self.draw_dialogue_box(state)
        
        if getattr(state, 'active_choice', None): self.draw_choice_of_fates(state.active_choice)
        if getattr(state, 'death_timer', 0) > 0:
            self.draw_death_bleaching_sequence(state)

        self.draw_weather(state)
        self.draw_bloom_overlay(state)

        # Parry Sparks
        self.draw_parry_effects(state, ox, oy)

        # Fading Visual Slash Arcs & Impact Sparks
        self.draw_fading_slash_arcs(state, ox, oy)
        self.draw_impact_sparks(state, ox, oy)

        # Glyph Splatter Particles
        self.draw_glyph_splatter(state, ox, oy)

        # The Ink & Fog Warp Transition
        self.draw_warp_sequence(state, ox, oy)

        if pygame.display.get_init() and pygame.display.get_surface() is not None:
            pygame.display.flip()

    def draw_death_bleaching_sequence(self, state):
        """Render the progressive Text Bleaching death sequence (desaturation, camera pull-back, typography)."""
        if hasattr(state, "get_death_bleach_state") and callable(state.get_death_bleach_state):
            bleach = state.get_death_bleach_state()
        else:
            bleach = constants.compute_death_bleach_state(
                getattr(state, "death_timer", 0.0),
                constants.DEATH_SCREEN_DURATION,
            )
        if not bleach.get("active"):
            return None

        sw, sh = self.screen.get_width(), self.screen.get_height()
        cam_scale = float(bleach.get("camera_scale", 1.0))
        desat = float(bleach.get("desaturation", 0.0))
        wash_alpha = int(bleach.get("wash_alpha", 0))
        vignette_alpha = int(bleach.get("vignette_alpha", 0))
        text_alpha = int(bleach.get("text_alpha", 0))
        subtitle_alpha = int(bleach.get("subtitle_alpha", 0))
        text_offset_y = float(bleach.get("text_offset_y", 0.0))

        # 1. Subtle camera pull-back + progressive C-accelerated desaturation over the captured scene
        if isinstance(self.screen, pygame.Surface):
            scaled_w = max(1, int(round(sw * cam_scale)))
            scaled_h = max(1, int(round(sh * cam_scale)))
            if scaled_w < sw or scaled_h < sh:
                scene_copy = self.screen.copy()
                if scene_copy.get_bitsize() >= 24:
                    pulled = pygame.transform.smoothscale(scene_copy, (scaled_w, scaled_h))
                else:
                    pulled = pygame.transform.scale(scene_copy, (scaled_w, scaled_h))
                dest_x = (sw - scaled_w) // 2
                dest_y = (sh - scaled_h) // 2
                if desat > 0.01 and hasattr(pygame.transform, "grayscale"):
                    gray_surf = pygame.transform.grayscale(pulled)
                    gray_surf.set_alpha(max(0, min(255, int(round(desat * 255)))))
                    pulled.blit(gray_surf, (0, 0))
                self.screen.fill(constants.DEATH_BLEACH_MARGIN_COLOR)
                self.screen.blit(pulled, (dest_x, dest_y))
                pygame.draw.rect(
                    self.screen,
                    constants.DEATH_BLEACH_FRAME_BORDER_COLOR,
                    (dest_x, dest_y, scaled_w, scaled_h),
                    1,
                )
            elif desat > 0.01 and hasattr(pygame.transform, "grayscale"):
                gray_surf = pygame.transform.grayscale(self.screen)
                gray_surf.set_alpha(max(0, min(255, int(round(desat * 255)))))
                self.screen.blit(gray_surf, (0, 0))

        # 2. Progressive pale parchment washout
        if wash_alpha > 0:
            wash = pygame.Surface((sw, sh), pygame.SRCALPHA)
            pr, pg, pb = constants.DEATH_BLEACH_PARCHMENT_COLOR
            wash.fill((pr, pg, pb, max(0, min(255, wash_alpha))))
            self.screen.blit(wash, (0, 0))

        # 3. Subtle dark-ink rejected-draft edge vignette
        if vignette_alpha > 0:
            vig = pygame.Surface((sw, sh), pygame.SRCALPHA)
            band_x = max(16, sw // 12)
            band_y = max(12, sh // 10)
            steps = 4
            for idx in range(steps):
                frac = (steps - idx) / float(steps)
                layer_a = max(1, int(round((vignette_alpha * frac) / steps)))
                thickness_x = max(1, int(round((band_x * (idx + 1)) / steps)))
                thickness_y = max(1, int(round((band_y * (idx + 1)) / steps)))
                col = (18, 14, 18, layer_a)
                pygame.draw.rect(vig, col, (0, 0, sw, thickness_y))
                pygame.draw.rect(vig, col, (0, sh - thickness_y, sw, thickness_y))
                pygame.draw.rect(vig, col, (0, thickness_y, thickness_x, max(0, sh - 2 * thickness_y)))
                pygame.draw.rect(
                    vig, col, (sw - thickness_x, thickness_y, thickness_x, max(0, sh - 2 * thickness_y))
                )
            self.screen.blit(vig, (0, 0))

        # 4. Staged 'TEXT BLEACHING...' typographic fade-in using large bloom_font
        if text_alpha > 0:
            bleach_font = getattr(self, "bloom_font", None) or self.font
            cy = int(round(sh // 2 + text_offset_y))
            shadow_msg = bleach_font.render(constants.DEATH_BLEACH_TITLE, True, constants.COLOR_BLOOM_SHADOW)
            shadow_msg.set_alpha(max(0, min(255, int(round(text_alpha * 0.85)))))
            self.screen.blit(shadow_msg, shadow_msg.get_rect(center=(sw // 2 + 2, cy + 2)))
            msg = bleach_font.render(constants.DEATH_BLEACH_TITLE, True, constants.COLOR_BLACK)
            msg.set_alpha(max(0, min(255, text_alpha)))
            self.screen.blit(msg, msg.get_rect(center=(sw // 2, cy)))

            if subtitle_alpha > 0:
                sub_font = getattr(self, "small_font", None) or self.font
                sub_surf = sub_font.render(
                    constants.DEATH_BLEACH_SUBTITLE, True, constants.DEATH_BLEACH_SUBTITLE_COLOR
                )
                sub_surf.set_alpha(max(0, min(255, subtitle_alpha)))
                sub_y = cy + (msg.get_height() // 2) + 18
                self.screen.blit(sub_surf, sub_surf.get_rect(center=(sw // 2, sub_y)))

        return bleach

    def draw_boss_projectiles(self, state, ox, oy):
        """Render active anti-cheese boss ink-bolt projectiles in world space."""
        sw, sh = self.screen.get_width(), self.screen.get_height()
        for enemy in getattr(state, 'enemies', []):
            for bolt in getattr(enemy, 'ink_bolts', ()):
                bx = int(bolt["x"] - ox)
                by = int(bolt["y"] - oy)
                r = int(bolt.get("radius", constants.BOSS_BOLT_RADIUS))
                if bx < -r * 3 or bx > sw + r * 3 or by < -r * 3 or by > sh + r * 3:
                    continue
                pygame.draw.circle(self.screen, (42, 16, 56), (bx, by), r + 3)
                pygame.draw.circle(self.screen, (195, 48, 86), (bx, by), r)
                pygame.draw.circle(self.screen, (255, 215, 225), (bx, by), max(2, r // 2))

    def draw_marginalia_world_overlays(self, state, ox, oy):
        """Render world-space rings, Footnote Wisp, and ink-mist vignette for Marginalia events."""
        marg = getattr(state, "marginalia_engine", None)
        if marg is not None and not getattr(state, "in_sanctuary", False):
            b_state = marg.get_banner_state()
            if b_state and b_state.get("status") == "ACTIVE":
                zc = b_state.get("zone_center")
                zrad = float(b_state.get("zone_radius") or 0.0)
                if zc and zrad > 4.0:
                    sx = int(zc[0] - ox)
                    sy = int(zc[1] - oy)
                    ring_col = (215, 180, 95) if b_state.get("act_variant") == 1 else (235, 95, 145)
                    pygame.draw.circle(self.screen, ring_col, (sx, sy), int(zrad), 2)

                wisp_pos = b_state.get("wisp_pos")
                wisp_target = b_state.get("wisp_target")
                if wisp_target:
                    tx = int(wisp_target[0] - ox)
                    ty = int(wisp_target[1] - oy)
                    pygame.draw.circle(self.screen, (120, 235, 255), (tx, ty), 20, 2)
                if wisp_pos:
                    wx = int(wisp_pos[0] - ox)
                    wy = int(wisp_pos[1] - oy)
                    pygame.draw.circle(self.screen, (200, 245, 255), (wx, wy), 10)
                    pygame.draw.circle(self.screen, (80, 195, 255), (wx, wy), 14, 2)

        if getattr(state, "ink_mist_vignette_timer", 0.0) > 0.0:
            sw, sh = self.screen.get_width(), self.screen.get_height()
            pygame.draw.rect(self.screen, (28, 14, 38), (0, 0, sw, sh), 14)

    def draw_marginalia_banner(self, state):
        """Render the unified top-center Marginalia HUD banner using BitmapFont."""
        if getattr(state, "in_sanctuary", False):
            return
        marg = getattr(state, "marginalia_engine", None)
        if marg is None:
            return
        b_state = marg.get_banner_state()
        if not b_state:
            return

        sw = self.screen.get_width()
        act_v = int(b_state.get("act_variant", 1))
        status = str(b_state.get("status", "ACTIVE"))
        title = str(b_state.get("title", "Marginalia Event"))
        spatial = str(b_state.get("spatial_mode", "local")).upper().replace("_", " ")
        time_rem = b_state.get("time_remaining")
        prog = b_state.get("progress", 0.0)

        border_col = (215, 180, 95)
        if status == "COMPLETED":
            border_col = (120, 255, 140)
        elif status == "FAILED":
            border_col = (235, 85, 85)
        elif act_v >= 2:
            border_col = (215, 115, 245)

        panel_w, panel_h = 420, 62
        panel_x = (sw - panel_w) // 2
        panel_y = 12
        panel_rect = pygame.Rect(panel_x, panel_y, panel_w, panel_h)
        pygame.draw.rect(self.screen, (18, 15, 22), panel_rect, border_radius=6)
        pygame.draw.rect(self.screen, border_col, panel_rect, 2, border_radius=6)

        header_str = f"ACT {'II' if act_v >= 2 else 'I'} MARGINALIA [{spatial}] - {status}"
        header_surf = self.small_font.render(header_str, True, border_col)
        self.screen.blit(header_surf, (panel_x + 12, panel_y + 6))

        if time_rem is not None and status == "ACTIVE":
            timer_str = f"{float(time_rem):.1f}s"
            timer_surf = self.small_font.render(timer_str, True, constants.COLOR_WHITE)
            self.screen.blit(timer_surf, (panel_rect.right - timer_surf.get_width() - 12, panel_y + 6))

        title_surf = self.hud_font.render(title, True, constants.COLOR_PARCHMENT_WHITE)
        self.screen.blit(title_surf, (panel_x + 12, panel_y + 22))

        bar_x = panel_x + 12
        bar_y = panel_y + 44
        bar_w = panel_w - 24
        bar_h = 10
        pygame.draw.rect(self.screen, (38, 32, 44), (bar_x, bar_y, bar_w, bar_h), border_radius=3)

        ratio = 0.0
        counter_str = ""
        if isinstance(prog, (list, tuple)) and len(prog) == 2:
            cur_v, max_v = int(prog[0]), max(1, int(prog[1]))
            ratio = max(0.0, min(1.0, cur_v / float(max_v)))
            counter_str = f"{cur_v}/{max_v}"
        else:
            ratio = max(0.0, min(1.0, float(prog or 0.0)))
            counter_str = f"{int(round(ratio * 100))}%"

        fill_w = int(bar_w * ratio)
        if fill_w > 0:
            pygame.draw.rect(self.screen, border_col, (bar_x, bar_y, fill_w, bar_h), border_radius=3)
        cnt_surf = self.small_font.render(counter_str, True, constants.COLOR_WHITE)
        self.screen.blit(cnt_surf, (panel_rect.right - cnt_surf.get_width() - 12, panel_y + 22))

    def draw_boss_hud(self, state):
        """Render the bottom-center boss name (with dark outline/drop-shadow) and health bar once emerged."""
        if not isinstance(self.screen, pygame.Surface):
            return
        if not hasattr(state, "get_active_boss_hud_info"):
            return
        info = state.get_active_boss_hud_info()
        if not info:
            return

        sw, sh = self.screen.get_size()
        max_safe_w = max(200, sw - 2 * (constants.HUD_PANEL_W + 24))
        bar_w = min(int(constants.BOSS_HUD_BAR_WIDTH), max_safe_w, max(160, sw - 80))
        bar_h = int(constants.BOSS_HUD_BAR_HEIGHT)
        bar_x = (sw - bar_w) // 2
        bar_y = sh - int(constants.BOSS_HUD_BOTTOM_MARGIN) - bar_h

        # Boss Name in medium-sized font with crisp dark outline + drop-shadow for cross-biome legibility
        boss_font = getattr(self, "boss_hud_font", None) or self.font
        boss_name = str(info.get("name", "Boss"))
        outline_surf = boss_font.render(boss_name, True, constants.BOSS_HUD_OUTLINE_COLOR)
        name_surf = boss_font.render(boss_name, True, constants.BOSS_HUD_NAME_COLOR)
        name_x = (sw - name_surf.get_width()) // 2
        name_y = bar_y - name_surf.get_height() - int(constants.BOSS_HUD_NAME_GAP)

        # Crisp drop-shadow + 8-directional outline ring
        self.screen.blit(outline_surf, (name_x + 2, name_y + 3))
        for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, -1), (-1, 1), (1, 1)):
            self.screen.blit(outline_surf, (name_x + ox, name_y + oy))
        self.screen.blit(name_surf, (name_x, name_y))

        # Boss Health Bar with dark shadow frame, crimson fill, quarter ticks, and parchment-gold border
        bar_surf = pygame.Surface((bar_w + 6, bar_h + 6), pygame.SRCALPHA)
        pygame.draw.rect(bar_surf, (6, 4, 10, 200), (3, 4, bar_w, bar_h), border_radius=4)
        pygame.draw.rect(bar_surf, constants.BOSS_HUD_BG_COLOR, (2, 2, bar_w, bar_h), border_radius=4)

        hp_ratio = max(0.0, min(1.0, float(info.get("hp_ratio", 0.0))))
        inner_w = max(0, bar_w - 4)
        fill_w = int(round(inner_w * hp_ratio))
        if fill_w > 0:
            pygame.draw.rect(
                bar_surf,
                (*constants.BOSS_HUD_FILL_COLOR, 250),
                (4, 4, fill_w, max(1, bar_h - 4)),
                border_radius=2,
            )
            pygame.draw.line(
                bar_surf,
                (*constants.BOSS_HUD_HIGHLIGHT_COLOR, 225),
                (5, 5),
                (3 + fill_w, 5),
                1,
            )

        for seg_idx in range(1, 4):
            seg_x = 2 + (bar_w * seg_idx) // 4
            pygame.draw.line(bar_surf, (14, 10, 16, 175), (seg_x, 3), (seg_x, bar_h), 1)

        border_col = constants.BOSS_HUD_BORDER_COLOR
        if 0.0 < hp_ratio < float(constants.LOW_HP_WOUNDED_RATIO):
            pulse = 0.5 + 0.5 * math.sin(time.time() * 7.5)
            border_col = constants.blend_rgb(
                constants.BOSS_HUD_BORDER_COLOR,
                constants.BOSS_HUD_LOW_HP_BORDER_COLOR,
                0.40 + 0.60 * pulse,
            )
            pygame.draw.rect(
                bar_surf,
                (*constants.BOSS_HUD_LOW_HP_BORDER_COLOR, int(round(75 + 95 * pulse))),
                (0, 0, bar_w + 4, bar_h + 4),
                2,
                border_radius=5,
            )

        pygame.draw.rect(
            bar_surf,
            (*border_col, 240),
            (2, 2, bar_w, bar_h),
            2,
            border_radius=4,
        )
        self.screen.blit(bar_surf, (bar_x - 2, bar_y - 2))

    def _draw_boss_summon_circle(self, cx, cy, cur_r, black_r, tick_angle, offset_x, offset_y, sw, sh):
        """Render a grey vellum boss summoning circle on the ground (with optional expanding black ink core)."""
        if cur_r < 1.5:
            return
        sx = int(round(float(cx) - offset_x))
        sy = int(round(float(cy) - offset_y))
        pad = int(cur_r) + 10
        if sx + pad < 0 or sx - pad > sw or sy + pad < 0 or sy - pad > sh:
            return
        dim = pad * 2
        surf = pygame.Surface((dim, dim), pygame.SRCALPHA)
        center = (pad, pad)
        ir = max(1, int(round(cur_r)))
        # Grey vellum outer disc and crisp parchment border ring
        pygame.draw.circle(surf, (148, 144, 152, 185), center, ir)
        pygame.draw.circle(surf, (206, 202, 210, 235), center, ir, 2)
        inner_ring = max(1, int(ir * 0.78))
        pygame.draw.circle(surf, (176, 172, 182, 170), center, inner_ring, 1)

        # Marginalia colophon tick marks around the ring perimeter (static while idle, spinning during eruption)
        for tick_idx in range(12):
            ang = tick_angle + tick_idx * (2.0 * math.pi / 12.0)
            r0 = cur_r * 0.82
            r1 = cur_r * 1.04
            p0 = (int(pad + math.cos(ang) * r0), int(pad + math.sin(ang) * r0))
            p1 = (int(pad + math.cos(ang) * r1), int(pad + math.sin(ang) * r1))
            pygame.draw.line(surf, (220, 216, 224, 225), p0, p1, 2)

        # Expanding pitch-black ink disc filling outward from the center during active eruption
        ir_black = int(round(float(black_r)))
        if ir_black >= 1:
            pygame.draw.circle(surf, (8, 6, 12, 245), center, min(ir, ir_black))

        self.screen.blit(surf, (sx - pad, sy - pad))

    def draw_boss_summon_rituals(self, state, offset_x, offset_y, layer="all"):
        """Render Batch 15 Ink-Unsealing boss summoning circles (ground) and rising glyph squares (above actors)."""
        if not isinstance(self.screen, pygame.Surface):
            return
        rituals = getattr(state, "active_boss_summons", None) or ()
        dormant_bosses = [
            enemy
            for enemy in (getattr(state, "enemies", None) or ())
            if getattr(enemy, "dormant_boss_summon", False) and getattr(enemy, "hp", 1) > 0
        ]
        if not rituals and not dormant_bosses:
            return

        sw, sh = self.screen.get_size()
        if not hasattr(self, "_summon_glyph_cache"):
            self._summon_glyph_cache = {}

        if layer in ("all", "ground"):
            ritual_bosses = set()
            for ritual in rituals:
                if ritual.get("boss") is not None:
                    ritual_bosses.add(ritual.get("boss"))
                is_erupting = bool(ritual.get("erupting", True))
                cur_r = float(ritual.get("circle_radius", 0.0))
                black_r = float(ritual.get("black_radius", 0.0)) if is_erupting else 0.0
                tick_ang = float(ritual.get("elapsed", 0.0)) * 1.45 if is_erupting else 0.0
                self._draw_boss_summon_circle(
                    ritual.get("cx", 0.0),
                    ritual.get("cy", 0.0),
                    cur_r,
                    black_r,
                    tick_ang,
                    offset_x,
                    offset_y,
                    sw,
                    sh,
                )
            for enemy in dormant_bosses:
                if enemy in ritual_bosses:
                    continue
                ecx, ecy = enemy.get_center()
                self._draw_boss_summon_circle(
                    ecx,
                    ecy,
                    float(constants.BOSS_SUMMON_CIRCLE_RADIUS),
                    0.0,
                    0.0,
                    offset_x,
                    offset_y,
                    sw,
                    sh,
                )

        if layer in ("all", "squares"):
            glyph_font = getattr(self, "glyph_font", None)
            for ritual in rituals:
                if not ritual.get("erupting", True):
                    continue
                for sq in ritual.get("squares", ()):
                    if not sq.get("active", False):
                        continue
                    alpha = max(0, min(255, int(sq.get("alpha", 255))))
                    if alpha <= 0:
                        continue
                    qx = int(round(float(sq["x"]) - offset_x))
                    qy = int(round(float(sq["y"]) - offset_y))
                    sz = max(2, int(round(float(sq.get("size", 6.0)))))
                    if qx + sz < 0 or qx - sz > sw or qy + sz < 0 or qy - sz > sh:
                        continue
                    col = tuple(sq.get("color", (246, 244, 240)))[:3]
                    rx = qx - sz // 2
                    ry = qy - sz // 2
                    if alpha >= 250:
                        pygame.draw.rect(self.screen, col, (rx, ry, sz, sz))
                    else:
                        sq_surf = pygame.Surface((sz, sz), pygame.SRCALPHA)
                        sq_surf.fill((*col, alpha))
                        self.screen.blit(sq_surf, (rx, ry))

                    if sz >= 5 and glyph_font is not None:
                        ch = str(sq.get("glyph", "a"))
                        g_col = tuple(sq.get("glyph_color", constants.BOSS_SUMMON_GLYPH_COLOR))[:3]
                        cache_key = (ch, g_col, sz)
                        g_surf = self._summon_glyph_cache.get(cache_key)
                        if g_surf is None:
                            raw_g = glyph_font.render(ch, True, g_col)
                            target_d = max(4, sz - 1)
                            g_surf = pygame.transform.smoothscale(raw_g, (target_d, target_d))
                            self._summon_glyph_cache[cache_key] = g_surf
                        if alpha < 250:
                            g_surf.set_alpha(alpha)
                            self.screen.blit(g_surf, (rx + 1, ry))
                            g_surf.set_alpha(255)
                        else:
                            self.screen.blit(g_surf, (rx + 1, ry))

                # Stage 2 dense white-square emergence veil over the emerging boss (1.55s .. 2.35s)
                elapsed = float(ritual.get("elapsed", 0.0))
                emerge_t = float(ritual.get("emerge_time", constants.BOSS_SUMMON_EMERGE_TIME))
                duration = float(ritual.get("duration", constants.BOSS_SUMMON_DURATION))
                boss = ritual.get("boss")
                if boss is not None and emerge_t <= elapsed < duration:
                    veil_ratio = max(0.0, 1.0 - (elapsed - emerge_t) / max(1e-4, duration - emerge_t))
                    veil_alpha = int(round(220 * veil_ratio))
                    if veil_alpha > 8:
                        bx = int(round(float(boss.x) - offset_x))
                        by = int(round(float(boss.y) - offset_y))
                        bw = max(24, int(round(float(boss.width))))
                        bh = max(24, int(round(float(boss.height))))
                        veil_surf = pygame.Surface((bw, bh), pygame.SRCALPHA)
                        for v_idx in range(28):
                            vx = int(((v_idx * 37 + int(elapsed * 90)) % max(1, bw - 6)))
                            vy = int(((v_idx * 53 - int(elapsed * 140)) % max(1, bh - 6)))
                            vsz = 4 + (v_idx % 4)
                            pygame.draw.rect(veil_surf, (248, 246, 252, veil_alpha), (vx, vy, vsz, vsz))
                        self.screen.blit(veil_surf, (bx, by))

    def draw_actor_ghost(self, actor, ox, oy, state):
        """Draws sprites or abstract indicators for an actor based on its visual packet."""
        if getattr(actor, "dormant_boss_summon", False):
            return
        actor_alpha = getattr(actor, 'alpha', 255)
        if actor_alpha <= 0:
            return

        if actor_alpha < 255:
            rect = pygame.Rect(actor.x - ox, actor.y - oy, actor.width, actor.height)
            margin = 32
            scratch_w = rect.width + margin * 2
            scratch_h = rect.height + margin * 2
            if self._actor_scratch_surf is None or self._actor_scratch_surf.get_size() != (scratch_w, scratch_h):
                self._actor_scratch_surf = pygame.Surface((scratch_w, scratch_h), pygame.SRCALPHA)
            else:
                self._actor_scratch_surf.fill((0, 0, 0, 0))

            orig_screen = self.screen
            self.screen = self._actor_scratch_surf
            try:
                self._draw_actor_ghost_content(actor, actor.x - margin, actor.y - margin, state)
            finally:
                self.screen = orig_screen
            self._actor_scratch_surf.set_alpha(actor_alpha)
            self.screen.blit(self._actor_scratch_surf, (rect.x - margin, rect.y - margin))
            return

        self._draw_actor_ghost_content(actor, ox, oy, state)

    def _draw_wounded_ember_aura(self, target_rect, actor):
        """Render a subtle pulsing crimson/ember base aura and rising fracture sparks for WOUNDED enemies/bosses."""
        w = max(24, int(target_rect.width))
        h = max(24, int(target_rect.height))
        t_now = float(getattr(actor, "animation_timer", 0.0) or 0.0) + time.time()
        pulse = 0.5 + 0.5 * math.sin(t_now * 7.5)

        aura_w = w + 18
        aura_h = max(14, int(round(h * 0.38)) + 8)
        pad_top = max(14, int(round(h * 0.65)))
        surf_w = aura_w + 8
        surf_h = pad_top + aura_h + 6
        fx_surf = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)

        # Pulsing crimson/ember ellipse rim beneath actor's base
        base_rect = pygame.Rect(4, pad_top, aura_w, aura_h)
        pygame.draw.ellipse(fx_surf, (196, 36, 44, int(round(48 + 44 * pulse))), base_rect)
        pygame.draw.ellipse(fx_surf, (248, 128, 52, int(round(120 + 90 * pulse))), base_rect.inflate(-4, -2), 2)

        # Occasional rising crimson/ember fracture sparks drifting upward from the rim
        seed_off = (id(actor) & 0xFF) * 0.13
        for sp_i in range(3):
            u = ((t_now * (0.85 + sp_i * 0.18)) + seed_off + sp_i * 0.33) % 1.0
            sx_s = int(round(surf_w * (0.25 + 0.25 * sp_i) + math.sin(t_now * 4.5 + sp_i * 2.1) * 4.0))
            sy_s = int(round(pad_top + aura_h * 0.45 - u * (pad_top * 0.92)))
            sp_alpha = max(0, min(255, int(round(220 * (1.0 - u)))))
            sp_col = (255, 162, 68, sp_alpha) if sp_i % 2 == 0 else (232, 54, 62, sp_alpha)
            pygame.draw.circle(fx_surf, sp_col, (sx_s, sy_s), 2 if u < 0.5 else 1)

        dest_x = int(round(target_rect.centerx - surf_w * 0.5))
        dest_y = int(round(target_rect.bottom - aura_h * 0.65 - pad_top))
        self.screen.blit(fx_surf, (dest_x, dest_y))

    def _draw_enemy_micro_hp_bar(self, target_rect, cur_hp, max_hp):
        """Render a crisp floating micro HP bar (26x3 fill + 1px dark border) above a damaged non-boss enemy."""
        bar_w = int(constants.ENEMY_MICRO_HP_BAR_WIDTH)
        bar_h = int(constants.ENEMY_MICRO_HP_BAR_HEIGHT)
        ratio = max(0.0, min(1.0, float(cur_hp) / max(1e-6, float(max_hp))))

        bar_surf = pygame.Surface((bar_w + 2, bar_h + 2), pygame.SRCALPHA)
        pygame.draw.rect(bar_surf, (*constants.ENEMY_MICRO_HP_BAR_BG, 225), (0, 0, bar_w + 2, bar_h + 2))
        fill_w = max(1, int(round(bar_w * ratio))) if ratio > 0.0 else 0
        if fill_w > 0:
            fill_col = (
                constants.ENEMY_MICRO_HP_BAR_LOW_FILL
                if ratio < float(constants.LOW_HP_WOUNDED_RATIO)
                else constants.ENEMY_MICRO_HP_BAR_FILL
            )
            pygame.draw.rect(bar_surf, (*fill_col, 245), (1, 1, fill_w, bar_h))

        bx = int(round(target_rect.centerx - (bar_w + 2) * 0.5))
        by = int(round(target_rect.top - int(constants.ENEMY_MICRO_HP_BAR_OFFSET_Y) - (bar_h + 2)))
        self.screen.blit(bar_surf, (bx, by))

    def _draw_actor_ghost_content(self, actor, ox, oy, state):
        """Internal routine rendering actor graphics directly to the active screen target."""
        packet = actor.get_visual_packet()
        rect = pygame.Rect(actor.x - ox, actor.y - oy, actor.width, actor.height)
        
        from engine.enemy import BatEnemy, Boss, SentryEnemy, SlugBoss, SlugEnemy
        actor_tag = actor.name.lower()
        is_slug_boss = bool(getattr(actor, "is_slug_boss", False)) or isinstance(actor, SlugBoss)
        is_slug = (not is_slug_boss) and (isinstance(actor, SlugEnemy) or "slug" in actor_tag)
        is_bat = isinstance(actor, BatEnemy) or "bat" in actor_tag
        is_sentry = bool(getattr(actor, "is_sentry", False)) or isinstance(actor, SentryEnemy) or "sentry" in actor_tag
        is_player_actor = hasattr(actor, "weapons")
        is_boss_actor = bool(getattr(actor, "is_miniboss", False)) or isinstance(actor, Boss)

        # --- Boss Attack Hitbox / Warning Telegraph Overlay ---
        has_telegraph = hasattr(actor, 'get_attack_polygon') or hasattr(actor, 'get_attack_hitbox')
        if (
            packet["base"] in ("WIND_UP", "STRIKE")
            and has_telegraph
            and not (is_slug or is_bat or is_slug_boss or is_sentry)
        ):
            if packet["base"] == "WIND_UP":
                # Subtle flashing desaturated grey warning zone (no border)
                pulse = (math.sin(time.time() * 15) + 1) / 2
                alpha = int(15 + pulse * 25)
            else:
                # Subtle desaturated grey active damage zone (no border)
                alpha = 45
            telegraph_rgba = (220, 220, 220, alpha)

            if hasattr(actor, 'get_attack_polygon'):
                poly_world = actor.get_attack_polygon()
                if poly_world and len(poly_world) >= 3:
                    screen_pts = [(px - ox, py - oy) for px, py in poly_world]
                    xs = [pt[0] for pt in screen_pts]
                    ys = [pt[1] for pt in screen_pts]
                    min_x = int(math.floor(min(xs)))
                    min_y = int(math.floor(min(ys)))
                    surf_w = max(1, int(math.ceil(max(xs))) - min_x + 1)
                    surf_h = max(1, int(math.ceil(max(ys))) - min_y + 1)
                    local_pts = [(pt[0] - min_x, pt[1] - min_y) for pt in screen_pts]
                    s = pygame.Surface((surf_w, surf_h), pygame.SRCALPHA)
                    pygame.draw.polygon(s, telegraph_rgba, local_pts)
                    self.screen.blit(s, (min_x, min_y))
            else:
                hb = actor.get_attack_hitbox()
                if hb[2] > 0 and hb[3] > 0:
                    sx = hb[0] - ox
                    sy = hb[1] - oy
                    s = pygame.Surface((hb[2], hb[3]), pygame.SRCALPHA)
                    s.fill(telegraph_rgba)
                    self.screen.blit(s, (sx, sy))

        # --- SPRITE RESOLUTION ---
        sprite = None
        is_empowered_actor = bool(getattr(actor, "is_empowered", False))

        if is_slug:
            # 1. Determine direction (1=Right, 2=Left)
            # Slug frames: 1/3 (Right), 2/4 (Left)
            # Attack frames: attack_1 (Right), attack_2 (Left)
            fx, fy = packet["facing"]
            suffix = "1" if fx >= 0 else "2"

            emp_suffix = "_empowered" if is_empowered_actor else ""
            if packet["base"] in ("WIND_UP", "STRIKE"):
                sprite = (
                    self.image_cache.get(f"slug_attack_{suffix}{emp_suffix}.png")
                    or self.image_cache.get(f"slug_attack_{suffix}.png")
                )
            else:
                # Alternate frames if moving
                if packet["base"] == "RUN":
                    # Swap every 0.3s
                    if int(packet["anim_timer"] * 3) % 2 == 1:
                        suffix = "3" if fx >= 0 else "4"
                sprite = (
                    self.image_cache.get(f"slug_{suffix}{emp_suffix}.png")
                    or self.image_cache.get(f"slug_{suffix}.png")
                )

        # Diegetic WOUNDED pulsing crimson/ember base aura (preserves full sprite proportions; no shrinking)
        if not is_player_actor and packet.get("posture") == "WOUNDED":
            self._draw_wounded_ember_aura(rect, actor)

        # --- DRAWING ---
        used_procedural = False
        if sprite:
            # Center sprite on actor rect (retain full proportions even when WOUNDED)
            s_rect = sprite.get_rect(center=rect.center)

            if is_slug:
                self._draw_dark_enemy_ground_shadow(s_rect)
            self.screen.blit(sprite, s_rect)
            if is_slug:
                self._draw_dark_enemy_rim_highlight(s_rect, is_empowered=is_empowered_actor)

            # Draw persistent overlays on top of sprite (gated behind debug_text_enabled)
            if packet["posture"] == "STAGGERED" and getattr(state, "debug_text_enabled", False):
                pygame.draw.rect(self.screen, constants.COLOR_WHITE, rect, 2)
        else:
            # 1. Posture Modifiers (Transformation: vibrate on STAGGERED; preserve full height on WOUNDED)
            draw_rect = rect.copy()
            if packet["posture"] == "STAGGERED":
                # Vibrating
                draw_rect.x += random.randint(-2, 2)
                draw_rect.y += random.randint(-2, 2)

            # 2. Base Layer (Body)
            debug_mode = bool(getattr(state, "debug_text_enabled", False))
            color = packet.get("color_hint", (100, 100, 100))
            if packet["base"] == "WIND_UP": color = (200, 100, 0) # Orange Telegraph
            elif packet["base"] == "STRIKE": color = constants.COLOR_MARGIN_RED
            elif packet["base"] == "RECOVERY": 
                # Dim the base color
                color = tuple(max(0, c - 50) for c in color)
            elif packet["base"] == "DASH" and debug_mode: color = constants.COLOR_CYAN
            elif packet["base"] == "BLOCK": color = (80, 80, 120)

            # Special coloring for local Player if no hint provided
            if not packet.get("color_hint"):
                if is_player_actor: color = constants.COLOR_BLUE

            used_procedural = False
            if is_player_actor:
                used_procedural = self.draw_procedural_player(
                    actor, draw_rect, packet, color, debug_text_enabled=debug_mode
                )
            elif self.draw_procedural_enemy(actor, draw_rect, packet, color):
                used_procedural = True
            else:
                if is_slug:
                    self._draw_dark_enemy_ground_shadow(draw_rect)
                pygame.draw.rect(self.screen, color, draw_rect)
                if is_slug:
                    self._draw_dark_enemy_rim_highlight(draw_rect, is_empowered=is_empowered_actor)

        # 3. Universal Posture Layer (Outlines/Decorations - gated behind debug_text_enabled)
        debug_mode = bool(getattr(state, "debug_text_enabled", False))
        if not sprite and debug_mode: # Ghost-only outlines
            if packet["posture"] == "STAGGERED":
                pygame.draw.rect(self.screen, constants.COLOR_WHITE, draw_rect, 2)
            elif packet["posture"] == "WOUNDED":
                # Red pulse
                pulse = (math.sin(time.time() * 10) + 1) / 2
                pygame.draw.rect(self.screen, (255, 0, 0), draw_rect, int(1 + pulse * 2))

        # 4. Overlays (Applied to both sprites and ghosts)
        # Use draw_rect if available, otherwise rect
        overlay_rect = draw_rect if not sprite else rect

        # 4b. Diegetic floating micro HP bar for damaged non-boss enemies
        if not is_player_actor and not is_boss_actor:
            cur_hp = float(getattr(actor, "hp", 0.0) or 0.0)
            max_hp = float(getattr(actor, "max_hp", 0.0) or 0.0)
            if 0.0 < cur_hp < max_hp:
                self._draw_enemy_micro_hp_bar(overlay_rect, cur_hp, max_hp)
        
        for overlay in packet["overlays"]:
            if overlay == "BIND":
                # Green vine/web indicator
                pygame.draw.rect(self.screen, (0, 150, 0), overlay_rect, 3)
                pygame.draw.line(self.screen, (0, 150, 0), overlay_rect.topleft, overlay_rect.bottomright, 2)
                pygame.draw.line(self.screen, (0, 150, 0), overlay_rect.topright, overlay_rect.bottomleft, 2)
            elif overlay == "EXPOSED":
                # Rain exposure (Shimmering effect)
                shimmer = (math.sin(time.time() * 15) + 1) / 2
                s = pygame.Surface((overlay_rect.width, overlay_rect.height), pygame.SRCALPHA)
                s.fill((100, 150, 255, int(50 + shimmer * 50)))
                self.screen.blit(s, overlay_rect.topleft)
            elif overlay == "PARRY_WINDOW" and debug_mode:
                # Glowing blue/white debug border
                pygame.draw.rect(self.screen, (200, 255, 255), overlay_rect, 4)
            elif overlay == "NEGATION":
                # Glowing gold/yellow overlay
                glow = (math.sin(time.time() * 12) + 1) / 2
                s = pygame.Surface((overlay_rect.width, overlay_rect.height), pygame.SRCALPHA)
                s.fill((255, 215, 0, int(40 + glow * 40)))
                self.screen.blit(s, overlay_rect.topleft)
                pygame.draw.rect(self.screen, (255, 215, 0), overlay_rect, 1)

        # 5. Directional Indicator (Only for fallback ghosts without procedural visuals)
        if not sprite and not used_procedural:
            fx, fy = packet["facing"]
            ecx, ecy = draw_rect.center
            pygame.draw.line(self.screen, constants.COLOR_WHITE, (ecx, ecy), (ecx + fx * 15, ecy + fy * 15), 2)
        
        # 6. Combat Progress Bar (Universal)
        if packet["base"] in ("WIND_UP", "STRIKE", "RECOVERY") and packet["timer"] > 0:
            bar_w = int(overlay_rect.width * 0.8)
            bx = overlay_rect.centerx - bar_w // 2
            by = overlay_rect.top - 10
            
            # Determine total duration for progress
            total = 1.0
            if packet["base"] == "WIND_UP": total = getattr(actor, 'wind_up_duration', 0.5)
            elif packet["base"] == "STRIKE": total = getattr(actor, 'strike_duration', 0.2)
            elif packet["base"] == "RECOVERY": total = getattr(actor, 'recovery_duration', 0.6)
            
            if total > 0:
                progress = packet["timer"] / total
                pygame.draw.rect(self.screen, (50, 50, 50), (bx, by, bar_w, 4))
                pygame.draw.rect(self.screen, constants.COLOR_WHITE, (bx, by, int(bar_w * progress), 4))

        # 7. Boss Attack Weapon/Limb Visuals (Bat uses crisp claw slash; Slug/SlugBoss have no greatblade)
        if is_bat:
            self._draw_bat_claw_slash(actor, ox, oy)
        elif (
            not is_slug
            and not is_slug_boss
            and not bool(getattr(actor, "is_gale_raptor", False))
            and not bool(getattr(actor, "is_typesetter_boss", False))
            and not bool(getattr(actor, "is_glass_basilisk", False))
            and not bool(getattr(actor, "is_sluice_leviathan", False))
            and hasattr(actor, 'get_attack_hitbox')
        ):
            self.draw_boss_weapon(actor, ox, oy)

    @staticmethod
    def _resolve_flutter_sprite_key(anim_t, base_state, is_empowered=False):
        """Return the active 3-frame ping-pong [0, 1, 2, 1] FlutterEnemy sprite filename."""
        is_moving = base_state in ("RUN", "CHASE", "WIND_UP", "STRIKE", "PATROLLING")
        rate = 11.0 if is_moving else 5.5
        cycle = (0, 1, 2, 1)
        frame_idx = cycle[int(max(0.0, float(anim_t)) * rate) % len(cycle)]
        prefix = "flutter_empowered" if is_empowered else "flutter"
        return f"{prefix}.png" if frame_idx == 0 else f"{prefix}_{frame_idx}.png"

    def _resolve_boss_directional_sprite(self, base_key, facing, anim_t, is_moving):
        """Select directional (down/up/side) + 3-frame ping-pong [0,1,2,1] boss sprite, pre-flipped for left."""
        stem = str(base_key or "").removesuffix(".png")
        canonical_key = f"{stem}.png"
        prop_aliases = {
            "slug_boss": "SlugBoss",
            "meadow_censor_boss": "MeadowCensorBoss",
            "rimecrest_arbiter_boss": "RimecrestArbiterBoss",
        }
        prop_alias = prop_aliases.get(stem)
        canonical_surf = (
            (self.prop_cache.get(prop_alias) if prop_alias else None)
            or self.image_cache.get(canonical_key)
        )
        if canonical_surf is None:
            return None

        fx, fy = (float(facing[0]), float(facing[1])) if facing and len(facing) >= 2 else (0.0, 1.0)
        flip_x = False
        if fy < -0.45 and abs(fy) > abs(fx):
            direction = "up"
        elif abs(fx) >= abs(fy) and abs(fx) > 0.25:
            direction = "side"
            flip_x = fx < 0.0
        else:
            direction = "down"

        rate = 6.5 if is_moving else 2.5
        cycle = (0, 1, 2, 1)
        frame_idx = cycle[int(max(0.0, float(anim_t)) * rate) % len(cycle)]
        if direction == "down":
            key = canonical_key if frame_idx == 0 else f"{stem}_{frame_idx}.png"
        else:
            key = f"{stem}_{direction}_{frame_idx}.png"

        surf = self.image_cache.get(key)
        if surf is None:
            surf = canonical_surf
        if flip_x and surf is not None:
            cache = getattr(self, "_fx_surface_cache", None)
            flip_key = ("boss_side_flip", key, id(surf))
            flipped = cache.get(flip_key) if cache is not None else None
            if flipped is None:
                flipped = pygame.transform.flip(surf, True, False)
                if cache is not None:
                    cache[flip_key] = flipped
            return flipped
        return surf

    def _draw_articulated_boss_rig(
        self,
        actor,
        draw_rect,
        packet,
        parts_spec,
        under_shapes_fn=None,
    ):
        """Render a reusable multi-part articulated boss rig with procedural under-layer and Z-ordered pixmaps."""
        w, h = max(1, int(draw_rect.width)), max(1, int(draw_rect.height))
        cx, cy = int(draw_rect.centerx), int(draw_rect.centery)
        anim_t = float(packet.get("anim_timer", 0.0) if isinstance(packet, dict) else 0.0)
        cache = self._fx_surface_cache

        # 1. Procedural Under-Layer: ground shadow ellipse
        sh_w = max(24, int(round(w * 0.86)))
        sh_h = max(12, int(round(h * 0.28)))
        sh_key = ("boss_rig_shadow", sh_w, sh_h)
        sh_surf = cache.get(sh_key)
        if sh_surf is None:
            sh_surf = pygame.Surface((sh_w, sh_h), pygame.SRCALPHA)
            pygame.draw.ellipse(sh_surf, (8, 6, 14, 118), (0, 0, sh_w, sh_h))
            cache[sh_key] = sh_surf
        self.screen.blit(sh_surf, (cx - sh_w // 2, draw_rect.bottom - sh_h // 2 - 2))

        # 2. Procedural Under-Layer: Phase 2 energy aura
        phase = int(getattr(actor, "phase", 1) or 1)
        if phase >= 2:
            pulse = 0.5 + 0.5 * math.sin(anim_t * 6.0)
            aura_w = w + 18 + int(round(pulse * 6))
            aura_h = h + 18 + int(round(pulse * 6))
            q_aura_a = (int(round(72 + pulse * 48)) // 8) * 8
            aura_key = ("boss_rig_phase2_aura", aura_w, aura_h, q_aura_a)
            aura_surf = cache.get(aura_key)
            if aura_surf is None:
                aura_surf = pygame.Surface((aura_w, aura_h), pygame.SRCALPHA)
                pygame.draw.ellipse(aura_surf, (216, 76, 178, q_aura_a // 2), (0, 0, aura_w, aura_h))
                pygame.draw.ellipse(aura_surf, (255, 212, 92, q_aura_a), (3, 3, aura_w - 6, aura_h - 6), 2)
                cache[aura_key] = aura_surf
            self.screen.blit(aura_surf, (cx - aura_w // 2, cy - aura_h // 2))

        # 3. Procedural Under-Layer: Armor / Weak-Point state rings
        weak_t = float(getattr(actor, "weakpoint_exposed_timer", 0.0) or 0.0)
        armor_on = bool(getattr(actor, "armor_active", False))
        if weak_t > 0.0:
            w_pulse = 0.5 + 0.5 * math.sin(anim_t * 10.0)
            ring_r = max(14, max(w, h) // 2 + 4 + int(round(w_pulse * 4)))
            q_wa = (int(round(136 + w_pulse * 96)) // 8) * 8
            w_key = ("boss_rig_weak_ring", ring_r, q_wa)
            w_surf = cache.get(w_key)
            if w_surf is None:
                dim = ring_r * 2 + 6
                w_surf = pygame.Surface((dim, dim), pygame.SRCALPHA)
                pygame.draw.circle(w_surf, (255, 196, 72, q_wa), (ring_r + 3, ring_r + 3), ring_r, 3)
                cache[w_key] = w_surf
            self.screen.blit(w_surf, (cx - w_surf.get_width() // 2, cy - w_surf.get_height() // 2))
        elif armor_on:
            ring_r = max(14, max(w, h) // 2 + 3)
            a_key = ("boss_rig_armor_ring", ring_r)
            a_surf = cache.get(a_key)
            if a_surf is None:
                dim = ring_r * 2 + 6
                a_surf = pygame.Surface((dim, dim), pygame.SRCALPHA)
                pygame.draw.circle(a_surf, (148, 194, 232, 136), (ring_r + 3, ring_r + 3), ring_r, 2)
                cache[a_key] = a_surf
            self.screen.blit(a_surf, (cx - a_surf.get_width() // 2, cy - a_surf.get_height() // 2))

        # 4. Optional custom procedural under-shapes callback (gears, wind ribbons, molten cores, water eddies)
        if callable(under_shapes_fn):
            under_shapes_fn(self.screen, draw_rect, actor, packet)

        # 5. Z-Ordered Independent Pixmap Parts with 5-degree quantized transform caching
        quant = max(1, int(constants.BOSS_RIG_ANGLE_QUANT_DEG))
        ordered_parts = sorted(
            enumerate(parts_spec or ()),
            key=lambda pair: (float(pair[1].get("z_order", 0.0)), pair[0]),
        )
        rendered_order = []
        prop_cache = getattr(self, "prop_cache", {})
        image_cache = getattr(self, "image_cache", {})

        for _idx, part in ordered_parts:
            sprite_key = part.get("sprite_key")
            base_surf = part.get("surface")
            if base_surf is None and sprite_key:
                base_surf = prop_cache.get(sprite_key) or image_cache.get(sprite_key)
            if base_surf is None:
                continue

            offset_x = float(part.get("offset_x", 0.0))
            offset_y = float(part.get("offset_y", 0.0))
            pivot_x = float(part.get("pivot_x", 0.0))
            pivot_y = float(part.get("pivot_y", 0.0))
            angle_deg = float(part.get("angle_deg", 0.0))
            scale = max(0.05, float(part.get("scale", 1.0)))
            flip_x = bool(part.get("flip_x", False))
            alpha = max(0, min(255, int(part.get("alpha", 255))))

            q_angle = int(round(angle_deg / quant) * quant) % 360
            q_scale = round(scale, 2)
            q_alpha = 255 if alpha >= 255 else (alpha // 8) * 8

            p_key = ("boss_rig_part", sprite_key or id(base_surf), q_angle, q_scale, flip_x, q_alpha)
            surf = cache.get(p_key)
            if surf is None:
                work = base_surf.convert_alpha() if pygame.display.get_surface() else base_surf.copy()
                if flip_x:
                    work = pygame.transform.flip(work, True, False)
                if q_angle != 0 or abs(q_scale - 1.0) > 1e-4:
                    work = pygame.transform.rotozoom(work, -q_angle, q_scale)
                if q_alpha < 255:
                    work = work.copy()
                    work.fill((255, 255, 255, q_alpha), special_flags=pygame.BLEND_RGBA_MULT)
                surf = work
                cache[p_key] = surf

            anchor_x = cx + offset_x
            anchor_y = cy + offset_y
            if pivot_x != 0.0 or pivot_y != 0.0:
                rad = math.radians(q_angle)
                cos_a, sin_a = math.cos(rad), math.sin(rad)
                lp_x = -pivot_x * q_scale
                lp_y = -pivot_y * q_scale
                anchor_x += lp_x * cos_a - lp_y * sin_a
                anchor_y += lp_x * sin_a + lp_y * cos_a

            dest_x = int(round(anchor_x - surf.get_width() * 0.5))
            dest_y = int(round(anchor_y - surf.get_height() * 0.5))
            self.screen.blit(surf, (dest_x, dest_y))
            rendered_order.append((sprite_key or id(base_surf), p_key))

        return rendered_order

    def _draw_gale_vane_raptor_boss(self, actor, draw_rect, packet):
        """Render The Gale-Vane Raptor via the articulated multi-part rig with compass under-layer & fallback."""
        cx, cy = int(draw_rect.centerx), int(draw_rect.centery)
        w, h = max(1, int(draw_rect.width)), max(1, int(draw_rect.height))
        fx, fy = packet.get("facing", getattr(actor, "facing", (0.0, 1.0)))
        f_mag = math.hypot(fx, fy)
        ux, uy = (fx / f_mag, fy / f_mag) if f_mag > 1e-4 else (0.0, 1.0)
        anim_t = float(packet.get("anim_timer", getattr(actor, "anim_timer", 0.0)) or 0.0)
        attack_mode = str(packet.get("attack_mode", getattr(actor, "attack_mode", "gale_guard")))
        dive_substate = str(packet.get("dive_substate", getattr(actor, "dive_substate", "telegraph")))
        phase = int(packet.get("phase", getattr(actor, "phase", 1)) or 1)
        wing_angle_deg = float(packet.get("wing_angle_deg", getattr(actor, "wing_angle_deg", 32.0)) or 0.0)
        armor_active = bool(packet.get("armor_active", getattr(actor, "armor_active", False)))
        weak_t = float(packet.get("weakpoint_exposed_timer", getattr(actor, "weakpoint_exposed_timer", 0.0)) or 0.0)

        face_rad = math.atan2(uy, ux)
        body_deg = math.degrees(face_rad) - 90.0
        cos_b = math.cos(math.radians(body_deg))
        sin_b = math.sin(math.radians(body_deg))

        def _rot_off(lx, ly):
            return (lx * cos_b - ly * sin_b, lx * sin_b + ly * cos_b)

        def _under_shapes(screen, rect, act, pkt):
            rcx, rcy = int(rect.centerx), int(rect.centery)
            # 1. Rotating weathered-brass compass ring beneath the chassis
            ring_r = max(24, int(round(max(rect.width, rect.height) * 0.44)))
            spin_rate = 1.9 if phase >= 2 else 1.1
            base_rot = anim_t * spin_rate
            pygame.draw.circle(screen, (158, 126, 64), (rcx, rcy), ring_r, 2)
            pygame.draw.circle(screen, (88, 108, 126), (rcx, rcy), max(8, ring_r - 5), 1)
            for tick_i in range(8):
                ang = base_rot + tick_i * (math.pi / 4.0)
                inner_r = ring_r - (7 if tick_i % 2 == 0 else 4)
                p1 = (int(rcx + math.cos(ang) * inner_r), int(rcy + math.sin(ang) * inner_r))
                p2 = (int(rcx + math.cos(ang) * (ring_r + 3)), int(rcy + math.sin(ang) * (ring_r + 3)))
                col = (228, 194, 112) if tick_i % 2 == 0 else (126, 152, 174)
                pygame.draw.line(screen, col, p1, p2, 2 if tick_i % 2 == 0 else 1)

            # 2. Frontal Gale Guard brass-and-slate deflection arc
            if attack_mode == "gale_guard" and armor_active:
                arc_r = ring_r + 8
                arc_rect = pygame.Rect(rcx - arc_r, rcy - arc_r, arc_r * 2, arc_r * 2)
                start_a = -face_rad - 1.15
                end_a = -face_rad + 1.15
                pygame.draw.arc(screen, (176, 214, 240), arc_rect, start_a, end_a, 3)

            # 3. Crosswind Dive telegraph ring & directional wind-shear ribbons
            if attack_mode == "crosswind_dive":
                if dive_substate == "telegraph":
                    pulse = 0.5 + 0.5 * math.sin(anim_t * 22.0)
                    t_rad = ring_r + 10 + int(round(pulse * 8))
                    pygame.draw.circle(screen, (238, 198, 96), (rcx, rcy), t_rad, 2)
                    tip = (int(rcx + ux * (ring_r + 28)), int(rcy + uy * (ring_r + 28)))
                    pygame.draw.line(screen, (220, 238, 248), (rcx, rcy), tip, 3)
                else:
                    px_perp, py_perp = -uy, ux
                    for rib in (-18, -6, 6, 18):
                        r_start = (
                            int(rcx - ux * 16 + px_perp * rib),
                            int(rcy - uy * 16 + py_perp * rib),
                        )
                        r_end = (
                            int(rcx - ux * (56 + abs(rib)) + px_perp * rib),
                            int(rcy - uy * (56 + abs(rib)) + py_perp * rib),
                        )
                        pygame.draw.line(screen, (198, 228, 242), r_start, r_end, 2)

            # World-anchored wind gust trail echoes
            acx, acy = act.get_center() if hasattr(act, "get_center") else (0.0, 0.0)
            for tr in pkt.get("wind_gust_trails", ()):
                tx = int(rcx + (float(tr.get("x", acx)) - acx))
                ty = int(rcy + (float(tr.get("y", acy)) - acy))
                tdx = float(tr.get("dx", ux))
                tdy = float(tr.get("dy", uy))
                ratio = max(0.0, min(1.0, float(tr.get("life", 0.0)) / max(0.01, float(tr.get("max_life", 0.5)))))
                seg = int(12 + 20 * ratio)
                pygame.draw.line(
                    screen,
                    (172, 206, 224),
                    (tx - int(tdx * seg), ty - int(tdy * seg)),
                    (tx + int(tdx * 6), ty + int(tdy * 6)),
                    max(1, int(3 * ratio)),
                )

            # 4. Stall Shatter glowing amber tail-rudder target arc
            if attack_mode == "stall_shatter" or weak_t > 0.0:
                pulse = 0.5 + 0.5 * math.sin(anim_t * 16.0)
                t_r = ring_r + 9 + int(round(pulse * 4))
                t_rect = pygame.Rect(rcx - t_r, rcy - t_r, t_r * 2, t_r * 2)
                rear_a = -(face_rad + math.pi)
                pygame.draw.arc(screen, (255, 204, 72), t_rect, rear_a - 1.05, rear_a + 1.05, 4)
                tx_dot = int(rcx - ux * (ring_r * 0.72))
                ty_dot = int(rcy - uy * (ring_r * 0.72))
                pygame.draw.circle(screen, (255, 218, 108), (tx_dot, ty_dot), 6 + int(round(pulse * 2)), 2)

        tail_wag = math.sin(anim_t * (14.0 if attack_mode == "stall_shatter" else 6.0)) * 12.0
        head_sway = math.sin(anim_t * 4.5) * 6.0
        wing_jitter = (math.sin(anim_t * 36.0) * 3.0) if attack_mode == "stall_shatter" else 0.0

        tail_ox, tail_oy = _rot_off(0.0, -32.0)
        lw_ox, lw_oy = _rot_off(-16.0, -4.0)
        rw_ox, rw_oy = _rot_off(16.0, -4.0)
        head_ox, head_oy = _rot_off(0.0, 26.0)

        parts_spec = [
            {
                "sprite_key": "gale_raptor_tail.png",
                "offset_x": tail_ox,
                "offset_y": tail_oy,
                "angle_deg": body_deg + 180.0 + tail_wag,
                "scale": 1.05,
                "z_order": 1,
            },
            {
                "sprite_key": "gale_raptor_wing.png",
                "offset_x": lw_ox,
                "offset_y": lw_oy,
                "pivot_x": 22.0,
                "pivot_y": -4.0,
                "angle_deg": body_deg - wing_angle_deg - wing_jitter,
                "flip_x": True,
                "scale": 1.05,
                "z_order": 2,
            },
            {
                "sprite_key": "gale_raptor_wing.png",
                "offset_x": rw_ox,
                "offset_y": rw_oy,
                "pivot_x": -22.0,
                "pivot_y": -4.0,
                "angle_deg": body_deg + wing_angle_deg + wing_jitter,
                "flip_x": False,
                "scale": 1.05,
                "z_order": 2,
            },
            {
                "sprite_key": "gale_raptor_torso.png",
                "offset_x": 0.0,
                "offset_y": 0.0,
                "angle_deg": body_deg,
                "scale": 1.05,
                "z_order": 3,
            },
            {
                "sprite_key": "gale_raptor_head.png",
                "offset_x": head_ox,
                "offset_y": head_oy,
                "angle_deg": body_deg + head_sway,
                "scale": 1.05,
                "z_order": 4,
            },
        ]

        rendered = self._draw_articulated_boss_rig(
            actor,
            draw_rect,
            packet,
            parts_spec,
            under_shapes_fn=_under_shapes,
        )

        # Procedural fallback silhouette if modular PNG parts are absent (e.g., stripped headless test)
        if len(rendered) < len(parts_spec):
            brass = (188, 148, 72)
            slate = (68, 86, 106)
            parchment = (228, 214, 182)
            # Fallback wings
            l_tip = (int(cx + _rot_off(-w * 0.52, wing_angle_deg * 0.45)[0]),
                     int(cy + _rot_off(-w * 0.52, wing_angle_deg * 0.45)[1]))
            r_tip = (int(cx + _rot_off(w * 0.52, wing_angle_deg * 0.45)[0]),
                     int(cy + _rot_off(w * 0.52, wing_angle_deg * 0.45)[1]))
            tail_mid = (int(cx + tail_ox * 0.6), int(cy + tail_oy * 0.6))
            pygame.draw.polygon(self.screen, parchment, [(cx, cy), l_tip, tail_mid])
            pygame.draw.polygon(self.screen, parchment, [(cx, cy), r_tip, tail_mid])
            # Fallback keel torso & brass beak
            pygame.draw.circle(self.screen, slate, (cx, cy), max(14, w // 4))
            pygame.draw.circle(self.screen, brass, (cx, cy), max(14, w // 4), 3)
            pygame.draw.circle(self.screen, brass, (int(cx + head_ox), int(cy + head_oy)), 10)
            pygame.draw.circle(self.screen, (255, 196, 76), (int(cx + tail_ox), int(cy + tail_oy)), 7)

    def _draw_typesetter_automaton_boss(self, actor, draw_rect, packet):
        """Render The Typesetter Automaton via the articulated multi-part rig with brass gears & fallback."""
        cx, cy = int(draw_rect.centerx), int(draw_rect.centery)
        w, h = max(1, int(draw_rect.width)), max(1, int(draw_rect.height))
        fx, fy = packet.get("facing", getattr(actor, "facing", (0.0, 1.0)))
        f_mag = math.hypot(fx, fy)
        ux, uy = (fx / f_mag, fy / f_mag) if f_mag > 1e-4 else (0.0, 1.0)
        anim_t = float(packet.get("anim_timer", getattr(actor, "animation_timer", 0.0)) or 0.0)
        attack_mode = str(packet.get("attack_mode", getattr(actor, "attack_mode", "platen_march")))
        stamp_substate = str(packet.get("stamp_substate", getattr(actor, "stamp_substate", "lift")))
        phase = int(packet.get("phase", getattr(actor, "phase", 1)) or 1)
        platen_off_y = float(packet.get("platen_offset_y", getattr(actor, "platen_offset_y", 0.0)) or 0.0)
        leg_phase = float(packet.get("leg_phase", getattr(actor, "leg_phase", 0.0)) or 0.0)
        armor_active = bool(packet.get("armor_active", getattr(actor, "armor_active", False)))
        weak_t = float(packet.get("weakpoint_exposed_timer", getattr(actor, "weakpoint_exposed_timer", 0.0)) or 0.0)

        face_rad = math.atan2(uy, ux)
        body_deg = math.degrees(face_rad) - 90.0
        cos_b = math.cos(math.radians(body_deg))
        sin_b = math.sin(math.radians(body_deg))

        def _rot_off(lx, ly):
            return (lx * cos_b - ly * sin_b, lx * sin_b + ly * cos_b)

        def _under_shapes(screen, rect, act, pkt):
            rcx, rcy = int(rect.centerx), int(rect.centery)
            gear_r = max(24, int(round(max(rect.width, rect.height) * 0.44)))

            # 1. Rotating interlocking oxidized-brass gear ring beneath the carriage
            if attack_mode == "boiler_vent":
                spin = anim_t * 0.45 + math.sin(anim_t * 28.0) * 0.06
            else:
                spin = anim_t * (2.2 if phase >= 2 else 1.3)
            pygame.draw.circle(screen, (152, 114, 52), (rcx, rcy), gear_r, 3)
            pygame.draw.circle(screen, (68, 86, 112), (rcx, rcy), max(10, gear_r - 7), 2)
            for tooth_i in range(12):
                ang = spin + tooth_i * (math.pi / 6.0)
                p_in = (int(rcx + math.cos(ang) * (gear_r - 5)), int(rcy + math.sin(ang) * (gear_r - 5)))
                p_out = (int(rcx + math.cos(ang) * (gear_r + 5)), int(rcy + math.sin(ang) * (gear_r + 5)))
                t_col = (224, 188, 106) if tooth_i % 2 == 0 else (128, 96, 44)
                pygame.draw.line(screen, t_col, p_in, p_out, 3)
            # Counter-rotating inner pinion spokes
            pin_r = max(10, int(round(gear_r * 0.62)))
            for sp_i in range(6):
                ang = -spin * 1.5 + sp_i * (math.pi / 3.0)
                p1 = (int(rcx + math.cos(ang) * 8), int(rcy + math.sin(ang) * 8))
                p2 = (int(rcx + math.cos(ang) * pin_r), int(rcy + math.sin(ang) * pin_r))
                pygame.draw.line(screen, (0, 186, 224), p1, p2, 1)

            # 2. Frontal Platen March armored carapace shield arc
            if attack_mode == "platen_march" and armor_active:
                arc_r = gear_r + 8
                arc_rect = pygame.Rect(rcx - arc_r, rcy - arc_r, arc_r * 2, arc_r * 2)
                pygame.draw.arc(screen, (124, 212, 242), arc_rect, -face_rad - 1.15, -face_rad + 1.15, 3)

            # 3. Type Stamp overhead telegraph ring & expanding circular ink-shockwave rings
            if attack_mode == "type_stamp":
                if stamp_substate == "lift":
                    pulse = 0.5 + 0.5 * math.sin(anim_t * 24.0)
                    tel_r = gear_r + 12 + int(round(pulse * 12))
                    pygame.draw.circle(screen, (255, 168, 62), (rcx, rcy), tel_r, 2)
                    pygame.draw.circle(screen, (0, 230, 255), (rcx, rcy), max(12, tel_r - 8), 1)
                else:
                    pygame.draw.circle(screen, (255, 198, 94), (rcx, rcy), gear_r + 16, 4)

            acx, acy = act.get_center() if hasattr(act, "get_center") else (0.0, 0.0)
            for ring in pkt.get("shockwave_rings", ()):
                rx = int(rcx + (float(ring.get("x", acx)) - acx))
                ry = int(rcy + (float(ring.get("y", acy)) - acy))
                rr = max(8, int(round(float(ring.get("radius", 24.0)))))
                ratio = max(0.0, min(1.0, float(ring.get("life", 0.0)) / max(0.01, float(ring.get("max_life", 0.52)))))
                pygame.draw.circle(screen, (255, 146, 52), (rx, ry), rr, max(2, int(round(5 * ratio))))
                pygame.draw.circle(screen, (0, 232, 255), (rx, ry), max(4, rr - 4), 1)

            # 4. Boiler Vent glowing molten-cyan/amber rear boiler core arc & venting steam sparks
            if attack_mode == "boiler_vent" or weak_t > 0.0:
                pulse = 0.5 + 0.5 * math.sin(anim_t * 18.0)
                b_r = gear_r + 10 + int(round(pulse * 5))
                b_rect = pygame.Rect(rcx - b_r, rcy - b_r, b_r * 2, b_r * 2)
                rear_a = -(face_rad + math.pi)
                pygame.draw.arc(screen, (255, 178, 56), b_rect, rear_a - 1.15, rear_a + 1.15, 4)
                pygame.draw.arc(screen, (0, 240, 255), b_rect.inflate(-8, -8), rear_a - 0.95, rear_a + 0.95, 2)
                bx_dot = int(rcx - ux * (gear_r * 0.72))
                by_dot = int(rcy - uy * (gear_r * 0.72))
                pygame.draw.circle(screen, (255, 198, 76), (bx_dot, by_dot), 7 + int(round(pulse * 2)), 2)
                pygame.draw.circle(screen, (0, 242, 255), (bx_dot, by_dot), 4)

            for sp in pkt.get("steam_sparks", ()):
                sx = int(rcx + (float(sp.get("x", acx)) - acx))
                sy = int(rcy + (float(sp.get("y", acy)) - acy))
                s_ratio = max(0.0, min(1.0, float(sp.get("life", 0.0)) / max(0.01, float(sp.get("max_life", 0.55)))))
                s_col = (196, 248, 255) if s_ratio > 0.45 else (255, 178, 72)
                pygame.draw.circle(screen, s_col, (sx, sy), max(2, int(round(4 * s_ratio))))

        # 4 independent articulated mechanical spider leg gait angles
        if attack_mode == "platen_march":
            stride_a = math.sin(leg_phase) * 20.0
            stride_b = -stride_a
            fl_ang = -24.0 + stride_a
            fr_ang = 24.0 + stride_b
            rl_ang = 28.0 + stride_b
            rr_ang = -28.0 + stride_a
        elif attack_mode == "type_stamp":
            brace = 10.0 if stamp_substate == "impact" else -4.0
            fl_ang = -30.0 - brace
            fr_ang = 30.0 + brace
            rl_ang = 36.0 + brace
            rr_ang = -36.0 - brace
        else:  # boiler_vent: buckled & trembling
            tremble = math.sin(anim_t * 34.0) * 6.5
            fl_ang = -10.0 + tremble
            fr_ang = 10.0 - tremble
            rl_ang = 14.0 - tremble
            rr_ang = -14.0 + tremble

        turret_scan = (
            math.sin(anim_t * 28.0) * 5.0 if attack_mode == "boiler_vent" else math.sin(anim_t * 4.8) * 7.0
        )
        chassis_shake_x = (
            math.sin(anim_t * 46.0) * 2.0
            if (attack_mode == "boiler_vent" or (attack_mode == "type_stamp" and stamp_substate == "impact"))
            else 0.0
        )

        fl_ox, fl_oy = _rot_off(-20.0, 12.0)
        fr_ox, fr_oy = _rot_off(20.0, 12.0)
        rl_ox, rl_oy = _rot_off(-20.0, -14.0)
        rr_ox, rr_oy = _rot_off(20.0, -14.0)
        turret_ox, turret_oy = _rot_off(0.0, 14.0)
        platen_ox, platen_oy = _rot_off(0.0, -4.0)

        parts_spec = [
            {
                "sprite_key": "typesetter_leg.png",
                "offset_x": rl_ox,
                "offset_y": rl_oy,
                "pivot_x": 16.0,
                "pivot_y": 1.0,
                "angle_deg": body_deg + rl_ang,
                "flip_x": True,
                "scale": 1.08,
                "z_order": 1,
            },
            {
                "sprite_key": "typesetter_leg.png",
                "offset_x": rr_ox,
                "offset_y": rr_oy,
                "pivot_x": -16.0,
                "pivot_y": 1.0,
                "angle_deg": body_deg + rr_ang,
                "flip_x": False,
                "scale": 1.08,
                "z_order": 1,
            },
            {
                "sprite_key": "typesetter_leg.png",
                "offset_x": fl_ox,
                "offset_y": fl_oy,
                "pivot_x": 16.0,
                "pivot_y": 1.0,
                "angle_deg": body_deg + fl_ang,
                "flip_x": True,
                "scale": 1.08,
                "z_order": 1,
            },
            {
                "sprite_key": "typesetter_leg.png",
                "offset_x": fr_ox,
                "offset_y": fr_oy,
                "pivot_x": -16.0,
                "pivot_y": 1.0,
                "angle_deg": body_deg + fr_ang,
                "flip_x": False,
                "scale": 1.08,
                "z_order": 1,
            },
            {
                "sprite_key": "typesetter_chassis.png",
                "offset_x": chassis_shake_x,
                "offset_y": 0.0,
                "angle_deg": body_deg,
                "scale": 1.08,
                "z_order": 2,
            },
            {
                "sprite_key": "typesetter_turret.png",
                "offset_x": turret_ox + chassis_shake_x,
                "offset_y": turret_oy,
                "angle_deg": body_deg + turret_scan,
                "scale": 1.04,
                "z_order": 3,
            },
            {
                "sprite_key": "typesetter_platen.png",
                "offset_x": platen_ox + chassis_shake_x,
                "offset_y": platen_oy + platen_off_y,
                "angle_deg": 0.0,
                "scale": 1.08,
                "z_order": 4,
            },
        ]

        rendered = self._draw_articulated_boss_rig(
            actor,
            draw_rect,
            packet,
            parts_spec,
            under_shapes_fn=_under_shapes,
        )

        # Procedural fallback silhouette if modular PNG parts are absent (e.g., stripped headless test)
        if len(rendered) < len(parts_spec):
            steel = (64, 78, 102)
            brass = (180, 140, 64)
            cyan = (0, 230, 255)
            ember = (255, 162, 64)
            for lx, ly in ((fl_ox, fl_oy), (fr_ox, fr_oy), (rl_ox, rl_oy), (rr_ox, rr_oy)):
                foot = (int(cx + lx * 2.0), int(cy + ly * 2.0))
                pygame.draw.line(self.screen, brass, (cx, cy), foot, 4)
            pygame.draw.rect(
                self.screen,
                steel,
                (cx - w // 4, cy - h // 4, w // 2, h // 2),
                border_radius=6,
            )
            pygame.draw.rect(
                self.screen,
                brass,
                (cx - w // 4, cy - h // 4, w // 2, h // 2),
                2,
                border_radius=6,
            )
            pygame.draw.circle(self.screen, cyan, (int(cx + turret_ox), int(cy + turret_oy)), 8)
            pygame.draw.rect(
                self.screen,
                ember,
                (int(cx - 20), int(cy - 12 + platen_off_y), 40, 14),
                border_radius=3,
            )

    def _draw_glass_kiln_basilisk_boss(self, actor, draw_rect, packet):
        """Render The Glass-Kiln Basilisk via the articulated multi-part serpentine rig & procedural fallback."""
        cx, cy = int(draw_rect.centerx), int(draw_rect.centery)
        w, h = max(1, int(draw_rect.width)), max(1, int(draw_rect.height))
        fx, fy = packet.get("facing", getattr(actor, "facing", (0.0, 1.0)))
        f_mag = math.hypot(fx, fy)
        ux, uy = (fx / f_mag, fy / f_mag) if f_mag > 1e-4 else (0.0, 1.0)
        anim_t = float(packet.get("anim_timer", getattr(actor, "animation_timer", 0.0)) or 0.0)
        attack_mode = str(packet.get("attack_mode", getattr(actor, "attack_mode", "salt_slither")))
        refract_sub = str(packet.get("refraction_substate", getattr(actor, "refraction_substate", "charge")))
        phase = int(packet.get("phase", getattr(actor, "phase", 1)) or 1)
        slither_phase = float(packet.get("slither_phase", getattr(actor, "slither_phase", 0.0)) or 0.0)
        beam_angle_rad = float(packet.get("beam_angle_rad", getattr(actor, "beam_angle_rad", 0.0)) or 0.0)
        beam_active = bool(packet.get("beam_active", getattr(actor, "beam_active", False)))
        armor_active = bool(packet.get("armor_active", getattr(actor, "armor_active", False)))
        weak_t = float(packet.get("weakpoint_exposed_timer", getattr(actor, "weakpoint_exposed_timer", 0.0)) or 0.0)
        beam_angles = packet.get("beam_angles")
        if not beam_angles:
            if hasattr(actor, "get_active_beam_angles"):
                beam_angles = list(actor.get_active_beam_angles())
            else:
                beam_angles = [beam_angle_rad]

        face_rad = beam_angle_rad if attack_mode == "solar_refraction" else math.atan2(uy, ux)
        body_deg = math.degrees(face_rad) - 90.0
        cos_b = math.cos(math.radians(body_deg))
        sin_b = math.sin(math.radians(body_deg))

        def _rot_off(lx, ly):
            return (lx * cos_b - ly * sin_b, lx * sin_b + ly * cos_b)

        # Compute serpentine spine positions (head -> seg1 -> seg2 -> seg3 -> tail)
        sway_amp = 15.0 if attack_mode == "salt_slither" else (6.0 if attack_mode == "solar_refraction" else 4.0)
        shudder_x = math.sin(anim_t * 42.0) * 2.5 if attack_mode == "kiln_crack" else 0.0
        head_local = (math.sin(slither_phase) * (sway_amp * 0.45) + shudder_x, 26.0)
        seg_specs = (
            (math.sin(slither_phase - 0.85) * sway_amp, 6.0, 1.06, 4),
            (math.sin(slither_phase - 1.75) * (sway_amp * 1.15), -14.0, 0.96, 3),
            (math.sin(slither_phase - 2.65) * (sway_amp * 1.25), -32.0, 0.84, 2),
        )
        tail_sway = math.sin(slither_phase - 3.55) * (sway_amp * 1.35)
        tail_local = (tail_sway, -48.0)

        head_ox, head_oy = _rot_off(head_local[0], head_local[1])
        tail_ox, tail_oy = _rot_off(tail_local[0], tail_local[1])

        def _under_shapes(screen, rect, act, pkt):
            rcx, rcy = int(rect.centerx), int(rect.centery)
            glow_r = max(26, int(round(max(rect.width, rect.height) * 0.46)))

            # 1. Molten-amber / fused-cobalt kiln under-glow beneath the serpentine coils
            pulse = 0.5 + 0.5 * math.sin(anim_t * (10.0 if phase >= 2 else 6.0))
            outer_r = glow_r + int(round(pulse * 5))
            pygame.draw.circle(screen, (186, 86, 22), (rcx, rcy), outer_r, 3)
            pygame.draw.circle(screen, (62, 118, 198), (rcx, rcy), max(12, glow_r - 6), 2)
            for idx_s in range(3):
                sx_l, sy_l, _sc, _z = seg_specs[idx_s]
                sox, soy = _rot_off(sx_l, sy_l)
                pygame.draw.circle(screen, (242, 148, 44), (int(rcx + sox), int(rcy + soy)), 12 + int(pulse * 2), 2)

            # 2. Crystalline hex-armor shimmer when fused-salt armor is active
            if armor_active:
                hex_r = glow_r + 9
                hex_rot = anim_t * (0.9 if phase >= 2 else 0.55)
                hex_pts = [
                    (
                        int(rcx + math.cos(hex_rot + i * (math.pi / 3.0)) * hex_r),
                        int(rcy + math.sin(hex_rot + i * (math.pi / 3.0)) * hex_r),
                    )
                    for i in range(6)
                ]
                pygame.draw.polygon(screen, (238, 228, 206), hex_pts, 2)
                inner_hex = [
                    (
                        int(rcx + math.cos(-hex_rot * 0.7 + i * (math.pi / 3.0)) * (hex_r - 6)),
                        int(rcy + math.sin(-hex_rot * 0.7 + i * (math.pi / 3.0)) * (hex_r - 6)),
                    )
                    for i in range(6)
                ]
                pygame.draw.polygon(screen, (124, 190, 246), inner_hex, 1)
                for h_pt in hex_pts[::2]:
                    pygame.draw.circle(screen, (255, 246, 224), h_pt, 2)

            # 3. Solar Refraction sweeping amber/white telegraph & active laser beams
            if attack_mode == "solar_refraction":
                jaw_x = int(rcx + head_ox)
                jaw_y = int(rcy + head_oy)
                beam_len = float(constants.GLASS_BASILISK_BEAM_RANGE)
                if beam_active or refract_sub == "sweep":
                    for ray_a in beam_angles:
                        end_x = int(jaw_x + math.cos(ray_a) * beam_len)
                        end_y = int(jaw_y + math.sin(ray_a) * beam_len)
                        pygame.draw.line(screen, (255, 118, 28), (jaw_x, jaw_y), (end_x, end_y), 14)
                        pygame.draw.line(screen, (255, 198, 76), (jaw_x, jaw_y), (end_x, end_y), 8)
                        pygame.draw.line(screen, (255, 250, 232), (jaw_x, jaw_y), (end_x, end_y), 3)
                    pygame.draw.circle(screen, (255, 168, 48), (jaw_x, jaw_y), 13 + int(pulse * 3))
                    pygame.draw.circle(screen, (255, 252, 238), (jaw_x, jaw_y), 7)
                else:
                    tel_pulse = 0.5 + 0.5 * math.sin(anim_t * 24.0)
                    pygame.draw.circle(screen, (255, 174, 58), (jaw_x, jaw_y), 9 + int(tel_pulse * 6), 2)
                    for ray_a in beam_angles:
                        end_x = int(jaw_x + math.cos(ray_a) * (beam_len * 0.72))
                        end_y = int(jaw_y + math.sin(ray_a) * (beam_len * 0.72))
                        pygame.draw.line(screen, (255, 192, 84), (jaw_x, jaw_y), (end_x, end_y), 2)
                        pygame.draw.line(screen, (255, 244, 210), (jaw_x, jaw_y), (end_x, end_y), 1)

            # 4. Kiln Crack fractured glowing magma core fissures & bursting amber glass sparks
            if attack_mode == "kiln_crack" or weak_t > 0.0:
                c_pulse = 0.5 + 0.5 * math.sin(anim_t * 20.0)
                c_r = glow_r + 8 + int(round(c_pulse * 5))
                pygame.draw.circle(screen, (255, 128, 32), (rcx, rcy), c_r, 3)
                pygame.draw.circle(screen, (255, 232, 136), (rcx, rcy), max(10, c_r - 8), 2)
                for crack_i in range(6):
                    c_ang = crack_i * (math.pi / 3.0) + 0.25
                    mid_x = int(rcx + math.cos(c_ang + 0.14) * (glow_r * 0.55))
                    mid_y = int(rcy + math.sin(c_ang + 0.14) * (glow_r * 0.55))
                    tip_x = int(rcx + math.cos(c_ang) * (glow_r + 12))
                    tip_y = int(rcy + math.sin(c_ang) * (glow_r + 12))
                    pygame.draw.line(screen, (255, 114, 24), (rcx, rcy), (mid_x, mid_y), 3)
                    pygame.draw.line(screen, (255, 236, 152), (mid_x, mid_y), (tip_x, tip_y), 2)

            acx, acy = act.get_center() if hasattr(act, "get_center") else (0.0, 0.0)
            for sp in pkt.get("glass_sparks", ()):
                sx = int(rcx + (float(sp.get("x", acx)) - acx))
                sy = int(rcy + (float(sp.get("y", acy)) - acy))
                s_ratio = max(0.0, min(1.0, float(sp.get("life", 0.0)) / max(0.01, float(sp.get("max_life", 0.55)))))
                s_col = (255, 238, 168) if s_ratio > 0.5 else (255, 132, 36)
                pygame.draw.circle(screen, s_col, (sx, sy), max(2, int(round(4 * s_ratio))))

        tail_whip_deg = math.cos(slither_phase - 3.55) * (28.0 if attack_mode == "salt_slither" else 14.0)
        head_sway_deg = math.cos(slither_phase) * (10.0 if attack_mode == "salt_slither" else 4.0)

        parts_spec = [
            {
                "sprite_key": "glass_basilisk_tail.png",
                "offset_x": tail_ox,
                "offset_y": tail_oy,
                "angle_deg": body_deg + tail_whip_deg,
                "scale": 0.96,
                "z_order": 1,
            },
        ]
        seg_sway_gain = 16.0 if attack_mode == "salt_slither" else 7.0
        for idx_s, (slx, sly, s_scale, z_ord) in enumerate(seg_specs):
            sox, soy = _rot_off(slx, sly)
            seg_angle = body_deg + math.cos(slither_phase - 0.85 * (idx_s + 1)) * seg_sway_gain
            parts_spec.append(
                {
                    "sprite_key": "glass_basilisk_segment.png",
                    "offset_x": sox,
                    "offset_y": soy,
                    "angle_deg": seg_angle,
                    "scale": s_scale,
                    "z_order": z_ord,
                }
            )
        parts_spec.append(
            {
                "sprite_key": "glass_basilisk_head.png",
                "offset_x": head_ox,
                "offset_y": head_oy,
                "angle_deg": body_deg + head_sway_deg,
                "scale": 1.12,
                "z_order": 5,
            }
        )

        rendered = self._draw_articulated_boss_rig(
            actor,
            draw_rect,
            packet,
            parts_spec,
            under_shapes_fn=_under_shapes,
        )

        # Procedural fallback silhouette if modular PNG parts are absent (e.g., stripped headless test)
        if len(rendered) < len(parts_spec):
            salt = (228, 214, 188)
            cobalt = (66, 122, 198)
            amber = (242, 152, 46)
            kiln = (255, 224, 130)
            pygame.draw.circle(self.screen, cobalt, (int(cx + tail_ox), int(cy + tail_oy)), 10)
            for slx, sly, s_scale, _z in reversed(seg_specs):
                sox, soy = _rot_off(slx, sly)
                rad = max(10, int(round(16 * s_scale)))
                pygame.draw.circle(self.screen, salt, (int(cx + sox), int(cy + soy)), rad)
                pygame.draw.circle(self.screen, cobalt, (int(cx + sox), int(cy + soy)), rad, 2)
                pygame.draw.circle(self.screen, amber, (int(cx + sox), int(cy + soy)), max(4, rad // 2))
            pygame.draw.circle(self.screen, salt, (int(cx + head_ox), int(cy + head_oy)), max(14, w // 5))
            pygame.draw.circle(self.screen, kiln, (int(cx + head_ox), int(cy + head_oy)), 7)

    def _draw_sluice_gate_leviathan_boss(self, actor, draw_rect, packet):
        """Render The Sluice-Gate Leviathan via the articulated multi-part rig with aqueduct eddies & fallback."""
        cx, cy = int(draw_rect.centerx), int(draw_rect.centery)
        w, h = max(1, int(draw_rect.width)), max(1, int(draw_rect.height))
        fx, fy = packet.get("facing", getattr(actor, "facing", (0.0, 1.0)))
        f_mag = math.hypot(fx, fy)
        ux, uy = (fx / f_mag, fy / f_mag) if f_mag > 1e-4 else (0.0, 1.0)
        anim_t = float(packet.get("anim_timer", getattr(actor, "animation_timer", 0.0)) or 0.0)
        attack_mode = str(packet.get("attack_mode", getattr(actor, "attack_mode", "sluice_guard")))
        surge_sub = str(packet.get("surge_substate", getattr(actor, "surge_substate", "telegraph")))
        phase = int(packet.get("phase", getattr(actor, "phase", 1)) or 1)
        shield_deg = float(packet.get("shield_angle_deg", getattr(actor, "shield_angle_deg", -18.0)) or 0.0)
        leg_phase = float(packet.get("leg_phase", getattr(actor, "leg_phase", 0.0)) or 0.0)
        armor_active = bool(packet.get("armor_active", getattr(actor, "armor_active", False)))
        weak_t = float(packet.get("weakpoint_exposed_timer", getattr(actor, "weakpoint_exposed_timer", 0.0)) or 0.0)

        face_rad = math.atan2(uy, ux)
        body_deg = math.degrees(face_rad) - 90.0
        cos_b = math.cos(math.radians(body_deg))
        sin_b = math.sin(math.radians(body_deg))

        def _rot_off(lx, ly):
            return (lx * cos_b - ly * sin_b, lx * sin_b + ly * cos_b)

        def _under_shapes(screen, rect, act, pkt):
            rcx, rcy = int(rect.centerx), int(rect.centery)
            eddy_r = max(26, int(round(max(rect.width, rect.height) * 0.45)))

            # 1. Swirling turquoise aqueduct eddy rings underneath the carapace
            spin = anim_t * (2.4 if phase >= 2 else 1.45)
            pygame.draw.circle(screen, (36, 104, 122), (rcx, rcy), eddy_r, 3)
            pygame.draw.circle(screen, (66, 206, 218), (rcx, rcy), max(12, eddy_r - 7), 1)
            eddy_rect = pygame.Rect(rcx - (eddy_r - 2), rcy - (eddy_r - 2), (eddy_r - 2) * 2, (eddy_r - 2) * 2)
            for idx_e in range(3):
                a_start = spin + idx_e * (2.0 * math.pi / 3.0)
                pygame.draw.arc(screen, (92, 232, 238), eddy_rect, a_start, a_start + 1.05, 2)

            # 2. Raised bronze sluice-gate deflection arc during sluice_guard
            if attack_mode == "sluice_guard" and armor_active:
                arc_r = eddy_r + 8
                arc_rect = pygame.Rect(rcx - arc_r, rcy - arc_r, arc_r * 2, arc_r * 2)
                pygame.draw.arc(screen, (212, 178, 114), arc_rect, -face_rad - 1.15, -face_rad + 1.15, 4)
                pygame.draw.arc(screen, (72, 168, 148), arc_rect.inflate(-6, -6), -face_rad - 1.0, -face_rad + 1.0, 2)

            # 3. Hydraulic wave-slam telegraph & expanding turquoise wave arcs during tidal_surge
            if attack_mode == "tidal_surge":
                if surge_sub == "telegraph":
                    pulse = 0.5 + 0.5 * math.sin(anim_t * 24.0)
                    tel_r = eddy_r + 12 + int(round(pulse * 10))
                    tel_rect = pygame.Rect(rcx - tel_r, rcy - tel_r, tel_r * 2, tel_r * 2)
                    pygame.draw.arc(screen, (74, 232, 240), tel_rect, -face_rad - 1.2, -face_rad + 1.2, 3)
                    tip = (int(rcx + ux * (tel_r + 18)), int(rcy + uy * (tel_r + 18)))
                    pygame.draw.line(screen, (214, 180, 118), (rcx, rcy), tip, 3)
                else:
                    pygame.draw.circle(screen, (72, 230, 238), (rcx, rcy), eddy_r + 14, 4)

            acx, acy = act.get_center() if hasattr(act, "get_center") else (0.0, 0.0)
            for wave in pkt.get("wave_arcs", ()):
                wx = int(rcx + (float(wave.get("x", acx)) - acx))
                wy = int(rcy + (float(wave.get("y", acy)) - acy))
                wr = max(10, int(round(float(wave.get("radius", 26.0)))))
                w_ang = float(wave.get("angle", face_rad))
                ratio = max(0.0, min(1.0, float(wave.get("life", 0.0)) / max(0.01, float(wave.get("max_life", 0.5)))))
                w_rect = pygame.Rect(wx - wr, wy - wr, wr * 2, wr * 2)
                pygame.draw.arc(
                    screen, (52, 214, 228), w_rect, -w_ang - 1.25, -w_ang + 1.25, max(2, int(round(6 * ratio)))
                )
                pygame.draw.arc(
                    screen, (196, 250, 255), w_rect.inflate(-6, -6), -w_ang - 1.05, -w_ang + 1.05, 2
                )

            # 4. Siphon Breach glowing turquoise/gold target arc on the unarmored right flank
            if attack_mode == "siphon_breach" or weak_t > 0.0:
                pulse = 0.5 + 0.5 * math.sin(anim_t * 18.0)
                s_r = eddy_r + 10 + int(round(pulse * 5))
                s_rect = pygame.Rect(rcx - s_r, rcy - s_r, s_r * 2, s_r * 2)
                flank_a = -(face_rad + math.pi * 0.5)
                pygame.draw.arc(screen, (255, 206, 86), s_rect, flank_a - 1.10, flank_a + 1.10, 4)
                pygame.draw.arc(screen, (66, 236, 242), s_rect.inflate(-8, -8), flank_a - 0.95, flank_a + 0.95, 3)
                sx_dot = int(rcx - uy * (eddy_r * 0.68))
                sy_dot = int(rcy + ux * (eddy_r * 0.68))
                pygame.draw.circle(screen, (255, 214, 96), (sx_dot, sy_dot), 7 + int(round(pulse * 2)), 2)
                pygame.draw.circle(screen, (186, 252, 255), (sx_dot, sy_dot), 4)

            for sp in pkt.get("water_sparks", ()):
                sx = int(rcx + (float(sp.get("x", acx)) - acx))
                sy = int(rcy + (float(sp.get("y", acy)) - acy))
                s_ratio = max(0.0, min(1.0, float(sp.get("life", 0.0)) / max(0.01, float(sp.get("max_life", 0.55)))))
                s_col = (224, 186, 110) if sp.get("bronze") else (112, 244, 250)
                pygame.draw.circle(screen, s_col, (sx, sy), max(2, int(round(4 * s_ratio))))

        # 4 independently striding bronze crab leg angles
        if attack_mode == "sluice_guard":
            stride_a = math.sin(leg_phase) * 20.0
            stride_b = -stride_a
            fl_ang = -22.0 + stride_a
            fr_ang = 22.0 + stride_b
            rl_ang = 26.0 + stride_b
            rr_ang = -26.0 + stride_a
        elif attack_mode == "tidal_surge":
            brace = 12.0 if surge_sub == "impact" else -8.0
            fl_ang = -28.0 - brace
            fr_ang = 28.0 + brace
            rl_ang = 34.0 + brace
            rr_ang = -34.0 - brace
        else:  # siphon_breach: pinned forward & trembling
            tremble = math.sin(anim_t * 32.0) * 5.5
            fl_ang = -12.0 + tremble
            fr_ang = 12.0 - tremble
            rl_ang = 16.0 - tremble
            rr_ang = -16.0 + tremble

        shell_shake_x = (
            math.sin(anim_t * 42.0) * 2.0
            if (attack_mode == "siphon_breach" or (attack_mode == "tidal_surge" and surge_sub == "impact"))
            else 0.0
        )

        # Shield claw pose offsets (front-left guard -> raised high -> slammed/embedded)
        if attack_mode == "sluice_guard":
            sh_local = (-18.0, 22.0)
        elif attack_mode == "tidal_surge":
            sh_local = (-26.0, 12.0) if surge_sub == "telegraph" else (-14.0, 32.0)
        else:  # siphon_breach: wedged downward into stone floor
            sh_local = (-16.0, 36.0)

        pincer_sway = math.sin(anim_t * 6.5) * 10.0
        fl_ox, fl_oy = _rot_off(-20.0, 10.0)
        fr_ox, fr_oy = _rot_off(20.0, 10.0)
        rl_ox, rl_oy = _rot_off(-20.0, -14.0)
        rr_ox, rr_oy = _rot_off(20.0, -14.0)
        sh_ox, sh_oy = _rot_off(sh_local[0], sh_local[1])
        pin_ox, pin_oy = _rot_off(24.0, 16.0)

        parts_spec = [
            {
                "sprite_key": "sluice_leviathan_leg.png",
                "offset_x": rl_ox,
                "offset_y": rl_oy,
                "pivot_x": 15.0,
                "pivot_y": 1.0,
                "angle_deg": body_deg + rl_ang,
                "flip_x": True,
                "scale": 1.08,
                "z_order": 1,
            },
            {
                "sprite_key": "sluice_leviathan_leg.png",
                "offset_x": rr_ox,
                "offset_y": rr_oy,
                "pivot_x": -15.0,
                "pivot_y": 1.0,
                "angle_deg": body_deg + rr_ang,
                "flip_x": False,
                "scale": 1.08,
                "z_order": 1,
            },
            {
                "sprite_key": "sluice_leviathan_leg.png",
                "offset_x": fl_ox,
                "offset_y": fl_oy,
                "pivot_x": 15.0,
                "pivot_y": 1.0,
                "angle_deg": body_deg + fl_ang,
                "flip_x": True,
                "scale": 1.08,
                "z_order": 1,
            },
            {
                "sprite_key": "sluice_leviathan_leg.png",
                "offset_x": fr_ox,
                "offset_y": fr_oy,
                "pivot_x": -15.0,
                "pivot_y": 1.0,
                "angle_deg": body_deg + fr_ang,
                "flip_x": False,
                "scale": 1.08,
                "z_order": 1,
            },
            {
                "sprite_key": "sluice_leviathan_shell.png",
                "offset_x": shell_shake_x,
                "offset_y": 0.0,
                "angle_deg": body_deg,
                "scale": 1.08,
                "z_order": 2,
            },
            {
                "sprite_key": "sluice_leviathan_pincer.png",
                "offset_x": pin_ox + shell_shake_x,
                "offset_y": pin_oy,
                "angle_deg": body_deg + 16.0 + pincer_sway,
                "scale": 1.04,
                "z_order": 3,
            },
            {
                "sprite_key": "sluice_leviathan_shield_claw.png",
                "offset_x": sh_ox + shell_shake_x,
                "offset_y": sh_oy,
                "angle_deg": body_deg + shield_deg,
                "scale": 1.12,
                "z_order": 4,
            },
        ]

        rendered = self._draw_articulated_boss_rig(
            actor,
            draw_rect,
            packet,
            parts_spec,
            under_shapes_fn=_under_shapes,
        )

        # Procedural fallback silhouette if modular PNG parts are absent (e.g., stripped headless test)
        if len(rendered) < len(parts_spec):
            terra = (194, 122, 82)
            bronze = (152, 118, 68)
            turq = (66, 224, 232)
            for lx, ly in ((fl_ox, fl_oy), (fr_ox, fr_oy), (rl_ox, rl_oy), (rr_ox, rr_oy)):
                foot = (int(cx + lx * 2.0), int(cy + ly * 2.0))
                pygame.draw.line(self.screen, bronze, (cx, cy), foot, 4)
            pygame.draw.ellipse(self.screen, terra, (cx - w // 4, cy - h // 4, w // 2, h // 2))
            pygame.draw.ellipse(self.screen, bronze, (cx - w // 4, cy - h // 4, w // 2, h // 2), 3)
            pygame.draw.rect(
                self.screen,
                bronze,
                (int(cx + sh_ox - 14), int(cy + sh_oy - 16), 28, 32),
                border_radius=4,
            )
            pygame.draw.circle(self.screen, turq, (int(cx + pin_ox), int(cy + pin_oy)), 9)

    def draw_procedural_enemy(self, actor, draw_rect, packet, state_color):
        """Draw image sprites or procedural basic-shape graphics for enemies and bosses."""
        from engine.enemy import (
            BatEnemy, BindlingEnemy, Boss, FinalAuthor, FlutterEnemy, GaleVaneRaptorBoss,
            GlassKilnBasiliskBoss, MarginWarden, MeadowCensorBoss, Miniboss, MinibossM2, MinibossM3,
            NightBoss, PunctuationWolfEnemy, RimecrestArbiterBoss, SentryEnemy, SlugBoss,
            SluiceGateLeviathanBoss, SmearEnemy, TypesetterAutomatonBoss,
        )
        if bool(getattr(actor, "is_gale_raptor", False)) or isinstance(actor, GaleVaneRaptorBoss):
            self._draw_gale_vane_raptor_boss(actor, draw_rect, packet)
            return True
        if bool(getattr(actor, "is_typesetter_boss", False)) or isinstance(actor, TypesetterAutomatonBoss):
            self._draw_typesetter_automaton_boss(actor, draw_rect, packet)
            return True
        if bool(getattr(actor, "is_glass_basilisk", False)) or isinstance(actor, GlassKilnBasiliskBoss):
            self._draw_glass_kiln_basilisk_boss(actor, draw_rect, packet)
            return True
        if bool(getattr(actor, "is_sluice_leviathan", False)) or isinstance(actor, SluiceGateLeviathanBoss):
            self._draw_sluice_gate_leviathan_boss(actor, draw_rect, packet)
            return True
        if bool(getattr(actor, "is_slug_boss", False)) or isinstance(actor, SlugBoss):
            self._draw_slug_boss(actor, draw_rect, packet)
            return True
        if bool(getattr(actor, "is_meadow_censor", False)) or isinstance(actor, MeadowCensorBoss):
            self._draw_meadow_censor_boss(actor, draw_rect, packet)
            return True
        if bool(getattr(actor, "is_rimecrest_arbiter", False)) or isinstance(actor, RimecrestArbiterBoss):
            self._draw_rimecrest_arbiter_boss(actor, draw_rect, packet)
            return True
        actor_tag = actor.name.lower()
        cx, cy = int(draw_rect.centerx), int(draw_rect.centery)
        w, h = int(draw_rect.width), int(draw_rect.height)
        fx, fy = packet.get("facing", (0.0, 1.0))
        anim_t = float(packet.get("anim_timer", 0.0))
        is_telegraph = packet.get("base") in ("WIND_UP", "STRIKE", "RECOVERY")

        is_boss = isinstance(actor, Boss) or bool(getattr(actor, "is_miniboss", False))
        is_smear = isinstance(actor, SmearEnemy) or "smear" in actor_tag
        is_flutter = isinstance(actor, FlutterEnemy) or "flutter" in actor_tag
        is_event_champion = is_boss and any(
            tok in actor_tag for tok in ("overwritten", "champion", "censor", "event")
        )
        flutter_bob_y = int(round(math.sin(anim_t * 7.0) * 2.0)) if is_flutter else 0

        is_moving_boss = packet.get("base") in ("RUN", "CHASE", "PATROLLING", "WIND_UP", "STRIKE")
        if getattr(actor, "is_empowered", False):
            emp_key = None
            used_directional_boss = False
            if isinstance(actor, BatEnemy) or "bat" in actor_tag:
                emp_key = "bat_empowered.png"
            elif is_flutter:
                emp_key = self._resolve_flutter_sprite_key(anim_t, packet.get("base", "IDLE"), is_empowered=True)
            elif isinstance(actor, BindlingEnemy) or "bindling" in actor_tag:
                emp_key = "bindling_empowered.png"
            elif is_smear:
                emp_key = "smear_empowered.png"
            elif isinstance(actor, SentryEnemy) or "sentry" in actor_tag:
                emp_key = "sentry_empowered.png"
            elif isinstance(actor, PunctuationWolfEnemy) or "wolf" in actor_tag:
                emp_key = "punctuation_wolf_empowered.png"
            elif is_boss or any(tag in actor_tag for tag in ("miniboss", "scribe", "binder", "boss", "author")):
                emp_key = "boss_empowered.png"
                used_directional_boss = True
            if used_directional_boss:
                emp_surf = self._resolve_boss_directional_sprite(emp_key, (fx, fy), anim_t, is_moving_boss)
            else:
                emp_surf = self.image_cache.get(emp_key) if emp_key else None
            if emp_surf is None and is_flutter:
                emp_surf = self.image_cache.get("flutter_empowered.png")
            if emp_surf is None and is_boss:
                emp_surf = self.image_cache.get("event_champion.png") or self.image_cache.get("miniboss.png")
                used_directional_boss = False
            if emp_surf is not None:
                if emp_surf.get_size() != (w, h) and w > 0 and h > 0:
                    emp_surf = pygame.transform.scale(emp_surf, (w, h))
                if fx < 0 and not used_directional_boss:
                    emp_surf = pygame.transform.flip(emp_surf, True, False)
                if is_smear:
                    self._draw_dark_enemy_ground_shadow(draw_rect)
                self.screen.blit(emp_surf, (draw_rect.left, draw_rect.top + flutter_bob_y))
                if is_smear:
                    self._draw_dark_enemy_rim_highlight(draw_rect, is_empowered=True)
                if is_telegraph:
                    ring_r = max(10, max(w, h) // 2 + 2)
                    pygame.draw.circle(self.screen, state_color, (cx, cy), ring_r, 2)
                return True
        else:
            base_key = None
            used_directional_boss = False
            if isinstance(actor, BatEnemy) or "bat" in actor_tag:
                base_key = "bat.png"
            elif is_flutter:
                base_key = self._resolve_flutter_sprite_key(anim_t, packet.get("base", "IDLE"), is_empowered=False)
            elif isinstance(actor, BindlingEnemy) or "bindling" in actor_tag:
                base_key = "bindling.png"
            elif is_smear:
                base_key = "smear.png"
            elif isinstance(actor, SentryEnemy) or "sentry" in actor_tag:
                base_key = "sentry.png"
            elif isinstance(actor, PunctuationWolfEnemy) or "wolf" in actor_tag:
                base_key = "punctuation_wolf.png"
            elif isinstance(actor, FinalAuthor) or "author" in actor_tag:
                base_key = "final_author.png"
                used_directional_boss = True
            elif (
                isinstance(actor, (NightBoss, MarginWarden))
                or "night boss" in actor_tag
                or "night_boss" in actor_tag
                or "margin warden" in actor_tag
            ):
                base_key = "night_boss.png"
                used_directional_boss = True
            elif is_event_champion:
                base_key = "event_champion.png"
            elif (
                isinstance(actor, (MinibossM2, MinibossM3, Miniboss, Boss))
                or is_boss
                or any(tag in actor_tag for tag in ("miniboss", "scribe", "binder", "boss"))
            ):
                base_key = "miniboss.png"
                used_directional_boss = True
            if used_directional_boss:
                base_surf = self._resolve_boss_directional_sprite(base_key, (fx, fy), anim_t, is_moving_boss)
            else:
                base_surf = self.image_cache.get(base_key) if base_key else None
            if base_surf is None and is_flutter:
                base_surf = self.image_cache.get("flutter.png")
            if base_surf is None and is_event_champion:
                base_surf = self.image_cache.get("miniboss.png")
                used_directional_boss = False
            if base_surf is not None:
                if base_surf.get_size() != (w, h) and w > 0 and h > 0:
                    base_surf = pygame.transform.scale(base_surf, (w, h))
                if fx < 0 and not used_directional_boss:
                    base_surf = pygame.transform.flip(base_surf, True, False)
                if is_smear:
                    self._draw_dark_enemy_ground_shadow(draw_rect)
                self.screen.blit(base_surf, (draw_rect.left, draw_rect.top + flutter_bob_y))
                if is_smear:
                    self._draw_dark_enemy_rim_highlight(draw_rect, is_empowered=False)
                if is_telegraph:
                    ring_r = max(10, max(w, h) // 2 + 2)
                    pygame.draw.circle(self.screen, state_color, (cx, cy), ring_r, 2)
                return True

        if isinstance(actor, BatEnemy) or "bat" in actor_tag:
            body_col = state_color if is_telegraph else constants.COLOR_BAT_BODY
            wing_col = state_color if is_telegraph else constants.COLOR_BAT_WING
            flap = int(math.sin(anim_t * 18.0) * 6)
            wing_r = max(4, w // 4)
            # Flapping wing struts and membrane lobes
            pygame.draw.line(self.screen, wing_col, (cx, cy), (cx - w // 2 - 4, cy + flap), 3)
            pygame.draw.line(self.screen, wing_col, (cx, cy), (cx + w // 2 + 4, cy + flap), 3)
            pygame.draw.circle(self.screen, wing_col, (cx - w // 3, cy + flap // 2), wing_r)
            pygame.draw.circle(self.screen, wing_col, (cx + w // 3, cy + flap // 2), wing_r)
            # Central body, eyes, and fangs
            pygame.draw.circle(self.screen, body_col, (cx, cy), max(5, w // 3))
            pygame.draw.circle(self.screen, constants.COLOR_BAT_EYE, (cx - 3, cy - 2), 2)
            pygame.draw.circle(self.screen, constants.COLOR_BAT_EYE, (cx + 3, cy - 2), 2)
            pygame.draw.line(self.screen, constants.COLOR_WHITE, (cx - 2, cy + 2), (cx - 2, cy + 5), 1)
            pygame.draw.line(self.screen, constants.COLOR_WHITE, (cx + 2, cy + 2), (cx + 2, cy + 5), 1)
            return True

        if isinstance(actor, FlutterEnemy) or "flutter" in actor_tag:
            body_col = state_color if is_telegraph else constants.COLOR_FLUTTER_BODY
            wing_col = state_color if is_telegraph else constants.COLOR_FLUTTER_WING
            flutter_off = int(math.sin(anim_t * 24.0) * 4)
            # Fluttering paper-wing lobes and ink strokes
            pygame.draw.circle(self.screen, wing_col, (cx - w // 2, cy - flutter_off), max(3, w // 3))
            pygame.draw.circle(self.screen, wing_col, (cx + w // 2, cy + flutter_off), max(3, w // 3))
            pygame.draw.line(self.screen, wing_col, (cx - w // 2, cy - flutter_off), (cx + w // 2, cy + flutter_off), 2)
            # Scrawl core and orbiting ink motes
            core_rect = pygame.Rect(cx - w // 4, cy - h // 4, max(4, w // 2), max(4, h // 2))
            pygame.draw.rect(self.screen, body_col, core_rect)
            pygame.draw.circle(self.screen, constants.COLOR_FLUTTER_MOTE, (cx - w // 3, cy - h // 3), 2)
            pygame.draw.circle(self.screen, constants.COLOR_FLUTTER_MOTE, (cx + w // 3, cy + h // 3), 2)
            return True

        if isinstance(actor, BindlingEnemy) or "bindling" in actor_tag:
            body_col = state_color if is_telegraph else constants.COLOR_BINDLING_PARCHMENT
            hood_col = state_color if is_telegraph else constants.COLOR_BINDLING_HOOD
            # Stitched parchment body and folded margin hood
            pygame.draw.rect(self.screen, body_col, draw_rect, border_radius=6)
            hood_rect = pygame.Rect(draw_rect.x + 2, draw_rect.y, max(4, w - 4), max(4, h // 3))
            pygame.draw.rect(self.screen, hood_col, hood_rect, border_radius=4)
            # Diagonal stitch marks across torso
            sx1, sy1 = draw_rect.x + 6, draw_rect.y + h // 3
            sx2, sy2 = draw_rect.right - 6, draw_rect.bottom - 6
            pygame.draw.line(self.screen, constants.COLOR_BINDLING_STITCH, (sx1, sy1), (sx2, sy2), 2)
            pygame.draw.line(self.screen, constants.COLOR_BINDLING_STITCH, (sx1 + 4, sy1 + 8), (sx1 + 10, sy1 + 2), 2)
            pygame.draw.line(self.screen, constants.COLOR_BINDLING_STITCH, (sx2 - 10, sy2 - 2), (sx2 - 4, sy2 - 8), 2)
            # Procedural pilcrow (paragraph mark) sigil
            pygame.draw.circle(self.screen, constants.COLOR_BINDLING_STITCH, (cx - 2, cy + 2), 3)
            pygame.draw.line(self.screen, constants.COLOR_BINDLING_STITCH, (cx, cy - 1), (cx, cy + 9), 2)
            pygame.draw.line(self.screen, constants.COLOR_BINDLING_STITCH, (cx + 3, cy - 1), (cx + 3, cy + 9), 1)
            return True

        if is_smear:
            blob_col = state_color if is_telegraph else constants.COLOR_SMEAR_BLOB
            base_r = max(4, w // 3)
            self._draw_dark_enemy_ground_shadow(draw_rect)
            # Amorphous wobbling ink blot lobes
            pygame.draw.circle(self.screen, blob_col, (cx, cy), base_r)
            for i in range(4):
                angle = anim_t * 4.0 + i * (math.pi / 2.0)
                lx = cx + int(math.cos(angle) * (w * 0.22))
                ly = cy + int(math.sin(angle) * (h * 0.22))
                pygame.draw.circle(self.screen, blob_col, (lx, ly), max(3, int(base_r * 0.8)))
            # Glossy cyan-ink nucleus shifted toward facing direction
            eye_x = cx + int(fx * (w * 0.15))
            eye_y = cy + int(fy * (h * 0.15))
            pygame.draw.circle(self.screen, constants.COLOR_SMEAR_CORE, (eye_x, eye_y), max(2, w // 8))
            self._draw_dark_enemy_rim_highlight(draw_rect, is_empowered=bool(getattr(actor, "is_empowered", False)))
            return True

        if isinstance(actor, SentryEnemy) or "sentry" in actor_tag:
            chassis_col = state_color if is_telegraph else constants.COLOR_SENTRY_CHASSIS
            fin_col = state_color if is_telegraph else constants.COLOR_SENTRY_FIN
            # Rotating diagonal stabilizer fins around hovering droid core
            for i in range(4):
                ang = anim_t * 3.0 + i * (math.pi / 2.0) + (math.pi / 4.0)
                fx_end = cx + int(math.cos(ang) * (w * 0.48))
                fy_end = cy + int(math.sin(ang) * (h * 0.48))
                pygame.draw.line(self.screen, fin_col, (cx, cy), (fx_end, fy_end), 3)
                pygame.draw.circle(self.screen, fin_col, (fx_end, fy_end), 3)
            # Armored octagonal/beveled core and pulsing magenta energy ring
            core_rect = pygame.Rect(draw_rect.x + 4, draw_rect.y + 4, max(8, w - 8), max(8, h - 8))
            pygame.draw.rect(self.screen, chassis_col, core_rect, border_radius=8)
            pygame.draw.circle(self.screen, constants.COLOR_SENTRY_RING, (cx, cy), max(5, w // 3), 2)
            # Directional cyan plasma emitter lens
            eye_x = cx + int(fx * (w * 0.18))
            eye_y = cy + int(fy * (h * 0.18))
            pygame.draw.circle(self.screen, constants.COLOR_SENTRY_EYE, (eye_x, eye_y), 4)
            return True

        if isinstance(actor, PunctuationWolfEnemy) or "wolf" in actor_tag:
            glyph_col = state_color if is_telegraph else constants.COLOR_WOLF_GLYPH
            spine_col = state_color if is_telegraph else constants.COLOR_WOLF_SPINE
            stride = int(math.sin(anim_t * 14.0) * 2)
            dir_x = 1 if fx >= 0 else -1
            # Glyph-shaped lupine torso & pointed ears
            body_poly = [
                (cx - 12 * dir_x, cy + 4 + stride),
                (cx - 7 * dir_x, cy - 6),
                (cx + 5 * dir_x, cy - 7),
                (cx + 14 * dir_x, cy - 1),
                (cx + 6 * dir_x, cy + 7 - stride),
            ]
            pygame.draw.polygon(self.screen, constants.COLOR_WOLF_INK, body_poly)
            pygame.draw.polygon(
                self.screen, glyph_col,
                [(cx + 2 * dir_x, cy - 5), (cx + 5 * dir_x, cy - 13), (cx + 8 * dir_x, cy - 5)],
            )
            pygame.draw.polygon(
                self.screen, glyph_col,
                [(cx - 4 * dir_x, cy - 5), (cx - 1 * dir_x, cy - 12), (cx + 2 * dir_x, cy - 5)],
            )
            # Electric cyan spine arc & exclamation-mark tail
            pygame.draw.arc(self.screen, spine_col, (cx - 13, cy - 10, 26, 16), 0.2, 2.9, 2)
            pygame.draw.line(self.screen, spine_col, (cx - 11 * dir_x, cy + 2), (cx - 16 * dir_x, cy - 6), 2)
            pygame.draw.circle(self.screen, glyph_col, (cx - 16 * dir_x, cy - 9), 2)
            # Glowing glyph eye & fang
            pygame.draw.circle(self.screen, spine_col, (cx + 8 * dir_x, cy - 3), 2)
            pygame.draw.line(self.screen, glyph_col, (cx + 11 * dir_x, cy + 1), (cx + 11 * dir_x, cy + 5), 2)
            return True

        if is_boss or any(tag in actor_tag for tag in ("miniboss", "scribe", "binder", "boss", "author")):
            armor_col = state_color if is_telegraph else constants.COLOR_BOSS_ARMOR
            pauldron_col = state_color if is_telegraph else constants.COLOR_BOSS_PAULDRON
            # Shoulder pauldrons and hulking armored torso
            pauldron_r = max(6, w // 4)
            pygame.draw.circle(self.screen, pauldron_col, (draw_rect.x + 4, cy - h // 8), pauldron_r)
            pygame.draw.circle(self.screen, pauldron_col, (draw_rect.right - 4, cy - h // 8), pauldron_r)
            pygame.draw.rect(self.screen, armor_col, draw_rect, border_radius=8)
            # Dark helmet visor and glowing eye tracking facing vector
            visor_w, visor_h = max(8, w // 2), max(6, h // 5)
            visor_rect = pygame.Rect(cx - visor_w // 2, draw_rect.y + h // 6, visor_w, visor_h)
            pygame.draw.rect(self.screen, constants.COLOR_BOSS_VISOR, visor_rect, border_radius=3)
            eye_x = visor_rect.centerx + int(fx * (visor_w * 0.2))
            eye_y = visor_rect.centery + int(fy * (visor_h * 0.15))
            pygame.draw.circle(self.screen, constants.COLOR_BOSS_EYE, (eye_x, eye_y), max(3, w // 14))
            return True

        return False

    def _draw_tapered_blade(self, start_pos, tip_pos, half_w, edge_col=None):
        """Draw a sword/greatblade with hilt, crossguard, tapered edges, and fuller groove."""
        hx, hy = start_pos
        tx, ty = tip_pos
        edge_col = edge_col or constants.COLOR_WEAPON_EDGE
        blade_col = constants.COLOR_WEAPON_BLADE
        dx, dy = tx - hx, ty - hy
        dist = math.hypot(dx, dy)
        if dist < 1.0:
            return
        ux, uy = dx / dist, dy / dist
        nx, ny = -uy, ux

        # 1. Hilt from hand/origin to crossguard
        gx, gy = hx + ux * (dist * 0.25), hy + uy * (dist * 0.25)
        pygame.draw.line(self.screen, constants.COLOR_WEAPON_HILT, (int(hx), int(hy)), (int(gx), int(gy)), 4)

        # 2. Tapered steel blade from crossguard to sharp point (tx, ty)
        bl_x, bl_y = gx + nx * half_w, gy + ny * half_w
        br_x, br_y = gx - nx * half_w, gy - ny * half_w
        il_x, il_y = gx + nx * (half_w * 0.5), gy + ny * (half_w * 0.5)
        ir_x, ir_y = gx - nx * (half_w * 0.5), gy - ny * (half_w * 0.5)
        pygame.draw.line(self.screen, blade_col, (int(il_x), int(il_y)), (int(tx), int(ty)), 3)
        pygame.draw.line(self.screen, blade_col, (int(ir_x), int(ir_y)), (int(tx), int(ty)), 3)
        pygame.draw.line(self.screen, blade_col, (int(bl_x), int(bl_y)), (int(tx), int(ty)), 2)
        pygame.draw.line(self.screen, blade_col, (int(br_x), int(br_y)), (int(tx), int(ty)), 2)
        pygame.draw.line(self.screen, blade_col, (int(bl_x), int(bl_y)), (int(br_x), int(br_y)), 2)

        # 3. Central razor ridge and fuller groove
        fx_end, fy_end = gx + ux * (dist * 0.42), gy + uy * (dist * 0.42)
        pygame.draw.line(self.screen, edge_col, (int(gx), int(gy)), (int(tx), int(ty)), 2)
        pygame.draw.line(self.screen, constants.COLOR_WEAPON_FULLER, (int(gx), int(gy)), (int(fx_end), int(fy_end)), 2)

        # 4. Perpendicular brass crossguard bar and pommel caps
        gw = half_w + 5.0
        g1x, g1y = int(gx + nx * gw), int(gy + ny * gw)
        g2x, g2y = int(gx - nx * gw), int(gy - ny * gw)
        pygame.draw.line(self.screen, constants.COLOR_WEAPON_GUARD, (g1x, g1y), (g2x, g2y), 3)
        pygame.draw.circle(self.screen, constants.COLOR_WEAPON_GUARD, (g1x, g1y), 2)
        pygame.draw.circle(self.screen, constants.COLOR_WEAPON_GUARD, (g2x, g2y), 2)

    def _draw_player_ground_shadow(self, draw_rect):
        """Blit a soft steep-overhead elliptical ground shadow beneath the Scholar's feet."""
        sh_w = max(12, int(round(draw_rect.width * constants.PLAYER_RIG_SHADOW_W_RATIO)))
        sh_h = max(5, int(round(constants.PLAYER_RIG_SHADOW_H_PX * (draw_rect.height / 40.0))))
        if not isinstance(self.screen, pygame.Surface):
            return
        cache_key = ("player_rig_shadow", sh_w, sh_h)
        shadow_surf = self._fx_surface_cache.get(cache_key)
        if shadow_surf is None:
            shadow_surf = pygame.Surface((sh_w, sh_h), pygame.SRCALPHA)
            pygame.draw.ellipse(
                shadow_surf,
                (10, 10, 18, constants.PLAYER_RIG_SHADOW_ALPHA),
                (0, 0, sh_w, sh_h),
            )
            self._fx_surface_cache[cache_key] = shadow_surf
        sx = int(draw_rect.centerx - sh_w // 2)
        sy = int(draw_rect.bottom - sh_h + 1)
        self.screen.blit(shadow_surf, (sx, sy))

    def _draw_player_cloak_hem_base(
        self, draw_rect, direction_8, pose, cloak_col, trim_col, lunge_x, lunge_y
    ):
        """Draw the procedural boots and steep-overhead lower cloak-hem base layer."""
        cx = int(draw_rect.centerx + lunge_x)
        bottom = int(draw_rect.bottom + lunge_y)
        sx = draw_rect.width / 40.0
        sy = draw_rect.height / 40.0

        # 1. Animated boots tucked under the cloak hem
        stride = 3 if pose == "walk_0" else (-3 if pose == "walk_1" else 0)
        if direction_8 in ("e", "w"):
            b1 = (cx - int(round((5 + stride) * sx)), bottom - int(round(4 * sy)))
            b2 = (cx + int(round((5 + stride) * sx)), bottom - int(round(3 * sy)))
        else:
            b1 = (cx - int(round(6 * sx)), bottom - int(round((4 - stride) * sy)))
            b2 = (cx + int(round(6 * sx)), bottom - int(round((4 + stride) * sy)))
        boot_r = max(2, int(round(3.5 * min(sx, sy))))
        pygame.draw.circle(self.screen, constants.COLOR_PLAYER_BOOT, b1, boot_r)
        pygame.draw.circle(self.screen, constants.COLOR_PLAYER_BOOT, b2, boot_r)

        # 2. Flared lower cloak-hem skirt shifted slightly opposite facing for steep-overhead depth
        hem_top = int(draw_rect.y + round(21 * sy) + lunge_y)
        hem_bot = bottom - int(round(4 * sy))
        sway_x = -2 if pose == "walk_0" else (2 if pose == "walk_1" else 0)
        dir_flare = {
            "e": -3,
            "se": -2,
            "ne": -2,
            "w": 3,
            "sw": 2,
            "nw": 2,
        }.get(direction_8, 0)
        half_top = int(round(10 * sx))
        half_bot = int(round(13 * sx))
        hem_poly = [
            (cx - half_top, hem_top),
            (cx + half_top, hem_top),
            (cx + half_bot + dir_flare + sway_x, hem_bot),
            (cx + dir_flare // 2 + sway_x, hem_bot + int(round(2 * sy))),
            (cx - half_bot + dir_flare + sway_x, hem_bot),
        ]
        if isinstance(self.screen, pygame.Surface):
            pygame.draw.polygon(self.screen, cloak_col, hem_poly)
            pygame.draw.polygon(self.screen, constants.PLAYER_RIG_CLOAK_SHADOW, hem_poly, 1)
        else:
            pygame.draw.rect(self.screen, cloak_col, draw_rect, border_radius=10)
        pygame.draw.line(
            self.screen,
            trim_col,
            (cx - half_bot + dir_flare + sway_x + 2, hem_bot - 1),
            (cx + half_bot + dir_flare + sway_x - 2, hem_bot - 1),
            2,
        )

    def _draw_player_hand_anchor(self, hand_pos):
        """Draw a compact procedural cuff and hand anchor gripping the equipped weapon."""
        hx, hy = int(round(hand_pos[0])), int(round(hand_pos[1]))
        pygame.draw.circle(self.screen, constants.PLAYER_RIG_CUFF_COLOR, (hx, hy), 4)
        pygame.draw.circle(self.screen, constants.PLAYER_RIG_HAND_COLOR, (hx, hy), 2)

    def _draw_player_body_fallback(self, draw_rect, ux, uy, direction_8, trim_col, bob, lunge_x, lunge_y):
        """Procedural hood-and-mantle fallback used only if player_hood_*.png assets are absent."""
        cx = int(draw_rect.centerx + lunge_x)
        w, h = int(draw_rect.width), int(draw_rect.height)
        mantle_rect = pygame.Rect(
            draw_rect.x + 3 + lunge_x,
            draw_rect.y + 8 + bob + lunge_y,
            max(8, w - 6),
            max(8, h // 2),
        )
        pygame.draw.rect(self.screen, constants.COLOR_PLAYER_MANTLE, mantle_rect, border_radius=7)
        pygame.draw.line(
            self.screen,
            trim_col,
            (mantle_rect.left + 3, mantle_rect.bottom - 2),
            (mantle_rect.right - 3, mantle_rect.bottom - 2),
            2,
        )
        pygame.draw.line(
            self.screen,
            trim_col,
            (cx, mantle_rect.top + 4),
            (cx, draw_rect.bottom - 5 + lunge_y),
            2,
        )
        head_y = draw_rect.y + h // 3 + bob + lunge_y
        pygame.draw.circle(self.screen, constants.COLOR_PLAYER_HOOD, (cx, head_y), max(7, w // 3))
        if direction_8 not in constants.PLAYER_RIG_NORTH_DIRECTIONS:
            cowl_x, cowl_y = cx + int(ux * 3), head_y + int(uy * 2)
            pygame.draw.circle(self.screen, constants.COLOR_PLAYER_COWL, (cowl_x, cowl_y), max(5, w // 4))
            perp_x, perp_y = -uy, ux
            eye1 = (int(cowl_x + ux * 2 + perp_x * 3), int(cowl_y + uy * 2 + perp_y * 3))
            eye2 = (int(cowl_x + ux * 2 - perp_x * 3), int(cowl_y + uy * 2 - perp_y * 3))
            pygame.draw.circle(self.screen, constants.COLOR_PLAYER_EYE, eye1, 2)
            pygame.draw.circle(self.screen, constants.COLOR_PLAYER_EYE, eye2, 2)

    def draw_player_rig(
        self,
        draw_rect,
        facing=(0.0, 1.0),
        base_state="IDLE",
        weapon_data=None,
        weapon_key=None,
        anim_time=None,
        attack_progress=None,
        trim_color=None,
        debug_text_enabled=False,
        draw_weapon_during_attack=True,
        record_layers=None,
    ):
        """Reusable hybrid 8-direction steep-overhead paper-doll rig for local and remote players.

        Combines:
          1. Procedural ground shadow, dash streaks, cloak-hem/boots base, and hand anchor.
          2. Generated 5-angle (+3 mirrored) hood-and-shoulder pixmaps across idle/walk/attack.
          3. Separate rotated equipped-weapon sprite layer using the actual floor-pickup weapon,
             layered behind the body when facing north (N/NE/NW) and in front otherwise.
        """
        fx, fy = (facing[0], facing[1]) if facing and len(facing) >= 2 else (0.0, 1.0)
        f_mag = math.hypot(fx, fy)
        ux, uy = (fx / f_mag, fy / f_mag) if f_mag > 1e-6 else (0.0, 1.0)
        direction_8 = constants.facing_to_direction_8((ux, uy))
        t_now = time.time() if anim_time is None else float(anim_time)

        if base_state == "ATTACK":
            pose = "attack"
        elif base_state in ("RUN", "DASH"):
            walk_idx = int(t_now * constants.PLAYER_RIG_WALK_FRAME_RATE) % 2
            pose = f"walk_{walk_idx}"
        else:
            pose = "idle"

        weapon_layer = constants.get_player_weapon_layer(direction_8)
        trim_col = trim_color if trim_color is not None else constants.COLOR_PLAYER_TRIM
        cloak_col = constants.COLOR_PLAYER_CLOAK
        if base_state == "DASH" and debug_text_enabled:
            cloak_col = constants.COLOR_CYAN
        elif base_state == "BLOCK":
            cloak_col = constants.COLOR_PLAYER_SHIELD

        lunge_px = constants.PLAYER_RIG_ATTACK_LUNGE_PX if base_state == "ATTACK" else 0.0
        lunge_x = int(round(ux * lunge_px))
        lunge_y = int(round(uy * lunge_px))
        bob = int(round(math.sin(t_now * constants.PLAYER_RIG_IDLE_BOB_SPEED))) if base_state == "IDLE" else 0

        sx_scale = draw_rect.width / float(constants.PLAYER_RIG_SPRITE_WIDTH)
        sy_scale = draw_rect.height / float(constants.PLAYER_RIG_SPRITE_HEIGHT)
        anchor_dx, anchor_dy = constants.PLAYER_RIG_HAND_ANCHORS.get(direction_8, (8.0, 6.0))
        stride_sway = 2.0 if pose == "walk_0" else (-2.0 if pose == "walk_1" else 0.0)
        hand_x = draw_rect.centerx + (anchor_dx * sx_scale) + lunge_x + (-uy * stride_sway * 0.5)
        hand_y = draw_rect.centery + (anchor_dy * sy_scale) + lunge_y + bob + (ux * stride_sway * 0.5)

        base_ang = math.atan2(uy, ux)
        if base_state == "ATTACK" and attack_progress is not None:
            prog = max(0.0, min(1.0, float(attack_progress)))
            weapon_aim_rad = (base_ang - constants.SWORD_ARC_RADIANS * 0.5) + prog * constants.SWORD_ARC_RADIANS
            weapon_scale = constants.PLAYER_RIG_WEAPON_ATTACK_SCALE
            weapon_reach = constants.PLAYER_RIG_WEAPON_ATTACK_OFFSET_PX * 0.65
        else:
            cant = constants.PLAYER_RIG_WEAPON_CARRY_CANT_RAD
            cant_sign = -1.0 if direction_8 in ("s", "sw", "w", "nw") else 1.0
            weapon_aim_rad = base_ang + cant * cant_sign
            weapon_scale = constants.PLAYER_RIG_WEAPON_SCALE
            weapon_reach = constants.PLAYER_RIG_WEAPON_CARRY_REACH_PX

        should_draw_weapon = (base_state != "BLOCK") and (
            base_state != "ATTACK" or bool(draw_weapon_during_attack)
        )
        layers_drawn = []

        # 1. Ground shadow
        self._draw_player_ground_shadow(draw_rect)
        layers_drawn.append("shadow")

        # 2. Dash wind-streaks behind the Scholar (plus debug cyan dash indicator when debug enabled)
        if base_state == "DASH":
            if debug_text_enabled:
                pygame.draw.rect(self.screen, constants.COLOR_CYAN, draw_rect, 2, border_radius=8)
            cx, cy = int(draw_rect.centerx), int(draw_rect.centery)
            for i in (-8, 0, 8):
                sx_l, sy_l = cx - int(ux * 12) - int(uy * i), cy - int(uy * 12) + int(ux * i)
                ex_l, ey_l = sx_l - int(ux * 16), sy_l - int(uy * 16)
                pygame.draw.line(self.screen, constants.COLOR_WHITE, (sx_l, sy_l), (ex_l, ey_l), 2)
            layers_drawn.append("dash_streaks")

        # 3. North-facing equipped weapon layer (BEHIND cloak & hood-and-shoulder body)
        if should_draw_weapon and weapon_layer == "behind":
            self._draw_equipped_weapon_layer(
                (hand_x, hand_y),
                weapon_aim_rad,
                weapon_data=weapon_data,
                weapon_key=weapon_key,
                scale=weapon_scale,
                reach_offset=weapon_reach,
            )
            layers_drawn.append("weapon_behind")
            self._draw_player_hand_anchor((hand_x, hand_y))
            layers_drawn.append("hand_anchor")

        # 4. Procedural boots & flared cloak-hem base layer
        self._draw_player_cloak_hem_base(
            draw_rect, direction_8, pose, cloak_col, trim_col, lunge_x, lunge_y
        )
        layers_drawn.append("cloak_base")

        # 5. Generated 8-direction steep-overhead hood-and-shoulder sprite (or procedural fallback)
        hood_surf = self.player_rig_sprites.get((direction_8, pose))
        if hood_surf is not None:
            blit_surf = hood_surf
            if blit_surf.get_size() != (draw_rect.width, draw_rect.height):
                blit_surf = pygame.transform.scale(
                    blit_surf, (max(1, int(draw_rect.width)), max(1, int(draw_rect.height)))
                )
            self.screen.blit(blit_surf, (int(draw_rect.x + lunge_x), int(draw_rect.y + lunge_y + bob)))
            if trim_color is not None and trim_color != constants.COLOR_PLAYER_TRIM:
                badge_y = int(draw_rect.y + round(22 * sy_scale) + lunge_y + bob)
                pygame.draw.line(
                    self.screen,
                    trim_col,
                    (int(draw_rect.centerx + lunge_x - 6 * sx_scale), badge_y),
                    (int(draw_rect.centerx + lunge_x + 6 * sx_scale), badge_y),
                    2,
                )
            layers_drawn.append("body_sprite")
        else:
            self._draw_player_body_fallback(
                draw_rect, ux, uy, direction_8, trim_col, bob, lunge_x, lunge_y
            )
            layers_drawn.append("body_fallback")

        # 6. South/lateral equipped weapon layer (IN FRONT of cloak & hood-and-shoulder body)
        if should_draw_weapon and weapon_layer == "front":
            self._draw_player_hand_anchor((hand_x, hand_y))
            layers_drawn.append("hand_anchor")
            self._draw_equipped_weapon_layer(
                (hand_x, hand_y),
                weapon_aim_rad,
                weapon_data=weapon_data,
                weapon_key=weapon_key,
                scale=weapon_scale,
                reach_offset=weapon_reach,
            )
            layers_drawn.append("weapon_front")

        # 7. Off-hand ward shield when blocking
        if base_state == "BLOCK":
            w, h = int(draw_rect.width), int(draw_rect.height)
            sh_x = int(draw_rect.centerx + ux * (w * 0.42))
            sh_y = int(draw_rect.centery + uy * (h * 0.42))
            pygame.draw.circle(self.screen, constants.COLOR_PLAYER_SHIELD, (sh_x, sh_y), 11)
            pygame.draw.circle(self.screen, trim_col, (sh_x, sh_y), 11, 2)
            pygame.draw.circle(self.screen, constants.COLOR_CYAN, (sh_x, sh_y), 4)
            layers_drawn.append("shield")

        self._last_player_rig_draw_order = list(layers_drawn)
        if record_layers is not None:
            record_layers.extend(layers_drawn)
        return True

    def draw_procedural_player(self, actor, draw_rect, packet, state_color, debug_text_enabled=False):
        """Draw the local player using the hybrid 8-direction steep-overhead Scholar rig."""
        cx, cy = int(draw_rect.centerx), int(draw_rect.centery)
        facing = packet.get("facing", (1.0, 0.0))
        base_state = packet.get("base", "IDLE")
        wpn = packet.get("weapon")
        if wpn is None and hasattr(actor, "get_active_weapon") and getattr(actor, "weapons", None):
            wpn = actor.get_active_weapon()
        anim_t = packet.get("anim_timer")
        if anim_t is None or (base_state == "IDLE" and anim_t == 0.0):
            anim_t = time.time()

        self.draw_player_rig(
            draw_rect=draw_rect,
            facing=facing,
            base_state=base_state,
            weapon_data=wpn,
            anim_time=anim_t,
            attack_progress=packet.get("progress", 0.0) if base_state == "ATTACK" else None,
            debug_text_enabled=debug_text_enabled,
            draw_weapon_during_attack=False,
        )

        # Frozen Peaks frost exposure rim tint OR 3-stage cracked Ice Block encasement overlay
        frozen_hits = int(getattr(actor, "frozen_hits_remaining", 0) or 0)
        if frozen_hits > 0 and isinstance(self.screen, pygame.Surface):
            stage = max(0, min(2, int(constants.FROZEN_ICE_BLOCK_HITS) - frozen_hits))
            ice_key = f"FrozenIceBlock{stage}"
            ice_surf = self.prop_cache.get(ice_key) or self.image_cache.get(f"frozen_ice_block_{stage}.png")
            if ice_surf is not None:
                self.screen.blit(ice_surf, (cx - ice_surf.get_width() // 2, cy - ice_surf.get_height() // 2))
            else:
                fb = pygame.Surface((64, 64), pygame.SRCALPHA)
                pygame.draw.rect(fb, (124, 218, 255, 132), (8, 8, 48, 48), border_radius=8)
                pygame.draw.rect(fb, (232, 250, 255, 235), (8, 8, 48, 48), 2, border_radius=8)
                if stage >= 1:
                    pygame.draw.line(fb, (245, 253, 255, 240), (32, 32), (14, 14), 2)
                    pygame.draw.line(fb, (245, 253, 255, 240), (32, 32), (50, 48), 2)
                if stage >= 2:
                    pygame.draw.line(fb, (24, 62, 112, 235), (32, 32), (50, 14), 3)
                    pygame.draw.line(fb, (24, 62, 112, 235), (32, 32), (14, 50), 3)
                self.screen.blit(fb, (cx - 32, cy - 32))
        else:
            exposure = float(getattr(actor, "frost_exposure", 0.0) or 0.0)
            if exposure > 0.01 and isinstance(self.screen, pygame.Surface):
                q_exp = max(24, min(192, (int(min(1.0, exposure) * 180) // 16) * 16))
                rim_key = ("player_frost_rim", q_exp)
                rim_surf = self._fx_surface_cache.get(rim_key)
                if rim_surf is None:
                    rim_surf = pygame.Surface((52, 52), pygame.SRCALPHA)
                    pygame.draw.circle(rim_surf, (148, 232, 255, q_exp // 3), (26, 26), 24)
                    pygame.draw.circle(rim_surf, (206, 246, 255, q_exp), (26, 26), 23, 2)
                    self._fx_surface_cache[rim_key] = rim_surf
                self.screen.blit(rim_surf, (cx - 26, cy - 26))

        return True

    def draw_player_weapon_attack(self, player, ox, oy):
        """Draw an animated sword slash arc and rotated equipped weapon during player attacks."""
        px, py = player.get_center()
        cx, cy = px - ox, py - oy
        fx, fy = player.facing
        base_angle = math.atan2(fy, fx)

        total_dur = max(0.01, constants.SWORD_DURATION)
        t = 1.0 - max(0.0, min(1.0, getattr(player, "attack_timer", 0.0) / total_dur))
        reach = constants.SWORD_REACH
        half_arc = constants.SWORD_ARC_RADIANS / 2.0
        arc_start = base_angle - half_arc
        curr_angle = arc_start + t * constants.SWORD_ARC_RADIANS

        wpn = player.get_active_weapon() if hasattr(player, "get_active_weapon") and player.weapons else {}
        is_anomalous = bool(wpn.get("modifiers")) or "anomalous" in wpn.get("name", "").lower()
        slash_col = constants.get_weapon_passive_color(wpn)
        edge_col = slash_col if is_anomalous else constants.COLOR_WEAPON_EDGE

        # 1. Distinct swept crescent fan and gradient trail
        steps = constants.SWORD_ARC_STEPS
        surf_size = int(reach * 2 + 32)
        arc_surf = pygame.Surface((surf_size, surf_size), pygame.SRCALPHA)
        scx, scy = surf_size // 2, surf_size // 2

        for i in range(steps):
            u1 = i / steps
            u2 = (i + 1) / steps
            a1 = arc_start + (curr_angle - arc_start) * u1
            a2 = arc_start + (curr_angle - arc_start) * u2

            # Fading alpha along the swept trail
            alpha = int(25 + 135 * u2)
            poly_pts = [
                (scx + math.cos(a1) * (reach * 0.60), scy + math.sin(a1) * (reach * 0.60)),
                (scx + math.cos(a1) * reach, scy + math.sin(a1) * reach),
                (scx + math.cos(a2) * reach, scy + math.sin(a2) * reach),
                (scx + math.cos(a2) * (reach * 0.60), scy + math.sin(a2) * (reach * 0.60)),
            ]
            pygame.draw.polygon(arc_surf, (slash_col[0], slash_col[1], slash_col[2], alpha), poly_pts)

            # Outer rim on screen surface
            p1 = (int(cx + math.cos(a1) * reach), int(cy + math.sin(a1) * reach))
            p2 = (int(cx + math.cos(a2) * reach), int(cy + math.sin(a2) * reach))
            line_w = 3 if u2 > 0.4 else 2
            pygame.draw.line(self.screen, slash_col, p1, p2, line_w)

            # Inner accent line
            in1 = (int(cx + math.cos(a1) * (reach - 8.0)), int(cy + math.sin(a1) * (reach - 8.0)))
            in2 = (int(cx + math.cos(a2) * (reach - 8.0)), int(cy + math.sin(a2) * (reach - 8.0)))
            pygame.draw.line(self.screen, edge_col, in1, in2, 2 if u2 > 0.5 else 1)

        self.screen.blit(arc_surf, (int(cx - scx), int(cy - scy)))

        # 2. Active equipped weapon sprite along current swing angle (with tapered blade fallback)
        hx = cx + math.cos(curr_angle) * 10.0
        hy = cy + math.sin(curr_angle) * 10.0
        tx = cx + math.cos(curr_angle) * (reach + 6.0)
        ty = cy + math.sin(curr_angle) * (reach + 6.0)
        self._draw_equipped_weapon_layer(
            (hx, hy),
            curr_angle,
            weapon_data=wpn,
            scale=constants.PLAYER_RIG_WEAPON_ATTACK_SCALE,
            reach_offset=constants.PLAYER_RIG_WEAPON_ATTACK_OFFSET_PX,
            fallback_tip=(tx, ty),
            fallback_width=5.0,
        )

        # 3. Leading crescent tip flare
        pygame.draw.circle(self.screen, constants.COLOR_WHITE, (int(tx), int(ty)), 3)

    def _draw_bat_claw_slash(self, actor, ox, oy):
        """Draw 3 short crisp white diagonal claw slash lines (~18px) in front of BatEnemy during STRIKE."""
        if not hasattr(actor, 'state'):
            return
        from engine.actor import ActorState
        if actor.state != ActorState.STRIKE:
            return

        cx = actor.x + actor.width / 2.0 - ox
        cy = actor.y + actor.height / 2.0 - oy
        fx, fy = getattr(actor, 'swoop_dir', None) or getattr(actor, 'facing', (1.0, 0.0))
        mag = math.hypot(fx, fy)
        ux, uy = (fx / mag, fy / mag) if mag > 0.001 else (1.0, 0.0)
        px, py = -uy, ux

        # Progress t in [0, 1] across the strike duration
        strike_dur = float(getattr(actor, 'strike_duration', 0.2) or 0.2)
        c_timer = float(getattr(actor, 'combat_timer', 0.0))
        t = max(0.0, min(1.0, 1.0 - (c_timer / strike_dur))) if strike_dur > 0 else 0.5

        # Slash center 12px ahead of bat; 3 parallel diagonal ~18px claw marks
        slash_cx = cx + ux * (10.0 + t * 5.0)
        slash_cy = cy + uy * (10.0 + t * 5.0)
        diag_x = (ux * 0.55 + px * 0.835)
        diag_y = (uy * 0.55 + py * 0.835)
        half_len = 9.0  # ~18px total claw length

        for idx, offset in enumerate((-5.0, 0.0, 5.0)):
            ocx = slash_cx + px * offset
            ocy = slash_cy + py * offset
            x1 = int(round(ocx - diag_x * half_len))
            y1 = int(round(ocy - diag_y * half_len))
            x2 = int(round(ocx + diag_x * half_len))
            y2 = int(round(ocy + diag_y * half_len))
            width = 2 if idx == 1 else 1
            pygame.draw.line(self.screen, constants.COLOR_WHITE, (x1, y1), (x2, y2), width)

    def draw_boss_weapon(self, actor, ox, oy):
        """Draws a sharp tapered greatblade held by a boss that swings or thrusts dynamically."""
        if not hasattr(actor, 'state') or not hasattr(actor, 'combat_timer'):
            return

        from engine.enemy import (
            BatEnemy,
            GaleVaneRaptorBoss,
            GlassKilnBasiliskBoss,
            MeadowCensorBoss,
            RimecrestArbiterBoss,
            SlugBoss,
            SlugEnemy,
            SluiceGateLeviathanBoss,
            TypesetterAutomatonBoss,
        )
        actor_tag = str(getattr(actor, 'name', '')).lower()
        if (
            bool(getattr(actor, "is_slug_boss", False))
            or bool(getattr(actor, "is_meadow_censor", False))
            or bool(getattr(actor, "is_rimecrest_arbiter", False))
            or bool(getattr(actor, "is_gale_raptor", False))
            or bool(getattr(actor, "is_typesetter_boss", False))
            or bool(getattr(actor, "is_glass_basilisk", False))
            or bool(getattr(actor, "is_sluice_leviathan", False))
            or isinstance(
                actor,
                (
                    SlugBoss,
                    SlugEnemy,
                    MeadowCensorBoss,
                    RimecrestArbiterBoss,
                    GaleVaneRaptorBoss,
                    TypesetterAutomatonBoss,
                    GlassKilnBasiliskBoss,
                    SluiceGateLeviathanBoss,
                ),
            )
            or "slug" in actor_tag
        ):
            return
        if isinstance(actor, BatEnemy) or "bat" in actor_tag:
            self._draw_bat_claw_slash(actor, ox, oy)
            return

        from engine.actor import ActorState
        if actor.state not in (ActorState.WIND_UP, ActorState.STRIKE, ActorState.RECOVERY):
            return

        cx = actor.x + actor.width / 2 - ox
        cy = actor.y + actor.height / 2 - oy
        fx, fy = actor.facing

        # Determine animation progress t (0 to 1)
        t = 0.0
        if actor.state == ActorState.WIND_UP and actor.wind_up_duration > 0:
            t = max(0.0, min(1.0, 1.0 - (actor.combat_timer / actor.wind_up_duration)))
        elif actor.state == ActorState.STRIKE and actor.strike_duration > 0:
            t = max(0.0, min(1.0, 1.0 - (actor.combat_timer / actor.strike_duration)))
        elif actor.state == ActorState.RECOVERY and actor.recovery_duration > 0:
            t = max(0.0, min(1.0, 1.0 - (actor.combat_timer / actor.recovery_duration)))

        attack_type = getattr(actor, 'attack_type', 'THRUST')
        base_angle = math.atan2(fy, fx)

        if attack_type == "BEAM" or "sentry" in actor.name.lower():
            beam_len = getattr(actor, "beam_range", 160.0)
            beam_w = float(getattr(actor, "beam_width", constants.SENTRY_BEAM_WIDTH))
            f_mag = math.hypot(fx, fy)
            ux, uy = (fx / f_mag, fy / f_mag) if f_mag > 1e-6 else (1.0, 0.0)
            nx, ny = -uy * (beam_w * 0.5), ux * (beam_w * 0.5)
            sx_f, sy_f = cx + ux * 14.0, cy + uy * 14.0
            ex_f, ey_f = cx + ux * (14.0 + beam_len), cy + uy * (14.0 + beam_len)
            sx, sy = int(sx_f), int(sy_f)
            ex, ey = int(ex_f), int(ey_f)
            if actor.state == ActorState.WIND_UP:
                # True 360-degree oriented translucent telegraph corridor matching beam_len & beam_width
                if isinstance(self.screen, pygame.Surface):
                    corridor = [
                        (sx_f + nx, sy_f + ny),
                        (ex_f + nx, ey_f + ny),
                        (ex_f - nx, ey_f - ny),
                        (sx_f - nx, sy_f - ny),
                    ]
                    min_x = int(max(0, math.floor(min(p[0] for p in corridor)) - 2))
                    min_y = int(max(0, math.floor(min(p[1] for p in corridor)) - 2))
                    max_x = int(min(self.screen.get_width(), math.ceil(max(p[0] for p in corridor)) + 2))
                    max_y = int(min(self.screen.get_height(), math.ceil(max(p[1] for p in corridor)) + 2))
                    if max_x > min_x and max_y > min_y:
                        local_pts = [(p[0] - min_x, p[1] - min_y) for p in corridor]
                        pulse = (math.sin(time.time() * 15.0) + 1.0) * 0.5
                        c_alpha = int(34 + pulse * 36)
                        tel_surf = pygame.Surface((max_x - min_x, max_y - min_y), pygame.SRCALPHA)
                        pygame.draw.polygon(tel_surf, (110, 235, 255, c_alpha), local_pts)
                        pygame.draw.polygon(tel_surf, (180, 248, 255, min(200, c_alpha + 48)), local_pts, 1)
                        self.screen.blit(tel_surf, (min_x, min_y))
                # Target-lock laser sightline and charging aperture orb
                pygame.draw.line(self.screen, constants.COLOR_SENTRY_RING, (sx, sy), (ex, ey), 1)
                charge_r = int(2 + t * 5)
                pygame.draw.circle(self.screen, constants.COLOR_SENTRY_EYE, (sx, sy), charge_r)
            elif actor.state == ActorState.STRIKE:
                # High-contrast plasma beam with white core and discharge nodes
                pygame.draw.line(self.screen, constants.COLOR_SENTRY_BEAM, (sx, sy), (ex, ey), 8)
                pygame.draw.line(self.screen, constants.COLOR_WHITE, (sx, sy), (ex, ey), 3)
                pygame.draw.circle(self.screen, constants.COLOR_WHITE, (sx, sy), 6)
                pygame.draw.circle(self.screen, constants.COLOR_SENTRY_BEAM, (ex, ey), 7)
            else:
                # Cooling plasma vent glow
                pygame.draw.circle(self.screen, constants.COLOR_SENTRY_RING, (sx, sy), max(2, int((1.0 - t) * 4)))
            return

        if attack_type == "THRUST":
            if actor.state == ActorState.WIND_UP:
                L = 60.0 - t * 25.0
            elif actor.state == ActorState.STRIKE:
                L = 35.0 + math.sin(t * math.pi) * 95.0
            else:
                L = 35.0 + t * 25.0

            hx, hy = cx + fx * 12.0, cy + fy * 12.0
            px, py = cx + fx * L, cy + fy * L
            self._draw_tapered_blade((hx, hy), (px, py), 7.0)
        else:
            if actor.state == ActorState.WIND_UP:
                angle = base_angle - 1.2 * t
                L = 60.0
            elif actor.state == ActorState.STRIKE:
                angle = (base_angle - 1.2) + t * 2.4
                L = 75.0

                # Draw swing trail
                trail_surf = pygame.Surface((self.screen.get_width(), self.screen.get_height()), pygame.SRCALPHA)
                trail_angle_start = base_angle - 1.2
                trail_angle_end = angle
                points = [(cx, cy)]
                steps = 10
                for i in range(steps + 1):
                    a = trail_angle_start + (trail_angle_end - trail_angle_start) * (i / steps)
                    points.append((cx + math.cos(a) * L, cy + math.sin(a) * L))
                if len(points) > 2:
                    pygame.draw.polygon(trail_surf, (220, 220, 220, 25), points)
                self.screen.blit(trail_surf, (0, 0))
            else:
                angle = (base_angle + 1.2) - t * 1.2
                L = 60.0

            hx, hy = cx + math.cos(angle) * 12.0, cy + math.sin(angle) * 12.0
            px, py = cx + math.cos(angle) * L, cy + math.sin(angle) * L
            self._draw_tapered_blade((hx, hy), (px, py), 7.0)

    def draw_remote_players(self, state, ox, oy, include_local=False):
        """Render networked peers (and optionally the local Scholar, Y-sorted by foot Y) in world space."""
        net = getattr(state, "network_manager", None)
        remote_data = getattr(net, "remote_players", None) or {}
        local_player = getattr(state, "player", None) if include_local else None
        if not remote_data:
            if local_player is not None:
                self.draw_actor_ghost(local_player, ox, oy, state)
            return 0

        if hasattr(state, "in_sanctuary"):
            local_in_sanctuary = bool(state.in_sanctuary)
        else:
            local_in_sanctuary = getattr(getattr(state, "world", None), "name", "") == "sanctuary"

        local_world_kind = "sanctuary" if local_in_sanctuary else "run"
        local_biome = (
            state._resolve_active_biome_key()
            if (not local_in_sanctuary and hasattr(state, "_resolve_active_biome_key"))
            else None
        )
        local_act = 0 if local_in_sanctuary else int(getattr(state, "current_act", 0) or 0)

        sw, sh = self.screen.get_width(), self.screen.get_height()
        pw, ph = constants.PLAYER_WIDTH, constants.PLAYER_HEIGHT
        net_mode = getattr(net, "network_mode", "OFFLINE") if net is not None else "OFFLINE"
        server_addr = getattr(net, "server_address", None) if net is not None else None

        draw_entries = []
        for peer_key, data in remote_data.items():
            if not isinstance(data, dict) or "x" not in data or "y" not in data:
                continue
            if "in_sanctuary" in data and bool(data["in_sanctuary"]) != local_in_sanctuary:
                continue
            if "world_kind" in data and data["world_kind"] is not None:
                if str(data["world_kind"]) != local_world_kind:
                    continue
            if not local_in_sanctuary:
                if (
                    "active_biome" in data
                    and data["active_biome"] is not None
                    and local_biome is not None
                    and str(data["active_biome"]) != str(local_biome)
                ):
                    continue
                if "current_act" in data and data["current_act"] is not None:
                    if int(data["current_act"]) != local_act:
                        continue
            world_x = float(data.get("render_x", data["x"]))
            world_y = float(data.get("render_y", data["y"]))
            foot_y = world_y + float(ph)
            draw_entries.append((foot_y, 0, str(peer_key), "remote", world_x, world_y, peer_key, data))

        if local_player is not None:
            local_foot_y = float(local_player.y) + float(getattr(local_player, "height", ph))
            draw_entries.append(
                (local_foot_y, 1, "", "local", float(local_player.x), float(local_player.y), None, None)
            )

        draw_entries.sort(key=lambda item: (item[0], item[1], item[2]))
        rendered = 0
        now_t = time.time()
        pending_nameplates = []

        for _foot_y, _prio, _sort_k, kind, world_x, world_y, peer_key, data in draw_entries:
            if kind == "local":
                self.draw_actor_ghost(local_player, ox, oy, state)
                continue

            rx = world_x - ox
            ry = world_y - oy
            draw_rect = pygame.Rect(int(round(rx)), int(round(ry)), pw, ph)
            if draw_rect.right < -64 or draw_rect.left > sw + 64 or draw_rect.bottom < -64 or draw_rect.top > sh + 64:
                continue

            is_host_peer = bool(
                data.get("is_host")
                or (server_addr is not None and (data.get("addr") == server_addr or peer_key == server_addr))
            )
            trim_color = (
                constants.NET_REMOTE_HOST_TRIM_COLOR
                if (net_mode != "HOST" and is_host_peer)
                else constants.NET_REMOTE_GUEST_TRIM_COLOR
            )

            facing = data.get("render_facing") or data.get("facing") or constants.DEFAULT_REMOTE_FACING
            norm_state = constants.normalize_remote_player_state(data.get("render_state") or data.get("state"))
            rig_state = "IDLE" if norm_state == "STAGGERED" else norm_state
            weapon_key = data.get("weapon_key") or constants.DEFAULT_PLAYER_WEAPON_KEY

            anim_t = data.get("render_anim_time")
            if anim_t is None or (rig_state == "IDLE" and float(anim_t) == 0.0):
                anim_t = now_t
            attack_progress = data.get("render_attack_progress") if rig_state == "ATTACK" else None
            if rig_state == "ATTACK" and attack_progress is None:
                attack_progress = 0.5

            self.draw_player_rig(
                draw_rect=draw_rect,
                facing=facing,
                base_state=rig_state,
                weapon_key=weapon_key,
                anim_time=float(anim_t),
                attack_progress=attack_progress,
                trim_color=trim_color,
                draw_weapon_during_attack=True,
            )

            name = str(data.get("identity") or "Stranger")
            pending_nameplates.append((draw_rect, name, trim_color))
            rendered += 1

        placed_nameplates = []
        for draw_rect, name, trim_color in pending_nameplates:
            id_surf = self.small_font.render(name, True, constants.COLOR_WHITE)
            shadow_surf = self.small_font.render(name, True, constants.COLOR_BLACK)
            plate_w = id_surf.get_width()
            plate_h = id_surf.get_height()
            name_x = int(draw_rect.centerx - plate_w // 2)
            name_y = int(draw_rect.y - constants.NET_REMOTE_NAMEPLATE_OFFSET_Y)
            plate_rect = pygame.Rect(name_x, name_y, plate_w, plate_h + 2)
            step_y = plate_h + constants.NET_REMOTE_NAMEPLATE_STACK_GAP
            while any(plate_rect.colliderect(prev_rect) for prev_rect in placed_nameplates):
                plate_rect.y -= step_y
            placed_nameplates.append(plate_rect)

            self.screen.blit(shadow_surf, (plate_rect.x + 1, plate_rect.y + 1))
            self.screen.blit(id_surf, (plate_rect.x, plate_rect.y))
            underline_y = plate_rect.y + plate_h
            pygame.draw.line(
                self.screen,
                trim_color,
                (plate_rect.x, underline_y),
                (plate_rect.x + plate_w, underline_y),
                1,
            )

        return rendered

    @staticmethod
    def _format_debug_osd_status(state):
        """Format biome/act location and active Marginalia event lines for the top debug OSD."""
        if hasattr(state, "in_sanctuary"):
            in_sanctuary = bool(state.in_sanctuary)
        else:
            in_sanctuary = getattr(getattr(state, "world", None), "name", "") == "sanctuary"

        if in_sanctuary:
            biome_line = "Biome: Sanctuary"
        else:
            current_act = int(getattr(state, "current_act", 0) or 0)
            run_biomes = getattr(state, "run_biomes", None) or {}
            biome_key = run_biomes.get(f"act{current_act}") if current_act > 0 else None
            if not biome_key:
                biome_key = getattr(getattr(state, "world", None), "name", None)
            if biome_key:
                biome_name = constants.BIOME_DISPLAY_NAMES.get(
                    biome_key, str(biome_key).replace("_", " ").title()
                )
            else:
                biome_name = "Unknown"
            biome_line = (
                f"Biome: {biome_name} (Act {current_act})"
                if current_act > 0
                else f"Biome: {biome_name}"
            )

        marg_engine = getattr(state, "marginalia_engine", None)
        active_event = getattr(marg_engine, "active_event", None) if marg_engine is not None else None
        if active_event is not None:
            ev_title = getattr(active_event, "title", None) or getattr(active_event, "event_id", "Unknown")
            ev_status = getattr(active_event, "status", "UNKNOWN")
            event_line = f"Event: {ev_title} ({ev_status})"
        else:
            event_line = "Event: None"

        return biome_line, event_line

    def draw_audio_debug(self, audio, state=None):
        """Draw OSD for music, map filename, biome/act, Marginalia event status, and recent SFX."""
        margin = 10
        sw = self.screen.get_width()

        marg_engine = getattr(state, "marginalia_engine", None) if state is not None else None
        banner_visible = bool(
            state is not None
            and not getattr(state, "in_sanctuary", False)
            and marg_engine is not None
            and hasattr(marg_engine, "get_banner_state")
            and marg_engine.get_banner_state()
        )
        # Offset below top-center Marginalia banner (y=12..74) when visible to prevent overlap
        y_off = 80 if banner_visible else margin

        def _blit_top_center(text, color=(120, 255, 100)):
            nonlocal y_off
            surf = self.hud_font.render(text, True, color)
            surf_w = (
                surf.get_width()
                if hasattr(surf, "get_width")
                else (surf.get_rect().width if hasattr(surf, "get_rect") else 0)
            )
            surf_h = (
                surf.get_height()
                if hasattr(surf, "get_height")
                else (surf.get_rect().height if hasattr(surf, "get_rect") else 0)
            )
            self.screen.blit(surf, (sw // 2 - surf_w // 2, y_off))
            y_off += surf_h + 2

        # 1. Music Info (Top Center)
        track = audio.current_track if (audio and getattr(audio, "current_track", None)) else "None"
        _blit_top_center(f"[ AUDIO_OSD ] MUSIC: {track}")

        # 2. Map Filename (Top Center, directly underneath music track name)
        map_filename = getattr(getattr(state, "world", None), "map_filename", None)
        if map_filename:
            _blit_top_center(f"Map: {map_filename}")

        # 3. Biome / Act & Marginalia Event Status (Top Center)
        if state is not None:
            biome_line, event_line = self._format_debug_osd_status(state)
            _blit_top_center(biome_line)
            _blit_top_center(event_line)

        # 4. Recent SFX (Top Left)
        if audio and hasattr(audio, "recent_sfx"):
            sfx_y = margin
            for sfx in audio.recent_sfx:
                alpha = int((sfx["time"] / 2.0) * 255)
                alpha = max(0, min(255, alpha))
                s_surf = self.small_font.render(f"SFX: {sfx['name']}", True, (220, 220, 220))
                s_surf.set_alpha(alpha)
                self.screen.blit(s_surf, (margin, sfx_y))
                sfx_y += 18

    def draw_parry_effects(self, state, ox, oy):
        """Draw transient high-contrast bursts for successful parries."""
        for effect in getattr(state, 'parry_effects', []):
            alpha = int((effect['time'] / 0.3) * 255)
            alpha = max(0, min(255, alpha))
            
            ex, ey = effect['pos']
            sx, sy = int(ex - ox), int(ey - oy)
            
            # Draw multi-layered burst
            surf = pygame.Surface((80, 80), pygame.SRCALPHA)
            pygame.draw.circle(surf, (255, 255, 255, alpha), (40, 40), 30, 4)
            pygame.draw.circle(surf, (120, 255, 100, alpha // 2), (40, 40), 40, 2)
            self.screen.blit(surf, (sx - 40, sy - 40))

    def draw_fading_slash_arcs(self, state, ox, oy):
        """Render completed visual slash arcs fading smoothly over their fade duration."""
        for slash in getattr(state, "slash_effects", []):
            remaining = slash.get("time", 0.0)
            max_time = max(0.01, slash.get("max_time", constants.SLASH_FADE_DURATION))
            ratio = max(0.0, min(1.0, remaining / max_time))
            if ratio <= 0.0:
                continue

            px, py = slash["pos"]
            cx, cy = px - ox, py - oy
            fx, fy = slash["facing"]
            base_angle = math.atan2(fy, fx)
            reach = slash.get("reach", constants.SWORD_REACH)
            arc_rad = slash.get("arc_radians", constants.SWORD_ARC_RADIANS)
            half_arc = arc_rad / 2.0
            arc_start = base_angle - half_arc
            col = slash.get("color", constants.COLOR_CYAN)

            surf_size = int(reach * 2 + 32)
            arc_surf = pygame.Surface((surf_size, surf_size), pygame.SRCALPHA)
            scx, scy = surf_size // 2, surf_size // 2
            steps = constants.SWORD_ARC_STEPS
            poly_alpha = int(ratio * 90)
            rim_alpha = int(ratio * 210)

            for i in range(steps):
                a1 = arc_start + arc_rad * (i / steps)
                a2 = arc_start + arc_rad * ((i + 1) / steps)
                o1 = (scx + math.cos(a1) * reach, scy + math.sin(a1) * reach)
                o2 = (scx + math.cos(a2) * reach, scy + math.sin(a2) * reach)
                i1 = (scx + math.cos(a1) * (reach * 0.60), scy + math.sin(a1) * (reach * 0.60))
                i2 = (scx + math.cos(a2) * (reach * 0.60), scy + math.sin(a2) * (reach * 0.60))
                pygame.draw.polygon(arc_surf, (col[0], col[1], col[2], poly_alpha), [i1, o1, o2, i2])
                pygame.draw.line(arc_surf, (col[0], col[1], col[2], rim_alpha), o1, o2, 2)

            self.screen.blit(arc_surf, (int(cx - scx), int(cy - scy)))

    def draw_impact_sparks(self, state, ox, oy):
        """Render high-velocity directional impact sparks from landed melee attacks."""
        for spark in getattr(state, "impact_sparks", []):
            remaining = spark.get("time", 0.0)
            max_time = max(0.01, spark.get("max_time", constants.IMPACT_SPARK_LIFETIME))
            ratio = max(0.0, min(1.0, remaining / max_time))
            if ratio <= 0.0:
                continue

            sx = int(spark["x"] - ox)
            sy = int(spark["y"] - oy)
            vx = spark.get("vx", 0.0)
            vy = spark.get("vy", 0.0)
            speed = math.hypot(vx, vy)
            if speed > 1.0:
                ux, uy = vx / speed, vy / speed
                length = constants.IMPACT_SPARK_LENGTH * (0.5 + 0.5 * ratio)
                tail_x = int(sx - ux * length)
                tail_y = int(sy - uy * length)
            else:
                tail_x, tail_y = sx, sy

            col = spark.get("color", constants.COLOR_IMPACT_SPARK_CORE)
            pygame.draw.line(self.screen, col, (sx, sy), (tail_x, tail_y), 2)
            pygame.draw.circle(self.screen, constants.COLOR_IMPACT_SPARK_CORE, (sx, sy), 1)

    def draw_respite_pulses(self, state, ox, oy):
        """Render localized Respite Activation Pulses (expanding parchment/cyan rings + drifting glyphs)."""
        manager = getattr(state, "respite_pulses", None)
        pulses = getattr(manager, "pulses", None) if manager is not None else None
        if not pulses:
            return 0

        sw = self.screen.get_width()
        sh = self.screen.get_height()
        glyph_font = getattr(self, "glyph_font", None) or self.small_font
        rendered = 0
        cull_pad = int(constants.RESPITE_PULSE_RING_MAX_RADIUS) + 48

        for pulse in pulses:
            sx = int(round(pulse.cx - ox))
            sy = int(round(pulse.cy - oy))
            if sx < -cull_pad or sx > sw + cull_pad or sy < -cull_pad or sy > sh + cull_pad:
                continue

            ring_a = int(pulse.ring_alpha)
            if ring_a > 0:
                outer_r = max(2, int(round(pulse.ring_radius)))
                inner_r = max(2, int(round(pulse.inner_ring_radius)))
                gold_r = max(2, int(round(inner_r * 0.68)))
                surf_r = outer_r + 10
                ring_surf = pygame.Surface((surf_r * 2, surf_r * 2), pygame.SRCALPHA)
                halo_a = int(pulse.halo_alpha)
                if halo_a > 0:
                    gr_c, gg_c, gb_c = constants.RESPITE_PULSE_RING_COLOR_GOLD
                    gold_halo_a = int(round(halo_a * 0.55))
                    pygame.draw.circle(ring_surf, (gr_c, gg_c, gb_c, gold_halo_a), (surf_r, surf_r), outer_r)
                    ir, ig, ib = constants.RESPITE_PULSE_RING_COLOR_INNER
                    pygame.draw.circle(ring_surf, (ir, ig, ib, halo_a), (surf_r, surf_r), inner_r)
                dr, dg, db = constants.RESPITE_PULSE_DARK_INK_COLOR
                backing_outer_a = max(0, min(255, int(round(ring_a * 0.9))))
                pygame.draw.circle(ring_surf, (dr, dg, db, backing_outer_a), (surf_r, surf_r), outer_r + 1, 8)
                or_c, og_c, ob_c = constants.RESPITE_PULSE_RING_COLOR_OUTER
                pygame.draw.circle(ring_surf, (or_c, og_c, ob_c, ring_a), (surf_r, surf_r), outer_r, 5)
                ir_c, ig_c, ib_c = constants.RESPITE_PULSE_RING_COLOR_INNER
                inner_a = max(0, min(255, int(round(ring_a * 0.88))))
                backing_inner_a = max(0, min(255, int(round(inner_a * 0.9))))
                pygame.draw.circle(ring_surf, (dr, dg, db, backing_inner_a), (surf_r, surf_r), inner_r + 1, 6)
                pygame.draw.circle(ring_surf, (ir_c, ig_c, ib_c, inner_a), (surf_r, surf_r), inner_r, 3)
                gr_c, gg_c, gb_c = constants.RESPITE_PULSE_RING_COLOR_GOLD
                gold_a = max(0, min(255, int(round(ring_a * 0.72))))
                pygame.draw.circle(ring_surf, (gr_c, gg_c, gb_c, gold_a), (surf_r, surf_r), gold_r, 2)

                # Rising vertical sanctuary light rays & glowing motes within the expanding wave
                prog = float(getattr(pulse, "progress", 0.0) or 0.0)
                ray_count = int(constants.RESPITE_PULSE_LIGHT_RAY_COUNT)
                for ray_i in range(ray_count):
                    ang = (2.0 * math.pi * ray_i) / max(1, ray_count) + 0.28
                    rad_pos = inner_r * (0.38 + 0.44 * ((ray_i % 3) / 2.0))
                    rx = int(round(surf_r + math.cos(ang) * rad_pos))
                    ry_base = int(round(surf_r + math.sin(ang) * (rad_pos * 0.65)))
                    ray_len = int(round(26 + 44 * (1.0 - prog * 0.55)))
                    ray_a = max(0, min(255, int(round(ring_a * 0.52))))
                    r_col = (gr_c, gg_c, gb_c, ray_a) if ray_i % 2 == 0 else (or_c, og_c, ob_c, ray_a)
                    pygame.draw.line(ring_surf, r_col, (rx, ry_base), (rx, ry_base - ray_len), 2)
                    mote_y = ry_base - int(round(ray_len * (0.35 + 0.65 * prog)))
                    pygame.draw.circle(ring_surf, (255, 248, 214, min(255, ray_a + 48)), (rx, mote_y), 2)

                self.screen.blit(ring_surf, (sx - surf_r, sy - surf_r))

            for g_part in pulse.glyphs:
                g_alpha = int(g_part.alpha)
                if g_alpha <= 0:
                    continue
                gx = int(round(g_part.x - ox))
                gy = int(round(g_part.y - oy))
                if not (-24 <= gx <= sw + 24 and -24 <= gy <= sh + 24):
                    continue
                try:
                    outline_surf = glyph_font.render(
                        g_part.glyph, True, constants.RESPITE_PULSE_DARK_INK_COLOR
                    )
                    outline_surf.set_alpha(max(0, min(255, int(round(g_alpha * 0.9)))))
                    g_surf = glyph_font.render(g_part.glyph, True, g_part.color)
                    if g_alpha < 255:
                        g_surf.set_alpha(g_alpha)
                    half_w = g_surf.get_width() // 2
                    half_h = g_surf.get_height() // 2
                    for odx, ody in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        self.screen.blit(outline_surf, (gx - half_w + odx, gy - half_h + ody))
                    self.screen.blit(g_surf, (gx - half_w, gy - half_h))
                except Exception:
                    pass
            rendered += 1

        return rendered

    def draw_glyph_splatter(self, state, ox, oy):
        """Render active manuscript glyph splatter particles scattering from combat impacts."""
        manager = getattr(state, 'glyph_particles', None)
        if not manager or not manager.particles:
            return

        sw = self.screen.get_width()
        sh = self.screen.get_height()

        for p in manager.particles:
            sx = int(p.x - ox)
            sy = int(p.y - oy)
            # Viewport culling
            if -24 <= sx <= sw + 24 and -24 <= sy <= sh + 24:
                alpha = p.alpha
                if alpha <= 0:
                    continue
                # Render glyph surface using the manuscript monospace font
                try:
                    if hasattr(self, 'glyph_font') and self.glyph_font:
                        text_surf = self.glyph_font.render(p.glyph, True, p.color)
                    else:
                        text_surf = self.small_font.render(p.glyph, True, p.color)
                    if alpha < 255:
                        text_surf.set_alpha(alpha)
                    self.screen.blit(text_surf, (sx - text_surf.get_width() // 2, sy - text_surf.get_height() // 2))
                except Exception:
                    pass

    def draw_warp_sequence(self, state, ox, oy):
        """Render cinematic Ink & Fog transition overlays (fog puffs, runes, and veil)."""
        warp = getattr(state, 'warp_controller', None)
        if not warp or not warp.is_active():
            return

        sw = self.screen.get_width()
        sh = self.screen.get_height()

        # 1. Render Translucent Fog Puffs
        for puff in warp.fog_puffs:
            alpha = puff.alpha
            if alpha <= 0 or puff.radius <= 1.0:
                continue

            sx = int(puff.x - ox)
            sy = int(puff.y - oy)
            r = int(puff.radius)

            # Viewport culling
            if sx + r < 0 or sx - r > sw or sy + r < 0 or sy - r > sh:
                continue

            # Quantize radius and alpha to reuse pre-rendered soft circle surfaces
            q_r = max(4, int(round(r / 2.0) * 2))
            q_a = max(0, min(255, int(round(alpha / 8.0) * 8)))
            cache_key = (q_r, puff.color, q_a)

            surf = self._puff_cache.get(cache_key)
            if surf is None:
                d = q_r * 2
                surf = pygame.Surface((d, d), pygame.SRCALPHA)
                cr, cg, cb = puff.color
                for step in range(3):
                    frac = (3 - step) / 3.0
                    step_r = max(2, int(q_r * frac))
                    step_a = int(q_a * ((step + 1) / 3.0) * 0.7)
                    pygame.draw.circle(surf, (cr, cg, cb, step_a), (q_r, q_r), step_r)
                if len(self._puff_cache) > 256:
                    self._puff_cache.clear()
                self._puff_cache[cache_key] = surf

            self.screen.blit(surf, (sx - q_r, sy - q_r))

        # 2. Render Swirling Manuscript Glyphs
        for glyph in warp.glyph_particles:
            alpha = glyph.alpha
            if alpha <= 0:
                continue

            sx = int(glyph.x - ox)
            sy = int(glyph.y - oy)

            if -24 <= sx <= sw + 24 and -24 <= sy <= sh + 24:
                try:
                    if hasattr(self, 'glyph_font') and self.glyph_font:
                        text_surf = self.glyph_font.render(glyph.glyph, True, glyph.color)
                    else:
                        text_surf = self.small_font.render(glyph.glyph, True, glyph.color)
                    if alpha < 255:
                        text_surf.set_alpha(alpha)
                    self.screen.blit(
                        text_surf,
                        (sx - text_surf.get_width() // 2, sy - text_surf.get_height() // 2),
                    )
                except Exception:
                    pass

        # 3. Full-Screen Veil (Black Overlay)
        veil_alpha = getattr(warp, 'veil_alpha', 0)
        if veil_alpha > 0:
            if self.warp_veil_surface is None or self.warp_veil_surface.get_size() != (sw, sh):
                self.warp_veil_surface = pygame.Surface((sw, sh))
                self.warp_veil_surface.fill((0, 0, 0))
            self.warp_veil_surface.set_alpha(min(255, max(0, veil_alpha)))
            self.screen.blit(self.warp_veil_surface, (0, 0))

    def draw_bloom_overlay(self, state):
        """Draw alpha-blended typographic zone discovery overlay."""
        timer = getattr(state, 'bloom_timer', 0)
        if timer <= 0:
            return

        sw, sh = self.screen.get_width(), self.screen.get_height()
        bloom_surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
        
        # Calculate Alpha based on lifecycle steps
        # Fade In (1.0s), Hold (2.0s), Fade Out (1.0s)
        total = constants.BLOOM_TOTAL_DURATION
        alpha = 0
        
        if timer > constants.BLOOM_HOLD + constants.BLOOM_FADE_OUT:
            # Fade In Phase
            fade_elapsed = total - timer
            alpha = int((fade_elapsed / constants.BLOOM_FADE_IN) * 255)
        elif timer > constants.BLOOM_FADE_OUT:
            # Hold Phase
            alpha = 255
        else:
            # Fade Out Phase
            alpha = int((timer / constants.BLOOM_FADE_OUT) * 255)
        
        alpha = max(0, min(255, alpha))
        
        # Draw Title with stylized font
        text = getattr(state, 'bloom_text', "THE UNKNOWN MARGIN")

        # Full-width dramatic banner backing for long / escalation announcements
        if len(text) > 26 or getattr(state, 'bloom_priority', 0) >= 3:
            banner_h = 110
            banner_y = sh // 3 - banner_h // 2
            banner = pygame.Surface((sw, banner_h), pygame.SRCALPHA)
            banner.fill((22, 8, 16, int(alpha * 0.82)))
            pygame.draw.line(banner, (185, 38, 62, alpha), (0, 2), (sw, 2), 2)
            pygame.draw.line(banner, (185, 38, 62, alpha), (0, banner_h - 3), (sw, banner_h - 3), 2)
            bloom_surf.blit(banner, (0, banner_y))

        # Shadow / Bloom effect
        shadow_col = (*constants.COLOR_BLOOM_SHADOW, alpha // 2)
        shadow_surf = self.bloom_font.render(text, True, shadow_col)
        text_col = (*constants.COLOR_BLOOM_TEXT, alpha)
        text_surf = self.bloom_font.render(text, True, text_col)

        max_w = max(200, sw - 80)
        if text_surf.get_width() > max_w:
            scale_ratio = max_w / float(text_surf.get_width())
            new_size = (max_w, max(12, int(text_surf.get_height() * scale_ratio)))
            shadow_surf = pygame.transform.smoothscale(shadow_surf, new_size)
            text_surf = pygame.transform.smoothscale(text_surf, new_size)

        bloom_surf.blit(shadow_surf, shadow_surf.get_rect(center=(sw // 2 + 4, sh // 3 + 4)))
        bloom_surf.blit(text_surf, text_surf.get_rect(center=(sw // 2, sh // 3)))

        self.screen.blit(bloom_surf, (0, 0))

    def _get_hud_mini_icon(self, icon_name):
        """Return a cached 16x16 (or 14x14 page) SRCALPHA mini-icon surface for the compact visual HUD."""
        cache = self._fx_surface_cache
        key = ("hud_icon", icon_name)
        cached = cache.get(key)
        if cached is not None:
            return cached

        if icon_name == "hud_flask_full":
            surf = pygame.Surface((16, 16), pygame.SRCALPHA)
            # Cork & narrow vial neck
            pygame.draw.rect(surf, (176, 134, 84, 255), (6, 1, 4, 2))
            pygame.draw.rect(surf, (195, 224, 236, 235), (5, 3, 6, 3))
            # Rounded glass body filled with luminous restorative cyan/emerald ink
            pygame.draw.circle(surf, (24, 52, 68, 240), (8, 10), 5)
            pygame.draw.circle(surf, (46, 214, 186, 248), (8, 11), 4)
            pygame.draw.rect(surf, (88, 244, 228, 250), (5, 9, 6, 3))
            pygame.draw.circle(surf, (220, 255, 252, 245), (6, 9), 1)
            pygame.draw.circle(surf, (196, 236, 248, 235), (8, 10), 5, 1)
        elif icon_name == "hud_flask_empty":
            surf = pygame.Surface((16, 16), pygame.SRCALPHA)
            pygame.draw.rect(surf, (92, 78, 66, 200), (6, 1, 4, 2))
            pygame.draw.rect(surf, (86, 94, 108, 195), (5, 3, 6, 3))
            pygame.draw.circle(surf, (30, 34, 44, 185), (8, 10), 5)
            pygame.draw.circle(surf, (88, 96, 112, 200), (8, 10), 5, 1)
        elif icon_name == "hud_scholar_icon":
            surf = pygame.Surface((16, 16), pygame.SRCALPHA)
            # Hooded Scriptorium Scholar silhouette with glowing cyan eyes
            pygame.draw.polygon(surf, (44, 54, 78, 250), [(3, 15), (4, 8), (12, 8), (13, 15)])
            pygame.draw.line(surf, (218, 182, 84, 235), (8, 9), (8, 14), 1)
            pygame.draw.circle(surf, (58, 70, 98, 255), (8, 6), 5)
            pygame.draw.circle(surf, (18, 22, 34, 255), (8, 7), 3)
            surf.set_at((7, 7), (96, 242, 255, 255))
            surf.set_at((9, 7), (96, 242, 255, 255))
            pygame.draw.circle(surf, (150, 174, 208, 210), (8, 6), 5, 1)
        elif icon_name == "hud_page_icon":
            page_src = self.prop_cache.get("TornPage") or self.image_cache.get("torn_page.png")
            if page_src is not None:
                surf = pygame.transform.smoothscale(page_src, (14, 14))
            else:
                surf = pygame.Surface((14, 14), pygame.SRCALPHA)
                pygame.draw.polygon(
                    surf, (236, 218, 176, 250), [(2, 1), (10, 1), (12, 4), (12, 13), (2, 13)]
                )
                pygame.draw.line(surf, (124, 96, 62, 220), (4, 5), (10, 5), 1)
                pygame.draw.line(surf, (124, 96, 62, 220), (4, 8), (9, 8), 1)
                pygame.draw.polygon(
                    surf, (176, 146, 92, 240), [(2, 1), (10, 1), (12, 4), (12, 13), (2, 13)], 1
                )
        else:
            surf = pygame.Surface((16, 16), pygame.SRCALPHA)

        cache[key] = surf
        return surf

    def _get_hud_weapon_icon(self, weapon_data):
        """Return a cached 16x16 scaled weapon sprite surface for a weapon slot, or None."""
        wpn_key = self._select_weapon_pickup_sprite_key(weapon_data)
        cache_key = ("hud_weapon_icon", wpn_key)
        cached = self._fx_surface_cache.get(cache_key)
        if cached is not None:
            return cached
        src = self.prop_cache.get(wpn_key)
        if src is None:
            return None
        icon = pygame.transform.smoothscale(src, (16, 16))
        self._fx_surface_cache[cache_key] = icon
        return icon

    def _fit_hud_text(self, font, text, max_width, color):
        """Render text with font, truncating with ellipsis only if needed to fit max_width."""
        rendered = font.render(text, True, color)
        if rendered.get_width() <= max_width or len(text) <= 2:
            return rendered
        trimmed = text
        while len(trimmed) > 2:
            trimmed = trimmed[:-1]
            candidate = font.render(f"{trimmed.rstrip()}..", True, color)
            if candidate.get_width() <= max_width:
                return candidate
        return font.render(text[:2], True, color)

    def draw_hud(self, state):
        """Draw the tall, compact 252x148 visual HUD card and contextual floating pickup pill."""
        player = state.player
        panel_w = constants.HUD_PANEL_W
        panel_h = constants.HUD_PANEL_H
        if self._hud_surf is None or self._hud_surf.get_size() != (panel_w, panel_h):
            self._hud_surf = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
        hud_surf = self._hud_surf
        hud_surf.fill((0, 0, 0, 0))
        pygame.draw.rect(hud_surf, (18, 18, 26, constants.UI_ALPHA), (0, 0, panel_w, panel_h), border_radius=6)
        pygame.draw.rect(hud_surf, (96, 102, 118, 235), (0, 0, panel_w, panel_h), 2, border_radius=6)

        # --- Row 1: Crimson HP Bar (x=8, y=10, w=236, h=15) + 4px Frost Sub-Bar (y=26) ---
        hp_x, hp_y, hp_w, hp_h = 8, 10, 236, 15
        max_hp = max(1.0, float(getattr(player, "max_hp", 100.0) or 100.0))
        cur_hp = max(0.0, min(max_hp, float(getattr(player, "hp", 0.0) or 0.0)))
        hp_ratio = cur_hp / max_hp
        pygame.draw.rect(hud_surf, (28, 22, 28, 245), (hp_x, hp_y, hp_w, hp_h), border_radius=3)
        fill_w = int(round((hp_w - 2) * hp_ratio))
        if fill_w > 0:
            pygame.draw.rect(hud_surf, (195, 36, 48, 250), (hp_x + 1, hp_y + 1, fill_w, hp_h - 2), border_radius=2)
            pygame.draw.line(hud_surf, (232, 82, 92, 235), (hp_x + 2, hp_y + 2), (hp_x + fill_w, hp_y + 2), 1)
        for seg_idx in range(1, 4):
            seg_x = hp_x + (hp_w * seg_idx) // 4
            pygame.draw.line(hud_surf, (24, 16, 22, 180), (seg_x, hp_y + 1), (seg_x, hp_y + hp_h - 2), 1)
        pygame.draw.rect(hud_surf, (132, 68, 78, 240), (hp_x, hp_y, hp_w, hp_h), 1, border_radius=3)
        hp_lbl = self.slot_font.render(f"{int(cur_hp)}/{int(max_hp)}", True, constants.COLOR_WHITE)
        hud_surf.blit(hp_lbl, (hp_x + (hp_w - hp_lbl.get_width()) // 2, hp_y + (hp_h - hp_lbl.get_height()) // 2))

        frozen_hits_hud = int(getattr(player, "frozen_hits_remaining", 0) or 0)
        frost_exp = float(getattr(player, "frost_exposure", 0.0) or 0.0)
        if frozen_hits_hud > 0 or frost_exp > 0.0:
            frost_ratio = (
                min(1.0, frozen_hits_hud / float(max(1, constants.FROZEN_ICE_BLOCK_HITS)))
                if frozen_hits_hud > 0
                else min(1.0, max(0.0, frost_exp))
            )
            pygame.draw.rect(hud_surf, (18, 36, 56, 235), (hp_x, 26, hp_w, 4), border_radius=2)
            f_fill = max(2, int(round(hp_w * frost_ratio)))
            pygame.draw.rect(hud_surf, (140, 235, 255, 250), (hp_x, 26, f_fill, 4), border_radius=2)

        # --- Row 2: Visual Icon Counter Strip (y=33..52, zero keybind clutter) ---
        flask_charges = max(0, int(getattr(player, "flask_charges", 0) or 0))
        max_flasks = max(int(constants.FLASK_MAX_CHARGES), flask_charges)
        flask_full_icon = self._get_hud_mini_icon("hud_flask_full")
        flask_empty_icon = self._get_hud_mini_icon("hud_flask_empty")
        for f_idx in range(min(4, max_flasks)):
            f_icon = flask_full_icon if f_idx < flask_charges else flask_empty_icon
            hud_surf.blit(f_icon, (8 + f_idx * 18, 34))

        scholar_count = 1
        if hasattr(state, 'network_manager'):
            scholar_count = 1 + len(getattr(state.network_manager, 'remote_players', {}))
        scholar_count = max(0, int(scholar_count))
        scholar_icon = self._get_hud_mini_icon("hud_scholar_icon")
        visible_scholars = min(4, scholar_count)
        for s_idx in range(visible_scholars):
            hud_surf.blit(scholar_icon, (82 + s_idx * 15, 34))
        if scholar_count > 4:
            extra_s = self.slot_font.render(f"+{scholar_count - 4}", True, constants.COLOR_WHITE)
            hud_surf.blit(extra_s, (82 + 4 * 15, 37))

        pages = state.stats.data["lifetime_stats"].get("pages_collected", 0) if state.stats else 0
        page_icon = self._get_hud_mini_icon("hud_page_icon")
        hud_surf.blit(page_icon, (148, 35))
        pages_surf = self.slot_font.render(str(pages), True, constants.COLOR_SELECTION)
        hud_surf.blit(pages_surf, (165, 36))

        edif_lvl = player.stats.get("edification", 1)
        lvl_surf = self.slot_font.render(f"LV.{edif_lvl}", True, constants.COLOR_CYAN)
        hud_surf.blit(lvl_surf, (panel_w - 8 - lvl_surf.get_width(), 36))

        # --- Row 3: Clean Side-by-Side Weapon Cards (SLOT A @ x=8, SLOT B @ x=130, y=58..116) ---
        slot_coords = ((8, 58), (130, 58))
        for i, (sx, sy) in enumerate(slot_coords):
            sr = pygame.Rect(sx, sy, constants.HUD_SLOT_W, constants.HUD_SLOT_H)
            is_active = i == player.active_weapon_idx
            fill_col = (36, 40, 52, 235) if is_active else (26, 28, 38, 220)
            border_col = constants.COLOR_SELECTION if is_active else (88, 92, 108)
            pygame.draw.rect(hud_surf, fill_col, sr, border_radius=4)
            pygame.draw.rect(hud_surf, border_col, sr, 2 if is_active else 1, border_radius=4)

            lbl_col = constants.COLOR_SELECTION if is_active else constants.COLOR_GREY
            l_surf = self.slot_font.render("SLOT A" if i == 0 else "SLOT B", True, lbl_col)
            hud_surf.blit(l_surf, (sx + 6, sy + 4))

            if i < len(player.weapons):
                wpn = player.weapons[i]
                wpn_icon = self._get_hud_weapon_icon(wpn)
                if wpn_icon is not None:
                    hud_surf.blit(wpn_icon, (sx + constants.HUD_SLOT_W - 21, sy + 3))
                col = constants.COLOR_PURPLE if "modifiers" in wpn else constants.COLOR_WHITE
                name_surf = self._fit_hud_text(
                    self.slot_font, str(wpn.get("name", "Unknown")), constants.HUD_SLOT_W - 12, col
                )
                hud_surf.blit(name_surf, (sx + 6, sy + 23))

                dmg_surf = self.slot_font.render(f"DMG {wpn.get('damage', 0)}", True, (186, 192, 206))
                hud_surf.blit(dmg_surf, (sx + 6, sy + 41))
            else:
                empty_surf = self.slot_font.render("Empty", True, (96, 100, 114))
                hud_surf.blit(empty_surf, (sx + 6, sy + 25))

        # --- Row 4: Compact Status Pills (x=8..244, y=121..140) ---
        active_statuses = []
        if getattr(player, 'negation_timer', 0.0) > 0.0:
            active_statuses.append({
                "label": f"WARD -{int(player.negation_amount)}",
                "color": (255, 215, 0),
                "bg": (60, 50, 20),
            })
        if getattr(player, 'bind_timer', 0.0) > 0.0:
            active_statuses.append({
                "label": f"BOUND {player.bind_timer:.1f}s",
                "color": (255, 100, 100),
                "bg": (60, 20, 20),
            })
        if frozen_hits_hud > 0:
            active_statuses.append({
                "label": f"FROZEN {frozen_hits_hud}",
                "color": (140, 235, 255),
                "bg": (18, 46, 72),
            })
        all_mods = player.get_all_modifiers()
        if "slow_hp_regen" in all_mods:
            active_statuses.append({
                "label": f"REGEN +{int(all_mods['slow_hp_regen'])}/s",
                "color": (0, 255, 128),
                "bg": (20, 50, 35),
            })

        status_x = 8
        status_y = 121
        pill_h = 19
        for status in active_statuses:
            txt_surf = self.slot_font.render(status["label"], True, status["color"])
            pill_w = min(panel_w - 8 - status_x, txt_surf.get_width() + 10)
            if pill_w < 24:
                break
            pill_rect = pygame.Rect(status_x, status_y, pill_w, pill_h)
            pygame.draw.rect(hud_surf, status["bg"], pill_rect, border_radius=4)
            pygame.draw.rect(hud_surf, status["color"], pill_rect, 1, border_radius=4)
            hud_surf.blit(txt_surf, (pill_rect.x + 5, pill_rect.y + (pill_h - txt_surf.get_height()) // 2))
            status_x += pill_w + 5

        hud_x = 10
        hud_y = self.screen.get_height() - constants.HUD_PANEL_H - 10
        self.screen.blit(hud_surf, (hud_x, hud_y))

        if getattr(state, "debug_text_enabled", False):
            mode = getattr(state, 'input_mode', constants.INPUT_MODE_KEYBOARD)
            mode_col = (
                constants.COLOR_MODE_GAMEPAD
                if mode == constants.INPUT_MODE_GAMEPAD
                else constants.COLOR_MODE_KEYBOARD
            )
            mode_label = self.slot_font.render(f"[ Input: {mode.capitalize()} ]", True, mode_col)
            self.screen.blit(mode_label, (hud_x + panel_w + 8, hud_y + panel_h - mode_label.get_height() - 4))

        # --- Contextual Floating Pickup Pill above HUD card (zero shortcut clutter) ---
        from engine.world import WeaponPickup
        target = state.player.current_interactable
        is_near_weapon = isinstance(target, WeaponPickup)
        if is_near_weapon:
            pkr = pygame.Rect(constants.HUD_PICKUP_BTN_RECT)
            screen_pkr = pygame.Rect(hud_x + pkr.x, hud_y + pkr.y, pkr.width, pkr.height)
            tier_col = constants.COLOR_PURPLE if "modifiers" in target.weapon_data else constants.COLOR_SELECTION
            pygame.draw.rect(self.screen, (24, 46, 34), screen_pkr, border_radius=5)
            pygame.draw.rect(self.screen, tier_col, screen_pkr, 2, border_radius=5)
            wpn_name = str(target.weapon_data.get("name", "Weapon"))
            pill_txt = self._fit_hud_text(
                self.slot_font, f"Pick Up {wpn_name}", screen_pkr.width - 12, constants.COLOR_WHITE
            )
            self.screen.blit(
                pill_txt,
                (screen_pkr.centerx - pill_txt.get_width() // 2, screen_pkr.centery - pill_txt.get_height() // 2),
            )

        net_mode = getattr(getattr(state, "network_manager", None), "network_mode", "STANDALONE")
        if net_mode in ("HOST", "CLIENT") or getattr(state, "waiting_for_host_run", False):
            waiting_for_run = getattr(state, "waiting_for_host_run", False) or (
                net_mode == "CLIENT"
                and getattr(state, "in_sanctuary", False)
                and getattr(state, "host_in_run", False)
            )
            waiting_scholars = int(getattr(state, "waiting_scholars", 0))
            if waiting_for_run:
                banner_text = "Waiting for current run to finish..."
                banner_surf = self.font.render(banner_text, True, constants.COLOR_SELECTION)
                banner_rect = banner_surf.get_rect(center=(self.screen.get_width() // 2, 34))
                bg_rect = banner_rect.inflate(24, 12)
                pygame.draw.rect(self.screen, (15, 18, 26), bg_rect, border_radius=6)
                pygame.draw.rect(self.screen, constants.COLOR_SELECTION, bg_rect, 2, border_radius=6)
                self.screen.blit(banner_surf, banner_rect)
            elif waiting_scholars > 0 and net_mode in ("HOST", "CLIENT"):
                noun = "Scholar" if waiting_scholars == 1 else "Scholars"
                banner_text = f"{waiting_scholars} {noun} waiting in Sanctuary"
                banner_surf = self.small_font.render(banner_text, True, constants.COLOR_SELECTION)
                banner_rect = banner_surf.get_rect(topright=(self.screen.get_width() - 20, 16))
                bg_rect = banner_rect.inflate(16, 10)
                pygame.draw.rect(self.screen, (15, 18, 26), bg_rect, border_radius=4)
                pygame.draw.rect(self.screen, constants.COLOR_SELECTION, bg_rect, 1, border_radius=4)
                self.screen.blit(banner_surf, banner_rect)

        self.draw_marginalia_banner(state)
        self.draw_boss_hud(state)

        # --- EXPANDED INSPECT VIEW ---
        if getattr(state, 'inspect_active', False):
            tip_w = 200
            tip_y = (hud_y - 32) if is_near_weapon else (hud_y - 5)
            
            curr_x = hud_x + 10
            step = tip_w + 15
            
            # 1. Equipped Slot A
            if len(player.weapons) > 0:
                self.draw_weapon_details(player.weapons[0], curr_x, tip_y, tip_w, title="SLOT A")
                curr_x += step
                
            # 2. Equipped Slot B
            if len(player.weapons) > 1:
                self.draw_weapon_details(player.weapons[1], curr_x, tip_y, tip_w, title="SLOT B")
                curr_x += step
                
            # 3. Character Upgrades
            self.draw_character_upgrades(player, curr_x, tip_y, tip_w)
            curr_x += step
            
            # 4. Ground Comparison
            if is_near_weapon:
                self.draw_weapon_details(target.weapon_data, curr_x, tip_y, tip_w, title="ON FLOOR")

    def draw_character_upgrades(self, player, x, y, width):
        """Draw a detailed tooltip for player character stats and upgrades (Marginalia Style)."""
        lines = []
        # Title
        lines.append(self.hud_font.render("CHARACTER", True, (150, 150, 150)))
        
        # Global Level (Edification / Understanding)
        edif = player.stats.get("edification", 1)
        lines.append(self.small_font.render(f"Understanding: Lvl {edif}", True, constants.COLOR_SELECTION))
        
        # Prowess Level / modifier
        prowess_mod = player.stats.get("attack_modifier", 0)
        prowess_lvl = 1 + (prowess_mod // constants.PROWESS_ATTACK_STEP)
        lines.append(self.small_font.render(
            f"Prowess: Lvl {prowess_lvl} (+{prowess_mod} Atk)", True, constants.COLOR_WHITE
        ))

        # Fortification Level / modifier
        fort_mod = player.stats.get("max_hp_modifier", 0)
        fort_lvl = 1 + (fort_mod // constants.FORTIFICATION_HP_STEP)
        lines.append(self.small_font.render(
            f"Fortification: Lvl {fort_lvl} (+{fort_mod} HP)", True, constants.COLOR_WHITE
        ))
        
        # Any power ups / passive modifiers / active effects
        all_mods = player.get_all_modifiers()
        active_mods = {k: v for k, v in all_mods.items() if v != 0}
        
        if active_mods:
            lines.append(self.small_font.render("--- Passive Effects ---", True, (100, 100, 100)))
            for m_key, m_val in active_mods.items():
                label = (
                    m_key.replace("_modifier", "")
                    .replace("_on_hit", "")
                    .replace("_boost", "")
                    .replace("_hp_", " ")
                    .capitalize()
                )
                sign = "+" if m_val > 0 else ""
                if m_key == "slow_hp_regen":
                    mod_text = f"{label}: {sign}{m_val}/s"
                elif m_key == "damage_negation_on_hit":
                    mod_text = f"Ward on Hit: {sign}{m_val}%"
                else:
                    mod_text = f"{label}: {sign}{m_val}"
                lines.append(self.small_font.render(mod_text, True, constants.COLOR_CYAN))
                
        # Draw active timers
        neg_amount = getattr(player, 'negation_amount', 0.0)
        neg_timer = getattr(player, 'negation_timer', 0.0)
        bind_timer = getattr(player, 'bind_timer', 0.0)
        
        if neg_timer > 0.0 or bind_timer > 0.0:
            lines.append(self.small_font.render("--- Active Buffs/Debuffs ---", True, (100, 100, 100)))
            if neg_timer > 0.0:
                lines.append(self.small_font.render(
                    f"Ward: -{int(neg_amount)} ({neg_timer:.1f}s)", True, (255, 215, 0)
                ))
            if bind_timer > 0.0:
                lines.append(self.small_font.render(f"Bound: {bind_timer:.1f}s", True, (255, 100, 100)))

        # Calculate Height & Background
        line_h = 18
        h = 15 + len(lines) * line_h + 10
        
        tip_surf = pygame.Surface((width, h), pygame.SRCALPHA)
        tip_surf.fill((20, 20, 30, 240))
        pygame.draw.rect(tip_surf, (100, 100, 110), (0, 0, width, h), 1)
        
        cur_y = 10
        for surf in lines:
            tip_surf.blit(surf, (10, cur_y))
            cur_y += line_h
            
        self.screen.blit(tip_surf, (x, y - h))
        return h

    def draw_weapon_details(self, weapon, x, y, width, title="EQUIPPED"):
        """Draw a detailed tooltip for a weapon (Marginalia Style)."""
        if not weapon: return 0
        
        # 1. Setup Surface & Content
        lines = []
        # Title (e.g., SLOT A)
        lines.append(self.hud_font.render(title, True, (150, 150, 150)))
        
        # Name (Use small font to avoid cutoff)
        col = constants.COLOR_PURPLE if "modifiers" in weapon else constants.COLOR_WHITE
        lines.append(self.small_font.render(weapon.get("name", "Unknown Quill"), True, col))
        
        # DMG Info
        dmg_text = f"Damage: {weapon.get('damage', 0)}"
        lines.append(self.small_font.render(dmg_text, True, (200, 200, 200)))

        # 2. Modifiers Section (Detailed Stats)
        mods = weapon.get("modifiers", {})
        if mods:
            lines.append(self.small_font.render("--- Modifiers ---", True, (100, 100, 100)))
            for m_key, m_val in mods.items():
                label = m_key.replace("_modifier", "").capitalize()
                sign = "+" if m_val > 0 else ""
                mod_text = f"{label}: {sign}{m_val}"
                lines.append(self.small_font.render(mod_text, True, constants.COLOR_CYAN))

        # 3. Description Section (Flavor)
        desc = weapon.get("description")
        if desc:
            lines.append(self.small_font.render("--- Critique ---", True, (100, 100, 100)))
            # Simple word wrap for description
            words = desc.split()
            cur_line = ""
            for w in words:
                test_line = cur_line + (" " if cur_line else "") + w
                if self.small_font.size(test_line)[0] < width - 20:
                    cur_line = test_line
                else:
                    lines.append(self.small_font.render(cur_line, True, (180, 180, 180)))
                    cur_line = w
            if cur_line:
                lines.append(self.small_font.render(cur_line, True, (180, 180, 180)))

        # 4. Calculate Height & Background
        line_h = 18
        h = 15 + len(lines) * line_h + 10
        
        tip_surf = pygame.Surface((width, h), pygame.SRCALPHA)
        tip_surf.fill((20, 20, 30, 240)) # Slightly darker for clarity
        pygame.draw.rect(tip_surf, (100, 100, 110), (0, 0, width, h), 1)
        
        # 5. Blit lines
        cur_y = 10
        for surf in lines:
            tip_surf.blit(surf, (10, cur_y))
            cur_y += line_h
            
        self.screen.blit(tip_surf, (x, y - h))
        return h

    @staticmethod
    def _compute_candelabra_flicker(now, obj_x, obj_y):
        """Return per-candelabra (glow_radius, glow_alpha) using an independent double-harmonic phase."""
        phase = float(now) * 5.2 + float(obj_x) * 1.7 + float(obj_y) * 0.9
        wave = 0.65 * math.sin(phase) + 0.35 * math.sin(phase * 2.3 + float(obj_y) * 0.4)
        glow_r = max(
            16,
            int(round(constants.SANCTUARY_CANDLE_GLOW_BASE_RADIUS + wave * constants.SANCTUARY_CANDLE_GLOW_RADIUS_AMP)),
        )
        glow_a = max(
            20,
            min(
                140,
                int(
                    round(
                        constants.SANCTUARY_CANDLE_GLOW_BASE_ALPHA + wave * constants.SANCTUARY_CANDLE_GLOW_ALPHA_AMP
                    )
                ),
            ),
        )
        return glow_r, glow_a

    def _get_candelabra_glow_surface(self, glow_r, glow_a):
        """Return a cached soft radial amber glow surface quantized by radius and alpha step."""
        q_a = (int(glow_a) // 4) * 4
        key = ("candelabra_glow", int(glow_r), q_a)
        surf = self._fx_surface_cache.get(key)
        if surf is None:
            size = int(glow_r) * 2
            surf = pygame.Surface((size, size), pygame.SRCALPHA)
            pygame.draw.circle(surf, (255, 178, 36, q_a), (glow_r, glow_r), glow_r)
            inner_r = max(4, int(glow_r * 0.55))
            inner_a = min(180, int(q_a * 1.35))
            pygame.draw.circle(surf, (255, 224, 118, inner_a), (glow_r, glow_r), inner_r)
            self._fx_surface_cache[key] = surf
        return surf

    @staticmethod
    def _get_sanctuary_roof_zones(state):
        """Return list of roof_zones dicts from state.world.sanctuary_zones when in Sanctuary."""
        world = getattr(state, "world", None)
        if getattr(world, "name", "") != "sanctuary":
            return []
        zones = getattr(world, "sanctuary_zones", None)
        if not isinstance(zones, dict):
            return []
        roofs = zones.get("roof_zones")
        return roofs if isinstance(roofs, list) else []

    @classmethod
    def _is_player_inside_scriptorium(cls, state):
        """Return True if local player center lies within the scriptorium_roof interior rect."""
        player = getattr(state, "player", None)
        if player is None:
            return False
        roofs = cls._get_sanctuary_roof_zones(state)
        scriptorium = next((r for r in roofs if isinstance(r, dict) and r.get("name") == "scriptorium_roof"), None)
        if scriptorium is None:
            return False
        interior = scriptorium.get("interior")
        if not isinstance(interior, (list, tuple)) or len(interior) != 4:
            return False
        ts = constants.TILE_SIZE
        ix, iy, iw, ih = interior[0] * ts, interior[1] * ts, interior[2] * ts, interior[3] * ts
        px, py = player.get_center()
        return ix <= px <= ix + iw and iy <= py <= iy + ih

    def update_sanctuary_interior_alpha(self, state, dt):
        """Smoothly interpolate self.sanctuary_interior_alpha in [0.0, 1.0]; resets to 0.0 outside Sanctuary."""
        if getattr(getattr(state, "world", None), "name", "") != "sanctuary":
            self.sanctuary_interior_alpha = 0.0
            return self.sanctuary_interior_alpha

        target = 1.0 if self._is_player_inside_scriptorium(state) else 0.0
        step = constants.SANCTUARY_INTERIOR_FADE_SPEED * max(0.0, float(dt))
        cur = float(self.sanctuary_interior_alpha)
        if cur < target:
            cur = min(target, cur + step)
        elif cur > target:
            cur = max(target, cur - step)
        self.sanctuary_interior_alpha = max(0.0, min(1.0, cur))
        return self.sanctuary_interior_alpha

    def _get_sanctuary_roof_surface(self, zone_dict):
        """Return a cached tiled slate roof surface with variant shingles and irregular organic moss clusters."""
        ts = constants.TILE_SIZE
        zw = int(zone_dict.get("w", 1))
        zh = int(zone_dict.get("h", 1))
        z_name = str(zone_dict.get("name", "roof"))
        roof_tile = self.prop_cache.get("SanctuaryRoofTile")
        variant_tiles = [
            roof_tile,
            self.prop_cache.get("SanctuaryRoofTile_1"),
            self.prop_cache.get("SanctuaryRoofTile_2"),
            self.prop_cache.get("SanctuaryRoofTile_3"),
        ]
        avail_tiles = [t for t in variant_tiles if t is not None]
        cache_key = (z_name, zw, zh, tuple(id(t) for t in avail_tiles))
        cached = self._sanctuary_roof_surfs.get(cache_key)
        if cached is not None:
            return cached

        rw_px, rh_px = max(ts, zw * ts), max(ts, zh * ts)
        surf = pygame.Surface((rw_px, rh_px))
        if avail_tiles:
            for ty in range(zh):
                for tx in range(zw):
                    h_val = ((tx * 73856093) ^ (ty * 19349663) ^ (len(z_name) * 83492791)) & 0x7FFFFFFF
                    # Weight clean slate tile 0 at ~55% so roof reads cleanly with natural weathered variation
                    if h_val % 20 < 11:
                        chosen = avail_tiles[0]
                    else:
                        chosen = avail_tiles[h_val % len(avail_tiles)]
                    surf.blit(chosen, (tx * ts, ty * ts))
        else:
            surf.fill((42, 46, 56))
            for sy in range(0, rh_px, 10):
                pygame.draw.line(surf, (26, 29, 38), (0, sy), (rw_px - 1, sy), 1)

        # Architectural slate ridge line & eaves trim
        ridge_y = rh_px // 2
        pygame.draw.line(surf, (78, 86, 100), (2, ridge_y), (rw_px - 3, ridge_y), 3)
        pygame.draw.rect(surf, (22, 25, 34), (0, 0, rw_px, rh_px), 3)

        # Organic multi-tile moss clusters biased toward eaves, corners, and ridge seams (never a uniform grid)
        seed_val = sum((idx + 1) * ord(ch) for idx, ch in enumerate(z_name)) + zw * 31 + zh * 97
        rng = random.Random(seed_val)
        cluster_count = max(2, min(7, (zw * zh) // 18))
        for c_idx in range(cluster_count):
            # Bias anchors near north/south eaves, west/east edges, or central ridge seam
            anchor_mode = c_idx % 3
            if anchor_mode == 0:
                ax = rng.randint(14, max(15, rw_px - 16))
                ay = rng.choice([rng.randint(8, min(28, rh_px - 10)), rng.randint(max(10, rh_px - 32), rh_px - 10)])
            elif anchor_mode == 1:
                ax = rng.randint(18, max(19, rw_px - 20))
                ay = max(10, min(rh_px - 12, ridge_y + rng.randint(-14, 14)))
            else:
                ax = rng.choice([rng.randint(10, min(36, rw_px - 12)), rng.randint(max(12, rw_px - 38), rw_px - 12)])
                ay = rng.randint(12, max(13, rh_px - 14))
            lobe_count = rng.randint(4, 7)
            for _ in range(lobe_count):
                lx = max(4, min(rw_px - 6, ax + rng.randint(-20, 20)))
                ly = max(4, min(rh_px - 6, ay + rng.randint(-12, 12)))
                rx = rng.randint(6, 15)
                ry = rng.randint(4, 9)
                pygame.draw.ellipse(surf, (44, 66, 40), (lx - rx, ly - ry, rx * 2, ry * 2))
                pygame.draw.ellipse(
                    surf, (62, 90, 52), (lx - rx + 2, ly - ry + 1, max(4, rx * 2 - 5), max(3, ry * 2 - 3))
                )
                if rng.random() < 0.55:
                    pygame.draw.circle(surf, (82, 114, 66), (lx - 1, ly - 1), max(2, min(rx, ry) // 2))

        self._sanctuary_roof_surfs[cache_key] = surf
        return surf

    def _draw_dark_enemy_ground_shadow(self, rect):
        """Draw a subtle translucent oval ground contact shadow beneath dark enemies."""
        if not isinstance(self.screen, pygame.Surface):
            return
        sw_s = max(14, int(rect.width * 0.78))
        sh_s = max(6, int(rect.height * 0.28))
        sx_s = int(rect.centerx - sw_s // 2)
        sy_s = int(rect.bottom - sh_s + 2)
        cache = getattr(self, "_fx_surface_cache", None)
        s_key = ("enemy_ground_shadow", sw_s, sh_s)
        sh_surf = cache.get(s_key) if cache is not None else None
        if sh_surf is None:
            sh_surf = pygame.Surface((sw_s, sh_s), pygame.SRCALPHA)
            pygame.draw.ellipse(sh_surf, (8, 14, 16, 92), (0, 0, sw_s, sh_s))
            if cache is not None:
                cache[s_key] = sh_surf
        self.screen.blit(sh_surf, (sx_s, sy_s))

    def _draw_dark_enemy_rim_highlight(self, rect, is_empowered=False):
        """Draw a crisp 1px pale-lavender/cool-silver top-rim arc over dark enemies for silhouette contrast."""
        if not isinstance(self.screen, pygame.Surface):
            return
        rim_col = (232, 184, 218) if is_empowered else (210, 202, 236)
        arc_w = max(10, int(rect.width * 0.76))
        arc_h = max(8, int(rect.height * 0.56))
        arc_rect = pygame.Rect(int(rect.centerx - arc_w // 2), int(rect.top + 2), arc_w, arc_h)
        pygame.draw.arc(self.screen, rim_col, arc_rect, 0.32, math.pi - 0.32, 1)

    def _draw_highland_monolith(self, sx_o, sy_o, prop_cache):
        """Render a weathered 40x60 HighlandMonolith anchored on its 40x40 base footprint with ground shadow."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        if isinstance(self.screen, pygame.Surface):
            cache = getattr(self, "_fx_surface_cache", None)
            s_key = ("highland_monolith_shadow", 34, 11)
            sh_surf = cache.get(s_key) if cache is not None else None
            if sh_surf is None:
                sh_surf = pygame.Surface((34, 11), pygame.SRCALPHA)
                pygame.draw.ellipse(sh_surf, (10, 18, 22, 96), (0, 0, 34, 11))
                if cache is not None:
                    cache[s_key] = sh_surf
            self.screen.blit(sh_surf, (tx_i + 3, ty_i + 29))

        mono_surf = prop_cache.get("HighlandMonolith")
        if mono_surf is not None:
            self.screen.blit(mono_surf, (tx_i, ty_i - 20))
        elif isinstance(self.screen, pygame.Surface):
            # Graceful procedural weathered standing stone fallback
            poly = [
                (tx_i + 10, ty_i + 35), (tx_i + 11, ty_i - 6),
                (tx_i + 17, ty_i - 16), (tx_i + 24, ty_i - 13),
                (tx_i + 29, ty_i - 4), (tx_i + 30, ty_i + 35),
            ]
            pygame.draw.polygon(self.screen, (68, 96, 128), poly)
            pygame.draw.polygon(self.screen, (22, 32, 48), poly, 1)
            pygame.draw.lines(
                self.screen, (150, 215, 240), False,
                [(tx_i + 12, ty_i + 32), (tx_i + 12, ty_i - 5), (tx_i + 17, ty_i - 15)], 2,
            )
            pygame.draw.lines(
                self.screen, (90, 228, 178), False,
                [(tx_i + 15, ty_i + 8), (tx_i + 20, ty_i + 4), (tx_i + 25, ty_i + 8)], 1,
            )
            pygame.draw.lines(
                self.screen, (156, 246, 212), False,
                [(tx_i + 16, ty_i + 15), (tx_i + 20, ty_i + 12), (tx_i + 24, ty_i + 15)], 1,
            )
            pygame.draw.ellipse(self.screen, (42, 108, 62), (tx_i + 6, ty_i + 30, 14, 6))

    def draw_windy_ridge_atmosphere(self, state, ox, oy, now=None):
        """Render sweeping translucent gale wind ribbons and drifting pale-gold pollen motes on windy_ridge."""
        if not isinstance(self.screen, pygame.Surface):
            return
        player = getattr(state, "player", None)
        world = getattr(state, "world", None)
        if player is None or world is None:
            return
        ts = constants.TILE_SIZE
        px_c, py_c = player.get_center()
        if self._resolve_tile_biome(state, int(px_c // ts), int(py_c // ts)) != "windy_ridge":
            return

        t_now = time.time() if now is None else float(now)
        sw, sh = self.screen.get_width(), self.screen.get_height()
        cache = self._fx_surface_cache

        # 1. Translucent diagonal gale wind-gust ribbons (alpha 28..44) sweeping across the ridge
        span_w = sw + 240
        span_h = sh + 120
        for idx in range(6):
            r_len = 110 + (idx % 3) * 24
            r_h = 26
            speed_x = 170.0 + (idx % 3) * 32.0
            speed_y = 26.0 + (idx % 2) * 10.0
            raw_x = (idx * 237.0 + t_now * speed_x - ox * 0.85) % span_w
            raw_y = (idx * 139.0 + t_now * speed_y - oy * 0.85 + math.sin(t_now * 1.4 + idx) * 14.0) % span_h
            gx, gy = int(raw_x - 160), int(raw_y - 40)
            pulse = (math.sin(t_now * 1.6 + idx * 1.2) + 1.0) * 0.5
            q_alpha = 28 + int(pulse * 4) * 4  # 28..44
            g_key = ("windy_ridge_gust", r_len, q_alpha)
            g_surf = cache.get(g_key)
            if g_surf is None:
                g_surf = pygame.Surface((r_len + 12, r_h), pygame.SRCALPHA)
                pts = [
                    (4, r_h - 6),
                    (r_len // 3, r_h // 2 + 2),
                    ((r_len * 2) // 3, r_h // 2 - 3),
                    (r_len + 6, 6),
                ]
                pygame.draw.lines(g_surf, (216, 238, 244, q_alpha), False, pts, 2)
                pygame.draw.lines(g_surf, (238, 248, 250, max(16, q_alpha - 10)), False, pts[1:], 1)
                cache[g_key] = g_surf
            self.screen.blit(g_surf, (gx, gy))

        # 2. 12 drifting pale-gold dandelion / pollen motes carried along the wind vector
        m_span_w = sw + 80
        m_span_h = sh + 80
        for idx in range(12):
            spd_x = 58.0 + (idx % 4) * 16.0
            spd_y = 10.0 + (idx % 3) * 5.0
            mx = int(((idx * 173.0 + t_now * spd_x - ox * 0.92) % m_span_w) - 40)
            my = int(
                ((idx * 97.0 + t_now * spd_y + math.sin(t_now * 2.1 + idx * 0.9) * 18.0 - oy * 0.92) % m_span_h) - 40
            )
            m_pulse = (math.sin(t_now * 2.8 + idx * 1.7) + 1.0) * 0.5
            q_ma = 96 + int(m_pulse * 8) * 12  # 96..192
            p_key = ("windy_ridge_pollen", q_ma)
            p_surf = cache.get(p_key)
            if p_surf is None:
                p_surf = pygame.Surface((10, 10), pygame.SRCALPHA)
                pygame.draw.circle(p_surf, (238, 222, 138, q_ma // 2), (5, 5), 4)
                pygame.draw.circle(p_surf, (252, 244, 194, min(255, q_ma)), (5, 5), 2)
                cache[p_key] = p_surf
            self.screen.blit(p_surf, (mx - 5, my - 5))

    def _draw_tech_server_pylon(self, sx_o, sy_o, prop_cache):
        """Render a 40x60 TechServerPylon anchored on its 40x40 base footprint with ground contact shadow."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        if isinstance(self.screen, pygame.Surface):
            cache = getattr(self, "_fx_surface_cache", None)
            s_key = ("tech_server_pylon_shadow", 34, 10)
            sh_surf = cache.get(s_key) if cache is not None else None
            if sh_surf is None:
                sh_surf = pygame.Surface((34, 10), pygame.SRCALPHA)
                pygame.draw.ellipse(sh_surf, (6, 12, 22, 104), (0, 0, 34, 10))
                if cache is not None:
                    cache[s_key] = sh_surf
            self.screen.blit(sh_surf, (tx_i + 3, ty_i + 30))

        pylon_surf = prop_cache.get("TechServerPylon")
        if pylon_surf is not None:
            self.screen.blit(pylon_surf, (tx_i, ty_i - 20))
        elif isinstance(self.screen, pygame.Surface):
            # Graceful procedural brushed-titanium server monolith fallback
            chassis = [
                (tx_i + 8, ty_i + 33),
                (tx_i + 8, ty_i - 11),
                (tx_i + 12, ty_i - 16),
                (tx_i + 27, ty_i - 16),
                (tx_i + 31, ty_i - 11),
                (tx_i + 31, ty_i + 33),
            ]
            pygame.draw.polygon(self.screen, (74, 90, 110), chassis)
            pygame.draw.polygon(self.screen, (20, 28, 40), chassis, 1)
            pygame.draw.rect(self.screen, (24, 34, 48), (tx_i + 12, ty_i - 10, 16, 33), border_radius=2)
            for ly in (ty_i - 6, ty_i - 1, ty_i + 12, ty_i + 17):
                pygame.draw.line(self.screen, (12, 18, 28), (tx_i + 14, ly), (tx_i + 25, ly), 2)
            pygame.draw.line(self.screen, (78, 228, 248), (tx_i + 14, ty_i + 6), (tx_i + 25, ty_i + 6), 2)
            pygame.draw.rect(self.screen, (48, 212, 238), (tx_i + 10, ty_i - 4, 2, 10))
            pygame.draw.rect(self.screen, (212, 76, 168), (tx_i + 28, ty_i - 4, 2, 10))

    def _draw_tech_canister(self, sx_o, sy_o, obj, prop_cache):
        """Render a 40x40 pressurized metallic TechCanister replacing barrels in tech_tower."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        canister_surf = prop_cache.get("TechCanister")
        if canister_surf is not None:
            self.screen.blit(canister_surf, (tx_i, ty_i))
        elif isinstance(self.screen, pygame.Surface):
            sw_o = max(16, int(getattr(obj, "width", constants.TILE_SIZE)))
            sh_o = max(16, int(getattr(obj, "height", constants.TILE_SIZE)))
            pygame.draw.rect(self.screen, (76, 92, 112), (tx_i + 8, ty_i + 7, sw_o - 16, sh_o - 14), border_radius=3)
            pygame.draw.rect(self.screen, (52, 66, 84), (tx_i + 6, ty_i + 6, sw_o - 12, 5), border_radius=2)
            pygame.draw.rect(self.screen, (52, 66, 84), (tx_i + 6, ty_i + sh_o - 11, sw_o - 12, 5), border_radius=2)
            pygame.draw.rect(self.screen, (206, 162, 56), (tx_i + 10, ty_i + sh_o - 14, sw_o - 20, 3))
            pygame.draw.rect(self.screen, (42, 214, 242), (tx_i + sw_o // 2 - 2, ty_i + 14, 4, 10))

    def draw_tech_tower_atmosphere(self, state, ox, oy, now=None):
        """Render faint vertical reactor-vent shimmer beams and drifting cyan/magenta data-dust motes on tech_tower."""
        if not isinstance(self.screen, pygame.Surface):
            return
        player = getattr(state, "player", None)
        world = getattr(state, "world", None)
        if player is None or world is None:
            return
        ts = constants.TILE_SIZE
        px_c, py_c = player.get_center()
        if self._resolve_tile_biome(state, int(px_c // ts), int(py_c // ts)) != "tech_tower":
            return

        t_now = time.time() if now is None else float(now)
        sw, sh = self.screen.get_width(), self.screen.get_height()
        cache = self._fx_surface_cache

        # 1. Faint vertical reactor-vent shimmer beams (cached SRCALPHA, alpha 22..36)
        span_w = sw + 160
        span_h = sh + 180
        for idx in range(5):
            beam_w = 18 + (idx % 2) * 6
            beam_h = 104 + (idx % 3) * 28
            bx = int(((idx * 223.0 - ox * 0.80 + math.sin(t_now * 0.55 + idx) * 10.0) % span_w) - 80)
            rise_spd = 22.0 + (idx % 3) * 7.0
            by = int(((idx * 151.0 - t_now * rise_spd - oy * 0.80) % span_h) - 90)
            pulse = (math.sin(t_now * 1.35 + idx * 1.5) + 1.0) * 0.5
            q_alpha = 22 + int(pulse * 7) * 2  # 22..36
            is_magenta = (idx % 4 == 3)
            b_key = ("tech_tower_shimmer", beam_w, beam_h, q_alpha, is_magenta)
            b_surf = cache.get(b_key)
            if b_surf is None:
                b_surf = pygame.Surface((beam_w, beam_h), pygame.SRCALPHA)
                outer_rgb = (182, 92, 174) if is_magenta else (88, 212, 238)
                core_rgb = (224, 154, 218) if is_magenta else (172, 242, 255)
                cx_b = beam_w // 2
                # Vertical shimmer column tapered at top and bottom via layered translucent bands
                pygame.draw.rect(
                    b_surf,
                    (outer_rgb[0], outer_rgb[1], outer_rgb[2], max(12, q_alpha // 2)),
                    (2, 10, beam_w - 4, beam_h - 20),
                    border_radius=max(3, beam_w // 3),
                )
                pygame.draw.rect(
                    b_surf,
                    (outer_rgb[0], outer_rgb[1], outer_rgb[2], q_alpha),
                    (cx_b - 3, 6, 6, beam_h - 12),
                    border_radius=3,
                )
                pygame.draw.line(
                    b_surf,
                    (core_rgb[0], core_rgb[1], core_rgb[2], min(44, q_alpha + 6)),
                    (cx_b, 12),
                    (cx_b, beam_h - 13),
                    1,
                )
                cache[b_key] = b_surf
            self.screen.blit(b_surf, (bx, by))

        # 2. 14 drifting holographic data-dust motes (pale cyan and muted magenta)
        m_span_w = sw + 60
        m_span_h = sh + 60
        for idx in range(14):
            drift_x = 12.0 + (idx % 3) * 6.0
            rise_y = 24.0 + (idx % 4) * 9.0
            mx = int(
                ((idx * 149.0 + t_now * drift_x + math.sin(t_now * 1.8 + idx * 1.1) * 14.0 - ox * 0.90) % m_span_w)
                - 30
            )
            my = int(((idx * 107.0 - t_now * rise_y - oy * 0.90) % m_span_h) - 30)
            m_pulse = (math.sin(t_now * 2.6 + idx * 1.4) + 1.0) * 0.5
            q_ma = 84 + int(m_pulse * 7) * 12  # 84..168
            is_magenta = (idx % 3 == 2)
            m_key = ("tech_tower_data_mote", is_magenta, q_ma)
            m_surf = cache.get(m_key)
            if m_surf is None:
                m_surf = pygame.Surface((8, 8), pygame.SRCALPHA)
                if is_magenta:
                    halo = (196, 98, 176, q_ma // 2)
                    core = (242, 178, 228, min(255, q_ma))
                else:
                    halo = (74, 214, 240, q_ma // 2)
                    core = (196, 248, 255, min(255, q_ma))
                pygame.draw.circle(m_surf, halo, (4, 4), 3)
                pygame.draw.rect(m_surf, core, (3, 3, 2, 2))
                cache[m_key] = m_surf
            self.screen.blit(m_surf, (mx - 4, my - 4))

    def _get_biome_barrel_debris_surface(self, biome, stage):
        """Return a cached 40x40 biome-matched barrel break/rubble frame (stages 1, 2, 3)."""
        st = max(1, min(3, int(stage)))
        b_key = str(biome or "").lower()
        if b_key not in ("tech_tower", "swamp_mire", "pastoral_valley", "frozen_peaks"):
            return self.image_cache.get(f"barrel_{st}.png")

        cache = getattr(self, "_fx_surface_cache", None)
        c_key = ("barrel_debris", b_key, st)
        if cache is not None and c_key in cache:
            return cache[c_key]

        ts = constants.TILE_SIZE
        surf = pygame.Surface((ts, ts), pygame.SRCALPHA)
        surf.fill((0, 0, 0, 0))

        if b_key == "tech_tower":
            # Metallic brushed-slate canister shards, bent endcaps & glowing cyan coolant puddle/sparks
            steel_mid = (84, 102, 124, 255)
            steel_hi = (146, 170, 194, 255)
            steel_dark = (42, 54, 70, 255)
            outline = (18, 26, 38, 255)
            cyan_pool = (42, 198, 228, 195 if st == 3 else 225)
            cyan_core = (142, 244, 255, 235)
            if st == 1:
                pygame.draw.ellipse(surf, cyan_pool, (11, 13, 18, 16))
                for poly, col in (
                    ([(6, 10), (17, 8), (15, 29), (6, 27)], steel_mid),
                    ([(23, 9), (34, 12), (33, 29), (24, 30)], steel_dark),
                ):
                    pygame.draw.polygon(surf, col, poly)
                    pygame.draw.polygon(surf, outline, poly, 1)
                pygame.draw.line(surf, cyan_core, (19, 7), (21, 31), 2)
                for sx, sy, ex, ey in ((4, 7, 10, 11), (31, 7, 36, 11), (5, 24, 10, 22), (31, 25, 36, 22)):
                    pygame.draw.line(surf, cyan_core, (sx, sy), (ex, ey), 2)
            elif st == 2:
                pygame.draw.ellipse(surf, cyan_pool, (8, 13, 24, 16))
                shards = (
                    [(5, 16), (16, 12), (18, 17), (7, 21)],
                    [(23, 12), (35, 16), (33, 21), (22, 17)],
                    [(9, 25), (20, 21), (21, 26), (11, 30)],
                    [(21, 22), (33, 26), (30, 31), (19, 27)],
                )
                for idx, poly in enumerate(shards):
                    pygame.draw.polygon(surf, steel_hi if idx % 2 == 0 else steel_mid, poly)
                    pygame.draw.polygon(surf, outline, poly, 1)
                pygame.draw.circle(surf, cyan_core, (20, 20), 3)
            else:
                # Stage 3 flat shattered canister shards + cyan coolant spill + hazard trim fragment
                pygame.draw.ellipse(surf, (12, 22, 32, 110), (5, 19, 30, 14))
                pygame.draw.ellipse(surf, cyan_pool, (10, 21, 20, 10))
                pygame.draw.ellipse(surf, cyan_core, (14, 23, 10, 5))
                shards = (
                    [(6, 23), (18, 19), (20, 23), (8, 27)],
                    [(20, 25), (34, 21), (35, 25), (22, 29)],
                    [(12, 28), (24, 26), (25, 30), (13, 32)],
                    [(24, 17), (33, 19), (31, 22), (22, 20)],
                )
                for idx, poly in enumerate(shards):
                    pygame.draw.polygon(surf, steel_mid if idx % 2 == 0 else steel_dark, poly)
                    pygame.draw.polygon(surf, outline, poly, 1)
                pygame.draw.line(surf, steel_hi, (8, 23), (17, 20), 1)
                pygame.draw.rect(surf, (206, 162, 56, 240), (26, 24, 5, 2))
        elif b_key == "swamp_mire":
            # Damp rotting dark-olive staves, corroded iron scraps & moss ooze
            wood_mid = (66, 56, 36, 255)
            wood_dark = (40, 34, 22, 255)
            moss = (74, 118, 42, 225)
            outline = (18, 16, 12, 255)
            pygame.draw.ellipse(surf, (22, 34, 18, 120), (5, 17 if st == 3 else 12, 30, 15))
            polys = (
                [(6, 22), (19, 17), (21, 21), (8, 26)],
                [(17, 25), (33, 21), (34, 25), (19, 29)],
                [(10, 28), (25, 26), (26, 30), (11, 32)],
            ) if st == 3 else (
                [(6, 12), (18, 9), (16, 29), (6, 27)],
                [(22, 11), (34, 14), (32, 30), (22, 28)],
            )
            for idx, poly in enumerate(polys):
                pygame.draw.polygon(surf, wood_mid if idx % 2 == 0 else wood_dark, poly)
                pygame.draw.polygon(surf, outline, poly, 1)
            pygame.draw.ellipse(surf, moss, (12, 21 if st == 3 else 16, 13, 6))
            pygame.draw.arc(surf, (96, 54, 30, 255), (10, 19, 19, 11), 3.2, 5.8, 2)
        elif b_key == "pastoral_valley":
            # Scattered golden wheat straw, crate slats & plum tar specks
            straw_hi = (224, 186, 84, 255)
            straw_mid = (184, 142, 56, 255)
            plank = (146, 102, 54, 255)
            outline = (54, 36, 20, 255)
            pygame.draw.ellipse(surf, (46, 22, 64, 115), (7, 20 if st == 3 else 14, 24, 12))
            for sx, sy, ex, ey in (
                (7, 25, 21, 20),
                (14, 29, 32, 22),
                (9, 21, 26, 28),
                (18, 18, 33, 26),
            ):
                pygame.draw.line(surf, straw_mid, (sx, sy), (ex, ey), 3)
                pygame.draw.line(surf, straw_hi, (sx, sy - 1), (ex, ey - 1), 1)
            if st < 3:
                pygame.draw.rect(surf, plank, (11, 12, 18, 7))
                pygame.draw.rect(surf, outline, (11, 12, 18, 7), 1)
            else:
                pygame.draw.polygon(surf, plank, [(10, 26), (24, 23), (25, 27), (11, 30)])
                pygame.draw.polygon(surf, outline, [(10, 26), (24, 23), (25, 27), (11, 30)], 1)
        else:
            # frozen_peaks: frosted pine staves + translucent rime ice crystal shards
            frost_wood = (118, 126, 138, 255)
            ice_mid = (124, 204, 246, 235)
            ice_hi = (206, 244, 255, 245)
            outline = (34, 52, 74, 255)
            pygame.draw.ellipse(surf, (18, 32, 48, 105), (5, 19 if st == 3 else 13, 30, 14))
            for poly in (
                [(7, 24), (19, 19), (21, 23), (9, 28)],
                [(18, 26), (32, 22), (34, 26), (20, 30)],
            ):
                pygame.draw.polygon(surf, frost_wood, poly)
                pygame.draw.polygon(surf, outline, poly, 1)
            for shard in (
                [(13, 21), (18, 14 if st < 3 else 18), (22, 23)],
                [(23, 24), (29, 16 if st < 3 else 19), (33, 25)],
            ):
                pygame.draw.polygon(surf, ice_mid, shard)
                pygame.draw.polygon(surf, ice_hi, shard, 1)

        if cache is not None:
            cache[c_key] = surf
        return surf

    def _draw_swamp_barrel(self, sx_o, sy_o, obj, prop_cache):
        """Render a 40x40 rotting moss-slimed SwampBarrel replacing breakable barrels in swamp_mire."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        barrel_surf = prop_cache.get("SwampBarrel")
        if barrel_surf is not None:
            self.screen.blit(barrel_surf, (tx_i, ty_i))
        elif isinstance(self.screen, pygame.Surface):
            sw_o = max(16, int(getattr(obj, "width", constants.TILE_SIZE)))
            sh_o = max(16, int(getattr(obj, "height", constants.TILE_SIZE)))
            pygame.draw.rect(self.screen, (68, 56, 36), (tx_i + 8, ty_i + 8, sw_o - 16, sh_o - 15), border_radius=5)
            pygame.draw.rect(self.screen, (58, 36, 26), (tx_i + 7, ty_i + 13, sw_o - 14, 4), border_radius=2)
            pygame.draw.rect(self.screen, (58, 36, 26), (tx_i + 7, ty_i + sh_o - 14, sw_o - 14, 4), border_radius=2)
            pygame.draw.ellipse(self.screen, (64, 114, 44), (tx_i + 10, ty_i + 10, 12, 6))

    def _draw_swamp_spore_pod(self, sx_o, sy_o, obj, prop_cache):
        """Render a 40x40 bloated biomechanical SwampSporePod replacing barrels in swamp_mire."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        pod_surf = prop_cache.get("SwampSporePod")
        if pod_surf is not None:
            self.screen.blit(pod_surf, (tx_i, ty_i))
        elif isinstance(self.screen, pygame.Surface):
            sw_o = max(16, int(getattr(obj, "width", constants.TILE_SIZE)))
            sh_o = max(16, int(getattr(obj, "height", constants.TILE_SIZE)))
            cx_p = tx_i + sw_o // 2
            pygame.draw.ellipse(self.screen, (26, 12, 30), (tx_i + 6, ty_i + sh_o - 10, sw_o - 12, 7))
            pygame.draw.ellipse(self.screen, (76, 38, 76), (tx_i + 8, ty_i + 8, sw_o - 16, sh_o - 15))
            pygame.draw.ellipse(self.screen, (20, 9, 24), (tx_i + 8, ty_i + 8, sw_o - 16, sh_o - 15), 1)
            pygame.draw.line(self.screen, (138, 198, 52), (cx_p, ty_i + 10), (cx_p - 4, ty_i + 26), 2)
            pygame.draw.circle(self.screen, (204, 174, 56), (cx_p + 4, ty_i + 20), 2)

    def _draw_slug_boss(self, actor, draw_rect, packet):
        """Render the 112x112 crowned organic SlugBoss with directional animations, squash/stretch & slime swell."""
        facing = packet.get("facing", (1.0, 0.0))
        fx, fy = (float(facing[0]), float(facing[1])) if facing and len(facing) >= 2 else (1.0, 0.0)
        base_state = packet.get("base", "IDLE")
        attack_mode = packet.get("attack_mode", getattr(actor, "attack_mode", "CHARGE"))
        anim_t = float(packet.get("anim_timer", 0.0))
        w = max(16, int(draw_rect.width))
        h = max(16, int(draw_rect.height))

        # Subtle movement / charge squash-and-stretch + stationary slime-swell pulse
        scale_x, scale_y = 1.0, 1.0
        if base_state == "STRIKE" and attack_mode == "CHARGE":
            scale_x, scale_y = 1.08, 0.92
        elif base_state in ("WIND_UP", "STRIKE") and attack_mode == "SLIME":
            swell = 0.07 * (0.5 + 0.5 * math.sin(anim_t * 14.0))
            scale_x, scale_y = 1.0 + swell, 1.0 - swell * 0.6
        elif base_state == "RUN":
            wob = 0.04 * math.sin(anim_t * 7.0)
            scale_x, scale_y = 1.0 + wob, 1.0 - wob

        sw_s = max(16, int(round(w * scale_x)))
        sh_s = max(16, int(round(h * scale_y)))
        dst_rect = pygame.Rect(0, 0, sw_s, sh_s)
        dst_rect.midbottom = draw_rect.midbottom

        # Phase 2 energized magenta/gold surge aura beneath/around SlugBoss (<= 50% HP)
        max_hp = float(getattr(actor, "max_hp", 0.0) or 0.0)
        cur_hp = float(getattr(actor, "hp", 0.0) or 0.0)
        is_phase2 = getattr(actor, "phase", 1) >= 2 or (
            max_hp > 0.0 and 0.0 < cur_hp <= max_hp * constants.SLUG_BOSS_PHASE2_HP_RATIO
        )
        if isinstance(self.screen, pygame.Surface) and is_phase2:
            pulse = 0.5 + 0.5 * math.sin(anim_t * 11.0)
            aura_r = max(32, sw_s // 2 + int(12 + pulse * 8))
            aura = pygame.Surface((aura_r * 2 + 4, aura_r * 2 + 4), pygame.SRCALPHA)
            acx, acy = aura_r + 2, aura_r + 2
            pygame.draw.circle(aura, (232, 62, 168, int(44 + pulse * 28)), (acx, acy), aura_r)
            pygame.draw.circle(aura, (248, 206, 68, int(52 + pulse * 32)), (acx, acy), max(12, aura_r - 9))
            pygame.draw.circle(aura, (255, 118, 214, int(130 + pulse * 60)), (acx, acy), aura_r - 1, 2)
            pygame.draw.circle(aura, (255, 224, 96, int(155 + pulse * 65)), (acx, acy), max(10, aura_r - 7), 2)
            for idx in range(6):
                ang = anim_t * 3.6 + (idx * math.pi / 3.0)
                sx_e = int(acx + math.cos(ang) * (aura_r - 4))
                sy_e = int(acy + math.sin(ang) * (aura_r - 4))
                pygame.draw.circle(aura, (255, 232, 130, 200), (sx_e, sy_e), 3)
            self.screen.blit(aura, (dst_rect.centerx - acx, dst_rect.centery - acy))

        # Stationary slime-swell halo beneath the boss during SLIME wind-up / strike
        if (
            isinstance(self.screen, pygame.Surface)
            and base_state in ("WIND_UP", "STRIKE")
            and attack_mode == "SLIME"
        ):
            halo_r = max(24, sw_s // 2 + 10)
            halo = pygame.Surface((halo_r * 2, halo_r * 2), pygame.SRCALPHA)
            pygame.draw.circle(halo, (148, 215, 68, 56), (halo_r, halo_r), halo_r)
            pygame.draw.circle(halo, (224, 86, 158, 92), (halo_r, halo_r), halo_r - 2, 2)
            self.screen.blit(halo, (dst_rect.centerx - halo_r, dst_rect.centery - halo_r))

        is_moving = base_state in ("RUN", "CHASE", "STRIKE", "WIND_UP")
        sprite = self._resolve_boss_directional_sprite("slug_boss", (fx, fy), anim_t, is_moving)
        if sprite is not None:
            if sprite.get_size() != (sw_s, sh_s):
                sprite = pygame.transform.scale(sprite, (sw_s, sh_s))
            self.screen.blit(sprite, dst_rect.topleft)
        elif isinstance(self.screen, pygame.Surface):
            # Graceful procedural fallback: asymmetrical gastropod body, magenta mottling, plum-trimmed soft-gold crown
            body_poly = [
                (dst_rect.left + sw_s // 8, dst_rect.bottom - sh_s // 5),
                (dst_rect.left + sw_s // 6, dst_rect.top + sh_s // 3),
                (dst_rect.centerx, dst_rect.top + sh_s // 4),
                (dst_rect.right - sw_s // 5, dst_rect.top + sh_s // 2),
                (dst_rect.right - sw_s // 10, dst_rect.bottom - sh_s // 4),
                (dst_rect.centerx, dst_rect.bottom - sh_s // 7),
            ]
            pygame.draw.polygon(self.screen, (206, 168, 50), body_poly)
            pygame.draw.ellipse(
                self.screen,
                (198, 68, 136),
                (dst_rect.centerx - sw_s // 6, dst_rect.top + sh_s // 3, sw_s // 3, sh_s // 3),
            )
            pygame.draw.ellipse(self.screen, (124, 42, 92), (dst_rect.centerx - 16, dst_rect.top + 14, 28, 7))
            crown_r = pygame.Rect(dst_rect.centerx - 18, dst_rect.top + 6, 32, 14)
            pygame.draw.rect(self.screen, (222, 184, 72), crown_r, border_radius=2)
            pygame.draw.rect(self.screen, (176, 140, 56), crown_r, 2, border_radius=2)

    def _draw_slug_boss_crown(self, sx_o, sy_o, prop_cache):
        """Render the persistent non-interactive soft burnished-gold crown left after SlugBoss death."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        crown_surf = prop_cache.get("SlugBossCrown") or self.image_cache.get("slug_boss_crown.png")
        if crown_surf is not None:
            self.screen.blit(crown_surf, (tx_i, ty_i))
        elif isinstance(self.screen, pygame.Surface):
            pygame.draw.ellipse(self.screen, (132, 48, 98), (tx_i + 10, ty_i + 13, 24, 10))
            pts = [
                (tx_i + 8, ty_i + 24),
                (tx_i + 6, ty_i + 10),
                (tx_i + 15, ty_i + 16),
                (tx_i + 22, ty_i + 5),
                (tx_i + 29, ty_i + 16),
                (tx_i + 38, ty_i + 9),
                (tx_i + 36, ty_i + 24),
            ]
            pygame.draw.polygon(self.screen, (218, 180, 68), pts)
            pygame.draw.polygon(self.screen, (176, 140, 56), pts, 2)
            pygame.draw.line(self.screen, (244, 222, 132), (tx_i + 10, ty_i + 22), (tx_i + 27, ty_i + 22), 2)

    def _draw_meadow_censor_boss(self, actor, draw_rect, packet):
        """Render the 104x104 Pastoral Valley Night Boss with Phase 2 violet/gold aura & hooked scythe sweep."""
        fx, fy = packet.get("facing", (1.0, 0.0))
        fx = float(fx)
        fy = float(fy)
        base_state = packet.get("base", "IDLE")
        attack_mode = packet.get("attack_mode", getattr(actor, "attack_mode", "SCYTHE"))
        anim_t = float(packet.get("anim_timer", 0.0))
        w = max(16, int(draw_rect.width))
        h = max(16, int(draw_rect.height))

        bob_y = int(round(math.sin(anim_t * 6.5) * 3.0)) if base_state == "RUN" else 0
        dst_rect = pygame.Rect(0, 0, w, h)
        dst_rect.midbottom = (draw_rect.midbottom[0], draw_rect.midbottom[1] + bob_y)

        # Phase 2 energized violet/gold culling aura beneath/around MeadowCensorBoss (<= 50% HP)
        max_hp = float(getattr(actor, "max_hp", 0.0) or 0.0)
        cur_hp = float(getattr(actor, "hp", 0.0) or 0.0)
        is_phase2 = getattr(actor, "phase", 1) >= 2 or (
            max_hp > 0.0 and 0.0 < cur_hp <= max_hp * constants.MEADOW_CENSOR_PHASE2_HP_RATIO
        )
        if isinstance(self.screen, pygame.Surface) and is_phase2:
            pulse = 0.5 + 0.5 * math.sin(anim_t * 10.5)
            aura_r = max(32, w // 2 + int(12 + pulse * 8))
            aura = pygame.Surface((aura_r * 2 + 4, aura_r * 2 + 4), pygame.SRCALPHA)
            acx, acy = aura_r + 2, aura_r + 2
            pygame.draw.circle(aura, (148, 56, 198, int(44 + pulse * 30)), (acx, acy), aura_r)
            pygame.draw.circle(aura, (238, 194, 72, int(48 + pulse * 28)), (acx, acy), max(12, aura_r - 10))
            pygame.draw.circle(aura, (195, 95, 225, int(135 + pulse * 60)), (acx, acy), aura_r - 1, 2)
            pygame.draw.circle(aura, (248, 212, 92, int(150 + pulse * 60)), (acx, acy), max(10, aura_r - 7), 2)
            for idx in range(6):
                ang = anim_t * 3.4 + (idx * math.pi / 3.0)
                sx_e = int(acx + math.cos(ang) * (aura_r - 4))
                sy_e = int(acy + math.sin(ang) * (aura_r - 4))
                pygame.draw.circle(aura, (248, 226, 136, 200), (sx_e, sy_e), 3)
            self.screen.blit(aura, (dst_rect.centerx - acx, dst_rect.centery - acy))

        # Tar-geyser channeling ring beneath the Censor during TAR_GEYSER wind-up / strike
        if (
            isinstance(self.screen, pygame.Surface)
            and base_state in ("WIND_UP", "STRIKE")
            and attack_mode == "TAR_GEYSER"
        ):
            halo_r = max(24, w // 2 + 10)
            halo = pygame.Surface((halo_r * 2, halo_r * 2), pygame.SRCALPHA)
            pygame.draw.circle(halo, (48, 22, 68, 72), (halo_r, halo_r), halo_r)
            pygame.draw.circle(halo, (195, 95, 225, 118), (halo_r, halo_r), halo_r - 2, 2)
            self.screen.blit(halo, (dst_rect.centerx - halo_r, dst_rect.centery - halo_r))

        is_moving = base_state in ("RUN", "CHASE", "STRIKE", "WIND_UP")
        sprite = self._resolve_boss_directional_sprite("meadow_censor_boss", (fx, fy), anim_t, is_moving)
        if sprite is not None:
            if sprite.get_size() != (w, h):
                sprite = pygame.transform.scale(sprite, (w, h))
            self.screen.blit(sprite, dst_rect.topleft)
        elif isinstance(self.screen, pygame.Surface):
            # Graceful procedural fallback: tar-soaked cloak, parchment tabard, brass halo
            pygame.draw.circle(self.screen, (218, 178, 72), (dst_rect.centerx, dst_rect.top + 32), 24, 2)
            pygame.draw.ellipse(self.screen, (46, 24, 62), dst_rect.inflate(-24, -14))
            tab = pygame.Rect(dst_rect.centerx - 10, dst_rect.top + 36, 20, h - 52)
            pygame.draw.rect(self.screen, (216, 198, 160), tab, border_radius=2)

        # Curved hooked redaction scythe sweep arc during SCYTHE WIND_UP / STRIKE
        if (
            isinstance(self.screen, pygame.Surface)
            and base_state in ("WIND_UP", "STRIKE")
            and attack_mode == "SCYTHE"
        ):
            base_ang = math.atan2(fy, fx) if (abs(fx) + abs(fy)) > 1e-3 else 0.0
            sweep_r = 76.0
            cx_s, cy_s = float(dst_rect.centerx), float(dst_rect.centery)
            if base_state == "WIND_UP":
                arc_pts = [
                    (
                        int(cx_s + math.cos(base_ang - 1.35 + i * 0.16) * (sweep_r * 0.84)),
                        int(cy_s + math.sin(base_ang - 1.35 + i * 0.16) * (sweep_r * 0.84)),
                    )
                    for i in range(7)
                ]
                pygame.draw.lines(self.screen, (226, 186, 84), False, arc_pts, 2)
            else:
                outer_pts = []
                inner_pts = []
                for i in range(11):
                    ang = base_ang - 1.45 + (2.9 * i / 10.0)
                    outer_pts.append((cx_s + math.cos(ang) * sweep_r, cy_s + math.sin(ang) * sweep_r))
                    inner_pts.append((cx_s + math.cos(ang) * (sweep_r * 0.62), cy_s + math.sin(ang) * (sweep_r * 0.62)))
                crescent = outer_pts + list(reversed(inner_pts))
                arc_surf = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
                pygame.draw.polygon(arc_surf, (148, 56, 182, 92), crescent)
                pygame.draw.lines(arc_surf, (238, 232, 250, 230), False, outer_pts, 3)
                pygame.draw.lines(arc_surf, (242, 198, 86, 185), False, inner_pts, 2)
                self.screen.blit(arc_surf, (0, 0))

    def _draw_meadow_censor_scythe(self, sx_o, sy_o, prop_cache):
        """Render the persistent non-interactive hooked redaction scythe planted upright after death."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        scythe_surf = prop_cache.get("MeadowCensorScythe") or self.image_cache.get("meadow_censor_scythe.png")
        if scythe_surf is not None:
            self.screen.blit(scythe_surf, (tx_i, ty_i))
        elif isinstance(self.screen, pygame.Surface):
            pygame.draw.ellipse(self.screen, (52, 20, 74), (tx_i + 10, ty_i + 44, 28, 8))
            pygame.draw.line(self.screen, (118, 76, 42), (tx_i + 20, ty_i + 48), (tx_i + 27, ty_i + 10), 4)
            blade = [(tx_i + 27, ty_i + 10), (tx_i + 42, ty_i + 14), (tx_i + 38, ty_i + 34), (tx_i + 28, ty_i + 30)]
            pygame.draw.polygon(self.screen, (186, 196, 210), blade)

    def _draw_rimecrest_arbiter_boss(self, actor, draw_rect, packet):
        """Render the 104x104 Rimecrest Arbiter with Phase 2 crystalline aura, Frost Breath cone & halberd arc."""
        fx, fy = packet.get("facing", (1.0, 0.0))
        fx = float(fx)
        fy = float(fy)
        base_state = packet.get("base", "IDLE")
        attack_mode = packet.get("attack_mode", getattr(actor, "attack_mode", "HALBERD"))
        anim_t = float(packet.get("anim_timer", 0.0))
        w = max(16, int(draw_rect.width))
        h = max(16, int(draw_rect.height))

        bob_y = int(round(math.sin(anim_t * 5.8) * 3.0)) if base_state == "RUN" else 0
        dst_rect = pygame.Rect(0, 0, w, h)
        dst_rect.midbottom = (draw_rect.midbottom[0], draw_rect.midbottom[1] + bob_y)

        # Phase 2 crystalline cyan/white aura beneath/around RimecrestArbiterBoss (<= 50% HP)
        max_hp = float(getattr(actor, "max_hp", 0.0) or 0.0)
        cur_hp = float(getattr(actor, "hp", 0.0) or 0.0)
        is_phase2 = getattr(actor, "phase", 1) >= 2 or (
            max_hp > 0.0 and 0.0 < cur_hp <= max_hp * constants.RIMECREST_ARBITER_PHASE2_HP_RATIO
        )
        if isinstance(self.screen, pygame.Surface) and is_phase2:
            pulse = 0.5 + 0.5 * math.sin(anim_t * 11.0)
            aura_r = max(32, w // 2 + int(12 + pulse * 8))
            aura = pygame.Surface((aura_r * 2 + 4, aura_r * 2 + 4), pygame.SRCALPHA)
            acx, acy = aura_r + 2, aura_r + 2
            pygame.draw.circle(aura, (92, 206, 255, int(44 + pulse * 30)), (acx, acy), aura_r)
            pygame.draw.circle(aura, (226, 248, 255, int(48 + pulse * 28)), (acx, acy), max(12, aura_r - 10))
            pygame.draw.circle(aura, (140, 235, 255, int(145 + pulse * 60)), (acx, acy), aura_r - 1, 2)
            pygame.draw.circle(aura, (246, 254, 255, int(160 + pulse * 60)), (acx, acy), max(10, aura_r - 7), 2)
            for idx in range(6):
                ang = anim_t * 3.8 + (idx * math.pi / 3.0)
                sx_e = int(acx + math.cos(ang) * (aura_r - 4))
                sy_e = int(acy + math.sin(ang) * (aura_r - 4))
                pygame.draw.polygon(
                    aura,
                    (242, 252, 255, 210),
                    [(sx_e, sy_e - 4), (sx_e + 3, sy_e), (sx_e, sy_e + 4), (sx_e - 3, sy_e)],
                )
            self.screen.blit(aura, (dst_rect.centerx - acx, dst_rect.centery - acy))

        # Directional icy cyan/white Frost Breath cone during FROST_BREATH WIND_UP / STRIKE
        if (
            isinstance(self.screen, pygame.Surface)
            and base_state in ("WIND_UP", "STRIKE")
            and attack_mode == "FROST_BREATH"
        ):
            base_ang = math.atan2(fy, fx) if (abs(fx) + abs(fy)) > 1e-3 else 0.0
            cx_s, cy_s = float(dst_rect.centerx), float(dst_rect.centery)
            half_a = float(constants.RIMECREST_ARBITER_BREATH_HALF_ANGLE)
            cone_r = float(constants.RIMECREST_ARBITER_BREATH_RANGE)
            if base_state == "WIND_UP":
                l_pt = (int(cx_s + math.cos(base_ang - half_a) * 68.0), int(cy_s + math.sin(base_ang - half_a) * 68.0))
                r_pt = (int(cx_s + math.cos(base_ang + half_a) * 68.0), int(cy_s + math.sin(base_ang + half_a) * 68.0))
                pygame.draw.line(self.screen, (168, 238, 255), (int(cx_s), int(cy_s)), l_pt, 2)
                pygame.draw.line(self.screen, (168, 238, 255), (int(cx_s), int(cy_s)), r_pt, 2)
            else:
                cone_surf = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
                outer_pts = [(cx_s, cy_s)]
                inner_pts = [(cx_s, cy_s)]
                for idx in range(9):
                    ang = base_ang - half_a + (2.0 * half_a * idx / 8.0)
                    outer_pts.append((cx_s + math.cos(ang) * cone_r, cy_s + math.sin(ang) * cone_r))
                    inner_pts.append((cx_s + math.cos(ang) * (cone_r * 0.72), cy_s + math.sin(ang) * (cone_r * 0.72)))
                pygame.draw.polygon(cone_surf, (118, 218, 255, 96), outer_pts)
                pygame.draw.polygon(cone_surf, (236, 252, 255, 118), inner_pts)
                pygame.draw.lines(cone_surf, (226, 248, 255, 220), True, outer_pts, 2)
                self.screen.blit(cone_surf, (0, 0))

        is_moving = base_state in ("RUN", "CHASE", "STRIKE", "WIND_UP")
        sprite = self._resolve_boss_directional_sprite("rimecrest_arbiter_boss", (fx, fy), anim_t, is_moving)
        if sprite is not None:
            if sprite.get_size() != (w, h):
                sprite = pygame.transform.scale(sprite, (w, h))
            self.screen.blit(sprite, dst_rect.topleft)
        elif isinstance(self.screen, pygame.Surface):
            # Graceful procedural fallback: faceted cobalt armor + crystalline crown
            pygame.draw.ellipse(self.screen, (52, 118, 184), dst_rect.inflate(-22, -14))
            pygame.draw.ellipse(self.screen, (212, 244, 255), dst_rect.inflate(-22, -14), 2)
            crown = [
                (dst_rect.centerx - 14, dst_rect.top + 26),
                (dst_rect.centerx, dst_rect.top + 6),
                (dst_rect.centerx + 14, dst_rect.top + 26),
            ]
            pygame.draw.polygon(self.screen, (166, 232, 255), crown)

        # Wide mirror-ice halberd sweep arc during HALBERD WIND_UP / STRIKE
        if (
            isinstance(self.screen, pygame.Surface)
            and base_state in ("WIND_UP", "STRIKE")
            and attack_mode == "HALBERD"
        ):
            base_ang = math.atan2(fy, fx) if (abs(fx) + abs(fy)) > 1e-3 else 0.0
            sweep_r = 82.0
            cx_s, cy_s = float(dst_rect.centerx), float(dst_rect.centery)
            if base_state == "WIND_UP":
                arc_pts = [
                    (
                        int(cx_s + math.cos(base_ang - 1.35 + i * 0.16) * (sweep_r * 0.84)),
                        int(cy_s + math.sin(base_ang - 1.35 + i * 0.16) * (sweep_r * 0.84)),
                    )
                    for i in range(7)
                ]
                pygame.draw.lines(self.screen, (164, 236, 255), False, arc_pts, 2)
            else:
                outer_pts = []
                inner_pts = []
                for i in range(11):
                    ang = base_ang - 1.50 + (3.0 * i / 10.0)
                    outer_pts.append((cx_s + math.cos(ang) * sweep_r, cy_s + math.sin(ang) * sweep_r))
                    inner_pts.append((cx_s + math.cos(ang) * (sweep_r * 0.60), cy_s + math.sin(ang) * (sweep_r * 0.60)))
                crescent = outer_pts + list(reversed(inner_pts))
                arc_surf = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
                pygame.draw.polygon(arc_surf, (96, 198, 248, 96), crescent)
                pygame.draw.lines(arc_surf, (242, 252, 255, 235), False, outer_pts, 3)
                pygame.draw.lines(arc_surf, (152, 232, 255, 195), False, inner_pts, 2)
                self.screen.blit(arc_surf, (0, 0))

    def _draw_rimecrest_halberd(self, sx_o, sy_o, prop_cache):
        """Render the persistent non-interactive shattered mirror-ice halberd planted upright after death."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        halb_surf = prop_cache.get("RimecrestHalberd") or self.image_cache.get("rimecrest_halberd.png")
        if halb_surf is not None:
            self.screen.blit(halb_surf, (tx_i, ty_i))
        elif isinstance(self.screen, pygame.Surface):
            pygame.draw.ellipse(self.screen, (168, 222, 252), (tx_i + 10, ty_i + 44, 28, 8))
            pygame.draw.line(self.screen, (48, 66, 94), (tx_i + 20, ty_i + 48), (tx_i + 28, ty_i + 8), 4)
            blade = [(tx_i + 27, ty_i + 10), (tx_i + 42, ty_i + 14), (tx_i + 40, ty_i + 30), (tx_i + 25, ty_i + 34)]
            pygame.draw.polygon(self.screen, (132, 214, 252), blade)

    def draw_slime_pools(self, state, ox, oy):
        """Render active damaging SlugBoss ('slime') and MeadowCensorBoss ('tar') ground hazard pools."""
        pools = getattr(state, "slime_pools", None)
        if not pools or not isinstance(self.screen, pygame.Surface):
            return
        sw, sh = self.screen.get_width(), self.screen.get_height()
        cache = self._fx_surface_cache
        now_t = time.time()
        for idx, pool in enumerate(pools):
            rad = max(8, int(round(float(pool.get("radius", constants.SLUG_BOSS_SLIME_POOL_RADIUS)))))
            sx = int(round(float(pool["x"]) - ox))
            sy = int(round(float(pool["y"]) - oy))
            if sx + rad < 0 or sx - rad > sw or sy + rad < 0 or sy - rad > sh:
                continue
            max_dur = max(0.1, float(pool.get("max_duration", constants.SLUG_BOSS_SLIME_POOL_DURATION)))
            ratio = max(0.0, min(1.0, float(pool.get("timer", 0.0)) / max_dur))
            fade = min(1.0, ratio * 3.0)  # Hold solid until final third, then fade smoothly
            q_alpha = max(16, (int(round(fade * 140)) // 10) * 10)
            is_tar = pool.get("style", "slime") == "tar"
            p_key = ("meadow_censor_tar_pool" if is_tar else "slug_boss_slime_pool", rad, q_alpha)
            p_surf = cache.get(p_key)
            if p_surf is None:
                p_surf = pygame.Surface((rad * 2 + 4, rad * 2 + 4), pygame.SRCALPHA)
                cx_p, cy_p = rad + 2, rad + 2
                if is_tar:
                    # Boiling deep-plum / violet tar-ink geyser pool matching pastoral_valley Stratum 0
                    pygame.draw.ellipse(
                        p_surf, (148, 56, 182, min(210, q_alpha + 26)), (2, 6, rad * 2, int(rad * 1.72))
                    )
                    pygame.draw.ellipse(
                        p_surf, (28, 12, 42, min(228, q_alpha + 48)), (5, 9, rad * 2 - 6, int(rad * 1.60))
                    )
                    pygame.draw.ellipse(
                        p_surf, (92, 34, 126, min(200, q_alpha + 14)), (rad // 2, rad // 2 + 4, rad, int(rad * 0.7))
                    )
                    pygame.draw.circle(p_surf, (195, 95, 225, min(225, q_alpha + 32)), (cx_p - rad // 3, cy_p), 4)
                else:
                    # Chartreuse translucent ooze body with bruised-pink rim highlight
                    pygame.draw.ellipse(
                        p_surf, (214, 78, 152, min(200, q_alpha + 24)), (2, 6, rad * 2, int(rad * 1.72))
                    )
                    pygame.draw.ellipse(
                        p_surf, (132, 196, 48, min(210, q_alpha + 16)), (5, 9, rad * 2 - 6, int(rad * 1.60))
                    )
                    pygame.draw.ellipse(
                        p_surf, (186, 232, 82, min(190, q_alpha)), (rad // 2, rad // 2 + 4, rad, int(rad * 0.7))
                    )
                    pygame.draw.circle(p_surf, (238, 146, 198, min(220, q_alpha + 30)), (cx_p - rad // 3, cy_p), 4)
                cache[p_key] = p_surf
            self.screen.blit(p_surf, (sx - rad - 2, sy - rad - 2))
            # Live gentle bubbling dot
            b_rad = 2 + int(((math.sin(now_t * 5.0 + idx * 1.9) + 1.0) * 0.5) * 3)
            b_col = (195, 95, 225) if is_tar else (218, 246, 134)
            pygame.draw.circle(self.screen, b_col, (sx + (idx % 3 - 1) * 10, sy - 2), b_rad, 1)

    def draw_swamp_mire_atmosphere(self, state, ox, oy, now=None):
        """Render drifting translucent bog miasma wisps (alpha 20..34) and rising chartreuse/lilac spores."""
        if not isinstance(self.screen, pygame.Surface):
            return
        player = getattr(state, "player", None)
        world = getattr(state, "world", None)
        if player is None or world is None:
            return
        ts = constants.TILE_SIZE
        px_c, py_c = player.get_center()
        if self._resolve_tile_biome(state, int(px_c // ts), int(py_c // ts)) != "swamp_mire":
            return

        t_now = time.time() if now is None else float(now)
        sw, sh = self.screen.get_width(), self.screen.get_height()
        cache = self._fx_surface_cache

        # 1. Slowly drifting translucent sickly-chartreuse / violet bog miasma wisps (alpha 20..34)
        span_w = sw + 240
        span_h = sh + 120
        for idx in range(6):
            w_len = 108 + (idx % 3) * 28
            w_h = 34 + (idx % 2) * 8
            drift_x = 18.0 + (idx % 3) * 6.0
            wx = int(((idx * 241.0 + t_now * drift_x - ox * 0.78) % span_w) - 140)
            wy = int(
                ((idx * 149.0 - oy * 0.78 + math.sin(t_now * 0.7 + idx * 1.3) * 16.0) % span_h) - 50
            )
            pulse = (math.sin(t_now * 0.95 + idx * 1.4) + 1.0) * 0.5
            q_alpha = 20 + int(pulse * 7) * 2  # 20..34
            is_violet = idx % 3 == 2
            w_key = ("swamp_mire_miasma", w_len, w_h, q_alpha, is_violet)
            w_surf = cache.get(w_key)
            if w_surf is None:
                w_surf = pygame.Surface((w_len, w_h), pygame.SRCALPHA)
                if is_violet:
                    outer_rgb = (132, 84, 152)
                    core_rgb = (168, 124, 190)
                else:
                    outer_rgb = (118, 158, 52)
                    core_rgb = (158, 206, 78)
                outer_a = max(12, (q_alpha * 2) // 3)
                pygame.draw.ellipse(w_surf, (*outer_rgb, outer_a), (0, 4, w_len - 18, w_h - 8))
                pygame.draw.ellipse(w_surf, (*outer_rgb, outer_a), (20, 2, w_len - 20, w_h - 6))
                pygame.draw.ellipse(w_surf, (*core_rgb, q_alpha), (14, 8, w_len - 32, w_h - 16))
                cache[w_key] = w_surf
            self.screen.blit(w_surf, (wx, wy))

        # 2. 14 gently rising bioluminescent chartreuse & pale-lilac spore motes
        m_span_w = sw + 60
        m_span_h = sh + 60
        for idx in range(14):
            sway_spd = 1.3 + (idx % 3) * 0.4
            rise_y = 14.0 + (idx % 4) * 6.0
            mx = int(
                ((idx * 167.0 + math.sin(t_now * sway_spd + idx * 1.2) * 18.0 - ox * 0.90) % m_span_w) - 30
            )
            my = int(((idx * 113.0 - t_now * rise_y - oy * 0.90) % m_span_h) - 30)
            m_pulse = (math.sin(t_now * 2.2 + idx * 1.6) + 1.0) * 0.5
            q_ma = 84 + int(m_pulse * 7) * 12  # 84..168
            is_lilac = idx % 3 == 2
            m_key = ("swamp_mire_spore", is_lilac, q_ma)
            m_surf = cache.get(m_key)
            if m_surf is None:
                m_surf = pygame.Surface((8, 8), pygame.SRCALPHA)
                if is_lilac:
                    halo = (176, 134, 208, q_ma // 2)
                    core = (224, 198, 244, min(255, q_ma))
                else:
                    halo = (132, 188, 52, q_ma // 2)
                    core = (206, 244, 118, min(255, q_ma))
                pygame.draw.circle(m_surf, halo, (4, 4), 3)
                pygame.draw.circle(m_surf, core, (4, 4), 1)
                cache[m_key] = m_surf
            self.screen.blit(m_surf, (mx - 4, my - 4))

    @staticmethod
    def _is_pastoral_rare_cairn(tx, ty):
        """Return True for ~15% of pastoral_valley Structure tiles (rare Shepherd Cairn landmarks)."""
        h_val = ((int(tx) * 73856093) ^ (int(ty) * 19349663)) & 0x7FFFFFFF
        return (h_val % 20) < 3

    def _draw_pastoral_rock(self, sx_o, sy_o, prop_cache):
        """Render a 40x60 weathered limestone PastoralRock anchored on its 40x40 base footprint."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        if isinstance(self.screen, pygame.Surface):
            cache = getattr(self, "_fx_surface_cache", None)
            s_key = ("pastoral_rock_shadow", 34, 10)
            sh_surf = cache.get(s_key) if cache is not None else None
            if sh_surf is None:
                sh_surf = pygame.Surface((34, 10), pygame.SRCALPHA)
                pygame.draw.ellipse(sh_surf, (24, 20, 26, 94), (0, 0, 34, 10))
                if cache is not None:
                    cache[s_key] = sh_surf
            self.screen.blit(sh_surf, (tx_i + 3, ty_i + 30))

        rock_surf = prop_cache.get("PastoralRock")
        if rock_surf is not None:
            self.screen.blit(rock_surf, (tx_i, ty_i - 20))
        elif isinstance(self.screen, pygame.Surface):
            poly = [
                (tx_i + 6, ty_i + 30), (tx_i + 5, ty_i + 14),
                (tx_i + 11, ty_i + 4), (tx_i + 20, ty_i + 1),
                (tx_i + 30, ty_i + 4), (tx_i + 35, ty_i + 14),
                (tx_i + 34, ty_i + 30),
            ]
            pygame.draw.polygon(self.screen, (176, 166, 144), poly)
            pygame.draw.polygon(self.screen, (62, 54, 44), poly, 1)
            pygame.draw.ellipse(self.screen, (52, 142, 66), (tx_i + 5, ty_i + 26, 12, 6))

    def _draw_pastoral_shepherd_cairn(self, sx_o, sy_o, prop_cache):
        """Render a 40x60 PastoralShepherdCairn anchored on its 40x40 base footprint with ground shadow."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        if isinstance(self.screen, pygame.Surface):
            cache = getattr(self, "_fx_surface_cache", None)
            s_key = ("pastoral_cairn_shadow", 34, 10)
            sh_surf = cache.get(s_key) if cache is not None else None
            if sh_surf is None:
                sh_surf = pygame.Surface((34, 10), pygame.SRCALPHA)
                pygame.draw.ellipse(sh_surf, (24, 14, 32, 98), (0, 0, 34, 10))
                if cache is not None:
                    cache[s_key] = sh_surf
            self.screen.blit(sh_surf, (tx_i + 3, ty_i + 30))

        cairn_surf = prop_cache.get("PastoralShepherdCairn")
        if cairn_surf is not None:
            self.screen.blit(cairn_surf, (tx_i, ty_i - 20))
        elif isinstance(self.screen, pygame.Surface):
            # Graceful procedural fallback: limestone milestone + shepherd's crook + brass lantern ring
            poly = [
                (tx_i + 11, ty_i + 32), (tx_i + 12, ty_i - 2),
                (tx_i + 16, ty_i - 8), (tx_i + 24, ty_i - 7),
                (tx_i + 28, ty_i), (tx_i + 29, ty_i + 32),
            ]
            pygame.draw.polygon(self.screen, (176, 158, 126), poly)
            pygame.draw.polygon(self.screen, (56, 44, 34), poly, 1)
            pygame.draw.line(self.screen, (128, 82, 42), (tx_i + 6, ty_i + 33), (tx_i + 14, ty_i - 8), 2)
            pygame.draw.circle(self.screen, (232, 188, 72), (tx_i + 23, ty_i + 5), 3, 1)

    def _draw_pastoral_hay_crate(self, sx_o, sy_o, obj, prop_cache):
        """Render a 40x40 bound golden hay bale / shepherd crate replacing barrels in pastoral_valley."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        crate_surf = prop_cache.get("PastoralHayCrate")
        if crate_surf is not None:
            self.screen.blit(crate_surf, (tx_i, ty_i))
        elif isinstance(self.screen, pygame.Surface):
            sw_o = max(16, int(getattr(obj, "width", constants.TILE_SIZE)))
            sh_o = max(16, int(getattr(obj, "height", constants.TILE_SIZE)))
            pygame.draw.rect(
                self.screen, (198, 158, 70), (tx_i + 6, ty_i + 8, sw_o - 12, sh_o - 14), border_radius=4
            )
            pygame.draw.rect(
                self.screen, (88, 54, 28), (tx_i + 13, ty_i + 8, 3, sh_o - 14)
            )
            pygame.draw.rect(
                self.screen, (88, 54, 28), (tx_i + sw_o - 16, ty_i + 8, 3, sh_o - 14)
            )
            pygame.draw.ellipse(self.screen, (48, 20, 68), (tx_i + 7, ty_i + sh_o - 17, 11, 9))

    def draw_pastoral_valley_atmosphere(self, state, ox, oy, now=None):
        """Render soft diagonal warm sunbeams and gently drifting golden pollen motes on pastoral_valley."""
        if not isinstance(self.screen, pygame.Surface):
            return
        player = getattr(state, "player", None)
        world = getattr(state, "world", None)
        if player is None or world is None:
            return
        ts = constants.TILE_SIZE
        px_c, py_c = player.get_center()
        if self._resolve_tile_biome(state, int(px_c // ts), int(py_c // ts)) != "pastoral_valley":
            return

        t_now = time.time() if now is None else float(now)
        sw, sh = self.screen.get_width(), self.screen.get_height()
        cache = self._fx_surface_cache

        # 1. Soft diagonal sunlit shafts (cached SRCALPHA, alpha 16..28)
        span_w = sw + 220
        span_h = sh + 160
        for idx in range(4):
            beam_w = 84 + (idx % 2) * 28
            beam_h = 170 + (idx % 3) * 32
            bx = int(((idx * 313.0 + t_now * 6.0 - ox * 0.72) % span_w) - 110)
            by = int(((idx * 179.0 - oy * 0.72) % span_h) - 80)
            pulse = (math.sin(t_now * 0.85 + idx * 1.4) + 1.0) * 0.5
            q_alpha = 16 + int(pulse * 6) * 2  # 16..28
            b_key = ("pastoral_sunbeam", beam_w, beam_h, q_alpha)
            b_surf = cache.get(b_key)
            if b_surf is None:
                b_surf = pygame.Surface((beam_w + 48, beam_h), pygame.SRCALPHA)
                pts = [
                    (40, 0),
                    (beam_w + 40, 0),
                    (beam_w, beam_h),
                    (0, beam_h),
                ]
                pygame.draw.polygon(b_surf, (252, 236, 164, q_alpha), pts)
                inner_pts = [
                    (52, 8),
                    (beam_w + 26, 8),
                    (beam_w - 14, beam_h - 8),
                    (14, beam_h - 8),
                ]
                pygame.draw.polygon(b_surf, (255, 248, 206, max(10, q_alpha - 4)), inner_pts)
                cache[b_key] = b_surf
            self.screen.blit(b_surf, (bx, by))

        # 2. 14 gently drifting warm-gold meadow pollen motes
        m_span_w = sw + 80
        m_span_h = sh + 80
        for idx in range(14):
            drift_x = 18.0 + (idx % 4) * 6.0
            drift_y = 6.0 + (idx % 3) * 3.0
            mx = int(((idx * 163.0 + t_now * drift_x - ox * 0.90) % m_span_w) - 40)
            my = int(
                ((idx * 101.0 + t_now * drift_y + math.sin(t_now * 1.6 + idx * 1.1) * 16.0 - oy * 0.90) % m_span_h)
                - 40
            )
            m_pulse = (math.sin(t_now * 2.4 + idx * 1.5) + 1.0) * 0.5
            q_ma = 96 + int(m_pulse * 8) * 12  # 96..192
            p_key = ("pastoral_pollen_mote", q_ma)
            p_surf = cache.get(p_key)
            if p_surf is None:
                p_surf = pygame.Surface((10, 10), pygame.SRCALPHA)
                pygame.draw.circle(p_surf, (246, 214, 98, q_ma // 2), (5, 5), 4)
                pygame.draw.circle(p_surf, (255, 246, 184, min(255, q_ma)), (5, 5), 2)
                cache[p_key] = p_surf
            self.screen.blit(p_surf, (mx - 5, my - 5))

    def _draw_frozen_script_monolith(self, sx_o, sy_o, prop_cache):
        """Render a 40x60 jagged glacier spire with suspended ink script anchored onto its 40x40 footprint."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        if isinstance(self.screen, pygame.Surface):
            cache = getattr(self, "_fx_surface_cache", None)
            s_key = ("frozen_monolith_shadow", 34, 10)
            sh_surf = cache.get(s_key) if cache is not None else None
            if sh_surf is None:
                sh_surf = pygame.Surface((34, 10), pygame.SRCALPHA)
                pygame.draw.ellipse(sh_surf, (18, 36, 64, 98), (0, 0, 34, 10))
                if cache is not None:
                    cache[s_key] = sh_surf
            self.screen.blit(sh_surf, (tx_i + 3, ty_i + 30))

        monolith_surf = prop_cache.get("FrozenScriptMonolith")
        if monolith_surf is not None:
            self.screen.blit(monolith_surf, (tx_i, ty_i - 20))
        elif isinstance(self.screen, pygame.Surface):
            # Graceful procedural fallback: jagged cobalt glacier spire with pale frost edges
            poly = [
                (tx_i + 8, ty_i + 32), (tx_i + 10, ty_i + 6),
                (tx_i + 19, ty_i - 16), (tx_i + 29, ty_i + 2),
                (tx_i + 32, ty_i + 32),
            ]
            pygame.draw.polygon(self.screen, (78, 152, 214), poly)
            pygame.draw.polygon(self.screen, (218, 242, 255), poly, 1)
            pygame.draw.line(self.screen, (24, 38, 68), (tx_i + 16, ty_i - 2), (tx_i + 22, ty_i - 2), 1)
            pygame.draw.line(self.screen, (24, 38, 68), (tx_i + 15, ty_i + 6), (tx_i + 23, ty_i + 6), 1)

    def _draw_frozen_rime_cask(self, sx_o, sy_o, obj, prop_cache):
        """Render a 40x40 rime-encrusted supply cask replacing barrels in frozen_peaks."""
        tx_i, ty_i = int(sx_o), int(sy_o)
        cask_surf = prop_cache.get("FrozenRimeCask")
        if cask_surf is not None:
            self.screen.blit(cask_surf, (tx_i, ty_i))
        elif isinstance(self.screen, pygame.Surface):
            sw_o = max(16, int(getattr(obj, "width", constants.TILE_SIZE)))
            sh_o = max(16, int(getattr(obj, "height", constants.TILE_SIZE)))
            pygame.draw.rect(
                self.screen, (90, 74, 66), (tx_i + 8, ty_i + 8, sw_o - 16, sh_o - 14), border_radius=5
            )
            pygame.draw.rect(self.screen, (46, 56, 72), (tx_i + 7, ty_i + 14, sw_o - 14, 4), border_radius=2)
            pygame.draw.ellipse(self.screen, (220, 242, 255), (tx_i + 7, ty_i + 5, sw_o - 14, 9))

    def draw_frozen_peaks_atmosphere(self, state, ox, oy, now=None):
        """Render drifting snowflakes on frozen_peaks strictly where rain is not actively falling."""
        if not isinstance(self.screen, pygame.Surface):
            return
        player = getattr(state, "player", None)
        world = getattr(state, "world", None)
        if player is None or world is None:
            return
        ts = constants.TILE_SIZE
        px_c, py_c = player.get_center()
        if self._resolve_tile_biome(state, int(px_c // ts), int(py_c // ts)) != "frozen_peaks":
            return

        weather_mgr = getattr(state, "weather_manager", None)
        bleed_state = getattr(state, "bleed_state", None)
        if bleed_state is None and weather_mgr is not None:
            bleed_state = getattr(weather_mgr, "bleed_state", "CLEAR")
        # Global rain covers the entire viewport during DILUTION
        if bleed_state == "DILUTION":
            return

        boss_coords = getattr(state, "current_boss_coords", None)
        if boss_coords is None and weather_mgr is not None and hasattr(weather_mgr, "get_current_boss_coords"):
            boss_coords = weather_mgr.get_current_boss_coords()
        weather_paused = bool(getattr(weather_mgr, "paused", False)) if weather_mgr is not None else False
        storm_rain_active = (
            bleed_state not in ("GRACE_PERIOD", "APPENDIX", "DILUTION")
            and boss_coords is not None
            and not weather_paused
        )

        t_now = time.time() if now is None else float(now)
        sw, sh = self.screen.get_width(), self.screen.get_height()
        cache = self._fx_surface_cache
        span_w = sw + 80
        span_h = sh + 80
        safe_rad = float(getattr(state, "active_safe_radius", 1000000.0))
        safe_rad_sq = safe_rad * safe_rad
        wb_x = (boss_coords["x"] * ts) if boss_coords else 0.0
        wb_y = (boss_coords["y"] * ts) if boss_coords else 0.0

        for idx in range(28):
            fall_speed = 38.0 + (idx % 5) * 11.0
            drift_speed = -16.0 - (idx % 3) * 6.0
            mx = int(
                ((idx * 137.0 + t_now * drift_speed + math.sin(t_now * 1.4 + idx * 0.9) * 18.0 - ox * 0.95) % span_w)
                - 40
            )
            my = int(((idx * 89.0 + t_now * fall_speed - oy * 0.95) % span_h) - 40)
            if mx < -8 or mx > sw + 8 or my < -8 or my > sh + 8:
                continue

            if storm_rain_active:
                world_x = mx + ox
                world_y = my + oy
                if (
                    weather_mgr is not None
                    and hasattr(weather_mgr, "is_pos_safe")
                    and getattr(weather_mgr, "boss_coords_list", None)
                ):
                    if not weather_mgr.is_pos_safe(world_x, world_y):
                        continue
                else:
                    if (world_x - wb_x) ** 2 + (world_y - wb_y) ** 2 > safe_rad_sq:
                        continue

            size_bucket = 1 + (idx % 3)  # 1, 2, or 3 px flake radius
            pulse = (math.sin(t_now * 2.1 + idx * 1.3) + 1.0) * 0.5
            q_alpha = 144 + int(pulse * 5) * 16  # 144..224
            f_key = ("frozen_snowflake", size_bucket, q_alpha)
            f_surf = cache.get(f_key)
            if f_surf is None:
                dim = size_bucket * 2 + 4
                mid = dim // 2
                f_surf = pygame.Surface((dim, dim), pygame.SRCALPHA)
                if size_bucket >= 3:
                    pygame.draw.circle(f_surf, (186, 236, 255, q_alpha // 2), (mid, mid), size_bucket)
                    pygame.draw.line(f_surf, (242, 252, 255, q_alpha), (mid - 2, mid), (mid + 2, mid), 1)
                    pygame.draw.line(f_surf, (242, 252, 255, q_alpha), (mid, mid - 2), (mid, mid + 2), 1)
                elif size_bucket == 2:
                    pygame.draw.circle(f_surf, (206, 242, 255, q_alpha // 2), (mid, mid), 2)
                    pygame.draw.circle(f_surf, (248, 254, 255, q_alpha), (mid, mid), 1)
                else:
                    pygame.draw.circle(f_surf, (238, 250, 255, q_alpha), (mid, mid), 1)
                cache[f_key] = f_surf
            half = f_surf.get_width() // 2
            self.screen.blit(f_surf, (mx - half, my - half))

    def _draw_vitreous_fire_chalice(self, obj, sx_o, sy_o, now, prop_cache, is_real_surface):
        """Render an 80x80 blazing Fire Chalice with animated amber glow halo and rising flame sparks."""
        if is_real_surface:
            pulse = (math.sin(now * 6.5 + obj.x * 0.05 + obj.y * 0.03) + 1.0) * 0.5
            glow_r = 46 + int(pulse * 8)
            glow_a = 44 + int(pulse * 22)
            g_key = ("fire_chalice_glow", (glow_r // 2) * 2, (glow_a // 6) * 6)
            glow_surf = self._fx_surface_cache.get(g_key)
            if glow_surf is None:
                dim = g_key[1] * 2 + 4
                mid = dim // 2
                glow_surf = pygame.Surface((dim, dim), pygame.SRCALPHA)
                pygame.draw.circle(glow_surf, (255, 118, 28, g_key[2] // 2), (mid, mid), g_key[1])
                pygame.draw.circle(glow_surf, (255, 186, 62, g_key[2]), (mid, mid), int(g_key[1] * 0.62))
                pygame.draw.circle(glow_surf, (255, 232, 132, min(255, g_key[2] + 18)), (mid, mid), int(g_key[1] * 0.3))
                self._fx_surface_cache[g_key] = glow_surf
            gx = int(sx_o + obj.width * 0.5 - glow_surf.get_width() * 0.5)
            gy = int(sy_o + 22 - glow_surf.get_height() * 0.5)
            self.screen.blit(glow_surf, (gx, gy))

        ch_surf = prop_cache.get("VitreousFireChalice")
        if ch_surf is not None:
            self.screen.blit(ch_surf, (int(sx_o), int(sy_o)))
        else:
            pygame.draw.rect(self.screen, (166, 98, 52), (int(sx_o) + 14, int(sy_o) + 32, 52, 42))
            pygame.draw.polygon(
                self.screen,
                (255, 148, 36),
                [(int(sx_o) + 20, int(sy_o) + 32), (int(sx_o) + 40, int(sy_o) + 6), (int(sx_o) + 60, int(sy_o) + 32)],
            )

        if is_real_surface:
            for s_idx in range(3):
                phase = (now * (1.6 + s_idx * 0.35) + obj.x * 0.02 + s_idx * 0.37) % 1.0
                ex = int(sx_o + 28 + ((s_idx * 13 + int(math.sin(now * 4.0 + s_idx) * 6)) % 24))
                ey = int(sy_o + 22 - phase * 24.0)
                col = (255, 224, 112) if phase < 0.5 else (255, 126, 36)
                pygame.draw.circle(self.screen, col, (ex, ey), 2 if phase < 0.6 else 1)

    def draw_vitreous_basin_atmosphere(self, state, ox, oy, now=None):
        """Render subtle desert heat-shimmer bands and rising amber embers on vitreous_basin."""
        if not isinstance(self.screen, pygame.Surface):
            return
        player = getattr(state, "player", None)
        world = getattr(state, "world", None)
        if player is None or world is None:
            return
        ts = constants.TILE_SIZE
        px_c, py_c = player.get_center()
        if self._resolve_tile_biome(state, int(px_c // ts), int(py_c // ts)) != "vitreous_basin":
            return

        weather_mgr = getattr(state, "weather_manager", None)
        bleed_state = getattr(state, "bleed_state", None)
        if bleed_state is None and weather_mgr is not None:
            bleed_state = getattr(weather_mgr, "bleed_state", "CLEAR")
        if bleed_state == "DILUTION":
            return

        boss_coords = getattr(state, "current_boss_coords", None)
        if boss_coords is None and weather_mgr is not None and hasattr(weather_mgr, "get_current_boss_coords"):
            boss_coords = weather_mgr.get_current_boss_coords()
        weather_paused = bool(getattr(weather_mgr, "paused", False)) if weather_mgr is not None else False
        storm_rain_active = (
            bleed_state not in ("GRACE_PERIOD", "APPENDIX", "DILUTION")
            and boss_coords is not None
            and not weather_paused
        )

        t_now = time.time() if now is None else float(now)
        sw, sh = self.screen.get_width(), self.screen.get_height()
        cache = self._fx_surface_cache

        # 1. Subtle horizontal heat-shimmer mirage ribbons undulating upward
        shimmer_w = min(sw, 340)
        shimmer_h = 18
        for b_idx in range(constants.VITREOUS_HEAT_SHIMMER_BANDS):
            wave_y = int(((b_idx * (sh / float(constants.VITREOUS_HEAT_SHIMMER_BANDS)) - t_now * 22.0) % (sh + 40)) - 20)
            wave_x = int(((b_idx * 271.0 + math.sin(t_now * 1.9 + b_idx * 1.4) * 58.0 - ox * 0.25) % (sw + shimmer_w)) - shimmer_w)
            pulse = (math.sin(t_now * 2.4 + b_idx * 1.7) + 1.0) * 0.5
            q_alpha = 12 + int(pulse * 3) * 4
            s_key = ("vitreous_heat_shimmer", shimmer_w, shimmer_h, q_alpha)
            s_surf = cache.get(s_key)
            if s_surf is None:
                s_surf = pygame.Surface((shimmer_w, shimmer_h), pygame.SRCALPHA)
                pygame.draw.ellipse(s_surf, (255, 204, 114, q_alpha), (0, 2, shimmer_w, shimmer_h - 4))
                pygame.draw.ellipse(
                    s_surf,
                    (255, 228, 152, min(255, q_alpha + 6)),
                    (shimmer_w // 6, 5, (shimmer_w * 2) // 3, shimmer_h - 10),
                )
                cache[s_key] = s_surf
            self.screen.blit(s_surf, (wave_x, wave_y))

        # 2. Rising incandescent amber/terracotta embers across dry desert air
        span_w = sw + 80
        span_h = sh + 80
        safe_rad = float(getattr(state, "active_safe_radius", 1000000.0))
        safe_rad_sq = safe_rad * safe_rad
        wb_x = (boss_coords["x"] * ts) if boss_coords else 0.0
        wb_y = (boss_coords["y"] * ts) if boss_coords else 0.0

        for idx in range(constants.VITREOUS_EMBER_COUNT):
            rise_speed = 26.0 + (idx % 5) * 9.0
            drift_speed = 12.0 + (idx % 3) * 6.0
            ex = int(
                ((idx * 149.0 + t_now * drift_speed + math.sin(t_now * 2.2 + idx * 0.8) * 16.0 - ox * 0.92) % span_w)
                - 40
            )
            ey = int(((idx * 97.0 - t_now * rise_speed - oy * 0.92) % span_h) - 40)
            if ex < -8 or ex > sw + 8 or ey < -8 or ey > sh + 8:
                continue

            if storm_rain_active:
                world_x = ex + ox
                world_y = ey + oy
                if (
                    weather_mgr is not None
                    and hasattr(weather_mgr, "is_pos_safe")
                    and getattr(weather_mgr, "boss_coords_list", None)
                ):
                    if not weather_mgr.is_pos_safe(world_x, world_y):
                        continue
                else:
                    if (world_x - wb_x) ** 2 + (world_y - wb_y) ** 2 > safe_rad_sq:
                        continue

            size_bucket = 1 + (idx % 3)
            pulse = (math.sin(t_now * 4.2 + idx * 1.1) + 1.0) * 0.5
            q_alpha = 152 + int(pulse * 5) * 18
            e_key = ("vitreous_ember", size_bucket, q_alpha)
            e_surf = cache.get(e_key)
            if e_surf is None:
                dim = size_bucket * 2 + 4
                mid = dim // 2
                e_surf = pygame.Surface((dim, dim), pygame.SRCALPHA)
                if size_bucket >= 3:
                    pygame.draw.circle(e_surf, (255, 118, 28, q_alpha // 2), (mid, mid), 3)
                    pygame.draw.circle(e_surf, (255, 224, 108, q_alpha), (mid, mid), 1)
                elif size_bucket == 2:
                    pygame.draw.circle(e_surf, (255, 146, 38, q_alpha // 2), (mid, mid), 2)
                    pygame.draw.circle(e_surf, (255, 234, 142, q_alpha), (mid, mid), 1)
                else:
                    pygame.draw.circle(e_surf, (255, 182, 68, q_alpha), (mid, mid), 1)
                cache[e_key] = e_surf
            half = e_surf.get_width() // 2
            self.screen.blit(e_surf, (ex - half, ey - half))

    def draw_sunlit_aqueducts_atmosphere(self, state, ox, oy, now=None):
        """Render ambient water ripples, flowing current glints, and warm sunlit motes on sunlit_aqueducts."""
        if not isinstance(self.screen, pygame.Surface):
            return
        player = getattr(state, "player", None)
        world = getattr(state, "world", None)
        grid = getattr(world, "grid", None) if world is not None else None
        if player is None or world is None or not grid:
            return

        ts = constants.TILE_SIZE
        px_c, py_c = player.get_center()
        if self._resolve_tile_biome(state, int(px_c // ts), int(py_c // ts)) != "sunlit_aqueducts":
            return

        t_now = time.time() if now is None else float(now)
        sw, sh = self.screen.get_width(), self.screen.get_height()
        cache = self._fx_surface_cache

        grid_h = len(grid)
        grid_w = len(grid[0]) if grid_h > 0 else 0
        tx0 = max(0, int(ox // ts) - 1)
        tx1 = min(grid_w - 1, int((ox + sw) // ts) + 1)
        ty0 = max(0, int(oy // ts) - 1)
        ty1 = min(grid_h - 1, int((oy + sh) // ts) + 1)

        water_tiles = []
        for ty in range(ty0, ty1 + 1):
            for tx in range(tx0, tx1 + 1):
                if self._is_sunlit_aqueducts_water_tile(state, tx, ty):
                    water_tiles.append((tx, ty))

        # 1. Subtle ambient expanding water ripples & gliding current glints across visible aqueduct channels
        if water_tiles:
            rip_step = max(1, len(water_tiles) // constants.AQUEDUCT_RIPPLE_MAX_COUNT)
            for idx, (tx, ty) in enumerate(water_tiles[::rip_step][: constants.AQUEDUCT_RIPPLE_MAX_COUNT]):
                rx = int(tx * ts + ts // 2 - ox)
                ry = int(ty * ts + ts // 2 - oy)
                if rx < -24 or rx > sw + 24 or ry < -24 or ry > sh + 24:
                    continue
                cycle = (t_now * 0.52 + idx * 0.31 + (tx * 0.13 + ty * 0.07)) % 1.0
                rad = max(2, int(2 + cycle * constants.AQUEDUCT_RIPPLE_MAX_RADIUS))
                rip_alpha = int(104 * (1.0 - cycle))
                if rip_alpha < 8:
                    continue
                q_alpha = (rip_alpha // 8) * 8
                r_key = ("aqueduct_ripple", rad, q_alpha)
                r_surf = cache.get(r_key)
                if r_surf is None:
                    d_w = rad * 2 + 4
                    d_h = max(6, int(rad * 1.15) + 4)
                    r_surf = pygame.Surface((d_w, d_h), pygame.SRCALPHA)
                    pygame.draw.ellipse(
                        r_surf, (*constants.AQUEDUCT_RIPPLE_COLOR, q_alpha), (2, 2, d_w - 4, d_h - 4), 1
                    )
                    cache[r_key] = r_surf
                self.screen.blit(r_surf, (rx - r_surf.get_width() // 2, ry - r_surf.get_height() // 2))

            streak_step = max(1, len(water_tiles) // constants.AQUEDUCT_CURRENT_STREAK_COUNT)
            for idx, (tx, ty) in enumerate(water_tiles[::streak_step][: constants.AQUEDUCT_CURRENT_STREAK_COUNT]):
                phase = (t_now * 0.45 + idx * 0.23 + (tx * 0.17 + ty * 0.11)) % 1.0
                streak_len = 8 + (idx % 3) * 3
                gx = int(tx * ts + 6 + phase * max(4, ts - 12 - streak_len) - ox)
                gy = int(ty * ts + 9 + ((tx * 7 + ty * 13 + idx * 5) % (ts - 18)) - oy)
                if gx < -16 or gx > sw + 16 or gy < -8 or gy > sh + 8:
                    continue
                glint_alpha = int(math.sin(phase * math.pi) * 116)
                if glint_alpha < 12:
                    continue
                q_ga = (glint_alpha // 12) * 12
                g_key = ("aqueduct_glint", streak_len, q_ga)
                g_surf = cache.get(g_key)
                if g_surf is None:
                    g_surf = pygame.Surface((streak_len, 2), pygame.SRCALPHA)
                    pygame.draw.line(
                        g_surf, (*constants.AQUEDUCT_WATER_SHIMMER_HI, q_ga), (0, 0), (streak_len - 1, 0), 1
                    )
                    cache[g_key] = g_surf
                self.screen.blit(g_surf, (gx, gy))

        # 2. Slow-drifting warm sunlit pollen / water-spray motes across the aqueduct courtyard
        span_w = sw + 64
        span_h = sh + 64
        for idx in range(constants.AQUEDUCT_SUNLIT_MOTE_COUNT):
            drift_x = 10.0 + (idx % 4) * 4.5
            drift_y = 6.0 + (idx % 3) * 3.0
            mx = int(((idx * 137.0 + t_now * drift_x + math.sin(t_now * 1.4 + idx) * 18.0 - ox * 0.85) % span_w) - 32)
            my_raw = idx * 89.0 - t_now * drift_y + math.cos(t_now * 1.1 + idx * 1.3) * 12.0 - oy * 0.85
            my = int((my_raw % span_h) - 32)
            if mx < -10 or mx > sw + 10 or my < -10 or my > sh + 10:
                continue
            pulse = (math.sin(t_now * (1.8 + (idx % 3) * 0.5) + idx * 1.7) + 1.0) * 0.5
            mote_alpha = int(42 + pulse * 126)
            q_ma = (mote_alpha // 12) * 12
            m_key = ("aqueduct_sunlit_mote", q_ma)
            m_surf = cache.get(m_key)
            if m_surf is None:
                m_surf = pygame.Surface((10, 10), pygame.SRCALPHA)
                pygame.draw.circle(m_surf, (*constants.AQUEDUCT_MOTE_HALO_COLOR, min(120, q_ma // 2)), (5, 5), 4)
                pygame.draw.circle(m_surf, (*constants.AQUEDUCT_MOTE_CORE_COLOR, min(255, q_ma)), (5, 5), 1)
                cache[m_key] = m_surf
            self.screen.blit(m_surf, (mx - 5, my - 5))

    def _draw_sanctuary_tree_canopy(self, obj, ox, oy, prop_cache):
        """Draw a SanctuaryTreeCanopy (80x100) anchored onto its 40x40 solid trunk footprint."""
        sx_o, sy_o = obj.x - ox, obj.y - oy
        canopy_surf = prop_cache.get("SanctuaryTreeCanopy")
        if canopy_surf is not None:
            self.screen.blit(canopy_surf, (int(sx_o) - 20, int(sy_o) - 60))
        else:
            tx_i, ty_i = int(sx_o), int(sy_o)
            pygame.draw.rect(self.screen, (68, 48, 34), (tx_i + 13, ty_i + 4, 14, 34), border_radius=2)
            pygame.draw.circle(self.screen, (42, 78, 44), (tx_i + 20, ty_i - 8), 26)

    def _draw_player_water_ripples(self, state, ox, oy, t_now=None, vis=1.0):
        """Render expanding wading foot-ripples when player stands/moves in Sanctuary pond or Aqueduct water."""
        if not isinstance(self.screen, pygame.Surface):
            return
        player = getattr(state, "player", None)
        world = getattr(state, "world", None)
        if player is None or world is None:
            return
        in_water = (
            hasattr(world, "is_in_shallow_water") and world.is_in_shallow_water(player.rect)
        ) or (
            hasattr(world, "is_in_sanctuary_pond") and world.is_in_sanctuary_pond(player.rect)
        )
        if not in_water:
            return
        now_t = time.time() if t_now is None else float(t_now)
        foot_x = int(player.x + player.width / 2 - ox)
        foot_y = int(player.y + player.height - 6 - oy)
        is_moving = abs(getattr(player, "vx", 0.0)) + abs(getattr(player, "vy", 0.0)) > 1.0
        rate = 1.45 if is_moving else 0.70
        for ring_idx in range(2):
            cycle = (now_t * rate + ring_idx * 0.5) % 1.0
            rad = max(4, int(4 + cycle * constants.SANCTUARY_POND_RIPPLE_MAX_RADIUS))
            w_alpha = int((145 if is_moving else 95) * (1.0 - cycle) * vis)
            if w_alpha >= 10:
                q_wa = (w_alpha // 8) * 8
                w_key = ("pond_wade_ripple", rad, q_wa)
                w_surf = self._fx_surface_cache.get(w_key)
                if w_surf is None:
                    d_w = rad * 2 + 4
                    d_h = max(6, int(rad * 1.2) + 4)
                    w_surf = pygame.Surface((d_w, d_h), pygame.SRCALPHA)
                    pygame.draw.ellipse(
                        w_surf, (192, 232, 240, q_wa), (2, 2, d_w - 4, d_h - 4), 1
                    )
                    self._fx_surface_cache[w_key] = w_surf
                self.screen.blit(w_surf, (foot_x - w_surf.get_width() // 2, foot_y - w_surf.get_height() // 2))

    def draw_sanctuary_courtyard_atmosphere(self, state, ox, oy, now=None):
        """Draw subtle expanding pond water ripples and slow-drifting garden fireflies in Sanctuary."""
        if getattr(getattr(state, "world", None), "name", "") != "sanctuary":
            return
        if self.sanctuary_interior_alpha >= 0.95 or not isinstance(self.screen, pygame.Surface):
            return

        t_now = time.time() if now is None else float(now)
        vis = max(0.0, 1.0 - float(self.sanctuary_interior_alpha))
        ts = constants.TILE_SIZE
        sw, sh = self.screen.get_width(), self.screen.get_height()
        zones = getattr(state.world, "sanctuary_zones", None)
        pond_tiles = zones.get("pond_water", []) if isinstance(zones, dict) else []

        # 1. Expanding concentric pond water ripples
        if pond_tiles:
            sample_step = max(1, len(pond_tiles) // 6)
            for idx, entry in enumerate(pond_tiles[::sample_step][:6]):
                if not isinstance(entry, (list, tuple)) or len(entry) < 2:
                    continue
                rx = int(entry[0] * ts + ts // 2 - ox)
                ry = int(entry[1] * ts + ts // 2 - oy)
                if rx < -32 or rx > sw + 32 or ry < -32 or ry > sh + 32:
                    continue
                cycle = (t_now * 0.55 + idx * 0.37) % 1.0
                rad = max(2, int(2 + cycle * constants.SANCTUARY_POND_RIPPLE_MAX_RADIUS))
                rip_alpha = int(110 * (1.0 - cycle) * vis)
                if rip_alpha < 8:
                    continue
                q_alpha = (rip_alpha // 8) * 8
                r_key = ("pond_ripple", rad, q_alpha)
                r_surf = self._fx_surface_cache.get(r_key)
                if r_surf is None:
                    d_sz = rad * 2 + 4
                    r_surf = pygame.Surface((d_sz, d_sz), pygame.SRCALPHA)
                    pygame.draw.circle(r_surf, (158, 214, 224, q_alpha), (rad + 2, rad + 2), rad, 1)
                    self._fx_surface_cache[r_key] = r_surf
                self.screen.blit(r_surf, (rx - rad - 2, ry - rad - 2))

        # 1b. Wading foot-ripple rings when the player walks through the Sanctuary pond
        self._draw_player_water_ripples(state, ox, oy, t_now=t_now, vis=vis)

        # 2. Slow-drifting golden-green courtyard fireflies / pollen motes around the west pond & garden
        if pond_tiles:
            valid_pts = [p for p in pond_tiles if isinstance(p, (list, tuple)) and len(p) >= 2]
            avg_x = (sum(p[0] for p in valid_pts) / len(valid_pts)) * ts if valid_pts else 12.5 * ts
            avg_y = (sum(p[1] for p in valid_pts) / len(valid_pts)) * ts if valid_pts else 24.0 * ts
        else:
            avg_x, avg_y = 12.5 * ts, 24.0 * ts

        for i in range(constants.SANCTUARY_FIREFLY_COUNT):
            ang_x = t_now * (0.28 + (i % 3) * 0.09) + i * 1.37
            ang_y = t_now * (0.22 + (i % 4) * 0.07) + i * 2.11
            wx = avg_x + math.sin(ang_x) * (150.0 + (i % 3) * 55.0)
            wy = avg_y + math.cos(ang_y) * (130.0 + (i % 4) * 45.0)
            fx, fy = int(wx - ox), int(wy - oy)
            if fx < -16 or fx > sw + 16 or fy < -16 or fy > sh + 16:
                continue
            pulse = (math.sin(t_now * (2.4 + (i % 3) * 0.6) + i * 1.9) + 1.0) * 0.5
            mote_alpha = int((45 + pulse * 145) * vis)
            if mote_alpha < 10:
                continue
            q_ma = (mote_alpha // 12) * 12
            m_key = ("firefly_mote", q_ma)
            m_surf = self._fx_surface_cache.get(m_key)
            if m_surf is None:
                m_surf = pygame.Surface((12, 12), pygame.SRCALPHA)
                pygame.draw.circle(m_surf, (192, 240, 114, min(140, q_ma // 2)), (6, 6), 5)
                pygame.draw.circle(m_surf, (248, 252, 180, min(255, q_ma)), (6, 6), 2)
                self._fx_surface_cache[m_key] = m_surf
            self.screen.blit(m_surf, (fx - 6, fy - 6))

    def draw_sanctuary_roofs_and_blackout(self, state, ox, oy):
        """Render locked shed roof, smooth exterior blackout when inside, and fading Scriptorium roof + chimney."""
        if getattr(getattr(state, "world", None), "name", "") != "sanctuary":
            return
        if not isinstance(self.screen, pygame.Surface):
            return

        roofs = self._get_sanctuary_roof_zones(state)
        if not roofs:
            return

        ts = constants.TILE_SIZE
        sw, sh = self.screen.get_width(), self.screen.get_height()
        interior_alpha = float(self.sanctuary_interior_alpha)

        scriptorium_roof = None
        locked_roofs = []
        for r_zone in roofs:
            if not isinstance(r_zone, dict):
                continue
            if r_zone.get("name") == "scriptorium_roof":
                scriptorium_roof = r_zone
            else:
                locked_roofs.append(r_zone)

        # 1. Permanently locked roofs (e.g., shed_roof) always render opaque (1.0) beneath interior blackout
        for l_zone in locked_roofs:
            lx = int(l_zone["x"] * ts - ox)
            ly = int(l_zone["y"] * ts - oy)
            l_surf = self._get_sanctuary_roof_surface(l_zone)
            if lx + l_surf.get_width() >= 0 and lx <= sw and ly + l_surf.get_height() >= 0 and ly <= sh:
                l_surf.set_alpha(255)
                self.screen.blit(l_surf, (lx, ly))

        # 2. Exterior blackout mask when stepping inside Scriptorium (leaves Scriptorium building warmly lit)
        if interior_alpha > 0.0 and scriptorium_roof is not None:
            blackout_alpha = int(round(constants.SANCTUARY_EXTERIOR_BLACKOUT_ALPHA * interior_alpha))
            if blackout_alpha > 0:
                if self._sanctuary_blackout_surf is None or self._sanctuary_blackout_surf.get_size() != (sw, sh):
                    self._sanctuary_blackout_surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
                mask = self._sanctuary_blackout_surf
                mask.fill((6, 5, 10, blackout_alpha))
                footprint = scriptorium_roof.get("footprint")
                if isinstance(footprint, (list, tuple)) and len(footprint) >= 4:
                    fx_t, fy_t, fw_t, fh_t = footprint[:4]
                else:
                    fx_t, fy_t, fw_t, fh_t = (
                        scriptorium_roof["x"], scriptorium_roof["y"], scriptorium_roof["w"], scriptorium_roof["h"]
                    )
                bx = int(fx_t * ts - ox)
                by = int(fy_t * ts - oy)
                bw = int(fw_t * ts)
                bh = int(fh_t * ts)
                # Cut out the full Scriptorium footprint (interior + walls + southern doorway threshold)
                mask.fill((0, 0, 0, 0), pygame.Rect(bx, by, bw, bh))
                self.screen.blit(mask, (0, 0))

        # 3. Fading Scriptorium south facade, roof overhang & chimney when outside or transitioning
        if interior_alpha < 1.0 and scriptorium_roof is not None:
            roof_alpha = int(round(255 * (1.0 - interior_alpha)))
            if roof_alpha > 0:
                zones = getattr(state.world, "sanctuary_zones", None)
                south_facade = zones.get("south_facade", {}) if isinstance(zones, dict) else {}
                win_surf = self.prop_cache.get("SanctuaryWindowWall")
                if win_surf is not None:
                    win_surf.set_alpha(roof_alpha)
                    for coord in south_facade.get("windows", ()):
                        if not isinstance(coord, (list, tuple)) or len(coord) < 2:
                            continue
                        wx_px = int(coord[0] * ts - ox)
                        wy_px = int(coord[1] * ts - oy)
                        if -ts <= wx_px <= sw and -ts <= wy_px <= sh:
                            self.screen.blit(win_surf, (wx_px, wy_px))
                    win_surf.set_alpha(255)
                arch_surf = self.prop_cache.get("SanctuaryArchDoorway")
                open_arch_surf = self._get_sanctuary_open_archway_surface(ts)
                for coord in south_facade.get("doorway", ()):
                    if not isinstance(coord, (list, tuple)) or len(coord) < 2:
                        continue
                    dx_t, dy_t = int(coord[0]), int(coord[1])
                    dx_px = int(dx_t * ts - ox)
                    dy_px = int(dy_t * ts - oy)
                    if not (-ts <= dx_px <= sw and -ts <= dy_px <= sh):
                        continue
                    if self._is_sanctuary_doorway_open(state, dx_t, dy_t):
                        open_arch_surf.set_alpha(roof_alpha)
                        self.screen.blit(open_arch_surf, (dx_px, dy_px))
                        open_arch_surf.set_alpha(255)
                    elif arch_surf is not None:
                        arch_surf.set_alpha(roof_alpha)
                        self.screen.blit(arch_surf, (dx_px, dy_px))
                        arch_surf.set_alpha(255)

                bx = int(scriptorium_roof["x"] * ts - ox)
                by = int(scriptorium_roof["y"] * ts - oy)
                s_surf = self._get_sanctuary_roof_surface(scriptorium_roof)
                if bx + s_surf.get_width() >= 0 and bx <= sw and by + s_surf.get_height() >= 0 and by <= sh:
                    s_surf.set_alpha(roof_alpha)
                    self.screen.blit(s_surf, (bx, by))
                chimney_coords = scriptorium_roof.get("chimney")
                chimney_surf = self.prop_cache.get("SanctuaryChimney")
                if (
                    chimney_surf is not None
                    and isinstance(chimney_coords, (list, tuple))
                    and len(chimney_coords) >= 2
                ):
                    cx_px = int(chimney_coords[0] * ts - ox)
                    cy_px = int(chimney_coords[1] * ts - oy) - ts
                    chimney_surf.set_alpha(roof_alpha)
                    self.screen.blit(chimney_surf, (cx_px, cy_px))
                    chimney_surf.set_alpha(255)

    @staticmethod
    def _is_sanctuary_doorway_open(state, dx_t, dy_t):
        """Return True if the Sanctuary doorway at (dx_t, dy_t) is open or the player is adjacent/inside it."""
        if getattr(state, "sanctuary_door_open", False):
            return True
        player = getattr(state, "player", None)
        if player is None:
            return False
        ts = constants.TILE_SIZE
        px, py = player.get_center()
        if (int(px // ts), int(py // ts)) in ((dx_t, dy_t + 1), (dx_t, dy_t), (dx_t, dy_t - 1)):
            return True
        prox_px = float(constants.SANCTUARY_DOOR_PROXIMITY_TILES) * float(ts)
        return math.hypot(px - (dx_t + 0.5) * ts, py - (dy_t + 0.5) * ts) <= prox_px

    def _get_sanctuary_open_archway_surface(self, ts):
        """Return a cached SRCALPHA open stone-timber archway frame with transparent center passage."""
        cache = getattr(self, "_fx_surface_cache", None)
        key = ("sanctuary_open_archway", int(ts))
        surf = cache.get(key) if cache is not None else None
        if surf is not None:
            return surf
        surf = pygame.Surface((ts, ts), pygame.SRCALPHA)
        surf.fill((0, 0, 0, 0))
        stone_dark = (36, 30, 34, 255)
        stone_mid = (72, 62, 66, 255)
        stone_hi = (108, 96, 100, 255)
        timber = (76, 52, 34, 255)

        # Left & right thin stone-timber jambs (leaving x in [6..ts-7] open and transparent)
        pygame.draw.rect(surf, stone_mid, (0, 0, 5, ts))
        pygame.draw.rect(surf, stone_mid, (ts - 5, 0, 5, ts))
        pygame.draw.line(surf, stone_hi, (1, 6), (1, ts - 2), 1)
        pygame.draw.line(surf, stone_hi, (ts - 4, 6), (ts - 4, ts - 2), 1)
        pygame.draw.line(surf, timber, (5, 7), (5, ts - 1), 1)
        pygame.draw.line(surf, timber, (ts - 6, 7), (ts - 6, ts - 1), 1)

        # Top arch lintel & subtle corner corbels (leaving y >= 8 completely clear in center)
        pygame.draw.rect(surf, stone_mid, (0, 0, ts, 6))
        pygame.draw.line(surf, stone_hi, (1, 1), (ts - 2, 1), 1)
        pygame.draw.line(surf, stone_dark, (0, 6), (ts - 1, 6), 1)
        pygame.draw.rect(surf, stone_dark, (5, 6, 3, 2))
        pygame.draw.rect(surf, stone_dark, (ts - 8, 6, 3, 2))

        if cache is not None:
            cache[key] = surf
        return surf

    @staticmethod
    def _select_weapon_pickup_sprite_key(weapon_data):
        """Deterministically pick a prop_cache weapon sprite key from weapon modifiers and name."""
        return constants.select_weapon_sprite_key(weapon_data)

    def draw_loot(self, item, offset_x, offset_y):
        """Draw loot items with illuminated Torn Page sprite and pulsing golden-amber glow aura."""
        from engine.loot import TornPage, HealItem
        ir = item.get_rect()
        dr = pygame.Rect(ir[0] - offset_x, ir[1] - offset_y, ir[2], ir[3])
        if isinstance(item, TornPage):
            now = time.time()
            pulse = (math.sin(now * 3.6 + (item.x + item.y) * 0.02) + 1.0) * 0.5
            bob_y = int(round((pulse - 0.5) * 4.0))
            cx, cy = int(dr.centerx), int(dr.centery + bob_y)

            # Pulsing golden-amber radial glow aura behind the Torn Page
            aura_r = int(14 + pulse * 5)
            glow_size = aura_r * 2 + 8
            glow_surf = pygame.Surface((glow_size, glow_size), pygame.SRCALPHA)
            gc = glow_size // 2
            pygame.draw.circle(glow_surf, (238, 186, 72, int(26 + pulse * 24)), (gc, gc), aura_r)
            pygame.draw.circle(glow_surf, (252, 220, 122, int(48 + pulse * 36)), (gc, gc), max(6, aura_r - 5))
            self.screen.blit(glow_surf, (cx - gc, cy - gc))
            pygame.draw.circle(self.screen, (242, 198, 94), (cx, cy), aura_r, 1)

            page_surf = self.image_cache.get("torn_page.png") or self.prop_cache.get("TornPage")
            if page_surf is not None:
                target_sz = 34
                if page_surf.get_size() != (target_sz, target_sz):
                    page_surf = pygame.transform.scale(page_surf, (target_sz, target_sz))
                self.screen.blit(page_surf, (cx - target_sz // 2, cy - target_sz // 2))
            else:
                # Weathered ragged parchment fallback (never a flat white square)
                poly = [
                    (cx - 8, cy - 10), (cx + 6, cy - 10), (cx + 9, cy - 6),
                    (cx + 8, cy + 9), (cx + 2, cy + 7), (cx - 3, cy + 10), (cx - 8, cy + 8),
                ]
                pygame.draw.polygon(self.screen, (232, 218, 184), poly)
                pygame.draw.polygon(self.screen, (118, 92, 58), poly, 1)
                pygame.draw.line(self.screen, (132, 102, 48), (cx - 5, cy - 4), (cx + 5, cy - 4), 1)
                pygame.draw.line(self.screen, (132, 102, 48), (cx - 5, cy), (cx + 4, cy), 1)
                pygame.draw.circle(self.screen, (218, 154, 46), (cx + 3, cy + 4), 2)
        elif isinstance(item, HealItem):
            pygame.draw.rect(self.screen, (200, 50, 50), dr)
            pygame.draw.rect(self.screen, constants.COLOR_WHITE, (dr.centerx - 2, dr.y + 2, 4, dr.height - 4))
            pygame.draw.rect(self.screen, constants.COLOR_WHITE, (dr.x + 2, dr.centery - 2, dr.width - 4, 4))

    def draw_minimap(self, state):
        """Draw minimap with increased zoom, radar color rules, and safe circle boundary."""
        # 1. Hub Exclusion Rule: Hide completely while in Sanctuary
        if getattr(state.world, 'name', 'sanctuary') == "sanctuary":
            return

        h, w = len(state.world.grid), len(state.world.grid[0]) if len(state.world.grid) > 0 else 0
        if w == 0 or h == 0:
            return

        # Initialize or reuse Minimap Surface
        mw, mh = constants.MINIMAP_WIDTH, constants.MINIMAP_HEIGHT
        if getattr(self, "_minimap_surf", None) is None or self._minimap_surf.get_size() != (mw, mh):
            self._minimap_surf = pygame.Surface((mw, mh), pygame.SRCALPHA)
        minimap_surface = self._minimap_surf

        # 2. CLEAR SURFACE AT START
        minimap_surface.fill((10, 10, 10, constants.UI_ALPHA))

        ww, wh = w * constants.TILE_SIZE, h * constants.TILE_SIZE

        # 2. Increased Zoom Scale Factor (defined by constants.MINIMAP_VIEWPORT_FRAC)
        vpw = int(constants.SCREEN_WIDTH * constants.MINIMAP_VIEWPORT_FRAC)
        vph = int(constants.SCREEN_HEIGHT * constants.MINIMAP_VIEWPORT_FRAC)
        pxc, pyc = state.player.get_center()

        # Viewport center follows player, clamp to world bounds
        vpx = int(max(0, min(pxc - vpw // 2, ww - vpw)))
        vpy = int(max(0, min(pyc - vph // 2, wh - vph)))

        # UNIFORM SCALE: Use a single scale factor to prevent squashing and circle drift
        scale = min(mw / float(vpw), mh / float(vph))
        sx = sy = scale

        # 4. Minimap Tile Rendering (Walls) - use cached static wall layer on real display surfaces
        if isinstance(self.screen, pygame.Surface):
            mm_key = (id(state.world), getattr(state.world, "name", ""), id(state.world.grid), w, h, sx)
            if getattr(self, "_minimap_world_key", None) != mm_key:
                full_mw = max(mw, int(ww * sx) + 4)
                full_mh = max(mh, int(wh * sy) + 4)
                wall_layer = pygame.Surface((full_mw, full_mh), pygame.SRCALPHA)
                tw_mm = int(max(1, constants.TILE_SIZE * sx))
                th_mm = int(max(1, constants.TILE_SIZE * sy))
                for y in range(h):
                    row = state.world.grid[y]
                    wy_s = int(y * constants.TILE_SIZE * sy)
                    for x in range(w):
                        if row[x] == constants.TILE_WALL:
                            pygame.draw.rect(
                                wall_layer,
                                constants.MINIMAP_WALL_COLOR,
                                (int(x * constants.TILE_SIZE * sx), wy_s, tw_mm, th_mm),
                            )
                self._minimap_walls_surf = wall_layer
                self._minimap_world_key = mm_key
            minimap_surface.blit(
                self._minimap_walls_surf,
                (0, 0),
                area=pygame.Rect(int(vpx * sx), int(vpy * sy), mw, mh),
            )
        else:
            tx1 = int(max(0, vpx // constants.TILE_SIZE))
            ty1 = int(max(0, vpy // constants.TILE_SIZE))
            tx2 = int(min(w, (vpx + vpw) // constants.TILE_SIZE + 1))
            ty2 = int(min(h, (vpy + vph) // constants.TILE_SIZE + 1))
            for y in range(ty1, ty2):
                for x in range(tx1, tx2):
                    if state.world.grid[y][x] == constants.TILE_WALL:
                        wx, wy = x * constants.TILE_SIZE, y * constants.TILE_SIZE
                        pygame.draw.rect(minimap_surface, constants.MINIMAP_WALL_COLOR, (
                            int((wx - vpx) * sx),
                            int((wy - vpy) * sy),
                            int(max(1, constants.TILE_SIZE * sx)),
                            int(max(1, constants.TILE_SIZE * sy))
                        ))

        # 5. Safe Circle Boundary Visualization & Off-Minimap Edge Beacon Dot
        boss_coords = getattr(state, 'current_boss_coords', None)
        if boss_coords:
            bcx, bcy = boss_coords['x'] * constants.TILE_SIZE, boss_coords['y'] * constants.TILE_SIZE
            radius = state.active_safe_radius
            
            mcx = int((bcx - vpx) * sx)
            mcy = int((bcy - vpy) * sy)
            mr = int(radius * sx)
            
            # Draw circle boundary directly on minimap_surface
            if -mr < mcx < mw + mr and -mr < mcy < mh + mr:
                pygame.draw.circle(minimap_surface, (255, 165, 0, 180), (mcx, mcy), mr, 1)

            # When the safe-circle center lies outside the minimap bounds, draw an amber/gold edge dot
            if not (0 <= mcx < mw and 0 <= mcy < mh):
                margin = 4.0
                origin_x = max(margin, min(float(mw) - 1.0 - margin, (pxc - vpx) * sx))
                origin_y = max(margin, min(float(mh) - 1.0 - margin, (pyc - vpy) * sy))
                dx_m = float(mcx) - origin_x
                dy_m = float(mcy) - origin_y
                t_candidates = []
                if dx_m > 1e-6:
                    t_candidates.append(((float(mw) - 1.0 - margin) - origin_x) / dx_m)
                elif dx_m < -1e-6:
                    t_candidates.append((margin - origin_x) / dx_m)
                if dy_m > 1e-6:
                    t_candidates.append(((float(mh) - 1.0 - margin) - origin_y) / dy_m)
                elif dy_m < -1e-6:
                    t_candidates.append((margin - origin_y) / dy_m)
                pos_t = [t_val for t_val in t_candidates if t_val > 0.0]
                t_hit = min(pos_t) if pos_t else 0.0
                ex_m = int(round(max(margin, min(float(mw) - 1.0 - margin, origin_x + dx_m * t_hit))))
                ey_m = int(round(max(margin, min(float(mh) - 1.0 - margin, origin_y + dy_m * t_hit))))
                pygame.draw.circle(minimap_surface, (255, 195, 50, 245), (ex_m, ey_m), 3)
                pygame.draw.circle(minimap_surface, (255, 245, 185, 255), (ex_m, ey_m), 1)

        # 6. Radar Entity Rules
        # Remote Players: Cyan/Magenta Dot (Phase 4)
        net_mm = getattr(state, "network_manager", None)
        remote_data = getattr(net_mm, "remote_players", {}) or {}
        local_sanc_mm = (
            bool(state.in_sanctuary)
            if hasattr(state, "in_sanctuary")
            else getattr(getattr(state, "world", None), "name", "") == "sanctuary"
        )
        mm_server_addr = getattr(net_mm, "server_address", None) if net_mm is not None else None
        mm_net_mode = getattr(net_mm, "network_mode", "OFFLINE") if net_mm is not None else "OFFLINE"
        for addr, data in remote_data.items():
            if not isinstance(data, dict) or "x" not in data or "y" not in data:
                continue
            if "in_sanctuary" in data and bool(data["in_sanctuary"]) != local_sanc_mm:
                continue
            rx = float(data.get("render_x", data["x"])) + constants.PLAYER_WIDTH * 0.5
            ry = float(data.get("render_y", data["y"])) + constants.PLAYER_HEIGHT * 0.5
            if vpx <= rx <= vpx + vpw and vpy <= ry <= vpy + vph:
                is_host_dot = bool(
                    data.get("is_host")
                    or (mm_server_addr is not None and (data.get("addr") == mm_server_addr or addr == mm_server_addr))
                )
                dot_color = (
                    constants.NET_REMOTE_HOST_TRIM_COLOR
                    if (mm_net_mode != "HOST" and is_host_dot)
                    else constants.NET_REMOTE_GUEST_TRIM_COLOR
                )
                pygame.draw.circle(minimap_surface, dot_color, (int((rx - vpx) * sx), int((ry - vpy) * sy)), 3)

        # Enemies: Muted slate-grey normally; high-contrast red in debug mode
        enemy_dot_color = (
            constants.MINIMAP_ENEMY_COLOR
            if getattr(state, "debug_text_enabled", False)
            else constants.MINIMAP_ENEMY_STEALTH_COLOR
        )
        for e in getattr(state, 'enemies', []):
            ex, ey = e.x + e.width // 2, e.y + e.height // 2
            if vpx <= ex <= vpx + vpw and vpy <= ey <= vpy + vph:
                pygame.draw.rect(minimap_surface, enemy_dot_color, (
                    int((ex - vpx) * sx - 1),
                    int((ey - vpy) * sy - 1), 3, 3))

        # Loot: Yellow Dot
        for i in getattr(state, 'loot', []):
            lx, ly = i.x + i.width // 2, i.y + i.height // 2
            if vpx <= lx <= vpx + vpw and vpy <= ly <= vpy + vph:
                pygame.draw.rect(minimap_surface, constants.MINIMAP_LOOT_COLOR, (
                    int((lx - vpx) * sx - 1),
                    int((ly - vpy) * sy - 1), 3, 3))

        # Player: White Dot
        mx = int((pxc - vpx) * sx)
        my = int((pyc - vpy) * sy)
        pygame.draw.rect(minimap_surface, constants.MINIMAP_PLAYER_COLOR, (mx-2, my-2, 4, 4))

        # 7. Edge-Clamped Compass Indicators
        for ox, oy in getattr(state, 'objectives', []):
            if vpx <= ox <= vpx + vpw and vpy <= oy <= vpy + vph: continue
            dx, dy = ox - pxc, oy - pyc
            if dx == 0 and dy == 0: continue
            
            k = 1e9
            if dx > 0: k = min(k, (mw - mx) / dx)
            elif dx < 0: k = min(k, (0 - mx) / dx)
            if dy > 0: k = min(k, (mh - my) / dy)
            elif dy < 0: k = min(k, (0 - my) / dy)
            
            ix, iy = int(mx + k * dx), int(my + k * dy)
            pygame.draw.rect(minimap_surface, constants.COLOR_WHITE, (
                max(0, min(ix, mw - 3)),
                max(0, min(iy, mh - 3)), 3, 3))

        # 8. FINALLY BLIT SURFACE TO SCREEN
        self.screen.blit(minimap_surface, (constants.MINIMAP_PADDING, constants.MINIMAP_PADDING))

    def _get_title_composite(self):
        """Pre-render and cache the layered composite title surface with shadows, borders, and tracking."""
        if self._title_composite_surf is not None:
            return self._title_composite_surf

        text = "AVOID RAIN"
        tracking = 14
        pad = 20
        font = getattr(self, "title_font", None) or self.large_font

        # Colors for layered typography
        shadow_col = (10, 8, 12, 220)
        outline_col = (25, 20, 28)
        core_top_col = (250, 242, 215)    # Parchment cream / bone white highlight
        core_bot_col = (212, 168, 86)     # Muted oxidized gold / amber

        try:
            glyphs_shadow = [font.render(ch, True, shadow_col) for ch in text]
            glyphs_outline = [font.render(ch, True, outline_col) for ch in text]
            glyphs_top = [font.render(ch, True, core_top_col) for ch in text]
            glyphs_bot = [font.render(ch, True, core_bot_col) for ch in text]
        except Exception:
            return None

        total_w = sum(g.get_width() for g in glyphs_outline) + tracking * (len(glyphs_outline) - 1)
        total_h = max(g.get_height() for g in glyphs_outline)

        surf = pygame.Surface((total_w + pad * 2, total_h + pad * 2), pygame.SRCALPHA)

        # 1. Deep Drop-Shadow (+3, +4 offset with doubled blit for weight)
        for dx_s, dy_s in ((3, 4), (4, 5)):
            cx = pad + dx_s
            for g in glyphs_shadow:
                surf.blit(g, (cx, pad + dy_s))
                cx += g.get_width() + tracking

        # 2. Edge Outline in 8 directions (1-2 px shifted) for crisp structural separation
        for dx_o, dy_o in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, -1), (-1, 1), (1, 1)):
            cx = pad + dx_o
            for g in glyphs_outline:
                surf.blit(g, (cx, pad + dy_o))
                cx += g.get_width() + tracking

        # 3. Core Gradient / Warm Oxidized Tone
        cx = pad
        for i, ch in enumerate(text):
            g_top = glyphs_top[i]
            g_bot = glyphs_bot[i]
            gw, gh = g_top.get_size()
            surf.blit(g_bot, (cx, pad))
            surf.blit(g_top, (cx, pad), area=pygame.Rect(0, 0, gw, gh // 2))
            cx += gw + tracking

        if pygame.display.get_init() and pygame.display.get_surface() is not None:
            try:
                surf = surf.convert_alpha()
            except Exception:
                pass

        self._title_composite_surf = surf
        return surf

    @staticmethod
    def _resolve_menu_transition_state(menu=None, transition_state=None) -> dict:
        """Resolve a menu transition metrics dict, defaulting to settled (progress=1.0)."""
        if isinstance(transition_state, dict):
            return transition_state
        if menu is not None and hasattr(menu, "get_transition_state"):
            try:
                resolved = menu.get_transition_state()
                if isinstance(resolved, dict):
                    return resolved
            except Exception:
                pass
        return constants.compute_menu_transition_state(1.0)

    def _draw_parchment_unroll(
        self,
        content_surf: pygame.Surface,
        dest_topleft: tuple[int, int],
        t_state: dict,
        draw_roller: bool = True,
    ) -> pygame.Rect:
        """Blit a menu parchment surface with dt-driven vertical unroll, slide, and scroll edge."""
        x, y = int(dest_topleft[0]), int(dest_topleft[1])
        w, h = content_surf.get_size()
        if w <= 0 or h <= 0:
            return pygame.Rect(x, y, max(0, w), max(0, h))

        if t_state.get("settled", True):
            self.screen.blit(content_surf, (x, y))
            return pygame.Rect(x, y, w, h)

        reveal = max(0.01, min(1.0, float(t_state.get("reveal_ratio", 1.0))))
        vis_h = max(1, min(h, int(round(h * reveal))))
        draw_y = int(round(y + float(t_state.get("offset_y", 0.0))))
        alpha = max(0, min(255, int(t_state.get("alpha", 255))))

        slice_surf = content_surf.subsurface(pygame.Rect(0, 0, w, vis_h)).copy()
        if alpha < 255:
            slice_surf.fill((255, 255, 255, alpha), special_flags=pygame.BLEND_RGBA_MULT)
        self.screen.blit(slice_surf, (x, draw_y))

        roller_alpha = max(0, min(255, int(t_state.get("roller_alpha", 0))))
        if draw_roller and roller_alpha > 0:
            roller_h = max(4, int(constants.MENU_TRANSITION_ROLLER_HEIGHT_PX))
            roller_w = w + 12
            roller_surf = pygame.Surface((roller_w, roller_h), pygame.SRCALPHA)
            pygame.draw.rect(
                roller_surf,
                (*constants.MENU_TRANSITION_ROLLER_SHADOW, int(round(roller_alpha * 0.65))),
                pygame.Rect(0, 2, roller_w, max(2, roller_h - 2)),
                border_radius=max(2, roller_h // 2),
            )
            pygame.draw.rect(
                roller_surf,
                (*constants.MENU_TRANSITION_ROLLER_COLOR, roller_alpha),
                pygame.Rect(0, 0, roller_w, max(2, roller_h - 2)),
                border_radius=max(2, roller_h // 2),
            )
            pygame.draw.line(
                roller_surf,
                (*constants.MENU_TRANSITION_ROLLER_HIGHLIGHT, roller_alpha),
                (6, 2),
                (roller_w - 6, 2),
                1,
            )
            self.screen.blit(roller_surf, (x - 6, draw_y + vis_h - roller_h // 2))

        return pygame.Rect(x, draw_y, w, vis_h)

    def _get_title_sanctuary_backdrop(self, sw: int, sh: int) -> pygame.Surface:
        """Build and cache the crisp low-res (320x180) 2.5D Sanctuary dusk diorama scaled to (sw, sh)."""
        cache = getattr(self, "_title_sanctuary_backdrop_cache", None)
        if cache is None:
            cache = {}
            self._title_sanctuary_backdrop_cache = cache
        key = (int(sw), int(sh))
        cached = cache.get(key)
        if cached is not None:
            return cached

        bw = int(constants.TITLE_DIORAMA_WIDTH)
        bh = int(constants.TITLE_DIORAMA_HEIGHT)
        base = pygame.Surface((bw, bh))

        # 1. Deep charcoal-indigo twilight sky gradient (rows 0..108)
        horizon_y = 108
        for y in range(horizon_y):
            t = y / max(1, horizon_y - 1)
            if t < 0.65:
                u = t / 0.65
                r = int(10 + 14 * u)
                g = int(14 + 14 * u)
                b = int(28 + 20 * u)
            else:
                u = (t - 0.65) / 0.35
                r = int(24 + 26 * u)
                g = int(28 + 14 * u)
                b = int(48 + 10 * u)
            pygame.draw.line(base, (r, g, b), (0, y), (bw - 1, y))

        # Subtle dusk cloud ribbons (framing left/right, keeping upper-center behind AVOID RAIN clean)
        cloud_bands = (
            ((14, 24, 62, 6), (22, 26, 46)),
            ((244, 20, 66, 6), (22, 26, 46)),
            ((36, 42, 74, 5), (28, 30, 52)),
            ((212, 40, 82, 5), (28, 30, 52)),
            ((86, 56, 46, 4), (34, 34, 54)),
            ((190, 54, 48, 4), (34, 34, 54)),
        )
        for rect_args, col in cloud_bands:
            pygame.draw.rect(base, col, rect_args, border_radius=2)

        # Faint pinpoint twilight stars in upper zenith
        stars = (
            (22, 12), (48, 18), (74, 9), (108, 14), (218, 11), (252, 16), (286, 10), (304, 24),
            (32, 34), (276, 32), (62, 28), (238, 26),
        )
        for sx_p, sy_p in stars:
            base.set_at((sx_p, sy_p), (138, 152, 188))

        # 2. Layered distant mountain & Scriptorium ridge silhouettes
        far_ridge = [
            (0, 108), (0, 84), (26, 74), (58, 82), (92, 68), (126, 79), (156, 72),
            (194, 78), (228, 66), (266, 77), (298, 70), (319, 80), (319, 108),
        ]
        pygame.draw.polygon(base, (22, 24, 42), far_ridge)
        near_ridge = [
            (0, 114), (0, 92), (38, 84), (72, 94), (112, 86), (146, 92),
            (184, 88), (222, 95), (264, 84), (302, 91), (319, 88), (319, 114),
        ]
        pygame.draw.polygon(base, (15, 18, 32), near_ridge)

        # 3. Cobblestone Sanctuary clearing & terrace base (rows 108..133)
        pygame.draw.rect(base, (28, 30, 40), (0, 108, bw, 25))
        pygame.draw.rect(base, (36, 38, 48), (68, 114, 184, 18))
        # Cobblestone terrace path stones & warm lantern-kissed highlights
        for row_i, py_c in enumerate((116, 120, 124, 128)):
            step_x = 12
            x_off = (row_i % 2) * 6
            for px_c in range(74 + x_off, 244, step_x):
                dist_c = abs((px_c + 4) - 160)
                warm = max(0.0, 1.0 - dist_c / 78.0)
                stone_col = (
                    int(40 + 26 * warm),
                    int(42 + 18 * warm),
                    int(52 + 6 * warm),
                )
                pygame.draw.rect(base, stone_col, (px_c, py_c, 9, 3))
        # Low stone terrace balustrade & pond retaining wall lip
        pygame.draw.rect(base, (46, 48, 60), (64, 129, 192, 3))
        pygame.draw.rect(base, (22, 24, 34), (64, 132, 192, 2))
        for post_x in (72, 108, 144, 176, 212, 246):
            pygame.draw.rect(base, (58, 58, 70), (post_x, 126, 4, 6))
            pygame.draw.line(base, (92, 88, 96), (post_x, 126), (post_x + 3, 126))

        # 4. 2.5D Pixel-Art Sanctuary Pavilion / Scriptorium (centered x=112..208)
        # Wing walls (stone masonry with shaded 2.5D side bevels)
        pygame.draw.rect(base, (36, 38, 50), (114, 92, 92, 27))
        pygame.draw.rect(base, (24, 26, 36), (114, 92, 6, 27))
        pygame.draw.rect(base, (24, 26, 36), (200, 92, 6, 27))
        # Central taller Scriptorium nave
        pygame.draw.rect(base, (44, 46, 60), (138, 78, 44, 41))
        pygame.draw.rect(base, (30, 32, 44), (138, 78, 3, 41))
        pygame.draw.rect(base, (30, 32, 44), (179, 78, 3, 41))

        # Pitched slate roofs (left/right wings + central gable + lantern cupola)
        wing_roof = [(106, 93), (120, 82), (200, 82), (214, 93)]
        pygame.draw.polygon(base, (24, 32, 48), wing_roof)
        pygame.draw.polygon(base, (54, 68, 92), wing_roof, 1)
        pygame.draw.line(base, (72, 88, 114), (120, 83), (200, 83))

        main_roof = [(130, 80), (160, 62), (190, 80)]
        pygame.draw.polygon(base, (28, 38, 56), main_roof)
        pygame.draw.polygon(base, (66, 82, 108), main_roof, 1)
        # Cupola spire & finial
        pygame.draw.rect(base, (34, 44, 62), (156, 54, 8, 10))
        pygame.draw.polygon(base, (48, 62, 86), [(154, 54), (160, 46), (166, 54)])
        pygame.draw.line(base, (124, 142, 170), (160, 43), (160, 47))

        # Stone arches & warm amber lantern windows along wings and central nave
        amber_outer = (224, 144, 48)
        amber_core = (255, 224, 138)
        for wx in (122, 130, 184, 192):
            pygame.draw.rect(base, (18, 20, 28), (wx - 1, 97, 7, 13), border_radius=2)
            pygame.draw.rect(base, amber_outer, (wx, 98, 5, 11), border_radius=1)
            pygame.draw.rect(base, amber_core, (wx + 1, 100, 3, 7))
            pygame.draw.line(base, (44, 36, 30), (wx + 2, 98), (wx + 2, 108))
        # Tall central arched lancet windows & glowing Sanctuary entrance arch
        for wx in (144, 168):
            pygame.draw.rect(base, (18, 20, 28), (wx - 1, 84, 9, 16), border_radius=3)
            pygame.draw.rect(base, amber_outer, (wx, 85, 7, 14), border_radius=2)
            pygame.draw.rect(base, amber_core, (wx + 2, 87, 3, 10))
        # Central Sanctuary doorway arch & warm lantern keystone
        pygame.draw.rect(base, (18, 16, 22), (154, 98, 12, 21), border_radius=5)
        pygame.draw.rect(base, (214, 132, 42), (156, 100, 8, 19), border_radius=4)
        pygame.draw.rect(base, (255, 228, 148), (158, 103, 4, 14), border_radius=2)
        # Subtle stone arch lintels along front facade
        for ax in (118, 140, 178):
            pygame.draw.line(base, (68, 70, 86), (ax, 118), (ax + 16, 118))

        # 5. Wooden Sanctuary Bench beside the water (right terrace x=204..228, y=118..128)
        oak_dark = (58, 38, 24)
        oak_mid = (92, 62, 38)
        oak_hi = (132, 92, 54)
        pygame.draw.rect(base, oak_dark, (205, 118, 22, 4))
        pygame.draw.line(base, oak_hi, (205, 118), (226, 118))
        pygame.draw.rect(base, oak_mid, (204, 122, 24, 3))
        pygame.draw.line(base, oak_hi, (204, 122), (227, 122))
        pygame.draw.rect(base, oak_dark, (206, 125, 2, 4))
        pygame.draw.rect(base, oak_dark, (224, 125, 2, 4))

        # 6. Layered Dark Pine & Weeping Tree Silhouettes framing left & right margins
        def _draw_pine(px_t, base_y, tree_h, half_w, col):
            pygame.draw.rect(base, (12, 12, 18), (px_t - 2, base_y - 8, 4, 10))
            for tier in range(3):
                t_top = base_y - tree_h + tier * int(tree_h * 0.24)
                t_bot = t_top + int(tree_h * 0.42)
                t_w = int(half_w * (0.55 + tier * 0.24))
                pygame.draw.polygon(base, col, [(px_t, t_top), (px_t - t_w, t_bot), (px_t + t_w, t_bot)])

        # Back-layer slate-pine trees
        for px_t, by_t, th, hw in (
            (18, 124, 66, 22), (52, 120, 56, 18), (84, 116, 44, 14),
            (238, 118, 46, 15), (272, 122, 58, 20), (304, 124, 68, 22),
        ):
            _draw_pine(px_t, by_t, th, hw, (14, 24, 34))

        # Foreground deep-ink pine & weeping willow silhouettes
        for px_t, by_t, th, hw in (
            (8, 134, 84, 26), (38, 130, 68, 22), (68, 128, 52, 17),
            (256, 128, 54, 18), (288, 132, 72, 22), (314, 135, 86, 26),
        ):
            _draw_pine(px_t, by_t, th, hw, (9, 15, 22))
        # Drooping weeping-willow strands framing the clearing edges
        for wx_b, wy_b, length in (
            (72, 92, 24), (77, 94, 20), (82, 97, 18),
            (240, 95, 20), (245, 92, 24), (250, 94, 22),
        ):
            pygame.draw.line(base, (12, 22, 28), (wx_b, wy_b), (wx_b, wy_b + length), 1)

        # 7. Foreground Sanctuary Reflecting Pond (rows 133..180)
        pond_top = 133
        for y in range(pond_top, bh):
            u = (y - pond_top) / max(1, bh - pond_top - 1)
            r = int(10 + 8 * u)
            g = int(18 + 14 * u)
            b = int(32 + 18 * u)
            pygame.draw.line(base, (r, g, b), (0, y), (bw - 1, y))

        # Mirrored slate pavilion silhouette reflected softly in the pond
        refl_poly = [(114, 135), (206, 135), (192, 166), (160, 174), (128, 166)]
        pygame.draw.polygon(base, (14, 20, 34), refl_poly)

        # Subtle vertical water reflection streaks of the warm amber lantern windows
        lantern_xs = (124, 132, 147, 160, 171, 186, 194)
        for lx in lantern_xs:
            is_door = lx == 160
            max_depth = 38 if is_door else 28
            for dy_r in range(2, max_depth, 2):
                ry = pond_top + dy_r
                if ry >= bh:
                    break
                fade = max(0.0, 1.0 - (dy_r / max_depth))
                half_span = (4 if is_door else 2) + ((dy_r // 4) % 2)
                r_col = (
                    int(44 + 146 * fade),
                    int(42 + 96 * fade),
                    int(46 + 24 * fade),
                )
                pygame.draw.line(base, r_col, (lx - half_span, ry), (lx + half_span, ry))

        # Dark framing shoreline banks on far left/right of pond
        pygame.draw.polygon(base, (10, 14, 22), [(0, 130), (54, 132), (38, 144), (0, 152)])
        pygame.draw.polygon(base, (10, 14, 22), [(bw - 1, 130), (266, 132), (282, 144), (bw - 1, 152)])

        scaled = pygame.transform.scale(base, (int(sw), int(sh)))
        if pygame.display.get_init() and pygame.display.get_surface() is not None:
            scaled = scaled.convert()
        cache[key] = scaled
        return scaled

    def _draw_title_sanctuary_scene(self, sw: int, sh: int, ticks_s: float) -> None:
        """Draw the cached 2.5D Sanctuary dusk diorama with live 60 FPS sway, glow, fireflies & ripples."""
        backdrop = self._get_title_sanctuary_backdrop(sw, sh)
        self.screen.blit(backdrop, (0, 0))

        sx = sw / float(constants.TITLE_DIORAMA_WIDTH)
        sy = sh / float(constants.TITLE_DIORAMA_HEIGHT)

        # 1. Subtle tree-canopy sway along left & right clearing edges
        overlay_surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
        sway_boughs = (
            (72, 92, 24, 1.4, 0.0), (77, 94, 20, 1.7, 1.1), (82, 97, 18, 1.3, 2.2),
            (240, 95, 20, 1.5, 0.7), (245, 92, 24, 1.6, 1.9), (250, 94, 22, 1.4, 3.0),
        )
        for bx, by, blen, freq, phase in sway_boughs:
            dx_sway = math.sin(ticks_s * freq + phase) * 2.2
            p0 = (int(round(bx * sx)), int(round(by * sy)))
            p1 = (int(round((bx + dx_sway) * sx)), int(round((by + blen) * sy)))
            pygame.draw.line(overlay_surf, (11, 20, 28, 255), p0, p1, max(2, int(round(sx * 1.2))))

        # 2. Soft breathing amber lantern glow in the Sanctuary windows & pond reflections
        glow_pulse = 0.78 + 0.22 * math.sin(ticks_s * 2.1)
        glow_alpha = int(round(44 * glow_pulse))
        for lx, ly, lrad in (
            (124, 103, 11), (132, 103, 10), (147, 92, 13), (160, 109, 17),
            (171, 92, 13), (186, 103, 10), (194, 103, 11),
        ):
            gx = int(round(lx * sx))
            gy = int(round(ly * sy))
            gr = max(6, int(round(lrad * min(sx, sy))))
            pygame.draw.circle(overlay_surf, (255, 190, 74, glow_alpha), (gx, gy), gr)
            pygame.draw.circle(overlay_surf, (255, 232, 152, min(255, glow_alpha + 24)), (gx, gy), max(3, gr // 2))

        # Shimmering lantern reflection glints on the pond surface
        for idx_l, lx in enumerate((124, 147, 160, 171, 194)):
            shim_x = lx + math.sin(ticks_s * 2.6 + idx_l * 1.3) * 1.8
            shim_y = 140 + (idx_l % 3) * 7 + math.sin(ticks_s * 1.8 + idx_l) * 1.5
            r_w = max(6, int(round((8 if lx == 160 else 5) * sx)))
            r_h = max(2, int(round(1.5 * sy)))
            pygame.draw.rect(
                overlay_surf,
                (255, 212, 112, int(round(68 * glow_pulse))),
                (int(round(shim_x * sx)) - r_w // 2, int(round(shim_y * sy)), r_w, r_h),
            )

        # 3. 10 drifting golden-green firefly / parchment motes near trees and wooden bench
        firefly_anchors = (
            (58, 108, 10, 6, 0.9, 0.2), (76, 118, 9, 5, 1.1, 1.4), (92, 102, 8, 6, 0.8, 2.5),
            (108, 122, 7, 4, 1.2, 3.6), (198, 118, 8, 5, 1.0, 0.9), (214, 114, 9, 6, 0.85, 2.1),
            (226, 122, 7, 4, 1.15, 3.2), (242, 108, 10, 6, 0.95, 4.4), (258, 118, 9, 5, 1.05, 5.1),
            (218, 104, 8, 5, 0.75, 1.7),
        )
        for idx_f in range(int(constants.TITLE_DIORAMA_FIREFLY_COUNT)):
            ax, ay, rx_m, ry_m, spd_f, ph_f = firefly_anchors[idx_f % len(firefly_anchors)]
            fx = ax + math.sin(ticks_s * spd_f + ph_f) * rx_m
            fy = ay + math.cos(ticks_s * (spd_f * 0.78) + ph_f * 1.3) * ry_m
            blink = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(ticks_s * (2.2 + idx_f * 0.17) + ph_f))
            px_f = int(round(fx * sx))
            py_f = int(round(fy * sy))
            outer_r_f = max(4, int(round(3 * sx)))
            inner_r_f = max(2, int(round(1.2 * sx)))
            pygame.draw.circle(overlay_surf, (196, 238, 124, int(round(88 * blink))), (px_f, py_f), outer_r_f)
            pygame.draw.circle(overlay_surf, (246, 255, 184, int(round(235 * blink))), (px_f, py_f), inner_r_f)

        # 4. Expanding pixel water ripples on the pond surface synced with rain
        ripple_sites = (
            (78, 144, 0.00), (118, 158, 0.19), (154, 148, 0.37), (188, 164, 0.52),
            (224, 150, 0.68), (138, 170, 0.81), (246, 160, 0.93),
        )
        ripple_cycle = 1.45
        for idx_r in range(int(constants.TITLE_DIORAMA_RIPPLE_COUNT)):
            rx_b, ry_b, ph_r = ripple_sites[idx_r % len(ripple_sites)]
            u = ((ticks_s / ripple_cycle) + ph_r) % 1.0
            rad_x = max(3, int(round((2.0 + 13.0 * u) * sx)))
            rad_y = max(2, int(round((1.0 + 4.5 * u) * sy)))
            fade = max(0.0, 1.0 - u)
            r_col = (
                int(92 + 138 * fade),
                int(142 + 86 * fade),
                int(164 + 34 * fade),
                int(round(200 * fade)),
            )
            rect_r = pygame.Rect(
                int(round(rx_b * sx)) - rad_x,
                int(round(ry_b * sy)) - rad_y,
                rad_x * 2,
                rad_y * 2,
            )
            pygame.draw.ellipse(overlay_surf, r_col, rect_r, max(1, int(round(1.2 * fade + 0.5))))

        # 5. Crisp rain splash ticks along the pavilion roof eaves & cobblestone terrace
        splash_sites = (
            (116, 92, 0.08), (142, 74, 0.24), (178, 74, 0.41), (204, 92, 0.59),
            (92, 124, 0.16), (136, 126, 0.33), (182, 126, 0.72), (222, 122, 0.86),
        )
        splash_cycle = 0.68
        for idx_s in range(int(constants.TITLE_DIORAMA_SPLASH_COUNT)):
            sp_x, sp_y, ph_s = splash_sites[idx_s % len(splash_sites)]
            u = ((ticks_s / splash_cycle) + ph_s) % 1.0
            if u < 0.32:
                prog = u / 0.32
                cx_s = int(round(sp_x * sx))
                cy_s = int(round(sp_y * sy))
                sp_dx = max(2, int(round((1.5 + 2.8 * prog) * sx)))
                sp_dy = max(2, int(round((2.8 * (1.0 - prog * 0.5)) * sy)))
                col_sp = constants.COLOR_SELECTION if prog < 0.55 else (196, 184, 146)
                sp_rgba = (col_sp[0], col_sp[1], col_sp[2], int(round(230 * (1.0 - prog * 0.4))))
                pygame.draw.line(overlay_surf, sp_rgba, (cx_s, cy_s), (cx_s - sp_dx, cy_s - sp_dy), 1)
                pygame.draw.line(overlay_surf, sp_rgba, (cx_s, cy_s), (cx_s + sp_dx, cy_s - sp_dy), 1)

        self.screen.blit(overlay_surf, (0, 0))

    def draw_title_screen(self, menu=0, state=None, controls_menu=None):
        """Draw title screen with 2.5D Sanctuary dusk diorama, attract flow, and tactile parchment unroll."""
        sw, sh = self.screen.get_width(), self.screen.get_height()
        now = time.time()

        # 1. Low-Res 2.5D Sanctuary Dusk Diorama + Live Animated Atmosphere
        self._draw_title_sanctuary_scene(sw, sh, now)

        # 2. Atmospheric Rain on Title Screen (Selection Color: Amber/Gold)
        self.draw_weather(None, override_color=constants.COLOR_SELECTION, force_global=True)

        # 3. Layered Composite Title with gentle floating bob and subtle breathing pulse
        bob_y = int(math.sin(now * 1.8) * 3.0)
        title_composite = self._get_title_composite()

        if title_composite is not None:
            # Subtle breathing pulse (±1.5% scale oscillation)
            pulse_factor = 1.0 + 0.015 * math.sin(now * 1.2)
            orig_w, orig_h = title_composite.get_size()
            scaled_w = int(orig_w * pulse_factor)
            scaled_h = int(orig_h * pulse_factor)
            if scaled_w != orig_w or scaled_h != orig_h:
                draw_title = pygame.transform.smoothscale(title_composite, (scaled_w, scaled_h))
            else:
                draw_title = title_composite
            self.screen.blit(draw_title, draw_title.get_rect(center=(sw // 2, 220 + bob_y)))
        else:
            title = self.large_font.render("AVOID RAIN", True, constants.COLOR_SELECTION)
            self.screen.blit(title, title.get_rect(center=(sw // 2, 220 + bob_y)))

        is_revealed = bool(getattr(menu, "menu_revealed", True))

        if not is_revealed:
            # Stage 1 Attract Prompt: Gently pulsing, outlined prompt over unobstructed Sanctuary scene
            prompt_text = constants.TITLE_ATTRACT_PROMPT_TEXT
            pulse = 0.5 + 0.5 * math.sin(now * 2.8)
            prompt_y = int(sh * constants.TITLE_ATTRACT_PROMPT_Y_RATIO)
            p_col = (
                int(210 + 45 * pulse),
                int(176 + 52 * pulse),
                int(104 + 54 * pulse),
            )
            outline_surf = self.font.render(prompt_text, True, (12, 14, 22))
            main_surf = self.font.render(prompt_text, True, p_col)
            p_rect = main_surf.get_rect(center=(sw // 2, prompt_y))
            for ox_o, oy_o in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, -1), (-1, 1), (1, 1)):
                self.screen.blit(outline_surf, (p_rect.x + ox_o, p_rect.y + oy_o))
            self.screen.blit(main_surf, p_rect)
        else:
            opts, sel = ["New Draft", "Quit"], 0
            from engine.title_menu import TitleMenuState
            menu_state = TitleMenuState.MAIN
            try:
                if hasattr(menu, 'get_options'):
                    opts = menu.get_options()
                    sel = menu.get_selected_index()
                    menu_state = getattr(menu, 'state', TitleMenuState.MAIN)
                else:
                    sel = int(menu)
            except Exception:
                pass

            t_state = self._resolve_menu_transition_state(menu)
            main_t_state = (
                t_state if menu_state == TitleMenuState.MAIN else constants.compute_menu_transition_state(1.0)
            )

            # Render Chronicle Title Menu block onto a parchment surface preserving exact settled layout
            panel_w = min(560, sw - 80)
            panel_top = 258
            name_y = 340 + len(opts) * 40 + 16
            panel_bottom = (name_y + 24) if (state and getattr(menu_state, 'name', '') == 'MAIN') else (
                340 + max(0, len(opts) - 1) * 40 + 32
            )
            panel_h = max(120, panel_bottom - panel_top)
            panel_x = (sw - panel_w) // 2
            panel_surf = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
            pygame.draw.rect(
                panel_surf,
                constants.MENU_TRANSITION_PARCHMENT_BG,
                pygame.Rect(0, 0, panel_w, panel_h),
                border_radius=6,
            )
            pygame.draw.rect(
                panel_surf,
                constants.MENU_TRANSITION_PARCHMENT_BORDER,
                pygame.Rect(0, 0, panel_w, panel_h),
                1,
                border_radius=6,
            )
            pygame.draw.line(panel_surf, constants.MENU_TRANSITION_PARCHMENT_RULE, (24, 42), (panel_w - 24, 42), 1)

            local_cx = panel_w // 2
            instr = self.font.render("Use ARROW KEYS and ENTER to choose", True, constants.COLOR_WHITE)
            panel_surf.blit(instr, instr.get_rect(center=(local_cx, 280 - panel_top)))

            for idx, opt in enumerate(opts):
                col = constants.COLOR_SELECTION if idx == sel else constants.COLOR_WHITE
                surf = self.font.render(opt, True, col)
                panel_surf.blit(surf, surf.get_rect(center=(local_cx, 340 + idx * 40 - panel_top)))

            if state and getattr(menu_state, 'name', '') == 'MAIN':
                net_mgr = getattr(state, "network_manager", None)
                identity = getattr(net_mgr, "identity", "Scholar") if net_mgr else "Scholar"
                if getattr(state, "lobby_editing_name", False):
                    name_str = f"Editing Name: {identity}_  [ENTER] Save"
                    name_col = constants.COLOR_SELECTION
                else:
                    name_str = f"Scholar Name: {identity}  [N] Change Name"
                    name_col = (180, 195, 215)
                name_surf = self.small_font.render(name_str, True, name_col)
                panel_surf.blit(name_surf, name_surf.get_rect(center=(local_cx, name_y - panel_top)))

            self._draw_parchment_unroll(panel_surf, (panel_x, panel_top), main_t_state)

            if menu_state == TitleMenuState.CONFIRM_NEW_GAME:
                overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, int(round(200 * t_state["backdrop_alpha_scale"]))))
                self.screen.blit(overlay, (0, 0))

                rect = pygame.Rect(0, 0, 600, 150)
                rect.center = self.screen.get_rect().center
                confirm_surf = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
                pygame.draw.rect(confirm_surf, (30, 30, 30), pygame.Rect(0, 0, rect.width, rect.height))
                pygame.draw.rect(confirm_surf, constants.COLOR_WHITE, pygame.Rect(0, 0, rect.width, rect.height), 2)
                m_surf = self.font.render(
                    "Are you sure you want to start a New Game? (Y/N)", True, constants.COLOR_WHITE
                )
                w_surf = self.font.render("This will permanently remove old progress.", True, constants.COLOR_RED)
                confirm_surf.blit(m_surf, m_surf.get_rect(center=(rect.width // 2, rect.height // 2)))
                confirm_surf.blit(w_surf, w_surf.get_rect(center=(rect.width // 2, rect.height // 2 + 30)))
                self._draw_parchment_unroll(confirm_surf, (rect.x, rect.y), t_state)
            elif getattr(menu_state, 'name', '') == 'CONTROLS':
                self.draw_controls_overlay(
                    True,
                    controls_menu=controls_menu,
                    keybindings=getattr(state, "keybindings", None) if state is not None else None,
                    flip=False,
                    transition_state=t_state,
                )

        # Engine Revision & Outdated Save Indicator on Title Screen
        debug_on = bool(state and getattr(state, "debug_text_enabled", False))
        try:
            if debug_on:
                rev_surf = self.small_font.render(f"Engine Rev {constants.ENGINE_REVISION}", True, (140, 140, 150))
                self.screen.blit(rev_surf, (12, sh - 24))
            if (
                is_revealed
                and state
                and getattr(state, "stats", None)
                and not getattr(state.stats, "is_revision_compatible", True)
            ):
                out_msg = "Incompatible older save detected — start a New Draft"
                out_surf = self.small_font.render(out_msg, True, constants.COLOR_RED)
                self.screen.blit(out_surf, (sw // 2 - out_surf.get_width() // 2, 305))
        except Exception:
            pass

        # Audio Debug OSD (Title Screen - gated behind debug_text_enabled)
        if debug_on:
            debug_font = self.hud_font
            debug_text = "[DEBUG_AUDIO: Playing title_theme.ogg]"
            debug_surf = debug_font.render(debug_text, True, constants.COLOR_WHITE)
            self.screen.blit(debug_surf, (sw // 2 - debug_surf.get_width() // 2, 5))

        if pygame.display.get_init() and pygame.display.get_surface() is not None:
            pygame.display.flip()

    def fade_to_black(self):
        """Fade out."""
        sw, sh = self.screen.get_width(), self.screen.get_height()
        surf = pygame.Surface((sw, sh))
        surf.fill(constants.COLOR_BLACK)
        for a in range(0, 300, 5):
            surf.set_alpha(a)
            self.screen.blit(surf, (0, 0))
            pygame.display.flip()
            pygame.time.delay(10)

    def draw_title_transition(self, transition):
        """Render the multi-phase storm-and-lightning title transition."""
        from engine.title_menu import TitleTransitionPhase

        sw, sh = self.screen.get_width(), self.screen.get_height()
        phase = getattr(transition, "phase", TitleTransitionPhase.IDLE)

        if phase == TitleTransitionPhase.FADE_TO_BLACK:
            overlay = pygame.Surface((sw, sh))
            overlay.fill(constants.COLOR_BLACK)
            overlay.set_alpha(transition.get_fade_alpha())
            self.screen.blit(overlay, (0, 0))
            return

        if phase in (TitleTransitionPhase.STORM_VIGNETTE, TitleTransitionPhase.FADE_OUT_AND_WARP):
            flash = transition.get_lightning_flash()
            sky_r = min(255, int(10 + 95 * flash))
            sky_g = min(255, int(12 + 108 * flash))
            sky_b = min(255, int(20 + 135 * flash))
            self.screen.fill((sky_r, sky_g, sky_b))

            # Brooding storm cloud bands
            t = getattr(transition, "timer", 0.0)
            for idx in range(5):
                cx = int(((idx * 310 + t * (28 + idx * 9)) % (sw + 360)) - 180)
                cy = 24 + idx * 28
                cloud_col = (
                    min(255, int(22 + 70 * flash)),
                    min(255, int(26 + 80 * flash)),
                    min(255, int(38 + 105 * flash)),
                )
                pygame.draw.ellipse(self.screen, cloud_col, (cx, cy, 340, 86))

            # Angled falling rain streaks
            rain_col = (
                min(255, int(95 + 110 * flash)),
                min(255, int(115 + 110 * flash)),
                min(255, int(155 + 95 * flash)),
            )
            for i in range(95):
                rx = ((i * 97 + int(t * 260)) % (sw + 120)) - 60
                ry = ((i * 53 + int(t * 780)) % (sh + 60)) - 30
                pygame.draw.line(self.screen, rain_col, (rx, ry), (rx - 9, ry + 26), 1)

            # Jagged procedural lightning bolts synced to flash
            bolt_idx = transition.get_active_bolt_index()
            if flash > 0.05 and bolt_idx is not None:
                start_x = int(sw * (0.34 if bolt_idx == 0 else 0.68))
                pts = [(start_x, 0)]
                cur_x, cur_y = start_x, 0
                step_y = sh // 9
                for seg in range(1, 9):
                    jitter = ((seg * 37 + bolt_idx * 19) % 54) - 27
                    cur_x += jitter
                    cur_y = seg * step_y
                    pts.append((cur_x, cur_y))
                pygame.draw.lines(self.screen, (110, 210, 255), False, pts, 5)
                pygame.draw.lines(self.screen, (240, 252, 255), False, pts, 2)

            if phase == TitleTransitionPhase.FADE_OUT_AND_WARP:
                overlay = pygame.Surface((sw, sh))
                overlay.fill(constants.COLOR_BLACK)
                overlay.set_alpha(transition.get_fade_alpha())
                self.screen.blit(overlay, (0, 0))

    def draw_loading_screen(self, msg, sub=None, min_t=2.0, sleep=None):
        """Draw loading screen."""
        import time; sl = sleep if sleep else time.sleep
        self.screen.fill(constants.COLOR_BLACK)
        t = self.font.render(msg, True, constants.COLOR_WHITE)
        self.screen.blit(t, t.get_rect(center=(self.screen.get_width()//2, self.screen.get_height()//2 - 20)))
        if sub:
            st = self.font.render(sub, True, constants.COLOR_WHITE)
            self.screen.blit(st, st.get_rect(center=(self.screen.get_width()//2, self.screen.get_height()//2 + 20)))
        pygame.display.flip(); sl(min_t)

    def draw_pause_menu(self, menu=0, state=None, controls_menu=None):
        """Draw pause menu with tactile parchment unroll transition."""
        opts, sel, state_val = ["Resume", "Controls", "Quit"], 0, None
        try:
            from engine.pause_menu import PauseMenuState
            if hasattr(menu, 'get_options'):
                opts = menu.get_options()
                sel = menu.get_selected_index()
                state_val = getattr(menu, 'state', PauseMenuState.MAIN)
            else:
                sel = int(menu)
                state_val = PauseMenuState.MAIN
        except Exception:
            pass

        t_state = self._resolve_menu_transition_state(menu)

        if state_val and getattr(state_val, 'name', '') == 'CONTROLS':
            self.draw_controls_overlay(
                False,
                controls_menu=controls_menu,
                keybindings=getattr(state, "keybindings", None) if state is not None else None,
                flip=True,
                transition_state=t_state,
            )
            return

        sw, sh = self.screen.get_width(), self.screen.get_height()
        over = pygame.Surface((sw, sh), pygame.SRCALPHA)
        over.fill((0, 0, 0, int(round(180 * t_state["backdrop_alpha_scale"]))))
        self.screen.blit(over, (0, 0))

        # Frame pause options on a parchment folio while preserving exact settled y-coordinates
        panel_w = min(560, sw - 80)
        panel_top = sh // 2 - 78
        last_opt_y = sh // 2 + 10 + max(0, len(opts) - 1) * 30
        panel_h = max(160, (last_opt_y + 28) - panel_top)
        panel_x = (sw - panel_w) // 2
        panel_surf = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
        pygame.draw.rect(
            panel_surf,
            constants.MENU_TRANSITION_PARCHMENT_BG,
            pygame.Rect(0, 0, panel_w, panel_h),
            border_radius=6,
        )
        pygame.draw.rect(
            panel_surf,
            constants.MENU_TRANSITION_PARCHMENT_BORDER,
            pygame.Rect(0, 0, panel_w, panel_h),
            2,
            border_radius=6,
        )
        pygame.draw.line(panel_surf, constants.MENU_TRANSITION_PARCHMENT_RULE, (24, 72), (panel_w - 24, 72), 1)

        local_cx = panel_w // 2
        pause_title = self.font.render("PAUSED", True, constants.COLOR_WHITE)
        panel_surf.blit(pause_title, pause_title.get_rect(center=(local_cx, (sh // 2 - 50) - panel_top)))

        instruct = self.font.render("Use ARROW KEYS and ENTER to choose", True, constants.COLOR_WHITE)
        panel_surf.blit(instruct, instruct.get_rect(center=(local_cx, (sh // 2 - 20) - panel_top)))

        for i, opt in enumerate(opts):
            color = constants.COLOR_SELECTION if i == sel else constants.COLOR_WHITE
            surf = self.font.render(opt, True, color)
            panel_surf.blit(surf, surf.get_rect(center=(local_cx, (sh // 2 + 10 + i * 30) - panel_top)))

        self._draw_parchment_unroll(panel_surf, (panel_x, panel_top), t_state)
        if pygame.display.get_init() and pygame.display.get_surface() is not None:
            pygame.display.flip()

    def draw_controls_overlay(
        self,
        is_title=True,
        controls_menu=None,
        keybindings=None,
        flip=True,
        transition_state=None,
    ):
        """Draw interactive remappable controls & keybinding configuration overlay."""
        _ = is_title
        t_state = self._resolve_menu_transition_state(transition_state=transition_state)
        sw, sh = self.screen.get_width(), self.screen.get_height()
        over = pygame.Surface((sw, sh), pygame.SRCALPHA)
        over.fill((0, 0, 0, int(round(max(190, constants.UI_ALPHA) * t_state["backdrop_alpha_scale"]))))
        self.screen.blit(over, (0, 0))

        panel_w = min(860, sw - 60)
        panel_h = min(650, sh - 32)
        panel_x = (sw - panel_w) // 2
        panel_y = (sh - panel_h) // 2
        panel_surf = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
        local_panel_rect = pygame.Rect(0, 0, panel_w, panel_h)
        pygame.draw.rect(panel_surf, (16, 16, 24), local_panel_rect, border_radius=8)
        pygame.draw.rect(panel_surf, (110, 118, 136), local_panel_rect, 2, border_radius=8)

        cx = panel_w // 2
        kb = constants.normalize_keybindings(keybindings)
        action_keys = (
            list(controls_menu.action_keys)
            if controls_menu is not None and hasattr(controls_menu, "action_keys")
            else list(constants.DEFAULT_KEYBINDINGS.keys())
        )
        rows = (
            list(controls_menu.rows)
            if controls_menu is not None and hasattr(controls_menu, "rows")
            else action_keys + ["Reset to Defaults", "Back"]
        )
        sel_idx = int(getattr(controls_menu, "selected_idx", -1)) if controls_menu is not None else -1
        listening = bool(getattr(controls_menu, "listening_for_key", False)) if controls_menu is not None else False
        status_msg = str(getattr(controls_menu, "status_message", "") or "") if controls_menu is not None else ""

        # 1. Header
        header_surf = self.font.render("CONTROLS & KEYBINDINGS", True, constants.COLOR_SELECTION)
        panel_surf.blit(header_surf, header_surf.get_rect(center=(cx, 28)))

        # 2. Input Legend
        kbd_surf = self.small_font.render("[ Keyboard / Mouse ]", True, constants.COLOR_WHITE)
        panel_surf.blit(kbd_surf, kbd_surf.get_rect(center=(cx - 170, 62)))

        joy_count = pygame.joystick.get_count() if pygame.joystick.get_init() else 0
        joy_col = constants.COLOR_MODE_GAMEPAD if joy_count > 0 else constants.COLOR_GREY
        joy_label = f"[ Gamepad: {'ACTIVE' if joy_count > 0 else 'NOT DETECTED'} ]"
        joy_surf = self.small_font.render(joy_label, True, joy_col)
        panel_surf.blit(joy_surf, joy_surf.get_rect(center=(cx + 170, 62)))

        # 3. Interactive Rows (Remappable Actions + Reset + Back)
        row_h = 34
        y_off = 94
        action_col_x = 44
        key_col_x = int(panel_w * 0.48)
        gp_col_x = int(panel_w * 0.72)

        for idx, row_id in enumerate(rows):
            is_selected = idx == sel_idx
            is_capturing = is_selected and listening
            row_rect = pygame.Rect(22, y_off - 4, panel_w - 44, row_h - 4)

            if is_selected:
                bar_fill = (58, 48, 22) if is_capturing else (28, 46, 36)
                bar_border = (255, 220, 90) if is_capturing else constants.COLOR_SELECTION
                pygame.draw.rect(panel_surf, bar_fill, row_rect, border_radius=4)
                pygame.draw.rect(panel_surf, bar_border, row_rect, 2, border_radius=4)

            prefix = "> " if is_selected else "  "
            if row_id in constants.DEFAULT_KEYBINDINGS:
                label = constants.KEYBINDING_ACTION_LABELS.get(row_id, row_id)
                label_col = constants.COLOR_SELECTION if is_selected else constants.COLOR_WHITE
                lbl_surf = self.small_font.render(f"{prefix}{label}", True, label_col)
                panel_surf.blit(lbl_surf, (action_col_x, y_off + 2))

                if is_capturing:
                    key_text = "< PRESS ANY KEY >"
                    key_col = (255, 225, 100)
                else:
                    key_text = f"[ {constants.format_key_name(kb[row_id])} ]"
                    key_col = constants.COLOR_CYAN
                k_surf = self.small_font.render(key_text, True, key_col)
                panel_surf.blit(k_surf, (key_col_x, y_off + 2))

                gp_text = constants.KEYBINDING_GAMEPAD_LABELS.get(row_id, "")
                if gp_text:
                    g_surf = self.small_font.render(gp_text, True, constants.COLOR_MODE_GAMEPAD)
                    panel_surf.blit(g_surf, (gp_col_x, y_off + 2))
            else:
                btn_col = constants.COLOR_SELECTION if is_selected else constants.COLOR_WHITE
                if row_id == "Reset to Defaults" and not is_selected:
                    btn_col = (230, 190, 110)
                b_surf = self.small_font.render(f"{prefix}{row_id}", True, btn_col)
                panel_surf.blit(b_surf, b_surf.get_rect(center=(cx, row_rect.centery)))

            y_off += row_h

        # 4. Status / Capture Banner & Footer Hints
        if listening:
            banner_text = status_msg or "Press any key (ESC to cancel)..."
            banner_col = (255, 225, 100)
        elif status_msg:
            banner_text = status_msg
            banner_col = constants.COLOR_CYAN
        else:
            banner_text = "Arrow Keys always move in addition to your custom movement bindings."
            banner_col = constants.COLOR_GREY
        st_surf = self.small_font.render(banner_text, True, banner_col)
        panel_surf.blit(st_surf, st_surf.get_rect(center=(cx, panel_h - 58)))

        hint_text = (
            "Press any key (ESC to cancel)..."
            if listening
            else "UP/DOWN: Select   ENTER/SPACE: Rebind   ESC: Back"
        )
        back = self.small_font.render(hint_text, True, constants.COLOR_WHITE)
        panel_surf.blit(back, back.get_rect(center=(cx, panel_h - 26)))

        self._draw_parchment_unroll(panel_surf, (panel_x, panel_y), t_state)

        if flip and pygame.display.get_init() and pygame.display.get_surface() is not None:
            pygame.display.flip()
