from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .config import SimConfig, YieldConfig
from .metrics import records_to_csv_rows, summarize
from .strategies import STRATEGIES
from .world import World


def parse_strategy_mix(text: str) -> dict[str, float]:
    """'rational=0.5,titfortat=0.3,random=0.2' 形式をパースする。"""
    mix: dict[str, float] = {}
    for part in text.split(","):
        name, _, weight = part.partition("=")
        name = name.strip()
        if name not in STRATEGIES:
            raise argparse.ArgumentTypeError(
                f"unknown strategy '{name}' (available: {sorted(STRATEGIES)})"
            )
        mix[name] = float(weight) if weight else 1.0
    return mix


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="social-sim",
        description="円環世界のエージェント社会シミュレーション (Phase 1)",
    )
    p.add_argument("--units", type=int, default=30, help="ユニット数 n")
    p.add_argument("--turns", type=int, default=500, help="ターン数")
    p.add_argument("--seed", type=int, default=None, help="乱数シード")
    p.add_argument("--g", type=int, default=5, help="協調で分け与える量")
    p.add_argument("--t", type=int, default=3, help="敵対で奪う量")
    p.add_argument(
        "--hostile-fail-prob",
        type=float,
        default=0.0,
        help="一方的な敵対が失敗する確率 (失敗時は t を逆に奪われる)",
    )
    p.add_argument(
        "--debt-mode",
        choices=["reset", "accumulate"],
        default="reset",
        help="返済カウントの扱い: 再協調でリセット(初期設計) / 累積",
    )
    p.add_argument("--respawn", type=int, default=5, help="再誕生までのターン数 X")
    p.add_argument("--initial-life", type=int, default=10)
    p.add_argument(
        "--yield-mode",
        choices=["constant", "uniform", "per_unit"],
        default="uniform",
    )
    p.add_argument("--yield-base", type=int, default=2, help="constant 用")
    p.add_argument("--yield-min", type=int, default=-1)
    p.add_argument("--yield-max", type=int, default=3)
    p.add_argument(
        "--strategies",
        type=parse_strategy_mix,
        default={"rational": 1.0},
        help="例: rational=0.5,titfortat=0.3,random=0.2",
    )
    p.add_argument("--observe-life", action="store_true", help="隣人の生命力を観測可能にする")
    p.add_argument("--out", type=Path, default=None, help="結果出力先ディレクトリ")
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    config = SimConfig(
        n_units=args.units,
        turns=args.turns,
        seed=args.seed,
        g=args.g,
        t=args.t,
        hostile_fail_prob=args.hostile_fail_prob,
        debt_mode=args.debt_mode,
        respawn_delay=args.respawn,
        initial_life=args.initial_life,
        yield_config=YieldConfig(
            mode=args.yield_mode,
            base=args.yield_base,
            low=args.yield_min,
            high=args.yield_max,
        ),
        strategy_mix=args.strategies,
        observe_neighbor_life=args.observe_life,
    )

    world = World(config)
    records = world.run()
    summary = summarize(
        records, world.total_yield_generated, world.total_yield_collected
    )

    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2)
        )
        rows = records_to_csv_rows(records)
        if rows:
            with (args.out / "agents.csv").open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        if world.turn_stats:
            with (args.out / "turns.csv").open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(world.turn_stats[0]))
                writer.writeheader()
                writer.writerows(world.turn_stats)
        print(f"\nwrote results to {args.out}/", flush=True)


if __name__ == "__main__":
    main()
