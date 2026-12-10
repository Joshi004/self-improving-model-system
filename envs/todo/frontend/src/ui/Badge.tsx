import type { ReactNode } from 'react'

type Tone = 'gray' | 'red' | 'amber' | 'indigo' | 'violet' | 'sky' | 'green'

const TONE: Record<Tone, string> = {
  gray: 'bg-gray-100 text-gray-700',
  red: 'bg-red-50 text-red-700 ring-red-600/20',
  amber: 'bg-amber-50 text-amber-800 ring-amber-600/20',
  indigo: 'bg-indigo-50 text-indigo-700 ring-indigo-600/20',
  violet: 'bg-violet-50 text-violet-700 ring-violet-600/20',
  sky: 'bg-sky-50 text-sky-700 ring-sky-600/20',
  green: 'bg-green-50 text-green-700 ring-green-600/20'
}

export function Badge({ tone = 'gray', children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset ring-transparent ${TONE[tone]}`}>
      {children}
    </span>
  )
}

// A task's tag; with onRemove it gets a × button.
export function TagChip({ tag, onRemove }: { tag: string; onRemove?: () => void }) {
  return (
    <span className="inline-flex items-center rounded-full bg-indigo-50 py-0.5 pl-2 text-xs font-medium text-indigo-700 ring-1 ring-inset ring-indigo-600/15">
      #{tag}
      {onRemove ? (
        <button
          type="button"
          aria-label={`Remove tag ${tag}`}
          onClick={onRemove}
          className="ml-0.5 mr-0.5 rounded-full px-1 text-indigo-400 hover:bg-indigo-100 hover:text-indigo-900"
        >
          ×
        </button>
      ) : (
        <span className="pr-2" />
      )}
    </span>
  )
}

export const PRIORITY_DOT: Record<'low' | 'medium' | 'high', string> = {
  high: 'bg-red-500',
  medium: 'bg-amber-500',
  low: 'bg-gray-400'
}
