import Matter from 'matter-js';

const { Bodies, Body } = Matter;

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
        this.body.plugin.simulation = {
            id: config.id,
            kind: 'ball',
            dealsImpactDamage: true
        };
    }

    shoot(angle, power) {
        const speed = this.maxSpeed * Math.max(0, Math.min(1, power));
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

