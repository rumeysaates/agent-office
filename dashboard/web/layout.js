// Where everything is. Units are tiles. Pure: rooms in, positions out.
//
// The office is made of blocks. A block has up to 4 columns: a top room, the corridor and a
// bottom room. Slots fill column by column, so adding a room never moves the others sideways.

export const ROOM_W = 8;
export const CORRIDOR = 3.5;
const LANE = 1.3;           // walking line, measured from the top of the corridor
const GAP = 2.1;            // between blocks
const COLS = 4;
const BASE_DEPTH = 7;       // a room with two rows of desks
const DESK_ROW = 2.7;

export const desksFor = (open) => Math.min(12, Math.max(4, 2 * Math.ceil(open / 2)));

export function seatOf(slot, desk) {
  return { x: slot.x + (desk % 2 ? 6 : 2), y: slot.y + 2.5 + DESK_ROW * Math.floor(desk / 2) };
}

// rooms: [{slug, open}] in the order of rooms.json
export function computeLayout(rooms) {
  const used = 1 + rooms.length;
  const count = Math.max(6, 2 * Math.ceil((used + 1) / 2));   // even, with at least one free plot
  const slots = Array.from({ length: count }, (_, i) => {
    const room = rooms[i - 1];
    const open = room ? room.open : 0;
    const desks = desksFor(open);
    return {
      kind: i === 0 ? "manager" : room ? "room" : "plot", slug: room ? room.slug : null,
      block: Math.floor(i / (2 * COLS)), col: Math.floor((i % (2 * COLS)) / 2), row: i % 2,
      w: ROOM_W, desks, overflow: Math.max(0, open - desks), depth: 0, x: 0, y: 0, doorX: 0, laneY: 0,
    };
  });
  const depthOf = (s) => BASE_DEPTH + DESK_ROW * (s.desks / 2 - 2);
  const blocks = [];
  let y = 0;
  for (let b = 0; b <= slots.at(-1).block; b++) {
    const mine = slots.filter((s) => s.block === b);
    const [top, bottom] = [0, 1].map((row) => Math.max(...mine.filter((s) => s.row === row).map(depthOf)));
    const cols = Math.max(...mine.map((s) => s.col)) + 1;
    const laneY = y + top + LANE;
    blocks.push({ y, cols, top, bottom, laneY, corridorY: y + top, height: top + CORRIDOR + bottom,
                  coffee: { x: cols * ROOM_W - 2, y: y + top + 1 } });
    for (const s of mine) {
      s.x = s.col * ROOM_W;
      s.y = s.row ? y + top + CORRIDOR : y;
      s.depth = s.row ? bottom : top;
      s.doorX = s.x + ROOM_W / 2;
      s.laneY = laneY;
    }
    y += top + CORRIDOR + bottom + GAP;
  }
  return { width: Math.max(...blocks.map((b) => b.cols)) * ROOM_W, height: y - GAP, blocks, slots };
}
