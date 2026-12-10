// The page's layout: the top bar (clock, New task), the lists, the filter bar and the tasks, and the
// live activity log. A task opens in the details panel; New task opens its own dialog.
import { useState } from 'react'
import { ActivityPanel } from './ActivityPanel'
import type { Task } from './api/client'
import { useLists, useTasks, useWorldClock } from './api/queries'
import { applyFilter, FilterBar, isFiltered, NO_FILTER, type TaskFilter } from './FilterBar'
import { NewTaskDialog } from './NewTaskDialog'
import { ALL, Sidebar } from './Sidebar'
import { TaskDetails } from './TaskDetails'
import { TaskList } from './TaskList'
import { TopBar } from './TopBar'
import { useHighlights } from './useHighlights'

const taskId = (t: Task) => t.id
// updated_at moves on every write to the task; a subtask write changes only its subtasks
const taskVersion = (t: Task) => `${t.updated_at} ${JSON.stringify(t.subtasks)}`

export function App() {
  const clock = useWorldClock().data
  const today = clock?.today ?? ''
  const lists = useLists().data ?? []
  const tasks = useTasks()
  const [selected, setSelected] = useState(ALL)
  const [filter, setFilter] = useState<TaskFilter>(NO_FILTER)
  const [openId, setOpenId] = useState<number | null>(null)
  const [creating, setCreating] = useState(false)
  const highlighted = useHighlights(tasks.data, taskId, taskVersion)

  const all = tasks.data ?? []
  const inList = selected === ALL ? all : all.filter((t) => t.list === selected)
  const shown = applyFilter(inList, filter)
  const openCount = inList.filter((t) => !t.done).length
  const name = selected === ALL ? 'All tasks' : selected

  return (
    <div className="flex h-dvh flex-col bg-gray-50 text-gray-900">
      <TopBar clock={clock} onNewTask={() => setCreating(true)} />
      <div className="flex min-h-0 grow">
        <Sidebar lists={lists} tasks={all} selected={selected} onSelect={setSelected} />

        <main className="min-w-0 grow overflow-y-auto">
          <div className="mx-auto max-w-4xl space-y-4 px-6 py-5">
            <div className="flex items-baseline justify-between">
              <h2 className="text-xl font-semibold">{name}</h2>
              <p className="text-sm text-gray-500">
                {openCount} open · {inList.length} in all
                {isFiltered(filter) && (
                  <span className="ml-2 rounded bg-indigo-50 px-1.5 py-0.5 text-xs font-medium text-indigo-700">
                    showing {shown.length}
                  </span>
                )}
              </p>
            </div>
            {tasks.error ? (
              <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                Cannot reach the backend: {tasks.error.message}
              </p>
            ) : (
              <>
                <FilterBar tasks={all} value={filter} onChange={setFilter} />
                <TaskList
                  tasks={shown}
                  today={today}
                  showList={selected === ALL}
                  highlighted={highlighted}
                  filtered={isFiltered(filter)}
                  emptyText={tasks.isLoading ? 'Loading…' : `No tasks in ${name}.`}
                  onOpen={setOpenId}
                  onClearFilters={() => setFilter(NO_FILTER)}
                />
              </>
            )}
          </div>
        </main>

        <ActivityPanel />
      </div>

      <NewTaskDialog
        open={creating}
        onClose={() => setCreating(false)}
        lists={lists}
        defaultList={selected === ALL ? (lists[0]?.name ?? 'Work') : selected}
      />
      <TaskDetails
        open={openId !== null}
        task={all.find((t) => t.id === openId)}
        lists={lists}
        today={today}
        onClose={() => setOpenId(null)}
      />
    </div>
  )
}
