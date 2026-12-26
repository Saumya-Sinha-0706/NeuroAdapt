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
- Confirm the migration is at head with `docker compose exec api alembic current --check-heads`. It should report `0003_guide_cache (head)`.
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

After the three PDFs are in the bucket, run `docker compose exec api python -m neuroadapt.import_corpus` to register and queue them. Rerunning the command reuses the existing chapter records. The worker downloads the Docling models on first use and caches them in the `docling_models` volume.

The CPU worker detects equations and keeps a crop of the typeset source with each equation block. Set `DOCLING_FORMULA_ENRICHMENT=true` in `.env` and recreate the worker to enable Docling's longer-running LaTeX transcription for new jobs.

Teachers can upload text-based chapter PDFs up to 50 MiB and 250 pages. Open a ready chapter, select an extracted block, and compare it against the highlight on the original page. Use **Correct text** to save an override while retaining the extraction and its source location. The local viewer is bound to loopback. Put both the web and API behind authenticated access before deploying the viewer to a shared network.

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

## Git and CI

The GitHub Actions workflow builds the stack and checks the frontend, API, migration, bucket, and worker when a branch is pushed or a pull request is opened.

Before connecting a GitHub remote, inspect its branches and history. If it has commits, use that history as the base for the scaffold. If it is empty, the approved scaffold commit can be the first push. Ask for approval before each commit and push.
