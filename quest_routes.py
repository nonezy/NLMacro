"""Account for VIP speed without scaling interaction delays.

Route data adapted from Manas, MMacro Linux 913d006f, grail.py,
questboard.py, craftpath.py, GPL-3.0. Each leg is direction,
seconds and jump offsets from the start of this leg.
"""

GRAIL_SPAWN_WALL = (
    ('sa', 3.0, ()),
    ('s', 2.65, ()),
)

_GRAIL_TO_BRIDGE_EXIT = (
    *GRAIL_SPAWN_WALL,
    ('', 0.05, ()),
    ('d', 0.8, ()),
    ('', 0.05, ()),
    ('a', 0.6, ()),
    ('', 0.05, ()),
    ('w', 0.07, ()),
    ('', 0.05, ()),
    ('s', 6.95, (0.0,)),
    ('', 0.05, ()),
    ('a', 1.6, ()),
    ('', 0.05, ()),
    ('s', 1.4, ()),
    ('sa', 0.08, ()),
    ('s', 2.6, ()),
)

GRAIL_TO_MOUNTAIN = (
    *_GRAIL_TO_BRIDGE_EXIT,
    ('sa', 0.64, (0.0, 0.1, 0.2, 0.3, 0.4, 0.5)),
    ('', 0.05, ()),
    ('s', 2.25, (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 2.1)),
    ('', 0.05, ()),
    ('d', 0.5, ()),
    ('', 0.05, ()),
)

GRAIL_STAIRS = (
    ('wa', 1.31, ()),
    ('', 0.29, (0.16,)),
    ('d', 0.25, ()),
    ('w', 0.31, ()),
    ('', 0.25, (0.19,)),
    ('', 0.24, (0.0,)),
    ('wa', 0.2, ()),
    ('', 0.4, ()),
    ('', 0.24, (0.0,)),
    ('a', 0.5, ()),
    ('', 0.4, ()),
    ('', 0.11, (0.03,)),
    ('w', 0.47, ()),
    ('', 0.61, ()),
    ('a', 2.8, (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4)),
    ('s', 0.35, ()),
)

_GRAIL_FROM_SECOND_JUMP = (
    ('', 0.2, (0.0,)),
    ('sa', 0.29, ()),
    ('', 0.41, ()),
    ('', 0.13, (0.0,)),
    ('a', 0.6, ()),
    ('', 0.4, ()),
    ('', 0.22, (0.0,)),
    ('a', 0.16, ()),
    ('s', 0.4, ()),
    ('', 0.24, ()),
    ('', 0.19, (0.0, 0.08)),
    ('sa', 0.45, ()),
    ('', 0.4, ()),
)

GRAIL_VIP_FACTOR = .8

# Timed at regular walking speed in Nightcap. Take off before moving
# sideways onto the two narrow steps, then pass the bench on the outside.
_GRAIL_BENCH_LANDING = (
    ('', 0.19, (0, 0.1)),
    ('s', 0.22, ()),
    ('', 0.57, ()),
    ('', 0.15, (0, 0.1)),
    ('sa', 0.38, ()),
    ('', 0.51, ()),
    ('', 0.19, (0, 0.1)),
    ('s', 0.24, ()),
    ('', 0.57, ()),
    ('', 0.19, (0, 0.1)),
    ('s', 0.27, ()),
    ('', 0.57, ()),
    ('s', 0.91, (0, 0.1)),
    ('', 0.57, ()),
    # Clear the corner of the bench. Steer back before reaching the beam.
    ('d', 0.275, ()),
)

GRAIL_BACKUP_CLIMB = (
    *_GRAIL_BENCH_LANDING,
    ('', 0.35, ()),
    ('s', 1.275, ()),
    ('sa', 0.083, ()),
    ('s', 1.115, ()),
    ('', 0.38, ()),
    ('a', 0.51, ()),
    ('', 0.32, ()),
    ('', 0.14, (0, 0.1)),
    ('a', 0.43, ()),
    ('', 0.44, ()),
    ('s', 0.3, ()),
    ('', 0.35, ()),
    ('', 0.15, (0, 0.1)),
    ('a', 1.24, ()),
    ('', 0.495, ()),
    # Re-centre at the wall after the opening, then jump onto the metal.
    ('w', 0.245, ()),
    ('', 0.30, (0.18, 0.28)),
    ('s', 0.425, ()),
    ('', 0.455, ()),
    # Drop to the flat floor. Face the inside corner and back off just
    # enough on the small step to clear the overhang on the next jump.
    ('a', 0.623, ()),
    ('', 0.32, ()),
    # Finish turning while grounded. Jumping straight from the diagonal
    # can push the avatar sideways towards the lower metal platform.
    ('wa', 0.35, ()),
    ('w', 0.126, ()),
    ('', 0.28, ()),
    ('w', 0.42, (0, 0.15)),
    ('', 0.49, ()),
    ('s', 0.132, ()),
    ('', 0.286, ()),
    ('a', 1.28, (0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1.05)),
    ('', 0.34, ()),
    # Hug the wall first. Walking straight left from the outer edge
    # can drop onto the metal below before the jump.
    ('wa', 0.18, ()),
    ('a', 0.38, ()),
    ('', 0.35, ()),
    # Land before the corner, then walk right into it. If the previous
    # jump cleared the lip early we have further to go to reach this wall.
    ('w', 0.329, (0, 0.15)),
    ('', 0.629, ()),
    ('d', 0.94, ()),
    ('', 0.182, ()),
    ('w', 0.65, ()),
    ('', 0.39, ()),
    ('a', 0.81, ()),
    ('', 0.39, ()),
    # Walk into the first step, jump onto the middle tread, then turn.
    ('w', 0.69, ()),
    ('', 0.31, ()),
    ('w', 0.32, (0, 0.13)),
    ('', 0.51, ()),
    ('d', 0.211, ()),
    ('', 0.31, ()),
    ('w', 0.884, (0, 0.135)),
    ('', 0.39, ()),
    ('d', 0.33, ()),
    ('', 0.39, ()),
    # Take off before pressing D. Starting both together can send us
    # beyond the metal and into the gap on the following jump.
    ('w', 0.23, ()),
    ('', 0.43, (0.39,)),
    ('d', 0.42, (0.06,)),
    ('', 0.39, ()),
    # Leave enough space to jump past the corner of the tall wall.
    ('w', 0.395, ()),
    ('', 0.335, ()),
    ('d', 0.77, (0, 0.15, 0.2)),
    ('', 0.39, ()),
    ('d', 0.135, ()),
    ('', 0.25, ()),
    ('s', 0.36, ()),
    ('', 0.30, ()),
    ('w', 0.192, ()),
    # Start D against the block before jumping. Take off near its far edge
    # on the second jump, then stop in the notch before the diagonal.
    ('d', 0.982, (0.39, 0.53)),
    ('', 0.368, ()),
    ('d', 0.543, (0, 0.14)),
    ('', 0.667, ()),
    ('s', 0.36, ()),
    ('', 0.30, ()),
    ('sd', 1.53, ()),
    ('', 0.39, ()),
    ('w', 0.226, ()),
    ('', 0.39, ()),
    ('d', 0.883, (0, 0.1)),
    ('', 0.432, ()),
    ('s', 0.86, ()),
    # Take off before pressing S. The jump spans the turn onto the metal.
    ('', 0.39, (0.329,)),
    ('s', 0.491, (0.039,)),
    ('', 0.485, ()),
    # Hold A all the way up. A short diagonal at the top clears the
    # centre brace without jumping away from the ladder.
    ('a', 1.852, ()),
    ('sa', 0.11, ()),
    ('a', 0.867, ()),
)


_GRAIL_FROM_WALL = (
    ("d", .444, ()),
    ("s", .3, ()),
    ("", .18, (0.,)),
    ("sa", .3, ()),
    ("", .4, ()),
    *_GRAIL_FROM_SECOND_JUMP,
)

# Native VIP seconds. Let the avatar settle after releasing S, then leave
# 740 ms between releasing the diagonal and jumping from the first step.
_GRAIL_VIP_FIRST_STEP = (
    ("d", .444, ()),
    ("s", .300, ()),
    ("", .405, (.180,)),
    ("sa", .300, ()),
    ("", .740, ()),
)


def _grail_approach():
    # On a regular account the diagonal could run past the ladder before
    # the avatar grabbed it. Turn earlier and face it for longer.
    straight, face, diagonal = 1.55, .85, 1.68
    return (*GRAIL_TO_MOUNTAIN,
            ("s", straight, tuple(i / 10 for i in range(16))),
            ("", .15, ()),
            ("a", face, (0.,)),
            ("sa", diagonal, ()),
            *GRAIL_STAIRS,
            # Leave room to land on the first diagonal step before the bench.
            ("", .356, ()),
            *_GRAIL_FROM_WALL)


def _scaled(legs, factor):
    # Stationary takeoffs and landings share the same clock as the walk.
    for direction, seconds, offsets in legs:
        yield direction, seconds * factor, tuple(t * factor for t in offsets)


def _grail_legs():
    return (*_scaled(_grail_approach(), 1.25), *GRAIL_BACKUP_CLIMB)


# Based on the player’s 27 Dec recording. Overlap S and A at spawn,
# keep the stops against the walls and trim waits between landings.
# Intervals are in ms from the first S press, already at VIP speed.
GRAIL_VIP_START = (
    (    0,  6230, "s"),
    (    0,  3200, "a"),
    ( 6290,  7990, "d"),
    ( 8024,  8574, "a"),
    ( 8774,  8857, "a"),
    # Cross the two bridges.
    ( 9100,  9230, " "),
    ( 9165, 15915, "s"),
    (16150, 17730, "a"),
    (17951, 20441, "s"),
    (19471, 19555, "a"),
    # Hold Space across the lip to allow another takeoff after a bounce.
    (21186, 21856, " "),
    (21205, 21905, "a"),
    (21208, 26768, "s"),
    (22106, 25686, " "),
    (26736, 28206, "a"),
    (28288, 29088, "a"),
    (29050, 30060, "s"),
    (30141, 30651, "d"),
    # Release S 60 ms later before turning onto the lower ladder.
    (31215, 32805, "s"),
    (31983, 32093, " "),
    (33235, 33335, " "),
    (33258, 36228, "a"),
    (36238, 38148, "w"),
    (38088, 38948, "a"),
    (38903, 39683, "w"),
    # Stay on the inside of the lower stair before jumping forward.
    (39853, 40116, "d"),
    (40570, 41000, "w"),
    (40595, 40725, " "),
    (41445, 41575, " "),
    (41496, 41656, "a"),
    (42406, 42536, " "),
    (42623, 42803, "a"),
    (43616, 43896, "w"),
    # Climb to the wall above the ladder.
    (44413, 44533, " "),
    (44465, 44665, "a"),
    (45046, 45166, " "),
    (45083, 45263, "a"),
    (45715, 45798, " "),
    (45740, 48240, "a"),
    (46400, 46580, " "),
    # Approach the corner on the diagonal, then press against each wall.
    (46975, 47275, "s"),
    (48595, 50145, "s"),
)
GRAIL_VIP_BRIDGE_REST = 20.441
GRAIL_VIP_WALL_EXIT = (GRAIL_VIP_START[-1][1] + 260) / 1000

# Nightcap VIP recordings, 27–28 Dec. Times are milliseconds after the
# landing at the bench. Each interval is (press, release, key), including
# the jumps. These movements were already measured at VIP speed.
GRAIL_BENCH = 59.30
GRAIL_BENCH_SETTLE = .67
GRAIL_VIP_CLIMB = (
    # From the bench, cross the beam without stopping.
    (    0,  2032, "s"),
    ( 2479,  2661, "a"),
    ( 3066,  3183, " "),
    ( 3285,  3735, "a"),

    # Round the corner and line up against the wall.
    ( 4350,  4490, "s"),
    ( 4862,  5284, "a"),
    ( 5714,  6647, "a"),
    ( 6895,  7586, "w"),
    ( 7845,  8119, "s"),
    ( 8501,  8781, "a"),
    ( 9103,  9452, "w"),
    ( 9752, 10246, "w"),

    # Player's 28 Dec detour. Keep both left turns on the ground.
    # Jump only after stepping down around the end of the wall.
    (10732, 11157, "a"),
    (11989, 12689, "a"),
    (14187, 14476, "s"),
    (14924, 15780, "a"),
    (15435, 15550, " "),

    # Climb the metal steps, keeping each takeoff ahead of the turn.
    (17098, 17581, "w"),
    (17926, 18076, " "),
    (18035, 18983, "w"),
    (19500, 19661, " "),
    (19567, 21576, "w"),
    (20581, 20729, " "),
    (22149, 22796, "d"),
    (22238, 22399, " "),
    (23310, 23570, "w"),
    (24023, 24177, " "),
    (24112, 24828, "d"),
    (25309, 25797, "s"),
    (26078, 26718, "d"),
    (26098, 26256, " "),
    (27137, 28521, "s"),
    (27588, 28484, "d"),

    # Approach the last ladder and stop within reach of the bowl.
    (28979, 29088, "w"),
    (29564, 30230, "d"),
    (30648, 31590, "s"),
    (31167, 31300, " "),
    (32375, 34375, "a"),
    # Release A on top of the ladder. Jump past the lip before walking left.
    (34595, 34735, " "),
    (34650, 35150, "a"),
)


# Nightcap, 27 Dec. Regular speed recordings, joined at the ledge and the gap.
GRAIL_REGULAR_CLIMB = (
    # Leave the bench, cross the beam and line up at the corner.
    (    0,  2349, "s"),
    ( 3191,  3530, "a"),
    ( 4325,  4461, " "),
    ( 4678,  5272, "a"),
    ( 5672,  5958, "s"),
    ( 6516,  6954, "a"),
    ( 7433,  7566, "s"),
    ( 7980,  9317, "a"),

    # Line up with the wall, then jump left onto the first ledge.
    ( 9578,  9909, "w"),
    (10285, 10567, "s"),
    (10891, 11562, "a"),
    (11802, 12686, "w"),
    (13169, 13899, "a"),
    (14299, 14430, " "),
    (14397, 14878, "a"),

    # Resume with A after 1,453 ms at rest. Follow the second recording to the gap.
    (16331, 17270, "a"),
    (18343, 19856, "w"),
    (21011, 21208, " "),
    (21128, 21496, "w"),
    (21933, 22028, " "),
    (21976, 22533, "w"),
    (24593, 24675, " "),
    (24629, 25016, "w"),

    # Cross the steps and the gap.
    (25489, 26922, "d"),
    (27232, 27351, " "),
    (27317, 27828, "d"),
    (28232, 28636, "w"),
    (29014, 29123, " "),
    (29064, 29641, "d"),

    # Separate recording at the gap. Pause 1,260 ms before the first move.
    (30901, 31010, "d"),
    (31683, 32023, "s"),
    (32492, 33521, "d"),
    (32709, 32949, " "),
    (33874, 35928, "s"),
    (36384, 36586, "w"),
    (36919, 37619, "d"),
    (38434, 38570, "d"),
    (38854, 39894, "s"),
    (40996, 41270, "s"),
    (41735, 41868, " "),
    (41871, 44139, "a"),
)


def _vip_bench_legs():
    """Only the short shared section from the wall to the bench needs scaling."""
    yield from _GRAIL_VIP_FIRST_STEP
    for direction, duration, jumps in (*_scaled(_GRAIL_FROM_SECOND_JUMP, 1.25), *_GRAIL_BENCH_LANDING):
        factor = GRAIL_VIP_FACTOR if direction else 1.
        yield direction, duration * factor, tuple(offset * factor for offset in jumps)


def vip_climb_start():
    # Keep the original .89 s landing after releasing D by the bench.
    return GRAIL_VIP_WALL_EXIT + sum(duration for _, duration, _ in _vip_bench_legs()) + .89


def _grail_events(*, to_bench=False, legs=None):
    held, events, jumps = set(), [], []
    now = 0.
    if legs is None:
        legs = _grail_legs()
    for direction, seconds, offsets in (*legs, ("", 0, ())):
        if to_bench and now >= GRAIL_BENCH:
            break
        wanted = set(direction)
        events.extend((now, "up", k) for k in sorted(held - wanted))
        events.extend((now, "down", k) for k in sorted(wanted - held))
        held = wanted
        jumps.extend(now + offset for offset in offsets)
        now += seconds
    # Merge bursts of jumps into a hold rather than injecting short pulses.
    previous = None
    for at in sorted(jumps):
        if previous is None or at - previous >= .25:
            if previous is not None:
                events.append((previous + .05, "up", " "))
            events.append((at, "down", " "))
        previous = at
    if previous is not None:
        events.append((previous + .05, "up", " "))
    return now, events


def grail_backup_route():
    """Original regular route, with rest points for the terrain checks."""
    _, events = _grail_events()
    return sorted(events, key=lambda event: (event[0], event[1] == "down"))


def _recorded(holds, start=0.):
    for down, up, key in holds:
        yield start + down / 1000, "down", key
        yield start + up / 1000, "up", key


def _regular_climb():
    """Shorten idle gaps in the recording without retiming any key hold."""
    released = saved = 0
    for down, up, key in GRAIL_REGULAR_CLIMB:
        # Only the ten long stops after the bench were tested at 400 ms.
        # Overlapping movement and jump holds end at the last key release.
        gap = down - released
        if gap > 600:
            saved += gap - 400
        yield down - saved, up - saved, key
        released = max(released, up)


def grail_route(vip):
    """Keep the two recorded speeds independent, including their jump holds."""
    if vip:
        events = list(_recorded(GRAIL_VIP_START))
        _, to_bench = _grail_events(legs=_vip_bench_legs())
        events.extend((GRAIL_VIP_WALL_EXIT + t, op, k) for t, op, k in to_bench)
        events.extend(_recorded(GRAIL_VIP_CLIMB, vip_climb_start()))
    else:
        now, events = _grail_events(to_bench=True)
        if now >= GRAIL_BENCH:
            events.extend(_recorded(_regular_climb(), GRAIL_BENCH + GRAIL_BENCH_SETTLE))
    return sorted(events, key=lambda event: (event[0], event[1] == "down"))


def npc_route(npc, vip):
    scale = 1 if vip else 1.25
    if npc == "Stella":
        from event_crafting import route
        events = route(vip)
        stages = (("d", .15), ("w", .3))
    elif npc == "Jake":
        from questboard import board_route
        events = board_route(vip)
        stages = (("a", 1.45), ("s", .45), ("d", .7), ("a", 1.45), ("s", .7))
    elif npc == "Lime":
        events = []
        stages = (("w", 5.5), ("s", .1), ("d", 3.55), ("w", 1.7))
    else:
        raise ValueError("Unknown quest NPC")
    for key, duration in stages:
        start = events[-1][0] + .1 if events else 0
        events.extend(((start, "down", key), (start + duration * scale, "up", key)))
    if npc == "Jake":
        start = events[-1][0] + .5
        events.extend(((start, "down", "left"), (start + 1.5, "up", "left")))
    return events
