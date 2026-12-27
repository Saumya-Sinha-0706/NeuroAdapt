<script lang="ts">
  import { onMount, tick } from 'svelte';
  import type { Guide } from './StudyGuide.svelte';
  import type { Draft, StudentLink } from '../lib/publishing';
  import GuideEditor from './GuideEditor.svelte';
  import PublishingActivity from './PublishingActivity.svelte';
  import type { PageProps } from './$types';

  type Status = 'queued' | 'parsing' | 'ready' | 'failed';
  type Chapter = {
    id: string; title: string; subject: string; status: Status;
    error: string | null; page_count: number | null;
  };
  type Region = { page: number; left: number; top: number; right: number; bottom: number };
  type TableCell = {
    text: string; row_span: number; col_span: number; column_header: boolean; row_header: boolean;
    start_row_offset_idx: number; start_col_offset_idx: number;
  };
  type Block = {
    id: string; type: 'text' | 'figure' | 'table' | 'formula'; source_label: string;
    page_number: number; regions: Region[]; reading_order: number;
    text: string; corrected_text: string | null; has_crop: boolean;
    table_data: { num_rows: number; table_cells: TableCell[] } | null;
  };
  type Detail = Chapter & { blocks: Block[] };

  let { data }: PageProps = $props();
  const statuses = { queued: 'Queued', parsing: 'Parsing', ready: 'Ready', failed: 'Failed' };
  const subjects: Record<string, string> = {
    biology: 'Biology', history: 'History', maths: 'Maths', other: 'Other'
  };
  const blockTypes = { text: 'Text', figure: 'Figure', table: 'Table', formula: 'Equation' };
  const base = '/api/chapters';
  const maxBytes = 50 * 1024 * 1024;

  let chapters = $state<Chapter[]>([]);
  let selectedId = $state('');
  let detail = $state<Detail>();
  let blockId = $state('');
  let page = $state(1);
  let filter = $state<'all' | Block['type']>('all');
  let block = $derived(detail?.blocks.find((item) => item.id === blockId));
  let visibleBlocks = $derived(detail?.blocks.filter((item) => filter === 'all' || item.type === filter) ?? []);
  let tableRows = $derived.by(() => {
    if (!block?.table_data) return [];
    const rows = Array.from({ length: block.table_data.num_rows }, () => [] as TableCell[]);
    for (const cell of block.table_data.table_cells) rows[cell.start_row_offset_idx]?.push(cell);
    for (const row of rows) row.sort((a, b) => a.start_col_offset_idx - b.start_col_offset_idx);
    return rows;
  });
  let chapterPages = $derived([...new Set(block?.regions.map((region) => region.page) ?? [])]);
  let sourceViewport = $state<HTMLDivElement>();
  let sourceImage = $state<HTMLImageElement>();
  let imageFailed = $state(false);

  let title = $state('');
  let subject = $state('biology');
  let files = $state<FileList>();
  let uploading = $state(false);
  let retrying = $state(false);
  let editing = $state(false);
  let saving = $state(false);
  let draft = $state('');
  let showUpload = $state(false);
  let loading = $state(true);
  let libraryError = $state('');
  let uploadError = $state('');
  let detailError = $state('');
  let editError = $state('');
  let activePane = $state<'blocks' | 'guide'>('blocks');
  let guide = $state<Guide | null>(null);
  let reviewDraft = $state<Draft>();
  let studentLink = $state<StudentLink>();
  let publishingRefresh = $state(0);
  let teacher = $state<string | null>();
  let username = $state('');
  let password = $state('');
  let authError = $state('');
  let authBusy = $state(false);
  let guideBusy = $state(false);
  let guideError = $state('');
  let guideRequest = 0;

  async function api<T>(path = '', options?: RequestInit): Promise<T> {
    const response = await fetch(base + path, options);
    if (response.ok) return response.json();
    const failure = await response.json().catch(() => null);
    throw new Error(typeof failure?.detail === 'string' ? failure.detail : 'The chapter request failed.');
  }

  async function loadDetail(id: string) {
    try {
      const result = await api<Detail>(`/${id}`);
      if (id !== selectedId) return;
      detail = result;
      detailError = '';
      if (!blockId && result.blocks[0]) selectBlock(result.blocks[0]);
    } catch (error) {
      if (id === selectedId) detailError = (error as Error).message;
    }
  }

  async function selectChapter(id: string) {
    selectedId = id;
    detail = undefined;
    detailError = '';
    blockId = '';
    page = 1;
    filter = 'all';
    editing = false;
    imageFailed = false;
    activePane = 'blocks';
    guideRequest++;
    guide = null;
    reviewDraft = undefined;
    studentLink = undefined;
    guideError = '';
    guideBusy = false;
    await loadDetail(id);
  }

  async function requestGuide(id: string, generate: boolean) {
    const request = ++guideRequest;
    guideBusy = true;
    guideError = '';
    try {
      const result = await api<Guide | null>(`/${id}/guide`, { method: generate ? 'POST' : 'GET' });
      const editor = result ? await api<Draft>(`/${id}/editor`) : undefined;
      if (request === guideRequest) {
        guide = result;
        reviewDraft = editor;
      }
    } catch (error) {
      if (request === guideRequest) guideError = (error as Error).message;
    } finally {
      if (request === guideRequest) guideBusy = false;
    }
  }

  function showGuide(id: string) {
    activePane = 'guide';
    if (!guide && !guideBusy) void requestGuide(id, false);
  }

  async function updateGuideFlag(flagId: string, resolved: boolean) {
    if (!guide) return;
    const draft = guide;
    const request = guideRequest;
    const saved = await api<{ resolved: boolean }>(`/${selectedId}/guide/flags/${flagId}`, {
      method: 'PATCH', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ revision: draft.revision, version: draft.review.version, resolved })
    });
    if (request === guideRequest) {
      const flag = draft.review.flags.find((item) => item.id === flagId);
      if (flag) flag.resolved = saved.resolved;
    }
  }

  function openGuideSource(id: string) {
    const source = detail?.blocks.find((item) => item.id === id);
    if (!source) return;
    selectBlock(source);
    if (matchMedia('(max-width: 700px)').matches) {
      sourceViewport?.scrollIntoView({ block: 'start' });
    }
  }

  async function refresh() {
    try {
      chapters = await api<Chapter[]>();
      libraryError = '';
      if (!selectedId && chapters[0]) {
        await selectChapter(chapters[0].id);
      } else if (selectedId && detail?.status !== 'ready') {
        await loadDetail(selectedId);
      }
    } catch (error) {
      libraryError = (error as Error).message;
    } finally {
      loading = false;
    }
  }

  async function auth(method: 'GET' | 'POST' | 'DELETE') {
    authError = '';
    authBusy = true;
    try {
      const options: RequestInit = { method };
      if (method === 'POST') {
        options.headers = { 'content-type': 'application/json' };
        options.body = JSON.stringify({ username, password });
      }
      const response = await fetch('/api/teacher/session', options);
      if (method === 'GET' && response.status === 401) {
        teacher = null;
        return;
      }
      if (!response.ok) {
        const failure = await response.json().catch(() => null);
        throw new Error(typeof failure?.detail === 'string' ? failure.detail : 'The sign-in service is unavailable.');
      }
      if (method === 'DELETE') {
        guideRequest++;
        teacher = null;
        detail = undefined;
        selectedId = '';
        chapters = [];
        guide = null;
        reviewDraft = undefined;
        studentLink = undefined;
      } else {
        teacher = (await response.json()).username;
        password = '';
        loading = true;
        await refresh();
      }
    } catch (error) {
      if (teacher === undefined) teacher = null;
      authError = (error as Error).message;
    } finally {
      authBusy = false;
    }
  }

  onMount(() => {
    void auth('GET');
    const timer = setInterval(() => {
      if (teacher && (libraryError || chapters.some((item) => item.status === 'queued' || item.status === 'parsing'))) {
        void refresh();
      }
    }, 3500);
    return () => clearInterval(timer);
  });

  async function upload(event: SubmitEvent) {
    event.preventDefault();
    const file = files?.[0];
    const form = event.currentTarget as HTMLFormElement;
    uploadError = '';
    if (!file || !file.name.toLowerCase().endsWith('.pdf')) {
      uploadError = 'Choose a PDF file.';
      return;
    }
    if (file.size > maxBytes) {
      uploadError = 'The PDF must be 50 MiB or smaller.';
      return;
    }
    uploading = true;
    try {
      const query = new URLSearchParams({ title: title.trim(), subject });
      const created = await api<{ id: string }>(`?${query}`, { method: 'POST', body: file });
      form.reset();
      title = '';
      subject = 'biology';
      showUpload = false;
      await selectChapter(created.id);
      await refresh();
    } catch (error) {
      uploadError = (error as Error).message;
    } finally {
      uploading = false;
    }
  }

  async function retry(id: string) {
    retrying = true;
    try {
      await api(`/${id}/retry`, { method: 'POST' });
      await refresh();
    } catch (error) {
      if (id === selectedId) detailError = (error as Error).message;
    } finally {
      retrying = false;
    }
  }

  function centerHighlight() {
    const region = block?.regions.find((item) => item.page === page);
    if (!sourceViewport || !sourceImage?.naturalHeight) return;
    if (!region) {
      sourceViewport.scrollTop = 0;
      return;
    }
    const top = sourceImage.offsetTop + region.top * sourceImage.clientHeight;
    const height = (region.bottom - region.top) * sourceImage.clientHeight;
    const margin = Math.max(12, (sourceViewport.clientHeight - height) / 2);
    sourceViewport.scrollTop = top - margin;
  }

  function selectPage(number: number) {
    if (page !== number) imageFailed = false;
    page = number;
    void tick().then(centerHighlight);
  }

  function selectBlock(next: Block) {
    blockId = next.id;
    editing = false;
    editError = '';
    selectPage(next.page_number);
  }

  function startEdit(item: Block) {
    draft = item.corrected_text ?? item.text;
    editError = '';
    editing = true;
  }

  async function saveCorrection(chapterId: string, item: Block, text: string | null) {
    saving = true;
    editError = '';
    try {
      const saved = await api<{ corrected_text: string | null }>(
        `/${chapterId}/blocks/${item.id}`, {
          method: 'PATCH', headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ text })
        }
      );
      if (chapterId === selectedId) {
        if (saved.corrected_text !== item.corrected_text) {
          guideRequest++;
          guideBusy = false;
          guide = null;
          reviewDraft = undefined;
          guideError = '';
          if (activePane === 'guide') void requestGuide(chapterId, false);
        }
        item.corrected_text = saved.corrected_text;
        if (item.id === blockId) editing = false;
      }
    } catch (error) {
      if (chapterId === selectedId && item.id === blockId) editError = (error as Error).message;
    } finally {
      saving = false;
    }
  }

  function label(item: Block) {
    return item.type === 'text' ? item.source_label.replaceAll('_', ' ') : blockTypes[item.type];
  }
</script>

<svelte:head><title>Chapter Library | NeuroAdapt</title></svelte:head>

<header class="topbar">
  <div class="brand">Neuro<span>Adapt</span></div>
  <div class={['connection', { online: data.apiOnline }]}><i></i>API {data.apiOnline ? 'connected' : 'unavailable'}</div>
</header>

<main>
  {#if teacher === undefined}
    <p role="status">Checking sign-in…</p>
  {:else if !teacher}
    <h1>Teacher sign-in</h1>
    <form class="upload sign-in" onsubmit={(event) => { event.preventDefault(); void auth('POST'); }}>
      <label>Username<input bind:value={username} autocomplete="username" maxlength="120" required /></label>
      <label>Password<input type="password" bind:value={password} autocomplete="current-password" maxlength="256" required /></label>
      <button type="submit" class="primary" disabled={authBusy}>Sign in</button>
    </form>
    {#if authError}<p class="error" role="alert">{authError}</p>{/if}
  {:else}
  <div class="heading">
    <h1>Chapter library</h1>
    <div class="session">
      <button disabled={authBusy} onclick={() => auth('DELETE')}>Sign out</button>
      <button class="primary" onclick={() => { showUpload = !showUpload; uploadError = ''; }}
      aria-expanded={showUpload} aria-controls="upload-form">{showUpload ? 'Close upload' : 'Upload chapter'}</button>
    </div>
  </div>
  {#if authError}<p class="error" role="alert">{authError}</p>{/if}

  {#if showUpload}
    <form class="upload" id="upload-form" onsubmit={upload} aria-label="Upload chapter">
      <label>Chapter title<input bind:value={title} maxlength="180" required /></label>
      <label>Subject<select bind:value={subject}>
        {#each Object.entries(subjects) as [value, name]}<option {value}>{name}</option>{/each}
      </select></label>
      <label>PDF <small>Up to 50 MiB · Selectable text</small>
        <input type="file" accept=".pdf,application/pdf" bind:files required />
      </label>
      <button class="primary" type="submit" disabled={uploading}>{uploading ? 'Uploading…' : 'Upload PDF'}</button>
      {#if uploadError}<p class="error" role="alert">{uploadError}</p>{/if}
    </form>
  {/if}

  {#if libraryError}<p class="error" role="alert">{libraryError}</p>{/if}
  <div class="workspace">
    <aside class="panel library" aria-label="Chapters">
      <h2>Chapters</h2>
      {#if loading}<p>Loading chapters…</p>{/if}
      {#if !loading && !libraryError && !chapters.length}<p>Upload a chapter PDF to begin.</p>{/if}
      {#each chapters as chapter (chapter.id)}
        <button class={['chapter', { active: chapter.id === selectedId }]}
          aria-pressed={chapter.id === selectedId} onclick={() => selectChapter(chapter.id)}>
          <strong>{chapter.title}</strong>
          <span class="chapter-meta"><span>{subjects[chapter.subject] ?? chapter.subject}</span>
            <span class="status {chapter.status}">{statuses[chapter.status]}</span></span>
        </button>
      {/each}
    </aside>

    <section class="chapter-view" aria-label="Chapter viewer">
      {#if detailError}<p class="error" role="alert">{detailError}</p>{/if}
      {#if detail}
        <div class="chapter-header">
          <div><h2>{detail.title}</h2><span class="muted">{subjects[detail.subject] ?? detail.subject}</span></div>
          <span class="status {detail.status}" role="status">{statuses[detail.status]}</span>
        </div>

        {#if detail.status === 'ready' && detail.page_count}
          <nav class="chapter-views" aria-label="Chapter views">
            <button aria-pressed={activePane === 'blocks'} onclick={() => { activePane = 'blocks'; }}>Extracted blocks</button>
            <button aria-pressed={activePane === 'guide'} onclick={() => detail && showGuide(detail.id)}>Study guide</button>
          </nav>
          <div class="viewer">
            {#if activePane === 'guide'}
              <section class="panel extraction">
                <div class="pane-header">
                  <h3>Study guide draft</h3>
                  {#if !guide}
                    <button class="primary" disabled={guideBusy}
                      onclick={() => detail && requestGuide(detail.id, true)}>Generate draft</button>
                  {/if}
                </div>
                <div class="block-list">
                  {#if guideBusy}<p role="status">Preparing study guide…</p>{/if}
                  {#if guideError}<p class="error" role="alert">{guideError}</p>{/if}
                  {#key detail.id}
                    <PublishingActivity base={`${base}/${detail.id}`} bind:studentLink refreshKey={publishingRefresh} />
                  {/key}
                  {#if guide && reviewDraft}
                    {#key guide.revision}
                      <GuideEditor {guide} draft={reviewDraft} base={`${base}/${detail.id}`} sourceId={blockId}
                        visualSources={detail.blocks.filter((entry) => entry.has_crop)}
                        onChange={(next) => { reviewDraft = next; }} onSource={openGuideSource}
                        onReview={updateGuideFlag}
                        onPublished={async (link) => { studentLink = link; publishingRefresh++; }} />
                    {/key}
                  {/if}
                </div>
              </section>
            {:else}
            <section class="panel extraction">
              <div class="pane-header">
                <h3>Extracted blocks</h3>
                <select aria-label="Filter extracted blocks" bind:value={filter}>
                  <option value="all">All types</option>
                  {#each Object.entries(blockTypes) as [value, name]}<option {value}>{name}</option>{/each}
                </select>
              </div>
              <div class="block-list">
                {#if !visibleBlocks.length}<p>No blocks of this type.</p>{/if}
                {#each visibleBlocks as item (item.id)}
                  <div class={['block', { active: blockId === item.id }]}>
                    <button class="block-select" aria-pressed={blockId === item.id} onclick={() => selectBlock(item)}>
                      <span class="block-meta"><strong>{label(item)}</strong><span>Page {item.page_number}</span></span>
                      {#if blockId !== item.id}
                        <span class="excerpt">{item.corrected_text ?? (item.text || 'Source image')}</span>
                      {/if}
                    </button>
                    {#if blockId === item.id}
                      <div class="block-body">
                        {#if item.has_crop}
                          <img class="crop" src={`${base}/${detail.id}/blocks/${item.id}/crop`}
                            alt={`Source crop for ${label(item)} on page ${item.page_number}`} />
                        {/if}
                        {#if editing}
                          <label>Corrected text<textarea bind:value={draft} rows="7" maxlength="50000"></textarea></label>
                          {#if item.type === 'formula'}
                            <p class="muted">Check the formula against the PDF. Use LaTeX for fractions, roots, and powers to preview it in the next guide draft.</p>
                          {/if}
                          <div class="edit-actions">
                            <button class="primary" disabled={saving} onclick={() => detail && saveCorrection(detail.id, item, draft)}>Save correction</button>
                            <button disabled={saving} onclick={() => { editing = false; editError = ''; }}>Cancel</button>
                            {#if item.corrected_text !== null}
                              <button disabled={saving} onclick={() => detail && saveCorrection(detail.id, item, null)}>Restore extraction</button>
                            {/if}
                          </div>
                        {:else}
                          {#if item.corrected_text !== null || (item.text && (!tableRows.length || item.type !== 'table'))}
                            {#if item.corrected_text !== null}<small class="muted">Corrected text</small>{/if}
                            <p class={['block-text', { formula: item.type === 'formula' }]}>{item.corrected_text ?? item.text}</p>
                          {/if}
                          {#if item.type === 'table' && tableRows.length}
                            <div class="table-scroll">
                              <table aria-label="Extracted table"><tbody>
                                {#each tableRows as row}<tr>
                                  {#each row as cell}
                                    {#if cell.column_header || cell.row_header}
                                      <th colspan={cell.col_span} rowspan={cell.row_span}>{cell.text}</th>
                                    {:else}
                                      <td colspan={cell.col_span} rowspan={cell.row_span}>{cell.text}</td>
                                    {/if}
                                  {/each}
                                </tr>{/each}
                              </tbody></table>
                            </div>
                          {/if}
                          <button class="edit-button" onclick={() => startEdit(item)}>Correct text</button>
                        {/if}
                        {#if editError}<p class="error" role="alert">{editError}</p>{/if}
                      </div>
                    {/if}
                  </div>
                {/each}
              </div>
            </section>
            {/if}

            <section class="panel source">
              <div class="pane-header">
                <h3>Original PDF</h3>
                <a href={`${base}/${detail.id}/source`} download="chapter.pdf">Download PDF</a>
              </div>
              <nav class="page-tools" aria-label="PDF pages">
                <button disabled={page <= 1} onclick={() => selectPage(page - 1)}>Previous</button>
                <span>Page {page} of {detail.page_count}</span>
                <button disabled={page >= detail.page_count} onclick={() => selectPage(page + 1)}>Next</button>
              </nav>
              {#if chapterPages.length > 1}
                <div class="region-links" aria-label="Selected block source pages">
                  <span>Block on</span>
                  {#each chapterPages as number}
                    <button aria-pressed={number === page} onclick={() => selectPage(number)}>Page {number}</button>
                  {/each}
                </div>
              {/if}
              <div class="source-viewport" bind:this={sourceViewport}>
                {#key `${detail.id}/${page}`}
                  <div class="sheet">
                    <img bind:this={sourceImage} src={`${base}/${detail.id}/pages/${page}`}
                      alt={`Original PDF page ${page}`} onload={centerHighlight} onerror={() => { imageFailed = true; }} />
                    {#if !imageFailed}
                      {#each block?.regions.filter((region) => region.page === page) ?? [] as region}
                        <span class="highlight" aria-hidden="true"
                          style:left={`${region.left * 100}%`} style:top={`${region.top * 100}%`}
                          style:width={`${(region.right - region.left) * 100}%`}
                          style:height={`${(region.bottom - region.top) * 100}%`}></span>
                      {/each}
                    {/if}
                  </div>
                {/key}
                {#if imageFailed}<p class="error" role="alert">The source page could not be rendered.</p>{/if}
              </div>
            </section>
          </div>
        {:else}
          <div class="panel pending">
            {#if detail.status === 'failed'}
              <p class="error" role="alert">{detail.error ?? 'Chapter parsing failed.'}</p>
              <button class="primary" disabled={retrying} onclick={() => detail && retry(detail.id)}>Retry parsing</button>
            {:else}
              <p>{detail.status === 'queued' ? 'Waiting for the parsing worker.' : 'Docling is extracting the chapter.'}</p>
            {/if}
          </div>
        {/if}
      {:else if selectedId && !detailError}
        <p role="status">Loading chapter…</p>
      {/if}
    </section>
  </div>
  {/if}
</main>

<style>
  .session { display: flex; gap: .5rem; }
  .sign-in { max-width: 42rem; }
  :global(*) { box-sizing: border-box; }
  :global(body) { margin: 0; color: #152824; background: #f3f6f4; font-family: system-ui, sans-serif; }
  .topbar { display: flex; justify-content: space-between; align-items: center; padding: .9rem clamp(1rem, 3vw, 3rem); background: #142c27; color: #fff; }
  .brand { font-size: 1.3rem; font-weight: 750; letter-spacing: -.045em; }
  .brand span { color: #abddbc; }
  .connection { display: flex; align-items: center; gap: .5rem; font-size: .78rem; color: #ffd2b4; }
  .connection.online { color: #bee7cc; }
  .connection i { border-radius: 50%; width: .45rem; height: .45rem; background: currentColor; }
  main { max-width: 110rem; margin: auto; padding: 1.5rem clamp(1rem, 3vw, 3rem) 2rem; }
  .heading, .chapter-header, .pane-header, .chapter-meta, .block-meta, .page-tools {
    display: flex; align-items: center; justify-content: space-between; gap: .75rem;
  }
  .heading { margin-bottom: 1.25rem; }
  h1, h2, h3, p { margin: 0; }
  h1 { font-size: clamp(1.65rem, 3vw, 2.5rem); letter-spacing: -.045em; }
  h2 { font-size: 1.05rem; }
  .chapter-header h2 { font-size: clamp(1.1rem, 2vw, 1.55rem); letter-spacing: -.025em; }
  h3 { font-size: .95rem; }
  p { line-height: 1.5; }
  button, input, select, textarea { font: inherit; }
  button, select, input, textarea { border: 1px solid #c4d3cd; border-radius: .45rem; padding: .45rem .65rem; background: white; color: inherit; }
  button { cursor: pointer; font-size: .84rem; font-weight: 600; }
  button:hover:not(:disabled) { border-color: #3e785e; }
  button:disabled { opacity: .5; cursor: default; }
  :global(:focus-visible) { outline: 2px solid #2c7d62; outline-offset: 2px; }
  .primary { color: white; background: #215843; border-color: #215843; white-space: nowrap; }
  .primary:hover:not(:disabled) { background: #174632; }
  a { color: #215843; font-size: .8rem; font-weight: 600; white-space: nowrap; }
  label { display: grid; gap: .35rem; font-weight: 600; font-size: .85rem; }
  label small { font-weight: 400; color: #4e635b; }
  textarea { resize: vertical; width: 100%; }
  .upload { display: grid; grid-template-columns: 2fr 1fr 2fr auto; gap: 1rem; align-items: end; padding: 1rem; margin-bottom: 1rem; background: #fff; border: 1px solid #ccd9d3; border-radius: .7rem; }
  .upload .error { grid-column: 1 / -1; }
  .upload input, .upload select { min-width: 0; width: 100%; }
  .workspace { display: grid; grid-template-columns: minmax(11rem, 15rem) minmax(0, 1fr); gap: 1rem; align-items: start; }
  .panel { background: #fff; border: 1px solid #ccd9d3; border-radius: .7rem; min-width: 0; }
  .library { padding: .85rem; display: grid; gap: .55rem; }
  .library > p, .block-list > p { color: #4e635b; font-size: .87rem; }
  .chapter { display: grid; gap: .55rem; text-align: left; padding: .7rem; width: 100%; }
  .chapter strong { font-size: .89rem; overflow-wrap: anywhere; }
  .chapter-meta, .muted { color: #4e635b; font-size: .78rem; }
  .status { padding: .22rem .52rem; border-radius: 1rem; background: #edf0ee; color: #375248; font-size: .73rem; font-weight: 700; }
  .status.ready { color: #185039; background: #def0e4; }
  .status.parsing, .status.queued { color: #6c4a11; background: #f8eed9; }
  .status.failed { color: #832d22; background: #fae5e1; }
  .chapter-header { padding: .2rem .1rem .8rem; }
  .chapter-header h2 { overflow-wrap: anywhere; }
  .chapter-views { display: flex; gap: .45rem; margin-bottom: .65rem; }
  .chapter-views button[aria-pressed="true"] { background: #e1eee5; border-color: #418368; }
  .viewer { display: grid; grid-template-columns: minmax(0, 4fr) minmax(0, 5fr); gap: .9rem; }
  .pane-header { min-height: 3.25rem; padding: .65rem .85rem; border-bottom: 1px solid #e0e8e3; }
  .pane-header select { font-size: .79rem; padding: .3rem; }
  .block-list { height: clamp(24rem, 69vh, 65rem); overflow: auto; display: grid; gap: .45rem; align-content: start; padding: .65rem; }
  .block { border: 1px solid #d6e0db; border-radius: .45rem; min-width: 0; }
  .active { border-color: #418368; background: #edf6ef; }
  .block-select { width: 100%; display: grid; gap: .35rem; border: 0; text-align: left; background: transparent; padding: .65rem; }
  .block-meta { color: #3c584d; font-size: .76rem; }
  .block-meta strong { text-transform: capitalize; }
  .excerpt { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; font-weight: 400; }
  .block-body { padding: 0 .65rem .65rem; display: grid; gap: .6rem; min-width: 0; }
  .block-text { white-space: pre-wrap; overflow-wrap: anywhere; font-size: .9rem; }
  .formula { font-family: ui-monospace, monospace; }
  .crop { display: block; max-width: 100%; max-height: 23rem; object-fit: contain; background: white; border: 1px solid #d6e0db; border-radius: .25rem; }
  .edit-button { justify-self: start; }
  .edit-actions { display: flex; gap: .45rem; flex-wrap: wrap; }
  .table-scroll { overflow: auto; }
  table { border-collapse: collapse; font-size: .8rem; background: white; }
  td, th { border: 1px solid #ccd9d3; padding: .35rem .45rem; text-align: left; }
  th { background: #e5ede7; }
  .page-tools, .region-links { padding: .5rem .7rem; font-size: .8rem; }
  .region-links { display: flex; gap: .4rem; align-items: center; flex-wrap: wrap; }
  .source-viewport { position: relative; height: calc(clamp(24rem, 69vh, 65rem) - 3rem); overflow: auto; background: #dce5df; padding: .65rem; border-radius: 0 0 .65rem .65rem; }
  .sheet { position: relative; background: #fff; box-shadow: 0 1px 6px #182f2830; }
  .sheet img { display: block; width: 100%; height: auto; }
  .highlight { position: absolute; pointer-events: none; border: 2px solid #d5901d; background: #ffda6460; }
  .pending { padding: 1rem; display: grid; justify-items: start; gap: .75rem; }
  .error { color: #852f23; font-size: .89rem; }
  @media (max-width: 1050px) {
    .workspace { grid-template-columns: minmax(0, 1fr); }
    .library { grid-template-columns: repeat(auto-fit, minmax(min(100%, 11rem), 1fr)); }
    .library > h2, .library > p { grid-column: 1 / -1; }
  }
  @media (max-width: 700px) {
    .upload, .viewer { grid-template-columns: minmax(0, 1fr); }
    .block-list { height: min(45vh, 26rem); }
    .source-viewport { height: 60vh; }
  }
</style>
