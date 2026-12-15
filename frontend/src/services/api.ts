import type {
  AgentExperience,
  AgentSummary,
  ChatMessage,
  ClassroomSessionOut,
  ConversationDetail,
  ConversationSummary,
  ExperienceList,
  FeedbackResult,
  SendMessageResult,
  TaskState,
  TaskUsage,
  ToolCallRecord,
} from '../types/classroom'
import type { ConfigStatus, HealthResponse, SystemInfo } from '../types/system'
import type {
  AdminMajor,
  AdminSchool,
  CollegeInfo,
  CurriculumCourseItem,
  CurriculumVersionDetail,
  CurriculumVersionSummary,
} from '../types/curriculum'
import type {
  KnowledgeSearchParams,
  KnowledgeSearchResponse,
  KnowledgeSource,
  KnowledgeSourceDetail,
  KnowledgeSourceFilters,
  KnowledgeReviewStatus,
  KnowledgeUploadPayload,
} from '../types/knowledge'
import type {
  AdminOverview,
  CourseInvitation,
  CourseMember,
  CourseSummary,
  CurriculumCatalog,
  CurriculumOption,
  JoinCourseResult,
  LoginResult,
  UserProfile,
  UserRole,
} from '../types/user'
import type {
  AssessmentRecord,
  AssessmentResultRecord,
  CourseEvidenceBundle,
  CourseLearningOverview,
  CrossCourseAnalytics,
  LearningEventItem,
  LearningTrend,
  ConceptState,
  StudentAssessmentItem,
  StudentLearningOverview,
} from '../types/learning'
import type {
  DesignDiscussion,
  TeacherWorkspace,
} from '../types/teacher'
import type {
  PresentationDetail,
  PresentationSummary,
} from '../types/presentation'

const API_BASE = import.meta.env.VITE_API_BASE ?? ''

export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, message: string, detail?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

function detailMessage(detail: unknown, fallback: string): string {
  if (typeof detail === 'string' && detail.trim()) return detail
  if (detail && typeof detail === 'object' && 'detail' in detail) {
    const inner = (detail as { detail: unknown }).detail
    if (typeof inner === 'string' && inner.trim()) return inner
    if (Array.isArray(inner) && inner.length > 0) {
      const first = inner[0] as { msg?: string }
      if (first?.msg) return first.msg
    }
  }
  return fallback
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const isFormData = init?.body instanceof FormData
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: 'same-origin',
    headers: isFormData
      ? { ...(init?.headers ?? {}) }
      : { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  if (!response.ok) {
    let detail: unknown = null
    try {
      detail = await response.json()
    } catch {
      detail = await response.text()
    }
    throw new ApiError(
      response.status,
      detailMessage(detail, `请求失败：${response.status}`),
      detail,
    )
  }
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

function uploadRequest<T>(
  path: string,
  form: FormData,
  onProgress?: (percent: number | null) => void,
  signal?: AbortSignal,
): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const onAbort = () => xhr.abort()
    const cleanup = () => {
      xhr.onload = null
      xhr.onerror = null
      xhr.onabort = null
      xhr.upload.onprogress = null
      signal?.removeEventListener('abort', onAbort)
    }
    const fail = (error: ApiError) => {
      cleanup()
      reject(error)
    }

    xhr.upload.onprogress = (event) => {
      onProgress?.(
        event.lengthComputable && event.total > 0
          ? Math.min(100, Math.round((event.loaded / event.total) * 100))
          : null,
      )
    }
    xhr.onload = () => {
      let detail: unknown = null
      try {
        detail = xhr.responseText ? JSON.parse(xhr.responseText) : null
      } catch {
        detail = xhr.responseText
      }
      if (xhr.status < 200 || xhr.status >= 300) {
        fail(
          new ApiError(
            xhr.status,
            detailMessage(detail, `请求失败：${xhr.status}`),
            detail,
          ),
        )
        return
      }
      cleanup()
      resolve(detail as T)
    }
    xhr.onerror = () => fail(new ApiError(0, '网络错误，上传失败'))
    xhr.onabort = () => fail(new ApiError(0, '上传已取消'))

    xhr.open('POST', `${API_BASE}${path}`)
    signal?.addEventListener('abort', onAbort)
    if (signal?.aborted) {
      fail(new ApiError(0, '上传已取消'))
      return
    }
    xhr.send(form)
  })
}

function presentationAssetUrl(path: string): string {
  if (/^(?:https?:)?\/\//.test(path)) return path
  return `${API_BASE}${path}`
}

export const api = {
  health: () => request<HealthResponse>('/api/health'),
  systemInfo: () => request<SystemInfo>('/api/system/info'),
  configStatus: () => request<ConfigStatus>('/api/system/config-status'),

  // ---------- 用户与会话 ----------
  register: (payload: {
    email: string
    password: string
    name: string
    student_no?: string
  }) =>
    request<LoginResult>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  login: (payload: { email: string; password: string }) =>
    request<LoginResult>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  logout: () => request<void>('/api/auth/logout', { method: 'POST' }),
  me: () => request<UserProfile>('/api/auth/me'),
  updateProfile: (payload: { name?: string; student_no?: string }) =>
    request<UserProfile>('/api/auth/me', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  changePassword: (payload: { current_password: string; new_password: string }) =>
    request<{ relogin_required: boolean; message: string }>(
      '/api/auth/change-password',
      { method: 'POST', body: JSON.stringify(payload) },
    ),

  // ---------- 课程 ----------
  listCourses: () => request<CourseSummary[]>('/api/courses'),
  getCourse: (courseId: string) => request<CourseSummary>(`/api/courses/${courseId}`),
  createCourse: (payload: {
    name: string
    term: string
    description?: string
  }) =>
    request<CourseSummary>('/api/courses', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateCourse: (
    courseId: string,
    payload: { name?: string; term?: string; description?: string; status?: string },
  ) =>
    request<CourseSummary>(`/api/courses/${courseId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteCourse: (courseId: string) =>
    request<{ id: string; status: string }>(`/api/courses/${courseId}`, {
      method: 'DELETE',
    }),
  curriculumOptions: () => request<CurriculumOption[]>('/api/curriculum/options'),
  curriculumCatalog: () => request<CurriculumCatalog>('/api/curriculum/catalog'),
  listMembers: (courseId: string) =>
    request<CourseMember[]>(`/api/courses/${courseId}/members`),
  removeMember: (courseId: string, userId: string) =>
    request<{ removed: boolean }>(`/api/courses/${courseId}/members/${userId}`, {
      method: 'DELETE',
    }),
  createInvitation: (
    courseId: string,
    payload: { valid_days?: number; max_uses?: number },
  ) =>
    request<CourseInvitation>(`/api/courses/${courseId}/invitations`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listInvitations: (courseId: string) =>
    request<CourseInvitation[]>(`/api/courses/${courseId}/invitations`),
  revokeInvitation: (courseId: string, invitationId: string) =>
    request<CourseInvitation>(
      `/api/courses/${courseId}/invitations/${invitationId}/revoke`,
      { method: 'POST' },
    ),
  joinCourse: (code: string) =>
    request<JoinCourseResult>('/api/courses/join', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),
  leaveCourse: (courseId: string) =>
    request<{ left: boolean }>(`/api/courses/${courseId}/leave`, {
      method: 'POST',
    }),

  // ---------- 课程课件 ----------
  listPresentations: (courseId: string) =>
    request<PresentationSummary[]>(`/api/courses/${courseId}/presentations`),
  getPresentation: (presentationId: string) =>
    request<PresentationDetail>(`/api/presentations/${presentationId}`),
  uploadPresentation: (
    courseId: string,
    payload: { file: File; title?: string },
    onProgress?: (percent: number | null) => void,
    signal?: AbortSignal,
  ) => {
    const form = new FormData()
    form.append('file', payload.file)
    form.append('title', payload.title?.trim() || payload.file.name)
    return uploadRequest<PresentationSummary>(
      `/api/courses/${courseId}/presentations`,
      form,
      onProgress,
      signal,
    )
  },
  replacePresentation: (
    presentationId: string,
    payload: { file: File; title?: string },
    onProgress?: (percent: number | null) => void,
    signal?: AbortSignal,
  ) => {
    const form = new FormData()
    form.append('file', payload.file)
    if (payload.title) form.append('title', payload.title)
    return uploadRequest<PresentationSummary>(
      `/api/presentations/${presentationId}/replace`,
      form,
      onProgress,
      signal,
    )
  },
  renderPresentation: (presentationId: string) =>
    request<PresentationDetail>(`/api/presentations/${presentationId}/render`, {
      method: 'POST',
    }),
  deletePresentation: (presentationId: string) =>
    request<{ id: string; deleted: boolean }>(`/api/presentations/${presentationId}`, {
      method: 'DELETE',
    }),
  presentationDownloadUrl: (presentationId: string) =>
    `${API_BASE}/api/presentations/${presentationId}/download`,
  presentationSlideImageUrl: presentationAssetUrl,

  // ---------- 管理员 ----------
  adminOverview: () => request<AdminOverview>('/api/admin/overview'),
  adminUsers: (query?: string) => {
    const params = new URLSearchParams()
    if (query) params.set('q', query)
    const suffix = params.toString()
    return request<UserProfile[]>(`/api/admin/users${suffix ? `?${suffix}` : ''}`)
  },
  setUserRole: (userId: string, role: Exclude<UserRole, 'platform_admin'>, reason?: string) =>
    request<UserProfile>(`/api/admin/users/${userId}/role`, {
      method: 'POST',
      body: JSON.stringify({ role, reason }),
    }),

  // ---------- 管理员：专业与培养方案 ----------
  adminSchool: () => request<AdminSchool>('/api/admin/school'),
  adminMajors: () => request<AdminMajor[]>('/api/admin/majors'),
  createCollege: (payload: { name: string; code?: string }) =>
    request<CollegeInfo>('/api/admin/colleges', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  createMajor: (payload: {
    name: string
    college_id?: string
    college_name?: string
    code?: string
    degree?: string
    duration_years?: number
  }) =>
    request<AdminMajor>('/api/admin/majors', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateMajor: (
    majorId: string,
    payload: { name?: string; code?: string; degree?: string; duration_years?: number },
  ) =>
    request<AdminMajor>(`/api/admin/majors/${majorId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  adminVersions: (majorId: string) =>
    request<CurriculumVersionSummary[]>(
      `/api/admin/majors/${majorId}/curriculum-versions`,
    ),
  createVersion: (
    majorId: string,
    payload: {
      version_code: string
      title: string
      total_credits?: number
      duration_years?: number
      degree?: string
    },
  ) =>
    request<CurriculumVersionSummary>(
      `/api/admin/majors/${majorId}/curriculum-versions`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  adminVersion: (versionId: string) =>
    request<CurriculumVersionDetail>(`/api/admin/curriculum-versions/${versionId}`),
  updateVersion: (
    versionId: string,
    payload: {
      title?: string
      objectives?: string
      graduation_requirements?: string
      total_credits?: number | null
      duration_years?: number
      degree?: string
    },
  ) =>
    request<CurriculumVersionDetail>(
      `/api/admin/curriculum-versions/${versionId}`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  archiveVersion: (versionId: string) =>
    request<{ id: string; status: string }>(
      `/api/admin/curriculum-versions/${versionId}`,
      { method: 'DELETE' },
    ),
  uploadVersionFile: (versionId: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<CurriculumVersionDetail>(
      `/api/admin/curriculum-versions/${versionId}/upload`,
      { method: 'POST', body: form },
    )
  },
  reparseVersion: (versionId: string) =>
    request<CurriculumVersionDetail>(
      `/api/admin/curriculum-versions/${versionId}/parse`,
      { method: 'POST' },
    ),
  publishVersion: (versionId: string) =>
    request<CurriculumVersionDetail>(
      `/api/admin/curriculum-versions/${versionId}/publish`,
      { method: 'POST', body: JSON.stringify({}) },
    ),
  confirmAllCourses: (versionId: string) =>
    request<CurriculumVersionDetail>(
      `/api/admin/curriculum-versions/${versionId}/confirm-all`,
      { method: 'POST' },
    ),
  createCurriculumCourse: (
    versionId: string,
    payload: {
      name: string
      category: string
      course_code?: string
      credits?: number | null
      total_hours?: number | null
      theory_hours?: number | null
      lab_hours?: number | null
      computer_hours?: number | null
      practice_hours?: number | null
      suggested_term?: string
      description?: string
    },
  ) =>
    request<CurriculumCourseItem>(
      `/api/admin/curriculum-versions/${versionId}/courses`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  updateCurriculumCourse: (
    courseId: string,
    payload: {
      name?: string
      category?: string
      course_code?: string | null
      credits?: number | null
      total_hours?: number | null
      theory_hours?: number | null
      lab_hours?: number | null
      computer_hours?: number | null
      practice_hours?: number | null
      suggested_term?: string | null
      description?: string | null
      status?: 'confirmed' | 'pending'
    },
  ) =>
    request<CurriculumCourseItem>(`/api/admin/curriculum-courses/${courseId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteCurriculumCourse: (courseId: string) =>
    request<{ id: string; deleted: boolean }>(
      `/api/admin/curriculum-courses/${courseId}`,
      { method: 'DELETE' },
    ),
  addPrerequisite: (
    courseId: string,
    payload: { prerequisite_course_id: string; note?: string },
  ) =>
    request<CurriculumVersionDetail>(
      `/api/admin/curriculum-courses/${courseId}/prerequisites`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  deletePrerequisite: (prerequisiteId: string) =>
    request<CurriculumVersionDetail>(
      `/api/admin/curriculum-prerequisites/${prerequisiteId}`,
      { method: 'DELETE' },
    ),
  curriculumFileUrl: (fileId: string) => `${API_BASE}/api/admin/files/${fileId}/download`,

  // ---------- 知识中心 ----------
  searchKnowledge: (params: KnowledgeSearchParams) => {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== '') query.set(key, String(value))
    })
    return request<KnowledgeSearchResponse>(`/api/knowledge/search?${query.toString()}`)
  },
  adminKnowledgeSources: (filters: KnowledgeSourceFilters = {}) => {
    const query = new URLSearchParams()
    Object.entries(filters).forEach(([key, value]) => {
      if (value) query.set(key, value)
    })
    const suffix = query.toString()
    return request<KnowledgeSource[]>(
      `/api/admin/knowledge/sources${suffix ? `?${suffix}` : ''}`,
    )
  },
  adminUploadKnowledgeSource: (payload: KnowledgeUploadPayload) => {
    const form = new FormData()
    form.append('file', payload.file)
    if (payload.major_id) form.append('major_id', payload.major_id)
    if (payload.course_id) form.append('course_id', payload.course_id)
    if (payload.title) form.append('title', payload.title)
    if (payload.source_type) form.append('source_type', payload.source_type)
    if (payload.source_version) form.append('source_version', payload.source_version)
    return request<KnowledgeSource>('/api/admin/knowledge/sources/upload', {
      method: 'POST',
      body: form,
    })
  },
  importKnowledgeCurriculum: (versionId: string) =>
    request<KnowledgeSource>(`/api/admin/knowledge/sources/import-curriculum/${versionId}`, {
      method: 'POST',
    }),
  adminKnowledgeSource: (sourceId: string) =>
    request<KnowledgeSourceDetail>(`/api/admin/knowledge/sources/${sourceId}`),
  reviewKnowledgeSource: (sourceId: string, status: KnowledgeReviewStatus) =>
    request<KnowledgeSource>(`/api/admin/knowledge/sources/${sourceId}/review`, {
      method: 'POST',
      body: JSON.stringify({ status }),
    }),
  uploadKnowledgeSource: (payload: KnowledgeUploadPayload & { course_id: string }) => {
    const form = new FormData()
    form.append('file', payload.file)
    form.append('course_id', payload.course_id)
    if (payload.title) form.append('title', payload.title)
    if (payload.source_type) form.append('source_type', payload.source_type)
    if (payload.source_version) form.append('source_version', payload.source_version)
    return request<KnowledgeSource>('/api/knowledge/sources/upload', {
      method: 'POST',
      body: form,
    })
  },
  knowledgeSources: () => request<KnowledgeSource[]>('/api/knowledge/sources'),
  knowledgeSource: (sourceId: string) =>
    request<KnowledgeSourceDetail>(`/api/knowledge/sources/${sourceId}`),

  listAgents: () => request<AgentSummary[]>('/api/agents'),

  // ---------- 学情 ----------
  myLearningOverview: (params: { days?: number; course_id?: string } = {}) => {
    const query = new URLSearchParams()
    if (params.days) query.set('days', String(params.days))
    if (params.course_id) query.set('course_id', params.course_id)
    const suffix = query.toString()
    return request<StudentLearningOverview>(
      `/api/learning/me/overview${suffix ? `?${suffix}` : ''}`,
    )
  },
  myLearningEvents: (params: { limit?: number; course_id?: string } = {}) => {
    const query = new URLSearchParams()
    if (params.limit) query.set('limit', String(params.limit))
    if (params.course_id) query.set('course_id', params.course_id)
    const suffix = query.toString()
    return request<{ count: number; events: LearningEventItem[] }>(
      `/api/learning/me/events${suffix ? `?${suffix}` : ''}`,
    )
  },
  myAssessments: () =>
    request<{
      assessments: StudentAssessmentItem[]
      assessment_summary: Record<string, { count: number; avg_ratio: number }>
      review_points: StudentAssessmentItem[]
      data_insufficient: boolean
    }>('/api/learning/me/assessments'),
  submitSelfReport: (payload: { course_id: string; rating: number; comment?: string }) =>
    request<{ id: number; event_type: string; occurred_at: string; course_id: string }>(
      '/api/learning/me/feedback',
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  deleteMyLearning: (courseId?: string) => {
    const query = new URLSearchParams()
    if (courseId) query.set('course_id', courseId)
    const suffix = query.toString()
    return request<{ deleted_events: number; course_id: string | null; note: string }>(
      `/api/learning/me${suffix ? `?${suffix}` : ''}`,
      { method: 'DELETE' },
    )
  },
  courseLearningOverview: (courseId: string, days = 30) =>
    request<CourseLearningOverview>(
      `/api/courses/${courseId}/learning/overview?days=${days}`,
    ),
  createAssessment: (
    courseId: string,
    payload: { type: 'quiz' | 'homework'; title: string; total_score?: number },
  ) =>
    request<AssessmentRecord>(`/api/courses/${courseId}/assessments`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listAssessments: (courseId: string) =>
    request<{ course_id: string; assessments: AssessmentRecord[] }>(
      `/api/courses/${courseId}/assessments`,
    ),
  submitAssessmentResults: (
    assessmentId: string,
    results: {
      student_id: string
      score: number
      max_score?: number
      feedback?: string
      detail?: Record<string, unknown>
    }[],
  ) =>
    request<{ assessment_id: string; saved: number; student_ids: string[] }>(
      `/api/assessments/${assessmentId}/results`,
      { method: 'POST', body: JSON.stringify({ results }) },
    ),
  assessmentResults: (assessmentId: string) =>
    request<{ assessment: AssessmentRecord; results: AssessmentResultRecord[] }>(
      `/api/assessments/${assessmentId}/results`,
    ),

  // ---------- 统一学情数据底座（第二/三轮） ----------
  analyticsMyEvidence: (courseId: string, days = 180) =>
    request<CourseEvidenceBundle>(
      `/api/learning-analytics/me/evidence?course_id=${encodeURIComponent(courseId)}&days=${days}`,
    ),
  analyticsMyConceptStates: (courseId: string) =>
    request<ConceptState[]>(
      `/api/learning-analytics/me/concept-states?course_id=${encodeURIComponent(courseId)}`,
    ),
  analyticsMyAllCourses: () =>
    request<CrossCourseAnalytics>('/api/learning-analytics/me/all-courses'),
  analyticsMyTrends: (courseId: string, limit = 20) =>
    request<LearningTrend>(
      `/api/learning-analytics/me/trends?course_id=${encodeURIComponent(courseId)}&limit=${limit}`,
    ),

  // ---------- 教师端统一学情（第五轮） ----------
  analyticsCourseConceptStats: (courseId: string) =>
    request<{
      course_id: string
      concepts: Record<string, {
        levels: Record<string, number>
        evidence_count: number
        student_count: number
      }>
    }>(`/api/learning-analytics/courses/${encodeURIComponent(courseId)}/concept-stats`),
  analyticsCourseEvidence: (courseId: string) =>
    request<{
      course_id: string
      student_count: number
      students: Record<string, CourseEvidenceBundle>
    }>(`/api/learning-analytics/courses/${encodeURIComponent(courseId)}/evidence`),
  analyticsCourseTrends: (courseId: string, limit = 20) =>
    request<LearningTrend>(
      `/api/learning-analytics/courses/${encodeURIComponent(courseId)}/trends?limit=${limit}`,
    ),

  listExperiences: (agentId: string, status?: string) => {
    const params = new URLSearchParams()
    if (status) params.set('status', status)
    const query = params.toString()
    return request<ExperienceList>(
      `/api/agents/${agentId}/experiences${query ? `?${query}` : ''}`,
    )
  },
  relevantExperiences: (agentId: string, query: string) =>
    request<{ agent_id: string; query: string; experiences: AgentExperience[] }>(
      `/api/agents/${agentId}/experiences/relevant?query=${encodeURIComponent(query)}`,
    ),
  reviewExperience: (
    agentId: string,
    experienceId: string,
    validation_status: 'candidate' | 'validated' | 'rejected',
    note?: string,
  ) =>
    request<AgentExperience>(`/api/agents/${agentId}/experiences/${experienceId}`, {
      method: 'PATCH',
      body: JSON.stringify({ validation_status, note }),
    }),
  submitFeedback: (
    conversationId: string,
    payload: { message_id?: string; agent_id?: string; rating: number; comment?: string },
  ) =>
    request<FeedbackResult>(`/api/conversations/${conversationId}/feedback`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listConversations: (params?: { mine?: boolean }) =>
    request<ConversationSummary[]>(
      `/api/conversations${params?.mine ? '?mine=true' : ''}`,
    ),
  createConversation: (payload: {
    title?: string
    selected_agent_ids: string[]
    course_id?: string
    topic?: string
  }) =>
    request<ConversationSummary>('/api/conversations', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateConversation: (
    conversationId: string,
    payload: { title?: string; selected_agent_ids?: string[] },
  ) =>
    request<ConversationSummary>(`/api/conversations/${conversationId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  getConversation: (conversationId: string) =>
    request<ConversationDetail>(`/api/conversations/${conversationId}`),
  deleteConversation: (conversationId: string) =>
    request<void>(`/api/conversations/${conversationId}`, { method: 'DELETE' }),
  listMessages: (conversationId: string, before?: string, limit?: number) => {
    const params = new URLSearchParams()
    if (before) params.set('before', before)
    if (limit) params.set('limit', String(limit))
    const query = params.toString()
    return request<ChatMessage[]>(
      `/api/conversations/${conversationId}/messages${query ? `?${query}` : ''}`,
    )
  },
  sendMessage: (conversationId: string, content: string) =>
    request<SendMessageResult>(`/api/conversations/${conversationId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),

  getTask: (taskId: string) => request<TaskState>(`/api/tasks/${taskId}`),
  stopTask: (taskId: string) =>
    request<TaskState>(`/api/tasks/${taskId}/stop`, { method: 'POST' }),
  resumeTask: (taskId: string) =>
    request<TaskState>(`/api/tasks/${taskId}/resume`, { method: 'POST' }),
  taskUsage: (taskId: string) => request<TaskUsage>(`/api/tasks/${taskId}/usage`),
  taskToolCalls: (taskId: string) => request<ToolCallRecord[]>(`/api/tasks/${taskId}/tool-calls`),

  eventsUrl: (conversationId: string, taskId: string, lastEventId: number) => {
    const params = new URLSearchParams({
      task_id: taskId,
      last_event_id: String(lastEventId),
    })
    return `${API_BASE}/api/conversations/${conversationId}/events?${params.toString()}`
  },

  // ---------- 课堂实时会话 ----------
  listSessions: (
    courseId: string,
    includeEnded = false,
    includeArchived = false,
  ) => {
    const params = new URLSearchParams()
    if (includeEnded) params.set('include_ended', 'true')
    if (includeArchived) params.set('include_archived', 'true')
    const query = params.toString()
    return request<ClassroomSessionOut[]>(
      `/api/courses/${courseId}/classroom-sessions${query ? `?${query}` : ''}`,
    )
  },
  createSession: (
    courseId: string,
    payload: {
      presentation_id: string
      title?: string
      agent_ids?: string[]
      navigation_mode?: 'synchronized' | 'independent'
    },
  ) =>
    request<ClassroomSessionOut>(`/api/courses/${courseId}/classroom-sessions`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateSessionAgents: (sessionId: string, agentIds: string[]) =>
    request<ClassroomSessionOut>(`/api/classroom-sessions/${sessionId}/agents`, {
      method: 'POST',
      body: JSON.stringify({ agent_ids: agentIds }),
    }),
  joinSession: (payload: { invite_code?: string; session_id?: string }) =>
    request<ClassroomSessionOut>('/api/classroom-sessions/join', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getSessionDetail: (sessionId: string) =>
    request<ClassroomSessionOut>(`/api/classroom-sessions/${sessionId}`),
  changeSlide: (sessionId: string, slideIndex: number) =>
    request<ClassroomSessionOut>(`/api/classroom-sessions/${sessionId}/slide`, {
      method: 'POST',
      body: JSON.stringify({ slide_index: slideIndex }),
    }),
  changeReadingPage: (sessionId: string, slideIndex: number) =>
    request<ClassroomSessionOut>(`/api/classroom-sessions/${sessionId}/reading-page`, {
      method: 'POST',
      body: JSON.stringify({ slide_index: slideIndex }),
    }),
  changeNavigationMode: (sessionId: string, mode: 'synchronized' | 'independent') =>
    request<ClassroomSessionOut>(`/api/classroom-sessions/${sessionId}/navigation-mode`, {
      method: 'PATCH',
      body: JSON.stringify({ mode }),
    }),
  leaveSession: (sessionId: string) =>
    request<ClassroomSessionOut>(`/api/classroom-sessions/${sessionId}/leave`, {
      method: 'POST',
    }),
  endSession: (sessionId: string) =>
    request<ClassroomSessionOut>(`/api/classroom-sessions/${sessionId}/end`, {
      method: 'POST',
    }),
  archiveSession: (sessionId: string) =>
    request<ClassroomSessionOut>(`/api/classroom-sessions/${sessionId}/archive`, {
      method: 'POST',
    }),
  deleteSession: (sessionId: string) =>
    request<ClassroomSessionOut>(`/api/classroom-sessions/${sessionId}`, {
      method: 'DELETE',
    }),
  classroomEventsUrl: (sessionId: string, lastEventId = 0) => {
    const params = new URLSearchParams({ last_event_id: String(lastEventId) })
    return `${API_BASE}/api/classroom-sessions/${sessionId}/events?${params.toString()}`
  },

  // ---------- 教师工作空间 ----------
  teacherWorkspace: (days = 30) =>
    request<TeacherWorkspace>(`/api/teacher/workspace?days=${days}`),
  teacherDesignDiscussions: (courseId?: string) => {
    const query = new URLSearchParams()
    if (courseId) query.set('course_id', courseId)
    const suffix = query.toString()
    return request<{ count: number; discussions: DesignDiscussion[] }>(
      `/api/teacher/design-discussions${suffix ? `?${suffix}` : ''}`,
    )
  },
  createTeacherDesignDiscussion: (payload: {
    course_id: string
    title?: string
    agent_ids: string[]
  }) =>
    request<DesignDiscussion>('/api/teacher/design-discussions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getTeacherDesignDiscussion: (discussionId: string) =>
    request<DesignDiscussion>(`/api/teacher/design-discussions/${discussionId}`),
  deleteTeacherDesignDiscussion: (discussionId: string) =>
    request<{ id: string; deleted: boolean }>(
      `/api/teacher/design-discussions/${discussionId}`,
      { method: 'DELETE' },
    ),
}
