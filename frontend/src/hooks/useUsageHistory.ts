import { $api } from '@/api/client'

// History changes slowly, so a refetch every 5 minutes is enough.
export function useUsageHistory(days: number) {
  return $api.useQuery(
    'get',
    '/api/usage/history',
    { params: { query: { days } } },
    { refetchInterval: 5 * 60_000 },
  )
}
