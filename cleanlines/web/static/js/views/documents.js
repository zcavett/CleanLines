// Estimates, change orders and invoices on a job's Money tab. The buttons shown for each one
// depend on its status; the API has the final say and refuses anything against the rules.

import { act } from "../actions.js";
import { api } from "../api.js";
import { button, card, day, el, empty, link, money, percent, pill, table, today, words } from "../dom.js";
import { confirmAction, lineEditor, openForm } from "../forms.js";
import { refresh } from "../main.js";

// Records refer to each other by id. People need the number: "Invoice #1001".
const numberOf = (records, id) => records.find((record) => record.id === id)?.number ?? "?";

// ---------------------------------------------------------------------------
// Estimates
// ---------------------------------------------------------------------------

function editEstimate({ job, customer, catalog, estimates }, estimate = null) {
  const lines = lineEditor(catalog, estimate?.line_items);
  openForm({
    title: estimate ? `Edit estimate #${estimate.number}` : `New estimate for ${customer.name}`,
    wide: true,
    fields: [
      { name: "tax_rate_pct", label: "Sales tax %", type: "decimal", half: true, value: estimate?.tax_rate_pct ?? estimates.at(-1)?.tax_rate_pct ?? "0" },
      { name: "valid_until", label: "Valid until", type: "date", half: true, value: estimate?.valid_until },
      { name: "notes", label: "Scope and terms, printed for the customer", type: "textarea", value: estimate?.notes },
    ],
    extra: lines.node,
    save: async (values) => {
      const body = {
        customer_id: customer.id, job_id: job.id, valid_until: values.valid_until, notes: values.notes ?? "",
        tax_rate_pct: values.tax_rate_pct ?? "0", line_items: lines.read(),
        ...(estimate ? { created: estimate.created } : {}),
      };
      if (estimate) await api.put(`/estimates/${estimate.id}`, body);
      else await api.post("/estimates", body);
      await refresh();
    },
  });
}

function approveEstimate(estimate, customer) {
  openForm({
    title: `Approve estimate #${estimate.number}`,
    intro: `${money(estimate.totals.total)}. Once approved it is the contract and can no longer be edited.`,
    submit: "Approve",
    fields: [
      { name: "approved_by", label: "Who approved it, and how?", required: true, value: customer.name },
      { name: "approved_on", label: "Date", type: "date", required: true, value: today() },
    ],
    save: async (values) => { await api.post(`/estimates/${estimate.id}/approve`, values); await refresh(); },
  });
}

// How much of an estimate is not invoiced yet, for showing only. The API works it out itself.
function percentLeft(estimate, invoices) {
  const billed = invoices.filter((i) => i.estimate_id === estimate.id && i.status !== "void")
    .reduce((sum, invoice) => sum + Number(invoice.billed_pct), 0);
  return Math.round((100 - billed) * 100) / 100;
}

function invoiceEstimate(estimate, left, changeOrders) {
  const ready = changeOrders.filter((order) => order.approved && order.invoice_id === null);
  const boxes = ready.map((order) => el("input", { type: "checkbox", value: order.id }));
  openForm({
    title: `Invoice estimate #${estimate.number}`,
    intro: "Bill all of it, or part of it as a deposit or progress payment.",
    submit: "Create invoice",
    fields: [
      { name: "percent", label: "Percent to bill", type: "decimal", required: true, half: true, value: left, hint: `${left}% is left to invoice` },
      { name: "net_days", label: "Days to pay", type: "number", required: true, half: true, value: 30 },
    ],
    extra: ready.length ? el("div", { className: "lines" }, el("h3", {}, "Also bill these change orders"),
      ready.map((order, i) => el("label", { className: "check" }, boxes[i], `${order.description} (${money(order.subtotal)})`))) : null,
    save: async (values) => {
      await api.post(`/estimates/${estimate.id}/invoice`, {
        percent: values.percent, net_days: Number(values.net_days), issued: today(),
        change_order_ids: boxes.filter((box) => box.checked).map((box) => box.value),
      });
      await refresh();
    },
  });
}

export function estimatesCard(context) {
  const { customer, estimates, changeOrders, invoices } = context;
  const actions = (estimate) => {
    const url = `/estimates/${estimate.id}`;
    const left = percentLeft(estimate, invoices);
    const print = link("Print", `/print/estimate/${estimate.id}`, "button plain");
    const reopen = button("Reopen", () => act(() => api.post(`${url}/reopen`), "Estimate reopened"), "plain");
    if (estimate.status === "approved") {
      return [print, left === 100 ? reopen : null,
        left > 0 ? button("Invoice", () => invoiceEstimate(estimate, left, changeOrders), "") : el("span", { className: "hint" }, "Fully invoiced")];
    }
    if (estimate.status === "declined") return [print, reopen];
    return [
      print,
      button("Edit", () => editEstimate(context, estimate), "plain"),
      button("Declined", () => act(() => api.post(`${url}/decline`), "Marked as declined"), "plain"),
      estimate.status === "draft" ? button("Mark sent", () => act(() => api.post(`${url}/send`), "Marked as sent")) : null,
      button("Approve", () => approveEstimate(estimate, customer), ""),
    ];
  };
  return card("Estimates", button("New estimate", () => editEstimate(context)), estimates.length
    ? estimates.map((estimate) => document_(estimate, `Estimate #${estimate.number}`, actions(estimate), [
      `Created ${day(estimate.created)}`,
      estimate.approved_on && `approved ${day(estimate.approved_on)} by ${estimate.approved_by}`,
      `${money(estimate.totals.profit)} profit before expenses`]))
    : empty("No estimate yet. Price the work, then print it for the customer."));
}

// One estimate or invoice: a heading with its total, and the lines folded away underneath.
function document_(record, title, actions, facts, total = record.totals.total) {
  return el("article", { className: "document" },
    el("div", { className: "document-head" },
      el("div", {}, el("strong", {}, title), " ", pill(record.status), el("div", { className: "hint" }, facts.filter(Boolean).join(" · "))),
      el("strong", { className: "amount" }, money(total))),
    record.line_items.length ? el("details", {}, el("summary", {}, `${record.line_items.length} line${record.line_items.length > 1 ? "s" : ""}`),
      table([["Description"], ["Qty", "num"], ["Price", "num"]],
        record.line_items.map((line) => [line.description, Number(line.quantity), money(line.price)]))) : null,
    el("div", { className: "actions" }, actions));
}

// ---------------------------------------------------------------------------
// Change orders
// ---------------------------------------------------------------------------

export function changeOrdersCard({ job, estimates, changeOrders, invoices, catalog }) {
  const url = `/jobs/${job.id}/change-orders`;
  const add = () => {
    const lines = lineEditor(catalog);
    openForm({
      title: "New change order",
      intro: "Work added to the job after the estimate was agreed.",
      wide: true,
      fields: [{ name: "description", label: "What changed?", required: true, placeholder: "Replace rotted subfloor" }],
      extra: lines.node,
      save: async (values) => {
        await api.post(url, { description: values.description, created: today(), line_items: lines.read() });
        await refresh();
      },
    });
  };
  const bill = (order) => openForm({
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
  const remove = async (order) => {
    if (await confirmAction(`Delete "${order.description}"?`)) await act(() => api.delete(`${url}/${order.id}`), "Change order deleted");
  };

  return card("Change orders", button("New change order", add), changeOrders.length
    ? table([["Change"], ["Status"], ["Price", "num"], ["", "num"]], changeOrders.map((order) => [
      order.description,
      order.invoice_id ? `On invoice #${numberOf(invoices, order.invoice_id)}` : pill(order.approved ? "approved" : "pending"),
      money(order.subtotal),
      order.invoice_id ? null : el("div", { className: "actions" },
        button("Delete", () => remove(order), "plain"),
        order.approved ? button("Invoice", () => bill(order))
          : button("Approve", () => act(() => api.post(`${url}/${order.id}/approve`), "Change order approved")))]))
    : empty("None. Write down extra work here before doing it, so it gets paid."));
}

// ---------------------------------------------------------------------------
// Invoices
// ---------------------------------------------------------------------------

export function recordPayment(invoice) {
  openForm({
    title: `Payment on invoice #${invoice.number}`,
    submit: "Record payment",
    fields: [
      { name: "amount", label: "Amount", type: "decimal", required: true, half: true, value: invoice.balance },
      { name: "paid_on", label: "Date", type: "date", required: true, half: true, value: today() },
      {
        name: "method", label: "How", half: true, value: "check",
        options: ["check", "cash", "card", "bank_transfer", "other"].map((method) => [method, words(method)]),
      },
      { name: "reference", label: "Check number or reference", half: true },
    ],
    save: async (values) => {
      await api.post(`/invoices/${invoice.id}/payments`, { ...values, reference: values.reference ?? "" });
      await refresh();
    },
  });
}

export function invoicesCard({ estimates, invoices }) {
  const actions = (invoice) => {
    const url = `/invoices/${invoice.id}`;
    const print = link("Print", `/print/invoice/${invoice.id}`, "button plain");
    const voidIt = async () => {
      if (await confirmAction(`Void invoice #${invoice.number}?`, "The record stays, and the work can be invoiced again.", "Void it")) {
        await act(() => api.post(`${url}/void`), "Invoice voided");
      }
    };
    const deleteIt = async () => {
      if (await confirmAction(`Delete draft invoice #${invoice.number}?`)) await act(() => api.delete(url), "Invoice deleted");
    };
    if (invoice.status === "void" || invoice.status === "paid") return [print];
    return [
      print,
      invoice.status === "draft" ? button("Delete", deleteIt, "plain") : null,
      invoice.status !== "draft" && !invoice.payments.length ? button("Void", voidIt, "plain") : null,
      invoice.status === "draft" ? button("Mark sent", () => act(() => api.post(`${url}/send`), "Marked as sent")) : null,
      button("Record payment", () => recordPayment(invoice), ""),
    ];
  };
  const removePayment = async (invoice, payment) => {
    const question = `Remove the ${money(payment.amount)} payment?`;
    if (await confirmAction(question, "For a bounced check or a typing mistake.", "Remove")) {
      await act(() => api.delete(`/invoices/${invoice.id}/payments/${payment.id}`), "Payment removed");
    }
  };

  return card("Invoices", null, invoices.length
    ? invoices.map((invoice) => {
      const node = document_(invoice, `Invoice #${invoice.number}`, actions(invoice), [
        invoice.estimate_id && `${percent(invoice.billed_pct)} of estimate #${numberOf(estimates, invoice.estimate_id)}`,
        ...invoice.change_orders.map((order) => order.description),
        `due ${day(invoice.due)}`,
        invoice.payments.length && `${money(invoice.balance)} still owed`]);
      if (invoice.payments.length) {
        node.insertBefore(el("ul", { className: "payments" }, invoice.payments.map((payment) => el("li", {},
          `${day(payment.paid_on)}: ${money(payment.amount)} by ${words(payment.method).toLowerCase()}${payment.reference ? ` (${payment.reference})` : ""} `,
          button("Remove", () => removePayment(invoice, payment), "plain")))), node.lastChild);
      }
      return node;
    })
    : empty("No invoices yet. They are made from an approved estimate or change order."));
}
