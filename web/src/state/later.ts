/**
 * Loads a part of the page that isn't needed at once. A phone that was just locked has no connection for a moment, so
 * this goes on trying until it is there.
 */
export async function later<T>(load: () => Promise<T>): Promise<T> {
  for (let wait = 1000; ; wait = Math.min(2 * wait, 15_000)) {
    try {
      return await load();
    } catch {
      await new Promise((done) => setTimeout(done, wait));
    }
  }
}
