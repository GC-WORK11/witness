# Gate 002 rights and rules preflight

Status: primary-source preflight only, not legal advice and not eligibility advice. Checked 2026-12-12 before the event opening. No registration, submission, organizer contact, account change, or Discord join was performed.

## Hackathon event and build timing

Primary public page: https://luma.com/hlswhrnt

Observed public facts:

- Title: “Prove It : the HydraDB Hackathon”.
- Public schedule display: Saturday, December 12, 10:30 PM through December 14, 10:30 PM EST, hosted on Discord. This corresponds to 2026-12-13 09:00 IST through 2026-12-15 09:00 IST when EST is UTC-5.
- About text: “build on SelfGraph, pick an industry, beat vector RAG on a public benchmark.”
- Public page shows registration and a host-contact affordance but does not expose detailed submission rules, judging rubric, pre-event rules, team rules, license requirements, deployment requirements, or submission channel.
- A public mirror of the organizer-controlled HydraDB social account says rules, prizes and team-ups are in Discord. Discord content was not accessed because no authorized attendee credential or public read-only channel content is available to this preflight.

Boundary: the detailed rules remain unverified until the opening/Discord instructions can be inspected without unauthorized contact. Pre-event coordination, design, dependency/capacity checks, source verification, and fixture exploration must be disclosed separately and must not be represented as competition implementation.

## QUEST corpus and Wikipedia-derived text

Primary sources:

- QUEST README: https://github.com/google-research/language/blob/master/language/quest/README.md
- QUEST paper: https://arxiv.org/abs/2305.11694
- Wikimedia Terms of Use: https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use
- Wikipedia reuse guidance: https://en.wikipedia.org/wiki/Wikipedia:Reusing_Wikipedia_content

Observed facts:

- QUEST README says the dataset contains 6,307 training, 323 development, and 1,727 testing examples.
- Its license section says: “All code *and* models are released under the Apache 2.0 license.” It does not explicitly say the question annotations or document corpus are Apache 2.0.
- The paper says QUEST queries map to sets of entities corresponding to Wikipedia documents and were constructed semi-automatically using Wikipedia category names.
- Wikimedia Terms say text contributions are licensed under CC BY-SA 4.0 and GFDL, with commercial use allowed when license terms are met.
- Wikipedia reuse guidance says text can be reused under CC BY-SA if attribution, share-alike, change indication, and license-notice requirements are met. It gives an example notice linking the Wikipedia article and CC BY-SA 4.0. Media files have separate licenses and must be checked individually.

Product boundary inferred conservatively:

1. Benchmark/research use can proceed with exact input hashes and attribution, but the public app must not treat the corpus as unencumbered.
2. Recut may display only attributed text excerpts, with a stable Wikipedia article link or equivalent author attribution, a CC BY-SA notice, and modification notice where applicable. No images/media should be reused without per-media license review.
3. Any modified or rearranged text presentation needs careful share-alike/change-notice review. Facts, titles, and relationships should be distinguished from verbatim passages.
4. Because the QUEST README does not explicitly license the annotations/data under Apache 2.0, do not claim unrestricted dataset rights. Record this as unresolved legal/product review.

## ClinicalTrials.gov and TREC CT-derived display

Primary source: https://clinicaltrials.gov/about-site/terms-conditions

Observed terms:

- Data are available to all requesters at no charge.
- In any publication or distribution, the user should attribute ClinicalTrials.gov, update the data such that they are current at all times, clearly display the date the data were processed by ClinicalTrials.gov, and state modifications with a complete description.
- The user shall not assert proprietary rights or represent the database as other than a United States Government database.
- Email addresses extracted from the database must not be used for marketing or promotional purposes.
- Data carry an international copyright outside the United States and some data may be subject to third-party copyright.

Product boundary:

1. First Call must show source attribution, registry processing/update dates, and modification/processing descriptions.
2. A static TREC 2022 benchmark record cannot be presented as current trial guidance. It may be labeled as historical benchmark replay with date and a live-registry link. Any live family-facing flow must either refresh current registry data or suspend contact prioritization and label the data historical/unverified.
3. No extracted registry email address may be used for marketing or automated contact. The copyable question must remain user-initiated.
4. International copyright/third-party rights mean public redistribution of large verbatim registry text requires more review; short attributed evidence display and live API references are safer than bulk redistribution.

## HydraDB and SelfGraph licenses

Primary local repository evidence from pinned dependency checkouts:

- HydraDB HEAD `0deffbc91d262b34048e55af75ed08c80fab4449`: Elastic License v2 text present.
- SelfGraph HEAD `935488f9bc9a1b4a50607c0c171e27c86206b22a`: Apache License 2.0 text present.

Boundary: local/hackathon use is consistent with the inspected licenses at this preflight level. Do not offer HydraDB itself as a hosted/managed service or make licensing claims beyond the license texts without legal review.

## Open items before public release

1. Detailed hackathon submission and pre-event eligibility rules, currently blocked on access to the organizer Discord instructions or another primary organizer publication.
2. QUEST annotation/data license clarification.
3. Wikipedia attribution implementation and share-alike review for exact UI excerpts.
4. ClinicalTrials.gov freshness architecture and bulk-verbatim redistribution boundary.
5. Separate trademark/rights review for product names, posters, images, streamer metadata, and any non-text media.
