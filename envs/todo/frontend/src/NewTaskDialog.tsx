// Creates a task with every field the backend takes. Opened only by the top bar's "New task" button.
import { useState, type FormEvent } from 'react'
import type { Priority, TaskList } from './api/client'
import { splitTags, useCreateTask } from './api/queries'
import { TagChip } from './ui/Badge'
import { Button, IconButton } from './ui/Button'
import { Dialog } from './ui/Dialog'
import { ErrorText, Field, INPUT } from './ui/Field'
import { CloseIcon } from './ui/icons'

interface Props {
  open: boolean
  onClose: () => void
  lists: TaskList[]
  defaultList: string
}

export function NewTaskDialog({ open, onClose, lists, defaultList }: Props) {
  return (
    <Dialog open={open} onClose={onClose} label="New task">
      <NewTaskForm lists={lists} defaultList={defaultList} onClose={onClose} />
    </Dialog>
  )
}

// Mounted each time the dialog opens, so it starts empty.
function NewTaskForm({ lists, defaultList, onClose }: Omit<Props, 'open'>) {
  const create = useCreateTask()
  const [title, setTitle] = useState('')
  const [list, setList] = useState(defaultList)
  const [due, setDue] = useState('')
  const [priority, setPriority] = useState<Priority>('medium')
  const [remindAt, setRemindAt] = useState('') // YYYY-MM-DDTHH:MM, from the datetime-local field
  const [tags, setTags] = useState('')
  const [notes, setNotes] = useState('')
  // as the backend will store them: lowercased, unique, sorted
  const preview = [...new Set(splitTags(tags).map((t) => t.toLowerCase()))].sort()

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!title.trim()) return
    create.mutate(
      {
        title: title.trim(),
        list,
        due_date: due || null,
        priority,
        notes: notes.trim(),
        tags: splitTags(tags),
        remind_at: remindAt || null
      },
      { onSuccess: onClose }
    )
  }

  return (
    <form onSubmit={submit}>
      <div className="flex items-center justify-between border-b border-gray-200 px-5 py-3">
        <h2 className="text-base font-semibold">New task</h2>
        <IconButton aria-label="Close" onClick={onClose}>
          <CloseIcon />
        </IconButton>
      </div>

      <div className="space-y-4 px-5 py-4">
        <ErrorText error={create.error} />
        <Field label="Title">
          <input
            autoFocus
            required
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="What needs doing?"
            className={INPUT}
          />
        </Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="List">
            <select value={list} onChange={(e) => setList(e.target.value)} className={INPUT}>
              {lists.map((l) => (
                <option key={l.id}>{l.name}</option>
              ))}
            </select>
          </Field>
          <Field label="Priority">
            <select value={priority} onChange={(e) => setPriority(e.target.value as Priority)} className={INPUT}>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </Field>
          <Field label="Due date">
            <input type="date" value={due} onChange={(e) => setDue(e.target.value)} className={INPUT} />
          </Field>
          <Field label="Reminder">
            <input type="datetime-local" value={remindAt} onChange={(e) => setRemindAt(e.target.value)} className={INPUT} />
          </Field>
        </div>
        <Field
          label="Tags"
          hint={
            preview.length ? (
              <span className="flex flex-wrap gap-1">
                {preview.map((t) => (
                  <TagChip key={t} tag={t} />
                ))}
              </span>
            ) : (
              'Separate tags with commas: lowercase letters, digits and hyphens.'
            )
          }
        >
          <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="phone, urgent" className={INPUT} />
        </Field>
        <Field label="Notes">
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} placeholder="Optional details" className={INPUT} />
        </Field>
      </div>

      <div className="flex justify-end gap-2 rounded-b-xl border-t border-gray-200 bg-gray-50 px-5 py-3">
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" variant="primary" disabled={!title.trim() || create.isPending}>
          {create.isPending ? 'Creating…' : 'Create task'}
        </Button>
      </div>
    </form>
  )
}
