import { useEffect } from "react";
import { Link, isRouteErrorResponse, useLocation, useRouteError } from "react-router";
import { Loader2 } from "lucide-react";

/** Where "go back" should lead: the console the user is inside, else home. */
function homeFor(pathname: string): { href: string; label: string } {
  if (pathname.startsWith("/platform")) return { href: "/platform", label: "Back to platform console" };
  if (pathname.startsWith("/dashboard")) return { href: "/dashboard", label: "Back to dashboard" };
  return { href: "/", label: "Back to home" };
}

function StatusPanel({ code, title, message }: { code: string; title: string; message: string }) {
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
        <div className="mt-6 flex items-center justify-center gap-3">
          <Link
            to={home.href}
            className="inline-flex items-center rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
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
  return (
    <StatusPanel
      code="Error"
      title="Something went wrong"
      message="This page failed to load. Try reloading; if it keeps happening, the app may have been updated in the background."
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
