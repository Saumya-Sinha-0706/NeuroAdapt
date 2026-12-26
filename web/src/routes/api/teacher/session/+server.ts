import { originError, privateHeaders, proxy, sessionCookie } from '../../../../lib/server/api';
import type { RequestHandler } from './$types';

const path = '/teacher/session';

export const GET: RequestHandler = ({ request, cookies }) => proxy(request, path, cookies.get(sessionCookie));

export const POST: RequestHandler = async ({ request, url, cookies }) => {
  const forbidden = originError(request, url);
  if (forbidden) return forbidden;
  const response = await proxy(request, path);
  if (!response.ok) return response;
  const { username, token, max_age } = await response.json();
  cookies.set(sessionCookie, token, {
    path: '/', httpOnly: true, sameSite: 'strict', secure: url.protocol === 'https:', maxAge: max_age
  });
  return Response.json({ username }, { headers: privateHeaders });
};

export const DELETE: RequestHandler = async ({ request, url, cookies }) => {
  const forbidden = originError(request, url);
  if (forbidden) return forbidden;
  const response = await proxy(request, path, cookies.get(sessionCookie));
  if (response.ok) cookies.delete(sessionCookie, { path: '/' });
  return response;
};
