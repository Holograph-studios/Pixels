"""Standalone script to regenerate all Pixels starter sprite sheets and app icons."""

from pixels.graphics.pixel_art_gen import generate_all_assets


if __name__ == "__main__":
    paths = generate_all_assets()
    print(f"Generated {len(paths)} asset files:")
    for p in paths:
        print(f"  - {p}")
