// A Promptfoo provider that answers with the simulator's own reference design. It checks the evaluation, not the agent.
import { getQuestion } from "./questions.mjs";
import { SYSTEM_COMPONENTS } from "./.cache/simulator.mjs";

/** Writes a simulator design in the agent's Mermaid form. */
export function toMermaid({ nodes, edges }) {
  const ids = new Map(nodes.map((node, i) => [node.componentId, String.fromCharCode(65 + i)]));
  const boxes = nodes.map(({ componentId }) => {
    const { label, category } = SYSTEM_COMPONENTS.find((component) => component.id === componentId);
    const name = label.replace(/[^A-Za-z0-9]+/g, " ").trim();
    const box = category === "storage" ? `[(${name})]` : category === "messaging" ? `[[${name}]]` : `[${name}]`;
    return ids.get(componentId) + box;
  });
  return ["flowchart LR", ...boxes, ...edges.map((edge) => `${ids.get(edge.source)} -->|calls| ${ids.get(edge.target)}`)].join("\n");
}

export default class Reference {
  id() {
    return "reference";
  }
  async callApi(prompt, context) {
    return { output: toMermaid(getQuestion(context.test.metadata.id).referenceSolution) };
  }
}
