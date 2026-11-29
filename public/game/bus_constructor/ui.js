const GAME_POSITION_LABELS = Object.freeze({
    Goalkeeper: { full: 'Вратарь', short: 'ВРТ' },
    Defender: { full: 'Защитник', short: 'ЗАЩ' },
    Midfielder: { full: 'Полузащитник', short: 'ПЗ' },
    Attacker: { full: 'Нападающий', short: 'НАП' }
});

const SURNAME_PARTICLES = new Set([
    'аль', 'бен', 'бин', 'ван', 'да', 'де', 'делла', 'ден', 'дер',
    'ди', 'дос', 'ду', 'ибн', 'ла', 'ле', 'мак', 'фон', 'эль'
]);

function getPlayerSurname(fullName) {
    const nameParts = String(fullName || '')
        .trim()
        .split(/\s+/)
        .filter(Boolean);

    if (nameParts.length <= 1) return nameParts[0] || 'Игрок';

    if (nameParts[0].endsWith('.')) {
        return nameParts.slice(1).join(' ');
    }

    let surnameStart = nameParts.length - 1;
    for (let index = 1; index < nameParts.length - 1; index += 1) {
        if (SURNAME_PARTICLES.has(nameParts[index].toLowerCase())) {
            surnameStart = index;
            break;
        }
    }

    return nameParts.slice(surnameStart).join(' ');
}

class BusSceneUI {
    constructor() {
        this.playerTypesPortraitPath = {};
        this.playersList = [];
        this.playerTypesList = [];

        this.portraitElements = document.getElementsByClassName('player-photo');
        this.portraitElementsParent = document.getElementsByClassName('player-card');
        this.playersPanel = document.getElementById('players-panel');
        this.testBusButton = document.getElementById('test-bus-btn');
        this.changeBusButton = document.getElementById('change-bus-btn');
        this.randomLineupButton = document.getElementById('random-lineup-btn');
        this.saveLineupButton = document.getElementById('save-lineup-btn');
        this.homeButton = document.getElementById('home-btn');
        this.exitTestButton = document.getElementById('exit-test-btn');
        this.restartTestButton = document.getElementById('restart-test-btn');
        this.lineupExitOverlay = document.getElementById(
            'lineup-exit-overlay'
        );
        this.lineupSaveExitButton = document.getElementById(
            'lineup-save-exit-btn'
        );
        this.lineupExitWithoutSaveButton = document.getElementById(
            'lineup-exit-without-save-btn'
        );
        this.lineupExitPending = false;
        this.matchCountersElement = document.getElementById('match-counters');
        this.goalsCounterContainer = document.getElementById('goals-counter');
        this.shootUsedCounterElement = document.getElementById('shots-count');
        this.goalsCounterElement = document.getElementById('goals-count');
        this.goalEffectElement = document.getElementById('goal-effect');
        this.goalEffectTimer = null;

        this.currentPlayerType = -1;
        this.currentClickedCard = null;

        // Вызывается при клике: (type, card, cardId, footballerId)
        this.onCardSelected = null;
        this.actionHandlers = {};

        this.shotTypesPanel = document.getElementById('shot-types-panel');
        this.shotTypeButtons = this.shotTypesPanel.querySelectorAll('.shot-type-btn');
        this.bombCountElement = document.getElementById("bomb-count");
        this.boostCountElement = document.getElementById("boost-count");

        this.selectedShotType = 'normal';

        this.shotTypeButtons.forEach(button => {
            button.onclick = () => {
                this.selectShotType(button.dataset.shotType);
            };
        });

        this.testBusButton.onclick = () => this.actionHandlers.onStartTest?.();
        this.changeBusButton.onclick = () => this.actionHandlers.onChangeBus?.();
        this.randomLineupButton.onclick = () => this.actionHandlers.onRandomLineup?.();
        this.saveLineupButton.onclick = () => this.actionHandlers.onSaveLineup?.();
        this.homeButton.onclick = (event) => {
            if (!this.actionHandlers.onRequestExit) return;
            event.preventDefault();
            this.actionHandlers.onRequestExit();
        };
        this.exitTestButton.onclick = () => this.actionHandlers.onExitTest?.();
        this.restartTestButton.onclick = () => this.actionHandlers.onRestartTest?.();
        this.lineupSaveExitButton.onclick = () => (
            this.actionHandlers.onSaveAndExit?.()
        );
        this.lineupExitWithoutSaveButton.onclick = () => (
            this.actionHandlers.onExitWithoutSaving?.()
        );
        this.lineupExitOverlay.onclick = (event) => {
            if (
                event.target === this.lineupExitOverlay &&
                !this.lineupExitPending
            ) {
                this.hideLineupExitConfirmation();
            }
        };
        this.lineupExitKeyHandler = (event) => {
            if (
                event.key === 'Escape' &&
                !this.lineupExitOverlay.hidden &&
                !this.lineupExitPending
            ) {
                this.hideLineupExitConfirmation();
            }
        };
        document.addEventListener('keydown', this.lineupExitKeyHandler);

        this.selectShotType('normal');
    }

    setActionHandlers(handlers) {
        this.actionHandlers = { ...handlers };
    }

    setSaveLineupAvailable(available) {
        this.saveLineupButton.disabled = !available;
    }

    setSaveLineupPending(pending) {
        this.saveLineupButton.disabled = pending;
        this.testBusButton.disabled = pending;
        this.changeBusButton.disabled = pending;
        this.randomLineupButton.disabled = pending;
        this.saveLineupButton.textContent = pending
            ? 'Сохранение…'
            : 'Сохранить';
    }

    showLineupExitConfirmation() {
        this.lineupExitOverlay.hidden = false;
        this.lineupSaveExitButton.focus();
    }

    hideLineupExitConfirmation() {
        this.lineupExitOverlay.hidden = true;
    }

    setLineupExitPending(pending) {
        this.lineupExitPending = pending;
        this.lineupSaveExitButton.disabled = pending;
        this.lineupExitWithoutSaveButton.disabled = pending;
        this.lineupSaveExitButton.textContent = pending
            ? 'Сохранение…'
            : 'Сохранить и выйти';
    }


    addPortrait(type, path) {
        if (
            this.playerTypesPortraitPath[type]
            === undefined
        ) {
            this.playerTypesPortraitPath[type] = path;
        }
    }


    drawPlayers(players) {
        this.playersList = Array.isArray(players) ? players : [];
        this.playerTypesList = this.playersList.map(
            player => player.character_type_id
        );

        for (let i = 0; i < this.playersList.length; i++) {
            const player = this.playersList[i];
            const type = player.character_type_id;
            const element = this.portraitElements[i];
            if (!element) {
                break;
            }
            this.drawPortrait(
                type,
                element
            );
            const card = element.closest('.player-card');
            if (!card) {
                continue;
            }
            this.drawPlayerDetails(player, card);
            card.onclick = () => {
                // Если игрок уже использован
                if (!element.querySelector('img')) {
                    return;
                }
                this.currentPlayerType = type;
                this.currentClickedCard = card;
                this.clickedCard(card);
                if (this.onCardSelected) {
                    this.onCardSelected(type, card, i, player.id);
                }
            };
        }
    }

    drawPlayerDetails(player, card) {
        let details = card.querySelector('.player-card__details');

        if (!details) {
            details = document.createElement('div');
            details.className = 'player-card__details';
            details.innerHTML = `
                <strong class="player-card__name"></strong>
                <span class="player-card__position"></span>
            `;
            card.append(details);
        }

        const name = player.name_ru || player.name_en || 'Игрок';
        const surname = getPlayerSurname(name);
        const positionLabels = GAME_POSITION_LABELS[player.position];
        const fullPosition = positionLabels?.full
            || player.position
            || 'Без позиции';
        const shortPosition = positionLabels?.short || fullPosition;

        details.querySelector('.player-card__name').textContent = surname;
        details.querySelector('.player-card__position').textContent = shortPosition;
        card.title = `${name} · ${fullPosition}`;
        card.setAttribute('aria-label', `${name}, ${fullPosition}`);
    }

    reloadPortraits() {
        this.currentPlayerType = -1;
        this.currentClickedCard = null;
        this.clearSelection();
        this.drawPlayers(this.playersList);
    }


    drawPortrait(type, element) {
        const path = this.playerTypesPortraitPath[type];
        if (!element || !path) {
            return;
        }
        element.innerHTML = `
            <img
                src="${path}"
                alt="Player ${type}"
            >
        `;
    }

    clickedCard(selectedCard) {
        for (let i = 0; i < this.portraitElementsParent.length; i++) {
            this.portraitElementsParent[i].classList.remove('selected');
        }
        selectedCard.classList.add(
            'selected'
        );
    }


    markCardUsed(cardId) {
        const portrait = this.portraitElements[cardId];
        if (portrait) portrait.innerHTML = '';
        this.clearSelection();
    }

    restoreCard(cardId, type) {
        this.drawPortrait(type, this.portraitElements[cardId]);
    }

    setTestMode(active) {
        this.playersPanel.style.display = active ? 'none' : '';
        this.testBusButton.hidden = active;
        this.changeBusButton.hidden = active;
        this.randomLineupButton.hidden = active;
        this.saveLineupButton.hidden = active;
        this.exitTestButton.hidden = !active;
        this.restartTestButton.hidden = !active;
        this.setMatchCountersVisible(active);
        this.shotTypesPanel.hidden = !active;
    }

    setMatchCountersVisible(visible) {
        this.matchCountersElement.hidden = !visible;
        this.matchCountersElement.style.display = visible ? 'flex' : '';
    }

    setActiveShotTypesPanel(active, specialShotsLeft) {
        this.shotTypesPanel.classList.toggle('locked', !active);
        this.shotTypesPanel.setAttribute('aria-disabled', String(!active));

        this.shotTypeButtons.forEach(button => {
            const type = button.dataset.shotType;
            const available =
                type === 'normal' || specialShotsLeft[type] > 0;

            button.disabled = !active || !available;
        });

        if (
            active &&
            this.selectedShotType !== 'normal' &&
            specialShotsLeft[this.selectedShotType] <= 0
        ) {
            this.selectShotType('normal');
        }
    }

    updateSpecialShotCount(specialShotsLeft) {
        this.bombCountElement.textContent = specialShotsLeft.bomb;
        this.boostCountElement.textContent = specialShotsLeft.boost;
    }

    setShootCount(count) {
        this.shootUsedCounterElement.textContent = `${count}`;
    }

    setGoalCount(count) {
        this.goalsCounterElement.textContent = `${count}`;
    }

    showGoalEffect() {
        if (!this.goalEffectElement || !this.goalsCounterContainer) return;

        globalThis.clearTimeout(this.goalEffectTimer);
        this.goalEffectElement.hidden = false;
        this.goalEffectElement.classList.remove('goal-effect--active');
        this.goalsCounterContainer.classList.remove(
            'match-counter--goal-pop'
        );

        // Reflow allows the animation to restart for every confirmed goal.
        void this.goalEffectElement.offsetWidth;
        this.goalEffectElement.classList.add('goal-effect--active');
        this.goalsCounterContainer.classList.add(
            'match-counter--goal-pop'
        );

        this.goalEffectTimer = globalThis.setTimeout(() => {
            this.goalEffectElement.hidden = true;
            this.goalEffectElement.classList.remove('goal-effect--active');
            this.goalsCounterContainer.classList.remove(
                'match-counter--goal-pop'
            );
            this.goalEffectTimer = null;
        }, 850);
    }

    selectShotType(type) {
        const selectedButton = [...this.shotTypeButtons].find(
            button => button.dataset.shotType === type
        );

        if (!selectedButton || selectedButton.disabled) return;

        this.selectedShotType = type;

        this.shotTypeButtons.forEach(button => {
            const selected = button === selectedButton;

            button.classList.toggle('selected', selected);
            button.setAttribute('aria-pressed', String(selected));
        });
    }

    getSelectedShotType() {
        return this.selectedShotType;
    }

    destroy() {
        globalThis.clearTimeout(this.goalEffectTimer);
        this.goalEffectTimer = null;
        if (this.goalEffectElement) {
            this.goalEffectElement.hidden = true;
            this.goalEffectElement.classList.remove('goal-effect--active');
        }
        this.goalsCounterContainer?.classList.remove(
            'match-counter--goal-pop'
        );
        this.clearSelection();
        for (const element of this.portraitElements) {
            const card = element.closest('.player-card');
            if (card) card.onclick = null;
        }
        this.shotTypeButtons.forEach(button => {
            button.onclick = null;
        });
        document.removeEventListener('keydown', this.lineupExitKeyHandler);
        this.homeButton.onclick = null;
        this.lineupSaveExitButton.onclick = null;
        this.lineupExitWithoutSaveButton.onclick = null;
        this.lineupExitOverlay.onclick = null;
        this.hideLineupExitConfirmation();
        for (const button of [
            this.testBusButton,
            this.changeBusButton,
            this.randomLineupButton,
            this.saveLineupButton,
            this.exitTestButton,
            this.restartTestButton
        ]) {
            button.onclick = null;
        }
        this.onCardSelected = null;
        this.actionHandlers = {};
    }

    getSelectedPlayerType() {
        return this.currentPlayerType;
    }
    clearSelection() {
        if (this.currentClickedCard) {
            this.currentClickedCard
                .classList.remove(
                    'selected'
                );
        }
        this.currentPlayerType = -1;
        this.currentClickedCard = null;
    }
}
