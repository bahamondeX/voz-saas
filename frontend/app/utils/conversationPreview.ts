export const fields = ['goal', 'escalation', 'tools'] as const;
export type Field = typeof fields[number];
export type Draft = Record<Field, string> & {
  instructions: string;
  greeting: string;
  language: 'es' | 'en' | 'pt';
  calendar: 'review' | 'skipped';
};
export type Flow =
  | { stage: 'welcome' }
  | { stage: 'discovery'; index: number }
  | { stage: 'drafting'; index: number; text: string }
  | { stage: 'review' }
  | { stage: 'connecting' }
  | { stage: 'studio' };
export type Intent = { type: 'submit'; text: string } | { type: 'stop' | 'complete' | 'connect' | 'back' | 'open' };
export type PreviewCard =
  | { type: 'voice_picker'; language: Draft['language'] }
  | { type: 'connector_recommendation'; connector: 'calendar' }
  | { type: 'permission_preview'; connector: 'calendar' }
  | { type: 'confirmation'; destination: 'studio' }
  | { type: 'error'; message: string };

export function move(flow: Flow, intent: Intent): Flow {
  if (intent.type === 'submit' && (flow.stage === 'welcome' || flow.stage === 'discovery')) {
    return { stage: 'drafting', index: flow.stage === 'welcome' ? 0 : flow.index, text: intent.text };
  }
  if (flow.stage === 'drafting') {
    if (intent.type === 'stop') return flow.index === 0 ? { stage: 'welcome' } : { stage: 'discovery', index: flow.index };
    if (intent.type === 'complete') return flow.index === fields.length - 1 ? { stage: 'review' } : { stage: 'discovery', index: flow.index + 1 };
  }
  if (intent.type === 'connect' && flow.stage === 'review') return { stage: 'connecting' };
  if (intent.type === 'back' && flow.stage === 'connecting') return { stage: 'review' };
  if (intent.type === 'open' && flow.stage === 'review') return { stage: 'studio' };
  return flow;
}
export function calendarFits(draft: Draft) {
  return /agenda|citas?|turnos?|horario|reserv|schedul|appointment|book/i.test(draft.goal + ' ' + draft.tools);
}
export function proposedInstructions(draft: Draft) {
  return [draft.goal, draft.tools, draft.escalation].filter(Boolean).join('\n');
}
export function suggestDraft(draft: Draft, english: boolean) {
  if (!draft.instructions) {
    draft.instructions = proposedInstructions(draft);
  }
  if (!draft.greeting) {
    draft.greeting = english ? 'Hello, how can I help you today?' : 'Hola, ¿en qué puedo ayudarte hoy?';
  }
}
