import http from 'node:http';
import Matter from 'matter-js';
import { MAX_REQUEST_BYTES } from '../config.js';
import { SimulationError } from '../errors.js';
import { compareClientWorld } from '../simulation/ClientWorldComparator.js';

const JSON_HEADERS = Object.freeze({
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store'
});

function sendJson(response, status, payload) {
    response.writeHead(status, JSON_HEADERS);
    response.end(JSON.stringify(payload));
}

function logWorldComparison(logger, payload, result) {
    if (!payload?.client_world) {
        logger.info?.(
            `[simulation] shot=${result.sequence} diff=unavailable ` +
            `goal=${result.result?.goal_scored === true} ` +
            `post_hit=${result.post_hit === true} ` +
            `saved=${result.world_source ?? 'server'}`
        );
        return;
    }

    const comparison = compareClientWorld({
        clientWorld: payload.client_world,
        initialState: result.initial_comparison_state,
        serverState: result.comparison_state
    });
    const destruction = comparison.destruction;
    const objectsDifference =
        destruction.client_objects - destruction.server_objects;
    const footballersDifference =
        destruction.client_footballers - destruction.server_footballers;
    logger.info?.(
        `[simulation] shot=${result.sequence} ` +
        `diff_objects=${objectsDifference} ` +
        `diff_footballers=${footballersDifference} ` +
        `diff_hp_avg=${comparison.footballer_health.average_extra_damage} ` +
        `diff_hp_max=${comparison.footballer_health.max_extra_damage} ` +
        `diff_position_avg_px=${comparison.positions.average_difference_px} ` +
        `structure_errors=${comparison.structure_errors.length} ` +
        `goal=${result.result?.goal_scored === true} ` +
        `post_hit=${result.post_hit === true} ` +
        `saved=${result.world_source}`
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
                const result = await simulationService.simulateShot(payload);
                logWorldComparison(logger, payload, result);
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

