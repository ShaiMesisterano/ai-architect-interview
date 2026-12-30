// Converts the agent's Mermaid diagram into the simulator's nodes and edges.
import { COMPONENT_ROLE, SYSTEM_COMPONENTS, makeEdge, makeNode, roleOf } from "./.cache/simulator.mjs";

const NODE = /^([A-Z])(?:\[([^[\]()]+)\]|\[\(([^[\]()]+)\)\]|\[\[([^[\]()]+)\]\])$/;
const ARROW = /^([A-Z]) -->(?:\|[^|]+\|)? ?([A-Z])$/;

// Common names for each role. Products such as Kafka or DynamoDB come from the simulator's own list.
const WORDS = {
  client: /\b(clients?|users?|browser|apps?|players?|devices?|customers?|riders?|drivers?|merchants?)$/g,
  dns: /\bdns\b/g,
  cdn: /\b(cdn|content delivery|edge (cache|network|servers?))\b/g,
  "load-balancer": /\b(load ?balancer|alb|elb)\b/g,
  "api-gateway": /\b(gateway|bff)\b/g,
  "reverse-proxy": /\bproxy\b/g,
  "rate-limiter": /\b(rate limit(er|ing)?|throttl(er|ing))\b/g,
  "auth-service": /\b(auth\w*|identity|login)\b/g,
  "app-server": /\b(external|payment|card|bank|sms|email) (gateway|processor|provider|network|api)\b/g, // other companies' services
  "websocket-server": /\b(web ?sockets?( (gateway|server|service))?|(connection|socket|realtime|real time|chat|signaling) (gateway|server|manager))\b/g,
  worker: /\b(workers?|consumers?|crawlers?|fetchers?|transcod(er|ing)|encoders?|indexers?|processors?)\b/g,
  "stream-processor": /\b(stream (processor|processing)|flink|spark)\b/g,
  "task-scheduler": /\b(scheduler|cron)\b/g,
  "notification-service": /\b(notifications?|notifier|push|apns|fcm)\b/g,
  "message-queue": /\b(queue|broker|event (bus|log|stream)|kafka|topics?)\b/g,
  "pub-sub": /\bpub ?sub\b/g,
  cache: /\b(cache|memcached|redis|session store)\b/g,
  "sql-db": /\b(sql|postgres|relational|aurora|spanner|ledger|database|db)\b/g,
  "nosql-db": /\b(nosql|bigtable|hbase|scylla|(key value|kv|wide column|document) (store|db|database)|dynamo)\b/g,
  "object-storage": /\b((object|blob|media|image|photo|video|file|chunk|page|content|segment) (store|storage)|blobs?|buckets?)\b/g,
  search: /\b((search|inverted|prefix|text) (index|engine|cluster|db|database|store)|solr|lucene|trie)\b/g,
  "graph-db": /\bgraph (store|db|database)\b/g,
  "timeseries-db": /\btime ?series\b/g,
  "data-warehouse": /\b(warehouse|olap|analytics (store|db|database))\b/g,
  "vector-db": /\bvector (index|store|db|database)\b/g,
  "geospatial-index": /\b(geo\w*|quadtree|location) (index|store|cache|db|database)\b/g,
  "id-generator": /\b((id|key) (generator|generation|service)|ticket server|snowflake id)\b/g,
  "sharded-counter": /\bcounters?\b/g,
  "distributed-lock": /\blocks?\b/g,
  "coordination-service": /\b(zookeeper|coordinat(or|ion))\b/g,
  "service-discovery": /\b(service )?(discovery|registry)\b/g,
  "config-service": /\bconfig(uration)?\b/g,
  "circuit-breaker": /\bcircuit breaker\b/g,
  "service-mesh": /\bservice mesh\b/g,
  monitoring: /\b(monitor(ing)?|observability|cloudwatch)\b/g,
  "model-server": /\b(model server|inference|gpu)\b/g,
  llm: /\bllm\b/g,
};
// Compute and other boxes that cannot be a data store, so "Crawler DB" stays a database.
const isStore = (role) => SYSTEM_COMPONENTS.find((c) => c.id === role)?.category === "storage" || /queue|pub-sub|cdn/.test(role);

const clean = (name) => name.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
const general = SYSTEM_COMPONENTS.filter((c) => c.category !== "agent");
const LABELS = new Map(general.map((c) => [clean(c.label), roleOf(c.id)]));
const PRODUCTS = Object.entries(COMPONENT_ROLE)
  .filter(([id, role]) => id !== role)
  .map(([id, role]) => [role, new RegExp(`\\b${clean(id.replace(/^(aws|gcp|saas|ai)-/, ""))}\\b`, "g")]);

/** The role of a box. The last matching word decides ("Click Queue Worker" is a worker), then the longest match. */
export function findComponent(name, shape) {
  const text = clean(name);
  if (LABELS.has(text)) return LABELS.get(text);
  if (shape === "queue") return text.match(WORDS["pub-sub"]) ? "pub-sub" : "message-queue";
  const matches = [...Object.entries(WORDS), ...PRODUCTS]
    .filter(([role]) => shape !== "store" || isStore(role))
    .flatMap(([role, words]) => [...text.matchAll(words)].map((m) => ({ role, end: m.index + m[0].length, length: m[0].length })))
    .sort((a, b) => b.end - a.end || b.length - a.length);
  return matches[0]?.role ?? (shape === "store" ? "sql-db" : "app-server");
}

/** Each box becomes the simulator's general component for its role, so every product of one kind counts the same. */
export function convert(mermaid) {
  const lines = mermaid.split("\n").map((line) => line.trim().replace(/;$/, "")).filter(Boolean);
  if (lines[0] !== "flowchart LR") throw new Error('The diagram must start with "flowchart LR"');
  const nodes = [];
  const edges = [];
  for (const line of lines.slice(1)) {
    const node = line.match(NODE);
    const arrow = line.match(ARROW);
    if (node) {
      const name = node[2] ?? node[3] ?? node[4];
      nodes.push(makeNode(node[1], findComponent(name, node[3] ? "store" : node[4] ? "queue" : "service"), { label: name }));
    } else if (arrow) {
      const [, from, to] = arrow;
      // The simulator follows requests only, so an arrow that carries the reply back is left out.
      if (!edges.some((edge) => edge.source === to && edge.target === from)) edges.push(makeEdge(from, to));
    } else {
      throw new Error(`This line is not a component or an arrow: ${line}`);
    }
  }
  const ids = new Set(nodes.map((node) => node.id));
  const broken = edges.find((edge) => !ids.has(edge.source) || !ids.has(edge.target));
  if (broken) throw new Error(`This arrow has no component: ${broken.source} --> ${broken.target}`);
  return { nodes, edges };
}
