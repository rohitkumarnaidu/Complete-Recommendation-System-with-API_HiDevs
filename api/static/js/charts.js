/* Dependency-free SVG/HTML visualisations: score composition, knowledge graph, experiment charts. */

import { COMPONENTS, COMPONENT_MAP, categoryMeta, esc, normalizeWeights } from "./domain.js";

/* -------------------------------------------------------- scoring breakdown */

export function componentBreakdown(item, weights) {
  const raw = item?.component_scores || {};
  return COMPONENTS.map((component) => {
    const value = Math.max(0, Number(raw[component.key]) || 0);
    const weight = Math.max(0, Number(weights?.[component.key]) || 0);
    return { ...component, raw: value, weight, contribution: value * weight };
  }).filter((row) => row.weight > 0);
}

export function compositionBar(item, weights, label = "Match score composition") {
  const rows = componentBreakdown(item, weights);
  const total = rows.reduce((sum, row) => sum + row.contribution, 0) || 1;
  const segments = rows
    .filter((row) => row.contribution > 0.0005)
    .map(
      (row) =>
        `<span class="comp-seg seg-${row.key}" style="width:${((row.contribution / total) * 100).toFixed(2)}%" title="${esc(row.label)} · ${row.contribution.toFixed(2)}"></span>`,
    )
    .join("");
  return `<div class="comp-bar" role="img" aria-label="${esc(label)}">${segments}</div>`;
}

export function scoreReconciliation(item, weights) {
  const weighted = Math.min(
    1,
    componentBreakdown(item, weights).reduce((sum, row) => sum + row.contribution, 0),
  );
  const rawScore = Number(item?.score);
  const score = Number.isFinite(rawScore) ? Math.max(0, Math.min(1, rawScore)) : weighted;
  const penalty = Math.max(0, weighted - score);
  return { weighted, penalty, score, hasPenalty: penalty > 0.0005 };
}

export function contributionRows(item, weights, limit = 0) {
  const rows = componentBreakdown(item, weights)
    .filter((row) => row.raw > 0.0001)
    .sort((a, b) => b.contribution - a.contribution);
  const visible = limit > 0 ? rows.slice(0, limit) : rows;
  const max = Math.max(...visible.map((row) => row.contribution), 0.0001);
  return visible
    .map(
      (row) => `
      <div class="contrib-row" title="${esc(row.description)}">
        <div class="contrib-head">
          <span class="contrib-name">${esc(row.short)}<span class="contrib-weight">${Math.round(row.weight * 100)}% weight</span></span>
          <span class="contrib-value">${row.contribution.toFixed(2)}</span>
        </div>
        <div class="contrib-track"><span class="seg-${row.key}" style="width:${Math.max(3, (row.contribution / max) * 100).toFixed(1)}%"></span></div>
      </div>`,
    )
    .join("");
}

/* ---------------------------------------------------------- knowledge graph */

const GRAPH_NODES = {
  python: [118, 66],
  sql: [118, 154],
  statistics: [118, 242],
  "web-development": [118, 330],
  javascript: [118, 420],
  docker: [118, 520],
  "data-analysis": [480, 102],
  "machine-learning": [480, 226],
  "api-design": [480, 350],
  "cloud-computing": [480, 494],
  "deep-learning": [842, 138],
  nlp: [842, 252],
  "system-design": [842, 366],
  mlops: [842, 488],
};

const NODE_W = 208;
const NODE_H = 44;

function fallbackPosition(index, total) {
  const columns = 3;
  const perColumn = Math.ceil(total / columns);
  const column = Math.floor(index / perColumn);
  const row = index % perColumn;
  const x = [118, 480, 842][Math.min(column, 2)];
  const y = 70 + row * (440 / Math.max(perColumn - 1, 1));
  return [x, y];
}

export function graphLayout(graph) {
  const nodes = graph?.nodes || [];
  const positions = new Map();
  nodes.forEach((node, index) => {
    positions.set(node.id, GRAPH_NODES[node.slug] || fallbackPosition(index, nodes.length));
  });
  return positions;
}

function edgeGeometry(a, b, _isPrereq) {
  const dx = b[0] - a[0];
  if (Math.abs(dx) < 40) {
    // Same column: bow the curve to the outer side so it remains visible.
    const side = a[1] < b[1] ? 1 : -1;
    const bow = 92 * side;
    const x1 = a[0];
    const y1 = a[1];
    const x2 = b[0];
    const y2 = b[1];
    return {
      d: `M ${x1} ${y1} C ${x1 + bow} ${y1 + 6}, ${x2 + bow} ${y2 - 6}, ${x2} ${y2}`,
      end: null,
      arrow: null,
    };
  }
  const dir = dx > 0 ? 1 : -1;
  const startX = a[0] + dir * (NODE_W / 2);
  const endX = b[0] - dir * (NODE_W / 2 - 2);
  const startY = a[1];
  const endY = b[1];
  const bend = Math.max(45, Math.abs(endX - startX) * 0.45);
  const d = `M ${startX} ${startY} C ${startX + dir * bend} ${startY}, ${endX - dir * bend} ${endY}, ${endX} ${endY}`;
  const arrow = `M ${endX} ${endY} l ${-dir * 9} -4.8 l 0 9.6 Z`;
  return { d, start: [startX, startY], end: [endX, endY], arrow };
}

export function knowledgeGraphSvg(graph, { selectedSlug = null, query = "" } = {}) {
  const nodes = graph?.nodes || [];
  const edges = graph?.edges || [];
  const positions = graphLayout(graph);
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const needle = String(query || "").trim().toLowerCase();
  const selected = selectedSlug ? nodes.find((node) => node.slug === selectedSlug) : null;
  const matches = needle
    ? new Set(
        nodes
          .filter(
            (node) =>
              node.name.toLowerCase().includes(needle) || node.category.toLowerCase().includes(needle),
          )
          .map((node) => node.id),
      )
    : null;

  const connected = new Set();
  if (selected) {
    connected.add(selected.id);
    edges.forEach((edge) => {
      if (edge.source === selected.id) connected.add(edge.target);
      if (edge.target === selected.id) connected.add(edge.source);
    });
  }

  const edgeMarkup = edges
    .map((edge) => {
      const a = byId.get(edge.target); // prerequisite / first endpoint
      const b = byId.get(edge.source);
      if (!a || !b) return "";
      const pa = positions.get(a.id);
      const pb = positions.get(b.id);
      if (!pa || !pb) return "";
      const isPrereq = edge.relation === "prerequisite";
      // Direction for prerequisite edges: prerequisite -> dependent skill.
      const from = isPrereq ? pa : pa;
      const to = isPrereq ? pb : pb;
      const geo = edgeGeometry(from, to, isPrereq);
      const active = selected && (edge.source === selected.id || edge.target === selected.id);
      const queryActive = matches && (matches.has(edge.source) || matches.has(edge.target));
      let opacity = isPrereq ? 0.55 : 0.12 + Math.min(0.22, (Number(edge.weight) || 0) * 0.35);
      if (active) opacity = isPrereq ? 0.95 : 0.72;
      else if (selected) opacity *= 0.13;
      if (needle && !active) opacity *= queryActive ? 1 : 0.12;
      const marker = isPrereq && geo.arrow ? `<path class="graph-arrow${active ? " is-active" : ""}" d="${geo.arrow}" />` : "";
      return `<path class="graph-edge ${isPrereq ? "is-prereq" : "is-related"}${active ? " is-active" : ""}" d="${geo.d}" stroke-width="${isPrereq ? (active ? 2.6 : 1.7) : (active ? 2 : 1.05)}" stroke-opacity="${opacity.toFixed(2)}" data-source="${edge.source}" data-target="${edge.target}" data-relation="${esc(edge.relation)}" />${marker}`;
    })
    .join("");

  const nodeMarkup = nodes
    .map((node) => {
      const pos = positions.get(node.id);
      if (!pos) return "";
      const [cx, cy] = pos;
      const meta = categoryMeta(node.category);
      const x = cx - NODE_W / 2;
      const y = cy - NODE_H / 2;
      const isSelected = selected && selected.id === node.id;
      const isMatch = matches && matches.has(node.id);
      let dimmed = false;
      if (selected && !connected.has(node.id)) dimmed = true;
      if (needle && !isMatch && !(selected && connected.has(node.id))) dimmed = true;
      const cls = [
        "graph-node",
        `cat-${meta.slug}`,
        isSelected ? "is-selected" : "",
        isMatch ? "is-match" : "",
        dimmed ? "is-muted" : "",
        node.prerequisites?.length ? "has-prereq" : "is-foundation",
      ]
        .filter(Boolean)
        .join(" ");
      const fontSize = node.name.length > 21 ? 10.2 : 11.5;
      const prereqText = node.prerequisites?.length
        ? `Requires ${node.prerequisites.join(", ")}`
        : "Foundational skill";
      return `<g class="${cls}" data-skill-slug="${esc(node.slug)}" tabindex="0" role="button" aria-label="${esc(node.name)}, ${esc(node.category)}. ${esc(prereqText)}.">
        <title>${esc(node.name)} · ${esc(node.category)} · ${esc(prereqText)}</title>
        <rect class="graph-node-box" x="${x}" y="${y}" width="${NODE_W}" height="${NODE_H}" rx="11" />
        <circle class="graph-node-dot" cx="${x + 20}" cy="${cy}" r="4.6" />
        <text class="graph-node-label" x="${x + 34}" y="${cy + 0.5}" font-size="${fontSize}" dominant-baseline="central">${esc(node.name)}</text>
      </g>`;
    })
    .join("");

  const legend = `
    <div class="graph-legend" aria-hidden="true">
      <span><i class="legend-line is-prereq"></i>Prerequisite path</span>
      <span><i class="legend-line is-related"></i>Related / co-occurrence</span>
      <span><i class="legend-dot"></i>Selected skill</span>
    </div>
  `;

  return `<svg class="graph-svg" viewBox="0 0 960 580" role="img" aria-label="Skill knowledge graph with prerequisite and co-occurrence links">${edgeMarkup}${nodeMarkup}</svg>${legend}`;
}

/* --------------------------------------------------------- experiment stats */

export function wilsonInterval(successes, n, z = 1.96) {
  if (!n) return [0, 0];
  const p = successes / n;
  const denom = 1 + (z * z) / n;
  const center = (p + (z * z) / (2 * n)) / denom;
  const margin = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / denom;
  return [Math.max(0, center - margin), Math.min(1, center + margin)];
}

function erf(x) {
  const sign = x < 0 ? -1 : 1;
  const abs = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * abs);
  const y =
    1 -
    ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) *
      t *
      Math.exp(-abs * abs);
  return sign * y;
}

function normalCdf(x) {
  return 0.5 * (1 + erf(x / Math.SQRT2));
}

export function twoProportionTest(control, treatment) {
  const n1 = Number(control?.events) || 0;
  const n2 = Number(treatment?.events) || 0;
  if (!n1 || !n2) return null;
  const s1 = Number(control.positive_events) || 0;
  const s2 = Number(treatment.positive_events) || 0;
  const p1 = s1 / n1;
  const p2 = s2 / n2;
  const pooled = (s1 + s2) / (n1 + n2);
  const se = Math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2));
  if (!se) return { delta: p2 - p1, z: 0, pValue: 1 };
  const z = (p2 - p1) / se;
  const pValue = 2 * (1 - normalCdf(Math.abs(z)));
  return { delta: p2 - p1, z, pValue };
}

export function formatPValue(p) {
  if (p == null || Number.isNaN(p)) return "—";
  if (p < 0.001) return "p < 0.001";
  return `p ≈ ${p.toFixed(2)}`;
}

export function ciComparisonChart(variants) {
  const order = ["control", "treatment"];
  const rows = order
    .filter((name) => variants?.[name])
    .map((name) => {
      const item = variants[name];
      const [lo, hi] = wilsonInterval(Number(item.positive_events) || 0, Number(item.events) || 0);
      return `
        <div class="ci-row">
          <div class="ci-label"><span class="variant-swatch ${name}"></span>${esc(name)}</div>
          <div class="ci-track">
            <span class="ci-fill ${name}" style="width:${(Number(item.positive_rate) * 100).toFixed(2)}%"></span>
            <span class="ci-whisker" style="left:${(lo * 100).toFixed(2)}%; width:${Math.max(0.6, (hi - lo) * 100).toFixed(2)}%" title="95% Wilson interval ${(lo * 100).toFixed(1)}%–${(hi * 100).toFixed(1)}%"><i></i><i></i></span>
          </div>
          <div class="ci-value">${(Number(item.positive_rate) * 100).toFixed(1)}%</div>
        </div>`;
    })
    .join("");
  return `<div class="ci-chart" role="img" aria-label="Positive feedback rate by variant with 95% confidence intervals">
    ${rows}
    <div class="ci-axis"><span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span></div>
    <p class="ci-caption">Bars show positive feedback rate; whiskers mark the 95% Wilson confidence interval.</p>
  </div>`;
}

export function weightsBar(weights) {
  const normalized = normalizeWeights(weights || {});
  const order = COMPONENTS.map((component) => component.key).filter(
    (key) => (normalized[key] || 0) > 0.0001,
  );
  const segments = order
    .map((key) => {
      const component = COMPONENT_MAP.get(key);
      const value = normalized[key];
      return `<span class="comp-seg seg-${key}" style="width:${(value * 100).toFixed(2)}%" title="${esc(component?.label || key)} · ${(value * 100).toFixed(1)}%"></span>`;
    })
    .join("");
  return `<div class="comp-bar weight-bar" role="img" aria-label="Ranking weight distribution">${segments}</div>`;
}
