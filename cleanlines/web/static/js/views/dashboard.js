import { api } from "../api.js";
import { button, card, day, el, empty, link, money, pill, table, today, words } from "../dom.js";
import { act } from "../actions.js";
import { refresh } from "../main.js";
import { newJob } from "./jobs.js";

const PIPELINE = ["lead", "estimating", "approved", "in_progress", "completed"];

// Whose tasks to list. Kept in the browser, so it is the same next time.
const onlyMine = () => localStorage.getItem("today-tasks") === "mine";

function whoseTasks() {
  return el("div", { className: "segments layouts keep" }, [["all", "Everyone"], ["mine", "Mine"]].map(([value, label]) => {
    const segment = button(label, () => { localStorage.setItem("today-tasks", value); refresh(); }, "segment");
    segment.setAttribute("aria-pressed", (value === "mine") === onlyMine());
    return segment;
  }));
}

export async function dashboardPage(view) {
  const [dashboard, jobs, customers] = await Promise.all([
    api.get(`/dashboard?my_tasks=${onlyMine()}`), api.get("/jobs"), api.get("/customers")]);
  const jobName = (id) => jobs.find((job) => job.id === id)?.name ?? "";
  const customerName = (id) => customers.find((customer) => customer.id === id)?.name ?? "";

  const figure = (label, amount, className = "") =>
    el("div", { className: `figure ${className}` }, el("span", {}, label), el("strong", {}, money(amount)));

  view.append(
    el("div", { className: "page-head" }, el("h1", {}, "Today"), button("New job", () => newJob(customers), "")),
    el("div", { className: "figures" },
      figure("Owed to you", dashboard.balance_due),
      figure("Of that, overdue", dashboard.overdue, Number(dashboard.overdue) > 0 ? "bad" : ""),
      figure("Estimates awaiting an answer", dashboard.waiting_on_customer)),
    el("div", { className: "pipeline" }, PIPELINE.map((status) =>
      el("a", { href: "#/jobs", className: status }, el("strong", {}, dashboard.jobs_by_status[status] ?? 0), words(status)))),
    el("div", { className: "columns" },
      card("Next tasks", whoseTasks(), dashboard.tasks.length
        ? el("ul", { className: "tasks" }, dashboard.tasks.map((task) => el("li", {},
          el("label", {},
            el("input", {
              type: "checkbox",
              onchange: () => act(() => api.patch(`/jobs/${task.job_id}/tasks/${task.id}`, { done: true }), "Task done"),
            }),
            el("span", {}, task.title)),
          el("div", { className: "hint" },
            link(jobName(task.job_id), `#/jobs/${task.job_id}/tasks`),
            task.assignee ? ` · ${task.assignee}` : "",
            task.due_on ? el("span", { className: task.due_on < today() ? "bad" : "" }, ` · due ${day(task.due_on)}`) : ""))))
        : empty(onlyMine() ? "No open tasks have your name on them." : "Nothing to do. Tasks you add to a job show up here.")),
      card("Unpaid invoices", null, dashboard.unpaid_invoices.length
        ? table([["Invoice"], ["Due"], ["Status"], ["Balance", "num"]], dashboard.unpaid_invoices.map((invoice) => [
          link(`#${invoice.number} ${customerName(invoice.customer_id)}`, invoice.job_id ? `#/jobs/${invoice.job_id}/money` : "#/money"),
          day(invoice.due), pill(invoice.status), money(invoice.balance)]))
        : empty("Nobody owes you anything."))),
    card("Latest photos", null, dashboard.photos.length
      ? el("div", { className: "photo-grid" }, dashboard.photos.map((photo) =>
        el("a", { href: `#/jobs/${photo.job_id}/photos`, className: "photo" },
          el("img", { src: photo.urls.thumb, alt: photo.caption || "Jobsite photo", loading: "lazy" }),
          el("span", {}, jobName(photo.job_id)))))
      : empty("Photos from every job show up here.")));
}
