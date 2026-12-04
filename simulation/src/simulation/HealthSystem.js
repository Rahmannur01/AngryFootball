import Matter from 'matter-js';

const { Events } = Matter;

const MIN_IMPACT_SPEED = 0.3;
const DAMAGE_PER_SPEED = 0.06;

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
    }

    setTick(tick) {
        this.tick = tick;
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
        const damage = speed * DAMAGE_PER_SPEED * sourceMultiplier(sourceBody);
        if (damage <= 0) return;
        const current = hits.get(target.id);
        if (!current || damage > current.damage) hits.set(target.id, { target, damage, speed });
    }

    applyHit({ target, damage, speed }) {
        target.health.current = Math.max(0, target.health.current - damage);
        this.events.push({
            tick: this.tick,
            type: 'damage',
            entity_id: target.id,
            amount: damage,
            impact_speed: speed,
            hp: target.health.current
        });
        if (target.health.current > 0) return;

        this.events.push({
            tick: this.tick,
            type: target.kind === 'character' ? 'character_defeated' : 'object_destroyed',
            entity_id: target.id
        });
        this.context.destroyEntity(target.id);
    }

    dispose() {
        this.endShot();
        Events.off(this.context.engine, 'collisionStart', this.onCollisionStart);
    }
}

