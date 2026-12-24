const TOKEN_KEY = 'angry-football.access-token';
const routeMarker = '/admin/football-statistics';
const routeIndex = window.location.pathname.indexOf(routeMarker);
const basePath = routeIndex > 0
    ? window.location.pathname.slice(0, routeIndex)
    : '';
const apiBaseUrl = `${basePath}/api/footballstatistics`;

const periodIdInput = document.querySelector('#period-id');

function getToken() {
    try {
        return window.sessionStorage.getItem(TOKEN_KEY);
    } catch {
        return null;
    }
}

function parseErrorDetail(detail) {
    if (typeof detail === 'string') {
        return detail;
    }
    if (Array.isArray(detail)) {
        return detail.map((issue) => issue.msg).join('; ');
    }
    return 'Не удалось выполнить запрос';
}

async function request(path, body = null) {
    const token = getToken();
    if (!token) {
        throw new Error('Токен авторизации не найден');
    }

    const options = {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` }
    };
    if (body !== null) {
        options.headers['Content-Type'] = 'application/json';
        options.body = JSON.stringify(body);
    }

    let response;
    try {
        response = await fetch(`${apiBaseUrl}${path}`, options);
    } catch {
        throw new Error('Сервер недоступен');
    }

    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(`${response.status}: ${parseErrorDetail(payload.detail)}`);
    }
    return payload;
}

function showResult(name, message, isError = false) {
    const result = document.querySelector(`[data-result="${name}"]`);
    result.textContent = message;
    result.className = `result result--${isError ? 'error' : 'success'}`;
}

async function run(button, resultName, action) {
    const text = button.textContent;
    button.disabled = true;
    button.textContent = 'Загрузка...';
    try {
        await action();
    } catch (error) {
        showResult(
            resultName,
            error instanceof Error ? error.message : 'Неизвестная ошибка',
            true
        );
    } finally {
        button.disabled = false;
        button.textContent = text;
    }
}

document.querySelector('#period-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = event.submitter;

    run(button, 'period', async () => {
        const data = new FormData(form);
        const payload = await request('/create_period', {
            season: Number(data.get('season')),
            start_date: data.get('start_date'),
            end_date: data.get('end_date')
        });
        periodIdInput.value = payload.id;
        showResult('period', `Период ${payload.id}: ${payload.status}`);
    });
});

document.querySelector('#import-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = event.submitter;

    run(button, 'import', async () => {
        const data = new FormData(form);
        const periodId = Number(data.get('period_id'));
        const leagueId = Number(data.get('league_id'));
        const fixturesLimit = Number(data.get('fixtures_limit'));

        if (button.dataset.action === 'fixtures') {
            const payload = await request(`/periods/${periodId}/fixtures`, {
                league_id: leagueId
            });
            showResult('import', `Матчей: ${payload.fixtures_count}`);
            return;
        }

        const payload = await request(
            `/periods/${periodId}/fixtures/statistics`,
            {
                league_id: leagueId,
                fixtures_limit: fixturesLimit
            }
        );
        showResult(
            'import',
            `Матчей: ${payload.completed_fixtures_count}, `
                + `записей: ${payload.statistics_count}`
        );
    });
});

document.querySelector('#activate-button').addEventListener('click', (event) => {
    if (!periodIdInput.reportValidity()) {
        return;
    }

    const periodId = Number(periodIdInput.value);
    if (!window.confirm(`Активировать период ${periodId}?`)) {
        return;
    }

    run(event.currentTarget, 'activation', async () => {
        const payload = await request(`/periods/${periodId}/activate`);
        showResult('activation', `Период ${payload.id}: ${payload.status}`);
    });
});
