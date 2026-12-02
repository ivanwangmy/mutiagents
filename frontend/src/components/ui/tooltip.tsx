import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { cn } from '../../lib/utils'

/**
 * 轻量 Tooltip：鼠标悬停或键盘聚焦时展示补充说明。
 * 面板通过 Portal 挂载到 body，避免被滚动容器或 overflow 裁切。
 */
export function Tooltip({
  content,
  children,
  side = 'top',
  delay = 240,
  className,
}: {
  content: ReactNode
  children: ReactNode
  side?: 'top' | 'bottom'
  delay?: number
  className?: string
}) {
  const id = useId()
  const triggerRef = useRef<HTMLSpanElement>(null)
  const timerRef = useRef<number | null>(null)
  const [position, setPosition] = useState<{ left: number; top: number } | null>(null)

  const clearTimer = () => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current)
      timerRef.current = null
    }
  }

  useEffect(() => clearTimer, [])

  const show = () => {
    clearTimer()
    timerRef.current = window.setTimeout(() => {
      const rect = triggerRef.current?.getBoundingClientRect()
      if (!rect) return
      const half = 72
      setPosition({
        left: Math.min(Math.max(rect.left + rect.width / 2, half), window.innerWidth - half),
        top: side === 'top' ? rect.top - 6 : rect.bottom + 6,
      })
    }, delay)
  }

  const hide = () => {
    clearTimer()
    setPosition(null)
  }

  return (
    <>
      <span
        ref={triggerRef}
        className="inline-flex"
        onMouseEnter={show}
        onMouseLeave={hide}
        onFocus={show}
        onBlur={hide}
        aria-describedby={position ? id : undefined}
      >
        {children}
      </span>
      {position
        ? createPortal(
            <div
              id={id}
              role="tooltip"
              style={{ left: position.left, top: position.top }}
              className={cn(
                'pointer-events-none fixed z-[70] max-w-[260px] animate-fade-in rounded-md bg-foreground px-2 py-1',
                'text-[11px] font-medium leading-4 text-background shadow-float',
                '-translate-x-1/2',
                side === 'top' ? '-translate-y-full' : '',
                className,
              )}
            >
              {content}
            </div>,
            document.body,
          )
        : null}
    </>
  )
}
