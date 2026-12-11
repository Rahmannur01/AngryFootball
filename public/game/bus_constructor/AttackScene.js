class AttackScene extends Phaser.Scene {
    static MAX_PLAYERS_COUNT = 10;

    constructor() {
        super({ key: 'AttackScene' });
    }

    init() {
        const match = window.ATTACK_MATCH;
        if (!match?.defense) {
            throw new Error('Данные защиты противника не загружены');
        }

        this.busKey = Object.keys(window.SCENES_DATA || {}).find(
            key => window.SCENES_DATA[key]?.id === match.defense.bus_id
        );
        if (!this.busKey) {
            throw new Error(
                `Автобус с id=${match.defense.bus_id} отсутствует в scenes_data.json`
            );
        }

        const defensePlayers = Array.isArray(match.defense.players)
            ? match.defense.players
            : [];
        this.fieldPlayers = defensePlayers
            .filter(player => (
                Number.isInteger(player.character_type_id) &&
                player.character_type_id > 0
            ))
            .slice(0, AttackScene.MAX_PLAYERS_COUNT);

        this.matchKey = match.match_key;
        this.gameApi = new GameApi();
        this.nextShotSequence = 1;
        this.matchStatistics = {
            initialObjects: 0,
            initialFootballers: 0,
            goals: 0,
            shots: 0
        };
        this.matchResult = null;

        this.ui = null;
        this.lineup = null;
        this.busManager = null;
        this.cameraManager = null;
        this.footballGoal = null;
        this.busTest = null;
    }

    preload() {
        preloadAllFromJSON(this, window.SCENES_DATA);
        this.load.image('Ball', './assets/SoccerBall.png');
        this.load.image('FootballGoal', './assets/FootballGoal.png');

        const ragdoll = window.PLAYER_RAGDOLL;
        if (!ragdoll?.common || !ragdoll?.players || !ragdoll?.goalkeeper) {
            throw new Error('Player ragdoll configuration is missing');
        }

        Object.values(ragdoll.common.textures).forEach(({ key, file }) => {
            this.load.image(key, file);
        });
        Object.values(ragdoll.players).forEach(({ body }) => {
            this.load.image(body.textureKey, body.textureFile);
        });
        ['body', 'leftArm', 'rightArm'].forEach((part) => {
            const { textureKey, textureFile } = ragdoll.goalkeeper[part];
            this.load.image(textureKey, textureFile);
        });
    }

    create() {
        this.game.renderer.pipelines.addPostPipeline(
            'UniformPipeline',
            UniformPipeline
        );
        // Keep attack physics on the same fixed 60 Hz step as the headless
        // simulator. Phaser's Matter runner accumulates render-frame time and
        // performs one or more fixed updates without tying physics to FPS.
        this.matter.set60Hz();
        this.matter.world.setBounds(
            0, 0, 2500, 1080, 64,
            true, true, true, true
        );

        this.ui = new BusSceneUI();
        this.lineup = new LineupController(this, this.ui, {
            canEdit: () => false,
            maxPlayers: AttackScene.MAX_PLAYERS_COUNT
        });
        this.busManager = new BusManager(this, [this.busKey]);
        this.cameraManager = new CameraManager(this, {
            worldWidth: 2500,
            worldHeight: 1080
        });
        this.cameraManager.setup();

        this.busManager.load(this.busKey);
        this.placeDefensePlayers();

        this.footballGoal = new FootballGoal(this);
        this.busTest = new BusTestController(this, {
            lineup: this.lineup,
            busManager: this.busManager,
            camera: this.cameraManager,
            ui: this.ui,
            goal: this.footballGoal,
            requiredPlayers: this.lineup.count,
            onBeforeBallReturn: (statistics, shot) =>
                this.recordCompletedShot(statistics, shot),
            onShotSaveFailed: (error) =>
                this.handleShotSaveFailure(error)
        });

        if (!this.busTest.start()) {
            throw new Error('Не удалось запустить сцену атаки');
        }

        this.hideConstructorControls();
        this.showAttackHud();
        this.setupMatchResult();
        this.events.once('shutdown', this.shutdown, this);

        this.initializeAttackStatistics();
        window.busGameReady = true;
        window.dispatchEvent(new Event('busgame:ready'));
    }

    initializeAttackStatistics() {
        const statistics = this.busTest.getShotStatistics();
        this.matchStatistics.initialObjects = statistics.objectsCount;
        this.matchStatistics.initialFootballers =
            statistics.footballersCount;
    }

    async recordCompletedShot(statistics, shot) {
        const sequence = this.nextShotSequence;
        if (!Number.isInteger(sequence) || sequence < 1 || sequence > 10) {
            throw new Error('Некорректная последовательность ударов');
        }

        const savedShot = await this.saveShotStatistics(sequence, shot);
        this.matchStatistics.shots = sequence;
        if (savedShot.goal_scored) {
            this.matchStatistics.goals += 1;
        }
        this.nextShotSequence += 1;

        if (savedShot.match_status === 'completed') {
            this.showMatchResult(savedShot);
        }

        return savedShot;
    }

    handleShotSaveFailure(error) {
        console.error('Матч остановлен после трёх ошибок сервера:', error);

        const overlay = document.getElementById('game-loading');
        const message = document.getElementById('game-loading-message');
        const home = document.getElementById('game-loading-home');
        if (!overlay || !message || !home) return;

        message.textContent =
            'Не удалось сохранить удар после трёх попыток. Матч завершён.';
        home.hidden = false;
        overlay.classList.remove('game-loading--blocked');
        overlay.classList.add('game-loading--error');
        overlay.hidden = false;
    }

    async saveShotStatistics(sequence, shot) {
        if (!shot?.shot_key) {
            throw new Error('Параметры текущего удара отсутствуют');
        }
        const savedShot = await this.gameApi.createMatchShot(
            this.matchKey,
            {
                sequence,
                shot_key: shot.shot_key,
                angle: shot.angle,
                power: shot.power,
                shot_type: shot.shot_type,
                ability_activation_ms: shot.ability_activation_ms,
                ...(shot.bomb_diagnostic
                    ? { bomb_diagnostic: shot.bomb_diagnostic }
                    : {}),
                client_world: shot.client_world
            }
        );
        return savedShot;
    }

    setupMatchResult() {
        const overlay = document.getElementById('match-result-overlay');
        const goals = document.getElementById('match-result-goals');
        const objects = document.getElementById('match-result-objects');
        const footballers = document.getElementById(
            'match-result-footballers'
        );
        const shots = document.getElementById('match-result-shots');
        const home = document.getElementById('match-result-home');

        if (!overlay || !goals || !objects || !footballers || !shots || !home) {
            throw new Error('Интерфейс результата матча не найден');
        }

        overlay.hidden = true;
        this.matchResult = {
            overlay,
            goals,
            objects,
            footballers,
            shots,
            home
        };
    }

    showMatchResult(finalShot) {
        if (!this.matchResult) return;

        const destroyedObjects = Math.max(
            0,
            this.matchStatistics.initialObjects - finalShot.objects_remaining
        );
        const defeatedFootballers = Math.max(
            0,
            this.matchStatistics.initialFootballers -
                finalShot.footballers_remaining
        );

        this.matchResult.goals.textContent = String(
            this.matchStatistics.goals
        );
        this.matchResult.objects.textContent = String(destroyedObjects);
        this.matchResult.footballers.textContent = String(
            defeatedFootballers
        );
        this.matchResult.shots.textContent = String(
            this.matchStatistics.shots
        );
        this.matchResult.overlay.hidden = false;
        this.busTest?.ballControls?.setGameFinished(true);

        requestAnimationFrame(() => {
            this.matchResult?.home.focus({ preventScroll: true });
        });
    }

    placeDefensePlayers() {
        const objects = this.busManager.getObjects() || {};
        const seats = Object.entries(objects)
            .filter(([, object]) => (
                object?.tag === 'add_player_button' &&
                Number.isInteger(object.slotId)
            ))
            .sort(([, first], [, second]) => first.slotId - second.slotId);
        const seatsBySlot = new Map(
            seats.map(([seatName, seatButton]) => [
                seatButton.slotId,
                { seatName, seatButton }
            ])
        );
        const occupiedSlots = new Set();

        this.fieldPlayers.forEach((footballer, cardId) => {
            let slotId = footballer.slot_id;
            if (
                !Number.isInteger(slotId) ||
                !seatsBySlot.has(slotId) ||
                occupiedSlots.has(slotId)
            ) {
                slotId = [...seatsBySlot.keys()].find(
                    candidate => !occupiedSlots.has(candidate)
                );
            }
            if (!Number.isInteger(slotId)) return;

            const seat = seatsBySlot.get(slotId);
            const placed = this.lineup.placePlayer({
                seatButton: seat.seatButton,
                seatName: seat.seatName,
                slotId,
                type: footballer.character_type_id,
                cardId,
                footballerId: footballer.footballer_id
            });
            if (placed) occupiedSlots.add(slotId);
        });
    }

    hideConstructorControls() {
        this.ui.playersPanel.style.display = 'none';
        this.ui.testBusButton.hidden = true;
        this.ui.changeBusButton.hidden = true;
        this.ui.randomLineupButton.hidden = true;
        this.ui.saveLineupButton.hidden = true;
        this.ui.exitTestButton.hidden = true;
        this.ui.restartTestButton.hidden = true;
    }

    showAttackHud() {
        this.ui.setMatchCountersVisible(true);
        this.ui.setGoalCount(this.busTest?.goalsScored || 0);
        this.ui.setShootCount(
            this.busTest?.shotUsed ?? BusTestController.MAX_SHOT_COUNT
        );
    }

    update(_time, delta) {
        this.busTest?.update(delta);
    }

    shutdown() {
        this.ui?.setMatchCountersVisible(false);
        if (this.matchResult) {
            this.matchResult.overlay.hidden = true;
            this.matchResult = null;
        }
        this.busTest?.destroy();
        this.footballGoal?.destroy();
        this.lineup?.destroy();
        this.busManager?.destroy();
        this.cameraManager?.destroy();
    }
}
