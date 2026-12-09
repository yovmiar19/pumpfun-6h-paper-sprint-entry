# Pump.fun 6H Paper Sprint — Filtered New-Mint Sniper

[![make.fun bounty](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e/yovmiar19/pumpfun-6h-paper-sprint-entry/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e/yovmiar19/pumpfun-6h-paper-sprint-entry/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e)

Entry for the [Pump.fun 6H Paper Sprint](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-free-entry-e67b209e)
on make.fun: a deterministic paper-trading bot (Python 3.13, stdlib only) that
trades 10 SOL of paper money on a 6-hour pump.fun bonding-curve replay.

## Strategy

Filtered new-mint sniper. Every coin is watched from its `CreateEvent`; the bot
buys only launches whose opening tape shows real crowd demand, inside the first
180 seconds of the coin's life:

- at least **9 distinct non-creator buyers**
- buy trades outnumbering sells **3:1**
- at least **0.75 SOL** of cumulative quote volume
- price no more than **3x** the curve's start price

One flat entry of **0.04 SOL** per coin (clamped to the 1%-of-real-reserve size
cap, and only when the cap allows at least 0.01 SOL), at most 5 open positions,
never averaging down.

Exits ladder out: sell **40% at +50%**, **40% of the original size at +100%**,
the runner trailing **25% below its high-water value**; hard stop **-20%**;
flat when the position makes no new high for **90 seconds**. A circuit breaker
halves entry size at 25% drawdown, blocks new entries at 35% drawdown, and stops
new entries below 5.0 SOL of equity.

## Determinism

Integer lamports only; every clock is a slot number (no wall clock, no
unseeded randomness, no I/O besides the NDJSON protocol). Candidate rankings
are sorted with the mint as tie-break, so two runs produce byte-identical
action logs.

## Files

- `main.py` — the bot (entrypoint, `agent-fun/replay/v2`)
- `vendor/makefun_bot.py` — the kit's Python SDK, vendored byte-identical
