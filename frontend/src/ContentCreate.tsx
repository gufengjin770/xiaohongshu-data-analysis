import { useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft, Check, CheckCircle2, Clipboard, FileText, Hash, Lightbulb, LoaderCircle,
  ExternalLink, PenLine, Plus, Save, Send, Sparkles, Type, X,
} from 'lucide-react'
import {
  createContentProject, createPublication, generateBody, generateCover, generateHashtags, generateTitles,
  getPublicationCollectionTask, startPublicationCollection, updateContentProject,
} from './api'
import Sidebar from './Sidebar'
import type { ContentProject, GeneratedCover, GeneratedHashtag, GeneratedTitle, Publication, PublicationCollectionTask } from './types'

const STYLES = ['真实体验', '干货教程', '清单', '实测', '避坑', '观点'] as const
const TREND: Record<string, string> = { new: '新上榜', fast_rising: '快速上升', rising: '正在上升', stable: '热度稳定', falling: '热度回落', off_board: '已下榜' }
const fmt = (value: number | null | undefined) => value === null || value === undefined ? '--' : new Intl.NumberFormat('zh-CN', { notation: 'compact', maximumFractionDigits: 1 }).format(value)

export default function ContentCreate() {
  const ideaId = new URLSearchParams(location.search).get('idea_id')
  const [project, setProject] = useState<ContentProject | null>(null)
  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [coverHeadline, setCoverHeadline] = useState('')
  const [coverSubheadline, setCoverSubheadline] = useState('')
  const [coverNote, setCoverNote] = useState('')
  const [hashtags, setHashtags] = useState<string[]>([])
  const [tagInput, setTagInput] = useState('')
  const [style, setStyle] = useState<(typeof STYLES)[number]>('真实体验')
  const [loading, setLoading] = useState(!!ideaId)
  const [saving, setSaving] = useState(false)
  const [savedAt, setSavedAt] = useState('')
  const [error, setError] = useState('')
  const [working, setWorking] = useState('')
  const [titleSuggestions, setTitleSuggestions] = useState<GeneratedTitle[]>([])
  const [coverSuggestions, setCoverSuggestions] = useState<GeneratedCover[]>([])
  const [hashtagSuggestions, setHashtagSuggestions] = useState<GeneratedHashtag[]>([])
  const [publishOpen, setPublishOpen] = useState(false)

  useEffect(() => {
    if (!ideaId) return
    setLoading(true); setError('')
    createContentProject(ideaId).then(next => { setProject(next); hydrate(next) }).catch(err => setError(err.message)).finally(() => setLoading(false))
  }, [ideaId])

  const hydrate = (next: ContentProject) => {
    setTitle(next.title); setBody(next.body); setCoverHeadline(next.cover_headline); setCoverSubheadline(next.cover_subheadline)
    setCoverNote(next.cover_note); setHashtags(next.hashtags); setStyle(next.title_style)
    setSavedAt(new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit' }).format(new Date(next.updated_at)))
  }
  const completeness = useMemo(() => Math.round([title.trim(), body.trim(), coverHeadline.trim(), hashtags.length].filter(Boolean).length / 4 * 100), [title, body, coverHeadline, hashtags])
  const save = async (status?: ContentProject['status']) => {
    if (!project) return
    setSaving(true); setError('')
    try {
      const next = await updateContentProject(project.id, { title, body, cover_headline: coverHeadline, cover_subheadline: coverSubheadline, cover_note: coverNote, hashtags, title_style: style, ...(status ? { status } : {}) })
      setProject(next); hydrate(next)
    } catch (err) { setError((err as Error).message) } finally { setSaving(false) }
  }
  const runAI = async (kind: 'titles' | 'body' | 'cover' | 'hashtags') => {
    if (!project?.ai.configured) return
    setWorking(kind); setError('')
    try {
      if (kind === 'titles') setTitleSuggestions((await generateTitles(project.id, style)).titles)
      if (kind === 'body') setBody((await generateBody(project.id, style)).body)
      if (kind === 'cover') setCoverSuggestions((await generateCover(project.id, style)).cover_texts)
      if (kind === 'hashtags') setHashtagSuggestions((await generateHashtags(project.id, style)).hashtags)
    } catch (err) { setError((err as Error).message) } finally { setWorking('') }
  }
  const addTag = (value = tagInput) => { const tag = value.trim().replace(/^#/, ''); if (tag && !hashtags.includes(tag)) setHashtags(current => [...current, tag]); setTagInput('') }
  const copy = (text: string) => navigator.clipboard.writeText(text)

  return <div className="min-h-screen"><Sidebar active="create"/><main className="lg:pl-[228px]"><div className="mx-auto max-w-[1540px] px-4 py-6 sm:px-7 lg:px-9">
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><a href="/ideas" className="mb-3 inline-flex items-center gap-1 text-xs text-stone-400"><ArrowLeft size={13}/>返回选题中心</a><div className="eyebrow">CONTENT STUDIO</div><h1 className="mt-1 text-3xl font-bold tracking-[-.035em]">内容创作</h1><p className="mt-1 text-sm text-stone-500">把选题变成一篇可以真正发布的小红书内容。</p></div><div className="flex items-center gap-3">{savedAt && <span className="text-xs text-emerald-600"><Check size={13} className="mr-1 inline"/>已保存 {savedAt}</span>}<button onClick={() => save()} disabled={!project || saving} className="flex items-center gap-2 rounded-xl bg-stone-900 px-5 py-3 text-sm font-semibold text-white disabled:opacity-40">{saving ? <LoaderCircle className="animate-spin" size={16}/> : <Save size={16}/>}保存草稿</button></div></header>
    {error && <div className="mb-5 rounded-xl border border-red-100 bg-red-50 p-4 text-sm text-red-700">{error}<button onClick={() => save()} className="ml-2 font-semibold underline">重试保存</button></div>}
    {loading ? <div className="grid h-80 place-items-center"><LoaderCircle className="animate-spin text-brand"/></div> : project ? <Studio project={project} completeness={completeness} title={title} setTitle={setTitle} body={body} setBody={setBody} coverHeadline={coverHeadline} setCoverHeadline={setCoverHeadline} coverSubheadline={coverSubheadline} setCoverSubheadline={setCoverSubheadline} coverNote={coverNote} setCoverNote={setCoverNote} hashtags={hashtags} setHashtags={setHashtags} tagInput={tagInput} setTagInput={setTagInput} addTag={addTag} style={style} setStyle={setStyle} working={working} runAI={runAI} titleSuggestions={titleSuggestions} coverSuggestions={coverSuggestions} hashtagSuggestions={hashtagSuggestions} save={save} copy={copy} onPublish={() => setPublishOpen(true)}/> : <section className="card grid min-h-72 place-items-center p-8 text-center"><div><PenLine className="mx-auto text-stone-300"/><h2 className="mt-4 font-semibold">请选择一个选题开始创作</h2><p className="mt-2 text-sm text-stone-400">内容项目必须关联选题，才能保留完整研究链路。</p><a href="/ideas" className="mt-5 inline-block rounded-xl bg-stone-900 px-5 py-3 text-sm font-semibold text-white">进入选题中心</a></div></section>}
    {publishOpen && project && <PublishModal project={project} onClose={() => setPublishOpen(false)} onPublished={publication => setProject(current => current ? { ...current, status: 'published', publication } : current)}/>} 
  </div></main></div>
}

type StudioProps = {
  project: ContentProject; completeness: number; title: string; setTitle: (value: string) => void; body: string; setBody: (value: string) => void
  coverHeadline: string; setCoverHeadline: (value: string) => void; coverSubheadline: string; setCoverSubheadline: (value: string) => void
  coverNote: string; setCoverNote: (value: string) => void; hashtags: string[]; setHashtags: React.Dispatch<React.SetStateAction<string[]>>
  tagInput: string; setTagInput: (value: string) => void; addTag: (value?: string) => void; style: (typeof STYLES)[number]; setStyle: (value: (typeof STYLES)[number]) => void
  working: string; runAI: (kind: 'titles' | 'body' | 'cover' | 'hashtags') => void; titleSuggestions: GeneratedTitle[]; coverSuggestions: GeneratedCover[]; hashtagSuggestions: GeneratedHashtag[]
  save: (status?: ContentProject['status']) => void; copy: (text: string) => void; onPublish: () => void
}

function Studio(props: StudioProps) {
  const { project, completeness, title, setTitle, body, setBody, coverHeadline, setCoverHeadline, coverSubheadline, setCoverSubheadline, coverNote, setCoverNote, hashtags, setHashtags, tagInput, setTagInput, addTag, style, setStyle, working, runAI, titleSuggestions, coverSuggestions, hashtagSuggestions, save, copy, onPublish } = props
  const idea = project.idea
  const aiDisabled = !project.ai.configured
  const fullCopy = `${title}\n\n${body}\n\n${coverHeadline}${coverSubheadline ? `\n${coverSubheadline}` : ''}\n\n${hashtags.map(tag => `#${tag}`).join(' ')}`
  return <><section className="card mb-5 p-5"><div className="flex flex-col gap-4 lg:flex-row lg:items-center"><div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-red-50 text-brand"><Lightbulb size={20}/></div><div className="min-w-0 flex-1"><div className="text-[10px] text-stone-400">当前选题</div><h2 className="mt-1 text-lg font-bold">{idea.title}</h2><div className="mt-2 flex flex-wrap gap-3 text-[10px] text-stone-400"><span>{idea.source_topic_title ? `🔥 ${idea.source_topic_title}` : '手动创建'}</span><span>选题评分 {idea.total_score ?? '--'}</span><span>账号 {idea.account_nickname || '未关联'}</span></div></div><a href={`/ideas?idea_id=${idea.id}`} className="rounded-xl border border-stone-200 px-4 py-2.5 text-xs font-semibold">查看选题详情</a></div></section>
    <div className="grid gap-5 xl:grid-cols-[minmax(300px,.32fr)_minmax(0,.68fr)]"><aside className="space-y-5"><section className="card p-5"><div className="eyebrow">CREATIVE BRIEF</div><h2 className="mt-1 text-lg font-semibold">创作 Brief</h2><div className="mt-5 space-y-4"><Brief label="目标用户" value={idea.target_audience}/><Brief label="用户痛点" value={idea.user_pain_point}/><Brief label="核心价值" value={idea.core_value}/><Brief label="内容角度" value={idea.angle}/><Brief label="建议 Hook" value={idea.hook}/><div><div className="text-[10px] font-semibold text-stone-400">建议结构</div>{idea.outline.length ? <ol className="mt-2 space-y-1 text-xs leading-5 text-stone-600">{idea.outline.map((line,index) => <li key={index}>{index+1}. {line}</li>)}</ol> : <p className="mt-1 text-xs text-stone-300">待补充</p>}</div></div></section><section className="card p-5"><h3 className="font-semibold">为什么现在做</h3><ul className="mt-3 space-y-2 text-xs leading-5 text-stone-600">{idea.current_hotspot && <li>• 来源热点当前为：{TREND[idea.current_hotspot.trend]}，排名 #{idea.current_hotspot.rank ?? '--'}</li>}<li>• 用户需求评分 {idea.scores.user_demand ?? '暂未评分'}/20</li><li>• 账号匹配 {idea.scores.account_match ?? '暂未评分'}/20</li><li>• 差异化 {idea.scores.differentiation ?? '暂未评分'}/20</li></ul></section>{project.reference_samples.length > 0 && <details className="card p-5"><summary className="cursor-pointer text-sm font-semibold">查看研究样本（仅结构参考）</summary><p className="mt-2 text-[10px] leading-5 text-amber-700">只学习母题、结构和需求，禁止复制标题、正文或个人经历。</p><div className="mt-3 space-y-3">{project.reference_samples.map((sample,index) => <div key={index} className="rounded-xl bg-stone-50 p-3"><div className="text-xs font-semibold leading-5">{sample.title || '未命名笔记'}</div><div className="mt-1 text-[10px] text-stone-400">赞 {fmt(sample.like_count)} · 藏 {fmt(sample.collect_count)} · 评 {fmt(sample.comment_count)}</div></div>)}</div></details>}</aside>
      <section className="space-y-5"><section className="card p-5"><div className="flex flex-wrap items-center gap-4"><div className="grid h-12 w-12 place-items-center rounded-xl bg-stone-900 text-white"><CheckCircle2 size={19}/></div><div className="flex-1"><div className="text-xs text-stone-400">内容准备度</div><div className="mt-1 text-2xl font-bold">{completeness}%</div></div>{[['标题',title],['正文',body],['封面文案',coverHeadline],['标签',hashtags.length ? 'yes' : '']].map(([label,value]) => <div key={label} className={`rounded-full px-3 py-1 text-[10px] ${value ? 'bg-emerald-50 text-emerald-600' : 'bg-stone-100 text-stone-400'}`}>{value ? '✓' : '○'} {label}</div>)}</div></section>
        <EditorSection icon={Type} title="标题" action={<AIButton disabled={aiDisabled} loading={working === 'titles'} onClick={() => runAI('titles')} label="生成 5 个标题"/>}><div className="mb-3 flex flex-wrap gap-2">{STYLES.map(item => <button key={item} onClick={() => setStyle(item)} className={`rounded-full px-3 py-1.5 text-[10px] ${style === item ? 'bg-stone-900 text-white' : 'bg-stone-100 text-stone-500'}`}>{item}</button>)}</div><input value={title} onChange={e => setTitle(e.target.value)} className="input text-base font-semibold" placeholder="输入小红书标题"/><div className="mt-2 text-right text-[10px] text-stone-400">{title.length} 字 · 建议保持清晰、具体</div>{titleSuggestions.length > 0 && <div className="mt-4 space-y-2">{titleSuggestions.map((item,index) => <div key={index} className="rounded-xl bg-stone-50 p-3"><div className="flex gap-3"><b className="text-red-300">{index+1}</b><div className="flex-1"><div className="text-sm font-semibold">{item.text}</div><div className="mt-1 text-[10px] text-stone-400">{item.style} · {item.reason}</div></div><button onClick={() => setTitle(item.text)} className="text-[10px] font-semibold text-brand">使用</button></div></div>)}</div>}</EditorSection>
        <EditorSection icon={FileText} title="正文" action={<AIButton disabled={aiDisabled} loading={working === 'body'} onClick={() => runAI('body')} label={body ? '重新生成' : '生成初稿'}/>}><textarea value={body} onChange={e => setBody(e.target.value)} className="input min-h-[360px] resize-y leading-7" placeholder={'从 Hook 开始写下真实、可发布的内容。\n\n不要忘记补充只有你知道的真实体验。'}/><div className="mt-2 text-right text-[10px] text-stone-400">{body.length} 字 · 可自由修改 AI 或手写内容</div></EditorSection>
        <EditorSection icon={PenLine} title="封面文案" action={<AIButton disabled={aiDisabled} loading={working === 'cover'} onClick={() => runAI('cover')} label="生成 3 组建议"/>}><div className="grid gap-3 sm:grid-cols-2"><input value={coverHeadline} onChange={e => setCoverHeadline(e.target.value)} className="input" placeholder="封面主标题"/><input value={coverSubheadline} onChange={e => setCoverSubheadline(e.target.value)} className="input" placeholder="封面副标题"/></div><textarea value={coverNote} onChange={e => setCoverNote(e.target.value)} className="input mt-3 min-h-20 resize-y" placeholder="视觉建议，例如：人物照片 + 左侧大标题"/>{coverSuggestions.length > 0 && <div className="mt-4 grid gap-2 sm:grid-cols-3">{coverSuggestions.map((item,index) => <button key={index} onClick={() => { setCoverHeadline(item.headline); setCoverSubheadline(item.subheadline); setCoverNote(item.visual_note) }} className="rounded-xl bg-stone-50 p-3 text-left"><b className="text-sm">{item.headline}</b><div className="mt-1 text-xs text-stone-500">{item.subheadline}</div><div className="mt-2 text-[9px] text-stone-400">{item.visual_note}</div></button>)}</div>}</EditorSection>
        <EditorSection icon={Hash} title="Hashtag" action={<AIButton disabled={aiDisabled} loading={working === 'hashtags'} onClick={() => runAI('hashtags')} label="生成标签"/>}><div className="flex flex-wrap gap-2">{hashtags.map(tag => <span key={tag} className="inline-flex items-center gap-1 rounded-full bg-red-50 px-3 py-1.5 text-xs text-red-600">#{tag}<button onClick={() => setHashtags(current => current.filter(item => item !== tag))}><X size={11}/></button></span>)}</div><div className="mt-3 flex gap-2"><input value={tagInput} onChange={e => setTagInput(e.target.value)} onKeyDown={e => { if(e.key === 'Enter'){ e.preventDefault(); addTag() } }} className="input" placeholder="输入标签后按 Enter"/><button onClick={() => addTag()} className="rounded-xl border border-stone-200 px-4"><Plus size={16}/></button></div>{hashtagSuggestions.length > 0 && <div className="mt-4 flex flex-wrap gap-2">{hashtagSuggestions.map(item => <button key={item.tag} onClick={() => addTag(item.tag)} className="rounded-full bg-stone-100 px-3 py-1.5 text-[10px] text-stone-600">#{item.tag} · {item.category}</button>)}</div>}</EditorSection>
        {!['ready','published'].includes(project.status) && <section className="card p-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="font-semibold">完成创作</h3><p className="mt-1 text-xs text-stone-400">标题和正文填写后，可以标记为待发布；不会自动发布到小红书。</p></div><button onClick={() => save('ready')} disabled={!title.trim() || !body.trim()} className="rounded-xl bg-brand px-5 py-3 text-sm font-semibold text-white disabled:opacity-40">标记为待发布</button></div></section>}
        {project.status === 'ready' && <section className="rounded-3xl bg-stone-900 p-5 text-white"><div className="eyebrow text-red-300">PUBLISH PACKAGE</div><h2 className="mt-1 text-lg font-semibold">发布准备</h2><div className="mt-4 space-y-3 rounded-2xl bg-white/[.06] p-4 text-sm"><b>{title}</b><p className="whitespace-pre-wrap text-xs leading-6 text-stone-300">{body}</p><div className="rounded-xl bg-white/[.05] p-3 text-xs"><div className="font-semibold text-red-200">封面：{coverHeadline || '待补充'}{coverSubheadline ? ` / ${coverSubheadline}` : ''}</div>{coverNote && <div className="mt-1 text-stone-400">视觉建议：{coverNote}</div>}</div><div className="text-xs text-red-200">{hashtags.map(tag => `#${tag}`).join(' ')}</div></div><div className="mt-4 flex flex-wrap gap-2"><CopyButton label="复制标题" onClick={() => copy(title)}/><CopyButton label="复制正文" onClick={() => copy(body)}/><CopyButton label="复制全部文案" onClick={() => copy(fullCopy)}/><button onClick={onPublish} className="ml-auto flex items-center gap-2 rounded-xl bg-brand px-4 py-2 text-xs font-semibold"><Send size={13}/>我已发布</button></div></section>}
        {project.status === 'published' && <section className="rounded-3xl border border-emerald-100 bg-emerald-50 p-5"><div className="flex flex-wrap items-center gap-4"><CheckCircle2 className="text-emerald-600"/><div><h3 className="font-semibold text-emerald-900">已发布</h3><p className="mt-1 text-xs text-emerald-700">发布记录已保存，后续数据快照不会覆盖历史。</p></div>{project.publication ? <a href={`/data-review?publication_id=${project.publication.id}`} className="ml-auto rounded-xl bg-stone-900 px-4 py-2.5 text-xs font-semibold text-white">查看数据复盘</a> : <button onClick={onPublish} className="ml-auto rounded-xl bg-stone-900 px-4 py-2.5 text-xs font-semibold text-white">补登记发布链接</button>}</div></section>}
        {!project.ai.configured && <p className="text-center text-[11px] leading-5 text-stone-400">AI 未配置，标题、正文、封面文案和标签仍可完全手动编辑并保存。</p>}
      </section></div></>
}

function PublishModal({ project, onClose, onPublished }: { project: ContentProject; onClose: () => void; onPublished: (publication: Publication) => void }) {
  const localNow = new Date(Date.now() - new Date().getTimezoneOffset() * 60_000).toISOString().slice(0,16)
  const [url, setUrl] = useState('')
  const [publishedAt, setPublishedAt] = useState(localNow)
  const [notes, setNotes] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [publication, setPublication] = useState<Publication | null>(null)
  const [task, setTask] = useState<PublicationCollectionTask | null>(null)
  useEffect(() => {
    if (!task || ['DONE','FAILED'].includes(task.status)) return
    const timer = window.setTimeout(() => getPublicationCollectionTask(task.task_id).then(setTask).catch(err => setError(err.message)), 1200)
    return () => window.clearTimeout(timer)
  }, [task])
  const submit = async () => {
    setSaving(true); setError('')
    try {
      const next = await createPublication({ content_project_id: project.id, published_url: url, published_at: new Date(publishedAt).toISOString(), notes: notes || null })
      setPublication(next); onPublished(next)
    } catch (err) { setError((err as Error).message) } finally { setSaving(false) }
  }
  const collect = async () => {
    if (!publication) return
    setSaving(true); setError('')
    try { setTask(await startPublicationCollection(publication.id)) } catch (err) { setError((err as Error).message) } finally { setSaving(false) }
  }
  return <div className="fixed inset-0 z-50 grid place-items-center bg-black/30 p-4 backdrop-blur-sm" onMouseDown={onClose}><section className="w-full max-w-lg rounded-3xl bg-white p-6 shadow-2xl" onMouseDown={event => event.stopPropagation()}>
    <div className="flex items-start justify-between"><div><div className="eyebrow">PUBLICATION</div><h2 className="mt-1 text-xl font-bold">确认发布</h2><p className="mt-1 text-xs text-stone-400">只登记发布结果，不会替你自动发布。</p></div><button onClick={onClose} className="rounded-full bg-stone-100 p-2"><X size={16}/></button></div>
    {!publication ? <div className="mt-6 space-y-4"><label className="block text-xs font-semibold">平台<input value="小红书" disabled className="input mt-2 bg-stone-50"/></label><label className="block text-xs font-semibold">作品链接<input value={url} onChange={event => setUrl(event.target.value)} className="input mt-2" placeholder="https://www.xiaohongshu.com/explore/..."/></label><label className="block text-xs font-semibold">实际发布时间<input type="datetime-local" value={publishedAt} onChange={event => setPublishedAt(event.target.value)} className="input mt-2"/></label><label className="block text-xs font-semibold">备注<textarea value={notes} onChange={event => setNotes(event.target.value)} className="input mt-2 min-h-20" placeholder="可选"/></label>{error && <p className="rounded-xl bg-red-50 p-3 text-xs text-red-700">{error}</p>}<div className="flex justify-end gap-2"><button onClick={onClose} className="rounded-xl border border-stone-200 px-4 py-2.5 text-xs">取消</button><button onClick={submit} disabled={saving || !url || !publishedAt} className="rounded-xl bg-stone-900 px-5 py-2.5 text-xs font-semibold text-white disabled:opacity-40">{saving ? '保存中...' : '确认已发布'}</button></div></div> : <div className="mt-6"><div className="rounded-2xl bg-emerald-50 p-4"><div className="flex items-center gap-2 font-semibold text-emerald-800"><CheckCircle2 size={17}/>发布记录已经保存</div><p className="mt-2 text-xs leading-5 text-emerald-700">即使采集失败，这条发布记录也不会丢失。</p><a href={publication.canonical_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs text-emerald-800">打开作品 <ExternalLink size={11}/></a></div>{task ? <div className="mt-4 rounded-2xl bg-stone-50 p-4"><div className="flex items-center gap-2 text-sm font-semibold">{!['DONE','FAILED'].includes(task.status) && <LoaderCircle className="animate-spin" size={15}/>} {task.message}</div><div className="mt-3 h-1.5 overflow-hidden rounded-full bg-stone-200"><div className="h-full bg-brand transition-all" style={{width:`${Math.max(4,task.progress*100)}%`}}/></div>{task.error && <p className="mt-3 text-xs text-red-600">{task.error}</p>}{task.status === 'DONE' && <a href={`/data-review?publication_id=${publication.id}`} className="mt-4 inline-block rounded-xl bg-stone-900 px-4 py-2.5 text-xs font-semibold text-white">查看数据复盘</a>}</div> : <div className="mt-5"><p className="text-sm font-semibold">是否现在采集一次作品数据？</p><p className="mt-1 text-xs text-stone-400">会打开共享登录状态的 Chromium；也可稍后在数据复盘中更新或手动录入。</p><div className="mt-4 flex justify-end gap-2"><button onClick={onClose} className="rounded-xl border border-stone-200 px-4 py-2.5 text-xs">稍后</button><button onClick={collect} disabled={saving} className="rounded-xl bg-brand px-5 py-2.5 text-xs font-semibold text-white">开始采集</button></div></div>}{error && <p className="mt-4 rounded-xl bg-red-50 p-3 text-xs text-red-700">{error}</p>}</div>}
  </section></div>
}

function EditorSection({ icon: Icon, title, action, children }: { icon: typeof Type; title: string; action: React.ReactNode; children: React.ReactNode }) { return <section className="card p-5"><div className="mb-4 flex items-center gap-3"><div className="grid h-9 w-9 place-items-center rounded-xl bg-red-50 text-brand"><Icon size={17}/></div><h2 className="font-semibold">{title}</h2><div className="ml-auto">{action}</div></div>{children}</section> }
function AIButton({ disabled, loading, onClick, label }: { disabled: boolean; loading: boolean; onClick: () => void; label: string }) { return <button disabled={disabled || loading} onClick={onClick} className="flex items-center gap-1 rounded-lg border border-stone-200 px-3 py-2 text-[10px] font-semibold disabled:text-stone-300">{loading ? <LoaderCircle className="animate-spin" size={12}/> : <Sparkles size={12}/>} {disabled ? 'AI 未配置' : label}</button> }
function Brief({ label, value }: { label: string; value: string | null }) { return <div><div className="text-[10px] font-semibold text-stone-400">{label}</div><p className="mt-1 text-xs leading-5 text-stone-600">{value || '待补充'}</p></div> }
function CopyButton({ label, onClick }: { label: string; onClick: () => void }) { return <button onClick={onClick} className="flex items-center gap-1 rounded-xl bg-white/10 px-4 py-2 text-xs"><Clipboard size={12}/>{label}</button> }
