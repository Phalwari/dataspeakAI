import { describe, expect, it } from 'vitest';
import { COMMENT_MARKER, formatVerificationComment } from './formatComment.mjs';
import { buildAzureChatUrl, resolveLlmProvider } from './llmClient.mjs';
import {
  deriveFallbackRoutesFromDiff,
  isExpectedErrorStep,
  parseVerificationChecklist,
} from './parseChecklist.mjs';

describe('parseVerificationChecklist', () => {
  it('extracts checkbox, bullet, and numbered items under ## Verification', () => {
    const body = `
## Summary
Updated chatbot widget.

## Verification
<!-- comment should be ignored -->
- [ ] Log in as demo user and open /dashboard/chatbot
- [x] Verify widget preview iframe renders
1. Send a message in /dashboard/chat and verify reply
`;
    const steps = parseVerificationChecklist(body);
    expect(steps).toHaveLength(3);
    expect(steps[0]).toEqual({
      id: 1,
      text: 'Log in as demo user and open /dashboard/chatbot',
      expectErrorPath: false,
    });
    expect(steps[1].text).toBe('Verify widget preview iframe renders');
    expect(steps[2].text).toBe('Send a message in /dashboard/chat and verify reply');
  });

  it('supports ## Manual Verification and ## Test Plan and stops at next heading', () => {
    const body = `
### Manual Verification
* Open /dashboard/databases
* Verify 401 unauthorized error message for invalid login

## Notes
- This should not be parsed
`;
    const steps = parseVerificationChecklist(body);
    expect(steps).toHaveLength(2);
    expect(steps[1].expectErrorPath).toBe(true);
  });

  it('returns empty array when no verification section exists', () => {
    expect(parseVerificationChecklist('## Summary\nJust a refactor')).toEqual([]);
  });
});

describe('isExpectedErrorStep', () => {
  it('flags error-path steps and leaves happy-path steps false', () => {
    expect(isExpectedErrorStep('Verify 403 forbidden banner appears')).toBe(true);
    expect(isExpectedErrorStep('Submit invalid password and check error message')).toBe(true);
    expect(isExpectedErrorStep('Open /dashboard/chat and send a message')).toBe(false);
  });
});

describe('deriveFallbackRoutesFromDiff', () => {
  it('maps changed frontend/backend files to routes and defaults to /dashboard', () => {
    const routes = deriveFallbackRoutesFromDiff([
      'src/app/pages/dashboard/ChatbotWidgetPage.tsx',
      'backend/routers/chat.py',
      'src/app/pages/dashboard/FloatingWidgetPreview.tsx',
    ]);
    expect(routes).toEqual(['/dashboard/chatbot', '/dashboard/chat']);
    expect(deriveFallbackRoutesFromDiff(['README.md'])).toEqual(['/dashboard']);
  });
});

describe('formatVerificationComment', () => {
  it('includes sticky marker and formats PASS with steps', () => {
    const md = formatVerificationComment({
      layer1NonLlm: { status: 'pass', details: '2 passed' },
      layer1Llm: { status: 'pass', details: '1 passed' },
      layer2: {
        overall_status: 'pass',
        steps: [{ id: 1, text: 'Open chat', status: 'pass', summary: 'Rendered reply' }],
      },
      runUrl: 'https://github.com/org/repo/actions/runs/123',
    });
    expect(md).toContain(COMMENT_MARKER);
    expect(md).toContain('🟢 **PASS**');
    expect(md).toContain('| 1 | Open chat | ✅ Pass | Rendered reply |');
    expect(md).toContain('https://github.com/org/repo/actions/runs/123');
  });

  it('formats FAIL with console and network diagnostics', () => {
    const md = formatVerificationComment({
      layer1NonLlm: { status: 'pass', details: '2 passed' },
      layer1Llm: { status: 'fail', details: 'chat-llm failed' },
      layer2: {
        overall_status: 'fail',
        steps: [
          {
            id: 1,
            text: 'Send chat prompt',
            status: 'fail',
            summary: '500 from /api/chat',
            console_errors: ['TypeError: x'],
            network_errors: ['500 /api/chat'],
          },
        ],
      },
    });
    expect(md).toContain('🔴 **FAIL**');
    expect(md).toContain('Console & Network Diagnostics (1 console, 1 network)');
  });

  it('formats PASS WITH WARNINGS for fork PRs', () => {
    const md = formatVerificationComment({
      layer1NonLlm: { status: 'pass', details: '2 passed' },
      layer1Llm: { status: 'skipped', details: 'Fork PR' },
      layer2: { overall_status: 'skipped', reason: 'Fork PR', steps: [] },
      isFork: true,
    });
    expect(md).toContain('🟡 **PASS WITH WARNINGS**');
    expect(md).toContain('Fork PR detected');
  });
});

describe('llmClient', () => {
  it('builds Azure OpenAI and Azure AI Foundry URLs correctly', () => {
    expect(buildAzureChatUrl('https://myres.openai.azure.com/', 'gpt-4.1-mini', '2024-10-21')).toEqual({
      url: 'https://myres.openai.azure.com/openai/deployments/gpt-4.1-mini/chat/completions?api-version=2024-10-21',
      sendModelInBody: false,
    });
    expect(buildAzureChatUrl('https://dataspeak-ai-prod.services.ai.azure.com', 'gpt-4.1-mini-2', '2024-10-21')).toEqual({
      url: 'https://dataspeak-ai-prod.services.ai.azure.com/openai/deployments/gpt-4.1-mini-2/chat/completions?api-version=2024-10-21',
      sendModelInBody: false,
    });
    expect(
      buildAzureChatUrl('https://dataspeak-ai-prod.services.ai.azure.com/api/projects/dataspeak-proj', 'gpt-4.1-mini-2', '2024-10-21'),
    ).toEqual({
      url: 'https://dataspeak-ai-prod.services.ai.azure.com/openai/deployments/gpt-4.1-mini-2/chat/completions?api-version=2024-10-21',
      sendModelInBody: false,
    });
    expect(buildAzureChatUrl('https://myproj.services.ai.azure.com/models', 'gpt-4.1-mini', '2024-10-21')).toEqual({
      url: 'https://myproj.services.ai.azure.com/models/chat/completions?api-version=2024-10-21',
      sendModelInBody: true,
    });
  });

  it('prefers Azure when configured, falls back to Gemini, or returns null', () => {
    expect(
      resolveLlmProvider({
        AZURE_OPENAI_ENDPOINT: 'https://myres.openai.azure.com',
        AZURE_OPENAI_API_KEY: 'az-key',
        AZURE_OPENAI_DEPLOYMENT: 'gpt-4.1-mini',
        GEMINI_API_KEY: 'gem-key',
      }),
    ).toMatchObject({ provider: 'azure', deployment: 'gpt-4.1-mini' });

    expect(resolveLlmProvider({ GEMINI_API_KEY: 'gem-key' })).toMatchObject({
      provider: 'gemini',
      model: 'gemini-2.5-flash',
    });

    expect(resolveLlmProvider({})).toBeNull();
  });
});
