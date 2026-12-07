# AGENTS.md

These instructions apply to the entire repository.

## Working rules

- Inspect `git status --short` before editing. Preserve user changes and do
  not rewrite unrelated files.
- Do not commit, amend, reset, discard changes, or create migrations unless
  the user explicitly requests it.
- Never expose or overwrite `.env`, database files, or secrets.
- Prefer focused changes. Diagnose the cause before making a broad rewrite.
- At handoff, state what changed, which checks ran, and any remaining manual
  verification. Do not claim tests passed unless they were run.

## Project map

- `public/game/bus_constructor/`: Phaser/Matter.js browser game.
- `simulation/src/`: headless Node.js Matter.js simulation service.
- `backend/modules/matches/`: FastAPI match lifecycle, validation,
  persistence, simulator bridge, and authoritative response.
- `public/game/bus_constructor/scenes_data.json`: shared bus geometry.
- `public/game/bus_constructor/Player_ragdoll.json`: shared player and
  goalkeeper ragdoll configuration.

For simulator architecture and its API, read `simulation/README.md` only when
working on match physics, snapshots, synchronization, or the simulation
service. Verify its statements against current code because documentation may
lag behind implementation.

## Physics and synchronization

The browser and headless service independently simulate the same shot. Any
change to physics must be checked on both sides.

Paired responsibilities:

| Concern | Browser | Simulator |
| --- | --- | --- |
| Shot/ball | `Ball.js`, `BusTestController.js` | `simulation/Ball.js`, `ShotSimulator.js` |
| Damage/HP | `HealthSystem.js` | `simulation/HealthSystem.js` |
| Goal | `FootballGoal.js`, `BusTestController.js` | `simulation/GoalSystem.js` |
| Abilities | `BusTestController.js` | `simulation/ShotAbilitySystem.js` |
| World/ragdolls | `Player.js`, `Goalkeeper.js`, `BusManager.js` | `DefenseWorldBuilder.js`, `WorldFactory.js` |
| State contract | `BusTestController.js`, `GameApi.js` | resolver, hydrator, serializer, comparator, and backend match schemas/service |

Preserve these invariants:

- Treat `client_world` as untrusted. Validate structure, IDs, finite values,
  bounds, and comparison tolerances before it can become the next snapshot.
- Never let client data directly choose goals, rewards, currency, inventory,
  or match completion. Goal detection remains server-computed.
- Do not weaken `CLIENT_WORLD_COMPARISON_RULES` merely to pass a test;
  tolerance changes affect economic integrity and require focused tests.
- Shot sequences are 1 through 10 in order. Persisted object and field-player
  counts must never increase. Destroyed entities remain destroyed.
- A defense has ten field footballers. The goalkeeper is a character but is
  excluded from `footballers_remaining`.
- Keep snapshots compact. Rebuild immutable geometry, vertices, constraints,
  and physics definitions from the shared JSON configuration.
- After authoritative browser transforms, clear stale Matter solver impulses,
  forces, torque, and contact pairs before sleeping bodies; otherwise ragdoll
  limbs may jerk.

Compare body scale, density, friction, restitution, collision filters,
constraints, gravity, timestep, engine iterations, settling thresholds, and
ability timing whenever matching browser Phaser physics to raw Matter.js.

## Local development

Use the existing `.env`; do not replace it with the Docker-oriented example.
The user normally runs locally without Docker.

Backend, from repository root:

```bash
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Simulator, in another terminal:

```bash
cd simulation
npm start
```

The default local simulator URL is `http://127.0.0.1:3000`. Node.js 20 or
newer is required.

## Verification

Run relevant focused checks first, then the affected full suite:

```bash
pytest -q tests/test_matches_flow.py tests/test_simulation_client.py
pytest -q
cd simulation && npm test
```

For synchronization changes, automated tests are not enough. Request or run a
manual ten-shot session with normal and special shots. Confirm ordered
sequences, non-increasing counts, `counts_match: true`, correct goal/rewards,
no restored destroyed entities, and no jumps or arm twitch after reconciliation.

Log prefixes are `[simulation:browser]`, `[simulation:server]`, and
`[simulation] shot=...`. The user may combine them in
`logs/simulator_log.txt`; treat it as diagnostic input and do not commit it.
