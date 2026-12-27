<script lang="ts">
  import { onMount, tick } from 'svelte';
  import type { PracticeFeedback, PublishedItem, StudentGuide } from '../lib/publishing';

  let { guide, base }: { guide: StudentGuide; base: string } = $props();

  type Attempt = { index: number; response: string; checked: boolean; finished: boolean; timed: boolean; seconds: number };
  const newAttempt = (): Attempt => ({ index: 0, response: '', checked: false, finished: false, timed: false, seconds: 0 });
  const test = 'chapter-test';
  let sets = $derived(guide.items.filter(item => item.kind === 'chunk').map(chunk => ({
    id: chunk.id, title: chunk.heading, items: guide.items.filter(item => item.parent === chunk.id && item.practice)
  })).filter(set => set.items.length));
  let byId = $derived(new Map(guide.items.map(item => [item.id, item])));
  let testItems = $derived((guide.chapter_test ?? []).flatMap(id => {
    const item = byId.get(id);
    return item?.practice ? [item] : [];
  }));
  let active = $state('');
  let attempts = $state<Record<string, Attempt>>({});
  let current = $derived(attempts[active]);
  let set = $derived(sets.find(entry => entry.id === active));
  let questions = $derived(active === test ? testItems : set?.items ?? []);
  let question = $derived<PublishedItem | undefined>(questions[current?.index ?? 0]);
  let storageKey = $derived('neuroadapt:practice:' + guide.practice_progress_id);
  let feedback = $state<PracticeFeedback>();
  let busy = $state(false);
  let ready = $state(false);
  let feedbackError = $state('');
  let storageError = $state(false);
  let heading = $state<HTMLElement>();
  let feedbackHeading = $state<HTMLElement>();
  let request: AbortController | undefined;

  onMount(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) ?? 'null');
      if (saved) {
        for (const entry of [...sets, { id: test, items: testItems }]) {
          const value = saved.attempts?.[entry.id];
          if (!value || !Number.isInteger(value.index) || value.index < 0 || value.index >= entry.items.length) continue;
          const options = entry.items[value.index].practice?.options ?? [];
          const response = typeof value.response === 'string' && (!options.length || options.includes(value.response))
            ? value.response.slice(0, 2000) : '';
          attempts[entry.id] = {
            index: value.index, response, checked: value.checked === true && !!response.trim(),
            finished: value.finished === true && value.index === entry.items.length - 1,
            timed: value.timed === true, seconds: Number.isSafeInteger(value.seconds) && value.seconds >= 0 ? value.seconds : 0
          };
        }
        if (typeof saved.active === 'string' && Object.hasOwn(attempts, saved.active)) active = saved.active;
      }
    } catch {
      storageError = true;
    }
    ready = true;
    if (current?.checked && !current.finished) void check(false);
    const timer = window.setInterval(() => {
      if (current?.timed && !current.finished && !document.hidden) {
        current.seconds++;
        save();
      }
    }, 1000);
    return () => {
      window.clearInterval(timer);
      request?.abort();
    };
  });

  function save() {
    try {
      localStorage.setItem(storageKey, JSON.stringify({ active, attempts }));
      storageError = false;
    } catch {
      storageError = true;
    }
  }

  async function focusHeading() {
    await tick();
    heading?.focus();
  }

  function clearFeedback() {
    request?.abort();
    request = undefined;
    busy = false;
    feedback = undefined;
    feedbackError = '';
  }

  function selectSet(id: string) {
    clearFeedback();
    active = id;
    if (id && (!attempts[id] || attempts[id].finished)) attempts[id] = newAttempt();
    save();
    void focusHeading();
    if (current?.checked) void check(false);
  }

  function respond(value: string) {
    if (!current) return;
    current.response = value;
    save();
  }

  async function check(focus = true) {
    if (!question || !current?.response.trim() || busy) return;
    const controller = new AbortController();
    request = controller;
    const attempt = current;
    busy = true;
    feedbackError = '';
    try {
      const response = await fetch(base + '/practice/' + question.id + '/feedback', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ response: attempt.response }), signal: controller.signal
      });
      if (!response.ok) throw new Error('Feedback is temporarily unavailable. Try again.');
      const result: PracticeFeedback = await response.json();
      if (controller.signal.aborted) return;
      feedback = result;
      attempt.checked = true;
      save();
      if (focus) {
        await tick();
        feedbackHeading?.focus();
      }
    } catch {
      if (!controller.signal.aborted) feedbackError = 'Feedback is temporarily unavailable. Try again.';
    } finally {
      if (request === controller) {
        request = undefined;
        busy = false;
      }
    }
  }

  function advance() {
    if (!current || !feedback) return;
    if (current.index + 1 === questions.length) {
      current.finished = true;
    } else {
      current.index++;
      current.checked = false;
      current.response = '';
    }
    clearFeedback();
    save();
    void focusHeading();
  }

  function toggleTimer() {
    if (!current) return;
    current.timed = !current.timed;
    save();
  }
</script>

<section class="practice" aria-labelledby="practice-heading">
  <h2 id="practice-heading" tabindex="-1" bind:this={heading}>
    {active === test ? 'Chapter test' : set?.title ?? 'Practice'}
  </h2>
  {#if !active || !current}
    <div class="sets">
      <button type="button" disabled={!ready} onclick={() => selectSet(test)}>
        {attempts[test] && !attempts[test].finished ? 'Resume chapter test' : 'Start chapter test'}
      </button>
      <details>
        <summary>Practice by section</summary>
        <ul>
          {#each sets as entry (entry.id)}
            <li><button type="button" disabled={!ready} onclick={() => selectSet(entry.id)}>
              {attempts[entry.id] && !attempts[entry.id].finished ? 'Resume' : 'Practice'} {entry.title}
            </button></li>
          {/each}
        </ul>
      </details>
    </div>
  {:else}
    <div class="controls">
      <button type="button" onclick={() => selectSet('')}>Back to practice</button>
      {#if !current.finished}
        <label><input type="checkbox" checked={current.timed} onchange={toggleTimer} /> Show timer</label>
        {#if current.timed}
          <span aria-label="Elapsed time">{Math.floor(current.seconds / 60)}:{String(current.seconds % 60).padStart(2, '0')}</span>
        {/if}
      {/if}
    </div>
    {#if current.finished}
      <p role="status">{active === test ? 'Chapter test complete.' : 'Section practice complete.'}</p>
      <button type="button" onclick={() => selectSet(active)}>Start again</button>
    {:else if question?.practice}
      <p class="position">Question {current.index + 1} of {questions.length}
        {#if active === test && question.parent} · {byId.get(question.parent)?.heading}{/if}
      </p>
      <form onsubmit={(event) => { event.preventDefault(); void check(); }}>
        <fieldset disabled={busy || current.checked}>
          <legend>{question.heading.replace('____', '[blank]')}</legend>
          {#if question.practice.options.length}
            {#each question.practice.options as option (option)}
              <label class="option">
                <input type="radio" name="practice-option" value={option} checked={current.response === option}
                  onchange={() => respond(option)} /> {option}
              </label>
            {/each}
          {:else}
            <label for="practice-response">Your response</label>
            <textarea id="practice-response" rows="4" maxlength="2000" value={current.response}
              oninput={(event) => respond(event.currentTarget.value)}></textarea>
          {/if}
        </fieldset>
        {#if !feedback}
          <button type="submit" disabled={busy || !current.response.trim()}>
            {question.practice.options.length ? 'Check answer' : 'Compare with model answer'}
          </button>
        {/if}
      </form>
      {#if busy}<p role="status">Loading feedback…</p>{/if}
      {#if feedbackError}<p role="alert">{feedbackError}</p>{/if}
      {#if feedback}
        <div class="feedback">
          <h3 tabindex="-1" bind:this={feedbackHeading}>
            {feedback.correct === true ? 'That matches the source.'
              : feedback.correct === false ? 'Here’s the answer from the source.' : 'Compare your response'}
          </h3>
          {#if feedback.correct === null}<p class="response"><strong>Your response</strong> {current.response}</p>{/if}
          <p><strong>{feedback.correct === null ? 'Model answer' : 'Answer'}</strong> {feedback.answer}</p>
          <p>{feedback.explanation}</p>
          <a href={base + '/sources/' + feedback.evidence.block_id + '/passages/' + feedback.evidence.passage}
            target="_blank" rel="noreferrer">Open source passage · p. {feedback.evidence.page} (new tab)</a>
        </div>
        <button type="button" onclick={advance}>{current.index + 1 === questions.length ? 'Finish' : 'Next question'}</button>
      {/if}
    {/if}
  {/if}
  {#if storageError}<p role="status">Progress may reset when you close this page.</p>{/if}
</section>

<style>
  .practice { background: var(--surface); border: 1px solid var(--line); border-radius: .65rem; padding: 1em; margin-bottom: 1rem; }
  h2, h3 { line-height: 1.25; margin: 0 0 .4em; }
  .sets, .controls { display: flex; flex-wrap: wrap; align-items: center; gap: .5em 1em; }
  summary { cursor: pointer; font-weight: 650; }
  ul { margin-block: .45em; padding-inline-start: 1.3em; }
  li { margin-block: .35em; }
  form { display: grid; gap: .75em; justify-items: start; }
  fieldset { border: 0; padding: 0; margin: 0; min-inline-size: 0; width: 100%; }
  legend { font-weight: 650; padding: 0; margin-bottom: .65em; }
  .option { display: flex; align-items: baseline; gap: .4em; min-height: 2.5rem; }
  input { margin-inline-start: .1em; accent-color: var(--accent); }
  textarea { display: block; width: 100%; resize: vertical; }
  button, textarea { box-sizing: border-box; color: var(--text); font: inherit; background: var(--control);
    border: 1px solid var(--line); border-radius: .35rem; padding: .35em .65em; }
  button { min-height: 2.5rem; cursor: pointer; text-align: start; max-width: 100%; }
  button:disabled { opacity: .65; cursor: default; }
  .position { color: var(--muted); font-size: .92em; }
  .feedback { border-inline-start: .2rem solid var(--accent); margin-block: 1em; padding-inline-start: .8em; }
  .response { white-space: pre-wrap; }
  a { color: var(--accent); }
  :is(h2,h3):focus, :is(button, textarea, input, summary, a):focus-visible {
    outline: .16rem solid var(--focus); outline-offset: .21rem;
  }
</style>
