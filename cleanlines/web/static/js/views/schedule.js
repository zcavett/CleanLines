// Who does what, and when. The same chart is used twice: across all jobs (the Schedule page) and
// for one job (its Schedule tab). What counts as a problem is decided by services/schedule.py.

import { act } from "../actions.js";
import { api } from "../api.js";
import { PREFERENCES, contactButtons } from "../contact.js";
import { addDays, button, card, dateRange, daysBetween, dollars, el, empty, link, money, pill, showMessage, table, today, words } from "../dom.js";
import { confirmAction, openDialog, openForm, select } from "../forms.js";
import { refresh } from "../main.js";
import { picker } from "../picker.js";
import { timeline } from "../timeline.js";

const who = (item) => item.subcontractor?.name ?? (item.work.own_crew ? "Our crew" : "Needs a sub");
const urlOf = ({ work }) => `/jobs/${work.job_id}/work-packages/${work.id}`;

// The Monday on or before a day. getUTCDay() counts Sunday as 0.
const monday = (date) => addDays(date, -((new Date(`${date}T00:00Z`).getUTCDay() + 6) % 7));

// Kept outside the functions so that the page looks the same when you come back to it.
const shown = { lanes: "subs", compact: false, start: null, allProblems: false, scroll: {} };
const scrollOfJob = new Map();  // the same for each job's chart, by job id

export async function schedulePage(view) {
  const [items, subs, jobs] = await Promise.all(["/schedule", "/subcontractors", "/jobs"].map((path) => api.get(path)));
  const openJobs = jobs.filter((job) => !["closed", "lost"].includes(job.status));
  shown.start ??= monday(today());
  const toolbar = el("div", { className: "toolbar" });
  const chart = el("section", { className: "card" });

  const choice = (options, current, choose) => el("div", { className: "segments layouts keep" }, options.map(([value, label]) => {
    const segment = button(label, () => { choose(value); draw(); }, "segment");
    segment.setAttribute("aria-pressed", value === current);
    return segment;
  }));
  const move = (days) => { 
    shown.start = days ? addDays(shown.start, days) : monday(today());
    shown.scroll = {};
    draw();
  };

  function draw() {
    const weeks = shown.compact ? 8 : 4;
    const end = addDays(shown.start, weeks * 7 - 1);
    const earlier = button("‹", () => move(-7), "secondary");
    const later = button("›", () => move(7), "secondary");
    earlier.ariaLabel = "One week earlier";
    later.ariaLabel = "One week later";
    toolbar.replaceChildren(
      choice([["subs", "By sub"], ["jobs", "By job"]], shown.lanes, (value) => (shown.lanes = value)),
      el("div", { className: "actions" },
        earlier, button("Today", () => move(0)), later,
        choice([[false, "Day by day"], [true, "8 weeks"]], shown.compact, (value) => (shown.compact = value))));

    const visible = items.filter(({ work }) => work.start_on && work.start_on <= end && work.end_on >= shown.start);
    const lanes = shown.lanes === "subs" ? lanesBySub(visible) : lanesByJob(visible);
    const busy = new Set(visible.map((item) => item.subcontractor?.id));
    const free = subs.filter((sub) => !busy.has(sub.id));
    chart.replaceChildren(
      lanes.length ? chartOf(lanes, shown.start, weeks, shown.lanes === "subs" ? byJobName : byWho, subs, shown)
        : empty("No work planned in these weeks."),
      legend(),
      shown.compact ? el("p", { className: "hint free wide-only" }, "Point at a bar to see what it is, or click to open it.") : "",
      free.length ? el("p", { className: "hint free" }, "Free in these weeks: ",
        free.map((sub, index) => [index ? ", " : "", link(sub.name, `#/subs/${sub.id}`), sub.trade ? ` (${sub.trade.toLowerCase()})` : ""])) : "");
  }

  const problems = items.filter((item) => item.warnings.length);
  const undated = items.filter(({ work }) => !work.start_on && work.status !== "done");
  view.append(
    el("div", { className: "page-head" }, el("h1", {}, "Schedule"),
      openJobs.length ? button("Add work", () => editWork({ subs, jobs: openJobs }), "") : null),
    problems.length ? problemsCard(problems, subs) : "",
    toolbar, chart,
    undated.length ? card("No dates yet", null, rows(undated, subs, (item) => [item.job_name, who(item)])) : "");
  draw();
}

// The Schedule tab of a job.
export async function scheduleTab(body, job) {
  const [items, subs] = await Promise.all([api.get(`/schedule?job_id=${job.id}`), api.get("/subcontractors")]);
  const add = button("Add work", () => editWork({ subs, job }), "");
  if (!items.length) {
    body.append(card("Who does what", add,
      empty("Split the job into parts, such as demolition, plumbing and tile. Give each to a sub or your own crew, with dates and a price.")));
    return;
  }
  const dated = items.filter(({ work }) => work.start_on);
  if (dated.length) {
    const start = monday(dated[0].work.start_on);  // the API sorts by date
    const end = dated.map(({ work }) => work.end_on).sort().at(-1);
    if (!scrollOfJob.has(job.id)) scrollOfJob.set(job.id, {});
    const weeks = Math.max(2, Math.ceil((daysBetween(start, end) + 1) / 7));
    body.append(card("Who does what", add, chartOf(lanesBySub(dated), start, weeks, (item) => [item.work.title, item.work.agreed_price === null ? "" : dollars(item.work.agreed_price)], subs, { scroll: scrollOfJob.get(job.id) }), legend()));
  }
  body.append(card("Work packages", dated.length ? null : add, table(
    [["Work"], ["Who"], ["Dates"], ["Status"], ["Price", "num"], ["Left to pay", "num"]],
    items.map((item) => [
      el("div", {}, button(item.work.title, () => openWork(item, subs), "as-link"), warningsOf(item)),
      item.subcontractor ? link(item.subcontractor.name, `#/subs/${item.subcontractor.id}`) : who(item),
      item.work.start_on ? dateRange(item.work.start_on, item.work.end_on) : "Not set",
      pill(item.work.status),
      item.work.agreed_price === null ? "" : money(item.work.agreed_price),
      item.work.agreed_price === null || !item.subcontractor ? "" : money(item.work.left_to_pay)]))));
}

const byJobName = (item) => [item.job_name, item.work.title];
const byWho = (item) => [item.work.title, who(item)];

function chartOf(lanes, start, weeks, text, subs, { compact, scroll }) {
  return timeline({ lanes, start, weeks, text, compact, scroll, onOpen: (item) => openWork(item, subs), onMove: moveWork });
}

// Work nobody has been found for comes first, then our own crew, then the subs by name.
function lanesBySub(items) {
  const lanes = [
    { label: "Needs a sub", className: "open-lane", items: items.filter((item) => !item.subcontractor && !item.work.own_crew) },
    { label: "Our crew", items: items.filter((item) => item.work.own_crew) },
  ];
  const subs = new Map(items.filter((item) => item.subcontractor).map((item) => [item.subcontractor.id, item.subcontractor]));
  for (const sub of [...subs.values()].sort((a, b) => a.name.localeCompare(b.name))) {
    lanes.push({ label: sub.name, detail: sub.trade, href: `#/subs/${sub.id}`, items: items.filter((item) => item.subcontractor?.id === sub.id) });
  }
  return lanes.filter((lane) => lane.items.length);
}

function lanesByJob(items) {
  const names = new Map(items.map((item) => [item.job_id, item.job_name]));
  return [...names].sort((a, b) => a[1].localeCompare(b[1])).map(([id, name]) => {
    const own = items.filter((item) => item.job_id === id);
    return { label: name, detail: words(own[0].job_status), href: `#/jobs/${id}/schedule`, items: own };
  });
}

function legend() {
  return el("div", { className: "legend" }, [["confirmed", "Confirmed"], ["asked", "Asked"], ["planned", "Not asked yet"],
    ["crew", "Our crew"], ["done", "Done"], ["planned warn", "Needs attention"]]
    .map(([className, label]) => el("span", {}, el("i", { className: `work-bar ${className}` }), label)));
}

function warningsOf(item) {
  return item.warnings.map((warning) => el("div", { className: `warning ${warning.kind}` }, warning.text));
}

function problemsCard(problems, subs) {
  const visible = shown.allProblems ? problems : problems.slice(0, 4);
  const more = problems.length > 4
    ? button(shown.allProblems ? "Show fewer" : `Show all ${problems.length}`, () => { shown.allProblems = !shown.allProblems; refresh(); }, "plain") : null;
  return card("Needs attention", more, rows(visible, subs, (item) => [item.job_name, who(item)]));
}

function rows(items, subs, details) {
  return el("ul", { className: "work-rows" }, items.map((item) => el("li", {},
    el("div", {}, button(item.work.title, () => openWork(item, subs), "as-link"),
      el("span", { className: "hint" }, ` ${details(item).join(" · ")}`)),
    el("div", {}, warningsOf(item)))));
}

// ---------------------------------------------------------------------------
// One work package
// ---------------------------------------------------------------------------

async function moveWork(item, days) {
  const { work } = item;
  const start_on = addDays(work.start_on, days);
  const end_on = addDays(work.end_on, days);
  const asked = ["asked", "confirmed"].includes(work.status);
  if (asked && !(await confirmAction(`Move ${work.title} to ${dateRange(start_on, end_on)}?`,
    `${who(item)} ${work.status === "confirmed" ? "confirmed" : "was asked about"} ${dateRange(work.start_on, work.end_on)}, so you will need to ask again.`, "Move it", ""))) return;
  await act(() => api.patch(urlOf(item), { start_on, end_on }), `${work.title} moved to ${dateRange(start_on, end_on)}`);
}

// What to send the subcontractor. See contact.js for how it gets there.
function requestText({ work, subcontractor, ...item }) {
  const place = [item.job_street, item.job_city].filter(Boolean).join(", ");
  return [
    `Hi ${subcontractor.contact_name || subcontractor.name}, are you available for this?`, "",
    `${work.title}${place ? `, ${place}` : ""}`,
    work.start_on ? `Dates: ${dateRange(work.start_on, work.end_on)}` : null,
    work.scope ? `Scope: ${work.scope}` : null,
    work.agreed_price !== null ? `Price: ${money(work.agreed_price)}` : null,
    "", "Please reply yes or no.",
  ].filter((line) => line !== null).join("\n");
}

function openWork(item, subs) {
  const { work, subcontractor } = item;
  const url = urlOf(item);
  const then = (action, message) => async () => { dialog.close(); await act(action, message); };
  const setStatus = (status, message) => then(() => api.patch(url, { status }), message);
  const fact = (label, value) => (value ? [el("dt", {}, label), el("dd", {}, value)] : null);
  const waiting = subcontractor && ["planned", "asked"].includes(work.status);

  // Every status, not only the next one, so a wrong click can be put right. Nobody has to be asked
  // or to confirm when our own crew does the work.
  const statuses = subcontractor ? ["planned", "asked", "confirmed", "done"]
    : work.own_crew || work.status === "done" ? ["planned", "done"] : [];
  const statusChips = statuses.map((status) => {
    const isCurrent = status === work.status;
    const chip = button(words(status), isCurrent ? () => {} : setStatus(status, `${work.title} set to ${words(status).toLowerCase()}`), "chip");
    chip.setAttribute("aria-pressed", isCurrent);
    return chip;
  });

  const remove = async () => {
    dialog.close();
    if (await confirmAction(`Delete "${work.title}"?`)) await act(() => api.delete(url), "Work deleted");
  };
  const payments = work.payments.map((payment) => el("div", {}, `${money(payment.amount)} on ${dateRange(payment.spent_on, payment.spent_on)}`));

  const dialog = openDialog([
    el("div", { className: "work-head" }, el("h2", {}, work.title), pill(work.status)),
    el("p", {}, link(item.job_name, `#/jobs/${item.job_id}/schedule`), el("span", { className: "hint" }, ` · ${who(item)}`)),
    warningsOf(item),
    work.scope ? el("p", { className: "prose scope" }, work.scope) : null,
    el("dl", {},
      fact("Dates", work.start_on ? dateRange(work.start_on, work.end_on) : "Not set"),
      fact("Phone", subcontractor?.phone && link(subcontractor.phone, `tel:${subcontractor.phone}`)),
      fact("Price", work.agreed_price !== null && money(work.agreed_price)),
      fact("Paid", payments.length && payments),
      subcontractor && work.agreed_price !== null ? fact("Left to pay", money(work.left_to_pay)) : null),
    waiting ? el("div", { className: "ask" },
      el("h3", {}, work.status === "asked" ? "Waiting for an answer" : `Ask ${subcontractor.name}`),
      el("div", { className: "actions" },
        contactButtons(subcontractor, { message: requestText(item), subject: work.title }),
        work.status === "planned" ? button("Mark as asked", setStatus("asked", "Marked as asked")) : null,
        button("They said yes", setStatus("confirmed", `${subcontractor.name} confirmed`), ""),
        work.status === "asked" ? button("They said no", then(() => api.post(`${url}/decline`), "Taken off this work. Choose somebody else")) : null)) : null,
    statuses.length ? el("div", { className: "work-status" },
      el("span", { className: "hint" }, "Change status"), el("div", { className: "chips" }, statusChips)) : null,
    el("div", { className: "form-buttons" },
      work.payments.length ? null : button("Delete", remove, "plain"),
      button("Close", () => dialog.close(), "plain"),
      button("Edit", () => { dialog.close(); editWork({ subs, item }); }),
      subcontractor && Number(work.left_to_pay) > 0 ? button("Record payment", () => { dialog.close(); payFor(item); }) : null,
      work.status !== "done" && (work.own_crew || work.status === "confirmed") ? button("Mark done", setStatus("done", `${work.title} is done`), "") : null),
  ]);
}

function payFor(item) {
  openForm({
    title: `Pay ${item.subcontractor.name}`,
    intro: `${money(item.work.left_to_pay)} is left for ${item.work.title}. This records a payment you made; it does not send money.`,
    fields: [
      { name: "amount", label: "Amount", type: "decimal", half: true, required: true, value: item.work.left_to_pay },
      { name: "spent_on", label: "Paid on", type: "date", half: true, required: true, value: today() },
    ],
    submit: "Record payment",
    save: async (values) => {
      await api.post(`${urlOf(item)}/payments`, values);
      await refresh();
      showMessage("Payment recorded as a job expense");
    },
  });
}

// Pass job to add work to that job, jobs to let the user choose one, or item to edit.
function editWork({ subs, job = null, jobs = null, item = null }) {
  const work = item?.work ?? {};
  const jobPicker = jobs && picker({
    label: "Job", placeholder: "Type to search",
    items: jobs.map(({ id, name, street }) => ({ id, label: name, detail: street ?? "" })),
  });
  const newSub = el("div", { className: "fields", hidden: true },
    el("label", { className: "half" }, "Their trade", el("input", { name: "new_trade", placeholder: "Plumbing" })),
    el("label", { className: "half" }, "Their phone", el("input", { name: "new_phone", type: "tel" })),
    el("label", { className: "half" }, "Their email", el("input", { name: "new_email", type: "email" })),
    el("label", { className: "half" }, "They prefer", select("new_prefers", PREFERENCES)));
  const whoPicker = picker({
    label: "Who does it", placeholder: "Type a name",
    items: [
      { id: "nobody", label: "Not decided yet" }, { id: "crew", label: "Our crew" },
      ...subs.map((sub) => ({ id: sub.id, label: sub.name, detail: sub.trade })),
    ],
    value: work.subcontractor_id ?? (work.own_crew ? "crew" : "nobody"),
    newLabel: (text) => (text ? `Add "${text}" as a new sub` : "Add a new sub"),
    onChange: ({ isNew }) => (newSub.hidden = !isNew),
  });

  // If the sub saves but the work is refused, saving again must not add the sub twice.
  let created = null;
  async function saveSub(name) {
    const typed = (field) => newSub.querySelector(`[name=${field}]`).value.trim();
    const body = { name, trade: typed("new_trade"), phone: typed("new_phone") || null, email: typed("new_email") || null,
      preferred_contact: typed("new_prefers") || null };
    created = created ? await api.put(`/subcontractors/${created.id}`, body) : await api.post("/subcontractors", body);
    return created.id;
  }

  openForm({
    title: item ? `Edit ${work.title}` : "Add work",
    before: [jobPicker?.node, whoPicker.node, newSub],
    fields: [
      { name: "title", label: "Work", required: true, value: work.title, placeholder: "Plumbing rough-in" },
      { name: "scope", label: "Scope", type: "textarea", value: work.scope, placeholder: "What is included, and what is not",
        hint: "Goes into the message to the sub" },
      { name: "start_on", label: "First day", type: "date", half: true, value: work.start_on },
      { name: "end_on", label: "Last day", type: "date", half: true, value: work.end_on },
      { name: "agreed_price", label: "Their price to you", type: "decimal", half: true, value: work.agreed_price,
        hint: "The customer never sees this" },
    ],
    save: async (values) => {
      const choice = whoPicker.read();
      const body = {
        ...values, scope: values.scope ?? "", own_crew: choice.id === "crew",
        subcontractor_id: choice.isNew ? await saveSub(choice.text) : ["crew", "nobody"].includes(choice.id) ? null : choice.id,
      };
      if (item) await api.patch(urlOf(item), body);
      else await api.post(`/jobs/${job?.id ?? jobPicker.read().id}/work-packages`, body);
      await refresh();
    },
  });
}
