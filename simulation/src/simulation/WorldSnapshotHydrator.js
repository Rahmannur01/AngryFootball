import { ValidationError } from '../errors.js';
import { initialHealthFor } from './HealthSystem.js';

const MAX_COORDINATE = 100_000;
const MAX_SPEED = 1_000;

function requireObject(value, path) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) {
        throw new ValidationError(`${path}: must be an object`);
    }
    return value;
}

function finite(value, path, min, max) {
    if (!Number.isFinite(value) || value < min || value > max) {
        throw new ValidationError(`${path}: must be a finite number between ${min} and ${max}`);
    }
    return value;
}

function boolean(value, path) {
    if (typeof value !== 'boolean') {
        throw new ValidationError(`${path}: must be a boolean`);
    }
    return value;
}

function clone(value) {
    return structuredClone(value);
}

function applyBodyState(body, state, path) {
    body.x = finite(state.x, `${path}.x`, -MAX_COORDINATE, MAX_COORDINATE);
    body.y = finite(state.y, `${path}.y`, -MAX_COORDINATE, MAX_COORDINATE);
    body.angle = finite(state.angle, `${path}.angle`, -MAX_COORDINATE, MAX_COORDINATE);
    const velocity = requireObject(state.velocity, `${path}.velocity`);
    body.velocity = {
        x: finite(velocity.x, `${path}.velocity.x`, -MAX_SPEED, MAX_SPEED),
        y: finite(velocity.y, `${path}.velocity.y`, -MAX_SPEED, MAX_SPEED)
    };
    body.angularVelocity = finite(
        state.angular_velocity,
        `${path}.angular_velocity`,
        -MAX_SPEED,
        MAX_SPEED
    );
    body.isSleeping = boolean(state.is_sleeping, `${path}.is_sleeping`);
}

export class WorldSnapshotHydrator {
    hydrate({ snapshot, nextSequence, defense, baseWorld }) {
        requireObject(snapshot, 'source.world_snapshot');
        if (snapshot.schema_version !== 2) {
            throw new ValidationError('source.world_snapshot.schema_version: unsupported version');
        }
        if (snapshot.rules_version !== baseWorld.rulesVersion) {
            throw new ValidationError(
                `source.world_snapshot.rules_version: expected ${baseWorld.rulesVersion}`
            );
        }
        if (!Number.isInteger(snapshot.sequence) || snapshot.sequence < 1 || snapshot.sequence > 9) {
            throw new ValidationError('source.world_snapshot.sequence: must be an integer between 1 and 9');
        }
        if (nextSequence !== snapshot.sequence + 1) {
            throw new ValidationError(
                `sequence: expected ${snapshot.sequence + 1} after the supplied world snapshot`
            );
        }

        const state = requireObject(snapshot.state, 'source.world_snapshot.state');
        const entityStates = requireObject(state.entities, 'source.world_snapshot.state.entities');
        const bodyStates = requireObject(state.bodies, 'source.world_snapshot.state.bodies');
        const world = clone(baseWorld.world);
        const knownEntityIds = new Set(world.bodies.map((body) => body.entityId ?? body.id));
        const healthEntityIds = new Set(
            world.bodies
                .filter((body) => initialHealthFor(body))
                .map((body) => body.entityId ?? body.id)
        );
        const bodyEntityIds = new Map(
            world.bodies.map((body) => [body.id, body.entityId ?? body.id])
        );
        const knownDynamicBodyIds = new Set(
            world.bodies
                .filter((body) => body.physics?.isStatic !== true && body.physics?.isSensor !== true)
                .map((body) => body.id)
        );
        const destroyedEntityIds = new Set();

        for (const [entityId, rawState] of Object.entries(entityStates)) {
            const path = `source.world_snapshot.state.entities.${entityId}`;
            if (!knownEntityIds.has(entityId)) {
                throw new ValidationError(`${path}: references an unknown entity`);
            }
            const entityState = requireObject(rawState, path);
            if (entityState.destroyed !== undefined) {
                if (!boolean(entityState.destroyed, `${path}.destroyed`)) {
                    throw new ValidationError(`${path}.destroyed: only true may be stored`);
                }
                if (!healthEntityIds.has(entityId)) {
                    throw new ValidationError(`${path}.destroyed: entity cannot be destroyed`);
                }
                destroyedEntityIds.add(entityId);
            }
            if (entityState.hp !== undefined) {
                if (!healthEntityIds.has(entityId)) {
                    throw new ValidationError(`${path}.hp: entity has no health`);
                }
                finite(entityState.hp, `${path}.hp`, 0, 1_000_000);
            }
            if (entityState.destroyed !== true && entityState.hp === undefined) {
                throw new ValidationError(`${path}: must contain hp or destroyed`);
            }
        }

        for (const [bodyId, rawState] of Object.entries(bodyStates)) {
            const path = `source.world_snapshot.state.bodies.${bodyId}`;
            if (!knownDynamicBodyIds.has(bodyId)) {
                throw new ValidationError(`${path}: references an unknown dynamic body`);
            }
            if (destroyedEntityIds.has(bodyEntityIds.get(bodyId))) {
                throw new ValidationError(`${path}: belongs to a destroyed entity`);
            }
            requireObject(rawState, path);
        }

        const survivingBodyIds = new Set();
        world.bodies = world.bodies.flatMap((body) => {
            const entityId = body.entityId ?? body.id;
            if (destroyedEntityIds.has(entityId)) return [];

            const entityState = entityStates[entityId];
            const initialHealth = initialHealthFor(body);
            if (entityState?.hp !== undefined && initialHealth) {
                body.health = initialHealth;
                body.health.current = finite(
                    entityState.hp,
                    `source.world_snapshot.state.entities.${entityId}.hp`,
                    0,
                    body.health.max
                );
            }

            const bodyState = bodyStates[body.id];
            if (bodyState) {
                applyBodyState(
                    body,
                    bodyState,
                    `source.world_snapshot.state.bodies.${body.id}`
                );
            } else if (knownDynamicBodyIds.has(body.id)) {
                throw new ValidationError(
                    `source.world_snapshot.state.bodies.${body.id}: missing dynamic body state`
                );
            }
            survivingBodyIds.add(body.id);
            return [body];
        });

        world.constraints = world.constraints.filter((constraint) =>
            survivingBodyIds.has(constraint.bodyA) && survivingBodyIds.has(constraint.bodyB));

        return {
            world,
            rulesVersion: baseWorld.rulesVersion,
            defense,
            destroyedEntityIds: [...destroyedEntityIds]
        };
    }
}
