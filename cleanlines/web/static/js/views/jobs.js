// The job board. Each card leads with what the job needs next, because that is the question a
// contractor opens this screen with. The rules behind "next" are in services/workflow.py.

import { api } from "../api.js";
import { PREFERENCES } from "../contact.js";
import { address, button, dollars, el, empty, link, showError, showMessage, table, words } from "../dom.js";
import { openForm, select } from "../forms.js";
import { refresh } from "../main.js";
import { picker } from "../picker.js";

export const STAGES = ["lead", "estimating", "approved", "in_progress", "completed", "closed"];
const BOARD = STAGES.slice(0, 5);          // jobs still alive
const FINISHED = ["closed", "lost"];       // kept out of the way

export function jobFields(job = {}) {
  return [
    { name: "name", label: "Job name", required: true, value: job.name, placeholder: "Kitchen remodel" },
    { name: "description", label: "Description", type: "textarea", value: job.description },
    { name: "street", label: "Site street", value: job.street },
    { name: "city", label: "City", half: true, value: job.city },
    { name: "state", label: "State", half: true, value: job.state },
    { name: "postal_code", label: "ZIP", half: true, value: job.postal_code },
    { name: "start_on", label: "Starts", type: "date", half: true, value: job.start_on },
    { name: "end_on", label: "Ends", type: "date", half: true, value: job.end_on },
  ];
}

// The customer can be one we know or a new one, so a first phone call is a single form.
export function newJob(customers, customerId = null) {
  const newCustomer = el("div", { className: "fields", hidden: true },
    el("label", { className: "half" }, "Their phone", el("input", { name: "new_phone", type: "tel" })),
    el("label", { className: "half" }, "Their email", el("input", { name: "new_email", type: "email" })),
    el("label", { className: "half" }, "They prefer", select("new_prefers", PREFERENCES)));
  const customer = picker({
    label: "Customer", placeholder: "Search, or type a new name", value: customerId,
    items: customers.map((c) => ({ id: c.id, label: c.name, detail: [c.phones[0], address(c)].filter(Boolean).join(" · ") })),
    newLabel: (text) => (text ? `Add "${text}" as a new customer` : "Add a new customer"),
    onChange: ({ isNew }) => (newCustomer.hidden = !isNew),
  });

  // If the customer saves but the job is refused (a bad date, say), pressing the button again
  // must use the customer just made rather than make another.
  let created = null;
  async function saveCustomer(name) {
    const contact = (field) => newCustomer.querySelector(`[name=${field}]`).value.trim();
    const body = { name, phones: contact("new_phone") ? [contact("new_phone")] : [], email: contact("new_email") || null,
      preferred_contact: contact("new_prefers") || null };
    created = created ? await api.put(`/customers/${created.id}`, body) : await api.post("/customers", body);
    return created.id;
  }

  openForm({
    title: "New job",
    submit: "Add job",
    before: [customer.node, newCustomer],
    fields: jobFields(),
    save: async (values) => {
      const { id, text, isNew } = customer.read();
      const job = await api.post("/jobs", {
        ...values, customer_id: isNew ? await saveCustomer(text) : id, description: values.description ?? "",
      });
      location.hash = `#/jobs/${job.id}`;
    },
  });
}

const FILTERS = {
  all: ["All active", (card) => !FINISHED.includes(card.status)],
  to_do: ["Your move", (card) => card.next_step?.urgency === "to_do"],
  late: ["Late", (card) => card.next_step?.urgency === "late"],
  waiting: ["Waiting", (card) => card.next_step?.urgency === "waiting"],
  finished: ["Closed and lost", (card) => FINISHED.includes(card.status)],
};

// Kept outside the function so that leaving for a job and coming back changes nothing.
const shown = { search: "", filter: "all", layout: localStorage.getItem("jobs-layout") ?? "board" };

const addUp = (cards) => cards.reduce((sum, card) => sum + Number(card.value), 0);  // for display only

export function nextStep(step) {
  return step ? el("span", { className: `next ${step.urgency}` }, step.text) : null;
}

// The job's latest photo, or its initials until there is one.
export function cover(url, name) {
  if (url) return el("img", { className: "cover", src: url, alt: "", loading: "lazy" });
  return el("span", { className: "cover none", ariaHidden: "true" }, name.split(/\s+/).slice(0, 2).map((word) => word[0]).join("").toUpperCase());
}

export async function moveJob(job, status) {
  await api.patch(`/jobs/${job.id}`, { status });
  await refresh();
  showMessage(`${job.name} moved to ${words(status)}`);
}

export async function jobsPage(view) {
  const customers = await api.get("/customers");
  const filters = el("div", { className: "segments" });
  const content = el("div", {});
  let cards = [];

  async function load() {
    cards = await api.get(`/jobs/board?search=${encodeURIComponent(shown.search)}`);
    draw();
  }

  function draw() {
    filters.replaceChildren(...Object.entries(FILTERS).map(([key, [label, test]]) => {
      const segment = button([label, el("b", {}, cards.filter(test).length)], () => { shown.filter = key; draw(); }, `segment ${key}`);
      segment.setAttribute("aria-pressed", key === shown.filter);
      return segment;
    }));
    const visible = cards.filter(FILTERS[shown.filter][1]);
    if (!visible.length) {
      content.replaceChildren(empty(shown.search ? "No jobs match that."
        : shown.filter === "all" ? "No active jobs. Add one when the phone rings." : "Nothing here right now."));
    } else {
      content.replaceChildren(shown.layout === "list" || shown.filter === "finished" ? jobList(visible) : jobBoard(visible));
    }
  }

  const search = el("input", { type: "search", value: shown.search, placeholder: "Search jobs, streets, customers", ariaLabel: "Search jobs" });
  // Wait until the typing pauses instead of asking the API after every letter.
  search.oninput = () => {
    clearTimeout(search.timer);
    search.timer = setTimeout(() => { shown.search = search.value.trim(); load().catch(showError); }, 250);
  };
  const layouts = el("div", { className: "segments layouts" });
  const drawLayouts = () => layouts.replaceChildren(...["board", "list"].map((layout) => {
    const segment = button(words(layout), () => {
      shown.layout = layout;
      localStorage.setItem("jobs-layout", layout);
      drawLayouts();
      draw();
    }, "segment");
    segment.setAttribute("aria-pressed", layout === shown.layout);
    return segment;
  }));
  drawLayouts();

  view.append(
    el("div", { className: "page-head" }, el("h1", {}, "Jobs"), search, button("New job", () => newJob(customers), "")),
    el("div", { className: "toolbar" }, filters, layouts),
    content);
  await load();
}

function jobBoard(cards) {
  const finished = el("div", { className: "finish" }, FINISHED.map((status) =>
    dropTarget(el("div", { className: `finish-zone ${status}` }, `Drop here: ${words(status).toLowerCase()}`), status, cards)));
  const board = el("div", { className: "board" }, BOARD.map((status) => {
    const here = cards.filter((card) => card.status === status);
    return dropTarget(el("section", { className: `column ${status}${here.length ? "" : " bare"}` },
      el("header", {}, el("h2", {}, words(status)), el("span", {}, here.length),
        addUp(here) ? el("strong", {}, dollars(addUp(here))) : null),
      here.map(jobCard)), status, cards);
  }), finished);
  return board;
}

// Dropping a card on a target changes its status. On a phone, use the stages on the job page.
function dropTarget(node, status, cards) {
  node.ondragover = (event) => { event.preventDefault(); node.classList.add("over"); };
  node.ondragleave = (event) => { if (!node.contains(event.relatedTarget)) node.classList.remove("over"); };
  node.ondrop = (event) => {
    event.preventDefault();
    node.classList.remove("over");
    const card = cards.find(({ id }) => id === event.dataTransfer.getData("text/plain"));
    if (card && card.status !== status) moveJob(card, status).catch(showError);
  };
  return node;
}

function jobCard(card) {
  const facts = [
    card.tasks_total ? `${card.tasks_done}/${card.tasks_total} tasks` : null,
    card.photo_count ? `${card.photo_count} photo${card.photo_count > 1 ? "s" : ""}` : null,
    card.days_in_status ? `${card.days_in_status}d here` : null,
  ].filter(Boolean).join(" · ");
  const node = el("a", { href: `#/jobs/${card.id}`, className: "job-card", draggable: true },
    cover(card.cover_url, card.name),
    el("div", { className: "job-card-body" },
      el("div", { className: "job-card-title" }, el("strong", {}, card.name), Number(card.value) ? el("span", {}, dollars(card.value)) : null),
      el("div", { className: "hint" }, [card.customer_name, card.street].filter(Boolean).join(" · ")),
      nextStep(card.next_step),
      facts ? el("div", { className: "facts" }, facts) : null));
  node.ondragstart = (event) => {
    event.dataTransfer.setData("text/plain", card.id);
    // Shows the Closed and Lost targets. They wait for the next moment, because Chrome cancels a
    // drag if the page changes while it is starting.
    setTimeout(() => node.closest(".board").classList.add("dragging"));
  };
  node.ondragend = () => node.closest(".board")?.classList.remove("dragging");
  return node;
}

function jobList(cards) {
  const order = ["late", "to_do", "waiting", undefined];  // most urgent first
  const sorted = cards.toSorted((a, b) => order.indexOf(a.next_step?.urgency) - order.indexOf(b.next_step?.urgency));
  return el("section", { className: "card job-list" }, table(
    [["Job"], ["Stage"], ["Next"], ["Value", "num"], ["Owed", "num"], ["In stage", "num"]],
    sorted.map((card) => [
      el("div", { className: "job-cell" }, cover(card.cover_url, card.name),
        el("div", {}, link(card.name, `#/jobs/${card.id}`), el("div", { className: "hint" }, [card.customer_name, card.street].filter(Boolean).join(" · ")))),
      el("span", { className: `stage ${card.status}` }, words(card.status)),
      nextStep(card.next_step) ?? "",
      Number(card.value) ? dollars(card.value) : "", Number(card.balance_due) ? dollars(card.balance_due) : "",
      card.days_in_status ? `${card.days_in_status} day${card.days_in_status > 1 ? "s" : ""}` : "Today"])));
}
