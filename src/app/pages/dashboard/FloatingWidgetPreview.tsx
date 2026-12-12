import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { WidgetAppearance } from "../../../widget/appearance";

/**
 * The real /widget.js floating over the page like it will on a customer's site.
 *
 * It runs in a sandboxed srcdoc iframe (no allow-same-origin, see AGENTS.md §4.6) that
 * is only as large as what it shows: the launcher while closed, the launcher plus the
 * chat panel while open. The dashboard owns the geometry. It places the frame, decides
 * which side of the launcher the panel opens on (wherever there is room) and tells the
 * frame where to draw the launcher and panel. The srcdoc bridge reports open/closed and
 * drag movement with postMessage. The launcher and the panel header can be dragged
 * anywhere on the page. Like the real widget, the open chat closes only from its own close
 * buttons or Esc; clicking or scrolling elsewhere on the dashboard leaves it open.
 *
 * Unsaved appearance edits are pushed into the frame (`action: "appearance"`), which the
 * widget applies only in preview mode, so the preview follows the editor without a reload.
 * The bridge reports the launcher's real size, since its shape and label change it.
 */
export const PREVIEW_MESSAGE_SOURCE = "dataspeak-preview";
/** The proactive greeting's width in the preview frame. */
const TEASER_W = 260;
export const DASHBOARD_MESSAGE_SOURCE = "dataspeak-dashboard";

/** Bridge for the srcdoc: open state, dragging, layout and close requests. */
export const PREVIEW_BRIDGE_SCRIPT = `
(function () {
  var SRC = "${PREVIEW_MESSAGE_SOURCE}";
  var TEASER_W = ${TEASER_W};
  function widgetRoot() {
    var host = Array.prototype.find.call(document.body.children, function (el) { return el.shadowRoot; });
    return host && host.shadowRoot;
  }
  function send(msg) { msg.source = SRC; parent.postMessage(msg, "*"); }

  var wasOpen = false;
  var lastSize = "";
  var lastTeaser = "";
  function reportTeaser() {
    var root = widgetRoot();
    var t = root && root.querySelector(".dataspeak-teaser");
    var w = t ? Math.ceil(t.offsetWidth) : 0, h = t ? Math.ceil(t.offsetHeight) : 0;
    var size = t && w && h ? w + "x" + h : "";
    if (size === lastTeaser) return;
    lastTeaser = size;
    send({ teaserSize: size ? { width: w, height: h } : null });
  }
  function reportLauncher() {
    var root = widgetRoot();
    var launcher = root && root.querySelector(".dataspeak-launcher");
    if (!launcher) return;
    var w = Math.ceil(launcher.offsetWidth), h = Math.ceil(launcher.offsetHeight);
    if (!w || !h || w + "x" + h === lastSize) return;
    lastSize = w + "x" + h;
    send({ launcherSize: { width: w, height: h } });
  }
  function report() {
    var root = widgetRoot();
    var panel = root && root.querySelector(".dataspeak-panel");
    var open = !!(panel && panel.classList.contains("open"));
    if (open !== wasOpen) { wasOpen = open; send({ open: open }); }
    reportLauncher();
    reportTeaser();
  }
  function close() {
    var root = widgetRoot();
    var launcher = root && root.querySelector(".dataspeak-launcher");
    if (wasOpen && launcher) launcher.click();
  }

  // Layout from the dashboard: where to draw the launcher and the panel in this frame.
  function applyLayout(layout) {
    var root = widgetRoot();
    if (!root) return;
    var style = root.getElementById("ds-preview-layout");
    if (!style) { style = document.createElement("style"); style.id = "ds-preview-layout"; root.appendChild(style); }
    var l = layout.launcher, p = layout.panel, t = layout.teaser;
    var css = ".dataspeak-container .dataspeak-launcher{left:" + l.left + "px!important;top:" + l.top + "px!important;right:auto!important;bottom:auto!important;touch-action:none;}";
    // A fixed teaser width, so its measured size does not depend on this small frame.
    css += ".dataspeak-container .dataspeak-teaser{width:" + TEASER_W + "px!important;max-width:none!important;"
      + (t ? "left:" + t.left + "px!important;top:" + t.top + "px!important;right:auto!important;bottom:auto!important;" : "visibility:hidden!important;")
      + "}";
    if (p) {
      css += ".dataspeak-container .dataspeak-panel{left:" + p.left + "px!important;top:" + p.top + "px!important;right:auto!important;bottom:auto!important;"
        + "width:" + p.width + "px!important;height:" + p.height + "px!important;max-width:none!important;max-height:none!important;"
        + "border-radius:var(--ds-radius-panel,22px)!important;transform-origin:" + p.origin + "!important;"
        // A shadow that fits inside the frame's padding, so no clipped edge shows.
        + "box-shadow:0 14px 32px rgba(15,23,42,0.2),0 2px 8px rgba(15,23,42,0.08),0 0 0 1px rgba(15,23,42,0.07)!important;}"
        + ".dataspeak-container .dataspeak-header{cursor:grab;user-select:none;-webkit-user-select:none;touch-action:none;}";
    }
    style.textContent = css;
  }

  var tries = 0;
  var timer = setInterval(function () {
    tries += 1;
    var root = widgetRoot();
    if (root && root.querySelector(".dataspeak-panel")) {
      clearInterval(timer);
      new MutationObserver(report).observe(root, { subtree: true, attributes: true, childList: true, characterData: true });
      if (typeof ResizeObserver !== "undefined") {
        new ResizeObserver(reportLauncher).observe(root.querySelector(".dataspeak-launcher"));
      }
      send({ ready: true });
      report();
    }
    if (tries > 150) clearInterval(timer);
  }, 100);

  window.addEventListener("message", function (e) {
    if (e.source !== parent || !e.data || e.data.source !== "${DASHBOARD_MESSAGE_SOURCE}") return;
    if (e.data.action === "close") close();
    if (e.data.action === "layout") applyLayout(e.data);
    if (e.data.action === "dragEnd") { drag = null; document.documentElement.style.cursor = ""; }
  });

  // Dragging: the launcher, or the panel header outside its buttons.
  var drag = null, suppressClick = false;
  function dragHandle(e) {
    var path = e.composedPath ? e.composedPath() : [];
    for (var i = 0; i < path.length; i++) {
      var el = path[i];
      if (!el.classList) continue;
      if (el.classList.contains("dataspeak-launcher")) return el;
      if (el.tagName === "BUTTON" || el.tagName === "A" || el.tagName === "INPUT" || el.tagName === "TEXTAREA") return null;
      if (el.classList.contains("dataspeak-header")) return el;
    }
    return null;
  }
  document.addEventListener("pointerdown", function (e) {
    if (e.button !== 0) return;
    var handle = dragHandle(e);
    if (handle) {
      drag = { x: e.screenX, y: e.screenY, moved: false, handle: handle, id: e.pointerId };
      try { handle.setPointerCapture(e.pointerId); } catch (err) {}
      return;
    }
  });
  // Positions are absolute screen coordinates: once the pointer leaves this small frame
  // the dashboard tracks it with its own overlay, and both sides agree on the result.
  document.addEventListener("pointermove", function (e) {
    if (!drag || e.pointerId !== drag.id) return;
    if (!(e.buttons & 1)) { drag = null; document.documentElement.style.cursor = ""; return; }
    var dx = e.screenX - drag.x, dy = e.screenY - drag.y;
    if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 5) return;
    if (!drag.moved) {
      drag.moved = true;
      send({ dragStart: { screenX: drag.x, screenY: drag.y } });
      document.documentElement.style.cursor = "grabbing";
      try { window.getSelection().removeAllRanges(); } catch (err) {}
    }
    send({ drag: { screenX: e.screenX, screenY: e.screenY } });
  });
  function endDrag(e) {
    if (!drag || e.pointerId !== drag.id) return;
    if (drag.moved) { suppressClick = true; setTimeout(function () { suppressClick = false; }, 0); send({ dragEnd: true }); }
    document.documentElement.style.cursor = "";
    drag = null;
  }
  // Dragging the card never selects the chat text under the pointer.
  document.addEventListener("selectstart", function (e) { if (drag) e.preventDefault(); });
  document.addEventListener("pointerup", endDrag);
  document.addEventListener("pointercancel", endDrag);
  // A drag must not also toggle the launcher.
  window.addEventListener("click", function (e) {
    if (suppressClick) { e.stopImmediatePropagation(); e.preventDefault(); suppressClick = false; }
  }, true);
})();
`;

const PAD = 40; // room around the launcher and panel so their shadows are not clipped
const GAP = 12;
const EDGE = 8; // keep at least this much of the page visible around the widget
const PANEL_SHARE = 0.7; // the open card is at most this share of the window height
const MIN_PANEL_H = 280; // ...but never shorter than this (tiny windows clamp the frame instead)
const PANEL_CLOSE_MS = 280;
const POS_KEY = "dataspeak_widget_preview_pos";

type Point = { x: number; y: number };
/** Launcher box (reported by the frame) and panel size (from the appearance). */
type Dims = { lw: number; lh: number; pw: number; ph: number };
const DEFAULT_DIMS: Dims = { lw: 58, lh: 58, pw: 384, ph: 600 };
type Placement = { above: boolean; alignRight: boolean };
type Layout = {
  frame: { left: number; top: number; width: number; height: number };
  launcher: { left: number; top: number };
  panel: { left: number; top: number; width: number; height: number; origin: string } | null;
  /** The proactive greeting beside the closed launcher. */
  teaser: { left: number; top: number } | null;
  /** The side the panel or teaser is on (it can differ from the placement asked for). */
  above: boolean;
};
type Box = { width: number; height: number };

const clamp = (value: number, min: number, max: number) => Math.min(Math.max(value, min), Math.max(min, max));

function viewport() {
  return { w: window.innerWidth, h: window.innerHeight };
}

function clampLauncher(pos: Point, d: Dims = DEFAULT_DIMS): Point {
  const { w, h } = viewport();
  return { x: clamp(pos.x, EDGE, w - d.lw - EDGE), y: clamp(pos.y, EDGE, h - d.lh - EDGE) };
}

function defaultPosition(): Point {
  const { w, h } = viewport();
  return { x: w - DEFAULT_DIMS.lw - 20, y: h - DEFAULT_DIMS.lh - 20 };
}

function loadPosition(): Point {
  try {
    const saved = JSON.parse(localStorage.getItem(POS_KEY) || "null");
    if (saved && Number.isFinite(saved.x) && Number.isFinite(saved.y)) return clampLauncher(saved);
  } catch {
    // fall back to the default corner
  }
  return defaultPosition();
}

/** Open the panel on whichever side of the launcher has more room. */
function placementFor(pos: Point, d: Dims): Placement {
  const { w, h } = viewport();
  return { above: pos.y + d.lh / 2 > h / 2, alignRight: pos.x + d.lw / 2 > w / 2 };
}

/**
 * The open card's fixed height: the saved height, capped at PANEL_SHARE of the window so a
 * premium-sized card always leaves room to move it. It depends only on the window, never on
 * where the card is, so the card keeps its size while it is dragged.
 */
function cardHeight(d: Dims): number {
  const { h } = viewport();
  return Math.max(Math.min(d.ph, Math.round(h * PANEL_SHARE)), Math.min(MIN_PANEL_H, d.ph));
}

function layoutFor(
  pos: Point,
  open: boolean,
  placement: Placement,
  phone: boolean,
  d: Dims,
  teaser: Box | null = null,
): Layout {
  const { w, h } = viewport();
  if (open && phone) {
    // The widget goes full screen on phones; give it the whole viewport.
    return {
      frame: { left: 0, top: 0, width: w, height: h },
      launcher: { left: pos.x, top: pos.y },
      panel: null,
      teaser: null,
      above: placement.above,
    };
  }
  if (!open && !teaser) {
    return {
      frame: { left: pos.x - PAD, top: pos.y - PAD, width: d.lw + PAD * 2, height: d.lh + PAD * 2 },
      launcher: { left: PAD, top: PAD },
      panel: null,
      teaser: null,
      above: placement.above,
    };
  }
  // The open panel, or the teaser bubble, sits on one side of the launcher.
  let above = placement.above;
  let boxH: number;
  if (open) {
    // A fixed-size card on whichever side of the launcher it fits (the placement asked for
    // first). Dragging moves the card itself; see moveDrag.
    boxH = cardHeight(d);
    const fits = (panelAbove: boolean) =>
      panelAbove ? pos.y - GAP - EDGE >= boxH : h - (pos.y + d.lh) - GAP - EDGE >= boxH;
    if (!fits(above) && fits(!above)) above = !above;
  } else {
    boxH = (teaser as Box).height;
  }
  const boxW = open ? d.pw : (teaser as Box).width;
  const frameW = Math.max(boxW, d.lw) + PAD * 2;
  const frameH = boxH + GAP + d.lh + PAD * 2;
  const left = clamp(
    placement.alignRight ? pos.x + d.lw + PAD - frameW : pos.x - PAD,
    EDGE - PAD,
    w - frameW + PAD - EDGE,
  );
  const top = clamp(above ? pos.y + d.lh + PAD - frameH : pos.y - PAD, EDGE - PAD, h - frameH + PAD - EDGE);
  return {
    frame: { left, top, width: frameW, height: frameH },
    launcher: {
      left: placement.alignRight ? frameW - PAD - d.lw : PAD,
      top: above ? frameH - PAD - d.lh : PAD,
    },
    panel: open
      ? {
          left: placement.alignRight ? frameW - PAD - d.pw : PAD,
          top: above ? PAD : PAD + d.lh + GAP,
          width: d.pw,
          height: boxH,
          origin: `${above ? "bottom" : "top"} ${placement.alignRight ? "right" : "left"}`,
        }
      : null,
    teaser: open
      ? null
      : {
          left: placement.alignRight ? frameW - PAD - boxW : PAD,
          top: above ? PAD : PAD + d.lh + GAP,
        },
    above,
  };
}

/** Where the launcher really sits on screen for a layout (the open frame may be clamped). */
function launcherOnScreen(layout: Layout): Point {
  return { x: layout.frame.left + layout.launcher.left, y: layout.frame.top + layout.launcher.top };
}

export function FloatingWidgetPreview({
  srcDoc,
  reloadKey,
  error,
  enabled,
  appearance,
  widgetTitle,
  greetingMessage,
  teaserPreviewNonce = 0,
}: {
  srcDoc: string;
  reloadKey: number;
  error: string | null;
  enabled: boolean;
  /** Unsaved look to show; omitted = the saved look the widget fetches itself. */
  appearance?: WidgetAppearance;
  widgetTitle?: string;
  greetingMessage?: string;
  /** Bump to show the proactive greeting in the preview now. */
  teaserPreviewNonce?: number;
}) {
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [open, setOpen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [ready, setReady] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [pos, setPos] = useState<Point>(() => (typeof window === "undefined" ? { x: 0, y: 0 } : loadPosition()));
  const [placement, setPlacement] = useState<Placement>({ above: true, alignRight: true });
  const [, setViewportTick] = useState(0);
  const [launcherBox, setLauncherBox] = useState({ width: DEFAULT_DIMS.lw, height: DEFAULT_DIMS.lh });
  const [teaserBox, setTeaserBox] = useState<Box | null>(null);
  const isPhone = typeof window !== "undefined" && window.matchMedia("(max-width: 560px)").matches;
  const dims: Dims = {
    lw: launcherBox.width,
    lh: launcherBox.height,
    pw: appearance?.shape.panel_width ?? DEFAULT_DIMS.pw,
    ph: appearance?.shape.panel_height ?? DEFAULT_DIMS.ph,
  };

  const layout =
    typeof window === "undefined" ? null : layoutFor(pos, expanded, placement, isPhone, dims, expanded ? null : teaserBox);
  const layoutRef = useRef(layout);
  layoutRef.current = layout;
  const stateRef = useRef({ pos, expanded, placement, isPhone, dims, teaserBox });
  stateRef.current = { pos, expanded, placement, isPhone, dims, teaserBox };

  // A new document starts closed.
  useEffect(() => {
    setOpen(false);
    setExpanded(false);
    setReady(false);
    setTeaserBox(null);
  }, [srcDoc, reloadKey]);

  const sendLayout = useCallback(() => {
    const current = layoutRef.current;
    if (!current) return;
    iframeRef.current?.contentWindow?.postMessage(
      { source: DASHBOARD_MESSAGE_SOURCE, action: "layout", launcher: current.launcher, panel: current.panel, teaser: current.teaser },
      "*",
    );
  }, []);

  // Keep the frame's drawing in step with the frame's size and place.
  useEffect(() => {
    if (ready) sendLayout();
  }, [
    ready,
    sendLayout,
    layout?.frame.width,
    layout?.frame.height,
    layout?.launcher.left,
    layout?.launcher.top,
    layout?.panel?.top,
    layout?.panel?.left,
    layout?.panel?.width,
    layout?.teaser?.left,
    layout?.teaser?.top,
  ]);

  // "Show teaser in preview" from the editor.
  useEffect(() => {
    if (!ready || teaserPreviewNonce <= 0) return;
    iframeRef.current?.contentWindow?.postMessage({ source: DASHBOARD_MESSAGE_SOURCE, action: "teaser-preview" }, "*");
  }, [ready, teaserPreviewNonce]);

  // Push unsaved appearance edits into the frame (debounced while sliders move).
  useEffect(() => {
    if (!ready || !appearance) return;
    const timer = window.setTimeout(() => {
      iframeRef.current?.contentWindow?.postMessage(
        { source: DASHBOARD_MESSAGE_SOURCE, action: "appearance", appearance, widgetTitle, greetingMessage },
        "*",
      );
    }, 150);
    return () => window.clearTimeout(timer);
  }, [ready, appearance, widgetTitle, greetingMessage]);

  // Dragging works from absolute screen coordinates, so the frame's reports and the page
  // overlay's own pointer events give the same position and are never double counted.
  const dragRef = useRef<{ screenX: number; screenY: number; from: Point; card: Point | null } | null>(null);
  const startDrag = useCallback((screenX: number, screenY: number) => {
    const current = layoutRef.current;
    if (!current) return;
    dragRef.current = {
      screenX,
      screenY,
      from: launcherOnScreen(current),
      card: current.panel
        ? { x: current.frame.left + current.panel.left, y: current.frame.top + current.panel.top }
        : null,
    };
    setDragging(true);
  }, []);
  const moveDrag = useCallback((screenX: number, screenY: number) => {
    const start = dragRef.current;
    if (!start) return;
    const { expanded: isOpen, placement: side, isPhone: phone, dims: d, teaserBox: t } = stateRef.current;
    const dx = screenX - start.screenX;
    const dy = screenY - start.screenY;
    if (isOpen && !phone && start.card) {
      // The open card follows the pointer at a fixed size, kept inside the window. The small
      // launcher sits below the card, or above it when the card is near the bottom edge.
      const { w, h } = viewport();
      const cardH = cardHeight(d);
      const card = {
        x: clamp(start.card.x + dx, EDGE, w - d.pw - EDGE),
        y: clamp(start.card.y + dy, EDGE, h - cardH - EDGE),
      };
      const fitsBelow = card.y + cardH + GAP + d.lh + EDGE <= h;
      const fitsAbove = card.y - GAP - d.lh >= EDGE;
      // Stay on the current side while it fits, so the launcher does not hop back and forth.
      const launcherBelow = side.above ? fitsBelow || !fitsAbove : !fitsAbove && fitsBelow;
      if (launcherBelow !== side.above) {
        const flipped = { ...side, above: launcherBelow };
        stateRef.current = { ...stateRef.current, placement: flipped };
        setPlacement(flipped);
      }
      setPos({
        x: side.alignRight ? card.x + d.pw - d.lw : card.x,
        y: launcherBelow ? card.y + cardH + GAP : card.y - GAP - d.lh,
      });
      return;
    }
    const wanted = { x: start.from.x + dx, y: start.from.y + dy };
    // Snap to what fits on screen, so a widget pushed against an edge moves back at once.
    const next = layoutFor(wanted, isOpen, side, phone, d, isOpen ? null : t);
    // An open panel that flipped sides stays on its new side until that side gets too short.
    setPos(launcherOnScreen(next));
  }, []);
  const endDrag = useCallback(() => {
    if (!dragRef.current) return;
    dragRef.current = null;
    setDragging(false);
    iframeRef.current?.contentWindow?.postMessage({ source: DASHBOARD_MESSAGE_SOURCE, action: "dragEnd" }, "*");
    setPos((p) => {
      const settled = clampLauncher(p, stateRef.current.dims);
      try {
        localStorage.setItem(POS_KEY, JSON.stringify(settled));
      } catch {
        // position is only a convenience
      }
      return settled;
    });
  }, []);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (!iframeRef.current || event.source !== iframeRef.current.contentWindow) return;
      const data = event.data as {
        source?: string;
        open?: boolean;
        ready?: boolean;
        dragStart?: { screenX: number; screenY: number };
        dragEnd?: boolean;
        drag?: { screenX: number; screenY: number };
        launcherSize?: { width: number; height: number };
        teaserSize?: { width: number; height: number } | null;
      } | null;
      if (!data || data.source !== PREVIEW_MESSAGE_SOURCE) return;
      if (data.ready) setReady(true);
      if (data.launcherSize) {
        const { width, height } = data.launcherSize;
        if (Number.isFinite(width) && Number.isFinite(height) && width > 0 && height > 0) {
          setLauncherBox({ width: Math.min(width, 320), height: Math.min(height, 120) });
        }
      }
      if (data.teaserSize !== undefined) {
        const t = data.teaserSize;
        if (t && Number.isFinite(t.width) && Number.isFinite(t.height) && t.width > 0 && t.height > 0) {
          if (!stateRef.current.teaserBox) setPlacement(placementFor(stateRef.current.pos, stateRef.current.dims));
          setTeaserBox({ width: Math.min(t.width, 320), height: Math.min(t.height, 240) });
        } else {
          setTeaserBox(null);
        }
      }
      if (typeof data.open === "boolean") {
        if (data.open) setPlacement(placementFor(stateRef.current.pos, stateRef.current.dims));
        setOpen(data.open);
      }
      if (data.dragStart) startDrag(data.dragStart.screenX, data.dragStart.screenY);
      if (data.drag) moveDrag(data.drag.screenX, data.drag.screenY);
      if (data.dragEnd) endDrag();
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [startDrag, moveDrag, endDrag]);

  // Grow at once when opening; shrink only after the panel's close animation, keeping
  // the launcher where it is on screen.
  useEffect(() => {
    if (open) {
      setExpanded(true);
      return;
    }
    const timer = window.setTimeout(() => {
      const current = layoutRef.current;
      if (current) setPos(clampLauncher(launcherOnScreen(current), stateRef.current.dims));
      setExpanded(false);
    }, PANEL_CLOSE_MS);
    return () => window.clearTimeout(timer);
  }, [open]);

  // Stay on screen when the window is resized.
  useEffect(() => {
    const onResize = () => {
      setPos((p) => clampLauncher(p, stateRef.current.dims));
      setViewportTick((t) => t + 1);
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  // A launcher that grows (a "Pill + label" launcher, a bigger size) moves back inside the screen.
  useEffect(() => {
    if (dragRef.current) return;
    setPos((p) => {
      const fitted = clampLauncher(p, stateRef.current.dims);
      return fitted.x === p.x && fitted.y === p.y ? p : fitted;
    });
  }, [launcherBox.width, launcherBox.height]);

  // While open, only the chat's own close buttons or Esc close it (as on a real website):
  // clicking or scrolling elsewhere on the dashboard keeps it open, so edits can be watched live.
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        iframeRef.current?.contentWindow?.postMessage({ source: DASHBOARD_MESSAGE_SOURCE, action: "close" }, "*");
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  if (typeof document === "undefined" || !layout) return null;

  const { frame } = layout;
  const launcherCenterX = frame.left + layout.launcher.left + dims.lw / 2;
  const launcherCenterY = frame.top + layout.launcher.top + dims.lh / 2;
  const labelOnLeft = launcherCenterX > window.innerWidth / 2;

  return createPortal(
    <>
      {enabled && (
        <iframe
          ref={iframeRef}
          key={reloadKey}
          srcDoc={srcDoc}
          title="DataSpeakAI Standalone Chatbot Widget Preview"
          // No allow-same-origin: combined with allow-scripts it would let the frame
          // escape its sandbox. The frame therefore has an opaque origin ("Origin: null"),
          // so it uses a dashboard-minted preview session instead of the public
          // origin-checked /api/widget/session handshake.
          sandbox="allow-scripts allow-forms allow-popups"
          className="fixed z-40 border-0 bg-transparent"
          style={{
            left: frame.left,
            top: frame.top,
            width: frame.width,
            height: frame.height,
            colorScheme: "normal",
            opacity: ready ? 1 : 0,
            transition: "opacity 200ms ease",
          }}
        />
      )}

      {dragging && (
        <div
          aria-hidden="true"
          className="fixed inset-0 z-50 cursor-grabbing select-none"
          onPointerMove={(e) => moveDrag(e.screenX, e.screenY)}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
          onPointerLeave={(e) => {
            if (!(e.buttons & 1)) endDrag();
          }}
        />
      )}

      {enabled && ready && !open && !dragging && !teaserBox && (
        <div
          aria-hidden="true"
          className="pointer-events-none fixed z-40 flex items-center gap-2 whitespace-nowrap rounded-full border border-border bg-card/95 px-3 py-1.5 text-[11.5px] font-medium text-foreground shadow-[var(--shadow-md)] backdrop-blur animate-in fade-in"
          style={{
            top: launcherCenterY - 14,
            ...(labelOnLeft
              ? { right: window.innerWidth - (launcherCenterX - dims.lw / 2) + 10 }
              : { left: launcherCenterX + dims.lw / 2 + 10 }),
          }}
        >
          <span className="live-dot size-1.5 rounded-full bg-success" />
          Your widget · drag to move
        </div>
      )}

      {error && (
        <div
          role="status"
          className="fixed bottom-6 right-6 z-40 max-w-xs rounded-[12px] border border-border bg-card px-3 py-2 text-xs text-muted-foreground shadow-[var(--shadow-md)]"
        >
          Preview unavailable: {error}
        </div>
      )}
    </>,
    document.body,
  );
}
