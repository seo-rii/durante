"""New contest-format inputs for the seven IOI and World Finals submissions."""

from contest_accuracy.money import market
from contest_accuracy.plane import probability
from contest_accuracy.rice import best_window
from contest_warm.dreaming import connected_diameter
from contest_warm.posterize import palette_error
from contest_warm.scrivener import answers


def rice(rng, level):
    n = (8113, 17920, 33791, 52013, 84001)[level]
    x = 1
    points = []
    for i in range(n):
        x += rng.choice((0, 1, 2 + level, 12, 370)) if i % 17 else 5000 * level
        points.append(x)
    budget = (70000, 980000, 15000000, 83000000, 3300000000)[level]
    return f"{n} {x} {budget}\n" + "".join(f"{p}\n" for p in points), f"{best_window(points, budget)}\n"


def money(rng, level, *, market_rng=None):
    n = (1307, 4373, 9001, 13013, 17903)[level]
    variant = ("mixed_frontiers", "mostly_dominated", "narrow_windows", "dense_scrambled", "mixed_frontiers")[level]
    producers, consumers, result = market(variant, n, rng=market_rng)
    # Translation preserves prices and durations relative to each other.
    price, date = rng.randrange(1, 500), rng.randrange(1, 500)
    rows = [f"{len(producers)} {len(consumers)}"]
    for offers in (producers, consumers):
        rng.shuffle(offers)
        rows.extend(f"{x + price} {y + date}" for x, y in offers)
    return "\n".join(rows) + "\n", f"{result}\n"


def wall(rng, level):
    n = (1003, 4001, 9007, 14003, 22777)[level]
    count = (2300, 6301, 11003, 19073, 35001)[level]
    heights = bytearray(n)
    low = [bytes(max(i, h) for i in range(256)) for h in range(256)]
    high = [bytes(min(i, h) for i in range(256)) for h in range(256)]
    rows = [f"{n} {count}"]
    for _ in range(count):
        start = rng.randrange(n)
        end = min(n - 1, start + rng.randrange((8, 32, n // 4, n, n // 7)[level]))
        h = rng.randrange(256)
        op = rng.randrange(1, 3)
        rows.append(f"{op} {start} {end} {h}")
        heights[start:end + 1] = heights[start:end + 1].translate((low if op == 1 else high)[h])
    return "\n".join(rows) + "\n", "".join(f"{h}\n" for h in heights)


def plane(rng, level):
    stations = (19, 38, 77, 119, 181)[level]
    rounds = 7 + level * 2
    buses = []
    for t in range(rounds):
        depart = t * 5
        for a in range(stations):
            if a == 1:
                continue
            for _ in range(3 + level):
                b = (a + rng.randrange(1, stations)) % stations
                buses.append((a, b, depart, depart + rng.choice((1, 2, 5)), rng.randrange(1, 8)))
    rng.shuffle(buses)
    deadline = max(t for _, _, _, t, _ in buses)
    data = f"{len(buses)} {stations}\n{deadline}\n" + "".join(f"{a} {b} {s} {t} {p / 8:.3f}\n" for a, b, s, t, p in buses)
    return data, f"{float(probability(stations, buses)):.9f}\n"


def dreaming(rng, level):
    n = (2301, 6801, 14003, 25017, 43033)[level]
    component = (3, 87, 185, 251, 1057)[level]
    labels = list(range(n))
    rng.shuffle(labels)
    edges = []
    for v in range(n):
        offset = v % component
        if offset:
            root = v - offset
            parent = (root, v - 1, root + (offset - 1) // 2, root + rng.randrange(offset), v - 1)[level]
            edges.append((labels[parent], labels[v], rng.randrange(1, 5000)))
    length = 144 + level * 134
    rng.shuffle(edges)
    data = f"{n} {len(edges)} {length}\n" + "".join(f"{a} {b} {w}\n" for a, b, w in edges)
    return data, f"{connected_diameter(n, edges, length)}\n"


def scrivener(rng, level):
    sizes = (3901, 14741, 29527, 60100, 105007)
    n = sizes[level]
    depths = [0]
    commands = []
    for _ in range(n):
        p = rng.randrange(100)
        if depths[-1] and p < 15 + 5 * level:
            commands.append(("P", rng.randrange(depths[-1])))
        elif p >= 70 and len(depths) > 1:
            distance = rng.randint(1, min(len(depths) - 1, 3 + level * 8))
            depths.append(depths[-1 - distance])
            commands.append(("U", distance))
        else:
            depths.append(depths[-1] + 1)
            commands.append(("T", chr(ord("a") + rng.randrange(26))))
    return f"{n}\n" + "".join(f"{op} {arg}\n" for op, arg in commands), answers(commands)


def posterize(rng, level):
    n, k = ((48, 2), (99, 12), (151, 24), (208, 65), (251, 95))[level]
    histogram = [(x, rng.randint(1, 1500000) if x % 3 == 0 else rng.randint(1, 1300))
                 for x in sorted(rng.sample(range(256), n))]
    return f"{n} {k}\n" + "".join(f"{x} {w}\n" for x, w in histogram), f"{palette_error(histogram, k)}\n"
