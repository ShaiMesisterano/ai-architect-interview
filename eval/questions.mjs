// Turns the simulator's questions into Promptfoo test cases. They never contain hints or reference answers.
import { PROBLEMS } from "./.cache/simulator.mjs";

// The simulator scores its agentic questions with other categories, so only the classic ones are used.
export const QUESTIONS = PROBLEMS.filter((problem) => problem.kind !== "agentic");

export function getQuestion(id) {
  const problem = QUESTIONS.find((question) => question.id === id);
  if (!problem) throw new Error(`Unknown question: ${id}`);
  return problem;
}

/** The first sentence of the description, and the numbers the design is scored against. */
export function askQuestion({ description, requirements: r }) {
  const users = r.users.startsWith("N/A") ? "" : `${r.users}, `;
  const number = (value) => value.toLocaleString("en-US");
  return (
    `${description.split(/(?<=\.)\s/)[0]} Scale: ${users}${number(r.readsPerSec)} reads/s, ` +
    `${number(r.writesPerSec)} writes/s, ${number(r.storageGB)} GB, ${number(r.latencyMs)} ms latency.`
  );
}

export default function createTests() {
  const ids = process.env.EVAL_QUESTIONS?.split(",") ?? QUESTIONS.map((question) => question.id);
  return ids.map(getQuestion).map((problem) => ({
    description: problem.title,
    vars: { question: askQuestion(problem) },
    metadata: { id: problem.id, difficulty: problem.difficulty },
  }));
}
