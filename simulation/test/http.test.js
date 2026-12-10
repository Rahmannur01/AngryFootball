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
                world_source: 'server',
                post_hit: true,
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
    assert.equal(
        messages[0],
        '[simulation] shot=3 diff=unavailable goal=false post_hit=true ' +
        'saved=server'
    );
});

test('world comparison is logged without changing the response', async (context) => {
    const messages = [];
    const simulatedResult = {
        sequence: 1,
        world_source: 'client',
        post_hit: false,
        preparation: {
            status: 'settled',
            ticks: 60,
            simulated_ms: 1_000
        },
        status: 'settled',
        ticks: 60,
        simulated_ms: 1_000,
        result: {
            goal_scored: false,
            objects_remaining: 0,
            footballers_remaining: 1
        },
        initial_comparison_state: {
            entities: [{
                id: 'footballer:1',
                kind: 'character',
                destroyed: false,
                hp: 2,
                max_hp: 2
            }],
            bodies: [{ id: 'footballer:1:body', x: 0, y: 0, angle: 0 }]
        },
        comparison_state: {
            entities: [{
                id: 'footballer:1',
                kind: 'character',
                destroyed: false,
                hp: 2,
                max_hp: 2
            }],
            bodies: [{ id: 'footballer:1:body', x: 0, y: 0, angle: 0 }]
        },
        events: [{
            tick: 12,
            type: 'damage',
            entity_id: 'footballer:1',
            source_entity_id: 'ball',
            impact_speed: 8.5,
            amount: 0.51,
            hp: 1.49
        }]
    };
    const server = createHttpServer({
        simulationService: {
            async simulateShot() {
                return simulatedResult;
            }
        },
        logger: {
            info: message => messages.push(message),
            error: () => { }
        }
    });
    server.listen(0, '127.0.0.1');
    await once(server, 'listening');
    context.after(() => server.close());

    const address = server.address();
    const response = await fetch(
        `http://127.0.0.1:${address.port}/simulate/shot`,
        {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({
                sequence: 1,
                source: { type: 'defense' },
                shot: { angle: -0.5, power: 1 },
                client_trace: {
                    sequence: 1,
                    preparation_ticks: 60,
                    preparation_status: 'settled',
                    events: [{
                        tick: 12,
                        entity_id: 'footballer:1',
                        source_id: 'ball',
                        impact_speed: 8.5,
                        damage: 0.51,
                        destroyed: false
                    }]
                },
                client_world: {
                    sequence: 1,
                    entities: {
                        'footballer:1': { destroyed: false, hp: 2 }
                    },
                    bodies: {
                        'footballer:1:body': { x: 0, y: 0, angle: 0 }
                    }
                }
            })
        }
    );

    assert.deepEqual(await response.json(), simulatedResult);
    assert.deepEqual(messages, [
        '[simulation] shot=1 diff_objects=0 diff_footballers=0 ' +
        'diff_hp_avg=0 diff_hp_max=0 ' +
        'diff_position_avg_px=0 structure_errors=0 goal=false ' +
        'post_hit=false saved=client event_trace=match ' +
        'client_events=1 server_events=1 client_preparation_ticks=60 ' +
        'client_preparation_status=settled server_preparation_ticks=60 ' +
        'server_preparation_status=settled'
    ]);
});

