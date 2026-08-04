# ring-society-sim

円環世界のエージェント社会シミュレーション。「社会の変化は、その時のルールの下で個々人が最も得をするように動いた結果である」という前提を、最小限のモデルで検証する実験。

円環状に並んだ 30 のエージェントが、毎ターン隣人への行動(協調 / 敵対 / 孤立)を選び、生命力が尽きると死ぬ。この土台の上でルール(敵対のリスク、返済の契約細則)とエージェントの特性(利得計算のみ / 無条件の善意 / 条件付きの善意)を1フェーズ1つずつ変え、社会がどう変わるかを観測した。

## 何がわかったか

**→ [総括: 円環世界の5フェーズで何がわかったか](docs/summary.md)**

- 利得計算だけのエージェントの世界は、悪意を一切仮定していないのに**必然的に全面戦争**になる(敵対が厳密支配戦略)。対立の説明に「本能」は要らなかった。
- 逆に**協調は、利得計算からは構造的に出てこない**。「与えること自体が喜び」という特性を注入して初めて社会(相互扶助の保険網)が形成された — この世界で本能の座を要求するのは、争いではなく協調の側だった。
- ルールは**執行されないまま**社会を反転させる(罰の脅威が期待利得を書き換え、罰は一度も発動しない)。ただし1つのルールは、それが禁じたものしか直さない。
- そして**テイカーは最後まで頂点にいた**。条件付きの善意は格差を消し(公正)、制度の修正は世界を豊かにした(繁栄)が、両立はせず、「善意が一番得をする世界」は5フェーズかけても作れなかった。

設計は [docs/social-sim-init.md](docs/social-sim-init.md)、実装上の解釈・決定は [docs/implementation-notes.md](docs/implementation-notes.md) を参照。

検証レポート(各フェーズ1コミット・git タグ・再現スクリプト付き):

- [Phase 1: 単純な期待利得エージェント](docs/reports/phase1/report.md) — 図表は `scripts/phase1_report.py` で再現可能
- [Phase 2: 敵対にリスクを与えると社会はどうなるか](docs/reports/phase2/report.md) — 図表は `scripts/phase2_report.py` で再現可能
- [Phase 3: 「協調大好き」エージェントは世界を変えるか](docs/reports/phase3/report.md) — 図表は `scripts/phase3_report.py` で再現可能
- [Phase 4: ルールが善意を保護する世界で、少数の善意は定着するか](docs/reports/phase4/report.md) — 図表は `scripts/phase4_report.py` で再現可能
- [Phase 5: 条件付きの善意 vs 制度の修正 — ただ乗りへの2つの解の対決](docs/reports/phase5/report.md) — 図表は `scripts/phase5_report.py` で再現可能

依存ライブラリなし(Python 3.10+ の標準ライブラリのみ)。

## 実行

```sh
# デフォルト(rational 100%, n=30, 500ターン)
python3 -m social_sim --seed 42

# 混合戦略で結果を out/ に保存
python3 -m social_sim --seed 42 \
  --strategies "rational=0.25,titfortat=0.25,random=0.25,isolate=0.25" \
  --out out/mixed
```

主なオプション: `--units` `--turns` `--g` `--t` `--hostile-fail-prob` `--debt-mode {reset,accumulate}` `--respawn` `--initial-life` `--yield-mode {constant,uniform,per_unit}` `--yield-min/--yield-max` `--observe-life`。全一覧は `--help`。

出力:

- 標準出力 / `summary.json` — 全体・戦略別の寿命、行動傾向、生涯資産の統計と、世界の産出資産との比
- `agents.csv` — エージェントごとの生涯記録(寿命・資産統計・行動回数)
- `turns.csv` — ターンごとの人口・総生命力・行動数の時系列

## 戦略

| 名前 | 挙動 |
|---|---|
| `rational` | 相手の攻撃確率を履歴から推定し、単純な期待利得を最大化 |
| `titfortat` | 相手が直前に自分へ向けた行動を鏡写し(初手は孤立) |
| `cooperator` | 協調大好き。死なない余力(生命力 > 2g+2)がある限り無条件で協調し、決して敵対しない |
| `reciprocator` | 条件付きの協調大好き。新しい隣人には先に贈るが、協調を返してこない相手には協調をやめる |
| `random` | 3行動から一様ランダム |
| `isolate` | 常に孤立 |

新しい戦略は `social_sim/strategies.py` の `Strategy` を継承して追加する。

## テスト

```sh
python3 -m unittest discover -s tests
```

## 構成

```
social_sim/
  config.py      # SimConfig / YieldConfig
  model.py       # Agent, Action, Observation, AgentRecord
  strategies.py  # 行動決定(評価関数)の実装
  world.py       # 世界エンジン(ターン処理)
  metrics.py     # 観測値の集計
  cli.py         # CLI
tests/
```
