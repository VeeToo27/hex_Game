"""
Hex (Matiks-style) for Streamlit.

Run:  pip install streamlit  &&  streamlit run app.py

Rules implemented
- Two players alternate placing one stone on any empty hex. Stones never move.
- 🔴 Red connects TOP <-> BOTTOM.  🔵 Blue connects LEFT <-> RIGHT.
- Corner hexes touch two edges, so they count for both adjacent sides.
- No draws: the board always produces exactly one winner.
- Swap (pie) rule: after Red's first move, Blue may swap. The first stone is
  reflected across the long diagonal and becomes Blue's, then Red moves again.
"""

from collections import deque

import streamlit as st

st.set_page_config(page_title="Hex", page_icon="⬡", layout="wide")

EMPTY, RED, BLUE = 0, 1, 2
NAMES = {RED: "Red 🔴", BLUE: "Blue 🔵"}
GOAL = {RED: "top ↔ bottom", BLUE: "left ↔ right"}
# Neighbours on a rhombus board where row r is shifted right by r/2
DIRS = [(0, -1), (0, 1), (-1, 0), (-1, 1), (1, -1), (1, 0)]


# ---------------------------------------------------------------- game logic
def new_game(n: int):
    st.session_state.n = n
    st.session_state.board = [[EMPTY] * n for _ in range(n)]
    st.session_state.turn = RED
    st.session_state.moves = 0
    st.session_state.first = None      # position of the opening stone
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
    """BFS from the player's first edge to the second edge. Returns a path or None."""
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
    """Pie rule: Blue takes over Red's opening stone (reflected), Red moves next."""
    s = st.session_state
    r, c = s.first
    s.board[r][c] = EMPTY
    s.board[c][r] = BLUE
    s.last = (c, r)
    s.swap_used = True
    s.first = None
    s.turn = RED
    s.moves += 1


# ------------------------------------------------------------------------ UI
if "board" not in st.session_state:
    new_game(11)

s = st.session_state
n = s.n

st.markdown(
    """
    <style>
    /* keep the hex rows on one line, even on narrow screens */
    div[data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 0.15rem !important; }
    div[data-testid="stColumn"] { min-width: 0 !important; }
    div[data-testid="stColumn"] button {
        padding: 0 !important; min-height: 2.1rem; height: 2.1rem; width: 100%;
        line-height: 1; border-radius: 50%; font-size: 1.05rem;
    }
    div[data-testid="stVerticalBlock"] { gap: 0.15rem; }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("⬡ Hex")
st.caption(
    "🔴 Red connects **top ↔ bottom** · 🔵 Blue connects **left ↔ right** · "
    "first to build an unbroken chain wins. No draws are possible."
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
- Click an empty hex to place your stone.
- Corner hexes count for both adjacent edges.
- **Swap rule:** after Red's first move, Blue may swap instead of playing.
- Tip: two stones with two shared empty neighbours form a **bridge** — if the
  opponent takes one, take the other.
"""
    )

# Status bar
if s.winner:
    st.success(f"🏆 {NAMES[s.winner]} wins by connecting {GOAL[s.winner]}!")
else:
    st.info(f"**{NAMES[s.turn]}** to move — connect {GOAL[s.turn]}")

# Swap offer
if s.moves == 1 and not s.swap_used and not s.winner and s.turn == BLUE:
    fr, fc = s.first
    if st.button(
        f"🔁 Swap (take Red's opening stone, reflected to row {fc + 1}, col {fr + 1})"
    ):
        do_swap()
        st.rerun()

# Board: row r is indented by r half-cells to form the rhombus
for r in range(n):
    weights = []
    if r > 0:
        weights.append(r * 0.5)
    weights += [1] * n
    if n - 1 - r > 0:
        weights.append((n - 1 - r) * 0.5)
    cols = st.columns(weights)
    offset = 1 if r > 0 else 0
    for c in range(n):
        v = s.board[r][c]
        on_path = (r, c) in s.path
        if v == RED:
            label = "🟥" if on_path else "🔴"
        elif v == BLUE:
            label = "🟦" if on_path else "🔵"
        else:
            label = "⬡"
        if s.last == (r, c) and not on_path:
            label = "🟠" if v == RED else "🟣"  # highlight the latest stone
        with cols[c + offset]:
            st.button(
                label,
                key=f"cell_{r}_{c}",
                disabled=(v != EMPTY) or s.winner is not None,
                on_click=play,
                args=(r, c),
                help=f"row {r + 1}, col {c + 1}",
            )

st.caption("🟠 / 🟣 = last stone placed (Red / Blue). 🟥 / 🟦 = winning chain.")
