import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import {
  AlertCircle, ArrowRight, Boxes, CircleGauge, CloudCog, GitBranch, HeartPulse, ListChecks, RefreshCw, Workflow
} from 'lucide-react';
import TrendChart from '@/components/TrendChart';
import { Button, Card, PageHeader, SectionHeader, StatCard, StatusBadge, Tag } from '@/components/ui';
import { useTaskHub } from '@/context/TaskHubContext';
import { shortTime } from '@/lib/utils';

export default function OverviewPage() {
  const { tasks, runs, assets, alerts, adapters, successTrend, refresh } = useTaskHub();
  const { t, i18n } = useTranslation();
  const running = runs.filter((run) => run.status === 'RUNNING').length;
  const waiting = runs.filter((run) => run.status === 'WAITING');
  const today = new Date();
  const isToday = (value?: string) => {
    if (!value) return false;
    const date = new Date(value);
    return date.getFullYear() === today.getFullYear() && date.getMonth() === today.getMonth() && date.getDate() === today.getDate();
  };
  const failed = runs.filter((run) => run.status === 'FAILED' && isToday(run.finishedAt))
    .sort((left, right) => (right.finishedAt ?? '').localeCompare(left.finishedAt ?? ''));
  const freshness = assets.reduce<Record<string, number>>((result, asset) => ({ ...result, [asset.readiness]: (result[asset.readiness] ?? 0) + 1 }), {});
  const todayTrend = successTrend[successTrend.length - 1];
  const freshRate = assets.length > 0 ? Math.round((freshness.FRESH ?? 0) / assets.length * 100) : 0;
  const readinessItems = [
    { key: 'FRESH', label: '新鲜', count: freshness.FRESH ?? 0, color: '#10b981' },
    { key: 'STALE', label: '过期', count: freshness.STALE ?? 0, color: '#f59e0b' },
    { key: 'FAILED', label: '失败', count: freshness.FAILED ?? 0, color: '#f43f5e' },
    { key: 'UNKNOWN', label: '未知', count: freshness.UNKNOWN ?? 0, color: '#cbd5e1' }
  ];
  let gradientOffset = 0;
  const readinessGradient = assets.length === 0 ? '#e2e8f0 0 100%' : readinessItems.map((item) => {
    const start = gradientOffset;
    gradientOffset += item.count / assets.length * 100;
    return `${item.color} ${start}% ${gradientOffset}%`;
  }).join(', ');
  const currentDate = new Intl.DateTimeFormat(i18n.language, { dateStyle: 'long' }).format(today);

  return (
    <div className="page-container">
      <PageHeader title={t('任务运行概览')} description={t('{{date}} · 跨采集、物化、Pipeline、快照与质量任务的统一运行视图', { date: currentDate })}
        actions={<><Button variant="outline" size="sm" onClick={() => void refresh()}><RefreshCw className="h-3.5 w-3.5" />{t('刷新')}</Button><Link to="/tasks" className="inline-flex"><Button size="sm"><ListChecks className="h-3.5 w-3.5" />{t('管理任务')}</Button></Link></>} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={<HeartPulse className="h-5 w-5" />} label={t('今日成功率')} value={todayTrend?.runs ? `${todayTrend.rate}%` : '—'} detail={t('{{count}} 次已收口运行', { count: todayTrend?.runs ?? 0 })} tone="green" />
        <StatCard icon={<Workflow className="h-5 w-5" />} label={t('活跃运行实例')} value={running + waiting.length} detail={t('{{running}} 运行中 · {{waiting}} 等待依赖', { running, waiting: waiting.length })} tone="blue" />
        <StatCard icon={<AlertCircle className="h-5 w-5" />} label={t('今日失败')} value={failed.length} detail={t('按今日完成时间统计')} tone="rose" />
        <StatCard icon={<Boxes className="h-5 w-5" />} label={t('资产就绪')} value={`${freshness.FRESH ?? 0}/${assets.length}`} detail={t('{{stale}} 过期 · {{unknown}} 未知', { stale: freshness.STALE ?? 0, unknown: freshness.UNKNOWN ?? 0 })} tone="violet" />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(320px,1fr)]">
        <Card>
          <SectionHeader title={t('成功率趋势')} description={t('近 7 日已收口运行实例 · 不含 streaming 活跃度')} action={<Link to="/runs" className="flex items-center gap-1 text-xs font-medium text-primary hover:underline">{t('运行台账')}<ArrowRight className="h-3 w-3" /></Link>} />
          <div className="px-4 pb-2 pt-3"><TrendChart data={successTrend} /></div>
        </Card>
        <Card>
          <SectionHeader title={t('资产就绪度')} description={t('按 TARGET 构建任务最新应完成实例计算')} action={<CircleGauge className="h-4 w-4 text-muted-foreground" />} />
          <div className="flex items-center gap-6 p-5">
            <div className="relative h-32 w-32 shrink-0 rounded-full" style={{ background: `conic-gradient(${readinessGradient})` }}>
              <div className="absolute inset-[13px] flex flex-col items-center justify-center rounded-full bg-white"><span className="text-2xl font-bold">{assets.length > 0 ? `${freshRate}%` : '—'}</span><span className="text-[10px] text-muted-foreground">{t('整体新鲜')}</span></div>
            </div>
            <div className="flex-1 space-y-3 text-xs">
              {readinessItems.map((item) => (
                <div key={item.key} className="flex items-center gap-2"><i className="h-2 w-2 rounded-full" style={{ backgroundColor: item.color }} /><span className="text-slate-600">{t(item.label)}</span><span className="ml-auto font-semibold">{item.count}</span></div>
              ))}
              <Link to="/assets" className="block pt-1 text-primary hover:underline">{t('查看资产构建卡片 →')}</Link>
            </div>
          </div>
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <Card className="xl:col-span-1">
          <SectionHeader title={t('依赖等待')} description={t('需要关注的逻辑实例')} action={<Tag tone="violet">{t('{{count}} 等待', { count: waiting.length })}</Tag>} />
          <div className="divide-y divide-border/70">
            {waiting.slice(0, 5).map((run) => {
              const task = tasks.find((item) => item.id === run.taskId);
              return <div key={run.id} className="p-4"><div className="flex items-center justify-between gap-2"><Link to={`/tasks/${run.taskId}`} className="text-sm font-medium hover:text-primary">{task?.name}</Link><StatusBadge status={run.status} /></div><p className="mt-2 text-xs leading-relaxed text-muted-foreground">{run.error}</p><div className="mt-3 flex items-center gap-2 text-[11px] text-violet-600"><GitBranch className="h-3.5 w-3.5" />{run.dependencies[0]?.taskName}<span className="ml-auto">{run.processDate} · attempt {run.attempt}</span></div></div>;
            })}
            {waiting.length === 0 && <div className="p-8 text-center text-xs text-muted-foreground">{t('当前没有依赖等待')}</div>}
          </div>
        </Card>

        <Card className="xl:col-span-1">
          <SectionHeader title={t('最近失败')} description={t('今日失败，按完成时间倒序')} action={<Link to="/runs" className="text-xs text-primary">{t('全部')}</Link>} />
          <div className="divide-y divide-border/70">
            {failed.slice(0, 5).map((run) => {
              const task = tasks.find((item) => item.id === run.taskId);
              return <div key={run.id} className="p-4"><div className="flex items-center justify-between gap-2"><span className="text-sm font-medium">{task?.name}</span><StatusBadge status={run.status} /></div><p className="mt-2 line-clamp-2 text-xs leading-relaxed text-rose-600">{run.error}</p><div className="mt-2 text-[11px] text-muted-foreground">{run.processDate} · attempt {run.attempt} · {shortTime(run.finishedAt)}</div></div>;
            })}
            {failed.length === 0 && <div className="p-8 text-center text-xs text-muted-foreground">{t('今日没有失败运行')}</div>}
          </div>
        </Card>

        <Card className="xl:col-span-1">
          <SectionHeader title={t('最近告警')} description={t('持久化告警事件')} action={<Tag tone="amber">{t('{{count}} 条', { count: alerts.length })}</Tag>} />
          <div className="divide-y divide-border/70">
            {alerts.slice(0, 5).map((alert) => <div key={alert.id} className="flex gap-3 p-4"><div className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${alert.level === 'critical' ? 'bg-rose-50 text-rose-600' : alert.level === 'warning' ? 'bg-amber-50 text-amber-600' : 'bg-blue-50 text-blue-600'}`}>{alert.level === 'info' ? <CloudCog className="h-4 w-4" /> : <AlertCircle className="h-4 w-4" />}</div><div className="min-w-0"><div className="text-xs font-medium">{alert.title}</div><p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-muted-foreground">{alert.detail}</p><div className="mt-1.5 text-[10px] text-slate-400">{shortTime(alert.createdAt)} · {alert.status}</div></div></div>)}
            {alerts.length === 0 && <div className="p-8 text-center text-xs text-muted-foreground">{t('暂无告警')}</div>}
          </div>
        </Card>
      </div>

      <Card>
        <SectionHeader title={t('平台与适配器')} description={t('同步游标、引擎连接和投影能力')} action={<Tag>{t('{{count}} 个适配器', { count: adapters.length })}</Tag>} />
        <div className="grid divide-y divide-border/70 md:grid-cols-2 md:divide-y-0 xl:grid-cols-4 xl:divide-x">
          {adapters.map((adapter) => <div key={adapter.id} className="p-4"><div className="flex items-center justify-between"><span className="text-sm font-medium">{adapter.name}</span><span className={`h-2 w-2 rounded-full ${adapter.state === 'HEALTHY' ? 'bg-emerald-500' : 'bg-amber-500'}`} /></div><div className="mt-1 text-[11px] text-muted-foreground">{adapter.engine}</div><div className="mt-3 flex items-center justify-between text-[11px]"><span className="text-slate-500">{t('{{count}} 个任务', { count: adapter.taskCount })}</span><span className={adapter.state === 'HEALTHY' ? 'text-emerald-600' : 'text-amber-600'}>{adapter.lastSyncAt ? t('同步于 {{time}}', { time: shortTime(adapter.lastSyncAt) }) : adapter.state}</span></div></div>)}
        </div>
      </Card>
    </div>
  );
}
