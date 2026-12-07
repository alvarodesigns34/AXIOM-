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

/** Lente de la portada: el único gesto gráfico de la pantalla inicial. */
export const Lens = () => (
  <svg class="lens" viewBox="0 0 200 200" fill="none" aria-hidden="true">
    <circle cx="100" cy="100" r="96" stroke="rgba(242,241,236,.10)" />
    <circle cx="100" cy="100" r="72" stroke="rgba(242,241,236,.16)" />
    <circle cx="100" cy="100" r="44" stroke="rgba(242,241,236,.22)" />
    <path d="M100 4v22M100 174v22M4 100h22M174 100h22" stroke="rgba(242,241,236,.18)" />
    <path d="M70 62h-8v8M130 62h8v8M70 138h-8v-8M130 138h8v-8" stroke="#f2b24a" stroke-width="2.5" stroke-linecap="round" />
    <circle cx="100" cy="100" r="3" fill="#f2b24a" />
  </svg>
);
