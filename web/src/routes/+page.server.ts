import { env } from 'node:process';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = async ({ fetch }) => {
  const apiUrl = env.API_BASE_URL ?? 'http://127.0.0.1:8000';

  try {
    const response = await fetch(new URL('/health', apiUrl), {
      signal: AbortSignal.timeout(2000)
    });
    return { apiOnline: response.ok && (await response.json()).status === 'ok' };
  } catch {
    return { apiOnline: false };
  }
};
