// One job: the hub that its photos, money, tasks and history hang off.

import { act } from "../actions.js";
import { api } from "../api.js";
import { contactButtons } from "../contact.js";
import { address, button, card, day, el, empty, link, mapLink, moment, money, showError, table, today, words } from "../dom.js";
import { confirmAction, openForm } from "../forms.js";
import { refresh } from "../main.js";
import { changeOrdersCard, estimatesCard, invoicesCard } from "./documents.js";
import { STAGES, cover, jobFields, moveJob } from "./jobs.js";
import { photosTab } from "./photos.js";
import { scheduleTab } from "./schedule.js";

const TABS = { overview: overviewTab, photos: photosTab, schedule: scheduleTab, money: moneyTab, tasks: tasksTab, history: historyTab };

export async function jobPage(view, id, tabName = "overview") {
  const job = await api.get(`/jobs/${id}`);
  const [customer, step, photos] = await Promise.all([
    api.get(`/customers/${job.customer_id}`), api.get(`/jobs/${id}/next-step`), api.get(`/jobs/${id}/photos`)]);
  const place = address(job) || address(customer);

  const body = el("div", {});
  view.append(
    link("Jobs", "#/jobs", "back"),
    el("div", { className: "job-head" },
      cover(photos[0]?.urls.thumb, job.name),
      el("div", { className: "job-title" },
        el("h1", {}, job.name),
        el("p", {}, link(customer.name, `#/customers/${customer.id}`), place ? el("span", { className: "hint" }, ` · ${place}`) : null)),
      el("div", { className: "actions" },
        contactButtons({ ...customer, phone: customer.phones[0] })[0],  // the preferred one; the rest are on the customer's page
        place ? directions(place) : null,
        button("Edit", () => editJob(job)))),
    stages(job),
    step.text ? el("div", { className: `next-step ${step.urgency}` },
      el("div", {}, el("small", {}, { late: "Late", to_do: "Next step", waiting: "Waiting" }[step.urgency]), el("strong", {}, step.text)),
      nextStepButton(job, step, tabName)) : null,
    el("div", { className: "tabs" }, Object.keys(TABS).map((name) => {
      const count = { photos: photos.length, tasks: job.tasks.filter((task) => !task.done).length }[name];
      const tab = el("a", { href: `#/jobs/${id}/${name}` }, words(name), count ? el("b", {}, count) : null);
      if (name === tabName) tab.setAttribute("aria-current", "page");
      return tab;
    })),
    body);
  await (TABS[tabName] ?? overviewTab)(body, job, customer, photos);
}

function directions(place) {
  const node = mapLink(place);
  node.className = "button secondary";
  node.textContent = "Directions";
  return node;
}

function editJob(job) {
  openForm({
    title: "Edit job",
    fields: jobFields(job),
    save: async (values) => {
      await api.patch(`/jobs/${job.id}`, { ...values, description: values.description ?? "" });
      await refresh();
    },
  });
}

// The banner's button goes where the work is. Dates and closing are done right from the banner.
function nextStepButton(job, step, tabName) {
  if (step.tab !== "overview") {
    const label = { money: "Open money", tasks: "Open tasks", schedule: "Open schedule" }[step.tab];
    return tabName === step.tab ? null : link(label, `#/jobs/${job.id}/${step.tab}`, "button");
  }
  if (job.status === "completed") return button("Close job", () => act(() => api.patch(`/jobs/${job.id}`, { status: "closed" }), "Job closed"), "");
  if (job.status === "approved" && job.start_on) {
    return button("Start work", () => act(() => api.patch(`/jobs/${job.id}`, { status: "in_progress" }), "Work started"), "");
  }
  return button("Set dates", () => openForm({
    title: "Schedule",
    fields: [
      { name: "start_on", label: "Starts", type: "date", half: true, value: job.start_on },
      { name: "end_on", label: "Ends", type: "date", half: true, value: job.end_on },
    ],
    save: async (values) => { await api.patch(`/jobs/${job.id}`, values); await refresh(); },
  }), "");
}

// Where the job is on its way from first call to closed. Tap a stage to move it there.
function stages(job) {
  const current = STAGES.indexOf(job.status);  // -1 when lost
  const move = (status) => moveJob(job, status).catch(showError);
  const lose = async () => {
    const detail = "It leaves the board, and its photos and history are kept. Tap any stage to bring it back.";
    if (await confirmAction(`Mark ${job.name} as lost?`, detail, "Mark as lost")) move("lost");
  };
  return el("div", { className: "stage-bar" },
    el("ol", { className: "stages" }, STAGES.map((status, index) => {
      const node = button(words(status), () => status !== job.status && move(status), index < current ? "done" : index === current ? "current" : "");
      if (index === current) node.setAttribute("aria-current", "step");
      return el("li", {}, node);
    })),
    job.status === "lost" ? el("span", { className: "pill lost" }, "Lost")
      : current < 3 ? button("Mark as lost", lose, "plain") : null);
}

async function overviewTab(body, job, customer, photos) {
  const [summary, activities] = await Promise.all([api.get(`/jobs/${job.id}/summary`), api.get(`/jobs/${job.id}/activities`)]);
  const openTasks = job.tasks.filter((task) => !task.done);
  const remove = async () => {
    const detail = "Its photos, tasks, expenses and history go too. To keep the record, mark it as lost instead.";
    if (!(await confirmAction(`Delete ${job.name}?`, detail))) return;
    await act(async () => { await api.delete(`/jobs/${job.id}`); location.hash = "#/jobs"; }, "Job deleted");
  };
  const seeAll = (label, tab) => link(label, `#/jobs/${job.id}/${tab}`);
  const note = activities.findLast((activity) => activity.kind === "note");

  body.append(el("div", { className: "job-overview" },
    el("div", {},
      card("Photos", seeAll(photos.length ? "All photos" : "Add photos", "photos"), photos.length
        ? el("div", { className: "strip" }, photos.slice(0, 4).map((photo) =>
          el("a", { href: `#/jobs/${job.id}/photos`, className: "photo" },
            el("img", { src: photo.urls.thumb, alt: photo.caption || "Jobsite photo", loading: "lazy" }),
            photo.phase ? el("b", { className: `pill ${photo.phase}` }, words(photo.phase)) : null)))
        : empty("No photos yet. Take some before the work starts.")),
      card("To do", seeAll(openTasks.length ? "All tasks" : "Add tasks", "tasks"), openTasks.length
        ? el("ul", { className: "tasks" }, openTasks.slice(0, 4).map((task) => el("li", {},
          el("label", {}, el("input", {
            type: "checkbox",
            onchange: () => act(() => api.patch(`/jobs/${job.id}/tasks/${task.id}`, { done: true }), "Task done"),
          }), el("span", {}, task.title)),
          el("div", { className: "hint" }, [task.assignee, task.due_on && `due ${day(task.due_on)}`].filter(Boolean).join(" · ")))))
        : empty(job.tasks.length ? "All tasks are done." : "No tasks yet."))),
    el("div", {},
      moneyCard(summary, seeAll("Estimates and invoices", "money")),
      card("Details", null,
        job.description ? el("p", { className: "prose" }, job.description) : null,
        el("dl", {},
          el("dt", {}, "Dates"),
          el("dd", {}, job.start_on || job.end_on ? `${day(job.start_on) || "Not set"} to ${day(job.end_on) || "not set"}` : "Not scheduled"),
          customer.notes ? [el("dt", {}, "Customer notes"), el("dd", {}, customer.notes)] : null),
        note ? el("blockquote", {}, note.text, el("div", { className: "hint" }, `${note.author} · ${moment(note.created_at)}`)) : null,
        el("div", { className: "actions" }, button("Delete job", remove, "plain"))))));
}

// How much of the contract is invoiced, as one bar with its numbers underneath.
function moneyCard(summary, more) {
  const contract = Number(summary.contract);
  const share = contract > 0 ? Math.min(100, (Number(summary.invoiced) / contract) * 100) : 0;
  const row = (label, amount, className = "") => [el("dt", { className }, label), el("dd", { className }, money(amount))];
  const bar = el("div", { className: "bar" }, el("span", {}));
  bar.firstChild.style.width = `${share}%`;
  return card("Money", more, contract
    ? [el("div", { className: "contract" }, el("strong", {}, money(contract)), el("span", { className: "hint" }, `contract, ${Math.round(share)}% invoiced`)), bar]
    : el("p", { className: "hint" }, "No approved estimate yet."),
  el("dl", {},
    contract ? [row("Left to invoice", summary.left_to_invoice), row("Received, with tax", summary.collected)] : null,
    Number(summary.balance_due) ? row("Owed to you, with tax", summary.balance_due) : null,
    row("Expenses so far", summary.expenses),
    Number(summary.subs_left_to_pay) ? row("Still to pay subs", summary.subs_left_to_pay) : null,
    contract ? row("Invoiced minus expenses", summary.margin_to_date, Number(summary.margin_to_date) < 0 ? "bad" : "") : null));
}

async function moneyTab(body, job, customer) {
  const [estimates, changeOrders, invoices, catalog] = await Promise.all([
    api.get(`/estimates?job_id=${job.id}`), api.get(`/jobs/${job.id}/change-orders`),
    api.get(`/invoices?job_id=${job.id}`), api.get("/catalog"),
  ]);
  const context = { job, customer, estimates, changeOrders, invoices, catalog };
  body.append(estimatesCard(context), changeOrdersCard(context), invoicesCard(context), expensesCard(job));
}

function expensesCard(job) {
  const add = () => openForm({
    title: "Add an expense",
    fields: [
      { name: "description", label: "What was it?", required: true },
      { name: "amount", label: "Amount", type: "decimal", required: true, half: true },
      { name: "spent_on", label: "Date", type: "date", value: today(), required: true, half: true },
      { name: "vendor", label: "Store or sub", half: true },
      {
        name: "category", label: "Category", half: true, value: "materials",
        options: ["materials", "labor", "subcontractor", "equipment", "permits", "disposal", "other"].map((c) => [c, words(c)]),
      },
    ],
    save: async (values) => { await api.post(`/jobs/${job.id}/expenses`, values); await refresh(); },
  });
  const remove = async (expense) => {
    if (await confirmAction(`Delete ${expense.description}?`, money(expense.amount))) {
      await act(() => api.delete(`/jobs/${job.id}/expenses/${expense.id}`), "Expense deleted");
    }
  };
  return card("Expenses", button("Add expense", add), job.expenses.length
    ? table([["Date"], ["Expense"], ["Category"], ["Amount", "num"], ["", "num"]], job.expenses.map((expense) => [
      day(expense.spent_on),
      [expense.description, expense.vendor ? el("div", { className: "hint" }, expense.vendor) : null],
      words(expense.category), money(expense.amount), button("Delete", () => remove(expense), "plain")]))
    : empty("No expenses yet. Add receipts as you go and the job's margin stays current."));
}

async function tasksTab(body, job) {
  const url = `/jobs/${job.id}/tasks`;
  const people = await api.get("/people");
  const fields = (task = {}) => [
    { name: "title", label: "Task", required: true, value: task.title },
    { name: "assignee", label: "Who", half: true, value: task.assignee, placeholder: "Type a name",
      suggestions: people.map(({ name, is_you }) => ({ id: name, label: name, detail: is_you ? "You" : "" })) },
    { name: "due_on", label: "Due", type: "date", half: true, value: task.due_on },
    { name: "instructions", label: "Instructions", type: "textarea", value: task.instructions },
  ];
  const clean = (values) => ({ ...values, instructions: values.instructions ?? "" });
  const add = () => openForm({
    title: "Add a task", fields: fields(),
    save: async (values) => { await api.post(url, clean(values)); await refresh(); },
  });
  const edit = (task) => openForm({
    title: "Edit task", fields: fields(task),
    save: async (values) => { await api.patch(`${url}/${task.id}`, clean(values)); await refresh(); },
  });
  const remove = async (task) => {
    if (await confirmAction(`Delete "${task.title}"?`)) await act(() => api.delete(`${url}/${task.id}`), "Task deleted");
  };

  const sorted = job.tasks.toSorted((a, b) => a.done - b.done || (a.due_on ?? "9").localeCompare(b.due_on ?? "9"));
  body.append(card("Tasks", button("Add task", add), sorted.length
    ? el("ul", { className: "tasks" }, sorted.map((task) => {
      const box = el("input", {
        type: "checkbox", checked: task.done,
        onchange: () => act(() => api.patch(`${url}/${task.id}`, { done: box.checked }), box.checked ? "Task done" : "Task reopened"),
      });
      return el("li", { className: task.done ? "done" : "" },
        el("label", {}, box, el("span", {}, task.title)),
        el("div", { className: "hint" },
          [task.assignee, task.due_on && `due ${day(task.due_on)}`].filter(Boolean).join(" · "),
          task.instructions ? el("div", {}, task.instructions) : null),
        el("div", { className: "actions" },
          button("Edit", () => edit(task), "plain"), button("Delete", () => remove(task), "plain")));
    }))
    : empty("No tasks yet.")));
}

async function historyTab(body, job) {
  const activities = await api.get(`/jobs/${job.id}/activities`);
  const text = el("textarea", { rows: 2, placeholder: "Called about tile, wants the grey one", ariaLabel: "New note", required: true });
  const form = el("form", { className: "note-form" }, text, el("button", { type: "submit" }, "Add note"));
  form.onsubmit = (event) => {
    event.preventDefault();
    act(() => api.post(`/jobs/${job.id}/activities`, { text: text.value.trim() }), "Note added");
  };
  body.append(card("History", null, form,
    el("ol", { className: "history" }, activities.toReversed().map((activity) =>
      el("li", { className: activity.kind },
        el("p", {}, activity.text),
        el("div", { className: "hint" }, `${activity.author} · ${moment(activity.created_at)}`))))));
}
