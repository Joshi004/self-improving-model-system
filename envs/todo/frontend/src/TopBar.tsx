import type { WorldClock } from './api/client'
import { worldTime } from './format'
import { Button } from './ui/Button'
import { CalendarIcon, CheckIcon, PlusIcon } from './ui/icons'

// The app's name, the world's clock and the one place that creates a task.
export function TopBar({ clock, onNewTask }: { clock: WorldClock | undefined; onNewTask: () => void }) {
  return (
    <header className="flex h-14 shrink-0 items-center gap-4 border-b border-gray-200 bg-white px-4">
      <div className="flex items-center gap-2">
        <span className="flex h-7 w-7 items-center justify-center rounded-md bg-indigo-600 text-white">
          <CheckIcon />
        </span>
        <h1 className="text-base font-semibold">To-do</h1>
      </div>
      <div className="flex items-center gap-2 text-sm text-gray-600" aria-label="The world's date and time">
        <CalendarIcon className="text-gray-400" />
        <span>{clock ? worldTime(clock) : '…'}</span>
        {clock && (
          <span className="rounded bg-gray-100 px-1.5 py-0.5 font-mono text-xs text-gray-500">world {clock.world}</span>
        )}
      </div>
      <div className="ml-auto">
        <Button variant="primary" onClick={onNewTask}>
          <PlusIcon /> New task
        </Button>
      </div>
    </header>
  )
}
