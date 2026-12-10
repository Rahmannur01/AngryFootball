import Matter from 'matter-js';

const { Events, Sleeping } = Matter;

const MIN_IMPACT_SPEED = 0.3;
const DAMAGE_PER_SPEED = 0.06;
const DESTRUCTION_WAKE_TICKS = 3;

const DESTRUCTIBLE_HEALTH = Object.freeze({
    destructible_barrel: 2.3,
    destructible_wood: 3.5,
    destructible_stone: 4.7
});

export function initialHealthFor(config) {
    if (config.health) return { ...config.health };
    const max = config.kind === 'character'
        ? 2
        : DESTRUCTIBLE_HEALTH[config.tag];
    return max ? { max, current: max } : null;
}

function rootBody(body) {
    return body.parent && body.parent !== body ? body.parent : body;
}

function impactSpeed(bodyA, bodyB) {
    return Math.hypot(
        bodyA.velocity.x - bodyB.velocity.x,
        bodyA.velocity.y - bodyB.velocity.y
    );
}

function sourceMultiplier(body) {
    const metadata = rootBody(body).plugin?.simulation;
    if (metadata?.dealsImpactDamage === false) return 0;
    return metadata?.impactMultiplier ?? (metadata?.kind === 'ball' ? 1 : 0.35);
}

export class HealthSystem {
    constructor(context, events) {
        this.context = context;
        this.events = events;
        this.tick = 0;
        this.damageArmed = false;
        this.damageActive = false;
        this.destructionWakeTicksRemaining = 0;
        this.onCollisionStart = this.onCollisionStart.bind(this);
        Events.on(context.engine, 'collisionStart', this.onCollisionStart);
    }

    beginShot() {
        this.damageArmed = true;
        this.damageActive = false;
    }

    activateDamage() {
        if (!this.damageArmed) return false;
        this.damageActive = true;
        this.damageArmed = false;
        return true;
    }

    endShot() {
        this.damageArmed = false;
        this.damageActive = false;
        this.destructionWakeTicksRemaining = 0;
    }

    setTick(tick) {
        this.tick = tick;
    }

    beforeTick() {
        if (this.destructionWakeTicksRemaining <= 0) return;
        this.wakeDynamicBodies();
        this.destructionWakeTicksRemaining -= 1;
    }

    wakeAfterDestruction() {
        this.wakeDynamicBodies();
        this.destructionWakeTicksRemaining = DESTRUCTION_WAKE_TICKS;
    }

    wakeDynamicBodies() {
        for (const entity of this.context.entities.values()) {
            if (entity.destroyed) continue;
            for (const body of entity.bodies.values()) {
                if (body.isStatic || body.isSensor) continue;
                Sleeping.set(body.parent || body, false);
            }
        }
    }

    isBall(body) {
        return rootBody(body).plugin?.simulation?.kind === 'ball';
    }

    activateOnBallContact(pairs) {
        if (this.damageActive) return true;
        if (!this.damageArmed) return false;

        const hasBallContact = pairs.some((pair) => {
            const bodyA = rootBody(pair.bodyA);
            const bodyB = rootBody(pair.bodyB);
            if (bodyA.isSensor || bodyB.isSensor) return false;
            return this.isBall(bodyA) || this.isBall(bodyB);
        });

        if (hasBallContact) {
            this.activateDamage();
        }
        return this.damageActive;
    }

    onCollisionStart(event) {
        if (!this.activateOnBallContact(event.pairs)) return;

        const processedPairs = new Set();
        const strongestByTarget = new Map();

        for (const pair of event.pairs) {
            const bodyA = rootBody(pair.bodyA);
            const bodyB = rootBody(pair.bodyB);
            if (bodyA === bodyB) continue;

            const pairKey = bodyA.id < bodyB.id
                ? `${bodyA.id}:${bodyB.id}`
                : `${bodyB.id}:${bodyA.id}`;
            if (processedPairs.has(pairKey)) continue;
            processedPairs.add(pairKey);

            const entityA = this.context.bodyToEntity.get(bodyA.id);
            const entityB = this.context.bodyToEntity.get(bodyB.id);
            const speed = impactSpeed(bodyA, bodyB);

            this.consider(strongestByTarget, entityA, bodyB, speed);
            this.consider(strongestByTarget, entityB, bodyA, speed);
        }

        for (const hit of strongestByTarget.values()) this.applyHit(hit);
    }

    consider(hits, target, sourceBody, speed) {
        if (!target?.health || target.destroyed || speed < MIN_IMPACT_SPEED) return;
        const damageMultiplier = sourceMultiplier(sourceBody);
        const damage = speed * DAMAGE_PER_SPEED * damageMultiplier;
        if (damage <= 0) return;
        const current = hits.get(target.id);
        if (!current || damage > current.damage) {
            const sourceMetadata = rootBody(sourceBody).plugin?.simulation;
            hits.set(target.id, {
                target,
                damage,
                damageMultiplier,
                speed,
                sourceEntityId: sourceMetadata?.entityId ??
                    sourceMetadata?.id ?? null,
                sourceKind: sourceMetadata?.kind ?? 'environment'
            });
        }
    }

    applyHit({
        target,
        damage,
        damageMultiplier,
        speed,
        sourceEntityId,
        sourceKind
    }) {
        const hpBefore = target.health.current;
        target.health.current = Math.max(0, target.health.current - damage);
        this.events.push({
            tick: this.tick,
            type: 'damage',
            entity_id: target.id,
            entity_kind: target.kind,
            source_entity_id: sourceEntityId,
            source_kind: sourceKind,
            amount: damage,
            impact_speed: speed,
            damage_multiplier: damageMultiplier,
            hp_before: hpBefore,
            hp: target.health.current
        });
        if (target.health.current > 0) return;

        this.events.push({
            tick: this.tick,
            type: target.kind === 'character' ? 'character_defeated' : 'object_destroyed',
            entity_id: target.id
        });
        this.context.destroyEntity(target.id);
        if (target.kind !== 'character') this.wakeAfterDestruction();
    }

    dispose() {
        this.endShot();
        Events.off(this.context.engine, 'collisionStart', this.onCollisionStart);
    }
}

