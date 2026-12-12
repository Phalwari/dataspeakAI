import { h, ComponentChild } from 'preact';

interface TeaserProps {
  text: string;
  onOpen: () => void;
  onDismiss: () => void;
}

/** The proactive greeting bubble beside the launcher. Clicking it opens the chat. */
export function Teaser({ text, onOpen, onDismiss }: TeaserProps): ComponentChild {
  return h('div', { class: 'dataspeak-teaser', role: 'status', 'aria-live': 'polite' }, [
    h('button', { type: 'button', class: 'dataspeak-teaser-body', onClick: onOpen }, text),
    h(
      'button',
      { type: 'button', class: 'dataspeak-teaser-close', onClick: onDismiss, 'aria-label': 'Dismiss message' },
      h(
        'svg',
        { viewBox: '0 0 24 24', width: '14', height: '14', fill: 'none', stroke: 'currentColor', 'stroke-width': '2.2' },
        h('path', { d: 'M18 6L6 18M6 6l12 12' })
      )
    ),
  ]);
}
