import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'
import { AgentSpec } from '../types'

export function useAgents() {
  const queryClient = useQueryClient()

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['agents'],
    queryFn: api.getAgents,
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
    error,
    refetch,
    createAgent,
  }
}
