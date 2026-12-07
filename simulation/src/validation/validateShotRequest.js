import { SIMULATION_DEFAULTS, WORLD_LIMITS } from '../config.js';
import { ValidationError } from '../errors.js';

const BODY_KINDS = new Set(['environment', 'destructible', 'character']);
const SHAPE_TYPES = new Set(['rectangle', 'circle', 'polygon', 'vertices']);
const SHOT_TYPES = new Set(['normal', 'boost', 'bomb']);
const MAX_ABILITY_ACTIVATION_MS = 20_000;

function fail(path, message) {
    throw new ValidationError(`${path}: ${message}`);
}

function object(value, path) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) {
        fail(path, 'must be an object');
    }
    return value;
}

function finite(value, path, { min = -Infinity, max = Infinity } = {}) {
    if (!Number.isFinite(value) || value < min || value > max) {
        fail(path, `must be a finite number between ${min} and ${max}`);
    }
    return value;
}

function optionalFinite(value, path, limits, fallback) {
    return value === undefined ? fallback : finite(value, path, limits);
}

function string(value, path) {
    if (typeof value !== 'string' || value.trim() === '') {
        fail(path, 'must be a non-empty string');
    }
    return value;
}

function boolean(value, path, fallback) {
    if (value === undefined) return fallback;
    if (typeof value !== 'boolean') fail(path, 'must be a boolean');
    return value;
}

function validatePhysics(value, path) {
    const physics = value === undefined ? {} : object(value, path);
    const result = {};

    for (const [key, limits] of Object.entries({
        friction: { min: 0, max: 10 },
        frictionStatic: { min: 0, max: 10 },
        frictionAir: { min: 0, max: 1 },
        restitution: { min: 0, max: 1 },
        density: { min: Number.EPSILON, max: 100 },
        mass: { min: Number.EPSILON, max: 1_000_000 },
        slop: { min: 0, max: 100 },
        sleepThreshold: { min: 0, max: 1_000_000 }
    })) {
        if (physics[key] !== undefined) result[key] = finite(physics[key], `${path}.${key}`, limits);
    }

    if (physics.isStatic !== undefined) result.isStatic = boolean(physics.isStatic, `${path}.isStatic`);
    if (physics.isSensor !== undefined) result.isSensor = boolean(physics.isSensor, `${path}.isSensor`);
    if (physics.collisionFilter !== undefined) {
        const filter = object(physics.collisionFilter, `${path}.collisionFilter`);
        result.collisionFilter = {
            group: optionalFinite(filter.group, `${path}.collisionFilter.group`, { min: -1_000_000, max: 1_000_000 }, 0),
            category: optionalFinite(filter.category, `${path}.collisionFilter.category`, { min: 0, max: 0xffffffff }, 1),
            mask: optionalFinite(filter.mask, `${path}.collisionFilter.mask`, { min: 0, max: 0xffffffff }, 0xffffffff)
        };
    }
    return result;
}

function validatePoint(value, path) {
    const point = object(value, path);
    return {
        x: finite(point.x, `${path}.x`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
        y: finite(point.y, `${path}.y`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate })
    };
}

function validateShape(value, path) {
    const shape = object(value, path);
    if (!SHAPE_TYPES.has(shape.type)) fail(`${path}.type`, 'is not supported');

    if (shape.type === 'rectangle') {
        return {
            type: shape.type,
            width: finite(shape.width, `${path}.width`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension }),
            height: finite(shape.height, `${path}.height`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension })
        };
    }

    if (shape.type === 'circle') {
        return {
            type: shape.type,
            radius: finite(shape.radius, `${path}.radius`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension })
        };
    }

    if (shape.type === 'polygon') {
        const sides = finite(shape.sides, `${path}.sides`, { min: 3, max: 100 });
        if (!Number.isInteger(sides)) fail(`${path}.sides`, 'must be an integer');
        return {
            type: shape.type,
            sides,
            radius: finite(shape.radius, `${path}.radius`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension })
        };
    }

    if (!Array.isArray(shape.vertices) || shape.vertices.length < 3 || shape.vertices.length > 200) {
        fail(`${path}.vertices`, 'must contain between 3 and 200 points');
    }
    return {
        type: shape.type,
        vertices: shape.vertices.map((point, index) => validatePoint(point, `${path}.vertices[${index}]`))
    };
}

function validateHealth(value, path) {
    if (value === undefined || value === null) return null;
    const health = object(value, path);
    const max = finite(health.max, `${path}.max`, { min: Number.EPSILON, max: 1_000_000 });
    const current = optionalFinite(health.current, `${path}.current`, { min: 0, max }, max);
    return { max, current };
}

function validateBody(value, index) {
    const path = `world.bodies[${index}]`;
    const body = object(value, path);
    const kind = body.kind ?? 'environment';
    if (!BODY_KINDS.has(kind)) fail(`${path}.kind`, 'must be environment, destructible or character');

    return {
        id: string(body.id, `${path}.id`),
        entityId: string(body.entityId ?? body.id, `${path}.entityId`),
        kind,
        tag: body.tag === undefined || body.tag === null ? null : string(body.tag, `${path}.tag`),
        x: finite(body.x, `${path}.x`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
        y: finite(body.y, `${path}.y`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
        angle: optionalFinite(body.angle, `${path}.angle`, {}, 0),
        scale: body.scale === undefined ? { x: 1, y: 1 } : validateScale(body.scale, `${path}.scale`),
        shape: validateShape(body.shape, `${path}.shape`),
        physics: validatePhysics(body.physics, `${path}.physics`),
        health: validateHealth(body.health, `${path}.health`),
        affectsSettlement: boolean(body.affectsSettlement, `${path}.affectsSettlement`, kind !== 'character'),
        dealsImpactDamage: boolean(body.dealsImpactDamage, `${path}.dealsImpactDamage`, true),
        countsAsObject: boolean(body.countsAsObject, `${path}.countsAsObject`, kind !== 'character' && body.physics?.isStatic !== true),
        countsAsFootballer: boolean(body.countsAsFootballer, `${path}.countsAsFootballer`, kind === 'character'),
        velocity: body.velocity === undefined
            ? { x: 0, y: 0 }
            : validateVector(body.velocity, `${path}.velocity`, WORLD_LIMITS.maxSpeed),
        angularVelocity: optionalFinite(body.angularVelocity, `${path}.angularVelocity`, { min: -WORLD_LIMITS.maxSpeed, max: WORLD_LIMITS.maxSpeed }, 0),
        isSleeping: boolean(body.isSleeping, `${path}.isSleeping`, false)
    };
}

function validateScale(value, path) {
    const scale = object(value, path);
    return {
        x: finite(scale.x, `${path}.x`, { min: Number.EPSILON, max: 1_000 }),
        y: finite(scale.y, `${path}.y`, { min: Number.EPSILON, max: 1_000 })
    };
}

function validateVector(value, path, max = WORLD_LIMITS.maxCoordinate) {
    const vector = object(value, path);
    return {
        x: finite(vector.x, `${path}.x`, { min: -max, max }),
        y: finite(vector.y, `${path}.y`, { min: -max, max })
    };
}

function validateConstraint(value, index, bodyIds) {
    const path = `world.constraints[${index}]`;
    const constraint = object(value, path);
    const bodyA = string(constraint.bodyA, `${path}.bodyA`);
    const bodyB = string(constraint.bodyB, `${path}.bodyB`);
    if (!bodyIds.has(bodyA)) fail(`${path}.bodyA`, 'references an unknown body');
    if (!bodyIds.has(bodyB)) fail(`${path}.bodyB`, 'references an unknown body');
    if (bodyA === bodyB) fail(path, 'cannot connect a body to itself');

    return {
        id: string(constraint.id, `${path}.id`),
        bodyA,
        bodyB,
        length: optionalFinite(constraint.length, `${path}.length`, { min: 0, max: WORLD_LIMITS.maxDimension }, 0),
        stiffness: optionalFinite(constraint.stiffness, `${path}.stiffness`, { min: 0, max: 1 }, 1),
        damping: optionalFinite(constraint.damping, `${path}.damping`, { min: 0, max: 1 }, 0),
        pointA: constraint.pointA === undefined ? { x: 0, y: 0 } : validateVector(constraint.pointA, `${path}.pointA`),
        pointB: constraint.pointB === undefined ? { x: 0, y: 0 } : validateVector(constraint.pointB, `${path}.pointB`)
    };
}

function validateBall(value) {
    const path = 'world.ball';
    const ball = object(value, path);
    return {
        id: string(ball.id ?? 'ball', `${path}.id`),
        x: finite(ball.x, `${path}.x`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
        y: finite(ball.y, `${path}.y`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
        radius: optionalFinite(ball.radius, `${path}.radius`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension }, 33.15),
        scale: ball.scale === undefined
            ? { x: 1, y: 1 }
            : validateScale(ball.scale, `${path}.scale`),
        maxSpeed: optionalFinite(ball.maxSpeed, `${path}.maxSpeed`, { min: Number.EPSILON, max: WORLD_LIMITS.maxSpeed }, 38),
        physics: validatePhysics(ball.physics, `${path}.physics`)
    };
}

function validateBounds(value) {
    if (value === undefined || value === null) return null;
    const path = 'world.bounds';
    const bounds = object(value, path);
    return {
        x: finite(bounds.x, `${path}.x`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
        y: finite(bounds.y, `${path}.y`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
        width: finite(bounds.width, `${path}.width`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension }),
        height: finite(bounds.height, `${path}.height`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension }),
        thickness: optionalFinite(bounds.thickness, `${path}.thickness`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension }, 64)
    };
}

function validateGoal(value) {
    if (value === undefined || value === null) return null;
    const path = 'world.goal';
    const goal = object(value, path);
    const sensor = object(goal.sensor, `${path}.sensor`);
    if (!['left', 'right'].includes(goal.direction)) fail(`${path}.direction`, 'must be left or right');

    return {
        lineX: finite(goal.lineX, `${path}.lineX`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
        direction: goal.direction,
        sensor: {
            x: finite(sensor.x, `${path}.sensor.x`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
            y: finite(sensor.y, `${path}.sensor.y`, { min: -WORLD_LIMITS.maxCoordinate, max: WORLD_LIMITS.maxCoordinate }),
            width: finite(sensor.width, `${path}.sensor.width`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension }),
            height: finite(sensor.height, `${path}.sensor.height`, { min: Number.EPSILON, max: WORLD_LIMITS.maxDimension })
        }
    };
}

function validateOptions(value) {
    const options = value === undefined ? {} : object(value, 'options');
    const normalized = {
        stepMs: optionalFinite(options.stepMs, 'options.stepMs', { min: 1, max: 100 }, SIMULATION_DEFAULTS.stepMs),
        maxTicks: optionalFinite(options.maxTicks, 'options.maxTicks', { min: 1, max: 10_000 }, SIMULATION_DEFAULTS.maxTicks),
        settleDurationMs: optionalFinite(options.settleDurationMs, 'options.settleDurationMs', { min: 0, max: 10_000 }, SIMULATION_DEFAULTS.settleDurationMs),
        speedThreshold: optionalFinite(options.speedThreshold, 'options.speedThreshold', { min: 0, max: 100 }, SIMULATION_DEFAULTS.speedThreshold),
        angularSpeedThreshold: optionalFinite(options.angularSpeedThreshold, 'options.angularSpeedThreshold', { min: 0, max: 100 }, SIMULATION_DEFAULTS.angularSpeedThreshold)
    };
    if (!Number.isInteger(normalized.maxTicks)) fail('options.maxTicks', 'must be an integer');
    return normalized;
}

function validateShot(value) {
    const shot = object(value, 'shot');
    const type = shot.type ?? 'normal';
    if (!SHOT_TYPES.has(type)) {
        fail('shot.type', 'must be normal, boost or bomb');
    }

    let abilityActivationMs = null;
    if (shot.ability_activation_ms !== undefined &&
        shot.ability_activation_ms !== null) {
        abilityActivationMs = finite(
            shot.ability_activation_ms,
            'shot.ability_activation_ms',
            { min: 0, max: MAX_ABILITY_ACTIVATION_MS }
        );
    }
    if (type === 'bomb' && abilityActivationMs === null) {
        fail('shot.ability_activation_ms', 'is required for a bomb shot');
    }
    if (type !== 'bomb' && abilityActivationMs !== null) {
        fail('shot.ability_activation_ms', 'is only allowed for a bomb shot');
    }

    return {
        angle: finite(shot.angle, 'shot.angle'),
        power: finite(shot.power, 'shot.power', { min: 0, max: 1 }),
        type,
        abilityActivationMs
    };
}

export function validateShotRequest(value) {
    const request = object(value, 'request');
    const world = object(request.world, 'world');
    const bodies = world.bodies === undefined ? [] : world.bodies;

    if (!Array.isArray(bodies)) fail('world.bodies', 'must be an array');
    if (bodies.length > WORLD_LIMITS.maxBodies) fail('world.bodies', `cannot contain more than ${WORLD_LIMITS.maxBodies} bodies`);

    const normalizedBodies = bodies.map(validateBody);
    const ball = validateBall(world.ball);
    const ids = new Set([ball.id]);
    for (const body of normalizedBodies) {
        if (ids.has(body.id)) fail('world.bodies', `contains duplicate id ${body.id}`);
        ids.add(body.id);
    }
    const constraintInput = world.constraints ?? [];
    if (!Array.isArray(constraintInput)) fail('world.constraints', 'must be an array');
    if (constraintInput.length > WORLD_LIMITS.maxBodies * 2) {
        fail('world.constraints', `cannot contain more than ${WORLD_LIMITS.maxBodies * 2} constraints`);
    }
    const bodyIds = new Set(normalizedBodies.map((body) => body.id));
    const constraints = constraintInput.map((constraint, index) =>
        validateConstraint(constraint, index, bodyIds));
    const constraintIds = new Set();
    for (const constraint of constraints) {
        if (constraintIds.has(constraint.id)) fail('world.constraints', `contains duplicate id ${constraint.id}`);
        constraintIds.add(constraint.id);
    }

    const gravityInput = world.gravity === undefined ? {} : object(world.gravity, 'world.gravity');
    const gravity = {
        x: optionalFinite(gravityInput.x, 'world.gravity.x', { min: -10, max: 10 }, 0),
        y: optionalFinite(gravityInput.y, 'world.gravity.y', { min: -10, max: 10 }, 1),
        scale: optionalFinite(gravityInput.scale, 'world.gravity.scale', { min: 0, max: 1 }, 0.001)
    };

    return {
        world: {
            gravity,
            bounds: validateBounds(world.bounds),
            bodies: normalizedBodies,
            constraints,
            ball,
            goal: validateGoal(world.goal)
        },
        shot: validateShot(request.shot),
        options: validateOptions(request.options)
    };
}

