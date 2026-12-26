"""Register the three chapter sources already in the configured private bucket."""

import argparse
from os import environ

from botocore.exceptions import BotoCoreError, ClientError

from neuroadapt.chapters import register_chapter
from neuroadapt.db import engine
from neuroadapt.teacher import teacher_id_for
from neuroadapt.pdf import MAX_PDF_BYTES
from neuroadapt.storage import s3_client

CORPUS = (
    ("Cell Structure", "biology", "biology/cell-structure/chapter.pdf"),
    ("Early Middle Eastern and Northeast African Civilizations", "history", "history/early-civilizations/chapter.pdf"),
    ("Equations and Inequalities", "maths", "maths/equations-and-inequalities/chapter.pdf"),
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher", required=True)
    args = parser.parse_args()
    with engine().connect() as db:
        teacher_id = teacher_id_for(db, args.teacher)
    if teacher_id is None:
        parser.error("Teacher not found.")
    s3 = s3_client()
    failed = False
    for title, subject, key in CORPUS:
        try:
            source = s3.head_object(Bucket=environ["S3_BUCKET"], Key=key)
            if not 0 < source["ContentLength"] <= MAX_PDF_BYTES:
                raise ValueError("The chapter must be a PDF of at most 50 MiB.")
            chapter_id = register_chapter(title, subject, key, source["ETag"], teacher_id)
            print(f"{title}: {chapter_id}")
        except (ClientError, BotoCoreError, ValueError) as exc:
            failed = True
            print(f"{key}: {exc}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
