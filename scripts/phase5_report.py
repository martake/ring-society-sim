"""Phase 5 レポート用の実験実行と図の生成。

docs/reports/phase5/report.md の全ての数値と図はこのスクリプトで再現できる:

    .venv/bin/python scripts/phase5_report.py

f=0.4 (平和なルール) の下で、Phase 4 で見つかった「善意ポンプ」への
2つの対策を対決させる:

  (a) 条件付きの善意 — reciprocator 戦略 (エージェント側の解)
  (b) 契約ルールの変更 — debt_mode=accumulate (制度側の解)

Phase 4 (cooperator/reset) との比較には docs/reports/phase4/numbers.json、
isolate 統制群には docs/reports/phase3/numbers.json を読み込む。
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from social_sim.config import SimConfig, YieldConfig
from social_sim.metrics import summarize
from social_sim.world import World

OUT = ROOT / "docs" / "reports" / "phase5"
PHASE3_NUMBERS = ROOT / "docs" / "reports" / "phase3" / "numbers.json"
PHASE4_NUMBERS = ROOT / "docs" / "reports" / "phase4" / "numbers.json"
SEED = 42
SWEEP_SEEDS = (42, 43, 44, 45, 46)
SHARES = [round(0.1 * i, 1) for i in range(11)]
F = 0.4

# レジーム: (善意側の戦略, debt_mode)
REGIMES = {
    "reciprocator/reset": ("reciprocator", "reset"),
    "cooperator/accumulate": ("cooperator", "accumulate"),
    "reciprocator/accumulate": ("reciprocator", "accumulate"),
}
REGIME_COLORS = {
    "cooperator/reset": "#95a5a6",  # Phase 4 baseline
    "reciprocator/reset": "#27ae60",
    "cooperator/accumulate": "#8e44ad",
    "reciprocator/accumulate": "#e67e22",
}

plt.rcParams["font.family"] = [
    "Hiragino Sans",
    "Hiragino Kaku Gothic ProN",
    "AppleGothic",
]
plt.rcParams["axes.grid"] = True
plt.rcParams["grid.alpha"] = 0.3


def run(strategy_mix, seed, debt_mode):
    config = SimConfig(
        n_units=30,
        turns=500,
        seed=seed,
        strategy_mix=strategy_mix,
        hostile_fail_prob=F,
        debt_mode=debt_mode,
        yield_config=YieldConfig(mode="uniform", low=-1, high=3),
    )
    world = World(config)
    records = world.run()
    summary = summarize(
        records, world.total_yield_generated, world.total_yield_collected
    )
    return world, records, summary


def good_neighbors_at_birth(records, good_name):
    """各エージェントの (戦略, 誕生時の善意側隣人数, 寿命)。phase3/4 と同じ復元。"""
    n = 30
    by_unit = defaultdict(list)
    for r in records:
        by_unit[r.unit_index].append(r)

    def occupant(unit, turn):
        for r in by_unit[unit]:
            if r.born_turn <= turn and (r.dead_turn is None or r.dead_turn > turn):
                return r
        return None

    result = []
    for r in records:
        count = 0
        for d in (-1, +1):
            nb = occupant((r.unit_index + d) % n, r.born_turn)
            if nb is not None and nb.strategy_name == good_name:
                count += 1
        result.append((r.strategy_name, count, r.lifespan))
    return result


def agg(per_seed, good_name):
    def mean_of(getter):
        vals = [getter(s) for s in per_seed]
        vals = [v for v in vals if v is not None]
        return statistics.fmean(vals) if vals else None

    def strat(name, key):
        return mean_of(
            lambda s: s["by_strategy"].get(name, {}).get(key, {}).get("mean")
        )

    def strat_ratio(name, action):
        return mean_of(
            lambda s: s["by_strategy"].get(name, {})
            .get("action_ratio", {})
            .get(action)
        )

    return {
        "good": {
            "lifespan_mean": strat(good_name, "lifespan"),
            "assets_mean": strat(good_name, "lifetime_assets"),
            "cooperate_ratio": strat_ratio(good_name, "cooperate"),
        },
        "rational": {
            "lifespan_mean": strat("rational", "lifespan"),
            "assets_mean": strat("rational", "lifetime_assets"),
        },
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    phase3 = json.loads(PHASE3_NUMBERS.read_text())
    phase4 = json.loads(PHASE4_NUMBERS.read_text())
    isolate_life = phase3["isolate_control"]["lifespan_mean"]

    # ---- E1: レジーム別 c スイープ ----
    sweeps: dict[str, dict[float, dict]] = {}
    cluster_samples: dict[str, list] = {k: [] for k in REGIMES}
    for regime, (good, debt_mode) in REGIMES.items():
        print(f"running sweep: {regime}...")
        sweeps[regime] = {}
        for share in SHARES:
            mix = (
                {"rational": 1.0}
                if share <= 0
                else {good: 1.0}
                if share >= 1
                else {"rational": 1.0 - share, good: share}
            )
            per_seed = []
            for seed in SWEEP_SEEDS:
                _, records, summary = run(mix, seed, debt_mode)
                per_seed.append(summary)
                if 0.0 < share < 1.0:
                    cluster_samples[regime].extend(
                        good_neighbors_at_birth(records, good)
                    )
            sweeps[regime][share] = agg(per_seed, good)
        print(f"  {regime} done")

    # Phase 4 baseline (cooperator/reset) をスイープ形式に整形
    baseline = {
        float(k): {
            "good": {
                "lifespan_mean": v["by_strategy"]["cooperator"]["lifespan_mean"],
                "assets_mean": v["by_strategy"]["cooperator"]["assets_mean"],
                "cooperate_ratio": None,
            },
            "rational": {
                "lifespan_mean": v["by_strategy"]["rational"]["lifespan_mean"],
                "assets_mean": v["by_strategy"]["rational"]["assets_mean"],
            },
        }
        for k, v in phase4["sweep"].items()
    }

    # ---- E2: 三つ巴 (rational / cooperator / reciprocator) 両 debt_mode ----
    print("running three-way confrontation...")
    threeway = {}
    mix3 = {"rational": 1 / 3, "cooperator": 1 / 3, "reciprocator": 1 / 3}
    for debt_mode in ("reset", "accumulate"):
        per_seed = [run(mix3, seed, debt_mode)[2] for seed in SWEEP_SEEDS]

        def mean_strat(name, key):
            vals = [
                s["by_strategy"].get(name, {}).get(key, {}).get("mean")
                for s in per_seed
            ]
            vals = [v for v in vals if v is not None]
            return statistics.fmean(vals) if vals else None

        threeway[debt_mode] = {
            name: {
                "lifespan_mean": mean_strat(name, "lifespan"),
                "assets_mean": mean_strat(name, "lifetime_assets"),
            }
            for name in ("rational", "cooperator", "reciprocator")
        }

    # ---- 図1: 善意側の寿命と rational の寿命 (レジーム比較) ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4))
    all_sweeps = {"cooperator/reset": baseline, **sweeps}
    for regime, sweep in all_sweeps.items():
        style = dict(
            marker="o",
            color=REGIME_COLORS[regime],
            label=regime,
            linestyle="--" if regime == "cooperator/reset" else "-",
        )
        xs = [s for s in SHARES if sweep[s]["good"]["lifespan_mean"] is not None]
        ax1.plot(xs, [sweep[s]["good"]["lifespan_mean"] for s in xs], **style)
        xr = [
            s for s in SHARES if sweep[s]["rational"]["lifespan_mean"] is not None
        ]
        ax2.plot(xr, [sweep[s]["rational"]["lifespan_mean"] for s in xr], **style)
    for ax, title in ((ax1, "善意側の平均寿命"), (ax2, "rational の平均寿命")):
        ax.axhline(
            isolate_life, color="#2980b9", linestyle=":", label="isolate 100% (統制群)"
        )
        ax.set_xlabel("善意側の割合")
        ax.set_ylabel("平均寿命 (ターン)")
        ax.set_title(f"{title} (f=0.4, 5シード平均)")
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "fig1_regime_sweep.png", dpi=150)

    # ---- 図2: 三つ巴 ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    names = ["rational", "cooperator", "reciprocator"]
    colors = {"rational": "#c0392b", "cooperator": "#95a5a6", "reciprocator": "#27ae60"}
    width = 0.35
    for ax, key, title, log in (
        (ax1, "lifespan_mean", "三つ巴: 平均寿命", False),
        (ax2, "assets_mean", "三つ巴: 平均生涯資産 (対数)", True),
    ):
        for i, name in enumerate(names):
            vals = [threeway[m][name][key] for m in ("reset", "accumulate")]
            bars = ax.bar(
                [i - width / 2, i + width / 2],
                vals,
                width,
                color=colors[name],
                alpha=1.0,
            )
            bars[1].set_hatch("//")
            for bar, v in zip(bars, vals):
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    v,
                    f"{v:.0f}",
                    ha="center",
                    va="bottom",
                    fontsize=8,
                )
        ax.set_xticks(range(len(names)))
        ax.set_xticklabels(names)
        if log:
            ax.set_yscale("log")
        ax.set_title(f"{title} — 無地=reset, 斜線=accumulate")
    fig.tight_layout()
    fig.savefig(OUT / "fig2_threeway.png", dpi=150)

    # ---- 図3: クラスタプレミアムは誰に渡るか ----
    cluster_numbers = {}
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.2))
    for ax, who, title in (
        (axes[0], "good", "善意側: 誕生時の善意隣人数と寿命"),
        (axes[1], "rational", "rational: 誕生時の善意隣人数と寿命"),
    ):
        regimes_to_plot = [
            ("cooperator/reset", None),  # phase4 の数値を使う
            ("reciprocator/reset", None),
            ("cooperator/accumulate", None),
        ]
        width = 0.25
        for ri, (regime, _) in enumerate(regimes_to_plot):
            if regime == "cooperator/reset":
                src = phase4["cluster_effect"][
                    "cooperator" if who == "good" else "rational"
                ]
                means = [src[str(k)]["lifespan_mean"] for k in (0, 1, 2)]
            else:
                good = REGIMES[regime][0]
                target = good if who == "good" else "rational"
                grouped = defaultdict(list)
                for strategy, count, lifespan in cluster_samples[regime]:
                    if strategy == target:
                        grouped[count].append(lifespan)
                means = [
                    statistics.fmean(grouped[k]) if grouped[k] else 0.0
                    for k in (0, 1, 2)
                ]
            cluster_numbers.setdefault(regime, {})[who] = {
                str(k): round(m, 1) for k, m in zip((0, 1, 2), means)
            }
            ax.bar(
                [k + (ri - 1) * width for k in (0, 1, 2)],
                means,
                width,
                label=regime,
                color=REGIME_COLORS[regime],
            )
        ax.set_xticks((0, 1, 2))
        ax.set_xlabel("誕生時の善意側隣人数")
        ax.set_ylabel("平均寿命 (ターン)")
        ax.set_title(title)
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "fig3_cluster_premium.png", dpi=150)

    # ---- 数値出力 ----
    def round_sweep(sweep):
        out = {}
        for s, v in sweep.items():
            out[f"{s:.1f}"] = {
                side: {
                    k: (round(x, 3) if x is not None else None)
                    for k, x in d.items()
                }
                for side, d in v.items()
            }
        return out

    numbers = {
        "seed": SEED,
        "sweep_seeds": list(SWEEP_SEEDS),
        "fail_prob": F,
        "isolate_control_lifespan": isolate_life,
        "sweeps": {k: round_sweep(v) for k, v in sweeps.items()},
        "threeway": {
            m: {
                n: {k: round(x, 1) for k, x in d.items()}
                for n, d in v.items()
            }
            for m, v in threeway.items()
        },
        "cluster_effect": cluster_numbers,
    }
    (OUT / "numbers.json").write_text(
        json.dumps(numbers, ensure_ascii=False, indent=2)
    )
    print(json.dumps(numbers, ensure_ascii=False, indent=2))
    print(f"\nfigures & numbers written to {OUT}/")


if __name__ == "__main__":
    main()
