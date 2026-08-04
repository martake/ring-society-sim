"""Phase 2 レポート用の実験実行と図の生成 (後追い作成)。

docs/reports/phase2/report.md の全ての数値と図はこのスクリプトで再現できる:

    .venv/bin/python scripts/phase2_report.py

Phase 2 の実施は 2026-08-04 (コミット bea7f56, tag: phase2) で、当時の観測は
docs/implementation-notes.md に記録された。本スクリプトはその記録を
再現・図示するために 2026-08-05 に後追いで作成したもの。当時の記録に
合わせて seed=42 の単一シードで実行する (5シード平均の運用は Phase 3 以降)。
"""

from __future__ import annotations

import json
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

OUT = ROOT / "docs" / "reports" / "phase2"
SEED = 42
MIX4 = {"rational": 0.25, "titfortat": 0.25, "random": 0.25, "isolate": 0.25}
F_SWEEP = [0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 1 / 3, 0.35, 0.40, 0.45, 0.50]

plt.rcParams["font.family"] = [
    "Hiragino Sans",
    "Hiragino Kaku Gothic ProN",
    "AppleGothic",
]
plt.rcParams["axes.grid"] = True
plt.rcParams["grid.alpha"] = 0.3


def run(strategy_mix, fail_prob):
    config = SimConfig(
        n_units=30,
        turns=500,
        seed=SEED,
        strategy_mix=strategy_mix,
        hostile_fail_prob=fail_prob,
        yield_config=YieldConfig(mode="uniform", low=-1, high=3),
    )
    world = World(config)
    records = world.run()
    summary = summarize(
        records, world.total_yield_generated, world.total_yield_collected
    )
    return world, summary


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # ---- E1: rational 100% で f を変化 ----
    print("running f sweep (rational 100%)...")
    f_sweep = {}
    for f in F_SWEEP:
        world, s = run({"rational": 1.0}, f)
        o = s["overall"]
        f_sweep[f] = {
            "hostile_ratio": o["action_ratio"]["hostile"],
            "lifespan_mean": o["lifespan"]["mean"],
            "hostile_failures": sum(r["hostile_fail"] for r in world.turn_stats),
        }
        print(f"  f={f:.3f} done")

    # ---- E2: 4戦略混合で f=0 (Phase 1) vs f=0.4 ----
    print("running mixed worlds...")
    _, mix_f0 = run(MIX4, 0.0)
    _, mix_f04 = run(MIX4, 0.4)

    # ---- 図1: f スイープの相転移 ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    xs = F_SWEEP
    ax1.plot(xs, [f_sweep[f]["hostile_ratio"] for f in xs], marker="o",
             color="#c0392b")
    ax1.axvline(1 / 3, color="#7f8c8d", linestyle="--",
                label="理論閾値 f=(t−1)/2t=1/3")
    ax1.set_ylim(-0.05, 1.05)
    ax1.set_xlabel("一方的敵対の失敗確率 f")
    ax1.set_ylabel("敵対行動の割合")
    ax1.set_title("rational 100%: f と敵対率 (seed=42)")
    ax1.legend()

    ax2.plot(xs, [f_sweep[f]["lifespan_mean"] for f in xs], marker="o",
             color="#8e44ad")
    ax2.axvline(1 / 3, color="#7f8c8d", linestyle="--")
    ax2.set_xlabel("一方的敵対の失敗確率 f")
    ax2.set_ylabel("平均寿命 (ターン)")
    ax2.set_title("rational 100%: f と平均寿命 (seed=42)")
    fig.tight_layout()
    fig.savefig(OUT / "fig1_f_transition.png", dpi=150)

    # ---- 図2: 混合世界での捕食者-被食者構造の消滅 ----
    strategies = sorted(mix_f0["by_strategy"])
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    width = 0.35
    for ax, key, title, log in (
        (ax1, "lifespan", "4戦略混合: 戦略別の平均寿命 (対数)", True),
        (ax2, "lifetime_assets", "4戦略混合: 戦略別の平均生涯資産 (対数)", True),
    ):
        for i, name in enumerate(strategies):
            vals = [
                mix_f0["by_strategy"][name][key]["mean"],
                mix_f04["by_strategy"][name][key]["mean"],
            ]
            bars = ax.bar([i - width / 2, i + width / 2], vals, width,
                          color="#c0392b" if name == "rational" else "#7f8c8d")
            bars[1].set_hatch("//")
            for bar, v in zip(bars, vals):
                ax.text(bar.get_x() + bar.get_width() / 2, v, f"{v:.1f}",
                        ha="center", va="bottom", fontsize=8)
        if log:
            ax.set_yscale("log")
        ax.set_xticks(range(len(strategies)))
        ax.set_xticklabels(strategies)
        ax.set_title(f"{title} — 無地=f0, 斜線=f0.4")
    fig.tight_layout()
    fig.savefig(OUT / "fig2_mixed_world.png", dpi=150)

    # ---- 数値出力 ----
    def brief(summary):
        o = summary["overall"]
        return {
            "lifespan_mean": round(o["lifespan"]["mean"], 1),
            "action_ratio": {k: round(v, 3) for k, v in o["action_ratio"].items()},
            "by_strategy": {
                name: {
                    "lifespan_mean": round(v["lifespan"]["mean"], 1),
                    "lifetime_assets_mean": round(v["lifetime_assets"]["mean"], 1),
                }
                for name, v in summary["by_strategy"].items()
            },
        }

    numbers = {
        "seed": SEED,
        "f_sweep_rational100": {
            f"{f:.3f}": {
                "hostile_ratio": round(v["hostile_ratio"], 3),
                "lifespan_mean": round(v["lifespan_mean"], 1),
                "hostile_failures": v["hostile_failures"],
            }
            for f, v in f_sweep.items()
        },
        "mixed_f0": brief(mix_f0),
        "mixed_f04": brief(mix_f04),
    }
    (OUT / "numbers.json").write_text(
        json.dumps(numbers, ensure_ascii=False, indent=2)
    )
    print(json.dumps(numbers, ensure_ascii=False, indent=2))
    print(f"\nfigures & numbers written to {OUT}/")


if __name__ == "__main__":
    main()
