import {Text} from '@mantine/core';
import {useEffect, useRef} from 'react';
import {Link} from 'react-router-dom';
import {LiveSpark, StatusChip} from './LiveBits';
import {LIVE_LABEL, useLiveSummary} from './live';

function Heartbeat() {
  const ref = useRef<SVGPathElement>(null);
  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    let raf = 0;
    const draw = () => {
      const off = reduce ? 0 : (performance.now() / 40) % 80;
      let d = 'M0,36';
      for (let i = 0; i < 7; i++) {
        const b = i * 80 - off;
        d += ` L${b + 30},36 L${b + 36},27 L${b + 42},52 L${b + 48},10 L${b + 54},40 L${b + 60},36`;
      }
      ref.current?.setAttribute('d', `${d} L400,36`);
      if (!reduce) raf = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(raf);
  }, []);
  return (
    <svg className="lv-ecg" viewBox="0 0 400 64" preserveAspectRatio="none" aria-hidden="true">
      <path ref={ref} fill="none" stroke="#6fe3b4" strokeWidth={2.2} strokeLinejoin="round" />
    </svg>
  );
}

/** Today: added below the hero. Renders nothing when the add-on is off or no use case has links. */
export function LiveNowCard() {
  const {data} = useLiveSummary();
  if (!data || !data.cases.length) return null;
  const t = data.totals;
  return (
    <section className="lv-now" aria-label="Live now">
      <div>
        <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8}}>
          <Text fw={700} size="lg">
            Live now
          </Text>
          <Text size="xs" className="lv-muted">
            {data.mode === 'demo' ? 'Demo pipelines · ' : ''}updates every 30 s
          </Text>
        </div>
        <Heartbeat />
        <div className="lv-now-stats">
          <div>
            <b>{t.cases}</b>
            <Text size="xs" className="lv-muted">
              use cases live
            </Text>
          </div>
          <div>
            <b>{t.assets}</b>
            <Text size="xs" className="lv-muted">
              assets watched
            </Text>
          </div>
          <div>
            <b style={{color: '#ffc46b'}}>{t.warn}</b>
            <Text size="xs" className="lv-muted">
              degraded
            </Text>
          </div>
          <div>
            <b style={{color: '#ff8a95'}}>{t.fail}</b>
            <Text size="xs" className="lv-muted">
              failing
            </Text>
          </div>
        </div>
      </div>
      <div>
        {data.cases.map((c) => (
          <Link key={c.id} to={`/use-cases/${c.id}?tab=live`} className="lv-now-row">
            <div style={{minWidth: 0}}>
              <Text fw={600} size="sm" truncate>
                {c.name}
              </Text>
              <Text size="xs" className="lv-muted" truncate>
                {c.stage} · {c.headline}
              </Text>
            </div>
            <LiveSpark values={c.spark} status={c.status} width={110} height={28} />
            <StatusChip status={c.status} label={LIVE_LABEL[c.status]} />
          </Link>
        ))}
      </div>
    </section>
  );
}
