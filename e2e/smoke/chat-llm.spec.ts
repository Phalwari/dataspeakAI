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

  const promptText = 'What data sources or tables are available?';
  await promptInput.fill(promptText);
  await promptInput.press('Enter');

  // Wait for the chat response API call or rendered assistant message.
  const chatResponse = await page
    .waitForResponse((res) => res.url().includes('/api/chat') && res.request().method() === 'POST', {
      timeout: 45_000,
    })
    .catch(() => null);

  if (chatResponse) {
    expect(chatResponse.status(), `Expected non-5xx chat API response, got ${chatResponse.status()}`).toBeLessThan(500);
  }

  // Ensure the page renders meaningful text beyond the prompt itself.
  await expect
    .poll(
      async () => {
        const text = await page.locator('main, [role="main"]').first().innerText();
        return text.length;
      },
      { timeout: 45_000, message: 'Timed out waiting for assistant response in chat UI' },
    )
    .toBeGreaterThan(promptText.length + 20);

  expect(pageErrors, `Uncaught page errors: ${pageErrors.join('\n')}`).toEqual([]);
  expect(serverErrors, `Server 5xx errors: ${serverErrors.join('\n')}`).toEqual([]);
});
