import { useEffect, useMemo, useState } from 'react'
import type { LucideIcon } from 'lucide-react'
import {
  AlertTriangle, ArrowDown, ArrowUp, Bot, CheckCircle2, Clock3, ExternalLink,
  Flame, Image as ImageIcon, Lightbulb, LoaderCircle, RefreshCw, Search, Sparkles,
  Target, TrendingUp, Users, X,
} from 'lucide-react'
import {
  getHotboard, getHotboardTopic, getHotspotAIAnalysis, getHotspotAITask,
  getHotspotTask, startHotspotAIAnalysis, startHotspotAnalysis,
} from './api'
import Sidebar from './Sidebar'
import IdeaModal from './IdeaModal'
import type {
  AIContentIdea, HotboardResponse, HotboardTopic, HotboardTopicDetail, HotspotAIResponse,
  HotspotAITask, HotspotNote, HotspotTask, HotTrend, TrendStatus,
} from './types'

const terminal = ['DONE', 'FAILED', 'PAUSED_AUTH_REQUIRED']
const aiTerminal = ['DONE', 'FAILED']
const FILTER_CATEGORIES = ['全部', 'AI科技', '职场', '校园教育', '美食', '旅行', '美妆', '穿搭', '情感', '生活方式', '摄影', '宠物', '其他']
const statusMeta: Record<TrendStatus, { label: string; className: string }> = {
  new: { label: '🆕 新上榜', className: 'bg-blue-50 text-blue-600' },
  fast_rising: { label: '🚀 快速上升', className: 'bg-red-50 text-red-600' },
  rising: { label: '↗ 正在上升', className: 'bg-red-50 text-red-600' },
  stable: { label: '→ 热度稳定', className: 'bg-stone-100 text-stone-500' },
  falling: { label: '↘ 热度回落', className: 'bg-slate-100 text-slate-500' },
}

function fmt(value: number | null | undefined) {
  if (value === null || value === undefined) return '--'
  return new Intl.NumberFormat('zh-CN', { notation: 'compact', maximumFractionDigits: 1 }).format(value)
}

function time(value: string | null | undefined, timeOnly = false) {
  if (!value) return '--'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.valueOf())) return value
  return new Intl.DateTimeFormat('zh-CN', timeOnly ? { hour: '2-digit', minute: '2-digit' } : { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(parsed)
}

function signed(value: number | null, suffix = '') {
  if (value === null) return '--'
  return `${value > 0 ? '+' : ''}${value}${suffix}`
}

function NoteCover({ src, alt, className }: { src?: string | null; alt: string; className: string }) {
  const [failed, setFailed] = useState(false)
  return !src || failed ? <div className={`${className} grid place-items-center bg-stone-100 text-stone-300`}><ImageIcon size={21}/></div> : <img src={src} alt={alt} className={`${className} object-cover`} referrerPolicy="no-referrer" onError={() => setFailed(true)}/>
}

function TrendStatusTag({ status }: { status: TrendStatus }) {
  const meta = statusMeta[status]
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-[10px] font-semibold ${meta.className}`}>{meta.label}</span>
}

function RankDelta({ trend, compact = false }: { trend: HotTrend; compact?: boolean }) {
  if (trend.snapshot_count <= 1) return <span className="text-[11px] text-stone-400">趋势积累中</span>
  const change = trend.rank_change
  return <div className={compact ? 'text-xs' : 'space-y-1'}>
    <div className={`flex items-center gap-1 font-semibold ${change && change > 0 ? 'text-brand' : change && change < 0 ? 'text-slate-500' : 'text-stone-500'}`}>
      {change && change > 0 ? <ArrowUp size={12}/> : change && change < 0 ? <ArrowDown size={12}/> : <span>→</span>}
      {change === null ? '--' : change === 0 ? '排名持平' : `${Math.abs(change)} 位`}
    </div>
    {!compact && trend.hot_change_percent !== null && <div className="text-[10px] text-stone-400">较上期 {signed(trend.hot_change_percent, '%')}</div>}
    {!compact && trend.one_hour_change_percent !== null && <div className="text-[10px] text-stone-400">近 1 小时 {signed(trend.one_hour_change_percent, '%')}</div>}
  </div>
}

function Sparkline({ history }: { history: HotboardTopicDetail['history'] }) {
  const values = [...history].reverse().map(item => item.hot_value_numeric).filter((value): value is number => value !== null)
  if (values.length < 3) return null
  const min = Math.min(...values); const max = Math.max(...values); const spread = max - min || 1
  const points = values.map((value, index) => `${8 + index * (184 / Math.max(values.length - 1, 1))},${66 - ((value - min) / spread) * 50}`).join(' ')
  return <div className="mt-4 rounded-xl bg-stone-50 p-3"><div className="mb-2 text-[10px] text-stone-400">热度变化 · {values.length} 期真实快照</div><svg viewBox="0 0 200 76" className="h-20 w-full" role="img" aria-label="热点热度变化折线图"><line x1="8" y1="66" x2="192" y2="66" stroke="#e7e5e4"/><polyline points={points} fill="none" stroke="#e5484d" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/></svg></div>
}

function CollectionTaskStrip({ task }: { task: HotspotTask }) {
  const failed = task.status === 'FAILED' || task.status === 'PAUSED_AUTH_REQUIRED'
  return <div className={`rounded-2xl border p-4 ${failed ? 'border-amber-200 bg-amber-50' : 'border-red-100 bg-red-50/60'}`}><div className="flex items-center gap-3"><LoaderCircle className={terminal.includes(task.status) ? '' : 'animate-spin'} size={17}/><div className="min-w-0 flex-1"><div className="text-sm font-semibold">{task.message}</div><div className="mt-1 text-[11px] text-stone-500">{task.status} · {task.current}/{task.total}</div></div><b className="text-xs">{Math.round(task.progress * 100)}%</b></div>{!failed && <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-white"><div className="h-full rounded-full bg-brand" style={{ width: `${Math.max(3, task.progress * 100)}%` }}/></div>}{task.error && <p className="mt-2 text-xs text-amber-700">{task.error}</p>}</div>
}

function AITaskStrip({ task }: { task: HotspotAITask }) {
  return <div className={`rounded-2xl border p-4 ${task.status === 'FAILED' ? 'border-amber-200 bg-amber-50' : 'border-violet-200 bg-violet-50'}`}><div className="flex items-center gap-3"><Bot size={17} className="text-violet-600"/><div className="flex-1"><b className="text-sm">{task.message}</b><div className="mt-1 text-[10px] text-stone-500">{task.cached ? '使用缓存 · ' : ''}{task.status}</div></div>{!aiTerminal.includes(task.status) && <LoaderCircle size={16} className="animate-spin text-violet-600"/>}</div>{task.error && <p className="mt-2 text-xs text-amber-700">{task.error}</p>}</div>
}

type Tab = 'overview' | 'notes' | 'authors' | 'ideas'

function TrendOverview({ detail }: { detail: HotboardTopicDetail }) {
  const trend = detail.trend
  return <section className="card p-5"><div className="flex items-center justify-between"><h3 className="font-semibold">热点趋势</h3><TrendStatusTag status={trend.status}/></div>
    <div className="mt-4 grid grid-cols-3 gap-3"><div className="rounded-xl bg-stone-50 p-3"><div className="text-[10px] text-stone-400">排名变化</div><div className="mt-1 font-bold">#{trend.previous_rank ?? '--'} → #{trend.current_rank ?? '--'}</div><div className="mt-1 text-xs text-brand">{trend.rank_change === null ? '暂无上期' : signed(trend.rank_change, ' 位')}</div></div><div className="rounded-xl bg-stone-50 p-3"><div className="text-[10px] text-stone-400">热度变化</div><div className="mt-1 font-bold">{trend.previous_hot_value_raw || '--'} → {trend.current_hot_value_raw || '--'}</div><div className="mt-1 text-xs text-brand">{signed(trend.hot_change_percent, '%')}</div></div><div className="rounded-xl bg-stone-50 p-3"><div className="text-[10px] text-stone-400">真实快照</div><div className="mt-1 font-bold">{trend.snapshot_count} 期</div><div className="mt-1 text-xs text-stone-400">{trend.one_hour_change_percent === null ? '暂无 1h 对照' : `近 1h ${signed(trend.one_hour_change_percent, '%')}`}</div></div></div>
    <Sparkline history={detail.history}/>
  </section>
}

function AIResultView({ ai, onJoin }: { ai: HotspotAIResponse; onJoin: (idea: AIContentIdea) => void }) {
  const result = ai.analysis
  if (!result) return null
  const match = result.account_match
  const saturation = { low: '较低', medium: '中等', high: '较高' }[result.hotspot.saturation]
  return <div className="space-y-4">
    <section className="card p-5"><div className="flex items-center justify-between"><div><div className="eyebrow">AI CONTENT PATTERNS</div><h3 className="mt-1 font-semibold">热门内容规律</h3></div><span className="rounded-full bg-violet-50 px-3 py-1 text-[10px] text-violet-600">拥挤度 {saturation}</span></div><p className="mt-4 text-sm leading-7 text-stone-600">{result.hotspot.hotspot_summary}</p><AIList title="为什么有效" values={result.hotspot.why_it_is_working}/><AIList title="常见内容打法" values={result.hotspot.popular_content_patterns}/><AIList title="标题结构" values={result.hotspot.title_patterns}/><AIList title="开头 Hook" values={result.hotspot.hook_patterns}/><AIList title="样本中的机会" values={result.hotspot.opportunity_gaps}/></section>
    <section className="card p-5"><div className="flex items-center gap-2"><Target size={17} className="text-brand"/><h3 className="font-semibold">适合你的账号吗？</h3></div>{match ? <><div className="mt-4 flex items-end gap-3"><div className="text-4xl font-black text-brand">{match.account_match_score}</div><div className="pb-1 text-sm text-stone-400">/ 100 · AI 匹配评估</div></div><div className="mt-2 text-sm font-semibold">{{ low: '匹配度较低', medium: '有一定匹配', high: '较适合' }[match.match_level]}</div><AIList title="为什么" values={match.match_reasons}/><AIList title="需要注意" values={match.risks}/><div className="mt-4 rounded-xl bg-red-50 p-4 text-sm leading-6 text-red-700">{match.recommended_strategy}</div></> : <p className="mt-3 text-sm text-stone-500">本次没有可用账号数据，因此未生成账号匹配分。完成一次“账号自查”后可重新分析。</p>}</section>
    <section><div className="mb-3"><div className="eyebrow">ORIGINAL IDEAS</div><h3 className="mt-1 text-lg font-semibold">适合你的 5 个原创选题</h3></div><div className="space-y-3">{result.content_ideas.map((idea, index) => <article key={`${idea.title}-${index}`} className="card p-5"><div className="flex gap-4"><span className="text-2xl font-black text-red-200">{String(index + 1).padStart(2, '0')}</span><div className="min-w-0 flex-1"><h4 className="font-bold leading-6">{idea.title}</h4><div className="mt-2 flex gap-2"><span className="rounded-full bg-stone-100 px-2.5 py-1 text-[10px]">{idea.angle}</span><span className="rounded-full bg-stone-100 px-2.5 py-1 text-[10px]">{idea.format === 'image' ? '图文' : idea.format === 'video' ? '视频' : '图文 / 视频'}</span></div><p className="mt-3 text-sm leading-6 text-stone-600"><b>为什么：</b>{idea.why_this_angle}</p><p className="mt-2 rounded-xl bg-amber-50 p-3 text-sm text-amber-800"><b>Hook：</b>{idea.hook}</p><ol className="mt-3 space-y-1 text-xs leading-5 text-stone-500">{idea.outline.map((line, lineIndex) => <li key={lineIndex}>{lineIndex + 1}. {line}</li>)}</ol><div className="mt-4"><button onClick={() => onJoin(idea)} className="rounded-lg bg-stone-900 px-4 py-2 text-[11px] font-semibold text-white">加入选题</button></div></div></div></article>)}</div></section>
    <p className="px-2 text-[10px] leading-5 text-stone-400">分析基于当前采集到的 {ai.sample_note_count} 篇热门笔记样本，用于辅助选题判断，不代表小红书官方结论。{ai.account_name ? `基于账号：${ai.account_name}。` : ''}</p>
  </div>
}

function AIList({ title, values }: { title: string; values: string[] }) {
  if (!values.length) return null
  return <div className="mt-4"><div className="text-xs font-semibold">{title}</div><ul className="mt-2 space-y-1.5 text-sm leading-6 text-stone-600">{values.map((value, index) => <li key={index}>• {value}</li>)}</ul></div>
}

function HotDrawer({ topic, detail, task, ai, aiTask, onClose, onResearch, onAI, onJoin }: {
  topic: HotboardTopic | null; detail: HotboardTopicDetail | null; task: HotspotTask | null
  ai: HotspotAIResponse | null; aiTask: HotspotAITask | null; onClose: () => void; onResearch: () => void; onAI: () => void; onJoin: (idea?: AIContentIdea) => void
}) {
  const [tab, setTab] = useState<Tab>('overview')
  useEffect(() => setTab('overview'), [topic?.id])
  if (!topic) return null
  const analysis = detail?.analysis
  const topNotes = [...(analysis?.notes || [])].sort((a, b) => (b.interaction_count ?? b.like_count ?? -1) - (a.interaction_count ?? a.like_count ?? -1))
  const collecting = task && !terminal.includes(task.status)
  const aiWorking = aiTask && !aiTerminal.includes(aiTask.status)
  const tabs: [Tab, string][] = [['overview', '概览'], ['notes', '热门笔记'], ['authors', '热门博主'], ['ideas', '创作思路']]
  return <div className="fixed inset-0 z-50 bg-black/25 backdrop-blur-[2px]" onMouseDown={onClose}><aside className="thin-scroll absolute inset-y-0 right-0 w-full max-w-[660px] overflow-y-auto bg-[#fcfbf9] shadow-2xl" onMouseDown={event => event.stopPropagation()}><div className="sticky top-0 z-20 border-b border-stone-200/70 bg-[#fcfbf9]/95 px-6 pt-5 backdrop-blur"><div className="flex items-start gap-4"><div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-red-50 font-black text-brand">#{topic.rank}</div><div className="min-w-0 flex-1"><div className="eyebrow">HOT TOPIC</div><h2 className="mt-1 text-xl font-bold leading-7">{topic.title}</h2><div className="mt-2 flex flex-wrap items-center gap-2 text-xs"><span className="rounded-full bg-stone-100 px-2.5 py-1">{topic.category}</span>{topic.tag === '热' && <span className="rounded-full bg-red-50 px-2 py-1 text-red-600">热</span>}<b className="text-brand">小红书热度 {topic.hot_value || '--'}</b></div></div><button onClick={onClose} className="rounded-full bg-stone-100 p-2 text-stone-500"><X size={18}/></button></div><div className="mt-5 flex gap-5">{tabs.map(([key, label]) => <button key={key} onClick={() => setTab(key)} className={`border-b-2 pb-3 text-sm ${tab === key ? 'border-brand font-semibold text-brand' : 'border-transparent text-stone-400'}`}>{label}</button>)}</div></div>
    <div className="space-y-5 p-6">{task && <CollectionTaskStrip task={task}/>} {aiTask && <AITaskStrip task={aiTask}/>} {tab === 'overview' && <>{detail ? <TrendOverview detail={detail}/> : <div className="card h-44 animate-pulse"/>}<section className="card p-5"><h3 className="font-semibold">热点信息</h3><div className="mt-4 grid grid-cols-3 gap-3">{[['当前排名', `#${topic.rank}`], ['小红书热度', topic.hot_value || '--'], ['榜单标记', topic.tag === '热' ? '热' : '无']].map(([label, value]) => <div key={label} className="rounded-xl bg-stone-50 p-3"><div className="text-[10px] text-stone-400">{label}</div><div className="mt-1 font-bold">{value}</div></div>)}</div><div className="mt-4 flex flex-wrap gap-2">{[topic.category, ...topic.secondary_categories, ...topic.keywords].slice(0, 6).map(value => <span key={value} className="rounded-full bg-stone-100 px-3 py-1 text-xs text-stone-600">{value}</span>)}</div><button onClick={() => onJoin()} className="mt-5 w-full rounded-xl bg-stone-900 py-3 text-sm font-semibold text-white">加入选题中心</button></section><a href={topic.url || '#'} target="_blank" rel="noreferrer" className="flex items-center justify-center gap-2 text-sm text-stone-500">打开小红书搜索 <ExternalLink size={14}/></a></>}
      {tab === 'notes' && (analysis ? <div className="space-y-3">{topNotes.map((note, index) => <NoteCard key={note.note_id || index} note={note}/>)}</div> : <EmptyState text="尚未进行热点深度分析。研究后可查看最多 20 篇真实搜索结果和前 10 篇详情。"/>)}
      {tab === 'authors' && (analysis ? <AuthorTable analysis={analysis}/> : <EmptyState text="研究后会按真实作者 ID 或名称聚合热门博主。"/>)}
      {tab === 'ideas' && <>{ai?.status === 'done' ? <AIResultView ai={ai} onJoin={idea => onJoin(idea)}/> : <section className="card p-6"><div className="flex items-center gap-3"><div className="grid h-11 w-11 place-items-center rounded-xl bg-violet-50 text-violet-600"><Bot size={20}/></div><div><h3 className="font-semibold">AI 分析这个热点</h3><p className="mt-1 text-xs text-stone-400">内容规律 · 账号匹配 · 5 个原创选题</p></div></div>{!analysis ? <p className="mt-5 rounded-xl bg-stone-50 p-4 text-sm text-stone-500">请先完成热点笔记研究，AI 将优先使用成功采集详情的 TOP 10。</p> : ai?.status === 'not_configured' ? <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-4"><b className="text-sm text-amber-800">AI 分析未配置</b><p className="mt-2 text-xs leading-5 text-amber-700">请在启动工作台前设置 AI_PROVIDER、AI_API_KEY 和 AI_MODEL。热门笔记、趋势和博主功能不受影响。</p></div> : <><p className="mt-5 text-sm leading-6 text-stone-600">将分析本次成功采集的 {ai?.sample_note_count || analysis.actual_detail_notes} 篇详情。{ai?.account_name ? `账号匹配基于：${ai.account_name}。` : '当前没有账号数据，将跳过匹配评分。'}</p><button disabled={!!aiWorking} onClick={onAI} className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-stone-900 py-3.5 text-sm font-semibold text-white disabled:opacity-50">{aiWorking ? <LoaderCircle className="animate-spin" size={16}/> : <Sparkles size={16}/>}AI 分析这个热点</button></>} {aiTask?.status === 'FAILED' && <button onClick={onAI} className="mt-3 w-full rounded-xl border border-stone-200 py-3 text-sm font-semibold">重新分析</button>}<p className="mt-4 text-[10px] leading-5 text-stone-400">结果只基于本次采集样本，用于辅助选题，不代表小红书官方结论。</p></section>}</>}
      {!analysis && <button disabled={!!collecting} onClick={onResearch} className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand py-3.5 text-sm font-semibold text-white shadow-lg shadow-red-200 disabled:opacity-50">{collecting ? <LoaderCircle className="animate-spin" size={17}/> : <Sparkles size={17}/>}研究这个热点</button>}</div></aside></div>
}

function EmptyState({ text }: { text: string }) { return <div className="card grid min-h-48 place-items-center p-8 text-center"><div><Search className="mx-auto text-stone-300"/><p className="mt-3 max-w-sm text-sm leading-6 text-stone-400">{text}</p></div></div> }

function NoteCard({ note }: { note: HotspotNote }) {
  return <article className="card flex gap-4 p-3"><NoteCover src={note.cover_url} alt={note.title || '笔记封面'} className="h-28 w-24 shrink-0 rounded-xl"/><div className="min-w-0 flex-1 py-1"><div className="flex items-center gap-2 text-[10px] text-stone-400"><span>{note.type === 'video' ? '视频' : '图文'}</span><span>·</span><span>{note.author_name || '作者未获取'}</span><span className={`ml-auto rounded-full px-2 py-0.5 ${note.detail_status === 'success' ? 'bg-emerald-50 text-emerald-600' : 'bg-stone-100'}`}>{note.detail_status === 'success' ? '详情已读' : '列表数据'}</span></div><h4 className="mt-2 line-clamp-2 text-sm font-semibold leading-5">{note.title || '未命名笔记'}</h4><div className="mt-3 grid grid-cols-5 text-[10px] text-stone-500"><span>赞 {fmt(note.like_count)}</span><span>藏 {fmt(note.collect_count)}</span><span>评 {fmt(note.comment_count)}</span><span>享 {fmt(note.share_count)}</span><b>互动 {fmt(note.interaction_count)}</b></div>{note.canonical_url && <a href={note.canonical_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-[11px] text-brand">打开原文 <ExternalLink size={10}/></a>}</div></article>
}

function AuthorTable({ analysis }: { analysis: NonNullable<HotboardTopicDetail['analysis']> }) {
  return <section className="card overflow-hidden"><div className="grid grid-cols-[1fr_60px_78px_78px] border-b bg-stone-50 px-4 py-3 text-[10px] font-semibold text-stone-400"><span>博主</span><span>样本</span><span>总互动</span><span>平均互动</span></div>{analysis.authors.map(author => <div key={author.author_key} className="grid grid-cols-[1fr_60px_78px_78px] items-center border-b border-stone-100 px-4 py-3 text-sm last:border-0"><div className="min-w-0"><b className="block truncate">{author.author_name || '未知博主'}</b>{author.author_url && <a href={author.author_url} target="_blank" rel="noreferrer" className="text-[10px] text-stone-400">打开主页</a>}</div><span>{author.note_count} 篇</span><span>{fmt(author.total_interaction)}</span><span>{fmt(author.avg_interaction)}</span></div>)}</section>
}

function FocusCard({ label, topic, onSelect }: { label: string; topic?: HotboardTopic; onSelect: (topic: HotboardTopic) => void }) {
  if (!topic) return <div className="rounded-xl border border-dashed border-stone-200 p-4"><div className="text-[10px] font-semibold text-stone-400">{label}</div><p className="mt-2 text-xs text-stone-400">暂无符合真实趋势条件的话题</p></div>
  return <button onClick={() => onSelect(topic)} className="block w-full rounded-xl bg-stone-50 p-4 text-left transition hover:bg-red-50"><div className="text-[10px] font-semibold text-stone-400">{label}</div><div className="mt-2 line-clamp-2 text-sm font-semibold leading-5">{topic.title}</div><div className="mt-3 flex items-center justify-between"><span className="text-xs text-stone-500">#{topic.trend.previous_rank ?? '--'} → #{topic.trend.current_rank ?? '--'}</span><span className="text-xs font-semibold text-brand">{signed(topic.trend.hot_change_percent, '%')}</span></div></button>
}

export default function HotRadar() {
  const [data, setData] = useState<HotboardResponse | null>(null)
  const [selected, setSelected] = useState<HotboardTopic | null>(null)
  const [detail, setDetail] = useState<HotboardTopicDetail | null>(null)
  const [category, setCategory] = useState('全部')
  const [query, setQuery] = useState('')
  const [onlyRising, setOnlyRising] = useState(false)
  const [hotMarked, setHotMarked] = useState(false)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [task, setTask] = useState<HotspotTask | null>(null)
  const [ai, setAI] = useState<HotspotAIResponse | null>(null)
  const [aiTask, setAITask] = useState<HotspotAITask | null>(null)
  const [joinOpen, setJoinOpen] = useState(false)
  const [joiningIdea, setJoiningIdea] = useState<AIContentIdea | null>(null)

  const load = async (refresh = false) => { refresh ? setRefreshing(true) : setLoading(true); setError(''); try { const next = await getHotboard(refresh); setData(next); const requested = new URLSearchParams(location.search).get('topic_id'); if (requested) setSelected(next.items.find(item => item.id === requested) || null) } catch (err) { setError((err as Error).message) } finally { setLoading(false); setRefreshing(false) } }
  useEffect(() => { load() }, [])
  useEffect(() => { if (!selected) return; setDetail(null); setTask(null); setAI(null); setAITask(null); Promise.all([getHotboardTopic(selected.id), getHotspotAIAnalysis(selected.id)]).then(([topicDetail, aiDetail]) => { setDetail(topicDetail); setAI(aiDetail) }).catch(err => setError(err.message)) }, [selected?.id])
  useEffect(() => { if (!task || terminal.includes(task.status)) return; const timer = window.setInterval(async () => { try { const next = await getHotspotTask(task.task_id); setTask(next); if (next.status === 'DONE') { const updated = await getHotboardTopic(next.topic_id); setDetail(updated); setAI(await getHotspotAIAnalysis(next.topic_id)); setData(current => current ? { ...current, items: current.items.map(item => item.id === next.topic_id ? { ...item, has_analysis: true } : item) } : current) } } catch (err) { setError((err as Error).message) } }, 1200); return () => window.clearInterval(timer) }, [task?.task_id, task?.status])
  useEffect(() => { if (!aiTask || aiTerminal.includes(aiTask.status)) return; const timer = window.setInterval(async () => { try { const next = await getHotspotAITask(aiTask.task_id); setAITask(next); if (next.status === 'DONE') setAI(await getHotspotAIAnalysis(next.topic_id)) } catch (err) { setError((err as Error).message) } }, 1200); return () => window.clearInterval(timer) }, [aiTask?.task_id, aiTask?.status])

  const visible = useMemo(() => (data?.items || []).filter(item => (category === '全部' || item.category === category) && (!onlyRising || ['fast_rising', 'rising'].includes(item.trend.status)) && (!hotMarked || item.tag === '热') && (!query.trim() || item.title.toLowerCase().includes(query.trim().toLowerCase()))), [data, category, onlyRising, hotMarked, query])
  const research = async () => { if (!selected) return; try { setTask(await startHotspotAnalysis(selected.id)) } catch (err) { setError((err as Error).message) } }
  const analyzeAI = async () => { if (!selected) return; try { setAITask(await startHotspotAIAnalysis(selected.id)) } catch (err) { setError((err as Error).message) } }
  const openJoin = (idea?: AIContentIdea) => { setJoiningIdea(idea || null); setJoinOpen(true) }

  return <div className="min-h-screen"><Sidebar active="hot"/><main className="lg:pl-[228px]"><div className="mx-auto max-w-[1540px] px-4 py-6 sm:px-7 lg:px-9"><header className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><div className="eyebrow">HOT RADAR</div><h1 className="mt-1 text-3xl font-bold tracking-[-.035em]">热点播报</h1><p className="mt-1 text-sm text-stone-500">从真实趋势中发现值得研究的内容机会。</p></div><div className="flex items-center gap-3"><div className="hidden text-right text-[11px] text-stone-400 sm:block"><div>榜单更新 {time(data?.source_update_time)}</div><div>本机获取 {time(data?.fetched_at)}{data?.cached ? ' · 缓存' : ''}</div></div><button onClick={() => load(true)} disabled={refreshing} className="flex items-center gap-2 rounded-xl border border-stone-200 bg-white px-4 py-2.5 text-sm font-semibold shadow-sm"><RefreshCw className={refreshing ? 'animate-spin' : ''} size={15}/>刷新热点</button></div></header>
    {error && <div className="mb-4 flex items-center gap-3 rounded-xl border border-red-100 bg-red-50 p-3 text-sm text-red-700"><AlertTriangle size={16}/><span className="flex-1">{error}</span>{!data && <button onClick={() => load(true)} className="rounded-lg bg-white px-3 py-1.5 text-xs font-semibold">重新加载</button>}</div>}{data?.warning && <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-700">{data.warning}</div>}
    {loading ? <Skeleton/> : data ? <><section className="card mb-5 p-3"><div className="flex flex-col gap-3 xl:flex-row"><div className="flex min-w-0 flex-1 items-center gap-2 overflow-x-auto">{FILTER_CATEGORIES.map(name => <button key={name} onClick={() => setCategory(name)} className={`shrink-0 rounded-xl px-3.5 py-2 text-xs ${category === name ? 'bg-stone-900 font-semibold text-white' : 'bg-stone-50 text-stone-500'}`}>{name}{name !== '全部' && <span className="ml-1 text-[10px] opacity-60">{data.categories.find(item => item.name === name)?.count || 0}</span>}</button>)}</div><label className="flex items-center gap-2 rounded-xl bg-stone-50 px-3"><Search size={14} className="text-stone-400"/><input value={query} onChange={event => setQuery(event.target.value)} placeholder="搜索热点" className="w-40 bg-transparent py-2 text-xs outline-none"/></label><label className="flex items-center gap-2 px-1 text-xs text-stone-500"><input type="checkbox" checked={onlyRising} onChange={event => setOnlyRising(event.target.checked)} className="accent-red-500"/>只看上升</label><label className="flex items-center gap-2 px-1 text-xs text-stone-500"><input type="checkbox" checked={hotMarked} onChange={event => setHotMarked(event.target.checked)} className="accent-red-500"/>热榜标记</label></div></section>
      <section className="mb-5 grid grid-cols-2 gap-3 xl:grid-cols-4">{([[Flame, '上榜话题', data.overview.topic_count, '当前小红书热榜'], [TrendingUp, '正在上升', data.overview.rising_count, '快速上升 + 正在上升'], [Target, '内容类目', data.overview.category_count, '透明规则分类'], [Clock3, '最近更新', time(data.source_update_time, true), `${data.overview.historical_snapshots} 期真实榜单`]] as [LucideIcon,string,string|number,string][]).map(([Icon,label,value,hint]) => <div key={label} className="card p-5"><div className="flex items-center justify-between text-xs text-stone-500"><span>{label}</span><Icon size={16} className="text-red-400"/></div><div className="mt-3 text-2xl font-bold">{value}</div><div className="mt-2 text-[10px] text-stone-400">{hint}</div></div>)}</section>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,2.25fr)_minmax(310px,.75fr)]"><section className="card overflow-hidden"><div className="flex items-center justify-between border-b border-stone-100 p-5"><div><div className="eyebrow">LIVE BOARD</div><h2 className="mt-1 text-lg font-semibold">小红书实时热点</h2><p className="mt-1 text-xs text-stone-400">排名、热度与真实快照趋势</p></div><span className="text-xs text-stone-400">{visible.length} 条</span></div><div className="hidden grid-cols-[54px_minmax(0,1fr)_110px_110px_112px_116px] gap-3 border-b bg-stone-50 px-5 py-2 text-[10px] font-semibold text-stone-400 md:grid"><span>排名</span><span>热点 / 分类</span><span>当前热度</span><span>变化</span><span>状态</span><span>操作</span></div><div>{visible.length ? visible.map(topic => <button key={topic.id} onClick={() => setSelected(topic)} className="grid w-full grid-cols-[44px_minmax(0,1fr)_88px] items-center gap-3 border-b border-stone-100 px-4 py-4 text-left transition last:border-0 hover:bg-red-50/40 md:grid-cols-[54px_minmax(0,1fr)_110px_110px_112px_116px] md:px-5"><span className={`text-center text-lg font-black ${topic.rank === 1 ? 'text-red-500' : topic.rank === 2 ? 'text-orange-500' : topic.rank === 3 ? 'text-amber-500' : 'text-stone-300'}`}>#{topic.rank}</span><div className="min-w-0"><div className="flex items-center gap-2"><div className="truncate text-sm font-semibold">{topic.title}</div>{topic.tag === '热' && <span className="shrink-0 rounded bg-red-50 px-1.5 py-0.5 text-[9px] font-semibold text-red-600">热</span>}</div><div className="mt-1 truncate text-[10px] text-stone-400">{[topic.category, ...topic.secondary_categories, ...topic.keywords].slice(0, 3).join(' · ')}</div></div><div><div className="text-[9px] text-stone-400">小红书热度</div><b className="text-sm text-brand">{topic.hot_value || '--'}</b></div><div className="hidden md:block"><RankDelta trend={topic.trend}/></div><div className="hidden md:block"><TrendStatusTag status={topic.trend.status}/></div><span className="hidden rounded-lg bg-stone-900 px-3 py-2 text-center text-[11px] font-semibold text-white md:block">研究这个热点</span></button>) : <div className="grid h-64 place-items-center text-sm text-stone-400">没有符合筛选条件的热点</div>}</div></section>
        <aside className="space-y-5"><section className="card p-5"><div className="eyebrow">TREND FOCUS</div><h2 className="mt-1 text-lg font-semibold">趋势焦点</h2><div className="mt-4 space-y-3"><FocusCard label="上升最快" topic={data.trend_focus.fastest_rising[0]} onSelect={setSelected}/><FocusCard label="新上榜" topic={data.trend_focus.new_on_board[0]} onSelect={setSelected}/><FocusCard label="持续热门" topic={data.trend_focus.persistent[0]} onSelect={setSelected}/></div></section><section className="rounded-2xl bg-stone-900 p-5 text-white"><div className="flex items-center gap-2 text-sm font-semibold"><Bot size={17} className="text-violet-300"/>AI 内容研究</div><p className="mt-3 text-xs leading-6 text-stone-400">{data.ai.message}</p><div className="mt-4 rounded-xl bg-white/5 p-3 text-[10px] leading-5 text-stone-500">只在完成单个热点研究并主动点击后调用；相同输入优先读取 SQLite 缓存。</div></section></aside></div></> : null}</div></main><HotDrawer topic={selected} detail={detail} task={task} ai={ai} aiTask={aiTask} onClose={() => setSelected(null)} onResearch={research} onAI={analyzeAI} onJoin={openJoin}/><IdeaModal open={joinOpen} topic={selected} aiIdea={joiningIdea} onClose={() => setJoinOpen(false)} onCreated={idea => { window.location.href = `/ideas?idea_id=${idea.id}` }}/></div>
}

function Skeleton() { return <div className="animate-pulse space-y-5"><div className="h-16 rounded-2xl bg-white"/><div className="grid grid-cols-4 gap-3">{[1,2,3,4].map(item => <div key={item} className="h-28 rounded-2xl bg-white"/>)}</div><div className="h-[520px] rounded-2xl bg-white"/></div> }
