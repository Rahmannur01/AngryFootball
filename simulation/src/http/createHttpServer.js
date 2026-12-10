import http from 'node:http';
import Matter from 'matter-js';
import { MAX_REQUEST_BYTES } from '../config.js';
import { SimulationError } from '../errors.js';
import {
    compareClientWorld
} from '../simulation/ClientWorldComparator.js';

const JSON_HEADERS = Object.freeze({
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store'
});

function sendJson(response, status, payload) {
    response.writeHead(status, JSON_HEADERS);
    response.end(JSON.stringify(payload));
}

function normalizedDamageEvents(events) {
    return events.map(event => ({
        tick: event.tick,
        entity_id: event.entity_id,
        source_id: event.source_id ?? event.source_entity_id ?? null,
        impact_speed: event.impact_speed,
        damage: event.damage ?? event.amount,
        destroyed: event.destroyed ?? event.hp <= 0
    })).sort((left, right) =>
        left.tick - right.tick ||
        left.entity_id.localeCompare(right.entity_id) ||
        String(left.source_id).localeCompare(String(right.source_id))
    );
}

function damageEventsMatch(left, right) {
    return left?.tick === right?.tick &&
        left?.entity_id === right?.entity_id &&
        left?.source_id === right?.source_id &&
        Math.abs(left.impact_speed - right.impact_speed) <= 0.001 &&
        Math.abs(left.damage - right.damage) <= 0.001 &&
        left.destroyed === right.destroyed;
}

function formatDamageEvent(event) {
    if (!event) return 'none';
    const safe = value => String(value ?? 'none').replaceAll(/\s+/g, '_');
    return [
        event.tick,
        safe(event.entity_id),
        safe(event.source_id),
        Number(event.impact_speed.toFixed(3)),
        Number(event.damage.toFixed(3)),
        event.destroyed
    ].join(':');
}

function eventTraceSummary(payload, result) {
    if (!payload?.client_trace) return '';
    const preparationSummary =
        ` client_preparation_ticks=${payload.client_trace.preparation_ticks}` +
        ` client_preparation_status=${payload.client_trace.preparation_status}` +
        ` server_preparation_ticks=${result.preparation?.ticks ?? 'none'}` +
        ` server_preparation_status=${result.preparation?.status ?? 'none'}`;
    const clientEvents = normalizedDamageEvents(payload.client_trace.events);
    const serverEvents = normalizedDamageEvents(
        (result.events ?? []).filter(event => event.type === 'damage')
    );
    const length = Math.max(clientEvents.length, serverEvents.length);
    let mismatchIndex = -1;
    for (let index = 0; index < length; index += 1) {
        if (!damageEventsMatch(clientEvents[index], serverEvents[index])) {
            mismatchIndex = index;
            break;
        }
    }
    if (mismatchIndex === -1) {
        return ` event_trace=match client_events=${clientEvents.length}` +
            ` server_events=${serverEvents.length}` + preparationSummary;
    }
    return ` event_trace=mismatch event_diff_index=${mismatchIndex}` +
        ` client_event=${formatDamageEvent(clientEvents[mismatchIndex])}` +
        ` server_event=${formatDamageEvent(serverEvents[mismatchIndex])}` +
        ` client_events=${clientEvents.length}` +
        ` server_events=${serverEvents.length}` + preparationSummary;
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
    const initialComparison = result.initial_world_comparison ?? null;
    const initialSummary = initialComparison
        ? ` initial_world_replaced=${result.initial_world_source === 'client'}` +
            ` initial_saved=${result.initial_world_source}` +
            ` initial_position_avg_px=${initialComparison.position_average_px}` +
            ` initial_position_max_px=${initialComparison.position_max_px}` +
            ` initial_position_max_body=${initialComparison.position_max_body ?? 'none'}` +
            ` initial_angle_max_rad=${initialComparison.angle_max_rad}` +
            ` initial_angle_max_body=${initialComparison.angle_max_body ?? 'none'}` +
            ` initial_structure_errors=${initialComparison.structure_errors.length}`
        : '';
    const appliedInitialComparison =
        result.initial_applied_comparison ?? null;
    const tickZeroSummary = appliedInitialComparison
        ? ` tick0_position_prev_max_px=${appliedInitialComparison.position_prev_max_px}` +
            ` tick0_position_prev_max_body=${appliedInitialComparison.position_prev_max_body ?? 'none'}` +
            ` tick0_angle_prev_max_rad=${appliedInitialComparison.angle_prev_max_rad}` +
            ` tick0_angle_prev_max_body=${appliedInitialComparison.angle_prev_max_body ?? 'none'}` +
            ` tick0_constraint_impulse_position_max=${appliedInitialComparison.constraint_impulse_position_max}` +
            ` tick0_constraint_impulse_position_max_body=${appliedInitialComparison.constraint_impulse_position_max_body ?? 'none'}` +
            ` tick0_constraint_impulse_angle_max=${appliedInitialComparison.constraint_impulse_angle_max}` +
            ` tick0_constraint_impulse_angle_max_body=${appliedInitialComparison.constraint_impulse_angle_max_body ?? 'none'}` +
            ` tick0_structure_errors=${appliedInitialComparison.structure_errors.length}`
        : '';
    const traceSummary = eventTraceSummary(payload, result);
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
        `saved=${result.world_source}` +
        initialSummary +
        tickZeroSummary +
        traceSummary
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

