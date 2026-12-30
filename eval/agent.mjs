// The Promptfoo provider for the real agent. Each question runs in its own Python process, which gets the question
// and nothing else.
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const path = (name) => fileURLToPath(new URL(name, import.meta.url));
const TIMEOUT = 15 * 60 * 1000;

export default class Agent {
  id() {
    return "agent";
  }
  callApi(prompt) {
    const { https_proxy: _, EVAL_QUESTIONS: __, ...env } = process.env; // see evaluate.py
    if (env.AGENT_PROXY) env.https_proxy = env.AGENT_PROXY;
    return new Promise((resolve) => {
      const child = spawn(path("../.venv/bin/python"), [path("solve.py")], { env, timeout: TIMEOUT });
      let output = "";
      let log = "";
      child.stdout.on("data", (data) => (output += data));
      child.stderr.on("data", (data) => (log += data));
      child.on("error", (error) => resolve({ error: error.message }));
      child.on("close", (code) => {
        if (code !== 0) return resolve({ error: `The agent stopped. ${log.trim().slice(-1500)}` });
        const { mermaid, cost, tokens, ...metadata } = JSON.parse(output);
        resolve({ output: mermaid, cost, tokenUsage: tokens, metadata });
      });
      child.stdin.end(prompt);
    });
  }
}
