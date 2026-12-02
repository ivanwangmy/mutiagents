import { cn } from '../../lib/utils'

/**
 * EduMAIS 品牌标记：使用平台提供的“智慧教育协作星环”标志。
 * 图形本身已裁掉多余留白，统一按方形容器等比缩放，禁止拉伸。
 */
export function BrandMark({
  size = 24,
  className,
}: {
  size?: number
  className?: string
}) {
  return (
    <img
      src="/brand/edu-mais-mark-256.png"
      width={size}
      height={size}
      alt=""
      aria-hidden="true"
      draggable={false}
      className={cn('select-none object-contain', className)}
    />
  )
}

const TILE_SIZES = {
  sm: { box: 28, glyph: 24, radius: 'rounded-[7px]' },
  md: { box: 32, glyph: 28, radius: 'rounded-lg' },
  lg: { box: 36, glyph: 31, radius: 'rounded-[10px]' },
  xl: { box: 44, glyph: 38, radius: 'rounded-xl' },
} as const

export type BrandMarkSize = keyof typeof TILE_SIZES

/** 应用图标形态：浅色底 + 品牌标志，保持图标原有蓝紫橙配色 */
export function BrandLogo({
  size = 'md',
  className,
}: {
  size?: BrandMarkSize
  className?: string
}) {
  const tile = TILE_SIZES[size]
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center justify-center overflow-hidden border border-border/70 bg-white',
        tile.radius,
        className,
      )}
      style={{ width: tile.box, height: tile.box }}
    >
      <BrandMark size={tile.glyph} />
    </span>
  )
}
