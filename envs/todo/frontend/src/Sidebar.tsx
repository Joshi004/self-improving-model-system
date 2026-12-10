import type { Task, TaskList } from './api/client'
import { ListIcon } from './ui/icons'

export const ALL = 'All'

// The lists, as navigation, each with its count of open tasks.
export function Sidebar({ lists, tasks, selected, onSelect }: {
  lists: TaskList[]
  tasks: Task[]
  selected: string
  onSelect: (name: string) => void
}) {
  const open = (name: string) => tasks.filter((t) => !t.done && (name === ALL || t.list === name)).length
  return (
    <nav aria-label="Lists" className="w-56 shrink-0 overflow-y-auto border-r border-gray-200 bg-white p-3">
      <h2 className="mb-2 px-2 text-xs font-semibold uppercase tracking-wide text-gray-400">Lists</h2>
      <ul className="space-y-0.5">
        {[ALL, ...lists.map((l) => l.name)].map((name) => {
          const current = selected === name
          return (
            <li key={name}>
              <button
                type="button"
                aria-current={current ? 'page' : undefined}
                onClick={() => onSelect(name)}
                className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm ${
                  current ? 'bg-indigo-50 font-medium text-indigo-700' : 'text-gray-700 hover:bg-gray-100'
                }`}
              >
                <ListIcon className={current ? 'text-indigo-500' : 'text-gray-400'} />
                <span className="grow">{name === ALL ? 'All tasks' : name}</span>
                <span
                  aria-label={`${open(name)} open`}
                  className={`rounded-full px-1.5 text-xs ${current ? 'bg-indigo-100' : 'bg-gray-100 text-gray-500'}`}
                >
                  {open(name)}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
