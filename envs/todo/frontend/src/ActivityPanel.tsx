import type { Activity } from './api/client'
import { useActivity } from './api/queries'

const FIELDS = ['title', 'list', 'due_date', 'priority', 'notes'] as const

function describe(entry: Activity): string {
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
      const changed = FIELDS.filter((f) => entry.before?.[f] !== entry.after?.[f]).map(
        (f) => `${f.replace('_', ' ')} → ${String(entry.after?.[f] ?? 'none')}`
      )
      return `edited ${title}: ${changed.join(', ') || 'no change'}`
    }
    default:
      return `${entry.action} ${title}`
  }
}

const ACTOR_STYLE: Record<Activity['actor'], string> = {
  agent: 'bg-violet-100 text-violet-800',
  ui: 'bg-sky-100 text-sky-800',
  api: 'bg-gray-100 text-gray-700'
}

export function ActivityPanel() {
  const { data: entries = [] } = useActivity()
  return (
    <aside aria-labelledby="activity-heading" className="w-80 shrink-0 border-l border-gray-200 bg-white p-4">
      <h2 id="activity-heading" className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">
        Activity
      </h2>
      {entries.length === 0 ? (
        <p className="text-sm text-gray-500">No changes yet.</p>
      ) : (
        <ol className="space-y-2" aria-live="polite">
          {entries.map((entry) => (
            <li key={entry.id} className="text-sm leading-snug">
              <span className={`mr-1.5 rounded px-1.5 py-0.5 text-xs font-medium ${ACTOR_STYLE[entry.actor]}`}>
                {entry.actor}
              </span>
              {describe(entry)}
              <time dateTime={entry.at} className="ml-1 block text-xs text-gray-400">
                {new Date(entry.at).toLocaleTimeString([], { hour12: false })}
              </time>
            </li>
          ))}
        </ol>
      )}
    </aside>
  )
}
