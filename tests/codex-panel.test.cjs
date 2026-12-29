// Run with Node's test runner and jsdom available on NODE_PATH.
// Only the Codex window is simulated. Use the plugin's own HTML and stdio server.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const readline = require('node:readline');
const {JSDOM, VirtualConsole} = require('jsdom');
const root = path.resolve(__dirname, '..', '.SYSTEMX');
const plugin = process.env.SYSTEMX_PANEL_PLUGIN || path.join(root, 'Plugin/Codex');
const version = JSON.parse(fs.readFileSync(path.join(plugin, 'plugin.json'))).version;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const dashboardRoutes = {
  agents:'Agents & bots', bots:'Provider accounts', connections:'Advanced settings', setup:'Start New Project'
};

async function waitFor(predicate, label) {
  for (let i = 0; i < 400; ++i) {
    if (predicate()) return;
    await delay(20);
  }
  throw Error('Timeout waiting for ' + label);
}

async function backend(t, directory) {
  const processHandle = spawn(process.env.PYTHON || 'python3', ['-I', '-B',
    path.join(plugin,'server.py'), 'mcp', '--stdio', '--state-dir', path.join(directory,'private')]);
  t.after(() => processHandle.stdin.end());
  const pending = new Map();
  let sequence = 0;
  const lines = readline.createInterface({input: processHandle.stdout});
  lines.on('line', line => {
    const {id, error, result} = JSON.parse(line);
    const request = pending.get(id);
    pending.delete(id);
    if (error) request.reject(Error(error.message));
    else request.resolve(result);
  });
  const request = (method, params) => new Promise((resolve,reject) => {
    const id = ++sequence;
    pending.set(id, {resolve,reject});
    processHandle.stdin.write(JSON.stringify({id, jsonrpc:'2.0', method, params}) + '\n');
  });
  const info = await request('initialize', {protocolVersion:'2025-11-25'});
  assert.equal(info.serverInfo.version, version);
  processHandle.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n');
  const {resources} = await request('resources/list', {});
  assert.deepEqual(resources.map(r => r.name), ['.SYSTEMX Control','.SYSTEMX Control']);
  return {request, resources};
}

async function panel(t, bridge, thread) {
  const {contents} = await bridge.request('resources/read', {uri:bridge.resources[thread ? 1 : 0].uri});
  const errors = [], calls = [];
  const vc = new VirtualConsole();
  vc.on('jsdomError', error => errors.push(error.message));
  const dom = new JSDOM(contents[0].text, {runScripts:'outside-only', pretendToBeVisual:true,
    url:'https://panel.example/', virtualConsole:vc});
  const w = dom.window, doc = w.document, el = id => doc.getElementById(id);
  t.after(() => w.close());
  w.TextEncoder = TextEncoder;
  w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  w.HTMLDialogElement.prototype.close = function () { this.open = false; };
  let dropRead = false;
  const parent = {async postMessage({id, method, params}) {
    if (id === undefined) return;
    const data = {id, jsonrpc:'2.0'};
    try {
      if (method === 'ui/initialize') data.result = {hostCapabilities:{}, hostContext:{theme:'dark'}};
      else if (method === 'tools/call') {
        calls.push(params.name);
        if (!['systemx_open_dashboard','systemx_snapshot','systemx_projects','systemx_settings_read','systemx_commands_read'].includes(params.name)
          || params.name === 'systemx_projects' && !['read','inspect'].includes(params.arguments.operation)) {
          errors.push('Unexpected operation '+params.name);
          throw Error('Only read operations are allowed in this fixture');
        }
        if (dropRead && params.name === 'systemx_snapshot') {
          dropRead = false;
          throw Error('Intentional selection readback interruption');
        }
        data.result = await bridge.request(method, params);
      } else data.result = {};
    } catch (error) { data.error = {code:500,message:error.message}; }
    if (w.document) w.dispatchEvent(new w.MessageEvent('message',{data,source:parent,origin:'https://host.example'}));
  }};
  Object.defineProperty(w,'parent',{value:parent});
  for (const script of doc.scripts) w.eval(script.textContent);
  const ui = w.SystemXControlUI;
  await waitFor(() => ui.getConnection().ready && el('quick-project-select'), 'isolated panel');
  assert.equal(el('plugin-version').textContent, version);
  assert.equal(ui.getSnapshot(), null);
  const input = (field,value,kind='input') => {
    field.value = value;
    field.dispatchEvent(new w.Event(kind,{bubbles:true}));
  };
  const stage = target => {
    ui.openProjectPicker();
    const select = el('quick-project-select');
    const option = [...select.options].find(o=>o.title===target);
    assert.ok(option,'expected exact folder in recents for '+target+' among '+[...select.options].map(o=>o.title).join(', '));
    input(select, option.value, 'change');
    assert(el('quick-project-pending').textContent.includes(target));
    return option.textContent;
  };
  const open = async target => {
    el('quick-project-open').click();
    await waitFor(()=>ui.getSnapshot()?.scope.projectRoot === target && ui.getConnection().ready, 'open '+target);
    assert.equal(ui.getConnection().writable,false);
    assert.equal(el('folder-current').textContent,target);
    assert(!el('folder-open-label').hidden);
  };
  const refresh = async () => {
    const button = el('refresh-button'), before = el('view-title').textContent;
    assert(!button.disabled);
    button.focus();
    button.click();
    await waitFor(()=>!button.disabled,'Refresh finished');
    assert.equal(el('view-title').textContent,before);
    assert.equal(doc.activeElement.id,'refresh-button');
    assert.equal(el('notice').textContent, ui.getSnapshot() ? 'Project records refreshed.' : 'Panel refreshed. No project is open.');
  };
  const route = name => w.dispatchEvent(new w.MessageEvent('message', {source:parent,
    origin:'https://host.example', data:{jsonrpc:'2.0',method:'ui/notifications/host-context-changed',
      params:{'openai/deepLink':{url:'/'+name}}}}));
  return {ui,el,doc,calls,errors,stage,open,input,refresh,route,interrupt:()=>{dropRead=true;}};
}

const queries = {
  Codex:'provider-accounts', Muse:'provider-accounts', Grok:'provider-accounts',
  Gemini:'provider-accounts', 'GitHub Copilot':'provider-accounts', account:'provider-accounts',
  permissions:'agenda', update:'lifecycle', backup:'lifecycle', Markdown:'documents',
  'set up':'new-project', setup:'new-project', worker:'worker-jobs'
};
async function navigation(t, p) {
  const {el,doc,ui,calls,input}=p;
  const sections = [...doc.querySelectorAll('#navigation [data-view]')].map(b=>b.dataset.view);
  assert.equal(sections.length,14);
  if(doc.documentElement.dataset.entry==='global') {
    for(const [name,heading] of Object.entries(dashboardRoutes)){
      p.route(name);
      assert.equal(el('view-title').textContent,heading);
      await p.refresh();
    }
  }
  for(const section of sections) {
    if (section!=='quick' && doc.documentElement.dataset.presentation==='quick')
      el('advanced-controls-button').click();
    doc.querySelector('[data-view="'+section+'"]').click();
    assert.equal(doc.querySelector('[data-view][aria-current=page]').dataset.view,section);
    assert(!el('notice').dataset.refresh,'stale Refresh notice');
    const disclosure = el('folder-picker').open;
    await p.refresh();
    assert.equal(el('folder-picker').open,disclosure);
    assert.equal(doc.querySelector('[data-view][aria-current=page]').dataset.view,section);
  }
  t.diagnostic([doc.documentElement.dataset.entry,ui.getSnapshot()?'bound':'unbound','Refresh passed',...sections].join(' '));
  await ui.openAdvanced('easy',false);
  for(const [query,destination] of Object.entries(queries)){
    const count=calls.length;
    input(doc.querySelector('[name=easy-search]'),query);
    const match=doc.querySelector('[data-destination]');
    assert.equal(match?.dataset.destination,destination,query);
    assert.equal(calls.length,count,'Filtering issued a tool call');
    match.focus();
    match.click();
    assert.equal(doc.querySelector('[data-view][aria-current=page]').dataset.view,destination);
    doc.querySelector('[data-view=easy]').click();
  }
  const filter=doc.querySelector('[name=easy-search]');
  const count=calls.length;
  input(filter,'Slack');
  assert.match(el('content').textContent,/Slack BOT Chat is planned/);
  assert.equal(doc.querySelector('[data-destination]'),null);
  assert.equal(calls.length,count,'Filtering issued a tool call');
  input(filter,'Muse');
  await p.refresh();
  assert.equal(doc.querySelector('[name=easy-search]').value,'Muse');
  doc.querySelector('[data-destination=provider-accounts]').click();
  assert.equal(el('view-title').textContent,'Provider accounts');
  await ui.openAdvanced('easy',false);
  input(doc.querySelector('[name=easy-search]'),'');
  el('folder-picker').open=false;
  doc.querySelector('[data-destination=picker]').click();
  assert(el('folder-picker').open);
  assert.equal(doc.activeElement.id,'quick-project-select');
  assert(!el('workspace-dialog').open);
}
test('keyboard, field feedback and setup keep the project read-only', async t => {
  const directory = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'systemx-fields-')));
  t.after(()=>fs.rmSync(directory,{recursive:true,force:true}));
  const bridge = await backend(t,directory);
  const {ui,el,doc,calls,input,errors} = await panel(t,bridge,false);
  const described = field => (field.getAttribute('aria-describedby')||'').split(/\s+/).filter(Boolean).map(id=>{
    assert.ok(el(id),'Missing field description '+id);
    return el(id).textContent;
  });
  const invalid = field => {
    assert.equal(field.getAttribute('aria-invalid'),'true');
    assert.equal(doc.activeElement,field);
    assert.ok(described(field).at(-1).length);
  };
  ui.openProjectPicker();
  const pathInput=el('quick-project-path');
  input(pathInput,'relative/path');
  el('quick-project-open').click();
  invalid(pathInput);
  assert.match(described(pathInput).at(-1),/absolute/);
  input(pathInput,'');
  assert.equal(pathInput.hasAttribute('aria-invalid'),false);
  assert.equal(pathInput.getAttribute('aria-describedby'),'quick-project-pending');

  await ui.openAdvanced('new-project',false);
  const target=doc.querySelector('input[name=target]'), name=target.form.elements.name;
  const help=described(target);
  target.form.requestSubmit();
  invalid(target);
  assert.equal(name.getAttribute('aria-invalid'),'true');
  input(name,'Test only');input(target,'relative');
  target.form.requestSubmit();
  invalid(target);
  assert.match(described(target).at(-1),/absolute/);
  input(target,directory);
  assert.deepEqual(described(target),help);
  target.form.requestSubmit();
  assert.equal(doc.activeElement.name,'purpose');
  const back=[...el('content').querySelectorAll('button')].find(b=>b.textContent==='Back to folder');
  back.click();
  assert.equal(doc.activeElement.name,'target');
  assert.equal(doc.activeElement.value,directory);
  const opener=el('select-project-button');
  opener.focus();opener.click();
  const guard=el('project-switch-dialog');
  assert.ok(guard.open);
  assert.equal(doc.activeElement,el('project-switch-cancel'));
  assert.match(described(guard)[0],/unsaved/);
  const tab=(shiftKey=false,extra={})=>{
    const event=new doc.defaultView.KeyboardEvent('keydown',{key:'Tab',bubbles:true,cancelable:true,shiftKey,...extra});
    doc.activeElement.dispatchEvent(event);
    return event.defaultPrevented;
  };
  assert.equal(tab(),false,'native Tab between controls');
  assert.equal(tab(true),true);
  assert.equal(doc.activeElement,el('project-switch-confirm'));
  assert.equal(tab(false,{ctrlKey:true}),false,'leave host shortcuts intact');
  assert.equal(tab(),true);
  assert.equal(doc.activeElement,el('project-switch-cancel'));
  el('project-switch-confirm').disabled=true;
  assert.equal(tab(),true,'only the keep action is available');
  assert.equal(doc.activeElement,el('project-switch-cancel'));
  el('project-switch-confirm').disabled=false;
  guard.dispatchEvent(new doc.defaultView.Event('cancel',{cancelable:true}));
  assert.equal(doc.activeElement,opener);
  assert.equal(doc.querySelector('input[name=target]').value,directory);
  const preview=el('preview-dialog');
  preview.showModal();
  el('apply-button').hidden=true;
  el('preview-close').focus();
  assert.equal(tab(true),true);
  assert.equal(doc.activeElement,el('preview-back'));
  assert.equal(tab(),true);
  assert.equal(doc.activeElement,el('preview-close'));
  preview.close();
  el('apply-button').hidden=false;
  assert.equal(ui.getSnapshot(),null);
  assert.equal(ui.getConnection().writable,false);
  assert.equal(calls.filter(name=>name.endsWith('_apply')||name.endsWith('_preview')).length,0);
  assert.deepEqual(errors,[]);
});

test('two isolated panels retain section, search, exact folder and write guard', {timeout:120000}, async t => {
  const base=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'systemx-panel-')));
  t.after(()=>fs.rmSync(base,{recursive:true,force:true}));
  const fixtures=process.env.SYSTEMX_PANEL_FIXTURES || base;
  const [a,b,decoy]=['a/recent-project','b/switch-b','decoy/recent-project'].map(suffix=>path.join(fixtures,suffix));
  if(fixtures===base){
    // Only use the release inventory. Never copy local project or secret files.
    const files=JSON.parse(fs.readFileSync(path.join(root,'config/distribution.json'))).files;
    for(const dir of [a,b,decoy]) for(const name of Object.keys(files)) {
      assert(!path.isAbsolute(name) && !name.split(/[\\/]/).includes('..'));
      const file=path.join(dir,'.SYSTEMX',name);
      fs.mkdirSync(path.dirname(file),{recursive:true});
      fs.copyFileSync(path.join(root,name),file);
    }
  }
  const bridge=await backend(t,base);
  const first=await panel(t,bridge,false), other=await panel(t,bridge,true);
  for (const p of [first,other]) {
    await navigation(t,p);
    const target = p===first ? b : decoy;
    await p.ui.selectNativeScope({target,allowWrites:false});
    await navigation(t,p);
    assert.equal(p.ui.getSnapshot().scope.projectRoot,target);
  }
  const {ui,doc,el,input,stage,open}=first;
  const reload = async p => {
    await waitFor(()=>!p.el('quick-project-reload').disabled,'selection read');
    // A native select deliberately freezes its options until focus leaves.
    p.el('quick-project-reload').focus();
    p.el('quick-project-reload').click();
    await waitFor(()=>!p.el('quick-project-reload').disabled,'project list');
  };
  for(const order of [[a,b,decoy],[decoy,b,a]]){
    for(const target of order) await other.ui.selectNativeScope({target,allowWrites:false});
    const separate=other.ui.getSnapshot().scope.projectRoot;
    await reload(first);
    assert.match(stage(a),/^a \/ recent-project/);
    assert.equal(ui.getSnapshot().scope.projectRoot,b);
    await pRefreshWhileStaged();
    await open(a);
    assert.equal(other.ui.getSnapshot().scope.projectRoot,separate);
    assert.equal(other.ui.getConnection().writable,false);
    await reload(first);stage(b);await open(b);
  }
  async function pRefreshWhileStaged(){
    await first.refresh();
    assert(el('quick-project-pending').textContent.includes(a));
    assert.equal(ui.getSnapshot().scope.projectRoot,b);
  }
  const fresh=await panel(t,bridge,true);
  await waitFor(()=>fresh.el('quick-project-check'),'last used folder');
  assert.equal(fresh.ui.getSnapshot(),null);
  fresh.el('quick-project-check').click();
  assert(fresh.el('quick-project-pending').textContent.includes(b));
  await waitFor(()=>/present/.test(fresh.el('quick-project-folder-status').textContent),'inspection');
  assert.equal(fresh.ui.getSnapshot(),null);
  await ui.openAdvanced('new-project',false);
  input(doc.querySelector('#content input[name=target]'),path.join(base,'unsaved'));
  await first.refresh();
  assert.equal(doc.querySelector('#content input[name=target]').value,path.join(base,'unsaved'));
  stage(a);el('quick-project-open').click();
  assert(el('project-switch-dialog').open);
  el('project-switch-cancel').click();
  assert.equal(doc.querySelector('#content input[name=target]').value,path.join(base,'unsaved'));
  assert.equal(ui.getSnapshot().scope.projectRoot,b);
  // Use only generated, private copies for writable-session failure tests.
  const own=path.join(base,'writable-copy');
  fs.cpSync(path.join(a,'.SYSTEMX'),path.join(own,'.SYSTEMX'),{recursive:true,dereference:false});
  const invalid=path.join(base,'missing');
  for(const recovery of ['retry','access']){
    await fresh.ui.selectNativeScope({target:own,allowWrites:true});
    assert(fresh.ui.getConnection().writable);
    await assert.rejects(fresh.ui.selectNativeScope({target:invalid}),/current scope remains/);
    assert.equal(fresh.ui.getSnapshot().scope.projectRoot,own);
    fresh.interrupt();
    await assert.rejects(fresh.ui.selectNativeScope({target:invalid}),/unverified/);
    assert.equal(fresh.ui.getSnapshot(),null);
    assert.equal(fresh.el('record-revision').title,'');
    assert(fresh.el('apply-button').disabled);
    assert.equal(fresh.ui.getConnection().writable,false);
    assert.equal(fresh.doc.activeElement.id,'retry-verification');
    if (recovery==='retry') {
      fresh.el('retry-verification').click();
      await waitFor(()=>fresh.ui.getConnection().ready,'retry');
      assert.equal(fresh.ui.getSnapshot().scope.projectRoot,own);
    } else {
      [...fresh.el('content').querySelectorAll('button')].find(btn=>btn.textContent.includes('Project access')).click();
      const form=fresh.el('workspace-dialog').querySelector('form');
      input(form.querySelector('[name=target]'),a);
      form.requestSubmit();
      await waitFor(()=>fresh.ui.getConnection().ready,'reconnect');
      assert.equal(fresh.ui.getSnapshot().scope.projectRoot,a);
      assert.equal(fresh.ui.getConnection().writable,false);
    }
  }
  for(const p of [first,other,fresh]) assert.deepEqual(p.errors,[]);
  t.diagnostic('Both recent orders, pending path across Refresh, Cancel, suggestion check, recovery via Retry and Project access passed.');
});
