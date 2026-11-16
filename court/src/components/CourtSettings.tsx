import { useState } from 'react'
import { useCourtSettings } from '../hooks/courtSettingsContext'

export function CourtSettings() {
  const { settings, setSettings } = useCourtSettings()
  const [testing, setTesting] = useState(false)
  const [message, setMessage] = useState('')
  function update(values: Partial<typeof settings>) {
    setSettings({ ...settings, ...values })
    setMessage('')
  }
  async function testConnection() {
    setTesting(true)
    setMessage('正在连接模型服务…')
    try {
      const response = await fetch('/api/agent/test', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: settings.api_key, api_base_url: settings.api_base_url, model: settings.model }),
        signal: AbortSignal.timeout(35000),
      })
      const body = await response.json()
      if (!response.ok) throw new Error(body.error || '连接失败')
      setMessage(`连接成功 · ${body.model}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : '连接失败')
    } finally { setTesting(false) }
  }
  return (
    <details className="court-settings">
      <summary>核验设置 · {settings.run_mode === 'live' ? '在线取证' : '离线样本'} · {settings.agent_enabled ? '模型已启用' : '规则模式'}</summary>
      <div className="settings-fields">
        <label>取证来源
          <select name="run_mode" value={settings.run_mode} onChange={(e) => update({ run_mode: e.target.value as typeof settings.run_mode })}>
            <option value="offline_fixture">离线样本</option>
            <option value="live">在线页面</option>
          </select>
        </label>
        <label>官方参考域名（选填）
          <input name="official_domain" value={settings.official_domain} placeholder="example.com" onChange={(e) => update({ official_domain: e.target.value })} />
        </label>
        <label className="settings-toggle">
          <input name="agent_enabled" type="checkbox" checked={settings.agent_enabled} onChange={(e) => update({ agent_enabled: e.target.checked })} />
          启用模型分析
        </label>
        {settings.agent_enabled && <>
          <label>模型服务地址
            <input name="api_base_url" type="url" value={settings.api_base_url} placeholder="https://服务商地址/v1" onChange={(e) => update({ api_base_url: e.target.value })} />
          </label>
          <label>模型名称
            <input name="model" value={settings.model} onChange={(e) => update({ model: e.target.value })} />
          </label>
          <label>API Key
            <input name="api_key" type="password" autoComplete="off" value={settings.api_key} onChange={(e) => update({ api_key: e.target.value })} />
          </label>
          <button type="button" className="report-close" disabled={testing} onClick={testConnection}>测试连接</button>
          <p className="settings-note">密钥仅在当前页面会话中使用，发送至所填服务；刷新后清除。</p>
        </>}
        <p role="status" className="settings-note">{message}</p>
      </div>
    </details>
  )
}
