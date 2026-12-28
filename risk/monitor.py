"""Single-writer protection loop independent of lead feed availability."""
import threading
import time
from network.stream import UserStream
from core.reconciliation import capture_positions
from core.messages import AccountPositions
from pnl_tracker import snapshot as pnl_snapshot


class Monitor:
    def __init__(self, owner):
        self.owner = owner
        self.lock = threading.RLock()
        self.exit = threading.Event()
        self.changed = threading.Event()
        self.stream = None
        self.last_check = 0
        self._audit_times = {}
        self.status = "轮询待机"
        self.stream_status = "REST"
        self.worker = threading.Thread(target=self.run, daemon=True, name="risk-monitor")

    def shutdown(self):
        self.exit.set()
        self.changed.set()
        if self.stream:
            self.stream.close()

    def report(self, message):
        self.stream_status = message
        self.owner.events.put(("log", "INFO", message))

    def update_stream(self, broker):
        if self.stream and self.stream.broker is not broker:
            self.stream.close()
            self.stream = None
            self.stream_status = "REST"
        if broker and not self.stream:
            self.stream = UserStream(broker, self.changed.set, self.report)
            self.stream.start()

    def run(self):
        while not self.exit.is_set():
            notified = self.changed.wait(5)
            self.changed.clear()
            if self.exit.is_set():
                break
            try:
                with self.lock:
                    if self.exit.is_set():
                        break
                    self.check(notified)
            except Exception as exc:
                self.status = "风控检查失败"
                self.owner.events.put(("log", "ERROR", self.status + " · " + type(exc).__name__))
            self.exit.wait(0.5)

    def publish_positions(self, positions, session):
        """The account stream never supplies a lead signal or refreshes its timestamp."""
        app = self.owner
        snapshot, rows = pnl_snapshot(positions, app._last_marks, app.rule.my_equity,
                                      leverage=app.rule.leverage)
        key, broker_epoch = session
        app.events.put(AccountPositions(key, broker_epoch, rows, snapshot["unreal"],
                                        capture_positions(app.engine, positions, app._sim_ticks)))

    def audit_one(self, positions, notified):
        """Bound background history reads. Every managed exit still does a fresh check."""
        engine = self.owner.engine
        if not hasattr(engine.executor.binance, "account_fills"):
            return
        legs = {leg for leg in engine.filled if leg[0] not in engine.pending
                and leg[0] not in engine.journal.active and engine.managed_book(*leg) > 1e-12}
        legs.update(tuple(key.split("|")) for key in engine.journal.proof_errors)
        # A preflight can retire the last lot before the next background check.
        # Its outstanding stop must still be reconciled, including after restart.
        legs.update((symbol, stop["side"]) for symbol, stop in engine.protective_stops.items()
                    if not stop.get("inactive"))
        now = time.monotonic()
        times = {leg: self._audit_times.get(leg, -float("inf")) for leg in legs}
        self._audit_times = times
        if not times:
            return
        leg = min(times, key=times.get)
        if now - times[leg] < (2 if notified else 30):
            return
        times[leg] = now
        engine.audit_ownership(*leg, positions=positions)

    def check(self, notified):
        app = self.owner
        engine = app.engine
        active = (app._broker_sig and app._broker_sig[0] in ("live", "testnet")
                  and app.executor.binance is app.broker)
        live = active and app._broker_sig[0] == "live"
        if active and engine.protective_stops:
            engine.sync_stops()
        watch = active and (app.following or engine.risk_locked or engine.journal.active or engine._cancel_retry)
        # Public polling must not reopen a previous account stream. Existing
        # risk recovery keeps its own subscription independently of polling.
        key, mode = app.runtime.account_context() if live else (None, None)
        account_poll = live and app.running.is_set() and mode == "live"
        listen = live and app.cfg.get("user_stream") is True and (watch or account_poll)
        self.update_stream(app.broker if listen else None)
        session = (key, app._broker_epoch) if listen else None
        if not watch:
            if active and (engine.journal.residuals or engine.protective_stops or
                           engine.journal.proof_errors or (listen and notified)):
                positions = engine.read_inventory()
                self.audit_one(positions, notified)
                if listen and notified:
                    self.publish_positions(positions, session)
            self.status = "未启用"
            return
        if engine.journal.active:
            engine.recover_entries()
        if engine._cancel_retry:
            engine._drain_cancel_retry()
        if notified or engine.risk_locked:
            engine.orders_ready = engine.rebuild_from_exchange()
        if notified or engine.risk_locked or engine.pending:
            engine.reconcile()
        if engine.risk_locked:
            engine.cancel_risk_orders()
            if engine.journal.residuals and engine.orders_ready:
                engine.repair_exits(follow=False)
        positions = engine.read_inventory()
        if engine.rule.margin_type.upper() == "ISOLATED":
            killed = engine.guard_liquidation(positions)
        else:
            killed = engine.guard_loss(positions)
        if not killed:
            self.audit_one(positions, notified)
        self.last_check = time.monotonic()
        self.status = "风控锁定" if engine.risk_locked else "已核查"
        if killed or (engine.risk_locked and app.following):
            app.events.put(("risk_stop",))
        if listen and notified and not killed:
            self.publish_positions(positions, session)
