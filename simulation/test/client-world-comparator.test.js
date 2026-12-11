import assert from 'node:assert/strict';
import test from 'node:test';
import { CLIENT_WORLD_COMPARISON_RULES } from '../src/config.js';
import { compareClientWorld } from
    '../src/simulation/ClientWorldComparator.js';

function entity(id, kind, destroyed = false) {
    return { id, kind, destroyed, hp: destroyed ? 0 : 1, max_hp: 2 };
}

function body(id, x = 0, y = 0) {
    return { id, x, y, angle: 0 };
}

const initialState = {
    entities: [
        entity('footballer:1', 'character'),
        entity('footballer:2', 'character'),
        entity('footballer:3', 'character'),
        entity('object:1', 'destructible'),
        entity('object:2', 'destructible'),
        entity('object:3', 'destructible'),
        entity('object:4', 'destructible')
    ],
    bodies: [
        body('footballer:1:body'),
        body('footballer:1:leftArm'),
        body('footballer:2:body'),
        body('footballer:3:body'),
        body('object:1'),
        body('object:2'),
        body('object:3'),
        body('object:4')
    ]
};

function clientWorld({
    destroyed = [],
    position = { x: 50, y: 0 }
} = {}) {
    const destroyedIds = new Set(destroyed);
    return {
        sequence: 1,
        entities: Object.fromEntries(initialState.entities.map(item => [
            item.id,
            { destroyed: destroyedIds.has(item.id), hp: 1 }
        ])),
        bodies: Object.fromEntries(initialState.bodies
            .filter(item => !destroyedIds.has(
                item.id.replace(/:(body|leftArm|rightArm)$/, '')
            ))
            .map(item => [item.id, {
                x: position.x,
                y: position.y,
                angle: 0
            }]))
    };
}

test('accepts the configured one-sided destruction differences', () => {
    const serverState = {
        entities: initialState.entities.map(item =>
            ['footballer:1', 'object:1'].includes(item.id)
                ? entity(item.id, item.kind, true)
                : item
        ),
        bodies: initialState.bodies
            .filter(item => !item.id.startsWith('footballer:1:') &&
                item.id !== 'object:1')
    };
    const result = compareClientWorld({
        clientWorld: clientWorld({
            destroyed: [
                'footballer:1',
                'footballer:2',
                'object:1',
                'object:2',
                'object:3',
                'object:4'
            ]
        }),
        initialState,
        serverState
    });

    assert.equal(result.within_rules, true);
    assert.equal(result.destruction.extra_footballers, 1);
    assert.equal(result.destruction.extra_objects, 3);
    assert.equal(result.positions.average_difference_px, 50);
    assert.equal(result.positions.max_difference_px, 50);
});

test('does not penalize additional server destruction', () => {
    const serverState = {
        entities: initialState.entities.map(item =>
            item.id.startsWith('footballer:')
                ? entity(item.id, item.kind, true)
                : item
        ),
        bodies: initialState.bodies.filter(
            item => !item.id.startsWith('footballer:')
        )
    };
    const result = compareClientWorld({
        clientWorld: clientWorld(),
        initialState,
        serverState
    });

    assert.equal(result.within_rules, true);
    assert.equal(result.destruction.extra_footballers, 0);
});

test('counts the goalkeeper as a footballer', () => {
    const goalkeeperState = {
        entities: [entity('goalkeeper', 'character')],
        bodies: [body('goalkeeper:body')]
    };
    const result = compareClientWorld({
        clientWorld: {
            sequence: 1,
            entities: {
                goalkeeper: { destroyed: true, hp: 0 }
            },
            bodies: {}
        },
        initialState: goalkeeperState,
        serverState: goalkeeperState
    });

    assert.equal(result.destruction.client_footballers, 1);
    assert.equal(result.destruction.server_footballers, 0);
    assert.equal(result.destruction.extra_footballers, 1);
    assert.equal(result.within_rules, true);
});

test('reports count, position and structure violations', () => {
    const world = clientWorld({
        destroyed: ['footballer:1', 'footballer:2'],
        position: { x: 250, y: 0 }
    });
    world.sequence = 2;
    world.bodies.unknown = { x: 0, y: 0, angle: 0 };
    const result = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState
    });

    assert.equal(result.within_rules, false);
    assert.deepEqual(result.reasons, [
        'invalid_structure',
        'too_many_extra_footballers',
        'position_difference_exceeded'
    ]);
    assert.deepEqual(result.structure_errors, ['unknown_body:unknown']);
    assert.equal(result.positions.average_difference_px, 250);
});

test('does not reject one outlier when the average stays within the limit', () => {
    const world = clientWorld({ position: { x: 0, y: 0 } });
    world.bodies['object:1'].x = 1_000;
    const result = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState
    });

    assert.equal(result.within_rules, true);
    assert.equal(result.positions.average_difference_px, 142.857);
    assert.equal(result.positions.max_difference_px, 1_000);
});

test('rejects forged destruction beyond every configured allowance', () => {
    const footballerWorld = clientWorld({
        destroyed: ['footballer:1', 'footballer:2']
    });
    footballerWorld.sequence = 2;
    const forgedFootballers = compareClientWorld({
        clientWorld: footballerWorld,
        initialState,
        serverState: initialState
    });
    const objectWorld = clientWorld({
        destroyed: ['object:1', 'object:2', 'object:3', 'object:4']
    });
    objectWorld.sequence = 2;
    const forgedObjects = compareClientWorld({
        clientWorld: objectWorld,
        initialState,
        serverState: initialState
    });

    assert.equal(forgedFootballers.within_rules, false);
    assert.deepEqual(forgedFootballers.reasons, [
        'too_many_extra_footballers'
    ]);
    assert.equal(forgedObjects.within_rules, false);
    assert.deepEqual(forgedObjects.reasons, [
        'too_many_extra_objects'
    ]);
});

test('rejects forged structure and excessive average movement', () => {
    const world = clientWorld({ position: { x: 201, y: 0 } });
    world.sequence = 2;
    world.entities['footballer:forged'] = { destroyed: true, hp: 0 };
    const result = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState
    });

    assert.equal(result.within_rules, false);
    assert.deepEqual(result.reasons, [
        'invalid_structure',
        'position_difference_exceeded'
    ]);
});

test('accepts small footballer HP differences', () => {
    const world = clientWorld();
    for (const id of [
        'footballer:1',
        'footballer:2',
        'footballer:3'
    ]) {
        world.entities[id].hp = 0.7;
    }
    const result = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState
    });

    assert.equal(result.within_rules, true);
    assert.equal(result.footballer_health.average_extra_damage, 0.3);
    assert.equal(result.footballer_health.max_extra_damage, 0.3);
});

test('rejects forged average and single footballer HP damage', () => {
    const world = clientWorld();
    world.sequence = 2;
    world.entities['footballer:1'].hp = 0;
    world.entities['footballer:2'].hp = 0;
    const result = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState
    });

    assert.equal(result.within_rules, false);
    assert.deepEqual(result.reasons, [
        'average_footballer_hp_difference_exceeded',
        'single_footballer_hp_difference_exceeded'
    ]);
    assert.equal(result.footballer_health.average_extra_damage, 0.667);
    assert.equal(result.footballer_health.max_extra_damage, 1);
});

test('rejects one forged footballer HP value even with a safe average', () => {
    const world = clientWorld();
    world.sequence = 2;
    world.entities['footballer:1'].hp = 0.1;
    const result = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState
    });

    assert.equal(result.within_rules, false);
    assert.deepEqual(result.reasons, [
        'single_footballer_hp_difference_exceeded'
    ]);
    assert.equal(result.footballer_health.average_extra_damage, 0.3);
    assert.equal(result.footballer_health.max_extra_damage, 0.9);
});

test('allows a larger single footballer HP difference on the first shot', () => {
    const world = clientWorld();
    world.entities['footballer:1'].hp = 0;
    const firstShot = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState
    });

    world.sequence = 2;
    const laterShot = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState
    });

    assert.equal(firstShot.within_rules, true);
    assert.equal(
        firstShot.limits.single_extra_footballer_damage,
        CLIENT_WORLD_COMPARISON_RULES
            .maxFirstShotSingleExtraFootballerDamage
    );
    assert.equal(laterShot.within_rules, false);
    assert.deepEqual(laterShot.reasons, [
        'single_footballer_hp_difference_exceeded'
    ]);
    assert.equal(
        laterShot.limits.single_extra_footballer_damage,
        CLIENT_WORLD_COMPARISON_RULES.maxSingleExtraFootballerDamage
    );
});

test('uses independently configurable limits for the first shot', () => {
    const world = clientWorld({
        destroyed: ['footballer:1', 'footballer:2'],
        position: { x: 250, y: 0 }
    });
    const rules = {
        maxClientExtraDestroyedObjects: 0,
        maxClientExtraDefeatedFootballers: 0,
        maxAverageExtraFootballerDamage: 0,
        maxSingleExtraFootballerDamage: 0,
        maxAveragePositionDifferencePx: 100,
        maxFirstShotClientExtraDestroyedObjects: 3,
        maxFirstShotClientExtraDefeatedFootballers: 2,
        maxFirstShotAverageExtraFootballerDamage: 1,
        maxFirstShotSingleExtraFootballerDamage: 1,
        maxFirstShotAveragePositionDifferencePx: 300
    };

    const firstShot = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState,
        rules
    });
    world.sequence = 2;
    const laterShot = compareClientWorld({
        clientWorld: world,
        initialState,
        serverState: initialState,
        rules
    });

    assert.equal(firstShot.within_rules, true);
    assert.deepEqual(firstShot.limits, {
        extra_footballers: 2,
        extra_objects: 3,
        average_extra_footballer_damage: 1,
        single_extra_footballer_damage: 1,
        average_position_difference_px: 300
    });
    assert.equal(laterShot.within_rules, false);
    assert.deepEqual(laterShot.reasons, [
        'too_many_extra_footballers',
        'position_difference_exceeded'
    ]);
});
