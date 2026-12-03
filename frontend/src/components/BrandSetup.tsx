import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  ColorInput,
  ColorSwatch,
  Divider,
  FileButton,
  Grid,
  Group,
  Menu,
  Modal,
  Paper,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import {useMediaQuery} from '@mantine/hooks';
import {IconCheck, IconCopy, IconDots, IconEye, IconPencil, IconPhoto, IconPlus, IconSparkles, IconTrash, IconWorldSearch, IconX} from '@tabler/icons-react';
import {useEffect, useMemo, useState, type CSSProperties} from 'react';
import {useNavigate, useSearchParams} from 'react-router-dom';
import {del, post, put} from '../api';
import {useBrand} from '../lib/brand';
import {notifyError, useAction, useCan} from '../lib/hooks';
import {
  brandTokens,
  colorsFromImage,
  hsl,
  isHex,
  mergeDetected,
  readImageFile,
  suggestPalettes,
  type BrandColors,
  type BrandState,
  type BrandTheme,
  type DetectedColor,
  type PaletteSuggestion,
} from '../theme/brand';
import {BrandLogo} from './BrandMark';

export const NEW_THEME_ID = '__new__';
const CLOUDERA_PARTNER = {name: 'Cloudera', logo: '/brand/cloudera-logo.png'};

interface ExtractResult {
  url: string;
  name: string;
  theme_color: string | null;
  colors: {hex: string; weight: number; sources: string[]; grey: boolean}[];
  logo: string | null;
  logo_url: string | null;
}

function blankTheme(): BrandTheme {
  return {
    id: NEW_THEME_ID,
    name: '',
    app_title: 'Use Case Command Center',
    subtitle: '',
    logo: null,
    logo_dark: null,
    powered_by: CLOUDERA_PARTNER,
    colors: {primary: '#2F6FED', accent: '#F26B1D', neutral: '#14213D'},
    website: '',
  };
}

const payload = (t: BrandTheme) => ({
  name: t.name.trim(),
  app_title: t.app_title.trim(),
  subtitle: t.subtitle.trim(),
  logo: t.logo,
  logo_dark: t.logo_dark,
  powered_by: t.powered_by,
  colors: t.colors,
  website: t.website || null,
});

/** Settings → Brand: saved brands, and the editor for a new or changed one. */
export function BrandSettings() {
  const can = useCan();
  const brand = useBrand();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState<BrandTheme | null>(null);
  const state = brand.state;

  // Coming back from "Try it on the app": reopen the editor with the draft being previewed.
  useEffect(() => {
    if (params.get('edit') && brand.previewing) {
      setEditing(brand.theme);
      params.delete('edit');
      setParams(params, {replace: true});
    }
  }, [params, setParams, brand.previewing, brand.theme]);

  const activate = useAction((id: string) => put<BrandState>('/api/branding/active', {id}), {ok: 'Brand switched'});
  const remove = useAction((id: string) => del<BrandState>(`/api/branding/themes/${encodeURIComponent(id)}`), {ok: 'Brand deleted'});

  if (!state) return <Text c="dimmed">Loading brands…</Text>;
  return (
    <Stack>
      <Paper withBorder p="md">
        <Group justify="space-between" align="flex-start">
          <div>
            <Title order={5}>Brand</Title>
            <Text size="sm" c="dimmed" maw={640}>
              Give each customer or project its own name, logo and colours. The active brand is used across the app, the SteerCo deck and the weekly digest.
            </Text>
          </div>
          <Button leftSection={<IconPlus size={16} />} disabled={!can.manager} onClick={() => setEditing(blankTheme())}>
            New brand
          </Button>
        </Group>
        <SimpleGrid cols={{base: 1, sm: 2, lg: 3}} mt="md">
          {state.themes.map((t) => (
            <ThemeCard
              key={t.id}
              theme={t}
              active={t.id === state.active_id}
              isDefault={t.id === state.default_id}
              canEdit={can.manager}
              busy={activate.isPending || remove.isPending}
              onUse={() => activate.mutate(t.id)}
              onEdit={() => setEditing(t)}
              onDuplicate={() => setEditing({...t, id: NEW_THEME_ID, name: `${t.name} copy`, builtin: false})}
              onDelete={() => remove.mutate(t.id)}
            />
          ))}
        </SimpleGrid>
      </Paper>
      {editing && (
        <BrandEditor
          initial={editing}
          onClose={() => {
            setEditing(null);
            brand.setPreview(null);
          }}
          onTryOnApp={(draft) => {
            brand.setPreview(draft);
            setEditing(null);
            navigate('/');
          }}
        />
      )}
    </Stack>
  );
}

function Swatches({colors, size = 18}: {colors: BrandColors; size?: number}) {
  return (
    <Group gap={6}>
      {(['primary', 'accent', 'neutral'] as const).map((k) => (
        <Tooltip key={k} label={`${k[0]!.toUpperCase() + k.slice(1)} ${colors[k]}`}>
          <ColorSwatch color={colors[k]} size={size} />
        </Tooltip>
      ))}
    </Group>
  );
}

function ThemeCard(props: {theme: BrandTheme; active: boolean; isDefault: boolean; canEdit: boolean; busy: boolean; onUse: () => void; onEdit: () => void; onDuplicate: () => void; onDelete: () => void}) {
  const {theme: t, active} = props;
  return (
    <Paper withBorder p="sm" radius="md" className="brand-card" data-active={active || undefined} data-testid={`brand-card-${t.id}`}>
      <div className="brand-card-logo">
        <BrandLogo theme={t} height={26} />
      </div>
      <Group justify="space-between" mt="sm" wrap="nowrap" align="flex-start">
        <div style={{minWidth: 0}}>
          <Text fw={650} truncate>
            {t.name}
          </Text>
          <Text size="xs" c="dimmed" truncate>
            {t.subtitle || t.app_title}
          </Text>
        </div>
        <Swatches colors={t.colors} />
      </Group>
      <Group gap={6} mt="xs">
        {active && (
          <Badge size="sm" color="brand" leftSection={<IconCheck size={11} />}>
            Active
          </Badge>
        )}
        {props.isDefault && (
          <Badge size="sm" variant="light" color="gray">
            Default
          </Badge>
        )}
        {t.builtin && (
          <Badge size="sm" variant="outline" color="gray">
            Built-in
          </Badge>
        )}
        {t.powered_by && (
          <Text size="xs" c="dimmed">
            Powered by {t.powered_by.name}
          </Text>
        )}
      </Group>
      <Group gap="xs" mt="sm" justify="space-between">
        <Button size="xs" variant={active ? 'default' : 'filled'} disabled={active || !props.canEdit} loading={props.busy && !active} onClick={props.onUse}>
          {active ? 'In use' : 'Use this brand'}
        </Button>
        <Group gap={4}>
          {!t.builtin && (
            <Tooltip label="Edit">
              <ActionIcon variant="subtle" color="gray" disabled={!props.canEdit} onClick={props.onEdit} aria-label={`Edit ${t.name}`}>
                <IconPencil size={16} />
              </ActionIcon>
            </Tooltip>
          )}
          <Menu position="bottom-end" withinPortal>
            <Menu.Target>
              <ActionIcon variant="subtle" color="gray" disabled={!props.canEdit} aria-label={`More for ${t.name}`}>
                <IconDots size={16} />
              </ActionIcon>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item leftSection={<IconCopy size={14} />} onClick={props.onDuplicate}>
                Duplicate to edit
              </Menu.Item>
              {!t.builtin && (
                <Menu.Item leftSection={<IconTrash size={14} />} color="red" onClick={props.onDelete}>
                  Delete
                </Menu.Item>
              )}
            </Menu.Dropdown>
          </Menu>
        </Group>
      </Group>
    </Paper>
  );
}

const ROLE_HELP: Record<keyof BrandColors, string> = {
  primary: 'Buttons, links, active navigation and the banner',
  accent: 'AI features: Monjez, AI badges and briefs',
  neutral: 'Deep tone for the banner and dark mode',
};

function BrandEditor({initial, onClose, onTryOnApp}: {initial: BrandTheme; onClose: () => void; onTryOnApp: (draft: BrandTheme) => void}) {
  const isNew = initial.id === NEW_THEME_ID;
  const [draft, setDraft] = useState<BrandTheme>(initial);
  const [website, setWebsite] = useState(initial.website ?? '');
  const [siteColors, setSiteColors] = useState<DetectedColor[]>([]);
  const [logoColors, setLogoColors] = useState<DetectedColor[]>([]);
  const [detectError, setDetectError] = useState<string | null>(null);
  const [detecting, setDetecting] = useState(false);
  const [colorsTouched, setColorsTouched] = useState(!isNew);
  const [partnerMode, setPartnerMode] = useState<'none' | 'cloudera' | 'other'>(!initial.powered_by ? 'none' : initial.powered_by.name === 'Cloudera' ? 'cloudera' : 'other');
  const fullScreen = useMediaQuery('(max-width: 48em)');

  const detected = useMemo(() => mergeDetected(logoColors, siteColors), [logoColors, siteColors]);
  const suggestions = useMemo(() => suggestPalettes(detected), [detected]);
  const set = (patch: Partial<BrandTheme>) => setDraft((d) => ({...d, ...patch}));
  const setColor = (k: keyof BrandColors, v: string) => {
    setColorsTouched(true);
    setDraft((d) => ({...d, colors: {...d.colors, [k]: v.toUpperCase()}}));
  };
  const applySuggestion = (s: PaletteSuggestion) => setDraft((d) => ({...d, colors: {...s.colors}}));

  // Until colours are edited by hand, follow the best suggestion as new colours are detected.
  useEffect(() => {
    if (!colorsTouched && suggestions[0]) applySuggestion(suggestions[0]);
  }, [suggestions, colorsTouched]);

  async function readLogo(src: string) {
    try {
      setLogoColors(await colorsFromImage(src));
    } catch (e) {
      notifyError(e);
    }
  }

  async function detect() {
    if (!website.trim()) return;
    setDetecting(true);
    setDetectError(null);
    try {
      const r = await post<ExtractResult>('/api/branding/extract', {url: website.trim()});
      setSiteColors(r.colors.filter((c) => !c.grey || hsl(c.hex)[2] < 0.24).filter((c) => c.hex !== '#000000'));
      setDraft((d) => ({...d, name: d.name || r.name, website: r.url, logo: d.logo || r.logo}));
      if (r.logo && !draft.logo) await readLogo(r.logo);
      if (!r.colors.length && !r.logo) setDetectError('The website did not show any colours we could read. Upload the logo instead.');
    } catch (e) {
      setDetectError(e instanceof Error ? e.message : String(e));
    } finally {
      setDetecting(false);
    }
  }

  async function uploadLogo(file: File | null, which: 'logo' | 'logo_dark' | 'partner') {
    if (!file) return;
    try {
      const url = await readImageFile(file);
      if (which === 'partner') set({powered_by: {name: draft.powered_by?.name || '', logo: url}});
      else set({[which]: url} as Partial<BrandTheme>);
      if (which === 'logo') await readLogo(url);
    } catch (e) {
      notifyError(e);
    }
  }

  const valid = draft.name.trim() && draft.app_title.trim() && Object.values(draft.colors).every(isHex) && (!draft.powered_by || draft.powered_by.name.trim());
  const save = useAction(
    (activate: boolean) => {
      const body = payload(draft);
      return isNew ? post<BrandState>(`/api/branding/themes?activate=${activate}`, body) : put<BrandState>(`/api/branding/themes/${encodeURIComponent(draft.id)}?activate=${activate}`, body);
    },
    {ok: 'Brand saved', onDone: onClose},
  );

  return (
    <Modal opened onClose={onClose} title={<Text fw={650}>{isNew ? 'New brand' : `Edit ${initial.name}`}</Text>} size="min(1240px, 96vw)" fullScreen={fullScreen} padding="lg">
      <Grid gutter="xl">
        <Grid.Col span={{base: 12, md: 6}}>
          <Stack gap="lg">
            <section>
              <Text className="brand-step">1 · Start from the company</Text>
              <Text size="sm" c="dimmed" mb="xs">
                Paste the website to pick up its colours and logo, or upload the logo. A logo upload works without internet access.
              </Text>
              <Group align="flex-end" gap="xs" wrap="nowrap">
                <TextInput
                  style={{flex: 1}}
                  label="Company website"
                  placeholder="www.example.com"
                  value={website}
                  onChange={(e) => setWebsite(e.currentTarget.value)}
                  onKeyDown={(e) => e.key === 'Enter' && void detect()}
                  data-testid="brand-website"
                />
                <Button leftSection={<IconWorldSearch size={16} />} loading={detecting} disabled={!website.trim()} onClick={() => void detect()}>
                  Detect
                </Button>
              </Group>
              <Group gap="xs" mt="xs">
                <FileButton onChange={(f) => void uploadLogo(f, 'logo')} accept="image/png,image/jpeg,image/webp,image/gif,image/svg+xml">
                  {(p) => (
                    <Button {...p} variant="default" leftSection={<IconPhoto size={16} />} data-testid="brand-logo-upload">
                      {draft.logo ? 'Replace logo' : 'Upload logo'}
                    </Button>
                  )}
                </FileButton>
                {draft.logo && (
                  <Button variant="subtle" color="gray" leftSection={<IconX size={14} />} onClick={() => set({logo: null})}>
                    Remove logo
                  </Button>
                )}
              </Group>
              {detectError && (
                <Alert color="yellow" mt="sm" title="Could not read the website">
                  {detectError}
                </Alert>
              )}
              {detected.length > 0 && (
                <>
                  <Text size="xs" fw={600} c="dimmed" mt="md" mb={6}>
                    COLOURS FOUND · click one to use it
                  </Text>
                  <Group gap={6}>
                    {detected.slice(0, 14).map((c) => (
                      <Menu key={c.hex} withinPortal position="bottom-start">
                        <Menu.Target>
                          <Tooltip label={`${c.hex} · from ${c.sources.join(', ')}`}>
                            <UnstyledButton aria-label={`Use ${c.hex}`}>
                              <ColorSwatch color={c.hex} size={26} />
                            </UnstyledButton>
                          </Tooltip>
                        </Menu.Target>
                        <Menu.Dropdown>
                          <Menu.Label>{c.hex}</Menu.Label>
                          {(['primary', 'accent', 'neutral'] as const).map((k) => (
                            <Menu.Item key={k} onClick={() => setColor(k, c.hex)}>
                              Use as {k}
                            </Menu.Item>
                          ))}
                        </Menu.Dropdown>
                      </Menu>
                    ))}
                  </Group>
                </>
              )}
              {suggestions.length > 0 && (
                <>
                  <Text size="xs" fw={600} c="dimmed" mt="md" mb={6}>
                    SUGGESTED PALETTES
                  </Text>
                  <SimpleGrid cols={{base: 1, xs: 3}} spacing="xs">
                    {suggestions.map((s) => {
                      const on = s.colors.primary === draft.colors.primary && s.colors.accent === draft.colors.accent && s.colors.neutral === draft.colors.neutral;
                      return (
                        <UnstyledButton key={s.label} className="brand-suggestion" data-on={on || undefined} onClick={() => applySuggestion(s)}>
                          <div className="brand-suggestion-bar">
                            <span style={{background: s.colors.neutral}} />
                            <span style={{background: s.colors.primary, flex: 3}} />
                            <span style={{background: s.colors.accent}} />
                          </div>
                          <Group justify="space-between" mt={6}>
                            <Text size="xs" fw={600}>
                              {s.label}
                            </Text>
                            {on && <IconCheck size={14} />}
                          </Group>
                        </UnstyledButton>
                      );
                    })}
                  </SimpleGrid>
                </>
              )}
            </section>

            <section>
              <Text className="brand-step">2 · Colours</Text>
              <Stack gap="xs">
                {(['primary', 'accent', 'neutral'] as const).map((k) => (
                  <ColorInput
                    key={k}
                    label={k[0]!.toUpperCase() + k.slice(1)}
                    description={ROLE_HELP[k]}
                    value={draft.colors[k]}
                    onChange={(v) => isHex(v) && setColor(k, v)}
                    format="hex"
                    swatches={detected.slice(0, 10).map((c) => c.hex)}
                    swatchesPerRow={10}
                    withEyeDropper={false}
                    data-testid={`brand-color-${k}`}
                  />
                ))}
              </Stack>
            </section>

            <section>
              <Text className="brand-step">3 · Name and partner</Text>
              <SimpleGrid cols={{base: 1, sm: 2}} spacing="xs">
                <TextInput label="Company name" required value={draft.name} onChange={(e) => set({name: e.currentTarget.value})} data-testid="brand-name" />
                <TextInput label="App title" required value={draft.app_title} onChange={(e) => set({app_title: e.currentTarget.value})} />
              </SimpleGrid>
              <TextInput mt="xs" label="Subtitle" placeholder="Team or programme, e.g. Data & AI COE" value={draft.subtitle} onChange={(e) => set({subtitle: e.currentTarget.value})} />
              <Group mt="xs" gap="xs" align="center">
                <Text size="sm">Logo for dark mode</Text>
                <FileButton onChange={(f) => void uploadLogo(f, 'logo_dark')} accept="image/png,image/jpeg,image/webp,image/gif,image/svg+xml">
                  {(p) => (
                    <Button {...p} size="compact-sm" variant="default">
                      {draft.logo_dark ? 'Replace' : 'Upload (optional)'}
                    </Button>
                  )}
                </FileButton>
                {draft.logo_dark && (
                  <Button size="compact-sm" variant="subtle" color="gray" onClick={() => set({logo_dark: null})}>
                    Remove
                  </Button>
                )}
              </Group>
              <Text size="sm" fw={500} mt="sm" mb={4}>
                “Powered by” partner
              </Text>
              <SegmentedControl
                value={partnerMode}
                onChange={(v) => {
                  const mode = v as typeof partnerMode;
                  setPartnerMode(mode);
                  set({powered_by: mode === 'none' ? null : mode === 'cloudera' ? CLOUDERA_PARTNER : {name: '', logo: null}});
                }}
                data={[
                  {value: 'none', label: 'None'},
                  {value: 'cloudera', label: 'Cloudera'},
                  {value: 'other', label: 'Other'},
                ]}
              />
              {partnerMode === 'other' && (
                <Group mt="xs" align="flex-end" gap="xs">
                  <TextInput label="Partner name" value={draft.powered_by?.name ?? ''} onChange={(e) => set({powered_by: {name: e.currentTarget.value, logo: draft.powered_by?.logo ?? null}})} />
                  <FileButton onChange={(f) => void uploadLogo(f, 'partner')} accept="image/png,image/jpeg,image/webp,image/gif,image/svg+xml">
                    {(p) => (
                      <Button {...p} variant="default">
                        {draft.powered_by?.logo ? 'Replace partner logo' : 'Partner logo'}
                      </Button>
                    )}
                  </FileButton>
                </Group>
              )}
            </section>
          </Stack>
        </Grid.Col>

        <Grid.Col span={{base: 12, md: 6}}>
          <Stack gap="sm" className="brand-preview-col">
            <Text className="brand-step">Live preview</Text>
            <BrandPreview theme={draft} mode="light" />
            <BrandPreview theme={draft} mode="dark" />
            <ContrastTable colors={draft.colors} />
          </Stack>
        </Grid.Col>
      </Grid>
      <Divider my="md" />
      <Group justify="space-between">
        <Button variant="default" leftSection={<IconEye size={16} />} disabled={!valid} onClick={() => onTryOnApp({...draft, name: draft.name.trim()})}>
          Try it on the app
        </Button>
        <Group gap="xs">
          <Button variant="subtle" color="gray" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="default" disabled={!valid} loading={save.isPending && save.variables === false} onClick={() => save.mutate(false)}>
            Save
          </Button>
          <Button disabled={!valid} loading={save.isPending && save.variables === true} onClick={() => save.mutate(true)} data-testid="brand-save-use">
            Save and use
          </Button>
        </Group>
      </Group>
    </Modal>
  );
}

/** A small, faithful sketch of the Today page in one colour scheme, painted with the draft's tokens only. */
export function BrandPreview({theme, mode}: {theme: BrandTheme; mode: 'light' | 'dark'}) {
  const tokens = useMemo(() => brandTokens(theme.colors), [theme.colors]);
  const vars = (mode === 'light' ? tokens.light : tokens.dark) as CSSProperties;
  const logo = mode === 'dark' && theme.logo_dark ? {...theme, logo: theme.logo_dark, logo_dark: null} : {...theme, logo_dark: null};
  return (
    <div className="bp" data-mode={mode} style={vars} aria-label={`${mode} mode preview`}>
      <div className="bp-header">
        <BrandLogo theme={logo} height={18} />
        <div className="bp-title">
          <b>{theme.app_title || 'App title'}</b>
          {theme.subtitle && <span>{theme.subtitle}</span>}
        </div>
        {theme.powered_by && (
          <div className="bp-powered">
            <span>Powered by</span>
            {theme.powered_by.logo ? <img src={theme.powered_by.logo} alt={theme.powered_by.name} /> : <b>{theme.powered_by.name}</b>}
          </div>
        )}
      </div>
      <div className="bp-body">
        <div className="bp-nav">
          <span className="bp-nav-item" data-active>
            Today
          </span>
          <span className="bp-nav-item">Portfolio</span>
          <span className="bp-nav-item">Platform</span>
          <span className="bp-nav-item">
            SteerCo <i>New</i>
          </span>
        </div>
        <div className="bp-main">
          <div className="bp-hero">
            <small>TODAY · PORTFOLIO HEALTH</small>
            <strong>Good morning. 3 items need you.</strong>
            <span className="bp-brief">
              <IconSparkles size={11} /> AI brief ready
            </span>
          </div>
          <div className="bp-tiles">
            <div>
              <b>12</b>
              <span>Active</span>
            </div>
            <div>
              <b>3</b>
              <span>At risk</span>
            </div>
            <div>
              <b>86%</b>
              <span>On time</span>
            </div>
          </div>
          <div className="bp-actions">
            <span className="bp-btn">Primary action</span>
            <span className="bp-btn bp-btn--light">Secondary</span>
            <span className="bp-link">View details</span>
            <span className="bp-ai">AI</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function ContrastTable({colors}: {colors: BrandColors}) {
  const checks = useMemo(() => brandTokens(colors).checks, [colors]);
  return (
    <Paper withBorder p="xs" radius="md">
      <Text size="xs" fw={600} c="dimmed" mb={4}>
        READABILITY CHECK (WCAG AA, 4.5:1)
      </Text>
      <Table verticalSpacing={4} fz="xs">
        <Table.Tbody>
          {checks.map((c) => {
            const ok = c.ratio >= c.min;
            return (
              <Table.Tr key={c.label}>
                <Table.Td>
                  <span className="bp-sample" style={{color: c.fg, background: c.bg}}>
                    Aa
                  </span>
                </Table.Td>
                <Table.Td>{c.label}</Table.Td>
                <Table.Td ta="right" ff="monospace">
                  {c.ratio.toFixed(1)}:1
                </Table.Td>
                <Table.Td ta="right">
                  {ok ? (
                    <Badge size="xs" color="teal" variant="light">
                      Pass
                    </Badge>
                  ) : c.adjusted ? (
                    <Tooltip label={`The app uses ${c.adjusted} here so text stays readable`}>
                      <Badge size="xs" color="yellow" variant="light" leftSection={<span className="bp-dot" style={{background: c.adjusted}} />}>
                        Auto-fixed
                      </Badge>
                    </Tooltip>
                  ) : (
                    <Badge size="xs" color="red" variant="light">
                      Low
                    </Badge>
                  )}
                </Table.Td>
              </Table.Tr>
            );
          })}
        </Table.Tbody>
      </Table>
    </Paper>
  );
}

/** Shown across the app while a draft brand is being tried. */
export function BrandPreviewBar() {
  const brand = useBrand();
  const navigate = useNavigate();
  if (!brand.previewing) return null;
  return (
    <div className="brand-preview-bar" role="status">
      <Text size="sm" fw={600} truncate>
        Previewing {brand.theme.name || 'new brand'}
      </Text>
      <Button size="compact-sm" onClick={() => navigate('/settings?tab=brand&edit=1')}>
        Back to editing
      </Button>
      <Button size="compact-sm" variant="default" onClick={() => brand.setPreview(null)}>
        Stop preview
      </Button>
    </div>
  );
}
