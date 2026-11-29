# Development Roadmap & Feature Backlog

## Roadmap Priorities
- **Phase 1 (Current): Core Gameplay Loop.** Focus exclusively on hostile game world mechanics: vector physics, modular assembly, enemy AI, and combat collision.
- **Phase 2 (Future): Hub & Narrative Polish.** Visual expansion of the Sanctuary, advanced NPC dialogue branching, and environment tiling sheets.

---

## Feature Backlog & Future Proposals

> **DISCLAIMER:** This document contains unimplemented features and speculative ideas. Nothing listed here is currently active or guaranteed for immediate production. This serves as a "parking lot" for high-concept mechanical and aesthetic refinements.

---

## 1. Input & Accessibility [DONE]
- **Gamepad Rumble (`Joystick.rumble()`):** [DONE] Implemented decoupled rumble impulse queueing and priority resolution on `GameState` (`trigger_rumble()`, `consume_rumble_impulse()`, `RUMBLE_PRESETS` in `constants.py` for combat hits, player damage, parries, and boss summon eruptions), a persisted `Gamepad Rumble: ON/OFF` (`rumble_enabled`) Pause Menu toggle, and guarded `dispatch_gamepad_rumble()` / `stop_gamepad_rumble()` dispatch in `main.py` (`tests/test_gamepad_rumble.py`).
- **Remappable Keys:** [DONE] Implemented in-game key remapping via `ControlsConfigMenu` in `ui/menu.py` and `GameState.keybindings` (accessible from Title and Pause menus and persisted in `save_data.json`).
- **Screen Shake Toggle:** [DONE] Implemented `Screen Shake: ON/OFF` in the Pause Menu (`screen_shake_enabled`), persisted in `save_data.json` and gating combat/parry camera shake impulses.

## 2. Audio & Atmosphere [DONE]
- **Noir Soundtrack:** [DROPPED] Superseded by dynamic `.ogg` biome/boss music crossfades (`AudioManager`) and distance/intensity-scaled `RAIN_LOOP_SFX`.
- **Environment Audio:** [DONE] Added seamless looping ambient `.ogg` synthesis presets and generated assets (`ambient_flame.ogg`, `ambient_water.ogg`, `ambient_author_rumble.ogg` via `generate_sfx.py`), pure directional stereo panning/attenuation math (`compute_stereo_volumes()` in `constants.py`), and a channel-capped `AudioManager.update_environment_audio()` pass (`engine/audio.py`, wired in `engine/game_state.py` and `main.py`) for Candelabras, Vitreous Fire Chalices, Wellsprings/Sanctuary pond/Aqueduct water, and the distant subterranean rumble of the Author's madness (`tests/test_environment_audio.py`).

## 3. Narrative & Visuals [DONE]
- **Layered Visual System (Ghost Indicators):** [DONE] Implement a decoupled animation system that uses abstract indicators (color tints, squashing, borders) to represent states (WOUNDED, STAGGERED, BIND) without finalized assets.
- **Logical Effect Buffer:** [DONE] Implemented via decoupled engine-side VFX queues and managers on `GameState` (`glyph_particles`, `respite_pulses`, `parry_effects`, `impact_sparks`, `slash_effects`, `active_boss_summons`, and `warp_controller`) consumed headlessly by `Renderer`.
- **Chapter Titles:** [DONE] Large typographic overlays (Typographic Bloom) when entering new modular zones and climatic weather transitions.

## 4. Technical & Navigation (Future Phases)
- **A* Pathfinding:** [DONE] Implemented a dedicated headless pathfinding engine (`engine/pathfinding.py`) allowing Actors (Enemies and NPCs) to navigate around walls and solid props autonomously.
    - **Dynamic Calculation:** Actors compute corner-safe 8-way smoothed tile routes (`find_path`, `has_line_of_sight`) for patrol navigation, chase detours, and returning to their nearest patrol marker after breaking aggro.
    - **Optimization:** Uses bounded search radius (`PATHFINDING_MAX_RADIUS_TILES`), node expansion budget (`PATHFINDING_MAX_NODES`), per-actor repath throttling, and spatial-signature cached solid-prop footprints (`get_solid_obstacle_tiles`) for 60fps performance on 440x440 grids.
    - **Obstacle Awareness:** Accounts for both static `TILE_WALL` tiles and active solid `GameObject` footprints (Bookcases, Candelabras, Rocks/Pillars, Barrels).
    - **Live Map Patrols & Breadcrumb Pursuit:** `generate_maps.py` places multi-point Stanza patrol routes (`_place_patrol_routes`) across all 7 biome segment pools with socket-scoped `route_id` namespacing in `LevelLoader.load_json_map()`. `persistent_pursuit` Marginalia hunters use A* within local search range and seamlessly fall back to player breadcrumbs + wall-phase at long range.

## 5. Network & Multiplayer Stabilization (Completed)
- **LAN Multiplayer:** [DONE] Implemented UDP broadcast (`SO_BROADCAST`), lobby discovery, and TCP socket handshake.
- **State Serialization:** [DONE] Implemented clean 20Hz state packet serialization and client coordinate interpolation.
- **Client Healing Regressions:** [DONE] Implemented input latching and authoritative TCP HEAL_EVENTs to prevent charge-drain and HP desync.
- **Respite Desync:** [DONE] Implemented RESPITE_ACTION events for authoritative resting and edification.
- **Boss Visibility:** [DONE] Host now broadcasts enemy names and dynamic interactables (Appendix Warp), and Clients correctly spawn them mid-session.
- **Combat Balance:** [DONE] Implemented hit-latching to ensure each swing only deals damage once, preventing 'instant kill' glitches.

## 6. Combat Refinement [DONE]
- **Anomalous Weapon Effects:** [DONE] Implemented passive effects for Anomalous weapons (`INK_BLEED`, `VOID_STRIKE`, `PARRY_WINDOW`, `VAMPIRISM`) in `engine/anomalous_weapon.py`.
- **Quill Pressure (Stamina):** [DROPPED] Speculative stamina rewrite incompatible with the tuned 5-Act combat pacing and boss encounters.
- **Advanced Stagger Mechanics:** [DROPPED] Speculative stagger-threshold rewrite incompatible with the tuned 5-Act combat and boss loop.

## 7. Binder Scripts (Upgrade System) [DONE]
- **Concept (`[DONE]`):** **The Binder** NPC (`'&'` in `maps/sanctuary.json`, mirrored across `constants.py`, `engine/world.py`, `tools/edit_map.py`, `generate_maps.py`, and `assets/graphics/binder.png`) acts as a procedural artisan in Sanctuary, weaving **Scripts** (e.g., *Hemming Script*, *Vellum Buckram Script*, *Serifed Edge Script*, *Rubricated Nib Script*, *Marginal Gloss Script*, *Palimpsest Ward Script*) into the Reader's frame using persistent **Margin Scraps** (`margin_scraps`, earned from Night Bosses, Marginalia events, and *The Final Author* while preserving the Closed Volume Paradox where `pages_collected` resets to `0` on Sanctuary entry).
- **Mechanics (`[DONE]`):** Implemented in `engine/binder_scripts.py` (`compile_binder_scripts`, `weave_script`, `toggle_equip_script`) and wired into `Player` (`max_hp`, `attack`, `speed`, `damage_mitigation`, `bleed`) and LAN Co-op (`get_full_player_state` / `cached_client_states`). Scripts act as tiny compilers in the margins altering stat allocations; when multiple equipped scripts touch the same stat, a **syntax conflict** occurs where the stronger magnitude wins (`ACTIVE`) and the weaker script fails (`CONFLICTED`, contributing `0`).
- **Lore Integration & Alternate Ending (`[DONE]`):** Completing the Binder's required 3-step sequence of failed/conflicted scripts (`max_hp -> attack -> damage_mitigation`) sets `story_flags["perfect_stitch_completed"] = True`; defeating *The Final Author* with the Perfect Stitch woven triggers the alternate ending (`last_run_result = "STITCH_VICTORY"`, typographic bloom `"THE INK-BLEED HALTED"`, `story_flags["ink_bleed_halted"] = True`) and unlocks new Chronicler & Binder post-run dialogue.

## 8. Atmospheric Polish & Micro-Animations [DONE]
Small, code-driven visual beats to enhance the "Scriptorium Noir" feel.
- **Enhanced Death Sequence (Text Bleaching) (`[DONE]` — `constants.py`, `engine/game_state.py`, `rendering/renderer.py`, `tests/test_death_bleaching_sequence.py`):** Replaced the static gray death overlay with a dt-driven Text Bleaching sequence (`compute_death_bleach_state()`, `GameState.get_death_bleach_state()`, `Renderer.draw_death_bleaching_sequence()`) featuring progressive C-accelerated luminance desaturation, subtle camera pull-back framing the shrinking scene inside a dark-ink manuscript margin, rising pale parchment washout and edge vignette, and staged `"TEXT BLEACHING..."` / `"FADING INTO A REJECTED DRAFT"` typographic fade-in.
- **Tactile Menu Transitions (`[DONE]` — `constants.py`, `engine/menu.py`, `engine/title_menu.py`, `engine/pause_menu.py`, `main.py`, `rendering/renderer.py`, `tests/test_tactile_menu_transitions.py`):** Added a dt-driven parchment unroll and vertical-slide transition (`ease_out_cubic()`, `compute_menu_transition_state()`, `MenuBase.update_transition()`, `Renderer._draw_parchment_unroll()`) with a fading decorative scroll roller edge across the Title Screen, Pause Menu, Confirm New Draft modal, and Controls sub-menu—preserving non-blocking input and exact settled layout geometry at `progress = 1.0`.
- **Respite Activation Pulse (`[DONE]` — `constants.py`, `engine/particles.py`, `engine/world.py`, `engine/game_state.py`, `rendering/renderer.py`, `tests/test_respite_activation_pulse.py`):** Added a decoupled, dt-driven localized typographic bloom (`RespitePulseManager`, `RespiteActivationPulse`, `RespitePulseGlyph`) featuring an expanding soft cyan-ink/parchment double ring and gently rising, swaying, fading manuscript letters/glyphs triggered whenever a Scholar rests at a Respite anchor (offline, local Client, and LAN Host `RESPITE_ACTION`), with automatic expiry and scene/warp transition cleanup.
- **Typographic Run-Start:** [DROPPED] Superseded by `InkWarpController` three-stage Ink & Fog transitions and Typographic Bloom chapter titles.

## 9. Expanded Progression & Global Leveling
- **Capability Thresholds:** Currently, the player's global 'Understanding' level strictly dictates passive damage reduction. In the future, reaching specific total level thresholds (e.g., Level 5, Level 10) should automatically unlock new capabilities or narrative dialogue paths to provide distinct progression milestones.

## 10. Marginalia Event Engine [DONE]

> **STATUS:** `[DONE]`. Implemented in `engine/marginalia_events.py`, `engine/weather.py`, `engine/world.py`, `engine/enemy.py`, `engine/game_state.py`, and `rendering/renderer.py`, with headless `engine/` execution, unified top-center `BitmapFont` banner presentation, and 20Hz UDP / framed TCP LAN co-op synchronization.

### 10.1. Core Architectural Contract (`[DONE]`)
- **Canonical Act Terminology & Roll Frequency:** Uses canonical `GameState.current_act` (`1` = Act 1 / Night 1, `2` = Act 2 / Night 2). Rolls a **20% trigger chance once per Act** (maximum **1 event in Act 1** and **1 event in Act 2**—never rolled per `120x120` macro-room segment).
- **Trigger Window (`WeatherManager.current_step_idx`):** Events may only trigger before the second storm contraction completes:
  - `weather_manager.current_step_idx < 2`
  - `weather_manager.bleed_state not in ("BOSS_PHASE", "DILUTION")`
- **Weather Lock Contract (`WeatherManager.paused`):**
  - Added `paused: bool = False` to `WeatherManager` (`engine/weather.py`).
  - While `paused = True`, freezes `grace_timer` / step `timer` progression **and** suppresses rain exposure damage (`player.is_exposed = False`) so players outside the shrinking boundary are not killed by storm bleed mid-event.
  - Restores `paused = False` immediately upon event completion, expiration, failure, or Sanctuary return.
- **Unified Event Interface & LAN Co-op Sync (`engine/marginalia_events.py` & `engine/game_state.py`):**
  - Every event implements a shared headless state contract:
    - `event_id`: Unique string identifier (e.g., `"unbound_folio"`).
    - `act_variant`: `1` or `2` (mirrors `current_act`, driving Act 2 escalation and empowered enemy variants).
    - `trigger_mode`: `"auto_safe_zone"` | `"prop_strike"` | `"pitfall_warp"` | `"hunt_timer"`.
    - `spatial_mode`: `"local"` | `"map_anchor"` | `"global_pursuit"`.
    - `time_remaining`: Float seconds remaining (or `None` for untimed events).
    - `progress`: Normalized float `0.0..1.0` or `(current, target)` counter tuple.
    - `status`: `"PENDING"` | `"ACTIVE"` | `"COMPLETED"` | `"FAILED"`.
  - `rendering/renderer.py` consumes this single schema to render one unified top-center Marginalia banner (title, act badge, progress bar/counter, and countdown) without per-event UI special cases.
  - `GameState` & `NetworkManager` replicate this compact event state block from Host to active runner Clients (excluding Waiting Scholars in Sanctuary) so all active runners see synchronized timers, objectives, and outcomes.
- **Respite Rest Persistence:**
  - Resting at a Respite (`R`) resets standard enemies and breakable props per `docs/world_and_lore.md` (*The Fresh View Cycle*), **but triggered/completed `map_anchor` events remain consumed for the rest of that Act** (`MarginaliaEventEngine.on_respite_rest()`) so players cannot farm event rewards via Rest loops.
- **Economy & Cradle Compliance (`docs/world_and_lore.md`):**
  - **Single Run Torn Pages Pool:** All Torn Page rewards and setbacks mutate the active run's Torn Pages pool (clamped at `>= 0` and resetting to `0` on Sanctuary return).
  - **Strict Economy of Review:** Events **never** grant direct Edification level-ups outside of Respite Rest.
  - **The Full-Cradle Rule:** Weapon-roll rewards check both player weapon slots; if both slots are full, they drop an **Anomalous Weapon**, otherwise they fall back to a standard Weapon (`"Refined Quill"`) or Torn Pages drop.

### 10.2. Spatial & Trigger Modes (`[DONE]`)
1. **`"local"` (Dynamic Safe-Zone Overlay):**
   - Spawns a bounded ritual ring, escort path, or encounter zone in a valid safe-zone clearing near the player.
2. **`"map_anchor"` (Prop & Sub-Arena Warp Triggers):**
   - **Prop Ambush:** Binds to an existing cluster of Breakable Barrels (`'B'`), converting the cluster into mimic enemies when the first barrel is struck (locally or via Client `DAMAGE_EVENT`).
   - **Sub-Arena Pitfall & Exit Ladder (`ReturnAnchor` Warp Stack in `engine/world.py` & `GameState`):** Stepping onto a disguised map trigger (`PitfallTrigger`, `"Suspicious Leaf Pile"`) pushes `ReturnAnchor(map_path, x, y)` onto `GameState.return_anchor_stack`, warps into a compact underground pocket arena (`"ink_well_cellar"`) while keeping overworld weather `paused = True`, and spawns an **Exit Ladder** (`ExitLadder`) warp back to the saved `(x, y)` anchor upon victory.
   - **LAN Co-op Party Warp Rule:** Triggering a sub-arena pitfall warps the **entire active runner party** into the pocket arena together and returns the **entire party** together via the Exit Ladder.
3. **`"global_pursuit"` (Relentless Map-Wide Hunter):**
   - Uses `persistent_pursuit: bool = True` on `Enemy` (`engine/enemy.py`, bypassing standard line-of-sight checks and Stanza waypoint leashing).
   - Tracks a lightweight **player movement breadcrumb trail** (`GameState.player_breadcrumbs`) with a brief wall-phase fallback if the hunter stalls against geometry.
   - *Cross-reference:* See Section 4 (**A\* Pathfinding**) for how breadcrumb pursuit serves as an interim/complementary hook until hierarchical A* is implemented.

### 10.3. Full Event Pool Catalog (Act 1 & Act 2 Variants) (`[DONE]`)

| Event | Spatial Mode | Mechanic Summary | Act 1 (`current_act == 1`) | Act 2 (`current_act == 2`) | Rewards | Failure Setback |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **The Unbound Folio** | `"local"` | Timed wave ambush inside bookmark wards | 2 enemy waves | 3 waves with Empowered Punctuation Wolves & Smears | **+3 / +5 Torn Pages + Flask refill** (+ temporary Attack Speed buff in Act 2) | Non-lethal ink knockback burst |
| **The Running Errata** | `"local"` | Mobile escort: protect a fleeing Footnote Wisp to a landmark | Standard interceptors | Faster/empowered interceptors | **Weapon drop (Anomalous if both cradle slots full, per Full-Cradle Rule)** + Torn Pages | Lingering ink hazards + drains 1 Flask charge |
| **The Censored Passage** | `"local"` | King-of-the-Hill cleansing inside a suppression obelisk zone | Static cleansing zone | Shrinking/pulsing cleansing zone | **+3 / +5 Torn Pages + 50% / 75% HP heal** (no direct Edification) | Temporary ink-mist vignette |
| **The Palimpsest Duel** | `"local"` | Elite 1v1 inside a bounded dueling ring | Overwritten Elite | Empowered Champion | **+15 / +25 run `max_hp` + Torn Pages** (+ Full-Cradle weapon roll in Act 2) | Temporary movement/reach debuff |
| **The Margin Toll** | `"local"` | Shatter scattered Ink Seals in the safe zone; each spawns ambushers | 3 Ink Seals | 4 Ink Seals | **Torn Pages + temporary storm-exposure immunity** when weather resumes | Remaining seals detonate; strips **1–2 Torn Pages** from current run pool (clamped at `0`) |
| **The Barrel Mimic Cluster** | `"map_anchor"` | Striking the first `'B'` barrel in an anchored cluster awakens mimics | 8 mimic enemies | 12 mimic enemies | **+4 / +6 Torn Pages, Flask refill, and Weapon/Consumable drop** | — (combat encounter until cleared) |
| **The Sunken Margin / Ink Well Cellar** | `"map_anchor"` | Disguised leaf-pile pitfall warps party via `ReturnAnchor` to pocket arena; victory spawns **Exit Ladder** | Act 1 cellar ambush | Act 2 cellar ambush (empowered variants) | **Pocket arena Torn Pages + Exit Ladder** return to overworld `(x, y)` | — (party remains in cellar until cleared) |
| **The Relentless Censor** | `"global_pursuit"` | 40s hunt by a `persistent_pursuit` hunter following player breadcrumbs | Act 1 Censor hunter | Act 2 Empowered Censor hunter | **Slay:** +4 / +6 Torn Pages, full Flask refill, Full-Cradle weapon roll. **Survive 40s:** partial Torn Pages + heal | Taking a redaction/lethal hit triggers a recoverable setback (Flask drain / temporary debuff) and banishes the hunter |
| **The Unblotted Margin** | `"local"` | **Rare Zero-Risk Boon (~12–15% weight of triggered events).** No enemies, no timer, no failure state | *"A Clear Footnote"*: Full HP, full Flasks, **+2 Torn Pages** | *"The Author's Grace"*: Full HP, full Flasks, **+3 Torn Pages**, + 25s **"Pristine Ink"** damage-block shield | Instant boon | None |

## 11. Seamless LAN Co-op Lifecycle [DONE]

> **STATUS:** `[DONE]`. Implements Seamless LAN Co-op on top of the Phase 1–4 LAN transport layer (`peer_id`, 4-byte length-prefixed TCP framing, non-blocking `_outbound_queue`, and main-thread `drain_network_events()` in `docs/architecture.md` Section 14) while keeping Section 5's completed stabilization milestones intact.

### 11.1. Title Screen Online/Offline Mode & Name Editing (`[DONE]`)
- **Replace Manual Lobby Flow:** Replaced the manual "Join Game" lobby flow (`TitleMenuState.LOBBY` / `ui/lobby_menu.py`) with an **Online / Offline** mode toggle (`online_mode: bool`, persisted in `save_data.json`) on the Title Screen, defaulting to **Online**.
- **Title Screen Name Editing:** Relocated `[N] Change Name` / `player_name` editing onto the Title Screen so players can customize their display `identity` before entering Sanctuary.
- **Offline Mode:** Runs purely locally with zero UDP/TCP sockets active (`network_mode == "OFFLINE"`).
- **Online Mode (Single Active LAN Session):** Assumes at most one shared co-op session per local network. Upon entering Sanctuary in Online mode (`GameState.start_seamless_lan()`), the client probes `LAN_PORT` (`55555`) for existing host broadcasts (~1.6s window):
  - **Active Host Discovered:** Automatically connects as a **Client** via framed TCP `HANDSHAKE` and spawns directly into **Sanctuary** alongside connected peers.
  - **No Host Discovered:** Automatically promotes self to **Host** (`start_hosting()`) and begins broadcasting on `LAN_PORT` (`55555`) immediately from Sanctuary.
  - **Continue / Saved Mid-Run Resume:** Resuming a saved mid-run via **Continue** (`GameState.hydrate_from_disk()`) in Online mode resumes directly as **Host** (`host_in_run = True`), treating any subsequently connecting peers as Waiting Scholars in Sanctuary.
- **Simultaneous Boot Tie-Breaker (`[DONE]`):** An active Host keeps a lightweight `LAN_PORT` (`55555`) listener active so if two Hosts detect each other's UDP broadcasts on the same LAN, the instance with the lexicographically higher `peer_id` yields (`_yield_host_to()`), stops hosting, and connects as a Client to the lower-`peer_id` Host.

### 11.2. Sanctuary Staging, Group Run Launch & Waiting Scholars (`[DONE]`)
- **Sanctuary-Only Spawning & Session Persistence:**
  - Newly connecting Clients always spawn into **Sanctuary** (`in_sanctuary: bool`), never mid-run into an active macro-world instance.
  - Returning to Sanctuary in Online mode (`GameState.on_enter_sanctuary()`) preserves the active Host/Client LAN session rather than calling `stop_network()`.
- **Group Run Launch:**
  - When the Host triggers the `WarpPortal` in Sanctuary to start a run, all players currently present in Sanctuary warp into the run together (`GameState.join_host_active_run()`, receiving the Host's framed `MAP_RESPONSE` and initial Act 1 world state).
- **Mid-Run Joiners ("Waiting Scholars"):**
  - Host `HANDSHAKE` responses and 20Hz UDP snapshots replicate `host_in_run: bool` and `waiting_scholars: int`.
  - When `host_in_run` is `True`, newly joining Clients remain in Sanctuary (`waiting_for_host_run = True`, suppressing `fetch_host_map()` until the Host's party returns and starts a new `WarpPortal` run) and display a HUD banner: *"Waiting for current run to finish..."*.
  - Active players out in the run see a live HUD indicator showing the count of waiting players (e.g., *"1 Scholar waiting in Sanctuary"* / *"N Scholars waiting in Sanctuary"*).
  - **Pause Menu Regroup Option (`"Return to Sanctuary"`):** Whenever `waiting_scholars > 0`, `PauseMenu` surfaces a **"Return to Sanctuary"** option (`GameState.return_party_to_sanctuary()`) so the active party can cleanly abandon the current run—running standard `on_enter_sanctuary()` purification (resetting Torn Pages, run gear, and modifiers) while keeping the Online LAN session alive—and regroup in Sanctuary with the waiting players.

### 11.3. Disruptive Host Promotion on Disconnect (`[DONE]`)
- If the Host disconnects or times out (`HOST_DISCONNECT`), surviving Clients do not get kicked to the title screen:
  1. **Deterministic Roster Retention:** Clients retain the latest `session_players` `peer_id` roster (`last_survivor_peer_ids`) across the disconnect frame so all survivors agree deterministically on promotion order.
  2. **Sanctuary Regroup:** All surviving Clients warp back to **Sanctuary** (cleaning up active run state via `on_enter_sanctuary()`).
  3. **Lexicographic `peer_id` Promotion:** The surviving Client with the lexicographically lowest `peer_id` automatically promotes itself to **Host** (`start_hosting()`), while any other surviving Clients reconnect to the newly promoted Host in Sanctuary.

## 12. 5-Act Unbound Chronicle Progression & Expanded Biomes [DONE]

> **STATUS:** `[DONE]` — Pass 1 & Pass 2 complete (5-Act `current_act: 1..5` progression, 5-of-7 `CHRONICLE_BIOME_ROSTER` draft & ordering UI, `ACT_SATURATION_MATRIX` scaling, `BIOME_ACT_SEGMENT_POOLS` & `resolve_segment_pool()` lower-Act fallback loader, 5-Act LAN co-op replication, procedural 40x40 PNG tiles/props, and native on-disk `maps/segments/` pools + `tools/edit_map.py` parity for `vitreous_basin` and `sunlit_aqueducts`).

### 12.1. 5-Act Run Structure & "Unbound Chronicle" Biome Draft (`[DONE]`)
- **5-Act Loop (`current_act: 1..5`, `[DONE]`):** Expanded the core run loop from 2 Acts to **5 Acts (Nights 1–5)** (`MAX_ACTS = 5`), framed in lore as binding and arranging the **Unbound Chronicle** (five surviving chapter folios) in Sanctuary before stepping into the rain.
- **Pre-Run Biome Draft & Ordering (`run_biomes` of length 5, `[DONE]`):**
  - Before launching a run via `WarpPortal` (`GameState.open_chronicle_biome_dialog()` and `ui/menu.py:draw_chronicle_biome_menu`), the player—or the **Host** in Seamless LAN Co-op—selects and orders **5 distinct biomes** from the 7-biome `CHRONICLE_BIOME_ROSTER` to assign one biome to each Act (**Act 1 through Act 5**).
- **Act Saturation / Escalation Matrix (Acts 1–5, `[DONE]`):**
  - Each Act rank (`1..5`) progressively increases rain/ink saturation via `ACT_SATURATION_MATRIX`:
    - **Enemy Tiers:** Act 1–2 base castes (`empowered = False`, `1.0x` / `1.25x`) escalating into Act 3–5 empowered and ink-saturated variants (`empowered = True`, `1.6x` / `2.0x` / `2.5x`).
    - **Landmark & Hazard Intensity:** Storm exposure `rain_dps` scales from `2.0` (Act 1) to `4.0` (Act 5), and `MarginaliaEventEngine` supports 1 event roll per Act across Acts 1–5.
    - **Torn Page & Cradle Rewards:** Higher Acts yield increased Torn Page rewards (`1.0x` in Act 1 up to `2.0x` in Act 5 via `scale_pages_for_act()`) within the single active run pool (resetting to `0` upon returning to Sanctuary per `docs/world_and_lore.md`) and weapon rolls that strictly obey the two-slot **Full-Cradle Rule**.

### 12.2. Expanded 7-Biome Pool (`[DONE]`)
Registered `vitreous_basin` and `sunlit_aqueducts` in `CHRONICLE_BIOME_ROSTER`, `BIOME_DISPLAY_NAMES`, `BIOME_THEMES`, `BIOME_PALETTES`, and `BIOME_SEGMENT_POOLS`, with procedural 40x40 PNGs in `assets/graphics/` and on-disk segment JSONs in `maps/segments/`:
1. **Sunken Glass & Salt Flats (*The Vitreous Basin*, `vitreous_basin`, `[DONE]`):**
   - Crystalline salt crusts (`vitreous_salt_floor.png`), fractured reflective glass flats (`vitreous_glass_flat.png`), and jagged salt-spire obstacles (`vitreous_salt_spire.png`), with open-sightline Sentry/Wolf/Flutter/Bat pairings empowering across Acts 1–5.
2. **Overgrown Terracotta & Moss Ruins (*The Sunlit Aqueducts*, `sunlit_aqueducts`, `[DONE]`):**
   - Sun-bleached terracotta flagstones (`aqueduct_terracotta_floor.png`), moss-draped stone walls/channels (`aqueduct_moss_wall.png`), and cracked aqueduct pillars (`aqueduct_pillar.png`), with chokepoint Bindling/Slug/Smear/Wolf/Sentry pairings empowering across Acts 1–5.
- **Per-Biome Implementation & LAN Sync Scope (`[DONE]`):**
  - Deterministic sprite/tile generation (`generate_assets.py`), runtime segment pool generation (`generate_maps.py --generate-pools` -> `maps/segments/<biome>/`), `Renderer` wiring, and `tools/edit_map.py` (`MASTER_TOOL_REGISTRY`) palette parity are all complete.
  - Host-driven 5-Act `run_biomes` (`len == 5`), `act_worlds` (`1..5`), `current_act` (`1..5`), and framed TCP `MAP_RESPONSE` + 20Hz UDP transition sync are `[DONE]` in `engine/game_state.py`.

### 12.3. Act-Keyed Map Segments & Incremental Backfill Architecture (`[DONE]`)
- **Act-Keyed Segment Pools (`(biome_id, act_number)`, `[DONE]`):**
  - `BIOME_ACT_SEGMENT_POOLS[(biome_id, act_number)]` in `constants.py` allows higher Acts to register bespoke room geometry, chokepoints, environmental hazards, and secret vaults incrementally.
- **Lower-Act Fallback Loader (`resolve_segment_pool()`, `[DONE]`):**
  - `engine/world_generator.py:resolve_segment_pool(biome_id, act_number)` resolves `(biome_id, act_number)` by walking `act_number` down to `1` in `BIOME_ACT_SEGMENT_POOLS` and falling back to `BIOME_SEGMENT_POOLS[biome_id]` across all 7 first-class biomes (while future bespoke Act 3–5 segment variants remain an ongoing incremental content track).

## 13. Map Generation & Corridor Pathing Fixes [DONE]
- **Tech Tower Hallway Chokepoints (`[DONE]` — `generate_maps.py`, `maps/segments/tech_tower/`):**
  - Added corridor/doorway clearance guards (`_can_place_architectural_prop()` with `HALLWAY_MIN_CLEAR_SPAN = 3` and `BOOKCASE_MIN_HORIZ_SPAN = 4` plus a 5x5 local articulation check) in `generate_architectural_biome()` Step 8 so Heavy Bookcases (`'h'`, 2x1), Benches (`'S'`), and Barrels (`'B'`) are never placed in narrow corridors or tight doorways.
  - Added `validate_prop_walkable_connectivity()` (0-1 BFS post-dressing pass treating walls plus solid props `'h'` including `(x + 1, y)`, `'S'`, `'B'`, `'T'`, `'d'`, `'l'` as impassable) after Step 8 and in `generate_biome_segment()` (plus doorway apron bookcase cleanup in `carve_segment_connectors()` and fixing mandatory-coord retention in `validate_and_carve_connectivity()`).
  - Regenerated all 56 biome segment pools (`--generate-pools`) with zero blocked doorways or disconnected walkable pockets across all 7 biomes while preserving Section 14's normalized miniboss budgets.

## 14. Combat & Progression Balance [DONE]
- **Attack-Up Scaling Rebalanced (`[DONE]` — `constants.py`, `engine/world.py`, `engine/game_state.py`, `engine/player.py`, `ui/menu.py`, `rendering/renderer.py`):**
  - Added `PROWESS_ATTACK_STEP` (`3`) and `FORTIFICATION_HP_STEP` (`10`) in `constants.py` and replaced hardcoded `* 5` / `// 5` Prowess math across Respite finalization (`Respite.execute_finalize_upgrades()`), staging/upgrades (`GameState.get_staged_respite_info()`, `GameState._handle_upgrade()`), passive Edification (`Player.take_damage()`), Respite menu labels (`ui/menu.py`), and Expanded Inspect HUD (`rendering/renderer.py`).
  - Rebalanced Choice of Fates (`GameState.trigger_choice_of_fates()`) via `CHOICE_OF_FATES_ATTACK_BASE` (`3`), `CHOICE_OF_FATES_HP_BASE` (`5`), and `CHOICE_OF_FATES_MINOR_RATIO` (`0.25`), and toned down Binder Scripts `"serif_minor"` (`+2 Attack`) and `"serif_major"` (`+5 Attack`).
- **Enemy & Boss HP Pools Increased (`[DONE]` — `constants.py`, `engine/enemy.py`):**
  - Raised base HP constants across all standard castes (`SLUG_MAX_HP = 65`, `BAT_MAX_HP = 35`, `FLUTTER_MAX_HP = 15`, `BINDLING_MAX_HP = 80`, `SMEAR_MAX_HP = 95`, `SENTRY_MAX_HP = 70`, `WOLF_MAX_HP = 60`) and `MINIBOSS_MAX_HP = 450`.
  - Added explicit `NIGHT_BOSS_MAX_HP = 950` and `FINAL_AUTHOR_MAX_HP = 1600` constants in `constants.py` wired directly into `NightBoss` and `FinalAuthor`.
- **Normalized Boss Distribution Across All 7 Biomes (`[DONE]` — `constants.py`, `generate_maps.py`, `engine/world_generator.py`, `maps/segments/`):**
  - Standardized `generate_organic_biome()`, `generate_architectural_biome()`, and `generate_biome_segment()` using `SEGMENT_MINIBOSS_MIN_DIM = 100` so all 7 biome pools share identical `[1, 0, 1, 0]` room miniboss quotas and `[0, 0, 0, 0]` corridor quotas, regenerated all 56 segments via `--generate-pools`, and updated `WorldGenerator.generate_layout()` to deal rooms to an exact `ACT_MINIBOSS_BUDGET = 4` minibosses per Act across all 7 biomes.

## 15. Respite Interaction & World Lifecycle Locks [DONE]
- **Block Interaction When Hostiles Are Nearby (`[DONE]` — `constants.py`, `engine/world.py`):**
  - `Respite.execute_interaction()` blocks opening the Respite menu whenever any alive enemy is within `RESPITE_HOSTILE_BLOCK_RADIUS` (`320.0`) of the player or actively aggroed (`CHASE`/`WIND_UP`/`STRIKE`/`RECOVERY`), surfacing a clear Respite Anchor dialogue message.
- **Disable Respite During/After Night Boss Fight (`[DONE]` — `engine/world.py`, `engine/weather.py`, `engine/game_state.py`):**
  - Added `GameState.night_boss_spawned` (set on `NightBoss` spawn; reset on Act transition, `on_enter_sanctuary()`, and `reset_to_new_game()`), locking out `Respite.execute_interaction()` whenever `night_boss_spawned` is `True`, an active `NightBoss` is present, or `WeatherManager.bleed_state` is in `("BOSS_PHASE", "DILUTION", "APPENDIX")`.
- **Auto-Close Respite Menu on Warp (`[DONE]` — `engine/game_state.py`):**
  - Added `GameState.close_respite_menu()` invoked at the start of `GameState.start_warp()` (as well as on rain exposure and Night Boss spawn) to clear `active_respite`, dismiss Respite-tied `active_dialogue`, and reset `respite_upgrades`, `respite_selection_idx`, `respite_marked_idx`, and `player.has_rested_this_session`.
- **Defer Enemy Aggro Until Respite Menu Closes (`[DONE]` — `engine/actor.py`, `engine/enemy.py`, `engine/world.py`):**
  - `Actor.get_active_runner_positions()` and `Enemy.attempt_damage_player()` exclude the resting local player while `state.active_respite` is open (covering `Actor._update_state_logic()`, `FlutterEnemy._update_state_logic()`, and melee contact damage while keeping non-resting LAN Co-op peers targetable), restoring normal aggro immediately once the Respite menu closes or is closed by rain.

## 16. Playtest Polish, Packaging & Boss Presentation [DONE]
- **Post-Night-Boss Warp Full Heal (`[DONE]` — `engine/game_state.py`, `engine/warp_controller.py`, `engine/world.py`, `tests/test_post_night_boss_warp_heal.py`):** Automatically restores player HP (and active LAN co-op runners on Host) to `max_hp` via `GameState.restore_post_night_boss_hp()` when completing a post-Night-Boss warp (Act N -> Act N+1, final Act -> `night_boss_arena`, and legacy `Appendix Warp`), while keeping normal non-Night-Boss warps unchanged.
- **`--offline` CLI Flag & README Note (`[DONE]` — `main.py`, `engine/network_manager.py`, `engine/game_state.py`, `engine/world.py`, `engine/title_menu.py`, `README.md`, `tests/test_offline_cli_flag.py`):** Added `--offline` CLI flag via `parse_args()` in `main.py`, enforced strict socket-free `offline_only` lockout across `NetworkManager`, `GameState`, `WarpPortal`, and `TitleMenu` (also guarding `_send_disconnect_signal()` when offline/idle so zero sockets are opened), documented `--offline` in `README.md`, and added unit tests.
- **Linux Desktop Installer (`install-linux.py`) (`[DONE]` — `install-linux.py`, `README.md`, `tests/test_install_linux.py`):** Implemented `install-linux.py` to generate `/usr/share/applications/avoid-rain.desktop` and `/usr/share/applications/avoid-rain-fullscreen.desktop` (with and without `--fullscreen`), with `.venv` interpreter detection, icon resolution, `--dest` per-user override, `--uninstall`, permission guidance, README documentation, and hermetic pytest coverage.
- **GPLv2 Copyright Header Audit (`*.py`) (`[DONE]` — all tracked `*.py` files, `tests/test_copyright_headers.py`):** Added `# copyright 2026 Dustin Massop, License: GPLv2` to the top of all existing tracked `*.py` files across the repository (placed directly below any existing line-1 shebang while preserving module docstrings, `# pylint:` directives, and existing copyright years) and added a pytest regression test guarding all tracked `*.py` files.
- **Glass Salt Flats Visual Differentiation (vs. Frozen Peaks) (`[DONE]` — `constants.py`, `generate_assets.py`, `generate_maps.py`, `engine/world.py`, `rendering/renderer.py`, `tools/edit_map.py`, `assets/graphics/`, `maps/segments/vitreous_basin/`, `tests/test_vitreous_basin_visuals.py`):** Overhauled `vitreous_basin` (`BIOME_PALETTES`, `vitreous_salt_floor.png`, `vitreous_glass_flat.png`, `vitreous_salt_spire.png`) from icy blue/white to scorching sun-baked amber/ochre/terracotta tones, added procedural `80×80` blazing fire chalices (`vitreous_fire_chalice.png`, symbol `'V'` mirrored across `generate_maps.py`, `engine/world.py`, `tools/edit_map.py`, and `Renderer._draw_vitreous_fire_chalice()`), regenerated `maps/segments/vitreous_basin/`, and added `Renderer.draw_vitreous_basin_atmosphere()` heat-shimmer ribbons and rising embers.
- **Multi-Directional `80px` Benches & Map Orientation Pass (`[DONE]` — `constants.py`, `generate_assets.py`, `engine/world.py`, `rendering/renderer.py`, `tools/edit_map.py`, `generate_maps.py`, `assets/graphics/`, `maps/sanctuary.json`, `maps/the_colophon.json`, `maps/segments/`, `tests/test_directional_benches.py`):** Added 4 directional weathered dark-oak bench sprites (`bench.png` & `bench_north.png` at 80×40; `bench_east.png` & `bench_west.png` at 40×80) and `BENCH_*` / `get_bench_dimensions()` / `get_bench_footprint_tiles()` helpers, wired `entities["x,y"]["facing"]` orientation support across `LevelLoader`, `Renderer` (sprite cache + directional fallback), and `tools/edit_map.py` (`MASTER_TOOL_REGISTRY` 4-way bench brushes + `paint_tile()` metadata sync), updated Sanctuary benches to face the lake and Scriptorium interior across all 4 cardinal directions, updated architectural/Colophon procedural dressing and `validate_wide_prop_clearances()` so benches orient inward away from backing walls without clipping, regenerated assets and `maps/segments/`, and added regression tests.
- **Fix `80×40` Bench & Bookmark Clipping (`[DONE]` — `generate_maps.py`, `engine/world.py`, `maps/the_colophon.json`, `maps/sanctuary.json`, `maps/segments/`, `tests/test_bench_and_bookmark_clipping.py`):** Audited static maps and procedural placement rules where widening benches (`'S'`) to `80×40` caused clipping (including stale `maps/the_colophon.json` overlaps with walls/bookcases, unreserved right-half bench footprints in `generate_sanctuary()`, missing Respite clearance and wide-prop validation passes, and perimeter sealing in `LevelLoader.load_json_map()`); updated rules, regenerated `maps/the_colophon.json`, `maps/sanctuary.json`, and `maps/segments/`, and added regression tests.
- **Proximity-Triggered Boss Summon Eruption (`[DONE]` — `constants.py`, `engine/particles.py`, `engine/game_state.py`, `engine/enemy.py`, `rendering/renderer.py`, `tests/test_batch15_boss_summon.py`):** Added `BOSS_SUMMON_ERUPTION_RADIUS = 140.0` (aliased by `BOSS_SUMMON_TRIGGER_RADIUS`), idle/armed ground-circle ritual state (`erupting=False`, `stage=0`, `BossSummonManager.trigger_eruption()`), and pre-eruption grey vellum ground-circle rendering for both dormant map-placed bosses (`Miniboss`/`FinalAuthor`) and weather-armed `NightBoss` circles, holding the rising glyph-squares eruption, `boss_summon.ogg` SFX, boss music, and boss emergence until an active runner approaches within close proximity.
- **Bottom-Center Boss Name & Health Bar HUD (`[DONE]` — `constants.py`, `engine/enemy.py`, `engine/game_state.py`, `rendering/renderer.py`, `tests/test_boss_hud.py`):** Added `Boss.get_display_name()` / `BOSS_HUD_DISPLAY_NAMES`, decoupled `GameState.get_active_boss_hud_info()` (gated strictly on post-summon alive bosses with `FinalAuthor > NightBoss > Miniboss` priority), and `Renderer.draw_boss_hud()` rendering the boss name in medium-sized `manuscript_serif` font with a crisp dark 8-way outline and drop-shadow above a centered bottom health bar that updates dynamically with HP and clears automatically upon defeat.

## 17. - [DONE] **8-Direction Steep-Overhead Player Rig & Visible Equipped Weapons (`constants.py`, `engine/player.py`, `generate_assets.py`, `rendering/renderer.py`, `assets/graphics/`, `tests/test_player_rig_and_weapons.py`):** Replaced the single static procedural player sprite with a reusable hybrid 25–35° steep-overhead paper-doll rig (`Renderer.draw_player_rig()`) combining a procedural ground-shadow/boots/cloak-hem/hand-anchor base layer, 20 generated 40×40 hood-and-shoulder pixmaps (`player_hood_<n|ne|e|se|s>_<idle|walk_0|walk_1|attack>.png`, horizontally mirrored in RAM for `nw`/`w`/`sw` across all 32 8-direction × 4-pose slots), and a separate rotated equipped-weapon sprite layer displaying the actual floor-pickup weapon currently equipped (oriented via `compute_player_weapon_rotation_deg()` and layered behind the body when facing north `N`/`NE`/`NW` and in front when facing south/lateral, plus animated weapon sweeps in `draw_player_weapon_attack()`), ready for reuse by #19 remote players.

## 18. - [DONE] **Soften Floor-Zone Transition Line Contrast Across Biomes (`constants.py`, `rendering/renderer.py`, `generate_assets.py`, `assets/graphics/`, `tests/test_floor_zone_seam_contrast.py`):** Added `FLOOR_SEAM_*` constants and `blend_rgb()` / `scale_rgb()` / `compute_floor_seam_colors()` in `constants.py`, replaced cliff-like `wall_mortar` / `wall_hi` 5px stratum perimeter outlines with compact 1px blended rim + 1px inner feather seams across all 8 biomes in `Renderer._draw_stratum_perimeter_borders()` (and specialized `windy_ridge`, `tech_tower`, and `swamp_mire` seam helpers), skipped phantom procedural stratum rims over textured Sanctuary floor zones, softened internal floor-pattern mortar lines and generated floor PNG edge borders (`aqueduct_terracotta_floor.png`, `vitreous_salt_floor.png`, `vitreous_glass_flat.png`, `floor_tile.png`, `swamp_water.png`, `mud_turf.png`, `peat_bank.png`) while preserving crisp walls, 2.5D cliff facades, and wall AO shadows, and added cross-biome contrast regression tests.

## 19. - [DONE] **Smooth 60 FPS Remote Player Interpolation & Full Player Model Rendering (`constants.py`, `engine/game_state.py`, `rendering/renderer.py`, `tests/test_remote_player_interpolation_and_rig.py`):** Replaced the 20 Hz snapping Cyan/Magenta fallback circles in `Renderer.draw_remote_players()` with a ~65 ms snapshot interpolation buffer (`RemotePlayerInterpolator` with bounded `NET_DEAD_RECKONING_MAX_EXTRAPOLATION` dead-reckoning fallback on dropped UDP packets and teleport/scene-change snapping) for smooth 60 FPS remote movement on both Host and Guest. Synced `facing`, action `state`, and equipped `weapon_key` in the 20 Hz UDP heartbeat and Host `session_players` payload (with backward compatibility when fields are omitted), drove walk/attack animation timing locally from interpolated velocity and `swing_seq`, filtered out peers in a different `in_sanctuary` state (in both world rendering and minimap), and moved remote player rendering into the world-actor pass (before roofs/HUD/weather/bloom) using `Renderer.draw_player_rig()` with equipped weapons, subtle Cyan (Host) / Magenta (Guest) trim, and nameplates.

## 20. Sunlit Aqueducts Continuous Channel Water Overhaul [DONE]
- **Continuous Sunlit-Turquoise Channel Fill (`[DONE]` — `rendering/renderer.py`, `constants.py`):** Replaced the repeating `2×2` (`80×80`) rounded-pill stamp on `sunlit_aqueducts` water tiles (`s_idx == 0`) with `_draw_sunlit_aqueducts_water_tile()` rendering a continuous deep sunlit-turquoise channel fill (`AQUEDUCT_WATER_BASE_COLOR = (36, 104, 122)`, tuned palette strata `((36, 104, 122), (50, 124, 142))`).
- **Neighbor-Aware Sunken Channel Rims (`[DONE]` — `rendering/renderer.py`, `constants.py`):** Added neighbor-aware 3px carved wet-stone/terracotta trough lips (`AQUEDUCT_TROUGH_RIM_PX = 3`, `AQUEDUCT_TROUGH_RIM_NORTH/SOUTH/SIDE` plus 1px recessed `AQUEDUCT_TROUGH_WATERLINE`) strictly along N/S/E/W edges bordering non-water tiles so channels read as sunken waterways.
- **Ambient Channel Flow & Sunlit Atmosphere Pass (`[DONE]` — `rendering/renderer.py`, `constants.py`, `tests/test_sunlit_aqueducts_water.py`):** Added staggered `1px` current-streak shimmers on water tiles and a lightweight `draw_sunlit_aqueducts_atmosphere()` pass wired into `Renderer.render()` (rendering ambient water ripples, flowing current glints, and warm sunlit motes over visible channels without duplicating `_draw_player_water_ripples()`).

### Elaborate Biome Landmark Plugs (`120×120` Rooms & `40×40` Corridors Across All 7 Biomes)

- **Goal:** Expand each biome's segment pool in `maps/segments/<biome>/` (`constants.py` pool lists + `generate_maps.py`) from 8 purely procedural segments to 12 segments by authoring 2 bespoke `120×120` landmark rooms (`room_5` with 1 `'E'` Miniboss, `room_6` with 0 Minibosses) and 2 bespoke `40×40` signature corridors (`corridor_5`, `corridor_6`) per biome, routed through the existing `carve_segment_connectors()`, `validate_and_carve_connectivity()`, `validate_wide_prop_clearances()`, `validate_prop_walkable_connectivity()`, `build_elevation_grid()`, and `apply_verticality_post_pass()` pipeline so all doorway, elevation, and `ACT_MINIBOSS_BUDGET = 4` invariants remain guaranteed.
- **Biome Landmark Designs:**
  - **Sunlit Aqueducts:** *The Grand Sluice Reservoir* (`120×120` terraced water basins, raised stone catwalks, twin `80×40` benches `S` overlooking a central Wellspring `F`, pillar colonnades `T`, and flanking sniper alcoves) + *Twin-Channel Aqueduct Viaduct* (`40×40` parallel channels divided by a narrow stone causeway with candelabras `l` and alternating cover pillars).
  - **Pastoral Valley:** *The Abandoned Abbey Cloister* (`120×120` walled rectangular courtyard with an overgrown central garden `g`/`G`, covered timber walkway with `h` bookcases & `S` pews, and a quiet Respite `R` + Lore `L` chapel nook) + *Sunken Hollow-Way & Stone Ford* (`40×40` high earthen banks `#` flanking a sunken wagon road with stepping stones across a dark tar-mire `v` crossing).
  - **Tech Tower:** *The Great Rotary Press Hall* (`120×120` central assembly aisle lined with printing-press pillars `T` and flanking archival mezzanine bays packed with `h` bookcases, `l` lamps, and `d` ink drums) + *Typesetter's Pneumatic Gallery* (`40×40` steel-walled sorting corridor with recessed `h` index alcoves respecting `BOOKCASE_MIN_HORIZ_SPAN = 4` and alternating blast-shield baffles).
  - **The Vitreous Basin:** *The Annealing Kiln Courtyard* (`120×120` concentric ringed glass-furnace gallery anchored by four `80×80` Fire Chalices `V`, radial obsidian windbreaks `#`, and cooling-trough ink pools `v`) + *Salt-Flat Causeway & Glassworks Gate* (`40×40` wind-scoured salt causeway flanked by twin `V` fire chalices and fused-glass cover spurs `T`).
  - **Windy Ridge:** *The Ruined Signal Observatory* (`120×120` circular wind-battered stone watchtower foundation with broken curtain walls `#`, sheltered leeward alcoves `R`/`L`, and exposed outer ridge walkways) + *Switchback Cliffside Catwalk* (`40×40` zigzagging stone-wall windbreaks `#` forcing tactical dashes between shelter pockets `K`/`B`).
  - **Swamp Mire:** *The Sunken Stilt-Causeway Village* (`120×120` interconnected boardwalk islands over deep mire `v`, ruined stilt-hut foundations `#`, mossy pilings `T`, and clustered `B`/`K` supply caches) + *Rotting Corduroy Log Bridge* (`40×40` winding narrow plank/earth path threading through dense thicket `G` and ink-bog pools `v` with ambush pockets).
  - **Frozen Peaks:** *The Glacier Switchback Citadel* (`120×120` fortified stone-and-ice bastion with stepped gatehouses, sheltered candelabra `l` warmth alcoves, and long sightline ramparts `#`) + *Crevasse Ice-Bridge Defile* (`40×40` hourglass canyon throat pinching down to a narrow glacial bridge between towering `#` ice walls).
- **Acceptance & Verification:**
  - Regenerate segments via `python3 generate_maps.py --generate-pools`, register `room_5..6` and `corridor_5..6` in `constants.py` biome pools, add tests verifying exact `120×120`/`40×40` dimensions, connector walkability, prop clearances, and `ACT_MINIBOSS_BUDGET == 4` across `WorldGenerator.generate_layout()`, and pass `pytest` + `pylint --max-line-length=120`.
