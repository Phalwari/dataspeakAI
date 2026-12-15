import { useEffect } from "react";
import { Link, isRouteErrorResponse, useLocation, useRouteError } from "react-router";
import { Loader2, RefreshCw } from "lucide-react";
import { clearChunkReloadGuard, isChunkLoadError } from "../utils/lazyWithRetry";

/** Where "go back" should lead: the console the user is inside, else home. */
function homeFor(pathname: string): { href: string; label: string } {
  if (pathname.startsWith("/platform")) return { href: "/platform", label: "Back to platform console" };
  if (pathname.startsWith("/dashboard")) return { href: "/dashboard", label: "Back to dashboard" };
  return { href: "/", label: "Back to home" };
}

function StatusPanel({
  code,
  title,
  message,
  showReloadAction = false,
  onReload,
}: {
  code: string;
  title: string;
  message: string;
  showReloadAction?: boolean;
  onReload?: () => void;
}) {
  const { pathname } = useLocation();
  const home = homeFor(pathname);
  useEffect(() => {
    document.title = `${title} | DataSpeakAI`;
  }, [title]);
  return (
    <div className="flex min-h-[60vh] w-full items-center justify-center p-6" data-testid="route-status-panel">
      <div className="max-w-md text-center">
        <p className="text-sm font-semibold tracking-widest text-primary">{code}</p>
        <h1 className="mt-2 text-2xl font-bold text-foreground">{title}</h1>
        <p className="mt-3 text-sm text-muted-foreground">{message}</p>
        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          {showReloadAction && (
            <button
              type="button"
              onClick={onReload}
              className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90 cursor-pointer"
            >
              <RefreshCw className="h-4 w-4" />
              Reload latest version
            </button>
          )}
          <Link
            to={home.href}
            className={
              showReloadAction
                ? "inline-flex items-center rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium text-foreground hover:bg-muted"
                : "inline-flex items-center rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
            }
          >
            {home.label}
          </Link>
        </div>
      </div>
    </div>
  );
}

/** Catch-all ("*") route: an unknown URL renders this instead of a blank page. */
export function NotFoundPage() {
  return (
    <StatusPanel
      code="404"
      title="Page not found"
      message="The page you are looking for does not exist or has moved."
    />
  );
}

/** Route ErrorBoundary: thrown loader/render errors show a recoverable message, never a stack trace. */
export function RouteErrorBoundary() {
  const error = useRouteError();
  if (isRouteErrorResponse(error) && error.status === 404) {
    return <NotFoundPage />;
  }

  const handleReload = () => {
    clearChunkReloadGuard();
    window.location.reload();
  };

  if (isChunkLoadError(error)) {
    return (
      <StatusPanel
        code="Update available"
        title="New version available"
        message="This page could not be loaded—usually because a newer version of the app was deployed or your connection blipped. Reload to fetch the latest bundle."
        showReloadAction
        onReload={handleReload}
      />
    );
  }

  return (
    <StatusPanel
      code="Error"
      title="Something went wrong"
      message="This page failed to load. Try reloading; if it keeps happening, the app may have been updated in the background."
      showReloadAction
      onReload={handleReload}
    />
  );
}

/** HydrateFallback for lazy parent routes: a spinner instead of an empty screen. */
export function RouteHydrateFallback() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background text-foreground" role="status" aria-live="polite">
      <div className="flex items-center gap-3 text-sm text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin text-primary" />
        <span>Loading…</span>
      </div>
    </div>
  );
}
