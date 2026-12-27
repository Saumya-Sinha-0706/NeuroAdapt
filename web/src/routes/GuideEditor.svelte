<script lang="ts">
  import { tick } from 'svelte';
  import type { Draft, ReviewItem, StudentLink } from '../lib/publishing';
  import StudyGuide, { type Guide, type ReviewFlag } from './StudyGuide.svelte';
  import GuideVisual from './GuideVisual.svelte';

  let { guide, draft, base, sourceId, visualSources, onChange, onSource, onReview, onPublished }: {
    guide: Guide; draft: Draft; base: string; sourceId: string;
    visualSources: { id: string; page_number: number; source_label: string; text: string }[];
    onChange: (draft: Draft) => void; onSource: (id: string) => void;
    onReview: (flag: string, resolved: boolean) => Promise<void>;
    onPublished: (link: StudentLink) => Promise<void>;
  } = $props();

  let selected = $state('');
  let item = $derived(draft.items.find((entry) => entry.id === selected) ?? draft.items[0]);
  let heading = $state('');
  let body = $state('');
  let visualId = $state('');
  let showGraphic = $state(false);
  let practiceAnswer = $state('');
  let practiceExplanation = $state('');
  let practiceOptions = $state<string[]>([]);
  let busy = $state(false);
  let adding = $state(false);
  let question = $state('');
  let answer = $state('');
  let failure = $state('');
  let notice = $state('');
  let form = $state<HTMLElement>();
  let pending = $derived(draft.items.filter((entry) => entry.approved_version !== entry.version).length);
  let practiceItems = $derived(draft.items.filter((entry) => entry.practice));
  let flagged = $derived(practiceItems.filter((entry) =>
    entry.practice?.flags.length && entry.approved_version !== entry.version));

  let dirty = $derived(!!item &&
    (heading.trim() !== item.heading || body.trim() !== item.body || visualId !== (item.visual ?? '') ||
      showGraphic !== !!item.show_graphic || (!!item.practice && (
        practiceAnswer.trim() !== item.practice.answer || practiceExplanation.trim() !== item.practice.explanation ||
        practiceOptions.some((option, index) => option.trim() !== item.practice?.options[index])
      ))));
  let invalidPractice = $derived(!!item?.practice && (!practiceAnswer.trim() || !practiceExplanation.trim() ||
    (practiceOptions.length > 0 && (!practiceOptions.includes(practiceAnswer) || practiceOptions.some(option => !option.trim())))));
  const labels = {
    overview: 'Overview', term: 'Key term', chunk: 'Teaching chunk', visual: 'Visual',
    question: 'Question', practice: 'Practice question'
  };

  $effect(() => {
    heading = item?.heading ?? '';
    body = item?.body ?? '';
    visualId = item?.visual ?? '';
    showGraphic = !!item?.show_graphic;
    practiceAnswer = item?.practice?.answer ?? '';
    practiceExplanation = item?.practice?.explanation ?? '';
    practiceOptions = [...(item?.practice?.options ?? [])];
  });

  function editOption(index: number, value: string) {
    if (practiceAnswer === practiceOptions[index]) practiceAnswer = value;
    practiceOptions[index] = value;
  }

  function choose(entry: ReviewItem, source = entry.block_ids[0]) {
    adding = false;
    selected = entry.id;
    onSource(source);
  }

  async function jump(flag: ReviewFlag) {
    const [section, index, part, offset] = flag.location.split('/');
    const itemId = `${section}_${index}`;
    const visualId = `${itemId}_source_${offset}`;
    const source = flag.passages[0]?.block_id;
    const target = (part === 'source' && draft.items.find((entry) => entry.id === visualId)) ||
      draft.items.find((entry) => entry.id === itemId) ||
      draft.items.find((entry) => source && entry.block_ids.includes(source));
    if (target) {
      choose(target, source);
      await tick();
      form?.querySelector('input')?.focus();
    } else if (source) {
      onSource(source);
    }
  }

  async function request(path: string, payload: object, method = 'POST') {
    const response = await fetch(base + '/editor' + path, {
      method, headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Check the item fields and try again.');
    return result;
  }

  async function run(action: () => Promise<void>) {
    busy = true;
    notice = '';
    failure = '';
    try {
      await action();
    } catch (error) {
      failure = (error as Error).message;
    } finally {
      busy = false;
    }
  }
</script>

<section class="editor" bind:this={form} aria-label="Guide item editor">
  <div class="toolbar">
    <h4>Item review</h4>
    <span>{draft.items.length - pending} of {draft.items.length} approved</span>
  </div>
  {#if !practiceItems.length}
    <button type="button" disabled={busy || dirty} onclick={() => run(async () => {
      const updated: Draft = await request('/practice', { version: draft.version });
      onChange(updated);
      const first = updated.items.find((entry) => entry.practice?.flags.length)
        ?? updated.items.find((entry) => entry.practice);
      if (first) choose(first);
      notice = 'Practice questions and the chapter test are ready for review.';
    })}>Generate practice and chapter test</button>
  {:else}
    <div class="actions">
      {#if flagged.length}
        <button type="button" disabled={busy || dirty} onclick={() => {
          const index = flagged.findIndex((entry) => entry.id === item?.id);
          choose(flagged[(index + 1) % flagged.length]);
        }}>Review flagged practice ({flagged.length})</button>
      {/if}
      <button type="button" disabled={busy || dirty} onclick={() => run(async () => {
        const updated: Draft = await request('/practice/review', { version: draft.version });
        onChange(updated);
        const next = updated.items.find((entry) => entry.practice?.flags.length && entry.approved_version !== entry.version);
        if (next) choose(next);
        notice = 'Independent model review complete.';
      })}>Run practice model review</button>
    </div>
  {/if}
  {#if item}
    <label>Guide item
      <select value={item.id} disabled={busy} onchange={(event) => {
        const next = draft.items.find((entry) => entry.id === event.currentTarget.value);
        if (next) choose(next);
      }}>
        {#each draft.items as entry (entry.id)}
          <option value={entry.id}>{labels[entry.kind]} · {entry.heading}{entry.approved_version === entry.version ? ' ✓' : ''}</option>
        {/each}
      </select>
    </label>
    {#if !adding}
      <p class="status">{item.approved_version === item.version ? 'Approved' : 'Needs review'}</p>
      {#if item.practice}
        <p><strong>{draft.items.find((entry) => entry.id === item.parent)?.heading}</strong>
          · {item.practice.options.length ? 'Multiple choice' : 'Short answer'}</p>
        <p>{item.practice.review.method === 'model' ? 'Independent model review'
          : item.practice.review.method === 'source' ? 'Independent source check · review model unconfigured'
          : 'Edited after independent review'}
          {#if item.practice.review.answer} · Answer: {item.practice.review.answer}{/if}</p>
        {#if item.practice.flags.length}
          <ul aria-label="Practice review flags">
            {#each item.practice.flags as flag}<li>{flag}</li>{/each}
          </ul>
        {/if}
        <p><strong>Supporting fact</strong> {item.practice.evidence.fact}</p>
        <p><strong>Source passage · p. {item.practice.evidence.page}</strong> {item.practice.evidence.sentence}</p>
      {/if}
      {#if item.evidence}
        <GuideVisual graphic={showGraphic ? item.graphic : null} evidence={item.evidence}
          sources={item.block_ids} {heading} description={body} />
        {#if item.graphic}
          <label class="graphic-option"><input type="checkbox" bind:checked={showGraphic} disabled={busy} /> Show graphic to students</label>
        {/if}
      {:else if item.visual}
        <img src={base + '/blocks/' + item.visual + '/crop'} alt={item.heading} />
      {/if}
      <label>{item.kind === 'question' || item.practice ? 'Question' : item.visual ? 'Image description' : 'Heading'}
        <input bind:value={heading} maxlength="200" disabled={busy} />
      </label>
      {#if item.practice}
        {#each practiceOptions as option, index (index)}
          <label>Option {index + 1}<input value={option} maxlength="220"
            oninput={(event) => editOption(index, event.currentTarget.value)} /></label>
        {/each}
        <label>Model answer
          {#if practiceOptions.length}
            <select bind:value={practiceAnswer}>
              {#each practiceOptions as option, index (index)}<option value={option}>{option}</option>{/each}
            </select>
          {:else}
            <input bind:value={practiceAnswer} maxlength="220" />
          {/if}
        </label>
        <label>Explanation<textarea bind:value={practiceExplanation} maxlength="850" rows="3"></textarea></label>
      {:else}
        <label>{item.kind === 'question' ? 'Answer or explanation (optional)' : item.evidence ? 'Text description' : item.visual ? 'Caption' : 'Content'}
          <textarea bind:value={body} rows="7" maxlength="50000" disabled={busy}
            aria-describedby={item.visual ? 'visual-caption-help' : undefined}></textarea>
        </label>
      {/if}
      {#if item.visual}
        <p class="status" id="visual-caption-help">Include the labels, values, or equation steps students need to understand the image. The reader displays and reads this caption aloud.</p>
      {/if}
      <div class="actions sources">
        {#each item.block_ids as id, index (id)}
          <button type="button" onclick={() => onSource(id)} aria-pressed={sourceId === id}>View source {index + 1}</button>
        {/each}
      </div>
      <div class="actions">
        <button type="button" disabled={busy || !dirty || !heading.trim() || invalidPractice || (!!item.evidence && !body.trim())} onclick={() => run(async () => {
          onChange(await request('/items/' + item.id, {
            version: item.version, heading, body, visual_id: visualId || null,
            show_graphic: item.graphic ? showGraphic : undefined,
            practice: item.practice ? { answer: practiceAnswer, explanation: practiceExplanation, options: practiceOptions } : undefined
          }, 'PATCH'));
          notice = 'Saved. Review and approve the updated item.';
        })}>Save edit</button>
        <button type="button" disabled={busy || dirty || item.approved_version === item.version}
          onclick={() => run(async () => {
            onChange(await request('/items/' + item.id + '/approval', { version: item.version }));
            notice = 'Item approved.';
          })}>Approve item</button>
        <button type="button" disabled={busy || dirty || !pending} onclick={() => {
          const index = draft.items.indexOf(item);
          const next = [...draft.items.slice(index + 1), ...draft.items.slice(0, index + 1)]
            .find((entry) => entry.version !== entry.approved_version);
          if (next) choose(next);
        }}>Next item to review</button>
      </div>
    {/if}
  {/if}
  {#if adding}
    <form onsubmit={(event) => {
      event.preventDefault();
      void run(async () => {
        const updated: Draft = await request('/questions', {
          version: draft.version, heading: question, body: answer, block_id: sourceId
        });
        onChange(updated);
        selected = updated.items.at(-1)?.id ?? '';
        adding = false;
        question = answer = '';
        notice = 'Question added for review.';
      });
    }}>
      <label>Question<input bind:value={question} maxlength="200" required /></label>
      <label>Answer or explanation (optional)<textarea bind:value={answer} rows="4" maxlength="50000"></textarea></label>
      <p>Uses the passage selected in the source viewer.</p>
      <div class="actions">
        <button type="submit" disabled={busy || !sourceId || !question.trim()}>Add question for review</button>
        <button type="button" disabled={busy} onclick={() => { adding = false; }}>Cancel</button>
      </div>
    </form>
  {:else}
    <button type="button" disabled={busy || dirty} onclick={() => { adding = true; }}>Add a question</button>
  {/if}
  <div class="publish">
    <button type="button" class="primary" disabled={busy || dirty || adding || pending > 0 || !!draft.publication_id}
      onclick={() => run(async () => {
        const published = await request('/publish', { version: draft.version });
        onChange(published.draft);
        notice = `Published version ${published.version}.`;
        await onPublished(published.link);
      })}>Publish approved guide</button>
    {#if draft.publication_id}<p>This draft is published. Edit an item to prepare the next version.</p>
    {:else if pending}<p>{pending} items to approve</p>{/if}
  </div>
  {#if failure}<p class="error" role="alert">{failure}</p>{/if}
  {#if notice}<p role="status">{notice}</p>{/if}
</section>
<StudyGuide {guide} {onSource} {onReview} onJump={jump} {busy} />

<style>
  .editor { display: grid; gap: .6rem; padding: .75rem; margin-bottom: .75rem; border: 1px solid #cbdcd0; border-radius: .45rem; }
  .toolbar, .actions { display: flex; flex-wrap: wrap; gap: .35rem; align-items: center; }
  .toolbar { justify-content: space-between; }
  h4, p { margin: 0; }
  p, .toolbar span { font-size: .83rem; }
  .status { color: #466358; font-weight: 650; }
  label, form { display: grid; gap: .3rem; min-width: 0; font-size: .87rem; }
  input, select, textarea { width: 100%; min-width: 0; box-sizing: border-box; padding: .4rem; border: 1px solid #b9ccc0; border-radius: .3rem; font: inherit; }
  .graphic-option { display: flex; align-items: center; gap: .4rem; }
  .graphic-option input { width: auto; }
  img { max-width: 100%; max-height: 20rem; object-fit: contain; }
  button { justify-self: start; padding: .34rem .54rem; cursor: pointer; font: inherit; font-size: .8rem; color: #215843; background: #edf6ef; border: 1px solid #bad0c1; border-radius: .3rem; }
  button[aria-pressed='true'] { border-color: #387555; }
  button:disabled { opacity: .55; cursor: default; }
  .primary { background: #205a42; color: white; }
  .publish { border-top: 1px solid #d6e0db; padding-top: .65rem; }
  .publish p { margin-top: .35rem; }
  .error { color: #852f23; }
</style>
