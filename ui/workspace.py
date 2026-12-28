"""Own the mutually exclusive public and account pages of the Binance workspace."""
import time

from core.workspace import Observation, Workspace, order_summary
from ui.copy_status import CopyStatusPage, Status
from ui.paper_background import PaperBackground


class WorkspaceController:
    def __init__(self, app):
        self.app = app
        self.tabs = app.pnl_tabs
        self.paper = self.tabs.indexOf(app.paper_host)
        self.background = PaperBackground(app, self.open_paper)
        self.status_page = CopyStatusPage(self.read_status, self.navigate)
        self.account = self.tabs.addTab(self.status_page, "跟单状态")

    def policy(self):
        return Workspace(self.app.mode_box.currentData(), self.app.following)

    def sync(self):
        app, policy = self.app, self.policy()
        self.background.set_embedded(policy.paper)
        app.paper_btn.setVisible(policy.paper)
        app.paper_btn.setEnabled(policy.paper)
        for index, shown in ((self.paper, policy.paper), (self.account, policy.account)):
            if not shown and self.tabs.currentIndex() == index:
                self.tabs.setCurrentIndex(0)
            self.tabs.setTabVisible(index, shown)
            self.tabs.setTabEnabled(index, shown)
            app.views[index].setVisible(shown)
            app.views[index].setEnabled(shown)
        self.status_page.refresh()

    def guard_route(self, index):
        # QTabWidget allows programmatic selection of a hidden tab.
        mode = self.policy()
        if (index == self.paper and not mode.paper) or (index == self.account and not mode.account):
            self.tabs.setCurrentIndex(0)

    def open_paper(self):
        if self.policy().paper:
            self.app._binance_tab(0)
            self.tabs.setCurrentIndex(self.paper)

    def navigate(self, dest):
        if not self.policy().account:
            return
        self.app._binance_tab({"positions": 0, "risk": 5, "log": 4}[dest])
        if dest == "positions":
            self.tabs.setCurrentIndex(2)

    def read_status(self):
        app, policy = self.app, self.policy()
        if not policy.account or not hasattr(app, "engine"):
            return None
        cfg = app.runtime.config
        current = (cfg.get("mode") == policy.mode and "portfolio_id" in cfg
                   and cfg.get("portfolio_id") == app.cfg.get("portfolio_id"))
        observation = Observation(
            bound=app._account_matches(),
            matches=current and app._snapshot_matches(cfg),
            failed=current and app._sync_failed,
            captured=app._snapshot_time,
            now=time.monotonic(),
            max_age=app._freshness_limit(),
        )
        return Status(policy.mode, app.running.is_set(), policy.following,
                      observation, order_summary(app.engine, observation))
