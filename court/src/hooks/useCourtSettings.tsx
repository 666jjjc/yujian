import { useMemo, useState, type ReactNode } from 'react'
import { DEFAULT_SETTINGS } from '../lib/hearingApi'
import { SettingsContext } from './courtSettingsContext'

export function CourtSettingsProvider({ children }: { children: ReactNode }) {
  // Credentials stay in memory and are never written to browser storage.
  const [settings, setSettings] = useState(DEFAULT_SETTINGS)
  const value = useMemo(() => ({ settings, setSettings }), [settings])
  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>
}
