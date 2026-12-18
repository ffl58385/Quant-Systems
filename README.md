# AXIOM V47  /  Algo Intelligence

A free research prototype for currency pairs, commodity markets and stocks. This release starts with USD/JPY. It simulates orders locally. It has no broker connection or live order routing.

## Start in one minute

1. Unzip the download. Double-click **AXIOM_V47_Sample.html** in Finder. This offline report needs only a browser.
2. Leave USD/JPY selected. Change **Normal session** to **Feed outage**. The report jumps to the first stale event. Move the slider to see quoting resume after the pause.
3. Select **Strategy lab**, then **Commodity currencies** or **Stocks · US & Japan**. Compare the return, worst drawdown and results at twice the cost. The report contains fixed examples, all generated from synthetic prices.

## Run the full application

On a Mac with Python 3.11–3.13 installed, open **Start_Axiom.command** from the extracted folder. The first run downloads packages into a local virtual environment. Choose two private passwords when prompted or press Return to use the synthetic examples. The script leaves existing Streamlit secrets untouched. It opens a local browser session. Stop the session with Control+C in Terminal.

If Finder does not launch the script, use Terminal in that folder and run `bash Start_Axiom.command`. Python 3.12 is the recommended version. If you prefer the manual route, run the following from the extracted directory.

```bash
python3 -m venv .venv47
source .venv47/bin/activate
python3 -m pip install -r requirements.txt
python3 local_setup.py
python3 -m streamlit run app.py --server.address=127.0.0.1
```

Open [the workstation](http://127.0.0.1:8501) if the browser stays closed. Windows users can use `py -3.12 -m venv .venv47` and substitute `.venv47\Scripts\python.exe` for python3 in the remaining commands, omitting the activation line.

### If you already use the V37 Streamlit project

- Keep the existing secrets, backup data and V37 folder. The full ZIP contains the project files at its root. Use **app.py** as the entry point in the new copy. Install the updated requirements.
- The existing **MARKET_MAKER_PASSWORD** opens both data import tools and the classic trading workspaces. **TERMINAL_PASSWORD** opens the original research terminal. **SEC_USER_AGENT** remains optional. Store secrets in Streamlit Secrets or the untracked local .streamlit/secrets.toml file. Keep secrets out of source control.
- The sample views remain open. Historical research and uploads require unlocking. The 51 classic tools are available under **All workspaces**. Search for futures, options, SABR, Hawkes or risk.
- The old digital-asset feed, symbols and defaults were removed. Classic paper accounts use simulated USD-denominated depth. Prior account files with incompatible instruments cannot be restored into this universe. Keep V37 to inspect them. The existing optional service files remain separate. The new tools need no server account, database or subscription.
- This archive makes no changes to your hosted site. A shared workspace password is suitable for a private prototype. Use a separate authentication system and deployment review before sharing private data with others.

## How to use the new tools

| Goal | Where to go |
| --- | --- |
| Watch quotes respond to a jump | Market maker → Session → Price jump → Risk log |
| Compare the cost of execution | Market maker → Performance → Run five stress checks |
| Inspect a fill | Market maker → Fills & export. Match the decision number to the quote replay. |
| Load real event records | Unlock market maker → Session → Event CSV |
| Test later dates | Strategy lab → Universe → Run comparison → Validation & export |
| See the link between commodity funds and FX | Strategy lab → Cross-asset → Run comparison → Portfolio |
| Understand a signal | Strategy lab → Model decisions → state probabilities, pair screen, direction scores and factor ranks |
| Change the model or cost assumptions | Strategy lab → Trading costs, training & exposure → Run comparison |

The market maker evaluates an intraday event sequence. The strategy lab evaluates daily positions. The two results have different units and horizons. They are deliberately kept separate.

### Your data

- **Events**. Download the template inside Market maker. Columns are time, sequence, symbol, bid, ask, bid_size, ask_size, side, trade and size. Each row gives a trade against the previous book followed by an updated top of book. Use B for buyer-initiated, S for seller-initiated, or - with zero trade and size for book-only rows. Use UTC, one symbol, native units and a strictly increasing integer sequence. The first row initializes the book. Gaps trigger a pause. Maximum 50,000 events or 20 MB. A venue with different tick conventions may need a registry change.
- **Daily prices**. Download the template inside Strategy lab. Use Date in YYYY-MM-DD format and 2–12 named columns of adjusted daily closes or FX rates. Optional volume columns use the _volume suffix. Use 380–5,000 strictly increasing common dates. Missing prices, duplicates and unsupported symbols are rejected. A CSV supplies its own universe. The focus and peer controls set the pair.
- **Optional factors**. Use asof, symbol and one or more of carry_pct, quality, value and macro. Enter the publication date and the version available on that day. Higher scores rank higher. The signed annual carry percentage is for the long side. Each observation enters after its publication day and persists until replaced. Do not backfill revised financial statements.
- **Yahoo Finance**. The lab requests five years of adjusted daily history and drops the most recent row of each series. Provider access, completeness, synchronized closing times and licensing are outside AXIOM's control. A failed request stops the analysis. Use a CSV when access is unavailable.
- Data selected in Streamlit is processed by the machine running the app. If running on a remote server, use only data you are allowed to send there. CSV exports can contain your original data. Protect them accordingly.

### Reproducing the sample

The offline report uses seed 47 for 16 instruments across five scenarios. Each session has 1,500 events. The graph samples the event history for display. Its totals use every event. The five daily baskets use 756 generated business days and the three core classifiers. XGBoost is optional in the full lab and installed by default on Linux x86-64. Leave it off to match the sample. An installation with the optional xgboost package can enable it on other systems.

Run `python3 sample_report.py` to rebuild the standalone report. Run `python3 -m pip install -r requirements-test.txt` and `python3 -m pytest -q` to run the tests. The report build uses the supplied template and the same engines as the application.

Read **METHODS.md** for accounting conventions, limitations and references.

