import { originError, privateHeaders, proxy } from '../../../../lib/server/api';
import type { RequestHandler } from './$types';

const token = '[A-Za-z0-9_-]{43}';
const id = '[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}';
const asset = new RegExp(`^${token}/sources/${id}/(?:crop|passages/[0-9]+)$`);
const submissions = new RegExp(`^${token}/(?:reports|practice/practice_[0-9]+_[0-9]+/feedback)$`);

const forward: RequestHandler = ({ params, request, url }) => {
  const allowed = (request.method === 'GET' ? asset : submissions).test(params.path);
  if (!allowed) return Response.json({ detail: 'Student route not found.' }, { status: 404, headers: privateHeaders });
  const forbidden = originError(request, url);
  return forbidden ?? proxy(request, `/student/${params.path}`);
};

export const GET = forward;
export const POST = forward;
