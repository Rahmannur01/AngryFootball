import Matter from 'matter-js';
import { WorldFactory } from './WorldFactory.js';
import { HealthSystem } from './HealthSystem.js';
import { GoalSystem } from './GoalSystem.js';
import { ShotAbilitySystem } from './ShotAbilitySystem.js';
import { StateSerializer } from './StateSerializer.js';

const { Engine } = Matter;

export class ShotSimulator {
    constructor({ worldFactory = new WorldFactory(), serializer = new StateSerializer() } = {}) {
        this.worldFactory = worldFactory;
        this.serializer = serializer;
    }

    simulate(request) {
        const context = this.worldFactory.create(request.world);
        const events = [];
        const healthSystem = new HealthSystem(context, events);
        const goalSystem = new GoalSystem(context, request.world.goal, events);
        const abilitySystem = new ShotAbilitySystem(
            context,
            healthSystem,
            request.shot,
            request.options.stepMs,
            events
        );
        const requiredSettledTicks = Math.max(1, Math.ceil(request.options.settleDurationMs / request.options.stepMs));
        let settledTicks = 0;
        let finalTick = request.options.maxTicks;
        let status = 'max_ticks';

        try {
            const initialResult = {
                goal_scored: false,
                objects_remaining: this.countObjectsRemaining(context),
                footballers_remaining: this.countFootballersRemaining(context)
            };
            healthSystem.beginShot();
            context.ball.shoot(request.shot.angle, request.shot.power);
            abilitySystem.beginShot();

            for (let tick = 1; tick <= request.options.maxTicks; tick += 1) {
                healthSystem.setTick(tick);
                goalSystem.setTick(tick);
                abilitySystem.update(tick);
                Engine.update(context.engine, request.options.stepMs);

                if (
                    !abilitySystem.hasPendingAbility() &&
                    this.isWorldSettled(context, request.options)
                ) {
                    settledTicks += 1;
                    if (settledTicks >= requiredSettledTicks) {
                        finalTick = tick;
                        status = 'settled';
                        break;
                    }
                } else {
                    settledTicks = 0;
                }
            }

            const state = this.serializer.serialize(context);
            const snapshotState = this.serializer.serializeSnapshot(
                context,
                request.destroyedEntityIds
            );
            return {
                sequence: request.sequence,
                status,
                ticks: finalTick,
                simulated_ms: Number((finalTick * request.options.stepMs).toFixed(3)),
                result: {
                    goal_scored: goalSystem.scored,
                    objects_remaining: this.countObjectsRemaining(context),
                    footballers_remaining: this.countFootballersRemaining(context)
                },
                initial_result: request.sequence === 1 ? initialResult : null,
                events,
                state,
                world_snapshot: request.defense ? {
                    schema_version: 2,
                    rules_version: request.rulesVersion ?? 1,
                    sequence: request.sequence,
                    defense: request.defense,
                    state: snapshotState
                } : null
            };
        } finally {
            healthSystem.dispose();
            goalSystem.dispose();
            Engine.clear(context.engine);
        }
    }

    isWorldSettled(context, options) {
        for (const entity of context.entities.values()) {
            if (!entity.affectsSettlement) continue;
            for (const body of entity.bodies.values()) {
                if (body.isStatic || body.isSensor) continue;
                if (body.speed > options.speedThreshold || Math.abs(body.angularSpeed) > options.angularSpeedThreshold) {
                    return false;
                }
            }
        }
        return true;
    }

    countFootballersRemaining(context) {
        let count = 0;
        for (const entity of context.entities.values()) {
            if (entity.countsAsFootballer && !entity.destroyed) count += 1;
        }
        return count;
    }

    countObjectsRemaining(context) {
        let count = 0;
        for (const entity of context.entities.values()) {
            if (entity.countsAsObject && !entity.destroyed) count += 1;
        }
        return count;
    }
}

