import { describe, expect, it } from 'vitest';
import { isAllowedOnPage, matchesPath } from '../pageRules';

describe('matchesPath', () => {
  it('matches exact paths, with or without a trailing slash', () => {
    expect(matchesPath('/pricing', '/pricing')).toBe(true);
    expect(matchesPath('/pricing', '/pricing/')).toBe(true);
    expect(matchesPath('/pricing', '/pricing/plans')).toBe(false);
    expect(matchesPath('/', '/')).toBe(true);
    expect(matchesPath('/', '/about')).toBe(false);
  });

  it('treats * as any run of characters', () => {
    expect(matchesPath('/checkout*', '/checkout')).toBe(true);
    expect(matchesPath('/checkout*', '/checkout/step-2')).toBe(true);
    expect(matchesPath('/blog/*', '/blog/hello-world')).toBe(true);
    expect(matchesPath('/blog/*', '/blogs')).toBe(false);
    expect(matchesPath('/*/edit', '/posts/edit')).toBe(true);
  });

  it('treats regex characters in patterns literally', () => {
    expect(matchesPath('/a.b', '/a.b')).toBe(true);
    expect(matchesPath('/a.b', '/axb')).toBe(false);
  });
});

describe('isAllowedOnPage', () => {
  it('shows everywhere for "all" or an empty list', () => {
    expect(isAllowedOnPage({ mode: 'all', paths: ['/x'] }, '/x')).toBe(true);
    expect(isAllowedOnPage({ mode: 'only', paths: [] }, '/anything')).toBe(true);
    expect(isAllowedOnPage(undefined, '/anything')).toBe(true);
  });

  it('"only" shows on listed pages', () => {
    const rules = { mode: 'only' as const, paths: ['/support*', '/'] };
    expect(isAllowedOnPage(rules, '/support/faq')).toBe(true);
    expect(isAllowedOnPage(rules, '/')).toBe(true);
    expect(isAllowedOnPage(rules, '/pricing')).toBe(false);
  });

  it('"except" hides on listed pages', () => {
    const rules = { mode: 'except' as const, paths: ['/checkout*'] };
    expect(isAllowedOnPage(rules, '/checkout/pay')).toBe(false);
    expect(isAllowedOnPage(rules, '/')).toBe(true);
  });
});
