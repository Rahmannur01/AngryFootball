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

