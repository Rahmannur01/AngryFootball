import Matter from 'matter-js';
import { BOMB_CENTER_SYNC_RULES } from '../config.js';

const { Body, Sleeping } = Matter;

const BOOST_MULTIPLIER = 1.4;
const BOMB_FORCE = 0.37;
const BOMB_RADIUS = 300;

export class ShotAbilitySystem {
    constructor(
        context,
        healthSystem,
        shot,
        stepMs,
        events,
        clientBombDiagnostic = null
    ) {
        this.context = context;
        this.healthSystem = healthSystem;
        this.shot = shot;
        this.stepMs = stepMs;
        this.events = events;
        this.clientBombDiagnostic = clientBombDiagnostic;
        this.activated = false;
    }

    beginShot() {
        if (this.shot.type !== 'boost') return;
        this.context.ball.boost(BOOST_MULTIPLIER);
        this.activated = true;
        this.events.push({
            tick: 0,
            type: 'ability_activated',
            ability: 'boost'
        });
    }

    update(tick) {
        if (this.shot.type !== 'bomb' || this.activated) return;
        // Квантуем пользовательское время до ближайшего следующего шага.
        // Максимальная отметка 20 секунд при этом успевает выполниться на
        // последнем допустимом тике симуляции.
        const elapsedAtTick = tick * this.stepMs;
        if (elapsedAtTick < this.shot.abilityActivationMs) return;

        this.activateBomb(tick);
    }

    hasPendingAbility() {
        return this.shot.type === 'bomb' && !this.activated;
    }

    activateBomb(tick) {
        const ballBody = this.context.ball.body;
        const serverBallCenter = { ...ballBody.position };
        const clientCenter = this.clientBombDiagnostic;
        const centerDifference = clientCenter
            ? Math.hypot(
                clientCenter.x - serverBallCenter.x,
                clientCenter.y - serverBallCenter.y
            )
            : null;
        const useClientCenter = clientCenter?.tick === tick &&
            centerDifference <=
                BOMB_CENTER_SYNC_RULES.maxClientCenterDifferencePx;
        const center = useClientCenter
            ? { x: clientCenter.x, y: clientCenter.y }
            : serverBallCenter;
        this.healthSystem.activateDamage();

        for (const entity of this.context.entities.values()) {
            if (entity.destroyed) continue;
            for (const body of entity.bodies.values()) {
                if (body === ballBody || body.isStatic || body.isSensor) {
                    continue;
                }

                const dx = body.position.x - center.x;
                const dy = body.position.y - center.y;
                const distance = Math.hypot(dx, dy);
                if (distance >= BOMB_RADIUS) continue;

                const strength = BOMB_FORCE * (1 - distance / BOMB_RADIUS);
                const directionX = distance > 0 ? dx / distance : 0;
                const directionY = distance > 0 ? dy / distance : -1;

                Sleeping.set(body, false);
                Body.applyForce(body, body.position, {
                    x: directionX * strength,
                    y: directionY * strength
                });
            }
        }

        this.context.deactivateBall();
        this.activated = true;
        this.events.push({
            tick,
            type: 'ability_activated',
            ability: 'bomb',
            x: center.x,
            y: center.y
        });
    }
}
