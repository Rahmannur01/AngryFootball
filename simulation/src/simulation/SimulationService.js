import { ShotRequestResolver } from '../validation/ShotRequestResolver.js';
import { ShotSimulator } from './ShotSimulator.js';

export class SimulationService {
    constructor(simulator = new ShotSimulator(), requestResolver = new ShotRequestResolver()) {
        this.simulator = simulator;
        this.requestResolver = requestResolver;
    }

    simulateShot(payload) {
        return this.simulator.simulate(this.requestResolver.resolve(payload));
    }
}

