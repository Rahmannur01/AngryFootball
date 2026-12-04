import { parentPort } from 'node:worker_threads';
import { SimulationError } from '../errors.js';
import { SimulationService } from '../simulation/SimulationService.js';

if (!parentPort) {
    throw new Error('SimulationWorker must run inside a worker thread');
}

const simulationService = new SimulationService();

parentPort.on('message', ({ jobId, payload }) => {
    try {
        parentPort.postMessage({
            jobId,
            result: simulationService.simulateShot(payload)
        });
    } catch (error) {
        const knownError = error instanceof SimulationError;
        parentPort.postMessage({
            jobId,
            error: {
                message: knownError ? error.message : 'Simulation failed',
                code: knownError ? error.code : 'internal_error',
                status: knownError ? error.status : 500
            }
        });
    }
});
