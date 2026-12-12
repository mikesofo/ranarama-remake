from __future__ import annotations

from dataclasses import dataclass

COMBO_MIN = 1.0
COMBO_MAX = 2.5
COMBO_STEP = 0.25
COMBO_DECAY_DELAY = 4.0
COMBO_DECAY_PER_SEC = 0.5
BANISH_DAMAGE_FREE_WINDOW = 2.0


@dataclass(slots=True)
class ComboState:
    multiplier: float = COMBO_MIN
    idle_time: float = 0.0
    since_damage: float = 999.0

    def step_up(self) -> bool:
        if self.multiplier >= COMBO_MAX - 1e-9:
            self.multiplier = COMBO_MAX
            self.idle_time = 0.0
            return False
        self.multiplier = min(COMBO_MAX, self.multiplier + COMBO_STEP)
        self.idle_time = 0.0
        return True

    def register_minion_defeat(self) -> bool:
        return self.step_up()

    def register_banish(self) -> bool:
        if self.since_damage >= BANISH_DAMAGE_FREE_WINDOW:
            return self.step_up()
        return False

    def register_player_damage(self) -> None:
        self.multiplier = COMBO_MIN
        self.since_damage = 0.0

    def tick(self, dt: float) -> None:
        if dt <= 0.0:
            return
        self.idle_time += dt
        self.since_damage += dt
        decaying = min(dt, max(0.0, self.idle_time - COMBO_DECAY_DELAY))
        if decaying > 0.0 and self.multiplier > COMBO_MIN:
            self.multiplier = max(
                COMBO_MIN, self.multiplier - COMBO_DECAY_PER_SEC * decaying
            )

    def scaled_points(self, base: int) -> int:
        return round(base * self.multiplier)

    def chime_level(self) -> int:
        level = round((self.multiplier - COMBO_MIN) / COMBO_STEP) + 1
        return max(1, min(7, level))
