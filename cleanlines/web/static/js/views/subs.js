// The subcontractors we hire, and the work each one has had.

import { act } from "../actions.js";
import { api } from "../api.js";
import { PREFERENCES, contactButtons, preference } from "../contact.js";
import { button, card, dateRange, day, el, empty, link, money, pill, showError, table, today } from "../dom.js";
import { confirmAction, openForm } from "../forms.js";
import { refresh } from "../main.js";

function editSub(sub = null) {
  const value = sub ?? {};
  openForm({
    title: sub ? `Edit ${sub.name}` : "New subcontractor",
    fields: [
      { name: "name", label: "Company", required: true, value: value.name },
      { name: "trade", label: "Trade", half: true, value: value.trade, placeholder: "Plumbing" },
      { name: "contact_name", label: "Contact", half: true, value: value.contact_name },
      { name: "phone", label: "Phone", type: "tel", half: true, value: value.phone },
      { name: "email", label: "Email", type: "email", half: true, value: value.email },
      { name: "preferred_contact", label: "Prefers", half: true, value: value.preferred_contact, options: PREFERENCES },
      { name: "insurance_expires_on", label: "Insurance runs out", type: "date", half: true, value: value.insurance_expires_on },
      { name: "license_number", label: "License number", half: true, value: value.license_number },
      { name: "w9_on_file", label: "W-9 tax form", half: true, value: value.w9_on_file ? "true" : "false", options: [["false", "Not yet"], ["true", "On file"]] },
      { name: "notes", label: "Notes", type: "textarea", value: value.notes },
    ],
    save: async (values) => {
      const body = { ...values, trade: values.trade ?? "", notes: values.notes ?? "", w9_on_file: values.w9_on_file === "true" };
      const saved = sub ? await api.put(`/subcontractors/${sub.id}`, body) : await api.post("/subcontractors", body);
      if (sub) await refresh();
      else location.hash = `#/subs/${saved.id}`;
    },
  });
}

function insurance(sub) {
  if (!sub.insurance_expires_on) return el("span", { className: "bad" }, "None on file");
  if (sub.insurance_expires_on < today()) return el("span", { className: "bad" }, `Ran out ${day(sub.insurance_expires_on)}`);
  return `Until ${day(sub.insurance_expires_on)}`;
}

export async function subsPage(view) {
  const list = el("div", {});
  async function draw(search = "") {
    const subs = await api.get(`/subcontractors?search=${encodeURIComponent(search)}`);
    list.replaceChildren(subs.length
      ? table([["Company"], ["Trade"], ["Phone"], ["Prefers"], ["Insurance"], ["W-9"]], subs.map((sub) => [
        link(sub.name, `#/subs/${sub.id}`), sub.trade, sub.phone ? link(sub.phone, `tel:${sub.phone}`) : "",
        preference(sub), insurance(sub), sub.w9_on_file ? "On file" : el("span", { className: "bad" }, "Missing")]))
      : empty(search ? "No subcontractors match that." : "No subcontractors yet. Add the plumber you always call."));
  }
  const search = el("input", { type: "search", placeholder: "Search name or trade", ariaLabel: "Search subcontractors" });
  search.oninput = () => {
    clearTimeout(search.timer);
    search.timer = setTimeout(() => draw(search.value.trim()).catch(showError), 250);
  };
  view.append(
    el("div", { className: "page-head" }, el("h1", {}, "Subcontractors"), search, button("New sub", () => editSub(), "")),
    el("section", { className: "card" }, list));
  await draw();
}

export async function subPage(view, id) {
  const [sub, items] = await Promise.all([api.get(`/subcontractors/${id}`), api.get(`/schedule?subcontractor_id=${id}`)]);
  const remove = async () => {
    if (!(await confirmAction(`Delete ${sub.name}?`))) return;
    await act(async () => { await api.delete(`/subcontractors/${id}`); location.hash = "#/subs"; }, "Subcontractor deleted");
  };
  const fact = (label, value) => (value ? [el("dt", {}, label), el("dd", {}, value)] : null);
  view.append(
    link("Subcontractors", "#/subs", "back"),
    el("div", { className: "job-head" },
      el("div", { className: "job-title" }, el("h1", {}, sub.name), sub.trade ? el("p", { className: "hint" }, sub.trade) : null),
      el("div", { className: "actions" },
        contactButtons(sub),
        button("Edit", () => editSub(sub)), items.length ? null : button("Delete", remove, "danger"))),
    el("div", { className: "sub-page" },
      card("Work", null, items.length
        ? table([["Work"], ["Job"], ["Dates"], ["Status"], ["Price", "num"], ["Left to pay", "num"]], items.map(({ work, ...item }) => [
          el("div", {}, work.title, item.warnings.map((warning) => el("div", { className: `warning ${warning.kind}` }, warning.text))),
          link(item.job_name, `#/jobs/${item.job_id}/schedule`),
          work.start_on ? dateRange(work.start_on, work.end_on) : "Not set", pill(work.status),
          work.agreed_price === null ? "" : money(work.agreed_price), work.agreed_price === null ? "" : money(work.left_to_pay)]))
        : empty("No work yet. Add some from a job's Schedule tab.")),
      card("Details", null, el("dl", {},
        fact("Insurance", insurance(sub)),
        fact("W-9", sub.w9_on_file ? "On file" : el("span", { className: "bad" }, "Missing")),
        fact("License", sub.license_number), fact("Contact", sub.contact_name),
        fact("Phone", sub.phone), fact("Email", sub.email && link(sub.email, `mailto:${sub.email}`)),
        fact("Prefers", preference(sub)), fact("Notes", sub.notes)))));
}
