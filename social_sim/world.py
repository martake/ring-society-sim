from __future__ import annotations

import random
from collections import defaultdict

from .config import SimConfig
from .model import Action, Agent, AgentRecord, NeighborView, Observation
from .strategies import Strategy, make_strategy


class World:
    """円環状の n ユニットからなる世界。1ターンの流れ:

    0. 再誕生: 死亡から respawn_delay ターン経過したユニットに新エージェント誕生
    1. 生命力の自然減少 (-1) → 死亡判定
    2. 生存エージェントが左右の隣人への行動を決定
    3. 行動結果の同時解決 (返済 → 相互作用 → 一括適用) → 死亡判定
    4. ユニットの産出する生命力を獲得 → 死亡判定

    生命力が 0 以下になった時点で死亡。全ての増減は同時適用で、
    同一ターン内では相手の死亡は次フェーズまで互いの行動に影響しない。
    """

    def __init__(self, config: SimConfig) -> None:
        if config.n_units < 3:
            raise ValueError("n_units must be >= 3 (ring topology)")
        self.config = config
        self.rng = random.Random(config.seed)
        self.turn = 0
        self.next_agent_id = 0

        n = config.n_units
        self.agents: list[Agent | None] = [None] * n
        self.respawn_at: list[int | None] = [None] * n
        # debts[(debtor_id, creditor_id)] = 残り返済ターン数
        self.debts: dict[tuple[int, int], int] = {}
        self.agents_by_id: dict[int, Agent] = {}

        self._strategies: dict[str, Strategy] = {}
        self._per_unit_yield: list[int] | None = None
        if config.yield_config.mode == "per_unit":
            yc = config.yield_config
            self._per_unit_yield = [
                self.rng.randint(yc.low, yc.high) for _ in range(n)
            ]
        self._last_yield: list[int | None] = [None] * n

        self.records: list[AgentRecord] = []
        self.total_yield_generated = 0
        self.total_yield_collected = 0
        self.turn_stats: list[dict[str, int]] = []

        for i in range(n):
            self._spawn(i)

    # ---------- setup helpers ----------

    def _strategy(self, name: str) -> Strategy:
        if name not in self._strategies:
            self._strategies[name] = make_strategy(name)
        return self._strategies[name]

    def _pick_strategy_name(self) -> str:
        mix = self.config.strategy_mix
        names = list(mix)
        weights = [mix[n] for n in names]
        return self.rng.choices(names, weights=weights, k=1)[0]

    def _spawn(self, unit_index: int) -> None:
        agent = Agent(
            agent_id=self.next_agent_id,
            unit_index=unit_index,
            life=self.config.initial_life,
            strategy_name=self._pick_strategy_name(),
            born_turn=self.turn,
            history_window=self.config.history_window,
        )
        self.next_agent_id += 1
        self.agents[unit_index] = agent
        self.agents_by_id[agent.id] = agent
        self.respawn_at[unit_index] = None

    # ---------- per-turn phases ----------

    def _unit_yield(self, unit_index: int) -> int:
        yc = self.config.yield_config
        if yc.mode == "constant":
            return yc.base
        if yc.mode == "per_unit":
            assert self._per_unit_yield is not None
            return self._per_unit_yield[unit_index]
        if yc.mode == "uniform":
            return self.rng.randint(yc.low, yc.high)
        raise ValueError(f"unknown yield mode: {yc.mode}")

    def _kill(self, agent: Agent) -> None:
        agent.dead_turn = self.turn
        self.agents[agent.unit_index] = None
        self.respawn_at[agent.unit_index] = self.turn + self.config.respawn_delay
        self.debts = {
            k: v
            for k, v in self.debts.items()
            if agent.id not in k
        }
        self.records.append(self._make_record(agent))

    def _make_record(self, agent: Agent) -> AgentRecord:
        end = agent.dead_turn if agent.dead_turn is not None else self.turn
        return AgentRecord(
            agent_id=agent.id,
            unit_index=agent.unit_index,
            strategy_name=agent.strategy_name,
            born_turn=agent.born_turn,
            dead_turn=agent.dead_turn,
            lifespan=end - agent.born_turn,
            life_series=agent.life_series,
            action_counts={a.value: c for a, c in agent.action_counts.items()},
        )

    def _check_deaths(self) -> None:
        for agent in list(self.agents_by_id.values()):
            if agent.alive and agent.life <= 0:
                self._kill(agent)

    def _neighbor_view(self, agent: Agent, direction: int) -> NeighborView:
        n = self.config.n_units
        neighbor = self.agents[(agent.unit_index + direction) % n]
        if neighbor is None:
            return NeighborView(False, None, (), 0, 0)
        history = (
            tuple(agent.incoming_history[direction])
            if self.config.observe_neighbor_history
            else ()
        )
        return NeighborView(
            exists=True,
            life=neighbor.life if self.config.observe_neighbor_life else None,
            incoming_history=history,
            their_debt_to_me=self.debts.get((neighbor.id, agent.id), 0),
            my_debt_to_them=self.debts.get((agent.id, neighbor.id), 0),
        )

    def step(self) -> None:
        self.turn += 1
        n = self.config.n_units

        # 0. 再誕生
        for i in range(n):
            due = self.respawn_at[i]
            if self.agents[i] is None and due is not None and self.turn >= due:
                self._spawn(i)

        # 1. 自然減少
        for agent in self.agents:
            if agent is not None:
                agent.life -= 1
        self._check_deaths()

        # 2. 行動決定 (direction -> {unit_index: Action})
        decisions: dict[int, dict[int, Action]] = {-1: {}, +1: {}}
        for agent in self.agents:
            if agent is None:
                continue
            left = self._neighbor_view(agent, -1)
            right = self._neighbor_view(agent, +1)
            obs = Observation(
                my_life=agent.life,
                unit_yield_last=self._last_yield[agent.unit_index],
                left=left,
                right=right,
            )
            strategy = self._strategy(agent.strategy_name)
            for direction, view in ((-1, left), (+1, right)):
                if not view.exists:
                    continue
                action = strategy.decide(obs, view, self.config, self.rng)
                decisions[direction][agent.unit_index] = action
                agent.action_counts[action] += 1

        # 3a. 既存の借りの返済 (協調契約: 毎ターン 1 を返す)
        deltas: dict[int, int] = defaultdict(int)
        for (debtor_id, creditor_id), remaining in list(self.debts.items()):
            deltas[debtor_id] -= 1
            deltas[creditor_id] += 1
            if remaining <= 1:
                del self.debts[(debtor_id, creditor_id)]
            else:
                self.debts[(debtor_id, creditor_id)] = remaining - 1

        # 3b. 相互作用の解決 (各隣接ペアを一度ずつ)
        g, t = self.config.g, self.config.t
        accumulate = self.config.debt_mode == "accumulate"

        def add_debt(debtor: Agent, creditor: Agent) -> None:
            key = (debtor.id, creditor.id)
            if accumulate:
                self.debts[key] = self.debts.get(key, 0) + g
            else:
                self.debts[key] = g  # 新しい協調で返済カウントを数え直す

        fail_prob = self.config.hostile_fail_prob
        turn_actions = {a: 0 for a in Action}
        hostile_failures = 0

        def resolve_one_sided_attack(attacker: Agent, defender: Agent) -> None:
            # fail_prob=0 のときは乱数を消費しない (Phase 1 の再現性維持)
            nonlocal hostile_failures
            if fail_prob > 0 and self.rng.random() < fail_prob:
                deltas[attacker.id] -= t + 1  # 攻撃コスト 1 + 奪おうとした t を逆に奪われる
                deltas[defender.id] += t
                hostile_failures += 1
            else:
                deltas[attacker.id] += t - 1
                deltas[defender.id] -= t

        for i in range(n):
            j = (i + 1) % n
            if n == 2 and i == 1:
                break  # n=2 では同じペアを二重に処理しない
            x, y = self.agents[i], self.agents[j]
            if x is None or y is None:
                continue
            ax = decisions[+1].get(i, Action.ISOLATE)  # x が右隣 y へ
            ay = decisions[-1].get(j, Action.ISOLATE)  # y が左隣 x へ
            turn_actions[ax] += 1
            turn_actions[ay] += 1
            y.incoming_history[-1].append(ax)
            x.incoming_history[+1].append(ay)

            if ax is Action.HOSTILE and ay is Action.HOSTILE:
                deltas[x.id] -= 1
                deltas[y.id] -= 1
            else:
                if ax is Action.HOSTILE:
                    resolve_one_sided_attack(x, y)
                if ay is Action.HOSTILE:
                    resolve_one_sided_attack(y, x)
            # 協調は攻撃を受けたかに関わらず成立する(同時解決)
            if ax is Action.COOPERATE:
                deltas[x.id] -= g
                deltas[y.id] += g
                add_debt(y, x)
            if ay is Action.COOPERATE:
                deltas[y.id] -= g
                deltas[x.id] += g
                add_debt(x, y)

        for agent_id, delta in deltas.items():
            agent = self.agents_by_id[agent_id]
            if agent.alive:
                agent.life += delta
        self._check_deaths()

        # 4. ユニットの産出
        for i in range(n):
            produced = self._unit_yield(i)
            self._last_yield[i] = produced
            self.total_yield_generated += produced
            agent = self.agents[i]
            if agent is not None:
                agent.life += produced
                self.total_yield_collected += produced
        self._check_deaths()

        # 記録
        population = 0
        total_life = 0
        for agent in self.agents:
            if agent is not None:
                agent.life_series.append(agent.life)
                population += 1
                total_life += agent.life
        self.turn_stats.append(
            {
                "turn": self.turn,
                "population": population,
                "total_life": total_life,
                "cooperate": turn_actions[Action.COOPERATE],
                "hostile": turn_actions[Action.HOSTILE],
                "isolate": turn_actions[Action.ISOLATE],
                "hostile_fail": hostile_failures,
            }
        )

    def run(self) -> list[AgentRecord]:
        for _ in range(self.config.turns):
            self.step()
        # 打ち切り: 終了時点で生存しているエージェントも記録する
        finished = self.records + [
            self._make_record(a) for a in self.agents if a is not None
        ]
        return finished
