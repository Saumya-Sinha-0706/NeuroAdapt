<script lang="ts">
  import { onMount, tick } from 'svelte';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
  let guide = $derived(data.guide);
  let base = $derived('/api/student/' + data.token);
  let itemId = $state('');
  let message = $state('');
  let sending = $state(false);
  let submitted = $state(false);
  let failure = $state('');
  let reportForm = $state<HTMLDetailsElement>();

  let reportOpen = $state(false);
  let ready = $state(false);

  onMount(() => { ready = true; });

  async function reportItem(id: string) {
    submitted = false;
    itemId = id;
    reportOpen = true;
    await tick();
    reportForm?.scrollIntoView({ block: 'center' });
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

<header>
  <strong>NeuroAdapt</strong>
  <button type="button" disabled={!ready} onclick={() => reportItem('')}>Report a problem</button>
</header>
<main>
  <h1>{guide.title}</h1>
  <p class="version">Study guide · Version {guide.version}</p>
  {#each guide.items as item (item.id)}
    <article class={{ visual: item.kind === 'visual' }}>
      <h2>{item.heading}</h2>
      {#if item.visual}
        <img src={base + '/sources/' + item.visual + '/crop'} alt={item.heading} loading="lazy" />
      {/if}
      {#if item.kind === 'question' && item.body}
        <details><summary>Show answer</summary><p>{item.body}</p></details>
      {:else if item.body}
        <p>{item.body}</p>
      {/if}
      <div class="citations">
        {#each item.block_ids as id (id)}
          {#each guide.sources[id]?.passages ?? [] as page, index}
            <a href={base + '/sources/' + id + '/passages/' + index} target="_blank" rel="noreferrer"
              title={guide.sources[id].label}>Source p. {page}</a>
          {/each}
        {/each}
        <button type="button" class="quiet" disabled={!ready} onclick={() => reportItem(item.id)}>Report this item</button>
      </div>
    </article>
  {/each}

  <details id="report" class="report" bind:this={reportForm} bind:open={reportOpen}>
    <summary>Report a problem</summary>
    {#if submitted}
      <p role="status">Your report was sent to the teacher.</p>
      <button onclick={() => { submitted = false; itemId = ''; }}>Send another report</button>
    {:else}
      <form onsubmit={report}>
        <label>Guide item<select bind:value={itemId}>
          <option value="">Whole guide</option>
          {#each guide.items as item (item.id)}<option value={item.id}>{item.heading}</option>{/each}
        </select></label>
        <label>What needs fixing?<textarea required maxlength="2000" rows="4" bind:value={message}></textarea></label>
        <button type="submit" disabled={sending || !message.trim()}>{sending ? 'Sending…' : 'Send report'}</button>
        {#if failure}<p role="alert">{failure}</p>{/if}
      </form>
    {/if}
  </details>
</main>

<style>
  :global(body) { margin: 0; color: #182d26; background: #f3f6f1; font-family: system-ui, sans-serif; }
  header { background: #17382d; color: #fff; padding: 1rem max(1.25rem, calc((100% - 740px) / 2)); display: flex; gap: 1rem; justify-content: space-between; }
  header button { color: #fff; background: transparent; border-color: #a4c0ae; }
  main { max-width: 740px; margin: auto; padding: 1.5rem 1.25rem 3rem; }
  h1 { font-size: clamp(1.8rem, 5vw, 3rem); margin: .4rem 0; }
  .version { color: #52665a; margin-bottom: 1.5rem; }
  article, .report { margin-bottom: .9rem; padding: 1rem 1.2rem; background: white; border: 1px solid #d3dfd6; border-radius: .6rem; }
  article.visual { margin-left: min(1.5rem, 5vw); }
  h2 { font-size: 1.2rem; margin: .1rem 0 .5rem; overflow-wrap: anywhere; }
  p { line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
  img { display: block; max-width: 100%; margin: .7rem 0; }
  .citations { display: flex; gap: .5rem .8rem; flex-wrap: wrap; align-items: center; margin-top: .8rem; font-size: .85rem; }
  a, .quiet { color: #215840; }
  button, textarea, select { font: inherit; }
  button { cursor: pointer; border: 1px solid #b6cabd; border-radius: .3rem; padding: .35rem .65rem; background: #edf5ed; color: #17382d; }
  button.quiet { background: transparent; border: 0; padding: 0; text-decoration: underline; }
  summary { cursor: pointer; font-weight: 650; }
  form, label { display: grid; gap: .5rem; }
  form { margin-top: .8rem; }
  form button { justify-self: start; }
  textarea, select { width: 100%; max-width: 100%; }
</style>
