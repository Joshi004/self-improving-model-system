import type { ReactNode } from 'react'

// The look of every text input, select and textarea on the page.
export const INPUT =
  'block w-full rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-sm text-gray-900 shadow-sm ' +
  'placeholder:text-gray-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20'

// A labelled control, with an optional hint under it.
export function Field({ label, hint, children, className = '' }: {
  label: string
  hint?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1 block text-xs font-medium text-gray-600">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-gray-500">{hint}</span>}
    </label>
  )
}

// The backend's message for a change it refused.
export function ErrorText({ error }: { error: Error | null | undefined }) {
  return error ? (
    <p role="alert" className="rounded-md bg-red-50 px-2.5 py-1.5 text-xs text-red-700">
      {error.message}
    </p>
  ) : null
}
