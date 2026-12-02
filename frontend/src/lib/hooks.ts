import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {notifications} from '@mantine/notifications';
import {get} from '../api';
import type {AppState, PortfolioData} from '../types';

export function useAppState() {
  return useQuery({queryKey: ['state'], queryFn: () => get<AppState>('/api/state'), staleTime: 60_000});
}

export function usePortfolio() {
  return useQuery({queryKey: ['portfolio'], queryFn: () => get<PortfolioData>('/api/portfolio')});
}

export function useCan() {
  const {data} = useAppState();
  const role = data?.role ?? 'Viewer';
  return {role, manager: role === 'Manager', contributor: role === 'Manager' || role === 'Contributor'};
}

export function useNames() {
  const {data} = usePortfolio();
  const cases = new Map((data?.rows ?? []).map((r) => [r.id, r.name]));
  const people = new Map((data?.people ?? []).map((p) => [p.id, p.name]));
  return {cases, people};
}

export function errorMessage(e: unknown): string {
  return e instanceof Error ? e.message : 'Something went wrong';
}

export function notifyError(e: unknown, title = 'Could not save') {
  notifications.show({color: 'red', title, message: errorMessage(e), autoClose: 7000});
}

export function notifyOk(message: string, title = 'Saved') {
  notifications.show({color: 'teal', title, message, autoClose: 3500});
}

export function useAction<TArgs, TResult = unknown>(fn: (args: TArgs) => Promise<TResult>, opts: {ok?: string | ((r: TResult) => string); onDone?: (r: TResult) => void; silent?: boolean} = {}) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (result) => {
      void qc.invalidateQueries();
      if (opts.ok) notifyOk(typeof opts.ok === 'function' ? opts.ok(result) : opts.ok);
      opts.onDone?.(result);
    },
    onError: (e) => {
      if (!opts.silent) notifyError(e);
    },
  });
}
