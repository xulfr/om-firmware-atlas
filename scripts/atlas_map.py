"""Draw the home page's map: one island per TruePic generation, contoured around its cameras.

The generations come from docs/truepic-generations.md, so adding a camera page and linking it there
is enough to put the camera on the map; the map grows taller as islands grow.
The drawing is decorative: it says nothing about compatibility between cameras."""
import math
import random
import re

WIDTH = 1000
GRID = 8
# Islands sit in two columns. Inside one, cameras zigzag down either side of its middle, so that
# neighbouring labels never meet, even on a phone.
COLUMNS = (245, 755)
SPREAD = 116
STEP = 76
GAP = 205
MARGIN = 130
LEVELS = (("shoal", .12), ("shoal", .24), ("coast", .4), ("low", .56), ("mid", .72), ("high", .88), ("peak", 1.03))
GENERATION = re.compile(r"^## (TruePic \w+)$")
CAMERA_LINK = re.compile(r"\]\(\.\./views/cameras/([\w-]+)\.md\)")


def generations(text):
    """Map each linked camera page to the TruePic heading it is listed under."""
    found, current = {}, None
    for line in text.splitlines():
        if heading := GENERATION.match(line):
            current = heading.group(1)
        elif line.startswith("## "):
            current = None
        elif current:
            for camera in CAMERA_LINK.findall(line):
                found[camera] = current
    return found


def clashes(a, b):
    """Two pins closer than this would overlap on a phone, where the map is about 390 pixels wide."""
    return abs(a[0] - b[0]) < 215 and abs(a[1] - b[1]) < 125


def layout(cameras):
    """Return (camera positions, island name positions, map height). Newest generations come first."""
    islands = {}
    for camera, generation in cameras.items():
        islands.setdefault(generation, []).append(camera)
    places, names, bottoms = {}, {}, [MARGIN, MARGIN + 40]
    for number, (generation, members) in enumerate(islands.items()):
        column = bottoms.index(min(bottoms))
        side = -1 if (number + column) % 2 else 1
        top = bottoms[column]
        for i, camera in enumerate(members):
            across = 0 if len(members) == 1 else side * (SPREAD if i % 2 else -SPREAD)
            places[camera] = (COLUMNS[column] + across, top + i * STEP)
        names[generation] = (COLUMNS[column] + side * SPREAD, top - (75 if len(members) == 1 else 22))
        bottoms[column] = top + (len(members) - 1) * STEP + GAP
    return places, names, max(bottoms) - GAP + MARGIN


def terrain(points, map_height):
    rng = random.Random(4)
    waves = [(rng.uniform(.006, .03), rng.uniform(.006, .03), rng.uniform(0, 6.3), rng.choice([1, -1]))
             for _ in range(9)]

    def height(x, y):
        # Bend the coordinates a little so coastlines are not circles.
        bent_x = x + sum(math.sin(a * y + p) * 10 for a, _, p, _ in waves[:4])
        bent_y = y + sum(math.sin(b * x * s + p) * 9 for _, b, p, s in waves[4:8])
        land = sum(math.exp(-(((bent_x - px) / 98) ** 2 + ((bent_y - py) / 72) ** 2)) for px, py in points)
        rough = .05 / 2.2 * sum(math.sin(a * x * 2.2 + s * b * y * 2 + p) for a, b, p, s in waves)
        edge = .3 * max(0, 1 - min(x, y, WIDTH - x, map_height - y) / 70)
        return land + rough - edge

    columns, rows = WIDTH // GRID + 1, map_height // GRID + 1
    return [[-1 if i in (0, columns - 1) or j in (0, rows - 1) else height(i * GRID, j * GRID)
             for i in range(columns)] for j in range(rows)]


def contour(grid, level):
    """Marching squares: closed, smoothed SVG outlines of everything above the level."""
    neighbours = {}
    for j in range(len(grid) - 1):
        for i in range(len(grid[0]) - 1):
            corners = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            crossed = []
            for k in range(4):
                a, b = corners[k], corners[(k + 1) % 4]
                if (grid[a[1]][a[0]] > level) != (grid[b[1]][b[0]] > level):
                    crossed.append(tuple(sorted((a, b))))
            for k in range(0, len(crossed), 2):
                neighbours.setdefault(crossed[k], []).append(crossed[k + 1])
                neighbours.setdefault(crossed[k + 1], []).append(crossed[k])

    def point(edge):
        (i, j), (k, m) = edge
        a, b = grid[j][i], grid[m][k]
        t = (level - a) / (b - a)
        return (i + (k - i) * t) * GRID, (j + (m - j) * t) * GRID

    seen, outlines = set(), []
    for start in neighbours:
        if start in seen:
            continue
        path, current = [start], start
        seen.add(start)
        while following := next((e for e in neighbours[current] if e not in seen), None):
            seen.add(following)
            path.append(following)
            current = following
        if len(path) < 8:
            continue
        points = [point(edge) for edge in path][::2]
        middle = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(points, points[1:] + points[:1])]
        text = f"M{middle[-1][0]:.0f} {middle[-1][1]:.0f}"
        for (x, y), (mx, my) in zip(points, middle):
            text += f"Q{x:.0f} {y:.0f} {mx:.0f} {my:.0f}"
        outlines.append(text + "Z")
    return "".join(outlines)


def drawing(places, map_height):
    grid = terrain(list(places.values()), map_height)
    return "".join(f'<path class="map-{name}" d="{contour(grid, level)}" fill-rule="evenodd"/>' for name, level in LEVELS)


def route(places, start, end, bend, planned=False):
    """A curved line between two cameras, for a project that was ported from one to the other."""
    (x1, y1), (x2, y2) = places[start], places[end]
    mx, my = (x1 + x2) / 2 + bend * (y2 - y1), (y1 + y2) / 2 - bend * (x2 - x1)
    kind = "map-route is-planned" if planned else "map-route"
    return f'<path class="{kind}" d="M{x1:.0f} {y1:.0f}Q{mx:.0f} {my:.0f} {x2:.0f} {y2:.0f}" pathLength="100"/>'
