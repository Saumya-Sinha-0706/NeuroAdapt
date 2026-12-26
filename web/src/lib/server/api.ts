import { env } from 'node:process';

export const sessionCookie = 'neuroadapt_teacher';
export const privateHeaders = {
  'cache-control': 'private, no-store',
  'referrer-policy': 'no-referrer',
  'x-content-type-options': 'nosniff'
};

export function apiUrl(path: string) {
  return new URL(path, env.API_BASE_URL ?? 'http://127.0.0.1:8000');
}

export async function proxy(request: Request, path: string, token?: string) {
  const headers = new Headers();
  const type = request.headers.get('content-type');
  if (type) headers.set('content-type', type);
  if (token) headers.set('authorization', 'Bearer ' + token);
  const options: RequestInit & { duplex?: 'half' } = { method: request.method, headers, redirect: 'error' };
  if (request.body) {
    options.body = request.body;
    options.duplex = 'half';
  }
  try {
    const response = await fetch(apiUrl(path), options);
    const outgoing = new Headers(privateHeaders);
    for (const name of ['content-type', 'content-disposition']) {
      const value = response.headers.get(name);
      if (value) outgoing.set(name, value);
    }
    return new Response(response.body, { status: response.status, headers: outgoing });
  } catch {
    return Response.json({ detail: 'The service could not be reached.' }, { status: 503, headers: privateHeaders });
  }
}

export function originError(request: Request, url: URL) {
  if (request.method === 'GET' || request.headers.get('origin') === url.origin) return;
  return Response.json({ detail: 'The request must come from this workspace.' }, {
    status: 403, headers: privateHeaders
  });
}
