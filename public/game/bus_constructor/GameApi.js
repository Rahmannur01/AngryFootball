class GameApiError extends Error {
    constructor(message, status) {
        super(message);
        this.name = 'GameApiError';
        this.status = status;
    }
}

class GameApi {
    static ACCESS_TOKEN_STORAGE_KEY = 'angry-football.access-token';

    getAccessToken() {
        let accessToken = null;

        try {
            accessToken = window.sessionStorage.getItem(
                GameApi.ACCESS_TOKEN_STORAGE_KEY
            );
        } catch {
            // The request method below will report missing authorization.
        }

        if (!accessToken) {
            throw new Error('Для сохранения автобуса требуется авторизация');
        }

        return accessToken;
    }

    async request(path, options = {}) {
        const basePath = window.BASE_PATH || '';
        const url = path.startsWith('/') ? `${basePath}${path}` : path;
        const response = await fetch(url, {
            ...options,
            headers: {
                Authorization: `Bearer ${this.getAccessToken()}`,
                ...options.headers
            }
        });
        const payload = await response.json().catch(() => null);

        if (!response.ok) {
            const message = typeof payload?.detail === 'string'
                ? payload.detail
                : `Ошибка запроса: HTTP ${response.status}`;
            throw new GameApiError(message, response.status);
        }

        return payload;
    }

    validateUserBus(payload) {
        if (!Number.isInteger(payload?.bus_id) || payload.bus_id <= 0) {
            throw new Error('Сервер вернул некорректный автобус');
        }

        return payload;
    }

    validateInitialLineup(payload) {
        this.validateUserBus(payload);

        if (!Array.isArray(payload?.players)) {
            throw new Error('Сервер вернул некорректный список игроков');
        }

        const occupiedSlots = new Set();
        for (const player of payload.players) {
            if (!Number.isInteger(player?.id) || player.id <= 0) {
                throw new Error('Сервер вернул некорректного футболиста');
            }
            if (
                player.character_type_id !== null &&
                (!Number.isInteger(player.character_type_id) ||
                    player.character_type_id <= 0)
            ) {
                throw new Error('Сервер вернул некорректный тип игрока');
            }
            if (
                player.slot_id !== null &&
                (!Number.isInteger(player.slot_id) ||
                    player.slot_id <= 0)
            ) {
                throw new Error('Сервер вернул некорректное место игрока');
            }
            if (player.slot_id !== null) {
                if (occupiedSlots.has(player.slot_id)) {
                    throw new Error('Сервер вернул повторяющиеся места');
                }
                occupiedSlots.add(player.slot_id);
            }
        }

        return payload;
    }

    async getInitialLineup() {
        const payload = await this.request('/api/lineup', {
            cache: 'no-store'
        });
        return this.validateInitialLineup(payload);
    }

    validateMatch(payload, matchKey) {
        if (payload?.match_key !== matchKey) {
            throw new Error('Сервер вернул другой идентификатор матча');
        }
        if (!Number.isInteger(payload?.defense?.bus_id) ||
            payload.defense.bus_id <= 0) {
            throw new Error('Сервер вернул некорректный автобус противника');
        }
        if (!Array.isArray(payload.defense.players)) {
            throw new Error('Сервер вернул некорректную защиту противника');
        }

        const occupiedSlots = new Set();
        for (const player of payload.defense.players) {
            if (!Number.isInteger(player?.footballer_id) ||
                player.footballer_id <= 0) {
                throw new Error('Сервер вернул некорректного футболиста');
            }
            if (player.character_type_id !== null &&
                (!Number.isInteger(player.character_type_id) ||
                    player.character_type_id <= 0)) {
                throw new Error('Сервер вернул некорректный тип игрока');
            }
            if (!Number.isInteger(player.slot_id) || player.slot_id <= 0) {
                throw new Error('Сервер вернул некорректное место игрока');
            }
            if (occupiedSlots.has(player.slot_id)) {
                throw new Error('Сервер вернул повторяющиеся места');
            }
            occupiedSlots.add(player.slot_id);
        }

        return payload;
    }

    async getMatch(matchKey) {
        if (typeof matchKey !== 'string' || !matchKey.trim()) {
            throw new TypeError('Не указан идентификатор матча');
        }

        const payload = await this.request(
            `/api/matches/${encodeURIComponent(matchKey)}`,
            { cache: 'no-store' }
        );
        return this.validateMatch(payload, matchKey);
    }

    validateMatchShot(payload, matchKey, shot) {
        if (payload?.match_key !== matchKey) {
            throw new Error('Сервер вернул другой идентификатор матча');
        }

        const expectedStatus = shot.sequence === 0 ? 'start' : 'shot';
        const responseMatches =
            payload.sequence === shot.sequence &&
            payload.status === expectedStatus &&
            payload.goal_scored === shot.goal_scored &&
            payload.objects_remaining === shot.objects_remaining &&
            payload.footballers_remaining === shot.footballers_remaining;

        if (!responseMatches) {
            throw new Error('Сервер сохранил другую статистику удара');
        }

        return payload;
    }

    async createMatchShot(matchKey, shot) {
        if (typeof matchKey !== 'string' || !matchKey.trim()) {
            throw new TypeError('Не указан идентификатор матча');
        }
        if (!Number.isInteger(shot?.sequence) ||
            shot.sequence < 0 || shot.sequence > 10) {
            throw new TypeError('Некорректный номер удара');
        }
        if (typeof shot.goal_scored !== 'boolean') {
            throw new TypeError('Некорректный признак гола');
        }
        if (shot.sequence === 0 && shot.goal_scored) {
            throw new TypeError('Начальное состояние не может содержать гол');
        }
        if (!Number.isInteger(shot.objects_remaining) ||
            shot.objects_remaining < 0) {
            throw new TypeError('Некорректное количество объектов');
        }
        if (!Number.isInteger(shot.footballers_remaining) ||
            shot.footballers_remaining < 0 ||
            shot.footballers_remaining > 10) {
            throw new TypeError('Некорректное количество футболистов');
        }

        const payload = await this.request(
            `/api/matches/${encodeURIComponent(matchKey)}/shots`,
            {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(shot)
            }
        );

        return this.validateMatchShot(payload, matchKey, shot);
    }

    async getBus() {
        const payload = await this.request('/api/lineup/bus', {
            cache: 'no-store'
        });
        return this.validateUserBus(payload);
    }

    async saveLineupSlots(busId, players) {
        if (!Number.isInteger(busId) || busId <= 0) {
            throw new TypeError('Некорректный идентификатор автобуса');
        }
        if (!Array.isArray(players)) {
            throw new TypeError('Расстановка должна быть массивом');
        }

        const payload = await this.request('/api/lineup/slots', {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ bus_id: busId, players })
        });

        if (payload?.bus_id !== busId) {
            throw new Error('Сервер сохранил другой автобус');
        }
        if (!Array.isArray(payload?.players)) {
            throw new Error('Сервер вернул некорректную расстановку');
        }
        if (payload?.is_ready !== true) {
            throw new Error('Сервер не подтвердил готовность состава');
        }

        const savedSlots = new Map(
            payload.players.map(player => [
                player.footballer_id,
                player.slot_id
            ])
        );
        const responseMatches =
            savedSlots.size === players.length &&
            players.every(player => (
                savedSlots.get(player.footballer_id) === player.slot_id
            ));

        if (!responseMatches) {
            throw new Error('Сервер сохранил другую расстановку');
        }

        return payload;
    }
}

window.GameApi = GameApi;
window.GameApiError = GameApiError;
