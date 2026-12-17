# CityKit - material slots and palettes (pure data)
# Every CityKit element references a slot material "CK <Name>". Palettes recolor slots in one pass,
# so the whole city changes look instantly (e.g. massing grey -> Chefchaouen blue).

SLOTS = [
    # key, Revit material name, massing colour
    ('wall1', 'CK Wall V1', (236, 236, 232)), ('wall2', 'CK Wall V2', (232, 232, 228)),
    ('wall3', 'CK Wall V3', (238, 237, 233)), ('wall4', 'CK Wall V4', (230, 230, 226)),
    ('wall5', 'CK Wall V5', (234, 234, 230)), ('wall6', 'CK Wall V6', (228, 228, 224)),
    ('wall7', 'CK Wall V7', (240, 240, 236)), ('wall8', 'CK Wall V8', (226, 226, 222)),
    ('plinth', 'CK Wall Plinth', (215, 215, 210)), ('trim', 'CK Trim', (245, 245, 242)),
    ('struct', 'CK Structure Masonry', (182, 182, 178)), ('slab', 'CK Structure Slab', (196, 196, 192)),
    ('concrete', 'CK Concrete', (185, 185, 182)), ('steel', 'CK Steel', (120, 124, 130)),
    ('roof_flat', 'CK Roof Terrace', (226, 226, 221)), ('roof_tile', 'CK Roof Tile', (205, 200, 196)),
    ('roof_tile_green', 'CK Roof Tile Green', (200, 206, 200)), ('dome', 'CK Dome', (242, 242, 238)),
    ('door', 'CK Door Wood', (150, 150, 150)), ('door_frame', 'CK Door Frame', (212, 212, 212)),
    ('win_frame', 'CK Window Frame', (212, 212, 212)), ('glass', 'CK Glass', (70, 80, 90)),
    ('iron', 'CK Iron', (45, 45, 48)), ('shutter', 'CK Shutter', (170, 170, 170)),
    ('ground', 'CK Ground', (206, 200, 190)), ('grass', 'CK Grass', (172, 190, 150)),
    ('forest', 'CK Forest Floor', (140, 160, 120)), ('farm', 'CK Farmland', (192, 186, 150)),
    ('scrub', 'CK Scrub', (166, 170, 140)), ('rock', 'CK Rock', (172, 166, 156)),
    ('sand', 'CK Sand', (216, 206, 182)), ('cemetery', 'CK Cemetery', (210, 208, 200)),
    ('road', 'CK Road', (118, 118, 120)), ('street', 'CK Street Paving', (186, 186, 186)),
    ('steps', 'CK Steps', (200, 200, 200)), ('riser', 'CK Steps Riser', (236, 236, 236)),
    ('plaza', 'CK Plaza Paving', (210, 205, 196)), ('curb', 'CK Curb', (180, 180, 180)),
    ('water', 'CK Water', (92, 132, 150)),
    ('leaf1', 'CK Foliage 1', (120, 146, 96)), ('leaf2', 'CK Foliage 2', (104, 132, 86)),
    ('leaf3', 'CK Foliage 3', (132, 150, 110)), ('trunk', 'CK Trunk', (112, 94, 76)),
    ('palm', 'CK Palm Frond', (124, 152, 86)),
    ('pot1', 'CK Pot 1', (180, 120, 90)), ('pot2', 'CK Pot 2', (200, 180, 90)),
    ('pot3', 'CK Pot 3', (190, 110, 140)), ('pot4', 'CK Pot 4', (90, 160, 110)),
    ('earth', 'CK Earth Wall', (190, 150, 115)), ('stone', 'CK Stone', (172, 162, 150)),
    ('metal', 'CK Metal', (150, 150, 150)), ('lamp', 'CK Lamp', (250, 240, 210)),
    ('zellige', 'CK Zellige', (70, 130, 110)), ('context', 'CK Context', (236, 236, 232)),
    ('ochre', 'CK Ochre Accent', (200, 160, 110)),
    # street life (vendors, cafes, street art)
    ('tx_red', 'CK Textile Red', (178, 34, 34)), ('tx_orange', 'CK Textile Orange', (220, 110, 30)),
    ('tx_yellow', 'CK Textile Yellow', (232, 190, 40)), ('tx_green', 'CK Textile Green', (40, 130, 70)),
    ('tx_blue', 'CK Textile Blue', (40, 80, 170)), ('tx_white', 'CK Textile White', (235, 232, 222)),
    ('tx_black', 'CK Textile Black', (34, 32, 34)), ('tx_purple', 'CK Textile Purple', (110, 50, 130)),
    ('tx_pink', 'CK Textile Pink', (220, 90, 140)), ('tx_teal', 'CK Textile Teal', (30, 140, 150)),
    ('straw', 'CK Straw', (205, 170, 105)), ('leather', 'CK Leather', (120, 72, 40)),
    ('leather_red', 'CK Leather Red', (150, 45, 35)), ('leather_tan', 'CK Leather Tan', (190, 140, 80)),
    ('ceramic_blue', 'CK Ceramic Blue', (40, 90, 170)), ('ceramic_green', 'CK Ceramic Green', (40, 130, 90)),
    ('ceramic_yellow', 'CK Ceramic Yellow', (225, 180, 60)), ('ceramic_white', 'CK Ceramic White', (235, 232, 225)),
    ('terracotta', 'CK Terracotta', (180, 95, 60)), ('brass', 'CK Brass', (180, 140, 60)),
    ('wood_dark', 'CK Wood Dark', (80, 55, 35)), ('wood_light', 'CK Wood Light', (170, 130, 90)),
    ('spice_red', 'CK Spice Red', (170, 40, 30)), ('spice_orange', 'CK Spice Orange', (215, 110, 30)),
    ('spice_yellow', 'CK Spice Yellow', (225, 180, 40)), ('spice_green', 'CK Spice Green', (100, 130, 50)),
    ('spice_brown', 'CK Spice Brown', (120, 70, 40)), ('canvas', 'CK Canvas', (240, 236, 226)),
    ('art1', 'CK Art 1', (60, 110, 190)), ('art2', 'CK Art 2', (70, 120, 200)), ('art3', 'CK Art 3', (80, 120, 100)),
    ('art4', 'CK Art 4', (200, 160, 90)), ('art5', 'CK Art 5', (60, 100, 180)), ('art6', 'CK Art 6', (90, 140, 200)),
    ('art7', 'CK Art 7', (90, 130, 110)), ('art8', 'CK Art 8', (190, 150, 90)),
    ('mural1', 'CK Mural 1', (90, 150, 215)), ('mural2', 'CK Mural 2', (200, 170, 90)),
    ('mural3', 'CK Mural 3', (230, 190, 140)), ('cushion', 'CK Cushion', (150, 40, 60)),
    ('umbrella', 'CK Parasol', (240, 232, 210)), ('chair', 'CK Chair', (110, 70, 40)),
    ('table', 'CK Table', (60, 60, 62)), ('copper', 'CK Copper', (170, 95, 55)),
    ('pot5', 'CK Pot 5', (230, 120, 40)), ('pot6', 'CK Pot 6', (60, 110, 200)), ('pot7', 'CK Pot 7', (240, 240, 235)),
    # landmark kit (Moroccan / Andalusian ornament; used by arch.landmark_spec)
    ('zellige_green', 'CK Zellige Green', (40, 120, 92)), ('zellige_blue', 'CK Zellige Blue', (36, 84, 150)),
    ('stucco_carved', 'CK Carved Stucco', (238, 232, 218)), ('cedar', 'CK Cedar', (120, 78, 46)),
    ('marble', 'CK Marble', (236, 232, 224)), ('tile_green_glazed', 'CK Glazed Green Tile', (34, 112, 82)),
    ('gold', 'CK Gold', (201, 162, 74)), ('balcony', 'CK Balcony Slab', (236, 234, 228)),
    ('railing', 'CK Railing', (36, 38, 42)),
    # infrastructure (site.infra: tunnels, sea walls, retaining walls, roundabouts)
    ('tunnel_dark', 'CK Tunnel Dark', (14, 14, 16)), ('tunnel_tile', 'CK Tunnel Tile', (222, 222, 214)),
    ('riprap', 'CK Riprap', (122, 112, 98)), ('paint_white', 'CK Paint White', (240, 240, 236)),
    ('stain', 'CK Wall Stain', (104, 92, 74)), ('kerb_red', 'CK Kerb Red', (178, 40, 36)),
    ('seawall', 'CK Sea Wall', (226, 214, 188)), ('ground_photo', 'CK Ground Photo', (150, 140, 120)),
]
SLOT_NAMES = dict((k, n) for k, n, _ in SLOTS)
SLOT_RGB = dict((k, c) for k, _, c in SLOTS)

# OSM colour tags (building:colour / roof:colour) become their own material slots: key 'osmc_<rrggbb>'.
COLOUR_NAMES = {
    'white': 'f2f0ea', 'snow': 'f4f2ee', 'ivory': 'f1ead8', 'cream': 'efe6d2', 'beige': 'e1d3b5',
    'tan': 'c9a77e', 'wheat': 'e2cf9f', 'sand': 'd8c49a', 'khaki': 'c8b98a', 'yellow': 'e2c25a',
    'gold': 'c9a24a', 'orange': 'd27a3a', 'brown': '8a5a3c', 'maroon': '7a2e2a', 'red': 'a8442f',
    'darkred': '7c2a22', 'pink': 'd99aa0', 'salmon': 'd98c74', 'green': '3f6f55', 'darkgreen': '2c5040',
    'olive': '7a7a45', 'teal': '2f7f7c', 'turquoise': '3aa39a', 'blue': '3a64a8', 'lightblue': '9cc0e0',
    'navy': '24365e', 'grey': 'a3a19c', 'gray': 'a3a19c', 'lightgrey': 'cfcdc8', 'lightgray': 'cfcdc8',
    'darkgrey': '5e5d5a', 'darkgray': '5e5d5a', 'silver': 'c0c0c0', 'black': '2c2c2c', 'purple': '6e3f86',
}


def parse_colour(v):
    """OSM colour value ('#306754', '#fff', 'white', 'light grey') -> 'rrggbb' or None."""
    if not v:
        return None
    s = str(v).strip().lower().split(';')[0].replace(' ', '').replace('_', '')
    if s.startswith('#'):
        s = s[1:]
        if len(s) == 3:
            s = ''.join(c * 2 for c in s)
        if len(s) == 6:
            try:
                int(s, 16)
                return s
            except ValueError:
                return None
        return None
    return COLOUR_NAMES.get(s)


def hex_rgb(hx):
    return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))


def slot_info(key):
    """(Revit material name, massing rgb) for any slot key, including 'osmc_<hex>' colour slots."""
    if key.startswith('osmc_'):      # 'osmc_306754' walls, '_r' tiled roofs, '_t' flat terraces
        hx = key[5:11].lower()
        pre = 'CK OSM Roof #' if key.endswith('_r') else ('CK OSM Terrace #' if key.endswith('_t') else 'CK OSM #')
        return pre + hx.upper(), hex_rgb(hx)
    return SLOT_NAMES.get(key, 'CK ' + key), SLOT_RGB.get(key, (200, 200, 200))


def osm_colour_spec(hx, roof=False, terrace=False):
    """Palette spec for a colour slot: tinted fine stucco (walls), coarse stucco (flat terraces), tinted
    square tile (pitched roofs)."""
    rgb = hex_rgb(hx)
    if terrace:
        return {'rgb': rgb, 'tex': 'stucco_coarse', 'gloss': 0.08}
    if roof:
        return {'rgb': rgb, 'tex': 'tile_sq', 'gloss': 0.35}
    return {'rgb': rgb, 'tex': 'stucco', 'gloss': 0.12}

TEX = {
    'stucco': ('Finishes.Plaster.Stucco.Fine.White.jpg', 1.2),
    'stucco_coarse': ('Finishes.Plaster.Stucco.Coarse.White.jpg', 1.5),
    'stucco_trowel': ('Finishes.Plaster.Stucco.Troweled.White.jpg', 1.5),
    'tile_red': ('Thermal - Moisture.Roof Tiles.Spanish.Red.jpg', 1.2),
    'cobble': ('Sitework.Paving - Surfacing.Cobble Stone.1.jpg', 1.0),
    'riverstone': ('Sitework.Paving - Surfacing.Riverstone.Mortared.jpg', 1.2),
    'pavers_tc': ('Sitework.Paving - Surfacing.Pavers.Terra Cotta.jpg', 1.5),
    'asphalt': ('Sitework.Paving - Surfacing.Asphalt.jpg', 3.0),
    'grass': ('Sitework.Planting.Grass.Thick.jpg', 2.0),
    'gravel': ('Sitework.Planting.Gravel.Compact.jpg', 2.0),
    'soil': ('quartz_muddy_sand_color.jpg', 3.0),
    'rock': ('Masonry.Stone.RockWall.png', 3.0),
    'fieldstone': ('Masonry.Stone.Fieldstone.Uncoarsed.Weathered.jpg', 2.0),
    'rubble': ('Masonry.Stone.Limestone.Rubble.jpg', 2.0),
    'wood': ('Doors - Windows.Wood Doors.Ash.jpg', 1.0),
    'oak': ('floor_oak_distressed_color.jpg', 1.2),
    'terracotta': ('Finishes.Flooring.Tile.Square.Terra Cotta.jpg', 1.0),
    'mulch': ('mulch_brown_mixed_color.jpg', 2.0),
    'sand': ('sand_smooth_large_color.jpg', 3.0),
    # neutral bases that take a tint (glazed tile, zellige grids, marble). Revit multiplies the tint by the
    # texture, so the base must be grey: the old Tile.Square.Tan (mean 154,115,10) had no blue and turned
    # every green olive and every blue black. Ceramic.Mosaic.Grey: mean 186 grey, ~22 tiles per repeat.
    'tile_sq': ('Finishes.Tiling.Ceramic.Mosaic.Grey.jpg', 3.5),
    'mosaic': ('Finishes.Tiling.Ceramic.Mosaic.Grey.jpg', 1.2),
    'marble': ('Finishes.Flooring.Marble.White.jpg', 1.2),
    'hardwood': ('Finishes.Flooring.Wood.Hardwood.jpg', 0.8),
}
# textures that are tinted by the slot colour (others keep their own colours)
TINTED_TEX = set(['stucco', 'stucco_coarse', 'stucco_trowel', 'cobble', 'riverstone', 'gravel', 'rock',
                  'fieldstone', 'rubble', 'asphalt', 'tile_sq', 'mosaic', 'marble'])

# palette entry: rgb, optional 'tex' (TEX key, tinted by rgb), 'gloss' 0..1, 'tr' transparency 0..1
_COMMON = {
    'struct': {'rgb': (172, 168, 160), 'tex': 'rubble'},
    'slab': {'rgb': (190, 186, 178)},
    'concrete': {'rgb': (178, 176, 170)},
    'steel': {'rgb': (110, 114, 120), 'gloss': 0.5},
    'glass': {'rgb': (40, 52, 62), 'gloss': 0.9, 'tr': 0.35},
    'iron': {'rgb': (28, 30, 36), 'gloss': 0.3},
    # matte: a glossy Generic washes the blue out to grey in Realistic views under a low sun
    'water': {'rgb': (47, 127, 166), 'gloss': 0.08, 'tr': 0.0},
    'leaf1': {'rgb': (88, 112, 62)}, 'leaf2': {'rgb': (64, 96, 52)}, 'leaf3': {'rgb': (112, 124, 80)},
    'trunk': {'rgb': (96, 78, 60)}, 'palm': {'rgb': (102, 132, 62)},
    'rock': {'rgb': (150, 142, 128), 'tex': 'rock'},
    'forest': {'rgb': (92, 104, 66), 'tex': 'mulch'},
    'grass': {'rgb': (126, 146, 84), 'tex': 'grass'},
    'scrub': {'rgb': (128, 128, 92), 'tex': 'gravel'},
    'farm': {'rgb': (168, 150, 104), 'tex': 'soil'},
    'sand': {'rgb': (214, 196, 160), 'tex': 'sand'},
    'cemetery': {'rgb': (206, 202, 190)},
    'road': {'rgb': (92, 92, 96), 'tex': 'asphalt'},
    'curb': {'rgb': (176, 172, 166)},
    'lamp': {'rgb': (255, 236, 190), 'gloss': 0.8},
    'metal': {'rgb': (60, 60, 64), 'gloss': 0.5},
    'pot1': {'rgb': (176, 92, 60)}, 'pot2': {'rgb': (232, 186, 52)},
    'pot3': {'rgb': (214, 84, 128)}, 'pot4': {'rgb': (52, 150, 96)},
    'zellige': {'rgb': (38, 118, 96), 'tex': 'mosaic', 'gloss': 0.7},
    'zellige_green': {'rgb': (40, 120, 92), 'tex': 'mosaic', 'gloss': 0.75},
    'zellige_blue': {'rgb': (36, 84, 150), 'tex': 'mosaic', 'gloss': 0.75},
    'stucco_carved': {'rgb': (238, 232, 218), 'tex': 'stucco_trowel', 'gloss': 0.08},
    'cedar': {'rgb': (126, 82, 48), 'tex': 'hardwood', 'gloss': 0.2},
    'marble': {'rgb': (238, 234, 226), 'tex': 'marble', 'gloss': 0.55},
    'tile_green_glazed': {'rgb': (34, 112, 82), 'tex': 'tile_sq', 'gloss': 0.6},
    'gold': {'rgb': (206, 166, 76), 'gloss': 0.85},
    'balcony': {'rgb': (236, 234, 228), 'tex': 'stucco'},
    'railing': {'rgb': (34, 36, 40), 'gloss': 0.35},
    'tunnel_dark': {'rgb': (14, 14, 16)},
    'tunnel_tile': {'rgb': (222, 222, 214), 'tex': 'mosaic', 'gloss': 0.4},
    'riprap': {'rgb': (150, 138, 120), 'tex': 'rock', 'scale': 2.0},
    'paint_white': {'rgb': (242, 242, 238), 'tex': 'stucco'},
    'stain': {'rgb': (110, 98, 80), 'tex': 'stucco_coarse'},
    'kerb_red': {'rgb': (178, 40, 36)},
    'seawall': {'rgb': (226, 214, 188), 'tex': 'stucco_coarse'},
    'context': {'rgb': (232, 230, 224)},
    'tx_red': {'rgb': (176, 30, 34)}, 'tx_orange': {'rgb': (222, 106, 28)}, 'tx_yellow': {'rgb': (236, 186, 36)},
    'tx_green': {'rgb': (34, 124, 66)}, 'tx_blue': {'rgb': (34, 74, 168)}, 'tx_white': {'rgb': (238, 234, 222)},
    'tx_black': {'rgb': (32, 30, 32)}, 'tx_purple': {'rgb': (104, 46, 128)}, 'tx_pink': {'rgb': (222, 86, 140)},
    'tx_teal': {'rgb': (28, 136, 148)}, 'straw': {'rgb': (206, 170, 104)}, 'leather': {'rgb': (118, 70, 38)},
    'leather_red': {'rgb': (148, 42, 34)}, 'leather_tan': {'rgb': (192, 140, 78)},
    'ceramic_blue': {'rgb': (36, 86, 170), 'gloss': 0.7}, 'ceramic_green': {'rgb': (36, 126, 88), 'gloss': 0.7},
    'ceramic_yellow': {'rgb': (226, 178, 56), 'gloss': 0.7}, 'ceramic_white': {'rgb': (236, 234, 226), 'gloss': 0.7},
    'terracotta': {'rgb': (178, 92, 58)}, 'brass': {'rgb': (182, 140, 58), 'gloss': 0.6},
    'wood_dark': {'rgb': (78, 54, 34), 'tex': 'wood'}, 'wood_light': {'rgb': (168, 128, 88), 'tex': 'wood'},
    'spice_red': {'rgb': (168, 38, 28)}, 'spice_orange': {'rgb': (214, 108, 28)}, 'spice_yellow': {'rgb': (226, 178, 38)},
    'spice_green': {'rgb': (98, 128, 48)}, 'spice_brown': {'rgb': (118, 68, 38)}, 'canvas': {'rgb': (240, 236, 226)},
    'cushion': {'rgb': (150, 40, 60)}, 'umbrella': {'rgb': (240, 232, 210)}, 'chair': {'rgb': (108, 68, 40)},
    'table': {'rgb': (58, 58, 60), 'gloss': 0.4}, 'copper': {'rgb': (168, 94, 54), 'gloss': 0.6},
    'pot5': {'rgb': (232, 118, 38)}, 'pot6': {'rgb': (58, 108, 200)}, 'pot7': {'rgb': (240, 240, 234)},
}

PALETTES = {
    'massing': {},
    'chefchaouen': {
        'wall1': {'rgb': (47, 99, 181), 'tex': 'stucco'},
        'wall2': {'rgb': (63, 143, 216), 'tex': 'stucco'},
        'wall3': {'rgb': (109, 176, 230), 'tex': 'stucco'},
        'wall4': {'rgb': (156, 201, 236), 'tex': 'stucco'},
        'wall5': {'rgb': (127, 155, 219), 'tex': 'stucco'},
        'wall6': {'rgb': (73, 166, 201), 'tex': 'stucco'},
        'wall7': {'rgb': (244, 243, 238), 'tex': 'stucco'},
        'wall8': {'rgb': (214, 232, 245), 'tex': 'stucco'},
        'plinth': {'rgb': (40, 88, 168), 'tex': 'stucco'},
        'trim': {'rgb': (247, 247, 243), 'tex': 'stucco'},
        'roof_flat': {'rgb': (236, 234, 226), 'tex': 'stucco_coarse'},
        'roof_tile': {'rgb': (176, 92, 62), 'tex': 'tile_red'},
        'roof_tile_green': {'rgb': (40, 120, 90), 'tex': 'tile_sq', 'gloss': 0.45},
        'dome': {'rgb': (246, 246, 242), 'tex': 'stucco'},
        'door': {'rgb': (36, 92, 170), 'tex': 'wood'},
        'door_frame': {'rgb': (28, 72, 150), 'tex': 'stucco'},
        'win_frame': {'rgb': (40, 96, 178)},
        'shutter': {'rgb': (52, 120, 190), 'tex': 'wood'},
        'ground': {'rgb': (168, 146, 112), 'tex': 'soil'},
        'street': {'rgb': (134, 172, 214), 'tex': 'cobble'},
        'steps': {'rgb': (92, 142, 206), 'tex': 'stucco'},
        'riser': {'rgb': (240, 242, 244), 'tex': 'stucco'},
        'plaza': {'rgb': (176, 166, 150), 'tex': 'cobble'},
        'earth': {'rgb': (178, 104, 70), 'tex': 'stucco_coarse'},
        'stone': {'rgb': (168, 156, 140), 'tex': 'fieldstone'},
        'ochre': {'rgb': (184, 112, 70), 'tex': 'stucco'},
    },
    'ksar': {
        'wall1': {'rgb': (186, 120, 82), 'tex': 'stucco_coarse'},
        'wall2': {'rgb': (176, 110, 74), 'tex': 'stucco_coarse'},
        'wall3': {'rgb': (196, 132, 92), 'tex': 'stucco_coarse'},
        'wall4': {'rgb': (166, 104, 70), 'tex': 'stucco_coarse'},
        'wall5': {'rgb': (204, 146, 104), 'tex': 'stucco_coarse'},
        'wall6': {'rgb': (158, 96, 64), 'tex': 'stucco_coarse'},
        'wall7': {'rgb': (214, 170, 128), 'tex': 'stucco_coarse'},
        'wall8': {'rgb': (190, 140, 100), 'tex': 'stucco_coarse'},
        'plinth': {'rgb': (150, 100, 70), 'tex': 'stucco_coarse'},
        'trim': {'rgb': (200, 150, 110), 'tex': 'stucco_coarse'},
        'roof_flat': {'rgb': (182, 128, 92), 'tex': 'stucco_coarse'},
        'roof_tile': {'rgb': (160, 90, 60), 'tex': 'tile_red'},
        'roof_tile_green': {'rgb': (40, 120, 90), 'tex': 'tile_sq', 'gloss': 0.45},
        'dome': {'rgb': (200, 150, 110), 'tex': 'stucco_coarse'},
        'door': {'rgb': (110, 78, 52), 'tex': 'oak'},
        'door_frame': {'rgb': (150, 100, 70)}, 'win_frame': {'rgb': (100, 72, 50)},
        'shutter': {'rgb': (100, 72, 50), 'tex': 'oak'},
        'ground': {'rgb': (178, 140, 100), 'tex': 'soil'},
        'street': {'rgb': (170, 136, 100), 'tex': 'soil'},
        'steps': {'rgb': (160, 124, 92), 'tex': 'stucco_coarse'},
        'riser': {'rgb': (150, 116, 86), 'tex': 'stucco_coarse'},
        'plaza': {'rgb': (176, 140, 104), 'tex': 'soil'},
        'earth': {'rgb': (182, 116, 78), 'tex': 'stucco_coarse'},
        'stone': {'rgb': (150, 120, 96), 'tex': 'fieldstone'},
        'ochre': {'rgb': (196, 130, 80), 'tex': 'stucco_coarse'},
        'grass': {'rgb': (120, 132, 76), 'tex': 'grass'},
    },
    'medina': {
        'wall1': {'rgb': (214, 150, 120), 'tex': 'stucco'}, 'wall2': {'rgb': (204, 128, 100), 'tex': 'stucco'},
        'wall3': {'rgb': (226, 176, 136), 'tex': 'stucco'}, 'wall4': {'rgb': (196, 118, 92), 'tex': 'stucco'},
        'wall5': {'rgb': (232, 196, 150), 'tex': 'stucco'}, 'wall6': {'rgb': (186, 108, 84), 'tex': 'stucco'},
        'wall7': {'rgb': (242, 236, 222), 'tex': 'stucco'}, 'wall8': {'rgb': (230, 214, 186), 'tex': 'stucco'},
        'plinth': {'rgb': (170, 100, 80), 'tex': 'stucco'}, 'trim': {'rgb': (240, 232, 214), 'tex': 'stucco'},
        'roof_flat': {'rgb': (210, 170, 136), 'tex': 'stucco_coarse'},
        'roof_tile': {'rgb': (172, 92, 62), 'tex': 'tile_red'},
        'roof_tile_green': {'rgb': (34, 120, 84), 'tex': 'tile_sq', 'gloss': 0.45},
        'dome': {'rgb': (236, 230, 216), 'tex': 'stucco'},
        'door': {'rgb': (120, 80, 50), 'tex': 'oak'}, 'door_frame': {'rgb': (60, 120, 100)},
        'win_frame': {'rgb': (60, 110, 90)}, 'shutter': {'rgb': (60, 120, 100), 'tex': 'wood'},
        'ground': {'rgb': (190, 160, 124), 'tex': 'soil'}, 'street': {'rgb': (196, 168, 136), 'tex': 'cobble'},
        'steps': {'rgb': (190, 160, 130), 'tex': 'stucco'}, 'riser': {'rgb': (200, 176, 146), 'tex': 'stucco'},
        'plaza': {'rgb': (200, 176, 144), 'tex': 'pavers_tc'},
        'earth': {'rgb': (196, 120, 82), 'tex': 'stucco_coarse'}, 'stone': {'rgb': (170, 156, 136), 'tex': 'fieldstone'},
        'ochre': {'rgb': (206, 150, 90), 'tex': 'stucco'},
    },
    'whitewashed': {
        'wall1': {'rgb': (246, 246, 242), 'tex': 'stucco'}, 'wall2': {'rgb': (244, 243, 238), 'tex': 'stucco'},
        'wall3': {'rgb': (248, 246, 240), 'tex': 'stucco'}, 'wall4': {'rgb': (242, 242, 238), 'tex': 'stucco'},
        'wall5': {'rgb': (240, 238, 232), 'tex': 'stucco'}, 'wall6': {'rgb': (236, 226, 206), 'tex': 'stucco'},
        'wall7': {'rgb': (247, 247, 244), 'tex': 'stucco'}, 'wall8': {'rgb': (238, 236, 228), 'tex': 'stucco'},
        'plinth': {'rgb': (210, 214, 218), 'tex': 'stucco'}, 'trim': {'rgb': (248, 248, 246), 'tex': 'stucco'},
        'roof_flat': {'rgb': (244, 244, 240), 'tex': 'stucco'}, 'roof_tile': {'rgb': (176, 96, 66), 'tex': 'tile_red'},
        'roof_tile_green': {'rgb': (40, 120, 90), 'tex': 'tile_sq', 'gloss': 0.45},
        'dome': {'rgb': (30, 84, 170), 'gloss': 0.4},
        'door': {'rgb': (30, 84, 170), 'tex': 'wood'}, 'door_frame': {'rgb': (246, 246, 242)},
        'win_frame': {'rgb': (30, 84, 170)}, 'shutter': {'rgb': (30, 84, 170), 'tex': 'wood'},
        'ground': {'rgb': (196, 180, 150), 'tex': 'soil'}, 'street': {'rgb': (200, 196, 188), 'tex': 'riverstone'},
        'steps': {'rgb': (236, 236, 232), 'tex': 'stucco'}, 'riser': {'rgb': (246, 246, 242), 'tex': 'stucco'},
        'plaza': {'rgb': (210, 204, 192), 'tex': 'riverstone'},
        'earth': {'rgb': (200, 170, 130), 'tex': 'stucco_coarse'}, 'stone': {'rgb': (186, 178, 164), 'tex': 'fieldstone'},
        'ochre': {'rgb': (210, 170, 110), 'tex': 'stucco'},
    },
    'european': {
        'wall1': {'rgb': (232, 214, 176), 'tex': 'stucco'}, 'wall2': {'rgb': (214, 176, 140), 'tex': 'stucco'},
        'wall3': {'rgb': (236, 226, 204), 'tex': 'stucco'}, 'wall4': {'rgb': (196, 148, 120), 'tex': 'stucco'},
        'wall5': {'rgb': (226, 196, 150), 'tex': 'stucco'}, 'wall6': {'rgb': (186, 196, 186), 'tex': 'stucco'},
        'wall7': {'rgb': (240, 236, 226), 'tex': 'stucco'}, 'wall8': {'rgb': (222, 206, 186), 'tex': 'stucco'},
        'plinth': {'rgb': (160, 150, 136), 'tex': 'fieldstone'}, 'trim': {'rgb': (244, 240, 230), 'tex': 'stucco'},
        'roof_flat': {'rgb': (120, 120, 120)}, 'roof_tile': {'rgb': (160, 80, 58), 'tex': 'tile_red'},
        'roof_tile_green': {'rgb': (60, 110, 90), 'tex': 'tile_sq', 'gloss': 0.45}, 'dome': {'rgb': (90, 120, 110), 'gloss': 0.4},
        'door': {'rgb': (90, 60, 40), 'tex': 'oak'}, 'door_frame': {'rgb': (230, 224, 210)},
        'win_frame': {'rgb': (246, 244, 238)}, 'shutter': {'rgb': (70, 100, 80), 'tex': 'wood'},
        'ground': {'rgb': (150, 140, 120), 'tex': 'soil'}, 'street': {'rgb': (150, 146, 140), 'tex': 'cobble'},
        'steps': {'rgb': (170, 166, 160), 'tex': 'fieldstone'}, 'riser': {'rgb': (170, 166, 160), 'tex': 'fieldstone'},
        'plaza': {'rgb': (176, 170, 160), 'tex': 'cobble'},
        'earth': {'rgb': (180, 140, 100), 'tex': 'stucco_coarse'}, 'stone': {'rgb': (166, 160, 150), 'tex': 'fieldstone'},
        'ochre': {'rgb': (210, 170, 110), 'tex': 'stucco'},
    },
    'casablanca': {
        # "Dar el Beida": white and cream Art Deco / Neo-Mauresque renders, light terraces, green shutters
        'wall1': {'rgb': (244, 241, 234), 'tex': 'stucco'}, 'wall2': {'rgb': (239, 233, 220), 'tex': 'stucco'},
        'wall3': {'rgb': (247, 245, 240), 'tex': 'stucco'}, 'wall4': {'rgb': (233, 225, 207), 'tex': 'stucco'},
        'wall5': {'rgb': (242, 237, 226), 'tex': 'stucco'}, 'wall6': {'rgb': (230, 220, 200), 'tex': 'stucco'},
        'wall7': {'rgb': (250, 248, 243), 'tex': 'stucco'}, 'wall8': {'rgb': (237, 230, 214), 'tex': 'stucco'},
        'plinth': {'rgb': (196, 190, 178), 'tex': 'fieldstone'}, 'trim': {'rgb': (250, 249, 245), 'tex': 'stucco'},
        'roof_flat': {'rgb': (214, 210, 200), 'tex': 'stucco_coarse'},
        'roof_tile': {'rgb': (168, 88, 60), 'tex': 'tile_red'},
        'roof_tile_green': {'rgb': (34, 112, 82), 'tex': 'tile_sq', 'gloss': 0.5},
        'dome': {'rgb': (244, 242, 236), 'tex': 'stucco'},
        'door': {'rgb': (70, 52, 38), 'tex': 'oak'}, 'door_frame': {'rgb': (246, 244, 238)},
        'win_frame': {'rgb': (232, 230, 224)}, 'shutter': {'rgb': (64, 112, 92), 'tex': 'wood'},
        'ground': {'rgb': (176, 164, 140), 'tex': 'soil'}, 'street': {'rgb': (104, 104, 108), 'tex': 'asphalt'},
        'steps': {'rgb': (196, 192, 184), 'tex': 'fieldstone'}, 'riser': {'rgb': (206, 202, 194)},
        'plaza': {'rgb': (222, 214, 198), 'tex': 'pavers_tc'},
        'earth': {'rgb': (196, 160, 120), 'tex': 'stucco_coarse'}, 'stone': {'rgb': (226, 218, 200), 'tex': 'fieldstone'},
        'ochre': {'rgb': (210, 176, 120), 'tex': 'stucco'},
        'balcony': {'rgb': (246, 244, 238), 'tex': 'stucco'}, 'railing': {'rgb': (30, 32, 36), 'gloss': 0.35},
    },
    'modern': {
        'wall1': {'rgb': (236, 234, 228)}, 'wall2': {'rgb': (210, 206, 198)}, 'wall3': {'rgb': (190, 192, 194)},
        'wall4': {'rgb': (160, 162, 166)}, 'wall5': {'rgb': (228, 220, 204)}, 'wall6': {'rgb': (200, 186, 166)},
        'wall7': {'rgb': (242, 242, 240)}, 'wall8': {'rgb': (222, 220, 214)},
        'plinth': {'rgb': (120, 122, 126)}, 'trim': {'rgb': (90, 92, 96)},
        'roof_flat': {'rgb': (150, 150, 148), 'tex': 'gravel'}, 'roof_tile': {'rgb': (90, 92, 96)},
        'roof_tile_green': {'rgb': (60, 110, 90)}, 'dome': {'rgb': (210, 210, 210)},
        'door': {'rgb': (60, 62, 66)}, 'door_frame': {'rgb': (60, 62, 66)}, 'win_frame': {'rgb': (60, 62, 66)},
        'shutter': {'rgb': (120, 120, 120)}, 'ground': {'rgb': (150, 146, 136), 'tex': 'soil'},
        'street': {'rgb': (170, 168, 164), 'tex': 'pavers_tc'}, 'steps': {'rgb': (180, 178, 174)},
        'riser': {'rgb': (180, 178, 174)}, 'plaza': {'rgb': (186, 184, 178)},
        'earth': {'rgb': (180, 150, 120)}, 'stone': {'rgb': (170, 166, 160)}, 'ochre': {'rgb': (200, 170, 120)},
    },
}


def palette(name, overrides=None):
    """Full slot->spec dict for a palette (common entries + palette + overrides)."""
    if name not in PALETTES:
        raise ValueError('unknown palette %s (choose: %s)' % (name, ', '.join(sorted(PALETTES))))
    out = {}
    if name != 'massing':
        out.update(_COMMON)
        out.update(PALETTES[name])
    for k, v in (overrides or {}).items():
        if isinstance(v, (list, tuple)):
            v = {'rgb': tuple(v)}
        if isinstance(v, str) and v.startswith('#') and len(v) == 7:
            v = {'rgb': (int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16))}
        base = dict(out.get(k, {}))
        base.update(v)
        out[k] = base
    for k, _, c in SLOTS:
        if k not in out:
            out[k] = {'rgb': c}
    return out
