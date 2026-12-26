import { env } from 'node:process';
import type { RequestHandler } from './$types';

const id = '[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const readable = new RegExp(`^${id}(?:/guide|/source|/pages/[1-9][0-9]*|/blocks/${id}/crop)?$`, 'i');
const chapterAction = new RegExp(`^${id}/(?:retry|guide)$`, 'i');
const correction = new RegExp(`^${id}/blocks/${id}$`, 'i');
const flagReview = new RegExp(`^${id}/guide/flags/[0-9a-f]{64}$`, 'i');

const forward: RequestHandler = async ({ fetch, params, request, url }) => {
  const path = params.path ?? '';
  const method = request.method;
  const allowed = (method === 'GET' && (!path || readable.test(path))) ||
    (method === 'POST' && (!path || chapterAction.test(path))) ||
    (method === 'PATCH' && (correction.test(path) || flagReview.test(path)));
  if (!allowed) return Response.json({ detail: 'Chapter route not found.' }, { status: 404 });
  if (method !== 'GET' && request.headers.get('origin') !== url.origin) {
    return Response.json({ detail: 'The request must come from this workspace.' }, { status: 403 });
  }

  const destination = new URL(`/chapters${path ? `/${path}` : ''}${url.search}`,
    env.API_BASE_URL ?? 'http://127.0.0.1:8000');
  const headers = new Headers();
  const type = request.headers.get('content-type');
  if (type) headers.set('content-type', type);
  const size = request.headers.get('content-length');
  if (method === 'POST' && !path && size && Number(size) > 50 * 1024 * 1024) {
    return Response.json({ detail: 'The PDF must be 50 MiB or smaller.' }, { status: 413 });
  }
  try {
    const options: RequestInit & { duplex?: 'half' } = { method, headers };
    if (request.body) {
      options.body = request.body;
      options.duplex = 'half';
    }
    const response = await fetch(destination, options);
    const outgoing = new Headers({ 'cache-control': 'private, no-store' });
    for (const name of ['content-type', 'content-disposition', 'x-content-type-options']) {
      const value = response.headers.get(name);
      if (value) outgoing.set(name, value);
    }
    return new Response(response.body, { status: response.status, headers: outgoing });
  } catch {
    return Response.json({ detail: 'The chapter service could not be reached.' }, { status: 503 });
  }
};

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
