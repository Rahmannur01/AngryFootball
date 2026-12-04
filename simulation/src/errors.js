export class SimulationError extends Error {
    constructor(message, { code = 'simulation_error', status = 500 } = {}) {
        super(message);
        this.name = 'SimulationError';
        this.code = code;
        this.status = status;
    }
}

export class ValidationError extends SimulationError {
    constructor(message) {
        super(message, { code: 'invalid_simulation_request', status: 422 });
        this.name = 'ValidationError';
    }
}
