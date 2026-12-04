import http from 'node:http';
import Matter from 'matter-js';
import { MAX_REQUEST_BYTES } from '../config.js';
import { SimulationError } from '../errors.js';

const JSON_HEADERS = Object.freeze({
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store'
});

function sendJson(response, status, payload) {
    response.writeHead(status, JSON_HEADERS);
    response.end(JSON.stringify(payload));
}

function formatNumber(value, digits = 3) {
    return Number.isFinite(value) ? Number(value).toFixed(digits) : 'n/a';
}

function logCompletedShot(logger, payload, result, processingMs) {
    const source = payload?.source?.type ?? (payload?.world ? 'world' : 'unknown');
    const goal = result?.result?.goal_scored ? 'yes' : 'no';
    logger.info?.(
        '[simulation] ' +
        `shot=${result?.sequence ?? payload?.sequence ?? 'n/a'} ` +
        `source=${source} ` +
        `type=${payload?.shot?.type ?? 'normal'} ` +
        `angle=${formatNumber(payload?.shot?.angle, 4)} ` +
        `power=${formatNumber(payload?.shot?.power, 4)} ` +
        `ability_ms=${formatNumber(payload?.shot?.ability_activation_ms)} ` +
        `status=${result?.status ?? 'unknown'} ` +
        `goal=${goal} ` +
        `objects=${result?.result?.objects_remaining ?? 'n/a'} ` +
        `footballers=${result?.result?.footballers_remaining ?? 'n/a'} ` +
        `ticks=${result?.ticks ?? 'n/a'} ` +
        `world_ms=${formatNumber(result?.simulated_ms)} ` +
        `processing_ms=${formatNumber(processingMs)}`
    );
}

async function readJson(request) {
    const chunks = [];
    let size = 0;

    for await (const chunk of request) {
        size += chunk.length;
        if (size > MAX_REQUEST_BYTES) {
            const error = new SimulationError('Request body is too large', {
                code: 'request_too_large',
                status: 413
            });
            throw error;
        }
        chunks.push(chunk);
    }

    try {
        return JSON.parse(Buffer.concat(chunks).toString('utf8'));
    } catch {
        throw new SimulationError('Request body must contain valid JSON', {
            code: 'invalid_json',
            status: 400
        });
    }
}

export function createHttpServer({ simulationService, logger = console }) {
    return http.createServer(async (request, response) => {
        try {
            const url = new URL(request.url, 'http://simulation.local');

            if (request.method === 'GET' && url.pathname === '/health') {
                sendJson(response, 200, {
                    status: 'ok',
                    service: 'angry-football-simulation',
                    matter_version: Matter.version
                });
                return;
            }

            if (request.method === 'POST' && url.pathname === '/simulate/shot') {
                const payload = await readJson(request);
                const startedAt = performance.now();
                const result = await simulationService.simulateShot(payload);
                logCompletedShot(
                    logger,
                    payload,
                    result,
                    performance.now() - startedAt
                );
                sendJson(response, 200, result);
                return;
            }

            sendJson(response, 404, {
                error: { code: 'not_found', message: 'Route not found' }
            });
        } catch (error) {
            const knownError = error instanceof SimulationError;
            const status = knownError ? error.status : 500;
            if (!knownError) logger.error('Simulation request failed', error);
            if (!response.headersSent && !response.destroyed) {
                sendJson(response, status, {
                    error: {
                        code: knownError ? error.code : 'internal_error',
                        message: knownError ? error.message : 'Simulation failed'
                    }
                });
            }
        }
    });
}

