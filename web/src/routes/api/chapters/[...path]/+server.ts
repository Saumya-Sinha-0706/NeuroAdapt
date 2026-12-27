import { originError, privateHeaders, proxy, sessionCookie } from '../../../../lib/server/api';
import type { RequestHandler } from './$types';

const id = '[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const item = '[a-z0-9_]{1,80}';
const routes = {
  GET: new RegExp(`^(?:${id}(?:/guide|/source|/pages/[1-9][0-9]*|/blocks/${id}/crop|/editor(?:/publications)?)?)?$`, 'i'),
  POST: new RegExp(`^(?:${id}/(?:retry|guide|editor/(?:publish|questions|practice(?:/review)?|items/${item}/approval|publications/${id}/links|reports/${id}/resolve)))?$`, 'i'),
  PATCH: new RegExp(`^${id}/(?:blocks/${id}|guide/flags/[0-9a-f]{64}|editor/items/${item})$`, 'i'),
  DELETE: new RegExp(`^${id}/editor/links/${id}$`, 'i')
};

const forward: RequestHandler = async ({ params, request, url, cookies }) => {
  const path = params.path ?? '';
  const method = request.method as keyof typeof routes;
  if (!routes[method]?.test(path)) {
    return Response.json({ detail: 'Chapter route not found.' }, { status: 404, headers: privateHeaders });
  }
  const forbidden = originError(request, url);
  if (forbidden) return forbidden;
  const size = request.headers.get('content-length');
  if (method === 'POST' && !path && size && Number(size) > 50 * 1024 * 1024) {
    return Response.json({ detail: 'The PDF must be 50 MiB or smaller.' }, { status: 413, headers: privateHeaders });
  }
  return proxy(request, `/chapters${path ? `/${path}` : ''}${url.search}`, cookies.get(sessionCookie));
};

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
export const DELETE = forward;
