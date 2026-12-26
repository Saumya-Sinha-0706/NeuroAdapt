import { error } from '@sveltejs/kit';
import { apiUrl, privateHeaders } from '../../../lib/server/api';
import type { StudentGuide } from '../../../lib/publishing';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async ({ params, setHeaders, fetch }) => {
  setHeaders({ ...privateHeaders, 'x-robots-tag': 'noindex, nofollow' });
  if (!/^[A-Za-z0-9_-]{43}$/.test(params.token)) error(404, 'This student link is unavailable.');
  const response = await fetch(apiUrl(`/student/${params.token}`), {
    signal: AbortSignal.timeout(5000), credentials: 'omit'
  }).catch(() => null);
  if (response?.status === 404) error(404, 'This student link is unavailable.');
  if (!response?.ok) error(503, 'The study guide service is unavailable.');
  return { guide: await response.json() as StudentGuide, token: params.token };
};
