import assert from 'node:assert/strict';
import test from 'node:test';
import { calendarFits, move, suggestDraft } from '../app/utils/conversationPreview.ts';

test('canceled input can retry without changing the turn, then advances once', () => {
  const welcome = {stage:'welcome'};
  const sending = move(welcome, {type:'submit',text:'Agenda mantenimiento'});
  assert.deepEqual(sending, {stage:'drafting',index:0,text:'Agenda mantenimiento'});
  assert.deepEqual(move(sending,{type:'stop'}),welcome);
  assert.equal(move(sending,{type:'submit',text:'Duplicate'}),sending);
  assert.deepEqual(move(sending,{type:'complete'}),{stage:'discovery',index:1});
});

test('connector review returns to the same draft and Studio follows review', () => {
  const review = {stage:'review'};
  const connecting = move(review,{type:'connect'});
  assert.deepEqual(connecting,{stage:'connecting'});
  assert.deepEqual(move(connecting,{type:'back'}),review);
  assert.equal(move(connecting,{type:'open'}),connecting);
  assert.deepEqual(move(review,{type:'open'}),{stage:'studio'});
});

test('draft keeps edited instructions and omits irrelevant Calendar recommendations', () => {
  const draft = {goal:'Answer questions',escalation:'Escalate complaints',tools:'',instructions:'Edited',greeting:'',language:'en',calendar:'review'};
  assert.equal(calendarFits(draft),false);
  suggestDraft(draft,true);
  assert.equal(draft.instructions,'Edited');
  assert.match(draft.greeting,/Hello/);
  draft.goal='Agenda mantenimiento';
  assert.equal(calendarFits(draft),true);
});

test('conversation tokens meet AA for normal text on declared solid backgrounds', async () => {
  const {readFile} = await import('node:fs/promises');
  const tokens = await readFile(new URL('../app/assets/conversation-studio.css',import.meta.url),'utf8');
  function token(name) {
    const match=tokens.match(new RegExp('--'+name+':(#[0-9a-f]{6})','i'));
    assert.ok(match, name);
    return match[1];
  }
  function luminance(hex) {
    const rgb=hex.slice(1).match(/../g).map(value=>{
      const x=parseInt(value,16)/255;
      return x<=.04045 ? x/12.92 : ((x+.055)/1.055)**2.4;
    });
    return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
  }
  function contrast(a,b) {
    const ranks=[luminance(a),luminance(b)].sort((x,y)=>y-x);
    return (ranks[0]+.05)/(ranks[1]+.05);
  }
  for (const fg of ['text','muted','subtle','accent','listen','warn','error']) {
    for (const bg of ['bg','surface-1','surface-2','surface-3']) {
      assert.ok(contrast(token(fg),token(bg))>=4.5, `${fg} / ${bg}`);
    }
  }
  assert.ok(contrast(token('bg'),token('accent'))>=4.5);
});
