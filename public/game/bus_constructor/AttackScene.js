class AttackScene extends Phaser.Scene {
    static MAX_PLAYERS_COUNT = 10;

    constructor() {
        super({ key: 'AttackScene' });
    }

    init() {
        this.busKey = Object.keys(window.SCENES_DATA || {}).find(
            key => window.SCENES_DATA[key]?.id === window.USER_BUS_ID
        );
        if (!this.busKey) {
            throw new Error(
                `Автобус с id=${window.USER_BUS_ID} отсутствует в scenes_data.json`
            );
        }

        const teamPlayers = Array.isArray(window.USER_TEAM_PLAYERS)
            ? window.USER_TEAM_PLAYERS
            : [];
        this.fieldPlayers = teamPlayers
            .filter(player => player.position !== 'Goalkeeper')
            .filter(player => (
                Number.isInteger(player.character_type_id) &&
                player.character_type_id > 0
            ))
            .slice(0, AttackScene.MAX_PLAYERS_COUNT);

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
        this.placeUserPlayers();

        this.footballGoal = new FootballGoal(this);
        this.busTest = new BusTestController(this, {
            lineup: this.lineup,
            busManager: this.busManager,
            camera: this.cameraManager,
            ui: this.ui,
            goal: this.footballGoal,
            requiredPlayers: this.lineup.count
        });

        if (!this.busTest.start()) {
            throw new Error('Не удалось запустить сцену атаки');
        }

        this.hideConstructorControls();
        this.events.once('shutdown', this.shutdown, this);
        window.busGameReady = true;
        window.dispatchEvent(new Event('busgame:ready'));
    }

    placeUserPlayers() {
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
                footballerId: footballer.id
            });
            if (placed) occupiedSlots.add(slotId);
        });
    }

    hideConstructorControls() {
        this.ui.playersPanel.style.display = 'none';
        this.ui.testBusButton.hidden = true;
        this.ui.changeBusButton.hidden = true;
        this.ui.randomLineupButton.hidden = true;
        this.ui.exitTestButton.hidden = true;
        this.ui.restartTestButton.hidden = true;
    }

    update(_time, delta) {
        this.busTest?.update(delta);
    }

    shutdown() {
        this.busTest?.destroy();
        this.footballGoal?.destroy();
        this.lineup?.destroy();
        this.busManager?.destroy();
        this.cameraManager?.destroy();
    }
}
