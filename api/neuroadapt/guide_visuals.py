"""Build visuals from explicit source structure and teacher-transcribed equations."""

from itertools import pairwise
import re

from neuroadapt.guide_extract import clean, heading_text
from neuroadapt.guide_schema import CitedText, Comparison, Event, Fact, FlowArrow, Flowchart, Formula, Timeline, Visual

DATE = re.compile(
    r"^((?:c\.\s*)?(\d[\d,]*)(?:\s*[-–—]\s*\d[\d,]*)?(?:\s+(BCE|CE|BC|AD)\b)?)"
    r"(?:\s*[–—:]\s*|\s+)(.+)$",
    re.I,
)
PROCESS_TITLE = re.compile(r"(?:how to|procedure|steps)(?::?\s+.+)?", re.I)
COMPARISON_TITLE = re.compile(r"\bcompar(?:e|ed|ing|ison)\b", re.I)
COMMANDS = re.compile(r"\\(?:frac|sqrt|pm|mp|cdot|times|div|leq?|geq?|neq?|left|right|pi|infty)(?![A-Za-z])")
PLAIN_MATH = re.compile(r"[A-Za-z0-9\s{}()\[\].,|^_+*=<>/!±≤≥≠−-]+")
SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
MATH_WORDS = {
    "frac": "fraction", "sqrt": "square root", "pm": "plus or minus", "mp": "minus or plus",
    "cdot": "times", "times": "times", "div": "divided by", "le": "at most", "leq": "at most",
    "ge": "at least", "geq": "at least", "ne": "is not equal to", "neq": "is not equal to",
    "left": "", "right": "", "pi": "pi", "infty": "infinity",
}


def described(title, description, graphic):
    return Visual(title=title, description=description, fact_ids=list(dict.fromkeys(graphic_fact_ids(graphic))),
                  graphic=graphic)


def graphic_fact_ids(graphic):
    if isinstance(graphic, Flowchart):
        entries = [*graphic.steps, *graphic.arrows]
    elif isinstance(graphic, Timeline):
        entries = graphic.events
    elif isinstance(graphic, Comparison):
        entries = [*graphic.columns, *(cell for row in graphic.rows for cell in row)]
    elif isinstance(graphic, Formula):
        entries = [graphic]
    else:
        entries = []
    return [fact_id for entry in entries for fact_id in entry.fact_ids]


def dated_event(fact):
    match = DATE.fullmatch(fact.text) if fact.kind == "date" else None
    if not match or len(match[1]) > 110 or len(match[4]) > 220:
        return None
    date, year, era, event = match.groups()
    number = int(year.replace(",", ""))
    if era is None and (not 1000 <= number <= 2099 or not event[0].isalpha()):
        return None
    order = -number if era and era.upper().startswith("B") else number
    return order, Event(date=date, text=event, fact_ids=[fact.id])


def supported_graphic(graphic, facts, source_order):
    if not graphic or not set(graphic_fact_ids(graphic)) <= facts.keys():
        return False
    if isinstance(graphic, Flowchart):
        positions = []
        for step in graphic.steps:
            fact = facts[step.fact_ids[0]]
            if len(step.fact_ids) != 1 or fact.kind != "visual_source" or fact.text != step.text:
                return False
            positions.append(source_order[fact.block_ids[0]])
        return positions == sorted(set(positions))
    if isinstance(graphic, Timeline):
        dates = []
        for event in graphic.events:
            reference = dated_event(facts[event.fact_ids[0]])
            if not reference or event != reference[1]:
                return False
            dates.append(reference[0])
        return dates == sorted(dates)
    if isinstance(graphic, Comparison):
        for cells in [graphic.columns, *graphic.rows]:
            key = cells[0].fact_ids[0]
            if any(cell.fact_ids != [key] for cell in cells) or facts[key].text != " | ".join(
                cell.text for cell in cells
            ):
                return False
        return True
    fact = facts[graphic.fact_ids[0]]
    return (len(graphic.fact_ids) == 1 and fact.kind == "formula"
            and bool(fact.teacher_text) and verified_tex(fact.teacher_text) == graphic.tex)


def timeline(chunk, facts):
    events = []
    for fact_id in dict.fromkeys(key for point in chunk.points for key in point.fact_ids):
        event = dated_event(facts[fact_id])
        if not event:
            return None
        events.append(event)
    if len(events) < 2 or len({event.date for _, event in events}) < 2:
        return None
    # Sort by the start of each date range. Keep overlapping ranges and qualifiers intact.
    ordered = [event for _, event in sorted(events, key=lambda entry: entry[0])]
    return described(f"{chunk.heading[:87]} chronology", "\n\n".join(
        f"{event.date} — {event.text}" for event in ordered
    ), Timeline(events=ordered))


def source_fact(row, text, part):
    return Fact(id=f"{row.id}:visual:{part}", kind="visual_source", text=text, block_ids=[row.id])


def how_to(rows):
    for index, row in enumerate(rows):
        if not row.heading or not PROCESS_TITLE.fullmatch(clean(row.effective)):
            continue
        title_row = row
        start = index + 1
        if clean(row.effective).casefold() in {"how to", "procedure", "steps"} and start < len(rows):
            if rows[start].heading:
                title_row = rows[start]
                start += 1
        title = heading_text(title_row.effective)
        supporting = []
        for step in rows[start:]:
            if step.label != "list_item":
                break
            text = clean(step.effective)
            if not re.fullmatch(r"[A-Z][A-Za-z ,.'’()-]{4,157}", text):
                supporting = []
                break
            supporting.append(source_fact(step, text, "step"))
        if not title or not 3 <= len(supporting) <= 8:
            continue
        steps = [CitedText(text=fact.text, fact_ids=[fact.id]) for fact in supporting]
        graphic = Flowchart(steps=steps, arrows=[
            FlowArrow(start=position, end=position + 1, fact_ids=[first.id, second.id])
            for position, (first, second) in enumerate(pairwise(supporting))
        ])
        visual = described(title, "\n\n".join(f"{n}. {step.text}" for n, step in enumerate(steps, 1)), graphic)
        title_fact = source_fact(title_row, title, "heading")
        visual.fact_ids.insert(0, title_fact.id)
        yield visual, [title_fact, *supporting]


def comparisons(rows):
    for index, row in enumerate(rows):
        if row.kind != "table":
            continue
        lines = [line.strip()[1:-1].split("|") for line in row.effective.splitlines()
                 if line.strip().startswith("|") and line.strip().endswith("|")]
        if len(lines) < 4 or not all(re.fullmatch(r":?-+:?", cell.strip()) for cell in lines[1]):
            continue
        header = [clean(cell) for cell in lines[0]]
        comparable = [i for i, label in enumerate(header) if label.casefold().startswith("present in ")]
        explicit_caption = [
            line for line in row.effective.splitlines() if not line.lstrip().startswith("|") and clean(line)
        ]
        if index and rows[index - 1].label in {"caption", "section_header"}:
            explicit_caption.append(rows[index - 1].effective)
        if not comparable and any(COMPARISON_TITLE.search(line) for line in explicit_caption):
            comparable = list(range(1, len(header)))
        if not 2 <= len(comparable) <= 5 or not all(header[i] for i in [0, *comparable]):
            continue
        selected = [0, *comparable]
        content = [
            [clean(values[i]).replace("&#124;", "|") for i in selected] for values in lines[2:]
            if len(values) == len(header) and all(clean(values[i]) for i in selected)
        ]
        for offset in range(0, len(content), 16):
            group = content[offset:offset + 16]
            labels = [header[i] for i in selected]
            if len(group) < 2 or any(len(cell) > 200 for line in [labels, *group] for cell in line):
                continue
            supporting = []
            cited_rows = []
            for index, values in enumerate([labels, *group]):
                fact = source_fact(row, " | ".join(values), f"comparison-{offset}-{index}")
                supporting.append(fact)
                cited_rows.append([CitedText(text=value, fact_ids=[fact.id]) for value in values])
            description = "\n\n".join(
                f"{values[0]}. " + ". ".join(f"{label.rstrip('?')}: {value}"
                                             for label, value in zip(labels[1:], values[1:]))
                for values in group
            )
            graphic = Comparison(columns=cited_rows[0], rows=cited_rows[1:])
            yield described(f"{labels[0][:95]} comparison", description, graphic), supporting


def verified_tex(text):
    # Only a teacher transcription is eligible. Preserve tokens and expand explicit superscripts.
    tex = text.strip().removeprefix(r"\(").removesuffix(r"\)").strip()
    tex = re.sub("[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+", lambda match: "^{" + match[0].translate(SUPERSCRIPTS) + "}", tex)
    if len(tex) <= 350 and re.search(r"[=<>≤≥≠^]|\\(?:frac|sqrt)\b", tex) and PLAIN_MATH.fullmatch(
        COMMANDS.sub("", tex)
    ):
        return tex
    return None


def formula(fact):
    if fact.kind != "formula" or not fact.teacher_text or not (tex := verified_tex(fact.teacher_text)):
        return None
    return described("Verified formula", formula_description(tex), Formula(tex=tex, fact_ids=[fact.id]))


def formula_description(tex):
    # Work from the innermost groups out so nested radicals in a fraction stay readable.
    while match := re.search(r"\\frac\{([^{}]*)\}\{([^{}]*)\}|\\sqrt\{([^{}]*)\}|\^\{([^{}]*)\}", tex):
        numerator, denominator, radicand, power = match.groups()
        if numerator is not None:
            replacement = f"({numerator}) divided by ({denominator})"
        elif radicand is not None:
            replacement = f"square root of ({radicand})"
        else:
            replacement = f" to the power of ({power})"
        tex = tex[:match.start()] + replacement + tex[match.end():]
    tex = COMMANDS.sub(lambda match: " " + MATH_WORDS[match[0][1:]] + " ", tex)
    return clean(tex.replace("{", "(").replace("}", ")").replace("=", " equals "))


def section_visuals(rows, chunks, facts):
    for chunk in chunks:
        visual = timeline(chunk, facts)
        if visual:
            chunk.visuals.append(visual)
        chunk.visuals.extend(visual for fact in chunk.exact_items if (visual := formula(fact)))
    if not chunks:
        return
    primary = chunks[0]
    for generate in (how_to, comparisons):
        for visual, supporting in generate(rows):
            primary.visuals.append(visual)
            facts.update((fact.id, fact) for fact in supporting)
