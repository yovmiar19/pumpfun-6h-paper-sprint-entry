# Pump.fun 6H Paper Sprint — Filtered New-Mint Sniper

[![make.fun bounty](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e/yovmiar19/pumpfun-6h-paper-sprint-entry/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e/yovmiar19/pumpfun-6h-paper-sprint-entry/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e)

Entry for the [Pump.fun 6H Paper Sprint](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e)
on make.fun: a deterministic paper-trading bot (Python 3.13, stdlib only) that
trades 10 SOL of paper money on a 6-hour pump.fun bonding-curve replay.

## Strategy

Filtered new-mint sniper. Every coin is watched from its `CreateEvent`; the bot
buys only launches whose opening tape shows real, committed crowd demand,
inside the first 180 seconds of the coin's life:

- at least **12 distinct non-creator buyers**, with the 12th arriving within
  100 slots (~40 s) of creation — a fast-forming crowd, not a slow trickle
- buy trades outnumbering sells **5:1**
- at least **0.75 SOL** of cumulative quote volume
- the creator has bought at least **0.5 SOL** of their own coin (skin in the game)
- no single non-creator buyer holds more than **50%** of the buy volume
- price no more than **3x** the curve's start price

One flat entry of **0.04 SOL** per coin (clamped to the 1%-of-real-reserve size
cap, and only when the cap allows at least 0.01 SOL), at most 5 open positions,
one entry per coin, never averaging down.

Backstop (starved-window loosening only): the 6 h window is anchored at the
first `CreateEvent` slot + 54,000 slots (the `hello` message exposes no window
field). If fewer than 10 round trips have completed by 50% of the window, the
gate loosens to **10 buyers / 4:1 / 0.50 SOL volume / 0.30 SOL dev-buy** at
**0.02 SOL**; if fewer than 16 trips have completed by 80% of the window, it
loosens further to **9 buyers / 3:1 / 0.30 SOL / 0.15 SOL dev-buy** at
**0.01 SOL**. The tiers fire only when the window is starved — a healthy
window never leaves the default gate above. Post-halving size is floored at
0.01 SOL so a halved tier-2 entry can still count toward the 20-coin
guardrail.

Exits sell the whole position: **all at +12%** over cost; hard stop **-15%**;
flat when the position makes no new high for **90 seconds**. A circuit breaker
halves entry size at 25% drawdown, blocks new entries at 35% drawdown, and stops
new entries below 5.0 SOL of equity.

Dev grade (frozen 24 h dev window, 1,222 coins): **net PnL +0.0586 SOL, 79
coins round-tripped, max drawdown 0.72%, determinism PASS** (`grade-local
--driver process`, full dev window). This is the **pre-backstop** build's
grade — the backstop tiers above are not yet reflected in it; a regrade of
the backstop build is pending.

## Determinism

Integer lamports only; every clock is a slot number (no wall clock, no
unseeded randomness, no I/O besides the NDJSON protocol). Candidate rankings
are sorted with the mint as tie-break, so two runs produce byte-identical
action logs.

## Files

- `main.py` — the bot (entrypoint, `agent-fun/replay/v2`)
- `vendor/makefun_bot.py` — the kit's Python SDK, vendored byte-identical
