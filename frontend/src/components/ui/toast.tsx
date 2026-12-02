import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { createPortal } from 'react-dom'
import { CircleAlert, CircleCheck, Info, TriangleAlert, X } from 'lucide-react'
import { cn } from '../../lib/utils'

export type ToastVariant = 'default' | 'success' | 'warning' | 'danger' | 'info'

export interface ToastOptions {
  title: string
  description?: string
  variant?: ToastVariant
  duration?: number
}

interface ToastRecord extends ToastOptions {
  id: number
}

interface ToastContextValue {
  toast: (options: ToastOptions) => number
  dismiss: (id: number) => void
}

const ToastContext = createContext<ToastContextValue | null>(null)

const VARIANT_STYLES: Record<ToastVariant, { icon: ReactNode; tone: string }> = {
  default: { icon: <Info className="h-4 w-4" />, tone: 'text-muted-foreground' },
  success: { icon: <CircleCheck className="h-4 w-4" />, tone: 'text-success' },
  warning: { icon: <TriangleAlert className="h-4 w-4" />, tone: 'text-warning' },
  danger: { icon: <CircleAlert className="h-4 w-4" />, tone: 'text-danger' },
  info: { icon: <Info className="h-4 w-4" />, tone: 'text-info' },
}

/**
 * 全局轻提示。页面通过 useToast() 调用，不再各自实现浮动提示。
 * 默认同时最多保留 3 条，避免堆叠遮挡内容。
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastRecord[]>([])
  const idRef = useRef(0)
  const timersRef = useRef(new Map<number, number>())

  const dismiss = useCallback((id: number) => {
    const timer = timersRef.current.get(id)
    if (timer !== undefined) {
      window.clearTimeout(timer)
      timersRef.current.delete(id)
    }
    setItems((prev) => prev.filter((item) => item.id !== id))
  }, [])

  const toast = useCallback(
    (options: ToastOptions) => {
      idRef.current += 1
      const id = idRef.current
      setItems((prev) => [...prev.slice(-2), { ...options, id }])
      timersRef.current.set(
        id,
        window.setTimeout(() => dismiss(id), options.duration ?? 3200),
      )
      return id
    },
    [dismiss],
  )

  useEffect(() => {
    const timers = timersRef.current
    return () => {
      timers.forEach((timer) => window.clearTimeout(timer))
      timers.clear()
    }
  }, [])

  const value = useMemo(() => ({ toast, dismiss }), [toast, dismiss])

  return (
    <ToastContext.Provider value={value}>
      {children}
      {createPortal(
        <div
          role="status"
          aria-live="polite"
          className="pointer-events-none fixed bottom-5 right-5 z-[80] flex w-[320px] max-w-[calc(100vw-2.5rem)] flex-col gap-2"
        >
          {items.map((item) => {
            const variant = item.variant ?? 'default'
            const view = VARIANT_STYLES[variant]
            return (
              <div
                key={item.id}
                className="pointer-events-auto flex animate-fade-in items-start gap-2.5 rounded-lg border border-border bg-card p-3 shadow-float"
              >
                <span className={cn('mt-0.5 shrink-0', view.tone)}>{view.icon}</span>
                <div className="min-w-0 flex-1">
                  <p className="text-[13px] font-medium leading-5 text-foreground">{item.title}</p>
                  {item.description ? (
                    <p className="mt-0.5 text-xs leading-5 text-muted-foreground">{item.description}</p>
                  ) : null}
                </div>
                <button
                  type="button"
                  onClick={() => dismiss(item.id)}
                  aria-label="关闭提示"
                  className="shrink-0 rounded p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/30"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )
          })}
        </div>,
        document.body,
      )}
    </ToastContext.Provider>
  )
}

export function useToast() {
  const context = useContext(ToastContext)
  if (!context) throw new Error('useToast 必须在 ToastProvider 内调用')
  return context
}
