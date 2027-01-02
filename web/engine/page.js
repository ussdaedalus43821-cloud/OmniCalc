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
  // Pages sit in folders (/mortgage/), so the engine is found from the
  // site's root, which the page names on <html data-root>.
  const engine = new OmniCalcEngine((document.documentElement.dataset.root || "") + "engine/worker.js");

  function showError(text) {
    errorBox.textContent = text;
    errorBox.hidden = !text;
  }

  // The page arrives with its example answer already checked at build time;
  // if that check wasn't verified, it's logged here too (this device only).
  if (answerBox.querySelector(".check-majority, .check-failed")) {
    console.warn("OmniCalc self-check: the example answer on this page did not verify.");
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

  // A project page (form data-live) works itself out again a moment after
  // typing stops, so the picture and every linked answer follow the inputs.
  let liveTimer = null;
  let liveSubmit = false;
  if (form.dataset.live === "true") {
    form.addEventListener("input", () => {
      clearTimeout(liveTimer);
      liveTimer = setTimeout(() => {
        liveSubmit = true;
        form.requestSubmit();
      }, 600);
    });
  }

  // While a self-check runs, the answer is shown dimmed and marked
  // "checking": it can't be selected, copied or printed (web/site.css), and
  // it is replaced by the checked answer, a warning, or the error.
  let currentCheck = null;
  document.addEventListener("copy", (event) => {
    if (answerBox.classList.contains("checking") || result.classList.contains("checking")) {
      event.preventDefault();
    }
  });

  // An answer whose check was abandoned (a newer Calculate with a rejected
  // input) is taken down, never left up unchecked.
  function dropUncheckedAnswer() {
    if (answerBox.classList.contains("checking")) {
      answerBox.innerHTML = "";
      result.innerHTML = "";
      showChecking(false);
    }
  }

  function showChecking(on) {
    answerBox.classList.toggle("checking", on);
    result.classList.toggle("checking", on);
  }

  async function runCheck(inputs, token, calcMs) {
    const slow = setTimeout(() => {
      if (currentCheck === token) {
        const message = "Still checking this answer. It's taking longer than usual, so the numbers stay dimmed until it finishes.";
        // Beside the checking indicator, at the top of the answer, where a
        // phone shows it; and in the status line under the form.
        const pending = answerBox.querySelector(".check-pending");
        if (pending) {
          pending.lastChild.textContent = " ".concat(message);
        }
        status.textContent = message;
      }
    }, 2000);
    try {
      const checked = await engine.check(screen, inputs);
      if (currentCheck !== token) {
        return;
      }
      if (!checked.ok) {
        answerBox.innerHTML = "";
        result.innerHTML = "";
        showError(checked.error.replace("parse: ", ""));
        status.textContent = "";
        return;
      }
      if (checked.check_status !== "verified") {
        // The self-check's record stays on this device: the console only.
        console.warn("OmniCalc self-check " + checked.check_status + ": " + checked.check_log);
      }
      answerBox.innerHTML = checked.html.answer;
      result.innerHTML = checked.html.details;
      status.textContent = checked.check_status === "verified"
        ? "Calculated exactly in " + calcMs + " ms and checked three ways."
        : "";
    } catch (error) {
      if (currentCheck === token) {
        answerBox.innerHTML = "";
        result.innerHTML = "";
        showError("The answer couldn't be checked, so it isn't shown: " + error.message);
        status.textContent = "";
      }
    } finally {
      clearTimeout(slow);
      if (currentCheck === token) {
        showChecking(false);
        currentCheck = null;
      }
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearTimeout(liveTimer);
    const scroll = !liveSubmit;
    liveSubmit = false;
    button.disabled = true;
    showError("");
    status.textContent = "Calculating...";
    const token = {};
    currentCheck = token;
    try {
      const inputs = fields.map((field) => field.value);
      const answer = await engine.page(screen, inputs);
      if (currentCheck !== token) {
        return;
      }
      if (answer.ok) {
        answerBox.innerHTML = answer.html.answer;
        result.innerHTML = answer.html.details;
        answerBox.classList.remove("stale");
        result.classList.remove("stale");
        if (scroll && !window.matchMedia("(min-width: 900px)").matches) {
          answerBox.scrollIntoView({ behavior: "smooth", block: "start" });
        }
        if (answer.check_pending) {
          showChecking(true);
          status.textContent = "Checking...";
          runCheck(inputs, token, answer.ms);
        } else {
          status.textContent = "Calculated exactly in " + answer.ms + " ms.";
          currentCheck = null;
        }
      } else {
        dropUncheckedAnswer();
        showError(answer.error.replace("parse: ", ""));
        status.textContent = "";
        currentCheck = null;
      }
    } catch (error) {
      dropUncheckedAnswer();
      showError("Something went wrong: " + error.message);
      status.textContent = "";
      currentCheck = null;
    } finally {
      button.disabled = false;
    }
  });
})();
