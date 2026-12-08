import { useEffect, useState } from 'react'
import { ArrowRight, BookOpen, MoreHorizontal, Plus, Trash2, Users, Pencil } from 'lucide-react'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { CreateCourseDialog } from '../components/course/CreateCourseDialog'
import { EditCourseDialog } from '../components/course/EditCourseDialog'
import { JoinCourseBar } from '../components/course/JoinCourseBar'
import { Dropdown, DropdownItem } from '../components/ui/dropdown'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../components/ui/dialog'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { EmptyState, ErrorState } from '../components/ui/states'
import { Skeleton } from '../components/ui/skeleton'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import type { CourseSummary } from '../types/user'

export function CoursesPage() {
  const user = useAuth((state) => state.user)
  const isTeacher = user?.role === 'teacher'
  const [courses, setCourses] = useState<CourseSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const [editCourse, setEditCourse] = useState<CourseSummary | null>(null)
  const [deleteCourse, setDeleteCourse] = useState<CourseSummary | null>(null)
  const [deleting, setDeleting] = useState(false)

  const load = async () => {
    try {
      setCourses(await api.listCourses())
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : '课程加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const confirmDelete = async () => {
    if (!deleteCourse) return
    setDeleting(true)
    try {
      await api.deleteCourse(deleteCourse.id)
      setDeleteCourse(null)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除失败')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <WorkspaceShell
      title="课程空间"
      description={
        isTeacher
          ? '管理课程成员与课件，并从课程中发起智播课堂和自由讨论'
          : '查看已加入的课程，课程是你参与课堂和讨论的上下文来源'
      }
      action={
        isTeacher ? (
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" />
            新建课程
          </Button>
        ) : null
      }
    >
      {error ? <ErrorState message={error} className="mb-4" /> : null}

      {!isTeacher ? <div className="mb-5">{<JoinCourseBar onJoined={load} />}</div> : null}

      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-block-title">我的课程</h2>
        <span className="text-meta">{courses.length} 门</span>
      </div>

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} className="h-[150px] rounded-lg border border-border" />
          ))}
        </div>
      ) : courses.length === 0 ? (
        <div className="rounded-lg border border-dashed border-border bg-card/60">
          <EmptyState
            icon={<BookOpen className="h-4 w-4" />}
            title={isTeacher ? '还没有课程' : '还没有加入课程'}
            description={
              isTeacher
                ? '新建一门课程，即可上传课件、开设智播课堂和发起自由讨论。'
                : '向任课教师索取邀请码，在上方输入后即可加入课程。'
            }
            action={
              isTeacher ? (
                <Button size="sm" onClick={() => setCreateOpen(true)}>
                  创建第一门课程
                </Button>
              ) : null
            }
          />
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {courses.map((course) => (
            <Card key={course.id} className="flex flex-col p-4 transition-[border-color,box-shadow] hover:border-input hover:shadow-card-hover">
              <div className="flex items-start justify-between gap-2">
                <h3
                  className="min-w-0 flex-1 cursor-pointer truncate text-section-title"
                  onClick={() => navigate(`/courses/${course.id}`)}
                >
                  {course.name}
                </h3>
                {isTeacher ? (
                  <Dropdown
                    trigger={({ toggle }) => (
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        title="更多操作"
                        onClick={(e) => {
                          e.stopPropagation()
                          toggle()
                        }}
                      >
                        <MoreHorizontal className="h-4 w-4" />
                      </Button>
                    )}
                  >
                    <DropdownItem icon={<Pencil className="h-3.5 w-3.5" />} onSelect={() => setEditCourse(course)}>
                      编辑课程
                    </DropdownItem>
                    <DropdownItem danger icon={<Trash2 className="h-3.5 w-3.5" />} onSelect={() => setDeleteCourse(course)}>
                      删除课程
                    </DropdownItem>
                  </Dropdown>
                ) : null}
                <Badge variant={course.status === 'active' ? 'success' : 'neutral'} className="shrink-0">
                  {course.status === 'active' ? '进行中' : '已归档'}
                </Badge>
              </div>
              <p className="mt-1 truncate text-caption text-muted-foreground">
                {isTeacher ? course.term : `${course.teacher_name ?? '教师'} · ${course.term}`}
              </p>

              <div
                className="mt-auto flex cursor-pointer items-center justify-between border-t border-border/70 pt-3 text-[11px]"
                onClick={() => navigate(`/courses/${course.id}`)}
              >
                <span className="inline-flex items-center gap-1 text-muted-foreground">
                  <Users className="h-3 w-3" />
                  {course.member_count} 名成员
                </span>
                <span className="inline-flex items-center gap-1 font-medium text-foreground/70 transition-colors hover:text-foreground">
                  进入课程
                  <ArrowRight className="h-3 w-3" />
                </span>
              </div>
            </Card>
          ))}
        </div>
      )}

      {isTeacher ? (
        <>
          <CreateCourseDialog open={createOpen} onOpenChange={setCreateOpen} onCreated={load} />
          <EditCourseDialog
            course={editCourse}
            open={editCourse !== null}
            onOpenChange={(open: boolean) => !open && setEditCourse(null)}
            onSaved={load}
          />
          {deleteCourse ? (
            <Dialog open onOpenChange={(open: boolean) => !open && setDeleteCourse(null)}>
              <DialogContent className="left-1/2 top-1/2 w-[400px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 rounded-xl p-6">
                <DialogTitle>删除课程</DialogTitle>
                <DialogDescription className="mt-2 text-sm leading-relaxed">
                  删除课程后，该课程将不再出现在你的课程列表中。
                  与课程相关的课堂、学生参与记录及其他业务数据可能受到影响，请确认是否继续。
                </DialogDescription>
                <div className="mt-5 flex justify-end gap-2">
                  <Button variant="outline" onClick={() => setDeleteCourse(null)}>
                    取消
                  </Button>
                  <Button variant="destructive" disabled={deleting} onClick={confirmDelete}>
                    {deleting ? '删除中…' : '确认删除'}
                  </Button>
                </div>
              </DialogContent>
            </Dialog>
          ) : null}
        </>
      ) : null}
    </WorkspaceShell>
  )
}
