// Narrows the list on screen, as list_tasks can: by status, priority and tag. It filters the tasks
// the page already has, in the browser.
import type { Priority, Task } from './api/client'
import { Button } from './ui/Button'
import { INPUT } from './ui/Field'
import { FilterIcon } from './ui/icons'
import { SegmentedControl } from './ui/SegmentedControl'

export interface TaskFilter {
  status: 'all' | 'open' | 'done'
  priority: 'any' | Priority
  tag: string // '' for any
}

export const NO_FILTER: TaskFilter = { status: 'all', priority: 'any', tag: '' }

export const isFiltered = (f: TaskFilter) =>
  f.status !== NO_FILTER.status || f.priority !== NO_FILTER.priority || f.tag !== NO_FILTER.tag

export function applyFilter(tasks: Task[], f: TaskFilter): Task[] {
  return tasks.filter(
    (t) =>
      (f.status === 'all' || t.done === (f.status === 'done')) &&
      (f.priority === 'any' || t.priority === f.priority) &&
      (!f.tag || t.tags.includes(f.tag))
  )
}

const STATUS = [
  { value: 'all', label: 'All' },
  { value: 'open', label: 'Open' },
  { value: 'done', label: 'Done' }
] as const

export function FilterBar({ tasks, value, onChange }: {
  tasks: Task[] // every task, for the tags in use
  value: TaskFilter
  onChange: (value: TaskFilter) => void
}) {
  const inUse = new Set(tasks.flatMap((t) => t.tags))
  if (value.tag) inUse.add(value.tag) // keep the chosen tag even when no task has it any more
  const tags = [...inUse].sort()
  const set = (change: Partial<TaskFilter>) => onChange({ ...value, ...change })
  const select = `${INPUT} w-auto py-1 text-xs`

  return (
    <section
      aria-label="Filter"
      className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-gray-200 bg-white px-3 py-2"
    >
      <span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-gray-500">
        <FilterIcon className="text-gray-400" /> Filter
      </span>
      <div className="flex items-center gap-2 text-xs text-gray-600">
        Status
        <SegmentedControl label="Status" value={value.status} options={STATUS} onChange={(status) => set({ status })} />
      </div>
      <label className="flex items-center gap-2 text-xs text-gray-600">
        Priority
        <select value={value.priority} onChange={(e) => set({ priority: e.target.value as TaskFilter['priority'] })} className={select}>
          <option value="any">Any</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
      </label>
      <label className="flex items-center gap-2 text-xs text-gray-600">
        Tag
        <select value={value.tag} onChange={(e) => set({ tag: e.target.value })} className={select}>
          <option value="">Any</option>
          {tags.map((tag) => (
            <option key={tag} value={tag}>
              #{tag}
            </option>
          ))}
        </select>
      </label>
      {isFiltered(value) && (
        <Button variant="ghost" size="sm" onClick={() => onChange(NO_FILTER)} className="ml-auto">
          Clear filters
        </Button>
      )}
    </section>
  )
}
