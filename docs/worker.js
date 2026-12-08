// Runs Relate's WebAssembly build in this tab. Loads kb.json (ClinGen curations, the Mondo hierarchy, genes, and the
// findings with their labs) into an in-memory store, then answers {id, op: "check", text}, {op: "labs", name} and
// {op: "lab", name} with the same Cypher as the command line (shipped in kb.json).
// The pasted list stays in this worker: nothing is sent anywhere.
const ENGINE = "https://cdn.jsdelivr.net/npm/@relate/relate-wasm@1.5.0/relate.js";
const BATCH = 2000;

let kb, db;

function run(statement, params) {
  const env = JSON.parse(db.execute(statement, params === undefined ? null : JSON.stringify(params)));
  if (env.error) throw new Error(env.error);
  return env.rows;
}

const ready = (async () => {
  const relate = await import(ENGINE);
  await relate.default();
  db = new relate.RelateDb();
  kb = await (await fetch("kb.json")).json();
  const t = performance.now();
  for (const s of kb.cypher.schema) run(s);
  kb.cypher.load.forEach((statement, i) => {
    const rows = kb.rows[i];
    for (let j = 0; j < rows.length; j += BATCH) run(statement, { rows: rows.slice(j, j + BATCH) });
  });
  run(kb.cypher.fulltext);
  kb.genes = new Set(kb.rows[2]);
  // Lower-cased name or exact synonym -> [rank (0 name, 1 synonym), id, name], sorted: ask.name_table.
  kb.names = new Map();
  for (const [id, name, syn] of kb.rows[0]) {
    for (const [rank, key] of [[0, name], ...(syn ? syn.split(" | ") : []).filter(Boolean).map((x) => [1, x])]) {
      const k = key.toLowerCase();
      if (!kb.names.has(k)) kb.names.set(k, []);
      kb.names.get(k).push([rank, id, name]);
    }
  }
  for (const v of kb.names.values()) v.sort((a, b) => a[0] - b[0] || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  kb.curations = new Map(kb.rows[3].map((c) => [c.id, c]));
  const version = run("CALL dbms.components() YIELD name, versions WHERE name = 'Relate' RETURN versions[0] AS v")[0].v;
  return { version, diseases: kb.rows[0].length, curations: kb.rows[3].length, genes: kb.genes.size,
           findings: kb.rows[7].length, labs: kb.rows[4].length, ms: Math.round(performance.now() - t),
           decide: kb.cypher.decide };
})();

// Exact name or synonym matches if any (names first, then by id), else full-text hits: ask.find_disease.
function findDisease(text, k) {
  const hits = [], seen = new Set();
  for (const [, id, name] of kb.names.get(text.trim().toLowerCase()) || []) {
    if (!seen.has(id)) { seen.add(id); hits.push({ id, name }); }
  }
  hits.splice(k);
  if (hits.length) return [hits, "exact"];
  const words = (text.toLowerCase().match(/[a-z0-9]+/g) || []).join(" ");  // AND, OR, NOT and () are query syntax
  return [words ? run(kb.cypher.find, { q: words, k }) : [], "search"];
}

// ask.NOT_GIVEN: what labs write when they name no condition.
const NOT_GIVEN = new Set(["", "not provided", "not specified", "none provided", "unspecified", "-"]);

function curation(id) {
  const cu = kb.curations.get(id);
  return { classification: cu.classification, disease: cu.disease, label: cu.label, date: cu.date, moi: cu.moi,
           report: cu.report };
}

// The same rules as ask.check and ask.check_many in the Python package.
function check(gene, condition) {
  gene = gene.toUpperCase();
  if (!kb.genes.has(gene)) {
    return { gene, verdict: "out_of_scope",
             why: "This gene has no Limited, Disputed, Refuted or No Known curation in ClinGen." };
  }
  condition = condition.trim();
  if (NOT_GIVEN.has(condition.toLowerCase())) {
    return { gene, verdict: "no_condition", why: "A call is checked against the disease it names; this one names none." };
  }
  const [hits, match] = /^mondo:/i.test(condition)
    ? [run("MATCH (n:Disease {id: $id}) RETURN n.id AS id, n.name AS name", { id: condition.toUpperCase() }), "id"]
    : findDisease(condition, 5);
  if (!hits.length) return { gene, verdict: "unknown_condition", why: `No Mondo disease in the store matches '${condition}'.` };
  const m = hits[0];
  const [verdict, cu] = decide(gene, m.id);
  const out = { gene, condition: { id: m.id, name: m.name }, match,
                other_matches: hits.slice(1).map((h) => ({ id: h.id, name: h.name })), verdict };
  if (cu) out.curation = cu;
  return out;
}

// ask.verdict: the deciding verdict and its curation, "up" to one on or above the disease, or "down" to a
// supported one below it (the disease is broader).
function decide(gene, disease) {
  const d = run(kb.cypher.decide, { gene, disease })[0];
  if (!d || !d.kind) return ["no_curation_nearby", null];
  if (d.curation) {
    const cu = curation(d.curation);
    return [d.kind, { ...cu, steps: d.steps, direction: "up", path: run(kb.cypher.path, { from: disease, to: cu.disease })[0].path }];
  }
  const b = run(kb.cypher.below, { gene, disease })[0];
  return ["supported", { ...curation(b.curation), steps: b.path.length - 1, direction: "down", path: b.path }];
}

function checkMany(text, progress) {
  const out = [], lines = text.split(/\r?\n/);
  for (const [i, line] of lines.entries()) {
    if (i % 20 === 19) progress(i + 1, lines.length);
    const m = line.match(/^([^\t,]*)(?:[\t,](.*))?$/);  // split once, like re.split(r"\t|,", line, maxsplit=1)
    const gene = m ? m[1].trim() : "", cond = m && m[2] ? m[2].trim() : "";
    if (!gene || line.trim().startsWith("#") || gene.toLowerCase() === "gene") continue;
    out.push({ input: line.trim(), ...check(gene, cond) });
  }
  return out;
}

self.onmessage = async ({ data }) => {
  try {
    const info = await ready;
    if (data.op === "info") self.postMessage({ id: data.id, info });
    else if (data.op === "labs") self.postMessage({ id: data.id, rows: run(kb.cypher.labs, { name: data.name || null, limit: 50 }) });
    else if (data.op === "lab") self.postMessage({ id: data.id, rows: run(kb.cypher.findings,
      { gene: null, kind: null, submitter: data.name, new_only: !data.all, limit: data.limit || 500 }) });
    else self.postMessage({ id: data.id, results: checkMany(data.text,
      (done, total) => self.postMessage({ id: data.id, progress: { done, total } })) });
  } catch (err) {
    self.postMessage({ id: data.id, error: String(err && err.message || err) });
  }
};
