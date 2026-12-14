# Checking saved news against the paper AI packets

Run `.venv/bin/python -m cash_cow.paper.packet_news_audit --directory data/telemetry/paper_ai_v1` on a stable local copy.
This read-only check joins the headlines presented to the advisor with their saved revisions.
Use the decision audit separately for response validity, slot identities, subscription attempts and journal reconciliation.

Both offline news audits reject duplicate JSON keys at any level, including conflicting observation times.
A digest calculated after a parser silently discarded one timestamp cannot establish which one was intended.
The readers reject direct symlinks, files above one million bytes, nonstandard numeric constants and article identifiers other than integers or nonblank strings.
These checks leave the original collector, selector and saved packets unchanged.

The checker verifies the metadata digest and file name, then reconstructs each packet's four-hour publication window.
It excludes revisions observed after the packet cutoff before choosing the most recently observed revision per article.
It compares the exact projected content, including the frozen truncation lengths, and checks that the selected items occupy the eight newest eligible observation ranks or all ranks if fewer exist.
A later correction cannot retroactively replace what the advisor saw.
Equal observation times can admit several valid orderings.
An ambiguous revision count flags multiple latest records of the same article with the same observation time.

A boundary tie occurs when the eighth and ninth eligible articles have the same observation time.
If five slots remain for seven articles tied at that boundary, two other articles could enter the packet.
For a tied group of size T sharing S slots, up to `min(S, T - S)` selected article IDs could be replaced.
The sum across packets is an upper bound computed separately at each cutoff.
A single directory traversal may be unable to attain every packet's bound simultaneously.
A fully replaceable packet has at least sixteen articles tied for all eight places.
These are measures of selection ambiguity.
They cannot tell us whether different news would have caused a different proposal.

The frozen collector assigns one poll-start time to every article saved in that poll, including subsequent pages.
These timestamps cannot certify exact network receipt or distinguish order inside a poll.
Collector coverage gaps remain explicit even when every saved item matches.
Input membership and byte hashes are rechecked at the end, subject to the limitations of sequential reads.
Exit 2 requires review of the original evidence.
The output excludes headlines, symbols, source URLs, identifiers and model text.
