// One place for talking to the backend.

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const TOKEN_KEY = 'access_token'
const REFRESH_KEY = 'refresh_token'

// --- Token storage (cleared when the browser tab closes) ---
// Access token: short (15 min), sent with every request.
// Refresh token: longer (7 days), only used to get a new access token.

export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY)
}

function saveTokens(accessToken: string, refreshToken: string): void {
  sessionStorage.setItem(TOKEN_KEY, accessToken)
  sessionStorage.setItem(REFRESH_KEY, refreshToken)
}

export function clearToken(): void {
  sessionStorage.removeItem(TOKEN_KEY)
  sessionStorage.removeItem(REFRESH_KEY)
}

// --- Refresh ---

// The refresh that is in progress, if any. Each refresh token works only ONCE
// (using it twice logs the user out everywhere), so if several requests expire
// at the same moment they all wait for this one refresh instead of starting their own.
let refreshInProgress: Promise<boolean> | null = null

// Swaps the refresh token for a new pair of tokens. Returns true if it worked.
function refreshTokens(): Promise<boolean> {
  if (refreshInProgress === null) {
    refreshInProgress = doRefresh().finally(() => {
      refreshInProgress = null
    })
  }
  return refreshInProgress
}

async function doRefresh(): Promise<boolean> {
  const refreshToken = sessionStorage.getItem(REFRESH_KEY)
  if (refreshToken === null) {
    return false
  }
  try {
    const response = await fetch(API_URL + '/api/auth/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    })
    if (!response.ok) {
      return false
    }
    const data = await response.json()
    saveTokens(data.access_token, data.refresh_token)
    return true
  } catch {
    return false
  }
}

// --- Login ---

// Thrown when the email and password don't match (the login page marks both fields).
export class InvalidCredentialsError extends Error {}

// Sends email and password to the backend. Returns nothing on success,
// throws an Error with a message we can show to the user on failure.
export async function login(email: string, password: string): Promise<void> {
  // The backend expects form data, with the email in a field called "username".
  const form = new URLSearchParams()
  form.append('username', email)
  form.append('password', password)

  let response: Response
  try {
    response = await fetch(API_URL + '/api/auth/login', {
      method: 'POST',
      body: form,
    })
  } catch {
    throw new Error('Cannot reach the server. Is the backend running?')
  }

  if (response.status === 401) {
    throw new InvalidCredentialsError("That email and password don't match. Check them and try again.")
  }
  if (response.status === 429) {
    throw new Error('Too many attempts. Please wait a minute and try again.')
  }
  if (!response.ok) {
    throw new Error('Login failed. Please try again.')
  }

  const data = await response.json()
  saveTokens(data.access_token, data.refresh_token)
}

// --- Current user ---

// Matches the backend's UserResponse.
export type CurrentUser = {
  id: number
  email: string
  role: 'admin' | 'user'
}

// Thrown when the token is missing, wrong or expired (the backend answers 401).
export class SessionExpiredError extends Error {}

// Asks the backend who is logged in.
export async function getCurrentUser(): Promise<CurrentUser> {
  const response = await authorizedFetch('/api/auth/me', 'GET')
  if (!response.ok) {
    throw new Error('Could not load your profile.')
  }
  return await response.json()
}

// --- Shared helper for logged-in requests ---

// Thrown when an endpoint doesn't exist yet on the backend (404 or 405).
export class NotAvailableError extends Error {}

// Sends one request with the current access token.
async function sendWithToken(
  path: string,
  method: string,
  body?: BodyInit,
  contentType?: string,
): Promise<Response> {
  const headers: Record<string, string> = { Authorization: 'Bearer ' + getToken() }
  if (contentType) {
    headers['Content-Type'] = contentType
  }
  try {
    return await fetch(API_URL + path, { method, headers, body })
  } catch {
    throw new Error('Cannot reach the server. Is the backend running?')
  }
}

// Sends a request with the login token and turns common problems into clear errors.
// If the access token has expired (401), it gets a new one and tries ONCE more.
async function authorizedFetch(
  path: string,
  method: string,
  body?: BodyInit,
  contentType?: string,
): Promise<Response> {
  let response = await sendWithToken(path, method, body, contentType)

  if (response.status === 401) {
    const refreshed = await refreshTokens()
    if (refreshed) {
      response = await sendWithToken(path, method, body, contentType)
    }
  }

  if (response.status === 401) {
    clearToken()
    throw new SessionExpiredError('Your session has expired. Please log in again.')
  }
  if (response.status === 403) {
    throw new Error('You do not have permission to do this.')
  }
  if (response.status === 404 || response.status === 405) {
    throw new NotAvailableError('This feature is not available on the server yet.')
  }
  return response
}

// Reads the backend's error message ("detail"), or uses our own if there isn't one.
async function readErrorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const data = await response.json()
    if (typeof data.detail === 'string') {
      return data.detail
    }
  } catch {
    // Not JSON: use the fallback below.
  }
  return fallback
}

// --- Ingestion (admin only, US-01 / US-07) ---

// The two kinds of CSV file the backend accepts.
export type UploadKind = 'pos_sales' | 'feedback'

export type UploadResult = {
  upload_id: string
  kind: string
  original_filename: string
  size_bytes: number
  row_count: number
  uploaded_at: string
}

// One pipeline run. Status goes running -> ingested -> validated -> loaded -> reconciled,
// or ends as failed.
export type PipelineRun = {
  run_id: string
  status: string
  triggered_by: number
  started_at: string
  finished_at: string | null
  pos_sales_rows: number | null
  online_orders_rows: number | null
  feedback_rows: number | null
  inventory_rows: number | null
  error_message: string | null
}

// Uploads a CSV file; it waits on the server until the next pipeline run.
// The same file was uploaded before (409). Nothing broke and nothing was saved;
// the message says when it was uploaded and imported.
export class DuplicateUploadError extends Error {}

export async function uploadCsv(kind: UploadKind, file: File): Promise<UploadResult> {
  const form = new FormData()
  form.append('file', file)
  // No content type here: the browser sets it (with the file boundary) itself.
  const response = await authorizedFetch('/api/ingestion/uploads/' + kind, 'POST', form)
  if (response.status === 409) {
    throw new DuplicateUploadError(await readErrorMessage(response, 'This file was already uploaded.'))
  }
  if (!response.ok) {
    throw new Error(await readErrorMessage(response, 'The upload failed.'))
  }
  return await response.json()
}

// Starts a pipeline run. The server answers at once; the run carries on in the background.
export async function startRun(): Promise<{ run_id: string; status: string }> {
  const response = await authorizedFetch('/api/ingestion/runs', 'POST')
  if (!response.ok) {
    throw new Error(await readErrorMessage(response, 'Could not start the run.'))
  }
  return await response.json()
}

export async function getRun(runId: string): Promise<PipelineRun> {
  const response = await authorizedFetch('/api/ingestion/runs/' + runId, 'GET')
  if (!response.ok) {
    throw new Error('Could not load the run status.')
  }
  return await response.json()
}

// Stops a stuck run: the backend marks it "failed" so a new run can start.
// Thrown when Close run comes too late: the run finished before the server got the request.
export class RunAlreadyFinishedError extends Error {}

export async function closeRun(runId: string): Promise<PipelineRun> {
  const response = await authorizedFetch('/api/ingestion/runs/' + runId + '/fail', 'POST')
  if (response.status === 409) {
    throw new RunAlreadyFinishedError(await readErrorMessage(response, 'The run has already finished.'))
  }
  if (!response.ok) {
    throw new Error(await readErrorMessage(response, 'Could not close the run.'))
  }
  return await response.json()
}

// Past runs, newest first. `limit` = how many, `offset` = how many to skip.
export async function listRuns(limit = 50, offset = 0): Promise<PipelineRun[]> {
  const path = '/api/ingestion/runs?limit=' + limit + '&offset=' + offset
  const response = await authorizedFetch(path, 'GET')
  if (!response.ok) {
    throw new Error('Could not load the run history.')
  }
  return await response.json()
}

// One data source, and whether the server has a setting for it.
export type Source = {
  name: string // "pos_csv", "feedback_csv", "orders_api" or "inventory_db"
  type: string
  description: string
  configured: boolean
  pending_uploads: number | null
  enabled: boolean // the admin's on/off switch: runs skip a source that is off (US-04)
  address: string | null // an address an admin set here; null = the server's own setting
  address_editable: boolean // true only if this server allows changing the address
  updated_by: string | null // email of the admin who last changed it
  updated_at: string | null // when they did
}

// The inventory database address an admin can set. No password: it stays on the server.
export type InventoryAddress = {
  host: string
  port: number
  database: string
  user: string
}

// The four data sources the next run reads.
export async function listSources(): Promise<Source[]> {
  const response = await authorizedFetch('/api/ingestion/sources', 'GET')
  if (!response.ok) {
    throw new Error('Could not load the sources.')
  }
  return await response.json()
}

// The four functions below each answer with the updated source,
// so the page can refresh just that row. A 400 comes with a message
// that is safe to show as is (for example why an address was refused).

// Turn a source on or off.
export async function setSourceEnabled(name: string, enabled: boolean): Promise<Source> {
  const body = JSON.stringify({ enabled: enabled })
  const response = await authorizedFetch('/api/ingestion/sources/' + name, 'PATCH', body, 'application/json')
  if (!response.ok) {
    throw new Error(await readErrorMessage(response, 'Could not change the source.'))
  }
  return await response.json()
}

// Point the online orders feed at another https address.
export async function setOrdersAddress(url: string): Promise<Source> {
  const body = JSON.stringify({ url: url })
  const response = await authorizedFetch('/api/ingestion/sources/orders_api/address', 'PUT', body, 'application/json')
  if (!response.ok) {
    throw new Error(await readErrorMessage(response, 'Could not save the address.'))
  }
  return await response.json()
}

// Point the inventory source at another database.
export async function setInventoryAddress(address: InventoryAddress): Promise<Source> {
  const body = JSON.stringify(address)
  const response = await authorizedFetch('/api/ingestion/sources/inventory_db/address', 'PUT', body, 'application/json')
  if (!response.ok) {
    throw new Error(await readErrorMessage(response, 'Could not save the address.'))
  }
  return await response.json()
}

// Forget the address set here and use the server's own setting again.
export async function clearSourceAddress(name: string): Promise<Source> {
  const response = await authorizedFetch('/api/ingestion/sources/' + name + '/address', 'DELETE')
  if (!response.ok) {
    throw new Error(await readErrorMessage(response, 'Could not go back to the server settings.'))
  }
  return await response.json()
}

// --- Metrics (for the Overview) ---

// The five metrics the backend can calculate.
export type MetricName =
  | 'daily-revenue'
  | 'top-products'
  | 'satisfaction'
  | 'inventory-turnover'
  | 'regional-comparison'

// Optional filters. Dates are "YYYY-MM-DD". Leave one out to not filter by it.
export type MetricFilters = {
  startDate?: string
  endDate?: string
  country?: string // "Ghana" or "Rwanda"
}

// Revenue per month for each region (only regional-comparison sends this).
export type MonthlyBreakdown = {
  labels: string[] // months, e.g. "2026-09"
  series: { name: string; values: (number | null)[] }[]
}

// Every metric answers in this same shape:
// labels + values for charts, summary for the figures, rows for tables.
export type MetricResult = {
  metric: string
  labels: string[]
  values: (number | null)[]
  rows: Record<string, string | number | null>[]
  summary: Record<string, string | number | null> | null
  monthly: MonthlyBreakdown | null
}

// Asks the backend for one metric, e.g. getMetric('top-products', { country: 'Ghana' }).
export async function getMetric(name: MetricName, filters: MetricFilters = {}): Promise<MetricResult> {
  // Turn the filters into "?start_date=...&country=..." (only the ones that are set).
  const params = new URLSearchParams()
  if (filters.startDate) {
    params.append('start_date', filters.startDate)
  }
  if (filters.endDate) {
    params.append('end_date', filters.endDate)
  }
  if (filters.country) {
    params.append('country', filters.country)
  }

  let path = '/api/metrics/' + name
  const query = params.toString()
  if (query !== '') {
    path = path + '?' + query
  }

  const response = await authorizedFetch(path, 'GET')
  if (!response.ok) {
    throw new Error(await readErrorMessage(response, 'Could not load the ' + name + ' figures.'))
  }
  return await response.json()
}

// The newest run, or null if there has never been one (for the failed-run banner).
export async function getLatestRun(): Promise<PipelineRun | null> {
  const response = await authorizedFetch('/api/ingestion/runs?limit=1', 'GET')
  if (!response.ok) {
    throw new Error('Could not load the latest run.')
  }
  const runs: PipelineRun[] = await response.json()
  return runs.length > 0 ? runs[0] : null
}

// --- Sales trace (US-14: the sales behind the revenue figures) ---

// One sale, and where it came from.
export type TracedSale = {
  record_id: string // the sale or order id in the source, e.g. "S000067"
  source: string // "pos_csv" or "orders_api"
  date: string // "2026-11-01"
  product: string
  region: string // e.g. "Rwanda-Kigali"
  country: string
  channel: string // e.g. "in_store"
  quantity: number
  unit_price: number
  amount: number
  run: { run_id: string; started_at: string; status: string } | null
  files: string[] // the uploaded files of that run; empty for the orders feed
}

// One page of sales. total_rows and total_amount count ALL pages, not just this one.
export type SalesTracePage = {
  total_rows: number
  total_amount: number
  limit: number
  offset: number
  items: TracedSale[]
}

// Asks for one page of the sales behind the figures, with the same filters as the Overview.
// `limit` = how many sales, `offset` = how many to skip (like the run history).
export async function getSalesTrace(filters: MetricFilters, limit: number, offset: number): Promise<SalesTracePage> {
  const params = new URLSearchParams()
  if (filters.startDate) {
    params.append('start_date', filters.startDate)
  }
  if (filters.endDate) {
    params.append('end_date', filters.endDate)
  }
  if (filters.country) {
    params.append('country', filters.country)
  }
  params.append('limit', String(limit))
  params.append('offset', String(offset))

  const response = await authorizedFetch('/api/metrics/trace/sales?' + params.toString(), 'GET')
  if (!response.ok) {
    throw new Error(await readErrorMessage(response, 'Could not load the sales.'))
  }
  return await response.json()
}

// --- Logout ---

// Tells the backend to end this session, then forgets the token.
// The token is removed even if the server can't be reached.
export async function logout(): Promise<void> {
  const token = getToken()
  if (token) {
    try {
      await fetch(API_URL + '/api/auth/logout', {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + token },
      })
    } catch {
      // Server unreachable: nothing more we can do, we still log out locally.
    }
  }
  // Wipe everything this tab kept: the tokens and the remembered page choices
  // (filters, file type, last upload, last run), so the next person starts fresh.
  sessionStorage.clear()
}
