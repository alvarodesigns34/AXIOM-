import type {ComponentChildren, RefObject} from 'preact';
import {useEffect, useRef} from 'preact/hooks';
import {sheet, close} from '../app/state.ts';
import {IconClose} from './icons.tsx';
import {TeachSheet} from './TeachSheet.tsx';
import {AssistantSheet} from './AssistantSheet.tsx';
import {MemorySheet, ConceptSheet} from './MemorySheet.tsx';
import {SettingsSheet} from './SettingsSheet.tsx';
import {LabSheet} from './LabSheet.tsx';
import {SceneSheet} from './SceneSheet.tsx';
import {FocusSheet} from './FocusSheet.tsx';
import {EvolutionSheet} from './EvolutionSheet.tsx';
import {InvestigateSheet} from './InvestigateSheet.tsx';

export function Sheet({title, children, actions, onClose = close, compact = false, studio = false}: {title: string; children: ComponentChildren; actions?: ComponentChildren; onClose?: () => void; compact?: boolean; studio?: boolean}) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    // El foco entra en la hoja al abrirla y vuelve a donde estaba al cerrarla (teclado y VoiceOver).
    const previous = document.activeElement as HTMLElement | null;
    if (!compact) ref.current?.focus({preventScroll: true});
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    addEventListener('keydown', key);
    return () => { removeEventListener('keydown', key); if (previous?.isConnected) previous.focus({preventScroll: true}); };
  }, []);
  return <>
    {!compact && <div class="sheet-scrim" onClick={onClose} />}
    <section ref={ref} tabIndex={-1} class={'sheet' + (compact ? ' compact' : '') + (studio ? ' studio' : '')} role="dialog" aria-modal={!compact} aria-label={title}>
      <header><h2>{title}</h2><div class="row">{actions}<button class="icon-btn" aria-label="Cerrar" onClick={onClose}><IconClose /></button></div></header>
      <div class="body">{children}</div>
    </section>
  </>;
}

export type VideoRef = RefObject<HTMLVideoElement | null>;
export function Sheets({videoRef}: {videoRef: VideoRef}) {
  switch (sheet.value) {
    case 'teach': return <TeachSheet videoRef={videoRef} />;
    case 'assistant': return <AssistantSheet videoRef={videoRef} />;
    case 'memory': return <MemorySheet />;
    case 'concept': return <ConceptSheet />;
    case 'settings': return <SettingsSheet />;
    case 'lab': return <LabSheet videoRef={videoRef} />;
    case 'scene': return <SceneSheet videoRef={videoRef} />;
    case 'focus': return <FocusSheet />;
    case 'evolution': return <EvolutionSheet />;
    case 'investigate': return <InvestigateSheet />;
    default: return null;
  }
}
