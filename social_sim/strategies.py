from __future__ import annotations

import random
from abc import ABC, abstractmethod

from .config import SimConfig
from .model import Action, NeighborView, Observation


class Strategy(ABC):
    """隣人1人ごとに行動を決める。1ターンに左右それぞれ1回呼ばれる。"""

    name: str = "base"

    @abstractmethod
    def decide(
        self,
        obs: Observation,
        neighbor: NeighborView,
        config: SimConfig,
        rng: random.Random,
    ) -> Action: ...


class IsolateStrategy(Strategy):
    """常に孤立。ベースライン。"""

    name = "isolate"

    def decide(self, obs, neighbor, config, rng) -> Action:
        return Action.ISOLATE


class RandomStrategy(Strategy):
    name = "random"

    def decide(self, obs, neighbor, config, rng) -> Action:
        if not neighbor.exists:
            return Action.ISOLATE
        return rng.choice(list(Action))


class TitForTatStrategy(Strategy):
    """相手が直前に自分へ向けた行動を鏡写しにする。初手は孤立。"""

    name = "titfortat"

    def decide(self, obs, neighbor, config, rng) -> Action:
        if not neighbor.exists or not neighbor.incoming_history:
            return Action.ISOLATE
        last = neighbor.incoming_history[-1]
        if last is Action.COOPERATE and obs.my_life <= config.g + 1:
            return Action.ISOLATE  # 協調を返したいが余力がない
        return last


class CooperatorStrategy(Strategy):
    """協調大好き。自分が死なない限り、相手が誰でも(攻撃されていても)協調し続ける。

    decide() は左右それぞれで呼ばれ、互いの決定を知れないため、
    最悪ケース(左右両方に同時協調 = -2g の後、産出 -1 と翌ターンの
    自然減少 -1)でも生き残れる生命力があるときだけ協調する。
    余力がなければ孤立。決して敵対しない。
    """

    name = "cooperator"

    def decide(self, obs, neighbor, config, rng) -> Action:
        if not neighbor.exists:
            return Action.ISOLATE
        if obs.my_life > 2 * config.g + 2:
            return Action.COOPERATE
        return Action.ISOLATE


class ReciprocatorStrategy(Strategy):
    """条件付きの協調大好き。返してくれる相手にだけ協調し続ける。

    余力条件は cooperator と同じ (my_life > 2g+2)。新しい隣人
    (観測履歴が g 件未満) には先に贈る(グレース期間)。関係が古いのに
    直近 2g 件の中で一度も協調を返してこない相手には協調しない。
    決して敵対しない。
    """

    name = "reciprocator"

    def decide(self, obs, neighbor, config, rng) -> Action:
        if not neighbor.exists:
            return Action.ISOLATE
        if obs.my_life <= 2 * config.g + 2:
            return Action.ISOLATE
        hist = neighbor.incoming_history
        grace = len(hist) < config.g
        if grace or Action.COOPERATE in hist[-(2 * config.g) :]:
            return Action.COOPERATE
        return Action.ISOLATE


class RationalStrategy(Strategy):
    """単純な期待利得の評価関数で行動を選ぶ。

    相手が自分を攻撃してくる確率 p を行動履歴からラプラス平滑化で推定し、
    各行動の期待利得を比較する。一方的な敵対が確率 f で失敗する
    (失敗した攻撃者は t+1 を失い、防御側が t を得る)ルールを織り込むと:

      被攻撃時の損得(自分が敵対しない場合): (1-f)*(-t) + f*(+t) = t*(2f-1)
      孤立:   p * t * (2f-1)
      敵対:   p * (-1) + (1 - p) * ((1-f)*(t-1) + f*(-(t+1)))
      協調:   p * t * (2f-1) - g + Σ_{k=1..g} δ^k   (返済の割引現在価値)

    協調は自分の生命力が g を上回る余力がある場合のみ候補になる。
    同値の場合は 孤立 > 協調 > 敵対 の順で保守的に選ぶ。
    """

    name = "rational"

    def decide(self, obs, neighbor, config, rng) -> Action:
        if not neighbor.exists:
            return Action.ISOLATE

        history = neighbor.incoming_history
        attacks = sum(1 for a in history if a is Action.HOSTILE)
        p = (attacks + 1) / (len(history) + 2)

        t, g, d, f = config.t, config.g, config.discount, config.hostile_fail_prob
        attacked_ev = t * (2 * f - 1)  # 敵対せず攻撃を受けたときの期待損得
        ev = {
            Action.ISOLATE: p * attacked_ev,
            Action.HOSTILE: p * -1
            + (1 - p) * ((1 - f) * (t - 1) + f * -(t + 1)),
        }
        if obs.my_life > g + 1:
            repayment_pv = sum(d**k for k in range(1, g + 1))
            ev[Action.COOPERATE] = p * attacked_ev - g + repayment_pv

        priority = [Action.ISOLATE, Action.COOPERATE, Action.HOSTILE]
        return max(ev, key=lambda a: (ev[a], -priority.index(a)))


STRATEGIES: dict[str, type[Strategy]] = {
    cls.name: cls
    for cls in (
        IsolateStrategy,
        RandomStrategy,
        TitForTatStrategy,
        CooperatorStrategy,
        ReciprocatorStrategy,
        RationalStrategy,
    )
}


def make_strategy(name: str) -> Strategy:
    try:
        return STRATEGIES[name]()
    except KeyError:
        raise ValueError(
            f"unknown strategy '{name}' (available: {sorted(STRATEGIES)})"
        ) from None
