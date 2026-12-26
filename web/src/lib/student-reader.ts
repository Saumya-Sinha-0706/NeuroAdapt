import type { PublishedItem } from './publishing';

export const fonts = { system: 'System', serif: 'Serif', mono: 'Monospace' } as const;
export const sizes = { standard: 'Standard', large: 'Large', larger: 'Extra large' } as const;
export const spacings = { standard: 'Standard', relaxed: 'Relaxed', wide: 'Wide' } as const;
export const backgrounds = { light: 'Light', cream: 'Cream', dark: 'Dark' } as const;
export const amounts = { all: 'Full guide', section: 'One section' } as const;

export type ReaderPreferences = {
  font: keyof typeof fonts;
  size: keyof typeof sizes;
  spacing: keyof typeof spacings;
  background: keyof typeof backgrounds;
  amount: keyof typeof amounts;
};

export const preferenceKey = 'neuroadapt:reader-preferences';
export const defaultPreferences: ReaderPreferences = {
  font: 'system', size: 'standard', spacing: 'standard', background: 'light', amount: 'all'
};

function choice<T extends string>(options: Record<T, string>, value: unknown, fallback: T): T {
  return typeof value === 'string' && Object.hasOwn(options, value) ? value as T : fallback;
}

export function readPreferences(storage: Storage): ReaderPreferences {
  const saved = JSON.parse(storage.getItem(preferenceKey) ?? '{}') as Partial<ReaderPreferences> | null;
  return {
    font: choice(fonts, saved?.font, defaultPreferences.font),
    size: choice(sizes, saved?.size, defaultPreferences.size),
    spacing: choice(spacings, saved?.spacing, defaultPreferences.spacing),
    background: choice(backgrounds, saved?.background, defaultPreferences.background),
    amount: choice(amounts, saved?.amount, defaultPreferences.amount)
  };
}

type ReaderSection = { id: string; title: string; items: PublishedItem[]; lead?: PublishedItem };

export function readerSections(items: PublishedItem[]): ReaderSection[] {
  const overview = items.filter(item => item.kind === 'overview');
  const terms = items.filter(item => item.kind === 'term');
  const questions = items.filter(item => item.kind === 'question');
  const lessons: ReaderSection[] = [];
  const children = new Map<string, PublishedItem[]>();
  const chunks = new Set(items.filter(item => item.kind === 'chunk').map(item => item.id));
  for (const item of items) {
    if (item.kind === 'chunk') {
      lessons.push({ id: item.id, title: item.heading, items: [], lead: item });
    } else if (item.kind === 'visual' && item.parent && chunks.has(item.parent)) {
      const siblings = children.get(item.parent) ?? [];
      siblings.push(item);
      children.set(item.parent, siblings);
    } else if (item.kind === 'visual') {
      lessons.push({ id: item.id, title: item.heading, items: [], lead: item });
    }
  }
  for (const section of lessons) section.items = children.get(section.id) ?? [];

  return [
    ...(overview.length ? [{ id: 'overview', title: 'Big idea', items: overview }] : []),
    ...(terms.length ? [{ id: 'key-terms', title: 'Key terms', items: terms }] : []),
    ...lessons,
    ...(questions.length ? [{ id: 'questions', title: 'Practice questions', items: questions }] : [])
  ];
}

export function speechParts(text: string): string[] {
  // Some browser voices stop during long utterances. Queue one short part at a time.
  const normalized = text.replace(/\s+/gu, ' ').trim();
  return normalized.match(/.{1,220}(?=\s|$)|.{1,220}/gu)?.map(part => part.trim()).filter(Boolean) ?? [];
}
