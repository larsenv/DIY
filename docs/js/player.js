// Plays a WarioWare D.I.Y. music record with the wahdio sound engine and the
// instrument samples (ram_slice.bin) - the same approach DoujinSoft uses.
import init, { play_music, stop_music } from "../vendor/wahdio/wahdio.js";

const MASTER_VOLUME = 1.5;
let samples = null;
let ready = null;

export function load() {
  if (!ready) {
    ready = Promise.all([
      init(),
      fetch(new URL("../soundfont/ram_slice.bin", import.meta.url)).then((r) => {
        if (!r.ok) throw new Error("samples unavailable");
        return r.arrayBuffer();
      }),
    ]).then(([, buf]) => { samples = new Uint8Array(buf); });
    ready.catch(() => { ready = null; });
  }
  return ready;
}

export async function play(mio) {
  await load();
  play_music(mio, samples, MASTER_VOLUME);
}

export function stop() {
  stop_music();
}
