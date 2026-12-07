# Overnight expansion: preserve the regular-session contract

## New source evidence

The primary pages below were first reviewed in this run between December 7 07:56:53 and 07:59:34 UTC (15:56:53 to 15:59:34 Singapore).
This is an observation interval, not a claim of continuous monitoring or an exact first publication timestamp.
[Nasdaq's newsroom announcement](https://www.nasdaq.com/newsroom/nasdaq-explains-what-is-23-5-trading), dated December 6 at 21:00 Eastern, says the exchange expanded to 23-hour weekday trading at that time.
That launch corresponds to December 7 at 10:00 Singapore.
It describes a Sunday 21:00 to Friday 20:00 Eastern schedule with a daily 20:00-21:00 maintenance break and preserved core-session opening/closing crosses.
This is exchange-reported launch evidence, not an independently observed fill or proof of this broker account's access.

[Nasdaq's November 20 market-structure explanation](https://www.nasdaq.com/economic-institute/the-print/all-about-how-23-5-trading-will-work) distinguishes the regular 09:30-16:00 Eastern session from expanded hours.
It says official open/close and regular-session benchmark calculations remain centered on that regular window.
The changed trading regime does not justify replacing an official closing benchmark with the final print of the extended session.
It also cannot resolve the separate historical 2016-2024 price discrepancies or validate a retrospective strategy.

## Existing implementation and new regression checks

The shared runner first checks broker clock freshness and reconciliation, then compares the reported open clock with the returned regular-session calendar interval.
A disagreement emits a persisted needs-attention event before bars, quotes, strategy decisions or session initialization.
Order payloads explicitly set `extended_hours` to false.
These observations come from the local source; the live broker's clock/calendar semantics under the new exchange regime were not established by the exchange announcements.

Six new synthetic runner tests exercise 00:00, 04:00, 09:29, 16:00, 21:00 and 23:59 New York time with a deliberately true clock-open flag and an unchanged 09:30-16:00 calendar.
They require a durable attention event, no orders/cancellations, no new session and no market-data request.
The fixtures do not connect to a broker, load production credentials or change the stopped deployment.
They test the existing flat-account disagreement behavior; they are not proof of overnight execution quality or complete protection against every upstream schema change.
In particular, a changed calendar interval would need its own contract review rather than being assumed covered by these tests.

## Consequences for any later candidate

Before registering expanded-hours research, verify broker entitlement, actual clock/calendar meanings, feed coverage, permitted order types and holiday/maintenance behavior from that provider.
Keep wall-clock date, exchange trading date and accounting session distinct around midnight and corporate-action processing.
Declare new session boundaries, costs, benchmarks and missing-data treatment prospectively; do not silently reuse the closed v1 denominator or infer a daily-close repair from the last overnight print.
This note does not register or activate an overnight strategy and does not change risk, hours, model, prompt, configuration or STOP ownership.
The current paper service remains stopped and the original November 4-December 2 evaluation stays closed.
