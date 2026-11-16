import { useState } from 'react'
import type { FormEvent } from 'react'
import { normalizeUrl } from '../data/hearing'

interface UrlInputProps {
  value: string
  onChange: (value: string) => void
  onSubmit: (url: string) => void
  disabled?: boolean
  error?: string | null
}

export function UrlInput({
  value,
  onChange,
  onSubmit,
  disabled,
  error,
}: UrlInputProps) {
  const [localError, setLocalError] = useState<string | null>(null)

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const normalized = normalizeUrl(value)
    if (!normalized) {
      setLocalError('请输入有效的网址，例如 example.com')
      return
    }
    setLocalError(null)
    onSubmit(normalized)
  }

  const shownError = error ?? localError

  return (
    <form className="url-form" onSubmit={handleSubmit}>
      <label className="url-field" htmlFor="detect-url">
        <span className="link-icon" aria-hidden>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
            <path
              d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"
              stroke="#9CA3AF"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <path
              d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"
              stroke="#9CA3AF"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </span>
        <input
          id="detect-url"
          type="text"
          inputMode="url"
          autoComplete="url"
          spellCheck={false}
          placeholder="请输入需要检测的网址..."
          value={value}
          disabled={disabled}
          onChange={(e) => {
            onChange(e.target.value)
            if (localError) setLocalError(null)
          }}
        />
      </label>
      <button type="submit" className="detect-btn" disabled={disabled}>
        开始检测 →
      </button>
      {shownError ? <p className="url-error">{shownError}</p> : null}
    </form>
  )
}
