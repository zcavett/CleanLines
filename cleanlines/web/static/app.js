// CleanLines web page.
//
// Everything here talks to the JSON API under /api, the same endpoints listed in Swagger.
// The pattern for every form is:
//   1. read the form fields into an object
//   2. send it to the API with api()
//   3. on success, reload the data and redraw the tables; on failure, show the API's error
//
// The API does all the checking. If a value is wrong, its 400 response says which field,
// and showError() prints that.

// ---------------------------------------------------------------------------
// Talking to the API
// ---------------------------------------------------------------------------

// Send a request and return the parsed JSON. Throws an Error carrying the API's message.
async function api(method, path, body) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(`/api${path}`, options);
  const data = response.status === 204 ? null : await response.json();
  if (!response.ok) {
    const error = new Error(data?.error || `Request failed (${response.status})`);
    error.details = data?.details;  // per-field problems from a 400
    throw error;
  }
  return data;
}

// ---------------------------------------------------------------------------
// Data held by the page. loadAll() refreshes it from the API, then render() redraws.
// ---------------------------------------------------------------------------

const state = { customers: [], catalog: [], jobs: [], estimates: [], invoices: [] };

async function loadAll() {
  // Promise.all runs the five requests at the same time and waits for all of them.
  [state.customers, state.catalog, state.jobs, state.estimates, state.invoices] = await Promise.all([
    api("GET", "/customers"),
    api("GET", "/catalog"),
    api("GET", "/jobs"),
    api("GET", "/estimates"),
    api("GET", "/invoices"),
  ]);
  render();
}

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------

// Build an element: el("td", { className: "num" }, "12.00"). Text is set with textContent,
// never innerHTML, so a customer named "<script>" shows as text instead of running.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  for (const child of children) {
    if (child === null || child === undefined) continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

function button(label, onClick, className = "secondary small") {
  return el("button", { type: "button", className, onclick: onClick }, label);
}

// Read a form into a plain object. Empty fields are left out so the API uses its defaults.
function formValues(form) {
  const values = {};
  for (const [name, value] of new FormData(form)) {
    if (value.trim() !== "") values[name] = value.trim();
  }
  return values;
}

function money(amount) {
  return amount === null || amount === undefined ? "" : `$${Number(amount).toFixed(2)}`;
}

function today() {
  return new Date().toISOString().slice(0, 10);  // "2026-12-13"
}

function customerName(id) {
  return state.customers.find((c) => c.id === id)?.name ?? `Customer ${id}`;
}

function showMessage(text, kind = "ok") {
  const box = document.getElementById("message");
  box.textContent = text;
  box.className = kind;
  box.hidden = false;
  clearTimeout(showMessage.timer);
  if (kind === "ok") showMessage.timer = setTimeout(() => (box.hidden = true), 3000);
}

function showError(error) {
  let text = error.message;
  if (error.details) text += "\n" + JSON.stringify(error.details, null, 2);
  showMessage(text, "error");
}

// Wrap a form's submit: stop the browser's own page reload, run the handler,
// then reset the form and reload the data. Errors are shown instead of thrown.
function onSubmit(formId, handler, successText) {
  const form = document.getElementById(formId);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await handler(form);
      form.reset();
      await loadAll();
      showMessage(successText);
    } catch (error) {
      showError(error);
    }
  });
}

// Run an action from a table button, then reload.
async function act(action, successText) {
  try {
    await action();
    await loadAll();
    showMessage(successText);
  } catch (error) {
    showError(error);
  }
}

// ---------------------------------------------------------------------------
// Drawing the page from state
// ---------------------------------------------------------------------------

function render() {
  fillSelects();
  renderCustomers();
  renderCatalog();
  renderJobs();
  renderEstimates();
  renderInvoices();
}

// Refill every customer / job / catalog dropdown, keeping what was selected.
function fillSelects() {
  const fill = (select, items, label, blankText) => {
    const previous = select.value;
    select.replaceChildren(el("option", { value: "" }, blankText));
    for (const item of items) select.append(el("option", { value: item.id }, label(item)));
    select.value = previous;
  };
  document.querySelectorAll(".customer-select").forEach((s) => fill(s, state.customers, (c) => c.name, "Choose a customer"));
  document.querySelectorAll(".job-select").forEach((s) =>
    fill(s, state.jobs, (j) => `${j.name} (${customerName(j.customer_id)})`, s.classList.contains("optional") ? "No job" : "Choose a job"));
  document.querySelectorAll(".catalog-select").forEach((s) =>
    fill(s, state.catalog, (i) => `${i.name} — ${money(i.price)}/${i.unit}`, "Custom line…"));
}

function emptyRow(columns, text) {
  return el("tr", {}, el("td", { colSpan: columns, className: "empty" }, text));
}

function renderCustomers() {
  const rows = state.customers.map((c) =>
    el("tr", {},
      el("td", {}, c.name),
      el("td", {}, [c.email, ...c.phones].filter(Boolean).join(", "),
        c.preferred_contact ? el("div", { className: "hint" }, `prefers ${c.preferred_contact}`) : null),
      el("td", {}, [c.street, c.city, c.state, c.postal_code].filter(Boolean).join(", ")),
      el("td", {}, c.referral ?? ""),
      el("td", { className: "actions" },
        button("Delete", () => confirm(`Delete ${c.name}?`) &&
          act(() => api("DELETE", `/customers/${c.id}`), "Customer deleted"), "danger small"))));
  document.getElementById("customer-rows").replaceChildren(...(rows.length ? rows : [emptyRow(5, "No customers yet.")]));
}

function renderCatalog() {
  const rows = state.catalog.map((i) =>
    el("tr", {},
      el("td", {}, i.name), el("td", {}, i.kind), el("td", {}, i.unit),
      el("td", { className: "num" }, money(i.cost)),
      el("td", { className: "num" }, `${Number(i.markup_pct)}%`),
      el("td", { className: "num" }, money(i.price)),
      el("td", { className: "actions" },
        button("Delete", () => confirm(`Delete ${i.name}?`) &&
          act(() => api("DELETE", `/catalog/${i.id}`), "Item deleted"), "danger small"))));
  document.getElementById("catalog-rows").replaceChildren(...(rows.length ? rows : [emptyRow(7, "No catalog items yet.")]));
}

function renderJobs() {
  const cards = state.jobs.map((job) => {
    const spent = job.expenses.reduce((sum, e) => sum + Number(e.amount), 0);
    const tasks = job.tasks.map((t) => {
      // Ticking the box sends a PATCH with only the changed field.
      const checkbox = el("input", {
        type: "checkbox", checked: t.done,
        onchange: () => act(() => api("PATCH", `/jobs/${job.id}/tasks/${t.id}`, { done: checkbox.checked }),
          checkbox.checked ? "Task done" : "Task reopened"),
      });
      return el("li", { className: t.done ? "done" : "" },
        el("label", {}, checkbox, el("span", {}, `${t.title} — ${t.assignee}`)),
        t.instructions ? el("div", { className: "hint" }, t.instructions) : null);
    });
    const expenses = job.expenses.map((e) => el("li", {}, `${e.spent_on} · ${e.description} · ${money(e.amount)}`));
    return el("div", { className: "job-card" },
      el("h3", {}, job.name,
        button("Delete", () => confirm(`Delete job ${job.name} and its tasks and expenses?`) &&
          act(() => api("DELETE", `/jobs/${job.id}`), "Job deleted"), "danger small")),
      el("div", { className: "meta" }, `${customerName(job.customer_id)} · ${job.tasks.filter((t) => !t.done).length} open tasks · ${money(spent)} spent`),
      el("strong", {}, "Tasks"), el("ul", {}, ...(tasks.length ? tasks : [el("li", { className: "hint" }, "None")])),
      el("strong", {}, "Expenses"), el("ul", {}, ...(expenses.length ? expenses : [el("li", { className: "hint" }, "None")])));
  });
  document.getElementById("job-cards").replaceChildren(...(cards.length ? cards : [el("p", { className: "empty" }, "No jobs yet.")]));
}

function renderEstimates() {
  const rows = state.estimates.map((e) =>
    el("tr", {},
      el("td", {}, e.id), el("td", {}, customerName(e.customer_id)), el("td", {}, e.created),
      el("td", { className: "num" }, money(e.totals.subtotal)),
      el("td", { className: "num" }, money(e.totals.sales_tax)),
      el("td", { className: "num" }, money(e.totals.total)),
      el("td", { className: "num" }, money(e.totals.profit)),
      el("td", { className: "actions" },
        button("Invoice", () => act(() => api("POST", `/estimates/${e.id}/invoice`, {}), "Invoice created")),
        button("Delete", () => confirm(`Delete estimate #${e.id}?`) &&
          act(() => api("DELETE", `/estimates/${e.id}`), "Estimate deleted"), "danger small"))));
  document.getElementById("estimate-rows").replaceChildren(...(rows.length ? rows : [emptyRow(8, "No estimates yet.")]));
}

function renderInvoices() {
  const rows = state.invoices.map((i) =>
    el("tr", {},
      el("td", {}, i.id), el("td", {}, customerName(i.customer_id)), el("td", {}, i.issued), el("td", {}, i.due),
      el("td", {}, el("span", { className: `status ${i.status}` }, i.paid_on ? `paid ${i.paid_on}` : i.status)),
      el("td", { className: "num" }, money(i.totals.total)),
      el("td", { className: "actions" },
        i.status === "paid" ? null :
          button("Mark paid", () => act(() => api("POST", `/invoices/${i.id}/payment`, { paid_on: today() }), "Invoice marked paid")),
        button("Delete", () => confirm(`Delete invoice #${i.id}?`) &&
          act(() => api("DELETE", `/invoices/${i.id}`), "Invoice deleted"), "danger small"))));
  document.getElementById("invoice-rows").replaceChildren(...(rows.length ? rows : [emptyRow(7, "No invoices yet.")]));
}

// ---------------------------------------------------------------------------
// Estimate line rows: each row is either a catalog item or a typed-in line
// ---------------------------------------------------------------------------

function addLineRow() {
  const row = document.getElementById("line-template").content.firstElementChild.cloneNode(true);
  row.querySelector(".remove-line").onclick = () => row.remove();
  // Picking a catalog item hides the description and cost boxes: the API copies them from the catalog.
  const select = row.querySelector(".catalog-select");
  select.onchange = () => {
    for (const name of ["description", "unit_cost"]) row.querySelector(`[name=${name}]`).hidden = select.value !== "";
  };
  document.getElementById("line-rows").append(row);
  fillSelects();
}

function readLines() {
  return [...document.querySelectorAll("#line-rows .line-row")].map((row) => {
    const value = (name) => row.querySelector(`[name=${name}]`).value.trim();
    if (value("catalog_item_id")) {
      return { catalog_item_id: Number(value("catalog_item_id")), quantity: value("quantity") };
    }
    return { description: value("description"), unit_cost: value("unit_cost") || null, quantity: value("quantity") };
  });
}

// ---------------------------------------------------------------------------
// Forms: what each one sends to the API
// ---------------------------------------------------------------------------

onSubmit("customer-form", async (form) => {
  const { phone, ...values } = formValues(form);
  values.phones = phone ? [phone] : [];
  await api("POST", "/customers", values);
}, "Customer added");

onSubmit("catalog-form", (form) => api("POST", "/catalog", formValues(form)), "Catalog item added");

onSubmit("job-form", (form) => {
  const values = formValues(form);
  return api("POST", "/jobs", { name: values.name, customer_id: Number(values.customer_id) });
}, "Job added");

onSubmit("task-form", (form) => {
  const { job_id, ...task } = formValues(form);  // job_id goes in the URL, the rest in the body
  return api("POST", `/jobs/${job_id}/tasks`, task);
}, "Task assigned");

onSubmit("expense-form", (form) => {
  const { job_id, ...expense } = formValues(form);
  return api("POST", `/jobs/${job_id}/expenses`, expense);
}, "Expense added");

onSubmit("estimate-form", async (form) => {
  const values = formValues(form);
  await api("POST", "/estimates", {
    customer_id: Number(values.customer_id),
    job_id: values.job_id ? Number(values.job_id) : null,
    ...(values.tax_rate_pct ? { tax_rate_pct: values.tax_rate_pct } : {}),
    line_items: readLines(),
  });
  document.getElementById("line-rows").replaceChildren();
  addLineRow();
}, "Estimate created");

document.getElementById("report-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const year = new FormData(event.target).get("year");
    const report = await api("GET", `/reports/year-end/${year}`);
    const rows = [
      ["Revenue (before tax)", money(report.revenue)],
      ["Sales tax collected", money(report.sales_tax_collected)],
      ["Expenses", money(report.expenses)],
      ["Net", money(report.net)],
    ];
    document.getElementById("report-output").replaceChildren(...rows.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
  } catch (error) {
    showError(error);
  }
});

// ---------------------------------------------------------------------------
// Start-up
// ---------------------------------------------------------------------------

// Tabs: show the section whose id matches the button's data-tab.
document.querySelectorAll("nav button").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b === tab));
    document.querySelectorAll("main section").forEach((s) => (s.hidden = s.id !== tab.dataset.tab));
  });
});

document.getElementById("add-line").onclick = addLineRow;
document.querySelector("#report-form [name=year]").value = new Date().getFullYear();
addLineRow();
loadAll().catch(showError);
