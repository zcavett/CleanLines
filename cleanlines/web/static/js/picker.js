// A type-to-search field: type a few letters, then pick from the matches with a tap, or with the
// arrow keys and Enter. Use it wherever a list can grow long (customers, catalog items). A short
// fixed list, such as a job's status, is better as a plain <select>.

import { el } from "./dom.js";

let nextId = 1;

// items:     [{ id, label, detail }]. detail is the small grey text; it is searched as well.
// value:     the id chosen at the start, if any.
// text:      what the box says at the start, when nothing is chosen.
// newLabel:  (text) => "Add ...". Adds a last choice for something that is not listed yet. text is
//            what was typed so far, perhaps nothing. Optional.
// freeText:  true if typing without picking anything is fine too.
// required:  false if the box may be left empty. Only makes sense together with freeText.
// name:      the input's name, for reading it as part of a form. Optional.
// onChange:  called with the result of read() after every change.
//
// Returns { node, read }. read() gives { id, text, isNew }; id is null unless an item is chosen.
export function picker({
  label, items, value = null, text = "", placeholder = "", newLabel = null, freeText = false,
  required = true, name = "", onChange = () => {},
}) {
  const id = `picker-${nextId++}`;
  let chosen = items.find((item) => item.id === value) ?? null;
  let isNew = false;  // true while the box holds the name of something to add
  let typed = false; // has the user typed since entering the box?
  let options = [];  // what the open list shows: [{ item }] or [{ item: null }] for "Add ..."
  let active = -1;   // which of them the arrow keys are on

  const input = el("input", { id, name, value: chosen?.label ?? text, placeholder, autocomplete: "off" });
  const list = el("ul", { id: `${id}-list`, hidden: true });
  // These attributes tell a screen reader that this is a text box with a list attached.
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", list.id);
  input.setAttribute("aria-expanded", "false");
  list.setAttribute("role", "listbox");

  const read = () => ({ id: chosen?.id ?? null, text: input.value.trim(), isNew });

  // A message set here stops the form from being submitted, and the browser shows it.
  function check() {
    const missing = !required ? false : freeText || isNew ? !input.value.trim() : !chosen;
    input.setCustomValidity(!missing ? ""
      : isNew ? "Type a name."
      : freeText ? "Pick an item or type a description." : "Pick one from the list.");
  }

  function close() {
    list.hidden = true;
    active = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function highlight(index) {
    active = index;
    [...list.children].forEach((node, i) => node.setAttribute("aria-selected", i === active));
    if (list.children[active]) {
      input.setAttribute("aria-activedescendant", list.children[active].id);
      list.children[active].scrollIntoView({ block: "nearest" });
    }
  }

  function open(search) {
    // Every word must appear somewhere, so "ruiz ana" finds Ana Ruiz.
    const words = search.toLowerCase().split(/\s+/).filter(Boolean);
    const matches = items.filter((item) => {
      const haystack = `${item.label} ${item.detail ?? ""}`.toLowerCase();
      return words.every((word) => haystack.includes(word));
    });
    options = matches.map((item) => ({ item }));
    if (newLabel && !isNew) options.push({ item: null });

    list.replaceChildren(...options.map(({ item }, index) => {
      const node = el("li", { id: `${id}-${index}`, className: item ? "" : "new" },
        item ? item.label : newLabel(search), item?.detail ? el("small", {}, item.detail) : null);
      node.setAttribute("role", "option");
      // mousedown comes before the box loses focus. Stopping it keeps the list open for the click.
      node.onmousedown = (event) => event.preventDefault();
      node.onclick = () => choose(index);
      return node;
    }));
    list.hidden = options.length === 0;
    input.setAttribute("aria-expanded", String(!list.hidden));
    // Where typing alone is fine, Enter must not swap the typed text for a match.
    highlight(freeText || isNew ? -1 : 0);
  }

  function choose(index) {
    chosen = options[index].item;
    isNew = chosen === null;
    if (chosen) input.value = chosen.label;
    else if (!typed) input.value = "";  // "Add a new ..." from the full list: now type the name
    typed = isNew;
    close();
    check();
    onChange(read());
  }

  input.oninput = () => {
    chosen = null;  // the text no longer matches what was picked
    typed = true;
    open(input.value.trim());
    check();
    onChange(read());
  };
  input.onfocus = () => {
    input.select();  // typing replaces the old choice
    typed = isNew;
    open(chosen || isNew ? "" : input.value.trim());
  };
  input.onclick = () => { if (list.hidden) open(chosen || isNew ? "" : input.value.trim()); };
  input.onblur = close;
  input.onkeydown = (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (list.hidden) open(chosen || isNew ? "" : input.value.trim());
      else if (options.length) {
        const step = event.key === "ArrowDown" ? 1 : -1;
        highlight(active === -1 && step === -1 ? options.length - 1 : (active + step + options.length) % options.length);
      }
    } else if (event.key === "Enter" && !list.hidden && active >= 0) {
      event.preventDefault();  // choose the item instead of submitting the form
      choose(active);
    } else if (event.key === "Escape" && !list.hidden) {
      event.preventDefault();  // close only the list, not the whole pop-up form
      close();
    }
  };

  check();
  // The list is outside the <label>: a tap inside a label also counts as a tap on its input.
  return { node: el("div", { className: "picker" }, el("label", { htmlFor: id }, label), input, list), read };
}
