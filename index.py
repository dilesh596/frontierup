import json
import math
import random
import struct
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

from direct.gui.DirectGui import DirectButton, DirectFrame, DirectLabel
from direct.showbase.ShowBase import ShowBase
from panda3d.core import (
    AmbientLight,
    ClockObject,
    DirectionalLight,
    Fog,
    Filename,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    Point3,
    TextNode,
    TransparencyAttrib,
    Vec3,
    Vec4,
    WindowProperties,
)


FPS = 60
SAVE_PATH = Path(__file__).with_name("frontier_gate_save.json")

ZONES = [
    ("Dawn Village", (7.5, 72.5, 40, 102.5), (111, 171, 100)),
    ("Gel Meadow", (47.5, 72.5, 97.5, 107.5), (128, 192, 105)),
    ("Whispering Forest", (7.5, 32.5, 57.5, 77.5), (46, 123, 80)),
    ("Goblin Camp", (97.5, 60, 145, 105), (164, 139, 94)),
    ("Ruins of the Guardian", (72.5, 5, 135, 60), (119, 124, 152)),
    ("Cinder Highlands", (142.5, 5, 202.5, 55), (173, 120, 98)),
    ("Moonfall Coast", (142.5, 115, 197.5, 165), (75, 171, 197)),
]

QUESTS = [
    ("Slime Trouble", "slime", 5, 70, 40, "Clear Gel Meadow of five Gel Slimes."),
    ("Fangs for the Guild", "wolf", 3, 140, 70, "Hunt three Shadow Wolves in the forest."),
    ("Clear the Goblin Camp", "goblin", 6, 240, 120, "Defeat six Goblin Raiders in the east."),
    ("The Bonecaller", "archer", 4, 310, 160, "Defeat four Bone Archers in the highlands."),
    ("Tideglass Hunt", "slime", 6, 360, 190, "Defeat six Gel Slimes on Moonfall Coast."),
    ("The Stone Guardian", "golem", 1, 600, 300, "Defeat the Ancient Guardian at the ruins."),
]

ENEMIES = {
    "slime": {"name": "Gel Slime", "hp": 42, "speed": 3.1, "damage": 8,
              "color": (0.25, 0.95, 0.55, 1), "xp": 12, "gold": (2, 5)},
    "wolf": {"name": "Shadow Wolf", "hp": 62, "speed": 4.7, "damage": 11,
             "color": (0.50, 0.60, 0.82, 1), "xp": 18, "gold": (3, 7)},
    "goblin": {"name": "Goblin Raider", "hp": 78, "speed": 3.7, "damage": 14,
               "color": (0.45, 0.68, 0.30, 1), "xp": 24, "gold": (5, 12)},
    "archer": {"name": "Bone Archer", "hp": 55, "speed": 2.8, "damage": 10,
               "color": (0.76, 0.72, 0.94, 1), "xp": 22, "gold": (4, 10)},
    "golem": {"name": "Ancient Stone Guardian", "hp": 760, "speed": 2.3,
              "damage": 24, "color": (0.48, 0.53, 0.69, 1), "xp": 450,
              "gold": (200, 200)},
}


def clamp(value, low, high):
    return max(low, min(high, value))


def distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def zone_at(x, y):
    for name, (x1, y1, x2, y2), _ in ZONES:
        if x1 <= x <= x2 and y1 <= y <= y2:
            return name
    return "Frontier Wilds"


def color4(rgb, alpha=1):
    return Vec4(rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, alpha)


def write_wave(path, samples, rate=22050):
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(b"".join(struct.pack("<h", int(clamp(s, -1, 1) * 32767))
                                  for s in samples))


def create_audio_assets():
    """Create short synthesized game cues in the OS temp directory."""
    root = Path(tempfile.gettempdir()) / "frontier_gate_audio"
    root.mkdir(exist_ok=True)
    rate = 22050
    paths = {}
    notes = [261.63, 329.63, 392.0, 523.25, 392.0, 329.63,
             293.66, 369.99, 440.0, 587.33, 440.0, 369.99]
    samples = []
    for i in range(rate * 12):
        t = i / rate
        note = notes[int(t / 0.5) % len(notes)]
        envelope = 0.22 * (0.76 + 0.24 * math.sin(t * 1.7))
        value = (math.sin(math.tau * note * t)
                 + 0.32 * math.sin(math.tau * note * 2 * t)
                 + 0.12 * math.sin(math.tau * note * 0.5 * t)) * envelope
        samples.append(value)
    paths["music"] = root / "frontier_theme.wav"
    if not paths["music"].exists():
        write_wave(paths["music"], samples, rate)

    cues = {
        "slash": ([(720, 0.00), (540, 0.09)], 0.13),
        "impact": ([(115, 0.00), (78, 0.08)], 0.16),
        "burst": ([(150, 0.00), (330, 0.06), (660, 0.13)], 0.36),
        "heal": ([(440, 0.00), (554, 0.12), (659, 0.24)], 0.4),
        "quest": ([(523, 0.00), (659, 0.12), (784, 0.24)], 0.46),
    }
    for key, (tones, duration) in cues.items():
        path = root / (key + ".wav")
        if not path.exists():
            count = int(rate * duration)
            samples = []
            for i in range(count):
                t = i / rate
                value = 0.0
                for frequency, start in tones:
                    local = t - start
                    if local >= 0:
                        env = math.exp(-local * 16)
                        value += math.sin(math.tau * frequency * local) * env
                samples.append(value * 0.19)
            write_wave(path, samples, rate)
        paths[key] = path
    return paths


@dataclass
class EnemyState:
    kind: str
    x: float
    y: float
    hp: float
    max_hp: float
    root: object
    home_x: float
    home_y: float
    cooldown: float = 1.0
    windup: float = 0
    attack_landed: bool = False
    phase: float = 0
    dead: bool = False
    leader: bool = False
    hitstun: float = 0
    health_back: object = None
    health_fill: object = None


class FrontierGate(ShowBase):
    def __init__(self):
        ShowBase.__init__(self)
        self.disableMouse()
        global_clock = ClockObject.getGlobalClock()
        global_clock.setMode(ClockObject.MLimited)
        global_clock.setFrameRate(FPS)
        self.render.setShaderAuto()
        self.render.setAntialias(True)
        self.setBackgroundColor(0.31, 0.63, 0.82, 1)
        self.win.setClearColor(Vec4(0.31, 0.63, 0.82, 1))
        self.win.setClearColorActive(True)
        props = WindowProperties()
        props.setSize(1440, 900)
        props.setTitle("Frontier Gate - Python 3D")
        props.setCursorHidden(False)
        if hasattr(self.win, "requestProperties"):
            self.win.requestProperties(props)
        self.camLens.setFov(68)
        self.camLens.setNearFar(0.1, 500)

        self.world = self.render.attachNewNode("world")
        self.effects = self.render.attachNewNode("effects")
        self.player_x, self.player_y = 25.5, 91.5
        self.setup_lighting()
        self.setup_world()
        self.setup_player()
        self.setup_npc()
        self.setup_enemies()
        self.setup_audio()
        self.setup_ui()
        self.setup_input()

        self.state = "menu"
        self.previous_state = "play"
        self.quest_index = 0
        self.quest_progress = 0
        self.quest_status = "available"
        self.level = 1
        self.xp = 0
        self.gold = 0
        self.potions = 2
        self.hp, self.max_hp = 100, 100
        self.mp, self.max_mp = 100, 100
        self.stamina, self.max_stamina = 100, 100
        self.combo = 0
        self.combo_timer = 0
        self.attack_cd = 0
        self.burst_cd = 0
        self.dash_cd = 0
        self.dash_timer = 0
        self.invulnerability = 0
        self.attack_anim_timer = 0
        self.crosshair_hit_timer = 0
        self.player_x, self.player_y = 25.5, 91.5
        self.facing = 0
        self.camera_yaw = 0.0
        self.camera_pitch = 27.0
        self.camera_distance = 18.0
        self.camera_initialized = False
        self.mouse_look = False
        self.mouse_captured = False
        self.mouse_ignore_next = False
        self.movement = set()
        self.elapsed = 0
        self.toast_timer = 0
        self.auto_save_timer = 0
        self.particles = []
        self.projectiles = []
        self.telegraphs = []
        self.enemy_states = []
        self.relics = []
        self.initialize_enemy_states()
        self.load_game()
        self.update_player_transform()
        self.show_menu()
        self.taskMgr.add(self.update, "game-update")

    def setup_lighting(self):
        ambient = AmbientLight("soft-sky")
        ambient.setColor(Vec4(0.42, 0.46, 0.53, 1))
        self.render.setLight(self.render.attachNewNode(ambient))
        sun = DirectionalLight("warm-sun")
        sun.setColor(Vec4(0.72, 0.67, 0.56, 1))
        sun.setDirection(Vec3(-0.5, 0.6, -1))
        self.render.setLight(self.render.attachNewNode(sun))
        fog = Fog("island-haze")
        fog.setColor(0.55, 0.76, 0.88)
        fog.setExpDensity(0.0028)
        self.render.setFog(fog)

    def box(self, parent, name, pos, scale, color):
        if not hasattr(self, "_cube_geom"):
            fmt = GeomVertexFormat.getV3n3()
            data = GeomVertexData("unit-cube", fmt, Geom.UHStatic)
            vertex = GeomVertexWriter(data, "vertex")
            normal = GeomVertexWriter(data, "normal")
            triangles = GeomTriangles(Geom.UHStatic)
            faces = [
                (((1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)), (1, 0, 0)),
                (((-1, 1, -1), (-1, -1, -1), (-1, -1, 1), (-1, 1, 1)), (-1, 0, 0)),
                (((1, 1, -1), (-1, 1, -1), (-1, 1, 1), (1, 1, 1)), (0, 1, 0)),
                (((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)), (0, -1, 0)),
                (((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)), (0, 0, 1)),
                (((-1, 1, -1), (1, 1, -1), (1, -1, -1), (-1, -1, -1)), (0, 0, -1)),
            ]
            index = 0
            for corners, face_normal in faces:
                for corner in corners:
                    vertex.addData3(*corner)
                    normal.addData3(*face_normal)
                triangles.addVertices(index, index + 1, index + 2)
                triangles.addVertices(index, index + 2, index + 3)
                triangles.closePrimitive()
                index += 4
            self._cube_geom = Geom(data)
            self._cube_geom.addPrimitive(triangles)
        geom_node = GeomNode(name)
        geom_node.addGeom(self._cube_geom)
        node = parent.attachNewNode(geom_node)
        node.setName(name)
        node.setPos(*pos)
        node.setScale(*scale)
        node.setColor(*color)
        node.setTwoSided(True)
        return node

    def sphere(self, parent, name, pos, scale, color):
        node = self.loader.loadModel("models/misc/sphere")
        node.setName(name)
        node.reparentTo(parent)
        node.setPos(*pos)
        node.setScale(*scale)
        node.setColor(*color)
        node.setTwoSided(True)
        return node

    def cone(self, parent, name, pos, scale, color):
        return self.rounded_primitive(parent, name, pos, scale, color, "cone")

    def cylinder(self, parent, name, pos, scale, color):
        return self.rounded_primitive(parent, name, pos, scale, color, "cylinder")

    def rounded_primitive(self, parent, name, pos, scale, color, shape):
        sides = 9
        ring = [(math.cos(i * math.tau / sides), math.sin(i * math.tau / sides))
                for i in range(sides)]
        faces = []
        if shape == "cone":
            apex = (0, 0, 1)
            for i in range(sides):
                j = (i + 1) % sides
                faces.append((apex, (ring[i][0], ring[i][1], -1),
                              (ring[j][0], ring[j][1], -1)))
                faces.append(((0, 0, -1), (ring[j][0], ring[j][1], -1),
                              (ring[i][0], ring[i][1], -1)))
        else:
            for i in range(sides):
                j = (i + 1) % sides
                lower_i = (ring[i][0], ring[i][1], -1)
                lower_j = (ring[j][0], ring[j][1], -1)
                upper_i = (ring[i][0], ring[i][1], 1)
                upper_j = (ring[j][0], ring[j][1], 1)
                faces.extend(((lower_i, upper_i, upper_j),
                              (lower_i, upper_j, lower_j),
                              ((0, 0, 1), upper_i, upper_j),
                              ((0, 0, -1), lower_j, lower_i)))

        vertex_data = GeomVertexData(name, GeomVertexFormat.getV3n3(), Geom.UHStatic)
        vertices = GeomVertexWriter(vertex_data, "vertex")
        normals = GeomVertexWriter(vertex_data, "normal")
        triangles = GeomTriangles(Geom.UHStatic)
        index = 0
        for face in faces:
            a, b, c = (Vec3(*v) for v in face)
            normal = (b - a).cross(c - a)
            if normal.lengthSquared() > 0:
                normal.normalize()
            else:
                normal = Vec3(0, 0, 1)
            for vertex in (a, b, c):
                vertices.addData3(vertex)
                normals.addData3(normal)
            triangles.addVertices(index, index + 1, index + 2)
            triangles.closePrimitive()
            index += 3
        geometry = Geom(vertex_data)
        geometry.addPrimitive(triangles)
        geom_node = GeomNode(name)
        geom_node.addGeom(geometry)
        node = parent.attachNewNode(geom_node)
        node.setName(name)
        node.setPos(*pos)
        node.setScale(*scale)
        node.setColor(*color)
        node.setTwoSided(True)
        return node

    def ground_quad(self, parent, name, x, y, width, height, z, color):
        data = GeomVertexData(name, GeomVertexFormat.getV3n3(), Geom.UHStatic)
        vertices = GeomVertexWriter(data, "vertex")
        normals = GeomVertexWriter(data, "normal")
        for px, py in ((x - width / 2, y - height / 2),
                       (x + width / 2, y - height / 2),
                       (x + width / 2, y + height / 2),
                       (x - width / 2, y + height / 2)):
            vertices.addData3(px, py, z)
            normals.addData3(0, 0, 1)
        triangles = GeomTriangles(Geom.UHStatic)
        triangles.addVertices(0, 1, 2)
        triangles.addVertices(0, 2, 3)
        triangles.closePrimitive()
        geometry = Geom(data)
        geometry.addPrimitive(triangles)
        geom_node = GeomNode(name)
        geom_node.addGeom(geometry)
        node = parent.attachNewNode(geom_node)
        node.setColor(*color)
        return node

    def setup_world(self):
        # Deep teal water and a broad walkable island base.
        self.box(self.world, "ocean", (105, 78, -2.3), (350, 285, 1),
                 (0.08, 0.43, 0.57, 1))
        self.box(self.world, "island", (105, 78, -.42), (235, 190, .18),
                 (0.35, 0.57, 0.36, 1))
        sun_orb = self.sphere(self.world, "sun-orb", (191, 176, 62),
                              (5.5, 5.5, 5.5), (1, .78, .43, 1))
        sun_orb.setLightOff(1)

        for name, (x1, y1, x2, y2), rgb in ZONES:
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
            width, height = x2 - x1, y2 - y1
            self.ground_quad(self.world, "region-" + name, cx, cy,
                             width, height, .32, color4(rgb))
            self.box(self.world, "region-edge-" + name, (cx, cy, -.03),
                     (width + 0.7, height + 0.7, .07),
                     (0.24, 0.37, 0.31, 1))

        # Curving roads built as short warm stone segments.
        roads = [
            [(27, 90), (42, 87), (57, 80), (75, 70), (91, 61), (111, 43), (121, 31)],
            [(57, 80), (70, 97), (83, 112), (93, 128), (111, 143)],
            [(75, 70), (92, 83), (108, 91), (123, 101), (145, 111)],
        ]
        for path in roads:
            for a, b in zip(path, path[1:]):
                dx, dy = b[0] - a[0], b[1] - a[1]
                segment = self.box(
                    self.world, "cobble-road",
                    ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, .34),
                    (math.hypot(dx, dy), 2.0, .035),
                    (0.70, 0.58, 0.41, 1))
                segment.setH(math.degrees(math.atan2(dy, dx)))

        self.build_village()
        self.build_forest()
        self.build_camp()
        self.build_ruins()
        self.build_coast()
        self.build_highlands()
        self.build_foliage()
        self.add_zone_signs()

    def build_village(self):
        houses = [
            (18, 83, 5.2, 4.3, (0.94, 0.81, 0.65, 1)),
            (34, 84, 5.8, 4.6, (0.85, 0.75, 0.62, 1)),
            (17, 100, 4.8, 4.2, (0.86, 0.85, 0.74, 1)),
            (39, 101, 5.6, 4.6, (0.91, 0.80, 0.66, 1)),
        ]
        for i, (x, y, w, d, wall) in enumerate(houses):
            self.box(self.world, "cottage", (x, y, 1.65), (w / 2, d / 2, 1.4), wall)
            roof = self.cone(self.world, "terracotta-roof", (x, y, 4.45),
                             (w * 0.58, d * 0.58, 1.45),
                             (0.79, 0.29 + 0.03 * (i % 2), 0.28, 1))
            roof.setH(45)
            self.box(self.world, "door", (x, y - d / 2 - 0.05, 1.05),
                     (0.42, 0.08, 0.8), (0.34, 0.20, 0.15, 1))
            for side in (-1, 1):
                self.box(self.world, "window", (x + side * w * 0.34, y - d / 2 - 0.08, 2.55),
                         (0.35, 0.08, 0.31), (0.27, 0.71, 0.84, 1))
        # Village well and lanterns.
        self.cylinder(self.world, "village-well", (28, 93, 0.85), (1.3, 1.3, 0.7),
                      (0.57, 0.55, 0.50, 1))
        self.cylinder(self.world, "well-water", (28, 93, 1.58), (0.92, 0.92, 0.06),
                      (0.18, 0.69, 0.82, 1))
        for x, y in ((12, 89), (42, 89), (29, 109)):
            self.cylinder(self.world, "lantern-post", (x, y, 1.5), (0.12, 0.12, 1.5),
                          (0.28, 0.22, 0.19, 1))
            lamp = self.sphere(self.world, "warm-lantern", (x, y, 3.2), (0.3, 0.3, 0.35),
                               (1, 0.69, 0.31, 1))
            lamp.setLightOff()

    def build_forest(self):
        random.seed(120)
        for _ in range(72):
            x, y = random.uniform(4, 61), random.uniform(28, 80)
            if distance((x, y), (25, 91)) < 22:
                continue
            trunk_h = random.uniform(2.6, 4)
            self.cylinder(self.world, "pine-trunk", (x, y, trunk_h / 2 + 0.15),
                          (0.27, 0.27, trunk_h / 2),
                          (0.31, 0.21, 0.15, 1))
            for tier in range(3):
                size = 2.2 - tier * 0.38
                foliage = self.cone(self.world, "pine-crown",
                                    (x, y, trunk_h + 0.5 + tier * 1.25),
                                    (size, size, 1.8),
                                    (0.10 + random.random() * 0.07,
                                     0.32 + random.random() * 0.18,
                                     0.20, 1))
                foliage.setH(random.randint(0, 360))

    def build_camp(self):
        for x, y, color in ((106, 73, (0.50, 0.32, 0.20, 1)),
                            (132, 87, (0.42, 0.30, 0.22, 1)),
                            (119, 101, (0.54, 0.36, 0.21, 1))):
            self.cone(self.world, "warband-tent", (x, y, 2.3), (3.4, 3.2, 2.8), color)
            self.box(self.world, "tent-flap", (x, y - 1.55, 0.85),
                     (0.9, 0.12, 0.85), (0.24, 0.16, 0.13, 1))
        for i in range(8):
            x = 102 + (i % 4) * 9
            y = 66 + (i // 4) * 43
            self.box(self.world, "supply-crate", (x, y, 0.8), (1.8, 1.7, 1.6),
                     (0.47, 0.31, 0.17, 1))
            self.box(self.world, "crate-crossbar", (x, y - 0.9, 0.8), (1.9, .1, .14),
                     (0.24, 0.17, 0.12, 1))

    def build_ruins(self):
        bx, by = 110, 31
        for i in range(12):
            angle = i * math.tau / 12
            x, y = bx + math.cos(angle) * 13, by + math.sin(angle) * 11
            self.cylinder(self.world, "ruin-pillar-base", (x, y, 0.65),
                          (1.15, 1.15, 0.65), (0.43, 0.46, 0.56, 1))
            self.box(self.world, "broken-pillar", (x, y, 2.1),
                     (0.6, 0.6, 1.6 if i % 3 else .85),
                     (0.57, 0.60, 0.69, 1))
        self.cylinder(self.world, "guardian-seal", (bx, by, 0.42), (10.3, 10.3, .22),
                      (0.36, 0.40, 0.53, 1))
        for i in range(3):
            rune = self.cylinder(self.world, "rune-ring", (bx, by, 0.72 + i * .04),
                                 (8.2 - i * .8, 8.2 - i * .8, .035),
                                 (0.23, 0.82, 0.95, .7))
            rune.setTransparency(TransparencyAttrib.MAlpha)

    def build_coast(self):
        self.box(self.world, "coast-sand", (169, 138, .28), (53, 48, .2),
                 (0.81, 0.76, 0.57, 1))
        for i in range(5):
            self.box(self.world, "shore-wave", (149 + i * 2, 138, .42),
                     (0.32, 41 - i * 3, .08),
                     (0.36, 0.82, 0.90, 0.72))

    def build_highlands(self):
        random.seed(345)
        for _ in range(50):
            x, y = random.uniform(145, 202), random.uniform(4, 55)
            size = random.uniform(1.0, 3.2)
            rock = self.cone(self.world, "cinder-spire", (x, y, size),
                             (size, size * 0.8, size * 1.5),
                             (0.35, 0.31 + random.random() * .1, 0.34, 1))
            rock.setH(random.randint(0, 360))

    def build_foliage(self):
        random.seed(221)
        for _ in range(115):
            x, y = random.uniform(45, 105), random.uniform(65, 120)
            if zone_at(x, y) != "Gel Meadow":
                continue
            self.sphere(self.world, "meadow-bush", (x, y, .72),
                        (random.uniform(.45, .9), random.uniform(.45, .9), .65),
                        (0.25, 0.52 + random.random() * .2, .22, 1))
        for _ in range(42):
            x, y = random.uniform(10, 140), random.uniform(10, 150)
            if zone_at(x, y) in ("Dawn Village", "Whispering Forest"):
                continue
            self.cone(self.world, "stone", (x, y, .55), (random.uniform(.5, 1.3),
                           random.uniform(.5, 1.3), random.uniform(.45, 1.1)),
                      (0.39, 0.42, 0.45, 1))

    def add_zone_signs(self):
        for name, (x1, y1, x2, y2), _ in ZONES:
            x, y = (x1 + x2) / 2, (y1 + y2) / 2
            text = self.text3d(name.upper(), 0.24, (1, .93, .75, .9))
            text.reparentTo(self.world)
            text.setPos(x, y, 0.55)
            text.setBillboardPointEye()
            text.setDepthWrite(False)
            text.setTransparency(TransparencyAttrib.MAlpha)

    def setup_player(self):
        self.player_root = self.render.attachNewNode("player")
        shadow = self.sphere(self.player_root, "hero-shadow", (0, 0, .05),
                             (.82, .64, .055), (.08, .11, .13, .32))
        shadow.setTransparency(TransparencyAttrib.MAlpha)
        shadow.setLightOff(1)
        self.player_body = self.player_root.attachNewNode("hero-silhouette")
        self.sphere(self.player_body, "boots", (0, 0, .32), (.49, .43, .30),
                    (.18, .19, .28, 1))
        self.sphere(self.player_body, "jacket", (0, 0, 1.33), (.51, .42, .76),
                    (.23, .35, .63, 1))
        self.cone(self.player_body, "cloak", (0, -.32, 1.13), (.72, .18, 1.05),
                  (.13, .22, .45, 1))
        for side in (-1, 1):
            self.cylinder(self.player_body, "trouser-leg", (side * .19, 0, .52),
                          (.16, .17, .46), (.21, .24, .38, 1))
            self.box(self.player_body, "boot", (side * .2, -.12, .18),
                     (.25, .38, .16), (.16, .17, .24, 1))
        self.sphere(self.player_body, "face", (0, 0, 2.25), (.43, .40, .46),
                    (.96, .77, .63, 1))
        self.sphere(self.player_body, "hair", (0, .04, 2.57), (.48, .43, .26),
                    (.16, .15, .23, 1))
        for side in (-1, 1):
            eye = self.sphere(self.player_body, "eye", (side * .18, -.36, 2.29),
                              (.055, .045, .07), (.12, .23, .45, 1))
            self.cylinder(self.player_body, "sleeve", (side * .48, 0, 1.47),
                          (.16, .16, .48), (.31, .45, .72, 1))
        self.sword = self.player_body.attachNewNode("spirit-sword")
        self.box(self.sword, "blade", (.67, -.15, 1.47), (.12, .12, 1.25),
                 (.62, .94, 1, 1))
        self.box(self.sword, "blade-light", (.67, -.23, 1.5), (.035, .035, 1.05),
                 (1, 1, 1, 1))
        self.box(self.sword, "guard", (.67, -.14, .88), (.52, .13, .12),
                 (1, .76, .27, 1))
        self.sword.setH(0)
        self.player_root.setZ(.34)
        self.petals = []
        for i in range(18):
            petal = self.sphere(
                self.render, "drifting-sakura",
                (self.player_x, self.player_y, 3),
                (.13, .07, .045),
                ((1, .52, .69, .78) if i % 3 else (.48, .85, 1, .78)),
            )
            petal.setTransparency(TransparencyAttrib.MAlpha)
            petal.setLightOff(1)
            self.petals.append((petal, random.random() * math.tau,
                                random.uniform(.45, 1.1),
                                random.uniform(3.0, 11.0)))

    def setup_npc(self):
        self.mira_root = self.render.attachNewNode("mira-guild-clerk")
        self.mira_root.setPos(25.5, 84.5, .34)
        self.make_human(self.mira_root, (0.90, .37, .54, 1), (1, .77, .52, 1),
                        (0.45, .83, 1, 1))
        self.marker = self.cone(self.render, "guild-exclamation", (25.5, 84.5, 3.8),
                                (.28, .28, .5), (1, .77, .24, 1))
        self.smith_root = self.render.attachNewNode("tolo-blacksmith")
        self.smith_root.setPos(37, 93, .34)
        self.make_human(self.smith_root, (.48, .36, .25, 1), (.7, .55, .4, 1),
                        (1, .6, .22, 1))
        self.text3d("MIRA - GUILD CLERK", .20, (1, .91, .68, 1),
                    self.mira_root, (0, 0, 3.45))
        self.text3d("TOLO - BLACKSMITH", .18, (.78, .9, 1, 1),
                    self.smith_root, (0, 0, 3.45))

    def make_human(self, root, outfit, skin, accent):
        shadow = self.sphere(root, "guild-shadow", (0, 0, .045),
                             (.72, .55, .05), (.08, .11, .13, .3))
        shadow.setTransparency(TransparencyAttrib.MAlpha)
        shadow.setLightOff(1)
        self.box(root, "guild-tunic", (0, 0, 1.33), (.68, .58, .92), outfit)
        self.sphere(root, "guild-face", (0, 0, 2.18), (.41, .40, .43), skin)
        self.sphere(root, "guild-hair", (0, .04, 2.49), (.47, .44, .24), accent)
        self.box(root, "guild-skirt", (0, 0, .75), (.8, .64, .4), accent)
        for side in (-1, 1):
            self.sphere(root, "guild-eye", (side * .16, -.36, 2.2),
                        (.05, .035, .07), (.16, .2, .32, 1))
            self.box(root, "guild-arm", (side * .47, 0, 1.33),
                     (.22, .44, .28), outfit)

    def text3d(self, value, scale, color, parent=None, pos=None):
        text = TextNode("world-label")
        text.setText(value)
        text.setAlign(TextNode.ACenter)
        text.setTextColor(*color)
        node = (parent or self.render).attachNewNode(text)
        node.setScale(scale)
        if pos:
            node.setPos(*pos)
        node.setBillboardPointEye()
        node.setDepthWrite(False)
        return node

    def setup_enemies(self):
        self.enemy_groups = [
            ("slime", 9, (50, 76, 95, 104)),
            ("wolf", 8, (10, 37, 54, 71)),
            ("goblin", 8, (100, 63, 142, 101)),
            ("archer", 7, (152, 8, 195, 47)),
            ("slime", 7, (151, 119, 192, 158)),
        ]
        random.seed(457)
        self.enemy_records = []
        for kind, count, (x1, y1, x2, y2) in self.enemy_groups:
            for _ in range(count):
                x, y = random.uniform(x1, x2), random.uniform(y1, y2)
                self.enemy_records.append((kind, x, y, False))
        self.enemy_records.extend([
            ("slime", 77, 89, True),
            ("wolf", 31, 51, True),
            ("goblin", 122, 85, True),
            ("archer", 176, 28, True),
            ("slime", 171, 138, True),
        ])
        self.enemy_records.append(("golem", 110, 31, True))

    def make_enemy_model(self, kind, leader=False):
        root = self.render.attachNewNode(kind + "-enemy")
        data = ENEMIES[kind]
        shadow = self.sphere(root, "enemy-shadow", (0, 0, .045),
                             (2.5, 1.8, .06) if kind == "golem" else (1.0, .78, .045),
                             (.07, .08, .12, .32))
        shadow.setTransparency(TransparencyAttrib.MAlpha)
        shadow.setLightOff(1)
        if kind == "slime":
            body = self.sphere(root, "gel-body", (0, 0, .78), (1.15, 1.0, .76),
                               data["color"])
            body.setColorScale(1, 1, 1, .92)
            self.sphere(root, "gel-core", (0, -.1, .85), (.5, .4, .38),
                        (.67, 1, .78, 1))
            for side in (-1, 1):
                self.sphere(root, "gel-eye", (side * .38, -.83, .91),
                            (.11, .08, .15), (.08, .14, .12, 1))
        elif kind == "wolf":
            self.box(root, "wolf-torso", (0, 0, .95), (1.45, .65, .68), data["color"])
            self.sphere(root, "wolf-head", (0, -.57, 1.26), (.55, .52, .48),
                        (.56, .64, .81, 1))
            for side in (-1, 1):
                ear = self.cone(root, "wolf-ear", (side * .32, -.53, 1.72),
                                (.19, .17, .42), (.34, .43, .60, 1))
                ear.setH(side * 12)
                self.sphere(root, "wolf-eye", (side * .19, -.99, 1.31),
                            (.07, .05, .07), (1, .67, .22, 1))
            for side in (-1, 1):
                for back in (-1, 1):
                    self.cylinder(root, "wolf-leg", (side * .45, back * .38, .36),
                                  (.13, .13, .45), (.30, .34, .46, 1))
        elif kind in ("goblin", "archer"):
            color = data["color"]
            self.box(root, "raider-chest", (0, 0, 1.17), (.77, .62, .84), color)
            self.sphere(root, "raider-head", (0, -.02, 2.02), (.45, .42, .48),
                        (.48, .67, .32, 1) if kind == "goblin" else color)
            self.cone(root, "helmet", (0, 0, 2.41), (.55, .5, .38),
                      (.24, .26, .33, 1))
            if kind == "goblin":
                for side in (-1, 1):
                    self.cone(root, "goblin-ear", (side * .52, 0, 2.12),
                              (.14, .12, .34), (.47, .67, .32, 1))
            else:
                self.box(root, "bone-bow", (.75, -.12, 1.57), (.1, .15, 1.25),
                         (.53, .34, .2, 1))
                self.box(root, "bow-string", (.77, -.2, 1.57), (.04, .04, 1.12),
                         (.87, .84, .74, 1))
        else:
            self.sphere(root, "stone-core", (0, 0, 2.62), (1.8, 1.42, 1.7),
                        data["color"])
            self.sphere(root, "stone-head", (0, -.05, 4.57), (1.05, .94, .94),
                        (.60, .65, .79, 1))
            self.box(root, "guardian-visor", (0, -.95, 4.62), (.89, .14, .2),
                     (1, .35, .17, 1))
            self.sphere(root, "guardian-rune", (0, -1.42, 2.74), (.52, .15, .52),
                        (1, .63, .18, 1))
            for side in (-1, 1):
                self.sphere(root, "stone-shoulder", (side * 2.05, 0, 3.2),
                            (.78, .8, .85), (.42, .47, .63, 1))
                self.box(root, "stone-arm", (side * 2.15, 0, 2.2),
                         (.72, .8, 1.6), (.37, .42, .56, 1))
                self.sphere(root, "stone-fist", (side * 2.25, -.04, 1.13),
                            (.8, .8, .72), (.33, .38, .51, 1))

        if leader:
            crown = self.cone(root, "leader-aura", (0, 0, 3.1 if kind != "golem" else 6.1),
                              (.52, .52, .72),
                              (1, .72, .25, 1) if kind != "golem" else (1, .29, .17, 1))
            crown.setTransparency(TransparencyAttrib.MAlpha)
        scale = 1.28 if leader and kind != "golem" else (1 if kind != "golem" else 1.14)
        root.setScale(scale)
        root.setZ(.34)
        return root

    def initialize_enemy_states(self):
        for kind, x, y, leader in self.enemy_records:
            info = ENEMIES[kind]
            hp = info["hp"] * (5 if leader and kind != "golem" else 1)
            root = self.make_enemy_model(kind, leader)
            root.setPos(x, y, .34)
            if kind == "golem":
                root.hide()
            back = self.box(self.render, "enemy-health-background",
                            (x, y, 4.7 if kind != "golem" else 7.3),
                            (2.1, .12, .13), (.08, .09, .15, 1))
            fill = self.box(self.render, "enemy-health-fill",
                            (x, y - .08, 4.71 if kind != "golem" else 7.32),
                            (1.95, .07, .075), (1, .27, .32, 1))
            back.hide()
            fill.hide()
            self.enemy_states.append(EnemyState(kind, x, y, hp, hp, root, x, y,
                                                cooldown=random.uniform(.7, 2.2),
                                                leader=leader, health_back=back,
                                                health_fill=fill))

    def setup_audio(self):
        self.sound_paths = create_audio_assets()
        self.sounds = {key: self.loader.loadSfx(Filename.fromOsSpecific(str(path)))
                       for key, path in self.sound_paths.items()}
        self.sounds["music"].setLoop(True)
        self.sounds["music"].setVolume(.18)
        self.muted = False

    def play_sound(self, key):
        sound = self.sounds.get(key)
        if sound and not self.muted:
            sound.stop()
            sound.play()

    def setup_ui(self):
        self.ui = self.aspect2d.attachNewNode("hud")
        self.hud_frame = DirectFrame(
            parent=self.ui, frameColor=(.035, .05, .11, .84),
            frameSize=(-.34, .34, -.22, .22), pos=(-1.0, 0, .73),
            relief=1)
        self.level_label = self.label("LV 1  |  DAWN BLADE", -.78, .86,
                                      .048, (1, .83, .42, 1), parent=self.ui)
        self.hp_bar = self.bar(-1.27, .76, .51, (.98, .28, .4, 1), "HP", parent=self.ui)
        self.mp_bar = self.bar(-1.27, .66, .51, (.31, .68, 1, 1), "SPIRIT", parent=self.ui)
        self.st_bar = self.bar(-1.27, .56, .51, (.34, .88, .61, 1), "STAMINA", parent=self.ui)
        self.resource_label = self.label("Gold 0   |   Potions 2", -.78, .48,
                                         .032, (.82, .88, .98, 1), parent=self.ui)

        self.quest_frame = DirectFrame(
            parent=self.ui, frameColor=(.035, .05, .11, .84),
            frameSize=(-.65, .65, -.19, .19), pos=(.60, 0, .80), relief=1)
        self.quest_kicker = self.label("FRONTIER GUILD  /  ACTIVE CONTRACT", .60, .955,
                                       .025, (.47, .81, 1, 1), parent=self.ui)
        self.quest_title = self.label("Meet Mira", .60, .90, .039,
                                      (1, .84, .48, 1), parent=self.ui)
        self.quest_detail = self.label("Find the Guild Clerk in Dawn Village.", .60, .845,
                                       .025, (.87, .91, .98, 1), parent=self.ui)
        self.zone_label = self.label("", 0, .94, .045, (1, .88, .62, 1),
                                     parent=self.ui)
        self.controls_label = self.label(
            "WASD MOVE   SHIFT SPRINT   MOUSE AIM   SCROLL ZOOM",
            0, -.91, .025, (.83, .91, 1, .9), parent=self.ui)
        self.toast_label = self.label("", 0, .70, .042, (1, .91, .64, 1),
                                      parent=self.ui)
        self.combo_label = self.label("", 0, -.55, .075, (1, .9, .61, 1),
                                      parent=self.ui)
        self.boss_label = self.label("ANCIENT STONE GUARDIAN", 0, .32, .035,
                                     (1, .72, .56, 1), parent=self.ui)
        self.boss_bar = self.bar(-.52, .24, 1.04, (1, .24, .2, 1), "",
                                 parent=self.ui, height=.022)
        self.boss_label.hide()
        self.boss_bar["frame"].hide()
        self.boss_bar["fill"].hide()

        self.prompt_frame = DirectFrame(
            parent=self.ui, frameColor=(.035, .05, .11, .92),
            frameSize=(-.4, .4, -.1, .1), pos=(0, 0, -.72), relief=1)
        self.prompt_label = self.label("E  TALK TO MIRA", 0, -.72, .035,
                                       (1, .88, .54, 1), parent=self.ui)
        self.prompt_frame.hide()
        self.prompt_label.hide()

        self.crosshair_nodes = []
        for frame in (
            (-.042, -.014, -.003, .003),
            (.014, .042, -.003, .003),
            (-.003, .003, .014, .042),
            (-.003, .003, -.042, -.014),
            (-.003, .003, -.003, .003),
        ):
            part = DirectFrame(parent=self.ui, frameColor=(.74, .94, 1, .95),
                               frameSize=frame, pos=(0, 0, 0), relief=1)
            part.setDepthTest(False)
            part.setDepthWrite(False)
            self.crosshair_nodes.append(part)

        self.action_panel = DirectFrame(
            parent=self.ui, frameColor=(.025, .04, .075, .82),
            frameSize=(-.44, .44, -.18, .19), pos=(1.04, 0, -.69), relief=1)
        self.action_panel.setDepthTest(False)
        self.action_panel.setDepthWrite(False)
        self.action_header = self.label(
            "QUICK ACTIONS", 0, .145, .027, (.57, .77, 1, 1),
            parent=self.action_panel)
        self.action_frames = {}
        self.action_labels = {}
        self.action_ready_colors = {}
        actions = (
            ("slash", "LMB  SLASH", -.21, .045, (.12, .19, .29, .98)),
            ("burst", "Q  BURST", .21, .045, (.10, .23, .31, .98)),
            ("dash", "SPACE  DASH", -.21, -.075, (.20, .14, .28, .98)),
            ("heal", "F  HEAL x2", .21, -.075, (.10, .23, .18, .98)),
        )
        for key, text, x, z, tint in actions:
            button = DirectFrame(
                parent=self.action_panel, frameColor=tint,
                frameSize=(-.19, .19, -.046, .046), pos=(x, 0, z), relief=1)
            label = self.label(text, x, z, .03, (.94, .96, 1, 1),
                               parent=self.action_panel)
            button.setDepthTest(False)
            button.setDepthWrite(False)
            label.setDepthTest(False)
            label.setDepthWrite(False)
            self.action_frames[key] = button
            self.action_labels[key] = label
            self.action_ready_colors[key] = tint

        self.overlay = DirectFrame(
            parent=self.render2d, frameColor=(.018, .035, .09, .96),
            frameSize=(-1, 1, -1, 1), pos=(0, 0, 0), relief=1)
        self.overlay_title = self.label("", 0, .38, .09, (1, .85, .49, 1),
                                        parent=self.render2d)
        self.overlay_subtitle = self.label("", 0, .18, .042,
                                           (.80, .91, 1, 1), parent=self.render2d)
        self.overlay_body = self.label("", 0, -.06, .033,
                                       (.86, .9, .98, 1), parent=self.render2d)
        self.overlay_button = DirectButton(
            parent=self.aspect2d, text="BEGIN ADVENTURE", scale=.052,
            pos=(0, 0, -.39), frameColor=(.96, .67, .28, 1),
            text_fg=(.12, .13, .2, 1), relief=1)
        self.overlay.setBin("fixed", 10)
        self.overlay.setDepthTest(False)
        self.overlay.setDepthWrite(False)
        for node in (self.overlay_title, self.overlay_subtitle,
                     self.overlay_body, self.overlay_button):
            node.setBin("fixed", 20)
            node.setDepthTest(False)
            node.setDepthWrite(False)
        self.hide_overlay()
        self.dialogue_frame = DirectFrame(
            parent=self.aspect2d, frameColor=(.035, .05, .11, .96),
            frameSize=(-1.1, 1.1, -.2, .2), pos=(0, 0, -.60), relief=1)
        self.dialogue_name = self.label("MIRA - GUILD CLERK", 0, -.47, .035,
                                        (1, .79, .37, 1), parent=self.dialogue_frame)
        self.dialogue_text = self.label("", 0, -.59, .033, (1, 1, 1, 1),
                                        parent=self.dialogue_frame)
        self.dialogue_hint = self.label("ENTER / E  TO CONTINUE", 0, -.72, .023,
                                        (.66, .77, .91, 1), parent=self.dialogue_frame)
        self.dialogue_frame.hide()
        self.dialogue_lines = []
        self.hud_nodes = [
            self.hud_frame, self.level_label, self.hp_bar["frame"],
            self.hp_bar["label"], self.mp_bar["frame"], self.mp_bar["label"],
            self.st_bar["frame"], self.st_bar["label"], self.resource_label,
            self.quest_frame, self.quest_kicker, self.quest_title,
            self.quest_detail, self.zone_label, self.controls_label,
            self.toast_label, self.combo_label, self.action_panel,
            *self.crosshair_nodes,
        ]

    def set_hud_visible(self, visible):
        for node in getattr(self, "hud_nodes", []):
            if visible:
                node.show()
            else:
                node.hide()

    def show_overlay(self):
        self.overlay.show()
        self.overlay_title.show()
        self.overlay_subtitle.show()
        self.overlay_body.show()
        self.overlay_button.show()

    def hide_overlay(self):
        self.overlay.hide()
        self.overlay_title.hide()
        self.overlay_subtitle.hide()
        self.overlay_body.hide()
        self.overlay_button.hide()

    def label(self, text, x, z, scale, color, parent=None):
        return DirectLabel(parent=parent or self.aspect2d, text=text,
                           text_scale=scale, text_fg=color,
                           text_align=TextNode.ACenter, frameColor=(0, 0, 0, 0),
                           pos=(x, 0, z))

    def bar(self, x, z, width, color, title, parent=None, height=.035):
        frame = DirectFrame(parent=parent or self.aspect2d,
                            frameColor=(.035, .045, .08, .95),
                            frameSize=(0, width, 0, height),
                            pos=(x, 0, z), relief=1)
        fill = DirectFrame(parent=frame, frameColor=color,
                           frameSize=(.008, width - .008, .004, height - .004),
                           pos=(.003, 0, .002), relief=1)
        label = self.label(title, x - .07, z + .016, .023,
                           (.83, .88, .97, 1), parent=parent or self.aspect2d) if title else None
        return {"frame": frame, "fill": fill, "label": label,
                "x": x, "z": z, "width": width, "height": height}

    def set_bar(self, bar, ratio):
        ratio = clamp(ratio, 0, 1)
        width = bar["width"] * ratio
        bar["fill"]["frameSize"] = (.008, max(.01, width - .008),
                                    .004, bar["height"] - .004)

    def setup_input(self):
        for key in ("w", "a", "s", "d", "shift"):
            self.accept(key, self.key_down, [key])
            self.accept(key + "-up", self.key_up, [key])
        self.accept("arrow_up", self.key_down, ["w"])
        self.accept("arrow_up-up", self.key_up, ["w"])
        self.accept("arrow_down", self.key_down, ["s"])
        self.accept("arrow_down-up", self.key_up, ["s"])
        self.accept("arrow_left", self.key_down, ["a"])
        self.accept("arrow_left-up", self.key_up, ["a"])
        self.accept("arrow_right", self.key_down, ["d"])
        self.accept("arrow_right-up", self.key_up, ["d"])
        self.accept("mouse1", self.primary_click)
        self.accept("mouse3", self.burst_attack)
        self.accept("q", self.burst_attack)
        self.accept("wheel_up", self.zoom_camera, [-1.5])
        self.accept("wheel_down", self.zoom_camera, [1.5])
        self.accept("space", self.dash)
        self.accept("f", self.heal)
        self.accept("e", self.interact)
        self.accept("t", self.buy_potion)
        self.accept("m", self.toggle_map)
        self.accept("i", self.toggle_inventory)
        self.accept("k", self.save_game)
        self.accept("escape", self.pause)
        self.accept("enter", self.advance_dialogue)

    def key_down(self, key):
        self.movement.add(key)

    def key_up(self, key):
        self.movement.discard(key)

    def sync_mouse_capture(self):
        should_capture = self.state == "play"
        if should_capture == self.mouse_captured:
            return
        props = WindowProperties()
        props.setMouseMode(WindowProperties.M_confined if should_capture
                           else WindowProperties.M_absolute)
        props.setCursorHidden(should_capture)
        if hasattr(self.win, "requestProperties"):
            self.win.requestProperties(props)
        self.mouse_captured = should_capture
        self.mouse_look = should_capture
        self.mouse_ignore_next = should_capture
        self.previous_mouse = Vec3(0, 0, 0)
        if should_capture and hasattr(self.win, "movePointer"):
            self.win.movePointer(0, self.win.getXSize() // 2, self.win.getYSize() // 2)

    def zoom_camera(self, amount):
        if self.state == "play":
            self.camera_distance = clamp(self.camera_distance + amount, 10, 25)

    def primary_click(self):
        if self.state == "menu":
            self.overlay_action()
        else:
            self.melee()

    def overlay_action(self):
        if self.state == "menu":
            self.state = "play"
            self.hide_overlay()
            self.set_hud_visible(True)
            self.sounds["music"].play()
            return
        if self.state == "dead":
            self.respawn()
        elif self.state in ("pause", "map", "inventory"):
            self.state = "play"
        elif self.state == "win":
            self.player_x, self.player_y = 25.5, 91.5
            self.show_menu()
            return
        self.hide_overlay()

    def show_menu(self):
        self.state = "menu"
        self.set_hud_visible(False)
        self.boss_label.hide()
        self.boss_bar["frame"].hide()
        self.boss_bar["fill"].hide()
        self.prompt_frame.hide()
        self.prompt_label.hide()
        self.overlay_title["text"] = "FRONTIER GATE"
        self.overlay_subtitle["text"] = "A HAND-CRAFTED ANIME ACTION RPG"
        self.overlay_body["text"] = (
            "Explore a living island. Master your blade. Face the Ancient Guardian.\n\n"
            "7 regions  |  6 guild contracts  |  elite hunts  |  one final boss\n\n"
            "WASD move   Shift sprint   Mouse aim (locked in-game)   Scroll zoom\n"
            "Left-click slash   "
            "Q / Right-click burst   Space dash   F potion   E interact")
        self.overlay_button["text"] = "BEGIN ADVENTURE"
        self.show_overlay()

    def pause(self):
        if self.state == "dialogue":
            self.advance_dialogue()
        elif self.state == "play":
            self.state = "pause"
            self.overlay_title["text"] = "PAUSED"
            self.overlay_subtitle["text"] = "THE FRONTIER CAN WAIT"
            self.overlay_body["text"] = (
                "K  Save journey\n\nI  Inventory       M  Field map\n\n"
                "Esc to return to the island")
            self.overlay_button["text"] = "RESUME"
            self.show_overlay()
        elif self.state in ("pause", "map", "inventory"):
            self.state = "play"
            self.hide_overlay()

    def toggle_map(self):
        if self.state not in ("play", "map"):
            return
        if self.state == "map":
            self.state = "play"
            self.hide_overlay()
        else:
            self.state = "map"
            self.overlay_title["text"] = "FIELD MAP"
            self.overlay_subtitle["text"] = zone_at(self.player_x, self.player_y).upper()
            self.overlay_body["text"] = self.map_text()
            self.overlay_button["text"] = "CLOSE MAP"
            self.show_overlay()

    def map_text(self):
        names = [name for name, *_ in ZONES]
        lines = []
        for name in names:
            x1, y1, x2, y2 = next(bounds for zname, bounds, _ in ZONES if zname == name)
            px = clamp((self.player_x - x1) / (x2 - x1), 0, 1)
            py = clamp((self.player_y - y1) / (y2 - y1), 0, 1)
            marker = "  [YOU]" if px < 1 and py < 1 and x1 <= self.player_x <= x2 and y1 <= self.player_y <= y2 else ""
            lines.append(f"{name:<28}  {x1:>3.0f},{y1:>3.0f}{marker}")
        return "ISLAND REGION REGISTER\n\n" + "\n".join(lines) + "\n\nE Mira  |  I Inventory  |  K Save"

    def toggle_inventory(self):
        if self.state not in ("play", "inventory"):
            return
        if self.state == "inventory":
            self.state = "play"
            self.hide_overlay()
        else:
            self.state = "inventory"
            self.overlay_title["text"] = "FIELD KIT"
            self.overlay_subtitle["text"] = f"LEVEL {self.level}  |  {self.xp} XP  |  {self.gold} GOLD"
            self.overlay_body["text"] = (
                f"Health potion                       {self.potions} carried\n"
                f"Spirit energy                      {int(self.mp)}/{self.max_mp}\n"
                f"Spirit Blade                       {'Tempered' if self.level >= 3 else 'Guild issue'}\n"
                f"Relics                             {', '.join(self.relics) or 'None'}\n\n"
                "Relics from elite hunts strengthen your attacks and vitality.\n"
                "F uses a potion. K saves your current journey.")
            self.overlay_button["text"] = "CLOSE"
            self.show_overlay()

    def advance_dialogue(self):
        if self.state == "menu":
            self.overlay_action()
            return
        if self.state != "dialogue":
            return
        if self.dialogue_lines:
            self.dialogue_lines.pop(0)
        if self.dialogue_lines:
            self.dialogue_text["text"] = self.dialogue_lines[0]
        else:
            self.dialogue_frame.hide()
            self.state = "play"

    def start_dialogue(self, lines):
        self.dialogue_lines = list(lines)
        self.dialogue_name["text"] = "MIRA - FRONTIER GUILD"
        self.dialogue_text["text"] = self.dialogue_lines[0]
        self.dialogue_frame.show()
        self.state = "dialogue"
        self.play_sound("quest")

    def interact(self):
        if self.state == "dialogue":
            self.advance_dialogue()
            return
        if self.state != "play":
            return
        if distance((self.player_x, self.player_y), (25.5, 84.5)) < 5.0:
            if self.quest_status == "ready":
                self.turn_in_quest()
            elif self.quest_status == "available":
                self.offer_quest()
            elif self.quest_status == "active":
                title, kind, required, xp, gold, objective = QUESTS[self.quest_index]
                self.start_dialogue([
                    f"Mira: {title} is still in progress.",
                    f"Guild record: {self.quest_progress} of {required}. {objective}",
                ])
            else:
                self.start_dialogue(["Good work out there, hero. The frontier is safer because of you."])
            return
        if distance((self.player_x, self.player_y), (37, 93)) < 4.5:
            self.start_dialogue(["Tolo: Keep your blade sharp. A good potion is cheaper than a funeral."])
            return
        self.toast("No one nearby to talk to.")

    def buy_potion(self):
        if self.state != "play" or distance((self.player_x, self.player_y), (37, 93)) >= 5:
            return
        if self.gold < 20:
            self.toast("A potion costs 20 gold.")
            return
        if self.potions >= 9:
            self.toast("Your potion satchel is full.")
            return
        self.gold -= 20
        self.potions += 1
        self.play_sound("quest")
        self.toast("Potion purchased  |  -20 gold")

    def offer_quest(self):
        if self.quest_index >= len(QUESTS):
            self.start_dialogue(["Mira: You have done everything the Guild could ask. Thank you."])
            return
        title, target, count, xp, gold, objective = QUESTS[self.quest_index]
        self.quest_status = "active"
        self.quest_progress = 0
        self.start_dialogue([
            "Mira: " + ("Welcome, traveler. The frontier needs your help."
                        if self.quest_index == 0 else "A new contract, if you are ready."),
            f"Contract: {title}. {objective}",
            "Mira: Watch the enemy's tell, then dash through the strike. Come back when it's done.",
        ])

    def turn_in_quest(self):
        if self.quest_index >= len(QUESTS):
            return
        title, target, count, xp, gold, objective = QUESTS[self.quest_index]
        self.gold += gold
        self.xp += xp
        self.quest_index += 1
        self.quest_status = "available"
        self.quest_progress = 0
        self.level_up_check()
        if self.quest_index == 6:
            self.show_toast("The Guardian's seal is broken. Find the ruins.")
            self.play_sound("quest")
            return
        self.start_dialogue([
            f"Mira: {title} complete. Here is your reward: {gold} gold and {xp} experience.",
            "Mira: I have another contract whenever you're ready.",
        ])

    def level_up_check(self):
        threshold = 90 + self.level * 45
        if self.xp >= threshold:
            self.xp -= threshold
            self.level += 1
            self.max_hp += 15
            self.max_mp += 8
            self.hp = self.max_hp
            self.mp = self.max_mp
            self.toast(f"Level {self.level}  |  Vitality and spirit increased")
            self.play_sound("quest")

    def melee(self):
        if self.state != "play" or self.attack_cd > 0:
            return
        self.facing = math.radians(90 - self.camera_yaw)
        self.update_player_transform()
        self.attack_cd = .34
        self.attack_anim_timer = .30
        self.combo = (self.combo % 3) + 1
        self.combo_timer = 1.05
        self.sword.setH(-35 if self.combo == 2 else 32)
        self.play_sound("slash")
        hit_range = 5.6 if self.combo == 3 else 4.8
        targets = []
        for enemy in self.enemy_states:
            if enemy.dead or not self.enemy_is_active(enemy):
                continue
            dx, dy = enemy.x - self.player_x, enemy.y - self.player_y
            dist = math.hypot(dx, dy)
            dot = 1 if dist < .01 else (dx * math.cos(self.facing) + dy * math.sin(self.facing)) / dist
            if dist < hit_range and dot > .35:
                targets.append((dist, enemy))
        targets.sort(key=lambda target: target[0])
        for _, enemy in targets[:3 if self.combo == 3 else 1]:
            relic_bonus = (1.12 if "Alpha Fang" in self.relics else 1)
            relic_bonus *= (1.10 if "War Chief Insignia" in self.relics else 1)
            damage = ((25 + self.level * 4) * relic_bonus
                      * (1.55 if self.combo == 3 else 1))
            self.hit_enemy(enemy, damage)
        self.spawn_slash_vfx()
        self.combo_label["text"] = f"{self.combo}  HIT" if self.combo > 1 else ""

    def spawn_slash_vfx(self):
        for i in range(9):
            angle = self.facing - .95 + i * .2375
            pos = Point3(self.player_x + math.cos(angle) * 2.3,
                         self.player_y + math.sin(angle) * 2.3, 1.65)
            spark = self.sphere(self.effects, "slash-spark", pos,
                                (.18, .18, .18),
                                (0.45, .9, 1, .95) if i % 2 else (1, .88, .53, 1))
            velocity = Vec3(math.cos(angle) * 2.8, math.sin(angle) * 2.8, .55)
            self.particles.append((spark, velocity, .28))

    def burst_attack(self):
        if self.state != "play" or self.burst_cd > 0 or self.mp < 28:
            return
        self.mp -= 28
        self.burst_cd = 2.4
        self.play_sound("burst")
        for enemy in self.enemy_states:
            if not enemy.dead and self.enemy_is_active(enemy) and distance(
                    (self.player_x, self.player_y), (enemy.x, enemy.y)) < 11:
                bonus = 1.15 if "Monarch Core" in self.relics else 1
                self.hit_enemy(enemy, (56 + self.level * 5) * bonus)
        ring = self.sphere(self.effects, "anime-burst", (self.player_x, self.player_y, 1.05),
                           (.3, .3, .22), (.31, .83, 1, .45))
        ring.setTransparency(TransparencyAttrib.MAlpha)
        self.particles.append((ring, Vec3(0, 0, 0), .46, True))
        for i in range(32):
            angle = i * math.tau / 32
            pos = Point3(self.player_x, self.player_y, .9)
            spark = self.sphere(self.effects, "spirit-particle", pos,
                                (.14, .14, .14), (0.38, .85, 1, 1))
            velocity = Vec3(math.cos(angle) * random.uniform(5, 10),
                            math.sin(angle) * random.uniform(5, 10),
                            random.uniform(.4, 2.5))
            self.particles.append((spark, velocity, .55))
        self.shake(0.25, 0.4)

    def hit_enemy(self, enemy, damage):
        enemy.hp -= damage
        enemy.hitstun = .28 if self.combo == 3 else .16
        enemy.windup = 0
        enemy.cooldown = max(enemy.cooldown, .3)
        dx, dy = enemy.x - self.player_x, enemy.y - self.player_y
        distance_to_player = math.hypot(dx, dy)
        if distance_to_player > .01 and enemy.kind != "golem":
            knockback = 1.25 if self.combo == 3 else .55
            enemy.x += dx / distance_to_player * knockback
            enemy.y += dy / distance_to_player * knockback
            enemy.root.setPos(enemy.x, enemy.y, .34)
        enemy.root.setColorScale(2, 1.35, 1.35, 1)
        self.crosshair_hit_timer = .16
        self.shake(.08, .14)
        self.play_sound("impact")
        self.toast(f"{ENEMIES[enemy.kind]['name']}  -{int(damage)}")
        if enemy.hp < enemy.max_hp:
            enemy.health_back.show()
            enemy.health_fill.show()
        ratio = max(0, enemy.hp / enemy.max_hp)
        enemy.health_fill.setSx(max(.03, 1.95 * ratio / 2))
        enemy.health_fill.setX(enemy.x - (1 - ratio) * .98)
        if enemy.hp <= 0:
            self.kill_enemy(enemy)

    def kill_enemy(self, enemy):
        enemy.dead = True
        enemy.root.hide()
        enemy.health_back.hide()
        enemy.health_fill.hide()
        data = ENEMIES[enemy.kind]
        self.gold += random.randint(*data["gold"])
        self.xp += data["xp"]
        self.quest_kill(enemy.kind)
        if enemy.leader:
            relics = {
                "slime": "Monarch Core",
                "wolf": "Alpha Fang",
                "goblin": "War Chief Insignia",
                "archer": "Bonecaller Sigil",
            }
            relic = relics.get(enemy.kind)
            if relic and relic not in self.relics:
                self.relics.append(relic)
            if enemy.kind == "archer" and "Bonecaller Sigil" not in self.relics:
                self.max_mp += 15
                self.mp = min(self.max_mp, self.mp + 15)
            self.gold += 80
            self.toast("Elite defeated  |  Relic found  |  +80 gold")
        if enemy.kind == "golem":
            if "Guardian Heart" not in self.relics:
                self.relics.append("Guardian Heart")
                self.max_hp += 20
                self.hp = min(self.max_hp, self.hp + 20)
            self.quest_status = "done"
            self.state = "win"
            self.overlay_title["text"] = "FRONTIER SAVED"
            self.overlay_subtitle["text"] = "THE ANCIENT GUARDIAN HAS FALLEN"
            self.overlay_body["text"] = (
                "You answered the Guild's call and brought peace to the island.\n"
                f"Level {self.level}     {self.gold} gold     {int(self.xp)} experience\n\n"
                "The road home is waiting.")
            self.overlay_button["text"] = "RETURN TO THE VILLAGE"
            self.show_overlay()
            self.play_sound("quest")
        self.level_up_check()

    def quest_kill(self, kind):
        if self.quest_status != "active" or self.quest_index >= len(QUESTS):
            return
        _, target, required, _, _, _ = QUESTS[self.quest_index]
        if target != kind:
            return
        self.quest_progress += 1
        if self.quest_progress >= required:
            self.quest_status = "ready"
            self.toast("Contract complete. Return to Mira.")
            self.play_sound("quest")

    def enemy_is_active(self, enemy):
        if enemy.kind == "golem":
            return self.quest_index >= 6 and self.quest_status != "done"
        return True

    def dash(self):
        if self.state == "menu":
            self.overlay_action()
            return
        if self.state != "play" or self.dash_cd > 0 or self.stamina < 18:
            return
        self.dash_cd = .95
        self.dash_timer = .20
        self.invulnerability = .35
        self.stamina -= 18
        self.play_sound("slash")
        for i in range(5):
            x = self.player_x - math.cos(self.facing) * i * .45
            y = self.player_y - math.sin(self.facing) * i * .45
            node = self.sphere(self.effects, "dash-afterimage", (x, y, 1.15),
                               (.42, .34, .67), (.44, .79, 1, .36))
            node.setTransparency(TransparencyAttrib.MAlpha)
            self.particles.append((node, Vec3(0, 0, .1), .25))

    def heal(self):
        if self.state != "play":
            return
        if self.potions <= 0:
            self.toast("No potions left.")
            return
        if self.hp >= self.max_hp:
            self.toast("Health is already full.")
            return
        self.potions -= 1
        self.hp = min(self.max_hp, self.hp + 48)
        self.play_sound("heal")
        self.toast("Potion used  |  +48 HP")

    def enemy_update(self, dt):
        for enemy in self.enemy_states:
            if enemy.dead:
                continue
            if not self.enemy_is_active(enemy):
                enemy.root.hide()
                enemy.health_back.hide()
                enemy.health_fill.hide()
                continue
            enemy.root.show()
            enemy.phase += dt
            enemy.cooldown -= dt
            if enemy.hitstun > 0:
                enemy.hitstun = max(0, enemy.hitstun - dt)
                continue
            dist = distance((self.player_x, self.player_y), (enemy.x, enemy.y))
            aggro = 35 if enemy.kind != "golem" else 48
            if dist < aggro:
                angle = math.atan2(self.player_y - enemy.y, self.player_x - enemy.x)
                enemy.root.setH(-math.degrees(angle) + 90)
                if enemy.windup > 0:
                    enemy.windup -= dt
                    if enemy.kind == "golem":
                        enemy.root.setColorScale(1.25, .65, .55, 1)
                    if enemy.windup <= 0 and not enemy.attack_landed:
                        enemy.attack_landed = True
                        if enemy.kind == "archer":
                            self.fire_arrow(enemy, angle)
                        else:
                            strike_range = 8.2 if enemy.kind == "golem" else 4.4
                            if dist < strike_range and self.invulnerability <= 0:
                                damage = ENEMIES[enemy.kind]["damage"]
                                if enemy.kind == "golem" and enemy.hp / enemy.max_hp < .35:
                                    damage = int(damage * 1.4)
                                self.hp = max(0, self.hp - damage)
                                self.invulnerability = .7
                                self.toast(f"-{damage} HP")
                                self.play_sound("impact")
                                self.shake(.2, .3)
                            if enemy.kind == "golem":
                                self.spawn_ground_wave(enemy.x, enemy.y)
                    continue
                enemy.root.clearColorScale()
                if enemy.kind == "archer":
                    if dist > 17:
                        enemy.x += math.cos(angle) * ENEMIES["archer"]["speed"] * dt
                        enemy.y += math.sin(angle) * ENEMIES["archer"]["speed"] * dt
                        enemy.root.setPos(enemy.x, enemy.y, .34)
                    elif dist < 9:
                        enemy.x -= math.cos(angle) * ENEMIES["archer"]["speed"] * dt
                        enemy.y -= math.sin(angle) * ENEMIES["archer"]["speed"] * dt
                        enemy.root.setPos(enemy.x, enemy.y, .34)
                    elif enemy.cooldown <= 0:
                        enemy.windup = .82
                        enemy.attack_landed = False
                        enemy.cooldown = 2.1
                elif dist > (4.4 if enemy.kind != "golem" else 8):
                    speed = ENEMIES[enemy.kind]["speed"] * (1.1 if enemy.leader else 1)
                    if enemy.kind == "golem" and enemy.hp / enemy.max_hp < .35:
                        speed *= 1.35
                    enemy.x += math.cos(angle) * speed * dt
                    enemy.y += math.sin(angle) * speed * dt
                    enemy.root.setPos(enemy.x, enemy.y, .34)
                elif enemy.cooldown <= 0:
                    enemy.windup = .65 if enemy.kind == "golem" else .45
                    enemy.attack_landed = False
                    enemy.cooldown = 1.75 if enemy.kind == "golem" else 1.35
            else:
                enemy.root.clearColorScale()
            if enemy.hp < enemy.max_hp:
                enemy.health_back.setPos(enemy.x, enemy.y, 7.3 if enemy.kind == "golem" else 4.7)
                ratio = max(.01, enemy.hp / enemy.max_hp)
                enemy.health_fill.setPos(enemy.x - (1 - ratio) * .98, enemy.y - .08,
                                         7.32 if enemy.kind == "golem" else 4.71)
                enemy.health_fill.setSx(max(.03, ratio))

    def fire_arrow(self, enemy, angle):
        direction = Vec3(math.cos(angle), math.sin(angle), 0).normalized()
        node = self.sphere(self.effects, "bone-arrow-projectile",
                           (enemy.x, enemy.y, 1.75), (.15, .15, .15),
                           (.77, .87, 1, 1))
        node.setLightOff(1)
        self.projectiles.append([node, enemy.x, enemy.y, direction.x * 17,
                                 direction.y * 17, 3.0])

    def update_projectiles(self, dt):
        active = []
        for node, x, y, vx, vy, life in self.projectiles:
            x += vx * dt
            y += vy * dt
            life -= dt
            node.setPos(x, y, 1.75)
            if distance((x, y), (self.player_x, self.player_y)) < 1.0:
                if self.invulnerability <= 0:
                    damage = ENEMIES["archer"]["damage"]
                    self.hp = max(0, self.hp - damage)
                    self.invulnerability = .6
                    self.toast(f"Bone arrow  -{damage} HP")
                    self.play_sound("impact")
                node.removeNode()
            elif life <= 0 or x < 0 or x > 270 or y < 0 or y > 210:
                node.removeNode()
            else:
                active.append([node, x, y, vx, vy, life])
        self.projectiles = active

    def spawn_ground_wave(self, x, y):
        for i in range(20):
            angle = math.tau * i / 20
            node = self.sphere(self.effects, "shockwave-fragment",
                               (x + math.cos(angle) * 1.5,
                                y + math.sin(angle) * 1.5, .35),
                               (.28, .28, .18), (1, .34, .22, .94))
            node.setTransparency(TransparencyAttrib.MAlpha)
            velocity = Vec3(math.cos(angle) * 3.8, math.sin(angle) * 3.8, .1)
            self.particles.append((node, velocity, .5))

    def shake(self, amount, duration):
        self.camera_shake = max(getattr(self, "camera_shake", 0), amount)
        self.camera_shake_time = duration

    def update_player_transform(self):
        self.player_root.setPos(self.player_x, self.player_y, .34)
        self.player_root.setH(-math.degrees(self.facing) + 90)

    def update_camera(self, dt):
        if self.mouse_look:
            if self.mouseWatcherNode.hasMouse():
                mouse = self.mouseWatcherNode.getMouse()
                if self.mouse_ignore_next:
                    self.mouse_ignore_next = False
                else:
                    previous = getattr(self, "previous_mouse", Vec3(0, 0, 0))
                    self.camera_yaw += (mouse.x - previous.x) * 150
                    self.camera_pitch = clamp(
                        self.camera_pitch - (mouse.y - previous.y) * 90, 14, 48
                    )
                centered = False
                if hasattr(self.win, "movePointer"):
                    centered = self.win.movePointer(
                        0, self.win.getXSize() // 2, self.win.getYSize() // 2
                    )
                self.previous_mouse = Vec3(0, 0, 0) if centered else mouse
            else:
                self.mouse_ignore_next = True
        angle = math.radians(self.camera_yaw)
        pitch = math.radians(self.camera_pitch)
        horizontal = self.camera_distance * math.cos(pitch)
        forward_x, forward_y = math.sin(angle), math.cos(angle)
        right_x, right_y = math.cos(angle), -math.sin(angle)
        aim_ahead = 3.0
        target_x = self.player_x + forward_x * aim_ahead
        target_y = self.player_y + forward_y * aim_ahead
        target_z = 1.65
        camera_pos = Vec3(
            self.player_x - forward_x * horizontal + right_x * 1.5,
            self.player_y - forward_y * horizontal + right_y * 1.5,
            target_z + (horizontal + aim_ahead) * math.tan(pitch),
        )
        if getattr(self, "camera_shake_time", 0) > 0:
            self.camera_shake_time -= dt
            amount = self.camera_shake
            camera_pos += Vec3(random.uniform(-amount, amount),
                               random.uniform(-amount, amount), 0)
            self.camera_shake *= .92
        if not self.camera_initialized:
            self.camera.setPos(camera_pos)
            self.camera_initialized = True
        else:
            blend = 1 - math.exp(-12 * dt)
            self.camera.setPos(self.camera.getPos() +
                               (camera_pos - self.camera.getPos()) * blend)
        self.camera.lookAt(Point3(target_x, target_y, target_z))

    def update(self, task):
        dt = min(ClockObject.getGlobalClock().getDt(), 1 / 20)
        if not hasattr(self, "hp"):
            return task.cont
        self.sync_mouse_capture()
        self.elapsed += dt
        if self.state == "play":
            self.update_play(dt)
        self.update_camera(dt)
        self.update_hud(dt)
        return task.cont

    def update_play(self, dt):
        if self.toast_timer > 0:
            self.toast_timer -= dt
            if self.toast_timer <= 0:
                self.toast_label["text"] = ""
        self.attack_cd = max(0, self.attack_cd - dt)
        self.burst_cd = max(0, self.burst_cd - dt)
        self.dash_cd = max(0, self.dash_cd - dt)
        self.dash_timer = max(0, self.dash_timer - dt)
        self.invulnerability = max(0, self.invulnerability - dt)
        self.combo_timer = max(0, self.combo_timer - dt)
        self.attack_anim_timer = max(0, self.attack_anim_timer - dt)
        self.crosshair_hit_timer = max(0, self.crosshair_hit_timer - dt)
        if self.combo_timer == 0:
            self.combo_label["text"] = ""

        forward = (1 if "w" in self.movement else 0) - (1 if "s" in self.movement else 0)
        side = (1 if "d" in self.movement else 0) - (1 if "a" in self.movement else 0)
        vector = Vec3(0, 0, 0)
        if forward or side:
            angle = math.radians(self.camera_yaw)
            vector.x = side * math.cos(angle) + forward * math.sin(angle)
            vector.y = -side * math.sin(angle) + forward * math.cos(angle)
            if vector.lengthSquared() > 0:
                vector.normalize()
                self.facing = math.atan2(vector.y, vector.x)
                sprint = "shift" in self.movement and self.stamina > 0
                speed = 13.8 if sprint else 8.3
                if self.dash_timer > 0:
                    speed = 30
                self.player_x += vector.x * speed * dt
                self.player_y += vector.y * speed * dt
                if sprint:
                    self.stamina = max(0, self.stamina - 29 * dt)
        if "shift" not in self.movement or not (forward or side):
            self.stamina = min(self.max_stamina, self.stamina + 19 * dt)
        self.player_x = clamp(self.player_x, 3, 267)
        self.player_y = clamp(self.player_y, 3, 207)
        self.mp = min(self.max_mp, self.mp + 5.5 * dt)
        self.hp = min(self.max_hp, self.hp + .18 * dt)
        self.update_player_transform()

        if self.attack_anim_timer > 0:
            progress = 1 - self.attack_anim_timer / .30
            swing = -100 + 200 * progress
            if self.combo == 2:
                swing = 100 - 200 * progress
            self.sword.setH(swing)
            self.sword.setP(-24 * math.sin(progress * math.pi))
        else:
            self.sword.setH(0)
            self.sword.setP(0)
        self.marker.setZ(3.55 + math.sin(self.elapsed * 3) * .17)
        for petal, phase, speed, radius in self.petals:
            angle = self.elapsed * speed + phase
            petal.setPos(self.player_x + math.cos(angle) * radius,
                         self.player_y + math.sin(angle * .83) * radius,
                         2.8 + math.sin(angle * 1.4) * 1.8)
            petal.setR(self.elapsed * 95 + phase * 25)
        self.enemy_update(dt)
        self.update_projectiles(dt)
        self.update_particles(dt)
        self.auto_save_timer += dt
        if self.auto_save_timer > 65:
            self.auto_save_timer = 0
            self.save_game(False)
        if self.hp <= 0:
            self.state = "dead"
            self.gold = int(self.gold * .9)
            self.player_x, self.player_y = 25.5, 91.5
            self.overlay_title["text"] = "YOU FELL"
            self.overlay_subtitle["text"] = "10% of your gold was lost"
            self.overlay_body["text"] = "The Guild brought you back to Dawn Village.\n"
            self.overlay_button["text"] = "RETURN TO THE VILLAGE"
            self.show_overlay()

    def update_particles(self, dt):
        active = []
        for entry in self.particles:
            node, velocity, life, *special = entry
            life -= dt
            if life <= 0:
                node.removeNode()
                continue
            if special:
                factor = 1 + dt * 6
                node.setScale(node.getSx() * factor, node.getSy() * factor,
                              node.getSz() * factor)
                node.setColorScale(1, 1, 1, max(.02, life / .46))
            else:
                node.setPos(node.getPos() + velocity * dt)
                node.setColorScale(1, 1, 1, clamp(life / .55, 0, 1))
            active.append((node, velocity, life, *special))
        self.particles = active

    def update_hud(self, dt):
        crosshair_color = ((1, .48, .30, 1) if self.crosshair_hit_timer > 0
                           else (.74, .94, 1, .95))
        for part in self.crosshair_nodes:
            part["frameColor"] = crosshair_color
        self.action_labels["burst"]["text"] = (
            f"Q  BURST  {self.burst_cd:.1f}s" if self.burst_cd > 0
            else "Q  BURST")
        self.action_labels["dash"]["text"] = (
            f"SPACE  DASH  {self.dash_cd:.1f}s" if self.dash_cd > 0
            else "SPACE  DASH")
        self.action_labels["heal"]["text"] = f"F  HEAL x{self.potions}"
        self.action_frames["burst"]["frameColor"] = (
            self.action_ready_colors["burst"]
            if self.burst_cd <= 0 and self.mp >= 28 else (.07, .08, .12, .98))
        self.action_frames["dash"]["frameColor"] = (
            self.action_ready_colors["dash"]
            if self.dash_cd <= 0 and self.stamina >= 18 else (.07, .08, .12, .98))
        self.action_frames["heal"]["frameColor"] = (
            self.action_ready_colors["heal"] if self.potions > 0
            else (.07, .08, .12, .98))
        self.hp_bar["fill"]["frameColor"] = color4((255, 70, 104)) if self.hp / self.max_hp > .28 else color4((255, 42, 56))
        self.set_bar(self.hp_bar, self.hp / self.max_hp)
        self.set_bar(self.mp_bar, self.mp / self.max_mp)
        self.set_bar(self.st_bar, self.stamina / self.max_stamina)
        self.level_label["text"] = f"LV {self.level}  |  DAWN BLADE"
        self.resource_label["text"] = f"Gold {self.gold}   |   Potions {self.potions}"
        zone = zone_at(self.player_x, self.player_y)
        self.zone_label["text"] = zone.upper()

        if self.quest_index < len(QUESTS):
            title, kind, required, xp, gold, objective = QUESTS[self.quest_index]
            self.quest_title["text"] = title.upper()
            if self.quest_status == "active":
                detail = f"{objective}  [{self.quest_progress}/{required}]"
            elif self.quest_status == "ready":
                detail = "Contract complete - return to Mira."
            else:
                detail = "Talk to Mira in Dawn Village to accept."
            self.quest_detail["text"] = detail
        else:
            self.quest_title["text"] = "FRONTIER CHAMPION"
            self.quest_detail["text"] = "The island is at peace."

        mira_dist = distance((self.player_x, self.player_y), (25.5, 84.5))
        smith_dist = distance((self.player_x, self.player_y), (37, 93))
        if mira_dist < 6:
            self.prompt_label["text"] = ("E  CLAIM QUEST REWARD" if self.quest_status == "ready"
                                          else "E  TALK TO MIRA")
            self.prompt_label.show()
            self.prompt_frame.show()
        elif smith_dist < 5:
            self.prompt_label["text"] = "E  TALK   |   T  BUY POTION (20G)"
            self.prompt_label.show()
            self.prompt_frame.show()
        else:
            self.prompt_label.hide()
            self.prompt_frame.hide()

        boss = next((e for e in self.enemy_states if e.kind == "golem"), None)
        if boss and self.enemy_is_active(boss) and not boss.dead and \
                distance((self.player_x, self.player_y), (boss.x, boss.y)) < 48:
            self.boss_label.show()
            self.boss_bar["frame"].show()
            self.boss_bar["fill"].show()
            self.set_bar(self.boss_bar, boss.hp / boss.max_hp)
        else:
            self.boss_label.hide()
            self.boss_bar["frame"].hide()
            self.boss_bar["fill"].hide()

    def toast(self, text):
        self.toast_label["text"] = text
        self.toast_timer = 2.5

    def save_game(self, notify=True):
        data = {
            "version": 1,
            "player": {"x": self.player_x, "y": self.player_y},
            "stats": {"hp": self.hp, "mp": self.mp, "stamina": self.stamina,
                      "level": self.level, "xp": self.xp, "gold": self.gold,
                      "potions": self.potions},
            "quest": {"index": self.quest_index, "progress": self.quest_progress,
                      "status": self.quest_status},
            "relics": self.relics,
            "defeated": [e.kind + ":" + str(i) for i, e in enumerate(self.enemy_states) if e.dead],
        }
        try:
            SAVE_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError as error:
            self.toast(f"Save failed: {error}")
            return
        if notify:
            self.toast("Journey saved.")

    def load_game(self):
        if not SAVE_PATH.exists():
            return
        try:
            data = json.loads(SAVE_PATH.read_text(encoding="utf-8"))
            player = data["player"]
            stats = data["stats"]
            quest = data["quest"]
            self.player_x = clamp(float(player["x"]), 3, 267)
            self.player_y = clamp(float(player["y"]), 3, 207)
            self.level = int(clamp(int(stats["level"]), 1, 100))
            self.max_hp = 100 + 15 * (self.level - 1)
            self.max_mp = 100 + 8 * (self.level - 1)
            self.hp = clamp(float(stats["hp"]), 0, self.max_hp)
            self.mp = clamp(float(stats["mp"]), 0, self.max_mp)
            self.stamina = clamp(float(stats["stamina"]), 0, self.max_stamina)
            self.xp = max(0, float(stats["xp"]))
            self.gold = max(0, int(stats["gold"]))
            self.potions = max(0, int(stats["potions"]))
            self.quest_index = int(clamp(int(quest["index"]), 0, len(QUESTS)))
            self.quest_progress = max(0, int(quest["progress"]))
            self.quest_status = quest["status"] if quest["status"] in (
                "available", "active", "ready", "done") else "available"
            if self.quest_index >= len(QUESTS):
                self.quest_status = "done"
            self.relics = list(dict.fromkeys(
                item for item in data.get("relics", [])
                if item in ("Monarch Core", "Alpha Fang", "War Chief Insignia",
                            "Bonecaller Sigil", "Guardian Heart")
            ))
            if "Guardian Heart" in self.relics:
                self.max_hp += 20
            if "Bonecaller Sigil" in self.relics:
                self.max_mp += 15
            self.hp = min(self.hp, self.max_hp)
            self.mp = min(self.mp, self.max_mp)
            defeated = set(data.get("defeated", []))
            for i, enemy in enumerate(self.enemy_states):
                if enemy.kind + ":" + str(i) in defeated:
                    enemy.dead = True
                    enemy.root.hide()
                    enemy.health_back.hide()
                    enemy.health_fill.hide()
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            self.toast("Save file could not be loaded; starting a new journey.")

    def respawn(self):
        self.hp = self.max_hp
        self.mp = self.max_mp
        self.player_x, self.player_y = 25.5, 91.5
        self.state = "play"
        self.hide_overlay()


if __name__ == "__main__":
    game = FrontierGate()
    game.run()
