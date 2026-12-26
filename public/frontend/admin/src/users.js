const TOKEN_KEY = 'angry-football.access-token';
const PAGE_SIZE = 20;
const REQUEST_SIZE = PAGE_SIZE + 1;

const roleLabels = {
    user: 'Пользователь',
    admin: 'Администратор',
};

const statusLabels = {
    active: 'Активен',
    blocked: 'Заблокирован',
};

const elements = {
    refreshButton: document.querySelector('#refresh-users'),
    loadButton: document.querySelector('#load-users'),
    retryButton: document.querySelector('#retry-users'),
    initial: document.querySelector('#users-initial'),
    loading: document.querySelector('#users-loading'),
    empty: document.querySelector('#users-empty'),
    error: document.querySelector('#users-error'),
    errorMessage: document.querySelector('#users-error-message'),
    loginLink: document.querySelector('#login-link'),
    content: document.querySelector('#users-content'),
    body: document.querySelector('#users-body'),
    range: document.querySelector('#users-range'),
    previousPage: document.querySelector('#previous-page'),
    nextPage: document.querySelector('#next-page'),
    pageNumber: document.querySelector('#page-number'),
    notice: document.querySelector('#page-notice'),
    dialog: document.querySelector('#user-dialog'),
    form: document.querySelector('#user-form'),
    closeDialog: document.querySelector('#close-dialog'),
    cancelEdit: document.querySelector('#cancel-edit'),
    saveButton: document.querySelector('#save-user'),
    formError: document.querySelector('#form-error'),
    dialogTitle: document.querySelector('#dialog-title'),
    id: document.querySelector('#user-id'),
    username: document.querySelector('#username'),
    email: document.querySelector('#email'),
    status: document.querySelector('#status'),
    role: document.querySelector('#role'),
    avatarUrl: document.querySelector('#avatar-url'),
};

const state = {
    users: [],
    offset: 0,
    hasNextPage: false,
    editingUser: null,
};

class ApiError extends Error {
    constructor(message, status, payload) {
        super(message);
        this.status = status;
        this.payload = payload;
    }
}

function parseErrorMessage(status, payload) {
    if (typeof payload?.detail === 'string') {
        return payload.detail;
    }

    if (Array.isArray(payload?.detail)) {
        return payload.detail
            .map((issue) => String(issue.msg || 'Некорректное значение')
                .replace(/^Value error,\s*/i, ''))
            .join(' ');
    }

    if (status === 401) {
        return 'Сессия истекла. Войдите в аккаунт снова.';
    }
    if (status === 403) {
        return 'Эта страница доступна только администраторам.';
    }
    return `Ошибка запроса (${status})`;
}

async function request(path, {method = 'GET', body} = {}) {
    const token = sessionStorage.getItem(TOKEN_KEY);
    if (!token) {
        throw new ApiError(
            'Для работы с пользователями необходимо войти как администратор.',
            401,
            null,
        );
    }

    const headers = {Authorization: `Bearer ${token}`};
    if (body !== undefined) {
        headers['Content-Type'] = 'application/json';
    }

    let response;
    try {
        response = await fetch(path, {
            method,
            headers,
            body: body === undefined ? undefined : JSON.stringify(body),
        });
    } catch {
        throw new ApiError('Сервер недоступен. Попробуйте ещё раз.', 0, null);
    }

    const payload = await response.json().catch(() => null);
    if (!response.ok) {
        throw new ApiError(
            parseErrorMessage(response.status, payload),
            response.status,
            payload,
        );
    }

    return payload;
}

function setVisibleState(activeElement) {
    for (const element of [
        elements.initial,
        elements.loading,
        elements.empty,
        elements.error,
        elements.content,
    ]) {
        element.hidden = element !== activeElement;
    }
}

function showNotice(message, isError = false) {
    elements.notice.textContent = message;
    elements.notice.classList.toggle('error', isError);
    elements.notice.hidden = !message;
}

function createTextElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) {
        element.className = className;
    }
    element.textContent = text;
    return element;
}

function createAvatar(user) {
    const avatar = document.createElement('span');
    avatar.className = 'user-avatar';

    if (user.avatar_url) {
        const image = document.createElement('img');
        image.src = user.avatar_url;
        image.alt = '';
        image.addEventListener('error', () => {
            image.remove();
            avatar.textContent = user.username.slice(0, 1);
        }, {once: true});
        avatar.append(image);
    } else {
        avatar.textContent = user.username.slice(0, 1);
    }

    return avatar;
}

function formatCreatedDate(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
        return '—';
    }
    return new Intl.DateTimeFormat('ru-RU', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
    }).format(date);
}

function appendUserRow(user) {
    const row = elements.body.insertRow();

    const userCell = row.insertCell();
    const userContent = document.createElement('div');
    userContent.className = 'user-cell';
    userContent.append(createAvatar(user));
    const identity = document.createElement('span');
    identity.append(
        createTextElement('span', 'user-name', user.username),
        createTextElement('span', 'user-id', `ID ${user.id}`),
    );
    userContent.append(identity);
    userCell.append(userContent);

    const emailCell = row.insertCell();
    emailCell.textContent = user.email || 'Не указан';
    if (!user.email) {
        emailCell.className = 'muted';
    }

    const statusCell = row.insertCell();
    statusCell.append(createTextElement(
        'span',
        `badge badge-${user.status}`,
        statusLabels[user.status] || user.status,
    ));

    const roleCell = row.insertCell();
    roleCell.append(createTextElement(
        'span',
        `badge badge-${user.role}`,
        roleLabels[user.role] || user.role,
    ));

    row.insertCell().textContent = formatCreatedDate(user.created_date);

    const actionsCell = row.insertCell();
    const editButton = createTextElement('button', 'edit-button', 'Изменить');
    editButton.type = 'button';
    editButton.dataset.userId = String(user.id);
    editButton.setAttribute('aria-label', `Изменить пользователя ${user.username}`);
    actionsCell.append(editButton);
}

function renderUsers() {
    elements.body.replaceChildren();
    state.users.forEach(appendUserRow);

    const page = Math.floor(state.offset / PAGE_SIZE) + 1;
    const first = state.offset + 1;
    const last = state.offset + state.users.length;
    elements.range.textContent = state.users.length
        ? `Показаны пользователи ${first}–${last}`
        : 'Пользователи не найдены';
    elements.pageNumber.textContent = `Страница ${page}`;
    elements.previousPage.disabled = state.offset === 0;
    elements.nextPage.disabled = !state.hasNextPage;

    setVisibleState(state.users.length ? elements.content : elements.empty);
}

async function loadUsers({preserveNotice = false} = {}) {
    if (!preserveNotice) {
        showNotice('');
    }
    setVisibleState(elements.loading);
    elements.refreshButton.disabled = true;

    try {
        const users = await request(
            `/api/admin/users?offset=${state.offset}&limit=${REQUEST_SIZE}`,
        );
        state.users = users.slice(0, PAGE_SIZE);
        state.hasNextPage = users.length > PAGE_SIZE;
        renderUsers();
    } catch (error) {
        elements.errorMessage.textContent = error.message || 'Неизвестная ошибка.';
        const isAccessError = error.status === 401 || error.status === 403;
        elements.loginLink.hidden = !isAccessError;
        elements.retryButton.hidden = isAccessError;
        setVisibleState(elements.error);
        elements.range.textContent = 'Данные недоступны';
    } finally {
        elements.refreshButton.disabled = false;
    }
}

function openEditor(user) {
    state.editingUser = user;
    elements.id.value = String(user.id);
    elements.username.value = user.username;
    elements.email.value = user.email || '';
    elements.status.value = user.status;
    elements.role.value = user.role;
    elements.avatarUrl.value = user.avatar_url || '';
    elements.dialogTitle.textContent = user.username;
    elements.formError.hidden = true;
    elements.formError.textContent = '';
    elements.dialog.showModal();
    elements.username.focus();
}

function closeEditor() {
    if (!elements.saveButton.disabled) {
        elements.dialog.close();
        state.editingUser = null;
    }
}

function buildUpdate() {
    const original = state.editingUser;
    const current = {
        username: elements.username.value.trim(),
        email: elements.email.value.trim().toLowerCase() || null,
        status: elements.status.value,
        role: elements.role.value,
        avatar_url: elements.avatarUrl.value.trim() || null,
    };
    const update = {};

    for (const [field, value] of Object.entries(current)) {
        if (value !== (original[field] ?? null)) {
            update[field] = value;
        }
    }
    return update;
}

async function saveUser(event) {
    event.preventDefault();
    if (!elements.form.reportValidity() || !state.editingUser) {
        return;
    }

    const update = buildUpdate();
    if (!Object.keys(update).length) {
        elements.dialog.close();
        state.editingUser = null;
        showNotice('Изменений нет.');
        return;
    }

    if (
        update.status === 'blocked'
        && !window.confirm(`Заблокировать пользователя ${state.editingUser.username}?`)
    ) {
        return;
    }

    elements.saveButton.disabled = true;
    elements.saveButton.textContent = 'Сохранение...';
    elements.formError.hidden = true;

    try {
        const updatedUser = await request(
            `/api/admin/users/${state.editingUser.id}`,
            {method: 'PATCH', body: update},
        );
        const index = state.users.findIndex((user) => user.id === updatedUser.id);
        if (index !== -1) {
            state.users[index] = updatedUser;
        }
        elements.dialog.close();
        state.editingUser = null;
        renderUsers();
        showNotice(`Данные пользователя ${updatedUser.username} сохранены.`);
    } catch (error) {
        elements.formError.textContent = error.message || 'Не удалось сохранить изменения.';
        elements.formError.hidden = false;
    } finally {
        elements.saveButton.disabled = false;
        elements.saveButton.textContent = 'Сохранить';
    }
}

elements.body.addEventListener('click', (event) => {
    const button = event.target.closest('[data-user-id]');
    if (!button) {
        return;
    }
    const user = state.users.find((item) => item.id === Number(button.dataset.userId));
    if (user) {
        openEditor(user);
    }
});

elements.refreshButton.addEventListener('click', () => loadUsers());
elements.loadButton.addEventListener('click', () => loadUsers());
elements.retryButton.addEventListener('click', () => loadUsers());
elements.previousPage.addEventListener('click', () => {
    state.offset = Math.max(0, state.offset - PAGE_SIZE);
    loadUsers();
});
elements.nextPage.addEventListener('click', () => {
    if (state.hasNextPage) {
        state.offset += PAGE_SIZE;
        loadUsers();
    }
});
elements.closeDialog.addEventListener('click', closeEditor);
elements.cancelEdit.addEventListener('click', closeEditor);
elements.form.addEventListener('submit', saveUser);
elements.dialog.addEventListener('cancel', (event) => {
    if (elements.saveButton.disabled) {
        event.preventDefault();
    } else {
        state.editingUser = null;
    }
});

