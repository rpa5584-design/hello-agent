"""SQLite persistence for the single local paper account and reproducible backtests."""
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path

from .database import connect
from .trading import (FAST_WINDOW, SLOW_WINDOW, STARTING_CASH_CENTS,
                     ORDER_NOTIONAL_CENTS, Position, apply_fill,
                     calculate_indicators, json_dump, run_backtest, utc_now)

SUPPORTED_SYMBOLS = ("BTC-USD", "ETH-USD")


def _bars(connection, symbol: str | None = None, *, include_fixture: bool = False) -> list[dict]:
    params: tuple = ()
    provenance = "('yahoo_interval','fixture_interval')" if include_fixture else "('yahoo_interval')"
    where = f"WHERE v.provenance IN {provenance}"
    if symbol:
        where += " AND v.symbol=?"
        params = (symbol,)
    rows = connection.execute(f"""SELECT v.version_id,v.state_json
        FROM interval_versions v JOIN (
          SELECT symbol,provenance,source_time_s,max(version_id) AS version_id
          FROM interval_versions WHERE provenance IN {provenance}
          GROUP BY symbol,provenance,source_time_s
        ) latest ON latest.version_id=v.version_id
        {where} ORDER BY v.source_time_s,v.symbol""", params).fetchall()
    return [{**json.loads(row["state_json"]), "version_id": row["version_id"]} for row in rows]


class TradingStore:
    def __init__(self, path: Path, *, include_fixture: bool = False,
                 fast: int = FAST_WINDOW, slow: int = SLOW_WINDOW):
        self.path = Path(path)
        self.include_fixture = include_fixture
        self.fast, self.slow = fast, slow

    @staticmethod
    def _ensure_account(connection) -> None:
        connection.execute("""INSERT OR IGNORE INTO paper_account
            (singleton,initial_cash_cents,cash_cents,realized_pnl_cents,created_at)
            VALUES (1,?,?,0,?)""", (STARTING_CASH_CENTS, STARTING_CASH_CENTS, utc_now()))

    @staticmethod
    def _position(connection, symbol: str) -> Position:
        row = connection.execute("SELECT quantity,cost_cents FROM paper_positions WHERE symbol=?",
                                 (symbol,)).fetchone()
        return Position(Decimal(row["quantity"]), row["cost_cents"]) if row else Position()

    def ai_trading_status(self) -> dict:
        with connect(self.path, readonly=True) as connection:
            row = connection.execute("SELECT * FROM ai_trading_settings WHERE singleton=1").fetchone()
            enabled = bool(row["enabled"]) if row else False
            baseline = json.loads(row["baseline_json"]) if row else {}
            decisions = [dict(item) for item in connection.execute(
                "SELECT * FROM ai_trading_decisions ORDER BY decision_id DESC LIMIT 20")]
        for item in decisions:
            item["account_state"] = json.loads(item.pop("account_state_json"))
        latest = decisions[0] if decisions else None
        return {"enabled": enabled, "baseline": baseline,
                "latest_decision": latest, "decisions": decisions}

    def set_ai_trading_mode(self, enabled: bool) -> dict:
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be a boolean")
        with connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT enabled,baseline_json FROM ai_trading_settings WHERE singleton=1").fetchone()
            if enabled and not (existing and existing["enabled"]):
                baseline = {}
                for bar in _bars(connection):
                    if bar.get("app_completion") == "interval_elapsed_by_app":
                        baseline[bar["symbol"]] = max(
                            baseline.get(bar["symbol"], 0), bar["source_time_s"])
            elif existing:
                baseline = json.loads(existing["baseline_json"])
            else:
                baseline = {}
            connection.execute("""INSERT INTO ai_trading_settings
                (singleton,enabled,baseline_json,updated_at) VALUES (1,?,?,?)
                ON CONFLICT(singleton) DO UPDATE SET enabled=excluded.enabled,
                baseline_json=excluded.baseline_json,updated_at=excluded.updated_at""",
                (int(enabled), json.dumps(baseline, separators=(",", ":")), utc_now()))
        return self.ai_trading_status()

    def sync(self, *, decision_provider=None) -> dict:
        """Idempotently process saved candles; open orders fill only at a later candle open."""
        ai_mode_enabled = self.ai_trading_status()["enabled"]
        with connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._ensure_account(connection)
            bars = _bars(connection, include_fixture=self.include_fixture)
            indicators = {symbol: calculate_indicators(
                [bar for bar in bars if bar["symbol"] == symbol], self.fast, self.slow)
                for symbol in SUPPORTED_SYMBOLS}
            confirmed_by_symbol = {symbol: {item["source_time_s"]: item
                for item in indicators[symbol]["confirmed_signals"]} for symbol in SUPPORTED_SYMBOLS}
            for bar in bars:
                symbol = bar["symbol"]
                if symbol not in SUPPORTED_SYMBOLS:
                    continue
                time_s = bar["source_time_s"]
                progress = connection.execute(
                    "SELECT * FROM paper_bar_progress WHERE symbol=? AND source_time_s=?",
                    (symbol, time_s)).fetchone()
                if progress is None:
                    connection.execute("""INSERT INTO paper_bar_progress
                        (symbol,source_time_s,version_id,open_processed,signal_processed)
                        VALUES (?,?,?,0,0)""", (symbol, time_s, bar["version_id"]))
                    open_processed = signal_processed = False
                else:
                    open_processed = bool(progress["open_processed"])
                    signal_processed = bool(progress["signal_processed"])

                if not open_processed:
                    order = connection.execute("""SELECT * FROM paper_orders
                        WHERE symbol=? AND status='PENDING' ORDER BY order_id LIMIT 1""",
                        (symbol,)).fetchone()
                    if order:
                        account = connection.execute("SELECT * FROM paper_account WHERE singleton=1").fetchone()
                        position = self._position(connection, symbol)
                        cash, updated_position, facts = apply_fill(
                            account["cash_cents"], position, order["side"], bar["open"],
                            notional_cents=ORDER_NOTIONAL_CENTS)
                        realized = facts["realized_pnl_cents"]
                        connection.execute("""UPDATE paper_account SET cash_cents=?,
                            realized_pnl_cents=realized_pnl_cents+? WHERE singleton=1""",
                            (cash, realized))
                        connection.execute("""INSERT INTO paper_positions(symbol,quantity,cost_cents)
                            VALUES (?,?,?) ON CONFLICT(symbol) DO UPDATE SET
                            quantity=excluded.quantity,cost_cents=excluded.cost_cents""",
                            (symbol, format(updated_position.quantity, "f"), updated_position.cost_cents))
                        connection.execute("""INSERT INTO paper_fills
                            (order_id,symbol,side,fill_time_s,fill_price,quantity,notional_cents,realized_pnl_cents)
                            VALUES (?,?,?,?,?,?,?,?)""", (order["order_id"], symbol, order["side"],
                            time_s, bar["open"], facts["quantity"], facts["notional_cents"], realized))
                        connection.execute("""UPDATE paper_orders SET status='FILLED',fill_time_s=?,
                            fill_price=?,quantity=?,notional_cents=? WHERE order_id=?""",
                            (time_s, bar["open"], facts["quantity"], facts["notional_cents"], order["order_id"]))

                is_complete = bar.get("app_completion") == "interval_elapsed_by_app"
                if is_complete and not signal_processed:
                    signal = confirmed_by_symbol[symbol].get(time_s)
                    if signal and not ai_mode_enabled:
                        position = self._position(connection, symbol)
                        side = "BUY" if signal["signal"] == "UP" and position.quantity == 0 else \
                               "SELL" if signal["signal"] == "DOWN" and position.quantity > 0 else None
                        if side:
                            connection.execute("""INSERT INTO paper_orders
                                (symbol,side,status,signal_time_s,created_at)
                                VALUES (?,?,'PENDING',?,?)""", (symbol, side, time_s, utc_now()))
                    signal_processed = True

                connection.execute("""UPDATE paper_bar_progress SET version_id=?,open_processed=1,
                    signal_processed=? WHERE symbol=? AND source_time_s=?""",
                    (bar["version_id"], int(signal_processed), symbol, time_s))
        if ai_mode_enabled:
            self._evaluate_new_ai_candles(decision_provider)
        account = self.account()
        self._refresh_filled_decision_states(account)
        return account

    def _evaluate_new_ai_candles(self, provider=None) -> None:
        from .decision_models import DecisionRequest
        from .decision_service import make_decision

        with connect(self.path, readonly=True) as connection:
            settings = connection.execute(
                "SELECT enabled,baseline_json FROM ai_trading_settings WHERE singleton=1").fetchone()
            if not settings or not settings["enabled"]:
                return
            baseline = json.loads(settings["baseline_json"])
            bars = _bars(connection)
            completed_by_symbol = {}
            for bar in bars:
                if bar.get("app_completion") == "interval_elapsed_by_app":
                    completed_by_symbol.setdefault(bar["symbol"], []).append(bar)
            existing = {(row["symbol"], row["candle_time_s"]) for row in connection.execute(
                "SELECT symbol,candle_time_s FROM ai_trading_decisions")}

        latest_candidates = []
        missed_candidates = []
        for symbol, completed in completed_by_symbol.items():
            fresh = [bar for bar in completed if bar["source_time_s"] > baseline.get(symbol, 0)
                     and (symbol, bar["source_time_s"]) not in existing]
            if fresh:
                latest = max(fresh, key=lambda bar: bar["source_time_s"])
                latest_candidates.append(latest)
                missed_candidates.extend(bar for bar in fresh if bar is not latest)

        for bar in missed_candidates:
            self._record_decision_skip(bar, None, None, "Skipped because a newer completed candle was already saved.")
        for bar in latest_candidates:
            self._evaluate_ai_candle(bar, provider)

    def _claim_ai_candle(self, bar: dict) -> bool:
        with connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            settings = connection.execute(
                "SELECT enabled,baseline_json FROM ai_trading_settings WHERE singleton=1").fetchone()
            if not settings or not settings["enabled"]:
                return False
            baseline = json.loads(settings["baseline_json"])
            if bar["source_time_s"] <= baseline.get(bar["symbol"], 0):
                return False
            try:
                connection.execute("""INSERT INTO ai_trading_decisions
                    (symbol,candle_time_s,candle_version_id,response_validated,eligible,
                     outcome,reason,account_state_json,created_at)
                    VALUES (?,?,?,0,0,'EVALUATING','Decision request in progress','{}',?)""",
                    (bar["symbol"], bar["source_time_s"], bar["version_id"], utc_now()))
            except Exception as exc:
                if "UNIQUE constraint failed" in str(exc):
                    return False
                raise
        return True

    def _record_decision_skip(self, bar, signal, response, reason: str) -> None:
        account_state = self.account()
        with connect(self.path) as connection:
            connection.execute("""INSERT OR IGNORE INTO ai_trading_decisions
                (symbol,candle_time_s,candle_version_id,ai_decision,explanation,confidence,
                 sma_signal,response_validated,eligible,outcome,reason,account_state_json,created_at)
                VALUES (?,?,?,?,?,?,?,0,0,'TRADE_SKIPPED',?,?,?)""",
                (bar["symbol"], bar["source_time_s"], bar["version_id"],
                 response.decision if response else None, response.explanation if response else None,
                 response.confidence if response else None, signal, reason,
                 json_dump(account_state), utc_now()))

    def _evaluate_ai_candle(self, bar: dict, provider=None) -> None:
        from .decision_models import DecisionRequest
        from .decision_service import DecisionResponseInvalid, make_decision
        symbol, time_s = bar["symbol"], bar["source_time_s"]
        if not self._claim_ai_candle(bar):
            return
        try:
            response = make_decision(DecisionRequest(symbol=symbol), self, provider,
                                     through_time_s=time_s)
        except Exception:
            self._finalize_ai_failure(bar, "AI decision service unavailable or response validation failed.")
            return

        with connect(self.path, readonly=True) as connection:
            symbol_bars = [row for row in _bars(connection, symbol)
                           if row["source_time_s"] <= time_s]
        indicator_rows = calculate_indicators(symbol_bars, self.fast, self.slow)
        signal_row = next((item for item in indicator_rows["confirmed_signals"]
                           if item["source_time_s"] == time_s), None)
        signal = signal_row["signal"] if signal_row else None
        reason = None
        if signal is None:
            reason = "No confirmed SMA crossover occurred on this completed candle."
        elif response.decision == "HOLD":
            reason = "AI decision was HOLD."
        elif response.decision == "BUY" and signal != "UP":
            reason = "AI BUY disagreed with the confirmed SMA signal."
        elif response.decision == "SELL" and signal != "DOWN":
            reason = "AI SELL disagreed with the confirmed SMA signal."
        elif response.decision not in ("BUY", "SELL"):
            reason = "AI decision is not eligible for an order."

        order_id = None
        eligible = reason is None
        if eligible:
            try:
                with connect(self.path) as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    settings = connection.execute(
                        "SELECT enabled FROM ai_trading_settings WHERE singleton=1").fetchone()
                    if not settings or not settings["enabled"]:
                        raise ValueError("AI trading was disabled")
                    current_bars = [item for item in _bars(connection, symbol)
                                    if item.get("app_completion") == "interval_elapsed_by_app"]
                    current_latest = max(current_bars, key=lambda item: item["source_time_s"])
                    current_candle = next((item for item in current_bars
                                           if item["source_time_s"] == time_s), None)
                    if current_latest["source_time_s"] != time_s:
                        raise ValueError("A newer completed candle arrived during AI evaluation")
                    if current_candle is None or current_candle["version_id"] != bar["version_id"]:
                        raise ValueError("The completed candle was revised during AI evaluation")
                    if connection.execute("SELECT 1 FROM paper_orders WHERE symbol=? AND status='PENDING' LIMIT 1",
                                          (symbol,)).fetchone():
                        raise ValueError("A paper order is already pending for this instrument")
                    account = connection.execute(
                        "SELECT cash_cents FROM paper_account WHERE singleton=1").fetchone()
                    cash = account["cash_cents"] if account else STARTING_CASH_CENTS
                    position = self._position(connection, symbol)
                    side = response.decision
                    if side == "BUY" and connection.execute(
                            "SELECT 1 FROM paper_orders WHERE side='BUY' AND status='PENDING' LIMIT 1").fetchone():
                        raise ValueError("A paper BUY order is already pending in the shared account")
                    latest_close = float(bar["close"])
                    # Use the established sizing/accounting validator as a no-side-effect preflight.
                    apply_fill(cash, position, side, latest_close, notional_cents=ORDER_NOTIONAL_CENTS)
                    cursor = connection.execute("""INSERT INTO paper_orders
                        (symbol,side,status,signal_time_s,created_at)
                        VALUES (?,?,'PENDING',?,?)""", (symbol, side, time_s, utc_now()))
                    order_id = cursor.lastrowid
                    reason = "Eligible AI decision agreed with the confirmed SMA crossover; pending next-candle-open fill."
            except Exception as exc:
                if "BUY requires" in str(exc) or "cash is too small" in str(exc):
                    reason = "BUY skipped: simulated account has insufficient available cash or is not flat."
                elif "SELL requires" in str(exc):
                    reason = "SELL skipped: simulated account has no open position."
                elif "pending" in str(exc).lower():
                    reason = "Trade skipped: a pending simulated order prevents a new order."
                elif "disabled" in str(exc).lower():
                    reason = "Trade skipped: AI trading mode is disabled."
                elif "newer completed candle" in str(exc).lower():
                    reason = "Trade skipped: a newer completed candle arrived during AI evaluation."
                elif "revised during" in str(exc).lower():
                    reason = "Trade skipped: the completed candle changed during AI evaluation."
                else:
                    reason = "Trade skipped: simulated account validation failed."
                eligible = False

        account_state = self.account()
        with connect(self.path) as connection:
            connection.execute("""UPDATE ai_trading_decisions SET ai_decision=?,explanation=?,confidence=?,
                sma_signal=?,response_validated=1,eligible=?,order_id=?,outcome=?,reason=?,account_state_json=?
                WHERE symbol=? AND candle_time_s=?""",
                (response.decision, response.explanation, response.confidence, signal, int(eligible),
                 order_id, "ORDER_PLACED" if order_id else "TRADE_SKIPPED", reason,
                 json_dump(account_state), symbol, time_s))

    def _finalize_ai_failure(self, bar: dict, reason: str) -> None:
        account_state = json_dump(self.account())
        with connect(self.path) as connection:
            connection.execute("""UPDATE ai_trading_decisions SET response_validated=0,eligible=0,
                outcome='TRADE_SKIPPED',reason=?,account_state_json=? WHERE symbol=? AND candle_time_s=?""",
                (reason, account_state, bar["symbol"], bar["source_time_s"]))

    def _refresh_filled_decision_states(self, account: dict) -> None:
        with connect(self.path) as connection:
            rows = connection.execute("""SELECT d.symbol,d.candle_time_s,o.status
                FROM ai_trading_decisions d JOIN paper_orders o ON o.order_id=d.order_id
                WHERE d.outcome='ORDER_PLACED' AND d.reason=?""",
                ("Eligible AI decision agreed with the confirmed SMA crossover; pending next-candle-open fill.",)).fetchall()
            for row in rows:
                if row["status"] == "FILLED":
                    connection.execute("""UPDATE ai_trading_decisions SET reason=?,account_state_json=?
                        WHERE symbol=? AND candle_time_s=?""",
                        ("Paper order filled at the next completed candle open through existing simulation.",
                         json_dump(account), row["symbol"], row["candle_time_s"]))

    def account(self) -> dict:
        with connect(self.path, readonly=True) as connection:
            row = connection.execute("SELECT * FROM paper_account WHERE singleton=1").fetchone()
            if row is None:
                initial = cash = STARTING_CASH_CENTS
                realized = 0
            else:
                initial, cash, realized = row["initial_cash_cents"], row["cash_cents"], row["realized_pnl_cents"]
            positions = []
            unrealized = 0
            latest = {}
            for bar in _bars(connection, include_fixture=self.include_fixture):
                latest[bar["symbol"]] = bar
            for position in connection.execute("SELECT * FROM paper_positions ORDER BY symbol"):
                quantity = Decimal(position["quantity"])
                if quantity <= 0:
                    continue
                marked = latest.get(position["symbol"])
                market_value = int((Decimal(str(marked["close"])) * quantity * 100)
                                   .quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if marked else position["cost_cents"]
                unrealized_value = market_value - position["cost_cents"]
                unrealized += unrealized_value
                positions.append({"symbol": position["symbol"], "quantity": position["quantity"],
                    "cost_cents": position["cost_cents"], "mark_price": marked["close"] if marked else None,
                    "mark_time_s": marked["source_time_s"] if marked else None,
                    "market_value_cents": market_value, "unrealized_pnl_cents": unrealized_value})
            order_rows = connection.execute("SELECT * FROM paper_orders ORDER BY order_id DESC LIMIT 50").fetchall()
            fill_rows = connection.execute("SELECT * FROM paper_fills ORDER BY fill_id DESC LIMIT 50").fetchall()
            symbols = set(latest)
            indicators = {symbol: calculate_indicators(_bars(
                connection, symbol, include_fixture=self.include_fixture), self.fast, self.slow)
                          for symbol in sorted(symbols)}
        return {"account_id": "default", "initial_cash_cents": initial, "cash_cents": cash,
            "realized_pnl_cents": realized, "unrealized_pnl_cents": unrealized,
            "equity_cents": cash + sum(p["market_value_cents"] for p in positions),
            "positions": positions, "orders": [dict(item) for item in order_rows],
            "fills": [dict(item) for item in fill_rows], "indicators": indicators,
            "fast_window": self.fast, "slow_window": self.slow,
            "order_notional_cents": ORDER_NOTIONAL_CENTS}

    def decision_context(self, symbol: str, *, candle_limit: int = 20,
                         through_time_s: int | None = None) -> dict | None:
        """Build read-only AI context exclusively from saved interval bars/account rows."""
        if symbol not in SUPPORTED_SYMBOLS:
            raise ValueError("unsupported symbol")
        if not 1 <= candle_limit <= 20:
            raise ValueError("candle limit must be between one and twenty")
        with connect(self.path, readonly=True) as connection:
            symbol_bars = _bars(connection, symbol)
            if through_time_s is not None:
                symbol_bars = [bar for bar in symbol_bars if bar["source_time_s"] <= through_time_s]
            completed = sorted((bar for bar in symbol_bars
                                if bar.get("app_completion") == "interval_elapsed_by_app"),
                               key=lambda bar: bar["source_time_s"])
            if not completed:
                return None

            indicators = calculate_indicators(symbol_bars, self.fast, self.slow)
            last_completed = completed[-1]
            latest_indicator = next(row for row in indicators["rows"]
                                    if row["source_time_s"] == last_completed["source_time_s"])
            confirmed = indicators["confirmed_signals"]
            latest_signal = confirmed[-1] if confirmed else None

            account_row = connection.execute(
                "SELECT * FROM paper_account WHERE singleton=1").fetchone()
            initial_cash = account_row["initial_cash_cents"] if account_row else STARTING_CASH_CENTS
            cash = account_row["cash_cents"] if account_row else STARTING_CASH_CENTS
            realized = account_row["realized_pnl_cents"] if account_row else 0
            all_bars = _bars(connection)
            latest_by_symbol = {}
            for bar in all_bars:
                if (bar.get("app_completion") == "interval_elapsed_by_app"
                        and (through_time_s is None or bar["source_time_s"] <= through_time_s)):
                    latest_by_symbol[bar["symbol"]] = bar
            positions = []
            unrealized = 0
            for row in connection.execute("SELECT * FROM paper_positions ORDER BY symbol"):
                quantity = Decimal(row["quantity"])
                if quantity <= 0 or row["symbol"] not in SUPPORTED_SYMBOLS:
                    continue
                mark = latest_by_symbol.get(row["symbol"])
                market_value = (int((Decimal(str(mark["close"])) * quantity * 100)
                                    .quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                                if mark else row["cost_cents"])
                position_unrealized = market_value - row["cost_cents"]
                unrealized += position_unrealized
                positions.append({
                    "symbol": row["symbol"], "quantity": row["quantity"],
                    "cost_cents": row["cost_cents"],
                    "mark_price": float(mark["close"]) if mark else None,
                    "mark_time_s": mark["source_time_s"] if mark else None,
                    "market_value_cents": market_value,
                    "unrealized_pnl_cents": position_unrealized,
                })
            pending_orders = [dict(row) for row in connection.execute(
                "SELECT symbol,side,status FROM paper_orders WHERE status='PENDING' "
                "AND symbol IN ('BTC-USD','ETH-USD') ORDER BY order_id DESC LIMIT 20")]

        latest_signal_context = ({
            "source_time_s": latest_signal["source_time_s"],
            "signal": latest_signal["signal"],
            "fast_sma": float(latest_signal["fast_sma"]),
            "slow_sma": float(latest_signal["slow_sma"]),
            "signal_status": "confirmed",
        } if latest_signal else None)
        return {
            "symbol": symbol,
            "recent_completed_candles": [{
                "symbol": bar["symbol"], "source_time_s": bar["source_time_s"],
                "open": float(bar["open"]), "high": float(bar["high"]),
                "low": float(bar["low"]), "close": float(bar["close"]),
                "volume": float(bar["volume"]) if bar["volume"] is not None else None,
                "provenance": "yahoo_interval",
                "app_completion": "interval_elapsed_by_app",
            } for bar in completed[-candle_limit:]],
            "sma_5": (float(latest_indicator["fast_sma"])
                      if latest_indicator["fast_sma"] is not None else None),
            "sma_20": (float(latest_indicator["slow_sma"])
                       if latest_indicator["slow_sma"] is not None else None),
            "latest_confirmed_crossover_signal": latest_signal_context,
            "account": {
                "initial_cash_cents": initial_cash,
                "cash_cents": cash,
                "realized_pnl_cents": realized,
                "unrealized_pnl_cents": unrealized,
                "equity_cents": cash + sum(position["market_value_cents"] for position in positions),
                "positions": positions,
                "pending_orders": pending_orders,
            },
        }

    def run_backtest(self, symbol: str) -> dict:
        if symbol not in SUPPORTED_SYMBOLS:
            raise ValueError("unsupported symbol")
        with connect(self.path, readonly=False) as connection:
            connection.execute("BEGIN IMMEDIATE")
            bars = _bars(connection, symbol, include_fixture=self.include_fixture)
            result = run_backtest(bars, symbol=symbol, fast=self.fast, slow=self.slow)
            connection.execute("""INSERT INTO backtest_runs
                (symbol,created_at,starting_cash_cents,ending_cash_cents,realized_pnl_cents,
                 unrealized_pnl_cents,equity_cents,bar_count,result_json)
                VALUES (?,?,?,?,?,?,?,?,?)""", (symbol, utc_now(), result["starting_cash_cents"],
                result["ending_cash_cents"], result["realized_pnl_cents"],
                result["unrealized_pnl_cents"], result["equity_cents"], result["bar_count"],
                json_dump(result)))
            run_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
            result["run_id"] = run_id
            connection.execute("UPDATE backtest_runs SET result_json=? WHERE run_id=?",
                               (json_dump(result), run_id))
            for trade in result["trades"]:
                connection.execute("""INSERT INTO backtest_trades
                    (run_id,symbol,side,signal_time_s,fill_time_s,fill_price,quantity,
                     notional_cents,realized_pnl_cents) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (run_id, symbol, trade["side"], trade["signal_time_s"], trade["fill_time_s"],
                     trade["fill_price"], trade["quantity"], trade["notional_cents"],
                     trade["realized_pnl_cents"]))
        return result

    def latest_backtest(self, symbol: str) -> dict | None:
        with connect(self.path, readonly=True) as connection:
            row = connection.execute("""SELECT result_json FROM backtest_runs
                WHERE symbol=? ORDER BY run_id DESC LIMIT 1""", (symbol,)).fetchone()
            return json.loads(row["result_json"]) if row else None
