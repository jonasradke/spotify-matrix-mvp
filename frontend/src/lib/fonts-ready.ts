/**
 * Resolves once the UI font (Inter) is loaded, or after ``ms`` at the latest.
 * The app draws only then: text drawn first in a fallback font and then in Inter
 * changes width, and everything beside it would jump.
 */
export function fontsReady(ms = 1500): Promise<void> {
  if (!("fonts" in document)) return Promise.resolve();
  const load = Promise.all([
    document.fonts.load('400 14px "Inter Variable"'),
    document.fonts.load('600 14px "Inter Variable"'),
  ]).then(() => undefined);
  return Promise.race([
    load,
    new Promise<void>((r) => setTimeout(r, ms)),
  ]).catch(() => undefined);
}
