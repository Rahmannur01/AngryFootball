import {
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_SIMULATION_WORKERS,
    MAX_SIMULATION_WORKERS
} from './config.js';
import { createHttpServer } from './http/createHttpServer.js';
import { SimulationWorkerPool } from './workers/SimulationWorkerPool.js';

const port = Number.parseInt(process.env.PORT ?? String(DEFAULT_PORT), 10);
const host = process.env.HOST ?? DEFAULT_HOST;
const workerCount = Number.parseInt(
    process.env.SIMULATION_WORKERS ?? String(DEFAULT_SIMULATION_WORKERS),
    10
);

if (!Number.isInteger(port) || port < 1 || port > 65_535) {
    throw new Error('PORT must be an integer between 1 and 65535');
}
if (!Number.isInteger(workerCount) || workerCount < 1 || workerCount > MAX_SIMULATION_WORKERS) {
    throw new Error(`SIMULATION_WORKERS must be an integer between 1 and ${MAX_SIMULATION_WORKERS}`);
}

const simulationService = new SimulationWorkerPool({ size: workerCount });
const server = createHttpServer({ simulationService });
server.listen(port, host, () => {
    console.log(
        `Simulation service listening on http://${host}:${port} with ${workerCount} workers`
    );
});

function shutdown(signal) {
    console.log(`${signal} received, stopping simulation service`);
    server.close(async (error) => {
        await simulationService.close();
        if (error) {
            console.error('Failed to stop simulation service', error);
            process.exitCode = 1;
        }
    });
}

process.once('SIGINT', () => shutdown('SIGINT'));
process.once('SIGTERM', () => shutdown('SIGTERM'));

