import { MessagesSquare, Presentation, Users } from 'lucide-react'
import type { ReactNode } from 'react'
import { BRAND } from '../../lib/brand'
import { BrandLockup } from '../brand/BrandLockup'

const HIGHLIGHTS = [
  { icon: <Users className="h-3.5 w-3.5" />, label: '多个 Agent 自主协作，而非单一问答' },
  { icon: <Presentation className="h-3.5 w-3.5" />, label: '智播课堂：围绕课件开展的协同课堂' },
  { icon: <MessagesSquare className="h-3.5 w-3.5" />, label: '自由讨论：自主组合 Agent 展开探究' },
]

export function AuthLayout({
  title,
  description,
  children,
  footer,
}: {
  title: string
  description: string
  children: ReactNode
  footer?: ReactNode
}) {
  return (
    <div className="flex min-h-dvh bg-background">
      <aside className="hidden w-[44%] max-w-[560px] shrink-0 flex-col justify-between border-r border-border bg-sidebar p-10 lg:flex xl:p-12">
        <BrandLockup size="lg" />

        <div className="max-w-[400px]">
          <h2 className="text-[28px] font-semibold leading-[1.35] tracking-title text-foreground">
            课程、课堂与讨论，
            <br />
            在同一个工作区。
          </h2>
          <p className="mt-4 text-sm leading-7 text-muted-foreground">
            围绕真实课程内容组织教学与学习，让教师、学生和 Agent 在清晰的课程上下文中协作。
          </p>
          <ul className="mt-8 divide-y divide-border border-y border-border">
            {HIGHLIGHTS.map((item) => (
              <li key={item.label} className="flex items-center gap-3 py-3 text-[13px] text-foreground/80">
                <span className="text-muted-foreground">{item.icon}</span>
                {item.label}
              </li>
            ))}
          </ul>
        </div>

        <p className="text-[11px] text-muted-foreground">
          © 2026 {BRAND.copyrightHolder} · {BRAND.zhName}
        </p>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-1 items-center justify-center px-5 py-10 sm:px-8">
          <div className="w-full max-w-[384px] animate-fade-in">
            <div className="mb-8 lg:hidden">
              <BrandLockup size="md" />
            </div>

            <h1 className="text-[24px] font-semibold leading-9 tracking-title text-foreground">{title}</h1>
            <p className="mt-1.5 text-[13px] leading-6 text-muted-foreground">{description}</p>

            <div className="mt-7">{children}</div>

            {footer ? (
              <div className="mt-6 border-t border-border pt-5 text-center text-xs text-muted-foreground">
                {footer}
              </div>
            ) : null}
          </div>
        </div>

        <div className="px-5 pb-6 text-center text-[11px] text-muted-foreground/70 lg:hidden">
          {BRAND.fullName}
        </div>
      </main>
    </div>
  )
}
