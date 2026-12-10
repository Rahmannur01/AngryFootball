export class GoalSystem {
    constructor(context, config, events) {
        this.context = context;
        this.config = config;
        this.events = events;
        this.scored = false;
        this.sensor = context.goalSensor ?? null;
        this.previousBallState = this.captureBallState();
    }

    captureBallState() {
        const ball = this.context.ball?.body;
        if (!ball) return null;

        return {
            left: ball.bounds.min.x,
            right: ball.bounds.max.x,
            top: ball.bounds.min.y,
            centerY: ball.position.y
        };
    }

    update(tick) {
        const current = this.captureBallState();
        const previous = this.previousBallState;
        this.previousBallState = current;

        if (
            this.scored ||
            !this.config ||
            !this.sensor ||
            !previous ||
            !current
        ) {
            return;
        }

        const edgeName = this.config.direction === 'right'
            ? 'left'
            : 'right';
        const previousEdge = previous[edgeName];
        const currentEdge = current[edgeName];
        const crossedLine = this.config.direction === 'right'
            ? previousEdge < this.config.lineX &&
                currentEdge >= this.config.lineX
            : previousEdge > this.config.lineX &&
                currentEdge <= this.config.lineX;

        if (!crossedLine) return;

        const progress = (this.config.lineX - previousEdge) /
            (currentEdge - previousEdge);
        const topAtLine = previous.top +
            (current.top - previous.top) * progress;
        const centerYAtLine = previous.centerY +
            (current.centerY - previous.centerY) * progress;
        const inGoalMouth = topAtLine >= this.sensor.bounds.min.y &&
            centerYAtLine <= this.sensor.bounds.max.y;

        if (!inGoalMouth) return;

        this.scored = true;
        this.events.push({ tick, type: 'goal' });
    }

    dispose() {}
}

