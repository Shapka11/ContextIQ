import { useEffect, useRef } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { moodApi } from '../api'
import type { CheckInRequest } from '../types/api'

export function useCheckIn() {
  const controller = useRef<AbortController | null>(null)
  const client = useQueryClient()
  const navigate = useNavigate()
  useEffect(() => () => controller.current?.abort(), [])
  const mutation = useMutation({
    mutationFn: (input: CheckInRequest) => {
      controller.current?.abort()
      controller.current = new AbortController()
      return moodApi.checkin(input, controller.current.signal)
    },
    onSuccess: (response) => {
      client.setQueryData(['result'], response)
      client.setQueryData(['goal'], response.moodEntry.goal)
      void client.invalidateQueries({ queryKey: ['history'] })
      navigate('/results')
    },
  })
  return { ...mutation, cancel: () => controller.current?.abort() }
}
