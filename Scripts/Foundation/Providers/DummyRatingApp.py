from Foundation.Providers.RateAppProvider import RateAppProvider


class DummyRatingApp(object):

    @staticmethod
    def setProvider():
        RateAppProvider.setProvider("Dummy", dict(
            rateApp=DummyRatingApp.rateApp,
        ))

    @staticmethod
    def rateApp(eligibility):
        if eligibility is True:
            return

        Trace.msg_err("Sent onAppRated for developer, but module for RateApp not found")
        Notification.notify(Notificator.onAppRated)
