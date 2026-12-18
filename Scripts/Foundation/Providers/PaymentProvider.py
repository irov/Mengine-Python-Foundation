from Foundation.Providers.BaseProvider import BaseProvider


class PaymentProvider(BaseProvider):
    s_allowed_methods = [
        "pay",
        "restorePurchases",
        "isOwnedInAppProduct",
        "querySubscriptionStatus",
        "openSubscriptionManagement",
    ]

    @classmethod
    def getTaskSourceInjections(cls):
        return (
            ("addPaymentProviderPay", "TaskFunction", dict(Fn=cls.pay)),
            ("addPaymentProviderRestorePurchases", "TaskFunction", dict(Fn=cls.restorePurchases)),
        )

    @staticmethod
    def _setDevProvider():
        from Foundation.Providers.DummyPayment import DummyPayment
        DummyPayment.setProvider()

    @staticmethod
    def pay(product_id):
        """ starts payment process,
             - onPaySuccess prod_id: all ok
             - onPayFailed prod_id: error """
        return PaymentProvider._call("pay", product_id)

    @staticmethod
    def restorePurchases():
        """ check player previous non-consumable purchases and call onPaySuccess for each of them
            when restore completed - sends onRestorePurchasesResult(successful)
        """
        return PaymentProvider._call("restorePurchases")

    @staticmethod
    def isOwnedInAppProduct(product_id):
        """ check if product is owned by user """
        return bool(PaymentProvider._call("isOwnedInAppProduct", product_id))

    @staticmethod
    def querySubscriptionStatus(product_id, callback):
        """Return True when the provider accepts responsibility for the callback."""
        return PaymentProvider._call("querySubscriptionStatus", product_id, callback)

    @staticmethod
    def openSubscriptionManagement(product_id):
        return bool(PaymentProvider._call("openSubscriptionManagement", product_id))
