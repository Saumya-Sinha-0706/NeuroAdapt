<script lang="ts">
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
</script>

<svelte:head>
  <title>NeuroAdapt</title>
</svelte:head>

<main>
  <h1>NeuroAdapt</h1>
  <p class={{ online: data.apiOnline }}>API {data.apiOnline ? 'connected' : 'unavailable'}</p>
</main>

<style>
  :global(body) {
    margin: 0;
    color: #172624;
    background: #f4f7f5;
    font-family: system-ui, sans-serif;
  }

  main {
    max-width: 42rem;
    margin-inline: auto;
    padding: clamp(2rem, 10vw, 7rem) 1.5rem;
  }

  h1 {
    margin: 0 0 1rem;
    font-size: clamp(2.5rem, 8vw, 4.5rem);
    letter-spacing: -0.06em;
  }

  p {
    color: #8c391f;
  }

  p.online {
    color: #17614a;
  }
</style>
