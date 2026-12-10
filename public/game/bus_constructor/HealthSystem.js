const DESTRUCTIBLE_PROFILES = Object.freeze({
    destructible_barrel: Object.freeze({
        material: 'barrel',
        maxHp: 2.3
    }),
    destructible_wood: Object.freeze({
        material: 'wood',
        maxHp: 3.5
    }),
    destructible_stone: Object.freeze({
        material: 'stone',
        maxHp: 4.7
    })
});

// Здоровье всех физических целей и отображение HP персонажей.
class HealthSystem {
    static MIN_IMPACT_SPEED = 0.3;
    static DAMAGE_PER_SPEED = 0.06;
    static MAX_DIAGNOSTIC_EVENTS = 500;
    static SOURCE_DAMAGE_MULTIPLIERS = Object.freeze({
        ball: 1.0,
        character: 0.80,
        destructible: 0.55,
        environment: 0.35
    });

    constructor(scene, {
        onDeath = () => { },
        onDamage = () => { },
        onDestructibleDestroyed = ({ object }) => object.destroy()
    } = {}) {
        this.scene = scene;
        this.onDeath = onDeath;
        this.onDamage = onDamage;
        this.onDestructibleDestroyed = onDestructibleDestroyed;
        this.targets = new Map();
        this.sourceDiagnosticIds = new WeakMap();
        this.damageArmed = false;
        this.damageActive = false;
        this.shotContext = null;
        this.collisionHandler = this.onCollision.bind(this);
        this.scene.matter.world.on('collisionstart', this.collisionHandler);
    }

    beginShot(shot = null) {
        this.damageArmed = true;
        this.damageActive = false;
        this.shotContext = {
            sequence: shot?.sequence ?? null,
            startedPhysicsAt:
                this.scene.matter.world.engine?.timing?.timestamp ?? 0,
            events: []
        };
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

    getTargetDiagnosticId(target) {
        if (target?.diagnosticId) return target.diagnosticId;
        if (target?.kind === 'character') {
            if (target.entry?.isGoalkeeper) return 'goalkeeper';
            if (Number.isInteger(target.entry?.footballerId)) {
                return `footballer:${target.entry.footballerId}`;
            }
        }
        return target?.name || target?.kind || 'unknown';
    }

    getDiagnosticClock() {
        if (!this.shotContext) {
            return { tick: null, simulatedMs: null };
        }

        const timestamp =
            this.scene.matter.world.engine?.timing?.timestamp ??
            this.shotContext.startedPhysicsAt;
        const simulatedMs = Math.max(
            0,
            timestamp - this.shotContext.startedPhysicsAt
        );
        return {
            tick: Math.round(simulatedMs / (1000 / 60)),
            simulatedMs: Number(simulatedMs.toFixed(3))
        };
    }

    getDiagnosticTrace(preparation) {
        if (this.shotContext?.sequence !== 1) return null;
        return {
            sequence: 1,
            preparation_ticks: preparation?.ticks,
            preparation_status: preparation?.status,
            events: this.shotContext.events.map(event => ({ ...event }))
        };
    }

    getRootBody(body) {
        return body?.parent || body;
    }

    getSourceDamageMultiplier(body) {
        if (!body || body.dealsImpactDamage === false) return 0;
        if (body.gameObject?.name === 'Ball') {
            return HealthSystem.SOURCE_DAMAGE_MULTIPLIERS.ball;
        }

        const sourceTarget = this.targets.get(body);
        return HealthSystem.SOURCE_DAMAGE_MULTIPLIERS[sourceTarget?.kind] ??
            HealthSystem.SOURCE_DAMAGE_MULTIPLIERS.environment;
    }

    getSourceDiagnosticId(body) {
        const rootBody = this.getRootBody(body);
        if (!rootBody) return null;
        if (this.isBallBody(rootBody)) return 'ball';
        const target = this.targets.get(rootBody);
        if (target) return this.getTargetDiagnosticId(target);
        const diagnosticId = this.sourceDiagnosticIds.get(rootBody);
        if (diagnosticId) return diagnosticId;
        return rootBody.gameObject?.name || rootBody.label || null;
    }

    registerSourceBodies(objects, busKey = null) {
        Object.entries(objects || {}).forEach(([name, object]) => {
            const rootBody = this.getRootBody(object?.body);
            if (!rootBody) return;
            this.sourceDiagnosticIds.set(
                rootBody,
                busKey ? `bus:${busKey}:${name}` : `bus-object:${name}`
            );
        });
    }

    isBallBody(body) {
        return body?.gameObject?.name === 'Ball';
    }

    activateOnBallContact(pairs) {
        if (this.damageActive) return true;
        if (!this.damageArmed) return false;

        const hasBallContact = pairs.some(({ bodyA, bodyB }) => {
            const rootBodyA = this.getRootBody(bodyA);
            const rootBodyB = this.getRootBody(bodyB);
            if (!rootBodyA || !rootBodyB ||
                rootBodyA.isSensor || rootBodyB.isSensor) {
                return false;
            }

            return this.isBallBody(rootBodyA) ||
                this.isBallBody(rootBodyB);
        });

        if (hasBallContact) this.activateDamage();
        return this.damageActive;
    }

    registerCharacter(entry, maxHp = 2) {
        const bodies = entry.player.getBodies?.() || [entry.player.sprite.body];

        return this.registerTarget({
            bodies,
            kind: 'character',
            entry,
            diagnosticId: entry.isGoalkeeper
                ? 'goalkeeper'
                : `footballer:${entry.footballerId}`,
            maxHp,
            showHealthBar: true
        });
    }

    registerDestructibles(objects, busKey = null) {
        let registeredCount = 0;

        Object.entries(objects || {}).forEach(([name, object]) => {
            const profile = DESTRUCTIBLE_PROFILES[object?.tag];
            if (!profile || !object.body) return;

            const registered = this.registerTarget({
                body: object.body,
                kind: 'destructible',
                name,
                diagnosticId: busKey
                    ? `bus:${busKey}:${name}`
                    : `bus-object:${name}`,
                object,
                profile,
                maxHp: profile.maxHp,
                showHealthBar: false
            });

            if (registered) registeredCount += 1;
        });

        return registeredCount;
    }

    registerTarget({
        body = null,
        bodies = null,
        kind,
        entry = null,
        name = null,
        diagnosticId = null,
        object = null,
        profile = null,
        maxHp,
        showHealthBar = false
    }) {
        const rootBodies = [...new Set((bodies || [body])
            .map(item => this.getRootBody(item))
            .filter(Boolean))];
        if (rootBodies.length === 0 ||
            rootBodies.some(item => this.targets.has(item)) ||
            maxHp <= 0) {
            return false;
        }

        const bar = showHealthBar
            ? this.scene.add.graphics().setDepth(20)
            : null;

        const target = {
            kind,
            entry,
            name,
            diagnosticId,
            object,
            profile,
            hp: maxHp,
            maxHp,
            bar,
            bodies: new Set(rootBodies),
            pendingDestroyed: false,
            collisionFilters: new Map()
        };

        rootBodies.forEach(rootBody => this.targets.set(rootBody, target));

        return true;
    }

    unregisterTarget(target) {
        target.bodies.forEach(body => this.targets.delete(body));
        target.collisionFilters.clear();
        target.bar?.destroy();
    }

    getTargets() {
        return [...new Set(this.targets.values())];
    }

    getTarget(entityId) {
        return this.getTargets().find(
            target => this.getTargetDiagnosticId(target) === entityId
        ) || null;
    }

    isBodyPending(body) {
        return Boolean(this.targets.get(this.getRootBody(body))?.pendingDestroyed);
    }

    setTargetVisible(target, visible) {
        const gameObjects = target.kind === 'character'
            ? target.entry?.player?.getSprites?.() || []
            : [target.object];
        gameObjects.forEach(gameObject => gameObject?.setVisible?.(visible));
        target.bar?.setVisible(visible);
    }

    markPendingDestroyed(target) {
        if (!target || target.pendingDestroyed) return false;

        const { Body, Sleeping } = Phaser.Physics.Matter.Matter;
        target.pendingDestroyed = true;
        target.bodies.forEach(body => {
            target.collisionFilters.set(body, { ...body.collisionFilter });
            body.collisionFilter.mask = 0;
            Body.setVelocity(body, { x: 0, y: 0 });
            Body.setAngularVelocity(body, 0);
            Sleeping.set(body, true);
        });
        this.setTargetVisible(target, false);
        return true;
    }

    restoreTarget(target, hp) {
        if (!target || !Number.isFinite(hp) || hp <= 0 || hp > target.maxHp) {
            return false;
        }

        target.hp = hp;
        target.bodies.forEach(body => {
            const collisionFilter = target.collisionFilters.get(body);
            if (collisionFilter) {
                body.collisionFilter.group = collisionFilter.group;
                body.collisionFilter.category = collisionFilter.category;
                body.collisionFilter.mask = collisionFilter.mask;
            }
        });
        target.collisionFilters.clear();
        target.pendingDestroyed = false;
        this.setTargetVisible(target, true);
        return true;
    }

    finalizeTarget(target) {
        if (!target) return false;
        this.unregisterTarget(target);
        return true;
    }

    onCollision(event) {
        if (!this.activateOnBallContact(event.pairs)) return;

        const processedPairs = new Set();
        const strongestImpacts = new Map();

        event.pairs.forEach(({ bodyA, bodyB, collision }) => {
            const rootBodyA = this.getRootBody(bodyA);
            const rootBodyB = this.getRootBody(bodyB);
            if (!rootBodyA || !rootBodyB || rootBodyA === rootBodyB) return;

            // Составные Matter-тела могут создать несколько пар для одного удара.
            const pairKey = rootBodyA.id < rootBodyB.id
                ? `${rootBodyA.id}:${rootBodyB.id}`
                : `${rootBodyB.id}:${rootBodyA.id}`;
            if (processedPairs.has(pairKey)) return;
            processedPairs.add(pairKey);

            const impactSpeed = Math.hypot(
                rootBodyA.velocity.x - rootBodyB.velocity.x,
                rootBodyA.velocity.y - rootBodyB.velocity.y
            );
            if (impactSpeed <= HealthSystem.MIN_IMPACT_SPEED) return;

            const impactPoint = collision?.supports?.[0] || null;
            [
                { body: rootBodyA, source: rootBodyB },
                { body: rootBodyB, source: rootBodyA }
            ].forEach(({ body, source }) => {
                const damageMultiplier =
                    this.getSourceDamageMultiplier(source);
                if (damageMultiplier <= 0) return;

                const target = this.targets.get(body);
                const previous = strongestImpacts.get(target);
                const damage = impactSpeed * damageMultiplier;
                if (!target || previous?.damage >= damage) return;

                strongestImpacts.set(target, {
                    body,
                    sourceBody: source,
                    impactSpeed,
                    damageMultiplier,
                    damage,
                    impactPoint
                });
            });
        });

        strongestImpacts.forEach(({
            body,
            sourceBody,
            impactSpeed,
            damageMultiplier,
            impactPoint
        }) => this.applyImpactDamage(
            body,
            impactSpeed,
            impactPoint,
            damageMultiplier,
            sourceBody
        ));
    }

    applyImpactDamage(
        body,
        impactSpeed,
        impactPoint = null,
        damageMultiplier = 1,
        sourceBody = null
    ) {
        const rootBody = this.getRootBody(body);
        const target = this.targets.get(rootBody);
        const damage = impactSpeed * HealthSystem.DAMAGE_PER_SPEED *
            damageMultiplier;
        const applied = this.applyDamage(
            body,
            damage,
            impactPoint
        );
        if (
            applied &&
            target &&
            this.shotContext?.sequence === 1 &&
            this.shotContext.events.length < HealthSystem.MAX_DIAGNOSTIC_EVENTS
        ) {
            this.shotContext.events.push({
                tick: this.getDiagnosticClock().tick,
                entity_id: this.getTargetDiagnosticId(target),
                source_id: this.getSourceDiagnosticId(sourceBody),
                impact_speed: Number(impactSpeed.toFixed(6)),
                damage: Number(damage.toFixed(6)),
                destroyed: target.pendingDestroyed === true
            });
        }
        return applied;
    }

    applyDamage(body, amount, impactPoint = null) {
        const rootBody = this.getRootBody(body);
        const target = this.targets.get(rootBody);
        if (!target || target.pendingDestroyed ||
            !Number.isFinite(amount) || amount <= 0) return false;

        target.hp = Math.max(0, target.hp - amount);
        if (target.hp > 0) {
            this.onDamage(target, amount, impactPoint);
            return true;
        }

        // Локальная смерть является только прогнозом до ответа сервера.
        // Тела и constraints сохраняются, чтобы объект можно было вернуть без
        // полной пересборки сцены.
        this.markPendingDestroyed(target);

        if (target.kind === 'character') {
            this.onDeath(target.entry);
        } else {
            this.onDestructibleDestroyed(target);
        }

        return true;
    }

    update() {
        new Set(this.targets.values()).forEach(({
            entry,
            hp,
            maxHp,
            bar,
            pendingDestroyed
        }) => {
            if (!bar || !entry || pendingDestroyed) return;

            const bounds = entry.player.getBounds?.() ||
                entry.player.sprite.getBounds();
            const width = 40;
            const height = 6;
            const x = bounds.centerX - width / 2;
            const y = bounds.top - 15;
            const ratio = Phaser.Math.Clamp(hp / maxHp, 0, 1);
            const color = ratio > 0.5 ? 0x00ff00 : 0xffaa00;

            bar.clear();
            bar.fillStyle(0x000000, 0.6);
            bar.fillRect(x, y, width, height);
            bar.fillStyle(color, 1);
            bar.fillRect(x, y, width * ratio, height);
        });
    }

    destroy() {
        this.endShot();
        this.shotContext = null;
        this.scene.matter.world.off('collisionstart', this.collisionHandler);
        new Set(this.targets.values()).forEach(({ bar }) => bar?.destroy());
        this.targets.clear();
    }
}
