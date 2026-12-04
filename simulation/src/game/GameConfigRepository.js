import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { ValidationError } from '../errors.js';

const DEFAULT_DATA_DIRECTORY = fileURLToPath(
    new URL('../../../public/game/bus_constructor/', import.meta.url)
);

function readJson(path, label) {
    try {
        return JSON.parse(readFileSync(path, 'utf8'));
    } catch (error) {
        throw new Error(`Failed to load ${label} from ${path}: ${error.message}`);
    }
}

export class GameConfigRepository {
    constructor({ dataDirectory = process.env.GAME_DATA_DIR ?? DEFAULT_DATA_DIRECTORY } = {}) {
        this.dataDirectory = dataDirectory;
        this.scenes = readJson(join(dataDirectory, 'scenes_data.json'), 'bus scenes');
        this.ragdoll = readJson(join(dataDirectory, 'Player_ragdoll.json'), 'ragdoll configuration');
    }

    getBus(busId) {
        const entry = Object.entries(this.scenes).find(([, scene]) => scene.id === busId);
        if (!entry) throw new ValidationError(`source.defense.bus_id: unknown bus id ${busId}`);
        return { key: entry[0], scene: entry[1] };
    }

    getPlayer(characterTypeId) {
        const player = this.ragdoll.players?.[`Player_${characterTypeId}`];
        if (!player) {
            throw new ValidationError(
                `source.defense.players: unknown character type ${characterTypeId}`
            );
        }
        return player;
    }

    getGoalkeeper() {
        if (!this.ragdoll.goalkeeper) throw new Error('Goalkeeper configuration is missing');
        return this.ragdoll.goalkeeper;
    }

    getRagdollCommon() {
        if (!this.ragdoll.common) throw new Error('Ragdoll common configuration is missing');
        return this.ragdoll.common;
    }

    get rulesVersion() {
        return Number.isInteger(this.ragdoll.version) ? this.ragdoll.version : 1;
    }
}

