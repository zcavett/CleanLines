// Reaching customers and subs the way they prefer. The links open the phone's or computer's own
// calling, texting or email app; CleanLines does not send anything itself.

import { el, link } from "./dom.js";

const LABELS = { phone: "Call", text: "Text", email: "Email" };

// For a form: the choices of a "Prefers" <select>.
export const PREFERENCES = [["", "No preference"], ...Object.entries(LABELS)];

export function preference(person) {
  return LABELS[person.preferred_contact] ?? "";
}

// One button for each way we can reach this person, the one they prefer first.
// message and subject are filled in for texts and emails.
export function contactButtons({ phone, email, preferred_contact: preferred }, { message = "", subject = "" } = {}) {
  const body = encodeURIComponent(message);
  const links = {
    phone: phone && `tel:${phone}`,
    text: phone && `sms:${phone}${message ? `?&body=${body}` : ""}`,
    email: email && `mailto:${email}${message ? `?subject=${encodeURIComponent(subject)}&body=${body}` : ""}`,
  };
  return Object.keys(LABELS)
    .filter((method) => links[method])
    .sort((a, b) => (b === preferred) - (a === preferred))  // true counts as 1, so preferred goes first
    .map((method) => {
      const node = link(LABELS[method], links[method], "button secondary");
      if (method === preferred) node.append(" ", el("small", {}, "preferred"));
      return node;
    });
}
