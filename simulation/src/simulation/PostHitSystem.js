import Matter from 'matter-js';

const { Events } = Matter;

export class PostHitSystem {
    constructor(context, events) {
        this.context = context;
        this.events = events;
        this.tick = 0;
        this.hit = false;
        this.postCollider = context.bodiesByExternalId.get(
            'goal:post-collider'
        ) ?? null;
        this.onCollision = this.onCollision.bind(this);

        if (this.postCollider) {
            Events.on(context.engine, 'collisionStart', this.onCollision);
        }
    }

    setTick(tick) {
        this.tick = tick;
    }

    onCollision(event) {
        if (this.hit) return;

        for (const pair of event.pairs) {
            const bodyA = pair.bodyA.parent || pair.bodyA;
            const bodyB = pair.bodyB.parent || pair.bodyB;
            const hasBallAndPost =
                (bodyA === this.context.ball.body &&
                    bodyB === this.postCollider) ||
                (bodyB === this.context.ball.body &&
                    bodyA === this.postCollider);

            if (hasBallAndPost) {
                this.hit = true;
                this.events.push({ tick: this.tick, type: 'post_hit' });
                return;
            }
        }
    }

    dispose() {
        if (!this.postCollider) return;
        Events.off(this.context.engine, 'collisionStart', this.onCollision);
    }
}
