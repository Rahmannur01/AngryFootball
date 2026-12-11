import Matter from 'matter-js';
import { WorldFactory } from './WorldFactory.js';
import { HealthSystem } from './HealthSystem.js';
import { GoalSystem } from './GoalSystem.js';
import { PostHitSystem } from './PostHitSystem.js';
import { ShotAbilitySystem } from './ShotAbilitySystem.js';
import { StateSerializer } from './StateSerializer.js';
import { PRE_SHOT_PREPARATION } from '../config.js';
import {
    compareClientWorld,
    createClientSnapshotState
} from './ClientWorldComparator.js';

const { Body, Engine, Pairs, Sleeping } = Matter;

export class ShotSimulator {
    constructor({ worldFactory = new WorldFactory(), serializer = new StateSerializer() } = {}) {
        this.worldFactory = worldFactory;
        this.serializer = serializer;
    }

    simulate(request) {
        const context = this.worldFactory.create(request.world);
        const events = [];
        let healthSystem = null;
        let goalSystem = null;
        let postHitSystem = null;

        try {
            const preparation = request.defense
                ? this.prepareShot(context, request.options)
                : null;
            healthSystem = new HealthSystem(context, events);
            goalSystem = new GoalSystem(
                context,
                request.world.goal,
                events
            );
            postHitSystem = new PostHitSystem(context, events);
            const abilitySystem = new ShotAbilitySystem(
                context,
                healthSystem,
                request.shot,
                request.options.stepMs,
                events,
                request.clientBombDiagnostic
            );
            const requiredSettledTicks = Math.max(
                1,
                Math.ceil(
                    request.options.settleDurationMs /
                    request.options.stepMs
                )
            );
            let settledTicks = 0;
            let finalTick = request.options.maxTicks;
            let status = 'max_ticks';
            const initialResult = {
                goal_scored: false,
                objects_remaining: this.countObjectsRemaining(context),
                footballers_remaining: this.countFootballersRemaining(context)
            };
            const initialComparisonState =
                this.serializer.serializeComparison(context);
            healthSystem.beginShot();
            context.ball.shoot(request.shot.angle, request.shot.power);
            abilitySystem.beginShot();

            for (let tick = 1; tick <= request.options.maxTicks; tick += 1) {
                healthSystem.setTick(tick);
                healthSystem.beforeTick();
                postHitSystem.setTick(tick);
                abilitySystem.update(tick);
                Engine.update(context.engine, request.options.stepMs);
                goalSystem.update(tick);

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
            const comparisonState =
                this.serializer.serializeComparison(context);
            // The browser freezes the same bodies before waiting for the API.
            // Persist an inert boundary snapshot so network latency cannot
            // change the starting point of the next shot on either side. Keep
            // the diagnostic state above unchanged for movement assertions.
            this.sleepDynamicBodies(context);
            const snapshotState = this.serializer.serializeSnapshot(
                context,
                request.destroyedEntityIds
            );
            const worldComparison = request.clientWorld
                ? compareClientWorld({
                    clientWorld: request.clientWorld,
                    initialState: initialComparisonState,
                    serverState: comparisonState
                })
                : null;
            const worldSource = worldComparison?.within_rules === true
                ? 'client'
                : 'server';
            const selectedSnapshotState = worldSource === 'client'
                ? createClientSnapshotState({
                    clientWorld: request.clientWorld,
                    initialState: initialComparisonState,
                    previouslyDestroyedEntityIds:
                        request.destroyedEntityIds
                })
                : snapshotState;
            const selectedResult = worldSource === 'client'
                ? {
                    goal_scored: goalSystem.scored,
                    objects_remaining: Math.max(
                        0,
                        initialResult.objects_remaining -
                            worldComparison.destruction.client_objects
                    ),
                    footballers_remaining: Math.max(
                        0,
                        initialResult.footballers_remaining -
                            worldComparison.destruction.client_footballers
                    )
                }
                : {
                    goal_scored: goalSystem.scored,
                    objects_remaining: this.countObjectsRemaining(context),
                    footballers_remaining:
                        this.countFootballersRemaining(context)
                };
            return {
                sequence: request.sequence,
                world_source: worldSource,
                post_hit: postHitSystem.hit,
                status,
                ticks: finalTick,
                simulated_ms: Number((finalTick * request.options.stepMs).toFixed(3)),
                result: selectedResult,
                initial_result: request.sequence === 1 ? initialResult : null,
                preparation,
                events,
                state,
                initial_comparison_state: initialComparisonState,
                comparison_state: comparisonState,
                world_snapshot: request.defense ? {
                    schema_version: 2,
                    rules_version: request.rulesVersion ?? 1,
                    sequence: request.sequence,
                    world_source: worldSource,
                    defense: request.defense,
                    state: selectedSnapshotState
                } : null
            };
        } finally {
            healthSystem?.dispose();
            goalSystem?.dispose();
            postHitSystem?.dispose();
            Engine.clear(context.engine);
        }
    }

    prepareShot(context, options) {
        const maxTicks = Math.max(
            1,
            Math.ceil(
                PRE_SHOT_PREPARATION.maxDurationMs / options.stepMs
            )
        );
        for (let tick = 1; tick <= maxTicks; tick += 1) {
            Engine.update(context.engine, options.stepMs);
        }

        // Keep the canonical prepared state unchanged while the player aims.
        // A collision or the shot wakes the affected bodies again.
        this.sleepDynamicBodies(context);

        return {
            status: 'max_ticks',
            ticks: maxTicks,
            simulated_ms: Number((maxTicks * options.stepMs).toFixed(3))
        };
    }

    resetBodySolverState(body) {
        if (body.constraintImpulse) {
            body.constraintImpulse.x = 0;
            body.constraintImpulse.y = 0;
            body.constraintImpulse.angle = 0;
        }
        if (body.positionImpulse) {
            body.positionImpulse.x = 0;
            body.positionImpulse.y = 0;
        }
        if (body.force) {
            body.force.x = 0;
            body.force.y = 0;
        }
        body.torque = 0;
        body.totalContacts = 0;
    }

    sleepDynamicBodies(context) {
        for (const entity of context.entities.values()) {
            if (entity.destroyed) continue;
            for (const body of entity.bodies.values()) {
                if (!body.isStatic && !body.isSensor) {
                    Body.setVelocity(body, { x: 0, y: 0 });
                    Body.setAngularVelocity(body, 0);
                    this.resetBodySolverState(body);
                    Sleeping.set(body.parent || body, true);
                }
            }
        }
        Pairs.clear(context.engine.pairs);
    }

    isWorldSettled(context, options) {
        for (const entity of context.entities.values()) {
            if (entity.destroyed || !entity.affectsSettlement) continue;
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

