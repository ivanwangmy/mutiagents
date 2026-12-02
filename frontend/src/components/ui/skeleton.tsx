import { cn } from '../../lib/utils'

/** 骨架屏占位块：统一使用 muted 底色与同一节奏的脉冲动画。 */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('animate-pulse rounded-md bg-muted', className)} />
}

/** 多行文本骨架，最后一行默认更短，接近真实段落形状。 */
export function SkeletonText({
  lines = 3,
  className,
  lineClassName,
}: {
  lines?: number
  className?: string
  lineClassName?: string
}) {
  return (
    <div className={cn('space-y-2', className)}>
      {Array.from({ length: lines }).map((_, index) => (
        <Skeleton
          key={index}
          className={cn('h-2.5', index === lines - 1 ? 'w-2/5' : 'w-full', lineClassName)}
        />
      ))}
    </div>
  )
}
