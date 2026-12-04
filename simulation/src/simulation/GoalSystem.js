import Matter from 'matter-js';

const { Bodies, Composite, Events } = Matter;

export class GoalSystem {
    constructor(context, config, events) {
        this.context = context;
        this.config = config;
        this.events = events;
        this.tick = 0;
        this.scored = false;
        this.sensor = null;
        this.onCollision = this.onCollision.bind(this);

        if (config) {
            const { sensor } = config;
            this.sensor = Bodies.rectangle(sensor.x, sensor.y, sensor.width, sensor.height, {
                isStatic: true,
                isSensor: true,
                label: 'goal-sensor'
            });
            Composite.add(context.engine.world, this.sensor);
            Events.on(context.engine, 'collisionStart', this.onCollision);
            Events.on(context.engine, 'collisionActive', this.onCollision);
        }
    }

    setTick(tick) {
        this.tick = tick;
    }

    onCollision(event) {
        if (this.scored) return;
        for (const pair of event.pairs) {
            const hasBallAndSensor =
                (pair.bodyA === this.context.ball.body && pair.bodyB === this.sensor) ||
                (pair.bodyB === this.context.ball.body && pair.bodyA === this.sensor);
            if (hasBallAndSensor && this.hasCompletelyCrossedLine()) {
                this.scored = true;
                this.events.push({ tick: this.tick, type: 'goal' });
                return;
            }
        }
    }

    hasCompletelyCrossedLine() {
        const ball = this.context.ball.body;
        const inGoalMouth = ball.bounds.min.y >= this.sensor.bounds.min.y &&
            ball.position.y <= this.sensor.bounds.max.y;
        if (!inGoalMouth) return false;

        if (this.config.direction === 'right') {
            return ball.bounds.min.x >= this.config.lineX && ball.velocity.x > 0;
        }
        return ball.bounds.max.x <= this.config.lineX && ball.velocity.x < 0;
    }

    dispose() {
        if (!this.sensor) return;
        Events.off(this.context.engine, 'collisionStart', this.onCollision);
        Events.off(this.context.engine, 'collisionActive', this.onCollision);
    }
}

