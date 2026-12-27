<script lang="ts">
  import 'katex/dist/katex.min.css';
  import { renderGraphic, validGraphic, type Graphic, type Evidence } from '../lib/guide-visuals';

  let { graphic, evidence, sources, heading, description }: {
    graphic?: Graphic | null;
    evidence: Evidence;
    sources: string[];
    heading: string;
    description: string;
  } = $props();

  const valid = $derived(graphic && validGraphic(graphic, evidence, sources) ? graphic : null);
  let artwork = $state.raw<{ graphic: Graphic; svg: string }>();
  const image = $derived(artwork?.graphic === valid ? artwork?.svg : undefined);

  $effect(() => {
    if (!valid || valid.kind === 'table') return;
    const current = valid;
    let active = true;
    void renderGraphic(current).then(svg => {
      if (active) artwork = { graphic: current, svg };
    }).catch(() => {
      if (active) artwork = undefined;
    });
    return () => { active = false; };
  });
</script>

{#snippet textVersion()}
  {#each description.split(/\r?\n(?:[^\S\r\n]*\r?\n)+/u) as paragraph}
    {#if paragraph.trim()}<p data-read>{paragraph}</p>{/if}
  {/each}
{/snippet}

<figure class="generated-visual">
  {#if valid?.kind === 'table'}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex (Keyboard users can scroll wide tables.) -->
    <div class="art" role="region" aria-label={heading} tabindex="0">
      <table>
        <caption class="sr-only">{heading}</caption>
        <thead>
          <tr>{#each valid.columns as column}<th scope="col">{column.text}</th>{/each}</tr>
        </thead>
        <tbody>
          {#each valid.rows as row}
            <tr>
              <th scope="row">{row[0].text}</th>
              {#each row.slice(1) as cell}<td>{cell.text}</td>{/each}
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
    <figcaption class="sr-only" aria-hidden="true">{@render textVersion()}</figcaption>
  {:else}
    {#if image}
      <!-- svelte-ignore a11y_no_noninteractive_tabindex (Keyboard users can scroll wide diagrams.) -->
      <div class={['art', valid?.kind]} role="region" aria-label={heading} tabindex="0">
        <div aria-hidden={valid?.kind === 'formula' ? undefined : 'true'}>{@html image}</div>
      </div>
    {/if}
    <figcaption>{@render textVersion()}</figcaption>
  {/if}
</figure>

<style>
  .generated-visual { margin: .6em 0; min-width: 0; }
  .art { max-width: 100%; overflow-x: auto; padding: .18em; }
  .art:focus-visible { outline: 2px solid currentColor; outline-offset: -2px; }
  .timeline, .flowchart { background: white; color: #172330; }
  .timeline :global(svg) { min-width: 26rem; }
  table { width: 100%; border-collapse: collapse; text-align: start; }
  th, td { border: 1px solid currentColor; padding: .4em; text-align: start; vertical-align: top; }
  td { overflow-wrap: anywhere; }
  p { white-space: pre-wrap; overflow-wrap: anywhere; margin: .6em 0; }
  .sr-only {
    position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
    overflow: hidden; clip-path: inset(50%); white-space: nowrap;
  }
</style>
