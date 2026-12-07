import Matter from 'matter-js';
import decomp from 'poly-decomp';
import { SIMULATION_DEFAULTS } from '../config.js';
import { Ball } from './Ball.js';
import { initialHealthFor } from './HealthSystem.js';

const { Bodies, Body, Common, Composite, Constraint, Engine, Sleeping } = Matter;
Common.setDecomp(decomp);

const SOURCE_MULTIPLIERS = Object.freeze({
    ball: 1,
    character: 0.8,
    destructible: 0.55,
    environment: 0.35
});

function applyPhaserScale(body, scaleX, scaleY) {
    if (scaleX === 1 && scaleY === 1) return;

    // Matter Game Object scaleX / scaleY setters first remove the previous
    // complete scale and then apply both current axes. Phaser's setScale(x,y)
    // invokes those setters in this order, so reproduce the same operations
    // rather than applying one mathematically-equivalent Body.scale call.
    Body.scale(body, 1, 1);
    Body.scale(body, scaleX, 1);
    Body.scale(body, 1 / scaleX, 1);
    Body.scale(body, scaleX, scaleY);
}

function bodyOptions(config) {
    return {
        ...config.physics,
        label: `${config.kind}:${config.id}`
    };
}

function createMatterBody(config) {
    const { shape } = config;
    const options = bodyOptions(config);
    let body;

    switch (shape.type) {
        case 'rectangle':
            body = Bodies.rectangle(config.x, config.y, shape.width, shape.height, options);
            break;
        case 'circle':
            body = Bodies.circle(config.x, config.y, shape.radius, options);
            break;
        case 'polygon':
            body = Bodies.polygon(config.x, config.y, shape.sides, shape.radius, options);
            break;
        case 'vertices':
            // Phaser's Matter SetBody component passes the vertex array
            // directly and defaults flagInternal to false, removeCollinear to
            // 0.01 and minimumArea to 10. Keep the headless construction call
            // identical so concave ragdolls and the goal expose the same
            // collision edges as the browser.
            body = Bodies.fromVertices(
                config.x,
                config.y,
                shape.vertices,
                options,
                false,
                0.01,
                10
            );
            break;
        default:
            throw new Error(`Unsupported shape: ${shape.type}`);
    }

    applyPhaserScale(body, config.scale.x, config.scale.y);
    Body.setAngle(body, config.angle);
    if (!body.isStatic) {
        Body.setVelocity(body, config.velocity);
        Body.setAngularVelocity(body, config.angularVelocity);
        if (config.isSleeping) Sleeping.set(body, true);
    }
    return body;
}

function addBounds(world, bounds) {
    if (!bounds) return;
    const { x, y, width, height, thickness } = bounds;
    const half = thickness / 2;

    // Phaser Matter World#setBounds creates walls in left, right, top,
    // bottom order. Its side walls extend through both corners, while the
    // horizontal walls keep the requested world width. Body insertion order
    // is significant to Matter's solver, so mirror the browser exactly.
    const options = {
        isStatic: true,
        friction: 0,
        frictionStatic: 0
    };
    Composite.add(world, [
        Bodies.rectangle(
            x - half,
            y + height / 2,
            thickness,
            height + thickness * 2,
            options
        ),
        Bodies.rectangle(
            x + width + half,
            y + height / 2,
            thickness,
            height + thickness * 2,
            options
        ),
        Bodies.rectangle(
            x + width / 2,
            y - half,
            width,
            thickness,
            options
        ),
        Bodies.rectangle(
            x + width / 2,
            y + height + half,
            width,
            thickness,
            options
        )
    ]);
}

export class WorldFactory {
    create(config) {
        const engine = Engine.create({
            enableSleeping: SIMULATION_DEFAULTS.enableSleeping,
            positionIterations: SIMULATION_DEFAULTS.positionIterations,
            velocityIterations: SIMULATION_DEFAULTS.velocityIterations,
            constraintIterations: SIMULATION_DEFAULTS.constraintIterations
        });
        engine.gravity.x = config.gravity.x;
        engine.gravity.y = config.gravity.y;
        engine.gravity.scale = config.gravity.scale;

        addBounds(engine.world, config.bounds);
        const entities = new Map();
        const bodyToEntity = new Map();
        const bodiesByExternalId = new Map();
        const constraints = new Map();
        const pendingConstraints = [...config.constraints];
        let ball = null;
        let ballEntity = null;
        let goalSensor = null;
        let currentEntityId = null;

        const addGoalSensor = () => {
            if (goalSensor || !config.goal) return;

            const { sensor } = config.goal;
            goalSensor = Bodies.rectangle(
                sensor.x,
                sensor.y,
                sensor.width,
                sensor.height,
                {
                    isStatic: true,
                    isSensor: true,
                    label: 'goal-sensor'
                }
            );
            goalSensor.plugin.simulation = {
                id: 'goal:sensor',
                kind: 'environment',
                dealsImpactDamage: false
            };
            Composite.add(engine.world, goalSensor);
        };

        const addBall = () => {
            if (ball) return;

            // The browser creates the scoring sensor immediately before the
            // ball. It must also never become an impact-damage source.
            addGoalSensor();
            ball = new Ball(config.ball);
            Composite.add(engine.world, ball.body);
            ballEntity = {
                id: ball.id,
                kind: 'ball',
                tag: 'ball',
                bodies: new Map([[ball.id, ball.body]]),
                health: null,
                affectsSettlement: true,
                countsAsObject: false,
                countsAsFootballer: false,
                destroyed: false
            };
            entities.set(ball.id, ballEntity);
            bodyToEntity.set(ball.body.id, ballEntity);
        };

        const addReadyConstraints = () => {
            for (let index = 0; index < pendingConstraints.length;) {
                const item = pendingConstraints[index];
                const bodyA = bodiesByExternalId.get(item.bodyA);
                const bodyB = bodiesByExternalId.get(item.bodyB);
                if (!bodyA || !bodyB) {
                    index += 1;
                    continue;
                }

                const constraint = Constraint.create({
                    bodyA,
                    bodyB,
                    pointA: item.pointA,
                    pointB: item.pointB,
                    length: item.length,
                    stiffness: item.stiffness,
                    damping: item.damping,
                    label: item.id
                });
                constraint.plugin.simulation = { id: item.id };
                constraints.set(item.id, constraint);
                Composite.add(engine.world, constraint);
                pendingConstraints.splice(index, 1);
            }
        };

        for (const item of config.bodies) {
            if (
                currentEntityId !== null &&
                item.entityId !== currentEntityId
            ) {
                addReadyConstraints();
            }

            // The browser creates the ball after the goal and before the
            // goalkeeper. Matter's solver order is sensitive to insertion
            // order, so preserve the same sequence in the headless world.
            if (!ball && item.tag === 'goalkeeper') addBall();
            currentEntityId = item.entityId;

            const body = createMatterBody(item);
            body.plugin.simulation = {
                id: item.id,
                entityId: item.entityId,
                kind: item.kind,
                dealsImpactDamage: item.dealsImpactDamage && item.physics.isSensor !== true,
                impactMultiplier: SOURCE_MULTIPLIERS[item.kind] ?? SOURCE_MULTIPLIERS.environment
            };
            let entity = entities.get(item.entityId);
            if (!entity) {
                entity = {
                    id: item.entityId,
                    kind: item.kind,
                    tag: item.tag,
                    bodies: new Map(),
                    health: initialHealthFor(item),
                    affectsSettlement: item.affectsSettlement,
                    countsAsObject: item.countsAsObject,
                    countsAsFootballer: item.countsAsFootballer,
                    destroyed: false
                };
                entities.set(item.entityId, entity);
            } else {
                entity.health ??= initialHealthFor(item);
                entity.affectsSettlement ||= item.affectsSettlement;
                entity.countsAsObject ||= item.countsAsObject;
                entity.countsAsFootballer ||= item.countsAsFootballer;
            }
            entity.bodies.set(item.id, body);
            bodyToEntity.set(body.id, entity);
            bodiesByExternalId.set(item.id, body);
            Composite.add(engine.world, body);
        }

        // Phaser creates both shoulder constraints after all three bodies of
        // a ragdoll. Entity transitions above preserve that same sequence.
        addReadyConstraints();

        if (pendingConstraints.length > 0) {
            throw new Error(
                `Unresolved constraints: ${pendingConstraints
                    .map((item) => item.id)
                    .join(', ')}`
            );
        }

        // Generic physical-world requests may not contain a goalkeeper.
        if (!ball) addBall();

        const context = {
            engine,
            ball,
            goalSensor,
            entities,
            bodyToEntity,
            bodiesByExternalId,
            constraints,
            deactivateBall() {
                Composite.remove(engine.world, ball.body, true);
                ballEntity.affectsSettlement = false;
            },
            destroyEntity(id) {
                const entity = entities.get(id);
                if (!entity || entity.destroyed) return;
                const removedBodyIds = new Set(entity.bodies.keys());
                for (const [constraintId, constraint] of constraints) {
                    const externalBodyA = constraint.bodyA?.plugin?.simulation?.id;
                    const externalBodyB = constraint.bodyB?.plugin?.simulation?.id;
                    if (removedBodyIds.has(externalBodyA) || removedBodyIds.has(externalBodyB)) {
                        Composite.remove(engine.world, constraint, true);
                        constraints.delete(constraintId);
                    }
                }
                for (const [externalId, body] of entity.bodies) {
                    Composite.remove(engine.world, body, true);
                    bodyToEntity.delete(body.id);
                    bodiesByExternalId.delete(externalId);
                }
                entity.bodies.clear();
                entity.destroyed = true;
            }
        };
        return context;
    }
}

