
import subprocess
import sys
from fireworks import fireworks


def main():
    duration = sys.argv[1] if len(sys.argv) > 1 else "5m"

    print("Waiting for the countdown to finish...")

    subprocess.run(
        ["termdown", duration],
        check=False
    )

    print("\nThe countdown has finished!")
    time_to_celebrate = True

    if time_to_celebrate:
        fireworks()


if __name__ == "__main__":
    import time
    main()
