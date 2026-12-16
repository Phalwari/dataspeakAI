import { expect, test } from '@playwright/test';
import { attachErrorCollectors, loginAsDemoUser } from './helpers';

test('sends a live chat prompt and receives a non-empty AI response', async ({ page }) => {
  const hasAzure = Boolean(
    process.env.AZURE_OPENAI_ENDPOINT &&
      process.env.AZURE_OPENAI_API_KEY &&
      process.env.AZURE_OPENAI_DEPLOYMENT,
  );
  const hasLlm = Boolean(hasAzure || process.env.GEMINI_API_KEY);
  test.skip(!hasLlm, 'Requires Azure OpenAI or GEMINI_API_KEY for live LLM chat smoke test');

  const { pageErrors, serverErrors } = attachErrorCollectors(page);

  await loginAsDemoUser(page);
  await page.goto('/dashboard/chat', { waitUntil: 'domcontentloaded' });

  const promptInput = page.getByPlaceholder('Ask about your documents or databases...');
  await expect(promptInput).toBeVisible({ timeout: 15_000 });

  const mainRegion = page.locator('main, [role="main"]').first();
  const beforeLen = (await mainRegion.innerText()).length;

  const promptText = 'What data sources or tables are available?';
  const responsePromise = page.waitForResponse(
    (res) => res.url().includes('/api/chat') && res.request().method() === 'POST',
    { timeout: 45_000 },
  );
  await promptInput.fill(promptText);
  await promptInput.press('Enter');

  const chatResponse = await responsePromise;
  expect(chatResponse.status(), `Expected 2xx chat API response, got ${chatResponse.status()}`).toBeGreaterThanOrEqual(200);
  expect(chatResponse.status(), `Expected 2xx chat API response, got ${chatResponse.status()}`).toBeLessThan(300);

  // Ensure a real assistant reply renders beyond the initial UI shell and user prompt.
  await expect
    .poll(
      async () => (await mainRegion.innerText()).length,
      { timeout: 45_000, message: 'Timed out waiting for assistant response in chat UI' },
    )
    .toBeGreaterThan(beforeLen + promptText.length + 25);

  expect(pageErrors, `Uncaught page errors: ${pageErrors.join('\n')}`).toEqual([]);
  expect(serverErrors, `Server 5xx errors: ${serverErrors.join('\n')}`).toEqual([]);
});
