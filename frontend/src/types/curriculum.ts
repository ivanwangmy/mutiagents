export interface CollegeInfo {
  id: string
  name: string
  code: string | null
}

export interface AdminSchool {
  id: string
  name: string
  code: string | null
  city: string | null
  colleges: CollegeInfo[]
}

export interface AdminMajor {
  id: string
  name: string
  code: string | null
  college_id: string
  college_name: string
  degree: string | null
  duration_years: number | null
  status: string
  version_count: number
  published_count: number
}

export interface CurriculumVersionSummary {
  id: string
  major_id: string
  version_code: string
  title: string
  total_credits: number | null
  duration_years: number | null
  degree: string | null
  status: string
  parse_status: string
  course_count: number
  confirmed_count: number
  source_file_name: string | null
  published_at: string | null
  created_at: string | null
}

export interface StoredFileInfo {
  id: string
  original_name: string
  mime: string
  size_bytes: number
  sha256: string
  created_at: string | null
}

export interface PrerequisiteInfo {
  id: string
  curriculum_course_id: string
  prerequisite_course_id: string
  prerequisite_name: string
  source: string
  note: string | null
}

export interface CurriculumCourseItem {
  id: string
  curriculum_version_id: string
  name: string
  course_code: string | null
  category: string
  credits: number | null
  total_hours: number | null
  theory_hours: number | null
  lab_hours: number | null
  computer_hours: number | null
  practice_hours: number | null
  suggested_term: string | null
  description: string | null
  status: string
  uncertain_fields: string[]
  source_page: number | null
  source_evidence: Record<string, unknown>
  prerequisites: PrerequisiteInfo[]
}

export interface CurriculumVersionDetail extends CurriculumVersionSummary {
  major_name: string | null
  objectives: string | null
  graduation_requirements: string | null
  parse_error: string | null
  parse_warnings: string[]
  published_by_name: string | null
  source_file: StoredFileInfo | null
  courses: CurriculumCourseItem[]
  category_counts: Record<string, number>
  category_labels: Record<string, string>
}

export const CATEGORY_LABELS: Record<string, string> = {
  public_basic: '公共基础课程',
  discipline_basic: '学科基础课程',
  specialty_required: '专业核心课程',
  specialty_elective: '专业选修课程',
  practice: '实践课程',
  personalized: '个性课程',
  unclassified: '未分类（待确认）',
}

export const CATEGORY_ORDER = [
  'public_basic',
  'discipline_basic',
  'specialty_required',
  'specialty_elective',
  'practice',
  'personalized',
  'unclassified',
]

export const VERSION_STATUS_LABELS: Record<string, string> = {
  draft: '草稿',
  pending_review: '待审核',
  published: '已发布',
  archived: '已归档',
}

export const PARSE_STATUS_LABELS: Record<string, string> = {
  none: '未解析',
  parsing: '解析中',
  parsed: '已解析',
  failed: '解析失败',
}

export const FIELD_LABELS: Record<string, string> = {
  credits: '学分',
  total_hours: '总学时',
  theory_hours: '理论学时',
  lab_hours: '实验学时',
  computer_hours: '上机学时',
  practice_hours: '实践学时',
  suggested_term: '开课学期',
  category: '课程类别',
}
