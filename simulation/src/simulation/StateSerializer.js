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
            if (entity.destroyed) continue;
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

    serializeComparison(context) {
        const entities = [];
        const bodies = [];

        for (const entity of context.entities.values()) {
            if (entity.health) {
                entities.push({
                    id: entity.id,
                    kind: entity.kind,
                    destroyed: entity.destroyed === true,
                    hp: round(entity.health.current),
                    max_hp: round(entity.health.max)
                });
            }

            if (entity.destroyed) continue;
            for (const [bodyId, body] of entity.bodies) {
                if (body.isStatic || body.isSensor) continue;
                bodies.push({
                    id: bodyId,
                    x: round(body.position.x),
                    y: round(body.position.y),
                    angle: round(body.angle),
                    velocity_x: round(body.velocity.x),
                    velocity_y: round(body.velocity.y),
                    angular_velocity: round(body.angularVelocity),
                    is_sleeping: body.isSleeping === true
                });
            }
        }

        entities.sort((left, right) => left.id.localeCompare(right.id));
        bodies.sort((left, right) => left.id.localeCompare(right.id));
        return { entities, bodies };
    }
}

