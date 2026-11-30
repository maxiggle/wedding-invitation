// Original line icons (24×24, stroke = currentColor).
const svg = (body: string) =>
  `<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;

export const icons = {
  invite: svg(`<rect x="3.5" y="6" width="17" height="12.5" rx="1.5"/><path d="M4 7l8 6 8-6"/><circle cx="12" cy="13" r="1.6" fill="currentColor" stroke="none"/>`),
  close: svg(`<path d="M6 6l12 12M18 6L6 18"/>`),
  gift: svg(`<rect x="4" y="9" width="16" height="11" rx="1"/><path d="M3 9h18v-2.5H3zM12 6.5V20"/><path d="M12 6.5C10.5 3.5 7 3.5 7.5 5.5c.3 1 2.6 1 4.5 1zM12 6.5c1.5-3 5-3 4.5-1-.3 1-2.6 1-4.5 1z"/>`),
  rsvp: svg(`<rect x="4" y="5" width="16" height="15" rx="1.5"/><path d="M8 3v4M16 3v4M4 10h16"/><path d="M8.5 14.5l2.2 2.2 4.8-4.7"/>`),
  gallery: svg(`<rect x="3.5" y="5" width="17" height="14" rx="1.5"/><circle cx="9" cy="10" r="1.6"/><path d="M4 17l5-4.5 3.5 3 3-2.5L20 17"/>`),
  info: svg(`<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.8v.2"/>`),
  musicOn: svg(`<path d="M9 17.5V6l10-2v11.5"/><circle cx="6.8" cy="17.5" r="2.2"/><circle cx="16.8" cy="15.5" r="2.2"/>`),
  musicOff: svg(`<path d="M9 17.5V6l10-2v11.5"/><circle cx="6.8" cy="17.5" r="2.2"/><circle cx="16.8" cy="15.5" r="2.2"/><path d="M3 3l18 18"/>`),
  pin: svg(`<path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>`),
  phone: svg(`<path d="M6 3.5h3l1.5 4-2 1.3a10 10 0 0 0 6.7 6.7l1.3-2 4 1.5v3a2 2 0 0 1-2.2 2A16.5 16.5 0 0 1 4 5.7a2 2 0 0 1 2-2.2z"/>`),
  copy: svg(`<rect x="8.5" y="8.5" width="11" height="11" rx="1.5"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>`),
  chevL: svg(`<path d="M15 5l-7 7 7 7"/>`),
  chevR: svg(`<path d="M9 5l7 7-7 7"/>`),
  upload: svg(`<path d="M12 16V4M7 9l5-5 5 5M4.5 16v3.5h15V16"/>`),
};

export const ringsEmblem = `
<svg class="rings" viewBox="0 0 120 80" aria-hidden="true">
  <circle class="ring-base" cx="46" cy="44" r="24"/><circle class="ring-base" cx="74" cy="44" r="24"/>
  <circle class="ring r1" cx="46" cy="44" r="24"/>
  <circle class="ring r2" cx="74" cy="44" r="24"/>
  <path class="gem" d="M70 14l4-5 4 5-4 5z"/>
</svg>`;
