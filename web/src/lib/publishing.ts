export type PublishedItem = {
  id: string;
  kind: 'overview' | 'term' | 'chunk' | 'visual' | 'question';
  heading: string;
  body: string;
  block_ids: string[];
  visual: string | null;
  parent: string | null;
};

export type ReviewItem = PublishedItem & { version: string; approved_version: string | null };
export type Draft = { version: string; items: ReviewItem[]; publication_id: string | null };
export type StudentGuide = {
  title: string;
  subject: string;
  version: number;
  items: PublishedItem[];
  sources: Record<string, { page_number: number; label: string; has_crop: boolean; passages: number[] }>;
};

export type StudentLink = { id: string; token: string };
