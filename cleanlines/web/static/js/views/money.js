// Every estimate and invoice across all jobs.

import { api } from "../api.js";
import { button, card, day, el, empty, link, money, pill, table } from "../dom.js";
import { recordPayment } from "./documents.js";

export async function moneyPage(view) {
  const [estimates, invoices, customers, jobs] = await Promise.all(
    ["/estimates", "/invoices", "/customers", "/jobs"].map((path) => api.get(path)));
  const customerName = (id) => customers.find((customer) => customer.id === id)?.name ?? "";
  const jobLink = (id) => (id ? link(jobs.find((job) => job.id === id)?.name ?? "", `#/jobs/${id}/money`) : "");
  const canPay = (invoice) => ["draft", "sent", "partial", "overdue"].includes(invoice.status);

  view.append(
    el("div", { className: "page-head" }, el("h1", {}, "Money"),
      // On a phone these two do not fit in the bar at the bottom.
      link("Catalog", "#/catalog", "button secondary phone-only"), link("Year-end", "#/reports", "button secondary phone-only")),
    card("Invoices", null, invoices.length
      ? table([["Invoice"], ["Customer"], ["Job"], ["Due"], ["Status"], ["Total", "num"], ["Owed", "num"], ["", "num"]],
        invoices.toReversed().map((invoice) => [
          link(`#${invoice.number}`, `/print/invoice/${invoice.id}`), customerName(invoice.customer_id), jobLink(invoice.job_id),
          day(invoice.due), pill(invoice.status), money(invoice.totals.total), money(invoice.balance),
          canPay(invoice) ? button("Record payment", () => recordPayment(invoice)) : ""]))
      : empty("No invoices yet. Open a job and approve its estimate to make one.")),
    card("Estimates", null, estimates.length
      ? table([["Estimate"], ["Customer"], ["Job"], ["Created"], ["Status"], ["Total", "num"], ["Profit", "num"]],
        estimates.toReversed().map((estimate) => [
          link(`#${estimate.number}`, `/print/estimate/${estimate.id}`), customerName(estimate.customer_id), jobLink(estimate.job_id),
          day(estimate.created), pill(estimate.status), money(estimate.totals.total), money(estimate.totals.profit)]))
      : empty("No estimates yet. Start one from a job's Money tab.")));
}
