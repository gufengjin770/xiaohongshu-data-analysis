import { useEffect, useMemo, useState } from 'react'
import ReactECharts from 'echarts-for-react'
import {
  BookOpen, Clock3, ExternalLink, Image as ImageIcon, ListFilter, LoaderCircle,
  MapPin, Search, Sparkles, Video, X,
} from 'lucide-react'
import { getDashboard, getLatestDashboard, getTask, startAnalysis } from './api'
import type { AnalysisTask, Dashboard, GroupMetrics, Note } from './types'
import HotRadar from './HotRadar'
import IdeaCenter from './IdeaCenter'
import ContentCreate from './ContentCreate'
import DataReview from './DataReview'
import HomeDashboard from './HomeDashboard'
import Sidebar from './Sidebar'

const RED = '#e5484d'
const COLORS = ['#ec5b5f', '#f59e7b', '#f7c768', '#8db8a8']

function number(value: number | null | undefined, compact = false) {
  if (value === null || value === undefined) return '--'
  return new Intl.NumberFormat('zh-CN', compact ? { notation: 'compact', maximumFractionDigits: 1 } : { maximumFractionDigits: 2 }).format(value)
}

function date(value: string | null | undefined) {
  if (!value) return '--'
  const parsed = new Date(value)
  return Number.isNaN(parsed.valueOf()) ? value : new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(parsed)
}

function SafeImage({ src, alt, className }: { src: string | null | undefined; alt: string; className: string }) {
  const [failed, setFailed] = useState(false)
  if (!src || failed) return <div className={`${className} flex items-center justify-center bg-stone-100 text-stone-300`}><ImageIcon size={22} /></div>
  return <img src={src} alt={alt} className={`${className} object-cover`} onError={() => setFailed(true)} referrerPolicy="no-referrer" />
}

function CardTitle({ eyebrow, title, side }: { eyebrow?: string; title: string; side?: React.ReactNode }) {
  return <div className="mb-5 flex items-start justify-between gap-4"><div>{eyebrow && <div className="eyebrow mb-1.5">{eyebrow}</div>}<h2 className="text-lg font-semibold tracking-tight">{title}</h2></div>{side}</div>
}

function TaskPanel({ task }: { task: AnalysisTask }) {
  const waiting = task.status === 'WAITING_LOGIN' || task.status === 'PAUSED_AUTH_REQUIRED'
  const failed = task.status === 'FAILED'
  return <div className={`card overflow-hidden border-l-4 p-5 ${failed ? 'border-l-red-600' : waiting ? 'border-l-amber-400' : 'border-l-brand'}`}>
    <div className="flex items-center gap-4"><div className={`grid h-10 w-10 shrink-0 place-items-center rounded-full ${waiting ? 'bg-amber-50 text-amber-600' : failed ? 'bg-red-50 text-red-600' : 'bg-red-50 text-brand'}`}>{task.status !== 'DONE' && !failed ? <LoaderCircle className="animate-spin" size={19}/> : task.status === 'DONE' ? <Sparkles size={19}/> : <X size={19}/>}</div>
      <div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><span className="font-semibold">{task.message}</span><span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-bold tracking-wide text-stone-500">{task.status}</span></div>
        {waiting && <p className="mt-1 text-sm text-stone-500">请在自动打开的 Chromium 中扫码；登录成功后任务会自动继续。</p>}
        {failed && <p className="mt-1 text-sm text-red-600">{task.error_stage} · {task.error}</p>}
        {!failed && <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-stone-100"><div className="h-full rounded-full bg-brand transition-all duration-500" style={{ width: `${Math.max(task.progress * 100, 2)}%` }}/></div>}
      </div>{task.total > 0 && task.status.includes('COLLECTING') && <div className="text-sm tabular-nums text-stone-500">{task.current} / {task.total}</div>}
    </div>
  </div>
}

function ProfileCard({ data }: { data: Dashboard }) {
  const p = data.profile
  return <section className="card overflow-hidden"><div className="h-24 bg-[radial-gradient(circle_at_15%_20%,#f8b5ae,transparent_35%),linear-gradient(120deg,#fff1ed,#f5eee8)]"/><div className="px-6 pb-6 sm:px-8"><div className="-mt-10 flex flex-col gap-5 sm:flex-row sm:items-end"><SafeImage src={p.avatar_url} alt={p.nickname || '头像'} className="h-20 w-20 rounded-2xl border-4 border-white shadow-md"/><div className="min-w-0 flex-1 pb-1"><h2 className="text-2xl font-bold tracking-tight">{p.nickname || '--'}</h2><div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-stone-500"><span>Red ID · {p.red_id || '--'}</span><span className="flex items-center gap-1"><MapPin size={12}/>{p.ip_location || '--'}</span></div></div><div className="flex gap-7 pb-1">{[['关注', p.following_count], ['粉丝', p.followers_count], ['获赞与收藏', p.likes_collects_count]].map(([label, value]) => <div key={String(label)}><div className="text-lg font-bold tabular-nums">{number(value as number | null, true)}</div><div className="text-[11px] text-stone-400">{label}</div></div>)}</div></div>
    <p className="mt-5 max-w-3xl whitespace-pre-line text-sm leading-6 text-stone-600">{p.description || '--'}</p><div className="mt-4 flex flex-wrap gap-2">{p.tags.length ? p.tags.map(tag => <span key={tag} className="rounded-full bg-stone-100 px-3 py-1 text-xs text-stone-600">{tag}</span>) : <span className="text-sm text-stone-300">暂无标签</span>}</div></div></section>
}

function Overview({ data }: { data: Dashboard }) {
  const o = data.overview
  const total = o.sample_note_count as number
  const cards = [
    ['作品数', total, total, 0], ['点赞', o.like_total, o.like_known_notes, o.like_missing_notes],
    ['收藏', o.collect_total, o.collect_known_notes, o.collect_missing_notes], ['评论', o.comment_total, o.comment_known_notes, o.comment_missing_notes],
    ['分享', o.share_total, o.share_known_notes, o.share_missing_notes], ['总互动', o.interaction_total, o.interaction_complete_notes, o.interaction_incomplete_notes],
  ] as [string, number | null, number, number][]
  return <section><div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-semibold">账号数据概览</h2><span className="text-xs text-stone-400">样本 {total} 篇</span></div><div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">{cards.map(([label, value, known, missing]) => <div key={label} className="card p-4"><div className="text-xs text-stone-500">{label}</div><div className={`mt-3 text-2xl font-bold tabular-nums ${value === null ? 'metric-null' : ''}`}>{number(value, true)}</div>{missing > 0 ? <div className="mt-2 text-[10px] text-amber-600">{label === '总互动' ? `已知互动 ${number(o.interaction_known_total as number, true)}` : `${known}/${total} 数据完整`}</div> : <div className="mt-2 text-[10px] text-emerald-600">数据完整</div>}</div>)}</div></section>
}

function TopChart({ data, onOpen }: { data: Dashboard; onOpen: (id: string | null) => void }) {
  const rows = [...data.top_notes].reverse()
  const series = [['点赞', 'like_count'], ['收藏', 'collect_count'], ['评论', 'comment_count'], ['分享', 'share_count']] as const
  const option = { color: COLORS, grid: { left: 8, right: 56, top: 20, bottom: 10, containLabel: true }, tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: (params: any[]) => { const row = rows[params[0]?.dataIndex]; return `<div style="max-width:260px"><b>${row?.title || '未命名作品'}</b><br/>${params.map(p => `${p.marker}${p.seriesName} ${p.value}`).join('<br/>')}<br/><b>总互动 ${row?.interaction_count ?? '--'}</b></div>` } }, xAxis: { type: 'value', splitLine: { lineStyle: { color: '#f1eeeb' } }, axisLabel: { color: '#aaa' } }, yAxis: { type: 'category', data: rows.map(n => n.title || '未命名作品'), axisLabel: { width: 128, overflow: 'truncate', color: '#6b625d' }, axisTick: { show: false }, axisLine: { show: false } }, series: series.map(([name, key], index) => ({ name, type: 'bar', stack: 'total', barWidth: 18, data: rows.map(n => ({ value: n[key] || 0, noteId: n.note_id })), emphasis: { focus: 'series' }, itemStyle: index === 0 ? { borderRadius: [5, 0, 0, 5] } : index === 3 ? { borderRadius: [0, 5, 5, 0] } : undefined, label: index === 3 ? { show: true, position: 'right', color: '#6b625d', formatter: (p: any) => `${rows[p.dataIndex]?.interaction_count} 互动` } : undefined })) }
  return <section className="card min-w-0 p-5"><CardTitle eyebrow="Performance" title="互动 TOP 10 作品 · 四项对比" side={<span className="text-xs text-stone-400">仅完整数据参与</span>}/>{rows.length ? <ReactECharts option={option} style={{ height: 340 }} onEvents={{ click: (p: any) => onOpen(p.data?.noteId) }}/> : <Empty />}</section>
}

function ContentTypes({ data }: { data: Dashboard }) {
  const groups = data.content_types
  const present = [['图文', groups.image, '#e5484d'], ['视频', groups.video, '#f5a078'], ['其他', groups.unknown, '#c7bdb7']] as [string, GroupMetrics, string][]
  const option = { tooltip: { trigger: 'item' }, series: [{ type: 'pie', radius: ['58%', '78%'], center: ['50%', '45%'], label: { formatter: '{b}\n{c} 篇', color: '#6b625d' }, data: present.filter(([, g]) => g.count).map(([name, g, color]) => ({ name, value: g.count, itemStyle: { color } })) }] }
  const imageAvg = groups.image.avg_interaction, videoAvg = groups.video.avg_interaction
  const insight = imageAvg !== null && videoAvg !== null ? (videoAvg > imageAvg ? '当前样本中，视频平均互动更高。' : imageAvg > videoAvg ? '当前样本中，图文平均互动更高。' : '当前样本中，两种形式平均互动相同。') : '完整互动样本不足，暂不比较内容形式。'
  return <section className="card p-5"><CardTitle eyebrow="Format" title="内容形式表现"/><ReactECharts option={option} style={{ height: 210 }}/><div className="space-y-3">{present.slice(0, 2).map(([name, g, color]) => <div key={name} className="rounded-xl bg-stone-50 p-3"><div className="flex items-center justify-between"><span className="flex items-center gap-2 text-sm font-semibold"><i className="h-2 w-2 rounded-full" style={{ background: color }}/>{name} · {g.count} 篇</span><span className="text-xs text-stone-500">平均互动 {number(g.avg_interaction)}</span></div><div className="mt-2 grid grid-cols-4 text-[10px] text-stone-400"><span>赞 {number(g.avg_like)}</span><span>藏 {number(g.avg_collect)}</span><span>评 {number(g.avg_comment)}</span><span>享 {number(g.avg_share)}</span></div></div>)}</div><p className="mt-4 rounded-xl border border-red-100 bg-red-50/60 p-3 text-xs leading-5 text-red-700">{insight}<span className="text-red-400"> 仅为样本统计描述。</span></p></section>
}

function TimeAnalysis({ data }: { data: Dashboard }) {
  const timed = data.publish_time_analysis
  const weekdays = data.weekday_analysis
  const peak = Math.max(...timed.map(x => Number(x.avg_interaction || 0)))
  const option = { color: [RED], grid: { left: 18, right: 10, top: 12, bottom: 42, containLabel: true }, tooltip: { trigger: 'axis', formatter: (p: any[]) => `${p[0].axisValue}<br/>平均互动 ${p[0].value ?? '--'}<br/>作品 ${timed[p[0].dataIndex].count} 篇` }, xAxis: { type: 'category', data: timed.map((x: any) => x.label?.slice(0, 5)), axisLabel: { color: '#8a817c', rotate: 30 }, axisTick: { show: false }, axisLine: { lineStyle: { color: '#ddd6d1' } } }, yAxis: { type: 'value', splitLine: { lineStyle: { color: '#f2efed' } }, axisLabel: { color: '#aaa' } }, series: [{ type: 'bar', barWidth: '52%', data: timed.map(x => ({ value: x.avg_interaction, itemStyle: { color: x.avg_interaction === peak && peak > 0 ? RED : '#efb0a6', borderRadius: [6, 6, 0, 0] } })) }] }
  return <section className="card p-5"><CardTitle eyebrow="Timing" title="发布时间表现" side={<span className="flex items-center gap-1 text-xs text-stone-400"><Clock3 size={13}/> {data.meta.analysis_timezone}</span>}/><ReactECharts option={option} style={{ height: 255 }}/><div className="mt-3 grid grid-cols-7 gap-1">{weekdays.map((day: any) => <div key={day.weekday} className="rounded-lg bg-stone-50 px-1 py-2 text-center"><div className="text-[10px] text-stone-400">{day.label}</div><div className="mt-1 text-xs font-semibold">{number(day.avg_interaction)}</div><div className="mt-0.5 text-[9px] text-stone-400">{day.count} 篇</div></div>)}</div></section>
}

function TitleHashtags({ data }: { data: Dashboard }) {
  const t = data.title_analysis as any
  const features = [['数字标题', t.contains_number], ['Emoji', t.contains_emoji], ['问句', t.contains_question], ['感叹号', t.contains_exclamation], ['英文', t.contains_english]]
  return <section className="card p-5"><CardTitle eyebrow="Creative signals" title="标题与选题特征"/><div className="rounded-2xl bg-stone-900 p-4 text-white"><div className="text-[11px] text-stone-400">平均标题长度</div><div className="mt-1 text-3xl font-bold">{number(t.avg_title_length)}<span className="ml-1 text-xs font-normal text-stone-400">字符</span></div><div className="mt-2 text-[10px] text-stone-500">中位数 {number(t.median_title_length)} · 范围 {number(t.min_title_length)}–{number(t.max_title_length)}</div></div><div className="mt-4 grid grid-cols-2 gap-2">{features.map(([label, item]: any) => <div key={label} className="rounded-xl border border-stone-100 p-3"><div className="text-xs text-stone-500">{label}</div><div className="mt-1 font-semibold">{item.count} <span className="text-xs font-normal text-stone-400">/ {t.sample_count}</span></div></div>)}</div><div className="mt-5"><div className="mb-3 text-xs font-semibold">热门 Hashtag TOP 10</div><div className="flex flex-wrap gap-2">{data.hashtag_analysis.slice(0, 10).map((h, i) => <span key={h.tag} className={`rounded-full px-3 py-1.5 text-xs ${i < 3 ? 'bg-red-50 text-red-700' : 'bg-stone-100 text-stone-600'}`}>#{h.tag} <b className="ml-1">{h.count}</b></span>)}</div></div></section>
}

function Scatter({ data, onOpen }: { data: Dashboard; onOpen: (id: string | null) => void }) {
  const option = { color: [RED], grid: { left: 10, right: 18, top: 18, bottom: 10, containLabel: true }, tooltip: { formatter: (p: any) => `<b>${p.data.title || '未命名作品'}</b><br/>点赞 ${p.value[0]}<br/>收藏 ${p.value[1]}<br/>总互动 ${p.data.interaction ?? '--'}` }, xAxis: { name: '点赞', nameLocation: 'middle', nameGap: 28, splitLine: { lineStyle: { color: '#f0edeb' } } }, yAxis: { name: '收藏', splitLine: { lineStyle: { color: '#f0edeb' } } }, series: [{ type: 'scatter', symbolSize: (v: number[]) => Math.min(28, 9 + Math.sqrt(v[0] + v[1])), data: data.scatter.map(p => ({ value: [p.x, p.y], title: p.title, noteId: p.note_id, interaction: p.interaction_count, itemStyle: { color: p.type === 'video' ? '#f59e7b' : RED, opacity: .82 } })) }] }
  return <section className="card p-5"><CardTitle eyebrow="Correlation" title="赞藏关系" side={<span className="text-xs text-stone-400">每个点代表一篇作品</span>}/>{data.scatter.length ? <ReactECharts option={option} style={{ height: 320 }} onEvents={{ click: (p: any) => onOpen(p.data?.noteId) }}/> : <Empty />}</section>
}

type SortKey = 'interaction_count' | 'like_count' | 'collect_count' | 'comment_count' | 'share_count' | 'publish_time'
function NotesTable({ data, onOpen }: { data: Dashboard; onOpen: (id: string | null) => void }) {
  const [filter, setFilter] = useState('all'), [sort, setSort] = useState<SortKey>('interaction_count')
  const rows = useMemo(() => data.notes.filter(n => filter === 'all' || n.type === filter).sort((a, b) => {
    if (sort === 'publish_time') return (Date.parse(b.publish_time || '') || -1) - (Date.parse(a.publish_time || '') || -1)
    const av = a[sort], bv = b[sort]; if (av === null && bv === null) return 0; if (av === null) return 1; if (bv === null) return -1; return bv - av
  }), [data.notes, filter, sort])
  return <section className="card overflow-hidden"><div className="border-b border-stone-100 p-5"><CardTitle eyebrow="Content library" title="作品清单" side={<span className="text-xs text-stone-400">{rows.length} 篇</span>}/><div className="flex flex-wrap gap-2"><div className="flex rounded-xl bg-stone-100 p-1">{[['all','全部'], ['image','图文'], ['video','视频']].map(([key, label]) => <button key={key} onClick={() => setFilter(key)} className={`rounded-lg px-3 py-1.5 text-xs ${filter === key ? 'bg-white font-semibold shadow-sm' : 'text-stone-500'}`}>{label}</button>)}</div><label className="ml-auto flex items-center gap-2 rounded-xl border border-stone-200 bg-white px-3 text-xs text-stone-500"><ListFilter size={13}/><select value={sort} onChange={e => setSort(e.target.value as SortKey)} className="bg-transparent py-2 outline-none"><option value="interaction_count">总互动</option><option value="like_count">点赞</option><option value="collect_count">收藏</option><option value="comment_count">评论</option><option value="share_count">分享</option><option value="publish_time">发布时间</option></select></label></div></div>
    <div className="thin-scroll overflow-x-auto"><table className="w-full min-w-[900px] text-left"><thead className="bg-stone-50/70 text-[10px] uppercase tracking-wider text-stone-400"><tr>{['排名','作品','类型','发布时间','点赞','收藏','评论','分享','总互动'].map(x => <th key={x} className="px-4 py-3 font-semibold">{x}</th>)}</tr></thead><tbody>{rows.map((n, i) => <tr key={n.note_id || i} onClick={() => onOpen(n.note_id)} className="cursor-pointer border-t border-stone-100 text-sm hover:bg-red-50/30"><td className="px-4 py-3 text-stone-400">{i + 1}</td><td className="max-w-[340px] px-4 py-3"><div className="flex items-center gap-3"><SafeImage src={n.cover_url} alt="作品封面" className="h-12 w-10 shrink-0 rounded-lg"/><div className="min-w-0"><div className="truncate font-medium">{n.title || '未命名作品'}</div><div className="mt-1 truncate text-[10px] text-stone-400">{n.hashtags.slice(0,3).map(x => `#${x}`).join(' ') || '无标签'}</div></div></div></td><td className="px-4 py-3"><span className="inline-flex items-center gap-1 rounded-full bg-stone-100 px-2 py-1 text-[10px]">{n.type === 'video' ? <Video size={11}/> : <ImageIcon size={11}/>} {n.type === 'video' ? '视频' : n.type === 'image' ? '图文' : '其他'}</span></td><td className="px-4 py-3 text-xs text-stone-500">{date(n.publish_time) !== '--' ? date(n.publish_time) : n.publish_display || '--'}</td>{[n.like_count,n.collect_count,n.comment_count,n.share_count].map((v, j) => <td key={j} className={v === null ? 'px-4 py-3 metric-null' : 'px-4 py-3 tabular-nums'}>{number(v)}</td>)}<td className={`px-4 py-3 font-semibold tabular-nums ${n.interaction_count === null ? 'metric-null' : ''}`}>{number(n.interaction_count)}</td></tr>)}</tbody></table></div>
  </section>
}

function NoteDrawer({ note, onClose }: { note: Note | null; onClose: () => void }) {
  useEffect(() => { document.body.style.overflow = note ? 'hidden' : ''; return () => { document.body.style.overflow = '' } }, [note])
  if (!note) return null
  return <div className="fixed inset-0 z-50 bg-black/20 backdrop-blur-[2px]" onMouseDown={onClose}><aside className="thin-scroll absolute inset-y-0 right-0 w-full max-w-xl overflow-y-auto bg-white shadow-2xl" onMouseDown={e => e.stopPropagation()}><div className="sticky top-0 z-10 flex items-center justify-between border-b border-stone-100 bg-white/90 px-6 py-4 backdrop-blur"><div><div className="eyebrow">Note detail</div><div className="font-semibold">作品详情</div></div><button onClick={onClose} className="rounded-full bg-stone-100 p-2 text-stone-500 hover:bg-stone-200"><X size={18}/></button></div><SafeImage src={note.cover_url} alt="作品封面" className="aspect-[16/10] w-full"/><div className="p-6"><div className="flex items-center gap-2 text-xs text-stone-500"><span className="rounded-full bg-red-50 px-2.5 py-1 text-red-600">{note.type === 'video' ? '视频' : note.type === 'image' ? '图文' : '其他'}</span><span>{date(note.publish_time) !== '--' ? date(note.publish_time) : note.publish_display || '--'}</span><span>·</span><span>{note.publish_location || '--'}</span></div><h2 className="mt-4 text-2xl font-bold leading-9">{note.title || '未命名作品'}</h2><p className="mt-4 whitespace-pre-line text-sm leading-7 text-stone-600">{note.description || '暂无正文'}</p><div className="mt-4 flex flex-wrap gap-2">{note.hashtags.map(h => <span key={h} className="text-xs text-red-600">#{h}</span>)}</div><div className="mt-6 grid grid-cols-5 gap-2 rounded-2xl bg-stone-50 p-4">{[['赞',note.like_count],['藏',note.collect_count],['评',note.comment_count],['享',note.share_count],['互动',note.interaction_count]].map(([label,v]) => <div key={String(label)} className="text-center"><div className="font-bold">{number(v as number | null)}</div><div className="mt-1 text-[10px] text-stone-400">{label}</div></div>)}</div>{note.canonical_url && <a href={note.canonical_url} target="_blank" rel="noreferrer" className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-stone-900 py-3 text-sm font-semibold text-white hover:bg-black">打开原文 <ExternalLink size={14}/></a>}<div className="mt-8 border-t border-stone-100 pt-6"><div className="flex items-end justify-between"><h3 className="font-semibold">评论</h3><div className="text-right text-xs leading-5 text-stone-400"><div>平台显示评论 {number(note.comment_count)} 条</div><div>当前已采集 {note.loaded_comments_count} 条</div></div></div><div className="mt-4 space-y-3">{note.comments.length ? note.comments.map((c, i) => <div key={c.comment_id || i} className="rounded-xl bg-stone-50 p-4"><div className="flex justify-between text-xs"><b>{c.author || '匿名用户'}</b><span className="text-stone-400">{c.date_display || ''} {c.location || ''}</span></div><p className="mt-2 text-sm leading-6 text-stone-600">{c.content || '--'}</p><div className="mt-2 text-[10px] text-stone-400">赞 {number(c.like_count)} · 回复 {number(c.reply_count)}</div></div>) : <p className="rounded-xl bg-stone-50 p-5 text-center text-sm text-stone-400">暂无已采集评论</p>}</div></div></div></aside></div>
}

function Empty() { return <div className="grid h-52 place-items-center text-sm text-stone-400">暂无足够数据</div> }

export default function App() {
  if (window.location.pathname.startsWith('/social-radar') || window.location.pathname.startsWith('/home')) return <HomeDashboard/>
  if (window.location.pathname.startsWith('/hot-radar')) return <HotRadar/>
  if (window.location.pathname.startsWith('/ideas')) return <IdeaCenter/>
  if (window.location.pathname.startsWith('/content-create')) return <ContentCreate/>
  if (window.location.pathname.startsWith('/data-review')) return <DataReview/>
  if (!window.location.pathname.startsWith('/account-audit')) return <HomeDashboard/>
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [selected, setSelected] = useState<Note | null>(null)
  const [profileUrl, setProfileUrl] = useState('')
  const [maxNotes, setMaxNotes] = useState(20)
  const [task, setTask] = useState<AnalysisTask | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => { getLatestDashboard().then(setDashboard).catch(e => setError(e.message)).finally(() => setLoading(false)) }, [])
  useEffect(() => {
    if (!task || ['DONE','FAILED','PAUSED_AUTH_REQUIRED'].includes(task.status)) return
    const timer = window.setInterval(async () => { try { const next = await getTask(task.task_id); setTask(next); if (next.status === 'DONE' && next.result) setDashboard(await getDashboard(next.result)) } catch (e) { setError((e as Error).message) } }, 1000)
    return () => window.clearInterval(timer)
  }, [task?.task_id, task?.status])

  const openNote = (id: string | null) => { if (!id || !dashboard) return; setSelected(dashboard.notes.find(n => n.note_id === id) || null) }
  const submit = async (e: React.FormEvent) => { e.preventDefault(); setError(''); try { setTask(await startAnalysis(profileUrl, maxNotes)) } catch (err) { setError((err as Error).message) } }

  return <div className="min-h-screen"><Sidebar active="account"/><main className="lg:pl-[228px]"><div className="mx-auto max-w-[1540px] px-4 py-6 sm:px-7 lg:px-9"><header className="mb-6 flex items-center justify-between"><div><div className="eyebrow">Account audit</div><h1 className="mt-1 text-3xl font-bold tracking-[-.035em]">账号自查</h1><p className="mt-1 text-sm text-stone-500">从真实作品数据里，看见账号的内容表现。</p></div>{dashboard && <div className="hidden text-right text-xs text-stone-400 sm:block"><div>最近更新</div><div className="mt-1 font-medium text-stone-600">{date(dashboard.meta.generated_at)}</div></div>}</header>
    <form onSubmit={submit} className="card mb-4 flex flex-col gap-3 p-3 sm:flex-row"><label className="flex min-w-0 flex-1 items-center gap-3 rounded-xl bg-stone-50 px-4"><Search size={17} className="shrink-0 text-stone-400"/><input required type="url" value={profileUrl} onChange={e => setProfileUrl(e.target.value)} placeholder="粘贴 RedNote / 小红书主页链接" className="w-full bg-transparent py-3 text-sm outline-none placeholder:text-stone-400"/></label><select value={maxNotes} onChange={e => setMaxNotes(Number(e.target.value))} className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-sm outline-none">{[10,20,40,60,100].map(n => <option key={n} value={n}>最近 {n} 篇</option>)}</select><button disabled={!!task && !['DONE','FAILED','PAUSED_AUTH_REQUIRED'].includes(task.status)} className="rounded-xl bg-brand px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-red-200 transition hover:bg-red-600 disabled:cursor-not-allowed disabled:opacity-50">开始分析</button></form>
    {error && <div className="mb-4 rounded-xl border border-red-100 bg-red-50 p-3 text-sm text-red-700">{error}</div>}{task && <div className="mb-5"><TaskPanel task={task}/></div>}
    {loading ? <div className="grid h-96 place-items-center"><LoaderCircle className="animate-spin text-brand"/></div> : dashboard ? <div className="space-y-5"><ProfileCard data={dashboard}/><Overview data={dashboard}/><div className="grid gap-5 xl:grid-cols-[minmax(0,1.7fr)_minmax(330px,.75fr)]"><TopChart data={dashboard} onOpen={openNote}/><ContentTypes data={dashboard}/></div><div className="grid gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(340px,.75fr)]"><TimeAnalysis data={dashboard}/><TitleHashtags data={dashboard}/></div><Scatter data={dashboard} onOpen={openNote}/><NotesTable data={dashboard} onOpen={openNote}/><section className="card flex items-center gap-4 border-dashed p-5"><div className="grid h-11 w-11 place-items-center rounded-xl bg-violet-50 text-violet-500"><Sparkles size={20}/></div><div><h2 className="font-semibold">AI 深度分析</h2><p className="mt-0.5 text-xs text-stone-400">暂未启用 · 后续可基于本次结构化数据生成内容洞察</p></div><span className="ml-auto rounded-full bg-stone-100 px-3 py-1 text-[10px] font-semibold text-stone-400">COMING SOON</span></section></div> : <Empty/>}</div></main><NoteDrawer note={selected} onClose={() => setSelected(null)}/></div>
}
