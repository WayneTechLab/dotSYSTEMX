/* .SYSTEMX Control. Native MCP Apps transport; no external resources or storage. */
"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const STATES = ["todo", "in_progress", "blocked", "needs_review", "done", "cancelled"];
  const TRANSITIONS = {todo:["in_progress","blocked","cancelled"],in_progress:["todo","blocked","needs_review","cancelled"],blocked:["todo","in_progress","cancelled"],needs_review:["in_progress","blocked","done","cancelled"],done:["todo"],cancelled:["todo"]};
  const LABELS = {todo:"To do",in_progress:"In progress",blocked:"Blocked",needs_review:"Needs review",done:"Accepted",cancelled:"Cancelled"};
  const TITLES = {quick:"Project controls",overview:"Overview",tasks:"Tasks & evidence",agents:"Agents & bots",agenda:"Agenda & access",context:"Context & handoff"};
  const ROLE_COPY = {
    "agent.0":["Agent 0","Coordinate the objective, canonical tasks, integration and acceptance."],
    "agent.x":["Agent X","Retain original event times, evidence and due-item records."],
    "agent.y":["Agent Y","Carry one authorized task to a selected installed CLI provider."],
    "agent.z":["Agent Z","Review supplied evidence with the fixed 100-question policy."],
    "agent.a":["Agent Alpha","Select bounded detail from the ten AUTOBOT references."],
    "agent.b":["Agent Beta","Record named BOT/DOT identities, scope and task references."],
    "agent.1":["Agent1","Provide advisory security/access questions and bounded findings."]
  };
  const ICONS = {
    overview:["M3 3h7v7H3z","M14 3h7v7h-7z","M3 14h7v7H3z","M14 14h7v7h-7z"],
    tasks:["M7 4h14v17H3V4h4","M8 2h8v5H8z","m7 12 2 2 4-4","M14 17h4"],
    agents:["M7 8h10a3 3 0 0 1 3 3v9H4v-9a3 3 0 0 1 3-3Z","M12 3v5","M9 13h.01","M15 13h.01","M8 17h8","M1 12h3","M20 12h3"],
    settings:["M4 4v16","M12 4v16","M20 4v16","M1 8h6","M9 16h6","M17 10h6"],
    context:["M12 5c-3-2-6-2-10-2v16c4 0 7 0 10 2 3-2 6-2 10-2V3c-4 0-7 0-10 2Z","M12 5v16"],
    refresh:["M20 7v5h-5","M4 17v-5h5","M6 7a7 7 0 0 1 12-2l2 3","M18 17a7 7 0 0 1-12 2l-2-3"],
    plus:["M12 5v14","M5 12h14"],
    arrow:["M4 12h16","m14 6 6 6-6 6"],
    check:["m5 12 4 4L19 6"],
    shield:["m12 2 9 4-1 9-8 7-8-7-1-9 9-4Z","m7 12 3 3 7-7"],
    focus:["M8 2H2v6","M16 2h6v6","M2 16v6h6","M22 16v6h-6","M8 12h8","M12 8v8"],
    clock:["M12 8v5l4 2","M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z"],
    connect:["M8 3H3v5h5V3Z","M21 16h-5v5h5v-5Z","M5 8v9h6v-9h8v8"],
    copy:["M8 8h13v13H8z","M16 8V3H3v13h5"],
    file:["M4 2h11l5 5v15H4V2Z","M15 2v5h5","M8 12h8","M8 16h8"],
    list:["M9 5h12","M9 12h12","M9 19h12","M3 5h.01","M3 12h.01","M3 19h.01"],
    folder:["M2 5h8l3 3h9v13H2V5Z","M2 12h20"],
    warning:["m12 2 11 20H1L12 2Z","M12 8v6","M12 18h.01"],
    globe:["M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z","M2 12h20","M12 2c-5 5-5 15 0 20 5-5 5-15 0-20Z"]
  };
  const tokenParams=new URLSearchParams(window.location.hash.slice(1));
  const pairedToken=tokenParams.get("token")||"";
  if(pairedToken){tokenParams.delete("token");window.history.replaceState(null,"",window.location.pathname+window.location.search+(tokenParams.toString()?"#"+tokenParams.toString():""));}
  const extraPanels=new Map();
  const TOOL_ALLOWLIST=new Set(["systemx_open_dashboard","systemx_snapshot","systemx_preview","systemx_apply","systemx_settings_read","systemx_settings_preview","systemx_settings_apply","systemx_commands_read","systemx_request_context","systemx_publish_context","systemx_projects"]);
  const nativeDocument=window.parent!==window;
  const state = {snapshot:null,setup:null,view:nativeDocument?"quick":"overview",presentation:nativeDocument?"quick":"advanced",entry:document.documentElement.dataset.entry==="thread"?"thread":"global",busy:false,search:"",owner:"",status:"",preview:null,returnFocus:null,bridgeReady:false,transport:null,controlSessionId:null,bindingEpoch:0,bindingVerified:false,hostOrigin:"*",hostCapabilities:{},hostContext:{},contextWait:null,contextRequest:null,contextDraftAttempt:null,contextTimer:null,disposed:false,rpcId:0,pending:new Map()};
  let sizeObserver=null,sizeTimer=null,pendingHeight=null,lastHeight=null;
  let previewReturnFocus=null,switchReturnFocus=null,refreshSequence=0;
  let verificationFailed=false;
  const refreshRequests=new Map();
  const PROJECT_CATALOG_STALE_MS=5*60*1000;
  const PROJECT_AUTO_RELOAD_DEBOUNCE_MS=350;
  const PROJECT_AUTO_RELOAD_MIN_MS=2000;
  const PROJECT_INSPECT_DEBOUNCE_MS=280;
  const projects={data:null,loading:false,autoLoading:false,autoReadSequence:null,error:"",readSequence:0,pathDraft:null,stagedChoice:null,browser:null,browserLoading:false,browserSequence:0,editSequence:0,saving:false,attempt:null,request:null,pollTimer:null,autoReloadTimer:null,freshnessTimer:null,paintTimer:null,paintPending:false,lastLocalReadAt:0,pathEdited:false,detailsOpen:false,pendingSwitch:null};
  let folderInspection=null,folderInspectionTimer=null;
  // Drafts belong to one form or retained panel record, never to a global sticky
  // input flag. Keep edited values across readback renders, including a failed
  // preview's refresh, and retire only the exact values a confirmed Apply saved.
  const formDrafts=new Map(),draftForms=new WeakMap(),retainedDrafts=new Set();
  function draftControls(form,controls) {
    return Array.from(controls||form.elements).filter(control=>control.matches("input,textarea,select")&&control.name&&!control.readOnly&&!control.disabled);
  }
  function controlDraftValue(control) {return ["checkbox","radio"].includes(control.type)?control.checked:control.multiple?JSON.stringify(Array.from(control.selectedOptions,option=>option.value)):control.value;}
  function draftValues(controls) {
    const counts=new Map();return new Map(controls.map(control=>{const name=JSON.stringify([control.name,control.type,...(["checkbox","radio"].includes(control.type)?[control.value]:[])]),index=counts.get(name)||0;counts.set(name,index+1);return [name+"|"+index,controlDraftValue(control)];}));
  }
  function draftChanged(record) {return Array.from(record.values).some(([key,value])=>value!==record.baseline.get(key));}
  function syncFormDraft(record) {
    if(record.form.isConnected)record.values=draftValues(record.controls);
    return record;
  }
  function trackFormDraft(form,key,controls) {
    const inputs=draftControls(form,controls),initial=draftValues(inputs),previous=formDrafts.get(key);
    if(previous)syncFormDraft(previous);
    const record={key,form,controls:inputs,baseline:new Map(initial),values:new Map(initial),lineage:previous?.lineage||{}};
    if(previous&&draftChanged(previous)) {
      Array.from(initial.keys()).forEach((name,index)=>{
        const control=inputs[index],value=previous.values.get(name);
        const sourceGuard=["expectedSha256","expectedRevision"].includes(control.name);
        if(!previous.values.has(name)||!sourceGuard&&value===previous.baseline.get(name))return;
        if(["checkbox","radio"].includes(control.type))control.checked=value===true;
        else if(control.multiple){const selected=new Set(JSON.parse(value));Array.from(control.options).forEach(option=>{option.selected=selected.has(option.value);});}
        else control.value=value;
        record.baseline.set(name,previous.baseline.get(name));
      });
      record.values=draftValues(inputs);
    }
    formDrafts.set(key,record);draftForms.set(form,record);return form;
  }
  function captureFormDraft(form) {
    const record=form&&draftForms.get(form);
    if(!record||formDrafts.get(record.key)!==record)return null;
    syncFormDraft(record);return {record,values:new Map(record.values),epoch:state.bindingEpoch,sessionId:state.controlSessionId};
  }
  function settleFormDraft(ticket) {
    if(!ticket||ticket.epoch!==state.bindingEpoch||ticket.sessionId!==state.controlSessionId)return;
    const record=formDrafts.get(ticket.record.key);if(!record||record.lineage!==ticket.record.lineage)return;
    syncFormDraft(record);record.baseline=new Map(ticket.values);
    if(!draftChanged(record))formDrafts.delete(record.key);
  }
  function setRetainedDraft(key,dirty) {if(dirty)retainedDrafts.add(key);else retainedDrafts.delete(key);}
  function hasDirtyDrafts({keepSetupDraft=false}={}) {
    return Array.from(retainedDrafts).some(key=>!keepSetupDraft||key!=="setup")||Array.from(formDrafts.values()).some(record=>draftChanged(syncFormDraft(record)));
  }
  function clearDrafts({keepSetupDraft=false}={}) {formDrafts.clear();for(const key of retainedDrafts)if(!keepSetupDraft||key!=="setup")retainedDrafts.delete(key);}
  function discardDialogDrafts() {
    $("workspace-dialog").querySelectorAll("form").forEach(form=>{
      const record=draftForms.get(form);if(!record||formDrafts.get(record.key)!==record)return;
      const ticket=state.preview?.draft;
      if(ticket&&ticket.epoch===state.bindingEpoch&&ticket.sessionId===state.controlSessionId&&ticket.record.key===record.key&&ticket.record.lineage===record.lineage){state.preview=null;$("preview-dialog").close();}
      formDrafts.delete(record.key);
    });
  }
  function node(tag, className, text) {
    const n = document.createElement(tag);
    if (className) n.className = className;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 24 24"); svg.setAttribute("fill","none"); svg.setAttribute("stroke","currentColor");
    svg.setAttribute("stroke-width","1.7"); svg.setAttribute("stroke-linecap","round"); svg.setAttribute("stroke-linejoin","round"); svg.setAttribute("aria-hidden","true");
    for (const d of ICONS[name] || ICONS.file) { const p=document.createElementNS(svg.namespaceURI,"path");p.setAttribute("d",d);svg.append(p); }
    return svg;
  }
  function button(label, action, className="button button-quiet", iconName) {
    const b=node("button",className);b.type="button";
    if (iconName)b.append(icon(iconName));
    b.append(node("span","",label));if(action)b.addEventListener("click",action);return b;
  }
  function badge(label,tone="muted") { return node("span","badge badge-"+tone,label); }
  function arr(value,key) {return Array.isArray(value)?value:(value && Array.isArray(value[key])?value[key]:[]);}
  function tasks() {return arr(state.snapshot?.tasks,"tasks");}
  function agents() {return arr(state.snapshot?.agents,"agents");}
  function actor(a) {return a?.actorId || a?.actor || a?.id || "";}
  function text(value,fallback="—") {return value===undefined||value===null||value===""?fallback:String(value);}
  function short(value) {return typeof value==="string"&&value.length>15?value.slice(0,12)+"…":text(value);}
  function lines(value) {return String(value||"").split(/\r?\n/).map(s=>s.trim()).filter(Boolean);}
  function date(value) {if(!value)return "Not recorded";const d=new Date(value);return Number.isNaN(d.getTime())?String(value):d.toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"});}
  function notify(message,tone="info",warnings=[]) {
    const notice=$("notice"),details=Array.isArray(warnings)?warnings:[];
    delete notice.dataset.refresh;
    notice.replaceChildren(document.createTextNode(message));notice.dataset.tone=tone;notice.hidden=!message;
    if(details.length)notice.append(node("p","","Warnings:"),list(details));
    // A modal makes the rest of the document inert, including live regions.
    const feedback=$("dialog-feedback"),problem=tone==="error"||tone==="warning";
    const inDialog=$("workspace-dialog").open&&problem;
    const words=[message,...details].filter(Boolean).join(" ");
    feedback.dataset.tone=tone;
    feedback.textContent=inDialog?words:"";
    $("announce-error").textContent=!inDialog&&tone==="error"?words:"";
    $("announce").textContent=!inDialog&&tone!=="error"?words:"";
  }
  function currentRefreshes() {return Array.from(refreshRequests.values()).filter(request=>!state.disposed&&request.epoch===state.bindingEpoch&&request.sessionId===state.controlSessionId).length;}
  function errorMessage(error) {return error?.message || "The plugin could not complete this request.";}
  function safeLink(href,label) {
    try {const u=new URL(href);if(u.protocol!=="https:")return node("span","",label);}
    catch {return node("span","",label);}
    const a=node("a","",label);a.href=href;a.target="_blank";a.rel="noopener noreferrer";return a;
  }
  function empty(title,description,iconName="folder",action,heading="h3") {
    const box=node("div","empty-state");const i=node("span","empty-icon");i.append(icon(iconName));
    box.append(i,node(heading,"",title),node("p","",description));if(action)box.append(action);return box;
  }
  function panel(title,subtitle,children=[],action) {
    const box=node("section","panel"),head=node("div","panel-header"),copy=node("div");
    copy.append(node("h2","panel-title",title));if(subtitle)copy.append(node("p","panel-subtitle",subtitle));
    head.append(copy);if(action)head.append(action);box.append(head,...children);return box;
  }
  function list(items,emptyMessage="No entries recorded.") {
    if(!Array.isArray(items)||!items.length)return node("p","muted",emptyMessage);
    const ul=node("ul","detail-list");items.forEach(x=>ul.append(node("li","",typeof x==="string"?x:JSON.stringify(x))));return ul;
  }
  function definition(label,value,mono=false) {
    const cell=node("dl","scope-cell");cell.append(node("dt","scope-label",label),node("dd","scope-value"+(mono?" mono":""),text(value)));return cell;
  }
  function updateProjectPickerControls() {
    const locked=state.busy||!state.bindingVerified;
    const disabled=(id,value)=>{const control=$(id);if(control)control.disabled=value;};
    disabled("quick-project-select",locked||projects.saving);
    disabled("quick-project-browse",locked||projects.browserLoading);
    disabled("quick-project-open",locked);
    disabled("quick-project-check",locked);
    disabled("quick-project-add-systemx",locked);
    disabled("quick-codex-refresh",locked||projects.saving||projects.attempt!==null);
    disabled("quick-project-reload",locked||projects.loading||projects.saving);
    document.querySelectorAll("#quick-project-slots button").forEach(control=>{control.disabled=locked||projects.saving;});
  }
  function renderHeader() {
    const s=state.snapshot,scope=s?.scope||{};
    $("plugin-version").textContent=s?.pluginVersion || state.setup?.pluginVersion || "0.1.0-rc.1";
    $("quick-version").textContent=$("plugin-version").textContent;
    document.documentElement.dataset.presentation=state.presentation;
    $("quick-controls-button").hidden=state.presentation==="quick";
    $("advanced-controls-button").hidden=state.presentation==="advanced";
    $("scope-strip").hidden=!s;
    $("revision-toggle").hidden=!s||state.presentation==="quick";
    $("scope-name").textContent=s ? ((scope.kind==="project"?"Child · ":"Root · ")+text(scope.name,".SYSTEMX")):"No project selected";
    $("scope-name").title=scope.recordsPath||"";
    $("template-version").textContent=text(scope.templateVersion);
    $("record-revision").textContent=short(s?.revision);$("record-revision").title=s?.revision||"";
    const mode=$("write-mode"),setupWritable=state.setup?.writable===true;mode.textContent=s?(scope.writable?"Reviewed changes enabled":"Read-only session"):state.setup?(setupWritable?"Reviewed setup enabled":"Panel is read-only"):"Awaiting scope";
    if(verificationFailed)mode.textContent="Project unverified · Editing off";
    mode.className="badge badge-"+(scope.writable||setupWritable?"teal":"muted");
    $("task-nav-count").hidden=!s;
    $("task-nav-count").textContent=s?String(tasks().length):"";
    $("new-task-button").hidden=!s||!["overview","tasks"].includes(state.view);
    $("new-task-button").disabled=!s||state.busy;$("refresh-button").disabled=!state.bridgeReady||state.busy||currentRefreshes()>0||(state.transport==="native"&&!state.bindingVerified);
    $("content").setAttribute("aria-busy",String(state.busy||currentRefreshes()>0));
    ["preview-close","preview-back","project-switch-cancel","project-switch-confirm"].forEach(id=>{$(id).disabled=state.busy;});
    $("select-project-button").hidden=state.transport!=="native";
    $("select-project-button").disabled=!state.bridgeReady||state.busy;
    $("view-title").textContent=TITLES[state.view];
    document.querySelectorAll("[data-view]").forEach(b=>b.setAttribute("aria-current",b.dataset.view===state.view?"page":"false"));
    updateProjectPickerControls();
  }
  function showConnectionState(message) {
    // Keep the visible status above the host composer. The existing live
    // region handles announcements without reading this message twice.
    const status=$("connection-state");
    status.textContent=message;
    status.hidden=false;
  }
  function acceptSnapshot(value,{keepSetupDraft=false}={}) {
    const s=value?.result?.snapshot || value?.snapshot || value;
    const previousPath=state.snapshot?.scope?.recordsPath||null,nextPath=s?.scope?.recordsPath||null;
    // Project creation also rebinds the server. Invalidate older reads when its
    // authoritative result selects a different records path, even without the
    // explicit Select project form.
    if(state.transport==="native"&&(s?.setupRequired===true||s?.scope)&&previousPath!==nextPath){stopContextPoll(true);invalidateProjectNavigation(s?.scope?.projectRoot??null);state.bindingEpoch+=1;}
    if((s?.setupRequired===true||s?.scope)&&previousPath!==nextPath){clearDrafts({keepSetupDraft});window.dispatchEvent(new CustomEvent("systemx:scope-changed",{detail:{previousPath,nextPath,keepSetupDraft}}));}
    if(s?.setupRequired===true){
      // Only a first, unbound paired page defaults to setup. Refresh and
      // project verification never choose a destination for the user.
      if(state.transport==="paired"&&!state.setup&&!state.snapshot&&extraPanels.has("new-project"))state.view="new-project";
      state.snapshot=null;state.setup=s;state.preview=null;$("read-time").textContent="Not yet observed";
      if($("preview-dialog").open)$("preview-dialog").close();
      if($("workspace-dialog").open)closeDialog();
      showConnectionState("Connected to the local plugin.");render();return true;
    }
    if(!s||typeof s!=="object"||!Array.isArray(s.tasks)||!s.scope||typeof s.revision!=="string")return false;
    if(state.snapshot?.scope?.recordsPath&&state.snapshot.scope.recordsPath!==s.scope.recordsPath){
      state.preview=null;state.search="";state.owner="";state.status="";
      if($("preview-dialog").open)$("preview-dialog").close();
      if($("workspace-dialog").open)closeDialog();
    }
    state.snapshot=s;state.setup=null;$("read-time").textContent=new Date().toLocaleTimeString(undefined,{hour:"2-digit",minute:"2-digit",second:"2-digit"});
    showConnectionState("Observed local records · "+short(s.revision));render();return true;
  }
  function setView(view,{focus=true}={}) {
    if(!TITLES[view])return;
    if(state.view!==view&&$("notice").dataset.refresh)notify("");
    $("section-toggle").setAttribute("aria-expanded","false");
    if(state.view!==view)$("folder-picker").open=view==="quick"&&!state.snapshot;
    state.view=view;render();
    if(focus){
      const heading=$("view-title");
      heading.focus({preventScroll:true});
      heading.scrollIntoView?.({block:"nearest"});
    }
  }
  function render() {
    renderHeader();
    renderProjectNavigation({preservePickerFocus:true});
    if(verificationFailed){
      const actions=node("div","form-actions");
      const retry=button("Retry verification",retryVerification,"button button-primary","refresh");
      retry.id="retry-verification";retry.disabled=state.busy;
      const reconnect=button("Reconnect through Project access",openProjectSelection,"button button-quiet","folder");
      reconnect.disabled=state.busy;
      actions.append(retry,reconnect);
      $("content").replaceChildren(empty("Project connection lost","Editing is off until the plugin verifies which project is open. Retry to check the current connection, or choose a folder through Project access.","warning",actions,"h2"));
      return;
    }
    if(!state.snapshot&&!extraPanels.has(state.view)&&state.view!=="quick"){
      if(state.setup){
        const title=state.view==="agents"?"View the roster and manage agent roles":"View project records";
        const help=state.transport==="native"?"Expand Select project above to open a folder read-only.":"Open a project through the Codex dashboard tool.";
        $("content").replaceChildren(empty(title,help,"folder",null,"h2"));
      }
      return;
    }
    const content=$("content");content.replaceChildren();
    const primary={quick:renderQuick,overview:renderOverview,tasks:renderTasks,agents:renderAgents,agenda:renderAgenda,context:renderContext}[state.view];
    if(primary&&(state.snapshot||state.view==="quick"))primary(content);
    else {
      try {const result=extraPanels.get(state.view)?.render(content,state.snapshot);if(result&&typeof result.catch==="function")result.catch(error=>notify(errorMessage(error),"error"));}
      catch(error){notify(errorMessage(error),"error");}
    }
    updateProjectPickerControls();
  }
  function capabilityObject(value){return value!==null&&typeof value==="object"&&!Array.isArray(value);}
  function canDraftMessage(){return capabilityObject(state.hostCapabilities?.message?.text)&&capabilityObject(state.hostCapabilities?.experimental?.["openai/message"]);}
  function canShareContext(){return capabilityObject(state.hostCapabilities?.updateModelContext?.text);}
  function openDashboardRoute(link) {
    if(state.entry!=="global")return;
    const views=new Map([["/agents","agents"],["/bots","provider-accounts"],
      ["/connections","settings"],["/setup","new-project"]]);
    const view=views.get(link?.url);
    if(view){
      const moveFocus=$("content").contains(document.activeElement);
      state.presentation="advanced";setView(view,{focus:moveFocus});
    }
  }
  function applyHostContext(update) {
    if(!update||typeof update!=="object"||Array.isArray(update))return;
    const previous=state.hostContext;
    state.hostContext={...previous,...update};
    if(update.containerDimensions&&typeof update.containerDimensions==="object")state.hostContext.containerDimensions={...previous.containerDimensions,...update.containerDimensions};
    if(update.styles&&typeof update.styles==="object")state.hostContext.styles={...previous.styles,...update.styles,variables:{...previous.styles?.variables,...update.styles.variables}};
    if(update.safeAreaInsets&&typeof update.safeAreaInsets==="object")state.hostContext.safeAreaInsets={...previous.safeAreaInsets,...update.safeAreaInsets};
    const theme=state.hostContext.theme;
    if(theme==="light"||theme==="dark")document.documentElement.dataset.hostTheme=theme;
    const mode=state.hostContext.displayMode;
    if(mode==="inline"||mode==="fullscreen")document.documentElement.dataset.hostDisplayMode=mode;
    const dimensions=state.hostContext.containerDimensions;
    if(dimensions&&typeof dimensions==="object"&&Number.isFinite(dimensions.width))document.documentElement.dataset.hostWidth=String(Math.max(0,Math.round(dimensions.width)));
    const insets=state.hostContext.safeAreaInsets||{};
    for(const side of ["top","right","bottom","left"]){
      const n=insets[side];if(typeof n==="number"&&Number.isFinite(n)&&n>=0&&n<=256)document.documentElement.style.setProperty("--host-safe-"+side,n+"px");
    }
    const variables=state.hostContext.styles?.variables;
    if(variables&&typeof variables==="object")for(const [key,value] of Object.entries(variables)){
      if(/^--[a-zA-Z0-9-]{1,80}$/.test(key)&&typeof value==="string"&&value.length<=512&&!/url\s*\(|[{};]/i.test(value))document.documentElement.style.setProperty(key,value);
    }
    if(Object.hasOwn(update,"openai/deepLink")&&state.bindingVerified)openDashboardRoute(update["openai/deepLink"]);
    if(previous.displayMode!=="inline"&&state.hostContext.displayMode==="inline")lastHeight=null;
    queueNativeSize();
  }
  function queueNativeSize(height) {
    if(typeof height==="number"&&Number.isFinite(height)&&height>0)pendingHeight=Math.min(4096,Math.ceil(height));
    if(state.transport!=="native"||!state.bridgeReady||state.disposed||state.hostContext.displayMode!=="inline"||pendingHeight===null||sizeTimer!==null)return;
    sizeTimer=setTimeout(()=>{
      sizeTimer=null;
      if(state.transport!=="native"||!state.bridgeReady||state.disposed||state.hostContext.displayMode!=="inline"||pendingHeight===null||pendingHeight===lastHeight)return;
      lastHeight=pendingHeight;
      // Let the host choose its actual viewport. Height-only notifications do
      // not feed host width constraints back as a request to resize its chrome.
      post({jsonrpc:"2.0",method:"ui/notifications/size-changed",params:{height:lastHeight}});
    },16);
  }
  function startNativeSizing() {
    if(state.disposed||sizeObserver||typeof window.ResizeObserver!=="function")return;
    const shell=document.querySelector(".app-shell");if(!shell)return;
    sizeObserver=new ResizeObserver(entries=>{
      for(const entry of entries)if(entry.target===shell)queueNativeSize(entry.contentRect?.height);
    });
    sizeObserver.observe(shell);queueNativeSize(shell.getBoundingClientRect().height);
  }
  function stopNativeSizing() {
    if(sizeObserver)sizeObserver.disconnect();sizeObserver=null;
    if(sizeTimer!==null)clearTimeout(sizeTimer);sizeTimer=null;pendingHeight=null;lastHeight=null;
  }
  async function openAdvanced(view="overview",requestMode=true) {
    state.presentation="advanced";setView(view);
    const modes=arr(state.hostContext.availableDisplayModes);
    if(state.transport==="native"&&requestMode&&modes.includes("fullscreen")&&state.hostContext.displayMode!=="fullscreen"){
      try{
        const result=await rpc("ui/request-display-mode",{mode:"fullscreen"});
        if(result?.mode==="inline"||result?.mode==="fullscreen")applyHostContext({displayMode:result.mode});
      }catch{
        notify("Advanced controls are open in this panel. The host did not change its display mode; use Codex's own layout controls when needed.","info");
      }
    }
  }
  async function openQuick(requestMode=false) {
    state.presentation="quick";setView("quick");
    if(state.transport==="native"&&requestMode&&arr(state.hostContext.availableDisplayModes).includes("inline")&&state.hostContext.displayMode==="fullscreen"){
      try{
        const result=await rpc("ui/request-display-mode",{mode:"inline"});
        if(result?.mode==="inline"||result?.mode==="fullscreen")applyHostContext({displayMode:result.mode});
      }catch{
        notify("Quick controls are open in this panel. The host kept its display mode; use Codex's own layout controls when needed.","info");
      }
    }
  }
  function quickCard(title,children=[],action) {
    const card=node("section","quick-card"),head=node("div","quick-card-head");
    head.append(node("h2","",title));if(action)head.append(action);card.append(head,...children);return card;
  }
  function projectPickerHasFocus(){return !!document.activeElement?.closest?.(".project-picker");}
  function renderProjectNavigation({preservePickerFocus=false,resetSelection=false}={}){
    const section=$("project-navigation"),mount=$("picker-body");
    if(!section||!mount)return;
    section.hidden=state.transport!=="native"||!state.bridgeReady||verificationFailed;
    if(verificationFailed){
      $("folder-current").textContent="No verified project";
      $("records-folder").textContent="";$("folder-installed").hidden=true;
      updateProjectPickerControls();return;
    }
    if(section.hidden||state.disposed)return;
    // Keep the disclosure outside the refreshed options. Loading recents
    // must not reopen a closed selector or replace its focused summary.
    const scope=state.snapshot?.scope;
    if(!mount.hasAttribute("data-binding-epoch"))$("folder-picker").open=state.presentation==="quick"&&!scope;
    $("records-folder").hidden=!scope?.recordsPath;
    $("records-folder").textContent=scope?.recordsPath?"Project records · "+scope.recordsPath:"";
    $("folder-action").textContent=scope?"Switch project":"Select project";
    $("folder-open-label").hidden=!scope;
    $("folder-current").textContent=scope?scope.projectRoot+(scope.kind==="project"?" · Subproject "+scope.name:""):"No project selected";
    // A native select's open menu belongs to the browser. Keep its rendered
    // choices intact until focus leaves, even when a manual refresh completes.
    const active=document.activeElement;
    const keepFocus=active?.id==="quick-project-select"||preservePickerFocus&&projectPickerHasFocus();
    if(!resetSelection&&keepFocus&&mount.dataset.bindingEpoch===String(state.bindingEpoch)){
      projects.paintPending=true;updateProjectPickerControls();scheduleFolderInspection();return;
    }
    projects.paintPending=false;mount.dataset.bindingEpoch=String(state.bindingEpoch);mount.replaceChildren(renderProjectPicker());updateProjectPickerControls();
    scheduleFolderInspection();
  }
  function renderQuickIfVisible({preservePickerFocus=false}={}){
    // Navigation updates must never rebuild the editor or forms in the active
    // Advanced/Easy view. The one selector belongs to the panel, not a view.
    renderProjectNavigation({preservePickerFocus});
  }
  function openProjectPicker(){
    if(state.transport!=="native"||!state.bindingVerified||state.busy)return;
    $("folder-picker").open=true;
    const select=$("quick-project-select");
    select.focus({preventScroll:true});
    select.scrollIntoView?.({block:"center"});
  }
  function catalogFreshness(catalog){
    if(!catalog)return null;
    const observed=Date.parse(catalog.observedAt),now=Date.now();
    const known=Number.isFinite(observed)&&observed<=now+60000;
    const age=known?Math.max(0,now-observed):null;
    return {known,age,observed,stale:!known||age>PROJECT_CATALOG_STALE_MS,label:!known?"Observation freshness unavailable":age>PROJECT_CATALOG_STALE_MS?"Stale Codex observation":"Recent Codex observation"};
  }
  function clearProjectRefreshTimers(){
    for(const key of ["autoReloadTimer","freshnessTimer","paintTimer"]){if(projects[key]!==null)clearTimeout(projects[key]);projects[key]=null;}
  }
  function scheduleCatalogFreshness(){
    if(projects.freshnessTimer!==null)clearTimeout(projects.freshnessTimer);projects.freshnessTimer=null;
    const freshness=catalogFreshness(projects.data?.catalog);
    if(!freshness||freshness.stale||state.disposed)return;
    projects.freshnessTimer=setTimeout(()=>{projects.freshnessTimer=null;if(!document.hidden)renderQuickIfVisible({preservePickerFocus:true});},Math.max(1,freshness.observed+PROJECT_CATALOG_STALE_MS-Date.now()+1));
  }
  function scheduleProjectNavigationReload(){
    if(state.disposed||document.hidden||state.transport!=="native"||!state.bridgeReady||!state.bindingVerified)return;
    if(projects.autoReloadTimer!==null)clearTimeout(projects.autoReloadTimer);
    const epoch=state.bindingEpoch,sessionId=state.controlSessionId;
    const wait=Math.max(PROJECT_AUTO_RELOAD_DEBOUNCE_MS,PROJECT_AUTO_RELOAD_MIN_MS-(Date.now()-projects.lastLocalReadAt));
    projects.autoReloadTimer=setTimeout(()=>{
      projects.autoReloadTimer=null;
      if(state.disposed||document.hidden||epoch!==state.bindingEpoch||sessionId!==state.controlSessionId||state.busy||projects.loading||projects.autoLoading||projects.saving||projects.attempt||projects.request?.automatic)return;
      loadProjects({automatic:true});
    },wait);
  }
  function recentProjects(){return Array.isArray(projects.data?.recent)?projects.data.recent:[];}
  function lastProjectSuggestion(){return !state.snapshot&&projects.pathDraft===null?recentProjects()[0]||null:null;}
  function projectPath(){return projects.pathDraft??state.snapshot?.scope?.projectRoot??lastProjectSuggestion()?.path??"";}
  function inspectionPath() {
    if(state.disposed||state.transport!=="native"||!state.bridgeReady||!state.bindingVerified)return null;
    const path=$("quick-project-path")?.value;
    if(!path||path.length>4096||/[\u0000-\u001f\u007f]/.test(path)||!absoluteProjectPath(path))return null;
    const explicit=projects.pathEdited||projects.stagedChoice?.path===path||state.snapshot?.scope?.projectRoot===path;
    return explicit&&path===projectPath()?path:null;
  }
  function clearFolderInspection() {
    if(folderInspectionTimer!==null)clearTimeout(folderInspectionTimer);
    folderInspectionTimer=null;
    folderInspection=null;
  }
  function isCurrentFolderInspection(inspection) {
    return inspection!==null&&inspection===folderInspection&&inspection.epoch===state.bindingEpoch&&
      inspection.sessionId===state.controlSessionId&&inspection.edit===projects.editSequence&&inspection.path===inspectionPath();
  }
  function paintFolderInspection() {
    const status=$("quick-project-folder-status"),add=$("quick-project-add-systemx");
    if(!status||!add)return;
    const inspection=isCurrentFolderInspection(folderInspection)?folderInspection:null;
    const [label,tone]={
      checking:["Checking for .SYSTEMX…","muted"],
      present:["Yes · .SYSTEMX present","teal"],
      absent:["No · .SYSTEMX not found","rose"],
      blocked:["Unknown · "+(inspection?.reason||"Could not verify .SYSTEMX"),"amber"]
    }[inspection?.state]||[lastProjectSuggestion()?"Last folder has not been checked":"Choose a folder to check for .SYSTEMX","muted"];
    if(status.textContent!==label)status.textContent=label;
    status.className="badge badge-"+tone;
    const boundStatus=$("folder-installed");
    boundStatus.hidden=!inspection||inspection.path!==state.snapshot?.scope?.projectRoot;
    boundStatus.className=status.className;
    boundStatus.textContent=boundStatus.hidden?"":label;
    add.hidden=inspection?.state!=="absent";
  }
  function scheduleFolderInspection() {
    const path=inspectionPath();
    if(path&&!isCurrentFolderInspection(folderInspection)){
      clearFolderInspection();
      const inspection={path,epoch:state.bindingEpoch,sessionId:state.controlSessionId,edit:projects.editSequence,state:"checking"};
      folderInspection=inspection;
      folderInspectionTimer=setTimeout(()=>{
        folderInspectionTimer=null;
        if(isCurrentFolderInspection(inspection))inspectProjectFolder(inspection);
      },PROJECT_INSPECT_DEBOUNCE_MS);
    }
    paintFolderInspection();
  }
  async function inspectProjectFolder(inspection) {
    let result;
    try{result=(await callTool("systemx_projects",{operation:"inspect",payload:{path:inspection.path}})).folderStatus;}
    catch{ /* Inspection is advisory. The project picker stays available. */ }
    if(!isCurrentFolderInspection(inspection))return;
    const valid=result?.path===inspection.path&&["present","absent","blocked"].includes(result.state);
    inspection.state=valid?result.state:"blocked";
    if(valid&&result.state==="blocked"&&typeof result.reason==="string")inspection.reason=result.reason.slice(0,200);
    paintFolderInspection();
  }
  function projectForPath(path,scope,suggestion){
    if(projects.pathEdited)return null;
    if(scope?.kind==="project"&&scope.projectRoot===path)return scope.name;
    return suggestion?.path===path?suggestion.project:null;
  }
  function acceptProjects(result) {
    if(!Array.isArray(result?.saved)||result.saved.length!==3||result.catalog!==null&&(!result.catalog||!Array.isArray(result.catalog.projects)))throw new Error("The plugin returned an unreadable project list. Refresh the saved folders and try again.");
    const candidate=result.navigationStorage;
    const storage=candidate&&typeof candidate==="object"&&["memory","private-file"].includes(candidate.kind)&&typeof candidate.persistent==="boolean"?{kind:candidate.kind,persistent:candidate.persistent}:null;
    const recent=Array.isArray(result.recent)?result.recent.slice(0,10).filter(row=>row&&typeof row.path==="string"&&absoluteProjectPath(row.path)&&typeof row.label==="string"&&(row.project===null||typeof row.project==="string")&&typeof row.selectedAt==="string"):[];
    projects.data={saved:result.saved,catalog:result.catalog,navigationStorage:storage,recent};
    projects.lastLocalReadAt=Date.now();scheduleCatalogFreshness();
  }
  async function loadProjects(options={}) {
    const automatic=options?.automatic===true;
    if(state.transport!=="native"||!state.bridgeReady||!state.bindingVerified||projects.saving)return;
    if(automatic&&(state.busy||projects.loading||projects.autoLoading||projects.attempt||projects.request?.automatic))return;
    const sequence=++projects.readSequence,epoch=state.bindingEpoch;
    if(automatic){projects.autoLoading=true;projects.autoReadSequence=sequence;}
    else {projects.loading=true;projects.error="";renderQuickIfVisible();}
    try{
      const result=await callTool("systemx_projects",{operation:"read"});
      if(sequence!==projects.readSequence||epoch!==state.bindingEpoch||state.disposed)return;
      acceptProjects(result);projects.error="";
    }catch(error){if(sequence===projects.readSequence&&epoch===state.bindingEpoch&&!state.disposed)projects.error=errorMessage(error);}
    finally{
      if(projects.autoReadSequence===sequence){projects.autoLoading=false;projects.autoReadSequence=null;}
      if(sequence===projects.readSequence){projects.loading=false;renderQuickIfVisible({preservePickerFocus:automatic});}
    }
  }
  function cancelProjectBrowser(){projects.browserSequence+=1;projects.browser=null;projects.browserLoading=false;}
  function editProjectFolder(path,choice=null){
    projects.pathDraft=path;projects.stagedChoice=choice;projects.pathEdited=!choice;
    projects.editSequence+=1;clearFolderInspection();cancelProjectBrowser();projects.error="";
  }
  function resetProjectFolder(){
    projects.pathDraft=state.snapshot?.scope?.projectRoot??null;
    projects.stagedChoice=null;projects.pathEdited=false;
    projects.editSequence+=1;clearFolderInspection();cancelProjectBrowser();projects.error="";
  }
  function invalidateProjectNavigation(path) {
    clearFolderInspection();
    stopProjectsPoll(true);cancelProjectBrowser();if(projects.autoReloadTimer!==null)clearTimeout(projects.autoReloadTimer);projects.autoReloadTimer=null;projects.autoLoading=false;projects.autoReadSequence=null;projects.paintPending=false;projects.editSequence+=1;projects.pathDraft=path;projects.stagedChoice=null;projects.pathEdited=false;projects.readSequence+=1;projects.loading=false;projects.error="";
  }
  async function browseProjectFolder(path,offset=0) {
    if(state.busy||state.transport!=="native")return;
    projects.detailsOpen=true;
    const sequence=++projects.browserSequence,epoch=state.bindingEpoch,edit=projects.editSequence;projects.browserLoading=true;projects.error="";renderQuickIfVisible();
    const payload={offset,limit:30};if(path)payload.path=path;
    try{
      const result=await callTool("systemx_projects",{operation:"browse",payload});
      if(sequence!==projects.browserSequence||epoch!==state.bindingEpoch||edit!==projects.editSequence||state.disposed)return;
      const browser=result.browser;
      if(!browser||typeof browser.path!=="string"||!absoluteProjectPath(browser.path)||!Array.isArray(browser.entries)||browser.entries.length>50||!Array.isArray(browser.locations))throw new Error("The plugin returned an unreadable folder listing. Your typed path is preserved.");
      projects.browser=browser;
    }catch(error){if(sequence===projects.browserSequence&&epoch===state.bindingEpoch&&edit===projects.editSequence&&!state.disposed)projects.error=errorMessage(error);}
    finally{if(sequence===projects.browserSequence){projects.browserLoading=false;renderQuickIfVisible();}}
  }
  async function openQuickProject(path,project=null,{discardDrafts=false}={}) {
    if(state.busy)return;
    if(typeof path!=="string"||!absoluteProjectPath(path)){folderError("Enter an absolute containing project folder, or use Browse folders.");return;}
    if(!discardDrafts&&(hasDirtyDrafts()||state.preview)){
      requestProjectSwitch({path,project},path+(project?" · registered child "+project:" · outer root"));return;
    }
    const target=path;projects.pathDraft=target;projects.editSequence+=1;cancelProjectBrowser();stopProjectsPoll(true);projects.error="";
    try{
      await selectNativeScope({target,...(project?{project}:{}),allowWrites:false});
      $("folder-picker").open=false;
      $("folder-picker").querySelector("summary").focus();
    }
    catch(error){
      notify(errorMessage(error),"error");
      if(state.bindingVerified){renderQuickIfVisible();restoreFocus($("quick-project-path"));}
    }
  }
  function requestProjectSwitch(intent,label){
    projects.pendingSwitch={...intent,epoch:state.bindingEpoch,sessionId:state.controlSessionId};
    $("project-switch-target").textContent=label;
    $("project-switch-confirm").textContent=intent.mode==="scope"?"Discard drafts and choose scope":intent.mode==="chat"?"Discard drafts and connect chat":"Discard drafts and open read-only";
    if(!$("project-switch-dialog").open){switchReturnFocus=document.activeElement;$("project-switch-dialog").showModal();$("project-switch-cancel").focus();}
  }
  async function saveProjectSlot(slot,remove=false,path="") {
    if(projects.saving||state.busy)return;
    if(!remove&&!absoluteProjectPath(path)){folderError("Enter an absolute folder path before saving a slot.");return;}
    const epoch=state.bindingEpoch,sequence=++projects.readSequence;projects.saving=true;projects.loading=false;projects.error="";renderQuickIfVisible();
    try{
      const result=await callTool("systemx_projects",{operation:remove?"remove":"save",payload:remove?{slot}:{slot,path}});
      if(sequence!==projects.readSequence||epoch!==state.bindingEpoch||state.disposed)return;
      acceptProjects(result);notify(remove?"Saved folder forgotten. Its directory and project records were preserved.":"Folder saved in private local slot "+slot+". No project was opened or changed.","success");
    }catch(error){if(sequence===projects.readSequence&&epoch===state.bindingEpoch&&!state.disposed)projects.error=errorMessage(error);}
    finally{projects.saving=false;renderQuickIfVisible();}
  }
  function folderError(message) {
    const input=$("quick-project-path");
    if(!input)return;
    $("folder-picker").open=true;
    setFieldError(input,message);
    input.focus();
  }
  function renderProjectPicker() {
    const box=node("div","project-picker"),catalog=projects.data?.catalog,saved=projects.data?.saved||[null,null,null],freshness=catalogFreshness(catalog),stale=freshness?.stale===true;
    const scope=state.snapshot?.scope,suggestion=lastProjectSuggestion();
    const chooseLabel=node("label","","Choose a project, then open it read-only"),select=node("select");select.id="quick-project-select";option(select,"","Choose a project…");
    const options=new Map(),epoch=state.bindingEpoch;
    const key=(section,entry)=>JSON.stringify([section,entry.path,entry.project||null]);
    // Show the distinguishing part early, even when the native menu clips
    // long paths. The value and the pending readback always use the full path.
    const byName=new Map();
    for(const {path} of [...recentProjects(),...saved.filter(Boolean),...arr(catalog?.projects)]){
      const parts=path.split(/[\\/]/).filter(Boolean),name=parts.pop();
      if(!byName.has(name))byName.set(name,new Map());
      byName.get(name).set(path,parts);
    }
    function parentHint(path){
      const group=byName.get(path.split(/[\\/]/).filter(Boolean).pop());
      if(!group||group.size<2)return "";
      const parents=group.get(path);
      for(let n=1;n<=parents.length;n++){
        const suffix=parents.slice(-n).join("/");
        if(![...group].some(([other,p])=>other!==path&&p.slice(-n).join("/")===suffix))return suffix+" / ";
      }
      return "";
    }
    function group(section,label,entries){
      const optgroup=node("optgroup");optgroup.label=label;
      for(const entry of entries){
        const id=key(section==="saved"?"saved-"+entry.slot:section,entry);
        if(options.has(id))continue;
        options.set(id,{id,path:entry.path,project:entry.project||null});
        const tags=[entry.pinned?"Pinned (observed)":"",entry.active?(stale?"Previously active":"Observed active"):"",entry.project?"Child "+entry.project:""].filter(Boolean);
        const o=node("option","",parentHint(entry.path)+entry.label+(tags.length?" ["+tags.join(" · ")+"]":"")+" · "+entry.path);o.value=id;o.title=entry.path;optgroup.append(o);
      }
      if(optgroup.childElementCount)select.append(optgroup);
    }
    // Recency determines membership and the last-used suggestion, not where
    // the same targets appear in the menu after another panel opens one.
    const menuRecents=[...recentProjects()].sort((a,b)=>{
      const first=key("recent",a),second=key("recent",b);
      return first<second?-1:first>second?1:0;
    });
    group("recent","Recently used in .SYSTEMX · choose to reconnect",menuRecents);
    group("saved","Saved folders",saved.filter(Boolean).map(row=>({...row,label:"Slot "+row.slot+" · "+row.label})));
    const entries=arr(catalog?.projects);
    group("codex",stale?"Codex pinned · saved observation":"Codex pinned · observed",entries.filter(row=>row.pinned));group("codex",stale?"Codex previously active · stale":"Codex active · observed",entries.filter(row=>!row.pinned&&row.active));group("codex","Codex projects",entries.filter(row=>!row.pinned&&!row.active));
    const currentPath=scope?.projectRoot??suggestion?.path;
    const currentChild=scope?.kind==="project"?scope.name:suggestion?.project||null;
    const currentValue=[...options.values()].find(entry=>entry.path===currentPath&&entry.project===currentChild)?.id??"";
    let displayedChoice=projects.stagedChoice;
    const optionValue=()=>displayedChoice?(options.has(displayedChoice.id)?displayedChoice.id:""):projects.pathEdited?"":currentValue;
    select.value=optionValue();chooseLabel.append(select);box.append(chooseLabel);
    const row=node("div","project-path-row"),pathLabel=node("label","","Containing project folder"),input=node("input");input.id="quick-project-path";input.type="text";input.value=projectPath();input.placeholder="Absolute project folder path";input.maxLength=4096;input.autocomplete="off";input.spellcheck=false;
    const pendingLabel=node("p","project-browser-note project-selected-folder");pendingLabel.id="quick-project-pending";pendingLabel.setAttribute("role","status");
    const suggestionNote=suggestion?node("p","project-last-suggestion","Last used · Not open · "+date(suggestion.selectedAt)+". Codex may be on a different project."):null;
    if(suggestionNote)suggestionNote.append(node("span","mono project-selected-folder",suggestion.path+(suggestion.project?" · registered child "+suggestion.project+" (subproject)":"")));
    input.setAttribute("aria-describedby","quick-project-pending");
    const updatePendingLabel=()=>{
      const hasTarget=!!displayedChoice||projects.pathEdited&&absoluteProjectPath(input.value);
      const project=displayedChoice?.project;
      pendingLabel.hidden=!hasTarget;
      pendingLabel.textContent=hasTarget?"Ready to open read-only · "+(displayedChoice?.path??input.value)+(project?" · registered child "+project:" · main project"):"";
      if(suggestionNote)suggestionNote.hidden=!!displayedChoice||projects.pathEdited;
    };
    const updateFolderInput=()=>{
      clearFieldError(input);
      box.querySelector(".project-folder-browser")?.remove();box.querySelector("#quick-folder-loading")?.remove();box.querySelector(".project-picker-error")?.remove();
      browse.disabled=state.busy;
      updatePendingLabel();
      scheduleFolderInspection();
    };
    const isCurrent=control=>!state.disposed&&epoch===state.bindingEpoch&&control===$(control.id)&&!control.disabled&&state.bindingVerified&&!state.busy;
    select.addEventListener("change",()=>{
      if(!isCurrent(select))return;
      const entry=options.get(select.value);
      if(!entry&&select.selectedIndex!==0){select.value=optionValue();return;}
      displayedChoice=entry??null;
      input.value=entry?.path??currentPath??"";
      if(entry)editProjectFolder(entry.path,entry);
      else {resetProjectFolder();select.value=currentValue;}
      updateFolderInput();
    });
    input.addEventListener("input",()=>{
      if(!isCurrent(input))return;
      displayedChoice=null;editProjectFolder(input.value);select.value="";updateFolderInput();
    });
    const openDisplayedFolder=()=>{
      if(!isCurrent(input))return;
      if(displayedChoice){
        if(input.value===displayedChoice.path)openQuickProject(displayedChoice.path,displayedChoice.project);
        else notify("The folder field changed. Choose or type the intended folder again before opening it.","warning");
        return;
      }
      openQuickProject(input.value,projectForPath(input.value,scope,suggestion));
    };
    input.addEventListener("keydown",event=>{if(event.key==="Enter"&&!event.isComposing){event.preventDefault();openDisplayedFolder();}});
    pathLabel.append(input);
    const browse=button("Browse folders",()=>{
      if(input.value&&!absoluteProjectPath(input.value)){folderError("Enter an absolute folder path, or leave it empty to browse Home.");return;}
      browseProjectFolder(input.value||undefined);
    },"button button-quiet","folder");browse.id="quick-project-browse";browse.disabled=state.busy||projects.browserLoading;
    const open=button("Open read-only",openDisplayedFolder,"button button-primary","arrow");open.id="quick-project-open";open.disabled=state.busy;
    const readback=node("div","project-path-readback");
    readback.append(pendingLabel);
    if(suggestionNote)readback.append(suggestionNote);
    row.append(pathLabel,readback,browse,open);box.append(row);
    const inspectionRow=node("div","project-picker-actions"),inspectionStatus=badge("");
    inspectionStatus.id="quick-project-folder-status";inspectionStatus.setAttribute("role","status");
    if(suggestionNote){
      const check=button("Check this folder",()=>{
        const choice=options.get(currentValue);
        if(!isCurrent(check)||!choice||choice.path!==input.value)return;
        displayedChoice=choice;editProjectFolder(choice.path,choice);
        updateFolderInput();input.focus();
      },"button button-small button-quiet","folder");
      check.id="quick-project-check";suggestionNote.append(check);
    }
    const add=button("Add .SYSTEMX",()=>{
      if(!isCurrent(add)||!isCurrentFolderInspection(folderInspection)||folderInspection.state!=="absent")return;
      if(hasDirtyDrafts({keepSetupDraft:true})||state.preview){
        notify("Finish or discard the current project draft before starting setup for another folder.","warning");return;
      }
      window.dispatchEvent(new CustomEvent("systemx:setup-folder",{detail:{path:folderInspection.path}}));
    },"button button-small button-primary","plus");
    add.id="quick-project-add-systemx";add.hidden=true;inspectionRow.append(inspectionStatus,add);box.append(inspectionRow);
    updatePendingLabel();
    const quickActions=node("div","project-picker-actions");
    if(state.entry==="thread"&&canDraftMessage())quickActions.append(button("Use this chat’s project",reviewContextDraft,"button button-small button-quiet","connect"));
    if(quickActions.childElementCount)box.append(quickActions);
    const tools=node("details","project-picker-tools");tools.open=projects.detailsOpen;tools.append(node("summary","","Browse, sync Codex list and saved folders"));tools.addEventListener("toggle",()=>{if(tools.isConnected)projects.detailsOpen=tools.open;});
    const extras=node("div","project-picker-extras");extras.append(node("p","project-browser-note","Browsing lists directory names only. Opening always starts read-only; reviewed changes use a separate explicit selection. Codex sidebar project clicks navigate away from this app; this selector stays inside it."));
    box.append(tools);tools.append(extras);
    if(projects.browserLoading){const loading=node("p","project-browser-note","Reading a bounded directory listing…");loading.id="quick-folder-loading";extras.append(loading);}
    const browser=projects.browser;
    if(browser){
      const pane=node("section","project-folder-browser");pane.setAttribute("aria-label","Folder browser");pane.append(node("p","mono",browser.path));
      const actions=node("div","project-browser-actions");
      if(browser.parent){const up=button("Up one folder",()=>browseProjectFolder(browser.parent),"button button-small button-quiet","folder");up.id="quick-folder-up";actions.append(up);}
      const use=button("Use this folder",()=>{editProjectFolder(browser.path);renderQuickIfVisible();},"button button-small button-primary","check");use.id="quick-folder-use";actions.append(use,button("Close browser",()=>{cancelProjectBrowser();renderQuickIfVisible();},"button button-small button-quiet"));pane.append(actions);
      const locations=node("div","project-browser-actions");browser.locations.slice(0,12).forEach(location=>locations.append(button(location.name,()=>browseProjectFolder(location.path),"button button-small button-quiet","folder")));pane.append(locations);
      const folders=node("div","project-folder-list");folders.id="quick-folder-list";browser.entries.forEach(entry=>{const b=button(entry.name,()=>browseProjectFolder(entry.path),"button button-small button-quiet","folder");b.title=entry.path;folders.append(b);});pane.append(folders);
      if(!browser.entries.length)pane.append(node("p","project-browser-note","No subfolders in this page."));
      pane.append(node("p","project-browser-note","Showing "+browser.entries.length+" of "+browser.total+" subfolders. No files or file contents are read."));
      if(browser.nextOffset!==null&&Number.isInteger(browser.nextOffset))pane.append(button("Next folders",()=>browseProjectFolder(browser.path,browser.nextOffset),"button button-small button-quiet","arrow"));
      if(browser.pageLimitReached)pane.append(node("p","project-browser-note","The browser page limit was reached. Enter a known subfolder path directly to continue without scanning more names."));
      if(browser.offset>0)pane.append(button("Previous folders",()=>browseProjectFolder(browser.path,Math.max(0,browser.offset-browser.limit)),"button button-small button-quiet"));
      extras.append(pane);
    }
    if(freshness){
      const status=node("p","project-catalog-freshness"+(stale?" is-stale":""),freshness.label+(stale?" · sync to request a new observation":" · observed within five minutes"));status.id="quick-catalog-freshness";status.setAttribute("role","status");extras.append(status);
    }
    const source=catalog?"Codex metadata from "+catalog.sourceLabel+" · observed "+date(catalog.observedAt)+" · stored "+date(catalog.publishedAt)+". "+(stale?"Active flags are historical observations and are shown as previously active. ":"Active flags mean recently observed activity among at most 50 local threads. ")+"This list does not track desktop focus or running processes.":"No Codex observation has been published. Saved folders and manual paths work immediately; Sync Codex projects prepares a draft for a new host observation.";
    extras.append(node("p","project-catalog-source",source));
    const storage=projects.data?.navigationStorage;
    if(storage?.kind==="memory"&&storage.persistent===false)extras.append(node("p","project-navigation-storage","Session-only shortcuts: this backend keeps the folder slots and catalog in memory instead of a persistent file. They are separate from project records."));
    const actions=node("div","project-picker-actions"),reload=button("Reload saved folders",()=>loadProjects(),"button button-small button-quiet","refresh");reload.id="quick-project-reload";reload.disabled=projects.loading||projects.saving;actions.append(reload);
    if(canDraftMessage()){const refresh=button(projects.attempt?"Preparing sync draft…":"Sync Codex projects",reviewProjectsDraft,"button button-small button-quiet","refresh");refresh.id="quick-codex-refresh";refresh.disabled=state.busy||projects.saving||projects.attempt!==null;actions.append(refresh);}
    if(projects.request){const check=button("Check Codex list status",()=>pollProjects(projects.request,true),"button button-small button-quiet","refresh");check.disabled=projects.request.inFlight;actions.append(check,button("Stop Codex list checking",()=>{stopProjectsPoll();renderQuickIfVisible();},"button button-small button-quiet"));extras.append(node("p","project-browser-note",projects.request.automatic?"Review the prepared draft and press Send. Only this catalog request is checked for up to two minutes.":"Automatic checking stopped. This catalog request expires "+date(projects.request.expiresAt)+"."));}
    extras.append(actions);
    const details=node("details"),slots=node("div","project-saved");details.append(node("summary","","Three private saved folder slots"));slots.id="quick-project-slots";
    for(let slot=1;slot<=3;slot++){
      const savedRow=saved[slot-1],item=node("div","project-saved-slot"),copy=node("div","project-saved-copy");item.dataset.slot=String(slot);copy.append(node("strong","","Slot "+slot+" · "+(savedRow?.label||"Empty")),node("span","mono",savedRow?.path||"No folder saved"));item.append(copy);
      if(savedRow){item.append(button("Open slot "+slot,()=>openQuickProject(savedRow.path),"button button-small button-quiet","folder"),button("Forget slot "+slot,()=>saveProjectSlot(slot,true),"button button-small button-quiet"));}
      const save=button("Save typed folder to slot "+slot,()=>saveProjectSlot(slot,false,input.value),"button button-small button-quiet");save.disabled=projects.saving||state.busy;item.append(save);slots.append(item);
    }
    details.append(slots,node("p","project-browser-note","Slots are stored privately on this computer, outside the project and public template. Forgetting a slot does not delete its folder."));extras.append(details);
    if(projects.loading)box.append(node("p","project-browser-note","Reading private project shortcuts…"));
    if(projects.error){const error=node("p","project-picker-error",projects.error);error.setAttribute("role","status");box.append(error);}
    return box;
  }
  function stopProjectsPoll(forget=false) {
    if(projects.pollTimer!==null)clearTimeout(projects.pollTimer);projects.pollTimer=null;
    if(projects.request)projects.request.automatic=false;
    if(forget){projects.request=null;projects.attempt=null;}
  }
  async function reviewProjectsDraft() {
    if(state.transport!=="native"||!canDraftMessage()||state.busy||projects.saving||projects.attempt)return;
    stopProjectsPoll(true);projects.readSequence+=1;projects.loading=false;
    const attempt={epoch:state.bindingEpoch,sessionId:state.controlSessionId};projects.attempt=attempt;updateProjectPickerControls();
    const current=()=>projects.attempt===attempt&&attempt.epoch===state.bindingEpoch&&attempt.sessionId===state.controlSessionId&&!state.disposed;
    try{
      const result=await callTool("systemx_projects",{operation:"request-codex"});if(!current())return;
      const expiry=Date.parse(result.expiresAt);
      if(typeof result.requestId!=="string"||!/^[A-Za-z0-9_-]{20,128}$/.test(result.requestId)||!Number.isFinite(expiry)||expiry<=Date.now()||expiry>Date.now()+310000)throw new Error("The plugin did not return a bounded Codex catalog request.");
      const draft=["Refresh this .SYSTEMX panel's private local Codex project shortcut list using only official Codex desktop tools.",
        "Use the official list_projects tool and list_threads metadata for the local host, bounded to the 50 most recent threads. Do not read chat content, other chat messages, private app storage, secrets or file contents. Do not start workers, write project records or infer desktop focus.",
        "Publish with systemx_publish_projects using controlSessionId "+attempt.sessionId+" and requestId "+result.requestId+".",
        "Supply at most 100 projects, each with exact projectId, label, accessible absolute path, pinned boolean from its official pinned project section, and active boolean only when a returned local thread has the observed active status. Use sourceLabel: Codex local project metadata, an accurate observedAt timestamp, and coverage: {recentThreadLimit:50}.",
        "The private catalog is metadata only; do not select a project or change this panel's scope. If official tools or reliable local paths and pin/active observations are unavailable, explain what is missing instead of inventing a catalog."].join("\n");
      await rpc("ui/message",{role:"user",content:[{type:"text",text:draft}],_meta:{"openai/message":{target:"active",send:false}}});if(!current())return;
      projects.attempt=null;projects.request={requestId:result.requestId,expiresAt:result.expiresAt,deadline:Math.min(Date.now()+120000,expiry),epoch:attempt.epoch,sessionId:attempt.sessionId,inFlight:false,automatic:true};
      renderQuickIfVisible();notify(state.entry==="thread"?"Codex sync draft prepared in this conversation. Review it and press Send; no message was submitted automatically.":"Codex sync draft prepared in this sidebar app's own conversation. Review it and press Send; no message was submitted automatically.","success");scheduleProjectsPoll(projects.request);
    }catch(error){if(!current())return;stopProjectsPoll(true);notify(errorMessage(error),"error");renderQuickIfVisible();}
    finally{updateProjectPickerControls();}
  }
  function scheduleProjectsPoll(request) {
    if(projects.request!==request||!request.automatic||state.disposed)return;
    if(document.hidden){stopProjectsPoll();renderQuickIfVisible();return;}
    projects.pollTimer=setTimeout(()=>pollProjects(request),2000);
  }
  async function pollProjects(request,manual=false) {
    if(!manual)projects.pollTimer=null;
    if(!request||projects.request!==request||request.inFlight||state.disposed||request.epoch!==state.bindingEpoch||request.sessionId!==state.controlSessionId||!manual&&!request.automatic)return;
    if(Date.now()>=Date.parse(request.expiresAt)){stopProjectsPoll(true);renderQuickIfVisible();notify("The Codex list request expired. Prepare a new draft to refresh it.","warning");return;}
    if(!manual&&Date.now()>=request.deadline){stopProjectsPoll();renderQuickIfVisible();notify("Automatic Codex list checking stopped after two minutes. Check its status after sending the draft.");return;}
    request.inFlight=true;if(manual)renderQuickIfVisible();
    const current=()=>projects.request===request&&request.epoch===state.bindingEpoch&&request.sessionId===state.controlSessionId&&!state.disposed;
    try{
      const result=await callTool("systemx_projects",{operation:"status"});if(!current())return;
      const handoff=result.catalogHandoff;
      if(handoff?.requestId!==request.requestId){stopProjectsPoll(true);renderQuickIfVisible();notify("The Codex list request changed or was cancelled. No other request was adopted.","warning");return;}
      if(handoff.state==="complete"){
        if(projects.saving){if(!manual)scheduleProjectsPoll(request);else notify("A saved-folder update is finishing. Check the Codex list status again after it completes.");return;}
        const sequence=++projects.readSequence;projects.loading=false;
        const full=await callTool("systemx_projects",{operation:"read"});if(!current())return;
        if(sequence!==projects.readSequence){stopProjectsPoll(true);renderQuickIfVisible();notify("The Codex list completed. A newer saved-folder operation controls this view; its readback was preserved.");return;}
        if(full.catalogHandoff?.requestId!==request.requestId||full.catalogHandoff.state!=="complete")throw new Error("The Codex catalog changed before it could be read. Reload saved folders to inspect the current list.");
        acceptProjects(full);stopProjectsPoll(true);projects.error="";renderQuickIfVisible();notify("Codex project metadata refreshed. Choose a folder explicitly to open it read-only.","success");return;
      }
      if(handoff.state==="expired"){stopProjectsPoll(true);renderQuickIfVisible();notify("The Codex list request expired. Prepare a new draft to refresh it.","warning");return;}
      if(handoff.state!=="pending")throw new Error("The Codex list request has no supported pending state.");
    }catch(error){if(!current())return;stopProjectsPoll();projects.error=errorMessage(error);renderQuickIfVisible();notify(projects.error,"error");return;}
    finally{request.inFlight=false;if(current()&&(manual||!request.automatic))renderQuickIfVisible();}
    if(request.automatic&&projects.pollTimer===null)scheduleProjectsPoll(request);
    if(manual)notify("This Codex list request is still pending. Review and send its draft, then check again.");
  }
  function renderQuick(out) {
    const s=state.snapshot,scope=s?.scope,focus=s?.focus||{},ts=tasks();
    const introduction=node("div","quick-introduction");
    introduction.append(node("p","quick-surface",state.entry==="thread"?"PROJECT TAB · THIS CONVERSATION":"SIDEBAR · APP CONVERSATION"));
    introduction.append(badge(state.transport==="native"?"Native plugin panel":state.transport==="paired"?"Paired local control":"Awaiting host",state.bridgeReady?"teal":"muted"));
    introduction.append(node("p","muted",scope?"Manage the project open in this panel.":"Keep project notes, tasks and agent settings together in one folder."));
    const actions=node("div","quick-actions");
    actions.append(button("Start New Project",()=>openAdvanced("new-project",false),"button button-quiet","plus"));
    actions.append(button("Easy menu",()=>openAdvanced("easy",false),"button button-primary","agents"));
    if(s)actions.append(button("Worker jobs",()=>openAdvanced("worker-jobs",false),"button button-quiet","list"),button("Update & repair",()=>openAdvanced("lifecycle",false),"button button-quiet","refresh"));
    if(state.transport==="native"&&s&&canShareContext())actions.append(button("Share project context",shareProjectContext,"button button-quiet","context"));
    introduction.append(actions);out.append(introduction);
    const identity=node("div","quick-details quick-panel-identity");
    identity.append(definition("THIS PANEL",state.controlSessionId?"Panel ID · "+state.controlSessionId.slice(-6):state.entry==="thread"?"This conversation tab":"This sidebar app"));
    identity.append(definition("PROJECT FOLDER",scope?.projectRoot||"No project selected",true));
    identity.append(definition("SCOPE",scope?(scope.kind==="project"?"Registered child · "+scope.name:"Outer root"):"No project selected"));
    identity.append(definition("CONTROL",scope?(scope.writable?"Reviewed changes enabled":"Read-only"):(state.setup?.writable?"Reviewed setup enabled":"Read-only")));
    if(scope){
      const portable=s?.projectIdentity,validId=typeof portable?.projectId==="string"&&/^[a-f0-9]{48}$/.test(portable.projectId);
      const initialized=portable?.initialized===true&&validId;
      const idCell=definition("PORTABLE PROJECT ID",initialized?portable.projectId:"No initialized project ID",true);idCell.classList.add("project-identity-id");identity.append(idCell);
      identity.append(definition("PROJECT ID STATE",initialized?"Initialized":portable?.initialized===false?"Missing · review initialization in Easy menu":portable?"Unavailable · unsupported identity data":"Not supplied by this backend"));
      const local=s?.workspaceIdentity;
      if(typeof local?.workspaceId==="string"&&/^[a-f0-9]{48}$/.test(local.workspaceId)){
        const workspace=definition("LOCAL WORKSPACE ID",local.workspaceId,true);workspace.classList.add("project-identity-id");identity.append(workspace);
        if(typeof local.persistent==="boolean")identity.append(definition("WORKSPACE ID STORAGE",local.persistent?"Private local record":"This plugin process only"));
      }
    }
    identity.append(definition("REVISION",s?.revision||"Not observed",true),definition("READ BACK",$("read-time").textContent||"Not yet observed"));
    const identityHelp=[identity,node("p","project-browser-note","Only an explicit folder selection changes this panel. Other open panels retain their own folder and read-only or reviewed-write setting.")];
    if(scope)identityHelp.push(node("p","project-browser-note","Copies keep the same project ID; paths and panel bindings distinguish checkouts. Identity labels do not authenticate a user or grant access. Inspect identity controls in Easy menu → Project and workspace identity."));
    if(scope)out.append(quickCard("Selected project for this panel",identityHelp));
    const source=s?.contextSource;
    if(source){
      const meta=node("div","quick-details");meta.append(definition("SOURCE",source.sourceLabel||"Assistant handoff"),definition("OBSERVED",date(source.observedAt)),definition("CONVERSATION LABEL",source.threadLabel||"Not supplied"));
      out.append(quickCard("Chat-supplied context",[meta,node("p","subtle","This is an explicit assistant handoff, not automatic desktop-focus tracking or verified identity."),list((source.observations||[]).slice(0,5),"No additional observations supplied.")]));
    }
    if(state.contextWait){
      out.append(quickCard("Waiting for this conversation",[node("p","","An editable connection request is in the chat composer. Review it and press Send. This panel checks only that one request for up to two minutes."),button("Stop waiting",()=>{stopContextPoll();render();notify("Stopped checking the connection request. Manual project selection remains available.");},"button button-quiet")]));
    }else if(state.contextRequest){
      const check=button("Check connection status",()=>pollContext(state.contextRequest,true),"button button-quiet","refresh");check.disabled=state.contextRequest.inFlight===true;
      out.append(quickCard("Chat connection request",[node("p","","Automatic checking has stopped. The request expires "+date(state.contextRequest.expiresAt)+"."),check]));
    }
    if(s){
      const work=node("div","stack"),selected=ts.filter(t=>(focus.taskIds||[]).includes(t.id));
      work.append(node("p","quick-objective",focus.objective||"No current objective selected."));
      if(selected.length)selected.slice(0,3).forEach(t=>work.append(taskRow(t)));
      else work.append(node("p","muted","No focused tasks. Choose an existing task in Advanced controls."));
      out.append(quickCard("Current work",[work],button("Tasks",()=>openAdvanced("tasks",false),"button button-small button-quiet","tasks")));
      const counts=node("div","quick-counts");
      [[ts.length,"tasks"],[agents().length,"agent records"],[arr(s.botWorkspaces).length,"BOT / DOT records"],[arr(s.accessDecisions,"decisions").length,"access decisions"]].forEach(([value,label])=>{
        const c=node("div");c.append(node("strong","",value),node("span","",label));counts.append(c);
      });
      const workspaces=node("ul","quick-workspaces");arr(s.botWorkspaces).slice(0,4).forEach(row=>{const item=node("li","");item.append(node("strong","",row.name),badge(String(row.kind||"").toUpperCase()),node("span","mono",row.path));workspaces.append(item);});
      out.append(quickCard("Agents, BOTs and access",[counts,...(workspaces.childElementCount?[workspaces]:[]),node("p","subtle","Records describe roles and intent. They do not prove a worker is running or grant access.")],button("Agent settings",()=>openAdvanced("settings",false),"button button-small button-quiet","agents")));
      const activity=ts.flatMap(t=>(t.history||[]).map(h=>({task:t.id,title:t.title,status:h.status,owner:h.owner,at:h.at}))).sort((a,b)=>String(b.at||"").localeCompare(String(a.at||""))).slice(0,6);
      const events=node("ol","quick-feed");
      activity.forEach(event=>{const row=node("li");row.append(node("strong","",event.task+" · "+(LABELS[event.status]||event.status||"Recorded")),node("span","",text(event.owner)+" · "+date(event.at)),node("span","muted",event.title));events.append(row);});
      const activityDetails=node("details","quick-activity");activityDetails.append(node("summary","",activity.length+" recent canonical events"),events);
      out.append(quickCard("Project activity",[activity.length?activityDetails:node("p","muted","No task-history events recorded."),node("p","subtle","Derived from the selected canonical task history. This is not a live Codex chat transcript.")]));
    }
    const limits=node("details","quick-host-help");limits.append(node("summary","","Native layout and context support"));
    limits.append(node("p","","Codex owns sidebar, tab docking and pinning. The plugin cannot choose left, right or bottom placement. Use the host's layout controls; ⌘⇧B cycles tab layouts and ⌘⇧F changes full view on Mac."));
    limits.append(node("p","","The documented host API does not expose the focused project directory or chat history. Select a project explicitly, or prepare a connection draft from a project tab. Global sidebar messages belong to the sidebar app's own conversation."));
    if(state.transport==="native"&&state.entry==="thread"&&!canDraftMessage())limits.append(node("p","read-only-note","This host does not advertise editable message drafts. Select project is available without sending a chat request."));
    out.append(limits);
  }
  function stopContextPoll(forget=false) {
    if(state.contextTimer!==null)clearTimeout(state.contextTimer);
    state.contextTimer=null;state.contextWait=null;if(forget){state.contextRequest=null;state.contextDraftAttempt=null;}
  }
  function reviewContextDraft({discardDrafts=false}={}) {
    if(state.transport!=="native"||state.entry!=="thread"||!canDraftMessage())return;
    if(!discardDrafts&&(hasDirtyDrafts()||state.preview)){requestProjectSwitch({mode:"chat"},"Connect this conversation's known project through an editable draft, read-only.");return;}
    const body=openDialog("Connect this chat’s project","REVIEW A CHAT DRAFT");
    body.append(node("p","","This prepares an editable request in this conversation. Review it and press Send to ask the assistant to supply this chat's actual project directory. The panel will connect read-only; it will not guess the foreground project or read other chats."));
    body.append(node("p","read-only-note","Preparing the request clears this panel's current selection and reviewed-write capability. Its existing project records are preserved."));
    const action=button("Prepare connection draft",async()=>{
      action.disabled=true;
      let attempt=null;
      const current=()=>attempt!==null&&state.contextDraftAttempt===attempt&&!state.disposed&&attempt.epoch===state.bindingEpoch&&attempt.sessionId===state.controlSessionId;
      try{
        await selectNativeScope({allowWrites:false});
        attempt={epoch:state.bindingEpoch,sessionId:state.controlSessionId};state.contextDraftAttempt=attempt;
        const result=await callTool("systemx_request_context",{});
        if(!current())return;
        const expiry=Date.parse(result.expiresAt);
        if(typeof result.requestId!=="string"||!/^[A-Za-z0-9_-]{20,128}$/.test(result.requestId)||!Number.isFinite(expiry)||expiry<=Date.now()||expiry>Date.now()+310000)throw new Error("The plugin did not return a bounded context request.");
        const draft=["Connect this .SYSTEMX Control panel to this conversation's actual containing project directory, read-only.",
          "Use systemx_publish_context with controlSessionId "+attempt.sessionId+" and requestId "+result.requestId+".",
          "Set target from this conversation's actual authorized workspace, not the plugin cache or another chat. Select project only if this conversation explicitly uses a registered child.",
          "Use sourceLabel: current chat. Add only a short factual threadLabel and at most five bounded observations if known. Do not read other chats, include secrets, start workers, write project records, or create a new conversation.",
          "If this chat has no known project directory, explain the missing context instead of guessing."].join("\n");
        await rpc("ui/message",{role:"user",content:[{type:"text",text:draft}],_meta:{"openai/message":{target:"active",send:false}}});
        if(!current())return;
        state.contextDraftAttempt=null;
        state.contextWait={requestId:result.requestId,expiresAt:result.expiresAt,deadline:Math.min(Date.now()+120000,Date.parse(result.expiresAt)),epoch:attempt.epoch,sessionId:attempt.sessionId,inFlight:false};state.contextRequest=state.contextWait;
        openQuick();notify("Connection draft prepared in this conversation. Review it and press Send; no message was submitted automatically.","success");
        scheduleContextPoll(state.contextWait);
      }catch(error){if(attempt!==null&&!current())return;stopContextPoll(true);notify(errorMessage(error),"error");}
    },"button button-primary","connect");
    body.append(action,button("Cancel",closeDialog,"button button-quiet"));
  }
  function scheduleContextPoll(wait) {
    if(state.contextWait!==wait||state.disposed)return;
    if(document.hidden){stopContextPoll();render();notify("Connection checking stopped while this panel is hidden. Use Check connection status after sending the draft, or select a project manually.");return;}
    state.contextTimer=setTimeout(()=>pollContext(wait),2000);
  }
  async function pollContext(wait,manual=false) {
    state.contextTimer=null;
    if(!wait||wait.inFlight||(manual?state.contextRequest!==wait:state.contextWait!==wait)||state.disposed||wait.epoch!==state.bindingEpoch||wait.sessionId!==state.controlSessionId)return;
    if(Date.now()>=Date.parse(wait.expiresAt)){stopContextPoll(true);render();notify("The chat connection request expired. Prepare a fresh draft or select the project manually.","warning");return;}
    if(!manual&&Date.now()>=wait.deadline){stopContextPoll();render();notify("Automatic checking stopped after two minutes. The request remains valid until its displayed expiry; use Check connection status after sending the draft.","info");return;}
    wait.inFlight=true;let completing=false;
    if(manual)render();
    try{
      const result=await nativeTool("systemx_snapshot",{contextOnly:true});
      if((manual?state.contextRequest!==wait:state.contextWait!==wait)||wait.epoch!==state.bindingEpoch||wait.sessionId!==state.controlSessionId)return;
      const handoff=result.contextHandoff;
      if(handoff?.requestId!==wait.requestId){stopContextPoll(true);render();notify("The context request changed or was cancelled. No other request was adopted.","warning");return;}
      if(handoff.state==="complete"){
        const full=await nativeTool("systemx_snapshot",{});
        if((manual?state.contextRequest!==wait:state.contextWait!==wait)||wait.epoch!==state.bindingEpoch||wait.sessionId!==state.controlSessionId)return;
        const snapshot=full.snapshot;
        if(snapshot?.contextHandoff?.requestId!==wait.requestId||snapshot.contextHandoff.state!=="complete")throw new Error("The completed context changed before it could be read. Select the project explicitly.");
        if(!snapshot?.scope||snapshot.scope.writable===true)throw new Error("The handoff did not return a read-only project. Select an explicit scope to continue.");
        if(!Array.isArray(snapshot.tasks)||typeof snapshot.revision!=="string")throw new Error("The completed handoff has no readable project snapshot.");
        completing=true;
        if(!acceptSnapshot(full))throw new Error("The completed handoff has no readable project snapshot.");
        stopContextPoll(true);
        state.bindingVerified=true;openQuick();notify("This conversation supplied a project. The panel connected read-only; review its source and observed time.","success");return;
      }
      if(handoff.state==="expired"){stopContextPoll(true);render();notify("The chat connection request expired. Prepare a fresh draft or select the project manually.","warning");return;}
      if(handoff.state!=="pending"){stopContextPoll(true);render();notify("The connection request has no supported pending state. Select the project explicitly.","warning");return;}
    }catch(error){
      if(!completing&&(manual?state.contextRequest!==wait:state.contextWait!==wait))return;
      stopContextPoll();render();notify(errorMessage(error),"error");return;
    }finally{
      wait.inFlight=false;
      if(state.contextRequest===wait&&!state.contextWait&&!state.disposed)render();
    }
    if(!manual)scheduleContextPoll(wait);else{render();notify("This connection request is still pending. Review and send its draft, then check again.","info");}
  }
  async function shareProjectContext() {
    if(!state.snapshot||!canShareContext())return;
    const epoch=state.bindingEpoch,sessionId=state.controlSessionId;
    const s=state.snapshot,packet={kind:".SYSTEMX selected project",projectRoot:s.scope.projectRoot,child:s.scope.kind==="project"?s.scope.name:null,revision:s.revision,objective:String(s.focus?.objective||"").slice(0,600),taskIds:(s.focus?.taskIds||[]).slice(0,10),tasks:tasks().filter(t=>(s.focus?.taskIds||[]).includes(t.id)).slice(0,3).map(t=>({id:t.id,title:String(t.title||"").slice(0,160),status:t.status,owner:t.owner})),limits:["Selected canonical records; no chat history or secret values.","Access records are intent, not actual permission."]};
    const publicId=s.projectIdentity?.initialized===true&&/^[0-9a-f]{48}$/.test(s.projectIdentity.projectId||"")?s.projectIdentity.projectId:null;
    if(publicId){packet.systemxProjectId=publicId;packet.limits.push("The portable project ID identifies related work; it does not authenticate an actor or authorize merging records.");}
    if(JSON.stringify(packet).length>8192){notify("This context packet exceeds the compact sharing limit. Use the explicit project path and selected task IDs instead.","warning");return;}
    const current=()=>!state.disposed&&epoch===state.bindingEpoch&&sessionId===state.controlSessionId&&state.snapshot===s;
    try{await rpc("ui/update-model-context",{content:[{type:"text",text:JSON.stringify(packet,null,2)}]});if(current())notify(state.entry==="thread"?"Bounded project context attached to this conversation.":"Bounded project context attached to this sidebar app's own conversation.","success");}
    catch(error){if(current())notify(errorMessage(error),"error");}
  }
  function stat(label,value,iconName,tone="teal") {
    const c=node("div","stat-card"),i=node("span","stat-icon");i.append(icon(iconName));c.append(i,node("strong","stat-number",value),node("span","stat-label",label));c.dataset.tone=tone;return c;
  }
  function renderOverview(out) {
    const s=state.snapshot,ts=tasks(),focus=s.focus||{},counts={};
    STATES.forEach(k=>counts[k]=ts.filter(t=>t.status===k).length);
    const complete=new Set(ts.filter(t=>t.status==="done").map(t=>t.id));
    const ready=ts.filter(t=>t.status==="todo"&&(t.dependsOn||[]).every(id=>complete.has(id))).length;
    const hero=node("section","hero"),copy=node("div","hero-copy");
    copy.append(node("p","hero-kicker","ONE OBJECTIVE. REVIEWABLE PROGRESS."),node("h2","hero-title",focus.objective||"Choose one clear outcome."),node("p","hero-description",focus.objective?"Continue from the selected task and its evidence. Your project records preserve the objective, ownership and next step.":"This scope has no current objective. Record the outcome, choose a bounded task, and leave the next session a precise starting point."));
    copy.append(button(focus.objective?"Review current focus":"Set current focus",openFocus,"button button-primary","focus"));
    const flow=node("div","hero-flow");
    [["Record","context"],["Work","tasks"],["Evidence","file"],["Review","check"]].forEach(([label,ic],i)=>{const step=node("div","flow-step");step.append(icon(ic),node("span","",label));flow.append(step);if(i<3){const arrow=node("span","flow-arrow");arrow.append(icon("arrow"));flow.append(arrow);}});
    hero.append(copy,flow);out.append(hero);
    const stats=node("div","stats-grid");stats.append(stat("Canonical tasks",ts.length,"tasks"),stat("In progress",counts.in_progress,"clock","violet"),stat("Dependency-ready",ready,"connect"),stat("Needs owner review",counts.needs_review,"shield","amber"));out.append(stats);
    const grid=node("div","section-grid"),focused=ts.filter(t=>(focus.taskIds||[]).includes(t.id));
    grid.append(panel("Current work","Existing task IDs selected by WORK/FOCUS.json",focused.length?focused.map(taskRow):[empty("No focused tasks","Choose existing tasks when you set the current focus.","focus")],button("Set focus",openFocus,"button button-small button-quiet")));
    const review=ts.filter(t=>t.status==="needs_review");
    grid.append(panel("Acceptance queue","Evidence returns here before accepted completion.",review.length?review.slice(0,5).map(taskRow):[empty("No tasks awaiting review","A completed tool run becomes evidence. Owner review establishes acceptance.","check")]));
    out.append(grid);
    const warnings=arr(s.warnings,"warnings");
    if(warnings.length){const p=panel("Scope observations","Retained gaps and constraints",warnings.map(w=>node("p","read-only-note",typeof w==="string"?w:JSON.stringify(w))));out.append(p);}
    const records=node("div","file-grid");
    [["WORK/TASKS.json","Task state and original evidence"],["WORK/FOCUS.json","Selected objective and task pointers"],["CURRENT.md","Generated resume view"],["MEMORY/PROJECT.md","Reviewed facts and continuity"]].forEach(([path,desc])=>{const c=node("div","file-card");c.append(icon("file"),node("strong","path-text",path),node("span","muted",desc));records.append(c);});
    out.append(panel("One source for each fact","The GUI reads canonical records; it does not create another task ledger.",[records]));
  }
  function taskRow(t) {
    const b=button("",()=>openTask(t),"list-row"),main=node("span","list-row-main");
    main.append(node("strong","list-row-title",t.title),node("span","list-row-meta",t.id+" · "+t.owner+" · "+LABELS[t.status]));
    b.replaceChildren(icon("tasks"),main,badge(LABELS[t.status],t.status==="needs_review"?"amber":t.status==="done"?"teal":"muted"));return b;
  }
  function renderTasks(out) {
    const toolbar=node("div","task-toolbar"),search=node("input","task-search");
    search.type="search";search.placeholder="Find a task, owner, next action…";search.setAttribute("aria-label","Search tasks");search.value=state.search;
    search.addEventListener("input",()=>{state.search=search.value;renderBoard(board);});
    const owner=node("select");owner.setAttribute("aria-label","Filter by owner");option(owner,"","All owners");
    agents().forEach(a=>option(owner,actor(a),actor(a)));owner.value=state.owner;owner.addEventListener("change",()=>{state.owner=owner.value;renderBoard(board);});
    const status=node("select");status.setAttribute("aria-label","Filter by task state");option(status,"","All states");STATES.forEach(k=>option(status,k,LABELS[k]));status.value=state.status;status.addEventListener("change",()=>{state.status=status.value;renderBoard(board);});
    toolbar.append(search,owner,status,button("New task",openCreate,"button button-primary","plus"));out.append(toolbar);
    const board=node("div","kanban");
    board.tabIndex=0;board.setAttribute("role","region");board.setAttribute("aria-label","Task board by status");
    out.append(board);renderBoard(board);
    if(!tasks().length)out.append(empty("Start with one bounded task","Describe the outcome, owner and acceptance criteria. A preview lets you inspect the exact proposed record before applying it.","tasks",button("Prepare first task",openCreate,"button button-primary","plus")));
    out.append(node("p","subtle","Task movement follows canonical transitions. Review the acceptance criteria and original evidence before accepting done."));
  }
  function renderBoard(board) {
    board.replaceChildren();const q=state.search.trim().toLowerCase();
    const filtered=tasks().filter(t=>(!q||[t.id,t.title,t.owner,t.nextAction,t.blocker].some(v=>String(v||"").toLowerCase().includes(q)))&&(!state.owner||t.owner===state.owner)&&(!state.status||t.status===state.status));
    (state.status?[state.status]:STATES).forEach(status=>{
      const col=node("section","kanban-column");col.dataset.status=status;const found=filtered.filter(t=>t.status===status),head=node("div","column-header"),label=node("div");label.append(node("span","column-dot"),node("h2","",LABELS[status]));head.append(label,node("span","column-count",found.length));col.append(head);
      found.forEach(t=>{const b=button("",()=>openTask(t),"task-card"),top=node("span","task-card-top");top.append(node("span","task-id",t.id));if((state.snapshot.focus?.taskIds||[]).includes(t.id))top.append(badge("Focused","violet"));
        const foot=node("span","task-footer");foot.append(node("span","avatar",t.owner.replace("agent.","")),node("span","",t.owner),node("span","task-meta",(t.evidence||[]).length+" evidence"));
        b.replaceChildren(top,node("strong","task-title",t.title),node("span","task-next",t.blocker||t.nextAction||"Inspect acceptance and evidence"),foot);col.append(b);});
      if(!found.length)col.append(node("p","muted","No tasks"));board.append(col);
    });
  }
  function roleEntry(a,registered) {
    const id=actor(a),copy=ROLE_COPY[id]||[id,a.purpose||a.role||"Scoped project record"],card=node("article","role-card"),head=node("div","panel-header"),ic=node("span","role-icon");ic.append(icon(id==="agent.1"?"shield":"agents"));
    head.append(ic,badge(registered?"Registered":"Catalog definition",registered?"teal":"muted"));card.append(head,node("h3","",copy[0]),node("p","role-id",id),node("p","role-description",copy[1]));
    const count=tasks().filter(t=>t.owner===id).length;card.append(node("p","role-details",registered?count+" owned task"+(count===1?"":"s")+" · record registration":"No runtime or permission follows this row."));
    return card;
  }
  function renderAgents(out) {
    const controls=node("div","form-actions");
    controls.append(button("Manage agents & worker records",()=>setView("commands"),"button button-primary","agents"),button("Set up roles, BOTs & access",()=>setView("settings"),"button button-quiet","settings"));
    out.append(controls);
    const registered=new Set(agents().map(actor)),defaults=arr(state.snapshot.roleDefaults,"roleDefaults"),roles=new Map();
    defaults.filter(a=>a.kind==="agent"||ROLE_COPY[actor(a)]).forEach(a=>roles.set(actor(a),a));agents().forEach(a=>roles.set(actor(a),a));
    if(!roles.size)Object.keys(ROLE_COPY).forEach(id=>roles.set(id,{id}));
    const grid=node("div","roster-grid");roles.forEach((a,id)=>grid.append(roleEntry(a,registered.has(id))));out.append(panel("Agent and role records","Registration describes responsibility; the selected host supplies actual execution and permissions.",[grid]));
    const bots=arr(state.snapshot.autobots,"bots"),catalog=node("div","catalog-grid");
    bots.forEach(b=>{const c=node("article","catalog-card");c.append(icon("context"),node("h3","",b.name||b.id),node("p","muted",(b.functions||[]).join(" · ")),node("code","path-text",b.file||""));catalog.append(c);});
    out.append(panel("AUTOBOT reference panel","Agent Alpha selects only the detailed references needed by the current task.",bots.length?[catalog]:[empty("No AUTOBOT catalog in this scope","Use the selected-scope setup guide when this optional reference tier is needed.","context")]));
    const providers=arr(state.snapshot.providers,"providers");
    out.append(panel("Provider navigation","Installed, authenticated and executed are different observations.",providers.length?[table(["Product","Lane","Source capability"],providers.map(p=>[p.name||p.id,p.lane||"—",p.execution||p.state||"Navigation reference"]))]:[node("p","muted","Provider navigation was not included in this snapshot. No account or runtime state is inferred.")]));
  }
  function table(headers,rows) {
    const wrap=node("div","table-wrap"),t=node("table"),thead=node("thead"),tr=node("tr");
    headers.forEach(h=>{const c=node("th","",h);c.scope="col";tr.append(c);});thead.append(tr);const body=node("tbody");
    rows.forEach(row=>{const tr=node("tr");row.forEach(value=>{const td=node("td");td.textContent=typeof value==="string"?value:JSON.stringify(value);tr.append(td);});body.append(tr);});t.append(thead,body);wrap.append(t);return wrap;
  }
  function renderAgenda(out) {
    const s=state.snapshot,agenda=s.agenda||{},options=arr(agenda.options,"options"),settings=arr(agenda.settings,"settings"),decisions=arr(s.accessDecisions,"decisions"),roles=arr(s.roleDefaults,"roleDefaults");
    const stats=node("div","stats-grid");stats.append(stat("Selected Agenda options",options.length,"settings"),stat("Access decisions",decisions.length,"shield","amber"),stat("Stock role definitions",roles.length,"agents","violet"),stat("Template permission grant","None","shield"));out.append(stats);
    out.append(panel("Agenda context selection","Default choices remain unset until a reviewed project selection exists.",options.length?[table(["Option","Selection","Reference"],options.map(o=>[o.id||o.botId||o.bot||"Option",o.value||o.selection||o.state||"Recorded",o.providerRulesPath||o.rulesPath||o.rules||o.path||"—"]))]:[empty("No project context choices recorded","The stock catalog defines choices. Empty selected options mean no automatic inclusion.","settings")]));
    if(settings.length)out.append(panel("Setting definitions","These definitions describe available choices, not active project selections.",[table(["Definition","Default","Values / purpose"],settings.map(x=>[x.id||x.botId||x.name||"Definition",x.defaultValue??x.default??x.defaultState??"unset",Array.isArray(x.allowedValues||x.values)?(x.allowedValues||x.values).join(", "):x.description||x.purpose||x.kind||"Context selection"]))]));
    out.append(panel("Access Matrix decisions","Reviewed intent is separate from actual OS, repository and provider rights.",decisions.length?[table(["ID / actor","Resource / action","Outcome","Owner / review"],decisions.map(d=>[text(d.id)+" · "+text(d.actor),text(d.resource)+" · "+text(d.action),text(d.decision),text(d.owner)+" · "+date(d.reviewedAt)]))]:[empty("No access decisions recorded","Default-deny role definitions do not authenticate an actor or grant permission.","shield")]));
    out.append(panel("Role defaults","The canonical Access Matrix JSON owns these stock rows.",roles.length?[table(["Actor or pattern","Kind","Template grant","Review"],roles.map(r=>[actor(r)||r.instanceRule||r.id||"—",r.kind||"—",r.templateGrant||"none",r.requiresReview===false?"Recorded exception":"Required"]))]:[node("p","muted","This snapshot does not include stock role rows.")]));
    out.append(panel("Review Agenda and access changes","Record a bounded choice or decision in Settings, then inspect its revision-bound preview before applying it.",[
      node("p","muted","These records describe reviewed project intent. They do not change operating-system or provider permissions.")
    ],extraPanels.has("settings")?button("Open Settings",()=>setView("settings"),"button button-primary","settings"):undefined));
  }
  function handoffText() {
    const s=state.snapshot,focus=s.focus||{},selected=tasks().filter(t=>(focus.taskIds||[]).includes(t.id));
    const a=["Use the selected .SYSTEMX project records.","Scope: "+text(s.scope.name)+" ("+text(s.scope.kind)+")","Records: "+text(s.scope.recordsPath),"Template: "+text(s.scope.templateVersion),"Observed record revision: "+s.revision,"","Current objective: "+text(focus.objective,"Not selected"),"Focused task IDs: "+((focus.taskIds||[]).join(", ")||"None selected"),"Checkpoint: "+text(focus.checkpoint,"None selected"),""];
    if(s.projectIdentity?.initialized===true&&/^[0-9a-f]{48}$/.test(s.projectIdentity.projectId||""))a.splice(3,0,"Portable .SYSTEMX project ID: "+s.projectIdentity.projectId+" (public identifier; no authentication or merge authority)");
    selected.slice(0,10).forEach(t=>{a.push(t.id+" · "+t.title,"Owner/state: "+t.owner+" / "+t.status,"Acceptance: "+(t.acceptance||[]).join("; "),"Evidence: "+((t.evidence||[]).join("; ")||"None recorded"),"Next action: "+text(t.nextAction,t.blocker||"Inspect canonical evidence"),"");});
    a.push("Read applicable host/repository instructions, then START-HERE.md, current focus, accepted context, plan, relevant tasks and assigned memory. Recheck changed or volatile facts. Use only authorized tools and retain original evidence. Preserve accepted work and checkpoint the exact next action.");
    return a.join("\n");
  }
  function renderContext(out) {
    const s=state.snapshot,scope=s.scope||{},focus=s.focus||{};
    const grid=node("div","detail-grid");grid.append(definition("PROJECT",scope.projectRoot,true),definition("RECORDS",scope.recordsPath,true),definition("SELECTED DEFAULTS",scope.defaultsPath,true),definition("OBSERVED REVISION",s.revision,true));
    out.append(panel("Selected scope","Project choice is fixed for this plugin session. No sibling memory is loaded.",[grid]));
    const focusContent=node("div","stack");focusContent.append(node("h3","",focus.objective||"No current objective"),list(focus.taskIds,"No task pointers selected."),node("p","muted","Checkpoint: "+text(focus.checkpoint,"None selected")));
    out.append(panel("Current focus","Changing focus selects existing work; it does not change task status.",[focusContent],button("Preview focus change",openFocus,"button button-small button-primary","focus")));
    const p=node("div","handoff"),area=node("textarea");area.readOnly=true;area.rows=13;area.value=handoffText();area.setAttribute("aria-label","Bounded session handoff packet");p.append(area,button("Copy session handoff",()=>copyHandoff(area),"button button-primary","copy"));
    out.append(panel("Resume packet","A compact handoff from the selected objective and focused tasks.",[p]));
    const paths=node("div","file-grid");
    ["AGENTS.md","START-HERE.md","GLOBAL/CONTEXT.md","PLAN/MASTER-PLAN.md","MEMORY/PROJECT.md","AGENTS/agent.0/MEMORY.md"].forEach(path=>{const c=node("div","file-card");c.append(icon("file"),node("strong","path-text",path));paths.append(c);});out.append(panel("Context source pointers","Open the applicable files in the host for the work that needs them.",[paths]));
  }
  async function copyHandoff(area) {
    try {if(!navigator.clipboard?.writeText)throw new Error("Clipboard unavailable");await navigator.clipboard.writeText(area.value);notify("Session handoff copied.","success");}
    catch {area.focus();area.select();notify("The host did not provide clipboard access. The handoff is selected so you can copy it manually.","info");}
  }
  function openDialog(title,eyebrow="PROJECT RECORD") {
    $("dialog-feedback").textContent="";
    state.returnFocus=document.activeElement;$("dialog-title").textContent=title;$("dialog-eyebrow").textContent=eyebrow;$("dialog-body").replaceChildren();
    if(!$("workspace-dialog").open)$("workspace-dialog").showModal();return $("dialog-body");
  }
  // In an embedded panel the browser can otherwise move focus into the host
  // at either edge of a modal. Keep native tab order between the two ends.
  function cycleDialogFocus(event) {
    const dialog=event.currentTarget;
    if(!dialog.open||event.key!=="Tab"||event.defaultPrevented||event.ctrlKey||event.altKey||event.metaKey||event.isComposing)return;
    const stops=[...dialog.querySelectorAll("a[href],button,input,select,textarea,summary,[tabindex]")].filter(el=>{
      if(el.tabIndex<0||el.matches(":disabled,input[type=hidden]")||el.closest("[hidden],[inert]"))return false;
      if(el.checkVisibility)return el.checkVisibility({visibilityProperty:true});
      return getComputedStyle(el).visibility==="visible"&&getComputedStyle(el).display!=="none";
    });
    const first=stops[0],last=stops.at(-1);
    if(document.activeElement!==dialog&&document.activeElement!==(event.shiftKey?first:last))return;
    event.preventDefault();
    (event.shiftKey?last:first)?.focus();
  }
  function restoreFocus(target,fallback=$("content")) {
    const available=control=>control?.isConnected&&!control.disabled&&!control.closest("[hidden],[inert],dialog:not([open])");
    const control=available(target)?target:available(fallback)?fallback:null;
    control?.focus();
    if(document.activeElement!==control&&available(fallback))fallback.focus();
  }
  function closeDialog({discardDrafts=false}={}) {
    if(discardDrafts&&state.busy)return;
    if(discardDrafts)discardDialogDrafts();$("workspace-dialog").close();restoreFocus(state.returnFocus);
  }
  function closePreview(event) {
    event?.preventDefault();if(state.busy)return;
    $("preview-dialog").close();restoreFocus(previewReturnFocus);
  }
  function detailSection(title,items,emptyMessage) {const b=node("section","detail-section");b.append(node("h3","",title),list(items,emptyMessage));return b;}
  function openTask(t) {
    const body=openDialog(t.title,t.id+" · "+LABELS[t.status]),summary=node("div","detail-grid");
    summary.append(definition("OWNER",t.owner),definition("STATE",LABELS[t.status]),definition("UPDATED",date(t.updatedAt)),definition("MILESTONE",t.milestone));body.append(summary);
    if(t.nextAction)body.append(detailSection("Next action",[t.nextAction]));
    if(t.blocker)body.append(detailSection("Current blocker",[t.blocker]));
    body.append(detailSection("Acceptance criteria",t.acceptance),detailSection("Owned scope",t.scope,"No paths recorded."),detailSection("Dependencies",t.dependsOn,"No dependencies recorded."),detailSection("Original evidence references",t.evidence,"No evidence recorded."));
    const history=node("section","detail-section");history.append(node("h3","","Transition history"));
    (t.history||[]).forEach(h=>{const item=node("div","history-item");item.append(badge(LABELS[h.status]||h.status),node("strong","",h.owner+" · "+date(h.at)),node("p","",h.note||"State recorded"));if(h.evidence?.length)item.append(node("p","muted",h.evidence.join(" · ")));history.append(item);});body.append(history);
    body.append(node("p","subtle","Current title, scope, acceptance and dependencies are read-only in this first task controller."),button("Prepare task update",()=>openUpdate(t),"button button-primary","tasks"));
  }
  let fieldSequence=0;
  // Associate persistent feedback with its field without replacing any help.
  const fieldErrors=new WeakMap();
  function clearFieldError(input) {
    const error=fieldErrors.get(input);
    if(!error)return;
    const refs=(input.getAttribute("aria-describedby")||"").split(/\s+/).filter(id=>id&&id!==error.id);
    if(refs.length)input.setAttribute("aria-describedby",refs.join(" "));
    else input.removeAttribute("aria-describedby");
    const region=input.closest("#workspace-dialog")?$("dialog-feedback"):$("announce-error");
    if(region.textContent===error.textContent)region.textContent="";
    input.removeAttribute("aria-invalid");error.remove();fieldErrors.delete(input);
  }
  function setFieldError(input,message) {
    let error=fieldErrors.get(input);
    if(!error){
      error=node("span",input.id==="quick-project-path"?"project-picker-error":"field-error");
      error.id="field-error-"+(++fieldSequence);
      // Keep the error out of the control's implicit accessible name.
      const label=input.closest("label");
      if(input.id==="quick-project-path")input.closest(".project-path-row").querySelector(".project-path-readback").prepend(error);
      else if(label&&input.hasAttribute("aria-labelledby"))label.append(error);
      else (label||input).after(error);
      input.setAttribute("aria-describedby",[input.getAttribute("aria-describedby"),error.id].filter(Boolean).join(" "));
      fieldErrors.set(input,error);
    }
    input.setAttribute("aria-invalid","true");
    error.textContent=message;
  }
  document.addEventListener("invalid",event=>{
    const input=event.target;
    if(!input.matches("input,select,textarea"))return;
    event.preventDefault();
    setFieldError(input,input.validationMessage||"Check this field before continuing.");
    const fields=Array.from(input.form?.elements||[]);
    const first=fields.find(field=>field.willValidate&&!field.validity.valid)||input;
    if(input===first){
      if(document.activeElement===input){
        const region=input.closest("#workspace-dialog")?$("dialog-feedback"):$("announce-error");
        region.dataset.tone="error";region.textContent=input.validationMessage;
      }
      else input.focus();
    }
  },true);
  for(const event of ["input","change"])document.addEventListener(event,e=>{
    if(e.target.validity?.valid)clearFieldError(e.target);
  });
  function field(label,name,{type="text",value="",required=false,help="",wide=false,options,rows=3,maxLength=2000}={}) {
    const wrap=node("label","field"+(wide?" field-wide":"")),labelText=node("span","field-label",label);
    let input;if(options){input=node("select");options.forEach(o=>option(input,typeof o==="string"?o:o.value,typeof o==="string"?o:o.label));}
    else if(type==="textarea"){input=node("textarea");input.rows=rows;}
    else {input=node("input");input.type=type;}
    input.name=name;input.value=value??"";input.required=required;if(!options)input.maxLength=maxLength;
    labelText.id="field-label-"+(++fieldSequence);
    input.setAttribute("aria-labelledby",labelText.id);
    wrap.append(labelText,input);
    if(help){
      const note=node("span","field-help",help);note.id="field-help-"+fieldSequence;
      input.setAttribute("aria-describedby",note.id);wrap.append(note);
    }
    return {wrap,input};
  }
  function option(select,value,label){const o=node("option","",label);o.value=value;select.append(o);}
  function absoluteProjectPath(value){return value.startsWith("/")||/^[a-z]:[\\/]/i.test(value)||/^\\\\[^\\]+\\[^\\]+/.test(value);}
  function loseVerification(){
    verificationFailed=true;
    state.bindingVerified=false;state.snapshot=null;state.setup=null;state.preview=null;
    invalidateProjectNavigation(null);
    $("read-time").textContent="Unverified";
    $("apply-button").disabled=true;
    showConnectionState("Project unverified. Editing is off.");
    render();
  }
  async function retryVerification(){
    if(!verificationFailed||state.busy||state.disposed)return;
    state.busy=true;render();
    try{
      // A failed switch might have left either binding on the server.
      // Only read this session. Never repeat the failed write or selection.
      const observed=await nativeTool("systemx_snapshot",{},true);
      if(state.disposed)return;
      verificationFailed=false;
      if(!acceptSnapshot(observed))throw new Error("Missing project status");
      state.bindingVerified=true;
      const access=state.snapshot?.scope?.writable||state.setup?.writable?"Reviewed changes enabled.":"Read-only.";
      notify((state.snapshot?"Verified "+state.snapshot.scope.projectRoot+". ":"No project is open. ")+access,"success");
    }catch{
      loseVerification();
      notify("Verification failed. Check the plugin connection or reconnect through Project access.","error");
    }finally{
      state.busy=false;
      if(!state.disposed){
        render();
        if(state.bindingVerified)loadProjects({automatic:true});
        ($("retry-verification")||$("view-title")).focus();
      }
    }
  }
  async function selectNativeScope(arguments_,{keepSetupDraft=false}={}) {
    if(state.transport!=="native"||!state.controlSessionId)throw new Error("Project selection is available only through the connected native plugin panel.");
    if(state.busy)throw new Error("Finish the current reviewed operation before selecting another scope.");
    if(keepSetupDraft&&(hasDirtyDrafts({keepSetupDraft:true})||state.preview)){
      throw new Error("Finish or discard the other open changes before enabling setup. Your setup draft is still here.");
    }
    // Advance before sending the rebind. Older snapshot/settings requests may
    // still finish; their responses must never describe the new selection.
    clearDrafts({keepSetupDraft});projects.pendingSwitch=null;if($("project-switch-dialog").open)$("project-switch-dialog").close();
    stopContextPoll(true);invalidateProjectNavigation(arguments_.target??null);state.bindingEpoch+=1;state.bindingVerified=false;state.busy=true;state.preview=null;state.search="";state.owner="";state.status="";
    if($("preview-dialog").open)$("preview-dialog").close();
    if($("workspace-dialog").open)closeDialog();
    window.dispatchEvent(new CustomEvent("systemx:binding-changed",{detail:{keepSetupDraft}}));
    verificationFailed=false;
    state.snapshot=null;state.setup={setupRequired:true,scope:null,revision:"",tasks:[],writable:false};
    showConnectionState("Checking the selected project…");
    $("read-time").textContent="Not yet observed";$("content").inert=true;render();
    notify("Selecting the reviewed scope. Earlier forms and responses cannot update this selection.");
    try {
      const args={pairedGui:false,allowWrites:arguments_.allowWrites===true};
      if(arguments_.target)args.target=arguments_.target;
      if(arguments_.project)args.project=arguments_.project;
      const result=await nativeTool("systemx_open_dashboard",args);
      if(!acceptSnapshot(result))throw new Error("The plugin did not return the selected scope. Reopen Select project and inspect the records.");
      state.bindingVerified=true;render();
      if(result.snapshot?.scope&&state.view==="new-project")setView("overview");
      notify(result.snapshot?.scope?"Selected scope connected. "+(result.snapshot.scope.writable?"Reviewed changes are enabled for this panel.":"This panel is read-only."):"New-project workflow selected. "+(result.snapshot?.writable?"Reviewed setup is enabled; each installation still requires its own preview and Apply.":"Setup is read-only until you explicitly enable reviewed setup."),"success");
      return result;
    } catch(error) {
      // A rejected selection may leave the previous server binding intact.
      // Read it back before allowing the page to describe its write mode.
      try {
        const observed=await nativeTool("systemx_snapshot",{},true);
        if(!acceptSnapshot(observed))throw new Error("No current binding snapshot");
        state.bindingVerified=true;render();
      } catch {
        loseVerification();
        throw new Error("Selection failed and the current binding is unverified. Retry verification or reconnect through Project access. "+errorMessage(error));
      }
      const scope=state.snapshot?.scope,actual=scope?(scope.projectRoot+(scope.kind==="project"?" · child "+scope.name:"")+" · "+(scope.writable?"reviewed changes enabled":"read-only")):"unbound new-project workflow · "+(state.setup?.writable?"reviewed setup enabled":"read-only");
      throw new Error("Selection failed. The server's current scope remains "+actual+". "+errorMessage(error));
    } finally {
      state.busy=false;$("content").inert=false;renderHeader();
      if(state.bindingVerified)loadProjects({automatic:true});
      else if(verificationFailed){render();$("retry-verification").focus();}
    }
  }
  function openProjectSelection({discardDrafts=false}={}) {
    if(state.transport!=="native"||!state.bridgeReady)return;
    if(!discardDrafts&&(hasDirtyDrafts()||state.preview)){requestProjectSwitch({mode:"scope"},"Choose a containing folder, optional registered child and reviewed-control setting.");return;}
    const body=openDialog("Project access","THIS PANEL"),form=node("form","stack"),grid=node("div","form-grid");
    form.append(node("p","muted","Choose the main project folder or one of its registered subprojects. This panel starts read-only. Every change still needs a preview and Apply."));
    const target=field("Containing project folder","target",{required:true,value:state.snapshot?.scope?.projectRoot||"",wide:true,maxLength:4096,help:"Absolute path to the folder containing .SYSTEMX. Do not choose the plugin cache or a .SYSTEMX records folder."});
    const project=field("Registered child name (optional)","project",{value:state.snapshot?.scope?.kind==="project"?state.snapshot.scope.name:"",wide:true,maxLength:80,help:"A registered child is a named subproject already registered in the containing folder. Leave empty to use that folder’s own .SYSTEMX records."});
    const writeLabel=node("label","check-option field-wide native-write-choice"),write=node("input");write.type="checkbox";write.name="allowWrites";write.checked=false;
    writeLabel.append(write,node("span","","Enable reviewed local controls for this selected project"));
    const review=node("p","native-scope-review"),description=node("p","field-help","Enabling local controls permits reviewed record/document changes and separately reviewed worker launches in this scope. Enabling it starts no process and grants no provider account access. Changing selection discards unsaved forms and document drafts in this panel.");
    const update=()=>{review.textContent="Selection to open: "+(target.input.value||"No containing folder entered")+" · "+(project.input.value.trim()?"registered child "+project.input.value.trim():"outer root")+" · "+(write.checked?"reviewed changes enabled":"read-only");};
    target.input.addEventListener("input",update);project.input.addEventListener("input",update);write.addEventListener("change",update);update();
    grid.append(target.wrap,project.wrap,writeLabel,description,review);
    const actions=node("div","form-actions"),cancel=button("Cancel",closeDialog,"button button-quiet"),submit=node("button","button button-primary","Open reviewed selection");submit.type="submit";
    actions.append(cancel,submit);form.append(grid,actions);body.append(form);
    body.append(button("Start a new project instead",async()=>{try{await selectNativeScope({allowWrites:false});setView("new-project");}catch(error){notify(errorMessage(error),"error");}},"button button-quiet","plus"));
    form.addEventListener("submit",async event=>{
      event.preventDefault();if(!form.reportValidity())return;
      const value=target.input.value;
      if(!absoluteProjectPath(value)){target.input.setCustomValidity("Enter an absolute containing project folder.");target.input.reportValidity();target.input.addEventListener("input",()=>target.input.setCustomValidity(""),{once:true});return;}
      submit.disabled=true;
      try{await selectNativeScope({target:value,project:project.input.value.trim(),allowWrites:write.checked});}
      catch(error){notify(errorMessage(error),"error");if(submit.isConnected)submit.disabled=false;}
    });
    target.input.focus();
  }
  function formShell(title,description) {
    const body=openDialog(title,"PREPARE A REVIEWED CHANGE"),f=node("form","stack");f.append(node("p","muted",description));
    if(state.snapshot&&!state.snapshot.scope?.writable)f.append(node("p","read-only-note","This session is read-only. You can inspect a preview, but applying it requires reviewed changes enabled by the plugin host."));
    const grid=node("div","form-grid"),actions=node("div","form-actions"),cancel=button("Cancel",()=>closeDialog({discardDrafts:true}),"button button-quiet"),submit=node("button","button button-primary","Preview change");submit.type="submit";actions.append(cancel,submit);f.append(grid,actions);body.append(f);return {f,grid,submit};
  }
  function ownerOptions() {return agents().map(a=>({value:actor(a),label:actor(a)+(a.role?" · "+a.role:"")}));}
  function openCreate() {
    if(!state.snapshot)return;const {f,grid,submit}=formShell("Create a bounded task","A new task starts at todo. Add observable acceptance before expanding the work.");
    const fields=[
      field("Task title","title",{required:true,wide:true,maxLength:300}),
      field("Owner","owner",{options:ownerOptions(),value:"agent.0"}),
      field("Milestone (optional)","milestone",{help:"Use an existing M- ID from the Master Plan.",maxLength:40}),
      field("Acceptance criteria","acceptance",{type:"textarea",required:true,wide:true,help:"One observable criterion per line.",rows:4,maxLength:8000}),
      field("Owned paths / scope","scope",{type:"textarea",help:"One contained project path or scope per line."}),
      field("Dependencies","dependsOn",{type:"textarea",help:"One existing TASK- ID per line."}),
      field("Concrete next action","nextAction",{type:"textarea",wide:true,rows:2,maxLength:2000})
    ];fields.forEach(x=>grid.append(x.wrap));
    trackFormDraft(f,"task.create");
    f.addEventListener("submit",async e=>{e.preventDefault();const d=new FormData(f);await prepare("task.create",{title:String(d.get("title")).trim(),owner:String(d.get("owner")),acceptance:lines(d.get("acceptance")),scope:lines(d.get("scope")),dependsOn:lines(d.get("dependsOn")),milestone:String(d.get("milestone")).trim(),nextAction:String(d.get("nextAction")).trim()},submit);});
    fields[0].input.focus();
  }
  function openUpdate(t) {
    const {f,grid,submit}=formShell("Update "+t.id,"Only the selected task's state, owner, next action, blocker and appended evidence change. History is retained.");
    const transitions=state.snapshot.capabilities?.transitions||{},allowed=Array.isArray(transitions[t.status])?transitions[t.status]:(TRANSITIONS[t.status]||[]);
    const fields=[
      field("State","status",{options:[t.status,...allowed].map(k=>({value:k,label:LABELS[k]||k})),value:t.status}),
      field("Owner","owner",{options:ownerOptions(),value:t.owner}),
      field("Next action","nextAction",{type:"textarea",value:t.nextAction||"",wide:true,rows:2}),
      field("Blocker","blocker",{type:"textarea",value:t.blocker||"",help:"Required for blocked; cleared by other states."}),
      field("Append evidence references","evidence",{type:"textarea",help:"New original-evidence pointers, one per line. Existing evidence stays."}),
      field("Completion reviewer","reviewer",{options:[{value:"",label:"No completion review"},{value:"agent.0",label:"Agent 0"},{value:"user",label:"User / owner"}],value:"",help:"Used only for accepted done; attribution is recorded."}),
      field("Change note","note",{type:"textarea",help:"A reason is required when cancelling.",rows:2,wide:true})
    ];fields.forEach(x=>grid.append(x.wrap));
    trackFormDraft(f,"task.update:"+t.id);
    f.addEventListener("submit",async e=>{e.preventDefault();const d=new FormData(f);await prepare("task.update",{taskId:t.id,status:String(d.get("status")),owner:String(d.get("owner")),nextAction:String(d.get("nextAction")).trim(),blocker:String(d.get("blocker")).trim(),evidence:lines(d.get("evidence")),reviewer:String(d.get("reviewer")),note:String(d.get("note")).trim()},submit);});
    fields[0].input.focus();
  }
  function openFocus() {
    if(!state.snapshot)return;const focus=state.snapshot.focus||{}, {f,grid,submit}=formShell("Select current focus","Focus names the current outcome and existing task IDs. It leaves task states unchanged.");
    const objective=field("Current objective","objective",{type:"textarea",required:true,value:focus.objective||"",wide:true,maxLength:600,rows:3});
    const checkpoint=field("Checkpoint (optional)","checkpoint",{value:focus.checkpoint||"",wide:true,maxLength:300,help:"An existing .md file under MEMORY/sessions/, excluding README.md."});grid.append(objective.wrap);
    const picks=node("fieldset","field field-wide"),legend=node("legend","field-label","Focused tasks · choose up to 10"),checks=node("div","check-grid");
    tasks().forEach(t=>{const l=node("label","check-option"),c=node("input");c.type="checkbox";c.name="taskIds";c.value=t.id;c.checked=(focus.taskIds||[]).includes(t.id);l.append(c,node("span","",t.id+" · "+t.title));checks.append(l);});
    picks.append(legend,tasks().length?checks:node("p","muted","Create a task first, or set the outcome without task pointers."));grid.append(picks,checkpoint.wrap);
    trackFormDraft(f,"focus.set");
    f.addEventListener("submit",async e=>{e.preventDefault();const d=new FormData(f),ids=d.getAll("taskIds");if(ids.length>10){notify("Select at most ten task IDs for the current focus.","warning");return;}await prepare("focus.set",{objective:String(d.get("objective")).trim(),taskIds:ids,checkpoint:String(d.get("checkpoint")).trim(),clear:false},submit);});
    if(focus.objective||focus.taskIds?.length)f.append(button("Prepare clearing the focus",()=>prepare("focus.set",{clear:true},submit,null),"button button-danger button-small"));
    objective.input.focus();
  }
  async function prepare(operation,payload,submit,sourceForm=submit?.form) {
    if(state.busy)return;submit.disabled=true;state.busy=true;renderHeader();
    const draft=captureFormDraft(sourceForm),returnFocus=submit||document.activeElement;
    try {const result=await callTool("systemx_preview",{operation,payload});const p=result?.preview||result;
      const id=p?.previewId||p?.id,revision=p?.expectedRevision||p?.revision;
      if(typeof id!=="string"||typeof revision!=="string")throw new Error("The plugin did not return a valid revision-bound preview.");
      state.preview={...p,previewId:id,expectedRevision:revision,operation,payload,applyTool:"systemx_apply",draft,returnFocus};renderPreview();notify("Preview prepared. Review the exact proposed change before applying it.");
    } catch(error){await showError(error);} finally {state.busy=false;submit.disabled=false;renderHeader();}
  }
  function renderPreview() {
    const p=state.preview,body=$("preview-body");body.replaceChildren();
    $("preview-title").textContent=p.title||"Review proposed change";
    body.append(node("p","review-summary",({"task.create":"Create one new canonical task in todo.","task.update":"Update one canonical task and retain its history.","focus.set":"Change the selected objective and task pointers."})[p.operation]||p.title||p.operation||"Review the proposed records."));
    const meta=node("div","preview-meta");
    const scope=state.snapshot?.scope,setupTarget=p.target||p.after?.target||p.after?.installation?.target||p.payload?.target;
    const target=setupTarget||scope?.projectRoot;
    if(target)meta.append(definition("SELECTED PROJECT",target,true));
    if(p.operation!=="project.create"&&scope?.recordsPath)meta.append(definition("RECORDS TO MODIFY",scope.recordsPath,true));
    meta.append(definition("EXPECTED REVISION",p.expectedRevision,true));if(p.expiresAt)meta.append(definition("EXPIRES",date(p.expiresAt)));body.append(meta);
    const before=p.before??p.current??{},after=p.after??p.proposed??p.payload;
    const diff=node("div","diff-grid");
    for(const [title,value] of [["Current record",before],["Proposed record",after]]){
      const box=node("section","diff-panel"),record=node("pre","code-block",JSON.stringify(value,null,2));
      record.tabIndex=0;record.setAttribute("role","region");record.setAttribute("aria-label",title);
      box.append(node("h3","",title),record);diff.append(box);
    }
    body.append(diff);
    const writable=canApply(p);$("apply-button").disabled=!writable;
    if(!writable)body.append(node("p","read-only-note","Read-only session: this preview will not be applied. Enable reviewed changes through the selected plugin setup before preparing a new change."));
    body.append(node("p","subtle","Apply checks the project revision again under the canonical coordination lock. A stale or expired preview requires a new review."));
    if(!$("preview-dialog").open)previewReturnFocus=p.returnFocus||document.activeElement;
    $("preview-close").disabled=false;$("preview-back").disabled=false;
    $("preview-dialog").showModal();
    // Begin at the summary even when the proposed changes span several screens.
    $("preview-title").tabIndex=-1;
    $("preview-title").focus();$("preview-dialog").scrollTop=0;
  }
  async function applyPreview() {
    const p=state.preview;if(!p||!canApply(p)||state.busy)return;state.busy=true;$("apply-button").disabled=true;renderHeader();
    try {const result=await callTool(p.applyTool||"systemx_apply",{previewId:p.previewId,expectedRevision:p.expectedRevision});
      if(result?.applied===true&&result.partial!==true&&result.complete!==false)settleFormDraft(p.draft);
      state.preview=null;$("preview-dialog").close();closeDialog();
      const warnings=[...(Array.isArray(result?.warnings)?result.warnings:[]),...(result?.warning?[result.warning]:[])].map(w=>typeof w==="string"?w:JSON.stringify(w));
      let observed=acceptSnapshot(result,{keepSetupDraft:p.operation==="project.create"});
      if(!observed){
        try {await refresh(false,{keepSetupDraft:p.operation==="project.create"});observed=true;}
        catch(error){warnings.push("The apply response was received, but current records could not be read back: "+errorMessage(error)+" Refresh the records before preparing another change.");}
      }
      const partial=result?.partial===true,unchanged=result?.applied===false;
      const summary=partial?"Partially applied. Some intended changes remain incomplete. Review the warnings and current records before continuing.":unchanged?"No new change was applied. Review the current records and any warnings.":warnings.length?"Reviewed change applied with warnings.":"Reviewed change applied and canonical records read back.";
      notify(summary,partial||warnings.length?"warning":unchanged?"info":"success",warnings);
      if(!observed)showConnectionState("Apply response received · current record readback unavailable");
      window.dispatchEvent(new CustomEvent("systemx:applied",{detail:{result,operation:p.operation,arguments:p.payload,tool:p.applyTool||"systemx_apply"}}));
      if(document.activeElement===document.body)$("view-title").focus();
    }catch(error){
      state.preview=null;$("preview-dialog").close();await showError(error);
      restoreFocus(previewReturnFocus,$("workspace-dialog").open?$("dialog-close"):$("view-title"));
    }
    finally{state.busy=false;$("apply-button").disabled=false;renderHeader();}
  }
  async function showError(error) {
    const message=errorMessage(error),conflict=error?.code===409||error?.status===409||/stale|revision|conflict|expired|already applied|consumed/i.test(message);
    if(conflict){
      try {await refresh(false);notify(message+" The current records have been refreshed. Prepare and review a new change.","warning");}
      catch {notify(message+" Current record readback is unavailable. Refresh the records before preparing and reviewing a new change.","warning");}
    }
    else notify(message,"error");
  }
  function unpack(result) {
    if(result?.isError){const raw=result.structuredContent||{},message=raw.message||raw.error||(result.content||[]).filter(c=>c.type==="text").map(c=>c.text).join("\n")||"The plugin rejected the request.";const error=new Error(typeof message==="string"?message:JSON.stringify(message));error.code=raw.code||raw.status;throw error;}
    if(result?.structuredContent)return result.structuredContent;
    if(result?.content){for(const item of result.content)if(item.type==="text"){try{return JSON.parse(item.text);}catch{}}}
    return result;
  }
  function canApply(preview){return (typeof preview?.canApply==="boolean"?preview.canApply:typeof preview?.writable==="boolean"?preview.writable:state.snapshot?.scope?.writable)===true;}
  async function showReviewedChange({toolPreview,toolApply,args,title,sourceForm}) {
    if(state.busy)return;state.busy=true;renderHeader();
    const draft=captureFormDraft(sourceForm),returnFocus=sourceForm?.querySelector('button[type="submit"]')||document.activeElement;
    try {
      if(!TOOL_ALLOWLIST.has(toolPreview)||!TOOL_ALLOWLIST.has(toolApply))throw new Error("Unsupported reviewed operation.");
      const result=await callTool(toolPreview,args||{}),p=result?.preview||result,id=p?.previewId||p?.id,revision=p?.expectedRevision||p?.revision;
      if(typeof id!=="string"||typeof revision!=="string")throw new Error("The plugin did not return a valid revision-bound preview.");
      state.preview={...p,previewId:id,expectedRevision:revision,operation:p.operation||title,payload:args,title,applyTool:toolApply,draft,returnFocus};
      renderPreview();notify("Preview prepared. Review the exact proposed change before applying it.");return p;
    }catch(error){await showError(error);throw error;}finally{state.busy=false;renderHeader();}
  }
  async function httpTool(name,payload) {
    const main={"systemx_snapshot":"/api/snapshot","systemx_preview":"/api/preview","systemx_apply":"/api/apply"},url=main[name]||"/api/tools/"+name;
    const options={method:name==="systemx_snapshot"?"GET":"POST",headers:{Authorization:"Bearer "+pairedToken},credentials:"omit",cache:"no-store",referrerPolicy:"no-referrer",mode:"same-origin"};
    if(options.method==="POST"){options.headers["Content-Type"]="application/json";options.body=JSON.stringify(payload||{});}
    const response=await fetch(url,options);let result;
    try{result=await response.json();}catch{throw new Error("The paired control service returned an unreadable response.");}
    if(!response.ok){const message=result.message||result.error||"The control service rejected the request.";const error=new Error(typeof message==="string"?message:JSON.stringify(message));error.code=response.status;throw error;}
    return unpack(result);
  }
  function post(message) {window.parent.postMessage(message,state.hostOrigin);}
  function rpc(method,params) {
    return new Promise((resolve,reject)=>{
      const id=++state.rpcId,timer=setTimeout(()=>{state.pending.delete(id);reject(new Error("The plugin host did not answer. Reopen the installed plugin interface and try the read again."));},120000);
      state.pending.set(id,{resolve,reject,timer});post({jsonrpc:"2.0",id,method,params});
    });
  }
  async function nativeTool(name,payload,recoverBinding=false) {
    if(!state.controlSessionId)throw new Error("This native panel has no isolated control session. Reopen the panel to connect safely.");
    if(name!=="systemx_open_dashboard"&&!state.bindingVerified&&!recoverBinding)throw new Error("This native binding is unverified. Reconnect through Project access before reading or changing records.");
    const controlSessionId=state.controlSessionId,bindingEpoch=state.bindingEpoch;
    const args={...(payload||{}),controlSessionId};
    if(name==="systemx_open_dashboard"){args.pairedGui=false;delete args.isolated;}
    const requireCurrent=()=>{if(bindingEpoch!==state.bindingEpoch||controlSessionId!==state.controlSessionId){const error=new Error("The selected scope changed while the request was running. Its earlier response was ignored; refresh the current records.");error.code=409;throw error;}};
    let envelope;
    try{envelope=await rpc("tools/call",{name,arguments:args});}catch(error){requireCurrent();throw error;}
    requireCurrent();const result=unpack(envelope);
    if(result?.controlSessionId!==controlSessionId)throw new Error("The plugin returned another control session. This panel ignored the response; reopen it before continuing.");
    return result;
  }
  async function callTool(name,payload) {
    if(!state.bridgeReady)throw new Error("The MCP Apps host connection is not ready.");
    if(!TOOL_ALLOWLIST.has(name))throw new Error("Unsupported control operation.");
    if(state.transport==="paired"){
      if(name==="systemx_open_dashboard")throw new Error("A paired page cannot change its scope or write capability. Open another explicit scope through the native plugin or launcher.");
      return httpTool(name,payload);
    }
    if(name==="systemx_open_dashboard")return selectNativeScope(payload||{});
    return nativeTool(name,payload);
  }
  async function refresh(showNotice=true,snapshotOptions) {
    if(!state.bridgeReady)return;
    const buttonFocused=document.activeElement===$("refresh-button"),view=state.view;
    const request={id:++refreshSequence,epoch:state.bindingEpoch,sessionId:state.controlSessionId};refreshRequests.set(request.id,request);renderHeader();
    const current=()=>!state.disposed&&request.epoch===state.bindingEpoch&&request.sessionId===state.controlSessionId;
    const report=(message,tone)=>{
      if(!showNotice||view!==state.view)return;
      notify(message,tone);$("notice").dataset.refresh="true";
    };
    report(state.snapshot?"Refreshing project records…":"Refreshing panel…","info");
    try {
      const s=await callTool("systemx_snapshot",{});if(!current())return;
      // No project data changed. Keep the actual form elements, selection
      // and focus intact, including any unchecked setup acknowledgement.
      if(showNotice&&s.snapshot?.setupRequired===true&&state.setup&&s.snapshot.writable===state.setup.writable){
        state.setup=s.snapshot;
        showConnectionState("Connected to the local plugin.");
      }else if(!acceptSnapshot(s,snapshotOptions))throw new Error("The plugin returned no selected-scope snapshot.");
      report(state.snapshot?"Project records refreshed.":"Panel refreshed. No project is open.","success");
    }
    catch(error){if(showNotice&&current())notify(errorMessage(error),"error");throw error;}
    finally{
      refreshRequests.delete(request.id);renderHeader();
      if(buttonFocused&&current()&&view===state.view&&document.activeElement===document.body)$("refresh-button").focus();
    }
  }
  window.addEventListener("message",event=>{
    if(event.source!==window.parent)return;const m=event.data;
    if(!m||typeof m!=="object"||m.jsonrpc!=="2.0")return;
    if(m.id!==undefined&&state.pending.has(m.id)){
      const pending=state.pending.get(m.id);state.pending.delete(m.id);clearTimeout(pending.timer);
      if(event.origin&&event.origin!=="null")state.hostOrigin=event.origin;
      if(m.error){const error=new Error(m.error.message||"The host rejected the request.");error.code=m.error.code;pending.reject(error);}else pending.resolve(m.result);return;
    }
    if(m.method==="ui/notifications/tool-result"){
      // Host notifications do not carry this page's binding generation. A
      // matching session ID alone cannot establish freshness after a rebind.
      // Use only our own generation-checked RPC results and explicit Refresh.
      return;
    }
    if(m.method==="ui/notifications/host-context-changed"){
      applyHostContext(m.params);
    }
    if(m.method==="ui/resource-teardown"){
      state.disposed=true;stopContextPoll();stopProjectsPoll(true);clearProjectRefreshTimers();clearFolderInspection();cancelProjectBrowser();stopNativeSizing();
      if(m.id!==undefined)post({jsonrpc:"2.0",id:m.id,result:{}});
    }
  });
  window.addEventListener("pagehide",()=>{state.disposed=true;stopContextPoll();stopProjectsPoll(true);clearProjectRefreshTimers();clearFolderInspection();cancelProjectBrowser();stopNativeSizing();});
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden&&state.contextWait){stopContextPoll();render();notify("Connection checking stopped while this panel is hidden. Use Check connection status after sending the draft, or select a project manually.");}
    if(document.hidden&&projects.request?.automatic){stopProjectsPoll();renderQuickIfVisible();}
    if(document.hidden&&projects.autoReloadTimer!==null){clearTimeout(projects.autoReloadTimer);projects.autoReloadTimer=null;}
    if(!document.hidden)scheduleProjectNavigationReload();
  });
  window.addEventListener("focus",scheduleProjectNavigationReload);
  document.addEventListener("focusout",event=>{
    if(!projects.paintPending||!event.target?.closest?.(".project-picker")||projects.paintTimer!==null)return;
    projects.paintTimer=setTimeout(()=>{projects.paintTimer=null;const active=document.activeElement;if(projects.paintPending&&!document.hidden&&!projectPickerHasFocus()&&!active?.closest?.("button,input,select,textarea"))renderQuickIfVisible();},PROJECT_AUTO_RELOAD_DEBOUNCE_MS);
  });
  document.addEventListener("input",event=>{
    const record=draftForms.get(event.target?.form);
    if(record&&formDrafts.get(record.key)===record)syncFormDraft(record);
  });
  document.addEventListener("change",event=>{
    const record=draftForms.get(event.target?.form);
    if(record&&formDrafts.get(record.key)===record)syncFormDraft(record);
  });
  async function initialize() {
    for(const dialog of document.querySelectorAll("dialog"))dialog.addEventListener("keydown",cycleDialogFocus);
    const sections=$("section-toggle");
    for(const toggle of [sections,$("revision-toggle")]){
      toggle.addEventListener("click",()=>toggle.setAttribute("aria-expanded",String(toggle.getAttribute("aria-expanded")!=="true")));
    }
    sections.closest(".sidebar").addEventListener("keydown",event=>{
      if(event.key==="Escape"&&sections.getAttribute("aria-expanded")==="true"){
        event.preventDefault();sections.setAttribute("aria-expanded","false");sections.focus();
      }
    });
    document.querySelectorAll("[data-icon]").forEach(n=>n.append(icon(n.dataset.icon)));
    document.querySelectorAll("[data-view]").forEach(b=>b.addEventListener("click",()=>b.dataset.view==="quick"?openQuick(true):setView(b.dataset.view)));
    document.querySelector(".brand").addEventListener("click",e=>{e.preventDefault();openQuick(true);});
    $("new-task-button").addEventListener("click",openCreate);$("refresh-button").addEventListener("click",()=>refresh().catch(()=>{}));$("select-project-button").addEventListener("click",openProjectSelection);
    $("advanced-controls-button").addEventListener("click",()=>openAdvanced());
    $("quick-controls-button").addEventListener("click",()=>openQuick(true));
    const cancelSwitch=event=>{
      event?.preventDefault();if(state.busy)return;
      if(projects.pendingSwitch?.path)resetProjectFolder();
      projects.pendingSwitch=null;$("project-switch-dialog").close();renderProjectNavigation({resetSelection:true});
      restoreFocus(switchReturnFocus,$(switchReturnFocus?.id)||$("quick-project-select")||$("content"));
    };
    $("project-switch-cancel").addEventListener("click",cancelSwitch);
    $("project-switch-dialog").addEventListener("cancel",cancelSwitch);
    $("project-switch-confirm").addEventListener("click",()=>{
      if(state.busy)return;
      const pending=projects.pendingSwitch;projects.pendingSwitch=null;$("project-switch-dialog").close();
      if(!pending||pending.epoch!==state.bindingEpoch||pending.sessionId!==state.controlSessionId||state.disposed)return;
      clearDrafts();
      if(pending.mode==="scope")openProjectSelection({discardDrafts:true});
      else if(pending.mode==="chat")reviewContextDraft({discardDrafts:true});
      else openQuickProject(pending.path,pending.project,{discardDrafts:true});
    });
    $("dialog-close").addEventListener("click",()=>closeDialog({discardDrafts:true}));$("workspace-dialog").addEventListener("cancel",event=>{event.preventDefault();closeDialog({discardDrafts:true});});$("preview-close").addEventListener("click",closePreview);$("preview-back").addEventListener("click",closePreview);$("preview-dialog").addEventListener("cancel",closePreview);$("apply-button").addEventListener("click",applyPreview);
    if(window.parent===window){
      if(pairedToken&&["127.0.0.1","localhost","[::1]"].includes(window.location.hostname)&&window.location.protocol==="http:"){
        state.transport="paired";state.bridgeReady=true;
        try{await refresh(false);$("bridge-status").replaceChildren(node("span","column-dot"),node("span","","Paired local control"));$("bridge-status").dataset.connected="true";notify("Paired with the selected .SYSTEMX plugin session. The session token remains only in memory.");}
        catch(error){state.bridgeReady=false;notify(errorMessage(error),"error");}
      }else notify("Open this interface through the installed .SYSTEMX Codex plugin, or use the paired control URL returned by its tools. A standalone file has no selected project connection.","info");
      return;
    }
    try {
      const result=await rpc("ui/initialize",{appInfo:{name:"systemx-control",version:"0.1.0-rc.1"},appCapabilities:{availableDisplayModes:["inline","fullscreen"]},protocolVersion:"2026-01-26"});
      state.hostCapabilities=result?.hostCapabilities||{};applyHostContext(result?.hostContext);
      state.transport="native";post({jsonrpc:"2.0",method:"ui/notifications/initialized",params:{}});
      const isolated=unpack(await rpc("tools/call",{name:"systemx_open_dashboard",arguments:{isolated:true,pairedGui:false,allowWrites:false}}));
      if(typeof isolated?.controlSessionId!=="string"||!/^[A-Za-z0-9_-]{20,128}$/.test(isolated.controlSessionId))throw new Error("The plugin did not establish an isolated native control session.");
      state.controlSessionId=isolated.controlSessionId;state.bridgeReady=true;
      $("bridge-status").replaceChildren(node("span","column-dot"),node("span","","Native plugin panel"));$("bridge-status").dataset.connected="true";
      if(!acceptSnapshot(isolated))throw new Error("The plugin returned no native setup workspace.");
      state.bindingVerified=true;openDashboardRoute(state.hostContext["openai/deepLink"]);render();startNativeSizing();loadProjects();
      $("announce").textContent="Connected. This panel starts read-only.";
    }catch(error){state.bridgeReady=false;state.bindingVerified=false;state.controlSessionId=null;state.snapshot=null;state.setup=null;renderHeader();notify(errorMessage(error),"error");$("bridge-status").replaceChildren(node("span","column-dot"),node("span","","Host connection unavailable"));}
  }
  window.SystemXControlUI=Object.freeze({
    registerPanel({id,title,icon:iconName="settings",render:renderPanel}){
      if(!/^[a-z][a-z0-9-]{0,31}$/.test(id)||TITLES[id]||typeof renderPanel!=="function")throw new Error("Invalid control panel registration.");
      TITLES[id]=title;extraPanels.set(id,{render:renderPanel});const b=button("",()=>setView(id),"nav-button");
      b.dataset.view=id;b.setAttribute("aria-current","false");const i=node("span","nav-icon");i.append(icon(iconName));b.replaceChildren(i,node("span","nav-label",title));$("navigation").append(b);
      if(state.transport==="paired"&&state.setup&&!state.snapshot&&state.presentation!=="quick"&&id==="new-project")setView(id);
    },
    node,icon,button,panel,field,table,list,badge,notify,safeLink,definition,formShell,trackFormDraft,setRetainedDraft,
    showDialog:openDialog,closeDialog,getSnapshot:()=>state.snapshot,
    getConnection:()=>({ready:state.bridgeReady&&(state.transport!=="native"||state.bindingVerified),transport:state.transport,writable:state.bindingVerified&&(state.snapshot?.scope?.writable===true||state.setup?.writable===true)||state.transport==="paired"&&(state.snapshot?.scope?.writable===true||state.setup?.writable===true)}),
    callTool,refresh,showReviewedChange,setView,selectNativeScope,openProjectSelection,openProjectPicker,openQuick,openAdvanced
  });
  initialize();
})();
