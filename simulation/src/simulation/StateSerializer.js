function round(value) {
    return Number(value.toFixed(6));
}

export class StateSerializer {
    serialize(context) {
        const entities = {};
        const bodies = {};
        for (const entity of context.entities.values()) {
            entities[entity.id] = {
                kind: entity.kind,
                tag: entity.tag,
                destroyed: entity.destroyed,
                hp: entity.health ? round(entity.health.current) : null,
                max_hp: entity.health ? round(entity.health.max) : null
            };
            for (const [bodyId, body] of entity.bodies) {
                bodies[bodyId] = {
                    x: round(body.position.x),
                    y: round(body.position.y),
                    angle: round(body.angle),
                    velocity: {
                        x: round(body.velocity.x),
                        y: round(body.velocity.y)
                    },
                    angular_velocity: round(body.angularVelocity),
                    is_sleeping: body.isSleeping
                };
            }
        }
        return { entities, bodies };
    }

    serializeSnapshot(context, previouslyDestroyedEntityIds = []) {
        const entities = {};
        const bodies = {};

        for (const entityId of previouslyDestroyedEntityIds) {
            entities[entityId] = { destroyed: true };
        }

        for (const entity of context.entities.values()) {
            if (entity.id === context.ball.id) continue;

            if (entity.destroyed) {
                entities[entity.id] = { destroyed: true };
                continue;
            }
            if (entity.health && entity.health.current < entity.health.max) {
                entities[entity.id] = { hp: round(entity.health.current) };
            }

            for (const body of entity.bodies.values()) {
                if (body.isStatic || body.isSensor) continue;
                const bodyId = body.plugin.simulation.id;
                bodies[bodyId] = {
                    x: round(body.position.x),
                    y: round(body.position.y),
                    angle: round(body.angle),
                    velocity: {
                        x: round(body.velocity.x),
                        y: round(body.velocity.y)
                    },
                    angular_velocity: round(body.angularVelocity),
                    is_sleeping: body.isSleeping
                };
            }
        }

        return { entities, bodies };
    }
}

