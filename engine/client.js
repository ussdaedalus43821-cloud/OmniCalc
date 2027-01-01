// The page's handle on the engine worker. Usage:
//   const engine = new OmniCalcEngine("engine/worker.js");
//   const { novalang, pyodide, screens } = await engine.start();
//   const answer = await engine.calculate("amortization", ["200,000.00", "6.5", "360", "0"]);
//   // answer: {ok: true, result, ms} or {ok: false, error, ms}
//
// Each request gets its own MessageChannel, so answers can't be mixed up and
// no request ids are needed.
//
// Bridge contract: NO arithmetic here (tests/host/web_host_test.py).
"use strict";

class OmniCalcEngine {
  constructor(workerUrl) {
    this.worker = new Worker(workerUrl);
  }

  send(message) {
    return new Promise((resolve, reject) => {
      const channel = new MessageChannel();
      channel.port1.onmessage = (event) => {
        channel.port1.close();
        const reply = event.data;
        if (reply.ok) {
          resolve(reply.value);
        } else {
          reject(new Error(reply.error));
        }
      };
      this.worker.postMessage(message, [channel.port2]);
    });
  }

  start() {
    return this.send({ type: "start" });
  }

  calculate(screen, inputs) {
    return this.send({ type: "calculate", screen, inputs });
  }

  // A calculator page's answer: {ok: true, html, ms} or {ok: false, error, ms}.
  page(screen, inputs) {
    return this.send({ type: "page", screen, inputs });
  }

  // The self-check of the last page answer: {ok, html, check_status, check_log, ms}.
  check(screen, inputs) {
    return this.send({ type: "check", screen, inputs });
  }
}
