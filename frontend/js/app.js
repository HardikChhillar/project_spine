import { act, api, ask, dialog, draft, field, h, money, rough, select, table, toast, when } from "./ui.js";
import { boqView, openAt, openTab } from "./boq.js";
import { designView } from "./design.js";
import { safetyView } from "./safety.js";
import { budgetView, moneyPanel } from "./budget.js";
import { procureView } from "./procure.js";
import { billsView } from "./bills.js";
import { assistantView } from "./assistant.js";
import { interiorView } from "./interior.js";
import { hologram } from "./holo.js";
import { progressPanel } from "./progress.js";
import { nice, scheduleView } from "./schedule.js";
import { openSiteTab, siteDay, siteView } from "./site.js";
import { src, stopCamera } from "./kaya.js";

const app = document.getElementById("app");
let me, allowed, projects = [], catalog = [], pid = Number(localStorage.getItem("project")) || null, view = "mission";
const can = (p) => allowed.includes(p);
const VIEWS = [["mission", "Mission Control"], ["budget", "Budget"], ["design", "Design"], ["interior", "Interior"], ["boq", "Takeoff & BOQ"], ["safety", "Safety & Carbon"], ["schedule", "Schedule"], ["procure", "Procurement"], ["site", "Site"], ["bills", "Bills & Handover"], ["assistant", "Assistant"], ["audit", "Audit log"], ["team", "Team"]];

async function start() {
  const s = await api("/auth/status");
  if (!s.user) return gate(s.needs_setup, s.needs_code);
  me = s.user; allowed = s.can;
  [projects, catalog] = await Promise.all([api("/projects"), api("/catalog")]);
  if (!projects.some((p) => p.id === pid)) pid = projects[0]?.id ?? null;
  await render();
}

function gate(first, code) {
  const f = first ? [field("Your name", { name: "name", required: true, autocomplete: "name" })] : [];
  if (code) f.push(field("Setup code (SPINE_SETUP_CODE on the web host)", { name: "code", type: "password", required: true, autocomplete: "off" }));
  app.replaceChildren(h("div", { class: "login" }, h("section", { class: "panel" }, h("div", { class: "brand" }, "SPINE"), h("h1", {}, first ? "Create the owner account" : "Sign in"),
    first && h("p", { class: "dim" }, `Accounts are stored only ${code ? "on this server" : "on this Mac"}. There is no password reset, so keep it safe.`),
    h("form", { onsubmit: act(async (e) => { const v = Object.fromEntries(new FormData(e.target)); await api(first ? "/auth/setup" : "/auth/login", "POST", v); await start(); }) }, f,
      field("Username", { name: "username", required: true, minLength: first ? 3 : 1, autocomplete: "username" }), field(first ? "Password (8 characters or more)" : "Password", { name: "password", type: "password", required: true, minLength: first ? 8 : 1, autocomplete: first ? "new-password" : "current-password" }),
      h("button", { class: "main" }, first ? "Create and open" : "Sign in")))));
}

function newProject() {
  const d = dialog("New project", h("form", { onsubmit: act(async (e) => { const r = await api("/projects", "POST", Object.fromEntries(new FormData(e.target))); projects = await api("/projects"); pid = r.id; view = "mission"; d.close(); await render(); }) },
    h("div", { class: "form" }, field("Name", { name: "name", required: true, maxLength: 140 }, "full"), field("Client", { name: "client" }, "wide"), field("Location", { name: "location" }, "wide")), h("button", { class: "main" }, "Create project")));
}
const go = (v) => act(async () => { view = v; await render(); });

async function render() {
  if (pid) localStorage.setItem("project", pid);
  stopCamera();
  const asks = (await api("/approvals/waiting"))[pid] || 0;
  let body;
  if (view === "team") body = await team();
  else if (!pid) body = h("section", { class: "panel" }, h("h1", {}, "No projects yet"), h("p", { class: "dim" }, "Create one to begin."), h("div", {}, h("button", { class: "main", disabled: !can("project.create"), onclick: newProject }, "Create a project")));
  else if (view === "boq") body = boqView({ pid, catalog, can }, await api(`/projects/${pid}/boq`));
  else if (view === "design") { const [d, places] = await Promise.all([api(`/projects/${pid}/design`), api("/places")]); body = designView({ pid, can, openBoq: go("boq") }, d, places); }
  else if (view === "interior") body = interiorView({ pid, can, openBoq: go("boq"), openDesign: go("design") }, await api(`/projects/${pid}/interior`));
  else if (view === "safety") body = safetyView({ pid, can, openDesign: go("design"), openBoq: go("boq") }, await api(`/projects/${pid}/ratings`));
  else if (view === "schedule") body = scheduleView({ pid, can, openBoq: go("boq"), openSite: (t) => act(async () => { openSiteTab(t); view = "site"; await render(); }) }, await api(`/projects/${pid}/schedule`));
  else if (view === "site") body = siteView({ pid, can, openSchedule: go("schedule"), openMission: go("mission") }, await api(`/projects/${pid}/site?day=${siteDay(pid)}`));
  else if (view === "budget") body = budgetView({ pid, can, go }, await api(`/projects/${pid}/budget`));
  else if (view === "procure") body = procureView({ pid, can, me, openBoq: go("boq"), openSite: (t) => act(async () => { openSiteTab(t); view = "site"; await render(); }) }, await api(`/projects/${pid}/procure`));
  else if (view === "bills") body = billsView({ pid, can, me, go }, await Promise.all([api(`/projects/${pid}/bills`), api(`/projects/${pid}/handover`)]));
  else if (view === "assistant") body = assistantView({ pid, can, go }, await api(`/projects/${pid}/assistant`));
  else if (view === "audit") body = await log();
  else body = await mission();
  app.replaceChildren(h("div", { class: "shell" }, h("nav", { class: "rail", "aria-label": "Sections" }, h("div", { class: "brand" }, "SPINE"),
    VIEWS.map(([k, t]) => h("button", { class: view === k ? "on" : "", "aria-current": view === k ? "page" : null, onclick: go(k) }, t, k === "mission" && asks > 0 && h("span", { class: "count", "aria-label": `${asks} waiting for your decision` }, String(asks)))),
    h("div", { class: "foot" }, h("span", {}, `${me.name} · ${me.role.replace("_", " ")}`), h("button", { class: "small", onclick: act(async () => { await api("/auth/logout", "POST"); location.reload(); }) }, "Sign out"))),
    h("main", {}, h("div", { class: "top" }, h("h1", {}, VIEWS.find((v) => v[0] === view)[1]), h("span", { class: "sp" }), h("button", { class: "small", onclick: palette }, "Jump to… ⌘K"),
      projects.length > 0 && h("select", { "aria-label": "Project", onchange: act(async (e) => { pid = Number(e.target.value); await render(); }) }, projects.map((p) => h("option", { value: p.id, selected: p.id === pid }, p.name))), h("button", { disabled: !can("project.create"), onclick: newProject }, "New project")), body)));
  if (innerWidth <= 900) { const rail = app.querySelector(".rail"), on = rail.querySelector(".on"); if (on) rail.scrollLeft = on.offsetLeft - 60; }
}

async function mission() {
  const m = await api(`/projects/${pid}/mission`), holo = h("div", { class: "holo" }), pending = m.approvals.filter((a) => a.status === "pending");
  const building = m.drawing ? await progressPanel(pid, can, { tab: (t) => act(async () => { openTab(t); view = "boq"; await render(); }), page: (n) => act(async () => { n == null ? openTab("sheet") : openAt(n); view = "boq"; await render(); }) }) : null;
  if (!building) requestAnimationFrame(() => hologram(holo, m.stages));
  const label = { done: "Done", active: "In progress", ready: "Ready to start", later: "Not built yet" };
  const decide = (a, approve) => act(async () => { const reason = approve ? "" : await ask(a.requested_by === me.id ? "Why do you take it back?" : "Why do you reject it?"); if (reason === null) return; await api(`/approvals/${a.id}/decide`, "POST", { approve, reason }); toast(approve ? "Approved" : "Recorded"); await render(); });
  const waiting = pending.length > 0 && h("section", { class: "panel" }, h("h2", {}, "Waiting for a decision"), pending.map((a) => h("div", { class: "note" }, h("strong", {}, a.title), h("p", { class: "dim" }, `Asked by ${a.requester}, ${when(a.requested_at)}`), a.facts.length > 0 && h("ul", { class: "facts" }, a.facts.map((x) => h("li", {}, x))), a.payload.sample_lines > 0 && h("p", { class: "warn" }, `Includes ${a.payload.sample_lines} placeholder rate(s)`), (a.payload.problems || a.payload.open || []).length > 0 && h("ul", { class: "warn" }, (a.payload.problems || a.payload.open).map((x) => h("li", {}, x))), (a.payload.note || a.payload.reason) && h("p", { class: "dim" }, `Note: ${a.payload.note || a.payload.reason}`),
      a.requested_by === me.id ? h("div", { class: "row" }, h("span", { class: "dim" }, "Someone else must approve this."), h("button", { onclick: decide(a, false) }, "Withdraw")) : h("div", { class: "row" }, h("button", { class: "main", disabled: !can(a.action.split(":")[0]), onclick: decide(a, true) }, "Approve"), h("button", { disabled: !can(a.action.split(":")[0]), onclick: decide(a, false) }, "Reject")))));
  return h("div", { class: "grid" }, waiting, siteStrip(m), (m.total > 0 || m.money.budget) && moneyPanel(m.money, go), building, h("div", { class: "grid " + (building ? "" : "hero") }, !building && h("section", { class: "panel" }, h("h2", {}, m.project.name), holo, h("p", { class: "dim" }, "Add a drawing and it appears here in 3D.")),
    h("section", { class: "panel" }, h("span", { class: "dim" }, "BOQ total"), h("div", { class: "big", title: money(m.total) }, m.sample_lines ? rough(m.total) : money(m.total)), draft(m.money.draft), m.days_left > 0 && h("p", { class: "dim" }, `About ${m.days_left} working days left if each kind of work is done one after another. Overlapping work will take less.`),
      h("div", {}, m.stages.map((s) => h("div", { class: "stage" }, h("span", { class: "dot " + s.status }), h("div", {}, s.title, h("div", { class: "dim" }, s.detail)), h("span", { class: "dim" }, label[s.status])))))),
    h("div", { class: "grid two" }, h("section", { class: "panel" }, h("h2", {}, "Next for the BOQ"), m.blockers.length ? h("ul", {}, m.blockers.map((b) => h("li", {}, b))) : h("p", { class: "ok" }, m.signed && !m.signed.changed ? `Version ${m.signed.version} signed by ${m.signed.signed_by}` : "Ready for sign-off"), h("div", {}, h("button", { class: "main", onclick: go("boq") }, "Open Takeoff & BOQ"))),
    h("section", { class: "panel" }, h("h2", {}, "Recent activity"), eventTable(m.events))));
}
// The site today: schedule against progress, the daily report, late work and vendor alerts.
function siteStrip(m) {
  const t = m.times, s = m.site, at = (tab) => act(async () => { openSiteTab(tab); view = "site"; await render(); }), stat = (k, big, small, cls = "") => h("div", {}, h("span", { class: "dim" }, k), h("strong", { class: "statbig " + cls }, big), h("span", { class: "dim" }, small));
  if (!t.days) return null;
  return h("section", { class: "panel" }, h("div", { class: "row" }, h("h2", {}, "Today on site"), h("span", { class: "sp" }), h("button", { class: "small", onclick: go("schedule") }, "Schedule"), h("button", { class: "small main", onclick: at("today") }, s.today === "submitted" ? "Daily report" : "Fill the daily report")),
    h("div", { class: "stats" }, stat("Planned finish", nice(t.ends), t.ends ? `${t.days} working days` : "no start date yet"), t.forecast && stat("Likely finish", nice(t.forecast.ends), t.forecast.late > 0 ? `${t.forecast.late} working days late` : "on time", t.forecast.late > 0 ? "warn" : "ok"), stat("Work done", t.percent + "%", t.planned == null ? "by value" : `planned ${t.planned}%`), stat("Daily report", { submitted: "Submitted", draft: "Draft" }[s.today] || "Not started", s.workers ? `${s.workers} ${s.workers === 1 ? "person" : "people"} on site` : "today", s.today === "submitted" ? "ok" : "warn")),
    s.alerts.length > 0 && h("div", { class: "alarm" }, h("strong", { class: "warn" }, `▲ ${s.alerts.length} vendor alert${s.alerts.length > 1 ? "s" : ""}`), h("span", {}, s.alerts.slice(0, 3).map((a) => `${a.vendor} (${a.number})`).join(", ")), h("span", { class: "sp" }), h("button", { class: "small", onclick: at("alerts") }, "Open alerts")), s.late_orders > 0 && h("div", { class: "alarm" }, h("strong", { class: "warn" }, `▲ ${s.late_orders} order${s.late_orders > 1 ? "s" : ""} late`), h("span", { class: "sp" }), h("button", { class: "small", onclick: at("orders") }, "Open orders")),
    t.late.length > 0 && h("p", { class: "dim" }, "Behind plan: ", t.late.map((x) => `${x.name}, ${x.floor} (${x.percent}% of ${x.planned}%)`).join("; ")), s.photos.length > 0 && h("div", { class: "thumbs" }, s.photos.map((id) => h("a", { class: "thumb", href: src(pid, id), target: "_blank", rel: "noopener" }, h("img", { src: src(pid, id, true), alt: `Site photo ${id}`, loading: "lazy" })))));
}
const say = (p) => Object.entries(p).map(([k, v]) => `${k.replaceAll("_", " ")}: ${v}`).join(", ");
const eventTable = (events) => table(["When", "Who", "What", "Details"], events.map((e) => [when(e.created_at), e.actor, e.action.replaceAll(".", " ").replaceAll("_", " "), say(e.payload)]));

async function log() {
  const a = await api(`/projects/${pid}/audit`);
  return h("section", { class: "panel" }, h("p", { class: "note" + (a.chain.ok ? " good" : "") }, a.chain.ok ? `Log is intact: ${a.chain.events} events checked.` : `The log was altered at event ${a.chain.broken_at}.`), eventTable(a.events));
}

async function team() {
  const t = await api("/auth/team"), name = (r) => r.replace("_", " ");
  return h("div", { class: "grid two" }, h("section", { class: "panel" }, h("h2", {}, "People"), table(["Name", "Username", "Role"], t.team.map((u) => [u.name, u.username, name(u.role)]))),
    can("team.manage") && h("section", { class: "panel" }, h("h2", {}, "Add a person"), h("p", { class: "dim" }, "Sign-off needs a second person, so add an engineer."), h("form", { class: "grid", onsubmit: act(async (e) => { await api("/auth/team", "POST", Object.fromEntries(new FormData(e.target))); toast("Added"); await render(); }) },
      field("Name", { name: "name", required: true }), field("Username", { name: "username", required: true, minLength: 3, autocomplete: "off" }), field("Password (8 or more)", { name: "password", type: "password", required: true, minLength: 8, autocomplete: "new-password" }), select("Role", { name: "role", value: "engineer" }, t.roles.map((r) => [r, name(r)])), h("button", { class: "main" }, "Add"))));
}

function palette() {
  if (!me || document.querySelector("dialog")) return;
  const all = [...VIEWS.map(([k, t]) => [t, go(k)]), ...projects.map((p) => ["Project: " + p.name, act(async () => { pid = p.id; await render(); })])], list = h("div", { class: "palette" });
  const show = (q) => list.replaceChildren(...all.filter(([t]) => t.toLowerCase().includes(q.toLowerCase())).slice(0, 12).map(([t, run]) => h("button", { type: "button", onclick: () => { d.close(); run(); } }, t)));
  const d = dialog("Jump to", h("form", { onsubmit: (e) => { e.preventDefault(); list.firstChild?.click(); } }, h("input", { "aria-label": "Search", autofocus: true, placeholder: "Type a section or project", oninput: (e) => show(e.target.value) })), list);
  show("");
}
addEventListener("keydown", (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette(); } });
act(start)();
