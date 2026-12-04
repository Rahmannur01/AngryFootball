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

export const WORLD_LIMITS = Object.freeze({
    maxBodies: 200,
    maxCoordinate: 100_000,
    maxDimension: 100_000,
    maxSpeed: 1_000
});
