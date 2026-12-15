import { describe, expect, it } from "vitest";
import { fromFlow, toFlow } from "./flow";
import type { Definition } from "../lib/types";

const defn: Definition = {
  nodes: [
    { id: "t", type: "trigger", position: { x: 0, y: 0 }, data: { label: "Start" } },
    { id: "c", type: "condition", position: { x: 200, y: 0 }, data: { label: "Risky?", source: "t", field: "x", operator: "is_true" } },
    { id: "o", type: "output", position: { x: 400, y: 0 }, data: { label: "Done" } },
  ],
  edges: [{ id: "e1", source: "t", target: "c" }, { id: "e2", source: "c", target: "o", sourceHandle: "true" }],
};

describe("workflow definition mapping", () => {
  it("round-trips a definition through React Flow state", () => {
    const { nodes, edges } = toFlow(defn);
    const back = fromFlow(nodes, edges);
    expect(back.nodes).toEqual(defn.nodes);
    expect(back.edges[1]).toMatchObject({ source: "c", target: "o", sourceHandle: "true", label: "true" });
  });

  it("annotates execution status and marks unvisited steps as skipped", () => {
    const { nodes, edges } = toFlow(defn, { t: "completed", c: "running" });
    expect(nodes.map((n) => n.data.status)).toEqual(["completed", "running", "skipped"]);
    expect(edges.find((e) => e.target === "c")?.animated).toBe(true);
    // status is display-only and never persisted
    expect(fromFlow(nodes, edges).nodes[0].data).not.toHaveProperty("status");
  });
});
