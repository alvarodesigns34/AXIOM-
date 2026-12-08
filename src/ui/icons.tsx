// Iconos de trazo (24×24, 1,75 px). Coherentes entre sí; nada de emojis.
import type {JSX} from 'preact';

const base = (children: JSX.Element | JSX.Element[]) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{children}</svg>
);

export const IconMemory = () => base([<path d="M4 7.5 12 4l8 3.5-8 3.5L4 7.5Z" />, <path d="m4 12 8 3.5 8-3.5" />, <path d="m4 16.5 8 3.5 8-3.5" />]);
export const IconAsk = () => base([<path d="M5 18.5V7a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H8.5L5 18.5Z" />, <path d="M10 8.6a2 2 0 1 1 2.6 1.9c-.4.2-.6.5-.6.9v.3" />, <path d="M12 14h.01" />]);
export const IconTeach = () => base([<path d="M12 5v14" />, <path d="M5 12h14" />]);
export const IconSettings = () => base([<circle cx="12" cy="12" r="3" />, <path d="M12 2.8v2.4M12 18.8v2.4M4.2 7.5l2.1 1.2M17.7 15.3l2.1 1.2M4.2 16.5l2.1-1.2M17.7 8.7l2.1-1.2" />]);
export const IconClose = () => base([<path d="M6 6l12 12" />, <path d="M18 6 6 18" />]);
export const IconCamera = () => base([<path d="M4 8.5A2.5 2.5 0 0 1 6.5 6h1.7l1.3-2h5l1.3 2h1.7A2.5 2.5 0 0 1 20 8.5v8a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 16.5v-8Z" />, <circle cx="12" cy="12.5" r="3.5" />]);
export const IconImage = () => base([<rect x="4" y="4" width="16" height="16" rx="3" />, <circle cx="9.5" cy="9.5" r="1.5" />, <path d="m20 15-4-4-8 9" />]);
export const IconRuler = () => base([<path d="m4 15 11-11 5 5-11 11-5-5Z" />, <path d="m8 11 2 2M11 8l2 2M14 5l2 2" />]);
export const IconPulse = () => base(<path d="M3 12h4l2.5-6 4 12 2.5-6H21" />);
export const IconCheck = () => base(<path d="m5 12.5 4.5 4.5L19 7.5" />);
export const IconPause = () => base([<path d="M9 6v12" />, <path d="M15 6v12" />]);
export const IconBack = () => base(<path d="M15 5 8 12l7 7" />);
export const IconSend = () => base([<path d="M5 12 19 5l-4 14-3.5-5.5L5 12Z" />]);
export const IconCube = () => base([<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3Z" />, <path d="m4 7.5 8 4.5 8-4.5M12 12v9" />]);
export const IconRadar = () => base([<circle cx="12" cy="12" r="8.5" />, <circle cx="12" cy="12" r="4" />, <path d="M12 12 17.5 6.5" />]);
export const IconRecord = () => base([<circle cx="12" cy="12" r="8" />, <circle cx="12" cy="12" r="3.2" fill="currentColor" stroke="none" />]);
export const IconMic = () => base([<rect x="9" y="3.5" width="6" height="10.5" rx="3" />, <path d="M6 11.5a6 6 0 0 0 12 0M12 17.5v3M9 20.5h6" />]);
export const IconVideo = () => base([<rect x="3.5" y="6" width="12.5" height="12" rx="2.5" />, <path d="m16 10 4.5-2.5v9L16 14" />]);
export const IconCompare = () => base([<rect x="3.5" y="5" width="7" height="14" rx="1.8" />, <rect x="13.5" y="5" width="7" height="14" rx="1.8" />]);
export const IconBookmark = () => base(<path d="M6.5 4.5h11a1 1 0 0 1 1 1V20l-6.5-4-6.5 4V5.5a1 1 0 0 1 1-1Z" />);
export const IconDownload = () => base([<path d="M12 4.5v10" />, <path d="m8 11 4 4 4-4" />, <path d="M5 19.5h14" />]);
export const IconUpload = () => base([<path d="M12 15.5v-10" />, <path d="m8 9 4-4 4 4" />, <path d="M5 19.5h14" />]);
export const IconEdit = () => base([<path d="M4 20h4l10.5-10.5a2 2 0 0 0-2.8-2.8L5 17.2V20Z" />, <path d="m13.5 6.5 4 4" />]);
export const IconShield = () => base(<path d="M12 3.5 5.5 6v5.8c0 4.2 2.8 7.6 6.5 8.7 3.7-1.1 6.5-4.5 6.5-8.7V6L12 3.5Z" />);
export const IconReport = () => base([<path d="M7 3.5h7l4 4V19a1.5 1.5 0 0 1-1.5 1.5h-9.5A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5Z" />, <path d="M14 3.5V8h4M8.5 12h7M8.5 15.5h5" />]);
export const IconMoon = () => base(<path d="M19.5 14.6A7.6 7.6 0 0 1 9.4 4.5a7.6 7.6 0 1 0 10.1 10.1Z" />);
export const IconGraph = () => base([<circle cx="6" cy="12" r="2.2" />, <circle cx="18" cy="6.5" r="2.2" />, <circle cx="18" cy="17.5" r="2.2" />, <path d="m8 11 8-3.6M8 13l8 3.6" />]);

/** Logotipo óptico minimalista de AXIOM (prisma A + núcleo focal azul Apple). */
export const AxiomMark = () => (
  <svg class="axiom-mark" viewBox="0 0 28 28" fill="none" aria-hidden="true">
    <rect x="0.75" y="0.75" width="26.5" height="26.5" rx="7.5" fill="#ffffff" stroke="rgba(29,29,31,0.12)" stroke-width="1.2" />
    <circle cx="14" cy="14" r="9.6" stroke="rgba(29,29,31,0.10)" stroke-width="1" />
    <path d="M14 6.2 20.4 20.6h-2.8L14 12.1 10.4 20.6H7.6L14 6.2Z" fill="#1d1d1f" />
    <circle cx="14" cy="18.2" r="2.1" fill="#0066cc" />
  </svg>
);

/** Lente óptica minimalista de la portada en estilo Apple claro. */
export const Lens = () => (
  <svg class="lens" viewBox="0 0 200 200" fill="none" aria-hidden="true">
    <circle cx="100" cy="100" r="95" stroke="rgba(29,29,31,.06)" stroke-width="1" />
    <circle cx="100" cy="100" r="70" stroke="rgba(0,102,204,.11)" stroke-width="1" stroke-dasharray="3 6" />
    <circle cx="100" cy="100" r="44" stroke="rgba(29,29,31,.09)" stroke-width="1" />
    <path d="M100 6v18M100 176v18M6 100h18M176 100h18" stroke="rgba(29,29,31,.12)" stroke-width="1.2" stroke-linecap="round" />
    <path d="M72 64h-8v8M128 64h8v8M72 136h-8v-8M128 136h8v-8" stroke="#0066cc" stroke-width="2" stroke-linecap="round" />
    <circle cx="100" cy="100" r="3.5" fill="#0066cc" />
  </svg>
);
