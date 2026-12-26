const POSITION_LABELS = {
    Goalkeeper: {
        label: 'Вратарь',
        short: 'ВРТ'
    },
    Defender: {
        label: 'Защитник',
        short: 'ЗАЩ'
    },
    Midfielder: {
        label: 'Полузащитник',
        short: 'ПЗ'
    },
    Attacker: {
        label: 'Нападающий',
        short: 'НАП'
    }
};

const IDENTITY_REVEAL_DELAY = 350;
const PHOTO_LOAD_TIMEOUT = 5000;
const MATCH_SEARCH_DELAY = 2000;
const START_PACK_SIZE = 11;
const ACHIEVEMENT_NOTIFICATION_DURATION = 3000;
const TROPHY_GROUPS = [
    { key: 'certificate', title: 'Грамоты' },
    { key: 'medal', title: 'Медали' },
    { key: 'cup', title: 'Кубки' }
];
const ROSTER_GROUPS = [
    { key: 'Goalkeeper', title: 'Вратари', short: 'ВРТ' },
    { key: 'Defender', title: 'Защитники', short: 'ЗАЩ' },
    { key: 'Midfielder', title: 'Полузащитники', short: 'ПЗ' },
    { key: 'Attacker', title: 'Нападающие', short: 'НАП' }
];
const POSITION_STATISTICS = {
    Goalkeeper: [
        { key: 'saves', label: 'Сейвы' },
        { key: 'goals_conceded', label: 'Пропущено' },
        { key: 'average_rating', label: 'Ср. рейтинг', rating: true }
    ],
    Defender: [
        { key: 'tackles', label: 'Отборы' },
        { key: 'interceptions', label: 'Перехваты' },
        { key: 'duels_won', label: 'Единоборства' }
    ],
    Midfielder: [
        { key: 'interceptions', label: 'Перехваты' },
        { key: 'key_passes', label: 'Ключ. передачи' },
        { key: 'dribbles_successful', label: 'Усп. обводки' }
    ],
    Attacker: [
        { key: 'shots_on_target', label: 'Удары в створ' },
        { key: 'goals', label: 'Голы' },
        { key: 'assists', label: 'Голевые передачи' }
    ]
};

export class HomeController {
    constructor({
        vue,
        achievementsApi,
        authApi,
        chestsApi,
        teamApi,
        lineupApi,
        matchesApi,
        playerPortraits,
        session,
        location = window.location
    }) {
        this.vue = vue;
        this.achievementsApi = achievementsApi;
        this.authApi = authApi;
        this.chestsApi = chestsApi;
        this.teamApi = teamApi;
        this.lineupApi = lineupApi;
        this.matchesApi = matchesApi;
        this.playerPortraits = playerPortraits;
        this.session = session;
        this.location = location;
        this.revealTimerId = null;
        this.photoTimerId = null;
        this.achievementNotificationTimerId = null;
        this.achievementNotificationQueue = [];
        this.state = vue.reactive({
            isLoading: true,
            isRosterVisible: false,
            isTrophyRoomVisible: false,
            focusedAchievementId: null,
            user: null,
            achievements: [],
            newlyAwardedAchievementIds: [],
            achievementNotification: null,
            chests: [],
            roster: [],
            lineup: null,
            matchSearch: {
                isVisible: false,
                isSearching: false,
                data: null,
                error: '',
                avatarFailed: false,
                playerAvatarFailed: false
            },
            matchHistory: {
                isVisible: false,
                isLoading: false,
                role: 'attack',
                matches: [],
                error: ''
            },
            notice: {
                type: '',
                text: ''
            },
            chest: {
                isOpening: false,
                isOpen: false,
                isComplete: false,
                pendingCount: 0
            },
            reveal: {
                isVisible: false,
                isSaving: false,
                isDelayElapsed: false,
                isIdentityVisible: false,
                isPhotoReady: false,
                index: 0,
                players: [],
                error: ''
            }
        });
    }

    get displayName() {
        return this.state.user?.username || 'Игрок';
    }

    get rosterGroups() {
        return ROSTER_GROUPS.map((group) => {
            const players = this.state.roster.filter(
                (player) => player.positionKey === group.key
            );

            return {
                ...group,
                players,
                representative: players[0] || null
            };
        });
    }

    get trophyGroups() {
        return TROPHY_GROUPS.map((group) => {
            const achievements = this.state.achievements.filter(
                (achievement) => achievement.difficulty === group.key
            );

            return {
                ...group,
                achievements,
                unlockedCount: achievements.filter(
                    (achievement) => achievement.unlocked
                ).length
            };
        });
    }

    get squadStatus() {
        if (this.state.roster.length === 0) return 'Открой стартовый набор';
        if (this.state.roster.length < 11) return 'Получены не все игроки';
        return 'Стартовая команда готова';
    }

    get lineupSlots() {
        const lineup = this.state.lineup;
        if (!lineup) return [];

        return Array.from(
            { length: lineup.requiredPlayers },
            (_, index) => ({
                number: index + 1,
                label: String(index + 1).padStart(2, '0'),
                isOccupied: index < lineup.placedPlayers
            })
        );
    }

    get lineupProgressPercent() {
        const lineup = this.state.lineup;
        if (!lineup?.requiredPlayers) return 0;

        return Math.min(
            100,
            Math.round(
                (lineup.placedPlayers / lineup.requiredPlayers) * 100
            )
        );
    }

    get starterContracts() {
        return Array.from({ length: START_PACK_SIZE }, (_, index) => {
            const number = index + 1;
            const chest = this.state.chests[index];
            const contractState = chest?.revealed_at
                ? 'received'
                : chest?.status === 'opened'
                    ? 'pending'
                    : 'locked';
            const stateLabels = {
                locked: 'закрыт',
                pending: 'ожидает просмотра',
                received: 'получен'
            };

            return {
                number,
                label: String(number).padStart(2, '0'),
                state: contractState,
                ariaLabel: `Контракт ${number}, ${stateLabels[contractState]}`
            };
        });
    }

    get receivedChestCount() {
        return this.state.chests.filter(
            (chest) => Boolean(chest.revealed_at)
        ).length;
    }

    get chestProgressPercent() {
        return Math.round(
            (this.receivedChestCount / START_PACK_SIZE) * 100
        );
    }

    get chestButtonLabel() {
        if (this.state.chest.isOpening) return 'Открываем…';
        if (this.state.chest.isComplete) return 'Получено';
        if (this.state.chest.isOpen) return 'Продолжить';
        return 'Открыть набор';
    }

    get currentReward() {
        return this.state.reveal.players[this.state.reveal.index] || null;
    }

    get rewardProgressPercent() {
        const totalRewards = this.state.reveal.players.length;
        if (totalRewards === 0) return 0;

        return Math.round(
            ((this.state.reveal.index + 1) / totalRewards) * 100
        );
    }

    get rewardButtonLabel() {
        if (!this.state.reveal.isIdentityVisible) return 'Раскрываем…';
        if (this.state.reveal.isSaving) return 'Сохраняем…';

        const isLast = this.state.reveal.index
            === this.state.reveal.players.length - 1;
        return isLast ? 'Забрать игрока' : 'Следующий игрок';
    }

    get matchOpponentInitials() {
        const username = this.state.matchSearch.data?.opponent?.username;
        return this.getInitials(username);
    }

    get matchPlayerInitials() {
        return this.getInitials(this.state.user?.username);
    }

    get matchHistorySummary() {
        const matches = this.state.matchHistory.matches;
        const sum = (field) => matches.reduce(
            (total, match) => total + (
                Number.isInteger(match[field]) ? match[field] : 0
            ),
            0
        );

        return {
            matches: matches.length,
            goals: sum('goals_scored'),
            shots: sum('shots_count'),
            objectsDestroyed: sum('objects_destroyed'),
            footballersDefeated: sum('footballers_defeated')
        };
    }

    getInitials(username) {
        if (typeof username !== 'string') return 'AF';

        return username
            .split(/[\s_-]+/)
            .filter(Boolean)
            .slice(0, 2)
            .map((part) => part[0]?.toUpperCase())
            .join('') || 'AF';
    }

    async initialize() {
        const token = this.session.getToken();

        if (!token) {
            this.goToAuth();
            return;
        }

        try {
            this.state.user = await this.authApi.getProfile(token);
            await Promise.all([
                this.refreshAchievements(token),
                this.refreshChests(token),
                this.refreshTeam(token),
                this.refreshLineupSummary(token)
            ]);
        } catch (error) {
            if (this.handleUnauthorized(error)) return;

            this.showNotice(
                'error',
                error.message || 'Не удалось загрузить главную страницу.'
            );
        } finally {
            this.state.isLoading = false;
        }
    }

    async refreshAchievements(token = this.session.getToken()) {
        const response = await this.achievementsApi.check(token);
        this.state.achievements = response.achievements;
        this.state.newlyAwardedAchievementIds =
            response.newly_awarded_ids;
        this.queueAchievementNotifications(
            response.newly_awarded_ids,
            response.achievements
        );
    }

    queueAchievementNotifications(achievementIds, achievements) {
        const achievementsById = new Map(
            achievements.map((achievement) => [achievement.id, achievement])
        );
        const newAchievements = achievementIds
            .map((achievementId) => achievementsById.get(achievementId))
            .filter(Boolean);

        if (newAchievements.length === 0) return;

        this.achievementNotificationQueue.push(...newAchievements);
        if (!this.state.achievementNotification) {
            this.showNextAchievementNotification();
        }
    }

    showNextAchievementNotification() {
        const achievement = this.achievementNotificationQueue.shift() || null;
        this.state.achievementNotification = achievement;

        if (!achievement) return;

        this.clearAchievementNotificationTimer();
        this.achievementNotificationTimerId = globalThis.setTimeout(() => {
            this.achievementNotificationTimerId = null;
            this.state.achievementNotification = null;
            this.showNextAchievementNotification();
        }, ACHIEVEMENT_NOTIFICATION_DURATION);
    }

    clearAchievementNotificationTimer() {
        if (this.achievementNotificationTimerId === null) return;

        globalThis.clearTimeout(this.achievementNotificationTimerId);
        this.achievementNotificationTimerId = null;
    }

    async refreshChests(token = this.session.getToken()) {
        const response = await this.chestsApi.getChests(token);
        this.applyChestState(response.chests || []);
    }

    async refreshTeam(token = this.session.getToken()) {
        const footballers = await this.teamApi.getPlayers(token);
        this.state.roster = footballers.map(
            (footballer) => this.normalizeFootballer(footballer)
        );
    }

    async refreshLineupSummary(token = this.session.getToken()) {
        const summary = await this.lineupApi.getSummary(token);
        this.state.lineup = {
            busId: summary.bus_id,
            placedPlayers: summary.placed_players,
            requiredPlayers: summary.required_players,
            isReady: summary.is_ready
        };
    }

    applyChestState(chests) {
        const orderedChests = [...chests].sort(
            (left, right) => left.id - right.id
        );

        this.state.chests = orderedChests;
        this.state.chest.isOpen = orderedChests.some(
            (chest) => chest.status === 'opened'
        );
        this.state.chest.pendingCount = orderedChests.filter(
            (chest) => chest.status === 'opened' && !chest.revealed_at
        ).length;
        this.state.chest.isComplete = orderedChests.length === START_PACK_SIZE
            && orderedChests.every(
                (chest) => chest.status === 'opened'
                    && Boolean(chest.revealed_at)
            );
    }

    mergeChestState(updatedChests) {
        const chestsById = new Map(
            this.state.chests.map((chest) => [chest.id, chest])
        );

        for (const chest of updatedChests) {
            chestsById.set(chest.id, chest);
        }

        this.applyChestState(
            [...chestsById.values()].sort((left, right) => left.id - right.id)
        );
    }

    openRoster() {
        this.state.isRosterVisible = true;
    }

    closeRoster() {
        this.state.isRosterVisible = false;
    }

    openTrophyRoom() {
        this.state.isTrophyRoomVisible = true;
        this.state.focusedAchievementId =
            this.state.achievements[0]?.id ?? null;
    }

    closeTrophyRoom() {
        this.state.isTrophyRoomVisible = false;
        this.state.focusedAchievementId = null;
    }

    focusAchievement(achievementId) {
        this.state.focusedAchievementId = achievementId;
    }

    async openMatchHistory() {
        this.state.matchHistory.isVisible = true;
        await this.loadMatchHistory();
    }

    closeMatchHistory() {
        this.state.matchHistory.isVisible = false;
    }

    async selectMatchHistoryRole(role) {
        if (
            !['attack', 'defense'].includes(role)
            || role === this.state.matchHistory.role
            || this.state.matchHistory.isLoading
        ) {
            return;
        }

        this.state.matchHistory.role = role;
        this.state.matchHistory.matches = [];
        this.state.matchHistory.error = '';
        await this.loadMatchHistory();
    }

    async loadMatchHistory() {
        if (this.state.matchHistory.isLoading) return;

        const token = this.session.getToken();
        this.state.matchHistory.isLoading = true;
        this.state.matchHistory.error = '';

        try {
            const response = await this.matchesApi.getHistory(
                token,
                {
                    limit: 10,
                    role: this.state.matchHistory.role
                }
            );
            this.state.matchHistory.matches = response.matches;
        } catch (error) {
            if (this.handleUnauthorized(error)) return;

            this.state.matchHistory.error = error.message
                || 'Не удалось загрузить историю матчей.';
        } finally {
            this.state.matchHistory.isLoading = false;
        }
    }

    async searchOpponent() {
        if (this.state.matchSearch.isSearching) return;

        const token = this.session.getToken();
        this.state.matchSearch.isVisible = true;
        this.state.matchSearch.isSearching = true;
        this.state.matchSearch.data = null;
        this.state.matchSearch.error = '';
        this.state.matchSearch.avatarFailed = false;
        this.state.matchSearch.playerAvatarFailed = false;
        const searchDelay = new Promise(resolve => {
            globalThis.setTimeout(resolve, MATCH_SEARCH_DELAY);
        });

        try {
            const [match] = await Promise.all([
                this.matchesApi.search(token),
                searchDelay
            ]);
            this.state.matchSearch.data = match;
        } catch (error) {
            await searchDelay;
            if (this.handleUnauthorized(error)) return;

            this.state.matchSearch.error = error.message
                || 'Не удалось найти противника.';
        } finally {
            this.state.matchSearch.isSearching = false;
        }
    }

    closeMatchSearch() {
        if (this.state.matchSearch.isSearching) return;
        this.state.matchSearch.isVisible = false;
    }

    handleOpponentAvatarError() {
        this.state.matchSearch.avatarFailed = true;
    }

    handleMatchPlayerAvatarError() {
        this.state.matchSearch.playerAvatarFailed = true;
    }

    openAttackScene() {
        const matchKey = this.state.matchSearch.data?.match_key;
        if (!matchKey) return;

        const query = new URLSearchParams({
            scene: 'attack',
            match_key: matchKey
        });
        this.location.assign(
            `../game/bus_constructor/index.html?${query.toString()}`
        );
    }

    logout() {
        this.session.clear();
        this.goToAuth();
    }

    async openChest() {
        if (this.state.chest.isOpening || this.state.chest.isComplete) return;

        const token = this.session.getToken();
        this.state.chest.isOpening = true;
        this.showNotice('', '');

        try {
            const response = await this.chestsApi.openStartPack(token);
            const rewards = Array.isArray(response.rewards)
                ? response.rewards
                : [];

            if (rewards.length === 0) {
                await this.refreshChests(token);
                this.showNotice('info', 'Новых футболистов для показа нет.');
                return;
            }

            await this.showChestPlayers(rewards);
        } catch (error) {
            if (this.handleUnauthorized(error)) return;

            this.showNotice(
                'error',
                error.message || 'Не удалось открыть стартовые сундуки.'
            );
        } finally {
            this.state.chest.isOpening = false;
        }
    }

    async showChestPlayers(rewards) {
        const players = rewards.map(
            (reward) => this.normalizeReward(reward)
        );
        const rewardChestIds = new Set(
            players.map((player) => player.chestId)
        );
        const openedAt = new Date().toISOString();

        this.applyChestState(
            this.state.chests.map((chest) => rewardChestIds.has(chest.id)
                ? {
                    ...chest,
                    status: 'opened',
                    opened_at: chest.opened_at || openedAt,
                    revealed_at: chest.revealed_at || null
                }
                : chest)
        );

        this.state.reveal.players = players;
        this.state.reveal.index = 0;
        this.state.reveal.error = '';
        this.state.reveal.isVisible = players.length > 0;

        await this.vue.nextTick();
        this.prepareCurrentRewardReveal();
    }

    prepareCurrentRewardReveal() {
        this.clearRevealTimer();

        const player = this.currentReward;
        if (!player) return;

        this.state.reveal.isIdentityVisible = false;
        this.state.reveal.isDelayElapsed = false;
        this.state.reveal.isPhotoReady = !player.portrait || player.imageFailed;
        this.preloadNextRewardPhoto();

        const delay = this.prefersReducedMotion()
            ? 0
            : IDENTITY_REVEAL_DELAY;
        this.revealTimerId = globalThis.setTimeout(() => {
            this.state.reveal.isDelayElapsed = true;
            this.revealTimerId = null;
            this.revealCurrentIdentity();
        }, delay);

        if (!this.state.reveal.isPhotoReady) {
            this.photoTimerId = globalThis.setTimeout(() => {
                player.imageFailed = true;
                this.state.reveal.isPhotoReady = true;
                this.photoTimerId = null;
                this.revealCurrentIdentity();
            }, PHOTO_LOAD_TIMEOUT);
        }
    }

    preloadNextRewardPhoto() {
        const nextPlayer = this.state.reveal.players[
            this.state.reveal.index + 1
        ];
        const ImageConstructor = globalThis.Image;

        if (!nextPlayer?.portrait || typeof ImageConstructor !== 'function') {
            return;
        }

        const image = new ImageConstructor();
        image.decoding = 'async';
        image.src = nextPlayer.portrait;
    }

    prefersReducedMotion() {
        return typeof globalThis.matchMedia === 'function'
            && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches;
    }

    clearRevealTimer() {
        if (this.revealTimerId !== null) {
            globalThis.clearTimeout(this.revealTimerId);
            this.revealTimerId = null;
        }

        if (this.photoTimerId !== null) {
            globalThis.clearTimeout(this.photoTimerId);
            this.photoTimerId = null;
        }
    }

    revealCurrentIdentity() {
        if (this.state.reveal.isDelayElapsed) {
            this.state.reveal.isIdentityVisible = true;
        }
    }

    async showNextReward() {
        if (
            this.state.reveal.isSaving
            || !this.state.reveal.isIdentityVisible
        ) return;

        const player = this.currentReward;
        if (!player) return;

        const token = this.session.getToken();
        this.state.reveal.isSaving = true;
        this.state.reveal.error = '';

        try {
            const revealed = await this.chestsApi.markRevealed(
                token,
                [player.chestId]
            );
            this.mergeChestState(revealed.chests || []);
            this.addPlayerToRoster(player);

            const nextIndex = this.state.reveal.index + 1;
            if (nextIndex < this.state.reveal.players.length) {
                this.state.reveal.index = nextIndex;
                await this.vue.nextTick();
                this.prepareCurrentRewardReveal();
                return;
            }

            const receivedCount = this.state.reveal.players.length;
            this.clearRevealTimer();
            this.state.reveal.isVisible = false;
            this.showNotice(
                'success',
                `Получено футболистов: ${receivedCount}.`
            );
        } catch (error) {
            if (this.handleUnauthorized(error)) return;

            this.state.reveal.error = error.message
                || 'Не удалось сохранить просмотр игрока.';
        } finally {
            this.state.reveal.isSaving = false;
        }
    }

    addPlayerToRoster(player) {
        const playerExists = this.state.roster.some(
            (rosterPlayer) => rosterPlayer.id === player.id
        );

        if (!playerExists) {
            this.state.roster.push(player);
        }
    }

    closeRewardReveal() {
        if (this.state.reveal.isSaving) return;

        this.clearRevealTimer();
        this.state.reveal.isVisible = false;
        this.state.reveal.error = '';
        this.showNotice(
            'info',
            'Открытие приостановлено. Его можно продолжить позже.'
        );
    }

    normalizeReward(reward) {
        const footballer = reward.footballer || {};
        return {
            ...this.normalizeFootballer(
                footballer,
                reward.character_type_id
            ),
            chestId: reward.chest_id
        };
    }

    normalizeFootballer(
        footballer,
        characterTypeId = footballer.character_type_id
    ) {
        const position = POSITION_LABELS[footballer.position] || {
            label: footballer.position || 'Позиция не указана',
            short: '—'
        };
        const name = footballer.name_ru || footballer.name_en || 'Футболист';
        const portrait = this.playerPortraits.getPortrait(
            characterTypeId,
            footballer.position
        );
        const hasStatistics = footballer.statistics !== null
            && typeof footballer.statistics === 'object';

        return {
            id: footballer.id,
            name,
            characterTypeId: characterTypeId ?? null,
            positionKey: footballer.position,
            position: position.label,
            shortPosition: position.short,
            number: footballer.number ?? '—',
            portrait,
            imageFailed: false,
            initials: this.createInitials(name),
            hasStatistics,
            statistics: hasStatistics
                ? this.normalizeFootballerStatistics(
                    footballer.position,
                    footballer.statistics
                )
                : []
        };
    }

    normalizeFootballerStatistics(position, statistics) {
        const fields = [
            { key: 'matches', label: 'Матчи' },
            { key: 'minutes', label: 'Минуты' },
            ...(POSITION_STATISTICS[position] || [])
        ];

        return fields.map((field) => {
            const value = statistics[field.key];
            const normalizedValue = typeof value === 'number'
                && Number.isFinite(value)
                ? field.rating
                    ? value.toFixed(1)
                    : value
                : '—';

            return {
                key: field.key,
                label: field.label,
                value: normalizedValue
            };
        });
    }

    createInitials(name) {
        return name
            .split(/\s+/)
            .filter(Boolean)
            .slice(0, 2)
            .map((part) => part[0]?.toUpperCase())
            .join('') || 'AF';
    }

    handlePlayerImageError(player) {
        player.imageFailed = true;

        if (
            player.chestId !== undefined
            && player.chestId === this.currentReward?.chestId
        ) {
            if (this.photoTimerId !== null) {
                globalThis.clearTimeout(this.photoTimerId);
                this.photoTimerId = null;
            }
            this.state.reveal.isPhotoReady = true;
            this.revealCurrentIdentity();
        }
    }

    handleRewardImageLoad(player) {
        if (player.chestId !== this.currentReward?.chestId) return;

        if (this.photoTimerId !== null) {
            globalThis.clearTimeout(this.photoTimerId);
            this.photoTimerId = null;
        }
        this.state.reveal.isPhotoReady = true;
        this.revealCurrentIdentity();
    }

    handleUnauthorized(error) {
        if (error.status !== 401) return false;

        this.session.clear();
        this.goToAuth();
        return true;
    }

    showNotice(type, text) {
        this.state.notice = { type, text };
    }

    goToAuth() {
        this.location.assign('./index.html');
    }

    expose() {
        return {
            state: this.state,
            displayName: this.vue.computed(() => this.displayName),
            rosterGroups: this.vue.computed(() => this.rosterGroups),
            trophyGroups: this.vue.computed(() => this.trophyGroups),
            squadStatus: this.vue.computed(() => this.squadStatus),
            lineupSlots: this.vue.computed(() => this.lineupSlots),
            lineupProgressPercent: this.vue.computed(
                () => this.lineupProgressPercent
            ),
            starterContracts: this.vue.computed(() => this.starterContracts),
            receivedChestCount: this.vue.computed(
                () => this.receivedChestCount
            ),
            chestProgressPercent: this.vue.computed(
                () => this.chestProgressPercent
            ),
            chestButtonLabel: this.vue.computed(() => this.chestButtonLabel),
            currentReward: this.vue.computed(() => this.currentReward),
            rewardProgressPercent: this.vue.computed(
                () => this.rewardProgressPercent
            ),
            rewardButtonLabel: this.vue.computed(() => this.rewardButtonLabel),
            matchOpponentInitials: this.vue.computed(
                () => this.matchOpponentInitials
            ),
            matchPlayerInitials: this.vue.computed(
                () => this.matchPlayerInitials
            ),
            matchHistorySummary: this.vue.computed(
                () => this.matchHistorySummary
            ),
            openRoster: this.openRoster.bind(this),
            closeRoster: this.closeRoster.bind(this),
            openTrophyRoom: this.openTrophyRoom.bind(this),
            closeTrophyRoom: this.closeTrophyRoom.bind(this),
            focusAchievement: this.focusAchievement.bind(this),
            openMatchHistory: this.openMatchHistory.bind(this),
            closeMatchHistory: this.closeMatchHistory.bind(this),
            loadMatchHistory: this.loadMatchHistory.bind(this),
            selectMatchHistoryRole:
                this.selectMatchHistoryRole.bind(this),
            logout: this.logout.bind(this),
            openChest: this.openChest.bind(this),
            showNextReward: this.showNextReward.bind(this),
            closeRewardReveal: this.closeRewardReveal.bind(this),
            searchOpponent: this.searchOpponent.bind(this),
            closeMatchSearch: this.closeMatchSearch.bind(this),
            openAttackScene: this.openAttackScene.bind(this),
            handleOpponentAvatarError: this.handleOpponentAvatarError.bind(this),
            handleMatchPlayerAvatarError:
                this.handleMatchPlayerAvatarError.bind(this),
            handlePlayerImageError: this.handlePlayerImageError.bind(this),
            handleRewardImageLoad: this.handleRewardImageLoad.bind(this)
        };
    }
}
