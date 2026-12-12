export const FPS = 24;
export const FRAME_COUNT = 240;
export function assertFrame(frame) {
  if (!Number.isInteger(frame) || frame < 0 || frame >= FRAME_COUNT) throw new RangeError('Frame must be 0..239');
  return frame;
}
/** Wall time drives the player only; the engine receives an absolute frame. */
export function frameForElapsed(startFrame, elapsedMs) {
  assertFrame(startFrame);
  if (typeof elapsedMs !== 'number' || !Number.isFinite(elapsedMs) || elapsedMs < 0) throw new RangeError('Invalid elapsed time');
  return Math.min(FRAME_COUNT - 1, startFrame + Math.floor(elapsedMs * FPS / 1000));
}
export function shotForFrame(frame) { assertFrame(frame); return frame < 72 ? 0 : frame < 168 ? 1 : 2; }
