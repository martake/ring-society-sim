import unittest

from social_sim.config import SimConfig, YieldConfig
from social_sim.model import Action
from social_sim.strategies import STRATEGIES, Strategy
from social_sim.world import World


class CoopRightOnce(Strategy):
    """初回のみ右隣に協調し、以後は孤立する(テスト用)。"""

    name = "coop_right_once"

    def __init__(self):
        self.done = False

    def decide(self, obs, neighbor, config, rng):
        if neighbor is obs.right and not self.done:
            self.done = True
            return Action.COOPERATE
        return Action.ISOLATE


class CoopRightOnTurns(Strategy):
    """指定した呼び出し回数目に右隣へ協調する(テスト用)。"""

    name = "coop_right_on_turns"
    turns = frozenset()

    def __init__(self):
        self.count = 0

    def decide(self, obs, neighbor, config, rng):
        if neighbor is obs.right:
            self.count += 1
            if self.count in self.turns:
                return Action.COOPERATE
        return Action.ISOLATE


class HostileRightOnce(Strategy):
    name = "hostile_right_once"

    def __init__(self):
        self.done = False

    def decide(self, obs, neighbor, config, rng):
        if neighbor is obs.right and not self.done:
            self.done = True
            return Action.HOSTILE
        return Action.ISOLATE


class AlwaysHostile(Strategy):
    name = "always_hostile"

    def decide(self, obs, neighbor, config, rng):
        return Action.HOSTILE


for cls in (CoopRightOnce, CoopRightOnTurns, HostileRightOnce, AlwaysHostile):
    STRATEGIES[cls.name] = cls


def make_config(**kwargs) -> SimConfig:
    defaults = dict(
        n_units=3,
        turns=10,
        seed=1,
        g=4,
        t=3,
        respawn_delay=5,
        initial_life=20,
        yield_config=YieldConfig(mode="constant", base=1),
        strategy_mix={"isolate": 1.0},
    )
    defaults.update(kwargs)
    return SimConfig(**defaults)


class CooperationTest(unittest.TestCase):
    def test_loan_and_repayment(self):
        world = World(make_config())
        a0, a1 = world.agents[0], world.agents[1]
        a0.strategy_name = "coop_right_once"

        # ターン1: A0 が A1 に協調 (g=4)。upkeep -1, yield +1 は相殺。
        world.step()
        self.assertEqual(a0.life, 16)
        self.assertEqual(a1.life, 24)
        self.assertEqual(world.debts[(a1.id, a0.id)], 4)

        # 以後 4 ターンかけて毎ターン 1 ずつ返済され、貸しは消える。
        for _ in range(4):
            world.step()
        self.assertEqual(a0.life, 20)
        self.assertEqual(a1.life, 20)
        self.assertNotIn((a1.id, a0.id), world.debts)

    def test_new_cooperation_resets_repayment_count(self):
        world = World(make_config())
        a0, a1 = world.agents[0], world.agents[1]
        a0.strategy_name = "coop_right_on_turns"
        CoopRightOnTurns.turns = frozenset({1, 3})

        world.step()  # ターン1: 協調 → 残り4
        world.step()  # ターン2: 返済1 → 残り3
        self.assertEqual(world.debts[(a1.id, a0.id)], 3)
        world.step()  # ターン3: 返済で残り2になった後、新たな協調で4に数え直し
        self.assertEqual(world.debts[(a1.id, a0.id)], 4)


class CooperatorTest(unittest.TestCase):
    def test_mutual_cooperation_is_stable(self):
        # 閾値 2g+2 = 10 を超える生命力があるので全員が両隣に協調する。
        world = World(
            make_config(strategy_mix={"cooperator": 1.0}, initial_life=20)
        )
        world.step()
        # 与える 2g と受け取る 2g が相殺し、upkeep -1 / yield +1 も相殺。
        for agent in world.agents:
            self.assertEqual(agent.life, 20)
            self.assertEqual(agent.action_counts[Action.COOPERATE], 2)
        # n=3 の円環では 3 ペア x 双方向 = 6 本の貸し借りが生まれる
        self.assertEqual(len(world.debts), 6)

    def test_isolates_when_life_insufficient(self):
        # 自然減少後の生命力 9 は閾値 10 を超えないため協調しない。
        world = World(
            make_config(strategy_mix={"cooperator": 1.0}, initial_life=10)
        )
        world.step()
        for agent in world.agents:
            self.assertEqual(agent.life, 10)
            self.assertEqual(agent.action_counts[Action.COOPERATE], 0)
        self.assertEqual(world.debts, {})

    def test_never_hostile_even_under_attack(self):
        world = World(
            make_config(
                strategy_mix={"cooperator": 1.0}, initial_life=30, turns=20
            )
        )
        world.agents[0].strategy_name = "always_hostile"
        records = world.run()
        for r in records:
            if r.strategy_name == "cooperator":
                self.assertEqual(r.action_counts.get("hostile", 0), 0)


class ReciprocatorTest(unittest.TestCase):
    def test_grace_then_stops_against_non_reciprocator(self):
        # g=4: グレース期間は観測履歴 4 件未満。isolate 相手には
        # 最初の 4 ターンだけ贈り、以後は協調しなくなる。
        world = World(make_config(initial_life=40, turns=12))
        agent = world.agents[0]
        agent.strategy_name = "reciprocator"
        for _ in range(12):
            world.step()
        self.assertEqual(agent.action_counts[Action.COOPERATE], 8)  # 4ターン x 両隣
        self.assertGreater(agent.action_counts[Action.ISOLATE], 0)
        self.assertEqual(agent.action_counts[Action.HOSTILE], 0)

    def test_mutual_reciprocation_is_sustained(self):
        # 全員 reciprocator ならグレース期間で贈り合いが始まり、
        # 互恵確認により期間終了後も協調が続く。
        world = World(
            make_config(strategy_mix={"reciprocator": 1.0}, initial_life=40, turns=12)
        )
        for _ in range(12):
            world.step()
        for agent in world.agents:
            # グレース期間だけなら最大 8。それを超えて協調が続いている。
            self.assertGreater(agent.action_counts[Action.COOPERATE], 8)


class DebtModeTest(unittest.TestCase):
    def test_accumulate_adds_instead_of_reset(self):
        world = World(make_config(debt_mode="accumulate"))
        a0, a1 = world.agents[0], world.agents[1]
        a0.strategy_name = "coop_right_on_turns"
        CoopRightOnTurns.turns = frozenset({1, 3})

        world.step()  # ターン1: 協調 → 残り4
        world.step()  # ターン2: 返済1 → 残り3
        self.assertEqual(world.debts[(a1.id, a0.id)], 3)
        world.step()  # ターン3: 返済で残り2になった後、新たな協調で 2+4=6
        self.assertEqual(world.debts[(a1.id, a0.id)], 6)


class HostilityTest(unittest.TestCase):
    def test_one_sided_attack(self):
        world = World(make_config())
        a0, a1 = world.agents[0], world.agents[1]
        a0.strategy_name = "hostile_right_once"

        world.step()
        # t=3: 攻撃側 +2, 被攻撃側 -3 (upkeep/yield は相殺)
        self.assertEqual(a0.life, 22)
        self.assertEqual(a1.life, 17)

    def test_mutual_hostility(self):
        world = World(
            make_config(strategy_mix={"always_hostile": 1.0}, initial_life=10)
        )
        world.step()
        # 全員が両隣と相互敵対: 2ペア分 -2, upkeep -1, yield +1 → -2/ターン
        for agent in world.agents:
            self.assertEqual(agent.life, 8)

    def test_one_sided_attack_failure(self):
        world = World(make_config(hostile_fail_prob=1.0))
        a0, a1 = world.agents[0], world.agents[1]
        a0.strategy_name = "hostile_right_once"

        world.step()
        # 失敗確定: 攻撃側 -(t+1) = -4, 被攻撃側 +t = +3 (upkeep/yield は相殺)
        self.assertEqual(a0.life, 16)
        self.assertEqual(a1.life, 23)
        self.assertEqual(world.turn_stats[0]["hostile_fail"], 1)

    def test_mutual_hostility_never_fails(self):
        world = World(
            make_config(
                strategy_mix={"always_hostile": 1.0},
                initial_life=10,
                hostile_fail_prob=1.0,
            )
        )
        world.step()
        # 相互敵対は失敗判定の対象外: 従来どおり -2/ターン
        for agent in world.agents:
            self.assertEqual(agent.life, 8)
        self.assertEqual(world.turn_stats[0]["hostile_fail"], 0)


class DeathAndRespawnTest(unittest.TestCase):
    def test_death_and_respawn_timing(self):
        world = World(
            make_config(
                initial_life=3,
                respawn_delay=2,
                yield_config=YieldConfig(mode="constant", base=0),
                turns=10,
            )
        )
        first = world.agents[0]
        # 毎ターン -1 のみ: ターン3の自然減少で 0 になり死亡
        world.step()
        world.step()
        self.assertEqual(first.life, 1)
        world.step()
        self.assertFalse(first.alive)
        self.assertEqual(first.dead_turn, 3)
        self.assertIsNone(world.agents[0])

        # X=2: ターン5開始時に再誕生し、そのターンから行動する
        world.step()  # ターン4
        self.assertIsNone(world.agents[0])
        world.step()  # ターン5
        newborn = world.agents[0]
        self.assertIsNotNone(newborn)
        self.assertEqual(newborn.born_turn, 5)

        # 死亡した3体の記録が残っている
        self.assertEqual(len(world.records), 3)
        self.assertEqual(world.records[0].lifespan, 3)

    def test_debts_cancelled_on_death(self):
        world = World(
            make_config(
                initial_life=6,
                yield_config=YieldConfig(mode="constant", base=0),
            )
        )
        a0, a1 = world.agents[0], world.agents[1]
        a0.strategy_name = "coop_right_once"
        world.step()  # A1 が A0 に 4 ターン分の借りを負う
        self.assertIn((a1.id, a0.id), world.debts)
        # A0 は life 6-1-4 = 1 → 返済 +1 でしばらく延命、A1 死亡時に借り消滅を確認
        while a1.alive:
            world.step()
        self.assertNotIn((a1.id, a0.id), world.debts)


class SmokeTest(unittest.TestCase):
    def test_mixed_run_completes(self):
        config = SimConfig(
            n_units=20,
            turns=300,
            seed=42,
            strategy_mix={
                "rational": 0.4,
                "titfortat": 0.3,
                "random": 0.2,
                "isolate": 0.1,
            },
        )
        world = World(config)
        records = world.run()
        self.assertEqual(len(world.turn_stats), 300)
        self.assertGreaterEqual(len(records), 20)
        for agent in world.agents:
            if agent is not None:
                self.assertGreater(agent.life, 0)

    def test_seed_reproducibility(self):
        config = SimConfig(n_units=10, turns=100, seed=7,
                           strategy_mix={"random": 1.0})
        r1 = World(config).run()
        r2 = World(config).run()
        self.assertEqual(
            [(r.agent_id, r.lifespan, r.dead_turn) for r in r1],
            [(r.agent_id, r.lifespan, r.dead_turn) for r in r2],
        )


if __name__ == "__main__":
    unittest.main()
