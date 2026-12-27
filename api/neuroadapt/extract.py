from collections import defaultdict
from contextlib import closing
from io import BytesIO
from itertools import groupby
from logging import getLogger
from os import environ
import re
import sys
from time import monotonic
from unicodedata import normalize
from uuid import UUID, uuid5

from docling.datamodel.base_models import ConversionStatus, InputFormat
from docling.datamodel.document import DocumentStream
from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import DocItemLabel, PictureItem, TableItem
from sqlalchemy import delete, func, insert

from neuroadapt.chapters import blocks, chapter_attempt, documents, fail_attempt
from neuroadapt.db import engine
from neuroadapt.metrics import metric
from neuroadapt.pdf import InvalidPDF, inspect_pdf, open_pdf, page_image, png_bytes
from neuroadapt.storage import put_object, source_bytes

logger = getLogger(__name__)
ERA = re.compile(r"\b(?:BCE|CE|BC|AD)\b", re.I)
DATE_ROW = re.compile(r"^(?:c\.\s*)?[\d,]+(?:\s*[-‐‑‒–—]\s*[\d,]+)?\s+(?:BCE|CE|BC|AD)\b", re.I)
DASHES = str.maketrans("‐‑‒–—", "-----")


def source_region(provenance, document):
    size = document.pages[provenance.page_no].size
    box = provenance.bbox.to_top_left_origin(size.height)
    left, right = sorted(max(0, min(1, x / size.width)) for x in (box.l, box.r))
    top, bottom = sorted(max(0, min(1, y / size.height)) for y in (box.t, box.b))
    return {
        "page": provenance.page_no, "left": left, "top": top,
        "right": right, "bottom": bottom,
    }


def extracted_blocks(chapter_id: UUID, document):
    for item, _ in document.iterate_items():
        if not getattr(item, "prov", None):
            continue
        regions = [source_region(prov, document) for prov in item.prov]
        table_data = None
        text = getattr(item, "text", "")
        if isinstance(item, TableItem):
            kind = "table"
            table_data = item.data.model_dump(mode="json")
            caption = item.caption_text(document)
            text = "\n\n".join(filter(None, (caption, item.export_to_markdown(doc=document))))
        elif isinstance(item, PictureItem):
            kind = "figure"
            text = item.caption_text(document)
        elif item.label == DocItemLabel.FORMULA:
            kind = "formula"
        else:
            kind = "text"
        yield {
            "id": uuid5(chapter_id, item.self_ref), "document_id": chapter_id,
            "page_number": regions[0]["page"], "regions": regions,
            "type": kind, "source_label": item.label.value,
            "text": text.replace("\x00", ""), "table_data": table_data,
        }


def figure_margin(region):
    return region["bottom"] <= .08 or region["top"] >= .93


def figure_signature(region):
    return tuple(round(region[coordinate], 2) for coordinate in ("left", "top", "right", "bottom"))


def figure_caption_distance(figure, caption):
    overlap = min(figure["right"], caption["right"]) - max(figure["left"], caption["left"])
    if overlap < .25 * min(figure["right"] - figure["left"], caption["right"] - caption["left"]):
        return float("inf")
    below = caption["top"] - figure["bottom"]
    above = figure["top"] - caption["bottom"]
    if -.008 <= below <= .045:
        return abs(below)
    if -.008 <= above <= .035:
        return abs(above) + .02
    return float("inf")


def repair_figures(rows):
    # Layout detection can classify recurring header logos and footer badges as figures.
    margin_pages = defaultdict(set)
    for row in rows:
        region = row["regions"][0]
        if row["type"] == "figure" and figure_margin(region):
            margin_pages[figure_signature(region)].add(row["page_number"])

    def recurring_margin_figure(row):
        region = row["regions"][0]
        return row["type"] == "figure" and len(margin_pages.get(figure_signature(region), ())) >= 3

    visible = [row for row in rows if not recurring_margin_figure(row)]
    figures = defaultdict(list)
    for row in visible:
        if row["type"] == "figure" and not figure_margin(row["regions"][0]):
            figures[row["page_number"]].append(row)

    for caption in visible:
        if caption["source_label"] != "caption" or not re.match(r"\s*(?:figure\b|fig\.)", caption["text"], re.I):
            continue
        region = caption["regions"][0]
        nearby = figures[caption["page_number"]]
        if not nearby:
            continue
        def distance(figure):
            return figure_caption_distance(figure["regions"][0], region)

        figure = min(nearby, key=distance)
        if distance(figure) == float("inf"):
            continue
        for other in nearby:
            if other is not figure and other["text"] == caption["text"]:
                other["text"] = ""
        if caption["text"] not in figure["text"]:
            figure["text"] = "\n".join(filter(None, (figure["text"], caption["text"])))
        figure["regions"].extend(provenance for provenance in caption["regions"] if provenance not in figure["regions"])
    return visible


def comparable_text(text: str) -> str:
    return " ".join(normalize("NFKC", text).translate(DASHES).split())


def restore_source_text(source: bytes, rows):
    candidates = sorted(
        (row for row in rows if len(row["regions"]) == 1 and (
            row["type"] == "figure" and not row["text"].strip()
            or row["type"] == "text" and len(ERA.findall(row["text"])) >= 2
        )),
        key=lambda row: row["page_number"],
    )
    if not candidates:
        return
    with open_pdf(source) as pdf:
        for page_number, page_rows in groupby(candidates, key=lambda row: row["page_number"]):
            with closing(pdf[page_number - 1]) as page, closing(page.get_textpage()) as text_page:
                width, height = page.get_size()
                for row in page_rows:
                    region = row["regions"][0]
                    native = text_page.get_text_bounded(
                        left=max(0, region["left"] * width - 1),
                        right=min(width, region["right"] * width + 1),
                        bottom=max(0, (1 - region["bottom"]) * height - 1),
                        top=min(height, (1 - region["top"]) * height + 1),
                    ).replace("\x00", "")
                    lines = [line.strip() for line in native.splitlines() if line.strip()]
                    if row["type"] == "figure" and any(char.isalnum() for char in native):
                        row["text"] = "\n".join(lines)
                    elif (
                        sum(bool(DATE_ROW.match(line)) for line in lines) >= 2
                        and comparable_text(native) == comparable_text(row["text"])
                    ):
                        # Restore the source line breaks only if the extracted wording agrees.
                        row["text"] = "\n".join(lines)


def has_parallel_columns(page_rows):
    prose = [
        row["regions"][0] for row in page_rows
        if row["type"] == "text" and len(row["text"]) >= 30
        and row["regions"][0]["right"] - row["regions"][0]["left"] >= .16
    ]
    for left in prose:
        for right in prose:
            if left["right"] + .015 > right["left"]:
                continue
            overlap = min(left["bottom"], right["bottom"]) - max(left["top"], right["top"])
            if overlap > .25 * min(left["bottom"] - left["top"], right["bottom"] - right["top"]):
                return True
    return False


def order_math_blocks(rows):
    by_page = defaultdict(list)
    for row in rows:
        by_page[row["page_number"]].append(row)
    ordered = []
    for page_number in sorted(by_page):
        page_rows = by_page[page_number]
        # Docling can emit centered formula steps after the prose they precede.
        if any(row["type"] == "formula" for row in page_rows) and not has_parallel_columns(page_rows):
            page_rows.sort(key=lambda row: (round(row["regions"][0]["top"], 3), row["regions"][0]["left"]))
        ordered.extend(page_rows)
    return ordered


def save_crops(source: bytes, rows, chapter_id: UUID, attempt: int):
    visual_rows = sorted(
        (row for row in rows if row["type"] in {"figure", "table", "formula"} or not row["text"].strip()),
        key=lambda row: row["page_number"],
    )
    if not visual_rows:
        return
    with open_pdf(source) as pdf:
        for page_number, page_rows in groupby(visual_rows, key=lambda row: row["page_number"]):
            page = page_image(pdf, page_number)
            for row in page_rows:
                regions = [region for region in row["regions"] if region["page"] == page_number]
                bounds = (
                    max(0, round(min(region["left"] for region in regions) * page.width) - 6),
                    max(0, round(min(region["top"] for region in regions) * page.height) - 6),
                    min(page.width, round(max(region["right"] for region in regions) * page.width) + 6),
                    min(page.height, round(max(region["bottom"] for region in regions) * page.height) + 6),
                )
                key = f"chapters/{chapter_id}/extraction/{attempt}/{row['id']}.png"
                put_object(key, png_bytes(page.crop(bounds)), "image/png")
                row["crop_key"] = key


def convert_pdf(source: bytes, chapter_id: UUID):
    options = PdfPipelineOptions(
        do_ocr=False, do_table_structure=True,
        do_formula_enrichment=environ.get("DOCLING_FORMULA_ENRICHMENT", "false").lower() == "true",
        document_timeout=2400, enable_remote_services=False,
    )
    options.table_structure_options.mode = TableFormerMode.ACCURATE
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )
    result = converter.convert(
        DocumentStream(name="chapter.pdf", stream=BytesIO(source)), raises_on_error=False
    )
    if result.status != ConversionStatus.SUCCESS:
        logger.error("Docling returned %s for chapter %s: %s", result.status, chapter_id, result.errors)
        raise InvalidPDF("Docling could not read every page. Try exporting the chapter as a new PDF.")
    rows = repair_figures(list(extracted_blocks(chapter_id, result.document)))
    if not rows:
        raise InvalidPDF("Docling found no readable blocks. Upload a text-based chapter PDF.")
    return rows


def parse_chapter(chapter: str, attempt: int):
    chapter_id = UUID(chapter)
    started = monotonic()
    current = chapter_attempt(chapter_id, attempt)
    with engine().begin() as db:
        record = db.execute(current.where(documents.c.status == "queued").values(
            status="parsing", updated_at=func.now()
        ).returning(documents.c.object_key, documents.c.source_etag, documents.c.subject)).one_or_none()
    if record is None:
        return

    try:
        details = {"chapter_id": chapter, "attempt": attempt}
        source, etag = source_bytes(record.object_key, record.source_etag)
        page_count = inspect_pdf(source)
        extracted = convert_pdf(source, chapter_id)
        restore_source_text(source, extracted)
        if record.subject == "maths":
            extracted = order_math_blocks(extracted)
        for order, row in enumerate(extracted, 1):
            row.update(reading_order=order, crop_key=None)
        save_crops(source, extracted, chapter_id, attempt)
        with engine().begin() as db:
            claimed = db.execute(current.where(documents.c.status == "parsing").values(
                status="ready", page_count=page_count, source_etag=etag, error=None, updated_at=func.now()
            )).rowcount
            if claimed:
                db.execute(delete(blocks).where(blocks.c.document_id == chapter_id))
                db.execute(insert(blocks), extracted)
        if claimed:
            metric("ProcessingTime", round(monotonic() - started, 2), "Seconds", pages=page_count, **details)
            if sys.platform == "linux":
                from resource import RUSAGE_SELF, getrusage

                metric("WorkerPeakMemory", getrusage(RUSAGE_SELF).ru_maxrss / 1024, "Megabytes", **details)
    except InvalidPDF as exc:
        fail_attempt(chapter_id, attempt, str(exc))
    except Exception:
        fail_attempt(chapter_id, attempt, "Parsing failed. Select Retry parsing to try again.")
        raise


def parsing_failed(job, connection, exc_type, exc_value, traceback):
    chapter, attempt = job.args
    fail_attempt(UUID(chapter), attempt, "Parsing was interrupted. Select Retry parsing.")
