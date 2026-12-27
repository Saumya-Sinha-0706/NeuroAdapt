type Label = { text: string; fact_ids: string[] };
type FlowArrow = { start: number; end: number; fact_ids: string[] };

export type Graphic =
  | { kind: 'flowchart'; steps: Label[]; arrows: FlowArrow[] }
  | { kind: 'timeline'; events: (Label & { date: string })[] }
  | { kind: 'table'; columns: Label[]; rows: Label[][] }
  | { kind: 'formula'; tex: string; fact_ids: string[] };

export type Evidence = Record<string, string[]>;

export function validGraphic(graphic: Graphic, evidence: Evidence, sources: string[]): boolean {
  const blocks = new Set(sources);
  const text = (value: unknown, max: number) => typeof value === 'string' && !!value.trim() && value.length <= max;
  const cited = (keys: unknown) => Array.isArray(keys) && keys.length > 0 && keys.every(key =>
    typeof key === 'string' && Object.hasOwn(evidence, key) &&
    Array.isArray(evidence[key]) && evidence[key].length > 0 && evidence[key].every(id => blocks.has(id))
  );
  const label = (value: Label) => value && text(value.text, 850) && cited(value.fact_ids);
  const labels = (values: Label[], min: number, max: number) =>
    Array.isArray(values) && values.length >= min && values.length <= max && values.every(label);

  switch (graphic.kind) {
    case 'flowchart':
      return labels(graphic.steps, 2, 8) && Array.isArray(graphic.arrows) &&
        graphic.arrows.length === graphic.steps.length - 1 && graphic.arrows.every((arrow, index) => {
          if (!arrow || arrow.start !== index || arrow.end !== index + 1 || !cited(arrow.fact_ids)) return false;
          const linked = new Set([...graphic.steps[index].fact_ids, ...graphic.steps[index + 1].fact_ids]);
          return new Set(arrow.fact_ids).size === linked.size && arrow.fact_ids.every(key => linked.has(key));
        });
    case 'timeline':
      return labels(graphic.events, 2, 8) && graphic.events.every(event => text(event.date, 110));
    case 'table':
      return labels(graphic.columns, 2, 6) && Array.isArray(graphic.rows) &&
        graphic.rows.length >= 2 && graphic.rows.length <= 16 &&
        graphic.rows.every(row => labels(row, graphic.columns.length, graphic.columns.length));
    case 'formula':
      return text(graphic.tex, 350) && cited(graphic.fact_ids);
    default:
      return false;
  }
}

// Encode punctuation before interpolation so a source label cannot introduce Mermaid syntax.
function mermaidLabel(text: string): string {
  return text.replace(/\s+/gu, ' ').replace(/[^\p{L}\p{N} ]/gu, character => '#' + character.codePointAt(0) + ';');
}

let diagramId = 0;
let mermaid: Promise<typeof import('mermaid').default> | undefined;

export async function renderGraphic(graphic: Exclude<Graphic, { kind: 'table' }>): Promise<string> {
  if (graphic.kind === 'formula') {
    const { default: katex } = await import('katex');
    return katex.renderToString(graphic.tex, { displayMode: true, strict: 'error', throwOnError: true, trust: false });
  }

  let definition: string;
  if (graphic.kind === 'flowchart') {
    definition = [
      '---\nconfig:\n  flowchart:\n    wrappingWidth: 220\n---\nflowchart TD',
      ...graphic.steps.map((step, index) => 'step' + index + '["' + mermaidLabel(step.text) + '"]'),
      ...graphic.arrows.map(arrow => 'step' + arrow.start + ' --> step' + arrow.end)
    ].join('\n');
  } else {
    definition = ['timeline TD', ...graphic.events.map(event =>
      '  ' + mermaidLabel(event.date) + ' : ' + mermaidLabel(event.text)
    )].join('\n');
  }

  mermaid ??= import('mermaid').then(({ default: api }) => {
    api.initialize({ startOnLoad: false, securityLevel: 'strict' });
    return api;
  });
  const api = await mermaid;
  await api.parse(definition);
  const { svg } = await api.render('study-diagram-' + ++diagramId, definition);
  return svg;
}
