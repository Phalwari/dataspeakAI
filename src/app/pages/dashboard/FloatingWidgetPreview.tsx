import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * The real /widget.js, floating in the page's bottom-right corner like it will on a
 * customer's site. It runs in a sandboxed srcdoc iframe (no allow-same-origin, see
 * AGENTS.md §4.6) that is only as large as the launcher while closed and grows to fit
 * the chat panel while open. The srcdoc bridge script reports open/closed with
 * postMessage; the dashboard asks it to close on an outside click, a page scroll or Esc.
 */
export const PREVIEW_MESSAGE_SOURCE = "dataspeak-preview";
export const DASHBOARD_MESSAGE_SOURCE = "dataspeak-dashboard";

/** Bridge for the srcdoc: report open state to the dashboard and close on request. */
export const PREVIEW_BRIDGE_SCRIPT = `
(function () {
  function widgetRoot() {
    var host = Array.prototype.find.call(document.body.children, function (el) { return el.shadowRoot; });
    return host && host.shadowRoot;
  }
  var wasOpen = false;
  function report() {
    var root = widgetRoot();
    var panel = root && root.querySelector(".dataspeak-panel");
    var open = !!(panel && panel.classList.contains("open"));
    if (open !== wasOpen) {
      wasOpen = open;
      parent.postMessage({ source: "${PREVIEW_MESSAGE_SOURCE}", open: open }, "*");
    }
  }
  function close() {
    var root = widgetRoot();
    var launcher = root && root.querySelector(".dataspeak-launcher");
    if (wasOpen && launcher) launcher.click();
  }
  var tries = 0;
  var timer = setInterval(function () {
    tries += 1;
    var root = widgetRoot();
    if (root && root.querySelector(".dataspeak-panel")) {
      clearInterval(timer);
      new MutationObserver(report).observe(root, { subtree: true, attributes: true, attributeFilter: ["class"] });
      parent.postMessage({ source: "${PREVIEW_MESSAGE_SOURCE}", ready: true }, "*");
      report();
    }
    if (tries > 150) clearInterval(timer);
  }, 100);
  window.addEventListener("message", function (e) {
    if (e.source === parent && e.data && e.data.source === "${DASHBOARD_MESSAGE_SOURCE}" && e.data.action === "close") close();
  });
  // A click on the transparent part of the frame counts as a click on the page.
  document.addEventListener("pointerdown", function (e) {
    if (!(e.target && e.target.shadowRoot)) close();
  });
})();
`;

const CLOSED_SIZE = 150;
const PANEL_CLOSE_MS = 280;

export function FloatingWidgetPreview({
  srcDoc,
  reloadKey,
  error,
  enabled,
}: {
  srcDoc: string;
  reloadKey: number;
  error: string | null;
  enabled: boolean;
}) {
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [open, setOpen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [ready, setReady] = useState(false);

  // A new document starts closed.
  useEffect(() => {
    setOpen(false);
    setExpanded(false);
    setReady(false);
  }, [srcDoc, reloadKey]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (!iframeRef.current || event.source !== iframeRef.current.contentWindow) return;
      const data = event.data as { source?: string; open?: boolean; ready?: boolean } | null;
      if (!data || data.source !== PREVIEW_MESSAGE_SOURCE) return;
      if (data.ready) setReady(true);
      if (typeof data.open === "boolean") setOpen(data.open);
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  // Grow at once when opening; shrink only after the panel's close animation.
  useEffect(() => {
    if (open) {
      setExpanded(true);
      return;
    }
    const timer = window.setTimeout(() => setExpanded(false), PANEL_CLOSE_MS);
    return () => window.clearTimeout(timer);
  }, [open]);

  // While open: any click elsewhere on the page, a scroll, or Esc closes the chat.
  useEffect(() => {
    if (!open) return;
    const requestClose = () =>
      iframeRef.current?.contentWindow?.postMessage({ source: DASHBOARD_MESSAGE_SOURCE, action: "close" }, "*");
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") requestClose();
    };
    document.addEventListener("pointerdown", requestClose, true);
    document.addEventListener("scroll", requestClose, true);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", requestClose, true);
      document.removeEventListener("scroll", requestClose, true);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (typeof document === "undefined") return null;
  // On phones the widget opens full screen, so the frame takes the whole viewport.
  const isPhone = window.matchMedia("(max-width: 560px)").matches;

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
          className="fixed bottom-0 right-0 z-40 border-0 bg-transparent"
          style={
            expanded
              ? isPhone
                ? { width: "100vw", height: "100dvh", colorScheme: "normal" }
                : { width: "min(520px, 100vw)", height: "min(720px, 100dvh)", colorScheme: "normal" }
              : { width: CLOSED_SIZE, height: CLOSED_SIZE, colorScheme: "normal" }
          }
        />
      )}

      {enabled && ready && !open && (
        <div
          aria-hidden="true"
          className="pointer-events-none fixed bottom-[37px] right-[96px] z-40 flex items-center gap-2 rounded-full border border-border bg-card/95 px-3 py-1.5 text-[11.5px] font-medium text-foreground shadow-[var(--shadow-md)] backdrop-blur animate-in fade-in slide-in-from-right-2"
        >
          <span className="live-dot size-1.5 rounded-full bg-success" />
          Your widget · live preview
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
