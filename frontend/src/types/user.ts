export type UserRole = 'platform_admin' | 'teacher' | 'student'

export interface UserProfile {
  id: string
  email: string
  name: string
  role: UserRole
  status: string
  school_id: string
  major_id: string | null
  school_name?: string | null
  college_name?: string | null
  major_name?: string | null
  student_no: string | null
  employee_no: string | null
  must_change_password: boolean
  last_login_at: string | null
  created_at: string | null
}

export interface LoginResult {
  user: UserProfile
  must_change_password?: boolean
}

export interface CourseSummary {
  id: string
  name: string
  term: string
  class_name: string | null
  status: string
  description: string | null
  teacher_id: string
  teacher_name: string | null
  curriculum_course_id: string | null
  major_id: string | null
  member_count: number
  joined_at: string | null
  invitation_active: boolean
  created_at: string | null
}

export interface CourseMember {
  user_id: string
  name: string
  email: string | null
  student_no: string | null
  member_role: string
  joined_at: string
}

export interface CourseInvitation {
  id: string
  code: string | null
  code_prefix: string
  valid_days: number
  max_uses: number
  used_count: number
  expires_at: string
  status: string
  created_at: string | null
}

export interface JoinCourseResult {
  course: CourseSummary
  already_member: boolean
}

export interface CurriculumOption {
  id: string
  name: string
  category: string
  credits: number | null
  suggested_term: string | null
  version_code: string
  major_name: string
}

export interface CurriculumCatalogCourse {
  id: string
  course_code: string | null
  name: string
  category: string
  credits: number | null
  total_hours: number | null
  suggested_term: string | null
}

export interface CurriculumCatalogVersion {
  id: string
  version_code: string
  title: string
  status: string
  total_credits: number | null
  duration_years: number | null
  degree: string | null
  published_at: string | null
  courses: CurriculumCatalogCourse[]
}

export interface CurriculumCatalog {
  school_id: string
  school_name: string
  college_name: string | null
  major_id: string | null
  major_name: string | null
  versions: CurriculumCatalogVersion[]
}

export interface AdminOverview {
  users: Record<string, number>
  courses: number
  admin_initialized: boolean
}

export const ROLE_LABELS: Record<UserRole, string> = {
  platform_admin: '平台管理员',
  teacher: '教师',
  student: '学生',
}
