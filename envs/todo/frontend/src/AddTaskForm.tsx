import { useState, type FormEvent } from 'react'
import type { Priority, TaskList } from './api/client'
import { useCreateTask } from './api/queries'

export function AddTaskForm({ lists, defaultList }: { lists: TaskList[]; defaultList: string }) {
  const create = useCreateTask()
  const [title, setTitle] = useState('')
  const [list, setList] = useState(defaultList)
  const [due, setDue] = useState('')
  const [priority, setPriority] = useState<Priority>('medium')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim()) return
    create.mutate(
      { title: title.trim(), list, due_date: due || null, priority, notes: '' },
      { onSuccess: () => setTitle('') }
    )
  }

  return (
    <form onSubmit={submit} aria-label="Add a task" className="mb-4 flex flex-wrap items-end gap-2">
      <label className="flex grow flex-col text-xs text-gray-600">
        Title
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          maxLength={200}
          placeholder="What needs doing?"
          className="mt-1 rounded border border-gray-300 px-2 py-1.5 text-sm text-gray-900"
        />
      </label>
      <label className="flex flex-col text-xs text-gray-600">
        List
        <select
          value={list}
          onChange={(e) => setList(e.target.value)}
          className="mt-1 rounded border border-gray-300 px-2 py-1.5 text-sm text-gray-900"
        >
          {lists.map((l) => (
            <option key={l.id}>{l.name}</option>
          ))}
        </select>
      </label>
      <label className="flex flex-col text-xs text-gray-600">
        Due
        <input
          type="date"
          value={due}
          onChange={(e) => setDue(e.target.value)}
          className="mt-1 rounded border border-gray-300 px-2 py-1.5 text-sm text-gray-900"
        />
      </label>
      <label className="flex flex-col text-xs text-gray-600">
        Priority
        <select
          value={priority}
          onChange={(e) => setPriority(e.target.value as Priority)}
          className="mt-1 rounded border border-gray-300 px-2 py-1.5 text-sm text-gray-900"
        >
          <option value="low">low</option>
          <option value="medium">medium</option>
          <option value="high">high</option>
        </select>
      </label>
      <button
        type="submit"
        disabled={!title.trim() || create.isPending}
        className="rounded bg-gray-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40"
      >
        Add task
      </button>
      {create.error && (
        <p role="alert" className="w-full text-sm text-red-700">
          {create.error.message}
        </p>
      )}
    </form>
  )
}
