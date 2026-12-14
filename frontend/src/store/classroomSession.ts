import { create } from 'zustand'
import { ApiError, api } from '../services/api'
import type { ClassroomSessionOut } from '../types/classroom'

export type SessionConnection = 'idle' | 'connecting' | 'live' | 'reconnecting' | 'closed'

const CLASSROOM_EVENT_TYPES = [
  'slide_change',
  'reading_page_changed',
  'navigation_mode_changed',
  'participant_joined',
  'participant_rejoined',
  'participant_left',
  'session_ended',
  'session_archived',
  'agent_combo_changed',
] as const

interface ClassroomSessionState {
  session: ClassroomSessionOut | null
  currentSlideIndex: number
  mySlideIndex: number | null
  navigationMode: 'synchronized' | 'independent'
  viewerId: string | null
  participants: ClassroomSessionOut['participants']
  status: string
  connection: SessionConnection
  lastEventId: number
  loading: boolean
  error: string | null
  connect: (sessionId: string, viewerId?: string | null) => Promise<void>
  disconnect: () => void
  changeSlide: (slideIndex: number) => Promise<void>
  changeReadingPage: (slideIndex: number) => Promise<void>
  changeNavigationMode: (mode: 'synchronized' | 'independent') => Promise<void>
  clearError: () => void
}

let eventSource: EventSource | null = null
let connectToken = 0

function messageOf(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return '请求失败，请稍后重试'
}

export const useClassroomSessionStore = create<ClassroomSessionState>((set, get) => {
  const close = () => {
    connectToken += 1
    if (eventSource) {
      eventSource.close()
      eventSource = null
    }
  }

  const applySession = (session: ClassroomSessionOut) => {
    const viewerId = get().viewerId
    const isTeacher =
      !!viewerId &&
      session.participants.some(
        (item) => item.user_id === viewerId && item.role === 'teacher',
      )
    const independent = session.navigation_mode === 'independent'
    const mySlideIndex = session.my_slide_index ?? null
    set({
      session,
      currentSlideIndex:
        independent && !isTeacher && mySlideIndex
          ? mySlideIndex
          : session.current_slide_index,
      mySlideIndex,
      navigationMode: session.navigation_mode,
      participants: session.participants,
      status: session.status,
      error: null,
    })
  }

  const refreshDetail = async (sessionId: string, token: number) => {
    try {
      const detail = await api.getSessionDetail(sessionId)
      if (token !== connectToken) return
      applySession(detail)
    } catch (error) {
      if (token !== connectToken) return
      set({ error: messageOf(error) })
    }
  }

  return {
    session: null,
    currentSlideIndex: 1,
    mySlideIndex: null,
    navigationMode: 'synchronized',
    viewerId: null,
    participants: [],
    status: '',
    connection: 'idle',
    lastEventId: 0,
    loading: false,
    error: null,

    clearError: () => set({ error: null }),

    connect: async (sessionId, viewerId = null) => {
      close()
      const token = connectToken
      set({ loading: true, connection: 'connecting', error: null, viewerId })
      try {
        const detail = await api.getSessionDetail(sessionId)
        if (token !== connectToken) return
        applySession(detail)
        set({ loading: false })
        // 已结束/归档课堂也建立 SSE 连接以回放历史只读事件（后端校验回看权限）。
        const source = new EventSource(api.classroomEventsUrl(sessionId, get().lastEventId))
        eventSource = source
        source.onopen = () => {
          if (token === connectToken) set({ connection: 'live' })
        }
        source.onerror = () => {
          if (token !== connectToken) return
          set({
            connection: source.readyState === EventSource.CLOSED ? 'closed' : 'reconnecting',
          })
        }
        for (const type of CLASSROOM_EVENT_TYPES) {
          source.addEventListener(type, (raw) => {
            if (token !== connectToken) return
            const ev = raw as MessageEvent<string>
            const idNum = ev.lastEventId ? Number(ev.lastEventId) : NaN
            if (Number.isFinite(idNum) && idNum > get().lastEventId) {
              set({ lastEventId: idNum })
            }
            let payload: Record<string, unknown> = {}
            try {
              payload = ev.data ? (JSON.parse(ev.data) as Record<string, unknown>) : {}
            } catch {
              payload = {}
            }
            switch (type) {
              case 'slide_change': {
                if (typeof payload.slide_index !== 'number') break
                // 自由翻页模式：教师翻页只影响教师端，不覆盖学生个人阅读页。
                const viewerId = get().viewerId
                const isTeacher =
                  !!viewerId &&
                  get().participants.some(
                    (item) => item.user_id === viewerId && item.role === 'teacher',
                  )
                if (isTeacher || get().navigationMode === 'synchronized') {
                  set({ currentSlideIndex: payload.slide_index })
                }
                break
              }
              case 'reading_page_changed': {
                if (
                  payload.user_id === get().viewerId &&
                  typeof payload.slide_index === 'number'
                ) {
                  set({
                    mySlideIndex: payload.slide_index,
                    currentSlideIndex: payload.slide_index,
                  })
                }
                break
              }
              case 'navigation_mode_changed': {
                // 切回同步模式后清空个人页，回到教师共享页码。
                if (payload.navigation_mode === 'synchronized') {
                  set({ mySlideIndex: null })
                }
                void refreshDetail(sessionId, token)
                break
              }
              case 'participant_joined':
              case 'participant_rejoined':
              case 'participant_left':
              case 'session_ended':
              case 'session_archived':
              case 'agent_combo_changed': {
                void refreshDetail(sessionId, token)
                break
              }
              default:
                break
            }
          })
        }
      } catch (error) {
        if (token !== connectToken) return
        set({ loading: false, connection: 'closed', error: messageOf(error) })
      }
    },

    disconnect: () => {
      close()
      set({ connection: 'closed' })
    },

    changeSlide: async (slideIndex) => {
      const session = get().session
      if (!session) return
      try {
        const detail = await api.changeSlide(session.id, slideIndex)
        applySession(detail)
      } catch (error) {
        set({ error: messageOf(error) })
      }
    },

    changeReadingPage: async (slideIndex) => {
      const session = get().session
      if (!session) return
      try {
        const detail = await api.changeReadingPage(session.id, slideIndex)
        applySession(detail)
      } catch (error) {
        set({ error: messageOf(error) })
      }
    },

    changeNavigationMode: async (mode) => {
      const session = get().session
      if (!session) return
      try {
        const detail = await api.changeNavigationMode(session.id, mode)
        applySession(detail)
      } catch (error) {
        set({ error: messageOf(error) })
      }
    },
  }
})

export function selectIsTeacher(
  state: ClassroomSessionState,
  userId: string | null | undefined,
): boolean {
  if (!userId) return false
  return state.participants.some((p) => p.user_id === userId && p.role === 'teacher')
}
