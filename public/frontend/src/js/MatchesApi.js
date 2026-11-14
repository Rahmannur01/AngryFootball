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
}
