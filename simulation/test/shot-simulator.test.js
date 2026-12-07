import assert from 'node:assert/strict';
import test from 'node:test';
import Matter from 'matter-js';
import { SimulationService } from '../src/simulation/SimulationService.js';
import { WorldFactory } from '../src/simulation/WorldFactory.js';
import { ShotRequestResolver } from '../src/validation/ShotRequestResolver.js';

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

test('keeps only compact client-world state in the resolved request', () => {
    const request = goalRequest();
    request.sequence = 1;
    request.client_world = {
        sequence: 1,
        entities: {
            'footballer:1': { destroyed: false, hp: 1.5 }
        },
        bodies: {
            'footballer:1:body': { x: 10, y: 20, angle: 0.25 }
        }
    };

    const resolved = new ShotRequestResolver().resolve(request);

    assert.deepEqual(resolved.clientWorld, {
        sequence: 1,
        entities: {
            'footballer:1': { destroyed: false, hp: 1.5 }
        },
        bodies: {
            'footballer:1:body': { x: 10, y: 20, angle: 0.25 }
        }
    });
});

test('selects the client or server world from comparison rules', () => {
    const acceptedRequest = goalRequest();
    acceptedRequest.sequence = 1;
    acceptedRequest.client_world = {
        sequence: 1,
        entities: {},
        bodies: {}
    };
    const accepted = new SimulationService().simulateShot(acceptedRequest);
    assert.equal(accepted.world_source, 'client');

    const rejectedRequest = goalRequest();
    rejectedRequest.sequence = 1;
    rejectedRequest.client_world = {
        sequence: 1,
        entities: {
            unknown: { destroyed: false, hp: 1 }
        },
        bodies: {}
    };
    const rejected = new SimulationService().simulateShot(rejectedRequest);
    assert.equal(rejected.world_source, 'server');
});

test('builds bodies and constraints in the same order as the browser', () => {
    const request = new ShotRequestResolver().resolve({
        sequence: 1,
        source: { type: 'defense', defense: completeDefense() },
        shot: { angle: -0.5, power: 0.8 }
    });
    const context = new WorldFactory().create(request.world);

    const firstRightArm = context.bodiesByExternalId.get(
        'footballer:1:rightArm'
    );
    const firstLeftShoulder = context.constraints.get(
        'footballer:1:leftArm:shoulder'
    );
    const secondBody = context.bodiesByExternalId.get('footballer:2:body');
    const goalFrame = context.bodiesByExternalId.get('goal:frame');
    const goalPostCollider = context.bodiesByExternalId.get(
        'goal:post-collider'
    );
    const goalkeeperBody = context.bodiesByExternalId.get('goalkeeper:body');

    assert.ok(firstRightArm.id < firstLeftShoulder.id);
    assert.ok(firstLeftShoulder.id < secondBody.id);
    assert.ok(goalFrame.id < goalPostCollider.id);
    assert.ok(goalPostCollider.id < context.goalSensor.id);
    assert.ok(context.goalSensor.id < context.ball.body.id);
    assert.ok(context.ball.body.id < goalkeeperBody.id);
    assert.equal(
        context.goalSensor.plugin.simulation.dealsImpactDamage,
        false
    );
    assert.equal(goalPostCollider.isStatic, true);
    assert.equal(goalPostCollider.isSensor, false);
    assert.equal(
        goalPostCollider.plugin.simulation.dealsImpactDamage,
        false
    );
});

test('joins the solid post collider to the remaining goal frame', () => {
    const request = new ShotRequestResolver().resolve({
        sequence: 1,
        source: { type: 'defense', defense: completeDefense() },
        shot: { angle: -0.5, power: 0.8 }
    });
    const context = new WorldFactory().create(request.world);
    const frame = context.bodiesByExternalId.get('goal:frame');
    const postCollider = context.bodiesByExternalId.get('goal:post-collider');
    const seamX = postCollider.bounds.max.x;
    const frameVerticesAtSeam = frame.vertices.filter(
        (vertex) => Math.abs(vertex.x - seamX) < 1e-6
    );
    const postVerticesAtSeam = postCollider.vertices.filter(
        (vertex) => Math.abs(vertex.x - seamX) < 1e-6
    );

    assert.equal(postCollider.isSensor, false);
    assert.equal(frameVerticesAtSeam.length, 2);
    assert.equal(postVerticesAtSeam.length, 2);
    const frameSeam = frameVerticesAtSeam.sort(
        (left, right) => left.y - right.y
    );
    const postSeam = postVerticesAtSeam.sort(
        (left, right) => left.y - right.y
    );
    frameSeam.forEach((vertex, index) => {
        assert.ok(Math.abs(vertex.x - postSeam[index].x) < 1e-9);
        assert.ok(Math.abs(vertex.y - postSeam[index].y) < 1e-9);
    });
});

test('creates Phaser-compatible world bounds and vertex bodies', () => {
    const request = new ShotRequestResolver().resolve({
        sequence: 1,
        source: { type: 'defense', defense: completeDefense() },
        shot: { angle: -0.5, power: 0.8 }
    });
    const context = new WorldFactory().create(request.world);
    const bounds = context.engine.world.bodies.slice(0, 4);

    assert.deepEqual(
        bounds.map((body) => ({
            x: body.position.x,
            y: body.position.y,
            width: body.bounds.max.x - body.bounds.min.x,
            height: body.bounds.max.y - body.bounds.min.y,
            frictionStatic: body.frictionStatic
        })),
        [
            { x: -32, y: 540, width: 64, height: 1208, frictionStatic: 0 },
            { x: 2532, y: 540, width: 64, height: 1208, frictionStatic: 0 },
            { x: 1250, y: -32, width: 2500, height: 64, frictionStatic: 0 },
            { x: 1250, y: 1112, width: 2500, height: 64, frictionStatic: 0 }
        ]
    );

    for (const id of [
        'goal:frame',
        'footballer:1:body',
        'goalkeeper:body'
    ]) {
        const body = context.bodiesByExternalId.get(id);
        assert.ok(body.parts.length > 1);
        assert.equal(
            body.parts.some((part) =>
                part.vertices.some((vertex) => vertex.isInternal === true)),
            false
        );
    }

    const expectedBall = Matter.Bodies.circle(350, 900, 51, {
        friction: 0.1,
        frictionStatic: 0.5,
        restitution: 0.7,
        density: 0.001,
        frictionAir: 0.01
    });
    Matter.Body.scale(expectedBall, 1, 1);
    Matter.Body.scale(expectedBall, 0.65, 1);
    Matter.Body.scale(expectedBall, 1 / 0.65, 1);
    Matter.Body.scale(expectedBall, 0.65, 0.65);

    assert.equal(context.ball.body.circleRadius, expectedBall.circleRadius);
    assert.equal(context.ball.body.area, expectedBall.area);
    assert.equal(context.ball.body.mass, expectedBall.mass);
    assert.equal(context.ball.body.inertia, expectedBall.inertia);
    assert.deepEqual(
        context.ball.body.vertices.map(({ x, y }) => ({ x, y })),
        expectedBall.vertices.map(({ x, y }) => ({ x, y }))
    );
});

test('simulates one shot and records a complete goal-line crossing', () => {
    const result = new SimulationService().simulateShot(goalRequest());

    assert.equal(result.status, 'settled');
    assert.equal(result.post_hit, false);
    assert.equal(result.result.goal_scored, true);
    assert.equal(result.result.objects_remaining, 0);
    assert.equal(result.result.footballers_remaining, 0);
    assert.equal(result.events.filter((event) => event.type === 'goal').length, 1);
    assert.equal(result.state.entities.ball.destroyed, false);
});

test('records one post hit when the ball touches the post collider', () => {
    const request = goalRequest();
    request.world.bodies.push({
        id: 'goal:post-collider',
        entityId: 'goal:post-collider',
        kind: 'environment',
        tag: 'goal_post_collider',
        x: 40,
        y: 0,
        shape: { type: 'rectangle', width: 5, height: 80 },
        physics: { isStatic: true, isSensor: false },
        affectsSettlement: false,
        dealsImpactDamage: false,
        countsAsObject: false,
        countsAsFootballer: false
    });

    const result = new SimulationService().simulateShot(request);

    assert.equal(result.post_hit, true);
    assert.equal(
        result.events.filter((event) => event.type === 'post_hit').length,
        1
    );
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
    const damageEvent = afterBallContact.events.find(
        (event) => event.type === 'damage'
    );
    assert.equal(damageEvent.entity_id, 'player');
    assert.equal(damageEvent.entity_kind, 'character');
    assert.equal(damageEvent.source_entity_id, 'ball');
    assert.equal(damageEvent.source_kind, 'ball');
    assert.equal(damageEvent.hp_before, 0.01);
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

test('activates a bomb on the requested physics tick', () => {
    const request = goalRequest();
    request.world.goal = null;
    request.shot.type = 'bomb';
    request.shot.ability_activation_ms = 70 * (1000 / 60);
    request.options.maxTicks = 70;
    request.options.settleDurationMs = 0;

    const result = new SimulationService().simulateShot(request);
    const activation = result.events.find(
        (event) => event.type === 'ability_activated'
    );

    assert.equal(activation?.ability, 'bomb');
    assert.equal(activation?.tick, 70);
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
    assert.ok(first.preparation.ticks > 0);
    assert.ok(first.preparation.ticks <= 60);
    assert.ok(['settled', 'max_ticks'].includes(first.preparation.status));
    assert.ok(first.initial_result.objects_remaining > 0);
    assert.equal(first.world_snapshot.schema_version, 2);
    assert.equal(first.world_snapshot.sequence, 1);
    assert.deepEqual(first.world_snapshot.defense, defense);
    assert.equal(first.world_snapshot.world, undefined);
    assert.equal(first.world_snapshot.state.bodies.ball, undefined);
    assert.ok(Object.keys(first.world_snapshot.state.bodies).length > 30);
    Object.values(first.world_snapshot.state.bodies).forEach((body) => {
        assert.equal(body.is_sleeping, true);
        assert.deepEqual(body.velocity, { x: 0, y: 0 });
        assert.equal(body.angular_velocity, 0);
    });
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
    assert.ok(second.preparation.ticks > 0);
    assert.ok(second.preparation.ticks <= 60);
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

