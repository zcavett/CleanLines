// A box to sign in with a finger or a mouse. Returns { node, read }. read() gives the drawing as
// a PNG "data URL" (the file written out as text), or null while nothing is drawn.

import { button, el } from "./dom.js";

export function signaturePad() {
  const canvas = el("canvas", { className: "signature-pad", ariaLabel: "Sign here" });
  const pen = canvas.getContext("2d");
  let signed = false;

  // A canvas has its own number of pixels, apart from its size on the screen. Matching the two,
  // times the screen's pixel density, keeps the line sharp and under the finger. This waits for
  // the first touch because the box has no size until the pop-up is open.
  function prepare() {
    const { width, height } = canvas.getBoundingClientRect();
    const density = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * density);  // setting the size also wipes the canvas
    canvas.height = Math.round(height * density);
    pen.scale(density, density);
    pen.lineWidth = 2.5;
    pen.lineCap = pen.lineJoin = "round";
    pen.strokeStyle = "#1d2327";
  }

  // "Pointer" events cover a finger, a stylus and a mouse alike.
  canvas.onpointerdown = (event) => {
    if (!signed) prepare();
    signed = true;
    canvas.setPointerCapture(event.pointerId);  // keep following it outside the box
    pen.beginPath();
    pen.moveTo(event.offsetX, event.offsetY);
    pen.lineTo(event.offsetX, event.offsetY);  // so that a dot shows up too
    pen.stroke();
  };
  canvas.onpointermove = (event) => {
    if (!canvas.hasPointerCapture(event.pointerId)) return;
    pen.lineTo(event.offsetX, event.offsetY);
    pen.stroke();
  };

  const clear = () => { pen.clearRect(0, 0, canvas.width, canvas.height); signed = false; };
  return {
    node: el("div", { className: "signature-box" }, canvas, button("Clear", clear, "plain")),
    read: () => (signed ? canvas.toDataURL("image/png") : null),
  };
}
