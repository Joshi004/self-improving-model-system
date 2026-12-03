import { useState } from 'react'
import { ActivityPanel } from './ActivityPanel'
import { AddTaskForm } from './AddTaskForm'
import type { Task } from './api/client'
import { useLists, useTasks, useToday } from './api/queries'
import { TaskTable } from './TaskTable'
import { useHighlights } from './useHighlights'

const ALL = 'All'
const taskId = (t: Task) => t.id
const taskVersion = (t: Task) => t.updated_at

export function App() {
  const today = useToday().data?.today
  const lists = useLists().data ?? []
  const tasks = useTasks()
  const [selected, setSelected] = useState(ALL)
  const highlighted = useHighlights(tasks.data, taskId, taskVersion)

  const all = tasks.data ?? []
  const shown = selected === ALL ? all : all.filter((t) => t.list === selected)
  const openCount = (name: string) => all.filter((t) => !t.done && (name === ALL || t.list === name)).length

  return (
    <div className="flex min-h-screen bg-gray-50 text-gray-900">
      <nav aria-label="Lists" className="w-48 shrink-0 border-r border-gray-200 bg-white p-4">
        <h1 className="mb-1 text-lg font-semibold">To-do</h1>
        <p className="mb-4 text-xs text-gray-500">Today: {today ?? '…'}</p>
        <ul className="space-y-1">
          {[ALL, ...lists.map((l) => l.name)].map((name) => (
            <li key={name}>
              <button
                type="button"
                aria-current={selected === name ? 'page' : undefined}
                onClick={() => setSelected(name)}
                className={`flex w-full justify-between rounded px-2 py-1.5 text-left text-sm ${
                  selected === name ? 'bg-gray-900 text-white' : 'text-gray-700 hover:bg-gray-100'
                }`}
              >
                <span>{name}</span>
                <span aria-label={`${openCount(name)} open`}>{openCount(name)}</span>
              </button>
            </li>
          ))}
        </ul>
      </nav>

      <main className="min-w-0 grow p-6">
        <h2 className="mb-4 text-xl font-semibold">{selected === ALL ? 'All tasks' : selected}</h2>
        {lists.length > 0 && (
          <AddTaskForm key={selected} lists={lists} defaultList={selected === ALL ? lists[0].name : selected} />
        )}
        {tasks.error ? (
          <p role="alert" className="text-sm text-red-700">Cannot reach the backend: {tasks.error.message}</p>
        ) : (
          <TaskTable tasks={shown} lists={lists} today={today ?? ''} highlighted={highlighted} />
        )}
      </main>

      <ActivityPanel />
    </div>
  )
}
