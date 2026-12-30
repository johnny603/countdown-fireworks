"""Terminal-independent firework state, physics, and explosion patterns."""

import math
import random
from dataclasses import dataclass
from typing import Protocol

COLORS = ("91", "93", "92", "94", "95", "96")


@dataclass
class Particle:
    """A particle moving under simple gravity."""

    x: float
    y: float
    velocity_x: float
    velocity_y: float
    color: str
    lifetime: float = 1.8
    gravity: float = 4.0
    age: float = 0.0

    def __post_init__(self) -> None:
        if self.lifetime <= 0:
            raise ValueError("Particle lifetime must be positive.")
        if self.age < 0:
            raise ValueError("Particle age must not be negative.")

    @property
    def expired(self) -> bool:
        return self.age >= self.lifetime

    @property
    def glyph(self) -> str:
        progress = self.age / self.lifetime
        return "*" if progress < 0.35 else "+" if progress < 0.7 else "."

    def update(self, elapsed: float) -> None:
        if elapsed < 0:
            raise ValueError("Elapsed time must not be negative.")
        self.velocity_y += self.gravity * elapsed
        self.x += self.velocity_x * elapsed
        self.y += self.velocity_y * elapsed
        self.age += elapsed


@dataclass
class Rocket:
    """A rocket traveling from the terminal bottom to its burst altitude."""

    x: float
    y: float
    target_y: float
    velocity_y: float
    color: str

    def update(self, elapsed: float) -> bool:
        if elapsed < 0:
            raise ValueError("Elapsed time must not be negative.")
        self.y += self.velocity_y * elapsed
        if self.y <= self.target_y:
            self.y = self.target_y
            return True
        return False


class ExplosionPattern(Protocol):
    """Contract implemented by interchangeable explosion patterns."""

    def generate_particles(
        self, x: float, y: float, color: str, rng: random.Random
    ) -> list[Particle]:
        """Create particles at an explosion origin."""


@dataclass(frozen=True)
class CirclePattern:
    count: int = 36

    def generate_particles(
        self, x: float, y: float, color: str, rng: random.Random
    ) -> list[Particle]:
        particles = []
        for index in range(self.count):
            angle = 2 * math.pi * index / self.count
            speed = rng.uniform(8.0, 13.0)
            particles.append(
                Particle(
                    x, y, math.cos(angle) * speed,
                    math.sin(angle) * speed, color,
                )
            )
        return particles


@dataclass(frozen=True)
class ChrysanthemumPattern:
    count: int = 52

    def generate_particles(
        self, x: float, y: float, color: str, rng: random.Random
    ) -> list[Particle]:
        particles = []
        for index in range(self.count):
            angle = 2 * math.pi * index / self.count
            speed = rng.uniform(8.0, 15.0)
            particles.append(
                Particle(
                    x, y, math.cos(angle) * speed,
                    math.sin(angle) * speed, color,
                    lifetime=rng.uniform(1.5, 2.3),
                    gravity=3.0,
                )
            )
        return particles


@dataclass(frozen=True)
class SpiralPattern:
    count: int = 40

    def generate_particles(
        self, x: float, y: float, color: str, rng: random.Random
    ) -> list[Particle]:
        particles = []
        for index in range(self.count):
            angle = index * 0.42
            speed = 5.0 + index * 0.18
            particles.append(
                Particle(
                    x, y, math.cos(angle) * speed,
                    math.sin(angle) * speed, color,
                )
            )
        return particles


@dataclass(frozen=True)
class WillowPattern:
    count: int = 44

    def generate_particles(
        self, x: float, y: float, color: str, rng: random.Random
    ) -> list[Particle]:
        particles = []
        for index in range(self.count):
            angle = 2 * math.pi * index / self.count
            speed = rng.uniform(6.0, 11.0)
            particles.append(
                Particle(
                    x, y, math.cos(angle) * speed,
                    math.sin(angle) * speed, color,
                    lifetime=rng.uniform(2.0, 3.2),
                    gravity=6.0,
                )
            )
        return particles


@dataclass(frozen=True)
class RandomBurstPattern:
    count: int = 48

    def generate_particles(
        self, x: float, y: float, color: str, rng: random.Random
    ) -> list[Particle]:
        particles = []
        for _ in range(self.count):
            angle = rng.uniform(0, 2 * math.pi)
            speed = rng.uniform(5.0, 15.0)
            particles.append(
                Particle(
                    x, y, math.cos(angle) * speed,
                    math.sin(angle) * speed, color,
                )
            )
        return particles


class FireworkEngine:
    """Advance rockets and particles without terminal dependencies."""

    def __init__(
        self,
        patterns: tuple[ExplosionPattern, ...] | None = None,
        max_particles: int = 500,
        rng: random.Random | None = None,
    ) -> None:
        if max_particles < 1:
            raise ValueError("max_particles must be positive.")
        if patterns is not None and not patterns:
            raise ValueError("At least one explosion pattern is required.")
        self.patterns = patterns or (
            CirclePattern(),
            ChrysanthemumPattern(),
            SpiralPattern(),
            WillowPattern(),
            RandomBurstPattern(),
        )
        self.max_particles = max_particles
        self.rng = rng or random.Random()
        self.rockets: list[Rocket] = []
        self.particles: list[Particle] = []

    def update(self, elapsed: float, width: int, height: int) -> None:
        """Advance animation state using actual elapsed seconds."""
        if elapsed < 0:
            raise ValueError("Elapsed time must not be negative.")
        if self.rng.random() < min(1.0, elapsed * 0.8):
            x = self.rng.uniform(width * 0.15, width * 0.85)
            target_y = self.rng.uniform(height * 0.15, height * 0.5)
            start_y = height - 2
            self.rockets.append(
                Rocket(
                    x=x,
                    y=start_y,
                    target_y=target_y,
                    velocity_y=-self.rng.uniform(23.0, 30.0),
                    color=self.rng.choice(COLORS),
                )
            )

        remaining_rockets = []
        for rocket in self.rockets:
            if rocket.update(elapsed):
                pattern = self.rng.choice(self.patterns)
                self.particles.extend(
                    pattern.generate_particles(
                        rocket.x, rocket.y, rocket.color, self.rng
                    )
                )
            else:
                remaining_rockets.append(rocket)
        self.rockets = remaining_rockets

        for particle in self.particles:
            particle.update(elapsed)
        self.particles = [
            particle for particle in self.particles
            if not particle.expired
        ][-self.max_particles:]
