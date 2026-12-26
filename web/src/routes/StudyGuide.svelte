<script lang="ts" module>
  type CitedText = { text: string; fact_ids: string[] };
  type Fact = { id: string; kind: string; text: string; block_ids: string[]; teacher_text: string | null };
  type Source = { block_id: string; page_number: number; has_crop: boolean };
  export type Guide = {
    revision: string;
    generation_version: string;
    preview: CitedText[];
    glossary: { term: string; text: string; block_ids: string[]; example: CitedText | null }[];
    chunks: { heading: string; points: CitedText[]; block_ids: string[]; exact_items: Fact[] }[];
    facts: Fact[];
    sources: Source[];
  };
</script>

<script lang="ts">
  let { guide, base, onSource }: {
    guide: Guide; base: string; onSource: (id: string) => void;
  } = $props();
  const sources = $derived(new Map(guide.sources.map((source) => [source.block_id, source])));
  const facts = $derived(new Map(guide.facts.map((fact) => [fact.id, fact])));

  function blockIds(point: CitedText) {
    return point.fact_ids.flatMap((id) => facts.get(id)?.block_ids ?? []);
  }
</script>

{#snippet citations(ids: string[])}
  <span class="citations">
    {#each [...new Set(ids)] as id, index (id)}
      {const source = $derived(sources.get(id))}
      {#if source}
        <button type="button" onclick={() => onSource(id)}
          aria-label={`Open source ${index + 1} on PDF page ${source.page_number}`}>
          p. {source.page_number}
        </button>
      {/if}
    {/each}
  </span>
{/snippet}

<div class="guide">
  <section>
    <h4>Big idea</h4>
    {#each guide.preview as point}
      <p>{point.text} {@render citations(blockIds(point))}</p>
    {/each}
  </section>
  {#if guide.glossary.length}
    <section>
      <h4>Key terms</h4>
      {#each guide.glossary as entry (entry.term)}
        <details>
          <summary>{entry.term}</summary>
          <p>{entry.text} {@render citations(entry.block_ids)}</p>
          {#if entry.example}
            <p><strong>In context</strong> {entry.example.text} {@render citations(blockIds(entry.example))}</p>
          {/if}
        </details>
      {/each}
    </section>
  {/if}
  {#each guide.chunks as chunk}
    <section class="chunk">
      <h4>{chunk.heading}</h4>
      {#each chunk.points as point}
        <p>{point.text} {@render citations(blockIds(point))}</p>
      {/each}
      {#each chunk.exact_items as item (item.id)}
        {const source = $derived(sources.get(item.block_ids[0]))}
        {#if source?.has_crop && item.kind !== 'quotation'}
          <figure>
            <img src={`${base}/blocks/${source.block_id}/crop`} loading="lazy"
              alt={`Original ${item.kind === 'formula' ? 'equation' : 'figure'} from PDF page ${source.page_number}`} />
            {#if item.kind === 'figure' && item.text}<figcaption>{item.text}</figcaption>{/if}
          </figure>
        {:else if item.text}
          <p class="exact">{item.text}</p>
        {/if}
        {#if item.teacher_text}
          <p class="exact"><strong>Teacher correction</strong> {item.teacher_text} {@render citations(item.block_ids)}</p>
        {/if}
      {/each}
      <div class="chunk-sources">Sources {@render citations(chunk.block_ids)}</div>
    </section>
  {/each}
</div>

<style>
  .guide { display: grid; gap: .8rem; }
  section { padding: .75rem; border: 1px solid #d6e0db; border-radius: .45rem; min-width: 0; }
  h4 { margin: 0 0 .45rem; font-size: .95rem; }
  p, figcaption { margin: .4rem 0; line-height: 1.5; font-size: .88rem; overflow-wrap: anywhere; }
  .citations { display: inline-flex; flex-wrap: wrap; gap: .25rem; vertical-align: middle; }
  button { font: inherit; cursor: pointer; padding: .13rem .35rem; border: 1px solid #c4d3cd;
    border-radius: .3rem; background: #edf6ef; color: #215843; font-size: .74rem; font-weight: 650; }
  button:hover { border-color: #3e785e; }
  details { border-top: 1px solid #e0e8e3; padding: .35rem 0; }
  summary { cursor: pointer; font-size: .85rem; font-weight: 650; }
  figure { margin: .6rem 0; }
  img { display: block; max-width: 100%; max-height: 22rem; object-fit: contain; }
  .exact { white-space: pre-wrap; }
  .chunk-sources { padding-top: .35rem; font-size: .78rem; color: #4e635b; }
</style>
