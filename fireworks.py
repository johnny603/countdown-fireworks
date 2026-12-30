
import os
import random
import shutil
import sys
import time
import math

COLORS = [
    "\033[91m",  # Red
    "\033[93m",  # Yellow
    "\033[92m",  # Green
    "\033[94m",  # Blue
    "\033[95m",  # Magenta
    "\033[96m",  # Cyan
]

RESET = "\033[0m"
PARTICLES = ["*", "+", ".", "o", "x", "✦"]


def clear_screen():
    print("\033[2J\033[H", end="")


def fireworks():
    width, height = shutil.get_terminal_size()
    width = max(40, width)
    height = max(15, height)

    bursts = []

    try:
        while True:
            clear_screen()

            if random.random() < 0.20:
                bursts.append({
                    "x": random.randint(8, width - 8),
                    "y": random.randint(3, height - 5),
                    "color": random.choice(COLORS),
                    "age": 0,
                    "particles": [
                        (
                            math.cos(a) * random.uniform(1, 3),
                            math.sin(a) * random.uniform(0.5, 1.5)
                        )
                        for a in [
                            i * math.pi / 12
                            for i in range(24)
                        ]
                    ]
                })

            screen = [[" " for _ in range(width)]
                      for _ in range(height)]

            for burst in bursts:
                burst["age"] += 1

                for dx, dy in burst["particles"]:
                    x = int(burst["x"] + dx * burst["age"])
                    y = int(burst["y"] + dy * burst["age"])

                    if 0 <= x < width and 0 <= y < height:
                        screen[y][x] = (
                            burst["color"]
                            + random.choice(PARTICLES)
                            + RESET
                        )

            for row in screen:
                print("".join(row))

            bursts = [b for b in bursts if b["age"] < 10]

            time.sleep(0.08)

    except KeyboardInterrupt:
        clear_screen()
        print("Thanks for celebrating!")
        sys.exit(0)


if __name__ == "__main__":
    fireworks()
