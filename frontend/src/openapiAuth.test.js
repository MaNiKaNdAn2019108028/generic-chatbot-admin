import test from 'node:test'
import assert from 'node:assert/strict'
import { analyzeOpenApiAuth, DUMMYJSON_SAMPLE_SPEC } from './openapiAuth.js'

function makeSpec({
  path = '/status',
  globalSecurity,
  operationSecurity,
  securitySchemes = {},
  swagger = false,
} = {}) {
  const operation = { operationId: 'getStatus', responses: { 200: { description: 'OK' } } }
  if (operationSecurity !== undefined) operation.security = operationSecurity
  if (swagger) {
    const spec = {
      swagger: '2.0',
      info: { title: 'Test API', version: '1.0.0' },
      host: 'api.example.test',
      schemes: ['https'],
      basePath: '/v1',
      paths: { [path]: { get: operation } },
      securityDefinitions: securitySchemes,
    }
    if (globalSecurity !== undefined) spec.security = globalSecurity
    return spec
  }
  const spec = {
    openapi: '3.0.3',
    info: { title: 'Test API', version: '1.0.0' },
    servers: [{ url: 'https://api.example.test' }],
    paths: { [path]: { get: operation } },
    components: { securitySchemes },
  }
  if (globalSecurity !== undefined) spec.security = globalSecurity
  return spec
}

const bearer = { bearerAuth: { type: 'http', scheme: 'bearer' } }
const apiKey = { partnerKey: { type: 'apiKey', in: 'header', name: 'X-API-Key' } }

test('detects the DummyJSON sample as having no declared authentication', () => {
  const result = analyzeOpenApiAuth(JSON.stringify(DUMMYJSON_SAMPLE_SPEC), 'https://dummyjson.com/products/search')
  assert.equal(result.kind, 'public')
  assert.equal(result.supported, true)
})

test('detects globally declared Bearer auth', () => {
  const spec = makeSpec({ globalSecurity: [{ bearerAuth: [] }], securitySchemes: bearer })
  const result = analyzeOpenApiAuth(JSON.stringify(spec), 'https://api.example.test/status')
  assert.equal(result.kind, 'bearer')
  assert.equal(result.headerName, 'Authorization')
})

test('operation-level empty security overrides global Bearer auth', () => {
  const spec = makeSpec({ globalSecurity: [{ bearerAuth: [] }], operationSecurity: [], securitySchemes: bearer })
  const result = analyzeOpenApiAuth(JSON.stringify(spec), 'https://api.example.test/status')
  assert.equal(result.kind, 'public')
})

test('detects header API key', () => {
  const spec = makeSpec({ globalSecurity: [{ partnerKey: [] }], securitySchemes: apiKey })
  const result = analyzeOpenApiAuth(JSON.stringify(spec), 'https://api.example.test/status')
  assert.equal(result.kind, 'api_key')
  assert.equal(result.headerName, 'X-API-Key')
})

test('rejects API key in a query string', () => {
  const spec = makeSpec({ globalSecurity: [{ partnerKey: [] }], securitySchemes: { partnerKey: { type: 'apiKey', in: 'query', name: 'api_key' } } })
  const result = analyzeOpenApiAuth(JSON.stringify(spec), 'https://api.example.test/status')
  assert.equal(result.supported, false)
  assert.match(result.reason, /query-string/)
})

test('detects parameterized endpoint paths', () => {
  const spec = makeSpec({ path: '/customers/{customerId}', globalSecurity: [{ bearerAuth: [] }], securitySchemes: bearer })
  const result = analyzeOpenApiAuth(JSON.stringify(spec), 'https://api.example.test/customers/CUS123')
  assert.equal(result.kind, 'bearer')
  assert.equal(result.matchedPath, '/customers/{customerId}')
})

test('rejects endpoint paths not found in the provided spec', () => {
  const spec = makeSpec()
  assert.throws(
    () => analyzeOpenApiAuth(JSON.stringify(spec), 'https://api.example.test/other'),
    /Could not find a GET operation/,
  )
})

test('detects Swagger 2.0 Bearer-like API key header definitions', () => {
  const spec = makeSpec({
    swagger: true,
    path: '/status',
    globalSecurity: [{ authToken: [] }],
    securitySchemes: { authToken: { type: 'apiKey', in: 'header', name: 'Authorization' } },
  })
  const result = analyzeOpenApiAuth(JSON.stringify(spec), 'https://api.example.test/v1/status')
  assert.equal(result.kind, 'api_key')
  assert.equal(result.headerName, 'Authorization')
})

test('marks multiple schemes as ambiguous instead of guessing', () => {
  const spec = makeSpec({
    globalSecurity: [{ bearerAuth: [] }, { partnerKey: [] }],
    securitySchemes: { ...bearer, ...apiKey },
  })
  const result = analyzeOpenApiAuth(JSON.stringify(spec), 'https://api.example.test/status')
  assert.equal(result.kind, 'ambiguous')
  assert.equal(result.supported, false)
})

test('detects OAuth2 but marks the token flow as not implemented', () => {
  const spec = makeSpec({
    globalSecurity: [{ oauth: [] }],
    securitySchemes: { oauth: { type: 'oauth2', flows: { authorizationCode: { authorizationUrl: 'https://auth.example.test/authorize', tokenUrl: 'https://auth.example.test/token', scopes: {} } } } },
  })
  const result = analyzeOpenApiAuth(JSON.stringify(spec), 'https://api.example.test/status')
  assert.equal(result.kind, 'oauth2')
  assert.equal(result.supported, false)
})

test('rejects invalid JSON', () => {
  assert.throws(() => analyzeOpenApiAuth('{bad json', 'https://api.example.test/status'), /not valid JSON/)
})

test('rejects a spec with no supported OpenAPI version', () => {
  assert.throws(() => analyzeOpenApiAuth('{"paths":{}}', 'https://api.example.test/status'), /OpenAPI 3.x or Swagger 2.0/)
})

test('rejects credentials embedded in endpoint URLs', () => {
  const spec = makeSpec()
  assert.throws(() => analyzeOpenApiAuth(JSON.stringify(spec), 'https://user:secret@api.example.test/status'), /must not contain credentials/)
})


test('rejects an oversized OpenAPI specification', () => {
  assert.throws(() => analyzeOpenApiAuth('x'.repeat(2_000_001), 'https://api.example.test/status'), /2 MB or smaller/)
})
