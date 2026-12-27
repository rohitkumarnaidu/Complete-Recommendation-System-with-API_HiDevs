/* Minimal inline icon set. Stroke icons inherit currentColor. */

const ICONS = {
  compass: '<circle cx="12" cy="12" r="9.5"/><path d="m15.9 8.1-2.2 5.6-5.6 2.2 2.2-5.6 5.6-2.2Z"/>',
  library:
    '<path d="M2.5 4.5h5.8A3.7 3.7 0 0 1 12 8.2v12.3a3 3 0 0 0-3-3H2.5Z"/><path d="M21.5 4.5h-5.8A3.7 3.7 0 0 0 12 8.2v12.3a3 3 0 0 1 3-3h6.5Z"/>',
  network:
    '<circle cx="18" cy="5" r="2.6"/><circle cx="6" cy="12" r="2.6"/><circle cx="18" cy="19" r="2.6"/><path d="m8.4 10.7 7.2-4.3M8.4 13.3l7.2 4.3"/>',
  flask:
    '<path d="M9.5 2.5v6.2L4.3 18a2 2 0 0 0 1.75 3h11.9a2 2 0 0 0 1.75-3l-5.2-9.3V2.5"/><path d="M8 2.5h8M7.2 15.5h9.6"/>',
  terminal: '<path d="m4.5 17 5.5-5-5.5-5M12.5 19h7"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20.5 20.5-4.2-4.2"/>',
  chevronDown: '<path d="m6 9 6 6 6-6"/>',
  chevronUp: '<path d="m6 15 6-6 6 6"/>',
  chevronRight: '<path d="m9 6 6 6-6 6"/>',
  chevronLeft: '<path d="m15 6-6 6 6 6"/>',
  arrowRight: '<path d="M4.5 12h15M13 5.5l6.5 6.5-6.5 6.5"/>',
  arrowLeft: '<path d="M19.5 12h-15M11 5.5 4.5 12l6.5 6.5"/>',
  arrowUpRight: '<path d="M7 17 17 7M8 7h9v9"/>',
  arrowUpDown: '<path d="m8 4-4 4 4 4M4 8h16M16 20l4-4-4-4M20 16H4"/>',
  refresh:
    '<path d="M20.5 12a8.5 8.5 0 1 1-2.5-6l2.5 2.4"/><path d="M20.5 3.5v4.9h-4.9"/>',
  bookmark: '<path d="M18.5 21 12 16.2 5.5 21V5.2a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2Z"/>',
  bookmarkFilled:
    '<path d="M18.5 21 12 16.2 5.5 21V5.2a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2Z" fill="currentColor"/>',
  thumbsUp:
    '<path d="M7 10.5v10.3M15.2 5.4 14 9.8h5.8a2 2 0 0 1 1.95 2.5l-2.2 7.6a2 2 0 0 1-1.95 1.5H4.2a1.7 1.7 0 0 1-1.7-1.7v-7.4a1.7 1.7 0 0 1 1.7-1.7h2.6a1.8 1.8 0 0 0 1.6-1l3.2-6.2a2.8 2.8 0 0 1 3.6 1.5Z"/>',
  thumbsDown:
    '<path d="M7 13.5V3.2M15.2 18.6 14 14.2h5.8a2 2 0 0 0 1.95-2.5l-2.2-7.6a2 2 0 0 0-1.95-1.5H4.2a1.7 1.7 0 0 0-1.7 1.7v7.4a1.7 1.7 0 0 0 1.7 1.7h2.6a1.8 1.8 0 0 1 1.6 1l3.2 6.2a2.8 2.8 0 0 0 3.6-1.5Z" transform="translate(0 1.2) scale(.96)"/>',
  star: '<path d="m12 2.8 2.85 5.77 6.37.93-4.61 4.49 1.09 6.34L12 17.34l-5.7 3 1.09-6.35L2.78 9.5l6.37-.93Z"/>',
  starFilled:
    '<path d="m12 2.8 2.85 5.77 6.37.93-4.61 4.49 1.09 6.34L12 17.34l-5.7 3 1.09-6.35L2.78 9.5l6.37-.93Z" fill="currentColor"/>',
  clock: '<circle cx="12" cy="12" r="9.5"/><path d="M12 6.5V12l3.6 2.1"/>',
  sun:
    '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.2M12 19.3v2.2M4.6 4.6l1.6 1.6M17.8 17.8l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.6 19.4l1.6-1.6M17.8 6.2l1.6-1.6"/>',
  moon: '<path d="M20.5 14.2A8.6 8.6 0 0 1 9.8 3.5a8.6 8.6 0 1 0 10.7 10.7Z"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  x: '<path d="m6 6 12 12M18 6 6 18"/>',
  check: '<path d="m4.5 12.5 5 5 10-11"/>',
  circleCheck: '<circle cx="12" cy="12" r="9.5"/><path d="m8 12.3 2.7 2.7 5.4-6"/>',
  info: '<circle cx="12" cy="12" r="9.5"/><path d="M12 11v6M12 7.3v.2"/>',
  alertTriangle:
    '<path d="M10.3 3.8 2.5 17.3a2 2 0 0 0 1.7 3h15.6a2 2 0 0 0 1.7-3L13.7 3.8a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4.5M12 17v.2"/>',
  copy:
    '<rect x="8.5" y="8.5" width="12" height="12" rx="2"/><path d="M15.5 8.5v-3a2 2 0 0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h3"/>',
  externalLink:
    '<path d="M14 3.5h6.5V10M20 4l-9 9M18 13.5v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2h5"/>',
  key:
    '<circle cx="7.5" cy="15.5" r="4"/><path d="m10.5 12.5 8.5-8.5M15.5 7.5l2.5 2.5M13 10l2 2"/>',
  settings:
    '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2.2"/><circle cx="9" cy="17" r="2.2"/>',
  code: '<path d="m8.5 6.5-5.5 5.5 5.5 5.5M15.5 6.5 21 12l-5.5 5.5M13.5 4.5l-3 15"/>',
  send: '<path d="M21.5 2.5 10.8 13.2M21.5 2.5l-6.7 19-4-8.3-8.3-4Z"/>',
  play: '<path d="M7 4.8v14.4a.8.8 0 0 0 1.2.7l12-7.2a.8.8 0 0 0 0-1.4l-12-7.2A.8.8 0 0 0 7 4.8Z"/>',
  skipForward: '<path d="M5 5.5 15 12 5 18.5ZM19 5.5v13"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  trash: '<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l.8 12.2a2 2 0 0 0 2 1.8h5.4a2 2 0 0 0 2-1.8L17.5 7M10 11v5.5M14 11v5.5"/>',
  eye: '<path d="M2 12c.8-2.5 4.5-6.8 10-6.8S21.2 9.5 22 12c-.8 2.5-4.5 6.8-10 6.8S2.8 14.5 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff:
    '<path d="M3 3l18 18M10.6 5.3A10.7 10.7 0 0 1 12 5.2c5.5 0 9.2 4.3 10 6.8a11.6 11.6 0 0 1-2.7 4M6.2 6.8A12 12 0 0 0 2 12c.8 2.5 4.5 6.8 10 6.8a10 10 0 0 0 4.2-.9"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5ZM3.5 12.5 12 17l8.5-4.5M3.5 16.8 12 21.3l8.5-4.5"/>',
  barChart: '<path d="M5 20V11M12 20V4M19 20v-7"/>',
  activity: '<path d="M2.5 12h4l3-8 5 16 3-8h4"/>',
  database:
    '<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6M4 11.5v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
  layoutGrid:
    '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
  list: '<path d="M8.5 6h12M8.5 12h12M8.5 18h12M3.8 6h.2M3.8 12h.2M3.8 18h.2"/>',
  filter: '<path d="M3.5 5h17l-6.8 7.6v5.6l-3.4 1.6v-7.2Z"/>',
  moreHorizontal: '<circle cx="5" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.2" fill="currentColor" stroke="none"/>',
  command:
    '<path d="M9 6.5a2.5 2.5 0 1 0-2.5 2.5H9Zm0 0v11m0 0a2.5 2.5 0 1 1-2.5-2.5H9Zm6-11a2.5 2.5 0 1 1 2.5 2.5H15Zm0 0v11m0 0a2.5 2.5 0 1 0 2.5-2.5H15Zm-6-2.5h6v11H9Z"/>',
  zap: '<path d="M13.2 2.5 4 13.8h7l-.9 7.7 9.9-11.7h-7.2Z"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/>',
  mail: '<rect x="2.8" y="5" width="18.4" height="14" rx="2.2"/><path d="m3.5 6.5 8.5 6.7 8.5-6.7"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4.5 21a7.5 7.5 0 0 1 15 0"/>',
  users:
    '<circle cx="9" cy="8" r="3.4"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 5.2a3.3 3.3 0 0 1 0 6.4M17.5 14.6a5.8 5.8 0 0 1 4 5.4"/>',
  circle: '<circle cx="12" cy="12" r="9"/>',
};

export function icon(name, size = 18, className = "") {
  const body = ICONS[name] || ICONS.circle;
  return `<svg class="icon${className ? ` ${className}` : ""}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;
}

export function logoMark(size = 32) {
  return `<svg class="logo-mark" width="${size}" height="${size}" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
    <rect width="32" height="32" rx="9" fill="currentColor"/>
    <rect x="7" y="8" width="18" height="4.6" rx="2.3" fill="var(--logo-ink)"/>
    <rect x="7" y="14.7" width="13.5" height="4.6" rx="2.3" fill="var(--logo-ink)" opacity=".8"/>
    <rect x="7" y="21.4" width="8.5" height="4" rx="2" fill="var(--logo-accent)"/>
  </svg>`;
}
