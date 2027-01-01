// A calculator page's controller (web/pages/*.html).
//
// The page arrives with the example answer already filled in by the build.
// This starts the engine in the background, warms up the page's screen, and
// on Calculate sends the input boxes as typed (in the facade's order) and
// puts the returned HTML in place: the answer at the top (#answer) and the
// details under the form (#result). The HTML comes from src/host/web_render.py,
// which escapes everything, so it is safe to insert.
//
// Bridge contract: NO arithmetic here (tests/host/web_host_test.py).
"use strict";

(function () {
  const form = document.querySelector("form[data-screen]");
  if (!form) {
    return;
  }
  const screen = form.dataset.screen;
  const answerBox = document.getElementById("answer");
  const result = document.getElementById("result");
  const status = form.querySelector(".engine-status");
  const errorBox = form.querySelector(".error");
  const button = form.querySelector("button[type=submit]");
  // In document order, which is the facade's order (web_render.render_form).
  const fields = Array.from(form.querySelectorAll("[data-order]"));
  const engine = new OmniCalcEngine("engine/worker.js");

  function showError(text) {
    errorBox.textContent = text;
    errorBox.hidden = !text;
  }

  engine.start()
    .then(() => engine.page(screen, fields.map((field) => field.value)))
    .then(() => {
      status.textContent = "Exact-math engine ready.";
    })
    .catch((error) => {
      status.textContent = "The calculator couldn't start: " + error.message;
    });

  // The +/- buttons: add or take away a leading minus sign (text only).
  for (const button of form.querySelectorAll("button.sign")) {
    button.addEventListener("click", () => {
      const box = document.getElementById(button.dataset.signFor);
      const text = box.value.trim();
      box.value = text.startsWith("-") ? text.slice(1) : "-".concat(text);
      box.dispatchEvent(new Event("input", { bubbles: true }));
      box.focus();
    });
  }

  form.addEventListener("change", () => {
    answerBox.classList.add("stale");
    result.classList.add("stale");
  });
  form.addEventListener("input", () => {
    answerBox.classList.add("stale");
    result.classList.add("stale");
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    button.disabled = true;
    showError("");
    status.textContent = "Calculating...";
    try {
      const answer = await engine.page(screen, fields.map((field) => field.value));
      if (answer.ok) {
        if (answer.check_status && answer.check_status !== "verified") {
          // The self-check's record stays on this device: the console only.
          console.warn("OmniCalc self-check " + answer.check_status + ": " + answer.check_log);
        }
        answerBox.innerHTML = answer.html.answer;
        result.innerHTML = answer.html.details;
        answerBox.classList.remove("stale");
        result.classList.remove("stale");
        status.textContent = "Calculated exactly in " + answer.ms + " ms.";
        if (!window.matchMedia("(min-width: 900px)").matches) {
          answerBox.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      } else {
        showError(answer.error.replace("parse: ", ""));
        status.textContent = "";
      }
    } catch (error) {
      showError("Something went wrong: " + error.message);
      status.textContent = "";
    } finally {
      button.disabled = false;
    }
  });
})();
