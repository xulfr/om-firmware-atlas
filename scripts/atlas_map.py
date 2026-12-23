"""Draw the home page's map: one island per TruePic generation, contoured around its cameras.

The generations come from docs/truepic-generations.md, so adding a camera page and linking it there
is enough to put the camera on the map. PLACES only refines where a camera sits on its island.
The drawing is decorative: it says nothing about compatibility between cameras."""
import math
import random
import re

WIDTH, HEIGHT = 1000, 1080
GRID = 8
# Percent of the map's width and height.
CENTRES = {"TruePic X": (78, 18), "TruePic IX": (22, 20), "TruePic VIII": (55, 48),
           "TruePic VII": (69, 82), "TruePic VI": (18, 79), "TruePic V": (42, 93)}
PLACES = {"om5-ii": (17, 11), "om5": (33, 20), "em1-iii": (17, 29), "om1-ii": (75, 12), "om3": (82, 25),
          "em1x": (41, 41), "em5-iii": (66, 42), "em10-iv": (44, 55), "ep7": (69, 56),
          "epl3": (15, 72), "epm2": (22, 86), "em10-ii": (60, 76), "em10": (83, 79), "pen-f": (62, 90)}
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
    """Two pins closer than this would overlap their labels on a phone."""
    return abs(a[0] - b[0]) < 21 and abs(a[1] - b[1]) < 7


def layout(cameras):
    """Give every camera a stable position. New cameras take the free spot nearest their island's centre."""
    placed = {slug: PLACES[slug] for slug in cameras if slug in PLACES}
    spots = [(x, y) for y in range(8, 94) for x in range(13, 88)]
    for slug in sorted(set(cameras) - set(placed)):
        cx, cy = CENTRES[cameras[slug]]
        def distance(spot):
            return math.hypot(spot[0] - cx, spot[1] - cy)
        free = [s for s in spots if not any(clashes(s, other) for other in placed.values())]
        placed[slug] = min(free or spots, key=distance)
    return placed


def terrain(places):
    rng = random.Random(4)
    waves = [(rng.uniform(.006, .03), rng.uniform(.006, .03), rng.uniform(0, 6.3), rng.choice([1, -1]))
             for _ in range(9)]
    points = [(x * WIDTH / 100, y * HEIGHT / 100) for x, y in places]

    def height(x, y):
        # Bend the coordinates a little so coastlines are not circles.
        bent_x = x + sum(math.sin(a * y + p) * 10 for a, _, p, _ in waves[:4])
        bent_y = y + sum(math.sin(b * x * s + p) * 9 for _, b, p, s in waves[4:8])
        land = sum(math.exp(-(((bent_x - px) / 98) ** 2 + ((bent_y - py) / 72) ** 2)) for px, py in points)
        rough = .05 / 2.2 * sum(math.sin(a * x * 2.2 + s * b * y * 2 + p) for a, b, p, s in waves)
        edge = .3 * max(0, 1 - min(x, y, WIDTH - x, HEIGHT - y) / 70)
        return land + rough - edge

    columns, rows = WIDTH // GRID + 1, HEIGHT // GRID + 1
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


def island_names(cameras, places):
    """A label below the middle of each island, clear of every pin."""
    names = {}
    for generation in dict.fromkeys(cameras.values()):
        members = [places[slug] for slug in cameras if cameras[slug] == generation]
        cx = sum(x for x, _ in members) / len(members)
        cy = sum(y for _, y in members) / len(members)
        taken = list(places.values()) + list(names.values())
        spots = [(x, y) for y in range(4, 98) for x in range(12, 89)
                 if not any(abs(x - px) < 22 and -7 < y - py < 10.5 for px, py in taken)]
        names[generation] = min(spots, key=lambda s: math.hypot(s[0] - cx, (s[1] - cy) * 1.3))
    return names


def drawing(places):
    grid = terrain(places.values())
    return "".join(f'<path class="map-{name}" d="{contour(grid, level)}" fill-rule="evenodd"/>' for name, level in LEVELS)


def route(places, start, end, bend, planned=False):
    """A curved line between two cameras, for a project that was ported from one to the other."""
    x1, y1 = places[start][0] * WIDTH / 100, places[start][1] * HEIGHT / 100
    x2, y2 = places[end][0] * WIDTH / 100, places[end][1] * HEIGHT / 100
    mx, my = (x1 + x2) / 2 + bend * (y2 - y1), (y1 + y2) / 2 - bend * (x2 - x1)
    kind = "map-route is-planned" if planned else "map-route"
    return f'<path class="{kind}" d="M{x1:.0f} {y1:.0f}Q{mx:.0f} {my:.0f} {x2:.0f} {y2:.0f}" pathLength="100"/>'
