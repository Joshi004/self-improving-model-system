import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type TaskCreate, type TaskUpdate } from './client'

// The live view: poll every second so changes made by the agent appear on their own.
const LIVE = { refetchInterval: 1000 }

export const useToday = () =>
  useQuery({
    queryKey: ['today'],
    queryFn: () => unwrap(api.GET('/meta/today')),
    staleTime: Infinity
  })

export const useLists = () =>
  useQuery({ queryKey: ['lists'], queryFn: () => unwrap(api.GET('/lists')), staleTime: Infinity })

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
