// Assistant: questions answered from this project's own records and papers, always with the source.
import { act, api, fill, h, toast } from "./ui.js";
import { addPaper, fileButton } from "./bills.js";

const talks = new Map(); // project -> what was said, until the page is closed
const TRY = ["What is the total cost?", "Which work is late?", "How much cement do we still need to buy?", "What is still open before handover?", "How long should concrete be cured?"];
const VIEW = { mission: "Mission Control", boq: "Takeoff & BOQ", budget: "Budget", schedule: "Schedule", site: "Site", procure: "Procurement", bills: "Bills & Handover", safety: "Safety & Carbon", design: "Design" };

export function assistantView({ pid, can, go }, first) {
  let v = first; const talk = talks.get(pid) || talks.set(pid, []).get(pid), list = h("div", { class: "talk", role: "log" }), papers = h("section", { class: "panel" });
  const input = h("input", { "aria-label": "Your question", maxLength: 500, placeholder: "Ask in English, Hindi or Hinglish", style: "flex:1;min-width:200px" });
  const source = (s, n, used) => h("details", { class: "source" + (used ? " used" : "") }, h("summary", {}, `${n}. ${s.title}`), h("p", {}, s.text), s.paper ? h("a", { href: `/api/projects/${pid}/papers/${s.paper}/file#page=${s.page}`, target: "_blank", rel: "noopener" }, "Open the paper") : s.go && h("button", { class: "small", onclick: go(s.go) }, `Open ${VIEW[s.go] || s.go}`));
  const show = () => { fill(list, talk.length ? talk.map((t) => h("div", { class: "grid tight" }, h("div", { class: "msg me" }, t.q), !t.r ? h("div", { class: "msg dim" }, "Looking through the project…") : t.r.error ? h("div", { class: "msg badt" }, t.r.error) : h("div", { class: "msg" }, t.r.answer && h("p", {}, t.r.answer), t.r.why && h("p", { class: "note" }, t.r.why), t.r.sources.map((s, i) => [s, i + 1]).filter(([, n]) => !t.r.answer || t.r.used.includes(n)).map(([s, n]) => source(s, n, t.r.used.includes(n)))))) : h("p", { class: "dim" }, "Ask about cost, dates, material, orders, bills, daily reports, or anything written in your papers."));
    list.lastElementChild?.scrollIntoView({ block: "nearest" }); };
  const ask = async (q) => { if (q.trim().length < 2) return; const t = { q: q.trim(), r: null }; talk.push(t); input.value = ""; show(); try { t.r = await api(`/projects/${pid}/assistant`, "POST", { question: t.q }); } catch (e) { t.r = { error: e.message }; } show(); };
  function side() {
    fill(papers, h("h2", {}, "Papers it can read"), v.papers.length ? v.papers.map((p) => h("div", { class: "row" }, h("a", { href: `/api/projects/${pid}/papers/${p.id}/file`, target: "_blank", rel: "noopener" }, p.name), h("span", { class: "dim" }, `${p.pages} page${p.pages === 1 ? "" : "s"}${p.unread ? `, ${p.unread} not readable` : ""}`))) : h("p", { class: "dim" }, "No papers yet. Add the contract, specification or test reports."),
      can("document.edit") && h("div", {}, fileButton("Add a paper", ".pdf,.jpg,.jpeg,.png,.txt,.md", async (f) => { try { toast("Reading the file…"); await addPaper(pid, f, "contract"); v = await api(`/projects/${pid}/assistant`); side(); } catch (e) { toast(e.message, true); } })), h("p", { class: "dim" }, `Everything stays on this Mac. The AI (${v.model}) only puts the found records into words. If its answer has a number that is not in them, you see the records instead. It changes nothing.`));
  }
  show(); side();
  return h("div", { class: "grid side" }, h("section", { class: "panel" }, h("h2", {}, "Ask about this project"), list, h("form", { class: "row", onsubmit: act(async () => ask(input.value)) }, input, h("button", { class: "main" }, "Ask")), h("div", { class: "row" }, TRY.map((q) => h("button", { class: "small", onclick: act(async () => ask(q)) }, q)))), papers);
}
