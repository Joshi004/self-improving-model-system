// Everything about one task, and every change the tools can make to it, in a panel at the right edge.
//   Details: the task's own fields, saved together with "Save changes" (only the fields you changed).
//   Tags and subtasks: each change takes effect at once, as the tools do it.
// The panel shows the live task from the page's one-second refresh, so an agent's change appears here
// too; the fields you are editing are filled once, when the panel opens, so the refresh never
// overwrites what you type.
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import type { Priority, Subtask, Task, TaskList } from './api/client'
import {
  splitTags,
  useAddSubtask,
  useAddTags,
  useDeleteSubtask,
  useDeleteTask,
  useRemoveTags,
  useRenameSubtask,
  useSetDone,
  useSetSubtaskDone,
  useUpdateTask
} from './api/queries'
import { dueState } from './format'
import { Badge, TagChip } from './ui/Badge'
import { Button, IconButton } from './ui/Button'
import { Dialog } from './ui/Dialog'
import { ErrorText, Field, INPUT } from './ui/Field'
import { CloseIcon, PencilIcon, TrashIcon } from './ui/icons'

interface Props {
  task: Task | undefined // undefined: no task open, or the open one is gone
  open: boolean
  lists: TaskList[]
  today: string
  onClose: () => void
}

export function TaskDetails({ task, open, lists, today, onClose }: Props) {
  return (
    <Dialog open={open} onClose={onClose} label={task ? `Task “${task.title}”` : 'Task'} variant="panel">
      {task ? <Body key={task.id} task={task} lists={lists} today={today} onClose={onClose} /> : <Gone onClose={onClose} />}
    </Dialog>
  )
}

// The task was deleted (by anyone) or the world was reset while the panel was open.
function Gone({ onClose }: { onClose: () => void }) {
  // the page re-renders every second with a new onClose: keep the latest, and start the timer once
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    const timer = setTimeout(() => close.current(), 2000)
    return () => clearTimeout(timer)
  }, [])
  return (
    <div className="p-6 text-sm text-gray-600">
      <p className="mb-4">This task no longer exists: it was deleted, or the world was reset.</p>
      <Button onClick={onClose}>Close</Button>
    </div>
  )
}

function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="border-b border-gray-200 px-5 py-4">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  )
}

function Body({ task, lists, today, onClose }: { task: Task; lists: TaskList[]; today: string; onClose: () => void }) {
  const due = dueState(task.due_date, task.done, today)
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-start gap-3 border-b border-gray-200 px-5 py-4">
        <div className="min-w-0 grow">
          <div className="mb-1 flex flex-wrap items-center gap-1.5 text-xs text-gray-500">
            <span className="font-mono">#{task.id}</span>
            <Badge>{task.list}</Badge>
            {task.done ? <Badge tone="green">Done</Badge> : <Badge tone="sky">Open</Badge>}
            {due === 'overdue' && <Badge tone="red">Overdue</Badge>}
            {due === 'today' && <Badge tone="amber">Due today</Badge>}
          </div>
          <h2 className={`text-lg font-semibold ${task.done ? 'text-gray-400 line-through' : ''}`}>{task.title}</h2>
        </div>
        <IconButton aria-label="Close" onClick={onClose}>
          <CloseIcon />
        </IconButton>
      </div>

      <div className="grow overflow-y-auto">
        <DetailsForm task={task} lists={lists} />
        <Tags task={task} />
        <Subtasks task={task} />
      </div>

      <Footer task={task} onClose={onClose} />
    </div>
  )
}

// --- the task's own fields -------------------------------------------------------------------

interface Values {
  title: string
  notes: string
  list: string
  due: string // '' for none
  priority: Priority
  remindAt: string // YYYY-MM-DDTHH:MM, '' for none
}

const valuesOf = (t: Task): Values => ({
  title: t.title,
  notes: t.notes,
  list: t.list,
  due: t.due_date ?? '',
  priority: t.priority,
  remindAt: t.remind_at?.slice(0, 16) ?? ''
})

function DetailsForm({ task, lists }: { task: Task; lists: TaskList[] }) {
  const update = useUpdateTask()
  const [base, setBase] = useState(() => valuesOf(task)) // what the fields started from
  const [v, setV] = useState(base)
  const [saved, setSaved] = useState(false)
  const set = (change: Partial<Values>) => {
    setV({ ...v, ...change })
    setSaved(false)
  }
  const changed = (Object.keys(v) as (keyof Values)[]).filter((k) => v[k] !== base[k])

  const save = (event: FormEvent) => {
    event.preventDefault()
    if (!changed.length) return
    // only what you changed, so a field the agent changed meanwhile is not written back
    const body: Record<string, unknown> = {}
    if (changed.includes('title')) body.title = v.title.trim()
    if (changed.includes('notes')) body.notes = v.notes
    if (changed.includes('list')) body.list = v.list
    if (changed.includes('due')) body.due_date = v.due || null
    if (changed.includes('priority')) body.priority = v.priority
    if (changed.includes('remindAt')) body.remind_at = v.remindAt || null
    update.mutate(
      { id: task.id, body },
      {
        onSuccess: () => {
          setBase(v)
          setSaved(true)
        }
      }
    )
  }

  return (
    <Section title="Details">
      <form onSubmit={save} className="space-y-3">
        <ErrorText error={update.error} />
        <Field label="Title">
          <input required maxLength={200} value={v.title} onChange={(e) => set({ title: e.target.value })} className={INPUT} />
        </Field>
        <Field label="Notes">
          <textarea rows={3} value={v.notes} onChange={(e) => set({ notes: e.target.value })} placeholder="No notes" className={INPUT} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="List">
            <select value={v.list} onChange={(e) => set({ list: e.target.value })} className={INPUT}>
              {lists.map((l) => (
                <option key={l.id}>{l.name}</option>
              ))}
            </select>
          </Field>
          <Field label="Priority">
            <select value={v.priority} onChange={(e) => set({ priority: e.target.value as Priority })} className={INPUT}>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </Field>
          <Field label="Due date">
            <input type="date" value={v.due} onChange={(e) => set({ due: e.target.value })} className={INPUT} />
          </Field>
          <Field label="Reminder">
            <input type="datetime-local" value={v.remindAt} onChange={(e) => set({ remindAt: e.target.value })} className={INPUT} />
          </Field>
        </div>
        <div className="flex items-center gap-2">
          <Button type="submit" variant="primary" size="sm" disabled={!changed.length || update.isPending}>
            {update.isPending ? 'Saving…' : 'Save changes'}
          </Button>
          {changed.length > 0 && (
            <Button size="sm" variant="ghost" onClick={() => setV(base)}>
              Discard
            </Button>
          )}
          {(v.due || v.remindAt) && (
            <span className="ml-auto flex gap-1">
              {v.due && (
                <Button size="sm" variant="ghost" onClick={() => set({ due: '' })}>
                  Clear due date
                </Button>
              )}
              {v.remindAt && (
                <Button size="sm" variant="ghost" onClick={() => set({ remindAt: '' })}>
                  Clear reminder
                </Button>
              )}
            </span>
          )}
          {saved && !changed.length && <span className="text-xs text-green-700">Saved</span>}
        </div>
      </form>
    </Section>
  )
}

// --- tags ------------------------------------------------------------------------------------

function Tags({ task }: { task: Task }) {
  const add = useAddTags()
  const remove = useRemoveTags()
  const [text, setText] = useState('')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const tags = splitTags(text)
    if (!tags.length) return
    add.mutate({ id: task.id, tags }, { onSuccess: () => setText('') })
  }

  return (
    <Section title="Tags">
      <div className="space-y-2">
        <ErrorText error={add.error ?? remove.error} />
        {task.tags.length ? (
          <div className="flex flex-wrap gap-1.5">
            {task.tags.map((tag) => (
              <TagChip key={tag} tag={tag} onRemove={() => remove.mutate({ id: task.id, tags: [tag] })} />
            ))}
          </div>
        ) : (
          <p className="text-xs text-gray-500">No tags.</p>
        )}
        <form onSubmit={submit} className="flex gap-2">
          <input
            aria-label="Add tags"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Add a tag (commas for several)"
            className={INPUT}
          />
          <Button type="submit" size="md" disabled={!text.trim() || add.isPending}>
            Add
          </Button>
        </form>
      </div>
    </Section>
  )
}

// --- subtasks --------------------------------------------------------------------------------

function Subtasks({ task }: { task: Task }) {
  const add = useAddSubtask()
  const [title, setTitle] = useState('')
  const total = task.subtasks.length
  const done = task.subtasks.filter((s) => s.done).length

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim()) return
    add.mutate({ taskId: task.id, title: title.trim() }, { onSuccess: () => setTitle('') })
  }

  return (
    <Section title="Subtasks" aside={total > 0 && <span className="text-xs text-gray-500">{done} of {total} done</span>}>
      <div className="space-y-2">
        {total > 0 && (
          <div className="h-1.5 overflow-hidden rounded-full bg-gray-100" aria-hidden="true">
            <div className="h-full rounded-full bg-indigo-500 transition-all" style={{ width: `${(100 * done) / total}%` }} />
          </div>
        )}
        <ErrorText error={add.error} />
        {total > 0 ? (
          <ul aria-label={`Subtasks of “${task.title}”`} className="divide-y divide-gray-100">
            {task.subtasks.map((s) => (
              <SubtaskItem key={s.id} subtask={s} />
            ))}
          </ul>
        ) : (
          <p className="text-xs text-gray-500">No subtasks.</p>
        )}
        <form onSubmit={submit} className="flex gap-2">
          <input
            aria-label="Add a subtask"
            value={title}
            maxLength={200}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Add a subtask"
            className={INPUT}
          />
          <Button type="submit" disabled={!title.trim() || add.isPending}>
            Add
          </Button>
        </form>
      </div>
    </Section>
  )
}

function SubtaskItem({ subtask }: { subtask: Subtask }) {
  const setDone = useSetSubtaskDone()
  const rename = useRenameSubtask()
  const remove = useDeleteSubtask()
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState(subtask.title)

  const startEditing = () => {
    setTitle(subtask.title)
    setEditing(true)
  }
  const save = (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim() || title.trim() === subtask.title) return setEditing(false)
    rename.mutate({ id: subtask.id, title: title.trim() }, { onSuccess: () => setEditing(false) })
  }

  return (
    <li data-subtask-id={subtask.id} className="group py-1.5">
      <div className="flex items-center gap-2.5">
        <input
          type="checkbox"
          checked={subtask.done}
          aria-label={`${subtask.done ? 'Untick' : 'Tick off'} subtask “${subtask.title}”`}
          onChange={() => setDone.mutate({ id: subtask.id, done: !subtask.done })}
          className="h-4 w-4 shrink-0 cursor-pointer accent-indigo-600"
        />
        {editing ? (
          <form onSubmit={save} className="flex grow gap-2">
            <input
              autoFocus
              aria-label={`New title for subtask “${subtask.title}”`}
              value={title}
              maxLength={200}
              onChange={(e) => setTitle(e.target.value)}
              onKeyDown={(e: KeyboardEvent) => e.key === 'Escape' && (e.preventDefault(), setEditing(false))}
              className={`${INPUT} py-1`}
            />
            <Button type="submit" size="sm" variant="primary" disabled={rename.isPending}>
              Save
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </form>
        ) : (
          <>
            <span
              onDoubleClick={startEditing}
              className={`grow text-sm ${subtask.done ? 'text-gray-400 line-through' : 'text-gray-800'}`}
            >
              {subtask.title}
            </span>
            <IconButton aria-label={`Rename subtask “${subtask.title}”`} onClick={startEditing} className="opacity-60 group-hover:opacity-100">
              <PencilIcon width={14} height={14} />
            </IconButton>
            <IconButton
              aria-label={`Delete subtask “${subtask.title}”`}
              onClick={() => remove.mutate(subtask.id)}
              className="opacity-60 hover:text-red-600 group-hover:opacity-100"
            >
              <TrashIcon width={14} height={14} />
            </IconButton>
          </>
        )}
      </div>
      <div className="mt-1 empty:hidden">
        <ErrorText error={setDone.error ?? rename.error ?? remove.error} />
      </div>
    </li>
  )
}

// --- done and delete ------------------------------------------------------------------------

function Footer({ task, onClose }: { task: Task; onClose: () => void }) {
  const setDone = useSetDone()
  const remove = useDeleteTask()
  const [confirming, setConfirming] = useState(false)
  const n = task.subtasks.length

  return (
    <div className="border-t border-gray-200 bg-gray-50 px-5 py-3">
      <ErrorText error={setDone.error ?? remove.error} />
      {confirming ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="grow text-sm text-gray-700">
            Delete this task{n ? ` and its ${n} subtask${n === 1 ? '' : 's'}` : ''}? This can't be undone.
          </span>
          <Button size="sm" onClick={() => setConfirming(false)}>
            Cancel
          </Button>
          <Button size="sm" variant="danger" disabled={remove.isPending} onClick={() => remove.mutate(task.id, { onSuccess: onClose })}>
            Delete
          </Button>
        </div>
      ) : (
        <div className="flex items-center gap-2">
          <Button size="sm" variant={task.done ? 'secondary' : 'primary'} onClick={() => setDone.mutate({ id: task.id, done: !task.done })}>
            {task.done ? 'Reopen task' : 'Mark as done'}
          </Button>
          <Button size="sm" variant="ghost" className="ml-auto text-red-600 hover:bg-red-50 hover:text-red-700" onClick={() => setConfirming(true)}>
            <TrashIcon width={14} height={14} /> Delete task
          </Button>
        </div>
      )}
    </div>
  )
}
