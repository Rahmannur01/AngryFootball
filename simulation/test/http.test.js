import assert from 'node:assert/strict';
import test from 'node:test';
import { once } from 'node:events';
import { createHttpServer } from '../src/http/createHttpServer.js';
import { SimulationService } from '../src/simulation/SimulationService.js';

test('health endpoint exposes the service state', async (context) => {
    const server = createHttpServer({ simulationService: new SimulationService() });
    server.listen(0, '127.0.0.1');
    await once(server, 'listening');
    context.after(() => server.close());

    const address = server.address();
    const response = await fetch(`http://127.0.0.1:${address.port}/health`);
    const body = await response.json();

    assert.equal(response.status, 200);
    assert.equal(body.status, 'ok');
    assert.equal(body.service, 'angry-football-simulation');
    assert.match(body.matter_version, /^0\.20\./);
});

test('invalid shot request returns a validation error', async (context) => {
    const server = createHttpServer({ simulationService: new SimulationService() });
    server.listen(0, '127.0.0.1');
    await once(server, 'listening');
    context.after(() => server.close());

    const address = server.address();
    const response = await fetch(`http://127.0.0.1:${address.port}/simulate/shot`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({})
    });
    const body = await response.json();

    assert.equal(response.status, 422);
    assert.equal(body.error.code, 'invalid_simulation_request');
});

test('successful simulations print one compact summary', async (context) => {
    const messages = [];
    const simulationService = {
        async simulateShot() {
            return {
                sequence: 3,
                status: 'settled',
                ticks: 292,
                simulated_ms: 4_866.667,
                result: {
                    goal_scored: false,
                    objects_remaining: 13,
                    footballers_remaining: 9
                }
            };
        }
    };
    const logger = {
        info: (message) => messages.push(message),
        error: () => { }
    };
    const server = createHttpServer({ simulationService, logger });
    server.listen(0, '127.0.0.1');
    await once(server, 'listening');
    context.after(() => server.close());

    const address = server.address();
    const response = await fetch(`http://127.0.0.1:${address.port}/simulate/shot`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
            sequence: 3,
            source: { type: 'world_snapshot' },
            shot: { angle: -0.6869, power: 0.9742 }
        })
    });

    assert.equal(response.status, 200);
    assert.equal(messages.length, 1);
    assert.match(messages[0], /^\[simulation\] shot=3 /);
    assert.match(messages[0], /source=world_snapshot/);
    assert.match(messages[0], /footballers=9/);
    assert.match(messages[0], /world_ms=4866\.667/);
    assert.match(messages[0], /processing_ms=\d+\.\d{3}$/);
});

