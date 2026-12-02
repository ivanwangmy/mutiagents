import { useState } from 'react'
import { cn } from '../../lib/utils'
import { initialOf } from '../../lib/format'

const AVATAR_SIZES = {
  xs: 20,
  sm: 24,
  md: 32,
  lg: 40,
  xl: 52,
} as const

export type AvatarSize = keyof typeof AVATAR_SIZES

/**
 * 用户头像：优先展示图片，缺失或加载失败时回退为首字母。
 * Agent 头像使用 classroom/AgentAvatar，以便叠加后端下发的识别色。
 */
export function Avatar({
  name,
  src,
  size = 'md',
  ring = false,
  tone = 'brand',
  className,
}: {
  name: string
  src?: string | null
  size?: AvatarSize | number
  ring?: boolean
  tone?: 'brand' | 'neutral'
  className?: string
}) {
  const [failed, setFailed] = useState(false)
  const px = typeof size === 'number' ? size : AVATAR_SIZES[size]
  const showImage = Boolean(src) && !failed

  return (
    <span
      className={cn(
        'inline-flex shrink-0 select-none items-center justify-center overflow-hidden rounded-full font-semibold',
        tone === 'brand' ? 'bg-primary-soft text-primary' : 'bg-muted text-muted-foreground',
        ring && 'ring-2 ring-card',
        className,
      )}
      style={{ width: px, height: px, fontSize: px * 0.38 }}
      title={name}
    >
      {showImage ? (
        <img
          src={src ?? undefined}
          alt={name}
          className="h-full w-full object-cover"
          onError={() => setFailed(true)}
        />
      ) : (
        initialOf(name)
      )}
    </span>
  )
}
