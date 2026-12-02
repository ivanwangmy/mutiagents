import { cn } from '../../lib/utils'
import { BRAND } from '../../lib/brand'
import { BrandLogo, type BrandMarkSize } from './BrandMark'

const NAME_STYLES: Record<BrandMarkSize, string> = {
  sm: 'text-[12px] leading-4',
  md: 'text-[13px] leading-4',
  lg: 'text-[15px] leading-5',
  xl: 'text-[18px] leading-6',
}

const SUBTITLE_STYLES: Record<BrandMarkSize, string> = {
  sm: 'text-[9.5px] leading-3',
  md: 'text-[10px] leading-4',
  lg: 'text-[11px] leading-4',
  xl: 'text-[11.5px] leading-5',
}

/**
 * 品牌组：标记 + 名称 + 可选副标题。
 * 用于登录页、侧边导航、课堂顶部栏等需要露出品牌的固定位置。
 */
export function BrandLockup({
  size = 'md',
  subtitle = BRAND.zhName,
  className,
  nameClassName,
}: {
  size?: BrandMarkSize
  subtitle?: string | null
  className?: string
  nameClassName?: string
}) {
  return (
    <div className={cn('flex min-w-0 items-center gap-2.5', className)}>
      <BrandLogo size={size} />
      <div className="min-w-0">
        <p
          className={cn(
            'truncate font-semibold tracking-title text-foreground',
            NAME_STYLES[size],
            nameClassName,
          )}
        >
          {BRAND.name}
        </p>
        {subtitle ? (
          <p className={cn('truncate text-muted-foreground', SUBTITLE_STYLES[size])}>{subtitle}</p>
        ) : null}
      </div>
    </div>
  )
}
