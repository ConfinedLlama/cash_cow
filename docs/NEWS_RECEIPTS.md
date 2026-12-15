# News page receipts for offline research

The closed paper pilot stamped a whole poll with its start time.
A page can arrive after the decision being studied, especially when the response spans multiple requests.
The [timing replay](../reports/research/2026-12-14-news-replay.md) showed that a simulated 60-second delay changed nine of 44 selections.
The old archive cannot establish the real receipt times.

## Recording a poll

`cash_cow.packet_research.news_receipts.capture_poll` accepts an injected page reader with arguments `(start, end, cursor)`.
It has no network client or scheduling of its own.
The adapter expects the general feed in ascending update order with the [Alpaca news API](https://docs.alpaca.markets/us/reference/news-3) convention for inclusive bounds.
Use up to 50 items per page and request no article content.
The time window spans the preceding 15 minutes and stays fixed for all three possible requests.
The collector records a separate request start, monotonic duration and UTC receipt after the reader returns and selected metadata has been copied.
It keeps identifiers, headlines, source links, source names, symbols, publication times and update times.
The page digest covers this retained metadata and continuation flag.
The cursor, full body and image fields are excluded.

A continuing third page marks the poll truncated.
Repeated or invalid cursors, malformed timestamps, invalid chronology, out-of-window updates and incoherent elapsed clocks raise an error.
Submicrosecond times that would lose precision are rejected.
A caller must preserve failed observations as gaps and must never substitute a successful retry for the failed attempt.
No live collector or retry policy is installed.

## Offline replay

Use `capture.save_capture` with a dedicated private directory such as `.local/research/news_page_receipts/` to retain the returned record by content hash.
Keep the directory separate from price receipts and the original news archive.
All metadata is private untrusted input.

```python
from cash_cow.packet_research.news_receipts import revisions_at
from cash_cow.packet_research.news_selection import select

view = revisions_at(saved_paths, decision_cutoff)
ordered = select(view.revisions, decision_cutoff)
```

The reader validates the entire supplied poll archive, including page order, before reporting evidence through a timezone-aware cutoff.
A corrupt file invalidates the audit even when it covers later pages.
An item becomes visible at its own page receipt, inclusive.
Repeated copies retain their earliest receipt across supplied files.
Revisions remain distinct, and [the selector](NEWS_SELECTION_V1.md) applies its own publication window and tie rule.
`pages_received` counts visible responses, including empty ones.
`polls_awaiting_pages` counts polls whose most recent visible response still advertised another page, including truncated polls.
If no pages were visible, the feed’s contents remain unknown.
A zero count of waiting polls cannot establish that every poll was attempted.

The checks do not authenticate a vendor, prove clock synchronization or detect missing files outside the supplied inventory.
A prospective protocol must independently fix the inventory and coverage requirements.
Only synthetic injected readers were tested.
No legacy timestamps were converted, no model ran and the paper service does not import this module.
