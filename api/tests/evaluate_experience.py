"""Replay the Step 8 source labels, verifier probes, and timed publishing drill."""

import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from urllib.parse import urlsplit

from check_publishing import PASSWORD, http
from evaluate_guide_review import REFERENCE, SUBJECTS, load_chapter, probes, reference_recall
from neuroadapt.guide_visuals import supported_graphic, timeline
from neuroadapt.practice import generate_practice, review_questions


LABELS = Path(__file__).with_name("experience_reference.json")


def practice_probes(questions):
    baseline = questions[0]
    cases = []
    for name, updates, expected in (
        ("Wrong answer key", {"answer": next(option for option in baseline["options"]
                                            if option != baseline["answer"])}, True),
        ("Unsupported explanation", {"explanation": "The source places this on the Moon."}, True),
        ("Unchanged question", {}, False),
    ):
        question = dict(deepcopy(baseline), **updates)
        review_questions([question])
        cases.append({"case": name, "expected_flag": expected, "observed": question["flags"]})
    return cases


def timeline_probes(guide):
    facts = {fact.id: fact for fact in guide.facts}
    sequence = next(visual.graphic for chunk in guide.chunks if (visual := timeline(chunk, facts)))
    changed = sequence.events[0].model_copy(update={"date": "c. 3200 BCE"})
    return [
        {"case": name, "expected_flag": expected, "observed": [] if supported_graphic(graphic, facts, {})
         else ["graphic rejected"]}
        for name, expected, graphic in (
            ("Changed timeline date", True, sequence.model_copy(update={"events": [changed, *sequence.events[1:]]})),
            ("Reversed timeline", True, sequence.model_copy(update={"events": sequence.events[::-1]})),
            ("Unchanged timeline", False, sequence),
        )
    ]


def evaluate(root):
    inherited = json.loads(REFERENCE.read_bytes())
    added = json.loads(LABELS.read_bytes())
    result = {}
    with patch.dict("os.environ", {"PRACTICE_REVIEW_MODEL": "", "PRACTICE_REVIEW_URL": ""}):
        for subject in SUBJECTS:
            guide, rows, quotes = load_chapter(root, subject)
            samples = reference_recall(inherited[subject] + added[subject], guide, rows)
            crop_ids = {str(row.id) for row in rows if row.has_crop}
            for sample in samples:
                if sample.get("crop_verified"):
                    assert sample["block"] in crop_ids, sample
            questions = generate_practice(guide, rows, (root / f"{subject}.pdf").read_bytes())
            baseline = probes(subject, guide, rows, quotes)
            cases = practice_probes(questions)
            if subject == "history":
                cases.extend(timeline_probes(guide))
            for case in cases:
                if case["expected_flag"]:
                    case["outcome"] = "detected" if case["observed"] else "missed"
                else:
                    case["outcome"] = "false_flag" if case["observed"] else "clear"
            result[subject] = {
                "reference": samples,
                "text_hits": sum(sample["extracted"] for sample in samples),
                "crop_only_hits": sum(not sample["extracted"] and sample.get("crop_verified", False)
                                      for sample in samples),
                "probes": baseline + cases,
                "outcomes": dict(Counter(case["outcome"] for case in baseline + cases)),
                "practice_questions": len(questions),
                "practice_source_flags": sum(bool(question["flags"]) for question in questions),
            }
    return result


def publishing_drill(origin, links_file):
    """Run against a fresh, isolated check_publishing.py --serve instance."""
    parsed = urlsplit(origin)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.path or parsed.query or parsed.fragment:
        raise ValueError("Use a loopback checkpoint origin such as http://127.0.0.1:18773.")
    token = http(origin, "/teacher/session", 201, method="POST", body={
        "username": "checkpoint-owner", "password": PASSWORD,
    })["token"]

    def call(path, status=200, *, method="GET", body=None, png=False):
        return http(origin, path, status, method=method, body=body, token=token, png=png)

    links = {}
    results = {}
    try:
        for chapter in call("/chapters"):
            subject = chapter["subject"]
            path = f"/chapters/{chapter['id']}"
            editor = path + "/editor"
            call(path + "/guide", method="POST")
            corrections = []
            started = perf_counter()
            if subject == "maths":
                source_id = "e33ac395-3261-50d1-a128-347ae68c7c19"
                call(f"{path}/blocks/{source_id}/crop", png=True)
                call(f"{path}/blocks/{source_id}", method="PATCH", body={
                    "text": r"x = \frac{-b \pm \sqrt{b^{2} - 4ac}}{2a}",
                })
                corrections.append("source formula transcription")
                call(path + "/guide", method="POST")
            draft = call(editor)
            draft = call(editor + "/practice", method="POST", body={"version": draft["version"]})

            def edit(item, *, heading=None, body=None, practice=None):
                change = {"version": item["version"], "heading": heading or item["heading"],
                          "body": item["body"] if body is None else body}
                if practice is not None:
                    change["practice"] = practice
                return call(editor + "/items/" + item["id"], method="PATCH", body=change)

            if subject == "biology":
                figure = next(item for item in draft["items"]
                              if item["visual"] == "da95e387-7715-549a-ac23-dfb38c2850f7")
                call(f"{path}/blocks/{figure['visual']}/crop", png=True)
                draft = edit(figure, body=figure["body"] + (
                    "\n\nThe animal-cell diagram labels lysosomes as digesting food and waste. "
                    "In the plant-cell diagram, chloroplasts are the site of photosynthesis. "
                    "The cell wall maintains cell shape, and the central vacuole maintains pressure "
                    "against the wall."
                ))
                corrections.append("figure description")
            elif subject == "history":
                graphic = next(item for item in draft["items"] if (item.get("graphic") or {}).get("kind") == "timeline")
                call(path + "/pages/1", png=True)
                draft = edit(graphic, body=(
                    "Read the BCE entries from earlier to later. Larger BCE year numbers are earlier. "
                    "Dates marked c. are approximate.\n\n" + graphic["body"]
                ))
                corrections.append("timeline reading guidance")
            else:
                item = next(item for item in draft["items"] if item["id"] == "practice_2_1")
                original = item["practice"]
                assert original["answer"] == "the points if they form a line"
                evidence = original["evidence"]
                call(f"{path}/pages/{evidence['page']}", png=True)
                draft = edit(item, heading="When graphing the equation, what should you connect?", practice={
                    "answer": original["answer"], "explanation": original["explanation"],
                    "options": [original["answer"], "only the points on the vertical axis",
                                "only the points on the horizontal axis", "the two axes"],
                })
                corrections.append("practice prompt and distractors")
            for item in draft["items"]:
                draft = call(f"{editor}/items/{item['id']}/approval", method="POST",
                             body={"version": item["version"]})
            published = call(editor + "/publish", 201, method="POST", body={"version": draft["version"]})
            elapsed = perf_counter() - started
            student = "/student/" + published["link"]["token"]
            snapshot = http(origin, student)
            assert snapshot["chapter_test"] and snapshot["version"] == 1
            links[subject] = {"path": student, "question_ids": snapshot["chapter_test"]}
            results[subject] = {"seconds": round(elapsed, 2), "approvals": len(draft["items"]),
                                "corrections": corrections}
        links_file.write_text(json.dumps(links), encoding="utf-8")
    finally:
        call("/teacher/session", 204, method="DELETE")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path)
    parser.add_argument("--drill-origin", help="fresh local check_publishing --serve origin")
    args = parser.parse_args()
    result = {"audit": evaluate(args.snapshots)}
    if args.drill_origin:
        private = Path(__file__).resolve().parents[2] / "private"
        private.mkdir(exist_ok=True)
        result["publishing_drill"] = publishing_drill(args.drill_origin, private / "step8-browser-links.json")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
