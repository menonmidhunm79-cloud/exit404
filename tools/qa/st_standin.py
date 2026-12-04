"""
A minimal Streamlit stand-in for headless UI click-through checks.

It is NOT Streamlit. It reproduces the parts of Streamlit's execution model that
EXIT 404 depends on, so every screen can be rendered and every button clicked
without a browser:

* the whole script (app.py) re-runs on every interaction;
* a clicked button's on_click callback runs *before* the rerun, and the button
  returns True during that rerun;
* widget values persist in st.session_state under their key;
* @st.cache_data returns a fresh copy on every call (Streamlit pickles cached values).

Anything rendered is recorded in `Recorder` so checks can assert on HTML, buttons
and media. Install with `install()` before importing any game module.
"""

from __future__ import annotations

import copy
import functools
import sys
import types
from contextlib import contextmanager
from typing import Any, Callable, Dict, List, Optional


class SessionState(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name, value):
        self[name] = value

    def __delattr__(self, name):
        del self[name]


class Recorder:
    def __init__(self):
        self.reset()

    def reset(self):
        self.html: List[str] = []
        self.buttons: Dict[str, Dict[str, Any]] = {}
        self.widgets: Dict[str, Dict[str, Any]] = {}
        self.videos: List[Dict[str, Any]] = []
        self.containers: List[str] = []
        self.messages: List[tuple] = []
        self.duplicate_keys: List[str] = []

    @property
    def text(self) -> str:
        """Rendered page content, without the global <style> sheets."""
        return "\n".join(h for h in self.html if not h.lstrip().startswith("<style"))

    @property
    def styles(self) -> str:
        return "\n".join(h for h in self.html if h.lstrip().startswith("<style"))

    def _key(self, key, kind):
        if key is None:
            return
        if key in self.buttons or key in self.widgets:
            self.duplicate_keys.append(key)   # real Streamlit raises DuplicateWidgetID


REC = Recorder()
STATE = SessionState()
QUERY = {}
_clicked: Optional[str] = None
_cache: Dict[Any, Any] = {}


@contextmanager
def _ctx(name: str = ""):
    if name:
        REC.containers.append(name)
    yield _Delta()


class _Delta:
    """Returned by containers/columns; supports both `with` and method calls."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __getattr__(self, item):
        return getattr(_module, item)


def _make_module() -> types.ModuleType:
    st = types.ModuleType("streamlit")
    st.__version__ = "standin-1.50"
    st.session_state = STATE
    st.query_params = QUERY

    def set_page_config(**_kw):
        return None

    def cache_data(func=None, **_kw):
        def deco(f):
            @functools.wraps(f)
            def wrapper(*a, **k):
                key = (f.__qualname__, a, tuple(sorted(k.items())))
                if key not in _cache:
                    _cache[key] = f(*a, **k)
                return copy.deepcopy(_cache[key])
            wrapper.clear = _cache.clear
            return wrapper
        return deco(func) if callable(func) else deco

    def markdown(body, unsafe_allow_html=False, **_kw):
        REC.html.append(str(body))

    def html(body, **_kw):
        REC.html.append(str(body))

    def container(key=None, border=None, **_kw):
        return _CtxObj(key or "")

    def columns(spec, gap=None, **_kw):
        n = spec if isinstance(spec, int) else len(spec)
        return [_CtxObj("") for _ in range(n)]

    def tabs(labels, **_kw):
        REC.containers.extend(f"tab:{l}" for l in labels)
        return [_CtxObj("") for _ in labels]

    def expander(label, expanded=False, **_kw):
        REC.html.append(f"<expander>{label}</expander>")
        return _CtxObj("")

    def button(label, key=None, on_click=None, args=None, kwargs=None, type="secondary", icon=None,
               disabled=False, use_container_width=None, help=None, width=None, **_kw):
        key = key or f"btn:{label}"
        REC._key(key, "button")
        REC.buttons[key] = dict(label=label, on_click=on_click, args=args or (), kwargs=kwargs or {},
                                disabled=disabled, type=type)
        return _clicked == key

    def _widget(kind, label, options=None, key=None, index=0, default=None, value=None, format_func=None, **kw):
        key = key or f"{kind}:{label}"
        REC._key(key, kind)
        opts = list(options) if options is not None else []
        REC.widgets[key] = dict(kind=kind, label=label, options=opts, format_func=format_func)
        if key in STATE:
            return STATE[key]
        if kind == "multiselect":
            val = list(default or [])
        elif kind == "text_input":
            val = value or ""
        elif kind in ("pills",):
            val = default
        elif index is None or not opts:
            val = None
        else:
            val = opts[index]
        STATE[key] = val
        return val

    def selectbox(label, options, index=0, key=None, **kw):
        return _widget("selectbox", label, options, key, index=index, **kw)

    def radio(label, options, index=0, key=None, **kw):
        return _widget("radio", label, options, key, index=index, **kw)

    def pills(label, options, selection_mode="single", key=None, default=None, **kw):
        return _widget("pills", label, options, key, default=default, **kw)

    def multiselect(label, options, default=None, key=None, **kw):
        return _widget("multiselect", label, options, key, default=default, **kw)

    def text_input(label, value="", key=None, **kw):
        return _widget("text_input", label, None, key, value=value, **kw)

    def video(data, format="video/mp4", start_time=0, autoplay=False, loop=False, muted=False, width=None, **kw):
        REC.videos.append(dict(data=data, format=format, autoplay=autoplay, loop=loop, muted=muted, width=width, **kw))

    def plotly_chart(fig, **_kw):
        REC.html.append("<plotly-chart/>")

    def dataframe(df, **_kw):
        REC.html.append(f"<dataframe rows={len(df)}/>")

    def _msg(kind):
        def f(body, **_kw):
            REC.messages.append((kind, str(body)))
            REC.html.append(f"<{kind}>{body}</{kind}>")
        return f

    def rerun():
        raise _Rerun()

    st.set_page_config = set_page_config
    st.cache_data = cache_data
    st.cache_resource = cache_data
    st.markdown = markdown
    st.html = html
    st.container = container
    st.columns = columns
    st.tabs = tabs
    st.expander = expander
    st.button = button
    st.selectbox = selectbox
    st.radio = radio
    st.pills = pills
    st.multiselect = multiselect
    st.text_input = text_input
    st.video = video
    st.plotly_chart = plotly_chart
    st.dataframe = dataframe
    st.warning = _msg("warning")
    st.error = _msg("error")
    st.info = _msg("info")
    st.success = _msg("success")
    st.caption = markdown
    st.rerun = rerun
    st.toast = _msg("toast")

    comps = types.ModuleType("streamlit.components")
    v1 = types.ModuleType("streamlit.components.v1")
    v1.html = lambda body, **_kw: REC.html.append(f"<iframe>{body}</iframe>")
    comps.v1 = v1
    st.components = comps
    return st


class _CtxObj(_Delta):
    def __init__(self, name):
        if name:
            REC.containers.append(name)


class _Rerun(Exception):
    pass


_module = _make_module()


def install() -> types.ModuleType:
    sys.modules["streamlit"] = _module
    sys.modules["streamlit.components"] = _module.components
    sys.modules["streamlit.components.v1"] = _module.components.v1
    return _module


class App:
    """Runs app.py like `streamlit run`: one full script execution per interaction."""

    def __init__(self, app_path: str):
        self.app_path = app_path
        with open(app_path, encoding="utf-8") as fh:
            self.code = compile(fh.read(), app_path, "exec")
        self.runs = 0

    def run(self, click: Optional[str] = None, set_widgets: Optional[Dict[str, Any]] = None) -> Recorder:
        global _clicked
        if click is not None:
            spec = REC.buttons.get(click)
            if spec is None:
                raise KeyError(f"no button '{click}' on the current screen; have: {sorted(REC.buttons)[:40]}")
            if spec["disabled"]:
                raise RuntimeError(f"button '{click}' is disabled")
            if spec["on_click"]:
                spec["on_click"](*spec["args"], **spec["kwargs"])
        for k, v in (set_widgets or {}).items():
            STATE[k] = v
        _clicked = click
        for _ in range(3):
            REC.reset()
            try:
                exec(self.code, {"__name__": "__main__", "__file__": self.app_path})
                break
            except _Rerun:
                _clicked = None
                continue
        _clicked = None
        self.runs += 1
        return REC

    @staticmethod
    def new_session():
        """A brand-new browser session (session state cleared; caches kept, as in Streamlit)."""
        STATE.clear()
        REC.reset()
