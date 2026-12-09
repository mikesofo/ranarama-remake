from __future__ import annotations

import argparse
import os
from src.render.game_app import GameApp


def main() -> None:
    parser = argparse.ArgumentParser(description="Ranarama Remake (Python 3.12+ / pygame-ce)")
    parser.add_argument("--seed", type=int, default=1987, help="Deterministic dungeon master seed")
    parser.add_argument("--headless-smoke", action="store_true", help="Run 120 dummy frames and exit")
    args = parser.parse_args()

    if args.headless_smoke:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        app = GameApp(master_seed=args.seed, headless=True)
        for _ in range(120):
            app.step(1.0 / 60.0)
            app.render()
        return

    app = GameApp(master_seed=args.seed, headless=False)
    app.run()


if __name__ == "__main__":
    main()
