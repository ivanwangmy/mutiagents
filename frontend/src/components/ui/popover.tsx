import { useEffect, useRef, useState, type ReactNode } from 'react'
import { cn } from '../../lib/utils'

/**
 * 通用浮层容器：用于筛选器、Agent 选择面板等非菜单型内容。
 * 与 Dropdown 的区别是点击内容区默认不关闭，便于面板内连续操作。
 */
export function Popover({
  trigger,
  children,
  align = 'start',
  className,
  closeOnContentClick = false,
}: {
  trigger: (props: { open: boolean; toggle: () => void; close: () => void }) => ReactNode
  children: ReactNode | ((props: { close: () => void }) => ReactNode)
  align?: 'start' | 'end'
  className?: string
  closeOnContentClick?: boolean
}) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  const close = () => setOpen(false)

  return (
    <div ref={rootRef} className="relative">
      {trigger({ open, toggle: () => setOpen((value) => !value), close })}
      {open ? (
        <div
          className={cn(
            'absolute z-50 mt-1.5 animate-fade-in rounded-lg border border-border bg-card p-2 shadow-float',
            align === 'end' ? 'right-0' : 'left-0',
            className,
          )}
          onClick={closeOnContentClick ? close : undefined}
        >
          {typeof children === 'function' ? children({ close }) : children}
        </div>
      ) : null}
    </div>
  )
}
