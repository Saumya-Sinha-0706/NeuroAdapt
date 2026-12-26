"""Replay the Step 3 checkpoint against the three reviewed chapter snapshots."""

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from neuroadapt.guide_api import read_original_quotes
from neuroadapt.guide_extract import Block
from neuroadapt.guide_schema import Chunk, CitedText, StudyGuide
from neuroadapt.guide_verify import REVIEW_QUOTE, formula_key, quote_source_ids, verify_guide

SUBJECTS = ("biology", "history", "maths")
REFERENCE = Path(__file__).with_name("guide_reference.json")


def load_chapter(root, subject):
    chapter = json.loads((root / f"{subject}.json").read_bytes())
    payload = json.loads((root / f"{subject}.guide.json").read_bytes())
    payload.pop("review", None)
    guide = StudyGuide.model_validate(payload)
    rows = [
        Block(UUID(block["id"]), block["type"], block["source_label"], block["text"], block["corrected_text"],
              block["page_number"], block["has_crop"], block["regions"])
        for block in chapter["blocks"]
    ]
    source = (root / f"{subject}.pdf").read_bytes()
    quoted_ids = quote_source_ids(guide)
    with patch("neuroadapt.guide_api.source_bytes", return_value=(source, None)):
        quotes = read_original_quotes(dict(object_key=subject, source_etag=None),
                                      [row for row in rows if row.id in quoted_ids], lambda _: None, REVIEW_QUOTE)
    return guide, rows, lambda row: quotes.get(row.id, ())


def reference_recall(samples, guide, rows):
    indexed = {str(row.id): row for row in rows}
    results = []
    for sample in samples:
        row = indexed[sample["block"]]
        assert row.page_number == sample["page"], sample
        match = any(
            all(formula_key(key).casefold() in formula_key(fact.text).casefold() for key in sample["keys"])
            for fact in guide.facts if row.id in fact.block_ids
        )
        results.append({**sample, "extracted": match})
    return results


def probes(subject, guide, rows, quotes):
    def fact_on(block, phrase):
        return next(fact for fact in guide.facts if str(fact.block_ids[0]).startswith(block) and phrase in fact.text)

    def run(name, expected, *, points=(), exact=(), coverage=None, source_rows=rows):
        ids = list(dict.fromkeys(block_id for _, assigned in points for fact in assigned for block_id in fact.block_ids))
        ids += [block_id for fact in exact for block_id in fact.block_ids if block_id not in ids]
        if coverage and not ids:
            ids = coverage.block_ids
        chunk = Chunk(heading="Verification probe", block_ids=ids, exact_items=list(exact), points=[
            CitedText(text=text, fact_ids=[fact.id for fact in assigned]) for text, assigned in points
        ])
        report = verify_guide(guide.model_copy(update={"chunks": [chunk]}), source_rows, quotes)
        observed = ([flag.check for flag in report.flags if flag.location == f"fact/{coverage.id}"]
                    if coverage else [flag.check for flag in report.flags if flag.location.startswith("chunk/1/")])
        outcome = ("detected" if expected in observed else "missed") if expected else (
            "false_flag" if observed else "clear"
        )
        return {
            "case": name, "expected_check": expected, "observed": observed, "outcome": outcome,
            "affected_text": [text for text, _ in points] + [fact.text for fact in exact] if not coverage else [coverage.text],
            "source_blocks": [str(id_) for id_ in ids],
        }

    if subject == "biology":
        most = fact_on("f8f907fb", "Most cells are so tiny")
        light = fact_on("e9236975", "400 times")
        cell = fact_on("18bc44bb", "smallest unit")
        cristae = fact_on("f644a8c9", "folds called cristae")
        return [
            run("Omitted exception", "qualifier_missing",
                points=[(most.text.replace("Most cells", "All cells"), [most])]),
            run("Changed magnification", "number_mismatch",
                points=[(light.text.replace("400", "450"), [light])]),
            run("Unsupported second sentence", "sentence_unconfirmed",
                points=[(cell.text + " Animal cells contain chloroplasts.", [cell])]),
            run("Extracted fact omitted from chunks", "fact_missing", coverage=cristae),
            run("Unchanged qualifier", None, points=[(most.text, [most])]),
            run("Unchanged magnification", None, points=[(light.text, [light])]),
            run("Supported paraphrase", None, points=[("The basic unit of a living organism is the cell.", [cell])]),
        ]
    if subject == "history":
        date = fact_on("68c621a4", "Appearance of Sumerian")
        quoted = fact_on("ed237751", "for an eye, a tooth")
        nile = fact_on("07b76ae3", "Towns and villages grew")
        reservoirs = fact_on("16ea16a6", "stored water in reservoirs")
        return [
            run("Changed date to a year in a neighboring row", "date_mismatch",
                points=[(date.text.replace("3500", "3200"), [date])]),
            run("Changed BCE to CE", "date_mismatch", points=[(date.text.replace("BCE", "CE"), [date])]),
            run("Changed quotation", "quotation_mismatch",
                exact=[quoted.model_copy(update={"text": quoted.text.replace("tooth", "coin", 1)})]),
            run("Misleading cross-sentence attribution", "context_unconfirmed",
                points=[(nile.text + ". " + reservoirs.text, [nile, reservoirs])]),
            run("Unchanged date", None, points=[(date.text, [date])]),
            run("Unchanged quotation", None, exact=[quoted]),
        ]

    raw = fact_on("e33ac395", "")
    assert not raw.text, "This probe expects the crop-only snapshot."
    transcription = "x = (-b ± √(b² - 4ac))/(2a)"
    sign_error = raw.model_copy(update={"text": transcription.replace("b² -", "b² +")})
    transcribed_rows = [replace(row, text=transcription) if row.id in raw.block_ids else row for row in rows]
    good = raw.model_copy(update={"text": transcription})
    return [
        run("Wrong sign with comparable transcription", "formula_mismatch",
            exact=[sign_error], source_rows=transcribed_rows),
        run("Wrong sign with crop only", "formula_mismatch", exact=[sign_error]),
        run("Unchanged formula with comparable transcription", None, exact=[good], source_rows=transcribed_rows),
    ]


def evaluate(root):
    references = json.loads(REFERENCE.read_bytes())
    result = {}
    for subject in SUBJECTS:
        guide, rows, quotes = load_chapter(root, subject)
        review = verify_guide(guide, rows, quotes)
        assert all(flag.passages for flag in review.flags)
        result[subject] = {
            "revision": guide.revision,
            "baseline": review.model_dump(exclude={"flags"}),
            "baseline_flags": dict(Counter(flag.check for flag in review.flags)),
            "reference": reference_recall(references[subject], guide, rows),
            "probes": probes(subject, guide, rows, quotes),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path, help="directory with each subject's PDF, chapter JSON, and guide JSON")
    args = parser.parse_args()
    report = evaluate(args.snapshots)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if any(
        case["outcome"] == "missed" and case["case"] != "Wrong sign with crop only"
        for result in report.values() for case in result["probes"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
