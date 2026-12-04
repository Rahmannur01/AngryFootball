import assert from 'node:assert/strict';
import test from 'node:test';
import { SimulationService } from '../src/simulation/SimulationService.js';

function goalRequest() {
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

function completeDefense() {
    return {
        bus_id: 1,
        players: Array.from({ length: 10 }, (_, index) => ({
            footballer_id: index + 1,
            character_type_id: index % 7 + 1,
            slot_id: index + 1
        }))
    };
}

test('simulates one shot and records a complete goal-line crossing', () => {
    const result = new SimulationService().simulateShot(goalRequest());

    assert.equal(result.status, 'settled');
    assert.equal(result.result.goal_scored, true);
    assert.equal(result.result.objects_remaining, 0);
    assert.equal(result.result.footballers_remaining, 0);
    assert.equal(result.events.filter((event) => event.type === 'goal').length, 1);
    assert.equal(result.state.entities.ball.destroyed, false);
});

test('the same input produces the same result', () => {
    const service = new SimulationService();
    assert.deepEqual(service.simulateShot(goalRequest()), service.simulateShot(goalRequest()));
});

test('damage starts only after the first non-sensor ball contact', () => {
    const service = new SimulationService();
    const request = {
        world: {
            gravity: { x: 0, y: 0, scale: 0.001 },
            bodies: [
                {
                    id: 'player',
                    kind: 'character',
                    x: 100,
                    y: 0,
                    shape: { type: 'circle', radius: 10 },
                    health: { max: 0.01, current: 0.01 },
                    velocity: { x: 5, y: 0 }
                },
                {
                    id: 'wall',
                    kind: 'environment',
                    x: 115,
                    y: 0,
                    shape: { type: 'circle', radius: 10 },
                    physics: { isStatic: true }
                }
            ],
            ball: {
                id: 'ball',
                x: -1_000,
                y: -1_000,
                radius: 5,
                maxSpeed: 1
            },
            goal: null
        },
        shot: { angle: Math.PI, power: 1 },
        options: { maxTicks: 5, settleDurationMs: 0 }
    };

    const beforeBallContact = service.simulateShot(request);
    assert.equal(beforeBallContact.result.footballers_remaining, 1);
    assert.equal(beforeBallContact.events.length, 0);

    request.world.bodies = [
        {
            id: 'player',
            kind: 'character',
            x: 20,
            y: 0,
            shape: { type: 'circle', radius: 5 },
            health: { max: 0.01, current: 0.01 }
        }
    ];
    request.world.ball = {
        id: 'ball',
        x: 0,
        y: 0,
        radius: 5,
        maxSpeed: 10
    };
    request.shot.angle = 0;

    const afterBallContact = service.simulateShot(request);
    assert.equal(afterBallContact.result.footballers_remaining, 0);
    assert.ok(afterBallContact.events.some(
        (event) => event.type === 'character_defeated'
    ));
});

test('replays boost and bomb shot abilities', () => {
    const service = new SimulationService();
    const boostRequest = goalRequest();
    boostRequest.shot.type = 'boost';
    const boost = service.simulateShot(boostRequest);
    assert.ok(boost.events.some(
        (event) => event.type === 'ability_activated' &&
            event.ability === 'boost' && event.tick === 0
    ));

    const bombRequest = goalRequest();
    bombRequest.world.goal = null;
    bombRequest.world.bodies = [
        {
            id: 'box',
            kind: 'environment',
            x: 50,
            y: 0,
            shape: { type: 'circle', radius: 5 }
        }
    ];
    bombRequest.shot.type = 'bomb';
    bombRequest.shot.ability_activation_ms = 0;
    bombRequest.options.maxTicks = 2;
    bombRequest.options.settleDurationMs = 0;

    const bomb = service.simulateShot(bombRequest);
    assert.ok(bomb.events.some(
        (event) => event.type === 'ability_activated' &&
            event.ability === 'bomb' && event.tick === 1
    ));
    assert.ok(bomb.state.bodies.box.velocity.x > 0);
});

test('requires an activation time only for bomb shots', () => {
    const service = new SimulationService();
    const missingBombTime = goalRequest();
    missingBombTime.shot.type = 'bomb';
    assert.throws(
        () => service.simulateShot(missingBombTime),
        /ability_activation_ms: is required/
    );

    const unexpectedNormalTime = goalRequest();
    unexpectedNormalTime.shot.ability_activation_ms = 100;
    assert.throws(
        () => service.simulateShot(unexpectedNormalTime),
        /ability_activation_ms: is only allowed/
    );
});

test('rejects duplicate entity identifiers', () => {
    const request = goalRequest();
    request.world.bodies.push({
        id: 'ball',
        kind: 'environment',
        x: 20,
        y: 20,
        shape: { type: 'circle', radius: 5 }
    });

    assert.throws(
        () => new SimulationService().simulateShot(request),
        /contains duplicate id ball/
    );
});

test('builds the first world from a defense and reuses its compact snapshot', () => {
    const service = new SimulationService();
    const defense = completeDefense();
    const first = service.simulateShot({
        sequence: 1,
        source: { type: 'defense', defense },
        shot: { angle: -0.5, power: 0.8 },
        options: { maxTicks: 30 }
    });

    assert.equal(first.sequence, 1);
    assert.equal(first.initial_result.goal_scored, false);
    assert.equal(first.initial_result.footballers_remaining, 10);
    assert.ok(first.initial_result.objects_remaining > 0);
    assert.equal(first.world_snapshot.schema_version, 2);
    assert.equal(first.world_snapshot.sequence, 1);
    assert.deepEqual(first.world_snapshot.defense, defense);
    assert.equal(first.world_snapshot.world, undefined);
    assert.equal(first.world_snapshot.state.bodies.ball, undefined);
    assert.ok(Object.keys(first.world_snapshot.state.bodies).length > 30);
    assert.ok(JSON.stringify(first.world_snapshot).length < 15_000);

    const second = service.simulateShot({
        sequence: 2,
        source: {
            type: 'world_snapshot',
            world_snapshot: first.world_snapshot
        },
        shot: { angle: -0.4, power: 0.7 },
        options: { maxTicks: 30 }
    });

    assert.equal(second.sequence, 2);
    assert.equal(second.initial_result, null);
    assert.equal(second.world_snapshot.sequence, 2);
    assert.equal(second.world_snapshot.schema_version, 2);
    assert.equal(second.world_snapshot.world, undefined);
});

test('rejects a snapshot used with an out-of-order shot', () => {
    const service = new SimulationService();
    const first = service.simulateShot({
        sequence: 1,
        source: { type: 'defense', defense: completeDefense() },
        shot: { angle: -0.5, power: 0.8 },
        options: { maxTicks: 1 }
    });

    assert.throws(
        () => service.simulateShot({
            sequence: 3,
            source: {
                type: 'world_snapshot',
                world_snapshot: first.world_snapshot
            },
            shot: { angle: 0, power: 1 }
        }),
        /expected 2/
    );
});

test('rejects compact snapshots with missing or unknown body state', () => {
    const service = new SimulationService();
    const first = service.simulateShot({
        sequence: 1,
        source: { type: 'defense', defense: completeDefense() },
        shot: { angle: -0.5, power: 0.8 },
        options: { maxTicks: 1 }
    });
    const missing = structuredClone(first.world_snapshot);
    delete missing.state.bodies[Object.keys(missing.state.bodies)[0]];
    const unknown = structuredClone(first.world_snapshot);
    unknown.state.bodies.unknown = {
        x: 0,
        y: 0,
        angle: 0,
        velocity: { x: 0, y: 0 },
        angular_velocity: 0,
        is_sleeping: false
    };

    for (const snapshot of [missing, unknown]) {
        assert.throws(
            () => service.simulateShot({
                sequence: 2,
                source: { type: 'world_snapshot', world_snapshot: snapshot },
                shot: { angle: -0.4, power: 0.7 },
                options: { maxTicks: 1 }
            }),
            /body state|unknown dynamic body/
        );
    }
});

test('preserves destroyed entity tombstones through later shots', () => {
    const service = new SimulationService();
    const first = service.simulateShot({
        sequence: 1,
        source: { type: 'defense', defense: completeDefense() },
        shot: { angle: -0.5, power: 0.8 },
        options: { maxTicks: 1 }
    });
    const destroyedEntityId = 'bus:Bus_constructor_1:Obstacle_2';
    first.world_snapshot.state.entities[destroyedEntityId] = { destroyed: true };
    delete first.world_snapshot.state.bodies[destroyedEntityId];

    const second = service.simulateShot({
        sequence: 2,
        source: { type: 'world_snapshot', world_snapshot: first.world_snapshot },
        shot: { angle: -0.4, power: 0.7 },
        options: { maxTicks: 1 }
    });
    assert.deepEqual(
        second.world_snapshot.state.entities[destroyedEntityId],
        { destroyed: true }
    );

    const third = service.simulateShot({
        sequence: 3,
        source: { type: 'world_snapshot', world_snapshot: second.world_snapshot },
        shot: { angle: -0.3, power: 0.6 },
        options: { maxTicks: 1 }
    });
    assert.deepEqual(
        third.world_snapshot.state.entities[destroyedEntityId],
        { destroyed: true }
    );
});

