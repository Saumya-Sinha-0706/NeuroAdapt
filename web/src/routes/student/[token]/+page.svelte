<script lang="ts">
  import GuideVisual from '../../GuideVisual.svelte';
  import Practice from '../../Practice.svelte';
  import { onMount, tick } from 'svelte';
  import type { PublishedItem } from '../../../lib/publishing';
  import {
    amounts, backgrounds, defaultPreferences, fonts, preferenceKey, readerSections, readPreferences,
    sizes, spacings, speechParts
  } from '../../../lib/student-reader';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
  let guide = $derived(data.guide);
  let base = $derived('/api/student/' + data.token);
  let sections = $derived(readerSections(guide.items));
  let preferences = $state({ ...defaultPreferences });
  let sectionIndex = $state(0);
  let selectedIndex = $derived(Math.min(sectionIndex, Math.max(0, sections.length - 1)));
  let focused = $derived(preferences.amount === 'section');
  let visibleSections = $derived(focused ? sections.slice(selectedIndex, selectedIndex + 1) : sections);
  let preferenceStatus = $state('');
  let ready = $state(false);

  let speech: SpeechSynthesis | undefined;
  let speechAvailable = $state(false);
  let readingSection = $state('');
  let playback = $state<'idle' | 'playing' | 'paused'>('idle');
  let speechStatus = $state('');
  let speechRun = 0;
  let utterance: SpeechSynthesisUtterance | undefined;

  let itemId = $state('');
  let message = $state('');
  let sending = $state(false);
  let submitted = $state(false);
  let failure = $state('');
  let reportForm = $state<HTMLDetailsElement>();
  let reportOpen = $state(false);

  onMount(() => {
    try {
      preferences = readPreferences(window.localStorage);
    } catch {
      // Defaults still work when storage is blocked or the saved value is invalid.
    }
    if ('speechSynthesis' in window && typeof SpeechSynthesisUtterance === 'function') {
      speech = window.speechSynthesis;
      speechAvailable = !!speech;
    }
    ready = true;
    return () => stopReading();
  });

  function savePreferences() {
    try {
      window.localStorage.setItem(preferenceKey, JSON.stringify(preferences));
      preferenceStatus = '';
    } catch {
      preferenceStatus = 'These settings will reset when you reload.';
    }
  }

  function stopReading(status = '') {
    speechRun++;
    if (utterance && speech) {
      speech.cancel();
      if (speech.paused) speech.resume();
    }
    utterance = undefined;
    playback = 'idle';
    speechStatus = status;
  }

  async function rememberPreferences() {
    await tick();
    savePreferences();
  }

  function changeAmount() {
    stopReading();
    void rememberPreferences();
  }

  async function navigate(index: number) {
    if (index < 0 || index >= sections.length || index === selectedIndex) return;
    stopReading();
    sectionIndex = index;
    await tick();
    const heading = document.getElementById('heading-' + sections[index]?.id);
    heading?.focus({ preventScroll: true });
    heading?.scrollIntoView({ block: 'start' });
  }

  function toggleReading(id: string) {
    const engine = speech;
    if (!engine) return;
    if (readingSection === id && playback !== 'idle') {
      if (playback === 'paused') {
        engine.resume();
        playback = 'playing';
        speechStatus = 'Read-aloud resumed.';
      } else {
        engine.pause();
        playback = 'paused';
        speechStatus = 'Read-aloud paused.';
      }
      return;
    }

    stopReading();
    readingSection = id;
    const parts = Array.from(document.getElementById('section-' + id)?.querySelectorAll('[data-read]') ?? [])
      .filter(node => !node.closest('details:not([open])'))
      .flatMap(node => speechParts(node.textContent ?? ''));
    const run = speechRun;
    let position = 0;

    const speakNext = () => {
      if (run !== speechRun) return;
      const part = parts[position++];
      if (!part) {
        utterance = undefined;
        playback = 'idle';
        speechStatus = 'Read-aloud finished.';
        return;
      }
      const next = new SpeechSynthesisUtterance(part);
      next.lang = document.documentElement.lang || 'en';
      next.onend = speakNext;
      next.onerror = () => {
        if (run === speechRun) stopReading('Read-aloud is unavailable. The section text is below.');
      };
      utterance = next;
      try {
        engine.speak(next);
      } catch {
        stopReading('Read-aloud is unavailable. The section text is below.');
      }
    };

    playback = 'playing';
    speechStatus = 'Read-aloud started.';
    speakNext();
  }

  function stopFromButton(event: MouseEvent) {
    const playButton = (event.currentTarget as HTMLButtonElement).previousElementSibling;
    if (playButton instanceof HTMLElement) playButton.focus();
    stopReading('Read-aloud stopped.');
  }

  async function reportItem(id: string) {
    submitted = false;
    failure = '';
    itemId = id;
    reportOpen = true;
    await tick();
    reportForm?.querySelector('textarea')?.focus();
  }

  async function report(event: SubmitEvent) {
    event.preventDefault();
    sending = true;
    failure = '';
    try {
      const response = await fetch(base + '/reports', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ item_id: itemId || null, message })
      });
      if (!response.ok) throw new Error(response.status === 404 ? 'This student link is unavailable.' : 'The report could not be sent.');
      submitted = true;
      message = '';
      await tick();
      reportForm?.querySelector<HTMLElement>('.report-confirmation')?.focus();
    } catch (error) {
      failure = (error as Error).message;
    } finally {
      sending = false;
    }
  }
</script>

<svelte:head>
  <title>{guide.title} | NeuroAdapt</title>
  <meta name="referrer" content="no-referrer" />
</svelte:head>

{#snippet paragraphs(value: string)}
  {#each value.split(/\r?\n(?:[^\S\r\n]*\r?\n)+/u) as paragraph}
    {#if paragraph.trim()}<p class="reading-text" data-read>{paragraph}</p>{/if}
  {/each}
{/snippet}

{#snippet itemContent(item: PublishedItem)}
  {#if item.evidence}
    <GuideVisual graphic={item.graphic} evidence={item.evidence} sources={item.block_ids}
      heading={item.heading} description={item.body} />
  {:else if item.visual}
    <figure>
      <img src={base + '/sources/' + item.visual + '/crop'} alt={item.heading} loading="lazy" />
      <figcaption>
        {#if item.body.trim()}
          {@render paragraphs(item.body)}
        {:else}
          <p data-read>No caption or transcript is available for this source image.</p>
        {/if}
      </figcaption>
    </figure>
  {:else if item.kind === 'question' && item.body}
    <details class="answer"><summary>Show answer</summary>{@render paragraphs(item.body)}</details>
  {:else}
    {@render paragraphs(item.body)}
  {/if}
  <div class="citations">
    {#each item.block_ids as id (id)}
      {#each guide.sources[id]?.passages ?? [] as page, index}
        <a href={base + '/sources/' + id + '/passages/' + index} target="_blank" rel="noreferrer">
          Source p. {page}<span class="sr-only">, {guide.sources[id].label}, {item.heading} (opens in a new tab)</span>
        </a>
      {/each}
    {/each}
    <button type="button" class="quiet" disabled={!ready} onclick={() => reportItem(item.id)}>
      Report this item
    </button>
  </div>
{/snippet}

<div class="reader" data-font={preferences.font} data-size={preferences.size}
  data-spacing={preferences.spacing} data-background={preferences.background}>
  <a class="skip" href="#study-content">Skip to guide</a>
  <header class="masthead">
    <div class="frame masthead-inner">
      <strong>NeuroAdapt</strong>
      <a href="#report" onclick={(event) => { if (ready) { event.preventDefault(); void reportItem(''); } }}>
        Report a problem
      </a>
    </div>
  </header>

  <main class="frame">
    <div class="intro">
      <p class="version">Study guide · Version {guide.version}</p>
      <h1>{guide.title}</h1>
    </div>

    <div class="reader-tools">
      <details class="settings">
        <summary>Reading settings</summary>
        <fieldset disabled={!ready}>
          <legend class="sr-only">Reading settings</legend>
          <div class="preference">
            <label for="reader-font">Font</label>
            <select id="reader-font" bind:value={preferences.font} onchange={rememberPreferences}>
              {#each Object.entries(fonts) as [value, label]}<option {value}>{label}</option>{/each}
            </select>
          </div>
          <div class="preference">
            <label for="reader-size">Text size</label>
            <select id="reader-size" bind:value={preferences.size} onchange={rememberPreferences}>
              {#each Object.entries(sizes) as [value, label]}<option {value}>{label}</option>{/each}
            </select>
          </div>
          <div class="preference">
            <label for="reader-spacing">Spacing</label>
            <select id="reader-spacing" bind:value={preferences.spacing} onchange={rememberPreferences}>
              {#each Object.entries(spacings) as [value, label]}<option {value}>{label}</option>{/each}
            </select>
          </div>
          <div class="preference">
            <label for="reader-background">Background color</label>
            <select id="reader-background" bind:value={preferences.background} onchange={rememberPreferences}>
              {#each Object.entries(backgrounds) as [value, label]}<option {value}>{label}</option>{/each}
            </select>
          </div>
          <div class="preference">
            <label for="reader-amount">Amount of text</label>
            <select id="reader-amount" bind:value={preferences.amount} onchange={changeAmount}>
              {#each Object.entries(amounts) as [value, label]}<option {value}>{label}</option>{/each}
            </select>
          </div>
        </fieldset>
        <p class="settings-note">Settings are saved in this browser.</p>
        <p class="status" role="status">{preferenceStatus}</p>
      </details>

      {#if sections.length > 1}
        <details class="contents">
          <summary>Guide contents</summary>
          <nav aria-label="Guide contents">
            <ol>
              {#each sections as section, index (section.id)}
                <li>
                  <a href={'#heading-' + section.id} aria-current={focused && selectedIndex === index ? 'location' : undefined}
                    onclick={(event) => {
                      if (focused && selectedIndex !== index) {
                        event.preventDefault();
                        void navigate(index);
                      }
                    }}>{section.title}</a>
                </li>
              {/each}
            </ol>
          </nav>
        </details>
      {/if}
      {#if guide.practice_progress_id}
        <a class="practice-link" href="#practice-heading">Practice and chapter test</a>
      {/if}
    </div>

    <div id="study-content" tabindex="-1">
      {#each visibleSections as section (section.id)}
        <section class="study-section" id={'section-' + section.id} aria-labelledby={'heading-' + section.id}>
          {#if focused}<p class="progress">Section {selectedIndex + 1} of {sections.length}</p>{/if}
          <h2 id={'heading-' + section.id} tabindex="-1" data-read>{section.title}</h2>
          {#if speechAvailable}
            <div class="playback">
              <button type="button" aria-describedby={'heading-' + section.id} onclick={() => toggleReading(section.id)}>
                {readingSection === section.id && playback === 'playing' ? 'Pause read-aloud'
                  : readingSection === section.id && playback === 'paused' ? 'Resume read-aloud' : 'Read this section aloud'}
              </button>
              <button type="button" disabled={readingSection !== section.id || playback === 'idle'}
                onclick={stopFromButton}>Stop</button>
            </div>
            <p class="status" role="status">{readingSection === section.id ? speechStatus : ''}</p>
          {:else if ready && section === visibleSections[0]}
            <p class="settings-note">Read-aloud is unavailable in this browser. The guide text is below.</p>
          {/if}
          {#if section.lead}{@render itemContent(section.lead)}{/if}
          {#each section.items as item (item.id)}
            <div class="guide-item">
              {#if item.kind !== 'overview' || item.heading !== section.title}
                <h3 data-read>{item.heading}</h3>
              {/if}
              {@render itemContent(item)}
            </div>
          {/each}
        </section>
      {/each}

      {#if focused && sections.length > 1}
        <nav class="section-navigation" aria-label="Study sections">
          <button type="button" disabled={selectedIndex === 0} onclick={() => navigate(selectedIndex - 1)}>
            Previous section
          </button>
          <button type="button" disabled={selectedIndex === sections.length - 1} onclick={() => navigate(selectedIndex + 1)}>
            Next section
          </button>
        </nav>
      {/if}
    </div>

    {#if guide.practice_progress_id}
      {#key guide.practice_progress_id}<Practice {guide} {base} />{/key}
    {/if}

    <details id="report" class="report" bind:this={reportForm} bind:open={reportOpen}>
      <summary>Report a problem</summary>
      {#if submitted}
        <p class="report-confirmation" tabindex="-1">Your report was sent to the teacher.</p>
        <button onclick={async () => {
          submitted = false; itemId = '';
          await tick();
          reportForm?.querySelector('select')?.focus();
        }}>Send another report</button>
      {:else}
        <form onsubmit={report}>
          <label>Guide item<select bind:value={itemId}>
            <option value="">Whole guide</option>
            {#each guide.items as item (item.id)}<option value={item.id}>{item.heading}</option>{/each}
          </select></label>
          <label>What needs fixing?<textarea required maxlength="2000" rows="4" bind:value={message}></textarea></label>
          <button type="submit" disabled={!ready || sending || !message.trim()}>{sending ? 'Sending…' : 'Send report'}</button>
          {#if failure}<p role="alert">{failure}</p>{/if}
        </form>
      {/if}
    </details>
  </main>
</div>

<style>
  :global(body) { margin: 0; }
  .reader {
    --background: #eff3ef;
    --surface: #fff;
    --text: #172c25;
    --muted: #405b50;
    --accent: #17583e;
    --line: #839a8c;
    --control: #e8f0eb;
    --focus: #175cc1;
    --spacing: 1.6;
    background: var(--background);
    color: var(--text);
    font: 1rem / var(--spacing) system-ui, sans-serif;
    min-height: 100vh;
    overflow-wrap: anywhere;
  }
  .reader[data-background='cream'] {
    --background: #f1e7cf;
    --surface: #fff6df;
    --text: #382a19;
    --muted: #5c4a31;
    --accent: #655016;
    --line: #938159;
    --control: #f6eccc;
    --focus: #164ea0;
  }
  .reader[data-background='dark'] {
    color-scheme: dark;
    --background: #131e1a;
    --surface: #1d2b25;
    --text: #f0f6ef;
    --muted: #c1d6cb;
    --accent: #acdfc6;
    --line: #849e90;
    --control: #2b4036;
    --focus: #ffdb86;
  }
  .reader[data-font='serif'] { font-family: Georgia, 'Times New Roman', serif; }
  .reader[data-font='mono'] { font-family: 'Courier New', monospace; }
  .reader[data-size='large'] { font-size: 1.25rem; }
  .reader[data-size='larger'] { font-size: 1.5rem; }
  .reader[data-spacing='relaxed'] { --spacing: 1.85; letter-spacing: .015em; word-spacing: .04em; }
  .reader[data-spacing='wide'] { --spacing: 2.1; letter-spacing: .03em; word-spacing: .08em; }
  .frame { box-sizing: border-box; width: min(100%, 54rem); margin-inline: auto; padding-inline: clamp(1rem, 4vw, 2rem); }
  .masthead { background: #16392d; color: #fff; }
  .masthead-inner { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: .3em 1em; padding-block: .65rem; }
  .masthead a { color: inherit; }
  .masthead :focus-visible { outline-color: #ffdb86; }
  main { padding-block: clamp(1.3rem, 4vw, 2.6rem) 3rem; }
  .intro { margin-bottom: 1.2em; }
  h1, h2, h3 { line-height: 1.25; }
  h1 { font-size: 2em; margin: .18em 0 0; }
  h2 { font-size: 1.5em; margin: 0 0 .36em; scroll-margin-top: 1rem; }
  h3 { font-size: 1.16em; margin: 0 0 .4em; }
  p { margin: .65em 0; }
  .version, .progress, .settings-note, .status, figcaption { color: var(--muted); }
  .version, .progress { font-size: .88em; margin: 0 0 .4em; }
  .reader-tools { display: grid; gap: .55rem; margin-bottom: 1.1rem; }
  .practice-link { justify-self: start; display: inline-flex; align-items: center; min-height: 2.5rem; }
  .settings, .contents, .study-section, .report {
    background: var(--surface); border: 1px solid var(--line); border-radius: .65rem;
    padding: .7em clamp(.85rem, 3.5vw, 1.5rem);
  }
  .contents ol { padding-inline-start: 1.5em; margin-block: .5em; }
  .contents li { margin-block: .2em; }
  .contents a[aria-current] { font-weight: 700; }
  .study-section { margin-bottom: 1rem; padding-block: 1.15em; }
  .guide-item + .guide-item, .citations + .guide-item {
    border-top: 1px solid var(--line); margin-top: 1em; padding-top: 1em;
  }
  .reading-text { white-space: pre-wrap; }
  figure { margin: .7em 0; }
  figcaption { margin-top: .5em; }
  img { display: block; max-width: 100%; height: auto; }
  .citations, .playback, .section-navigation {
    display: flex; flex-wrap: wrap; gap: .35em .8em; align-items: center;
  }
  .citations { margin-top: .8em; font-size: .9em; }
  .citations a { display: inline-flex; align-items: center; min-height: 2rem; }
  .playback { margin: .65em 0; font-size: .9em; }
  .status:empty { margin: 0; }
  .section-navigation { margin-bottom: 1.2em; }
  a, button.quiet { color: var(--accent); text-underline-offset: .17em; }
  summary { cursor: pointer; font-weight: 650; min-height: 1.75rem; }
  button, select, textarea {
    color: var(--text); font: inherit; box-sizing: border-box;
    background: var(--control); border: 1px solid var(--line); border-radius: .35rem; padding: .35em .6em;
  }
  button { cursor: pointer; min-height: 2.5rem; max-width: 100%; text-align: start; }
  button:disabled { opacity: .65; cursor: default; }
  button.quiet { background: transparent; border-color: transparent; padding-inline: 0; text-decoration: underline; }
  fieldset { padding: 0; margin: .7em 0 0; border: 0; min-width: 0; }
  form, .preference, form label { display: grid; gap: .55em; }
  fieldset { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr)); gap: .75em; }
  label { min-width: 0; }
  select, textarea { width: 100%; min-width: 0; }
  form { margin-top: .75em; }
  form button { justify-self: start; }
  .answer { margin-block: .5em; }
  :is(a, button, select, summary, textarea, [tabindex]):focus-visible,
  :is(h2, .report-confirmation):focus { outline: .16rem solid var(--focus); outline-offset: .21rem; }
  .skip { position: absolute; z-index: 1; inset: .5rem auto auto .5rem; background: var(--surface); padding: .45em .8em; }
  .skip:not(:focus), .sr-only {
    position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden;
    clip-path: inset(50%); white-space: nowrap; border: 0;
  }
</style>
