import { expect, type Page } from '@playwright/test';

export const DEMO_EMAIL = process.env.VERIFY_DEMO_EMAIL || 'admin@cloudpulse.io';
export const DEMO_PASSWORD = process.env.VERIFY_DEMO_PASSWORD || 'EnterprisePass123!';

export function attachErrorCollectors(page: Page) {
  const pageErrors: string[] = [];
  const consoleErrors: string[] = [];
  const serverErrors: string[] = [];

  page.on('pageerror', (err) => {
    pageErrors.push(err.message || String(err));
  });

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      if (!text.includes('Failed to load resource: the server responded with a status of 4')) {
        consoleErrors.push(text);
      }
    }
  });

  page.on('response', (res) => {
    if (res.status() >= 500) {
      serverErrors.push(`${res.status()} ${res.url()}`);
    }
  });

  function assertNoCriticalErrors() {
    expect(pageErrors, `Uncaught page errors: ${pageErrors.join('\n')}`).toEqual([]);
    expect(consoleErrors, `Console errors: ${consoleErrors.join('\n')}`).toEqual([]);
    expect(serverErrors, `Server 5xx errors: ${serverErrors.join('\n')}`).toEqual([]);
  }

  return { pageErrors, consoleErrors, serverErrors, assertNoCriticalErrors };
}

export async function loginAsDemoUser(
  page: Page,
  email: string = DEMO_EMAIL,
  password: string = DEMO_PASSWORD,
) {
  await page.goto('/login', { waitUntil: 'domcontentloaded' });
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(password);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL(/\/(dashboard|platform)/, { timeout: 25_000 });
}
