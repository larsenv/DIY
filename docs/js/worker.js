// Runs the Python converters (diytools/) in WebAssembly through Pyodide.
// Kept in a worker so converting a big MIDI never freezes the page.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
importScripts(PYODIDE + "pyodide.js");

let ready = null;

function boot() {
  if (!ready) {
    ready = (async () => {
      const pyodide = await loadPyodide({ indexURL: PYODIDE });
      // Pillow ships with Pyodide; mido is a pure Python wheel vendored in this repo.
      await pyodide.loadPackage(["pillow", "packaging"]);
      const [wheel, bundle] = await Promise.all([
        fetch("../vendor/wheels/mido-1.3.3-py3-none-any.whl").then(ok),
        fetch("../diytools.zip").then(ok),
      ]);
      pyodide.unpackArchive(wheel, "wheel");
      pyodide.unpackArchive(bundle, "zip", { extractDir: "/home/pyodide" });
      pyodide.runPython("import sys; sys.path.insert(0, '/home/pyodide')");
      return pyodide.pyimport("diytools.web");
    })();
    ready.catch(() => { ready = null; });
  }
  return ready;
}

async function ok(response) {
  if (!response.ok) throw new Error(`${response.url}: ${response.status}`);
  return response.arrayBuffer();
}

function toPlain(value) {
  const out = value.toJs({ dict_converter: Object.fromEntries });
  value.destroy();
  return out;
}

self.onmessage = async ({ data: { id, tool, args } }) => {
  try {
    const web = await boot();
    if (tool === "boot") return self.postMessage({ id, result: { ready: true } });
    let proxy;
    if (tool === "midi") proxy = web.midi(args.data, args.name);
    else if (tool === "bmp") proxy = web.bmp(args.data, args.size);
    else if (tool === "png") proxy = web.png(args.panels, args.name);
    else throw new Error("unknown tool " + tool);
    const result = toPlain(proxy);
    const transfer = [];
    const collect = (o) => {
      if (o instanceof Uint8Array) transfer.push(o.buffer);
      else if (Array.isArray(o)) o.forEach(collect);
      else if (o && typeof o === "object") Object.values(o).forEach(collect);
    };
    collect(result);
    self.postMessage({ id, result }, transfer);
  } catch (err) {
    self.postMessage({ id, failure: String((err && err.message) || err) });
  }
};
