"""
main.py
--------
Entry point for CivicAI - AI Powered Smart Citizen & Governance Platform.

Responsibilities:
  - Initialise CustomTkinter appearance/theme.
  - Initialise the SQLite database + seed reference data on first run.
  - Own a single root window and swap full-screen CTkFrame "screens"
    in and out (Splash -> Home -> Login/Register -> role Dashboard).
  - Hold the logged-in session (current user/officer + role).

Run with:
    python main.py
"""

import customtkinter as ctk

import config
from database.db_manager import get_db
from data.seed_data import seed_all
from utils.location_service import request_location_permission
from utils.theme_manager import get_saved_mode, apply_mode

from gui.splash_screen import SplashScreen
from gui.home_screen import HomeScreen
from gui.login_screen import LoginScreen
from gui.registration_screen import RegistrationScreen
from gui.citizen_dashboard import CitizenDashboard
from gui.officer_dashboard import OfficerDashboard
from gui.admin_dashboard import AdminDashboard


class CivicAIApp(ctk.CTk):
    """Root application window - controls which screen is currently shown."""

    def __init__(self):
        super().__init__()
        self.title(f"{config.APP_NAME} - {config.APP_TAGLINE}")
        self.geometry(f"{config.WINDOW_WIDTH}x{config.WINDOW_HEIGHT}")
        self.minsize(1000, 650)

        ctk.set_appearance_mode(config.APPEARANCE_MODE)
        ctk.set_default_color_theme(config.COLOR_THEME)

        # Load and apply the Theme Mode (Light/Dark/System) the user last
        # selected in Admin Dashboard > System Settings, so it's already
        # showing correctly the moment the app reopens. Falls back to the
        # app's original Dark look if nothing was saved yet.
        apply_mode(get_saved_mode())

        # Session state
        self.current_account = None   # User or Officer instance
        self.current_role = None      # config.ROLE_CITIZEN / ROLE_OFFICER / ROLE_ADMIN

        # Ask for location permission once, right when the app starts. The
        # Disaster Alert page is dedicated to Palani (the city never
        # changes) - this permission only controls whether the live
        # weather for Palani auto-refreshes, per utils/location_service.py.
        self.location_permission_granted = request_location_permission(self)

        self.active_frame = None
        self.show_splash()

    # ------------------------------------------------------------------
    # SCREEN SWITCHING HELPERS
    # ------------------------------------------------------------------
    def _switch_to(self, frame_instance):
        if self.active_frame is not None:
            self.active_frame.destroy()
        self.active_frame = frame_instance
        self.active_frame.pack(fill="both", expand=True)

    def show_splash(self):
        self._switch_to(SplashScreen(self, on_finish=self.show_home))

    def show_home(self):
        self._switch_to(HomeScreen(self, on_login=self.show_login, on_register=self.show_registration))

    def show_login(self):
        self._switch_to(LoginScreen(
            self, on_login_success=self._handle_login_success,
            on_go_register=self.show_registration, on_go_home=self.show_home,
        ))

    def show_registration(self):
        self._switch_to(RegistrationScreen(
            self, on_registered=self.show_login, on_go_login=self.show_login, on_go_home=self.show_home,
        ))

    def _handle_login_success(self, account, role):
        self.current_account = account
        self.current_role = role

        if role == config.ROLE_CITIZEN:
            self._switch_to(CitizenDashboard(
                self, user=account, on_logout=self.logout,
                location_permission_granted=self.location_permission_granted,
            ))
        elif role == config.ROLE_OFFICER:
            self._switch_to(OfficerDashboard(self, officer=account, on_logout=self.logout))
        elif role == config.ROLE_ADMIN:
            self._switch_to(AdminDashboard(self, admin_user=account, on_logout=self.logout))
        else:
            self.show_home()

    def logout(self):
        self.current_account = None
        self.current_role = None
        self.show_home()

    def refresh_theme(self):
        """
        Rebuilds whichever screen is currently visible so it immediately
        reflects a Theme Mode change, without touching login state or
        navigation flow. Reuses the exact same constructors/arguments as
        _handle_login_success() / show_home() above.
        """
        prior_admin_nav = None
        if isinstance(self.active_frame, AdminDashboard):
            prior_admin_nav = self.active_frame._active_nav

        prior_citizen_tab = None
        if isinstance(self.active_frame, CitizenDashboard):
            try:
                prior_citizen_tab = self.active_frame.tabview.get()
            except Exception:
                prior_citizen_tab = None

        if self.current_role == config.ROLE_CITIZEN:
            new_dashboard = CitizenDashboard(
                self, user=self.current_account, on_logout=self.logout,
                location_permission_granted=self.location_permission_granted,
            )
            self._switch_to(new_dashboard)
            if prior_citizen_tab:
                try:
                    new_dashboard.tabview.set(prior_citizen_tab)
                except Exception:
                    pass
        elif self.current_role == config.ROLE_OFFICER:
            self._switch_to(OfficerDashboard(self, officer=self.current_account, on_logout=self.logout))
        elif self.current_role == config.ROLE_ADMIN:
            new_dashboard = AdminDashboard(self, admin_user=self.current_account, on_logout=self.logout)
            self._switch_to(new_dashboard)
            if prior_admin_nav:
                new_dashboard._show_page(prior_admin_nav)
        else:
            self.show_home()


def main():
    # Ensure DB + tables exist, and reference data (schemes/alerts/events) is seeded.
    get_db()
    seed_all()

    app = CivicAIApp()
    app.mainloop()


if __name__ == "__main__":
    main()
