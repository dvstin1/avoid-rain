# copyright 2026 Dustin Massop, License: GPLv2
"""
LootManager: a low-coupled probability engine for rolling loot items.

Features:
- Maintain an item->weight table
- Deterministic rolls via injected random.Random
- roll(n, rng=None) returns n items (with replacement)
- add_item/remove_item and introspection helpers
"""
from __future__ import annotations

from typing import Dict, List, Optional
import random


class LootManager:
    """Manage a weighted loot table and perform deterministic rolls.

    The implementation uses simple cumulative weights and random.Random
    for deterministic sampling when a RNG instance is provided.
    """

    def __init__(self, table: Optional[Dict[str, float]] = None) -> None:
        """Initialize LootManager with an optional item->weight table."""
        self._table: Dict[str, float] = dict(table or {})

    def add_item(self, item: str, weight: float) -> None:
        """Add or update an item with the given non-negative weight."""
        if weight < 0:
            raise ValueError("weight must be non-negative")
        self._table[item] = float(weight)

    def remove_item(self, item: str) -> None:
        """Remove an item from the table. Raises KeyError if missing."""
        if item not in self._table:
            raise KeyError(f"item not found: {item}")
        del self._table[item]

    def items(self) -> Dict[str, float]:
        """Return a shallow copy of the item->weight table."""
        return dict(self._table)

    def total_weight(self) -> float:
        """Return the sum of weights in the table."""
        return sum(self._table.values())

    def roll_one(self, rng: Optional[random.Random] = None) -> str:
        """Roll a single item from the table using the provided RNG.

        Raises ValueError if the table is empty or total weight is non-positive.
        """
        if not self._table:
            raise ValueError("loot table is empty")
        total = self.total_weight()
        if total <= 0:
            raise ValueError("total weight must be positive to roll")
        if rng is None:
            rng = random
        pick = rng.random() * total
        cumulative = 0.0
        for item, weight in self._table.items():
            cumulative += weight
            if pick < cumulative:
                return item
        # Fallback (shouldn't happen due to floating point); return last item
        return list(self._table.keys())[-1]

    def roll(self, n: int = 1, rng: Optional[random.Random] = None) -> List[str]:
        """Roll n items (with replacement) and return them as a list.

        n must be non-negative.
        """
        if n < 0:
            raise ValueError("n must be non-negative")
        return [self.roll_one(rng=rng) for _ in range(int(n))]


def roll_drop(source_tier: int, position: tuple, state: any):
    """
    Roll for a loot drop based on the source tier and position.
    
    Tier 4 (Barrels / Basic Chests):
    - Barrel: BARREL_DROP_CHANCE (18%) drop chance.
    - Chest: 100% drop chance (not yet implemented in world).
    - Reward: Minor Instants (1-3 pages or heal).
    
    Tier 3 (Standard Minor Enemies):
    - ENEMY_PAGE_DROP_CHANCE (9%) drop chance.
    - Reward: Flat currency packet (5-10 pages).
    
    Tier 2 (Mini-Bosses):
    - 100% drop chance.
    - Reward: Massive currency bundle (20-50 pages).
    
    Tier 1 (Bosses):
    - 100% drop chance.
    - Reward: Choice of Fates (Stat Choice).
    """
    import random
    from constants import (
        BARREL_DROP_CHANCE,
        ENEMY_PAGE_DROP_CHANCE,
        NET_LOOT_DROP_LOG_MAX,
        scale_pages_for_act,
    )
    x, y = position
    act_num = int(getattr(state, "current_act", 1) or 1)
    pre_loot_count = len(state.loot)

    if source_tier == 4:
        # Assuming Barrel for now as they are the only Tier 4 in-game
        if random.random() < BARREL_DROP_CHANCE:
            if random.random() < 0.5:
                amt = scale_pages_for_act(random.randint(1, 3), act_num)
                state.loot.append(TornPage(x, y, amount=amt))
            else:
                state.loot.append(HealItem(x, y))

    elif source_tier == 3:
        if random.random() < ENEMY_PAGE_DROP_CHANCE:
            amt = scale_pages_for_act(random.randint(5, 10), act_num)
            state.loot.append(TornPage(x, y, amount=amt))

    elif source_tier == 2:
        # Guaranteed bundle
        amt = scale_pages_for_act(random.randint(20, 50), act_num)
        state.loot.append(TornPage(x, y, amount=amt))

    elif source_tier == 1:
        # Choice of Fates + Bonus Loot (deduplicated if boss.on_death already spawned one)
        if not any(isinstance(item, ChoiceOfFates) for item in state.loot):
            state.loot.append(ChoiceOfFates(x, y))
        # 50% chance for a Tier 2 currency bundle as well
        if random.random() < 0.5:
            amt = scale_pages_for_act(random.randint(20, 50), act_num)
            state.loot.append(TornPage(x + 20, y, amount=amt))
        # 80% chance for some immediate heals
        if random.random() < 0.8:
            state.loot.append(HealItem(x - 20, y))
            state.loot.append(HealItem(x, y + 20))

    elif source_tier == 0:
        # Final Redaction: No tangible rewards, only story closure
        pass

    # Record Host-side Tier 2/3/4 drops into the rolling co-op loot log (Tier 1 uses pending_boss_rewards)
    if source_tier in (2, 3, 4) and hasattr(state, "pending_loot_drops"):
        net_mgr = getattr(state, "network_manager", None)
        if net_mgr is not None and getattr(net_mgr, "network_mode", "OFFLINE") != "CLIENT":
            new_items = state.loot[pre_loot_count:]
            if new_items:
                seq = int(getattr(state, "_loot_drop_seq", 0))
                for item in new_items:
                    if isinstance(item, TornPage):
                        seq += 1
                        state.pending_loot_drops.append(
                            {
                                "drop_id": f"loot_{seq}",
                                "kind": "torn_page",
                                "x": round(float(item.x), 1),
                                "y": round(float(item.y), 1),
                                "amount": int(getattr(item, "amount", 1) or 1),
                            }
                        )
                    elif isinstance(item, HealItem):
                        seq += 1
                        state.pending_loot_drops.append(
                            {
                                "drop_id": f"loot_{seq}",
                                "kind": "heal_item",
                                "x": round(float(item.x), 1),
                                "y": round(float(item.y), 1),
                                "amount": 1,
                            }
                        )
                state._loot_drop_seq = seq
                if len(state.pending_loot_drops) > NET_LOOT_DROP_LOG_MAX:
                    del state.pending_loot_drops[:-NET_LOOT_DROP_LOG_MAX]


class TornPage:
    """An collectable item (Unbound Syntax) dropped by enemies."""
    def __init__(self, x, y, amount=1):
        self.x = x
        self.y = y
        self.width = 16
        self.height = 16
        self.name = "Torn Page"
        self.amount = amount

    def get_rect(self):
        """Returns the bounding box (x, y, w, h)."""
        return (self.x, self.y, self.width, self.height)

    def execute_pickup(self, state):
        """Increase collected pages metric in statistics."""
        if state.stats:
            try:
                state.stats.increment("pages_collected", self.amount)
            except Exception:
                pass


class HealItem:
    """A minor healing item that restores a small amount of HP."""
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.width = 16
        self.height = 16
        self.name = "Minor Heal"
        self.heal_amount = 10

    def get_rect(self):
        """Returns the bounding box (x, y, w, h)."""
        return (self.x, self.y, self.width, self.height)

    def execute_pickup(self, state):
        """Restore player HP."""
        try:
            state.player.hp = min(state.player.max_hp, state.player.hp + self.heal_amount)
        except Exception:
            pass


class ChoiceOfFates:
    """A special Tier 1 reward that triggers a UI choice menu."""
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.width = 24
        self.height = 24
        self.name = "Choice of Fates"

    def get_rect(self):
        return (self.x, self.y, self.width, self.height)

    def execute_pickup(self, state):
        """Trigger the Choice of Fates UI in GameState."""
        if hasattr(state, 'trigger_choice_of_fates'):
            state.trigger_choice_of_fates()
