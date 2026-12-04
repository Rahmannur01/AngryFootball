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
    colliderCenterX: 463.815976,
    colliderCenterY: 432.779756,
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
                    radius: 33.15,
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
            GOAL.colliderCenterX - GOAL.colliderShiftLeft - GOAL.textureWidth * 0.62
        ) * GOAL.scaleX;
        const frameOffsetY = (
            GOAL.colliderCenterY - GOAL.colliderLiftY - GOAL.textureHeight / 2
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
            shape: { type: 'vertices', vertices: GOAL.vertices },
            physics: { ...BODY_PHYSICS, isStatic: true },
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

