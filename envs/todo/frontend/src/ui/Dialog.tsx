// The native <dialog>, opened with showModal(): the browser keeps focus inside, closes it on Escape
// and draws the backdrop. "center" is a form in the middle; "panel" slides in at the right edge.
import { useEffect, useRef, type ReactNode } from 'react'

interface Props {
  open: boolean
  onClose: () => void
  label: string // what a screen reader announces
  variant?: 'center' | 'panel'
  children: ReactNode
}

export function Dialog({ open, onClose, label, variant = 'center', children }: Props) {
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])

  const shape =
    variant === 'panel'
      ? 'my-0 ml-auto mr-0 h-dvh max-h-dvh w-[30rem] max-w-full border-l border-gray-200'
      : 'm-auto w-[34rem] max-w-[calc(100%-2rem)] rounded-xl'

  return (
    <dialog
      ref={ref}
      aria-label={label}
      onClose={onClose}
      // a click on the backdrop lands on the dialog element itself
      onClick={(e) => e.target === e.currentTarget && onClose()}
      className={`bg-white p-0 text-gray-900 shadow-2xl backdrop:bg-gray-900/30 ${shape}`}
    >
      {open && children}
    </dialog>
  )
}
