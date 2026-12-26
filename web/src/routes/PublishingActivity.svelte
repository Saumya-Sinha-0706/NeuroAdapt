<script lang="ts">
  import { onMount } from 'svelte';
  import type { StudentLink } from '../lib/publishing';

  type Link = { id: string; created_at: string; revoked_at: string | null };
  type Version = { id: string; version: number; links: Link[] };
  type Report = { id: string; version: number; item_heading: string | null; message: string; resolved_at: string | null };
  let { base, studentLink = $bindable(), refreshKey }: {
    base: string; studentLink?: StudentLink; refreshKey: number;
  } = $props();

  let versions = $state<Version[]>([]);
  let reports = $state<Report[]>([]);
  let busy = $state(false);
  let failure = $state('');
  let notice = $state('');
  let ready = $state(false);
  let open = $state(false);
  let studentPath = $derived(studentLink ? '/student/' + studentLink.token : '');
  let studentUrl = $derived(ready && studentPath ? new URL(studentPath, window.location.origin).href : '');

  onMount(() => { ready = true; });
  $effect(() => { if (studentLink) open = true; });
  $effect(() => {
    refreshKey;
    void load();
  });

  async function request(path: string, method = 'GET') {
    const response = await fetch(base + '/editor' + path, { method });
    if (response.status === 204) return;
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'The publishing request failed.');
    return result;
  }

  async function load() {
    try {
      const result = await request('/publications');
      versions = result.versions;
      reports = result.reports;
    } catch (error) {
      failure = (error as Error).message;
    }
  }

  async function change(path: string, method: string, status: string) {
    busy = true;
    failure = notice = '';
    try {
      const result = await request(path, method);
      if (result?.token) studentLink = result;
      if (method === 'DELETE' && path === '/links/' + studentLink?.id) studentLink = undefined;
      notice = status;
      await load();
    } catch (error) {
      failure = (error as Error).message;
    } finally {
      busy = false;
    }
  }
</script>

<details class="activity" bind:open>
  <summary>Published versions and student reports</summary>
  {#if studentUrl}
    <label>Student link<input readonly value={studentUrl} onclick={(event) => event.currentTarget.select()} /></label>
    <div class="links">
      <button type="button" onclick={async () => {
        try {
          await navigator.clipboard.writeText(studentUrl);
          notice = 'Student link copied.';
        } catch {
          notice = 'Select the student link to copy it.';
        }
      }}>Copy link</button>
      <a href={studentPath} target="_blank" rel="noreferrer">Open student guide</a>
    </div>
  {/if}
  {#if !versions.length}<p>No published versions yet.</p>{/if}
  {#each versions as record (record.id)}
    <section>
      <h5>Version {record.version}</h5>
      <button type="button" disabled={busy} onclick={() => change('/publications/' + record.id + '/links', 'POST', 'Student link created.')}>
        Create student link
      </button>
      {#each record.links as link (link.id)}
        <div class="links">
          <span>Link {link.id.slice(0, 8)} · {new Date(link.created_at).toLocaleString()} · {link.revoked_at ? 'Revoked' : 'Active'}</span>
          {#if !link.revoked_at}
            <button type="button" disabled={busy} onclick={() => change('/links/' + link.id, 'DELETE', 'Student link revoked.')}>Revoke link</button>
          {/if}
        </div>
      {/each}
    </section>
  {/each}
  <section>
    <h5>Student reports</h5>
    {#if !reports.length}<p>No reports yet.</p>{/if}
    {#each reports as report (report.id)}
      <div class="report">
        <strong>Version {report.version} · {report.item_heading ?? 'Whole guide'}</strong>
        <p>{report.message}</p>
        {#if report.resolved_at}
          <span>Resolved</span>
        {:else}
          <button type="button" disabled={busy}
            onclick={() => change('/reports/' + report.id + '/resolve', 'POST', 'Report resolved.')}>Resolve report</button>
        {/if}
      </div>
    {/each}
  </section>
  {#if failure}<p role="alert">{failure}</p>{/if}
  {#if notice}<p role="status">{notice}</p>{/if}
</details>

<style>
  .activity { margin-bottom: .8rem; padding: .65rem; border: 1px solid #d6e0db; border-radius: .45rem; font-size: .82rem; }
  summary { cursor: pointer; font-weight: 650; }
  section, .report { margin-top: .55rem; border-top: 1px solid #e0e8e3; padding-top: .4rem; }
  h5, p { margin: .25rem 0; white-space: pre-wrap; overflow-wrap: anywhere; }
  label { display: grid; gap: .25rem; margin-top: .55rem; }
  input { min-width: 0; width: 100%; box-sizing: border-box; }
  .links { display: flex; align-items: center; gap: .4rem; flex-wrap: wrap; margin-top: .35rem; }
  a, button { color: #215843; }
  button { font: inherit; cursor: pointer; padding: .25rem .45rem; border: 1px solid #c4d3cd; border-radius: .3rem; background: #edf6ef; }
  [role='alert'] { color: #852f23; }
</style>
