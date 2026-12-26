const TOKEN_KEY = 'angry-football.access-token';

const competitions = new Map([
    [39, 'Premier League'],
    [45, 'FA Cup'],
    [48, 'League Cup'],
    [528, 'Community Shield'],
    [78, 'Bundesliga'],
    [81, 'DFB Pokal'],
    [529, 'Germany Super Cup'],
    [61, 'Ligue 1'],
    [66, 'Coupe de France'],
    [526, 'Trophée des Champions'],
    [135, 'Serie A'],
    [137, 'Coppa Italia'],
    [547, 'Italy Super Cup'],
    [140, 'La Liga'],
    [143, 'Copa del Rey'],
    [556, 'Spain Super Cup'],
    [2, 'UEFA Champions League'],
    [3, 'UEFA Europa League'],
    [848, 'UEFA Conference League'],
]);

const elements = {
    periodId: document.querySelector('#period-id'),
    periodLookupForm: document.querySelector('#period-lookup-form'),
    periodForm: document.querySelector('#period-form'),
    importForm: document.querySelector('#import-form'),
    activateButton: document.querySelector('#activate-button'),
    refreshButton: document.querySelector('#refresh-button'),
    periodSummary: document.querySelector('#period-summary'),
    progressSection: document.querySelector('#progress-section'),
    progressBody: document.querySelector('#progress-body'),
    progressBar: document.querySelector('#progress-bar'),
    jsonOutput: document.querySelector('#json-output'),
    jsonContent: document.querySelector('#json-content'),
};

let currentPeriodStatus = null;
let currentProgress = null;

class ApiError extends Error {
    constructor(message, status, payload) {
        super(message);
        this.status = status;
        this.payload = payload;
    }
}

function getPeriodId() {
    const periodId = Number(elements.periodId.value);
    if (!Number.isInteger(periodId) || periodId < 1) {
        throw new Error('Укажите корректный ID периода');
    }
    return periodId;
}

function getLeagueId() {
    const leagueId = Number(document.querySelector('#league-id').value);
    if (!Number.isInteger(leagueId) || leagueId < 1) {
        throw new Error('Укажите корректный ID турнира');
    }
    return leagueId;
}

async function request(path, {method = 'GET', body} = {}) {
    const token = sessionStorage.getItem(TOKEN_KEY);
    const headers = {};

    if (token) {
        headers.Authorization = `Bearer ${token}`;
    }
    if (body !== undefined) {
        headers['Content-Type'] = 'application/json';
    }

    const response = await fetch(path, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await response.text();
    let payload = null;

    if (text) {
        try {
            payload = JSON.parse(text);
        } catch {
            payload = {detail: text};
        }
    }

    if (!response.ok) {
        const detail = payload?.detail;
        const message = typeof detail === 'string'
            ? detail
            : `Ошибка запроса (${response.status})`;
        throw new ApiError(message, response.status, payload);
    }

    return payload;
}

function setResult(name, message = '', isError = false) {
    const result = document.querySelector(`[data-result="${name}"]`);
    result.textContent = message;
    result.classList.toggle('error', isError);
}

function showJson(payload) {
    elements.jsonContent.textContent = JSON.stringify(payload, null, 2);
    elements.jsonOutput.hidden = false;
}

async function run(button, resultName, pendingText, action) {
    const originalText = button.textContent;
    button.disabled = true;
    button.textContent = pendingText;
    setResult(resultName);

    try {
        return await action();
    } catch (error) {
        setResult(resultName, error.message || 'Не удалось выполнить запрос', true);
        showJson(error instanceof ApiError
            ? {status: error.status, response: error.payload}
            : {error: error.message});
        return null;
    } finally {
        button.textContent = originalText;
        if (button === elements.activateButton) {
            updateActivationButton();
        } else {
            button.disabled = false;
        }
    }
}

function updateActivationButton() {
    elements.activateButton.disabled = !(
        currentPeriodStatus === 'loading'
        && currentProgress?.total > 0
        && currentProgress.pending === 0
        && currentProgress.completed === currentProgress.total
    );
}

function renderPeriod(period) {
    document.querySelector('#summary-id').textContent = period.id;
    document.querySelector('#summary-season').textContent = period.season;
    document.querySelector('#summary-dates').textContent = `${period.start_date} — ${period.end_date}`;
    const statusNames = {
        loading: 'Загрузка',
        active: 'Активен',
        failed: 'Ошибка',
        completed: 'Завершён',
    };
    document.querySelector('#summary-status').textContent = statusNames[period.status] || period.status;
    currentPeriodStatus = period.status;
    elements.periodSummary.hidden = false;
    updateActivationButton();
}

function renderProgress(progress) {
    currentProgress = progress;
    document.querySelector('#progress-total').textContent = progress.total;
    document.querySelector('#progress-pending').textContent = progress.pending;
    document.querySelector('#progress-completed').textContent = progress.completed;

    elements.progressBar.max = Math.max(progress.total, 1);
    elements.progressBar.value = progress.completed;
    elements.progressBar.textContent = progress.total
        ? `${Math.round(progress.completed / progress.total * 100)}%`
        : '0%';

    elements.progressBody.replaceChildren();
    if (!progress.leagues.length) {
        const row = elements.progressBody.insertRow();
        const cell = row.insertCell();
        cell.colSpan = 5;
        cell.textContent = 'Матчи пока не добавлены';
    } else {
        for (const league of progress.leagues) {
            const row = elements.progressBody.insertRow();
            row.insertCell().textContent = competitions.get(league.league_id) || 'Неизвестный турнир';
            row.insertCell().textContent = league.league_id;
            row.insertCell().textContent = league.total;
            row.insertCell().textContent = league.pending;
            row.insertCell().textContent = league.completed;
        }
    }

    elements.progressSection.hidden = false;
    updateActivationButton();
}

async function refreshPeriod({showResponse = true} = {}) {
    const periodId = getPeriodId();
    const [period, progress] = await Promise.all([
        request(`/api/footballstatistics/periods/${periodId}`),
        request(`/api/footballstatistics/periods/${periodId}/progress`),
    ]);

    renderPeriod(period);
    renderProgress(progress);
    if (showResponse) {
        showJson({period, progress});
    }
    return {period, progress};
}

function fillCompetitions() {
    const datalist = document.querySelector('#competitions');
    for (const [id, name] of competitions) {
        const option = document.createElement('option');
        option.value = id;
        option.label = name;
        datalist.append(option);
    }
}

elements.periodLookupForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.submitter;
    const result = await run(button, 'lookup', 'Загрузка...', () => refreshPeriod());
    if (result) {
        setResult('lookup', 'Период загружен');
    }
});

elements.periodForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.submitter;
    const body = {
        season: Number(document.querySelector('#season').value),
        start_date: document.querySelector('#start-date').value,
        end_date: document.querySelector('#end-date').value,
    };

    const result = await run(button, 'period', 'Создание...', async () => {
        const period = await request(
            '/api/footballstatistics/create_period',
            {method: 'POST', body},
        );
        elements.periodId.value = period.id;
        renderPeriod(period);
        await refreshPeriod({showResponse: false});
        return period;
    });
    if (!result) {
        return;
    }

    showJson(result);
    setResult('period', `Период ${result.id} готов к работе`);
});

elements.importForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.submitter;
    const action = button?.dataset.action;
    const isStatistics = action === 'statistics';

    const response = await run(
        button,
        'import',
        isStatistics ? 'Загрузка...' : 'Сохранение...',
        async () => {
            const periodId = getPeriodId();
            const leagueId = getLeagueId();
            const path = isStatistics
                ? `/api/footballstatistics/periods/${periodId}/fixtures/statistics`
                : `/api/footballstatistics/periods/${periodId}/fixtures`;
            const body = isStatistics
                ? {
                    league_id: leagueId,
                    fixtures_limit: Number(document.querySelector('#fixtures-limit').value),
                }
                : {league_id: leagueId};
            const importResponse = await request(path, {method: 'POST', body});
            await refreshPeriod({showResponse: false});
            return importResponse;
        },
    );
    if (!response) {
        return;
    }

    showJson(response);
    setResult(
        'import',
        isStatistics
            ? `Обработано матчей: ${response.completed_fixtures_count}, записей: ${response.statistics_count}`
            : `Сохранено матчей: ${response.fixtures_count}`,
    );
});

elements.refreshButton.addEventListener('click', async () => {
    const result = await run(
        elements.refreshButton,
        'lookup',
        'Обновление...',
        () => refreshPeriod(),
    );
    if (result) {
        setResult('lookup', 'Данные обновлены');
    }
});

elements.activateButton.addEventListener('click', async () => {
    let periodId;
    try {
        periodId = getPeriodId();
    } catch (error) {
        setResult('activation', error.message, true);
        return;
    }
    if (!window.confirm(`Активировать период ${periodId}?`)) {
        return;
    }

    const period = await run(
        elements.activateButton,
        'activation',
        'Активация...',
        async () => {
            const activatedPeriod = await request(
                `/api/footballstatistics/periods/${periodId}/activate`,
                {method: 'POST'},
            );
            renderPeriod(activatedPeriod);
            await refreshPeriod({showResponse: false});
            return activatedPeriod;
        },
    );
    if (!period) {
        return;
    }

    showJson(period);
    setResult('activation', `Период ${period.id} активирован`);
});

elements.periodId.addEventListener('input', () => {
    currentPeriodStatus = null;
    currentProgress = null;
    elements.periodSummary.hidden = true;
    elements.progressSection.hidden = true;
    updateActivationButton();
});

fillCompetitions();
