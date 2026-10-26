
import { useEffect, useMemo, useState } from 'react'
import {
  getDraft,
  saveDraft,
  publishDraft,
  uploadKnowledgeFile,
  getFrontendSettings,
  applyFrontendSettings,
  uploadFrontendLogo,
  generateSystemInstructionSuggestion,
} from './adminApi.js'
import './App.css'

const initialConfig = {
  applicationName: 'My application',
  description: '',
  purpose: '',
  domains: '',
  systemInstructions: 'You are the assistant for this application.\n\nAnswer using only information from approved knowledge sources and authorized read-only integrations. Do not invent application facts. If information is unavailable, say so clearly. Never perform business-changing actions such as creating, modifying, deleting, cancelling, or refunding records.',
  allowKnowledge: true,
  allowReadOnlyApis: true,
}

const DEFAULT_FRONTEND_SETTINGS = {
  enabled: false,
  label: 'Ask AI',
  size: 58,
  backgroundMode: 'gradient',
  backgroundColor: '#215cff',
  gradientEndColor: '#6e8dff',
  textColor: '#ffffff',
  fontSize: 13,
  icon: 'sparkles',
  logoUrl: '',
  shape: 'oval',
  displayMode: 'logo-text',
  entranceAnimation: 'none',
  attentionEffect: 'none',
  hoverEffect: 'none',
  clickEffect: 'none',
  chatWindowAnimation: 'none',
  welcomeBubbleEnabled: false,
  welcomeMessage: 'Hi! How can I help?',
  welcomeDelaySeconds: 0,
  notificationDotEnabled: false,
  position: 'bottom-right',
  horizontalOffset: 24,
  verticalOffset: 24,
  mobileSize: 54,
}

const FRONTEND_COLOR_PALETTE = [
  { label: 'Indigo', value: '#4f46e5' },
  { label: 'Navy', value: '#1e3a8a' },
  { label: 'Royal blue', value: '#1d4ed8' },
  { label: 'Teal', value: '#0f766e' },
  { label: 'Emerald', value: '#047857' },
  { label: 'Charcoal', value: '#334155' },
  { label: 'Slate', value: '#475569' },
  { label: 'Plum', value: '#6b21a8' },
  { label: 'Burgundy', value: '#881337' },
  { label: 'Deep teal', value: '#115e59' },
]

const FRONTEND_BUTTON_SHAPES = [
  { value: 'circle', label: 'Circle' },
  { value: 'oval', label: 'Oval' },
  { value: 'pill', label: 'Pill' },
  { value: 'rounded-square', label: 'Rounded square' },
  { value: 'soft-square', label: 'Soft-corner square' },
  { value: 'rounded-rectangle', label: 'Rounded rectangle' },
  { value: 'rounded-triangle', label: 'Rounded triangle' },
  { value: 'soft-triangle', label: 'Soft-edge triangle' },
  { value: 'rounded-diamond', label: 'Rounded diamond' },
  { value: 'rounded-hexagon', label: 'Rounded hexagon' },
]

const navigation = [
  { id: 'overview', label: 'Overview', icon: '⌂', group: 'Workspace' },
  { id: 'instructions', label: 'System instructions', icon: '▤', group: 'Configure' },
  { id: 'application', label: 'Application profile', icon: '▦', group: 'Configure' },
  { id: 'knowledge', label: 'Knowledge sources', icon: '▧', group: 'Configure' },
  { id: 'integrations', label: 'API integrations', icon: '⌘', group: 'Configure' },
  { id: 'permissions', label: 'Permissions & safety', icon: '◇', group: 'Security' },
  { id: 'frontend', label: 'Frontend', icon: '✦', group: 'Security' },
]

function Icon({ children }) {
  return <span className="nav-icon" aria-hidden="true">{children}</span>
}

function SectionHeader({ eyebrow, title, description, children }) {
  return (
    <div className="section-header">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {children && <div className="section-actions">{children}</div>}
    </div>
  )
}

function Field({ label, hint, children }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  )
}

function Toggle({ checked, onChange, title, description, disabled = false }) {
  return (
    <div className="toggle-row">
      <div className="toggle-copy">
        <strong>{title}</strong>
        <span>{description}</span>
      </div>
      <button
        type="button"
        className={`toggle ${checked ? 'is-on' : ''}`}
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
      >
        <span />
      </button>
    </div>
  )
}

export default function App() {
  const [activePage, setActivePage] = useState('overview')
  const [config, setConfig] = useState(initialConfig)
  const [sources, setSources] = useState([])
  const [apiDraft, setApiDraft] = useState({
    capability: '',
    url: '',
    accessType: 'public',
  })
  const [integrations, setIntegrations] = useState([])
  const [newUrl, setNewUrl] = useState('')
  const [toast, setToast] = useState('')

  const [configLoadStatus, setConfigLoadStatus] = useState('loading')
  const [isPublishing, setIsPublishing] = useState(false)
  const [isUploadingFiles, setIsUploadingFiles] = useState(false)
  const [activeVersion, setActiveVersion] = useState(0)

  // System instructions AI mode v1
  const [instructionPrompt, setInstructionPrompt] = useState('')
  const [instructionSuggestion, setInstructionSuggestion] = useState('')
  const [instructionSuggestionError, setInstructionSuggestionError] = useState('')
  const [isGeneratingInstructionSuggestion, setIsGeneratingInstructionSuggestion] = useState(false)
  const [frontendSettings, setFrontendSettings] = useState({ ...DEFAULT_FRONTEND_SETTINGS })
  const [frontendSettingsLoading, setFrontendSettingsLoading] = useState(true)
  const [isApplyingFrontend, setIsApplyingFrontend] = useState(false)
  const [isUploadingFrontendLogo, setIsUploadingFrontendLogo] = useState(false)
  const [frontendSettingsError, setFrontendSettingsError] = useState('')

  // Load the saved draft when the Admin page opens.
  useEffect(() => {
    let cancelled = false

    async function loadSavedConfiguration() {
      try {
        const result = await getDraft()

        if (cancelled) return

        if (result?.draft && typeof result.draft === 'object') {
          setConfig((current) => ({
            ...current,
            ...result.draft,
          }))

          const savedSources = result.draft.knowledge?.sources

          setSources(
            Array.isArray(savedSources) ? savedSources : [],
          )
        }

        const savedIntegrations = result?.draft?.integrations

        setIntegrations(
          Array.isArray(savedIntegrations)
            ? savedIntegrations
              .filter(
                (item) =>
                  item &&
                  typeof item.id === 'string' &&
                  typeof item.capability === 'string' &&
                  typeof item.url === 'string' &&
                  item.method === 'GET' &&
                  ['public', 'authenticated'].includes(item.accessType),
              )
              .map((item) => ({
                ...item,
                authLabel:
                  item.accessType === 'public'
                    ? 'Public API · no customer login required'
                    : 'Authenticated API · customer login context required',
              }))
            : [],
        )

        setActiveVersion(Number(result?.activeVersion) || 0)
        setConfigLoadStatus('ready')
      } catch (error) {
        if (cancelled) return

        setConfigLoadStatus('error')
        setToast(
          error.message || 'Could not load saved configuration.',
        )
      }
    }

    loadSavedConfiguration()

    return () => {
      cancelled = true
    }
  }, [])

  // Frontend appearance has its own endpoint and lifecycle; it never calls publishDraft().
  useEffect(() => {
    let cancelled = false
    getFrontendSettings()
      .then((result) => {
        if (cancelled) return
        const savedFrontendDraft =
          result?.draft && typeof result.draft === 'object'
            ? result.draft
            : {}
        setFrontendSettings({
          ...DEFAULT_FRONTEND_SETTINGS,
          ...savedFrontendDraft,
          // These controls were removed; keep their defaults fixed.
          position: DEFAULT_FRONTEND_SETTINGS.position,
          chatWindowAnimation: DEFAULT_FRONTEND_SETTINGS.chatWindowAnimation,
        })
        setFrontendSettingsLoading(false)
      })
      .catch((error) => {
        if (cancelled) return
        setFrontendSettingsError(error.message || 'Could not load frontend settings.')
        setFrontendSettingsLoading(false)
      })
    return () => { cancelled = true }
  }, [])

  const page =
    navigation.find((item) => item.id === activePage) || navigation[0]

  const linkCount = sources.filter(
    (item) => item.type === 'url',
  ).length

  const documentCount = sources.filter(
    (item) => item.type === 'file',
  ).length

  const applyButtonDisabled =
    configLoadStatus !== 'ready' || isPublishing

  const applyButtonLabel = isPublishing
    ? 'Publishing…'
    : 'Validate & apply'

  const sourceSummary = useMemo(() => {
    if (sources.length === 0) {
      return 'No knowledge sources configured'
    }

    return `${sources.length} source${sources.length === 1 ? '' : 's'} configured`
  }, [sources])

  function updateConfig(key, value) {
    setConfig((current) => ({
      ...current,
      [key]: value,
    }))
  }

  function notify(message) {
    setToast(message)
    window.setTimeout(() => setToast(''), 4200)
  }

  // Save the draft first, then ask the backend to validate and publish it.
  async function applyConfiguration() {
    if (configLoadStatus !== 'ready') {
      notify(
        'The saved configuration has not loaded. Check the Admin backend and reload this page.',
      )
      return
    }

    if (!config.applicationName.trim()) {
      setActivePage('application')
      notify('Add an application name before publishing.')
      return
    }

    if (!config.systemInstructions.trim()) {
      setActivePage('instructions')
      notify('Add system instructions before publishing.')
      return
    }

    // Publish the application profile, instructions, permissions,
    // knowledge configuration, and API integrations together.
    const draftToSave = {
      applicationName: config.applicationName.trim(),
      description: config.description,
      purpose: config.purpose,
      domains: config.domains,
      systemInstructions: config.systemInstructions.trim(),
      allowKnowledge: config.allowKnowledge,
      allowReadOnlyApis: config.allowReadOnlyApis,
      knowledge: {
        sources: sources,
      },
      integrations: integrations.map(
        ({ id, capability, url, method, accessType }) => ({
          id,
          capability,
          url,
          method,
          accessType,
        }),
      ),
    }

    setIsPublishing(true)

    try {
      await saveDraft(draftToSave)
    } catch (error) {
      notify(`Could not save the draft: ${error.message}`)
      setIsPublishing(false)
      return
    }

    try {
      const result = await publishDraft()
      const version = Number(result?.activeVersion) || 0

      setActiveVersion(version)

      const knowledgeResult = result?.knowledge

      let message =
        `Configuration published successfully as version ${version}.`

      if (knowledgeResult?.status === 'staged') {
        if (knowledgeResult.empty) {
          message +=
            ' The published knowledge set is empty; no document content will be retrieved.'
        } else {
          message +=
            ` Knowledge indexed successfully: ${knowledgeResult.documentCount ?? 0} document(s) from ${knowledgeResult.sourceCount ?? 0} source(s).`
        }

        if (knowledgeResult.cleanupStatus === 'pending') {
          message +=
            ` Warning: ${knowledgeResult.cleanupWarning || 'Obsolete knowledge cleanup is pending.'}`
        } else if (knowledgeResult.cleanupStatus === 'completed') {
          message += ' Obsolete knowledge cleanup completed.'
        }
      } else {
        message +=
          ' Warning: the backend did not confirm knowledge indexing. Please check the backend logs.'
      }

      if (integrations.length > 0) {
        const publishedIntegrations =
          result?.activeConfiguration?.integrations

        const integrationsConfirmed =
          Array.isArray(publishedIntegrations) &&
          integrations.every((draftIntegration) =>
            publishedIntegrations.some((publishedIntegration) =>
              publishedIntegration?.id === draftIntegration.id &&
              publishedIntegration?.capability === draftIntegration.capability &&
              String(publishedIntegration?.url ?? '').trim() ===
              String(draftIntegration.url ?? '').trim() &&
              String(publishedIntegration?.method ?? '').toUpperCase() ===
              String(draftIntegration.method ?? '').toUpperCase() &&
              String(publishedIntegration?.accessType ?? '').toLowerCase() ===
              String(draftIntegration.accessType ?? '').toLowerCase()
            )
          )

        if (integrationsConfirmed) {
          message +=
            ` ${integrations.length} API integration(s) included in the published configuration.`
        } else {
          message +=
            ' Warning: API integrations could not be confirmed in the published configuration. Check the active configuration before relying on them.'
        }
      }

      notify(message)

    } catch (error) {
      notify(`Draft saved, but publishing failed: ${error.message}`)
    } finally {
      setIsPublishing(false)
    }
  }

  function addUrl(event) {
    event.preventDefault()

    const trimmed = newUrl.trim()
    let parsed

    try {
      parsed = new URL(trimmed)
    } catch {
      notify('Enter a valid website URL, including https://.')
      return
    }

    if (
      !['https:', 'http:'].includes(parsed.protocol) ||
      parsed.username ||
      parsed.password
    ) {
      notify('Use a valid HTTP(S) URL without embedded credentials.')
      return
    }

    if (
      sources.some(
        (item) => item.type === 'url' && item.location === trimmed,
      )
    ) {
      notify('That website URL is already in the list.')
      return
    }

    setSources((current) => [
      ...current,
      {
        id: crypto.randomUUID(),
        type: 'url',
        name: parsed.hostname,
        location: trimmed,
        status: 'Draft',
      },
    ])

    setNewUrl('')
  }

  async function addFiles(event) {
    const fileInput = event.target
    const selectedFiles = Array.from(fileInput.files || [])

    // The backend currently supports these four formats.
    const accepted = selectedFiles.filter((file) =>
      /\.(pdf|txt|md|docx)$/i.test(file.name),
    )

    const rejected = selectedFiles.filter(
      (file) => !/\.(pdf|txt|md|docx)$/i.test(file.name),
    )

    // Allow the same file to be selected again later.
    fileInput.value = ''

    if (selectedFiles.length === 0) {
      return
    }

    const messages = []
    const uploadedSources = []
    const failures = []

    if (rejected.length > 0) {
      messages.push(
        `Skipped unsupported file types: ${rejected
          .map((file) => file.name)
          .join(', ')}.`,
      )
    }

    if (accepted.length === 0) {
      notify(messages.join(' '))
      return
    }

    setIsUploadingFiles(true)

    try {
      // Upload one file at a time so each result can be handled safely.
      for (const file of accepted) {
        try {
          const result = await uploadKnowledgeFile(file)

          if (
            !result?.source ||
            typeof result.source.id !== 'string' ||
            typeof result.source.location !== 'string'
          ) {
            throw new Error(
              'The server returned invalid upload metadata.',
            )
          }

          uploadedSources.push(result.source)
        } catch (error) {
          failures.push(
            `${file.name}: ${error.message || 'Upload failed.'}`,
          )
        }
      }
    } finally {
      setIsUploadingFiles(false)
    }

    if (uploadedSources.length > 0) {
      setSources((current) => {
        const existingIds = new Set(
          current.map((source) => source.id),
        )

        return [
          ...current,
          ...uploadedSources.filter(
            (source) => !existingIds.has(source.id),
          ),
        ]
      })

      messages.push(
        `${uploadedSources.length} document(s) uploaded successfully.`,
      )
    }

    if (failures.length > 0) {
      messages.push(
        `Upload failures: ${failures.join('; ')}`,
      )
    }

    if (uploadedSources.length > 0) {
      messages.push(
        'Click Validate & apply to save the source metadata.',
      )
    }

    if (messages.length > 0) {
      notify(messages.join(' '))
    }
  }

  function addIntegration(event) {
    event.preventDefault()

    const capability = apiDraft.capability.trim()
    const url = apiDraft.url.trim()
    const accessType = apiDraft.accessType

    if (!capability || !url) {
      notify('Enter both a capability name and an API endpoint URL.')
      return
    }

    try {
      const parsed = new URL(url)

      if (
        parsed.protocol !== 'https:' &&
        parsed.hostname !== 'localhost' &&
        parsed.hostname !== '127.0.0.1'
      ) {
        notify(
          'API endpoints must use HTTPS, except local development endpoints.',
        )
        return
      }

      if (parsed.username || parsed.password || parsed.hash) {
        notify(
          'Do not put credentials or URL fragments in the API endpoint.',
        )
        return
      }
    } catch {
      notify('Enter a valid API endpoint URL.')
      return
    }

    if (!['public', 'authenticated'].includes(accessType)) {
      notify('Choose whether this is a public or authenticated API.')
      return
    }

    if (
      integrations.some(
        (item) =>
          item.capability.toLowerCase() === capability.toLowerCase(),
      )
    ) {
      notify('That capability key is already in the draft list.')
      return
    }

    setIntegrations((current) => [
      ...current,
      {
        id: crypto.randomUUID(),
        capability,
        url,
        method: 'GET',
        accessType,
        authLabel:
          accessType === 'public'
            ? 'Public API · no customer login required'
            : 'Authenticated API · customer login context required',
      },
    ])

    setApiDraft({
      capability: '',
      url: '',
      accessType: 'public',
    })

    notify(
      'Integration added to the local draft. It has not been saved or connected to the backend yet.',
    )
  }

  function removeSource(sourceId) {
    setSources((current) =>
      current.filter((source) => source.id !== sourceId),
    )
  }

  function renderOverview() {
    return (
      <>
        <SectionHeader
          eyebrow="WORKSPACE"
          title="Overview"
          description="Manage how your application's AI assistant behaves and what information it can use."
        >
          <button
            className="button button-primary"
            onClick={applyConfiguration}
            disabled={applyButtonDisabled}
          >
            {applyButtonLabel}
          </button>
        </SectionHeader>

        <div className="welcome-card">
          <div className="welcome-mark">✳</div>
          <div className="welcome-copy">
            <span className="welcome-kicker">YOUR AI WORKSPACE</span>
            <h2>Configure your assistant. Keep control.</h2>
            <p>
              Manage instructions, application context, knowledge sources and
              approved integrations from one place.
            </p>
          </div>
          <div className="welcome-orb orb-one" />
          <div className="welcome-orb orb-two" />
        </div>

        <div className="metric-grid">
          <div className="metric-card">
            <div className="metric-icon purple">▤</div>
            <div className="metric-label">Instructions</div>
            <div className="metric-value">
              {config.systemInstructions.trim() ? 'Configured' : 'Not set'}
            </div>
            <div className="metric-foot">Assistant behavior</div>
          </div>

          <div className="metric-card">
            <div className="metric-icon blue">▧</div>
            <div className="metric-label">Knowledge sources</div>
            <div className="metric-value">{sources.length}</div>
            <div className="metric-foot">
              {documentCount} documents · {linkCount} links
            </div>
          </div>

          <div className="metric-card">
            <div className="metric-icon green">⌘</div>
            <div className="metric-label">API integrations</div>
            <div className="metric-value">{integrations.length}</div>
            <div className="metric-foot">Read-only integrations in draft</div>
          </div>

          <div className="metric-card">
            <div className="metric-icon amber">◇</div>
            <div className="metric-label">Permissions</div>
            <div className="metric-value">Protected</div>
            <div className="metric-foot">
              Business-changing actions disabled
            </div>
          </div>
        </div>

        <div className="content-grid">
          <div className="panel">
            <div className="panel-heading">
              <div>
                <h3>Configuration checklist</h3>
                <p>Prepare the assistant before publishing.</p>
              </div>
              <span className="status-pill status-draft">Draft</span>
            </div>

            {[
              ['instructions', 'Review system instructions', 'Define how the assistant should respond.'],
              ['application', 'Complete application profile', 'Describe your app and its supported domains.'],
              ['knowledge', 'Add knowledge sources', 'Use documents, website links, or both.'],
              ['integrations', 'Configure API integrations', 'Expose only approved read-only capabilities.'],
            ].map(([id, title, description], index) => (
              <button
                className="checklist-item"
                key={id}
                onClick={() => setActivePage(id)}
              >
                <span
                  className={`check-index ${id === 'instructions' && config.systemInstructions.trim()
                    ? 'check-done'
                    : ''
                    }`}
                >
                  {id === 'instructions' && config.systemInstructions.trim()
                    ? '✓'
                    : String(index + 1).padStart(2, '0')}
                </span>
                <span className="check-copy">
                  <strong>{title}</strong>
                  <small>{description}</small>
                </span>
                <span className="check-arrow">↗</span>
              </button>
            ))}
          </div>

          <div className="panel safety-panel">
            <div className="safety-symbol">◇</div>
            <h3>Safety by design</h3>
            <p>
              The assistant can be configured to retrieve approved information.
              Business-changing actions remain blocked by the backend's
              permission layer.
            </p>
            <div className="safety-line">
              <span className="dot dot-green" /> Read-only API access
            </div>
            <div className="safety-line">
              <span className="dot dot-green" /> Knowledge source controls
            </div>
            <div className="safety-line">
              <span className="dot dot-amber" /> Publishing requires backend integration
            </div>
            <button
              className="button button-secondary full-button"
              onClick={() => setActivePage('permissions')}
            >
              Review permissions <span>→</span>
            </button>
          </div>
        </div>

        <div className="demo-note">
          <span>ⓘ</span>
          <div>
            <strong>Setup preview</strong>
            <p>
              System Instructions and Application Profile are connected to the
              Admin backend. Knowledge uploads, ingestion and API integration
              workflows still need their dedicated backend connections.
            </p>
          </div>
        </div>
      </>
    )
  }

  async function generateInstructionSuggestion() {
    const prompt = instructionPrompt.trim()
    if (prompt.length < 3) {
      setInstructionSuggestionError('Describe what you need your assistant to do.')
      return
    }

    setIsGeneratingInstructionSuggestion(true)
    setInstructionSuggestionError('')
    setInstructionSuggestion('')
    try {
      const result = await generateSystemInstructionSuggestion({
        prompt,
      })
      const suggestion = typeof result?.suggestion === 'string' ? result.suggestion.trim() : ''
      if (!suggestion) throw new Error('The AI did not return a system instruction suggestion.')
      setInstructionSuggestion(suggestion)
    } catch (error) {
      setInstructionSuggestionError(error?.message || 'Could not generate a suggestion. Please try again.')
    } finally {
      setIsGeneratingInstructionSuggestion(false)
    }
  }

  async function copyInstructionSuggestion() {
    if (!instructionSuggestion) return
    try {
      await navigator.clipboard.writeText(instructionSuggestion)
      setToast('AI suggestion copied. Review it before applying your system instructions.')
    } catch {
      setInstructionSuggestionError('Clipboard access failed. Select the suggestion text and copy it manually.')
    }
  }

  function renderInstructions() {
    return (
      <>
        <SectionHeader
          eyebrow="CONFIGURE"
          title="System instructions"
          description="Set the rules and behavior that guide your application's assistant."
        >
          <button
            className="button button-primary"
            onClick={applyConfiguration}
            disabled={applyButtonDisabled}
          >
            {applyButtonLabel}
          </button>
        </SectionHeader>

        <div className="editor-layout">
          <div className="panel editor-panel">
            <div className="panel-heading">
              <div>
                <h3>Assistant behavior</h3>
                <p>Write clear, specific instructions for your application.</p>
              </div>
              <span className="status-pill status-draft">Draft</span>
            </div>

            <Field
              label="SYSTEM INSTRUCTIONS"
              hint="These instructions are saved and published through the Admin backend."
            >
              <textarea
                className="textarea instruction-textarea"
                value={config.systemInstructions}
                onChange={(event) =>
                  updateConfig('systemInstructions', event.target.value)
                }
                placeholder="Describe your assistant's purpose, behavior, boundaries, and response style..."
              />
            </Field>

            <div className="editor-footer">
              <span>
                {config.systemInstructions.length.toLocaleString()} characters
              </span>
              <button
                className="button button-secondary"
                onClick={() =>
                  updateConfig(
                    'systemInstructions',
                    initialConfig.systemInstructions,
                  )
                }
              >
                Restore starter example
              </button>
            </div>
          </div>

          <div className="panel instruction-ai-panel">
          <div className="instruction-ai-header">
            <div className="instruction-ai-mark" aria-hidden="true">✦</div>
            <div className="instruction-ai-heading-copy">
              <div className="instruction-ai-eyebrow">AI MODE</div>
              <h3>AI instruction assistant</h3>
              <p>Describe what your assistant should do. Get a tailored draft to review and copy into your instructions.</p>
            </div>
          </div>

          <label className="field-label instruction-ai-label" htmlFor="instruction-ai-prompt">WHAT SHOULD YOUR ASSISTANT DO?</label>
          <textarea
            id="instruction-ai-prompt"
            className="instruction-ai-textarea"
            value={instructionPrompt}
            onChange={(event) => setInstructionPrompt(event.target.value)}
            maxLength={4000}
            rows={5}
            placeholder="For example: Write system instructions for my e-commerce application. Help customers find products, compare published prices, and answer questions using approved information."
          />
          <div className="instruction-ai-input-footer">
            <span>{instructionPrompt.length}/4000 characters</span>
            <button
              type="button"
              className="button button-primary instruction-ai-generate"
              onClick={generateInstructionSuggestion}
              disabled={isGeneratingInstructionSuggestion || instructionPrompt.trim().length < 3}
            >
              {isGeneratingInstructionSuggestion ? <><span className="instruction-ai-spinner" aria-hidden="true" />Analyzing request…</> : <>✦ Generate suggestion</>}
            </button>
          </div>

          {instructionSuggestionError && (
            <div className="instruction-ai-error" role="alert">{instructionSuggestionError}</div>
          )}

          {instructionSuggestion && (
            <div className="instruction-ai-result">
              <div className="instruction-ai-result-header">
                <div>
                  <h4>Suggested system instructions</h4>
                  <p>Review and edit this draft before copying it into the editor.</p>
                </div>
                <span className="instruction-ai-result-badge">DRAFT</span>
              </div>
              <textarea
                className="instruction-ai-textarea instruction-ai-suggestion-textarea"
                aria-label="Suggested system instructions"
                value={instructionSuggestion}
                onChange={(event) => setInstructionSuggestion(event.target.value)}
                rows={12}
              />
              <div className="instruction-ai-result-actions">
                <span className="instruction-ai-review-note">AI-generated content can be wrong. Review before publishing.</span>
                <button type="button" className="button button-secondary" onClick={copyInstructionSuggestion}>
                  Copy suggestion
                </button>
              </div>
            </div>
          )}
          <div className="instruction-ai-boundary">
            <span className="instruction-ai-boundary-icon" aria-hidden="true">i</span>
            <p>This creates a suggestion only. It does not modify or publish your current instructions.</p>
          </div>
        </div>
        </div>
      </>
    )
  }

  function renderApplication() {
    return (
      <>
        <SectionHeader
          eyebrow="CONFIGURE"
          title="Application profile"
          description="Tell the generic assistant what application it is serving."
        >
          <button
            className="button button-primary"
            onClick={applyConfiguration}
            disabled={applyButtonDisabled}
          >
            {applyButtonLabel}
          </button>
        </SectionHeader>

        <div className="panel form-panel">
          <div className="panel-heading">
            <div>
              <h3>Application identity</h3>
              <p>
                These details provide context for the assistant; they do not
                grant additional permissions.
              </p>
            </div>
          </div>

          <div className="form-grid">
            <Field label="APPLICATION NAME">
              <input
                value={config.applicationName}
                onChange={(event) =>
                  updateConfig('applicationName', event.target.value)
                }
                placeholder="e.g. Partner application"
              />
            </Field>

            <Field
              label="PURPOSE / BUSINESS DOMAIN"
              hint="Describe what your application does and whom it serves."
            >
              <input
                value={config.purpose}
                onChange={(event) =>
                  updateConfig('purpose', event.target.value)
                }
                placeholder="e.g. Customer support and service information"
              />
            </Field>

            <Field label="APPLICATION DESCRIPTION">
              <textarea
                className="textarea textarea-short"
                value={config.description}
                onChange={(event) =>
                  updateConfig('description', event.target.value)
                }
                placeholder="Give the assistant a concise description of the host application."
              />
            </Field>

            <Field
              label="DOMAINS / TOPICS"
              hint="Separate entries with commas."
            >
              <input
                value={config.domains}
                onChange={(event) =>
                  updateConfig('domains', event.target.value)
                }
                placeholder="e.g. customer support, services, catalog"
              />
            </Field>
          </div>

          <div className="inline-callout">
            <span>ⓘ</span>
            <span>
              System Instructions and Application Profile are saved and
              published through the backend. Knowledge Sources and API
              Integrations will be connected separately.
            </span>
          </div>
        </div>
      </>
    )
  }

  function renderKnowledge() {
    return (
      <>
        <SectionHeader
          eyebrow="CONFIGURE"
          title="Knowledge sources"
          description="Add the documents and websites your assistant is allowed to reference."
        >
          <button
            className="button button-primary"
            onClick={applyConfiguration}
            disabled={applyButtonDisabled}
          >
            {applyButtonLabel}
          </button>
        </SectionHeader>

        <div className="source-options">
          <div className="panel source-panel">
            <div className="source-icon document-icon">▤</div>
            <h3>Upload documents</h3>
            <p>
              Add supported text-based knowledge documents. The server will
              process their content when upload integration is connected.
            </p>
            <label className="button button-secondary file-picker">
              Choose files
              <input
                type="file"
                multiple
                accept=".pdf,.txt,.md,.docx"
                onChange={addFiles}
                disabled={isUploadingFiles || isPublishing}
              />
            </label>
            <small className="muted-text">
              PDF, TXT, MD and DOCX · Maximum 2 MB per file
            </small>
          </div>

          <div className="panel source-panel">
            <div className="source-icon link-icon">↗</div>
            <h3>Add website link</h3>
            <p>Provide an approved HTTPS website to use as a knowledge source.</p>
            <form onSubmit={addUrl} className="add-link-form">
              <input
                aria-label="Website URL"
                value={newUrl}
                onChange={(event) => setNewUrl(event.target.value)}
                placeholder="https://docs.example.com"
              />
              <button className="button button-primary" type="submit">
                Add link
              </button>
            </form>
            <small className="muted-text">
              Website fetching will be handled securely by the backend.
            </small>
          </div>
        </div>

        <div className="panel source-list-panel">
          <div className="panel-heading">
            <div>
              <h3>Configured sources</h3>
              <p>
                {sourceSummary}. Removing a source here only changes this draft.
              </p>
            </div>
            <span className="count-pill">{sources.length}</span>
          </div>

          {sources.length === 0 ? (
            <div className="empty-state">
              <div className="empty-icon">▧</div>
              <strong>No sources added yet</strong>
              <p>
                Upload one or more documents, add a website link, or combine both.
              </p>
            </div>
          ) : (
            <div className="source-list">
              {sources.map((source) => (
                <div className="source-row" key={source.id}>
                  <div
                    className={`source-file-icon ${source.type === 'url' ? 'is-link' : ''
                      }`}
                  >
                    {source.type === 'url' ? '↗' : '▤'}
                  </div>
                  <div className="source-row-copy">
                    <strong>{source.name}</strong>
                    <small>
                      {source.type === 'url'
                        ? source.location
                        : `${source.location}${source.size
                          ? ` · ${(source.size / 1024).toFixed(0)} KB`
                          : ''
                        }`}
                    </small>
                  </div>
                  <span className="status-pill status-draft">Draft</span>
                  <button
                    className="icon-button danger-hover"
                    title={`Remove ${source.name}`}
                    onClick={() => removeSource(source.id)}
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="inline-callout">
            <span>ⓘ</span>
            <span>
              Knowledge sources are currently local UI drafts. This operation
              does not upload or index them. Qdrant replacement will be
              implemented in a later phase.
            </span>
          </div>
        </div>
      </>
    )
  }

  function renderIntegrations() {
    return (
      <>
        <SectionHeader
          eyebrow="CONFIGURE"
          title="API integrations"
          description="Define approved API endpoints for retrieving application data."
        >
          <button
            className="button button-primary"
            onClick={applyConfiguration}
            disabled={applyButtonDisabled}
          >
            {applyButtonLabel}
          </button>
        </SectionHeader>

        <div className="inline-callout warning-callout">
          <span>◇</span>
          <span>
            This form creates local drafts only. The backend must enforce host
            allowlisting, read-only permissions, authentication and
            authorization. Never enter customer tokens or API secrets here.
          </span>
        </div>

        <div className="panel form-panel integration-builder">
          <div className="panel-heading">
            <div>
              <h3>Add an integration</h3>
              <p>
                Provide a capability, endpoint URL, and whether the API is
                public or requires an authenticated customer.
              </p>
            </div>
          </div>

          <form className="form-grid" onSubmit={addIntegration}>
            <Field
              label="CAPABILITY KEY"
              hint="The capability name must match a capability that the backend explicitly supports."
            >
              <input
                value={apiDraft.capability}
                onChange={(event) =>
                  setApiDraft((current) => ({
                    ...current,
                    capability: event.target.value,
                  }))
                }
                placeholder="e.g. product_price or customer_status"
              />
            </Field>

            <Field
              label="API ENDPOINT URL"
              hint="Use the exact API endpoint documented by the partner's API."
            >
              <input
                value={apiDraft.url}
                onChange={(event) =>
                  setApiDraft((current) => ({
                    ...current,
                    url: event.target.value,
                  }))
                }
                placeholder="https://api.partner.com/products/price"
              />
            </Field>

            <div className="field">
              <span className="field-label">HTTP METHOD</span>
              <div className="readonly-method">
                GET <span>Read-only</span>
              </div>
            </div>

            <div className="field access-type-field">
              <span className="field-label">API ACCESS TYPE</span>
              <div className="access-type-options" role="radiogroup" aria-label="API access type">
                <label className={`access-type-card ${apiDraft.accessType === 'public' ? 'selected' : ''}`}>
                  <input
                    type="radio"
                    name="apiAccessType"
                    value="public"
                    checked={apiDraft.accessType === 'public'}
                    onChange={() =>
                      setApiDraft((current) => ({
                        ...current,
                        accessType: 'public',
                      }))
                    }
                  />
                  <span>
                    <b>Public API</b>
                    <small>No customer authentication required.</small>
                  </span>
                </label>

                <label className={`access-type-card ${apiDraft.accessType === 'authenticated' ? 'selected' : ''}`}>
                  <input
                    type="radio"
                    name="apiAccessType"
                    value="authenticated"
                    checked={apiDraft.accessType === 'authenticated'}
                    onChange={() =>
                      setApiDraft((current) => ({
                        ...current,
                        accessType: 'authenticated',
                      }))
                    }
                  />
                  <span>
                    <b>Authenticated API</b>
                    <small>Requires the customer's authenticated context.</small>
                  </span>
                </label>
              </div>

              {apiDraft.accessType === 'authenticated' && (
                <div className="inline-callout auth-context-callout">
                  <span>ⓘ</span>
                  <span>
                    The partner app must securely provide the currently
                    signed-in customer's authentication context. Token handling
                    and per-customer authorization must be implemented and
                    enforced by the backend. Do not enter a customer's token here.
                  </span>
                </div>
              )}
            </div>

            <div className="form-submit">
              <button className="button button-primary" type="submit">
                Add draft integration
              </button>
            </div>
          </form>
        </div>

        <div className="panel source-list-panel">
          <div className="panel-heading">
            <div>
              <h3>Configured integrations</h3>
              <p>These entries are local drafts and are not connected to a live API.</p>
            </div>
            <span className="count-pill">{integrations.length}</span>
          </div>

          {integrations.length === 0 ? (
            <div className="empty-state">
              <div className="empty-icon">⌘</div>
              <strong>No integrations configured</strong>
              <p>Add a public or authenticated read-only endpoint.</p>
            </div>
          ) : (
            <div className="source-list">
              {integrations.map((integration) => (
                <div className="source-row integration-source-row" key={integration.id}>
                  <div className="source-file-icon is-link">⌘</div>
                  <div className="source-row-copy">
                    <strong>{integration.capability}</strong>
                    <small>{integration.url}</small>
                    <small>{integration.authLabel}</small>
                  </div>
                  <span className="method-pill">GET</span>
                  <button
                    className="icon-button danger-hover"
                    onClick={() =>
                      setIntegrations((current) =>
                        current.filter((item) => item.id !== integration.id),
                      )
                    }
                    title="Remove integration"
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="inline-callout">
            <span>ⓘ</span>
            <span>
              Choosing “Authenticated API” records the access requirement; it
              does not configure credentials or prove that the endpoint is
              protected. API storage and execution will be implemented in a later phase.
            </span>
          </div>
        </div>
      </>
    )
  }

  function renderPermissions() {
    return (
      <>
        <SectionHeader
          eyebrow="SECURITY"
          title="Permissions & safety"
          description="Keep the assistant's capabilities explicit and restricted by default."
        >
          <button
            className="button button-primary"
            onClick={applyConfiguration}
            disabled={applyButtonDisabled}
          >
            {applyButtonLabel}
          </button>
        </SectionHeader>

        <div className="panel permission-panel">
          <div className="panel-heading">
            <div>
              <h3>Allowed information sources</h3>
              <p>
                These settings are a draft intent. The backend must enforce
                each permission independently.
              </p>
            </div>
          </div>

          <Toggle
            checked={config.allowKnowledge}
            onChange={(value) => updateConfig('allowKnowledge', value)}
            title="Knowledge retrieval"
            description="Allow answers to use the configured knowledge collection."
          />
          <Toggle
            checked={config.allowReadOnlyApis}
            onChange={(value) => updateConfig('allowReadOnlyApis', value)}
            title="Read-only API integrations"
            description="Allow explicitly configured and approved read-only endpoints."
          />
        </div>

        <div className="panel blocked-panel">
          <div className="blocked-heading">
            <div className="blocked-shield">⊘</div>
            <div>
              <h3>Business-changing operations are blocked</h3>
              <p>This is a non-editable safety policy in the current product design.</p>
            </div>
            <span className="status-pill status-protected">Protected</span>
          </div>

          <div className="blocked-grid">
            {[
              'Create records or orders',
              'Modify or delete records',
              'Cancel orders or services',
              'Issue refunds or change payments',
              'Change customer account data',
            ].map((item) => (
              <div className="blocked-item" key={item}>
                <span>×</span>{item}
              </div>
            ))}
          </div>

          <p className="panel-footnote">
            The UI is not a security boundary. These restrictions must remain
            enforced by backend permissions and the host application's own
            authorization layer.
          </p>
        </div>
      </>
    )
  }

  function updateFrontendSetting(key, value) {
    setFrontendSettings((current) => ({ ...current, [key]: value, enabled: true }));
  }

  function resetFrontendSettings() {
    setFrontendSettings({ ...DEFAULT_FRONTEND_SETTINGS });
    setFrontendSettingsError("");
    setToast("Preview reset to the original Ask AI design. Click Apply Frontend Changes to publish the reset.");
  }

  async function applyFrontendChanges() {
    setIsApplyingFrontend(true);
    setFrontendSettingsError("");
    try {
      const settingsToApply = {
        ...frontendSettings,
        // Keep removed controls pinned to their product defaults.
        position: DEFAULT_FRONTEND_SETTINGS.position,
        chatWindowAnimation: DEFAULT_FRONTEND_SETTINGS.chatWindowAnimation,
      };
      const result = await applyFrontendSettings(settingsToApply);
      setFrontendSettings({
        ...settingsToApply,
        ...(result.settings || {}),
        position: DEFAULT_FRONTEND_SETTINGS.position,
        chatWindowAnimation: DEFAULT_FRONTEND_SETTINGS.chatWindowAnimation,
      });
      setToast("Frontend appearance applied. Main configuration and knowledge were not changed.");
    } catch (error) {
      setFrontendSettingsError(error.message || "Could not apply frontend settings.");
      setToast(`Could not apply frontend settings: ${error.message}`);
    } finally {
      setIsApplyingFrontend(false);
    }
  }

  async function handleFrontendLogoChange(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
      setToast("Choose a PNG, JPEG, or WebP logo.");
      return;
    }
    if (file.size < 1 || file.size > 512000) {
      setToast("Logo must be smaller than 500 KB.");
      return;
    }
    setIsUploadingFrontendLogo(true);
    try {
      const result = await uploadFrontendLogo(file);
      setFrontendSettings((current) => ({ ...current, logoUrl: result.logoUrl, enabled: true }));
      setToast("Logo uploaded to the draft. Click Apply Frontend Changes to publish it.");
    } catch (error) {
      setToast(`Could not upload logo: ${error.message}`);
    } finally {
      setIsUploadingFrontendLogo(false);
    }
  }

  function renderFrontend() {
    const previewSize = Number(frontendSettings.size) || 58;
    const compactShapes = new Set([
      "circle", "rounded-square", "soft-square", "rounded-triangle",
      "soft-triangle", "rounded-diamond", "rounded-hexagon",
    ]);
    const compact = compactShapes.has(frontendSettings.shape);
    const previewIconSize = Math.round(previewSize * (frontendSettings.logoUrl ? (compact ? 0.72 : 0.66) : (compact ? 0.44 : 0.62)));
    const previewBackground = (() => {
      const start = frontendSettings.backgroundColor;
      const end = frontendSettings.gradientEndColor;
      switch (frontendSettings.backgroundMode) {
        case "solid": return start;
        case "soft-gradient": return `linear-gradient(135deg, ${start}, color-mix(in srgb, ${end} 66%, ${start}))`;
        case "dark-gradient": return `linear-gradient(135deg, color-mix(in srgb, ${start} 76%, black), color-mix(in srgb, ${end} 76%, black))`;
        case "radial-gradient": return `radial-gradient(circle at 24% 16%, ${end}, ${start} 76%)`;
        case "aurora-gradient": return `linear-gradient(125deg, ${start}, ${end}, #115e59)`;
        case "gradient":
        default: return `linear-gradient(135deg, ${start}, ${end})`;
      }
    })();
    const previewIcons = { sparkles: "✦", chat: "●", bot: "▣", none: "" };

    return (
      <>
        <SectionHeader
          eyebrow="CUSTOMIZE"
          title="Frontend"
          description="Customize the floating Ask AI launcher without changing your main application configuration."
        >
          <button className="button button-secondary" onClick={resetFrontendSettings} disabled={isApplyingFrontend}>
            Reset defaults
          </button>
          <button className="button button-primary" onClick={applyFrontendChanges} disabled={isApplyingFrontend || frontendSettingsLoading}>
            {isApplyingFrontend ? "Applying frontend…" : "Apply Frontend Changes"}
          </button>
        </SectionHeader>

        {frontendSettingsLoading && <div className="inline-callout">Loading saved frontend settings…</div>}
        {frontendSettingsError && <div className="inline-callout frontend-settings-error">{frontendSettingsError}</div>}

        <div className="frontend-settings-layout">
          <div className="panel frontend-controls-panel">
            <div className="panel-heading">
              <div>
                <h3>Launcher appearance</h3>
                <p>Changes remain a preview until you click Apply Frontend Changes.</p>
              </div>
              <span className="status-pill">Independent settings</span>
            </div>

            <div className="frontend-form-grid">
              <Field label="BUTTON LABEL" hint="Short label displayed in the launcher (maximum 24 characters).">
                <input maxLength={24} value={frontendSettings.label} onChange={(event) => updateFrontendSetting("label", event.target.value)} />
              </Field>

              <Field label="BUTTON SIZE" hint="Drag to adjust the launcher size from 44 to 100 pixels.">
                <div className="frontend-size-control">
                  <input
                    type="range"
                    min="44"
                    max="100"
                    step="2"
                    aria-label="Floating chatbot button size"
                    value={Number(frontendSettings.size) || 58}
                    onChange={(event) => updateFrontendSetting("size", Number(event.target.value))}
                  />
                  <output>{Number(frontendSettings.size) || 58}px</output>
                </div>
              </Field>

              <Field label="BACKGROUND STYLE" hint="Choose a polished style for your brand.">
                <select value={frontendSettings.backgroundMode} onChange={(event) => updateFrontendSetting("backgroundMode", event.target.value)}>
                  <option value="gradient">Professional gradient</option>
                  <option value="solid">Solid colour</option>
                  <option value="soft-gradient">Soft gradient</option>
                  <option value="dark-gradient">Deep gradient</option>
                  <option value="radial-gradient">Radial gradient</option>
                  <option value="aurora-gradient">Aurora gradient</option>
                </select>
              </Field>

              <Field label="BACKGROUND COLOUR" hint="Choose a professional preset or use the colour picker.">
                <div className="frontend-color-control frontend-palette-control">
                  <select
                    aria-label="Professional launcher background colour"
                    value={FRONTEND_COLOR_PALETTE.some((item) => item.value === frontendSettings.backgroundColor) ? frontendSettings.backgroundColor : "custom"}
                    onChange={(event) => {
                      if (event.target.value !== "custom") updateFrontendSetting("backgroundColor", event.target.value)
                    }}
                  >
                    <option value="custom">Custom colour</option>
                    {FRONTEND_COLOR_PALETTE.map((item) => <option value={item.value} key={item.value}>{item.label}</option>)}
                  </select>
                  <span className="frontend-color-swatch" style={{ backgroundColor: frontendSettings.backgroundColor }} aria-hidden="true" />
                  <input type="color" aria-label="Custom launcher background colour" value={frontendSettings.backgroundColor} onChange={(event) => updateFrontendSetting("backgroundColor", event.target.value)} />
                  <code>{frontendSettings.backgroundColor}</code>
                </div>
              </Field>

              {frontendSettings.backgroundMode !== "solid" && (
                <Field label="GRADIENT END COLOUR" hint="Use another professional palette colour for a balanced blend.">
                  <div className="frontend-color-control frontend-palette-control">
                    <select
                      aria-label="Professional launcher gradient end colour"
                      value={FRONTEND_COLOR_PALETTE.some((item) => item.value === frontendSettings.gradientEndColor) ? frontendSettings.gradientEndColor : "custom"}
                      onChange={(event) => {
                        if (event.target.value !== "custom") updateFrontendSetting("gradientEndColor", event.target.value)
                      }}
                    >
                      <option value="custom">Custom colour</option>
                      {FRONTEND_COLOR_PALETTE.map((item) => <option value={item.value} key={item.value}>{item.label}</option>)}
                    </select>
                    <span className="frontend-color-swatch" style={{ backgroundColor: frontendSettings.gradientEndColor }} aria-hidden="true" />
                    <input type="color" aria-label="Custom launcher gradient end colour" value={frontendSettings.gradientEndColor} onChange={(event) => updateFrontendSetting("gradientEndColor", event.target.value)} />
                    <code>{frontendSettings.gradientEndColor}</code>
                  </div>
                </Field>
              )}

              <Field label="TEXT COLOUR">
                <div className="frontend-color-control">
                  <input type="color" aria-label="Launcher text colour" value={frontendSettings.textColor} onChange={(event) => updateFrontendSetting("textColor", event.target.value)} />
                  <code>{frontendSettings.textColor}</code>
                </div>
              </Field>

              <Field label="TEXT SIZE" hint="Choose between 10 and 24 pixels.">
                <input type="number" min="10" max="24" value={frontendSettings.fontSize} onChange={(event) => updateFrontendSetting("fontSize", Number(event.target.value))} />
              </Field>

              <Field label="BUILT-IN ICON">
                <select value={frontendSettings.icon} onChange={(event) => updateFrontendSetting("icon", event.target.value)}>
                  <option value="sparkles">Sparkles</option>
                  <option value="chat">Chat dot</option>
                  <option value="bot">Bot tile</option>
                  <option value="none">No icon</option>
                </select>
              </Field>
            </div>

            <div className="frontend-option-groups">
              <Field label="BUTTON SHAPE" hint="Choose a shape with softened corners. The live preview updates immediately.">
                <select
                  className="frontend-shape-select"
                  aria-label="Button shape"
                  value={frontendSettings.shape}
                  onChange={(event) => updateFrontendSetting("shape", event.target.value)}
                >
                  {FRONTEND_BUTTON_SHAPES.map((shape) => (
                    <option value={shape.value} key={shape.value}>{shape.label}</option>
                  ))}
                </select>
              </Field>

              <Field label="LOGO DISPLAY" hint="Choose whether the launcher shows a logo, label text, or both.">
                <div className="frontend-display-mode-grid" role="group" aria-label="Launcher display mode">
                  <button
                    type="button"
                    className={`frontend-display-mode ${frontendSettings.displayMode === 'logo-only' ? 'is-selected' : ''}`}
                    aria-pressed={frontendSettings.displayMode === 'logo-only'}
                    onClick={() => updateFrontendSetting("displayMode", "logo-only")}
                  >
                    <span className="frontend-display-demo frontend-display-demo--logo" aria-hidden="true">
                      {frontendSettings.logoUrl ? <img src={frontendSettings.logoUrl} alt="" /> : <span>✦</span>}
                    </span>
                    <strong>Logo Only</strong>
                    <small>Logo or built-in icon</small>
                  </button>
                  <button
                    type="button"
                    className={`frontend-display-mode ${frontendSettings.displayMode === 'logo-text' ? 'is-selected' : ''}`}
                    aria-pressed={frontendSettings.displayMode === 'logo-text'}
                    onClick={() => updateFrontendSetting("displayMode", "logo-text")}
                  >
                    <span className="frontend-display-demo frontend-display-demo--combo" aria-hidden="true">
                      {frontendSettings.logoUrl ? <img src={frontendSettings.logoUrl} alt="" /> : <span className="frontend-display-demo-icon">✦</span>}
                      <span>{frontendSettings.label || "Ask AI"}</span>
                    </span>
                    <strong>Logo + Text</strong>
                    <small>Logo beside label</small>
                  </button>
                  <button
                    type="button"
                    className={`frontend-display-mode ${frontendSettings.displayMode === 'text-only' ? 'is-selected' : ''}`}
                    aria-pressed={frontendSettings.displayMode === 'text-only'}
                    onClick={() => updateFrontendSetting("displayMode", "text-only")}
                  >
                    <span className="frontend-display-demo frontend-display-demo--text" aria-hidden="true">{frontendSettings.label || "Ask AI"}</span>
                    <strong>Text Only</strong>
                    <small>Label without a logo</small>
                  </button>
                </div>
              </Field>

            </div>

                        <section className="frontend-advanced-settings" aria-labelledby="frontend-advanced-title">
              <div className="frontend-advanced-heading">
                <h4 id="frontend-advanced-title">Animations &amp; behaviour</h4>
                <p>Fine-tune the launcher motion, interaction feedback, greeting, and screen position. Changes remain a preview until you apply them.</p>
              </div>
              <div className="frontend-advanced-grid">
                <Field label="ENTRANCE ANIMATION" hint="Plays when the launcher first appears.">
                  <select value={frontendSettings.entranceAnimation || 'none'} onChange={(event) => updateFrontendSetting("entranceAnimation", event.target.value)}>
                    <option value="none">None</option>
                    <option value="fade">Fade in</option>
                    <option value="slide-up">Slide up</option>
                    <option value="pop">Pop</option>
                    <option value="bounce">Bounce in</option>
                  </select>
                </Field>
                <Field label="ATTENTION EFFECT" hint="An optional subtle effect while the launcher is idle.">
                  <select value={frontendSettings.attentionEffect || 'none'} onChange={(event) => updateFrontendSetting("attentionEffect", event.target.value)}>
                    <option value="none">None</option>
                    <option value="pulse">Soft pulse</option>
                    <option value="glow">Glow</option>
                  </select>
                </Field>
                <Field label="HOVER EFFECT" hint="Feedback when a visitor points at the launcher.">
                  <select value={frontendSettings.hoverEffect || 'none'} onChange={(event) => updateFrontendSetting("hoverEffect", event.target.value)}>
                    <option value="none">None</option>
                    <option value="lift">Lift</option>
                    <option value="grow">Grow</option>
                    <option value="glow">Glow</option>
                  </select>
                </Field>
                <Field label="CLICK EFFECT" hint="A small press effect when the launcher is clicked.">
                  <select value={frontendSettings.clickEffect || 'none'} onChange={(event) => updateFrontendSetting("clickEffect", event.target.value)}>
                    <option value="none">None</option>
                    <option value="press">Press</option>
                  </select>
                </Field>

                <Field label="HORIZONTAL OFFSET" hint="Spacing from the left or right screen edge.">
                  <div className="frontend-advanced-range">
                    <input type="range" min="8" max="80" step="1" aria-label="Launcher horizontal offset" value={Number(frontendSettings.horizontalOffset) || 24} onChange={(event) => updateFrontendSetting("horizontalOffset", Number(event.target.value))} />
                    <output>{Number(frontendSettings.horizontalOffset) || 24}px</output>
                  </div>
                </Field>
                <Field label="BOTTOM OFFSET" hint="Spacing from the bottom screen edge.">
                  <div className="frontend-advanced-range">
                    <input type="range" min="8" max="80" step="1" aria-label="Launcher bottom offset" value={Number(frontendSettings.verticalOffset) || 24} onChange={(event) => updateFrontendSetting("verticalOffset", Number(event.target.value))} />
                    <output>{Number(frontendSettings.verticalOffset) || 24}px</output>
                  </div>
                </Field>
                <Field label="MOBILE BUTTON SIZE" hint="The launcher can use a smaller size on narrow screens.">
                  <div className="frontend-advanced-range">
                    <input type="range" min="44" max="80" step="2" aria-label="Mobile chatbot button size" value={Number(frontendSettings.mobileSize) || 54} onChange={(event) => updateFrontendSetting("mobileSize", Number(event.target.value))} />
                    <output>{Number(frontendSettings.mobileSize) || 54}px</output>
                  </div>
                </Field>
                <Field label="WELCOME BUBBLE" hint="Optionally show a short greeting near the launcher.">
                  <label className="frontend-toggle-row">
                    <input type="checkbox" checked={Boolean(frontendSettings.welcomeBubbleEnabled)} onChange={(event) => updateFrontendSetting("welcomeBubbleEnabled", event.target.checked)} />
                    <span>Show greeting bubble</span>
                  </label>
                </Field>
                <Field label="WELCOME MESSAGE" hint="Maximum 120 characters. The message uses the configured text exactly.">
                  <input type="text" maxLength={120} value={frontendSettings.welcomeMessage || ''} disabled={!frontendSettings.welcomeBubbleEnabled} onChange={(event) => updateFrontendSetting("welcomeMessage", event.target.value)} placeholder="Hi! How can I help?" />
                </Field>
                <Field label="WELCOME DELAY" hint="Seconds to wait before showing the greeting.">
                  <div className="frontend-advanced-range">
                    <input type="range" min="0" max="30" step="1" aria-label="Welcome bubble delay in seconds" value={Number(frontendSettings.welcomeDelaySeconds) || 0} disabled={!frontendSettings.welcomeBubbleEnabled} onChange={(event) => updateFrontendSetting("welcomeDelaySeconds", Number(event.target.value))} />
                    <output>{Number(frontendSettings.welcomeDelaySeconds) || 0}s</output>
                  </div>
                </Field>
                <Field label="NOTIFICATION DOT" hint="Show a small dot to indicate that the assistant is available.">
                  <label className="frontend-toggle-row">
                    <input type="checkbox" checked={Boolean(frontendSettings.notificationDotEnabled)} onChange={(event) => updateFrontendSetting("notificationDotEnabled", event.target.checked)} />
                    <span>Show notification dot</span>
                  </label>
                </Field>
              </div>
              <p className="frontend-advanced-note">Animations automatically respect the visitor&apos;s reduced-motion accessibility preference.</p>
            </section>

            <div className="frontend-logo-field">
              <label className="field">
                <span className="field-label">COMPANY LOGO</span>
                <input type="file" accept="image/png,image/jpeg,image/webp" onChange={handleFrontendLogoChange} disabled={isUploadingFrontendLogo} />
                <span className="field-hint">PNG, JPEG or WebP; maximum 500 KB. Uploaded logo is not live until you apply changes.</span>
              </label>
              {isUploadingFrontendLogo && <span className="field-hint">Uploading logo…</span>}
              {frontendSettings.logoUrl && (
                <div className="frontend-logo-current">
                  <img src={frontendSettings.logoUrl} alt="Current launcher logo preview" />
                  <button className="button button-secondary" onClick={() => updateFrontendSetting("logoUrl", "")}>Remove logo</button>
                </div>
              )}
            </div>
          </div>

          <div className="panel frontend-preview-panel">
            <div className="panel-heading">
              <div>
                <h3>Live preview</h3>
                <p>Preview only — the deployed launcher changes after applying.</p>
              </div>
            </div>
            <div className="frontend-preview-canvas">
              <div className="frontend-preview-page-label">YOUR APPLICATION</div>
              <p className="frontend-preview-copy">This is how the floating launcher will appear on your host application.</p>
              <button
                type="button"
                className={`frontend-preview-launcher launcher-shape--${frontendSettings.shape} launcher-mode--${frontendSettings.displayMode} frontend-entrance--${frontendSettings.entranceAnimation || "none"} frontend-attention--${frontendSettings.attentionEffect || "none"} frontend-hover--${frontendSettings.hoverEffect || "none"} frontend-click--${frontendSettings.clickEffect || "none"} frontend-position--${frontendSettings.position || "bottom-right"}`}
                style={{
                  height: `${previewSize}px`,
                  width: compact ? `${previewSize}px` : (frontendSettings.displayMode === "logo-only" ? `${Math.round(previewSize * 1.28)}px` : "auto"),
                  minWidth: compact ? `${previewSize}px` : undefined,
                  padding: compact ? "4px" : `0 ${Math.round(previewSize * 0.33)}px 0 ${Math.round(previewSize * 0.22)}px`,
                  gap: compact ? "1px" : `${Math.max(7, Math.round(previewSize * 0.155))}px`,
                  flexDirection: compact ? "column" : "row",
                  background: previewBackground,
                  color: frontendSettings.textColor,
                  fontSize: `${frontendSettings.fontSize}px`,
                  "--launcher-horizontal-offset": `${Number(frontendSettings.horizontalOffset) || 24}px`,
                  "--launcher-vertical-offset": `${Number(frontendSettings.verticalOffset) || 24}px`,
                  "--launcher-effective-size": `${previewSize}px`,
                  "--launcher-welcome-delay": `${Number(frontendSettings.welcomeDelaySeconds) || 0}s`,
                }}
                onClick={() => setToast("This is a preview; it does not open the chatbot.")}
              >
                {frontendSettings.displayMode !== "text-only" && (
                  <span className={`frontend-preview-icon ${frontendSettings.logoUrl ? "has-logo" : ""}`} style={{ width: `${previewIconSize}px`, height: `${previewIconSize}px` }}>
                    {frontendSettings.logoUrl ? <img src={frontendSettings.logoUrl} alt="" /> : previewIcons[frontendSettings.icon]}
                  </span>
                )}
                {frontendSettings.displayMode !== "logo-only" && <span className="frontend-preview-label">{frontendSettings.label || "Ask AI"}</span>}
              </button>
              {frontendSettings.welcomeBubbleEnabled && (
                <span className={`frontend-preview-welcome-bubble frontend-position--${frontendSettings.position || "bottom-right"}`} style={{
                  "--launcher-horizontal-offset": `${Number(frontendSettings.horizontalOffset) || 24}px`,
                  "--launcher-vertical-offset": `${Number(frontendSettings.verticalOffset) || 24}px`,
                  "--launcher-effective-size": `${previewSize}px`,
                  "--launcher-welcome-delay": `${Number(frontendSettings.welcomeDelaySeconds) || 0}s`,
                }}>{frontendSettings.welcomeMessage || "Hi! How can I help?"}</span>
              )}
              {frontendSettings.notificationDotEnabled && (
                <span className={`frontend-preview-notification frontend-position--${frontendSettings.position || "bottom-right"}`} style={{
                  "--launcher-horizontal-offset": `${Number(frontendSettings.horizontalOffset) || 24}px`,
                  "--launcher-vertical-offset": `${Number(frontendSettings.verticalOffset) || 24}px`,
                  "--launcher-effective-size": `${previewSize}px`,
                }} aria-label="Notification dot preview" />
              )}
            </div>
            <p className="panel-footnote">Frontend Apply updates only the launcher settings. It does not publish system instructions, APIs, permissions or knowledge.</p>
          </div>
        </div>
      </>
    )
  }

  const view = {
    overview: renderOverview,
    instructions: renderInstructions,
    application: renderApplication,
    knowledge: renderKnowledge,
    integrations: renderIntegrations,
    permissions: renderPermissions,
    frontend: renderFrontend,
  }[activePage]

  return (
    <div className="admin-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">✳</div>
          <div className="brand-text">
            <strong>orchestrate<span>.</span></strong>
            <small>AI CONTROL CENTER</small>
          </div>
        </div>

        <div className="workspace-switcher">
          <div className="workspace-avatar">
            {(config.applicationName.trim()[0] || 'A').toUpperCase()}
          </div>
          <div className="workspace-copy">
            <strong>{config.applicationName || 'Application workspace'}</strong>
            <small>Partner workspace</small>
          </div>
          <span className="switcher-chevron">⌄</span>
        </div>

        <nav className="main-nav" aria-label="Main navigation">
          <div className="nav-group-label">WORKSPACE</div>
          {navigation
            .filter((item) => item.group === 'Workspace')
            .map((item) => (
              <button
                key={item.id}
                className={`nav-item ${activePage === item.id ? 'active' : ''}`}
                onClick={() => setActivePage(item.id)}
              >
                <Icon>{item.icon}</Icon>{item.label}
              </button>
            ))}

          <div className="nav-group-label nav-spaced">CONFIGURATION</div>
          {navigation
            .filter((item) => item.group === 'Configure')
            .map((item) => (
              <button
                key={item.id}
                className={`nav-item ${activePage === item.id ? 'active' : ''}`}
                onClick={() => setActivePage(item.id)}
              >
                <Icon>{item.icon}</Icon>{item.label}
              </button>
            ))}

          <div className="nav-group-label nav-spaced">SECURITY</div>
          {navigation
            .filter((item) => item.group === 'Security')
            .map((item) => (
              <button
                key={item.id}
                className={`nav-item ${activePage === item.id ? 'active' : ''}`}
                onClick={() => setActivePage(item.id)}
              >
                <Icon>{item.icon}</Icon>{item.label}
              </button>
            ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="help-card">
            <div className="help-icon">?</div>
            <div><strong>Need a hand?</strong><small>Configuration guide</small></div>
            <span>↗</span>
          </div>
          <div className="profile-row">
            <div className="profile-avatar">PA</div>
            <div className="profile-copy"><strong>Partner Admin</strong><small>Local UI preview</small></div>
            <button className="icon-button" title="Profile menu">···</button>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>Control Center</span>
            <span className="crumb-divider">/</span>
            <strong>{page.label}</strong>
          </div>
          <div className="topbar-right">
            <span className="environment-pill">
              <span className="dot dot-amber" /> Draft environment
            </span>
            <button className="icon-button notification-button" title="Notifications">♧<i /></button>
            <div className="topbar-avatar">PA</div>
          </div>
        </header>

        <div className="page-content">{view && view()}</div>

        <footer className="app-footer">
          <span>Orchestrate <b>·</b> Admin Controller</span>
          <span>
            <span className={`dot ${configLoadStatus === 'ready' ? 'dot-green' : 'dot-amber'}`} />
            {configLoadStatus === 'loading'
              ? ' Connecting to backend…'
              : configLoadStatus === 'error'
                ? ' Backend connection failed'
                : ` Connected · Active version ${activeVersion}`}
          </span>
        </footer>
      </main>

      {toast && (
        <div className="toast" role="status">
          <span>ⓘ</span>
          {toast}
          <button aria-label="Dismiss message" onClick={() => setToast('')}>×</button>
        </div>
      )}
    </div>
  )
}