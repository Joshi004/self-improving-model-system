// One task in the list: read only, apart from its checkbox. Clicking it opens the details panel.
import type { Task } from './api/client'
import { useSetDone } from './api/queries'
import { dayTime, dueState, shortDate } from './format'
import { Badge, PRIORITY_DOT, TagChip } from './ui/Badge'
import { BellIcon, CalendarIcon, ChecklistIcon } from './ui/icons'

interface Props {
  task: Task
  today: string
  showList: boolean
  lit: boolean // changed in the last moments: highlighted
  onOpen: () => void
}

export function TaskRow({ task, today, showList, lit, onOpen }: Props) {
  const setDone = useSetDone()
  const due = dueState(task.due_date, task.done, today)
  const subtasksDone = task.subtasks.filter((s) => s.done).length

  return (
    <li
      data-task-id={task.id}
      className={`group flex items-start gap-3 border-b border-gray-100 px-4 py-3 transition-colors duration-700 last:border-b-0 ${
        lit ? 'bg-yellow-100' : 'hover:bg-gray-50'
      }`}
    >
      <input
        type="checkbox"
        checked={task.done}
        aria-label={`${task.done ? 'Reopen' : 'Complete'} “${task.title}”`}
        onChange={() => setDone.mutate({ id: task.id, done: !task.done })}
        className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer rounded border-gray-300 accent-indigo-600"
      />
      <button
        type="button"
        onClick={onOpen}
        aria-label={`Open “${task.title}”`}
        className="min-w-0 grow cursor-pointer text-left focus:outline-none"
      >
        <span className="flex items-start gap-3">
          <span className="min-w-0 grow">
            <span className={`block truncate text-sm font-medium ${task.done ? 'text-gray-400 line-through' : 'text-gray-900'}`}>
              {task.title}
            </span>
            {task.notes && <span className="block truncate text-xs text-gray-500">{task.notes}</span>}
          </span>
          <span className="flex shrink-0 items-center gap-1.5 text-xs capitalize text-gray-600">
            <span className={`h-2 w-2 rounded-full ${PRIORITY_DOT[task.priority]}`} aria-hidden="true" />
            {task.priority}
          </span>
        </span>
        <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-500">
          {showList && <Badge>{task.list}</Badge>}
          {task.due_date && (
            <span className="inline-flex items-center gap-1">
              <CalendarIcon width={13} height={13} className="text-gray-400" />
              Due {shortDate(task.due_date, today)}
              {due === 'overdue' && <Badge tone="red">Overdue</Badge>}
              {due === 'today' && <Badge tone="amber">Today</Badge>}
            </span>
          )}
          {task.remind_at && (
            <span className="inline-flex items-center gap-1">
              <BellIcon width={13} height={13} className="text-gray-400" />
              {dayTime(task.remind_at, today)}
            </span>
          )}
          {task.subtasks.length > 0 && (
            <span className="inline-flex items-center gap-1">
              <ChecklistIcon width={13} height={13} className="text-gray-400" />
              {subtasksDone}/{task.subtasks.length}
            </span>
          )}
          {task.tags.length > 0 && (
            <span className="inline-flex flex-wrap gap-1">
              {task.tags.map((tag) => (
                <TagChip key={tag} tag={tag} />
              ))}
            </span>
          )}
        </span>
      </button>
    </li>
  )
}
