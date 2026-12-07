import Matter from 'matter-js';

const { Bodies, Body, Sleeping } = Matter;

const DEFAULT_PHYSICS = Object.freeze({
    friction: 0.1,
    frictionStatic: 0.5,
    frictionAir: 0.01,
    restitution: 0.7,
    density: 0.001
});

export class Ball {
    constructor(config) {
        this.id = config.id;
        this.maxSpeed = config.maxSpeed;
        this.body = Bodies.circle(config.x, config.y, config.radius, {
            ...DEFAULT_PHYSICS,
            ...config.physics,
            label: `ball:${config.id}`
        });
        const scale = config.scale ?? { x: 1, y: 1 };
        if (scale.x !== 1 || scale.y !== 1) {
            // Match Phaser Matter Game Object#setScale, which updates scaleX
            // and then scaleY through two independent property setters.
            Body.scale(this.body, 1, 1);
            Body.scale(this.body, scale.x, 1);
            Body.scale(this.body, 1 / scale.x, 1);
            Body.scale(this.body, scale.x, scale.y);
        }
        this.body.plugin.simulation = {
            id: config.id,
            kind: 'ball',
            dealsImpactDamage: true
        };
    }

    shoot(angle, power) {
        const speed = this.maxSpeed * Math.max(0, Math.min(1, power));
        Sleeping.set(this.body, false);
        Body.setVelocity(this.body, {
            x: Math.cos(angle) * speed,
            y: Math.sin(angle) * speed
        });
        Body.setAngularVelocity(this.body, speed * 0.01);
    }

    boost(multiplier = 1.4) {
        Body.setVelocity(this.body, {
            x: this.body.velocity.x * multiplier,
            y: this.body.velocity.y * multiplier
        });
    }
}

