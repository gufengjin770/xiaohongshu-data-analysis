import { useEffect, useMemo, useState } from 'react'
import {
  ArrowRight, BarChart3, CheckCircle2, ExternalLink, FilePlus2, LoaderCircle,
  PencilLine, RefreshCw, Sparkles, Star, TrendingUp, X,
} from 'lucide-react'
import ReactECharts from 'echarts-for-react'
import {
  addManualSnapshot, createAIReview, createNextIdea, createRuleReview, getPublication,
  getPublicationCollectionTask, getPublications, startPublicationCollection,
} from './api'
import Sidebar from './Sidebar'
import type { ContentIdea, ContentReview, MetricSnapshot, Publication, PublicationCollectionTask, PublicationListResponse } from './types'

type Filter = 'all' | 'uncollected' | 'pending' | 'replicate' | 'normal'
const FILTERS: [Filter,string][] = [['all','全部'],['uncollected','待采集'],['pending','待复盘'],['replicate','值得复刻'],['normal','表现一般']]
const STATUS: Record<string,string> = { uncollected: '待采集', pending: '待复盘', reviewed: '已复盘' }
const METRICS = [['like_count','点赞'],['collect_count','收藏'],['comment_count','评论'],['share_count','分享'],['total_engagement','总互动']] as const
const fmt = (value: number | null | undefined) => value === null || value === undefined ? '--' : new Intl.NumberFormat('zh-CN').format(value)
const date = (value: string | null | undefined) => value ? new Intl.DateTimeFormat('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(value)) : '--'
const stars = (score: number | null | undefined) => `${'★'.repeat(score || 0)}${'☆'.repeat(5-(score || 0))}`

export default function DataReview() {
  const [data,setData] = useState<PublicationListResponse | null>(null)
  const [selected,setSelected] = useState<Publication | null>(null)
  const [filter,setFilter] = useState<Filter>('all')
  const [account,setAccount] = useState('')
  const [loading,setLoading] = useState(true)
  const [error,setError] = useState('')
  const [manual,setManual] = useState<Publication | null>(null)
  const [nextFor,setNextFor] = useState<{publication:Publication;review:ContentReview}|null>(null)
  const [task,setTask] = useState<PublicationCollectionTask|null>(null)
  const load = async () => {
    setLoading(true); setError('')
    try {
      const next = await getPublications(); setData(next)
      const requested = new URLSearchParams(location.search).get('publication_id')
      if (requested) setSelected(await getPublication(requested))
      else if (selected) setSelected(await getPublication(selected.id))
    } catch(err){ setError((err as Error).message) } finally { setLoading(false) }
  }
  useEffect(() => { load() }, [])
  useEffect(() => {
    if (!task || ['DONE','FAILED'].includes(task.status)) return
    const timer = window.setTimeout(async () => {
      try {
        const next = await getPublicationCollectionTask(task.task_id); setTask(next)
        if (next.status === 'DONE') await load()
      } catch(err){ setError((err as Error).message) }
    },1200)
    return () => window.clearTimeout(timer)
  },[task])
  const items = useMemo(() => (data?.items || []).filter(item => {
    if (account && item.idea.account_nickname !== account) return false
    if (filter === 'uncollected') return !item.latest_snapshot
    if (filter === 'pending') return item.review_status === 'pending'
    if (filter === 'replicate') return (item.rule_review?.replicate_score || 0) >= 4
    if (filter === 'normal') return !!item.rule_review && (item.rule_review.replicate_score || 0) < 4
    return true
  }),[data,filter,account])
  const beginCollection = async (publication: Publication) => { setError(''); try { setTask(await startPublicationCollection(publication.id)) } catch(err){ setError((err as Error).message) } }
  return <div className="min-h-screen"><Sidebar active="review"/><main className="lg:pl-[228px]"><div className="mx-auto max-w-[1540px] px-4 py-6 sm:px-7 lg:px-9">
    <header className="mb-6"><div className="eyebrow">DATA REVIEW</div><h1 className="mt-1 text-3xl font-bold tracking-[-.035em]">数据复盘</h1><p className="mt-1 text-sm text-stone-500">从发布结果中找到下一篇应该继续什么。</p></header>
    {error && <div className="mb-5 rounded-xl border border-red-100 bg-red-50 p-4 text-sm text-red-700">{error}<button onClick={load} className="ml-2 font-semibold underline">重新加载</button></div>}
    {task && <div className={`mb-5 rounded-2xl p-4 text-sm ${task.status==='FAILED'?'bg-red-50 text-red-700':'bg-blue-50 text-blue-700'}`}><div className="flex items-center gap-2">{!['DONE','FAILED'].includes(task.status)&&<LoaderCircle size={15} className="animate-spin"/>}{task.message}</div>{task.error&&<p className="mt-2 text-xs">{task.error}</p>}</div>}
    {loading ? <div className="grid h-80 place-items-center"><LoaderCircle className="animate-spin text-brand"/></div> : data ? <>
      <section className="grid grid-cols-2 gap-3 xl:grid-cols-4">{[['已发布',data.overview.published],['待复盘',data.overview.pending_review],['值得复刻',data.overview.worth_replicating],['本周发布',data.overview.published_this_week]].map(([label,value])=><div key={label} className="card p-5"><div className="text-xs text-stone-500">{label}</div><div className="mt-3 text-3xl font-bold">{value}</div></div>)}</section>
      <section className="mt-5 flex flex-wrap items-center gap-2"><div className="flex flex-wrap rounded-xl bg-stone-100 p-1">{FILTERS.map(([key,label])=><button key={key} onClick={()=>setFilter(key)} className={`rounded-lg px-3 py-2 text-xs ${filter===key?'bg-white font-semibold shadow-sm':'text-stone-500'}`}>{label}</button>)}</div><select value={account} onChange={event=>setAccount(event.target.value)} className="input ml-auto w-auto min-w-36"><option value="">全部账号</option>{data.accounts.map(name=><option key={name}>{name}</option>)}</select></section>
      <section className="mt-5 space-y-3">{items.length ? items.map(publication => <PublicationCard key={publication.id} publication={publication} onOpen={async()=>setSelected(await getPublication(publication.id))} onCollect={()=>beginCollection(publication)} onManual={()=>setManual(publication)}/>) : <div className="card grid min-h-64 place-items-center p-8 text-center"><div><BarChart3 className="mx-auto text-stone-300"/><h2 className="mt-4 font-semibold">当前筛选下没有发布记录</h2><p className="mt-2 text-sm text-stone-400">请先在内容创作页标记待发布，并登记真实作品链接。</p></div></div>}</section>
    </> : null}
  </div></main>
  {selected && <ReviewDrawer publication={selected} onClose={()=>setSelected(null)} onRefresh={async()=>{await load();setSelected(await getPublication(selected.id))}} onCollect={()=>beginCollection(selected)} onManual={()=>setManual(selected)} onNext={(review)=>setNextFor({publication:selected,review})}/>} 
  {manual && <ManualSnapshotModal publication={manual} onClose={()=>setManual(null)} onSaved={async()=>{setManual(null);await load();if(selected?.id===manual.id)setSelected(await getPublication(manual.id))}}/>}
  {nextFor && <NextIdeaModal publication={nextFor.publication} review={nextFor.review} onClose={()=>setNextFor(null)}/>} 
  </div>
}

function PublicationCard({publication,onOpen,onCollect,onManual}:{publication:Publication;onOpen:()=>void;onCollect:()=>void;onManual:()=>void}){
  const snapshot=publication.latest_snapshot; const review=publication.rule_review
  return <article className="card p-5"><div className="flex flex-col gap-5 xl:flex-row xl:items-center"><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h2 className="text-lg font-bold">{publication.project.title||publication.observed_title||'未命名作品'}</h2><span className="rounded-full bg-stone-100 px-2.5 py-1 text-[10px]">{STATUS[publication.review_status]}</span></div><div className="mt-2 flex flex-wrap gap-3 text-[10px] text-stone-400"><span>发布 {date(publication.published_at)}</span><span>选题 {publication.idea.total_score??'--'} 分</span><span>{publication.idea.source_topic_title?`🔥 ${publication.idea.source_topic_title}`:'无来源热点'}</span></div></div>{snapshot ? <div className="grid grid-cols-5 gap-4 text-center xl:w-[480px]">{METRICS.map(([key,label])=><div key={key}><b className={snapshot[key]===null?'text-stone-300':''}>{fmt(snapshot[key])}</b><div className="mt-1 text-[9px] text-stone-400">{label}</div></div>)}</div>:<div className="xl:w-[480px] text-center text-sm text-stone-400">暂无作品数据</div>}<div className="w-44 shrink-0">{review?<div><div className="font-semibold text-amber-500">{stars(review.replicate_score)}</div><div className="mt-1 text-xs">{review.replicate_level}</div></div>:<div className="text-xs text-stone-400">{snapshot?'等待复盘':'等待采集'}</div>}<div className="mt-3 flex gap-2"><button onClick={onCollect} className="rounded-lg border border-stone-200 px-3 py-2 text-[10px]">更新数据</button><button onClick={onOpen} className="rounded-lg bg-stone-900 px-3 py-2 text-[10px] font-semibold text-white">查看复盘</button></div><button onClick={onManual} className="mt-2 text-[10px] text-stone-400 underline">手动录入</button></div></div></article>
}

function ReviewDrawer({publication,onClose,onRefresh,onCollect,onManual,onNext}:{publication:Publication;onClose:()=>void;onRefresh:()=>void;onCollect:()=>void;onManual:()=>void;onNext:(review:ContentReview)=>void}){
  const [working,setWorking]=useState(''); const [error,setError]=useState(''); const rule=publication.reviews?.rule||publication.rule_review; const ai=publication.reviews?.ai; const snapshot=publication.latest_snapshot
  const runRule=async()=>{setWorking('rule');setError('');try{await createRuleReview(publication.id);await onRefresh()}catch(err){setError((err as Error).message)}finally{setWorking('')}}
  const runAI=async()=>{setWorking('ai');setError('');try{await createAIReview(publication.id);await onRefresh()}catch(err){setError((err as Error).message)}finally{setWorking('')}}
  const chart=(publication.snapshots||[]).map((item,index)=>({name:`#${index+1}`,互动:item.total_engagement,时间:date(item.collected_at)}))
  return <div className="fixed inset-0 z-40 bg-black/20 backdrop-blur-[2px]" onMouseDown={onClose}><aside className="thin-scroll absolute inset-y-0 right-0 w-full max-w-3xl overflow-y-auto bg-[#f7f5f2] shadow-2xl" onMouseDown={event=>event.stopPropagation()}><div className="sticky top-0 z-10 flex items-center justify-between border-b border-stone-200 bg-white/90 px-6 py-4 backdrop-blur"><div><div className="eyebrow">REVIEW DETAIL</div><h2 className="font-semibold">作品复盘</h2></div><button onClick={onClose} className="rounded-full bg-stone-100 p-2"><X size={17}/></button></div><div className="space-y-5 p-6">
    <section className="card p-5"><h1 className="text-2xl font-bold leading-9">{publication.project.title}</h1><div className="mt-3 flex flex-wrap gap-3 text-xs text-stone-400"><span>账号 {publication.idea.account_nickname||'未关联'}</span><span>发布 {date(publication.published_at)}</span><a href={publication.canonical_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-brand">打开作品 <ExternalLink size={11}/></a></div><div className="mt-5 grid gap-3 sm:grid-cols-4"><Chain label="来源热点" value={publication.idea.source_topic_title||'无来源热点'}/><Chain label="原选题" value={publication.idea.title}/><Chain label="原选题评分" value={`${publication.idea.total_score??'--'} / ${publication.idea.known_score_max}`}/><Chain label="热点跟进时机" value={publication.idea.source_topic_id?`创建 #${publication.idea.rank_at_creation??'--'} → 发布 ${publication.hotspot_on_board_at_publish?`#${publication.hotspot_rank_at_publish??'--'}`:'已下榜'}`:'不适用'}/></div></section>
    <section className="card p-5"><div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">当前数据</h3><div className="flex gap-2"><button onClick={onManual} className="rounded-lg border border-stone-200 px-3 py-2 text-[10px]"><PencilLine className="mr-1 inline" size={11}/>手动录入</button><button onClick={onCollect} className="rounded-lg bg-stone-900 px-3 py-2 text-[10px] text-white"><RefreshCw className="mr-1 inline" size={11}/>更新数据</button></div></div>{snapshot?<><div className="mt-5 grid grid-cols-5 gap-2">{METRICS.map(([key,label])=><div key={key} className="rounded-xl bg-stone-50 p-3 text-center"><b className={snapshot[key]===null?'text-stone-300':''}>{fmt(snapshot[key])}</b><div className="mt-1 text-[9px] text-stone-400">{label}</div></div>)}</div><p className="mt-3 text-[10px] text-stone-400">完整度 {Math.round(snapshot.engagement_completeness*100)}% · {snapshot.source==='manual'?'人工录入':'浏览器采集'} · {date(snapshot.collected_at)}</p></>:<div className="mt-5 rounded-xl bg-stone-50 p-6 text-center text-sm text-stone-400">暂无作品数据，请更新或手动录入。</div>}</section>
    <section className="card p-5"><h3 className="font-semibold">互动增长</h3>{chart.length>=2?<ReactECharts className="mt-4 h-56" option={{animation:false,grid:{left:42,right:18,top:22,bottom:28},tooltip:{trigger:'axis'},xAxis:{type:'category',data:chart.map(item=>item.name),axisLine:{lineStyle:{color:'#e7e5e4'}}},yAxis:{type:'value',splitLine:{lineStyle:{color:'#f5f5f4'}}},series:[{type:'line',data:chart.map(item=>item.互动),smooth:true,symbolSize:8,lineStyle:{color:'#ef4444',width:3},itemStyle:{color:'#ef4444'},areaStyle:{color:'rgba(239,68,68,.08)'}}]}}/>:<p className="mt-4 rounded-xl bg-stone-50 p-5 text-sm text-stone-400">继续积累快照后将显示增长趋势。</p>}</section>
    {rule?<><section className="card p-5"><div className="flex items-center justify-between"><h3 className="font-semibold">与账号最近作品比较</h3><span className="text-[10px] text-stone-400">只比较真实已知字段</span></div><div className="mt-4 space-y-2">{METRICS.map(([key,label])=>{const item=rule.comparisons[key];return <div key={key} className="grid grid-cols-4 rounded-xl bg-stone-50 p-3 text-xs"><b>{label}</b><span>当前 {fmt(item?.current)}</span><span>近期均值 {fmt(item?.recent_average)}</span><span className={item?.delta_percent!==null&&item?.delta_percent>0?'text-emerald-600':'text-stone-500'}>{item?.rank?`#${item.rank}/${item.sample_size}`:'--'} {item?.delta_percent!==null&&item?.delta_percent!==undefined?`${item.delta_percent>0?'+':''}${item.delta_percent}%`:''}</span></div>})}</div></section><section className="card p-5"><div className="eyebrow">DATA FINDINGS</div><h3 className="mt-1 font-semibold">数据结论</h3><div className="mt-4 grid gap-3 sm:grid-cols-2"><Finding title="表现亮点" items={rule.strengths} good/><Finding title="需要关注" items={rule.weaknesses}/></div><div className="mt-5 rounded-2xl bg-stone-900 p-5 text-white"><div className="text-xl text-amber-400">{stars(rule.replicate_score)}</div><h4 className="mt-1 font-semibold">{rule.replicate_level}</h4><div className="mt-3 space-y-1 text-xs leading-5 text-stone-400">{rule.evidence.map((line,index)=><p key={index}>• {line}</p>)}</div><div className="mt-3 text-[10px] text-stone-500">复盘完整度 {Math.round(rule.review_completeness*100)}%</div></div></section></>:<section className="card p-6 text-center"><TrendingUp className="mx-auto text-red-300"/><h3 className="mt-3 font-semibold">生成透明的规则复盘</h3><p className="mt-2 text-sm text-stone-400">基于最新快照与账号最近作品比较，不依赖 AI。</p><button onClick={runRule} disabled={!snapshot||working==='rule'} className="mt-4 rounded-xl bg-stone-900 px-5 py-3 text-xs font-semibold text-white disabled:opacity-40">{working==='rule'?'计算中...':'开始数据复盘'}</button></section>}
    <section className="card p-5"><div className="flex flex-wrap items-center gap-3"><Sparkles className="text-violet-500"/><div><h3 className="font-semibold">AI 深度复盘</h3><p className="mt-1 text-xs text-stone-400">与上方规则数据结论分开，仅在主动点击时调用。</p></div><button onClick={runAI} disabled={!rule||!publication.ai?.configured||working==='ai'} className="ml-auto rounded-xl border border-stone-200 px-4 py-2.5 text-xs font-semibold disabled:text-stone-300">{publication.ai?.configured?(working==='ai'?'分析中...':'开始 AI 复盘'):'AI 未配置'}</button></div>{ai&&<div className="mt-4 rounded-xl bg-violet-50 p-4"><p className="text-sm leading-6 text-violet-900">{ai.summary}</p><div className="mt-3 space-y-1 text-xs text-violet-700">{ai.next_actions.map((item,index)=><p key={index}>• {item}</p>)}</div></div>}</section>
    {rule&&<section className="rounded-3xl bg-brand p-5 text-white"><div className="flex flex-wrap items-center gap-4"><FilePlus2/><div><div className="eyebrow text-red-100">NEXT IDEA</div><h3 className="font-semibold">把真实结果带回下一篇选题</h3><p className="mt-1 text-xs text-red-100">{(ai?.next_idea||rule.next_idea)?.title}</p></div><button onClick={()=>onNext(ai||rule)} className="ml-auto rounded-xl bg-white px-4 py-2.5 text-xs font-semibold text-brand">生成下一篇选题</button></div></section>}
    {error&&<p className="rounded-xl bg-red-50 p-3 text-xs text-red-700">{error}</p>}
  </div></aside></div>
}

function Finding({title,items,good=false}:{title:string;items:{finding:string;evidence:string}[];good?:boolean}){return <div className={`rounded-2xl p-4 ${good?'bg-emerald-50':'bg-amber-50'}`}><h4 className="text-sm font-semibold">{title}</h4>{items.length?<div className="mt-3 space-y-3">{items.map((item,index)=><div key={index}><p className="text-xs font-semibold">{item.finding}</p><p className="mt-1 text-[10px] leading-5 text-stone-500">{item.evidence}</p></div>)}</div>:<p className="mt-3 text-xs text-stone-400">当前没有触发对应规则</p>}</div>}
function Chain({label,value}:{label:string;value:string}){return <div className="rounded-xl bg-stone-50 p-3"><div className="text-[9px] text-stone-400">{label}</div><div className="mt-1 text-xs font-semibold leading-5">{value}</div></div>}

function ManualSnapshotModal({publication,onClose,onSaved}:{publication:Publication;onClose:()=>void;onSaved:()=>void}){
  const [values,setValues]=useState<Record<string,string>>({like_count:'',collect_count:'',comment_count:'',share_count:''}); const [saving,setSaving]=useState(false); const [error,setError]=useState('')
  const submit=async()=>{setSaving(true);setError('');try{const payload=Object.fromEntries(Object.entries(values).map(([key,value])=>[key,value===''?null:Number(value)]));await addManualSnapshot(publication.id,{...payload,collected_at:new Date().toISOString()});await onSaved()}catch(err){setError((err as Error).message)}finally{setSaving(false)}}
  return <Modal title="录入数据" onClose={onClose}><p className="mb-4 text-xs text-stone-400">每次保存都会新增快照，不会修改历史记录。</p><div className="grid grid-cols-2 gap-3">{METRICS.slice(0,4).map(([key,label])=><label key={key} className="text-xs font-semibold">{label}<input type="number" min="0" value={values[key]} onChange={event=>setValues(current=>({...current,[key]:event.target.value}))} className="input mt-2" placeholder="未获取可留空"/></label>)}</div>{error&&<p className="mt-4 text-xs text-red-600">{error}</p>}<div className="mt-5 flex justify-end gap-2"><button onClick={onClose} className="rounded-xl border border-stone-200 px-4 py-2.5 text-xs">取消</button><button onClick={submit} disabled={saving||Object.values(values).every(value=>value==='')} className="rounded-xl bg-stone-900 px-5 py-2.5 text-xs font-semibold text-white disabled:opacity-40">保存快照</button></div></Modal>
}

function NextIdeaModal({publication,review,onClose}:{publication:Publication;review:ContentReview;onClose:()=>void}){
  const suggestion=review.next_idea; const [title,setTitle]=useState(suggestion?.title||''); const [angle,setAngle]=useState(suggestion?.angle||''); const [saving,setSaving]=useState(false); const [error,setError]=useState(''); const [created,setCreated]=useState<ContentIdea|null>(null)
  const submit=async()=>{setSaving(true);setError('');try{setCreated(await createNextIdea(publication.id,{review_id:review.id,title,angle}))}catch(err){setError((err as Error).message)}finally{setSaving(false)}}
  return <Modal title="生成下一篇选题" onClose={onClose}>{created?<div className="text-center"><CheckCircle2 className="mx-auto text-emerald-500"/><h3 className="mt-3 font-semibold">已加入选题中心</h3><p className="mt-2 text-sm text-stone-500">{created.title}</p><div className="mt-5 flex justify-center gap-2"><a href={`/ideas?idea_id=${created.id}`} className="rounded-xl border border-stone-200 px-4 py-2.5 text-xs">查看选题</a><a href={`/content-create?idea_id=${created.id}`} className="rounded-xl bg-stone-900 px-4 py-2.5 text-xs font-semibold text-white">开始创作 <ArrowRight className="inline" size={11}/></a></div></div>:<><p className="mb-4 text-xs leading-5 text-stone-400">新选题将记录来源复盘、原作品和父选题，形成可追溯的系列关系。</p><label className="text-xs font-semibold">选题标题<input value={title} onChange={event=>setTitle(event.target.value)} className="input mt-2"/></label><label className="mt-4 block text-xs font-semibold">内容角度<textarea value={angle} onChange={event=>setAngle(event.target.value)} className="input mt-2 min-h-24"/></label>{error&&<p className="mt-4 text-xs text-red-600">{error}</p>}<div className="mt-5 flex justify-end gap-2"><button onClick={onClose} className="rounded-xl border border-stone-200 px-4 py-2.5 text-xs">取消</button><button onClick={submit} disabled={saving||!title.trim()} className="rounded-xl bg-brand px-5 py-2.5 text-xs font-semibold text-white disabled:opacity-40">加入选题中心</button></div></>}</Modal>
}

function Modal({title,onClose,children}:{title:string;onClose:()=>void;children:React.ReactNode}){return <div className="fixed inset-0 z-50 grid place-items-center bg-black/30 p-4 backdrop-blur-sm" onMouseDown={onClose}><section className="w-full max-w-lg rounded-3xl bg-white p-6 shadow-2xl" onMouseDown={event=>event.stopPropagation()}><div className="mb-5 flex items-center justify-between"><h2 className="text-xl font-bold">{title}</h2><button onClick={onClose} className="rounded-full bg-stone-100 p-2"><X size={16}/></button></div>{children}</section></div>}
