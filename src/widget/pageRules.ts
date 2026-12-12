/**
 * Show/hide the widget by page path. Cosmetic only: a visitor can always reach the
 * chat API with the publishable key, so this is never an access control.
 */
import type { WidgetBehavior } from './appearance';

/** A glob over the URL path: `*` matches any run of characters (including `/`). */
export function matchesPath(pattern: string, path: string): boolean {
  if (!pattern) return false;
  const normalized = path || '/';
  const regex = new RegExp(
    '^' + pattern.split('*').map((part) => part.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('.*') + '$',
  );
  if (regex.test(normalized)) return true;
  // "/pricing" also matches "/pricing/" so a trailing slash never hides the widget by surprise.
  return normalized.length > 1 && normalized.endsWith('/') && regex.test(normalized.slice(0, -1));
}

export function isAllowedOnPage(rules: WidgetBehavior['page_rules'] | undefined, path: string): boolean {
  if (!rules || rules.mode === 'all' || rules.paths.length === 0) {
    // "Only on" with no pages listed would hide the widget everywhere; treat it as "all".
    return true;
  }
  const hit = rules.paths.some((p) => matchesPath(p, path));
  return rules.mode === 'only' ? hit : !hit;
}
