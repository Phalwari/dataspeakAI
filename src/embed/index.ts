import { h, render } from 'preact';
import { KpiDashboard } from './KpiDashboard';
import { AskBar } from './AskBar';
import { buildEmbedCss } from './styles';

class BaseDataSpeakElement extends HTMLElement {
  protected root: ShadowRoot;
  protected mountNode: HTMLDivElement;
  protected styleNode: HTMLStyleElement;

  constructor() {
    super();
    this.root = this.attachShadow({ mode: 'open' });
    this.styleNode = document.createElement('style');
    this.mountNode = document.createElement('div');
    this.root.appendChild(this.styleNode);
    this.root.appendChild(this.mountNode);
  }

  connectedCallback() {
    this.renderComponent();
  }

  attributeChangedCallback() {
    if (this.isConnected) this.renderComponent();
  }

  protected getTheme(): 'light' | 'dark' {
    return this.getAttribute('theme') === 'dark' ? 'dark' : 'light';
  }

  protected renderComponent() {
    // Subclasses override
  }
}

export class DataSpeakKpiDashboardElement extends BaseDataSpeakElement {
  static get observedAttributes() {
    return ['api-base', 'session-token', 'dashboard-id', 'title', 'theme'];
  }

  protected override renderComponent() {
    const dashRaw = this.getAttribute('dashboard-id');
    const dashboardId = dashRaw ? Number(dashRaw) : null;
    this.styleNode.textContent = buildEmbedCss(this.getTheme());
    render(
      h(KpiDashboard, {
        apiBase: this.getAttribute('api-base') || '',
        sessionToken: this.getAttribute('session-token') || '',
        dashboardId: Number.isFinite(dashboardId as number) ? dashboardId : null,
        title: this.getAttribute('title') || 'KPI Overview',
      }),
      this.mountNode,
    );
  }
}

export class DataSpeakAskBarElement extends BaseDataSpeakElement {
  static get observedAttributes() {
    return ['api-base', 'session-token', 'placeholder', 'theme'];
  }

  protected override renderComponent() {
    this.styleNode.textContent = buildEmbedCss(this.getTheme());
    render(
      h(AskBar, {
        apiBase: this.getAttribute('api-base') || '',
        sessionToken: this.getAttribute('session-token') || '',
        placeholder: this.getAttribute('placeholder') || undefined,
      }),
      this.mountNode,
    );
  }
}

export function registerEmbedElements() {
  if (typeof customElements === 'undefined') return;
  if (!customElements.get('dataspeak-kpi-dashboard')) {
    customElements.define('dataspeak-kpi-dashboard', DataSpeakKpiDashboardElement);
  }
  if (!customElements.get('dataspeak-ask-bar')) {
    customElements.define('dataspeak-ask-bar', DataSpeakAskBarElement);
  }
}

registerEmbedElements();
