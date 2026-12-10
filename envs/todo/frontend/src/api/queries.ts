import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type TaskCreate, type TaskUpdate } from './client'

// The live view: poll every second so changes made by the agent appear on their own. The world's
// clock and the lists are polled too: a reset can load another world.
const LIVE = { refetchInterval: 1000 }

export const useWorldClock = () =>
  useQuery({ queryKey: ['today'], queryFn: () => unwrap(api.GET('/meta/today')), ...LIVE })

export const useLists = () =>
  useQuery({ queryKey: ['lists'], queryFn: () => unwrap(api.GET('/lists')), ...LIVE })

export const useTasks = () =>
  useQuery({ queryKey: ['tasks'], queryFn: () => unwrap(api.GET('/tasks')), ...LIVE })

export const useActivity = () =>
  useQuery({
    queryKey: ['activity'],
    queryFn: () => unwrap(api.GET('/activity', { params: { query: { limit: 40 } } })),
    ...LIVE
  })

function useChange<A>(fn: (args: A) => Promise<unknown>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ['tasks'] })
      void client.invalidateQueries({ queryKey: ['activity'] })
    }
  })
}

export const useCreateTask = () =>
  useChange((body: TaskCreate) => unwrap(api.POST('/tasks', { body })))

export const useUpdateTask = () =>
  useChange(({ id, body }: { id: number; body: TaskUpdate }) =>
    unwrap(api.PATCH('/tasks/{task_id}', { params: { path: { task_id: id } }, body }))
  )

export const useSetDone = () =>
  useChange(({ id, done }: { id: number; done: boolean }) =>
    done
      ? unwrap(api.POST('/tasks/{task_id}/complete', { params: { path: { task_id: id } } }))
      : unwrap(api.POST('/tasks/{task_id}/reopen', { params: { path: { task_id: id } } }))
  )

export const useDeleteTask = () =>
  useChange((id: number) => unwrap(api.DELETE('/tasks/{task_id}', { params: { path: { task_id: id } } })))

// Tags: the backend trims, lowercases and sorts them, and refuses a bad one with a readable message.
export const useAddTags = () =>
  useChange(({ id, tags }: { id: number; tags: string[] }) =>
    unwrap(api.POST('/tasks/{task_id}/tags/add', { params: { path: { task_id: id } }, body: { tags } }))
  )

export const useRemoveTags = () =>
  useChange(({ id, tags }: { id: number; tags: string[] }) =>
    unwrap(api.POST('/tasks/{task_id}/tags/remove', { params: { path: { task_id: id } }, body: { tags } }))
  )

// Subtasks: a task's checklist. Ticking one leaves its task as it is.
export const useAddSubtask = () =>
  useChange(({ taskId, title }: { taskId: number; title: string }) =>
    unwrap(api.POST('/tasks/{task_id}/subtasks', { params: { path: { task_id: taskId } }, body: { title } }))
  )

export const useSetSubtaskDone = () =>
  useChange(({ id, done }: { id: number; done: boolean }) =>
    done
      ? unwrap(api.POST('/subtasks/{subtask_id}/complete', { params: { path: { subtask_id: id } } }))
      : unwrap(api.POST('/subtasks/{subtask_id}/reopen', { params: { path: { subtask_id: id } } }))
  )

export const useRenameSubtask = () =>
  useChange(({ id, title }: { id: number; title: string }) =>
    unwrap(api.PATCH('/subtasks/{subtask_id}', { params: { path: { subtask_id: id } }, body: { title } }))
  )

export const useDeleteSubtask = () =>
  useChange((id: number) =>
    unwrap(api.DELETE('/subtasks/{subtask_id}', { params: { path: { subtask_id: id } } }))
  )

// "Phone, urgent" -> ["Phone", "urgent"]: commas separate tags; the backend checks each one.
export const splitTags = (text: string): string[] =>
  text
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)
