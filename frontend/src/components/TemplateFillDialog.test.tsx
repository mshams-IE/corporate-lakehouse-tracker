import {MantineProvider} from '@mantine/core';
import {QueryClient, QueryClientProvider} from '@tanstack/react-query';
import {render, screen, waitFor, within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {MemoryRouter} from 'react-router-dom';
import {beforeEach, describe, expect, it, vi} from 'vitest';
import type {FillPreview} from '../types';
import {buildPayload, TemplateFillDialog} from './TemplateFillDialog';

const api = vi.hoisted(() => ({get: vi.fn(), post: vi.fn(), download: vi.fn()}));
vi.mock('../api', () => api);

const plan: FillPreview = {
  template: {id: 't1', name: 'Weekly deck', kind: 'pptx'},
  mode: 'Workspace records',
  note: 'No model is connected.',
  sources: ['report'],
  slots: [
    {id: 's1:sh2:p0', kind: 'text', where: 'Slide 1, Title 1', current: 'Weekly progress', slide: 1},
    {id: 's2:sh3:table', kind: 'table', where: 'Slide 2, Table 2', current: '1 data rows', header: ['Use case', 'Stage'], slide: 2},
    {id: 's2:sh4:p0', kind: 'text', where: 'Slide 2, Notes', current: 'Notes', slide: 2},
  ],
  items: [
    {slot: 's1:sh2:p0', text: 'Weekly status: all', rows: null, sources: ['report']},
    {slot: 's2:sh3:table', text: null, rows: [['CRM', 'Build']], sources: ['use_cases']},
  ],
  repeat: [],
};

function renderDialog() {
  const qc = new QueryClient({defaultOptions: {queries: {retry: false}}});
  return render(
    <QueryClientProvider client={qc}>
      <MantineProvider>
        <MemoryRouter>
          <TemplateFillDialog report={{id: 'r1', name: 'Weekly', scope: 'portfolio'}} opened onClose={() => undefined} />
        </MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  api.get.mockImplementation((path: string) => Promise.resolve(path === '/api/report-templates' ? [{id: 't1', name: 'Weekly deck', kind: 'pptx', slot_count: 3, size: 100, filename: 'w.pptx', description: '', uploaded_by: 'mgr', created_at: null}] : {rows: [], people: []}));
  api.post.mockResolvedValue(plan);
  api.download.mockResolvedValue(undefined);
});

describe('template fill dialog', () => {
  it('proposes content, lets the user edit and untick, and submits only what is kept', async () => {
    renderDialog();
    await userEvent.click(await screen.findByPlaceholderText('Choose a template'));
    await userEvent.click(await screen.findByText('Weekly deck (PowerPoint)'));
    await userEvent.click(screen.getByRole('button', {name: 'Propose content'}));
    expect(await screen.findByText('No model is connected.')).toBeTruthy();
    expect(api.post).toHaveBeenCalledWith('/api/reports/r1/fill/preview', {template_id: 't1'});

    const title = await screen.findByLabelText('Proposed text for Slide 1, Title 1');
    await userEvent.clear(title);
    await userEvent.type(title, 'Edited headline');
    await userEvent.click(await screen.findByText('Slide 2'));
    const cell = await screen.findByLabelText('Row 1, Stage');
    await userEvent.clear(cell);
    await userEvent.type(cell, 'Deploy');
    await userEvent.click(screen.getByLabelText('Use proposal for Slide 2, Table 2'));
    expect(within(screen.getAllByTestId('fill-slot')[1]).getByLabelText('Row 1, Stage')).toHaveProperty('disabled', true);

    await userEvent.click(screen.getByRole('button', {name: /Download filled file/}));
    await waitFor(() => expect(api.download).toHaveBeenCalled());
    const [path, opts] = api.download.mock.calls[0];
    expect(path).toBe('/api/reports/r1/fill');
    expect(opts.method).toBe('POST');
    expect(opts.json).toEqual({template_id: 't1', items: [{slot: 's1:sh2:p0', text: 'Edited headline', rows: null, sources: ['report']}], repeat: []});
  });

  it('builds a table payload with rows and no text', () => {
    const payload = buildPayload('t1', {a: {include: true, text: null, rows: [['x', 'y']], sources: []}}, [{slide: 2, cases: [{use_case_id: 'c1', name: 'CRM', edits: {b: {include: true, text: 'hi', rows: null, sources: []}}}]}]);
    expect(payload.items).toEqual([{slot: 'a', text: null, rows: [['x', 'y']], sources: []}]);
    expect(payload.repeat[0].cases[0].items[0]).toEqual({slot: 'b', text: 'hi', rows: null, sources: []});
  });
});
