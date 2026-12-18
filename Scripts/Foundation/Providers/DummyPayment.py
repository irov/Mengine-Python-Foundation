from Foundation.Providers.PaymentProvider import PaymentProvider
from Foundation.Providers.ProductsProvider import ProductsProvider


class DummyPayment(object):
    @staticmethod
    def setProvider():
        PaymentProvider.setProvider("Dummy", dict(
            pay=DummyPayment.pay,
            restorePurchases=DummyPayment.restorePurchases,
            isOwnedInAppProduct=DummyPayment.isOwnedInAppProduct,
        ))

    @staticmethod
    def pay(product_id):
        from Foundation.TaskManager import TaskManager

        if TaskManager.existTaskChain("DummyPaymentProcessing_{}".format(product_id)) is True:
            Trace.log("Provider", 0, "Payment {} already in processing...".format(product_id))
            return True

        prod_params = ProductsProvider.getProductInfo(product_id)

        transaction_id = "dummy:" + Mengine.makeUID(32)
        success = Mengine.rand(100) >= 15    # 85% chance

        with TaskManager.createTaskChain(Name="DummyPaymentProcessing_{}".format(product_id)) as tc:
            tc.addPrint("DUMMY payment processing {!r} 3s... ({})".format(product_id, prod_params))
            tc.addDelay(3000)

            if success is True:
                tc.addPrint("DUMMY payment {!r} OK".format(product_id))
                successful_holder = Holder(False)
                def _filter(rewarded_id, rewarded_transaction_id, successful):
                    if rewarded_id != product_id or rewarded_transaction_id != transaction_id:
                        return False
                    successful_holder.set(successful)
                    return True

                with tc.addParallelTask(2) as (response, request):
                    response.addListener(Notificator.onPayRewardResult, Filter=_filter)
                    request.addNotify(Notificator.onPaySuccess, product_id, transaction_id)
                with tc.addIfTask(successful_holder.get) as (applied, failed):
                    applied.addNotify(Notificator.onPayFinalized, product_id, transaction_id)
                    failed.addNotify(Notificator.onPayFailed, product_id)
            else:
                tc.addNotify(Notificator.onPayFailed, product_id)
            tc.addNotify(Notificator.onPayComplete, product_id)

        return True

    @staticmethod
    def restorePurchases():
        Trace.msg("DUMMY restorePurchases - no actions")
        Notification.notify(Notificator.onRestorePurchasesResult, True)

    @staticmethod
    def isOwnedInAppProduct(product_id):
        Trace.msg("DUMMY isOwnedInAppProduct {!r} - always False".format(product_id))
        return False
