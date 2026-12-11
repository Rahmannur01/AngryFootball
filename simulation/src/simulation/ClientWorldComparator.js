import { CLIENT_WORLD_COMPARISON_RULES } from '../config.js';

function isFootballer(entity) {
    return entity.id === 'goalkeeper' ||
        entity.id.startsWith('footballer:');
}

function isObject(entity) {
    return entity.kind === 'destructible';
}

function entityIdForBody(bodyId, entityIds) {
    return entityIds.find(entityId =>
        bodyId === entityId || bodyId.startsWith(`${entityId}:`)
    ) ?? null;
}

function isRootBody(bodyId, entityId) {
    return bodyId === entityId || bodyId === `${entityId}:body`;
}

function countDestroyed(entities, isDestroyed, predicate) {
    let count = 0;
    for (const entity of entities) {
        if (predicate(entity) && isDestroyed(entity.id)) count += 1;
    }
    return count;
}

export function compareClientWorld({
    clientWorld,
    initialState,
    serverState,
    rules = CLIENT_WORLD_COMPARISON_RULES
}) {
    const initialEntities = initialState?.entities ?? [];
    const initialBodies = initialState?.bodies ?? [];
    const serverEntities = new Map(
        (serverState?.entities ?? []).map(entity => [entity.id, entity])
    );
    const serverBodies = new Map(
        (serverState?.bodies ?? []).map(body => [body.id, body])
    );
    const clientEntities = clientWorld?.entities ?? {};
    const clientBodies = clientWorld?.bodies ?? {};
    const initialEntityIds = initialEntities.map(entity => entity.id)
        .sort((left, right) => right.length - left.length);
    const knownEntityIds = new Set(initialEntityIds);
    const knownBodyIds = new Set(initialBodies.map(body => body.id));
    const structureErrors = [];

    for (const entityId of Object.keys(clientEntities)) {
        if (!knownEntityIds.has(entityId)) {
            structureErrors.push(`unknown_entity:${entityId}`);
        }
    }
    for (const bodyId of Object.keys(clientBodies)) {
        if (!knownBodyIds.has(bodyId)) {
            structureErrors.push(`unknown_body:${bodyId}`);
        }
    }

    const bodiesByEntity = new Map(initialEntityIds.map(id => [id, []]));
    for (const body of initialBodies) {
        if (body.id === 'ball') continue;
        const entityId = entityIdForBody(body.id, initialEntityIds);
        if (entityId) bodiesByEntity.get(entityId).push(body.id);
    }

    for (const entity of initialEntities) {
        const clientEntity = clientEntities[entity.id];
        const clientDestroyed = !clientEntity ||
            clientEntity.destroyed === true;
        for (const bodyId of bodiesByEntity.get(entity.id) ?? []) {
            const hasBody = Object.hasOwn(clientBodies, bodyId);
            if (clientDestroyed && hasBody) {
                structureErrors.push(`destroyed_entity_has_body:${bodyId}`);
            } else if (!clientDestroyed && !hasBody) {
                structureErrors.push(`missing_body:${bodyId}`);
            }
        }
    }
    for (const body of initialBodies) {
        if (body.id === 'ball') continue;
        const entityId = entityIdForBody(body.id, initialEntityIds);
        if (entityId) continue;
        if (!Object.hasOwn(clientBodies, body.id)) {
            structureErrors.push(`missing_body:${body.id}`);
        }
    }

    const clientDestroyed = entityId =>
        !clientEntities[entityId] ||
        clientEntities[entityId].destroyed === true;
    const serverDestroyed = entityId =>
        !serverEntities.has(entityId) ||
        serverEntities.get(entityId).destroyed === true;

    const clientFootballers = countDestroyed(
        initialEntities,
        clientDestroyed,
        isFootballer
    );
    const serverFootballers = countDestroyed(
        initialEntities,
        serverDestroyed,
        isFootballer
    );
    const clientObjects = countDestroyed(
        initialEntities,
        clientDestroyed,
        isObject
    );
    const serverObjects = countDestroyed(
        initialEntities,
        serverDestroyed,
        isObject
    );
    const extraFootballers = Math.max(
        0,
        clientFootballers - serverFootballers
    );
    const extraObjects = Math.max(0, clientObjects - serverObjects);
    const isFirstShot = clientWorld?.sequence === 1;
    const maxAllowedExtraFootballers = isFirstShot
        ? rules.maxFirstShotClientExtraDefeatedFootballers
        : rules.maxClientExtraDefeatedFootballers;
    const maxAllowedExtraObjects = isFirstShot
        ? rules.maxFirstShotClientExtraDestroyedObjects
        : rules.maxClientExtraDestroyedObjects;
    const maxAllowedAverageExtraFootballerDamage = isFirstShot
        ? rules.maxFirstShotAverageExtraFootballerDamage
        : rules.maxAverageExtraFootballerDamage;
    const maxAllowedAveragePositionDifferencePx = isFirstShot
        ? rules.maxFirstShotAveragePositionDifferencePx
        : rules.maxAveragePositionDifferencePx;

    let comparedFootballerHealth = 0;
    let totalExtraFootballerDamage = 0;
    let maxExtraFootballerDamage = 0;
    for (const entity of initialEntities) {
        if (!isFootballer(entity)) continue;
        const clientEntity = clientEntities[entity.id];
        const serverEntity = serverEntities.get(entity.id);
        if (
            !clientEntity ||
            clientEntity.destroyed === true ||
            !serverEntity ||
            serverEntity.destroyed === true ||
            !Number.isFinite(clientEntity.hp) ||
            !Number.isFinite(serverEntity.hp)
        ) continue;

        const extraDamage = Math.max(
            0,
            serverEntity.hp - clientEntity.hp
        );
        comparedFootballerHealth += 1;
        totalExtraFootballerDamage += extraDamage;
        maxExtraFootballerDamage = Math.max(
            maxExtraFootballerDamage,
            extraDamage
        );
    }
    const averageExtraFootballerDamage = comparedFootballerHealth > 0
        ? totalExtraFootballerDamage / comparedFootballerHealth
        : 0;
    const maxAllowedSingleExtraFootballerDamage = isFirstShot
        ? rules.maxFirstShotSingleExtraFootballerDamage
        : rules.maxSingleExtraFootballerDamage;

    let comparedPositions = 0;
    let totalPositionDifferencePx = 0;
    let maxPositionDifferencePx = 0;
    for (const [bodyId, clientBody] of Object.entries(clientBodies)) {
        const serverBody = serverBodies.get(bodyId);
        if (!serverBody || bodyId === 'ball') continue;
        const entityId = entityIdForBody(bodyId, initialEntityIds);
        if (!entityId || !isRootBody(bodyId, entityId)) continue;

        const differencePx = Math.hypot(
            clientBody.x - serverBody.x,
            clientBody.y - serverBody.y
        );
        comparedPositions += 1;
        totalPositionDifferencePx += differencePx;
        maxPositionDifferencePx = Math.max(
            maxPositionDifferencePx,
            differencePx
        );
    }
    const averagePositionDifferencePx = comparedPositions > 0
        ? totalPositionDifferencePx / comparedPositions
        : 0;

    const reasons = [];
    if (structureErrors.length > 0) reasons.push('invalid_structure');
    if (extraFootballers > maxAllowedExtraFootballers) {
        reasons.push('too_many_extra_footballers');
    }
    if (extraObjects > maxAllowedExtraObjects) {
        reasons.push('too_many_extra_objects');
    }
    if (
        averageExtraFootballerDamage >
            maxAllowedAverageExtraFootballerDamage
    ) {
        reasons.push('average_footballer_hp_difference_exceeded');
    }
    if (
        maxExtraFootballerDamage >
            maxAllowedSingleExtraFootballerDamage
    ) {
        reasons.push('single_footballer_hp_difference_exceeded');
    }
    if (
        averagePositionDifferencePx >
            maxAllowedAveragePositionDifferencePx
    ) {
        reasons.push('position_difference_exceeded');
    }

    return {
        within_rules: reasons.length === 0,
        reasons,
        limits: {
            extra_footballers:
                maxAllowedExtraFootballers,
            extra_objects: maxAllowedExtraObjects,
            average_extra_footballer_damage:
                maxAllowedAverageExtraFootballerDamage,
            single_extra_footballer_damage:
                maxAllowedSingleExtraFootballerDamage,
            average_position_difference_px:
                maxAllowedAveragePositionDifferencePx
        },
        destruction: {
            client_footballers: clientFootballers,
            server_footballers: serverFootballers,
            extra_footballers: extraFootballers,
            client_objects: clientObjects,
            server_objects: serverObjects,
            extra_objects: extraObjects
        },
        footballer_health: {
            compared: comparedFootballerHealth,
            average_extra_damage:
                Number(averageExtraFootballerDamage.toFixed(3)),
            max_extra_damage:
                Number(maxExtraFootballerDamage.toFixed(3))
        },
        positions: {
            compared: comparedPositions,
            average_difference_px:
                Number(averagePositionDifferencePx.toFixed(3)),
            max_difference_px: Number(maxPositionDifferencePx.toFixed(3))
        },
        structure_errors: structureErrors
    };
}

export function createClientSnapshotState({
    clientWorld,
    initialState,
    previouslyDestroyedEntityIds = []
}) {
    const entities = Object.fromEntries(
        previouslyDestroyedEntityIds.map(entityId => [
            entityId,
            { destroyed: true }
        ])
    );
    for (const entity of initialState.entities ?? []) {
        const clientEntity = clientWorld.entities[entity.id];
        entities[entity.id] = !clientEntity || clientEntity.destroyed === true
            ? { destroyed: true }
            : { hp: clientEntity.hp };
    }

    const bodies = {};
    for (const [bodyId, body] of Object.entries(clientWorld.bodies)) {
        if (bodyId === 'ball') continue;
        bodies[bodyId] = {
            x: body.x,
            y: body.y,
            angle: body.angle,
            velocity: { x: 0, y: 0 },
            angular_velocity: 0,
            is_sleeping: true
        };
    }

    return { entities, bodies };
}
