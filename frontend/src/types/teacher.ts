export interface TeacherWorkspaceCourse {
  id: string
  name: string
  term: string
  class_name: string | null
  status: string
  description: string | null
  member_count: number
  presentation_count: number
  design_discussion_count: number
  last_session_at: string | null
}

export interface TeacherRecentSession {
  id: string
  course_id: string
  course_name: string | null
  title: string
  presentation_title: string | null
  status: string
  current_slide_index: number
  participant_count: number
  started_at: string | null
  ended_at: string | null
}

export interface TeacherRecentPresentation {
  id: string
  course_id: string
  course_name: string | null
  title: string
  slide_count: number
  status: string
  render_status: string
  created_at: string | null
}

export interface TeacherTodo {
  id: string
  kind: string
  label: string
  detail: string
  course_id: string
  course_name: string | null
  href: string
}

export interface TeacherCourseLearningSummary {
  course_id: string
  course_name: string
  member_count: number
  active_student_count: number
  total_events: number
  submitted_count: number
  avg_assessment_ratio: number | null
  data_insufficient: boolean
}

export interface TeacherWorkspace {
  teacher: { id: string; name: string }
  days: number
  generated_at: string
  courses: TeacherWorkspaceCourse[]
  recent_sessions: TeacherRecentSession[]
  recent_presentations: TeacherRecentPresentation[]
  todos: TeacherTodo[]
  learning: {
    window: { start: string; end: string }
    course_summaries: TeacherCourseLearningSummary[]
    totals: {
      total_events: number
      active_student_count: number
      submitted_count: number
    }
    data_insufficient: boolean
    metric_labels: Record<string, string>
    note: string
  }
}

export interface DesignDiscussionAgent {
  id: string
  name: string
  role_label: string
  avatar: string | null
}

export interface DesignDiscussion {
  id: string
  title: string
  course_id: string | null
  course_name: string | null
  selected_agent_ids: string[]
  agents: DesignDiscussionAgent[]
  status: string
  last_message: string | null
  created_at: string
  updated_at: string
}
