import random
import unittest

from firework_engine import (
    CirclePattern,
    ChrysanthemumPattern,
    FireworkEngine,
    Particle,
    RandomBurstPattern,
    Rocket,
    SpiralPattern,
    WillowPattern,
)


class ParticleTests(unittest.TestCase):
    def test_update_applies_velocity_gravity_and_age(self):
        particle = Particle(1, 2, 3, -4, "91", gravity=2)
        particle.update(0.5)
        self.assertAlmostEqual(particle.x, 2.5)
        self.assertAlmostEqual(particle.velocity_y, -3)
        self.assertAlmostEqual(particle.y, 0.5)
        self.assertAlmostEqual(particle.age, 0.5)

    def test_fades_and_expires(self):
        particle = Particle(0, 0, 0, 0, "91", lifetime=1)
        self.assertEqual(particle.glyph, "*")
        particle.update(0.5)
        self.assertEqual(particle.glyph, "+")
        particle.update(0.25)
        self.assertEqual(particle.glyph, ".")
        particle.update(0.25)
        self.assertTrue(particle.expired)

    def test_negative_elapsed_time_is_rejected(self):
        with self.assertRaises(ValueError):
            Particle(0, 0, 0, 0, "91").update(-0.1)


class FireworkTests(unittest.TestCase):
    def test_rocket_reaches_target_and_signals_explosion(self):
        rocket = Rocket(5, 10, 4, -3, "91")
        self.assertFalse(rocket.update(1))
        self.assertTrue(rocket.update(2))
        self.assertEqual(rocket.y, 4)

    def test_all_patterns_generate_nonempty_particle_sets(self):
        patterns = (
            CirclePattern(),
            ChrysanthemumPattern(),
            SpiralPattern(),
            WillowPattern(),
            RandomBurstPattern(),
        )
        for pattern in patterns:
            with self.subTest(pattern=type(pattern).__name__):
                particles = pattern.generate_particles(
                    10, 5, "92", random.Random(3)
                )
                self.assertTrue(particles)
                self.assertTrue(all(particle.color == "92" for particle in particles))

    def test_engine_removes_expired_particles_and_limits_count(self):
        engine = FireworkEngine(max_particles=2, rng=random.Random(4))
        engine.particles = [
            Particle(0, 0, 0, 0, "91", lifetime=0.1)
            for _ in range(3)
        ]
        engine.update(0.2, 80, 24)
        self.assertLessEqual(len(engine.particles), 2)
        self.assertFalse(any(particle.expired for particle in engine.particles))


if __name__ == "__main__":
    unittest.main()
