# Countdown Fireworks — Agent Engineering Guidelines

## 1. Project Mission

Build Midnight Fireworks into a reusable, lightweight, terminal-native event countdown and ASCII fireworks application.

The application must allow users to:

1. Define any upcoming event.
2. Specify its name, date, time, and timezone.
3. View a countdown in the terminal.
4. Automatically trigger an animated ASCII fireworks celebration when the countdown expires.
5. Exit safely without leaving the terminal in an altered state.

The project must retain its original design philosophy:

- Terminal-first experience.
- Lightweight resource consumption.
- Python-based implementation.
- `termdown` as the countdown engine.
- Character-based fireworks rendered directly in the terminal.
- No browser, graphical interface, or unnecessary runtime dependencies.

Do not replace the terminal-based experience with a web application.

---

## 2. Primary Engineering Objectives

Complete every item in the README Future Improvements checklist.

### Required functionality

- [ ] Support arbitrary event dates and times.
- [ ] Add event names to the countdown display.
- [ ] Add rocket launch animations.
- [ ] Implement gravity, velocity, and particle fading.
- [ ] Add multiple firework explosion patterns.
- [ ] Add a final ASCII celebration banner.
- [ ] Support configurable sound effects.
- [ ] Add timezone configuration.
- [ ] Add unit tests for countdown calculations.
- [ ] Optimize terminal rendering.

All features must be implemented, tested, and documented.

Do not mark a TODO complete merely because a placeholder, interface, or unfinished implementation exists.

---

## 3. Architecture: MVC

Use Model-View-Controller architecture to separate application responsibilities.

### Model

The Model manages application data and business logic.

Responsibilities:

- Event information.
- Event date and time.
- Timezone configuration.
- Countdown calculations.
- Remaining time.
- Firework particle state.
- Rocket state.
- Explosion patterns.
- Animation state.

Suggested classes:

```text
Event
Countdown
Particle
Rocket
Explosion
Firework
```

Requirements:

- Models must not depend on terminal rendering.
- Models must not directly print output.
- Business logic must be independently testable.
- Use Python dataclasses where appropriate.
- Validate event data and invalid configurations.

### View

The View handles terminal presentation.

Responsibilities:

- Countdown display.
- Event title.
- Rocket rendering.
- Fireworks rendering.
- ANSI color formatting.
- Celebration banner.
- User-facing error messages.

Suggested classes:

```text
TerminalView
CountdownView
FireworksView
BannerView
```

Requirements:

- Views must not calculate countdown durations.
- Views must not own application business logic.
- Rendering must support ANSI-compatible terminals.
- Provide graceful behavior when color support is unavailable.
- Avoid unnecessary terminal redraws.

### Controller

The Controller coordinates Models and Views.

Responsibilities:

- Read application configuration.
- Initialize the event.
- Start the countdown.
- Coordinate `termdown`.
- Detect countdown completion.
- Start the fireworks animation.
- Handle user interruption.
- Coordinate application shutdown.

Suggested classes:

```text
ApplicationController
CountdownController
FireworksController
```

Requirements:

- Controllers coordinate operations rather than implement rendering.
- Controllers should not contain particle physics calculations.
- Keep orchestration separate from business rules.

---

## 4. SOLID Principles

Apply all five SOLID principles.

### S — Single Responsibility Principle

Every class must have one clear responsibility.

Examples:

- `Event`: stores event information.
- `Countdown`: calculates remaining time.
- `Particle`: manages particle physics.
- `Firework`: manages an explosion.
- `TerminalView`: renders terminal output.
- `ApplicationController`: coordinates application execution.

Avoid large classes that handle configuration, rendering, physics, and countdown logic simultaneously.

### O — Open/Closed Principle

Design the fireworks system to support new explosion patterns without modifying existing pattern implementations.

Use a common interface:

```python
from abc import ABC, abstractmethod

class ExplosionPattern(ABC):

    @abstractmethod
    def generate_particles(self, x, y):
        pass
```

Implement separate patterns:

```text
CirclePattern
ChrysanthemumPattern
SpiralPattern
WillowPattern
RandomBurstPattern
```

New patterns should be extendable without rewriting the animation engine.

### L — Liskov Substitution Principle

Implementations of shared interfaces must remain interchangeable.

For example, every `ExplosionPattern` implementation must be usable by the fireworks engine without requiring pattern-specific conditional logic.

### I — Interface Segregation Principle

Avoid oversized interfaces.

Separate responsibilities where necessary:

```text
ExplosionPattern
Renderer
Clock
SoundPlayer
CountdownRunner
```

Components should depend only on the functionality they require.

### D — Dependency Inversion Principle

High-level application logic must depend on abstractions rather than concrete implementation details.

For example:

- Countdown orchestration should depend on a countdown runner interface.
- Fireworks orchestration should depend on a rendering abstraction.
- Sound functionality should be optional and injected.
- Time calculations should support an injectable clock for testing.

Avoid hardcoding dependencies throughout controllers.

---

## 5. Recommended Project Structure

Organize the project into clear modules.

```text
midnight-fireworks/
│
├── README.md
├── AGENTS.md
├── LICENSE
├── .gitignore
├── pyproject.toml
│
├── src/
│   └── midnight_fireworks/
│       │
│       ├── __init__.py
│       ├── main.py
│       ├── config.py
│       │
│       ├── models/
│       │   ├── __init__.py
│       │   ├── event.py
│       │   ├── countdown.py
│       │   ├── particle.py
│       │   ├── rocket.py
│       │   └── firework.py
│       │
│       ├── views/
│       │   ├── __init__.py
│       │   ├── terminal_view.py
│       │   ├── countdown_view.py
│       │   ├── fireworks_view.py
│       │   └── banner_view.py
│       │
│       ├── controllers/
│       │   ├── __init__.py
│       │   ├── application_controller.py
│       │   ├── countdown_controller.py
│       │   └── fireworks_controller.py
│       │
│       ├── patterns/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── circle.py
│       │   ├── chrysanthemum.py
│       │   ├── spiral.py
│       │   ├── willow.py
│       │   └── random_burst.py
│       │
│       ├── services/
│       │   ├── __init__.py
│       │   ├── countdown_service.py
│       │   ├── terminal_renderer.py
│       │   ├── sound_service.py
│       │   └── clock.py
│       │
│       └── utils/
│           ├── __init__.py
│           ├── datetime_utils.py
│           └── terminal_utils.py
│
├── tests/
│   ├── unit/
│   │   ├── test_event.py
│   │   ├── test_countdown.py
│   │   ├── test_particle.py
│   │   ├── test_rocket.py
│   │   ├── test_patterns.py
│   │   └── test_datetime_utils.py
│   │
│   ├── integration/
│   │   ├── test_countdown_flow.py
│   │   └── test_fireworks_flow.py
│   │
│   └── test_application.py
│
└── examples/
    └── example_events.md
```

The structure is a recommended architecture, not a requirement to create empty files. Only introduce modules when they have meaningful functionality.

---

## 6. Event and Countdown Requirements

### Event configuration

Support a configurable event name and target date.

Example:

```bash
python -m midnight_fireworks \
  --event "Graduation Day" \
  --at "2027-05-21 10:00:00" \
  --timezone "America/Los_Angeles"
```

Support a duration-based countdown as well:

```bash
python -m midnight_fireworks --duration 10m
```

### Date and time handling

Requirements:

- Use timezone-aware datetimes.
- Support IANA timezone identifiers.
- Use Python's standard `zoneinfo` module.
- Validate malformed dates and unknown timezones.
- Handle daylight saving time correctly.
- Reject events in the past unless explicitly supported.
- Calculate remaining time accurately.
- Avoid relying on repeated fixed-duration sleeps for time accuracy.

### Countdown engine

Use `termdown` as the primary countdown engine.

Requirements:

- Do not unnecessarily reimplement its countdown functionality.
- Investigate its actual command-line behavior and process exit status.
- Use `subprocess` safely.
- Do not assume a zero exit code means the timer expired without verifying the installed version's behavior.
- Handle missing executables and process interruptions.
- Convert event dates into remaining durations before launching the countdown.

Keep countdown calculations independently testable without requiring a real-time wait.

If `termdown` cannot support a required presentation feature, implement only the necessary integration layer rather than replacing the countdown engine.

---

## 7. Fireworks Animation Requirements

### Rocket launches

Implement rockets that:

- Begin near the bottom of the terminal.
- Travel upward.
- Have a visible launch trail.
- Explode at a configurable altitude.
- Generate particles with randomized trajectories.

### Particle physics

Each particle should support:

- Position.
- Horizontal velocity.
- Vertical velocity.
- Gravity.
- Lifetime.
- Age.
- Color.
- Display character.

Use a simple physics update:

```text
velocity_y += gravity
position_x += velocity_x
position_y += velocity_y
age += delta_time
```

Use elapsed time rather than assuming every animation frame takes exactly the same amount of time.

### Explosion patterns

Implement at least five patterns:

1. Circle.
2. Chrysanthemum.
3. Spiral.
4. Willow.
5. Random burst.

Each pattern must implement the shared `ExplosionPattern` abstraction.

### Particle fading

Particles should gradually change their appearance as they age.

Use terminal-supported colors and character substitutions to simulate fading.

Example:

```text
*
+
.
```

### Celebration banner

When the fireworks sequence starts, display a prominent event-specific message.

Example:

```text
====================================

          GRADUATION DAY!

       YOUR NEXT CHAPTER BEGINS

====================================
```

The banner must support arbitrary event names.

---

## 8. Performance and Resource Management

Keep the application lightweight.

Requirements:

- Use Python standard-library functionality whenever possible.
- Keep `termdown` responsible for countdown timing.
- Avoid unnecessary background processes.
- Avoid busy-waiting.
- Use configurable frame rates.
- Limit active particles.
- Remove expired particles.
- Respect terminal dimensions.
- Avoid repeatedly allocating unnecessarily large screen buffers.
- Restore terminal state after normal termination or interruption.
- Avoid clearing and redrawing the terminal more often than necessary.

Target a configurable animation frame rate around 20–30 FPS.

Do not sacrifice animation stability for unnecessary optimization.

---

## 9. Sound Support

Sound must be optional.

Requirements:

- Default sound setting should be configurable.
- The application must function without sound.
- Do not make an external audio library mandatory.
- Use terminal bell support as a lightweight fallback where appropriate.
- Handle unsupported sound environments gracefully.

Example:

```bash
python -m midnight_fireworks \
  --event "New Year's Day" \
  --at "2027-01-01 00:00:00" \
  --sound
```

---

## 10. Testing Requirements

Use Python's `unittest` or `pytest`.

Prioritize unit testing before integration testing.

### Unit tests

Test:

- Event initialization.
- Event validation.
- Past-event handling.
- Timezone conversion.
- Daylight saving transitions.
- Remaining-time calculations.
- Duration formatting.
- Particle movement.
- Gravity.
- Particle expiration.
- Rocket trajectories.
- Explosion pattern generation.
- Terminal dimension handling.

### Integration tests

Test:

- Starting an event countdown.
- Handling countdown completion.
- Launching the fireworks engine.
- Handling unavailable `termdown`.
- Handling user interruption.
- Running without sound.
- Running without ANSI color support.

### Testing standards

- Do not require an actual countdown wait in unit tests.
- Mock external subprocess calls.
- Use an injectable clock.
- Make animation timing deterministic in tests.
- Test boundary conditions.
- Ensure tests can run in CI without interactive terminal access.

All tests must pass before a feature is considered complete.

---

## 11. Code Quality Standards

- Follow PEP 8.
- Add type hints to public methods and functions.
- Use descriptive names.
- Keep functions focused.
- Avoid duplicated business logic.
- Avoid unnecessary global mutable state.
- Use dependency injection where appropriate.
- Document public classes and methods.
- Prefer composition over unnecessary inheritance.
- Handle exceptions explicitly.
- Do not silently suppress errors.
- Avoid adding dependencies without a clear justification.

Do not overengineer the project. Apply MVC and SOLID proportionately to its actual complexity.

---

## 12. Documentation Requirements

Update `README.md` as functionality is implemented.

Document:

- Project overview.
- Features.
- Requirements.
- Installation.
- Virtual environment setup.
- Duration-based usage.
- Date-based usage.
- Timezone configuration.
- Sound configuration.
- Project architecture.
- Testing.
- Troubleshooting.
- Contribution guidelines.
- License.

All documented commands must work against the actual implementation.

Do not document planned functionality as completed functionality.

---

## 13. Git and Development Workflow

Use incremental, understandable commits.

Suggested commit sequence:

```text
chore: establish MVC project structure
feat: add event and timezone models
feat: implement event countdown calculations
feat: integrate termdown countdown runner
feat: implement rocket launch animations
feat: add particle physics and fading
feat: add modular explosion patterns
feat: add terminal celebration banner
feat: add optional sound support
perf: optimize terminal rendering
test: add unit and integration coverage
docs: complete project documentation
```

Before committing:

1. Run tests.
2. Check formatting and imports.
3. Verify documented commands.
4. Inspect the diff.
5. Confirm no generated files or environment secrets are included.

Never overwrite unrelated user changes.

---

## 14. Implementation Order

Complete the project in the following order:

### Phase 1 — Foundation

- Establish the package structure.
- Implement event models.
- Implement timezone-aware countdown calculations.
- Add configuration and CLI argument parsing.
- Add unit tests.

### Phase 2 — Countdown Integration

- Integrate `termdown`.
- Implement date-to-duration conversion.
- Handle process completion.
- Handle errors and interruptions.
- Test the countdown lifecycle.

### Phase 3 — Fireworks Engine

- Implement particle physics.
- Implement rocket launches.
- Implement explosion pattern abstractions.
- Implement five explosion patterns.
- Implement particle fading.

### Phase 4 — Terminal Experience

- Implement terminal rendering.
- Add event-specific banners.
- Add ANSI colors and graceful color fallback.
- Add optional sound.
- Optimize rendering and terminal cleanup.

### Phase 5 — Validation and Documentation

- Complete all unit tests.
- Complete integration tests.
- Verify macOS compatibility.
- Verify Linux compatibility where possible.
- Update README.
- Complete the TODO checklist.
- Validate installation and usage instructions.

---

## 15. Definition of Done

The project is complete only when:

- [ ] All README TODOs are implemented.
- [ ] Date-based countdowns work for arbitrary events.
- [ ] Duration-based countdowns remain functional.
- [ ] Timezone-aware scheduling works.
- [ ] `termdown` is integrated correctly.
- [ ] Fireworks launch automatically at countdown completion.
- [ ] All five explosion patterns work.
- [ ] Particle physics and fading work.
- [ ] Event-specific celebration messages work.
- [ ] Optional sound works or gracefully falls back.
- [ ] Terminal state is restored after interruption.
- [ ] MVC boundaries are respected.
- [ ] SOLID principles are applied appropriately.
- [ ] Unit and integration tests pass.
- [ ] README instructions match the implementation.
- [ ] No unnecessary dependencies have been introduced.

## 16. Final Agent Instructions

Before changing code:

1. Inspect the existing repository.
2. Read `README.md` and all existing source files.
3. Identify existing functionality and technical debt.
4. Preserve working behavior.
5. Establish an implementation plan based on the actual repository.
6. Avoid duplicating existing classes or functionality.

During implementation:

- Work incrementally.
- Follow MVC and SOLID.
- Write tests alongside functionality.
- Preserve the terminal-native design.
- Keep `termdown` as the countdown engine.
- Do not introduce a browser-based interface.
- Do not add unnecessary frameworks.

After implementation:

1. Run the complete test suite.
2. Fix regressions.
3. Verify actual terminal behavior.
4. Update the README.
5. Report completed TODOs.
6. Report remaining limitations honestly.
7. Summarize the architecture and important engineering decisions.

**Primary objective:** Deliver a polished, reusable, maintainable terminal countdown and fireworks application—not merely a collection of scripts that happen to work together.
