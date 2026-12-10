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

    validateAuthoritativeState(state, sequence) {
        if (!state || typeof state !== 'object' ||
            state.sequence !== sequence ||
            !state.entities || typeof state.entities !== 'object' ||
            Array.isArray(state.entities) ||
            !state.bodies || typeof state.bodies !== 'object' ||
            Array.isArray(state.bodies)) {
            return false;
        }

        const entitiesValid = Object.values(state.entities).every(entity => {
            if (!entity || typeof entity !== 'object' || Array.isArray(entity)) {
                return false;
            }
            const keys = Object.keys(entity);
            if (keys.length !== 1) return false;
            if (keys[0] === 'destroyed') return entity.destroyed === true;
            return keys[0] === 'hp' &&
                Number.isFinite(entity.hp) && entity.hp > 0;
        });
        const bodiesValid = Object.values(state.bodies).every(body => (
            body && typeof body === 'object' &&
            Object.keys(body).length === 3 &&
            Number.isFinite(body.x) &&
            Number.isFinite(body.y) &&
            Number.isFinite(body.angle)
        ));

        return entitiesValid && bodiesValid;
    }

    validateMatchShot(payload, matchKey, shot) {
        if (payload?.match_key !== matchKey) {
            throw new Error('Сервер вернул другой идентификатор матча');
        }

        const authoritativeStateMatches =
            this.validateAuthoritativeState(
                payload?.authoritative_state,
                shot.sequence
            ) || (
                payload?.authoritative_state === null &&
                payload?.match_status === 'completed'
            );
        const responseMatches =
            payload.shot_key === shot.shot_key &&
            payload.sequence === shot.sequence &&
            ['client', 'server'].includes(payload.world_source) &&
            payload.status === 'shot' &&
            payload.angle === shot.angle &&
            payload.power === shot.power &&
            payload.shot_type === shot.shot_type &&
            payload.ability_activation_ms === shot.ability_activation_ms &&
            ['settled', 'max_ticks'].includes(payload.simulation_status) &&
            Number.isInteger(payload.ticks) &&
            payload.ticks > 0 &&
            Number.isFinite(payload.simulated_ms) &&
            payload.simulated_ms > 0 &&
            typeof payload.goal_scored === 'boolean' &&
            typeof payload.post_hit === 'boolean' &&
            Number.isInteger(payload.objects_remaining) &&
            payload.objects_remaining >= 0 &&
            Number.isInteger(payload.footballers_remaining) &&
            payload.footballers_remaining >= 0 &&
            payload.footballers_remaining <= 11 &&
            authoritativeStateMatches;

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
            shot.sequence < 1 || shot.sequence > 10) {
            throw new TypeError('Некорректный номер удара');
        }
        if (typeof shot.shot_key !== 'string' || !shot.shot_key.trim()) {
            throw new TypeError('Некорректный ключ удара');
        }
        if (!Number.isFinite(shot.angle)) {
            throw new TypeError('Некорректный угол удара');
        }
        if (!Number.isFinite(shot.power) ||
            shot.power < 0 || shot.power > 1) {
            throw new TypeError('Некорректная сила удара');
        }
        if (!['normal', 'boost', 'bomb'].includes(shot.shot_type)) {
            throw new TypeError('Некорректный тип удара');
        }
        const hasAbilityTime = Number.isFinite(
            shot.ability_activation_ms
        ) && shot.ability_activation_ms >= 0;
        if (
            (shot.shot_type === 'bomb' && !hasAbilityTime) ||
            (shot.shot_type !== 'bomb' &&
                shot.ability_activation_ms !== null)
        ) {
            throw new TypeError('Некорректный момент активации удара');
        }
        if (!this.validateClientWorld(shot.client_world, shot.sequence)) {
            throw new TypeError('Некорректное состояние мира клиента');
        }
        const hasInitialWorld = shot.initial_world !== null &&
            shot.initial_world !== undefined;
        if (
            (hasInitialWorld && shot.sequence !== 1) ||
            (hasInitialWorld && !this.validateInitialWorld(
                shot.initial_world,
                shot.sequence
            ))
        ) {
            throw new TypeError('Некорректное начальное состояние клиента');
        }
        const hasClientTrace = shot.client_trace !== null &&
            shot.client_trace !== undefined;
        if (
            (hasClientTrace && shot.sequence !== 1) ||
            (hasClientTrace && !this.validateClientTrace(
                shot.client_trace,
                shot.sequence
            ))
        ) {
            throw new TypeError('Некорректная трассировка событий клиента');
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

    validateInitialWorld(world, sequence) {
        if (!world || typeof world !== 'object' ||
            Array.isArray(world) || world.sequence !== sequence ||
            !world.bodies || typeof world.bodies !== 'object' ||
            Array.isArray(world.bodies) ||
            Object.keys(world).some(key =>
                !['sequence', 'bodies'].includes(key))) {
            return false;
        }

        return Object.entries(world.bodies).every(([id, body]) => (
            id.length > 0 &&
            body && typeof body === 'object' &&
            !Array.isArray(body) &&
            Object.keys(body).length === 13 &&
            Number.isFinite(body.x) &&
            Number.isFinite(body.y) &&
            Number.isFinite(body.angle) &&
            Number.isFinite(body.velocity_x) &&
            Number.isFinite(body.velocity_y) &&
            Number.isFinite(body.angular_velocity) &&
            typeof body.is_sleeping === 'boolean' &&
            Number.isFinite(body.position_prev_x) &&
            Number.isFinite(body.position_prev_y) &&
            Number.isFinite(body.angle_prev) &&
            Number.isFinite(body.constraint_impulse_x) &&
            Number.isFinite(body.constraint_impulse_y) &&
            Number.isFinite(body.constraint_impulse_angle)
        ));
    }

    validateClientTrace(trace, sequence) {
        if (!trace || typeof trace !== 'object' || Array.isArray(trace) ||
            trace.sequence !== sequence || !Array.isArray(trace.events) ||
            trace.events.length > 500 ||
            !Number.isInteger(trace.preparation_ticks) ||
            trace.preparation_ticks <= 0 ||
            !['settled', 'max_ticks'].includes(trace.preparation_status) ||
            Object.keys(trace).some(key =>
                ![
                    'sequence',
                    'preparation_ticks',
                    'preparation_status',
                    'events'
                ].includes(key))) {
            return false;
        }

        return trace.events.every(event => {
            if (!event || typeof event !== 'object' || Array.isArray(event) ||
                Object.keys(event).length !== 6) return false;
            return Number.isInteger(event.tick) && event.tick >= 1 &&
                typeof event.entity_id === 'string' &&
                event.entity_id.length > 0 &&
                (event.source_id === null ||
                    (typeof event.source_id === 'string' &&
                        event.source_id.length > 0)) &&
                Number.isFinite(event.impact_speed) &&
                event.impact_speed >= 0 &&
                Number.isFinite(event.damage) && event.damage >= 0 &&
                typeof event.destroyed === 'boolean';
        });
    }

    validateClientWorld(world, sequence) {
        if (!world || typeof world !== 'object' ||
            Array.isArray(world) || world.sequence !== sequence ||
            !world.entities || typeof world.entities !== 'object' ||
            Array.isArray(world.entities) ||
            !world.bodies || typeof world.bodies !== 'object' ||
            Array.isArray(world.bodies)) {
            return false;
        }

        const entitiesValid = Object.entries(world.entities).every(
            ([id, entity]) => id.length > 0 &&
                entity && typeof entity === 'object' &&
                !Array.isArray(entity) &&
                Object.keys(entity).length === 2 &&
                typeof entity.destroyed === 'boolean' &&
                Number.isFinite(entity.hp) && entity.hp >= 0
        );
        const bodiesValid = Object.entries(world.bodies).every(
            ([id, body]) => id.length > 0 &&
                body && typeof body === 'object' &&
                !Array.isArray(body) &&
                Object.keys(body).length === 3 &&
                Number.isFinite(body.x) &&
                Number.isFinite(body.y) &&
                Number.isFinite(body.angle)
        );

        return entitiesValid && bodiesValid;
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
