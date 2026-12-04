# pages/

Streamlit multipage directory. Every `.py` file placed here becomes a page in
the sidebar navigation (ordered by filename prefix, e.g. `1_Case_Board.py`).

EXIT 404 does **not** use multipage navigation: since Phase 2 every game
screen lives in `screens/` and is routed through session state by `app.py`
(see `engines/navigation.py`). Keep this folder free of `.py` files, or
Streamlit will add its own sidebar navigation next to the game's.

Add a new screen by creating `screens/<name>.py` with a `render(ctx)`
function, registering it in `screens/__init__.py` and `config.SCREENS`.

If a standalone utility page is ever needed, it should start with:

```python
import streamlit as st
import config
from components import load_global_styles

st.set_page_config(page_title="...", page_icon=config.PAGE_ICON, layout=config.LAYOUT)
load_global_styles()
```
