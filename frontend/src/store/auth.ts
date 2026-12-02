import { create } from 'zustand'
import { ApiError, api } from '../services/api'
import type { UserProfile } from '../types/user'

function messageOf(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return '请求失败，请稍后重试'
}

interface AuthState {
  user: UserProfile | null
  initialized: boolean
  loading: boolean
  error: string | null
  bootstrap: () => Promise<void>
  login: (email: string, password: string) => Promise<UserProfile>
  register: (payload: {
    email: string
    password: string
    name: string
    student_no?: string
  }) => Promise<UserProfile>
  logout: () => Promise<void>
  refresh: () => Promise<void>
  updateProfile: (payload: { name?: string; student_no?: string }) => Promise<void>
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>
  clearError: () => void
}

export const useAuth = create<AuthState>((set) => ({
  user: null,
  initialized: false,
  loading: false,
  error: null,

  async bootstrap() {
    try {
      const user = await api.me()
      set({ user, initialized: true, error: null })
    } catch (error) {
      const unauthenticated = error instanceof ApiError && error.status === 401
      set({
        user: null,
        initialized: true,
        error: unauthenticated ? null : messageOf(error),
      })
    }
  },

  async login(email, password) {
    set({ loading: true, error: null })
    try {
      const result = await api.login({ email, password })
      set({ user: result.user, loading: false })
      return result.user
    } catch (error) {
      set({ loading: false, error: messageOf(error) })
      throw error
    }
  },

  async register(payload) {
    set({ loading: true, error: null })
    try {
      const result = await api.register(payload)
      set({ user: result.user, loading: false })
      return result.user
    } catch (error) {
      set({ loading: false, error: messageOf(error) })
      throw error
    }
  },

  async logout() {
    try {
      await api.logout()
    } finally {
      set({ user: null, error: null })
    }
  },

  async refresh() {
    try {
      const user = await api.me()
      set({ user })
    } catch {
      set({ user: null })
    }
  },

  async updateProfile(payload) {
    const user = await api.updateProfile(payload)
    set({ user })
  },

  async changePassword(currentPassword, newPassword) {
    await api.changePassword({
      current_password: currentPassword,
      new_password: newPassword,
    })
    // 改密后服务端已撤销全部会话，必须重新登录
    set({ user: null })
  },

  clearError() {
    set({ error: null })
  },
}))
