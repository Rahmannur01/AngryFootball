export class AchievementsApiError extends Error {
    constructor(message, { status = 0 } = {}) {
        super(message);
        this.name = 'AchievementsApiError';
        this.status = status;
    }
}

export class AchievementsApi {
    constructor({ baseUrl = '/api/achievements' } = {}) {
        this.baseUrl = baseUrl;
    }

    async check(accessToken) {
        let response;

        try {
            response = await fetch(`${this.baseUrl}/check`, {
                method: 'POST',
                headers: {
                    Authorization: `Bearer ${accessToken}`
                },
                cache: 'no-store'
            });
        } catch {
            throw new AchievementsApiError(
                'Сервер недоступен. Попробуй ещё раз.'
            );
        }

        const payload = await response.json().catch(() => ({}));

        if (!response.ok) {
            const message = typeof payload.detail === 'string'
                ? payload.detail
                : 'Не удалось проверить игровые задания.';

            throw new AchievementsApiError(message, {
                status: response.status
            });
        }
        if (
            !Array.isArray(payload.achievements)
            || !Array.isArray(payload.newly_awarded_ids)
        ) {
            throw new AchievementsApiError(
                'Сервер вернул некорректный список наград.'
            );
        }

        return payload;
    }
}
