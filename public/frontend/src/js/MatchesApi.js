export class MatchesApiError extends Error {
    constructor(message, { status = 0 } = {}) {
        super(message);
        this.name = 'MatchesApiError';
        this.status = status;
    }
}

export class MatchesApi {
    constructor({ baseUrl = '/api/matches' } = {}) {
        this.baseUrl = baseUrl;
    }

    async search(accessToken) {
        let response;

        try {
            response = await fetch(`${this.baseUrl}/search`, {
                method: 'POST',
                headers: {
                    Authorization: `Bearer ${accessToken}`
                }
            });
        } catch {
            throw new MatchesApiError(
                'Сервер недоступен. Попробуй ещё раз.'
            );
        }

        const payload = await response.json().catch(() => ({}));

        if (!response.ok) {
            const message = typeof payload.detail === 'string'
                ? payload.detail
                : 'Не удалось найти противника.';

            throw new MatchesApiError(message, { status: response.status });
        }

        return payload;
    }

    async getHistory(accessToken, { limit = 10, role = 'attack' } = {}) {
        if (!Number.isInteger(limit) || limit < 1 || limit > 20) {
            throw new TypeError('Некорректный размер истории матчей');
        }
        if (!['attack', 'defense'].includes(role)) {
            throw new TypeError('Некорректная роль в истории матчей');
        }

        let response;

        try {
            const query = new URLSearchParams({
                limit: String(limit),
                role
            });
            response = await fetch(`${this.baseUrl}/history?${query}`, {
                headers: {
                    Authorization: `Bearer ${accessToken}`
                },
                cache: 'no-store'
            });
        } catch {
            throw new MatchesApiError(
                'Сервер недоступен. Попробуй ещё раз.'
            );
        }

        const payload = await response.json().catch(() => ({}));

        if (!response.ok) {
            const message = typeof payload.detail === 'string'
                ? payload.detail
                : 'Не удалось загрузить историю матчей.';

            throw new MatchesApiError(message, { status: response.status });
        }
        if (!Array.isArray(payload.matches)) {
            throw new MatchesApiError(
                'Сервер вернул некорректную историю матчей.'
            );
        }

        return payload;
    }
}
