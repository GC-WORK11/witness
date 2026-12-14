# Primary-source rights and display boundaries (2026-12-13)

## What the system stores and displays from each source class

### Wikimedia-derived catalog text (QUEST documents)
- License: Wikipedia text is CC BY-SA 4.0 / GFDL. QUEST documents derive from Wikipedia.
- What we store: document text already redistributed by the QUEST benchmark itself (we do not
  redistribute it in the repo — pinned by upstream SHA256, fetched by the reproducer).
- What the demo displays: short attributed quotes with exact spans as proof excerpts, linking the
  source document. Attribution requirement satisfied via source identification in the proof panel.
- Boundary: we never present Wikipedia text as our own; the catalog is labeled as derived from
  public benchmark data.

### First-party studio pages (20thcenturystudios.com, miramax.com)
- What we store: minimal excerpts only — short factual credit phrases (21-60 chars, e.g.
  "co-starring Brad Pitt"), never descriptive prose beyond the credit sentence, with URL, fetch
  date, HTML SHA256, and exact character spans.
- Facts vs expression: film credits (who directed/starred) are facts and not copyrightable subject
  matter; we nevertheless store only the minimal span needed as evidence, not marketing copy.
- What the demo displays: the same short quote as proof, attributed with source name and URL.
- robots/terms: pages are public marketing pages; fetching single pages once for verification is
  ordinary reference use, not bulk crawling. We do not re-fetch in the demo path (content-addressed
  snapshot in the graph).

### ClinicalTrials.gov (First Call)
- Public domain-ish US government registry data, explicitly offered as a public API with no
  copyright restriction on the data. We fetch live on first touch, attribute the registry, and link
  the canonical study URL. Displayed quotes are eligibility criteria text with exact spans.

## Display boundaries enforced in product
1. Proof panels show quotes with visible source attribution (source id, version, URL where public).
2. No full-text reproduction of any source in the UI — excerpts only, exactly the evidence spans.
3. Fixtures/test data never ship in the deployed bundle.
4. The landing page describes Witness as the product; Recut/First Call are labeled reference apps
   on public benchmark/registry data.

## Residual risks (honest)
- CC BY-SA share-alike interpretation for derived graph structures is a gray area; mitigated by
  not redistributing corpus text in the repo and treating the demo graph as benchmark-derived
  research use. For commercial licensing a customer brings their own corpus — which is exactly the
  SDK's design center.
