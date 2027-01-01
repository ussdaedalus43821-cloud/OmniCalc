// The page's handle on the engine worker. Usage:
//   const engine = new OmniCalcEngine("engine/worker.js");
//   const { novalang, screens } = await engine.start();
//   const answer = await engine.calculate("amortization", ["200,000.00", "6.5", "360", "0"]);
//   // answer: {ok: true, result, ms} or {ok: false, error, ms}
//
// Bridge contract: NO arithmetic here (tests/host/web_host_test.py).
"use strict";

class OmniCalcEngine {
  constructor(workerUrl) {
    this.worker = new Worker(workerUrl);
    this.pending = new Map();
    this.worker.onmessage = (event) => {
      const reply = event.data;
      const waiting = this.pending.get(reply.id);
      if (!waiting) {
        return;
      }
      this.pending.delete(reply.id);
      if (reply.ok) {
        waiting.resolve(reply.value);
      } else {
        waiting.reject(new Error(reply.error));
      }
    };
  }

  send(message) {
    const id = crypto.randomUUID();
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage(Object.assign({ id }, message));
    });
  }

  start() {
    return this.send({ type: "start" });
  }

  calculate(screen, inputs) {
    return this.send({ type: "calculate", screen, inputs });
  }
}
