"""
Online Hex for Streamlit.  An Excel workbook is the shared database and every
player's screen re-reads it once per second, so a move made on one device shows
up on the other almost immediately.

Install & run
    pip install -U streamlit openpyxl
    streamlit run app.py

How to play online
    1. Both players open the SAME running app (same server / same URL).
    2. Player 1 enters a room code, picks a board size and joins as Red (or Any).
    3. Player 2 enters the same room code (or opens the shared ?room=CODE link)
       and joins; they get the free seat.
    4. Move on your turn. The other screen updates by itself.

Rules
    Red connects TOP <-> BOTTOM, Blue connects LEFT <-> RIGHT. Players alternate
    placing stones; stones never move. Corner hexes count for both adjacent
    edges. No draws. Swap (pie) rule: after Red's first move Blue may swap - the
    stone is reflected across the long diagonal and becomes Blue's, Red moves.

Database file: hex_games.xlsx (override with env var HEX_DB)
    sheet "games"  - one row per room (board, turn, winner, seats, ...)
    sheet "moves"  - append-only log of every move / swap / reset
"""

import contextlib
import os
import random
import string
import time
import uuid
from collections import deque
from datetime import datetime

import streamlit as st
from openpyxl import Workbook, load_workbook

st.set_page_config(page_title="Hex Online", page_icon="⬡", layout="wide")

EMPTY, RED, BLUE = 0, 1, 2
NAMES = {RED: "Red", BLUE: "Blue"}
GOAL = {RED: "top ↔ bottom", BLUE: "left ↔ right"}
DIRS = [(0, -1), (0, 1), (-1, 0), (-1, 1), (1, -1), (1, 0)]
BLANK = "\u00a0"

DB_PATH = os.environ.get("HEX_DB", "hex_games.xlsx")
LOCK_PATH = DB_PATH + ".lock"
GAME_COLS = [
    "room", "size", "board", "turn", "moves", "winner", "swap_used",
    "first_r", "first_c", "last_r", "last_c",
    "red_token", "blue_token", "updated",
]
MOVE_COLS = ["room", "move_no", "time", "player", "row", "col", "action"]


# ------------------------------------------------------- Excel "database" layer
@contextlib.contextmanager
def db_lock(timeout=10.0):
    """Cross-process lock using an exclusive lock file (stale locks expire)."""
    start = time.time()
    while True:
        try:
            fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(LOCK_PATH) > 10:
                    os.remove(LOCK_PATH)
                    continue
            except OSError:
                pass
            if time.time() - start > timeout:
                raise TimeoutError("database is busy")
            time.sleep(0.03)
    try:
        yield
    finally:
        try:
            os.remove(LOCK_PATH)
        except OSError:
            pass


def _ensure_db():
    if os.path.exists(DB_PATH):
        return
    wb = Workbook()
    ws = wb.active
    ws.title = "games"
    ws.append(GAME_COLS)
    wb.create_sheet("moves").append(MOVE_COLS)
    wb.save(DB_PATH)


def _save(wb):
    tmp = DB_PATH + ".tmp"
    wb.save(tmp)
    os.replace(tmp, DB_PATH)  # atomic: readers never see a half-written file


def _find_row(ws, room):
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if row[0] is not None and str(row[0]) == room:
            return i, dict(zip(GAME_COLS, row))
    return None, None


def _write_row(ws, i, g):
    for j, col in enumerate(GAME_COLS, start=1):
        ws.cell(i, j, g[col])


def _clean(g):
    """Normalise types read back from Excel."""
    n = int(g["size"])
    g["size"] = n
    g["board"] = str(g["board"] or "").zfill(n * n)
    for k in ("turn", "moves", "winner", "swap_used"):
        g[k] = int(g[k] or 0)
    for k in ("first_r", "first_c", "last_r", "last_c"):
        g[k] = None if g[k] in (None, "") else int(g[k])
    g["red_token"] = g["red_token"] or ""
    g["blue_token"] = g["blue_token"] or ""
    return g


def read_game(room):
    """Lock-free read of one room (writes are atomic file replacements)."""
    for attempt in range(4):
        try:
            _ensure_db() if not os.path.exists(DB_PATH) else None
            wb = load_workbook(DB_PATH, read_only=True, data_only=True)
            try:
                _, g = _find_row(wb["games"], room)
            finally:
                wb.close()
            return _clean(g) if g else None
        except Exception:
            time.sleep(0.1 * (attempt + 1))
    return None


def mutate(room, fn):
    """Run fn(game, wb) under the lock, then save. fn returns True if changed."""
    with db_lock():
        _ensure_db()
        wb = load_workbook(DB_PATH)
        ws = wb["games"]
        i, g = _find_row(ws, room)
        if g is None:
            return None
        g = _clean(g)
        if fn(g, wb["moves"]):
            g["updated"] = datetime.now().isoformat(timespec="seconds")
            _write_row(ws, i, g)
            _save(wb)
        return g


def log(ms, g, player, r, c, action):
    ms.append([g["room"], g["moves"], datetime.now().isoformat(timespec="seconds"),
               NAMES.get(player, "?"), r, c, action])


# ---------------------------------------------------------------- game logic
def to_grid(g):
    n = g["size"]
    return [[int(ch) for ch in g["board"][r * n:(r + 1) * n]] for r in range(n)]


def from_grid(grid):
    return "".join(str(v) for row in grid for v in row)


def neighbours(r, c, n):
    for dr, dc in DIRS:
        rr, cc = r + dr, c + dc
        if 0 <= rr < n and 0 <= cc < n:
            yield rr, cc


def find_path(grid, player, n):
    """BFS from the player's first edge to the opposite edge; returns a path or None."""
    if player == RED:
        starts = [(0, c) for c in range(n)]
        is_goal = lambda r, c: r == n - 1
    else:
        starts = [(r, 0) for r in range(n)]
        is_goal = lambda r, c: c == n - 1
    parent, q = {}, deque()
    for s in starts:
        if grid[s[0]][s[1]] == player:
            parent[s] = None
            q.append(s)
    while q:
        cur = q.popleft()
        if is_goal(*cur):
            path = []
            while cur is not None:
                path.append(cur)
                cur = parent[cur]
            return path
        for nb in neighbours(*cur, n):
            if nb not in parent and grid[nb[0]][nb[1]] == player:
                parent[nb] = cur
                q.append(nb)
    return None


def seat_of(g, token):
    if token and token == g["red_token"]:
        return RED
    if token and token == g["blue_token"]:
        return BLUE
    return 0


def both_seated(g):
    return bool(g["red_token"] and g["blue_token"])


def join_room(room, size, token, want):
    """Create the room if needed and claim a seat. Returns the game dict."""
    with db_lock():
        _ensure_db()
        wb = load_workbook(DB_PATH)
        ws = wb["games"]
        i, g = _find_row(ws, room)
        if g is None:
            g = {k: None for k in GAME_COLS}
            g.update(room=room, size=size, board="0" * (size * size), turn=RED,
                     moves=0, winner=0, swap_used=0, red_token="", blue_token="")
            i = ws.max_row + 1
        g = _clean(g)
        if not seat_of(g, token):
            order = {"Red": [RED, BLUE], "Blue": [BLUE, RED]}.get(want, [RED, BLUE])
            for seat in order:
                key = "red_token" if seat == RED else "blue_token"
                if not g[key]:
                    g[key] = token
                    break
        g["updated"] = datetime.now().isoformat(timespec="seconds")
        _write_row(ws, i, g)
        _save(wb)
        return g


def play_move(room, token, r, c):
    def fn(g, ms):
        seat = seat_of(g, token)
        grid = to_grid(g)
        n = g["size"]
        if (g["winner"] or not both_seated(g) or seat != g["turn"]
                or not (0 <= r < n and 0 <= c < n) or grid[r][c] != EMPTY):
            return False
        grid[r][c] = seat
        g["board"] = from_grid(grid)
        g["moves"] += 1
        g["last_r"], g["last_c"] = r, c
        if g["moves"] == 1:
            g["first_r"], g["first_c"] = r, c
        if find_path(grid, seat, n):
            g["winner"] = seat
        else:
            g["turn"] = BLUE if seat == RED else RED
        log(ms, g, seat, r + 1, c + 1, "move")
        return True

    mutate(room, fn)


def do_swap(room, token):
    def fn(g, ms):
        if not (g["moves"] == 1 and not g["swap_used"] and g["turn"] == BLUE
                and seat_of(g, token) == BLUE and not g["winner"]):
            return False
        grid = to_grid(g)
        r, c = g["first_r"], g["first_c"]
        grid[r][c] = EMPTY
        grid[c][r] = BLUE
        g["board"] = from_grid(grid)
        g["last_r"], g["last_c"] = c, r
        g["swap_used"] = 1
        g["first_r"] = g["first_c"] = None
        g["turn"] = RED
        g["moves"] += 1
        log(ms, g, BLUE, c + 1, r + 1, "swap")
        return True

    mutate(room, fn)


def reset_game(room, token):
    def fn(g, ms):
        if not seat_of(g, token):
            return False
        g.update(board="0" * (g["size"] ** 2), turn=RED, moves=0, winner=0,
                 swap_used=0, first_r=None, first_c=None, last_r=None, last_c=None)
        log(ms, g, seat_of(g, token), "", "", "reset")
        return True

    mutate(room, fn)


# ------------------------------------------------------------------------ CSS
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@500;700;800&display=swap');

[data-testid="stMain"] {
    background:
        radial-gradient(1100px 600px at 15% -10%, #26335f 0%, transparent 60%),
        radial-gradient(900px 600px at 100% 110%, #3b1f4a 0%, transparent 55%),
        #0e1326;
    color: #e8ecf8;
}
[data-testid="stMain"] h1, [data-testid="stMain"] h2, [data-testid="stMain"] p,
[data-testid="stMain"] label, [data-testid="stMain"] span,
[data-testid="stMain"] [data-testid="stCaptionContainer"] { color: #e8ecf8; }
[data-testid="stHeader"] { background: transparent; }

.hex-title {
    font-family: 'Poppins', sans-serif; font-weight: 800; font-size: 2.6rem;
    letter-spacing: .04em; text-align: center; margin: .2rem 0 0;
    background: linear-gradient(90deg, #ff6b6b 0%, #ffd166 50%, #4dabf7 100%);
    -webkit-background-clip: text; background-clip: text; color: transparent !important;
}
.hex-sub { text-align: center; opacity: .75; font-size: .95rem; margin-bottom: .8rem; }

.banner {
    max-width: 640px; margin: .4rem auto .6rem; padding: .7rem 1.1rem;
    border-radius: 14px; font-family: 'Poppins', sans-serif; font-weight: 700;
    display: flex; align-items: center; justify-content: center; gap: .7rem; text-align: center;
    background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.12);
    backdrop-filter: blur(6px); box-shadow: 0 8px 30px rgba(0,0,0,.35); color: #e8ecf8;
}
.banner .dot { width: 18px; height: 18px; border-radius: 50%; display: inline-block; flex: none; }
.banner .dot.r { background: radial-gradient(circle at 35% 30%, #ffb3b3, #e53935 55%, #7f1414);
                 box-shadow: 0 0 12px #ff5252; }
.banner .dot.b { background: radial-gradient(circle at 35% 30%, #b8dcff, #1e88e5 55%, #0b3a7a);
                 box-shadow: 0 0 12px #4dabf7; }
.banner .dot.w { background: #888; }
.banner small { font-weight: 500; opacity: .75; }
.banner.mine { border-color: rgba(120,255,170,.55); box-shadow: 0 0 26px rgba(120,255,170,.25); }
.banner.win { background: linear-gradient(90deg, rgba(255,209,102,.22), rgba(255,255,255,.06));
              border-color: rgba(255,209,102,.6); animation: glow 1.6s ease-in-out infinite; }
@keyframes glow { 50% { box-shadow: 0 0 34px rgba(255,209,102,.45); } }
.youare { text-align: center; font-size: .9rem; opacity: .85; margin-bottom: .4rem; }

.st-key-board {
    --bw: min(680px, 94vw);
    --w: calc(var(--bw) / __TOTAL__);
    --h: calc(var(--w) * 1.1547);
    width: var(--bw); margin: 0 auto; padding: 14px 0 calc(var(--h) * .3);
}
.st-key-board [data-testid="stVerticalBlock"] { gap: 0 !important; }
.st-key-board [data-testid="stHorizontalBlock"] {
    gap: 0 !important; flex-wrap: nowrap !important;
    height: calc(var(--w) * .866);
    align-items: flex-start !important;
}
.st-key-board [data-testid="stColumn"] { min-width: 0 !important; padding: 0 !important; }
.st-key-board [data-testid="stElementContainer"] { width: 100% !important; }
.st-key-board [data-testid="stButton"] { width: 100%; display: flex; justify-content: center; }

.st-key-board button {
    --hex: polygon(50% 0, 100% 25%, 100% 75%, 50% 100%, 0 75%, 0 25%);
    position: relative; width: calc(var(--w) * .95); height: calc(var(--h) * .95);
    min-height: 0 !important; padding: 0 !important; margin-top: calc(var(--h) * .025);
    border: none !important; border-radius: 0 !important; clip-path: var(--hex);
    color: transparent !important; font-size: 0 !important;
    transition: transform .15s ease, filter .15s ease;
}
.st-key-board button p { display: none; }
.st-key-board [data-testid="stButton"] { filter: drop-shadow(0 3px 3px rgba(0,0,0,.45)); }
.st-key-board button::after {
    content: ""; position: absolute; inset: 21% 17%; border-radius: 50%;
    opacity: 0; transform: scale(.4); transition: all .25s cubic-bezier(.2,1.6,.4,1);
}

[class*="st-key-hx-e0_"] button { background: linear-gradient(150deg, #46537a 0%, #2b3558 100%); }
[class*="st-key-hx-e1_"] button { background: linear-gradient(150deg, #7a465c 0%, #4a2a45 100%); }
[class*="st-key-hx-e2_"] button { background: linear-gradient(150deg, #3f5d94 0%, #263a66 100%); }
[class*="st-key-hx-e3_"] button { background: linear-gradient(150deg, #6d4f96 0%, #3c2c66 100%); }
[class*="st-key-hx-e"] button:not(:disabled):hover {
    cursor: pointer; filter: brightness(1.45) saturate(1.2); transform: scale(1.1); z-index: 5;
}
[class*="st-key-hx-e"] button:not(:disabled):hover::after { opacity: .35; transform: scale(1); background: #fff; }
.st-key-board button:disabled { opacity: 1 !important; cursor: default; }

[class*="st-key-hx-r"] button { background: linear-gradient(150deg, #5a2c3c 0%, #3a1c2c 100%); }
[class*="st-key-hx-b"] button { background: linear-gradient(150deg, #243e6c 0%, #172647 100%); }
[class*="st-key-hx-r"] button::after {
    opacity: 1; transform: scale(1);
    background: radial-gradient(circle at 34% 28%, #ffc1c1 0%, #ff5252 28%, #d32f2f 62%, #7f1414 100%);
    box-shadow: 0 2px 5px rgba(0,0,0,.6), inset 0 -3px 5px rgba(0,0,0,.35);
}
[class*="st-key-hx-b"] button::after {
    opacity: 1; transform: scale(1);
    background: radial-gradient(circle at 34% 28%, #c6e4ff 0%, #4dabf7 28%, #1976d2 62%, #0a2f6b 100%);
    box-shadow: 0 2px 5px rgba(0,0,0,.6), inset 0 -3px 5px rgba(0,0,0,.35);
}
[class*="st-key-hx-rl_"] button, [class*="st-key-hx-bl_"] button {
    background: linear-gradient(150deg, #e9e3b0 0%, #a89a48 100%);
}
[class*="st-key-hx-rw_"] button, [class*="st-key-hx-bw_"] button {
    background: linear-gradient(150deg, #fff1a8 0%, #f5b700 100%);
    animation: pulse 1.4s ease-in-out infinite;
}
@keyframes pulse { 50% { filter: brightness(1.3); transform: scale(1.05); } }

.legend { display: flex; gap: 1.2rem; justify-content: center; flex-wrap: wrap;
          font-size: .85rem; opacity: .85; margin-top: .6rem; }
.legend i { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: .4rem;
            vertical-align: -1px; }
</style>
"""


# ----------------------------------------------------------------- live board
@st.fragment(run_every=1)  # re-reads the Excel database every second
def game_view():
    room, token = st.session_state.room, st.session_state.token
    g = read_game(room)
    if g is None:
        st.warning("Waiting for the game database…")
        return

    n = g["size"]
    grid = to_grid(g)
    me = seat_of(g, token)
    winner = g["winner"]
    seated = both_seated(g)
    my_turn = bool(me) and seated and not winner and g["turn"] == me
    last = (g["last_r"], g["last_c"]) if g["last_r"] is not None else None
    path = set()
    if winner:
        path = set(find_path(grid, winner, n) or [])

    st.markdown(CSS.replace("__TOTAL__", str(n + (n - 1) / 2)), unsafe_allow_html=True)
    st.markdown('<div class="hex-title">⬡ HEX</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="hex-sub">Room <b>{room}</b> · live, updates every second</div>',
                unsafe_allow_html=True)

    # who am I
    if me:
        dot = "r" if me == RED else "b"
        st.markdown(f'<div class="youare">You are <b>{NAMES[me]}</b> — connect {GOAL[me]}</div>',
                    unsafe_allow_html=True)
    else:
        st.markdown('<div class="youare">👀 You are spectating (both seats are taken)</div>',
                    unsafe_allow_html=True)

    # status banner
    if winner:
        txt = f"🏆 {NAMES[winner]} wins!"
        if me:
            txt += " You won! 🎉" if me == winner else " Better luck next time."
        st.markdown(f'<div class="banner win"><span class="dot {"r" if winner == RED else "b"}"></span>{txt}</div>',
                    unsafe_allow_html=True)
    elif not seated:
        missing = NAMES[BLUE] if g["red_token"] else NAMES[RED]
        st.markdown(f'<div class="banner"><span class="dot w"></span>Waiting for {missing} to join… '
                    f'<small>share room code <b>{room}</b></small></div>', unsafe_allow_html=True)
    else:
        t = g["turn"]
        label = "Your turn!" if my_turn else f"Waiting for {NAMES[t]}…"
        st.markdown(f'<div class="banner {"mine" if my_turn else ""}"><span class="dot {"r" if t == RED else "b"}"></span>'
                    f'{label} <small>{NAMES[t]} to move</small></div>', unsafe_allow_html=True)

    # swap offer (Blue only, right after Red's first move)
    if (me == BLUE and seated and g["moves"] == 1 and not g["swap_used"]
            and not winner and g["turn"] == BLUE):
        _, mid, _ = st.columns([1, 2, 1])
        with mid:
            st.button(
                f"🔁 Swap: take Red's opening stone (becomes Blue at row "
                f"{g['first_c'] + 1}, col {g['first_r'] + 1})",
                use_container_width=True, key="swap_btn",
                on_click=do_swap, args=(room, token),
            )

    def tile_kind(r, c):
        v = grid[r][c]
        if v == EMPTY:
            return "e" + str((1 if r in (0, n - 1) else 0) + (2 if c in (0, n - 1) else 0))
        tag = "r" if v == RED else "b"
        if (r, c) in path:
            return tag + "w"
        if last == (r, c):
            return tag + "l"
        return tag

    with st.container(key="board"):
        for r in range(n):
            weights = []
            if r > 0:
                weights.append(r * 0.5)
            weights += [1] * n
            if n - 1 - r > 0:
                weights.append((n - 1 - r) * 0.5)
            cols = st.columns(weights, gap="small")
            off = 1 if r > 0 else 0
            for c in range(n):
                with cols[c + off]:
                    st.button(
                        BLANK,
                        key=f"hx-{tile_kind(r, c)}_{r}_{c}",
                        disabled=(grid[r][c] != EMPTY) or not my_turn,
                        on_click=play_move, args=(room, token, r, c),
                        help=f"row {r + 1}, col {c + 1}",
                    )

    st.markdown(
        """<div class="legend">
  <span><i style="background:#e53935"></i>Red: top ↔ bottom</span>
  <span><i style="background:#1e88e5"></i>Blue: left ↔ right</span>
  <span><i style="background:#c9bb5a"></i>Last move</span>
  <span><i style="background:#f5b700"></i>Winning chain</span></div>""",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------- lobby
def lobby():
    st.markdown(CSS.replace("__TOTAL__", "16.5"), unsafe_allow_html=True)
    st.markdown('<div class="hex-title">⬡ HEX ONLINE</div>', unsafe_allow_html=True)
    st.markdown('<div class="hex-sub">Create or join a room and play a friend in real time.</div>',
                unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        # Pick the suggested code ONCE per session. (Generating a new random default on
        # every rerun made Streamlit treat the input as a new widget and reset the code.)
        if "room_input" not in st.session_state:
            st.session_state.room_input = (
                st.query_params.get("room")
                or "".join(random.choices(string.ascii_uppercase, k=4))
            ).upper()
        room = st.text_input("Room code", key="room_input", max_chars=12).strip().upper()
        c1, c2 = st.columns(2)
        size = c1.select_slider("Board size (new rooms)", options=[5, 7, 9, 11, 13], value=11)
        want = c2.radio("Play as", ["Any", "Red", "Blue"], horizontal=True)
        st.caption("🔴 Red connects top ↔ bottom · 🔵 Blue connects left ↔ right")
        if st.button("▶ Join / create room", type="primary", use_container_width=True) and room:
            token = uuid.uuid4().hex
            join_room(room, size, token, want)
            st.session_state.room, st.session_state.token = room, token
            st.query_params["room"], st.query_params["token"] = room, token  # survives refresh
            st.rerun()


# ------------------------------------------------------------------------ main
if "room" not in st.session_state:
    qp = st.query_params
    if qp.get("room") and qp.get("token") and read_game(qp["room"].upper()):
        st.session_state.room, st.session_state.token = qp["room"].upper(), qp["token"]

if "room" not in st.session_state:
    lobby()
else:
    room, token = st.session_state.room, st.session_state.token
    with st.sidebar:
        st.header(f"Room {room}")
        st.write("Invite your opponent: open this app and type the room code "
                 f"**{room}** (or add `?room={room}` to the app URL).")
        st.caption("⚠️ Don't send your browser's full URL: it contains your private seat "
                   "token (`token=…`), so the other person would take over your seat.")
        if st.button("🔄 New game (same room)", use_container_width=True):
            reset_game(room, token)
        if st.button("🚪 Leave room", use_container_width=True):
            for k in ("room", "token"):
                st.session_state.pop(k, None)
            st.query_params.clear()
            st.rerun()
        st.markdown(
            f"""
**Rules**
- Click an empty hex on your turn.
- Corners count for both adjacent edges.
- **Swap rule:** after Red's first move, Blue may swap instead of playing.
- **Bridges:** two stones sharing two empty neighbours are effectively connected.

Database: `{DB_PATH}`
"""
        )
    game_view()
