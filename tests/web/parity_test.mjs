// Proves the browser engine gives the desktop app's exact answers.
//
//   cd web && npm ci && cd ..
//   python3 tools/build_web.py --out web/dist
//   python3 tests/web/make_reference.py /tmp/reference.json
//   node tests/web/parity_test.mjs web/dist /tmp/reference.json
//
// It boots the built site's engine the way the Web Worker does
// (web/engine/engine-core.js, with the Pyodide runtime files from the build),
// then:
//   0. checks that it refuses a bundle with a file added (one the manifest
//      doesn't list), missing or changed;
//   1. checks the pinned versions: Pyodide from web/package.json, NovaLang
//      from the manifest, both as loaded;
//   2. runs every reference case (tests/web/make_reference.py) and requires
//      the answer to be byte-for-byte the desktop's canonical JSON, error
//      messages and result HTML included, and to survive the browser's JSON
//      parsing exactly; and for each calculator page, that the answer the
//      build pre-rendered into it is byte-for-byte the browser engine's;
//   3. runs OmniCalc's whole NovaLang test suite (tests/**/*.nova) inside
//      Pyodide, with the same fail-closed rules as tools/run_tests.py.
// Exits 1 on any mismatch or failure.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const [distArg, referenceArg] = process.argv.slice(2);
if (!distArg || !referenceArg) {
  console.error("usage: node tests/web/parity_test.mjs <dist folder> <reference.json>");
  process.exit(2);
}
const dist = path.resolve(distArg);
const failures = [];
const fail = (message) => { failures.push(message); console.log("FAIL " + message); };

const core = require(path.join(dist, "engine", "engine-core.js"));
const config = JSON.parse(fs.readFileSync(path.join(dist, "config.json"), "utf8"));
const manifest = JSON.parse(fs.readFileSync(path.join(dist, "manifest.json"), "utf8"));
const reference = JSON.parse(fs.readFileSync(referenceArg, "utf8"));
const pinned = JSON.parse(fs.readFileSync(path.join(REPO, "web", "package.json"), "utf8")).devDependencies.pyodide;

if (config.pyodide_index_url !== "../pyodide/") {
  fail("the build must serve its own Pyodide (tools/build_web.py --pyodide local), got " + config.pyodide_index_url);
  process.exit(1);
}
const { loadPyodide } = await import(path.join(REPO, "web", "node_modules", "pyodide", "pyodide.mjs"));
const bootStart = performance.now();
const pyodide = await loadPyodide({ indexURL: path.join(dist, "pyodide") + path.sep });
const bootMs = performance.now() - bootStart;
if (pyodide.version !== pinned || config.pyodide_version !== pinned) {
  fail("Pyodide " + pyodide.version + " loaded, config says " + config.pyodide_version + ", web/package.json pins " + pinned);
}

function walk(directory, suffix, found = []) {
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    const full = path.join(directory, entry.name);
    if (entry.isDirectory()) walk(full, suffix, found);
    else if (entry.name.endsWith(suffix)) found.push(full);
  }
  return found;
}

// Every file actually in the build's bundle folder, not just the ones the
// manifest names, so an unlisted file stops startup here (a browser can't
// list a folder, so it only ever fetches the manifest's files).
const bundleDir = path.join(dist, "bundle");
const files = walk(bundleDir, "").sort().map((full) => ({
  path: path.relative(bundleDir, full).split(path.sep).join("/"),
  bytes: new Uint8Array(fs.readFileSync(full)),
}));

// 0. The engine must refuse a bundle with a file added, missing or changed.
// Each case runs in a fresh Pyodide, so none can leave files behind.
async function expectRefused(label, filesForCase, message) {
  const scratch = await loadPyodide({ indexURL: path.join(dist, "pyodide") + path.sep });
  try {
    await core.start(scratch, filesForCase, manifest);
    fail("bundle with " + label + ": the engine started anyway");
  } catch (error) {
    if (!error.message.includes(message)) fail("bundle with " + label + ": wrong error: " + error.message);
  }
}
const changed = files.map((file) => file.path === "src/core/money.nova"
  ? { path: file.path, bytes: new Uint8Array([...file.bytes, 35, 10]) } : file);
await expectRefused("an unlisted file", [...files, { path: "src/core/extra.nova", bytes: new Uint8Array([35, 10]) }],
  "unexpected file src/core/extra.nova");
await expectRefused("a missing file", files.slice(1), "missing file " + files[0].path);
await expectRefused("a changed file", changed, "src/core/money.nova does not match the manifest");
console.log("The engine refuses a bundle with a file added, missing or changed");

const engineStart = performance.now();
const engine = await core.start(pyodide, files, manifest);
const engineMs = performance.now() - engineStart;
console.log("Pyodide " + pyodide.version + " booted in " + bootMs.toFixed(0) + " ms; NovaLang " + engine.novalang
  + " engine ready in " + engineMs.toFixed(0) + " ms (" + files.length + " files)");
if (engine.novalang !== reference.novalang) {
  fail("NovaLang " + engine.novalang + " in the browser, " + reference.novalang + " in the reference");
}

// Canonical form, computed in Python so big integers stay exact.
pyodide.runPython(`
import json
def _omnicalc_canonical(raw):
    answer = json.loads(raw)
    answer.pop("ms")
    return json.dumps(answer, sort_keys=True)
`);
const canonical = pyodide.globals.get("_omnicalc_canonical");

// 2. Every reference case, twice: the first call loads the screen's facade.
let matched = 0;
const timings = {};
const prerendered = [];
for (const item of reference.cases) {
  const label = item.screen + " (" + item.kind + ") " + JSON.stringify(item.inputs).slice(0, 80);
  if (item.kind === "page") {
    // The page path: HTML only, so numbers past 2^53 still show exactly.
    let shown;
    try {
      shown = engine.calculatePage(item.screen, item.inputs);
    } catch (error) {
      fail(label + ": " + error.message);
      continue;
    }
    if (!shown.ok || "result" in shown || shown.html.answer !== item.html.answer || shown.html.details !== item.html.details) {
      fail(label + ": the page answer differs from the desktop's\n  browser: " + JSON.stringify(shown).slice(0, 400));
      continue;
    }
    if (item.checked_html) {
      // The answer first shows as "checking"; then its self-check replaces it.
      const checked = engine.checkPage(item.screen, item.inputs);
      if (!checked.ok || checked.check_status !== item.check_status || checked.html.answer !== item.checked_html.answer
          || checked.html.details !== item.checked_html.details) {
        fail(label + ": the checked page answer differs from the desktop's");
        continue;
      }
    }
    matched += 1;
    continue;
  }
  let answer;
  try {
    engine.calculate(item.screen, item.inputs);
    answer = engine.calculate(item.screen, item.inputs);
  } catch (error) {
    fail(label + ": " + error.message);
    continue;
  }
  const got = canonical(answer.raw);
  if (got !== item.canonical) {
    fail(label + ": differs from the desktop\n  desktop: " + item.canonical.slice(0, 400) + "\n  browser: " + got.slice(0, 400));
    continue;
  }
  matched += 1;
  if (item.kind === "example") {
    timings[item.screen] = answer.ms;
    // A calculator page must arrive with exactly this answer pre-rendered.
    const page = (config.pages || {})[item.screen];
    if (page) {
      const built = fs.readFileSync(path.join(dist, page), "utf8");
      if (!answer.html || !built.includes(answer.html.answer) || !built.includes(answer.html.details)) {
        fail(page + ": the pre-rendered answer differs from the browser engine's");
      } else {
        prerendered.push(page);
      }
    }
  }
}
console.log(matched + " of " + reference.cases.length + " cases identical to the desktop app");
const pages = Object.values(config.pages || {});
if (prerendered.length !== pages.length) {
  fail("pages checked: " + prerendered.join(", ") + " of " + pages.join(", "));
}
console.log("Pre-rendered answers identical to the browser engine's on: " + prerendered.join(", "));
console.log("Calculate time in Pyodide (example inputs, warm): "
  + Object.entries(timings).map(([screen, ms]) => screen + " " + ms + " ms").join(", "));

// 3. The NovaLang test suite inside Pyodide, judged by tools/run_tests.py's own rules.
const testFiles = walk(path.join(REPO, "tests"), ".nova").sort();
const support = [...walk(path.join(REPO, "tests"), ".json"), ...walk(path.join(REPO, "tools"), ".nova"),
  path.join(REPO, "tools", "run_tests.py")];
for (const file of [...testFiles, ...support]) {
  const target = core.ROOT + "/" + path.relative(REPO, file).split(path.sep).join("/");
  pyodide.FS.mkdirTree(path.posix.dirname(target));
  pyodide.FS.writeFile(target, fs.readFileSync(file));
}
pyodide.runPython(`
import contextlib, importlib.util, io, json, os, types
import novalang
_spec = importlib.util.spec_from_file_location("omnicalc_run_tests", "${core.ROOT}/tools/run_tests.py")
_runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_runner)
_modules = {}
for _path in _runner.find_files(_runner.SRC_DIR, ".nova"):
    _modules.setdefault(os.path.splitext(os.path.basename(_path))[0], []).append(_path)

def _omnicalc_nova_test(path):
    expected, problems = _runner.check_header(path, _modules)
    if problems:
        return json.dumps({"problems": problems, "output": ""})
    out, err = io.StringIO(), io.StringIO()
    os.chdir(_runner.REPO_ROOT)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = novalang.main(["novalang.py", "--no-cache", path])
        except SystemExit as stop:
            code = stop.code
    completed = types.SimpleNamespace(returncode=code or 0, stdout=out.getvalue(), stderr=err.getvalue())
    return json.dumps({"problems": _runner.check_output(completed, expected), "expected": expected,
                       "output": (out.getvalue() + err.getvalue())[-2000:]})
`);
const runNovaTest = pyodide.globals.get("_omnicalc_nova_test");
let passed = 0;
let checks = 0;
const suiteStart = performance.now();
for (const file of testFiles) {
  const relative = path.relative(REPO, file).split(path.sep).join("/");
  const outcome = JSON.parse(runNovaTest(core.ROOT + "/" + relative));
  if (outcome.problems.length) {
    fail(relative + ": " + outcome.problems.join("; ") + "\n" + outcome.output);
  } else {
    passed += 1;
    checks += outcome.expected;
  }
}
console.log(passed + " of " + testFiles.length + " NovaLang test files pass inside Pyodide (" + checks + " checks, "
  + ((performance.now() - suiteStart) / 1000).toFixed(1) + " s)");
if (testFiles.length === 0) fail("no NovaLang test files found");

if (failures.length) {
  console.log(failures.length + " failure(s)");
  process.exit(1);
}
console.log("PARITY_OK");
