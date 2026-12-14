import { act } from "../actions.js";
import { api } from "../api.js";
import { PREFERENCES, contactButtons, preference } from "../contact.js";
import { address, button, card, el, empty, link, mapLink, pill, showError, table } from "../dom.js";
import { confirmAction, openForm } from "../forms.js";
import { refresh } from "../main.js";
import { newJob } from "./jobs.js";

function editCustomer(customer = null) {
  const value = customer ?? {};
  openForm({
    title: customer ? `Edit ${customer.name}` : "New customer",
    fields: [
      { name: "name", label: "Name", required: true, value: value.name },
      { name: "phones", label: "Phone", type: "tel", half: true, value: value.phones?.join(", "), hint: "Separate several with commas" },
      { name: "email", label: "Email", type: "email", half: true, value: value.email },
      {
        name: "preferred_contact", label: "Prefers", half: true, value: value.preferred_contact,
        options: PREFERENCES,
      },
      { name: "referral", label: "Referred by", half: true, value: value.referral },
      { name: "street", label: "Street", value: value.street },
      { name: "city", label: "City", half: true, value: value.city },
      { name: "state", label: "State", half: true, value: value.state },
      { name: "postal_code", label: "ZIP", half: true, value: value.postal_code },
      { name: "notes", label: "Notes", type: "textarea", value: value.notes, placeholder: "Gate code, pets, best time to call" },
    ],
    save: async (values) => {
      const body = {
        ...values, notes: values.notes ?? "",
        phones: (values.phones ?? "").split(",").map((phone) => phone.trim()).filter(Boolean),
      };
      const saved = customer ? await api.put(`/customers/${customer.id}`, body) : await api.post("/customers", body);
      if (customer) await refresh();
      else location.hash = `#/customers/${saved.id}`;
    },
  });
}

export async function customersPage(view) {
  const list = el("div", {});
  async function drawList(search = "") {
    const customers = await api.get(`/customers?search=${encodeURIComponent(search)}`);
    list.replaceChildren(customers.length
      ? table([["Name"], ["Phone"], ["Email"], ["Prefers"], ["Address"]], customers.map((customer) => [
        link(customer.name, `#/customers/${customer.id}`),
        customer.phones.map((phone) => el("div", {}, link(phone, `tel:${phone}`))),
        customer.email ? link(customer.email, `mailto:${customer.email}`) : "", preference(customer), address(customer)]))
      : empty(search ? "No customers match that." : "No customers yet."));
  }
  const search = el("input", { type: "search", placeholder: "Search name, email, street", ariaLabel: "Search customers" });
  search.oninput = () => {
    clearTimeout(search.timer);
    search.timer = setTimeout(() => drawList(search.value.trim()).catch(showError), 250);
  };
  view.append(
    el("div", { className: "page-head" }, el("h1", {}, "Customers"), search, button("New customer", () => editCustomer(), "")),
    el("section", { className: "card" }, list));
  await drawList();
}

export async function customerPage(view, id) {
  const [customer, jobs] = await Promise.all([api.get(`/customers/${id}`), api.get(`/jobs?customer_id=${id}`)]);
  const remove = async () => {
    if (!(await confirmAction(`Delete ${customer.name}?`))) return;
    await act(async () => { await api.delete(`/customers/${id}`); location.hash = "#/customers"; }, "Customer deleted");
  };
  const fact = (label, value) => (value ? [el("dt", {}, label), el("dd", {}, value)] : null);
  view.append(
    el("div", { className: "job-head" }, el("div", {}, link("All customers", "#/customers", "back"), el("h1", {}, customer.name)),
      el("div", { className: "actions push" }, contactButtons({ ...customer, phone: customer.phones[0] }))),
    el("div", { className: "columns" },
      card("Contact", [button("Edit", () => editCustomer(customer)), button("Delete", remove, "danger")],
        el("dl", {},
          fact("Phone", customer.phones.length ? customer.phones.map((phone) => el("div", {}, link(phone, `tel:${phone}`))) : null),
          fact("Email", customer.email && link(customer.email, `mailto:${customer.email}`)),
          fact("Prefers", preference(customer)),
          fact("Address", address(customer) && mapLink(address(customer))),
          fact("Referred by", customer.referral),
          fact("Notes", customer.notes))),
      card("Jobs", button("New job", () => newJob([customer], customer.id)), jobs.length
        ? table([["Job"], ["Status"]], jobs.map((job) => [link(job.name, `#/jobs/${job.id}`), pill(job.status)]))
        : empty("No jobs for this customer yet."))));
}
