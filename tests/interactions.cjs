const test = require('node:test');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {readFileSync} = require('node:fs');
const {JSDOM, VirtualConsole} = require('jsdom');

function preview(t, setup=()=>{}, host=null) {
  const data=JSON.parse(readFileSync('examples/shopping-cart/tree.json'));
  setup(data);
  const html=execFileSync('python3',['-B','-c',
    "import sys,json;sys.path.insert(0,'skills/test-design/scripts');from render_tree import prepare,render;print(render(prepare(json.load(sys.stdin)),'en',True))"
  ],{input:JSON.stringify(data),encoding:'utf8'});
  const errors=[];
  const console=new VirtualConsole();
  console.on('jsdomError',e=>errors.push(e.message));
  const dom=new JSDOM(html,{runScripts:'dangerously',virtualConsole:console,beforeParse(w){
    w.ResizeObserver=class {observe(){}};
    w.TextEncoder=TextEncoder;
    w.requestAnimationFrame=f=>f();
    w.HTMLElement.prototype.scrollIntoView=()=>{};
    w.openai=host;
  }});
  t.after(()=>{dom.window.close();assert.deepEqual(errors,[])});
  const get=s=>dom.window.document.querySelector(s);
  const all=s=>Array.from(dom.window.document.querySelectorAll(s));
  const state=()=>JSON.parse(get('.manual textarea').value);
  function prune(label,reason){
    get('.start').click();
    get('input[aria-label^="Select '+label+'"]').click();
    const input=get('.editor input');
    input.value=reason; input.oninput();
    get('.apply').click();
  }
  return {get,all,state,prune};
}
test('both views share pruning, retained IDs and verification choices',t=>{
  const {get,state,prune}=preview(t,data=>{
    for(const row of data.cases.slice(0,2))row.flow='Add → update';
  });
  const initial=state();
  get('.combined').click();
  assert.deepEqual(state(),initial);
  get('.check-choice').click();
  const changed=state();
  assert.notDeepEqual(changed.selected,initial.selected);
  get('.features').click();
  assert.deepEqual(state(),changed);
  get('.combined').click();
  prune('Q1','Deferred');
  get('.features').click();
  assert.ok(!state().kept.includes('Q1'));
  assert.equal(state().cuts[0].reason,'Deferred');
  get('.records button').click();
  get('.combined').click();
  assert.deepEqual(state(),changed);
});
test('unique coverage, required gaps, blocked checks, highlights and details',t=>{
  const {get,all,state}=preview(t);
  assert.equal(all('.leaf').length,5);
  assert.equal(state().selected.length,2);
  const boxes=all('.check-choice');
  assert.equal(boxes[3].disabled,true);
  boxes[2].click();
  assert.match(get('.verification').textContent,/5 \/ 5/);
  boxes[0].click();
  assert.match(get('.verification').textContent,/4 \/ 5/);
  assert.match(get('.verification').textContent,/Missing required check/);
  get('.verification button[aria-pressed]').click();
  assert.equal(all('.matched').length,3);
  assert.match(get('.matched .chosen').textContent,/Browser/);
  assert.equal(get('.verification tbody tr:nth-child(2)').hidden,true);
  get('.verification tbody button').click();
  assert.equal(get('.verification tbody tr:nth-child(2)').hidden,false);
});
test('prune, restore, portable selection and clipboard fallback',async t=>{
  const {get,state,prune}=preview(t);
  prune('Checkout','Deferred');
  assert.deepEqual(state().kept,['Q1','Q3','Q2']); // 同一上限分支的用例相邻。
  const saved=state();
  assert.equal(saved.cuts[0].reason,'Deferred');
  get('.records button').click();
  assert.equal(state().kept.length,4);
  const file=get('input[type=file]');
  Object.defineProperty(file,'files',{value:[{text:async()=>JSON.stringify(saved)}]});
  await file.onchange();
  assert.deepEqual(state(),saved);
  saved.version='other'; await file.onchange();
  assert.match(get('.notice').textContent,/failed/);
  await get('.copy').onclick();
  assert.equal(get('.manual').hidden,false);
});
test('oversized and rejected saves keep export available',async t=>{
  const {get,prune,state}=preview(t,undefined,{setWidgetState:async()=>{throw Error('offline')}});
  get('.check-choice').click();
  await new Promise(r=>setImmediate(r));
  assert.match(get('.notice').textContent,/sync/);
  get('.notice').textContent='';
  prune('Cart','x'.repeat(17000));
  assert.match(get('.notice').textContent,/sync/);
  prune('Checkout','Deferred');
  assert.equal(state().kept.length,0);
  assert.equal(get('.transfer').hidden,false);
});
test('deferred checks remain available without changing pruning decisions',t=>{
  const {get,all,state}=preview(t,d=>{
    d.checks[1].recommended=false;
    d.cuts=[{ids:['Q1'],reason:'Excluded'}];
  });
  assert.equal(get('.scope-count').textContent,'Analyzed 5 · Pruned 1 · Retained 4');
  assert.match(get('.verification').textContent,/Planned 2 \/ 4/);
  assert.match(get('.verification').textContent,/Outside this run 2 cases/);
  assert.doesNotMatch(get('.verification').textContent,/Missing required check/);
  all('.check-choice')[1].click();
  assert.match(get('.verification').textContent,/Planned 4 \/ 4/);
  assert.deepEqual(state().cuts[0].ids,['Q1']);
  assert.equal(state().kept.length,4);
});
test('recommendations survive deselection and only retained checks are exported',t=>{
  const {get,state,prune}=preview(t,d=>{
    d.selected=[];
    d.checks[0].recommended=true;
  });
  assert.match(get('.verification .viz-badge').textContent,/Recommended 3 cases/);
  assert.deepEqual(state().selected,[]);
  get('.check-choice').click();
  prune('Cart','Out of scope');
  assert.deepEqual(state().selected,[]);
  get('.records button').click();
  assert.deepEqual(state().selected,['Cart limits']);
  assert.equal(state().kept.filter(id=>id.startsWith('Q')).length,1);
  get('.check-choice').click();
  assert.equal(get('.verification .viz-badge').textContent,'Recommended 1 case');
  assert.deepEqual(state().selected,[]);
});
test('recommendations add only retained IDs and preserve manual picks across groups',async t=>{
  const {get,all,state,prune}=preview(t,d=>{
    d.selected=[];
    d.checks[0].recommended=['Q1','Q3'];
    d.checks[1].recommended=false;
    d.checks[2].level=d.checks[0].level;
    d.checks[3].recommended=true;
  });
  assert.equal(all('.verification .level[open]').length,0);
  get('input[aria-label="Order processing · P2"]').click();
  get('.recommend').click();
  assert.deepEqual(state().selected,[{name:'Cart limits',ids:['Q1','Q3']},{name:'Order processing',ids:['P2']}]);
  const group=get('.group-choice');
  assert.equal(group.indeterminate,true);
  assert.equal(get('.check-choice').indeterminate,true);
  const saved=state();
  group.click();
  assert.ok(state().selected.includes('Form feedback'));
  const file=get('input[type=file]');
  Object.defineProperty(file,'files',{value:[{text:async()=>JSON.stringify(saved)}]});
  await file.onchange();
  assert.deepEqual(state(),saved);
  prune('Upper bound','Separate review');
  assert.deepEqual(state().selected,[{name:'Order processing',ids:['P2']}]);
  assert.equal(get('.recommend').hidden,true);
});
test('search does not change scope',t=>{
  const {get,all,state}=preview(t,d=>{
    delete d.checks;
    d.cases=Array.from({length:110},(_,i)=>({...d.cases[0],id:'Case-'+i}));
  });
  const search=get('input[type=search]');
  search.value='Case-109'; search.oninput();
  assert.equal(all('.leaf:not([hidden])').length,1);
  assert.equal(state().kept.length,110);
});
test('execution evidence stays distinct from current selection',t=>{
  const {get}=preview(t,d=>{d.results=[{id:'Q1',check:'Cart limits',status:'pass',evidence:'run 1'}]});
  assert.match(get('.verification').textContent,/Passed 1/);
  get('input[aria-label="Verify Form feedback"]').click();
  assert.match(get('.verification').textContent,/Partial 1/);
  assert.match(get('.leaf').textContent,/run 1/);
});
