export interface PresentationSummary {
  id: string
  course_id: string
  file_id: string
  title: string
  original_name: string
  size_bytes: number
  version: number
  slide_count: number
  status: string
  render_status: string
  render_error: string | null
  parse_warnings: unknown[]
  replaced_by_id: string | null
  uploaded_by: string
  created_at: string
  updated_at: string
}

export interface RenderJob {
  id: string
  status: string
  attempt: number
  error_code: string | null
  error_message: string | null
  page_count: number | null
  output_bytes: number | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface PresentationSlide {
  id: string
  slide_index: number
  title: string | null
  text_content: string | null
  notes: string | null
  blocks: Record<string, unknown>[]
  image_status: string
  width: number | null
  height: number | null
  parse_warnings: unknown[]
  image_url: string
  created_at: string
}

export interface PresentationDetail extends PresentationSummary {
  latest_render_job: RenderJob | null
  slides: PresentationSlide[]
}
