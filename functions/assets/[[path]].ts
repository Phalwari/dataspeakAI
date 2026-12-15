/**
 * Cloudflare Pages Function for `/assets/*`.
 *
 * Cloudflare Pages `_redirects` does not support `404` status codes, so missing
 * hashed JS/CSS chunks under `/assets/*` would otherwise fall through to the
 * SPA `index.html` fallback (`200 text/html`), causing browser MIME errors.
 * This function intercepts `/assets/*` and returns a true `404` when the
 * static asset is missing or resolves to HTML.
 */
export async function onRequest(context: {
  request: Request;
  env: { ASSETS: { fetch(input: Request | string): Promise<Response> } };
}): Promise<Response> {
  const response = await context.env.ASSETS.fetch(context.request);
  const contentType = response.headers.get("content-type") || "";
  if (response.status === 404 || contentType.toLowerCase().includes("text/html")) {
    return new Response("Not Found", {
      status: 404,
      headers: {
        "Content-Type": "text/plain; charset=utf-8",
        "Cache-Control": "no-store",
      },
    });
  }
  return response;
}
