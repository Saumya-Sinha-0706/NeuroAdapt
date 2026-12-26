from contextlib import closing, contextmanager
from io import BytesIO
from threading import Lock

import pypdfium2 as pdfium

MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_PDF_PAGES = 250
PNG_LONG_EDGE = 1800
pdfium_lock = Lock()


class InvalidPDF(ValueError):
    pass


@contextmanager
def open_pdf(source):
    # PDFium calls, including opening and closing handles, must be serialized.
    with pdfium_lock:
        try:
            document = pdfium.PdfDocument(source)
        except pdfium.PdfiumError as exc:
            raise InvalidPDF(
                "This PDF is unreadable or password-protected. Export an unlocked PDF and upload it again."
            ) from exc
        with closing(document):
            yield document


def inspect_pdf(source) -> int:
    with open_pdf(source) as document:
        page_count = len(document)
        if not 1 <= page_count <= MAX_PDF_PAGES:
            raise InvalidPDF(f"Upload a PDF with 1 to {MAX_PDF_PAGES} pages.")

        try:
            for index in range(page_count):
                with closing(document[index]) as page, closing(page.get_textpage()) as text_page:
                    if any(char.isalnum() for char in text_page.get_text_bounded()):
                        return page_count
        except pdfium.PdfiumError as exc:
            raise InvalidPDF("A PDF page is unreadable. Export the chapter again and re-upload it.") from exc

    raise InvalidPDF(
        "This PDF appears to be scanned or has no readable text layer. "
        "Upload a text-based PDF or run OCR before uploading."
    )


def page_image(document, page_number: int):
    with closing(document[page_number - 1]) as page:
        scale = min(3, PNG_LONG_EDGE / max(page.get_size()))
        with closing(page.render(scale=scale)) as bitmap:
            return bitmap.to_pil().copy()


def png_bytes(image) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
