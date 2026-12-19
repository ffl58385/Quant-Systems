# AXIOM Maker V48

This free, single-user prototype focuses on how a market maker prices both sides of a market, manages inventory and checks execution quality. Start with [the short walkthrough](START_HERE.txt). This edition has four views. The other terminal, company pages and daily investment lab remain in the earlier project. The original files are unchanged.

| View | What to try |
| --- | --- |
| Quote desk | Play a session, inspect a quote, test a stop and follow the risk events back to their original decisions. |
| Market data | Load actual FX observations, inspect spreads and compare the next midpoint with a simple model. |
| Validation | Change execution assumptions or replay the weakest result in any of six simulated market conditions. |
| Trade log | Check fees, inventory gains or losses and the price move after each simulated fill. Click the decision number to see why it happened. |

The simulator opens in a modern browser with no installation. Prices in synthetic sessions use arbitrary starting levels. Charts on the quote desk are indexed by event. Every session has a known end. Quotes that cannot arrive before that point are suppressed. The player steps through an already computed result.

## Markets

USD/JPY is a currency pair quoted in yen per dollar. It is the starting market. AUD/USD, NZD/USD and USD/CAD form the commodity currency group. EUR/USD and GBP/USD complete the FX set. The simulator also covers GC and CL futures, SPY, EWJ, GLD and USO funds, and AAPL, MSFT, NVDA and TM shares or depositary receipts. EWJ and TM give US-listed exposure to Japan. Gold and oil funds are separate instruments from their corresponding futures.

## Connections

With Python 3.11 or later, use **Start_Maker.command** on a Mac or run `python3 app.py` from the extracted folder. The browser and Python program run on the same machine. No pip packages or web build tools are required to use the desk. Broker links start off. The launcher requests no broker credentials unless you explicitly select one of the optional modes.

| Source | Scope of this integration | How to enable |
| --- | --- | --- |
| [GMO FX](https://api.coin.z.com/fxdocs/) | Public FX bid and ask snapshot plus paired one-minute closes for the five FX pairs other than USD/CAD | Default launcher |
| [European Central Bank via Frankfurter](https://frankfurter.dev/) | Dated reference for all six pairs, with no tradable spread | Get reference in the standalone page or the local app |
| [TradeLocker demo](https://public-api.tradelocker.com/reference/getquotes) | One manual price snapshot at a time for uniquely matched FX instruments | TradeLocker_Demo.command or `python3 app.py --tradelocker-demo` |
| [OANDA practice](https://developer.oanda.com/rest-live-v20/pricing-ep/) | FX prices and top liquidity on a practice account | `python3 app.py --oanda-practice` |
| [Alpaca IEX](https://docs.alpaca.markets/us/reference/stocklatestquotesingle-1) | A single US venue for the eight stocks and funds in the simulator | `python3 app.py --alpaca-iex` |

The source selector reports which providers are configured for each instrument. An available source can still reject a request. Account permissions, geographic restrictions, data terms, network access, venue hours and rate limits can affect results. The included futures are replay-only. No price feed silently substitutes generated observations after a failure.

**Public FX.** Select Market data, then Load session. The provider labels the trading day in Japan. The app displays the end of each one-minute bar in UTC. It pairs the bid and ask closes strictly by bar timestamp and excludes unfinished, missing, locked and crossed pairs. Closes can be asynchronous within a minute. Choose an earlier weekday if a session has insufficient data. Public history and references can be cached for five minutes. The optional five-second watch uses sequential snapshots, retains up to 2,000 observations, and stops on a feed problem, tab change or hidden window. Choosing a different instrument, source or date clears the observation view.

**TradeLocker.** Use demo credentials only. The [API guide](https://public-api.tradelocker.com/docs/getting-started) describes the demo server, email, password and session token. [Open Demo Access](https://support.tradelocker.com/en/articles/15798333-what-is-oda) is separate from broker-linked accounts. If your free profile lacks the required server or password, stay with the public feeds. Do not enter a social sign-in password. Ask your demo provider whether public API pricing is supported before trying it.

The optional launcher prompts privately in Terminal, sends the demo login to the fixed demo host, discovers active accounts, and uses only matching FOREX symbols and unique INFO routes. Multiple accounts trigger a local selection prompt. Ambiguous names and broker suffixes are skipped. The adapter polls only when asked, at most once per ten seconds. A quote with unknown source time is displayed with its receipt time and excluded from next-price tests. If a session expires, stop the app and start a fresh demo session. The client contains no order functions. Treat session tokens like passwords because broker permissions can be broader than the features used here.

**Privacy.** The server listens on 127.0.0.1 on a temporary port. Keep its session link private. Credentials go to the selected provider from the local Python process. AXIOM writes no credential or token files. Control+C ends the process. Close the browser tab to discard its in-memory view. An existing MARKET_MAKER_PASSWORD environment variable, project .streamlit/secrets.toml entry or home .streamlit/secrets.toml entry gates the local launcher when present. The standalone simulation is open and has no authenticated feeds. The launcher is for a trusted computer. Do not expose the local server to a public network.

## How the model works

- **Fixed** quotes around the midpoint with a configurable half-spread. **Inventory** adjusts for displayed depth, signed position, volatility, fee estimates and recent adverse price moves.
- **Flow-aware** also responds to signed trade size, a faster volatility estimate and separate buy and sell markouts. When repeated fills are followed by unfavorable prices, it widens that side. It can reduce size or withdraw a side under persistent pressure. These rules use information that has arrived by the decision event. They are interpretable heuristics.
- **Timing** follows the V47 event convention. An incoming trade consumes liquidity against the previous book. The row then shows the updated bid and ask. Orders must originate at a prior decision and survive modeled delay, expiry, price checks and queue depletion. Size can be partial. A price through a resting order can clear its queue. Actual queue position cannot be inferred from the top of book.
- **Risk** includes position and notional caps, rolling update budgets, quote age, loss and peak drawdown stops, jump pauses and missing data detection. A gap clears queued instructions and unresolved markouts. Protective cancellations are immediate in this model. Optional hedges reduce the position in the same instrument when it reaches 80% of the cap. Stops and final exits are constrained by displayed size. A price change can exceed a stop threshold. An incomplete exit leaves the remaining position valued at the midpoint.
- **Net P&L** equals passive edge plus inventory movement plus hedge and exit edge, less fees. Passive edge uses the midpoint before the trade. Inventory changes are marked to subsequent midpoints. For USD/JPY and USD/CAD each local currency movement is converted to dollars at its ending midpoint. GC and CL use multipliers of 100 and 1,000 respectively. Their modeled ticks are each worth USD 10 per contract. Fees and instrument settings are simulation inputs.
- **Markouts** measure the signed change from fill price to a later midpoint times size and multiplier, in USD. Positive favors the maker. Unfinished horizons stay blank. The log reports separate 1, 5 and 20 event means and counts. Quote coverage is the fraction of events with at least one resting side before processing a trade.
- **Market data** uses a separate observational model. It centers on midpoint with a depth adjustment when sizes are available. Half-width is the greater of fees plus one tick and half the market spread plus one quarter of recent volatility in ticks. It suppresses quotes during warmup, invalid market states, gaps and excessive spreads. It checks the next eligible adjacent observation for a move outside the model prices. A move outside cannot establish a transaction, profitability or queue priority.
- **Validation** compares both policies on identical inputs. The five checks cover base assumptions, twice the fees, two more events of latency, full displayed queue ahead, and the combined changes. The session suite generates 1,500 events for each seed from 4801 to 4830. Five seeds apply to each scenario in menu order. The bands resample paired net differences 1,000 times with replacement. They describe a synthetic mix. Results include open exposure at midpoint, and the findings show the subset where both policies finish flat. Manual stops affect only the current replay. Switching settings, session or instrument clears them.

## Event files and audit

Under Settings, expand Event files & replay seed and download a template. The optional **tests/v47_usdjpy.csv** is an original synthetic regression session. Select USD/JPY before loading it. Use a plain, comma-separated UTF-8 file with the following exact header.

```text
time,sequence,symbol,bid,ask,bid_size,ask_size,side,trade,size
```

Use one supported symbol, 2 to 50,000 rows, at most 10 MB, ISO timestamps with UTC offsets, ordered sequence numbers, and prices on the tick grid. Sizes are native whole units. Use B for a buyer aggressor, S for a seller aggressor, and - with zero trade and size for a book-only update. Start with a book-only row. Timestamps are stored at millisecond precision. Sequence gaps trigger a pause. Observation exports lack aggressor trades and cannot serve as fill replays.

Trade log exports fill CSV and a full JSON audit with the tape, configuration, selected policy decisions and fills, and summaries of the three policies. The JSON uses zero-based indices. Browser labels and fill CSV use one-based event numbers. Validation exports paired results and settings. Treat any exports containing your own or licensed data as private.

## Verification and source

The regression fixture reproduces V47 fixed and inventory net results of USD 6.21334 and USD 3.44007. The default V48 USD/JPY batch puts Flow-aware ahead of Fixed in 21 of 30 generated sessions, including zero of five price jumps. Three pairs leave one or both strategies with a residual position. These are software checks. They do not establish performance with real money.

The included browser page is prebuilt. To make changes, edit the modules under src or instruments.json and regenerate the page. Node 20 or newer is only needed to run the JavaScript tests.

```bash
python3 build.py
python3 -m unittest discover -s tests
node --test tests/engine.test.js
```

The engine, interface, instruments, local server and price adapters live in separate files. Provider tests use local fixtures. TradeLocker, OANDA and Alpaca have not been tested against personal accounts. No connection was made to a trading account for this release.

## Design references and limits

[Citadel Securities on engineering](https://www.citadelsecurities.com/careers/career-perspectives/engineering-the-systems-behind-modern-market-making/), [Avellaneda and Stoikov on inventory-based pricing](https://math.nyu.edu/~avellane/HighFrequencyTrading.pdf) and [FINRA on algorithm testing and controls](https://www.finra.org/rules-guidance/notices/15-09) provide public background. AXIOM is an independent educational implementation with no affiliation or proprietary firm logic.

The model omits exchange queue records, hidden liquidity, order impact, actual cancellation races, financing, funding, dividends, margin, borrow availability, futures expiry and rolls. It cannot provide exchange access or prove executable prices. For a stronger test, use licensed, timestamped bid, ask and aggressor trades on fresh dates, freeze the settings before evaluation, and review fees, markouts, open exposure and drawdown alongside net results.
