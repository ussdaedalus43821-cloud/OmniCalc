// OmniCalc's browser engine, shared by the Web Worker (worker.js) and the
// Node parity test (tests/web/parity_test.mjs).
//
// It puts the desktop app's own files into Pyodide's virtual file system at
// the same relative paths as in the repo (src/..., vendor/Nova_Lang/...),
// checks each one against the build manifest's SHA-256 before running any of
// them, then imports
// src/host/web_bridge.py, which calls the desktop's app.calculate(). All math
// happens in NovaLang. This file only moves files and strings around.
//
// Bridge contract: NO arithmetic here. tests/host/web_host_test.py fails on
// the operators - * / % (and their compound forms), ++, --, Math., Number(),
// parseInt, parseFloat, BigInt(, toFixed and regex literals.
(function (root) {
  "use strict";

  const ROOT = "/omnicalc";

  // The file set must match the manifest exactly: nothing missing, nothing extra.
  function checkFileSet(files, manifest) {
    const expected = new Set(manifest.files.map((entry) => entry.path));
    if (files.length !== expected.size) {
      throw new Error("engine bundle: expected " + expected.size + " files, got " + files.length);
    }
    for (const file of files) {
      if (!expected.has(file.path)) {
        throw new Error("engine bundle: unexpected file " + file.path);
      }
    }
  }

  // Every file's SHA-256, checked in Python (hashlib) before any bundled code
  // is imported. Python does it, not the browser's crypto.subtle, because
  // crypto.subtle only exists on https pages, and a phone testing a build
  // over a home network is on plain http.
  const VERIFY_PY = [
    "import hashlib, json",
    "def _omnicalc_verify(root, manifest_json):",
    "    changed = []",
    "    for entry in json.loads(manifest_json)['files']:",
    "        with open(root + '/' + entry['path'], 'rb') as handle:",
    "            if hashlib.sha256(handle.read()).hexdigest() != entry['sha256']:",
    "                changed.append(entry['path'])",
    "    return json.dumps(changed)",
  ].join("\n");

  function verifyHashes(pyodide, manifest) {
    pyodide.runPython(VERIFY_PY);
    const changed = JSON.parse(pyodide.globals.get("_omnicalc_verify")(ROOT, JSON.stringify(manifest)));
    if (changed.length) {
      throw new Error("engine bundle: " + changed.join(", ") + " does not match the manifest");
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
  function start(pyodide, files, manifest) {
    checkFileSet(files, manifest);
    writeFiles(pyodide, files);
    verifyHashes(pyodide, manifest);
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

  const api = { start, parseExact, ROOT };
  root.OmniCalcEngineCore = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof self !== "undefined" ? self : globalThis);
