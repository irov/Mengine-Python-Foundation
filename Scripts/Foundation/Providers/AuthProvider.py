from Foundation.Providers.BaseProvider import BaseProvider


class AuthProvider(BaseProvider):
    s_allowed_methods = [
        "login",
        "logout",
        "isLoggedIn",
        "switchAccount",
    ]

    @staticmethod
    def _setDevProvider():
        from Foundation.Providers.DummyAuth import DummyAuth
        DummyAuth.setProvider()

    @staticmethod
    def login():
        return AuthProvider._call("login")

    @staticmethod
    def logout():
        return AuthProvider._call("logout")

    @staticmethod
    def isLoggedIn():
        return bool(AuthProvider._call("isLoggedIn"))

    @staticmethod
    def switchAccount():
        return AuthProvider._call("switchAccount")
