export interface LearningEventItem {
  id: number
  event_type: string
  event_label: string
  source: string
  occurred_at: string
  course_id: string
  course_name: string | null
  knowledge_point?: string | null
  summary: string | null
}

export interface StudentAssessmentItem {
  assessment_id: string
  title: string
  type: 'quiz' | 'homework'
  status: string
  course_id: string
  course_name: string | null
  score: number
  max_score: number
  ratio: number | null
  feedback: string | null
  submitted_at: string
}

export interface RepeatedQuestion {
  question_preview: string | null
  count: number
  first_at: string
  last_at: string
  course_name: string | null
  knowledge_point: string | null
}

export interface StudentLearningOverview {
  student_id: string
  course_id: string | null
  days: number
  window: { start: string; end: string }
  total_events: number
  event_counts: Record<string, number>
  active_courses: { course_id: string; course_name: string | null; event_count: number }[]
  recent_events: LearningEventItem[]
  repeated_questions: RepeatedQuestion[]
  review_points: StudentAssessmentItem[]
  assessments: StudentAssessmentItem[]
  assessment_summary: Record<string, { count: number; avg_ratio: number }>
  self_reports: {
    occurred_at: string
    rating: number | null
    comment: string | null
    course_name: string | null
  }[]
  feedback_ratings: { up: number; neutral: number; down: number }
  data_insufficient: boolean
  message: string | null
  metric_labels: Record<string, string>
  limitations: string[]
}

export interface CourseAssessmentSummary {
  assessment_id: string
  title: string
  type: 'quiz' | 'homework'
  status: string
  total_score: number
  submitted_count: number
  member_count: number
  avg_ratio: number | null
}

export interface CourseLearningOverview {
  course: { id: string; name: string; term: string; class_name: string | null }
  days: number
  window: { start: string; end: string }
  member_count: number
  active_student_count: number
  total_events: number
  event_counts: Record<string, number>
  knowledge_point_distribution: {
    knowledge_point_id: string
    name: string | null
    question_count: number
    student_count: number
  }[]
  unlabeled_question_count: number
  assessments: CourseAssessmentSummary[]
  common_errors: { error: string; count: number }[]
  feedback: {
    rating_counts: { up: number; neutral: number; down: number }
    self_reports: { occurred_at: string; rating: number | null; comment: string | null }[]
  }
  weak_knowledge_points: {
    name: string
    attempts: number
    student_count: number
    avg_ratio: number
  }[]
  trend: {
    date: string
    events: number
    active_students: number
    avg_assessment_ratio: number | null
  }[]
  data_insufficient: boolean
  message: string | null
  sources: {
    objective_assessment: { label: string; available: boolean; count: number }
    dialogue_difficulty: { label: string; available: boolean; question_count: number }
    self_report: { label: string; available: boolean; count: number }
    model_inference: { label: string; used: boolean }
  }
  metric_labels: Record<string, string>
  limitations: string[]
}

export interface AssessmentRecord {
  id: string
  course_id: string
  type: 'quiz' | 'homework'
  title: string
  total_score: number
  status: string
  published_at: string | null
  submitted_count: number
  created_at: string
}

export interface AssessmentResultRecord {
  student_id: string
  student_name: string
  student_no: string | null
  score: number
  max_score: number
  ratio: number | null
  feedback: string | null
  detail: Record<string, unknown>
  submitted_at: string
}

export const EVENT_TYPE_LABELS: Record<string, string> = {
  question: '提问',
  feedback: '对话反馈',
  self_report: '学习自述',
  quiz_result: '测验结果',
  homework_result: '作业结果',
  member_joined: '加入课程',
}

// ---------- 统一学情数据底座（第二/三轮） ----------
export type MasteryLevel =
  | 'not_assessed'
  | 'emerging'
  | 'developing'
  | 'proficient'
  | 'needs_support'

export interface ConceptState {
  knowledge_point_id: string | null
  mastery_level: MasteryLevel
  confidence: number
  evidence_count: number
  positive_count: number
  negative_count: number
  independent_count: number
  last_analyzed_at: string | null
  state_reason: Record<string, unknown>
}

export interface AnalyticsSnapshot {
  id: string
  scope: 'student' | 'course'
  course_id: string
  student_id: string | null
  conclusion: string | null
  evidence_ids: string[]
  concept_ids: string[]
  student_count: number
  evidence_count: number
  coverage_rate: number
  main_error_types: string[]
  source_classrooms: string[]
  source_activities: string[]
  generated_at: string | null
  analysis_version: string | null
  prompt_version: string | null
  model_version: string | null
  data_insufficient: boolean
}

export interface LearningTrend {
  scope: 'student' | 'course'
  course_id: string
  data_insufficient: boolean
  snapshots: AnalyticsSnapshot[]
}

export interface CourseEvidenceBundle {
  student_id: string
  course_id: string
  items: Record<string, unknown>[]
  total: number
  data_insufficient?: boolean
  [key: string]: unknown
}

export interface CrossCourseAnalytics {
  student_id: string
  course_count: number
  courses: Record<string, {
    items: Record<string, unknown>[]
    total: number
    data_insufficient?: boolean
    [key: string]: unknown
  }>
}

export const MASTERY_LABELS: Record<MasteryLevel, string> = {
  not_assessed: '暂无法判断',
  emerging: '初步接触',
  developing: '正在形成',
  proficient: '掌握较好',
  needs_support: '需要支持',
}
