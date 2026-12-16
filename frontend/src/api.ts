// One place for talking to the backend.

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const TOKEN_KEY = 'access_token'

// --- Token storage (cleared when the browser tab closes) ---

export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY)
}

export function saveToken(token: string): void {
  sessionStorage.setItem(TOKEN_KEY, token)
}

export function clearToken(): void {
  sessionStorage.removeItem(TOKEN_KEY)
}

// --- Login ---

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
    throw new Error('Incorrect email or password')
  }
  if (response.status === 429) {
    throw new Error('Too many attempts. Please wait a minute and try again.')
  }
  if (!response.ok) {
    throw new Error('Login failed. Please try again.')
  }

  const data = await response.json()
  saveToken(data.access_token)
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
  const response = await fetch(API_URL + '/api/auth/me', {
    headers: { Authorization: 'Bearer ' + getToken() },
  })

  if (response.status === 401) {
    clearToken()
    throw new SessionExpiredError('Your session has expired. Please log in again.')
  }
  if (!response.ok) {
    throw new Error('Could not load your profile.')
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
  clearToken()
}
