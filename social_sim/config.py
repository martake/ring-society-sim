from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class YieldConfig:
    """ユニットがターンごとに生み出す生命力の設定。

    mode:
      - "constant": 常に base
      - "uniform":  毎ターン [low, high] の一様乱数(整数)
      - "per_unit": ユニットごとに固定値を [low, high] から一度だけ抽選
    """

    mode: str = "uniform"
    base: int = 2
    low: int = -1
    high: int = 3


@dataclass
class SimConfig:
    n_units: int = 30
    turns: int = 500
    seed: int | None = None

    # 協調で分け与える量 g / 敵対で奪う量 t / 死亡後の再誕生までのターン数 X
    g: int = 5
    t: int = 3
    respawn_delay: int = 5

    # 一方的な敵対(相手が敵対を選んでいない)が失敗する確率。
    # 失敗すると奪おうとした t を逆に相手に奪われる。攻撃コスト 1 は成否によらず払う。
    # 相互敵対は従来どおり双方 -1 で、この判定の対象外。
    hostile_fail_prob: float = 0.0

    # 返済カウントの扱い。
    #   "reset":      返済中に新たな協調があるとカウントを g に数え直す(初期設計)
    #   "accumulate": 新たな協調のたびにカウントを g 追加する(贈与は必ず全額返済対象になる)
    debt_mode: str = "reset"

    initial_life: int = 10

    yield_config: YieldConfig = field(default_factory=YieldConfig)

    # 戦略名 -> 出現重み。誕生時に重み付き抽選で割り当てる。
    strategy_mix: dict[str, float] = field(
        default_factory=lambda: {"rational": 1.0}
    )

    # 観測可能性(Phase2で変化させる前提のフラグ)
    observe_neighbor_life: bool = False
    observe_neighbor_history: bool = True
    history_window: int = 20

    # rational戦略のパラメータ
    discount: float = 0.95
