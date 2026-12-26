<script lang="ts" module>
  type CitedText = { text: string; fact_ids: string[] };
  type Fact = { id: string; kind: string; text: string; block_ids: string[]; teacher_text: string | null };
  type Source = { block_id: string; page_number: number; has_crop: boolean };
  export type ReviewFlag = {
    id: string;
    label: string;
    location: string;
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
  let { guide, onSource, onReview, onJump, busy }: {
    guide: Guide; onSource: (id: string) => void;
    busy: boolean; onJump: (flag: ReviewFlag) => void;
    onReview: (flagId: string, resolved: boolean) => Promise<void>;
  } = $props();
  const review = $derived(guide.review);
  const unresolved = $derived(review.flags.filter((flag) => !flag.resolved));
  const resolved = $derived(review.flags.filter((flag) => flag.resolved));
  const batch = 12;
  let unresolvedLimit = $state(batch);
  let resolvedLimit = $state(batch);
  let saving = $state('');
  let reviewError = $state('');
  let reviewStatus = $state('');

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
    <button type="button" disabled={busy} onclick={() => onJump(flag)}>Review flagged item</button>
    <button type="button" disabled={busy || !!saving} onclick={() => changeFlag(flag)}>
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
    <p class="scope">Extraction recall is sampled separately. These checks describe the generated draft. Review edited items against their sources.</p>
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

</div>

<style>
  .guide { display: grid; gap: .8rem; }
  section { padding: .75rem; border: 1px solid #d6e0db; border-radius: .45rem; min-width: 0; }
  h4 { margin: 0 0 .45rem; font-size: .95rem; }
  h5 { margin: .45rem 0; font-size: .86rem; overflow-wrap: anywhere; }
  p { margin: .4rem 0; line-height: 1.5; font-size: .88rem; overflow-wrap: anywhere; }
  button { font: inherit; cursor: pointer; padding: .13rem .35rem; border: 1px solid #c4d3cd;
    border-radius: .3rem; background: #edf6ef; color: #215843; font-size: .74rem; font-weight: 650; }
  button:hover { border-color: #3e785e; }
  details { border-top: 1px solid #e0e8e3; padding: .35rem 0; }
  summary { cursor: pointer; font-size: .85rem; font-weight: 650; }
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
