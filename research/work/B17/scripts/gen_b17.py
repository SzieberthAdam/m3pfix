"""Build B17 for the FW1.1.1 player: cover.*, folder.* and front.* win as folder pictures
(research/investigations/B17.md).

Usage: python -E -P gen_b17.py <stock player> <out patch.json>

Stock: insert_to_img_map (0x436b70) files every picture of a song's folder in a map (rxi map: map_set_ / map_get_)
under its name without the extension; a name that equals FRONT, COVER or FOLDER (strcasecmp) is filed under that
upper-case word.  get_out_side_cover (0x453dbc) then looks up the song's own name, "folder", "cover" and "folder"
again (lower case), and at last takes the first key of the map's iteration (map_iter_ / map_next_).  The map is
case-sensitive (map_hash, strncmp), so the three named lookups never match, and a folder with several pictures
shows whichever one comes first in hash order.

B17: the three lookups use the upper-case words that are already in the player: "FOLDER" (0x9f94f4), "COVER"
(0x9f94ec) and "FRONT" (0x9f94e4, instead of the repeated "folder"):
  0x454e78  addiu a1,v0,-0x5c60 ("folder") -> addiu a1,v0,-0x6b0c ("FOLDER")
  0x455078  addiu a1,v0,-0x5c4c ("cover")  -> addiu a1,v0,-0x6b14 ("COVER")
  0x455278  addiu a1,v0,-0x5c60 ("folder") -> addiu a1,v0,-0x6b1c ("FRONT")
Each is preceded by lui v0,0xa0.  The order becomes: the song's own name, folder, cover, front, any other picture.
The emulation runs the player's own map code (map_set_, map_get_, map_iter_, map_next_) on folders filed the way
insert_to_img_map files them, and resolves them with the stock and the patched keys.
"""
import hashlib
import json
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'F19', 'scripts'))
sys.path.insert(0, os.path.join(here, '..', '..', 'B12', 'scripts'))
import gen_cue_folder as g
import gen_b12 as b12

BASE, STOCK_MD5 = g.BASE, g.STOCK_MD5
SITES = [(0x454e78, 0x9fa3a0, 0x9f94f4, 'folder', 'FOLDER'),
         (0x455078, 0x9fa3b4, 0x9f94ec, 'cover', 'COVER'),
         (0x455278, 0x9fa3a0, 0x9f94e4, 'folder', 'FRONT')]
MAP_SET, MAP_GET, MAP_ITER, MAP_NEXT = 0x523018, 0x522fb0, 0x52321c, 0x523264
LIBC = {'malloc': 0xac7c70, 'realloc': 0xac6ed0, 'free': 0xac7450, 'memset': 0xac7100, 'memcpy': 0xac77b0,
        'strlen': 0xac7800, 'strncmp': 0xac81b0}


def addiu_a1_v0(imm): return 0x24450000 | (imm & 0xffff)


class World:
    def __init__(self, img):
        c = self.c = b12.Interp(img)
        m = c.m
        def malloc(cpu): return cpu.alloc(max(cpu.r[4], 4))
        def realloc(cpu):
            old, n = cpu.r[4], cpu.r[5]
            new = cpu.alloc(max(n, 4))
            if old:
                for k in range(n): m.wb(new + k, m.rb(old + k))   # the old block is at least as big as needed here
            return new
        def memset(cpu):
            for k in range(cpu.r[6]): m.wb(cpu.r[4] + k, cpu.r[5])
            return cpu.r[4]
        def memcpy(cpu):
            for k in range(cpu.r[6]): m.wb(cpu.r[4] + k, m.rb(cpu.r[5] + k))
            return cpu.r[4]
        def strlen(cpu): return len(m.cstr(cpu.r[4]).encode('latin-1'))
        def strncmp(cpu):
            a, b, n = cpu.r[4], cpu.r[5], cpu.r[6]
            for k in range(n):
                x, y = m.rb(a + k), m.rb(b + k)
                if x != y: return (x - y) & 0xffffffff
                if x == 0: return 0
            return 0
        for name, f in (('malloc', malloc), ('realloc', realloc), ('free', lambda cpu: 0), ('memset', memset),
                        ('memcpy', memcpy), ('strlen', strlen), ('strncmp', strncmp)):
            c.stubs[LIBC[name]] = f
        self.map = c.alloc(0x20)

    def put(self, key, value):
        c = self.c
        k, v = c.alloc(len(key) + 1), c.alloc(4)
        c.m.wstr(k, key)
        c.m.w32(v, value)
        c.call(MAP_SET, self.map, k, v, 4)

    def get(self, key_va=None, key=None):
        c = self.c
        if key is not None:
            key_va = c.alloc(len(key) + 1); c.m.wstr(key_va, key)
        ref = c.call(MAP_GET, self.map, key_va)
        return c.m.r32(ref) if ref else 0

    def first(self):
        """map_iter_ returns its struct through a hidden pointer (a0), as get_out_side_cover calls it (fp+0xb0)."""
        c = self.c
        it = c.alloc(16)
        c.call(MAP_ITER, it)
        k = c.call(MAP_NEXT, self.map, it)
        return self.get(key_va=k) if k else 0


def file_folder(world, names):
    """File the pictures as insert_to_img_map does: the name without its extension, or FRONT/COVER/FOLDER."""
    values = {}
    for i, n in enumerate(names):
        base = n.rsplit('.', 1)[0]
        key = base.upper() if base.upper() in ('FRONT', 'COVER', 'FOLDER') else base
        values[n] = 0x1000 + i
        world.put(key, values[n])
    return values


def resolve(world, song, keys):
    """get_out_side_cover's chain: the song's name, the three named keys, then the first key of the iteration."""
    v = world.get(key=song)
    for va in keys:
        v = v or world.get(key_va=va)
    return v or world.first()


def emulate(stock, img):
    cases = [
        (['album.jpg'], 'album.jpg', 'album.jpg'),                         # one picture: the fallback, as before
        (['back.jpg', 'cover.jpg', 'cd.jpg'], None, 'cover.jpg'),
        (['Folder.JPG', 'scan01.png'], None, 'Folder.JPG'),
        (['front.png', 'back.png', 'inlay.jpg'], None, 'front.png'),
        (['cover.jpg', 'folder.jpg', 'front.jpg'], None, 'folder.jpg'),    # folder wins, then cover, then front
        (['01 - Song.jpg', 'cover.jpg'], '01 - Song.jpg', '01 - Song.jpg'),  # the song's own picture first
    ]
    for names, stock_want, patched_want in cases:
        for im, keys, want in ((stock, [s[1] for s in SITES], stock_want), (img, [s[2] for s in SITES], patched_want)):
            w = World(im)
            vals = file_folder(w, names)
            got = resolve(w, '01 - Song', keys)
            gotname = [n for n, v in vals.items() if v == got]
            if want is None:                                             # stock: whichever comes first, not a rule
                print(f'  {names}: stock picks {gotname}')
                assert gotname
            else:
                assert gotname == [want], (names, im is img, gotname, want)
        print(f'  {names}: patched picks {patched_want}')
    # the premise: the stock lower-case keys never find the upper-case entries
    w = World(stock)
    file_folder(w, ['cover.jpg', 'folder.jpg'])
    assert w.get(key='cover') == 0 and w.get(key='folder') == 0 and w.get(key='COVER') and w.get(key='FOLDER')


def main():
    player, out = sys.argv[1], sys.argv[2]
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    def word(va): return int.from_bytes(stock[va - BASE:va - BASE + 4], 'little')
    def cstr(va): return stock[va - BASE:stock.index(b'\0', va - BASE)].decode()
    edits = []
    for va, old_s, new_s, old_t, new_t in SITES:
        assert word(va - 4) == 0x3c0200a0, f'{va:#x}: lui v0,0xa0'
        assert word(va) == addiu_a1_v0(old_s - 0xa00000), f'{va:#x}: addiu a1,v0,<{old_t}>'
        assert word(va + 4) == 3 << 26 | MAP_GET >> 2, f'{va:#x}: jal map_get_'
        assert cstr(old_s) == old_t and cstr(new_s) == new_t, (old_t, new_t)
        new = addiu_a1_v0(new_s - 0xa00000).to_bytes(4, 'little')
        edits.append((va, new, f'get_out_side_cover: map_get_ key "{old_t}" -> "{new_t}"'))
    rng = g.mods_ranges(os.path.join(here, '..', '..', '..', '..', 'src', 'mods.c'))
    own = {(va - BASE, va - BASE + 4) for va, _, _ in edits}
    for va, c, _ in edits:
        o = va - BASE
        for a_, b_ in rng:
            assert (a_, b_) in own or not (a_ < o + 4 and o < b_), f'overlap {va:#x} with {a_ + BASE:#x}'
    img = bytearray(stock)
    for va, c, _ in edits:
        img[va - BASE:va - BASE + 4] = c
    img = bytes(img)
    emulate(stock, img)
    spec = {'target': 'usr/project/bin/player', 'id': 'B17',
            'description': 'cover.*, folder.* and front.* win as folder pictures',
            'stock_md5': STOCK_MD5, 'patched_md5': hashlib.md5(img).hexdigest(),
            'edits': [{'va': hex(va), 'file_offset': hex(va - BASE), 'orig': stock[va - BASE:va - BASE + 4].hex(),
                       'new': c.hex(), 'note': n} for va, c, n in edits]}
    json.dump(spec, open(out, 'w', newline='\n'), indent=2)
    print('B17', spec['patched_md5'])


if __name__ == '__main__':
    main()
