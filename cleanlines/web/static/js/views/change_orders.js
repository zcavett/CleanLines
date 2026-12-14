// Change orders on a job's Money tab: write it, ask the customer, record the answer, bill it.

import { act } from "../actions.js";
import { api } from "../api.js";
import { contactButtons } from "../contact.js";
import { button, card, day, el, empty, link, money, percent, today } from "../dom.js";
import { confirmAction, lineEditor, openDialog, openForm } from "../forms.js";
import { refresh } from "../main.js";
import { signaturePad } from "../signature.js";
import { documentRow, numberOf } from "./documents.js";

const REASONS = [
  ["", "Not set"], ["customer_request", "Customer asked for it"], ["hidden_problem", "Found a hidden problem"],
  ["design_change", "Design change"], ["code_requirement", "Building code or inspector"], ["other", "Other"],
];
const days = (count) => `${count} day${count === 1 ? "" : "s"}`;

export function changeOrdersCard(context) {
  const { changeOrders, invoices } = context;
  return card("Change orders", button("New change order", () => editChangeOrder(context)), changeOrders.length
    ? changeOrders.map((order) => documentRow(order, `Change order #${order.number}: ${order.description}`, actions(context, order), [
      order.reason && REASONS.find(([value]) => value === order.reason)[1],
      order.days_added > 0 && `adds ${days(order.days_added)}`,
      order.status === "sent" && `sent ${day(order.sent_on)}`,
      order.status === "sent" && order.answer_by
        && el("span", { className: order.answer_by < today() ? "bad" : "" }, `answer needed by ${day(order.answer_by)}`),
      order.approved_on && `${order.signature_url ? "signed" : "approved"} ${day(order.approved_on)} by ${order.approved_by}`,
      order.invoice_id && `on invoice #${numberOf(invoices, order.invoice_id)}`,
    ], order.subtotal))
    : empty("None. Write down extra work here and get a yes before doing it, so it gets paid."));
}

function actions(context, order) {
  const { job } = context;
  const url = `/jobs/${job.id}/change-orders/${order.id}`;
  const print = link("Print", `/print/change_order/${order.id}?job=${job.id}`, "button plain");
  const reopen = button("Reopen", async () => {
    const detail = order.signature_url ? "The signature is deleted, and the customer has to approve it again."
      : "The customer has to approve it again.";
    if (order.status === "declined" || await confirmAction(`Reopen change order #${order.number}?`, detail, "Reopen")) {
      await act(() => api.post(`${url}/reopen`), "Change order reopened");
    }
  }, "plain");
  if (order.invoice_id) return [print];
  if (order.status === "approved") return [print, reopen, button("Invoice", () => billChangeOrder(context, order), "")];
  if (order.status === "declined") return [print, reopen];

  const remove = async () => {
    if (await confirmAction(`Delete change order #${order.number}?`, order.description)) await act(() => api.delete(url), "Change order deleted");
  };
  return [
    print,
    order.status === "draft" ? button("Delete", remove, "plain") : null,
    button("Edit", () => editChangeOrder(context, order), "plain"),
    order.status === "sent" ? button("Declined", () => act(() => api.post(`${url}/decline`), "Marked as declined"), "plain") : null,
    button(order.status === "sent" ? "Ask again" : "Ask customer", () => askCustomer(context, order)),
    button("Approve", () => approveChangeOrder(context, order), ""),
  ];
}

function editChangeOrder({ job, catalog }, order = null) {
  const url = `/jobs/${job.id}/change-orders`;
  const lines = lineEditor(catalog, order?.line_items, { credits: true });
  openForm({
    title: order ? `Edit change order #${order.number}` : "New change order",
    intro: order?.status === "sent" ? "The customer has the old version, so you will need to send it again."
      : "Work added to the job, or taken out, after the estimate was agreed.",
    wide: true,
    fields: [
      { name: "description", label: "What changed?", required: true, placeholder: "Replace rotted subfloor", value: order?.description },
      { name: "details", label: "Details, printed for the customer", type: "textarea", value: order?.details,
        placeholder: "What you found, what you will do, and what is not included" },
      { name: "reason", label: "Why", half: true, options: REASONS, value: order?.reason },
      { name: "days_added", label: "Days added to the job", type: "number", half: true, required: true, value: order?.days_added ?? 0 },
      { name: "answer_by", label: "Answer needed by", type: "date", half: true, value: order?.answer_by },
    ],
    extra: lines.node,
    save: async (values) => {
      const body = {
        ...values, details: values.details ?? "", days_added: Number(values.days_added),
        created: order?.created ?? today(), line_items: lines.read(),
      };
      if (order) await api.put(`${url}/${order.id}`, body);
      else await api.post(url, body);
      await refresh();
    },
  });
}

// What the change does to the price and the finish date, added up by the API.
function contractSums(change) {
  const row = (label, value, className = "") => [el("dt", { className }, label), el("dd", { className }, value)];
  return el("div", { className: "contract-sums" }, el("p", { className: "hint" }, "Before sales tax"), el("dl", {},
    row("Contract so far", money(change.contract_so_far)),
    row("This change", money(change.this_change)),
    row("New contract total", money(change.new_contract), "strong"),
    Number(change.tax_rate_pct) ? row(`This change with ${percent(change.tax_rate_pct)} sales tax`, money(change.this_change_with_tax)) : null,
    change.finish_after && change.finish_after !== change.finish_before
      ? row("Finish date", `${day(change.finish_before)} → ${day(change.finish_after)}`) : null));
}

// The buttons open the phone's own texting or email app with the message filled in.
async function askCustomer({ job, customer }, order) {
  const url = `/jobs/${job.id}/change-orders/${order.id}`;
  const change = await api.get(`${url}/contract`);
  const withTax = Number(change.tax_rate_pct) ? ` (${money(change.this_change_with_tax)} with sales tax)` : "";
  const message = [
    `Hi ${customer.name}, we need your OK on a change to ${job.name}.`,
    "", order.description, order.details,
    "", `Price: ${money(change.this_change)}${withTax}`,
    `New contract total, before tax: ${money(change.new_contract)}`,
    order.days_added ? `Adds ${days(order.days_added)} to the schedule.` : "",
    order.answer_by ? `Please let us know by ${day(order.answer_by)}.` : "",
    "", "Reply YES to approve, or call with any questions.",
  ].filter((line, index, all) => line || all[index - 1]).join("\n");  // at most one empty line in a row

  const dialog = openDialog([
    el("h2", {}, `Ask ${customer.name}`),
    el("p", { className: "prose message" }, message),
    el("div", { className: "actions left" }, contactButtons(
      { ...customer, phone: customer.phones[0] }, { message, subject: `Change order #${order.number}: ${order.description}` })),
    customer.phones.length || customer.email ? null : el("p", { className: "hint" }, "No phone or email on file for this customer."),
    el("p", { className: "hint" }, "To attach the full document, open Print and save it as a PDF."),
    el("div", { className: "form-buttons" },
      button("Close", () => dialog.close()),
      button("Mark as sent", () => { dialog.close(); act(() => api.post(`${url}/send`), "Marked as sent"); }, "")),
  ]);
}

async function approveChangeOrder({ job, customer }, order) {
  const url = `/jobs/${job.id}/change-orders/${order.id}`;
  const change = await api.get(`${url}/contract`);
  const pad = signaturePad();
  // Prices only, never our costs: the customer reads this screen before signing.
  openForm({
    title: `Change order #${order.number}: ${order.description}`,
    before: [order.details ? el("p", { className: "prose" }, order.details) : null, contractSums(change)],
    fields: [
      { name: "approved_by", label: "Who approved it, and how?", required: true, half: true, value: customer.name, placeholder: "Pat Smith, by text" },
      { name: "approved_on", label: "Date", type: "date", required: true, half: true, value: today() },
    ],
    extra: el("div", { className: "lines" }, el("h3", {}, "Signature"),
      el("p", { className: "hint" }, "If the customer is with you, hand them the phone to sign. Otherwise leave it empty."), pad.node),
    submit: "Approve",
    save: async (values) => { await api.post(`${url}/approve`, { ...values, signature: pad.read() }); await refresh(); },
  });
}

function billChangeOrder({ job, estimates }, order) {
  openForm({
    title: `Invoice "${order.description}"`,
    intro: "Makes an invoice for this change order alone. To add it to a progress invoice, invoice the estimate instead.",
    submit: "Create invoice",
    fields: [
      { name: "tax_rate_pct", label: "Sales tax %", type: "decimal", required: true, half: true, value: estimates.at(-1)?.tax_rate_pct },
      { name: "net_days", label: "Days to pay", type: "number", required: true, half: true, value: 30 },
    ],
    save: async (values) => {
      await api.post(`/jobs/${job.id}/invoice`, {
        change_order_ids: [order.id], tax_rate_pct: values.tax_rate_pct, net_days: Number(values.net_days), issued: today(),
      });
      await refresh();
    },
  });
}
