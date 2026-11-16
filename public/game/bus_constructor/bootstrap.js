window.GAME_DPR = Math.min(window.devicePixelRatio || 1, 1.5);

function getGameSize() {
    const container = document.getElementById('game-container');
    const rect = container.getBoundingClientRect();
    return {
        width: Math.max(1, Math.round(rect.width * window.GAME_DPR)),
        height: Math.max(1, Math.round(rect.height * window.GAME_DPR))
    };
}

function createGameConfig() {
    const { width, height } = getGameSize();
    const sceneClass = new URLSearchParams(window.location.search)
        .get('scene') === 'attack'
        ? AttackScene
        : BusConstructorScene;

    return {
        type: Phaser.AUTO,
        parent: 'game-container',
        backgroundColor: '#000000',
        width,
        height,
        scale: {
            mode: Phaser.Scale.NONE,
            zoom: 1 / window.GAME_DPR
        },
        physics: {
            default: 'matter',
            matter: {
                gravity: { x: 0, y: 1 },
                debug: false,
                enableSleeping: true,
                positionIterations: 10,
                velocityIterations: 8
            }
        },
        scene: [sceneClass]
    };
}

function getLaunchContext() {
    const params = new URLSearchParams(window.location.search);
    const isAttack = params.get('scene') === 'attack';

    return {
        isAttack,
        matchKey: isAttack ? params.get('match_key') : null
    };
}

async function fetchJSON(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`);
    return response.json();
}

let startPromise = null;

window.startBusGame = function () {
    if (startPromise) return startPromise;

    startPromise = (async () => {
        const launch = getLaunchContext();
        if (launch.isAttack && !launch.matchKey) {
            throw new Error('Не указан идентификатор матча');
        }

        const gameApi = new GameApi();
        const [
            scenesData,
            playerRagdoll,
            scenePayload
        ] = await Promise.all([
            fetchJSON('./scenes_data.json'),
            fetchJSON('./Player_ragdoll.json'),
            launch.isAttack
                ? gameApi.getMatch(launch.matchKey)
                : gameApi.getInitialLineup()
        ]);
        window.SCENES_DATA = scenesData;
        window.PLAYER_RAGDOLL = playerRagdoll;

        if (launch.isAttack) {
            window.ATTACK_MATCH = scenePayload;
            window.USER_TEAM_PLAYERS = null;
            window.USER_BUS_ID = null;
        } else {
            window.ATTACK_MATCH = null;
            window.USER_TEAM_PLAYERS = scenePayload.players;
            window.USER_BUS_ID = scenePayload.bus_id;
        }

        await new Promise((resolve, reject) => {
            const timeout = setTimeout(() => {
                removeListeners();
                reject(new Error('Сцена не загрузилась вовремя'));
            }, 30000);

            function removeListeners() {
                window.removeEventListener('busgame:ready', onReady);
                window.removeEventListener('busgame:error', onError);
            }

            function onReady() {
                clearTimeout(timeout);
                removeListeners();
                resolve();
            }
            function onError(event) {
                clearTimeout(timeout);
                removeListeners();
                reject(event.detail instanceof Error
                    ? event.detail
                    : new Error('Не удалось запустить сцену'));
            }

            window.addEventListener('busgame:ready', onReady, { once: true });
            window.addEventListener('busgame:error', onError, { once: true });

            try {
                window.game = new Phaser.Game(createGameConfig());
            } catch (error) {
                clearTimeout(timeout);
                removeListeners();
                reject(error);
            }
        });
        return window.game;
    })().catch(error => {
        if (window.game) {
            window.game.destroy(true);
            window.game = null;
        }
        window.busGameReady = false;
        startPromise = null;
        throw error;
    });

    return startPromise;
};
