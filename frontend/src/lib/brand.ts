/**
 * EduMAIS 品牌常量。
 * 所有品牌名称统一从此处读取，避免页面各自硬编码中英文名称。
 */
export const BRAND = {
  name: 'EduMAIS',
  fullName: 'Educational Multi-Agent Intelligence System',
  zhName: '教育多智能体智能协作平台',
  shortZhName: '多智能体智能协作平台',
  copyrightHolder: 'EduMAIS',
} as const

/** 页面标题统一格式：EduMAIS · 页面名 */
export function documentTitle(page?: string): string {
  return page ? `${BRAND.name} · ${page}` : `${BRAND.name} · ${BRAND.zhName}`
}
