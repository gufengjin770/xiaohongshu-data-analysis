export type MaybeNumber = number | null

export interface Profile {
  user_id: string | null; red_id: string | null; nickname: string | null; avatar_url: string | null
  description: string | null; ip_location: string | null; tags: string[]
  following_count: MaybeNumber; followers_count: MaybeNumber; likes_collects_count: MaybeNumber
}

export interface Comment {
  comment_id: string | null; author: string | null; content: string | null; date_display: string | null
  location: string | null; like_count: MaybeNumber; reply_count: MaybeNumber
}

export interface Note {
  rank: number; note_id: string | null; cover_url: string | null; type: 'image' | 'video' | 'unknown'
  title: string | null; description: string | null; description_preview: string | null
  publish_time: string | null; publish_display: string | null; publish_location: string | null
  like_count: MaybeNumber; collect_count: MaybeNumber; comment_count: MaybeNumber; share_count: MaybeNumber
  interaction_count: MaybeNumber; interaction_known_count: number; data_completeness: number
  hashtags: string[]; canonical_url: string | null; detail_available: boolean
  loaded_comments_count: number; comments: Comment[]
}

export interface GroupMetrics {
  count: number; avg_like: MaybeNumber; avg_collect: MaybeNumber; avg_comment: MaybeNumber; avg_share: MaybeNumber
  avg_interaction: MaybeNumber; median_interaction: MaybeNumber; interaction_known_count: number
  [key: string]: string | number | null
}

export interface FeatureMetric { count: number; ratio: number }
export interface Dashboard {
  meta: { analysis_id: string; generated_at: string; analysis_timezone: string; source_collected_at: string | null; sample_note_count: number }
  profile: Profile
  overview: Record<string, number | null>
  top_notes: Note[]
  content_types: Record<'image' | 'video' | 'unknown', GroupMetrics>
  publish_time_analysis: GroupMetrics[]
  weekday_analysis: GroupMetrics[]
  title_analysis: Record<string, number | null | FeatureMetric>
  hashtag_analysis: { tag: string; count: number; ratio: number }[]
  scatter: { note_id: string | null; title: string | null; x: number; y: number; interaction_count: MaybeNumber; type: string }[]
  notes: Note[]
}

export type TaskStatus = 'PENDING' | 'CHECKING_LOGIN' | 'WAITING_LOGIN' | 'COLLECTING_PROFILE' | 'COLLECTING_NOTES' | 'COLLECTING_DETAILS' | 'ANALYZING' | 'DONE' | 'FAILED' | 'PAUSED_AUTH_REQUIRED'
export interface AnalysisTask { task_id: string; status: TaskStatus; message: string; current: number; total: number; progress: number; result: string | null; error_stage: string | null; error: string | null }

export interface HotboardTopic {
  id: string; rank: number; title: string; hot_value: string | null; hot_value_numeric: number | null
  url: string | null; cover: string | null; tag: string | null; extra: Record<string, unknown>
  category: string; secondary_categories: string[]; keywords: string[]; trend: HotTrend
  has_history: boolean; has_analysis: boolean
}
export type TrendStatus = 'new' | 'fast_rising' | 'rising' | 'stable' | 'falling'
export interface HotTrend {
  current_rank: number | null; previous_rank: number | null; rank_change: number | null
  current_hot_value: number | null; current_hot_value_raw: string | null
  previous_hot_value: number | null; previous_hot_value_raw: string | null
  hot_change_percent: number | null; one_hour_change_percent: number | null; one_hour_snapshot_at: string | null
  first_seen_at: string | null; last_seen_at: string | null; snapshot_count: number; duration_hours: number | null; status: TrendStatus
}
export interface HotboardResponse {
  platform: string; source: string; source_update_time: string | null; fetched_at: string
  cached: boolean; stale: boolean; warning: string | null; count: number
  categories: { name: string; count: number }[]; items: HotboardTopic[]
  trend_focus: { fastest_rising: HotboardTopic[]; new_on_board: HotboardTopic[]; persistent: HotboardTopic[] }
  overview: { topic_count: number; rising_count: number; trend_status_counts: Record<string, number>; category_count: number; highest_hot_value: string | null; leading_category: string | null; historical_snapshots: number }
  ai: { configured: boolean; provider: string | null; model: string | null; message: string }
}
export interface HotspotNote {
  note_id: string | null; title: string | null; cover_url: string | null; type: string; canonical_url: string | null
  author_name: string | null; author_user_id: string | null; author_url: string | null
  like_count: MaybeNumber; collect_count: MaybeNumber; comment_count: MaybeNumber; share_count: MaybeNumber
  interaction_count: MaybeNumber; publish_display: string | null; publish_time: string | null
  publish_location: string | null; description: string | null; hashtags: string[]; comments: Comment[]; detail_status: string; error: string | null
}
export interface HotspotAuthor {
  author_key: string; author_user_id: string | null; author_name: string | null; author_url: string | null
  note_count: number; known_interaction_notes: number; total_interaction: MaybeNumber; avg_interaction: MaybeNumber; avg_like: MaybeNumber
}
export interface HotspotAnalysis {
  topic_id: string; title: string; source_url: string; opened_url: string | null; collected_at: string
  requested_search_notes: number; requested_detail_notes: number; actual_search_notes: number; actual_detail_notes: number
  notes: HotspotNote[]; authors: HotspotAuthor[]; warnings: string[]
}
export interface HotboardTopicDetail {
  id: string; title: string; url: string | null; cover: string | null; category: string; secondary_categories: string[]; keywords: string[]
  first_seen_at: string; last_seen_at: string
  history: { rank: number | null; hot_value: string | null; hot_value_numeric: number | null; source_update_time: string | null; fetched_at: string }[]
  trend: HotTrend; analysis: HotspotAnalysis | null; ai: HotboardResponse['ai']
}
export interface HotspotTask {
  task_id: string; topic_id: string; title: string; status: string; message: string; current: number; total: number
  progress: number; result_topic_id: string | null; error: string | null; created_at: string; updated_at: string
}

export interface AIHotspotPatterns {
  hotspot_summary: string; why_it_is_working: string[]; popular_content_patterns: string[]
  title_patterns: string[]; hook_patterns: string[]; common_hashtags: string[]; content_formats: string[]
  saturation: 'low' | 'medium' | 'high'; opportunity_gaps: string[]
}
export interface AIAccountMatch {
  account_match_score: number; match_level: 'low' | 'medium' | 'high'; match_reasons: string[]
  risks: string[]; recommended_strategy: string
}
export interface AIContentIdea {
  title: string; angle: string; why_this_angle: string; hook: string; format: 'image' | 'video' | 'either'
  outline: string[]; reference_pattern: string
}
export interface HotspotAIResult { hotspot: AIHotspotPatterns; account_match: AIAccountMatch | null; content_ideas: AIContentIdea[] }
export interface HotspotAIResponse {
  configured: boolean; provider: string | null; model: string | null; message: string
  status: 'not_analyzed' | 'not_configured' | 'ready' | 'done'; analysis: HotspotAIResult | null
  cached?: boolean; created_at?: string; sample_note_count: number; account_name: string | null
}
export interface HotspotAITask {
  task_id: string; topic_id: string; status: string; message: string; progress: number; cached: boolean
  error: string | null; created_at: string; updated_at: string
}

export type IdeaStatus = 'idea' | 'planned' | 'creating' | 'ready' | 'published' | 'archived'
export type AssetReadiness = 'ready' | 'partial' | 'minor' | 'major' | 'unknown'
export type DifferentiationLevel = 'clear' | 'some' | 'homogeneous' | 'unknown'
export type IdeaScoreKey = 'opportunity' | 'user_demand' | 'account_match' | 'asset_readiness' | 'differentiation'
export interface IdeaScoreReason { source: 'rule' | 'ai' | 'manual'; limited: boolean; base_score?: number | null; reasons: string[] }
export interface ContentIdea {
  id: string; title: string; account_id: string | null; account_nickname: string | null
  source_type: 'hotspot' | 'manual' | 'ai' | 'viral_note' | 'review'; source_topic_id: string | null
  source_review_id: string | null; source_publication_id: string | null; parent_idea_id: string | null
  source_topic_title: string | null; source_url: string | null; primary_category: string; secondary_categories: string[]
  idea_type: string | null; target_audience: string | null; user_pain_point: string | null; core_value: string | null
  angle: string | null; hook: string | null; outline: string[]; content_format: string | null; generated_by_ai: boolean
  rank_at_creation: number | null; hot_value_at_creation: string | null; hot_value_numeric_at_creation: number | null; trend_at_creation: TrendStatus | null
  scores: Record<IdeaScoreKey, number | null>; total_score: number | null; score_completeness: number; known_score_max: number
  score_reason: Record<IdeaScoreKey, IdeaScoreReason>; score_sources: Record<IdeaScoreKey, 'rule' | 'ai' | 'manual'>
  score_overrides: Partial<Record<IdeaScoreKey, number>>; asset_readiness: AssetReadiness; differentiation_level: DifferentiationLevel
  recommendation: 'strong_recommend' | 'recommend' | 'consider' | 'low_priority' | 'pending_data'
  status: IdeaStatus; priority: string; notes: string | null; created_at: string; updated_at: string
  current_hotspot: { on_board: boolean; status: TrendStatus | 'off_board'; rank: number | null; hot_value: string | null; hot_value_numeric?: number | null; trend: TrendStatus | 'off_board'; rank_change?: number | null; hot_change_percent?: number | null } | null
  hotspot_alert: 'falling' | 'off_board' | null
  source_research: { note_count: number; detail_note_count: number; author_count: number } | null
  has_content_project: boolean; content_project_id: string | null; content_project_status: ContentProjectStatus | null
}
export interface IdeaListResponse {
  items: ContentIdea[]
  summary: { all: number; high_priority: number; pending_creation: number; creating: number }
  today_priority: ContentIdea[]
}
export interface IdeaDraft {
  title: string; account_id?: string | null; account_nickname?: string | null; primary_category?: string
  secondary_categories?: string[]; target_audience?: string | null; user_pain_point?: string | null; core_value?: string | null
  angle?: string | null; hook?: string | null; outline?: string[]; content_format?: string | null
  asset_readiness: AssetReadiness; differentiation_level?: DifferentiationLevel; notes?: string | null
  status?: IdeaStatus; generated_by_ai?: boolean; topic_id?: string; force?: boolean
}

export type ContentProjectStatus = 'draft' | 'editing' | 'ready' | 'published' | 'archived'
export interface ContentProject {
  id: string; idea_id: string; account_id: string | null; platform: 'xiaohongshu'
  title: string; body: string; cover_headline: string; cover_subheadline: string; cover_note: string
  hashtags: string[]; title_style: '真实体验' | '干货教程' | '清单' | '实测' | '避坑' | '观点'
  status: ContentProjectStatus; created_at: string; updated_at: string; content_completeness: number
  idea: ContentIdea; created?: boolean
  reference_samples: { title: string | null; like_count: number | null; collect_count: number | null; comment_count: number | null }[]
  ai: { configured: boolean; provider: string | null; model: string | null; message: string }
  publication: PublicationSummary | null
}
export interface PublicationSummary {
  id: string; published_url: string; canonical_url: string; published_at: string; status: PublicationStatus; last_collected_at: string | null
}
export type PublicationStatus = 'published' | 'collecting' | 'collected' | 'collection_failed' | 'archived'
export interface MetricSnapshot {
  id: number; publication_id: string; like_count: MaybeNumber; collect_count: MaybeNumber; comment_count: MaybeNumber; share_count: MaybeNumber
  total_engagement: MaybeNumber; engagement_completeness: number; view_count: MaybeNumber; impression_count: MaybeNumber; follower_gain: MaybeNumber
  source: 'browser' | 'manual'; collected_at: string; created_at: string
}
export interface MetricComparison {
  current: MaybeNumber; recent_average: MaybeNumber; delta_percent: MaybeNumber; rank: number | null; sample_size: number; baseline_size: number
}
export interface ReviewFinding { finding: string; evidence: string }
export interface ContentReview {
  id: string; publication_id: string; review_type: 'rule' | 'ai'; input_hash: string
  replicate_score: number | null; replicate_level: string | null; review_completeness: number; summary: string | null
  strengths: ReviewFinding[]; weaknesses: ReviewFinding[]; evidence: string[]; comparisons: Record<string, MetricComparison>
  next_actions: string[]; next_idea: { title: string; angle: string; reason: string } | null
  ai_provider: string | null; ai_model: string | null; created_at: string; updated_at: string; cached?: boolean
}
export interface Publication {
  id: string; content_project_id: string; idea_id: string; account_id: string | null; platform: 'xiaohongshu'
  published_url: string; canonical_url: string; platform_note_id: string | null; published_at: string; notes: string | null
  status: PublicationStatus; first_collected_at: string | null; last_collected_at: string | null; last_collection_error: string | null
  observed_title: string | null; observed_description: string | null; observed_hashtags: string[]; observed_publish_display: string | null; observed_content_type: string | null
  hotspot_on_board_at_publish: number | null; hotspot_rank_at_publish: number | null; hotspot_value_at_publish: string | null; hotspot_trend_at_publish: string | null
  created_at: string; updated_at: string; project: ContentProject; idea: ContentIdea
  latest_snapshot: MetricSnapshot | null; snapshot_count: number; rule_review: ContentReview | null; review_status: 'uncollected' | 'pending' | 'reviewed'
  snapshots?: MetricSnapshot[]; reviews?: { rule: ContentReview | null; ai: ContentReview | null }
  ai?: { configured: boolean; provider: string | null; model: string | null; message: string }; created?: boolean
}
export interface PublicationListResponse {
  items: Publication[]; overview: { published: number; pending_review: number; worth_replicating: number; published_this_week: number }
  accounts: string[]; ai: { configured: boolean; provider: string | null; model: string | null; message: string }
}
export interface PublicationCollectionTask {
  task_id: string; publication_id: string; status: string; message: string; progress: number; snapshot_id: number | null
  error: string | null; created_at: string; updated_at: string
}
export interface HomePriority { type: 'idea' | 'hotspot' | 'project' | 'review'; id: string; title: string; subtitle: string; why: string[]; href: string; action: string }
export interface HomeDashboard {
  account: { user_id: string; nickname: string | null; avatar_url: string | null; generated_at: string | null; sample_note_count: number; interaction_total: number | null } | null
  overview: { pending_hotspots: number; pending_ideas: number; creating: number; pending_review: number }
  today_priorities: HomePriority[]; trending_hotspots: HotboardTopic[]; priority_ideas: ContentIdea[]
  source: { hotboard_fetched_at: string | null; account_available: boolean }
  ai: { configured: boolean; provider: string | null; model: string | null; message: string }
}
export interface GeneratedTitle { text: string; style: string; reason: string }
export interface GeneratedCover { headline: string; subheadline: string; visual_note: string }
export interface GeneratedHashtag { tag: string; category: '核心主题' | '热点相关' | '垂直赛道' | '长尾标签' }
