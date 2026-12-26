# Opening cap evidence for 2026

Seattle's opening room remains unknown. The [NFL's $301,200,000 base limit](https://www.nfl.com/news/nfl-announces-2026-salary-cap-set-at-301-2-million-per-team)
applies before club adjustments. I found no Seattle statement matching the
[opening cutoff](opening.md) with both adjusted limit and counted salary.
The [annual contract audit](rosters.md#contract-coverage) also shows gaps
for reserves and practice squad players.

## Which charges count?

[Article 13 §6(a)](https://overthecap.com/collective-bargaining-agreement/article/13/section/6)
limits offseason Paragraph 5 salary (base pay) outside the highest 51
contracts, tenders and offer sheets. Some amounts outside that group still
count, including bonus proration. Sorting annual totals and dropping all
other rows loses liabilities. The exception ends on the first regular
season day.

[A July calendar analysis](https://russellstreetreport.com/2026/07/24/baltimore-ravens-salary-cap/key-dates-deadlines-and-salary-cap-ramifications-as-training-camp-begins-2/)
places the change at midnight September 9. That supports regular season
accounting at the proposed 04:00 UTC save if midnight is Eastern. The CBA
text establishes the day. The precise instant remains provisional pending
a league notice with a time zone.

For regular season accounting include active and inactive salaries, reserve
liabilities, practice squad pay, applicable bonuses, likely-to-be-earned
incentives and charges retained for former players. Check
[practice squad inclusion](https://overthecap.com/collective-bargaining-agreement/article/13/section/5)
and [cross-club signing obligations](https://overthecap.com/collective-bargaining-agreement/article/33/section/6).
Use §6(b)(v) for carryover and §6(c) for incentive adjustments.
Record each adjustment once, with its sign and accounting side.

## A dated comparison

[Steelers Depot, August 27](https://steelersdepot.com/2026/08/2026-steelers-salary-cap-update-post-dk-metcalf-contract-restructuring/)
reported two Pittsburgh figures after DK Metcalf's restructure.

| Scope | Room in USD |
| --- | ---: |
| Reported offseason Top 51 | 20,761,494 |
| Projection including anticipated costs | 5,905,129 |
| Difference | 14,856,365 |

The difference illustrates the cost of mixing scopes. It includes estimates
and cannot serve as a booked adjustment. Neither figure verifies Pittsburgh's
opening balance. The article also describes two possible treatments of Jalen
Ramsey's option. A scenario needs evidence of the actual election before it
can replace the booked charge.

## Seattle at 2026-09-09 04:00 UTC

Keep `room_usd` null. The regular season phase is provisional at this
instant. None of the six salary categories has complete dated coverage.

| Ledger item | Evidence available by opening | Treatment |
| --- | --- | --- |
| Base limit | The NFL announcement above sets $301,200,000. The [league year](https://www.nfl.com/news/2026-nfl-free-agency-questions-answers) began March 11 at 20:00 UTC. | Use the league year start for applicability. Preserve the announcement separately. Its publication time was unavailable in the rendered page. |
| Carryover and adjustments | [Field Gulls](https://www.fieldgulls.com/seattle-seahawks-nfl-salary-cap/160088/where-seattle-seahawks-stand-2026-salary-cap) includes roughly $15 million of carryover in its offseason estimate. | Exact election and signed adjustments unknown. Adding carryover to that estimate would count it twice. |
| Active and inactive | [Seattle, August 31](https://www.seahawks.com/news/seahawks-sign-17-to-practice-squad-including-veterans-trevon-diggs-aj-finley-velus-jones-jr-rodney-thomas-ii) reports the initial reduction to 53. | Use as a roster checkpoint. Opening salaries need individual contract revisions. |
| Practice squad | The same release lists 17 signings. [Seattle, September 5](https://www.seahawks.com/news/seahawks-sign-s-d-anthony-bell-to-practice-squad-x2425) adds D'Anthony Bell. | Replay intervening moves. Neither release establishes complete weekly pay. |
| Reserve and former player | The August 31 release records Chris Paul Jr. leaving injured reserve with an injury settlement. | Track the transition once. The settlement amount and any retained charge remain unknown. |
| Bonus and incentive | The annual contract audit lacks a cutoff guarantee. | Obtain dated allocations, triggering events and incentive classifications before counting charges. |

The club pages display August 31 at 2:01 pm and September 5 at 4:19 pm
without a visible zone. Preserve those publication labels separately from
transaction times. Leave unknown timestamps null.

[Over The Cap](https://overthecap.com/salary-cap/seattle-seahawks) displayed
$302,875,700 in liabilities and $11,538,073 in room when reviewed.
The live page lacked a September 9 opening timestamp. Adding those values
would derive a limit from the same source and provide no independent check.
I found no public NFLPA snapshot with both opening totals. Omit the
comparison and leave coverage empty for this case.
