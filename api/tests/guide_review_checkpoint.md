# Step 3 verification checkpoint

The recheck ran on the three reviewed `guide-4/extractive` drafts using `verify-2`. The baseline below counts distinct extracted facts confirmed in teaching chunks. Confirmation requires a complete text segment or matching source item. The existing planner selects a subset of extracted facts for its teaching chunks, so uncited extracted facts make up most of the review queue. A fact that appears only in the preview or glossary is outside the chunk coverage count.

| Chapter | Extracted facts confirmed in chunks | Extracted facts with no chunk reference | Direct text matches | Numeric/date segment matches | Formula matches | Original quotation matches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Biology · Cell Structure | 49 / 498 | 449 | 152 / 152 | 12 / 12 | 0 / 0 | 5 / 5 |
| History · Early Middle Eastern and Northeast African Civilizations | 102 / 757 | 655 | 136 / 136 | 62 / 62 | 0 / 0 | 13 / 13 |
| Maths · Equations and Inequalities | 60 / 973 | 913 | 58 / 58 | 10 / 10 | 3 / 23 | 0 / 0 |

All 20 unmatched maths formula occurrences were crop-only and entered the queue for manual comparison. A zero denominator means the draft supplied no occurrences for that check. A direct text match records agreement with a cited passage. An item can still receive a flag for ambiguous references between sentences, incomplete notation, or a quotation that requires PDF review.

## Extraction recall on hand-labeled source facts

The [reference set](guide_reference.json) records 18 facts labeled from the original PDF pages, with the source block and identifying wording or notation for each. A hit required an extracted fact from the labeled block with all the identifying text after whitespace and notation normalization. The small, deliberately chosen sample includes difficult extraction cases. The results describe this sample.

| Chapter | Sample recovered as fact text | Missed source facts |
| --- | ---: | --- |
| Biology | 4 / 6 | The exception to unaided visibility of individual cells (PDF p. 4) and the watertight-seal definition of a tight junction (p. 35). |
| History | 6 / 6 | All six sampled facts were recovered. |
| Maths | 3 / 6 | The roles of the real and imaginary parts in standard form (p. 34), the nonzero leading coefficient requirement (p. 46), and the quadratic formula as text (p. 53). The formula survived as a crop. |

## Planted errors and clean controls

Nine of ten planted errors triggered the intended flag. The crop-only sign change triggered manual review because there was no comparable formula text. Five of six clean controls passed without flags. The remaining control was a supported biology paraphrase sent to manual review.

| Chapter | Case | Observed result |
| --- | --- | --- |
| Biology | Replaced “Most cells” with “All cells” | Missing qualifier flagged |
| Biology | Changed microscope magnification from 400 to 450 | Numeric mismatch flagged |
| Biology | Added an unsupported sentence about animal cells | Sentence sent to manual review |
| Biology | Omitted the extracted cristae fact from all chunks in the probe | Missing extracted fact flagged |
| Biology | Unchanged visibility qualifier | Clear |
| Biology | Unchanged microscope magnification | Clear |
| Biology | Correct paraphrase of the cell definition | False flag for manual review |
| History | Changed the Sumerian city-state date to 3200 BCE, a year present in another row of the same cited block | Date mismatch flagged |
| History | Changed BCE to CE | Date mismatch flagged |
| History | Changed one word in the Hammurabi quotation | Quotation mismatch flagged |
| History | Joined a Nile settlement sentence to a Lower Mesopotamian reservoir sentence using “They” | Ambiguous reference across source passages flagged |
| History | Unchanged Sumerian city-state date | Clear |
| History | Unchanged Hammurabi quotation | Clear |
| Maths | Changed the sign in the quadratic formula with a hand-transcribed source representation | Formula mismatch flagged |
| Maths | Made the same sign change against the crop-only source | Sign error unconfirmed. Manual review requested. |
| Maths | Unchanged quadratic formula with comparable text | Clear |

## Replay

Use the private Step 2 snapshots in `private/generation-check`, or supply the same three PDFs and JSON snapshots in another directory. For each subject (`biology`, `history`, `maths`), the runner expects `<subject>.pdf`, `<subject>.json` from the chapter endpoint, and `<subject>.guide.json` from the corresponding guide endpoint. Keep PDFs and snapshots in private storage.

From the repository root with the API dependencies available:

```powershell
$env:PYTHONPATH = 'api'
python -X utf8 api/tests/evaluate_guide_review.py private/generation-check
```

The runner reports the draft revisions, baseline counts, source anchors, and outcomes as JSON. The live PostgreSQL-backed API returned matching baseline counts and rejected updates for stale draft revisions, outdated check versions, and unknown flags. Browser testing confirmed saved reports on all three chapters, source highlights, cache reuse on regeneration, unresolved-first ordering, and resolution and reopening across page reloads.

The new check version builds a fresh review report for each existing draft. Review decisions are scoped to their original check version.

Diagram contents and generated questions are outside this checkpoint. Add their source labels, planted errors, and clean controls to the same evaluation when those features are ready. Teacher approval remains required before publishing.
