import { createContext, useContext } from 'react'
import type { HearingSettings } from '../lib/hearingApi'

export const SettingsContext = createContext<{
  settings: HearingSettings
  setSettings: (settings: HearingSettings) => void
} | null>(null)

export function useCourtSettings() {
  const context = useContext(SettingsContext)
  if (!context) throw new Error('CourtSettingsProvider is required')
  return context
}
