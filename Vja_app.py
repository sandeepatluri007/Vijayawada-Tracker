"""
Smart Meter Field Tracker
=========================
Backend : streamlit-gsheets-connection  (Google Sheets)
Theme   : Clean White & Light Greys (Field-Optimized)
Security: PIN Protected (stays unlocked until the browser tab is closed)

requirements.txt must include: streamlit (1.64 or later), streamlit-gsheets-connection,
pandas, openpyxl, fpdf2 (PDF reports), requests (map tiles), python-docx (Word
output in the HR tab), matplotlib (used for the "Download as Image" table exports, the
Hourly Count heatmap view, and the Map's PNG snapshot export). pydeck powers
the Map tab's pin map — it ships bundled with streamlit, so it normally does
not need to be listed separately; add it explicitly only if the Map tab
errors with a missing-module message.

Google Sheet worksheets required (create these tabs in your Sheet, header row only —
the app creates and appends data automatically):
  Installations       - date, tech_name, installer_id, location, qty_1ph, qty_3ph
  Inventory            - date, type, qty, mrn, make, location
  Technicians           - name, phone, aadhar, is_active, login_id, supervisor, site
  Locations             - location_name
  Supervisors           - supervisor_id, name, phone, is_active
                           (Technicians.supervisor holds the supervisor_id)
  Settings              - key, value   (install targets, working days, holidays,
                           location name mappings — all set in the app)
  Expenses              - expense_id, month, cost_type, category, item, vehicle_reg,
                           amount, rate_1ph, rate_3ph, recurring, site
                           (Expenses tab: fixed monthly costs use `amount`; variable
                           per-install costs use `rate_1ph` / `rate_3ph`)
  Vehicles              - reg_no, description, is_active
  Returns               - date, type, qty, location, dc_no, remarks
                           (ageing material sent back to store; comes off pending stock)
  Transfers             - date, type, qty, from_location, to_location, dc_no, remarks
                           (stock borrowed by one site from another; created by
                           the app on the first borrow if the tab doesn't exist)
  Employees             - emp_id, name, salutation, designation, location, monthly_salary,
                           joining_date, bank, account_no, pan, pf_no, status, offer_ref
                           (HR tab: offer letters, payslips)
  Roles                 - designation, duties, schedule
                           (HR tab: responsibilities offered per role in offer letters)
  Liaisoning            - location, section_code, lineman, rate, designation, phone
                           (older sheets without designation/phone are updated
                           automatically the first time the Liaisoning tab opens)
  UploadedInstallLog    - key, date, time, installer_id, tech_name, location, meter_type,
                           sno, old_meter_no, new_meter_no, lat, long, source, change_slip, check_meter
  AnalyticsRaw          - key, date, time, installer_id, hour, location, meter_type,
                           sno, old_meter_no, new_meter_no, lat, long, change_slip, check_meter
                           (change_slip: the number from the MI file's Remarks
                           column; the app adds the column on the next save)
  MapRecords            - key, date, time, installer_id, tech_name, location, sno,
                           old_meter_no, new_meter_no, lat, long
                           (Map tab ONLY — never touches Installations/inventory. Populated
                           by a one-way mirror from Installs-tab uploads + Analytics pushes,
                           plus the Map tab's own independent Legacy Data upload.)
"""

import streamlit as st
from streamlit_gsheets import GSheetsConnection
import pandas as pd
from datetime import date, datetime, time as dtime, timedelta
import urllib.parse
import math
import time
import io
import base64
from PIL import Image
import hashlib
import functools
import calendar
import difflib as _difflib
import json as _json
import html as _html_mod
import re as _re
import threading
import os
import contextlib
from datetime import timezone as _tz
import openpyxl
import matplotlib
matplotlib.use("Agg")
import pydeck as pdk
from fpdf import FPDF

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Field Meter Tracker",
    page_icon="⚡",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# ── Loading screen and busy indicator ────────────────────────────────────────
# The TLIS symbol (the meter above "tlis" in the logo), sharp enough to animate.
TLIS_SYMBOL_B64 = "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"

# First load of a session: a full-screen TLIS symbol instead of a blank page
# while the data is read. Cleared at the end of that run and wherever the
# login or connection-error screens stop early; if a run ever fails partway it
# fades on its own after 30 s, so an error underneath is never hidden.
_TLIS_ANIM_CSS = """
@keyframes tlisBob{0%,100%{transform:translateY(0)}50%{transform:translateY(-9px)}}
@keyframes tlisShadow{0%,100%{transform:scaleX(1);opacity:1}50%{transform:scaleX(.68);opacity:.45}}
@keyframes tlisSplashOut{to{opacity:0;visibility:hidden}}
"""
_SPLASH_HTML = ("<style>" + _TLIS_ANIM_CSS + """
.tlis-splash{position:fixed;inset:0;z-index:999999;background:#fafafa;display:flex;flex-direction:column;
  align-items:center;justify-content:center;gap:10px;animation:tlisSplashOut .4s ease 30s forwards}
.tlis-splash img{width:76px;height:auto;animation:tlisBob 1.3s ease-in-out infinite}
.tlis-splash .tlis-shadow{width:56px;height:7px;border-radius:50%;background:rgba(20,24,31,.14);
  animation:tlisShadow 1.3s ease-in-out infinite}
.tlis-splash .tlis-text{font:700 13px/16px -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  color:#4b4f56;margin-top:8px}
@media (prefers-reduced-motion: reduce){.tlis-splash img,.tlis-splash .tlis-shadow{animation:none}}
</style>
<div class="tlis-splash" role="status" aria-live="polite">
<img src="data:image/png;base64,""" + TLIS_SYMBOL_B64 + """" alt="">
<div class="tlis-shadow"></div>
<div class="tlis-text">Loading Smart Meter Tracker</div>
</div>""")

# Its holder sits outside the page flow, so it leaves no gap once cleared.
st.markdown("<style>.st-key-tlis_splash,.st-key-tlis_busy{position:absolute!important}</style>",
            unsafe_allow_html=True)
_splash = st.container(key="tlis_splash").empty()
if not st.session_state.get("_splash_done"):
    _splash.markdown(_SPLASH_HTML, unsafe_allow_html=True)

# Every later click: a small TLIS symbol at the top of the screen while the
# app works. Streamlit's own running figure lives in the page header, which
# this app hides, so until now a click gave no sign anything was happening.
# The page carries data-test-script-state="running" while a run is in
# progress; the pill appears only then, after a short delay so quick runs
# don't flicker.
with st.container(key="tlis_busy"):
    st.markdown("<style>" + _TLIS_ANIM_CSS + """
.tlis-busy{position:fixed;top:12px;left:50%;z-index:999998;display:flex;align-items:center;gap:8px;
  padding:6px 13px 6px 9px;background:#ffffff;border-radius:999px;box-shadow:0 2px 12px rgba(20,24,31,.14);
  font:700 12px/14px -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:#4b4f56;
  opacity:0;transform:translate(-50%,-8px);pointer-events:none;transition:opacity .15s ease,transform .15s ease}
.tlis-busy img{width:22px;height:auto;animation:tlisBob 1s ease-in-out infinite}
.stApp[data-test-script-state="running"] .tlis-busy,
.stApp[data-test-script-state="rerunRequested"] .tlis-busy{opacity:1;transform:translate(-50%,0);transition-delay:.3s}
@media (prefers-reduced-motion: reduce){.tlis-busy img{animation:none}}
</style>
<div class="tlis-busy" aria-hidden="true"><img src="data:image/png;base64,""" + TLIS_SYMBOL_B64 + """" alt="">Loading…</div>""",
                unsafe_allow_html=True)

# ── Messages that survive st.rerun() ──────────────────────────────────────────
# st.rerun() discards everything drawn in the current run, so a confirmation
# like "✅ Added 150 records" followed by a rerun was wiped before anyone could
# read it. With counts also looking unchanged, every action seemed to do
# nothing — prompting repeat clicks. Rather than edit ~28 call sites, success/
# info/warning calls made during a run are remembered, and if that run ends in
# st.rerun() they are replayed once at the top of the next run.
#
# The originals are captured ONCE on the streamlit module: this script
# re-executes on every run, and re-capturing each time would wrap the
# already-wrapped functions, nesting deeper on every rerun.
if not hasattr(st, "_tlis_originals"):
    st._tlis_originals = {n: getattr(st, n) for n in ("success", "info", "warning", "rerun")}
_ST = st._tlis_originals
_RUN_MESSAGES = []   # reset at the top of every full run (see below)


def _remembering(kind):
    def _show(body, *args, **kwargs):
        _RUN_MESSAGES.append((kind, body))
        return _ST[kind](body, *args, **kwargs)
    return _show


CARRY_MESSAGE_LIMIT = 2
CARRY_KINDS = ("success",)   # warnings are redrawn by the next run anyway


def _rerun_keeping_messages(*args, **kwargs):
    if _RUN_MESSAGES:
        # De-duplicated and capped: a run that says the same thing several
        # times should not replay it several times, and a long list of
        # notices is noise rather than confirmation.
        seen, unique = set(), []
        for item in _RUN_MESSAGES:
            if item[0] in CARRY_KINDS and item not in seen:
                seen.add(item)
                unique.append(item)
        if unique:
            st.session_state["_carry_messages"] = unique[-CARRY_MESSAGE_LIMIT:]
    return _ST["rerun"](*args, **kwargs)


# Only confirmations and warnings are carried across a rerun. st.info is NOT:
# info is used for empty-state notices ("No installs recorded this month yet"),
# and carrying those replayed a stack of them at the top of the page after
# every action — which is what filled the screen with repeated notices.
st.success = _remembering("success")
st.warning = _remembering("warning")
st.rerun = _rerun_keeping_messages


FLASH_SECONDS = 10


def flash(kind: str, body: str, seconds: int = FLASH_SECONDS):
    """A message that clears itself after `seconds`, without a rerun."""
    cls = {"success": "ok-box", "warning": "warn-box", "info": "info-box"}.get(kind, "info-box")
    st.markdown(f'<div class="{cls} flash-msg" style="animation-delay:{seconds}s;">{body}</div>',
                unsafe_allow_html=True)


def replay_carried_messages():
    """Show, once, whatever the previous run said just before it reran.

    Also clears this run's buffer. A fragment rerun does not re-execute the
    script, so the module-level list is not emptied on its own and would
    otherwise keep growing for the life of the session."""
    _RUN_MESSAGES.clear()
    carried = st.session_state.pop("_carry_messages", []) or []
    # Hard stop: a queue should hold one or two confirmations. Anything more
    # means something went wrong upstream, and a page of notices is worse than
    # none, so drop them rather than flood the screen.
    for kind, body in list(carried)[:CARRY_MESSAGE_LIMIT]:
        flash(kind, str(body))   # fades on its own; never re-queued


# ── Constants ─────────────────────────────────────────────────────────────────
# ── Brand ──────────────────────────────────────────────────────────────────
# Logo embedded as base64 so there's no extra file to deploy alongside the app
# (one less thing to go missing on Streamlit Cloud). LOGO_PRINT_B64 is the
# flattened white-background copy used inside generated PDFs.
LOGO_B64 = "iVBORw0KGgoAAAANSUhEUgAAAGsAAABgCAYAAAAaeIzPAAAs90lEQVR42u19eXxcxZXud07V7VWr5QXvxixmsdnkBQzEMgaDE7OEQWLmQUKA4AwkwJCQhVVSmBBmAnmByUYCA0mGQCSYQAKBYPKTgknCYoHBLPJuvMm2rH3r5Vad98e9t7slS7ZkyHvJPBW/Nm139+3uOnXO+c53vqoGDjJEhBYtWqQBaAx/6EWLFunKykrG6PjYBg31QE1NjaqoqDCZJxLBWstbt24d/+STT4497rjjPtnU1CREROFwOP3MM888dfPNN6fmz5/fxcw9IpJ5aWVlpaqqqjJEJKNT/jEaq7Kykqurqy0AFBQUYPXq1QWPPPLIlxobG8/at2/fCbFYbFwqlUJeXh6YOTAiUqkUjDEQkZSIrJo8efLTl1xyyW8qKiq2JRKJQRfA6PgIxqqsrNTV1dVuQUEBfvzjH19SV1d3+6ZNm453HEdPmTKlcdy4cb8sKytbv3Dhwrfz8/PzAOQBsAB6e3t7JzY0NOS9+eabJ27evHn52rVrpyul8iKRyJ8uvfTSX15++eU/I6Ke8vJyVVtbO2qwj2gsBmAbGhqOvP32278XDoc/NXbs2M1Lly69s7y8/NW1a9eOv/POO482xly+adOm8LHHHntmJBIBAHR0dPStW7fu9eOPP96Nx+Mv3XjjjW/Pmzfv7eeee+6Empqab3Z2ds4jonW33HLLVfPnz//zokWL9B//+Ed3dPoPwViVlZV8zz332EceeeSa73znO/dOmDAhffvtt994+umnP3/XXXfdtHLlys9Fo9EpRJSeMGHCxjlz5tCWLVseI6K9SiluampS1trDS0pKPrV+/fqxjuOMBdA7e/bsf/vud7/7w3Xr1i352te+dndra+vMpUuX/sOdd97536MedgijsrJSA8BTTz11zic/+Un54he/+HpJSQmeeuqpU5cuXdp6/vnny0033fTEq6++epGIFEUiEYRCoUGvFYlEICLqrbfeOv2666770QUXXCBnnnlm509/+tPzRERfd911vznhhBPkvvvu+zQRYRQtHoJ3iciYM888c2dFRcWbIhK57bbbzj711FPlnHPO+XVfX98RzP3mlAGwD80zNx/a8wDYf8Lll1/+wpIlS+QXv/jFjVprXHTRRa8sWbIkJSL5QWkwaoIRjNtuu+3apUuXyiuvvDJXRPIuuOACe+65576Un5+fqZtqamrUcCZWREhEuLy8POT/fer111//2rJlyxKbNm2asGrVqpmzZ8/uuvXWW78NAH4NNzqGOwoKCu5cvnz53vz8fNx1111Xnn322fLOO++UAsCDDz7oHOp1a2pqQgCwY8eOWQsWLEh//etfv5aZsXz58qZly5bVExFGWGz/fz0YABzHiWzYsGFdV1eX+vDDDwu11mbOnDm7y8vL1YoVKw4ZBLz33ntueXm5mjx58sZkMpnSWs82xnBJSYlqb2/v9Y01OkZirI6Ojq6JEyeekpeXZ84666y/dHd3q6qqqstqa2sNER0SbVRZWcmvvfaaU1tbax5++OHblVKxlpaWh6LRqN2wYQOi0SjlsByjY7ijsLDwy8XFxfK9733vahEJl5eXP3fiiSfKI488cl44HA6epiorK3VdXZ3281K/GwCqqalRPthQAMDMePnll887/fTT5ZJLLnmFiPDAAw9cXFJSYpctW1Yb5MNRC4xgFBcXf3nq1Kkyf/781K9//etSEclfvnz5cyeddJJccsklP+rt7Z0WFMDDGVpriMika6+99rsLFy6U888//y0R0du2bVu0aNGi3smTJ8sFF1zw5KixDqEojsfj35w/f/5yrXX7+++/P+eLX/ziFbfccsvq++67767nn39+hYiAiP57/PjxtV/60pfchQsXvgAgFQDA4DobNmwoe+yxx8Y2NjZetnv37k9qrTFlypQ7H3300XueffbZim9961v/NWPGjJ35+flt69at27Fq1aplIqIBjLIZwzXW+PHjvx2NRudt3bp1+dVXX71648aNxx922GErf/WrX30OgHz729/+5zfffPOqRCIxJRaLYd++fQiFQigqKgIRobOzE93d3Rg3bhySySRCoVBbaWlpzS233PJdAHT55Zff3dTUdHFRUdH7Tz31VPk111zzm02bNm2pr68/Z9RYwx8aAIwxNh6Px4koISIL77777iufffbZO+bMmbOzoKDghXPPPfeh2traBQBmNjY2Hv3WW28d0dDQgL1796p0Oo0jjjjCHn/88XTyySe3zJs37xUAiccff3z2woUL74hGo5cbY7B8+fJ7b7755lsdx0l//vOfjxtjRqmmQ/GskpKSb40dO3ZRY2PjmT6cFhEp+MY3vnHDtm3bvtrZ2VnQ0dGB/Pz81paWlmdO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"
LOGO_PRINT_B64 = "iVBORw0KGgoAAAANSUhEUgAAAIYAAAB4CAIAAAC4gx2vAAArdElEQVR42u29eZRe1XUn+tv73PtNNUtVmifEJAZj4xXAxoBjOs96jbGxeW0nuLPS0DybZy/n5dl+HWd18kzyPHstzyFuY6eh4yQPkhA7dJzGgY4xbQYDjQ0CmUFIQkhIKpVKNX/DvWf/3h/n3ltflWqSRF7jt+qsWlqlr747nX329Nu/fa6QxBIG2wYAERGR9j9J28DyOIUhC4uEpJmJiKou8YwkvfequvRDlseSRGJmJJ1z4b+Tk5N79ux58sknDx48ODg4ODw83Gq1zMw5t3LlylWrVq1ateq8884766yz+vr62sWpqst6c6oiCWoR5vHgwYN333333//93+/YsaPValUqlfXr169bt663t7ezszOO44mJiaGhocHBwX379tXrdVU988wzr7zyyve9731nnXVWccJljTl5kXjvg2bcf//9t9xyy8MPP9zX13fZZZdt3779kksuWbt27QLnGhkZeeyxx+699977779/375955577k033fTe975XVdvFvDyWKpLCbz/99NO/+7u/+8QTT2zfvv0DH/jAZZddFr6wa9euhx56aMeOHUNDQ0ePHm02m0mSdHZ2rlixoru7e9u2bW9+85svvPDC8OVnnnnmO9/5zp133jkwMPC5z33uqquuCpdYlspSRRKiJlX90pe+dPPNN1999dWf+tSnzjzzTACPPvrot771rfvvv39kZGTVqlVr1qw5/fTTV61a1dnZKSITExPDw8N79+7dt2/fkSNH4jh+05vedOONNwYZHDly5FOf+tR3vvOdG2644Wtf+1oURctSWVKAZGZpmpL84Ac/WKlU/vIv/zJI6KGHHrryyisHBgauuuqqW2+99dlnn/Xec/7x0ksv3Xnnndddd93q1asvvPDCv/3bvw2fP/DAA/39/VdffXWj0fDeh8Bhecw3spiV5Cc/+clyufz444+HP/zhH/5hrVa76aabnn/++fYDvPfe+/S40f6dwcHB3/u93+vu7r7hhhvq9XqQ1qpVq6677rricstjXpGE2Xz00UcBfP/73w9K87GPfaxcLv/gBz8oxJCm6cIL3MwKUYVPHnvssYGBgWuvvTZJEpI//elPAdxxxx3LUllEJGF23v3ud19xxRVhsu66664QcZFMkuQkps/Mghh27dpVrVa//OUvh8+vv/76Cy64IE3TZdu1iOEaGxvr6+u79dZbw0q/6KKLbrzxRpKtVutUTh0O//znP79hw4apqSkzu//++6vV6rPPPrusKAsMBVCv1+v1+tatW0VkbGxsz54973jHO049vwvpyNve9rbh4eH9+/eLyJYtW5xzQ0NDy1HVQvMWchFVDcs2iqIoio4dO6aqS0QkF4jlRGR0dNR7Xy6XAQS9ieN4ed4XEYmq1uv1HTt2iEhnZ+dll112yy23FMv8VOQhIl//+te3bdu2bt06kjt37pyamipws+Ux79wNDQ1FUXTBBReEvOGpp56KougjH/lI4RJOyO4Xvp3k1772NQA//OEPgz9/xzveAeCJJ55Y9iWLuPfDhw8H+PYP/uAPwqd/93d/JyLvfe97Dx48GD4J0W1ISmyuMSsCbjQaH/3oRwH8yZ/8Sfjk29/+NoBKpfLYY48ti2QRkRw8eHDVqlUf/vCHReQLX/hCkbqfe+65fX19f/RHf7Rv376ln3FkZOTWW2/dtGnTwMDA3/zN34QP77rrLhH56Ec/umXLlgcffHBZJIuIZHBwsFKpPPzww7fffjuAD33oQ+Pj4yTr9frnPve5zZs39/T0XHXVVV/60pfuu+++l19+eXJystAGM2s0GkNDQ48//vhtt932m7/5m6tXr+7r6/vQhz50+PDhkNl8+tOfBvD7v//74+PjAwMDDz/88LJIFhdJtVr94Q9/SPLuu+/u7+/ftGnTn/3ZnxVf+v73v3/DDTecc84569evX7t27caNG88555xLLrnk0ksvPf/887ds2bJ27dq1a9du3rz53e9+97e//e3h4eFw4D333HPRRRfVarVvfvObQR37+/uXRbLwiKYxYREze+c73/ncc8/dfPPNN91002c+85nrr7/+uuuuu+aaa6655hoAR48effbZZw8cOHDs2LGxsTHvfa1WGxgYWLly5ZlnnnnaaaeFU42Ojt5222233nrrE088cc0119xxxx1bt24tYrDlkGrxiCtoyb333kuy2WwGWe3atesjH/nI6tWru7q6Lrvssk984hPf+9739uzZU3xhFhZ56NChH/3oR5/97Ge3b9/e39/f39///ve//6GHHgpfCDHYwYMHBwYGwofLWrK4loTE0DkXPMTpp5/+jW9847Of/eyPf/zje+6557777vvud787MTFRq9VWrFhRq9VCvWRycjL4kqmpqWq1unLlyosuuui3fuu33v72t/f394cqbzhtUMSC47I85hvRHFUtEedcyCS6urquvvrqq6++GsDg4ODevXtffvnlAwcOjI+PT05OqmoURT09PRs2bNi4ceOGDRs2bNjQXsMP+WYh73Dy5Uk/YZEUCFVR4ArLPNBQLr744oXP6L0Phx8PkYW0ZlkqSxVJMO5zakyxzAuzE3x1Ua5v/3dOvCR8v16vt1qtZbbK4hhXd3f3ypUrH3rooQXWbwiWVNU555yLoij8G35xzgW1mO8MwQw+8sgjzrnNmzcvz/tCIgkw7bXXXnv77bc3Go1i7b+6QV2Q6Fe/+tUrrrhizZo1y8yuRUy/mR08eLCrq+t3fud3Apz1Klb9ChTyi1/8IoCnnnoqAGLLwe7idIi//uu/BlBgXKcumIL4QvK2224DEHL4ZXksLpJimgLGdeONN05MTBSCObnaeyHRVqv18Y9/HMBXvvKVZXmcgEjC7JO877771q1bt2bNmu9+97vt2GIBzgcofpYA2sH59r/eddddZ5111ooVK773ve8ty+OERVJI5dixY7/9279dqVS2bdv2la985aWXXppTD4IM5jRur7zyyi233PLGN76xUqlcf/31ARKexfVaHvON2fFVEQvt3r37m9/85p133jkxMXHeeee95S1vufTSS88+++yBgYHu7u4omoHEjIyMHDlyZPfu3Q8++OCDDz741FNPdXZ2vutd77rpppvOO+88tLG/l8dSOcHHU1LDDE5OTj7wwAP/8A//8JOf/OTw4cPj4+NdXV1dXV29vb21Wi1UDycnJ4eHh0dHR7u6ulavXn355Zdv3779yiuvrNVqmNkasTxOUiTtyV370j506NDevXv37t27f//+oaGhsbGxQJ/o7+/fsGHD1q1bN27cuG7dujkxruXxKoikXWPCzC5xpRcY17Jm/LOIZJbetGO6xyMumNlWujz+2UWyPP6/gx2Xx7JIlseySJZFsjxOZUSvnVvJ6pXA4hHbAlHdksOV12xk+MsacYWblmUt+WcdPzk29OTUlIs8LEtxCFCmZSACU5RTf/WK9atLZQNdLpSgW6NM7xs9coTQiEYQoiKBKpClVgI1uhRnxeUrulfKskgWslkif/vS7j/ev0c6InhlnngWvziB0Cxi98TkaZddtaZUljmAA/zFvhcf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"
COMPANY_NAME = "Touchlight Infra Services"
APP_VERSION = "2026.12.07a"  # bump on each deploy; shown in Admin to confirm which build is live


def _secret(key: str, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


# Admin PIN, from the app's secrets (ADMIN_PIN = "...") so it can't be read in
# the GitHub repo. The old built-in PIN works only until ADMIN_PIN is set.
PIN_CODE = str(_secret("ADMIN_PIN", "") or "1323").strip()


# ── Supervisor mode ───────────────────────────────────────────────────────────
# The SAME file runs as two Streamlit apps. The admin app is this file as it
# always was. The supervisor app is a second deployment with one extra secret,
#     APP_MODE = "supervisor"
# Each supervisor logs in with their own PIN (set in Admin → Supervisors) and
# sees only their own locations — every sheet passes through _scoped() — on
# four tabs with no rupee figures, and can't change install data.
# supervisor_app.py (the supervisor app's entry file) sets VJA_APP_MODE, so
# that deployment is in supervisor mode even if the secret is missed.
APP_MODE = str(os.environ.get("VJA_APP_MODE") or _secret("APP_MODE", "admin")).strip().lower()
SUPERVISOR_MODE = APP_MODE == "supervisor"

# ── Local date ──────────────────────────────────────────────────────────────
# Streamlit Community Cloud runs in UTC, so date.today() on the server lags
# India by 5h30m: from midnight to 05:30 IST it still returns YESTERDAY. That
# made the Map default to a day with no pins, and skewed working-days-left.
IST = _tz(timedelta(hours=5, minutes=30))


def today_ist() -> date:
    return datetime.now(IST).date()


# ── Monthly install target ─────────────────────────────────────────────────
# The working month runs 3rd to 27th inclusive; the 1st/2nd and 28th-31st are
# not install days, so "days remaining" must never count them or the per-day
# target comes out too low to actually hit.
# Defaults only — the live values are read from the Settings sheet once it is
# available (see below), so they can be changed in Admin without a redeploy.
DEFAULT_WORK_DAY_START, DEFAULT_WORK_DAY_END = 3, 27
WORK_DAY_START, WORK_DAY_END = DEFAULT_WORK_DAY_START, DEFAULT_WORK_DAY_END
DEFAULT_MONTHLY_TARGET = 5000   # fallback until one is set in Admin
# Public holidays inside the working window (Dasara, Diwali...), set in Admin:
# {"2026-10-20": "Dasara"}. No work is done on them, so they come off every
# working-day count — days left, installs needed per day, and the forecast.
HOLIDAYS = {}


def is_holiday(d) -> bool:
    return (d.isoformat() if hasattr(d, "isoformat") else str(d)[:10]) in HOLIDAYS


def is_working_day(d) -> bool:
    """Inside the working window (Admin) and not a declared holiday."""
    return WORK_DAY_START <= d.day <= WORK_DAY_END and not is_holiday(d)


def working_days_in_month(year: int, month: int) -> int:
    last = calendar.monthrange(year, month)[1]
    return sum(1 for dd in range(WORK_DAY_START, min(WORK_DAY_END, last) + 1)
               if not is_holiday(date(year, month, dd)))


def working_days_remaining(today: date, last_install_date=None) -> int:
    """Working days still available to install in.

    Counted from the day AFTER the most recent recorded install, because those
    installs are already in the completed total — counting their day again
    would pair work already done with time still to come and understate the
    per-day rate needed. Falls back to counting today inclusive when the month
    has no installs recorded yet."""
    last = calendar.monthrange(today.year, today.month)[1]
    end = min(WORK_DAY_END, last)

    if last_install_date and last_install_date.year == today.year and last_install_date.month == today.month:
        first_open = last_install_date.day + 1      # that day's work is banked
    else:
        first_open = today.day                      # nothing recorded yet, today is still open

    first_open = max(first_open, WORK_DAY_START)
    if first_open > end:
        return 0
    return sum(1 for dd in range(first_open, end + 1)
               if not is_holiday(date(today.year, today.month, dd)))


def monthly_target_status(installed: int, target: int, today: date, last_install_date=None) -> dict:
    """Progress against target, plus the per-day rate needed to still land it."""
    remaining = max(0, target - installed)
    days_left = working_days_remaining(today, last_install_date)
    total_days = working_days_in_month(today.year, today.month)
    per_day_needed = (remaining / days_left) if days_left > 0 else 0.0
    # The pace originally required, for comparison.
    original_per_day = (target / total_days) if total_days > 0 else 0.0
    return {
        "installed": installed, "target": target, "remaining": remaining,
        "days_left": days_left, "total_days": total_days,
        "per_day_needed": per_day_needed, "original_per_day": original_per_day,
        "pct": (installed / target * 100) if target > 0 else 0.0,
        "on_track": per_day_needed <= original_per_day * 1.05 if target > 0 else True,
    }


# ── Month-end forecast ────────────────────────────────────────────────────
# Forecast = installed so far + pace x working days still expected to be worked.
#   pace      — weighted average of the most recent worked days, newest
#               weighted most (each day back counts ~0.7x the one after it).
#               A plain month average lags when the team grows or shrinks
#               mid-month; one day alone swings too much.
#   days left — working days left in the window (Admin), less the holidays
#               declared in Admin. The team works every other day (Sundays and
#               rain included), so no further discount is taken.
#   range     — the same, at the slower and faster quarter of recent days.
# Today counts only once the working day is over: a half-uploaded day would
# drag the pace down.
FORECAST_RECENT_DAYS = 10
FORECAST_DECAY = 0.7


def month_end_forecast(daily: dict, today: date, now_time: str = None,
                       prev_daily: dict = None, day_end: str = "18:00:00") -> dict:
    """daily = {date -> installs} for this month (all types). prev_daily = the
    same for last month, used only while this month has under 3 worked days."""
    last = calendar.monthrange(today.year, today.month)[1]
    w_start, w_end = WORK_DAY_START, min(WORK_DAY_END, last)
    done = int(sum(daily.values()))
    day_over = (now_time or "23:59:59") >= day_end
    # Days whose result is final: before today, plus today once the day is over.
    final_upto = today.day if day_over else today.day - 1
    final = {d.day: int(v) for d, v in daily.items() if d.day <= final_upto}
    window_days = [d for d in range(w_start, min(w_end, final_upto) + 1)
                   if not is_holiday(date(today.year, today.month, d))]
    worked = [(d, final[d]) for d in window_days if final.get(d, 0) > 0]

    # Days still to come in the window. Today is still to come until it's over
    # unless installs were already uploaded for it — then it's counted as done
    # rather than counted twice.
    first_open = final_upto + 1
    if not day_over and daily and any(d.day == today.day and v > 0 for d, v in daily.items()):
        first_open = today.day + 1
    days_left = sum(1 for d in range(max(first_open, w_start), w_end + 1)
                    if not is_holiday(date(today.year, today.month, d)))
    holidays_left = sum(1 for d in range(max(first_open, w_start), w_end + 1)
                        if is_holiday(date(today.year, today.month, d)))

    recent = [v for _, v in worked[-FORECAST_RECENT_DAYS:]]
    prev_vals = [int(v) for v in (prev_daily or {}).values() if v > 0]
    basis = "recent"
    if recent:
        wts = [FORECAST_DECAY ** i for i in range(len(recent) - 1, -1, -1)]
        pace = sum(v * w for v, w in zip(recent, wts)) / sum(wts)
        if len(recent) < 3 and prev_vals:
            # Too few days to trust alone: lean on last month, less each day.
            prev_pace = sum(prev_vals) / len(prev_vals)
            k = len(recent) / 3
            pace = k * pace + (1 - k) * prev_pace
            basis = "blend"
    elif prev_vals:
        pace, basis = sum(prev_vals) / len(prev_vals), "last_month"
    else:
        pace, basis = 0.0, "none"

    sample = sorted(recent if len(recent) >= 3 else (recent + prev_vals[-FORECAST_RECENT_DAYS:]))
    def q(p):
        if not sample:
            return pace
        i = (len(sample) - 1) * p
        lo, hi = int(i), min(int(i) + 1, len(sample) - 1)
        return sample[lo] + (sample[hi] - sample[lo]) * (i - lo)
    slow, fast = min(q(0.25), pace), max(q(0.75), pace)

    return {
        "done": done, "forecast": int(round(done + pace * days_left)),
        "low": int(round(done + slow * days_left)), "high": int(round(done + fast * days_left)),
        "pace": pace, "days_left": days_left, "worked_days": len(worked),
        "basis": basis, "today_final": day_over, "holidays_left": holidays_left,
    }


# ── Incentive billing (from '1Ph Incentive Tier Calculator.xlsx') ──────────
# Progressive slab structure, like a tax bracket: each slab's rate applies
# only to the installs that fall within that band, not the whole total. The
# slabs run on the month's TOTAL installs (1PH + 3PH). Update these constants
# (and INCENTIVE_TIER_SLABS_1PH) if the approved rates change.
INCENTIVE_UNIT_RATE_1PH = 165.0     # Rs./install — proposed unit rate
INCENTIVE_FLAT_ADDON_1PH = 15.0     # Rs./install — flat add-on
INCENTIVE_TIER_SLABS_1PH = [
    # (From, To, Incentive Rate Rs./install)
    (1, 1000, 0),
    (1001, 1500, 20),
    (1501, 2500, 30),
    (2501, 3500, 45),
    (3501, 9_999_999, 60),
]


def calculate_1ph_incentive_billing(total_installs: int, installs_3ph: int = 0) -> dict:
    """1PH billing for a month. The tier slabs run on ALL the month's installs
    (1PH + 3PH), so pass the 3PH count too; 1PH gets its share of the incentive."""
    return calculate_billing(total_installs, INCENTIVE_UNIT_RATE_1PH, INCENTIVE_FLAT_ADDON_1PH,
                             slab_total=total_installs + max(0, int(installs_3ph)))


def calculate_3ph_billing(total_installs: int, installs_1ph: int = 0) -> dict:
    """3PH billing for a month: its own unit rate and survey, through the same
    tier slabs — counted on the month's TOTAL installs (1PH + 3PH), not on 3PH
    alone. Pass the 1PH count so 3PH gets its share of the incentive."""
    return calculate_billing(total_installs, RATE_3PH_NEW, SURVEY_3PH,
                             slab_total=total_installs + max(0, int(installs_1ph)))


def tier_slabs(slab_total: int):
    """Progressive slabs on a month's install count (the workbook's formula:
    Installs_in_slab = MAX(0, MIN(total,To) - MIN(total,From-1))).
    Returns (incentive, breakdown rows)."""
    rows, incentive = [], 0.0
    for lo, hi, rate in INCENTIVE_TIER_SLABS_1PH:
        n = max(0, min(slab_total, hi) - min(slab_total, lo - 1))
        incentive += n * rate
        rows.append({"From": lo, "To": hi if hi < 9_999_999 else "∞", "Rate (Rs.)": rate,
                     "Installs": n, "Amount (Rs.)": n * rate})
    return incentive, rows


def calculate_billing(total_installs: int, unit_rate: float, addon: float, slab_total: int = None) -> dict:
    """Total Monthly Cost = Base Cost + Tiered Slab Incentive + Flat Add-on.

    The incentive is earned on the month's TOTAL installs, whatever their type
    (`slab_total` = 1PH + 3PH). Every install in a slab earns that slab's rate,
    so this type's share of the incentive is in proportion to its installs:
    incentive on the total x (this type's installs / total). The 1PH and 3PH
    shares add up to exactly the incentive on the combined count."""
    slab_total = total_installs if slab_total is None else max(int(slab_total), total_installs)
    combined, slab_breakdown = tier_slabs(slab_total) if slab_total > 0 else (0.0, [])
    if total_installs <= 0:
        return {"base_cost": 0.0, "tier_incentive": 0.0, "flat_addon": 0.0, "total_cost": 0.0,
                "blended_per_install": 0.0, "slabs": slab_breakdown, "slab_total": slab_total,
                "tier_incentive_combined": combined}
    tier_incentive = combined * total_installs / slab_total
    base_cost = total_installs * unit_rate
    flat_addon = total_installs * addon
    total_cost = base_cost + tier_incentive + flat_addon
    return {
        "base_cost": base_cost, "tier_incentive": tier_incentive, "flat_addon": flat_addon,
        "total_cost": total_cost, "blended_per_install": total_cost / total_installs,
        "slabs": slab_breakdown, "slab_total": slab_total, "tier_incentive_combined": combined,
    }


# A stable per-PIN token, remembered in the browser (localStorage) after a
# successful login, so Streamlit Community Cloud's app-sleep / session-reset
# behavior doesn't force a fresh PIN entry on a device that already unlocked
# it — this trades a little security for not re-typing the PIN constantly.
# Change PIN_CODE any time to invalidate every remembered browser at once.
REMEMBER_TOKEN = hashlib.sha256((PIN_CODE + "vja-remember-v1").encode()).hexdigest()[:20]
READ_TTL = 600  # seconds. Every open session re-reads all 11 worksheets once per
# TTL window, so this sets the app's standing call rate: at 90s that was ~15
# read calls/min per session and about 4 open sessions (phones, browser tabs)
# exhausted Google's ~60/min quota — which showed up as "limit reached" and,
# because a rate-limited read then retries with 3s and 6s pauses, as the app
# crawling. At 600s it is ~2/min per session. Writes still invalidate their own
# sheet immediately, so saves appear at once; Refresh reloads everything.
HALF_DAY_CUTOFF = "13:30:00"  # H1 = first install .. 13:30, H2 = 13:30 .. last install
FORECAST_DAY_END = "18:00:00"  # assumed end-of-workday for the forecasted-total projection

# ── Conditional formatting thresholds ────────────────────────────────────────
# Mirrors the colour rules used in the LoginID_Summary sheet of the MDM export.
# Tune these if your team size / daily targets differ.
# Table/PNG conditional-formatting pairs. Inks are the design system's signal
# tokens (success-700 / warning-700 / danger-700) so tables match the rest of
# the UI; literal hex because matplotlib and pandas Styler can't read CSS vars.
# The previous orange pair measured 4.44:1 (below AA) — these all clear it.
CF_GREEN_BG, CF_GREEN_FONT = "#C6EFCE", "#0C6633"
CF_YELLOW_BG, CF_YELLOW_FONT = "#FFEB9C", "#875200"
CF_ORANGE_BG, CF_ORANGE_FONT = "#FFD9B3", "#875200"
CF_RED_BG, CF_RED_FONT = "#FFC7CE", "#A93226"

# Per installer × hour cell (e.g. B3:L13 in the source sheet): <2 red, =2 yellow, >2 green
HOURLY_CELL_THRESHOLD = 2
# Per-installer daily Total column (M3:M13 / Q16:Q26): <10 red, 10-15 neutral, 15-20 yellow, >20 green
INSTALLER_TOTAL_RED_MAX, INSTALLER_TOTAL_YELLOW_MIN, INSTALLER_TOTAL_YELLOW_MAX = 10, 15, 20
# Bottom TOTAL row, per-hour aggregate (B14:L14 / U17:U27): same 4-tier scheme
HOURLY_TOTAL_RED_MAX, HOURLY_TOTAL_YELLOW_MIN, HOURLY_TOTAL_YELLOW_MAX = 10, 15, 20
# Grand total for the day (M14): <150 red, 150-200 yellow, >200 green
GRAND_TOTAL_RED_MAX, GRAND_TOTAL_YELLOW_MAX = 150, 200
# Avg install time in minutes (V32:V42): <20 green (fast), 20-30 yellow, >30 red (slow)
# "Active pace" thresholds, calibrated to the field reality that even the
# slowest installer completes a 1PH install in ~25 min hands-on. Because
# breaks/travel are now excluded from this figure, the old 20/30 bands (which
# were measured against break-inflated numbers) would have shown everyone green.
AVG_TIME_GREEN_MAX, AVG_TIME_YELLOW_MAX = 15, 25

# Any gap longer than this between two consecutive installs is treated as a
# break / travel / waiting, not install work, and is excluded from the
# Avg Time/Install figure. NOT used by the forecast — see forecast_total_installs.
BREAK_GAP_THRESHOLD_MIN = 60


def tier_colors(v, red_max, yellow_min, yellow_max):
    """4-tier: <red_max red · red_max-yellow_min orange · yellow_min-yellow_max yellow · >yellow_max green.
    Returns a (bg_hex, font_hex) tuple, or (None, None) if v isn't numeric.
    Shared by the on-screen CSS styling and the exported-image renderer so both
    always show identical colours."""
    try:
        v = float(v)
    except Exception:
        return (None, None)
    if v < red_max:
        return (CF_RED_BG, CF_RED_FONT)
    if v < yellow_min:
        return (CF_ORANGE_BG, CF_ORANGE_FONT)
    if v <= yellow_max:
        return (CF_YELLOW_BG, CF_YELLOW_FONT)
    return (CF_GREEN_BG, CF_GREEN_FONT)


def cell_colors_3tier(v, mid):
    """3-tier for a single count cell: <mid red · =mid yellow · >mid green."""
    try:
        v = float(v)
    except Exception:
        return (None, None)
    if v < mid:
        return (CF_RED_BG, CF_RED_FONT)
    if v == mid:
        return (CF_YELLOW_BG, CF_YELLOW_FONT)
    return (CF_GREEN_BG, CF_GREEN_FONT)


def avg_time_colors(v):
    """Lower avg install time is better: <20 green · 20-30 yellow · >30 red."""
    try:
        v = float(v)
    except Exception:
        return (None, None)
    if v <= 0:
        return (None, None)
    if v < AVG_TIME_GREEN_MAX:
        return (CF_GREEN_BG, CF_GREEN_FONT)
    if v <= AVG_TIME_YELLOW_MAX:
        return (CF_YELLOW_BG, CF_YELLOW_FONT)
    return (CF_RED_BG, CF_RED_FONT)


def _is_aggregate_row(label) -> bool:
    """True for the grand TOTAL row and for per-supervisor subtotal rows, which
    are team aggregates and so use the 4-tier total thresholds rather than the
    per-installer-hour ones."""
    s = str(label).strip()
    return s.upper() == "TOTAL" or s.startswith("—")


# ── Export-as-image helpers (Dashboard + Analytics "Download as Image") ─────
def build_hourly_color_grid(df: pd.DataFrame, hour_cols):
    """Per-cell (bg, font) grid matching the hourly table's on-screen colours,
    for rendering the same table as a PNG."""
    grid = []
    for i in range(len(df)):
        is_total_row = _is_aggregate_row(df.iloc[i]["Installer"])
        row_colors = []
        for col in df.columns:
            if col == "Installer":
                row_colors.append((None, None))
            elif col in hour_cols:
                v = df.iloc[i][col]
                row_colors.append(
                    tier_colors(v, HOURLY_TOTAL_RED_MAX, HOURLY_TOTAL_YELLOW_MIN, HOURLY_TOTAL_YELLOW_MAX)
                    if is_total_row else cell_colors_3tier(v, HOURLY_CELL_THRESHOLD)
                )
            elif col == "Total":
                row_colors.append(tier_colors(df.iloc[i][col], INSTALLER_TOTAL_RED_MAX, INSTALLER_TOTAL_YELLOW_MIN, INSTALLER_TOTAL_YELLOW_MAX))
            else:
                row_colors.append((None, None))
        grid.append(row_colors)
    return grid


def build_single_col_color_grid(df: pd.DataFrame, col_name: str, color_func):
    """(bg, font) grid with colour only on one column — used for the Total
    column of the Technician Breakdown table and the avg-time table."""
    grid = []
    for i in range(len(df)):
        row_colors = []
        for col in df.columns:
            row_colors.append(color_func(df.iloc[i][col]) if col == col_name else (None, None))
        grid.append(row_colors)
    return grid


# ── Table image export ───────────────────────────────────────────────────────
# Landscape, measured layout. Replaces a matplotlib table whose output size,
# margins and proportions changed with every table (it centred the table in a
# fixed figure, then cropped whatever whitespace was left) and was capped in
# portrait. Here every column is sized from its actual text and the whole
# table is scaled to fit one landscape canvas, so every export looks the same.
# Phone held sideways is ~19.5:9 (~2.17:1). A 16:9 canvas is taller than that,
# so it left an empty band under shorter tables and showed letterboxed.
IMG_W, IMG_H_MIN = 1920, 885           # ~2.17:1 — a phone in landscape
IMG_MARGIN = 56
IMG_FONT_MAX, IMG_FONT_MIN = 30, 15     # px; shrinks between these to fit
IMG_INK, IMG_INK_SOFT = (20, 24, 31), (75, 79, 86)          # ink-900, ink-600
IMG_HEAD_BG, IMG_HAIRLINE = (20, 24, 31), (226, 228, 232)
IMG_STRIPE = (246, 247, 249)
IMG_BRAND = (14, 110, 122)                                   # brand-700


def _img_font(size: int, bold: bool = False):
    """DejaVu ships inside matplotlib, which is already a dependency — so the
    same font is available everywhere the app runs, including Streamlit Cloud."""
    from PIL import ImageFont
    import os
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(os.path.join(matplotlib.get_data_path(), "fonts", "ttf", name), size)
    except Exception:
        return ImageFont.load_default(size=size)


@functools.lru_cache(maxsize=1)
def _logo_print_bytes() -> bytes:
    """The print logo, decoded once. A plain cache rather than st.cache_resource:
    image exports are built on a download thread with no Streamlit context."""
    return base64.b64decode(LOGO_PRINT_B64)


def _draw_image_header(img, d, fs: int, heading: str, meta) -> int:
    """Heading, logo top-right, header lines and the brand rule — identical on
    every exported image (tables and the map). Returns the y below it."""
    f_title, f_meta = _img_font(int(fs * 1.25), True), _img_font(int(fs * 0.9))
    y = IMG_MARGIN
    d.text((IMG_MARGIN, y), heading, font=f_title, fill=IMG_INK)
    try:
        logo = Image.open(io.BytesIO(_logo_print_bytes())).convert("RGB")
        lh = int(fs * 2.4)
        logo = logo.resize((int(logo.width * lh / logo.height), lh))
        img.paste(logo, (IMG_W - IMG_MARGIN - logo.width, IMG_MARGIN - int(fs * 0.3)))
    except Exception:
        pass    # the logo is decoration — never fail an export over it
    y += int(fs * 1.9)
    for m in meta:
        d.text((IMG_MARGIN, y), m, font=f_meta, fill=IMG_INK_SOFT)
        y += int(fs * 1.35)
    y += int(fs * 0.4)
    d.line([(IMG_MARGIN, y), (IMG_W - IMG_MARGIN, y)], fill=IMG_BRAND, width=max(2, fs // 8))
    return y + int(fs * 0.6)


def _hex_to_rgb(h):
    h = str(h).lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) if len(h) == 6 else None


def dataframe_to_png_bytes(df: pd.DataFrame, color_grid=None, title: str = None) -> bytes:
    """Table -> landscape PNG.

    `title` may span lines: the first is the heading, the rest are header
    lines (scope, last install, totals, forecast). Callers keep passing one
    string, so the format is identical across every export in the app."""
    from PIL import Image, ImageDraw

    lines = [l for l in (title or "").split("\n") if l.strip()]
    heading, meta = (lines[0], lines[1:]) if lines else ("", [])
    headers = [str(h) for h in df.columns]
    body = [["" if pd.isna(v) else str(v) for v in row] for row in df.itertuples(index=False)]
    n_rows, n_cols = len(body), len(headers)
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))

    def text_w(s, font):
        return probe.textlength(s, font=font)

    def natural_widths(fs):
        """Each column as wide as its widest cell (header included) + padding."""
        fb, fr = _img_font(fs, True), _img_font(fs)
        pad = fs * 1.4
        return [max([text_w(headers[j], fb)] + [text_w(r[j], fr) for r in body]) + pad
                for j in range(n_cols)]

    # Header block height depends on font size too; size it for the chosen fs.
    def header_h(fs):
        return int(fs * 1.9) + len(meta) * int(fs * 1.35) + int(fs * 1.0)

    avail_w = IMG_W - 2 * IMG_MARGIN

    # 1) Largest font whose natural table width fits the landscape width.
    fs = IMG_FONT_MAX
    while fs > IMG_FONT_MIN and sum(natural_widths(fs)) > avail_w:
        fs -= 1
    # 2) Then shrink further, if needed, so all rows fit the landscape height.
    row_h = lambda f: int(f * 2.0)
    while fs > IMG_FONT_MIN and (header_h(fs) + (n_rows + 1) * row_h(fs) + 2 * IMG_MARGIN) > IMG_H_MIN:
        fs -= 1

    widths = natural_widths(fs)
    # Spread leftover width across columns so the table spans the canvas
    # instead of floating in the middle.
    spare = avail_w - sum(widths)
    if spare > 0:
        widths = [w + spare * (w / sum(widths)) for w in widths]
    # At the floor font a very wide table can still overflow: scale to fit.
    elif spare < 0:
        widths = [w * avail_w / sum(widths) for w in widths]

    hh = header_h(fs)
    # Rows stretch to fill the landscape height, so a short table uses the
    # whole canvas instead of leaving an empty band below it. Capped so a
    # 3-row table doesn't get comically tall rows.
    avail_h = IMG_H_MIN - 2 * IMG_MARGIN - hh
    rh = int(min(fs * 2.9, max(row_h(fs), avail_h / (n_rows + 1))))
    table_h = (n_rows + 1) * rh
    # Stays 16:9; only grows taller when rows can't fit even at the floor
    # font, so text never drops below a readable size.
    canvas_h = max(IMG_H_MIN, hh + table_h + 2 * IMG_MARGIN)

    img = Image.new("RGB", (IMG_W, canvas_h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    f_head, f_cell, f_cell_b = _img_font(fs, True), _img_font(fs), _img_font(fs, True)
    y = _draw_image_header(img, d, fs, heading, meta)

    # -- Table --
    x0 = IMG_MARGIN
    xs = [x0]
    for w in widths:
        xs.append(xs[-1] + w)

    def cell_text(x_left, w, top, s, font, fill):
        tw = text_w(s, font)
        # Truncate only if a cell still can't fit after scaling.
        while s and tw > w - fs * 0.6:
            s = s[:-2] + "…"
            tw = text_w(s, font)
        bbox = d.textbbox((0, 0), "Ag", font=font)
        th = bbox[3] - bbox[1]
        d.text((x_left + (w - tw) / 2, top + (rh - th) / 2 - bbox[1]), s, font=font, fill=fill)

    d.rectangle([xs[0], y, xs[-1], y + rh], fill=IMG_HEAD_BG)
    for j, h in enumerate(headers):
        cell_text(xs[j], widths[j], y, h, f_head, (255, 255, 255))
    y += rh

    for i, row in enumerate(body):
        is_agg = row and (row[0].strip().upper() == "TOTAL" or row[0].strip().startswith("—"))
        d.rectangle([xs[0], y, xs[-1], y + rh], fill=IMG_STRIPE if i % 2 else (255, 255, 255))
        for j, val in enumerate(row):
            bg, fg = (None, None)
            if color_grid is not None:
                try:
                    bg, fg = color_grid[i][j]
                except (IndexError, TypeError):
                    pass
            bg_rgb = _hex_to_rgb(bg) if bg else None
            if bg_rgb:
                d.rectangle([xs[j], y, xs[j + 1], y + rh], fill=bg_rgb)
            ink = _hex_to_rgb(fg) if fg else IMG_INK
            bold = bool(fg) or is_agg
            cell_text(xs[j], widths[j], y, val, f_cell_b if bold else f_cell, ink or IMG_INK)
        d.line([(xs[0], y + rh), (xs[-1], y + rh)], fill=IMG_HAIRLINE, width=1)
        y += rh

    for x in xs:   # column rules
        d.line([(x, y - n_rows * rh - rh), (x, y)], fill=IMG_HAIRLINE, width=1)
    d.rectangle([xs[0], y - (n_rows + 1) * rh, xs[-1], y], outline=IMG_HAIRLINE, width=1)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


_RENDER_LOCK = threading.Lock()   # the Map PNG still uses matplotlib, whose pyplot state isn't thread-safe


def _is_ios() -> bool:
    """An iPhone / iPad browser. There, a download opens the file full screen
    with no way back — in the home-screen app it meant closing and reopening
    the app every time — so files are handed to the share sheet instead."""
    forced = st.session_state.get("_force_ios")
    if forced is not None:
        return bool(forced)
    try:
        ua = st.context.headers.get("User-Agent", "") or ""
    except Exception:
        ua = ""
    return any(t in ua for t in ("iPhone", "iPad", "iPod"))


def _ios_share_widget(data, file_name: str, mime: str):
    """A Save / Share button that opens the iPhone share sheet (Save Image,
    Save to Files, WhatsApp...). Closing it leaves the app where it was.
    Runs in the component frame but uses the app page's own share sheet; if
    that isn't available, the file opens in a new tab that has a Done button."""
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    b64 = base64.b64encode(raw).decode("ascii")
    safe_name = _json.dumps(str(file_name))
    html_frame(f"""
<button id="b" style="width:100%;height:42px;border-radius:10px;border:1px solid #0E6E7A;background:#0E6E7A;
  color:#fff;font:600 15px -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;cursor:pointer;">
  📤 Save / Share</button>
<script>
(function () {{
  const b64 = "{b64}", name = {safe_name}, type = {_json.dumps(mime or "application/octet-stream")};
  document.getElementById("b").addEventListener("click", async function () {{
    const P = window.parent;
    const bin = atob(b64), arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    let file;
    try {{ file = new P.File([arr], name, {{type: type}}); }} catch (e) {{ file = new File([arr], name, {{type: type}}); }}
    try {{
      if (P.navigator.canShare && P.navigator.canShare({{files: [file]}})) {{
        await P.navigator.share({{files: [file], title: name}});
        return;
      }}
    }} catch (e) {{ if (e && e.name === "AbortError") return; }}
    const url = P.URL.createObjectURL(file);
    const a = P.document.createElement("a");
    a.href = url; a.target = "_blank"; a.rel = "noopener";
    P.document.body.appendChild(a); a.click();
    setTimeout(function () {{ a.remove(); P.URL.revokeObjectURL(url); }}, 120000);
  }});
}})();
</script>""", height=46)


def download_button(label: str, data, file_name: str = None, mime: str = None, key: str = None,
                    width: str = "stretch", on_click="ignore", **kwargs):
    """st.download_button everywhere except iPhone / iPad, where the file goes
    to the share sheet (see _is_ios). `data` may be bytes, text, or a callable
    that builds the file. On iPhone a callable is built on the first tap and
    shared on the second — a share has to start from a tap of its own."""
    if not _is_ios():
        return st.download_button(label, data=data, file_name=file_name, mime=mime, key=key,
                                  width=width, on_click=on_click, **kwargs)
    key = key or f"dl_{file_name}"
    if callable(data):
        store = f"_ios_file_{key}"
        if store not in st.session_state:
            def _prepare():
                try:
                    st.session_state[store] = data()
                except Exception as e:      # shown below instead of a share button
                    st.session_state[store] = e
                st.session_state["_ios_fresh"] = store
            st.button(label, key=f"{key}_prep", width=width, on_click=_prepare,
                      help="Prepares the file, then shows a Save / Share button.")
            return None
        data = st.session_state[store]
        if isinstance(data, Exception):
            st.session_state.pop(store, None)
            st.error(f"❌ Couldn't prepare {file_name}: {data}")
            return None
        st.caption(f"{file_name} is ready.")
    _ios_share_widget(data, file_name, mime)
    return None


def lazy_download_button(label: str, make_bytes, file_name: str, mime: str, key: str):
    """One-click download whose file is only built when clicked.

    Streamlit >= 1.64 accepts a callable for `data`, run on click on a separate
    thread. That replaces the old two-step "prepare, then download" pattern,
    which needed two clicks and — once prepared — rebuilt the file on every
    later interaction. on_click="ignore" stops the download from rerunning
    (and redrawing) the entire app."""
    def _build():
        with _RENDER_LOCK:
            return make_bytes()
    download_button(label, data=_build, file_name=file_name, mime=mime, width="stretch", key=key)


def download_image_button(df: pd.DataFrame, file_name: str, key: str, color_grid=None, title: str = None, label: str = "📷 Download as Image"):
    """Download-as-Image for a table: one click, rendered only on demand."""
    if df.empty:
        return
    # Snapshot the inputs now: this function is called in loops (one block
    # per supervisor), and the render happens later on another thread.
    df_snap, grid_snap, title_snap = df.copy(), color_grid, title
    lazy_download_button(
        label, lambda: dataframe_to_png_bytes(df_snap, color_grid=grid_snap, title=title_snap),
        file_name, "image/png", key,
    )


def build_map_snapshot_png(df: pd.DataFrame, title: str) -> bytes:
    """A positional scatter of the filtered pins (Longitude/Latitude, no
    street/satellite basemap tiles — the app has no mapping API key
    configured) saved as a shareable PNG. This is a plot of the pin
    positions, not a screenshot of the interactive tile map above."""
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7.5, 6.5))
    ax.scatter(df["_long"], df["_lat"], s=45, c="#00B4C0", edgecolors="white", linewidths=0.9, zorder=3)
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.set_title(title, fontsize=12, fontweight="bold", wrap=True)
    ax.grid(True, linestyle="--", alpha=0.4)
    for spine in ["top", "right"]:
        ax.spines[spine].set_visible(False)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


# ── Real-basemap map snapshot (used by the weekly customer report) ──────────
MAP_PIN_LIMIT = 3000       # above this, the Map shows density instead of every pin
MAP_PICKER_LIMIT = 50      # pins listed in the Map's "Select A Pin" picker
MAP_TABLE_LIMIT = 1000     # rows shown in the Map's records table (all in the CSV)
LOG_PICKER_LIMIT = 200     # records listed in the Installation Log picker

# The interactive Map tab's pydeck view shows real street-map tiles without
# needing an API key (pydeck's default free tile provider). matplotlib can't
# fetch map tiles on its own, so for a static PNG we fetch the same style of
# free XYZ tiles directly (CARTO's "light_all" basemap, no key required) and
# composite the filtered points on top — giving a snapshot that matches what
# you see live on the Map tab, cropped tightly to just those points.
# ── Stray pins ─────────────────────────────────────────────────────────────
# A single pin kilometres from the rest (a bad GPS fix, or a meter logged under
# the wrong section) forces any "fit all pins" view to zoom out until every
# real install collapses into one corner. Such pins are kept out of the VIEW —
# never out of the data — and named on the image so they can be checked.
STRAY_PIN_MIN_M = 800   # a pin this close to the group is never called stray


def _dist_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def split_stray_pins(lats, lons):
    """Return a list of booleans, True = stray. Distance from the median point,
    with an IQR fence — robust to the very outliers it's looking for, unlike a
    mean. Needs a handful of pins before it will call anything stray."""
    n = len(lats)
    if n < 5:
        return [False] * n
    mlat, mlon = float(pd.Series(lats).median()), float(pd.Series(lons).median())
    d = pd.Series([_dist_m(la, lo, mlat, mlon) for la, lo in zip(lats, lons)])
    q1, q3 = d.quantile(0.25), d.quantile(0.75)
    fence = max(q3 + 3 * (q3 - q1), STRAY_PIN_MIN_M)
    far = [bool(x > fence) for x in d]
    # Only a FEW isolated pins count as stray. A bigger far-off group is a
    # real second work area (e.g. 12 installs 3 km away) — hiding it would
    # misrepresent the section, so then the view simply shows every pin.
    if sum(far) > max(2, int(n * 0.03)):
        return [False] * n
    return far


TILE_SIZE = 256
# OpenStreetMap's standard tiles need no API key. (CARTO's basemaps.cartocdn.com
# now stamps an "API key missing" watermark across its tiles, which was showing
# up in generated reports.) OSM's usage policy requires a real User-Agent and
# only permits modest volumes — fine for a handful of report snippets, but
# don't raise TILE_MAX_GRID much or generate reports in bulk.
TILE_URL_TEMPLATE = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
TILE_ATTRIBUTION = "(c) OpenStreetMap contributors"
TILE_MAX_ZOOM = 18
TILE_MAX_GRID = 5  # cap how many tiles wide/tall we'll fetch, to keep requests fast
TILE_MIN_ASPECT = 0.55  # keep snippets from rendering as a squashed letterbox strip


def _lonlat_to_pixel(lon: float, lat: float, zoom: int) -> tuple:
    """Web Mercator: absolute pixel coordinates at a given zoom (256px tiles)."""
    lat_rad = math.radians(lat)
    n = 2.0 ** zoom
    x = (lon + 180.0) / 360.0 * n * TILE_SIZE
    y = (1.0 - math.log(math.tan(lat_rad) + (1 / math.cos(lat_rad))) / math.pi) / 2.0 * n * TILE_SIZE
    return x, y


def build_basemap_snapshot_png(lats, lons, title: str = None, point_labels=None) -> bytes:
    """Fetches real basemap tiles and plots the given lat/lon points on top,
    auto-zoomed and cropped to fit just those points (with a little padding)
    — a static equivalent of what the interactive Map tab shows live. Falls
    back to the plain scatter-only style (build_map_snapshot_png) if tiles
    can't be fetched (e.g. no internet access from wherever this runs)."""
    from PIL import Image, ImageDraw, ImageFont

    lats = list(lats)
    lons = list(lons)
    if not lats or not lons:
        raise ValueError("No points to plot")

    min_lat, max_lat = min(lats), max(lats)
    min_lon, max_lon = min(lons), max(lons)
    # Pad the bbox so points near the edge aren't flush against the border;
    # enforce a minimum span so a tight cluster (or a single point) doesn't
    # collapse to a zero-size box.
    lat_span = max(max_lat - min_lat, 0.004)
    lon_span = max(max_lon - min_lon, 0.004)

    # Installs strung along a road produce a very wide, very short bbox, which
    # renders as an unreadable letterbox strip. Widen whichever axis is too
    # thin so the snippet keeps a sensible shape.
    lat_extent = lat_span * math.cos(math.radians((min_lat + max_lat) / 2))  # deg lon are narrower away from equator
    if lat_span > 0 and lon_span > 0:
        aspect = lat_extent / lon_span if lon_span else 1.0
        if aspect < TILE_MIN_ASPECT:
            lat_span = (lon_span * TILE_MIN_ASPECT) / max(math.cos(math.radians((min_lat + max_lat) / 2)), 1e-6)
        elif aspect > 1 / TILE_MIN_ASPECT:
            lon_span = lat_extent / TILE_MIN_ASPECT
        center_lat, center_lon = (min_lat + max_lat) / 2, (min_lon + max_lon) / 2
        min_lat, max_lat = center_lat - lat_span / 2, center_lat + lat_span / 2
        min_lon, max_lon = center_lon - lon_span / 2, center_lon + lon_span / 2

    pad_lat, pad_lon = lat_span * 0.15, lon_span * 0.15
    min_lat, max_lat = min_lat - pad_lat, max_lat + pad_lat
    min_lon, max_lon = min_lon - pad_lon, max_lon + pad_lon

    try:
        # Pick the highest zoom where the padded bbox still fits within
        # TILE_MAX_GRID tiles on each axis.
        zoom = TILE_MAX_ZOOM
        for z in range(TILE_MAX_ZOOM, 0, -1):
            x1, y1 = _lonlat_to_pixel(min_lon, max_lat, z)  # top-left
            x2, y2 = _lonlat_to_pixel(max_lon, min_lat, z)  # bottom-right
            tiles_wide = (x2 - x1) / TILE_SIZE
            tiles_tall = (y2 - y1) / TILE_SIZE
            if tiles_wide <= TILE_MAX_GRID and tiles_tall <= TILE_MAX_GRID:
                zoom = z
                break
        else:
            zoom = 1

        px1, py1 = _lonlat_to_pixel(min_lon, max_lat, zoom)
        px2, py2 = _lonlat_to_pixel(max_lon, min_lat, zoom)

        tile_x1, tile_y1 = int(px1 // TILE_SIZE), int(py1 // TILE_SIZE)
        tile_x2, tile_y2 = int(px2 // TILE_SIZE), int(py2 // TILE_SIZE)

        composite_w = (tile_x2 - tile_x1 + 1) * TILE_SIZE
        composite_h = (tile_y2 - tile_y1 + 1) * TILE_SIZE
        composite = Image.new("RGB", (composite_w, composite_h), "#E7E9EE")

        for tx in range(tile_x1, tile_x2 + 1):
            for ty in range(tile_y1, tile_y2 + 1):
                tile_img = _fetch_tile(zoom, tx, ty)   # None: that tile stays blank
                if tile_img is not None:
                    composite.paste(tile_img, ((tx - tile_x1) * TILE_SIZE, (ty - tile_y1) * TILE_SIZE))

        # Crop to the exact padded bbox (not the full tile grid).
        origin_x, origin_y = tile_x1 * TILE_SIZE, tile_y1 * TILE_SIZE
        crop_box = (int(px1 - origin_x), int(py1 - origin_y), int(px2 - origin_x), int(py2 - origin_y))
        cropped = composite.crop(crop_box)

        draw = ImageDraw.Draw(cropped)
        # Marker size scales with the canvas. A fixed 6px dot is invisible once
        # a ~1200px composite is shrunk into a ~60mm PDF thumbnail, so size it
        # as a fraction of the image instead, with a floor for tiny crops.
        _span = min(cropped.width, cropped.height)
        r = max(7, int(_span * 0.022))
        outline_w = max(2, r // 3)
        for i, (lat, lon) in enumerate(zip(lats, lons)):
            x, y = _lonlat_to_pixel(lon, lat, zoom)
            x, y = x - origin_x - crop_box[0], y - origin_y - crop_box[1]
            draw.ellipse([x - r, y - r, x + r, y + r], fill="#00B4C0", outline="white", width=outline_w)
            if point_labels and i < len(point_labels) and point_labels[i]:
                draw.text((x + r + 3, y - r), str(point_labels[i]), fill="#14181F")

        # OSM's tile usage policy requires visible attribution.
        try:
            attr_font = ImageFont.load_default(size=11)
        except Exception:
            attr_font = ImageFont.load_default()
        attr_w = draw.textlength(TILE_ATTRIBUTION, font=attr_font) if hasattr(draw, "textlength") else 140
        draw.rectangle([cropped.width - attr_w - 8, cropped.height - 16, cropped.width, cropped.height], fill="white")
        draw.text((cropped.width - attr_w - 4, cropped.height - 14), TILE_ATTRIBUTION, fill="#64748B", font=attr_font)

        if title:
            banner_h = 34
            banner = Image.new("RGB", (cropped.width, cropped.height + banner_h), "white")
            banner.paste(cropped, (0, banner_h))
            d2 = ImageDraw.Draw(banner)
            try:
                font = ImageFont.load_default(size=16)
            except Exception:
                font = ImageFont.load_default()
            d2.text((8, 8), title, fill="#14181F", font=font)
            cropped = banner

        buf = io.BytesIO()
        cropped.save(buf, format="PNG")
        buf.seek(0)
        return buf.getvalue()
    except Exception:
        # Network unavailable or tile fetch failed — fall back to the plain
        # scatter-only style rather than erroring out the whole report.
        fallback_df = pd.DataFrame({"_lat": lats, "_long": lons})
        return build_map_snapshot_png(fallback_df, title or "Install Locations")


def _fetch_tile(z: int, x: int, y: int):
    import requests
    from PIL import Image
    try:
        r = requests.get(TILE_URL_TEMPLATE.format(z=z, x=x, y=y), timeout=6,
                         headers={"User-Agent": "SmartMeterFieldTracker/1.0"})
        if r.status_code == 200:
            return Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception:
        pass
    return None


def build_map_export_png(pins: pd.DataFrame, heading: str, meta_lines) -> bytes:
    """Map tab export: street map, landscape, same header/logo as the table
    images, framed on the group of installs rather than on every pin.

    Replaces a plain latitude/longitude scatter with no streets, whose frame
    was stretched by any stray pin until the real installs sat in a corner."""
    from PIL import Image, ImageDraw

    lats = pd.to_numeric(pins["_lat"], errors="coerce")
    lons = pd.to_numeric(pins["_long"], errors="coerce")
    ok = lats.notna() & lons.notna()
    pins, lats, lons = pins[ok], lats[ok].tolist(), lons[ok].tolist()
    stray = split_stray_pins(lats, lons)
    keep_lat = [la for la, s in zip(lats, stray) if not s]
    keep_lon = [lo for lo, s in zip(lons, stray) if not s]

    meta = list(meta_lines)
    meta.append(f"{len(keep_lat):,} pin(s) shown")
    if any(stray):
        strays = pins[[bool(s) for s in stray]]
        bits = []
        for _, r in strays.head(3).iterrows():
            sno = clean_id_value(r.get("sno", "")) or "no SNO"
            bits.append(f"SNO {sno} at {float(r['_lat']):.4f}, {float(r['_long']):.4f}")
        more = f" (+{len(strays) - 3} more)" if len(strays) > 3 else ""
        meta.append(f"{len(strays)} pin(s) far from the rest, not shown — check location: " + "; ".join(bits) + more)

    fs = 26
    f_meta = _img_font(int(fs * 0.9))
    map_w = IMG_W - 2 * IMG_MARGIN

    canvas = Image.new("RGB", (IMG_W, IMG_H_MIN), (255, 255, 255))
    d = ImageDraw.Draw(canvas)

    # Wrap header lines to the image width — the stray-pin note can list
    # several SNOs with coordinates and would otherwise run off the edge.
    wrapped = []
    for m in meta:
        words, line = m.split(" "), ""
        for w in words:
            trial = f"{line} {w}".strip()
            if d.textlength(trial, font=f_meta) > map_w and line:
                wrapped.append(line)
                line = w
            else:
                line = trial
        wrapped.append(line)
    meta = wrapped

    # -- Header (identical treatment to the table images) --
    map_top = _draw_image_header(canvas, d, fs, heading, meta)
    map_h = IMG_H_MIN - IMG_MARGIN - map_top

    if not keep_lat:
        d.text((IMG_MARGIN, map_top + 20), "No pins with coordinates for this view.", font=f_meta, fill=IMG_INK_SOFT)
        buf = io.BytesIO(); canvas.save(buf, format="PNG", optimize=True); return buf.getvalue()

    # -- Frame: the kept pins, padded, stretched to the map area's shape --
    min_lat, max_lat = min(keep_lat), max(keep_lat)
    min_lon, max_lon = min(keep_lon), max(keep_lon)
    # Highest zoom at which the padded pin box still fits the map area.
    zoom = TILE_MAX_ZOOM
    for z in range(TILE_MAX_ZOOM, 1, -1):
        x1, y1 = _lonlat_to_pixel(min_lon, max_lat, z)
        x2, y2 = _lonlat_to_pixel(max_lon, min_lat, z)
        if (x2 - x1) * 1.25 <= map_w and (y2 - y1) * 1.25 <= map_h:
            zoom = z
            break
    zoom = min(zoom, 18)
    x1, y1 = _lonlat_to_pixel(min_lon, max_lat, zoom)
    x2, y2 = _lonlat_to_pixel(max_lon, min_lat, zoom)
    bw, bh = max(x2 - x1, 1) * 1.25, max(y2 - y1, 1) * 1.25
    # Crop box at this zoom with EXACTLY the map area's aspect, centred on the
    # pins, then scaled up by k (< 2, since the next zoom level didn't fit).
    k = min(map_w / bw, map_h / bh)
    cw, ch = map_w / k, map_h / k
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    left, top = cx - cw / 2, cy - ch / 2

    tx0, ty0 = int(left // TILE_SIZE), int(top // TILE_SIZE)
    tx1, ty1 = int((left + cw) // TILE_SIZE), int((top + ch) // TILE_SIZE)
    mosaic = Image.new("RGB", ((tx1 - tx0 + 1) * TILE_SIZE, (ty1 - ty0 + 1) * TILE_SIZE), (236, 238, 241))
    got_any = False
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            tile = _fetch_tile(zoom, tx, ty)
            if tile is not None:
                mosaic.paste(tile, ((tx - tx0) * TILE_SIZE, (ty - ty0) * TILE_SIZE))
                got_any = True
    ox, oy = left - tx0 * TILE_SIZE, top - ty0 * TILE_SIZE
    view = mosaic.crop((int(ox), int(oy), int(ox + cw), int(oy + ch))).resize((map_w, map_h))

    vd = ImageDraw.Draw(view)
    r = max(7, int(min(map_w, map_h) * 0.012))
    for la, lo in zip(keep_lat, keep_lon):
        px, py = _lonlat_to_pixel(lo, la, zoom)
        vx, vy = (px - left) * k, (py - top) * k
        vd.ellipse([vx - r, vy - r, vx + r, vy + r], fill=(0, 180, 192), outline=(255, 255, 255), width=max(2, r // 3))

    note = TILE_ATTRIBUTION if got_any else "Street map unavailable — pin positions only"
    nf = _img_font(15)
    nw = vd.textlength(note, font=nf)
    vd.rectangle([map_w - nw - 16, map_h - 26, map_w, map_h], fill=(255, 255, 255))
    vd.text((map_w - nw - 8, map_h - 22), note, font=nf, fill=IMG_INK_SOFT)

    canvas.paste(view, (IMG_MARGIN, map_top))
    d.rectangle([IMG_MARGIN, map_top, IMG_MARGIN + map_w - 1, map_top + map_h - 1], outline=IMG_HAIRLINE, width=1)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def build_kml(df: pd.DataFrame, doc_name: str = "Installed Meters") -> bytes:
    """Standard KML with one Placemark per row (needs _lat/_long numeric
    columns) — openable in Google Earth, Google My Maps, QGIS, or any other
    GIS tool the field team already has."""
    import xml.sax.saxutils as sx

    def esc(v):
        return sx.escape(str(v)) if v is not None else ""

    detail_labels = [
        ("SNO", "sno"), ("Section", "location"), ("Date", "date"), ("Time", "time"),
        ("Installer", "tech_name"), ("Old Meter No", "old_meter_no"), ("New Meter No", "new_meter_no"),
    ]
    placemarks = []
    for _, r in df.iterrows():
        name = clean_id_value(r.get("sno")) or str(r.get("tech_name") or "Install").strip()
        desc_lines = [f"{label}: {esc(r.get(col))}" for label, col in detail_labels if col in df.columns and str(r.get(col, "")).strip()]
        description = "&#10;".join(desc_lines)
        placemarks.append(
            f"<Placemark><name>{esc(name)}</name><description>{description}</description>"
            f"<Point><coordinates>{r['_long']},{r['_lat']},0</coordinates></Point></Placemark>"
        )

    kml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
        f"<name>{esc(doc_name)}</name>{''.join(placemarks)}"
        "</Document></kml>"
    )
    return kml.encode("utf-8")


def dataframe_height(n_rows: int, row_px: int = 38, header_px: int = 38, max_px: int = 640) -> int:
    """Height (px) that fits every row without Streamlit's internal vertical
    scrollbar, capped at max_px for very long tables (which fall back to the
    normal scrollable view rather than pushing the page too tall)."""
    return min(header_px + row_px * max(n_rows, 1) + 3, max_px)


def _table_cell_text(v) -> str:
    """How a value reads in a table: blank for missing, whole numbers without a
    trailing .0, thousands separated, other decimals to two places."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, (int, float)) or hasattr(v, "dtype"):
        try:
            if pd.isna(v):
                return ""
            f = float(v)
            return f"{int(f):,}" if f.is_integer() else f"{f:,.2f}"
        except (TypeError, ValueError):
            pass
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    return str(v)


_TABLE_CSS = (
    '<style>'
    '.tl-scroll{overflow-x:auto;overflow-y:hidden;-webkit-overflow-scrolling:touch;overscroll-behavior-x:contain;'
    'border:1px solid var(--hairline);border-radius:var(--radius-md);margin-bottom:var(--space-3);}'
    '.tl-scroll table{border-collapse:separate;border-spacing:0;font-size:13px;width:max-content;min-width:100%;'
    'margin:0 !important;}'
    '.tl-scroll th,.tl-scroll td{padding:7px 10px;text-align:center;white-space:nowrap;'
    'border-bottom:1px solid var(--hairline);}'
    '.tl-scroll th{position:sticky;top:0;background:var(--ink-900);color:#fff;font-weight:700;z-index:2;}'
    '.tl-scroll th:first-child,.tl-scroll td:first-child{position:sticky;left:0;text-align:left;z-index:1;'
    'background:var(--surface-100);font-weight:600;box-shadow:1px 0 0 var(--hairline);}'
    '.tl-scroll th:first-child{z-index:3;background:var(--ink-900);}'
    # A long first-column label (e.g. "On old base (shared equally by all
    # four)") wraps rather than filling a phone screen and hiding the numbers.
    '.tl-scroll th:first-child,.tl-scroll td:first-child{white-space:normal;min-width:64px;max-width:44vw;}'
    '.tl-scroll tr.agg td{background-color:var(--surface-200);font-weight:700;}'
    '.tl-scroll tr.sub td{background-color:#F2F4F6;font-weight:600;}'
    '.tl-scroll .tl-empty{color:var(--ink-600);font-style:italic;}'
    '.tl-scroll td.txt{text-align:left;white-space:normal;min-width:180px;max-width:62vw;}'
    '</style>'
)


def render_scroll_table(df: pd.DataFrame, color_grid=None, max_height: int = None, row_classes=None):
    """The app's table: plain HTML that scrolls sideways with the first column
    pinned, used for every read-only table.

    st.dataframe treats a swipe across its header as dragging a column, so on
    a phone scrolling a wide table sideways kept moving its columns. Here a
    swipe only scrolls. Every row is shown — the page scrolls down, the table
    only sideways — unless max_height is given (kept for the few tables that
    can run to hundreds of rows). Colours come from the same (bg, font) grid
    the image export uses. A first-column value of TOTAL (or a subtotal
    starting with "—") is shaded; `row_classes` can mark rows "agg" or "sub"."""
    import html as _html
    head = "".join(f"<th>{_html.escape(str(c))}</th>" for c in df.columns)
    body = []
    for i, row in enumerate(df.itertuples(index=False)):
        cls = row_classes[i] if row_classes is not None and i < len(row_classes) else (
            "agg" if len(row) and _is_aggregate_row(row[0]) else "")
        cells = []
        for j, v in enumerate(row):
            bg, fg = (color_grid[i][j] if color_grid is not None else (None, None))
            style = (f"background:{bg};color:{fg};font-weight:700;" if bg else "")
            text = _table_cell_text(v)
            # Long text (a description, a list of sections) reads left to right
            # and wraps; numbers and short values stay centred on one line.
            txt = ' class="txt"' if j and len(text) > 28 else ""
            cells.append(f'<td{txt} style="{style}">{_html.escape(text)}</td>' if style
                         else f'<td{txt}>{_html.escape(text)}</td>')
        body.append((f'<tr class="{cls}">' if cls else "<tr>") + "".join(cells) + "</tr>")
    if not body:
        body.append(f'<tr><td class="tl-empty" colspan="{max(1, len(df.columns))}">No rows</td></tr>')
    _cap = f' style="max-height:{max_height}px;overflow-y:auto;"' if max_height else ""
    st.markdown(
        _TABLE_CSS + f'<div class="tl-scroll"{_cap}><table><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>',
        unsafe_allow_html=True)


def render_hourly_heatmap(df: pd.DataFrame, hour_cols, color_grid):
    """Alternative to the wide Hourly Count table: a compact heatmap (installer
    x hour + Total) that scales to the container width instead of needing
    horizontal scrolling for teams with many active hours in a day."""
    import matplotlib.pyplot as plt
    import numpy as np

    cols_to_plot = hour_cols + ["Total"]
    n_rows = len(df)
    fig_w = max(6.0, len(cols_to_plot) * 0.85)
    fig_h = max(2.0, n_rows * 0.5 + 1.2)
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))

    img = np.ones((n_rows, len(cols_to_plot), 3))
    for i in range(n_rows):
        for j, col in enumerate(cols_to_plot):
            col_idx = df.columns.get_loc(col)
            bg, _ = color_grid[i][col_idx]
            img[i, j] = tuple(c / 255 for c in _hex_to_rgb(bg)) if bg else (1, 1, 1)

    ax.imshow(img, aspect="auto")
    ax.set_xticks(range(len(cols_to_plot)))
    ax.set_xticklabels(cols_to_plot, rotation=45, ha="right", fontsize=9)
    ax.set_yticks(range(n_rows))
    ax.set_yticklabels(df["Installer"].tolist(), fontsize=9)
    for i in range(n_rows):
        for j, col in enumerate(cols_to_plot):
            ax.text(j, i, str(df.iloc[i][col]), ha="center", va="center", fontsize=9, fontweight="bold", color="#14181F")
    ax.set_xticks(np.arange(-0.5, len(cols_to_plot), 1), minor=True)
    ax.set_yticks(np.arange(-0.5, n_rows, 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.5)
    ax.tick_params(which="minor", size=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    fig.tight_layout()
    st.pyplot(fig, width="stretch")
    plt.close(fig)


# ── TLIS Design System components ──────────────────────────────────────────
# Built to the system's StatTile / TechnicianCard / HeroStat / StatusBadge
# specs. Streamlit's own st.metric and st.dataframe can't express these, so
# they are rendered as HTML against the token variables.

ICON_PATHS = {
    # All drawn on the 24px grid with round caps, per the design system.
    "bolt": '<path d="M13 2 3 14h7l-1 8 10-12h-7l1-8Z"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "alert": '<path d="M12 3 2 20h20L12 3Z"/><path d="M12 10v4"/><circle cx="12" cy="17" r=".9" fill="currentColor" stroke="none"/>',
    "box": '<path d="M21 8 12 3 3 8v8l9 5 9-5V8Z"/><path d="M3 8l9 5 9-5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "gauge": '<path d="M4 18a8 8 0 1 1 16 0"/><path d="M12 18l4-5"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "upload": '<path d="M12 19V7m0 0-4 4m4-4 4 4"/><path d="M4 21h16"/>',
    "download": '<path d="M12 5v12m0 0 4-4m-4 4-4-4"/><path d="M4 21h16"/>',
    "half": '<circle cx="12" cy="12" r="9"/><path d="M12 3v18"/><path d="M12 3a9 9 0 0 1 0 18" fill="currentColor" stroke="none" opacity=".25"/>',
    "users": '<circle cx="9" cy="8" r="3"/><path d="M2.5 20c0-3.3 2.9-6 6.5-6s6.5 2.7 6.5 6"/><circle cx="17.5" cy="9" r="2.3"/><path d="M15.7 14.3c2.6.5 4.8 2.5 4.8 5.7"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 3v5h5"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 11h18"/>',
    "chart": '<path d="M4 20V10M12 20V4M20 20v-7"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
    "target": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5"/>',
    "pin": '<path d="M12 21s7-6.2 7-11a7 7 0 1 0-14 0c0 4.8 7 11 7 11Z"/><circle cx="12" cy="10" r="2.4"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "lock": '<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
    "broom": '<path d="M4 20 14 10"/><path d="M13 5 19 11"/><path d="m11 13 6-6 3 3-6 6-3-3Z"/>',
    "rupee": '<path d="M7 5h10M7 9h10M15 5c0 4-3.5 4-8 4l8 10"/>',
    "receipt": '<path d="M5 3v18l2.5-1.6L10 21l2-1.6L14 21l2.5-1.6L19 21V3Z"/><path d="M9 8h6M9 12h6"/>',
    "plug": '<path d="M9 3v6M15 3v6"/><path d="M6 9h12v3a6 6 0 0 1-12 0Z"/><path d="M12 18v3"/>',
    "wallet": '<rect x="3" y="6" width="18" height="14" rx="2"/><path d="M3 10h18"/><circle cx="16.5" cy="15" r="1.2" fill="currentColor" stroke="none"/><path d="M7 6V4.5A1.5 1.5 0 0 1 8.5 3H17"/>',
    "truck": '<path d="M3 6h11v10H3z"/><path d="M14 9h4l3 3v4h-7"/><circle cx="7" cy="18" r="1.8"/><circle cx="17" cy="18" r="1.8"/>',
}


SEC_ICON_SIZE, SUB_ICON_SIZE = 16, 13


def sec_hdr(icon: str, text: str):
    """Section heading with a line icon. The system uses no emoji as interface
    icons — they render differently on every device."""
    st.markdown(
        f'<div class="sec-hdr">{_icon(icon, "--brand-700", SEC_ICON_SIZE)}'
        f'<span>{text}</span></div>',
        unsafe_allow_html=True,
    )


def sub_hdr(icon: str, text: str):
    st.markdown(
        f'<div class="sub-hdr">{_icon(icon, "--ink-600", SUB_ICON_SIZE)}'
        f'<span>{text}</span></div>',
        unsafe_allow_html=True,
    )


def _icon(name: str, color_var: str, size: int = 14) -> str:
    """Line icon on the 24px grid. The system uses no emoji as interface icons."""
    return (f'<svg viewBox="0 0 24 24" fill="none" stroke="var({color_var})" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" width="{size}" height="{size}">'
            f'{ICON_PATHS.get(name, ICON_PATHS["box"])}</svg>')


def tab_action_bar(key: str):
    """Left-aligned action row at the top of a tab: Refresh. (Installs reach
    the install log by themselves, so Analytics no longer has an Update
    Installs action here.)"""
    with st.container(key=f"row_act_{key}"):
        cols = st.columns([1, 5])
    with cols[0]:
        refresh_button(key, label="↻")


def refresh_button(key: str, label: str = "Refresh"):
    if st.button(label, width="stretch", key=f"refresh_{key}", help="Refresh"):
        # Nothing to confirm, so nothing should be carried into the
        # reloaded page — this is what flooded it with notices.
        st.session_state.pop("_carry_messages", None)
        _RUN_MESSAGES.clear()
        st.cache_data.clear()
        st.rerun()


def render_stat_tiles(tiles):
    """StatTile row. tiles = [(icon, value, line1, line2, tone)] where tone is
    'normal' or 'danger'. Four fit across a phone; the two-line label is what
    keeps the tile narrow without dropping the label under the 11px floor."""
    cells = []
    for icon, value, l1, l2, tone in tiles:
        ink = "--danger-700" if tone == "danger" else "--ink-900"
        stroke = "--danger-700" if tone == "danger" else "--brand-500"
        cells.append(
            f'<div style="background:var(--surface-100);border-radius:var(--radius-md);'
            f'padding:7px 8px;display:flex;flex-direction:column;gap:1px;min-width:0;">'
            f'<div style="display:flex;align-items:center;gap:4px;font-size:11px;color:var(--ink-600);'
            f'font-weight:700;white-space:nowrap;overflow:hidden;">{_icon(icon, stroke, 12)}{l1}</div>'
            f'<div style="font-size:18px;font-weight:800;color:var({ink});white-space:nowrap;'
            f'overflow:hidden;text-overflow:ellipsis;line-height:1.25;">{value}</div>'
            f'<div style="font-size:10.5px;color:var(--ink-600);font-weight:600;line-height:1.15;'
            f'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{l2}</div>'
            f'</div>'
        )
    st.markdown(
        f'<div style="display:grid;grid-template-columns:repeat({len(tiles)},minmax(0,1fr));'
        f'gap:6px;margin-bottom:var(--space-3);">{"".join(cells)}</div>',
        unsafe_allow_html=True,
    )


def render_count_cards(rows, columns: int = 3, total_label: str = None):
    """Compact label + count cards for simple summaries (section totals, month
    by location). Replaces small Excel-style tables that are read to spot the
    biggest and smallest, not to cross-reference."""
    if not rows:
        return
    biggest = max(v for _, v in rows) or 1
    cards = []
    for label, value in rows:
        share = value / biggest * 100
        cards.append(
            f'<div style="background:var(--surface-100);border-radius:var(--radius-md);'
            f'padding:var(--space-4);display:flex;flex-direction:column;gap:6px;">'
            f'<div style="font-size:11px;color:var(--ink-600);font-weight:700;white-space:nowrap;'
            f'overflow:hidden;text-overflow:ellipsis;">{label}</div>'
            f'<div style="font-size:18px;font-weight:800;color:var(--ink-900);">{value:,}</div>'
            # A proportion bar instead of a coloured cell: shows relative size
            # without putting text on a tinted background.
            f'<div style="height:4px;border-radius:999px;background:var(--surface-200);overflow:hidden;">'
            f'<div style="width:{share:.0f}%;height:100%;background:var(--brand-500);"></div></div>'
            f'</div>'
        )
    st.markdown(
        f'<div style="display:grid;grid-template-columns:repeat({columns},minmax(0,1fr));'
        f'gap:var(--space-3);">{"".join(cards)}</div>',
        unsafe_allow_html=True,
    )
    if total_label:
        st.caption(f"{total_label}: {sum(v for _, v in rows):,}")


def _tone_token(value, red_max, yellow_max) -> str:
    if value < red_max:
        return "--danger-700"
    if value <= yellow_max:
        return "--warning-700"
    return "--success-700"


def render_hero_stat(label: str, value, context: str, pct: float):
    """HeroStat — one per screen. The ring is a second reading of the same
    number, never a second metric."""
    pct = max(0.0, min(100.0, float(pct)))
    dash = 113.0
    offset = dash * (1 - pct / 100.0)
    st.markdown(f"""
    <div style="border-radius:var(--radius-lg);padding:14px 16px;
        background:linear-gradient(135deg,var(--brand-500),var(--brand-700));
        color:var(--on-brand);display:flex;align-items:center;gap:14px;
        margin-bottom:var(--space-3);">
      <svg viewBox="0 0 44 44" width="44" height="44" style="flex-shrink:0;">
        <circle cx="22" cy="22" r="18" fill="none" stroke="rgba(255,255,255,0.3)" stroke-width="5"/>
        <circle cx="22" cy="22" r="18" fill="none" stroke="#FFFFFF" stroke-width="5"
                stroke-linecap="round" stroke-dasharray="{dash:.0f}" stroke-dashoffset="{offset:.0f}"
                transform="rotate(-90 22 22)"/>
      </svg>
      <div style="display:flex;flex-direction:column;gap:3px;">
        <div style="font-size:11px;font-weight:700;opacity:0.92;letter-spacing:0.3px;">{label}</div>
        <div style="font-size:24px;font-weight:800;letter-spacing:-0.5px;line-height:1.15;">{value}</div>
        <div style="font-size:11px;font-weight:600;opacity:0.95;">{context}</div>
      </div>
    </div>
    """, unsafe_allow_html=True)


def render_colored_metric(label: str, value: int, red_max: int, yellow_max: int):
    """A st.metric look-alike whose background/text colour reflects thresholds
    (mirrors the M14 grand-total cell colouring in the source sheet)."""
    if value < red_max:
        bg, fg = CF_RED_BG, CF_RED_FONT
    elif value <= yellow_max:
        bg, fg = CF_YELLOW_BG, CF_YELLOW_FONT
    else:
        bg, fg = CF_GREEN_BG, CF_GREEN_FONT
    st.markdown(f"""
    <div style="background:{bg};color:{fg};border-radius:14px;padding:16px 14px;
        border:1px solid rgba(0,0,0,0.06);text-align:left;">
        <div style="font-size:.72rem;font-weight:600;text-transform:uppercase;letter-spacing:.4px;opacity:.85;">{label}</div>
        <div style="font-size:1.7rem;font-weight:800;letter-spacing:-.3px;">{value}</div>
    </div>
    """, unsafe_allow_html=True)


def render_glance_tiles(items):
    """Small tiles in ONE row (4-up even on a phone). items = [(label, value, coloured[, sub])],
    sub = a small note after the value (e.g. the forecast's rate);
    coloured tiles use the grand-total thresholds."""
    cells = []
    for it in items:
        label, value, coloured = it[:3]
        sub = it[3] if len(it) > 3 else ""
        bg, fg = "var(--surface-0, #fff)", "var(--ink-900, #14181d)"
        if coloured and isinstance(value, (int, float)):
            if value < GRAND_TOTAL_RED_MAX:
                bg, fg = CF_RED_BG, CF_RED_FONT
            elif value <= GRAND_TOTAL_YELLOW_MAX:
                bg, fg = CF_YELLOW_BG, CF_YELLOW_FONT
            else:
                bg, fg = CF_GREEN_BG, CF_GREEN_FONT
        v = f"{value:,}" if isinstance(value, int) else str(value)
        cells.append(f'<div style="background:{bg};color:{fg};border:1px solid rgba(0,0,0,.08);border-radius:12px;'
                     f'padding:7px 9px;min-width:0;">'
                     f'<div style="font-size:10px;font-weight:700;letter-spacing:.5px;text-transform:uppercase;'
                     f'opacity:.8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{label}</div>'
                     f'<div style="font-size:20px;font-weight:800;line-height:1.2;white-space:nowrap;">{v}</div>'
                     + (f'<div style="font-size:10.5px;font-weight:700;opacity:.75;white-space:nowrap;">{sub}</div>'
                        if sub else '') + '</div>')
    st.markdown(f'<div style="display:grid;grid-template-columns:repeat({len(items)},minmax(0,1fr));gap:6px;'
                f'margin:2px 0 4px;">{"".join(cells)}</div>', unsafe_allow_html=True)


# ── CSS – Fintech-Inspired Theme (single accent, segmented tabs) ────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

:root {
    /* ── TLIS Design System tokens ──────────────────────────────────────
       Names and values come from the design system, not from this file.
       Do not lighten --ink-600: at 8.2:1 it is the lightest grey the system
       permits for text, chosen with headroom because sun glare erodes
       perceived contrast well below what a meter reads indoors. */
    --brand-500: #0EA5A8;
    --brand-700: #0E6E7A;
    --brand-050: #E4F8FA;
    --surface-000: #FAFAFA;
    --surface-100: #FFFFFF;
    --surface-200: #ECEDEF;
    --ink-900: #14181F;
    --ink-600: #4B4F56;
    --hairline: #ECECEE;
    --success-700: #0C6633;
    --warning-700: #875200;
    --danger-700: #A93226;
    --on-brand: #FFFFFF;

    --radius-sm: 8px;
    --radius-md: 13px;
    --radius-lg: 18px;
    --radius-pill: 999px;

    --space-1: 4px;
    --space-2: 7px;
    --space-3: 8px;
    --space-4: 11px;
    --space-5: 14px;
    --space-6: 16px;

    /* Legacy aliases — older rules in this file still reference these.
       Kept pointing at tokens so nothing carries an off-system value. */
    --accent: var(--brand-500);
    --accent-dark: var(--brand-700);
    --ink: var(--ink-900);
    --ink-soft: var(--ink-600);
    --bg: var(--surface-000);
    --card-border: var(--hairline);
    --radius: var(--radius-md);
}

html, body, [class*="css"] { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
.stApp { background: var(--bg); color: var(--ink); }
#MainMenu, footer, header { visibility:hidden; }

.top-banner {
    background: var(--surface-100);
    border: 1px solid var(--card-border);
    border-radius: var(--radius-lg);
    padding: var(--space-5) 18px;
    display:flex; align-items:center; gap:12px;
    box-shadow: 0 1px 2px rgba(16,21,31,0.04);
}
.top-banner .t { font-size:1.15rem; font-weight:800; color:var(--ink); letter-spacing:-.2px; margin:0; }

/* Segmented-control style tabs, closer to Groww/Kite bottom-nav feel */
.stTabs [data-baseweb="tab-list"] {
    background:var(--surface-200); border-radius:var(--radius-md); padding:4px; gap:2px;
    overflow-x:auto; white-space:nowrap;
}
.stTabs [data-baseweb="tab"] {
    border-radius:9px !important; padding:9px 14px !important;
    font-size:.86rem !important; font-weight:600 !important;
    color:var(--ink-soft) !important;
    background:transparent !important; border:none !important;
}
.stTabs [aria-selected="true"] {
    background:var(--ink) !important;
    color:var(--on-brand) !important;
    box-shadow: 0 1px 3px rgba(16,21,31,0.15);
}

[data-testid="stMetric"] {
    background: var(--surface-100);
    border: 1px solid var(--card-border); border-radius:var(--radius-md);
    padding: var(--space-6) var(--space-5) !important;
    box-shadow: 0 1px 2px rgba(16,21,31,0.03);
}
[data-testid="stMetricLabel"] {
    color:var(--ink-soft) !important; font-size:.72rem !important; font-weight:600 !important;
    text-transform:uppercase; letter-spacing:.4px;
}
[data-testid="stMetricValue"] {
    font-size:1.7rem !important; font-weight:800 !important; color:var(--ink) !important; letter-spacing:-.3px;
}

.sec-hdr {
    font-size:1.02rem; font-weight:700; color:var(--ink);
    display:flex; align-items:center; gap:8px;
    margin: 1.6rem 0 .9rem;
}
/* The icon now occupies this slot — the old accent bar would double up. */
.sec-hdr svg, .sub-hdr svg { flex-shrink:0; }
.sub-hdr {
    font-size:.85rem; font-weight:700; color:var(--ink-600);
    text-transform:uppercase; letter-spacing:.4px;
    display:flex; align-items:center; gap:7px;
    margin: 1.1rem 0 .5rem;
}

.stButton>button {
    background:var(--surface-100) !important; color:var(--ink) !important;
    border:1px solid var(--card-border) !important; border-radius:10px !important;
    font-weight:600 !important; font-size:.92rem !important;
    padding:10px 18px !important; width:100% !important;
    transition:all .15s;
    box-shadow: 0 1px 2px rgba(16,21,31,0.02);
}
.stButton>button:hover { border-color:var(--accent) !important; color:var(--accent-dark) !important; }

button[data-testid="baseButton-primary"], .stButton>button[type="primary"] {
    /* brand-700, not brand-500: white button LABELS are ~15px, and white on
       brand-500 is only 3.01:1. brand-700 gives 5.95:1. */
    background:var(--brand-700) !important; color:var(--on-brand) !important; border-color:var(--brand-700) !important;
}
button[data-testid="baseButton-primary"]:hover, .stButton>button[type="primary"]:hover {
    background:var(--accent-dark) !important; border-color:var(--accent-dark) !important; color:#fff !important;
}

.stSelectbox>div>div, .stNumberInput>div>div>input,
.stTextInput>div>div>input, .stDateInput>div>div>input, .stMultiSelect>div>div {
    background:var(--surface-100) !important; border:1px solid var(--card-border) !important;
    border-radius:10px !important; color:var(--ink) !important; font-size:.9rem !important;
}

.stForm { background:var(--surface-100) !important; border:1px solid var(--card-border) !important;
    border-radius:14px !important; padding:18px !important; }


.warn-box {
    background:#FFF8E8; border:1px solid #F5D98B; border-radius:var(--radius-md);
    padding:var(--space-4) 15px; color:var(--warning-700); font-size:.85rem; margin-bottom:.8rem; font-weight:600;
}
.info-box {
    background:var(--surface-200); border:1px solid var(--card-border); border-radius:var(--radius-md);
    padding:11px 15px; color:var(--ink-soft); font-size:.85rem; margin-bottom:.8rem; font-weight:500;
}
/* Confirmations and carried-over messages fade away on their own after a
   delay, so a login or a save doesn't leave notices sitting on the page. The
   timing is pure CSS, so nothing has to rerun to clear them. */
.ok-box {
    background:#E9F7EF; border:1px solid #A9DFBF; border-radius:var(--radius-md);
    padding:var(--space-4) 15px; color:var(--success-700); font-size:.85rem; margin-bottom:.8rem; font-weight:600;
}
@keyframes tlisFadeOut {
    /* Fades and stops taking space, but is removed from flow with display
       rather than animating height — collapsing heights made the page look
       like it had emptied itself. */
    to { opacity:0; display:none; }
}
.flash-msg { animation: tlisFadeOut .6s ease forwards; }

.danger-box {
    background:#FEF2F2; border:1px solid #FCA5A5; border-radius:var(--radius-md);
    padding:var(--space-4) 15px; color:var(--danger-700); font-size:.85rem; margin-bottom:.8rem; font-weight:600;
}

.wa-btn {
    display:block; text-align:center; background:#25D366; color:#fff !important;
    padding:13px; border-radius:var(--radius-md); text-decoration:none; font-weight:700;
    font-size:1rem; letter-spacing:.2px;
    margin-top:1rem; transition: background 0.2s;
    box-shadow: 0 2px 6px rgba(37,211,102,0.25);
}
.wa-btn:hover { background:#1DA851; }

/* Shared card used for batch previews, technician/location rows, etc.
   (previously repeated as inline styles in five places). */
.item-card {
    background: var(--surface-100);
    border: 1px solid var(--card-border);
    border-radius: var(--radius-md);
    padding: var(--space-4) var(--space-5);
    margin-bottom: 6px;
}

/* Brand header logo */
.top-banner .logo { height:34px; width:auto; display:block; flex-shrink:0; }

/* Uniform table chrome */
[data-testid="stDataFrame"], .stDataFrame {
    border-radius: var(--radius);
    border: 1px solid var(--card-border);
    overflow: hidden;
}

/* Tighten Streamlit's default vertical rhythm — the app was accumulating a
   lot of dead vertical space between blocks, especially on mobile. */
.block-container { padding-top: 1.2rem !important; padding-bottom: 2rem !important; }
[data-testid="stVerticalBlock"] { gap: 0.55rem; }
hr { margin: 0.9rem 0 !important; }
[data-testid="stExpander"] { border-radius: var(--radius); border:1px solid var(--card-border); }

/* Compact Analytics uploader. Scoped by Streamlit's per-key class so the
   other upload boxes (Installs bulk upload, legacy uploads) keep full size. */
.st-key-analytics_uploader [data-testid="stFileUploaderDropzone"] {
    padding: 6px 10px !important;
    min-height: 0 !important;
}
.st-key-analytics_uploader [data-testid="stFileUploaderDropzoneInstructions"] { display: none !important; }
.st-key-analytics_uploader section { padding: 0 !important; }
.st-key-analytics_go button { font-weight: 800 !important; letter-spacing: .5px; }

/* Style-only blocks (CSS injected with st.markdown) take no space of their
   own but still add a flex gap each — hide them; their CSS still applies. */
[data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] [data-testid="stMarkdownContainer"] > style:only-child) { display: none !important; }

/* Touch screens (phones / tablets): a tap on a chart pins its tooltip and its
   toolbar (table · download · fullscreen), and they stay stuck over the page —
   over the tiles above — even after Refresh. Hover-less devices get neither;
   desktop keeps both. */
@media (hover: none) {
    #vg-tooltip-element, .vg-tooltip { display: none !important; }
    [data-testid="stElementContainer"]:has([data-testid="stVegaLiteChart"]) [data-testid="stElementToolbar"] {
        display: none !important; }
}

/* Rows that must stay one line on a phone (st.container(key="row_…")):
   Streamlit stacks columns below 640 px; these keep their ratios instead. */
[class*="st-key-row_"] [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 6px !important; }
[class*="st-key-row_"] [data-testid="stColumn"] { min-width: 0 !important; width: auto !important; }
[class*="st-key-row_"] .stButton>button, [class*="st-key-row_"] [data-testid="stPopover"] button {
    padding-left: 4px !important; padding-right: 4px !important; white-space: nowrap; }

/* ── Mobile ──────────────────────────────────────────────────────────── */
@media (max-width: 640px) {
    .block-container { padding-left: 0.7rem !important; padding-right: 0.7rem !important;
                       padding-top: 0.4rem !important; }
    /* 3- and 4-up metric rows get cramped on a phone — shrink the type so
       values stay readable instead of wrapping mid-number. */
    [data-testid="stMetricValue"] { font-size: 1.15rem !important; }
    [data-testid="stMetricLabel"] { font-size: .62rem !important; }
    [data-testid="stMetric"] { padding: 10px 8px !important; }
    .sec-hdr { font-size: .95rem; margin: 1.1rem 0 .6rem; }
    .top-banner { padding: 10px 12px; }
    .top-banner .t { font-size: 1rem; }
    .top-banner .logo { height: 28px; }
    .stTabs [data-baseweb="tab"] { padding: 8px 10px !important; font-size: .78rem !important; }
    .stButton>button { padding: 9px 12px !important; font-size: .88rem !important; }
}
</style>
""", unsafe_allow_html=True)


# ── Top banner & Refresh Button ───────────────────────────────────────────────
# Banner on the left, quick search on the right — the search sits ABOVE the
# tabs so it is reachable from every tab. This row renders on every run, so it
# never shifts the tabs (which would reset the selected tab).
with st.container(key="row_head"):
    head_l, head_search = st.columns([8, 1.1], vertical_alignment="center")
with head_l:
    st.markdown(f"""
<div class="top-banner">
  <img class="logo" src="data:image/png;base64,{LOGO_B64}" alt="TLIS" />
  <div>
    <p class="t">Smart Meter Tracker- Vijayawada</p>
  </div>
</div>
""", unsafe_allow_html=True)

# ── Notice area: ONE container, created on every run, above the tabs ─────────
# Streamlit identifies st.tabs by its position on the page. Anything drawn
# above the tabs on only SOME runs (a replayed "✅ saved" message, the map-sync
# warning, the double-count prompt) shifts the tabs down a slot, so Streamlit
# treats them as new tabs and resets to the first one — which is what bounced
# every Excel upload back to the Dashboard. A container that always exists
# occupies exactly one slot whether or not it has content, so everything
# conditional goes INSIDE it and the tabs never move.
_notice_area = st.container()
with _notice_area:
    replay_carried_messages()
    _fresh_file = st.session_state.pop("_ios_fresh", None)
    for _k in [k for k in st.session_state if str(k).startswith("_ios_file_") and k != _fresh_file]:
        del st.session_state[_k]

def html_frame(html: str, height: int = 0):
    """HTML with scripts, in a frame that can reach the app page (login memory,
    the iPhone share sheet). st.iframe where this Streamlit has it — the older
    st.components.v1.html is being retired — else the older call."""
    if hasattr(st, "iframe"):
        return st.iframe(html, height=max(int(height), 1))
    return st.components.v1.html(html, height=height)


# ── Authentication / PIN Protection (persists until the app/tab is closed, ──
# and now also survives a Streamlit Community Cloud app-sleep / session reset
# via a "remembered browser" token — see REMEMBER_TOKEN above) ─────────────
if "authenticated" not in st.session_state:
    st.session_state["authenticated"] = False

# 1) Same-run restore: the URL already carries a valid remember token
#    (set right after a previous login on this browser).
if (not SUPERVISOR_MODE and not st.session_state["authenticated"]
        and st.query_params.get("k") == REMEMBER_TOKEN):
    st.session_state["authenticated"] = True

# (The supervisor app has its own login, further down, once the Supervisors
# sheet can be read.)
if not SUPERVISOR_MODE and not st.session_state["authenticated"]:
    # 2) Cross-visit restore: check this browser's localStorage for a saved
    #    token and, if found, reload the page with it appended to the URL —
    #    covers a fresh app-sleep wake-up, a bookmarked/home-screen open, or
    #    any other visit that dropped the query param.
    html_frame("""
    <script>
    (function() {
        try {
            const params = new URLSearchParams(window.parent.location.search);
            if (!params.has('k')) {
                const saved = window.parent.localStorage.getItem('vja_remember_token');
                if (saved) {
                    params.set('k', saved);
                    window.parent.location.search = params.toString();
                }
            }
        } catch (e) {}
    })();
    </script>
    """, height=0)

    sec_hdr("lock", "Supervisor Login")
    with st.form("login_form"):
        # No instruction line here: messages shown just before a rerun are
        # replayed once afterwards, so it reappeared on the Dashboard after
        # every login.
        pin_entry = st.text_input("Enter PIN", type="password")
        login_btn = st.form_submit_button("Unlock Tracker", type="primary")
        if login_btn:
            if pin_entry == PIN_CODE:
                st.session_state["authenticated"] = True
                # Nothing from the login screen should follow you in.
                st.session_state.pop("_carry_messages", None)
                st.query_params["k"] = REMEMBER_TOKEN
                html_frame(f"""
                <script>
                try {{ window.parent.localStorage.setItem('vja_remember_token', '{REMEMBER_TOKEN}'); }} catch (e) {{}}
                </script>
                """, height=0)
                st.success("✅ Access granted.")
                st.rerun()
            else:
                st.error("❌ Incorrect PIN. Access Denied.")
    _splash.empty()
    st.stop()

# ── Cloud Crash Guard: Google Sheets Connection ──────────────────────────────
try:
    conn = st.connection("gsheets", type=GSheetsConnection)
except Exception as e:
    st.error("🛑 Database Connection Failed!")
    st.write(f"Error Details: `{e}`")
    st.info("💡 **Fix:** Ensure your `st.secrets` are properly configured and `st-gsheets-connection` is in requirements.txt")
    _splash.empty()
    st.stop()

# ── Helpers ───────────────────────────────────────────────────────────────────
_MISSING = "__worksheet_missing__"


def _is_missing_worksheet(err: Exception) -> bool:
    """A tab that doesn't exist in the Google Sheet. Retrying can never fix
    this, so it must not be retried."""
    text = f"{type(err).__name__} {err}".lower()
    return "worksheetnotfound" in text or "worksheet not found" in text or "unable to parse range" in text


def _is_rate_limited(err: Exception) -> bool:
    text = f"{type(err).__name__} {err}".lower()
    return "429" in text or "quota" in text or "rate_limit" in text or "rate limit" in text


@st.cache_resource
def _sheet_versions() -> dict:
    """Per-worksheet version counters, shared across every user session.

    Bumping ONE sheet's counter makes only that sheet's next read miss the
    cache. The previous approach cleared the entire cache on every write,
    which forced all 9 worksheets to be re-downloaded after saving any one of
    them — ~21 API calls per Analytics upload, so the third section file in a
    minute ran into Google's ~60 reads/min quota. cache_resource (not
    session_state) so a write by one supervisor refreshes it for all of them."""
    return {}


def _sheet_version(worksheet: str) -> int:
    return _sheet_versions().get(worksheet, 0)


def _bump_sheet_version(worksheet: str):
    v = _sheet_versions()
    v[worksheet] = v.get(worksheet, 0) + 1


@st.cache_data(ttl=READ_TTL, show_spinner=False)
def _read_worksheet_cached(worksheet: str, version: int):
    """Cached Sheets read. `version` is bumped by safe_update() so writes
    invalidate the cache immediately.

    NOTE: this parameter must NOT start with an underscore. st.cache_data
    deliberately leaves underscore-prefixed parameters out of the cache key,
    so a `_version` argument is silently ignored — bumping it did nothing and
    every save stayed invisible until the 90s TTL expired, which is why
    uploads and pushes needed repeated clicks to show up.

    A MISSING worksheet is returned as a sentinel rather than raised. That
    matters: st.cache_data never caches exceptions, so a raised "not found"
    was re-requested on every single rerun, five times over with backoff —
    which drained the Sheets read quota (~60/min/user) and then made
    unrelated reads like Locations fail with rate-limit errors. Returning a
    sentinel lets the miss be cached like any other result."""
    try:
        # ttl=0: the connection's internal cache is turned off so this wrapper
        # is the ONLY cache layer. Two layers meant a write could only be made
        # visible by wiping everything; one layer can be invalidated per sheet.
        df = conn.read(worksheet=worksheet, ttl=0)
    except Exception as e:
        if _is_missing_worksheet(e):
            return _MISSING
        raise
    return df.astype(str).fillna("") if not df.empty else pd.DataFrame()


def _rate_limit_cooloff_active() -> bool:
    """True while a rate limit is known to be in force. Without this, EVERY
    sheet in the run retries with 3s + 6s pauses, so one exhausted quota made
    a single page load sleep for over a minute. During the cool-off we fail
    fast instead, and spend no more quota trying."""
    return time.time() < st.session_state.get("_rate_limit_until", 0)


# ── One batched read for every worksheet ────────────────────────────────────
# Google counts a batch request — including all its sub-ranges — as ONE API
# request. Reading the app's worksheets one at a time cost ~2 calls each
# (~22 per refresh); fetching them together costs 1, which is what keeps the
# app clear of the 60-reads-per-minute-per-user quota that produced the
# "limit reached" messages. Falls back to per-sheet reads if anything about
# the batch call fails, so this can never be worse than before.
SHEET_TABS = ("Installations", "Inventory", "Technicians", "Locations", "Supervisors",
              "Settings", "UploadedInstallLog", "AnalyticsRaw",
              "Expenses", "Vehicles", "Liaisoning", "Returns", "Employees", "Roles", "Transfers")


@st.cache_resource(show_spinner=False)
def _spreadsheet_handle():
    """Opening the spreadsheet is itself an API call, so hold on to it."""
    return conn.client._open_spreadsheet()


def _values_to_df(values) -> pd.DataFrame:
    """Raw cell rows -> DataFrame, first row as the header. Short rows are
    padded: Sheets omits trailing empty cells, so rows arrive ragged."""
    if not values:
        return pd.DataFrame()
    header = [str(h).strip() for h in values[0]]
    width = len(header)
    rows = [(r + [""] * (width - len(r)))[:width] for r in values[1:]]
    return pd.DataFrame(rows, columns=header)


@st.cache_data(ttl=READ_TTL, show_spinner=False)
def _batch_read_sheets(worksheets: tuple, version: int) -> dict:
    """All worksheets in a single API call."""
    sh = _spreadsheet_handle()
    ranges = list(worksheets)
    missing = []
    for _ in range(len(ranges)):
        try:
            resp = sh.values_batch_get([f"'{w}'" for w in ranges])
            break
        except Exception as e:
            # A tab that doesn't exist fails the WHOLE batch ("Unable to parse
            # range: 'Expenses'"), so drop the named one and retry without it.
            m = _re.search(r"[Uu]nable to parse range:\s*'?([^'\"]+?)'?(?:!|\"|$)", str(e))
            name = m.group(1).strip().strip("'") if m else None
            if name and name in ranges:
                ranges.remove(name)
                missing.append(name)
                continue
            raise
    else:
        return {}

    out = {w: _MISSING for w in missing}
    for w, vr in zip(ranges, resp.get("valueRanges", [])):
        df = _values_to_df(vr.get("values", []))
        out[w] = df.astype(str).fillna("") if not df.empty else pd.DataFrame()
    return out


def _batch_version() -> int:
    """Any write to any sheet invalidates the batch, so saves stay instant."""
    return sum(_sheet_versions().values())


# st.cache_data hands back a fresh copy of the cached value on every call, and
# a page run asks for data ~40 times — each one unpacking every sheet again.
# Holding the result for the rest of the run, keyed on the data version so a
# save mid-run is still seen, unpacks it once. The script re-executes on every
# full run, so this starts empty each time.
_RUN_BATCH = {}
_RUN_MEMO = {}


def _batched(worksheet: str):
    """The worksheet from the batched read, or None to fall back."""
    if worksheet not in SHEET_TABS or st.session_state.get("_batch_read_off"):
        return None
    try:
        _v = _batch_version()
        data = _RUN_BATCH.get(_v)
        if data is None:
            data = _batch_read_sheets(SHEET_TABS, _v)
            _RUN_BATCH.clear()
            _RUN_BATCH[_v] = data
    except Exception:
        # Don't retry the batch for the rest of this session; per-sheet reads
        # still work, and retrying a broken batch every call would be costly.
        st.session_state["_batch_read_off"] = True
        return None
    return data.get(worksheet)


def _note_missing_sheet(worksheet: str) -> pd.DataFrame:
    """Say once per session that a tab doesn't exist; read it as empty."""
    missing = st.session_state.setdefault("_missing_sheets", set())
    if worksheet not in missing:
        missing.add(worksheet)
        st.toast(f"Sheet tab '{worksheet}' not found — create it in Google Sheets.", icon="⚠️")
    return pd.DataFrame()


# ── Location filter (supervisor app) ──────────────────────────────────────────
# Which column(s) put a row at a location. A row is kept when any of them is
# one of the logged-in supervisor's locations.
SCOPED_SHEETS = {
    "Installations": ("location",), "UploadedInstallLog": ("location",), "AnalyticsRaw": ("location",),
    "MapRecords": ("location",), "Inventory": ("location",), "Returns": ("location",),
    "MeterEntryData": ("section",),
    "Transfers": ("from_location", "to_location"), "Locations": ("location_name",),
}
# Admin-only sheets: read as empty in the supervisor app, whatever asks.
HIDDEN_SHEETS = {"Expenses", "Vehicles", "Liaisoning", "Employees", "Roles"}


def sup_scope():
    """The logged-in supervisor's locations, or None (admin app / not logged in).
    Held for THIS run only (set by the login check further down), so nothing
    is filtered before the login has been checked again on this run."""
    return _RUN_MEMO.get("_sup_scope") if SUPERVISOR_MODE else None


def in_sup_scope(name) -> bool:
    """Is this location one of the logged-in supervisor's? (Always True in the
    admin app.)"""
    scope = sup_scope()
    if scope is None:
        return True
    aliases = _RUN_MEMO.get("_scope_aliases") or {}
    return _scope_key(name, aliases) in {_scope_key(l, aliases) for l in scope}


def _scope_key(v, aliases: dict) -> str:
    """A location spelling's match key, after the Store tab's mappings
    ("R.R.NAGAR" mapped to "RR Nagar" matches the location RR Nagar)."""
    k = _loc_key(v)
    tgt = aliases.get(k)
    return _loc_key(tgt) if tgt else k


def _scoped(worksheet: str, df: pd.DataFrame) -> pd.DataFrame:
    """In the supervisor app, only the rows at the supervisor's locations. The
    filter sits in get_data itself, so no screen can show another location's
    rows by forgetting to filter. (Writes go through get_data_unscoped.)"""
    scope = sup_scope()
    if scope is None or df is None:
        return df
    if worksheet in HIDDEN_SHEETS or (worksheet == "HandoverUsers"):
        return pd.DataFrame(columns=df.columns)
    if _RUN_MEMO.get("_mh_all"):
        # Material Handover user: every site's installs, but no one's logins.
        return pd.DataFrame(columns=df.columns) if worksheet == "Supervisors" else df
    if worksheet == "Supervisors" and "supervisor_id" in df.columns:
        return df[df["supervisor_id"].astype(str).str.strip() == st.session_state.get("_sup_id", "")].copy()
    cols = [c for c in SCOPED_SHEETS.get(worksheet, ()) if c in df.columns]
    if worksheet not in SCOPED_SHEETS or df.empty:
        return df
    if not cols:
        return df.iloc[0:0].copy()
    aliases = _RUN_MEMO.get("_scope_aliases")
    if aliases is None:
        try:
            aliases = load_location_aliases()
        except Exception:
            aliases = {}
        _RUN_MEMO["_scope_aliases"] = aliases
    keys = {_scope_key(l, aliases) for l in scope}
    mask = pd.Series(False, index=df.index)
    for c in cols:
        vals = df[c].astype(str)
        uniq = {v: (_scope_key(v, aliases) in keys) for v in vals.unique()}
        mask |= vals.map(uniq).astype(bool)
    return df[mask].copy()


@contextlib.contextmanager
def full_data():
    """Inside this block every read sees all locations, even in the
    supervisor app — ONLY for working something out (a save, stock figures
    that must match the admin app), never for showing it."""
    prev = _RUN_MEMO.pop("_sup_scope", None)
    try:
        yield
    finally:
        if prev is not None:
            _RUN_MEMO["_sup_scope"] = prev


@contextlib.contextmanager
def store_save():
    """A Store save: built on all locations' rows (so the sheet is never
    rewritten with just one supervisor's), and allowed to write Inventory,
    Returns and Transfers in the supervisor app."""
    with full_data():
        _RUN_MEMO["_sup_write_ok"] = True
        try:
            yield
        finally:
            _RUN_MEMO.pop("_sup_write_ok", None)


def entry_stamp() -> dict:
    """Who is saving and when, for a Store entry."""
    return {"entered_by": current_user_name(), "entered_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M")}


def current_user_name() -> str:
    if SUPERVISOR_MODE:
        return str(st.session_state.get("_sup_name", "")) or "Supervisor"
    return "Admin"


def can_change_entry(row) -> bool:
    """Admin: any entry. A supervisor: only their own, on the day it was made."""
    if not SUPERVISOR_MODE:
        return True
    return (str(row.get("entered_by", "")).strip() == current_user_name()
            and str(row.get("entered_at", ""))[:10] == today_ist().isoformat())


def get_data_unscoped(worksheet: str) -> pd.DataFrame:
    """The whole sheet, fresh, even in the supervisor app — for the few saves a
    supervisor may make, so a save never rewrites the sheet with just their
    rows."""
    _bump_sheet_version(worksheet)
    return _get_data_raw(worksheet)


def get_data(worksheet: str, retries: int = 3) -> pd.DataFrame:
    return _scoped(worksheet, _get_data_raw(worksheet, retries))


def _get_data_raw(worksheet: str, retries: int = 3) -> pd.DataFrame:
    version = _sheet_version(worksheet)

    batched = _batched(worksheet)
    if batched is not None:
        if isinstance(batched, str) and batched == _MISSING:
            return _note_missing_sheet(worksheet)
        return batched.copy()

    if _rate_limit_cooloff_active():
        retries = 1
    for attempt in range(retries):
        try:
            result = _read_worksheet_cached(worksheet, version)
            if isinstance(result, str) and result == _MISSING:
                return _note_missing_sheet(worksheet)
            return result.copy()
        except Exception as e:
            if _is_rate_limited(e):
                st.session_state["_rate_limit_until"] = time.time() + 30
            if attempt < retries - 1:
                # Rate limits need a longer pause to let the quota window roll;
                # ordinary blips recover quickly. Capped well under the old
                # 15s so a bad moment doesn't freeze the app.
                time.sleep(3 * (attempt + 1) if _is_rate_limited(e) else 1)
            else:
                reason = "rate limit reached" if _is_rate_limited(e) else "connection drop"
                shown = st.session_state.setdefault("_read_errors", set())
                if worksheet not in shown:
                    shown.add(worksheet)
                    st.toast(f"📡 {reason.capitalize()} loading {worksheet} — tap Refresh in a moment.", icon="⚠️")
                return pd.DataFrame()


@st.cache_resource(show_spinner=False)
def _worksheet_handles() -> dict:
    return {}


def _worksheet(name: str):
    """Worksheet handle, kept for the session — fetching it costs an API call."""
    cache = _worksheet_handles()
    if name not in cache:
        cache[name] = _spreadsheet_handle().worksheet(name)
    return cache[name]


def append_rows(worksheet: str, rows, columns) -> bool:
    """Add rows to the end of a sheet, sending ONLY those rows.

    safe_update() rewrites the whole sheet, so adding one day's installs
    re-sent every row ever recorded — ~286,000 cells to add 100 installs, and
    growing every month. That is what made saving slow. Appending sends just
    the new rows. Returns False if anything goes wrong, so callers can fall
    back to the full rewrite."""
    if not rows:
        return True
    if not _write_allowed(worksheet):
        return False
    # Appending sends values only; a column the sheet's header doesn't have yet
    # (e.g. change_slip on an older sheet) would be written where nothing reads
    # it. Then return False, so the caller rewrites the sheet with its header.
    try:
        have = set(get_data(worksheet).columns)
    except Exception:
        have = set()
    if not have or any(c not in have for c in columns):
        return False
    try:
        values = [[("" if r.get(c) is None else str(r.get(c, ""))) for c in columns] for r in rows]
        _worksheet(worksheet).append_rows(values, value_input_option="USER_ENTERED")
        _bump_sheet_version(worksheet)
        return True
    except Exception:
        return False


# Sheets the supervisor app may write to, and only through the Store's own
# saves (which build on get_data_unscoped). Everything else is read-only there.
SUPERVISOR_WRITABLE = {"Inventory", "Returns", "Transfers",
                       "MeterEntryData",   # Meter Entry Export: their uploads and slip corrections
                       # Material Handover tab (handover users)
                       "OldMeterHandover", "OldMeterHandoverLines", "OldMeterBurnt", "OldMeterMRT", "OldMeterLog"}


def _write_allowed(worksheet: str) -> bool:
    if not SUPERVISOR_MODE:
        return True
    if worksheet in SUPERVISOR_WRITABLE and _RUN_MEMO.get("_sup_write_ok"):
        return True
    st.session_state.setdefault("_blocked_writes", []).append(worksheet)
    return False


def safe_update(worksheet: str, data: pd.DataFrame, retries: int = 3) -> bool:
    """Write to Sheets with retries so a dropped connection doesn't lose the entry.
    On repeated failure, the data the user entered is NOT cleared — they can just retry."""
    if not _write_allowed(worksheet):
        st.error("❌ This can't be changed from the supervisor app.")
        return False
    for attempt in range(retries):
        try:
            with st.spinner(f"💾 Saving to {worksheet}..."):
                # Empty cells stay empty: a new column (e.g. entered_by) is
                # blank on older rows, not the text "nan".
                conn.update(worksheet=worksheet, data=data.astype(object).where(pd.notna(data), "").astype(str)
                            .replace({"nan": "", "None": "", "NaT": ""}))
            # Invalidate ONLY this worksheet. With the connection's own cache
            # disabled (see _read_worksheet_cached) there is a single cache
            # layer, so this is sufficient — and the other 8 sheets stay
            # cached instead of all being re-downloaded after every save.
            _bump_sheet_version(worksheet)
            return True
        except Exception as e:
            if attempt < retries - 1:
                # A rate limit won't clear in a second; hammering it just
                # spends more of the quota that caused it.
                time.sleep(4 * (attempt + 1) if _is_rate_limited(e) else 1)
            else:
                if _is_rate_limited(e):
                    st.error("⚠️ Google Sheets limit reached. Your entries are safe — wait about a minute, then tap Save again.")
                else:
                    st.error(f"⚠️ Save failed after several attempts ({e}). Your entries are still in the form — please tap Save again once you have signal.")
                return False
    return False


def safe_int(val, default: int = 0) -> int:
    try:
        if val is None or (isinstance(val, float) and math.isnan(val)):
            return default
        return int(float(val))
    except Exception:
        return default


def to_number(series) -> pd.Series:
    """Numbers as Google Sheets returns them. Values are read as the sheet
    DISPLAYS them, so 1000 in a column formatted with separators arrives as
    "1,000" — which pd.to_numeric can't read and used to count as 0: an inward
    entry of 1,000 meters simply vanished from stock. Separators, spaces and a
    rupee sign are dropped first."""
    s_ = pd.Series(series)
    if not pd.api.types.is_numeric_dtype(s_):
        s_ = s_.astype(str).str.replace(r"[,\s₹]", "", regex=True)
    return pd.to_numeric(s_, errors="coerce").fillna(0)


def safe_numeric_col(df: pd.DataFrame, col: str) -> pd.Series:
    return to_number(df[col])


def has_col(df: pd.DataFrame, *cols) -> bool:
    return all(c in df.columns for c in cols)


# ── Excel parsing helpers (used by Installs bulk upload + Analytics upload) ─
def find_header_row(ws, required_headers, max_scan_rows: int = 20):
    """Scan the first N rows for a row containing all required header labels
    (case-insensitive, trimmed). Returns (row_index, {header_label: col_index})
    or (None, None) if not found. Works regardless of whether headers sit on
    row 1 (clean export) or a later row (raw MDM export with a title row)."""
    required_norm = [h.strip().lower() for h in required_headers]
    max_row = min(max_scan_rows, ws.max_row)
    for r in range(1, max_row + 1):
        row_vals = {}
        for c in range(1, ws.max_column + 1):
            v = ws.cell(row=r, column=c).value
            if v is not None and str(v).strip() != "":
                row_vals[str(v).strip().lower()] = c
        if all(h in row_vals for h in required_norm):
            col_map = {orig: row_vals[norm] for orig, norm in zip(required_headers, required_norm)}
            return r, col_map
    return None, None


def find_optional_cols(ws, header_row: int, optional_headers):
    """Given a known header row, look up a handful of extra (non-required)
    column labels on that same row. Returns {label: col_index} only for the
    ones actually present, so callers can treat missing ones as absent."""
    row_vals = {}
    for c in range(1, ws.max_column + 1):
        v = ws.cell(row=header_row, column=c).value
        if v is not None and str(v).strip() != "":
            row_vals[str(v).strip().lower()] = c
    return {h: row_vals[h.strip().lower()] for h in optional_headers if h.strip().lower() in row_vals}


# Extra per-record detail columns (present in the same MDM export) that feed
# the Map tab and the meter-number Search box on the Installs tab. All optional
# — files/uploads without them still work, just without these fields filled in.
DETAIL_FIELD_HEADERS = {
    "sno": "Consumer No",
    "old_meter_no": "Old Meter Serial Number",
    "new_meter_no": "New Meter Serial Number",
    "lat": "latitude",
    "long": "longitude",
    # Column DJ of the "Old to SM Consumer MI" export. Installers type the
    # change slip number here; only a plain number is kept (see change_slip_no).
    "change_slip": "Remarks",
    # "Is Check Meter" (column AA/AB of the MI export): Yes / No.
    "check_meter": "Is Check Meter",
    # For the Meter Entry Export (MeterUploader): captured with every upload so
    # the export never needs the MI file again.
    "sc_no": "SC No",
    "final_kwh": "Old Meter Final Reading kWh",
    "po_no": "Old Meter PO Number",
    "po_date": "Old Meter PO Date",
}

# Column headers required to parse a full installation record (bulk upload,
# legacy upload). Analytics-tab live tracking only strictly needs the first three.
INSTALL_BULK_REQUIRED_HEADERS = ["Installation Date", "Installation Time", "Installer LoginID", "Section", "New Meter Type"]
ANALYTICS_REQUIRED_HEADERS = ["Installation Date", "Installation Time", "Installer LoginID"]

# Only installer/login IDs with this prefix are ever processed or saved —
# applied consistently in the Installs bulk upload, the Legacy Data upload,
# and the Analytics upload, so no non-technician or test rows slip into any
# of the sheets via one path but not another.
INSTALLER_ID_PREFIX = "TL_"


def is_valid_installer_id(raw_installer) -> bool:
    if raw_installer is None:
        return False
    return str(raw_installer).strip().upper().startswith(INSTALLER_ID_PREFIX)


def normalize_coord_val(val):
    """Return a float lat/lon, or None if blank/zero/unparseable."""
    try:
        f = float(str(val).strip())
        if f == 0:
            return None
        return f
    except Exception:
        return None


def extract_detail_fields(ws, row: int, optional_map: dict) -> dict:
    """Pulls SNO / Old Meter No / New Meter No / lat / long for one data row,
    given an optional_map from find_optional_cols(ws, header_row, list(DETAIL_FIELD_HEADERS.values()))."""
    out = {}
    for key, header in DETAIL_FIELD_HEADERS.items():
        col = optional_map.get(header)
        if col is None:
            out[key] = ""
            continue
        val = ws.cell(row=row, column=col).value
        if key in ("lat", "long"):
            coord = normalize_coord_val(val)
            out[key] = coord if coord is not None else ""
        elif key == "change_slip":
            out[key] = change_slip_no(val)
        elif key == "check_meter":
            out[key] = check_meter_flag(val)
        elif key == "po_date" and isinstance(val, (datetime, date)):
            out[key] = (val.date() if isinstance(val, datetime) else val).isoformat()
        elif key == "sc_no":
            out[key] = me_svc(val)
        elif key == "final_kwh" and isinstance(val, float):
            out[key] = f"{val:g}"
        else:
            out[key] = str(val).strip() if val is not None else ""
    return out


def parse_install_rows(ws, header_row: int, col_map: dict, extra_map: dict, blank_location: str = "Unspecified"):
    """Install records from an MDM export sheet, one per row with a TL_ login,
    a date and a time. `col_map` holds the required columns (find_header_row),
    `extra_map` the optional ones (find_optional_cols) — Section and New Meter
    Type are read from whichever has them. Shared by every upload (Installs
    bulk and legacy, Map legacy, Analytics, Undo) so they can't drift apart.
    Returns (records, rows skipped for a non-TL_ login)."""
    login_col = col_map["Installer LoginID"]
    date_col, time_col = col_map["Installation Date"], col_map["Installation Time"]
    sec_col = col_map.get("Section") or extra_map.get("Section")
    type_col = col_map.get("New Meter Type") or extra_map.get("New Meter Type")
    records, skipped_non_tl = [], 0
    for r in range(header_row + 1, ws.max_row + 1):
        raw_installer = ws.cell(row=r, column=login_col).value
        if raw_installer is None or str(raw_installer).strip() == "":
            continue
        if not is_valid_installer_id(raw_installer):
            skipped_non_tl += 1
            continue
        d = normalize_date_val(ws.cell(row=r, column=date_col).value)
        t = normalize_time_val(ws.cell(row=r, column=time_col).value)
        if d is None or t is None:
            continue
        section = ws.cell(row=r, column=sec_col).value if sec_col else None
        mtype = ws.cell(row=r, column=type_col).value if type_col else None
        rec = {
            "date": d, "time": t, "installer_id": str(raw_installer).strip(),
            "location": str(section).strip() if section else blank_location,
            "meter_type": str(mtype).strip() if mtype else "",
        }
        rec.update(extract_detail_fields(ws, r, extra_map))
        records.append(rec)
    return records, skipped_non_tl


def check_meter_flag(v) -> str:
    """"Yes" / "No" from the MI file's "Is Check Meter" cell; "" when blank."""
    s = "" if v is None else str(v).strip().upper()
    if not s or s in ("NAN", "NONE"):
        return ""
    return "Yes" if s in ("YES", "Y", "TRUE", "1", "1.0") else "No"


def is_check_meter(v) -> bool:
    return check_meter_flag(v) == "Yes"


def change_slip_no(remark) -> str:
    """The change slip number from an MI file's Remarks cell (column DJ): the
    number only. Blank when the cell holds any text ("NO", "NO8") or nothing."""
    s = "" if remark is None else str(remark).strip()
    if s.endswith(".0"):
        s = s[:-2]
    return s if s.isdigit() else ""


def fill_slip_gaps(slips):
    """Fill missing change slips from the installer's own series. `slips` is one
    installer's slips in installation order ("" where none was entered).

    A run of blanks is filled only when the slips either side leave exactly
    room for it: 448089, "", 448091 -> 448090; 448089, "", "", 448092 ->
    448090, 448091. Anything else — a jump (a new slip book, a skipped or
    spoilt slip), a slip under SLIP_MIN_DIGITS digits, a different length —
    is left blank. Returns (slips, filled flags)."""
    out, filled = list(slips), [False] * len(slips)
    n = len(out)
    i = 0
    while i < n:
        if out[i]:
            i += 1
            continue
        j = i
        while j < n and not out[j]:
            j += 1
        # blanks are out[i:j]; neighbours out[i-1] and out[j]
        if i > 0 and j < n:
            a, b = out[i - 1], out[j]
            if (len(a) == len(b) >= SLIP_MIN_DIGITS and a.isdigit() and b.isdigit()
                    and int(b) - int(a) == (j - i) + 1):
                for k in range(i, j):
                    out[k] = str(int(a) + (k - i) + 1).zfill(len(a))
                    filled[k] = True
        i = j
    return out, filled


def clean_id_value(v) -> str:
    """Strip the trailing ".0" Google Sheets adds to numeric cells, so meter and
    consumer numbers read as 643612600001 rather than 643612600001.0. Also
    expands scientific notation, which Sheets uses for long numbers."""
    s = str(v).strip()
    if not s or s.lower() in ("nan", "none"):
        return ""
    if "e" in s.lower():
        try:
            return f"{int(float(s)):d}"
        except Exception:
            return s
    if s.endswith(".0"):
        s = s[:-2]
    return s


# ── Meter type -> phase ──────────────────────────────────────────────────────
# Previously each record was tested with two INDEPENDENT checks — "contains
# 1?" and "contains 3?". MDM meter-type text often carries a current rating
# ("1PH 5-30A", "3PH 10-60A"), which contains both digits, so one install was
# counted as 1PH AND 3PH: the Dashboard (which adds qty_1ph + qty_3ph) came out
# higher than Analytics (which counts rows), and 1PH billing was inflated.
# This reads the PHASE token only and returns exactly one answer per install.
_PH_3 = _re.compile(r"(?<![0-9])3\s*[-_ ]?\s*(?:PH|PHASE|P\b|Ø)|\bTHREE[\s_-]*PHASE\b|\bTHREE\b|\bLTCT\b|\bPOLY[\s_-]*PHASE\b")
_PH_1 = _re.compile(r"(?<![0-9])1\s*[-_ ]?\s*(?:PH|PHASE|P\b|Ø)|\bSINGLE[\s_-]*PHASE\b|\bSINGLE\b")


def classify_meter_type(meter_type) -> str:
    """Return '1PH', '3PH', or '' (unclassified). Never both."""
    s = str(meter_type or "").strip().upper()
    if not s or s in ("NAN", "NONE"):
        return ""
    if s in ("1", "1.0"):
        return "1PH"
    if s in ("3", "3.0"):
        return "3PH"
    has3, has1 = bool(_PH_3.search(s)), bool(_PH_1.search(s))
    if has3 and not has1:
        return "3PH"
    if has1 and not has3:
        return "1PH"
    if has3 and has1:
        # Both phase words present — take whichever phase token comes first.
        return "3PH" if _PH_3.search(s).start() < _PH_1.search(s).start() else "1PH"
    return ""


def extract_section_code(sno) -> str:
    """The 6th & 7th digit (1-indexed, from the left) of a 13-digit Consumer
    No / SNO is its section code, e.g. 6436126250971 -> '26'.

    Deliberately tolerant about how the SNO arrives: Google Sheets hands back
    numeric cells as '6436126250971.0', sometimes in scientific notation
    ('6.436126250971E+12'), and pasted values can carry a leading apostrophe
    or stray spaces. All of those are the same real service number, so strip
    down to digits first rather than rejecting them as unparseable."""
    s = str(sno).strip()
    if not s:
        return "Unclassified"

    # Scientific notation (e.g. 6.436126250971E+12) -> expand to a plain integer.
    if "e" in s.lower():
        try:
            s = f"{int(float(s)):d}"
        except Exception:
            return "Unclassified"

    # Drop a trailing float ".0" that Sheets/pandas adds to whole numbers.
    if s.endswith(".0"):
        s = s[:-2]

    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) < 7:
        return "Unclassified"
    return digits[5:7]


def clean_id_columns(df: pd.DataFrame, cols=("SNO", "Old Meter No", "New Meter No")) -> pd.DataFrame:
    """clean_id_value() on whichever of these display columns the frame has."""
    for c in cols:
        if c in df.columns:
            df[c] = df[c].apply(clean_id_value)
    return df


def section_codes(series: pd.Series) -> pd.Series:
    """extract_section_code() for a whole column at once, giving exactly the
    same answer for every value. The per-value version ran character by
    character over every Consumer No on each page load (43,000 calls on five
    months of data). Values in scientific notation, or that merely contain an
    "e", are rare and still go through the original function."""
    s = series.astype(str).str.strip()
    out = pd.Series("Unclassified", index=series.index, dtype=object)
    odd = s.str.lower().str.contains("e", regex=False)
    if odd.any():
        out[odd] = series[odd].map(extract_section_code)
    plain = s[~odd].str.replace(r"\.0$", "", regex=True)
    digits = plain.str.replace(r"\D", "", regex=True)
    ok = digits.str.len() >= 7
    out.loc[ok[ok].index] = digits[ok].str[5:7]
    return out


def map_unique(series: pd.Series, fn) -> pd.Series:
    """fn applied once per distinct value, not once per row. Same result as
    series.apply(fn) for any fn; much faster on columns with few distinct
    values, such as meter type."""
    codes, uniques = pd.factorize(series, use_na_sentinel=True)
    table = [fn(u) for u in uniques] + [fn(float("nan"))]    # last slot: missing values (code -1)
    return pd.Series(pd.Series(table, dtype=object).to_numpy()[codes], index=series.index)


def meter_phases(series: pd.Series) -> pd.Series:
    """classify_meter_type() for a whole column."""
    return map_unique(series, classify_meter_type)


REPORT_MAX_MAP_SNIPPETS = 6  # keeps the report to one page — extra sections get a text note instead


def build_weekly_report_pdf(date_start, date_end, section_filter=None, meter_type_filter: str = "All",
                            location_filter=None):
    """Builds a single-page PDF for sharing with the customer: install
    quantities by date and section code, plus a small real-basemap snippet
    per section code showing where those installs are.

    Two levels of "section" exist and they are not the same thing:
      * Section (Location) — the named area on the record, e.g. CHITTINAGAR
      * Section code       — the 2-digit code parsed from the Consumer No/SNO,
                             several of which sit under one Location
    location_filter narrows by the former, section_filter by the latter.

    Pulls only from UploadedInstallLog — the same ledger the Dashboard/
    Installations totals are built from — so the numbers here always match
    the official install counts, never Map-only legacy data. Returns
    (pdf_bytes, error_message); pdf_bytes is None if error_message is set."""
    df = get_data("UploadedInstallLog")
    if df.empty or not has_col(df, "date", "sno", "meter_type"):
        return None, "No install data available yet."

    df = df.copy()
    df["_date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    df = df[(df["_date"] >= date_start) & (df["_date"] <= date_end)]
    if meter_type_filter != "All":
        # Classify rather than exact-match: real values carry ratings
        # ("1PH 5-30A") and would never equal the plain "1 PH" label.
        want = "1PH" if "1" in meter_type_filter else "3PH"
        df = df[meter_phases(df["meter_type"]) == want]
    if location_filter and "location" in df.columns:
        df = df[df["location"].astype(str).str.strip().isin(location_filter)]
    df["section_code"] = section_codes(df["sno"])
    if section_filter:
        df = df[df["section_code"].isin(section_filter)]

    if df.empty:
        return None, "No records match the selected filters."

    # Section name = the Location on the record; section code = the 2-digit
    # code parsed out of the SNO under that location. Map each code to the
    # location name(s) it appears under, for the report legend.
    code_to_location = {}
    if "location" in df.columns:
        for code, grp in df.groupby("section_code"):
            names = sorted({str(x).strip() for x in grp["location"] if str(x).strip() and str(x).strip() != "Unspecified"})
            if names:
                code_to_location[code] = " / ".join(names[:2]) + ("..." if len(names) > 2 else "")

    # Quantity table: dates (rows) x section codes (columns)
    pivot = df.groupby(["_date", "section_code"]).size().unstack(fill_value=0)
    pivot = pivot.sort_index()
    present_codes = list(pivot.columns)
    section_codes_sorted = sorted([s for s in present_codes if s != "Unclassified"]) + (["Unclassified"] if "Unclassified" in present_codes else [])
    pivot = pivot[section_codes_sorted]
    # 1PH / 3PH breakup: a column each per date, and a row each per section code.
    df["_phase"] = meter_phases(df["meter_type"])
    _ph = df.groupby(["_date", "_phase"]).size().unstack(fill_value=0)
    pivot["1PH"] = _ph.get("1PH", 0).reindex(pivot.index, fill_value=0) if "1PH" in _ph else 0
    pivot["3PH"] = _ph.get("3PH", 0).reindex(pivot.index, fill_value=0) if "3PH" in _ph else 0
    pivot["Total"] = pivot[section_codes_sorted].sum(axis=1)
    total_row = pivot.sum(axis=0)
    total_row.name = "TOTAL"
    phase_rows = []
    for ph in ("1PH", "3PH"):
        sub = df[df["_phase"] == ph]
        r_ = sub.groupby("section_code").size().reindex(section_codes_sorted, fill_value=0)
        r_["1PH"] = len(sub) if ph == "1PH" else 0
        r_["3PH"] = len(sub) if ph == "3PH" else 0
        r_["Total"] = len(sub)
        r_.name = f"TOTAL {ph}"
        phase_rows.append(r_)
    pivot_display = pd.concat([pivot, pd.DataFrame([total_row] + phase_rows)])

    # Map snippet per section code, using only records with valid lat/long.
    df["_lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["_long"] = pd.to_numeric(df["long"], errors="coerce")
    section_qty = df["section_code"].value_counts()
    snippets = []  # (section_code, qty, png_bytes_or_None)
    for sec in sorted(section_codes_sorted, key=lambda s: section_qty.get(s, 0), reverse=True):
        sub = df[(df["section_code"] == sec) & df["_lat"].notna() & df["_long"].notna() & (df["_lat"] != 0) & (df["_long"] != 0)]
        qty = int(section_qty.get(sec, 0))
        png = None
        if not sub.empty:
            try:
                loc_name = code_to_location.get(sec, "")
                # Frame each snippet on its group of installs; a stray pin
                # would otherwise shrink the whole section into one corner.
                _la, _lo = sub["_lat"].tolist(), sub["_long"].tolist()
                _stray = split_stray_pins(_la, _lo)
                _la = [v for v, s in zip(_la, _stray) if not s] or _la
                _lo = [v for v, s in zip(_lo, _stray) if not s] or _lo
                png = build_basemap_snapshot_png(_la, _lo, title=f"{sec} - {loc_name}" if loc_name else f"Section {sec}")
            except Exception:
                png = None
        snippets.append((sec, qty, png))

    shown_snippets = [s for s in snippets if s[2] is not None][:REPORT_MAX_MAP_SNIPPETS]
    omitted_count = len([s for s in snippets if s[2] is not None]) - len(shown_snippets)
    no_geo_sections = [s[0] for s in snippets if s[2] is None]

    # ── Build the PDF ────────────────────────────────────────────────────
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    pdf.set_margins(12, 12, 12)

    # Letterhead: logo left, title + meta to its right.
    header_top = pdf.get_y()
    text_x = pdf.l_margin
    try:
        logo_h = 13.0
        logo_img = Image.open(io.BytesIO(_logo_print_bytes()))
        logo_w = logo_h * (logo_img.width / logo_img.height)
        pdf.image(io.BytesIO(_logo_print_bytes()), x=pdf.l_margin, y=header_top, h=logo_h)
        text_x = pdf.l_margin + logo_w + 5
    except Exception:
        pass  # logo is decoration — never block the report over it

    pdf.set_xy(text_x, header_top)
    pdf.set_font("Helvetica", "B", 17)
    pdf.set_text_color(16, 21, 31)
    pdf.cell(0, 8, "Installation Report", ln=1)

    pdf.set_x(text_x)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(0, 138, 150)
    pdf.cell(0, 5, COMPANY_NAME, ln=1)

    pdf.set_y(max(pdf.get_y(), header_top + 14) + 1)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(100, 105, 115)
    loc_desc = "All Sections" if not location_filter else ", ".join(location_filter)
    code_desc = "All Codes" if not section_filter else ", ".join(section_filter)
    pdf.cell(0, 6, f"Period: {date_start.isoformat()} to {date_end.isoformat()}   |   Meter Type: {meter_type_filter}", ln=1)
    pdf.cell(0, 5, f"Section: {loc_desc}   |   Section Codes: {code_desc}", ln=1)
    pdf.cell(0, 5, f"Generated: {today_ist().isoformat()}", ln=1)
    pdf.ln(2)
    # Brand rule under the letterhead.
    pdf.set_draw_color(0, 180, 192)
    pdf.set_line_width(0.6)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.set_line_width(0.2)
    pdf.set_draw_color(0, 0, 0)
    pdf.ln(3)

    # -- Quantity table --
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(16, 21, 31)
    pdf.cell(0, 6, "Installation Quantities By Date & Section Code", ln=1)
    avail_w = pdf.w - pdf.l_margin - pdf.r_margin
    row_h = 6.5

    # The Date column needs a fixed width ("2026-09-06" won't fit in an even
    # split once there are several sections); the rest share what's left.
    date_col_w = 24.0
    n_code_cols = len(section_codes_sorted) + 3  # + 1PH, 3PH, Total
    code_col_w = max(11.0, (avail_w - date_col_w) / n_code_cols)
    # If many sections push the table past the page, scale everything down
    # rather than letting cells clip their text.
    table_w = date_col_w + code_col_w * n_code_cols
    if table_w > avail_w:
        scale = avail_w / table_w
        date_col_w *= scale
        code_col_w *= scale
    # Font small enough that the widest value still fits its cell.
    body_font = 9 if code_col_w >= 14 else (8 if code_col_w >= 12 else 7)

    def _fit(txt, width, size):
        """Trim a label so it can't overflow (and visibly clip) its cell."""
        txt = str(txt)
        pdf.set_font_size(size)
        while txt and pdf.get_string_width(txt) > width - 1.5:
            txt = txt[:-1]
        return txt

    pdf.set_font("Helvetica", "B", body_font)
    pdf.set_fill_color(16, 21, 31)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(date_col_w, row_h, _fit("Date", date_col_w, body_font), border=1, align="C", fill=True)
    for label in section_codes_sorted + ["1PH", "3PH", "Total"]:
        pdf.cell(code_col_w, row_h, _fit(label, code_col_w, body_font), border=1, align="C", fill=True)
    pdf.ln(row_h)

    for i, (idx, row) in enumerate(pivot_display.iterrows()):
        is_total = str(idx).startswith("TOTAL")
        pdf.set_font("Helvetica", "B" if is_total else "", body_font)
        if idx == "TOTAL":
            pdf.set_fill_color(230, 247, 240)
        elif is_total:
            pdf.set_fill_color(242, 250, 247)
        else:
            pdf.set_fill_color(*((255, 255, 255) if i % 2 == 0 else (246, 247, 249)))
        pdf.set_text_color(16, 21, 31)
        label = str(idx)
        pdf.cell(date_col_w, row_h, _fit(label, date_col_w, body_font), border=1, align="C", fill=True)
        for sec in section_codes_sorted + ["1PH", "3PH"]:
            pdf.cell(code_col_w, row_h, str(int(row[sec])), border=1, align="C", fill=True)
        pdf.cell(code_col_w, row_h, str(int(row["Total"])), border=1, align="C", fill=True)
        pdf.ln(row_h)

    pdf.ln(2)

    # Section code -> Section name (Location) legend, so the customer can read
    # the coded columns above.
    if code_to_location:
        legend = "   ".join(f"{code} = {name}" for code, name in code_to_location.items() if code in section_codes_sorted)
        if legend:
            pdf.set_font("Helvetica", "", 7.5)
            pdf.set_text_color(100, 105, 115)
            pdf.multi_cell(avail_w, 4, f"Section codes:  {legend}")
            pdf.ln(1)

    # -- Map snippets grid (fits remaining space on this one page) --
    if shown_snippets:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 6, "Install Locations By Section Code", ln=1)

        n_images = len(shown_snippets)
        n_cols_grid = min(3, n_images)
        n_rows_grid = math.ceil(n_images / n_cols_grid)
        gap = 4
        thumb_w = (avail_w - gap * (n_cols_grid - 1)) / n_cols_grid
        remaining_h = pdf.h - pdf.get_y() - pdf.b_margin - 12  # leave room for a footer note
        caption_h = 5
        thumb_h = max(28, min(45, remaining_h / n_rows_grid - caption_h))

        start_x, start_y = pdf.get_x(), pdf.get_y()
        for i, (sec, qty, png) in enumerate(shown_snippets):
            col, row = i % n_cols_grid, i // n_cols_grid
            x = start_x + col * (thumb_w + gap)
            y = start_y + row * (thumb_h + caption_h + gap)
            try:
                pdf.image(io.BytesIO(png), x=x, y=y, w=thumb_w, h=thumb_h)
            except Exception:
                pdf.set_xy(x, y)
                pdf.set_font("Helvetica", "", 8)
                pdf.multi_cell(thumb_w, 5, f"(Section {sec} map unavailable)", border=1)
            pdf.set_xy(x, y + thumb_h + 0.5)
            pdf.set_font("Helvetica", "B", 8)
            pdf.set_text_color(16, 21, 31)
            cap_loc = code_to_location.get(sec, "")
            cap = f"{sec} - {cap_loc} ({qty})" if cap_loc else f"Section {sec} - {qty} installs"
            pdf.set_font_size(8)
            while cap and pdf.get_string_width(cap) > thumb_w - 1 and len(cap) > 10:
                cap = cap[:-1]
            pdf.cell(thumb_w, caption_h, cap, align="C")
        pdf.set_y(start_y + n_rows_grid * (thumb_h + caption_h + gap))

    notes = []
    if omitted_count:
        notes.append(f"+{omitted_count} more section(s) with location data not shown here (see the Map tab for the full picture).")
    if no_geo_sections:
        notes.append(f"No location data on file yet for section(s): {', '.join(no_geo_sections)}.")
    if notes:
        pdf.set_font("Helvetica", "I", 8)
        pdf.set_text_color(120, 125, 135)
        for n in notes:
            pdf.multi_cell(0, 4, n)

    def _draw_footer():
        """Footer rule + company line, pinned to the bottom of the current page."""
        y = pdf.h - pdf.b_margin - 6
        pdf.set_draw_color(220, 224, 230)
        pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
        pdf.set_xy(pdf.l_margin, y + 1)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.set_text_color(140, 145, 155)
        pdf.cell(0, 4, f"{COMPANY_NAME}  |  Generated by Meter Tracker", align="C")

    # ── Installed consumer service numbers ────────────────────────────────
    # Laid out in side-by-side column blocks so a long list stays compact:
    # three blocks per page fits roughly 3x the rows of a single full-width
    # table, which matters when a week can run to hundreds of installs.
    # Grouped by installer (each installer's installs together, in date and
    # time order), not mixed in the order they happened.
    df["_inst"] = df["installer_id"].astype(str).str.strip() if "installer_id" in df.columns else ""
    # Each installer's installs together, earliest first (date, then time).
    listing = df.sort_values(["_inst", "_date"] + (["time"] if "time" in df.columns else []),
                             key=lambda c: c.str.upper() if c.name == "_inst" else c)
    records = [
        (clean_id_value(r.get("sno", "")), str(r.get("installer_id", "")).strip(),
         change_slip_no(r.get("change_slip", "")))
        for _, r in listing.iterrows()
    ]
    records = [rec for rec in records if rec[0]]
    # A missing slip between two that leave exactly room for it is filled from
    # the installer's series (see fill_slip_gaps); shown in grey, and counted
    # in a note under the list.
    slip_filled = [False] * len(records)
    start = 0
    while start < len(records):
        end = start
        while end < len(records) and records[end][1] == records[start][1]:
            end += 1
        new, flags = fill_slip_gaps([r[2] for r in records[start:end]])
        for k in range(start, end):
            records[k] = (records[k][0], records[k][1], new[k - start])
            slip_filled[k] = flags[k - start]
        start = end

    if records:
        N_BLOCKS = 3
        blk_gap = 4.0
        blk_w = (avail_w - blk_gap * (N_BLOCKS - 1)) / N_BLOCKS
        w_sl, w_sno, w_inst = blk_w * 0.09, blk_w * 0.33, blk_w * 0.27
        w_slip = blk_w - w_sl - w_sno - w_inst
        lh = 4.2          # line height
        font_sz = 6.0

        def _list_header(x, y):
            pdf.set_xy(x, y)
            pdf.set_font("Helvetica", "B", font_sz)
            pdf.set_fill_color(16, 21, 31)
            pdf.set_text_color(255, 255, 255)
            pdf.cell(w_sl, lh, "#", border=1, align="C", fill=True)
            pdf.cell(w_sno, lh, "Consumer No", border=1, align="C", fill=True)
            pdf.cell(w_inst, lh, "Installer", border=1, align="C", fill=True)
            pdf.cell(w_slip, lh, "Change Slip No", border=1, align="C", fill=True)

        def _start_list_page(first=False):
            if not first:
                _draw_footer()
                pdf.add_page()
            pdf.set_xy(pdf.l_margin, pdf.get_y())
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_text_color(16, 21, 31)
            pdf.cell(0, 6, "Installed Consumer Service Numbers", ln=1)
            return pdf.get_y()

        # Continue on the current page if there's meaningful room, else start fresh.
        room = pdf.h - pdf.b_margin - 10 - pdf.get_y()
        if room < 40:
            top_y = _start_list_page(first=False)
        else:
            pdf.ln(2)
            top_y = _start_list_page(first=True)

        def _rows_that_fit(y):
            """Recomputed per page: page 1 shares space with the table and maps,
            later pages have the full height, so a fixed count would waste most
            of every continuation page."""
            # 18 mm kept clear at the bottom for the total, the note and the footer.
            return max(1, int((pdf.h - pdf.b_margin - 18 - y - lh) // lh))

        rows_per_block = _rows_that_fit(top_y)
        per_page = rows_per_block * N_BLOCKS

        idx = 0
        while idx < len(records):
            page_slice = records[idx:idx + per_page]
            for b in range(N_BLOCKS):
                chunk = page_slice[b * rows_per_block:(b + 1) * rows_per_block]
                if not chunk:
                    break
                x = pdf.l_margin + b * (blk_w + blk_gap)
                _list_header(x, top_y)
                y = top_y + lh
                for j, (sno, inst, slip) in enumerate(chunk):
                    was_filled = slip_filled[idx + b * rows_per_block + j]
                    serial = idx + b * rows_per_block + j + 1
                    pdf.set_xy(x, y)
                    pdf.set_font("Helvetica", "", font_sz)
                    pdf.set_fill_color(*((255, 255, 255) if j % 2 == 0 else (246, 247, 249)))
                    pdf.set_text_color(16, 21, 31)
                    pdf.cell(w_sl, lh, str(serial), border=1, align="C", fill=True)
                    pdf.cell(w_sno, lh, sno, border=1, align="C", fill=True)
                    pdf.cell(w_inst, lh, inst, border=1, align="C", fill=True)
                    if was_filled:
                        pdf.set_text_color(120, 125, 135)
                    pdf.cell(w_slip, lh, slip, border=1, align="C", fill=True)
                    y += lh
            idx += per_page
            if idx < len(records):
                top_y = _start_list_page(first=False)
                rows_per_block = _rows_that_fit(top_y)
                per_page = rows_per_block * N_BLOCKS

        pdf.set_y(pdf.h - pdf.b_margin - 16.5)
        pdf.set_font("Helvetica", "I", 7.5)
        pdf.set_text_color(120, 125, 135)
        pdf.cell(0, 4, f"Total: {len(records)} consumer service number(s) for the selected period and filters.", ln=1)
        if any(slip_filled):
            pdf.cell(0, 4, f"Change slip numbers in grey ({sum(slip_filled)}) were not entered; they are filled in "
                           "from the installer's own slip series.", ln=1)

    _draw_footer()
    return bytes(pdf.output()), None


def normalize_date_val(val):
    """Return an ISO date string (YYYY-MM-DD) or None."""
    if val is None:
        return None
    try:
        if isinstance(val, datetime):
            return val.date().isoformat()
        if isinstance(val, date):
            return val.isoformat()
        s = str(val).strip()
        if not s:
            return None
        parsed = pd.to_datetime(s, errors="coerce")
        if pd.isna(parsed):
            return None
        return parsed.date().isoformat()
    except Exception:
        return None


def normalize_time_val(val):
    """Return a zero-padded HH:MM:SS string or None."""
    if val is None:
        return None
    try:
        if isinstance(val, datetime):
            return val.strftime("%H:%M:%S")
        if isinstance(val, dtime):
            return val.strftime("%H:%M:%S")
        s = str(val).strip()
        if not s:
            return None
        parsed = pd.to_datetime(s, errors="coerce")
        if pd.isna(parsed):
            return None
        return parsed.strftime("%H:%M:%S")
    except Exception:
        return None


class _Cell:
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value


class _SheetGrid:
    """In-memory stand-in for an openpyxl worksheet exposing just the
    .cell(row=, column=).value and .max_row / .max_column the parsers use.

    openpyxl's read-only mode loads far faster, but random cell access in that
    mode rescans the file on every call — worse than a normal load. Streaming
    the rows once into memory gets the fast load AND fast random access, with
    no change needed at any of the call sites."""

    def __init__(self, rows):
        self._rows = rows
        self.max_row = len(rows)
        self.max_column = max((len(r) for r in rows), default=0)

    def cell(self, row: int, column: int):
        try:
            return _Cell(self._rows[row - 1][column - 1])
        except IndexError:
            return _Cell(None)


def load_first_data_sheet(uploaded_file):
    """Return the primary data worksheet from an uploaded workbook, skipping
    any pre-computed pivot/summary sheets (e.g. 'LoginID_Summary')."""
    try:
        uploaded_file.seek(0)
    except Exception:
        pass
    wb = openpyxl.load_workbook(uploaded_file, data_only=True, read_only=True)
    try:
        name = next((n for n in wb.sheetnames if "summary" not in n.strip().lower()), wb.sheetnames[0])
        return _SheetGrid([tuple(r) for r in wb[name].iter_rows(values_only=True)])
    finally:
        wb.close()  # read-only workbooks hold the file open until closed


def time_to_minutes(hhmmss: str) -> float:
    h, m, s = hhmmss.split(":")
    return int(h) * 60 + int(m) + int(s) / 60.0


def compute_active_pace(sorted_times, break_threshold: float = BREAK_GAP_THRESHOLD_MIN):
    """Hands-on pace: the mean gap between consecutive installs, EXCLUDING any
    gap longer than break_threshold (lunch, travel between sections, waiting
    for consumer access). Answers "how fast is this installer actually
    working?" — so one long break can't make a fast installer look slow.

    Note this is deliberately NOT what the forecast uses: a forecast projects
    over future wall-clock time that will itself contain breaks, so it needs
    the break-inclusive throughput rate instead (see forecast_total_installs).

    Returns (active_pace_min, break_minutes, working_gap_count); active_pace
    is None when there aren't at least two installs, or when every gap was a
    break — in both cases there's no observed working rhythm to report."""
    mins = [time_to_minutes(t) for t in sorted_times]
    if len(mins) < 2:
        return None, 0.0, 0
    gaps = [mins[i] - mins[i - 1] for i in range(1, len(mins))]
    working = [g for g in gaps if g <= break_threshold]
    break_minutes = sum(g for g in gaps if g > break_threshold)
    if not working:
        return None, break_minutes, 0
    return sum(working) / len(working), break_minutes, len(working)



FORECAST_MIN_ELAPSED_HOURS = 1.0  # floor on measured elapsed time (see below)


def forecast_total_installs(day_df: pd.DataFrame, installers: list, day_end_str: str = FORECAST_DAY_END):
    """Projects the team's likely total installs by day-end from the team-wide
    hourly rate:

        elapsed   = last install time - first install time  (pro-rated, so a
                    part-finished hour is counted as the minutes actually
                    worked, not as a whole hour)
        rate      = installs so far / elapsed hours
        forecast  = installs so far + rate x hours remaining to day end

    Why team-hourly rather than per-installer pace: the hourly rate absorbs
    everything that actually happens on site — breaks (taken at random times
    here, not a fixed lunch), travel between consumers, an afternoon
    slowdown, people finishing early. A slow spell pulls the rate down and a
    strong one pulls it back up, so the forecast self-corrects without a
    separate trend adjustment.

    Pro-rating matters when data is uploaded mid-hour: 60 installs from 09:00
    to 11:30 is 2.5 hours of work at 24/hour, but counting three whole clock
    hours (9, 10, 11) would report 20/hour and under-forecast by ~26 installs.

    FORECAST_MIN_ELAPSED_HOURS floors the elapsed figure because pro-rating
    divides by it: two installs three minutes apart would otherwise imply
    40 installs/hour and forecast 360 for the day. The floor costs nothing in
    accuracy (measured identical at 0.5h, 1.0h and 1.5h) and removes that
    failure mode.

    Benchmarked over 80 simulated days x 24 check times spread across the hour:
    mean error 4.6%, median 3.5%.

    Returns (rounded_total, rate_per_hour, effective_day_end), or
    (None, 0.0, day_end_str) when there isn't enough data yet to project."""
    if not installers or day_df.empty:
        return None, 0.0, day_end_str

    valid = day_df.dropna(subset=["hour_int"]) if "hour_int" in day_df.columns else day_df
    if valid.empty or len(valid) < 2:
        return None, 0.0, day_end_str

    total_so_far = len(valid)
    mins = [time_to_minutes(t) for t in valid["time"]]
    first_min, last_min = min(mins), max(mins)

    elapsed_hours = max((last_min - first_min) / 60.0, FORECAST_MIN_ELAPSED_HOURS)
    rate_per_hour = total_so_far / elapsed_hours

    # Project from the last recorded install, not wall-clock "now": Analytics
    # only advances when a file is uploaded, so the clock can be well ahead of
    # the data and would invent hours of progress that were never measured.
    day_end_min = time_to_minutes(day_end_str)

    # If the team is still installing past the assumed finish time, the day
    # plainly hasn't ended. Without this the forecast silently collapses to
    # "whatever has been done so far" and stops predicting anything — at 19:00
    # on a 18:00 day-end it would report the current count as the final total.
    # Roll the horizon forward to the next whole hour after the last install
    # so it keeps projecting while work is evidently ongoing.
    if last_min >= day_end_min:
        day_end_min = (math.floor(last_min / 60) + 1) * 60

    hours_remaining = max(0.0, (day_end_min - last_min) / 60.0)
    effective_end = f"{int(day_end_min // 60):02d}:{int(day_end_min % 60):02d}"

    return round(total_so_far + rate_per_hour * hours_remaining), rate_per_hour, effective_end


# ── Shared data fetched once per run (avoids repeat reads across tabs) ──────
df_installations_master = get_data("Installations")
df_inventory_master = get_data("Inventory")
df_technicians_master = get_data("Technicians")
df_locations_master = get_data("Locations")
df_supervisors_master = get_data("Supervisors")
df_settings_master = get_data("Settings")


def get_setting(key: str, default):
    """App settings live in a simple key/value sheet so they can be changed in
    Admin without a redeploy.  Settings sheet: key, value"""
    if df_settings_master.empty or not has_col(df_settings_master, "key", "value"):
        return default
    row = df_settings_master[df_settings_master["key"].astype(str).str.strip() == key]
    if row.empty:
        return default
    raw = str(row.iloc[0]["value"]).strip()
    if raw == "":
        return default
    try:
        return type(default)(float(raw)) if isinstance(default, (int, float)) else raw
    except Exception:
        return default


def save_settings(values: dict) -> bool:
    """Write several settings at once.

    Reads the sheet fresh rather than the snapshot taken at the start of the
    run: saving keys one after another each rebuilt from that same stale copy,
    so every save undid the one before it and only the last key survived.
    One write also costs one API call instead of one per key."""
    df = get_data("Settings")
    if df.empty or not has_col(df, "key", "value"):
        df = pd.DataFrame(columns=["key", "value"])
    for key, value in values.items():
        mask = df["key"].astype(str).str.strip() == key if not df.empty else pd.Series([], dtype=bool)
        if not df.empty and mask.any():
            df.loc[mask, "value"] = str(value)
        else:
            df = pd.concat([df, pd.DataFrame([{"key": key, "value": str(value)}])], ignore_index=True)
    return safe_update("Settings", df)


def save_setting(key: str, value) -> bool:
    return save_settings({key: value})


MONTHLY_TARGET = int(get_setting("monthly_install_target", DEFAULT_MONTHLY_TARGET))


def target_for_month(mkey: str) -> int:
    """A month's install target: the one set for that specific month if there
    is one, otherwise the default. Stored per month so next month's target can
    be set in advance without disturbing the month in progress."""
    if sup_scope():
        # A supervisor's target: the one set for them in Admin for that month,
        # else their sites' own targets added up, else none.
        own = supervisor_target_for(st.session_state.get("_sup_id", ""), mkey)
        return own if own else sum(site_target_for(l, mkey) or 0 for l in sup_scope())
    return int(get_setting(f"monthly_install_target:{mkey}", MONTHLY_TARGET))


def site_target_for(site: str, mkey: str):
    """A site's own target for a month, or None if none has been set."""
    v = get_setting(f"site_target:{site}:{mkey}", 0)
    return int(v) if v else None


def supervisor_target_for(sup_id: str, mkey: str):
    """A supervisor's own install target for a month (Admin → Monthly Install
    Target), or None if none has been set."""
    v = get_setting(f"sup_target:{str(sup_id).strip()}:{mkey}", 0) if str(sup_id).strip() else 0
    return int(v) if v else None


def months_with_targets() -> dict:
    """{month -> target} for every month given its own target."""
    df = get_data("Settings")
    if df.empty or not has_col(df, "key", "value"):
        return {}
    out = {}
    for _, r in df.iterrows():
        k = str(r["key"]).strip()
        if k.startswith("monthly_install_target:"):
            try:
                out[k.split(":", 1)[1]] = int(float(r["value"]))
            except Exception:
                continue
    return dict(sorted(out.items()))
# Working days of the month, set in Admin. Read after the Settings sheet is
# loaded; working_days_* read these at call time, so reassigning here is enough.
WORK_DAY_START = max(1, min(31, int(get_setting("work_day_start", DEFAULT_WORK_DAY_START))))
WORK_DAY_END = max(WORK_DAY_START, min(31, int(get_setting("work_day_end", DEFAULT_WORK_DAY_END))))


def load_holidays() -> dict:
    """Settings key "holidays": JSON {"YYYY-MM-DD": "name"}."""
    raw = get_setting("holidays", "")
    try:
        data = _json.loads(raw) if raw else {}
        return {str(k)[:10]: str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except Exception:
        return {}


HOLIDAYS = load_holidays()


# ── Expenses: cost per install ─────────────────────────────────────────────
# Every figure is computed live from the Expenses and Vehicles sheets, so any
# change to a cost shows up in the per-install numbers straight away.
#   Fixed    — amounts for the calendar month (rent, salaries, vehicles...).
#   Variable — RATES per install, multiplied by that month's installs.
#              1PH and 3PH have separate rates, since 3PH work is often paid
#              differently; leave the 3PH rate at 0 if it isn't.
EXPENSE_COLS = ["expense_id", "month", "cost_type", "category", "item", "vehicle_reg",
                "amount", "rate_1ph", "rate_3ph", "recurring", "site", "end_month"]
# Where a fixed expense belongs (the Expenses sheet's `site` column):
#   a site name  -> that site's own cost
#   "All sites"  -> shared; split equally among the sites with more than
#                   SHARED_MIN_INSTALLS installs that month (site_cost_breakdown)
#   "General"    -> not assigned to anywhere yet. Entries saved before this
#                   (blank, or the old automatic "Shared") start here, so every
#                   shared cost is one you have assigned yourself.
ALL_SITES = "All sites"
GENERAL_SITE = "General"
SHARED_SITE = "Shared"    # the old automatic value — read as General


def expense_bucket(v) -> str:
    """The Location an expense's stored `site` means: a site, All sites or General."""
    t = str(v).strip()
    if t in ("", "nan", "None", SHARED_SITE, GENERAL_SITE):
        return GENERAL_SITE
    if t == ALL_SITES:
        return ALL_SITES
    return t


# Who an expense is for (the `site` column). Besides one site, "All sites" and
# "General", an expense can be shared by SELECTED sites, saved as their names
# joined by " | " ("Payakapuram | Chittinagar"). Split the same way as All
# sites, but only among those sites (see site_cost_breakdown).
SITE_SEP = " | "
SCOPE_SITE, SCOPE_SELECTED = "One site", "Selected sites"


def expense_scope(v):
    """(kind, sites) for a stored `site` value: ("All sites", []), ("General", []),
    ("One site", [name]) or ("Selected sites", [names])."""
    t = expense_bucket(v)
    if t in (ALL_SITES, GENERAL_SITE):
        return t, []
    parts = list(dict.fromkeys(p_.strip() for p_ in t.split("|") if p_.strip()))
    return (SCOPE_SELECTED, parts) if len(parts) > 1 else (SCOPE_SITE, parts)


def encode_scope(kind: str, sites) -> str:
    if kind in (ALL_SITES, GENERAL_SITE):
        return kind
    sites = [str(x).strip() for x in sites if str(x).strip()]
    # Selected sites are saved in one fixed order (A to Z), so the same sites
    # picked in a different order are the same group.
    sites = sorted(dict.fromkeys(sites), key=str.upper)
    return SITE_SEP.join(sites) if sites else GENERAL_SITE


def scope_label(v) -> str:
    kind, sites = expense_scope(v)
    if kind == GENERAL_SITE:
        return "Not assigned"
    if kind == ALL_SITES:
        return ALL_SITES
    return " + ".join(sites)


VEHICLE_COLS = ["reg_no", "description", "is_active"]

# ── Stock: received, installed, returned ───────────────────────────────────
# Material that ages in the field and goes back to the store is NOT installed
# and is no longer held, so it has to come off the pending figure — otherwise
# pending overstates what is actually on hand.
#   Returns sheet: date, type, qty, location, dc_no, remarks
# entered_by / entered_at: who saved a Store entry and when (IST). A
# supervisor may change or delete only their own entries, on the day made.
ENTRY_COLS = ["entered_by", "entered_at"]
RETURN_COLS = ["date", "type", "qty", "location", "dc_no", "remarks"] + ENTRY_COLS
INVENTORY_COLS = ["date", "type", "qty", "mrn", "make", "location"] + ENTRY_COLS
METER_TYPES = ("1 PH", "3 PH")


# Stock lent by one site to another when the customer's store at a site has
# none (e.g. Payakapuram lends to Chittinagar). It moves pending stock between
# sites; the overall totals don't change.
#   Transfers sheet: date, type, qty, from_location, to_location, dc_no, remarks
TRANSFER_COLS = ["date", "type", "qty", "from_location", "to_location", "dc_no", "remarks"] + ENTRY_COLS


def load_transfers() -> pd.DataFrame:
    df = get_data("Transfers")
    if df.empty:
        df = pd.DataFrame(columns=TRANSFER_COLS)
    df = df.copy()
    for c in TRANSFER_COLS:
        if c not in df.columns:
            df[c] = ""
    df["qty"] = to_number(df["qty"]).astype(int)
    for c in ("type", "from_location", "to_location", "dc_no", "remarks", "date"):
        df[c] = df[c].astype(str).str.strip()
    df["type"] = df["type"].map(stock_type)
    return df


def ensure_worksheet(name: str, header: list) -> bool:
    """Create a tab with its header row if the Google Sheet doesn't have it."""
    try:
        _spreadsheet_handle().worksheet(name)
        return True
    except Exception:
        pass
    try:
        ws = _spreadsheet_handle().add_worksheet(title=name, rows=1000, cols=max(8, len(header)))
        ws.append_row(header)
        _worksheet_handles().pop(name, None)
        st.session_state.get("_missing_sheets", set()).discard(name)
        _bump_sheet_version(name)
        return True
    except Exception:
        return False


def load_returns() -> pd.DataFrame:
    df = get_data("Returns")
    if df.empty:
        df = pd.DataFrame(columns=RETURN_COLS)
    df = df.copy()
    for c in RETURN_COLS:
        if c not in df.columns:
            df[c] = ""
    df["qty"] = to_number(df["qty"]).astype(int)
    for c in ("type", "location", "dc_no", "remarks", "date"):
        df[c] = df[c].astype(str).str.strip()
    df["type"] = df["type"].map(stock_type)
    return df


def _loc_or_unspecified(series) -> pd.Series:
    return series.astype(str).str.strip().replace("", "Unspecified").fillna("Unspecified")


def _loc_key(name) -> str:
    """Location match key: capitals, spacing and punctuation ignored. Installs
    arrive from the MDM export as "CHITTINAGAR" or "MANGALAGIRI-D2" while stock
    is received as "Chittinagar" / "Mangalagiri D2"; an exact match made them
    two locations, with the installs at minus."""
    return " ".join(_re.sub(r"[^A-Z0-9]+", " ", str(name).upper()).split())


def _raw_location_aliases() -> dict:
    """The Store tab's spelling -> location mappings exactly as saved
    (Settings key "location_aliases", JSON)."""
    try:
        data = _json.loads(get_setting("location_aliases", "") or "{}")
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def load_location_aliases() -> dict:
    """Spellings mapped to a location in the Store tab: {key of the spelling ->
    location name}. A spelling mapped to itself means "keep it as its own name"."""
    return {_loc_key(k): str(v) for k, v in _raw_location_aliases().items()}


def _canonical_locations(*series) -> dict:
    """{key -> one spelling} for every location seen. The Admin Locations list
    wins, so the table shows the names set up there; then spellings mapped in
    the Store tab ("YENAMALAKUDURU" -> Yanamalakuduru); otherwise the first
    spelling met is used."""
    names = {}
    try:
        for l in active_locs:
            names.setdefault(_loc_key(l), str(l).strip())
    except NameError:
        pass
    for k, target in load_location_aliases().items():
        names[k] = names.get(_loc_key(target), target)
    for ser in series:
        for v in ser:
            k = _loc_key(v)
            if k:
                names.setdefault(k, str(v).strip())
    names[_loc_key("Unspecified")] = "Unspecified"
    return names


def stock_type(v) -> str:
    """A Store entry's meter type as "1 PH" / "3 PH" whatever its spelling —
    "1PH", "1 ph", "Single Phase" typed in the sheet were matched exactly
    before, so they dropped out of the totals. Anything unreadable is kept as
    typed (and shows up in the Stock Check)."""
    return {"1PH": "1 PH", "3PH": "3 PH"}.get(classify_meter_type(v), str(v).strip())


def load_inventory() -> pd.DataFrame:
    """Inventory with readable quantities and meter types."""
    df = get_data("Inventory")
    if df.empty or not has_col(df, "type", "qty"):
        return pd.DataFrame(columns=INVENTORY_COLS)
    df = df.copy()
    for c in INVENTORY_COLS:
        if c not in df.columns:
            df[c] = ""
    df["qty"] = to_number(df["qty"]).astype(int)
    df["type"] = df["type"].map(stock_type)
    return df


def stock_summary() -> dict:
    """Overall stock per meter type: received, installed, returned, pending.
    In the supervisor app: the totals of their own sites' rows, exactly as
    the admin app's Stock By Location shows them (borrows included)."""
    if sup_scope() is not None:
        by = stock_by_location()
        out = {}
        for t in METER_TYPES:
            r = by[by["Type"] == t] if not by.empty else by
            g = lambda c: int(r[c].sum()) if c in r.columns and not r.empty else 0
            out[t] = {"received": g("Received"), "installed": g("Installed"), "returned": g("Returned"),
                      "pending": g("Pending")}
        return out
    df_inv, df_inst, df_ret = load_inventory(), get_data("Installations"), load_returns()
    out = {}
    for t, qty_col in zip(METER_TYPES, ("qty_1ph", "qty_3ph")):
        received = int(safe_numeric_col(df_inv[df_inv["type"] == t], "qty").sum()) \
            if not df_inv.empty and has_col(df_inv, "type", "qty") else 0
        installed = int(safe_numeric_col(df_inst, qty_col).sum()) \
            if not df_inst.empty and qty_col in df_inst.columns else 0
        returned = int(df_ret.loc[df_ret["type"] == t, "qty"].sum()) if not df_ret.empty else 0
        out[t] = {"received": received, "installed": installed, "returned": returned,
                  "pending": received - installed - returned}
    return out


def stock_by_location() -> pd.DataFrame:
    """Same figures split by location. In the supervisor app it is worked out
    on ALL locations (old stock with no location is shared out across every
    site's installs) and then cut to their own sites, so their figures are
    the admin app's rows to the meter."""
    if sup_scope() is None:
        return _stock_by_location_all()
    with full_data():
        out = _stock_by_location_all()
    return out[out["Location"].map(in_sup_scope).astype(bool)].reset_index(drop=True)


def site_available_stock(loc_df: pd.DataFrame) -> pd.DataFrame:
    """One row per site: available (pending) 1PH and 3PH meters and their total.
    Sites holding nothing of either type are left out."""
    cols = ["Site", "1PH", "3PH", "Total"]
    if loc_df is None or loc_df.empty or not {"Location", "Type", "Pending"} <= set(loc_df.columns):
        return pd.DataFrame(columns=cols)
    d = loc_df.copy()
    d["Pending"] = pd.to_numeric(d["Pending"], errors="coerce").fillna(0).astype(int)
    d["_t"] = d["Type"].astype(str).str.replace(" ", "").str.upper()
    pv = d.pivot_table(index="Location", columns="_t", values="Pending", aggfunc="sum", fill_value=0)
    out = pd.DataFrame({"Site": pv.index,
                        "1PH": pv.get("1PH", pd.Series(0, index=pv.index)).astype(int).values,
                        "3PH": pv.get("3PH", pd.Series(0, index=pv.index)).astype(int).values})
    out["Total"] = out["1PH"] + out["3PH"]
    out = out[(out["1PH"] != 0) | (out["3PH"] != 0)]
    return out.sort_values("Total", ascending=False).reset_index(drop=True)[cols]


def _stock_by_location_all() -> pd.DataFrame:
    """Stock split by location. Inward entries recorded before locations
    were captured carry no location, so they show as Unspecified rather than
    being dropped or guessed at."""
    df_inv, df_inst, df_ret = load_inventory(), get_data("Installations"), load_returns()
    df_tr = load_transfers()
    rows = {}
    canon = _canonical_locations(
        _loc_or_unspecified(df_inv["location"]) if not df_inv.empty and "location" in df_inv.columns else [],
        _loc_or_unspecified(df_ret["location"]) if not df_ret.empty else [],
        _loc_or_unspecified(df_tr["from_location"]) if not df_tr.empty else [],
        _loc_or_unspecified(df_tr["to_location"]) if not df_tr.empty else [],
        _loc_or_unspecified(df_inst["location"]) if not df_inst.empty and "location" in df_inst.columns else [])

    def one_name(series):
        """Every spelling of a location -> the same name, so stock received as
        "Chittinagar" is what installs at "CHITTINAGAR" draw on."""
        return _loc_or_unspecified(series).map(lambda v: canon.get(_loc_key(v), v))

    def cell(loc, t):
        return rows.setdefault((loc, t), {"Location": loc, "Type": t, "Received": 0,
                                          "Borrowed In": 0, "Lent Out": 0,
                                          "Installed": 0, "Returned": 0})

    if not df_inv.empty and has_col(df_inv, "type", "qty"):
        inv = df_inv.copy()
        inv["location"] = one_name(inv["location"]) if "location" in inv.columns else "Unspecified"
        inv["qty"] = safe_numeric_col(inv, "qty")
        for (loc, t), q in inv.groupby(["location", "type"])["qty"].sum().items():
            cell(loc, t)["Received"] += int(q)

    # Returns are counted BEFORE installs are allocated: stock sent back from
    # the location-less pool is no longer there for installs to draw on. They
    # used to be added only after allocation, so a return from that pool was
    # also counted as used by installs, and the sites carried too little.
    if not df_ret.empty:
        ret = df_ret.copy()
        ret["location"] = one_name(ret["location"])
        for (loc, t), q in ret.groupby(["location", "type"])["qty"].sum().items():
            cell(loc, t)["Returned"] += int(q)

    # Stock borrowed between sites, also before installs are allocated: what a
    # site lent is no longer there for its own installs, and what it borrowed is.
    if not df_tr.empty:
        tr = df_tr[df_tr["qty"] > 0].copy()
        tr["from_location"], tr["to_location"] = one_name(tr["from_location"]), one_name(tr["to_location"])
        for (loc, t), q in tr.groupby(["from_location", "type"])["qty"].sum().items():
            cell(loc, t)["Lent Out"] += int(q)
        for (loc, t), q in tr.groupby(["to_location", "type"])["qty"].sum().items():
            cell(loc, t)["Borrowed In"] += int(q)

    # Installs draw on the stock received BEFORE locations were recorded
    # ("Unspecified") first, and only once that is used up does a location
    # consume its own stock. Allocated in date order — the oldest installs
    # take the oldest stock — so the split is reproducible and can be checked
    # against the install log rather than being apportioned by a rule.
    if not df_inst.empty and has_col(df_inst, "location", "qty_1ph", "qty_3ph"):
        ins = df_inst.copy()
        ins["location"] = one_name(ins["location"])
        ins["_date"] = pd.to_datetime(ins["date"], errors="coerce") if "date" in ins.columns else pd.NaT
        ins = ins.sort_values("_date", na_position="last")
        for t, col in zip(METER_TYPES, ("qty_1ph", "qty_3ph")):
            ins[col] = safe_numeric_col(ins, col)
            pool = cell("Unspecified", t)
            # What the legacy pool still holds after any returns against it.
            unspecified_left = max(0, pool["Received"] + pool["Borrowed In"] - pool["Lent Out"] - pool["Returned"])
            # One pass over the column instead of a Python loop over every row:
            # in date order, the running total draws on the pool until it is
            # used up; whatever each row needs beyond that is its own site's.
            qty = ins[col].astype(int).clip(lower=0)
            from_pool_total = qty.cumsum().clip(upper=unspecified_left)
            from_pool = from_pool_total.diff().fillna(from_pool_total.iloc[0] if len(from_pool_total) else 0)
            rest = qty - from_pool
            if int(from_pool.sum()):
                pool["Installed"] += int(from_pool.sum())
            for _loc, _q in rest[rest > 0].groupby(ins.loc[rest > 0, "location"]).sum().items():
                cell(_loc, t)["Installed"] += int(_q)

    if not rows:
        return pd.DataFrame(columns=["Location", "Type", "Received", "Installed", "Returned", "Pending"])
    out = pd.DataFrame(rows.values())
    out["Pending"] = (out["Received"] + out["Borrowed In"] - out["Lent Out"]
                      - out["Installed"] - out["Returned"])
    # Borrow columns only once there has been a borrow, so the table stays as
    # it was until the feature is used.
    if not (out["Borrowed In"].any() or out["Lent Out"].any()):
        out = out.drop(columns=["Borrowed In", "Lent Out"])
    # Once the legacy pool is used up it has nothing left to say, so it drops
    # out of the table rather than sitting there at zero for ever.
    # A NEGATIVE pool is kept: hiding it made the sites add up to more stock
    # than the overall total.
    spent = (out["Location"] == "Unspecified") & (out["Pending"] == 0)
    out = out[~spent]
    return out.sort_values(["Location", "Type"]).reset_index(drop=True)


def stock_check() -> dict:
    """Everything that can make the app's stock differ from the meters on the
    shelf, found in the data rather than guessed:

      short    — installs in the install log that Installations (what stock
                 counts as installed) doesn't have: e.g. the log was saved but
                 the Installations write after it failed. Stock shows TOO HIGH.
      extra    — Installations above the install log for the same technician,
                 day and location: manual entries or double counts. Stock
                 shows TOO LOW.
      manual   — Installations rows with no uploads behind them at all.
      untyped  — logged installs with no readable meter type: counted in
                 neither 1PH nor 3PH, so missing from stock. TOO HIGH.
      unpushed — installs in Analytics not in the install log yet (recorded
                 automatically, or held for review under Install Log).
                 Not installed yet as far as stock knows. TOO HIGH until pushed.
      inv_bad  — inward entries whose quantity or type can't be read.
      inv_dup  — the same MRN and type entered more than once. TOO HIGH.
      ret_dup  — the same return entered more than once. TOO LOW.
    """
    out = {}
    inst = get_data("Installations")
    log = get_data("UploadedInstallLog")
    keys = ["date", "tech_name", "location"]
    if not log.empty and has_col(log, *keys, "meter_type"):
        # Only TL_ installers' installs are ever counted, so only theirs can be missing.
        lg = log[log["installer_id"].apply(is_valid_installer_id)].copy() if "installer_id" in log.columns else log.copy()
        ph = meter_phases(lg["meter_type"])
        lg["l1"], lg["l3"], lg["lu"] = (ph == "1PH").astype(int), (ph == "3PH").astype(int), (ph == "").astype(int)
        lagg = lg.groupby(keys)[["l1", "l3", "lu"]].sum().reset_index()
        out["untyped"] = lg[ph == ""][["date", "time", "installer_id", "location", "meter_type"]]
    else:
        lagg = pd.DataFrame(columns=keys + ["l1", "l3", "lu"])
        out["untyped"] = pd.DataFrame()
    if not inst.empty and has_col(inst, *keys, "qty_1ph", "qty_3ph"):
        ia = inst[keys].copy()
        ia["i1"], ia["i3"] = safe_numeric_col(inst, "qty_1ph").astype(int), safe_numeric_col(inst, "qty_3ph").astype(int)
        iagg = ia.groupby(keys)[["i1", "i3"]].sum().reset_index()
    else:
        iagg = pd.DataFrame(columns=keys + ["i1", "i3"])
    m = lagg.merge(iagg, on=keys, how="outer")
    for c in ("l1", "l3", "lu", "i1", "i3"):
        m[c] = to_number(m[c]).astype(int)
    m["s1"], m["s3"] = (m["l1"] - m["i1"]).clip(lower=0), (m["l3"] - m["i3"]).clip(lower=0)
    m["e1"], m["e3"] = (m["i1"] - m["l1"]).clip(lower=0), (m["i3"] - m["l3"]).clip(lower=0)
    has_log = (m["l1"] + m["l3"] + m["lu"]) > 0
    out["short"] = m[(m["s1"] + m["s3"]) > 0].sort_values("date")
    out["extra"] = m[has_log & ((m["e1"] + m["e3"]) > 0)].sort_values("date")
    out["manual"] = m[~has_log & ((m["i1"] + m["i3"]) > 0)].sort_values("date")

    araw = get_data("AnalyticsRaw")
    if not araw.empty and has_col(araw, "key", "installer_id"):
        logk = set(log["key"]) if not log.empty and "key" in log.columns else set()
        v = araw[araw["installer_id"].apply(is_valid_installer_id)]
        if REVIEW_COL in v.columns:     # decided not to record — not stock
            v = v[v[REVIEW_COL].astype(str).str.strip().str.lower() != "discard"]
        out["unpushed"] = v[~v["key"].isin(logk)]
    else:
        out["unpushed"] = pd.DataFrame()

    raw_inv = get_data("Inventory")
    if not raw_inv.empty and has_col(raw_inv, "type", "qty"):
        q = to_number(raw_inv["qty"])
        t = raw_inv["type"].map(stock_type)
        bad = (q <= 0) | ~t.isin(METER_TYPES)
        out["inv_bad"] = raw_inv[bad]
        inv = raw_inv.assign(type=t, qty=q.astype(int))
        mrn = inv["mrn"].astype(str).str.strip().str.upper() if "mrn" in inv.columns else pd.Series("", index=inv.index)
        dup = (mrn != "") & inv.assign(_m=mrn).duplicated(["_m", "type"], keep=False)
        out["inv_dup"] = inv[dup].sort_values(["mrn", "date"]) if dup.any() else pd.DataFrame()
    else:
        out["inv_bad"] = out["inv_dup"] = pd.DataFrame()
    ret = load_returns()
    out["ret_dup"] = (ret[ret.duplicated(["date", "type", "qty", "location", "dc_no"], keep=False)]
                      if not ret.empty else pd.DataFrame())
    return out


def add_missing_installs(short: pd.DataFrame) -> int:
    """Bring Installations up to the install log where it has fewer: the
    installs are logged (one row per meter, with its time) but were never
    counted. Reads Installations fresh; never lowers a figure."""
    if short is None or short.empty:
        return 0
    inst = get_data_fresh("Installations")
    cols = ["date", "tech_name", "installer_id", "location", "qty_1ph", "qty_3ph"]
    if inst.empty:
        inst = pd.DataFrame(columns=cols)
    inst = inst.copy()
    for c in cols:
        if c not in inst.columns:
            inst[c] = ""
    for c in ("qty_1ph", "qty_3ph"):
        inst[c] = safe_numeric_col(inst, c).astype(int)
    log = get_data("UploadedInstallLog")
    added = 0
    for _, r in short.iterrows():
        mask = (inst["date"] == r["date"]) & (inst["tech_name"] == r["tech_name"]) & (inst["location"] == r["location"])
        have1, have3 = int(inst.loc[mask, "qty_1ph"].sum()), int(inst.loc[mask, "qty_3ph"].sum())
        d1, d3 = max(0, int(r["l1"]) - have1), max(0, int(r["l3"]) - have3)
        if not (d1 or d3):
            continue
        if mask.any():
            first = inst.index[mask][0]
            inst.loc[first, "qty_1ph"] += d1
            inst.loc[first, "qty_3ph"] += d3
        else:
            lid = ""
            if not log.empty and "installer_id" in log.columns:
                _m = log[(log["date"] == r["date"]) & (log["tech_name"] == r["tech_name"])]
                lid = str(_m["installer_id"].iloc[0]) if not _m.empty else ""
            inst = pd.concat([inst, pd.DataFrame([{"date": r["date"], "tech_name": r["tech_name"],
                                                   "installer_id": lid, "location": r["location"],
                                                   "qty_1ph": d1, "qty_3ph": d3}])], ignore_index=True)
        added += d1 + d3
    if added and not safe_update("Installations", inst):
        return -1
    return added


def unmatched_location_names() -> list:
    """Location spellings in installs, inward or returns that match no Admin
    location (capitals, spacing and punctuation already ignored) and haven't
    been mapped yet. Each: {name, installs, received, suggest, new_default}.
    `suggest` is the closest Admin location by spelling; `new_default` is True
    when the name looks like a separate place built on it ("MANGALAGIRI-D2"
    beside "Mangalagiri") rather than a misspelling ("YENAMALAKUDURU")."""
    known = {_loc_key(l): l for l in active_locs}
    aliases = load_location_aliases()
    seen = {}
    for sheet, qty_cols in (("Installations", ("qty_1ph", "qty_3ph")), ("Inventory", ("qty",)), ("Returns", ("qty",))):
        df = get_data(sheet)
        if df.empty or "location" not in df.columns:
            continue
        q = sum(safe_numeric_col(df, c) for c in qty_cols if c in df.columns)
        for name, n in pd.Series(q.values, index=df["location"].astype(str).str.strip()).groupby(level=0).sum().items():
            k = _loc_key(name)
            if not k or k == "UNSPECIFIED" or k in known or k in aliases:
                continue
            e = seen.setdefault(k, {"name": name, "installs": 0, "received": 0})
            e["installs" if sheet == "Installations" else "received"] += int(n)
    out = []
    flat = {k.replace(" ", ""): v for k, v in known.items()}
    for k, e in seen.items():
        best = _difflib.get_close_matches(k.replace(" ", ""), list(flat), n=1, cutoff=0.75)
        sug = flat[best[0]] if best else None
        words, sug_words = set(k.split()), set(_loc_key(sug).split()) if sug else set()
        e["suggest"] = sug
        e["new_default"] = bool(sug) and sug_words < words
        out.append(e)
    return sorted(out, key=lambda e: -(e["installs"] + e["received"]))


# ═══════════════════════════════════════════════════════════════════════════════
#  HR documents — offer letter and payslip as PDF or Word
# ═══════════════════════════════════════════════════════════════════════════════
# Each document's wording and figures come from one content builder, so the PDF
# and the Word file cannot drift apart. Word output needs python-docx; without
# it the app still runs and the HR tab offers PDF only.
try:                                    # Word output needs python-docx
    from docx import Document
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor
    HR_DOCX_OK = True
except ImportError:                     # the app still runs without it
    HR_DOCX_OK = False

# ── Company details (letterhead) ───────────────────────────────────────────
HR_COMPANY = "Touch Light Infra Services Pvt. Ltd."
HR_COMPANY_CAPS = "TOUCH LIGHT INFRA SERVICES PRIVATE LIMITED"
HR_ADDRESS_1 = "#503, 8-3-167/D, Sai Samrat Sadan, Kalyan Nagar Phase-1,"
HR_ADDRESS_2 = "Hyderabad - 500038, Telangana"
HR_PHONE = "8885383910"
HR_EMAIL = "operations@touchlightinfra.com"
HR_SIGNATORY = "Sandeep Atluri"
HR_DEFAULT_PROJECT = "Adani Smart Metering Project"
# Signature and company seal, printed on offer letters and payslips. Trimmed,
# transparent, and sized for print (over 450 dpi at the size used).
HR_SIGNATURE_B64 = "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"
HR_STAMP_B64 = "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"

# ── Palette: whites and greys. The logo carries the only colour. ───────────
HR_INK = (31, 41, 55)
HR_GREY_700 = (55, 65, 81)
HR_GREY_500 = (107, 114, 128)
HR_GREY_300 = (209, 213, 219)
HR_GREY_200 = (229, 231, 235)
HR_GREY_100 = (243, 244, 246)
HR_WHITE = (255, 255, 255)


def _hr_hex(rgb):
    return "%02X%02X%02X" % rgb


# ── Text cleanup for the PDF's built-in font (Latin-1 only) ────────────────
_HR_PDF_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-",
    "\u2014": "-", "\u2026": "...", "\u20b9": "Rs.", "\u00a0": " ", "\u2022": "-",
})


def _hr_t(s) -> str:
    return str("" if s is None else s).translate(_HR_PDF_MAP).encode("latin-1", "replace").decode("latin-1")


# ── Money: Indian grouping and amount in words ─────────────────────────────
_HR_ONES = ("ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE THIRTEEN "
         "FOURTEEN FIFTEEN SIXTEEN SEVENTEEN EIGHTEEN NINETEEN").split()
_HR_TENS = "_ _ TWENTY THIRTY FORTY FIFTY SIXTY SEVENTY EIGHTY NINETY".split()


def _hr_below_100(n):
    return _HR_ONES[n] if n < 20 else (_HR_TENS[n // 10] + ("" if n % 10 == 0 else " " + _HR_ONES[n % 10]))


def _hr_below_1000(n):
    h, r = divmod(n, 100)
    out = []
    if h:
        out.append(_HR_ONES[h] + " HUNDRED")
    if r:
        out.append(_hr_below_100(r))
    return " ".join(out)


def hr_amount_in_words(n) -> str:
    """32800 -> 'RUPEES THIRTY TWO THOUSAND EIGHT HUNDRED ONLY' (lakh/crore grouping)."""
    n = int(round(n))
    if n == 0:
        return "RUPEES ZERO ONLY"
    parts = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1000)
    if crore:
        parts.append(_hr_below_1000(crore) + " CRORE")
    if lakh:
        parts.append(_hr_below_100(lakh) + " LAKH")
    if thousand:
        parts.append(_hr_below_100(thousand) + " THOUSAND")
    if n:
        parts.append(_hr_below_1000(n))
    return "RUPEES " + " ".join(parts) + " ONLY"


def hr_inr(n) -> str:
    """300000 -> 3,00,000"""
    n = int(round(n))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return ("-" if n < 0 else "") + s


# ── Salary structure ───────────────────────────────────────────────────────
# Basic is 50% of gross, HRA is 40% of Basic (20% of gross), and Special
# Allowance is the balance, so the lines always add up to the gross exactly.
HR_EARNING_LINES = (
    "Basic Salary (BS)", "House Rent Allowance (HRA)", "Special Allowance (SA)",
    "Transportation Allowance (TA)", "Mobile & Internet Allowance (MA)", "Food Allowance (FA)",
    "City Compensatory Allowance (CCA)", "Medical Reimbursement (MR)",
)
HR_BASIC_PCT = 0.50
HR_HRA_PCT_OF_BASIC = 0.40


def _hr_round_half_up(x) -> int:
    return int(x + 0.5)


def hr_salary_split(gross) -> list:
    """Monthly gross -> [(component, amount)] for every earning line."""
    g = int(round(gross))
    basic = _hr_round_half_up(g * HR_BASIC_PCT)
    hra = _hr_round_half_up(basic * HR_HRA_PCT_OF_BASIC)
    special = g - basic - hra
    amounts = [basic, hra, special] + [0] * (len(HR_EARNING_LINES) - 3)
    return list(zip(HR_EARNING_LINES, amounts))


def hr_professional_tax(gross) -> int:
    """Andhra Pradesh / Telangana monthly slab: nil up to 15,000; 150 up to
    20,000; 200 above."""
    g = float(gross)
    if g <= 15000:
        return 0
    return 150 if g <= 20000 else 200


def hr_payslip_figures(earnings, pt=0, tds=0, other=0, working_days=0, public_holidays=0, days_present=0) -> dict:
    """Pay is the full monthly amount; attendance is shown, not prorated.
    Gross = sum of earnings; Net = Gross - deductions."""
    shown = [(n, int(round(a))) for n, a in earnings if int(round(a))]
    deductions = [("Professional Tax (PT)", int(round(pt))),
                  ("Tax Deducted at Source (TDS)", int(round(tds))),
                  ("Other Deductions (Loans, etc.)", int(round(other)))]
    gross = sum(a for _, a in shown)
    total_d = sum(a for _, a in deductions)
    return {"earnings": shown, "deductions": deductions, "gross": gross,
            "total_deductions": total_d, "net": gross - total_d,
            "effective": min(working_days, days_present + public_holidays)}


# ── Employee ids and offer-letter references ───────────────────────────────
HR_EMP_PREFIX = "TLI-"
HR_EMP_FIRST = 9       # TLI-08 is already in use, so new ids start at TLI-09


def hr_next_emp_id(existing_ids) -> str:
    nums = []
    for i in existing_ids:
        m = _re.fullmatch(r"TLI-(\d+)", str(i).strip(), flags=_re.I)
        if m:
            nums.append(int(m.group(1)))
    return f"{HR_EMP_PREFIX}{max(nums + [HR_EMP_FIRST - 1]) + 1:02d}"


def hr_financial_year(d: date) -> str:
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}-{str(y + 1)[-2:]}"


def hr_next_offer_ref(existing_refs, on: date) -> str:
    prefix = f"TLIS/HR/OL/{hr_financial_year(on)}/"
    nums = []
    for r in existing_refs:
        r = str(r).strip()
        if r.startswith(prefix) and r[len(prefix):].isdigit():
            nums.append(int(r[len(prefix):]))
    return prefix + f"{max(nums + [0]) + 1:03d}"


# Google Sheets turns "012345678901" into the number 12345678901, and shows
# long ones in scientific notation. A leading '#' keeps account and PF numbers text.
def hr_guard(v) -> str:
    v = str(v or "").strip()
    return ("#" + v) if v and not v.startswith("#") else v


def hr_unguard(v) -> str:
    return str(v or "").strip().lstrip("#")


# ── Roles ──────────────────────────────────────────────────────────────────
_HR_SCHED_FIELD = ("Work follows the project's deployment windows. Installation is paused from the 28th to the "
                "3rd of each month for the utility's meter reading cycle; weekend work may be required "
                "during active deployment.")
_HR_SCHED_OFFICE = "Working days and hours follow the company's schedule and may vary with project requirements."

HR_DEFAULT_ROLES = {
    "Site Supervisor": {
        "duties": [
            "Lead the installation team on site and allocate daily work to technicians.",
            "Plan meter stock, coordinate collection from the warehouse, and share the bill and e-waybill after every trip.",
            "Assign meters and other assets to individual technicians, and keep a documented record.",
            "Ensure new meters are stored securely and old meters are handed over to the designated substation daily.",
            "Check quality: phase and neutral connections, installation photos and readings in the app, legible "
            "change slips, and serial marking on old meters.",
            "Recover enclosure boxes for the lineman at month end; authorise vehicle fuel and submit receipts.",
        ],
        "schedule": _HR_SCHED_FIELD,
    },
    "Technician (Installer)": {
        "duties": [
            "Install smart meters as assigned, with phase and neutral connections executed correctly.",
            "Upload clear meter installation photos and enter final index readings accurately in the tracking app.",
            "Write the change slip fully and legibly, and mark the serial number and change slip ID on each old meter.",
            "Store new meters securely and hand over old meters to the designated substation by the end of each day.",
            "Collect and store plastic enclosure boxes; do not sell or dispose of them.",
            "Do not change burnt meters; report them to the supervisor. Take proper care of the company vehicle.",
        ],
        "schedule": _HR_SCHED_FIELD,
    },
    "Junior Engineer - Operations": {
        "duties": [
            "Monitor daily installation progress against targets and report it to management.",
            "Upload the daily progress data to the tracker and keep installation, material and expense records accurate.",
            "Coordinate with supervisors on manpower, stock and vehicle requirements.",
            "Follow up quality issues raised by QC or the client until they are closed.",
            "Prepare daily and monthly operations reports.",
        ],
        "schedule": _HR_SCHED_FIELD,
    },
    "Store Keeper": {
        "duties": [
            "Receive material, verify quantities against the bill and e-waybill, and record each inward with its MRN.",
            "Issue meters to supervisors and technicians against a signed record, and keep site-wise 1PH and 3PH stock.",
            "Receive old meters and returned or ageing material, and update stock the same day.",
            "Store plastic enclosure boxes and hand them to the concerned lineman at month end.",
            "Report the stock position and any shortage, loss or damage to management daily.",
        ],
        "schedule": _HR_SCHED_OFFICE,
    },
    "MIS Executive": {
        "duties": [
            "Process the daily progress file and update installation records in the tracker.",
            "Maintain installer, supervisor and site-wise records, and verify them against uploads.",
            "Prepare daily and monthly reports on installations, productivity and stock.",
            "Check data for duplicates and mismatches, and correct them with the supervisors concerned.",
            "Maintain the records needed for billing and payments.",
        ],
        "schedule": _HR_SCHED_OFFICE,
    },
    "Liaison Executive": {
        "duties": [
            "Coordinate with section offices and linemen for smooth installation in the assigned sections.",
            "Keep a record of installations by section code and the lineman mapped to each.",
            "Resolve issues raised by sections, consumers or the utility, and escalate where needed.",
            "Prepare the monthly liaisoning statement for lineman payments.",
        ],
        "schedule": _HR_SCHED_OFFICE,
    },
}


# ── Offer letter content (one source for PDF and Word) ─────────────────────
def _hr_first_name(name: str) -> str:
    toks = name.split()
    return toks[0] if toks and len(toks[0].rstrip(".")) > 1 else name


def _hr_offer_content(*, name, salutation, designation, place, joining, monthly_salary, letter_date, ref_no,
                   duties, schedule, additional, project, signatory):
    annual = monthly_salary * 12
    who = f"{salutation} {name}".strip()
    for_project = f" for the {project}" if project else ""
    return {
        "ref": ref_no, "date": letter_date.strftime("%d %B %Y"), "who": who,
        "subject": f"Offer of Employment - {designation}",
        "greeting": f"Dear {_hr_first_name(name)},",
        "intro": f"We are pleased to offer you the position of {designation} with {HR_COMPANY}{for_project}, "
                 f"on the terms below.",
        "terms": [
            ("Designation", designation),
            ("Place of Work", place),
            ("Date of Joining", joining.strftime("%d %B %Y")),
            ("Monthly Gross Salary", f"Rs. {hr_inr(monthly_salary)} per month "
                                     f"({hr_amount_in_words(monthly_salary).title()})"),
            ("Annual CTC", f"Rs. {hr_inr(annual)} per annum ({hr_amount_in_words(annual).title()})"),
        ],
        "comp": "Your salary is paid monthly into your bank account on or before the 5th of the following "
                "month, subject to statutory deductions as applicable (professional tax and, where applicable, TDS).",
        "duties": [d.strip() for d in duties if d.strip()],
        "schedule": (schedule or "").strip(),
        "additional": (additional or "").strip(),
        "docs": "Educational certificates; ID proof (Aadhaar, Voter ID or Driving Licence); PAN card; two "
                "passport-size photographs; residence proof (temporary and permanent); bank account details.",
        "closing": "This offer is subject to verification of these documents. Please sign and return a copy as "
                   "your acceptance by your date of joining. We look forward to having you on the team.",
        "signatory": signatory,
    }


# ── PDF ────────────────────────────────────────────────────────────────────
class _HRPdf(FPDF):
    def __init__(self, logo_bytes):
        super().__init__(format="A4")
        self.logo = logo_bytes
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(18, 14, 18)
        self.alias_nb_pages()

    def header(self):
        self.image(io.BytesIO(self.logo), x=18, y=10, h=16)
        self.set_xy(60, 11)
        self.set_font("Helvetica", "B", 11.5)
        self.set_text_color(*HR_INK)
        self.cell(0, 5.5, HR_COMPANY_CAPS, align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 8.2)
        self.set_text_color(*HR_GREY_500)
        for line in (HR_ADDRESS_1, HR_ADDRESS_2, f"Ph: {HR_PHONE}   |   {HR_EMAIL}"):
            self.set_x(60)
            self.cell(0, 4.1, _hr_t(line), align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*HR_GREY_300)
        self.set_line_width(0.4)
        self.line(18, 30.5, 192, 30.5)
        self.set_y(36)

    def footer(self):
        self.set_y(-14)
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(*HR_GREY_500)
        self.cell(0, 6, f"{HR_COMPANY}   |   Page {self.page_no()} of {{nb}}", align="C")


def _hr_pdf_heading(pdf, title):
    pdf.ln(1.8)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*HR_GREY_700)
    pdf.cell(0, 5.5, title.upper(), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*HR_GREY_300)
    pdf.set_line_width(0.2)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(1.6)
    pdf.set_text_color(*HR_INK)


def _hr_pdf_para(pdf, text, size=9.6, h=4.9):
    pdf.set_font("Helvetica", "", size)
    pdf.set_text_color(*HR_INK)
    pdf.multi_cell(0, h, _hr_t(text), align="L", new_x="LMARGIN", new_y="NEXT")


def _hr_pdf_bullets(pdf, items, size=9.4):
    pdf.set_font("Helvetica", "", size)
    pdf.set_text_color(*HR_INK)
    for it in items:
        y = pdf.get_y()
        pdf.set_fill_color(*HR_GREY_500)
        pdf.ellipse(20.4, y + 1.9, 1.2, 1.2, style="F")
        pdf.set_x(24)
        pdf.multi_cell(0, 4.6, _hr_t(it), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(0.3)


def _hr_pdf_kv_row(pdf, label, value, label_w, fill):
    """One bordered row; the value may wrap onto several lines."""
    x, y = pdf.l_margin, pdf.get_y()
    total = pdf.w - pdf.l_margin - pdf.r_margin
    vw = total - label_w
    pdf.set_font("Helvetica", "", 9.5)
    lines = pdf.multi_cell(vw - 3, 4.8, _hr_t(value), dry_run=True, output="LINES")
    h = max(6.6, len(lines) * 4.8 + 2.0)
    pdf.set_fill_color(*fill)
    pdf.rect(x, y, total, h, style="F")
    pdf.set_draw_color(*HR_GREY_300)
    pdf.set_line_width(0.2)
    pdf.line(x, y + h, x + total, y + h)
    pdf.set_xy(x + 2, y + 1.0)
    pdf.set_font("Helvetica", "B", 9.2)
    pdf.set_text_color(*HR_GREY_500)
    pdf.cell(label_w - 2, 4.8, _hr_t(label))
    pdf.set_xy(x + label_w + 1, y + 1.0)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(*HR_INK)
    pdf.multi_cell(vw - 3, 4.8, _hr_t(value), new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(y + h)


def _hr_offer_pdf(c, logo) -> bytes:
    pdf = _HRPdf(logo)
    pdf.add_page()
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(*HR_GREY_500)
    pdf.cell(95, 5, _hr_t(f"Ref: {c['ref']}"))
    pdf.cell(0, 5, f"Date: {c['date']}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_text_color(*HR_INK)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 5, "To,", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 10.5)
    pdf.cell(0, 5.5, _hr_t(c["who"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 10.5)
    pdf.cell(0, 6, _hr_t(f"Subject: {c['subject']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1.5)
    _hr_pdf_para(pdf, c["greeting"])
    pdf.ln(1)
    _hr_pdf_para(pdf, c["intro"])
    pdf.ln(2)
    for i, (k, v) in enumerate(c["terms"]):
        _hr_pdf_kv_row(pdf, k, v, 46, HR_GREY_100 if i % 2 == 0 else HR_WHITE)

    _hr_pdf_heading(pdf, "Compensation")
    _hr_pdf_para(pdf, c["comp"])
    if c["duties"]:
        _hr_pdf_heading(pdf, "Role and Responsibilities")
        _hr_pdf_bullets(pdf, c["duties"])
    if c["schedule"]:
        _hr_pdf_heading(pdf, "Working Schedule")
        _hr_pdf_para(pdf, c["schedule"], size=9.4, h=4.8)
    if c["additional"]:
        _hr_pdf_heading(pdf, "Additional Terms")
        _hr_pdf_para(pdf, c["additional"], size=9.4, h=4.8)
    _hr_pdf_heading(pdf, "Documents Required on Joining")
    _hr_pdf_para(pdf, c["docs"], size=9.4, h=4.8)
    pdf.ln(2)
    _hr_pdf_para(pdf, c["closing"])

    # Signatures: left blank for a wet signature and the company seal.
    # Keep the block whole, but move it to a new page only when it genuinely
    # won't fit under the text. A fixed cut-off pushed it over even with room
    # to spare. The block is 20 mm plus the signing space.
    gap = 20 if (c.get("signature") or c.get("stamp")) else 17
    if pdf.get_y() + 20 + gap + 1 > pdf.page_break_trigger:
        pdf.add_page()
    pdf.ln(4)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(*HR_INK)
    pdf.cell(95, 5, f"For {HR_COMPANY}")
    pdf.cell(0, 5, "Accepted by", new_x="LMARGIN", new_y="NEXT")
    line_y = pdf.get_y() + gap
    # Drawn before the line, so the line and name sit on top as on paper; the
    # seal straddles the line beside the signature.
    if c.get("signature"):
        pdf.image(io.BytesIO(c["signature"]), x=19, y=line_y - 10.5, h=10)
    if c.get("stamp"):
        pdf.image(io.BytesIO(c["stamp"]), x=65, y=line_y - 17, h=23)   # clear of the signature
    pdf.set_y(line_y)
    pdf.set_draw_color(*HR_GREY_500)
    pdf.set_line_width(0.2)
    pdf.line(18, pdf.get_y(), 78, pdf.get_y())
    pdf.line(113, pdf.get_y(), 173, pdf.get_y())
    pdf.ln(1.5)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(95, 5, _hr_t(c["signatory"]))
    pdf.cell(0, 5, _hr_t(c["who"]), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8.8)
    pdf.set_text_color(*HR_GREY_500)
    pdf.cell(95, 4.5, "Authorized Signatory")
    pdf.cell(0, 4.5, "Date:", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


# ── Payslip content ────────────────────────────────────────────────────────
def _hr_payslip_content(*, month_label, name, salutation, emp_id, designation, location, earnings,
                     working_days, public_holidays, days_present, pt, tds, other,
                     bank, account, pan, pf, remarks):
    f = hr_payslip_figures(earnings, pt, tds, other, working_days, public_holidays, days_present)
    return {
        "title": f"PAYSLIP - {month_label.upper()}",
        "left": [("Name", f"{salutation} {name}".strip()), ("Emp ID", emp_id), ("Designation", designation),
                 ("Location", (location or "").upper()), ("Bank", bank or "-"), ("Account Number", account or "-")],
        "right": [("Working Days", working_days), ("Public Holidays", public_holidays),
                  ("Days Present", days_present), ("Effective Days", f["effective"]),
                  ("Income Tax PAN", pan or "-"), ("PF Number", pf or "-")],
        "f": f, "words": hr_amount_in_words(f["net"]), "remarks": remarks or "-",
    }


def _hr_payslip_pdf(c, logo) -> bytes:
    f = c["f"]
    pdf = _HRPdf(logo)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(*HR_INK)
    pdf.cell(0, 8, c["title"], align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*HR_GREY_500)
    pdf.set_line_width(0.3)
    pdf.line(18, pdf.get_y() + 0.5, 192, pdf.get_y() + 0.5)
    pdf.ln(5)

    pdf.set_draw_color(*HR_GREY_300)
    pdf.set_line_width(0.2)
    for (lk, lv), (rk, rv) in zip(c["left"], c["right"]):
        for k, v, wk, wv in ((lk, lv, 30, 58), (rk, rv, 38, 48)):
            pdf.set_font("Helvetica", "B", 9)
            pdf.set_text_color(*HR_GREY_500)
            pdf.set_fill_color(*HR_GREY_100)
            pdf.cell(wk, 7, "  " + k, border="B", fill=True)
            pdf.set_font("Helvetica", "", 9)
            pdf.set_text_color(*HR_INK)
            pdf.cell(wv, 7, " " + _hr_t(v), border="B")
        pdf.ln(7)
    pdf.ln(5)

    W = (64, 23, 64, 23)
    pdf.set_fill_color(*HR_GREY_200)
    pdf.set_text_color(*HR_INK)
    pdf.set_font("Helvetica", "B", 9)
    for w, t, a in zip(W, ("EMOLUMENTS", "AMOUNT Rs.", "DEDUCTIONS", "AMOUNT Rs."), ("L", "R", "L", "R")):
        pdf.cell(w, 8, ("  " + t) if a == "L" else (t + "  "), align=a, fill=True, border="B")
    pdf.ln(8)
    rows = max(len(f["earnings"]), len(f["deductions"]))
    pdf.set_font("Helvetica", "", 9)
    show = lambda v: "" if v is None else (hr_inr(v) if v else "-")
    for i in range(rows):
        e = f["earnings"][i] if i < len(f["earnings"]) else ("", None)
        d = f["deductions"][i] if i < len(f["deductions"]) else ("", None)
        pdf.set_text_color(*HR_INK)
        pdf.cell(W[0], 7, "  " + _hr_t(e[0]), border="B")
        pdf.cell(W[1], 7, show(e[1]) + "  ", align="R", border="B")
        pdf.cell(W[2], 7, "  " + _hr_t(d[0]), border="B")
        pdf.cell(W[3], 7, show(d[1]) + "  ", align="R", border="B")
        pdf.ln(7)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_fill_color(*HR_GREY_100)
    pdf.cell(W[0], 8, "  GROSS PAY", fill=True)
    pdf.cell(W[1], 8, hr_inr(f["gross"]) + "  ", align="R", fill=True)
    pdf.cell(W[2], 8, "  TOTAL DEDUCTIONS", fill=True)
    pdf.cell(W[3], 8, hr_inr(f["total_deductions"]) + "  ", align="R", fill=True)
    pdf.ln(12)

    # Net pay: one bordered, lightly tinted block.
    x, y = 18, pdf.get_y()
    pdf.set_fill_color(*HR_GREY_100)
    pdf.set_draw_color(*HR_GREY_500)
    pdf.set_line_width(0.3)
    pdf.rect(x, y, 174, 20, style="DF")
    pdf.set_xy(x + 3, y + 2)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(*HR_GREY_700)
    pdf.cell(60, 8, "NET PAY")
    pdf.set_font("Helvetica", "B", 14)
    pdf.set_text_color(*HR_INK)
    pdf.cell(108, 8, f"Rs. {hr_inr(f['net'])}", align="R")
    pdf.set_xy(x + 3, y + 12)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(*HR_GREY_700)
    pdf.cell(168, 6, c["words"])
    pdf.set_y(y + 26)

    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*HR_GREY_500)
    pdf.cell(20, 6, "Remarks:")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*HR_INK)
    pdf.cell(0, 6, _hr_t(c["remarks"]), new_x="LMARGIN", new_y="NEXT")

    pdf.ln(22)
    line_y = pdf.get_y()
    if c.get("stamp"):
        pdf.image(io.BytesIO(c["stamp"]), x=107, y=line_y - 17, h=23)
    if c.get("signature"):
        pdf.image(io.BytesIO(c["signature"]), x=138.5, y=line_y - 10.5, h=10)
    pdf.set_draw_color(*HR_GREY_500)
    pdf.set_line_width(0.2)
    pdf.line(132, pdf.get_y(), 192, pdf.get_y())
    pdf.ln(1.5)
    pdf.set_x(132)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(*HR_INK)
    pdf.cell(60, 5, "Authorized Signatory", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)
    pdf.set_font("Helvetica", "I", 7.8)
    pdf.set_text_color(*HR_GREY_500)
    pdf.cell(0, 5, "This is a computer-generated payslip.", align="C")
    return bytes(pdf.output())


# ── Word helpers ───────────────────────────────────────────────────────────
# python-docx appends unknown children at the end, which breaks the schema's
# element order. insert_element_before() places each one correctly.
_HR_TC_AFTER_BORDERS = ("w:shd", "w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark")
_HR_TC_AFTER_SHD = _HR_TC_AFTER_BORDERS[1:]
_HR_P_AFTER_PBDR = ("w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap", "w:overflowPunct",
                 "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi", "w:adjustRightInd",
                 "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents",
                 "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment", "w:textboxTightWrap",
                 "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange")


def _hr_dx_shade(cell, rgb):
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:shd")):
        tcPr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")          # "clear", never "solid" (solid renders black)
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), _hr_hex(rgb))
    tcPr.insert_element_before(shd, *_HR_TC_AFTER_SHD)


def _hr_dx_cell_borders(cell, **sides):
    """sides: top/left/bottom/right = (eighths of a point, rgb)."""
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:tcBorders")):
        tcPr.remove(old)
    b = OxmlElement("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        if side in sides:
            sz, rgb = sides[side]
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), _hr_hex(rgb))
            b.append(el)
    tcPr.insert_element_before(b, *_HR_TC_AFTER_BORDERS)


def _hr_dx_par_bottom_border(p, rgb, sz=4):
    pPr = p._p.get_or_add_pPr()
    pb = OxmlElement("w:pBdr")
    el = OxmlElement("w:bottom")
    el.set(qn("w:val"), "single")
    el.set(qn("w:sz"), str(sz))
    el.set(qn("w:space"), "1")
    el.set(qn("w:color"), _hr_hex(rgb))
    pb.append(el)
    pPr.insert_element_before(pb, *_HR_P_AFTER_PBDR)


def _hr_dx_table(container, rows, cols, widths_mm, in_header=False):
    """Fixed-width table, no borders of its own, tight cell margins. Widths go
    on both the grid columns and every cell (Word and LibreOffice both need it)."""
    t = container.add_table(rows, cols, Mm(sum(widths_mm))) if in_header else container.add_table(rows=rows, cols=cols)
    t.autofit = False
    tblPr = t._tbl.tblPr
    tblW = tblPr.find(qn("w:tblW"))
    if tblW is None:
        tblW = OxmlElement("w:tblW")
        tblPr.append(tblW)
    tblW.set(qn("w:type"), "dxa")
    tblW.set(qn("w:w"), str(int(sum(widths_mm) * 56.7)))
    mar = OxmlElement("w:tblCellMar")
    for side, w in (("top", 40), ("left", 90), ("bottom", 40), ("right", 90)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(w))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    tblPr.insert_element_before(mar, "w:tblLook", "w:tblCaption", "w:tblDescription", "w:tblPrChange")
    for i, w in enumerate(widths_mm):
        t.columns[i].width = Mm(w)
        for r in t.rows:
            r.cells[i].width = Mm(w)
    return t


def _hr_dx_text(target, text, *, bold=False, size=9.5, rgb=HR_INK, align=None, italic=False, before=1.5, after=1.5,
             left=None, right=None):
    """Write into a cell's first paragraph, or into a paragraph directly."""
    p = target.paragraphs[0] if hasattr(target, "paragraphs") else target
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
    if left is not None:
        p.paragraph_format.left_indent = Mm(left)
    if right is not None:
        p.paragraph_format.right_indent = Mm(right)
    if align is not None:
        p.alignment = align
    r = p.add_run(str(text))
    r.bold, r.italic = bold, italic
    r.font.size = Pt(size)
    r.font.color.rgb = RGBColor(*rgb)
    return p


def _hr_dx_small_run(p, text, size, rgb):
    r = p.add_run(text)
    r.font.size, r.font.color.rgb = Pt(size), RGBColor(*rgb)
    return r


def _hr_dx_field(p, instr, size, rgb):
    """A page-number field. Every part is its own formatted run: a field's
    result takes the formatting of its run, and one shared run rendered the
    number at the body size."""
    for kind in ("begin", "instr", "separate", "text", "end"):
        r = _hr_dx_small_run(p, "", size, rgb)
        if kind == "instr":
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = f" {instr} "
        elif kind == "text":
            el = OxmlElement("w:t")
            el.text = "1"
        else:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        r._r.append(el)


def _hr_dx_spacer(doc, pts):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    p.paragraph_format.line_spacing = Pt(pts)


def _hr_dx_base(logo):
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Arial"
    st.font.size = Pt(10)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
    st.paragraph_format.space_after = Pt(3)
    st.paragraph_format.line_spacing = 1.08
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(18)
    sec.top_margin, sec.bottom_margin = Mm(38), Mm(20)
    sec.header_distance, sec.footer_distance = Mm(9), Mm(9)
    doc.core_properties.author = HR_COMPANY
    doc.core_properties.title = "HR document"
    zoom = doc.settings.element.find(qn("w:zoom"))   # python-docx's template omits the required percent
    if zoom is not None:
        zoom.set(qn("w:percent"), "100")

    # Letterhead: logo left, company details right, a hairline underneath.
    hdr = sec.header
    hdr.is_linked_to_previous = False
    t = _hr_dx_table(hdr, 1, 2, (40, 134), in_header=True)
    left, right = t.rows[0].cells
    left.paragraphs[0].add_run().add_picture(io.BytesIO(logo), height=Mm(15))
    left.paragraphs[0].paragraph_format.space_after = Pt(0)
    _hr_dx_text(right, HR_COMPANY_CAPS, bold=True, size=11.5, align=WD_ALIGN_PARAGRAPH.RIGHT, before=0, after=1)
    for line in (HR_ADDRESS_1, HR_ADDRESS_2, f"Ph: {HR_PHONE}   |   {HR_EMAIL}"):
        _hr_dx_text(right.add_paragraph(), line, size=8.2, rgb=HR_GREY_500, align=WD_ALIGN_PARAGRAPH.RIGHT,
                 before=0, after=0)
    rule = hdr.paragraphs[0]               # python-docx starts the header with one paragraph
    rule._p.addprevious(t._tbl)            # table first, the hairline paragraph after it
    rule.paragraph_format.space_before, rule.paragraph_format.space_after = Pt(2), Pt(0)
    rule.add_run("").font.size = Pt(2)
    _hr_dx_par_bottom_border(rule, HR_GREY_300, 6)

    ft = sec.footer
    ft.is_linked_to_previous = False
    p = ft.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for txt, fld in ((f"{HR_COMPANY}   |   Page ", None), ("", "PAGE"), (" of ", None), ("", "NUMPAGES")):
        if fld:
            _hr_dx_field(p, fld, 7.5, HR_GREY_500)
        else:
            _hr_dx_small_run(p, txt, 7.5, HR_GREY_500)

    body = doc.element.body                # drop any starting paragraph
    for para in list(body.findall(qn("w:p"))):
        body.remove(para)
    return doc


def _hr_dx_heading(doc, title):
    p = doc.add_paragraph()
    _hr_dx_par_bottom_border(p, HR_GREY_300, 4)
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(9), Pt(3)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(title.upper())
    r.bold, r.font.size, r.font.color.rgb = True, Pt(9), RGBColor(*HR_GREY_700)


def _hr_dx_para(doc, text, size=9.6, rgb=HR_INK, bold=False, before=0, after=3, keep_next=False, align=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
    p.paragraph_format.keep_with_next = keep_next
    if align is not None:
        p.alignment = align
    r = p.add_run(text)
    r.font.size, r.bold, r.font.color.rgb = Pt(size), bold, RGBColor(*rgb)
    return p


def _hr_offer_docx(c, logo) -> bytes:
    doc = _hr_dx_base(logo)
    p = doc.add_paragraph()
    p.paragraph_format.tab_stops.add_tab_stop(Mm(174), alignment=WD_TAB_ALIGNMENT.RIGHT)
    r = p.add_run(f"Ref: {c['ref']}\tDate: {c['date']}")
    r.font.size, r.font.color.rgb = Pt(9.5), RGBColor(*HR_GREY_500)
    _hr_dx_para(doc, "To,", 10, before=4, after=0)
    _hr_dx_para(doc, c["who"], 10.5, bold=True, after=6)
    _hr_dx_para(doc, f"Subject: {c['subject']}", 10.5, bold=True, after=5)
    _hr_dx_para(doc, c["greeting"])
    _hr_dx_para(doc, c["intro"], after=5)

    t = _hr_dx_table(doc, len(c["terms"]), 2, (46, 128))
    for i, (k, v) in enumerate(c["terms"]):
        a, b = t.rows[i].cells
        for cell in (a, b):
            _hr_dx_cell_borders(cell, bottom=(4, HR_GREY_300))
            if i % 2 == 0:
                _hr_dx_shade(cell, HR_GREY_100)
        _hr_dx_text(a, k, bold=True, size=9.2, rgb=HR_GREY_500, before=2.5, after=2.5)
        _hr_dx_text(b, v, size=9.5, before=2.5, after=2.5)

    _hr_dx_heading(doc, "Compensation")
    _hr_dx_para(doc, c["comp"])
    if c["duties"]:
        _hr_dx_heading(doc, "Role and Responsibilities")
        for d in c["duties"]:
            bp = doc.add_paragraph(style="List Bullet")
            bp.paragraph_format.space_after = Pt(2)
            bp.add_run(d).font.size = Pt(9.4)
    if c["schedule"]:
        _hr_dx_heading(doc, "Working Schedule")
        _hr_dx_para(doc, c["schedule"], 9.4)
    if c["additional"]:
        _hr_dx_heading(doc, "Additional Terms")
        _hr_dx_para(doc, c["additional"], 9.4)
    _hr_dx_heading(doc, "Documents Required on Joining")
    _hr_dx_para(doc, c["docs"], 9.4)
    _hr_dx_para(doc, c["closing"], before=6, after=6, keep_next=True)

    # Signatures: blank space for a wet signature and the company seal.
    # The left cell is wide enough for the signature and seal side by side
    # (a narrower one wrapped the seal onto a second line).
    s = _hr_dx_table(doc, 4, 3, (80, 26, 68))
    s.rows[1].height, s.rows[1].height_rule = Mm(18), WD_ROW_HEIGHT.AT_LEAST
    labels = (f"For {HR_COMPANY}", "", "Accepted by")
    names = ((c["signatory"], True), ("", False), (c["who"], True))
    subs = ("Authorized Signatory", "", "Date:")
    if c.get("signature") or c.get("stamp"):
        cell = s.rows[1].cells[0]
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.BOTTOM
        sp = cell.paragraphs[0]
        sp.paragraph_format.space_before = sp.paragraph_format.space_after = Pt(0)
        # No text between the two pictures: any space, even a non-breaking
        # one, lets LibreOffice break the line and drop the seal below.
        if c.get("signature"):
            sp.add_run().add_picture(io.BytesIO(c["signature"]), height=Mm(9))
        if c.get("stamp"):
            sp.add_run().add_picture(io.BytesIO(c["stamp"]), height=Mm(20))
    for j in (0, 2):
        _hr_dx_text(s.rows[0].cells[j], labels[j], size=9.5, before=0, after=0)
        _hr_dx_cell_borders(s.rows[1].cells[j], bottom=(4, HR_GREY_500))
        _hr_dx_text(s.rows[2].cells[j], names[j][0], bold=names[j][1], size=9.5, before=2, after=0)
        _hr_dx_text(s.rows[3].cells[j], subs[j], size=8.8, rgb=HR_GREY_500, before=0, after=0)
    for row in s.rows:
        for cell in row.cells:
            for par in cell.paragraphs:
                par.paragraph_format.keep_with_next = True
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _hr_payslip_docx(c, logo) -> bytes:
    f = c["f"]
    R = WD_ALIGN_PARAGRAPH.RIGHT
    doc = _hr_dx_base(logo)
    p = _hr_dx_para(doc, c["title"], 13, bold=True, before=4, after=6, align=WD_ALIGN_PARAGRAPH.CENTER)
    _hr_dx_par_bottom_border(p, HR_GREY_500, 4)

    d = _hr_dx_table(doc, 6, 4, (32, 55, 38, 49))
    for i, ((lk, lv), (rk, rv)) in enumerate(zip(c["left"], c["right"])):
        cells = d.rows[i].cells
        for j, (txt, is_label) in enumerate(((lk, True), (lv, False), (rk, True), (rv, False))):
            _hr_dx_cell_borders(cells[j], bottom=(4, HR_GREY_300))
            if is_label:
                _hr_dx_shade(cells[j], HR_GREY_100)
            _hr_dx_text(cells[j], txt, bold=is_label, size=9, rgb=HR_GREY_500 if is_label else HR_INK,
                     before=2.5, after=2.5)
    _hr_dx_spacer(doc, 10)

    rows = max(len(f["earnings"]), len(f["deductions"]))
    t = _hr_dx_table(doc, rows + 2, 4, (60, 27, 60, 27))
    for j, (txt, al) in enumerate((("EMOLUMENTS", None), ("AMOUNT Rs.", R), ("DEDUCTIONS", None), ("AMOUNT Rs.", R))):
        cell = t.rows[0].cells[j]
        _hr_dx_cell_borders(cell, bottom=(6, HR_GREY_500))
        _hr_dx_shade(cell, HR_GREY_200)
        _hr_dx_text(cell, txt, bold=True, size=9, align=al, before=3, after=3,
                 left=3 if j == 2 else None, right=2.5 if j in (1, 3) else None)
    show = lambda v: "" if v is None else (hr_inr(v) if v else "-")
    for i in range(rows):
        e = f["earnings"][i] if i < len(f["earnings"]) else ("", None)
        dd = f["deductions"][i] if i < len(f["deductions"]) else ("", None)
        cells = t.rows[i + 1].cells
        for j, (txt, al) in enumerate(((e[0], None), (show(e[1]), R), (dd[0], None), (show(dd[1]), R))):
            _hr_dx_cell_borders(cells[j], bottom=(4, HR_GREY_300))
            _hr_dx_text(cells[j], txt, size=9, align=al, before=3, after=3,
                     left=3 if j == 2 else None, right=2.5 if j in (1, 3) else None)
    cells = t.rows[rows + 1].cells
    for j, (txt, al) in enumerate((("GROSS PAY", None), (hr_inr(f["gross"]), R),
                                   ("TOTAL DEDUCTIONS", None), (hr_inr(f["total_deductions"]), R))):
        _hr_dx_shade(cells[j], HR_GREY_100)
        _hr_dx_text(cells[j], txt, bold=True, size=9.5, align=al, before=3.5, after=3.5,
                 left=3 if j == 2 else None, right=2.5 if j in (1, 3) else None)
    _hr_dx_spacer(doc, 14)

    # Net pay: a lightly tinted block with a box around it.
    n = _hr_dx_table(doc, 2, 2, (100, 74))
    box = (6, HR_GREY_500)
    _hr_dx_cell_borders(n.rows[0].cells[0], top=box, left=box)
    _hr_dx_cell_borders(n.rows[0].cells[1], top=box, right=box)
    for cell in n.rows[0].cells:
        _hr_dx_shade(cell, HR_GREY_100)
    _hr_dx_text(n.rows[0].cells[0], "NET PAY", bold=True, size=10, rgb=HR_GREY_700, before=6, after=2)
    _hr_dx_text(n.rows[0].cells[1], f"Rs. {hr_inr(f['net'])}", bold=True, size=14, align=R, before=4, after=2)
    merged = n.rows[1].cells[0].merge(n.rows[1].cells[1])
    _hr_dx_cell_borders(merged, bottom=box, left=box, right=box)
    _hr_dx_shade(merged, HR_GREY_100)
    _hr_dx_text(merged, c["words"], bold=True, size=8.5, rgb=HR_GREY_700, before=0, after=6)

    rem = doc.add_paragraph()
    rem.paragraph_format.space_before = Pt(10)
    r1 = rem.add_run("Remarks:  ")
    r1.bold, r1.font.size, r1.font.color.rgb = True, Pt(9), RGBColor(*HR_GREY_500)
    rem.add_run(c["remarks"]).font.size = Pt(9)

    sig = _hr_dx_table(doc, 2, 2, (114, 60))
    sig.rows[0].height, sig.rows[0].height_rule = Mm(20), WD_ROW_HEIGHT.AT_LEAST
    _hr_dx_cell_borders(sig.rows[0].cells[1], bottom=(4, HR_GREY_500))
    for cell, key, h, al in ((sig.rows[0].cells[0], "stamp", 20, WD_ALIGN_PARAGRAPH.RIGHT),
                             (sig.rows[0].cells[1], "signature", 9, WD_ALIGN_PARAGRAPH.CENTER)):
        if c.get(key):
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.BOTTOM
            pp = cell.paragraphs[0]
            pp.alignment = al
            pp.paragraph_format.space_before = pp.paragraph_format.space_after = Pt(0)
            pp.add_run().add_picture(io.BytesIO(c[key]), height=Mm(h))
    _hr_dx_text(sig.rows[1].cells[1], "Authorized Signatory", bold=True, size=9.5,
             align=WD_ALIGN_PARAGRAPH.CENTER, before=2, after=0)
    _hr_dx_para(doc, "This is a computer-generated payslip.", 7.8, rgb=HR_GREY_500, before=14,
             align=WD_ALIGN_PARAGRAPH.CENTER)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ── Public builders ────────────────────────────────────────────────────────
HR_MIME = {"pdf": "application/pdf",
           "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def hr_build_offer_letter(fmt, logo_bytes, *, name, designation, place, joining, monthly_salary,
                          letter_date, ref_no, salutation="Mr.", duties=(), schedule="", additional="",
                          project=HR_DEFAULT_PROJECT, signatory=HR_SIGNATORY, signature=None, stamp=None) -> bytes:
    c = _hr_offer_content(name=name, salutation=salutation, designation=designation, place=place, joining=joining,
                       monthly_salary=int(monthly_salary), letter_date=letter_date, ref_no=ref_no,
                       duties=duties, schedule=schedule, additional=additional, project=project,
                       signatory=signatory)
    c["signature"], c["stamp"] = signature, stamp
    if fmt == "docx":
        if not HR_DOCX_OK:
            raise RuntimeError("Word output needs python-docx; add it to requirements.txt.")
        return _hr_offer_docx(c, logo_bytes)
    return _hr_offer_pdf(c, logo_bytes)


def hr_build_payslip(fmt, logo_bytes, *, month_label, name, emp_id, designation, location, earnings,
                     working_days, public_holidays, days_present, pt=0, tds=0, other=0, bank="",
                     account="", pan="", pf="", remarks="", salutation="Mr.", signature=None, stamp=None) -> bytes:
    c = _hr_payslip_content(month_label=month_label, name=name, salutation=salutation, emp_id=emp_id,
                         designation=designation, location=location, earnings=earnings,
                         working_days=working_days, public_holidays=public_holidays,
                         days_present=days_present, pt=pt, tds=tds, other=other, bank=bank,
                         account=account, pan=pan, pf=pf, remarks=remarks)
    c["signature"], c["stamp"] = signature, stamp
    if fmt == "docx":
        if not HR_DOCX_OK:
            raise RuntimeError("Word output needs python-docx; add it to requirements.txt.")
        return _hr_payslip_docx(c, logo_bytes)
    return _hr_payslip_pdf(c, logo_bytes)


# ── HR: employee records, roles, and the sheet plumbing ────────────────────
HR_EMP_COLS = ["emp_id", "name", "salutation", "designation", "location", "monthly_salary",
               "joining_date", "bank", "account_no", "pan", "pf_no", "status", "offer_ref"]
HR_ROLE_COLS = ["designation", "duties", "schedule"]
HR_GUARDED = ("account_no", "pf_no", "joining_date")   # kept as text by the '#' guard


def hr_logo_bytes() -> bytes:
    return _logo_print_bytes()


@st.cache_resource(show_spinner=False)
def hr_sign_images():
    """(signature, seal) as image bytes, decoded once."""
    return base64.b64decode(HR_SIGNATURE_B64), base64.b64decode(HR_STAMP_B64)


def hr_sign_kwargs(include: bool) -> dict:
    sig, stamp = hr_sign_images()
    return {"signature": sig, "stamp": stamp} if include else {}


def hr_sheet_missing(name: str) -> bool:
    """True when the tab hasn't been created in the Google Sheet yet — so the
    HR tab can say so plainly instead of failing a save three times."""
    try:
        got = _batched(name)
    except Exception:
        return False
    return isinstance(got, str) and got == _MISSING


def hr_load_employees() -> pd.DataFrame:
    df = get_data("Employees")
    if df.empty:
        df = pd.DataFrame(columns=HR_EMP_COLS)
    df = df.copy()
    for c in HR_EMP_COLS:
        if c not in df.columns:
            df[c] = ""
    df = df[HR_EMP_COLS].astype(str)
    for c in HR_EMP_COLS:
        df[c] = df[c].str.strip().replace({"nan": "", "None": ""})
    for c in HR_GUARDED:
        df[c] = df[c].map(hr_unguard)
    df["monthly_salary"] = pd.to_numeric(df["monthly_salary"].str.replace(",", "", regex=False),
                                         errors="coerce").fillna(0).astype(int)
    df = df[(df["emp_id"] != "") | (df["name"] != "")]
    return df.reset_index(drop=True)


def hr_employees_for_sheet(df: pd.DataFrame) -> pd.DataFrame:
    out = df[HR_EMP_COLS].copy()
    for c in HR_GUARDED:
        out[c] = out[c].map(hr_guard)
    out["monthly_salary"] = out["monthly_salary"].astype(int)
    return out


def hr_prepare_saved_employees(edited: pd.DataFrame, original: pd.DataFrame) -> pd.DataFrame:
    """The Employees table as it should be saved, from the editor's output:
    ticked rows dropped, dates and numbers normalised, and each person's offer
    reference carried over from their saved record (it isn't shown in the editor)."""
    keep = edited[~edited["Delete"]].drop(columns=["Delete"]).copy()
    keep["joining_date"] = keep["joining_date"].map(
        lambda d: d.isoformat() if hasattr(d, "isoformat") and pd.notna(d) else "")
    keep["monthly_salary"] = pd.to_numeric(keep["monthly_salary"], errors="coerce").fillna(0).astype(int)
    for c in ("emp_id", "name", "designation", "location", "bank", "account_no", "pan", "pf_no",
              "salutation", "status"):
        keep[c] = keep[c].fillna("").astype(str).str.strip()
    keep["pan"] = keep["pan"].str.upper()
    keep["offer_ref"] = keep["emp_id"].map(dict(zip(original["emp_id"], original["offer_ref"]))).fillna("")
    return keep[HR_EMP_COLS].reset_index(drop=True)


def hr_save_employees(df: pd.DataFrame) -> bool:
    return safe_update("Employees", hr_employees_for_sheet(df))


def hr_add_employee(row: dict) -> bool:
    """Add one employee. Appends only that row; falls back to a full rewrite."""
    guarded = {c: (hr_guard(row.get(c, "")) if c in HR_GUARDED else row.get(c, "")) for c in HR_EMP_COLS}
    if append_rows("Employees", [guarded], HR_EMP_COLS):
        return True
    cur = hr_load_employees()
    return hr_save_employees(pd.concat([cur, pd.DataFrame([row])[HR_EMP_COLS]], ignore_index=True))


def hr_load_roles() -> dict:
    """Built-in roles, overlaid with any the user has saved or added."""
    roles = {k: {"duties": list(v["duties"]), "schedule": v["schedule"], "saved": False}
             for k, v in HR_DEFAULT_ROLES.items()}
    df = get_data("Roles")
    if not df.empty and has_col(df, "designation", "duties"):
        for _, r in df.iterrows():
            name = str(r["designation"]).strip()
            if not name or name == "nan":
                continue
            duties = [d.strip() for d in str(r["duties"]).split("\n") if d.strip()]
            sched = str(r["schedule"]).strip() if "schedule" in df.columns else ""
            roles[name] = {"duties": duties, "schedule": "" if sched == "nan" else sched, "saved": True}
    return roles


def _hr_roles_frame() -> pd.DataFrame:
    df = get_data("Roles")
    if df.empty or "designation" not in df.columns:
        return pd.DataFrame(columns=HR_ROLE_COLS)
    df = df.copy()
    for c in HR_ROLE_COLS:
        if c not in df.columns:
            df[c] = ""
    return df[HR_ROLE_COLS]


def hr_save_role(designation: str, duties_text: str, schedule: str) -> bool:
    df = _hr_roles_frame()
    df = df[df["designation"].astype(str).str.strip() != designation]
    row = pd.DataFrame([{"designation": designation, "duties": duties_text.strip(), "schedule": schedule.strip()}])
    return safe_update("Roles", pd.concat([df, row], ignore_index=True))


def hr_delete_role(designation: str) -> bool:
    df = _hr_roles_frame()
    return safe_update("Roles", df[df["designation"].astype(str).str.strip() != designation])


def hr_slug(text: str) -> str:
    return _re.sub(r"[^A-Za-z0-9]+", "_", str(text)).strip("_") or "file"


# ── Daily install calendar ─────────────────────────────────────────────────
# Reads the install log, not AnalyticsRaw: a month-long view needs full
# history, and AnalyticsRaw only holds recent uploads and is cleared by the
# end-of-day reset.
# Daily-volume bands for the calendar: under 100 red, 100-199 orange,
# 200-299 yellow, 300+ green. Uses the app's conditional-formatting pairs so
# the colours match the rest of the app and stay readable.
DAY_VOLUME_BANDS = (100, 200, 300)


def day_volume_colors(n: int):
    if n < DAY_VOLUME_BANDS[0]:
        return CF_RED_BG, CF_RED_FONT
    if n < DAY_VOLUME_BANDS[1]:
        return CF_ORANGE_BG, CF_ORANGE_FONT
    if n < DAY_VOLUME_BANDS[2]:
        return CF_YELLOW_BG, CF_YELLOW_FONT
    return CF_GREEN_BG, CF_GREEN_FONT


def install_log_prepared() -> pd.DataFrame:
    """The install log with what several views derive from it worked out once
    per run: _month (YYYY-MM), _phase (1PH/3PH), _section (code from the SNO)
    and _site. Five places used to re-parse every date and re-classify every
    row of the full log separately. Shared for the run — callers filter it and
    must not modify it in place."""
    key = ("install_log", _sheet_version("UploadedInstallLog"), _batch_version(), tuple(sup_scope() or ()))
    hit = _RUN_MEMO.get(key)
    if hit is not None:
        return hit
    df = get_data("UploadedInstallLog")
    if not df.empty:
        df["_month"] = (pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m")
                        if "date" in df.columns else None)
        df["_phase"] = meter_phases(df["meter_type"]) if "meter_type" in df.columns else ""
        df["_section"] = section_codes(df["sno"]) if "sno" in df.columns else "Unclassified"
        df["_site"] = (df["location"].astype(str).str.strip().replace("", "Unspecified")
                       if "location" in df.columns else "Unspecified")
    _RUN_MEMO[key] = df
    return df


def month_daily_counts(mkey: str) -> dict:
    """{date -> installs} for a calendar month."""
    df = install_log_prepared()
    if df.empty or "date" not in df.columns:
        return {}
    sub = df[df["_month"] == mkey]
    if sub.empty:
        return {}
    return sub.groupby("date").size().to_dict()


def day_section_breakup(day: str) -> pd.DataFrame:
    """Section-wise installs for one date, with the 1PH/3PH split."""
    df = install_log_prepared()
    if df.empty or "date" not in df.columns:
        return pd.DataFrame()
    sub = df[df["date"].astype(str) == str(day)].copy()
    if sub.empty:
        return pd.DataFrame()
    sub["location"] = sub["_site"]
    phase = sub["_phase"] if "meter_type" in sub.columns else ""
    sub["_1"] = (phase == "1PH").astype(int)
    sub["_3"] = (phase == "3PH").astype(int)
    out = sub.groupby("location").agg(Installs=("date", "size"), **{"1PH": ("_1", "sum"), "3PH": ("_3", "sum")}).reset_index()
    out = out.rename(columns={"location": "Section"}).sort_values("Installs", ascending=False)
    total = {"Section": "TOTAL", "Installs": int(out["Installs"].sum()),
             "1PH": int(out["1PH"].sum()), "3PH": int(out["3PH"].sum())}
    return pd.concat([out, pd.DataFrame([total])], ignore_index=True)


@st.fragment
def render_daily_calendar(mkey: str):
    """Month calendar of daily totals, and the numbers for whichever day is
    tapped (installs, installers, minimum, sites).

    A fragment: tapping a day reruns only this block, not all eight tabs."""
    counts = month_daily_counts(mkey)
    if not counts:
        st.info(f"No installs recorded in {month_label(mkey)}.")
        return

    y, m = int(mkey[:4]), int(mkey[5:])
    picked = st.session_state.get("cal_picked_day")
    if picked not in counts:
        picked = max(counts)          # default: the latest day with installs

    # Each day is a real button, so it is coloured through Streamlit's
    # per-widget class (st-key-<key>) rather than inline styles. The
    # background/text pairs are the app's conditional-formatting colours,
    # which clear the contrast bar.
    rules = []
    for dstr, n in counts.items():
        bg, fg = day_volume_colors(int(n))
        sel = ("border:2px solid var(--ink-900) !important;"
               if dstr == picked else "border:1px solid var(--hairline) !important;")
        # The day number is added ABOVE the count with ::before, because a
        # button's own label renders on a single line — date and count were
        # ending up side by side. flex-direction:column stacks them.
        rules.append(
            f'.st-key-cal_{dstr} button {{background:{bg} !important;color:{fg} !important;'
            f'{sel}display:flex !important;flex-direction:column !important;gap:1px !important;'
            f'line-height:1.15 !important;padding:7px 2px !important;min-height:0 !important;}}'
            f'.st-key-cal_{dstr} button::before {{content:"{int(dstr[-2:])}";display:block;'
            f'font-size:10.5px;font-weight:700;opacity:.75;}}'
            f'.st-key-cal_{dstr} button p {{font-size:15px !important;font-weight:800 !important;'
            f'margin:0 !important;}}')
    # On a narrow screen Streamlit stacks a row of columns vertically, which
    # turned each week into 7 full-width bars. Keep the calendar's rows
    # side-by-side and size the cells down instead.
    rules.append(
        # display:block + overflow:visible so each week row reports its real
        # height; without it the row collapsed and the tiles below were drawn
        # over the last week of the calendar.
        '[class*="st-key-calweek_"]{display:block !important;overflow:visible !important;margin-bottom:4px !important;}'
        '[class*="st-key-calweek_"] [data-testid="stHorizontalBlock"]{flex-wrap:nowrap !important;gap:3px !important;'
        'align-items:stretch !important;overflow:visible !important;}'
        '[class*="st-key-calweek_"] [data-testid="stColumn"]{flex:1 1 0 !important;min-width:0 !important;'
        'width:auto !important;overflow:visible !important;}'
        '[class*="st-key-calweek_"] [data-testid="stElementContainer"]{overflow:visible !important;}'
        '@media (max-width:640px){'
        '[class*="st-key-calweek_"] button{padding:5px 0 !important;}'
        '[class*="st-key-calweek_"] button p{font-size:12.5px !important;}'
        '[class*="st-key-calweek_"] button::before{font-size:9px !important;}'
        '.cal-empty{padding:5px 0 !important;}'
        '.cal-empty div:first-child{font-size:9px !important;}'
        '.cal-empty div:last-child{font-size:12.5px !important;}'
        '}')
    st.markdown("<style>" + "".join(rules) + "</style>", unsafe_allow_html=True)

    st.markdown(
        '<div style="display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:var(--space-2);'
        'margin-bottom:var(--space-2);">'
        + "".join(f'<div style="text-align:center;font-size:11px;font-weight:700;color:var(--ink-600);">{d}</div>'
                  for d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))
        + "</div>", unsafe_allow_html=True)

    # CSS below keys off this container, so only the calendar's rows are
    # forced to stay 7-across — every other st.columns in the app keeps
    # Streamlit's normal stacking on a phone.
    for wk, week in enumerate(calendar.Calendar(firstweekday=0).monthdayscalendar(y, m)):
        with st.container(key=f"calweek_{mkey}_{wk}"):
            cols = st.columns(7, gap="small")
            for col, dayno in zip(cols, week):
                with col:
                    if dayno == 0:
                        st.markdown("<div style='height:1px;'></div>", unsafe_allow_html=True)
                        continue
                    dstr = f"{y:04d}-{m:02d}-{dayno:02d}"
                    n = int(counts.get(dstr, 0))
                    # A day with no installs isn't clickable — there is nothing to
                    # break up, and a dead button invites a pointless rerun.
                    if n == 0:
                        # Styled like a day cell but not a button: there is no
                        # breakup to show for a day with nothing on it. A day still
                        # in the future isn't a shortfall, so it stays neutral —
                        # only days up to today count as a red zero.
                        # Today isn't a shortfall yet either — its upload may still be to come.
                        future = date(y, m, dayno) >= today_ist()
                        # A declared holiday, or a day outside the working window,
                        # isn't a shortfall either: shown neutral, holidays labelled.
                        _hol = HOLIDAYS.get(dstr)
                        off = bool(_hol) or not (WORK_DAY_START <= dayno <= WORK_DAY_END)
                        neutral = future or off
                        bg = "var(--surface-100)" if off else ("var(--surface-000)" if future else CF_RED_BG)
                        fg = "var(--ink-600)" if neutral else CF_RED_FONT
                        mark = "Hol" if _hol else "-"
                        st.markdown(
                            f'<div class="cal-empty" title="{_hol or ""}" style="text-align:center;border-radius:var(--radius-sm);'
                            f'border:1px solid var(--hairline);background:{bg};color:{fg};'
                            f'padding:7px 2px;line-height:1.15;">'
                            f'<div style="font-size:10.5px;font-weight:700;opacity:.75;">{dayno}</div>'
                            f'<div style="font-size:{"11px" if _hol else "15px"};font-weight:800;'
                            + ('opacity:.45;' if neutral and not _hol else '') +
                            f'">{mark}</div></div>',
                            unsafe_allow_html=True)
                        continue
                    # Label is the count only; the day number comes from the CSS
                    # above it (see the ::before rule).
                    if st.button(f"{n}", key=f"cal_{dstr}", width="stretch",
                                 type=("primary" if dstr == picked else "secondary"),
                                 help=f"{n} install(s) on {dstr}"):
                        # No explicit rerun: a button inside a fragment already
                        # reruns the fragment, and st.rerun(scope="fragment") is
                        # invalid on a full-script run, which is when the first
                        # click happens.
                        st.session_state["cal_picked_day"] = dstr
                        picked = dstr

    # -- The tapped day: its numbers in one compact card ---------------------
    _dm = _chart_df_daily_min(month_installations(mkey))
    _row = _dm[_dm["Day"].dt.strftime("%Y-%m-%d") == picked] if not _dm.empty else _dm
    _n = int(counts.get(picked, 0))
    _who = int(_row["Installers"].iloc[0]) if not _row.empty else 0
    _min = _who * DAILY_MIN_PER_INSTALLER
    _diff = _n - _min
    sub_hdr("calendar", datetime.strptime(picked, "%Y-%m-%d").strftime("%a %d %b"))
    render_stat_tiles([
        ("bolt", f"{_n:,}", "Installs", "that day", "normal"),
        ("users", f"{_who:,}", "Installers", "active", "normal"),
        ("target", f"{_min:,}", "Minimum", f"{DAILY_MIN_PER_INSTALLER} each", "normal"),
        ("gauge", f"{_diff:+,}" if _who else "—", "vs min", "installs",
         "danger" if _who and _diff < 0 else "normal"),
    ])
    _sec = day_section_breakup(picked)
    if not _sec.empty:
        st.caption(" · ".join(f"{r['Section']} {int(r['Installs']):,}"
                              for _, r in _sec[_sec["Section"] != "TOTAL"].iterrows()))

    # Min ignores zero days: a day nobody worked says nothing about the worst
    # day's output, and would always read 0 once the month has a gap in it.
    # Holidays are counted only up to today — a day still to come isn't a day
    # off, which is the same rule the calendar's colouring follows.
    worked = {d: int(n) for d, n in counts.items() if int(n) > 0}
    if worked:
        hi_day = max(worked, key=worked.get)
        lo_day = min(worked, key=worked.get)
        last_day_n = calendar.monthrange(y, m)[1]
        # Working days that had no installs — declared holidays and days outside
        # the working window aren't counted; they were never meant to be worked.
        missed_days = [d for d in range(1, last_day_n + 1)
                    if date(y, m, d) <= today_ist()
                    and is_working_day(date(y, m, d))
                    and int(counts.get(f"{y:04d}-{m:02d}-{d:02d}", 0)) == 0]
        _declared = sum(1 for k in HOLIDAYS if k.startswith(f"{y:04d}-{m:02d}-"))
        fmt_day = lambda ds: datetime.strptime(ds, "%Y-%m-%d").strftime("%d %b")
        render_stat_tiles([
            ("chart", f"{worked[hi_day]:,}", "Max", fmt_day(hi_day), "normal"),
            ("gauge", f"{worked[lo_day]:,}", "Min", fmt_day(lo_day), "normal"),
            ("calendar", f"{len(missed_days)}", "Missed days", "no installs",
             "danger" if missed_days else "normal"),
            ("calendar", f"{_declared}", "Holidays", "declared", "normal"),
        ])



# ── 1PH Incentive & Profit Sharing workbook ────────────────────────────────
# The approved calculator, kept as a live Excel file: the app fills in the
# inputs (installs from the install log, expense per install from the Expenses
# tab) and leaves every formula in place, so it still recalculates when you
# edit it in Excel.
INCENTIVE_OLD_UNIT_RATE_1PH = 150.0   # pre-hike rate, for the profit split
# 3PH: unit rate + survey, no tier slabs.
RATE_3PH_NEW = 200.0
RATE_3PH_OLD = 170.0
SURVEY_3PH = 15.0
# Unit rates, set in P/L → Incentive & Profit Sharing → Pricing and saved
# in Settings; the figures above are only the defaults. Read here, after
# Settings has loaded, and used by every billing figure in the app.
INCENTIVE_UNIT_RATE_1PH = float(get_setting("price_1ph_new", INCENTIVE_UNIT_RATE_1PH))
INCENTIVE_OLD_UNIT_RATE_1PH = float(get_setting("price_1ph_old", INCENTIVE_OLD_UNIT_RATE_1PH))
RATE_3PH_NEW = float(get_setting("price_3ph_new", RATE_3PH_NEW))
RATE_3PH_OLD = float(get_setting("price_3ph_old", RATE_3PH_OLD))
# Check meters: a normal install (same material, same 1PH / 3PH billing) that
# earns this much MORE per check meter, whatever its type. Billed on the same
# invoice; in profit sharing it is part of the Additional amount.
CHECK_METER_RATE = float(get_setting("check_meter_rate", 50.0))
RETENTION_PCT = float(get_setting("retention_pct", 0.15))   # held 90 days on the old base amount
GST_PCT = float(get_setting("gst_pct", 0.09))                # GST kept as profit (ITC)
PRIMARY_SPLIT = float(get_setting("primary_split", 0.50))    # Sandeep's share of the Sandeep+Raghu pool
PARTNERS = ("Sandeep", "Raghu", "Kiran", "Manju")   # first two are primary
# When an invoice is paid. Invoice dated 01.10.2026: the net (invoice less the
# 15% retention and 2% TDS) is paid by 30.10.2026; the 18% GST on 25.11.2026,
# 55 days after the invoice — 9% of it goes to the government and 9% stays
# as profit (input tax credit available); the retention after 90 days.
NET_PAY_DAYS = 29          # 01.10 -> 30.10
GST_PAY_DAYS = 55          # 01.10 -> 25.11
RETENTION_DAYS = 90
TDS_PCT = 0.02
GST_INVOICE_PCT = 0.18     # charged on the invoice; GST_PCT (9%) of it is kept
INCENTIVE_TEMPLATE_B64 = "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"


def profit_sharing_summary(installs: int, cost_per_install: float, old_rate: float,
                           new_rate: float, survey: float, retention_pct: float,
                           gst_pct: float, split: float, installs_3ph: int = 0,
                           old_rate_3ph: float = None, new_rate_3ph: float = None,
                           survey_3ph: float = None, check_meters: int = 0,
                           check_meter_rate: float = None) -> dict:
    """The Profit Sharing sheet's arithmetic, in Python, so the app can show
    the same figures the downloaded workbook will compute.

    1PH and 3PH each contribute their own old-rate revenue, price hike and
    share of the tier incentive (slabs on the combined 1PH + 3PH count). The expense per
    install applies to ALL installs, so the month's full cost is charged."""
    old3 = RATE_3PH_OLD if old_rate_3ph is None else old_rate_3ph
    new3 = RATE_3PH_NEW if new_rate_3ph is None else new_rate_3ph
    sv3 = SURVEY_3PH if survey_3ph is None else survey_3ph
    n3 = installs_3ph
    old_base_revenue = (old_rate + survey) * installs + (old3 + sv3) * n3
    expense_total = cost_per_install * (installs + n3)
    base_profit = old_base_revenue - expense_total
    # Retention: the customer holds back retention_pct of the WHOLE invoice for
    # 90 days. The part on the old base is shared by all four; the part on the
    # additional amount (new pricing + incentive) by Sandeep & Raghu. It comes
    # OUT of what is paid with the invoice — it is not extra money.
    retention = retention_pct * old_base_revenue
    gst_old = gst_pct * old_base_revenue
    price_hike = (new_rate - old_rate) * installs + (new3 - old3) * n3
    # Slabs on the combined count: the two shares add up to the incentive on 1PH + 3PH.
    tier_incentive = (calculate_1ph_incentive_billing(installs, n3)["tier_incentive"]
                      + calculate_3ph_billing(n3, installs)["tier_incentive"])
    # Check meters: Rs. CHECK_METER_RATE extra each, on the same invoice, part of
    # the Additional amount (Sandeep & Raghu), like the tier incentive.
    cm_rate = CHECK_METER_RATE if check_meter_rate is None else check_meter_rate
    check_meter_amount = cm_rate * int(check_meters or 0)
    additional = price_hike + tier_incentive + check_meter_amount
    retention_additional = retention_pct * additional
    gst_additional = gst_pct * additional

    quarter = lambda x: x / 4.0
    rows = []
    for i, name in enumerate(PARTNERS):
        primary = i < 2
        share_add = (split if i == 0 else (1 - split)) if primary else 0.0
        # Paid with the invoice: each share less the retention held on it.
        base_s, gst_s = quarter(base_profit - retention), quarter(gst_old)
        add_s, gadd_s = (additional - retention_additional) * share_add, gst_additional * share_add
        ret_old_s, ret_add_s = quarter(retention), retention_additional * share_add
        rows.append({
            "Partner": name,
            "Base Profit Share": base_s,
            "GST On Old Base": gst_s,
            "Additional (New Pricing)": add_s,
            "GST On Additional": gadd_s,
            "Payable Now": base_s + gst_s + add_s + gadd_s,
            "Retention On Old Base": ret_old_s,
            "Retention On Additional": ret_add_s,
            "Retention (after 90 days)": ret_old_s + ret_add_s,
            "Grand Total": base_s + gst_s + add_s + gadd_s + ret_old_s + ret_add_s,
        })
    return {
        "installs": installs, "cost_per_install": cost_per_install,
        "old_base_revenue": old_base_revenue, "expense_total": expense_total,
        "base_profit": base_profit, "retention": retention, "gst_old": gst_old,
        "retention_additional": retention_additional,
        "price_hike": price_hike, "tier_incentive": tier_incentive,
        "check_meters": int(check_meters or 0), "check_meter_amount": check_meter_amount,
        "additional": additional, "gst_additional": gst_additional,
        "partners": pd.DataFrame(rows),
    }


def build_incentive_workbook(mkey: str, installs: int, cost_per_install: float,
                             old_rate: float, retention_pct: float, gst_pct: float,
                             split: float, installs_3ph: int = 0, new_rate: float = None,
                             old_rate_3ph: float = None, new_rate_3ph: float = None,
                             check_meters: int = 0, check_meter_rate: float = None) -> bytes:
    """Fill the approved template's INPUT cells and hand back the workbook.
    Formulas are untouched, so Excel recalculates everything on open."""
    wb = openpyxl.load_workbook(io.BytesIO(base64.b64decode(INCENTIVE_TEMPLATE_B64)))
    calc = wb["1Ph Incentive Calc"]
    new_rate = INCENTIVE_UNIT_RATE_1PH if new_rate is None else new_rate
    old_rate_3ph = RATE_3PH_OLD if old_rate_3ph is None else old_rate_3ph
    new_rate_3ph = RATE_3PH_NEW if new_rate_3ph is None else new_rate_3ph
    calc["B5"] = new_rate                         # new unit rate
    calc["B6"] = INCENTIVE_FLAT_ADDON_1PH         # survey add-on
    calc["B7"] = installs                         # <- from Installations (as the Expenses tab)
    calc["E5"] = old_rate
    calc["E6"] = INCENTIVE_FLAT_ADDON_1PH
    calc["E7"] = installs
    calc["A3"] = f"Month: {month_label(mkey)}  |  1PH installs (Installations): {installs:,}"

    # ── 3PH: its own calculator sheet (same layout, same slabs) ──────────
    calc3 = wb.copy_worksheet(calc)
    calc3.title = "3Ph Incentive Calc"
    calc3["B5"] = new_rate_3ph
    calc3["B6"] = SURVEY_3PH
    calc3["B7"] = installs_3ph
    calc3["E5"] = old_rate_3ph
    calc3["E6"] = SURVEY_3PH
    calc3["E7"] = installs_3ph
    for ref in ("A1", "A5"):
        if isinstance(calc3[ref].value, str):
            calc3[ref] = calc3[ref].value.replace("1Ph", "3Ph").replace("1PH", "3PH")
    calc3["A3"] = f"Month: {month_label(mkey)}  |  3PH installs (Installations): {installs_3ph:,}"

    # ── Slabs on the month's TOTAL installs (1PH + 3PH) ──────────────────
    # The incentive is earned on all installs whatever their type. Each sheet
    # works the slabs on the combined count (B10) and takes its own share of
    # the incentive in B26: incentive x this type's installs / total. The two
    # shares add up to the incentive on the combined count.
    for sh, other in ((calc, "'3Ph Incentive Calc'"), (calc3, "'1Ph Incentive Calc'")):
        sh["A10"] = "Total installs for the slabs (1PH + 3PH)"
        sh["B10"] = f"=B7+{other}!$B$7"
        sh["A10"]._style = sh["A7"]._style
        sh["B10"]._style = sh["B8"]._style
        for r in range(14, 19):
            sh[f"E{r}"] = f"=MAX(0,MIN($B$10,C{r})-MIN($B$10,B{r}-1))"
        sh["A21"] = "Check: Slab installs = Total installs (1PH + 3PH)?"
        sh["B21"] = '=IF(E19=B10,"OK","MISMATCH - check slab From/To")'
        sh["A26"] = "Tiered Slab Incentive — this type's share (F19 x installs / total)"
        sh["B26"] = "=IF(B10=0,0,F19*B7/B10)"
        sh["A29"] = "Blended Cost per Install (Rs.)"
        sh["B29"] = "=IF(B7=0,0,B28/B7)"

    ps = wb["Profit Sharing"]
    # 3PH inputs beside the 1PH ones (E5:E9 were empty), linked to its sheet.
    ps["B5"] = "1PH Value"
    ps["E5"] = "3PH Value"
    ps["E6"] = "='3Ph Incentive Calc'!$B$7"
    ps["E7"] = "='3Ph Incentive Calc'!$E$5"
    ps["E8"] = "='3Ph Incentive Calc'!$B$5"
    ps["E9"] = "='3Ph Incentive Calc'!$B$6"
    for r in range(5, 10):
        ps.cell(row=r, column=5)._style = ps.cell(row=r, column=2)._style
    # The four formulas that carry install-driven amounts now add the 3PH
    # term. Everything below them — base profit, retention, GST, the
    # partner split — follows on its own.
    ps["C17"] = "=(B7+B9)*B6+(E7+E9)*E6"
    ps["B17"] = "1PH (old rate + survey) x installs + 3PH (old rate + survey) x installs"
    ps["C18"] = "=B10*(B6+E6)"
    ps["B18"] = "Expense/install x all installs (1PH + 3PH)"
    ps["C22"] = "=(B8-B7)*B6+(E8-E7)*E6"
    ps["B22"] = "1PH (new - old) x installs + 3PH (new - old) x installs"
    # Each sheet's share (B26); F19 is now the incentive on the combined count,
    # so adding the two F19s would count it twice.
    # Check meters ride with the incentive: extra per check meter, same invoice,
    # part of the Additional amount.
    _cm_rate = CHECK_METER_RATE if check_meter_rate is None else check_meter_rate
    _cm_n = int(check_meters or 0)
    ps["C23"] = f"='1Ph Incentive Calc'!$B$26+'3Ph Incentive Calc'!$B$26+{_cm_n}*{_cm_rate:g}"
    ps["B23"] = (f"Tier incentive on all installs (1PH share + 3PH share) + check meters "
                 f"({_cm_n:,} x Rs. {_cm_rate:g})")
    # Retention is held on the WHOLE invoice and comes out of what is paid
    # now: old-base part shared by all four, additional part by Sandeep & Raghu.
    ps["A11"] = "Retention % (held 90 days on the invoice value before GST, 1PH + 3PH)"
    ps["A20"] = "RETENTION Held on Old Base (90 days)"
    ps["A26"], ps["B26"], ps["C26"], ps["D26"] = (
        "RETENTION Held on Additional (90 days)", "15% x Additional Amount", "=B11*C24",
        "Sandeep & Raghu only (50/50)")
    for c in "ABCD":
        ps[f"{c}26"]._style = ps[f"{c}25"]._style
    ps["A29"] = "Base Profit Share — paid now (old pricing less retention, equal 4-way)"
    for col in "BCDE":
        ps[f"{col}29"] = "=(C19-C20)/4"
    ps["A30"] = "Retention Held — 90 days (old base equal 4-way; additional Sandeep & Raghu)"
    ps["B30"], ps["C30"] = "=C20/4+C26*B13", "=C20/4+C26*(1-B13)"
    ps["A32"] = "Additional New-Pricing Profit Share — paid now, less retention (Sandeep & Raghu only)"
    ps["B32"], ps["C32"] = "=(C24-C26)*B13", "=(C24-C26)*(1-B13)"
    ps["D41"], ps["E41"], ps["F41"], ps["G41"] = ("Retention Held (Total, Rs.)", "Kiran / Manju each (Rs.)",
                                                  "Sandeep (Rs.)", "Raghu (Rs.)")
    for c in "FG":
        ps[f"{c}41"]._style = ps["E41"]._style
    for r in range(42, 54):
        ps[f"D{r}"] = "=$C$20+$C$26"
        ps[f"E{r}"] = "=$C$20/4"
        ps[f"F{r}"] = "=$C$20/4+$C$26*$B$13"
        ps[f"G{r}"] = "=$C$20/4+$C$26*(1-$B$13)"
        for c in "FG":
            ps[f"{c}{r}"]._style = ps[f"E{r}"]._style

    ps["B10"] = round(float(cost_per_install), 2)  # <- from the Expenses tab
    ps["C10"] = f"From Money → Costs — {month_label(mkey)} total cost / install (1PH + 3PH)"
    ps["B11"] = retention_pct
    ps["B12"] = gst_pct
    ps["B13"] = split

    # Retention calendar starts at the selected month, invoiced on the 1st of
    # the next month (the sheet's own rule).
    y, m = int(mkey[:4]), int(mkey[5:])
    ps["A42"] = month_label(mkey)
    ps["B42"] = datetime(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1)
    for i in range(1, 12):
        mm, yy = (m + i - 1) % 12 + 1, y + (m + i - 1) // 12
        ps.cell(row=42 + i, column=1).value = datetime(yy, mm, 1).strftime("%b %Y")
    ps["A55"] = (f"Installs, and the expense per install, are taken from the app for "
                 f"{month_label(mkey)}. Later months in this calendar reuse the same "
                 f"figures until their actual quantities are known.")

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── Liaisoning: section codes -> lineman -> payable ────────────────────────
# Section code = the 6th and 7th digits of the Consumer No / SNO
# (6436407109849 -> "07"), the same rule the Customer Report uses. Each
# lineman covers several section codes within a section (location), and is
# paid per install in those codes.
#   Liaisoning sheet: location, section_code, lineman, rate
# One row per (location, section code): that pair is what a lineman is paid
# for, and the same code can exist under two locations.
LIAISONING_COLS = ["location", "section_code", "lineman", "rate"]


def section_key(name) -> str:
    """Match key for a section name. Install data comes from the MDM export
    ("CHITTINAGAR") while mappings are typed or picked ("Chittinagar"), and an
    exact string match silently drops the mapping — so compare on this."""
    return " ".join(str(name).strip().upper().split())


def normalize_section_code(v) -> str:
    """Section codes are always two digits. Google Sheets stores "07" as the
    NUMBER 7, so it comes back as "7" (or "7.0") and would never match the
    "07" read off a Consumer No — the mapping then looked unmapped. Normalise
    on the way in, which also repairs codes already saved that way."""
    t = str(v).strip()
    if t.endswith(".0"):
        t = t[:-2]
    return f"{int(t):02d}" if t.isdigit() and len(t) <= 2 else t


def parse_section_codes(text: str):
    """'07, 12 26' or a range '07-12' -> ['07','12',...]. Codes are the 6th and
    7th digits of a Consumer No, so they are always two digits: 7 becomes 07."""
    out, seen = [], set()
    # Close up spaces around a dash first, so "07 - 09" is one range and not
    # two separate codes with the range silently lost.
    text = _re.sub(r"\s*[-–]\s*", "-", str(text or "").strip())
    for chunk in _re.split(r"[,\s]+", text):
        if not chunk:
            continue
        rng = _re.fullmatch(r"(\d{1,2})\s*[-–]\s*(\d{1,2})", chunk)
        vals = (range(int(rng.group(1)), int(rng.group(2)) + 1) if rng
                else ([int(chunk)] if chunk.isdigit() and len(chunk) <= 2 else []))
        for v in vals:
            code = f"{v:02d}"
            if code not in seen:
                seen.add(code)
                out.append(code)
    return out


def load_liaisoning() -> pd.DataFrame:
    df = get_data("Liaisoning")
    if df.empty:
        df = pd.DataFrame(columns=LIAISONING_COLS)
    df = df.copy()
    for c in LIAISONING_COLS:
        if c not in df.columns:
            df[c] = ""
    df["rate"] = pd.to_numeric(df["rate"], errors="coerce").fillna(0.0)
    for c in ("location", "section_code", "lineman"):
        df[c] = df[c].astype(str).str.strip()
    df["section_code"] = df["section_code"].apply(normalize_section_code)
    for c in ("designation", "phone"):
        if c not in df.columns:
            df[c] = ""
        df[c] = df[c].astype(str).str.strip().replace({"nan": "", "None": ""})
    df["phone"] = df["phone"].apply(lambda v: v[:-2] if v.endswith(".0") else v)
    # Spacing tidied ("PADAMATI.  RAJESH " -> "PADAMATI. RAJESH") so one person
    # never shows up as two linemen.
    df["lineman"] = df["lineman"].apply(clean_lineman_name)
    # One spelling per lineman and per section, so neither is split in two.
    df["lineman"] = _one_spelling(df["lineman"], lineman_key)
    df["location"] = _one_spelling(df["location"], section_key)
    return df


def month_section_counts(mkey: str) -> pd.DataFrame:
    """Installs per (location, section code) for a calendar month, from the
    install log — the same ledger the Dashboard totals come from."""
    df = install_log_prepared()
    if df.empty or not has_col(df, "date", "sno"):
        return pd.DataFrame(columns=["location", "section_code", "installs"])
    df = df[df["_month"] == mkey].copy()
    if df.empty:
        return pd.DataFrame(columns=["location", "section_code", "installs"])
    df["section_code"] = df["_section"]
    df["location"] = df["_site"]
    out = df.groupby(["location", "section_code"]).size().reset_index(name="installs")
    return out.sort_values(["location", "section_code"]).reset_index(drop=True)


def liaisoning_table(mkey: str) -> pd.DataFrame:
    """Every section code worked in the month, with its lineman, rate and
    payable. Codes with no mapping yet are kept, with a blank lineman, so
    they are visible rather than silently unpaid."""
    counts = month_section_counts(mkey)
    mapping = load_liaisoning()
    if counts.empty and mapping.empty:
        return pd.DataFrame(columns=["location", "section_code", "installs", "lineman", "rate", "payable",
                                     "designation", "phone"])
    if counts.empty:
        counts = pd.DataFrame(columns=["location", "section_code", "installs"])
    # Matched on a normalised section name, so capitalisation or spacing
    # differences between the install data and the mapping can't drop a lineman.
    counts = counts.assign(_key=counts["location"].apply(section_key))
    mapping = mapping.assign(_key=mapping["location"].apply(section_key))
    # OUTER join: every MAPPED code appears even with no installs this month
    # (so the lineman list is complete), and any code with installs but no
    # mapping still shows up to be flagged.
    merged = counts.merge(mapping, on=["_key", "section_code"], how="outer", suffixes=("", "_map"))
    # Show the name as it appears in the install data, falling back to the
    # mapping's spelling for codes with no installs yet.
    merged["location"] = merged["location"].fillna(merged.get("location_map"))
    _pref = dict(zip(counts["_key"], counts["location"]))
    merged["location"] = merged["_key"].map(_pref).fillna(merged["location"])
    merged["installs"] = pd.to_numeric(merged["installs"], errors="coerce").fillna(0).astype(int)
    merged["lineman"] = merged["lineman"].fillna("").astype(str)
    merged["rate"] = pd.to_numeric(merged["rate"], errors="coerce").fillna(0.0)
    merged["payable"] = merged["installs"] * merged["rate"]
    for c in ("designation", "phone"):
        merged[c] = merged[c].fillna("").astype(str) if c in merged.columns else ""
    cols = ["location", "section_code", "installs", "lineman", "rate", "payable", "designation", "phone"]
    return merged[cols].sort_values(["location", "section_code"]).reset_index(drop=True)


# ── Liaisoning: linemen list upload, spelling checks, format migration ──────
# The Liaisoning sheet gained two columns: designation and phone. Older sheets
# (location, section_code, lineman, rate) are read as-is — the new columns come
# back blank — and are rewritten in the new layout once, keeping every row.
LIAISONING_EXTRA_COLS = ["designation", "phone"]
LIAISONING_ALL_COLS = LIAISONING_COLS + LIAISONING_EXTRA_COLS


def clean_lineman_name(name) -> str:
    """Tidy spacing in a lineman's name without changing its spelling:
    'PADAMATI.  RAJESH ' -> 'PADAMATI. RAJESH', 'SK.JANI' -> 'SK. JANI'."""
    t = str(name or "").replace("\n", " ").strip()
    if t.lower() in ("nan", "none"):
        return ""
    t = _re.sub(r"\.(?=\S)", ". ", t)
    return " ".join(t.split())


def lineman_key(name) -> str:
    """Comparison key for a lineman: case, dots and spaces ignored, so
    'Padamati Rajesh', 'PADAMATI.  RAJESH ' and 'padamati.rajesh' are one person."""
    return _re.sub(r"[^A-Z0-9]", "", str(name or "").upper())


def closest_match(name, candidates, key=lineman_key, cutoff: float = 0.85):
    """The candidate that `name` is the same as, allowing for case and spacing
    (exact on the key) or a small spelling slip ('KOCHCHARLA' / 'KOCHARLA').
    Returns (candidate, 'exact'|'spelling') or (None, None)."""
    k = key(name)
    if not k:
        return None, None
    keyed = {}
    for c in candidates:
        ck = key(c)
        if ck and ck not in keyed:
            keyed[ck] = c
    if k in keyed:
        return keyed[k], "exact"
    best = _difflib.get_close_matches(k, list(keyed), n=1, cutoff=cutoff)
    if best:
        return keyed[best[0]], "spelling"
    return None, None


def clean_phone(v) -> str:
    t = str(v or "").strip()
    if t.endswith(".0"):
        t = t[:-2]
    if t.lower() in ("nan", "none"):
        return ""
    return _re.sub(r"[^\d+]", "", t)


def parse_route_codes(text):
    """Route codes as written in a department staff list: '18,34,35', '09, 10',
    '11.13,20' (a dot typed for a comma) or a range '07-12'. Returns
    (codes, skipped) — skipped holds entries that aren't section codes, like 'HV'."""
    raw = str(text or "").strip()
    if raw.lower() in ("", "nan", "none"):
        return [], []
    # 11.13 is two codes typed with a dot, not a decimal.
    raw = _re.sub(r"(?<=\d)\.(?=\d)", ",", raw)
    raw = raw.replace(";", ",").replace("/", ",").replace("&", ",")
    skipped = []
    for tok in _re.split(r"[,\s]+", _re.sub(r"\s*[-–]\s*", "-", raw)):
        if tok and not _re.fullmatch(r"\d{1,2}(-\d{1,2})?", tok):
            skipped.append(tok)
    return parse_section_codes(raw), skipped


def _staff_header(rows):
    """Find the header row of a staff list and which column holds what.
    Returns (row_index, {'name','designation','phone','codes'}) or (None, {})."""
    for i, row in enumerate(rows[:15]):
        cells = [str(c or "").strip().upper() for c in row]
        cols = {}
        for j, c in enumerate(cells):
            cc = _re.sub(r"[^A-Z ]", " ", c)
            cc = " ".join(cc.split())
            if "codes" not in cols and ("ROUTE" in cc or ("SECTION" in cc and "CODE" in cc) or cc in ("CODES", "CODE")):
                cols["codes"] = j
            elif "name" not in cols and "NAME" in cc:
                cols["name"] = j
            elif "designation" not in cols and (cc.startswith("DESIG") or cc.startswith("DIGIN") or cc.startswith("DESG") or cc == "POST"):
                cols["designation"] = j
            elif ("PH" in cc.replace(" ", "") or "PHONE" in cc or "MOBILE" in cc or "CELL" in cc):
                # Lists often have two phone columns; the first filled one is used.
                cols.setdefault("phones", []).append(j)
        if "name" in cols and "codes" in cols:
            return i, cols
    return None, {}


def staff_list_sheets(file_bytes: bytes, file_name: str) -> dict:
    """{sheet name -> rows} for every sheet that looks like a linemen list
    (has a NAME and a ROUTE/SECTION CODES column)."""
    out = {}
    if str(file_name).lower().endswith(".csv"):
        frame = pd.read_csv(io.BytesIO(file_bytes), header=None, dtype=str, keep_default_na=False)
        rows = frame.values.tolist()
        if _staff_header(rows)[0] is not None:
            out["CSV"] = rows
        return out
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        if _staff_header(rows)[0] is not None:
            out[ws.title] = rows
    return out


def staff_list_title(rows) -> str:
    """Text above the header row — e.g. 'ELECTRICAL DEPARTMENT CHITTINAGAR
    SECTION OFFICE STAFF LIST' — which usually names the section."""
    hi, _ = _staff_header(rows)
    parts = []
    for row in rows[: (hi or 0)]:
        parts += [str(c) for c in row if c not in (None, "") and str(c).strip()]
    return " ".join(parts)


def guess_section(title: str, known):
    """Section named in a staff-list title. A known section found in the title
    wins (case and spacing ignored); otherwise the word before 'SECTION'."""
    t = section_key(title)
    for k in sorted(known, key=lambda x: -len(str(x))):
        kk = section_key(k)
        if kk and _re.search(r"\b" + _re.escape(kk) + r"\b", t):
            return k
    m = _re.search(r"([A-Z][A-Z .]+?)\s+SECTION\b", t)
    if m:
        words = m.group(1).split()
        if words and words[-1] not in ("DEPARTMENT", "ELECTRICAL"):
            return words[-1].title()
    return ""


def parse_staff_rows(rows) -> pd.DataFrame:
    """Linemen rows from a staff list: name, designation, phone, codes, skipped
    (non-code entries such as 'HV'). Rows with no name are dropped; rows with
    a name but no codes are kept so they can be shown as not imported."""
    hi, cols = _staff_header(rows)
    recs = []
    if hi is None:
        return pd.DataFrame(columns=["name", "designation", "phone", "codes", "skipped"])
    for row in rows[hi + 1:]:
        def cell(k, row=row):
            j = cols.get(k)
            return row[j] if j is not None and j < len(row) else None
        nm = clean_lineman_name(cell("name"))
        if not nm or _re.fullmatch(r"[\d.\s]*", nm):
            continue
        codes, skipped = parse_route_codes(cell("codes"))
        phone = ""
        for j in cols.get("phones", []):
            phone = clean_phone(row[j]) if j < len(row) else ""
            if phone:
                break
        recs.append({"name": nm, "designation": clean_lineman_name(cell("designation")),
                     "phone": phone, "codes": codes, "skipped": skipped})
    return pd.DataFrame(recs, columns=["name", "designation", "phone", "codes", "skipped"])


def _one_spelling(series: pd.Series, keyfn, preferred: dict = None) -> pd.Series:
    """Give every value that is the same on `keyfn` one spelling: the preferred
    one if given, otherwise the first one saved. 'Jammi  Pullayya' and
    'JAMMI.PULLAYYA' are one lineman; 'Chittinagar' and 'CHITTINAGAR' one section."""
    first = {}
    for v in series:
        k = keyfn(v)
        if k and k not in first:
            first[k] = (preferred or {}).get(k, v)
    return series.map(lambda v: first.get(keyfn(v), v))


def liaisoning_frame(df: pd.DataFrame, section_names: dict = None) -> pd.DataFrame:
    """Any Liaisoning rows -> the current layout, keeping every row. Used for
    every write, so older sheets move to the new format the first time.
    `section_names` maps section_key -> the spelling to use."""
    df = df.copy()
    for c in LIAISONING_ALL_COLS:
        if c not in df.columns:
            df[c] = ""
    df["location"] = df["location"].astype(str).str.strip().replace({"nan": "", "None": ""})
    df["location"] = _one_spelling(df["location"], section_key, section_names)
    df["section_code"] = df["section_code"].apply(normalize_section_code)
    df["lineman"] = _one_spelling(df["lineman"].apply(clean_lineman_name), lineman_key)
    df["designation"] = df["designation"].apply(clean_lineman_name)
    df["phone"] = df["phone"].apply(clean_phone)
    df["rate"] = pd.to_numeric(df["rate"], errors="coerce").fillna(0.0)
    return df[LIAISONING_ALL_COLS].reset_index(drop=True)


def liaisoning_needs_migration(section_names: dict = None) -> bool:
    """True when the sheet is in the old layout, or holds the same lineman or
    section spelt more than one way."""
    raw = get_data("Liaisoning")
    if raw.empty:
        return False
    if any(c not in raw.columns for c in LIAISONING_EXTRA_COLS):
        return True
    new = liaisoning_frame(raw, section_names)
    for c in ("location", "section_code", "lineman", "designation", "phone"):
        if list(raw[c].astype(str).str.strip().replace({"nan": ""})) != list(new[c].astype(str)):
            return True
    return False


def similar_name_groups(names, keyfn=lineman_key, cutoff: float = 0.85):
    """Groups of saved names that are probably one person/place spelt two ways
    ('KOCHCHARLA. RAJESH' / 'KOCHARLA. RAJESH')."""
    names = sorted({n for n in names if str(n).strip()}, key=str.upper)
    groups, used = [], set()
    for i, a in enumerate(names):
        if a in used:
            continue
        g = [a]
        for b in names[i + 1:]:
            if b not in used and _difflib.SequenceMatcher(None, keyfn(a), keyfn(b)).ratio() >= cutoff:
                g.append(b)
        if len(g) > 1:
            used.update(g)
            groups.append(g)
    return groups


# Upper end of the "Cost At Any Install Count" slider.
EXPENSE_SLIDER_MAX = 14000

# Expense categories and types: see EXPENSE_CATEGORY_DEFAULTS / expense_registry.
# Standard per-install rates, used for any month that has no rate saved for a
# category, and offered as one click in the Per-install rates panel.
# 3PH: installer Rs. 80 + liaisoning Rs. 15 = Rs. 95.
VARIABLE_RATE_DEFAULTS = {"Installer Payment": {"1PH": 0.0, "3PH": 80.0},
                          "Liaisoning": {"1PH": 0.0, "3PH": 15.0}}
# A site needs MORE than this many installs in a calendar month to carry a
# share of the "All sites" costs.
SHARED_MIN_INSTALLS = 50


def _variable_pick(rows: pd.DataFrame, site) -> pd.DataFrame:
    """Of one type's per-install rates, the ones that apply to `site`: the
    site's own rate wins over a selected-sites rate, which wins over the All
    sites rate. site=None asks for the All sites rate."""
    if rows.empty:
        return rows
    kinds = [expense_scope(v) for v in rows["site"]]
    if site is not None:
        k = _loc_key(site)
        own = [i for i, (kd, ss) in zip(rows.index, kinds) if kd == SCOPE_SITE and _loc_key(ss[0]) == k]
        if own:
            return rows.loc[own]
        grp = [i for i, (kd, ss) in zip(rows.index, kinds)
               if kd == SCOPE_SELECTED and k in {_loc_key(x) for x in ss}]
        if grp:
            return rows.loc[grp]
    allr = [i for i, (kd, _) in zip(rows.index, kinds) if kd in (ALL_SITES, GENERAL_SITE)]
    return rows.loc[allr]


def category_rates(var_rows: pd.DataFrame, cat: str, site=None):
    """(rate per 1PH, rate per 3PH) for one per-install type in a month, for a
    site (or All sites): the saved rate that applies, else the standard rate."""
    sub = var_rows[var_rows["category"] == cat] if not var_rows.empty else var_rows
    pick = _variable_pick(sub, site) if not sub.empty else sub
    if pick.empty:               # nothing saved that applies here: the standard rate
        std = VARIABLE_RATE_DEFAULTS.get(cat, {})
        return std.get("1PH", 0.0), std.get("3PH", 0.0)
    return (float(pd.to_numeric(pick["rate_1ph"], errors="coerce").fillna(0).sum()),
            float(pd.to_numeric(pick["rate_3ph"], errors="coerce").fillna(0).sum()))


def effective_variable_rates(var_rows: pd.DataFrame, site=None):
    """(rate per 1PH, rate per 3PH) for a month, all per-install types together,
    at one site (or the All sites rate when site is None)."""
    rates = [category_rates(var_rows, cat, site) for cat in variable_types(var_rows)]
    return sum(r for r, _ in rates), sum(r for _, r in rates)


# Costs that belong to a particular vehicle: the types of a category marked
# "vehicle" (vehicle_types()).
# Costs that are usually the same every month — pre-ticked as "repeats monthly"
# so "Copy repeating costs from last month" can carry them forward.
EXPENSE_RECURRING_DEFAULT = {"Accommodation (Rent)", "Salaries", "Supervisor Salary", "Driver Salary",
                             "Godown Rent", "Vehicle Rent", "Vehicle EMI"}
EXPENSE_ITEM_HINT = {
    "Supervisor Salary": "e.g. Surendra",
    "Driver Salary": "e.g. Driver – Bolero",
    "Accommodation (Rent)": "e.g. Team room, Benz Circle",
    "Godown Rent": "e.g. Meter store",
    "Electricity / Utilities": "e.g. Godown + room power",
    "Vehicle Rent": "e.g. Hired Bolero",
    "Salaries": "e.g. Office staff",
    "Vehicle EMI": "e.g. Bolero loan EMI",
    "Vehicle Maintenance": "e.g. Service, tyres",
    "Vehicle Permits": "e.g. Permit renewal",
    "Diesel": "e.g. Fill on 12 Sep",
    "Travel": "e.g. Bus to Guntur",
    "Misc": "e.g. Stationery, impact driver, meeting snacks",
}


# ── Expense categories ────────────────────────────────────────────────────────
# Two levels: a CATEGORY (Salary, Rent, Vehicle, ...) and the TYPE saved on
# each expense (Supervisor Salary, Godown Rent, Diesel, ...). Expenses store
# the type in the `category` column, exactly as before, so every saved entry
# keeps its meaning. Custom categories and types are kept in Settings
# ("expense_categories") and added to these.
EXPENSE_CATEGORY_DEFAULTS = {
    "Fixed": [
        {"name": "Salary", "types": ["Supervisor Salary", "Driver Salary", "Salaries"], "recurring": True},
        {"name": "Material Handover", "types": ["Handover Staff Salary", "Handover Petrol Allowance"],
         "recurring": True},
        {"name": "Rent", "types": ["Accommodation (Rent)", "Godown Rent"], "recurring": True},
        {"name": "Vehicle", "types": ["Vehicle Rent", "Vehicle EMI", "Vehicle Maintenance", "Vehicle Permits",
                                      "Diesel"], "vehicle": True},
        {"name": "Utilities", "types": ["Electricity / Utilities"]},
        {"name": "Travel", "types": ["Travel"]},
        {"name": "Misc", "types": ["Misc"]},
    ],
    "Variable": [
        {"name": "Installer Payment", "types": ["Installer Payment"]},
        {"name": "Liaisoning", "types": ["Liaisoning"]},
    ],
}


def _custom_categories() -> dict:
    try:
        raw = _json.loads(str(get_setting("expense_categories", "") or "{}"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def expense_registry() -> dict:
    """{"Fixed": {category: {"types": [...], "vehicle": bool, "recurring": bool,
    "custom": bool}}, "Variable": {...}} — the defaults plus custom ones."""
    reg = {}
    custom = _custom_categories()
    for kind in ("Fixed", "Variable"):
        cats = {}
        for c in EXPENSE_CATEGORY_DEFAULTS[kind]:
            cats[c["name"]] = {"types": list(c["types"]), "vehicle": bool(c.get("vehicle")),
                               "recurring": bool(c.get("recurring")), "custom": False, "custom_types": []}
        for c in custom.get(kind, []) or []:
            name = str(c.get("name", "")).strip()
            if not name:
                continue
            e = cats.setdefault(name, {"types": [], "vehicle": bool(c.get("vehicle")),
                                       "recurring": bool(c.get("recurring")), "custom": True, "custom_types": []})
            for t in c.get("types", []) or [name]:
                t = str(t).strip()
                if t and t not in e["types"]:
                    e["types"].append(t)
                    e["custom_types"].append(t)
            if not e["types"]:
                e["types"].append(name)
        reg[kind] = cats
    return reg


def category_of(expense_type: str, kind: str = None) -> str:
    """The category an expense type belongs to; an unregistered type (saved
    before, or typed into the sheet) is its own category."""
    reg = expense_registry()
    for k in ([kind] if kind else ["Fixed", "Variable"]):
        for cat, e in reg.get(k, {}).items():
            if expense_type in e["types"]:
                return cat
    return expense_type


def vehicle_types() -> set:
    return {t for e in expense_registry()["Fixed"].values() if e["vehicle"] for t in e["types"]}


def recurring_by_default(expense_type: str) -> bool:
    if expense_type in EXPENSE_RECURRING_DEFAULT:
        return True
    for e in expense_registry()["Fixed"].values():
        if expense_type in e["types"]:
            return e["recurring"] and expense_type not in ("Vehicle Maintenance", "Vehicle Permits", "Diesel")
    return False


def variable_types(var_rows: pd.DataFrame = None) -> list:
    """Every per-install type: registered ones plus any saved under another name."""
    out = [t for e in expense_registry()["Variable"].values() for t in e["types"]]
    if var_rows is not None and not var_rows.empty:
        out += [t for t in var_rows["category"].astype(str) if t and t not in out]
    return list(dict.fromkeys(out))


def save_custom_category(kind: str, category: str, types, vehicle: bool = False, recurring: bool = False) -> bool:
    custom = _custom_categories()
    lst = custom.setdefault(kind, [])
    for c in lst:
        if str(c.get("name", "")).strip().lower() == category.strip().lower():
            c["types"] = list(dict.fromkeys(list(c.get("types", [])) + list(types)))
            break
    else:
        lst.append({"name": category.strip(), "types": list(types), "vehicle": bool(vehicle),
                    "recurring": bool(recurring)})
    return save_settings({"expense_categories": _json.dumps(custom)})


def remove_custom_type(kind: str, category: str, expense_type: str = None) -> bool:
    """Remove a custom type (or a whole custom category when expense_type is None)."""
    custom = _custom_categories()
    lst = custom.get(kind, [])
    keep = []
    for c in lst:
        if str(c.get("name", "")).strip() != category:
            keep.append(c)
            continue
        if expense_type is None:
            continue
        c["types"] = [t for t in c.get("types", []) if t != expense_type]
        if c["types"]:
            keep.append(c)
    custom[kind] = keep
    return save_settings({"expense_categories": _json.dumps(custom)})


# ── Recurring expenses ────────────────────────────────────────────────────────
# A recurring expense is entered once: it counts in its start `month` and every
# month after, up to `end_month` (blank = until stopped). A one-month expense
# (recurring = 0) counts only in its `month`. Nothing is copied month to month.
def expense_applies(month: str, end_month: str, recurring, mkey: str) -> bool:
    month, end_month = str(month).strip(), str(end_month).strip()
    if end_month in ("nan", "None"):
        end_month = ""
    if _truthy(recurring):
        return month <= mkey and (not end_month or mkey <= end_month)
    return month == mkey


def expenses_for_month(df_exp: pd.DataFrame, mkey: str) -> pd.DataFrame:
    """The expenses that count in month `mkey` (recurring ones included)."""
    if df_exp is None or df_exp.empty:
        return pd.DataFrame(columns=EXPENSE_COLS)
    mask = [expense_applies(m_, e_, r_, mkey)
            for m_, e_, r_ in zip(df_exp["month"], df_exp["end_month"], df_exp["recurring"])]
    return df_exp[pd.Series(mask, index=df_exp.index, dtype=bool)].copy()


def next_month_key(mkey: str) -> str:
    y, m = int(mkey[:4]), int(mkey[5:7])
    return f"{y + (m == 12):04d}-{1 if m == 12 else m + 1:02d}"


def migrate_legacy_expenses(df: pd.DataFrame) -> tuple:
    """Expenses saved before recurring rules: each month held its own copy of a
    repeating cost. Each unbroken run of identical monthly copies becomes ONE
    recurring expense from the run's first month — open-ended when the run
    reaches the latest month anything repeating was entered for (so it carries
    on), else ending with the run. Two identical copies in one month (two
    drivers on the same pay) stay two. Returns (df, copies, rules)."""
    df = df.copy()
    df["end_month"] = ""
    rec_mask = df["recurring"].apply(_truthy) & df["month"].astype(str).str.match(r"^\d{4}-\d{2}$")
    rec, one = df[rec_mask].copy(), df[~rec_mask].copy()
    if rec.empty:
        return df, 0, 0
    ident = ["cost_type", "category", "item", "vehicle_reg", "site", "amount", "rate_1ph", "rate_3ph"]
    rec["_site"] = rec["site"].map(expense_bucket)
    for c in ident:
        rec[c] = rec[c].astype(str) if c not in ("amount", "rate_1ph", "rate_3ph") else rec[c].astype(float)
    id_cols = [c if c != "site" else "_site" for c in ident]
    rec["_n"] = rec.groupby(id_cols + ["month"]).cumcount()
    latest = str(rec["month"].max())
    rules = []
    for _, g in rec.groupby(id_cols + ["_n"], sort=False):
        months = sorted(set(g["month"].astype(str)))
        runs, cur = [], [months[0]]
        for m_ in months[1:]:
            if m_ == next_month_key(cur[-1]):
                cur.append(m_)
            else:
                runs.append(cur)
                cur = [m_]
        runs.append(cur)
        for run in runs:
            row = g[g["month"].astype(str) == run[0]].iloc[0].copy()
            row["end_month"] = "" if run[-1] == latest else run[-1]
            rules.append(row)
    out = pd.concat([one, pd.DataFrame(rules)], ignore_index=True)
    return out.drop(columns=["_site", "_n"], errors="ignore"), len(rec), len(rules)


def carve_month(df: pd.DataFrame, eid: str, mkey: str) -> pd.DataFrame:
    """Take month `mkey` out of a recurring expense: it then runs up to the
    month before and resumes the month after (two pieces, one, or none)."""
    df = df.copy()
    row = df[df["expense_id"] == eid]
    if row.empty:
        return df
    r = row.iloc[0].copy()
    df = df[df["expense_id"] != eid]
    start, end = str(r["month"]), str(r["end_month"] or "")
    pieces = []
    if start < mkey:
        a = r.copy()
        a["end_month"] = prev_month_key(mkey)
        pieces.append(a)
    if not end or end > mkey:
        b = r.copy()
        b["month"], b["end_month"] = next_month_key(mkey), end
        b["expense_id"] = f"{r['expense_id']}b{int(time.time() * 1000) % 100000}"
        pieces.append(b)
    if pieces:
        df = pd.concat([df, pd.DataFrame(pieces)], ignore_index=True)
    return df


def stop_from_month(df: pd.DataFrame, eid: str, mkey: str) -> pd.DataFrame:
    """A recurring expense no longer counts from `mkey` on (removed entirely if
    it starts in or after `mkey`)."""
    df = df.copy()
    idx = df.index[df["expense_id"] == eid]
    if not len(idx):
        return df
    i = idx[0]
    if str(df.at[i, "month"]) >= mkey:
        return df.drop(index=i).reset_index(drop=True)
    df.at[i, "end_month"] = prev_month_key(mkey)
    return df


def new_expense_id(i: int = 0) -> str:
    return f"E{int(time.time() * 1000) + i}"


def save_expenses(df: pd.DataFrame) -> bool:
    out = df.copy()
    for c in EXPENSE_COLS:
        if c not in out.columns:
            out[c] = ""
    out["end_month"] = out["end_month"].astype(str).replace({"nan": "", "None": ""})
    return safe_update("Expenses", out[EXPENSE_COLS])


def month_key(d) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def month_label(mkey: str) -> str:
    try:
        return datetime.strptime(mkey, "%Y-%m").strftime("%b %Y")
    except Exception:
        return mkey


def normalize_reg_no(reg: str) -> str:
    """AP 16 AB-1234 / ap16ab1234 -> AP16AB1234, so one vehicle can't appear
    twice under slightly different spellings."""
    return "".join(ch for ch in str(reg).upper() if ch.isalnum())


def _truthy(v) -> bool:
    return str(v).strip().lower() in ("1", "1.0", "true", "yes")


def load_expenses(fresh: bool = False) -> pd.DataFrame:
    """The Expenses sheet, ready to use. A sheet saved before recurring rules
    (no `end_month` column) is read as rules straight away — see
    migrate_legacy_expenses — and saved that way with the next change."""
    df = (get_data_fresh if fresh else get_data)("Expenses")
    legacy = (not df.empty) and "end_month" not in df.columns
    if df.empty:
        df = pd.DataFrame(columns=EXPENSE_COLS)
    df = df.copy()
    for c in EXPENSE_COLS:
        if c not in df.columns:
            df[c] = ""
    for c in ("amount", "rate_1ph", "rate_3ph"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    df["month"] = df["month"].astype(str).str.strip()
    df["end_month"] = df["end_month"].astype(str).str.strip().replace({"nan": "", "None": ""})
    if legacy:
        df, copies, rules = migrate_legacy_expenses(df)
        _RUN_MEMO["expenses_migrated"] = (copies, rules)
    return df


def load_vehicles() -> pd.DataFrame:
    df = get_data("Vehicles")
    if df.empty:
        df = pd.DataFrame(columns=VEHICLE_COLS)
    df = df.copy()
    for c in VEHICLE_COLS:
        if c not in df.columns:
            df[c] = ""
    return df


def month_installs(df_inst: pd.DataFrame, mkey: str):
    """(1PH, 3PH) installs recorded in Installations for a calendar month."""
    if df_inst.empty or not has_col(df_inst, "date", "qty_1ph", "qty_3ph"):
        return 0, 0
    d = pd.to_datetime(df_inst["date"], errors="coerce")
    m = d.dt.strftime("%Y-%m") == mkey
    return int(safe_numeric_col(df_inst[m], "qty_1ph").sum()), int(safe_numeric_col(df_inst[m], "qty_3ph").sum())


def _variable_by_site(var: pd.DataFrame, mkey: str):
    """{site: (rate1, rate3)} for the month's sites with installs, and the
    sites' installs — per-install rates can differ by site."""
    inst = month_site_installs(mkey)
    rates = {r["site"]: effective_variable_rates(var, r["site"]) for _, r in inst.iterrows()}
    return rates, inst


def expense_summary(df_exp: pd.DataFrame, mkey: str, n_1ph: int, n_3ph: int) -> dict:
    """Fixed, variable and total cost for a month, and each per install.

    Per-install figures divide by ALL installs that month (1PH + 3PH).
    They are None when there are no installs, rather than a misleading 0.
    Variable cost uses each site's own per-install rates where they differ."""
    rows = expenses_for_month(df_exp, mkey)
    fixed = rows[rows["cost_type"] == "Fixed"]
    var = rows[rows["cost_type"] == "Variable"]

    by_cat = []
    for t, amt in fixed.groupby("category")["amount"].sum().items():
        if amt:
            by_cat.append(("Fixed", category_of(t, "Fixed"), t, float(amt)))

    site_rates, inst = _variable_by_site(var, mkey)
    per_site_ok = (not inst.empty and int(inst["n1"].sum()) == n_1ph and int(inst["n3"].sum()) == n_3ph)
    for cat in variable_types(var):
        if per_site_ok:
            amt = sum(category_rates(var, cat, r["site"])[0] * r["n1"] + category_rates(var, cat, r["site"])[1] * r["n3"]
                      for _, r in inst.iterrows())
        else:
            c1, c3 = category_rates(var, cat)
            amt = c1 * n_1ph + c3 * n_3ph
        if amt:
            by_cat.append(("Variable", category_of(cat, "Variable"), cat, float(amt)))

    fixed_total = float(fixed["amount"].sum())
    _r1, _r3 = effective_variable_rates(var)
    if per_site_ok:
        variable_total = float(sum(site_rates[r["site"]][0] * r["n1"] + site_rates[r["site"]][1] * r["n3"]
                                   for _, r in inst.iterrows()))
    else:
        variable_total = float(_r1 * n_1ph + _r3 * n_3ph)
    # Variable cost of one more install, for the target projection and the
    # slider: this month's actual mix of rates and meter types. Before any
    # installs, the All sites 1PH rate.
    n = n_1ph + n_3ph
    variable_rate = (variable_total / n) if n else _r1
    total_cost = fixed_total + variable_total
    # None (shown as "—") when there are no installs to divide by, or no costs
    # entered for the month: 0.00 would read as "these installs cost nothing".
    per = (lambda x: x / n) if (n > 0 and (not rows.empty or variable_total)) else (lambda x: None)
    return {
        "installs_1ph": n_1ph, "installs_3ph": n_3ph, "installs": n,
        "fixed_total": fixed_total, "variable_total": variable_total, "total_cost": total_cost,
        "variable_rate": variable_rate,
        "fixed_per_install": per(fixed_total), "variable_per_install": per(variable_total),
        "total_per_install": per(total_cost), "by_category": by_cat,
        "has_entries": not rows.empty,
    }


def month_installations(mkey: str) -> pd.DataFrame:
    """Installations rows for a calendar month with `_d` (date), `site` (one
    name per location) and `n1` / `n3` (whole installs). The cost model asks
    for this several times a run, so it is worked out once; callers must not
    modify it in place."""
    key = ("month_installations", mkey, _batch_version(), tuple(sup_scope() or ()))
    hit = _RUN_MEMO.get(key)
    if hit is not None:
        return hit
    df = get_data("Installations")
    if df.empty or not has_col(df, "date", "location", "qty_1ph", "qty_3ph"):
        d = pd.DataFrame(columns=["_d", "site", "n1", "n3"])
    else:
        dt = pd.to_datetime(df["date"], errors="coerce")
        m = dt.dt.strftime("%Y-%m") == mkey
        d = df[m].copy()
        d["_d"] = dt[m].dt.date
        d["site"] = d["location"].astype(str).str.strip().replace("", "Unspecified")
        # One name per location — installs arrive as "CHITTINAGAR", costs are
        # saved as "Chittinagar"; the Admin spelling (and Store-tab mappings) win.
        _canon = _canonical_locations(d["site"])
        d["site"] = d["site"].map(lambda v: _canon.get(_loc_key(v), v))
        d["n1"] = safe_numeric_col(d, "qty_1ph").astype(int)
        d["n3"] = safe_numeric_col(d, "qty_3ph").astype(int)
    _RUN_MEMO[key] = d
    return d


def month_site_installs(mkey: str) -> pd.DataFrame:
    """1PH / 3PH installs per site (Section) for a month, from Installations —
    the same figures the Dashboard reports."""
    d = month_installations(mkey)
    if d.empty:
        return pd.DataFrame(columns=["site", "n1", "n3"])
    out = d.groupby("site")[["n1", "n3"]].sum().reset_index()
    out["n1"], out["n3"] = out["n1"].astype(int), out["n3"].astype(int)
    return out


def month_check_meters(mkey: str) -> dict:
    """{site: check meters} for a calendar month, from the install log (one
    row per install; "Is Check Meter" = Yes). Sites named as the cost model
    names them."""
    key = ("month_check_meters", mkey, _batch_version(), tuple(sup_scope() or ()))
    hit = _RUN_MEMO.get(key)
    if hit is not None:
        return hit
    out = {}
    log = get_data("UploadedInstallLog")
    if not log.empty and has_col(log, "date", "check_meter"):
        dt = pd.to_datetime(log["date"], errors="coerce")
        lg = log[(dt.dt.strftime("%Y-%m") == mkey) & log["check_meter"].map(is_check_meter)]
        if "key" in lg.columns:
            lg = lg.drop_duplicates("key")
        if not lg.empty:
            loc = (lg["location"] if "location" in lg.columns else pd.Series("", index=lg.index))
            loc = loc.astype(str).str.strip().replace("", "Unspecified")
            _canon = _canonical_locations(loc)
            for v, n in loc.map(lambda v: _canon.get(_loc_key(v), v)).value_counts().items():
                out[str(v)] = int(n)
    _RUN_MEMO[key] = out
    return out


def month_billing_by_date(mkey: str) -> dict:
    """Billing for a month with the tier incentive worked out by INSTALL DATE.

    The slabs run on the month's running total (1PH + 3PH). Each day's
    installs take the next positions in that count, so the first 1,000 of the
    month earn Rs. 0 incentive and later days earn the higher slab rates. A
    day's incentive is shared equally by that day's installs, and from there
    by site and by meter type. Base rate and survey are per type as before.
    The total equals the incentive on the month's full count.

    Returns {"sites": {site: {"n1","n3","inc1","inc3","bill1","bill3","bill"}},
             "inc1", "inc3", "bill1", "bill3", "n1", "n3"}."""
    out = {"sites": {}, "inc1": 0.0, "inc3": 0.0, "bill1": 0.0, "bill3": 0.0, "n1": 0, "n3": 0,
           "cm": 0, "bill_cm": 0.0}
    d = month_installations(mkey)
    if d.empty:
        return out
    cum, inc_cum = 0, 0.0          # installs so far this month, and their incentive
    for _, g in d.sort_values("_d").groupby("_d", sort=True):
        n_day = int(g["n1"].sum() + g["n3"].sum())
        if n_day <= 0:
            continue
        inc_now = tier_slabs(cum + n_day)[0]
        per = (inc_now - inc_cum) / n_day
        cum, inc_cum = cum + n_day, inc_now
        for site, gs in g.groupby("site"):
            a1, a3 = int(gs["n1"].sum()), int(gs["n3"].sum())
            e = out["sites"].setdefault(site, {"n1": 0, "n3": 0, "inc1": 0.0, "inc3": 0.0})
            e["n1"] += a1
            e["n3"] += a3
            e["inc1"] += a1 * per
            e["inc3"] += a3 * per
    b1 = INCENTIVE_UNIT_RATE_1PH + INCENTIVE_FLAT_ADDON_1PH
    b3 = RATE_3PH_NEW + SURVEY_3PH
    # Check meters: Rs. CHECK_METER_RATE each on top, by site.
    for site, n_cm in month_check_meters(mkey).items():
        out["sites"].setdefault(site, {"n1": 0, "n3": 0, "inc1": 0.0, "inc3": 0.0})["cm"] = n_cm
    for e in out["sites"].values():
        e["bill1"] = e["n1"] * b1 + e["inc1"]
        e["bill3"] = e["n3"] * b3 + e["inc3"]
        e["cm"] = int(e.get("cm", 0))
        e["bill_cm"] = e["cm"] * CHECK_METER_RATE
        e["bill"] = e["bill1"] + e["bill3"] + e["bill_cm"]
        for k in ("inc1", "inc3", "bill1", "bill3", "n1", "n3", "cm", "bill_cm"):
            out[k] += e[k]
    return out


def site_cost_breakdown(df_exp: pd.DataFrame, mkey: str) -> dict:
    """Cost per site and per meter type for a month.

      * A site's own fixed costs stay with it — unless it has NO installs that
        month: then they go to its team (below) if the team has installs, else
        to the shared pool, and come back as soon as the site has installs
        (everything is worked out live).
      * A cost shared by SELECTED sites is split among those sites IN
        PROPORTION TO THEIR INSTALLS. If none of them has installs it joins the
        shared pool.
      * Sites tied together by selected-sites costs form one TEAM (a team that
        rotates between them).
      * The shared pool ("All sites" costs + idle costs with nowhere else to
        go) is split in EQUAL PARTS: one part per team and one per other site,
        among those with more than SHARED_MIN_INSTALLS installs (if none has,
        among all with installs). A team's part is split among its sites by
        installs.
      * A site's fixed cost is spread equally over all its installs, 1PH and
        3PH alike.
      * Variable cost = the site's 1PH / 3PH rates x its installs (a site's own
        rate, else a selected-sites rate that includes it, else All sites).
      * "General" (unassigned) costs count in the month's total, in no site.
    """
    inst = month_site_installs(mkey)
    rows = expenses_for_month(df_exp, mkey)
    if "site" not in rows.columns:
        rows["site"] = ""
    _inst_sites = inst["site"] if not inst.empty else []
    _canon = _canonical_locations(
        [x for v in rows["site"] for x in expense_scope(v)[1]], _inst_sites)
    canon = lambda v: _canon.get(_loc_key(v), v)
    scopes = [expense_scope(v) for v in rows["site"]]
    rows["_kind"] = [k for k, _ in scopes]
    rows["_sites"] = [[canon(x) for x in ss] for _, ss in scopes]
    rows["site"] = [ALL_SITES if k == ALL_SITES else GENERAL_SITE if k == GENERAL_SITE
                    else (ss[0] if k == SCOPE_SITE else SITE_SEP.join(ss)) for k, ss in zip(rows["_kind"], rows["_sites"])]
    fixed = rows[rows["cost_type"] == "Fixed"] if not rows.empty else rows
    var = rows[rows["cost_type"] == "Variable"] if not rows.empty else rows

    site_n1 = {r["site"]: int(r["n1"]) for _, r in inst.iterrows()}
    site_n3 = {r["site"]: int(r["n3"]) for _, r in inst.iterrows()}
    n_of = lambda s_: site_n1.get(s_, 0) + site_n3.get(s_, 0)
    active = [s_ for s_ in site_n1 if n_of(s_) > 0]
    all_sites_fixed = float(fixed.loc[fixed["_kind"] == ALL_SITES, "amount"].sum()) if not fixed.empty else 0.0
    general_fixed = float(fixed.loc[fixed["_kind"] == GENERAL_SITE, "amount"].sum()) if not fixed.empty else 0.0
    own_by_site = (fixed[fixed["_kind"] == SCOPE_SITE].groupby("site")["amount"].sum().to_dict()
                   if not fixed.empty else {})
    # Selected-sites groups, one per SET of sites ("A + B" = "B + A").
    _grp_amt = {}
    for _, r in (fixed[fixed["_kind"] == SCOPE_SELECTED].iterrows() if not fixed.empty else []):
        members = tuple(sorted(dict.fromkeys(r["_sites"]), key=str.upper))
        _grp_amt[members] = _grp_amt.get(members, 0.0) + float(r["amount"])

    # TEAMS: sites tied together by a selected-sites cost (one team rotating
    # between them) count as ONE unit for shared costs. Overlapping groups
    # join into one team.
    _parent = {}

    def _root(x):
        _parent.setdefault(x, x)
        while _parent[x] != x:
            _parent[x] = _parent[_parent[x]]
            x = _parent[x]
        return x
    for members in _grp_amt:
        for m in members[1:]:
            _parent[_root(m)] = _root(members[0])
    team_of = {m: _root(m) for members in _grp_amt for m in members}
    teams = {}
    for m, t in team_of.items():
        teams.setdefault(t, []).append(m)
    teams = {t: sorted(ms, key=str.upper) for t, ms in teams.items()}

    def _split_by_installs(amount, members):
        """{site: share} in proportion to installs; {} when none has any."""
        tot = sum(n_of(m) for m in members)
        return {m: amount * n_of(m) / tot for m in members if n_of(m) > 0} if tot else {}

    # A site's own cost with no installs that month: to its team when it has
    # one with installs (the team worked elsewhere), else to the shared pool.
    idle, idle_to_team = {}, {}
    for s_, v in own_by_site.items():
        if s_ in active or not v:
            continue
        if s_ in team_of and sum(n_of(m) for m in teams[team_of[s_]]):
            idle_to_team[s_] = float(v)
        else:
            idle[s_] = float(v)

    # Selected-sites costs: in proportion to each member site's installs.
    group_by_site, groups, idle_groups = {}, [], {}
    for members, amt in sorted(_grp_amt.items(), key=lambda x: " + ".join(x[0]).upper()):
        label = " + ".join(members)
        if not amt:
            continue
        split = _split_by_installs(amt, members)
        if not split:
            idle_groups[label] = idle_groups.get(label, 0.0) + amt
            groups.append({"label": label, "amount": amt, "sharers": [], "split": {}, "moved": True})
            continue
        for m, v in split.items():
            group_by_site[m] = group_by_site.get(m, 0.0) + v
        groups.append({"label": label, "amount": amt, "sharers": list(split), "split": split, "moved": False})
    for s_, v in idle_to_team.items():
        for m, x in _split_by_installs(v, teams[team_of[s_]]).items():
            group_by_site[m] = group_by_site.get(m, 0.0) + x

    # Shared pool ("All sites" + idle costs with nowhere else to go): EQUAL
    # parts per unit — a team is one unit, any other site is one unit — among
    # units with more than SHARED_MIN_INSTALLS installs (else every unit with
    # installs). A team's part is split among its sites by installs.
    shared_pool = all_sites_fixed + sum(idle.values()) + sum(idle_groups.values())
    units = {}
    for s_ in active:
        key = ("team", team_of[s_]) if s_ in team_of else ("site", s_)
        units.setdefault(key, [])
    for key in units:
        units[key] = teams[key[1]] if key[0] == "team" else [key[1]]
    _n_unit = {k: sum(n_of(m) for m in ms) for k, ms in units.items()}
    sharer_units = [k for k in units if _n_unit[k] > SHARED_MIN_INSTALLS]
    sharers_rule = "over_min" if sharer_units else "all_active"
    if not sharer_units:
        sharer_units = [k for k in units if _n_unit[k] > 0]
    shared_each = (shared_pool / len(sharer_units)) if sharer_units else 0.0
    shared_by_site = {}
    for k in sharer_units:
        for m, v in _split_by_installs(shared_each, units[k]).items():
            shared_by_site[m] = shared_by_site.get(m, 0.0) + v
    sharers = [" + ".join(units[k]) for k in sorted(sharer_units, key=lambda k: " + ".join(units[k]).upper())]

    billing = month_billing_by_date(mkey)
    per_site = []
    for site in sorted(set(active) | set(own_by_site), key=str.upper):
        n1, n3 = site_n1.get(site, 0), site_n3.get(site, 0)
        n = n1 + n3
        own = float(own_by_site.get(site, 0.0))
        moved = site in idle or site in idle_to_team
        grp = float(group_by_site.get(site, 0.0))
        shr = float(shared_by_site.get(site, 0.0))
        fixed_site = (0.0 if moved else own) + shr + grp
        f1 = fixed_site * n1 / n if n else 0.0
        f3 = fixed_site * n3 / n if n else 0.0
        r1_s, r3_s = effective_variable_rates(var, site)
        c1, c3 = f1 + r1_s * n1, f3 + r3_s * n3
        b = billing["sites"].get(site, {})
        per_site.append({
            "site": site, "n1": n1, "n3": n3, "own_fixed": own, "moved_to_shared": moved,
            "moved_to_team": site in idle_to_team,
            "shared_fixed": shr, "group_fixed": grp, "fixed": fixed_site,
            "fixed_per_install": (fixed_site / n) if n else None,
            "rate1": r1_s, "rate3": r3_s,
            "cost1": c1, "cost3": c3, "cost": c1 + c3,
            "cpi1": (c1 / n1) if n1 else None, "cpi3": (c3 / n3) if n3 else None,
            "cpi": ((c1 + c3) / n) if n else None,
            "bill1": b.get("bill1", 0.0), "bill3": b.get("bill3", 0.0), "bill": b.get("bill", 0.0),
            "cm": int(b.get("cm", 0)), "bill_cm": b.get("bill_cm", 0.0),
        })
    tot_n1 = sum(x["n1"] for x in per_site)
    tot_n3 = sum(x["n3"] for x in per_site)
    tot_c1 = sum(x["cost1"] for x in per_site)
    tot_c3 = sum(x["cost3"] for x in per_site)
    # Shared costs with no site with installs at all (none yet this month).
    unallocated_shared = shared_pool if not sharers else 0.0
    total = sum(x["cost"] for x in per_site) + unallocated_shared + general_fixed
    # Month-wide per-install rates: what installs actually cost on average,
    # else the All sites rate.
    _ar1, _ar3 = effective_variable_rates(var)
    rate1 = (sum(x["rate1"] * x["n1"] for x in per_site) / tot_n1) if tot_n1 else _ar1
    rate3 = (sum(x["rate3"] * x["n3"] for x in per_site) / tot_n3) if tot_n3 else _ar3
    return {
        "sites": per_site, "active_sites": active, "sharers": sharers, "sharers_rule": sharers_rule,
        "shared_fixed": all_sites_fixed, "idle_moved": idle, "idle_to_team": idle_to_team,
        "shared_pool": shared_pool, "teams": list(teams.values()),
        "idle_groups": idle_groups, "groups": groups,
        "shared_each": shared_each, "general_fixed": general_fixed,
        "rate1": rate1, "rate3": rate3, "billing": billing,
        "v1": (billing["bill1"] / billing["n1"]) if billing["n1"] else (INCENTIVE_UNIT_RATE_1PH + INCENTIVE_FLAT_ADDON_1PH),
        "v3": (billing["bill3"] / billing["n3"]) if billing["n3"] else (RATE_3PH_NEW + SURVEY_3PH),
        "n1": tot_n1, "n3": tot_n3, "cost1": tot_c1, "cost3": tot_c3, "total": total,
        "unallocated_shared": unallocated_shared,
        "cpi1": (tot_c1 / tot_n1) if tot_n1 else None,
        "cpi3": (tot_c3 / tot_n3) if tot_n3 else None,
        "cpi": (total / (tot_n1 + tot_n3)) if (tot_n1 + tot_n3) else None,
    }


def cost_at_installs(fixed_total: float, variable_rate: float, n_installs: int) -> dict:
    """Cost per install at any install count, for the target projection and the
    slider.

    Fixed costs are taken as the FULL month's — rent, salaries and EMIs are
    monthly by nature, and diesel/misc are entered for the whole month — so
    they don't grow with more installs; only the variable rate does. That is
    the whole point of the curve: fixed cost per install falls as installs rise.
    """
    if n_installs <= 0:
        return {"installs": 0, "fixed_per_install": None, "variable_per_install": None,
                "total_per_install": None, "total_cost": fixed_total}
    fixed_pi = fixed_total / n_installs
    return {
        "installs": n_installs,
        "fixed_per_install": fixed_pi,
        "variable_per_install": variable_rate,
        "total_per_install": fixed_pi + variable_rate,
        "total_cost": fixed_total + variable_rate * n_installs,
    }


@st.fragment
def slider_billing(picked: int, n1: int, n3: int, ncm: int) -> dict:
    """Billing for `picked` installs in a month, split 1PH / 3PH and check
    meters in this month's proportions so far (all 1PH, no check meters if the
    month has no installs yet). Same rules as the Dashboard / P&L billing:
    install rate + survey + the tier incentive on the month's total."""
    actual = n1 + n3
    p1 = int(round(picked * n1 / actual)) if actual else picked
    p3 = max(picked - p1, 0)
    pcm = int(round(picked * ncm / actual)) if actual else 0
    b1 = calculate_billing(p1, INCENTIVE_UNIT_RATE_1PH, INCENTIVE_FLAT_ADDON_1PH, slab_total=picked)
    b3 = calculate_billing(p3, RATE_3PH_NEW, SURVEY_3PH, slab_total=picked)
    total = b1["total_cost"] + b3["total_cost"] + pcm * CHECK_METER_RATE
    return {"n1": p1, "n3": p3, "ncm": pcm, "total": total,
            "per_install": (total / picked) if picked else None}


def render_cost_slider(fixed_total: float, variable_rate: float, actual_installs: int, sel_month: str,
                       n1: int = 0, n3: int = 0, ncm: int = 0):
    """Cost, billing and margin per install at any install count (starts at the
    month's target). A fragment: dragging reruns only this section."""
    sub_hdr("gauge", "Cost & Billing At Any Install Count")
    slider_max = EXPENSE_SLIDER_MAX
    default_n = int(target_for_month(sel_month) or actual_installs or MONTHLY_TARGET)
    picked = st.slider("Installs in the month", min_value=0, max_value=slider_max,
                       value=min(default_n, slider_max), step=25, key=f"exp_slider_{sel_month}")
    at_pick = cost_at_installs(fixed_total, variable_rate, picked)
    now = (fixed_total / actual_installs + variable_rate) if actual_installs else None
    drop = (at_pick["total_per_install"] - now) if (now is not None and at_pick["total_per_install"] is not None) else None
    render_stat_tiles([
        ("wallet", fmt_rs(at_pick["fixed_per_install"], 1), "Fixed", "Rs./install", "normal"),
        ("gauge", fmt_rs(at_pick["variable_per_install"], 1), "Variable", "Rs./install", "normal"),
        ("target", fmt_rs(at_pick["total_per_install"], 1), "Total", "Rs./install", "normal"),
        ("chart", "—" if drop is None else f"{drop:+,.1f}", "vs now", "Rs./install", "normal"),
    ])
    # Billing for the same count: install rate + survey + tier incentive + check meters.
    bl = slider_billing(picked, n1, n3, ncm)
    cpi = at_pick["total_per_install"]
    m_pi = (bl["per_install"] - cpi) if (bl["per_install"] is not None and cpi is not None) else None
    render_stat_tiles([
        ("rupee", fmt_rs(bl["total"]), "Billing", "Rs. before GST", "normal"),
        ("rupee", fmt_rs(bl["per_install"], 1) if bl["per_install"] is not None else "—", "Billed",
         "Rs./install", "normal"),
        ("target", "—" if m_pi is None else f"{m_pi:+,.1f}", "Margin", "Rs./install",
         "danger" if m_pi is not None and m_pi < 0 else "normal"),
        ("chart", "—" if m_pi is None else fmt_rs(m_pi * picked), "Margin", "Rs. month",
         "danger" if m_pi is not None and m_pi < 0 else "normal"),
    ])
    st.caption(f"{picked:,} installs split as this month: {bl['n1']:,} 1PH · {bl['n3']:,} 3PH · "
               f"{bl['ncm']:,} check meters")


def apply_vehicle_edits(edited: pd.DataFrame, used_regs: set):
    """Returns (vehicles_df, blocked_regs). A vehicle with costs on record is
    deactivated rather than deleted, so those costs keep their vehicle."""
    keep, blocked = [], []
    for _, r in edited.iterrows():
        reg = r["Registration No."]
        desc = str(r["Description"] if pd.notna(r["Description"]) else "").strip()
        if r["Delete"]:
            if reg in used_regs:
                blocked.append(reg)
                keep.append({"reg_no": reg, "description": desc, "is_active": "0"})
            continue
        keep.append({"reg_no": reg, "description": desc, "is_active": "1" if r["Active"] else "0"})
    return pd.DataFrame(keep, columns=VEHICLE_COLS), blocked


def fmt_rs(v, decimals: int = 0) -> str:
    return "—" if v is None else f"{v:,.{decimals}f}"


def _cost_card(title: str, amount: float, line1: str, line2: str, title_color: str = "--ink-900") -> str:
    """One Expenses card: a name, the month's amount, two lines of detail."""
    small = '<div style="font-size:11px;font-weight:600;color:var(--ink-600);">'
    return (f'<div style="background:var(--surface-100);border-radius:var(--radius-md);padding:11px;'
            f'display:flex;flex-direction:column;gap:4px;">'
            f'<div style="font-size:13px;font-weight:700;color:var({title_color});">{title}</div>'
            f'<div style="font-size:18px;font-weight:800;color:var(--ink-900);">Rs. {amount:,.0f}</div>'
            f'{small}{line1}</div>{small}{line2}</div></div>')


def recent_month_keys(today: date, n: int = 12) -> list:
    """This month and the n-1 before it, newest first, as YYYY-MM keys."""
    y, m, out = today.year, today.month, []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def prev_month_key(mkey: str) -> str:
    y, m = int(mkey[:4]), int(mkey[5:])
    return f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"


def date_range_bounds(value):
    """(start, end) from a st.date_input range — two dates, one while the
    second is being picked, or none; (None, None) when nothing is picked."""
    if isinstance(value, (list, tuple)):
        if len(value) >= 2:
            return value[0], value[1]
        return (value[0], value[0]) if value else (None, None)
    return value, value


active_techs = []
if not df_technicians_master.empty and has_col(df_technicians_master, "is_active", "name"):
    for _, r in df_technicians_master.iterrows():
        if _truthy(r["is_active"]):
            n = str(r["name"]).strip()
            if n:
                active_techs.append(n)

active_locs = []
if not df_locations_master.empty and "location_name" in df_locations_master.columns:
    for _, r in df_locations_master.iterrows():
        l = str(r["location_name"]).strip()
        if l:
            active_locs.append(l)

# ── Supervisor app: login and location scope ──────────────────────────────────
# Supervisors sheet columns used here: supervisor_id, name, is_active,
# locations (Admin location names joined by " | "), pin_hash. A PIN is never
# stored, only its hash; resetting a PIN or switching a supervisor off logs
# out every phone they used, because the remembered-phone token is made from
# the hash.
SUP_PIN_SALT = "tlis-sup-v1"


def sup_pin_hash(sup_id, pin) -> str:
    return hashlib.sha256(f"{str(sup_id).strip()}:{str(pin).strip()}:{SUP_PIN_SALT}".encode()).hexdigest()


def sup_remember_token(sup_id, pin_hash) -> str:
    return hashlib.sha256(f"{str(sup_id).strip()}:{pin_hash}:remember".encode()).hexdigest()[:24]


def sup_location_list(v) -> list:
    return [x.strip() for x in str(v or "").split("|") if x.strip() and x.strip().lower() != "nan"]


def supervisor_records(df: pd.DataFrame = None) -> list:
    df = df_supervisors_master if df is None else df
    out = []
    if df is None or df.empty or "supervisor_id" not in df.columns:
        return out
    for _, r in df.iterrows():
        sid = str(r.get("supervisor_id", "")).strip()
        if not sid:
            continue
        act = str(r.get("is_active", "1")).strip()
        out.append({"id": sid, "name": str(r.get("name", "")).strip(),
                    "active": _truthy(act) if act else True,
                    "locations": sup_location_list(r.get("locations", "")),
                    "pin_hash": str(r.get("pin_hash", "")).strip().replace("nan", "")})
    return out


def _pin_taken_handover(pin, except_id: str = "") -> bool:
    """Is this PIN already a Material Handover user's?"""
    return any(r["pin_hash"] == sup_pin_hash(r["id"], pin) for r in handover_user_records()
               if r["id"] != except_id and r["pin_hash"])


def _sup_logout():
    """Log out of this browser. The login screen then clears the phone's
    remembered token (instead of restoring it), so it doesn't log back in."""
    for k in ("_sup_id", "_sup_token", "_sup_role"):
        st.session_state.pop(k, None)
    _RUN_MEMO.pop("_sup_scope", None)
    st.session_state["authenticated"] = False
    st.session_state["_sup_logged_out"] = True
    try:
        del st.query_params["s"]
    except Exception:
        pass


# ── Material Handover (old meters) ────────────────────────────────────────────
# Technicians hand the old meters they removed to the Material Handover team.
# For each site and install day the team checks the count per installer
# (expected = installs - check meters, since a check meter goes in series and
# no old meter comes off), logs burnt meters one by one (installer penalty),
# then marks the day's steps in order:
#   Received -> Serialing & packing done -> Change slips submitted (= Ready for MRT)
# A month can be marked "Applied for MRT" for a site once every install day of
# that month is Ready. Every save and correction is written to OldMeterLog.
#   HandoverUsers:          user_id, name, phone, is_active, pin_hash
#   OldMeterHandover:       site, date, received, received_at, received_by,
#                           serial_done, serial_at, serial_by, slips_done, slips_at, slips_by
#   OldMeterHandoverLines:  site, date, installer_id, tech_name, installs, check_meters,
#                           expected, received, updated_by, updated_at
#   OldMeterBurnt:          burnt_id, site, date, installer_id, tech_name, sno,
#                           old_meter_no, remarks, entered_by, entered_at
#   OldMeterMRT:            site, month, applied_on, applied_by, installs, check_meters,
#                           expected, received, missing, burnt
#   OldMeterLog:            at, by, site, date, action, details
MH_USER_COLS = ["user_id", "name", "phone", "is_active", "pin_hash"]
# Handover tracking starts with November 2026; earlier installs are not part of it.
MH_START = date(2026, 11, 1)
MH_DAY_COLS = ["site", "date", "received", "received_at", "received_by", "serial_done", "serial_at",
               "serial_by", "slips_done", "slips_at", "slips_by"]
MH_LINE_COLS = ["site", "date", "installer_id", "tech_name", "installs", "check_meters", "expected",
                "received", "updated_by", "updated_at"]
MH_BURNT_COLS = ["burnt_id", "site", "date", "installer_id", "tech_name", "sno", "old_meter_no", "remarks",
                 "entered_by", "entered_at"]
MH_MRT_COLS = ["site", "month", "applied_on", "applied_by", "installs", "check_meters", "expected",
               "received", "missing", "burnt"]
MH_LOG_COLS = ["at", "by", "site", "date", "action", "details"]
# The day's steps, in order: (column prefix, label).
MH_STEPS = [("received", "Received"), ("serial", "Serialing & packing done"),
            ("slips", "Change slips submitted · Ready for MRT")]
# Status 0..3 = steps done. Calendar colours: red, orange, yellow, green.
MH_STATUS = {
    0: ("Not received", "#D64545", "🔴"),
    1: ("Received · serialing pending", "#E8871E", "🟠"),
    2: ("Serialing & packing done · change slips pending", "#E5C02A", "🟡"),
    3: ("Change slips submitted · Ready for MRT", "#2E9E5B", "🟢"),
}


def is_handover_user() -> bool:
    return SUPERVISOR_MODE and st.session_state.get("_sup_role") == "handover"


def handover_user_records(df: pd.DataFrame = None) -> list:
    df = get_data("HandoverUsers") if df is None else df
    out = []
    if df is None or df.empty or "user_id" not in df.columns:
        return out
    for _, r in df.fillna("").iterrows():
        uid = str(r.get("user_id", "")).strip()
        if not uid:
            continue
        act = str(r.get("is_active", "1")).strip()
        out.append({"id": uid, "name": str(r.get("name", "")).strip(), "active": _truthy(act) if act else True,
                    "locations": [], "role": "handover",
                    "pin_hash": str(r.get("pin_hash", "")).strip().replace("nan", "")})
    return out


def _mh_now() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M")


def _mh_sheet(name: str, cols: list) -> pd.DataFrame:
    """A Material Handover sheet with all its columns, as text."""
    df = get_data(name)
    df = pd.DataFrame(columns=cols) if df is None or df.empty else df.copy()
    for c in cols:
        if c not in df.columns:
            df[c] = ""
    return df.fillna("").astype(str)


def _mh_fresh(name: str, cols: list) -> pd.DataFrame:
    """The whole sheet, fresh, for a save."""
    df = get_data_unscoped(name)
    df = pd.DataFrame(columns=cols) if df is None or df.empty else df.copy()
    for c in cols:
        if c not in df.columns:
            df[c] = ""
    return df.fillna("").astype(str)


def _mh_write(name: str, df: pd.DataFrame) -> bool:
    with store_save():
        return safe_update(name, df)


def mh_log(site: str, d, action: str, details: str = "") -> None:
    """One line in the activity log. Never blocks the save it describes."""
    row = {"at": _mh_now(), "by": current_user_name(), "site": site,
           "date": str(d or ""), "action": action, "details": details}
    with store_save():
        if append_rows("OldMeterLog", [row], MH_LOG_COLS):
            return
        cur = _mh_fresh("OldMeterLog", MH_LOG_COLS)
        safe_update("OldMeterLog", pd.concat([cur, pd.DataFrame([row])], ignore_index=True))


def _mh_installer_key(iid, tech) -> str:
    iid = str(iid or "").strip()
    if iid and iid.lower() != "nan":
        return iid.upper()
    t = str(tech or "").strip()
    return str(name_to_login_id.get(t, "") or t).strip().upper()


def mh_installs() -> pd.DataFrame:
    """Installs by day, site and installer, all sites: date, site, iid, tech,
    n1, n3 — from Installations, the same figures as the Dashboard."""
    key = ("mh_installs", _batch_version())
    hit = _RUN_MEMO.get(key)
    if hit is not None:
        return hit
    df = get_data("Installations")
    cols = ["date", "site", "iid", "tech", "n1", "n3"]
    if df.empty or not has_col(df, "date", "location", "qty_1ph", "qty_3ph"):
        out = pd.DataFrame(columns=cols)
    else:
        d = df.copy()
        d["date"] = pd.to_datetime(d["date"], errors="coerce").dt.date
        d = d[d["date"].notna()]
        loc = d["location"].astype(str).str.strip().replace("", "Unspecified")
        canon = _canonical_locations(loc)
        d["site"] = loc.map(lambda v: canon.get(_loc_key(v), v))
        tech = d["tech_name"] if "tech_name" in d.columns else pd.Series("", index=d.index)
        iid = d["installer_id"] if "installer_id" in d.columns else pd.Series("", index=d.index)
        d["iid"] = [_mh_installer_key(i, t) for i, t in zip(iid, tech)]
        d["tech"] = [str(t).strip() if str(t).strip() and str(t).lower() != "nan"
                     else tech_login_lookup.get(i, i) for t, i in zip(tech, d["iid"])]
        d["n1"] = safe_numeric_col(d, "qty_1ph").astype(int)
        d["n3"] = safe_numeric_col(d, "qty_3ph").astype(int)
        out = (d.groupby(["date", "site", "iid"], as_index=False)
               .agg(tech=("tech", "first"), n1=("n1", "sum"), n3=("n3", "sum")))
        out = out[((out["n1"] + out["n3"]) > 0) & (out["date"] >= MH_START)][cols]
    _RUN_MEMO[key] = out
    return out


def mh_check_meters() -> pd.DataFrame:
    """Check meters by day, site and installer: date, site, iid, tech, cm —
    from the install log ("Is Check Meter" = Yes)."""
    key = ("mh_check_meters", _batch_version())
    hit = _RUN_MEMO.get(key)
    if hit is not None:
        return hit
    cols = ["date", "site", "iid", "tech", "cm"]
    log = get_data("UploadedInstallLog")
    if log.empty or not has_col(log, "date", "check_meter"):
        out = pd.DataFrame(columns=cols)
    else:
        lg = log[log["check_meter"].map(is_check_meter)].copy()
        if "key" in lg.columns:
            lg = lg.drop_duplicates("key")
        if lg.empty:
            out = pd.DataFrame(columns=cols)
        else:
            lg["date"] = pd.to_datetime(lg["date"], errors="coerce").dt.date
            lg = lg[lg["date"].notna()]
            loc = (lg["location"] if "location" in lg.columns else pd.Series("", index=lg.index))
            loc = loc.astype(str).str.strip().replace("", "Unspecified")
            canon = _canonical_locations(loc)
            lg["site"] = loc.map(lambda v: canon.get(_loc_key(v), v))
            tech = lg["tech_name"] if "tech_name" in lg.columns else pd.Series("", index=lg.index)
            iid = lg["installer_id"] if "installer_id" in lg.columns else pd.Series("", index=lg.index)
            lg["iid"] = [_mh_installer_key(i, t) for i, t in zip(iid, tech)]
            lg["tech"] = [tech_login_lookup.get(i, str(t).strip() or i) for i, t in zip(lg["iid"], tech)]
            lg = lg[lg["date"] >= MH_START]
            out = lg.groupby(["date", "site", "iid"], as_index=False).agg(tech=("tech", "first"),
                                                                           cm=("iid", "size"))[cols]
    _RUN_MEMO[key] = out
    return out


def mh_day_expected(site: str, d) -> pd.DataFrame:
    """Per installer for one site and day: iid, tech, installs, cm, expected."""
    ins = mh_installs()
    ins = ins[(ins["site"] == site) & (ins["date"] == d)]
    cm = mh_check_meters()
    cm = cm[(cm["site"] == site) & (cm["date"] == d)]
    out = ins.assign(installs=ins["n1"] + ins["n3"])[["iid", "tech", "installs"]].merge(
        cm[["iid", "cm", "tech"]].rename(columns={"tech": "tech_cm"}), on="iid", how="outer")
    if out.empty:
        return pd.DataFrame(columns=["iid", "tech", "installs", "cm", "expected"])
    out["tech"] = out["tech"].fillna(out["tech_cm"])
    out["installs"] = out["installs"].fillna(0).astype(int)
    out["cm"] = out["cm"].fillna(0).astype(int)
    out["expected"] = (out["installs"] - out["cm"]).clip(lower=0).astype(int)
    return out.drop(columns=["tech_cm"]).sort_values("tech").reset_index(drop=True)


def mh_site_options(mkey: str = None) -> list:
    """Sites with installs (in that month, if given), Admin names first."""
    ins = mh_installs()
    if mkey:
        ins = ins[pd.to_datetime(ins["date"]).dt.strftime("%Y-%m") == mkey]
    seen = list(ins["site"].dropna().unique())
    return [s for s in dict.fromkeys([l for l in active_locs if l in seen] + sorted(seen)) if s]


def _mh_day_rows():
    df = _mh_sheet("OldMeterHandover", MH_DAY_COLS)
    df["_d"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    return df


def mh_day_status(day_row) -> int:
    """Steps done for a day (0-3), counting only in order."""
    if day_row is None:
        return 0
    n = 0
    for col in ("received", "serial_done", "slips_done"):
        if _truthy(day_row.get(col, "")):
            n += 1
        else:
            break
    return n


def mh_status_by_day(site: str) -> dict:
    """{date: status 0-3} for every install day of a site."""
    days = sorted(set(mh_installs().loc[lambda x: x["site"] == site, "date"])
                  | set(mh_check_meters().loc[lambda x: x["site"] == site, "date"]))
    dr = _mh_day_rows()
    dr = dr[dr["site"] == site].drop_duplicates("_d", keep="last").set_index("_d")
    return {d: (mh_day_status(dr.loc[d]) if d in dr.index else 0) for d in days}


def mh_month_lines(site: str, mkey: str) -> pd.DataFrame:
    """Per install day and installer for a site and month: installs, check
    meters, expected, received and missing (on days marked Received), not yet
    received, burnt. The one place these are counted; mh_month_summary adds
    them up per installer, the Missing tab per day."""
    status = mh_status_by_day(site)
    lines = _mh_sheet("OldMeterHandoverLines", MH_LINE_COLS)
    lines = lines[lines["site"] == site].copy()
    lines["_d"] = pd.to_datetime(lines["date"], errors="coerce").dt.date
    burnt = _mh_sheet("OldMeterBurnt", MH_BURNT_COLS)
    burnt = burnt[(burnt["site"] == site) & (burnt["date"].str[:7] == mkey)]
    rows = []
    for d in sorted({x for x in status if x.strftime("%Y-%m") == mkey}):
        exp = mh_day_expected(site, d)
        got = lines[lines["_d"] == d].drop_duplicates("installer_id", keep="last").set_index("installer_id")
        recd = status.get(d, 0) >= 1
        for _, e in exp.iterrows():
            rc = (int(float(got.at[e["iid"], "received"] or 0)) if e["iid"] in got.index else 0) if recd else 0
            rows.append({"site": site, "date": d, "iid": e["iid"], "Installer": e["tech"],
                         "Installs": int(e["installs"]), "Check meters": int(e["cm"]),
                         "Expected": int(e["expected"]), "Received": rc,
                         "Missing": max(0, int(e["expected"]) - rc) if recd else 0,
                         "Burnt": 0, "Not yet received": 0 if recd else int(e["expected"]),
                         "received_day": recd})
    out = pd.DataFrame(rows, columns=["site", "date", "iid", "Installer", "Installs", "Check meters", "Expected",
                                      "Received", "Missing", "Burnt", "Not yet received", "received_day"])
    # Burnt meters: by the day they were logged, for installers with installs this month.
    if not out.empty and not burnt.empty:
        known = set(out["iid"])
        for _, b in burnt.iterrows():
            k = _mh_installer_key(b["installer_id"], b["tech_name"])
            if k not in known:
                continue
            bd = pd.to_datetime(b["date"], errors="coerce")
            bd = bd.date() if not pd.isna(bd) else None
            m = (out["iid"] == k) & (out["date"] == bd)
            idx = out.index[m][0] if m.any() else out.index[out["iid"] == k][0]
            out.at[idx, "Burnt"] += 1
    return out


def mh_month_summary(site: str, mkey: str) -> pd.DataFrame:
    """Per installer for a site and month: installs, check meters, expected,
    received, missing (on days received), burnt, not yet received."""
    ln = mh_month_lines(site, mkey)
    if ln.empty:
        return pd.DataFrame()
    cols = ["Installs", "Check meters", "Expected", "Received", "Missing", "Burnt", "Not yet received"]
    out = (ln.groupby("iid", sort=False).agg(Installer=("Installer", "first"), **{c: (c, "sum") for c in cols})
           .reset_index().rename(columns={"iid": "Login ID"}))
    out = out[["Installer", "Login ID"] + cols]
    for c in cols:
        out[c] = out[c].astype(int)
    return out.sort_values("Installer").reset_index(drop=True)


def mh_all_sites_month(mkey: str) -> dict:
    """Every site's month for the Missing tab, built from mh_month_lines /
    mh_month_summary so each site's figures equal its Daily-tab summary."""
    lines, by_site, by_inst = [], [], []
    for site in mh_site_options(mkey):
        ln = mh_month_lines(site, mkey)
        if ln.empty:
            continue
        lines.append(ln)
        summ = mh_month_summary(site, mkey)
        days = ln.groupby("date")["received_day"].first()
        by_site.append({"Site": site, "Received days": f"{int(days.sum())} / {len(days)}",
                        **{c: int(summ[c].sum()) for c in ("Expected", "Received", "Missing", "Burnt",
                                                          "Not yet received")}})
        by_inst.append(summ.assign(Site=site))
    out = {"lines": pd.concat(lines, ignore_index=True) if lines else pd.DataFrame(),
           "by_site": pd.DataFrame(by_site), "by_installer": pd.DataFrame()}
    if by_inst:
        bi = pd.concat(by_inst, ignore_index=True)
        cols = ["Expected", "Received", "Missing", "Burnt"]
        out["by_installer"] = (bi.groupby("Login ID", sort=False)
                               .agg(Installer=("Installer", "first"),
                                    **{"Site(s)": ("Site", lambda x: ", ".join(dict.fromkeys(x)))},
                                    **{c: (c, "sum") for c in cols})
                               .reset_index()[["Installer", "Login ID", "Site(s)"] + cols]
                               .sort_values(["Missing", "Installer"], ascending=[False, True])
                               .reset_index(drop=True))
    if not out["by_site"].empty:
        out["by_site"] = out["by_site"].sort_values(["Missing", "Site"], ascending=[False, True]).reset_index(drop=True)
    return out


def mh_mrt_row(site: str, mkey: str):
    df = _mh_sheet("OldMeterMRT", MH_MRT_COLS)
    df = df[(df["site"] == site) & (df["month"] == mkey)]
    return None if df.empty else df.iloc[-1]


def mh_month_locked(site: str, d) -> bool:
    """A handover user can't change a day once its month is Applied for MRT."""
    return is_handover_user() and mh_mrt_row(site, pd.Timestamp(d).strftime("%Y-%m")) is not None


def mh_calendar_html(site: str, mkey: str, status: dict, picked=None) -> str:
    y, m = int(mkey[:4]), int(mkey[5:7])
    cells = []
    for wd in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"):
        cells.append(f'<div style="font-size:11px;font-weight:700;color:var(--ink-600);text-align:center;">{wd}</div>')
    first_wd = date(y, m, 1).weekday()
    cells += ['<div></div>'] * first_wd
    for dd in range(1, calendar.monthrange(y, m)[1] + 1):
        d = date(y, m, dd)
        if d in status:
            col = MH_STATUS[status[d]][1]
            style = f"background:{col};color:#fff;"
        else:
            style = "background:var(--surface-200);color:var(--ink-600);"
        ring = "box-shadow:0 0 0 2px var(--ink-900);" if picked == d else ""
        cells.append(f'<div title="{d:%d %b}: {MH_STATUS[status[d]][0] if d in status else "No installs"}" '
                     f'style="{style}{ring}border-radius:8px;padding:8px 0;text-align:center;'
                     f'font-size:13px;font-weight:700;">{dd}</div>')
    legend = " ".join(
        f'<span style="display:inline-flex;align-items:center;gap:4px;margin-right:10px;">'
        f'<span style="width:10px;height:10px;border-radius:3px;background:{c};display:inline-block;"></span>{t}</span>'
        for t, c, _ in MH_STATUS.values())
    legend += ('<span style="display:inline-flex;align-items:center;gap:4px;"><span style="width:10px;height:10px;'
               'border-radius:3px;background:var(--surface-200);display:inline-block;"></span>No installs</span>')
    return (f'<div style="display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:5px;max-width:520px;">'
            f'{"".join(cells)}</div><div style="font-size:11px;color:var(--ink-600);margin:8px 0 1rem;'
            f'line-height:1.9;">{legend}</div>')


def _mh_xlsx(sheets: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            (df if df is not None and not df.empty else pd.DataFrame({"": ["No data"]})).to_excel(
                xw, sheet_name=name[:31], index=False)
    return buf.getvalue()


if SUPERVISOR_MODE:
    _sup_recs = {r["id"]: r for r in supervisor_records()}
    # Material Handover users log in here too, with their own PIN.
    _sup_recs.update({r["id"]: r for r in handover_user_records()})
    _sid = st.session_state.get("_sup_id")
    if _sid:
        _r = _sup_recs.get(_sid)
        # PIN reset, switched off or deleted since logging in → logged out.
        if (not _r or not _r["active"] or not _r["pin_hash"]
                or st.session_state.get("_sup_token") != sup_remember_token(_sid, _r["pin_hash"])):
            _sup_logout()
            _sid = None
    if not _sid:
        _tok = st.query_params.get("s")
        for _r in _sup_recs.values():
            if _tok and _r["active"] and _r["pin_hash"] and _tok == sup_remember_token(_r["id"], _r["pin_hash"]):
                st.session_state["_sup_id"], st.session_state["_sup_token"] = _r["id"], _tok
                _sid = _r["id"]
                break
        else:
            if _tok:            # an old link, or a PIN that has since changed
                _sup_logout()
    if not _sid and st.session_state.get("_sup_logged_out"):
        html_frame("""<script>try { window.parent.localStorage.removeItem('vja_sup_token'); } catch (e) {}</script>""",
                   height=0)
    elif not _sid:
        # This phone remembered from an earlier login? Reload with its token.
        html_frame("""
        <script>
        (function() {
            try {
                const params = new URLSearchParams(window.parent.location.search);
                if (!params.has('s')) {
                    const saved = window.parent.localStorage.getItem('vja_sup_token');
                    if (saved) { params.set('s', saved); window.parent.location.search = params.toString(); }
                }
            } catch (e) {}
        })();
        </script>
        """, height=0)
    if not _sid:
        sec_hdr("lock", "Supervisor Login")
        with st.form("sup_login_form"):
            _pin = st.text_input("Enter your PIN", type="password")
            if st.form_submit_button("Unlock", type="primary"):
                _pin = str(_pin).strip()

                def _match(recs):
                    return [r for r in recs
                            if r["active"] and r["pin_hash"] and sup_pin_hash(r["id"], _pin) == r["pin_hash"]]
                _hit = _match(_sup_recs.values())
                if not _hit and _pin:
                    # This app keeps its own copy of the sheet for a few
                    # minutes, so a person added or a PIN changed in the admin
                    # app isn't here yet. Check the sheet itself before saying no.
                    for _ws in ("Supervisors", "HandoverUsers"):
                        _bump_sheet_version(_ws)     # next read goes to Google
                    _hit = _match(supervisor_records(get_data("Supervisors"))
                                  + handover_user_records(get_data("HandoverUsers")))
                if len(_hit) == 1:
                    _r = _hit[0]
                    _tok = sup_remember_token(_r["id"], _r["pin_hash"])
                    st.session_state["_sup_id"], st.session_state["_sup_token"] = _r["id"], _tok
                    st.session_state.pop("_carry_messages", None)
                    st.session_state.pop("_sup_logged_out", None)
                    st.query_params["s"] = _tok
                    html_frame(f"""<script>try {{ window.parent.localStorage.setItem('vja_sup_token', '{_tok}'); }} catch (e) {{}}</script>""",
                               height=0)
                    st.rerun()
                else:
                    st.error("❌ Incorrect PIN.")
        _splash.empty()
        st.stop()

    _me = _sup_recs[_sid]
    st.session_state["_sup_role"] = _me.get("role", "supervisor")
    if _me.get("role") == "handover":
        _me = dict(_me, locations=[str(x).strip() for x in df_locations_master.get(
            "location_name", pd.Series(dtype=str)) if str(x).strip()] or ["All sites"])
        _RUN_MEMO["_mh_all"] = True
    if not _me["locations"]:
        st.warning(f"Hi {_me['name']} — no locations are assigned to you yet. Ask the admin to add them in "
                   "Admin → Supervisors.")
        _splash.empty()
        st.stop()
    st.session_state["authenticated"] = True
    st.session_state["_sup_name"] = _me["name"]
    _RUN_MEMO["_sup_scope"] = list(_me["locations"])

    # From here on every sheet read is filtered to these locations: re-read
    # the shared copies loaded above through the filter.
    df_installations_master = get_data("Installations")
    df_inventory_master = get_data("Inventory")
    df_locations_master = get_data("Locations")
    df_supervisors_master = get_data("Supervisors")
    active_locs = [str(x).strip() for x in df_locations_master.get("location_name", pd.Series(dtype=str))
                   if str(x).strip()] if not df_locations_master.empty else []

    _hc1, _hc2 = st.columns([5, 1])
    with _hc1:
        st.markdown(f'<div style="font-size:13px;font-weight:700;">{_html_mod.escape(_me["name"])}'
                    f'<span style="font-weight:600;color:var(--ink-600);"> · '
                    f'{"Material Handover · all sites" if _RUN_MEMO.get("_mh_all") else _html_mod.escape(", ".join(_me["locations"]))}'
                    f'</span></div>', unsafe_allow_html=True)
    with _hc2:
        if st.button("Log out", key="sup_logout", width="stretch"):
            _sup_logout()
            st.rerun()


# Installer LoginID -> Technician display name, from the optional "login_id"
# column on the Technicians sheet. Unmapped logins fall back to the raw ID.
tech_login_lookup = {}
# Reverse of the above: technician display name -> their login_id, used to
# standardize manual entries onto the same login-ID identity as uploads.
name_to_login_id = {}
UNASSIGNED_SUPERVISOR = "Unassigned"

# ── Supervisors ────────────────────────────────────────────────────────────
# Supervisors live in their own sheet so they exist independently of any
# technician: you can create one before assigning anybody, and renaming one
# doesn't orphan existing mappings. Technicians.supervisor stores the stable
# supervisor_id, not the display name.
#   Supervisors sheet: supervisor_id, name, phone, is_active
sup_id_to_name = {}
sup_name_to_id = {}
if not df_supervisors_master.empty and has_col(df_supervisors_master, "supervisor_id", "name"):
    for _, r in df_supervisors_master.iterrows():
        sid = str(r.get("supervisor_id", "")).strip()
        snm = str(r.get("name", "")).strip()
        if sid and snm:
            sup_id_to_name[sid] = snm
            sup_name_to_id[snm] = sid


def resolve_supervisor_name(stored_value) -> str:
    """Technicians.supervisor holds a supervisor_id. Older rows (written before
    the Supervisors sheet existed) hold the supervisor's NAME instead, so fall
    back to matching on name rather than showing those as Unassigned."""
    v = str(stored_value).strip()
    if not v:
        return ""
    if v in sup_id_to_name:
        return sup_id_to_name[v]
    if v in sup_name_to_id:       # legacy row stored the name directly
        return v
    return v                       # unknown id/name — surface it as-is


# Installer LoginID -> supervisor display name.
login_to_supervisor = {}
if not df_technicians_master.empty and has_col(df_technicians_master, "login_id", "name"):
    for _, r in df_technicians_master.iterrows():
        lid = str(r.get("login_id", "")).strip()
        nm = str(r.get("name", "")).strip()
        sup_raw = str(r.get("supervisor", "")).strip() if "supervisor" in df_technicians_master.columns else ""
        if lid and nm:
            tech_login_lookup[lid.lower()] = nm
            name_to_login_id[nm] = lid
            sup_name = resolve_supervisor_name(sup_raw)
            if sup_name:
                login_to_supervisor[lid.lower()] = sup_name

# Active supervisors, for the Analytics filter and Admin dropdowns.
known_supervisors = sorted([
    nm for sid, nm in sup_id_to_name.items()
    if str(df_supervisors_master.loc[df_supervisors_master["supervisor_id"] == sid, "is_active"].iloc[0]).strip().lower() in ("1", "1.0", "true", "yes", "")
] if not df_supervisors_master.empty and "is_active" in df_supervisors_master.columns else list(sup_id_to_name.values()))
# Any supervisor names referenced by technicians but missing from the sheet
# still need to appear, or those technicians would silently drop out of filters.
known_supervisors = sorted(set(known_supervisors) | set(login_to_supervisor.values()))


def supervisor_of(installer_id) -> str:
    return login_to_supervisor.get(str(installer_id).strip().lower(), UNASSIGNED_SUPERVISOR)


def tech_name_for(installer_id) -> str:
    """Technician display name for a login ID; the ID itself when unmapped."""
    return tech_login_lookup.get(str(installer_id).lower(), installer_id)


def install_key(rec) -> str:
    """A record's install-log key: date||time||installer_id. One install, one key."""
    return f"{rec['date']}||{rec['time']}||{rec['installer_id']}"


def _araw_sno(df: pd.DataFrame) -> pd.Series:
    s = df["sno"] if "sno" in df.columns else pd.Series("", index=df.index)
    return s.astype(str).str.strip().replace({"nan": "", "None": ""})


def analytics_repeat_rows(araw: pd.DataFrame, log_keys=None) -> pd.DataFrame:
    """AnalyticsRaw rows that are a second (third...) copy of the same install:
    the same Consumer No on the same day, saved again under a different time
    (MDMS can change an install's time between downloads, and the time is part
    of the key, so the new copy looked like a new install). For each consumer
    and day ONE row is kept: the one already in the install log, else the
    latest saved. Returns the rows to drop."""
    if araw is None or araw.empty or not has_col(araw, "date", "key"):
        return pd.DataFrame(columns=araw.columns if araw is not None else [])
    v = araw.assign(_sno=_araw_sno(araw), _pos=range(len(araw)))
    v = v[v["_sno"] != ""]
    if v.empty:
        return araw.iloc[0:0]
    logk = set(log_keys or ())
    v["_inlog"] = v["key"].isin(logk).astype(int)
    v = v.sort_values(["date", "_sno", "_inlog", "_pos"])
    keep = v.drop_duplicates(["date", "_sno"], keep="last").index
    extra = v.index.difference(keep)
    return araw.loc[extra]


def analytics_counted(araw: pd.DataFrame) -> pd.DataFrame:
    """AnalyticsRaw as the Analytics tables count it: each install once."""
    if araw is None or araw.empty:
        return araw
    log = get_data("UploadedInstallLog")
    logk = set(log["key"]) if not log.empty and "key" in log.columns else set()
    rep = analytics_repeat_rows(araw, logk)
    return araw.drop(index=rep.index) if not rep.empty else araw


def remove_analytics_rows(keys) -> tuple:
    """Delete rows from AnalyticsRaw by key, and the same installs from the
    install log (their counts come back out of Installations). Returns
    (rows removed from Analytics, rows removed from the install log)."""
    keys = set(keys)
    if not keys:
        return 0, 0
    ar = get_data_fresh("AnalyticsRaw")
    n_ar = int(ar["key"].isin(keys).sum()) if not ar.empty and "key" in ar.columns else 0
    n_log = 0
    log = get_data_fresh("UploadedInstallLog")
    if not log.empty and "key" in log.columns:
        in_log = set(log["key"]) & keys
        if in_log:
            n_log = remove_install_log_rows(in_log)
    if n_ar and not safe_update("AnalyticsRaw", ar[~ar["key"].isin(keys)]):
        return 0, n_log
    return n_ar, n_log


# ── Master MDMS upload (Admin only) ───────────────────────────────────────────
# The MDMS portal's master export is the source of truth for the dates it
# covers. Each install in it is matched to the app's records by its key
# (date + time + installer) or, failing that, by Consumer No on the same day
# (MDMS can change an install's time or installer between downloads):
#   add       — not in the app at all
#   fill      — in the app, some details blank: the blanks are filled
#   override  — in the app with different details: the file's version wins
#   replace   — the same consumer that day is in the app under another
#               time / installer: the app's copy is replaced by the file's
# Nothing is deleted that the file does not have a version of.
MASTER_FIELDS = ["location", "meter_type", "sno", "old_meter_no", "new_meter_no",
                 "lat", "long", "change_slip", "check_meter", "sc_no", "final_kwh", "po_no", "po_date"]


def _mf_blank(v) -> bool:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return True
    return str(v).strip() in ("", "nan", "None", "Unspecified")


def _mf_same(col, a, b) -> bool:
    """Two non-blank field values agree (case, spacing and number format aside)."""
    if col in ("lat", "long"):
        try:
            return abs(float(a) - float(b)) < 1e-6
        except (TypeError, ValueError):
            pass
    if col == "location":
        return _loc_key(str(a)) == _loc_key(str(b))
    return str(a).strip().lower() == str(b).strip().lower()


def master_dedupe(records) -> list:
    """One record per key and per Consumer No a day (earliest time kept)."""
    out, keys, sno_day = [], set(), set()
    for rec in sorted(records, key=lambda r: (r["date"], r["time"], r["installer_id"])):
        k = install_key(rec)
        sd = (rec["date"], str(rec.get("sno") or "").strip())
        if k in keys or (sd[1] and sd in sno_day):
            continue
        keys.add(k)
        if sd[1]:
            sno_day.add(sd)
        out.append(rec)
    return out


def plan_master_merge(records, existing: pd.DataFrame) -> dict:
    """Pure: how a master file's records meet the app's existing rows (the
    install log or AnalyticsRaw). Returns sets of keys — add, fill, override,
    same (master keys) and stale (existing keys replaced by a file record for
    the same consumer that day) — and a per-date summary."""
    records = master_dedupe(records)
    plan = {"records": records, "add": set(), "fill": set(), "override": set(), "same": set(), "stale": set()}
    ex = existing if existing is not None else pd.DataFrame()
    have = not ex.empty and "key" in ex.columns
    by_key = {k: r for k, r in zip(ex["key"], ex.to_dict("records"))} if have else {}
    by_sno = {}
    if have and "date" in ex.columns:
        for k, d_, s_ in zip(ex["key"], ex["date"].astype(str), _araw_sno(ex)):
            if s_:
                by_sno.setdefault((d_, s_), []).append(k)
    mkeys = {install_key(r) for r in records}
    for rec in records:
        k = install_key(rec)
        sno = str(rec.get("sno") or "").strip()
        others = [x for x in by_sno.get((rec["date"], sno), []) if x not in mkeys] if sno else []
        plan["stale"].update(others)
        row = by_key.get(k)
        if row is None:
            plan["add"].add(k)
            continue
        conflict = fill = False
        for col in MASTER_FIELDS:
            nv, ov = rec.get(col), row.get(col)
            if _mf_blank(nv):
                continue
            if _mf_blank(ov):
                fill = True
            elif not _mf_same(col, nv, ov):
                conflict = True
        plan["override" if conflict else "fill" if fill else "same"].add(k)
    return plan


def master_plan_table(plan: dict, stale_dates: dict) -> pd.DataFrame:
    """Per-date counts for the preview."""
    rows = {}
    for rec in plan["records"]:
        k = install_key(rec)
        d = rows.setdefault(rec["date"], {"Date": rec["date"], "In file": 0, "New": 0, "Fill blanks": 0,
                                          "Override": 0, "Replace": 0, "Unchanged": 0})
        d["In file"] += 1
        for name, col in (("add", "New"), ("fill", "Fill blanks"), ("override", "Override"), ("same", "Unchanged")):
            if k in plan[name]:
                d[col] += 1
    for k in plan["stale"]:
        dt = stale_dates.get(k) or str(k).split("||")[0]
        rows.setdefault(dt, {"Date": dt, "In file": 0, "New": 0, "Fill blanks": 0,
                             "Override": 0, "Replace": 0, "Unchanged": 0})["Replace"] += 1
    return pd.DataFrame(sorted(rows.values(), key=lambda r: r["Date"], reverse=True))


def read_master_file(uploaded_file):
    """TL_ install records from a master MDMS export (.xlsx or .csv), or None."""
    try:
        ws = read_mdms_sheet(uploaded_file)
    except Exception as e:
        st.error(f"❌ Could not open the file: {e}")
        return None
    hr, cm = find_header_row(ws, INSTALL_BULK_REQUIRED_HEADERS)
    if hr is None:
        st.error("❌ Could not find 'Installation Date', 'Installation Time', 'Installer LoginID', 'Section' "
                 "and 'New Meter Type' columns in this file.")
        return None
    extra = find_optional_cols(ws, hr, list(DETAIL_FIELD_HEADERS.values()))
    recs, skipped = parse_install_rows(ws, hr, cm, extra)
    if skipped:
        st.caption(f"ℹ️ Ignored {skipped} row(s) with a non-{INSTALLER_ID_PREFIX} installer ID.")
    if not recs:
        st.warning(f"⚠️ No {INSTALLER_ID_PREFIX} installs with a date and time found in this file.")
        return None
    return recs


def apply_master_upload(records) -> dict:
    """Make the app match the master file for every install in it: install
    log + Installations counts, AnalyticsRaw (for dates it holds) and the Map."""
    log = get_data_fresh("UploadedInstallLog")
    ar = get_data_fresh("AnalyticsRaw")
    p_log = plan_master_merge(records, log)
    p_ar = plan_master_merge(records, ar)
    recs = p_log["records"]
    # Overridden and replaced rows come out first (their counts reversed),
    # then the file's version goes in as a fresh install.
    out_keys = p_log["override"] | p_log["stale"] | p_ar["override"] | p_ar["stale"]
    ar_dates = set(ar["date"].astype(str)) if not ar.empty and "date" in ar.columns else set()
    n_ar_out, n_log_out = remove_analytics_rows(out_keys) if out_keys else (0, 0)
    if out_keys:
        remove_map_records(out_keys)
    added = _execute_push(recs, "install(s) from the master MDMS file", rerun=False)
    # Analytics: the file's version for each date Analytics already holds.
    ar2 = get_data_fresh("AnalyticsRaw")
    have = set(ar2["key"]) if not ar2.empty and "key" in ar2.columns else set()
    cols = list(ar2.columns) if not ar2.empty else ["key", "date", "time", "installer_id", "hour"] + MASTER_FIELDS
    new_ar = []
    for rec in recs:
        k = install_key(rec)
        if rec["date"] in ar_dates and k not in have:
            row = {c: "" for c in cols}
            row.update({"key": k, "date": rec["date"], "time": rec["time"], "installer_id": rec["installer_id"],
                        "hour": str(rec["time"]).split(":")[0]})
            for c in MASTER_FIELDS:
                row[c] = rec.get(c) or ""
            new_ar.append(row)
    ar_ok = True
    if new_ar:
        ar_ok = append_rows("AnalyticsRaw", new_ar, cols) or safe_update(
            "AnalyticsRaw", pd.concat([ar2, pd.DataFrame(new_ar)], ignore_index=True))
    _fix = install_log_duplicate_fix()
    if _fix:
        apply_install_log_duplicate_fix(_fix)
    return {"new": len(p_log["add"]), "filled": len(p_log["fill"]), "overridden": len(p_log["override"]),
            "replaced": len(p_log["stale"]), "added": added, "log_removed": n_log_out,
            "ar_added": len(new_ar), "ar_ok": ar_ok, "ok": added >= 0}


def read_mdms_sheet(uploaded_file):
    """An MDMS export (.xlsx or .csv) as a sheet grid."""
    name = str(getattr(uploaded_file, "name", "")).lower()
    if name.endswith(".csv"):
        import csv as _csv
        uploaded_file.seek(0)
        text = uploaded_file.getvalue().decode("utf-8-sig", errors="replace")
        return _SheetGrid([tuple(r) for r in _csv.reader(io.StringIO(text))])
    return load_first_data_sheet(uploaded_file)


# ── Lead & Lag ────────────────────────────────────────────────────────────────
# Lag measure: installs (and what they earn). Lead measures, which the team
# controls day to day and which move the lag:
#   1. In the field by the start time (Settings ll_start_time, default 09:30).
#   2. Installs per installer per day (Settings ll_daily_target, default 20).
# Install times in the log are when an install was COMPLETED, so an installer
# started work before the first one. Start = first install time - that day's
# average time per install, where the average is (last - first) / (installs - 1)
# over all the day's installs. Only for days with more than
# LL_MIN_INSTALLS_FOR_START installs; on lighter days the average says too
# little, so the start is left blank and the day adds no start-time gain.
LL_MIN_INSTALLS_FOR_START = 8


def _hhmm_to_min(v, default: float = 570.0) -> float:
    try:
        h, m = str(v).strip().split(":")[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return default


def _min_to_hhmm(m) -> str:
    if m is None or pd.isna(m):
        return ""
    m = int(round(float(m)))
    return f"{m // 60:02d}:{m % 60:02d}"


LL_START_TARGET = _min_to_hhmm(_hhmm_to_min(get_setting("ll_start_time", "09:30")))
LL_DAILY_TARGET = int(get_setting("ll_daily_target", 20))
LL_ONTIME_TARGET_PCT = int(get_setting("ll_ontime_target_pct", 90))


def lead_lag_days(log: pd.DataFrame, start_target: str = None, daily_target: int = None,
                  min_installs: int = LL_MIN_INSTALLS_FOR_START) -> pd.DataFrame:
    """One row per installer per day from the install log, with the lead
    measures and what each day would have been with them met.

    Columns: date, installer_id, name, supervisor, site, n, n3, first, last,
    avg (min per install), start (est. minutes after midnight, NaN when not
    measured), measured, on_time, late (min), gain_start, with_start, with_both.
      gain_start = minutes started after the target / avg — the installs that
                   time would have held at that day's own pace.
      with_both  = with_start, lifted to the daily target if still below it
                   (both leads counted once, never added twice)."""
    cols = ["date", "installer_id", "name", "supervisor", "site", "n", "n3", "first", "last", "avg",
            "start", "measured", "on_time", "late", "gain_start", "with_start", "with_both"]
    if log is None or log.empty or not has_col(log, "date", "time", "installer_id"):
        return pd.DataFrame(columns=cols)
    tgt = _hhmm_to_min(start_target or LL_START_TARGET)
    daily = LL_DAILY_TARGET if daily_target is None else daily_target
    d = log[log["installer_id"].map(is_valid_installer_id)].copy()
    t = pd.to_datetime(d["time"].astype(str).str.strip(), format="%H:%M:%S", errors="coerce")
    d["_m"] = t.dt.hour * 60 + t.dt.minute + t.dt.second / 60.0
    d["date"] = pd.to_datetime(d["date"], errors="coerce").dt.date
    d = d.dropna(subset=["_m", "date"])
    if d.empty:
        return pd.DataFrame(columns=cols)
    d["installer_id"] = d["installer_id"].astype(str).str.strip()
    if "_site" not in d.columns:
        d["_site"] = (d["location"].astype(str).str.strip().replace("", "Unspecified")
                      if "location" in d.columns else "Unspecified")
    if "_phase" not in d.columns:
        d["_phase"] = meter_phases(d["meter_type"]) if "meter_type" in d.columns else "1PH"
    _canon = _canonical_locations(d["_site"])
    d["_site"] = d["_site"].map(lambda v: _canon.get(_loc_key(v), v))
    d["_is3"] = (d["_phase"] == "3PH").astype(int)
    g = d.groupby(["date", "installer_id"])
    out = g.agg(n=("_m", "size"), n3=("_is3", "sum"), first=("_m", "min"), last=("_m", "max"),
                site=("_site", lambda s: s.mode().iloc[0] if not s.mode().empty else "Unspecified")).reset_index()
    out["avg"] = ((out["last"] - out["first"]) / (out["n"] - 1)).where(out["n"] > 1)
    out["measured"] = (out["n"] > min_installs) & out["avg"].gt(0)
    out["start"] = (out["first"] - out["avg"]).where(out["measured"])
    out["on_time"] = (out["start"] <= tgt).where(out["measured"])
    out["late"] = (out["start"] - tgt).clip(lower=0).where(out["measured"])
    out["gain_start"] = (out["late"] / out["avg"]).where(out["measured"]).fillna(0.0)
    out["with_start"] = out["n"] + out["gain_start"]
    out["with_both"] = out["with_start"].clip(lower=daily)
    out["name"] = out["installer_id"].map(tech_name_for)
    out["supervisor"] = out["installer_id"].map(supervisor_of)
    return out[cols].sort_values(["date", "name"]).reset_index(drop=True)


def lead_lag_summary(days: pd.DataFrame, team_days: int, month_days: int) -> dict:
    """The lead and lag figures for a group of installer-days.

    Per-month figures scale the group's installs over the days the team
    worked in the period (`team_days`) to a full month's working days, so an
    installer's absences count against them exactly as they did."""
    if days is None or days.empty:
        return {"installers": 0, "idays": 0, "installs": 0}
    scale = (month_days / team_days) if team_days else 0.0
    m = days[days["measured"]]
    n = int(days["n"].sum())
    inst = int(days["installer_id"].nunique())
    s = {
        "installers": inst, "idays": len(days), "installs": n, "n3": int(days["n3"].sum()),
        "measured": len(m), "ontime_days": int(m["on_time"].sum()) if len(m) else 0,
        "ontime_pct": (float(m["on_time"].mean()) * 100) if len(m) else None,
        "median_start": float(m["start"].median()) if len(m) else None,
        "avg_late": float(m["late"].mean()) if len(m) else None,
        "avg_min": float(days["avg"].dropna().mean()) if days["avg"].notna().any() else None,
        "per_day": float(days["n"].mean()),
        "per_day_start": float(days["with_start"].mean()),
        "per_day_both": float(days["with_both"].mean()),
        "below_target": int((days["n"] < LL_DAILY_TARGET).sum()),
        "month_now": n * scale,
        "month_start": float(days["with_start"].sum()) * scale,
        "month_both": float(days["with_both"].sum()) * scale,
    }
    s["month_gain"] = s["month_both"] - s["month_now"]
    s["per_inst_month_now"] = s["month_now"] / inst if inst else 0.0
    s["per_inst_month_both"] = s["month_both"] / inst if inst else 0.0
    s["per_inst_month_gain"] = s["month_gain"] / inst if inst else 0.0
    s["share3"] = (s["n3"] / n) if n else 0.0
    return s


def _ll_billing(total: float, share3: float) -> float:
    """A month's billing at `total` installs (1PH + 3PH at the given 3PH share),
    slab incentive on the whole count — the same formula as the Expenses tab."""
    total = int(round(max(0.0, total)))
    if total <= 0:
        return 0.0
    n3 = int(round(total * share3))
    n1 = total - n3
    return (calculate_1ph_incentive_billing(n1, n3)["total_cost"]
            + calculate_3ph_billing(n3, n1)["total_cost"])


def lead_lag_money(now: float, with_: float, share3: float, fixed: float, rate1: float, rate3: float,
                   project_now: float, project_share3: float) -> dict:
    """Revenue, cost and profit a month for a group, now and with the leads met.

    Revenue: the group's share of the project's billing now, plus what the
    extra installs add on top — so the extra installs earn the slab incentive
    the PROJECT's count reaches, not a slab worked out for the group alone.
    Cost: the group's fixed cost stays the same; variable cost grows with
    installs at the 1PH / 3PH rates."""
    project_now = max(project_now, now)
    base = _ll_billing(project_now, project_share3)
    rev_now = base * (now / project_now) if project_now else 0.0
    rev_with = rev_now + (_ll_billing(project_now + (with_ - now), project_share3) - base)
    var_rate = rate1 * (1 - share3) + rate3 * share3
    cost_now, cost_with = fixed + var_rate * now, fixed + var_rate * with_
    per = lambda a, b: (a / b) if b else None
    return {
        "rev_now": rev_now, "rev_with": rev_with,
        "cost_now": cost_now, "cost_with": cost_with,
        "cpi_now": per(cost_now, now), "cpi_with": per(cost_with, with_),
        "profit_now": rev_now - cost_now, "profit_with": rev_with - cost_with,
        "ppi_now": per(rev_now - cost_now, now), "ppi_with": per(rev_with - cost_with, with_),
    }


def _execute_push(parsed_records, source_label="install(s)", rerun: bool = True):
    """The actual write logic — no double-count risk gating. Called either
    directly (no risk detected) or after the supervisor explicitly confirms
    past a detected risk via the pending-confirmation banner.

    rerun=False is the automatic Analytics sync: it saves and returns the
    number of installs added (-1 if a save failed) instead of reloading the
    page part-way through the caller."""
    if not parsed_records:
        if rerun:
            st.warning("⚠️ No records to push.")
        return 0

    # Defense-in-depth: every caller already filters to INSTALLER_ID_PREFIX
    # (TL_) before parsing, but enforce it here too so the rule holds even if
    # a future caller forgets.
    non_tl_filtered = sum(1 for rec in parsed_records if not is_valid_installer_id(rec.get("installer_id")))
    parsed_records = [rec for rec in parsed_records if is_valid_installer_id(rec.get("installer_id"))]
    if not parsed_records:
        if rerun:
            st.warning(f"⚠️ No {INSTALLER_ID_PREFIX} installer records to push.")
        return 0

    detail_cols = ["location", "meter_type", "sno", "old_meter_no", "new_meter_no", "lat", "long", "change_slip", "check_meter",
                   "sc_no", "final_kwh", "po_no", "po_date"]
    df_log_existing = get_data_fresh("UploadedInstallLog")
    if df_log_existing.empty:
        df_log_existing = pd.DataFrame(columns=["key", "date", "time", "installer_id", "tech_name", "source"] + detail_cols)
    for col in detail_cols + ["source"]:
        if col not in df_log_existing.columns:
            df_log_existing[col] = ""

    existing_keys = set(df_log_existing["key"].values) if "key" in df_log_existing.columns else set()
    key_to_idx = {k: i for i, k in zip(df_log_existing.index, df_log_existing["key"].values)} if "key" in df_log_existing.columns else {}

    new_log_rows = []
    dates_seen, dates_with_new, unmapped_ids = set(), set(), set()
    backfilled_count = 0
    for rec in parsed_records:
        dates_seen.add(rec["date"])
        key = install_key(rec)
        if key in existing_keys:
            idx = key_to_idx[key]
            filled_something = False
            for col in detail_cols:
                new_val = rec.get(col)
                if new_val in (None, ""):
                    continue
                existing_val = df_log_existing.at[idx, col]
                existing_blank = existing_val in (None, "", "Unspecified") or (isinstance(existing_val, float) and pd.isna(existing_val))
                if existing_blank:
                    df_log_existing.at[idx, col] = str(new_val)
                    filled_something = True
            if filled_something:
                backfilled_count += 1
            continue
        existing_keys.add(key)
        tech_name = tech_login_lookup.get(rec["installer_id"].lower())
        if tech_name is None:
            tech_name = rec["installer_id"]
            unmapped_ids.add(rec["installer_id"])
        new_log_rows.append({
            "key": key, "date": rec["date"], "time": rec["time"],
            "installer_id": rec["installer_id"], "tech_name": tech_name,
            "location": rec.get("location") or "Unspecified",
            "meter_type": rec.get("meter_type") or "",
            "sno": rec.get("sno") or "", "old_meter_no": rec.get("old_meter_no") or "",
            "new_meter_no": rec.get("new_meter_no") or "",
            "lat": rec.get("lat") or "", "long": rec.get("long") or "",
            "change_slip": rec.get("change_slip") or "",
            "check_meter": rec.get("check_meter") or "",
            "sc_no": rec.get("sc_no") or "", "final_kwh": rec.get("final_kwh") or "",
            "po_no": rec.get("po_no") or "", "po_date": rec.get("po_date") or "",
            "source": source_label,
        })
        dates_with_new.add(rec["date"])

    # Every record in this batch belongs on the map — not only the brand-new
    # ones. Records already in the install log (pushed before MapRecords
    # existed, or when a mirror write failed) were otherwise never mirrored,
    # because the paths below that find "nothing new" returned before the
    # mirror ran. The mirror is an upsert, so re-sending known rows is safe.
    map_batch = []
    for rec in parsed_records:
        map_batch.append({
            "key": install_key(rec),
            "date": rec["date"], "time": rec["time"], "installer_id": rec["installer_id"],
            "tech_name": tech_name_for(rec["installer_id"]), "location": rec.get("location") or "",
            "sno": rec.get("sno") or "", "old_meter_no": rec.get("old_meter_no") or "",
            "new_meter_no": rec.get("new_meter_no") or "",
            "lat": rec.get("lat") or "", "long": rec.get("long") or "",
        })

    fully_dup_dates = dates_seen - dates_with_new

    if not new_log_rows and not backfilled_count:
        map_changed, map_ok = mirror_records_to_map(map_batch)
        if not rerun:
            return 0
        if map_changed:
            st.success(f"✅ Installs were already recorded — added/updated {map_changed} record(s) on the Map.")
            st.rerun()
        st.info(f"Installs for {', '.join(sorted(dates_seen))} are already recorded and already on the Map.")
        return 0

    # 1) append/update raw log rows (dedup + detail ledger)
    updated_log = pd.concat([df_log_existing, pd.DataFrame(new_log_rows)], ignore_index=True) if new_log_rows else df_log_existing

    if not new_log_rows:
        if safe_update("UploadedInstallLog", updated_log):
            mirror_records_to_map(map_batch)
            if not rerun:
                return 0
            st.success(f"✅ No new installs, but filled in missing details for {backfilled_count} existing record(s).")
            st.rerun()
        return 0 if rerun else -1

    # 2) aggregate the NEW rows only, by date + tech_name + location
    new_log_df = pd.DataFrame(new_log_rows)
    _phase = meter_phases(new_log_df["meter_type"])
    new_log_df["is_1ph"] = _phase == "1PH"
    new_log_df["is_3ph"] = _phase == "3PH"
    unclassified = int((~new_log_df["is_1ph"] & ~new_log_df["is_3ph"]).sum())
    agg = new_log_df.groupby(["date", "tech_name", "location"]).agg(
        d_1ph=("is_1ph", "sum"), d_3ph=("is_3ph", "sum"), installer_id=("installer_id", "first")
    ).reset_index()

    # 3) merge deltas into Installations sheet
    df_inst_existing = get_data_fresh("Installations")
    if df_inst_existing.empty:
        df_inst_existing = pd.DataFrame(columns=["date", "tech_name", "installer_id", "location", "qty_1ph", "qty_3ph"])
    for col in ["qty_1ph", "qty_3ph"]:
        if col in df_inst_existing.columns:
            df_inst_existing[col] = pd.to_numeric(df_inst_existing[col], errors="coerce").fillna(0).astype(int)
    if "installer_id" not in df_inst_existing.columns:
        df_inst_existing["installer_id"] = ""

    for _, arow in agg.iterrows():
        mask = (
            (df_inst_existing.get("date") == arow["date"]) &
            (df_inst_existing.get("tech_name") == arow["tech_name"]) &
            (df_inst_existing.get("location") == arow["location"])
        ) if not df_inst_existing.empty else pd.Series([], dtype=bool)
        if not df_inst_existing.empty and mask.any():
            df_inst_existing.loc[mask, "qty_1ph"] += int(arow["d_1ph"])
            df_inst_existing.loc[mask, "qty_3ph"] += int(arow["d_3ph"])
            # Backfill installer_id on a matching row that predates this field (e.g. old manual entries).
            blank_id_mask = mask & (df_inst_existing["installer_id"].astype(str).str.strip() == "")
            if blank_id_mask.any():
                df_inst_existing.loc[blank_id_mask, "installer_id"] = arow["installer_id"]
        else:
            df_inst_existing = pd.concat([df_inst_existing, pd.DataFrame([{
                "date": arow["date"], "tech_name": arow["tech_name"], "installer_id": arow["installer_id"], "location": arow["location"],
                "qty_1ph": int(arow["d_1ph"]), "qty_3ph": int(arow["d_3ph"]),
            }])], ignore_index=True)

    # Only the backfill path changes existing rows; otherwise append.
    log_saved = (safe_update("UploadedInstallLog", updated_log) if backfilled_count
                 else (append_rows("UploadedInstallLog", new_log_rows, list(updated_log.columns))
                       or safe_update("UploadedInstallLog", updated_log)))
    if safe_update("Installations", df_inst_existing) and log_saved:
        _, map_ok = mirror_records_to_map(map_batch)
        if not map_ok:
            st.session_state["map_sync_warning"] = (
                f"⚠️ {len(new_log_rows)} install(s) were saved to Installs data, but syncing them to the "
                "Map tab failed. This almost always means the 'MapRecords' worksheet tab doesn't exist yet "
                "in your Google Sheet — add it (same columns as UploadedInstallLog: key, date, time, "
                "installer_id, tech_name, location, sno, old_meter_no, new_meter_no, lat, long), then "
                "re-upload the same file to backfill the map."
            )
        st.success(f"✅ Added {len(new_log_rows)} new {source_label} across {len(dates_with_new)} date(s).")
        if backfilled_count:
            st.info(f"ℹ️ Also filled in missing details for {backfilled_count} existing record(s).")
        if fully_dup_dates:
            st.warning(f"⚠️ Already fully recorded, skipped: {', '.join(sorted(fully_dup_dates))}")
        if unmapped_ids:
            st.info(f"ℹ️ No technician mapping found for: {', '.join(sorted(unmapped_ids))} — used their login ID as the name. Add a 'login_id' to that technician in Admin to map it to a display name next time.")
        if unclassified:
            st.warning(f"⚠️ {unclassified} record(s) had no meter type on file and weren't counted toward 1PH/3PH totals.")
        if non_tl_filtered:
            st.warning(f"⚠️ {non_tl_filtered} record(s) with a non-{INSTALLER_ID_PREFIX} installer ID were filtered out and not saved.")
        if not rerun:
            return len(new_log_rows)
        st.rerun()
    return 0 if rerun else -1


def mirror_records_to_map(records) -> tuple:
    """One-way sync: install data pushed into Installations — via the
    Installs-tab bulk upload, the Installs-tab Legacy Data upload, or the
    Analytics 'Update Installs' push — also lands in MapRecords so it shows
    up on the Map tab. This never runs in the other direction: the Map tab's
    own Legacy Data upload writes only to MapRecords and never calls this or
    touches Installations/UploadedInstallLog at all.
    Returns (added_count, ok) — ok is False if the write to MapRecords
    itself failed (most commonly because the 'MapRecords' worksheet tab
    doesn't exist yet in the Google Sheet)."""
    if not records:
        return 0, True
    map_cols = ["key", "date", "time", "installer_id", "tech_name", "location", "sno", "old_meter_no", "new_meter_no", "lat", "long"]
    df_map_existing = get_data_fresh("MapRecords")
    if df_map_existing.empty:
        df_map_existing = pd.DataFrame(columns=map_cols)
    for col in map_cols:
        if col not in df_map_existing.columns:
            df_map_existing[col] = ""
    key_to_idx = {k: i for i, k in zip(df_map_existing.index, df_map_existing["key"].values)}

    def _blank(v):
        return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() in ("", "nan", "Unspecified")

    new_map_rows = []
    filled = 0
    for rec in records:
        key = rec.get("key") or f"{rec.get('date')}||{rec.get('time')}||{rec.get('installer_id')}"
        if key in key_to_idx:
            # Upsert, not skip. A map row can exist with no coordinates (it was
            # mirrored before the Analytics file carrying lat/long arrived);
            # skipping it outright left that pin off the map permanently.
            idx = key_to_idx[key]
            changed = False
            for col in map_cols:
                if col == "key":
                    continue
                new_val = rec.get(col)
                if not _blank(new_val) and _blank(df_map_existing.at[idx, col]):
                    df_map_existing.at[idx, col] = str(new_val)
                    changed = True
            filled += int(changed)
            continue
        row = {col: rec.get(col, "") for col in map_cols}
        row["key"] = key
        key_to_idx[key] = None
        new_map_rows.append(row)

    if not new_map_rows and not filled:
        return 0, True
    updated_map = (pd.concat([df_map_existing, pd.DataFrame(new_map_rows)], ignore_index=True)
                   if new_map_rows else df_map_existing)
    if new_map_rows and not filled:
        ok = append_rows("MapRecords", new_map_rows, map_cols) or safe_update("MapRecords", updated_map)
    else:
        ok = safe_update("MapRecords", updated_map)
    return len(new_map_rows) + filled, ok


_RUN_FRESH = set()   # batch versions this run has read straight from Google


def get_data_fresh(worksheet: str) -> pd.DataFrame:
    """The sheet as it is in Google right now, not this app's cached copy.
    Two copies of the app write to the same install sheets — the PC
    auto-loader and the Streamlit Cloud app — and each only knows its own
    recent writes. Checking "already recorded?" against a cached copy let the
    second one record the same installs again, so every write reads fresh.

    The batched read brings back every worksheet at once, so once this run
    has fetched it fresh, the other sheets in it are fresh too: a push that
    checks the log and then Installations makes one trip to Google, not four.
    Any write in between changes the version and the next call fetches again."""
    batched = worksheet in SHEET_TABS and not st.session_state.get("_batch_read_off")
    if batched and _batch_version() in _RUN_FRESH:
        return get_data(worksheet)
    _bump_sheet_version(worksheet)
    if batched:
        _RUN_FRESH.add(_batch_version())
    return get_data(worksheet)


# Details that can be completed on an install already in the log without
# touching any count. Section and meter type are left alone: they decide which
# Installations row and which of 1PH / 3PH an install was counted under.
FILLABLE_DETAILS = ("sno", "old_meter_no", "new_meter_no", "lat", "long", "change_slip", "check_meter",
                    "sc_no", "final_kwh", "po_no", "po_date")


def _is_blank(v) -> bool:
    if v is None:
        return True
    try:
        if pd.isna(v):
            return True
    except (TypeError, ValueError):
        pass
    return str(v).strip().lower() in ("", "nan", "none")


def fill_log_details_from_analytics() -> int:
    """Complete install-log rows whose Consumer No (or meter numbers, or
    coordinates) is blank, from the Analytics record with the same key.

    An install pushed from Analytics is never sent again once it is in the log
    — Update Installs only sends installs the log doesn't have — so if it first
    arrived without its Consumer No, a later file that has it filled Analytics
    but never the log, and the Customer Report couldn't give it a section code.
    Returns the number of log rows completed; counts never change."""
    log = get_data_fresh("UploadedInstallLog")
    araw = get_data_fresh("AnalyticsRaw")
    if log.empty or araw.empty or "key" not in log.columns or "key" not in araw.columns:
        return 0
    cols = [c for c in FILLABLE_DETAILS if c in araw.columns]
    src = araw.drop_duplicates("key").set_index("key")
    for c in cols:
        if c not in log.columns:
            log[c] = ""
    changed_idx = []
    for i, k in zip(log.index, log["key"]):
        if k not in src.index:
            continue
        did = False
        for c in cols:
            new = src.at[k, c]
            if _is_blank(log.at[i, c]) and not _is_blank(new):
                log.at[i, c] = str(new)
                did = True
        if did:
            changed_idx.append(i)
    if not changed_idx or not safe_update("UploadedInstallLog", log):
        return 0
    rows = log.loc[changed_idx]
    mirror_records_to_map([{c: (r.get(c, "") if not _is_blank(r.get(c, "")) else "")
                            for c in ("key", "date", "time", "installer_id", "tech_name", "location",
                                      "sno", "old_meter_no", "new_meter_no", "lat", "long")}
                           for _, r in rows.iterrows()])
    return len(changed_idx)


SLIP_MIN_DIGITS = 6   # change slip numbers are 6 digits; anything shorter is a typing slip


def change_slip_check(day_df: pd.DataFrame):
    """Change slip entries to correct, for the installs being viewed: a slip
    number used on more than one install (checked against every install on
    record, not only that day), or one shorter than SLIP_MIN_DIGITS digits.
    Returns (issues, per-installer summary); both empty when the installs
    carry no change slip data yet."""
    cols = ["key", "date", "time", "installer_id", "sno", "change_slip"]
    if day_df.empty or "change_slip" not in day_df.columns:
        return pd.DataFrame(), pd.DataFrame()
    frames = [f[[c for c in cols if c in f.columns]] for f in (day_df, get_data("AnalyticsRaw"), install_log_prepared())
              if not f.empty and has_col(f, "key", "change_slip")]
    pool = pd.concat(frames, ignore_index=True).drop_duplicates("key")
    for c in cols:
        if c not in pool.columns:
            pool[c] = ""
    pool["slip"] = pool["change_slip"].map(change_slip_no)
    pool = pool[pool["slip"] != ""]
    # Only slips seen on two or more installs, so the lookup below stays small.
    counts = pool["slip"].value_counts()
    repeats = {sl: g.sort_values(["date", "time"]) for sl, g in pool[pool["slip"].isin(counts[counts > 1].index)].groupby("slip")}

    day = day_df.copy()
    day["slip"] = day["change_slip"].map(change_slip_no)
    issues, summ = [], {}
    for _, r in day.sort_values(["installer_id", "time"]).iterrows():
        inst, sl = str(r["installer_id"]), r["slip"]
        s_ = summ.setdefault(inst, {"Installer": inst, "Installs": 0, "Slip Entered": 0, "No Slip": 0,
                                    "Repeated": 0, f"Under {SLIP_MIN_DIGITS} Digits": 0})
        s_["Installs"] += 1
        if not sl:
            s_["No Slip"] += 1
            continue
        s_["Slip Entered"] += 1
        probs = []
        if len(sl) < SLIP_MIN_DIGITS:
            probs.append(f"Only {len(sl)} digit(s)")
            s_[f"Under {SLIP_MIN_DIGITS} Digits"] += 1
        if sl in repeats:
            others = repeats[sl][repeats[sl]["key"] != r["key"]]
            if not others.empty:
                o = others.iloc[0]
                when = str(o["time"])[:5] if str(o["date"]) == str(r["date"]) else f'{o["date"]} {str(o["time"])[:5]}'
                probs.append(f'Repeated — also on {clean_id_value(o["sno"]) or "another install"} '
                             f'({o["installer_id"]}, {when})' + (f" +{len(others) - 1} more" if len(others) > 1 else ""))
                s_["Repeated"] += 1
        if probs:
            issues.append({"Installer": inst, "Time": str(r["time"])[:5],
                           "Consumer No": clean_id_value(r.get("sno", "")), "Change Slip No": sl,
                           "Problem": "; ".join(probs)})
    summary = pd.DataFrame(summ.values())
    if not summary.empty:
        summary = summary.sort_values("Installer", key=lambda c: c.str.upper()).reset_index(drop=True)
        summary = pd.concat([summary, pd.DataFrame([{"Installer": "TOTAL", **{c: int(summary[c].sum())
                                                                          for c in summary.columns[1:]}}])],
                            ignore_index=True)
    return pd.DataFrame(issues, columns=["Installer", "Time", "Consumer No", "Change Slip No", "Problem"]), summary


def install_log_duplicate_fix() -> dict:
    """Plan the clean-up of installs recorded twice in UploadedInstallLog (same
    date + time + installer key). Returns {} when there are none, else:
      n_dups     — extra rows to remove
      log_clean  — the log with every key kept once (first copy)
      inst_new   — Installations with each upload-backed row on the affected
                   dates set to what the cleaned log says
      changes    — table of the Installations rows that change
    Rows with no upload history (typed in by hand) are left as they are."""
    log = get_data_fresh("UploadedInstallLog")
    if log.empty or "key" not in log.columns:
        return {}
    dup = log["key"].duplicated(keep="first")
    if not dup.any():
        return {}
    clean = log[~dup].copy()
    dates = set(log.loc[dup, "date"].astype(str))
    c = clean[clean["date"].astype(str).isin(dates)].copy()
    c["_ph"] = meter_phases(c["meter_type"]) if "meter_type" in c.columns else ""
    derived = c.groupby(["date", "tech_name", "location"]).agg(
        n1=("_ph", lambda x: int((x == "1PH").sum())), n3=("_ph", lambda x: int((x == "3PH").sum())),
        installer_id=("installer_id", "first")).reset_index()
    inst = get_data_fresh("Installations").copy()
    for col in ("qty_1ph", "qty_3ph"):
        inst[col] = pd.to_numeric(inst[col], errors="coerce").fillna(0).astype(int) if col in inst.columns else 0
    changes = []
    for _, d in derived.iterrows():
        m = ((inst["date"].astype(str) == str(d["date"])) & (inst["tech_name"] == d["tech_name"])
             & (inst["location"] == d["location"])) if not inst.empty else pd.Series([], dtype=bool)
        if not inst.empty and m.any():
            first = inst.index[m][0]
            was1, was3 = int(inst.loc[m, "qty_1ph"].sum()), int(inst.loc[m, "qty_3ph"].sum())
            if (was1, was3) != (int(d["n1"]), int(d["n3"])):
                inst.loc[m, ["qty_1ph", "qty_3ph"]] = 0
                inst.at[first, "qty_1ph"], inst.at[first, "qty_3ph"] = int(d["n1"]), int(d["n3"])
                changes.append({"Date": d["date"], "Technician": d["tech_name"], "Location": d["location"],
                                "Was 1PH": was1, "Was 3PH": was3, "Now 1PH": int(d["n1"]), "Now 3PH": int(d["n3"])})
        else:
            inst = pd.concat([inst, pd.DataFrame([{"date": d["date"], "tech_name": d["tech_name"],
                                                   "installer_id": d["installer_id"], "location": d["location"],
                                                   "qty_1ph": int(d["n1"]), "qty_3ph": int(d["n3"])}])],
                             ignore_index=True)
            changes.append({"Date": d["date"], "Technician": d["tech_name"], "Location": d["location"],
                            "Was 1PH": 0, "Was 3PH": 0, "Now 1PH": int(d["n1"]), "Now 3PH": int(d["n3"])})
    return {"n_dups": int(dup.sum()), "dates": sorted(dates), "log_clean": clean,
            "inst_new": inst, "changes": pd.DataFrame(changes)}


def apply_install_log_duplicate_fix(plan: dict) -> bool:
    """Carry out an install_log_duplicate_fix() plan: the install log with each
    install once, Installations matching it, and the map without repeats."""
    if not plan:
        return True
    ok = safe_update("UploadedInstallLog", plan["log_clean"])
    ok = ok and safe_update("Installations", plan["inst_new"])
    mp = get_data_fresh("MapRecords")
    if ok and not mp.empty and "key" in mp.columns and mp["key"].duplicated().any():
        safe_update("MapRecords", mp.drop_duplicates("key", keep="first"))
    return ok


def push_parsed_records_to_installations(parsed_records, source_label="install(s)"):
    """Entry point used by all upload paths (Installs bulk upload, Legacy Data
    upload, Analytics 'Update Installs'). Before writing anything, checks for
    a specific double-count risk: merging new upload records onto a
    date+technician+location combo whose current Installations quantity has
    ZERO backing rows in UploadedInstallLog — meaning that quantity came
    entirely from a manual entry. Adding on top of it blindly could double
    count the same real installs the supervisor already logged by hand. If
    that risk is found, the push is held for one explicit confirmation
    (rendered as a banner near the top of the app) instead of silently
    merging. If a combo already has upload history, adding more is treated as
    legitimate additional installs and proceeds immediately, same as before."""
    if not parsed_records:
        st.warning("⚠️ No records to push.")
        return

    valid_records = [rec for rec in parsed_records if is_valid_installer_id(rec.get("installer_id"))]
    if not valid_records:
        st.warning(f"⚠️ No {INSTALLER_ID_PREFIX} installer records to push.")
        return

    df_log_existing = get_data_fresh("UploadedInstallLog")
    existing_keys = set(df_log_existing["key"].values) if not df_log_existing.empty and "key" in df_log_existing.columns else set()
    candidate_new = [rec for rec in valid_records if install_key(rec) not in existing_keys]

    risky = []
    if candidate_new:
        tmp_df = pd.DataFrame(candidate_new)
        tmp_df["tech_name"] = tmp_df["installer_id"].apply(tech_name_for)
        if "location" in tmp_df.columns:
            tmp_df["location"] = tmp_df["location"].apply(lambda x: x if x else "Unspecified")
        else:
            tmp_df["location"] = "Unspecified"
        grp = tmp_df.groupby(["date", "tech_name", "location"]).size().reset_index(name="new_count")

        df_inst_existing = get_data_fresh("Installations")
        log_has_cols = not df_log_existing.empty and has_col(df_log_existing, "date", "tech_name", "location")
        inst_has_cols = not df_inst_existing.empty and has_col(df_inst_existing, "date", "tech_name", "location", "qty_1ph", "qty_3ph")

        for _, row in grp.iterrows():
            prior_mask = (
                (df_log_existing["date"] == row["date"]) & (df_log_existing["tech_name"] == row["tech_name"]) & (df_log_existing["location"] == row["location"])
            ) if log_has_cols else pd.Series([], dtype=bool)
            if int(prior_mask.sum()) > 0:
                continue  # this combo already has upload provenance — safe to add more

            inst_mask = (
                (df_inst_existing["date"] == row["date"]) & (df_inst_existing["tech_name"] == row["tech_name"]) & (df_inst_existing["location"] == row["location"])
            ) if inst_has_cols else pd.Series([], dtype=bool)
            if inst_mask.any():
                existing_qty = int(
                    pd.to_numeric(df_inst_existing.loc[inst_mask, "qty_1ph"], errors="coerce").fillna(0).sum()
                    + pd.to_numeric(df_inst_existing.loc[inst_mask, "qty_3ph"], errors="coerce").fillna(0).sum()
                )
                if existing_qty > 0:
                    risky.append({
                        "Date": row["date"], "Technician": row["tech_name"], "Location": row["location"],
                        "Existing Qty (manual entry, no upload history)": existing_qty,
                        "New From This Upload": int(row["new_count"]),
                    })

    if risky:
        # Hold back ONLY the technician/day/location rows at risk; everything
        # else saves now. Holding the whole upload meant one manual entry
        # stopped a master file entirely — and the PC auto-loader, with nobody
        # to confirm, never saved anything.
        risky_combos = {(r_["Date"], r_["Technician"], r_["Location"]) for r_ in risky}

        def _at_risk(rec):
            return (rec["date"], tech_name_for(rec["installer_id"]), rec.get("location") or "Unspecified") in risky_combos
        held = [rec for rec in parsed_records if _at_risk(rec)]
        safe = [rec for rec in parsed_records if not _at_risk(rec)]
        st.session_state["pending_push"] = {"records": held, "source_label": source_label, "risky": risky}
        if safe:
            _execute_push(safe, source_label)     # saves, then reruns to show the held rows
            return
        st.rerun()
        return

    _execute_push(parsed_records, source_label)


# ── Automatic install-log sync from Analytics ─────────────────────────────────
# Installs reach the install log (and Installations, stock, billing) on their
# own: every time new installs land in Analytics — a file uploaded here, or by
# the PC auto-loader — everything that can be recorded is recorded straight
# away. Nothing is added twice: an install is matched on date + time +
# installer, as before. Two kinds of possible double count are HELD for a
# person to decide, and shown on the Analytics tab under Install Log:
#   * the same Consumer No twice on one day (the first is recorded, the
#     repeat waits) — almost always the same install entered twice;
#   * uploads for a technician-day that already has a MANUAL count and no
#     uploads behind it — the uploads may be the same installs counted again.
# A held install someone decides not to record is marked "discard" in
# AnalyticsRaw's `review` column, so it is never offered again.
SYNC_RETRY_SEC = 60        # catch-up: how often the tab retries a sync that didn't finish
REVIEW_COL = "review"
_PUSH_DETAIL_COLS = ["location", "meter_type", "sno", "old_meter_no", "new_meter_no", "lat", "long", "change_slip", "check_meter",
                     "sc_no", "final_kwh", "po_no", "po_date"]


def analytics_pending(fresh: bool = False) -> dict:
    """Analytics installs not in the install log yet, split three ways:
      ready      — can be recorded now;
      sno_repeat — same Consumer No as an install already recorded (or an
                   earlier one in this batch) on the same day; `first` says which;
      manual     — on a technician-day whose Installations count came from a
                   manual entry with no uploads behind it; `manual_combos`
                   lists those days with both counts.
    Installs marked "discard" are left out entirely."""
    getter = get_data_fresh if fresh else get_data
    araw = getter("AnalyticsRaw")
    log = getter("UploadedInstallLog")
    inst = getter("Installations")
    empty = pd.DataFrame()
    out = {"ready": empty, "sno_repeat": empty, "manual": empty, "manual_combos": [], "total": 0, "discarded": 0}
    if araw.empty or not has_col(araw, "key", "date", "time", "installer_id"):
        return out
    v = araw[araw["installer_id"].apply(is_valid_installer_id)].copy()
    logk = set(log["key"]) if not log.empty and "key" in log.columns else set()
    if REVIEW_COL in v.columns:
        _disc = v[REVIEW_COL].astype(str).str.strip().str.lower() == "discard"
        out["discarded"] = int(v.loc[_disc & ~v["key"].isin(logk), "key"].nunique())
        v = v[~_disc | v["key"].isin(logk)]
    out["total"] = int(v["key"].nunique())
    pend = v[~v["key"].isin(logk)].drop_duplicates("key").copy()
    if pend.empty:
        return out
    for c in _PUSH_DETAIL_COLS:
        if c not in pend.columns:
            pend[c] = ""
        pend[c] = pend[c].astype(str).replace({"nan": "", "None": ""}).str.strip()
    pend["tech_name"] = pend["installer_id"].apply(tech_name_for)
    pend["location"] = pend["location"].replace("", "Unspecified")
    pend = pend.sort_values(["date", "time"])

    # 1) Same Consumer No twice on one day.
    first_seen = {}
    if not log.empty and has_col(log, "sno", "date", "time"):
        _ls = log.assign(_s=log["sno"].astype(str).str.strip()).sort_values("time")
        for s_, d_, t_, tn_ in zip(_ls["_s"], _ls["date"], _ls["time"],
                                   _ls["tech_name"] if "tech_name" in _ls.columns else _ls["date"]):
            if s_ and s_.lower() != "nan" and (s_, d_) not in first_seen:
                first_seen[(s_, d_)] = f"{t_} · {tn_} (recorded)"
    rep_idx, first_col = [], {}
    for i, s_, d_, t_, tn_ in zip(pend.index, pend["sno"], pend["date"], pend["time"], pend["tech_name"]):
        if not s_:
            continue
        if (s_, d_) in first_seen:
            rep_idx.append(i)
            first_col[i] = first_seen[(s_, d_)]
        else:
            first_seen[(s_, d_)] = f"{t_} · {tn_}"
    sno_rep = pend.loc[rep_idx].copy()
    if not sno_rep.empty:
        sno_rep["first"] = [first_col[i] for i in sno_rep.index]
    rest = pend.drop(index=rep_idx)

    # 2) A manual count with no uploads behind it on the same technician-day.
    # The technician is matched by display name OR login ID: a row saved
    # under "TL_Raghu" and uploads named "Raghu" are the same person's day.
    def _who(name, lid):
        return {("n", str(name).strip().lower()), ("i", str(lid).strip().lower())} - {("n", ""), ("i", "")}
    log_seen = set()
    if not log.empty and has_col(log, "date", "tech_name", "location"):
        _lid = log["installer_id"] if "installer_id" in log.columns else log["tech_name"]
        for d_, n_, i_, l_ in zip(log["date"], log["tech_name"], _lid, log["location"]):
            for w_ in _who(n_, i_):
                log_seen.add((d_, w_, l_))
    inst_rows = []      # (date, who-set, location, qty, tech_name)
    if not inst.empty and has_col(inst, "date", "tech_name", "location", "qty_1ph", "qty_3ph"):
        _q = safe_numeric_col(inst, "qty_1ph") + safe_numeric_col(inst, "qty_3ph")
        _iid = inst["installer_id"] if "installer_id" in inst.columns else inst["tech_name"]
        inst_rows = [(d_, _who(n_, i_), l_, int(q_), n_)
                     for d_, n_, i_, l_, q_ in zip(inst["date"], inst["tech_name"], _iid, inst["location"], _q)]
    risky = {}
    for d_, t_, i_, l_ in set(zip(rest["date"], rest["tech_name"], rest["installer_id"], rest["location"])):
        who = _who(t_, i_)
        if any((d_, w_, l_) in log_seen for w_ in who):
            continue                  # this day already has uploads — safe to add more
        qty = sum(q_ for dd, ww, ll, q_, _ in inst_rows if dd == d_ and ll == l_ and ww & who)
        if qty > 0:
            risky[(d_, t_, l_)] = qty
    m_mask = pd.Series([(d_, t_, l_) in risky for d_, t_, l_ in zip(rest["date"], rest["tech_name"], rest["location"])],
                       index=rest.index, dtype=bool)
    manual = rest[m_mask].copy()
    out["manual_combos"] = [{"date": d_, "tech_name": t_, "location": l_, "manual_qty": q_,
                             "installer_id": str(manual.loc[(manual["date"] == d_) & (manual["tech_name"] == t_)
                                                            & (manual["location"] == l_), "installer_id"].iloc[0]),
                             "uploads": int(((manual["date"] == d_) & (manual["tech_name"] == t_)
                                             & (manual["location"] == l_)).sum())}
                            for (d_, t_, l_), q_ in sorted(risky.items())]
    out.update(ready=rest[~m_mask], sno_repeat=sno_rep, manual=manual)
    return out


def _push_records_from(df: pd.DataFrame) -> list:
    return [{"date": r["date"], "time": r["time"], "installer_id": r["installer_id"],
             **{c: (r[c] if c in df.columns else "") for c in _PUSH_DETAIL_COLS}}
            for _, r in df.iterrows()]


def sync_analytics_to_log() -> dict:
    """Record every Analytics install that can be recorded, now. Called after
    each Analytics upload and, as a catch-up, when the Analytics tab finds
    installs still waiting. Returns {"added", "filled", "held"}; "added" is -1
    when a save failed (the catch-up tries again)."""
    st.session_state["_sync_at"] = time.time()
    filled = fill_log_details_from_analytics()
    if filled:
        st.success(f"✅ Filled in Consumer No / meter details for {filled:,} install(s) already recorded.")
    P = analytics_pending(fresh=True)
    added = 0
    if not P["ready"].empty:
        added = _execute_push(_push_records_from(P["ready"]), "install(s) from Analytics", rerun=False)
        if added < 0:
            st.error("❌ Couldn't save the new installs to the install log — it will try again in a minute.")
    # Only the copy of the app that uploaded retries a failed save (see the
    # Analytics tab), so two copies never record the same installs at once.
    st.session_state["_sync_retry"] = added < 0
    # Self-heal: if an install did get saved twice (two uploads landing at the
    # same moment), keep one copy and set Installations to match the log.
    if added > 0:
        _fix = install_log_duplicate_fix()
        if _fix and apply_install_log_duplicate_fix(_fix):
            st.info(f"ℹ️ Removed {_fix['n_dups']:,} install(s) saved twice in the install log "
                    f"({', '.join(_fix['dates'])}) and corrected Installations.")
    held = len(P["sno_repeat"]) + len(P["manual"])
    if held:
        st.warning(f"⚠️ {held:,} install(s) are waiting for review on the Analytics tab (Install Log) — "
                   "possible duplicates.")
    return {"added": added, "filled": filled, "held": held}


def review_add(keys) -> int:
    """Record held Analytics installs anyway (they are different installs)."""
    araw = get_data_fresh("AnalyticsRaw")
    sel = araw[araw["key"].isin(set(keys))] if not araw.empty else araw
    return _execute_push(_push_records_from(sel), "install(s) from Analytics (reviewed)", rerun=False) if not sel.empty else 0


def review_discard(keys) -> bool:
    """Never record these held Analytics installs (they repeat ones already
    counted). They stay in Analytics, marked, and drop out of the review."""
    araw = get_data_fresh("AnalyticsRaw").copy()
    if araw.empty:
        return False
    if REVIEW_COL not in araw.columns:
        araw[REVIEW_COL] = ""
    araw[REVIEW_COL] = araw[REVIEW_COL].astype(str).replace({"nan": ""})
    araw.loc[araw["key"].isin(set(keys)), REVIEW_COL] = "discard"
    return safe_update("AnalyticsRaw", araw)


def review_use_uploads(combos, manual_df: pd.DataFrame) -> int:
    """The uploads ARE the installs the manual entry counted: remove the manual
    count for each technician-day and record the uploads instead, so the day
    is counted once — with each install's details (map, Customer Report)."""
    inst = get_data_fresh("Installations").copy()
    drop = pd.Series(False, index=inst.index)
    _iid = inst["installer_id"].astype(str).str.strip().str.lower() if "installer_id" in inst.columns else None
    for c_ in combos:
        same_who = inst["tech_name"].astype(str).str.strip().str.lower() == str(c_["tech_name"]).strip().lower()
        if _iid is not None and str(c_.get("installer_id", "")).strip():
            same_who |= _iid == str(c_["installer_id"]).strip().lower()
        drop |= (inst["date"] == c_["date"]) & same_who & (inst["location"] == c_["location"])
    if drop.any() and not safe_update("Installations", inst[~drop].reset_index(drop=True)):
        return -1
    want = {(c_["date"], c_["tech_name"], c_["location"]) for c_ in combos}
    sel = manual_df[[(d_, t_, l_) in want for d_, t_, l_ in
                     zip(manual_df["date"], manual_df["tech_name"], manual_df["location"])]]
    return _execute_push(_push_records_from(sel), "install(s) from Analytics (replaced manual entry)", rerun=False)


def diagnose_installations_discrepancy():
    """Compares each Installations row's quantity against what's purely
    derivable from UploadedInstallLog for that same date+technician+location.
    A row with upload history whose Installations total EXCEEDS its
    upload-derived total suggests a manual entry sitting on top of (and
    possibly duplicating) already-uploaded records — the same pattern the
    push-time risk check (added above) now guards against going forward.
    This surfaces it for anything saved before that check existed."""
    df_inst = get_data("Installations")
    df_log = get_data("UploadedInstallLog")
    if df_inst.empty or not has_col(df_inst, "date", "tech_name", "location", "qty_1ph", "qty_3ph"):
        return pd.DataFrame()

    df_inst = df_inst.copy()
    for col in ["qty_1ph", "qty_3ph"]:
        df_inst[col] = pd.to_numeric(df_inst[col], errors="coerce").fillna(0).astype(int)
    df_inst["Installations Qty"] = df_inst["qty_1ph"] + df_inst["qty_3ph"]

    if not df_log.empty and has_col(df_log, "date", "tech_name", "location"):
        log_counts = df_log.groupby(["date", "tech_name", "location"]).size().reset_index(name="Upload-Derived Qty")
    else:
        log_counts = pd.DataFrame(columns=["date", "tech_name", "location", "Upload-Derived Qty"])

    merged = df_inst.merge(log_counts, on=["date", "tech_name", "location"], how="left")
    merged["Upload-Derived Qty"] = merged["Upload-Derived Qty"].fillna(0).astype(int)
    merged["Implied Manual Qty"] = merged["Installations Qty"] - merged["Upload-Derived Qty"]

    flagged = merged[(merged["Upload-Derived Qty"] > 0) & (merged["Implied Manual Qty"] > 0)].copy()

    # Cause, from the data rather than a guess: how much of each row's extra
    # the old 1PH/3PH rule would have added (installs whose meter type holds
    # both a 1 and a 3). If the fix has already been applied, none of it is.
    if not flagged.empty and has_col(df_log, "meter_type"):
        both = df_log["meter_type"].apply(lambda s: int(("1" in str(s)) and ("3" in str(s))))
        both_counts = df_log.assign(_b=both).groupby(["date", "tech_name", "location"])["_b"].sum()
        phase_fixed = bool(str(get_setting("phase_fix_applied", "")).strip())

        def _cause(r):
            explained = 0 if phase_fixed else int(both_counts.get((r["date"], r["tech_name"], r["location"]), 0))
            extra = int(r["Implied Manual Qty"])
            if explained >= extra:
                return "1PH/3PH double count"
            if explained > 0:
                return f"{explained} double count + {extra - explained} other"
            return "Not in uploads (manual entry or repeat push)"
        flagged["Likely cause"] = flagged.apply(_cause, axis=1)
    else:
        flagged["Likely cause"] = "Not in uploads (manual entry or repeat push)"

    return flagged[["date", "tech_name", "location", "Installations Qty", "Upload-Derived Qty",
                    "Implied Manual Qty", "Likely cause"]].rename(
        columns={"date": "Date", "tech_name": "Technician", "location": "Location"}
    ).sort_values("Implied Manual Qty", ascending=False)


def reduce_rows_to_upload_counts(keys) -> int:
    """For each flagged (date, technician, location), set that Installations
    row to exactly what its uploaded records support — correctly split into
    1PH / 3PH. Removes only the EXTRA on top of the uploads; the uploaded
    installs themselves stay. Returns the number of rows changed."""
    df_inst = get_data("Installations")
    df_log = get_data("UploadedInstallLog")
    if df_inst.empty or df_log.empty or not keys:
        return 0
    df_inst = df_inst.copy()
    for col in ("qty_1ph", "qty_3ph"):
        df_inst[col] = pd.to_numeric(df_inst[col], errors="coerce").fillna(0).astype(int)
    phase = meter_phases(df_log["meter_type"]) if "meter_type" in df_log.columns else pd.Series("", index=df_log.index)
    log = df_log.assign(_1=(phase == "1PH").astype(int), _3=(phase == "3PH").astype(int))
    truth = log.groupby(["date", "tech_name", "location"])[["_1", "_3"]].sum()

    changed = 0
    for d, t, l in keys:
        if (d, t, l) not in truth.index:
            continue
        want_1, want_3 = (int(x) for x in truth.loc[(d, t, l)])
        m = ((df_inst["date"].astype(str) == str(d)) & (df_inst["tech_name"].astype(str) == str(t))
             & (df_inst["location"].astype(str) == str(l)))
        # Only rows that exceed the uploads — a separate, smaller manual row
        # for the same day is a different entry and is left alone.
        m &= (df_inst["qty_1ph"] + df_inst["qty_3ph"]) > (want_1 + want_3)
        for idx in df_inst[m].index:
            df_inst.at[idx, "qty_1ph"] = want_1
            df_inst.at[idx, "qty_3ph"] = want_3
            changed += 1
    if changed and safe_update("Installations", df_inst):
        return changed
    return 0


_DUP_COLUMN_NAMES = {
    "key": "Key", "sno": "SNO", "date": "Date", "time": "Time", "tech_name": "Technician",
    "location": "Location", "meter_type": "Meter Type", "old_meter_no": "Old Meter No",
    "new_meter_no": "New Meter No",
}


def _same_sno_same_day(df: pd.DataFrame, cols) -> pd.DataFrame:
    """Records sharing a Consumer No (SNO) on one date, each cluster together,
    with 'Keep?' pre-set to keep the earliest time and drop the rest."""
    sno_df = df[df["sno"].astype(str).str.strip() != ""].copy()
    if sno_df.empty:
        return pd.DataFrame()
    dup_mask = sno_df.duplicated(subset=["sno", "date"], keep=False)
    dups = sno_df[dup_mask].sort_values(["sno", "date", "time"]).copy()
    if dups.empty:
        return pd.DataFrame()
    dups["Keep?"] = ~dups.duplicated(subset=["sno", "date"], keep="first")
    out = dups[[c for c in list(cols) + ["Keep?"] if c in dups.columns]].rename(columns=_DUP_COLUMN_NAMES)
    return clean_id_columns(out)


def find_sno_duplicates():
    """The highest-confidence duplicate signal: the same Consumer No (SNO)
    appearing more than once in UploadedInstallLog on the SAME date. A given
    service number shouldn't legitimately get a fresh install twice in one
    day — this almost always means the same real install was uploaded twice
    (e.g. once via the regular bulk upload, again via a Legacy Data upload,
    possibly with a slightly different parsed time producing a different
    dedup key). Returns a DataFrame with one row per duplicate record,
    grouped/sorted so each SNO+date cluster sits together, plus a 'Keep?'
    column pre-set to keep only the earliest time in each cluster."""
    df_log = get_data("UploadedInstallLog")
    if df_log.empty or not has_col(df_log, "sno", "date", "time", "key"):
        return pd.DataFrame()
    return _same_sno_same_day(df_log, ["key", "sno", "date", "time", "tech_name", "location", "meter_type",
                                       "old_meter_no", "new_meter_no"])


def find_near_time_duplicates(threshold_seconds: int = 120):
    """Lower-confidence signal: the same installer with two records on the
    same date whose times are within threshold_seconds of each other —
    can indicate the same real install parsed twice with slightly different
    time precision (no SNO to cross-check against). For manual review only —
    no default selection, since two genuinely fast back-to-back installs by
    the same installer are also possible."""
    df_log = get_data("UploadedInstallLog")
    if df_log.empty or not has_col(df_log, "installer_id", "date", "time", "key"):
        return pd.DataFrame()

    flagged_idx = set()
    for (_inst, _d), g in df_log.groupby(["installer_id", "date"]):
        g = g.sort_values("time")
        try:
            secs = g["time"].apply(time_to_minutes) * 60
        except Exception:
            continue
        idx_list = g.index.tolist()
        vals = secs.tolist()
        for i in range(1, len(vals)):
            if (vals[i] - vals[i - 1]) < threshold_seconds:
                flagged_idx.add(idx_list[i - 1])
                flagged_idx.add(idx_list[i])

    if not flagged_idx:
        return pd.DataFrame()
    near = df_log.loc[sorted(flagged_idx)].sort_values(["installer_id", "date", "time"]).copy()
    near["Keep?"] = True  # no default removal suggestion — pure review
    cols = ["key", "installer_id", "tech_name", "date", "time", "location", "sno", "meter_type", "Keep?"]
    cols = [c for c in cols if c in near.columns]
    out = near[cols].rename(columns={
        "key": "Key", "installer_id": "Installer LoginID", "tech_name": "Technician", "date": "Date",
        "time": "Time", "location": "Location", "sno": "SNO", "meter_type": "Meter Type",
    })
    return clean_id_columns(out, ("SNO",))


def parse_install_upload(uploaded_file):
    """Read an uploaded MDM export for the Installs / Map uploaders, reporting
    any problem on screen. Returns the records, or None if there are none."""
    try:
        ws = load_first_data_sheet(uploaded_file)
    except Exception as e:
        st.error(f"❌ Could not open the file: {e}")
        return None
    header_row, col_map = find_header_row(ws, INSTALL_BULK_REQUIRED_HEADERS)
    if header_row is None:
        st.error("❌ Could not find 'Installation Date', 'Installation Time', 'Installer LoginID', 'Section' and 'New Meter Type' columns in this file.")
        return None
    extra = find_optional_cols(ws, header_row, list(DETAIL_FIELD_HEADERS.values()))
    parsed, skipped_non_tl = parse_install_rows(ws, header_row, col_map, extra)
    if not parsed:
        st.warning(f"⚠️ No valid {INSTALLER_ID_PREFIX} installer rows with a date and time were found in this file.")
        return None
    if skipped_non_tl:
        st.caption(f"ℹ️ Ignored {skipped_non_tl} row(s) with a non-{INSTALLER_ID_PREFIX} installer ID.")
    return parsed


def _subtract_from_installations(rows: pd.DataFrame):
    """Take install-log rows that are being removed back out of Installations:
    their 1PH / 3PH counts come off the matching date/technician/location row,
    and a row left at 0 / 0 is dropped."""
    df_inst = get_data("Installations")
    if df_inst.empty or not has_col(df_inst, "date", "tech_name", "location", "qty_1ph", "qty_3ph"):
        return
    for col in ["qty_1ph", "qty_3ph"]:
        df_inst[col] = pd.to_numeric(df_inst[col], errors="coerce").fillna(0).astype(int)
    rows = rows.copy()
    _phase = meter_phases(rows["meter_type"]) if "meter_type" in rows.columns else pd.Series("", index=rows.index)
    rows["is_1ph"] = _phase == "1PH"
    rows["is_3ph"] = _phase == "3PH"
    agg = rows.groupby(["date", "tech_name", "location"]).agg(
        d_1ph=("is_1ph", "sum"), d_3ph=("is_3ph", "sum")
    ).reset_index()
    for _, arow in agg.iterrows():
        mask = (df_inst["date"] == arow["date"]) & (df_inst["tech_name"] == arow["tech_name"]) & (df_inst["location"] == arow["location"])
        if mask.any():
            df_inst.loc[mask, "qty_1ph"] = (df_inst.loc[mask, "qty_1ph"] - int(arow["d_1ph"])).clip(lower=0)
            df_inst.loc[mask, "qty_3ph"] = (df_inst.loc[mask, "qty_3ph"] - int(arow["d_3ph"])).clip(lower=0)
    df_inst = df_inst[~((df_inst["qty_1ph"] == 0) & (df_inst["qty_3ph"] == 0))].reset_index(drop=True)
    safe_update("Installations", df_inst)


def remove_install_log_rows(keys_to_remove) -> int:
    """Removes specific rows (by their 'key') from UploadedInstallLog and
    correctly reverses their 1PH/3PH counts back out of the Installations
    sheet, dropping any Installations row that lands at zero/zero. Returns
    the number of rows removed."""
    keys_to_remove = set(keys_to_remove)
    if not keys_to_remove:
        return 0
    df_log = get_data("UploadedInstallLog")
    if df_log.empty or "key" not in df_log.columns:
        return 0

    is_target = df_log["key"].isin(keys_to_remove)
    removed_rows = df_log[is_target].copy()
    removed_count = len(removed_rows)
    if removed_count == 0:
        return 0

    _subtract_from_installations(removed_rows)

    df_log_clean = df_log[~is_target].reset_index(drop=True)
    safe_update("UploadedInstallLog", df_log_clean)
    return removed_count


def find_map_duplicates():
    """Same-SNO-same-date duplicate check, scoped entirely to MapRecords
    (the Map tab's own independent data — never cross-checked against
    UploadedInstallLog/Installations)."""
    df_map = get_data("MapRecords")
    if df_map.empty or not has_col(df_map, "sno", "date", "time"):
        return pd.DataFrame()
    return _same_sno_same_day(df_map, ["key", "sno", "date", "time", "tech_name", "location",
                                       "old_meter_no", "new_meter_no"])


def remove_map_records(keys_to_remove) -> int:
    """Removes specific rows (by 'key') from MapRecords only. No
    Installations/UploadedInstallLog reversal needed — Map's own data never
    touches inventory counts."""
    keys_to_remove = set(keys_to_remove)
    if not keys_to_remove:
        return 0
    df_map = get_data("MapRecords")
    if df_map.empty or "key" not in df_map.columns:
        return 0
    is_target = df_map["key"].isin(keys_to_remove)
    removed = int(is_target.sum())
    if removed == 0:
        return 0
    safe_update("MapRecords", df_map[~is_target].reset_index(drop=True))
    return removed


def _old_phase_flags(mt):
    """The retired rule, kept ONLY to work out what it added to Installations."""
    s = str(mt)
    return ("1" in s), ("3" in s)


def plan_phase_count_repair():
    """Work out the correction needed to Installations for installs counted
    under the old digit-matching rule. Returns (per_group_df, per_value_df).

    Every row in UploadedInstallLog was added to Installations by the old rule,
    so for each date/technician/location the exact overcount is
        (old 1PH, old 3PH) - (correct 1PH, correct 3PH).
    Applying that difference removes only the misclassification; any manually
    entered quantity on the same row is left exactly as it was."""
    log = get_data("UploadedInstallLog")
    if log.empty or not has_col(log, "date", "tech_name", "location", "meter_type"):
        return pd.DataFrame(), pd.DataFrame()
    log = log.copy()
    old = log["meter_type"].apply(_old_phase_flags)
    log["old_1"] = old.apply(lambda t: int(t[0]))
    log["old_3"] = old.apply(lambda t: int(t[1]))
    new = meter_phases(log["meter_type"])
    log["new_1"] = (new == "1PH").astype(int)
    log["new_3"] = (new == "3PH").astype(int)

    g = log.groupby(["date", "tech_name", "location"])[["old_1", "old_3", "new_1", "new_3"]].sum().reset_index()
    g["d_1ph"] = g["new_1"] - g["old_1"]
    g["d_3ph"] = g["new_3"] - g["old_3"]
    g = g[(g["d_1ph"] != 0) | (g["d_3ph"] != 0)]

    vals = log.groupby("meter_type").agg(Installs=("date", "size"), old_1=("old_1", "max"), old_3=("old_3", "max")).reset_index()
    def _was(r):
        if r.old_1 and r.old_3: return "1PH + 3PH (counted twice)"
        return "1PH" if r.old_1 else ("3PH" if r.old_3 else "not counted")
    vals["Counted before"] = vals.apply(_was, axis=1)
    vals["Counted now"] = vals["meter_type"].apply(lambda v: classify_meter_type(v) or "not counted")
    vals = vals.rename(columns={"meter_type": "Meter type"})[["Meter type", "Installs", "Counted before", "Counted now"]]
    return g, vals.sort_values("Installs", ascending=False)


def apply_phase_count_repair(plan: pd.DataFrame) -> int:
    df = get_data("Installations")
    if df.empty or plan.empty:
        return 0
    df = df.copy()
    for col in ("qty_1ph", "qty_3ph"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    touched = 0
    for _, p in plan.iterrows():
        m = ((df["date"].astype(str) == str(p["date"])) &
             (df["tech_name"].astype(str) == str(p["tech_name"])) &
             (df["location"].astype(str) == str(p["location"])))
        if not m.any():
            continue
        idx = df[m].index[0]
        # Never below the correct upload count. If this row was already reset
        # by "Remove extra" in the discrepancy check, the overcount is already
        # gone — applying the delta again would subtract real installs. The
        # floor makes the two tools safe to use in either order.
        df.at[idx, "qty_1ph"] = max(int(p["new_1"]), int(df.at[idx, "qty_1ph"]) + int(p["d_1ph"]))
        df.at[idx, "qty_3ph"] = max(int(p["new_3"]), int(df.at[idx, "qty_3ph"]) + int(p["d_3ph"]))
        touched += 1
    if touched and safe_update("Installations", df):
        return touched
    return 0


def copy_buttons(items, key: str):
    """Copy-to-clipboard buttons in one row. items = [(label, plain_text, html_or_None)].
    With html, both forms go on the clipboard: e-mail / Word / Sheets paste a
    real table, WhatsApp and SMS paste the plain text. Runs in a frame, so it
    writes through the app page's clipboard (the frame itself may not be allowed)."""
    import json as _js
    btns = "".join(
        f'<button class="cb" data-i="{i}">{_html_mod.escape(lbl)}</button>' for i, (lbl, _t, _h) in enumerate(items))
    data = _js.dumps([{"t": t, "h": h or ""} for _l, t, h in items])
    html_frame(f"""
<style>
  body {{ margin: 0; font-family: "Source Sans Pro", Inter, sans-serif; }}
  .row {{ display: flex; gap: 8px; }}
  .cb {{ flex: 1; height: 40px; border: 1px solid rgba(49,51,63,.2); border-radius: 8px; background: #fff;
        font-size: 15px; color: #31333f; cursor: pointer; }}
  .cb:active {{ background: #f0f2f6; }}
  .cb.ok {{ border-color: #0e9f6e; color: #0e7a55; }}
</style>
<div class="row">{btns}</div>
<script>
const D = {data};
function fallback(t) {{
  const doc = (window.parent && window.parent.document) || document;
  const ta = doc.createElement("textarea"); ta.value = t; ta.setAttribute("readonly", "");
  ta.style.position = "fixed"; ta.style.top = "-1000px"; doc.body.appendChild(ta);
  ta.select(); ta.setSelectionRange(0, t.length);
  let ok = false; try {{ ok = doc.execCommand("copy"); }} catch (e) {{}}
  doc.body.removeChild(ta); return ok;
}}
async function copy(i, b) {{
  const d = D[i]; let ok = false;
  const nav = (window.parent && window.parent.navigator) || navigator;
  try {{
    if (d.h && nav.clipboard && window.parent.ClipboardItem) {{
      await nav.clipboard.write([new window.parent.ClipboardItem({{
        "text/plain": new Blob([d.t], {{type: "text/plain"}}),
        "text/html": new Blob([d.h], {{type: "text/html"}}) }})]);
      ok = true;
    }} else if (nav.clipboard) {{ await nav.clipboard.writeText(d.t); ok = true; }}
  }} catch (e) {{}}
  if (!ok) ok = fallback(d.t);
  const old = b.dataset.l || b.textContent; b.dataset.l = old;
  b.textContent = ok ? "Copied ✓" : "Copy failed — select the text instead";
  b.classList.toggle("ok", ok); setTimeout(() => {{ b.textContent = old; b.classList.remove("ok"); }}, 1800);
}}
document.querySelectorAll(".cb").forEach(b => b.addEventListener("click", () => copy(+b.dataset.i, b)));
</script>""", height=44)


def table_as_message(df: pd.DataFrame) -> tuple:
    """(plain, html) of a small table for pasting into a message. Plain is a
    fixed-width table inside ``` so WhatsApp shows it in monospace with the
    columns lined up; html is a real table for e-mail / Word / Sheets."""
    d = df.astype(str).replace({"nan": "", "None": ""})
    cols = list(d.columns)
    w = {c: max(len(c), *(len(x) for x in d[c])) if len(d) else len(c) for c in cols}
    line = lambda vals: " | ".join(v.ljust(w[c]) for c, v in zip(cols, vals)).rstrip()
    plain = "\n".join(["```", line(cols), "-+-".join("-" * w[c] for c in cols)]
                      + [line(list(r)) for r in d.itertuples(index=False)] + ["```"])
    th = "".join(f'<th style="border:1px solid #999;padding:4px 8px;background:#eee">{_html_mod.escape(c)}</th>' for c in cols)
    trs = "".join("<tr>" + "".join(f'<td style="border:1px solid #999;padding:4px 8px">{_html_mod.escape(v)}</td>' for v in r)
                  + "</tr>" for r in d.itertuples(index=False))
    html = f'<table style="border-collapse:collapse;font-family:Arial,sans-serif;font-size:13px"><tr>{th}</tr>{trs}</table>'
    return plain, html


def render_meter_search(key_prefix: str = "inst", show_heading: bool = True):
    """Search By Meter / Service No. Used both in the Installs tab and in the
    header's quick-search, so there is only one copy to keep correct."""
    if show_heading:
        sec_hdr("search", "Search By Meter / Service No")
    search_query = st.text_input("Search SNO / SC No / Old Meter No / New Meter No", key=f"{key_prefix}_meter_search_box",
                                 placeholder="One or more, separated by comma or ;  e.g. 6521305003733, 6521305002618",
                                 label_visibility="visible" if show_heading else "collapsed")

    # Several numbers at once: split on comma, semicolon, spaces or new lines.
    terms = list(dict.fromkeys(t.strip().lower() for t in _re.split(r"[,;\s]+", search_query) if t.strip()))
    if terms:
        df_search = get_data("UploadedInstallLog")
        if df_search.empty or not has_col(df_search, "sno", "old_meter_no", "new_meter_no"):
            st.info("No install records with meter/SNO details on file yet.")
        else:
            look = ["sno", "sc_no", "old_meter_no", "new_meter_no"]
            for col in look:
                if col not in df_search.columns:
                    df_search[col] = ""
            vals = {c: df_search[c].astype(str).str.lower() for c in look}
            match_mask = pd.Series(False, index=df_search.index)
            found_by = pd.Series("", index=df_search.index)
            missing = []
            for t in terms:
                m = pd.Series(False, index=df_search.index)
                for c in look:
                    m |= vals[c].str.contains(t, na=False, regex=False)
                if not m.any():
                    missing.append(t)
                found_by[m & (found_by == "")] = t
                match_mask |= m
            results = df_search[match_mask]
            if results.empty:
                st.warning(f"⚠️ No matches found for {', '.join(terms)}.")
            else:
                display_cols_map = {
                    "date": "Date", "installer_id": "Installer LoginID", "location": "Section",
                    "sno": "SNO", "sc_no": "SC No", "old_meter_no": "Old Meter No", "new_meter_no": "New Meter No",
                    "lat": "Latitude", "long": "Longitude",
                }
                cols_present = [c for c in display_cols_map if c in results.columns
                                and (c != "sc_no" or results[c].astype(str).str.strip().ne("").any())]
                results_display = results[cols_present].rename(columns=display_cols_map).copy()
                if len(terms) > 1:
                    results_display.insert(0, "Searched", found_by[match_mask].values)
                clean_id_columns(results_display)
                # One "lat,long" value — pastes straight into Google Maps.
                if {"Latitude", "Longitude"} <= set(results_display.columns):
                    _la = results_display["Latitude"].astype(str).str.strip().replace({"nan": "", "None": ""})
                    _lo = results_display["Longitude"].astype(str).str.strip().replace({"nan": "", "None": ""})
                    results_display["Lat/Long"] = [f"{a},{b}" if a and b else "" for a, b in zip(_la, _lo)]
                    results_display = results_display.drop(columns=["Latitude", "Longitude"])
                st.success(f"✅ Found {len(results)} match(es)"
                           + (f" for {len(terms) - len(missing)} of {len(terms)} numbers." if len(terms) > 1 else "."))
                if missing:
                    st.warning(f"⚠️ Not found: {', '.join(missing)}")
                render_scroll_table(results_display, max_height=500)

                # Label: value text, so a result can be pasted into WhatsApp or
                # a ticket without the receiver needing the app.
                blocks = []
                for i, (_, row) in enumerate(results_display.iterrows(), 1):
                    lines = [f"--- Result {i} of {len(results_display)} ---"] if len(results_display) > 1 else []
                    lines += [f"{col}: {row[col]}" for col in results_display.columns if str(row[col]).strip()]
                    blocks.append("\n".join(lines))
                if missing:
                    blocks.append("Not found: " + ", ".join(missing))
                export_text = "\n\n".join(blocks)

                # Keyed on the text itself: a fixed key kept showing the FIRST
                # search's text after a new search (Streamlit keeps a keyed
                # widget's old value).
                _tk = hashlib.md5(export_text.encode()).hexdigest()[:10]
                st.text_area("Copy as text", export_text, height=170, key=f"{key_prefix}_search_export_text_{_tk}",
                             help="The copy buttons below copy this text, or the results as a table.")
                # Table for a message: the columns that fit a phone (no lat/long).
                _tcols = [c for c in ["Searched", "Date", "Installer LoginID", "Section", "SNO", "Old Meter No",
                                      "New Meter No"] if c in results_display.columns]
                _tbl = results_display[_tcols].rename(columns={"Installer LoginID": "Installer", "Old Meter No": "Old Meter",
                                                               "New Meter No": "New Meter"})
                if "Searched" in _tbl.columns and "SNO" in _tbl.columns and (_tbl["Searched"] == _tbl["SNO"].astype(str).str.lower()).all():
                    _tbl = _tbl.drop(columns=["Searched"])        # same as SNO: no need to repeat it
                _tbl = _tbl.loc[:, _tbl.astype(str).apply(lambda c: c.str.strip().ne("").any())]   # drop empty columns
                if "Date" in _tbl.columns:
                    _tbl["Date"] = pd.to_datetime(_tbl["Date"], errors="coerce").dt.strftime("%d-%m").fillna(_tbl["Date"])
                _plain, _html_t = table_as_message(_tbl)
                if missing:
                    _plain += "\nNot found: " + ", ".join(missing)
                copy_buttons([("📋 Copy text", export_text, None), ("📊 Copy as table", _plain, _html_t)],
                             key=f"{key_prefix}_copy_{_tk}")
                download_button("Download as CSV", data=results_display.to_csv(index=False),
                                file_name=f"search_{terms[0][:20]}{'_etc' if len(terms) > 1 else ''}.csv",
                                mime="text/csv", width="stretch", key=f"{key_prefix}_search_dl_csv", on_click="ignore")


# ── Persistent Map-sync failure warning (survives the st.rerun() that would ──
# otherwise wipe it — see mirror_records_to_map) ─────────────────────────────
if "map_sync_warning" in st.session_state:
    with _notice_area:
        st.markdown(f'<div class="danger-box">{st.session_state["map_sync_warning"]}</div>', unsafe_allow_html=True)
        if st.button("✅ Got it, dismiss", key="dismiss_map_sync_warning"):
            del st.session_state["map_sync_warning"]
            st.rerun()
        st.divider()


# ── Pending double-count confirmation banner (rendered before the tabs so ──
# it's visible no matter which tab triggered it) ────────────────────────────
if "pending_push" in st.session_state:
    with _notice_area:
        pend = st.session_state["pending_push"]
        st.markdown("""
        <div class="danger-box">
        ⚠️ <b>Possible double-count risk.</b> The record(s) below already have a manually-entered
        quantity for that date/technician/location with no matching upload history — adding this
        upload on top could count the same real installs twice. Everything else in the upload has been
        saved; only these rows are waiting. Review, then choose:
        </div>
        """, unsafe_allow_html=True)
        render_scroll_table(pd.DataFrame(pend["risky"]))
        pc1, pc2 = st.columns(2)
        with pc1:
            if st.button("✅ Proceed Anyway (verified — not duplicates)", type="primary", width="stretch", key="pending_push_proceed"):
                records, label = pend["records"], pend["source_label"]
                del st.session_state["pending_push"]
                _execute_push(records, label)
        with pc2:
            if st.button("❌ Cancel This Upload", width="stretch", key="pending_push_cancel"):
                del st.session_state["pending_push"]
                st.info("Upload cancelled — nothing was saved.")
                st.rerun()
        st.divider()


# Quick search in the header — rendered into the column reserved beside the
# banner, now that the data connection is ready.
with head_search:
    with st.popover("🔍", width="stretch", help="Search by meter / service no"):
        render_meter_search("hdr", show_heading=False)

# ── Charts ────────────────────────────────────────────────────────────────────
# Charts drawn above the tables they illustrate. Every figure comes from the
# same DataFrame the table under it shows (after the same filters), so a
# chart's totals always equal its table's. Builders are pure:
#   _chart_df_<name>(...)  -> long-format DataFrame (tested in tests_charts.py)
#   chart_<name>(df, ...)  -> alt.Chart
import altair as alt

CH_BLUE, CH_BLUE_L = "#185FA5", "#85B7EB"
CH_RED = "#E24B4A"
CH_AMBER = "#EF9F27"
CH_GREY = "#B4B2A9"
CH_GREEN_D, CH_GREEN_L = "#0F6E56", "#5DCAA5"
CH_TARGET = "#888780"
CH_H1 = "#378ADD"
CH_FONT = 11


def _ch_cfg(chart, height: int):
    """Shared look: transparent background (Streamlit theme), 11 px+ axis text."""
    return (chart.properties(height=height, background="transparent")
            .configure_axis(labelFontSize=CH_FONT, titleFontSize=CH_FONT, grid=False)
            .configure_legend(labelFontSize=CH_FONT, titleFontSize=CH_FONT, orient="bottom")
            .configure_view(strokeWidth=0))


def show_chart(chart, key: str = None):
    """Full width, Streamlit theme (dark mode follows the app)."""
    st.altair_chart(chart, width="stretch", theme="streamlit", key=key)


def _bar(**kw):
    return alt.Chart().mark_bar(**kw)


# 1. Dashboard · By site — bullet chart -----------------------------------------
def working_days_done(y: int, m: int, upto: date) -> int:
    """Working days (Admin window, less holidays) from the 1st up to and including `upto`."""
    return sum(1 for dd in range(1, upto.day + 1) if is_working_day(date(y, m, dd)))


def _chart_df_bullet(rows: list, mkey: str, as_of: date, finished: bool, month_target: int,
                     target_of=None) -> pd.DataFrame:
    """rows: [(name, installs)] in table order. target_of(name) -> own target or None;
    without one, the name's share of month_target in proportion to its installs."""
    y, m = int(mkey[:4]), int(mkey[5:7])
    wd = working_days_in_month(y, m)
    frac = 1.0 if finished else (working_days_done(y, m, as_of) / wd if wd else 1.0)
    tot = sum(int(n) for _, n in rows) or 0
    out = []
    for i, (name, n) in enumerate(rows):
        n = int(n)
        own = target_of(name) if target_of else None
        if own:
            tgt, src = float(own), "target"
        else:
            tgt, src = (float(month_target) * n / tot if tot and month_target else 0.0), "no site target"
        tick = tgt * frac
        diff = n - tick
        out.append({"Name": str(name), "Order": i, "Installs": n, "Target": round(tgt),
                    "Source": src, "Tick": round(tick, 1), "Diff": round(diff),
                    "Short": bool(tgt and n < tick),
                    "Status": "Behind" if (tgt and n < tick) else "On track",
                    "Label": f"{n:,} · {'+' if diff >= 0 else '−'}{abs(round(diff)):,}"
                             ,
                    "End": max(tgt, n)})
    return pd.DataFrame(out)


def chart_bullet(df: pd.DataFrame) -> alt.Chart:
    """Installs (bar) on the target (grey track), tick = where it should be today.
    Compact: thin rows, no legend (colour + the ± label say on track / behind)."""
    y = alt.Y("Name:N", sort=alt.SortField("Order"), title=None,
              axis=alt.Axis(labelLimit=110, ticks=False, domain=False, labelPadding=6))
    tip = [alt.Tooltip("Name:N", title="Site"), alt.Tooltip("Installs:Q", format=","),
           alt.Tooltip("Target:Q", format=","), alt.Tooltip("Tick:Q", title="Due by today", format=",.0f"),
           alt.Tooltip("Diff:Q", title="vs today", format="+,"), alt.Tooltip("Source:N", title="Target from")]
    base = alt.Chart(df)
    xmax = float(df["End"].max() or 1) * 1.5   # room for the label at the end
    track = base.mark_bar(color=CH_GREY, opacity=0.35, size=12, cornerRadiusEnd=3).encode(
        x=alt.X("Target:Q", title=None, scale=alt.Scale(domain=[0, xmax], nice=False),
                axis=alt.Axis(tickCount=3, grid=False, labels=False, ticks=False, domain=False)),
        y=y, tooltip=tip)
    bar = base.mark_bar(size=7, cornerRadiusEnd=3).encode(
        x="Installs:Q", y=y, tooltip=tip,
        color=alt.Color("Status:N", scale=alt.Scale(domain=["On track", "Behind"], range=[CH_BLUE, CH_RED]),
                        legend=None))
    tick = base.mark_tick(color="black", thickness=2, size=14).encode(x="Tick:Q", y=y, tooltip=tip)
    txt = base.mark_text(align="left", dx=5, fontSize=CH_FONT - 1).encode(x="End:Q", y=y, text="Label:N")
    return _ch_cfg(alt.layer(track, bar, tick, txt), 24 * max(len(df), 1) + 16)


# 2. Analytics · Today at a glance — running total ----------------------------
def _chart_df_running(day_df: pd.DataFrame, forecast_total, end_hhmm: str) -> pd.DataFrame:
    """Cumulative installs at the end of each hour, then the forecast to the day's end."""
    hrs = pd.to_numeric(day_df["hour_int"] if "hour_int" in day_df.columns else day_df["hour"],
                        errors="coerce").dropna().astype(int)
    if hrs.empty:
        return pd.DataFrame(columns=["X", "Installs", "Line", "Label"])
    h0, h1 = int(hrs.min()), int(hrs.max())
    rows = [{"X": float(h0), "Installs": 0, "Line": "Installs so far"}]
    run = 0
    for h in range(h0, h1 + 1):
        run += int((hrs == h).sum())
        rows.append({"X": float(h + 1), "Installs": run, "Line": "Installs so far"})
    eh, em = int(end_hhmm[:2]), int(end_hhmm[3:5])
    end_x = eh + em / 60.0
    if forecast_total is not None and end_x > rows[-1]["X"]:
        rows.append({"X": rows[-1]["X"], "Installs": run, "Line": "Forecast"})
        rows.append({"X": end_x, "Installs": int(forecast_total), "Line": "Forecast"})
    out = pd.DataFrame(rows)
    out["Label"] = out["X"].map(lambda x: f"{int(x):02d}:{int(round((x % 1) * 60)):02d}")
    return out


DAILY_MIN_PER_INSTALLER = 20     # daily minimum = active installers × this


def _chart_df_running_refs(active_installers: int, forecast_total) -> pd.DataFrame:
    """Reference lines: the day's minimum (active installers × DAILY_MIN_PER_INSTALLER) and the forecast."""
    rows = [{"Line": "Min", "Installs": int(active_installers) * DAILY_MIN_PER_INSTALLER,
             "Text": f"Min {int(active_installers) * DAILY_MIN_PER_INSTALLER:,}"}]
    if forecast_total is not None:
        rows.append({"Line": "Forecast", "Installs": int(forecast_total),
                     "Text": f"Forecast {int(forecast_total):,}"})
    out = pd.DataFrame(rows)
    # The higher line is labelled above itself, the lower one below, so the two never overlap.
    out["Top"] = out["Installs"] == out["Installs"].max()
    if out["Top"].all() and len(out) > 1:
        out.loc[out.index[0], "Top"] = False
    return out


def chart_running(df: pd.DataFrame, refs: pd.DataFrame) -> alt.Chart:
    """Running total line with a light fill, dashed forecast, and lines for the daily minimum and forecast."""
    x = alt.X("X:Q", title=None, scale=alt.Scale(nice=False),
              axis=alt.Axis(tickMinStep=1, labelExpr="(datum.value < 10 ? '0' : '') + datum.value + ':00'"))
    tip = [alt.Tooltip("Label:N", title="Time"), alt.Tooltip("Installs:Q", format=","),
           alt.Tooltip("Line:N", title="")]
    act = alt.Chart(df[df["Line"] == "Installs so far"])
    fc = alt.Chart(df[df["Line"] == "Forecast"])
    ref_col = alt.Color("Line:N", scale=alt.Scale(domain=["Min", "Forecast"], range=[CH_RED, CH_BLUE]),
                        legend=None)
    rules = alt.Chart(refs).mark_rule(strokeDash=[5, 4], strokeWidth=1.5).encode(
        y=alt.Y("Installs:Q", title="Installs"), color=ref_col,
        tooltip=[alt.Tooltip("Text:N", title="")])
    # Labels at the right end: the higher line's above it, the lower one's below.
    lab = dict(align="right", fontSize=12, fontWeight="bold")
    _r = refs.assign(X=float(df["X"].max()))
    top_t = alt.Chart(_r[_r["Top"]]).mark_text(baseline="bottom", dy=-4, **lab).encode(
        y="Installs:Q", x=alt.X("X:Q"), text="Text:N", color=ref_col)
    low_t = alt.Chart(_r[~_r["Top"]]).mark_text(baseline="top", dy=4, **lab).encode(
        y="Installs:Q", x=alt.X("X:Q"), text="Text:N", color=ref_col)
    ymax = max(float(df["Installs"].max() or 0), float(refs["Installs"].max() or 0), 1.0) * 1.15
    area = act.mark_area(color=CH_BLUE, opacity=0.12).encode(
        x=x, y=alt.Y("Installs:Q", title="Installs", scale=alt.Scale(domain=[0, ymax], nice=False)))
    line = act.mark_line(color=CH_BLUE, strokeWidth=2.5, point=True).encode(x=x, y="Installs:Q", tooltip=tip)
    fline = fc.mark_line(color=CH_BLUE_L, strokeDash=[5, 4], strokeWidth=2, point=True).encode(
        x=x, y="Installs:Q", tooltip=tip)
    return _ch_cfg(alt.layer(area, line, fline, rules, top_t, low_t), 260)


# 3. Analytics · Installer-wise hourly — team per hour ------------------------
def _chart_df_hourly(hdf: pd.DataFrame, hour_labels: list) -> pd.DataFrame:
    """The table's TOTAL row, one row per hour column."""
    tot = hdf[hdf["Installer"] == "TOTAL"].iloc[0]
    return pd.DataFrame({"Hour": hour_labels, "Order": range(len(hour_labels)),
                         "Installs": [int(tot[h]) for h in hour_labels]})


def chart_hourly_team(df: pd.DataFrame) -> alt.Chart:
    """Team installs per hour — one column per hour column of the table."""
    x = alt.X("Hour:N", sort=alt.SortField("Order"), title=None, axis=alt.Axis(labelAngle=0))
    tip = [alt.Tooltip("Hour:N"), alt.Tooltip("Installs:Q", title="Team installs")]
    bars = alt.Chart(df).mark_bar(color=CH_BLUE, cornerRadiusEnd=3).encode(
        x=x, y=alt.Y("Installs:Q", title=None, axis=None), tooltip=tip)
    lab = alt.Chart(df).mark_text(dy=-6, fontSize=CH_FONT).encode(x=x, y="Installs:Q", text="Installs:Q")
    return _ch_cfg(alt.layer(bars, lab), 90)


# 4. Analytics · Section-wise summary — stacked bar -----------------------------
def _chart_df_sections(section_summary: pd.DataFrame) -> pd.DataFrame:
    """Section × phase counts, from the Section-Wise Summary table."""
    rows = []
    for _, r in section_summary.iterrows():
        for ph in ("1PH", "3PH"):
            rows.append({"Section": str(r["Section"]), "Phase": ph, "Count": int(r[ph]), "Total": int(r["Total"])})
    return pd.DataFrame(rows)


def chart_sections(df: pd.DataFrame) -> alt.Chart:
    """One bar per section, 1PH blue + 3PH amber, largest at the top."""
    y = alt.Y("Section:N", sort=alt.SortField("Total", order="descending"), title=None,
              axis=alt.Axis(labelLimit=160))
    bars = alt.Chart(df).mark_bar(cornerRadiusEnd=3, stroke="white", strokeWidth=1).encode(
        x=alt.X("Count:Q", title="Installs", stack="zero",
                scale=alt.Scale(domain=[0, float(df["Total"].max() or 1) * 1.12], nice=False)), y=y,
        color=alt.Color("Phase:N", scale=alt.Scale(domain=["1PH", "3PH"], range=[CH_BLUE, CH_AMBER]),
                        legend=alt.Legend(title=None)),
        order=alt.Order("Phase:N"),
        tooltip=["Section:N", "Phase:N", alt.Tooltip("Count:Q", format=","), alt.Tooltip("Total:Q", format=",")])
    tot = df.drop_duplicates("Section")
    lab = alt.Chart(tot).mark_text(align="left", dx=4, fontSize=CH_FONT).encode(
        x="Total:Q", y=alt.Y("Section:N", sort=alt.SortField("Total", order="descending")), text="Total:Q")
    return _ch_cfg(alt.layer(bars, lab), 36 * max(len(tot), 1) + 140)


# 5. Analytics · Daily installs in the month — columns vs daily target ----------
def _chart_df_daily(counts: dict, mkey: str, today: date, month_target: int) -> tuple:
    """Per day: installs and status (Met / Below / Off day / Future). Returns (df, daily target)."""
    y, m = int(mkey[:4]), int(mkey[5:7])
    wd = working_days_in_month(y, m)
    per_day = (month_target / wd) if (month_target and wd) else 0.0
    rows = []
    for dd in range(1, calendar.monthrange(y, m)[1] + 1):
        d = date(y, m, dd)
        n = int(counts.get(d.isoformat(), 0))
        if d > today:
            st_ = "Future"
        elif not is_working_day(d):
            st_ = "Off day"
        elif not per_day or n >= per_day:
            st_ = "Met target"
        else:
            st_ = "Below target"
        rows.append({"Day": dd, "Date": d.strftime("%d %b"), "Installs": n, "Status": st_})
    return pd.DataFrame(rows), per_day


def chart_daily(df: pd.DataFrame, per_day: float) -> alt.Chart:
    """One column per day; blue met / red below / grey off day; dashed daily target."""
    # Future days keep their place on the axis but are drawn empty.
    x = alt.X("Day:O", title=None, scale=alt.Scale(domain=list(df["Day"])),
              axis=alt.Axis(labelAngle=0, labelExpr="datum.value % 2 == 1 ? datum.value : ''"))
    bars = alt.Chart(df[df["Status"] != "Future"]).mark_bar(cornerRadiusEnd=3).encode(
        x=x, y=alt.Y("Installs:Q", title="Installs"),
        color=alt.Color("Status:N", legend=alt.Legend(title=None),
                        scale=alt.Scale(domain=["Met target", "Below target", "Off day"],
                                        range=[CH_BLUE, CH_RED, CH_GREY])),
        tooltip=["Date:N", alt.Tooltip("Installs:Q", format=","), "Status:N"])
    layers = [bars]
    if per_day:
        t = pd.DataFrame({"v": [per_day], "t": [f"Target {per_day:.0f}/day"]})
        layers.append(alt.Chart(t).mark_rule(color=CH_TARGET, strokeDash=[5, 4]).encode(y="v:Q"))
        layers.append(alt.Chart(t).mark_text(align="left", dx=2, dy=-6, color=CH_TARGET, fontSize=CH_FONT).encode(
            y="v:Q", x=alt.value(0), text="t:N"))
    return _ch_cfg(alt.layer(*layers), 240)


# 6. Analytics · Half-day split — butterfly ------------------------------------
def _chart_df_half(half_df: pd.DataFrame) -> pd.DataFrame:
    """H1 as negative values, H2 positive, per installer, from the Half-Day Split table."""
    rows = []
    for _, r in half_df[half_df["Installer"] != "TOTAL"].iterrows():
        h1, h2 = int(r["H1 (Morning)"]), int(r["H2 (Afternoon)"])
        tot = h1 + h2
        pct = f"{h2 / tot * 100:.0f}%" if tot else "—"
        for half, v in (("H1 (Morning)", -h1), ("H2 (Afternoon)", h2)):
            rows.append({"Installer": r["Installer"], "Half": half, "Value": v, "Count": abs(v),
                         "H1": h1, "H2": h2, "Total": tot, "H2 share": pct})
    return pd.DataFrame(rows)


def chart_half(df: pd.DataFrame) -> alt.Chart:
    """H1 to the left, H2 to the right, largest total at the top."""
    y = alt.Y("Installer:N", sort=alt.SortField("Total", order="descending"), title=None,
              axis=alt.Axis(labelLimit=140))
    bars = alt.Chart(df).mark_bar(cornerRadiusEnd=3, size=18).encode(
        x=alt.X("Value:Q", title=None,
                axis=alt.Axis(labelExpr="abs(datum.value)")),
        y=y,
        color=alt.Color("Half:N", scale=alt.Scale(domain=["H1 (Morning)", "H2 (Afternoon)"],
                                                  range=[CH_H1, CH_GREEN_D]), legend=alt.Legend(title=None)),
        tooltip=["Installer:N", "H1:Q", "H2:Q", "Total:Q", alt.Tooltip("H2 share:N", title="H2 % of total")])
    zero = alt.Chart(pd.DataFrame({"v": [0]})).mark_rule(color=CH_TARGET).encode(x="v:Q")
    return _ch_cfg(alt.layer(bars, zero), 30 * max(df["Installer"].nunique(), 1) + 95)


# 7. Analytics · Active pace — time-span bars ---------------------------------
def _pace_band(v) -> str:
    bg, _ = avg_time_colors(v)
    return {CF_GREEN_BG: "Fast", CF_YELLOW_BG: "Steady", CF_RED_BG: "Slow"}.get(bg, "One install")


def _chart_df_pace(avg_df: pd.DataFrame) -> pd.DataFrame:
    """Per installer: first→last install as hours, band from avg_time_colors, fastest first."""
    def _h(t):
        p = str(t).split(":")
        return int(p[0]) + int(p[1]) / 60.0 + (int(p[2]) / 3600.0 if len(p) > 2 else 0)
    rows = []
    for _, d in avg_df.iterrows():
        pace = d["Avg Time/Install (min)"]
        n = int(d["Total Installs"])
        f_, l_ = d["First Install"], d["Last Install"]
        num = float(pace) if isinstance(pace, (int, float)) and not isinstance(pace, bool) else None
        rows.append({"Installer": d["Installer"], "Label": f"{d['Installer']} · {n}",
                     "Start": _h(f_), "End": max(_h(l_), _h(f_) + 0.05),
                     "First": str(f_)[:5], "Last": str(l_)[:5], "Installs": n,
                     "Pace": "—" if num is None else f"{num:.1f}", "Band": _pace_band(pace),
                     "_sort": (num if num is not None else 1e9)})
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values("_sort", kind="stable").reset_index(drop=True)
        out["Order"] = range(len(out))
    return out.drop(columns=["_sort"]) if not out.empty else out


def chart_pace(df: pd.DataFrame) -> alt.Chart:
    """A bar from first to last install, coloured by pace band, fastest at the top."""
    y = alt.Y("Label:N", sort=alt.SortField("Order"), title=None, axis=alt.Axis(labelLimit=160))
    x = alt.X("Start:Q", title=None, scale=alt.Scale(domain=[8, 19], nice=False),
              axis=alt.Axis(values=list(range(8, 20)), labelExpr="(datum.value < 10 ? '0' : '') + datum.value + ':00'"))
    bars = alt.Chart(df).mark_bar(cornerRadius=3, height=14).encode(
        x=x, x2="End:Q", y=y,
        color=alt.Color("Band:N", legend=alt.Legend(title=None),
                        scale=alt.Scale(domain=["Fast", "Steady", "Slow", "One install"],
                                        range=[CH_GREEN_D, CH_AMBER, CH_RED, CH_GREY])),
        tooltip=["Installer:N", alt.Tooltip("First:N", title="First install"),
                 alt.Tooltip("Last:N", title="Last install"), "Installs:Q",
                 alt.Tooltip("Pace:N", title="Min / install")])
    return _ch_cfg(bars, 30 * max(len(df), 1) + 100)


# 8. Analytics · Change slip check — 100 % stacked bar ------------------------
def _chart_df_slips(summary: pd.DataFrame, issues: pd.DataFrame) -> pd.DataFrame:
    """Per installer, four parts that add up to its installs: OK, No slip, Repeated,
    Under N digits (a slip both repeated and short counts once, as Repeated)."""
    short_col = f"Under {SLIP_MIN_DIGITS} Digits"
    both = {}
    if issues is not None and not issues.empty:
        _b = issues[issues["Problem"].str.contains("Repeated") & issues["Problem"].str.contains("digit")]
        both = _b["Installer"].value_counts().to_dict()
    rows = []
    for _, r in summary[summary["Installer"] != "TOTAL"].iterrows():
        n = int(r["Installs"])
        rep = int(r["Repeated"])
        short = int(r[short_col]) - int(both.get(r["Installer"], 0))
        none_ = int(r["No Slip"])
        ok = int(r["Slip Entered"]) - rep - short
        prob = (rep + short + none_) / n if n else 0
        for part, v in (("Slip OK", ok), ("No slip", none_), ("Repeated", rep),
                        (f"Under {SLIP_MIN_DIGITS} digits", short)):
            rows.append({"Installer": r["Installer"], "Part": part, "Count": v, "Installs": n,
                         "Pct": f"{v / n * 100:.0f}%" if n else "—", "Problems": prob})
    return pd.DataFrame(rows)


def chart_slips(df: pd.DataFrame) -> alt.Chart:
    """Share of each installer's installs per slip result, worst at the top."""
    parts = ["Slip OK", "No slip", "Repeated", f"Under {SLIP_MIN_DIGITS} digits"]
    bars = alt.Chart(df).mark_bar(stroke="white", strokeWidth=1).encode(
        x=alt.X("Count:Q", stack="normalize", title=None, axis=alt.Axis(format="%")),
        y=alt.Y("Installer:N", sort=alt.SortField("Problems", order="descending"), title=None,
                axis=alt.Axis(labelLimit=140)),
        color=alt.Color("Part:N", scale=alt.Scale(domain=parts, range=[CH_BLUE, CH_GREY, CH_RED, CH_AMBER]),
                        legend=alt.Legend(title=None, columns=2)),
        order=alt.Order("PartOrder:Q"),
        tooltip=["Installer:N", "Part:N", "Count:Q", alt.Tooltip("Pct:N", title="% of installs")])
    return _ch_cfg(bars.transform_calculate(
        PartOrder=f"indexof({parts!r}, datum.Part)"), 32 * max(df["Installer"].nunique(), 1) + 125)


# 9. Lead & Lag · start times by day — diverging bar -------------------------
LL_BANDS = ["Early (30+ min before)", "On time", "Up to 30 min late", "Over 30 min late"]


def _chart_df_starts(days: pd.DataFrame, target_min: float) -> pd.DataFrame:
    """Measured installer-days per date in four start bands; late bands negative."""
    m = days[days["measured"].fillna(False).astype(bool)]
    rows = []
    for d, g in m.groupby("date"):
        s = g["start"].astype(float)
        cnt = {LL_BANDS[0]: int((s <= target_min - 30).sum()),
               LL_BANDS[1]: int(((s > target_min - 30) & (s <= target_min)).sum()),
               LL_BANDS[2]: int(((s > target_min) & (s <= target_min + 30)).sum()),
               LL_BANDS[3]: int((s > target_min + 30).sum())}
        ot = (cnt[LL_BANDS[0]] + cnt[LL_BANDS[1]]) / len(g) * 100
        for i, b in enumerate(LL_BANDS):
            rows.append({"Date": pd.Timestamp(d).strftime("%d %b"), "Day": pd.Timestamp(d),
                         "DayNo": pd.Timestamp(d).strftime("%m-%d"),
                         "Band": b, "Count": cnt[b], "Value": cnt[b] if i < 2 else -cnt[b],
                         "BandOrder": i, "On-time": f"{ot:.0f}%"})
    return pd.DataFrame(rows)


def chart_days(d0: date, d1: date) -> list:
    """Day keys ("MM-DD") for every day from d0 to d1, for a day axis."""
    return [(d0 + timedelta(days=i)).strftime("%m-%d") for i in range((d1 - d0).days + 1)]


def chart_starts(df: pd.DataFrame, days: list) -> alt.Chart:
    """Started on time above zero, late below; one column per day."""
    x = alt.X("DayNo:O", title=None, scale=alt.Scale(domain=list(days)),
              axis=alt.Axis(labelAngle=0, labelExpr=(
                  "toNumber(slice(datum.value, 3)) % 2 == 1 ? toNumber(slice(datum.value, 3)) : ''")))
    bars = alt.Chart(df).mark_bar(stroke="white", strokeWidth=1).encode(
        x=x, y=alt.Y("Value:Q", title="Installer-days", axis=alt.Axis(labelExpr="abs(datum.value)")),
        color=alt.Color("Band:N", scale=alt.Scale(domain=LL_BANDS, range=[CH_GREEN_D, CH_GREEN_L, CH_AMBER, CH_RED]),
                        legend=alt.Legend(title=None, columns=2)),
        order=alt.Order("BandOrder:Q"),
        tooltip=["Date:N", "Band:N", "Count:Q", alt.Tooltip("On-time:N", title="On-time that day")])
    zero = alt.Chart(pd.DataFrame({"v": [0]})).mark_rule(color=CH_TARGET).encode(y="v:Q")
    return _ch_cfg(alt.layer(bars, zero), 280)


# 10. Material Handover · Missing — missing and burnt per day -------------------
MH_PARTS = ["Missing"]


def mh_missing_lists(lines: pd.DataFrame) -> tuple:
    """(missing, burnt): one row per day, installer and site with a quantity,
    from mh_month_lines. Missing only on days marked Received."""
    cols = ["Date", "Installer", "Login ID", "Site"]
    if lines is None or lines.empty:
        return (pd.DataFrame(columns=cols + ["Missing"]), pd.DataFrame(columns=cols + ["Burnt"]))

    def _one(col, mask):
        d = lines[mask & (lines[col] > 0)].copy()
        d = d.sort_values(["date", "site", "Installer"])
        out = pd.DataFrame({"Date": pd.to_datetime(d["date"]).dt.strftime("%d %b %Y"), "Installer": d["Installer"],
                            "Login ID": d["iid"], "Site": d["site"], col: d[col].astype(int)})
        return out.reset_index(drop=True)
    return (_one("Missing", lines["received_day"].astype(bool)), _one("Burnt", pd.Series(True, index=lines.index)))


def _chart_df_missing(lines: pd.DataFrame) -> pd.DataFrame:
    """Per day: missing old meters (received days only), as counts."""
    rows = []
    if lines is None or lines.empty:
        return pd.DataFrame(rows)
    for d, g in lines.groupby("date"):
        miss = int(g.loc[g["received_day"].astype(bool), "Missing"].sum())
        for i, (p, v) in enumerate(((MH_PARTS[0], miss),)):
            if v:
                rows.append({"Day": pd.Timestamp(d), "Date": pd.Timestamp(d).strftime("%d %b"), "Part": p,
                             "Count": v, "DayNo": pd.Timestamp(d).strftime("%m-%d"), "PartOrder": i})
    return pd.DataFrame(rows)


def chart_missing(df: pd.DataFrame, days: list) -> alt.Chart:
    """Missing old meters per day of the month."""
    x = alt.X("DayNo:O", title=None, scale=alt.Scale(domain=list(days)),
              axis=alt.Axis(labelAngle=0, labelExpr=(
                  "toNumber(slice(datum.value, 3)) % 2 == 1 ? toNumber(slice(datum.value, 3)) : ''")))
    bars = alt.Chart(df).mark_bar(stroke="white", strokeWidth=1, cornerRadiusEnd=3).encode(
        x=x, y=alt.Y("Count:Q", title="Meters"),
        color=alt.Color("Part:N", scale=alt.Scale(domain=MH_PARTS, range=[CH_RED]),
                        legend=alt.Legend(title=None)),
        order=alt.Order("PartOrder:Q"),
        tooltip=["Date:N", "Part:N", "Count:Q"])
    return _ch_cfg(bars, 240)


# 11. Dashboard · daily installs vs minimum ------------------------------------
def _chart_df_daily_min(month_df: pd.DataFrame) -> pd.DataFrame:
    """Per active day of the month (a day with installs): installs, active
    installers and that day's minimum = active installers × DAILY_MIN_PER_INSTALLER."""
    cols = ["Day", "DayNo", "Date", "Installs", "Installers", "Min", "Diff", "Status"]
    if month_df is None or month_df.empty:
        return pd.DataFrame(columns=cols)
    d = month_df.copy()
    d["_n"] = d["n1"].astype(int) + d["n3"].astype(int)
    d = d[d["_n"] > 0]
    if d.empty:
        return pd.DataFrame(columns=cols)
    iid = d["installer_id"] if "installer_id" in d.columns else pd.Series("", index=d.index)
    tech = d["tech_name"] if "tech_name" in d.columns else pd.Series("", index=d.index)
    d["_who"] = [str(i).strip().upper() if str(i).strip() and str(i).lower() != "nan" else str(t).strip().upper()
                 for i, t in zip(iid, tech)]
    g = d.groupby("_d").agg(Installs=("_n", "sum"), Installers=("_who", "nunique")).reset_index()
    g["Min"] = g["Installers"] * DAILY_MIN_PER_INSTALLER
    g["Diff"] = g["Installs"] - g["Min"]
    g["Status"] = ["Met minimum" if x >= 0 else "Below minimum" for x in g["Diff"]]
    g["Day"] = pd.to_datetime(g["_d"])
    g["DayNo"] = g["Day"].dt.strftime("%d")
    g["Date"] = g["Day"].dt.strftime("%a %d %b")
    return g.sort_values("Day")[cols].reset_index(drop=True)


def daily_target_for_month(mkey: str) -> float:
    """The month's install target (Admin) ÷ its working days (Admin window, less holidays)."""
    y, m = int(mkey[:4]), int(mkey[5:7])
    wd = working_days_in_month(y, m)
    tgt = target_for_month(mkey)
    return (tgt / wd) if (tgt and wd) else 0.0


def remaining_work_days(mkey: str, last_install_date) -> list:
    """The working days still open this month — the days monthly_target_status
    counts for the required pace (from the day after the last install)."""
    y, m = int(mkey[:4]), int(mkey[5:7])
    today = today_ist()
    if (today.year, today.month) != (y, m):
        return []
    n = working_days_remaining(today, last_install_date)
    if not n:
        return []
    last = calendar.monthrange(y, m)[1]
    first = (last_install_date.day + 1) if (last_install_date and last_install_date.year == y
                                             and last_install_date.month == m) else today.day
    days = [date(y, m, dd) for dd in range(max(first, WORK_DAY_START), min(WORK_DAY_END, last) + 1)
            if not is_holiday(date(y, m, dd))]
    return days[:n]


def chart_daily_min(df: pd.DataFrame, per_day_target: float = 0.0, needed: float = 0.0,
                    open_days: list = None) -> alt.Chart:
    """Installs per active day (blue met / red below), a line for each day's minimum, dashed average minimum,
    the daily target (month target ÷ working days) and, over the days still open, the pace now needed."""
    open_keys = [d.strftime("%d") for d in (open_days or [])]
    domain = list(df["DayNo"]) + [k for k in open_keys if k not in set(df["DayNo"])]
    every = "toNumber(datum.value) % 2 == 1" if len(domain) > 16 else "true"
    x = alt.X("DayNo:O", title=None, sort=None, scale=alt.Scale(domain=domain),
              axis=alt.Axis(labelAngle=0, labelExpr=f"{every} ? datum.value : ''"))
    tip = [alt.Tooltip("Date:N", title="Day"), alt.Tooltip("Installs:Q", format=","),
           alt.Tooltip("Installers:Q", title="Active installers"), alt.Tooltip("Min:Q", title="Minimum", format=","),
           alt.Tooltip("Diff:Q", title="vs minimum", format="+,")]
    avg = float(df["Min"].mean()) if not df.empty else 0.0
    ymax = max(float(df["Installs"].max() or 0), float(df["Min"].max() or 0), 1.0) * 1.12
    ymax = max(ymax, per_day_target * 1.12, (needed or 0) * 1.12)
    keys = ["Met minimum", "Below minimum", "Daily minimum", f"Avg minimum {avg:,.0f}"]
    rng = ["#A9C8E8", "#F2B8B5", "#2C2C2A", CH_TARGET]
    if per_day_target:
        keys.append(f"Target {per_day_target:,.0f}/day")
        rng.append(CH_GREEN_D)
    show_need = bool(needed and open_keys)
    if show_need:
        keys.append(f"Needed {needed:,.0f}/day")
        rng.append(CH_AMBER)
    col = alt.Color("Key:N", legend=alt.Legend(title=None, columns=2),
                    scale=alt.Scale(domain=keys, range=rng))
    y = alt.Y("Installs:Q", title=None, scale=alt.Scale(domain=[0, ymax], nice=False))
    bars = alt.Chart(df.assign(Key=df["Status"])).mark_bar(cornerRadiusEnd=3).encode(
        x=x, y=y, color=col, tooltip=tip)
    mins = alt.Chart(df.assign(Key=keys[2])).mark_line(
        strokeWidth=2, strokeDash=[1, 0],
        point=alt.OverlayMarkDef(filled=True, size=30, color="#2C2C2A")).encode(
        x=x, y="Min:Q", color=col, tooltip=tip)
    a = pd.DataFrame({"v": [avg], "Key": [keys[3]]})
    rule = alt.Chart(a).mark_rule(strokeDash=[5, 4], strokeWidth=1.5).encode(
        y="v:Q", color=col, tooltip=[alt.Tooltip("v:Q", title="Avg minimum", format=",.0f")])
    layers = [bars, rule, mins]
    if per_day_target:
        t = pd.DataFrame({"v": [per_day_target], "Key": [f"Target {per_day_target:,.0f}/day"]})
        layers.append(alt.Chart(t).mark_rule(strokeWidth=2).encode(
            y="v:Q", color=col, tooltip=[alt.Tooltip("v:Q", title="Daily target", format=",.0f")]))
    if show_need:
        nd = pd.DataFrame({"DayNo": open_keys, "v": needed, "Key": keys[-1]})
        layers.append(alt.Chart(nd).mark_line(strokeWidth=2.5, strokeDash=[6, 3],
                                              point=alt.OverlayMarkDef(filled=True, size=22, color=CH_AMBER)).encode(
            x=x, y="v:Q", color=col,
            tooltip=[alt.Tooltip("v:Q", title="Needed per day from now", format=",.0f")]))
    return _ch_cfg(alt.layer(*layers), 320)


# ── Tabs Configuration ────────────────────────────────────────────────────────
# Plain labels — the design system uses no emoji as interface icons, and they
# render differently on every device.
# Only the open tab runs. Every tab used to run on every click — ticking a box
# on one tab paid for all nine. Switching tabs now reruns the page and runs
# just the tab being opened; the selection is kept under "main_tabs".
class _NoTab:
    """A tab the supervisor app doesn't have: its `with` block runs nothing."""
    open = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# The open tab is also kept in the address bar (?tab=…). If the browser's
# connection to the app drops and a fresh session starts (an idle laptop, a
# phone waking up, the app restarting), the page reopens on the same tab
# instead of jumping back to Dashboard.
_TAB_LABELS = (["Material Handover"] if is_handover_user()
               else ["Dashboard", "Analytics", "Map", "Store"] if SUPERVISOR_MODE
               else ["Dashboard", "Analytics", "Map", "Money", "Lead & Lag", "Store",
                     "Material Handover", "Liaisoning", "Installs", "HR", "Admin"])
_q_tab = {"Expenses": "Money", "P/L": "Money"}.get(st.query_params.get("tab"), st.query_params.get("tab"))
if "main_tabs" not in st.session_state and _q_tab in _TAB_LABELS:   # old Expenses / P/L links open Money
    st.session_state["main_tabs"] = _q_tab

if is_handover_user():
    # Material Handover users see only their tab.
    (tab_mh,) = st.tabs(["Material Handover"], key="main_tabs", on_change="rerun")
    tab_dash = tab_analytics = tab_map = tab_inv = _NoTab()
    tab_exp = tab_ll = tab_liaison = tab_inst = tab_hr = tab_admin = _NoTab()
elif SUPERVISOR_MODE:
    tab_dash, tab_analytics, tab_map, tab_inv = st.tabs(
        ["Dashboard", "Analytics", "Map", "Store"], key="main_tabs", on_change="rerun")
    tab_exp = tab_ll = tab_liaison = tab_inst = tab_hr = tab_admin = tab_mh = _NoTab()
else:
    (tab_dash, tab_analytics, tab_map, tab_exp, tab_ll, tab_inv, tab_mh, tab_liaison, tab_inst, tab_hr,
     tab_admin) = st.tabs([
        "Dashboard", "Analytics", "Map", "Money", "Lead & Lag", "Store", "Material Handover",
        "Liaisoning", "Installs", "HR", "Admin"
    ], key="main_tabs", on_change="rerun")

if st.session_state.get("main_tabs") in _TAB_LABELS and st.query_params.get("tab") != st.session_state["main_tabs"]:
    st.query_params["tab"] = st.session_state["main_tabs"]

# ══════════════════════════════════════════════════════════════════════════════
#  METER ENTRY EXPORT — change slips, series fill, duplicates, Excel for
#  MeterUploader ("Smart Meter Changes Entry (Received From AMISP)" → AAO)
# ══════════════════════════════════════════════════════════════════════════════
# The installs come from the install log (UploadedInstallLog — every upload and
# the Analytics auto-loader already feed it, with SC No, final kWh and the old
# meter PO captured from the MI file). The "MeterEntryData" sheet only keeps
# what the log can't: slip-book numbers, manual slip corrections and what has
# been submitted on the portal — one row per Consumer No. The slip logic below
# is pure (DataFrame in, DataFrame + reports out) so it can be tested without
# Sheets; render_meter_entry_section() is the UI.
METER_ENTRY_SHEET = "MeterEntryData"
METER_ENTRY_COLS = ["date", "time", "installer_id", "section", "sc_no", "consumer_no", "old_meter_no",
                    "new_meter_no", "final_kwh", "po_no", "po_date", "slip_app", "slip_file", "slip_final",
                    "slip_source", "confidence", "note", "submitted", "updated_at"]
ME_UPLOAD_HEADERS = ["SC No", "New Meter Serial Number", "Old Meter Serial Number", "Old Meter Final Reading kWh",
                     "Remarks", "Old Meter PO Number", "Old Meter PO Date", "Installation Date",
                     "Installation Time", "Installer LoginID", "Section", "Alt Service No", "Slip status",
                     "Confidence", "Notes"]


def me_svc(v) -> str:
    """A service number as plain digits text ("6436012345.0" / 6.436e9 -> "6436012345")."""
    if v is None:
        return ""
    if isinstance(v, float):
        if pd.isna(v):
            return ""
        return str(int(v)) if v == int(v) else str(v)
    s = str(v).strip()
    if s.lower() in ("", "nan", "none"):
        return ""
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    try:
        if "e" in s.lower() and float(s) == int(float(s)):
            return str(int(float(s)))
    except ValueError:
        pass
    return s


def slip_check(v):
    """(valid 6-digit slip or "", suggestion or "").
    Exactly 6 digits is valid. "471727Q" (6 digits + a letter) is only a
    suggestion — never used automatically. "NO", "N0", "BO", blank, 5 or 7
    digits are invalid."""
    s = me_svc(v).upper().replace(" ", "")
    if len(s) == 6 and s.isdigit():
        return s, ""
    m = _re.fullmatch(r"([A-Z]?)(\d{6})([A-Z]?)", s)
    if m and (m.group(1) or m.group(3)):
        return "", m.group(2)
    return "", ""


def po_date_parse(v, today=None):
    """Old meter PO date -> (date or None, flag text).
    Text with AM/PM ("11/25/2021 12:00:00 AM") is month/day/year. Other text is
    day/month/year unless the middle part can only be a day. A real date cell
    is taken as is, but a date in the future is tried with day and month
    swapped (Excel's usual mix-up) and flagged."""
    today = today or date.today()
    if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() in ("", "nan", "None"):
        return None, ""
    d = None
    if isinstance(v, datetime):
        d = v.date()
    elif isinstance(v, date):
        d = v
    else:
        s = str(v).strip()
        mdy = bool(_re.search(r"\b(AM|PM)\b", s, _re.I))
        m = _re.match(r"^(\d{1,4})[/\-.](\d{1,2})[/\-.](\d{2,4})", s)
        if m:
            a, b, c = (int(x) for x in m.groups())
            try:
                if a > 31:                                  # 2021-11-25
                    d = date(a, b, c)
                else:
                    y = c + 2000 if c < 100 else c
                    if mdy or b > 12:
                        d = date(y, a, b)                   # month / day / year
                    else:
                        d = date(y, b, a)                   # day / month / year
            except ValueError:
                d = None
        if d is None:
            p = pd.to_datetime(s, errors="coerce", dayfirst=True)
            d = None if pd.isna(p) else p.date()
        if d is None:
            return None, f"PO date '{s}' unreadable"
    if d > today:
        try:
            sw = date(d.year, d.day, d.month)
            if sw <= today:
                return sw, f"PO date {d:%d-%m-%Y} was in the future — read as {sw:%d-%m-%Y} (day/month swapped)"
        except ValueError:
            pass
        return d, f"PO date {d:%d-%m-%Y} is in the future"
    return d, ""


def po_no_flag(v) -> str:
    s = me_svc(v)
    if s and not _re.fullmatch(r"[A-Za-z0-9/\-]+", s):
        return f"PO number '{s}' has stray characters"
    return ""


def me_apply_slip_file(df: pd.DataFrame, slip_map: dict, now_txt: str) -> int:
    """Put our slip-book numbers (service no -> slip) on matching rows, by
    Consumer No or SC No. Submitted rows are left alone. Returns rows changed."""
    n = 0
    for i, (cn, sc, sub) in enumerate(zip(df["consumer_no"], df["sc_no"], df["submitted"])):
        v = slip_map.get(cn) or slip_map.get(sc)
        if v and sub != "Y" and df.iat[i, df.columns.get_loc("slip_file")] != v:
            df.iat[i, df.columns.get_loc("slip_file")] = v
            df.iat[i, df.columns.get_loc("updated_at")] = now_txt
            n += 1
    return n


def _me_fits(v: int, pos: int, seq_known: list) -> bool:
    """Does slip v at sequence position pos sit on the installer's series —
    i.e. the nearest known slip before or after it is exactly the right
    distance away?"""
    before = [(p, s) for p, s in seq_known if p < pos]
    after = [(p, s) for p, s in seq_known if p > pos]
    ok = False
    if before:
        p, s = before[-1]
        ok |= (v - s == pos - p)
    if after:
        p, s = after[0]
        ok |= (s - v == p - pos)
    return ok


def compute_slips(df: pd.DataFrame) -> tuple:
    """Work out slip_final / slip_source / confidence / note for EVERY row
    (all sections, all dates — duplicates and series need the whole picture).
    Returns (df, reports) where reports has DataFrames for the Excel sheets."""
    d = df.copy().reset_index(drop=True)
    for c in METER_ENTRY_COLS:
        if c not in d.columns:
            d[c] = ""
    d = d.astype(str).replace({"nan": "", "None": ""})
    n = len(d)
    final = [""] * n
    source = [""] * n
    conf = [""] * n
    notes = [[] for _ in range(n)]
    known = [False] * n            # slip counts as known for series work
    locked = [False] * n           # submitted / manual: never changed
    disagree = []                  # (row, file, app, chosen)
    rep_dup, rep_rev, rep_flag = [], [], []

    # 1. What each row starts with --------------------------------------------
    for i in range(n):
        if d.at[i, "submitted"] == "Y" and slip_check(d.at[i, "slip_final"])[0]:
            final[i], source[i], known[i], locked[i] = slip_check(d.at[i, "slip_final"])[0], d.at[i, "slip_source"] or "submitted", True, True
            conf[i] = "existing"
            continue
        if d.at[i, "slip_source"] == "manual" and slip_check(d.at[i, "slip_final"])[0]:
            final[i], source[i], known[i], locked[i] = d.at[i, "slip_final"], "manual", True, True
            conf[i] = "existing"
            continue
        f, fs = slip_check(d.at[i, "slip_file"])
        a, as_ = slip_check(d.at[i, "slip_app"])
        for raw, sug, lbl in ((d.at[i, "slip_file"], fs, "slip book"), (d.at[i, "slip_app"], as_, "MI Remarks")):
            if sug:
                notes[i].append(f"{lbl} '{raw}' looks like {sug} — not used, check it")
            elif me_svc(raw).isdigit() and len(me_svc(raw)) != 6:
                notes[i].append(f"{lbl} '{raw}' is not 6 digits — ignored")
        if f and a and f != a:
            final[i], source[i] = f, "file"
            disagree.append(i)
        elif f or a:
            final[i] = f or a
            source[i] = "both" if (f and a) else ("file" if f else "app")
        if final[i]:
            known[i] = True
            conf[i] = "existing"

    # Installer sequences: one entry per installation (same new meter number
    # under two service numbers = one installation), in date + time order.
    d["_ord"] = d["date"] + " " + d["time"]
    inst_key = [d.at[i, "new_meter_no"] or ("SVC:" + d.at[i, "consumer_no"]) for i in range(n)]
    twins = {}
    for i, k in enumerate(inst_key):
        twins.setdefault(k, []).append(i)
    rep_of = {k: v[0] for k, v in twins.items()}             # representative row per installation
    for k, rows_ in twins.items():                           # a twin's known slip counts for the install
        r0 = rows_[0]
        if not final[r0]:
            for r in rows_[1:]:
                if final[r]:
                    final[r0], source[r0], conf[r0], known[r0], locked[r0] = final[r], source[r], conf[r], True, locked[r]
                    break

    seqs = {}
    for k, r0 in rep_of.items():
        seqs.setdefault(d.at[r0, "installer_id"].strip().upper(), []).append(r0)
    for who in seqs:
        seqs[who].sort(key=lambda r: (d.at[r, "_ord"], r))

    # 2. Slip book vs MI Remarks disagreements: keep the book unless the book
    #    breaks the series and the MI value fits it.
    for i in disagree:
        r0 = rep_of[inst_key[i]]
        who = d.at[r0, "installer_id"].strip().upper()
        seq = seqs.get(who, [])
        pos = seq.index(r0) if r0 in seq else -1
        sk = [(p, int(final[r])) for p, r in enumerate(seq) if known[r] and r != r0]
        f, a = slip_check(d.at[i, "slip_file"])[0], slip_check(d.at[i, "slip_app"])[0]
        chosen = f
        if pos >= 0 and not _me_fits(int(f), pos, sk) and _me_fits(int(a), pos, sk):
            chosen = a
            final[i], source[i] = a, "app"
            if r0 != i:
                final[r0] = a
            notes[i].append(f"slip book {f} breaks the series; MI Remarks {a} fits — used {a}")
        else:
            notes[i].append(f"slip book {f} and MI Remarks {a} differ — used slip book")
        rep_flag.append(i)
        disagree_row = (i, f, a, chosen)
        disagree[disagree.index(i)] = disagree_row

    # 3. Duplicates across ALL rows: a slip on more than one installation is
    #    blanked on every copy that isn't submitted or manually set.
    by_slip, rows_of_slip = {}, {}
    for i in range(n):
        if final[i]:
            by_slip.setdefault(final[i], set()).add(inst_key[i])
            rows_of_slip.setdefault(final[i], []).append(i)
    used = set(by_slip)                                       # nothing generated may reuse these
    dup_removed = 0
    for s, insts in by_slip.items():
        if len(insts) < 2:
            continue
        rows_ = rows_of_slip[s]
        svcs = [d.at[i, "consumer_no"] for i in rows_]
        for i in rows_:
            others = ", ".join(x for x in svcs if x != d.at[i, "consumer_no"])
            rep_dup.append({"Slip": s, "SC No": d.at[i, "consumer_no"], "Installer": d.at[i, "installer_id"],
                            "Date": d.at[i, "date"], "Time": d.at[i, "time"], "Section": d.at[i, "section"],
                            "Also on": others, "Kept": "Yes" if locked[i] else "No — blanked"})
            if not locked[i]:
                final[i], source[i], conf[i], known[i] = "", "", "", False
                notes[i].append(f"slip {s} also used on {others} — blanked")
                dup_removed += 1
        for k in insts:                                       # representatives follow their rows
            r0 = rep_of[k]
            if final[r0] == s and not locked[r0]:
                final[r0], known[r0] = "", False

    # 4. Reversed days: an installer-day whose slips run DOWN with time.
    rev_days = set()
    for who, seq in seqs.items():
        days = {}
        for r in seq:
            days.setdefault(d.at[r, "date"], []).append(r)
        for day, rows_ in days.items():
            ks = [int(final[r]) for r in rows_ if known[r]]
            if len(ks) >= 2:
                steps = [b - a for a, b in zip(ks, ks[1:])]
                if sum(1 for x in steps if x < 0) > len(steps) / 2:
                    rev_days.add((who, day))
                    rep_rev.append({"Installer": d.at[rows_[0], "installer_id"], "Date": day,
                                    "Slips in time order": ", ".join(str(x) for x in ks),
                                    "Problem": "slips run downward with time (filled in reverse?)"})

    # 5. Series fill, per installer -------------------------------------------
    def _set(r, v, c, why):
        final[r], source[r], conf[r], known[r] = str(v), "series", c, True
        used.add(str(v))
        notes[r].append(why)

    def _gen_ok(vals):
        bad = [v for v in vals if str(v) in used or v < 100000 or v > 999999]
        return not bad, bad

    svc_of_slip = {final[i]: d.at[i, "consumer_no"] for i in range(n) if final[i]}

    for who, seq in seqs.items():
        m = len(seq)
        # HIGH: blanks between two known slips with exactly the right room.
        p = 0
        while p < m:
            if known[seq[p]]:
                p += 1
                continue
            q = p
            while q < m and not known[seq[q]]:
                q += 1
            if p > 0 and q < m:
                a, b = int(final[seq[p - 1]]), int(final[seq[q]])
                day_rev = any((who, d.at[seq[x], "date"]) in rev_days for x in range(p, q))
                vals = [a + (x - p + 1) for x in range(p, q)]
                ok, bad = _gen_ok(vals)
                if day_rev:
                    for x in range(p, q):
                        notes[seq[x]].append("day's slips run downward — not filled")
                elif b - a == q - p + 1 and ok:
                    for x, v in zip(range(p, q), vals):
                        _set(seq[x], v, "HIGH", f"series {a}→{b}")
                elif b - a == q - p + 1:
                    for x, v in zip(range(p, q), vals):
                        if str(v) in used:
                            notes[seq[x]].append(f"{v} would fit but is used on {svc_of_slip.get(str(v), 'another service')}")
                else:
                    free = max(b - a - 1, 0)
                    for x in range(p, q):
                        notes[seq[x]].append(f"{q - p} install(s) but {free} number(s) free between {a} and {b}")
            p = q

        # MEDIUM (a): day edges extending a run of >= 2 consecutive known slips.
        days = {}
        for x, r in enumerate(seq):
            days.setdefault(d.at[r, "date"], []).append(x)
        for day, xs in days.items():
            if (who, day) in rev_days:
                for x in xs:
                    if not known[seq[x]] and "day's slips run downward" not in " ".join(notes[seq[x]]):
                        notes[seq[x]].append("day's slips run downward — not filled; check the slip book")
                continue
            kx = [x for x in xs if known[seq[x]]]
            if len(kx) >= 2:
                # after the last known
                l1, l2 = kx[-2], kx[-1]
                if l2 - l1 == 1 and int(final[seq[l2]]) - int(final[seq[l1]]) == 1:
                    tail = [x for x in xs if x > l2 and not known[seq[x]]]
                    if tail and tail == list(range(l2 + 1, l2 + 1 + len(tail))):
                        base = int(final[seq[l2]])
                        vals = [base + (x - l2) for x in tail]
                        nxt = [int(final[seq[y]]) for y in range(tail[-1] + 1, m) if known[seq[y]]][:1]
                        ok, bad = _gen_ok(vals)
                        if ok and (not nxt or vals[-1] < nxt[0]):
                            for x, v in zip(tail, vals):
                                _set(seq[x], v, "MEDIUM", f"continues {base} after the day's last slip")
                f1, f2 = kx[0], kx[1]
                if f2 - f1 == 1 and int(final[seq[f2]]) - int(final[seq[f1]]) == 1:
                    head = [x for x in xs if x < f1 and not known[seq[x]]]
                    if head and head == list(range(f1 - len(head), f1)):
                        base = int(final[seq[f1]])
                        vals = [base - (f1 - x) for x in head]
                        prv = [int(final[seq[y]]) for y in range(head[0] - 1, -1, -1) if known[seq[y]]][:1]
                        ok, bad = _gen_ok(vals)
                        if ok and (not prv or vals[0] > prv[0]):
                            for x, v in zip(head, vals):
                                _set(seq[x], v, "MEDIUM", f"counts back from {base}, the day's first slip")

        # MEDIUM (b): a day with no known slip — continue from the previous
        # day or count back from the next, if exactly one way is clean.
        for day, xs in days.items():
            if any(known[seq[x]] for x in xs) or (who, day) in rev_days:
                continue
            prv = [(y, int(final[seq[y]])) for y in range(xs[0] - 1, -1, -1) if known[seq[y]]][:1]
            nxt = [(y, int(final[seq[y]])) for y in range(xs[-1] + 1, m) if known[seq[y]]][:1]
            opts = []
            if prv:
                y, s = prv[0]
                vals = [s + (x - y) for x in xs]
                ok, bad = _gen_ok(vals)
                if ok and (not nxt or vals[-1] < nxt[0][1]):
                    opts.append(("prev", vals, s))
            if nxt:
                y, s = nxt[0]
                vals = [s - (y - x) for x in xs]
                ok, bad = _gen_ok(vals)
                if ok and (not prv or vals[0] > prv[0][1]):
                    opts.append(("next", vals, s))
            if len(opts) == 2 and opts[0][1] == opts[1][1]:
                opts = opts[:1]
            if len(opts) == 1:
                how, vals, s = opts[0]
                why = (f"no slip that day — continues from {s} (previous day)" if how == "prev"
                       else f"no slip that day — counts back from {s} (next day)")
                for x, v in zip(xs, vals):
                    _set(seq[x], v, "MEDIUM", why)
            else:
                why = ("no slip that day — both previous-day and next-day series fit; left blank" if len(opts) == 2
                       else "no slip that day and no clean series to continue")
                for x in xs:
                    if not any("install(s) but" in t for t in notes[seq[x]]):
                        notes[seq[x]].append(why)

    # Twins copy their installation's slip.
    for k, rows_ in twins.items():
        r0 = rows_[0]
        for r in rows_[1:]:
            if final[r0] and not final[r]:
                final[r], source[r], conf[r] = final[r0], source[r0], conf[r0]
                notes[r].append(f"same new meter as {d.at[r0, 'consumer_no']}")

    # PO checks
    today = date.today()
    po_dates = []
    for i in range(n):
        pd_, fl = po_date_parse(d.at[i, "po_date"], today)
        po_dates.append(pd_)
        for t in (fl, po_no_flag(d.at[i, "po_no"])):
            if t:
                notes[i].append(t)
                rep_flag.append(i)

    d["slip_final"] = final
    d["slip_source"] = source
    d["confidence"] = conf
    d["note"] = ["; ".join(dict.fromkeys(t)) for t in notes]
    d["_po_date"] = po_dates
    d["_flag"] = [i in set(rep_flag) for i in range(n)]
    d = d.drop(columns=["_ord"])
    reports = {
        "dup": pd.DataFrame(rep_dup),
        "rev": pd.DataFrame(rep_rev),
        "disagree": pd.DataFrame([{"SC No": d.at[i, "consumer_no"], "Installer": d.at[i, "installer_id"],
                                   "Date": d.at[i, "date"], "Time": d.at[i, "time"], "Slip book": f,
                                   "MI Remarks": a, "Used": c} for i, f, a, c in disagree]),
        "dup_removed": dup_removed,
    }
    return d, reports


def me_pick_service(consumer_no: str, sc_no: str, pending: set) -> tuple:
    """(SC No for the portal, Alt Service No). The portal's USCNO is the MI
    Consumer No; with a pending list, whichever of the two is on it wins."""
    if pending:
        if consumer_no in pending:
            return consumer_no, sc_no
        if sc_no and sc_no in pending:
            return sc_no, consumer_no
    return consumer_no or sc_no, sc_no if consumer_no else ""


def me_slip_status(row) -> str:
    if row["submitted"] == "Y":
        return "Submitted"
    if not row["slip_final"]:
        return "Blank"
    if row["confidence"] in ("HIGH", "MEDIUM"):
        return f"Generated {row['confidence']}"
    return {"manual": "Manual", "file": "Slip book", "app": "MI Remarks", "both": "Slip book = MI"}.get(
        row["slip_source"], "Existing")


def build_meter_entry_xlsx(rows: pd.DataFrame, reports: dict, pending: set, pending_missing: pd.DataFrame) -> bytes:
    """The Excel MeterUploader imports: "Upload" (exact headers, in order) plus
    Summary, Fix before upload, Duplicate slips, Slip check, Not in data."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    ws = wb.active
    ws.title = "Upload"
    ws.append(ME_UPLOAD_HEADERS)
    hdr_fill = PatternFill("solid", fgColor="14181D")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = hdr_fill
        c.alignment = Alignment(horizontal="center")
    fills = {"HIGH": PatternFill("solid", fgColor="C6EFCE"), "MEDIUM": PatternFill("solid", fgColor="FFEB9C"),
             "blank": PatternFill("solid", fgColor="D9D9D9"), "problem": PatternFill("solid", fgColor="FFC7CE")}

    def _num(s):
        s = me_svc(s)
        return int(s) if s.isdigit() else (s or None)

    def _kwh(s):
        try:
            return float(s) if s not in ("", None) else None
        except ValueError:
            return s

    ncol = len(ME_UPLOAD_HEADERS)
    for row_i, r in enumerate(rows.to_dict("records"), start=2):
        svc, alt = me_pick_service(r["consumer_no"], r["sc_no"], pending)
        try:
            inst_d = datetime.strptime(r["date"], "%Y-%m-%d")
        except (TypeError, ValueError):
            inst_d = None
        ws.append([_num(svc), r["new_meter_no"], r["old_meter_no"], _kwh(r["final_kwh"]),
                   int(r["slip_final"]) if r["slip_final"] else None, r["po_no"], r["_po_date"],
                   inst_d, r["time"], r["installer_id"], r["section"], _num(alt), me_slip_status(r),
                   r["confidence"], r["note"]])
        for col in (1, 5, 12):
            ws.cell(row=row_i, column=col).number_format = "0"
        ws.cell(row=row_i, column=7).number_format = "DD-MM-YYYY"
        ws.cell(row=row_i, column=8).number_format = "DD-MM-YYYY"
        kind = ("problem" if r["_flag"] else "blank" if not r["slip_final"]
                else r["confidence"] if r["confidence"] in ("HIGH", "MEDIUM") else None)
        if kind:
            for col in range(1, ncol + 1):
                ws.cell(row=row_i, column=col).fill = fills[kind]
    widths = [14, 18, 18, 12, 10, 14, 12, 12, 10, 16, 18, 14, 16, 11, 60]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    ws.freeze_panes = "A2"

    def _sheet(title, df, cols=None):
        s = wb.create_sheet(title)
        if df is None or df.empty:
            s.append(["Nothing to show"])
            return
        cols = cols or list(df.columns)
        s.append(cols)
        for i in range(1, len(cols) + 1):
            s.cell(row=1, column=i).font = Font(bold=True)
        for rec in df[cols].itertuples(index=False):
            s.append([(_num(v) if isinstance(v, str) and v.isdigit() and len(v) > 9 else v) for v in rec])
        for i in range(1, len(cols) + 1):
            s.column_dimensions[s.cell(row=1, column=i).column_letter].width = 18
        s.freeze_panes = "A2"

    st_ = me_summary(rows, reports)
    _sheet("Summary", pd.DataFrame({"Item": list(st_), "Count": list(st_.values())}))
    fix = rows[(rows["slip_final"] == "") | rows["_flag"]]
    _sheet("Fix before upload", fix.assign(Reason=fix["note"].where(fix["note"] != "", "no slip")),
           ["consumer_no", "sc_no", "date", "time", "installer_id", "section", "slip_final", "Reason"])
    _sheet("Duplicate slips", reports.get("dup"))
    chk = pd.concat([reports.get("disagree", pd.DataFrame()).assign(Kind="file vs app")
                     if not reports.get("disagree", pd.DataFrame()).empty else pd.DataFrame(),
                     reports.get("rev", pd.DataFrame()).assign(Kind="reversed day")
                     if not reports.get("rev", pd.DataFrame()).empty else pd.DataFrame()], ignore_index=True)
    _sheet("Slip check - file vs app", chk.fillna(""))
    _sheet("Not in data", pending_missing)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def me_summary(rows: pd.DataFrame, reports: dict) -> dict:
    c = rows["confidence"]
    return {"Rows": len(rows), "Existing slips": int((c == "existing").sum()), "Generated HIGH": int((c == "HIGH").sum()),
            "Generated MEDIUM": int((c == "MEDIUM").sum()), "Blank": int((rows["slip_final"] == "").sum()),
            "Duplicates removed (all data)": int(reports.get("dup_removed", 0)),
            "Flagged rows": int(rows["_flag"].sum()), "Already submitted": int((rows["submitted"] == "Y").sum())}


# ── Readers for the four uploads ──────────────────────────────────────────────
def _me_header_scan(ws, wants: list, rows: int = 15):
    """(header row, {want: col}) where every `wants` entry (a tuple of words)
    matches some header cell by substring, or (None, None)."""
    for r in range(1, min(rows, ws.max_row) + 1):
        cells = {c: str(ws.cell(row=r, column=c).value or "").strip().lower() for c in range(1, ws.max_column + 1)}
        found = {}
        for want in wants:
            for c, v in cells.items():
                if v and any(w in v for w in want):
                    found[want] = c
                    break
        if len(found) == len(wants):
            return r, found
    return None, None


def read_slip_file(uploaded_file) -> dict:
    """Our slip-book file: {service no: slip text}. Any sheet with a service
    number column and a REMARKS / slip column."""
    ws = read_mdms_sheet(uploaded_file)
    svc_w, slip_w = ("uscno", "service", "sc no", "scno", "consumer"), ("remark", "slip")
    hr, cols = _me_header_scan(ws, [svc_w, slip_w])
    if hr is None:
        return {}
    out = {}
    for r in range(hr + 1, ws.max_row + 1):
        k = me_svc(ws.cell(row=r, column=cols[svc_w]).value)
        v = ws.cell(row=r, column=cols[slip_w]).value
        if k and v is not None and str(v).strip():
            out[k] = me_svc(v)
    return out


def read_pending_file(uploaded_file):
    """Portal pending list: column B = USCNO, column E = new meter no.
    Returns (set of USCNO, DataFrame USCNO / New Meter No)."""
    ws = read_mdms_sheet(uploaded_file)
    rows = []
    for r in range(1, ws.max_row + 1):
        u = me_svc(ws.cell(row=r, column=2).value)
        if u.isdigit() and len(u) >= 6:
            rows.append({"USCNO": u, "New Meter No": me_svc(ws.cell(row=r, column=5).value)})
    df = pd.DataFrame(rows, columns=["USCNO", "New Meter No"])
    return set(df["USCNO"]), df


def read_submitted_report(uploaded_file) -> set:
    """MeterUploader's report: the "SC No" column of its "Submitted" sheet."""
    wb = openpyxl.load_workbook(uploaded_file, read_only=True, data_only=True)
    name = next((n for n in wb.sheetnames if n.strip().lower() == "submitted"), None)
    if not name:
        return set()
    ws = wb[name]
    it = ws.iter_rows(values_only=True)
    hdr = [str(h or "").strip().lower() for h in next(it, [])]
    if "sc no" not in hdr:
        return set()
    ci = hdr.index("sc no")
    return {me_svc(r[ci]) for r in it if r and len(r) > ci and me_svc(r[ci])}




# ── Data: install log + the MeterEntryData overlay ────────────────────────────
ME_OVERLAY_KEEP = ("slip_file", "slip_final", "slip_source", "submitted", "updated_at")


def me_rows_from_log(log: pd.DataFrame) -> tuple:
    """The install log as meter-entry rows, one per Consumer No (the earliest
    install if a consumer appears twice). Returns (rows, installs with no Consumer No)."""
    if log is None or log.empty or "sno" not in log.columns:
        return pd.DataFrame(columns=METER_ENTRY_COLS), 0
    lg = log.copy()
    for c in ("date", "time", "installer_id", "location", "sno", "old_meter_no", "new_meter_no",
              "change_slip", "sc_no", "final_kwh", "po_no", "po_date"):
        if c not in lg.columns:
            lg[c] = ""
    lg = lg[lg["installer_id"].map(is_valid_installer_id)]
    sno = lg["sno"].map(me_svc)
    no_sno = int((sno == "").sum())
    lg = lg.assign(_cn=sno)[sno != ""].sort_values(["date", "time"]).drop_duplicates("_cn")
    txt = lambda c: lg[c].astype(str).replace({"nan": "", "None": ""}).str.strip()
    out = pd.DataFrame({
        "date": txt("date"), "time": txt("time"), "installer_id": txt("installer_id"), "section": txt("location"),
        "sc_no": lg["sc_no"].map(me_svc), "consumer_no": lg["_cn"], "old_meter_no": txt("old_meter_no"),
        "new_meter_no": txt("new_meter_no"), "final_kwh": txt("final_kwh"), "po_no": txt("po_no"),
        "po_date": txt("po_date"), "slip_app": lg["change_slip"].map(me_svc),
    })
    for c in METER_ENTRY_COLS:
        if c not in out.columns:
            out[c] = ""
    out["submitted"] = "N"
    return out[METER_ENTRY_COLS].reset_index(drop=True), no_sno


def me_load_overlay(fresh: bool = False) -> pd.DataFrame:
    """MeterEntryData, all sections (raw — the duplicate and series checks need
    everyone's slips, also in the supervisor app)."""
    raw = get_data_unscoped(METER_ENTRY_SHEET) if fresh else _get_data_raw(METER_ENTRY_SHEET)
    if raw is None or raw.empty:
        return pd.DataFrame(columns=METER_ENTRY_COLS)
    raw = raw.copy()
    for c in METER_ENTRY_COLS:
        if c not in raw.columns:
            raw[c] = ""
    raw = raw[METER_ENTRY_COLS].astype(str).replace({"nan": "", "None": ""})
    for c in ("consumer_no", "sc_no", "slip_app", "slip_file", "slip_final"):
        raw[c] = raw[c].map(me_svc)
    raw["submitted"] = raw["submitted"].where(raw["submitted"].isin(["Y", "N"]), "N")
    return raw[raw["consumer_no"] != ""].drop_duplicates("consumer_no", keep="last").reset_index(drop=True)


def me_combine(rows: pd.DataFrame, overlay: pd.DataFrame) -> pd.DataFrame:
    """Install-log rows with the overlay's slip-book number, manual / submitted
    slip and submitted flag laid on top (matched by Consumer No)."""
    if overlay is None or overlay.empty:
        return rows
    ov = overlay.set_index("consumer_no")
    out = rows.copy()
    m = out["consumer_no"].isin(ov.index)
    if m.any():
        o = ov.loc[out.loc[m, "consumer_no"]]
        out.loc[m, "slip_file"] = o["slip_file"].values
        out.loc[m, "submitted"] = o["submitted"].values
        keep = (o["submitted"].values == "Y") | (o["slip_source"].values == "manual")
        idx = out.index[m][keep]
        out.loc[idx, "slip_final"] = o["slip_final"].values[keep]
        out.loc[idx, "slip_source"] = o["slip_source"].values[keep]
    return out


def me_upsert_overlay(changes: list, now_txt: str) -> bool:
    """Write overlay rows (dicts with consumer_no + any METER_ENTRY_COLS) into
    MeterEntryData, replacing earlier rows for the same Consumer No."""
    ov = me_load_overlay(fresh=True)
    rows = {r["consumer_no"]: r for r in ov.to_dict("records")}
    for ch in changes:
        cur = rows.get(ch["consumer_no"], {c: "" for c in METER_ENTRY_COLS})
        cur.update({k: ("" if v is None else str(v)) for k, v in ch.items() if k in METER_ENTRY_COLS})
        cur["updated_at"] = now_txt
        if cur.get("submitted") not in ("Y", "N"):
            cur["submitted"] = "N"
        rows[ch["consumer_no"]] = cur
    out = pd.DataFrame(list(rows.values()), columns=METER_ENTRY_COLS)
    with store_save():        # supervisors may write this sheet (their own sections)
        return safe_update(METER_ENTRY_SHEET, out.astype(str))


def me_now() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M")


def _me_in_scope(sec) -> bool:
    return in_sup_scope(sec) if SUPERVISOR_MODE else True


# ── The Dashboard section ─────────────────────────────────────────────────────
@st.fragment
def render_meter_entry_section():
    """Dashboard (and supervisor app): pick dates and sections, download the
    Excel MeterUploader imports. A fragment: its controls rerun only itself."""
    exp = st.expander("📤 Meter Entry Export — Excel for MeterUploader", key="me_exp", on_change="rerun")
    if not getattr(exp, "open", True):
        return
    with exp:
        _me_body()


def _me_body():
    now_txt = me_now()
    st.markdown("""<style>
        [class*="st-key-me_"] [data-testid="stFileUploaderDropzone"] { padding: 2px 6px; min-height: 0; height: 42px; }
        [class*="st-key-me_"] [data-testid="stFileUploaderDropzoneInstructions"] { display: none; }
    </style>""", unsafe_allow_html=True)

    log = _get_data_raw("UploadedInstallLog")           # all sections: duplicates are checked everywhere
    rows, no_sno = me_rows_from_log(log)
    if rows.empty:
        st.info("No installs with a Consumer No in the install log yet.")
        return
    overlay = me_load_overlay()
    allrows = me_combine(rows, overlay)
    sig = (len(log), _sheet_version("UploadedInstallLog"), _sheet_version(METER_ENTRY_SHEET), len(overlay))
    cache = st.session_state.get("_me_comp")
    if not cache or cache[0] != sig:
        st.session_state["_me_comp"] = (sig, *compute_slips(allrows))
    _, comp, rep = st.session_state["_me_comp"]

    # 1. Filters ---------------------------------------------------------------
    mine = comp[comp["section"].map(_me_in_scope)]
    dts = pd.to_datetime(mine["date"], errors="coerce")
    dmin = dts.min().date() if dts.notna().any() else date.today()
    dmax = dts.max().date() if dts.notna().any() else date.today()
    f1, f2 = st.columns([1.2, 2])
    with f1:
        dr = st.date_input("Installation dates", value=(max(dmin, dmax.replace(day=1)), dmax),
                           min_value=dmin, max_value=dmax, format="DD/MM/YYYY", key="me_dates")
    secs_all = sorted(s for s in mine["section"].unique() if s)
    with f2:
        secs = st.multiselect("Sections", secs_all, default=secs_all, key="me_secs")
    f3, f4 = st.columns([1.6, 1])
    with f3:
        who = st.selectbox("Installer", ["All installers"] + sorted(mine["installer_id"].unique()), key="me_who")
    with f4:
        extras = st.popover("Optional files", width="stretch")
    with extras:
        st.caption("Slip-book numbers, the portal's pending list, or MeterUploader's report to mark rows submitted.")
        f_slip = st.file_uploader("Slip book file", type=["xlsx", "csv"], key="me_slip")
        f_pend = st.file_uploader("Portal pending list", type=["xlsx"], key="me_pend")
        f_sub = st.file_uploader("MeterUploader report ('Submitted' sheet)", type=["xlsx"], key="me_sub")
    t1, t2 = st.columns(2)

    def _fp(f):
        return f"{getattr(f, 'name', '')}|{getattr(f, 'size', '')}"

    pend_set, pend_df = set(), pd.DataFrame(columns=["USCNO", "New Meter No"])
    if f_pend is not None:
        if st.session_state.get("_me_pend_fp") != _fp(f_pend):
            st.session_state["_me_pend_fp"] = _fp(f_pend)
            st.session_state["_me_pend"] = read_pending_file(f_pend)
        pend_set, pend_df = st.session_state.get("_me_pend", (set(), pend_df))
    with t1:
        pend_only = st.toggle("Pending on portal only", value=False, disabled=not pend_set, key="me_pend_only")
    with t2:
        inc_blank = st.toggle("Include rows without slip", value=True, key="me_inc_blank")

    # Optional uploads (saved to MeterEntryData) ---------------------------------
    if f_slip is not None and st.session_state.get("_me_slip_fp") != _fp(f_slip):
        st.session_state["_me_slip_fp"] = _fp(f_slip)
        smap = read_slip_file(f_slip)
        if not smap:
            st.error("❌ No service number + REMARKS / slip columns found in the slip file.")
        else:
            m = mine[mine["consumer_no"].isin(smap) | mine["sc_no"].isin(smap)]
            ch = [{"consumer_no": r["consumer_no"], "slip_file": me_svc(smap.get(r["consumer_no"]) or smap.get(r["sc_no"])),
                   "section": r["section"], "date": r["date"], "installer_id": r["installer_id"]}
                  for r in m.to_dict("records") if r["submitted"] != "Y"]
            if ch and me_upsert_overlay(ch, now_txt):
                st.success(f"✅ Slip book: {len(ch):,} row(s) got a slip-book number.")
                st.rerun()
            elif not ch:
                st.warning("⚠️ None of the slip file's service numbers are in your installs.")
    if f_sub is not None and st.session_state.get("_me_sub_fp") != _fp(f_sub):
        st.session_state["_me_sub_fp"] = _fp(f_sub)
        done = read_submitted_report(f_sub)
        if not done:
            st.error("❌ No 'Submitted' sheet with an 'SC No' column in this file.")
        else:
            m = mine[(mine["consumer_no"].isin(done) | mine["sc_no"].isin(done)) & (mine["submitted"] != "Y")]
            # The slip each row went in with is frozen with it.
            ch = [{**{c: r[c] for c in METER_ENTRY_COLS if c in r}, "submitted": "Y"} for r in m.to_dict("records")]
            if ch and me_upsert_overlay(ch, now_txt):
                st.success(f"✅ Marked {len(ch):,} row(s) as submitted.")
                st.rerun()
            elif not ch:
                st.info("Nothing new to mark — those rows are already submitted or not in your sections.")

    d_from, d_to = (dr if isinstance(dr, (list, tuple)) and len(dr) == 2 else (dr, dr))
    v = mine[(dts >= pd.Timestamp(d_from)) & (dts <= pd.Timestamp(d_to)) & mine["section"].isin(secs)]
    if who != "All installers":
        v = v[v["installer_id"] == who]
    if pend_only and pend_set:
        v = v[v["consumer_no"].isin(pend_set) | v["sc_no"].isin(pend_set)]
    if not inc_blank:
        v = v[v["slip_final"] != ""]
    v = v.sort_values(["section", "installer_id", "date", "time"])

    # 2. Summary + download --------------------------------------------------------
    sm = me_summary(v, rep)
    render_stat_tiles([
        ("list", f"{sm['Rows']:,}", "Rows", "in filter", "normal"),
        ("check", f"{sm['Existing slips']:,}", "Existing", "slips", "normal"),
        ("bolt", f"{sm['Generated HIGH']:,}/{sm['Generated MEDIUM']:,}", "Filled", "high/med", "normal"),
        ("alert", f"{sm['Blank']:,}", "Blank", f"{sm['Flagged rows']:,} flagged",
         "danger" if sm["Blank"] or sm["Flagged rows"] else "normal"),
    ])
    known_svcs = set(comp["consumer_no"]) | set(comp["sc_no"])
    pend_missing = pend_df[~pend_df["USCNO"].isin(known_svcs)] if pend_set else pend_df
    sec_txt = "-".join(_re.sub(r"[^A-Za-z0-9]+", "", s)[:12] for s in secs) if len(secs) <= 3 else f"{len(secs)}sections"
    fname = f"MeterEntries_{sec_txt or 'none'}_{pd.Timestamp(d_from):%Y%m%d}_{pd.Timestamp(d_to):%Y%m%d}.xlsx"
    if not v.empty:
        lazy_download_button(f"📥 Download Excel for MeterUploader ({len(v):,} rows)",
                             lambda: build_meter_entry_xlsx(v, rep, pend_set, pend_missing), fname,
                             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "me_dl")
    _bits = [f"Duplicate slips blanked across all sections: {sm['Duplicates removed (all data)']:,}"]
    if not rep["rev"].empty:
        _bits.append(f"reversed days: {len(rep['rev']):,}")
    if no_sno:
        _bits.append(f"{no_sno:,} install(s) have no Consumer No and can't be exported")
    _miss = int((v["final_kwh"] == "").sum())
    if _miss:
        _bits.append(f"{_miss:,} row(s) have no final kWh / PO yet — upload their MI file once in Admin → "
                     "Master MDMS upload (older installs were saved before these were captured)")
    if pend_set and not pend_missing.empty:
        _bits.append(f"{len(pend_missing):,} pending service(s) not in the data (see 'Not in data' sheet)")
    st.caption(" · ".join(_bits))

    # 3. Rows, with slip corrections -----------------------------------------------
    with st.popover(f"Check / correct slips ({len(v):,} rows)", width="stretch"):
        show = pd.DataFrame({
            "SC No": v["consumer_no"], "Date": v["date"], "Time": v["time"], "Installer": v["installer_id"],
            "Section": v["section"], "Slip": v["slip_final"], "Status": v.apply(me_slip_status, axis=1),
            "Notes": v["note"],
        })
        ed = st.data_editor(show, hide_index=True, width="stretch", key=f"me_ed_{sig[0]}_{sig[2]}",
                            height=dataframe_height(len(show), max_px=440),
                            disabled=["SC No", "Date", "Time", "Installer", "Section", "Status", "Notes"],
                            column_config={"Slip": st.column_config.TextColumn(
                                "Slip", help="6 digits; saved as a manual correction")})
        changed = ed[ed["Slip"].astype(str) != show["Slip"].astype(str)]
        if not changed.empty:
            pin_ok = True
            if not SUPERVISOR_MODE:
                pin_ok = st.text_input("PIN to save slip corrections", type="password", key="me_pin") == PIN_CODE
            if st.button(f"💾 Save {len(changed)} slip correction(s)", type="primary", width="stretch",
                         disabled=not pin_ok, key="me_save_corr"):
                used = {s: c for s, c in zip(comp["slip_final"], comp["consumer_no"]) if s}
                by_cn = mine.set_index("consumer_no")
                errs, ch = [], []
                for _, r in changed.iterrows():
                    s = me_svc(r["Slip"])
                    if s and not slip_check(s)[0]:
                        errs.append(f"{r['SC No']}: '{s}' is not 6 digits")
                    elif s and used.get(s) not in (None, r["SC No"]):
                        errs.append(f"{r['SC No']}: {s} is already on {used[s]}")
                    elif r["SC No"] not in by_cn.index or by_cn.at[r["SC No"], "submitted"] == "Y":
                        errs.append(f"{r['SC No']}: submitted or not in your sections — not changed")
                    else:
                        b = by_cn.loc[r["SC No"]]
                        ch.append({"consumer_no": r["SC No"], "slip_final": s, "slip_source": "manual" if s else "",
                                   "section": b["section"], "date": b["date"], "installer_id": b["installer_id"]})
                for e in errs:
                    st.error(f"❌ {e}")
                if ch and me_upsert_overlay(ch, now_txt):
                    st.success(f"✅ Saved {len(ch)} correction(s).")
                    st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
#  DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════
with tab_dash:
    if tab_dash.open:   # only the open tab runs (tabs are created with on_change="rerun")
        df_inst = df_installations_master
        df_inv = df_inventory_master
        # One row: ↻ Refresh · month picker (no separate heading — the card
        # below says what it is).
        with st.container(key="row_dash_top"):
            _rc, _mc = st.columns([1, 5], vertical_alignment="top")
        with _rc:
            refresh_button("dash", label="↻")

        if df_inst.empty or not has_col(df_inst, "date", "qty_1ph", "qty_3ph", "location"):
            st.info("No installation data yet.")
        else:
            df_month = df_inst.copy()
            df_month["_date"] = pd.to_datetime(df_month["date"], errors="coerce")
            df_month["qty_1ph"] = safe_numeric_col(df_month, "qty_1ph")
            df_month["qty_3ph"] = safe_numeric_col(df_month, "qty_3ph")

            today = today_ist()
            # Month to view: this month by default, or any earlier month that
            # has installs. `ov_day` stands in for "today" in everything below:
            # today for the current month, the month's last day for a past one.
            _cur_mk = month_key(today)
            _mk_have = sorted({k for k in df_month["_date"].dt.strftime("%Y-%m").dropna() if k <= _cur_mk},
                              reverse=True)
            _mk_opts = [_cur_mk] + [k for k in _mk_have if k != _cur_mk]
            with _mc:
                ov_mk = st.selectbox("Month", _mk_opts, format_func=month_label, key="dash_month_view",
                                     label_visibility="collapsed")
            ov_current = ov_mk == _cur_mk
            _oy, _om = int(ov_mk[:4]), int(ov_mk[5:7])
            ov_day = today if ov_current else date(_oy, _om, calendar.monthrange(_oy, _om)[1])
            ov_name = "This Month" if ov_current else month_label(ov_mk)
            this_month = df_month[(df_month["_date"].dt.month == ov_day.month) & (df_month["_date"].dt.year == ov_day.year)]

            m_1ph = int(this_month["qty_1ph"].sum())
            m_3ph = int(this_month["qty_3ph"].sum())
            m_total = m_1ph + m_3ph
            # Check meters: normal installs (already in the counts above) that
            # earn Rs. CHECK_METER_RATE extra each.
            m_cm_site = month_check_meters(month_key(ov_day))
            m_cm = int(sum(m_cm_site.values()))

            # HeroStat measures against the monthly TARGET (set in Admin), not
            # against stock received — stock on hand says nothing about whether
            # the month is on course.
            # Days remaining are counted from the last date that actually has
            # installs recorded, so a day already counted in m_total is not also
            # counted as a day still available.
            last_install_dt = this_month["_date"].max() if not this_month.empty else None
            last_install_date = last_install_dt.date() if pd.notna(last_install_dt) else None
            month_target = target_for_month(month_key(ov_day))
            tgt = monthly_target_status(m_total, month_target, ov_day, last_install_date)
            if month_target and not ov_current:
                # A finished month: the result against target, no "days left".
                _diff = m_total - month_target
                render_hero_stat(
                    f"{ov_name.upper()} · INSTALLS VS TARGET",
                    f"{m_total:,} / {month_target:,}",
                    f"{tgt['pct']:.0f}% of target · month complete",
                    tgt["pct"],
                )
                render_stat_tiles([
                    ("bolt", f"{m_1ph:,}", "1PH", "month", "normal"),
                    ("bolt", f"{m_3ph:,}", "3PH", "month", "normal"),
                    ("check", f"{m_cm:,}", "Check", "meters", "normal"),
                    ("target", f"{abs(_diff):,}", "Above" if _diff >= 0 else "Short", "target",
                     "normal" if _diff >= 0 else "danger"),
                ])
            elif month_target:
                render_hero_stat(
                    "THIS MONTH · INSTALLS VS TARGET",
                    f"{m_total:,} / {month_target:,}",
                    f"{tgt['pct']:.0f}% of target · {tgt['days_left']} working day(s) left",
                    tgt["pct"],
                )
                render_stat_tiles([
                    ("bolt", f"{m_1ph:,}", "1PH", f"{m_cm:,} check mtrs", "normal"),
                    ("bolt", f"{m_3ph:,}", "3PH", "month", "normal"),
                    ("target", f"{tgt['remaining']:,}", "To go", "installs", "normal"),
                    ("gauge", f"{tgt['per_day_needed']:.0f}", "Need", "per day",
                     "normal" if tgt["on_track"] else "danger"),
                ])
            else:
                # No target for these sites (supervisor app, no site targets
                # set in Admin): the count, without a 0% against nothing.
                render_hero_stat(f"{ov_name.upper()} · INSTALLS", f"{m_total:,}",
                                 f"{tgt['days_left']} working day(s) left" if ov_current else "Month complete", 0)
                render_stat_tiles([
                    ("bolt", f"{m_1ph:,}", "1PH", "month", "normal"),
                    ("bolt", f"{m_3ph:,}", "3PH", "month", "normal"),
                    ("check", f"{m_cm:,}", "Check", "meters", "normal"),
                ])
            # -- Month-end forecast -------------------------------------------
            def _daily_totals(frame):
                if frame.empty:
                    return {}
                g = frame.assign(_n=frame["qty_1ph"] + frame["qty_3ph"]).groupby(frame["_date"].dt.date)["_n"].sum()
                return {d: int(v) for d, v in g.items() if v > 0}
            _pm_y, _pm_m = (ov_day.year, ov_day.month - 1) if ov_day.month > 1 else (ov_day.year - 1, 12)
            prev_month = df_month[(df_month["_date"].dt.month == _pm_m) & (df_month["_date"].dt.year == _pm_y)]
            _daily_now, _daily_prev = _daily_totals(this_month), _daily_totals(prev_month)
            fc = month_end_forecast(_daily_now, ov_day, datetime.now(IST).strftime("%H:%M:%S"),
                                    _daily_prev, FORECAST_DAY_END)
            # The forecast is for the month in progress only.
            if ov_current and fc["basis"] != "none":
                _vs = (fc["forecast"] / month_target * 100) if month_target else 0
                _gap = fc["forecast"] - month_target
                render_stat_tiles([
                    ("chart", f"{fc['forecast']:,}", "Forecast", f"{fc['low']:,}–{fc['high']:,}",
                     "normal" if not month_target or fc["forecast"] >= month_target else "danger"),
                    ("target", f"{_vs:.0f}%" if month_target else "—", "Of target",
                     (f"{abs(_gap):,} {'above' if _gap >= 0 else 'short'}" if month_target else "—"),
                     "normal" if not month_target or _vs >= 100 else "danger"),
                    ("bolt", f"{fc['pace']:.0f}", "Pace", "per day", "normal"),
                ])
                _basis_txt = {"recent": f"last {min(fc['worked_days'], FORECAST_RECENT_DAYS)} worked days' pace",
                              "blend": "this month blended with last month",
                              "last_month": "last month's pace"}[fc["basis"]]
                st.caption(f"Forecast from {_basis_txt} · {fc['days_left']} working day(s) left"
                           + (f" after {fc['holidays_left']} holiday(s)" if fc["holidays_left"] else ""))


            # Installs vs the daily minimum, every active day of the month.
            _dm = _chart_df_daily_min(month_installations(month_key(ov_day)))
            if not _dm.empty:
                sub_hdr("target", f"{ov_name} — Daily installs vs minimum")
                _met = int((_dm["Diff"] >= 0).sum())
                render_stat_tiles([
                    ("calendar", f"{len(_dm)}", "Active", "days", "normal"),
                    ("target", f"{_dm['Min'].mean():,.0f}", "Avg min", "per day", "normal"),
                    ("bolt", f"{_dm['Installs'].mean():,.0f}", "Avg installs", "per day",
                     "normal" if _dm["Installs"].mean() >= _dm["Min"].mean() else "danger"),
                    ("check", f"{_met} / {len(_dm)}", "Days", "at minimum", "normal"),
                ])
                _open = remaining_work_days(month_key(ov_day), last_install_date) if (ov_current and month_target) else []
                show_chart(chart_daily_min(_dm, daily_target_for_month(month_key(ov_day)),
                                           tgt["per_day_needed"] if _open else 0.0, _open), key="ch_daily_min")
                # The month's calendar (moved here from Analytics): tap a day for its sections.
                render_daily_calendar(month_key(ov_day))

            # Billing and costs: admin app only (supervisors see no rupee figures).
            if not SUPERVISOR_MODE:
                sub_hdr("rupee", f"{ov_name} — Billing")
                # Slabs run on the month's total installs (1PH + 3PH together).
                billing = calculate_1ph_incentive_billing(m_1ph, m_3ph)
                billing3 = calculate_3ph_billing(m_3ph, m_1ph)
                # Cost per install by type, from the Expenses tab's site model — beside
                # the billed rate so the two can be compared at a glance.
                _exp_now = load_expenses()
                cost_model = site_cost_breakdown(_exp_now, month_key(ov_day))
                month_cost = expense_summary(_exp_now, month_key(ov_day), m_1ph, m_3ph)
                # Tier incentive by install date: each day's installs earn the slab
                # rate for the positions they reached in the month's running count,
                # so the 1PH/3PH split follows when each type was installed. The
                # month's total incentive is unchanged.
                _bd = cost_model["billing"]
                if _bd["n1"] + _bd["n3"] == m_1ph + m_3ph and (m_1ph + m_3ph):
                    for _b, _inc, _n in ((billing, _bd["inc1"], m_1ph), (billing3, _bd["inc3"], m_3ph)):
                        _b["tier_incentive"] = _inc
                        _b["total_cost"] = _b["base_cost"] + _b["flat_addon"] + _inc
                        _b["blended_per_install"] = (_b["total_cost"] / _n) if _n else 0.0
                bill_tbl = pd.DataFrame([
                    {"Type": "1PH", "Installs": m_1ph, "Billing (Rs.)": round(billing["total_cost"]),
                     "Billed / Install": fmt_rs(billing["blended_per_install"] if m_1ph else None, 2),
                     "Cost / Install": fmt_rs(cost_model["cpi1"], 2)},
                    {"Type": "3PH", "Installs": m_3ph, "Billing (Rs.)": round(billing3["total_cost"]),
                     "Billed / Install": fmt_rs(billing3["blended_per_install"] if m_3ph else None, 2),
                     "Cost / Install": fmt_rs(cost_model["cpi3"], 2)},
                    {"Type": "Check meters", "Installs": m_cm,
                     "Billing (Rs.)": round(m_cm * CHECK_METER_RATE),
                     "Billed / Install": fmt_rs(CHECK_METER_RATE if m_cm else None, 2),
                     "Cost / Install": ""},
                    {"Type": "TOTAL", "Installs": m_1ph + m_3ph,
                     "Billing (Rs.)": round(billing["total_cost"] + billing3["total_cost"] + m_cm * CHECK_METER_RATE),
                     "Billed / Install": fmt_rs(((billing["total_cost"] + billing3["total_cost"]
                                                  + m_cm * CHECK_METER_RATE) / (m_1ph + m_3ph))
                                                if (m_1ph + m_3ph) else None, 2),
                     "Cost / Install": fmt_rs(month_cost["total_per_install"], 2)},
                ])
                render_scroll_table(bill_tbl)
                with st.expander("View slab breakdown"):
                    # One set of slabs on the month's total installs, whatever the
                    # type; each type then takes its share of that incentive.
                    st.markdown(f"**Tier slabs — {m_1ph + m_3ph:,} installs ({m_1ph:,} 1PH + {m_3ph:,} 3PH)**")
                    slab_df = pd.DataFrame(billing["slabs"])
                    if not slab_df.empty:
                        slab_df["To"] = slab_df["To"].astype(str)
                        slab_df = slab_df.rename(columns={"Installs": "Installs (1PH + 3PH)"})
                        slab_df = pd.concat([slab_df, pd.DataFrame([{
                            "From": "TOTAL", "To": "", "Rate (Rs.)": "",
                            "Installs (1PH + 3PH)": int(slab_df["Installs (1PH + 3PH)"].sum()),
                            "Amount (Rs.)": slab_df["Amount (Rs.)"].sum()}])], ignore_index=True)
                        slab_df["From"] = slab_df["From"].astype(str)
                        slab_df["Rate (Rs.)"] = slab_df["Rate (Rs.)"].astype(str)
                        render_scroll_table(slab_df)
                    _tot_inc = billing["tier_incentive_combined"]
                    _avg_inc = (_tot_inc / (m_1ph + m_3ph)) if (m_1ph + m_3ph) else 0.0
                    st.caption(f"Incentive Rs. {_tot_inc:,.0f} on {m_1ph + m_3ph:,} installs (average Rs. {_avg_inc:,.2f}). "
                               "Each day's installs earn the slab rate for where they fall in the month's running "
                               "count, so installs later in the month earn more.")
                    comp = pd.DataFrame([
                        {"Type": _lbl, "Installs": _n, "Base (Rs.)": round(_b["base_cost"]),
                         "Tier Incentive (Rs.)": round(_b["tier_incentive"]),
                         "Survey (Rs.)": round(_b["flat_addon"]), "Total (Rs.)": round(_b["total_cost"])}
                        for _lbl, _n, _b in (("1PH", m_1ph, billing), ("3PH", m_3ph, billing3))])
                    comp = pd.concat([comp, pd.DataFrame([{
                        "Type": "TOTAL", **{c: int(comp[c].sum()) for c in comp.columns if c != "Type"}}])],
                        ignore_index=True)
                    render_scroll_table(comp)

            sub_hdr("pin", f"{ov_name}, By Site")
            if this_month.empty:
                st.info("No installs recorded this month yet." if ov_current else "No installs recorded in this month.")
            else:
                mk = month_key(ov_day)
                by_cost = {_loc_key(x["site"]): x for x in cost_model["sites"]} if not SUPERVISOR_MODE else {}
                # One name per location, exactly as the billing and cost model
                # name it (Admin Locations, then Store-tab mappings). Grouping
                # by the raw MI spelling ("R.R.NAGAR") missed a site mapped to
                # another name, showing it at Rs. 0 and leaving it out of TOTAL.
                _lm = this_month[["location", "qty_1ph", "qty_3ph"]].copy()
                _lm["location"] = _lm["location"].astype(str).str.strip().replace("", "Unspecified")
                _lcanon = _canonical_locations(_lm["location"])
                _lm["location"] = _lm["location"].map(lambda v: _lcanon.get(_loc_key(v), v))
                for _qc in ("qty_1ph", "qty_3ph"):
                    _lm[_qc] = pd.to_numeric(_lm[_qc], errors="coerce").fillna(0)
                loc_month = _lm.groupby("location")[["qty_1ph", "qty_3ph"]].sum().reset_index()
                site_rows = []
                for _, r in loc_month.iterrows():
                    site, n1, n3 = str(r["location"]), int(r["qty_1ph"]), int(r["qty_3ph"])
                    c = by_cost.get(_loc_key(site), {})
                    site_rows.append({
                        "Site": site, "1PH": n1, "3PH": n3, "Total": n1 + n3,
                        "Check Meters": int(m_cm_site.get(site, 0)),
                        # Billing by install date (incentive for the slab each
                        # day's installs reached) — adds up to the table above.
                        "Billing (Rs.)": round(c.get("bill", 0.0)),
                        "Cost / Install": fmt_rs(c.get("cpi"), 2),
                    })
                site_df = pd.DataFrame(site_rows).sort_values("Total", ascending=False)
                total_row = {"Site": "TOTAL", "1PH": int(site_df["1PH"].sum()), "3PH": int(site_df["3PH"].sum()),
                             "Total": int(site_df["Total"].sum()), "Check Meters": int(site_df["Check Meters"].sum()),
                             "Billing (Rs.)": int(site_df["Billing (Rs.)"].sum()),
                             "Cost / Install": fmt_rs(month_cost["total_per_install"], 2) if not SUPERVISOR_MODE else ""}
                if SUPERVISOR_MODE:
                    total_row = {k: v for k, v in total_row.items() if k not in ("Billing (Rs.)", "Cost / Install")}
                    site_df = site_df.drop(columns=["Billing (Rs.)", "Cost / Install"])
                # Chart: installs vs target per site (and per supervisor with a target).
                _bl = _chart_df_bullet(list(zip(site_df["Site"], site_df["Total"])), mk, ov_day,
                                       not ov_current, target_for_month(mk),
                                       target_of=lambda _s: site_target_for(_s, mk))
                _sup_rows = []
                for _sr in supervisor_records():
                    if SUPERVISOR_MODE and _sr["id"] != st.session_state.get("_sup_id"):
                        continue
                    _st = supervisor_target_for(_sr["id"], mk)
                    if not _st:
                        continue
                    _keys = {_loc_key(x) for x in _sr["locations"]}
                    _sup_rows.append((_sr["name"] or _sr["id"], int(site_df.loc[
                        site_df["Site"].map(_loc_key).isin(_keys), "Total"].sum()), _st))
                # One chart at a time: Sites, or Supervisors (when any has a target).
                _bview = "Sites"
                if _sup_rows:
                    _bview = st.segmented_control("Show", ["Sites", "Supervisors"], default="Sites",
                                                  key="bullet_view", label_visibility="collapsed") or "Sites"
                if _bview == "Supervisors":
                    _sup_t = {n_: t_ for n_, _, t_ in _sup_rows}
                    _bs = _chart_df_bullet([(n_, i_) for n_, i_, _ in _sup_rows], mk, ov_day, not ov_current,
                                           0, target_of=lambda _n: _sup_t.get(_n))
                    show_chart(chart_bullet(_bs), key="ch_bullet_sup")
                else:
                    show_chart(chart_bullet(_bl), key="ch_bullet_site")
                site_df = pd.concat([site_df, pd.DataFrame([total_row])], ignore_index=True)
                # Compact: the 1PH / 3PH / check-meter split is in Money → Costs → By Site.
                site_df = site_df.drop(columns=["1PH", "3PH", "Check Meters"], errors="ignore")
                render_scroll_table(site_df)
                download_image_button(site_df, "This_Month_By_Site.png", key="dl_img_loc_month",
                                      title=f"By Site — {month_label(mk)}")

        st.divider()
        sec_hdr("box", "Live Inventory Stock")

        _stock = stock_summary()
        total_in_1ph, total_in_3ph = _stock["1 PH"]["received"], _stock["3 PH"]["received"]
        pending_1ph, pending_3ph = _stock["1 PH"]["pending"], _stock["3 PH"]["pending"]

        render_stat_tiles([
            ("bolt",  f"{int(total_in_1ph):,}", "Recv", "1PH", "normal"),
            ("bolt",  f"{int(total_in_3ph):,}", "Recv", "3PH", "normal"),
            ("alert" if pending_1ph < 0 else "bolt", f"{pending_1ph:,}", "Pend", "1PH",
             "danger" if pending_1ph < 0 else "normal"),
            ("alert" if pending_3ph < 0 else "bolt", f"{pending_3ph:,}", "Pend", "3PH",
             "danger" if pending_3ph < 0 else "normal"),
        ])
        # Available stock at each site only (received − installed − returned
        # ± transfers). The full Received/Installed/Returned split lives in Store.
        _dash_avail = site_available_stock(stock_by_location())
        if not _dash_avail.empty:
            with st.expander(f"Available stock by site — {len(_dash_avail)} site(s)"):
                render_scroll_table(_dash_avail)
        if pending_1ph < 0 or pending_3ph < 0:
            deficits = [t for t, v in (("1PH", pending_1ph), ("3PH", pending_3ph)) if v < 0]
            st.markdown(f'<div class="danger-box">More {" and ".join(deficits)} meters installed than received — check Inventory entries.</div>', unsafe_allow_html=True)

        # ── Installation summary ─────────────────────────────────────────────────
        st.divider()
        sec_hdr("plug", "Installation Summary")

        if df_inst.empty or not has_col(df_inst, "date", "tech_name", "location", "qty_1ph", "qty_3ph"):
            st.info("No installation data yet. Upload on the Analytics tab or add entries in the Installs tab.")
        else:
            f1, f2 = st.columns(2)
            with f1:
                date_range = st.date_input("Date Range", [today_ist(), today_ist()])
            with f2:
                meter_filter = st.multiselect("Meter Type", ["1 PH", "3 PH"], default=["1 PH", "3 PH"])

            d_start, d_end = date_range_bounds(date_range)
            if d_start is None:          # picker cleared: show today
                d_start = d_end = today_ist()

            show_1ph, show_3ph = "1 PH" in meter_filter, "3 PH" in meter_filter

            # Work out what was actually installed in the chosen dates FIRST, so
            # the Location and Technician lists only offer people and places with
            # installs in that range. Previously both lists came from all data
            # ever recorded, so long-idle installers still appeared.
            in_range = df_inst.copy()
            in_range["_date"] = pd.to_datetime(in_range["date"], errors="coerce").dt.date
            in_range = in_range[(in_range["_date"] >= d_start) & (in_range["_date"] <= d_end)]
            in_range["qty_1ph"] = safe_numeric_col(in_range, "qty_1ph")
            in_range["qty_3ph"] = safe_numeric_col(in_range, "qty_3ph")
            # "Did installs" respects the meter-type filter too: with only 3PH
            # selected, someone who fitted only 1PH meters did no relevant work.
            in_range["_qty"] = (in_range["qty_1ph"] if show_1ph else 0) + (in_range["qty_3ph"] if show_3ph else 0)
            active = in_range[in_range["_qty"] > 0]

            loc_list = sorted([l for l in active["location"].astype(str).unique() if l.strip()])

            f3, f4 = st.columns(2)
            with f3:
                loc_filter = st.multiselect("Locations", loc_list, default=loc_list)
            # Technicians narrow to the chosen locations as well, so nobody is
            # listed who didn't install in the places being looked at.
            active_scoped = active[active["location"].isin(loc_filter)] if loc_filter else active
            tech_list = sorted([t for t in active_scoped["tech_name"].astype(str).unique() if t.strip()])
            with f4:
                tech_filter = st.multiselect("Technicians", tech_list, default=tech_list)

            # No message when the chosen dates hold nothing: the filters and totals
            # already read zero, and today is empty every morning until the day's
            # file is uploaded.

            filtered = in_range
            if loc_filter:
                filtered = filtered[filtered["location"].isin(loc_filter)]
            if tech_filter:
                filtered = filtered[filtered["tech_name"].isin(tech_filter)]
            sum_1ph = int(filtered["qty_1ph"].sum()) if show_1ph else 0
            sum_3ph = int(filtered["qty_3ph"].sum()) if show_3ph else 0

            m1, m2, m3 = st.columns(3)
            m1.metric("Filtered 1PH", sum_1ph)
            m2.metric("Filtered 3PH", sum_3ph)
            m3.metric("Grand Total", sum_1ph + sum_3ph)

            if not filtered.empty:
                group_df = filtered.groupby(["tech_name", "location"])[["qty_1ph", "qty_3ph"]].sum().reset_index()
                group_df["Total"] = group_df["qty_1ph"] + group_df["qty_3ph"]
                # Same rule as the filters: no card for a technician/location with
                # nothing installed in these dates.
                group_df = group_df[group_df["Total"] > 0]
                group_df.columns = ["Technician", "Location", "1PH", "3PH", "Total"]
                # Counts are whole meters — the upstream to_numeric leaves them as
                # floats, which renders as "12.0".
                for _qc in ["1PH", "3PH", "Total"]:
                    group_df[_qc] = group_df[_qc].astype(int)
                group_df = group_df.sort_values("Total", ascending=False)
                with st.expander(f"Technician breakdown — {len(group_df)} technician(s)"):
                    render_scroll_table(group_df)
                    download_image_button(
                        group_df, "Technician_Breakdown.png", key="dl_img_group_df",
                        color_grid=build_single_col_color_grid(group_df, "Total", lambda v: tier_colors(v, INSTALLER_TOTAL_RED_MAX, INSTALLER_TOTAL_YELLOW_MIN, INSTALLER_TOTAL_YELLOW_MAX)),
                        title="Technician Breakdown",
                    )

                sec_hdr("download", "Export & Share")
                export_df = group_df.copy()
                export_df.loc[len(export_df)] = ["---", "---", "---", "---", "---"]
                export_df.loc[len(export_df)] = ["GRAND TOTAL", "", sum_1ph, sum_3ph, sum_1ph + sum_3ph]
                export_df.loc[len(export_df)] = ["PENDING STOCK", "", pending_1ph, pending_3ph, ""]

                csv_data = export_df.to_csv(index=False).encode("utf-8")
                download_button("📥 Download CSV Report", data=csv_data, file_name="Installation_Summary.csv", mime="text/csv", width="stretch", on_click="ignore")

                date_str = f"{d_start} to {d_end}" if d_start != d_end else str(d_start)
                wa_loc_df = filtered.groupby("location")[["qty_1ph", "qty_3ph"]].sum().reset_index()

                wa_lines = ["DPR- Touchlight Infra", f"Date: {date_str}\n"]
                for _, row in wa_loc_df.iterrows():
                    wa_lines.append(f"{row['location']}:")
                    wa_lines.append(f"1PH: {int(row['qty_1ph']) if show_1ph else 0}, 3PH: {int(row['qty_3ph']) if show_3ph else 0}\n")

                wa_lines.append(f"Total 1PH: {sum_1ph} | Total 3PH: {sum_3ph} | Grand Total: {sum_1ph + sum_3ph}")
                wa_lines.append(f"Pending Stock: 1PH: {pending_1ph} | 3PH: {pending_3ph}")

                wa_text = "\n".join(wa_lines)
                wa_url = f"https://wa.me/?text={urllib.parse.quote(wa_text)}"
                st.markdown(f'<a href="{wa_url}" target="_blank" class="wa-btn">💬 Send to WhatsApp</a>', unsafe_allow_html=True)

        st.divider()
        sec_hdr("file", "Customer Report")

        rf1, rf2 = st.columns(2)
        with rf1:
            report_date_range = st.date_input("Date Range", [today_ist() - timedelta(days=6), today_ist()], key="report_date_range")
        with rf2:
            report_meter_type = st.selectbox("Meter Type", ["All", "1 PH", "3 PH"], key="report_meter_type")

        df_log_for_report = get_data("UploadedInstallLog")

        # Two levels: Section = the named Location (e.g. CHITTINAGAR); Section Code
        # = the 2-digit code from the SNO, several of which sit under one Location.
        all_locations = (
            sorted([l for l in df_log_for_report["location"].astype(str).str.strip().unique() if l and l != "Unspecified"])
            if not df_log_for_report.empty and "location" in df_log_for_report.columns else []
        )
        rf3, rf4 = st.columns(2)
        with rf3:
            report_locations = st.multiselect("Section (all if none picked)", all_locations, key="report_locations")

        # Codes offered are limited to the chosen Sections, so you can't pick a
        # combination that returns nothing.
        scoped = df_log_for_report
        if report_locations and not scoped.empty and "location" in scoped.columns:
            scoped = scoped[scoped["location"].astype(str).str.strip().isin(report_locations)]
        all_section_codes = sorted(section_codes(scoped["sno"]).unique()) if not scoped.empty and "sno" in scoped.columns else []
        with rf4:
            report_sections = st.multiselect("Section Code (all if none picked)", all_section_codes, key="report_sections")

        if not df_log_for_report.empty and "sno" in df_log_for_report.columns:
            codes = section_codes(df_log_for_report["sno"])
            _blank = df_log_for_report["sno"].map(_is_blank)
            _unread = (codes == "Unclassified") & ~_blank
            if _blank.any():
                # No Consumer No on the record at all — not an unreadable one.
                # Say where they came from, which is what points to the cause.
                _b = df_log_for_report[_blank]
                _dates = sorted(set(_b["date"].astype(str))) if "date" in _b.columns else []
                _src = (_b["source"].replace("", "not recorded").value_counts().to_dict()
                        if "source" in _b.columns else {})
                _who = _b["installer_id"].value_counts().head(3).to_dict() if "installer_id" in _b.columns else {}
                _araw = get_data("AnalyticsRaw")
                _fillable = 0
                if not _araw.empty and has_col(_araw, "key", "sno"):
                    _have = set(_araw.loc[~_araw["sno"].map(_is_blank), "key"])
                    _fillable = int(_b["key"].isin(_have).sum()) if "key" in _b.columns else 0
                st.markdown(
                    f'<div class="warn-box">{int(_blank.sum()):,} install(s) in the log have <b>no Consumer No</b>, '
                    f'so they get no section code in this report. '
                    + (f'Dates: {", ".join(_dates) if len(_dates) <= 5 else f"{len(_dates)} dates, {_dates[0]} to {_dates[-1]}"}. ' if _dates else '')
                    + (f'Saved by: {", ".join(f"{k} ({v})" for k, v in _src.items())}. ' if _src else '')
                    + (f'Installers: {", ".join(f"{k} ({v})" for k, v in _who.items())}.' if _who else '')
                    + '</div>', unsafe_allow_html=True)
                if _fillable and not SUPERVISOR_MODE and st.button(f"Fill {_fillable:,} Consumer No(s) from Analytics", width="stretch",
                                           key="fill_sno_from_analytics"):
                    _n = fill_log_details_from_analytics()
                    if _n:
                        st.success(f"✅ Completed {_n:,} install record(s) from Analytics — install counts unchanged.")
                        st.rerun()
                    st.info("Nothing to fill — Analytics has no Consumer No for these installs.")
                st.caption(("The rest " if _fillable else "These ") + "can be completed by uploading the full MDMS file "
                           "for those dates in Admin → Master MDMS upload: installs already recorded are not counted again, "
                           "their missing details are filled in.")
            if _unread.any():
                sample = df_log_for_report.loc[_unread, "sno"].astype(str).head(3).tolist()
                st.warning(f"⚠️ {int(_unread.sum())} record(s) have an unreadable Consumer No and can't be assigned a section code. Examples: {', '.join(repr(s) for s in sample)}")

        if st.button("Generate Report", type="primary", width="stretch", key="generate_weekly_report_btn"):
            rd_start, rd_end = date_range_bounds(report_date_range)
            if rd_start is None:
                rd_start = rd_end = today_ist()
            with st.spinner("Generating report..."):
                pdf_bytes, err = build_weekly_report_pdf(
                    rd_start, rd_end,
                    section_filter=report_sections or None,
                    meter_type_filter=report_meter_type,
                    location_filter=report_locations or None,
                )
            if err:
                st.error(f"❌ {err}")
            else:
                st.session_state["weekly_report_pdf"] = pdf_bytes
                st.session_state["weekly_report_name"] = f"Weekly_Report_{rd_start}_to_{rd_end}.pdf"
                st.success("✅ Report ready below.")

        if "weekly_report_pdf" in st.session_state:
            download_button("Download Report (PDF)", data=st.session_state["weekly_report_pdf"],
                                file_name=st.session_state["weekly_report_name"], mime="application/pdf",
                                width="stretch", key="download_weekly_report", on_click="ignore")

        # ── Meter Entry Export (Excel for MeterUploader) — admin and supervisors
        st.divider()
        render_meter_entry_section()

# ═══════════════════════════════════════════════════════════════════════════════
#  ANALYTICS  (fully independent of Installations/Inventory/Technicians —
#  purely for live installer-performance tracking on the phone while traveling)
# ═══════════════════════════════════════════════════════════════════════════════
# Auto-refresh is set in Admin (Settings sheet) and runs only while the
# Analytics tab is open on some phone or PC:
#   analytics_refresh_on / analytics_refresh_min — reload the install sheets.
# (Installs no longer need a timed Update Installs: they are recorded as soon
# as they reach Analytics — see sync_analytics_to_log.)
ANALYTICS_REFRESH_ON = _truthy(get_setting("analytics_refresh_on", "1"))
ANALYTICS_REFRESH_MIN = max(1, int(get_setting("analytics_refresh_min", 3)))
TIMER_TICK_SEC = 60       # how often the timer checks whether a refresh is due


@st.fragment(run_every=TIMER_TICK_SEC)
def _analytics_timers():
    """Keeps the Analytics tab current while it is open. Uploads from the PC
    auto-loader go straight to Google Sheets, so this page can't know about
    them: on the Admin interval it drops the cached copies of the install
    sheets and redraws. The redraw also records any new installs (the tab's
    catch-up sync). A tick with nothing due draws nothing and costs nothing."""
    ss, now_ = st.session_state, time.time()
    # The fragment also runs as part of every normal page run; the first one
    # starts the clock.
    if "_analytics_ar_at" not in ss:
        ss["_analytics_ar_at"] = now_
        return
    if now_ - ss["_analytics_ar_at"] < ANALYTICS_REFRESH_MIN * 60 - 10:
        return
    ss["_analytics_ar_at"] = now_
    for _ws in ("AnalyticsRaw", "Installations", "UploadedInstallLog"):
        _bump_sheet_version(_ws)
    st.rerun()


def process_analytics_upload(analytics_file) -> dict:
    """Parses and merges an uploaded Analytics file into AnalyticsRaw. Returns
    {'ok': bool, 'wrote': bool} — 'ok' is False only if the file couldn't be
    read/parsed at all (drives whether the manual retry button gets
    highlighted); 'wrote' is True only if AnalyticsRaw was actually updated
    (drives whether to rerun and refresh the tables below)."""
    try:
        # Rewind first — the same upload object may already have been read once
        # this run (auto-process, then a manual retry), and a consumed stream
        # would fail to open the second time.
        try:
            analytics_file.seek(0)
        except Exception:
            pass
        ws = load_first_data_sheet(analytics_file)
    except Exception as e:
        st.error(f"❌ Could not open the file: {e}")
        return {"ok": False, "wrote": False}

    header_row, col_map = find_header_row(ws, ANALYTICS_REQUIRED_HEADERS)
    if header_row is None:
        st.error("❌ Could not find 'Installation Date', 'Installation Time' and 'Installer LoginID' columns in this file.")
        return {"ok": False, "wrote": False}

    optional_map = find_optional_cols(ws, header_row, ["Section", "New Meter Type"] + list(DETAIL_FIELD_HEADERS.values()))
    parsed_records, skipped_non_tl = parse_install_rows(ws, header_row, col_map, optional_map, blank_location="")
    for rec in parsed_records:
        rec["hour"] = rec["time"].split(":")[0]

    # New/unrecognized Installer LoginIDs — flagged immediately so the
    # supervisor can add them in Admin without waiting to push to Installs.
    unknown_logins = sorted({rec["installer_id"] for rec in parsed_records if rec["installer_id"].lower() not in tech_login_lookup})
    if unknown_logins:
        st.warning(f"⚠️ New/unrecognized Installer LoginID(s) found: {', '.join(unknown_logins)}. Add a technician with this Login ID in Admin \u2192 Technicians so their name maps correctly.")

    if not parsed_records:
        st.warning("⚠️ No valid TL_ installer rows with a date and time were found in this file.")
        return {"ok": True, "wrote": False}

    araw_detail_cols = ["location", "meter_type", "sno", "old_meter_no", "new_meter_no", "lat", "long", "change_slip", "check_meter",
                        "sc_no", "final_kwh", "po_no", "po_date"]
    df_araw_existing = get_data_fresh("AnalyticsRaw")
    if df_araw_existing.empty:
        df_araw_existing = pd.DataFrame(columns=["key", "date", "time", "installer_id", "hour"] + araw_detail_cols)
    for col in araw_detail_cols:
        if col not in df_araw_existing.columns:
            df_araw_existing[col] = ""

    existing_keys = set(df_araw_existing["key"].values) if "key" in df_araw_existing.columns else set()
    key_to_idx = {k: i for i, k in zip(df_araw_existing.index, df_araw_existing["key"].values)} if "key" in df_araw_existing.columns else {}
    # The same consumer on the same day is one install, whatever time MDMS
    # shows for it now — MDMS can change an install's time between downloads.
    _sno_day = set(zip(df_araw_existing["date"].astype(str), _araw_sno(df_araw_existing))) \
        if "date" in df_araw_existing.columns else set()

    new_rows = []
    dup_count = 0
    backfilled_count = 0
    moved_count = 0
    for rec in parsed_records:
        key = install_key(rec)
        _rs = str(rec.get("sno") or "").strip()
        if key not in existing_keys and _rs and (rec["date"], _rs) in _sno_day:
            moved_count += 1
            continue
        if _rs:
            _sno_day.add((rec["date"], _rs))
        if key in existing_keys:
            idx = key_to_idx[key]
            # Re-uploading an already-recorded row never adds a new install —
            # but if this record is missing any detail field and the new
            # upload has it, fill it in instead of just skipping.
            filled_something = False
            for col in araw_detail_cols:
                new_val = rec.get(col)
                if new_val in (None, ""):
                    continue
                existing_val = str(df_araw_existing.at[idx, col]).strip()
                if not existing_val:
                    df_araw_existing.at[idx, col] = str(new_val)
                    filled_something = True
            if filled_something:
                backfilled_count += 1
            else:
                dup_count += 1
            continue
        existing_keys.add(key)
        new_row = {"key": key, "date": rec["date"], "time": rec["time"], "installer_id": rec["installer_id"], "hour": rec["hour"]}
        for col in araw_detail_cols:
            new_row[col] = rec.get(col, "")
        new_rows.append(new_row)

    if not new_rows and not backfilled_count:
        if moved_count:
            st.info(f"No new installs. {moved_count} install(s) in this file are already saved under a "
                    f"different time (same Consumer No, same day), so they were not added again.")
            return {"ok": True, "wrote": False}
        st.error("❌ All records in this file are already in Analytics (duplicate date/time/installer) with no missing details to fill in. Nothing to update.")
        return {"ok": True, "wrote": False}

    merged = pd.concat([df_araw_existing, pd.DataFrame(new_rows)], ignore_index=True) if new_rows else df_araw_existing
    saved = (append_rows("AnalyticsRaw", new_rows, list(merged.columns)) or safe_update("AnalyticsRaw", merged)) \
        if (new_rows and not backfilled_count) else safe_update("AnalyticsRaw", merged)
    if saved:
        msg = f"✅ Added {len(new_rows)} new record(s) to Analytics."
        if backfilled_count:
            msg += f" Filled in missing details for {backfilled_count} existing record(s)."
        if dup_count:
            msg += f" Skipped {dup_count} already-complete duplicate(s)."
        if moved_count:
            msg += (f" Skipped {moved_count} install(s) already saved under a different time "
                    f"(same Consumer No, same day).")
        if skipped_non_tl:
            msg += f" Ignored {skipped_non_tl} non-TL_ installer row(s)."
        st.success(msg)
        # New installs go straight on to the install log (duplicates held).
        sync_analytics_to_log()
        return {"ok": True, "wrote": True}
    return {"ok": False, "wrote": False}


SLOW_PROCESS_SECONDS = 5   # slower than this, the tab suggests tapping GO


def run_analytics_upload(analytics_file, file_fp: str):
    """Process an Analytics file and note how it went, for the GO prompt.
    Reruns the page when it wrote anything, so the tables below catch up."""
    t0 = time.time()
    with st.spinner("📊 Processing and adding to Analytics..."):
        result = process_analytics_upload(analytics_file)
    st.session_state["analytics_last_fp"] = file_fp
    st.session_state["analytics_last_ok"] = result["ok"]
    st.session_state["analytics_last_slow"] = (time.time() - t0) > SLOW_PROCESS_SECONDS
    if result["wrote"]:
        st.rerun()


with tab_analytics:
    if tab_analytics.open:   # only the open tab runs (tabs are created with on_change="rerun")
        if SUPERVISOR_MODE:
            tab_action_bar("analytics")
        else:
            # One row, even on a phone: ↻ · upload · GO.
            st.markdown("""<style>
                .st-key-analytics_uploader [data-testid="stFileUploaderDropzone"] {
                    padding: 2px 6px; min-height: 0; height: 42px; align-items: center; justify-content: flex-start; }
                .st-key-analytics_uploader [data-testid="stFileUploaderDropzone"] button {
                    min-height: 34px; padding: 0 12px; }
                .st-key-analytics_uploader [data-testid="stFileUploaderDropzoneInstructions"] { display: none; }
                .st-key-analytics_uploader section { padding: 0; }
            </style>""", unsafe_allow_html=True)
            with st.container(key="row_an_top"):
                rf_col, up_col, go_col = st.columns([1, 4.2, 1.3], vertical_alignment="top")
            with rf_col:
                refresh_button("analytics", label="↻")
        if ANALYTICS_REFRESH_ON:     # interval is set in Admin
            _analytics_timers()
        else:
            st.session_state.pop("_analytics_ar_at", None)

        if not SUPERVISOR_MODE:   # uploads (and recording installs) are admin-only
            with up_col:
                analytics_file = st.file_uploader(
                    "MDM export (.xlsx)", type=["xlsx"], key="analytics_uploader",
                    label_visibility="collapsed", help="Upload progress file (MDM export)",
                )
            with go_col:
                # GO re-runs "Add & Process" on demand. New files still process
                # automatically on upload; GO is for a retry or a forced re-run.
                go_clicked = st.button("GO", type="primary", width="stretch",
                                       key="analytics_go", disabled=analytics_file is None,
                                       help="Add & process this file")

            if analytics_file is not None:
                # Hash the actual bytes rather than name+size: the MDM export keeps the
                # same filename every day, and two different days' files can coincide
                # on size — which would make a genuinely new upload look "already
                # processed" and silently skip it.
                _fp_bytes = analytics_file.getvalue()
                file_fp = hashlib.sha256(_fp_bytes).hexdigest()[:16]
                analytics_file.seek(0)

                if st.session_state.get("analytics_last_fp") != file_fp:
                    run_analytics_upload(analytics_file, file_fp)

                last_ok = st.session_state.get("analytics_last_ok", True)
                last_slow = st.session_state.get("analytics_last_slow", False)
                needs_attention = (not last_ok) or last_slow

                if needs_attention:
                    st.warning(("⚠️ Automatic processing failed — tap GO to retry." if not last_ok
                                else "⏳ Processing took a while — tap GO if the figures below don't look up to date."))

                if go_clicked:
                    run_analytics_upload(analytics_file, file_fp)

            # ── Retry a save that failed — ONLY in the copy of the app that did the
            # upload. A copy that is just viewing (a phone with Analytics open, the
            # auto-refresh) never records installs by itself: when it did, it
            # raced the PC auto-loader recording the same new installs, and both
            # saved them — the same install twice in the install log. Retried at
            # most once a minute, so a failing save can't hammer Google Sheets.
            if (st.session_state.get("_sync_retry")
                    and time.time() - st.session_state.get("_sync_at", 0) > SYNC_RETRY_SEC):
                if sync_analytics_to_log()["added"] > 0:
                    st.rerun()

        # Each install counted once: copies of the same consumer on the same
        # day (saved again under a new time) are left out.
        df_araw = analytics_counted(get_data("AnalyticsRaw"))

        if df_araw.empty or not has_col(df_araw, "date", "time", "installer_id", "hour"):
            st.info("No analytics data yet — upload a progress file above to get started.")
        else:
            avail_dates = sorted(df_araw["date"].unique(), reverse=True)

            # -- Filters: date and site always in view; supervisor and the
            # forecast's end time under "More" (one row, even on a phone).
            with st.container(key="row_an_filt"):
                fc1, fc2, fc3 = st.columns([1.2, 1.65, 1.05], vertical_alignment="top")
            with fc1:
                sel_date = st.selectbox("Viewing date", avail_dates, index=0, label_visibility="collapsed",
                                        format_func=lambda d: pd.to_datetime(d).strftime("%d %b"))
            day_df = df_araw[df_araw["date"] == sel_date].copy()
            day_df["hour_int"] = pd.to_numeric(day_df["hour"], errors="coerce")
            day_df["supervisor"] = day_df["installer_id"].apply(supervisor_of)
            # Site = the Section on each uploaded record, so a technician helping
            # another site is counted where the work was actually done.
            day_df["site"] = (day_df["location"].astype(str).str.strip().replace("", "Unspecified")
                              if "location" in day_df.columns else "Unspecified")
            day_df["phase"] = (meter_phases(day_df["meter_type"])
                               if "meter_type" in day_df.columns else "")

            # Unscoped copy for the Installs push, taken BEFORE any filter: the
            # site and supervisor filters are VIEW choices and must never decide
            # which installs get recorded.
            day_df_all = day_df.copy()

            sites_today = sorted(day_df["site"].unique())
            with fc2:
                sel_site = st.selectbox("Site", ["All sites"] + sites_today, key="analytics_site",
                                        label_visibility="collapsed")
            if sel_site != "All sites":
                day_df = day_df[day_df["site"] == sel_site]

            sups_today = sorted(day_df["supervisor"].unique())
            # A supervisor sees their own team: the installers assigned to
            # their ID (Admin → Technicians). Admin can pick any.
            _my_sup = current_user_name() if SUPERVISOR_MODE else None
            _sup_opts = ([_my_sup] if _my_sup in sups_today else []) if SUPERVISOR_MODE \
                else ["All supervisors"] + sups_today
            with fc3:
                _more = st.popover("More", width="stretch")
            with _more:
                # Keyed on the site: the list changes with it, and a supervisor
                # chosen for one site may not exist in another.
                if SUPERVISOR_MODE and not _sup_opts:
                    # No installs by their own team that day: show their sites.
                    sel_supervisor = "All supervisors"
                    st.selectbox("Supervisor", ["All teams at your sites"], disabled=True,
                                 key=f"analytics_supervisor_none_{sel_site}")
                else:
                    sel_supervisor = st.selectbox("Supervisor", _sup_opts, key=f"analytics_supervisor_{sel_site}",
                                                  disabled=SUPERVISOR_MODE)
                day_end_choice = st.selectbox(
                    "Assume work continues until", ["17:00", "18:00", "19:00", "20:00", "21:00"],
                    index=1, key="forecast_day_end",
                    help="Used only for the forecast. If installs are still coming in past this time, "
                         "the forecast extends automatically.")
            if sel_supervisor != "All supervisors":
                day_df = day_df[day_df["supervisor"] == sel_supervisor]
                if not SUPERVISOR_MODE:
                    st.caption(f"Supervisor: {sel_supervisor}")

            # (No empty-guard needed: sups_today is derived from day_df itself, so
            # selecting any listed supervisor always leaves at least one record.)
            installers = sorted(day_df["installer_id"].unique())
            if not SUPERVISOR_MODE and UNASSIGNED_SUPERVISOR in sups_today and sel_supervisor == "All supervisors":
                unassigned_ids = sorted(day_df.loc[day_df["supervisor"] == UNASSIGNED_SUPERVISOR, "installer_id"].unique())
                st.caption(f"⚠️ Not mapped to a supervisor: {', '.join(unassigned_ids)} — set their Supervisor in Admin → Technicians.")

            forecast_total, rate_per_hour, effective_end = (
                forecast_total_installs(day_df, installers, f"{day_end_choice}:00")
                if installers else (None, 0.0, f"{day_end_choice}:00")
            )
            # -- Today at a glance: four small tiles in one row ------------------
            render_glance_tiles([
                ("Installs", len(day_df), True),
                ("Installers", len(installers), False),
                ("Avg", round(len(day_df) / len(installers), 1) if installers else 0, False),
                ("Forecast", forecast_total if forecast_total is not None else "—", forecast_total is not None,
                 f"@{rate_per_hour:.0f}/hr" if forecast_total is not None and rate_per_hour else ""),
            ])

            # -- Hourly table --------------------------------------------------
            # One header for every Analytics image export — the same figures as the
            # glance cards above, including the forecast — so all shared images
            # carry an identical, self-explanatory header.
            _scope_bits = [("All sites" if sel_site == "All sites" else f"Site: {sel_site}")]
            if sel_supervisor != "All supervisors":
                _scope_bits.append(f"Supervisor: {sel_supervisor}")
            _scope_txt = "   |   ".join(_scope_bits)
            analytics_img_meta = (
                f"{_scope_txt}   |   Last install: {str(max(day_df['time']))[:5]}\n"
                f"Total: {len(day_df)}   |   Active Installers: {len(installers)}   |   "
                f"Avg/Installer: {round(len(day_df) / len(installers), 1) if installers else 0}   |   "
                f"Forecast by {effective_end[:5]}: {forecast_total if forecast_total is not None else 'N/A'}"
            )

            sec_hdr("clock", "Installer-Wise Hourly Count")
            if day_df["hour_int"].notna().any():
                hr_min = int(day_df["hour_int"].min())
                hr_max = int(day_df["hour_int"].max())
            else:
                hr_min, hr_max = 8, 18

            hour_cols = list(range(hr_min, hr_max + 1))

            def _hour_row(label, sub):
                row = {"Installer": label}
                for h in hour_cols:
                    row[f"{h}-{h+1}"] = int((sub["hour_int"] == h).sum())
                row["Total"] = len(sub)
                return row

            hour_col_labels = [f"{h}-{h+1}" for h in hour_cols]

            def _build_hourly_df(scope_df):
                """Per-installer rows for a scope, plus its own TOTAL row."""
                rows = [
                    _hour_row(inst, scope_df[scope_df["installer_id"] == inst])
                    for inst in scope_df.groupby("installer_id").size().sort_values(ascending=False).index
                ]
                hdf = pd.DataFrame(rows)
                tot = {"Installer": "TOTAL"}
                for h in hour_cols:
                    tot[f"{h}-{h+1}"] = int(hdf[f"{h}-{h+1}"].sum())
                tot["Total"] = int(hdf["Total"].sum())
                return pd.concat([hdf, pd.DataFrame([tot])], ignore_index=True)


            def _render_hourly_block(scope_df, scope_label, key_suffix):
                """One heading + table + download button for a given scope. Each
            supervisor gets their own self-contained block so the image can be
            shared with just that team, without other teams' numbers in it."""
                hdf = _build_hourly_df(scope_df)
                grid = build_hourly_color_grid(hdf, hour_col_labels)
                # Plain scrolling table, not st.dataframe: on a phone a sideways
                # swipe over st.dataframe's header drags the columns around.
                render_scroll_table(hdf, grid)

                n_inst = scope_df["installer_id"].nunique()
                # Same glance figures as the on-screen header, including the
                # forecast, computed for THIS scope (a supervisor's own team when
                # split) so each shared image is self-contained.
                scope_fc, _, scope_end = forecast_total_installs(
                    scope_df, sorted(scope_df["installer_id"].unique()), f"{day_end_choice}:00")
                glance = (
                    f"Total: {len(scope_df)}   |   Active Installers: {n_inst}   |   "
                    f"Avg/Installer: {round(len(scope_df) / n_inst, 1) if n_inst else 0}   |   "
                    f"Forecast by {scope_end[:5]}: {scope_fc if scope_fc is not None else 'N/A'}"
                )
                scope_line = f"{scope_label}   |   " if scope_label else ""
                title = (f"Installer-Wise Hourly Count — {sel_date}\n"
                         f"{scope_line}Last install: {str(max(scope_df['time']))[:5]}\n{glance}")
                safe_label = (scope_label or "All").replace(" ", "_").replace(":", "")
                download_image_button(
                    hdf, f"Hourly_Count_{sel_date}_{safe_label}.png", key=f"dl_img_hourly_{key_suffix}",
                    color_grid=grid, title=title,
                )

            # One table for the scope chosen above (Site / Supervisor pickers).
            _render_hourly_block(day_df, _scope_txt, "single")

            # Then one per site (when the scope covers more than one), each with
            # its own image to share with that site's team.
            if has_col(day_df, "location"):
                _site_of = day_df["location"].astype(str).str.strip().replace("", "Unspecified")
                _sites_hr = _site_of.value_counts()
                if len(_sites_hr) > 1:
                    for _i, (_sn, _cnt) in enumerate(_sites_hr.items()):
                        _sdf = day_df[_site_of == _sn]
                        with st.expander(f"{_sn} — {_cnt:,} installs · {_sdf['installer_id'].nunique()} installer(s)"):
                            _render_hourly_block(_sdf, f"Site: {_sn}", f"site_{_i}")

            # -- Running total (after the tables) and install-log checks ---------
            sub_hdr("chart", "Running total")
            _run = _chart_df_running(day_df, forecast_total, effective_end) if installers else pd.DataFrame()
            if not _run.empty:
                show_chart(chart_running(_run, _chart_df_running_refs(len(installers), forecast_total)),
                           key="ch_running")
            if forecast_total is None:
                st.caption("Not enough data yet to project.")

            # -- Analytics vs the install log (what the calendar counts) ------
            # Analytics only knows what was uploaded here; an MDMS "Download"
            # holds just the latest 100 rows per site, so installs from earlier
            # in the day can reach the install log (via a full file uploaded in
            # Installs) without ever reaching Analytics. Say so, and offer to
            # copy them across, so both show the same day.
            _log = install_log_prepared()
            # Admin-only: a supervisor can't act on it, and it would mix in
            # the count of a whole-log repair.
            if not SUPERVISOR_MODE and not _log.empty and has_col(_log, "date", "key"):
                _log_day = _log[_log["date"].astype(str) == str(sel_date)]
                _a_keys = set(day_df_all["key"]) if "key" in day_df_all.columns else set()
                _l_keys = set(_log_day["key"])
                # The same install recorded twice (two copies of the app pushing
                # at once) — the calendar counts rows, so these inflate it.
                _dupkeys = int(_log_day["key"].duplicated().sum())
                _dup_all = int(_log["key"].duplicated().sum())
                _missing = _log_day[~_log_day["key"].isin(_a_keys)]
                _unpushed = len(_a_keys - _l_keys)
                # The same consumer recorded twice in the log (different times)
                # would be a real double count in installs and billing.
                _dups = 0
                if "sno" in _log_day.columns:
                    _sn = _log_day["sno"].astype(str).str.strip()
                    _sn = _sn[(_sn != "") & (_sn.str.lower() != "nan")]
                    _dups = int(_sn.duplicated().sum())
                if len(_missing) or _unpushed or _dups or _dupkeys or _dup_all:
                    _bits = [f"Install log (calendar): <b>{len(_log_day):,}</b> · Analytics: <b>{len(_a_keys):,}</b>."]
                    if _dupkeys:
                        _bits.append(f"<b>{_dupkeys:,} install(s) are recorded twice</b> in the install log for this day "
                                     "— the same date, time and installer saved again.")
                    if len(_missing):
                        _bits.append(f"{len(_missing):,} install(s) are in the install log but not in Analytics "
                                     "— usually earlier ones beyond the latest 100 rows an MDMS Download holds.")
                    if _unpushed:
                        _bits.append(f"{_unpushed:,} Analytics record(s) aren't in the install log yet "
                                     "— they are recorded automatically (or are waiting for review under Install Log).")
                    if _dups and _dups > _dupkeys:
                        _bits.append(f"<b>{_dups - _dupkeys} consumer number(s) appear twice</b> with different times "
                                     "— check them in Admin → Duplicate check.")
                    st.markdown('<div class="warn-box">' + " ".join(_bits) + '</div>', unsafe_allow_html=True)
                    if _dup_all:
                        st.caption(f"{_dup_all:,} duplicate record(s) in the install log — fix them in "
                                   "Admin → Data Maintenance → Duplicate check.")
                    if len(_missing) and st.button(f"Sync {len(_missing):,} install(s) from the install log into Analytics",
                                                   width="stretch", key=f"analytics_sync_{sel_date}"):
                        _cols = ["key", "date", "time", "installer_id", "hour", "location", "meter_type",
                                 "sno", "old_meter_no", "new_meter_no", "lat", "long", "change_slip", "check_meter",
                                 "sc_no", "final_kwh", "po_no", "po_date"]
                        _rows = []
                        for _, r in _missing.iterrows():
                            _t = str(r.get("time", ""))
                            _rows.append({c: ("" if pd.isna(r.get(c, "")) else str(r.get(c, ""))) for c in _cols
                                          if c != "hour"} | {"hour": _t.split(":")[0] if _t else ""})
                        _ex = get_data_fresh("AnalyticsRaw")
                        _cols_all = list(_ex.columns) if not _ex.empty else _cols
                        for c in _cols:
                            if c not in _cols_all:
                                _cols_all.append(c)
                        if append_rows("AnalyticsRaw", _rows, _cols_all) or safe_update(
                                "AnalyticsRaw", pd.concat([_ex, pd.DataFrame(_rows)], ignore_index=True)):
                            st.success(f"✅ Added {len(_rows):,} install(s) to Analytics for {sel_date}.")
                            st.rerun()



            # -- Section-wise summary (combines every section's uploaded file for this date) --
            sec_hdr("pin", "Section-Wise Summary")
            if has_col(day_df, "location"):
                section_df = day_df.copy()
                section_df["location"] = section_df["location"].replace("", "Unspecified").fillna("Unspecified")
                section_df["_1"] = (section_df["phase"] == "1PH").astype(int)
                section_df["_3"] = (section_df["phase"] == "3PH").astype(int)
                section_summary = section_df.groupby("location").agg(
                    **{"1PH": ("_1", "sum"), "3PH": ("_3", "sum"), "Total": ("_1", "size")}).reset_index()
                section_summary = section_summary.rename(columns={"location": "Section"}).sort_values("Total", ascending=False)
                show_chart(chart_sections(_chart_df_sections(section_summary)), key="ch_sections")
                render_scroll_table(section_summary)
            else:
                st.info("No Section data on these records yet — re-upload with the Section column present to see this breakdown.")

            # -- Installer day: first/last install, half-day split, pace ----------
            sec_hdr("gauge", "Installer Day")
            avg_rows = []
            for inst in installers:
                sub = day_df[day_df["installer_id"] == inst].sort_values("time")
                first_t, last_t = sub["time"].iloc[0], sub["time"].iloc[-1]
                active_pace, _, _ = compute_active_pace(sub["time"].tolist())
                avg_rows.append({
                    "Installer": inst, "First Install": first_t, "Last Install": last_t,
                    "H1": int((sub["time"] <= HALF_DAY_CUTOFF).sum()),
                    "H2": int((sub["time"] > HALF_DAY_CUTOFF).sum()),
                    "Total Installs": len(sub),
                    # "—" rather than 0.0: a lone install has no measurable rhythm,
                    # and 0.0 would read as "instant" and colour as fastest.
                    "Avg Time/Install (min)": round(active_pace, 1) if active_pace is not None else "—",
                })
            avg_df = pd.DataFrame(avg_rows).sort_values("Total Installs", ascending=False)
            if not avg_df.empty:
                show_chart(chart_pace(_chart_df_pace(avg_df)), key="ch_pace")
                _day_tot = {"Installer": "TOTAL", "First Install": min(avg_df["First Install"]),
                            "Last Install": max(avg_df["Last Install"]), "H1": int(avg_df["H1"].sum()),
                            "H2": int(avg_df["H2"].sum()), "Total Installs": int(avg_df["Total Installs"].sum()),
                            "Avg Time/Install (min)": ""}
                avg_show = pd.concat([avg_df, pd.DataFrame([_day_tot])], ignore_index=True)
                avg_show["First Install"] = avg_show["First Install"].astype(str).str[:5]
                avg_show["Last Install"] = avg_show["Last Install"].astype(str).str[:5]
                avg_show = avg_show.rename(columns={"First Install": "First", "Last Install": "Last",
                                                    "Total Installs": "Total", "Avg Time/Install (min)": "Min / install"})
                _avg_grid = build_single_col_color_grid(avg_show, "Min / install", avg_time_colors)
                render_scroll_table(avg_show, _avg_grid)
                download_image_button(
                    avg_show, f"Installer_Day_{sel_date}.png", key="dl_img_avg", color_grid=_avg_grid,
                    title=f"Installer Day — {sel_date}\n{analytics_img_meta}",
                )

            # -- Change slip check (feedback for installers) --------------------
            sec_hdr("receipt", "Change Slip Check")
            slip_issues, slip_summary = change_slip_check(day_df)
            if slip_summary.empty:
                st.info("No change slip numbers on these records yet — they come from the Remarks column of the "
                        "MI file, so they appear with the next upload.")
            else:
                st.caption(f"{sel_date}: each installer's change slip entries. Flagged: a slip number used on more "
                           f"than one install (checked against every day on record), or one shorter than "
                           f"{SLIP_MIN_DIGITS} digits. \"No Slip\" is a Remarks entry with text (e.g. NO) or nothing.")
                show_chart(chart_slips(_chart_df_slips(slip_summary, slip_issues)), key="ch_slips")
                render_scroll_table(slip_summary)
                if slip_issues.empty:
                    st.success("✅ No repeated or short change slip numbers.")
                else:
                    _who = ["All installers"] + sorted(slip_issues["Installer"].unique(), key=str.upper)
                    _pick = st.selectbox("Entries to correct", _who, key=f"slip_check_who_{sel_date}",
                                         help="Pick one installer to share just their list.")
                    _show = slip_issues if _pick == "All installers" else slip_issues[slip_issues["Installer"] == _pick]
                    render_scroll_table(_show)
                    _scope_name = "All installers" if _pick == "All installers" else _pick
                    download_image_button(
                        _show, f"Change_Slip_Check_{sel_date}_{_scope_name.replace(' ', '_')}.png",
                        key=f"dl_img_slip_{_scope_name}",
                        title=(f"Change Slip Check — {sel_date}\n{_scope_name}   |   {len(_show)} entr"
                               f"{'y' if len(_show) == 1 else 'ies'} to correct   |   Change slip numbers must be "
                               f"{SLIP_MIN_DIGITS} digits and used once"))

            if not SUPERVISOR_MODE:   # reset and the Install Log review are admin-only
                # -- Install Log: automatic, with possible duplicates held -----------
                sec_hdr("download", "Install Log")
                _P = analytics_pending()
                _n_held = len(_P["sno_repeat"]) + len(_P["manual"])
                if _P["ready"].empty and not _n_held:
                    st.caption(f"All {_P['total']:,} Analytics install(s) are in the install log"
                               + (f" ({_P['discarded']:,} repeat(s) discarded on review)" if _P["discarded"] else "")
                               + ". New installs are recorded automatically as soon as they are uploaded.")
                elif not _P["ready"].empty:
                    st.caption(f"{len(_P['ready']):,} Analytics install(s) aren't in the install log yet. They are "
                               "recorded by the device that uploaded them; if that save didn't finish, record them "
                               "here.")
                    if st.button(f"Record {len(_P['ready']):,} waiting install(s)", width="stretch",
                                 key="sync_waiting"):
                        if sync_analytics_to_log()["added"] >= 0:
                            st.rerun()
                if not has_col(day_df, "location") or not has_col(day_df, "meter_type") or (day_df["location"].eq("").all() and day_df["meter_type"].eq("").all()):
                    st.caption("No Location/Meter Type on these records — they are recorded as 'Unspecified', "
                               "not counted in 1PH/3PH.")

                if not _P["sno_repeat"].empty:
                    sub_hdr("alert", f"Same Consumer No twice on one day — {len(_P['sno_repeat']):,} held")
                    st.markdown('<div class="warn-box">The first install of each Consumer No that day is recorded; '
                                'these repeats are waiting. Usually the same install entered twice — '
                                '<b>Discard</b>. If it really is a second install, <b>Record</b> it.</div>',
                                unsafe_allow_html=True)
                    _sr = _P["sno_repeat"]
                    _srv = pd.DataFrame({
                        "Select": True, "Consumer No": _sr["sno"].values, "Date": _sr["date"].values,
                        "Time": _sr["time"].values, "Installer": _sr["tech_name"].values,
                        "Location": _sr["location"].values, "First install": _sr["first"].values,
                        "key": _sr["key"].values})
                    _sre = st.data_editor(_srv, width="stretch", hide_index=True,
                                          key=f"rev_sno_{_sheet_version('AnalyticsRaw')}",
                                          disabled=[c for c in _srv.columns if c != "Select"],
                                          column_config={"key": None,
                                                         "Select": st.column_config.CheckboxColumn("✓", width="small")},
                                          height=dataframe_height(len(_srv), max_px=420))
                    _sk = list(_sre.loc[_sre["Select"], "key"])
                    rb1, rb2 = st.columns(2)
                    with rb1:
                        if st.button(f"🗑️ Discard {len(_sk)} — repeat entries", type="primary", width="stretch",
                                     key="rev_sno_discard", disabled=not _sk):
                            if review_discard(_sk):
                                st.success(f"✅ {len(_sk)} repeat(s) discarded — they won't be recorded.")
                                st.rerun()
                    with rb2:
                        if st.button(f"➕ Record {len(_sk)} — different installs", width="stretch",
                                     key="rev_sno_add", disabled=not _sk):
                            _n = review_add(_sk)
                            if _n >= 0:
                                st.rerun()

                if _P["manual_combos"]:
                    sub_hdr("alert", f"Manual count already on these days — {len(_P['manual']):,} held")
                    st.markdown('<div class="warn-box">These technician-days already have a count entered by hand, '
                                'with no uploads behind it, so the uploads may be the same installs. Choose for each '
                                'day: <b>Use uploads</b> (same installs — the hand count is replaced by the uploads), '
                                '<b>Add both</b> (different installs) or <b>Discard uploads</b> (keep the hand count).'
                                '</div>', unsafe_allow_html=True)
                    _mc = _P["manual_combos"]
                    _mcv = pd.DataFrame({
                        "Select": True, "Date": [c["date"] for c in _mc], "Technician": [c["tech_name"] for c in _mc],
                        "Location": [c["location"] for c in _mc], "Hand count": [c["manual_qty"] for c in _mc],
                        "Uploads": [c["uploads"] for c in _mc]})
                    _mce = st.data_editor(_mcv, width="stretch", hide_index=True,
                                          key=f"rev_man_{_sheet_version('AnalyticsRaw')}_{_sheet_version('Installations')}",
                                          disabled=[c for c in _mcv.columns if c != "Select"],
                                          column_config={"Select": st.column_config.CheckboxColumn("✓", width="small")},
                                          height=dataframe_height(len(_mcv), max_px=420))
                    _pick = [c for c, sel in zip(_mc, _mce["Select"]) if sel]
                    _pk = {(c["date"], c["tech_name"], c["location"]) for c in _pick}
                    _mk = list(_P["manual"].loc[[(d_, t_, l_) in _pk for d_, t_, l_ in zip(
                        _P["manual"]["date"], _P["manual"]["tech_name"], _P["manual"]["location"])], "key"])
                    mb1, mb2, mb3 = st.columns(3)
                    with mb1:
                        if st.button(f"🔁 Use uploads ({len(_pick)})", type="primary", width="stretch",
                                     key="rev_man_use", disabled=not _pick):
                            if review_use_uploads(_pick, _P["manual"]) >= 0:
                                st.rerun()
                    with mb2:
                        if st.button(f"➕ Add both ({len(_pick)})", width="stretch", key="rev_man_add", disabled=not _pick):
                            if review_add(_mk) >= 0:
                                st.rerun()
                    with mb3:
                        if st.button(f"🗑️ Discard uploads ({len(_pick)})", width="stretch", key="rev_man_discard",
                                     disabled=not _pick):
                            if review_discard(_mk):
                                st.success(f"✅ Uploads discarded for {len(_pick)} day(s) — the hand counts stay.")
                                st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
#  MAP  (built from MapRecords — its own independent sheet. Populated by a
#  one-way mirror from Installs-tab uploads + Analytics's "Update Installs"
#  push, plus this tab's own Legacy Data upload. Never written back to
#  Installations/UploadedInstallLog.)
# ═══════════════════════════════════════════════════════════════════════════════
with tab_map:
    if tab_map.open:   # only the open tab runs (tabs are created with on_change="rerun")
        tab_action_bar("map")
        if not SUPERVISOR_MODE:
            st.markdown("""
    <div class="info-box">
    🗺️ Installs data mirrors here automatically. The Map-only upload below never affects Installations.
    </div>
    """, unsafe_allow_html=True)

        df_map_raw = get_data("MapRecords")

        if df_map_raw.empty:
            st.info("""
        No records on the Map yet. This is expected if you haven't uploaded anything via the
        Analytics or Admin → Master MDMS upload yet.

        If you *have* uploaded installs and still see this, the most likely cause is that the
        **'MapRecords' worksheet tab doesn't exist yet** in your Google Sheet — the app can't
        create new tabs on its own, it can only write into ones that already exist. Add a tab
        named exactly `MapRecords` (see the app file's setup notes for its columns), then
        re-upload the same file to backfill it.
        """)
        elif not has_col(df_map_raw, "date", "lat", "long"):
            st.warning("⚠️ The 'MapRecords' worksheet is missing expected columns (date/lat/long). Check its header row matches the app's setup notes.")
        else:
            df_map = df_map_raw.copy()
            df_map["_date"] = pd.to_datetime(df_map["date"], errors="coerce").dt.date
            df_map["_lat"] = pd.to_numeric(df_map["lat"], errors="coerce")
            df_map["_long"] = pd.to_numeric(df_map["long"], errors="coerce")

            loc_options = sorted([l for l in df_map["location"].unique() if str(l).strip()]) if "location" in df_map.columns else []
            valid_dates = df_map["_date"].dropna()
            data_min_d, data_max_d = (valid_dates.min(), valid_dates.max()) if not valid_dates.empty else (today_ist(), today_ist())

            # Always today. Before the day's file is uploaded this simply shows
            # zero pins — the quick-pick buttons below jump to other ranges.
            today = today_ist()
            default_range = [today, today]

            # Give the picker a wide min/max so previous/next month navigation works.
            picker_min = min(data_min_d, today) - timedelta(days=365)
            picker_max = max(data_max_d, today) + timedelta(days=365)

            # Quick presets — the calendar's month arrows can sit off-screen on a
            # narrow phone viewport, so these cover the common jumps without it.
            qp1, qp2, qp3, qp4 = st.columns(4)
            if qp1.button("Today", width="stretch", key="map_qp_today"):
                st.session_state["map_date_range"] = (today, today)
                st.rerun()
            if qp2.button("Last 7d", width="stretch", key="map_qp_7d"):
                st.session_state["map_date_range"] = (today - timedelta(days=6), today)
                st.rerun()
            if qp3.button("This month", width="stretch", key="map_qp_month"):
                st.session_state["map_date_range"] = (today.replace(day=1), today)
                st.rerun()
            if qp4.button("All data", width="stretch", key="map_qp_all"):
                st.session_state["map_date_range"] = (data_min_d, data_max_d)
                st.rerun()

            mf1, mf2 = st.columns(2)
            with mf1:
                map_loc_filter = st.multiselect("Section", loc_options, default=loc_options)
            with mf2:
                map_date_range = st.date_input("Date Range", default_range, min_value=picker_min, max_value=picker_max, key="map_date_range")

            md_start, md_end = date_range_bounds(map_date_range)

            if md_start is None:
                # Only reachable if the picker is cleared mid-session; show nothing
                # rather than a message.
                filtered_map = df_map.iloc[0:0]
            else:
                filtered_map = df_map[(df_map["_date"] >= md_start) & (df_map["_date"] <= md_end)]
            if map_loc_filter:
                filtered_map = filtered_map[filtered_map["location"].isin(map_loc_filter)]

            total_in_range = len(filtered_map)
            pinned = filtered_map.dropna(subset=["_lat", "_long"])
            pinned = pinned[(pinned["_lat"] != 0) & (pinned["_long"] != 0)]

            mm1, mm2 = st.columns(2)
            mm1.metric("Records In Filter", total_in_range)
            mm2.metric("With Location Data", len(pinned))

            if pinned.empty and total_in_range > 0:
                # Only when records exist but carry no coordinates. Previously this
                # also fired when nothing was selected at all, which is not a
                # missing-coordinates problem.
                st.warning(f"⚠️ None of the {total_in_range} record(s) in this filter have latitude/longitude on file.")
            else:
                # Centre on the pins in view. With none — e.g. today before the
                # day's file is uploaded — the average of no points is NaN, which
                # is not valid map data and showed as a blank white map. Fall back
                # to all recorded install locations, else Vijayawada.
                _centre_src = pinned
                if _centre_src.empty:
                    _centre_src = df_map.dropna(subset=["_lat", "_long"])
                    _centre_src = _centre_src[(_centre_src["_lat"] != 0) & (_centre_src["_long"] != 0)]
                if _centre_src.empty:
                    center_lat, center_lon = 16.5062, 80.6480        # Vijayawada
                else:
                    center_lat, center_lon = float(_centre_src["_lat"].mean()), float(_centre_src["_long"].mean())
                # Only what the map draws and the tooltip shows. Sending every
                # column made the map's data several times larger on each refresh.
                _tip_cols = ["sno", "old_meter_no", "new_meter_no", "tech_name", "location", "date"]
                # Built column by column rather than by renaming: the records
                # already carry their own text "lat"/"long" columns, so renaming
                # the cleaned coordinates to "lat" created two columns of that name.
                tooltip_df = pd.DataFrame({"lat": pinned["_lat"].astype(float).to_numpy(),
                                           "lon": pinned["_long"].astype(float).to_numpy()})
                for col in _tip_cols:
                    tooltip_df[col] = (pinned[col].fillna("").astype(str).to_numpy()
                                       if col in pinned.columns else "")
                for col in ["sno", "old_meter_no", "new_meter_no"]:
                    tooltip_df[col] = tooltip_df[col].apply(clean_id_value)

                # Beyond a few thousand pins every dot costs data on each
                # refresh (about 10 MB for five months) yet adds nothing you can
                # see. Show where the work is instead: installs grouped into
                # ~250 m cells, each circle sized by its count.
                _density = len(tooltip_df) > MAP_PIN_LIMIT
                if _density:
                    _cells = (tooltip_df.assign(lat=(tooltip_df["lat"] * 400).round() / 400,
                                                lon=(tooltip_df["lon"] * 400).round() / 400)
                              .groupby(["lat", "lon"]).size().reset_index(name="count"))
                    _cells["radius"] = (_cells["count"] ** 0.5 * 22).clip(upper=180)
                    layer = pdk.Layer(
                        "ScatterplotLayer", data=_cells, get_position=["lon", "lat"],
                        get_fill_color=[14, 165, 168, 150], get_radius="radius",
                        radius_min_pixels=3, pickable=True, stroked=True,
                        get_line_color=[255, 255, 255], line_width_min_pixels=1,
                    )
                else:
                    layer = pdk.Layer(
                        "ScatterplotLayer",
                        data=tooltip_df,
                        get_position=["lon", "lat"],
                        get_fill_color=[0, 180, 192, 200],
                        get_radius=25,
                        radius_min_pixels=4,
                        radius_max_pixels=9,
                        pickable=True,
                        stroked=True,
                        get_line_color=[255, 255, 255],
                        line_width_min_pixels=1,
                    )
                view_state = pdk.ViewState(latitude=center_lat, longitude=center_lon,
                                           zoom=13 if not pinned.empty else 12, pitch=0)
                deck = pdk.Deck(
                    layers=[layer],
                    initial_view_state=view_state,
                    map_style="road",
                    tooltip={"html": "<b>{count}</b> installs around here", "style": {"backgroundColor": "#14181F", "color": "white", "fontSize": "12px"}} if _density else {
                        "html": "<b>SNO:</b> {sno}<br/><b>Section:</b> {location}<br/><b>Date:</b> {date}<br/>"
                                "<b>Installer:</b> {tech_name}<br/><b>Old Meter:</b> {old_meter_no}<br/><b>New Meter:</b> {new_meter_no}",
                        "style": {"backgroundColor": "#14181F", "color": "white", "fontSize": "12px"},
                    },
                )
                st.pydeck_chart(deck, width="stretch")
                if _density:
                    st.markdown(f'<div class="info-box">{len(tooltip_df):,} installs in view, shown as density — larger circles '
                                f'mean more installs. Narrow the dates or sections to below {MAP_PIN_LIMIT:,} to see '
                                f'individual pins.</div>', unsafe_allow_html=True)

                # Nothing to pick or export until there are pins in view.
                if not pinned.empty:
                    # -- Select a pin: see lat/long as copyable text -----------------
                    sub_hdr("pin", "Select A Pin")
                    # A search, not a list of every pin: with months of data the
                    # list ran to 20,000+ options, rebuilt on every click.
                    pinned_reset = pinned.reset_index(drop=True)
                    _pq = st.text_input("Find a pin by SNO, meter number or installer", key="map_pin_find",
                                        placeholder="Type part of an SNO, meter number or installer name").strip().lower()
                    if _pq:
                        _hit = pd.Series(False, index=pinned_reset.index)
                        for _c in ("sno", "old_meter_no", "new_meter_no", "tech_name", "installer_id"):
                            if _c in pinned_reset.columns:
                                _hit |= pinned_reset[_c].astype(str).str.lower().str.contains(_pq, regex=False)
                        _cands = pinned_reset[_hit]
                    else:
                        _order = [c for c in ("date", "time") if c in pinned_reset.columns]
                        _cands = pinned_reset.sort_values(_order, ascending=False) if _order else pinned_reset
                    _n_match = len(_cands)
                    _cands = _cands.head(MAP_PICKER_LIMIT)
                    st.caption((f"{_n_match:,} match(es)" if _pq else "Latest installs") +
                               (f"; showing the first {MAP_PICKER_LIMIT}." if _n_match > MAP_PICKER_LIMIT else "."))
                    pin_labels = {}
                    for idx, r in _cands.iterrows():
                        label = f"{r.get('sno') or r.get('tech_name') or 'Install'} — {r.get('date','')} {r.get('time','')} ({r.get('location','')})"
                        pin_labels[label] = idx
                    sel_pin_label = st.selectbox("Pick a record", ["-- Select --"] + list(pin_labels.keys()), key="map_pin_picker")
                    if sel_pin_label != "-- Select --":
                        pin_row = pinned_reset.iloc[pin_labels[sel_pin_label]]
                        pin_lat, pin_lon = pin_row["_lat"], pin_row["_long"]
                        pc1, pc2 = st.columns([2, 1])
                        with pc1:
                            st.code(f"{pin_lat}, {pin_lon}", language=None)
                        with pc2:
                            st.markdown(
                                f'<a href="https://www.google.com/maps?q={pin_lat},{pin_lon}" target="_blank" class="wa-btn" style="background:var(--accent);">📍 Open In Maps</a>',
                                unsafe_allow_html=True,
                            )
                        detail_bits = [f"**SNO:** {clean_id_value(pin_row.get('sno')) or '—'}", f"**Installer:** {pin_row.get('tech_name','—') or '—'}",
                                       f"**Old Meter:** {clean_id_value(pin_row.get('old_meter_no')) or '—'}", f"**New Meter:** {clean_id_value(pin_row.get('new_meter_no')) or '—'}"]
                        st.caption(" · ".join(detail_bits))

                    # -- Save view + share (one click, built only when clicked) --------
                    sub_hdr("download", "Export This View")
                    filter_desc = f"{', '.join(map_loc_filter) if map_loc_filter and len(map_loc_filter) < len(loc_options) else 'All Sections'} · {md_start} to {md_end}"
                    ec1, ec2 = st.columns(2)
                    _pins_snap = pinned.copy()
                    with ec1:
                        lazy_download_button(
                            "📷 Save Map View As PNG",
                            lambda: build_map_export_png(_pins_snap, "Install Locations", [filter_desc]),
                            f"Map_{filter_desc.split(' · ')[0].replace(', ', '_').replace(' ', '_')}.png",
                            "image/png", "map_png_export",
                        )
                    with ec2:
                        lazy_download_button(
                            "🗺️ Share As KML File",
                            lambda: build_kml(_pins_snap, doc_name=f"Installed Meters — {filter_desc}"),
                            "installed_meters.kml", "application/vnd.google-earth.kml+xml", "map_kml_export",
                        )

                    with st.expander(f"📋 View {len(pinned)} record(s) as a table"):
                        map_table_cols = ["date", "time", "tech_name", "location", "sno", "old_meter_no", "new_meter_no", "lat", "long"]
                        map_table_cols = [c for c in map_table_cols if c in pinned.columns]
                        map_table = pinned[map_table_cols].copy()
                        clean_id_columns(map_table, ("sno", "old_meter_no", "new_meter_no"))
                        # The table's data is sent even while this is closed, so
                        # it shows the latest rows; the full list is a download.
                        _sort = [c for c in ("date", "time") if c in map_table.columns]
                        if _sort:
                            map_table = map_table.sort_values(_sort, ascending=False)
                        if len(map_table) > MAP_TABLE_LIMIT:
                            st.caption(f"Latest {MAP_TABLE_LIMIT:,} of {len(map_table):,}; download for the full list.")
                        render_scroll_table(map_table.head(MAP_TABLE_LIMIT), max_height=500)
                        _full = map_table
                        lazy_download_button(f"📥 Download all {len(map_table):,} as CSV",
                                             lambda: _full.to_csv(index=False).encode("utf-8"),
                                             "map_records.csv", "text/csv", "map_table_csv")

        # Map uploads and duplicate check are in Admin (Master MDMS upload,
        # Duplicate check).


# ═══════════════════════════════════════════════════════════════════════════════
#  EXPENSES  — fixed and variable costs per calendar month, and cost per install
# ═══════════════════════════════════════════════════════════════════════════════
with tab_exp:   # "Money": Costs and P/L share one month
    if tab_exp.open:   # only the open tab runs (tabs are created with on_change="rerun")
        tab_action_bar("exp")
        df_exp_all = load_expenses()
        df_veh = load_vehicles()
        active_regs = sorted(r for r, a in zip(df_veh["reg_no"].astype(str), df_veh["is_active"]) if r.strip() and _truthy(a))

        # -- Month --------------------------------------------------------------
        _today = today_ist()
        _months = set(recent_month_keys(_today))      # the last 12 months, always offered
        _months.add(next_month_key(month_key(_today)))   # and next month, to see what carries forward
        _months |= {str(x) for x in df_exp_all["month"].unique() if str(x).strip()}
        month_opts = sorted(_months, reverse=True)
        sel_month = st.selectbox("Month", month_opts, index=month_opts.index(month_key(_today)),
                                 format_func=month_label, key="exp_month")

        n1, n3 = month_installs(df_installations_master, sel_month)
        summ = expense_summary(df_exp_all, sel_month, n1, n3)

        sub_costs, sub_pl = st.tabs(["Costs", "P/L"], key="money_sub", on_change="rerun")
        with sub_costs:
            if sub_costs.open:
                # -- Summary: one row ------------------------------------------------
                site_cb = site_cost_breakdown(df_exp_all, sel_month)
                render_stat_tiles([
                    ("bolt", f"{summ['installs']:,}", "Installs", f"{n1:,} 1PH · {n3:,} 3PH", "normal"),
                    ("wallet", fmt_rs(summ["total_cost"]), "Month cost", f"Fixed {fmt_rs(summ['fixed_total'])}", "normal"),
                    ("target", fmt_rs(summ["total_per_install"], 1), "Cost", "Rs./install", "normal"),
                    ("bolt", fmt_rs(site_cb["cpi1"], 1) if site_cb["sites"] else "—", "Per 1PH", "Rs./install", "normal"),
                    ("bolt", fmt_rs(site_cb["cpi3"], 1) if site_cb["sites"] else "—", "Per 3PH", "Rs./install", "normal"),
                ])
                if summ["has_entries"]:
                    render_cost_slider(summ["fixed_total"], summ["variable_rate"], summ["installs"], sel_month,
                                       n1, n3, int(sum(month_check_meters(sel_month).values())))

                # -- By site: one table -------------------------------------------------
                if site_cb["sites"]:
                    sub_hdr("pin", "By Site")
                    _srows = []
                    for x in site_cb["sites"]:
                        _n = x["n1"] + x["n3"]
                        _srows.append({
                            "Site": x["site"] + ("" if _n else " (no installs)"), "1PH": x["n1"], "3PH": x["n3"],
                            "Own": 0 if x["moved_to_shared"] else round(x["own_fixed"]),
                            "Shared": round(x["shared_fixed"]), "Selected": round(x["group_fixed"]),
                            "Site cost": round(x["cost"]), "Cost / install": fmt_rs(x["cpi"], 1),
                        })
                    _sdf = pd.DataFrame(_srows).sort_values("Site cost", ascending=False)
                    _ti = int(_sdf["1PH"].sum() + _sdf["3PH"].sum())
                    _tc = int(_sdf["Site cost"].sum())
                    _sdf = pd.concat([_sdf, pd.DataFrame([{
                        "Site": "TOTAL", "1PH": int(_sdf["1PH"].sum()), "3PH": int(_sdf["3PH"].sum()), "Own": int(_sdf["Own"].sum()), "Shared": int(_sdf["Shared"].sum()),
                        "Selected": int(_sdf["Selected"].sum()), "Site cost": _tc,
                        "Cost / install": fmt_rs(_tc / _ti, 1) if _ti else "—"}])], ignore_index=True)
                    if not _sdf["Selected"].any():
                        _sdf = _sdf.drop(columns=["Selected"])
                    render_scroll_table(_sdf)
                    if site_cb.get("general_fixed"):
                        st.markdown(f'<div class="warn-box">Rs. {site_cb["general_fixed"]:,.0f} not assigned to a site — '
                                    'edit it below and choose who it is for.</div>', unsafe_allow_html=True)
                    if site_cb["unallocated_shared"]:
                        st.markdown(f'<div class="warn-box">Shared costs of Rs. {site_cb["unallocated_shared"]:,.0f} '
                                    'are waiting — no site has installs this month yet.</div>', unsafe_allow_html=True)

                _reg = expense_registry()
                if "exp_form_version" not in st.session_state:
                    st.session_state["exp_form_version"] = 0
                ev = st.session_state["exp_form_version"]
                _reg = expense_registry()
                _sites_all = list(active_locs)

                def _scope_inputs(prefix: str, cur_kind: str = ALL_SITES, cur_sites=()):
                    """'Applies to' picker -> (kind, sites) or (None, msg) when incomplete."""
                    _kinds = [SCOPE_SITE, SCOPE_SELECTED, ALL_SITES]
                    kind = st.radio("Applies to", _kinds, index=_kinds.index(cur_kind) if cur_kind in _kinds else 2,
                                    horizontal=True, key=f"{prefix}_scope")
                    if kind == SCOPE_SITE:
                        _opts = list(dict.fromkeys(_sites_all + list(cur_sites)))
                        if not _opts:
                            st.caption("Add your sites in Admin → Locations first.")
                            return None, "No sites set up yet."
                        site = st.selectbox("Site", _opts, index=_opts.index(cur_sites[0]) if cur_sites and cur_sites[0] in _opts else 0,
                                            key=f"{prefix}_site")
                        return kind, [site]
                    if kind == SCOPE_SELECTED:
                        _opts = list(dict.fromkeys(_sites_all + list(cur_sites)))
                        picked = st.multiselect("Sites sharing it", _opts, default=[x for x in cur_sites if x in _opts],
                                                key=f"{prefix}_sites",
                                                help=f"Split equally among these sites with more than {SHARED_MIN_INSTALLS} "
                                                     "installs that month (else among those with any installs).")
                        if len(picked) < 2:
                            return None, "Pick at least two sites (or choose One site)."
                        return kind, picked
                    return ALL_SITES, []


                # ══ This month's expenses: view, edit, delete ═══════════════════════
                sec_hdr("list", f"Expenses — {month_label(sel_month)}")
                mrows = expenses_for_month(df_exp_all, sel_month)
                if mrows.empty:
                    st.info("No expenses count in this month yet.")
                else:
                    def _repeat_text(r):
                        if not _truthy(r["recurring"]):
                            return f"{month_label(str(r['month']))} only"
                        txt = f"Every month from {month_label(str(r['month']))}"
                        return txt + (f" to {month_label(str(r['end_month']))}" if str(r["end_month"]).strip() else "")

                    def _value_text(r):
                        if r["cost_type"] == "Variable":
                            return f"{float(r['rate_1ph']):,.0f} / {float(r['rate_3ph']):,.0f} per install"
                        return f"{float(r['amount']):,.0f}"

                    mrows = mrows.assign(_cat=[category_of(t, k) for t, k in zip(mrows["category"], mrows["cost_type"])])
                    mrows = mrows.sort_values(["cost_type", "_cat", "category"], key=lambda c: c.astype(str).str.upper())
                    _gen = mrows[mrows["site"].map(lambda v: expense_scope(v)[0]) == GENERAL_SITE]
                    if not _gen.empty:
                        st.markdown(f'<div class="warn-box">{len(_gen)} expense(s) (Rs. {_gen["amount"].sum():,.0f}) '
                                    'have no site yet — edit them and choose who they are for.</div>', unsafe_allow_html=True)
                    st.caption(f"Fixed total Rs. {mrows.loc[mrows['cost_type'] == 'Fixed', 'amount'].sum():,.0f} · "
                               "tap a group to edit")

                    def _edit_panel(e_pick):
                        """Edit / delete form for one expense, shown under its row."""
                        er = mrows[mrows["expense_id"] == e_pick].iloc[0]
                        e_kind = str(er["cost_type"])
                        e_rec = _truthy(er["recurring"])
                        ek = f"exp_ed_{e_pick}"
                        ec1, ec2 = st.columns(2)
                        _etypes = list(dict.fromkeys(
                            [t for e in _reg.get(e_kind, {}).values() for t in e["types"]] + [str(er["category"])]))
                        with ec1:
                            e_type = st.selectbox("Type", _etypes, index=_etypes.index(str(er["category"])), key=f"{ek}_type")
                        _sk, _ss = expense_scope(er["site"])
                        if _sk == GENERAL_SITE:
                            _sk = ALL_SITES
                        e_scope, e_sites = _scope_inputs(ek, _sk, _ss)
                        if e_kind == "Fixed":
                            fe1, fe2 = st.columns(2)
                            with fe1:
                                e_amt = st.number_input("Amount (Rs. for the month)", min_value=0.0, step=100.0,
                                                        value=float(er["amount"]), key=f"{ek}_amt")
                            with fe2:
                                _veh = e_type in vehicle_types()
                                _ropts = ["-- Select --"] + list(dict.fromkeys(active_regs + [str(er["vehicle_reg"])] if str(er["vehicle_reg"]).strip() else active_regs))
                                e_reg = (st.selectbox("Vehicle", _ropts, index=_ropts.index(str(er["vehicle_reg"]))
                                                      if str(er["vehicle_reg"]) in _ropts else 0, key=f"{ek}_reg")
                                         if _veh else "")
                            e_r1 = e_r3 = 0.0
                        else:
                            ve1, ve2 = st.columns(2)
                            with ve1:
                                e_r1 = st.number_input("Rate per 1PH install (Rs.)", min_value=0.0, step=5.0,
                                                       value=float(er["rate_1ph"]), key=f"{ek}_r1")
                            with ve2:
                                e_r3 = st.number_input("Rate per 3PH install (Rs.)", min_value=0.0, step=5.0,
                                                       value=float(er["rate_3ph"]), key=f"{ek}_r3")
                            e_amt, e_reg, _veh = 0.0, "", False
                        e_item = st.text_input("Description", value=str(er["item"]), key=f"{ek}_item")
                        _ml = month_label(sel_month)
                        if e_rec:
                            _when_opts = [f"From {_ml} on", f"{_ml} only", f"All months (from {month_label(str(er['month']))})"]
                            e_when = st.radio("Change applies to", _when_opts, horizontal=True, key=f"{ek}_when")
                        else:
                            e_when = None
                            e_make_rec = st.checkbox(f"Make it recurring (every month from {month_label(str(er['month']))})",
                                                     key=f"{ek}_mkrec")
                        eb1, eb2 = st.columns(2)
                        with eb1:
                            e_save = st.button("💾 Save changes", type="primary", width="stretch", key=f"{ek}_save")
                        with eb2:
                            e_del = st.button("🗑️ Delete…", width="stretch", key=f"{ek}_del")
                        if e_save:
                            if e_scope is None:
                                st.error(f"❌ {e_sites}")
                            elif e_kind == "Fixed" and e_amt <= 0:
                                st.error("❌ Enter an amount.")
                            elif _veh and e_reg in ("", "-- Select --"):
                                st.error("❌ Pick the vehicle.")
                            else:
                                cur_df = load_expenses(fresh=True)
                                if e_pick not in set(cur_df["expense_id"]):
                                    st.error("❌ This expense was changed on another device — press Refresh and try again.")
                                else:
                                    vals = {"category": e_type, "item": e_item.strip(), "vehicle_reg": e_reg if _veh else "",
                                            "amount": e_amt, "rate_1ph": e_r1, "rate_3ph": e_r3,
                                            "site": encode_scope(e_scope, e_sites)}
                                    base = cur_df[cur_df["expense_id"] == e_pick].iloc[0].to_dict()
                                    if not e_rec:
                                        i = cur_df.index[cur_df["expense_id"] == e_pick][0]
                                        for k_, v_ in vals.items():
                                            cur_df.at[i, k_] = v_
                                        if e_make_rec:
                                            cur_df.at[i, "recurring"] = "1"
                                            cur_df.at[i, "end_month"] = ""
                                    elif e_when.startswith("All months"):
                                        i = cur_df.index[cur_df["expense_id"] == e_pick][0]
                                        for k_, v_ in vals.items():
                                            cur_df.at[i, k_] = v_
                                    elif e_when.endswith("only"):
                                        cur_df = carve_month(cur_df, e_pick, sel_month)
                                        one = {**base, **vals, "expense_id": new_expense_id(), "month": sel_month,
                                               "recurring": "0", "end_month": ""}
                                        cur_df = pd.concat([cur_df, pd.DataFrame([one])], ignore_index=True)
                                    else:   # from this month on
                                        cur_df = stop_from_month(cur_df, e_pick, sel_month)
                                        new = {**base, **vals, "expense_id": new_expense_id(), "month": sel_month,
                                               "recurring": "1", "end_month": base.get("end_month", "")}
                                        cur_df = pd.concat([cur_df, pd.DataFrame([new])], ignore_index=True)
                                    if save_expenses(cur_df):
                                        st.session_state.pop("exp_edit_id", None)
                                        st.success("✅ Expense updated.")
                                        st.rerun()
                        if e_del:
                            st.session_state["exp_pending_del"] = e_pick
                        if st.session_state.get("exp_pending_del") == e_pick:
                            if e_rec:
                                _dopts = [f"Stop it from {_ml} (keep earlier months)", f"Remove {_ml} only",
                                          "Delete from every month"]
                                d_how = st.radio("Delete how?", _dopts, key=f"{ek}_dhow")
                            else:
                                d_how = "Delete"
                                st.markdown('<div class="warn-box">Delete this expense?</div>', unsafe_allow_html=True)
                            dy, dn = st.columns(2)
                            with dy:
                                if st.button("✅ Yes, delete", type="primary", width="stretch", key=f"{ek}_dyes"):
                                    cur_df = load_expenses(fresh=True)
                                    if d_how.startswith("Stop"):
                                        cur_df = stop_from_month(cur_df, e_pick, sel_month)
                                    elif d_how.startswith("Remove"):
                                        cur_df = carve_month(cur_df, e_pick, sel_month)
                                    else:
                                        cur_df = cur_df[cur_df["expense_id"] != e_pick]
                                    if save_expenses(cur_df):
                                        st.session_state.pop("exp_pending_del", None)
                                        st.session_state.pop("exp_edit_id", None)
                                        st.success("✅ Expense deleted.")
                                        st.rerun()
                            with dn:
                                if st.button("❌ Cancel", width="stretch", key=f"{ek}_dno"):
                                    st.session_state.pop("exp_pending_del", None)
                                    st.session_state.pop("exp_edit_id", None)
                                    st.rerun()


                    # -- By location: each expense with its own Edit / Delete --------
                    _canon_e = _canonical_locations([x for v in mrows["site"] for x in expense_scope(v)[1]])

                    _VAR_GROUP = "Per-install costs (Variable)"

                    def _group_of(v, kind="Fixed"):
                        k, ss = expense_scope(v)
                        if k == GENERAL_SITE:
                            return (0, "Not assigned")
                        # Per-install rates (installer payment, liaisoning, ...) in a
                        # group of their own, whichever sites they are for.
                        if kind == "Variable":
                            return (4, _VAR_GROUP)
                        if k == SCOPE_SITE:
                            return (1, _canon_e.get(_loc_key(ss[0]), ss[0]))
                        if k == SCOPE_SELECTED:
                            # The same sites picked in any order are one group.
                            return (2, " + ".join(sorted(dict.fromkeys(_canon_e.get(_loc_key(x), x) for x in ss),
                                                         key=str.upper)))
                        return (3, ALL_SITES)

                    mrows["_grp"] = [_group_of(v, k) for v, k in zip(mrows["site"], mrows["cost_type"])]
                    _open_id = st.session_state.get("exp_edit_id")
                    if _open_id not in set(mrows["expense_id"]):
                        _open_id = None
                    for (_order, _label), g in sorted(mrows.groupby("_grp"), key=lambda x: (x[0][0], x[0][1].upper())):
                        _fx = g.loc[g["cost_type"] == "Fixed", "amount"].sum()
                        _nv = int((g["cost_type"] == "Variable").sum())
                        if _order == 4:
                            _title = f"{_label} — {len(g)} rate(s)"
                        else:
                            _title = (f"{'⚠️ ' if _order == 0 else ''}{_label} — Rs. {_fx:,.0f} a month · {len(g)} expense(s)"
                                      + (f" incl. {_nv} per-install rate(s)" if _nv else ""))
                        with st.expander(_title, expanded=(_open_id in set(g["expense_id"])) or _order == 0):
                            _cats_in = list(dict.fromkeys(g["_cat"]))
                            _last_cat = None
                            for _, r in g.iterrows():
                                eid = r["expense_id"]
                                # A heading per category when a group holds more than one.
                                if len(_cats_in) > 1 and r["_cat"] != _last_cat:
                                    _last_cat = r["_cat"]
                                    _cg = g[g["_cat"] == _last_cat]
                                    _csum = ("" if _order == 4 else
                                             f" — Rs. {_cg.loc[_cg['cost_type'] == 'Fixed', 'amount'].sum():,.0f}")
                                    st.markdown(f'<div style="font-size:12px;font-weight:800;text-transform:uppercase;'
                                                f'letter-spacing:.4px;color:var(--ink-600);margin-top:4px;">'
                                                f'{_html_mod.escape(str(_last_cat))}{_csum}</div>', unsafe_allow_html=True)
                                _bits = [r["_cat"] if r["_cat"] != r["category"] else "", _repeat_text(r),
                                         str(r["vehicle_reg"]).strip(), str(r["item"]).strip()]
                                if _order == 4:
                                    _bits.insert(0, scope_label(r["site"]))
                                with st.container(border=True):
                                    st.markdown(
                                        f'<div style="display:flex;justify-content:space-between;gap:8px;">'
                                        f'<span style="font-weight:700;">{_html_mod.escape(str(r["category"]))}</span>'
                                        f'<span style="font-weight:800;">Rs. {_html_mod.escape(_value_text(r))}</span></div>'
                                        f'<div style="font-size:12px;color:var(--ink-600);font-weight:600;">'
                                        f'{_html_mod.escape(" · ".join(b_ for b_ in _bits if b_))}</div>',
                                        unsafe_allow_html=True)
                                    _editing = _open_id == eid
                                    with st.container(horizontal=True):
                                        if st.button("Close" if _editing else "✏️ Edit", key=f"exp_row_edit_{eid}",
                                                     width="content"):
                                            st.session_state["exp_edit_id"] = None if _editing else eid
                                            st.session_state.pop("exp_pending_del", None)
                                            st.rerun()
                                        if not _editing and st.button("🗑️ Delete", key=f"exp_row_del_{eid}", width="content"):
                                            st.session_state["exp_edit_id"] = eid
                                            st.session_state["exp_pending_del"] = eid
                                            st.rerun()
                                    if _editing:
                                        _edit_panel(eid)

                # -- Manage categories -------------------------------------------------

                # -- Add an expense (collapsed: reading is the usual job) ------------
                with st.expander("➕ Add expense"):
                    ak = st.radio("Kind", ["Fixed — Rs. per month", "Variable — Rs. per install"], horizontal=True,
                                  key=f"exp_kind_{ev}")
                    a_kind = "Fixed" if ak.startswith("Fixed") else "Variable"
                    _cats = list(_reg[a_kind].keys())
                    ac1, ac2 = st.columns(2)
                    with ac1:
                        a_cat = st.selectbox("Category", _cats, key=f"exp_cat_{a_kind}_{ev}",
                                             help="Add your own in Admin → Expense setup.")
                    _types = _reg[a_kind][a_cat]["types"]
                    with ac2:
                        a_type = (st.selectbox("Type", _types, key=f"exp_type_{a_kind}_{a_cat}_{ev}") if len(_types) > 1
                                  else _types[0])
                        if len(_types) == 1:
                            st.text_input("Type", value=a_type, disabled=True, key=f"exp_type_ro_{a_kind}_{a_cat}_{ev}")
                    a_scope, a_sites = _scope_inputs(f"exp_add_{ev}")
                    a_veh_needed = a_kind == "Fixed" and a_type in vehicle_types()
                    if a_kind == "Fixed":
                        fc1, fc2 = st.columns(2)
                        with fc1:
                            a_amt = st.number_input("Amount (Rs. for the month)", min_value=0.0, step=100.0, value=0.0,
                                                    key=f"exp_amt_{ev}")
                        with fc2:
                            a_reg = (st.selectbox("Vehicle", ["-- Select --"] + active_regs, key=f"exp_reg_{ev}")
                                     if a_veh_needed else "")
                        a_r1 = a_r3 = 0.0
                    else:
                        _std = VARIABLE_RATE_DEFAULTS.get(a_type, {})
                        vc1, vc2 = st.columns(2)
                        with vc1:
                            a_r1 = st.number_input("Rate per 1PH install (Rs.)", min_value=0.0, step=5.0,
                                                   value=float(_std.get("1PH", 0.0)), key=f"exp_r1_{a_type}_{ev}")
                        with vc2:
                            a_r3 = st.number_input("Rate per 3PH install (Rs.)", min_value=0.0, step=5.0,
                                                   value=float(_std.get("3PH", 0.0)), key=f"exp_r3_{a_type}_{ev}")
                        a_amt, a_reg = 0.0, ""
                    a_item = st.text_input("Description (optional)", key=f"exp_item_{ev}",
                                           placeholder=EXPENSE_ITEM_HINT.get(a_type, ""))
                    _rep_opts = [f"Every month from {month_label(sel_month)} (recurring)", f"{month_label(sel_month)} only"]
                    _rep_default = 0 if (a_kind == "Variable" or recurring_by_default(a_type)) else 1
                    a_rep = st.radio("Repeats", _rep_opts, index=_rep_default, horizontal=True,
                                     key=f"exp_rep_{a_kind}_{a_type}_{ev}")
                    a_recurring = a_rep == _rep_opts[0]
                    if st.button("➕ Add Expense", type="primary", width="stretch", key="exp_add"):
                        if a_scope is None:
                            st.error(f"❌ {a_sites}")
                        elif a_kind == "Fixed" and a_amt <= 0:
                            st.error("❌ Enter an amount.")
                        elif a_kind == "Variable" and a_r1 <= 0 and a_r3 <= 0:
                            st.error("❌ Enter at least one rate.")
                        elif a_veh_needed and a_reg in ("", "-- Select --"):
                            st.error("❌ Pick the vehicle this cost belongs to"
                                     + ("" if active_regs else " — add it in Admin → Expense setup first") + ".")
                        else:
                            cur_df = load_expenses(fresh=True)
                            site_val = encode_scope(a_scope, a_sites)
                            note = ""
                            if a_kind == "Variable":
                                # One rate per type for the same sites: a new one REPLACES the
                                # old from this month (two would silently add together).
                                _same = expenses_for_month(cur_df, sel_month)
                                _same = _same[(_same["cost_type"] == "Variable") & (_same["category"] == a_type)
                                              & (_same["site"].map(lambda v: sorted(map(_loc_key, expense_scope(v)[1])) + [expense_scope(v)[0]])
                                                 .map(tuple) == tuple(sorted(map(_loc_key, a_sites)) + [a_scope]))]
                                for _eid in _same["expense_id"]:
                                    cur_df = (stop_from_month(cur_df, _eid, sel_month) if a_recurring
                                              else carve_month(cur_df, _eid, sel_month))
                                if not _same.empty:
                                    note = f" Replaces the earlier {a_type} rate for {scope_label(site_val)} from {month_label(sel_month)}."
                            new_row = {"expense_id": new_expense_id(), "month": sel_month, "cost_type": a_kind,
                                       "category": a_type, "item": a_item.strip(),
                                       "vehicle_reg": a_reg if a_veh_needed else "",
                                       "amount": a_amt, "rate_1ph": a_r1, "rate_3ph": a_r3,
                                       "recurring": "1" if a_recurring else "0", "site": site_val, "end_month": ""}
                            if save_expenses(pd.concat([cur_df, pd.DataFrame([new_row])], ignore_index=True)):
                                st.session_state["exp_form_version"] += 1
                                _what = (f"Rs. {a_amt:,.0f}" if a_kind == "Fixed"
                                         else f"Rs. {a_r1:,.0f} per 1PH / Rs. {a_r3:,.0f} per 3PH")
                                st.success(f"✅ Added {a_type}: {_what} — {scope_label(site_val)}, "
                                           + ("every month from " if a_recurring else "") + f"{month_label(sel_month)}." + note)
                                st.rerun()


                # -- Breakdown: by category or by vehicle --------------------------------
                if summ["by_category"]:
                    with st.expander("Breakdown"):
                        _vt_types = vehicle_types()
                        _mrows = expenses_for_month(df_exp_all, sel_month)
                        veh_rows = _mrows[(_mrows["category"].isin(_vt_types))
                                          & (_mrows["vehicle_reg"].astype(str).str.strip() != "")]
                        _bk = (st.radio("Show", ["By category", "By vehicle"], horizontal=True, key="exp_breakdown",
                                        label_visibility="collapsed") if not veh_rows.empty else "By category")
                        if _bk == "By category":
                            cat_df = pd.DataFrame(summ["by_category"], columns=["Kind", "Category", "Type", "Month (Rs.)"])
                            cat_df["Per install (Rs.)"] = cat_df["Month (Rs.)"].apply(
                                lambda v: round(v / summ["installs"], 2) if summ["installs"] else None)
                            cat_df["Month (Rs.)"] = cat_df["Month (Rs.)"].round(0).astype(int)
                            cat_df["Share"] = cat_df["Month (Rs.)"].apply(
                                lambda v: f"{v / summ['total_cost'] * 100:.0f}%" if summ["total_cost"] else "—")
                            cat_df = cat_df.sort_values(["Kind", "Category", "Month (Rs.)"], ascending=[True, True, False])
                            render_scroll_table(cat_df)
                        else:
                            vt = veh_rows.pivot_table(index="vehicle_reg", columns="category", values="amount",
                                                      aggfunc="sum", fill_value=0)
                            vt = vt.loc[:, (vt != 0).any(axis=0)] if not vt.empty else vt
                            vt["Total"] = vt.sum(axis=1)
                            vt = vt.round(0).astype(int).sort_values("Total", ascending=False).reset_index()
                            render_scroll_table(vt.rename(columns={"vehicle_reg": "Vehicle"}))

        with sub_pl:
            if sub_pl.open:
                _n1ph, _n3ph = n1, n3
                _all = _n1ph + _n3ph
                _p1_new, _p1_old = INCENTIVE_UNIT_RATE_1PH, INCENTIVE_OLD_UNIT_RATE_1PH
                _p3_new, _p3_old = RATE_3PH_NEW, RATE_3PH_OLD
                _cm_rate, _ret, _gst, _split = CHECK_METER_RATE, RETENTION_PCT, GST_PCT, PRIMARY_SPLIT
                st.caption(f"1PH Rs. {_p1_new:,.0f} new / {_p1_old:,.0f} old · 3PH Rs. {_p3_new:,.0f} / {_p3_old:,.0f} · "
                           f"check meter Rs. {_cm_rate:,.0f} · GST {_gst * 100:.0f}% · retention {_ret * 100:.0f}% · "
                           f"{PARTNERS[0]} {_split * 100:.0f}% — change in Admin → Pricing")
                if _all == 0:
                    st.info(f"No installs recorded for {month_label(sel_month)} yet.")
                else:
                    if not summ["has_entries"]:
                        st.markdown('<div class="warn-box">No expenses entered for this month — profit is overstated.</div>',
                                    unsafe_allow_html=True)
                    _cpi = (summ["total_cost"] / _all) if summ["has_entries"] else None
                    bill = calculate_billing(_n1ph, _p1_new, INCENTIVE_FLAT_ADDON_1PH, slab_total=_all)
                    bill3 = calculate_billing(_n3ph, _p3_new, SURVEY_3PH, slab_total=_all)
                    _ncm = int(sum(month_check_meters(sel_month).values()))
                    ps = profit_sharing_summary(_n1ph, _cpi or 0.0, _p1_old, _p1_new,
                                                INCENTIVE_FLAT_ADDON_1PH, _ret, _gst, _split, installs_3ph=_n3ph,
                                                old_rate_3ph=_p3_old, new_rate_3ph=_p3_new,
                                                check_meters=_ncm, check_meter_rate=_cm_rate)
                    _invoice = bill["total_cost"] + bill3["total_cost"] + ps["check_meter_amount"]
                    render_stat_tiles([
                        ("rupee", fmt_rs(_invoice), "Billing", "Rs. before GST", "normal"),
                        ("wallet", fmt_rs(_cpi, 1), "Cost", "Rs./install", "normal"),
                        ("target", fmt_rs(ps["base_profit"] + ps["additional"]), "Profit", "Rs. pool", "normal"),
                        ("download", fmt_rs(_invoice * (1 - _ret - TDS_PCT)), "Net", "received", "normal"),
                    ])

                    sub_hdr("chart", "Pool")
                    _prow = lambda g, c, v: {"Group": g, "Component": c, "Amount (Rs.)": int(round(v))}
                    pool = pd.DataFrame([
                        _prow("Old base", "Old pricing base revenue", ps["old_base_revenue"]),
                        _prow("", f"Expense ({fmt_rs(_cpi, 2)} × {_all:,})", ps["expense_total"]),
                        _prow("", "Base profit", ps["base_profit"]),
                        _prow("Additional", "Price hike", ps["price_hike"]),
                        _prow("", "Tiered slab incentive", ps["tier_incentive"]),
                        _prow("", f"Check meters ({_ncm:,} × Rs. {_cm_rate:,.0f})", ps["check_meter_amount"]),
                        _prow("", "Additional total", ps["additional"]),
                        _prow("Held back", f"GST on old base ({_gst * 100:.0f}%)", ps["gst_old"]),
                        _prow("", "GST on additional", ps["gst_additional"]),
                        _prow("", f"Retention on old base ({_ret * 100:.0f}%, 90 days)", ps["retention"]),
                        _prow("", "Retention on additional", ps["retention_additional"]),
                    ])
                    render_scroll_table(pool)

                    sub_hdr("calendar", "Payment Schedule")
                    _y, _m = int(sel_month[:4]), int(sel_month[5:])
                    _inv_default = date(_y + (_m == 12), 1 if _m == 12 else _m + 1, 1)   # 1st of the next month
                    _inv_date = st.date_input("Invoice date", value=_inv_default, key=f"inc_inv_date_{sel_month}",
                                              format="DD/MM/YYYY")
                    _net_on = _inv_date + timedelta(days=NET_PAY_DAYS)
                    _gst_on = _inv_date + timedelta(days=GST_PAY_DAYS)
                    _ret_on = _inv_date + timedelta(days=RETENTION_DAYS)
                    _fmt_d = lambda d: d.strftime("%d.%m.%Y")
                    _gst_total = _invoice * GST_INVOICE_PCT
                    _gst_kept = _invoice * _gst
                    sched = pd.DataFrame([
                        {"Paid on": _fmt_d(_net_on), "What": f"Net — invoice less {_ret * 100:.0f}% retention and "
                                                             f"{TDS_PCT * 100:.0f}% TDS",
                         "Amount (Rs.)": round(_invoice * (1 - _ret - TDS_PCT))},
                        {"Paid on": _fmt_d(_gst_on), "What": f"GST {GST_INVOICE_PCT * 100:.0f}% in full",
                         "Amount (Rs.)": round(_gst_total)},
                        {"Paid on": "", "What": f"  of which to government ({(GST_INVOICE_PCT - _gst) * 100:.0f}%)",
                         "Amount (Rs.)": round(_gst_total - _gst_kept)},
                        {"Paid on": "", "What": f"  of which kept — ITC ({_gst * 100:.0f}%)",
                         "Amount (Rs.)": round(_gst_kept)},
                        {"Paid on": _fmt_d(_ret_on), "What": f"Retention released ({_ret * 100:.0f}%)",
                         "Amount (Rs.)": round(_invoice * _ret)},
                        {"Paid on": "—", "What": f"TDS {TDS_PCT * 100:.0f}% — claimed against income tax, not cash",
                         "Amount (Rs.)": round(_invoice * TDS_PCT)},
                    ])
                    render_scroll_table(sched)

                    sub_hdr("users", "Partners")
                    pw = ps["partners"].copy()
                    pw = pd.DataFrame({
                        "Partner": pw["Partner"],
                        f"Net {_fmt_d(_net_on)}": pw["Base Profit Share"] + pw["Additional (New Pricing)"],
                        f"GST {_fmt_d(_gst_on)}": pw["GST On Old Base"] + pw["GST On Additional"],
                        f"Retention {_fmt_d(_ret_on)}": pw["Retention (after 90 days)"],
                        "Total": pw["Grand Total"],
                    })
                    for c in pw.columns[1:]:
                        pw[c] = pw[c].round(0).astype(int)
                    pw = pd.concat([pw, pd.DataFrame([{"Partner": "TOTAL", **{c: int(pw[c].sum()) for c in pw.columns[1:]}}])],
                                   ignore_index=True)
                    render_scroll_table(pw)

                    lazy_download_button(
                        "📥 Download Excel (Incentive + Profit Sharing)",
                        lambda: build_incentive_workbook(sel_month, _n1ph, _cpi or 0.0, _p1_old, _ret, _gst, _split,
                                                         installs_3ph=_n3ph, new_rate=_p1_new,
                                                         old_rate_3ph=_p3_old, new_rate_3ph=_p3_new,
                                                         check_meters=_ncm, check_meter_rate=_cm_rate),
                        f"1Ph_Incentive_Profit_{sel_month}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        "inc_xlsx")




# ═══════════════════════════════════════════════════════════════════════════════
#  LEAD & LAG — the daily habits that drive installs (lead) and what they are
#  worth in installs, revenue and profit a month (lag)
# ═══════════════════════════════════════════════════════════════════════════════
def _ll_card(title: str, value: str, note: str, tone: str = "--ink-900", bg: str = "--surface-100") -> str:
    return (f'<div style="background:var({bg});border-radius:var(--radius-md);padding:11px;'
            f'display:flex;flex-direction:column;gap:4px;">'
            f'<div style="font-size:11px;font-weight:700;color:var(--ink-600);">{title}</div>'
            f'<div style="font-size:18px;font-weight:800;color:var({tone});">{value}</div>'
            f'<div style="font-size:11px;font-weight:600;color:var(--ink-600);">{note}</div></div>')


def _ll_grid(cards, columns: int = 2):
    st.markdown(f'<div style="display:grid;grid-template-columns:repeat({columns},minmax(0,1fr));'
                f'gap:var(--space-3);margin-bottom:var(--space-4);">{"".join(cards)}</div>',
                unsafe_allow_html=True)


def _ll_bars(rows):
    """rows = [(label, value_text, width_pct, tone_token, note)] — one bar each."""
    out = []
    for label, val, w, tone, note in rows:
        out.append(
            f'<div style="display:grid;grid-template-columns:92px 1fr 40px;gap:8px;align-items:center;">'
            f'<div style="font-size:11px;font-weight:700;color:var(--ink-600);">{label}'
            f'<div style="font-weight:600;font-size:10.5px;">{note}</div></div>'
            f'<div style="height:12px;border-radius:999px;background:var(--surface-200);overflow:hidden;">'
            f'<div style="width:{max(0, min(100, w)):.0f}%;height:100%;background:var({tone});"></div></div>'
            f'<div style="font-size:13px;font-weight:800;text-align:right;">{val}</div></div>')
    st.markdown(f'<div style="background:var(--surface-100);border-radius:var(--radius-md);padding:11px;'
                f'display:flex;flex-direction:column;gap:9px;margin-bottom:var(--space-4);">{"".join(out)}</div>',
                unsafe_allow_html=True)


def _ll_n(v, d: int = 1) -> str:
    return "—" if v is None or pd.isna(v) else f"{v:,.{d}f}"


def _ll_signed(v, d: int = 0, prefix: str = "") -> str:
    if v is None or pd.isna(v):
        return "—"
    sign = "+" if v >= 0 else "−"
    return f"{sign}{prefix}{abs(v):,.{d}f}"


def _ll_group_rows(days, key, team_days, month_days):
    """A comparison table, one row per supervisor / site."""
    rows = []
    for name, g in days.groupby(key):
        s = lead_lag_summary(g, team_days, month_days)
        rows.append({
            key.title(): name, "Installers": s["installers"],
            "On-time": f"{s['ontime_pct']:.0f}%" if s["ontime_pct"] is not None else "—",
            "Median start": _min_to_hhmm(s["median_start"]) or "—",
            "Per day now": f"{s['per_day']:.1f}", "Per day with": f"{s['per_day_both']:.1f}",
            "Month now": round(s["month_now"]), "Month with": round(s["month_both"]),
            "Gain / month": round(s["month_gain"]),
            "Gain / installer": round(s["per_inst_month_gain"]),
        })
    return pd.DataFrame(rows).sort_values("Gain / month", ascending=False) if rows else pd.DataFrame()


with tab_ll:
    if tab_ll.open:   # only the open tab runs (tabs are created with on_change="rerun")
        tab_action_bar("ll")
        _ll_days_all = lead_lag_days(install_log_prepared())
        if _ll_days_all.empty:
            st.info("No installs with times in the install log yet. Upload an MI file on the "
                    "Installs or Analytics tab and the lead and lag measures appear here.")
        else:
            _tgt_min = _hhmm_to_min(LL_START_TARGET)
            _last = max(_ll_days_all["date"])
            _first = min(_ll_days_all["date"])

            # -- Filters ----------------------------------------------------------
            sec_hdr("search", "Filters")
            _rng = st.date_input("Dates", value=(max(_first, _last.replace(day=1)), _last),
                                 min_value=_first, max_value=max(_last, today_ist()),
                                 format="DD/MM/YYYY", key="ll_dates")
            _d0, _d1 = date_range_bounds(_rng)
            _d0, _d1 = _d0 or _first, _d1 or _last
            _in_range = _ll_days_all[(_ll_days_all["date"] >= _d0) & (_ll_days_all["date"] <= _d1)]
            fc1, fc2 = st.columns(2)
            with fc1:
                _sites = ["All sites"] + sorted(_in_range["site"].unique(), key=str.upper)
                _site = st.selectbox("Site", _sites, key="ll_site")
            _scope = _in_range if _site == "All sites" else _in_range[_in_range["site"] == _site]
            with fc2:
                _sups = ["All supervisors"] + sorted(_scope["supervisor"].unique(), key=str.upper)
                _sup = st.selectbox("Supervisor", _sups, key="ll_sup")
            _grp = _scope if _sup == "All supervisors" else _scope[_scope["supervisor"] == _sup]
            _names = ["All installers"] + sorted(_grp["name"].astype(str).unique(), key=str.upper)
            _inst = st.selectbox("Installer", _names, key="ll_inst")
            if _inst != "All installers":
                _grp = _grp[_grp["name"].astype(str) == _inst]
            st.caption(f"Start = first install − that day's average time per install, on days with more than "
                       f"{LL_MIN_INSTALLS_FOR_START} installs · on time = started by {LL_START_TARGET} · "
                       f"target {LL_DAILY_TARGET} installs per installer-day")

            if _grp.empty:
                st.info("No installs for these filters.")
            else:
                # Per-month basis: the days the team at this site worked in the
                # period, scaled to this month's working days (Admin window,
                # less holidays).
                _team_days = int(_scope["date"].nunique())
                _all_days = int(_in_range["date"].nunique())
                _month_days = working_days_in_month(_d1.year, _d1.month)
                S = lead_lag_summary(_grp, _team_days, _month_days)

                # -- Lag hero ----------------------------------------------------
                _pct = (S["month_gain"] / S["month_now"] * 100) if S["month_now"] else 0
                _who = _inst if _inst != "All installers" else (_sup if _sup != "All supervisors" else _site)
                st.markdown(f"""
                <div style="border-radius:var(--radius-lg);padding:var(--space-6);margin-bottom:var(--space-5);
                    background:linear-gradient(135deg,var(--brand-500),var(--brand-700));color:var(--on-brand);
                    display:flex;flex-direction:column;gap:4px;">
                  <div style="font-size:11px;font-weight:700;opacity:0.92;letter-spacing:0.3px;">
                    LAG · INSTALLS PER MONTH · {_who.upper()}</div>
                  <div style="font-size:26px;font-weight:800;letter-spacing:-0.5px;">
                    {S['month_now']:,.0f} &rarr; {S['month_both']:,.0f}</div>
                  <div style="font-size:11px;font-weight:600;opacity:0.95;">Now &rarr; with both lead measures met ·
                    {_ll_signed(S['month_gain'])} installs a month ({_ll_signed(_pct)}%) ·
                    {S['installers']} installer(s), {S['idays']} installer-days, {S['installs']:,} installs</div>
                </div>""", unsafe_allow_html=True)

                # -- Lead scorecards --------------------------------------------
                _ot = S["ontime_pct"]
                render_stat_tiles([
                    ("clock", f"{_ot:.0f}%" if _ot is not None else "—", "On-time start",
                     f"Target {LL_ONTIME_TARGET_PCT}%",
                     "danger" if _ot is not None and _ot < LL_ONTIME_TARGET_PCT else "normal"),
                    ("clock", _min_to_hhmm(S["median_start"]) or "—", "Median start", f"Target {LL_START_TARGET}",
                     "danger" if S["median_start"] is not None and S["median_start"] > _tgt_min else "normal"),
                    ("bolt", f"{S['per_day']:.1f}", "Per installer-day", f"Target {LL_DAILY_TARGET}",
                     "danger" if S["per_day"] < LL_DAILY_TARGET else "normal"),
                ])

                # Chart: each day's measured installer-days by start band.
                _sd = _chart_df_starts(_grp, _tgt_min)
                if not _sd.empty:
                    _sdays = sorted(_sd["Day"].unique())
                    _c0 = _d0
                    if (_d1 - _d0).days >= 31:
                        _c0 = _d1 - timedelta(days=30)
                        _sd = _sd[_sd["Day"] >= pd.Timestamp(_c0)]
                    show_chart(chart_starts(_sd, chart_days(_c0, _d1)), key="ch_ll_starts")

                # -- Lead 1: in the field by the start time ----------------------
                sec_hdr("clock", f"Lead 1 · In the field by {LL_START_TARGET}")
                _m = _grp[_grp["measured"]]
                if _m.empty:
                    st.info(f"No day here had more than {LL_MIN_INSTALLS_FOR_START} installs, so no start time "
                            "could be worked out.")
                else:
                    sub_hdr("chart", "Installs per installer-day, by start time")
                    _edges = [-1e9, _tgt_min, _tgt_min + 30, _tgt_min + 60, _tgt_min + 90, 1e9]
                    _labels = [f"By {LL_START_TARGET}",
                               f"{_min_to_hhmm(_tgt_min)}–{_min_to_hhmm(_tgt_min + 30)}",
                               f"{_min_to_hhmm(_tgt_min + 30)}–{_min_to_hhmm(_tgt_min + 60)}",
                               f"{_min_to_hhmm(_tgt_min + 60)}–{_min_to_hhmm(_tgt_min + 90)}",
                               f"After {_min_to_hhmm(_tgt_min + 90)}"]
                    _b = pd.cut(_m["start"], _edges, labels=_labels, right=True)
                    _bk = _m.groupby(_b, observed=False)["n"].agg(["mean", "size"])
                    _top = max(_bk["mean"].max(), 1)
                    _ll_bars([
                        (lab, _ll_n(r["mean"]) if r["size"] else "—", (r["mean"] / _top * 100) if r["size"] else 0,
                         "--brand-500" if i == 0 else ("--warning-700" if i < 3 else "--danger-700"),
                         f"{int(r['size'])} day(s)")
                        for i, (lab, r) in enumerate(_bk.iterrows())])
                    _on, _late_d = _m[_m["on_time"] == True], _m[_m["on_time"] == False]  # noqa: E712
                    _g1 = S["per_day_start"] - S["per_day"]
                    _ll_grid([
                        _ll_card("Now", f"{S['per_day']:.1f} / day",
                                 f"Starts {_ll_n(S['avg_late'], 0)} min after {LL_START_TARGET} on average"),
                        _ll_card(f"Starting by {LL_START_TARGET}", f"{S['per_day_start']:.1f} / day",
                                 f"{_ll_signed(_g1, 1)} a day · {_ll_signed(_g1 * S['idays'] / max(S['installers'], 1) * _month_days / max(_team_days, 1))} per installer a month",
                                 "--brand-700", "--brand-050"),
                        _ll_card(f"Actual: days started by {LL_START_TARGET}",
                                 f"{_on['n'].mean():.1f} / day" if len(_on) else "—", f"{len(_on)} installer-day(s)"),
                        _ll_card("Actual: days started later",
                                 f"{_late_d['n'].mean():.1f} / day" if len(_late_d) else "—",
                                 f"{len(_late_d)} installer-day(s)"),
                    ])
                    st.caption(f"Starting on time adds the late minutes ÷ that day's own time per install "
                               f"({_ll_n(S['avg_min'])} min on average here). {S['idays'] - S['measured']} of "
                               f"{S['idays']} installer-days had {LL_MIN_INSTALLS_FOR_START} installs or fewer — "
                               "no start time for those, and no start-time gain counted.")

                # -- Lead 2: installs per installer per day ----------------------
                sec_hdr("bolt", "Lead 2 · Installs per installer per day")
                _bands = [("Under 10", _grp["n"] < 10, "--danger-700"),
                          ("10–14", (_grp["n"] >= 10) & (_grp["n"] < 15), "--warning-700"),
                          (f"15–{LL_DAILY_TARGET - 1}", (_grp["n"] >= 15) & (_grp["n"] < LL_DAILY_TARGET), "--warning-700"),
                          (f"{LL_DAILY_TARGET}+", _grp["n"] >= LL_DAILY_TARGET, "--success-700")]
                _ll_grid([_ll_card(lab, f"{int(mask.sum())}", "installer-days", tone) for lab, mask, tone in _bands], 4)
                _g2 = float(_grp["n"].clip(lower=LL_DAILY_TARGET).mean()) - S["per_day"]
                _ll_grid([
                    _ll_card("Now", f"{S['per_day']:.1f} / day",
                             f"{S['below_target']} of {S['idays']} days under {LL_DAILY_TARGET}"),
                    _ll_card(f"Every day at {LL_DAILY_TARGET}+", f"{S['per_day'] + _g2:.1f} / day",
                             f"{_ll_signed(_g2, 1)} a day · {_ll_signed(_g2 * S['idays'] / max(S['installers'], 1) * _month_days / max(_team_days, 1))} per installer a month",
                             "--brand-700", "--brand-050"),
                ])

                # -- Now vs with ----------------------------------------------
                sec_hdr("target", "Now vs with lead measures")
                render_scroll_table(pd.DataFrame([
                    {"Measure": "Per installer-day", "Now": f"{S['per_day']:.1f}",
                     f"Start by {LL_START_TARGET}": f"{S['per_day_start']:.1f}", "Both leads": f"{S['per_day_both']:.1f}",
                     "Gain": _ll_signed(S['per_day_both'] - S['per_day'], 1)},
                    {"Measure": "Per installer-month", "Now": f"{S['per_inst_month_now']:,.0f}",
                     f"Start by {LL_START_TARGET}": f"{S['month_start'] / max(S['installers'], 1):,.0f}",
                     "Both leads": f"{S['per_inst_month_both']:,.0f}", "Gain": _ll_signed(S['per_inst_month_gain'])},
                    {"Measure": "Installs per month", "Now": f"{S['month_now']:,.0f}",
                     f"Start by {LL_START_TARGET}": f"{S['month_start']:,.0f}", "Both leads": f"{S['month_both']:,.0f}",
                     "Gain": _ll_signed(S['month_gain'])},
                    {"Measure": "On-time starts", "Now": f"{_ot:.0f}%" if _ot is not None else "—",
                     f"Start by {LL_START_TARGET}": "100%", "Both leads": "100%",
                     "Gain": _ll_signed(100 - _ot, 0) + " pts" if _ot is not None else "—"},
                ]))
                st.caption(f"Both leads = starting by {LL_START_TARGET}, then at least {LL_DAILY_TARGET} a day — "
                           f"counted once, not added together. A month = {_month_days} working days "
                           f"({month_label(month_key(_d1))}); the period's {_team_days} worked day(s) are scaled to it, "
                           "so days an installer was absent count as they did.")

                # -- By supervisor / site ---------------------------------------
                if _inst == "All installers":
                    sec_hdr("users", "By supervisor")
                    # Filled further down, once the month's costs are known, so the
                    # profit columns sit in this one table (no second By supervisor).
                    _sup_box = st.container()
                    _sup_tbl = _ll_group_rows(_grp, "supervisor", _team_days, _month_days)
                    if _site == "All sites":
                        sec_hdr("pin", "By site")
                        _site_rows = []
                        for _sn, _sg in _grp.groupby("site"):
                            _site_rows.append(_ll_group_rows(_sg.assign(site=_sn), "site",
                                                             int(_in_range.loc[_in_range["site"] == _sn, "date"].nunique()),
                                                             _month_days))
                        render_scroll_table(pd.concat(_site_rows).sort_values("Gain / month", ascending=False))

                # -- By installer ----------------------------------------------
                sec_hdr("list", "By installer · biggest gain first")
                _irows = []
                for _iid, _ig in _grp.groupby("installer_id"):
                    _s = lead_lag_summary(_ig, _team_days, _month_days)
                    _irows.append({
                        "Installer": _ig["name"].iloc[0], "Supervisor": _ig["supervisor"].iloc[0],
                        "Days": _s["idays"], "Days timed": _s["measured"],
                        "On-time": f"{_s['ontime_pct']:.0f}%" if _s["ontime_pct"] is not None else "—",
                        "Median start": _min_to_hhmm(_s["median_start"]) or "—",
                        "Late (min)": round(_s["avg_late"]) if _s["avg_late"] is not None else "—",
                        "Min / install": f"{_s['avg_min']:.1f}" if _s["avg_min"] is not None else "—",
                        "Per day now": f"{_s['per_day']:.1f}", "Per day with": f"{_s['per_day_both']:.1f}",
                        "Month now": round(_s["month_now"]), "Month with": round(_s["month_both"]),
                        "Gain / month": round(_s["month_gain"]),
                    })
                render_scroll_table(pd.DataFrame(_irows).sort_values("Gain / month", ascending=False))

                # -- Day by day ------------------------------------------------
                _day_exp = st.expander("Day by day")
                _drows = []
                for _dd, _dg in _grp.groupby("date"):
                    _dm = _dg[_dg["measured"]]
                    _drows.append({
                        "Date": _dd.strftime("%d %b"), "Installers": int(_dg["installer_id"].nunique()),
                        "Installs": int(_dg["n"].sum()), "Per installer": f"{_dg['n'].mean():.1f}",
                        "On-time": f"{_dm['on_time'].mean() * 100:.0f}%" if len(_dm) else "—",
                        "Median start": _min_to_hhmm(_dm["start"].median()) if len(_dm) else "—",
                        "With leads": round(float(_dg["with_both"].sum())),
                    })
                with _day_exp:
                    render_scroll_table(pd.DataFrame(_drows))

                # -- Commercial impact -----------------------------------------
                sec_hdr("rupee", "Commercial impact · per month")
                _df_exp = load_expenses()
                _cm, _es = None, None
                _try = month_key(_d1)
                for _ in range(3):           # this month's costs, else the latest of the two before
                    _n1m, _n3m = month_installs(df_installations_master, _try)
                    _e = expense_summary(_df_exp, _try, _n1m, _n3m)
                    if _e["has_entries"] or _es is None:
                        _cm, _es = _try, _e
                    if _e["has_entries"]:
                        break
                    _try = prev_month_key(_try)
                if not _es["has_entries"]:
                    st.info("No costs entered in Money → Costs for this month or the two before it, so cost and "
                            "profit can't be worked out yet. Revenue is shown below.")
                _cb = site_cost_breakdown(_df_exp, _cm)
                if _site == "All sites":
                    _fixed_scope = float(_es["fixed_total"])
                else:
                    _fixed_scope = next((float(x["fixed"]) for x in _cb["sites"]
                                         if _loc_key(x["site"]) == _loc_key(_site)), 0.0)
                _scope_s = lead_lag_summary(_scope, _team_days, _month_days)
                _proj_s = lead_lag_summary(_in_range, _all_days, _month_days)
                # The group carries its share of the scope's fixed cost (by
                # installs now); that amount stays put as installs rise.
                _fixed_grp = (_fixed_scope * S["month_now"] / _scope_s["month_now"]) if _scope_s["month_now"] else 0.0
                M = lead_lag_money(S["month_now"], S["month_both"], S["share3"], _fixed_grp,
                                   _cb["rate1"], _cb["rate3"], _proj_s["month_now"], _proj_s["share3"])
                _cards = [_ll_card("Revenue", f"Rs. {M['rev_now']:,.0f}",
                                   f"with leads Rs. {M['rev_with']:,.0f} · {_ll_signed(M['rev_with'] - M['rev_now'], 0, 'Rs. ')}")]
                if _es["has_entries"]:
                    _cards += [
                        _ll_card("Cost per install", f"Rs. {_ll_n(M['cpi_now'])}",
                                 f"with leads Rs. {_ll_n(M['cpi_with'])} · "
                                 f"{_ll_signed((M['cpi_with'] or 0) - (M['cpi_now'] or 0), 1, 'Rs. ')}"),
                        _ll_card("Profit", f"Rs. {M['profit_now']:,.0f}",
                                 f"with leads Rs. {M['profit_with']:,.0f} · "
                                 f"{_ll_signed(M['profit_with'] - M['profit_now'], 0, 'Rs. ')}",
                                 "--danger-700" if M["profit_now"] < 0 else "--ink-900"),
                        _ll_card("Profit per install", f"Rs. {_ll_n(M['ppi_now'])}",
                                 f"with leads Rs. {_ll_n(M['ppi_with'])} · "
                                 f"{_ll_signed((M['ppi_with'] or 0) - (M['ppi_now'] or 0), 1, 'Rs. ')}"),
                    ]
                _ll_grid(_cards)
                st.caption(f"Revenue uses the Admin → Pricing prices and the slab incentive on the project's whole "
                           f"month ({_proj_s['month_now']:,.0f} installs now at this pace), before GST. Costs are "
                           f"{month_label(_cm)}'s from Money → Costs: fixed Rs. {_fixed_grp:,.0f} a month for "
                           f"this selection stays the same; variable Rs. {_cb['rate1']:,.1f} (1PH) / "
                           f"Rs. {_cb['rate3']:,.1f} (3PH) per install grows with installs.")

                if _inst == "All installers":
                    if _sup == "All supervisors" and _es["has_entries"] and not _sup_tbl.empty:
                        _mrows = {}
                        for _sn, _sg in _grp.groupby("supervisor"):
                            _ss = lead_lag_summary(_sg, _team_days, _month_days)
                            _fx = (_fixed_scope * _ss["month_now"] / _scope_s["month_now"]) if _scope_s["month_now"] else 0.0
                            _mm = lead_lag_money(_ss["month_now"], _ss["month_both"], _ss["share3"], _fx,
                                                 _cb["rate1"], _cb["rate3"], _proj_s["month_now"], _proj_s["share3"])
                            _mrows[_sn] = {"Cost / install now": _ll_n(_mm["cpi_now"]),
                                           "Profit now": round(_mm["profit_now"]),
                                           "Profit gain": round(_mm["profit_with"] - _mm["profit_now"])}
                        for _c in ("Cost / install now", "Profit now", "Profit gain"):
                            _sup_tbl[_c] = _sup_tbl["Supervisor"].map(lambda n_, c_=_c: _mrows.get(n_, {}).get(c_, "—"))
                    with _sup_box:
                        render_scroll_table(_sup_tbl)

            # -- Targets ----------------------------------------------------------
            with st.expander("Targets"):
                with st.form("ll_targets"):
                    tc1, tc2, tc3 = st.columns(3)
                    with tc1:
                        _t_start = st.time_input("In the field by", value=dtime(int(_tgt_min) // 60, int(_tgt_min) % 60),
                                                 step=900, key="ll_t_start")
                    with tc2:
                        _t_daily = st.number_input("Installs / installer-day", min_value=1, max_value=60,
                                                   value=LL_DAILY_TARGET, step=1, key="ll_t_daily")
                    with tc3:
                        _t_ot = st.number_input("On-time days %", min_value=1, max_value=100,
                                                value=LL_ONTIME_TARGET_PCT, step=5, key="ll_t_ot")
                    if st.form_submit_button("Save targets", width="stretch"):
                        if save_settings({"ll_start_time": _t_start.strftime("%H:%M"),
                                          "ll_daily_target": int(_t_daily), "ll_ontime_target_pct": int(_t_ot)}):
                            st.success("✅ Targets saved.")
                            st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
#  LIAISONING — installs by section code, mapped to linemen, and what's payable
# ═══════════════════════════════════════════════════════════════════════════════
with tab_liaison:
    if tab_liaison.open:   # only the open tab runs (tabs are created with on_change="rerun")
        tab_action_bar("liaison")
        df_map_l = load_liaisoning()

        # Every section name known anywhere: Admin locations, install data, mappings.
        _log_l = install_log_prepared()
        _install_secs = (sorted({x for x in _log_l["_site"].unique() if x and x != "Unspecified"})
                         if not _log_l.empty and "_site" in _log_l.columns else [])
        _sec_by_key = {}
        for _s in list(_install_secs) + list(active_locs) + list(df_map_l["location"]):
            _s = str(_s).strip()
            if _s and _s.lower() != "nan" and section_key(_s) not in _sec_by_key:
                _sec_by_key[section_key(_s)] = _s
        known_secs = sorted(_sec_by_key.values(), key=str.upper)

        # -- Move older sheets to the new layout once, keeping every row ---------
        # Adds the designation / phone columns, tidies spacing in names, and
        # gives each lineman and section a single spelling.
        if not st.session_state.get("_liaison_migrated") and liaisoning_needs_migration(_sec_by_key):
            st.session_state["_liaison_migrated"] = True
            _raw_l = get_data("Liaisoning")
            _mig = liaisoning_frame(_raw_l, _sec_by_key)
            if len(_mig) == len(_raw_l) and safe_update("Liaisoning", _mig):
                st.toast(f"Lineman list moved to the new format — all {len(_mig)} row(s) kept.", icon="✅")
                df_map_l = load_liaisoning()

        def _liaison_section_picker(key: str, guess: str = "") -> str:
            """Pick a section from the known list, or type one that isn't there.
            A typed name close to a known one (case, spacing or a spelling slip)
            uses the known one unless told it's a different section."""
            NEW = "➕ Not in the list — type the name"
            opts = known_secs + [NEW]
            idx = (known_secs.index(guess) if guess in known_secs
                   else (len(opts) - 1 if guess else None))
            pick = st.selectbox("Section / Location", opts, index=idx, key=f"{key}_pick",
                                placeholder="Choose the section")
            if pick is None:
                st.markdown('<div class="warn-box">Which section is this list for? Choose it above, '
                            'or pick “Not in the list” to type it.</div>', unsafe_allow_html=True)
                return ""
            if pick != NEW:
                return pick
            typed = " ".join(st.text_input("Section / location name", value=guess, key=f"{key}_new",
                                           placeholder="e.g. Chittinagar").split())
            if not typed:
                return ""
            match, _ = closest_match(typed, known_secs, key=section_key, cutoff=0.8)
            if match:
                if st.checkbox(f"Keep “{typed}” as a separate section (it looks like “{match}”)",
                               key=f"{key}_sep"):
                    return typed
                st.markdown(f'<div class="info-box">“{typed}” matches the existing section '
                            f'<b>{match}</b> — saved under that name.</div>', unsafe_allow_html=True)
                return match
            return typed

        # -- Filters ---------------------------------------------------------------
        _today_l = today_ist()
        l_month_opts = recent_month_keys(_today_l)
        fc1, fc2 = st.columns([1, 2])
        with fc1:
            l_month = st.selectbox("Month", l_month_opts, index=l_month_opts.index(month_key(_today_l)),
                                   format_func=month_label, key="liaison_month")
        lt_all = liaisoning_table(l_month)
        # One entry per section however it's spelt; the install data's spelling wins.
        _f_secs = {}
        for _s in list(lt_all["location"]) + known_secs:
            _s = str(_s).strip()
            if _s and _s.lower() != "nan":
                _f_secs.setdefault(section_key(_s), _s)
        sec_filter_opts = sorted(_f_secs.values(), key=str.upper)
        if "liaison_secs" in st.session_state:
            st.session_state["liaison_secs"] = [x for x in st.session_state["liaison_secs"] if x in sec_filter_opts]
        with fc2:
            l_secs = st.multiselect("Section / Location", sec_filter_opts, key="liaison_secs",
                                    placeholder="All sections")
        lt = lt_all
        if l_secs:
            _keys = {section_key(x) for x in l_secs}
            lt = lt_all[lt_all["location"].apply(section_key).isin(_keys)].reset_index(drop=True)
        _scope = ", ".join(l_secs) if l_secs else "All sections"

        sec_hdr("rupee", f"Liaisoning — {month_label(l_month)}")
        if lt.empty:
            st.info("No installs with a Consumer No recorded for this month yet.")
        else:
            mapped = lt[lt["lineman"] != ""]
            unmapped = lt[lt["lineman"] == ""]
            worked_unmapped = unmapped[unmapped["installs"] > 0]
            render_stat_tiles([
                ("bolt", f"{int(lt['installs'].sum()):,}", "Installs", "in month", "normal"),
                ("pin", f"{int((mapped['installs'] > 0).sum()):,}", "Codes", "worked", "normal"),
                ("users", f"{mapped['lineman'].nunique():,}", "Linemen", "mapped", "normal"),
                ("rupee", f"{lt['payable'].sum():,.0f}", "Payable", "Rs.", "normal"),
            ])
            if not worked_unmapped.empty:
                st.markdown(
                    f'<div class="warn-box">{len(worked_unmapped)} section code(s) with '
                    f'{int(worked_unmapped["installs"].sum()):,} install(s) have no lineman yet — '
                    f'they are listed under “All section codes” and are not counted in the payable.</div>',
                    unsafe_allow_html=True)

            # -- Payable per lineman, with the section-code breakup ---------------
            if not mapped.empty:
                sub_hdr("users", "Payable By Lineman")
                man_opts = sorted(set(mapped["lineman"]), key=str.upper)
                if "liaison_men" in st.session_state:
                    st.session_state["liaison_men"] = [x for x in st.session_state["liaison_men"] if x in man_opts]
                pc1, pc2 = st.columns([2, 1])
                with pc1:
                    l_men = st.multiselect("Lineman", man_opts, key="liaison_men", placeholder="All linemen")
                with pc2:
                    show_zero = st.toggle("Show codes with no installs", value=False, key="liaison_zero")
                pm = mapped[mapped["lineman"].isin(l_men)] if l_men else mapped

                # Summary — includes linemen with no installs: a zero is itself
                # information when checking who to pay.
                def _first(x):
                    x = [v for v in x if str(v).strip()]
                    return x[0] if x else ""
                summ = pm.groupby("lineman").agg(
                    Designation=("designation", _first), Phone=("phone", _first),
                    Sections=("location", lambda x: ", ".join(sorted(set(x), key=str.upper))),
                    Codes=("section_code", "nunique"),
                    Worked=("installs", lambda x: int((x > 0).sum())),
                    Installs=("installs", "sum"), Payable=("payable", "sum")).reset_index()
                summ["Codes Worked"] = summ["Worked"].astype(str) + " / " + summ["Codes"].astype(str)
                summ["Installs"] = summ["Installs"].astype(int)
                summ["Payable"] = summ["Payable"].round(0).astype(int)
                summ = summ.sort_values(["Payable", "lineman"], ascending=[False, True])
                order = list(summ["lineman"])
                summ_disp = summ.rename(columns={"lineman": "Lineman", "Payable": "Payable (Rs.)"})[
                    ["Lineman", "Installs", "Payable (Rs.)", "Codes Worked", "Sections", "Designation", "Phone"]]
                summ_disp = pd.concat([summ_disp, pd.DataFrame([{
                    "Lineman": "TOTAL", "Designation": "", "Phone": "", "Sections": "",
                    "Codes Worked": f"{int(summ['Worked'].sum())} / {int(summ['Codes'].sum())}",
                    "Installs": int(summ["Installs"].sum()),
                    "Payable (Rs.)": int(summ["Payable"].sum())}])], ignore_index=True)
                for _c in ("Designation", "Phone"):
                    if not summ_disp[_c].astype(str).str.strip().any():
                        summ_disp = summ_disp.drop(columns=_c)
                render_scroll_table(summ_disp)     # the TOTAL row is shaded by the table itself

                # Breakup: each lineman's section codes, a total under each, and a
                # grand total for whatever the filters cover.
                rows_b, kinds = [], []
                for man in order:
                    g = pm[pm["lineman"] == man].sort_values(["location", "section_code"])
                    shown = g if show_zero else g[g["installs"] > 0]
                    first = True
                    for _, r in shown.iterrows():
                        rows_b.append({"Lineman": man if first else "", "Section": r["location"],
                                       "Section Code": r["section_code"], "Installs": int(r["installs"]),
                                       "Rate (Rs.)": f"{r['rate']:,.0f}", "Payable (Rs.)": int(round(r["payable"]))})
                        kinds.append("row")
                        first = False
                    rows_b.append({"Lineman": f"{man} — Total" if not shown.empty else f"{man} — no installs",
                                   "Section": "", "Section Code": f"{int((g['installs'] > 0).sum())} code(s)",
                                   "Installs": int(g["installs"].sum()), "Rate (Rs.)": "",
                                   "Payable (Rs.)": int(round(g["payable"].sum()))})
                    kinds.append("sub")
                rows_b.append({"Lineman": "TOTAL", "Section": _scope, "Section Code": "",
                               "Installs": int(pm["installs"].sum()), "Rate (Rs.)": "",
                               "Payable (Rs.)": int(round(pm["payable"].sum()))})
                kinds.append("total")
                # Money next to the name, so it's visible on a phone without scrolling.
                breakup = pd.DataFrame(rows_b, columns=["Lineman", "Section Code", "Installs", "Payable (Rs.)",
                                                        "Rate (Rs.)", "Section"])
                sub_hdr("pin", "Breakup By Section Code")
                render_scroll_table(breakup, row_classes=[{"sub": "sub", "total": "agg"}.get(k, "") for k in kinds])
                st.markdown(
                    f'<div class="info-box"><b>Total — {month_label(l_month)} · {_scope}'
                    + (f' · {len(l_men)} selected lineman' + ('' if len(l_men) == 1 else 'en') if l_men else '')
                    + f':</b> {int(pm["installs"].sum()):,} install(s) · '
                    f'<b>Rs. {pm["payable"].sum():,.0f}</b></div>', unsafe_allow_html=True)
                _title_l = (f"Liaisoning Payable — {month_label(l_month)} · {_scope}\n"
                            f"{int(pm['installs'].sum()):,} install(s) · Rs. {pm['payable'].sum():,.0f}")
                dc1, dc2, dc3 = st.columns(3)
                with dc1:
                    download_image_button(summ_disp, f"Liaisoning_{l_month}.png", key="dl_img_liaison",
                                          title=_title_l, label="📷 Summary Image")
                with dc2:
                    download_image_button(breakup, f"Liaisoning_Breakup_{l_month}.png", key="dl_img_liaison_bk",
                                          title=_title_l, label="📷 Breakup Image")
                with dc3:
                    download_button("📥 Breakup CSV", data=breakup.to_csv(index=False).encode("utf-8"),
                                       file_name=f"liaisoning_breakup_{l_month}.csv", mime="text/csv",
                                       width="stretch", key="liaison_bk_csv", on_click="ignore")

            # -- Every section code, mapped or not ----------------------------------
            with st.expander(f"All section codes ({len(lt)}) — including ones with no lineman"):
                detail = lt.rename(columns={"location": "Section", "section_code": "Section Code",
                                            "installs": "Installs", "lineman": "Lineman",
                                            "rate": "Rate (Rs.)", "payable": "Payable (Rs.)"})[
                    ["Section", "Section Code", "Installs", "Lineman", "Rate (Rs.)", "Payable (Rs.)"]].copy()
                detail["Lineman"] = detail["Lineman"].replace("", "— not mapped —")
                detail["Installs"] = detail["Installs"].astype(int)
                detail["Payable (Rs.)"] = detail["Payable (Rs.)"].round(0).astype(int)
                render_scroll_table(detail)
                download_button("📥 Download CSV", data=detail.to_csv(index=False).encode("utf-8"),
                                   file_name=f"liaisoning_{l_month}.csv", mime="text/csv",
                                   width="stretch", key="liaison_csv", on_click="ignore")

        # -- Mappings that matched nothing ---------------------------------------
        # A mapping with no installs is normal early in the month, but a section
        # name that appears NOWHERE in the install data is a spelling problem.
        _map_all = df_map_l
        if l_secs:
            _map_all = _map_all[_map_all["location"].apply(section_key).isin({section_key(x) for x in l_secs})]
        if not _map_all.empty:
            _counts_all = month_section_counts(l_month)
            _data_keys = {section_key(x) for x in _counts_all["location"]} if not _counts_all.empty else set()
            _bad = [r for r in _map_all.itertuples() if section_key(r.location) not in _data_keys]
            if _bad and _data_keys:
                bad_names = sorted({r.location for r in _bad}, key=str.upper)
                st.markdown(
                    f'<div class="warn-box">Section name(s) {", ".join(bad_names)} don\'t appear in '
                    f'{month_label(l_month)}\'s install data (it has: '
                    f'{", ".join(sorted(set(_counts_all["location"]), key=str.upper))}). '
                    f'If that\'s a spelling difference, fix it under Current Mappings.</div>',
                    unsafe_allow_html=True)

        # ══ Add linemen: upload a list, or enter by hand ═════════════════════════
        st.divider()
        sec_hdr("plus", "Add Linemen & Section Codes")
        if "liaison_form_version" not in st.session_state:
            st.session_state["liaison_form_version"] = 0
        lv = st.session_state["liaison_form_version"]
        known_linemen = sorted({x for x in df_map_l["lineman"] if x}, key=str.upper)
        _rates = df_map_l.loc[df_map_l["rate"] > 0, "rate"]
        _common_rate = float(_rates.mode().iloc[0]) if not _rates.empty else 0.0
        add_mode = st.segmented_control("How", ["📤 Upload list", "✍️ Enter manually"],
                                        default="📤 Upload list", key="liaison_add_mode",
                                        label_visibility="collapsed") or "📤 Upload list"

        if add_mode == "📤 Upload list":
            st.markdown('<div class="info-box">Upload the section office staff list (Excel or CSV) with a '
                        '<b>NAME</b> and a <b>ROUTE CODES</b> column. Names are matched to linemen already '
                        'saved, ignoring capitals, dots and spacing, and small spelling differences are '
                        'flagged so one person isn\'t saved twice.</div>', unsafe_allow_html=True)
            up_l = st.file_uploader("Linemen list", type=["xlsx", "csv"], key=f"liaison_up_{lv}",
                                    label_visibility="collapsed")
            if up_l is not None:
                _ub = up_l.getvalue()
                _uh = hashlib.md5(_ub).hexdigest()[:10]
                _cache = st.session_state.get("_liaison_upload")
                if not _cache or _cache[0] != _uh:
                    try:
                        _cache = (_uh, staff_list_sheets(_ub, up_l.name))
                    except Exception as e:
                        _cache = (_uh, {})
                        st.error(f"❌ Couldn't read that file ({e}).")
                    st.session_state["_liaison_upload"] = _cache
                sheets_l = _cache[1]
                if not sheets_l:
                    st.error("❌ No sheet in this file has both a NAME column and a ROUTE CODES / SECTION CODES column.")
                else:
                    sh_names = list(sheets_l)
                    if len(sh_names) > 1:
                        u_sheet = st.selectbox("Sheet", sh_names, key=f"liaison_sheet_{lv}_{_uh}",
                                               help="This file has more than one linemen list — pick the current one.")
                    else:
                        u_sheet = sh_names[0]
                    _rows = sheets_l[u_sheet]
                    staff = parse_staff_rows(_rows)
                    _guess = guess_section(staff_list_title(_rows), known_secs)
                    uc1, uc2 = st.columns(2)
                    with uc1:
                        u_sec = _liaison_section_picker(f"liaison_usec_{lv}_{_uh}_{u_sheet}", _guess)
                    with uc2:
                        u_rate = st.number_input("Rate per install for new linemen (Rs.)", min_value=0.0,
                                                 step=1.0, value=_common_rate, key=f"liaison_urate_{lv}_{_uh}")
                    if u_sec:
                        _sk = section_key(u_sec)
                        in_sec = df_map_l[df_map_l["location"].apply(section_key) == _sk]
                        code_owner = dict(zip(in_sec["section_code"], in_sec["lineman"]))
                        prev = []
                        for r in staff.itertuples():
                            match, how = closest_match(r.name, known_linemen)
                            name = match or r.name
                            mine = df_map_l[df_map_l["lineman"].apply(lineman_key) == lineman_key(name)]
                            rate = float(mine["rate"].iloc[0]) if not mine.empty and mine["rate"].iloc[0] > 0 else u_rate
                            notes = []
                            if how == "spelling":
                                notes.append(f"File has “{r.name}” — matched to saved lineman “{match}”")
                            elif how == "exact" and match != r.name:
                                notes.append(f"Same as saved “{match}” (capitals/spacing differ)")
                            elif how == "exact":
                                notes.append("Already saved")
                            elif how is None:
                                notes.append("New lineman")
                            if r.skipped:
                                notes.append("Skipped (not a code): " + ", ".join(r.skipped))
                            if not r.codes:
                                notes.append("No section codes — not imported")
                            if r.phone and len(_re.sub(r"\D", "", r.phone)) != 10:
                                notes.append(f"Check phone {r.phone}")
                            prev.append({"Import": bool(r.codes), "Lineman": name, "Designation": r.designation,
                                         "Phone": r.phone, "Section Codes": ", ".join(r.codes),
                                         "Rate (Rs.)": rate, "Check": " · ".join(notes)})
                        prev_df = pd.DataFrame(prev, columns=["Import", "Lineman", "Designation", "Phone",
                                                              "Section Codes", "Rate (Rs.)", "Check"])
                        st.caption(f"{len(prev_df)} name(s) in {u_sheet} · edit anything below before saving. "
                                   "Changing a matched name back to the file's spelling saves it as a separate lineman.")
                        ed = st.data_editor(
                            prev_df, width="stretch", hide_index=True,
                            key=f"liaison_prev_{lv}_{_uh}_{u_sheet}_{_sk}",
                            disabled=["Check"],
                            column_config={
                                "Import": st.column_config.CheckboxColumn(width="small"),
                                "Rate (Rs.)": st.column_config.NumberColumn(min_value=0.0, step=1.0, format="%.0f"),
                                "Section Codes": st.column_config.TextColumn(help="Two digits each, comma separated"),
                                "Check": st.column_config.TextColumn(width="large")},
                            height=dataframe_height(len(prev_df), max_px=560))

                        # Work out what saving would do, and say so before it happens.
                        take = ed[ed["Import"]].copy()
                        plan, errs, seen_code = [], [], {}
                        for _, r in take.iterrows():
                            nm = clean_lineman_name(r["Lineman"])
                            codes, _ = parse_route_codes(r["Section Codes"])
                            _rt = pd.to_numeric(r["Rate (Rs.)"], errors="coerce")
                            if not nm:
                                errs.append("A row ticked for import has no name.")
                                continue
                            if not codes:
                                errs.append(f"{nm}: no section codes.")
                                continue
                            if not (pd.notna(_rt) and float(_rt) > 0):
                                errs.append(f"{nm}: enter the rate per install.")
                            for c in codes:
                                if c in seen_code and lineman_key(seen_code[c]) != lineman_key(nm):
                                    errs.append(f"Code {c} is given to both {seen_code[c]} and {nm}.")
                                seen_code[c] = nm
                            plan.append((nm, clean_lineman_name(r["Designation"]), clean_phone(r["Phone"]),
                                         codes, float(_rt) if pd.notna(_rt) else 0.0))
                        new_codes = set(seen_code)
                        moved = [f"{c} ({code_owner[c]} → {seen_code[c]})" for c in sorted(new_codes)
                                 if c in code_owner and lineman_key(code_owner[c]) != lineman_key(seen_code[c])]
                        left_out = sorted(set(code_owner) - new_codes)
                        replace_sec = False
                        if left_out:
                            replace_sec = st.radio(
                                f"{len(left_out)} code(s) already saved for {u_sec} aren't in this list: "
                                f"{', '.join(left_out)}",
                                ["Keep them as they are", "Remove them — this list replaces the section"],
                                key=f"liaison_urepl_{lv}_{_uh}_{u_sheet}").startswith("Remove")
                        if moved:
                            st.markdown('<div class="warn-box">Will move to a different lineman: '
                                        + ", ".join(moved) + '</div>', unsafe_allow_html=True)
                        for e in dict.fromkeys(errs):
                            st.error(f"❌ {e}")
                        n_new = sum(1 for p in plan if not closest_match(p[0], known_linemen)[0])
                        if st.button(f"💾 Save {len(plan)} {'lineman' if len(plan) == 1 else 'linemen'} · {len(new_codes)} code(s) to {u_sec}",
                                     type="primary", width="stretch", key=f"liaison_usave_{lv}",
                                     disabled=bool(errs) or not plan):
                            base = liaisoning_frame(df_map_l)
                            _in = base["location"].apply(section_key) == _sk
                            drop = _in & (base["section_code"].isin(new_codes) | replace_sec)
                            base = base[~drop]
                            add = []
                            for nm, des, ph, codes, rate in plan:
                                same = base["lineman"].apply(lineman_key) == lineman_key(nm)
                                # Keep contact details the same on all of a lineman's rows.
                                if des:
                                    base.loc[same, "designation"] = des
                                if ph:
                                    base.loc[same, "phone"] = ph
                                add += [{"location": u_sec, "section_code": c, "lineman": nm, "rate": rate,
                                         "designation": des, "phone": ph} for c in codes]
                            out = liaisoning_frame(pd.concat([base, pd.DataFrame(add)], ignore_index=True), _sec_by_key)
                            if safe_update("Liaisoning", out):
                                st.session_state["liaison_form_version"] += 1
                                st.session_state.pop("_liaison_upload", None)
                                st.success(f"✅ {len(new_codes)} section code(s) saved for {len(plan)} {'lineman' if len(plan) == 1 else 'linemen'} "
                                           f"in {u_sec}" + (f" — {n_new} new" if n_new else "") + ".")
                                st.rerun()
        else:
            # -- Manual entry ------------------------------------------------------
            lc1, lc2 = st.columns(2)
            with lc1:
                m_loc = _liaison_section_picker(f"liaison_loc_{lv}",
                                                known_secs[0] if len(known_secs) == 1 else "")
            already = (dict(zip(df_map_l.loc[df_map_l["location"].apply(section_key) == section_key(m_loc), "section_code"],
                                df_map_l.loc[df_map_l["location"].apply(section_key) == section_key(m_loc), "lineman"]))
                       if m_loc else {})
            with lc2:
                # Typed, not picked from a list: codes are mapped up front, before
                # any installs exist in them.
                m_codes_raw = st.text_input("Section codes", key=f"liaison_codes_{lv}_{m_loc}",
                                            placeholder="07, 12, 26  or  07-12",
                                            help="Two digits each. Separate with commas or spaces, or give a range like 07-12.")
            m_codes, m_skip = parse_route_codes(m_codes_raw)
            if m_codes:
                dupes = [f"{c} ({already[c]})" for c in m_codes if c in already]
                st.markdown(
                    f'<div class="info-box">{len(m_codes)} code(s): {", ".join(m_codes)}'
                    + (f' — {", ".join(dupes)} already mapped in {m_loc} and will be reassigned.' if dupes else '')
                    + '</div>', unsafe_allow_html=True)
            if m_skip:
                st.markdown(f'<div class="warn-box">Not section codes, ignored: {", ".join(m_skip)}</div>',
                            unsafe_allow_html=True)
            if m_loc:
                seen = month_section_counts(l_month)
                codes_here = sorted(set(seen.loc[seen["location"].apply(section_key) == section_key(m_loc), "section_code"]))
                unmapped_here = [c for c in codes_here if c not in already]
                if unmapped_here:
                    st.markdown(
                        f'<div class="warn-box">Seen in {m_loc}\'s installs but not mapped yet: '
                        f'<b>{", ".join(unmapped_here)}</b></div>', unsafe_allow_html=True)
            lc3, lc4 = st.columns(2)
            with lc3:
                pick = st.selectbox("Lineman", ["— new —"] + known_linemen, key=f"liaison_man_pick_{lv}")
                if pick == "— new —":
                    m_lineman = clean_lineman_name(st.text_input("New lineman name", key=f"liaison_man_{lv}"))
                    _m, _ = closest_match(m_lineman, known_linemen) if m_lineman else (None, None)
                    if _m:
                        if st.checkbox(f"Save as a different person (looks like saved lineman “{_m}”)",
                                       key=f"liaison_man_sep_{lv}"):
                            pass
                        else:
                            st.markdown(f'<div class="info-box">Matches saved lineman <b>{_m}</b> — '
                                        f'codes will be added to them.</div>', unsafe_allow_html=True)
                            m_lineman = _m
                else:
                    m_lineman = pick
            _mine = df_map_l[df_map_l["lineman"] == m_lineman] if m_lineman else df_map_l.iloc[0:0]
            with lc4:
                _default_rate = float(_mine["rate"].iloc[0]) if not _mine.empty else _common_rate
                m_rate = st.number_input("Rate per install (Rs.)", min_value=0.0, step=1.0,
                                         value=_default_rate, key=f"liaison_rate_{lv}_{m_lineman}")
            lc5, lc6 = st.columns(2)
            _d0 = next((x for x in _mine["designation"] if x), "") if not _mine.empty else ""
            _p0 = next((x for x in _mine["phone"] if x), "") if not _mine.empty else ""
            with lc5:
                m_des = st.text_input("Designation (optional)", value=_d0, key=f"liaison_des_{lv}_{m_lineman}",
                                      placeholder="LM, JLM …")
            with lc6:
                m_ph = st.text_input("Phone (optional)", value=_p0, key=f"liaison_ph_{lv}_{m_lineman}")
            if st.button("➕ Save Mapping", type="primary", width="stretch", key="liaison_add"):
                if not m_loc:
                    st.error("❌ Choose the section.")
                elif not str(m_lineman).strip():
                    st.error("❌ Enter the lineman's name.")
                elif not m_codes:
                    st.error("❌ Enter at least one section code, e.g. 07, 12 or 07-12.")
                elif m_rate <= 0:
                    st.error("❌ Enter the rate per install.")
                else:
                    base = liaisoning_frame(df_map_l)
                    # Re-mapping a code replaces its row rather than adding a second.
                    base = base[~((base["location"].apply(section_key) == section_key(m_loc))
                                  & (base["section_code"].isin(m_codes)))]
                    same = base["lineman"].apply(lineman_key) == lineman_key(m_lineman)
                    if clean_lineman_name(m_des):
                        base.loc[same, "designation"] = clean_lineman_name(m_des)
                    if clean_phone(m_ph):
                        base.loc[same, "phone"] = clean_phone(m_ph)
                    out = liaisoning_frame(pd.concat([base, pd.DataFrame([
                        {"location": m_loc, "section_code": c, "lineman": m_lineman, "rate": m_rate,
                         "designation": clean_lineman_name(m_des), "phone": clean_phone(m_ph)}
                        for c in m_codes])], ignore_index=True), _sec_by_key)
                    if safe_update("Liaisoning", out):
                        st.session_state["liaison_form_version"] += 1
                        st.success(f"✅ {len(m_codes)} section code(s) mapped to {m_lineman} at Rs. {m_rate:,.0f}/install.")
                        st.rerun()

        # -- Existing mappings ----------------------------------------------------
        sec_hdr("list", "Current Mappings")
        if df_map_l.empty or df_map_l["section_code"].eq("").all():
            st.info("No section codes mapped yet.")
        else:
            full_l = liaisoning_frame(df_map_l)
            # Names that are probably one person / place spelt two ways.
            _sim = ([("lineman", g) for g in similar_name_groups(full_l["lineman"])]
                    + [("location", g) for g in similar_name_groups(full_l["location"], section_key, 0.8)])
            if _sim:
                with st.expander(f"⚠️ {len(_sim)} possible spelling difference(s) — check and merge", expanded=True):
                    for _i, (_col, _g) in enumerate(_sim):
                        _what = "Lineman" if _col == "lineman" else "Section"
                        _cnt = {n: int((full_l[_col] == n).sum()) for n in _g}
                        # Default to the likely-right spelling: the one in the install
                        # data (sections), then the one with contact details, then the
                        # one used most.
                        _inst_keys = {section_key(x) for x in _install_secs}
                        _g = sorted(_g, key=lambda n: (
                            -(section_key(n) in _inst_keys and n in _install_secs) if _col == "location" else 0,
                            -int(full_l.loc[full_l[_col] == n, "phone"].astype(bool).any()),
                            -_cnt[n], str(n).upper()))
                        sc1, sc2 = st.columns([3, 1])
                        with sc1:
                            _keep = st.selectbox(
                                f"{_what}: " + " / ".join(f"{n} ({_cnt[n]})" for n in _g) + " — save all as",
                                _g, key=f"liaison_sim_{_col}_{_i}_{_sheet_version('Liaisoning')}")
                        with sc2:
                            st.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
                            if st.button("Merge", key=f"liaison_merge_{_col}_{_i}", width="stretch"):
                                merged_l = full_l.copy()
                                merged_l.loc[merged_l[_col].isin(_g), _col] = _keep
                                if safe_update("Liaisoning", liaisoning_frame(merged_l, _sec_by_key)):
                                    st.success(f"✅ Saved as {_keep}.")
                                    st.rerun()
                    st.caption("Different people with similar names? Leave them — nothing changes unless you tap Merge.")
            _cm_opts = ["All sections"] + sorted({x for x in full_l["location"] if x}, key=str.upper)
            cm_sec = st.selectbox("Show", _cm_opts, key="liaison_cm_sec", label_visibility="collapsed")
            view = full_l if cm_sec == "All sections" else full_l[full_l["location"] == cm_sec]
            mv = view.copy()
            mv.insert(0, "Delete", False)
            mv = mv.rename(columns={"location": "Section", "section_code": "Section Code",
                                    "lineman": "Lineman", "rate": "Rate (Rs.)",
                                    "designation": "Designation", "phone": "Phone"}).sort_values(
                ["Section", "Lineman", "Section Code"])
            mv = mv[["Delete", "Section", "Section Code", "Lineman", "Designation", "Phone", "Rate (Rs.)"]]
            med = st.data_editor(
                mv, width="stretch", hide_index=True,
                key=f"liaison_editor_{_sheet_version('Liaisoning')}_{cm_sec}",
                disabled=["Section Code"],
                column_config={"Rate (Rs.)": st.column_config.NumberColumn(min_value=0.0, step=1.0, format="%.2f")},
                height=dataframe_height(len(mv)))
            n_del_l = int(med["Delete"].sum())
            if st.button(f"💾 Save Changes{f' (deleting {n_del_l})' if n_del_l else ''}", type="primary",
                         width="stretch", key="liaison_save"):
                keep = med[~med["Delete"]]
                edited = pd.DataFrame({
                    "location": keep["Section"].astype(str).str.strip(),
                    "section_code": keep["Section Code"],
                    "lineman": keep["Lineman"].astype(str),
                    "rate": keep["Rate (Rs.)"],
                    "designation": keep["Designation"].astype(str),
                    "phone": keep["Phone"].astype(str),
                })
                # Rows hidden by the section filter are kept untouched.
                others = full_l[~full_l.index.isin(mv.index)]
                out = liaisoning_frame(pd.concat([others, edited], ignore_index=True), _sec_by_key)
                if safe_update("Liaisoning", out):
                    st.success("✅ Mappings updated.")
                    st.rerun()


def render_location_name_tools():
    """Admin → Locations: map MDM spellings to saved locations, and review the
    saved mappings. (Moved here from the Store tab.)"""
    _unm = unmatched_location_names()
    if _unm:
        st.markdown(
            f'<div class="warn-box"><b>{len(_unm)}</b> location name(s) in your data don\'t match a saved '
            f'location: {", ".join(e["name"] for e in _unm)}. Map each to its location, or add it as a '
            f'new one, so its installs use that location\'s stock.</div>', unsafe_allow_html=True)
        with st.expander("📍 Check location names", expanded=True):
            if "locmap_version" not in st.session_state:
                st.session_state["locmap_version"] = 0
            _mv = st.session_state["locmap_version"]
            _NEW, _KEEP = "➕ Add as a new location", "Leave as it is"
            _choices = {}
            for i, e in enumerate(_unm):
                _bits = [f"{e['installs']:,} installed" if e["installs"] else "",
                         f"{e['received']:,} received / returned" if e["received"] else ""]
                st.markdown(f"**{e['name']}** · " + " · ".join(b for b in _bits if b))
                _opts = ([e["suggest"]] if e["suggest"] else []) + \
                        [l for l in sorted(active_locs, key=str.upper) if l != e["suggest"]] + [_NEW, _KEEP]
                _idx = (_opts.index(_NEW) if (e["new_default"] or not e["suggest"]) else 0)
                mc1, mc2 = st.columns(2)
                with mc1:
                    pick = st.selectbox("Is the same location as", _opts, index=_idx,
                                        key=f"locmap_pick_{_mv}_{i}",
                                        format_func=lambda o, e=e: (f"{o}  (closest spelling)" if o == e["suggest"] else o))
                new_name = ""
                with mc2:
                    if pick == _NEW:
                        _pretty = " ".join(w.capitalize() if w.isalpha() else w for w in _loc_key(e["name"]).split())
                        new_name = " ".join(st.text_input("New location name", value=_pretty,
                                                          key=f"locmap_new_{_mv}_{i}").split())
                _choices[e["name"]] = (pick, new_name)
                st.markdown("<div style='height:4px;'></div>", unsafe_allow_html=True)
            _adds = sorted({nm for p_, nm in _choices.values() if p_ == _NEW and nm})
            _maps = sum(1 for p_, _ in _choices.values() if p_ not in (_NEW, _KEEP))
            _lbl = []
            if _maps:
                _lbl.append(f"map {_maps}")
            if _adds:
                _lbl.append(f"add {len(_adds)} location(s)")
            if st.button("💾 Save" + (f" — {', '.join(_lbl)}" if _lbl else ""), type="primary",
                         width="stretch", key="locmap_save"):
                if any(p_ == _NEW and not nm for p_, nm in _choices.values()):
                    st.error("❌ Enter a name for each new location.")
                else:
                    ok = True
                    if _adds:
                        df_l_exist = get_data("Locations")
                        have = {_loc_key(x) for x in df_l_exist["location_name"]} if (
                            not df_l_exist.empty and "location_name" in df_l_exist.columns) else set()
                        _rows = [{"location_name": nm} for nm in _adds if _loc_key(nm) not in have]
                        if _rows:
                            ok = safe_update("Locations", pd.concat([df_l_exist, pd.DataFrame(_rows)], ignore_index=True)
                                             if not df_l_exist.empty else pd.DataFrame(_rows))
                    if ok:
                        _al = dict(_raw_location_aliases())
                        for nm_, (p_, new_) in _choices.items():
                            _al[nm_] = new_ if p_ == _NEW else (nm_ if p_ == _KEEP else p_)
                        ok = save_settings({"location_aliases": _json.dumps(_al)})
                    if ok:
                        st.session_state["locmap_version"] += 1
                        st.success("✅ Location names saved — stock by location updated.")
                        st.rerun()

    _al_saved = load_location_aliases()
    if _al_saved:
        with st.expander(f"Location name mappings ({len(_al_saved)})"):
            _raw_al = _raw_location_aliases()
            _am = pd.DataFrame([{"Remove": False, "Name in data": k, "Counted as": v}
                                for k, v in _raw_al.items()])
            _amd = st.data_editor(_am, width="stretch", hide_index=True,
                                  disabled=["Name in data", "Counted as"],
                                  key=f"locmap_editor_{_sheet_version('Settings')}",
                                  height=dataframe_height(len(_am), max_px=300))
            _nrem = int(_amd["Remove"].sum())
            if _nrem and st.button(f"Remove {_nrem} mapping(s)", width="stretch", key="locmap_remove"):
                _keep = {r["Name in data"]: r["Counted as"] for _, r in _amd.iterrows() if not r["Remove"]}
                if save_settings({"location_aliases": _json.dumps(_keep)}):
                    st.success("✅ Mappings removed — those names will be asked about again.")
                    st.rerun()

    if not _unm and not _al_saved:
        st.caption("✅ Every location name in your data matches a saved location.")


def render_expense_setup():
    """Admin → Expense setup: expense categories and vehicles (moved from
    the Expenses tab — set up once, rarely changed)."""
    if "exp_form_version" not in st.session_state:
        st.session_state["exp_form_version"] = 0
    ev = st.session_state["exp_form_version"]
    _reg = expense_registry()
    df_exp_all = load_expenses()
    df_veh = load_vehicles()
    with st.expander("Categories"):
        _rows = []
        for _k in ("Fixed", "Variable"):
            for _c, _e in _reg[_k].items():
                _rows.append({"Kind": _k, "Category": _c, "Types": ", ".join(_e["types"]),
                              "Vehicle": "Yes" if _e["vehicle"] else "", "Custom": "Yes" if _e["custom"] else ""})
        render_scroll_table(pd.DataFrame(_rows), max_height=420)
        st.caption("Variable categories are per-install rates (like installer payment); Fixed are monthly "
                   "amounts. A category's types are what you pick when adding an expense.")
        mc1, mc2 = st.columns(2)
        with mc1:
            n_kind = st.radio("Kind", ["Fixed", "Variable"], horizontal=True, key=f"cat_kind_{ev}")
        with mc2:
            n_mode = st.radio("Add", ["New category", "New type in a category"], horizontal=True,
                              key=f"cat_mode_{ev}")
        if n_mode == "New category":
            n_cat = st.text_input("Category name", key=f"cat_name_{ev}", placeholder="e.g. Insurance")
            n_types = st.text_input("Types (optional, comma separated)", key=f"cat_types_{ev}",
                                    placeholder="e.g. Vehicle insurance, Staff insurance")
            nc1, nc2 = st.columns(2)
            with nc1:
                n_veh = st.checkbox("Needs a vehicle", key=f"cat_veh_{ev}", disabled=n_kind == "Variable")
            with nc2:
                n_rec = st.checkbox("Usually repeats monthly", key=f"cat_rec_{ev}")
        else:
            n_cat = st.selectbox("Category", list(_reg[n_kind]), key=f"cat_pick_{n_kind}_{ev}")
            n_types = st.text_input("New type name(s), comma separated", key=f"cat_types2_{ev}")
            n_veh = n_rec = False
        if st.button("➕ Add", width="stretch", key="cat_add"):
            _tlist = [t.strip() for t in str(n_types).split(",") if t.strip()]
            _all_types = {t.lower() for k_ in _reg for e in _reg[k_].values() for t in e["types"]}
            _all_cats = {c.lower() for k_ in _reg for c in _reg[k_]}
            if not str(n_cat).strip():
                st.error("❌ Enter a category name.")
            elif n_mode == "New category" and str(n_cat).strip().lower() in _all_cats:
                st.error("❌ That category already exists — add types to it instead.")
            elif n_mode != "New category" and not _tlist:
                st.error("❌ Enter at least one type.")
            elif any(t.lower() in _all_types for t in _tlist):
                st.error("❌ One of those types already exists.")
            else:
                if save_custom_category(n_kind, str(n_cat).strip(), _tlist or [str(n_cat).strip()],
                                        vehicle=n_veh, recurring=n_rec):
                    st.session_state["exp_form_version"] += 1
                    st.success("✅ Added.")
                    st.rerun()
        # Remove a custom type no expense uses.
        _used = set(df_exp_all["category"].astype(str))
        _removable = [(k_, c_, t_) for k_ in _reg for c_, e in _reg[k_].items() for t_ in e["custom_types"]
                      if t_ not in _used]
        if _removable:
            _rm = st.selectbox("Remove an unused custom type", ["-- Select --"] + [f"{c_} → {t_} ({k_})" for k_, c_, t_ in _removable],
                               key=f"cat_rm_{ev}")
            if _rm != "-- Select --" and st.button("🗑️ Remove", width="stretch", key="cat_rm_btn"):
                k_, c_, t_ = _removable[[f"{c} → {t} ({k})" for k, c, t in _removable].index(_rm)]
                if remove_custom_type(k_, c_, t_):
                    st.success(f"✅ Removed {t_}.")
                    st.rerun()

    # -- Vehicles -----------------------------------------------------------
    with st.expander("Vehicles"):
        vc1, vc2, vc3 = st.columns([1.2, 2, 1], vertical_alignment="bottom")
        with vc1:
            new_reg = st.text_input("Registration No.", key=f"veh_reg_{ev}", placeholder="AP16AB1234")
        with vc2:
            new_desc = st.text_input("Description", key=f"veh_desc_{ev}", placeholder="e.g. Bolero – Chittinagar team")
        with vc3:
            if st.button("➕ Add Vehicle", width="stretch", key="veh_add"):
                reg = normalize_reg_no(new_reg)
                if len(reg) < 6:
                    st.error("❌ Enter a valid registration number.")
                elif reg in set(df_veh["reg_no"].astype(str).map(normalize_reg_no)):
                    st.error(f"❌ {reg} is already in the list.")
                else:
                    if safe_update("Vehicles", pd.concat([df_veh[VEHICLE_COLS], pd.DataFrame([{
                            "reg_no": reg, "description": new_desc.strip(), "is_active": "1"}])], ignore_index=True)):
                        st.session_state["exp_form_version"] += 1
                        st.success(f"✅ Added {reg}.")
                        st.rerun()

        if df_veh.empty or df_veh["reg_no"].astype(str).str.strip().eq("").all():
            st.info("No vehicles added yet.")
        else:
            used_regs = set(df_exp_all["vehicle_reg"].astype(str))
            vview = df_veh[VEHICLE_COLS].copy()
            vview["Active"] = vview["is_active"].apply(_truthy)
            vview.insert(0, "Delete", False)
            vview = vview[["Delete", "reg_no", "description", "Active"]].rename(
                columns={"reg_no": "Registration No.", "description": "Description"})
            vedit = st.data_editor(vview, width="stretch", hide_index=True, key=f"veh_editor_{_sheet_version('Vehicles')}",
                                   disabled=["Registration No."], height=dataframe_height(len(vview)))
            if st.button("💾 Save Vehicle Changes", width="stretch", key="veh_save"):
                new_veh, blocked = apply_vehicle_edits(vedit, used_regs)
                if safe_update("Vehicles", new_veh):
                    if blocked:
                        st.warning(f"⚠️ {', '.join(blocked)} has costs on record, so it was marked inactive instead of deleted.")
                    st.success("✅ Vehicles updated.")
                    st.rerun()


def render_pricing_settings():
    """Admin → Pricing: billing rates and the profit-sharing percentages, used
    by Dashboard billing, site costs, P/L and the Excel download."""
    _pv = _sheet_version("Settings")
    pr = st.columns(4)
    _vals = {}
    for col, (k, lbl, v) in zip(pr, [("price_1ph_new", "1PH new", INCENTIVE_UNIT_RATE_1PH),
                                     ("price_1ph_old", "1PH old", INCENTIVE_OLD_UNIT_RATE_1PH),
                                     ("price_3ph_new", "3PH new", RATE_3PH_NEW),
                                     ("price_3ph_old", "3PH old", RATE_3PH_OLD)]):
        with col:
            _vals[k] = st.number_input(lbl, min_value=0.0, step=5.0, value=float(v), key=f"adm_{k}_{_pv}")
    pc = st.columns(4)
    with pc[0]:
        _vals["check_meter_rate"] = st.number_input("Check meter extra", min_value=0.0, step=5.0,
                                                    value=float(CHECK_METER_RATE), key=f"adm_cm_{_pv}")
    with pc[1]:
        _vals["retention_pct"] = st.number_input("Retention %", min_value=0.0, max_value=100.0, step=1.0,
                                                 value=RETENTION_PCT * 100, key=f"adm_ret_{_pv}") / 100
    with pc[2]:
        _vals["gst_pct"] = st.number_input("GST kept %", min_value=0.0, max_value=100.0, step=1.0,
                                           value=GST_PCT * 100, key=f"adm_gst_{_pv}") / 100
    with pc[3]:
        _vals["primary_split"] = st.number_input(f"{PARTNERS[0]}'s share %", min_value=0.0, max_value=100.0,
                                                 step=5.0, value=PRIMARY_SPLIT * 100, key=f"adm_split_{_pv}") / 100
    _saved = {"price_1ph_new": INCENTIVE_UNIT_RATE_1PH, "price_1ph_old": INCENTIVE_OLD_UNIT_RATE_1PH,
              "price_3ph_new": RATE_3PH_NEW, "price_3ph_old": RATE_3PH_OLD, "check_meter_rate": CHECK_METER_RATE,
              "retention_pct": RETENTION_PCT, "gst_pct": GST_PCT, "primary_split": PRIMARY_SPLIT}
    _changed = {k: v for k, v in _vals.items() if abs(float(v) - float(_saved[k])) > 1e-9}
    st.caption(f"Survey on top: Rs. {INCENTIVE_FLAT_ADDON_1PH:,.0f} per 1PH, Rs. {SURVEY_3PH:,.0f} per 3PH.")
    if st.button(f"💾 Save pricing ({len(_changed)} changed)" if _changed else "Pricing saved",
                 type="primary", width="stretch", disabled=not _changed, key="price_save"):
        if save_settings({k: float(v) for k, v in _vals.items()}):
            st.success("✅ Pricing saved — billing everywhere now uses it.")
            st.rerun()


STORE_LOGS = {   # label -> (sheet, its columns, shown as)
    "Inward": ("Inventory", INVENTORY_COLS, {"date": "Date", "type": "Type", "qty": "Qty", "mrn": "MRN No",
                                            "make": "Make", "location": "Location"}),
    "Returns": ("Returns", RETURN_COLS, {"date": "Date", "type": "Type", "qty": "Qty", "location": "Location",
                                         "dc_no": "DC No.", "remarks": "Remarks"}),
    "Borrow": ("Transfers", TRANSFER_COLS, {"date": "Date", "type": "Type", "qty": "Qty", "from_location": "From",
                                            "to_location": "To", "dc_no": "DC No.", "remarks": "Remarks"}),
}


def render_store_log(label: str):
    """One Store log as a table, newest first, with its CSV. The admin edits
    cells and ticks Delete in place, then saves once; each changed row is
    found again in the sheet as it is NOW by its contents (another phone may
    have added rows since). Supervisors see the log read-only — they delete
    their own same-day entries under "Your entries today"."""
    sheet, cols, shown = STORE_LOGS[label]
    raw = get_data(sheet)
    if raw.empty:
        st.caption(f"No {label.lower()} entries yet.")
        return
    raw = raw.copy()
    for c in cols:
        if c not in raw.columns:
            raw[c] = ""
    view = raw[list(shown)].astype(str).replace({"nan": ""}).iloc[::-1].rename(columns=shown)
    view["Qty"] = pd.to_numeric(view["Qty"], errors="coerce").fillna(0).astype(int)
    download_button(f"⬇ Export {label} CSV", view.to_csv(index=False).encode(), f"{sheet.lower()}.csv",
                    "text/csv", width="stretch", on_click="ignore", key=f"store_log_csv_{label}")
    if SUPERVISOR_MODE:
        render_scroll_table(view.reset_index(drop=True), max_height=420)
        return
    _locs = list(dict.fromkeys(list(active_locs) + ["Unspecified"]
                               + [v for c in ("Location", "From", "To") if c in view.columns for v in view[c] if v]))
    cfg = {"Type": st.column_config.SelectboxColumn(options=list(dict.fromkeys(list(METER_TYPES) + list(view["Type"])))),
           "Qty": st.column_config.NumberColumn(min_value=1, step=1)}
    for c in ("Location", "From", "To"):
        if c in view.columns:
            cfg[c] = st.column_config.SelectboxColumn(options=_locs)
    if "Make" in view.columns:
        cfg["Make"] = st.column_config.SelectboxColumn(
            options=list(dict.fromkeys(["Schneider", "Genus", "Other"] + [v for v in view["Make"] if v])))
    view.insert(0, "Delete", False)
    ed = st.data_editor(view, width="stretch", hide_index=True, column_config=cfg,
                        key=f"store_log_{label}_{_sheet_version(sheet)}",
                        height=dataframe_height(len(view), max_px=420))
    _vals = [c for c in view.columns if c != "Delete"]
    dels = list(ed.index[ed["Delete"]])
    edits = [i for i in ed.index if i not in dels and
             any(str(ed.at[i, c]) != str(view.at[i, c]) for c in _vals)]
    if not dels and not edits:
        return
    if not st.button(f"💾 Save — {len(edits)} edited, {len(dels)} deleted", type="primary", width="stretch",
                     key=f"store_log_save_{label}"):
        return
    back = {v: k for k, v in shown.items()}
    for i in edits:
        if pd.isna(pd.to_datetime(ed.at[i, "Date"], errors="coerce")):
            st.error(f"❌ '{ed.at[i, 'Date']}' is not a date.")
            return
        if label == "Inward" and not str(ed.at[i, "MRN No"]).strip():
            st.error("❌ MRN No. cannot be empty.")
            return
    with store_save():
        fresh = get_data_unscoped(sheet).copy()
        for c in cols:
            if c not in fresh.columns:
                fresh[c] = ""

        def _find(i):
            m = pd.Series(True, index=fresh.index)
            for c in cols:
                m &= fresh[c].astype(str).replace({"nan": ""}) == str(raw.at[i, c]).replace("nan", "")
            return fresh.index[m][0] if m.any() else None
        hits = {i: _find(i) for i in dels + edits}
        if any(v is None for v in hits.values()):
            st.error("❌ The log changed on another device — press Refresh and try again.")
            return
        for i in edits:
            for c in _vals:
                v = ed.at[i, c]
                fresh.at[hits[i], back[c]] = str(int(v)) if c == "Qty" else str(v).strip()
        fresh = fresh.drop(index=[hits[i] for i in dels]).reset_index(drop=True)
        ok = safe_update(sheet, fresh)
    if ok:
        st.success(f"✅ {label} log saved.")
        st.rerun()




# ═══════════════════════════════════════════════════════════════════════════════
#  INSTALLS
# ═══════════════════════════════════════════════════════════════════════════════
with tab_inst:
    if tab_inst.open:   # only the open tab runs (tabs are created with on_change="rerun")
        tab_action_bar("inst")
        # Bulk / legacy uploads moved to Admin → Master MDMS upload (admin only);
        # meter search is the 🔍 in the header.
        sec_hdr("plus", "Daily Entry")

        if not active_techs or not active_locs:
            st.warning("⚠️ Please add active Technicians and Locations in the **Admin** tab first.")
        else:
            if "installs_batch" not in st.session_state:
                st.session_state["installs_batch"] = []
            if "qm_version" not in st.session_state:
                st.session_state["qm_version"] = 0
            v = st.session_state["qm_version"]

            # ── Quick Add: same day, same location, multiple technicians ────────
            sub_hdr("bolt", "Quick Add — Same Day &amp; Location, Multiple Technicians")
            qc1, qc2 = st.columns(2)
            with qc1:
                qm_date = st.date_input("Date", value=None, key="qm_date")
            with qc2:
                qm_loc = st.selectbox("Location", ["-- Select --"] + active_locs, key="qm_loc")

            qm_techs = st.multiselect("Technicians who worked today", active_techs, key=f"qm_techs_{v}")

            qty_map = {}
            if qm_techs:
                for t in qm_techs:
                    cc1, cc2, cc3 = st.columns([2, 1, 1])
                    with cc1:
                        st.markdown(f"**{t}**")
                    with cc2:
                        q1 = st.number_input("1PH", min_value=0, step=1, value=0, key=f"qm_q1_{v}_{t}", label_visibility="collapsed")
                    with cc3:
                        q3 = st.number_input("3PH", min_value=0, step=1, value=0, key=f"qm_q3_{v}_{t}", label_visibility="collapsed")
                    qty_map[t] = (q1, q3)

            if st.button("➕ Add These To Batch", type="primary", width="stretch", disabled=not qm_techs):
                if qm_date is None:
                    st.error("❌ Pick a date first.")
                elif qm_loc == "-- Select --":
                    st.error("❌ Pick a location first.")
                else:
                    added = 0
                    unmapped_batch = []
                    for t, (q1, q3) in qty_map.items():
                        if q1 > 0 or q3 > 0:
                            login_id = name_to_login_id.get(t, "")
                            if not login_id:
                                unmapped_batch.append(t)
                            st.session_state["installs_batch"].append({
                                "date": str(qm_date), "tech_name": t, "installer_id": login_id, "location": qm_loc,
                                "qty_1ph": int(q1), "qty_3ph": int(q3),
                            })
                            added += 1
                    if added:
                        st.session_state["qm_version"] += 1
                        st.success(f"✅ Added {added} entr{'y' if added == 1 else 'ies'} to the batch below.")
                        if unmapped_batch:
                            st.warning(f"⚠️ No Login ID on file for: {', '.join(sorted(set(unmapped_batch)))} — add one in Admin so future duplicate checks can match uploads to this technician.")
                        st.rerun()
                    else:
                        st.warning("⚠️ Enter at least one quantity for a selected technician.")

            # ── Single one-off entry (different date/location than the above) ───
            with st.expander("➕ Add a single one-off entry (different date or location)"):
                sc1, sc2 = st.columns(2)
                with sc1:
                    single_date = st.date_input("Date", value=None, key=f"single_date_{v}")
                with sc2:
                    single_tech = st.selectbox("Technician", ["-- Select --"] + active_techs, key=f"single_tech_{v}")
                single_loc = st.selectbox("Location", ["-- Select --"] + active_locs, key=f"single_loc_{v}")
                sc3, sc4 = st.columns(2)
                with sc3:
                    single_q1 = st.number_input("1 PH Qty", min_value=0, step=1, value=0, key=f"single_q1_{v}")
                with sc4:
                    single_q3 = st.number_input("3 PH Qty", min_value=0, step=1, value=0, key=f"single_q3_{v}")
                if st.button("➕ Add This Entry To Batch", width="stretch"):
                    if single_date is None or single_tech == "-- Select --" or single_loc == "-- Select --":
                        st.error("❌ Fill date, technician and location.")
                    elif single_q1 == 0 and single_q3 == 0:
                        st.error("❌ Enter at least one quantity.")
                    else:
                        single_login_id = name_to_login_id.get(single_tech, "")
                        st.session_state["installs_batch"].append({
                            "date": str(single_date), "tech_name": single_tech, "installer_id": single_login_id, "location": single_loc,
                            "qty_1ph": int(single_q1), "qty_3ph": int(single_q3),
                        })
                        st.session_state["qm_version"] += 1
                        st.success("✅ Added to batch below.")
                        if not single_login_id:
                            st.warning(f"⚠️ No Login ID on file for {single_tech} — add one in Admin so future duplicate checks can match uploads to this technician.")
                        st.rerun()

            # ── Batch preview cards + Save All ───────────────────────────────────
            sub_hdr("receipt", "Batch Ready To Save")
            batch = st.session_state["installs_batch"]
            if not batch:
                st.info("No entries yet — add some above.")
            else:
                for i, entry in enumerate(batch):
                    card_col, del_col = st.columns([5, 1])
                    with card_col:
                        st.markdown(f"""
                    <div class="item-card">
                        <b>{entry['tech_name']}</b> — {entry['location']}<br/>
                        <span style="color:var(--ink-600);font-size:.85rem;">
                            {entry['date']} · 1PH: {entry['qty_1ph']} · 3PH: {entry['qty_3ph']}
                        </span>
                    </div>
                    """, unsafe_allow_html=True)
                    with del_col:
                        if st.button("🗑️", key=f"del_installs_batch_{i}"):
                            st.session_state["installs_batch"].pop(i)
                            st.rerun()

                bcol1, bcol2 = st.columns(2)
                with bcol1:
                    clear_batch = st.button("🗑️ Clear Batch", width="stretch")
                with bcol2:
                    save_all = st.button(f"💾 Save All ({len(batch)}) To Sheet", type="primary", width="stretch")

                if clear_batch:
                    st.session_state["installs_batch"] = []
                    st.rerun()

                if save_all:
                    df_existing = get_data("Installations")
                    df_log_check = get_data("UploadedInstallLog")
                    log_has_cols = not df_log_check.empty and has_col(df_log_check, "date", "tech_name", "location")
                    new_rows, skipped, upload_overlap_warnings = [], [], []
                    for entry in batch:
                        dup = False
                        if not df_existing.empty and has_col(df_existing, "date", "tech_name"):
                            dup = not df_existing[(df_existing["date"] == entry["date"]) & (df_existing["tech_name"] == entry["tech_name"])].empty
                        if dup:
                            skipped.append(f"{entry['tech_name']} ({entry['date']})")
                        else:
                            new_rows.append({
                                "date": entry["date"], "tech_name": entry["tech_name"],
                                "installer_id": entry.get("installer_id", ""), "location": entry["location"],
                                "qty_1ph": str(entry["qty_1ph"]), "qty_3ph": str(entry["qty_3ph"]),
                            })
                            # Reverse of the upload-side check: warn if this exact
                            # date/tech/location already has upload history, since
                            # this manual entry might be re-logging the same installs.
                            if log_has_cols:
                                overlap_mask = (
                                    (df_log_check["date"] == entry["date"]) &
                                    (df_log_check["tech_name"] == entry["tech_name"]) &
                                    (df_log_check["location"] == entry["location"])
                                )
                                if overlap_mask.any():
                                    upload_overlap_warnings.append(f"{entry['tech_name']} on {entry['date']} at {entry['location']} ({int(overlap_mask.sum())} upload record(s) already exist)")

                    if new_rows:
                        updated = pd.concat([df_existing, pd.DataFrame(new_rows)], ignore_index=True) if not df_existing.empty else pd.DataFrame(new_rows)
                        if safe_update("Installations", updated):
                            st.success(f"✅ Saved {len(new_rows)} entr{'y' if len(new_rows) == 1 else 'ies'}.")
                            if skipped:
                                st.warning(f"⚠️ Skipped (already exists for that tech/date): {', '.join(skipped)}")
                            if upload_overlap_warnings:
                                st.warning("⚠️ Possible double-count: these already have upload-recorded installs for the same date/tech/location — verify this manual entry isn't re-logging them: " + "; ".join(upload_overlap_warnings))
                            st.session_state["installs_batch"] = []
                            st.rerun()
                    else:
                        st.error(f"❌ All entries were duplicates (already exist for that tech/date): {', '.join(skipped)}")

        sec_hdr("list", "Installation Log")
        log_data = get_data("Installations")

        if log_data.empty:
            st.info("No installation entries yet.")
        else:
            log_sorted = log_data.iloc[::-1].reset_index(drop=True)
            ITEMS = 10
            total_pages = max(1, math.ceil(len(log_sorted) / ITEMS))
            page = st.number_input(f"Page (1 – {total_pages})", min_value=1, max_value=total_pages, step=1, value=1)
            s, e = (page - 1) * ITEMS, page * ITEMS
            disp_log = log_sorted.iloc[s:e].copy()
            if has_col(disp_log, "qty_1ph", "qty_3ph"):
                disp_log["qty_1ph"] = disp_log["qty_1ph"].apply(lambda x: safe_int(x))
                disp_log["qty_3ph"] = disp_log["qty_3ph"].apply(lambda x: safe_int(x))
                disp_log["Total"] = disp_log["qty_1ph"] + disp_log["qty_3ph"]
            render_scroll_table(disp_log)

            # Search, then pick: the list used to hold every record ever
            # entered, rebuilt on each click.
            _lq = st.text_input("Find a record by date or technician", key="inst_find",
                                placeholder="e.g. 2026-10-03 or a technician's name").strip().lower()
            _lc = log_sorted
            if _lq:
                _lc = log_sorted[log_sorted["date"].astype(str).str.lower().str.contains(_lq, regex=False)
                                 | log_sorted["tech_name"].astype(str).str.lower().str.contains(_lq, regex=False)]
            if len(_lc) > LOG_PICKER_LIMIT:
                st.caption(f"{len(_lc):,} records{' match' if _lq else ''}; the latest {LOG_PICKER_LIMIT} are listed. "
                           "Search to narrow.")
            _lc = _lc.head(LOG_PICKER_LIMIT)
            log_options_map = {}
            for idx, row in _lc.iterrows():
                label = f"#{idx+1}  {row['date']} | {row['tech_name']}"
                log_options_map[label] = idx

            target_label = st.selectbox("Select Record", ["-- Select --"] + list(log_options_map.keys()), key="inst_sel")

            if target_label != "-- Select --":
                sel_idx = log_options_map[target_label]
                curr_row = log_sorted.iloc[sel_idx]
                curr_q1 = safe_int(curr_row.get("qty_1ph", 0))
                curr_q3 = safe_int(curr_row.get("qty_3ph", 0))
                curr_loc = curr_row.get("location", "")
                loc_idx = active_locs.index(curr_loc) if curr_loc in active_locs and active_locs else 0

                st.markdown(f'<div class="warn-box">⚠️ Modifying: <b>{curr_row["tech_name"]}</b> on <b>{curr_row["date"]}</b></div>', unsafe_allow_html=True)
                with st.form("edit_log_form"):
                    e_loc = st.selectbox("Location", active_locs, index=loc_idx) if active_locs else st.text_input("Location", value=curr_loc)
                    ec1, ec2 = st.columns(2)
                    with ec1:
                        e_q1 = st.number_input("1 PH Qty", min_value=0, step=1, value=curr_q1)
                    with ec2:
                        e_q3 = st.number_input("3 PH Qty", min_value=0, step=1, value=curr_q3)
                    btn_update, btn_delete = st.columns(2)
                    with btn_update:
                        do_update = st.form_submit_button("✏️ Update", type="primary")
                    with btn_delete:
                        do_delete = st.form_submit_button("🗑️ Delete")

                if do_update:
                    if e_q1 == 0 and e_q3 == 0:
                        st.error("❌ Both quantities cannot be 0.")
                    else:
                        mask = ((log_data["date"] == curr_row["date"]) & (log_data["tech_name"] == curr_row["tech_name"]))
                        log_data.loc[mask, ["location", "qty_1ph", "qty_3ph"]] = [str(e_loc), str(e_q1), str(e_q3)]
                        if safe_update("Installations", log_data):
                            st.success("✅ Entry updated.")
                            st.rerun()

                if do_delete:
                    st.session_state["pending_inst_del"] = curr_row["date"] + "||" + curr_row["tech_name"]

            if "pending_inst_del" in st.session_state:
                del_date, del_tech = st.session_state["pending_inst_del"].split("||", 1)
                st.markdown(f'<div class="warn-box">⚠️ Confirm delete for <b>{del_tech}</b> on <b>{del_date}</b>?</div>', unsafe_allow_html=True)
                cy, cn = st.columns(2)
                with cy:
                    if st.button("✅ Yes, Delete", key="conf_del_inst"):
                        mask = ((log_data["date"] == del_date) & (log_data["tech_name"] == del_tech))
                        log_data = log_data[~mask]
                        if safe_update("Installations", log_data):
                            del st.session_state["pending_inst_del"]
                            st.success("Deleted.")
                            st.rerun()
                with cn:
                    if st.button("❌ Cancel", key="cancel_del_inst"):
                        del st.session_state["pending_inst_del"]
                        st.rerun()

# ═══════════════════════════════════════════════════════════════════════════════
#  INVENTORY (STORE)
# ═══════════════════════════════════════════════════════════════════════════════
with tab_inv:
    if tab_inv.open:   # only the open tab runs (tabs are created with on_change="rerun")
        tab_action_bar("inv")
        # ── Stock summary ─────────────────────────────────────────────────────
        sec_hdr("chart", "Live Stock Summary")
        _ss = stock_summary()
        stock_tbl = pd.DataFrame([
            {"Type": t_, "Received": v["received"], "Installed": v["installed"],
             "Returned": v["returned"], "Pending": v["pending"]} for t_, v in _ss.items()])
        stock_tbl = pd.concat([stock_tbl, pd.DataFrame([{"Type": "TOTAL", **{c: int(stock_tbl[c].sum())
                                                                            for c in stock_tbl.columns[1:]}}])],
                              ignore_index=True)
        render_scroll_table(stock_tbl)
        if not SUPERVISOR_MODE:   # Stock Check: admin-only
            _sc = stock_check()
            _n_untyped = len(_sc["untyped"])
            _issues = sum(bool(x) for x in (_n_untyped, len(_sc["inv_bad"]), len(_sc["inv_dup"]), len(_sc["ret_dup"])))
            if _issues:
                with st.expander(f"Stock Check — {_issues} thing(s) to look at", expanded=True):
                    if _n_untyped:
                        sub_hdr("alert", "Installs with no meter type (not counted)")
                        render_scroll_table(_sc["untyped"].rename(columns={
                            "date": "Date", "time": "Time", "installer_id": "Installer", "location": "Location",
                            "meter_type": "Meter type in file"}), max_height=300)
                    if not _sc["inv_dup"].empty:
                        sub_hdr("alert", "Same MRN entered more than once")
                        render_scroll_table(_sc["inv_dup"][[c for c in INVENTORY_COLS if c in _sc["inv_dup"].columns]]
                                            .rename(columns=str.title), max_height=300)
                    if not _sc["inv_bad"].empty:
                        sub_hdr("alert", "Inward entries the app can't read")
                        render_scroll_table(_sc["inv_bad"], max_height=300)
                    if not _sc["ret_dup"].empty:
                        sub_hdr("alert", "Same return entered more than once")
                        render_scroll_table(_sc["ret_dup"], max_height=300)
            else:
                st.caption("✅ Stock Check — all clear")

        # ── Stock by location ─────────────────────────────────────────────────
        sub_hdr("pin", "Stock By Location")
        if not SUPERVISOR_MODE:
            _unm_n = len(unmatched_location_names())
            if _unm_n:
                st.markdown(f'<div class="warn-box"><b>{_unm_n}</b> location name(s) don\'t match a saved '
                            'location — map them in Admin → Locations.</div>', unsafe_allow_html=True)
        by_loc = stock_by_location()
        _neg = by_loc[by_loc["Pending"] < 0] if not by_loc.empty else by_loc
        if by_loc.empty:
            st.info("No stock recorded yet.")
        else:
            render_scroll_table(by_loc)
            if not _neg.empty:
                st.markdown('<div class="danger-box">More installed than received at '
                            + ", ".join(f'<b>{r["Location"]} {r["Type"]}</b> ({int(r["Pending"]):,})'
                                        for _, r in _neg.iterrows())
                            + ' — add the missing inward or record a borrow.</div>', unsafe_allow_html=True)

        st.divider()
        sec_hdr("download", "Inward Store Material")
        with st.form("inv_form", clear_on_submit=True):
            iv1, iv2 = st.columns(2)
            with iv1:
                idate = st.date_input("Received Date", today_ist())
                itype = st.selectbox("Type", METER_TYPES)
                iloc = st.selectbox("Location", (active_locs or ["Unspecified"]),
                                    help="Which location this stock is held at.")
            with iv2:
                iqty = st.number_input("Quantity", min_value=1, step=1, value=1)
                imrn = st.text_input("MRN No.")
                imake = st.selectbox("Make", ["Schneider", "Genus", "Other"])
            iv_sub = st.form_submit_button("📥 Save Stock", type="primary")

        if iv_sub:
            if not imrn.strip():
                st.error("❌ MRN No. is required.")
            else:
                _new_row = {"date": str(idate), "type": str(itype), "qty": str(iqty),
                            "mrn": imrn.strip(), "make": str(imake), "location": str(iloc), **entry_stamp()}
                # Append just this row. Rewriting the whole sheet from this
                # phone's copy (up to 10 min old) could wipe an entry another
                # phone had saved in the meantime — stock that then vanished.
                _same_mrn = load_inventory()
                _same_mrn = _same_mrn[(_same_mrn["mrn"].astype(str).str.strip().str.upper() == imrn.strip().upper())
                                      & (_same_mrn["type"] == itype)] if not _same_mrn.empty else _same_mrn
                if not _same_mrn.empty:
                    st.warning(f"⚠️ MRN {imrn.strip()} ({itype}) was already entered "
                               f"{len(_same_mrn)} time(s) — saved anyway; check Stock Check if this is a repeat.")
                with store_save():
                    _ok = append_rows("Inventory", [_new_row], INVENTORY_COLS)
                    if not _ok:
                        _fresh = get_data_fresh("Inventory")
                        _ok = safe_update("Inventory", pd.concat([_fresh, pd.DataFrame([_new_row])], ignore_index=True)
                                          if not _fresh.empty else pd.DataFrame([_new_row]))
                if _ok:
                    st.success(f"✅ Inwarded {iqty} × {itype} ({imake}) — MRN {imrn.strip()}")
                    st.rerun()

        # ── Return ageing material to store ───────────────────────────────────
        st.divider()
        sec_hdr("upload", "Return Material To Store")
        with st.form("return_form", clear_on_submit=True):
            rv1, rv2 = st.columns(2)
            with rv1:
                rdate = st.date_input("Return Date", today_ist(), key="ret_date")
                rtype = st.selectbox("Type", METER_TYPES, key="ret_type")
                # "Unspecified" returns against stock received before locations
                # were recorded, which otherwise has no way back out.
                rloc = st.selectbox("Returned from location",
                                    list(active_locs) + ([] if SUPERVISOR_MODE else ["Unspecified"]), key="ret_loc")
            with rv2:
                rqty = st.number_input("Quantity", min_value=1, step=1, value=1, key="ret_qty")
                rdc = st.text_input("DC / Gate Pass No. (optional)", key="ret_dc")
                rremarks = st.text_input("Remarks (optional)", key="ret_remarks",
                                         placeholder="e.g. ageing stock, damaged")
            ret_sub = st.form_submit_button("↩️ Save Return", type="primary")

        if ret_sub:
            _avail = next((int(r["Pending"]) for _, r in stock_by_location().iterrows()
                           if _loc_key(r["Location"]) == _loc_key(rloc) and r["Type"] == rtype), 0)
            if _avail > 0 and rqty > _avail:
                st.error(f"❌ Only {_avail:,} × {rtype} pending at {rloc} — can't return {int(rqty):,}.")
            else:
                if _avail <= 0:
                    # Pending already at or below zero means stock was received
                    # without a location, or installs outrun receipts. That is a
                    # separate problem; don't block a genuine return over it.
                    st.warning(f"⚠️ {rloc} shows {_avail:,} × {rtype} pending — check the inward entries. Return saved anyway.")
                new_ret = pd.DataFrame([{"date": str(rdate), "type": str(rtype), "qty": str(int(rqty)),
                                         "location": str(rloc), "dc_no": rdc.strip(), "remarks": rremarks.strip(),
                                         **entry_stamp()}])
                with store_save():
                    _ret_ok = append_rows("Returns", new_ret.to_dict("records"), RETURN_COLS)
                    if not _ret_ok:
                        _bv_get = get_data_fresh("Returns")
                        df_ret_exist = load_returns()
                        _ret_ok = safe_update("Returns", pd.concat([df_ret_exist[RETURN_COLS], new_ret], ignore_index=True))
                if _ret_ok:
                    st.success(f"✅ Returned {int(rqty):,} × {rtype} from {rloc}"
                               + (f" — DC {rdc.strip()}." if rdc.strip() else "."))
                    st.rerun()

        if not by_loc.empty:
            st.divider()
            # -- Borrow stock from another site ------------------------------
            # When a customer's store at a site has no material, it is borrowed
            # from another site (often Payakapuram). Recording it moves the
            # pending stock between the two sites.
            sec_hdr("truck", "Borrow Stock From Another Site")
            if "borrow_version" not in st.session_state:
                st.session_state["borrow_version"] = 0
            _bv = st.session_state["borrow_version"]
            if SUPERVISOR_MODE:
                # A supervisor records stock their site borrowed. They choose
                # the lending site by name only — other sites' stock is never
                # shown — and the quantity is checked against it quietly.
                with full_data():
                    _all_locs = get_data("Locations")
                    _all_stock = _stock_by_location_all()
                _others = sorted({str(x).strip() for x in _all_locs.get("location_name", pd.Series(dtype=str))
                                  if str(x).strip()} - set(active_locs), key=str.upper)
                _first_neg = _neg.iloc[0] if not _neg.empty else None
                sb1, sb2 = st.columns(2)
                with sb1:
                    b_to = st.selectbox("Your site that borrowed", list(active_locs), key=f"borrow_to_{_bv}",
                                        index=(list(active_locs).index(_first_neg["Location"])
                                               if _first_neg is not None and _first_neg["Location"] in active_locs else 0))
                with sb2:
                    b_type = st.selectbox("Type", METER_TYPES, key=f"borrow_type_{_bv}_{b_to}")
                sb3, sb4 = st.columns(2)
                with sb3:
                    b_from = st.selectbox("Borrowed from (site)", _others or ["—"], key=f"borrow_from_{_bv}")
                with sb4:
                    b_qty = st.number_input("Quantity", min_value=1, step=1, value=1, key=f"borrow_qty_{_bv}")
                sb5, sb6, sb7 = st.columns(3)
                with sb5:
                    b_date = st.date_input("Date", today_ist(), key=f"borrow_date_{_bv}")
                with sb6:
                    b_dc = st.text_input("DC / Gate Pass No. (optional)", key=f"borrow_dc_{_bv}")
                with sb7:
                    b_rem = st.text_input("Remarks (optional)", key=f"borrow_rem_{_bv}")
                if st.button(f"🔁 Record borrow of {int(b_qty):,} × {b_type} from {b_from}", type="primary",
                             width="stretch", key="borrow_save", disabled=not _others):
                    _lend_pend = next((int(r["Pending"]) for _, r in _all_stock.iterrows()
                                       if _loc_key(r["Location"]) == _loc_key(b_from) and r["Type"] == b_type), 0)
                    if int(b_qty) > _lend_pend:
                        st.error(f"❌ That's more {b_type} than {b_from} has in stock — check the quantity with "
                                 f"{b_from}'s supervisor.")
                    else:
                        _row = {"date": str(b_date), "type": str(b_type), "qty": str(int(b_qty)),
                                "from_location": b_from, "to_location": b_to,
                                "dc_no": b_dc.strip(), "remarks": b_rem.strip(), **entry_stamp()}
                        with store_save():
                            _okb = append_rows("Transfers", [_row], TRANSFER_COLS)
                            if not _okb:
                                get_data_fresh("Transfers")
                                _tr_exist = load_transfers()
                                _okb = safe_update("Transfers", pd.concat([_tr_exist[TRANSFER_COLS], pd.DataFrame([_row])],
                                                                          ignore_index=True))
                        if _okb:
                            st.session_state["borrow_version"] += 1
                            st.success(f"✅ {int(b_qty):,} × {b_type} borrowed by {b_to} from {b_from} — it shows "
                                       f"as lent out at {b_from}.")
                            st.rerun()
            else:
                _sites = sorted({*by_loc["Location"], *active_locs} - {""}, key=str.upper)
                _first_neg = _neg.iloc[0] if not _neg.empty else None
                bc1, bc2 = st.columns(2)
                with bc1:
                    b_to = st.selectbox("Site that borrowed", _sites,
                                        index=(_sites.index(_first_neg["Location"]) if _first_neg is not None
                                               and _first_neg["Location"] in _sites else 0),
                                        key=f"borrow_to_{_bv}")
                with bc2:
                    b_type = st.selectbox("Type", METER_TYPES,
                                          index=(list(METER_TYPES).index(_first_neg["Type"]) if _first_neg is not None
                                                 and _first_neg["Location"] == b_to else 0),
                                          key=f"borrow_type_{_bv}_{b_to}")
                _pend = {(r["Location"], r["Type"]): int(r["Pending"]) for _, r in by_loc.iterrows()}
                _short = max(0, -_pend.get((b_to, b_type), 0))
                _lenders = [(l, _pend[(l, b_type)]) for l in _sites
                            if l != b_to and _pend.get((l, b_type), 0) > 0]
                _lenders.sort(key=lambda x: -x[1])
                if not _lenders:
                    st.info(f"No other site has {b_type} stock pending to lend.")
                else:
                    bc3, bc4 = st.columns(2)
                    with bc3:
                        b_from = st.selectbox("Borrowed from", [l for l, _ in _lenders],
                                              format_func=lambda l: f"{l}  ({dict(_lenders)[l]:,} available)",
                                              key=f"borrow_from_{_bv}_{b_type}")
                    _avail_b = dict(_lenders)[b_from]
                    with bc4:
                        b_qty = st.number_input("Quantity", min_value=1, max_value=int(_avail_b), step=1,
                                                value=int(min(_short, _avail_b)) if _short else 1,
                                                key=f"borrow_qty_{_bv}_{b_to}_{b_type}_{b_from}")
                    bc5, bc6, bc7 = st.columns(3)
                    with bc5:
                        b_date = st.date_input("Date", today_ist(), key=f"borrow_date_{_bv}")
                    with bc6:
                        b_dc = st.text_input("DC / Gate Pass No. (optional)", key=f"borrow_dc_{_bv}")
                    with bc7:
                        b_rem = st.text_input("Remarks (optional)", key=f"borrow_rem_{_bv}")
                    if _short:
                        st.caption(f"{b_to} is short by {_short:,} × {b_type}"
                                   + (f" — {b_from} can cover all of it." if _avail_b >= _short
                                      else f" — {b_from} has only {_avail_b:,}; borrow the rest from another site."))
                    if st.button(f"🔁 Borrow {int(b_qty):,} × {b_type} from {b_from} to {b_to}", type="primary",
                                 width="stretch", key="borrow_save"):
                        if not ensure_worksheet("Transfers", TRANSFER_COLS):
                            st.error("❌ Couldn't create the Transfers tab in the Google Sheet — add a tab named "
                                     "Transfers with the header: " + ", ".join(TRANSFER_COLS))
                        else:
                            _row = {"date": str(b_date), "type": str(b_type), "qty": str(int(b_qty)),
                                    "from_location": b_from, "to_location": b_to,
                                    "dc_no": b_dc.strip(), "remarks": b_rem.strip(), **entry_stamp()}
                            _tr_exist = load_transfers()
                            if append_rows("Transfers", [_row], TRANSFER_COLS) or \
                               safe_update("Transfers", pd.concat([_tr_exist[TRANSFER_COLS], pd.DataFrame([_row])],
                                                                  ignore_index=True)):
                                st.session_state["borrow_version"] += 1
                                st.success(f"✅ {int(b_qty):,} × {b_type} borrowed by {b_to} from {b_from}"
                                           + (f" — DC {b_dc.strip()}." if b_dc.strip() else "."))
                                st.rerun()


        # -- Own entries: a supervisor can delete what they saved today -------
        if SUPERVISOR_MODE:
            sub_hdr("file", "Your entries today")
            _mine = []
            for _kind, _df, _desc in (
                    ("Inventory", load_inventory(), lambda r: f"Inward {r['qty']} × {r['type']} at {r['location']} · MRN {r['mrn']}"),
                    ("Returns", load_returns(), lambda r: f"Return {r['qty']} × {r['type']} from {r['location']}"),
                    ("Transfers", load_transfers(), lambda r: f"Borrow {r['qty']} × {r['type']} {r['from_location']} → {r['to_location']}")):
                for _, _r in (_df.iterrows() if not _df.empty else []):
                    if can_change_entry(_r):
                        _mine.append((_kind, _r, f"{_desc(_r)} · saved {str(_r.get('entered_at', ''))[11:16]}"))
            if not _mine:
                st.caption("Entries you save today can be deleted here until the end of the day. Ask the admin to "
                           "correct anything older.")
            else:
                _pick = st.selectbox("Delete one of your entries from today", ["-- Select --"] + [m[2] for m in _mine],
                                     key="sup_own_del_pick")
                if _pick != "-- Select --" and st.button("🗑️ Delete this entry", width="stretch", key="sup_own_del"):
                    _kind, _r, _ = next(m for m in _mine if m[2] == _pick)
                    _cols = {"Inventory": INVENTORY_COLS, "Returns": RETURN_COLS, "Transfers": TRANSFER_COLS}[_kind]
                    with store_save():
                        _full = get_data_fresh(_kind)
                        _m = pd.Series(True, index=_full.index)
                        for c_ in _cols:
                            if c_ in _full.columns:
                                _m &= _full[c_].astype(str).str.strip() == str(_r.get(c_, "")).strip()
                        _ok = bool(_m.any()) and safe_update(_kind, _full.drop(index=_full.index[_m][0]).reset_index(drop=True))
                    if _ok:
                        st.success("✅ Entry deleted.")
                        st.rerun()
                    elif not _m.any():
                        st.error("❌ That entry has already changed — press Refresh.")

        # ── Logs: inward, returns, borrow — one place, one style ───────────────
        st.divider()
        sec_hdr("list", "Logs")
        _lg_pick = st.radio("Log", list(STORE_LOGS), horizontal=True, key="store_log_pick",
                            label_visibility="collapsed")
        render_store_log(_lg_pick)

# ═══════════════════════════════════════════════════════════════════════════════
#  MATERIAL HANDOVER (old meters)
# ═══════════════════════════════════════════════════════════════════════════════
with tab_mh:
    if tab_mh.open:   # only the open tab runs (tabs are created with on_change="rerun")
        tab_action_bar("mh")
        mh_sites = mh_site_options()
        mh_t_day, mh_t_inst, mh_t_burnt, mh_t_log, mh_t_miss = st.tabs(
            ["Daily", "Installs", "Burnt", "Log", "Missing"])

        # ── Daily handover: calendar, the day's steps, monthly MRT ─────────────
        with mh_t_day:
            if not mh_sites:
                st.info("No installs recorded from November 2026 yet.")
            else:
                # Month first; then only the sites that had installs that month.
                c1, c2 = st.columns(2)
                months = sorted({d.strftime("%Y-%m") for d in mh_installs()["date"]}, reverse=True)
                with c1:
                    mh_mk = st.selectbox("Month", months, format_func=month_label, key="mh_month")
                _msites = mh_site_options(mh_mk)
                if st.session_state.get("mh_site") not in _msites:
                    st.session_state.pop("mh_site", None)
                with c2:
                    mh_site = st.selectbox("Site", _msites, key="mh_site") if _msites else None
                status = mh_status_by_day(mh_site) if mh_site else {}
                if not mh_site or not any(d.strftime("%Y-%m") == mh_mk for d in status):
                    st.info("No install days for this site in this month.")
                else:
                    mdays = sorted(d for d in status if d.strftime("%Y-%m") == mh_mk)
                    _pend = [d for d in mdays if status[d] < 3]
                    _cnt = {k: sum(1 for d in mdays if status[d] == k) for k in MH_STATUS}
                    render_stat_tiles([
                        ("calendar", f"{len(mdays)}", "Install", "days", "normal"),
                        ("alert", f"{_cnt[0]}", "Not", "received", "danger" if _cnt[0] else "normal"),
                        ("clock", f"{_cnt[1] + _cnt[2]}", "In", "progress", "normal"),
                        ("check", f"{_cnt[3]}", "Ready", "for MRT", "normal"),
                    ])
                    # Day to open: the one picked, else the first still pending.
                    _dk = f"mh_day_{mh_site}_{mh_mk}"
                    _default = _pend[0] if _pend else mdays[-1]
                    if st.session_state.get(_dk) not in mdays:
                        st.session_state[_dk] = _default
                    st.markdown(mh_calendar_html(mh_site, mh_mk, status, st.session_state.get(_dk)),
                                unsafe_allow_html=True)
                    mh_day = st.selectbox(
                        "Day", mdays, key=_dk,
                        format_func=lambda d: f"{MH_STATUS[status[d]][2]} {d:%a %d %b} — {MH_STATUS[status[d]][0]}")

                    # ── The day ──────────────────────────────────────────────
                    sub_hdr("box", f"{mh_site} · {mh_day:%d %b %Y}")
                    exp = mh_day_expected(mh_site, mh_day)
                    dr = _mh_day_rows()
                    _drow = dr[(dr["site"] == mh_site) & (dr["_d"] == mh_day)]
                    _drow = _drow.iloc[-1] if not _drow.empty else None
                    step = mh_day_status(_drow)
                    locked = mh_month_locked(mh_site, mh_day)
                    lines = _mh_sheet("OldMeterHandoverLines", MH_LINE_COLS)
                    lines = lines[(lines["site"] == mh_site)
                                  & (pd.to_datetime(lines["date"], errors="coerce").dt.date == mh_day)]
                    got = lines.drop_duplicates("installer_id", keep="last").set_index("installer_id")
                    burnt_all = _mh_sheet("OldMeterBurnt", MH_BURNT_COLS)
                    burnt_day = burnt_all[(burnt_all["site"] == mh_site)
                                          & (burnt_all["date"] == mh_day.isoformat())]
                    _bcount = burnt_day.assign(
                        k=[_mh_installer_key(i, t) for i, t in zip(burnt_day["installer_id"], burnt_day["tech_name"])]
                    )["k"].value_counts().to_dict() if not burnt_day.empty else {}

                    st.markdown(f'<div class="info-box" style="margin-bottom:1rem;">Status: '
                                f'<b>{MH_STATUS[step][2]} {MH_STATUS[step][0]}</b>'
                                + (" · month applied for MRT — changes locked" if locked else "") + "</div>",
                                unsafe_allow_html=True)

                    # Step 1: received counts per installer, with burnt meters
                    # entered under each installer. One save for everything.
                    # Input keys change only after a successful save (so a
                    # failed save keeps what was typed).
                    _ver = _bver = st.session_state.setdefault("mh_form_v", 0)
                    new_counts, new_burnt, burnt_errors = {}, [], []
                    with st.container(border=True):
                        st.markdown("**1. Old meters received**")
                        st.caption("Expected = installs − check meters (a check meter goes in series; no old meter "
                                   "comes off). Burnt meters handed in are part of the received count.")
                        for i, e in exp.iterrows():
                            iid = e["iid"]
                            _prev = (int(float(got.at[iid, "received"] or 0)) if iid in got.index
                                     else int(e["expected"]) if step == 0 else 0)
                            _have = burnt_day[[_mh_installer_key(a_, b_) == iid for a_, b_ in
                                               zip(burnt_day["installer_id"], burnt_day["tech_name"])]] \
                                if not burnt_day.empty else burnt_day
                            with st.container(border=True):
                                ec1, ec2 = st.columns([3, 2], vertical_alignment="center")
                                with ec1:
                                    st.markdown(f"**{e['tech']}**  \n"
                                                f":gray[{iid} · {int(e['installs'])} installs · {int(e['cm'])} check "
                                                f"meter(s) · expected **{int(e['expected'])}**"
                                                + (f" · burnt {len(_have)}" if len(_have) else "") + "]")
                                with ec2:
                                    new_counts[iid] = st.number_input(
                                        "Received", min_value=0, step=1, value=_prev, disabled=locked,
                                        key=f"mh_rc_{mh_site}_{mh_day}_{iid}_{_ver}")
                                # Burnt meters already logged for this installer.
                                for _, b in _have.iterrows():
                                    bc1, bc2 = st.columns([6, 1], vertical_alignment="center")
                                    with bc1:
                                        st.caption(f"🔥 SNO {b['sno']} · old meter {b['old_meter_no']}"
                                                   + (f" · {b['remarks']}" if b["remarks"] else "")
                                                   + f" — {b['entered_by']}, {b['entered_at']}")
                                    with bc2:
                                        if not locked and st.button("🗑️", key=f"mh_bdel_{b['burnt_id']}",
                                                                    help="Remove this burnt meter"):
                                            cur = _mh_fresh("OldMeterBurnt", MH_BURNT_COLS)
                                            if _mh_write("OldMeterBurnt",
                                                         cur[cur["burnt_id"] != b["burnt_id"]][MH_BURNT_COLS]):
                                                mh_log(mh_site, mh_day, "Removed burnt meter",
                                                       f'{iid} SNO {b["sno"]} old meter {b["old_meter_no"]}')
                                                st.rerun()
                                if locked:
                                    continue
                                _bk = f"{mh_site}_{mh_day}_{iid}_{_bver}"
                                if st.checkbox("Burnt meters received" if not len(_have) else "Add more burnt meters",
                                               key=f"mh_bchk_{_bk}"):
                                    _bq = st.number_input("How many burnt meters?", min_value=1, step=1, value=1,
                                                          key=f"mh_bqty_{_bk}")
                                    for j in range(int(_bq)):
                                        b1, b2, b3 = st.columns([2, 2, 2])
                                        with b1:
                                            _sno = st.text_input(f"Consumer SNo {j + 1}", key=f"mh_bsno_{_bk}_{j}")
                                        with b2:
                                            _old = st.text_input(f"Old Meter SNo {j + 1}", key=f"mh_bold_{_bk}_{j}")
                                        with b3:
                                            _rem = st.text_input(f"Remarks {j + 1}", key=f"mh_brem_{_bk}_{j}")
                                        new_burnt.append({"iid": iid, "tech": e["tech"], "sno": _sno.strip(),
                                                          "old": _old.strip(), "rem": _rem.strip(), "n": j + 1})
                                    if len(_have) + int(_bq) > int(new_counts[iid]):
                                        burnt_errors.append(f"{e['tech']}: {len(_have) + int(_bq)} burnt but only "
                                                            f"{int(new_counts[iid])} received")

                        _tot_exp = int(exp["expected"].sum()) if not exp.empty else 0
                        _tot_rc = int(sum(new_counts.values()))
                        _missing = {k: max(0, int(x) - int(new_counts.get(k, 0)))
                                    for k, x in zip(exp["iid"], exp["expected"])}
                        _miss_names = [f'{t} ({_missing[k]})' for k, t in zip(exp["iid"], exp["tech"]) if _missing[k]]
                        st.markdown(f'<div class="{"warn-box" if _miss_names else "info-box"}" '
                                    f'style="margin-bottom:1rem;">Expected {_tot_exp} · received {_tot_rc} · missing '
                                    f'<b>{sum(_missing.values())}</b>'
                                    + (f' — {_html_mod.escape(", ".join(_miss_names))}' if _miss_names else "")
                                    + f' · burnt {len(burnt_day) + len(new_burnt)}</div>', unsafe_allow_html=True)
                        _changed = [k for k in new_counts if k not in got.index
                                    or int(float(got.at[k, "received"] or 0)) != int(new_counts[k])]
                        if step == 0:
                            _lbl = "💾 Save counts and mark Received"
                        elif new_burnt and not _changed:
                            _lbl = "💾 Save burnt meters"
                        else:
                            _lbl = "💾 Save changes"
                        if not locked and (step == 0 or _changed or new_burnt) and st.button(
                                _lbl, type="primary", width="stretch", key=f"mh_save_rc_{mh_site}_{mh_day}"):
                            # Check the burnt entries before saving anything.
                            _errs = list(burnt_errors)
                            cur_b = _mh_fresh("OldMeterBurnt", MH_BURNT_COLS)
                            _known = set(cur_b["old_meter_no"].str.strip().str.upper())
                            _batch = set()
                            for nb in new_burnt:
                                if not nb["sno"] or not nb["old"]:
                                    _errs.append(f"{nb['tech']} burnt meter {nb['n']}: enter both the Consumer SNo and the Old Meter SNo.")
                                elif nb["old"].upper() in _known:
                                    _errs.append(f"Old meter {nb['old']} is already logged as burnt.")
                                elif nb["old"].upper() in _batch:
                                    _errs.append(f"Old meter {nb['old']} is entered twice.")
                                _batch.add(nb["old"].upper())
                            if _errs:
                                st.error("❌ Nothing saved:\n\n" + "\n\n".join(f"- {x}" for x in _errs))
                            else:
                                now, who = _mh_now(), current_user_name()
                                ok = True
                                if step == 0 or _changed:
                                    cur = _mh_fresh("OldMeterHandoverLines", MH_LINE_COLS)
                                    _cd = pd.to_datetime(cur["date"], errors="coerce").dt.date
                                    keep = cur[~((cur["site"] == mh_site) & (_cd == mh_day))]

                                    def _kept(k, col, fresh):
                                        return fresh if (k in _changed or step == 0 or k not in got.index) \
                                            else got.at[k, col]
                                    new_rows = [{"site": mh_site, "date": mh_day.isoformat(), "installer_id": e["iid"],
                                                 "tech_name": e["tech"], "installs": int(e["installs"]),
                                                 "check_meters": int(e["cm"]), "expected": int(e["expected"]),
                                                 "received": int(new_counts[e["iid"]]),
                                                 "updated_by": _kept(e["iid"], "updated_by", who),
                                                 "updated_at": _kept(e["iid"], "updated_at", now)}
                                                for _, e in exp.iterrows()]
                                    ok = _mh_write("OldMeterHandoverLines",
                                                   pd.concat([keep, pd.DataFrame(new_rows)],
                                                             ignore_index=True)[MH_LINE_COLS])
                                if ok and new_burnt:
                                    _ts = int(time.time() * 1000)
                                    rows_b = [{"burnt_id": f"B{_ts}{n_}", "site": mh_site, "date": mh_day.isoformat(),
                                               "installer_id": nb["iid"], "tech_name": nb["tech"], "sno": nb["sno"],
                                               "old_meter_no": nb["old"], "remarks": nb["rem"], "entered_by": who,
                                               "entered_at": now} for n_, nb in enumerate(new_burnt)]
                                    ok = _mh_write("OldMeterBurnt", pd.concat([cur_b, pd.DataFrame(rows_b)],
                                                                              ignore_index=True)[MH_BURNT_COLS])
                                if ok and step == 0:
                                    days = _mh_fresh("OldMeterHandover", MH_DAY_COLS)
                                    _dd = pd.to_datetime(days["date"], errors="coerce").dt.date
                                    days = days[~((days["site"] == mh_site) & (_dd == mh_day))]
                                    ok = _mh_write("OldMeterHandover", pd.concat([days, pd.DataFrame([{
                                        "site": mh_site, "date": mh_day.isoformat(), "received": "1",
                                        "received_at": now, "received_by": who}])], ignore_index=True)[MH_DAY_COLS])
                                if ok:
                                    if step == 0:
                                        mh_log(mh_site, mh_day, "Marked Received",
                                               f"expected {_tot_exp}, received {_tot_rc}, "
                                               f"missing {sum(_missing.values())}")
                                    elif _changed:
                                        mh_log(mh_site, mh_day, "Edited received counts", "; ".join(
                                            f"{k}: {int(float(got.at[k, 'received'] or 0)) if k in got.index else '-'}"
                                            f" -> {int(new_counts[k])}" for k in _changed))
                                    if new_burnt:
                                        mh_log(mh_site, mh_day, f"Added {len(new_burnt)} burnt meter(s)", "; ".join(
                                            f"{nb['iid']} SNO {nb['sno']} old meter {nb['old']}" for nb in new_burnt))
                                    st.session_state["mh_form_v"] = _ver + 1
                                    st.success("✅ Saved.")
                                    st.rerun()

                    # Steps 2 and 3, in order.
                    def _mark_step(col: str, label: str):
                        days = _mh_fresh("OldMeterHandover", MH_DAY_COLS)
                        _dd = pd.to_datetime(days["date"], errors="coerce").dt.date
                        m = (days["site"] == mh_site) & (_dd == mh_day)
                        if not m.any():
                            st.error("❌ This day isn't marked Received yet.")
                            return
                        days.loc[m, f"{col}_done"] = "1"
                        days.loc[m, f"{col}_at"] = _mh_now()
                        days.loc[m, f"{col}_by"] = current_user_name()
                        if _mh_write("OldMeterHandover", days[MH_DAY_COLS]):
                            mh_log(mh_site, mh_day, f"Marked {label}")
                            st.rerun()

                    with st.container(border=True):
                        st.markdown("**2. Serialing & packing**")
                        if step >= 2:
                            st.caption(f"✅ Done — {_drow['serial_by']}, {_drow['serial_at']}")
                        elif step < 1:
                            st.caption("Pending — mark Received first.")
                        elif locked:
                            st.caption("Pending.")
                        elif st.button("✅ Mark serialing & packing done", width="stretch",
                                       key=f"mh_serial_{mh_site}_{mh_day}"):
                            _mark_step("serial", "Serialing & packing done")
                    with st.container(border=True):
                        st.markdown("**3. Change slips submitted to section office · Ready for MRT**")
                        if step >= 3:
                            st.caption(f"✅ Done — {_drow['slips_by']}, {_drow['slips_at']}")
                        elif step < 2:
                            st.caption("Pending — finish serialing & packing first.")
                        elif locked:
                            st.caption("Pending.")
                        elif st.button("✅ Mark change slips submitted · Ready for MRT", width="stretch",
                                       key=f"mh_slips_{mh_site}_{mh_day}"):
                            _mark_step("slips", "Change slips submitted / Ready for MRT")

                    # Admin: step back one step (logged).
                    if not SUPERVISOR_MODE and step > 0:
                        _last = {1: ("received", "Received"), 2: ("serial", "Serialing & packing done"),
                                 3: ("slips", "Change slips submitted")}[step]
                        if st.button(f"↩️ Undo '{_last[1]}' (admin)", key=f"mh_undo_{mh_site}_{mh_day}"):
                            days = _mh_fresh("OldMeterHandover", MH_DAY_COLS)
                            _dd = pd.to_datetime(days["date"], errors="coerce").dt.date
                            m = (days["site"] == mh_site) & (_dd == mh_day)
                            colname = "received" if _last[0] == "received" else f"{_last[0]}_done"
                            days.loc[m, colname] = ""
                            if _mh_write("OldMeterHandover", days[MH_DAY_COLS]):
                                mh_log(mh_site, mh_day, f"Undid {_last[1]}")
                                st.rerun()

                    # ── The month: summary and MRT ───────────────────────────
                    sec_hdr("list", f"{mh_site} · {month_label(mh_mk)} — summary")
                    summ = mh_month_summary(mh_site, mh_mk)
                    if not summ.empty:
                        tot = {"Installer": "TOTAL", "Login ID": "",
                               **{c: int(summ[c].sum()) for c in summ.columns[2:]}}
                        render_scroll_table(pd.concat([summ, pd.DataFrame([tot])], ignore_index=True))
                    mrt = mh_mrt_row(mh_site, mh_mk)
                    if mrt is not None:
                        st.markdown(f'<div class="info-box" style="margin-bottom:1rem;">✅ <b>Applied for MRT</b> on {mrt["applied_on"]} by '
                                    f'{_html_mod.escape(mrt["applied_by"])} · expected {mrt["expected"]} · received '
                                    f'{mrt["received"]} · missing {mrt["missing"]} · burnt {mrt["burnt"]}</div>',
                                    unsafe_allow_html=True)
                        if not SUPERVISOR_MODE and st.button("↩️ Undo Applied for MRT (admin)",
                                                             key=f"mh_mrt_undo_{mh_site}_{mh_mk}"):
                            cur = _mh_fresh("OldMeterMRT", MH_MRT_COLS)
                            if _mh_write("OldMeterMRT", cur[~((cur["site"] == mh_site) & (cur["month"] == mh_mk))]):
                                mh_log(mh_site, mh_mk, "Undid Applied for MRT")
                                st.rerun()
                    elif _pend:
                        st.markdown(f'<div class="warn-box" style="margin-bottom:1rem;">MRT can be applied for once every install day is '
                                    f'green. Still pending ({len(_pend)}): '
                                    + ", ".join(f"{d:%d %b} {MH_STATUS[status[d]][2]}" for d in _pend)
                                    + "</div>", unsafe_allow_html=True)
                    else:
                        _on = st.date_input("Applied on", value=today_ist(), format="DD/MM/YYYY",
                                            key=f"mh_mrt_on_{mh_site}_{mh_mk}")
                        if st.button(f"✅ Mark {month_label(mh_mk)} Applied for MRT", type="primary",
                                     width="stretch", key=f"mh_mrt_{mh_site}_{mh_mk}"):
                            cur = _mh_fresh("OldMeterMRT", MH_MRT_COLS)
                            s_ = {c: int(summ[c].sum()) if not summ.empty else 0
                                  for c in ("Installs", "Check meters", "Expected", "Received", "Missing", "Burnt")}
                            row = {"site": mh_site, "month": mh_mk, "applied_on": _on.isoformat(),
                                   "applied_by": current_user_name(), "installs": s_["Installs"],
                                   "check_meters": s_["Check meters"], "expected": s_["Expected"],
                                   "received": s_["Received"], "missing": s_["Missing"], "burnt": s_["Burnt"]}
                            if _mh_write("OldMeterMRT", pd.concat([cur, pd.DataFrame([row])], ignore_index=True)[MH_MRT_COLS]):
                                mh_log(mh_site, mh_mk, "Applied for MRT",
                                       f"expected {s_['Expected']}, received {s_['Received']}, "
                                       f"missing {s_['Missing']}, burnt {s_['Burnt']}")
                                st.rerun()

        # ── Installs (read-only, all sites) ────────────────────────────────────
        with mh_t_inst:
            ins = mh_installs()
            cmd = mh_check_meters()
            if ins.empty:
                st.info("No installs recorded from November 2026 yet.")
            else:
                _t = today_ist()
                f1, f2, f3 = st.columns(3)
                with f1:
                    _rng = st.date_input("Dates", value=(max(_t.replace(day=1), MH_START), _t), min_value=MH_START,
                                         format="DD/MM/YYYY", key="mh_i_rng")
                d_from, d_to = (_rng if isinstance(_rng, (list, tuple)) and len(_rng) == 2
                                else (_rng[0], _rng[0]) if isinstance(_rng, (list, tuple)) else (_rng, _rng))
                v = ins[(ins["date"] >= d_from) & (ins["date"] <= d_to)]
                # Only sites with installs in these dates.
                _rsites = [x for x in mh_sites if x in set(v["site"])]
                if st.session_state.get("mh_i_site") not in ["All sites"] + _rsites:
                    st.session_state.pop("mh_i_site", None)
                with f2:
                    _isite = st.selectbox("Site", ["All sites"] + _rsites, key="mh_i_site")
                c = cmd[(cmd["date"] >= d_from) & (cmd["date"] <= d_to)]
                if _isite != "All sites":
                    v, c = v[v["site"] == _isite], c[c["site"] == _isite]
                _techs = sorted(set(v["tech"]))
                with f3:
                    _itech = st.multiselect("Installers", _techs, key="mh_i_tech", placeholder="All installers")
                if _itech:
                    v, c = v[v["tech"].isin(_itech)], c[c["tech"].isin(_itech)]
                if v.empty:
                    st.info("No installs for these filters.")
                else:
                    render_stat_tiles([
                        ("bolt", f"{int(v['n1'].sum()):,}", "1PH", "installs", "normal"),
                        ("bolt", f"{int(v['n3'].sum()):,}", "3PH", "installs", "normal"),
                        ("check", f"{int(c['cm'].sum()) if not c.empty else 0:,}", "Check", "meters", "normal"),
                        ("box", f"{int(v['n1'].sum() + v['n3'].sum()) - (int(c['cm'].sum()) if not c.empty else 0):,}",
                         "Old meters", "expected", "normal"),
                    ])
                    sub_hdr("users", "Installer-wise, by site")
                    piv = (v.assign(n=v["n1"] + v["n3"]).pivot_table(index="tech", columns="site", values="n",
                                                                     aggfunc="sum", fill_value=0))
                    piv["Total"] = piv.sum(axis=1)
                    cmi = c.groupby("tech")["cm"].sum() if not c.empty else pd.Series(dtype=int)
                    piv["Check meters"] = [int(cmi.get(t, 0)) for t in piv.index]
                    piv["Old meters expected"] = piv["Total"] - piv["Check meters"]
                    piv = piv.sort_values("Total", ascending=False).reset_index().rename(columns={"tech": "Installer"})
                    tot = {"Installer": "TOTAL", **{k: int(piv[k].sum()) for k in piv.columns[1:]}}
                    piv_disp = pd.concat([piv, pd.DataFrame([tot])], ignore_index=True)
                    render_scroll_table(piv_disp)
                    sub_hdr("check", "Check meters — no old meter comes back")
                    if c.empty:
                        st.caption("No check meters in these dates.")
                        cm_tbl = pd.DataFrame()
                    else:
                        cm_tbl = c.sort_values(["date", "site", "tech"]).rename(columns={
                            "date": "Date", "site": "Site", "tech": "Installer", "iid": "Login ID", "cm": "Check meters"})
                        cm_tbl["Date"] = pd.to_datetime(cm_tbl["Date"]).dt.strftime("%d %b %Y")
                        cm_tbl = cm_tbl[["Date", "Site", "Installer", "Login ID", "Check meters"]]
                        render_scroll_table(cm_tbl, max_height=420)
                    _daily = v.sort_values(["date", "site", "tech"]).rename(columns={
                        "date": "Date", "site": "Site", "tech": "Installer", "iid": "Login ID", "n1": "1PH", "n3": "3PH"})
                    lazy_download_button(
                        "📥 Download Excel",
                        lambda: _mh_xlsx({"Installer by site": piv_disp, "Check meters": cm_tbl,
                                          "Daily by installer": _daily}),
                        f"Installs_{d_from:%Y%m%d}_{d_to:%Y%m%d}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "mh_i_xlsx")

        # ── Burnt meters (for installer penalties) ─────────────────────────────
        with mh_t_burnt:
            b = _mh_sheet("OldMeterBurnt", MH_BURNT_COLS)
            if b.empty:
                st.info("No burnt meters logged yet. Add them on the Daily handover tab, for the day they came in.")
            else:
                _bm = sorted({x[:7] for x in b["date"] if len(x) >= 7}, reverse=True)
                bc1, bc2 = st.columns(2)
                with bc1:
                    _bmk = st.selectbox("Month", _bm, format_func=month_label, key="mh_b_month")
                with bc2:
                    _bsite = st.selectbox("Site", ["All sites"] + sorted(set(b["site"])), key="mh_b_site")
                bb = b[b["date"].str[:7] == _bmk]
                if _bsite != "All sites":
                    bb = bb[bb["site"] == _bsite]
                sub_hdr("users", "Burnt meters by installer")
                per = bb.groupby(["tech_name", "installer_id"]).size().reset_index(name="Burnt meters") \
                    .sort_values("Burnt meters", ascending=False).rename(
                        columns={"tech_name": "Installer", "installer_id": "Login ID"})
                render_scroll_table(per)
                sub_hdr("list", "Every burnt meter")
                lst = bb.sort_values(["date", "site"]).rename(columns={
                    "date": "Date", "site": "Site", "tech_name": "Installer", "installer_id": "Login ID",
                    "sno": "Consumer SNo", "old_meter_no": "Old Meter SNo", "remarks": "Remarks",
                    "entered_by": "Entered by", "entered_at": "Entered at"})[
                    ["Date", "Site", "Installer", "Login ID", "Consumer SNo", "Old Meter SNo", "Remarks",
                     "Entered by", "Entered at"]]
                render_scroll_table(lst, max_height=480)
                lazy_download_button("📥 Download Excel", lambda: _mh_xlsx({"By installer": per, "Burnt meters": lst}),
                                     f"Burnt_meters_{_bmk}.xlsx",
                                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "mh_b_xlsx")

        # ── Activity log ────────────────────────────────────────────────────────
        with mh_t_log:
            lg = _mh_sheet("OldMeterLog", MH_LOG_COLS)
            if lg.empty:
                st.info("Nothing logged yet.")
            else:
                _ls = st.selectbox("Site", ["All sites"] + sorted(set(lg["site"])), key="mh_log_site")
                if _ls != "All sites":
                    lg = lg[lg["site"] == _ls]
                lg = lg.sort_values("at", ascending=False).rename(columns={
                    "at": "When", "by": "Who", "site": "Site", "date": "Day / month", "action": "Action",
                    "details": "Details"})
                render_scroll_table(lg.head(500), max_height=520)

        # ── Missing and burnt old meters, all sites, one month ─────────────────
        with mh_t_miss:
            _mm = sorted({d.strftime("%Y-%m") for d in mh_installs()["date"]}, reverse=True)
            if not _mm:
                st.info("No installs recorded from November 2026 yet.")
            else:
                _mk = st.selectbox("Month", _mm, format_func=month_label, key="mh_miss_month")
                M = mh_all_sites_month(_mk)
                miss, _ = mh_missing_lists(M["lines"])
                _nm = int(miss["Missing"].sum())
                render_stat_tiles([
                    ("alert", f"{_nm:,}", "Missing", "on received days", "danger" if _nm else "normal"),
                    ("users", f"{miss['Login ID'].nunique():,}", "Installers", "with missing", "normal"),
                ])
                _md = _chart_df_missing(M["lines"])
                if not _md.empty:
                    _my, _mm_ = int(_mk[:4]), int(_mk[5:7])
                    show_chart(chart_missing(_md, chart_days(date(_my, _mm_, 1), date(
                        _my, _mm_, calendar.monthrange(_my, _mm_)[1]))), key=f"ch_missing_{_mk}")
                if miss.empty:
                    st.success("✅ No missing old meters this month.")
                else:
                    _miss_show = pd.concat([miss, pd.DataFrame([{"Date": "TOTAL", "Missing": _nm}])],
                                           ignore_index=True).fillna("")
                    render_scroll_table(_miss_show, max_height=480)
                    lazy_download_button(
                        "📥 Download Excel", lambda: _mh_xlsx({"Missing": _miss_show}),
                        f"Missing_old_meters_{_mk}.xlsx",
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "mh_miss_xlsx")


# ═══════════════════════════════════════════════════════════════════════════════
#  HR — offer letters, payslips, employee records, roles
# ═══════════════════════════════════════════════════════════════════════════════
with tab_hr:
    if tab_hr.open:   # only the open tab runs (tabs are created with on_change="rerun")
        tab_action_bar("hr")
        _hr_today = today_ist()
        _hr_emp = hr_load_employees()
        _hr_roles = hr_load_roles()
        _hr_emp_missing = hr_sheet_missing("Employees")
        _hr_roles_missing = hr_sheet_missing("Roles")
        hv = st.session_state.setdefault("hr_form_version", 0)

        def _hr_setup_note(sheet: str, header: str):
            st.markdown(
                f'<div class="warn-box">The <b>{sheet}</b> tab doesn\'t exist in the Google Sheet yet. Create a tab '
                f'named <b>{sheet}</b> with this header row, then tap Refresh:<br/><code>{header}</code></div>',
                unsafe_allow_html=True)

        def _hr_format_choice(key: str) -> str:
            pick = st.radio("File format", ["PDF", "Word (.docx)"], horizontal=True, key=key)
            return "docx" if pick.startswith("Word") else "pdf"

        hr_t_offer, hr_t_slip, hr_t_emp, hr_t_roles = st.tabs(["Offer Letter", "Payslip", "Employees", "Roles"])

        # ── Offer letter ───────────────────────────────────────────────────────
        with hr_t_offer:
            sec_hdr("file", "Offer Letter")
            if _hr_emp_missing:
                _hr_setup_note("Employees", ", ".join(HR_EMP_COLS))
            _ol_has_emps = not _hr_emp.empty
            ol_mode = st.radio("Letter for", ["New employee", "Existing employee"], horizontal=True, key="hr_ol_mode",
                               disabled=not _ol_has_emps,
                               help=None if _ol_has_emps else "Add employees first to issue them a letter.")
            _ex = None
            if ol_mode == "Existing employee" and _ol_has_emps:
                _ex_labels = {r["emp_id"]: f"{r['emp_id']} — {r['name']} ({r['designation']})" for _, r in _hr_emp.iterrows()}
                _ex_id = st.selectbox("Employee", list(_ex_labels), format_func=_ex_labels.get, key="hr_ol_existing")
                _ex = _hr_emp[_hr_emp["emp_id"] == _ex_id].iloc[0]
                st.markdown('<div class="info-box">Filled in from their record. Changes here affect only this letter; '
                            'to change the record itself, use the Employees tab.</div>', unsafe_allow_html=True)
            # Widget keys carry the employee, so picking someone else refills every
            # field from their record instead of keeping the previous person's text.
            _tag = f"{hv}_ex_{hr_slug(_ex['emp_id'])}" if _ex is not None else f"{hv}"
            _role_opts = list(_hr_roles) + ["Other (type below)"]
            if _ex is not None:
                _d_sal = _ex["salutation"] if _ex["salutation"] in ("Mr.", "Ms.", "Mrs.") else "Mr."
                _d_role = _ex["designation"] if _ex["designation"] in _hr_roles else "Other (type below)"
                _d_custom = "" if _ex["designation"] in _hr_roles else _ex["designation"]
                _jd0 = pd.to_datetime(_ex["joining_date"], errors="coerce")
                _d_join = _jd0.date() if pd.notna(_jd0) else _hr_today
                _d_name, _d_place, _d_salary = _ex["name"], (_ex["location"] or "Vijayawada"), int(_ex["monthly_salary"])
            else:
                _d_sal, _d_role, _d_custom, _d_join = "Mr.", _role_opts[0], "", _hr_today
                _d_name, _d_place, _d_salary = "", "Vijayawada", 0
            oc1, oc2 = st.columns([1, 3])
            with oc1:
                ol_sal = st.selectbox("Title", ["Mr.", "Ms.", "Mrs."], index=["Mr.", "Ms.", "Mrs."].index(_d_sal),
                                      key=f"hr_ol_sal_{_tag}")
            with oc2:
                ol_name = st.text_input("Employee name", value=_d_name, key=f"hr_ol_name_{_tag}", placeholder="e.g. Ravi Kumar")
            oc3, oc4 = st.columns(2)
            with oc3:
                ol_role = st.selectbox("Designation", _role_opts, index=_role_opts.index(_d_role), key=f"hr_ol_role_{_tag}")
            _is_other = ol_role.startswith("Other")
            with oc4:
                ol_custom = st.text_input("Custom designation", value=_d_custom, key=f"hr_ol_custom_{_tag}",
                                          disabled=not _is_other, placeholder="Only for 'Other'")
            ol_designation = (ol_custom if _is_other else ol_role).strip()
            oc5, oc6 = st.columns(2)
            with oc5:
                ol_place = st.text_input("Place of work", value=_d_place, key=f"hr_ol_place_{_tag}")
            with oc6:
                ol_join = st.date_input("Date of joining", value=_d_join, key=f"hr_ol_join_{_tag}")
            oc7, oc8 = st.columns(2)
            with oc7:
                ol_salary = st.number_input("Monthly gross salary (Rs.)", min_value=0, step=500, value=_d_salary,
                                            key=f"hr_ol_salary_{_tag}")
            with oc8:
                ol_date = st.date_input("Letter date", value=_hr_today, key=f"hr_ol_date_{_tag}")
            if ol_salary:
                st.markdown(f'<div class="info-box">Rs. {hr_inr(ol_salary)} per month &nbsp;·&nbsp; '
                            f'Rs. {hr_inr(ol_salary * 12)} per annum</div>', unsafe_allow_html=True)

            _base = _hr_roles.get(ol_role, {"duties": [], "schedule": ""})
            _duties_default, _sched_default = "\n".join(_base["duties"]), _base["schedule"]
            # The key carries a fingerprint of the saved role, so editing a role in
            # the Roles tab refreshes these boxes instead of showing stale text.
            _fp = hashlib.md5((_duties_default + "|" + _sched_default).encode()).hexdigest()[:6]
            ol_duties = st.text_area("Role and responsibilities (one per line)", value=_duties_default, height=170,
                                     key=f"hr_ol_duties_{_tag}_{hr_slug(ol_role)}_{_fp}")
            ol_sched = st.text_area("Working schedule", value=_sched_default, height=88,
                                    key=f"hr_ol_sched_{_tag}_{hr_slug(ol_role)}_{_fp}")
            ol_extra = st.text_area("Additional terms (optional)", value="", height=70, key=f"hr_ol_extra_{_tag}",
                                    placeholder="e.g. accommodation, travel allowance")
            oc9, oc10 = st.columns(2)
            with oc9:
                ol_project = st.text_input("Project", value=HR_DEFAULT_PROJECT, key=f"hr_ol_project_{_tag}",
                                           help="Leave blank to leave the project out of the letter.")
            with oc10:
                ol_signer = st.text_input("Signed by", value=HR_SIGNATORY, key=f"hr_ol_signer_{_tag}")
            ol_fmt = _hr_format_choice(f"hr_ol_fmt_{_tag}")
            ol_sign = st.checkbox("Include signature and seal", value=True, key=f"hr_ol_sign_{_tag}",
                                  help="Untick to leave the space blank for a wet signature and seal.")
            if _ex is None:
                ol_add = st.checkbox("Add to employee records", value=not _hr_emp_missing, disabled=_hr_emp_missing,
                                     key=f"hr_ol_add_{hv}")
                _sug_id = hr_next_emp_id(_hr_emp["emp_id"])
                ol_empid = st.text_input("Employee ID", value=_sug_id, key=f"hr_ol_empid_{hv}_{_sug_id}") if ol_add else ""
            else:
                ol_add, ol_empid = False, _ex["emp_id"]
            # An existing employee keeps the reference already on their record, so a
            # reissued letter carries the same number; otherwise the next one is used.
            _ref_on_record = _ex is not None and bool(_ex["offer_ref"])
            _ref = _ex["offer_ref"] if _ref_on_record else hr_next_offer_ref(_hr_emp["offer_ref"], ol_date)
            st.caption(f"Reference: {_ref}" + (" (from their record)" if _ref_on_record else ""))

            if st.button("Generate Offer Letter", type="primary", width="stretch", key="hr_ol_go"):
                errs = []
                if not ol_name.strip():
                    errs.append("Enter the employee's name.")
                if not ol_designation:
                    errs.append("Enter the designation.")
                if not ol_place.strip():
                    errs.append("Enter the place of work.")
                if ol_salary <= 0:
                    errs.append("Enter the monthly salary.")
                if ol_add and not ol_empid.strip():
                    errs.append("Enter an employee ID.")
                if ol_add and ol_empid.strip().upper() in set(_hr_emp["emp_id"].str.upper()):
                    errs.append(f"{ol_empid.strip()} is already in the employee records.")
                if ol_fmt == "docx" and not HR_DOCX_OK:
                    errs.append("Word output needs python-docx in requirements.txt. Choose PDF for now.")
                if errs:
                    st.error("❌ " + " ".join(errs))
                else:
                    try:
                        _bytes = hr_build_offer_letter(
                            ol_fmt, hr_logo_bytes(), name=ol_name.strip(), designation=ol_designation,
                            place=ol_place.strip(), joining=ol_join, monthly_salary=int(ol_salary),
                            letter_date=ol_date, ref_no=_ref, salutation=ol_sal, duties=ol_duties.split("\n"),
                            schedule=ol_sched, additional=ol_extra, project=ol_project.strip(),
                            signatory=ol_signer.strip() or HR_SIGNATORY, **hr_sign_kwargs(ol_sign))
                    except Exception as e:
                        st.error(f"❌ Couldn't build the letter ({e}).")
                    else:
                        st.session_state["hr_offer_file"] = {
                            "bytes": _bytes, "mime": HR_MIME[ol_fmt],
                            "name": f"Offer_Letter_{hr_slug(ol_name)}.{ol_fmt}",
                            "label": f"{ol_name.strip()} ({ol_fmt.upper()})"}
                        if ol_add:
                            _saved = hr_add_employee({
                                "emp_id": ol_empid.strip(), "name": ol_name.strip(), "salutation": ol_sal,
                                "designation": ol_designation, "location": ol_place.strip(),
                                "monthly_salary": int(ol_salary), "joining_date": ol_join.isoformat(),
                                "bank": "", "account_no": "", "pan": "", "pf_no": "", "status": "Active",
                                "offer_ref": _ref})
                            if _saved:
                                st.session_state["hr_form_version"] = hv + 1
                                st.success(f"✅ Offer letter ready. {ol_empid.strip()} added to the employee records.")
                                st.rerun()
                            else:
                                st.warning("⚠️ The letter is ready below, but the employee record wasn't saved.")
                        elif _ex is not None and not _ref_on_record:
                            # First letter for someone already on the records:
                            # note the reference on their record so the number is
                            # used once and a reissue repeats it.
                            _upd = _hr_emp.copy()
                            _upd.loc[_upd["emp_id"] == _ex["emp_id"], "offer_ref"] = _ref
                            if hr_save_employees(_upd):
                                st.success(f"✅ Offer letter ready. Reference {_ref} saved to {_ex['emp_id']}'s record.")
                                st.rerun()
                            else:
                                st.warning("⚠️ The letter is ready below, but the reference wasn't saved to the record.")
                        else:
                            st.success("✅ Offer letter ready.")
            _f = st.session_state.get("hr_offer_file")
            if _f:
                download_button(f"📥 Download {_f['label']}", data=_f["bytes"], file_name=_f["name"],
                                   mime=_f["mime"], key="hr_dl_offer", on_click="ignore", width="stretch")

        # ── Payslip ────────────────────────────────────────────────────────────
        with hr_t_slip:
            sec_hdr("receipt", "Payslip")
            _act = _hr_emp[_hr_emp["status"].str.lower() != "exited"]
            if _hr_emp_missing:
                _hr_setup_note("Employees", ", ".join(HR_EMP_COLS))
            elif _act.empty:
                st.info("No employees yet. Add them in the Employees tab, or tick 'Add to employee records' "
                        "when generating an offer letter.")
            else:
                _labels = {r["emp_id"]: f"{r['emp_id']} — {r['name']} ({r['designation']})" for _, r in _act.iterrows()}
                ps_emp_id = st.selectbox("Employee", list(_labels), format_func=_labels.get, key="hr_ps_emp")
                emp = _act[_act["emp_id"] == ps_emp_id].iloc[0]
                _months = []
                _y, _m = _hr_today.year, _hr_today.month
                for _ in range(12):
                    _months.append(f"{_y:04d}-{_m:02d}")
                    _m -= 1
                    if _m == 0:
                        _y, _m = _y - 1, 12
                ps_month = st.selectbox("Month", _months, index=1, format_func=month_label, key="hr_ps_month")
                _py, _pm = int(ps_month[:4]), int(ps_month[5:])
                _month_long = datetime(_py, _pm, 1).strftime("%B %Y")
                _dim = calendar.monthrange(_py, _pm)[1]
                _jd = pd.to_datetime(emp["joining_date"], errors="coerce")
                if pd.notna(_jd) and ps_month < _jd.strftime("%Y-%m"):
                    st.markdown(f'<div class="warn-box">{emp["name"]} joined in {_jd.strftime("%B %Y")}, after '
                                f'{_month_long}.</div>', unsafe_allow_html=True)

                ps_salary = st.number_input("Monthly gross salary (Rs.)", min_value=0, step=500,
                                            value=int(emp["monthly_salary"]), key=f"hr_ps_sal_{ps_emp_id}")
                pc1, pc2, pc3 = st.columns(3)
                with pc1:
                    ps_wd = st.number_input("Working days", min_value=1, max_value=31, value=_dim, step=1,
                                            key=f"hr_ps_wd_{ps_month}",
                                            help="The days in the month. Pay is the full monthly amount; "
                                                 "attendance is shown on the slip, not prorated.")
                with pc2:
                    ps_ph = st.number_input("Public holidays", min_value=0, max_value=31, value=0, step=1,
                                            key=f"hr_ps_ph_{ps_month}")
                with pc3:
                    ps_dp = min(st.number_input("Days present", min_value=0, max_value=31, value=_dim, step=1,
                                                key=f"hr_ps_dp_{ps_emp_id}_{ps_month}"), ps_wd)
                dc1, dc2, dc3 = st.columns(3)
                with dc1:
                    ps_pt = st.number_input("Professional tax (Rs.)", min_value=0, step=50,
                                            value=hr_professional_tax(ps_salary), key=f"hr_ps_pt_{ps_emp_id}_{ps_salary}",
                                            help="Andhra Pradesh / Telangana slab: nil to 15,000; 150 to 20,000; 200 above.")
                with dc2:
                    ps_tds = st.number_input("TDS (Rs.)", min_value=0, step=100, value=0, key=f"hr_ps_tds_{ps_emp_id}")
                with dc3:
                    ps_other = st.number_input("Other deductions (Rs.)", min_value=0, step=100, value=0,
                                               key=f"hr_ps_other_{ps_emp_id}", help="Loans, advances, loss of pay.")
                with st.expander("Salary breakup (edit if needed)"):
                    _split = pd.DataFrame(hr_salary_split(ps_salary), columns=["Component", "Amount (Rs.)"])
                    _edited = st.data_editor(
                        _split, hide_index=True, width="stretch", disabled=["Component"],
                        key=f"hr_ps_split_{ps_emp_id}_{ps_salary}",
                        column_config={"Amount (Rs.)": st.column_config.NumberColumn(min_value=0, step=100, format="%d")},
                        height=dataframe_height(len(_split)))
                ps_earnings = [(r["Component"], int(r["Amount (Rs.)"] or 0)) for _, r in _edited.iterrows()]
                ps_remarks = st.text_input("Remarks (optional)", key=f"hr_ps_remarks_{ps_emp_id}")
                _fig = hr_payslip_figures(ps_earnings, ps_pt, ps_tds, ps_other, ps_wd, ps_ph, ps_dp)
                if _fig["gross"] != ps_salary:
                    st.markdown(f'<div class="warn-box">The breakup adds up to Rs. {hr_inr(_fig["gross"])}, not the '
                                f'salary of Rs. {hr_inr(ps_salary)}. The payslip uses the breakup total.</div>',
                                unsafe_allow_html=True)
                render_stat_tiles([
                    ("rupee", hr_inr(_fig["gross"]), "Gross", "Rs.", "normal"),
                    ("wallet", hr_inr(_fig["total_deductions"]), "Deductions", "Rs.", "normal"),
                    ("rupee", hr_inr(_fig["net"]), "Net pay", "Rs.", "normal"),
                    ("calendar", f"{_fig['effective']}", "Effective", "days", "normal"),
                ])
                ps_fmt = _hr_format_choice("hr_ps_fmt")
                ps_sign = st.checkbox("Include signature and seal", value=True, key="hr_ps_sign",
                                      help="Untick to leave the space blank for a wet signature and seal.")
                if st.button("Generate Payslip", type="primary", width="stretch", key="hr_ps_go"):
                    if ps_fmt == "docx" and not HR_DOCX_OK:
                        st.error("❌ Word output needs python-docx in requirements.txt. Choose PDF for now.")
                    else:
                        try:
                            _pb = hr_build_payslip(
                                ps_fmt, hr_logo_bytes(), month_label=_month_long, name=emp["name"],
                                emp_id=emp["emp_id"], designation=emp["designation"], location=emp["location"],
                                earnings=ps_earnings, working_days=ps_wd, public_holidays=ps_ph, days_present=ps_dp,
                                pt=ps_pt, tds=ps_tds, other=ps_other, bank=emp["bank"], account=emp["account_no"],
                                pan=emp["pan"], pf=emp["pf_no"], remarks=ps_remarks.strip(),
                                salutation=emp["salutation"] or "Mr.", **hr_sign_kwargs(ps_sign))
                        except Exception as e:
                            st.error(f"❌ Couldn't build the payslip ({e}).")
                        else:
                            st.session_state["hr_slip_file"] = {
                                "bytes": _pb, "mime": HR_MIME[ps_fmt],
                                "name": f"Payslip_{hr_slug(emp['emp_id'])}_{ps_month}.{ps_fmt}",
                                "label": f"{emp['name']} — {_month_long} ({ps_fmt.upper()})"}
                            st.success("✅ Payslip ready.")
                _pf = st.session_state.get("hr_slip_file")
                if _pf:
                    download_button(f"📥 Download {_pf['label']}", data=_pf["bytes"], file_name=_pf["name"],
                                       mime=_pf["mime"], key="hr_dl_slip", on_click="ignore", width="stretch")

        # ── Employees ──────────────────────────────────────────────────────────
        with hr_t_emp:
            sec_hdr("users", "Employee Records")
            if _hr_emp_missing:
                _hr_setup_note("Employees", ", ".join(HR_EMP_COLS))
            with st.expander("Add an employee"):
                ae1, ae2, ae3 = st.columns([1, 1, 3])
                with ae1:
                    _ae_sug = hr_next_emp_id(_hr_emp["emp_id"])
                    ae_id = st.text_input("Employee ID", value=_ae_sug, key=f"hr_ae_id_{hv}_{_ae_sug}")
                with ae2:
                    ae_sal = st.selectbox("Title", ["Mr.", "Ms.", "Mrs."], key=f"hr_ae_sal_{hv}")
                with ae3:
                    ae_name = st.text_input("Name", key=f"hr_ae_name_{hv}")
                ae4, ae5 = st.columns(2)
                with ae4:
                    ae_role = st.selectbox("Designation", list(_hr_roles) + ["Other (type below)"], key=f"hr_ae_role_{hv}")
                with ae5:
                    ae_custom = st.text_input("Custom designation", key=f"hr_ae_custom_{hv}",
                                              disabled=not ae_role.startswith("Other"))
                ae6, ae7, ae8 = st.columns(3)
                with ae6:
                    ae_loc = st.text_input("Location", value="Vijayawada", key=f"hr_ae_loc_{hv}")
                with ae7:
                    ae_pay = st.number_input("Monthly gross salary (Rs.)", min_value=0, step=500, value=0, key=f"hr_ae_pay_{hv}")
                with ae8:
                    ae_join = st.date_input("Date of joining", value=_hr_today, key=f"hr_ae_join_{hv}")
                ae9, ae10, ae11, ae12 = st.columns(4)
                with ae9:
                    ae_bank = st.text_input("Bank", key=f"hr_ae_bank_{hv}")
                with ae10:
                    ae_acc = st.text_input("Account number", key=f"hr_ae_acc_{hv}")
                with ae11:
                    ae_pan = st.text_input("PAN", key=f"hr_ae_pan_{hv}")
                with ae12:
                    ae_pf = st.text_input("PF number", key=f"hr_ae_pf_{hv}")
                if st.button("Add Employee", type="primary", width="stretch", key="hr_ae_go",
                             disabled=_hr_emp_missing):
                    _des = (ae_custom if ae_role.startswith("Other") else ae_role).strip()
                    if not ae_id.strip() or not ae_name.strip() or not _des:
                        st.error("❌ Employee ID, name and designation are required.")
                    elif ae_id.strip().upper() in set(_hr_emp["emp_id"].str.upper()):
                        st.error(f"❌ {ae_id.strip()} already exists.")
                    elif hr_add_employee({
                            "emp_id": ae_id.strip(), "name": ae_name.strip(), "salutation": ae_sal, "designation": _des,
                            "location": ae_loc.strip(), "monthly_salary": int(ae_pay), "joining_date": ae_join.isoformat(),
                            "bank": ae_bank.strip(), "account_no": ae_acc.strip(), "pan": ae_pan.strip().upper(),
                            "pf_no": ae_pf.strip(), "status": "Active", "offer_ref": ""}):
                        st.session_state["hr_form_version"] = hv + 1
                        st.success(f"✅ {ae_id.strip()} — {ae_name.strip()} added.")
                        st.rerun()

            if _hr_emp.empty:
                if not _hr_emp_missing:
                    st.info("No employees yet.")
            else:
                _view = _hr_emp.drop(columns=["offer_ref"]).copy()
                _view["joining_date"] = pd.to_datetime(_view["joining_date"], errors="coerce").dt.date
                _view["joining_date"] = _view["joining_date"].map(lambda d: d if pd.notna(d) else None)
                _view.insert(0, "Delete", False)
                _ed = st.data_editor(
                    _view, hide_index=True, width="stretch", disabled=["emp_id"],
                    key=f"hr_emp_editor_{_sheet_version('Employees')}",
                    column_config={
                        "emp_id": st.column_config.TextColumn("ID"),
                        "salutation": st.column_config.SelectboxColumn("Title", options=["Mr.", "Ms.", "Mrs."]),
                        "name": st.column_config.TextColumn("Name"),
                        "designation": st.column_config.TextColumn("Designation"),
                        "location": st.column_config.TextColumn("Location"),
                        "monthly_salary": st.column_config.NumberColumn("Salary (Rs.)", min_value=0, step=500, format="%d"),
                        "joining_date": st.column_config.DateColumn("Joined", format="DD MMM YYYY"),
                        "bank": st.column_config.TextColumn("Bank"),
                        "account_no": st.column_config.TextColumn("Account No."),
                        "pan": st.column_config.TextColumn("PAN"),
                        "pf_no": st.column_config.TextColumn("PF No."),
                        "status": st.column_config.SelectboxColumn("Status", options=["Active", "Exited"]),
                    },
                    height=dataframe_height(len(_view), max_px=480))
                _n_del = int(_ed["Delete"].sum())
                st.caption("Mark someone as Exited to keep their record but drop them from the payslip list. "
                           "Account and PF numbers are saved with a leading # so Google Sheets keeps them as text.")
                if st.button(f"💾 Save Changes{f' (deleting {_n_del})' if _n_del else ''}", type="primary",
                             width="stretch", key="hr_emp_save", disabled=_hr_emp_missing):
                    _keep = hr_prepare_saved_employees(_ed, _hr_emp)
                    if hr_save_employees(_keep):
                        st.success("✅ Employee records updated.")
                        st.rerun()

        # ── Roles ──────────────────────────────────────────────────────────────
        with hr_t_roles:
            sec_hdr("list", "Roles")
            st.markdown('<div class="info-box">The responsibilities and working schedule offered for each role in the '
                        'offer letter. Edit a built-in role or add your own. They can still be changed on each letter.'
                        '</div>', unsafe_allow_html=True)
            if _hr_roles_missing:
                _hr_setup_note("Roles", ", ".join(HR_ROLE_COLS))
            _pick = st.selectbox("Role", list(_hr_roles) + ["+ New role"], key="hr_role_pick",
                                 format_func=lambda k: k if k == "+ New role" else
                                 f"{k}  ·  {'saved' if _hr_roles[k]['saved'] else 'built-in'}")
            if _pick == "+ New role":
                _role_name = st.text_input("Designation", key="hr_role_new", placeholder="e.g. Accounts Executive").strip()
                _cur = {"duties": [], "schedule": "", "saved": False}
            else:
                _role_name, _cur = _pick, _hr_roles[_pick]
            _rfp = hashlib.md5(("|".join(_cur["duties"]) + _cur["schedule"]).encode()).hexdigest()[:6]
            _rd = st.text_area("Responsibilities (one per line)", value="\n".join(_cur["duties"]), height=220,
                               key=f"hr_role_duties_{hr_slug(_pick)}_{_rfp}")
            _rs = st.text_area("Working schedule", value=_cur["schedule"], height=90,
                               key=f"hr_role_sched_{hr_slug(_pick)}_{_rfp}")
            rb1, rb2 = st.columns(2)
            with rb1:
                if st.button("Save Role", type="primary", width="stretch", key="hr_role_save",
                             disabled=_hr_roles_missing):
                    if not _role_name:
                        st.error("❌ Enter a designation.")
                    elif not [d for d in _rd.split("\n") if d.strip()]:
                        st.error("❌ Add at least one responsibility.")
                    elif hr_save_role(_role_name, _rd, _rs):
                        st.success(f"✅ {_role_name} saved.")
                        st.rerun()
            with rb2:
                if _cur.get("saved"):
                    _builtin = _pick in HR_DEFAULT_ROLES
                    if st.button("Revert to built-in" if _builtin else "Delete role", width="stretch",
                                 key="hr_role_del"):
                        if hr_delete_role(_pick):
                            st.success(f"✅ {_pick} {'reverted' if _builtin else 'deleted'}.")
                            st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
#  ADMIN
# ═══════════════════════════════════════════════════════════════════════════════
with tab_admin:
    if tab_admin.open:   # only the open tab runs (tabs are created with on_change="rerun")
        tab_action_bar("admin")
        # App version lives here rather than in the header: it is only needed to
        # confirm which build is live after a deploy.
        st.markdown(f'<div class="info-box">App version <b>v{APP_VERSION}</b></div>', unsafe_allow_html=True)
        if st.button("🔓 Log Out This Browser", width="stretch", key="logout_btn"):
            st.session_state["authenticated"] = False
            if "k" in st.query_params:
                del st.query_params["k"]
            html_frame("""
        <script>
        try { window.parent.localStorage.removeItem('vja_remember_token'); } catch (e) {}
        </script>
        """, height=0)
            st.rerun()

        st.markdown("""
    <div class="warn-box" style="background:var(--surface-000);border-color:var(--hairline);color:var(--ink-600);">
    💡 <b>Tip:</b> Add one or several at once below, review them as cards, then Save Batch.
    Existing entries are listed further down as cards — tap ✏️ Edit to change details or toggle
    Active/Inactive, or 🗑️ to delete.
    </div>
    """, unsafe_allow_html=True)

        # ── Monthly install target ────────────────────────────────────────────────
        sec_hdr("target", "Monthly Install Target & Working Days")
        # Month picker so a target can be set ahead: this month, or any of the
        # next twelve. Months without one of their own use the default below.
        _today_adm = today_ist()
        _mo_opts = []
        _yy, _mm = _today_adm.year, _today_adm.month
        for _ in range(13):
            _mo_opts.append(f"{_yy:04d}-{_mm:02d}")
            _mm = 1 if _mm == 12 else _mm + 1
            _yy = _yy + 1 if _mm == 1 else _yy
        tm1, tm2, tm3 = st.columns([1.2, 1, 1])
        with tm1:
            tgt_month = st.selectbox("Target for month", _mo_opts, format_func=month_label, key="target_month_pick")
        with tm2:
            _cur = target_for_month(tgt_month)
            month_target_in = st.number_input("Installs target", min_value=0, step=100,
                                              value=int(_cur), key=f"month_target_{tgt_month}")
        with tm3:
            st.write("")
            if st.button("Save Month Target", type="primary", width="stretch", key="save_month_target"):
                if save_settings({f"monthly_install_target:{tgt_month}": int(month_target_in)}):
                    st.success(f"{month_label(tgt_month)} target set to {int(month_target_in):,}.")
                    st.rerun()

        with st.expander(f"Site targets for {month_label(tgt_month)} (optional)"):
            _site_vals = {}
            _sc = st.columns(max(1, min(4, len(active_locs))))
            for i, _site in enumerate(active_locs):
                with _sc[i % len(_sc)]:
                    _site_vals[_site] = st.number_input(
                        _site, min_value=0, step=50, value=int(site_target_for(_site, tgt_month) or 0),
                        key=f"site_target_{_site}_{tgt_month}")
            _sum = sum(_site_vals.values())
            if _sum:
                st.markdown(f'<div class="info-box">Site targets add up to <b>{_sum:,}</b>'
                            + (f' — the month target is {int(month_target_in):,}.' if int(month_target_in) != _sum else '.')
                            + '</div>', unsafe_allow_html=True)
            if st.button("Save Site Targets", width="stretch", key="save_site_targets"):
                if save_settings({f"site_target:{k}:{tgt_month}": int(v) for k, v in _site_vals.items()}):
                    st.success(f"Site targets saved for {month_label(tgt_month)}.")
                    st.rerun()

        _sups_t = [r for r in supervisor_records() if r["name"]]
        with st.expander(f"Supervisor targets for {month_label(tgt_month)} (optional)",
                         expanded=False):
            if not _sups_t:
                st.info("No supervisors yet — add them under Supervisors below.")
            else:
                st.caption("Each supervisor sees their own target in the supervisor app. Left at 0, their "
                           "sites' targets are added up instead (supervisors who share sites can each have "
                           "their own target).")
                _sup_vals = {}
                _stc = st.columns(max(1, min(4, len(_sups_t))))
                for i, _r in enumerate(_sups_t):
                    with _stc[i % len(_stc)]:
                        _sup_vals[_r["id"]] = st.number_input(
                            _r["name"], min_value=0, step=50,
                            value=int(supervisor_target_for(_r["id"], tgt_month) or 0),
                            key=f"sup_target_{_r['id']}_{tgt_month}")
                if st.button("Save Supervisor Targets", width="stretch", key="save_sup_targets"):
                    if save_settings({f"sup_target:{k}:{tgt_month}": int(v) for k, v in _sup_vals.items()}):
                        st.success(f"Supervisor targets saved for {month_label(tgt_month)}.")
                        st.rerun()
                # Progress: installs so far at each supervisor's sites.
                _mi = df_installations_master
                if not _mi.empty and has_col(_mi, "date", "location", "qty_1ph", "qty_3ph"):
                    _mi = _mi[_mi["date"].astype(str).str[:7] == tgt_month]
                    _al = load_location_aliases()
                    _mi_keys = _mi["location"].astype(str).map(lambda v: _scope_key(v, _al))
                    _mi_n = safe_numeric_col(_mi, "qty_1ph") + safe_numeric_col(_mi, "qty_3ph")
                    _prog = []
                    for _r in _sups_t:
                        _keys = {_scope_key(l, _al) for l in _r["locations"]}
                        _done = int(_mi_n[_mi_keys.isin(_keys)].sum()) if _keys else 0
                        _t = supervisor_target_for(_r["id"], tgt_month) or sum(
                            site_target_for(l, tgt_month) or 0 for l in _r["locations"])
                        _prog.append({"Supervisor": _r["name"], "Locations": ", ".join(_r["locations"]) or "—",
                                      "Target": f"{_t:,}" if _t else "—", "Installed": f"{_done:,}",
                                      "Of target": f"{_done / _t * 100:.0f}%" if _t else "—"})
                    render_scroll_table(pd.DataFrame(_prog))

        _set_targets = months_with_targets()
        if _set_targets:
            _rows = [{"Month": month_label(k), "Target": f"{v:,}",
                      "": "in use now" if k == month_key(_today_adm) else ""} for k, v in _set_targets.items()]
            with st.expander(f"Months with their own target ({len(_set_targets)})"):
                render_scroll_table(pd.DataFrame(_rows))
                _clear = st.selectbox("Remove a month's target", ["—"] + list(_set_targets), key="clear_month_target",
                                      format_func=lambda k: k if k == "—" else month_label(k))
                if _clear != "—" and st.button(f"Remove {month_label(_clear)}", width="stretch", key="do_clear_month_target"):
                    _df = get_data("Settings")
                    _df = _df[_df["key"].astype(str).str.strip() != f"monthly_install_target:{_clear}"]
                    if safe_update("Settings", _df):
                        st.success(f"{month_label(_clear)} now uses the default target.")
                        st.rerun()

        tg1, tg2, tg3 = st.columns(3)
        with tg1:
            new_target = st.number_input("Default target (months without their own)", min_value=0, step=100,
                                         value=int(MONTHLY_TARGET), key="monthly_target_input")
        with tg2:
            new_wd_start = st.number_input("Working days from", min_value=1, max_value=31, step=1,
                                           value=int(WORK_DAY_START), key="work_day_start_input")
        with tg3:
            new_wd_end = st.number_input("to", min_value=1, max_value=31, step=1,
                                         value=int(WORK_DAY_END), key="work_day_end_input")

        if new_wd_end < new_wd_start:
            st.markdown('<div class="danger-box">The last working day must not be before the first.</div>',
                        unsafe_allow_html=True)
        else:
            _last = calendar.monthrange(_today_adm.year, _today_adm.month)[1]
            _hol_here = sum(1 for dd in range(int(new_wd_start), min(int(new_wd_end), _last) + 1)
                            if is_holiday(date(_today_adm.year, _today_adm.month, dd)))
            _days = max(0, min(int(new_wd_end), _last) - int(new_wd_start) + 1) - _hol_here
            st.markdown(
                f'<div class="info-box">Day {int(new_wd_start)} to {int(new_wd_end)}'
                + (f', less {_hol_here} holiday(s)' if _hol_here else '') + ' — '
                f'<b>{_days}</b> working days in {month_label(month_key(_today_adm))}'
                + (f', {new_target / _days:,.0f} installs/day to reach {int(new_target):,}.' if _days and new_target else '.')
                + '</div>', unsafe_allow_html=True)

        if st.button("Save", type="primary", width="stretch", key="save_monthly_target",
                     disabled=new_wd_end < new_wd_start):
            if save_settings({"monthly_install_target": int(new_target),
                              "work_day_start": int(new_wd_start),
                              "work_day_end": int(new_wd_end)}):
                st.success(f"Target {int(new_target):,}, working days {int(new_wd_start)}–{int(new_wd_end)}.")
                st.rerun()

        # ── Holidays ──────────────────────────────────────────────────────────
        # Days inside the working window when no work is done (Dasara, Diwali).
        sub_hdr("calendar", "Holidays")
        st.markdown(
            f'<div class="info-box">Days between day {WORK_DAY_START} and {WORK_DAY_END} when no work is done — '
            'Dasara, Diwali and other public holidays. They come off the working days left, the installs '
            'needed per day and the forecast, and show as “Hol” on the Analytics calendar.</div>',
            unsafe_allow_html=True)
        if "holiday_form_version" not in st.session_state:
            st.session_state["holiday_form_version"] = 0
        hv = st.session_state["holiday_form_version"]
        hc1, hc2 = st.columns(2)
        with hc1:
            hol_dates = st.date_input("Date(s)", value=[], key=f"holiday_dates_{hv}", format="DD/MM/YYYY",
                                      help="Pick one day, or a start and end day for a run of holidays (e.g. 20–21 Oct).")
        with hc2:
            hol_name = st.text_input("Holiday name", key=f"holiday_name_{hv}", placeholder="e.g. Dasara")
        if isinstance(hol_dates, (list, tuple)):
            _hd = list(hol_dates)
            _picked = ([_hd[0] + timedelta(days=i) for i in range((_hd[1] - _hd[0]).days + 1)]
                       if len(_hd) == 2 else _hd)
        else:
            _picked = [hol_dates] if hol_dates else []
        _outside = [d for d in _picked if not (WORK_DAY_START <= d.day <= WORK_DAY_END)]
        _new = [d for d in _picked if d not in _outside]
        if _outside:
            st.markdown(f'<div class="info-box">{", ".join(d.strftime("%d %b") for d in _outside)} '
                        f'— already outside the working days ({WORK_DAY_START}–{WORK_DAY_END}), nothing to add.</div>',
                        unsafe_allow_html=True)
        if st.button(f"➕ Add Holiday{'s' if len(_new) > 1 else ''}" + (f" ({len(_new)})" if _new else ""),
                     type="primary", width="stretch", key="holiday_add", disabled=not _new):
            if not hol_name.strip():
                st.error("❌ Enter the holiday's name.")
            else:
                _hols = dict(HOLIDAYS)
                for d in _new:
                    _hols[d.isoformat()] = " ".join(hol_name.split())
                if save_settings({"holidays": _json.dumps(dict(sorted(_hols.items())))}):
                    st.session_state["holiday_form_version"] += 1
                    st.success(f"✅ {' '.join(hol_name.split())}: "
                               + ", ".join(d.strftime("%d %b %Y") for d in _new) + " — no work on these days.")
                    st.rerun()

        if HOLIDAYS:
            _hrows = []
            for k, v in sorted(HOLIDAYS.items()):
                try:
                    _d = date.fromisoformat(k)
                except ValueError:
                    continue
                _hrows.append({"Delete": False, "Date": _d.strftime("%d %b %Y"), "Day": _d.strftime("%a"),
                               "Holiday": v, "_key": k, "_past": _d < date(_today_adm.year, _today_adm.month, 1)})
            _hdf = pd.DataFrame(_hrows)
            _up = _hdf[~_hdf["_past"]]
            _past = _hdf[_hdf["_past"]]
            def _hol_editor(frame, key):
                return st.data_editor(frame[["Delete", "Date", "Day", "Holiday"]], width="stretch",
                                      hide_index=True, disabled=["Date", "Day"], key=key,
                                      height=dataframe_height(len(frame), max_px=360))
            edited = []
            if not _up.empty:
                st.caption(f"{len(_up)} holiday(s) this month and ahead")
                edited.append((_up, _hol_editor(_up, f"holiday_editor_{_sheet_version('Settings')}")))
            if not _past.empty:
                with st.expander(f"Earlier holidays ({len(_past)})"):
                    edited.append((_past, _hol_editor(_past, f"holiday_editor_past_{_sheet_version('Settings')}")))
            _n_del = sum(int(e["Delete"].sum()) for _, e in edited)
            if st.button(f"💾 Save Holidays{f' (deleting {_n_del})' if _n_del else ''}", width="stretch",
                         key="holiday_save"):
                _hols = {}
                for orig, e in edited:
                    for (_, o), (_, r) in zip(orig.iterrows(), e.iterrows()):
                        if not r["Delete"]:
                            _hols[o["_key"]] = " ".join(str(r["Holiday"]).split()) or o["Holiday"]
                if save_settings({"holidays": _json.dumps(dict(sorted(_hols.items())))}):
                    st.success("✅ Holidays updated.")
                    st.rerun()

        # ── Analytics timer ─────────────────────────────────────────────────
        sub_hdr("clock", "Analytics Auto-Refresh")
        st.markdown(
            '<div class="info-box">Runs only while the Analytics tab is open on a phone or PC, and reloads the '
            'latest installs from Google Sheets. New installs are added to the install log automatically as soon '
            'as they reach Analytics — no button or timer needed; possible duplicates are held for review under '
            'Analytics → Install Log.</div>', unsafe_allow_html=True)
        tm1, tm2 = st.columns(2)
        with tm1:
            _ar_on = st.toggle("Auto-refresh", value=ANALYTICS_REFRESH_ON, key="adm_ar_on")
        with tm2:
            _ar_min = st.number_input("Every (minutes)", min_value=1, max_value=120, step=1,
                                      value=ANALYTICS_REFRESH_MIN, key="adm_ar_min", disabled=not _ar_on)
        if st.button("Save", type="primary", width="stretch", key="save_timers"):
            if save_settings({"analytics_refresh_on": int(_ar_on), "analytics_refresh_min": int(_ar_min)}):
                st.success("✅ Saved — " + (f"auto-refresh every {int(_ar_min)} min." if _ar_on
                                             else "auto-refresh off."))
                st.rerun()

        st.divider()
        sec_hdr("rupee", "Pricing")
        render_pricing_settings()
        st.divider()
        sec_hdr("wallet", "Expense setup")
        render_expense_setup()

        st.divider()

        subtab_tech, subtab_sup, subtab_loc = st.tabs(["👷 Technicians", "🧑‍💼 Supervisors", "📍 Locations"])

        # ── Technicians ───────────────────────────────────────────────────────────
        with subtab_tech:
            if "tech_batch" not in st.session_state:
                st.session_state["tech_batch"] = []
            if "tech_form_version" not in st.session_state:
                st.session_state["tech_form_version"] = 0
            tv = st.session_state["tech_form_version"]

            sub_hdr("plus", "Add Technicians (one or several)")
            tc1, tc2, tc3, tc4 = st.columns([2, 1, 1, 1.3])
            with tc1:
                new_t_name = st.text_input("Technician Name", key=f"new_t_name_{tv}")
            with tc2:
                new_t_phone = st.text_input("Phone (optional)", key=f"new_t_phone_{tv}")
            with tc3:
                new_t_aadhar = st.text_input("Aadhar (optional)", key=f"new_t_aadhar_{tv}")
            with tc4:
                new_t_login = st.text_input("Login ID (optional)", key=f"new_t_login_{tv}", placeholder="TL_Vinod")
            # Pick an existing supervisor to avoid typo-created duplicate groups,
            # or type a new one.
            sup_names_avail = sorted(sup_name_to_id.keys())
            sup_choice = st.selectbox("Reports to supervisor (optional)", ["— none —"] + sup_names_avail, key=f"new_t_sup_{tv}",
                                      help="Create supervisors in the Supervisors tab.")
            # Store the stable id, not the name, so renaming a supervisor later
            # doesn't orphan this technician.
            new_t_sup = sup_name_to_id.get(sup_choice, "") if sup_choice != "— none —" else ""
            new_t_site = st.selectbox("Site", ["— none —"] + list(active_locs), key=f"new_t_site_{tv}",
                                      help="The site (Section) this technician normally works at.")
            new_t_site = "" if new_t_site == "— none —" else new_t_site

            if st.button("➕ Add To Batch", key="add_tech_batch_btn", type="primary", width="stretch"):
                if not new_t_name.strip():
                    st.error("❌ Technician Name is required.")
                elif any(b["name"] == new_t_name.strip() for b in st.session_state["tech_batch"]):
                    st.error("❌ Already added to this batch.")
                else:
                    st.session_state["tech_batch"].append({
                        "name": new_t_name.strip(), "phone": new_t_phone.strip(),
                        "aadhar": new_t_aadhar.strip(), "login_id": new_t_login.strip(),
                        "supervisor": new_t_sup, "site": new_t_site,
                    })
                    st.session_state["tech_form_version"] += 1
                    st.rerun()

            if st.session_state["tech_batch"]:
                sub_hdr("receipt", "Batch Ready To Save")
                for i, b in enumerate(st.session_state["tech_batch"]):
                    bcard, bdel = st.columns([5, 1])
                    with bcard:
                        detail = " · ".join([x for x in [b["phone"], b["aadhar"], b.get("login_id", ""), (f"Sup: {b.get('supervisor','')}" if b.get("supervisor") else "")] if x]) or "no details given"
                        st.markdown(f"""
                    <div class="item-card">
                        <b>{b['name']}</b><br/><span style="color:var(--ink-600);font-size:.85rem;">{detail}</span>
                    </div>
                    """, unsafe_allow_html=True)
                    with bdel:
                        if st.button("🗑️", key=f"del_tech_batch_{i}"):
                            st.session_state["tech_batch"].pop(i)
                            st.rerun()

                if st.button(f"💾 Save Batch ({len(st.session_state['tech_batch'])})", key="save_tech_batch", type="primary", width="stretch"):
                    df_t_exist = get_data("Technicians")
                    existing_names = set(df_t_exist["name"].values) if (not df_t_exist.empty and "name" in df_t_exist.columns) else set()
                    new_rows, skipped = [], []
                    for b in st.session_state["tech_batch"]:
                        if b["name"] in existing_names:
                            skipped.append(b["name"])
                        else:
                            new_rows.append({"name": b["name"], "phone": b["phone"], "aadhar": b["aadhar"], "is_active": "1", "login_id": b.get("login_id", ""), "supervisor": b.get("supervisor", ""), "site": b.get("site", "")})
                    if new_rows:
                        updated = pd.concat([df_t_exist, pd.DataFrame(new_rows)], ignore_index=True) if not df_t_exist.empty else pd.DataFrame(new_rows)
                        if safe_update("Technicians", updated):
                            st.success(f"✅ Added {len(new_rows)} technician(s).")
                            if skipped:
                                st.warning(f"⚠️ Skipped (already exist): {', '.join(skipped)}")
                            st.session_state["tech_batch"] = []
                            st.rerun()
                    else:
                        st.error(f"❌ All names already exist: {', '.join(skipped)}")

            sec_hdr("users", "Existing Technicians")
            df_t = df_technicians_master.copy()
            if not df_t.empty:
                df_t = df_t.rename(columns={c: str(c).strip().lower() for c in df_t.columns})
                for col in ["name", "phone", "aadhar", "is_active", "login_id", "supervisor", "site"]:
                    if col not in df_t.columns:
                        df_t[col] = ""

            if df_t.empty:
                st.info("No technicians added yet.")
            else:
                for idx, row in df_t.iterrows():
                    is_active = _truthy(row.get("is_active", "1"))
                    pill_color = "var(--brand-700)" if is_active else "var(--ink-600)"
                    pill_bg = "var(--brand-050)" if is_active else "var(--surface-200)"
                    pill_text = "Active" if is_active else "Inactive"

                    rc1, rc2 = st.columns([5, 2])
                    with rc1:
                        detail = " · ".join([x for x in [
                            str(row.get("phone", "")), str(row.get("aadhar", "")),
                            (f"Login: {row.get('login_id','')}" if str(row.get("login_id","")).strip() else ""),
                            f"Sup: {resolve_supervisor_name(row.get('supervisor','')) or '—'}",
                            f"Site: {str(row.get('site','')).strip() or '—'}",
                        ] if x]) or "no details on file"
                        st.markdown(f"""
                    <div class="item-card">
                        <b>{row.get('name','')}</b>
                        <span style="background:{pill_bg};color:{pill_color};border-radius:20px;padding:2px 10px;
                            font-size:.72rem;font-weight:700;margin-left:8px;">{pill_text}</span><br/>
                        <span style="color:var(--ink-600);font-size:.85rem;">{detail}</span>
                    </div>
                    """, unsafe_allow_html=True)
                    with rc2:
                        ecol, dcol = st.columns(2)
                        with ecol:
                            edit_clicked = st.button("✏️", key=f"edit_tech_{idx}")
                        with dcol:
                            del_clicked = st.button("🗑️", key=f"del_tech_{idx}")

                    if edit_clicked:
                        st.session_state["editing_tech_idx"] = idx
                    if del_clicked:
                        st.session_state["deleting_tech_idx"] = idx

                    if st.session_state.get("editing_tech_idx") == idx:
                        with st.form(f"edit_tech_form_{idx}"):
                            e_name = st.text_input("Name", value=str(row.get("name", "")))
                            e_phone = st.text_input("Phone (optional)", value=str(row.get("phone", "")))
                            e_aadhar = st.text_input("Aadhar (optional)", value=str(row.get("aadhar", "")))
                            e_login = st.text_input("Login ID (optional)", value=str(row.get("login_id", "")), placeholder="TL_Vinod")
                            _cur_sup_name = resolve_supervisor_name(row.get("supervisor", ""))
                            _sup_opts = ["— none —"] + sorted(sup_name_to_id.keys())
                            _sup_idx = _sup_opts.index(_cur_sup_name) if _cur_sup_name in _sup_opts else 0
                            e_sup_name = st.selectbox("Reports to supervisor", _sup_opts, index=_sup_idx)
                            e_sup = sup_name_to_id.get(e_sup_name, "") if e_sup_name != "— none —" else ""
                            _site_opts = ["— none —"] + list(active_locs)
                            _cur_site = str(row.get("site", "")).strip()
                            e_site = st.selectbox("Site", _site_opts,
                                                  index=_site_opts.index(_cur_site) if _cur_site in _site_opts else 0)
                            e_site = "" if e_site == "— none —" else e_site
                            e_active = st.selectbox("Status", ["Active", "Inactive"], index=0 if is_active else 1)
                            sv, cn = st.columns(2)
                            with sv:
                                do_save = st.form_submit_button("💾 Save", type="primary")
                            with cn:
                                do_cancel = st.form_submit_button("Cancel")
                        if do_save:
                            if not e_name.strip():
                                st.error("❌ Name cannot be empty.")
                            else:
                                df_t.loc[idx, ["name", "phone", "aadhar", "login_id", "supervisor", "site", "is_active"]] = [
                                    e_name.strip(), e_phone.strip(), e_aadhar.strip(), e_login.strip(), e_sup.strip(),
                                    e_site, "1" if e_active == "Active" else "0"
                                ]
                                if safe_update("Technicians", df_t):
                                    del st.session_state["editing_tech_idx"]
                                    st.success("✅ Updated.")
                                    st.rerun()
                        if do_cancel:
                            del st.session_state["editing_tech_idx"]
                            st.rerun()

                    if st.session_state.get("deleting_tech_idx") == idx:
                        st.markdown(f'<div class="warn-box">⚠️ Delete <b>{row.get("name","")}</b>? This removes them from future entry forms.</div>', unsafe_allow_html=True)
                        yc, ncol = st.columns(2)
                        with yc:
                            if st.button("✅ Yes, Delete", key=f"conf_del_tech_{idx}"):
                                df_t_new = df_t.drop(index=idx).reset_index(drop=True)
                                if safe_update("Technicians", df_t_new):
                                    del st.session_state["deleting_tech_idx"]
                                    st.success("Deleted.")
                                    st.rerun()
                        with ncol:
                            if st.button("❌ Cancel", key=f"cancel_del_tech_{idx}"):
                                del st.session_state["deleting_tech_idx"]
                                st.rerun()

        # ── Supervisors ───────────────────────────────────────────────────────────
        with subtab_sup:

            df_sup = df_supervisors_master.copy()
            _SUP_COLS = ["supervisor_id", "name", "phone", "is_active", "locations", "pin_hash"]
            if df_sup.empty:
                df_sup = pd.DataFrame(columns=_SUP_COLS)
            for col in _SUP_COLS:
                if col not in df_sup.columns:
                    df_sup[col] = ""
            df_sup = df_sup.fillna("")

            # -- Add a supervisor --
            sub_hdr("plus", "Add Supervisor")
            if "sup_form_version" not in st.session_state:
                st.session_state["sup_form_version"] = 0
            sv_v = st.session_state["sup_form_version"]
            sc1, sc2 = st.columns([2, 1])
            with sc1:
                new_sup_name = st.text_input("Supervisor Name", key=f"new_sup_name_{sv_v}")
            with sc2:
                new_sup_phone = st.text_input("Phone (optional)", key=f"new_sup_phone_{sv_v}")
            if st.button("➕ Add Supervisor", type="primary", width="stretch", key="add_sup_btn"):
                nm = new_sup_name.strip()
                if not nm:
                    st.error("❌ Supervisor Name is required.")
                elif nm in set(df_sup["name"].astype(str).str.strip()):
                    st.error(f"❌ '{nm}' already exists.")
                else:
                    new_id = f"S{int(time.time())}"  # stable id, never reused
                    updated_sup = pd.concat([df_sup, pd.DataFrame([{
                        "supervisor_id": new_id, "name": nm, "phone": new_sup_phone.strip(), "is_active": "1",
                    }])], ignore_index=True)
                    if safe_update("Supervisors", updated_sup):
                        st.session_state["sup_form_version"] += 1
                        st.success(f"✅ Added {nm}.")
                        st.rerun()

            # -- Existing supervisors + team assignment --
            sec_hdr("users", "Supervisors &amp; Their Teams")
            df_t_all = df_technicians_master.copy()
            if not df_t_all.empty:
                df_t_all = df_t_all.rename(columns={x: str(x).strip().lower() for x in df_t_all.columns})
            for col in ["name", "login_id", "supervisor", "is_active"]:
                if col not in df_t_all.columns:
                    df_t_all[col] = ""

            if df_sup.empty or df_sup["name"].astype(str).str.strip().eq("").all():
                st.info("No supervisors yet — add one above.")
            else:
                all_tech_names = sorted([n for n in df_t_all["name"].astype(str).str.strip() if n])
                for s_idx, s_row in df_sup.iterrows():
                    s_id = str(s_row.get("supervisor_id", "")).strip()
                    s_name = str(s_row.get("name", "")).strip()
                    if not s_name:
                        continue

                    # Technicians currently pointing at this supervisor (by id, or
                    # legacy by name).
                    assigned_mask = df_t_all["supervisor"].astype(str).str.strip().isin([s_id, s_name])
                    assigned = sorted([n for n in df_t_all.loc[assigned_mask, "name"].astype(str).str.strip() if n])

                    _s_locs = sup_location_list(s_row.get("locations", ""))
                    _s_has_pin = bool(str(s_row.get("pin_hash", "")).strip())
                    _s_active = _truthy(s_row.get("is_active", "1")) if str(s_row.get("is_active", "")).strip() else True
                    _app_bits = ([", ".join(_s_locs)] if _s_locs else ["no locations"]) + \
                                (["PIN set"] if _s_has_pin else ["no PIN"]) + ([] if _s_active else ["switched off"])
                    with st.expander(f"🧑‍💼 {s_name} — {len(assigned)} technician(s) · {' · '.join(_app_bits)}"):
                        # -- Supervisor app: locations, PIN, on/off -------------
                        st.markdown('<div style="font-size:13px;font-weight:800;">Supervisor app</div>',
                                    unsafe_allow_html=True)
                        _loc_opts = list(dict.fromkeys(list(active_locs) + _s_locs))
                        _new_locs = st.multiselect(
                            "Locations they see", _loc_opts, default=[l for l in _s_locs if l in _loc_opts],
                            key=f"sup_locs_{s_id or s_idx}",
                            help="Installs, stock and map pins at these locations — whoever the installer is.")
                        pc1, pc2 = st.columns(2)
                        with pc1:
                            _new_pin = st.text_input("New PIN" if _s_has_pin else "PIN", type="password",
                                                     key=f"sup_pin_{s_id or s_idx}",
                                                     help="4 to 8 digits, different from every other supervisor's. "
                                                          "Leave blank to keep the current PIN. Changing it logs "
                                                          "them out on every phone.")
                        with pc2:
                            _new_active = st.toggle("Can log in", value=_s_active, key=f"sup_active_{s_id or s_idx}")
                        if st.button("💾 Save app access", width="stretch", key=f"save_sup_app_{s_id or s_idx}"):
                            _pin = str(_new_pin).strip()
                            _clash = _pin and (any(
                                str(o.get("pin_hash", "")).strip() == sup_pin_hash(str(o.get("supervisor_id", "")).strip(), _pin)
                                for oi, o in df_sup.iterrows() if oi != s_idx) or _pin_taken_handover(_pin))
                            if _pin and not (_pin.isdigit() and 4 <= len(_pin) <= 8):
                                st.error("❌ The PIN must be 4 to 8 digits.")
                            elif _clash:
                                st.error("❌ Another supervisor already has this PIN — choose a different one.")
                            elif _pin == PIN_CODE:
                                st.error("❌ That's the admin PIN — choose a different one.")
                            elif _new_active and not _new_locs:
                                st.error("❌ Choose at least one location.")
                            else:
                                _upd = get_data_fresh("Supervisors").fillna("")
                                for col in _SUP_COLS:
                                    if col not in _upd.columns:
                                        _upd[col] = ""
                                _m = _upd["supervisor_id"].astype(str).str.strip() == s_id
                                if not _m.any():
                                    st.error("❌ This supervisor was changed on another device — press Refresh.")
                                else:
                                    _upd.loc[_m, "locations"] = SITE_SEP.join(_new_locs)
                                    _upd.loc[_m, "is_active"] = "1" if _new_active else "0"
                                    if _pin:
                                        _upd.loc[_m, "pin_hash"] = sup_pin_hash(s_id, _pin)
                                    if safe_update("Supervisors", _upd):
                                        st.success(f"✅ {s_name}: " + (", ".join(_new_locs) or "no locations")
                                                   + (" · PIN set" if _pin else "")
                                                   + ("" if _new_active else " · switched off") + ".")
                                        st.rerun()
                        st.markdown('<div style="font-size:13px;font-weight:800;margin-top:8px;">Team</div>',
                                    unsafe_allow_html=True)
                        picked = st.multiselect(
                            "Assigned technicians", all_tech_names, default=assigned,
                            key=f"sup_assign_{s_id or s_idx}",
                            help="Add or remove technicians here. Removing one leaves them unassigned, it does not delete them.",
                        )
                        ac1, ac2 = st.columns(2)
                        with ac1:
                            if st.button("💾 Save Team", type="primary", width="stretch", key=f"save_team_{s_id or s_idx}"):
                                df_new = df_t_all.copy()
                                # Clear anyone previously under this supervisor, then
                                # set the current picks — handles unassignment too.
                                df_new.loc[df_new["supervisor"].astype(str).str.strip().isin([s_id, s_name]), "supervisor"] = ""
                                df_new.loc[df_new["name"].astype(str).str.strip().isin(picked), "supervisor"] = s_id
                                if safe_update("Technicians", df_new):
                                    st.success(f"✅ {s_name}'s team updated ({len(picked)} technician(s)).")
                                    st.rerun()
                        with ac2:
                            if st.button("🗑️ Delete Supervisor", width="stretch", key=f"del_sup_{s_id or s_idx}"):
                                st.session_state["deleting_sup"] = s_id or str(s_idx)

                        if st.session_state.get("deleting_sup") == (s_id or str(s_idx)):
                            st.markdown(f'<div class="warn-box">⚠️ Delete <b>{s_name}</b>? Their {len(assigned)} technician(s) stay, but become unassigned.</div>', unsafe_allow_html=True)
                            dy, dn = st.columns(2)
                            with dy:
                                if st.button("✅ Yes, Delete", key=f"conf_del_sup_{s_id or s_idx}"):
                                    df_t_clear = df_t_all.copy()
                                    df_t_clear.loc[df_t_clear["supervisor"].astype(str).str.strip().isin([s_id, s_name]), "supervisor"] = ""
                                    df_sup_new = df_sup.drop(index=s_idx).reset_index(drop=True)
                                    if safe_update("Supervisors", df_sup_new) and safe_update("Technicians", df_t_clear):
                                        del st.session_state["deleting_sup"]
                                        st.success(f"Deleted {s_name}.")
                                        st.rerun()
                            with dn:
                                if st.button("❌ Cancel", key=f"cancel_del_sup_{s_id or s_idx}"):
                                    del st.session_state["deleting_sup"]
                                    st.rerun()

                # Anyone not under any supervisor — surfaced so nobody is forgotten.
                known_ids_names = set(df_sup["supervisor_id"].astype(str).str.strip()) | set(df_sup["name"].astype(str).str.strip())
                unassigned_mask = ~df_t_all["supervisor"].astype(str).str.strip().isin(known_ids_names - {""})
                unassigned_names = sorted([n for n in df_t_all.loc[unassigned_mask, "name"].astype(str).str.strip() if n])
                if unassigned_names:
                    st.markdown(f'<div class="warn-box">⚠️ Not assigned to any supervisor: <b>{", ".join(unassigned_names)}</b></div>', unsafe_allow_html=True)

            # ── Material Handover users ───────────────────────────────────────
            sec_hdr("users", "Material Handover Users")
            st.caption("They log in on the supervisor app with their own PIN and see only the Material Handover "
                       "tab, for every site. Needs a 'HandoverUsers' tab in the Google Sheet.")
            df_hu = get_data("HandoverUsers")
            df_hu = pd.DataFrame(columns=MH_USER_COLS) if df_hu is None or df_hu.empty else df_hu.fillna("").astype(str)
            for col in MH_USER_COLS:
                if col not in df_hu.columns:
                    df_hu[col] = ""

            def _hu_pin_problem(pin: str, uid: str):
                if not (pin.isdigit() and 4 <= len(pin) <= 8):
                    return "The PIN must be 4 to 8 digits."
                if pin == PIN_CODE:
                    return "That's the admin PIN — choose a different one."
                if _pin_taken_handover(pin, uid) or any(
                        r["pin_hash"] and r["pin_hash"] == sup_pin_hash(r["id"], pin) for r in supervisor_records()):
                    return "Someone already has this PIN — choose a different one."
                return None

            _hv = st.session_state.setdefault("hu_form_v", 0)
            hu1, hu2, hu3 = st.columns([2, 1, 1])
            with hu1:
                _hu_name = st.text_input("Name", key=f"hu_name_{_hv}")
            with hu2:
                _hu_phone = st.text_input("Phone (optional)", key=f"hu_phone_{_hv}")
            with hu3:
                _hu_pin = st.text_input("PIN", type="password", key=f"hu_pin_{_hv}")
            if st.button("➕ Add Material Handover user", width="stretch", key="hu_add"):
                _nm, _pn = _hu_name.strip(), str(_hu_pin).strip()
                _uid = f"H{int(time.time())}"
                _prob = _hu_pin_problem(_pn, _uid)
                if not _nm:
                    st.error("❌ Name is required.")
                elif _prob:
                    st.error(f"❌ {_prob}")
                else:
                    cur = get_data_fresh("HandoverUsers")
                    cur = pd.DataFrame(columns=MH_USER_COLS) if cur is None or cur.empty else cur.fillna("").astype(str)
                    row = {"user_id": _uid, "name": _nm, "phone": _hu_phone.strip(), "is_active": "1",
                           "pin_hash": sup_pin_hash(_uid, _pn)}
                    if safe_update("HandoverUsers", pd.concat([cur, pd.DataFrame([row])], ignore_index=True)):
                        st.session_state["hu_form_v"] = _hv + 1
                        st.success(f"✅ Added {_nm}.")
                        st.rerun()
            for h_idx, h in df_hu.iterrows():
                _hid, _hname = str(h["user_id"]).strip(), str(h["name"]).strip()
                if not _hid:
                    continue
                _hact = _truthy(h["is_active"]) if str(h["is_active"]).strip() else True
                with st.expander(f"📦 {_hname} · {'PIN set' if str(h['pin_hash']).strip() else 'no PIN'}"
                                 + ("" if _hact else " · switched off")):
                    hc1, hc2 = st.columns(2)
                    with hc1:
                        _np = st.text_input("New PIN", type="password", key=f"hu_np_{_hid}",
                                            help="Leave blank to keep the current PIN. Changing it logs them out.")
                    with hc2:
                        _na = st.toggle("Can log in", value=_hact, key=f"hu_act_{_hid}")
                    hb1, hb2 = st.columns(2)
                    with hb1:
                        if st.button("💾 Save", width="stretch", key=f"hu_save_{_hid}"):
                            _pn = str(_np).strip()
                            _prob = _hu_pin_problem(_pn, _hid) if _pn else None
                            if _prob:
                                st.error(f"❌ {_prob}")
                            else:
                                cur = get_data_fresh("HandoverUsers").fillna("").astype(str)
                                _m = cur["user_id"].str.strip() == _hid
                                cur.loc[_m, "is_active"] = "1" if _na else "0"
                                if _pn:
                                    cur.loc[_m, "pin_hash"] = sup_pin_hash(_hid, _pn)
                                if safe_update("HandoverUsers", cur):
                                    st.success("✅ Saved.")
                                    st.rerun()
                    with hb2:
                        if st.button("🗑️ Delete", width="stretch", key=f"hu_del_{_hid}"):
                            cur = get_data_fresh("HandoverUsers").fillna("").astype(str)
                            if safe_update("HandoverUsers", cur[cur["user_id"].str.strip() != _hid]):
                                st.success(f"Deleted {_hname}.")
                                st.rerun()

        # ── Locations ─────────────────────────────────────────────────────────────
        with subtab_loc:
            if "loc_batch" not in st.session_state:
                st.session_state["loc_batch"] = []
            if "loc_form_version" not in st.session_state:
                st.session_state["loc_form_version"] = 0
            lv = st.session_state["loc_form_version"]

            sub_hdr("plus", "Add Locations (one or several)")
            new_loc_name = st.text_input("Location Name", key=f"new_loc_name_{lv}")

            if st.button("➕ Add To Batch", key="add_loc_batch_btn", type="primary", width="stretch"):
                if not new_loc_name.strip():
                    st.error("❌ Location name is required.")
                elif new_loc_name.strip() in st.session_state["loc_batch"]:
                    st.error("❌ Already added to this batch.")
                else:
                    st.session_state["loc_batch"].append(new_loc_name.strip())
                    st.session_state["loc_form_version"] += 1
                    st.rerun()

            if st.session_state["loc_batch"]:
                sub_hdr("receipt", "Batch Ready To Save")
                for i, l in enumerate(st.session_state["loc_batch"]):
                    bcard, bdel = st.columns([5, 1])
                    with bcard:
                        st.markdown(f"""
                    <div class="item-card">
                        <b>{l}</b>
                    </div>
                    """, unsafe_allow_html=True)
                    with bdel:
                        if st.button("🗑️", key=f"del_loc_batch_{i}"):
                            st.session_state["loc_batch"].pop(i)
                            st.rerun()

                if st.button(f"💾 Save Batch ({len(st.session_state['loc_batch'])})", key="save_loc_batch", type="primary", width="stretch"):
                    df_l_exist = get_data("Locations")
                    existing_locs = set(df_l_exist["location_name"].values) if (not df_l_exist.empty and "location_name" in df_l_exist.columns) else set()
                    new_rows, skipped = [], []
                    for l in st.session_state["loc_batch"]:
                        if l in existing_locs:
                            skipped.append(l)
                        else:
                            new_rows.append({"location_name": l})
                    if new_rows:
                        updated = pd.concat([df_l_exist, pd.DataFrame(new_rows)], ignore_index=True) if not df_l_exist.empty else pd.DataFrame(new_rows)
                        if safe_update("Locations", updated):
                            st.success(f"✅ Added {len(new_rows)} location(s).")
                            if skipped:
                                st.warning(f"⚠️ Skipped (already exist): {', '.join(skipped)}")
                            st.session_state["loc_batch"] = []
                            st.rerun()
                    else:
                        st.error(f"❌ All locations already exist: {', '.join(skipped)}")

            sec_hdr("pin", "Existing Locations")
            df_l = df_locations_master.copy()
            if not df_l.empty:
                df_l = df_l.rename(columns={c: str(c).strip().lower() for c in df_l.columns})
                if "location_name" not in df_l.columns:
                    df_l["location_name"] = ""

            if df_l.empty:
                st.info("No locations added yet.")
            else:
                for idx, row in df_l.iterrows():
                    rc1, rc2 = st.columns([5, 2])
                    with rc1:
                        st.markdown(f"""
                    <div class="item-card">
                        <b>{row.get('location_name','')}</b>
                    </div>
                    """, unsafe_allow_html=True)
                    with rc2:
                        ecol, dcol = st.columns(2)
                        with ecol:
                            edit_loc_clicked = st.button("✏️", key=f"edit_loc_{idx}")
                        with dcol:
                            del_loc_clicked = st.button("🗑️", key=f"del_loc_{idx}")

                    if edit_loc_clicked:
                        st.session_state["editing_loc_idx"] = idx
                    if del_loc_clicked:
                        st.session_state["deleting_loc_idx"] = idx

                    if st.session_state.get("editing_loc_idx") == idx:
                        with st.form(f"edit_loc_form_{idx}"):
                            e_loc_name = st.text_input("Location Name", value=str(row.get("location_name", "")))
                            sv, cn = st.columns(2)
                            with sv:
                                do_save_loc = st.form_submit_button("💾 Save", type="primary")
                            with cn:
                                do_cancel_loc = st.form_submit_button("Cancel")
                        if do_save_loc:
                            if not e_loc_name.strip():
                                st.error("❌ Location name cannot be empty.")
                            else:
                                df_l.loc[idx, "location_name"] = e_loc_name.strip()
                                if safe_update("Locations", df_l):
                                    del st.session_state["editing_loc_idx"]
                                    st.success("✅ Updated.")
                                    st.rerun()
                        if do_cancel_loc:
                            del st.session_state["editing_loc_idx"]
                            st.rerun()

                    if st.session_state.get("deleting_loc_idx") == idx:
                        st.markdown(f'<div class="warn-box">⚠️ Delete <b>{row.get("location_name","")}</b>?</div>', unsafe_allow_html=True)
                        yc, ncol = st.columns(2)
                        with yc:
                            if st.button("✅ Yes, Delete", key=f"conf_del_loc_{idx}"):
                                df_l_new = df_l.drop(index=idx).reset_index(drop=True)
                                if safe_update("Locations", df_l_new):
                                    del st.session_state["deleting_loc_idx"]
                                    st.success("Deleted.")
                                    st.rerun()
                        with ncol:
                            if st.button("❌ Cancel", key=f"cancel_del_loc_{idx}"):
                                del st.session_state["deleting_loc_idx"]
                                st.rerun()

            sec_hdr("pin", "Location names")
            render_location_name_tools()

        # ── Data Maintenance ──────────────────────────────────────────────────────
        st.divider()
        sec_hdr("broom", "Data Maintenance")

        # ── Master MDMS upload: the one bulk upload (admin only) ─────────────
        with st.expander("📤 Master MDMS upload — fill, add and correct installs"):
            st.markdown("""
        <div class="info-box">
        Upload the master export from the MDMS portal (.xlsx or .csv). For every install in it the app is made
        to match the file: <b>missing installs are added</b>, <b>blank details are filled</b>, and where the app's
        copy differs — or the same Consumer No on that day is saved under another time or installer — <b>the
        file's version replaces it</b> (install log, Installations counts, Analytics and the Map). Installs not
        in the file are left alone; to remove those, use Duplicate check → Compare a day with an MDMS file.
        </div>
        """, unsafe_allow_html=True)
            _mf = st.file_uploader("Master MDMS file", type=["xlsx", "csv"], key="master_mdms_file",
                                   label_visibility="collapsed")
            if _mf is not None:
                _fp = f"{getattr(_mf, 'name', '')}|{getattr(_mf, 'size', '')}"
                if st.session_state.get("_master_fp") != _fp:
                    st.session_state["_master_fp"] = _fp
                    st.session_state["_master_recs"] = read_master_file(_mf)
                _mrecs = st.session_state.get("_master_recs")
                if _mrecs:
                    _lg_m = get_data_fresh("UploadedInstallLog")
                    _plan = plan_master_merge(_mrecs, _lg_m)
                    _sd = dict(zip(_lg_m["key"], _lg_m["date"].astype(str))) if not _lg_m.empty and "key" in _lg_m.columns else {}
                    render_stat_tiles([
                        ("plus", f"{len(_plan['add']):,}", "New", "installs", "normal"),
                        ("check", f"{len(_plan['fill']):,}", "Fill", "blanks", "normal"),
                        ("alert", f"{len(_plan['override']):,}", "Override", "details",
                         "danger" if _plan["override"] else "normal"),
                        ("alert", f"{len(_plan['stale']):,}", "Replace", "time / installer",
                         "danger" if _plan["stale"] else "normal"),
                    ])
                    render_scroll_table(master_plan_table(_plan, _sd), max_height=320)
                    if _plan["override"] or _plan["stale"]:
                        _chg = _lg_m[_lg_m["key"].isin(_plan["override"] | _plan["stale"])]
                        with st.popover(f"See the {len(_chg):,} app record(s) that will be replaced", width="stretch"):
                            render_scroll_table(_chg.drop(columns=["source"], errors="ignore"), max_height=360)
                    _todo = len(_plan["add"]) + len(_plan["fill"]) + len(_plan["override"]) + len(_plan["stale"])
                    # Analytics (for the dates it holds) is corrected too.
                    _ar_m = get_data_fresh("AnalyticsRaw")
                    _ar_d = set(_ar_m["date"].astype(str)) if not _ar_m.empty and "date" in _ar_m.columns else set()
                    _pa = plan_master_merge(_mrecs, _ar_m)
                    _n_ar = len(_pa["override"] | _pa["stale"]) + sum(
                        1 for _r in _pa["records"] if _r["date"] in _ar_d and install_key(_r) in _pa["add"])
                    if _n_ar:
                        st.caption(f"Analytics: {_n_ar:,} row(s) to add or correct.")
                    _todo += _n_ar
                    if st.button(f"✅ Apply master file ({_todo:,} change(s))" if _todo else "Nothing to change",
                                 type="primary", width="stretch", disabled=not _todo, key="master_apply"):
                        with st.spinner("Applying the master file..."):
                            _r = apply_master_upload(_mrecs)
                        st.session_state.pop("_master_fp", None)
                        st.session_state.pop("_master_recs", None)
                        if _r["ok"]:
                            st.success(f"✅ Added {_r['new']:,} new, filled {_r['filled']:,}, overrode "
                                       f"{_r['overridden']:,} and replaced {_r['replaced']:,} install(s). "
                                       f"Analytics got {_r['ar_added']:,} row(s).")
                        else:
                            st.error("❌ Couldn't save to the install log — nothing more was changed. Try again.")
            sub_hdr("pin", "Map")
            st.caption("Copies every install in the install log onto the Map and fills missing coordinates. "
                       "Safe to re-run — nothing is duplicated and no counts change.")
            if st.button("Sync Map Now", type="primary", width="stretch", key="sync_map_from_log"):
                df_log_all = get_data("UploadedInstallLog")
                if df_log_all.empty or "key" not in df_log_all.columns:
                    st.warning("The Installs log is empty — nothing to sync.")
                else:
                    recs = []
                    for _, r in df_log_all.iterrows():
                        if not is_valid_installer_id(r.get("installer_id")):
                            continue
                        recs.append({col: r.get(col, "") for col in
                                     ["key", "date", "time", "installer_id", "tech_name", "location",
                                      "sno", "old_meter_no", "new_meter_no", "lat", "long"]})
                    with st.spinner(f"Syncing {len(recs):,} install(s) to the Map..."):
                        changed, ok = mirror_records_to_map(recs)
                    if not ok:
                        st.error("❌ Couldn't write to the Map. Check the 'MapRecords' tab exists in the Google Sheet.")
                    elif changed:
                        st.success(f"✅ Added or updated {changed:,} record(s) on the Map.")
                    else:
                        st.info("The Map already matches the Installs log.")

        # ── Duplicate check: every duplicate / double-count test in one place ─
        with st.expander("🔁 Duplicate check"):
            _ar_all = get_data("AnalyticsRaw")
            _lg = get_data("UploadedInstallLog")
            _lgk = set(_lg["key"]) if not _lg.empty and "key" in _lg.columns else set()
            _rep = analytics_repeat_rows(_ar_all, _lgk)
            st.markdown("**1. Analytics — same consumer saved twice on one day**")
            if _rep.empty:
                st.caption("✅ None found — every Consumer No appears once per day.")
            else:
                _rt = (_rep.assign(Installer=_rep["installer_id"].apply(tech_name_for),
                                   in_log=_rep["key"].isin(_lgk))
                       .groupby("date").agg(**{"Extra rows": ("key", "size"),
                                               "Also in install log": ("in_log", "sum"),
                                               "Installers": ("Installer", lambda x: ", ".join(
                                                   f"{k} ({v})" for k, v in x.value_counts().items()))})
                       .reset_index().rename(columns={"date": "Date"}).sort_values("Date", ascending=False))
                st.caption("These copies are no longer counted in the Analytics tables. Removing them also "
                           "takes any copy recorded in the install log back out of Installations.")
                render_scroll_table(_rt, max_height=320)
                if st.button(f"🗑️ Remove {len(_rep):,} repeated row(s)", key="ar_rep_remove"):
                    n_ar, n_log = remove_analytics_rows(set(_rep["key"]))
                    st.success(f"✅ Removed {n_ar} row(s) from Analytics and {n_log} from the install log.")
                    st.rerun()

            st.markdown("**2. Compare a day with an MDMS file** (finds installs MDMS no longer has)")
            st.caption("Upload the latest full-day MDMS export (.xlsx or .csv). Installs the app holds for "
                       "that day and those sites, but which are no longer in MDMS, are listed.")
            _cf = st.file_uploader("MDMS file", type=["xlsx", "csv"], key="ar_cmp_file",
                                   label_visibility="collapsed")
            if _cf is not None:
                try:
                    _ws = read_mdms_sheet(_cf)
                    _hr, _cm = find_header_row(_ws, ANALYTICS_REQUIRED_HEADERS)
                    _om = find_optional_cols(_ws, _hr, ["Section", "New Meter Type"]
                                             + list(DETAIL_FIELD_HEADERS.values())) if _hr else {}
                    _recs, _ = parse_install_rows(_ws, _hr, _cm, _om, blank_location="") if _hr else ([], 0)
                except Exception as _e:
                    _recs = []
                    st.error(f"❌ Could not read the file: {_e}")
                if _recs:
                    _fd = pd.DataFrame(_recs)
                    _fd["sno"] = _fd.get("sno", "").astype(str).str.strip()
                    _fkeys = {install_key(r) for r in _recs}
                    _fsno = {(d_, s_) for d_, s_ in zip(_fd["date"], _fd["sno"]) if s_}
                    _floc = {_loc_key(x) for x in _fd["location"].astype(str) if str(x).strip()}
                    _fids = set(_fd["installer_id"].str.upper())
                    _app = analytics_counted(_ar_all)
                    _app = _app[_app["date"].isin(set(_fd["date"]))].copy()
                    _aloc = _app["location"].astype(str) if "location" in _app.columns else pd.Series("", index=_app.index)
                    _app = _app[_aloc.map(_loc_key).isin(_floc)
                                | ((_aloc.str.strip() == "") & _app["installer_id"].str.upper().isin(_fids))]
                    _asno = _araw_sno(_app)
                    _gone = _app[~_app["key"].isin(_fkeys)
                                 & ~pd.Series([(d_, s_) in _fsno for d_, s_ in zip(_app["date"], _asno)],
                                              index=_app.index)]
                    _per = (pd.DataFrame({"Installer": _app["installer_id"].apply(tech_name_for),
                                          "Login ID": _app["installer_id"]})
                            .value_counts().rename("In app").reset_index())
                    _inf = (_fd.assign(Installer=_fd["installer_id"].apply(tech_name_for))
                            .groupby("installer_id").size().rename("In MDMS file"))
                    _per["In MDMS file"] = _per["Login ID"].map(_inf).fillna(0).astype(int)
                    _per["Difference"] = _per["In app"] - _per["In MDMS file"]
                    st.caption(f"File: {len(_recs)} TL_ install(s), "
                               f"{', '.join(sorted(set(_fd['date'])))}, "
                               f"{', '.join(sorted(set(_fd['location'].astype(str))))}.")
                    render_scroll_table(_per.sort_values("Difference", ascending=False))
                    if _gone.empty:
                        st.success("✅ Every install the app holds for this day and these sites is in the file.")
                    else:
                        _gt = _gone.assign(Installer=_gone["installer_id"].apply(tech_name_for),
                                           **{"In install log": _gone["key"].isin(_lgk).map({True: "Yes", False: "No"})})
                        _gt = _gt[["date", "time", "Installer", "installer_id", "location", "sno",
                                   "In install log"]].rename(columns={
                            "date": "Date", "time": "Time", "installer_id": "Login ID", "location": "Site",
                            "sno": "Consumer No"}).sort_values(["Installer", "Time"])
                        st.markdown(f'<div class="warn-box" style="margin-bottom:1rem;">{len(_gone)} install(s) '
                                    f'in the app are not in this MDMS file.</div>', unsafe_allow_html=True)
                        render_scroll_table(_gt, max_height=360)
                        if st.checkbox("The file is the complete day for these sites — remove these installs",
                                       key="ar_cmp_ok"):
                            if st.button(f"🗑️ Remove {len(_gone)} install(s)", type="primary",
                                         key="ar_cmp_remove"):
                                n_ar, n_log = remove_analytics_rows(set(_gone["key"]))
                                st.success(f"✅ Removed {n_ar} row(s) from Analytics and {n_log} from the "
                                           f"install log.")
                                st.rerun()
                elif _cf is not None:
                    st.warning("⚠️ No TL_ installs with a date and time found in this file.")


            st.markdown("**3. Install log — same Consumer No twice on one day**")
            if st.button("🔎 Scan For Duplicates", width="stretch", key="scan_sno_dups_btn"):
                st.session_state["sno_dups_scanned"] = True
            scanned = st.session_state.get("sno_dups_scanned", False)
            sno_dups = find_sno_duplicates() if scanned else pd.DataFrame()
            if scanned and sno_dups.empty:
                st.success("✅ No same-SNO-same-date duplicates found in Installs data.")
            elif scanned:
                st.warning(f"⚠️ Found {len(sno_dups)} record(s) across duplicate SNO+date clusters. Uncheck 'Keep?' to remove — a sensible default (keep earliest, remove the rest) is pre-selected.")
                edited_sno_dups = st.data_editor(sno_dups, width="stretch", hide_index=True, key="sno_dups_editor", disabled=[c for c in sno_dups.columns if c != "Keep?"])
                dup_pin = st.text_input("Enter PIN to unlock removal", type="password", key="sno_dup_pin")
                if dup_pin == PIN_CODE:
                    to_remove_sno = edited_sno_dups[~edited_sno_dups["Keep?"]]["Key"].tolist()
                    if st.button(f"🗑️ Remove {len(to_remove_sno)} Unchecked Record(s) & Reverse Counts", type="primary", width="stretch", disabled=not to_remove_sno, key="remove_sno_dups_btn"):
                        removed = remove_install_log_rows(to_remove_sno)
                        st.success(f"✅ Removed {removed} duplicate record(s) and corrected Installations totals.")
                        st.rerun()
                elif dup_pin:
                    st.error("❌ Incorrect PIN.")

            near_dups = find_near_time_duplicates() if scanned else pd.DataFrame()
            if not near_dups.empty:
                sub_hdr("clock", "Lower-Confidence: Same Installer, Times Within 2 Minutes")
                render_scroll_table(near_dups, max_height=500)



            st.markdown("**4. Installations higher than the uploaded installs behind them**")
            st.markdown("""
        <div class="info-box">
        Finds Installations rows whose total is <b>higher</b> than the uploaded installs behind
        them. Each flagged row holds real uploaded installs <b>plus</b> an extra amount — so the
        fix is to remove the extra, never to delete the row.
        </div>
        """, unsafe_allow_html=True)
            if st.button("🔎 Run Discrepancy Check", width="stretch", key="run_discrepancy_check"):
                # Kept in session state: a button drawn inside another button's
                # result never fires, because clicking it reruns the app and the
                # outer button is no longer "pressed".
                st.session_state["discrepancy_report"] = diagnose_installations_discrepancy()

            if "discrepancy_report" in st.session_state:
                flagged = st.session_state["discrepancy_report"]
                if flagged.empty:
                    st.success("✅ No discrepancies — every row matches its uploaded installs.")
                else:
                    extra_total = int(flagged["Implied Manual Qty"].sum())
                    st.warning(f"⚠️ {len(flagged)} row(s) have {extra_total} install(s) more than their uploads support.")
                    st.markdown("""
                <div class="warn-box">
                Tick a row to remove its extra — its uploaded installs stay, split correctly into
                1PH / 3PH. Leave a row unticked only if the extra is real work that was never uploaded.
                </div>
                """, unsafe_allow_html=True)
                    select_all = st.checkbox("Select all rows", key="discrepancy_select_all")
                    editable = flagged.copy()
                    editable.insert(0, "Remove extra", bool(select_all))
                    edited = st.data_editor(
                        editable, width="stretch", hide_index=True,
                        # The key includes the select-all state so toggling it
                        # rebuilds the ticks instead of keeping stale ones.
                        key=f"discrepancy_editor_{int(select_all)}",
                        disabled=[col for col in editable.columns if col != "Remove extra"],
                        height=dataframe_height(len(editable)),
                    )
                    picked = edited[edited["Remove extra"]]
                    extra = int(picked["Implied Manual Qty"].sum()) if not picked.empty else 0
                    if st.button(f"Remove {extra} extra install(s) from {len(picked)} row(s)", type="primary",
                                 width="stretch", disabled=picked.empty, key="apply_discrepancy_fix"):
                        keys = list(zip(picked["Date"], picked["Technician"], picked["Location"]))
                        n = reduce_rows_to_upload_counts(keys)
                        del st.session_state["discrepancy_report"]
                        if n:
                            st.success(f"✅ Removed {extra} extra install(s) from {n} row(s). Dashboard now matches Analytics.")
                        else:
                            st.error("Nothing changed — those rows may have been edited since the check ran. Run the check again.")
                        st.rerun()

                if not flagged.empty:
                    download_button("📥 Download This Report", data=flagged.to_csv(index=False).encode("utf-8"),
                                       file_name="installations_discrepancy_report.csv", mime="text/csv",
                                       width="stretch", on_click="ignore")


            st.markdown("**5. Map — same Consumer No twice on one day**")
            if st.button("🔎 Scan For Duplicates", width="stretch", key="scan_map_dups_btn"):
                st.session_state["map_dups_scanned"] = True
            if st.session_state.get("map_dups_scanned"):
                map_dups = find_map_duplicates()
                if map_dups.empty:
                    st.success("✅ No same-SNO-same-date duplicates found in Map data.")
                else:
                    st.warning(f"⚠️ Found {len(map_dups)} record(s) across duplicate SNO+date clusters. Uncheck 'Keep?' to remove — a sensible default (keep earliest, remove the rest) is pre-selected.")
                    edited_map_dups = st.data_editor(map_dups, width="stretch", hide_index=True, key="map_dups_editor", disabled=[c for c in map_dups.columns if c != "Keep?"])
                    to_remove = edited_map_dups[~edited_map_dups["Keep?"]]["Key"].tolist()
                    if st.button(f"🗑️ Remove {len(to_remove)} Unchecked Record(s)", type="primary", width="stretch", disabled=not to_remove, key="remove_map_dups_btn"):
                        removed = remove_map_records(to_remove)
                        st.success(f"✅ Removed {removed} duplicate record(s) from the Map.")
                        st.rerun()


            st.markdown("**6. Install log rows missing from Installations**")
            _sc = stock_check()
            _n_short = int(_sc["short"]["s1"].sum() + _sc["short"]["s3"].sum()) if not _sc["short"].empty else 0
            if not _n_short:
                st.caption("✅ Every install in the log is counted in Installations.")
            if _n_short:
                render_scroll_table(_sc["short"].rename(columns={
                    "date": "Date", "tech_name": "Technician", "location": "Location",
                    "l1": "Log 1PH", "l3": "Log 3PH", "i1": "Inst 1PH", "i3": "Inst 3PH",
                    "s1": "Missing 1PH", "s3": "Missing 3PH"})[
                    ["Date", "Technician", "Location", "Log 1PH", "Inst 1PH", "Missing 1PH",
                     "Log 3PH", "Inst 3PH", "Missing 3PH"]], max_height=360)
                if st.button(f"Add the {_n_short:,} missing install(s) to Installations", type="primary",
                             width="stretch", key="stock_add_missing"):
                    _added = add_missing_installs(_sc["short"])
                    if _added > 0:
                        st.success(f"✅ Added {_added:,} install(s) to Installations — stock updated.")
                        st.rerun()
                    elif _added < 0:
                        st.error("❌ Couldn't save Installations — try again.")

        # ── Analytics reset (PIN) ────────────────────────────────────────────
        with st.expander("🔒 Reset Analytics Data (start a new day)"):
            st.markdown('<div class="danger-box">⚠️ This permanently deletes all Analytics data collected so far. Do this at the end of the day, once you\'re done reviewing.</div>', unsafe_allow_html=True)
            _P_reset = analytics_pending()
            _held_reset = len(_P_reset["sno_repeat"]) + len(_P_reset["manual"])
            if _held_reset:
                st.markdown(f'<div class="warn-box">{_held_reset:,} install(s) are still held for review under '
                            'Analytics → Install Log. Resetting drops them without recording them — review them '
                            'first.</div>', unsafe_allow_html=True)
            reset_pin = st.text_input("Enter PIN to unlock reset", type="password", key="analytics_reset_pin")
            if reset_pin == PIN_CODE:
                confirm_reset = st.checkbox("I understand this will delete all Analytics data collected so far")
                if st.button("🗑️ Reset Analytics Data", type="primary", disabled=not confirm_reset, width="stretch"):
                    empty_df = pd.DataFrame(columns=["key", "date", "time", "installer_id", "hour", "location", "meter_type", "sno", "old_meter_no", "new_meter_no", "lat", "long", "change_slip", "check_meter", REVIEW_COL])
                    if safe_update("AnalyticsRaw", empty_df):
                        st.success("✅ Analytics data cleared. Ready for a new day.")
                        st.rerun()
            elif reset_pin:
                st.error("❌ Incorrect PIN.")

        if not str(get_setting("phase_fix_applied", "")).strip():   # one-time fix: hidden once applied
            with st.expander("🔢 Fix 1PH / 3PH Install Counts", expanded=True):
                already = str(get_setting("phase_fix_applied", "")).strip()
                if already:
                    st.success(f"Already applied on {already}. Counts from new uploads are correct.")
                else:
                    st.markdown("""
                <div class="warn-box">
                Installs whose meter type contains both a 1 and a 3 (e.g. <b>3PH 10-60A</b>)
                were counted as 1PH <b>and</b> 3PH, so Dashboard totals ran higher than Analytics.
                New uploads are now correct. This corrects what is already saved.
                </div>
                """, unsafe_allow_html=True)
                    if st.button("Preview Correction", width="stretch", key="preview_phase_fix"):
                        st.session_state["phase_fix_plan"] = plan_phase_count_repair()

                    if "phase_fix_plan" in st.session_state:
                        plan, values = st.session_state["phase_fix_plan"]
                        if not values.empty:
                            st.markdown("**How each meter type in your data was counted:**")
                            render_scroll_table(values)
                        if plan.empty:
                            st.info("No correction needed — nothing was double counted.")
                        else:
                            d1, d3 = int(plan["d_1ph"].sum()), int(plan["d_3ph"].sum())
                            render_stat_tiles([
                                ("bolt", f"{d1:+,}", "1PH", "change", "danger" if d1 < 0 else "normal"),
                                ("bolt", f"{d3:+,}", "3PH", "change", "danger" if d3 < 0 else "normal"),
                                ("target", f"{d1 + d3:+,}", "Total", "change", "danger" if d1 + d3 < 0 else "normal"),
                            ])
                            by_date = plan.groupby("date")[["d_1ph", "d_3ph"]].sum().reset_index()
                            by_date["Total change"] = by_date["d_1ph"] + by_date["d_3ph"]
                            by_date.columns = ["Date", "1PH change", "3PH change", "Total change"]
                            render_scroll_table(by_date.sort_values("Date", ascending=False))
                            if st.button(f"Apply Correction to {len(plan)} row(s)", type="primary",
                                         width="stretch", key="apply_phase_fix"):
                                n = apply_phase_count_repair(plan)
                                if n:
                                    # Guard: the correction is a one-time delta. Running
                                    # it twice would subtract the overcount twice.
                                    save_setting("phase_fix_applied", today_ist().isoformat())
                                    del st.session_state["phase_fix_plan"]
                                    st.success(f"✅ Corrected {n} row(s). Dashboard now matches Analytics.")
                                    st.rerun()
                                else:
                                    st.error("Nothing was updated — no matching Installations rows found.")



# ── End of the run: clear the first-load screen ──────────────────────────────
_splash.empty()
st.session_state["_splash_done"] = True
