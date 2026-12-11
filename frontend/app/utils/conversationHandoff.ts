import type { Draft, Flow } from './conversationPreview';

export const handoffKey = 'voz.studio.conversation-handoff.v1';
const ttlMs = 30 * 60 * 1000;
type ResumeStage = 'welcome' | 'discovery' | 'review' | 'studio';
export type Handoff = {
  expiresAt: number;
  draft: Draft;
  turn: { stage: ResumeStage; index: number; input: string };
  workspace?: string;
};

export function beginHandoff(draft: Draft, flow: Flow, input: string, now = Date.now()): Handoff {
  const stage = flow.stage === 'connecting' ? 'review' : flow.stage === 'drafting' ? 'discovery' : flow.stage;
  return { expiresAt: now + ttlMs, draft: { ...draft },
    turn: { stage, index: 'index' in flow ? flow.index : 0, input: input.slice(0, 520) } };
}

export function readHandoff(storage: Storage, now = Date.now()): Handoff | null {
  try {
    const raw = JSON.parse(storage.getItem(handoffKey) || 'null') as Handoff | null;
    if (!raw || !Number.isSafeInteger(raw.expiresAt) || raw.expiresAt <= now || raw.expiresAt > now + ttlMs) return null;
    if (!raw.turn || !['welcome','discovery','review','studio'].includes(raw.turn.stage)
      || !Number.isInteger(raw.turn.index) || raw.turn.index < 0 || raw.turn.index > 2
      || typeof raw.turn.input !== 'string' || raw.turn.input.length > 520) return null;
    const draft = raw.draft;
    if (!draft || !['es','en','pt'].includes(draft.language) || !['review','skipped'].includes(draft.calendar)
      || !(['goal','escalation','tools','instructions','greeting'] as const).every(key =>
        typeof draft[key] === 'string' && draft[key].length <= (key === 'instructions' ? 8000 : key === 'greeting' ? 600 : 520))) return null;
    if (raw.workspace !== undefined && (typeof raw.workspace !== 'string' || !raw.workspace)) return null;
    return { expiresAt: raw.expiresAt, turn: { ...raw.turn }, workspace: raw.workspace,
      draft: { goal:draft.goal, escalation:draft.escalation, tools:draft.tools, instructions:draft.instructions,
        greeting:draft.greeting, language:draft.language, calendar:draft.calendar } };
  } catch { return null; }
}

export function forWorkspace(storage: Storage, workspace: string) {
  const handoff = readHandoff(storage);
  return handoff && workspace && (!handoff.workspace || handoff.workspace === workspace) ? handoff : null;
}

export function claimHandoff(storage: Storage, handoff: Handoff, workspace: string) {
  const current = forWorkspace(storage, workspace);
  if (!current || JSON.stringify(current) !== JSON.stringify(handoff)) return null;
  const claimed = { ...current, workspace };
  storage.setItem(handoffKey, JSON.stringify(claimed));
  return claimed;
}
