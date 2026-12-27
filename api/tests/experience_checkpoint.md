# Step 8 experience evaluation

This checkpoint covers the biology, history, and maths chapters in the [README corpus](../../README.md#chapter-corpus). It uses the saved extraction snapshots and matching source PDFs, fresh extractive publishing drafts, and the default source-text practice review. The work included a source audit, planted errors, a timed publishing drill, and a browser retest. There were zero teacher participants, zero adult usability participants, and zero learning participants.

## Extraction and verification

The audit reused [six source labels per chapter](guide_reference.json) and added [three per chapter](experience_reference.json) from the rendered source pages. The sample deliberately includes difficult passages. A text hit requires the identifying text or notation in a fact from the designated block. A crop-only hit requires a miss in fact text and a visually verified crop from that block containing the information. Page numbers are one-based PDF page numbers. Text and crop recovery describe the labeled sample. Chunk coverage uses every extracted fact in the saved guide as its denominator.

| Chapter | Labeled facts recovered as text | Additional crop-only hits | Missing from both | Extracted facts confirmed in teaching chunks |
| --- | ---: | ---: | ---: | ---: |
| Biology | 5 / 9 | 2 | 2 | 49 / 498 |
| History | 9 / 9 | 0 | 0 | 102 / 757 |
| Maths | 3 / 9 | 4 | 2 | 60 / 973 |
| Total | 17 / 27 | 6 | 4 | 211 / 2,228 |

- Biology p. 11 retained the plant and animal cell figure caption as text. The lysosome and central vacuole functions remained in the raster, outside the caption and read-aloud text. The sample also missed the visibility exception on p. 4 and the watertight-seal definition on p. 35.
- History preserved the sampled BCE dates, qualifiers, and ranges through a page break in the chronology. The probes test whether the date still belongs to the right event, including cases where a neighboring row supplies a plausible wrong year.
- Maths p. 54 preserved the worked complex roots and exercise fractions as readable crops. The discriminant table rearranged `b² − 4ac` in the extracted text, even though its image was legible. The roles of the two parts of a complex number (p. 34) and the nonzero leading coefficient (p. 46) missed the sampled text and crop criteria.

| Chapter | Planted errors caught | Errors missed | False flags on clean controls |
| --- | ---: | ---: | ---: |
| Biology | 5 / 6 | 1 | 1 / 4 |
| History | 7 / 8 | 1 | 0 / 4 |
| Maths | 2 / 4 | 2 | 0 / 2 |
| Total | 14 / 18 | 4 | 1 / 10 |

The runner replays the [Step 3 cases](guide_review_checkpoint.md#planted-errors-and-clean-controls), plants a wrong practice key and an unsupported explanation in each chapter, and tests a wrong date and reversed order in a history timeline. Guide probes count the intended flag, practice probes count a review flag, and timeline probes count rejection by the graphic validator. The crop-only quadratic formula sign error still required manual review, with no confirmed sign mismatch. The source-text practice review caught all three wrong keys and missed all three unsupported explanations. It reconstructs the key from the prompt and passage and does not examine the explanation. A supported biology paraphrase triggered the single false flag.

Default practice review flagged zero of the 136 generated questions on these snapshots. Inspection still found repeated biology fill-in-the-blank prompts and a maths distractor with tokens in the wrong order. The first maths item also asks for the name of a town from a graphing example. These illustrate why answer-key agreement alone cannot establish question quality or topic relevance. The existing publishing checkpoint exercised the optional model contract with a controlled response. A real review model's accuracy was outside this run.

## Review-to-publish drill

The clock measured one scripted run from a generated guide to a published snapshot, including source requests, practice generation, prescribed edits, and individual approvals. Maths also included regeneration after a source correction. The drill used a local isolated HTTP service and SQLite. These timings measure the scripted operations. Teacher review time, the number of additional changes a teacher would make, and readiness for real study remain unmeasured.

| Chapter | Scripted elapsed time | Item approvals | Edits applied |
| --- | ---: | ---: | --- |
| Biology | 10.21 s | 107 | 1 figure description adding diagram functions |
| History | 10.59 s | 122 | 1 timeline description explaining order and approximate dates |
| Maths | 26.56 s | 116 | 1 source formula transcription and 1 practice prompt and distractor edit |

Approvals are separate actions from edits. The fixture drill approves every item programmatically to exercise the publishing gate. It reviews the listed examples only.

## Browser walkthrough and comparison

The walkthrough found that the chapter-test panel came before study content in reading and keyboard order. The reader now presents study content before the panel and provides a direct **Practice and chapter test** link next to the reading controls. The retest checks all three published chapters at 375 px in Chrome. It checks reading order, keyboard activation and focus on the practice heading, persisted reading settings, source feedback in a new tab, a saved short response after reload, and completion.

The [adult pilot protocol](adult_pilot.md) specifies volunteer tasks, observation and retest criteria, and a balanced four-sequence learning comparison with chapter-specific passages, matched questions, and a scoring key. The passage formats have been scoped to the referenced excerpts and guide sections. No volunteer observations or learning outcomes were collected, and the questions have no empirical difficulty calibration. The proposed 12-adult pilot would measure immediate performance in a small convenience sample. A school pilot requires separate approval.

## Replay

Use the matching `<subject>.pdf`, `<subject>.json`, and `<subject>.guide.json` files in the ignored `private/generation-check/` directory. These are the saved Step 3 exports. The audit reuses the extraction snapshots and does not rerun Docling on the PDFs. The publishing checkpoint regenerates the guides from those saved blocks. Run from the repository root in PowerShell with the API dependencies installed.

~~~powershell
$env:PYTHONPATH = 'api'
python -X utf8 api/tests/evaluate_guide_review.py private/generation-check
python -X utf8 api/tests/evaluate_experience.py private/generation-check
python -X utf8 api/tests/check_publishing.py private/generation-check --visuals --practice
python -m unittest discover -s api/tests
~~~

For a timed review-to-publish replay, start a fresh fixture API in a separate terminal and leave it running.

~~~powershell
$env:PYTHONPATH = 'api'
Remove-Item Env:GUIDE_MODEL,Env:GUIDE_MODEL_URL,Env:PRACTICE_REVIEW_MODEL,Env:PRACTICE_REVIEW_URL -ErrorAction SilentlyContinue
python -X utf8 api/tests/check_publishing.py private/generation-check --visuals --serve 18775
~~~

In another terminal, run the drill. Start a fresh fixture API for each replay. The drill writes synthetic student links under the ignored `private/` directory.

~~~powershell
$env:PYTHONPATH = 'api'
python -X utf8 api/tests/evaluate_experience.py private/generation-check --drill-origin http://127.0.0.1:18775
~~~

In a third terminal, start the frontend from the repository root after installing its dependencies with `npm.cmd --prefix web ci` if needed.

~~~powershell
$env:API_BASE_URL = 'http://127.0.0.1:18775'
npm.cmd --prefix web run dev -- --host 127.0.0.1 --port 18776 --strictPort
~~~

Use a Chrome or Chromium executable for the browser retest. Run the setup and browser check from the repository root.

~~~powershell
npm.cmd --prefix private/browser install playwright-core
$env:STEP8_CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
node web/tests/check_experience.mjs http://127.0.0.1:18776
npm.cmd --prefix web run check
~~~

Use only the local fixture service for the scripted drill. Keep real session notes, responses, consent, and links in private storage as described in the pilot protocol.
