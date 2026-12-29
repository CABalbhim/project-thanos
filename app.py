import asyncio, re, yaml
import streamlit as st
from dotenv import load_dotenv
from orchestration import core
from providers import adapters

load_dotenv()
cfg = yaml.safe_load(open("config/models.yaml"))
st.set_page_config("Project Thanos", "🟣", layout="wide")
st.title("Project Thanos")
safe = lambda s: re.sub(r"!\[", "[", s)  # no remote images from model output

with st.sidebar:
    demo = st.toggle("Offline demo (mock answers)", True)
    mode = st.radio("Mode", ["Selected team", "Single model", "All six"])
    single = st.selectbox("Single model", list(cfg)) if mode == "Single model" else None
    cap = st.number_input("Spending cap per request (USD)", 0.0, 50.0, 0.25, 0.05)
    max_out = st.slider("Output tokens per call", 200, 4000, 1000, 100)

for col, (p, c) in zip(st.columns(6), cfg.items()):
    state = "demo" if demo else (adapters.ready(c) or "ready")
    col.markdown(f"<div style='border-top:8px solid {c['color']};padding-top:8px'><b>{c['name']}</b><br>{c['stone']} stone, {c['role']}<br><small>{state}</small></div>", unsafe_allow_html=True)

prompt = st.text_area("Your objective", open("sample_data/demo.txt").read(), height=110)
available = [p for p in cfg if demo or not adapters.ready(cfg[p])]
ids = core.route(prompt, mode, available, single)
if not ids:
    st.warning("No provider is ready. Turn on offline demo, or add a key, model ID and prices.")
    st.stop()
names = ", ".join(cfg[p]["name"] for p in ids)
st.graphviz_chart("digraph{rankdir=LR;bgcolor=transparent;" + "".join(f'Objective->"{cfg[p]["name"]}"->Review;' for p in ids) + "Review->Final}")
cost = 0 if demo else core.estimate(prompt, ids, cfg, max_out)
st.write(f"Will use: {names}. Estimated cost: ${cost:.4f}")
ok = demo or st.checkbox(f"Send this prompt to {names}. It contains nothing they shouldn't see.", key=f"ok-{names}-{hash(prompt)}")
if st.button("Run", type="primary", disabled=not (ok and prompt.strip() and cost <= cap)):
    with st.spinner("Working. Use Stop at the top right to cancel."):
        out = asyncio.run(core.run(prompt, ids, cfg, max_out, demo, cap))
    core.save(prompt, out)
    st.session_state.out = out
if not demo and cost > cap: st.error("Over your cap. Lower output tokens, use fewer models or raise the cap.")

if out := st.session_state.get("out"):
    st.subheader("Final answer")
    st.markdown(safe(out["final"] or "Every provider failed. See the errors below."))
    for e in out["errors"]: st.warning(e)
    for tab, a in zip(st.tabs([cfg[a.provider]["name"] for a in out["answers"]]), out["answers"]):
        tab.markdown(safe(a.text) if not a.error else f"Error: {a.error}")
        tab.caption(f"Model {a.model}, {a.seconds}s, {a.tokens_in} tokens in, {a.tokens_out} out")
    with st.expander("Review notes"): st.markdown(safe(out["review"] or "No review for a single answer."))
    st.download_button("Export to Markdown", "# Final answer\n\n" + out["final"] + "".join(f"\n\n## {cfg[a.provider]['name']}\n\n{a.text or a.error}" for a in out["answers"]), "thanos.md")

with st.expander("History"):
    for at, p in core.db().execute("select at, prompt from runs order by at desc limit 20"):
        st.text(f"{at}  {p[:90]}")
    if st.button("Delete all history"):
        with core.db() as c: c.execute("delete from runs")
        st.session_state.pop("out", None)
        st.rerun()
