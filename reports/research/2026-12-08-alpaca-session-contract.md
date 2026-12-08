# December 8: Alpaca session contract after overnight expansion

## Read-only observation

The December 7 review left the broker's actual clock/calendar behavior unverified.
Today, authenticated GET requests to the fixed paper endpoint observed a clock timestamp of December 8, 03:01:00 New York time, `is_open=false`, next open 09:30 and next close 16:00.
The separately retrieved December 8 calendar row also returned open 09:30 and close 16:00.
The request interval was `2026-12-08T08:00:59.960891+00:00` to `2026-12-08T08:01:00.839550+00:00`, or approximately 16:01 Singapore.
These are point-in-time observations, not a guarantee of future API behavior or proof of overnight entitlement.
No order, cancellation, account-setting change, execution tick or market-price request was made for this check.

The private, sanitized observation is retained at `.local/daily/2026-12-08-evidence/clock-calendar.json`, SHA-256 `6f01fa5f95942c834bbcc9d5c0a7f70cbb35b238dd16c19332f2a770c6ace8eb`.
It is separate from the original trial's retained calendar and does not extend that evaluation window.
Raw account data and credentials are excluded from this note.

## Provider documentation checked today

The primary sources below were observed during this run by December 8, 08:04:58 UTC (16:04:58 Singapore).
This is today's research observation cutoff, not their original publication time or a retroactive input to v1.

The current [Trading API clock reference](https://docs.alpaca.markets/us/reference/legacyclock) documents the paper `/v2/clock` endpoint and its market timestamp/open/close response.
The [calendar reference](https://docs.alpaca.markets/us/reference/legacycalendar) documents `/v2/calendar`, including date-specific opening/closing times and early closures.
Neither retrieved description alone establishes every extended-session edge case.
Old unversioned `getclock-1` and `getcalendar-1` documentation URLs failed to load during this review; the current references above were found and checked instead.

Alpaca's [December 6 NMS overnight FAQ](https://docs.alpaca.markets/us/docs/nms-exchanges-235-overnight-dec-6-2026-faq) says existing extended-hours order instructions remain applicable, with no expected developer-facing parameter or time-in-force change.
It distinguishes the 20:00-21:00 Eastern NMS maintenance pause from ATS availability and places overnight NMS coverage at 21:00-04:00.
It also says overnight SIP excludes ATS data and no combined NMS/ATS feed was available for the launch.
Its planned combined historical bars have no stated delivery date.
These are provider statements, not evidence that our paper account accessed those venues or feeds.

The separate [24/5 Trading API guide](https://docs.alpaca.markets/us/docs/245-trading-for-trading-api) retains the 09:30-16:00 regular session and describes overnight feed differences, including indicative latest quotes and delayed trades on the free plan.
That guide describes default account enablement, while the launch FAQ says overnight access must be enabled.
Generic documentation does not establish this account's actual setting, symbol eligibility, data subscription or simulated fill behavior; those were not queried or changed today.

## Engineering conclusion and verification

The observed clock/calendar pair is consistent with regular-session gating at this one overnight timestamp.
The frozen runner still reconciles before its closed-clock return, checks an open clock against the returned calendar interval, and sets order `extended_hours` to false.
The six existing synthetic clock/calendar-disagreement cases pass for 00:00, 04:00, 09:29, 16:00, 21:00 and 23:59 New York time.
They verify no session initialization or market-data/order action under those fixtures, not real broker execution or unchanged calendar semantics at all times.

No demonstrated runtime defect or justified strategy change follows from today's evidence, so production source, prompt, configuration and persistent STOP remain unchanged.
Any future overnight candidate must separately declare its session/trade-date rules, venue/feed coverage, costs, benchmark and missing-data treatment before testing.
An indicative or delayed feed must not be silently treated as an executable consolidated quote.
This observation does not repair historical closing-price discrepancies or validate an overnight strategy.
