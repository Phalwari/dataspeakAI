const HEADING_RE = /^(#{2,3})\s+(manual\s+verification|verification(?:\s+steps)?|test\s+plan)\b/i;
const ANY_HEADING_RE = /^(#{1,6})\s+/;
const LIST_ITEM_RE = /^(?:[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+)(.+)$/;
const EXPECTED_ERROR_RE =
  /\b(401|403|404|422|4xx|unauthorized|forbidden|invalid\s+(?:login|password|credentials|token|input)|wrong\s+password|error\s+(?:message|state|banner)|reject(?:ed|s)?|denied|blocked\s+access)\b/i;

export function isExpectedErrorStep(stepText = '') {
  return EXPECTED_ERROR_RE.test(stepText);
}

export function parseVerificationChecklist(prBody = '') {
  if (!prBody || typeof prBody !== 'string') return [];

  const cleanedBody = prBody.replace(/<!--[\s\S]*?-->/g, '');
  const lines = cleanedBody.split(/\r?\n/);

  let inSection = false;
  let sectionLevel = 2;
  const steps = [];

  for (const rawLine of lines) {
    const line = rawLine.trim();
    const headingMatch = line.match(HEADING_RE);

    if (!inSection) {
      if (headingMatch) {
        inSection = true;
        sectionLevel = headingMatch[1].length;
      }
      continue;
    }

    const nextHeading = line.match(ANY_HEADING_RE);
    if (nextHeading && nextHeading[1].length <= sectionLevel) {
      break;
    }

    if (!line) continue;

    const itemMatch = line.match(LIST_ITEM_RE);
    if (itemMatch) {
      const text = itemMatch[1].trim();
      if (text) {
        steps.push({
          id: steps.length + 1,
          text,
          expectErrorPath: isExpectedErrorStep(text),
        });
      }
    }
  }

  return steps;
}

const ROUTE_RULES = [
  { pattern: /(ChatbotWidgetPage|FloatingWidgetPreview|chatbot_config|routers\/widget|src\/widget)/i, route: '/dashboard/chatbot' },
  { pattern: /(ChatPage|routers\/chat)/i, route: '/dashboard/chat' },
  { pattern: /(DatabasesPage|DatabaseErdPage|routers\/databases|routers\/erd)/i, route: '/dashboard/databases' },
  { pattern: /(KnowledgeBasePage|UploadDocumentsPage|routers\/documents)/i, route: '/dashboard/knowledge-base' },
  { pattern: /(BillingPage|routers\/billing)/i, route: '/dashboard/billing' },
  { pattern: /(SettingsPage)/i, route: '/dashboard/settings' },
  { pattern: /(LoginPage|routers\/users|auth\.py)/i, route: '/login' },
  { pattern: /(DashboardOverview|DashboardLayout)/i, route: '/dashboard' },
];

export function deriveFallbackRoutesFromDiff(changedFiles = []) {
  const routes = new Set();

  for (const file of changedFiles) {
    if (!file) continue;
    for (const rule of ROUTE_RULES) {
      if (rule.pattern.test(file)) {
        routes.add(rule.route);
      }
    }
  }

  if (routes.size === 0) {
    routes.add('/dashboard');
  }

  return Array.from(routes);
}
