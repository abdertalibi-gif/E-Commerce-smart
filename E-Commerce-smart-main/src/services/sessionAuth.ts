// In-memory store only (never persisted to localStorage or sessionStorage)
let inMemoryScraperApiKey = '';

export function getInMemoryScraperApiKey(): string {
  return inMemoryScraperApiKey;
}

export function setInMemoryScraperApiKey(value: string): void {
  inMemoryScraperApiKey = value;
}
