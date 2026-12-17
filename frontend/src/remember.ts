// Small notes kept in this browser tab (sessionStorage), so a page refresh
// keeps what the user picked. They are wiped when the tab closes or on logout.

// Gives back the saved value, or the fallback if nothing was saved.
export function recall(key: string, fallback: string): string {
  const saved = sessionStorage.getItem(key)
  if (saved === null) {
    return fallback
  }
  return saved
}

// Saves a value under a name.
export function remember(key: string, value: string): void {
  sessionStorage.setItem(key, value)
}

// Removes a saved value.
export function forget(key: string): void {
  sessionStorage.removeItem(key)
}
