from __future__ import annotations

import enum
from collections import deque
from dataclasses import dataclass, field


class Action(enum.Enum):
    COOPERATE = "cooperate"
    HOSTILE = "hostile"
    ISOLATE = "isolate"


class Agent:
    """1ユニットに住むエージェント。ユニットからは移動できない。"""

    def __init__(
        self,
        agent_id: int,
        unit_index: int,
        life: int,
        strategy_name: str,
        born_turn: int,
        history_window: int,
    ) -> None:
        self.id = agent_id
        self.unit_index = unit_index
        self.life = life
        self.strategy_name = strategy_name
        self.born_turn = born_turn
        self.dead_turn: int | None = None

        # 各隣接方向(-1: 左, +1: 右)から自分に向けられた行動の履歴
        self.incoming_history: dict[int, deque[Action]] = {
            -1: deque(maxlen=history_window),
            +1: deque(maxlen=history_window),
        }
        # ターンごとの生命力の推移(観測用)
        self.life_series: list[int] = []
        self.action_counts: dict[Action, int] = {a: 0 for a in Action}

    @property
    def alive(self) -> bool:
        return self.dead_turn is None


@dataclass
class NeighborView:
    """エージェントが隣人について観測できる情報。"""

    exists: bool
    life: int | None  # 観測不可の設定なら None
    incoming_history: tuple[Action, ...]  # 相手が自分に向けた行動の履歴
    their_debt_to_me: int  # 相手が自分に返済すべき残りターン数
    my_debt_to_them: int


@dataclass
class Observation:
    """行動決定時にエージェントへ渡される観測情報。"""

    my_life: int
    unit_yield_last: int | None
    left: NeighborView
    right: NeighborView


@dataclass
class AgentRecord:
    """死亡時(または打ち切り時)に確定する生涯記録。"""

    agent_id: int
    unit_index: int
    strategy_name: str
    born_turn: int
    dead_turn: int | None  # None = シミュレーション終了まで生存(打ち切り)
    lifespan: int
    life_series: list[int] = field(repr=False, default_factory=list)
    action_counts: dict[str, int] = field(default_factory=dict)
