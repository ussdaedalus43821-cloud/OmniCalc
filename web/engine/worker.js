// OmniCalc's Web Worker: runs the NovaLang engine off the page's main thread,
// so a long calculation never freezes scrolling or typing.
//
// Messages in:  {type: "start"} or {type: "calculate", screen, inputs}, each
//               with a MessagePort to answer on (client.js sends one per request)
// Answers:      {ok: true, value} or {ok: false, error}, on that port
//
// Paths are relative to this file (dist/engine/worker.js): the build puts
// config.json and manifest.json one folder up and the engine's files under
// ../bundle/. config.json names the pinned Pyodide release.
//
// Bridge contract: NO arithmetic here (tests/host/web_host_test.py).
"use strict";

importScripts("engine-core.js");

let engine = null;

// A path relative to this worker file, as a full address.
function here(relative) {
  return new URL(relative, self.location.href).href;
}

async function fetchBytes(url) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error("could not load " + url + " (" + response.status + ")");
  }
  return new Uint8Array(await response.arrayBuffer());
}

async function fetchJson(url) {
  return JSON.parse(new TextDecoder().decode(await fetchBytes(url)));
}

async function start() {
  const config = await fetchJson(here("../config.json"));
  const indexURL = here(config.pyodide_index_url);
  importScripts(indexURL + "pyodide.js");
  const pyodide = await self.loadPyodide({ indexURL });
  const manifest = await fetchJson(here("../manifest.json"));
  const files = await Promise.all(manifest.files.map(async (entry) => ({
    path: entry.path,
    bytes: await fetchBytes(here("../bundle/" + entry.path)),
  })));
  const started = await self.OmniCalcEngineCore.start(pyodide, files, manifest);
  return { started, pyodide: config.pyodide_version };
}

// One start for the worker's life; a failed start (say, a dropped
// connection) is forgotten so the next message tries again.
function ensureStarted() {
  if (engine === null) {
    engine = start().catch((error) => {
      engine = null;
      throw error;
    });
  }
  return engine;
}

self.onmessage = async (event) => {
  const message = event.data;
  const port = event.ports[0];
  try {
    const { started, pyodide } = await ensureStarted();
    if (message.type === "start") {
      port.postMessage({ ok: true, value: { novalang: started.novalang, pyodide, screens: started.screens } });
    } else if (message.type === "calculate") {
      const answer = started.calculate(message.screen, message.inputs);
      delete answer.raw;
      port.postMessage({ ok: true, value: answer });
    } else if (message.type === "page") {
      port.postMessage({ ok: true, value: started.calculatePage(message.screen, message.inputs) });
    } else if (message.type === "check") {
      port.postMessage({ ok: true, value: started.checkPage(message.screen, message.inputs) });
    } else {
      throw new Error("unknown message type " + message.type);
    }
  } catch (error) {
    port.postMessage({ ok: false, error: String(error && error.message ? error.message : error) });
  }
};
