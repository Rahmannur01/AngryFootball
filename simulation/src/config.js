export const DEFAULT_HOST = '0.0.0.0';
export const DEFAULT_PORT = 3000;
export const MAX_REQUEST_BYTES = 2 * 1024 * 1024;
export const DEFAULT_SIMULATION_WORKERS = 2;
export const MAX_SIMULATION_WORKERS = 2;

export const SIMULATION_DEFAULTS = Object.freeze({
    stepMs: 1000 / 60,
    maxTicks: 1200,
    settleDurationMs: 500,
    speedThreshold: 0.05,
    angularSpeedThreshold: 0.01,
    positionIterations: 10,
    velocityIterations: 8,
    constraintIterations: 2,
    enableSleeping: true
});

// The browser keeps the first shot locked while the freshly-created defense
// falls into place. The headless simulator advances the same number of fixed
// Matter ticks without waiting in real time.
export const PRE_SHOT_PREPARATION = Object.freeze({
    maxDurationMs: 1_000,
    settleDurationMs: 500
});

export const WORLD_LIMITS = Object.freeze({
    maxBodies: 200,
    maxCoordinate: 100_000,
    maxDimension: 100_000,
    maxSpeed: 1_000
});

// Rules for comparing a client result with the independently simulated
// server result. Destruction limits are intentionally one-sided: only
// additional destruction claimed by the client counts as a discrepancy.
export const CLIENT_WORLD_COMPARISON_RULES = Object.freeze({
    maxClientExtraDestroyedObjects: 3,
    maxClientExtraDefeatedFootballers: 1,
    maxAverageExtraFootballerDamage: 0.45,
    maxSingleExtraFootballerDamage: 0.85,
    maxFirstShotSingleExtraFootballerDamage: 1.25,
    maxAveragePositionDifferencePx: 200
});

export const INITIAL_WORLD_SYNC_RULES = Object.freeze({
    maxPositionDifferencePx: 3,
    maxAngleDifferenceRad: 0.1
});
