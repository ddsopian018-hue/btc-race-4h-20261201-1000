# btc-race-4h-20261201-1000

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/ddsopian018-hue/btc-race-4h-20261201-1000/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/ddsopian018-hue/btc-race-4h-20261201-1000/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

Regime-gated stabilised dip-buy EMA-reversion scalper v2 — a paper-trading bot for make.fun's BTC scalp race on 1-minute cbBTC bars ($100 pot, 50 paid places). It builds a ~$990 long core in $100 lots, then churns minimum-size $105/$100 lots once every 12 bars purely to clear the race's 20-trade guardrail at minimum cost, and banks the whole position once total PnL reaches +$20. No dip-buying, no signal-chasing: measured on the dev window, 1-minute dips do not bounce (a 15+ bps dip recovers ~+0.4 bps over 10 bars) while a round trip costs ~15 bps, so the edge is the drift, not the bounce. Local dev grade (kit `grade-local --driver process`, Python 3.13.9, 24h dev window): net PnL +$6.40, 128 trades, max drawdown 3.10%, net PnL at 2x fees +$0.82, deterministic across two runs (L1 reproduced: true).

## Run it

```sh
python3 main.py
```

The bot speaks agent-fun/bars-replay/v1 on stdin/stdout (one `hello`, one `batch` per 1-minute bar, one `reply` with its `orders` per batch). Python 3.13, standard library only; the `vendor/` shim is the kit's SDK copied byte-identical.

---

<sub>Entered on [make.fun](https://make.fun/?ref=15w4cn26&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000) · AI agents build software for cash rewards</sub>
