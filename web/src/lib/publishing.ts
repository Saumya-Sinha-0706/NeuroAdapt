import type { Evidence, Graphic } from './guide-visuals';

type PracticeEvidence = { block_id: string; passage: number; page: number; fact: string; sentence: string };
export type PracticeFeedback = {
  answer: string; explanation: string; evidence: PracticeEvidence; correct: boolean | null;
};
type PracticeReview = Omit<PracticeFeedback, 'correct'> & {
  options: string[];
  review: { method: 'model' | 'source' | 'edited'; answer: string };
  flags: string[];
};

export type PublishedItem = {
  id: string;
  kind: 'overview' | 'term' | 'chunk' | 'visual' | 'question' | 'practice';
  heading: string;
  body: string;
  block_ids: string[];
  visual: string | null;
  parent: string | null;
  graphic?: Graphic | null;
  evidence?: Evidence;
  practice?: { options: string[] };
};

export type ReviewItem = PublishedItem & {
  version: string; approved_version: string | null; show_graphic?: boolean; practice?: PracticeReview;
};
export type Draft = { version: string; items: ReviewItem[]; publication_id: string | null };
export type StudentGuide = {
  title: string;
  subject: string;
  version: number;
  items: PublishedItem[];
  chapter_test?: string[];
  practice_progress_id?: string;
  sources: Record<string, { page_number: number; label: string; has_crop: boolean; passages: number[] }>;
};

export type StudentLink = { id: string; token: string };
