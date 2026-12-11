import assert from 'node:assert/strict';
import test from 'node:test';
import { beginHandoff, claimHandoff, forWorkspace, handoffKey, readHandoff } from '../app/utils/conversationHandoff.ts';
import { receiptView } from '../app/utils/previewReceipt.ts';

const draft = { goal:'Agenda mantenimiento', escalation:'Recepción', tools:'Calendar',
  instructions:'Consulta primero', greeting:'Hola', language:'es', calendar:'skipped' };
function storage() {
  const cache = new Map();
  return { getItem:key=>cache.get(key)??null, setItem:(key,value)=>cache.set(key,value), removeItem:key=>cache.delete(key) };
}
test('handoff preserves conversation and rejects another workspace or expired input', () => {
  const tab = storage();
  const request = beginHandoff(draft,{stage:'drafting',index:1,text:'En progreso'},'En progreso');
  tab.setItem(handoffKey,JSON.stringify(request));
  const pending = readHandoff(tab);
  assert.deepEqual(pending.turn,{ stage:'discovery', index:1, input:'En progreso' });
  assert.deepEqual(pending.draft,draft);
  const claimed = claimHandoff(tab,pending,'workspace-one');
  assert.equal(claimed.workspace,'workspace-one');
  assert.equal(forWorkspace(tab,'workspace-two'),null);
  assert.equal(claimHandoff(tab,pending,'workspace-two'),null);
  assert.equal(readHandoff(tab,request.expiresAt),null);
  tab.removeItem(handoffKey);
  assert.equal(forWorkspace(tab,'workspace-one'),null);
});
test('only the matching settled receipt exposes final seconds', () => {
  assert.deepEqual(receiptView([{id:'other',status:'settled',seconds:4}],'ours'),{status:'pending'});
  assert.deepEqual(receiptView([{id:'ours',status:'uncertain',seconds:4}],'ours'),{status:'pending'});
  assert.deepEqual(receiptView([{id:'ours',status:'settled',seconds:0}],'ours'),{status:'settled',seconds:0});
});
