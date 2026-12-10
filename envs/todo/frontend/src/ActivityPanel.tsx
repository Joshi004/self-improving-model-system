import type { Activity } from './api/client'
import { useActivity } from './api/queries'

const FIELDS = ['title', 'list', 'due_date', 'priority', 'notes', 'tags', 'remind_at'] as const

const shown = (value: unknown): string =>
  Array.isArray(value) ? value.join(', ') || 'none' : String(value ?? 'none')

function describeSubtask(entry: Activity): string {
  const row = entry.after ?? entry.before ?? {}
  const title = `“${String(row.title)}”`
  const where = `on task ${entry.task_id}`
  switch (entry.action) {
    case 'create':
      return `added subtask ${title} ${where}`
    case 'complete':
      return `ticked subtask ${title} ${where}`
    case 'reopen':
      return `unticked subtask ${title} ${where}`
    case 'delete':
      return `deleted subtask ${title} ${where}`
    case 'update':
      return `renamed subtask “${String(entry.before?.title)}” → ${title} ${where}`
    default:
      return `${entry.action} subtask ${title} ${where}`
  }
}

function describe(entry: Activity): string {
  if (entry.row_table === 'subtasks') return describeSubtask(entry)
  const task = entry.after ?? entry.before ?? {}
  const title = `“${String(task.title ?? `task ${entry.task_id}`)}”`
  switch (entry.action) {
    case 'create':
      return `created ${title}`
    case 'complete':
      return `completed ${title}`
    case 'reopen':
      return `reopened ${title}`
    case 'delete':
      return `deleted ${title}`
    case 'update': {
      const changed = FIELDS.filter((f) => shown(entry.before?.[f]) !== shown(entry.after?.[f])).map(
        (f) => `${f.replace('_', ' ')} → ${shown(entry.after?.[f])}`
      )
      return `edited ${title}: ${changed.join(', ') || 'no change'}`
    }
    default:
      return `${entry.action} ${title}`
  }
}

const ACTOR_STYLE: Record<Activity['actor'], string> = {
  agent: 'bg-violet-50 text-violet-700 ring-violet-600/20',
  ui: 'bg-sky-50 text-sky-700 ring-sky-600/20',
  api: 'bg-gray-100 text-gray-600 ring-gray-500/20'
}

// Every change to the world, newest first, refreshed every second: the agent's (violet), the page's
// (blue) and direct API calls (grey). Times are the real time of the change, not the world's clock.
export function ActivityPanel() {
  const { data: entries = [] } = useActivity()
  return (
    <aside aria-labelledby="activity-heading" className="flex w-80 shrink-0 flex-col border-l border-gray-200 bg-white">
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-gray-200 px-4">
        <h2 id="activity-heading" className="text-xs font-semibold uppercase tracking-wide text-gray-500">
          Activity
        </h2>
        <span className="flex items-center gap-1.5 text-xs text-gray-500">
          <span className="h-2 w-2 animate-pulse rounded-full bg-green-500" aria-hidden="true" /> Live
        </span>
      </div>
      {entries.length === 0 ? (
        <p className="px-4 py-6 text-center text-sm text-gray-500">No changes yet.</p>
      ) : (
        <ol className="grow divide-y divide-gray-100 overflow-y-auto" aria-live="polite">
          {entries.map((entry) => (
            <li key={entry.id} className="flex gap-2 px-4 py-2.5 text-sm leading-snug">
              <span
                className={`h-fit shrink-0 rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset ${ACTOR_STYLE[entry.actor]}`}
              >
                {entry.actor}
              </span>
              <span className="min-w-0 grow text-gray-700">{describe(entry)}</span>
              <time dateTime={entry.at} className="shrink-0 text-xs tabular-nums text-gray-400">
                {new Date(entry.at).toLocaleTimeString([], { hour12: false })}
              </time>
            </li>
          ))}
        </ol>
      )}
    </aside>
  )
}
