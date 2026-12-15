/* Pure-SVG Cluster & Provenance Graph. Radial rings: entity/golden at the
   centre, source fragments on the first ring, attribute values on the outer
   ring. Edges keep their proof/proposer labels; clicking a node inspects the
   evidence in a panel below the canvas. No external charting library. */

import { clear, h, svgEl } from "../core/dom.js";
import { fetchGraph } from "../core/api.js";

function truncate(value, limit) {
  const text = String(value == null ? "" : value);
  return text.length > limit ? `${text.slice(0, limit - 1)}…` : text;
}

function ringFor(node) {
  const id = String(node.node_id || "");
  if (node.node_type === "Golden" || node.node_type === "Entity") {
    return node.source === "Splink" ? 1 : 0;
  }
  if (id.includes("-value-")) return 2;
  return 1;
}

function fillFor(node) {
  if (node.node_type === "Golden") return "#059669";
  if (node.node_type === "Entity") return "#4b41e1";
  if (String(node.node_id || "").includes("-value-")) return "#e0f2fe";
  return "#f8fafc";
}

function strokeFor(edge) {
  if (edge.edge_type === "verified_link") return "#059669";
  if (edge.edge_type === "cluster_member") return "#7c3aed";
  if (edge.edge_type === "proposed_link") return "#2563eb";
  return "#94a3b8";
}

export function renderClusterGraph(container, graph, onInspect) {
  if (!container) return;
  clear(container);
  const nodes = graph && Array.isArray(graph.nodes) ? graph.nodes : [];
  const edges = graph && Array.isArray(graph.edges) ? graph.edges : [];
  if (!nodes.length) {
    container.appendChild(
      h("p", { class: "font-body-sm text-body-sm text-text-muted" }, "No persisted graph nodes for this entity yet.")
    );
    return;
  }

  const width = 720;
  const height = 420;
  const cx = width / 2;
  const cy = height / 2;
  const radii = [0, 100, 170];
  const byRing = [[], [], []];
  nodes.forEach((node) => byRing[ringFor(node)].push(node));
  const positions = new Map();
  byRing.forEach((ringNodes, ring) => {
    ringNodes.forEach((node, index) => {
      const angle = -Math.PI / 2 + (index * 2 * Math.PI) / Math.max(1, ringNodes.length);
      positions.set(node.node_id, {
        node,
        x: cx + Math.cos(angle) * radii[ring],
        y: cy + Math.sin(angle) * radii[ring],
      });
    });
  });

  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "w-full h-auto",
    role: "img",
    "aria-label": "Cluster and provenance graph",
  });
  svg.appendChild(svgEl("rect", { x: 0, y: 0, width, height, fill: "transparent" }));

  for (const edge of edges) {
    const from = positions.get(edge.from_node_id);
    const to = positions.get(edge.to_node_id);
    if (!from || !to) continue;
    const line = svgEl("line", {
      x1: from.x,
      y1: from.y,
      x2: to.x,
      y2: to.y,
      stroke: strokeFor(edge),
      "stroke-width": edge.edge_type === "has_attribute" ? 1 : 2,
      "stroke-dasharray": edge.edge_type === "proposed_link" ? "5 3" : "none",
      opacity: 0.75,
    });
    svg.appendChild(line);
    const labelText = truncate(edge.proof || edge.edge_type || "", 24);
    if (labelText) {
      svg.appendChild(
        svgEl(
          "text",
          {
            x: (from.x + to.x) / 2,
            y: (from.y + to.y) / 2 - 3,
            "text-anchor": "middle",
            "font-size": 9,
            fill: "#475569",
          },
          labelText
        )
      );
    }
  }

  const inspect = h(
    "div",
    { class: "mt-space-sm rounded-lg border border-border-subtle bg-surface-muted p-3 font-body-sm text-body-sm text-text-body" },
    "Click a node to inspect its evidence."
  );

  for (const { node, x, y } of positions.values()) {
    const group = svgEl("g", { tabindex: "0", role: "button", "aria-label": `Inspect ${node.node_id}` });
    group.appendChild(svgEl("title", {}, `${node.node_type} · ${node.node_id}`));
    group.appendChild(
      svgEl("circle", {
        cx: x,
        cy: y,
        r: node.node_type === "Golden" ? 24 : 19,
        fill: fillFor(node),
        stroke: "#334155",
        "stroke-width": 1.2,
      })
    );
    const label = node.source || node.entity_id || node.node_type;
    group.appendChild(
      svgEl(
        "text",
        { x, y: y - 1, "text-anchor": "middle", "font-size": 9, "font-weight": 700, fill: node.node_type === "Golden" ? "#ffffff" : "#0f172a" },
        truncate(node.node_type, 10)
      )
    );
    group.appendChild(
      svgEl(
        "text",
        { x, y: y + 11, "text-anchor": "middle", "font-size": 8.5, fill: node.node_type === "Golden" ? "#ffffff" : "#475569" },
        truncate(label, 14)
      )
    );
    const inspectNode = () => {
      const related = edges.filter((edge) => edge.from_node_id === node.node_id || edge.to_node_id === node.node_id);
      clear(inspect);
      inspect.appendChild(h("p", { class: "font-code-sm text-code-sm font-bold text-text-primary break-words" }, node.node_id));
      inspect.appendChild(
        h(
          "p",
          { class: "font-caption-micro text-caption-micro text-text-muted mt-1" },
          `${node.node_type} · ${node.entity_type}/${node.entity_id} · source ${node.source || "—"} · decision ${node.decision_id || "—"}`
        )
      );
      if (related.length) {
        const list = h("ul", { class: "mt-1 list-disc pl-4 font-code-sm text-code-sm text-text-body" });
        related.slice(0, 8).forEach((edge) => {
          list.appendChild(
            h("li", { class: "break-words" }, `${edge.edge_type} · ${edge.proof || "—"} · via ${edge.proposer || "—"}${edge.rule_fired ? ` · ${edge.rule_fired}` : ""}`)
          );
        });
        inspect.appendChild(list);
      }
      if (onInspect) onInspect(node, related);
    };
    group.addEventListener("click", inspectNode);
    group.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        inspectNode();
      }
    });
    svg.appendChild(group);
  }

  container.appendChild(svg);
  container.appendChild(inspect);
}

export async function loadAndRenderClusterGraph(container, entityType, entityId, onInspect) {
  if (!entityType || !entityId) return null;
  const graph = await fetchGraph(entityType, entityId);
  renderClusterGraph(container, graph, onInspect);
  return graph;
}
