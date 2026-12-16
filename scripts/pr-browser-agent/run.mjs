import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { chromium } from '@playwright/test';
import { buildAzureChatUrl, buildAzureFallbackModelsUrl, resolveLlmProvider } from './llmClient.mjs';
import { deriveFallbackRoutesFromDiff, parseVerificationChecklist } from './parseChecklist.mjs';

const BASE_URL = (process.env.VERIFY_BASE_URL || 'http://127.0.0.1:4173').replace(/\/$/, '');
const MAX_TOOL_CALLS = Number(process.env.MAX_TOOL_CALLS || 35);
const AGENT_TIMEOUT_MS = Number(process.env.AGENT_TIMEOUT_MS || 300_000);
const OUTPUT_DIR = path.resolve(process.env.OUTPUT_DIR || 'pr-verify-artifacts');
const SCREENSHOT_DIR = path.join(OUTPUT_DIR, 'screenshots');
const DEMO_EMAIL = process.env.VERIFY_DEMO_EMAIL || 'admin@cloudpulse.io';
const DEMO_PASSWORD = process.env.VERIFY_DEMO_PASSWORD || 'EnterprisePass123!';

function readPrBody() {
  if (process.env.PR_BODY) return process.env.PR_BODY;
  if (process.env.PR_BODY_FILE && fs.existsSync(process.env.PR_BODY_FILE)) {
    return fs.readFileSync(process.env.PR_BODY_FILE, 'utf8');
  }
  return '';
}

function getChangedFiles() {
  if (process.env.CHANGED_FILES) {
    return process.env.CHANGED_FILES.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  }
  try {
    const out = execFileSync('git', ['diff', '--name-only', 'origin/main...HEAD'], {
      encoding: 'utf8',
    });
    return out.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  } catch {
    return [];
  }
}

function writeReport(report) {
  fs.mkdirSync(OUTPUT_DIR, { recursive: true });
  fs.writeFileSync(path.join(OUTPUT_DIR, 'agent-report.json'), JSON.stringify(report, null, 2), 'utf8');
}

function attachCollectors(page) {
  const consoleErrors = [];
  const pageErrors = [];
  const network4xx = [];
  const network5xx = [];

  page.on('pageerror', (err) => {
    pageErrors.push(err?.message || String(err));
  });
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      consoleErrors.push(msg.text());
    }
  });
  page.on('response', (res) => {
    const status = res.status();
    if (status >= 500) {
      network5xx.push(`${status} ${res.url()}`);
    } else if (status >= 400) {
      network4xx.push(`${status} ${res.url()}`);
    }
  });

  return { consoleErrors, pageErrors, network4xx, network5xx };
}

async function runFallbackMode(page, collectors) {
  const routes = deriveFallbackRoutesFromDiff(getChangedFiles());
  const steps = [];

  await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded' });
  await page.locator('#email').fill(DEMO_EMAIL);
  await page.locator('#password').fill(DEMO_PASSWORD);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL(/\/(dashboard|platform)/, { timeout: 25_000 }).catch(() => {});

  let hasFailure = false;

  for (let i = 0; i < routes.length; i++) {
    const route = routes[i];
    const prevPageErrCount = collectors.pageErrors.length;
    const prev5xxCount = collectors.network5xx.length;
    const prevConsoleCount = collectors.consoleErrors.length;

    await page.goto(`${BASE_URL}${route}`, { waitUntil: 'domcontentloaded' });
    await page.waitForLoadState('networkidle').catch(() => {});
    const bodyText = await page.locator('body').innerText().catch(() => '');

    const safeName = route.replace(/[^a-z0-9]+/gi, '_').replace(/^_|_$/g, '') || 'root';
    const shotPath = path.join(SCREENSHOT_DIR, `fallback_${i + 1}_${safeName}.png`);
    await page.screenshot({ path: shotPath, fullPage: false }).catch(() => {});

    const stepPageErrors = collectors.pageErrors.slice(prevPageErrCount);
    const step5xx = collectors.network5xx.slice(prev5xxCount);
    const stepConsoleErrors = collectors.consoleErrors.slice(prevConsoleCount);
    const failed = stepPageErrors.length > 0 || step5xx.length > 0 || bodyText.trim().length === 0;
    if (failed) hasFailure = true;

    steps.push({
      id: i + 1,
      text: `Fallback route smoke check: ${route}`,
      status: failed ? 'fail' : 'pass',
      summary: failed
        ? `Detected ${stepPageErrors.length} page errors, ${step5xx.length} 5xx responses`
        : `Rendered ${route} (${bodyText.trim().length} chars)`,
      evidence: shotPath,
      screenshot_path: shotPath,
      console_errors: [...stepPageErrors, ...stepConsoleErrors],
      network_errors: step5xx,
    });
  }

  return {
    overall_status: hasFailure ? 'fail' : 'warn',
    fallback_used: true,
    reason: 'No ## Verification section found in PR description; ran fallback diff-route smoke check.',
    steps,
    console_errors: [...collectors.pageErrors, ...collectors.consoleErrors],
    network_errors: collectors.network5xx,
  };
}

const TOOL_DECLARATIONS = [
  {
    functionDeclarations: [
      {
        name: 'navigate',
        description: 'Navigate the browser to a full URL or path relative to the app base URL.',
        parameters: {
          type: 'OBJECT',
          properties: {
            url: { type: 'STRING', description: 'Path (e.g. /dashboard/chat) or full URL' },
          },
          required: ['url'],
        },
      },
      {
        name: 'snapshot',
        description: 'Inspect current page URL, title, visible headings, alerts, and interactive elements.',
        parameters: { type: 'OBJECT', properties: {} },
      },
      {
        name: 'click',
        description: 'Click an element matching a CSS or Playwright text/role selector.',
        parameters: {
          type: 'OBJECT',
          properties: {
            selector: { type: 'STRING', description: 'Selector to click' },
          },
          required: ['selector'],
        },
      },
      {
        name: 'fill',
        description: 'Fill a text input or textarea matching a selector.',
        parameters: {
          type: 'OBJECT',
          properties: {
            selector: { type: 'STRING', description: 'Input selector' },
            value: { type: 'STRING', description: 'Text to enter' },
          },
          required: ['selector', 'value'],
        },
      },
      {
        name: 'select',
        description: 'Select an option value on a <select> element.',
        parameters: {
          type: 'OBJECT',
          properties: {
            selector: { type: 'STRING', description: '<select> selector' },
            value: { type: 'STRING', description: 'Option value' },
          },
          required: ['selector', 'value'],
        },
      },
      {
        name: 'wait',
        description: 'Wait for a duration in milliseconds (max 10000ms).',
        parameters: {
          type: 'OBJECT',
          properties: {
            ms: { type: 'NUMBER', description: 'Milliseconds to wait' },
          },
          required: ['ms'],
        },
      },
      {
        name: 'screenshot',
        description: 'Capture a screenshot of the current viewport.',
        parameters: {
          type: 'OBJECT',
          properties: {
            name: { type: 'STRING', description: 'Short filename slug' },
          },
          required: ['name'],
        },
      },
      {
        name: 'finish_verification',
        description: 'Submit the final per-step verification results once all steps have been checked.',
        parameters: {
          type: 'OBJECT',
          properties: {
            steps: {
              type: 'ARRAY',
              items: {
                type: 'OBJECT',
                properties: {
                  id: { type: 'NUMBER' },
                  status: { type: 'STRING', enum: ['pass', 'fail', 'blocked'] },
                  summary: { type: 'STRING' },
                  evidence: { type: 'STRING' },
                },
                required: ['id', 'status', 'summary', 'evidence'],
              },
            },
          },
          required: ['steps'],
        },
      },
    ],
  },
];

async function takeSnapshot(page) {
  const data = await page.evaluate(() => {
    const pickText = (el) => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 80);
    const headings = Array.from(document.querySelectorAll('h1,h2,h3,[role="alert"]'))
      .slice(0, 15)
      .map((el) => `${el.tagName.toLowerCase()}: ${pickText(el)}`);

    const interactive = Array.from(
      document.querySelectorAll('a,button,input,textarea,select,[role="button"],[role="tab"]'),
    )
      .slice(0, 45)
      .map((el) => {
        const tag = el.tagName.toLowerCase();
        const id = el.id ? `#${el.id}` : '';
        const type = el.getAttribute('type') || '';
        const placeholder = el.getAttribute('placeholder') || '';
        const aria = el.getAttribute('aria-label') || '';
        const text = pickText(el);
        return `${tag}${id}${type ? `[type=${type}]` : ''}${placeholder ? `[placeholder="${placeholder}"]` : ''}${aria ? `[aria="${aria}"]` : ''}${text ? ` "${text}"` : ''}`;
      });

    const bodySample = (document.body?.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 1500);
    return {
      url: window.location.href,
      title: document.title,
      headings,
      interactive,
      bodySample,
    };
  });

  return JSON.stringify(data).slice(0, 6000);
}

function toOpenAiTools() {
  const toLowerType = (schema) => {
    if (!schema || typeof schema !== 'object') return schema;
    const out = { ...schema };
    if (typeof out.type === 'string') out.type = out.type.toLowerCase();
    if (out.properties) {
      out.properties = Object.fromEntries(
        Object.entries(out.properties).map(([k, v]) => [k, toLowerType(v)]),
      );
    }
    if (out.items) out.items = toLowerType(out.items);
    return out;
  };

  return TOOL_DECLARATIONS[0].functionDeclarations.map((fn) => ({
    type: 'function',
    function: {
      name: fn.name,
      description: fn.description,
      parameters: toLowerType(fn.parameters),
    },
  }));
}

async function callGemini(llmConfig, contents, systemInstruction) {
  const endpoint = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(llmConfig.model)}:generateContent?key=${encodeURIComponent(llmConfig.apiKey)}`;
  const res = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      systemInstruction: { parts: [{ text: systemInstruction }] },
      contents,
      tools: TOOL_DECLARATIONS,
      generationConfig: { temperature: 0.1 },
    }),
  });

  if (!res.ok) {
    const errText = await res.text().catch(() => '');
    throw new Error(`Gemini API error ${res.status}: ${errText.slice(0, 400)}`);
  }
  return res.json();
}

async function callAzureOpenAi(llmConfig, messages) {
  const { url, sendModelInBody } = buildAzureChatUrl(
    llmConfig.endpoint,
    llmConfig.deployment,
    llmConfig.apiVersion,
  );
  const payload = {
    messages,
    tools: toOpenAiTools(),
    tool_choice: 'auto',
    temperature: 0.1,
  };
  if (sendModelInBody) {
    payload.model = llmConfig.deployment;
  }

  const post = (targetUrl, bodyPayload) =>
    fetch(targetUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'api-key': llmConfig.apiKey,
      },
      body: JSON.stringify(bodyPayload),
    });

  let res = await post(url, payload);
  const lowerEndpoint = llmConfig.endpoint.toLowerCase();
  if (res.status === 404 && lowerEndpoint.includes('.services.ai.azure.com') && !lowerEndpoint.includes('/chat/completions')) {
    const fallbackUrl = buildAzureFallbackModelsUrl(llmConfig.endpoint);
    res = await post(fallbackUrl, { ...payload, model: llmConfig.deployment });
  }

  if (!res.ok) {
    const errText = await res.text().catch(() => '');
    throw new Error(`Azure OpenAI API error ${res.status}: ${errText.slice(0, 400)}`);
  }
  return res.json();
}

async function executeBrowserTool(page, name, args, state, checklist) {
  try {
    if (name === 'navigate') {
      const target = String(args.url || '/');
      const fullUrl = target.startsWith('http')
        ? target
        : `${BASE_URL}${target.startsWith('/') ? '' : '/'}${target}`;
      await page.goto(fullUrl, { waitUntil: 'domcontentloaded', timeout: 25_000 });
      await page.waitForLoadState('networkidle').catch(() => {});
      return { ok: true, url: page.url() };
    }
    if (name === 'snapshot') {
      return { ok: true, snapshot: await takeSnapshot(page) };
    }
    if (name === 'click') {
      await page.locator(String(args.selector)).first().click({ timeout: 10_000 });
      return { ok: true };
    }
    if (name === 'fill') {
      await page.locator(String(args.selector)).first().fill(String(args.value ?? ''), { timeout: 10_000 });
      return { ok: true };
    }
    if (name === 'select') {
      await page.locator(String(args.selector)).first().selectOption(String(args.value ?? ''), { timeout: 10_000 });
      return { ok: true };
    }
    if (name === 'wait') {
      const ms = Math.min(Math.max(Number(args.ms || 1000), 100), 10_000);
      await page.waitForTimeout(ms);
      return { ok: true, waited_ms: ms };
    }
    if (name === 'screenshot') {
      const slug = String(args.name || 'step').replace(/[^a-z0-9_-]+/gi, '_');
      const shotPath = path.join(SCREENSHOT_DIR, `${slug}.png`);
      await page.screenshot({ path: shotPath, fullPage: false });
      state.lastScreenshot = shotPath;
      return { ok: true, path: shotPath };
    }
    if (name === 'finish_verification') {
      const submitted = Array.isArray(args.steps) ? args.steps : [];
      const submittedIds = new Set(submitted.map((s) => Number(s?.id)));
      const expectedIds = checklist.map((c) => c.id);
      const missingIds = expectedIds.filter((id) => !submittedIds.has(id));
      if (missingIds.length > 0) {
        return {
          ok: false,
          error: `Cannot finish yet — missing verdicts for step IDs: ${missingIds.join(', ')}. Verify all remaining steps first, then call finish_verification with verdicts for EVERY step ID (${expectedIds.join(', ')}).`,
        };
      }
      state.finalSteps = submitted;
      return { ok: true };
    }
    return { ok: false, error: `Unknown tool: ${name}` };
  } catch (err) {
    return { ok: false, error: err?.message || String(err) };
  }
}

async function runChecklistAgent(page, checklist, collectors, llmConfig) {
  const systemInstruction = [
    'You are an automated QA browser verification agent for DataSpeakAI.',
    `App base URL: ${BASE_URL}`,
    `Seeded demo tenant user: ${DEMO_EMAIL} / ${DEMO_PASSWORD}`,
    'Seeded platform superadmin: admin@dataspeak.ai / AdminPassword123!',
    'Execute each verification step below using the browser tools.',
    'Rules:',
    '1. Always start by navigating and taking a snapshot so you see real selectors.',
    '2. Mark a step "blocked" ONLY if it requires an external live service unavailable in CI (e.g. live Twilio phone call, Stripe checkout, external OAuth).',
    '3. Never fabricate UI state; base every verdict on observed snapshots, text, and screenshots.',
    '4. Do NOT call finish_verification until you have verified EVERY step in the checklist and include a verdict for ALL step IDs.',
    '',
    'Verification Checklist:',
    ...checklist.map((s) => `${s.id}. ${s.text}`),
  ].join('\n');

  const startTime = Date.now();
  let toolCallsUsed = 0;
  const state = { finalSteps: null, lastScreenshot: '' };

  if (llmConfig.provider === 'azure') {
    const messages = [
      { role: 'system', content: systemInstruction },
      { role: 'user', content: `Begin verifying the ${checklist.length} checklist step(s) against ${BASE_URL}.` },
    ];

    while (toolCallsUsed < MAX_TOOL_CALLS && Date.now() - startTime < AGENT_TIMEOUT_MS) {
      const data = await callAzureOpenAi(llmConfig, messages);
      const message = data?.choices?.[0]?.message;
      if (!message) break;

      messages.push(message);
      const toolCalls = Array.isArray(message.tool_calls) ? message.tool_calls : [];
      if (toolCalls.length === 0) break;

      for (const tc of toolCalls) {
        toolCallsUsed += 1;
        const name = tc.function?.name || '';
        let args = {};
        try {
          args = JSON.parse(tc.function?.arguments || '{}');
        } catch {
          args = {};
        }
        const result = await executeBrowserTool(page, name, args, state, checklist);
        messages.push({
          role: 'tool',
          tool_call_id: tc.id,
          content: JSON.stringify(result),
        });
        if (state.finalSteps) break;
      }
      if (state.finalSteps) break;
    }
  } else {
    const contents = [
      {
        role: 'user',
        parts: [{ text: `Begin verifying the ${checklist.length} checklist step(s) against ${BASE_URL}.` }],
      },
    ];

    while (toolCallsUsed < MAX_TOOL_CALLS && Date.now() - startTime < AGENT_TIMEOUT_MS) {
      const data = await callGemini(llmConfig, contents, systemInstruction);
      const candidate = data?.candidates?.[0];
      const parts = candidate?.content?.parts || [];
      if (parts.length === 0) break;

      contents.push({ role: 'model', parts });

      const fnCalls = parts.filter((p) => p.functionCall);
      if (fnCalls.length === 0) break;

      const responseParts = [];
      for (const part of fnCalls) {
        toolCallsUsed += 1;
        const { name, args = {} } = part.functionCall;
        const result = await executeBrowserTool(page, name, args, state, checklist);
        responseParts.push({
          functionResponse: {
            name,
            response: result,
          },
        });
        if (state.finalSteps) break;
      }

      contents.push({ role: 'user', parts: responseParts });
      if (state.finalSteps) break;
    }
  }

  const finalSteps = state.finalSteps;
  const lastScreenshot = state.lastScreenshot;

  const timedOut = !finalSteps;
  const anyExpectsError = checklist.some((c) => c.expectErrorPath);
  const fatalNetworkErrors = anyExpectsError
    ? collectors.network5xx
    : [...collectors.network5xx, ...collectors.network4xx];

  const mergedSteps = checklist.map((item) => {
    const verdict = finalSteps?.find((s) => Number(s.id) === item.id);
    if (!verdict) {
      return {
        id: item.id,
        text: item.text,
        status: 'fail',
        summary: timedOut
          ? 'Agent reached tool/time limit before completing this step.'
          : 'No verdict returned for this step.',
        evidence: lastScreenshot,
        screenshot_path: lastScreenshot,
        console_errors: [],
        network_errors: [],
      };
    }
    return {
      id: item.id,
      text: item.text,
      status: verdict.status,
      summary: verdict.summary,
      evidence: verdict.evidence,
      screenshot_path: lastScreenshot,
      console_errors: [],
      network_errors: [],
    };
  });

  const hasCriticalRuntimeError = collectors.pageErrors.length > 0 || collectors.network5xx.length > 0;
  const anyStepFailed = mergedSteps.some((s) => s.status === 'fail');
  const anyBlocked = mergedSteps.some((s) => s.status === 'blocked');

  const overallStatus =
    timedOut || anyStepFailed || hasCriticalRuntimeError
      ? 'fail'
      : anyBlocked
        ? 'warn'
        : 'pass';

  return {
    overall_status: overallStatus,
    provider: llmConfig.provider,
    fallback_used: false,
    tool_calls_used: toolCallsUsed,
    steps: mergedSteps,
    console_errors: [...collectors.pageErrors, ...collectors.consoleErrors],
    network_errors: fatalNetworkErrors,
  };
}

async function main() {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

  const llmConfig = resolveLlmProvider(process.env);
  if (!llmConfig) {
    writeReport({
      overall_status: 'skipped',
      reason: 'No LLM provider configured (set AZURE_OPENAI_* or GEMINI_API_KEY).',
      steps: [],
      console_errors: [],
      network_errors: [],
    });
    return;
  }

  const prBody = readPrBody();
  const checklist = parseVerificationChecklist(prBody);

  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await context.newPage();
    const collectors = attachCollectors(page);

    const report =
      checklist.length === 0
        ? await runFallbackMode(page, collectors)
        : await runChecklistAgent(page, checklist, collectors, llmConfig);

    writeReport(report);
    if (report.overall_status === 'fail') {
      process.exitCode = 1;
    }
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error('[pr-browser-agent] Fatal error:', err);
  writeReport({
    overall_status: 'fail',
    reason: err?.message || String(err),
    steps: [],
    console_errors: [],
    network_errors: [],
  });
  process.exit(1);
});
