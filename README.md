# NeuroAdapt

SvelteKit frontend in `web/` and FastAPI API, Alembic migrations, and RQ worker in `api/`. PostgreSQL stores application data, Redis backs the `documents` job queue, and SeaweedFS provides a private S3-compatible bucket for local development.

## Windows setup

Install [Git for Windows](https://git-scm.com/download/win), [Node.js 24 LTS](https://nodejs.org/en/download), [Python 3.13](https://www.python.org/downloads/windows/), and [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) with the WSL 2 backend. Start Docker Desktop in Linux containers mode. Node and Python are useful for editing on the host. The Compose build supplies both runtimes for the stack.

Open a new PowerShell window after installation so it picks up the updated PATH. Run the following from the repository root.

```powershell
git --version
node --version
python --version
docker compose version
docker info --format '{{.ServerVersion}}'
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build --wait --wait-timeout 120
```

The `migrate` service applies the Alembic migration before starting the API and worker. Only the web and API ports are published, both on loopback. SeaweedFS shares a separate internal network with the API and worker. If a port is already in use, update `WEB_PORT` or `API_PORT` in `.env` and use the new port in the checks below.

- Open [NeuroAdapt](http://127.0.0.1:5173/) and look for **API connected**.
- Check [API health](http://127.0.0.1:8000/health) for `{"status":"ok"}`.
- Confirm the migration is at head with `docker compose exec api alembic current --check-heads`. It should report `0004_teacher_publishing (head)`.
- Inspect service status with `docker compose ps -a`. The migration service should show `Exited (0)`.

Use `docker compose logs web api migrate worker storage` to diagnose startup failures. Use `docker compose down` to stop the project and retain local data in the named volumes. Run the same startup command after code or dependency changes.

To run the frontend with hot reload while the API runs in Compose, use `npm.cmd ci` and `npm.cmd run dev` from `web/`. Stop the Compose frontend with `docker compose stop web` first to free port 5173. If you changed the API port, set `$env:API_BASE_URL` to the corresponding loopback URL in that PowerShell session.

## Chapter corpus

Use these same editions and chapters for development and evaluation. Keep the source credits and any figure-specific attribution with the extracted files.

| Subject | Chapter and edition | License | Extraction case |
| --- | --- | --- | --- |
| Biology | [Chapter 4, Cell Structure](https://bio.libretexts.org/Bookshelves/Introductory_and_General_Biology/General_Biology_1e_%28OpenStax%29/2%3A_The_Cell/04%3A_Cell_Structure), OpenStax *General Biology*, first edition as published on LibreTexts | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Labeled animal and plant cell diagrams in §4.3. |
| History | [Chapter 2, Early Middle Eastern and Northeast African Civilizations](https://web.ung.edu/media/university-press/World%20History%20Textbook-082817.pdf#page=30), Berger et al., *World History: Cultures, States, and Societies to 1500*, 2016 edition, printed pages 21–61 | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) for original content. Attribute the University System of Georgia and retain separate third-party credits. | Chronology in §2.1 with grouped headings, BCE dates, and date ranges. |
| Maths | [Chapter 2, Equations and Inequalities](https://math.libretexts.org/Courses/Mission_College/Math_001%3A_College_Algebra_%28Kravets%29/02%3A_Equations_and_Inequalities), OpenStax *College Algebra* as adapted in the Mission College LibreTexts edition (2024 revision) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Worked equations in §2.5 with exponents, radicals, and fractions. |

Store working PDFs and extracted figures in the private bucket named in `S3_BUCKET`. Use stable chapter prefixes `biology/cell-structure/`, `history/early-civilizations/`, and `maths/equations-and-inequalities/`. Keep temporary downloads under the ignored `private/` directory. For the LibreTexts sources use a text-based chapter export, including the linked sections.

After creating a teacher and putting the three PDFs in the bucket, run `docker compose exec api python -m neuroadapt.import_corpus --teacher teacher-name` to register and queue them for that teacher. Rerunning the command for the same owner reuses the chapter records. The worker downloads the Docling models on first use and caches them in the `docling_models` volume.

The CPU worker detects equations and keeps a crop of the typeset source with each equation block. Set `DOCLING_FORMULA_ENRICHMENT=true` in `.env` and recreate the worker to enable Docling's longer-running LaTeX transcription for new jobs.

Teachers can upload text-based chapter PDFs up to 50 MiB and 250 pages. Open a ready chapter, select an extracted block, and compare it against the highlight on the original page. Use **Correct text** to save an override while retaining the extraction and its source location. The local viewer is bound to loopback. Use HTTPS for a shared deployment and route browser requests through the web service.

To upload the biology chapter after saving it as `private\cell-structure.pdf`, run the following from the repository root. Change the source path and object key for the other chapters.

```powershell
$chapter = (Resolve-Path .\private\cell-structure.pdf).Path
docker compose run --rm --no-deps --volume "${chapter}:/tmp/chapter.pdf:ro" api python -c "from os import environ; from neuroadapt.storage import s3_client; s3_client().upload_file('/tmp/chapter.pdf', environ['S3_BUCKET'], 'biology/cell-structure/chapter.pdf', ExtraArgs={'ContentType': 'application/pdf'})"
```

For deployment, provision a private AWS S3 bucket with Block Public Access enabled. Set `S3_BUCKET` and `AWS_DEFAULT_REGION`, omit `S3_ENDPOINT_URL`, and give the API and worker access through their AWS IAM roles. Use environment-specific PostgreSQL and Redis settings. The sample credentials are for local Compose use.

## Study guides

Open a ready chapter, choose **Study guide**, and select **Generate draft**. Open any page citation to see the supporting block highlighted in the PDF. Expand key terms to see definitions and examples in context. Formula and figure crops come from the chapter itself.

Generation uses saved teacher corrections where available. After a correction, generate a new draft to see the changes. Successful extraction, planning, and writing stages are cached by their inputs, so a retry can reuse completed work. The guide record includes its input revision and generation version.

The default writer uses extracted source text. To enable assisted rewriting, set `GUIDE_MODEL` and `GUIDE_MODEL_URL` in the local `.env` and recreate the API. Use the full URL of a chat completions endpoint that supports JSON object responses. Set `GUIDE_MODEL_TOKEN` if the endpoint requires a bearer token. The API sends the assigned fact text to the configured endpoint during rewriting. The guide is a draft for teacher review.

**Draft checks** shows how many extracted facts appear in teaching chunks and which draft passages match the cited text. Open a flag to review the affected item alongside its source, then resolve it or reopen it as needed. The queue puts unresolved flags first. Flags and review decisions are saved for the draft revision and check version. Teacher approval is still required.

See the [Step 3 verification checkpoint](api/tests/guide_review_checkpoint.md) for the three-chapter reference sample, planted errors, and replay command.

## Teacher review and publishing

Provision each teacher from the API container. The password prompt accepts 12 to 256 characters. Uploads and new corpus imports belong to the teacher who owns them. Chapters created before the publishing migration need an explicit owner.

```powershell
docker compose exec api python -m neuroadapt.teacher create teacher-name
docker compose exec api python -m neuroadapt.teacher unowned
docker compose exec api python -m neuroadapt.teacher assign teacher-name <chapter-id>
```

Sign in, open **Study guide**, then open **Review flagged item** to see the draft item and its PDF passage side by side. Save any changes, approve the item, and resolve the flag after review. The editor also accepts teacher-written questions with an answer and a citation to the selected passage. Saving a changed item sends it back to review. Correcting an extracted block starts a fresh guide draft based on the updated extraction, so previous draft edits and approvals need to be entered again.

FastAPI requires approval of every guide item before publishing. Draft flags highlight passages for teacher review. **Publish approved guide** creates a numbered version and a student link. Later draft edits and newer versions leave existing links on their original version. Use **Published versions and student reports** to create more links, revoke links, and resolve reports. Copy a new link when it is issued. The database keeps a token hash for lookup.

Students can open an active link without an account, view cited passages and approved crops, and report a problem with the guide or a specific item. Revoking a link removes access to its guide, source images, and reporting endpoint. Keep the version's original PDF and extracted crops in the private bucket. Configure shared deployments to keep student link paths out of access logs.

Run the publishing checkpoint against the saved Step 3 chapter exports from the repository root, with the API dependencies installed.

```powershell
$env:PYTHONPATH = 'api'
python api/tests/check_publishing.py private/generation-check
```

The checkpoint uses an isolated SQLite database and reads the three saved chapter PDFs through a test storage adapter. It exercises the FastAPI routes over HTTP without changing the Compose data.

## Accessible student reader

Open a published student link to start with **Big idea** and **Key terms**. Use **Guide contents** to jump to a section. **Reading settings** saves font, text size, spacing, background color, and the amount of text in the current browser. The one-section view uses the same approved guide as the full view.

Use **Read this section aloud** to hear the section, including approved image descriptions and captions. The reader keeps the section text available if speech is unavailable. When reviewing a visual, add the labels, values, or equation steps students need to understand it in the caption.

**Step 5 checkpoint complete.** Biology, history, and maths passed keyboard-only study sessions, emulated touch navigation, preference reload, and reflow at 400% Chrome zoom. The Android study session confirmed that all five settings survived a reload. TalkBack announced the Key terms heading, the revealed practice answer, and the read-aloud pause status.

## Content-driven visuals

New drafts can turn explicit **How To** steps into flowcharts, dated chronology entries into timelines, and comparable columns in source tables into semantic HTML tables. The editor shows each generated visual with its supporting passages. Review its labels and sequence, edit the text description if needed, and approve it like any other guide item. Clear **Show graphic to students** to publish the description alone. The reader also uses the description if a diagram or formula fails to validate or render.

To typeset an equation, open its source block, compare it with the PDF, and save a LaTeX transcription using **Correct text**. Generate the draft again and review the KaTeX preview. The original crop remains available for comparison.

Run the Step 6 approval checkpoint with the three saved corpus exports.

```powershell
$env:PYTHONPATH = 'api'
python api/tests/check_publishing.py private/generation-check --visuals
python -m unittest discover -s api/tests
```

## Practice questions and chapter tests

Open **Study guide** and select **Generate practice and chapter test**. Generation adds one multiple-choice and one short-answer recall question per teaching chunk. The chapter test selects up to ten questions across the chapter. Each draft question records the supporting fact, the sentence or chronology entry, and the PDF passage used for the explanation. Formula-only chunks can use nearby explanatory text.

Set `PRACTICE_REVIEW_MODEL` and `PRACTICE_REVIEW_URL` in `.env` to use a separate review model. Use the full URL of a chat completions endpoint that supports JSON object responses. Set `PRACTICE_REVIEW_TOKEN` if authentication is required, then recreate the API service. The review request sends the question, options, and cited sentence while withholding the answer key and explanation. With the model unconfigured, generation runs an independent source-text check and labels it in the editor. Use **Run practice model review** after configuring the model or editing questions. Review flagged disagreements and ambiguous options alongside their sources, then approve the questions before publishing.

Students can start a chapter test or choose a section to practise. Both modes show one question at a time, and the timer starts off. Multiple-choice feedback shows the answer and links to the source passage. Short answers show the student's response alongside the model answer. This browser remembers the current question, the response in progress, and completion for each published version.

Run the Step 7 API checkpoint on the three saved corpus exports. It uses a controlled model response to exercise the review request and flag handling.

```powershell
$env:PYTHONPATH = 'api'
python api/tests/check_publishing.py private/generation-check --visuals --practice
```

In the browser, start each published chapter test, check a multiple-choice response, and open its source link. Enter a short answer, close and reopen the student link in the same browser, then check that the response is still there. Compare with the model answer and open its source link. Reload with feedback showing and finish the test.

## Experience evaluation

See the [Step 8 checkpoint](api/tests/experience_checkpoint.md) for the three-chapter source audit, timed publishing drill, browser retest, and replay commands. The [adult pilot protocol](api/tests/adult_pilot.md) contains the teacher review tasks, volunteer usability tasks, and balanced learning comparison. Keep participant data in private storage outside Git.

## Git and CI

On pushes and pull requests, CI checks patch whitespace, Svelte and TypeScript, and the API unit tests. It builds the production images, applies the migrations to PostgreSQL, and uploads an original PDF fixture through the Compose stack. The fixture uses real Redis, private object storage, and Docling, with local guide and practice model responses.

Before connecting a GitHub remote, inspect its branches and history. If it has commits, use that history as the base for the scaffold. If it is empty, the approved scaffold commit can be the first push. Ask for approval before each commit and push.

## Staging and production

Follow the [release runbook](deploy/README.md) to provision the AWS environments, measure the sample chapters in staging, verify the hosted workflow, and promote the tested image digests manually. The runbook also covers monitoring, application rollback, and point-in-time database recovery.
