// What we use from the SystemDesign Simulator. `evaluate.py setup` bundles this file with the original
// source code into .cache/simulator.mjs. Nothing of the simulator is copied or changed.
export { COMPONENT_ROLE, roleOf } from "@/data/roles";
export { SYSTEM_COMPONENTS } from "@/data/components";
export { PROBLEMS } from "@/data/problems";
export { runSimulation } from "@/engine/simulator";
export { solutionToGraph } from "@/lib/solutionGraph";
export { scoreDesign } from "@/scoring/scorer";
export { makeEdge, makeNode } from "@/test-helpers";
