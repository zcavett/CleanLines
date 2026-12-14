import { act } from "../actions.js";
import { api } from "../api.js";
import { button, el, empty, money, percent, table, words } from "../dom.js";
import { confirmAction, openForm } from "../forms.js";
import { refresh } from "../main.js";

function editItem(item = null) {
  openForm({
    title: item ? `Edit ${item.name}` : "New catalog item",
    intro: item ? "Estimates already written keep their old prices." : "",
    fields: [
      { name: "name", label: "Name", required: true, value: item?.name },
      { name: "kind", label: "Kind", half: true, value: item?.kind ?? "service", options: [["service", "Service"], ["material", "Material"]] },
      { name: "unit", label: "Unit", half: true, required: true, value: item?.unit, placeholder: "hour, each, sq ft" },
      { name: "cost", label: "Your cost", type: "decimal", half: true, required: true, value: item?.cost },
      { name: "markup_pct", label: "Markup %", type: "decimal", half: true, value: item?.markup_pct },
    ],
    save: async (values) => {
      const body = { ...values, markup_pct: values.markup_pct ?? "0" };
      if (item) await api.put(`/catalog/${item.id}`, body);
      else await api.post("/catalog", body);
      await refresh();
    },
  });
}

export async function catalogPage(view) {
  const items = await api.get("/catalog");
  const remove = async (item) => {
    if (await confirmAction(`Delete ${item.name}?`)) await act(() => api.delete(`/catalog/${item.id}`), "Item deleted");
  };
  view.append(
    el("div", { className: "page-head" }, el("h1", {}, "Catalog"), button("New item", () => editItem(), "")),
    el("section", { className: "card" }, items.length
      ? table([["Name"], ["Kind"], ["Unit"], ["Cost", "num"], ["Markup", "num"], ["Price", "num"], ["", "num"]], items.map((item) => [
        item.name, words(item.kind), item.unit, money(item.cost), percent(item.markup_pct), money(item.price),
        el("div", { className: "actions" }, button("Edit", () => editItem(item), "plain"), button("Delete", () => remove(item), "plain"))]))
      : empty("Add the labor and materials you sell, and estimates take seconds to write.")));
}
