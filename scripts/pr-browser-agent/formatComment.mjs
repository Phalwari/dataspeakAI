export const COMMENT_MARKER = '<!-- pr-browser-verify -->';

function statusIcon(status) {
  switch (status) {
    case 'pass':
      return '✅ Pass';
    case 'warn':
      return '⚠️ Warn';
    case 'blocked':
      return '⏭️ Blocked';
    case 'skipped':
      return '⏭️ Skipped';
    case 'fail':
      return '❌ Fail';
    default:
      return String(status || 'Unknown');
  }
}

function escapeCell(value = '') {
  return String(value).replace(/\|/g, '\\|').replace(/\r?\n/g, ' ').trim();
}

export function formatVerificationComment({
  layer1NonLlm = { status: 'skipped', details: '' },
  layer1Llm = { status: 'skipped', details: '' },
  layer2 = { overall_status: 'skipped', steps: [], reason: '' },
  runUrl = '',
  isFork = false,
  skippedLlmReason = '',
} = {}) {
  const anyFailure =
    layer1NonLlm?.status === 'fail' ||
    layer1Llm?.status === 'fail' ||
    layer2?.overall_status === 'fail';

  const hasBlocked = Array.isArray(layer2?.steps) && layer2.steps.some((s) => s.status === 'blocked');
  const anyWarning =
    !anyFailure &&
    (layer2?.overall_status === 'warn' ||
      hasBlocked ||
      isFork ||
      layer1Llm?.status === 'skipped' ||
      layer2?.overall_status === 'skipped');

  const badge = anyFailure
    ? '🔴 **FAIL**'
    : anyWarning
      ? '🟡 **PASS WITH WARNINGS**'
      : '🟢 **PASS**';

  const lines = [
    COMMENT_MARKER,
    `## 🤖 PR Browser Verification — ${badge}`,
    '',
  ];

  if (isFork || skippedLlmReason) {
    lines.push(
      `> **Note:** ${skippedLlmReason || 'Fork PR detected — LLM-backed checks were skipped for secret safety; non-LLM Playwright smoke checks ran.'}`,
      '',
    );
  }

  lines.push(
    '### Layer 1: Core Playwright Smoke Suite',
    '',
    '| Suite | Status | Details |',
    '| --- | --- | --- |',
    `| Non-LLM Smoke (\`auth-and-shell\`, \`widget-preview\`) | ${statusIcon(layer1NonLlm?.status)} | ${escapeCell(layer1NonLlm?.details || '—')} |`,
    `| LLM Chat Smoke (\`chat-llm\`) | ${statusIcon(layer1Llm?.status)} | ${escapeCell(layer1Llm?.details || '—')} |`,
    '',
    '### Layer 2: PR Verification Checklist Agent',
    '',
  );

  if (layer2?.fallback_used) {
    lines.push(
      '> ⚠️ **Fallback Mode:** No `## Verification` checklist was found in the PR description. Visited routes derived from the PR diff.',
      '',
    );
  }

  const steps = Array.isArray(layer2?.steps) ? layer2.steps : [];
  if (steps.length > 0) {
    lines.push('| # | Step | Status | Findings |', '| --- | --- | --- | --- |');
    for (const step of steps) {
      const finding = step.summary || step.evidence || '—';
      lines.push(
        `| ${step.id ?? '—'} | ${escapeCell(step.text || '')} | ${statusIcon(step.status)} | ${escapeCell(finding)} |`,
      );
    }
    lines.push('');
  } else {
    lines.push(
      `Status: ${statusIcon(layer2?.overall_status)} — ${escapeCell(layer2?.reason || 'No checklist steps executed.')}`,
      '',
    );
  }

  const allConsoleErrors = [];
  const allNetworkErrors = [];
  for (const step of steps) {
    for (const err of step.console_errors || []) {
      allConsoleErrors.push(`[Step ${step.id}] ${err}`);
    }
    for (const err of step.network_errors || []) {
      allNetworkErrors.push(`[Step ${step.id}] ${err}`);
    }
  }
  for (const err of layer2?.console_errors || []) {
    allConsoleErrors.push(err);
  }
  for (const err of layer2?.network_errors || []) {
    allNetworkErrors.push(err);
  }

  if (allConsoleErrors.length > 0 || allNetworkErrors.length > 0) {
    lines.push(
      '<details>',
      `<summary>Console & Network Diagnostics (${allConsoleErrors.length} console, ${allNetworkErrors.length} network)</summary>`,
      '',
    );
    if (allConsoleErrors.length > 0) {
      lines.push('**Console / Page Errors:**');
      for (const err of allConsoleErrors.slice(0, 20)) {
        lines.push(`- \`${escapeCell(err)}\``);
      }
      lines.push('');
    }
    if (allNetworkErrors.length > 0) {
      lines.push('**Network Errors:**');
      for (const err of allNetworkErrors.slice(0, 20)) {
        lines.push(`- \`${escapeCell(err)}\``);
      }
      lines.push('');
    }
    lines.push('</details>', '');
  }

  if (runUrl) {
    lines.push(`📎 [View workflow run & screenshot artifacts](${runUrl})`);
  }

  return lines.join('\n');
}
