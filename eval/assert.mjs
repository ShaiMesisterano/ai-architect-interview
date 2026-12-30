// The Promptfoo assertion: convert the diagram, simulate it, score it, and explain the score.
import { convert } from "./convert.mjs";
import { getQuestion } from "./questions.mjs";
import { score } from "./score.mjs";

export default function assertDesign(output, context) {
  const result = score(getQuestion(context.test.metadata.id), convert(output));
  const failed = result.requirements.filter((requirement) => !requirement.met);
  const list = (items) => items.join(", ") || "none";
  return {
    pass: result.pass,
    score: result.score / 100,
    reason:
      `${result.score}/100 (${result.verdict}), needs ${result.passScore}. Simulator's own answer: ${result.referenceScore}. ` +
      `Bottlenecks: ${list(result.bottlenecks.map((b) => b.component))}. ` +
      `Failed requirements: ${list(failed.map((r) => `${r.name} ${r.actual} of ${r.required} ${r.unit}`))}.`,
    namedScores: Object.fromEntries(result.categories.map((c) => [c.category, c.score / c.maxScore])),
    componentResults: result.categories.map((c) => ({
      pass: true, // only the overall score decides
      score: c.score / c.maxScore,
      reason: `${c.category} ${c.score}/${c.maxScore}. ${c.feedback.join(" ") || "Nothing to improve."}`,
      assertion: { type: "javascript", value: c.category },
    })),
    metadata: { evaluation: result },
  };
}
