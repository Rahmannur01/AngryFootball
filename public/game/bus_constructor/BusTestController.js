// Жизненный цикл теста. Эффекты пока подключаются через сцену.
class BusTestController {
    static MAX_SHOT_COUNT = 10;
    static MAX_BOMB_SHOT = 3;
    static MAX_BOOST_SHOT = 3;
    static PREPARATION_MAX_TICKS = 60;
    static PREPARATION_SETTLED_TICKS = 30;
    static PHYSICS_STEP_MS = 1000 / 60;
    static SHOT_MAX_TICKS = 1200;
    static SHOT_SETTLED_TICKS = 30;
    static DESTRUCTION_WAKE_TICKS = 3;
    static SHOT_SAVE_MAX_ATTEMPTS = 3;
    static SHOT_SAVE_RETRY_DELAY_MS = 2000;

    constructor(scene, {
        lineup,
        busManager,
        camera,
        ui,
        goal,
        requiredPlayers = 10,
        onBeforeBallReturn = () => { },
        onShotSaveFailed = () => { }
    }) {
        this.scene = scene;
        this.lineup = lineup;
        this.busManager = busManager;
        this.camera = camera;
        this.ui = ui;
        this.goal = goal;
        this.requiredPlayers = requiredPlayers;
        this.onBeforeBallReturn = onBeforeBallReturn;
        this.onShotSaveFailed = onShotSaveFailed;
        this.active = false;
        this.ball = null;
        this.ballControls = null;
        this.health = null;
        this.goalkeeper = null;
        this.particles = null;
        this.snapshot = null;
        this.allDynamicObjects = null;
        this.isShotAbilityUsed = false;
        this.goalScored = false;
        this.previousGoalBallState = null;
        this.postHit = false;
        this.goalsScored = 0;
        this.currentShot = null;
        this.shotStartedAt = null;
        this.isCompletingShot = false;
        this.completionRetryTimer = null;
        this.shotSaveAttempts = 0;
        this.goalCollisionHandler = this.onGoalCollision.bind(this);
        this.shotUsed = BusTestController.MAX_SHOT_COUNT;
        this.destructionWakeTicksRemaining = 0;
        this.preparation = null;
        this.authoritativeDestroyedIds = new Set();
        this.preparationUpdateHandler =
            this.onPreparationUpdate.bind(this);
        this.shotPhysicsUpdateHandler =
            this.onShotPhysicsUpdate.bind(this);
        this.beforePhysicsUpdateHandler =
            this.onBeforePhysicsUpdate.bind(this);
        this.shotPhysics = null;

        this.specialShotsLeft = {
            boost: BusTestController.MAX_BOOST_SHOT,
            bomb: BusTestController.MAX_BOMB_SHOT
        };
    }

    start() {
        if (this.active || this.lineup.count < this.requiredPlayers) return false;
        this.snapshot = this.lineup.snapshot();
        this.active = true;

        try {
            this.ui.setTestMode(true);
            Object.values(this.busManager.getObjects() || {}).forEach(obj => {
                if (obj.tag === 'add_player_button') {
                    obj.setVisible(false);
                    obj.disableInteractive();
                }
            });
            this.ui.clearSelection();
            this.lineup.clearSeatSelection();

            this.ball = new Ball(this.scene, { x: 350, y: 900 });
            this.scene.matter.world.on(
                'collisionstart',
                this.goalCollisionHandler
            );
            this.scene.matter.world.on(
                'collisionactive',
                this.goalCollisionHandler
            );
            this.scene.matter.world.on(
                'afterupdate',
                this.shotPhysicsUpdateHandler
            );
            this.scene.matter.world.on(
                'beforeupdate',
                this.beforePhysicsUpdateHandler
            );
            this.goalkeeper = new Goalkeeper(this.scene, {
                x: this.goal.sprite.x - 150,
                y: 846,
                scale: 0.17,
                teamColor: 0xb066de
            });

            this.camera.stopFollow();
            this.camera.setZoomMultiplier(1, true);
            this.camera.focusOnObject(this.ball.sprite);
            this.camera.follow(this.ball.sprite);

            this.ballControls = new BallInputController(this.scene, this.ball, {
                onRelease: () => this.camera.resetZoom(),
                onShot: this.onShotAction.bind(this),
                onAbilityAction: this.onAbilityAction.bind(this)
            });

            this.particles = new ParticleEffects(this.scene);
            this.health = new HealthSystem(this.scene, {
                onDeath: (entry) => this.onCharacterDeath(entry),
                onDamage:
                    (target, damage, point) =>
                        this.onTargetDamaged(target, damage, point),
                onDestructibleDestroyed:
                    (target) => this.onDestructibleDestroyed(target)
            });
            this.lineup.getPlayers()
                .forEach(entry => this.health.registerCharacter(entry));
            this.lineup.setPlayersSleepThreshold();
            this.health.registerCharacter({
                player: this.goalkeeper,
                isGoalkeeper: true
            });
            this.health.registerSourceBodies(
                this.busManager.getObjects(),
                this.busManager.getCurrentKey()
            );
            this.health.registerDestructibles(
                this.busManager.getObjects(),
                this.busManager.getCurrentKey()
            );
            this.health.update();
            this.beginPreparation(1);

            this.isShotAbilityUsed = false;
            this.goalScored = false;
            this.previousGoalBallState = null;
            this.postHit = false;
            this.shotSaveAttempts = 0;
            this.goalsScored = 0;

            this.shotUsed = BusTestController.MAX_SHOT_COUNT;
            this.specialShotsLeft = {
                boost: BusTestController.MAX_BOOST_SHOT,
                bomb: BusTestController.MAX_BOMB_SHOT
            };
            this.ui.setActiveShotTypesPanel(true, this.specialShotsLeft);
            this.ui.setShootCount(this.shotUsed);
            this.ui.setGoalCount(this.goalsScored);
            this.ui.updateSpecialShotCount(this.specialShotsLeft);

            return true;
        } catch (error) {
            this.exit();
            throw error;
        }
    }

    exit() {
        if (!this.active) return false;
        const saved = this.snapshot || [];
        const key = this.busManager.getCurrentKey();
        this.clearResources();
        this.active = false;
        this.snapshot = null;

        this.shotUsed = BusTestController.MAX_SHOT_COUNT;
        this.goalsScored = 0;
        this.specialShotsLeft = {
            boost: BusTestController.MAX_BOOST_SHOT,
            bomb: BusTestController.MAX_BOMB_SHOT
        };
        this.ui.setShootCount(this.shotUsed);
        this.ui.setGoalCount(this.goalsScored);
        this.ui.setActiveShotTypesPanel(true, this.specialShotsLeft);
        this.ui.updateSpecialShotCount(this.specialShotsLeft);

        this.ui.setTestMode(false);
        this.scene.loadBus(key);
        this.ui.reloadPortraits();
        this.lineup.restore(saved, this.busManager.getObjects());
        this.ui.clearSelection();
        return true;
    }

    restart() {
        if (!this.active) return false;
        this.exit();
        return this.start();
    }

    update(delta) {
        this.ball?.update(delta);
        this.health?.update();
    }

    onShotPhysicsUpdate() {
        if (
            this.isCompletingShot ||
            !this.currentShot ||
            !this.ball?.hasBeenShot ||
            !this.shotPhysics
        ) return;

        this.checkGoalCrossing();
        this.shotPhysics.ticks += 1;
        if (this.isAnyObjectMoving()) {
            this.shotPhysics.settledTicks = 0;
        } else {
            this.shotPhysics.settledTicks += 1;
        }

        const settled = this.shotPhysics.settledTicks >=
            BusTestController.SHOT_SETTLED_TICKS;
        const reachedLimit = this.shotPhysics.ticks >=
            BusTestController.SHOT_MAX_TICKS;
        if (!settled && !reachedLimit) return;

        this.resetBall();
    }

    beginPreparation(sequence) {
        this.scene.matter.world.off(
            'afterupdate',
            this.preparationUpdateHandler
        );
        this.preparation = {
            active: true,
            sequence,
            ticks: 0,
            settledTicks: 0,
            status: null
        };
        this.ballControls?.setGameFinished(true);
        this.scene.matter.world.on(
            'afterupdate',
            this.preparationUpdateHandler
        );
    }

    onPreparationUpdate() {
        if (!this.preparation?.active || !this.active) return;

        this.preparation.ticks += 1;
        if (this.isAnyObjectMoving(0.05, 0.01, true)) {
            this.preparation.settledTicks = 0;
        } else {
            this.preparation.settledTicks += 1;
        }

        const settled = this.preparation.settledTicks >=
            BusTestController.PREPARATION_SETTLED_TICKS;
        const reachedLimit = this.preparation.ticks >=
            BusTestController.PREPARATION_MAX_TICKS;
        if (!settled && !reachedLimit) return;

        this.completePreparation(settled ? 'settled' : 'max_ticks');
    }

    completePreparation(status) {
        if (!this.preparation?.active) return;

        this.freezeDynamicBodies();

        this.scene.matter.world.off(
            'afterupdate',
            this.preparationUpdateHandler
        );
        this.preparation.active = false;
        this.preparation.status = status;
        this.ballControls?.setGameFinished(false);
    }

    getAllDynamicBodies(isPlayersIn = false) {
        const busBodies = Object.values(
            this.busManager.getObjects() || {}
        ).map(obj => obj.body);

        const playerBodies = isPlayersIn
            ? this.lineup.getPlayers().flatMap(entry => entry.player.getBodies())
            : [];
        const goalkeeperBodies = isPlayersIn
            ? this.goalkeeper?.getBodies?.() || []
            : [];

        return [
            ...busBodies,
            ...playerBodies,
            ...goalkeeperBodies,
            this.ball?.sprite.body,
        ].filter(body =>
            body &&
            !body.isStatic &&
            !body.isSensor &&
            !this.health?.isBodyPending(body)
        );
    }

    getDynamicObjects() {
        const nonLivingObjects = Object.values(
            this.busManager.getObjects() || {}
        ).filter(object => (
            object?.body &&
            !object.body.isStatic &&
            !object.body.isSensor &&
            !this.health?.isBodyPending(object.body)
        ));
        const footballers = [
            ...this.lineup.getPlayers().map(entry => entry?.player),
            this.goalkeeper
        ].filter(player => (
            player &&
            !player.destroyed &&
            !this.health?.isBodyPending(player.sprite.body)
        ));

        return {
            nonLivingObjects,
            footballers
        };
    }

    getShotStatistics() {
        const {
            nonLivingObjects,
            footballers
        } = this.getDynamicObjects();

        return {
            goalScored: this.goalScored,
            postHit: this.postHit,
            objectsCount: nonLivingObjects.length,
            footballersCount: footballers.length
        };
    }

    onAbilityAction() {
        if (!this.ball?.hasBeenShot || this.isShotAbilityUsed) return;
        if (this.currentShotType !== 'bomb' ||
            this.specialShotsLeft.bomb <= 0) return;

        const clock = this.health?.getDiagnosticClock?.();
        const activationTick = Number.isInteger(clock?.tick)
            ? clock.tick + 1
            : null;
        const used = this.explode();
        if (used) {
            this.currentShot.shot_type = 'bomb';
            // The click occurs after the current Matter update. The force
            // therefore first affects the next physics tick. Keep the full
            // floating-point value: rounding 1000 / 60 could defer the
            // server activation by one additional tick.
            this.currentShot.ability_activation_ms = activationTick !== null
                ? activationTick * BusTestController.PHYSICS_STEP_MS
                : Math.max(0, this.scene.time.now - this.shotStartedAt);
            this.ball.deactivate();
            this.specialShotsLeft.bomb -= 1;
            this.isShotAbilityUsed = true;
        }
        this.ui.updateSpecialShotCount(this.specialShotsLeft);
    }

    activateBoost() {
        if (this.currentShotType !== 'boost' ||
            this.specialShotsLeft.boost <= 0) return false;

        const used = this.ball.boost();
        if (!used) return false;

        this.particles.spawnBoostParticles(this.ball.sprite);
        this.specialShotsLeft.boost -= 1;
        this.isShotAbilityUsed = true;
        this.ui.updateSpecialShotCount(this.specialShotsLeft);

        return true;
    }

    explode(power = 0.37, radius = 300) {
        if (!this.ball?.hasBeenShot || power <= 0 || radius <= 0) {
            return false;
        }

        // Взрыв сам начинает фазу разрушения, даже если мяч ещё ни с чем
        // не столкнулся и будет удалён сразу после активации способности.
        this.health?.activateDamage();

        const { Body, Sleeping } = Phaser.Physics.Matter.Matter;
        const ballBody = this.ball.sprite.body;
        const center = { ...ballBody.position };

        for (const body of this.getAllDynamicBodies(true)) {
            if (body === ballBody) continue;

            const dx = body.position.x - center.x;
            const dy = body.position.y - center.y;
            const distance = Math.hypot(dx, dy);

            if (distance >= radius) continue;

            const strength = power * (1 - distance / radius);

            // При совпадении центров толкаем вверх.
            const directionX = distance > 0 ? dx / distance : 0;
            const directionY = distance > 0 ? dy / distance : -1;

            Sleeping.set(body, false);

            Body.applyForce(body, body.position, {
                x: directionX * strength,
                y: directionY * strength
            });
        }

        this.particles.spawnExplosionParticles(center.x, center.y);

        return true;
    }

    async resetBall() {
        if (this.isCompletingShot) return;

        const comparisonState = this.getComparisonState();
        this.currentShot.client_world = this.getClientWorldState(
            comparisonState
        );
        this.currentShot.client_trace =
            this.health?.getDiagnosticTrace?.(this.preparation) || null;
        // Stop the browser world before the HTTP request. Without this,
        // objects keep moving while the server has already serialized its
        // final state, so the next shot starts from two different worlds.
        this.freezeDynamicBodies();
        this.health?.endShot();
        const statistics = this.getShotStatistics();
        this.isCompletingShot = true;
        this.ballControls?.setGameFinished(true);
        this.shotSaveAttempts += 1;

        try {
            // Сервер получает завершённую команду удара непосредственно
            // перед визуальным возвратом мяча.
            const savedShot = await this.onBeforeBallReturn(
                statistics,
                this.currentShot
            );
            if (savedShot) {
                this.applyAuthoritativeShot(savedShot);
            } else {
                this.finalizePendingDestructions();
            }
        } catch (error) {
            console.error(
                `Не удалось сохранить удар, попытка ` +
                `${this.shotSaveAttempts}/` +
                `${BusTestController.SHOT_SAVE_MAX_ATTEMPTS}:`,
                error
            );
            if (
                this.shotSaveAttempts >=
                BusTestController.SHOT_SAVE_MAX_ATTEMPTS
            ) {
                this.completionRetryTimer?.remove(false);
                this.completionRetryTimer = null;
                this.finishShotAttempts();
                this.onShotSaveFailed(error);
                return;
            }
            this.completionRetryTimer?.remove(false);
            this.completionRetryTimer = this.scene.time.delayedCall(
                BusTestController.SHOT_SAVE_RETRY_DELAY_MS,
                () => {
                    this.completionRetryTimer = null;
                    this.isCompletingShot = false;
                }
            );
            return;
        }

        this.shotSaveAttempts = 0;

        if (!this.active || !this.ball) {
            this.isCompletingShot = false;
            return;
        }

        this.particles.stopBoostParticles();
        this.ball.reset();
        this.isShotAbilityUsed = false;
        this.goalScored = false;
        this.previousGoalBallState = null;
        this.postHit = false;
        this.currentShot = null;
        this.shotStartedAt = null;
        this.shotPhysics = null;
        this.isCompletingShot = false;

        if (this.shotUsed <= 0) {
            this.finishShotAttempts();
            return;
        }

        const nextSequence = BusTestController.MAX_SHOT_COUNT -
            this.shotUsed + 1;
        this.beginPreparation(nextSequence);
        this.ui.setActiveShotTypesPanel(
            true,
            this.specialShotsLeft
        );
    }

    onCharacterDeath(entry) {
        const sprite = entry.player.sprite;
        this.particles.spawnHitParticles(
            sprite.x,
            sprite.y,
            0xff0000,
            40
        );
    }

    onTargetDamaged(target, damage, impactPoint) {
        if (target.kind !== 'destructible' || damage < 0.05) return;

        const x = impactPoint?.x ?? target.object.x;
        const y = impactPoint?.y ?? target.object.y;

        this.particles.spawnMaterialImpact(
            x,
            y,
            target.profile.material,
            damage / target.maxHp
        );
    }

    onDestructibleDestroyed({ name, object, profile }) {
        this.particles.spawnMaterialDestruction(
            object.x,
            object.y,
            profile.material
        );
        this.wakeBodiesAfterDestruction();
    }

    getAuthoritativeBodyMap() {
        const bodies = new Map();
        const busKey = this.busManager.getCurrentKey();

        Object.entries(this.busManager.getObjects() || {})
            .forEach(([name, object]) => {
                const body = object?.body;
                if (!body || body.isStatic || body.isSensor) return;
                const entityId = `bus:${busKey}:${name}`;
                bodies.set(entityId, { body, entityId });
            });

        const addCharacter = (entityId, player) => {
            if (!player || player.destroyed) return;
            [
                ['body', player.sprite],
                ['leftArm', player.leftArm],
                ['rightArm', player.rightArm]
            ].forEach(([partName, part]) => {
                if (part?.body) {
                    bodies.set(`${entityId}:${partName}`, {
                        body: part.body,
                        entityId
                    });
                }
            });
        };

        this.lineup.getPlayers().forEach(entry => {
            addCharacter(`footballer:${entry.footballerId}`, entry.player);
        });
        addCharacter('goalkeeper', this.goalkeeper);
        return bodies;
    }

    getComparisonState() {
        const round = value => Number(value.toFixed(6));
        const targets = this.health?.getTargets?.() || [];
        const targetById = new Map(targets.map(target => [
            this.health.getTargetDiagnosticId(target),
            target
        ]));
        const entities = targets
            .map(target => ({
                id: this.health.getTargetDiagnosticId(target),
                kind: target.kind,
                destroyed: target.pendingDestroyed === true,
                hp: round(target.hp),
                max_hp: round(target.maxHp)
            }))
            .sort((left, right) => left.id.localeCompare(right.id));
        const bodyEntries = [...this.getAuthoritativeBodyMap().entries()];

        if (this.ball?.isActive && this.ball.sprite?.body) {
            bodyEntries.push(['ball', {
                body: this.ball.sprite.body,
                entityId: 'ball'
            }]);
        }

        const bodies = bodyEntries
            .filter(([, { entityId }]) =>
                !targetById.get(entityId)?.pendingDestroyed
            )
            .map(([id, { body }]) => ({
                id,
                x: round(body.position.x),
                y: round(body.position.y),
                angle: round(body.angle),
                velocity_x: round(body.velocity.x),
                velocity_y: round(body.velocity.y),
                angular_velocity: round(body.angularVelocity),
                is_sleeping: body.isSleeping === true
            }))
            .sort((left, right) => left.id.localeCompare(right.id));

        return { entities, bodies };
    }

    getClientWorldState(comparisonState = this.getComparisonState()) {
        return {
            sequence: this.currentShot?.sequence ?? null,
            entities: Object.fromEntries(
                comparisonState.entities.map(entity => [
                    entity.id,
                    {
                        destroyed: entity.destroyed,
                        hp: entity.hp
                    }
                ])
            ),
            bodies: Object.fromEntries(
                comparisonState.bodies.map(body => [
                    body.id,
                    {
                        x: body.x,
                        y: body.y,
                        angle: body.angle
                    }
                ])
            )
        };
    }

    getInitialWorldState() {
        const bodies = this.getAuthoritativeBodyMap();
        if (this.ball?.sprite?.body) {
            bodies.set('ball', {
                body: this.ball.sprite.body,
                entityId: 'ball'
            });
        }

        return {
            sequence: this.currentShot?.sequence ?? null,
            bodies: Object.fromEntries([...bodies.entries()].map(
                ([id, { body }]) => [id, {
                    x: Number(body.position.x.toFixed(6)),
                    y: Number(body.position.y.toFixed(6)),
                    angle: Number(body.angle.toFixed(6)),
                    velocity_x: Number(body.velocity.x.toFixed(6)),
                    velocity_y: Number(body.velocity.y.toFixed(6)),
                    angular_velocity: Number(
                        body.angularVelocity.toFixed(6)
                    ),
                    is_sleeping: body.isSleeping === true,
                    position_prev_x: Number(
                        (body.positionPrev?.x ?? body.position.x).toFixed(6)
                    ),
                    position_prev_y: Number(
                        (body.positionPrev?.y ?? body.position.y).toFixed(6)
                    ),
                    angle_prev: Number(
                        (body.anglePrev ?? body.angle).toFixed(6)
                    ),
                    constraint_impulse_x: Number(
                        (body.constraintImpulse?.x ?? 0).toFixed(6)
                    ),
                    constraint_impulse_y: Number(
                        (body.constraintImpulse?.y ?? 0).toFixed(6)
                    ),
                    constraint_impulse_angle: Number(
                        (body.constraintImpulse?.angle ?? 0).toFixed(6)
                    )
                }]
            ))
        };
    }

    validateAuthoritativeState(state, bodyMap) {
        if (!state || state.sequence !== this.currentShot?.sequence) {
            throw new Error('Сервер вернул состояние другого удара');
        }

        const entityStates = state.entities || {};
        const bodyStates = state.bodies || {};
        const destroyedIds = new Set(
            Object.entries(entityStates)
                .filter(([, entityState]) => entityState.destroyed === true)
                .map(([entityId]) => entityId)
        );

        for (const [entityId, entityState] of Object.entries(entityStates)) {
            const target = this.health?.getTarget(entityId);
            if (entityState.destroyed === true) {
                if (!target && !this.authoritativeDestroyedIds.has(entityId)) {
                    throw new Error(
                        `Сервер уничтожил неизвестную сущность: ${entityId}`
                    );
                }
            } else if (entityState.hp !== undefined && !target) {
                throw new Error(
                    `Сервер вернул HP неизвестной сущности: ${entityId}`
                );
            }
        }

        for (const bodyId of Object.keys(bodyStates)) {
            if (!bodyMap.has(bodyId)) {
                throw new Error(`Сервер вернул неизвестное тело: ${bodyId}`);
            }
        }
        for (const [bodyId, { entityId }] of bodyMap) {
            if (!destroyedIds.has(entityId) && !bodyStates[bodyId]) {
                throw new Error(`Сервер не вернул состояние тела: ${bodyId}`);
            }
        }

        return { entityStates, bodyStates, destroyedIds };
    }

    finalizeDestruction(target, entityId, source = 'server') {
        if (!target.pendingDestroyed) {
            this.health.markPendingDestroyed(target);
            if (target.kind === 'character') {
                this.onCharacterDeath(target.entry);
            } else {
                this.onDestructibleDestroyed(target);
            }
        }

        this.health.finalizeTarget(target);
        if (target.kind === 'character') {
            if (target.entry.isGoalkeeper) {
                this.goalkeeper = null;
            } else {
                this.lineup.removeDestroyedPlayer(target.entry);
            }
            target.entry.player.destroy();
        } else {
            this.busManager.removeObject(target.name);
        }
        if (source === 'server') {
            this.authoritativeDestroyedIds.add(entityId);
        }
    }

    finalizePendingDestructions() {
        this.health.getTargets()
            .filter(target => target.pendingDestroyed)
            .forEach(target => this.finalizeDestruction(
                target,
                this.health.getTargetDiagnosticId(target),
                'browser'
            ));
    }

    reconcileGoal(savedShot) {
        const authoritativeGoal = savedShot.goal_scored === true;
        if (authoritativeGoal !== this.goalScored) {
            this.goalsScored = Math.max(
                0,
                this.goalsScored + (authoritativeGoal ? 1 : -1)
            );
            this.ui.setGoalCount(this.goalsScored);
            if (authoritativeGoal) this.ui.showGoalEffect?.();
        }
        this.goalScored = authoritativeGoal;
    }

    resetBodySolverState(body) {
        if (body.constraintImpulse) {
            body.constraintImpulse.x = 0;
            body.constraintImpulse.y = 0;
            body.constraintImpulse.angle = 0;
        }
        if (body.positionImpulse) {
            body.positionImpulse.x = 0;
            body.positionImpulse.y = 0;
        }
        if (body.force) {
            body.force.x = 0;
            body.force.y = 0;
        }
        body.torque = 0;
        body.totalContacts = 0;
    }

    applyAuthoritativeShot(savedShot) {
        if (!savedShot || typeof savedShot !== 'object') {
            throw new Error('Ответ серверной симуляции отсутствует');
        }
        this.reconcileGoal(savedShot);

        const state = savedShot.authoritative_state;
        if (!state) {
            if (savedShot.match_status === 'completed') return;
            throw new Error('Сервер не вернул состояние мира');
        }

        const bodyMap = this.getAuthoritativeBodyMap();
        const {
            entityStates,
            bodyStates,
            destroyedIds
        } = this.validateAuthoritativeState(state, bodyMap);

        for (const target of this.health.getTargets()) {
            const entityId = this.health.getTargetDiagnosticId(target);
            if (destroyedIds.has(entityId)) {
                this.finalizeDestruction(target, entityId);
                continue;
            }

            const hp = entityStates[entityId]?.hp ?? target.maxHp;
            this.health.restoreTarget(target, hp);
        }

        const { Body, Pairs, Sleeping } = Phaser.Physics.Matter.Matter;
        for (const [bodyId, bodyState] of Object.entries(bodyStates)) {
            const mapped = bodyMap.get(bodyId);
            if (!mapped || destroyedIds.has(mapped.entityId)) continue;
            const { body } = mapped;
            Body.setPosition(body, { x: bodyState.x, y: bodyState.y });
            Body.setAngle(body, bodyState.angle);
            Body.setVelocity(body, { x: 0, y: 0 });
            Body.setAngularVelocity(body, 0);
            this.resetBodySolverState(body);
            Sleeping.set(body, true);
        }
        const pairs = this.scene.matter.world.engine?.pairs;
        if (pairs && Pairs?.clear) Pairs.clear(pairs);

        const reconciled = this.getShotStatistics();
        const countsMatch =
            reconciled.objectsCount === savedShot.objects_remaining &&
            reconciled.footballersCount ===
                savedShot.footballers_remaining;

        if (!countsMatch) {
            throw new Error(
                'Компактное состояние сервера не совпадает с его статистикой'
            );
        }
    }

    wakeBodiesAfterDestruction() {
        this.wakeDynamicBodies();
        this.destructionWakeTicksRemaining =
            BusTestController.DESTRUCTION_WAKE_TICKS;
    }

    onBeforePhysicsUpdate() {
        if (!this.active || this.destructionWakeTicksRemaining <= 0) return;

        this.wakeDynamicBodies();
        this.destructionWakeTicksRemaining -= 1;
    }

    wakeDynamicBodies() {
        const { Sleeping } = Phaser.Physics.Matter.Matter;

        this.getAllDynamicBodies(true).forEach(body => {
            if (this.health?.isBodyPending(body)) return;
            Sleeping.set(body.parent || body, false);
        });
    }

    freezeDynamicBodies() {
        const { Body, Pairs, Sleeping } = Phaser.Physics.Matter.Matter;

        this.getAllDynamicBodies(true).forEach(body => {
            if (this.health?.isBodyPending(body)) return;
            Body.setVelocity(body, { x: 0, y: 0 });
            Body.setAngularVelocity(body, 0);
            this.resetBodySolverState(body);
            Sleeping.set(body.parent || body, true);
        });
        const pairs = this.scene.matter.world.engine?.pairs;
        if (pairs && Pairs?.clear) Pairs.clear(pairs);
    }

    resetShotSolverState() {
        const { Pairs } = Phaser.Physics.Matter.Matter;

        this.getAllDynamicBodies(true).forEach(body => {
            this.resetBodySolverState(body);
        });
        const pairs = this.scene.matter.world.engine?.pairs;
        if (pairs && Pairs?.clear) Pairs.clear(pairs);
    }

    onShotAction({ angle, power }) {
        if (this.shotUsed <= 0 || this.preparation?.active) return;

        // Aiming can run several idle Matter ticks after preparation and
        // rebuild warm contact pairs. The server shoots immediately after
        // clearing that cache, so reset only solver history here. Ball
        // velocity has already been assigned and must stay unchanged.
        this.resetShotSolverState();

        const sequence = BusTestController.MAX_SHOT_COUNT -
            this.shotUsed + 1;
        this.currentShot = {
            shot_key: window.crypto?.randomUUID?.() ??
                Phaser.Utils.String.UUID(),
            sequence,
            angle,
            power,
            shot_type: 'normal',
            ability_activation_ms: null,
            initial_world: null
        };
        if (sequence === 1) {
            this.currentShot.initial_world = this.getInitialWorldState();
        }
        this.previousGoalBallState = this.goal?.getBallGoalState(
            this.ball?.sprite?.body
        ) || null;
        this.shotSaveAttempts = 0;
        this.shotPhysics = {
            ticks: 0,
            settledTicks: 0
        };
        this.health?.beginShot(this.currentShot);
        this.shotStartedAt = this.scene.time.now;
        this.currentShotType = this.ui.getSelectedShotType();
        this.ui.setActiveShotTypesPanel(false, this.specialShotsLeft);
        this.isShotAbilityUsed = false;

        if (this.activateBoost()) {
            this.currentShot.shot_type = 'boost';
        }

        this.shotUsed = Math.max(0, this.shotUsed - 1);
        this.ui.setShootCount(this.shotUsed);
    }

    onGoalCollision(event) {
        if (!this.active || !this.ball?.hasBeenShot) return;

        const ballBody = this.ball.sprite.body;
        const postCollider = this.goal?.postCollider;
        const hasCollisionWith = (bodyA, bodyB, target) => {
            const rootBodyA = bodyA.parent || bodyA;
            const rootBodyB = bodyB.parent || bodyB;

            return (
                (rootBodyA === ballBody && rootBodyB === target) ||
                (rootBodyA === target && rootBodyB === ballBody)
            );
        };

        if (!this.postHit && event.pairs.some(({ bodyA, bodyB }) =>
            hasCollisionWith(bodyA, bodyB, postCollider))) {
            this.postHit = true;
        }
    }

    checkGoalCrossing() {
        const ballBody = this.ball?.sprite?.body;
        if (!ballBody || !this.ball?.isActive || !this.goal) return;

        const previous = this.previousGoalBallState;
        const current = this.goal.getBallGoalState(ballBody);
        this.previousGoalBallState = current;

        if (
            this.goalScored ||
            !this.goal.hasBallCrossedLine(previous, ballBody)
        ) return;

        this.goalScored = true;
        this.goalsScored += 1;
        this.ui.setGoalCount(this.goalsScored);
        this.ui.showGoalEffect?.();
    }

    finishShotAttempts() {
        this.shotUsed = 0;
        this.specialShotsLeft = {
            boost: 0,
            bomb: 0
        };

        this.ui.setShootCount(this.shotUsed);
        this.ui.updateSpecialShotCount(this.specialShotsLeft);
        this.ui.setActiveShotTypesPanel(false, this.specialShotsLeft);
        this.ballControls?.setGameFinished(true);
    }

    clearResources() {
        this.scene.matter.world.off(
            'afterupdate',
            this.preparationUpdateHandler
        );
        this.preparation = null;
        this.scene.matter.world.off(
            'collisionstart',
            this.goalCollisionHandler
        );
        this.scene.matter.world.off(
            'collisionactive',
            this.goalCollisionHandler
        );
        this.scene.matter.world.off(
            'afterupdate',
            this.shotPhysicsUpdateHandler
        );
        this.scene.matter.world.off(
            'beforeupdate',
            this.beforePhysicsUpdateHandler
        );
        this.destructionWakeTicksRemaining = 0;
        this.completionRetryTimer?.remove(false);
        this.completionRetryTimer = null;
        this.shotSaveAttempts = 0;
        this.isCompletingShot = false;
        this.currentShot = null;
        this.shotStartedAt = null;
        this.shotPhysics = null;
        this.health?.destroy();
        this.health = null;
        this.authoritativeDestroyedIds.clear();
        this.ballControls?.destroy();
        this.ballControls = null;
        this.particles?.destroy();
        this.particles = null;
        this.camera.stopFollow();
        if (this.camera.zoomTween) {
            this.camera.zoomTween.stop();
            this.camera.zoomTween = null;
        }
        this.goalkeeper?.destroy();
        this.goalkeeper = null;
        this.ball?.destroy();
        this.ball = null;
    }

    isAnyObjectMoving(
        speedThreshold = 0.05,
        angularThreshold = 0.01,
        includePlayers = false
    ) {
        return this.getAllDynamicBodies(includePlayers).some(body => {
            if (body.isSleeping) return false;

            const speed = Math.hypot(
                body.velocity.x,
                body.velocity.y
            );

            return speed > speedThreshold || Math.abs(body.angularVelocity) > angularThreshold;
        });
    }

    destroy() {
        if (this.active) this.clearResources();
        this.active = false;
        this.snapshot = null;
    }
}
