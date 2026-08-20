import {
  BarChart3, ChevronRight, CircleGauge, Home, Lightbulb, PenLine, Radar,
  Settings, Sparkles, Target, TrendingUp,
} from 'lucide-react'

export type NavKey = 'home' | 'account' | 'hot' | 'ideas' | 'create' | 'review'

const coreMenus = [
  [Home, '首页', '/social-radar', 'home'],
  [Target, '账号自查', '/account-audit', 'account'],
  [Radar, '热点播报', '/hot-radar', 'hot'],
  [Lightbulb, '选题中心', '/ideas', 'ideas'],
  [PenLine, '内容创作', '/content-create', 'create'],
  [BarChart3, '数据复盘', '/data-review', 'review'],
] as const

export default function Sidebar({ active }: { active: NavKey }) {
  return <aside className="fixed inset-y-0 left-0 z-20 hidden w-[228px] border-r border-stone-200/70 bg-[#fbfaf8] px-4 py-6 lg:flex lg:flex-col">
    <div className="mb-9 flex items-center gap-3 px-2"><div className="grid h-10 w-10 place-items-center rounded-xl bg-brand text-white shadow-lg shadow-red-200"><TrendingUp size={21}/></div><div><div className="font-bold tracking-tight">Social Radar</div><div className="text-[10px] tracking-[.14em] text-stone-400">REDNOTE INSIGHTS</div></div></div>
    <nav className="space-y-1">{coreMenus.map(([Icon, label, path, key]) => {
      const selected = active === key
      return <a key={key} href={path} className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm transition ${selected ? 'bg-red-50 font-semibold text-brand' : 'text-stone-500 hover:bg-stone-100'}`}><Icon size={18}/>{label}{selected && <ChevronRight className="ml-auto" size={15}/>}</a>
    })}</nav>
    <div className="mt-auto space-y-3">
      <div className="border-t border-stone-200 pt-3"><div className="flex items-center gap-3 rounded-xl px-3 py-2 text-xs text-stone-400"><CircleGauge size={16}/>用量中心</div><div className="flex items-center gap-3 rounded-xl px-3 py-2 text-xs text-stone-400"><Settings size={16}/>设置</div></div>
      <div className="rounded-2xl bg-stone-900 p-4 text-white"><Sparkles size={17} className="mb-3 text-red-300"/><p className="text-xs font-medium">本机数据工作台</p><p className="mt-1 text-[11px] leading-5 text-stone-400">采集与分析只在本机运行</p></div>
    </div>
  </aside>
}
