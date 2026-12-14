// A job's expenses and their receipts.

import { act } from "../actions.js";
import { api } from "../api.js";
import { button, card, day, el, empty, errorText, moment, money, table, today, words } from "../dom.js";
import { confirmAction, openForm } from "../forms.js";
import { refresh } from "../main.js";

const CATEGORIES = ["materials", "labor", "subcontractor", "equipment", "permits", "disposal", "other"];

export function expensesCard(job) {
  const without = job.expenses.filter((expense) => !expense.receipts.length).length;
  const remove = async (expense) => {
    const detail = [money(expense.amount), expense.receipts.length ? "Its receipts are deleted too." : ""].filter(Boolean).join(". ");
    if (await confirmAction(`Delete ${expense.description}?`, detail)) {
      await act(() => api.delete(`/jobs/${job.id}/expenses/${expense.id}`), "Expense deleted");
    }
  };
  return card("Expenses", button("Add expense", () => addExpense(job)), job.expenses.length
    ? [
      without ? el("p", { className: "hint" }, `${without} of ${job.expenses.length} without a receipt`) : null,
      table([["Date"], ["Expense"], ["Category"], ["Receipt"], ["Amount", "num"], ["", "num"]], job.expenses.map((expense) => [
        day(expense.spent_on),
        [expense.description, expense.vendor ? el("div", { className: "hint" }, expense.vendor) : null],
        words(expense.category),
        el("div", { className: "receipts" },
          expense.receipts.map((receipt) => receiptButton(job, expense, receipt)),
          button(expense.receipts.length ? "Add" : "Add receipt", () => addReceipts(job, expense), "plain")),
        money(expense.amount), button("Delete", () => remove(expense), "plain")])),
    ]
    : empty("No expenses yet. Add receipts as you go and the job's margin stays current."));
}

// "Take picture" and "Choose files", with a list of what was picked so far.
// Returns { node, uploadTo }. uploadTo(url) sends the files one at a time, taking each off the list
// once it has arrived, so trying again after a lost signal sends only the rest.
function receiptChooser() {
  let files = [];
  const list = el("ul", { className: "chosen" });
  const draw = () => list.replaceChildren(...files.map((file) => {
    const drop = button("✕", () => { files = files.filter((other) => other !== file); draw(); }, "plain");
    drop.ariaLabel = `Remove ${file.name}`;
    return el("li", {}, el("span", {}, file.name), drop);
  }));

  // Two inputs for the same reason as in photos.js: capture opens the camera at once, but then
  // there is no way to choose a file.
  const camera = el("input", { type: "file", accept: "image/*", hidden: true });
  camera.setAttribute("capture", "environment");
  const library = el("input", { type: "file", accept: "image/*,.heic,.heif,application/pdf", multiple: true, hidden: true });
  for (const input of [camera, library]) {
    input.onchange = () => {
      files.push(...input.files);
      input.value = "";  // so that choosing the same file again still counts as a change
      draw();
    };
  }

  const node = el("div", { className: "receipt-chooser" },
    el("h3", {}, "Receipt"),
    el("div", { className: "actions" },
      button("Take picture", () => camera.click()), button("Choose files", () => library.click()), camera, library),
    el("p", { className: "hint" }, "Photos or PDFs. Add more than one for a long receipt."),
    list);
  const uploadTo = async (url) => {
    while (files.length) {
      const form = new FormData();
      form.append("receipt", files[0]);
      await api.upload(url, form);
      files.shift();
      draw();
    }
  };
  return { node, uploadTo, isEmpty: () => files.length === 0 };
}

function addExpense(job) {
  const chooser = receiptChooser();
  let expense = null;  // set once it is saved, so that trying again does not add it twice
  openForm({
    title: "Add an expense",
    fields: [
      { name: "description", label: "What was it?", required: true },
      { name: "amount", label: "Amount", type: "decimal", required: true, half: true },
      { name: "spent_on", label: "Date", type: "date", value: today(), required: true, half: true },
      { name: "vendor", label: "Store or sub", half: true },
      { name: "category", label: "Category", half: true, value: "materials", options: CATEGORIES.map((c) => [c, words(c)]) },
    ],
    extra: chooser.node,
    save: async (values) => {
      if (!expense) {
        expense = await api.post(`/jobs/${job.id}/expenses`, values);
        // The details are saved now. Typing in them would change nothing, so do not allow it.
        for (const input of chooser.node.closest("form").querySelectorAll(".fields input, .fields select")) input.disabled = true;
      }
      try {
        await chooser.uploadTo(`/jobs/${job.id}/expenses/${expense.id}/receipts`);
      } catch (error) {
        await refresh();  // shows the new expense behind the form
        // fetch() throws a TypeError when the server cannot be reached at all.
        const reason = error instanceof TypeError ? "Check your connection." : errorText(error);
        throw new Error(`The expense is saved, but a receipt did not upload. ${reason} Press Save to try again, or remove the file.`);
      }
      await refresh();
    },
  });
}

function addReceipts(job, expense) {
  const chooser = receiptChooser();
  openForm({
    title: "Add a receipt", intro: `${expense.description}, ${money(expense.amount)}`,
    fields: [], extra: chooser.node, submit: "Upload",
    save: async () => {
      if (chooser.isEmpty()) throw new Error("Take a picture or choose a file first.");
      await chooser.uploadTo(`/jobs/${job.id}/expenses/${expense.id}/receipts`);
      await refresh();
    },
  });
}

function receiptButton(job, expense, receipt) {
  const node = el("button", { type: "button", className: "receipt", onclick: () => openReceipt(job, expense, receipt) },
    receipt.urls.thumb ? el("img", { src: receipt.urls.thumb, alt: "", loading: "lazy" }) : "PDF");
  node.ariaLabel = `Receipt for ${expense.description}`;
  return node;
}

function openReceipt(job, expense, receipt) {
  const { urls } = receipt;
  const openPdf = el("a", { href: urls.original, target: "_blank", rel: "noopener", className: "button" }, "Open PDF");
  const remove = async () => {
    if (!(await confirmAction("Delete this receipt?", "It cannot be brought back."))) return;
    dialog.close();
    await act(() => api.delete(`/jobs/${job.id}/expenses/${expense.id}/receipts/${receipt.id}`), "Receipt deleted");
  };
  const close = button("Close", () => dialog.close(), "");
  close.autofocus = true;  // otherwise the pop-up starts on its first button, Delete
  const dialog = el("dialog", { className: "viewer" },
    el("div", { className: "viewer-image" },
      urls.display ? el("img", { src: urls.display, alt: `Receipt for ${expense.description}` }) : openPdf),
    el("div", { className: "viewer-side" },
      el("h2", {}, expense.description),
      el("dl", {},
        el("dt", {}, "Amount"), el("dd", {}, money(expense.amount)),
        el("dt", {}, "Date"), el("dd", {}, day(expense.spent_on)),
        expense.vendor ? [el("dt", {}, "Store or sub"), el("dd", {}, expense.vendor)] : null,
        el("dt", {}, "File"), el("dd", {}, receipt.original_filename)),
      el("p", { className: "hint" }, `Uploaded by ${receipt.uploaded_by}, ${moment(receipt.uploaded_at)}.`),
      el("div", { className: "form-buttons" },
        button("Delete", remove, "danger"),
        el("a", { href: urls.original, download: receipt.original_filename, className: "button secondary" }, "Download"),
        close)));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}
