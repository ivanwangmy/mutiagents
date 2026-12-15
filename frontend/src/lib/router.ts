import { useEffect, useState } from 'react'

export function navigate(path: string): void {
  if (window.location.pathname === path) return
  window.history.pushState({}, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

export function usePathname(): string {
  const [pathname, setPathname] = useState(window.location.pathname)

  useEffect(() => {
    const onChange = () => setPathname(window.location.pathname)
    window.addEventListener('popstate', onChange)
    return () => window.removeEventListener('popstate', onChange)
  }, [])

  return pathname
}

export function matchCourseId(pathname: string): string | null {
  const matched = /^\/courses\/([^/]+)$/.exec(pathname)
  return matched ? matched[1] : null
}

export function matchPresentationRoute(
  pathname: string,
): { courseId: string; presentationId: string } | null {
  const matched = /^\/courses\/([^/]+)\/presentations\/([^/]+)$/.exec(pathname)
  return matched ? { courseId: matched[1], presentationId: matched[2] } : null
}

export function matchSessionRoute(
  pathname: string,
): { courseId: string; sessionId: string } | null {
  const matched = /^\/courses\/([^/]+)\/sessions\/([^/]+)$/.exec(pathname)
  return matched ? { courseId: matched[1], sessionId: matched[2] } : null
}

export function matchDesignRoute(pathname: string): { courseId: string } | null {
  const matched = /^\/courses\/([^/]+)\/design$/.exec(pathname)
  return matched ? { courseId: matched[1] } : null
}

export function matchInsightsRoute(pathname: string): { courseId: string } | null {
  const matched = /^\/courses\/([^/]+)\/insights$/.exec(pathname)
  return matched ? { courseId: matched[1] } : null
}

export function matchLearningRoute(pathname: string): boolean {
  return pathname === '/learning'
}
