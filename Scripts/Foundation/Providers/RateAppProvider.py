from Foundation.Providers.BaseProvider import BaseProvider


class RateAppProvider(BaseProvider):
    s_allowed_methods = [
        "rateApp",
    ]

    @staticmethod
    def _setDevProvider():
        from Foundation.Providers.DummyRatingApp import DummyRatingApp
        DummyRatingApp.setProvider()

    @classmethod
    def rateApp(cls, eligibility):
        if eligibility is True:
            if cls.hasProvider() is False:
                return

        result = cls._call("rateApp", eligibility)
        return result

    @staticmethod
    def _rateAppNotFoundCb():
        Trace.msg_err("Not found module to show RateApp...")
