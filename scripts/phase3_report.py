"""Phase 3 レポート用の実験実行と図の生成。

docs/reports/phase3/report.md の全ての数値と図はこのスクリプトで再現できる:

    .venv/bin/python scripts/phase3_report.py

基本ルールは Phase 1 と同一 (hostile_fail_prob=0)。「協調大好き」戦略
(cooperator) の混合率を変え、世界がどう変わるかを観測する。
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

OUT = ROOT / "docs" / "reports" / "phase3"
SEED = 42
SWEEP_SEEDS = (42, 43, 44, 45, 46)
SHARES = [round(0.1 * i, 1) for i in range(11)]  # cooperator の割合 0.0..1.0

plt.rcParams["font.family"] = [
    "Hiragino Sans",
    "Hiragino Kaku Gothic ProN",
    "AppleGothic",
]
plt.rcParams["axes.grid"] = True
plt.rcParams["grid.alpha"] = 0.3


def mix_for(share: float) -> dict[str, float]:
    if share <= 0.0:
        return {"rational": 1.0}
    if share >= 1.0:
        return {"cooperator": 1.0}
    return {"rational": 1.0 - share, "cooperator": share}


def run(strategy_mix: dict[str, float], seed: int = SEED, **overrides):
    config = SimConfig(
        n_units=30,
        turns=500,
        seed=seed,
        strategy_mix=strategy_mix,
        yield_config=YieldConfig(mode="uniform", low=-1, high=3),
        **overrides,
    )
    world = World(config)
    records = world.run()
    summary = summarize(
        records, world.total_yield_generated, world.total_yield_collected
    )
    return world, records, summary


def coop_neighbors_at_birth(records) -> list[tuple[str, int, int]]:
    """各エージェントについて (戦略, 誕生時の cooperator 隣人数, 寿命) を返す。

    誕生ターン b に隣接ユニットを占有していたエージェントを記録から復元する。
    空きユニット(再誕生待ち)は数えない。
    """
    n = 30
    by_unit: dict[int, list] = defaultdict(list)
    for r in records:
        by_unit[r.unit_index].append(r)

    def occupant(unit: int, turn: int):
        for r in by_unit[unit]:
            if r.born_turn <= turn and (r.dead_turn is None or r.dead_turn > turn):
                return r
        return None

    result = []
    for r in records:
        count = 0
        for d in (-1, +1):
            nb = occupant((r.unit_index + d) % n, r.born_turn)
            if nb is not None and nb.strategy_name == "cooperator":
                count += 1
        result.append((r.strategy_name, count, r.lifespan))
    return result


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # ---- 統制群: isolate 100% (不可侵だが協調もしない世界) ----
    print("running isolate control...")
    iso_summaries = [run({"isolate": 1.0}, seed=s)[2] for s in SWEEP_SEEDS]
    isolate_control = {
        "lifespan_mean": statistics.fmean(
            s["overall"]["lifespan"]["mean"] for s in iso_summaries
        ),
        "assets_mean": statistics.fmean(
            s["overall"]["lifetime_assets"]["mean"] for s in iso_summaries
        ),
        "assets_per_yield": statistics.fmean(
            s["world"]["assets_per_yield_generated"] for s in iso_summaries
        ),
    }

    # ---- 混合率スイープ (5 シード平均) ----
    print("running share sweep...")
    sweep: dict[float, dict] = {}
    neighbor_samples: list[tuple[str, int, int]] = []  # クラスタ効果の分析用
    detail_worlds: dict[float, World] = {}  # seed=42 の時系列(図用)

    for share in SHARES:
        per_seed = []
        for seed in SWEEP_SEEDS:
            world, records, summary = run(mix_for(share), seed=seed)
            per_seed.append(summary)
            if seed == SEED:
                detail_worlds[share] = world
            if 0.0 < share < 1.0:
                neighbor_samples.extend(coop_neighbors_at_birth(records))

        def mean_of(getter):
            vals = [getter(s) for s in per_seed]
            vals = [v for v in vals if v is not None]
            return statistics.fmean(vals) if vals else None

        sweep[share] = {
            "lifespan_mean": mean_of(lambda s: s["overall"]["lifespan"]["mean"]),
            "action_ratio": {
                a: mean_of(lambda s, a=a: s["overall"]["action_ratio"][a])
                for a in ("cooperate", "hostile", "isolate")
            },
            "by_strategy": {
                name: {
                    "lifespan_mean": mean_of(
                        lambda s, n=name: s["by_strategy"]
                        .get(n, {})
                        .get("lifespan", {})
                        .get("mean")
                    ),
                    "assets_mean": mean_of(
                        lambda s, n=name: s["by_strategy"]
                        .get(n, {})
                        .get("lifetime_assets", {})
                        .get("mean")
                    ),
                }
                for name in ("rational", "cooperator")
            },
            "assets_per_yield": mean_of(
                lambda s: s["world"]["assets_per_yield_generated"]
            ),
        }
        print(f"  share={share:.1f} done")

    # ---- 図1: 混合率と戦略別成績 ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    for name, color in (("rational", "#c0392b"), ("cooperator", "#27ae60")):
        xs = [s for s in SHARES if sweep[s]["by_strategy"][name]["lifespan_mean"]]
        ys = [sweep[s]["by_strategy"][name]["lifespan_mean"] for s in xs]
        ax1.plot(xs, ys, marker="o", label=name, color=color)
    ax1.axhline(
        isolate_control["lifespan_mean"],
        color="#2980b9",
        linestyle="--",
        label="isolate 100% (統制群)",
    )
    ax1.set_yscale("log")
    ax1.set_xlabel("cooperator の割合")
    ax1.set_ylabel("平均寿命 (ターン, 対数)")
    ax1.set_title("混合率と戦略別の平均寿命 (5シード平均)")
    ax1.legend()

    for action, label, color in (
        ("hostile", "敵対", "#c0392b"),
        ("cooperate", "協調", "#27ae60"),
        ("isolate", "孤立", "#2980b9"),
    ):
        ax2.plot(
            SHARES,
            [sweep[s]["action_ratio"][action] for s in SHARES],
            marker="o",
            label=label,
            color=color,
        )
    ax2.set_ylim(0, 1.05)
    ax2.set_xlabel("cooperator の割合")
    ax2.set_ylabel("行動の割合")
    ax2.set_title("混合率と世界全体の行動選択 (5シード平均)")
    ax2.legend()
    fig.tight_layout()
    fig.savefig(OUT / "fig1_share_sweep.png", dpi=150)

    # ---- 図2: 人口の推移と世界の豊かさ ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    for share, label, color in (
        (0.0, "rational 100% (Phase 1)", "#c0392b"),
        (0.3, "cooperator 30%", "#e67e22"),
        (0.7, "cooperator 70%", "#16a085"),
        (1.0, "cooperator 100%", "#27ae60"),
    ):
        stats = detail_worlds[share].turn_stats
        ax1.plot(
            [r["turn"] for r in stats],
            [r["population"] for r in stats],
            label=label,
            color=color,
        )
    ax1.set_ylim(0, 32)
    ax1.set_xlabel("ターン")
    ax1.set_ylabel("生存エージェント数 (n=30)")
    ax1.set_title("人口の推移 (seed=42)")
    ax1.legend(loc="center right", fontsize=9)

    ax2.plot(
        SHARES,
        [sweep[s]["assets_per_yield"] for s in SHARES],
        marker="o",
        color="#8e44ad",
    )
    ax2.set_xlabel("cooperator の割合")
    ax2.set_ylabel("生涯資産合計 / 世界の産出合計")
    ax2.set_title("世界の産出がどれだけ資産になったか (5シード平均)")
    fig.tight_layout()
    fig.savefig(OUT / "fig2_population_wealth.png", dpi=150)

    # ---- 図3: クラスタ効果 (誕生時の cooperator 隣人数と寿命) ----
    grouped: dict[tuple[str, int], list[int]] = defaultdict(list)
    for strategy, count, lifespan in neighbor_samples:
        grouped[(strategy, count)].append(lifespan)

    fig, ax = plt.subplots(figsize=(7, 4.5))
    width = 0.35
    xs = [0, 1, 2]
    cluster_numbers = {}
    for offset, (name, color) in (
        (-width / 2, ("cooperator", "#27ae60")),
        (+width / 2, ("rational", "#c0392b")),
    ):
        means = [
            statistics.fmean(grouped[(name, k)]) if grouped[(name, k)] else 0.0
            for k in xs
        ]
        ns = [len(grouped[(name, k)]) for k in xs]
        cluster_numbers[name] = {
            str(k): {"lifespan_mean": round(m, 1), "agents": n}
            for k, m, n in zip(xs, means, ns)
        }
        bars = ax.bar(
            [x + offset for x in xs], means, width, label=name, color=color
        )
        for bar, m, n in zip(bars, means, ns):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                m,
                f"{m:.1f}\n(n={n})",
                ha="center",
                va="bottom",
                fontsize=8,
            )
    ax.set_ylim(0, ax.get_ylim()[1] * 1.15)  # 数値ラベルがタイトルに重ならない余白
    ax.set_xticks(xs)
    ax.set_xlabel("誕生時の cooperator 隣人数")
    ax.set_ylabel("平均寿命 (ターン)")
    ax.set_title("誰の隣に生まれたかで寿命が決まる (混合世界全体, 5シード)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "fig3_cluster_effect.png", dpi=150)

    # ---- レポート本文で参照する数値 ----
    numbers = {
        "seed": SEED,
        "sweep_seeds": list(SWEEP_SEEDS),
        "isolate_control": {
            k: round(v, 2) for k, v in isolate_control.items()
        },
        "sweep": {
            f"{s:.1f}": {
                "lifespan_mean": round(v["lifespan_mean"], 1),
                "action_ratio": {
                    k: round(x, 3) for k, x in v["action_ratio"].items()
                },
                "by_strategy": {
                    n: {
                        k: (round(x, 1) if x is not None else None)
                        for k, x in d.items()
                    }
                    for n, d in v["by_strategy"].items()
                },
                "assets_per_yield": round(v["assets_per_yield"], 2),
            }
            for s, v in sweep.items()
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
