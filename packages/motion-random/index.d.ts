/** Ordered three-axis values. Acceleration includes gravity and uses m/s². Rotation uses deg/s. */
export type MotionVector = readonly [number, number, number];

export interface MotionSample {
  readonly tMs?: number;
  readonly acceleration?: MotionVector | null;
  readonly rotationRate?: MotionVector | null;
}

export interface BrowserMotionTrace {
  readonly source: 'browser-devicemotion';
  readonly rotationComponents: readonly ['alpha', 'beta', 'gamma'];
  readonly captureDurationMs: number;
  readonly eventCount: number;
  readonly samples: readonly (MotionSample & { readonly tMs: number })[];
}

export function encodeMotion(samples: readonly MotionSample[]): Uint8Array;
export function generateToken(): string;
export function generateMotionBoundToken(samples: readonly MotionSample[]): Promise<string>;
export function captureBrowserMotion(options?: {
  readonly durationMs?: number;
  readonly signal?: AbortSignal;
}): Promise<BrowserMotionTrace>;
