import { useEffect, useState } from 'react'
import { AlertTriangle, LoaderCircle, Sparkles, X } from 'lucide-react'
import { ApiError, createHotspotIdea, createManualIdea } from './api'
import type { AIContentIdea, AssetReadiness, ContentIdea, DifferentiationLevel, HotboardTopic, IdeaDraft } from './types'

const CATEGORIES = ['AI科技', '职场', '校园教育', '美食', '旅行', '美妆', '穿搭', '情感', '生活方式', '摄影', '其他']

export default function IdeaModal({ open, topic, aiIdea, onClose, onCreated }: {
  open: boolean; topic?: HotboardTopic | null; aiIdea?: AIContentIdea | null
  onClose: () => void; onCreated: (idea: ContentIdea) => void
}) {
  const [title, setTitle] = useState('')
  const [account, setAccount] = useState('')
  const [category, setCategory] = useState('其他')
  const [angle, setAngle] = useState('')
  const [audience, setAudience] = useState('')
  const [pain, setPain] = useState('')
  const [value, setValue] = useState('')
  const [hook, setHook] = useState('')
  const [outline, setOutline] = useState('')
  const [asset, setAsset] = useState<AssetReadiness>('unknown')
  const [difference, setDifference] = useState<DifferentiationLevel>('unknown')
  const [notes, setNotes] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [duplicate, setDuplicate] = useState<ContentIdea | null>(null)

  useEffect(() => {
    if (!open) return
    setTitle(aiIdea?.title || topic?.title || '')
    setCategory(topic?.category || '其他')
    setAngle(aiIdea?.angle || '')
    setHook(aiIdea?.hook || '')
    setOutline((aiIdea?.outline || []).join('\n'))
    setValue(aiIdea?.why_this_angle || '')
    setAudience(''); setPain(''); setAccount(''); setAsset('unknown'); setDifference('unknown'); setNotes(''); setError(''); setDuplicate(null)
  }, [open, topic?.id, aiIdea?.title])

  if (!open) return null
  const submit = async (force = false) => {
    setSaving(true); setError('')
    const draft: IdeaDraft = {
      title: title.trim(), account_nickname: account.trim() || null, primary_category: category,
      angle: angle.trim() || null, target_audience: audience.trim() || null, user_pain_point: pain.trim() || null,
      core_value: value.trim() || null, hook: hook.trim() || null, outline: outline.split('\n').map(line => line.trim()).filter(Boolean),
      content_format: aiIdea?.format || null, asset_readiness: asset, differentiation_level: difference,
      notes: notes.trim() || null, generated_by_ai: !!aiIdea,
    }
    try {
      const created = topic ? await createHotspotIdea({ ...draft, topic_id: topic.id, force }) : await createManualIdea(draft)
      onCreated(created)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && typeof err.detail === 'object' && err.detail) {
        setDuplicate((err.detail as { existing?: ContentIdea }).existing || null)
      } else setError((err as Error).message)
    } finally { setSaving(false) }
  }

  return <div className="fixed inset-0 z-[70] grid place-items-center bg-black/30 p-4 backdrop-blur-[2px]" onMouseDown={onClose}><div className="thin-scroll max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-3xl bg-[#fcfbf9] shadow-2xl" onMouseDown={event => event.stopPropagation()}>
    <div className="sticky top-0 z-10 flex items-center justify-between border-b border-stone-100 bg-[#fcfbf9]/95 px-6 py-5 backdrop-blur"><div><div className="eyebrow">ADD IDEA</div><h2 className="mt-1 text-xl font-bold">{topic ? '加入选题中心' : '新建选题'}</h2></div><button onClick={onClose} className="rounded-full bg-stone-100 p-2 text-stone-500"><X size={18}/></button></div>
    <div className="space-y-4 p-6">
      {topic && <div className="rounded-2xl bg-red-50 p-4"><div className="text-[10px] font-semibold text-red-400">来源热点</div><div className="mt-1 text-sm font-semibold text-red-800">🔥 {topic.title}</div><div className="mt-1 text-xs text-red-500">#{topic.rank} · {topic.hot_value || '热度未提供'} · {topic.trend.status}</div></div>}
      <Field label="选题标题 *"><input required value={title} onChange={e => setTitle(e.target.value)} className="input" placeholder="这篇内容具体要做什么？"/></Field>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="所属账号"><input value={account} onChange={e => setAccount(e.target.value)} className="input" placeholder="留空则使用最近账号自查"/></Field><Field label="分类"><select value={category} onChange={e => setCategory(e.target.value)} className="input">{CATEGORIES.map(item => <option key={item}>{item}</option>)}</select></Field></div>
      <Field label="内容角度"><textarea value={angle} onChange={e => setAngle(e.target.value)} className="input min-h-20 resize-y" placeholder="你准备从哪个不同角度切入？"/></Field>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="目标用户"><input value={audience} onChange={e => setAudience(e.target.value)} className="input" placeholder="这篇内容写给谁？"/></Field><Field label="用户痛点"><input value={pain} onChange={e => setPain(e.target.value)} className="input" placeholder="他们正遇到什么问题？"/></Field></div>
      <Field label="核心价值"><input value={value} onChange={e => setValue(e.target.value)} className="input" placeholder="看完能获得什么？"/></Field>
      <Field label="建议 Hook"><input value={hook} onChange={e => setHook(e.target.value)} className="input" placeholder="第一句话如何抓住注意力？"/></Field>
      <Field label="初步结构"><textarea value={outline} onChange={e => setOutline(e.target.value)} className="input min-h-24 resize-y" placeholder={'每行一个步骤\n1. 痛点\n2. 方法\n3. 效果'}/></Field>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="素材准备"><select value={asset} onChange={e => setAsset(e.target.value as AssetReadiness)} className="input"><option value="ready">素材已齐全 · 20分</option><option value="partial">已有部分素材 · 15分</option><option value="minor">需要少量准备 · 12分</option><option value="major">需要大量准备 · 6分</option><option value="unknown">暂不确定 · 10分</option></select></Field><Field label="差异化判断"><select value={difference} onChange={e => setDifference(e.target.value as DifferentiationLevel)} className="input"><option value="unknown">暂不确定 · 暂未评分</option><option value="clear">明显差异化 · 20分</option><option value="some">有一定差异 · 14分</option><option value="homogeneous">比较同质 · 7分</option></select></Field></div>
      <Field label="备注"><textarea value={notes} onChange={e => setNotes(e.target.value)} className="input min-h-20 resize-y" placeholder="需要补拍、补录或验证的事项"/></Field>
      {duplicate && <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4"><div className="flex gap-2 text-sm font-semibold text-amber-800"><AlertTriangle size={17}/>这个热点下已经存在相似选题</div><p className="mt-2 text-xs text-amber-700">{duplicate.title}</p><div className="mt-3 flex gap-2"><a href={`/ideas?idea_id=${duplicate.id}`} className="rounded-lg border border-amber-300 bg-white px-3 py-2 text-xs font-semibold text-amber-800">查看已有选题</a><button onClick={() => submit(true)} disabled={saving} className="rounded-lg bg-amber-800 px-3 py-2 text-xs font-semibold text-white">仍然创建</button></div></div>}
      {error && <div className="rounded-xl border border-red-100 bg-red-50 p-3 text-sm text-red-700">选题保存失败：{error} <button onClick={() => submit()} className="ml-2 font-semibold underline">重新尝试</button></div>}
      <div className="flex justify-end gap-3 border-t border-stone-100 pt-5"><button onClick={onClose} className="rounded-xl border border-stone-200 px-5 py-3 text-sm">取消</button><button onClick={() => submit()} disabled={!title.trim() || saving} className="flex items-center gap-2 rounded-xl bg-stone-900 px-6 py-3 text-sm font-semibold text-white disabled:opacity-50">{saving ? <LoaderCircle className="animate-spin" size={16}/> : <Sparkles size={16}/>}加入选题</button></div>
    </div>
  </div></div>
}

function Field({ label, children }: { label: string; children: React.ReactNode }) { return <label className="block"><span className="mb-2 block text-xs font-semibold text-stone-600">{label}</span>{children}</label> }
