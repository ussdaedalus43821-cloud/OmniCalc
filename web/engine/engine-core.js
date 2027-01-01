// OmniCalc's browser engine, shared by the Web Worker (worker.js) and the
// Node parity test (tests/web/parity_test.mjs).
//
// It puts the desktop app's own files into Pyodide's virtual file system at
// the same relative paths as in the repo (src/..., vendor/Nova_Lang/...),
// checks each one against the build manifest's SHA-256, then imports
// src/host/web_bridge.py, which calls the desktop's app.calculate(). All math
// happens in NovaLang. This file only moves files and strings around.
//
// Bridge contract: NO arithmetic here. tests/host/web_host_test.py fails on
// the operators - * / % (and their compound forms), ++, --, Math., Number(),
// parseInt, parseFloat, BigInt(, toFixed and regex literals.
(function (root) {
  "use strict";

  const ROOT = "/omnicalc";

  function hex(buffer) {
    return Array.from(new Uint8Array(buffer), (byte) => byte.toString(16).padStart(2, "0")).join("");
  }

  async function sha256(bytes) {
    return hex(await root.crypto.subtle.digest("SHA-256", bytes));
  }

  // files: [{path, bytes: Uint8Array}], manifest: the build's manifest.json.
  // Every manifest entry must arrive, unchanged, and nothing else may.
  async function verify(files, manifest) {
    const expected = new Map(manifest.files.map((entry) => [entry.path, entry.sha256]));
    if (files.length !== expected.size) {
      throw new Error("engine bundle: expected " + expected.size + " files, got " + files.length);
    }
    for (const file of files) {
      if (!expected.has(file.path)) {
        throw new Error("engine bundle: unexpected file " + file.path);
      }
      const actual = await sha256(file.bytes);
      if (actual !== expected.get(file.path)) {
        throw new Error("engine bundle: " + file.path + " does not match the manifest");
      }
    }
  }

  // JSON.parse, but fail closed instead of silently rounding: a JavaScript
  // number holds whole numbers exactly only up to 2^53 - 1, and NovaLang's can
  // be far larger. Every integer OmniCalc returns today is well inside that.
  function parseExact(text) {
    return JSON.parse(text, (key, value) => {
      if (typeof value === "number" && Number.isInteger(value) && !Number.isSafeInteger(value)) {
        throw new Error("engine result: a whole number too large to show exactly in the browser (" + key + ")");
      }
      return value;
    });
  }

  function writeFiles(pyodide, files) {
    for (const file of files) {
      const full = ROOT + "/" + file.path;
      pyodide.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
      pyodide.FS.writeFile(full, file.bytes);
    }
  }

  // Boots the engine: verify, write, import the bridge, check the pin.
  // Returns {novalang, screens, calculate(screenKey, inputs)}.
  async function start(pyodide, files, manifest) {
    await verify(files, manifest);
    writeFiles(pyodide, files);
    pyodide.runPython("import sys\nif " + JSON.stringify(ROOT) + " not in sys.path: sys.path.insert(0, " + JSON.stringify(ROOT) + ")");
    const bridge = pyodide.pyimport("src.host.web_bridge");
    const booted = JSON.parse(bridge.boot());
    if (booted.novalang !== manifest.novalang_version) {
      throw new Error("engine bundle: NovaLang " + booted.novalang + " loaded, " + manifest.novalang_version + " expected");
    }
    return {
      novalang: booted.novalang,
      screens: booted.screens,
      // inputs: the screen's input boxes as typed, in the facade's order
      // (strings, rows as lists of lists of strings, the hidden units table).
      // Returns {ok: true, result, ms} or {ok: false, error, ms}, plus raw:
      // the exact JSON text Python produced (the parity test compares it).
      calculate(screenKey, inputs) {
        const raw = bridge.calculate_json(screenKey, JSON.stringify(inputs));
        return Object.assign(parseExact(raw), { raw });
      },
    };
  }

  const api = { start, verify, sha256, parseExact, ROOT };
  root.OmniCalcEngineCore = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof self !== "undefined" ? self : globalThis);
