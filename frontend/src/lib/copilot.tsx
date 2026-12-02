import {createContext, useCallback, useContext, useMemo, useState, type ReactNode} from 'react';

export type CopilotTab = 'ask' | 'act' | 'notes';
export type CopilotPhase = 'idle' | 'thinking' | 'streaming' | 'error';

interface CopilotCtx {
  opened: boolean;
  tab: CopilotTab;
  reviewId: string | null;
  phase: CopilotPhase;
  open: (tab?: CopilotTab, reviewId?: string | null) => void;
  close: () => void;
  setTab: (tab: CopilotTab) => void;
  setPhase: (phase: CopilotPhase) => void;
}

const Ctx = createContext<CopilotCtx | null>(null);

export function CopilotProvider({children}: {children: ReactNode}) {
  const [opened, setOpened] = useState(false);
  const [tab, setTab] = useState<CopilotTab>('ask');
  const [reviewId, setReviewId] = useState<string | null>(null);
  const [phase, setPhase] = useState<CopilotPhase>('idle');

  const open = useCallback((t: CopilotTab = 'ask', id: string | null = null) => {
    setTab(t);
    setReviewId(id);
    setOpened(true);
    setPhase('idle');
  }, []);

  const close = useCallback(() => {
    setOpened(false);
    setPhase('idle');
  }, []);

  const value = useMemo<CopilotCtx>(
    () => ({
      opened,
      tab,
      reviewId,
      phase,
      open,
      close,
      setTab,
      setPhase,
    }),
    [opened, tab, reviewId, phase, open, close],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useCopilot(): CopilotCtx {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('CopilotProvider missing');
  return ctx;
}