<script lang="ts" module>
  type CitedText = { text: string; fact_ids: string[] };
  type Fact = { id: string; kind: string; text: string; block_ids: string[]; teacher_text: string | null };
  type Source = { block_id: string; page_number: number; has_crop: boolean };
  type ReviewFlag = {
    id: string;
    label: string;
    text: string;
    reason: string;
    passages: (Source & { text: string; teacher_corrected: boolean })[];
    resolved: boolean;
  };
  export type Guide = {
    revision: string;
    generation_version: string;
    preview: CitedText[];
    glossary: { term: string; text: string; block_ids: string[]; example: CitedText | null }[];
    chunks: { heading: string; points: CitedText[]; block_ids: string[]; exact_items: Fact[] }[];
    facts: Fact[];
    sources: Source[];
    review: {
      version: string;
      extracted_facts: number;
      represented_facts: number;
      text_items_checked: number;
      sentences_checked: number;
      sentences_matched: number;
      numeric_segments_checked: number;
      numeric_segments_matched: number;
      formulas_checked: number;
      formulas_matched: number;
      quotations_checked: number;
      quotations_matched: number;
      flags: ReviewFlag[];
    };
  };
</script>

<script lang="ts">
  let { guide, base, onSource, onReview }: {
    guide: Guide; base: string; onSource: (id: string) => void;
    onReview: (flagId: string, resolved: boolean) => Promise<void>;
  } = $props();
  const sources = $derived(new Map(guide.sources.map((source) => [source.block_id, source])));
  const facts = $derived(new Map(guide.facts.map((fact) => [fact.id, fact])));
  const review = $derived(guide.review);
  const unresolved = $derived(review.flags.filter((flag) => !flag.resolved));
  const resolved = $derived(review.flags.filter((flag) => flag.resolved));
  const batch = 12;
  let unresolvedLimit = $state(batch);
  let resolvedLimit = $state(batch);
  let saving = $state('');
  let reviewError = $state('');
  let reviewStatus = $state('');

  function blockIds(point: CitedText) {
    return point.fact_ids.flatMap((id) => facts.get(id)?.block_ids ?? []);
  }

  async function changeFlag(flag: ReviewFlag) {
    const next = !flag.resolved;
    saving = flag.id;
    reviewError = '';
    reviewStatus = '';
    try {
      await onReview(flag.id, next);
      reviewStatus = next ? 'Flag resolved.' : 'Flag reopened.';
    } catch (error) {
      reviewError = (error as Error).message;
    } finally {
      saving = '';
    }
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

{#snippet flagCard(flag: ReviewFlag)}
  <article class="flag">
    <h5>{flag.label}</h5>
    {#if flag.text}<p class="affected">{flag.text}</p>{/if}
    <p>{flag.reason}</p>
    {#each flag.passages as passage (passage.block_id)}
      <details>
        <summary>PDF page {passage.page_number}{passage.teacher_corrected ? ' · teacher-corrected text' : ''}</summary>
        {#if passage.text}<blockquote>{passage.text}</blockquote>{/if}
        <button type="button" onclick={() => onSource(passage.block_id)}>Open cited passage</button>
      </details>
    {/each}
    <button type="button" disabled={!!saving} onclick={() => changeFlag(flag)}>
      {saving === flag.id ? 'Saving…' : flag.resolved ? 'Reopen flag' : 'Resolve flag'}
    </button>
  </article>
{/snippet}

<div class="guide">
  <section aria-labelledby="draft-checks">
    <h4 id="draft-checks">Draft checks</h4>
    <p>Teacher approval is required. These checks compare wording and notation with the cited passages.</p>
    <ul class="checks">
      <li>{review.represented_facts} of {review.extracted_facts} extracted facts confirmed in teaching chunks</li>
      <li>{review.sentences_matched} of {review.sentences_checked} text segments matched cited passages</li>
      <li>{review.numeric_segments_matched} of {review.numeric_segments_checked} numeric text segments matched cited values and date markers</li>
      <li>{review.formulas_matched} of {review.formulas_checked} formula occurrences matched source notation</li>
      <li>{review.quotations_matched} of {review.quotations_checked} quotations matched original PDF text</li>
    </ul>
    <p class="scope">Extraction recall is sampled separately. Diagram contents and generated questions are outside these checks.</p>
    <h5>Review queue · {unresolved.length} unresolved</h5>
    {#if reviewError}<p class="error" role="alert">{reviewError}</p>{/if}
    <p class="review-status" role="status">{reviewStatus}</p>
    {#each unresolved.slice(0, unresolvedLimit) as flag (flag.id)}
      {@render flagCard(flag)}
    {/each}
    {#if unresolved.length > unresolvedLimit}
      <button type="button" onclick={() => unresolvedLimit += batch}>Show more unresolved flags</button>
    {/if}
    {#if resolved.length}
      <details class="resolved">
        <summary>Resolved flags ({resolved.length})</summary>
        {#each resolved.slice(0, resolvedLimit) as flag (flag.id)}
          {@render flagCard(flag)}
        {/each}
        {#if resolved.length > resolvedLimit}
          <button type="button" onclick={() => resolvedLimit += batch}>Show more resolved flags</button>
        {/if}
      </details>
    {/if}
  </section>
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
  h5 { margin: .45rem 0; font-size: .86rem; overflow-wrap: anywhere; }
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
  .checks { display: grid; gap: .25rem; margin: .5rem 0; padding-left: 1.25rem; font-size: .84rem; }
  .scope, .review-status { color: #4e635b; font-size: .8rem; }
  .review-status:empty { margin: 0; }
  .flag { margin: .45rem 0; padding: .55rem .65rem; border: 1px solid #d6e0db; border-left: 3px solid #aa7526;
    border-radius: .35rem; }
  .flag h5 { margin-top: 0; }
  .affected { font-weight: 600; }
  blockquote { margin: .45rem 0; padding-left: .55rem; border-left: 2px solid #d6e0db;
    white-space: pre-wrap; overflow-wrap: anywhere; font-size: .82rem; }
  .resolved { margin-top: .65rem; }
  .resolved .flag { border-left-color: #418368; }
  .error { color: #852f23; }
</style>
