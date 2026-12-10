import { ValidationError } from '../errors.js';
import { WORLD_LIMITS } from '../config.js';
import { DefenseWorldBuilder } from '../game/DefenseWorldBuilder.js';
import { WorldSnapshotHydrator } from '../simulation/WorldSnapshotHydrator.js';
import { validateShotRequest } from './validateShotRequest.js';

function requireObject(value, path) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) {
        throw new ValidationError(`${path}: must be an object`);
    }
    return value;
}

function positiveInteger(value, path) {
    if (!Number.isInteger(value) || value <= 0) {
        throw new ValidationError(`${path}: must be a positive integer`);
    }
    return value;
}

function validateSequence(value) {
    if (!Number.isInteger(value) || value < 1 || value > 10) {
        throw new ValidationError('sequence: must be an integer between 1 and 10');
    }
    return value;
}

function finite(value, path, min, max) {
    if (!Number.isFinite(value) || value < min || value > max) {
        throw new ValidationError(
            `${path}: must be a finite number between ${min} and ${max}`
        );
    }
    return value;
}

function validateClientWorld(value, sequence, path = 'client_world') {
    if (value === undefined || value === null) return null;

    const world = requireObject(value, path);
    if (world.sequence !== sequence) {
        throw new ValidationError(`${path}.sequence: must match sequence`);
    }
    const entityInput = requireObject(
        world.entities,
        `${path}.entities`
    );
    const bodyInput = requireObject(world.bodies, `${path}.bodies`);
    if (Object.keys(entityInput).length > WORLD_LIMITS.maxBodies ||
        Object.keys(bodyInput).length > WORLD_LIMITS.maxBodies) {
        throw new ValidationError(
            `${path}: cannot contain more than ${WORLD_LIMITS.maxBodies} entries`
        );
    }

    const entities = {};
    for (const [id, input] of Object.entries(entityInput)) {
        if (!id) {
            throw new ValidationError(`${path}.entities: empty id`);
        }
        const entity = requireObject(input, `${path}.entities.${id}`);
        if (typeof entity.destroyed !== 'boolean') {
            throw new ValidationError(
                `${path}.entities.${id}.destroyed: must be a boolean`
            );
        }
        entities[id] = {
            destroyed: entity.destroyed,
            hp: finite(
                entity.hp,
                `${path}.entities.${id}.hp`,
                0,
                WORLD_LIMITS.maxCoordinate
            )
        };
    }

    const bodies = {};
    for (const [id, input] of Object.entries(bodyInput)) {
        if (!id) {
            throw new ValidationError(`${path}.bodies: empty id`);
        }
        const body = requireObject(input, `${path}.bodies.${id}`);
        bodies[id] = {
            x: finite(
                body.x,
                `${path}.bodies.${id}.x`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            y: finite(
                body.y,
                `${path}.bodies.${id}.y`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            angle: finite(
                body.angle,
                `${path}.bodies.${id}.angle`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            )
        };
    }

    return { sequence, entities, bodies };
}

function validateInitialClientWorld(value, sequence) {
    if (value === undefined || value === null) return null;
    if (sequence !== 1) {
        throw new ValidationError(
            'initial_world: is only allowed for the first shot'
        );
    }

    const world = requireObject(value, 'initial_world');
    if (world.sequence !== sequence) {
        throw new ValidationError(
            'initial_world.sequence: must match sequence'
        );
    }
    const bodyInput = requireObject(world.bodies, 'initial_world.bodies');
    if (Object.keys(bodyInput).length > WORLD_LIMITS.maxBodies) {
        throw new ValidationError(
            `initial_world: cannot contain more than ${WORLD_LIMITS.maxBodies} entries`
        );
    }

    const bodies = {};
    for (const [id, input] of Object.entries(bodyInput)) {
        if (!id) {
            throw new ValidationError('initial_world.bodies: empty id');
        }
        const body = requireObject(input, `initial_world.bodies.${id}`);
        bodies[id] = {
            x: finite(
                body.x,
                `initial_world.bodies.${id}.x`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            y: finite(
                body.y,
                `initial_world.bodies.${id}.y`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            angle: finite(
                body.angle,
                `initial_world.bodies.${id}.angle`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            velocity_x: finite(
                body.velocity_x,
                `initial_world.bodies.${id}.velocity_x`,
                -WORLD_LIMITS.maxSpeed,
                WORLD_LIMITS.maxSpeed
            ),
            velocity_y: finite(
                body.velocity_y,
                `initial_world.bodies.${id}.velocity_y`,
                -WORLD_LIMITS.maxSpeed,
                WORLD_LIMITS.maxSpeed
            ),
            angular_velocity: finite(
                body.angular_velocity,
                `initial_world.bodies.${id}.angular_velocity`,
                -WORLD_LIMITS.maxSpeed,
                WORLD_LIMITS.maxSpeed
            ),
            is_sleeping: (() => {
                if (typeof body.is_sleeping !== 'boolean') {
                    throw new ValidationError(
                        `initial_world.bodies.${id}.is_sleeping: ` +
                        'must be a boolean'
                    );
                }
                return body.is_sleeping;
            })(),
            position_prev_x: finite(
                body.position_prev_x,
                `initial_world.bodies.${id}.position_prev_x`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            position_prev_y: finite(
                body.position_prev_y,
                `initial_world.bodies.${id}.position_prev_y`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            angle_prev: finite(
                body.angle_prev,
                `initial_world.bodies.${id}.angle_prev`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            constraint_impulse_x: finite(
                body.constraint_impulse_x,
                `initial_world.bodies.${id}.constraint_impulse_x`,
                -WORLD_LIMITS.maxSpeed,
                WORLD_LIMITS.maxSpeed
            ),
            constraint_impulse_y: finite(
                body.constraint_impulse_y,
                `initial_world.bodies.${id}.constraint_impulse_y`,
                -WORLD_LIMITS.maxSpeed,
                WORLD_LIMITS.maxSpeed
            ),
            constraint_impulse_angle: finite(
                body.constraint_impulse_angle,
                `initial_world.bodies.${id}.constraint_impulse_angle`,
                -WORLD_LIMITS.maxSpeed,
                WORLD_LIMITS.maxSpeed
            )
        };
    }

    return { sequence, bodies };
}

function validateClientTrace(value, sequence) {
    if (value === undefined || value === null) return null;
    if (sequence !== 1) {
        throw new ValidationError(
            'client_trace: is only allowed for the first shot'
        );
    }

    const trace = requireObject(value, 'client_trace');
    if (trace.sequence !== sequence) {
        throw new ValidationError(
            'client_trace.sequence: must match sequence'
        );
    }
    if (!Number.isInteger(trace.preparation_ticks) ||
        trace.preparation_ticks <= 0) {
        throw new ValidationError(
            'client_trace.preparation_ticks: must be a positive integer'
        );
    }
    if (!['settled', 'max_ticks'].includes(trace.preparation_status)) {
        throw new ValidationError(
            'client_trace.preparation_status: invalid status'
        );
    }
    if (!Array.isArray(trace.events) || trace.events.length > 500) {
        throw new ValidationError(
            'client_trace.events: must contain at most 500 entries'
        );
    }

    const events = trace.events.map((value, index) => {
        const path = `client_trace.events[${index}]`;
        const event = requireObject(value, path);
        if (!Number.isInteger(event.tick) || event.tick <= 0) {
            throw new ValidationError(`${path}.tick: must be a positive integer`);
        }
        if (typeof event.entity_id !== 'string' ||
            event.entity_id.length === 0 || event.entity_id.length > 200) {
            throw new ValidationError(`${path}.entity_id: invalid id`);
        }
        if (event.source_id !== null &&
            (typeof event.source_id !== 'string' ||
                event.source_id.length === 0 || event.source_id.length > 200)) {
            throw new ValidationError(`${path}.source_id: invalid id`);
        }
        if (typeof event.destroyed !== 'boolean') {
            throw new ValidationError(`${path}.destroyed: must be a boolean`);
        }
        return {
            tick: event.tick,
            entity_id: event.entity_id,
            source_id: event.source_id,
            impact_speed: finite(
                event.impact_speed,
                `${path}.impact_speed`,
                0,
                WORLD_LIMITS.maxCoordinate
            ),
            damage: finite(
                event.damage,
                `${path}.damage`,
                0,
                WORLD_LIMITS.maxCoordinate
            ),
            destroyed: event.destroyed
        };
    });

    return {
        sequence,
        preparation_ticks: trace.preparation_ticks,
        preparation_status: trace.preparation_status,
        events
    };
}

function validateDefense(value) {
    const defense = requireObject(value, 'source.defense');
    const busId = positiveInteger(defense.bus_id, 'source.defense.bus_id');
    if (!Array.isArray(defense.players) || defense.players.length !== 10) {
        throw new ValidationError('source.defense.players: must contain exactly 10 players');
    }

    const footballerIds = new Set();
    const slotIds = new Set();
    const players = defense.players.map((value, index) => {
        const path = `source.defense.players[${index}]`;
        const player = requireObject(value, path);
        const normalized = {
            footballer_id: positiveInteger(player.footballer_id, `${path}.footballer_id`),
            character_type_id: positiveInteger(player.character_type_id, `${path}.character_type_id`),
            slot_id: positiveInteger(player.slot_id, `${path}.slot_id`)
        };
        if (footballerIds.has(normalized.footballer_id)) {
            throw new ValidationError(`${path}.footballer_id: duplicate footballer`);
        }
        if (slotIds.has(normalized.slot_id)) {
            throw new ValidationError(`${path}.slot_id: duplicate slot`);
        }
        footballerIds.add(normalized.footballer_id);
        slotIds.add(normalized.slot_id);
        return normalized;
    });

    return { bus_id: busId, players };
}

export class ShotRequestResolver {
    constructor({
        worldBuilder = new DefenseWorldBuilder(),
        snapshotHydrator = new WorldSnapshotHydrator()
    } = {}) {
        this.worldBuilder = worldBuilder;
        this.snapshotHydrator = snapshotHydrator;
    }

    resolve(payload) {
        const request = requireObject(payload, 'request');

        // Temporary compatibility for direct physical-world requests.
        if (request.world) {
            const normalized = validateShotRequest(request);
            const sequence = request.sequence === undefined
                ? 1
                : validateSequence(request.sequence);
            const rulesVersion = request.rules_version ?? 1;
            if (!Number.isInteger(rulesVersion) || rulesVersion <= 0) {
                throw new ValidationError('rules_version: must be a positive integer');
            }
            return {
                ...normalized,
                sequence,
                clientWorld: validateClientWorld(
                    request.client_world,
                    sequence
                ),
                initialClientWorld: validateInitialClientWorld(
                    request.initial_world,
                    sequence
                ),
                clientTrace: validateClientTrace(
                    request.client_trace,
                    sequence
                ),
                rulesVersion
            };
        }

        const sequence = validateSequence(request.sequence);
        const source = requireObject(request.source, 'source');
        let resolved;

        if (source.type === 'defense') {
            if (sequence !== 1) {
                throw new ValidationError('sequence: defense source can only be used for the first shot');
            }
            const defense = validateDefense(source.defense);
            resolved = {
                ...this.worldBuilder.build(defense),
                defense,
                destroyedEntityIds: []
            };
        } else if (source.type === 'world_snapshot') {
            const snapshot = requireObject(source.world_snapshot, 'source.world_snapshot');
            const defense = validateDefense(snapshot.defense);
            resolved = this.snapshotHydrator.hydrate({
                snapshot,
                nextSequence: sequence,
                defense,
                baseWorld: this.worldBuilder.build(defense)
            });
        } else {
            throw new ValidationError('source.type: must be defense or world_snapshot');
        }

        const normalized = validateShotRequest({
            world: resolved.world,
            shot: request.shot,
            options: request.options
        });
        return {
            ...normalized,
            sequence,
            clientWorld: validateClientWorld(request.client_world, sequence),
            initialClientWorld: validateInitialClientWorld(
                request.initial_world,
                sequence
            ),
            clientTrace: validateClientTrace(
                request.client_trace,
                sequence
            ),
            rulesVersion: resolved.rulesVersion,
            defense: resolved.defense,
            destroyedEntityIds: resolved.destroyedEntityIds ?? []
        };
    }
}

