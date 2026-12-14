# Witness SDK quickstart

Install:

```bash
# CRITICAL: never `pip install witness-sdk` — that PyPI name belongs to an unrelated
# third-party telemetry package. The distribution is witness-graph-sdk, installed
# from the local wheel or checkout only:
pip install ./witness-sdk  # local checkout (distribution: witness-graph-sdk)
```

Prerequisites: Linux x86_64, Python 3.10+, a running HydraDB (bolt endpoint + token). No vector index, no fixed catalog.

Installing from the release package wheel instead of the checkout: the wheel ships at the release package root. Verify before installing — print the pinned digest file and check in one step:

```
# from the extracted release package root:
grep -F '  ./witness_graph_sdk-0.1.0-py3-none-linux_x86_64.whl' SHA256SUMS | sha256sum -c - \
  && python -m pip install ./witness_graph_sdk-0.1.0-py3-none-linux_x86_64.whl
```

The pinned expected wheel digest is also recorded in `release-identity.json` (`wheel_sha256`). At public launch the same wheel will be fetchable from the release download URL recorded there; today the release package itself is the distribution vehicle.

## Minimal end-to-end loop

```python
import asyncio
from witness.client import WitnessClient
from witness.extraction import ExtractionResult, ExtractedEntity, ExtractedRelation
from witness.maintenance import empty_overlay, Overlay

class ToyExtractor:
    """Your domain adapter: deterministic typed extraction."""
    def extract(self, text, *, source_id):
        entities, relations = [], []
        cursor = 0
        for segment in text.split('.'):
            segment_start = cursor
            cursor += len(segment) + 1
            sent = segment.strip()
            if ' works at ' in sent:
                person, org = (x.strip() for x in sent.split(' works at '))
                start = segment_start + (len(segment) - len(segment.lstrip()))
                entities.append(ExtractedEntity('Person', person.lower(), person))
                entities.append(ExtractedEntity('Org', org.lower(), org))
                relations.append(ExtractedRelation(
                    person.lower(), 'Person', 'WORKS_AT', org.lower(), 'Org',
                    quote=sent, start_offset=start, end_offset=start + len(sent)))
        return ExtractionResult(tuple(entities), tuple(relations))

async def main():
    c = WitnessClient('bolt://HOST:PORT', TOKEN, 'my-namespace')   # empty namespace, your schema
    await c.ingest_text('Ada works at Initech. Ada works at Globex. Grace works at Initech.',
                        source_id='doc-1', extractor=ToyExtractor())

    from selfgraph.ids import entity_id
    grace, ada = entity_id('Person', 'grace'), entity_id('Person', 'ada')
    # typed query with an exclusion: orgs where grace works AND NOT orgs where ada works
    coll = {'collection_id': 'grace-not-ada', 'constraints': [
        {'clause_id': 'pos', 'seed_id': grace, 'predicate': 'WORKS_AT', 'operator': 'and', 'group': 'main'},
        {'clause_id': 'neg', 'seed_id': ada, 'predicate': 'WORKS_AT', 'operator': 'not', 'group': 'main'},
    ]}
    res = await c.execute(coll)          # answers with exact proof paths + quotes + offsets

    # retract one assertion; measure impact on the saved query
    ov = Overlay(overlay_id='correction-1')
    ov.withdrawn_assertions.add('<assertion-id>')
    imp = await c.impact([coll], ov)     # affected collections, unseen winners, oracle-verified

    undo = await c.execute(coll, empty_overlay())   # undo restores baseline exactly

asyncio.run(main())
```

Verified semantics (live HydraDB, clean install):

- unseen winners: retracting an exclusion's support surfaces previously excluded matches
- surviving alternatives: unaffected matches persist with intact proofs
- oracle validation: every impact report is compared against a full independent rerun;
  incomplete dependency information produces explicit mismatches, never false-clean results
- native engine: intersections execute in the C++ engine when available; disable with
  `WITNESS_NATIVE=0`; a missing or ABI-mismatched library raises `NativeUnavailable`,
  never silently substitutes
