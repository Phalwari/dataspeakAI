import { useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  useEdgesState,
  useNodesState,
  type Edge,
  type Node,
  type ReactFlowInstance,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { toPng } from "html-to-image";
import { Download, Maximize2 } from "lucide-react";
import { TableNode } from "../erd/TableNode";
import {
  transformErdDataToGraph,
  type DatabaseErdResponse,
  type TableNodeData,
} from "../../utils/erdTransform";
import { getLayoutedElements, type LayoutDirection } from "../../utils/erdLayout";

const nodeTypes = {
  tableNode: TableNode,
};

interface SqlToErdCanvasProps {
  erd: DatabaseErdResponse;
  direction: LayoutDirection;
}

export default function SqlToErdCanvas({ erd, direction }: SqlToErdCanvasProps) {
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const flowRef = useRef<ReactFlowInstance<Node<TableNodeData>, Edge> | null>(null);
  const [exporting, setExporting] = useState(false);

  const initialGraph = useMemo(() => {
    const transformed = transformErdDataToGraph(erd, {
      direction,
      showInferred: false,
      showPkFkOnly: false,
    });
    return getLayoutedElements(transformed.nodes, transformed.edges, { direction });
  }, [erd, direction]);

  const [nodes, setNodes, onNodesChange] = useNodesState<Node<TableNodeData>>(initialGraph.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initialGraph.edges);

  useEffect(() => {
    setNodes(initialGraph.nodes);
    setEdges(initialGraph.edges);
    if (flowRef.current && initialGraph.nodes.length > 0) {
      requestAnimationFrame(() => {
        flowRef.current?.fitView({ padding: 0.2, duration: 200 });
      });
    }
  }, [initialGraph, setNodes, setEdges]);

  async function handleExportPng() {
    if (!wrapperRef.current) return;
    const viewportEl =
      (wrapperRef.current.querySelector(".react-flow__viewport") as HTMLElement | null) ??
      wrapperRef.current;
    setExporting(true);
    try {
      const dataUrl = await toPng(viewportEl, {
        cacheBust: true,
        backgroundColor: getComputedStyle(document.documentElement).getPropertyValue("--background").trim() || "#0f172a",
        pixelRatio: 2,
      });
      const link = document.createElement("a");
      link.download = "dataspeak-erd.png";
      link.href = dataUrl;
      link.click();
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-end gap-2 border-b border-[var(--border)] bg-[var(--card)] px-3 py-2">
        <button
          type="button"
          onClick={() => flowRef.current?.fitView({ padding: 0.2, duration: 200 })}
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
        >
          <Maximize2 className="h-3.5 w-3.5" aria-hidden="true" />
          Fit View
        </button>
        <button
          type="button"
          disabled={exporting || nodes.length === 0}
          onClick={() => void handleExportPng()}
          className="inline-flex items-center gap-1.5 rounded-md bg-[var(--primary)] px-2.5 py-1 text-xs font-medium text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-50"
        >
          <Download className="h-3.5 w-3.5" aria-hidden="true" />
          {exporting ? "Exporting..." : "Export PNG"}
        </button>
      </div>

      <div ref={wrapperRef} className="relative h-[520px] w-full bg-[var(--background)]">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          nodeTypes={nodeTypes}
          onInit={(instance) => {
            flowRef.current = instance;
            if (initialGraph.nodes.length > 0) {
              instance.fitView({ padding: 0.2 });
            }
          }}
          fitView
          minZoom={0.2}
          maxZoom={2}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={18} size={1} />
          <Controls showInteractive={false} />
          <MiniMap zoomable pannable className="!bg-[var(--card)] !border !border-[var(--border)]" />
        </ReactFlow>
      </div>
    </div>
  );
}
