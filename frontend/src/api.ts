import type { AnalysisTask, ContentIdea, ContentProject, ContentReview, Dashboard, GeneratedCover, GeneratedHashtag, GeneratedTitle, HomeDashboard, HotboardResponse, HotboardTopicDetail, HotspotAIResponse, HotspotAITask, HotspotAnalysis, HotspotTask, IdeaDraft, IdeaListResponse, MetricSnapshot, Note, Publication, PublicationCollectionTask, PublicationListResponse } from './types'

export class ApiError extends Error {
  status: number
  detail: unknown
  constructor(message: string, status: number, detail: unknown) { super(message); this.status = status; this.detail = detail }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    const detail = body.detail
    const message = detail?.[0]?.msg || detail?.message || (typeof detail === 'string' ? detail : null) || `请求失败 (${response.status})`
    throw new ApiError(message, response.status, detail)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export const getLatestDashboard = () => request<Dashboard>('/api/dashboard/latest')
export const getHomeDashboard = () => request<HomeDashboard>('/api/home')
export const getDashboard = (id: string) => request<Dashboard>(`/api/dashboard/${encodeURIComponent(id)}`)
export const getNote = (id: string) => request<Note>(`/api/notes/${encodeURIComponent(id)}`)
export const getTask = (id: string) => request<AnalysisTask>(`/api/tasks/${encodeURIComponent(id)}`)
export const startAnalysis = (profile_url: string, max_notes: number) => request<AnalysisTask>('/api/analysis', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ profile_url, max_notes }),
})
export const getHotboard = (refresh = false) => request<HotboardResponse>(`/api/hotboard/xiaohongshu${refresh ? '?refresh=true' : ''}`)
export const getHotboardTopic = (id: string) => request<HotboardTopicDetail>(`/api/hotboard/xiaohongshu/topics/${encodeURIComponent(id)}`)
export const startHotspotAnalysis = (id: string) => request<HotspotTask>(`/api/hotspots/${encodeURIComponent(id)}/analysis`, { method: 'POST' })
export const getHotspotTask = (id: string) => request<HotspotTask>(`/api/hotspots/tasks/${encodeURIComponent(id)}`)
export const getHotspotAnalysis = (id: string) => request<HotspotAnalysis>(`/api/hotspots/${encodeURIComponent(id)}/analysis`)
export const getHotspotAIAnalysis = (id: string) => request<HotspotAIResponse>(`/api/hotspots/${encodeURIComponent(id)}/ai-analysis`)
export const startHotspotAIAnalysis = (id: string) => request<HotspotAITask>(`/api/hotspots/${encodeURIComponent(id)}/ai-analysis`, { method: 'POST' })
export const getHotspotAITask = (id: string) => request<HotspotAITask>(`/api/hotspots/ai-tasks/${encodeURIComponent(id)}`)
export const getIdeas = (params: Record<string, string> = {}) => {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value))
  return request<IdeaListResponse>(`/api/ideas${query.size ? `?${query}` : ''}`)
}
export const getIdea = (id: string) => request<ContentIdea>(`/api/ideas/${encodeURIComponent(id)}`)
export const createManualIdea = (draft: IdeaDraft) => request<ContentIdea>('/api/ideas', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...draft, source_type: 'manual' }),
})
export const createHotspotIdea = (draft: IdeaDraft & { topic_id: string }) => request<ContentIdea>('/api/ideas/from-hotspot', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(draft),
})
export const updateIdea = (id: string, changes: Record<string, unknown>) => request<ContentIdea>(`/api/ideas/${encodeURIComponent(id)}`, {
  method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(changes),
})
export const rescoreIdea = (id: string) => request<ContentIdea>(`/api/ideas/${encodeURIComponent(id)}/score`, { method: 'POST' })
export const getIdeaHistory = (id: string) => request<{ items: unknown[] }>(`/api/ideas/${encodeURIComponent(id)}/history`)
export const getContentProjects = () => request<{ items: ContentProject[] }>('/api/content-projects')
export const getContentProjectByIdea = (ideaId: string) => request<ContentProject>(`/api/content-projects/by-idea/${encodeURIComponent(ideaId)}`)
export const createContentProject = (ideaId: string) => request<ContentProject>(`/api/content-projects/from-idea/${encodeURIComponent(ideaId)}`, { method: 'POST' })
export const updateContentProject = (id: string, changes: Record<string, unknown>) => request<ContentProject>(`/api/content-projects/${encodeURIComponent(id)}`, {
  method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(changes),
})
const generateContent = <T>(id: string, type: 'titles' | 'body' | 'cover' | 'hashtags', title_style?: string) => request<T>(`/api/content-projects/${encodeURIComponent(id)}/generate-${type}`, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title_style: title_style || null }),
})
export const generateTitles = (id: string, style: string) => generateContent<{ titles: GeneratedTitle[] }>(id, 'titles', style)
export const generateBody = (id: string, style: string) => generateContent<{ body: string }>(id, 'body', style)
export const generateCover = (id: string, style: string) => generateContent<{ cover_texts: GeneratedCover[] }>(id, 'cover', style)
export const generateHashtags = (id: string, style: string) => generateContent<{ hashtags: GeneratedHashtag[] }>(id, 'hashtags', style)

export const createPublication = (payload: { content_project_id: string; published_url: string; published_at: string; notes?: string | null }) => request<Publication>('/api/publications', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
})
export const getPublications = () => request<PublicationListResponse>('/api/publications')
export const getPublication = (id: string) => request<Publication>(`/api/publications/${encodeURIComponent(id)}`)
export const startPublicationCollection = (id: string) => request<PublicationCollectionTask>(`/api/publications/${encodeURIComponent(id)}/collect`, { method: 'POST' })
export const getPublicationCollectionTask = (id: string) => request<PublicationCollectionTask>(`/api/publications/collection-tasks/${encodeURIComponent(id)}`)
export const addManualSnapshot = (id: string, payload: Record<string, number | string | null>) => request<MetricSnapshot>(`/api/publications/${encodeURIComponent(id)}/snapshots`, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
})
export const createRuleReview = (id: string) => request<ContentReview>(`/api/publications/${encodeURIComponent(id)}/review`, { method: 'POST' })
export const createAIReview = (id: string) => request<ContentReview>(`/api/publications/${encodeURIComponent(id)}/ai-review`, { method: 'POST' })
export const createNextIdea = (id: string, payload: Record<string, unknown>) => request<ContentIdea>(`/api/publications/${encodeURIComponent(id)}/next-idea`, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
})
