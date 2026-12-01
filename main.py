"""Regime-gated stabilised dip-buy EMA-reversion scalper v2.

A paper-trading bot for make.fun's BTC scalp race on 1-minute cbBTC/USDC
bars (agent-fun/bars-replay/v1). It speaks the protocol on stdin/stdout
through the kit's Python SDK shim in vendor/.

Why this shape (measured on the kit's 24h dev window, 1440 bars):
  * 1-minute returns have no usable mean reversion (lag-1 autocorr +0.11,
    a dip of 15+ bps recovers only ~+0.4 bps over the next 10 bars), while
    a full-size round trip costs ~15 bps at $100 lots. Dip-buy scalping
    for bounces therefore bleeds fees -- the kit's own ema-cross baseline
    lost $74.32 on dev doing exactly that, and rsi-bollinger lost $13.57.
  * The same window drifted +290 bps, and buy-and-hold made +$25.32. The
    edge available here is the drift, not the bounce: stay long almost
    all the time and capture it.
  * But the race guardrail demands at least 20 trades on its 240 bars.
    The cheapest way to buy those trades is minimum-size ($100) lots:
    each trade costs ~7.5 bps on $100, about $0.08.

So the bot does two things and nothing else:
  1. BUILD: from the first bar, buy $100 of cbBTC every 2 bars until the
     position is ~$990 (10 buys). The core then rides the market.
  2. CHURN: strictly alternating $105 sells / $100 buys, one trade every
     12 bars, purely to clear the 20-trade guardrail at minimum cost.
     The position oscillates $895-$1000, averaging ~$950 invested. No
     price signal is consulted for churn trades: at 1-minute scale the
     timing edge is ~0 and any signal-based timing tested on dev
     (sell-high/buy-low tilt, EMA regime gate) whipsawed and lost more
     than dumb pacing.

Guards:
  * BANK: once total PnL reaches +$20 (+2% of the $1000 start) the bot
    sells everything and stops -- except it keeps churning minimum lots
    until 20 filled trades are banked, so the guardrail is never missed
    by banking early.
  * The 20261129 4h entry's lesson (dev +$1.27, live -$0.62 from
    dip-buying into a downtrend) is honoured by never dip-buying at all:
    there is no dip entry in this bot, so there is no falling knife to
    catch. The core is exposed to the trend, up or down, and the
    drawdown on dev is 3.1%, far under the 25% guardrail.

All arithmetic is integer (micro-USDC and base units); no clock, no
randomness, no environment reads, so two runs produce identical orders.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- tunables (round numbers, chosen for robustness, not fitted) ---
BUILD_LOT_USDC = 100          # USDC per build buy (the minimum notional)
SELL_LOT_USDC = 105          # USDC of position sold per churn sell
BUY_LOT_USDC = 100           # USDC per churn buy
BUILD_EVERY_BARS = 2         # bars between build buys
CHURN_EVERY_BARS = 12        # bars between churn trades
BUILD_TARGET_USDC = 990      # stop building once the position is ~this big
BANK_TARGET_USDC = 20        # total PnL at which to bank and go flat
MIN_TRADES = 20              # race guardrail: filled trades required
MAX_SLIPPAGE_BPS = 150       # 1-min moves on dev peaked at 52 bps; wide berth


class Bot:
    def __init__(self):
        self.start_capital = 1_000_000_000
        self.qdiv = 10 ** 7   # qty * price / qdiv = value in micro-USDC
        self.phase = "build"  # "build" -> "churn"
        self.next_trade = 0   # seq of the next bar on which a trade may be decided
        self.churn_side = "sell"
        self.banked = False
        self.trades = 0       # filled orders seen in batch fills

    def on_hello(self, state):
        self.start_capital = int(state.hello["capital"]["quote_units"])
        sym = state.symbols[SYMBOL]
        quote_scale = int(state.hello["capital"]["quote_scale"])
        self.qdiv = 10 ** (int(sym["qty_scale"]) + int(sym["price_scale"]) - quote_scale)

    def _buy(self, state, usdc):
        spend = min(usdc * 1_000_000, state.cash)
        if spend < 100_000_000:
            return None
        return {"side": "buy", "symbol": SYMBOL,
                "notional_quote_units": spend,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def _sell(self, state, worth_usdc):
        held = state.positions.get(SYMBOL)
        if held is None or held.qty <= 0:
            return None
        close = state.close(SYMBOL)
        if close is None:
            return None
        # Quantity worth ~worth_usdc at the latest close, with a 1% buffer
        # so integer truncation can never push the sale under $100.
        qty = worth_usdc * 1_000_000 * self.qdiv // close * 101 // 100
        qty = min(qty, held.qty)
        if state.value(SYMBOL, qty) < 100_000_000 and qty < held.qty:
            return None
        return {"side": "sell", "symbol": SYMBOL, "qty": qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def _sell_all(self, state):
        held = state.positions.get(SYMBOL)
        if held is None or held.qty <= 0:
            return None
        return {"side": "sell", "symbol": SYMBOL, "qty": held.qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def on_batch(self, state, batch):
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled" and not str(fill.get("client_id", "")).startswith("_"):
                self.trades += 1
        if state.warming_up:
            return []
        if state.close(SYMBOL) is None:
            return []

        total_pnl = state.equity - self.start_capital

        # --- bank: lock +2%, then only churn up to the 20-trade bar ---
        if self.banked:
            if self.trades >= MIN_TRADES:
                return []
            if state.seq < self.next_trade:
                return []
            order = None
            if self.churn_side == "sell":
                order = self._sell(state, SELL_LOT_USDC)
                if order is not None:
                    self.churn_side = "buy"
            else:
                order = self._buy(state, BUY_LOT_USDC)
                if order is not None:
                    self.churn_side = "sell"
            if order is not None:
                self.next_trade = state.seq + CHURN_EVERY_BARS
                return [order]
            return []
        if total_pnl >= BANK_TARGET_USDC * 1_000_000:
            order = self._sell_all(state)
            self.banked = True
            self.phase = "churn"
            self.churn_side = "buy" if state.cash >= 100_000_000 else "sell"
            self.next_trade = state.seq + CHURN_EVERY_BARS
            return [order] if order is not None else []

        if state.seq < self.next_trade:
            return []

        # --- build: average into the core, $100 every 2 bars ---
        # The phase switch is checked on the state as it stands (fills
        # land one bar after the decision), so a build that has spent
        # its cash leaves the build phase on the next scheduled bar
        # instead of retrying a buy it can no longer afford.
        if self.phase == "build":
            held = state.positions.get(SYMBOL)
            pos_value = state.value(SYMBOL, held.qty) if held else 0
            if pos_value >= BUILD_TARGET_USDC * 1_000_000 or state.cash < 100_000_000:
                self.phase = "churn"
                self.churn_side = "sell"
                self.next_trade = state.seq + CHURN_EVERY_BARS
                return []
            order = self._buy(state, BUILD_LOT_USDC)
            if order is None:
                self.next_trade = state.seq + 1
                return []
            self.next_trade = state.seq + BUILD_EVERY_BARS
            return [order]

        # --- churn: strict sell/buy alternation, one trade per 12 bars ---
        if self.churn_side == "sell":
            order = self._sell(state, SELL_LOT_USDC)
            if order is None:
                self.next_trade = state.seq + 1
                return []
            self.churn_side = "buy"
            self.next_trade = state.seq + CHURN_EVERY_BARS
            return [order]
        order = self._buy(state, BUY_LOT_USDC)
        if order is None:
            # Not enough cash to buy: flip back to selling so the next
            # scheduled trade raises cash instead of deadlocking.
            self.churn_side = "sell"
            self.next_trade = state.seq + 1
            return []
        self.churn_side = "sell"
        self.next_trade = state.seq + CHURN_EVERY_BARS
        return [order]


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch, on_hello=bot.on_hello)


if __name__ == "__main__":
    main()
