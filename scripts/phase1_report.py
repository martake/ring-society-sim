"""Phase 1 レポート用の実験実行と図の生成。

docs/reports/phase1/report.md の全ての数値と図はこのスクリプトで再現できる:

    .venv/bin/python scripts/phase1_report.py
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from social_sim.config import SimConfig, YieldConfig
from social_sim.metrics import summarize
from social_sim.world import World

OUT = ROOT / "docs" / "reports" / "phase1"
SEED = 42

plt.rcParams["font.family"] = [
    "Hiragino Sans",
    "Hiragino Kaku Gothic ProN",
    "AppleGothic",
]
plt.rcParams["axes.grid"] = True
plt.rcParams["grid.alpha"] = 0.3


def run(strategy_mix: dict[str, float], **overrides):
    config = SimConfig(
        n_units=30,
        turns=500,
        seed=SEED,
        strategy_mix=strategy_mix,
        **overrides,
    )
    config.yield_config = overrides.get(
        "yield_config", YieldConfig(mode="uniform", low=-1, high=3)
    )
    world = World(config)
    records = world.run()
    summary = summarize(
        records, world.total_yield_generated, world.total_yield_collected
    )
    return world, summary


def hostile_share(turn_stats, window=20):
    """ターンごとの敵対行動の割合(移動平均)。"""
    shares = []
    for row in turn_stats:
        total = row["cooperate"] + row["hostile"] + row["isolate"]
        shares.append(row["hostile"] / total if total else 0.0)
    smoothed = []
    for i in range(len(shares)):
        lo = max(0, i - window + 1)
        smoothed.append(statistics.fmean(shares[lo : i + 1]))
    return smoothed


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    print("running experiments...")
    world_iso, sum_iso = run({"isolate": 1.0})
    world_rat, sum_rat = run({"rational": 1.0})
    world_mix, sum_mix = run(
        {"rational": 0.25, "titfortat": 0.25, "random": 0.25, "isolate": 0.25}
    )

    t_sweep = {}
    for t in (1, 2, 3, 4):
        _, s = run({"rational": 1.0}, t=t)
        t_sweep[t] = {
            "hostile_ratio": s["overall"]["action_ratio"]["hostile"],
            "cooperate_ratio": s["overall"]["action_ratio"]["cooperate"],
            "isolate_ratio": s["overall"]["action_ratio"]["isolate"],
            "lifespan_mean": s["overall"]["lifespan"]["mean"],
        }

    # ---- 図1: 敵対率と人口の推移 ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    turns = [row["turn"] for row in world_rat.turn_stats]
    ax1.plot(turns, hostile_share(world_rat.turn_stats), label="rational 100%",
             color="#c0392b")
    ax1.plot(turns, hostile_share(world_mix.turn_stats), label="4戦略 混合",
             color="#e67e22")
    ax1.set_ylim(0, 1.05)
    ax1.set_xlabel("ターン")
    ax1.set_ylabel("敵対行動の割合 (移動平均)")
    ax1.set_title("敵対率の推移")
    ax1.legend()

    for world, label, color in (
        (world_iso, "isolate 100% (統制群)", "#2980b9"),
        (world_rat, "rational 100%", "#c0392b"),
        (world_mix, "4戦略 混合", "#e67e22"),
    ):
        ax2.plot([r["turn"] for r in world.turn_stats],
                 [r["population"] for r in world.turn_stats],
                 label=label, color=color)
    ax2.set_ylim(0, 32)
    ax2.set_xlabel("ターン")
    ax2.set_ylabel("生存エージェント数 (n=30)")
    ax2.set_title("人口の推移")
    ax2.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(OUT / "fig1_hostility_population.png", dpi=150)

    # ---- 図2: 混合世界での戦略別成績 ----
    strategies = list(sum_mix["by_strategy"])
    lifespans = [sum_mix["by_strategy"][s]["lifespan"]["mean"] for s in strategies]
    assets = [sum_mix["by_strategy"][s]["lifetime_assets"]["mean"] for s in strategies]
    colors = ["#c0392b" if s == "rational" else "#7f8c8d" for s in strategies]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    ax1.bar(strategies, lifespans, color=colors)
    ax1.set_ylabel("平均寿命 (ターン)")
    ax1.set_title("混合世界: 戦略別の平均寿命")
    ax2.bar(strategies, assets, color=colors)
    ax2.set_yscale("log")
    ax2.set_ylabel("平均生涯資産 (対数)")
    ax2.set_title("混合世界: 戦略別の平均生涯資産")
    for ax, values in ((ax1, lifespans), (ax2, assets)):
        for i, v in enumerate(values):
            ax.text(i, v, f"{v:.1f}", ha="center", va="bottom", fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / "fig2_strategy_comparison.png", dpi=150)

    # ---- 図3: ルール変更 (t) の影響 ----
    ts = sorted(t_sweep)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    bottom = [0.0] * len(ts)
    for key, label, color in (
        ("hostile_ratio", "敵対", "#c0392b"),
        ("isolate_ratio", "孤立", "#2980b9"),
        ("cooperate_ratio", "協調", "#27ae60"),
    ):
        vals = [t_sweep[t][key] for t in ts]
        ax1.bar([str(t) for t in ts], vals, bottom=bottom, label=label, color=color)
        bottom = [b + v for b, v in zip(bottom, vals)]
    ax1.set_xlabel("敵対で奪う量 t")
    ax1.set_ylabel("行動の割合")
    ax1.set_title("rational 100%: t と行動選択")
    ax1.legend()

    ax2.plot(ts, [t_sweep[t]["lifespan_mean"] for t in ts],
             marker="o", color="#8e44ad")
    ax2.set_xticks(ts)
    ax2.set_xlabel("敵対で奪う量 t")
    ax2.set_ylabel("平均寿命 (ターン)")
    ax2.set_title("rational 100%: t と平均寿命")
    fig.tight_layout()
    fig.savefig(OUT / "fig3_t_sweep.png", dpi=150)

    # ---- レポート本文で参照する数値 ----
    def brief(summary):
        o = summary["overall"]
        return {
            "agents": o["agents"],
            "deaths": o["deaths"],
            "lifespan_mean": round(o["lifespan"]["mean"], 1),
            "lifespan_median": o["lifespan"]["median"],
            "action_ratio": {k: round(v, 3) for k, v in o["action_ratio"].items()},
            "lifetime_assets_mean": round(o["lifetime_assets"]["mean"], 1),
            "life_volatility_mean": round(o["life_stats_mean"]["volatility"], 2),
            "world": summary["world"],
        }

    numbers = {
        "seed": SEED,
        "isolate_100": brief(sum_iso),
        "rational_100": brief(sum_rat),
        "mixed": brief(sum_mix),
        "mixed_by_strategy": {
            s: {
                "agents": v["agents"],
                "lifespan_mean": round(v["lifespan"]["mean"], 1),
                "lifetime_assets_mean": round(v["lifetime_assets"]["mean"], 1),
                "action_ratio": {k: round(x, 3) for k, x in v["action_ratio"].items()},
            }
            for s, v in sum_mix["by_strategy"].items()
        },
        "t_sweep": {
            str(t): {k: round(v, 3) for k, v in d.items()}
            for t, d in t_sweep.items()
        },
    }
    (OUT / "numbers.json").write_text(
        json.dumps(numbers, ensure_ascii=False, indent=2)
    )
    print(json.dumps(numbers, ensure_ascii=False, indent=2))
    print(f"\nfigures & numbers written to {OUT}/")


if __name__ == "__main__":
    main()
