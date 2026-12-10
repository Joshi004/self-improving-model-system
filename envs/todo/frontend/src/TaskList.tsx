import type { Task } from './api/client'
import { Button } from './ui/Button'
import { TaskRow } from './TaskRow'

interface Props {
  tasks: Task[]
  today: string
  showList: boolean
  highlighted: ReadonlySet<number>
  filtered: boolean
  emptyText: string
  onOpen: (id: number) => void
  onClearFilters: () => void
}

export function TaskList({ tasks, today, showList, highlighted, filtered, emptyText, onOpen, onClearFilters }: Props) {
  if (!tasks.length) {
    return (
      <div className="rounded-lg border border-dashed border-gray-300 bg-white px-4 py-10 text-center text-sm text-gray-500">
        {filtered ? (
          <>
            <p className="mb-3">No tasks match these filters.</p>
            <Button size="sm" onClick={onClearFilters}>
              Clear filters
            </Button>
          </>
        ) : (
          <p>{emptyText}</p>
        )}
      </div>
    )
  }
  return (
    <ul aria-label="Tasks" className="overflow-hidden rounded-lg border border-gray-200 bg-white">
      {tasks.map((task) => (
        <TaskRow
          key={task.id}
          task={task}
          today={today}
          showList={showList}
          lit={highlighted.has(task.id)}
          onOpen={() => onOpen(task.id)}
        />
      ))}
    </ul>
  )
}
