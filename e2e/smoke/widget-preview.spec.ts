import { expect, test } from '@playwright/test';
import { attachErrorCollectors, loginAsDemoUser } from './helpers';

test('renders sandboxed floating widget preview iframe cleanly', async ({ page }) => {
  const { assertNoCriticalErrors } = attachErrorCollectors(page);

  await loginAsDemoUser(page);
  await page.goto('/dashboard/chatbot', { waitUntil: 'domcontentloaded' });

  const previewFrame = page.locator('iframe[title="DataSpeakAI Standalone Chatbot Widget Preview"]');
  await expect(previewFrame).toBeAttached({ timeout: 20_000 });
  await expect(previewFrame).toBeVisible({ timeout: 20_000 });

  const srcdoc = await previewFrame.getAttribute('srcdoc');
  expect(srcdoc && srcdoc.length > 0, 'Expected widget preview iframe to have non-empty srcdoc').toBe(true);

  const sandbox = (await previewFrame.getAttribute('sandbox')) || '';
  expect(sandbox).toContain('allow-scripts');
  expect(sandbox).not.toContain('allow-same-origin');

  assertNoCriticalErrors();
});
