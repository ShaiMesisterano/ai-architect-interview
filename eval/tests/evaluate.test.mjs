// Integration tests: the real simulator, scorer and Promptfoo. Nothing is mocked, and no key is needed.
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { describe, test } from "node:test";

import { PROBLEMS, scoreDesign, solutionToGraph } from "../.cache/simulator.mjs";
import { convert, findComponent } from "../convert.mjs";
import createTests, { QUESTIONS, getQuestion } from "../questions.mjs";
import { toMermaid } from "../reference.mjs";
import { score } from "../score.mjs";

const FIVE = ["url-shortener", "chat-system", "web-crawler", "payment-system", "video-streaming"];
const reference = (id) => convert(toMermaid(getQuestion(id).referenceSolution));
const category = (result, name) => result.categories.find((c) => c.category === name).score;

/** The design without the components of these kinds, and without their arrows. */
function without({ nodes, edges }, ...kinds) {
  const kept = nodes.filter((node) => !kinds.includes(node.data.componentId));
  const ids = new Set(kept.map((node) => node.id));
  return { nodes: kept, edges: edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target)) };
}

describe("same scores as the simulator", () => {
  test("every reference answer keeps its original score after the conversion", () => {
    assert.equal(QUESTIONS.length, 46);
    for (const problem of QUESTIONS) {
      const { nodes, edges } = solutionToGraph(problem.referenceSolution);
      const expected = scoreDesign(nodes, edges, problem);
      const actual = score(problem, convert(toMermaid(problem.referenceSolution)));
      assert.equal(actual.original, expected.total, problem.id);
      assert.deepEqual(actual.categories.map((c) => c.score), expected.categories.map((c) => c.score), problem.id);
    }
  });

  test("reference answers get reasonable scores", () => {
    const scores = QUESTIONS.map((problem) => score(problem, reference(problem.id)));
    assert.ok(scores.every((result) => result.pass));
    assert.ok(scores.filter((result) => result.score >= 51).length >= 44);
  });
});

describe("mistakes lower the score", () => {
  const mistakes = {
    "no cache": (design) => without(design, "cache"),
    "no load balancer": (design) => without(design, "load-balancer"),
    "no queue": (design) => without(design, "message-queue"),
    "no database": (design) => without(design, "sql-db", "nosql-db"),
    "a component that nothing uses": ({ nodes, edges }) => {
      const id = nodes.find((node) => node.data.componentId === "monitoring").id;
      return { nodes, edges: edges.filter((edge) => edge.target !== id) };
    },
    "only a server and a database": (design) => ({
      nodes: design.nodes.filter((node) => ["app-server", "nosql-db", "sql-db"].includes(node.data.componentId)),
      edges: design.edges.filter((edge) => design.nodes.find((n) => n.id === edge.source).data.componentId === "app-server" &&
        ["nosql-db", "sql-db"].includes(design.nodes.find((n) => n.id === edge.target).data.componentId)),
    }),
  };
  for (const [name, change] of Object.entries(mistakes)) {
    test(name, () => {
      let tested = 0;
      for (const id of FIVE) {
        const good = reference(id);
        const bad = change(good);
        if (bad.nodes.length === good.nodes.length && bad.edges.length === good.edges.length) continue; // it had none
        tested++;
        const [before, after] = [good, bad].map((design) => score(getQuestion(id), design).score);
        assert.ok(after < before, `${id}: ${before} → ${after}`);
      }
      assert.ok(tested >= 3, `only ${tested} questions have this component`);
    });
  }

  test("a server and a database alone do not pass", () => {
    for (const id of FIVE) {
      assert.equal(score(getQuestion(id), mistakes["only a server and a database"](reference(id))).pass, false, id);
    }
  });

  test("arrows in the wrong direction lose the cache in front of the database", () => {
    const design = (arrows) => convert(`flowchart LR\nA[Client]\nB[App Server]\nC[(Cache)]\nD[(Database)]\n${arrows}`);
    const right = score(getQuestion("url-shortener"), design("A -->|open| B\nB -->|read| C\nC -->|miss| D"));
    const wrong = score(getQuestion("url-shortener"), design("B -->|open| A\nC -->|read| B\nD -->|miss| C"));
    assert.ok(category(wrong, "Latency") < category(right, "Latency"));
  });
});

describe("different technologies", () => {
  const design = ({ cdn, balancer, cache, database, queue }) => `flowchart LR
A[Client]
B[${cdn}]
C[${balancer}]
D[API Gateway]
E[Link Service]
F[(${cache})]
G[(${database})]
H[[${queue}]]
A -->|open| B
B -->|miss| C
C -->|route| D
D -->|call| E
E -->|read| F
F -->|miss| G
E -->|click| H`;
  const run = (technologies) => score(getQuestion("url-shortener"), convert(design(technologies)));
  const general = run({ cdn: "CDN", balancer: "Load Balancer", cache: "Cache", database: "SQL Database", queue: "Message Queue" });

  test("products of the same kind get the same result", () => {
    const products = [
      { cdn: "CloudFront", balancer: "AWS ELB", cache: "ElastiCache", database: "Postgres DB", queue: "SQS" },
      { cdn: "Fastly", balancer: "Nginx", cache: "Redis", database: "MySQL", queue: "Kafka" },
      { cdn: "Akamai CDN", balancer: "Load Balancer", cache: "Memcached", database: "URL Database", queue: "RabbitMQ" },
    ].map(run);
    for (const { components: _, bottlenecks: __, ...result } of products) {
      const { components: ___, bottlenecks: ____, ...expected } = general;
      assert.deepEqual(result, expected);
    }
  });

  test("SQL or NoSQL, and a queue or pub/sub, fit the question equally well", () => {
    const other = run({ cdn: "CDN", balancer: "Load Balancer", cache: "Cache", database: "DynamoDB", queue: "Pub Sub" });
    assert.equal(category(other, "Problem Fit"), category(general, "Problem Fit"));
    assert.ok(Math.abs(other.score - general.score) <= 5, `${general.score} and ${other.score}`);
  });

  test("the simulator's alternative answers are accepted", () => {
    const { solution } = getQuestion("url-shortener").alternatives.find((alternative) => alternative.solution);
    const result = score(getQuestion("url-shortener"), convert(toMermaid(solution)));
    assert.ok(result.score > result.original, `${result.original} → ${result.score}`);
    assert.ok(result.pass);
  });
});

describe("conversion", () => {
  test("finds what a component does", () => {
    const names = [
      ["Queue Worker", "service", "worker"], ["Notification Queue", "queue", "message-queue"], ["Crawler DB", "store", "sql-db"],
      ["WebSocket Gateway", "service", "websocket-server"], ["Payment Gateway", "service", "app-server"], ["API Gateway", "service", "api-gateway"],
      ["User Service", "service", "app-server"], ["Mobile App", "service", "client"], ["Search Index", "store", "search"],
      ["Search Service", "service", "app-server"], ["Blob Storage", "store", "object-storage"], ["Message Store", "store", "sql-db"],
      ["Pub Sub", "queue", "pub-sub"], ["Pub Sub Events", "queue", "pub-sub"], ["DynamoDB", "store", "nosql-db"],
    ];
    for (const [name, shape, expected] of names) assert.equal(findComponent(name, shape), expected, name);
  });

  test("leaves out replies, and rejects a broken diagram", () => {
    assert.equal(convert("flowchart LR\nA[Client]\nB[Server]\nA -->|ask| B\nB -->|answer| A").edges.length, 1);
    assert.throws(() => convert("graph TD\nA[Client]"));
    assert.throws(() => convert("flowchart LR\nA[Client]\nA -->|ask| B"));
    assert.throws(() => convert("flowchart LR\nA{Client}"));
  });
});

test("the agent only gets the question", () => {
  for (const { vars, metadata } of createTests()) {
    assert.deepEqual(Object.keys(vars), ["question"]);
    assert.ok(vars.question.length <= 300, metadata.id); // the agent's own limit
    const { hints, constraints, alternatives, referenceSolution } = PROBLEMS.find((problem) => problem.id === metadata.id);
    for (const secret of [...hints.map((h) => h.content), ...constraints, ...(alternatives ?? []).map((a) => a.note), JSON.stringify(referenceSolution)]) {
      assert.ok(!vars.question.includes(secret), metadata.id);
    }
  }
});

test("Promptfoo returns the scores, bottlenecks, failed requirements and advice", async () => {
  const run = (...questions) => promisify(execFile)("python3", ["evaluate.py", "run", "--reference", ...questions], { cwd: fileURLToPath(new URL("..", import.meta.url)) });
  const { stdout } = await run(...FIVE);
  assert.match(stdout, /5 of 5 passed, average 82\/100/);
  assert.match(stdout, /Scalability 12\/17, Availability 10\/17, Latency 10\/17, Cost Efficiency 14\/17, Trade-offs 12\/17, Problem Fit 17\/17/);
  assert.match(stdout, /Bottlenecks +\S.*needs \d+ copies/);
  assert.match(stdout, /Failed +traffic/);
  assert.match(stdout, /- Add a Message Queue/);
  await assert.rejects(run("no-such-question"));
});
