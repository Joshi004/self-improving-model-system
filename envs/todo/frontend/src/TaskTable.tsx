import { useState } from 'react'
import type { Priority, Task, TaskList } from './api/client'
import { useDeleteTask, useSetDone, useUpdateTask } from './api/queries'

const PRIORITY_STYLE: Record<Priority, string> = {
  high: 'text-red-700',
  medium: 'text-amber-700',
  low: 'text-gray-500'
}

interface Props {
  tasks: Task[]
  lists: TaskList[]
  today: string
  highlighted: ReadonlySet<number>
}

export function TaskTable({ tasks, lists, today, highlighted }: Props) {
  const [editing, setEditing] = useState<number | null>(null)
  if (!tasks.length) return <p className="text-sm text-gray-500">No tasks.</p>

  return (
    <table className="w-full border-collapse text-sm">
      <thead>
        <tr className="border-b border-gray-200 text-left text-xs uppercase tracking-wide text-gray-500">
          <th scope="col" className="w-12 py-2">Done</th>
          <th scope="col" className="py-2">Task</th>
          <th scope="col" className="py-2">List</th>
          <th scope="col" className="py-2">Due</th>
          <th scope="col" className="py-2">Priority</th>
          <th scope="col" className="py-2"><span className="sr-only">Actions</span></th>
        </tr>
      </thead>
      <tbody>
        {tasks.map((task) =>
          editing === task.id ? (
            <EditRow key={task.id} task={task} lists={lists} onClose={() => setEditing(null)} />
          ) : (
            <Row
              key={task.id}
              task={task}
              today={today}
              lit={highlighted.has(task.id)}
              onEdit={() => setEditing(task.id)}
            />
          )
        )}
      </tbody>
    </table>
  )
}

function Row({ task, today, lit, onEdit }: { task: Task; today: string; lit: boolean; onEdit: () => void }) {
  const setDone = useSetDone()
  const remove = useDeleteTask()
  const overdue = !task.done && task.due_date !== null && task.due_date < today
  return (
    <tr
      data-task-id={task.id}
      className={`border-b border-gray-100 transition-colors duration-700 ${lit ? 'bg-yellow-200' : ''}`}
    >
      <td className="py-2">
        <input
          type="checkbox"
          checked={task.done}
          aria-label={`${task.done ? 'Reopen' : 'Complete'} “${task.title}”`}
          onChange={() => setDone.mutate({ id: task.id, done: !task.done })}
          className="h-4 w-4"
        />
      </td>
      <td className="py-2">
        <span className={task.done ? 'text-gray-400 line-through' : 'text-gray-900'}>{task.title}</span>
        {task.notes && <span className="line-clamp-2 text-xs text-gray-500" title={task.notes}>{task.notes}</span>}
      </td>
      <td className="py-2 text-gray-700">{task.list}</td>
      <td className="py-2 whitespace-nowrap">
        {task.due_date ?? <span className="text-gray-400">—</span>}
        {overdue && (
          <span className="ml-2 rounded bg-red-100 px-1.5 py-0.5 text-xs font-medium text-red-800">overdue</span>
        )}
      </td>
      <td className={`py-2 ${PRIORITY_STYLE[task.priority]}`}>{task.priority}</td>
      <td className="py-2 text-right whitespace-nowrap">
        <button type="button" onClick={onEdit} className="mr-2 text-gray-600 hover:underline">
          Edit
        </button>
        <button type="button" onClick={() => remove.mutate(task.id)} className="text-red-700 hover:underline">
          Delete
        </button>
      </td>
    </tr>
  )
}

function EditRow({ task, lists, onClose }: { task: Task; lists: TaskList[]; onClose: () => void }) {
  const update = useUpdateTask()
  const [title, setTitle] = useState(task.title)
  const [list, setList] = useState(task.list)
  const [due, setDue] = useState(task.due_date ?? '')
  const [priority, setPriority] = useState<Priority>(task.priority)
  const [notes, setNotes] = useState(task.notes)

  const save = () =>
    update.mutate(
      { id: task.id, body: { title, list, due_date: due || null, priority, notes } },
      { onSuccess: onClose }
    )

  const field = 'rounded border border-gray-300 px-1.5 py-1 text-sm'
  return (
    <tr className="border-b border-gray-100 bg-gray-50">
      <td />
      <td className="py-2">
        <input aria-label="Title" value={title} onChange={(e) => setTitle(e.target.value)} className={`${field} w-full`} />
        <input aria-label="Notes" value={notes} placeholder="Notes" onChange={(e) => setNotes(e.target.value)} className={`${field} mt-1 w-full`} />
        {update.error && <p role="alert" className="mt-1 text-xs text-red-700">{update.error.message}</p>}
      </td>
      <td className="py-2">
        <select aria-label="List" value={list} onChange={(e) => setList(e.target.value)} className={field}>
          {lists.map((l) => <option key={l.id}>{l.name}</option>)}
        </select>
      </td>
      <td className="py-2">
        <input aria-label="Due date" type="date" value={due} onChange={(e) => setDue(e.target.value)} className={field} />
      </td>
      <td className="py-2">
        <select aria-label="Priority" value={priority} onChange={(e) => setPriority(e.target.value as Priority)} className={field}>
          <option value="low">low</option>
          <option value="medium">medium</option>
          <option value="high">high</option>
        </select>
      </td>
      <td className="py-2 text-right whitespace-nowrap">
        <button type="button" onClick={save} className="mr-2 font-medium text-gray-900 hover:underline">Save</button>
        <button type="button" onClick={onClose} className="text-gray-600 hover:underline">Cancel</button>
      </td>
    </tr>
  )
}
