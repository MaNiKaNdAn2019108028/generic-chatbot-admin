const DUMMYJSON_SAMPLE_SPEC = {
  openapi: '3.0.3',
  info: {
    title: 'DummyJSON Products API (sample metadata)',
    version: '1.0.0',
    description: 'Small local OpenAPI example used to demonstrate detection of a public GET endpoint.',
  },
  servers: [{ url: 'https://dummyjson.com' }],
  paths: {
    '/products/search': {
      get: {
        operationId: 'searchProducts',
        summary: 'Search products',
        parameters: [
          {
            name: 'q',
            in: 'query',
            required: false,
            schema: { type: 'string' },
          },
        ],
        responses: {
          '200': { description: 'Search results' },
        },
        security: [],
      },
    },
  },
}

function normalizePath(path) {
  if (!path || path === '/') return '/'
  const normalized = `/${String(path).split('/').filter(Boolean).join('/')}`
  return normalized.length > 1 ? normalized.replace(/\/+$/, '') : normalized
}

function routeTemplateMatches(template, actual) {
  const expectedParts = normalizePath(template).split('/').filter(Boolean)
  const actualParts = normalizePath(actual).split('/').filter(Boolean)
  if (expectedParts.length !== actualParts.length) return false
  return expectedParts.every((part, index) => {
    const isParameter = /^\{[^{}]+\}$/.test(part)
    return isParameter || decodeURIComponentSafe(part) === decodeURIComponentSafe(actualParts[index])
  })
}

function decodeURIComponentSafe(value) {
  try {
    return decodeURIComponent(value)
  } catch {
    return value
  }
}

function getPathCandidates(spec, endpointUrl) {
  const actualPath = normalizePath(endpointUrl.pathname)
  const candidates = new Set([actualPath])
  const basePaths = []

  if (Array.isArray(spec.servers)) {
    for (const server of spec.servers) {
      if (!server || typeof server.url !== 'string') continue
      try {
        const serverUrl = new URL(server.url, endpointUrl.origin)
        // The partner may use a gateway/custom host while retaining the same
        // path structure from the specification, so collect the base path
        // even when the spec's example server host differs from this endpoint.
        basePaths.push(normalizePath(serverUrl.pathname))
      } catch {
        // Ignore non-resolvable server templates; the endpoint path still gets checked.
      }
    }
  }

  if (typeof spec.basePath === 'string') basePaths.push(normalizePath(spec.basePath))

  for (const basePath of basePaths) {
    if (basePath === '/') continue
    if (actualPath === basePath) {
      candidates.add('/')
    } else if (actualPath.startsWith(`${basePath}/`)) {
      candidates.add(normalizePath(actualPath.slice(basePath.length)))
    }
  }

  return candidates
}

function locateOperation(spec, endpointUrl, method) {
  const paths = spec.paths
  if (!paths || typeof paths !== 'object' || Array.isArray(paths)) {
    throw new Error('The specification has no valid paths object.')
  }

  const candidates = getPathCandidates(spec, endpointUrl)
  const matches = []

  for (const [pathTemplate, pathItem] of Object.entries(paths)) {
    if (!pathItem || typeof pathItem !== 'object') continue
    if (!Object.prototype.hasOwnProperty.call(pathItem, method.toLowerCase())) continue

    const matchingCandidates = [...candidates].filter((candidate) => routeTemplateMatches(pathTemplate, candidate))
    if (matchingCandidates.length > 0) {
      const literalCount = normalizePath(pathTemplate).split('/').filter(Boolean).filter((part) => !/^\{[^{}]+\}$/.test(part)).length
      matches.push({ pathTemplate, operation: pathItem[method.toLowerCase()], literalCount })
    }
  }

  if (matches.length === 0) {
    throw new Error(`Could not find a ${method.toUpperCase()} operation matching the endpoint URL path. Check the URL and specification.`)
  }

  matches.sort((a, b) => b.literalCount - a.literalCount)
  if (matches.length > 1 && matches[0].literalCount === matches[1].literalCount) {
    throw new Error('More than one API operation matches this endpoint. Use a more specific endpoint or specification.')
  }

  return matches[0]
}

function getSecuritySchemes(spec) {
  if (spec.components && spec.components.securitySchemes && typeof spec.components.securitySchemes === 'object') {
    return spec.components.securitySchemes
  }
  if (spec.securityDefinitions && typeof spec.securityDefinitions === 'object') {
    return spec.securityDefinitions
  }
  return {}
}

function normalizeSecurity(spec, operation) {
  if (Object.prototype.hasOwnProperty.call(operation, 'security')) {
    return operation.security
  }
  return spec.security
}

function detectScheme(spec, operation, matchedPath) {
  const security = normalizeSecurity(spec, operation)
  const base = {
    matchedPath,
    operationId: typeof operation.operationId === 'string' ? operation.operationId : '',
    method: 'GET',
  }

  if (security === undefined || security === null || (Array.isArray(security) && security.length === 0)) {
    return {
      ...base,
      kind: 'public',
      label: 'No authentication declared',
      supported: true,
      schemeName: null,
      headerName: null,
    }
  }

  if (!Array.isArray(security)) {
    throw new Error('The API security requirements in the specification are invalid.')
  }

  const requirementObjects = security.filter((item) => item && typeof item === 'object' && !Array.isArray(item))
  if (requirementObjects.length !== security.length) {
    throw new Error('The API security requirements in the specification are invalid.')
  }

  // OpenAPI security entries are alternatives (OR); multiple schemes within
  // one entry are required together (AND). This first version handles one
  // unambiguous scheme only rather than guessing when several are declared.
  const hasPublicAlternative = requirementObjects.some((item) => Object.keys(item).length === 0)
  const names = [...new Set(requirementObjects.flatMap((item) => Object.keys(item))) ]
  if (hasPublicAlternative && names.length > 0) {
    return {
      ...base,
      kind: 'ambiguous',
      label: 'Public access or authentication may be accepted',
      supported: false,
      reason: 'The operation declares both an unauthenticated alternative and protected alternatives. Confirm the intended access policy.',
    }
  }
  if (names.length === 0) {
    return {
      ...base,
      kind: 'public',
      label: 'No authentication declared',
      supported: true,
      schemeName: null,
      headerName: null,
    }
  }
  if (names.length !== 1 || requirementObjects.some((item) => Object.keys(item).length !== 1)) {
    return {
      ...base,
      kind: 'ambiguous',
      label: 'Multiple authentication schemes detected',
      supported: false,
      reason: 'The operation declares multiple alternative or combined security schemes. This form does not guess between schemes.',
      schemes: names,
    }
  }

  const schemeName = names[0]
  const scheme = getSecuritySchemes(spec)[schemeName]
  if (!scheme || typeof scheme !== 'object') {
    return {
      ...base,
      kind: 'unsupported',
      label: 'Authentication scheme definition is missing',
      supported: false,
      reason: `The specification references "${schemeName}" but does not define it in securitySchemes/securityDefinitions.`,
      schemeName,
    }
  }

  if (scheme.type === 'http' && String(scheme.scheme).toLowerCase() === 'bearer') {
    return {
      ...base,
      kind: 'bearer',
      label: 'Bearer token (Authorization header)',
      supported: true,
      schemeName,
      headerName: 'Authorization',
    }
  }

  if (scheme.type === 'apiKey') {
    if (String(scheme.in).toLowerCase() !== 'header') {
      return {
        ...base,
        kind: 'unsupported',
        label: `API key in ${String(scheme.in || 'an unspecified location')}`,
        supported: false,
        reason: 'Only header-based API keys are supported in this initial setup; query-string or cookie secrets are not accepted.',
        schemeName,
      }
    }
    if (typeof scheme.name !== 'string' || !/^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$/.test(scheme.name)) {
      return {
        ...base,
        kind: 'unsupported',
        label: 'API key header is invalid',
        supported: false,
        reason: 'The API key scheme does not define a valid HTTP header name.',
        schemeName,
      }
    }
    return {
      ...base,
      kind: 'api_key',
      label: `API key in ${scheme.name} header`,
      supported: true,
      schemeName,
      headerName: scheme.name,
    }
  }

  if (scheme.type === 'oauth2' || scheme.type === 'openIdConnect') {
    return {
      ...base,
      kind: String(scheme.type),
      label: scheme.type === 'oauth2' ? 'OAuth 2.0' : 'OpenID Connect',
      supported: false,
      reason: 'This scheme requires an OAuth/OpenID token acquisition and refresh flow, which is not implemented in this first iteration.',
      schemeName,
    }
  }

  const label = scheme.type === 'http' && String(scheme.scheme).toLowerCase() === 'basic'
    ? 'HTTP Basic authentication'
    : `Authentication type: ${String(scheme.type || 'unknown')}`
  return {
    ...base,
    kind: 'unsupported',
    label,
    supported: false,
    reason: 'This authentication type is not supported in the initial read-only integration setup.',
    schemeName,
  }
}

export function analyzeOpenApiAuth(specText, endpointUrl, method = 'GET') {
  if (typeof specText !== 'string' || !specText.trim()) {
    throw new Error('Paste or upload an OpenAPI/Swagger JSON specification first.')
  }
  if (specText.length > 2_000_000) {
    throw new Error('The OpenAPI JSON specification must be 2 MB or smaller.')
  }
  if (typeof endpointUrl !== 'string' || !endpointUrl.trim()) {
    throw new Error('Enter the API endpoint URL before analyzing its specification.')
  }

  let spec
  try {
    spec = JSON.parse(specText)
  } catch {
    throw new Error('The API specification is not valid JSON. This first version supports JSON, not YAML.')
  }

  if (!spec || typeof spec !== 'object' || Array.isArray(spec)) {
    throw new Error('The API specification must be a JSON object.')
  }
  const isOpenApi = typeof spec.openapi === 'string' && spec.openapi.startsWith('3.')
  const isSwagger = spec.swagger === '2.0'
  if (!isOpenApi && !isSwagger) {
    throw new Error('Use an OpenAPI 3.x or Swagger 2.0 JSON specification.')
  }

  let parsedEndpoint
  try {
    parsedEndpoint = new URL(endpointUrl)
  } catch {
    throw new Error('Enter a valid absolute API endpoint URL.')
  }
  if (parsedEndpoint.username || parsedEndpoint.password || parsedEndpoint.hash) {
    throw new Error('The endpoint URL must not contain credentials or a fragment.')
  }
  if (!['https:', 'http:'].includes(parsedEndpoint.protocol)) {
    throw new Error('The API endpoint must use HTTPS, except for local development endpoints.')
  }
  if (parsedEndpoint.protocol === 'http:' && !['localhost', '127.0.0.1', '[::1]'].includes(parsedEndpoint.hostname)) {
    throw new Error('Only HTTPS API endpoints are permitted outside local development.')
  }

  const verb = String(method).toLowerCase()
  if (verb !== 'get') throw new Error('Only GET operations are supported by this read-only integration form.')
  const { pathTemplate, operation } = locateOperation(spec, parsedEndpoint, verb)
  return detectScheme(spec, operation, pathTemplate)
}

export { DUMMYJSON_SAMPLE_SPEC }
