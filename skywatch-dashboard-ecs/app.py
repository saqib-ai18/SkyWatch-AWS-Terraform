"""
SkyWatch — live airspace dashboard.

Reads the SkyWatch analytics API (API Gateway -> Query Lambda -> DynamoDB)
and renders it as an air traffic control board.

Visual language is borrowed from ATC flight progress strips: the printed
paper slips a controller slides across a board, one per aircraft, dense
monospace data blocks and hard horizontal rules. Colour follows the
SkyWatch deck (navy / teal / coral) so the dashboard and the presentation
read as one project.

Run:  streamlit run app.py
"""

import datetime as dt

import pandas as pd
import requests
import streamlit as st

# --------------------------------------------------------------------------
# Page setup
# --------------------------------------------------------------------------
st.set_page_config(
    page_title="SkyWatch — airspace board",
    page_icon="✈",
    layout="wide",
    initial_sidebar_state="expanded",
)

INK = "#0B2545"        # deck navy
INK_2 = "#13315C"
TEAL = "#0F6E56"       # deck teal
CORAL = "#B5461E"      # deck coral
AMBER = "#8A5A0B"
STRIP = "#F2EFE4"      # manila flight strip
RULE = "#C9C4B4"

st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Barlow+Condensed:wght@500;600;700&display=swap');

html, body, [class*="css"] {{ font-family: 'IBM Plex Mono', monospace; }}

.block-container {{ padding-top: 2.2rem; max-width: 1500px; }}

.sw-head {{
  font-family: 'Barlow Condensed', sans-serif;
  font-size: 3.1rem; font-weight: 700; letter-spacing: .04em;
  color: {INK}; line-height: 1; margin: 0;
}}
.sw-sub {{
  font-size: .78rem; letter-spacing: .22em; text-transform: uppercase;
  color: {TEAL}; font-weight: 600; margin: .35rem 0 0 .12rem;
}}
.sw-rule {{ border: 0; border-top: 2px solid {INK}; margin: .8rem 0 1.4rem; }}

/* data block — the KPI, styled like a radar readout, not a card */
.sw-block {{ border-left: 3px solid {TEAL}; padding: .1rem 0 .1rem .8rem; }}
.sw-block .v {{
  font-family: 'Barlow Condensed', sans-serif;
  font-size: 2.6rem; font-weight: 700; color: {INK}; line-height: 1;
}}
.sw-block .k {{
  font-size: .68rem; letter-spacing: .16em; text-transform: uppercase;
  color: #5F6B76; margin-top: .25rem;
}}

/* flight progress strip */
.strip {{
  background: {STRIP};
  border: 1px solid {RULE};
  border-left: 5px solid {TEAL};
  padding: .5rem .8rem; margin-bottom: .35rem;
  display: flex; gap: 1.6rem; align-items: baseline;
  font-size: .82rem;
}}
.strip.alert {{ border-left-color: {CORAL}; background: #FBEEE8; }}
.strip .cs {{ font-weight: 600; color: {INK}; min-width: 84px; letter-spacing: .04em; }}
.strip .fld {{ color: #4A5560; }}
.strip .fld b {{ color: {INK}; font-weight: 600; }}
.strip .sq {{ color: {CORAL}; font-weight: 600; }}

.sw-note {{ font-size: .76rem; color: #6B7680; }}
.stTabs [data-baseweb="tab"] {{
  font-family: 'Barlow Condensed', sans-serif; font-size: 1.05rem;
  letter-spacing: .08em; text-transform: uppercase;
}}
</style>
""", unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Data access
# --------------------------------------------------------------------------
DEMO_NOTE = "Demo data — the AWS lab stack is not reachable."


@st.cache_data(ttl=30, show_spinner=False)
def api_get(base, path, **params):
    """One GET against the SkyWatch API. Returns (data, error_string)."""
    if not base:
        return None, "No API URL set."
    url = base.rstrip("/") + path
    try:
        r = requests.get(url, params=params, timeout=15)
        if r.status_code >= 400:
            return None, f"HTTP {r.status_code} from {path}"
        return r.json(), None
    except requests.exceptions.Timeout:
        return None, f"Timed out calling {path} (is the lab running?)"
    except requests.exceptions.RequestException as e:
        return None, f"{type(e).__name__} calling {path}"
    except ValueError:
        return None, f"{path} did not return JSON"


def demo_payload():
    """Static sample so the dashboard is presentable when the lab is down."""
    now = int(dt.datetime.now(dt.timezone.utc).timestamp())
    rows = [
        ("3c6abc", "DLH9LK", "D-AIMA", "A388", 50.11, 8.68, 37000, 472, 95, 64, "1000", "cruise"),
        ("4ca111", "RYR12X", "EI-DYA", "B738", 49.92, 8.21, 4200, 250, 180, 1800, "1000", "climb"),
        ("40812e", "EZY87AK", "G-UZLZ", "A20N", 50.42, 9.10, 33450, 427, 298, -960, "1000", "descent"),
        ("4ba956", "THY9LC", "TC-JJV", "B77W", 49.55, 7.98, 37000, 514, 96, 0, "1000", "cruise"),
        ("406caa", "EXS14VP", "G-GDFU", "B738", 50.88, 8.05, 35450, 418, 291, -896, "1000", "descent"),
        ("44a838", "JAF3BW", "OO-JAX", "B738", 50.23, 9.42, 18950, 383, 29, -2112, "1000", "descent"),
        ("4070ef", "BAW77Z", "G-XWBA", "A35K", 51.02, 8.44, 9000, 300, 270, -3400, "7700", "descent"),
        ("46b82f", "AEE631", "SX-NAO", "A21N", 49.71, 8.90, 35000, 470, 119, 64, "1000", "cruise"),
    ]
    cols = ["icao24", "callsign", "registration", "aircraft_type", "latitude",
            "longitude", "altitude_ft", "ground_speed_kt", "heading_deg",
            "vertical_rate_fpm", "squawk", "phase"]
    sample = []
    for r in rows:
        d = dict(zip(cols, r))
        d["snapshot_time"] = now
        d["on_ground"] = False
        d["event_count"] = 1 if d["squawk"] == "7700" else 0
        sample.append(d)
    alts = [r["altitude_ft"] for r in sample]
    return {
        "aircraft_total": len(sample), "airborne": len(sample), "on_ground": 0,
        "max_altitude_ft": max(alts), "avg_altitude_ft": round(sum(alts) / len(alts)),
        "sample": sample,
    }


def to_frame(sample):
    if not sample:
        return pd.DataFrame()
    df = pd.DataFrame(sample)
    for c in ["latitude", "longitude", "altitude_ft", "ground_speed_kt",
              "heading_deg", "vertical_rate_fpm", "snapshot_time", "event_count"]:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


# --------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------
with st.sidebar:
    st.markdown(f"<div class='sw-sub' style='margin-bottom:.6rem'>Connection</div>",
                unsafe_allow_html=True)

    # st.secrets raises if no secrets.toml exists, so this must be guarded —
    # the app has to run for someone who just cloned it.
    try:
        default_url = st.secrets.get("API_BASE_URL", "")
    except Exception:
        default_url = ""

    api_base = st.text_input(
        "API base URL",
        value=default_url,
        placeholder="https://xxxx.execute-api.us-east-1.amazonaws.com",
        help="terraform output -raw api_base_url",
    )

    demo = st.toggle("Use demo data", value=not bool(api_base),
                     help="Renders a fixed sample so the board is presentable "
                          "when the AWS lab is torn down.")

    st.markdown("<hr style='margin:1rem 0;border-color:#DDD8CC'>", unsafe_allow_html=True)
    st.markdown(f"<div class='sw-sub' style='margin-bottom:.6rem'>View</div>",
                unsafe_allow_html=True)

    window = st.select_slider("Window", options=[15, 30, 60, 120, 360, 720, 1440],
                              value=60, format_func=lambda m: f"{m} min" if m < 60
                              else f"{m // 60} h")
    max_plot = st.slider("Aircraft to plot", 10, 300, 120, step=10)

    if st.button("Refresh now", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.markdown(
        "<p class='sw-note' style='margin-top:1rem'>Data cached 30 s. "
        "The poller writes a new snapshot every 5 minutes.</p>",
        unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Header
# --------------------------------------------------------------------------
left, right = st.columns([3, 1])
with left:
    st.markdown("<div class='sw-head'>SKYWATCH</div>", unsafe_allow_html=True)
    st.markdown("<div class='sw-sub'>Regional airspace board · live ADS-B</div>",
                unsafe_allow_html=True)

# --------------------------------------------------------------------------
# Fetch
# --------------------------------------------------------------------------
err = None
if demo:
    data = demo_payload()
    status, status_col = "DEMO", AMBER
else:
    data, err = api_get(api_base, "/aircraft", limit=max_plot, minutes=window)
    if err:
        status, status_col = "OFFLINE", CORAL
        data = None
    else:
        status, status_col = "LIVE", TEAL

with right:
    st.markdown(
        f"<div style='text-align:right;padding-top:1.6rem'>"
        f"<span style='font-family:Barlow Condensed;font-size:1.5rem;font-weight:700;"
        f"letter-spacing:.1em;color:{status_col}'>● {status}</span><br>"
        f"<span class='sw-note'>{dt.datetime.now().strftime('%H:%M:%S')}</span></div>",
        unsafe_allow_html=True)

st.markdown("<hr class='sw-rule'>", unsafe_allow_html=True)

if err:
    st.error(f"{err}\n\nStart the AWS lab and run `terraform apply`, or switch on "
             f"**Use demo data** in the sidebar to view the board with sample data.")
    st.stop()

if demo:
    st.info(DEMO_NOTE, icon="ℹ")
elif data is not None and "window_minutes" not in data:
    st.warning(
        "The deployed API is an older version that ignores the window and "
        "limit filters — it returns a fixed 10 aircraft. Redeploy it with "
        "`terraform apply` in skywatch-phase3 to enable filtering.",
        icon="⚠",
    )

df = to_frame(data.get("sample", []))

# --------------------------------------------------------------------------
# Data blocks
# --------------------------------------------------------------------------
def block(col, value, label):
    col.markdown(
        f"<div class='sw-block'><div class='v'>{value}</div>"
        f"<div class='k'>{label}</div></div>", unsafe_allow_html=True)


c1, c2, c3, c4, c5 = st.columns(5)
block(c1, data.get("aircraft_total", 0), "contacts")
block(c2, data.get("airborne", 0), "airborne")
block(c3, data.get("on_ground", 0), "on ground")
block(c4, f"{data.get('max_altitude_ft') or 0:,}", "ceiling ft")
block(c5, f"{data.get('avg_altitude_ft') or 0:,}", "mean alt ft")

st.markdown("<div style='height:1.6rem'></div>", unsafe_allow_html=True)

# --------------------------------------------------------------------------
# Tabs
# --------------------------------------------------------------------------
tab_board, tab_map, tab_track, tab_alerts = st.tabs(
    ["Strip board", "Position plot", "Track", "Alerts"])

# ---- Strip board: the signature element ----------------------------------
with tab_board:
    if df.empty:
        st.warning("No contacts in the window. The poller may not have run yet.")
    else:
        st.markdown(f"<p class='sw-note'>One strip per contact, newest first — "
                    f"callsign, type, level, speed, heading, squawk. "
                    f"Showing {min(len(df), max_plot)} of {len(df)} in the last "
                    f"{window} min.</p>", unsafe_allow_html=True)
        show = df.head(max_plot)
        for _, r in show.iterrows():
            alert = (str(r.get("squawk")) in ("7500", "7600", "7700")
                     or (r.get("event_count") or 0) > 0)
            alt = r.get("altitude_ft")
            alt_s = f"{int(alt):,}" if pd.notna(alt) else "—"
            spd = r.get("ground_speed_kt")
            spd_s = f"{int(spd)}" if pd.notna(spd) else "—"
            hdg = r.get("heading_deg")
            hdg_s = f"{int(hdg):03d}" if pd.notna(hdg) else "—"
            vr = r.get("vertical_rate_fpm")
            vr_s = f"{int(vr):+d}" if pd.notna(vr) else "—"
            sq = str(r.get("squawk") or "—")
            sq_cls = "sq" if alert else ""
            st.markdown(
                f"<div class='strip {'alert' if alert else ''}'>"
                f"<span class='cs'>{r.get('callsign') or r.get('icao24')}</span>"
                f"<span class='fld'>{r.get('aircraft_type') or '—'}</span>"
                f"<span class='fld'>FL<b>{alt_s}</b></span>"
                f"<span class='fld'><b>{spd_s}</b> kt</span>"
                f"<span class='fld'>HDG <b>{hdg_s}</b></span>"
                f"<span class='fld'><b>{vr_s}</b> fpm</span>"
                f"<span class='fld'>{r.get('phase') or '—'}</span>"
                f"<span class='{sq_cls}'>SQ {sq}</span>"
                f"<span class='fld' style='margin-left:auto;opacity:.6'>"
                f"{r.get('icao24')}</span>"
                f"</div>", unsafe_allow_html=True)

# ---- Position plot -------------------------------------------------------
with tab_map:
    pos = df.dropna(subset=["latitude", "longitude"]) if not df.empty else pd.DataFrame()
    if pos.empty:
        st.warning("No positions to plot.")
    else:
        st.map(pos.rename(columns={"latitude": "lat", "longitude": "lon"})[["lat", "lon"]],
               size=200, color="#0F6E56")
        st.markdown(f"<p class='sw-note'>{len(pos)} contacts plotted.</p>",
                    unsafe_allow_html=True)

        by_phase = pos["phase"].value_counts() if "phase" in pos else pd.Series(dtype=int)
        if not by_phase.empty:
            cA, cB = st.columns(2)
            with cA:
                st.markdown("<div class='sw-sub'>By flight phase</div>",
                            unsafe_allow_html=True)
                st.bar_chart(by_phase, color=TEAL, height=240)
            with cB:
                if "aircraft_type" in pos:
                    st.markdown("<div class='sw-sub'>Most common types</div>",
                                unsafe_allow_html=True)
                    st.bar_chart(pos["aircraft_type"].value_counts().head(8),
                                 color=INK_2, height=240)

# ---- Track: the time-series payoff ---------------------------------------
with tab_track:
    st.markdown("<p class='sw-note'>A track is only possible because the table "
                "keys on icao24 + snapshot_time — one row per aircraft per poll. "
                "Needs a few polls before a line appears.</p>",
                unsafe_allow_html=True)

    if df.empty:
        st.warning("No contacts to choose from.")
    else:
        opts = df["icao24"].dropna().tolist()
        labels = {r["icao24"]: f"{r.get('callsign') or '—'}  ({r['icao24']})"
                  for _, r in df.iterrows()}
        pick = st.selectbox("Contact", opts, format_func=lambda i: labels.get(i, i))

        if demo:
            st.info("Track history needs the live API — demo data is a single snapshot.")
        elif pick:
            tr, terr = api_get(api_base, f"/aircraft/{pick}")
            if terr:
                st.error(terr)
            elif not tr or not tr.get("track"):
                st.warning("No history yet for this contact.")
            else:
                pts = pd.DataFrame(tr["track"])
                pts["t"] = pd.to_datetime(pts["t"], unit="s")
                for c in ("alt_ft", "lat", "lon"):
                    pts[c] = pd.to_numeric(pts[c], errors="coerce")

                m1, m2, m3 = st.columns(3)
                block(m1, tr.get("point_count", 0), "track points")
                block(m2, tr.get("callsign") or "—", "callsign")
                block(m3, tr.get("aircraft_type") or "—", "type")

                st.markdown("<div style='height:1rem'></div>", unsafe_allow_html=True)
                st.markdown("<div class='sw-sub'>Altitude profile</div>",
                            unsafe_allow_html=True)
                st.line_chart(pts.set_index("t")["alt_ft"], color=TEAL, height=260)

                path = pts.dropna(subset=["lat", "lon"])
                if not path.empty:
                    st.markdown("<div class='sw-sub'>Ground track</div>",
                                unsafe_allow_html=True)
                    st.map(path[["lat", "lon"]], size=120, color="#B5461E")

# ---- Alerts --------------------------------------------------------------
with tab_alerts:
    if demo:
        al = {"count": 1, "aircraft": [{
            "icao24": "4070ef", "callsign": "BAW77Z", "squawk": "7700",
            "altitude_ft": 9000,
            "seen_at": int(dt.datetime.now(dt.timezone.utc).timestamp())}]}
        aerr = None
    else:
        al, aerr = api_get(api_base, "/emergencies", minutes=window)

    if aerr:
        st.error(aerr)
    elif not al or not al.get("aircraft"):
        st.success(f"No events in the last {window} minutes. "
                   "Emergency squawks (7500/7600/7700) and rapid descents appear here.")
    else:
        st.markdown(f"<p class='sw-note'>{al['count']} event(s) in the last "
                    f"{window} minutes.</p>", unsafe_allow_html=True)
        for a in al["aircraft"]:
            seen = dt.datetime.fromtimestamp(int(a["seen_at"])).strftime("%H:%M:%S")
            alt = a.get("altitude_ft")
            alt_s = f"{int(float(alt)):,} ft" if alt not in (None, "") else "—"
            st.markdown(
                f"<div class='strip alert'>"
                f"<span class='cs'>{a.get('callsign') or a['icao24']}</span>"
                f"<span class='sq'>SQUAWK {a.get('squawk')}</span>"
                f"<span class='fld'>{alt_s}</span>"
                f"<span class='fld'>{seen}</span>"
                f"<span class='fld' style='margin-left:auto;opacity:.6'>"
                f"{a['icao24']}</span></div>", unsafe_allow_html=True)

# --------------------------------------------------------------------------
st.markdown("<hr class='sw-rule' style='margin-top:2.4rem'>", unsafe_allow_html=True)
st.markdown(
    "<p class='sw-note'>SkyWatch · EventBridge → Lambda → SQS → Lambda → DynamoDB, "
    "served through API Gateway. Aircraft data from adsb.lol / airplanes.live / "
    "adsb.fi.</p>", unsafe_allow_html=True)
