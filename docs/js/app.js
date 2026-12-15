// Tool pages: read the picked files, hand them to the Python converters running
// in a Web Worker (WebAssembly) and show the result right on the page.
import { load as loadPlayer, play, stop } from "./preview.js";

const LIMITS = { midi: 10 * 2 ** 20, bmp: 20 * 2 ** 20, png: 10 * 2 ** 20 };

const form = document.getElementById("tool-form");
const tool = form.dataset.tool;
const status = document.getElementById("status");
const errorBox = document.getElementById("error");
const resultBox = document.getElementById("result");
const button = form.querySelector("button[type=submit]");

// ---- worker ---------------------------------------------------------------
let worker = null;
let nextId = 1;
const pending = new Map();

function call(toolName, args, transfer = []) {
  if (!worker) {
    worker = new Worker(new URL("./worker.js", import.meta.url));
    worker.onmessage = ({ data }) => {
      const entry = pending.get(data.id);
      if (!entry) return;
      pending.delete(data.id);
      if (data.failure) entry.reject(new Error(data.failure));
      else entry.resolve(data.result);
    };
    worker.onerror = (event) => {
      try { if (window.Sentry) window.Sentry.captureMessage("Worker failed: " + (event.message || "unknown"), "error"); } catch (e) {}
      for (const entry of pending.values()) entry.reject(new Error(event.message || "worker failed"));
      pending.clear();
      worker = null;
    };
  }
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, tool: toolName, args }, transfer);
  });
}

// start downloading the interpreter while the user picks a file
const idle = window.requestIdleCallback || ((fn) => setTimeout(fn, 500));
idle(() => {
  call("boot", {}).catch(() => {});
  loadPlayer().catch(() => {});
});

// ---- helpers --------------------------------------------------------------
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = !message;
}

async function readFile(file, limit) {
  if (!file || !file.size) return null;
  if (file.size > limit) throw new Error(`The file is too large (${limit / 2 ** 20} MB maximum).`);
  return new Uint8Array(await file.arrayBuffer());
}

let urls = [];
function blobUrl(bytes, type) {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  urls.push(url);
  return url;
}

function downloadLink(label, bytes, filename, type = "application/octet-stream") {
  return el("a", { className: "button", href: blobUrl(bytes, type), download: filename }, label);
}

// ---- results --------------------------------------------------------------
let activeButton = null;
function setPlaying(btn, playing, label = "Play") {
  btn.setAttribute("aria-pressed", String(playing));
  btn.textContent = playing ? "■ Stop" : `▶ ${label}`;
}

function playButton(mio) {
  const btn = el("button", { type: "button", className: "play" });
  setPlaying(btn, false);
  btn.addEventListener("click", async () => {
    if (activeButton === btn) {
      stop();
      setPlaying(btn, false);
      activeButton = null;
      return;
    }
    try {
      if (activeButton) setPlaying(activeButton, false);
      activeButton = btn;
      await play(mio);
      setPlaying(btn, true);
    } catch (err) {
      activeButton = null;
      status.textContent = "Playback is not available in this browser.";
      console.error(err);
    }
  });
  return btn;
}

function playAllButton(parts) {
  const btn = el("button", { type: "button", className: "playall" });
  setPlaying(btn, false, "Play whole song");
  let token = 0;
  btn.addEventListener("click", async () => {
    if (btn.getAttribute("aria-pressed") === "true") {
      token++;
      stop();
      setPlaying(btn, false, "Play whole song");
      return;
    }
    const mine = ++token;
    if (activeButton) { stop(); setPlaying(activeButton, false); activeButton = null; }
    try {
      setPlaying(btn, true);
      for (let i = 0; i < parts.length && mine === token; i++) {
        await play(parts[i].mio);
        await new Promise((resolve) => setTimeout(resolve, parts[i].seconds * 1000));
      }
      if (mine === token) { stop(); setPlaying(btn, false, "Play whole song"); }
    } catch (err) {
      setPlaying(btn, false, "Play whole song");
      status.textContent = "Playback is not available in this browser.";
      console.error(err);
    }
  });
  return btn;
}

function renderMidi(res) {
  const [first] = res.parts;
  const summary = `${first.bpm} BPM${first.swing ? ", swing" : ""}`;
  const nodes = [el("h2", {}, "Your MIDI has been converted.")];
  if (res.parts.length === 1) {
    nodes.push(
      el("p", { className: "lead" }, "Record name: ", el("strong", {}, first.name)),
      el("p", {}, `${summary}, ${first.bars} bars.`),
      el("p", {}, playButton(first.mio), " ", downloadLink("Download", first.mio, first.filename)),
    );
  } else {
    nodes.push(
      el("p", {}, `${summary}. This song is longer than one D.I.Y. record can hold (48 bars), so it was split into ${res.parts.length} parts. Import them one after another and play them in order.`),
    );
    const list = el("ul", { className: "parts" });
    for (const part of res.parts) {
      // plain "Part N": the circled digit in the record name is not drawn by every font
      list.append(el("li", { title: part.name },
        el("strong", {}, `Part ${part.number}`),
        el("span", { className: "muted" }, `${part.bars} bars`),
        playButton(part.mio),
        downloadLink(`Download part ${part.number}`, part.mio, part.filename)));
    }
    nodes.push(list, el("p", {}, playAllButton(res.parts)));
  }
  if (res.total_parts > res.parts.length) {
    nodes.push(el("p", {}, `Only the first ${res.parts.length} of ${res.total_parts} parts were converted.`));
  }
  return nodes;
}

function renderBmp(res) {
  const preview = el("img", {
    className: "preview pixel",
    alt: "Converted WarioWare D.I.Y. image",
    src: blobUrl(res.bmp, "image/bmp"),
  });
  return [
    el("h2", {}, "Your image has been converted."),
    el("p", {}, preview),
    el("p", {}, downloadLink("Download", res.bmp, res.filename, "image/bmp")),
  ];
}

function renderPng(res) {
  return [
    el("h2", {}, "Your comic has been converted."),
    el("p", { className: "lead" }, "Record name: ", el("strong", {}, res.name)),
    el("p", {}, downloadLink("Download", res.mio, res.filename)),
  ];
}

const RENDER = { midi: renderMidi, bmp: renderBmp, png: renderPng };

// ---- submit ---------------------------------------------------------------
async function collect() {
  const data = new FormData(form);
  if (tool === "midi") {
    const file = data.get("file");
    return [{ data: await readFile(file, LIMITS.midi), name: file.name }];
  }
  if (tool === "bmp") {
    return [{ data: await readFile(data.get("file"), LIMITS.bmp), size: String(data.get("size")) }];
  }
  const panels = {};
  for (let n = 1; n <= 4; n++) {
    const bytes = await readFile(data.get(`panel${n}`), LIMITS.png);
    if (bytes) panels[n] = bytes;
  }
  return [{ panels, name: String(data.get("name") || "comic") }];
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  showError("");
  resultBox.hidden = true;
  button.disabled = true;
  status.textContent = "Converting… (the first run downloads the converter, about 10 MB)";
  try {
    const [args] = await collect();
    const transfer = [];
    if (args.data) transfer.push(args.data.buffer);
    for (const bytes of Object.values(args.panels || {})) transfer.push(bytes.buffer);
    const res = await call(tool, args, transfer);
    if (res.error) throw new Error(res.error);
    urls.forEach((u) => URL.revokeObjectURL(u));
    urls = [];
    if (activeButton) { stop(); activeButton = null; }
    resultBox.replaceChildren(...RENDER[tool](res));
    resultBox.hidden = false;
    status.textContent = "";
  } catch (err) {
    status.textContent = "";
    showError(err.message || "Conversion failed.");
  } finally {
    button.disabled = false;
  }
});
