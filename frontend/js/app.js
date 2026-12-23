import { act, api, dialog, field, h, money, select, table, toast, when } from "./ui.js";
import { boqView } from "./boq.js";
import { designView } from "./design.js";
import { hologram } from "./holo.js";
import { progressPanel } from "./progress.js";

const app = document.getElementById("app");
let me, allowed, projects = [], catalog = [], pid = Number(localStorage.getItem("project")) || null, view = "mission";
const can = (p) => allowed.includes(p);
const VIEWS = [["mission", "Mission Control"], ["design", "Design"], ["boq", "Takeoff & BOQ"], ["audit", "Audit log"], ["team", "Team"]];
const LATER = ["Schedule", "Safety & Carbon", "Procurement", "Site", "Bills & Handover", "Assistant"];

async function start() {
  const s = await api("/auth/status");
  if (!s.user) return gate(s.needs_setup);
  me = s.user; allowed = s.can;
  [projects, catalog] = await Promise.all([api("/projects"), api("/catalog")]);
  if (!projects.some((p) => p.id === pid)) pid = projects[0]?.id ?? null;
  await render();
}

function gate(first) {
  const f = first ? [field("Your name", { name: "name", required: true, autocomplete: "name" })] : [];
  app.replaceChildren(h("div", { class: "login" }, h("section", { class: "panel" }, h("div", { class: "brand" }, "SPINE"), h("h1", {}, first ? "Create the owner account" : "Sign in"),
    first && h("p", { class: "dim" }, "Accounts are stored only on this Mac. There is no password reset, so keep it safe."),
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
  let body;
  if (view === "team") body = await team();
  else if (!pid) body = h("section", { class: "panel" }, h("h1", {}, "No projects yet"), h("p", { class: "dim" }, "Create one to begin."), h("div", {}, h("button", { class: "main", disabled: !can("project.create"), onclick: newProject }, "Create a project")));
  else if (view === "boq") body = boqView({ pid, catalog, can }, await api(`/projects/${pid}/boq`));
  else if (view === "design") { const [d, places] = await Promise.all([api(`/projects/${pid}/design`), api("/places")]); body = designView({ pid, can, openBoq: go("boq") }, d, places); }
  else if (view === "audit") body = await log();
  else body = await mission();
  app.replaceChildren(h("div", { class: "shell" }, h("nav", { class: "rail", "aria-label": "Sections" }, h("div", { class: "brand" }, "SPINE"),
    VIEWS.map(([k, t]) => h("button", { class: view === k ? "on" : "", "aria-current": view === k ? "page" : null, onclick: go(k) }, t)), LATER.map((t) => h("button", { disabled: true, title: "Not built yet" }, t, h("small", {}, "later"))),
    h("div", { class: "foot" }, h("span", {}, `${me.name} · ${me.role.replace("_", " ")}`), h("button", { class: "small", onclick: act(async () => { await api("/auth/logout", "POST"); location.reload(); }) }, "Sign out"))),
    h("main", {}, h("div", { class: "top" }, h("h1", {}, VIEWS.find((v) => v[0] === view)[1]), h("span", { class: "sp" }), h("button", { class: "small", onclick: palette }, "Jump to… ⌘K"),
      projects.length > 0 && h("select", { "aria-label": "Project", onchange: act(async (e) => { pid = Number(e.target.value); await render(); }) }, projects.map((p) => h("option", { value: p.id, selected: p.id === pid }, p.name))), h("button", { disabled: !can("project.create"), onclick: newProject }, "New project")), body)));
}

async function mission() {
  const m = await api(`/projects/${pid}/mission`), holo = h("div", { class: "holo" }), pending = m.approvals.filter((a) => a.status === "pending");
  const building = m.drawing ? await progressPanel(pid, can, go("boq")) : null;
  if (!building) requestAnimationFrame(() => hologram(holo, m.stages));
  const label = { done: "Done", active: "In progress", ready: "Ready to start", later: "Not built yet" };
  const decide = (a, approve) => act(async () => { const reason = approve ? "" : prompt("Reason?"); if (reason === null) return; await api(`/approvals/${a.id}/decide`, "POST", { approve, reason }); toast(approve ? "Approved" : "Recorded"); await render(); });
  return h("div", { class: "grid" }, building, h("div", { class: "grid " + (building ? "" : "hero") }, !building && h("section", { class: "panel" }, h("h2", {}, m.project.name), holo, h("p", { class: "dim" }, "Add a drawing and it appears here in 3D.")),
    h("section", { class: "panel" }, h("span", { class: "dim" }, "BOQ total"), h("div", { class: "big" }, money(m.total)), m.sample_lines > 0 && h("p", { class: "note" }, `${m.sample_lines} line(s) use placeholder rates. Not a real estimate yet.`), m.days_left > 0 && h("p", { class: "dim" }, `About ${m.days_left} working days left if each kind of work is done one after another. Overlapping work will take less.`),
      h("div", {}, m.stages.map((s) => h("div", { class: "stage" }, h("span", { class: "dot " + s.status }), h("div", {}, s.title, h("div", { class: "dim" }, s.detail)), h("span", { class: "dim" }, label[s.status])))))),
    h("div", { class: "grid two" }, h("section", { class: "panel" }, h("h2", {}, "Waiting for a decision"), pending.length ? pending.map((a) => h("div", { class: "note" }, h("strong", {}, a.title), h("p", { class: "dim" }, `Asked by ${a.requester}, ${when(a.requested_at)}`), a.payload.sample_lines > 0 && h("p", { class: "warn" }, `Includes ${a.payload.sample_lines} placeholder rate(s)`),
      a.requested_by === me.id ? h("div", { class: "row" }, h("span", { class: "dim" }, "Someone else must approve this."), h("button", { onclick: decide(a, false) }, "Withdraw")) : h("div", { class: "row" }, h("button", { class: "main", disabled: !can(a.action), onclick: decide(a, true) }, "Approve"), h("button", { disabled: !can(a.action), onclick: decide(a, false) }, "Reject")))) : h("p", { class: "dim" }, "Nothing waiting."),
      h("h2", {}, "Next for the BOQ"), m.blockers.length ? h("ul", {}, m.blockers.map((b) => h("li", {}, b))) : h("p", { class: "ok" }, m.signed && !m.signed.changed ? `Version ${m.signed.version} signed by ${m.signed.signed_by}` : "Ready for sign-off"), h("div", {}, h("button", { class: "main", onclick: go("boq") }, "Open Takeoff & BOQ"))),
    h("section", { class: "panel" }, h("h2", {}, "Recent activity"), eventTable(m.events))));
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
