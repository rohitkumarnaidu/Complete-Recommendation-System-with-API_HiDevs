/* Abstract, category-specific cover artwork. Inherits category colours from CSS. */

import { categoryMeta } from "./domain.js";

const ART = {
  programming: `
    <g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
      <rect x="52" y="32" width="216" height="118" rx="16" fill="currentColor" fill-opacity=".07" stroke-opacity=".34" stroke-width="1.5"/>
      <path d="M52 56h216" stroke-opacity=".28" stroke-width="1.5"/>
      <circle cx="72" cy="44" r="3" fill="currentColor" fill-opacity=".55" stroke="none"/>
      <circle cx="84" cy="44" r="3" fill="currentColor" fill-opacity=".32" stroke="none"/>
      <circle cx="96" cy="44" r="3" fill="currentColor" fill-opacity=".2" stroke="none"/>
      <path d="M112 84 90 100l22 16M208 84l22 16-22 16M176 74l-32 54" stroke-width="6.5" stroke-opacity=".86"/>
      <path d="M54 132h28" stroke-opacity=".4" stroke-width="3"/>
    </g>`,
  data: `
    <g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
      <path d="M48 42h224M48 78h224M48 114h224M48 150h224" stroke-opacity=".12" stroke-width="1.2"/>
      <rect x="66" y="103" width="28" height="47" rx="5" fill="currentColor" fill-opacity=".26" stroke="none"/>
      <rect x="108" y="84" width="28" height="66" rx="5" fill="currentColor" fill-opacity=".4" stroke="none"/>
      <rect x="150" y="98" width="28" height="52" rx="5" fill="currentColor" fill-opacity=".3" stroke="none"/>
      <rect x="192" y="64" width="28" height="86" rx="5" fill="currentColor" fill-opacity=".56" stroke="none"/>
      <rect x="234" y="46" width="28" height="104" rx="5" fill="currentColor" fill-opacity=".78" stroke="none"/>
      <path d="M66 74 117 55l47 24 53-39 54-20" stroke-width="4.2" stroke-opacity=".92"/>
      <circle cx="117" cy="55" r="5.5" fill="var(--surface)" stroke-width="3.5"/>
      <circle cx="217" cy="40" r="5.5" fill="var(--surface)" stroke-width="3.5"/>
      <circle cx="271" cy="20" r="5.5" fill="var(--surface)" stroke-width="3.5"/>
    </g>`,
  ai: `
    <g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
      <path d="M160 90 86 52M160 90l82-38M160 90l-58 56M160 90l58 48M86 52l74 38M248 52l-88 38M102 146l58-56M218 138l-58-48M86 52l152 0M102 146l116-8" stroke-opacity=".3" stroke-width="1.6"/>
      <circle cx="160" cy="90" r="17" fill="currentColor" fill-opacity=".88" stroke="none"/>
      <circle cx="160" cy="90" r="31" stroke-opacity=".3" stroke-width="1.5" stroke-dasharray="3 7"/>
      <circle cx="86" cy="52" r="10" fill="var(--surface)" stroke-width="4.5"/>
      <circle cx="248" cy="52" r="12" fill="var(--surface)" stroke-width="4.5"/>
      <circle cx="102" cy="146" r="11" fill="var(--surface)" stroke-width="4.5"/>
      <circle cx="218" cy="138" r="8" fill="currentColor" stroke="none"/>
      <circle cx="274" cy="104" r="5" fill="currentColor" fill-opacity=".45" stroke="none"/>
      <circle cx="56" cy="108" r="5" fill="currentColor" fill-opacity=".35" stroke="none"/>
      <path d="M266 126c8 8 16 10 22 4M54 74c-8-2-12-8-8-14" stroke-opacity=".45" stroke-width="2.2"/>
    </g>`,
  web: `
    <g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
      <rect x="46" y="34" width="228" height="122" rx="16" fill="currentColor" fill-opacity=".06" stroke-opacity=".36" stroke-width="1.5"/>
      <path d="M46 58h228" stroke-opacity=".3" stroke-width="1.5"/>
      <circle cx="66" cy="46" r="3" fill="currentColor" fill-opacity=".5" stroke="none"/>
      <circle cx="78" cy="46" r="3" fill="currentColor" fill-opacity=".3" stroke="none"/>
      <rect x="64" y="74" width="84" height="62" rx="9" fill="currentColor" fill-opacity=".14" stroke-opacity=".5" stroke-width="1.8"/>
      <path d="M78 120h44M78 108h32M78 96h54" stroke-width="4" stroke-opacity=".65"/>
      <rect x="162" y="74" width="46" height="28" rx="7" fill="currentColor" fill-opacity=".5" stroke="none"/>
      <rect x="162" y="110" width="46" height="26" rx="7" fill="currentColor" fill-opacity=".16" stroke-opacity=".4" stroke-width="1.5"/>
      <rect x="218" y="74" width="40" height="62" rx="8" fill="currentColor" fill-opacity=".26" stroke-opacity=".32" stroke-width="1.5"/>
      <circle cx="238" cy="96" r="8" fill="var(--surface)" stroke-width="3"/>
      <path d="M230 118h16" stroke-width="3.5" stroke-opacity=".7"/>
    </g>`,
  backend: `
    <g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
      <rect x="74" y="30" width="172" height="34" rx="10" fill="currentColor" fill-opacity=".62" stroke="none"/>
      <rect x="74" y="73" width="172" height="34" rx="10" fill="currentColor" fill-opacity=".3" stroke="none"/>
      <rect x="74" y="116" width="172" height="34" rx="10" fill="currentColor" fill-opacity=".12" stroke-opacity=".4" stroke-width="1.5"/>
      <circle cx="95" cy="47" r="4" fill="var(--surface)" fill-opacity=".8" stroke="none"/>
      <circle cx="95" cy="90" r="4" fill="currentColor" fill-opacity=".8" stroke="none"/>
      <circle cx="95" cy="133" r="4" fill="currentColor" fill-opacity=".5" stroke="none"/>
      <path d="M118 47h74M118 90h48M118 133h88" stroke-width="4" stroke-opacity=".55"/>
      <path d="M264 70v74a8 8 0 0 1-8 8h-6M52 47v74a8 8 0 0 0 8 8h10" stroke-opacity=".32" stroke-width="2.2"/>
      <circle cx="264" cy="70" r="4" fill="currentColor" stroke="none"/>
      <circle cx="52" cy="47" r="4" fill="currentColor" stroke="none"/>
    </g>`,
  cloud: `
    <g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="160" cy="90" r="54" stroke-opacity=".22" stroke-width="1.5" stroke-dasharray="3 8"/>
      <circle cx="160" cy="90" r="78" stroke-opacity=".12" stroke-width="1.5"/>
      <path d="M104 112a25 25 0 0 1 5-49 34 34 0 0 1 65-9 27 27 0 0 1 39 25 23 23 0 0 1-6 45h-90a20 20 0 0 1-13-12Z" fill="currentColor" fill-opacity=".76" stroke="none"/>
      <path d="M131 105h58M144 119h32" stroke="var(--surface)" stroke-opacity=".8" stroke-width="5"/>
      <circle cx="257" cy="47" r="7" fill="currentColor" fill-opacity=".5" stroke="none"/>
      <circle cx="62" cy="135" r="5" fill="currentColor" fill-opacity=".35" stroke="none"/>
      <path d="M232 128l10 9-10 9M222 146h26" stroke-width="2.6" stroke-opacity=".55"/>
      <circle cx="58" cy="52" r="13" stroke-opacity=".3" stroke-width="1.6"/>
      <path d="M53 52h10M58 47v10" stroke-opacity=".38" stroke-width="1.8"/>
    </g>`,
  general: `
    <g fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">
      <rect x="70" y="36" width="180" height="108" rx="18" fill="currentColor" fill-opacity=".1" stroke-opacity=".32" stroke-width="1.5"/>
      <circle cx="160" cy="90" r="26" fill="currentColor" fill-opacity=".65" stroke="none"/>
      <circle cx="160" cy="90" r="40" stroke-opacity=".3" stroke-width="1.5" stroke-dasharray="3 7"/>
    </g>`,
};

export function coverArt(category) {
  const slug = categoryMeta(category).slug;
  const body = ART[slug] || ART.general;
  return `<svg class="cover-art" viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">${body}</svg>`;
}
