"""Phase 4 レポート用の実験実行と図の生成。

docs/reports/phase4/report.md の全ての数値と図はこのスクリプトで再現できる:

    .venv/bin/python scripts/phase4_report.py

Phase 2 のルール (hostile_fail_prob=0.4) と Phase 3 の「協調大好き」特性を
組み合わせ、善意を保護するルールの下で少数の善意が定着するかを観測する。
Phase 3 (f=0) との比較には docs/reports/phase3/numbers.json を読み込む。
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

OUT = ROOT / "docs" / "reports" / "phase4"
PHASE3_NUMBERS = ROOT / "docs" / "reports" / "phase3" / "numbers.json"
SEED = 42
SWEEP_SEEDS = (42, 43, 44, 45, 46)
SHARES = [round(0.1 * i, 1) for i in range(11)]  # cooperator の割合 0.0..1.0
F = 0.4  # Phase 2 で戦争が止まることを確認済みの失敗確率
F_SWEEP = [0.0, 0.1, 0.2, 0.3, 0.35, 0.4, 0.45, 0.5]  # 閾値 1/3 を跨ぐ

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


def run(strategy_mix: dict[str, float], seed: int, fail_prob: float):
    config = SimConfig(
        n_units=30,
        turns=500,
        seed=seed,
        strategy_mix=strategy_mix,
        hostile_fail_prob=fail_prob,
        yield_config=YieldConfig(mode="uniform", low=-1, high=3),
    )
    world = World(config)
    records = world.run()
    summary = summarize(
        records, world.total_yield_generated, world.total_yield_collected
    )
    return world, records, summary


def coop_neighbors_at_birth(records) -> list[tuple[str, int, int]]:
    """各エージェントの (戦略, 誕生時の cooperator 隣人数, 寿命)。phase3 と同じ復元。"""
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


def strategy_means(per_seed: list[dict]) -> dict:
    def mean_of(getter):
        vals = [getter(s) for s in per_seed]
        vals = [v for v in vals if v is not None]
        return statistics.fmean(vals) if vals else None

    return {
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
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    phase3 = json.loads(PHASE3_NUMBERS.read_text())

    # ---- 混合率スイープ (f=0.4, 5 シード平均) ----
    print("running share sweep at f=%.1f..." % F)
    sweep: dict[float, dict] = {}
    neighbor_samples: list[tuple[str, int, int]] = []
    for share in SHARES:
        per_seed = []
        for seed in SWEEP_SEEDS:
            _, records, summary = run(mix_for(share), seed, F)
            per_seed.append(summary)
            if 0.0 < share < 1.0:
                neighbor_samples.extend(coop_neighbors_at_birth(records))
        sweep[share] = strategy_means(per_seed)
        print(f"  share={share:.1f} done")

    # ---- ルールのダイヤル: f スイープ (cooperator 30% 固定) ----
    print("running f sweep at cooperator 30%...")
    f_sweep: dict[float, dict] = {}
    for f in F_SWEEP:
        per_seed = [run(mix_for(0.3), seed, f)[2] for seed in SWEEP_SEEDS]
        f_sweep[f] = strategy_means(per_seed)
        print(f"  f={f:.2f} done")

    # ---- 図1: 混合率と戦略別成績 (f=0 との対比) ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
    for name, color in (("rational", "#c0392b"), ("cooperator", "#27ae60")):
        xs = [s for s in SHARES if sweep[s]["by_strategy"][name]["lifespan_mean"]]
        ys = [sweep[s]["by_strategy"][name]["lifespan_mean"] for s in xs]
        ax1.plot(xs, ys, marker="o", label=f"{name} (f=0.4)", color=color)
        p3 = {
            float(k): v["by_strategy"][name]["lifespan_mean"]
            for k, v in phase3["sweep"].items()
            if v["by_strategy"][name]["lifespan_mean"] is not None
        }
        ax1.plot(
            sorted(p3),
            [p3[k] for k in sorted(p3)],
            marker=".",
            linestyle="--",
            alpha=0.5,
            label=f"{name} (f=0, Phase 3)",
            color=color,
        )
    ax1.set_yscale("log")
    ax1.set_xlabel("cooperator の割合")
    ax1.set_ylabel("平均寿命 (ターン, 対数)")
    ax1.set_title("混合率と戦略別の平均寿命 (5シード平均)")
    ax1.legend(fontsize=8)

    for name, color in (("rational", "#c0392b"), ("cooperator", "#27ae60")):
        xs = [s for s in SHARES if sweep[s]["by_strategy"][name]["assets_mean"]]
        ys = [sweep[s]["by_strategy"][name]["assets_mean"] for s in xs]
        ax2.plot(xs, ys, marker="o", label=name, color=color)
    ax2.set_yscale("log")
    ax2.set_xlabel("cooperator の割合")
    ax2.set_ylabel("平均生涯資産 (対数)")
    ax2.set_title("f=0.4: 混合率と戦略別の平均生涯資産")
    ax2.legend()
    fig.tight_layout()
    fig.savefig(OUT / "fig1_share_sweep.png", dpi=150)

    # ---- 図2: ルールのダイヤル f と善意の生存 ----
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for name, color in (("cooperator", "#27ae60"), ("rational", "#c0392b")):
        ys = [f_sweep[f]["by_strategy"][name]["lifespan_mean"] for f in F_SWEEP]
        ax.plot(F_SWEEP, ys, marker="o", label=name, color=color)
    ax.axvline(
        1 / 3,
        color="#7f8c8d",
        linestyle="--",
        label="理論閾値 f=(t−1)/2t=1/3",
    )
    ax.set_yscale("log")
    ax.set_xlabel("一方的敵対の失敗確率 f")
    ax.set_ylabel("平均寿命 (ターン, 対数)")
    ax.set_title("cooperator 30% 固定: ルールのダイヤル f と寿命 (5シード平均)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "fig2_f_dial.png", dpi=150)

    # ---- 図3: クラスタ効果 (f=0.4) ----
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
    ax.set_ylim(0, ax.get_ylim()[1] * 1.15)
    ax.set_xticks(xs)
    ax.set_xlabel("誕生時の cooperator 隣人数")
    ax.set_ylabel("平均寿命 (ターン)")
    ax.set_title("f=0.4: 誰の隣に生まれたかと寿命 (混合世界全体, 5シード)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "fig3_cluster_effect.png", dpi=150)

    # ---- レポート本文で参照する数値 ----
    def round_block(v: dict) -> dict:
        return {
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
        }

    numbers = {
        "seed": SEED,
        "sweep_seeds": list(SWEEP_SEEDS),
        "fail_prob": F,
        "sweep": {f"{s:.1f}": round_block(v) for s, v in sweep.items()},
        "f_sweep_at_c30": {f"{f:.2f}": round_block(v) for f, v in f_sweep.items()},
        "cluster_effect": cluster_numbers,
    }
    (OUT / "numbers.json").write_text(
        json.dumps(numbers, ensure_ascii=False, indent=2)
    )
    print(json.dumps(numbers, ensure_ascii=False, indent=2))
    print(f"\nfigures & numbers written to {OUT}/")


if __name__ == "__main__":
    main()
