# Signing bonus cap ledger

The ledger reads local JSON evidence and emits dated signing bonus charges.
Amounts are integer USD. A trade leaves the original bonus with the paying
club. The current model handles one assignment per bonus and applies the
ordinary pre-June 1 or post-June 1 trade rule. It does not calculate total
team salary or cap room.

Evidence uses this shape:

```json
{
  "bonuses": [{
    "bonus_id": "bonus-1",
    "player_id": "gsis:00-0031234",
    "paying_club": "CHI",
    "allocations": {"2024": 4000000, "2025": 4000000, "2026": 4000000},
    "trade_event_id": "trade-1"
  }],
  "trades": [{
    "event_id": "trade-1",
    "player_id": "gsis:00-0031234",
    "effective_at_utc": "2026-03-11T12:00:00-04:00"
  }]
}
```

A bonus without `trade_event_id` remains on its original schedule. A trade
later than the cutoff is listed as excluded and does not change charges.
Repeated IDs, missing amounts, invalid timestamps and mismatched players fail.
The output lists historical, current and accelerated rows by bonus and club.

```console
uv run nflmanager data cap-ledger --evidence data/evidence/cap-trade.json --cutoff 2026-12-31T23:59:59Z
```

This is a signing bonus component ledger. Cash flows, salary guarantees,
roster bonuses, restructures beyond a separately listed bonus, club adjustments
and the full team cap total are outside this first slice. See the [research
case](../research/trade-cap.md) for the DJ Moore example and evidence limits.
