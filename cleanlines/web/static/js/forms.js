// Pop-up forms and confirmations, built on the browser's own <dialog> element, which handles
// the Escape key and keeps keyboard focus inside.

import { button, el, errorText, money } from "./dom.js";
import { picker } from "./picker.js";

export function openDialog(content, className = "") {
  const dialog = el("dialog", { className }, content);
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

// options: [["", "No preference"], ["phone", "Call"]]
export function select(name, options, value = "", required = false) {
  const node = el("select", { name, required }, options.map(([id, label]) => el("option", { value: id }, label)));
  node.value = value ?? "";
  return node;
}

function buildInput(field) {
  const { name, type = "text", options, value = "", required = false, placeholder = "" } = field;
  if (options) return select(name, options, value, required);
  if (type === "textarea") return el("textarea", { name, required, placeholder, rows: 3, value: value ?? "" });
  if (type === "decimal") return el("input", { name, required, placeholder, inputMode: "decimal", autocomplete: "off", value: value ?? "" });
  return el("input", { name, type, required, placeholder, value: value ?? "" });
}

function buildField(field) {
  const className = field.half ? "half" : "";
  if (field.suggestions) {
    const { node } = picker({
      name: field.name, label: field.label, items: field.suggestions, text: field.value ?? "",
      placeholder: field.placeholder, freeText: true, required: field.required ?? false,
    });
    if (className) node.classList.add(className);
    return node;
  }
  return el("label", { className }, field.label, buildInput(field), field.hint ? el("small", {}, field.hint) : null);
}

// Show a form and call save(values) when it is submitted. If the API refuses, the message
// appears in the form and nothing typed is lost.
//
// fields: [{ name, label, type, options, value, required, half }]. Empty ones become null.
//         suggestions: [{ id, label, detail }] makes it a text box that offers these while typing.
// before: something to show above the fields, such as a picker.
// extra: anything else to show under the fields, such as the line editor.
export function openForm({ title, intro, before, fields, extra, submit = "Save", save, wide = false }) {
  const error = el("p", { className: "form-error", role: "alert", hidden: true });
  const submitButton = el("button", { type: "submit" }, submit);
  const form = el("form", {},
    el("h2", {}, title),
    intro ? el("p", { className: "hint" }, intro) : null,
    before,
    el("div", { className: "fields" }, fields.map(buildField)),
    extra,
    error,
    el("div", { className: "form-buttons" }, button("Cancel", () => dialog.close()), submitButton));
  const dialog = openDialog(form, wide ? "wide" : "");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = {};
    for (const { name } of fields) values[name] = form.elements[name].value.trim() || null;
    submitButton.disabled = true;  // a second tap must not save twice
    error.hidden = true;
    try {
      await save(values);
      dialog.close();
    } catch (problem) {
      error.textContent = errorText(problem);
      error.hidden = false;
    } finally {
      submitButton.disabled = false;
    }
  });
}

// await confirmAction(...) gives true or false.
export function confirmAction(question, detail, label = "Delete", className = "danger") {
  return new Promise((resolve) => {
    let answer = false;
    const dialog = openDialog([
      el("h2", {}, question),
      detail ? el("p", {}, detail) : null,
      el("div", { className: "form-buttons" },
        button("Cancel", () => dialog.close()),
        button(label, () => { answer = true; dialog.close(); }, className)),
    ]);
    dialog.addEventListener("close", () => resolve(answer));
  });
}

// Rows of line items for estimates and change orders. Each is a catalog item or typed in.
// Returns { node, read }: put node in the form, and call read() for the lines to send.
// credits: also offer "Add credit", for work taken out. The amount is typed as a plain number and
// sent as a negative cost without markup, so nobody has to think about minus signs.
export function lineEditor(catalog, lines = [], { credits = false } = {}) {
  const rows = el("div", {});
  const readers = new Map();  // row -> its picker's read()
  const readCredit = new Map();  // row -> its line, for credits

  const addRow = (line = {}) => {
    const field = (name, label, value, props = {}) => {
      const input = el("input", { value: value ?? "", "ariaLabel": label, placeholder: label, autocomplete: "off", ...props });
      input.dataset.name = name;
      return input;
    };
    const typed = [
      field("unit_cost", "Your cost", line.unit_cost, { inputMode: "decimal" }),
      field("markup_pct", "Markup %", line.markup_pct, { inputMode: "decimal" }),
    ];
    // The API copies a catalog item's name and prices, so those boxes are not needed then.
    const showTyped = ({ id }) => typed.forEach((input) => (input.hidden = id !== null));
    const item = picker({
      label: "Item", placeholder: "Search the catalog, or type your own", freeText: true, onChange: showTyped,
      items: catalog.map((c) => ({ id: c.id, label: c.name, detail: `${money(c.price)} per ${c.unit}` })),
      value: line.catalog_item_id ?? null, text: line.description ?? "",
    });
    const taxable = el("input", { type: "checkbox", checked: line.taxable ?? true });
    taxable.dataset.name = "taxable";
    const row = el("div", { className: "line-row" },
      item.node, typed, field("quantity", "Qty", line.quantity, { inputMode: "decimal", required: true }),
      el("label", { className: "check" }, taxable, "Tax"),
      button("✕", () => row.remove(), "plain"));
    row.querySelector("button").ariaLabel = "Remove line";
    showTyped(item.read());
    readers.set(row, item.read);
    rows.append(row);
  };

  const addCredit = (line = {}) => {
    const what = el("input", { value: line.description ?? "", placeholder: "Credit for what?", ariaLabel: "Credit for", required: true, autocomplete: "off" });
    const amount = el("input", { value: line.unit_cost ? String(line.unit_cost).replace("-", "") : "", placeholder: "Amount", ariaLabel: "Credit amount", inputMode: "decimal", required: true, pattern: "[0-9]+([.][0-9]{1,2})?", title: "An amount such as 150 or 150.00", autocomplete: "off" });
    const taxable = el("input", { type: "checkbox", checked: line.taxable ?? true });
    const row = el("div", { className: "line-row credit" }, el("b", {}, "Credit"), what, amount, el("label", { className: "check" }, taxable, "Tax"),
      button("✕", () => row.remove(), "plain"));
    row.querySelector("button").ariaLabel = "Remove credit";
    readCredit.set(row, () => ({
      description: what.value.trim(), quantity: "1", unit_cost: `-${amount.value.trim()}`, markup_pct: "0", taxable: taxable.checked }));
    rows.append(row);
  };
  const isCredit = (line) => Number(line.unit_cost) < 0 && Number(line.quantity) === 1 && !Number(line.markup_pct);

  for (const line of lines.length ? lines : [{}]) {
    if (credits && isCredit(line)) addCredit(line);
    else addRow(line);
  }
  return {
    node: el("div", { className: "lines" }, el("h3", {}, "Lines"), rows,
      el("div", { className: "actions left" }, button("Add line", () => addRow()), credits ? button("Add credit", () => addCredit()) : null)),
    read: () => [...rows.children].map((row) => {
      if (readCredit.has(row)) return readCredit.get(row)();
      const input = (name) => row.querySelector(`[data-name=${name}]`);
      const value = (name) => input(name).value.trim();
      const shared = { quantity: value("quantity"), taxable: input("taxable").checked };
      const item = readers.get(row)();
      if (item.id !== null) return { ...shared, catalog_item_id: item.id };
      return {
        ...shared, description: item.text || null, unit_cost: value("unit_cost") || null,
        markup_pct: value("markup_pct") || "0",
      };
    }),
  };
}
