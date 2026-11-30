# copyright 2026 Dustin Massop, License: GPLv2
"""
Weather System: The Bleed (The Redacting Circle).
Handles the spatial contraction logic and exposure damage.
Supports multiple boss phases (Night 1, Night 2) and The Dilution.
"""
import math
import time
from constants import (
    TILE_SIZE, WEATHER_WAIT_DURATION, WEATHER_SHRINK_DURATION,
    NET_WEATHER_DEAD_RECKON_MAX_SEC,
    TILE_STRUCTURE, TILE_RESPITE,
    RAIN_AUDIO_WARNING_BUFFER, RAIN_AUDIO_APPROACH_MAX,
    RAIN_AUDIO_INSIDE_MIN, RAIN_AUDIO_INSIDE_MAX,
    RAIN_AUDIO_INSIDE_RAMP_DIST, RAIN_AUDIO_BOSS_FADE_DURATION,
)

class WeatherManager:
    def __init__(self, boss_coords_list=None):
        self.reset(boss_coords_list)

    def reset(self, boss_coords_list=None):
        """Restore weather system to initial run-start parameters."""
        self.boss_coords_list = boss_coords_list or []
        self.current_boss_idx = 0
        
        self.bleed_state = "GRACE_PERIOD"
        self.grace_timer = 60.0  # 1-minute initial grace period
        self.timer = 0.0 # Reset per-phase timer
        
        # Sizing Steps (in Tiles)
        self.steps = [300.0, 120.0, 40.0]
        self.current_step_idx = 0
        self.pending_milestone_text = None
        
        # Bugfix: Initialize at massive 620.0 units (tiles)
        # 620 * 40 = 24800 pixels, covers the 17600px map
        self.active_safe_radius = 620.0 * TILE_SIZE 
        self.target_radius = self.active_safe_radius
        self.damage_enabled = True
        self.paused = False
        self.rain_dps = 2.0
        self.rain_audio_intensity = 0.0
        self.rain_boss_fade = 1.0
        self._last_weather_sync_time: float = 0.0
        self._synced_weather_center: tuple[float, float] | None = None

    def set_boss_coords_list(self, coords_list):
        """Update the list of potential boss centers."""
        self.boss_coords_list = coords_list
        self.current_boss_idx = 0

    def _get_active_center_px(self):
        """Return active safe-circle center in world pixels, falling back to synced Host center."""
        if self.boss_coords_list and 0 <= self.current_boss_idx < len(self.boss_coords_list):
            coords = self.boss_coords_list[self.current_boss_idx]
            return float(coords['x']) * TILE_SIZE, float(coords['y']) * TILE_SIZE
        if self._synced_weather_center is not None:
            return self._synced_weather_center
        return None

    def is_pos_safe(self, x, y):
        """Check if a world coordinate is currently inside the safe zone."""
        if self.bleed_state in ("DILUTION", "APPENDIX"):
            return True
        center = self._get_active_center_px()
        if center is None:
            return True
        bcx, bcy = center
        dist_sq = (x - bcx)**2 + (y - bcy)**2
        return dist_sq <= self.active_safe_radius**2

    def get_current_boss_coords(self):
        """Return the center point for the currently targeted boss arena."""
        if self.boss_coords_list and 0 <= self.current_boss_idx < len(self.boss_coords_list):
            return self.boss_coords_list[self.current_boss_idx]
        if self._synced_weather_center is not None:
            cx, cy = self._synced_weather_center
            return {"x": cx / TILE_SIZE, "y": cy / TILE_SIZE}
        return None

    def compute_target_rain_intensity(self, player_x, player_y, world=None):
        """Return distance-based target rain audio intensity in [0.0, 1.0]."""
        w_name = getattr(world, 'name', '') if world is not None else ''
        if w_name in ("sanctuary", "final_boss", "night_boss_arena"):
            return 0.0
        if self.bleed_state in ("DILUTION", "APPENDIX"):
            return 0.0
        center = self._get_active_center_px()
        if center is None:
            return 0.0

        bcx, bcy = center
        dist = math.hypot(player_x - bcx, player_y - bcy)
        signed_dist = dist - self.active_safe_radius

        if signed_dist <= -RAIN_AUDIO_WARNING_BUFFER:
            return 0.0
        if signed_dist <= 0.0:
            frac = (signed_dist + RAIN_AUDIO_WARNING_BUFFER) / RAIN_AUDIO_WARNING_BUFFER
            return (frac ** 1.5) * RAIN_AUDIO_APPROACH_MAX

        depth = min(1.0, signed_dist / RAIN_AUDIO_INSIDE_RAMP_DIST)
        return RAIN_AUDIO_INSIDE_MIN + depth * (RAIN_AUDIO_INSIDE_MAX - RAIN_AUDIO_INSIDE_MIN)

    def sync_network_state(self, w_data: dict, now: float | None = None) -> None:
        """Apply an authoritative Host weather snapshot on a Client and timestamp the sync."""
        if not isinstance(w_data, dict):
            return
        if "radius" in w_data and w_data["radius"] is not None:
            self.active_safe_radius = float(w_data["radius"])
        if "target_radius" in w_data and w_data["target_radius"] is not None:
            self.target_radius = float(w_data["target_radius"])
        state_val = w_data.get("state", w_data.get("bleed_state"))
        if state_val is not None:
            self.bleed_state = str(state_val)
        if "timer" in w_data and w_data["timer"] is not None:
            self.timer = max(0.0, float(w_data["timer"]))
        if "grace_timer" in w_data and w_data["grace_timer"] is not None:
            self.grace_timer = max(0.0, float(w_data["grace_timer"]))
        step_val = w_data.get("step_idx", w_data.get("current_step_idx"))
        if step_val is not None:
            self.current_step_idx = int(step_val)
        boss_val = w_data.get("boss_idx", w_data.get("current_boss_idx"))
        if boss_val is not None:
            self.current_boss_idx = int(boss_val)
        if "paused" in w_data:
            self.paused = bool(w_data["paused"])
        if "rain_dps" in w_data and w_data["rain_dps"] is not None:
            self.rain_dps = float(w_data["rain_dps"])
        center = w_data.get("center")
        if isinstance(center, (list, tuple)) and len(center) >= 2:
            self._synced_weather_center = (float(center[0]), float(center[1]))
        self._last_weather_sync_time = float(now) if now is not None else time.monotonic()

    def update_rain_intensity(self, dt, player, world, boss_combat_active=False):
        """Update rain_audio_intensity with boss-music fade-out and Sanctuary muting."""
        if getattr(world, 'name', '') == "sanctuary" or player is None:
            self.rain_audio_intensity = 0.0
            self.rain_boss_fade = 1.0
            return 0.0

        fade_step = dt / RAIN_AUDIO_BOSS_FADE_DURATION if RAIN_AUDIO_BOSS_FADE_DURATION > 0 else 1.0
        if boss_combat_active:
            self.rain_boss_fade = max(0.0, self.rain_boss_fade - fade_step)
        else:
            self.rain_boss_fade = min(1.0, self.rain_boss_fade + fade_step)

        px, py = player.get_center()
        target = self.compute_target_rain_intensity(px, py, world)
        self.rain_audio_intensity = max(0.0, min(1.0, target * self.rain_boss_fade))
        return self.rain_audio_intensity

    def update(
        self,
        dt,
        player,
        world,
        audio_manager=None,
        boss_combat_active=False,
        is_client=False,
        now=None,
    ):
        if is_client:
            w_name = getattr(world, 'name', '') if world is not None else ''
            if w_name == "sanctuary":
                self.update_rain_intensity(dt, player, world, boss_combat_active=boss_combat_active)
                if player is not None:
                    player.is_exposed = False
                return
            if getattr(self, 'paused', False):
                if player is not None:
                    player.is_exposed = False
                self.update_rain_intensity(dt, player, world, boss_combat_active=boss_combat_active)
                return
            if w_name not in ("final_boss", "night_boss_arena"):
                cur_now = float(now) if now is not None else time.monotonic()
                if (
                    self.bleed_state == "SHRINKING"
                    and self.timer > 0.0
                    and self.active_safe_radius > self.target_radius
                    and (cur_now - self._last_weather_sync_time) <= NET_WEATHER_DEAD_RECKON_MAX_SEC
                ):
                    shrink_speed = (self.active_safe_radius - self.target_radius) / self.timer
                    self.active_safe_radius = max(
                        self.target_radius,
                        self.active_safe_radius - shrink_speed * dt,
                    )
                    self.timer = max(0.0, self.timer - dt)
            self.update_rain_intensity(dt, player, world, boss_combat_active=boss_combat_active)
            if player is not None:
                if (
                    w_name in ("final_boss", "night_boss_arena")
                    or self.bleed_state in ("DILUTION", "APPENDIX")
                    or getattr(player, 'storm_immunity_timer', 0.0) > 0.0
                ):
                    player.is_exposed = False
                else:
                    px, py = player.get_center()
                    is_outside = not self.is_pos_safe(px, py)
                    if is_outside:
                        tx, ty = int(px // TILE_SIZE), int(py // TILE_SIZE)
                        is_sheltered = False
                        grid = getattr(world, "grid", None) if world is not None else None
                        if grid and 0 <= ty < len(grid) and 0 <= tx < len(grid[0]):
                            if grid[ty][tx] in (TILE_STRUCTURE, TILE_RESPITE):
                                is_sheltered = True
                        player.is_exposed = not is_sheltered
                    else:
                        player.is_exposed = False
            return

        self.update_rain_intensity(dt, player, world, boss_combat_active=boss_combat_active)

        # Hub Isolation Rule: Weather system completely freezes in the Sanctuary
        if getattr(world, 'name', '') == "sanctuary":
            return

        # Marginalia Weather Lock Rule: Freeze timers and suppress exposure damage while paused
        if getattr(self, 'paused', False):
            if player is not None:
                player.is_exposed = False
            return
            
        # Final Boss Arena Isolation: Weather remains dormant until victory
        if getattr(world, 'name', '') in ("final_boss", "night_boss_arena") and self.bleed_state != "DILUTION":
            self.active_safe_radius = 1000000.0
            return

        if self.bleed_state == "DILUTION":
            # Temporary safety interlude
            self.active_safe_radius = 1000000.0
            self.timer -= dt
            if self.timer <= 0:
                # Progress to next boss if available
                if self.current_boss_idx + 1 < len(self.boss_coords_list):
                    self.current_boss_idx += 1
                    # Full Reset for Night 2
                    self.bleed_state = "GRACE_PERIOD"
                    self.grace_timer = 60.0
                    self.current_step_idx = 0
                    self.active_safe_radius = 620.0 * TILE_SIZE
                    self.target_radius = self.active_safe_radius
                    self.pending_milestone_text = "THE SECOND DRAFT"
                else:
                    # Final Boss Phase (Appendix)
                    self.bleed_state = "APPENDIX"
            return

        if self.bleed_state == "APPENDIX":
            # Weather is permanently clear while in the appendix portal phase
            self.active_safe_radius = 1000000.0
            return

        if not self.boss_coords_list or self.current_boss_idx >= len(self.boss_coords_list):
            return

        coords = self.boss_coords_list[self.current_boss_idx]
        bcx, bcy = coords['x'] * TILE_SIZE, coords['y'] * TILE_SIZE

        # 1. Lifecycle State Machine
        if self.bleed_state == "GRACE_PERIOD":
            self.grace_timer -= dt
            if self.grace_timer <= 0:
                self.bleed_state = "SHRINKING"
                self.timer = WEATHER_SHRINK_DURATION
                if self.current_step_idx < len(self.steps):
                    self.target_radius = self.steps[self.current_step_idx] * TILE_SIZE
                self.pending_milestone_text = "THE INK BEGINS TO RUN"
                if audio_manager:
                    audio_manager.play_sfx("bleed_start.ogg")
                print(f"[THE BLEED] Night {self.current_boss_idx + 1}: The circle is closing.")
            return

        elif self.bleed_state == "WAIT":
            self.timer -= dt
            if self.timer <= 0:
                self.bleed_state = "SHRINKING"
                self.timer = WEATHER_SHRINK_DURATION
                if self.current_step_idx < len(self.steps):
                    self.target_radius = self.steps[self.current_step_idx] * TILE_SIZE
                if audio_manager:
                    audio_manager.play_sfx("bleed_start.ogg")
                if self.current_step_idx < len(self.steps):
                    print(f"[THE BLEED] The circle is closing. Target radius: {self.steps[self.current_step_idx]} units")
        
        elif self.bleed_state == "SHRINKING":
            if self.timer > 0:
                shrink_speed = (self.active_safe_radius - self.target_radius) / self.timer
                self.active_safe_radius -= shrink_speed * dt
                self.timer -= dt
            
            if self.timer <= 0:
                self.active_safe_radius = self.target_radius
                self.current_step_idx += 1
                
                if self.current_step_idx >= len(self.steps):
                    self.bleed_state = "CLAMPED"
                    self.pending_milestone_text = "THE FINAL PARAGRAPH LOCKS"
                    print("[THE BLEED] The circle has reached finality.")
                else:
                    self.bleed_state = "WAIT"
                    self.timer = 40.0 
                    print("[THE BLEED] The circle has paused.")

        # 2. Exposure Damage Logic
        px, py = player.get_center()
        dist_sq = (px - bcx)**2 + (py - bcy)**2
        is_outside = dist_sq > self.active_safe_radius**2
        
        player.is_exposed = False
        if getattr(player, 'storm_immunity_timer', 0.0) > 0.0:
            return
        if is_outside and self.damage_enabled:
            tx, ty = int(px // TILE_SIZE), int(py // TILE_SIZE)
            is_sheltered = False
            if 0 <= ty < len(world.grid) and 0 <= tx < len(world.grid[0]):
                tile_type = world.grid[ty][tx]
                if tile_type in (TILE_STRUCTURE, TILE_RESPITE):
                    is_sheltered = True
            
            if not is_sheltered:
                player.is_exposed = True
                damage = float(getattr(self, 'rain_dps', 2.0)) * dt
                player.take_damage(damage, bypass_stagger=True)

    def is_boss_spawn_ready(self):
        """Rule: Night Boss doesn't spawn until the circle is closed."""
        return self.bleed_state in ("CLAMPED", "BOSS_PHASE")

    def lock_circle_for_boss(self, boss_alive):
        """Rule: Lock the circle in closed position until Night Boss is defeated."""
        if boss_alive and self.bleed_state == "CLAMPED":
            self.bleed_state = "BOSS_PHASE"
        elif not boss_alive and self.bleed_state == "BOSS_PHASE":
            self.trigger_dilution()

    def trigger_dilution(self):
        """Transition into Act III: The Dilution (Temporary interlude)."""
        self.bleed_state = "DILUTION"
        self.timer = 10.0 # 10 seconds of safe blue rain
        self.pending_milestone_text = "THE MARGINS CLEAR"
        print("[THE BLEED] The ink has been diluted. The margins clear.")

    def to_dict(self):
        """Serialize weather state for saving."""
        return {
            "bleed_state": self.bleed_state,
            "grace_timer": self.grace_timer,
            "timer": getattr(self, 'timer', 0.0),
            "active_safe_radius": self.active_safe_radius,
            "target_radius": self.target_radius,
            "current_step_idx": self.current_step_idx,
            "current_boss_idx": self.current_boss_idx,
            "paused": bool(getattr(self, 'paused', False)),
            "rain_dps": float(getattr(self, 'rain_dps', 2.0)),
        }

    def from_dict(self, data):
        """Restore weather state from dictionary."""
        if not data: return
        self.bleed_state = data.get("bleed_state", "GRACE_PERIOD")
        self.grace_timer = data.get("grace_timer", 60.0)
        self.timer = data.get("timer", 0.0)
        self.active_safe_radius = data.get("active_safe_radius", self.active_safe_radius)
        self.target_radius = data.get("target_radius", self.target_radius)
        self.current_step_idx = data.get("current_step_idx", self.current_step_idx)
        self.current_boss_idx = data.get("current_boss_idx", 0)
        self.paused = bool(data.get("paused", False))
        self.rain_dps = float(data.get("rain_dps", 2.0))
