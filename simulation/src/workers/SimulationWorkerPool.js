import { Worker } from 'node:worker_threads';
import {
    DEFAULT_SIMULATION_WORKERS,
    MAX_SIMULATION_WORKERS
} from '../config.js';
import { SimulationError } from '../errors.js';

const WORKER_URL = new URL('./SimulationWorker.js', import.meta.url);

function validateSize(value) {
    if (!Number.isInteger(value) || value < 1 || value > MAX_SIMULATION_WORKERS) {
        throw new Error(
            `Simulation worker count must be an integer between 1 and ${MAX_SIMULATION_WORKERS}`
        );
    }
    return value;
}

function workerFailure() {
    return new SimulationError('Simulation worker failed', {
        code: 'simulation_worker_failed',
        status: 500
    });
}

export class SimulationWorkerPool {
    constructor({ size = DEFAULT_SIMULATION_WORKERS, logger = console } = {}) {
        this.size = validateSize(size);
        this.logger = logger;
        this.workers = new Set();
        this.queue = [];
        this.nextJobId = 1;
        this.closing = false;

        for (let index = 0; index < this.size; index += 1) this.spawnWorker();
    }

    simulateShot(payload) {
        if (this.closing) {
            return Promise.reject(new SimulationError('Simulation service is stopping', {
                code: 'simulation_service_stopping',
                status: 503
            }));
        }

        return new Promise((resolve, reject) => {
            this.queue.push({
                id: this.nextJobId,
                payload,
                resolve,
                reject
            });
            this.nextJobId += 1;
            this.dispatch();
        });
    }

    getStats() {
        let busyWorkers = 0;
        for (const state of this.workers) {
            if (state.job) busyWorkers += 1;
        }
        return {
            workers: this.workers.size,
            busy_workers: busyWorkers,
            queued_jobs: this.queue.length
        };
    }

    async close() {
        if (this.closing) return;
        this.closing = true;
        const error = new SimulationError('Simulation service is stopping', {
            code: 'simulation_service_stopping',
            status: 503
        });
        for (const job of this.queue.splice(0)) job.reject(error);
        const workers = [...this.workers];
        this.workers.clear();
        await Promise.all(workers.map(async (state) => {
            state.closed = true;
            if (state.job) state.job.reject(error);
            await state.worker.terminate();
        }));
    }

    spawnWorker() {
        if (this.closing) return;
        const worker = new Worker(WORKER_URL, {
            execArgv: process.execArgv.filter((argument) => !argument.startsWith('--input-type'))
        });
        const state = { worker, job: null, closed: false };
        this.workers.add(state);

        worker.on('message', (message) => this.handleMessage(state, message));
        worker.on('error', (error) => this.handleWorkerFailure(state, error));
        worker.on('exit', (code) => {
            if (!state.closed && code !== 0) {
                this.handleWorkerFailure(state, new Error(`Worker exited with code ${code}`));
            }
        });
    }

    handleMessage(state, message) {
        const job = state.job;
        if (!job || message?.jobId !== job.id) {
            this.handleWorkerFailure(state, new Error('Worker returned an unexpected job id'));
            return;
        }

        state.job = null;
        if (message.error) {
            job.reject(new SimulationError(message.error.message, {
                code: message.error.code,
                status: message.error.status
            }));
        } else {
            job.resolve(message.result);
        }
        this.dispatch();
    }

    handleWorkerFailure(state, error) {
        if (state.closed) return;
        state.closed = true;
        this.workers.delete(state);
        this.logger.error('Simulation worker failed', error);
        if (state.job) {
            state.job.reject(workerFailure());
            state.job = null;
        }
        void state.worker.terminate();
        if (!this.closing) {
            this.spawnWorker();
            this.dispatch();
        }
    }

    dispatch() {
        if (this.closing || this.queue.length === 0) return;
        for (const state of this.workers) {
            if (this.queue.length === 0) break;
            if (state.closed || state.job) continue;
            const job = this.queue.shift();
            state.job = job;
            state.worker.postMessage({ jobId: job.id, payload: job.payload });
        }
    }
}
