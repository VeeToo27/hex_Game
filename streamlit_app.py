"""
Hex (Matiks-style) for Streamlit, with a CSS-styled hexagon board.

Run:  pip install -U streamlit  &&  streamlit run app.py
(Needs Streamlit >= 1.39, which adds `st-key-*` CSS classes used for styling.)

Rules
- Two players alternate placing one stone on any empty hex. Stones never move.
- Red connects TOP <-> BOTTOM.  Blue connects LEFT <-> RIGHT.
- Corner hexes touch two edges, so they count for both adjacent sides.
- No draws are possible in Hex.
- Swap (pie) rule: after Red's first move, Blue may swap. The stone is reflected
  across the long diagonal and becomes Blue's, then Red moves again.
"""

from collections import deque

import streamlit as st

st.set_page_config(page_title="Hex", page_icon="⬡", layout="wide")

EMPTY, RED, BLUE = 0, 1, 2
NAMES = {RED: "Red", BLUE: "Blue"}
GOAL = {RED: "top ↔ bottom", BLUE: "left ↔ right"}
DIRS = [(0, -1), (0, 1), (-1, 0), (-1, 1), (1, -1), (1, 0)]
BLANK = "\u00a0"


# ---------------------------------------------------------------- game logic
def new_game(n: int):
    st.session_state.n = n
    st.session_state.board = [[EMPTY] * n for _ in range(n)]
    st.session_state.turn = RED
    st.session_state.moves = 0
    st.session_state.first = None
    st.session_state.swap_used = False
    st.session_state.winner = None
    st.session_state.path = set()
    st.session_state.last = None


def neighbours(r, c, n):
    for dr, dc in DIRS:
        rr, cc = r + dr, c + dc
        if 0 <= rr < n and 0 <= cc < n:
            yield rr, cc


def find_path(board, player, n):
    """BFS from the player's first edge to the opposite edge; returns a path or None."""
    if player == RED:
        starts = [(0, c) for c in range(n)]
        is_goal = lambda r, c: r == n - 1
    else:
        starts = [(r, 0) for r in range(n)]
        is_goal = lambda r, c: c == n - 1

    parent, q = {}, deque()
    for s in starts:
        if board[s[0]][s[1]] == player:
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
            if nb not in parent and board[nb[0]][nb[1]] == player:
                parent[nb] = cur
                q.append(nb)
    return None


def check_win(player):
    path = find_path(st.session_state.board, player, st.session_state.n)
    if path:
        st.session_state.winner = player
        st.session_state.path = set(path)
        return True
    return False


def play(r, c):
    s = st.session_state
    if s.winner or s.board[r][c] != EMPTY:
        return
    s.board[r][c] = s.turn
    s.last = (r, c)
    s.moves += 1
    if s.moves == 1:
        s.first = (r, c)
    if check_win(s.turn):
        return
    s.turn = BLUE if s.turn == RED else RED


def do_swap():
    s = st.session_state
    r, c = s.first
    s.board[r][c] = EMPTY
    s.board[c][r] = BLUE
    s.last = (c, r)
    s.swap_used = True
    s.first = None
    s.turn = RED
    s.moves += 1


# ------------------------------------------------------------------------ CSS
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@500;700;800&display=swap');

/* ---------- page ---------- */
[data-testid="stMain"] {
    background:
        radial-gradient(1100px 600px at 15% -10%, #26335f 0%, transparent 60%),
        radial-gradient(900px 600px at 100% 110%, #3b1f4a 0%, transparent 55%),
        #0e1326;
    color: #e8ecf8;
}
[data-testid="stMain"] h1, [data-testid="stMain"] p,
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

/* ---------- status banner ---------- */
.banner {
    max-width: 640px; margin: .4rem auto 1rem; padding: .7rem 1.1rem;
    border-radius: 14px; font-family: 'Poppins', sans-serif; font-weight: 700;
    display: flex; align-items: center; justify-content: center; gap: .7rem;
    background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.12);
    backdrop-filter: blur(6px); box-shadow: 0 8px 30px rgba(0,0,0,.35);
}
.banner .dot { width: 18px; height: 18px; border-radius: 50%; display: inline-block; }
.banner .dot.r { background: radial-gradient(circle at 35% 30%, #ffb3b3, #e53935 55%, #7f1414);
                 box-shadow: 0 0 12px #ff5252; }
.banner .dot.b { background: radial-gradient(circle at 35% 30%, #b8dcff, #1e88e5 55%, #0b3a7a);
                 box-shadow: 0 0 12px #4dabf7; }
.banner small { font-weight: 500; opacity: .75; }
.banner.win { background: linear-gradient(90deg, rgba(255,209,102,.22), rgba(255,255,255,.06));
              border-color: rgba(255,209,102,.6); animation: glow 1.6s ease-in-out infinite; }
@keyframes glow { 50% { box-shadow: 0 0 34px rgba(255,209,102,.45); } }

/* ---------- board geometry ---------- */
.st-key-board {
    --bw: min(680px, 94vw);
    --w: calc(var(--bw) / __TOTAL__);     /* width of one hex column  */
    --h: calc(var(--w) * 1.1547);         /* height of one pointy-top hex */
    width: var(--bw); margin: 0 auto; padding: 14px 0 calc(var(--h) * .3);
}
.st-key-board [data-testid="stVerticalBlock"] { gap: 0 !important; }
.st-key-board [data-testid="stHorizontalBlock"] {
    gap: 0 !important; flex-wrap: nowrap !important;
    height: calc(var(--w) * .866);        /* rows interlock: 3/4 of hex height */
    align-items: flex-start !important;
}
.st-key-board [data-testid="stColumn"] { min-width: 0 !important; padding: 0 !important; }
.st-key-board [data-testid="stElementContainer"] { width: 100% !important; }
.st-key-board [data-testid="stButton"] { width: 100%; display: flex; justify-content: center; }

/* every hex */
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

/* stone (circle inside the hex) */
.st-key-board button::after {
    content: ""; position: absolute; inset: 21% 17%; border-radius: 50%;
    opacity: 0; transform: scale(.4); transition: all .25s cubic-bezier(.2,1.6,.4,1);
}

/* ---------- empty tiles (edge tiles are tinted with the owner's colour) ---------- */
[class*="st-key-hx-e0_"] button { background: linear-gradient(150deg, #46537a 0%, #2b3558 100%); }
[class*="st-key-hx-e1_"] button { background: linear-gradient(150deg, #7a465c 0%, #4a2a45 100%); }
[class*="st-key-hx-e2_"] button { background: linear-gradient(150deg, #3f5d94 0%, #263a66 100%); }
[class*="st-key-hx-e3_"] button { background: linear-gradient(150deg, #6d4f96 0%, #3c2c66 100%); }
[class*="st-key-hx-e"] button:not(:disabled):hover {
    cursor: pointer; filter: brightness(1.45) saturate(1.2); transform: scale(1.1); z-index: 5;
}
[class*="st-key-hx-e"] button:not(:disabled):hover::after {
    opacity: .35; transform: scale(1); background: #fff;
}
.st-key-board button:disabled { opacity: 1 !important; cursor: default; }

/* ---------- stones ---------- */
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

/* last move: bright rim on the tile */
[class*="st-key-hx-rl_"] button, [class*="st-key-hx-bl_"] button {
    background: linear-gradient(150deg, #e9e3b0 0%, #a89a48 100%);
}

/* winning chain: golden tiles that pulse */
[class*="st-key-hx-rw_"] button, [class*="st-key-hx-bw_"] button {
    background: linear-gradient(150deg, #fff1a8 0%, #f5b700 100%);
    animation: pulse 1.4s ease-in-out infinite;
}
@keyframes pulse { 50% { filter: brightness(1.3); transform: scale(1.05); } }

/* ---------- legend ---------- */
.legend { display: flex; gap: 1.2rem; justify-content: center; flex-wrap: wrap;
          font-size: .85rem; opacity: .85; margin-top: .6rem; }
.legend i { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: .4rem;
            vertical-align: -1px; }
</style>
"""


# ------------------------------------------------------------------------ UI
if "board" not in st.session_state:
    new_game(11)

s = st.session_state
n = s.n

total_weight = n + (n - 1) / 2  # every row has the same total column weight
st.markdown(CSS.replace("__TOTAL__", str(total_weight)), unsafe_allow_html=True)

st.markdown('<div class="hex-title">⬡ HEX</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="hex-sub">Connect your two sides before your opponent does.</div>',
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("Game")
    size = st.select_slider("Board size", options=[5, 7, 9, 11, 13], value=n)
    if st.button("🔄 New game", use_container_width=True):
        new_game(size)
        st.rerun()
    if size != n:
        st.info("Press **New game** to apply the new size.")
    st.markdown(
        """
**How to play**
- Click an empty hex to place a stone.
- 🔴 Red: **top ↔ bottom**
- 🔵 Blue: **left ↔ right**
- Corners count for both adjacent edges.
- **Swap rule:** after Red's first move, Blue may swap instead of playing.
- **Bridges:** two stones sharing two empty neighbours are as good as
  connected. If the opponent takes one gap, take the other.
"""
    )

# status banner
if s.winner:
    c = "r" if s.winner == RED else "b"
    st.markdown(
        f'<div class="banner win"><span class="dot {c}"></span>'
        f'🏆 {NAMES[s.winner]} wins! <small>{GOAL[s.winner]} connected</small></div>',
        unsafe_allow_html=True,
    )
else:
    c = "r" if s.turn == RED else "b"
    st.markdown(
        f'<div class="banner"><span class="dot {c}"></span>'
        f'{NAMES[s.turn]} to move <small>connect {GOAL[s.turn]}</small></div>',
        unsafe_allow_html=True,
    )

# swap offer
if s.moves == 1 and not s.swap_used and not s.winner and s.turn == BLUE:
    fr, fc = s.first
    left, mid, right = st.columns([1, 2, 1])
    with mid:
        if st.button(
            f"🔁 Swap: take Red's opening stone (becomes Blue at row {fc + 1}, col {fr + 1})",
            use_container_width=True,
        ):
            do_swap()
            st.rerun()


def tile_kind(r, c):
    """Return the key prefix that CSS uses to pick the tile's look."""
    v = s.board[r][c]
    if v == EMPTY:
        red_edge = r in (0, n - 1)
        blue_edge = c in (0, n - 1)
        return "e" + str((1 if red_edge else 0) + (2 if blue_edge else 0))
    tag = "r" if v == RED else "b"
    if (r, c) in s.path:
        return tag + "w"
    if s.last == (r, c):
        return tag + "l"
    return tag


# board (row r is indented by r half-cells, forming the rhombus)
with st.container(key="board"):
    for r in range(n):
        weights = []
        if r > 0:
            weights.append(r * 0.5)
        weights += [1] * n
        if n - 1 - r > 0:
            weights.append((n - 1 - r) * 0.5)
        cols = st.columns(weights, gap="small")
        offset = 1 if r > 0 else 0
        for c in range(n):
            with cols[c + offset]:
                st.button(
                    BLANK,
                    key=f"hx-{tile_kind(r, c)}_{r}_{c}",
                    disabled=(s.board[r][c] != EMPTY) or s.winner is not None,
                    on_click=play,
                    args=(r, c),
                    help=f"row {r + 1}, col {c + 1}",
                )

st.markdown(
    """
<div class="legend">
  <span><i style="background:#e53935"></i>Red: top ↔ bottom</span>
  <span><i style="background:#1e88e5"></i>Blue: left ↔ right</span>
  <span><i style="background:#c9bb5a"></i>Last move</span>
  <span><i style="background:#f5b700"></i>Winning chain</span>
</div>
""",
    unsafe_allow_html=True,
)
