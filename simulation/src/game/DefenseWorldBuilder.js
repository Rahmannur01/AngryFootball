import { ValidationError } from '../errors.js';
import { GameConfigRepository } from './GameConfigRepository.js';

const DEG_TO_RAD = Math.PI / 180;
const WORLD_WIDTH = 2500;
const WORLD_HEIGHT = 1080;

const BODY_PHYSICS = Object.freeze({
    isStatic: false,
    friction: 0.1,
    restitution: 0,
    frictionStatic: 0.5,
    density: 0.001,
    isSensor: false,
    slop: 0.05,
    frictionAir: 0.01,
    sleepThreshold: 60
});

const GOAL = Object.freeze({
    x: 2250,
    y: 820,
    scaleX: 0.25,
    scaleY: 0.20,
    textureWidth: 794,
    textureHeight: 963,
    colliderShiftLeft: 40,
    colliderLiftY: 45,
    sensorLeft: 170,
    sensorRight: 250,
    sensorTop: 75,
    sensorBottom: 963,
    vertices: [
        { x: 93.75, y: 15 },
        { x: 160, y: 13.75 },
        { x: 432.5, y: 247.5 },
        { x: 741.25, y: 920 },
        { x: 695, y: 920 },
        { x: 406.25, y: 276.25 }
    ]
});

const interpolateY = (start, end, targetX) => (
    start.y + (end.y - start.y) *
        (targetX - start.x) / (end.x - start.x)
);

// The separate upper post uses unshifted sprite coordinates. The legacy
// correction remains local to the large frame collider.
const GOAL_POST_COLLIDER_END_X = GOAL.sensorRight;
const GOAL_POST_COLLIDER_BASE_VERTICES = Object.freeze([
    GOAL.vertices[0],
    GOAL.vertices[1],
    Object.freeze({
        x: GOAL_POST_COLLIDER_END_X,
        y: interpolateY(
            GOAL.vertices[1],
            GOAL.vertices[2],
            GOAL_POST_COLLIDER_END_X
        )
    }),
    Object.freeze({
        x: GOAL_POST_COLLIDER_END_X,
        y: interpolateY(
            GOAL.vertices[0],
            GOAL.vertices[5],
            GOAL_POST_COLLIDER_END_X
        )
    })
]);

function polygonCentroid(vertices) {
    let twiceArea = 0;
    let weightedX = 0;
    let weightedY = 0;

    vertices.forEach((current, index) => {
        const next = vertices[(index + 1) % vertices.length];
        const cross = current.x * next.y - next.x * current.y;
        twiceArea += cross;
        weightedX += (current.x + next.x) * cross;
        weightedY += (current.y + next.y) * cross;
    });

    return {
        x: weightedX / (3 * twiceArea),
        y: weightedY / (3 * twiceArea)
    };
}

const GOAL_POST_COLLIDER_VERTICES = Object.freeze(
    GOAL_POST_COLLIDER_BASE_VERTICES.map((vertex) => Object.freeze({
        x: vertex.x,
        y: vertex.y
    }))
);
const GOAL_FRAME_VERTICES = Object.freeze([
    Object.freeze({
        x: GOAL_POST_COLLIDER_VERTICES[2].x + GOAL.colliderShiftLeft,
        y: GOAL_POST_COLLIDER_VERTICES[2].y + GOAL.colliderLiftY
    }),
    GOAL.vertices[2],
    GOAL.vertices[3],
    GOAL.vertices[4],
    GOAL.vertices[5],
    Object.freeze({
        x: GOAL_POST_COLLIDER_VERTICES[3].x + GOAL.colliderShiftLeft,
        y: GOAL_POST_COLLIDER_VERTICES[3].y + GOAL.colliderLiftY
    })
]);
// Matter/poly-decomp's compound center for GOAL_FRAME_VERTICES.
const GOAL_FRAME_COLLIDER_CENTER = Object.freeze({
    x: 463.31254701002166,
    y: 405.34313317324234
});

function scaleValue(value, fallback = 1) {
    if (Array.isArray(value)) return { x: value[0] ?? fallback, y: value[1] ?? value[0] ?? fallback };
    if (Number.isFinite(value)) return { x: value, y: value };
    return { x: fallback, y: fallback };
}

function copyPhysics(source = {}) {
    const result = {};
    for (const key of [
        'isStatic', 'isSensor', 'friction', 'frictionStatic', 'frictionAir',
        'restitution', 'density', 'slop', 'sleepThreshold'
    ]) {
        if (source[key] !== undefined) result[key] = source[key];
    }
    if (source.collisionFilter) result.collisionFilter = { ...source.collisionFilter };
    return result;
}

function sceneShape(shape) {
    if (shape.type === 'circle') return { type: 'circle', radius: shape.radius };
    if (shape.type === 'rectangle') {
        return { type: 'rectangle', width: shape.width, height: shape.height };
    }
    throw new ValidationError(`Unsupported scene body shape ${shape.type}`);
}

export class DefenseWorldBuilder {
    constructor(configRepository = new GameConfigRepository()) {
        this.configRepository = configRepository;
    }

    build(defense) {
        const { key: busKey, scene } = this.configRepository.getBus(defense.bus_id);
        const bodies = this.createSceneBodies(scene, busKey);
        const constraints = [];
        const seats = new Map(
            scene.objects
                .filter((object) => object.tag === 'add_player_button' && Number.isInteger(object.slotId))
                .map((object) => [object.slotId, object])
        );

        defense.players.forEach((player, index) => {
            const seat = seats.get(player.slot_id);
            if (!seat) {
                throw new ValidationError(
                    `source.defense.players[${index}].slot_id: slot is absent from bus ${defense.bus_id}`
                );
            }
            this.addRagdoll({
                bodies,
                constraints,
                config: this.configRepository.getPlayer(player.character_type_id),
                common: this.configRepository.getRagdollCommon(),
                entityId: `footballer:${player.footballer_id}`,
                x: seat.x,
                y: seat.y,
                scale: 0.2,
                collisionGroup: -(index + 1),
                tag: 'field_player',
                countsAsFootballer: true
            });
        });

        const goal = this.createGoal(bodies);
        this.addRagdoll({
            bodies,
            constraints,
            config: this.configRepository.getGoalkeeper(),
            common: this.configRepository.getRagdollCommon(),
            entityId: 'goalkeeper',
            x: goal.frameX - 150,
            y: 846,
            scale: 0.17,
            collisionGroup: -(defense.players.length + 1),
            tag: 'goalkeeper',
            countsAsFootballer: false
        });

        return {
            rulesVersion: this.configRepository.rulesVersion,
            world: {
                gravity: { x: 0, y: 1, scale: 0.001 },
                bounds: { x: 0, y: 0, width: WORLD_WIDTH, height: WORLD_HEIGHT, thickness: 64 },
                bodies,
                constraints,
                ball: {
                    id: 'ball',
                    x: 350,
                    y: 900,
                    radius: 51,
                    scale: { x: 0.65, y: 0.65 },
                    maxSpeed: 38,
                    physics: {
                        friction: 0.1,
                        frictionStatic: 0.5,
                        restitution: 0.7,
                        density: 0.001,
                        frictionAir: 0.01
                    }
                },
                goal: goal.sensor
            }
        };
    }

    createSceneBodies(scene, busKey) {
        return scene.objects
            .filter((object) => object.type === 'matterImage' && object.physics?.shape)
            .map((object) => ({
                id: `bus:${busKey}:${object.name}`,
                entityId: `bus:${busKey}:${object.name}`,
                kind: object.tag?.startsWith('destructible_') ? 'destructible' : 'environment',
                tag: object.tag ?? null,
                x: object.x,
                y: object.y,
                angle: (object.angle ?? 0) * DEG_TO_RAD,
                scale: scaleValue(object.scale),
                shape: sceneShape(object.physics.shape),
                physics: copyPhysics(object.physics),
                affectsSettlement: object.physics.isStatic !== true,
                countsAsObject: object.physics.isStatic !== true && object.physics.isSensor !== true,
                countsAsFootballer: false
            }));
    }

    addRagdoll({
        bodies,
        constraints,
        config,
        common,
        entityId,
        x,
        y,
        scale,
        collisionGroup,
        tag,
        countsAsFootballer
    }) {
        const baseScale = config.body.scale?.x;
        if (!Number.isFinite(baseScale) || baseScale <= 0) {
            throw new Error(`Invalid ragdoll scale for ${entityId}`);
        }
        const multiplier = scale / baseScale;
        const bodyId = `${entityId}:body`;
        const physics = {
            ...BODY_PHYSICS,
            collisionFilter: { group: collisionGroup, category: 1, mask: 0xffffffff }
        };

        bodies.push({
            id: bodyId,
            entityId,
            kind: 'character',
            tag,
            x,
            y,
            angle: 0,
            scale: {
                x: config.body.scale.x * multiplier,
                y: config.body.scale.y * multiplier
            },
            shape: { type: 'vertices', vertices: config.body.vertices },
            physics,
            health: { max: 2, current: 2 },
            affectsSettlement: false,
            countsAsObject: false,
            countsAsFootballer
        });

        for (const side of ['leftArm', 'rightArm']) {
            const arm = config[side];
            const collider = arm.collider ?? common.colliders?.[side];
            if (!arm || !collider) throw new Error(`Ragdoll arm configuration is missing: ${entityId}:${side}`);
            const offset = {
                x: arm.centerOffset.x * multiplier,
                y: arm.centerOffset.y * multiplier
            };
            const angle = (arm.angle ?? 0) * DEG_TO_RAD;
            const armId = `${entityId}:${side}`;

            bodies.push({
                id: armId,
                entityId,
                kind: 'character',
                tag,
                x: x + offset.x,
                y: y + offset.y,
                angle,
                scale: {
                    x: arm.scale.x * multiplier,
                    y: arm.scale.y * multiplier
                },
                shape: { type: 'rectangle', width: collider.width, height: collider.height },
                physics,
                dealsImpactDamage: false,
                affectsSettlement: false,
                countsAsObject: false,
                countsAsFootballer
            });

            constraints.push({
                id: `${entityId}:${side}:shoulder`,
                bodyA: bodyId,
                bodyB: armId,
                length: common.joint.length * multiplier,
                stiffness: common.joint.stiffness,
                damping: common.joint.damping,
                pointA: {
                    x: arm.bodyAnchor.x * multiplier,
                    y: arm.bodyAnchor.y * multiplier
                },
                pointB: {
                    x: arm.armAnchor.x * multiplier,
                    y: arm.armAnchor.y * multiplier
                }
            });
        }
    }

    createGoal(bodies) {
        const frameOffsetX = (
            GOAL_FRAME_COLLIDER_CENTER.x - GOAL.colliderShiftLeft -
                GOAL.textureWidth * 0.62
        ) * GOAL.scaleX;
        const frameOffsetY = (
            GOAL_FRAME_COLLIDER_CENTER.y - GOAL.colliderLiftY -
                GOAL.textureHeight / 2
        ) * GOAL.scaleY;
        const frameX = GOAL.x + frameOffsetX;
        const frameY = GOAL.y + frameOffsetY;

        bodies.push({
            id: 'goal:frame',
            entityId: 'goal:frame',
            kind: 'environment',
            tag: 'goal',
            x: frameX,
            y: frameY,
            angle: 0,
            scale: { x: GOAL.scaleX, y: GOAL.scaleY },
            shape: { type: 'vertices', vertices: GOAL_FRAME_VERTICES },
            physics: { ...BODY_PHYSICS, isStatic: true },
            affectsSettlement: false,
            countsAsObject: false,
            countsAsFootballer: false
        });

        const postColliderCenter = polygonCentroid(
            GOAL_POST_COLLIDER_VERTICES
        );
        bodies.push({
            id: 'goal:post-collider',
            entityId: 'goal:post-collider',
            kind: 'environment',
            tag: 'goal_post_collider',
            x: GOAL.x + (
                postColliderCenter.x - GOAL.textureWidth * 0.62
            ) * GOAL.scaleX,
            y: GOAL.y + (
                postColliderCenter.y - GOAL.textureHeight / 2
            ) * GOAL.scaleY,
            angle: 0,
            scale: { x: GOAL.scaleX, y: GOAL.scaleY },
            shape: {
                type: 'vertices',
                vertices: GOAL_POST_COLLIDER_VERTICES
            },
            physics: {
                ...BODY_PHYSICS,
                isStatic: true,
                isSensor: false
            },
            dealsImpactDamage: false,
            affectsSettlement: false,
            countsAsObject: false,
            countsAsFootballer: false
        });

        const lineX = GOAL.x + (GOAL.sensorLeft - GOAL.textureWidth * 0.62) * GOAL.scaleX;
        const sensorX = GOAL.x + (
            (GOAL.sensorLeft + GOAL.sensorRight) / 2 - GOAL.textureWidth * 0.62
        ) * GOAL.scaleX;
        const sensorY = GOAL.y + (
            (GOAL.sensorTop + GOAL.sensorBottom) / 2 - GOAL.textureHeight / 2
        ) * GOAL.scaleY;

        return {
            frameX,
            sensor: {
                lineX,
                direction: 'right',
                sensor: {
                    x: sensorX,
                    y: sensorY,
                    width: (GOAL.sensorRight - GOAL.sensorLeft) * GOAL.scaleX,
                    height: (GOAL.sensorBottom - GOAL.sensorTop) * GOAL.scaleY
                }
            }
        };
    }
}

