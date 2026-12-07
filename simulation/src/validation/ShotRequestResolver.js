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

function validateClientWorld(value, sequence) {
    if (value === undefined || value === null) return null;

    const world = requireObject(value, 'client_world');
    if (world.sequence !== sequence) {
        throw new ValidationError('client_world.sequence: must match sequence');
    }
    const entityInput = requireObject(
        world.entities,
        'client_world.entities'
    );
    const bodyInput = requireObject(world.bodies, 'client_world.bodies');
    if (Object.keys(entityInput).length > WORLD_LIMITS.maxBodies ||
        Object.keys(bodyInput).length > WORLD_LIMITS.maxBodies) {
        throw new ValidationError(
            `client_world: cannot contain more than ${WORLD_LIMITS.maxBodies} entries`
        );
    }

    const entities = {};
    for (const [id, input] of Object.entries(entityInput)) {
        if (!id) {
            throw new ValidationError('client_world.entities: empty id');
        }
        const entity = requireObject(input, `client_world.entities.${id}`);
        if (typeof entity.destroyed !== 'boolean') {
            throw new ValidationError(
                `client_world.entities.${id}.destroyed: must be a boolean`
            );
        }
        entities[id] = {
            destroyed: entity.destroyed,
            hp: finite(
                entity.hp,
                `client_world.entities.${id}.hp`,
                0,
                WORLD_LIMITS.maxCoordinate
            )
        };
    }

    const bodies = {};
    for (const [id, input] of Object.entries(bodyInput)) {
        if (!id) {
            throw new ValidationError('client_world.bodies: empty id');
        }
        const body = requireObject(input, `client_world.bodies.${id}`);
        bodies[id] = {
            x: finite(
                body.x,
                `client_world.bodies.${id}.x`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            y: finite(
                body.y,
                `client_world.bodies.${id}.y`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            ),
            angle: finite(
                body.angle,
                `client_world.bodies.${id}.angle`,
                -WORLD_LIMITS.maxCoordinate,
                WORLD_LIMITS.maxCoordinate
            )
        };
    }

    return { sequence, entities, bodies };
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
            rulesVersion: resolved.rulesVersion,
            defense: resolved.defense,
            destroyedEntityIds: resolved.destroyedEntityIds ?? []
        };
    }
}

