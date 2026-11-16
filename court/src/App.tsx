import { BrowserRouter, Routes, Route, useLocation } from 'react-router-dom'
import { AnimatePresence } from 'motion/react'
import { HomePage } from './pages/HomePage'
import { CourtPage } from './pages/CourtPage'
import { CourtSettingsProvider } from './hooks/useCourtSettings'

function AnimatedRoutes() {
  const location = useLocation()
  return (
    <AnimatePresence mode="wait">
      <Routes location={location} key={location.pathname}>
        <Route path="/" element={<HomePage />} />
        <Route path="/court" element={<CourtPage />} />
      </Routes>
    </AnimatePresence>
  )
}

export default function App() {
  return (
    <CourtSettingsProvider>
      <BrowserRouter>
        <AnimatedRoutes />
      </BrowserRouter>
    </CourtSettingsProvider>
  )
}
