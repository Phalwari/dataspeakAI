import { expect, test } from '@playwright/test';
import { attachErrorCollectors, loginAsDemoUser } from './helpers';

test('authenticates demo user and navigates core dashboard routes without errors', async ({ page }) => {
  const { assertNoCriticalErrors } = attachErrorCollectors(page);

  await loginAsDemoUser(page);
  await expect(page.locator('main, [role="main"]').first()).toBeVisible();

  const routes = ['/dashboard', '/dashboard/chat', '/dashboard/databases', '/dashboard/chatbot'];
  for (const route of routes) {
    await page.goto(route, { waitUntil: 'domcontentloaded' });
    await page.waitForLoadState('networkidle').catch(() => {});
    const bodyText = await page.locator('body').innerText();
    expect(bodyText.trim().length, `Expected non-empty content on ${route}`).toBeGreaterThan(0);
  }

  assertNoCriticalErrors();
});
