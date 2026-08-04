from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any

from .model import AgentRecord


def _series_stats(series: list[int]) -> dict[str, float]:
    """生涯の生命力推移からの統計。volatility はターン間変化量の標準偏差。"""
    if not series:
        return {"max": 0, "mean": 0.0, "median": 0.0, "stdev": 0.0, "volatility": 0.0}
    diffs = [b - a for a, b in zip(series, series[1:])]
    return {
        "max": max(series),
        "mean": statistics.fmean(series),
        "median": statistics.median(series),
        "stdev": statistics.pstdev(series),
        "volatility": statistics.pstdev(diffs) if diffs else 0.0,
    }


def _aggregate(records: list[AgentRecord]) -> dict[str, Any]:
    lifespans = [r.lifespan for r in records]
    per_agent = [_series_stats(r.life_series) for r in records]
    action_totals: dict[str, int] = defaultdict(int)
    for r in records:
        for action, count in r.action_counts.items():
            action_totals[action] += count
    total_actions = sum(action_totals.values()) or 1
    # 生涯資産 = 生涯に保持した生命力の総和(推移の合計)
    lifetime_assets = [sum(r.life_series) for r in records]

    def dist(values: list[float]) -> dict[str, float]:
        if not values:
            return {"mean": 0.0, "median": 0.0, "stdev": 0.0, "max": 0.0, "min": 0.0}
        return {
            "mean": statistics.fmean(values),
            "median": statistics.median(values),
            "stdev": statistics.pstdev(values),
            "max": max(values),
            "min": min(values),
        }

    return {
        "agents": len(records),
        "deaths": sum(1 for r in records if r.dead_turn is not None),
        "lifespan": dist([float(v) for v in lifespans]),
        "lifetime_assets": dist([float(v) for v in lifetime_assets]),
        "life_stats_mean": {
            key: statistics.fmean([s[key] for s in per_agent]) if per_agent else 0.0
            for key in ("max", "mean", "median", "stdev", "volatility")
        },
        "action_ratio": {
            action: action_totals[action] / total_actions
            for action in ("cooperate", "hostile", "isolate")
        },
        "action_counts": dict(action_totals),
    }


def summarize(
    records: list[AgentRecord],
    total_yield_generated: int,
    total_yield_collected: int,
) -> dict[str, Any]:
    by_strategy: dict[str, list[AgentRecord]] = defaultdict(list)
    for r in records:
        by_strategy[r.strategy_name].append(r)

    total_lifetime_assets = sum(sum(r.life_series) for r in records)
    return {
        "overall": _aggregate(records),
        "by_strategy": {
            name: _aggregate(rs) for name, rs in sorted(by_strategy.items())
        },
        "world": {
            "total_yield_generated": total_yield_generated,
            "total_yield_collected": total_yield_collected,
            "total_lifetime_assets": total_lifetime_assets,
            "assets_per_yield_generated": (
                total_lifetime_assets / total_yield_generated
                if total_yield_generated > 0
                else None
            ),
        },
    }


def records_to_csv_rows(records: list[AgentRecord]) -> list[dict[str, Any]]:
    rows = []
    for r in records:
        stats = _series_stats(r.life_series)
        rows.append(
            {
                "agent_id": r.agent_id,
                "unit_index": r.unit_index,
                "strategy": r.strategy_name,
                "born_turn": r.born_turn,
                "dead_turn": r.dead_turn if r.dead_turn is not None else "",
                "lifespan": r.lifespan,
                "lifetime_assets": sum(r.life_series),
                "life_max": stats["max"],
                "life_mean": round(stats["mean"], 3),
                "life_median": stats["median"],
                "life_stdev": round(stats["stdev"], 3),
                "life_volatility": round(stats["volatility"], 3),
                "cooperate": r.action_counts.get("cooperate", 0),
                "hostile": r.action_counts.get("hostile", 0),
                "isolate": r.action_counts.get("isolate", 0),
            }
        )
    return rows
