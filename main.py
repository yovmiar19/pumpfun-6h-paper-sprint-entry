"""Filtered new-mint sniper for the Pump.fun 6H Paper Sprint (agent-fun/replay/v2).

Direction A: watch every coin from its CreateEvent and buy only launches whose
opening tape shows real, committed crowd demand, inside the first 180 seconds
(450 slots) of the coin's life:

- at least 12 distinct non-creator buyers, and the 12th arrives within 100
  slots (~40 s) of creation -- a fast-forming crowd, not a slow trickle;
- buy trades outnumbering sells 5:1;
- at least 0.75 SOL of cumulative quote volume;
- the creator has bought at least 0.5 SOL of their own coin (skin in the game);
- no single non-creator buyer holds more than 50% of the buy volume
  (no one-wallet bundle in disguise);
- price no more than 3x the curve's start price.

One flat entry of 0.04 SOL per coin (clamped to the 1%-of-real-reserve size cap,
and only when the cap allows at least 0.01 SOL), at most 5 open positions,
never averaged down. Exits sell the whole position at +12% over cost, cut it
at -15%, or flatten it when it makes no new high for 90 seconds. A circuit
breaker halves entry size at 25% drawdown, blocks new entries at 35% drawdown,
and stops new entries below 5.0 SOL of equity.

Backstop (starved-window loosening only): the 6 h window is anchored at the
first CreateEvent slot + 54,000 slots (the hello message exposes no window
field). If fewer than 10 round trips have completed by 50% of the window, the
gate loosens to 10 buyers / 4:1 / 0.50 SOL volume / 0.30 SOL dev-buy at
0.02 SOL; if fewer than 16 trips have completed by 80% of the window, it
loosens further to 9 buyers / 3:1 / 0.30 SOL / 0.15 SOL dev-buy at 0.01 SOL.
The tiers fire only when starved -- a healthy window never leaves the
default gate above. Post-halving size is floored at 0.01 SOL so a halved
tier-2 entry can still count toward the 20-coin guardrail.

Why these numbers: the opening tape was swept on the frozen 24 h dev window
(1,222 coins). The loose Opus gate-1 settings (9 buyers, 3:1, +50%/+100%
ladder) lose ~1 SOL: only ~30% of gated coins ever reach +50% and the median
coin is -17% after 90 s, so the ladder mostly bleeds to the -20% stop. The
creator-stake and fast-crowd filters are what separate the winners -- every
threshold was checked in both halves of the dev window (12 h each) and stays
positive in both, and neighbouring settings stay positive too. Selling all at
+12% beats the ladder here because the ladder's runner occupies one of the 5
position slots for minutes and halves the number of coins the bot can trade.

Determinism: integer lamports only, every clock is a slot number, no wall clock,
no randomness, no I/O besides the NDJSON protocol. Every candidate ranking is
sorted with the mint as tie-break, so two runs produce byte-identical replies.

Fees modelled when sizing: protocol 95 bps + creator 30 bps on each fill, plus
the base + priority tx fee on every order. A buy only goes out when the 1% of
real-reserve size cap lets it reach at least 0.01 SOL, so every round trip can
count toward the 20-coin guardrail.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402  (after the sys.path line: -P leaves the script dir off sys.path)

LAMPORTS_PER_SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry parameters -------------------------------------------------------
STAKE_LAMPORTS = 40_000_000          # 0.04 SOL flat per coin
MIN_BUY_LAMPORTS = 10_000_000        # 0.01 SOL: smallest buy worth the fees / guardrail
MIN_BUYERS = 12                      # distinct non-creator buyers in the opening tape
MAX_CROWD_SLOTS = 100                # ... and the 12th arrives within ~40 s of create
MIN_BUY_SELL_NUM = 5                 # buy trades >= 5x sell trades
MIN_VOLUME_LAMPORTS = 750_000_000    # 0.75 SOL cumulative quote volume
MIN_DEV_BUY_LAMPORTS = 500_000_000   # 0.5 SOL: creator's own buys in the tape
MAX_TOP_SHARE_BPS = 5_000            # biggest non-creator buyer <= 50% of buy volume
MAX_RUNUP_NUM = 3                    # price <= 3x the create price
MAX_AGE_SLOTS = 450                  # 180 s entry window at ~400 ms/slot
MAX_SLIPPAGE_BPS = 10_000            # wide open: 2-slot latency must never reject

# --- backstop tiers (starved-window loosening only) ---------------------------
# The hello message exposes no window field, so the 6 h window is anchored at
# the first CreateEvent slot: WINDOW_SLOTS = 54,000 (6 h at 2.5 slots/s).
WINDOW_SLOTS = 54_000
# Tier 1 (>= 50% of window, trips < 10): 10 buyers / 4:1 / 0.50 SOL / 0.30 dev-buy
TIER1_MIN_BUYERS = 10
TIER1_MIN_BUY_SELL_NUM = 4
TIER1_MIN_VOLUME_LAMPORTS = 500_000_000    # 0.50 SOL cumulative quote volume
TIER1_MIN_DEV_BUY_LAMPORTS = 300_000_000   # 0.30 SOL creator's own buys
TIER1_STAKE_LAMPORTS = 20_000_000          # 0.02 SOL
# Tier 2 (>= 80% of window, trips < 16): 9 buyers / 3:1 / 0.30 SOL / 0.15 dev-buy
TIER2_MIN_BUYERS = 9
TIER2_MIN_BUY_SELL_NUM = 3
TIER2_MIN_VOLUME_LAMPORTS = 300_000_000    # 0.30 SOL cumulative quote volume
TIER2_MIN_DEV_BUY_LAMPORTS = 150_000_000   # 0.15 SOL creator's own buys
TIER2_STAKE_LAMPORTS = 10_000_000          # 0.01 SOL

# --- exit parameters ---------------------------------------------------------
TP_BPS = 1_200                       # +12% over cost: sell the whole position
STOP_BPS = -1_500                    # hard stop: -15% from entry cost
STALE_SLOTS = 225                    # 90 s with no new high -> flat

# --- circuit breaker ----------------------------------------------------------
HALVE_DD_BPS = 2_500                 # drawdown 25% -> halve entry size
BLOCK_DD_BPS = 3_500                 # drawdown 35% -> no new entries
FLOOR_LAMPORTS = 5_000_000_000       # 5.0 SOL equity floor -> no new entries

# Slots per second on Solana, used only to express the windows above in slots.
# All clocks in this file are slot numbers; no wall clock is ever read.


class Candidate:
    """Opening tape of one coin, from its CreateEvent until it is decided."""

    __slots__ = (
        "created_slot", "creator", "vq0", "vt0",
        "buyers", "nbuy", "nsell", "volume", "buy_volume",
        "dev_buy_vol", "buy_vol_by_user", "slot_buyers9", "slot_buyers10",
        "slot_buyers12",
    )

    def __init__(self, created_slot, creator, vq0, vt0):
        self.created_slot = created_slot
        self.creator = creator
        self.vq0 = vq0                # virtual quote reserves at create
        self.vt0 = vt0                # virtual token reserves at create
        self.buyers = set()           # distinct non-creator buyers
        self.nbuy = 0
        self.nsell = 0
        self.volume = 0               # cumulative quote volume (lamports)
        self.buy_volume = 0           # cumulative buy volume (lamports)
        self.dev_buy_vol = 0          # creator's own buy volume (lamports)
        self.buy_vol_by_user = {}     # non-creator user -> buy volume
        self.slot_buyers9 = None      # slot the 9th distinct buyer arrived
        self.slot_buyers10 = None     # slot the 10th distinct buyer arrived
        self.slot_buyers12 = None     # slot the 12th distinct buyer arrived


class Position:
    """Exit bookkeeping for one held coin; token/cost truth comes from state."""

    __slots__ = ("high_value", "last_high_slot")

    def __init__(self, value, slot):
        self.high_value = value
        self.last_high_slot = slot


candidates = {}   # mint -> Candidate, insertion order (never iterated unsorted)
positions = {}    # mint -> Position
peak_equity = 10_000_000_000  # capital; only ever ratchets up
window_start_slot = None  # slot of the first CreateEvent seen (window anchor)
positions_opened = 0      # buy orders appended so far (incl. rejected ones)


def _value_of(state, mint, tokens):
    """Current lamport value of `tokens` on `mint` at the latest reserves."""
    curve = state.curves.get(mint)
    if curve is None or curve.complete:
        return None
    vt = curve.virtual_token_reserves
    if vt <= 0:
        return None
    return tokens * curve.virtual_quote_reserves // vt


def _pending_sell_tokens(state, mint):
    """Tokens already committed to sell orders still in flight on this mint."""
    total = 0
    for p in state.pending.values():
        o = p.order
        if o["side"] == "sell" and o["mint"] == mint:
            total += int(o["token_amount"])
    return total


def _has_pending_buy(state, mint):
    for p in state.pending.values():
        o = p.order
        if o["side"] == "buy" and o["mint"] == mint:
            return True
    return False


def _gate_passes(cand, curve, min_buyers, min_buy_sell_num, min_volume,
                 min_dev_buy):
    """Entry gate: fast crowd + creator stake + no bundle + volume + run-up.

    The crowd threshold follows the tier's N: the slot of the Nth distinct
    buyer within MAX_CROWD_SLOTS of creation.
    """
    if len(cand.buyers) < min_buyers:
        return False
    if min_buyers == 9:
        slot_buyers_n = cand.slot_buyers9
    elif min_buyers == 10:
        slot_buyers_n = cand.slot_buyers10
    else:  # min_buyers == 12 (default tier)
        slot_buyers_n = cand.slot_buyers12
    if slot_buyers_n is None:
        return False
    if slot_buyers_n - cand.created_slot > MAX_CROWD_SLOTS:
        return False
    if cand.nsell > 0 and cand.nbuy < min_buy_sell_num * cand.nsell:
        return False
    if cand.volume < min_volume:
        return False
    if cand.dev_buy_vol < min_dev_buy:
        return False
    if cand.buy_vol_by_user:
        top = max(cand.buy_vol_by_user.values())
        if top * 10_000 > MAX_TOP_SHARE_BPS * cand.buy_volume:
            return False
    if curve is None or curve.complete:
        return False
    # price now <= 3x create price, cross-multiplied in integers:
    #   vq / vt <= 3 * vq0 / vt0   <=>   vq * vt0 <= 3 * vq0 * vt
    if curve.virtual_quote_reserves * cand.vt0 > MAX_RUNUP_NUM * cand.vq0 * curve.virtual_token_reserves:
        return False
    return True


def on_batch(state, batch):
    global peak_equity, window_start_slot, positions_opened
    slot = batch["slot"]
    caps = state.hello["caps"]
    tx_fee = state.tx_fee_lamports()
    orders = []

    # --- 1. fold this batch's events into the opening tapes ------------------
    for e in batch["events"]:
        kind = e["event"]
        mint = e["mint"]
        if kind == "CreateEvent":
            # Anchor the 6 h window at the first CreateEvent seen (minimum
            # slot across creates; the hello message exposes no window field).
            if window_start_slot is None or e["slot"] < window_start_slot:
                window_start_slot = e["slot"]
            if mint not in candidates and mint not in positions:
                vq0 = int(e["virtual_quote_reserves"])
                vt0 = int(e["virtual_token_reserves"])
                if vq0 > 0 and vt0 > 0:
                    candidates[mint] = Candidate(
                        e["slot"], e["creator"], vq0, vt0)
        elif kind == "TradeEvent":
            cand = candidates.get(mint)
            if cand is None:
                continue
            if e["slot"] - cand.created_slot > MAX_AGE_SLOTS:
                continue
            sol = int(e["sol_amount"])
            cand.volume += sol
            if e["is_buy"]:
                cand.nbuy += 1
                cand.buy_volume += sol
                if e["user"] == cand.creator:
                    cand.dev_buy_vol += sol
                else:
                    cand.buyers.add(e["user"])
                    cand.buy_vol_by_user[e["user"]] = (
                        cand.buy_vol_by_user.get(e["user"], 0) + sol)
                    # Count rises by at most 1 per event, so == is exact.
                    n_buyers = len(cand.buyers)
                    if n_buyers == 9 and cand.slot_buyers9 is None:
                        cand.slot_buyers9 = e["slot"]
                    if n_buyers == 10 and cand.slot_buyers10 is None:
                        cand.slot_buyers10 = e["slot"]
                    if n_buyers == 12 and cand.slot_buyers12 is None:
                        cand.slot_buyers12 = e["slot"]
            else:
                cand.nsell += 1
        else:  # CompleteEvent: the harness closes the position itself
            candidates.pop(mint, None)

    # --- 2. drop stale candidates (older than the entry window) --------------
    for mint in [m for m, c in candidates.items()
                if slot - c.created_slot > MAX_AGE_SLOTS]:
        del candidates[mint]

    # --- 3. value every open position; track peak equity for the breaker -----
    values = {}
    equity = state.cash
    for mint, holding in state.positions.items():
        value = _value_of(state, mint, holding.token_amount)
        if value is None:
            value = 0
        values[mint] = value
        equity += value
    if equity > peak_equity:
        peak_equity = equity
    drawdown_bps = 0
    if peak_equity > 0 and equity < peak_equity:
        drawdown_bps = (peak_equity - equity) * 10_000 // peak_equity

    # --- 4. exits first (risk-off before any new buy) ------------------------
    # Deterministic order: sort held mints so the reply is identical every run.
    for mint in sorted(state.positions):
        if len(orders) >= caps["max_orders_per_batch"]:
            break
        holding = state.positions[mint]
        tokens = holding.token_amount
        if tokens <= 0:
            positions.pop(mint, None)
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        # A sell is already in flight: wait for its fill before deciding more.
        if _pending_sell_tokens(state, mint) > 0:
            continue
        value = values[mint]
        cost = holding.cost_lamports
        if cost <= 0 or value <= 0:
            continue
        pos = positions.get(mint)
        if pos is None:
            pos = Position(value, slot)
            positions[mint] = pos
        if value > pos.high_value:
            pos.high_value = value
            pos.last_high_slot = slot
        pnl_bps = (value - cost) * 10_000 // cost

        sell = False
        if pnl_bps <= STOP_BPS:
            sell = True
        elif pnl_bps >= TP_BPS:
            sell = True
        elif slot - pos.last_high_slot >= STALE_SLOTS:
            sell = True
        if not sell:
            continue
        orders.append({
            "side": "sell",
            "mint": mint,
            "token_amount": tokens,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        })

    # Positions the harness closed (complete / flatten) leave no meta behind.
    for mint in [m for m in positions if m not in state.positions]:
        del positions[mint]

    # --- 5. entries -----------------------------------------------------------
    # Round trips completed so far (positions opened minus positions still
    # held or pending); computed once per batch, before any buy is appended.
    trips = positions_opened - state.committed_position_count()
    # Backstop tier selection: tier 2 first, then tier 1, else the default
    # gate. Tiers fire only when the window is starved of fills; with no
    # anchor yet (no CreateEvent seen) the default tier applies.
    if window_start_slot is None:
        elapsed = 0
    else:
        elapsed = slot - window_start_slot
    if (window_start_slot is not None
            and elapsed >= WINDOW_SLOTS * 4 // 5 and trips < 16):
        tier_buyers = TIER2_MIN_BUYERS
        tier_buy_sell_num = TIER2_MIN_BUY_SELL_NUM
        tier_volume = TIER2_MIN_VOLUME_LAMPORTS
        tier_dev_buy = TIER2_MIN_DEV_BUY_LAMPORTS
        size = TIER2_STAKE_LAMPORTS
    elif (window_start_slot is not None
            and elapsed >= WINDOW_SLOTS // 2 and trips < 10):
        tier_buyers = TIER1_MIN_BUYERS
        tier_buy_sell_num = TIER1_MIN_BUY_SELL_NUM
        tier_volume = TIER1_MIN_VOLUME_LAMPORTS
        tier_dev_buy = TIER1_MIN_DEV_BUY_LAMPORTS
        size = TIER1_STAKE_LAMPORTS
    else:
        tier_buyers = MIN_BUYERS
        tier_buy_sell_num = MIN_BUY_SELL_NUM
        tier_volume = MIN_VOLUME_LAMPORTS
        tier_dev_buy = MIN_DEV_BUY_LAMPORTS
        size = STAKE_LAMPORTS
    if drawdown_bps >= HALVE_DD_BPS:
        size //= 2
    # Floor the post-halving size so a halved tier-2 entry (0.005 SOL) still
    # reaches MIN_BUY_LAMPORTS and can count toward the 20-coin guardrail.
    # (Tier 1 halved is exactly 0.01 SOL, so the floor only binds tier 2.)
    if size < MIN_BUY_LAMPORTS:
        size = MIN_BUY_LAMPORTS
    allow_entries = (drawdown_bps < BLOCK_DD_BPS
                     and equity >= FLOOR_LAMPORTS)
    if allow_entries:
        # Orders already appended this batch (the step-4 sells) are not in
        # state.pending yet -- run() records them only after on_batch returns --
        # so free_cash_lamports() has not reserved their tx fees. Reserve them
        # here, or a buy could be sized against cash the sells' fees will take
        # and be rejected (the candidate is deleted on send, so no retry).
        free = state.free_cash_lamports() - len(orders) * tx_fee
        slots_open = caps["max_open_positions"] - state.committed_position_count()
        # Rank passing candidates by opening volume, mint as tie-break.
        ranked = []
        for mint, cand in candidates.items():
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            if not _gate_passes(cand, curve, tier_buyers, tier_buy_sell_num,
                               tier_volume, tier_dev_buy):
                continue
            ranked.append((-cand.volume, mint))
        ranked.sort()
        for _neg_vol, mint in ranked:
            if len(orders) >= caps["max_orders_per_batch"]:
                break
            if slots_open <= 0:
                break
            if _has_pending_buy(state, mint):
                continue
            cap = state.max_buy_lamports(mint)
            if cap < MIN_BUY_LAMPORTS:
                continue
            amount = size if size < cap else cap
            if free < amount + tx_fee:
                continue
            orders.append({
                "side": "buy",
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
            positions_opened += 1
            # One entry per coin: decided the moment the buy is sent.
            del candidates[mint]
            free -= amount + tx_fee
            slots_open -= 1

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
