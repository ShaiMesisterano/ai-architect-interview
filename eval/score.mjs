// Scores a design with the simulator's own engine and rules.
import { roleOf, runSimulation, scoreDesign, solutionToGraph } from "./.cache/simulator.mjs";

const PASS_SCORE = 51; // where the simulator's own verdict becomes "Good"
// The simulator's rules accept either one of these, only its comparison with the reference answer does not.
const EQUIVALENT = [["sql-db", "nosql-db"], ["message-queue", "pub-sub"]];

/** The reference answer, with each component replaced by the equivalent one that the design uses. */
function matchEquivalents(solution, nodes) {
  const roles = new Set(nodes.map((node) => roleOf(node.data.componentId)));
  return {
    ...solution,
    nodes: solution.nodes.map((node) => {
      const role = roleOf(node.componentId);
      const other = EQUIVALENT.find((pair) => pair.includes(role))?.find((id) => id !== role);
      return other && !roles.has(role) && roles.has(other) ? { ...node, componentId: other } : node;
    }),
  };
}

function simulate(problem, { nodes, edges }) {
  const { readsPerSec, writesPerSec, storageGB, latencyMs } = problem.requirements;
  const load = readsPerSec + writesPerSec;
  const result = runSimulation(nodes, edges, load, new Set(), storageGB);
  const reached = [...result.nodeMetrics.values()].some((metrics) => metrics.incomingQPS > 0);
  return {
    requirements: [
      { name: "traffic", required: load, actual: reached ? result.throughput : 0, unit: "requests/s", met: reached && result.throughput >= load * 0.999 },
      { name: "latency", required: latencyMs, actual: Math.round(result.totalLatencyMs), unit: "ms", met: reached && Math.round(result.totalLatencyMs) <= latencyMs },
      { name: "storage", required: storageGB, actual: result.storageCapacityGB, unit: "GB", met: result.storageOk },
    ],
    bottlenecks: result.bottleneckNodes.map((id) => {
      const { incomingQPS, effectiveQPS } = result.nodeMetrics.get(id);
      return {
        component: nodes.find((node) => node.id === id).data.label,
        load: Math.round(incomingQPS),
        capacity: effectiveQPS,
        copiesNeeded: Math.ceil(incomingQPS / (effectiveQPS * 0.8)), // the simulator calls more than 80% critical
      };
    }),
    warnings: result.warnings,
  };
}

/**
 * `original` is exactly what the simulator's website would give. `score` is the same scorer, run against every
 * answer the simulator accepts for this question, and the best result counts.
 */
export function score(problem, design) {
  const { nodes, edges } = design;
  const run = (solution) => scoreDesign(nodes, edges, { ...problem, referenceSolution: solution });
  const accepted = [problem.referenceSolution, ...(problem.alternatives ?? []).map((a) => a.solution).filter(Boolean)];
  const original = scoreDesign(nodes, edges, problem);
  const best = accepted.map((solution) => run(matchEquivalents(solution, nodes))).reduce((a, b) => (b.total > a.total ? b : a));

  const reference = solutionToGraph(problem.referenceSolution);
  const referenceScore = scoreDesign(reference.nodes, reference.edges, problem).total;
  const passScore = Math.min(PASS_SCORE, referenceScore);
  return {
    pass: best.total >= passScore,
    score: best.total,
    passScore,
    verdict: best.verdict,
    original: original.total,
    referenceScore,
    categories: best.categories,
    components: Object.fromEntries(nodes.map((node) => [node.data.label, node.data.componentId])),
    ...simulate(problem, design),
    referenceMeets: simulate(problem, reference).requirements.filter((r) => r.met).map((r) => r.name),
  };
}
