"use strict";

/* Optional control panels. Transport, revision review and apply belong to app.js. */
(() => {
  const ui = window.SystemXControlUI;
  if (!ui) throw new Error("Load the .SYSTEMX control interface before its panels.");
  const { node, icon, button, panel, field, table, notify } = ui;
  const PREVIEW = "systemx_settings_preview", APPLY = "systemx_settings_apply";
  let settingsCache = null, settingsRequest = null, active = null;
  let wizardStep = 0, createdProject = null, selectedDocument = "";
  const wizard = { target: "", name: "", purpose: "", outcome: "", audience: "", constraints: "" };
  const documentDrafts = new Map();
  const commandDraftTargets = new Set(["agentId","botId","name","document","path","envFile","id","key","binding","request","requestId","questionId","reportId","taskId","task","jobId","runId","sessionId","sessionDate","eventId","project","profile","provider"]);
  let commandSelection = null, lastReceipt = null;

  const array = value => Array.isArray(value) ? value : [];
  const message = error => typeof error?.message === "string" ? error.message : "The plugin could not complete this request.";
  const connected = () => ui.getConnection?.().ready === true;
  const scopeKey = snapshot => snapshot?.scope?.recordsPath || snapshot?.scope?.projectRoot || "unbound";
  const cacheKey = snapshot => scopeKey(snapshot) + "|" + text(snapshot?.revision, "unversioned");
  const lines = value => String(value || "").split(/\r?\n/).map(x => x.trim()).filter(Boolean);
  const supported = (settings, operation) => array(settings.operations).includes(operation);
  const absolute = path => path.startsWith("/") || /^[a-z]:[\\/]/i.test(path) || /^\\\\[^\\]+\\[^\\]+/.test(path);
  const text = (value, fallback = "—") => value === undefined || value === null || value === "" ? fallback : String(value);

  function empty(title, description, iconName = "connect") {
    const box = node("div", "empty-state"), mark = node("div", "empty-icon");
    mark.append(icon(iconName)); box.append(mark, node("h2", "", title), node("p", "", description));
    return box;
  }
  function connectionNotice(container) {
    container.append(empty("Connect the .SYSTEMX plugin", "Open Control Center through the installed Codex plugin, or its paired local control URL. Project controls become available after that session connects."));
  }
  function activate(id, container, render) {
    const mount = node("div", "stack"); container.append(mount);
    active = { id, container, mount, render }; return mount;
  }
  function stillCurrent(mount, container) { return mount.parentNode === container; }
  function rerender() {
    if (!active || !stillCurrent(active.mount, active.container)) return;
    ui.setView(active.id);
  }
  function invalidateSettings() { settingsCache = null; settingsRequest = null; }
  async function readSettings(snapshot, force = false) {
    const key = cacheKey(snapshot);
    if (!force && settingsCache?.key === key) return settingsCache.data;
    if (!force && settingsRequest?.key === key) return settingsRequest.promise;
    const request = { key, promise: ui.callTool("systemx_settings_read", {}) };
    settingsRequest = request;
    try {
      const data = await request.promise;
      if (!data || !Array.isArray(data.operations) || !Array.isArray(data.documents)) throw new Error("The plugin returned an unsupported settings catalog.");
      if (settingsRequest === request) settingsCache = { key, data };
      return data;
    } finally { if (settingsRequest === request) settingsRequest = null; }
  }
  async function review(operation, payload, title, submit) {
    if (submit) submit.disabled = true;
    try { return await ui.showReviewedChange({ toolPreview: PREVIEW, toolApply: APPLY, args: { operation, payload }, title, sourceForm: submit?.form }); }
    catch { return null; } // The shared review helper reports provider errors accessibly.
    finally { if (submit?.isConnected) submit.disabled = false; }
  }
  function readOnly(settings) {
    return settings.writable === true ? node("p", "subtle", "Every change first shows a preview of the records it will change. Apply checks that the records still match that preview; if they changed, prepare a fresh preview.") : node("p", "read-only-note", ui.getConnection().transport === "native" ? "You can preview changes. Enable reviewed changes in Project access before applying them." : "This session is read-only. You can preview changes.");
  }
  function scopeSummary(snapshot) {
    // Native panels already expose the full path, records folder and mode
    // in the persistent selector. The standalone browser still needs them.
    if (ui.getConnection().transport === "native") return document.createDocumentFragment();
    const scope = snapshot?.scope, box = node("section", "control-target stack");
    box.setAttribute("aria-label", "Project receiving these controls");
    box.append(node("strong", "", scope ? "Selected project for this operation" : "No project selected"));
    if (scope) {
      box.append(node("code", "path-text", text(scope.projectRoot)), node("p", "subtle", "Records: " + text(scope.recordsPath)), node("span", "badge " + (scope.writable === true ? "badge-amber" : "badge-muted"), scope.writable === true ? "Reviewed writes enabled" : "Read-only"));
    } else box.append(node("p", "subtle", "Choose the folder that contains your project's .SYSTEMX records. Refreshing the project list does not open or select a project here."));
    return box;
  }
  function nextId(prefix, records) {
    const values = array(records).map(row => new RegExp("^" + prefix + "-([0-9]+)$").exec(row.id || "")).filter(Boolean).map(match => Number(match[1]));
    return prefix + "-" + String(Math.max(0, ...values) + 1).padStart(3, "0");
  }
  function syncSetupDraft() { ui.setRetainedDraft("setup",Object.values(wizard).some(value=>value!=="")); }
  function resetSetupDraft() { wizardStep=0;Object.keys(wizard).forEach(key=>{wizard[key]="";});syncSetupDraft(); }
  function bindDraft(input, key) { input.addEventListener("input", () => { wizard[key] = input.value;syncSetupDraft(); }); }
  function openSetupForFolder(path) {
    if (!connected() || ui.getConnection().transport !== "native" || typeof path !== "string" || !absolute(path)) return;
    const keepDraft = wizard.target !== path && Object.entries(wizard).some(([key, value]) => key !== "target" && value !== "");
    if (!keepDraft) {
      if (wizard.target !== path) wizardStep = 0;
      createdProject = null;
      wizard.target = path;
      syncSetupDraft();
    }
    ui.openAdvanced("new-project", false);
    if (keepDraft) notify("Your setup draft is still open. Finish it or clear its fields before starting setup for another folder.", "warning");
  }

  function renderNewProject(container, snapshot) {
    const mount = activate("new-project", container, renderNewProject);
    if (!connected()) { connectionNotice(mount); return; }
    if (createdProject) {
      const success = node("div", "stack"), steps = node("ol", "detail-list");
      success.append(node("p", createdProject.partial ? "read-only-note" : "review-summary", createdProject.partial ? "The .SYSTEMX foundation was created, but setup needs review before the project is ready. Inspect the warnings and finish the pending intake." : "The reviewed .SYSTEMX setup was applied. Control Center is now connected to this project."), node("code", "path-text", createdProject.target));
      createdProject.warnings.forEach(warning => success.append(node("p", "read-only-note", warning)));
      ["Review Overview to confirm the selected project and first outcome.", "Open Advanced settings to configure the optional roles and references you need.", "Use Tasks & evidence to assign the first bounded task and observable acceptance criteria."].forEach(step => steps.append(node("li", "", step)));
      success.append(steps, button("View project overview", () => ui.openQuick(), "button button-primary", "overview"), button("Set up another project", () => { createdProject = null;resetSetupDraft();rerender(); }, "button button-quiet", "plus"));
      mount.append(panel(createdProject.partial ? "Project setup needs review" : "Project setup complete", createdProject.partial ? "Review the applied foundation and remaining setup before continuing." : "Continue with the newly selected project's records and settings.", [success]));
      return;
    }
    const needsAccess = ui.getConnection().transport === "native" && ui.getConnection().writable !== true;
    if (needsAccess) {
      const enableForm = node("form", "stack"), choice = node("label", "check-option native-write-choice"), enable = node("input");
      enable.type = "checkbox"; enable.name = "enableSetupWrites"; enable.checked = false; enable.required = true;
      choice.append(enable, node("span", "", "I will check the destination folder and proposed files before applying setup."));
      const confirm = node("button", "button button-primary", "Enable reviewed setup"); confirm.type = "submit";
      const guidance = snapshot ? "Enabling setup disconnects this panel from the current project and keeps your setup draft." : "You can fill in the form while this panel is read-only.";
      enableForm.append(node("p", "read-only-note", guidance + " Only Apply in the final preview writes files."), choice, confirm);
      enableForm.addEventListener("submit", async event => {
        event.preventDefault(); if (!enableForm.reportValidity() || !enable.checked) return; confirm.disabled = true;
        try { await ui.selectNativeScope({ allowWrites: true }, { keepSetupDraft: true }); ui.setView("new-project"); }
        catch (error) { notify(message(error), "error"); if (confirm.isConnected) confirm.disabled = false; }
      });
      mount.append(panel("Setup access", "Add .SYSTEMX to an empty folder or an existing codebase.", [enableForm]));
    }
    const form = node("form", "stack"), grid = node("div", "form-grid");
    const fields = wizardStep === 0 ? [
      field("Existing project folder", "target", { required: true, value: wizard.target, wide: true, maxLength: 4096, help: "Paste the absolute folder path on this computer. The plugin checks the folder and existing setup before writing." }),
      field("Project name", "name", { required: true, value: wizard.name, wide: true, maxLength: 160, help: "Use the actual name you want recorded in this project's setup." })
    ] : [
      field("Purpose", "purpose", { required: true, type: "textarea", value: wizard.purpose, wide: true, rows: 3, help: "What is this project for?", maxLength: 2000 }),
      field("First outcome", "outcome", { required: true, type: "textarea", value: wizard.outcome, wide: true, rows: 3, help: "What observable result should the first phase achieve?", maxLength: 2000 }),
      field("Audience (optional)", "audience", { value: wizard.audience, maxLength: 2000 }),
      field("Constraints (optional)", "constraints", { type: "textarea", value: wizard.constraints, rows: 2, maxLength: 2000, help: "Relevant limits or requirements. Do not enter secrets." })
    ];
    fields.forEach(({ wrap, input }) => { bindDraft(input, input.name); grid.append(wrap); });
    const actions = node("div", "form-actions"), submit = node("button", "button button-primary", wizardStep === 0 ? "Continue to purpose" : "Review project setup"); submit.type = "submit";
    if (wizardStep === 0) {
      const destination = node("p", "path-text field-wide");
      const showDestination = () => {
        destination.hidden = !fields[0].input.value;
        destination.textContent = "Setup folder · " + fields[0].input.value;
      };
      fields[0].input.addEventListener("input", showDestination);
      showDestination(); fields[0].wrap.after(destination);
    }
    const goToStep = step => {
      wizardStep = step;
      rerender();
      container.querySelector(step === 0 ? "input[name=target]" : "textarea[name=purpose]")?.focus();
    };
    if (wizardStep === 1) actions.append(button("Back to folder", () => goToStep(0), "button button-quiet"));
    if (wizardStep === 1 && needsAccess) {
      submit.disabled = true;
      actions.append(node("p", "read-only-note", "Enable reviewed setup above to continue. Your entries will be kept."));
    }
    actions.append(submit); form.append(grid, actions);
    if (wizardStep === 1) form.prepend(node("p", "path-text", wizard.name + " · " + wizard.target));
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (!form.reportValidity() || (wizardStep === 1 && needsAccess)) return;
      fields.forEach(({ input }) => { wizard[input.name] = input.value; });
      syncSetupDraft();
      if (wizardStep === 0) {
        if (!absolute(wizard.target)) { fields[0].input.setCustomValidity("Enter an absolute project folder path."); fields[0].input.reportValidity(); fields[0].input.addEventListener("input", () => fields[0].input.setCustomValidity(""), { once: true }); return; }
        goToStep(1); return;
      }
      const payload = Object.fromEntries(Object.entries(wizard).map(([key, value]) => [key, key === "target" ? value : value.trim()]));
      await review("project.create", payload, "Review new project setup", submit);
    });
    mount.append(panel(wizardStep === 0 ? "Step 1 of 2 · Project folder" : "Step 2 of 2 · Purpose and outcome", "Setup adds .SYSTEMX to the folder in Step 1. Keep passwords, keys and tokens out of these fields.", [form]));
    if (snapshot) mount.append(node("p", "subtle", "You are currently viewing " + text(snapshot.scope?.projectRoot) + ". Setup adds the .SYSTEMX foundation to the folder entered in Step 1, then opens that project in this panel. Check the destination and proposed changes in the preview before applying."));
  }

  async function renderSettings(container, snapshot) {
    const mount = activate("settings", container, renderSettings);
    if (!connected()) { connectionNotice(mount); return; }
    if (!snapshot) { mount.append(empty("Configure project connections and access", ui.getConnection().transport === "native" ? "Expand Select project above to view settings for a folder or a registered subproject." : "Use Start New Project to prepare a folder, or ask the plugin to open an existing project's exact path.", "folder")); return; }
    mount.append(node("p", "muted", "Reading the selected project's settings catalog…"));
    try {
      const data = await readSettings(snapshot);
      if (!stillCurrent(mount, container)) return;
      mount.replaceChildren(); mount.append(scopeSummary(snapshot), readOnly(data));
      const refresh = button("Read settings again", async () => { invalidateSettings(); rerender(); }, "button button-quiet button-small", "refresh");
      const runtime = node("div", "stack"); runtime.append(node("p", "muted", data.runtime?.prepared ? "The pinned .SYSTEMX tooling is prepared for this plugin session." : "The plugin will validate its pinned .SYSTEMX tooling before a reviewed setup operation."));
      mount.append(panel("Project controls", "Configure only the optional capabilities this project needs.", [runtime], refresh));
      const lifecycleActions = node("div", "quick-actions");
      lifecycleActions.append(button("Provider accounts", () => ui.setView("provider-accounts"), "button button-quiet", "connect"), button("CLI command center", () => ui.setView("commands"), "button button-quiet", "list"), button("Update project tooling", () => ui.setView("lifecycle"), "button button-quiet", "refresh"));
      mount.append(lifecycleActions);
      const setupCards = node("div", "catalog-grid");
      const cards = [
        ["roles.init", "Agent X / Y / Z", "Initialize the optional event, delegated CLI and review role records.", "list", ["agent.x", "agent.y", "agent.z"]],
        ["alpha.init", "Agent Alpha", "Initialize the ten fixed AUTOBOT references for selected, on-demand context.", "context", ["agent.a"]],
        ["beta.setup", "Agent Beta", "Initialize the named BOT / DOT workspace registry.", "agents", ["agent.b"]]
      ];
      cards.forEach(([operation, title, description, iconName, actors]) => {
        if (!supported(data, operation)) return;
        const card = node("article", "catalog-card stack"), present = actors.every(id => array(snapshot.agents).some(a => (a.id || a.agentId) === id));
        const status = node("span", "badge " + (present ? "badge-teal" : "badge-muted"), present ? "Role records present" : "Optional setup");
        const action = button("Review setup", () => review(operation, {}, "Review " + title + " setup", action), "button button-quiet button-small", "shield");
        action.setAttribute("aria-label", "Review setup for " + title);
        card.append(icon(iconName), status, node("h3", "", title), node("p", "", description), action); setupCards.append(card);
      });
      if (setupCards.childElementCount) mount.append(setupCards);
      if (supported(data, "bot.add")) mount.append(botForm(data));
      mount.append(agendaCatalog(data), accessCatalog(data, snapshot));
      const refs = array(data.catalogs?.autobots?.bots);
      if (refs.length) mount.append(panel("AUTOBOT reference locations", "Reference files are project context. A record does not start a provider session.", [table(["Reference", "Canonical path", "Functions"], refs.map(row => [row.name || row.id, row.file, array(row.functions).join(" · ")]))]));
      mount.append(node("p", "subtle", "Role records, Agenda choices and Access Matrix decisions record reviewed project intent. The host, operating system and provider enforce their actual permissions."));
    } catch (error) {
      if (stillCurrent(mount, container)) { mount.replaceChildren(empty("Settings unavailable", message(error), "warning")); mount.append(button("Try reading settings again", () => { invalidateSettings(); rerender(); }, "button button-quiet", "refresh")); }
    }
  }
  function botForm(data) {
    const form = node("form", "stack"), grid = node("div", "form-grid"), fields = [
      field("Workspace name", "name", { required: true, maxLength: 32, help: "BOT_NAME must use 1–32 uppercase letters, digits or underscores, starting with a letter. Lowercase names are rejected. The preview shows the AGENTB/.SYSTEMXB-BOT_NAME folder." }),
      field("Workspace type", "kind", { options: [{ value: "bot", label: "BOT" }, { value: "dot", label: "DOT" }], value: "bot" })
    ];
    fields[0].input.pattern = "[A-Z][A-Z0-9_]{0,31}";
    fields.forEach(x => grid.append(x.wrap));
    const submit = node("button", "button button-primary", "Review workspace creation"); submit.type = "submit";
    form.append(grid, node("p", "subtle", "A named workspace stays offline until a separately authorized session is started in its host app or CLI. Agent Beta setup is required first."), submit);
    ui.trackFormDraft(form,"bot.add");
    form.addEventListener("submit", async event => { event.preventDefault(); if (!form.reportValidity()) return; const payload = Object.fromEntries(fields.map(({ input }) => [input.name, input.value.trim()])); await review("bot.add", payload, "Review BOT / DOT workspace", submit); });
    return panel("Add a BOT / DOT workspace", "Create one isolated identity and scope under AGENTB/.", [form]);
  }
  function agendaCatalog(data) {
    const definitions = array(data.catalogs?.agenda?.settings), selected = array(data.agendaOptions), body = node("div", "stack");
    body.append(node("p", "subtle", "Stock defaults remain unset. Including a reference requires an existing reviewed-intent Access Matrix decision and a matching checksum of its rules file."));
    if (!definitions.length) body.append(node("p", "muted", "No Agenda settings catalog is available in this scope."));
    definitions.forEach(setting => {
      const option = selected.find(row => row.botId === setting.botId), row = node("article", "catalog-card"), name = node("h3", "", text(setting.botId));
      row.append(name, node("span", "badge " + (option ? "badge-violet" : "badge-muted"), option ? text(option.value || option.state) : text(setting.defaultValue, "unset")), node("p", "", setting.reviewQuestion || setting.effect || "Reviewed context selection"), node("code", "path-text", setting.providerRulesPath));
      if (supported(data, "agenda.option")) {
        const label = option ? "Review this choice" : "Set a reviewed choice";
        const choice = button(label, () => openAgenda(data, setting, option), "button button-quiet button-small", "settings");
        choice.setAttribute("aria-label", label + " for " + name.textContent);
        row.append(choice);
      }
      body.append(row);
    });
    return panel("Agenda settings catalog", definitions.length + " fixed reference choices · explicit context selection", [body]);
  }
  function accessCatalog(data, snapshot) {
    const access = data.catalogs?.access || {}, roles = array(access.roleDefaults).length ? access.roleDefaults : array(snapshot.roleDefaults), decisions = array(access.decisions), children = [];
    children.push(node("p", "subtle", "Every template role starts with no grant. Reviewed intent must still be checked against the real OS, repository and provider boundary."));
    if (roles.length) children.push(table(["Actor", "Kind", "Template grant", "Purpose / instance rule"], roles.map(row => [row.actor, row.kind, text(row.templateGrant, "none"), [row.purpose, row.instanceRule].filter(Boolean).join(" · ")])));
    if (decisions.length) children.push(table(["Decision", "Actor", "Resource / action", "Outcome", "Owner"], decisions.map(row => [row.id, row.actor, text(row.resource) + " · " + text(row.action), row.decision, row.owner])));
    else children.push(node("p", "muted", "No project access decisions are recorded."));
    const action = supported(data, "access.decision") ? button("Record reviewed intent", () => openAccess(data), "button button-quiet button-small", "shield") : null;
    return panel("Access Matrix", roles.length + " role definitions · decisions record review rather than external permissions", children, action);
  }
  function openAgenda(data, setting, current) {
    const { f, grid, submit } = ui.formShell("Review " + setting.botId + " context", "Choose a bounded reference selection. Unset is the stock state; applying include or exclude records an explicit choice.");
    const decisions = array(data.catalogs?.access?.decisions).filter(row => row.decision === "reviewed-intent");
    const fields = [
      field("Agenda record ID", "id", { required: true, value: current?.id || nextId("AGA", data.agendaOptions), maxLength: 64, help: "A unique AGA- ID, or this option's existing ID." }),
      field("Context selection", "state", { required: true, options: [{ value: "", label: "Choose include or exclude" }, { value: "include", label: "Include this reference" }, { value: "exclude", label: "Exclude this reference" }], value: current?.value || current?.state || "" }),
      field("Reviewed access decision", "accessDecisionId", { options: [{ value: "", label: "No decision selected" }, ...decisions.map(row => ({ value: row.id, label: row.id + " · " + row.actor + " · " + row.resource }))], value: current?.accessDecisionId || "", wide: true, help: "Required for include. Record reviewed intent in the Access Matrix first if no suitable row exists." }),
      field("Review reason", "reason", { required: true, type: "textarea", value: current?.reason || "", wide: true, maxLength: 2000 }),
      field("Evidence references", "evidence", { required: true, type: "textarea", value: array(current?.evidence).join("\n"), wide: true, help: "One evidence reference per line. Keep secrets and secret values out of records.", maxLength: 8000 })
    ];
    fields.forEach(x => grid.append(x.wrap));
    grid.prepend(node("p", "path-text field-wide", "Canonical reference: " + setting.providerRulesPath));
    ui.trackFormDraft(f,"agenda.option:"+setting.botId);
    const state = fields.find(x => x.input.name === "state").input, decision = fields.find(x => x.input.name === "accessDecisionId").input;
    const updateRequired = () => { decision.required = state.value === "include"; }; state.addEventListener("change", updateRequired); updateRequired();
    f.addEventListener("submit", async event => {
      event.preventDefault(); if (!f.reportValidity()) return;
      const values = Object.fromEntries(fields.map(({ input }) => [input.name, input.value.trim()]));
      await review("agenda.option", { ...values, botId: setting.botId, rules: setting.providerRulesPath, evidence: lines(values.evidence), reviewedAt: new Date().toISOString() }, "Review Agenda context choice", submit);
    });
  }
  function openAccess(data) {
    const { f, grid, submit } = ui.formShell("Record an Access Matrix decision", "Record the review evidence and intended access boundary. This does not authenticate a worker or grant operating-system, repository or provider permissions.");
    const ruleOptions = array(data.catalogs?.decisionRules?.rules).filter(row => row.recorded === true).map(row => ({ value: row.state, label: row.state + " · " + row.meaning }));
    if (!ruleOptions.length) { notify("This scope has no supported decision-rules catalog.", "warning"); ui.closeDialog(); return; }
    const fields = [
      field("Decision ID", "id", { required: true, value: nextId("ACC", data.catalogs?.access?.decisions), maxLength: 64 }),
      field("Actor / instance ID", "actor", { required: true, maxLength: 128, help: "Use a stock actor, registered agent.N, native-subagent:HOST:ID or existing agentb:BOT_NAME. Optional agent roles must be registered first." }),
      field("Resource", "resource", { required: true, maxLength: 1000, wide: true, help: "The exact resource or contained path being reviewed." }),
      field("Action", "action", { required: true, maxLength: 200 }),
      field("Environment", "environment", { required: true, maxLength: 200 }),
      field("Decision", "decision", { required: true, options: [{ value: "", label: "Choose a reviewed outcome" }, ...ruleOptions], value: "", wide: true }),
      field("Review owner", "owner", { required: true, maxLength: 200, help: "Attribute the review to its real owner." }),
      field("Policy reference", "policyRef", { maxLength: 1000, help: "Required for reviewed-intent; reference the actual applicable policy." }),
      field("Recheck condition (optional)", "recheck", { maxLength: 1000, wide: true, help: "Record when or why the decision should be reviewed again." }),
      field("Evidence references", "evidence", { required: true, type: "textarea", maxLength: 8000, wide: true, help: "One original evidence reference per line. Do not enter credentials." })
    ];
    fields.forEach(x => grid.append(x.wrap));
    ui.trackFormDraft(f,"access.decision");
    const decision = fields.find(x => x.input.name === "decision").input, policy = fields.find(x => x.input.name === "policyRef").input;
    decision.addEventListener("change", () => { policy.required = decision.value === "reviewed-intent"; });
    f.addEventListener("submit", async event => {
      event.preventDefault(); if (!f.reportValidity()) return;
      const values = Object.fromEntries(fields.map(({ input }) => [input.name, input.value.trim()]));
      const payload = { ...values, evidence: lines(values.evidence), reviewedAt: new Date().toISOString() };
      if (!payload.policyRef) delete payload.policyRef;
      await review("access.decision", payload, "Review Access Matrix decision", submit);
    });
  }

  function commandText(value) {
    return Array.isArray(value) ? value.map(item => String(item)).join(" ") : text(value, "No manual command supplied");
  }
  function boundedResult(value) {
    const raw = typeof value === "string" ? value : JSON.stringify(value, null, 2);
    const maximum = 80000;
    return raw?.length > maximum ? raw.slice(0, maximum) + "\n\n[Display limited to 80,000 characters. Narrow the request to inspect more.]" : raw || "No output returned.";
  }
  const ACTION_LIMIT = 256;
  const FIELD_TYPES = ["text", "integer", "select", "textarea", "lines", "json", "boolean"];
  const safeKey = value => typeof value === "string" && /^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(value) && !["__proto__", "prototype", "constructor"].includes(value);
  const observation = value => value?.result && typeof value.result === "object" ? value.result : value;
  function actionList(data) {
    return array(data.commandCatalog?.actions).filter(row => row && typeof row.id === "string" && ["read", "preview"].includes(row.mode)).slice(0, ACTION_LIMIT);
  }
  function openAction(id, values = {}, context = {}) {
    if (typeof id !== "string" || !/^[a-z][a-z0-9._-]{0,63}$/.test(id)) return;
    commandSelection = { scope: scopeKey(ui.getSnapshot()), id, values: { ...values }, context };
    ui.openAdvanced("commands", false);
  }
  const EASY_GROUPS = [
    ["coordination", "Agent 0 · project coordination", "Coordinate the roster, canonical work and recorded harness observations.", "overview", "agent.0"],
    ["events", "Agent X · events and due items", "Record events, track due items and close completed bookkeeping.", "clock", "agent.x"],
    ["workers", "Agent Y · local worker control", "Prepare a scoped handoff, review a local provider run, inspect it and stop an owned process.", "agents", "agent.y"],
    ["review", "Agent Z · evidence reviews", "Prepare a review, answer the fixed questions and inspect score reports.", "check", "agent.z"],
    ["autobots", "Agent Alpha · AUTOBOT references", "Select reference context and retain bounded request and response records.", "context", "agent.a"],
    ["bots", "Agent Beta · BOT and DOT workspaces", "Create and inspect named workspaces, tasks and reviewed access links.", "agents", "agent.b"],
    ["security", "Agent1 · security review", "Configure warning-only checks and complete evidence questionnaires without a terminal.", "shield", "agent.1"],
    ["agents", "Numeric agents and subagents", "Register responsibility records and preserve each worker's existing memory.", "agents", ""],
    ["agenda", "Agenda and Access Matrix", "Choose reviewed reference settings and inspect the local access workbook.", "settings", ""],
    ["projects", "Projects and setup", "Inspect registered children and create a separate blank child scope.", "folder", ""],
    ["identity", "Project and workspace identity", "Inspect the portable project ID, distinguish this checkout and review an explicit fork.", "folder", ""],
    ["event-log", "Human sessions and daily notes", "Record a reviewed clock-in, clock-out or daily note; inspect immutable session evidence.", "clock", ""],
    ["system", "Local configuration and data", "Inspect setup, selected session rules, local data and service capabilities.", "settings", ""],
    ["other", "Other local controls", "Additional supported local operations from this installed catalog.", "list", ""]
  ];
  function easyFamilies(family) {
    return ({ agenda: ["agenda", "access"], workers: ["workers", "providers"], projects: ["projects", "project"], system: ["session", "service", "data", "onboarding", "updates", "tasks"] })[family] || [family];
  }
  // Keep this index local. Only public tool names, never account labels or paths,
  // contribute to results. Filtering has no backend or provider side effects.
  let easyQuery = "";
  function easyText(value) {
    return value.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim().replace(/\b(set|back) up\b/g, "$1up").replace(/\bmark down\b/g, "markdown");
  }
  function easyDestinations() {
    const providers = ACCOUNT_PRESETS.map(({id, label}) => id + " " + label).join(" ");
    const items = [
      ["provider-accounts", "Provider accounts", "manage provider account labels CLI tools bots dots " + providers, "agents"],
      ["new-project", "Start New Project", "setup add .SYSTEMX initialize adopt new existing folder onboarding", "plus"],
      ["agenda", "Agenda & access", "permissions access matrix rules decisions roles", "settings"],
      ["lifecycle", "Update & repair", "updates upgrade backup backups restore rollback", "refresh"],
      ["documents", "Documents", "edit Markdown MD files", "file"],
      ["worker-jobs", "Worker jobs", "run stop worker processes", "list"],
      ["agents", "Agents & bots", "manage agents subagents bots dots roster", "agents"],
      ["settings", "Advanced settings", "connections configuration", "settings"],
      ["tasks", "Tasks & evidence", "task board", "tasks"],
      ["context", "Context & handoff", "session handover", "context"],
      ["overview", "Overview", "project focus dashboard", "focus"],
      ["commands", "CLI command center", "command catalog local controls", "list"]
    ];
    if (ui.getConnection().transport === "native") {
      items.unshift(["picker", "Select project", "open switch browse folders recent saved", "folder"]);
      items.push(["access", "Project access", "permissions read only enable reviewed changes named subproject child", "settings"]);
    }
    return items.map(([id, label, aliases, image]) => ({
      id, label, keywords: easyText(label + " " + aliases), image,
      open: id === "picker" ? ui.openProjectPicker : id === "access" ? () => ui.openProjectSelection() : () => ui.setView(id)
    }));
  }
  async function renderEasy(container, snapshot) {
    const mount = activate("easy", container, renderEasy), initialScope = scopeKey(snapshot);
    if (!connected()) { connectionNotice(mount); return; }
    mount.append(scopeSummary(snapshot));
    const start = node("div", "easy-shortcuts"), destinations = easyDestinations();
    const filters = field("Find an agent or activity", "easy-search", { type: "search", value: easyQuery, help: "Try a provider name, permissions, backup or Markdown. Searching stays local and starts no jobs.", wide: true });
    const status = node("p", "subtle"); status.setAttribute("role", "status");
    const landing = panel("Easy menu", "Choose a section or find a local control. Changes require a separate preview and approval.", [filters.wrap, start, status]);
    const defaults = snapshot?.scope ? ["picker","new-project","agents","provider-accounts","documents","lifecycle","tasks"] : ["picker","new-project"];
    let renderGroups = () => 0;
    const renderSearch = () => {
      easyQuery = filters.input.value;
      const query = easyText(easyQuery);
      const terms = query.split(" ");
      const matches = value => terms.every(term => value.includes(term));
      const hits = query ? destinations.filter(item => matches(item.keywords)) : defaults.map(id => destinations.find(item => item.id === id)).filter(Boolean);
      start.replaceChildren();
      for (const item of hits) {
        const entry = button(item.label, item.open, item.id === "new-project" && !query ? "button button-primary" : "button button-quiet", item.image);
        entry.dataset.destination = item.id;
        start.append(entry);
      }
      const count = hits.length + renderGroups(query, matches);
      status.hidden = !query;
      status.textContent = !query ? "" : count ? count + (count === 1 ? " matching section or group." : " matching sections or groups.")
        : terms.includes("slack") ? "Slack BOT Chat is planned. No Slack connection is available here."
        : "No matching agent or activity. Try a different name or clear the search.";
    };
    filters.input.addEventListener("input", renderSearch);
    renderSearch();
    mount.append(landing);
    if (lastReceipt?.scope === initialScope) mount.append(receiptPanel(lastReceipt.result));
    if (!snapshot?.scope) { mount.append(empty("Choose a project to manage its agents", "Choose a project folder or a named subproject registered in that folder. Agent controls then use only that selection's records.", "folder")); return; }
    const loading = node("p", "muted", "Reading available local controls…");
    mount.append(loading);
    try {
      const data = await readSettings(snapshot);
      if (!stillCurrent(mount, container) || scopeKey(ui.getSnapshot()) !== initialScope) return;
      loading.replaceWith(readOnly(data));
      const actions = actionList(data);
      const cards = node("div", "easy-agent-grid"), registered = new Set(array(snapshot.agents).map(row => row.id || row.agentId));
      const setup = { events: ["roles.init", "Review X / Y / Z setup"], workers: ["roles.init", "Review X / Y / Z setup"], review: ["roles.init", "Review X / Y / Z setup"], autobots: ["alpha.init", "Review Alpha / Agenda setup"], bots: ["beta.setup", "Review Beta setup"] };
      const known = new Set(EASY_GROUPS.filter(row => row[0] !== "other").flatMap(row => easyFamilies(row[0])));
      renderGroups = (query, matches) => {
        cards.replaceChildren(); let count = 0;
        EASY_GROUPS.forEach(([family, title, description, iconName, actor]) => {
          const families = easyFamilies(family);
          const group = actions.filter(action => family === "other" ? !known.has(action.family) : families.includes(action.family));
          if (family === "other" && !group.length) return;
          const matchesTitle = matches(easyText(title + " " + description + " " + actor));
          const shown = query && !matchesTitle ? group.filter(action => matches(easyText(text(action.label) + " " + action.id))) : group;
          if (query && !matchesTitle && !shown.length) return;
          const card = node("section", "easy-agent-card stack"), head = node("div", "easy-agent-heading");
          head.append(icon(iconName), node("h2", "", title)); card.append(head, node("p", "subtle", description));
          if (actor) card.append(node("span", "badge " + (registered.has(actor) ? "badge-teal" : "badge-muted"), registered.has(actor) ? "Role record present" : "Optional role not registered"));
          const buttons = node("div", "easy-action-list");
          if (setup[family] && supported(data, setup[family][0])) {
            const [operation, label] = setup[family], action = button(label, () => review(operation, {}, label, action), "button button-quiet button-small", "plus"); buttons.append(action);
          }
          if (family === "coordination") buttons.append(button("Project focus & overview", () => ui.setView("overview"), "button button-quiet button-small", "focus"), button("Open task board", () => ui.setView("tasks"), "button button-quiet button-small", "tasks"));
          if (family === "bots" && supported(data, "bot.add")) buttons.append(button("Create a local BOT / DOT", () => ui.setView("settings"), "button button-quiet button-small", "plus"));
          if (family === "workers") buttons.append(button("Worker jobs and stop controls", () => ui.setView("worker-jobs"), "button button-quiet button-small", "list"));
          if (family === "workers" || family === "bots") buttons.append(button("Manage provider accounts", () => ui.setView("provider-accounts"), "button button-quiet button-small", "agents"));
          if (family === "agenda") buttons.append(button("Edit Agenda / access decisions", () => ui.setView("settings"), "button button-quiet button-small", "settings"));
          shown.forEach(action => {
            const entry = button(text(action.label, action.id), () => openAction(action.id), "button button-quiet button-small", action.mode === "preview" ? "arrow" : "list");
            entry.dataset.action = action.id; entry.title = action.notice || action.id;
            entry.append(node("span", "badge badge-muted", action.mode === "preview" ? "Preview" : "Inspect"));
            buttons.append(entry);
          });
          if (!buttons.childElementCount) buttons.append(node("p", "muted", "No action is exposed by this installed backend for this family."));
          for (const control of buttons.querySelectorAll("button:not([data-action])")) {
            control.setAttribute("aria-label", control.textContent.trim() + " for " + title);
          }
          card.append(buttons); cards.append(card); count += 1;
        });
        return count;
      };
      renderSearch();
      mount.append(cards, button("View every local control", () => ui.setView("commands"), "button button-quiet", "list"));
      const numeric = array(snapshot.agents).filter(row => /^agent\.[1-9][0-9]*$/.test(row.id || row.agentId || ""));
      if (numeric.length) mount.append(panel("Registered numeric agents and subagents", "These records describe responsibility. An owned process is shown separately in Worker jobs.", [table(["Agent", "Responsibility", "Memory"], numeric.map(row => [row.id || row.agentId, row.role || "", row.memory || ""]))]));
    } catch (error) {
      if (stillCurrent(mount, container) && scopeKey(ui.getSnapshot()) === initialScope) loading.replaceWith(empty("Local controls unavailable", message(error), "warning"), button("Read controls again", () => { invalidateSettings(); rerender(); }, "button button-quiet", "refresh"));
    }
  }
  function parseField(input, schema) {
    if (schema.type === "integer") return Number(input.value);
    if (schema.type === "lines") {
      const values = schema.preserveWhitespace === true ? input.value.split(/\r?\n/).filter(value => value !== "") : lines(input.value);
      if (Number.isInteger(schema.maxItems) && values.length > schema.maxItems) throw new Error("Too many list entries.");
      if (Number.isInteger(schema.itemMaxLength) && values.some(value => value.length > schema.itemMaxLength)) throw new Error("A list entry exceeds its limit.");
      return values;
    }
    if (schema.type === "boolean") return input.checked;
    if (schema.type === "json") return JSON.parse(input.value, (key, value) => {
      if (["__proto__", "prototype", "constructor"].includes(key) || typeof value === "number" && !Number.isFinite(value)) throw new Error("JSON contains an unsupported field or number.");
      return value;
    });
    return input.value;
  }
  function revealInvalidControl(input) {
    input.addEventListener("invalid", () => {
      for (let parent = input.parentElement; parent; parent = parent.parentElement) if (parent.tagName === "DETAILS") parent.open = true;
    });
  }
  function actionField(schema, initial) {
    const choices = schema.type === "select" ? array(schema.options).filter(value => typeof value === "string").map(value => ({ value, label: value })) : undefined;
    const options = choices ? [{ value: "", label: schema.required ? "Choose a value" : "Use tooling default" }, ...choices] : undefined;
    const multiline = ["textarea", "lines", "json"].includes(schema.type), help = [typeof schema.help === "string" ? schema.help : "", schema.type === "lines" ? "One value per line." : "", schema.type === "lines" && array(schema.options).length ? "Allowed values: " + schema.options.join(", ") + "." : "", schema.type === "json" ? "Structured data only. This field is never interpreted as a shell command." : ""].filter(Boolean).join(" ");
    const raw = initial === undefined ? schema.default ?? "" : initial;
    const value = schema.type === "lines" && Array.isArray(raw) ? raw.join("\n") : schema.type === "json" && raw !== "" ? JSON.stringify(raw, null, 2) : raw;
    const item = field(text(schema.label, schema.key), schema.key, { type: schema.type === "boolean" ? "checkbox" : schema.type === "integer" ? "number" : multiline ? "textarea" : "text", required: schema.required === true, options, value, maxLength: Number.isInteger(schema.maxLength) ? Math.min(schema.maxLength, 262144) : schema.type === "json" ? 131072 : multiline ? 8000 : 2000, help, wide: schema.type === "text" || multiline });
    if (schema.type === "boolean") { item.input.checked = raw === true; item.input.required = false; item.wrap.classList.add("boolean-field"); }
    if (schema.type === "integer") { item.input.step = "1"; if (Number.isFinite(schema.minimum ?? schema.min)) item.input.min = schema.minimum ?? schema.min; if (Number.isFinite(schema.maximum ?? schema.max)) item.input.max = schema.maximum ?? schema.max; }
    if (schema.type === "json") { item.input.classList.add("mono"); item.input.spellcheck = false; item.input.rows = 7; }
    if (schema.type === "text" && ["at", "due", "asOf", "since", "until", "observedAt", "reviewedAt", "dueAt"].includes(schema.key)) {
      const timestamp = node("div", "timestamp-field stack field-wide"); timestamp.append(item.wrap, button("Use current time", () => { item.input.value = new Date().toISOString(); item.input.dispatchEvent(new Event("input", { bubbles: true })); }, "button button-quiet button-small", "clock")); item.wrap = timestamp;
    }
    revealInvalidControl(item.input);
    item.input.addEventListener("input", () => item.input.setCustomValidity(""));
    return { ...item, schema };
  }
  function questionMap(policy) {
    const map = new Map();
    array(policy?.categories).forEach(category => array(category.questions).forEach(question => map.set(question.id, { ...question, category: category.name || category.title || category.id })));
    return map;
  }
  function answerEditor(item, action, fields, snapshot, isCurrent) {
    const box = node("section", "answer-editor stack field-wide"), controls = node("div", "form-actions"), editor = node("div", "answer-categories");
    const status = node("p", "field-help"); status.setAttribute("role", "status");
    const security = action.id.startsWith("security."), resultChoices = security ? ["unknown", "pass", "fail", "na"] : ["unknown", "pass", "partial", "fail", "not_applicable"];
    let rows = [], sourceQuestions = questionMap(commandSelection?.context?.policy), request = 0;
    const identityFields = fields.filter(entry => [security ? "profile" : "requestId"].includes(entry.schema.key));
    const identity = () => identityFields.map(entry => entry.input.value).join("\u0000");
    const sync = () => { item.input.value = JSON.stringify(rows, null, 2); item.input.dispatchEvent(new Event("input", { bubbles: true })); status.textContent = rows.length + " answers in this unsaved form · " + rows.filter(row => row.result !== "unknown").length + " judgments recorded · " + new TextEncoder().encode(JSON.stringify(rows)).length.toLocaleString() + " data bytes"; };
    const draw = answers => {
      rows = answers.map(row => ({ ...row, evidence: array(row.evidence).slice() })); editor.replaceChildren();
      const groups = new Map();
      rows.forEach(row => {
        const info = sourceQuestions.get(row.id), groupName = info?.category || String(row.id).split(".")[0] || "Answers";
        if (!groups.has(groupName)) { const details = node("details", "answer-category"), summary = node("summary", "", groupName); details.append(summary); groups.set(groupName, details); editor.append(details); }
        const card = node("section", "answer-question stack"), heading = node("h4", "", row.id + " · " + (info?.question || info?.text || "Evidence judgment"));
        const result = field("Result for " + row.id, "answer-" + row.id, { options: resultChoices.map(value => ({ value, label: value.replaceAll("_", " ") })), value: resultChoices.includes(row.result) ? row.result : "unknown" });
        row.result = result.input.value;
        result.input.addEventListener("change", () => { row.result = result.input.value; sync(); });
        card.append(heading, result.wrap);
        let noteInput = null;
        if (Object.prototype.hasOwnProperty.call(row, "note")) { const note = field("Review note for " + row.id, "note-" + row.id, { type: "textarea", value: row.note || "", rows: 2, maxLength: 2000 }); noteInput = note.input; revealInvalidControl(note.input); note.input.addEventListener("input", () => { row.note = note.input.value; sync(); }); card.append(note.wrap); }
        const evidence = field("Evidence for " + row.id, "evidence-" + row.id, { type: "textarea", value: array(row.evidence).join("\n"), help: security ? "One contained relative reference per line. Non-unknown judgments require evidence." : "One original evidence reference per line. Evidence requirements are checked in the review.", rows: 2, maxLength: security ? 3000 : 8000 });
        const required = () => { if (noteInput) noteInput.required = row.result !== "unknown"; evidence.input.required = security ? row.result !== "unknown" : ["pass", "partial", "not_applicable"].includes(row.result); };
        revealInvalidControl(evidence.input); result.input.addEventListener("change", required); required();
        evidence.input.addEventListener("input", () => { row.evidence = lines(evidence.input.value); sync(); }); card.append(evidence.wrap); groups.get(groupName).append(card);
      }); sync();
    };
    const load = button(security ? "Load questionnaire into this form" : "Load this review's current answers", async () => {
      const identifier = fields.find(entry => entry.schema.key === "requestId")?.input.value;
      const profile = fields.find(entry => entry.schema.key === "profile")?.input.value || "all-in-one";
      if (!security && !identifier) { status.textContent = "Enter the review request ID first."; return; }
      const selection = identity(), sequence = ++request; load.disabled = true; status.textContent = "Reading the selected questionnaire…";
      try {
        const response = observation(await ui.callTool("systemx_commands_read", { action: security ? "security.questions" : "review.request", payload: security ? { profile } : { requestId: identifier } }));
        if (sequence !== request || selection !== identity() || !box.isConnected || !isCurrent() || scopeKey(ui.getSnapshot()) !== scopeKey(snapshot)) return;
        const source = security ? response : response?.request;
        if (!source) throw new Error("The selected questionnaire was not returned.");
        sourceQuestions = questionMap(source.policy || source);
        if (!security) { const digest = fields.find(entry => entry.schema.key === "expectedSha256"); if (digest) digest.input.value = typeof response.sourceSha256 === "string" ? response.sourceSha256 : ""; }
        const answers = security ? Array.from(sourceQuestions.keys(), id => ({ id, result: "unknown", evidence: [] })) : source.answers;
        if (!Array.isArray(answers) || !answers.length || answers.length > 400 || !answers.every(row => row && typeof row.id === "string" && Array.isArray(row.evidence))) throw new Error("The questionnaire returned an unsupported answer table.");
        draw(answers);
      } catch (error) { if (sequence === request && box.isConnected && isCurrent()) { status.textContent = "Questionnaire unavailable: " + message(error); notify(message(error), "error"); } }
      finally { if (sequence === request && load.isConnected) load.disabled = false; }
    }, "button button-quiet button-small", "list");
    identityFields.forEach(entry => {
      const changed = () => { request += 1; rows = []; sourceQuestions.clear(); editor.replaceChildren(); item.input.value = ""; const digest = fields.find(entry => entry.schema.key === "expectedSha256"); if (digest) digest.input.value = ""; item.input.setCustomValidity(""); load.disabled = false; status.textContent = "Questionnaire selection changed. Load the selected questions before preparing answers."; };
      entry.input.addEventListener("input", changed); entry.input.addEventListener("change", changed);
    });
    controls.append(load); box.append(node("h3", "", "Questionnaire answer editor"), node("p", "subtle", "Load the fixed questions, expand a category and enter evidence judgments. Changes stay in this form until you prepare and apply a review."), controls, status, editor);
    const advanced = node("details", "answer-json-source"); advanced.append(node("summary", "", "Advanced structured answer data"), item.wrap); box.append(advanced);
    try { const initial = JSON.parse(item.input.value || "null"); if (Array.isArray(initial) && initial.length <= 400 && initial.every(row => row && typeof row.id === "string" && Array.isArray(row.evidence))) draw(initial); } catch { /* The field reports invalid JSON on submit. */ }
    return box;
  }
  function receiptPanel(result) {
    const body = observation(result), content = node("div", "stack"), path = body?.localPath || result?.localPath;
    content.append(node("p", result?.partial ? "read-only-note" : "subtle", result?.partial ? "The last operation needs review. Confirm the reported state before repeating it." : "The last reviewed operation returned a local result."));
    if (typeof path === "string" && path.length <= 4096) content.append(node("strong", "", "Local output file"), node("code", "path-text", path), node("p", "field-help", "This file stays on this computer. The path is also retained in the operation result below."));
    const details = node("details"); details.append(node("summary", "", "Last operation receipt"), node("pre", "code-block", boundedResult(result))); content.append(details);
    return panel("Last local operation", "Selected-scope readback and recovery information.", [content]);
  }
  function inspectionDetails(output, result, data) {
    const body = observation(result), request = body?.request;
    if (body?.entry && typeof body.entry.name === "string" && Array.isArray(body.documents)) {
      const docs = node("div", "bot-document-list stack");
      body.documents.slice(0, 3).forEach(doc => {
        if (!doc || typeof doc.document !== "string" || typeof doc.content !== "string" || typeof doc.sha256 !== "string") return;
        const box = node("section", "bot-document-card stack");
        box.append(node("h3", "", doc.document), node("code", "path-text", text(doc.path)), node("p", "field-help", "Source SHA-256: " + doc.sha256));
        const preview = node("details"); preview.append(node("summary", "", "Read current document"), node("pre", "code-block", doc.content)); box.append(preview);
        if (supported(data, "beta.document-edit")) box.append(button("Edit " + body.entry.name + " / " + doc.document, () => openAction("beta.document-edit", { name: body.entry.name, document: doc.document, content: doc.content, expectedSha256: doc.sha256 }), "button button-primary button-small", "file"));
        docs.append(box);
      }); output.append(panel("BOT / DOT documents", "Choose a document to open its current content and digest in a reviewed editor.", [docs]));
    }
    const securityAnswers = Array.isArray(body?.answers) ? body : body?.record;
    if (securityAnswers && Array.isArray(securityAnswers.answers) && securityAnswers.answers.length <= 400 && typeof securityAnswers.profile === "string") {
      const controls = node("div", "form-actions");
      if (supported(data, "security.review-save")) controls.append(button("Edit and save questionnaire answers", () => openAction("security.review-save", { profile: securityAnswers.profile, answers: securityAnswers.answers }), "button button-primary", "settings"));
      if (actionList(data).some(row => row.id === "security.review")) controls.append(button("Validate these answers", () => openAction("security.review", { profile: securityAnswers.profile, answers: securityAnswers.answers }), "button button-quiet", "check"));
      output.append(controls);
    }
    if (request && typeof request.id === "string" && Array.isArray(request.answers) && request.answers.length <= 100) {
      const controls = node("div", "form-actions");
      if (supported(data, "review.answers")) controls.append(button("Edit all review answers", () => openAction("review.answers", { requestId: request.id, answers: request.answers, expectedSha256: body.sourceSha256 }, { policy: request.policy }), "button button-primary", "settings"));
      if (supported(data, "review.score")) controls.append(button("Review score calculation", () => openAction("review.score", { requestId: request.id }), "button button-quiet", "check"));
      output.append(controls);
      const questions = questionMap(request.policy), wrapper = node("div", "table-wrap"), answers = node("table"), head = node("thead"), headings = node("tr"), bodyRows = node("tbody");
      ["Question", "Evidence question", "Judgment", "Evidence", "Edit"].forEach(label => { const cell = node("th", "", label); cell.scope = "col"; headings.append(cell); }); head.append(headings);
      request.answers.slice(0, 100).forEach(answer => {
        const row = node("tr"); [answer.id, questions.get(answer.id)?.question || "", answer.result, array(answer.evidence).join(" · ")].forEach(value => row.append(node("td", "", value)));
        const edit = node("td");
        if (supported(data, "review.answer")) edit.append(button("Edit " + answer.id, () => openAction("review.answer", { requestId: request.id, questionId: answer.id, result: answer.result, note: answer.note || "", evidence: answer.evidence, expectedSha256: body.sourceSha256 }, { question: questions.get(answer.id)?.question }), "button button-quiet button-small", "settings"));
        else edit.append(node("span", "muted", "Read-only viewer")); row.append(edit); bodyRows.append(row);
      }); answers.append(head, bodyRows); wrapper.append(answers); output.append(wrapper);
    }
    const refs = [...array(body?.requests), ...array(body?.reports)].slice(0, 100);
    if (refs.length) {
      const links = node("div", "easy-action-list"), seen = new Set();
      refs.forEach(row => {
        if (typeof row?.id !== "string" || seen.has(row.id)) return;
        seen.add(row.id);
        const operation = /^Z-[a-f0-9]{20}$/.test(row.id) ? "review.report" : /^R-[a-f0-9]{20}$/.test(row.id) ? "review.request" : /^ABR-[a-f0-9]{20}$/.test(row.id) ? "alpha.request-status" : null;
        if (!operation || !actionList(data).some(action => action.id === operation)) return;
        links.append(button("Open " + row.id, () => openAction(operation, { [operation === "review.report" ? "reportId" : "requestId"]: row.id }), "button button-quiet button-small", "file"));
      }); if (links.childElementCount) output.append(links);
    }
    const due = array(body?.items).filter(row => typeof row?.id === "string" && /^SCH-[a-f0-9]{20}$/.test(row.id) && row.state === "open").slice(0, 100);
    if (due.length && supported(data, "events.close")) {
      const controls = node("div", "easy-action-list"); due.forEach(row => controls.append(button("Review closing " + row.title, () => openAction("events.close", { id: row.id }), "button button-quiet button-small", "clock"))); output.append(controls);
    }
    output.append(node("pre", "code-block", boundedResult(result)));
  }
  async function renderCommands(container, snapshot) {
    const mount = activate("commands", container, renderCommands), initialScope = scopeKey(snapshot);
    if (!connected()) { connectionNotice(mount); return; }
    mount.append(scopeSummary(snapshot), node("p", "muted", "Reading the local command catalog…"));
    try {
      const data = await readSettings(snapshot);
      if (!stillCurrent(mount, container) || scopeKey(ui.getSnapshot()) !== initialScope) return;
      const catalog = data.commandCatalog;
      mount.replaceChildren(scopeSummary(snapshot));
      if (!catalog || !Array.isArray(catalog.actions) || !Array.isArray(catalog.families)) { mount.append(empty("Command catalog unavailable", "This installed backend does not expose the typed command catalog. Refresh the installed plugin before using these controls.", "list")); return; }
      const reload = button("Read catalog again", () => { invalidateSettings(); rerender(); }, "button button-quiet button-small", "refresh");
      const intro = node("div", "stack");
      intro.append(readOnly(data), node("p", "subtle", "Choose an inspection or reviewed local action. Provider runs start only after their specific launch preview is applied. No free-form shell command is accepted."), button("Back to Easy menu", () => ui.setView("easy"), "button button-quiet button-small", "overview"));
      if (catalog.runtime?.pinnedVersion) intro.append(node("p", "path-text", "Reviewed tooling version: " + catalog.runtime.pinnedVersion));
      mount.append(panel("CLI command center", "All available local agent controls use this panel's exact project and records directory.", [intro], reload));
      if (lastReceipt?.scope === initialScope) mount.append(receiptPanel(lastReceipt.result));
      const actions = actionList(data), families = catalog.families.filter(row => row && typeof row.id === "string").slice(0, 50);
      const requested = commandSelection?.scope === initialScope ? commandSelection : null;
      if (requested && !actions.some(row => row.id === requested.id)) { mount.append(empty("Requested control unavailable", "The installed catalog does not expose " + requested.id + ". No different action was selected.", "warning"), button("Open all available controls", () => { commandSelection = null; rerender(); }, "button button-quiet", "list")); return; }
      const preselected = requested;
      const controls = node("div", "stack"), family = field("Command family", "family", { options: [{ value: "", label: "All available controls" }, ...families.filter(row => actions.some(action => action.family === row.id)).map(row => ({ value: row.id, label: text(row.label, row.id) }))], value: preselected ? actions.find(row => row.id === preselected.id).family : "", wide: true });
      const actionMount = node("div", "stack"), output = node("section", "command-output stack"); output.setAttribute("aria-label", "Command inspection result");
      const outputStatus = node("p", "subtle"); outputStatus.setAttribute("role", "status"); outputStatus.setAttribute("aria-live", "polite"); output.append(outputStatus);
      let selectedAction = preselected?.id || actions[0]?.id || "", requestSequence = 0, actionSequence = 0;
      const renderAction = () => {
        requestSequence += 1; actionSequence += 1; output.replaceChildren(outputStatus); outputStatus.textContent = "";
        const eligible = actions.filter(action => !family.input.value || action.family === family.input.value);
        if (!eligible.some(row => row.id === selectedAction)) selectedAction = eligible[0]?.id || "";
        actionMount.replaceChildren();
        if (!eligible.length) { actionMount.append(node("p", "muted", "No native action is available in this family.")); return; }
        const selector = field("Action", "action", { options: eligible.map(row => ({ value: row.id, label: text(row.label, row.id) + (row.mode === "preview" ? " · reviewed change" : " · inspection") })), value: selectedAction, wide: true });
        selector.input.addEventListener("change", () => {
          const focused = document.activeElement === selector.input;
          selectedAction = selector.input.value; commandSelection = null; renderAction();
          if (focused) actionMount.querySelector("select[name=action]")?.focus();
        });
        const action = eligible.find(row => row.id === selectedAction), form = node("form", "stack"), grid = node("div", "form-grid"), sequence = actionSequence;
        const current = () => sequence === actionSequence && stillCurrent(mount, container) && scopeKey(ui.getSnapshot()) === initialScope;
        actionMount.append(selector.wrap);
        if (action.notice) form.append(node("p", "subtle", String(action.notice)));
        if (typeof commandSelection?.context?.question === "string" && commandSelection.id === action.id) form.append(node("p", "review-question-context", commandSelection.context.question));
        const schemas = array(action.fields).filter(row => row && safeKey(row.key) && FIELD_TYPES.includes(row.type)).slice(0, 32);
        if (schemas.length !== array(action.fields).length) { form.append(node("p", "read-only-note", "This action has fields unsupported by the installed interface. Refresh the add-on before using it.")); actionMount.append(form); return; }
        const prefills = commandSelection?.scope === initialScope && commandSelection.id === action.id ? commandSelection.values : {};
        const fields = schemas.map(schema => actionField(schema, prefills[schema.key]));
        // A link to another BOT/document, review request or worker is a distinct
        // draft even when it uses the same CLI operation. Do not restore one
        // target's content into another target's fresh identity and digest.
        const draftTarget=schemas.filter(schema=>commandDraftTargets.has(schema.key)).map(schema=>[schema.key,prefills[schema.key]??schema.default??""]);
        ui.trackFormDraft(form,"command:"+action.id+":"+JSON.stringify(draftTarget),fields.map(item=>item.input));
        fields.forEach(item => grid.append(item.schema.type === "json" && item.schema.key === "answers" ? answerEditor(item, action, fields, snapshot, current) : item.wrap));
        const submit = node("button", "button button-primary", action.mode === "preview" ? "Review " + text(action.label, "change") : "Run " + text(action.label, "inspection")); submit.type = "submit";
        submit.disabled = !snapshot?.scope || action.mode === "preview" && !supported(data, action.id) || action.available === false;
        form.append(grid);
        if (!snapshot?.scope) form.append(node("p", "read-only-note", "Select a project before running this control."));
        if (action.available === false) form.append(node("p", "read-only-note", action.unavailableReason || "This operation is unavailable in the selected scope."));
        if (action.cli) { const cli = node("details", "detail-section"); cli.append(node("summary", "", "Control reference"), node("pre", "code-block", commandText(action.cli))); form.append(cli); }
        form.append(submit, node("p", "subtle", action.mode === "preview" ? "The review identifies the exact target and effects. Apply requires the selected write-enabled scope." : "Runs once when requested. Worker observations describe the recorded or owned process state at that time."));
        form.addEventListener("submit", async event => {
          event.preventDefault(); if (submit.disabled || !form.reportValidity() || !current()) return;
          const payload = Object.create(null);
          try {
            for (const { input, schema } of fields) {
              if (input.value === "" && !schema.required && schema.type !== "boolean") continue;
              try {
                payload[schema.key] = parseField(input, schema);
                if (schema.type === "json" && Number.isInteger(schema.maxLength) && new TextEncoder().encode(JSON.stringify(payload[schema.key])).length > schema.maxLength) { input.setCustomValidity("This structured field exceeds " + schema.maxLength.toLocaleString() + " data bytes. Shorten the evidence references or notes."); input.reportValidity(); return; }
              }
              catch { input.setCustomValidity(schema.type === "json" ? "Enter valid structured JSON data for this field." : "Check the number and size of entries for this field."); input.reportValidity(); return; }
            }
          } catch (error) { notify(message(error), "error"); return; }
          const payloadLimit = Number.isInteger(catalog.maxPayloadBytes) ? catalog.maxPayloadBytes : 192 * 1024;
          if (new TextEncoder().encode(JSON.stringify(payload)).length > payloadLimit) { notify("This operation exceeds the local panel's " + payloadLimit.toLocaleString() + " byte input limit. Shorten notes or evidence references before reviewing it.", "error"); return; }
          if (action.mode === "preview") { await review(action.id, payload, "Review " + text(action.label, action.id), submit); return; }
          const request = ++requestSequence; submit.disabled = true; output.replaceChildren(outputStatus); outputStatus.textContent = "Running selected inspection…";
          try {
            const result = await ui.callTool("systemx_commands_read", { action: action.id, payload });
            if (request !== requestSequence || !stillCurrent(mount, container) || scopeKey(ui.getSnapshot()) !== initialScope) return;
            outputStatus.textContent = "Inspection returned for " + snapshot.scope.projectRoot + " · " + new Date().toLocaleString(); inspectionDetails(output, result, data);
          } catch (error) { if (request === requestSequence && stillCurrent(mount, container) && scopeKey(ui.getSnapshot()) === initialScope) { outputStatus.textContent = "Inspection unavailable: " + message(error); notify(message(error), "error"); } }
          finally { if (request === requestSequence && submit.isConnected) submit.disabled = false; }
        });
        actionMount.append(form);
      };
      family.input.addEventListener("change", () => { commandSelection = null; renderAction(); }); controls.append(family.wrap, actionMount, output); renderAction();
      mount.append(panel("Selected-scope control", "Confirm the project path above before each inspection or reviewed change.", [controls]));
      const manual = families.filter(row => ["manual", "disabled"].includes(row.mode)), manualBody = node("div", "stack");
      manual.forEach(row => { const entry = node("details", "command-manual detail-section"); entry.append(node("summary", "", text(row.label, row.id)), node("p", "subtle", text(row.reason, row.mode === "disabled" ? "This workflow is unavailable in local-only mode." : "This workflow needs its separately reviewed local or external authorization."))); if (row.cli) entry.append(node("pre", "code-block", commandText(row.cli))); manualBody.append(entry); });
      if (manual.length) mount.append(panel("Other workflows", "These catalog entries describe capabilities outside the fixed local agent controls.", [manualBody]));
    } catch (error) { if (stillCurrent(mount, container) && scopeKey(ui.getSnapshot()) === initialScope) mount.replaceChildren(scopeSummary(snapshot), empty("Commands unavailable", message(error), "warning"), button("Try reading the catalog again", () => { invalidateSettings(); rerender(); }, "button button-quiet", "refresh")); }
  }
  const CLI_ACCOUNTS = [
    { id: "codex", label: "Codex CLI", kind: "bot", docs: "https://developers.openai.com/codex/cli/reference/#codex-login",
      guidance: "Use codex login status to check the authentication mode. Use codex login to sign in through your browser." },
    { id: "copilot", label: "GitHub Copilot CLI", kind: "bot", docs: "https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli",
      guidance: "Open Copilot CLI and use /login. Follow its account prompts and confirm the account there." },
    { id: "gemini", label: "Gemini CLI", kind: "bot", docs: "https://geminicli.com/docs/get-started/authentication/",
      guidance: "Choose Sign in with Google or another method supported by your organization in Gemini CLI. This integration checks executable availability only." }
  ];
  const APP_ACCOUNTS = [
    { id: "meta-muse", label: "Meta Muse", kind: "bot" },
    { id: "codex-dot", label: "Codex Dot", kind: "dot" },
    { id: "grok-bot", label: "Grok Bot", kind: "bot" }
  ];
  const ACCOUNT_PRESETS = [...CLI_ACCOUNTS, ...APP_ACCOUNTS];

  function providerAliasForm() {
    const form = node("form", "stack"), grid = node("div", "form-grid");
    const provider = field("CLI or local app", "provider", { required: true, options: [{ value: "", label: "Choose a tool…" }, ...ACCOUNT_PRESETS.map(({ id, label }) => ({ value: id, label }))] });
    const name = field("Workspace name", "name", { required: true, maxLength: 32, help: "Use a unique name such as CODEX_WORK or MUSE_STUDIO. Start with an uppercase letter and use uppercase letters, digits or underscores." });
    const alias = field("Account label", "providerIdentity", { required: true, maxLength: 32, help: "Use a label such as personal or studio-admin. Labels are stored in the selected project and may be committed. Keep credentials in the provider app or CLI." });
    name.input.pattern = "[A-Z][A-Z0-9_]{0,31}";
    alias.input.pattern = "[A-Za-z][A-Za-z0-9_\\-]{0,31}";
    alias.input.autocomplete = "off"; alias.input.spellcheck = false;
    const kind = node("p", "subtle"), submit = node("button", "button button-primary", "Review account registration");
    submit.type = "submit";
    grid.append(provider.wrap, name.wrap, alias.wrap); form.append(grid, kind, submit);
    ui.trackFormDraft(form, "provider-account-alias");
    const updateKind = () => { const preset = ACCOUNT_PRESETS.find(row => row.id === provider.input.value); kind.textContent = preset ? "Workspace type · " + preset.kind.toUpperCase() : "Choose a tool to see its workspace type."; };
    provider.input.addEventListener("change", updateKind); updateKind();
    form.addEventListener("submit", async event => {
      event.preventDefault(); if (!form.reportValidity()) return;
      const preset = ACCOUNT_PRESETS.find(row => row.id === provider.input.value);
      if (!preset) return;
      await review("beta.reference-add", { name: name.input.value, kind: preset.kind, provider: preset.id, providerIdentity: alias.input.value, accessDecisionId: "" }, "Review " + preset.label + " account registration", submit);
    });
    return form;
  }

  async function renderProviderAccounts(container, snapshot) {
    const mount = activate("provider-accounts", container, renderProviderAccounts), initialScope = scopeKey(snapshot);
    if (!connected()) { connectionNotice(mount); return; }
    if (!snapshot?.scope) { mount.append(empty("Manage account labels and bot workspaces", "Expand Select project above to view this project’s saved accounts.", "agents")); return; }
    mount.append(scopeSummary(snapshot));
    const current = () => stillCurrent(mount, container) && scopeKey(ui.getSnapshot()) === initialScope;
    try {
      const data = await readSettings(snapshot); if (!current()) return;
      const actions = new Set(actionList(data).map(row => row.id));
      const cliCards = node("div", "easy-agent-grid"), statuses = new Map(), status = node("p", "subtle");
      status.setAttribute("role", "status");
      for (const preset of CLI_ACCOUNTS) {
        const badge = node("span", "badge badge-muted", "Availability unchecked"), card = node("section", "easy-agent-card stack");
        statuses.set(preset.id, badge);
        card.append(node("h3", "", preset.label), badge, node("p", "subtle", preset.guidance), ui.safeLink(preset.docs, "Official " + preset.label + " sign-in instructions"));
        cliCards.append(card);
      }
      const check = button("Check CLI availability", async () => {
        check.disabled = true; status.textContent = "Checking local CLI availability…";
        try {
          const result = observation(await ui.callTool("systemx_commands_read", { action: "workers.providers", payload: {} }));
          if (!current()) return;
          for (const [id, badge] of statuses) {
            const entry = result?.providers?.[id];
            badge.textContent = entry?.installed === true ? (entry.discovery === "Codex app bundle" ? "Found in Codex app" : "Found on PATH") : entry?.installed === false ? "CLI not found" : "Availability unknown";
            badge.className = "badge " + (entry?.installed === true ? "badge-teal" : "badge-muted");
          }
          status.textContent = "Local lookup complete. The provider manages sign-in.";
        } catch (error) { if (current()) status.textContent = message(error); }
        finally { if (current()) check.disabled = false; }
      }, "button button-quiet", "refresh");
      const cliContents = [cliCards, status];
      if (actions.has("workers.providers")) cliContents.unshift(check);
      else status.textContent = "This installed backend does not expose a CLI availability check.";
      mount.append(panel("CLI tools", "Check availability on this device. Sign in or change accounts inside each CLI.", cliContents));
      mount.append(panel("Local app references", "Choose the account or BOT in its own app. Record a separate workspace here for each one you use with this project.", [table(["App", "Workspace type"], APP_ACCOUNTS.map(preset => [preset.label, preset.kind.toUpperCase()]))]));
      const registration = [];
      if (supported(data, "beta.reference-add")) {
        registration.push(readOnly(data));
        if (!array(snapshot.agents).some(row => (row.id || row.agentId) === "agent.b") && supported(data, "beta.setup")) {
          const setup = button("Review Agent Beta setup", () => review("beta.setup", {}, "Review Agent Beta setup", setup), "button button-quiet", "plus");
          registration.push(node("p", "read-only-note", "Set up Agent Beta first. Then you can save account labels in this project."), setup);
        }
        registration.push(providerAliasForm());
        registration.push(button("Add another provider type", () => openAction("beta.reference-add"), "button button-quiet", "plus"));
      } else registration.push(node("p", "subtle", "This installed backend does not expose provider registration."));
      mount.append(panel("Register an account label", "Use a distinct label and workspace name for each personal, work or BOT account you want to identify here.", registration));
      const workspaces = node("div", "stack"), rows = array(snapshot.botWorkspaces);
      for (const row of rows) {
        const details = node("div", "easy-agent-card stack"), contents = node("p", "subtle"), controls = node("div", "form-actions");
        details.append(node("h3", "", row.name + " · " + row.kind.toUpperCase()), node("code", "path-text", row.path), contents, controls);
        contents.setAttribute("role", "status");
        if (actions.has("beta.inspect")) {
          const inspect = button("Read account label", async () => {
            inspect.disabled = true; contents.textContent = "Reading the selected workspace…";
            try {
              const result = observation(await ui.callTool("systemx_commands_read", { action: "beta.inspect", payload: { name: row.name } }));
              if (!current()) return;
              if (result?.entry?.name !== row.name || result?.metadata?.name !== row.name) throw new Error("The BOT / DOT record did not match the requested workspace.");
              const metadata = result.metadata, label = ACCOUNT_PRESETS.find(preset => preset.id === metadata.provider)?.label || metadata.provider;
              contents.textContent = metadata.providerIdentity ? text(label, "Provider") + " · " + metadata.providerIdentity : "Local workspace · no provider account label";
            } catch (error) { if (current()) contents.textContent = message(error); }
            finally { if (current()) inspect.disabled = false; }
          }, "button button-quiet button-small", "list");
          controls.append(inspect, button("Inspect rules and memory", () => openAction("beta.inspect", { name: row.name }), "button button-quiet button-small", "file"));
        }
        if (actions.has("beta.assign")) controls.append(button("Assign a task", () => openAction("beta.assign", { name: row.name }), "button button-quiet button-small", "tasks"));
        if (actions.has("beta.access-link")) controls.append(button("Link access decision", () => openAction("beta.access-link", { name: row.name }), "button button-quiet button-small", "shield"));
        for (const control of controls.querySelectorAll("button")) {
          control.setAttribute("aria-label", control.textContent.trim() + " for " + row.name);
        }
        workspaces.append(details);
      }
      mount.append(panel("Saved BOT / DOT workspaces", "Read or inspect an account record in this project.", [rows.length ? workspaces : node("p", "subtle", "No BOT or DOT workspaces are registered here yet.")]));
    } catch (error) { if (current()) mount.append(empty("Provider account controls unavailable", message(error), "warning")); }
  }

  async function renderWorkerJobs(container, snapshot) {
    const mount = activate("worker-jobs", container, renderWorkerJobs), initialScope = scopeKey(snapshot);
    if (!connected()) { connectionNotice(mount); return; }
    mount.append(scopeSummary(snapshot));
    if (!snapshot?.scope) { mount.append(empty("Select a project to manage its workers", "The job list never combines processes from another root or child project.", "agents")); return; }
    const current = () => stillCurrent(mount, container) && scopeKey(ui.getSnapshot()) === initialScope;
    try {
      const data = await readSettings(snapshot); if (!current()) return;
      const catalog = actionList(data), actions = node("div", "form-actions");
      if (catalog.some(row => row.id === "workers.prepare")) actions.append(button("Prepare a local worker", () => openAction("workers.prepare"), "button button-primary", "plus"));
      if (catalog.some(row => row.id === "workers.archived")) actions.append(button("Archived worker receipts", () => openAction("workers.archived"), "button button-quiet", "file"));
      actions.append(button("Read worker jobs again", () => rerender(), "button button-quiet", "refresh"), button("All worker controls", () => { commandSelection = null; ui.setView("commands"); }, "button button-quiet", "list"));
      mount.append(panel("Local worker jobs", "Review launch before a process starts. Status reads are on demand and never launch a provider.", [actions]));
      if (!catalog.some(row => row.id === "workers.jobs")) { mount.append(empty("Worker process controls unavailable", "This installed backend does not expose a local worker job list. Refresh the add-on before launching from this panel.", "warning")); return; }
      const response = observation(await ui.callTool("systemx_commands_read", { action: "workers.jobs", payload: {} })); if (!current()) return;
      const jobs = array(response?.jobs).slice(0, 100), channels = array(response?.channels).slice(0, 100), list = node("div", "worker-job-list");
      jobs.forEach(job => {
        if (typeof job?.runId !== "string") return;
        const card = node("article", "worker-job-card stack"), actions = node("div", "form-actions");
        card.append(node("h3", "", job.runId), node("p", "subtle", "Channel: " + text(job.channelId) + " · Operation: " + text(job.operation)), node("span", "badge " + (["running", "queued"].includes(job.state) ? "badge-amber" : "badge-muted"), text(job.state)), node("p", "subtle", "Observed update: " + text(job.updatedAt)));
        if (job.notice) card.append(node("p", "read-only-note", String(job.notice)));
        if (catalog.some(row => row.id === "workers.job")) actions.append(button("Inspect this job", () => openAction("workers.job", { runId: job.runId }), "button button-quiet button-small", "list"));
        if (job.canStop === true && supported(data, "workers.stop")) actions.append(button("Review stop request", () => openAction("workers.stop", { runId: job.runId }), "button button-quiet button-small", "shield"));
        if (job.canArchive === true && job.archived !== true && supported(data, "workers.archive")) actions.append(button("Review archiving this receipt", () => openAction("workers.archive", { runId: job.runId }), "button button-quiet button-small", "file"));
        if (job.archived === true) card.append(node("span", "badge badge-muted", "Receipt archived"));
        if (job.result) { const details = node("details"); details.append(node("summary", "", "Bounded job result"), node("pre", "code-block", boundedResult(job.result))); card.append(details); }
        for (const control of actions.querySelectorAll("button")) {
          control.setAttribute("aria-label", control.textContent.trim() + " for run " + job.runId);
        }
        card.append(actions); list.append(card);
      });
      if (!list.childElementCount) list.append(empty("No owned worker runs", "Prepare a handoff, then use its reviewed Run control. A registered role or BOT record alone does not start a process.", "agents"));
      mount.append(list);
      if (channels.length) {
        const rows = node("div", "worker-channel-list");
        channels.forEach(channel => {
          const id = channel?.id || channel?.jobId; if (typeof id !== "string") return;
          const card = node("article", "worker-channel-card stack"), controls = node("div", "form-actions");
          const available = Array.isArray(channel.availableOperations) ? new Set(channel.availableOperations.filter(value => typeof value === "string").map(value => value.startsWith("workers.") ? value : "workers." + value)) : null;
          const reviewed = (operation, label, className, iconName) => {
            if (!supported(data, operation)) return;
            const action = button(label, () => openAction(operation, { jobId: id }), className, iconName);
            action.disabled = !available?.has(operation);
            if (action.disabled) action.title = available ? "Unavailable in this handoff's current observed state." : "Inspect this handoff again to observe its available operations.";
            controls.append(action);
          };
          card.append(node("h3", "", id), node("p", "subtle", "State: " + text(channel.state || channel.status) + " · Provider: " + text(channel.provider)));
          if (catalog.some(row => row.id === "workers.show")) controls.append(button("Inspect handoff", () => openAction("workers.show", { jobId: id }), "button button-quiet button-small", "file"));
          reviewed("workers.run", "Review Run", "button button-primary button-small", "arrow");
          reviewed("workers.abandon", "Review abandoning this handoff", "button button-quiet button-small", "shield");
          reviewed("workers.recover", "Review recovery", "button button-quiet button-small", "refresh");
          for (const control of controls.querySelectorAll("button")) {
            control.setAttribute("aria-label", control.textContent.trim() + " for " + id);
          }
          card.append(controls); rows.append(card);
        }); mount.append(panel("Recorded worker handoffs", "A handoff is separate from an owned process. Each run, abandon or recovery action checks its current state.", [rows]));
      }
    } catch (error) { if (current()) mount.append(empty("Worker observations unavailable", message(error), "warning")); }
  }

  async function renderLifecycle(container, snapshot) {
    const mount = activate("lifecycle", container, renderLifecycle), initialScope = scopeKey(snapshot);
    if (!connected()) { connectionNotice(mount); return; }
    mount.append(scopeSummary(snapshot));
    if (!snapshot?.scope) { mount.append(empty("Select a project to check its installation", "Use Start New Project to add .SYSTEMX to an empty folder or an existing codebase. Select an installed project to inspect managed updates.", "folder"), button("Start New Project", () => ui.setView("new-project"), "button button-primary", "plus")); return; }
    mount.append(node("p", "muted", "Reading the selected installation…"));
    try {
      const data = await readSettings(snapshot);
      if (!stillCurrent(mount, container) || scopeKey(ui.getSnapshot()) !== initialScope) return;
      const lifecycle = data.lifecycle;
      mount.replaceChildren(scopeSummary(snapshot), readOnly(data));
      if (!lifecycle || typeof lifecycle !== "object") { mount.append(empty("Update information unavailable", "The installed backend does not expose managed lifecycle controls. Refresh the installed plugin to use reviewed updates.", "refresh")); return; }
      const details = node("div", "stack"), reload = button("Check installation again", () => { invalidateSettings(); rerender(); }, "button button-quiet button-small", "refresh");
      details.append(table(["Installation field", "Observed value"], [
        ["Installed version", text(lifecycle.activeVersion, snapshot.scope.templateVersion || "Unknown")],
        ["Managed installation", lifecycle.managed === true ? "Yes" : "No"],
        ["Reviewed source version", text(lifecycle.reviewedVersion || lifecycle.pinnedVersion)],
        ["Reviewed archive SHA-256", text(lifecycle.archiveSha256)],
        ["Source repository", text(lifecycle.repository)],
        ["Update availability policy", lifecycle.autoUpdate === "on-start" ? "Check availability on start; no automatic apply" : lifecycle.autoUpdate === "manual" ? "Manual checks" : "Not recorded; no automatic apply"],
        ["Eligible for this reviewed update", lifecycle.canUpdate === true ? "Yes; preview required" : "No"]
      ]));
      if (lifecycle.reason) details.append(node("p", lifecycle.canUpdate ? "subtle" : "read-only-note", String(lifecycle.reason)));
      details.append(node("p", "subtle", "The reviewed version is the release pinned by this add-on. This check does not download code or claim to track the newest mutable branch. The preview identifies the exact source before any apply."));
      mount.append(panel("Update & repair", "Inspect installation identity and the reviewed source available to this add-on.", [details], reload));
      const policy = node("div", "stack"), steps = node("ol", "detail-list");
      ["Prepare the pinned GitHub source and compare the selected managed installation.", "Review the added or replaced stock paths, preserved custom paths, conflicts and backup destination.", "Apply that exact preview. The installation must still match the state you reviewed, and the preview can only be applied once."].forEach(step => steps.append(node("li", "", step)));
      policy.append(steps, node("p", "subtle", "Custom project directories and settings stay in place. Customized managed tooling may require manual reconciliation. The update does not delete project files or enable background updates."));
      const preview = button("Review pinned GitHub update", () => review("project.update", {}, "Review managed .SYSTEMX update", preview), "button button-primary", "refresh");
      preview.disabled = lifecycle.canUpdate !== true || !supported(data, "project.update");
      policy.append(preview, node("p", "field-help", "Preparing the review may download the checksum-verified public release. Opening this panel does not start a network listener or contact GitHub."));
      mount.append(panel("Preserve project customizations", "Every update is scoped to the containing project's managed installation.", [policy]));
    } catch (error) {
      if (stillCurrent(mount, container) && scopeKey(ui.getSnapshot()) === initialScope) mount.replaceChildren(scopeSummary(snapshot), empty("Lifecycle controls unavailable", message(error), "warning"), button("Read installation again", () => { invalidateSettings(); rerender(); }, "button button-quiet", "refresh"));
    }
  }

  async function renderDocuments(container, snapshot) {
    const mount = activate("documents", container, renderDocuments);
    if (!connected()) { connectionNotice(mount); return; }
    if (!snapshot) { mount.append(empty("Open a project to edit its references", "Documents are limited to the canonical files returned for one explicitly selected project.", "file")); return; }
    mount.append(node("p", "muted", "Reading the canonical document allowlist…"));
    try {
      const data = await readSettings(snapshot);
      if (!stillCurrent(mount, container)) return;
      mount.replaceChildren(); mount.append(readOnly(data));
      const docs = array(data.documents).filter(doc => typeof doc.path === "string" && typeof doc.content === "string" && typeof doc.sha256 === "string");
      if (!docs.length) { mount.append(empty("No editable canonical documents", "The plugin returned no supported documents for this scope. It never accepts arbitrary paths from this editor.", "file")); return; }
      if (!docs.some(doc => doc.path === selectedDocument)) selectedDocument = docs[0].path;
      const controls = node("div", "stack"), selector = field("Canonical document", "document", { options: docs.map(doc => ({ value: doc.path, label: doc.path })), value: selectedDocument, wide: true });
      selector.input.addEventListener("change", () => {
        const focused = document.activeElement === selector.input;
        selectedDocument = selector.input.value;
        rerender();
        if (focused) queueMicrotask(() => {
          if (document.activeElement === document.getElementById("view-title")) {
            container.querySelector("select[name=document]")?.focus();
          }
        });
      });
      controls.append(selector.wrap, node("p", "subtle", "Only the listed project documents are editable. Read source again keeps this panel's drafts and checks the latest file. Reloading the panel page discards unsaved drafts."));
      const reload = button("Read source again", () => { invalidateSettings(); rerender(); }, "button button-quiet button-small", "refresh");
      mount.append(panel("Canonical project documents", "One reference source for project rules, setup and selected AUTOBOT context.", [controls], reload));
      const doc = docs.find(row => row.path === selectedDocument), key = scopeKey(snapshot) + "|" + doc.path;
      if (!documentDrafts.has(key)) documentDrafts.set(key, { content: doc.content, baseContent: doc.content, sha256: doc.sha256 });
      const draft = documentDrafts.get(key), stale = draft.sha256 !== doc.sha256;
      const form = node("form", "stack"), editor = field("Document content", "content", { type: "textarea", value: draft.content, wide: true, rows: 22, maxLength: 131072 });
      editor.input.spellcheck = false; editor.input.classList.add("mono"); editor.input.readOnly = doc.editable !== true;
      const status = node("p", "field-help"), actions = node("div", "form-actions"), submit = node("button", "button button-primary", "Review document changes"); submit.type = "submit";
      status.id = "document-draft-status";
      editor.input.setAttribute("aria-describedby", status.id);
      const stateChange = node("span", "sr-only");
      stateChange.setAttribute("role", "status");
      let previousState;
      const reset = button(stale ? "Discard draft and use latest source" : "Discard draft", () => { documentDrafts.set(key, { content: doc.content, baseContent: doc.content, sha256: doc.sha256 });ui.setRetainedDraft("document:"+key,false);rerender(); }, "button button-quiet");
      const updateStatus = () => {
        const size = new TextEncoder().encode(editor.input.value).length, modified = editor.input.value !== draft.baseContent;
        ui.setRetainedDraft("document:"+key,modified);
        const sizeError = size > 131072 ? "Document exceeds 128 KiB. Shorten the text to review it." : "";
        const stateText = sizeError || (stale ? "Source changed. Compare the latest source before continuing." : modified ? "Unsaved draft" : "Matches the loaded source");
        status.textContent = stateText + " · " + size.toLocaleString() + " UTF-8 bytes";
        if (previousState !== undefined && previousState !== stateText) stateChange.textContent = stateText;
        previousState = stateText;
        if (sizeError) editor.input.setAttribute("aria-invalid", "true");
        else editor.input.removeAttribute("aria-invalid");
        editor.input.setCustomValidity(size > 131072 ? "Canonical documents are limited to 128 KiB of UTF-8 text." : "");
        submit.disabled = !supported(data, "document.edit") || doc.editable !== true || !modified || stale || size > 131072;
        reset.disabled = !modified && !stale;
      };
      editor.input.addEventListener("input", () => { draft.content = editor.input.value; updateStatus(); });
      if (stale) {
        const latest = node("details", "detail-section"); latest.append(node("summary", "", "Compare the latest source"), node("pre", "code-block", doc.content));
        form.append(node("p", "read-only-note", "The source changed after this draft was loaded. Review the latest source and restart the draft before preparing a new preview."), latest);
      }
      form.append(node("p", "path-text", "Source SHA-256: " + draft.sha256), editor.wrap, status, stateChange);
      if (/rules\.md$/i.test(doc.path)) form.append(node("p", "read-only-note", "Changing rules can make Agenda's stored checksum of that rules file out of date. Review any affected context selection again after the document change."));
      actions.append(reset, submit); form.append(actions); updateStatus();
      form.addEventListener("submit", async event => { event.preventDefault(); if (submit.disabled || !form.reportValidity()) return; await review("document.edit", { path: doc.path, content: editor.input.value, expectedSha256: draft.sha256 }, "Review canonical document changes", submit); updateStatus(); });
      mount.append(panel(doc.path, "The original SHA-256 and selected-scope revision protect against overwriting concurrent changes.", [form]));
    } catch (error) {
      if (stillCurrent(mount, container)) { mount.replaceChildren(empty("Documents unavailable", message(error), "warning")); mount.append(button("Try reading documents again", () => { invalidateSettings(); rerender(); }, "button button-quiet", "refresh")); }
    }
  }

  function clearScopeDrafts({keepSetupDraft=false}={}) {
    easyQuery="";
    documentDrafts.clear();selectedDocument="";createdProject=null;commandSelection=null;lastReceipt=null;invalidateSettings();
    if(!keepSetupDraft)resetSetupDraft();else syncSetupDraft();
  }
  window.addEventListener("systemx:scope-changed",event=>clearScopeDrafts(event.detail||{}));
  window.addEventListener("systemx:binding-changed",event=>clearScopeDrafts(event.detail||{}));
  window.addEventListener("systemx:setup-folder",event=>openSetupForFolder(event.detail?.path));
  window.addEventListener("systemx:applied", event => {
    const detail = event.detail || {}, result = detail.result || {};
    if (detail.tool !== APPLY) return;
    const args = detail.arguments?.payload || detail.arguments || {};
    lastReceipt = { scope: scopeKey(ui.getSnapshot()), result };
    if (["review.answer", "review.answers"].includes(detail.operation)) {
      const requestId = args.requestId;
      commandSelection = requestId ? { scope: scopeKey(ui.getSnapshot()), id: "review.request", values: { requestId }, context: {} } : null;
    }
    const confirmed=result.applied===true&&result.partial!==true&&result.complete!==false;
    if (detail.operation === "project.create" && result.applied === true) {
      createdProject = { target: text(result.target || args.target, "Created project"), partial: result.partial === true || result.complete === false, warnings: [...array(result.warnings), ...(typeof result.warning === "string" ? [result.warning] : [])].filter(warning => typeof warning === "string") };
      wizardStep = 0;
      if(confirmed&&Object.entries(wizard).every(([key,value])=>(key==="target"?value:value.trim())===(args[key]||"")))resetSetupDraft();
    }
    if (detail.operation === "document.edit"&&confirmed) {
      const key=scopeKey(ui.getSnapshot())+"|"+args.path,draft=documentDrafts.get(key);
      if(draft&&draft.content===args.content){documentDrafts.delete(key);ui.setRetainedDraft("document:"+key,false);}
      else if(draft){
        draft.baseContent=args.content;
        const source=array(result.settings?.documents).find(doc=>doc.path===args.path&&doc.content===args.content);
        if(source)draft.sha256=source.sha256;
        ui.setRetainedDraft("document:"+key,draft.content!==draft.baseContent);
      }
    }
    invalidateSettings();
    if (result.settings?.documents && result.settings?.operations) settingsCache = { key: cacheKey(ui.getSnapshot()), data: result.settings };
    rerender();
  });
  window.SystemXEasyMenu = Object.freeze({ open: () => ui.openAdvanced("easy", false), openAction });
  ui.registerPanel({ id: "easy", title: "Easy menu", icon: "overview", render: renderEasy });
  ui.registerPanel({ id: "provider-accounts", title: "Provider accounts", icon: "agents", render: renderProviderAccounts });
  ui.registerPanel({ id: "worker-jobs", title: "Worker jobs", icon: "agents", render: renderWorkerJobs });
  ui.registerPanel({ id: "new-project", title: "Start New Project", icon: "plus", render: renderNewProject });
  ui.registerPanel({ id: "settings", title: "Advanced settings", icon: "settings", render: renderSettings });
  ui.registerPanel({ id: "commands", title: "CLI command center", icon: "list", render: renderCommands });
  ui.registerPanel({ id: "lifecycle", title: "Update & repair", icon: "refresh", render: renderLifecycle });
  ui.registerPanel({ id: "documents", title: "Documents", icon: "file", render: renderDocuments });
})();
