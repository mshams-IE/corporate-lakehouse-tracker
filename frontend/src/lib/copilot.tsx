import {createContext, useContext, useMemo, useState, type ReactNode} from 'react';

export type CopilotTab = 'ask' | 'act' | 'notes';

interface CopilotCtx {
  opened: boolean;
  tab: CopilotTab;
  reviewId: string | null;
  open: (tab?: CopilotTab, reviewId?: string | null) => void;
  close: () => void;
  setTab: (tab: CopilotTab) => void;
}

const Ctx = createContext<CopilotCtx | null>(null);

export function CopilotProvider({children}: {children: ReactNode}) {
  const [opened, setOpened] = useState(false);
  const [tab, setTab] = useState<CopilotTab>('ask');
  const [reviewId, setReviewId] = useState<string | null>(null);
  const value = useMemo<CopilotCtx>(
    () => ({
      opened,
      tab,
      reviewId,
      open: (t = 'ask', id = null) => {
        setTab(t);
        setReviewId(id);
        setOpened(true);
      },
      close: () => setOpened(false),
      setTab,
    }),
    [opened, tab, reviewId],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useCopilot(): CopilotCtx {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('CopilotProvider missing');
  return ctx;
}
