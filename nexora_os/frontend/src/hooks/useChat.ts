import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef } from 'react'
import { api } from '../lib/api'
import { ChatMessage } from '../types'

export function useChat() {
  const queryClient = useQueryClient()
  const abortRef = useRef<AbortController | null>(null)

  const sendMessage = useMutation({
    mutationFn: async ({ text, sessionId, goalId, newGoal, executionMode, referenceImagePath }: { text: string; sessionId?: string; goalId?: string; newGoal?: boolean; executionMode?: 'auto' | 'answer' | 'desktop'; referenceImagePath?: string }) => {
      abortRef.current?.abort()
      const controller = new AbortController()
      abortRef.current = controller
      try {
        return await api.chat(text, sessionId || 'aeris-main', { goal_id: goalId, new_goal: newGoal, execution_mode: executionMode, reference_image_path: referenceImagePath }, controller.signal)
      } finally {
        if (abortRef.current === controller) abortRef.current = null
      }
    },
    onSuccess: (data) => {
      // Invalidate conversation queries
      queryClient.invalidateQueries({ queryKey: ['conversations'] })
      // If it created an agent or workflow, invalidate those too
      if (data.execution_result?.agent_created) {
        queryClient.invalidateQueries({ queryKey: ['agents'] })
      }
      if (data.execution_result?.workflow_id) {
        queryClient.invalidateQueries({ queryKey: ['workflows'] })
      }
    },
  })

  return {
    sendMessage,
    isLoading: sendMessage.isPending,
    error: sendMessage.error,
    cancelPending: () => abortRef.current?.abort(),
  }
}
