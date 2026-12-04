# Angry Football Simulation

Headless HTTP service which builds the game world and simulates one shot with
Matter.js. It has no Phaser renderer, sprites, database access or
authentication. FastAPI only supplies an initial defense or the last compact
world snapshot and persists the returned snapshot while a match is active.

## Run

```bash
npm install
npm start
```

The service listens on `0.0.0.0:3000` by default. Override `HOST` or `PORT`
when necessary. It starts two simulation worker threads by default. Set
`SIMULATION_WORKERS=1` to reduce the pool; values above two are rejected.

Build the standalone container from the `Project` directory because the
image includes the shared game data files:

```bash
docker build -f simulation/Dockerfile -t angry-football-simulation .
```

## API

### `GET /health`

Returns service and physics-engine versions.

### `POST /simulate/shot`

For the first shot, accepts the immutable defense selected by FastAPI. The
simulation service resolves the bus, seats, physical objects, player ragdolls,
goalkeeper, goal and ball itself:

```json
{
  "sequence": 1,
  "source": {
    "type": "defense",
    "defense": {
      "bus_id": 1,
      "players": [
        { "footballer_id": 1, "character_type_id": 1, "slot_id": 1 },
        { "footballer_id": 2, "character_type_id": 2, "slot_id": 2 },
        { "footballer_id": 3, "character_type_id": 3, "slot_id": 3 },
        { "footballer_id": 4, "character_type_id": 4, "slot_id": 4 },
        { "footballer_id": 5, "character_type_id": 5, "slot_id": 5 },
        { "footballer_id": 6, "character_type_id": 6, "slot_id": 6 },
        { "footballer_id": 7, "character_type_id": 7, "slot_id": 7 },
        { "footballer_id": 8, "character_type_id": 1, "slot_id": 8 },
        { "footballer_id": 9, "character_type_id": 2, "slot_id": 9 },
        { "footballer_id": 10, "character_type_id": 3, "slot_id": 10 }
      ]
    }
  },
  "shot": { "angle": -0.74, "power": 0.86 }
}
```

The actual request must contain exactly ten unique footballers in ten unique
bus slots. Angles are expressed in radians.

For every later shot, FastAPI passes the previous `world_snapshot` unchanged:

```json
{
  "sequence": 2,
  "source": {
    "type": "world_snapshot",
    "world_snapshot": {}
  },
  "shot": { "angle": -0.5, "power": 1 }
}
```

The response contains the authoritative result, domain events and the final
state of every entity. `world_snapshot` is the compact persistent state and
can be saved as PostgreSQL `JSONB` without FastAPI inspecting or transforming
it. It contains the defense reference and only mutable physics data. Shapes,
vertices, physics definitions, constraints, goal, bounds and ball are rebuilt
by this service from the versioned shared game configuration.

```json
{
  "sequence": 1,
  "status": "settled",
  "ticks": 241,
  "simulated_ms": 4016.667,
  "initial_result": {
    "goal_scored": false,
    "objects_remaining": 15,
    "footballers_remaining": 10
  },
  "result": {
    "goal_scored": false,
    "objects_remaining": 1,
    "footballers_remaining": 0
  },
  "events": [],
  "state": {
    "entities": {},
    "bodies": {}
  },
  "world_snapshot": {
    "schema_version": 2,
    "rules_version": 1,
    "sequence": 1,
    "defense": {
      "bus_id": 1,
      "players": []
    },
    "state": {
      "entities": {
        "bus:Bus_constructor_1:Obstacle_1": { "hp": 2.1 },
        "footballer:4": { "destroyed": true }
      },
      "bodies": {
        "bus:Bus_constructor_1:Obstacle_1": {
          "x": 1024.5,
          "y": 840.2,
          "angle": 0.1,
          "velocity": { "x": 0, "y": 0 },
          "angular_velocity": 0,
          "is_sleeping": true
        }
      }
    }
  }
}
```

`initial_result` is returned for the first shot only. FastAPI uses it to
create the server-owned `sequence = 0` statistics row; later responses contain
`null` in this field.

Unchanged entity health is omitted. Destroyed entities are stored only as
`{ "destroyed": true }`. Static bodies and the ball are never stored. A
snapshot is accepted only for the immediately following shot and only when
its `rules_version` matches the currently loaded game data.

`status` is `settled` when all relevant dynamic bodies remain below the
movement thresholds for 500 ms. It is `max_ticks` when the safety limit is
reached first. Characters are included in the snapshot and result counters,
but by default do not delay the end of a shot, matching the current frontend.

Run the example after starting the service:

```bash
curl -sS \
  -H 'content-type: application/json' \
  --data @examples/shot-request.json \
  http://127.0.0.1:3000/simulate/shot
```

## Structure

- `game/DefenseWorldBuilder.js` turns a defense snapshot into the complete
  first physical world using the shared bus and ragdoll data files.
- `validation/` validates the external contract and restores later worlds
  from compact versioned snapshots.
- `simulation/WorldFactory.js` builds a Matter.js world without Phaser.
- `simulation/Ball.js`, `HealthSystem.js` and `GoalSystem.js` mirror the
  corresponding frontend responsibilities.
- `simulation/ShotSimulator.js` advances a fixed-timestep simulation until
  the world settles and returns one compact mutable-state snapshot.
- `workers/SimulationWorkerPool.js` keeps at most two simulations running in
  parallel and places additional requests in a FIFO queue.
- `http/` is only a thin transport layer; it contains no game rules.

This version intentionally has no database, JWT, match lifecycle, sprites,
boosts or bombs. It computes results and events but never persists them.

See [`examples/shot-request.json`](./examples/shot-request.json) for a small
runnable world.
