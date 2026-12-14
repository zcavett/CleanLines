// Fills in the printable pages: an estimate, a change order, an invoice, or a job's photo report.
// "Print" in the browser can also save a PDF to send to the customer.

import { api } from "./api.js";
import { address, day, el, moment, money, percent, table, words } from "./dom.js";

const page = document.getElementById("page");
const { kind, recordId } = page.dataset;

function heading(title, facts) {
  document.title = title;  // browsers suggest this as the PDF's file name
  return el("div", { className: "print-head" }, el("h1", {}, title),
    el("dl", {}, facts.filter(([, value]) => value).map(([label, value]) => [el("dt", {}, label), el("dd", {}, value)])));
}

async function addresses(record) {
  const customer = await api.get(`/customers/${record.customer_id}`);
  const job = record.job_id ? await api.get(`/jobs/${record.job_id}`) : null;
  return el("div", { className: "print-addresses" },
    el("div", {}, el("h2", {}, "Customer"), el("p", {}, customer.name), el("p", {}, address(customer)), el("p", {}, customer.email ?? "")),
    job ? el("div", {}, el("h2", {}, "Job"), el("p", {}, job.name), el("p", {}, address(job))) : null);
}

// Shows prices only. Our cost, markup and profit are nobody else's business.
function lineTable(lines) {
  return table([["Description"], ["Qty", "num"], ["Price", "num"]],
    lines.map((line) => [line.description, Number(line.quantity), money(line.price)]));
}

function totals(rows) {
  return el("dl", { className: "print-totals" }, rows.filter(Boolean).map(([label, amount]) => [el("dt", {}, label), el("dd", {}, money(amount))]));
}

async function estimatePage() {
  const estimate = await api.get(`/estimates/${recordId}`);
  return [
    heading(`Estimate #${estimate.number}`, [["Date", day(estimate.created)], ["Valid until", day(estimate.valid_until)]]),
    await addresses(estimate),
    lineTable(estimate.line_items),
    totals([["Subtotal", estimate.totals.subtotal],
      [`Sales tax (${percent(estimate.tax_rate_pct)})`, estimate.totals.sales_tax], ["Total", estimate.totals.total]]),
    estimate.notes ? el("p", { className: "prose" }, estimate.notes) : null,
    estimate.approved_on
      ? el("p", {}, `Approved ${day(estimate.approved_on)} by ${estimate.approved_by}`)
      : el("div", { className: "signature" }, el("span", {}, "Approved by"), el("span", {}, "Date")),
  ];
}

async function changeOrderPage() {
  const jobId = new URLSearchParams(location.search).get("job");  // from ?job=... in the address
  const url = `/jobs/${jobId}/change-orders/${recordId}`;
  const [order, change, job] = await Promise.all([api.get(url), api.get(`${url}/contract`), api.get(`/jobs/${jobId}`)]);
  const taxRate = Number(change.tax_rate_pct);
  return [
    heading(`Change order #${order.number}`, [["Date", day(order.created)], ["Answer needed by", order.approved_on ? "" : day(order.answer_by)]]),
    await addresses({ customer_id: job.customer_id, job_id: jobId }),
    el("h2", {}, order.description),
    order.details ? el("p", { className: "prose" }, order.details) : null,
    lineTable(order.line_items),
    totals([["This change", change.this_change],
      taxRate ? [`With sales tax (${percent(change.tax_rate_pct)})`, change.this_change_with_tax] : null]),
    el("h2", {}, taxRate ? "Your contract, before sales tax" : "Your contract"),
    totals([["Original contract", change.original_contract], ["Earlier changes", change.earlier_changes],
      ["This change", change.this_change], ["New total", change.new_contract]]),
    order.days_added ? el("p", {}, `This adds ${order.days_added} day${order.days_added === 1 ? "" : "s"} to the job.`,
      change.finish_after ? ` New finish date: ${day(change.finish_after)}.` : "") : null,
    order.status === "approved"
      ? el("div", {}, order.signature_url ? el("img", { className: "signed", src: order.signature_url, alt: "Signature" }) : null,
        el("p", {}, `Approved ${day(order.approved_on)} by ${order.approved_by}`))
      : el("div", { className: "signature" }, el("span", {}, "Approved by"), el("span", {}, "Date")),
  ];
}

async function invoicePage() {
  const invoice = await api.get(`/invoices/${recordId}`);
  const isPart = Number(invoice.billed_pct) !== 100;
  return [
    heading(`Invoice #${invoice.number}`, [["Date", day(invoice.issued)], ["Due", day(invoice.due)], ["Status", words(invoice.status)]]),
    await addresses(invoice),
    isPart ? el("p", { className: "notice" }, `This invoice bills ${percent(invoice.billed_pct)} of the work below.`) : null,
    invoice.line_items.length ? lineTable(invoice.line_items) : null,
    invoice.change_orders.map((order) => [
      el("h2", {}, `Change order #${order.number}: ${order.description}${isPart ? " (billed in full)" : ""}`), lineTable(order.line_items)]).flat(),
    totals([["Subtotal", invoice.totals.subtotal], [`Sales tax (${percent(invoice.tax_rate_pct)})`, invoice.totals.sales_tax],
      ["Total", invoice.totals.total], invoice.payments.length ? ["Paid", invoice.amount_paid] : null, ["Balance due", invoice.balance]]),
  ].flat();
}

async function photosPage() {
  const [job, photos] = await Promise.all([api.get(`/jobs/${recordId}`), api.get(`/jobs/${recordId}/photos`)]);
  return [
    heading(`Photo report: ${job.name}`, [["Site", address(job)], ["Photos", photos.length]]),
    el("div", { className: "print-photos" }, photos.toReversed().map((photo) => el("figure", {},
      el("img", { src: photo.urls.display, alt: photo.caption }),
      el("figcaption", {}, [photo.phase && words(photo.phase), photo.caption, moment(photo.taken_at)].filter(Boolean).join(" · "))))),
  ];
}

document.getElementById("print").onclick = () => window.print();
document.getElementById("back").onclick = () => history.back();
const pages = { estimate: estimatePage, change_order: changeOrderPage, invoice: invoicePage, photos: photosPage };
pages[kind]().then(
  (nodes) => page.append(...nodes.filter(Boolean)),
  (error) => page.append(error.message));
