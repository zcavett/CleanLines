// A job's photos: taking them, finding them and looking at them.

import { act } from "../actions.js";
import { api } from "../api.js";
import { button, card, el, empty, errorText, link, localIso, mapLink, moment, showError, showMessage, words } from "../dom.js";
import { confirmAction, openDialog } from "../forms.js";
import { refresh } from "../main.js";
import { cover } from "./jobs.js";

const PHASES = ["before", "during", "after", "issue"];

// Kept while moving between screens, so a whole walk-through can be shot as "before".
let uploadPhase = "";
let shownPhase = "";

// A row of buttons where one is on. onPick gets the chosen value; "" means none.
function phasePicker(current, noneLabel, onPick) {
  return el("div", { className: "chips" }, ["", ...PHASES].map((phase) => {
    const chip = button(phase ? words(phase) : noneLabel, () => onPick(phase), `chip ${phase}`);
    chip.setAttribute("aria-pressed", phase === current);
    return chip;
  }));
}

export async function photosTab(body, job) {
  const gallery = el("div", {});
  const drawGallery = async () => gallery.replaceChildren(photosCard(job, await api.get(`/jobs/${job.id}/photos`)));
  const progress = el("div", { className: "upload-progress", role: "status" });

  // Two inputs, because capture="environment" opens the back camera at once but then does not
  // let you choose existing pictures.
  const camera = el("input", { type: "file", accept: "image/*", hidden: true });
  camera.setAttribute("capture", "environment");
  const library = el("input", { type: "file", accept: "image/*,.heic,.heif", multiple: true, hidden: true });
  for (const input of [camera, library]) {
    input.onchange = () => {
      const files = [...input.files];
      input.value = "";  // so that choosing the same file again still counts as a change
      if (files.length) uploadAll(job, files, progress, drawGallery);
    };
  }

  const picker = el("div", {});
  const drawPicker = () => picker.replaceChildren(phasePicker(uploadPhase, "No phase", (phase) => { uploadPhase = phase; drawPicker(); }));
  drawPicker();

  body.append(
    el("section", { className: "card capture" },
      el("div", {}, el("p", { className: "hint" }, "New photos are"), picker),
      el("div", { className: "capture-buttons" },
        button("Take photo", () => camera.click(), ""), button("Choose photos", () => library.click()), camera, library),
      progress),
    gallery);
  await drawGallery();
}

function photosCard(job, photos) {
  const shown = shownPhase ? photos.filter((photo) => photo.phase === shownPhase) : photos;
  const grid = shown.length
    ? el("div", { className: "photo-grid" }, shown.map((photo, index) =>
      el("button", { type: "button", className: "photo", onclick: () => openViewer(job, shown, index) },
        el("img", { src: photo.urls.thumb, alt: photo.caption || "Jobsite photo", loading: "lazy" }),
        photo.phase ? el("b", { className: `pill ${photo.phase}` }, words(photo.phase)) : null,
        el("span", {}, photo.caption || moment(photo.taken_at)))))
    : empty(photos.length ? "No photos in this phase." : "No photos yet. Take one now, before the work starts.");

  return card(`${photos.length} photo${photos.length === 1 ? "" : "s"}`,
    photos.length ? link("Print report", `/print/photos/${job.id}`) : null,
    photos.length ? phasePicker(shownPhase, "All", (phase) => { shownPhase = phase; refresh(); }) : null,
    grid);
}

// ---------------------------------------------------------------------------
// The job's picture, shown on the board and at the top of the job page
// ---------------------------------------------------------------------------

async function setCover(job, choice, photoId = null) {
  const done = { latest: "Showing the latest photo", photo: "Job picture changed", none: "Job picture removed" }[choice];
  await act(() => api.put(`/jobs/${job.id}/cover`, { choice, photo_id: photoId }), done);
}

// The picture at the top of the job page. Tapping it lets you change it.
export function coverButton(job, photos, current) {
  const node = el("button", { type: "button", className: "cover-button", title: "Change the job's picture",
    onclick: () => (photos.length ? openCoverPicker(job, photos, current) : (location.hash = `#/jobs/${job.id}/photos`)) },
    cover(current.url, job.name), el("span", { className: "change" }, photos.length ? "Change" : "Add"));
  node.ariaLabel = photos.length ? "Change the job's picture" : "Add photos";
  return node;
}

function openCoverPicker(job, photos, current) {
  const choose = (...choice) => { dialog.close(); setCover(job, ...choice); };
  const option = (value, label) => {
    const node = button(label, () => choose(value), "chip");
    node.setAttribute("aria-pressed", current.choice === value);
    return node;
  };
  const dialog = openDialog([
    el("h2", {}, "Job picture"),
    el("p", { className: "hint" }, "Shown on the job board and at the top of this page. Pick a photo, or:"),
    el("div", { className: "chips" }, option("latest", "Always the latest photo"), option("none", "No picture")),
    el("div", { className: "photo-grid" }, photos.map((photo) => {
      const node = el("button", { type: "button", className: "photo", onclick: () => choose("photo", photo.id) },
        el("img", { src: photo.urls.thumb, alt: photo.caption || "Jobsite photo", loading: "lazy" }),
        el("span", {}, photo.caption || moment(photo.taken_at)));
      node.setAttribute("aria-pressed", current.choice === "photo" && current.photo_id === photo.id);
      return node;
    })),
    el("div", { className: "form-buttons" }, button("Cancel", () => dialog.close())),
  ], "wide");
}

// One request per photo, one at a time: on bad signal a failure then costs one photo, not all of
// them. Sending a photo that did arrive again is harmless, since the API recognises it.
async function uploadAll(job, files, progress, drawGallery) {
  const failed = [];
  let problem = "";
  for (const [index, file] of files.entries()) {
    progress.replaceChildren(`Uploading ${index + 1} of ${files.length}`, el("progress", { max: files.length, value: index }));
    const form = new FormData();
    form.append("photo", file);
    if (uploadPhase) form.append("phase", uploadPhase);
    form.append("taken_at", localIso(new Date(file.lastModified)));
    try {
      await api.upload(`/jobs/${job.id}/photos`, form);
    } catch (error) {
      failed.push(file);
      problem = errorText(error);
    }
  }
  const saved = files.length - failed.length;
  if (failed.length) {
    progress.replaceChildren(
      el("span", { className: "bad" }, `${failed.length} of ${files.length} did not upload. ${problem}`),
      button("Try again", () => uploadAll(job, failed, progress, drawGallery)));
    // Redraw only the gallery, so the message and the "Try again" button above stay.
    if (saved) await drawGallery().catch(showError);
    return;
  }
  // The user may have gone to another screen during a long upload. refresh() redraws whichever
  // screen is open, so this is right either way.
  await refresh();
  showMessage(`${saved} photo${saved === 1 ? "" : "s"} uploaded`);
}

function openViewer(job, photos, index) {
  let changed = false;
  const dialog = el("dialog", { className: "viewer" });
  dialog.addEventListener("close", () => { dialog.remove(); if (changed) refresh(); });

  const draw = () => {
    const photo = photos[index];
    const url = `/jobs/${job.id}/photos/${photo.id}`;
    const save = async (changes) => {
      try {
        Object.assign(photo, await api.patch(url, changes));
        changed = true;
        draw();
      } catch (error) {
        status.textContent = errorText(error);
      }
    };
    const move = (step) => { index = (index + step + photos.length) % photos.length; draw(); };
    dialog.onkeydown = (event) => {
      if (event.target.tagName === "INPUT") return;  // arrows move the cursor while typing
      if (event.key === "ArrowLeft") move(-1);
      if (event.key === "ArrowRight") move(1);
    };
    const status = el("p", { className: "bad" });
    const caption = el("input", { value: photo.caption, placeholder: "Add a caption", ariaLabel: "Caption" });
    caption.onchange = () => save({ caption: caption.value.trim() });

    dialog.replaceChildren(
      el("div", { className: "viewer-image" },
        el("img", { src: photo.urls.display, alt: photo.caption || "Jobsite photo" }),
        photos.length > 1 ? [button("‹", () => move(-1), "previous"), button("›", () => move(1), "next")] : null),
      el("div", { className: "viewer-side" },
        caption,
        phasePicker(photo.phase ?? "", "No phase", (phase) => save({ phase: phase || null })),
        el("p", { className: "hint" }, `Taken ${moment(photo.taken_at)}. Uploaded by ${photo.uploaded_by}.`),
        photo.latitude !== null ? el("p", { className: "hint" }, "Location: ", mapLink(`${photo.latitude},${photo.longitude}`)) : null,
        status,
        button("Use as job picture", () => { changed = false; dialog.close(); setCover(job, "photo", photo.id); }),
        el("div", { className: "form-buttons" },
          button("Delete", async () => {
            if (!(await confirmAction("Delete this photo?"))) return;
            changed = false;  // act() refreshes
            dialog.close();
            await act(() => api.delete(url), "Photo deleted");
          }, "danger"),
          el("a", { href: photo.urls.original, download: photo.original_filename, className: "button secondary" }, "Download"),
          button("Close", () => dialog.close(), ""))));
    const [previous, next] = dialog.querySelectorAll(".viewer-image button");
    if (previous) { previous.ariaLabel = "Previous photo"; next.ariaLabel = "Next photo"; }
  };

  draw();
  document.body.append(dialog);
  dialog.showModal();
}
