import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'
import { AgentSpec } from '../types'

export function useAgents() {
  const queryClient = useQueryClient()

  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ['agents'],
    queryFn: api.getAgents,
    refetchInterval: 15000,
    refetchOnWindowFocus: true,
    retry: 1,
  })

  const createAgent = useMutation({
    mutationFn: (spec: AgentSpec) => api.createAgent(spec),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['agents'] })
    },
  })

  return {
    agents: data?.agents || [],
    total: data?.total || 0,
    isLoading,
    isFetching,
    error,
    refetch,
    createAgent,
  }
}
