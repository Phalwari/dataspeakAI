function stripFoundryProjectPath(urlStr) {
  return urlStr.replace(/\/api\/projects\/[^/?#]+.*$/i, '').replace(/\/+$/, '');
}

export function buildAzureChatUrl(endpoint, deployment, apiVersion = '2024-10-21') {
  const raw = String(endpoint || '').trim().replace(/\/+$/, '');
  if (!raw) {
    throw new Error('Missing required AZURE_OPENAI_ENDPOINT for azure');
  }
  const ver = String(apiVersion || '2024-10-21').trim();
  const lower = raw.toLowerCase();

  if (lower.includes('/chat/completions')) {
    const sep = raw.includes('?') ? '&' : '?';
    const url = lower.includes('api-version=') ? raw : `${raw}${sep}api-version=${ver}`;
    return { url, sendModelInBody: !lower.includes('/openai/deployments/') };
  }

  if (lower.includes('.services.ai.azure.com')) {
    if (lower.endsWith('/models')) {
      return { url: `${raw}/chat/completions?api-version=${ver}`, sendModelInBody: true };
    }
    const base = stripFoundryProjectPath(raw);
    return {
      url: `${base}/openai/deployments/${encodeURIComponent(deployment)}/chat/completions?api-version=${ver}`,
      sendModelInBody: false,
    };
  }

  return {
    url: `${raw}/openai/deployments/${encodeURIComponent(deployment)}/chat/completions?api-version=${ver}`,
    sendModelInBody: false,
  };
}

export function buildAzureFallbackModelsUrl(endpoint, apiVersion = '2024-05-01-preview') {
  const base = stripFoundryProjectPath(String(endpoint || '').trim().replace(/\/+$/, ''));
  const ver = String(apiVersion || '2024-05-01-preview').trim();
  return `${base}/models/chat/completions?api-version=${ver}`;
}

export function resolveLlmProvider(env = process.env) {
  const azureEndpoint = String(env.AZURE_OPENAI_ENDPOINT || '').trim();
  const azureKey = String(env.AZURE_OPENAI_API_KEY || '').trim();
  const azureDeployment = String(env.AZURE_OPENAI_DEPLOYMENT || '').trim();

  if (azureEndpoint && azureKey && azureDeployment) {
    return {
      provider: 'azure',
      endpoint: azureEndpoint,
      apiKey: azureKey,
      deployment: azureDeployment,
      apiVersion: String(env.AZURE_OPENAI_API_VERSION || '2024-10-21').trim(),
    };
  }

  const geminiKey = String(env.GEMINI_API_KEY || '').trim();
  if (geminiKey) {
    return {
      provider: 'gemini',
      apiKey: geminiKey,
      model: String(env.GEMINI_MODEL || 'gemini-2.5-flash').trim(),
    };
  }

  return null;
}
