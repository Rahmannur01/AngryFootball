import assert from 'node:assert/strict';
import test from 'node:test';
import { SimulationWorkerPool } from '../src/workers/SimulationWorkerPool.js';

function request() {
    return {
        world: {
            gravity: { x: 0, y: 0, scale: 0.001 },
            bodies: [],
            ball: {
                id: 'ball',
                x: 0,
                y: 0,
                radius: 5,
                maxSpeed: 10,
                physics: { frictionAir: 0.02, restitution: 0 }
            },
            goal: {
                lineX: 100,
                direction: 'right',
                sensor: { x: 110, y: 0, width: 30, height: 80 }
            }
        },
        shot: { angle: 0, power: 1 },
        options: { maxTicks: 1_000, settleDurationMs: 100 }
    };
}

test('runs two simulations and queues the third one', async (context) => {
    const pool = new SimulationWorkerPool({ size: 2 });
    context.after(() => pool.close());

    const jobs = [
        pool.simulateShot(request()),
        pool.simulateShot(request()),
        pool.simulateShot(request())
    ];

    assert.deepEqual(pool.getStats(), {
        workers: 2,
        busy_workers: 2,
        queued_jobs: 1
    });

    const results = await Promise.all(jobs);
    assert.equal(results.length, 3);
    assert.ok(results.every((result) => result.result.goal_scored));
    assert.deepEqual(pool.getStats(), {
        workers: 2,
        busy_workers: 0,
        queued_jobs: 0
    });
});

test('preserves validation errors across the worker boundary', async (context) => {
    const pool = new SimulationWorkerPool({ size: 1 });
    context.after(() => pool.close());

    await assert.rejects(
        pool.simulateShot({}),
        (error) => error.code === 'invalid_simulation_request' && error.status === 422
    );
});

test('does not allow more than two simulation workers', () => {
    assert.throws(
        () => new SimulationWorkerPool({ size: 3 }),
        /between 1 and 2/
    );
});
