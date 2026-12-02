export type KnowledgeSourceType =
  | 'curriculum'
  | 'course_material'
  | 'textbook'
  | 'lecture_notes'
  | 'reference'

export type KnowledgeReviewStatus = 'pending' | 'approved' | 'rejected'
export type KnowledgeSearchMode = 'keyword' | 'semantic' | 'hybrid'
export type KnowledgeSearchSort = 'relevance' | 'newest' | 'oldest' | 'course' | 'source'

export interface KnowledgeSource {
  id: string
  school_id: string
  major_id: string
  major_name: string | null
  curriculum_version_id: string | null
  course_id: string | null
  course_name: string | null
  file_id: string | null
  original_name: string | null
  title: string
  source_type: KnowledgeSourceType
  source_version: string | null
  review_status: KnowledgeReviewStatus
  parse_status: string
  parse_error: string | null
  chapter_count: number
  point_count: number
  chunk_count: number
  created_at: string | null
  reviewed_at: string | null
}

export interface KnowledgeChapter {
  id: string
  source_id: string
  course_id: string | null
  title: string
  ordinal: number
  page_from: number | null
  page_to: number | null
}

export interface KnowledgePoint {
  id: string
  source_id: string
  chapter_id: string
  course_id: string | null
  curriculum_course_id: string | null
  name: string
  definition: string | null
  content: string | null
  formulas: unknown[]
  cases: unknown[]
  misconceptions: unknown[]
  source_page: number | null
  status: string
}

export interface KnowledgeLink {
  id: string
  from_point_id: string
  to_point_id: string
  from_point_name: string | null
  to_point_name: string | null
  relation_type: string
  evidence: string | null
  status: string
}

export interface KnowledgeSourceDetail extends KnowledgeSource {
  chapters: KnowledgeChapter[]
  points: KnowledgePoint[]
  links: KnowledgeLink[]
}

export interface KnowledgeSearchParams {
  q: string
  mode?: KnowledgeSearchMode
  sort?: KnowledgeSearchSort
  limit?: number
  min_score?: number
  school_id?: string
  major_id?: string
  course_id?: string
  source_id?: string
  source_type?: KnowledgeSourceType
  review_status?: KnowledgeReviewStatus
}

export interface KnowledgeSearchHit {
  chunk_id: string
  content: string
  score: number
  keyword_score: number
  semantic_score: number
  source: {
    id: string
    title: string
    source_type: KnowledgeSourceType
    source_version: string | null
    review_status: KnowledgeReviewStatus
    file_id: string | null
    original_name: string | null
  }
  course: {
    id: string | null
    curriculum_course_id: string | null
    name: string
    term: string | null
    class_name: string | null
  } | null
  chapter: {
    id: string
    title: string
    ordinal: number
    page_from: number | null
    page_to: number | null
  } | null
  location: {
    page: number | null
    chunk_index: number
    chapter_id: string | null
  }
  knowledge_point: {
    id: string
    name: string
    status: string
    definition: string | null
  } | null
  related_points: {
    id: string
    name: string
    relation_type: string
    direction: 'outgoing' | 'incoming'
    evidence: string
    course_id: string | null
    course_name: string | null
    cross_course: boolean
  }[]
  trust_status: string
}

export interface KnowledgeSearchResponse {
  query: string
  mode: KnowledgeSearchMode
  sort: KnowledgeSearchSort
  count: number
  no_results: boolean
  unknown: boolean
  message: string
  retrieval: {
    semantic_notice: string | null
    fallback_reason: string | null
    pgvector_enabled: boolean
    [key: string]: unknown
  }
  results: KnowledgeSearchHit[]
}

export interface KnowledgeSourceFilters {
  review_status?: KnowledgeReviewStatus
  source_type?: KnowledgeSourceType
  major_id?: string
  course_id?: string
}

export interface KnowledgeUploadPayload {
  file: File
  major_id?: string
  course_id?: string
  title?: string
  source_type?: KnowledgeSourceType
  source_version?: string
}

export const KNOWLEDGE_SOURCE_TYPE_LABELS: Record<KnowledgeSourceType, string> = {
  curriculum: '培养方案',
  course_material: '课程资料',
  textbook: '教材',
  lecture_notes: '讲义',
  reference: '参考资料',
}

export const KNOWLEDGE_REVIEW_STATUS_LABELS: Record<KnowledgeReviewStatus, string> = {
  pending: '待审核',
  approved: '已通过',
  rejected: '已驳回',
}

export const KNOWLEDGE_RELATION_TYPE_LABELS: Record<string, string> = {
  prerequisite: '先修',
  successor: '后续',
  contains: '包含',
  related: '相关',
  cross_course: '跨课程关联',
}

export const KNOWLEDGE_SEARCH_MODE_LABELS: Record<KnowledgeSearchMode, string> = {
  keyword: '关键词',
  semantic: '语义',
  hybrid: '混合',
}

export const KNOWLEDGE_SEARCH_SORT_LABELS: Record<KnowledgeSearchSort, string> = {
  relevance: '相关性',
  newest: '最新来源',
  oldest: '最早来源',
  course: '课程',
  source: '来源',
}
