import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'motion/react'
import { SiteHeader } from '../components/SiteHeader'
import { UrlInput } from '../components/UrlInput'
import { CharacterMascot } from '../components/CharacterMascot'
import { CourtSettings } from '../components/CourtSettings'
import { useCourtSettings } from '../hooks/courtSettingsContext'

export function HomePage() {
  const navigate = useNavigate()
  const { settings } = useCourtSettings()
  const [url, setUrl] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [phase, setPhase] = useState<'idle' | 'noticing' | 'leaving'>('idle')

  async function handleSubmit(normalized: string) {
    if (phase !== 'idle') return
    if (settings.agent_enabled && (!settings.api_key.trim() || !settings.api_base_url.trim() || !settings.model.trim())) {
      setError('请补全模型服务地址、模型名称和 API Key，或关闭模型分析。')
      return
    }
    setError(null)
    setPhase('noticing')
    // Short decorative beat — characters notice the URL (not a real scan)
    await new Promise((r) => setTimeout(r, 900))
    setPhase('leaving')
    await new Promise((r) => setTimeout(r, 350))
    navigate(`/court?url=${encodeURIComponent(normalized)}`, { state: { url: normalized } })
  }

  const noticing = phase === 'noticing' || phase === 'leaving'

  return (
    <motion.div
      className="page home-page"
      initial={{ opacity: 0 }}
      animate={{ opacity: phase === 'leaving' ? 0 : 1, y: phase === 'leaving' ? -12 : 0 }}
      exit={{ opacity: 0, y: -20 }}
      transition={{ duration: 0.35 }}
    >
      <SiteHeader />

      <main className="home-main">
        <div className="home-copy">
          <h1>让可疑网址接受 AI 审判</h1>
          <p className="subtitle">四方调查、交叉会审、证据裁决</p>
        </div>

        <div className="stage" aria-label="六位 AI 调查员环绕网址输入框">
          {/* Desktop / tablet surround layout */}
          <div className="stage-desktop">
            <CharacterMascot
              id="url"
              className="pos-url"
              noticing={noticing}
            />
            <CharacterMascot
              id="html"
              className="pos-html"
              noticing={noticing}
            />
            <CharacterMascot
              id="brand"
              className="pos-brand"
              noticing={noticing}
            />
            <CharacterMascot
              id="semantic"
              className="pos-semantic"
              noticing={noticing}
            />
            <CharacterMascot
              id="moderator"
              className="pos-moderator"
              noticing={noticing}
            />
            <CharacterMascot
              id="judge"
              className="pos-judge"
              noticing={noticing}
            />

            <div className="stage-core">
              <UrlInput
                value={url}
                onChange={setUrl}
                onSubmit={handleSubmit}
                disabled={phase !== 'idle'}
                error={error}
              />
            </div>
          </div>

          {/* Mobile staged layout */}
          <div className="stage-mobile">
            <div className="mobile-top-pair">
              <CharacterMascot id="url" noticing={noticing} size={92} />
              <CharacterMascot id="html" noticing={noticing} size={100} />
            </div>
            <UrlInput
              value={url}
              onChange={setUrl}
              onSubmit={handleSubmit}
              disabled={phase !== 'idle'}
              error={error}
            />
            <div className="mobile-side-pair">
              <CharacterMascot id="brand" noticing={noticing} size={88} />
              <CharacterMascot id="semantic" noticing={noticing} size={88} />
            </div>
            <div className="mobile-bottom-pair">
              <CharacterMascot id="moderator" noticing={noticing} size={96} />
              <CharacterMascot id="judge" noticing={noticing} size={100} />
            </div>
          </div>

          <AnimatePresence>
            {noticing ? (
              <motion.p
                className="notice-chip"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
              >
                调查员们注意到了这个网址…
              </motion.p>
            ) : null}
          </AnimatePresence>
        </div>
        <div className="home-controls">
          <button type="button" className="sample-link" disabled={phase !== 'idle'}
            onClick={() => navigate('/court?url=https%3A%2F%2Fcourt-demo.test%2F', { state: { url: 'https://court-demo.test/',
              settings: { ...settings, run_mode: 'offline_fixture', official_domain: 'example.com' } } })}>
            试审模拟样本
          </button>
          <CourtSettings />
        </div>
      </main>

      <footer className="site-footer" id="about">
        <span className="footer-rule" />
        <p>本报告为技术风险提示，不构成法律定性</p>
        <span className="footer-rule" />
      </footer>
    </motion.div>
  )
}
