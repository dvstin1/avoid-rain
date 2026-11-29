# copyright 2026 Dustin Massop, License: GPLv2
"""
Respite Level-Up Menu UI components.
"""
import pygame
import constants

RESPITE_PANEL_WIDTH = 620
RESPITE_PANEL_HEIGHT = 290


def draw_respite_menu(screen, font, state):
    """Draw the compact, centered Respite level-up modal with live data and feedback."""
    player = state.player
    sw, sh = screen.get_width(), screen.get_height()
    w = min(RESPITE_PANEL_WIDTH, sw - 60)
    h = min(RESPITE_PANEL_HEIGHT, sh - 60)
    x = (sw - w) // 2
    y = (sh - h) // 2

    panel = pygame.Rect(x, y, w, h)
    pygame.draw.rect(screen, (14, 12, 24), panel, border_radius=6)
    pygame.draw.rect(screen, constants.COLOR_WHITE, panel, 2, border_radius=6)

    # 1. Header and staging calculations
    info = state.get_staged_respite_info()
    pages = 0
    if state.stats:
        pages = state.stats.data["lifetime_stats"].get("pages_collected", 0)
    virtual_pages = pages - info["total_staged_cost"]

    prowess = player.stats.get("attack_modifier", 0)
    fort = player.stats.get("max_hp_modifier", 0)
    prowess_lvl = 1 + (prowess // constants.PROWESS_ATTACK_STEP)
    fort_lvl = 1 + (fort // constants.FORTIFICATION_HP_STEP)

    virtual_prowess_lvl = prowess_lvl + info["staged_prowess"]
    virtual_fort_lvl = fort_lvl + info["staged_fort"]
    virtual_edif_lvl = virtual_prowess_lvl + virtual_fort_lvl - 1

    header = font.render(
        f"Respite - Anchor of the First Edition (Understanding: Lvl {virtual_edif_lvl})",
        True,
        constants.COLOR_SELECTION,
    )
    screen.blit(header, (x + 20, y + 14))

    stats_text = font.render(f"Torn Pages Available: {virtual_pages}", True, (200, 200, 255))
    screen.blit(stats_text, (x + 20, y + 42))

    y_off = 78
    spacing = 30

    def draw_option(idx, label, staged_count, current_lvl, cost, is_available):
        nonlocal y_off
        sel_idx = getattr(state, 'respite_selection_idx', 0)
        is_focused = sel_idx == idx

        if is_available:
            color = constants.COLOR_SELECTION if is_focused else constants.COLOR_WHITE
        else:
            color = (85, 85, 95)

        prefix = "> " if is_focused else "  "
        staged_str = f"[ +{staged_count} ] " if staged_count > 0 else "[    ] "
        opt_text = f"{prefix}{staged_str}{label}: Lvl {current_lvl} (Cost: {cost})"
        surf = font.render(opt_text, True, color)
        screen.blit(surf, (x + 24, y + y_off))

        if not is_available:
            warn = font.render("[Insufficient]", True, constants.COLOR_RED)
            screen.blit(warn, (x + 24 + surf.get_width() + 12, y + y_off))

        y_off += spacing

    sel_idx = getattr(state, 'respite_selection_idx', 0)

    # REST Option (Index 0)
    can_rest, wait_msg = state.can_party_rest() if hasattr(state, "can_party_rest") else (True, "")
    rest_focused = sel_idx == 0
    if not can_rest and not player.has_rested_this_session:
        rest_color = constants.COLOR_GREY
    elif rest_focused:
        rest_color = constants.COLOR_SELECTION
    elif player.has_rested_this_session:
        rest_color = constants.COLOR_GREY
    else:
        rest_color = constants.COLOR_WHITE

    rest_text = f"{'> ' if rest_focused else '  '}[R] REST: Restore HP & Refill Flasks"
    if player.has_rested_this_session:
        rest_text += " (Already Rested)"

    rest_surf = font.render(rest_text, True, rest_color)
    screen.blit(rest_surf, (x + 24, y + y_off))
    if not can_rest and not player.has_rested_this_session:
        hint_surf = font.render(f"[ {wait_msg} ]", True, constants.COLOR_GREY)
        if 24 + rest_surf.get_width() + 10 + hint_surf.get_width() <= w - 16:
            screen.blit(hint_surf, (x + 24 + rest_surf.get_width() + 10, y + y_off))
        else:
            screen.blit(hint_surf, (x + 24, y + y_off + 20))
    y_off += spacing + 6

    if player.has_rested_this_session:
        draw_option(
            1,
            f"Level Up Prowess (+{constants.PROWESS_ATTACK_STEP} Attack)",
            info["staged_prowess"],
            virtual_prowess_lvl,
            info["next_prowess_cost"],
            virtual_pages >= info["next_prowess_cost"],
        )
        draw_option(
            2,
            f"Level Up Fortification (+{constants.FORTIFICATION_HP_STEP} Max HP)",
            info["staged_fort"],
            virtual_fort_lvl,
            info["next_fort_cost"],
            virtual_pages >= info["next_fort_cost"],
        )
    else:
        warn_box = font.render("  [ Must Rest to Unblock Level Up ]", True, constants.COLOR_SELECTION)
        screen.blit(warn_box, (x + 24, y + y_off))
        y_off += spacing * 2

    # 4. Finalize Button (Index 4)
    y_off = h - 94
    fin_focused = sel_idx == 4
    fin_available = info["total_staged_cost"] > 0 and player.has_rested_this_session

    fin_col = constants.COLOR_GREY
    if fin_available:
        fin_col = constants.COLOR_SELECTION if fin_focused else constants.COLOR_WHITE
    elif fin_focused:
        fin_col = (150, 50, 50)

    fin_text = f"{'> ' if fin_focused else '  '}[ FINALIZE UPGRADES ]"
    if info["total_staged_cost"] == 0 and player.has_rested_this_session:
        fin_text += " (No upgrades staged)"

    screen.blit(font.render(fin_text, True, fin_col), (x + 24, y + y_off))

    # 5. Close / Ready Button (Index 5)
    y_off += spacing - 2
    close_focused = sel_idx == 5
    close_col = constants.COLOR_SELECTION if close_focused else constants.COLOR_WHITE
    requires_ready = bool(
        hasattr(state, "requires_party_respite_ready") and state.requires_party_respite_ready()
    )
    if requires_ready:
        close_label = (
            constants.RESPITE_UNREADY_LABEL
            if getattr(state, "respite_ready", False)
            else constants.RESPITE_READY_LABEL
        )
    else:
        close_label = "[ CLOSE MENU ]"
    close_text = f"{'> ' if close_focused else '  '}{close_label}"
    screen.blit(font.render(close_text, True, close_col), (x + 24, y + y_off))
    return panel


def draw_chronicle_biome_menu(screen, font, state):
    """Draw the 5-of-7 Unbound Chronicle biome draft modal with theme and Act saturation preview."""
    dialog = getattr(state, 'chronicle_dialog', None)
    if not dialog:
        return

    sw, sh = screen.get_width(), screen.get_height()
    mx, my = 80, 60
    w, h = sw - mx * 2, sh - my * 2
    x, y = mx, my

    panel = pygame.Rect(x, y, w, h)
    pygame.draw.rect(screen, (14, 12, 22), panel, border_radius=6)
    pygame.draw.rect(screen, constants.COLOR_WHITE, panel, 2, border_radius=6)

    step = int(dialog.get("step", 1))
    max_steps = int(dialog.get("max_steps", getattr(constants, "MAX_ACTS", 5)))
    sat = constants.get_act_saturation(step)

    title_str = f"THE UNBOUND CHRONICLE — SELECT ACT {step} OF {max_steps} FOLIO"
    title = font.render(title_str, True, constants.COLOR_SELECTION)
    screen.blit(title, (x + 25, y + 16))

    sat_surf = font.render(f"Escalation: {sat['label']}", True, (215, 180, 95))
    screen.blit(sat_surf, (x + 25, y + 46))

    choices = list(dialog.get("choices") or [None] * max_steps)
    folio_parts = []
    for idx in range(max_steps):
        pick = choices[idx] if idx < len(choices) else None
        if not pick:
            lbl = "[ ? ]"
        elif pick == "random":
            lbl = "Random"
        else:
            lbl = constants.BIOME_DISPLAY_NAMES.get(pick, pick)
        folio_parts.append(f"A{idx + 1}: {lbl}")
    strip_surf = font.render("  |  ".join(folio_parts), True, constants.COLOR_GREY)
    screen.blit(strip_surf, (x + 25, y + 76))

    y_off = 114
    options = state.get_chronicle_dialog_options()
    sel_idx = dialog.get("selection", 0)
    spacing = 34

    for idx, opt in enumerate(options):
        focused = idx == sel_idx
        enabled = opt.get("enabled", True)
        label = opt.get("label", "")
        theme = opt.get("theme", "")
        picked_act = opt.get("selected_act")
        if not enabled:
            color = (85, 85, 95)
            suffix = f" (Drafted for Act {picked_act})" if picked_act else " (Already Drafted)"
            row_str = f"{label}{suffix}"
        else:
            if focused:
                color = constants.COLOR_SELECTION
            elif opt.get("value") in ("cancel", "back"):
                color = constants.COLOR_GREY
            else:
                color = constants.COLOR_WHITE
            row_str = f"{label} — {theme}" if theme else label

        prefix = "> " if focused else "  "
        screen.blit(font.render(f"{prefix}{row_str}", True, color), (x + 35, y + y_off))
        y_off += spacing

    hint = font.render("[UP/DOWN] Navigate   [ENTER/E] Bind Folio   [ESC] Cancel/Back", True, constants.COLOR_GREY)
    screen.blit(hint, (x + 25, y + h - 38))


def _wrap_text_lines(font, text, max_width_px):
    """Word-wrap text into lines that fit within max_width_px without truncation."""
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return []

    def _measure(sample):
        if hasattr(font, "size"):
            try:
                return font.size(sample)[0]
            except (TypeError, AttributeError):
                pass
        return len(sample) * 10

    lines = []
    current = ""
    for word in cleaned.split(" "):
        candidate = f"{current} {word}".strip() if current else word
        if not current or _measure(candidate) <= max_width_px:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def draw_binder_weave_menu(screen, font, state):
    """Render The Binder's 3-mode Sanctuary modal ('prompt', 'consult', or compact 'weave' Loom)."""
    dialog = getattr(state, "binder_dialog", None)
    if not dialog:
        return None

    mode = str(dialog.get("mode", "weave") or "weave")
    sw, sh = screen.get_size()

    if mode == "prompt":
        w = min(540, sw - 40)
        h = min(220, sh - 30)
        x = (sw - w) // 2
        y = (sh - h) // 2
        panel = pygame.Rect(x, y, w, h)
        pygame.draw.rect(screen, (16, 12, 22), panel, border_radius=6)
        pygame.draw.rect(screen, (218, 178, 92), panel, 2, border_radius=6)

        screen.blit(font.render("THE BINDER", True, constants.COLOR_SELECTION), (x + 24, y + 18))
        screen.blit(
            font.render("Choose how to engage the Scriptorium artisan:", True, constants.COLOR_GREY),
            (x + 24, y + 48),
        )

        prompt_options = ("Consult", "Present margin scraps")
        prompt_sel = int(dialog.get("prompt_selection", 0)) % len(prompt_options)
        for idx, label in enumerate(prompt_options):
            focused = idx == prompt_sel
            col = constants.COLOR_SELECTION if focused else constants.COLOR_WHITE
            prefix = "> " if focused else "  "
            screen.blit(font.render(f"{prefix}{label}", True, col), (x + 28, y + 88 + idx * 34))

        return panel

    if mode == "consult":
        w = min(720, sw - 40)
        h = min(260, sh - 30)
        x = (sw - w) // 2
        y = (sh - h) // 2
        panel = pygame.Rect(x, y, w, h)
        pygame.draw.rect(screen, (16, 12, 22), panel, border_radius=6)
        pygame.draw.rect(screen, (218, 178, 92), panel, 2, border_radius=6)

        screen.blit(font.render("THE BINDER", True, constants.COLOR_SELECTION), (x + 24, y + 18))
        status_msg = str(dialog.get("status_msg", "") or "")
        wrapped_status = _wrap_text_lines(font, status_msg, max(200, w - 48))
        font_h = font.get_height() if hasattr(font, "get_height") else 22
        line_step = max(20, min(26, int(font_h)))
        status_y = 54
        for line in wrapped_status:
            screen.blit(font.render(line, True, constants.COLOR_WHITE), (x + 24, y + status_y))
            status_y += line_step

        return panel

    from engine.binder_scripts import (
        compile_binder_scripts,
        ensure_binder_persistence,
        format_stitch_sequence_progress,
    )

    w = min(780, sw - 40)
    h = min(490, sh - 30)
    x = (sw - w) // 2
    y = (sh - h) // 2

    panel = pygame.Rect(x, y, w, h)
    pygame.draw.rect(screen, (16, 12, 22), panel, border_radius=6)
    pygame.draw.rect(screen, (218, 178, 92), panel, 2, border_radius=6)

    stats = getattr(state, "stats", None)
    binder_state, story_flags = ensure_binder_persistence(stats)
    scraps = int(stats.data.get("margin_scraps", 0)) if stats else 0
    equipped = list(binder_state.get("equipped") or [])
    comp = compile_binder_scripts(equipped)
    mods = comp["modifiers"]

    header_str = (
        f"THE BINDER'S LOOM  —  Margin Scraps: {scraps}  |  "
        f"Equipped: {len(equipped)}/{constants.BINDER_MAX_EQUIPPED_SCRIPTS}"
    )
    screen.blit(font.render(header_str, True, constants.COLOR_SELECTION), (x + 24, y + 14))

    stitch_str = format_stitch_sequence_progress(binder_state, story_flags)
    stitch_col = (120, 245, 165) if story_flags.get("perfect_stitch_completed") else (220, 185, 110)
    screen.blit(font.render(stitch_str, True, stitch_col), (x + 24, y + 38))

    frame_str = (
        f"Compiled Frame: +{int(mods['max_hp'])} HP   +{int(mods['attack'])} ATK   "
        f"+{int(mods['speed'])} SPD   +{int(round(mods['damage_mitigation'] * 100))}% MIT   "
        f"+{mods['bleed']:.1f} BLEED"
    )
    screen.blit(font.render(frame_str, True, constants.COLOR_WHITE), (x + 24, y + 62))

    weave_feedback = str(dialog.get("weave_feedback", "") or "")
    y_off = 94
    if weave_feedback:
        fb_col = (245, 115, 115) if "CONFLICT" in weave_feedback else (120, 235, 165)
        fb_lines = _wrap_text_lines(font, weave_feedback, max(200, w - 48))
        if fb_lines:
            screen.blit(font.render(fb_lines[0], True, fb_col), (x + 24, y + 86))
            y_off = 112

    options = state.get_binder_dialog_options()
    sel_idx = int(dialog.get("selection", 0))
    avail_h = max(120, (h - 38) - y_off)
    spacing = min(32, max(24, avail_h // max(1, len(options))))

    for idx, opt in enumerate(options):
        focused = idx == sel_idx
        act = opt.get("action")
        if act == "script":
            name = opt["name"]
            summary = opt["summary"]
            if opt["equipped"]:
                if opt["compile_status"] == "CONFLICTED":
                    badge = f"[CONFLICTED -> {opt['overridden_by_name']}]"
                    col = (245, 95, 95) if not focused else constants.COLOR_SELECTION
                else:
                    badge = "[STITCHED: ACTIVE]"
                    col = (115, 240, 155) if not focused else constants.COLOR_SELECTION
            elif opt["unlocked"]:
                badge = "[WOVEN — Press ENTER to Stitch]"
                col = constants.COLOR_WHITE if not focused else constants.COLOR_SELECTION
            else:
                cost = opt["cost"]
                badge = f"[WEAVE: {cost} Scraps]"
                can_afford = scraps >= cost
                if focused:
                    col = constants.COLOR_SELECTION
                else:
                    col = (210, 195, 145) if can_afford else (95, 90, 100)
            row_str = f"{name} ({summary}) — {badge}"
        else:
            col = constants.COLOR_SELECTION if focused else constants.COLOR_GREY
            row_str = f"{opt['name']} — {opt.get('summary', '')}"

        prefix = "> " if focused else "  "
        screen.blit(font.render(f"{prefix}{row_str}", True, col), (x + 28, y + y_off))
        y_off += spacing

    return panel


class ControlsConfigMenu:
    """Decoupled interactive keyboard/controls configuration controller for Title & Pause menus."""

    ROW_RESET = "Reset to Defaults"
    ROW_BACK = "Back"

    def __init__(self) -> None:
        self.action_keys = list(constants.DEFAULT_KEYBINDINGS.keys())
        self.rows = self.action_keys + [self.ROW_RESET, self.ROW_BACK]
        self.selected_idx: int = 0
        self.listening_for_key: bool = False
        self.status_message: str = ""

    def reset_view(self) -> None:
        """Reset cursor, capture mode, and status message whenever entering the Controls screen."""
        self.selected_idx = 0
        self.listening_for_key = False
        self.status_message = ""

    def get_selected_row(self) -> str:
        """Return the identifier of the currently selected row."""
        return self.rows[self.selected_idx]

    def navigate(self, delta: int) -> None:
        """Move selection cursor by delta rows (no-op while listening for a key press)."""
        if self.listening_for_key or not self.rows:
            return
        self.selected_idx = (self.selected_idx + int(delta)) % len(self.rows)
        self.status_message = ""

    def confirm(self, game_state=None, save: bool = True) -> str | None:
        """Activate the selected row: start capture, reset defaults, or return 'BACK'."""
        if self.listening_for_key:
            return None
        row = self.get_selected_row()
        if row == self.ROW_BACK:
            self.reset_view()
            return "BACK"
        if row == self.ROW_RESET:
            if game_state is not None and hasattr(game_state, "reset_keybindings"):
                game_state.reset_keybindings(save=save)
            self.status_message = "Controls reset to defaults."
            return "RESET"
        self.listening_for_key = True
        label = constants.KEYBINDING_ACTION_LABELS.get(row, row)
        self.status_message = f"Press any key for {label} (ESC to cancel)..."
        return "LISTENING"

    def capture_key(self, key_code: int, game_state=None, save: bool = True) -> str | None:
        """Capture a raw key code while listening; ESC cancels, other keys rebind the selected action."""
        if not self.listening_for_key:
            return None
        # pylint: disable=no-member
        esc_code = pygame.K_ESCAPE
        # pylint: enable=no-member
        if key_code == esc_code:
            self.listening_for_key = False
            self.status_message = "Rebind cancelled."
            return "CANCELLED"
        action = self.get_selected_row()
        bound = True
        if game_state is not None and hasattr(game_state, "set_keybinding"):
            bound = bool(game_state.set_keybinding(action, int(key_code), save=save))
        self.listening_for_key = False
        if bound:
            label = constants.KEYBINDING_ACTION_LABELS.get(action, action)
            self.status_message = f"{label} bound to {constants.format_key_name(key_code)}."
            return "BOUND"
        self.status_message = "Invalid key selection."
        return "CANCELLED"

    def cancel(self) -> str:
        """Exit key-capture mode if listening, otherwise signal 'BACK' to leave the Controls screen."""
        if self.listening_for_key:
            self.listening_for_key = False
            self.status_message = "Rebind cancelled."
            return "CANCELLED"
        self.reset_view()
        return "BACK"
