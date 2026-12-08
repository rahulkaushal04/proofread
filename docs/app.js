// The page: sends the pasted list to worker.js (Relate in this tab) and renders the verdicts.
const EXAMPLE = `SCN4B, long QT syndrome 10
BRIP1, hereditary breast carcinoma
ABCC9, Brugada syndrome
ABCC9, Cantu syndrome
ACTC1, arrhythmogenic right ventricular cardiomyopathy
RAD51C, Fanconi anemia complementation group O
ABCA4, age related macular degeneration 2
ABCA4, Stargardt disease
MLH3, Lynch syndrome
BRCA1, hereditary breast carcinoma`;

// verdict -> [label, tone, order in the counts]
const VERDICT = {
  contradicted: ["Contradicted", "negative"],
  limited: ["Limited", "warning"],
  supported: ["Supported", "positive"],
  no_curation_nearby: ["No curation nearby", "neutral"],
  no_condition: ["No condition", "neutral"],
  out_of_scope: ["Gene not in scope", "neutral"],
  unknown_condition: ["Condition not found", "neutral"],
};
const NONE_NEARBY = "No ClinGen curation of this gene sits on or above this disease in Mondo.";

const $ = (id) => document.getElementById(id);
const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k === "class" ? (n.className = v) : n.setAttribute(k, v);
  for (const k of kids) if (k !== null && k !== undefined) n.append(k);
  return n;
};
const pill = (verdict, text) => el("span", { class: `pill ${VERDICT[verdict][1]}` }, text || VERDICT[verdict][0]);

const worker = new Worker("worker.js", { type: "module" });
let seq = 0;
const pending = new Map();
worker.onmessage = ({ data }) => {
  if (data.progress) { $("res-meta").textContent = `Checking line ${data.progress.done} of ${data.progress.total}…`; return; }
  pending.get(data.id)?.(data);
  pending.delete(data.id);
};
worker.onerror = (e) => fail(e.message || "The engine could not start.");
const ask = (msg) => new Promise((resolve) => { const id = ++seq; pending.set(id, resolve); worker.postMessage({ id, ...msg }); });

function fail(message) {
  $("engine").textContent = `Relate did not load: ${message}`;
  $("engine").classList.add("error");
}

ask({ op: "info" }).then(({ info, error }) => {
  if (error) return fail(error);
  const f = (n) => n.toLocaleString("en-US");
  $("engine").textContent = `Relate ${info.version} in this tab · ${f(info.curations)} ClinGen curations of ${f(info.genes)} genes · ${f(info.diseases)} Mondo diseases · ${f(info.findings)} findings · loaded in ${f(info.ms)} ms`;
  $("run").disabled = false;
  $("lab-q").disabled = false;
  showLabs().then(() => $("labs").querySelector("tr.row")?.click());
  $("cypher").textContent = info.decide.trim();
  if (!$("list").value.trim()) {
    $("list").value = EXAMPLE;
    $("form").requestSubmit();
  }
});

$("example").addEventListener("click", () => { $("list").value = EXAMPLE; $("list").focus(); });
$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("run").disabled = true;
  $("run").textContent = "Checking…";
  const t = performance.now();
  const { results, error } = await ask({ op: "check", text: $("list").value });
  $("run").disabled = false;
  $("run").textContent = "Check list";
  if (error) return fail(error);
  render(results, Math.round(performance.now() - t));
});

function curationCell(r) {
  const cu = r.curation;
  if (!cu) return el("span", { class: "muted" }, "–");
  return el("span", {}, el("span", { class: "strong" }, cu.classification), ` for ${cu.label}`,
            el("span", { class: "muted" }, " · ", el("span", { class: "date" }, cu.date)));
}

function ladder(r) {
  const box = el("div", { class: "detail" });
  const cu = r.curation;
  if (cu) {
    const ol = el("ol", { class: "ladder", "aria-label": "Mondo is_a path from the condition to the curated disease" });
    cu.path.forEach((n, i) => {
      const top = i === cu.path.length - 1;
      ol.append(el("li", { class: top ? "top" : "" },
        el("span", { class: "id" }, n.id), el("span", { class: "name" }, n.name),
        top ? pill(r.verdict, cu.classification) : null));
    });
    const n = `${cu.steps} is_a ${cu.steps === 1 ? "step" : "steps"}`;
    box.append(el("p", { class: "lede" }, cu.steps === 0
      ? `ClinGen curated ${r.gene} for this disease itself.`
      : cu.direction === "down"
        ? `This disease is broader than one ClinGen supports for ${r.gene}, ${n} down, so the call is not flagged.`
        : `${n} up from the condition to the disease ClinGen curated for ${r.gene}.`),
      ol,
      el("p", { class: "small" }, `${cu.moi ? cu.moi + " · " : ""}classified ${cu.date} · `,
        el("a", { href: cu.report, target: "_blank", rel: "noopener" }, "ClinGen report")));
  } else {
    box.append(el("p", { class: "lede" }, r.why || NONE_NEARBY));
  }
  if (r.match === "search") {
    box.append(el("p", { class: "small guess-note" }, `"${r.input.match(/[\t,](.*)$/)[1].trim()}" is not a Mondo name or synonym, so the disease above is the closest search hit, not a sure match. Check it, or give the Mondo ID.`));
  }
  if (r.other_matches?.length) {
    box.append(el("p", { class: "small muted" }, "Other Mondo matches for this name: ",
      r.other_matches.map((m) => `${m.name} (${m.id})`).join(" · ")));
  }
  return box;
}

function render(results, ms) {
  const body = $("rows");
  body.replaceChildren();
  const counts = {};
  results.forEach((r, i) => {
    counts[r.verdict] = (counts[r.verdict] || 0) + 1;
    const cond = r.condition
      ? el("span", {}, r.condition.name, el("span", { class: "id muted" }, ` ${r.condition.id}`),
           r.match === "search" ? el("span", { class: "guess", title: "Closest search hit, not an exact Mondo name" }, "guessed") : null)
      : el("span", { class: "muted" }, r.input.match(/[\t,](.*)$/)?.[1].trim() || "none given");
    const row = el("tr", { class: "row", tabindex: "0", "aria-expanded": "false", "aria-controls": `d${i}` },
      el("td", {}, pill(r.verdict, r.curation && r.verdict !== "supported" ? r.curation.classification : null)),
      el("td", { class: "gene" }, r.gene), el("td", {}, cond), el("td", {}, curationCell(r)));
    const detail = el("tr", { class: "detail-row", id: `d${i}`, hidden: "" }, el("td", { colspan: "4" }, ladder(r)));
    const toggle = () => {
      const open = row.getAttribute("aria-expanded") === "true";
      row.setAttribute("aria-expanded", String(!open));
      detail.hidden = open;
    };
    row.addEventListener("click", toggle);
    row.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
    body.append(row, detail);
  });
  if (!results.length) body.append(el("tr", { class: "empty" }, el("td", { colspan: "4" }, "No pairs found. Put a gene and a condition on each line, split by a comma or a tab.")));

  const weak = (counts.contradicted || 0) + (counts.limited || 0);
  $("finding").textContent = results.length
    ? `${weak} of ${results.length} ${results.length === 1 ? "call rests" : "calls rest"} on a gene-disease link ClinGen rates Disputed, Refuted, No Known or Limited.`
    : "Paste a list, one gene and condition per line, and check it.";
  const guessed = results.filter((r) => r.match === "search").length;
  $("res-meta").textContent = `${results.length} checked in ${ms} ms` + (guessed ? ` · ${guessed} ${guessed === 1 ? "condition" : "conditions"} guessed` : "");
  const dl = $("counts");
  dl.replaceChildren();
  for (const v of Object.keys(VERDICT)) {
    dl.append(el("div", { class: counts[v] ? "" : "zero" }, el("dt", {}, VERDICT[v][0]), el("dd", {}, String(counts[v] || 0))));
  }
  const first = body.querySelector("tr.row");
  if (first && (results[0].verdict === "contradicted" || results[0].verdict === "limited")) first.click();
}

// Findings in ClinVar, by lab: the same Cypher as `proofread lab` (ask.LABS, ask.FINDINGS), run in the worker.
const KIND = { contradicted: "negative", limited: "warning" };
let labTimer;
$("lab-q").addEventListener("input", () => { clearTimeout(labTimer); labTimer = setTimeout(showLabs, 150); });

async function showLabs() {
  const name = $("lab-q").value.trim();
  const { rows, error } = await ask({ op: "labs", name });
  if (error) return fail(error);
  const body = $("labs");
  body.replaceChildren();
  for (const r of rows) {
    const tr = el("tr", { class: "row", tabindex: "0" },
      el("td", {}, r.submitter), el("td", { class: "num" }, r.new.toLocaleString("en-US")),
      el("td", { class: "num" }, r.new_contradicted.toLocaleString("en-US")),
      el("td", { class: "num" }, r.new_before.toLocaleString("en-US")),
      el("td", { class: "num muted" }, r.calls.toLocaleString("en-US")));
    const open = () => showLab(r, tr);
    tr.addEventListener("click", open);
    tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
    body.append(tr);
  }
  if (!rows.length) body.append(el("tr", { class: "empty" }, el("td", { colspan: "5" }, `No lab with findings has "${name}" in its name.`)));
  $("browse-meta").textContent = name ? `${rows.length} ${rows.length === 1 ? "lab" : "labs"} match` : "Labs with the most findings ClinVar does not flag";
}

// ask.CSV_COLUMNS and ask.findings_csv: the same columns and quoting as `proofread lab NAME --csv`.
const CSV_COLUMNS = ["scv", "clinvar_url", "gene", "variant", "submitter", "finding", "clingen_classification",
                     "clingen_disease", "timing", "also_names", "clinvar_flagged"];
const csvCell = (v) => /[",\r\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v;
function findingsCsv(rows) {
  const lines = [CSV_COLUMNS, ...rows.map((r) => [r.scv, `https://www.ncbi.nlm.nih.gov/clinvar/${r.scv}/`, r.gene,
    r.variant || "", r.submitter, r.kind, r.curation, r.disease, r.timing, r.also.join("; "), r.flagged ? "yes" : "no"])];
  return lines.map((l) => l.map(csvCell).join(",")).join("\n") + "\n";
}
let currentLab = null;
$("csv").addEventListener("click", async () => {
  const { rows, error } = await ask({ op: "lab", name: currentLab, limit: 1000000 });
  if (error) return fail(error);
  const a = el("a", { href: URL.createObjectURL(new Blob([findingsCsv(rows)], { type: "text/csv" })),
                      download: `proofread-${currentLab.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "")}.csv` });
  a.click();
  URL.revokeObjectURL(a.href);
});

async function showLab(lab, tr) {
  for (const x of $("labs").querySelectorAll("tr[aria-current]")) x.removeAttribute("aria-current");
  tr.setAttribute("aria-current", "true");
  const { rows, error } = await ask({ op: "lab", name: lab.submitter });
  if (error) return fail(error);
  $("lab-h").textContent = lab.submitter;
  currentLab = lab.submitter;
  $("csv").disabled = false;
  $("lab-sum").textContent = `${lab.new.toLocaleString("en-US")} of its ${lab.calls.toLocaleString("en-US")} pathogenic calls in these genes rest on a weak ClinGen link that ClinVar does not flag; ${lab.new_before.toLocaleString("en-US")} were last evaluated before ClinGen's verdict.` + (rows.length < lab.new ? ` The first ${rows.length} are listed, contradicted first; the CSV has all of them.` : "");
  const body = $("lab-rows");
  body.replaceChildren();
  for (const f of rows) {
    body.append(el("tr", {},
      el("td", {}, el("span", { class: `pill ${KIND[f.kind]}` }, f.curation)),
      el("td", { class: "gene" }, f.gene),
      el("td", {}, el("span", { class: "variant" }, f.variant || ""), el("div", { class: "small" },
        el("a", { href: `https://www.ncbi.nlm.nih.gov/clinvar/?term=${f.scv}`, target: "_blank", rel: "noopener" }, f.scv))),
      el("td", {}, f.disease, f.timing === "before" ? el("div", { class: "small" }, "evaluated before ClinGen's call") : null,
        f.also?.length ? el("div", { class: "small guess-note" }, `Also names ${f.also.join("; ")}, which ClinGen has not curated for ${f.gene}: the call may be for that.`) : null)));
  }
}
