from Foundation.System import System
from Foundation.Systems.SystemMonetization import SystemMonetization
from Foundation.Utils import SimpleLogger
from Foundation.Providers.RateAppProvider import RateAppProvider
from Foundation.Providers.PaymentProvider import PaymentProvider
from Foundation.Providers.ProductsProvider import ProductsProvider
from Foundation.Providers.AchievementsProvider import AchievementsProvider
from Foundation.Providers.ConsentProvider import ConsentProvider
from Foundation.Providers.LeaderboardProvider import LeaderboardProvider
from Foundation.TaskManager import TaskManager

_Log = SimpleLogger("SystemiOSServices", option="ios")

PLUGIN_GAME_CENTER = "iOSGameCenterPlugin"
PLUGIN_STORE_REVIEW = "iOSStoreReviewPlugin"
PLUGIN_IN_APP_PURCHASE = "iOSStoreInAppPurchasePlugin"
PLUGIN_USER_MESSAGING_PLATFORM = "iOSUserMessagingPlatformPlugin"

class SystemiOSServices(System):
    """
        How to connect to the GameCenter:
            1. setGameCenterConnectProvider()
            2. connectToGameCenter()
    """

    b_plugins = {
        PLUGIN_GAME_CENTER: Mengine.isAvailablePlugin(PLUGIN_GAME_CENTER),
        PLUGIN_STORE_REVIEW: Mengine.isAvailablePlugin(PLUGIN_STORE_REVIEW),
        PLUGIN_IN_APP_PURCHASE: Mengine.isAvailablePlugin(PLUGIN_IN_APP_PURCHASE),
        PLUGIN_USER_MESSAGING_PLATFORM: Mengine.isAvailablePlugin(PLUGIN_USER_MESSAGING_PLATFORM)
    }

    _GameCenter_authenticated = False
    _GameCenter_synchronized = False
    _GameCenter_provider_status = False
    _InAppPurchase_provider_status = False

    _products = {}
    EVENT_PRODUCTS_RESPONDED = Event("iOSInAppPurchaseProductsResponded")
    _restore_in_progress = False
    _restore_queue_finished = False
    _restore_failed = False
    _restore_pending_transactions = 0
    _subscription_callbacks = {}
    _processing_transactions = {}

    def _onInitialize(self):
        if self.b_plugins[PLUGIN_IN_APP_PURCHASE] is True:
            self.setInAppPurchaseProvider()

        if self.b_plugins[PLUGIN_STORE_REVIEW] is True:
            RateAppProvider.setProvider("iOS", dict(rateApp=self.rateApp))

        if self.b_plugins[PLUGIN_USER_MESSAGING_PLATFORM] is True:
            ConsentProvider.setProvider("iOS", dict(
                ShowConsentFlow=self.showConsentFlow,
                IsConsentFlow=self.isConsentFlow,
            ))

        if self.b_plugins[PLUGIN_GAME_CENTER] is True:
            SystemiOSServices.setGameCenterConnectProvider()
            SystemiOSServices.connectToGameCenter()

            AchievementsProvider.setProvider("iOS", dict(
                unlockAchievement=self.unlockAchievement,
                setAchievementProgress=self.setAchievementProgress,
            ))

            LeaderboardProvider.setProvider("iOS", dict(
                submitLeaderboardScore=self.submitLeaderboardScore,
                showLeaderboard=self.showLeaderboard,
            ))

        # todo: promocodes handling in onRequestPromoCodeResult

        self.__addDevToDebug()

    def _onFinalize(self):
        self.__remDevToDebug()

        SystemiOSServices._restore_in_progress = False
        SystemiOSServices._restore_queue_finished = False
        SystemiOSServices._restore_failed = False
        SystemiOSServices._restore_pending_transactions = 0
        SystemiOSServices._processing_transactions = {}

        if SystemiOSServices._GameCenter_provider_status is True:
            self.removeGameCenterConnectProvider()
        if SystemiOSServices._InAppPurchase_provider_status is True:
            self.removeInAppPurchaseProvider()

    # --- AppleGameCenter - connection ---------------------------------------------------------------------------------

    @staticmethod
    def setGameCenterConnectProvider():
        _Log("[GameCenter] set provider...", optional=True)
        SystemiOSServices._GameCenter_provider_status = True

    @staticmethod
    def removeGameCenterConnectProvider():
        _Log("[GameCenter] remove provider...", optional=True)
        SystemiOSServices._GameCenter_provider_status = False

    @staticmethod
    def connectToGameCenter():
        status = Mengine.iOSGameCenterConnect({
            "oniOSGameCenterAuthenticate": SystemiOSServices.__cbGameCenterAuthenticate,
            "oniOSGameCenterSynchronize": SystemiOSServices.__cbGameCenterSynchronize
        })  # check is request to GameCenter was sent
        # if True, cb provider will return bool that means player connected or not

        _Log("[GameCenter] CONNECT STATUS: {}".format("wait response" if status else "request sent failed!!"))

        return status

    @staticmethod
    def __cbGameCenterAuthenticate(status, *args):
        """ callback for oniOSGameCenterAuthenticate """
        _Log("[GameCenter] (callback) AUTHENTICATE: {} [{}] args: {}".format("successful" if status else "failed", status, args), force=True)

        SystemiOSServices._GameCenter_authenticated = status

        if status is True:
            Mengine.activateSemaphore("GameCenterAuthenticated", status)

    @staticmethod
    def __cbGameCenterSynchronize(status, *args):
        """ callback for oniOSGameCenterSynchronize """
        _Log("[GameCenter] (callback) SYNCHRONIZE: {} [{}] args: {}".format("successful" if status else "failed", status, args), force=True)

        SystemiOSServices._GameCenter_synchronized = status

    @staticmethod
    def isGameCenterConnected(report=False, on_status=False):
        b_status = SystemiOSServices._GameCenter_authenticated

        if report is True and on_status is b_status:
            _Log("[GameCenter] CONNECT STATUS: {}".format(b_status), err=not b_status)

        return b_status

    # --- AppleGameCenter - interaction --------------------------------------------------------------------------------

    @staticmethod
    def __cbGameCenterAchievementReporter(status, achievement_name, percent_complete, *args):
        _Log("[GameCenter] (callback) ACHIEVEMENTS status: {} [{}] achievement: {!r} percent: {} args: {}".format("success" if status else "failed", status, achievement_name, percent_complete, args))
        return status

    @staticmethod
    def unlockAchievement(achievement_name):
        return SystemiOSServices._sendAchievementToGameCenter(achievement_name, percent_complete=100.0)

    @staticmethod
    def setAchievementProgress(achievement_name, current_step, total_steps):
        if current_step < 1 or total_steps < 1:
            Trace.log("System", 0, "current={}, total={} steps must be 1 or bigger".format(current_step, total_steps))
            return

        if current_step > total_steps:
            Trace.log("System", 0, "current={} must be equal or lower than total={}".format(current_step, total_steps))
            percent = 100.0
        elif current_step == total_steps:
            percent = 100.0
        else:
            percent = round((float(current_step) / float(total_steps)) * 100.0, 1)

        return SystemiOSServices._sendAchievementToGameCenter(achievement_name, percent_complete=percent)

    @staticmethod
    def _sendAchievementToGameCenter(achievement_name, percent_complete):
        _Log("[GameCenter] SEND ACHIEVEMENT {!r} (complete {}%%)...".format(achievement_name, percent_complete), force=True)

        if SystemiOSServices.isGameCenterConnected(report=True) is False:
            Trace.log("System", 0, "Plugin '{}' fail to send achievement - Game Center is not connected!".format(PLUGIN_GAME_CENTER))
            return

        Mengine.iOSGameCenterReportAchievement(achievement_name, percent_complete,
                                                 SystemiOSServices.__cbGameCenterAchievementReporter,
                                                 achievement_name, percent_complete)

    @staticmethod
    def checkGameCenterAchievement(achievement_name):
        if SystemiOSServices.isGameCenterConnected(report=True) is False:
            return False

        b_check = Mengine.iOSGameCenterCheckAchievement(achievement_name)
        _Log("[GameCenter] CHECK ACHIEVEMENT {!r} RESULT: {}".format(achievement_name, b_check), force=True)
        return b_check

    # --- Leaderboard -------------------------------------------------------------------------------------------------

    @staticmethod
    def __cbGameCenterLeaderboardReporter(status, leaderboard_id, score, *args):
        _Log("[GameCenter] (callback) LEADERBOARD status: {} [{}] leaderboard_id: {!r} score: {} args: {}"
             .format("success" if status else "failed", status, leaderboard_id, score, args), force=True)
        return status

    @staticmethod
    def submitLeaderboardScore(leaderboard_id, score):
        _Log("[Leaderboard] submitLeaderboardScore {!r} {}...".format(leaderboard_id, score), force=True)

        if SystemiOSServices.isGameCenterConnected(report=True) is False:
            Trace.log("System", 0, "Plugin '{}' fail to submit leaderboard score - Game Center is not connected!"
                      .format(PLUGIN_GAME_CENTER))
            return False

        status = Mengine.iOSGameCenterReportScore(
            leaderboard_id,
            score,
            SystemiOSServices.__cbGameCenterLeaderboardReporter,
            leaderboard_id,
            score
        )

        if status is False:
            Trace.log("System", 0, "Plugin '{}' fail to submit leaderboard score '{}' ({})"
                      .format(PLUGIN_GAME_CENTER, leaderboard_id, score))

        return status

    @staticmethod
    def showLeaderboard(leaderboard_id):
        _Log("[Leaderboard] showLeaderboard {!r} is not supported by iOSGameCenter plugin".format(leaderboard_id), force=True, err=True)
        return False

    # --- Rate us ------------------------------------------------------------------------------------------------------

    @staticmethod
    def rateApp():
        _Log("[Reviews] rateApp...", force=True)
        Mengine.iOSStoreReviewLaunchTheInAppReview()
        Notification.notify(Notificator.onAppRated)

    # --- Consent ------------------------------------------------------------------------------------------------------

    @staticmethod
    def showConsentFlow():
        Mengine.iOSUserMessagingPlatformShowConsentFlow()

        return True

    @staticmethod
    def isConsentFlow():
        return Mengine.iOSUserMessagingPlatformIsConsentFlowUserGeographyGDPR()

    # --- In-App Purchases ---------------------------------------------------------------------------------------------

    @staticmethod
    def canUserMakePurchases():
        """ returns True if user could do purchases (not a child) or False, if not """
        status = Mengine.iOSStoreInAppPurchaseCanMakePayments()
        _Log("[InAppPurchase] Can user make purchases? {}".format(status), optional=True)
        return status

    @staticmethod
    def setInAppPurchaseProvider():
        """ setup payment callbacks """
        _Log("[InAppPurchase] set provider...", optional=True)
        payment_callbacks = {
            "onPaymentQueueUpdatedTransactionPurchasing": SystemiOSServices._cbPaymentPurchasing,
            "onPaymentQueueUpdatedTransactionPurchased": SystemiOSServices._cbPaymentPurchased,
            "onPaymentQueueUpdatedTransactionFailed": SystemiOSServices._cbPaymentFailed,
            "onPaymentQueueUpdatedTransactionRestored": SystemiOSServices._cbPaymentRestored,
            "onPaymentQueueUpdatedTransactionDeferred": SystemiOSServices._cbPaymentDeferred,
            "onPaymentQueueRestoreCompletedTransactionsFinished": SystemiOSServices._cbRestoreFinished,
            "onPaymentQueueRestoreCompletedTransactionsFailed": SystemiOSServices._cbRestoreFailed,
            "onSubscriptionStatus": SystemiOSServices._cbSubscriptionStatus,
            "onProductEntitlementChanged": SystemiOSServices._cbProductEntitlementChanged,
        }
        Mengine.iOSStoreInAppPurchaseSetPaymentTransactionProvider(payment_callbacks)

        payment_provider = dict(
            pay=SystemiOSServices.pay,
            restorePurchases=SystemiOSServices.restorePurchases,
            isOwnedInAppProduct=SystemiOSServices.isOwnedInAppProduct,
            querySubscriptionStatus=SystemiOSServices.querySubscriptionStatus,
            openSubscriptionManagement=SystemiOSServices.openSubscriptionManagement,
        )
        PaymentProvider.setProvider("iOS", payment_provider)

        _Log("[InAppPurchase] AppleStoreInAppPurchase is ready", optional=True)
        consumableIds, nonconsumableIds = ProductsProvider.getQueryProductIds()
        SystemiOSServices.requestProducts(consumableIds, nonconsumableIds)

        SystemiOSServices._InAppPurchase_provider_status = True

    @staticmethod
    def removeInAppPurchaseProvider():
        """ finish InAppPurchase callbacks provider """
        _Log("[InAppPurchase] remove provider...", optional=True)
        Mengine.iOSStoreInAppPurchaseRemovePaymentTransactionProvider()
        SystemiOSServices._subscription_callbacks = {}
        SystemiOSServices._InAppPurchase_provider_status = False

    @staticmethod
    def requestProducts(consumableIds, nonconsumableIds):
        _Log("[InAppPurchase] request product details for consumable: {} nonconsumable: {}".format(consumableIds, nonconsumableIds), optional=True)
        Mengine.iOSStoreInAppPurchaseRequestProducts(consumableIds, nonconsumableIds, {
            "onProductResponse": SystemiOSServices._cbProductResponse,
            "onProductFinish": SystemiOSServices._cbProductFinish,
            "onProductFail": SystemiOSServices._cbProductFail,
        })

    @staticmethod
    def restorePurchases():
        """ returns list of purchased products via cb _cbPaymentRestored """
        if SystemiOSServices._restore_in_progress is True:
            _Log("[InAppPurchase] restore purchases already in progress", optional=True)

            return False

        _Log("[InAppPurchase] restore purchases...", optional=True)
        SystemiOSServices._restore_in_progress = True
        SystemiOSServices._restore_queue_finished = False
        SystemiOSServices._restore_failed = False
        SystemiOSServices._restore_pending_transactions = 0
        Mengine.iOSStoreInAppPurchaseRestoreCompletedTransactions()

        return True

    @staticmethod
    def isOwnedInAppProduct(product_id):
        """
            Check if product with `product_id` is owned by user.
            Returns True if product is owned, False if not.
        """
        _Log("[InAppPurchase] isOwnedInAppProduct {!r}...".format(product_id), optional=True)
        return Mengine.iOSStoreInAppPurchaseIsOwnedProduct(product_id)

    @staticmethod
    def querySubscriptionStatus(product_id, callback):
        callbacks = SystemiOSServices._subscription_callbacks.setdefault(product_id, [])
        callbacks.append(callback)
        if len(callbacks) == 1:
            Mengine.iOSStoreInAppPurchaseQuerySubscriptionStatus(product_id)
        return True

    @staticmethod
    def _cbSubscriptionStatus(product_id, status):
        callbacks = SystemiOSServices._subscription_callbacks.pop(product_id, [])
        for callback in callbacks:
            callback(status)

    @staticmethod
    def _cbProductEntitlementChanged(product_id, owned):
        Notification.notify(Notificator.onProductEntitlementChanged, product_id, owned)

    @staticmethod
    def openSubscriptionManagement(product_id):
        opened = Mengine.openUrlInDefaultBrowser("https://apps.apple.com/account/subscriptions")
        return opened

    @staticmethod
    def pay(product_id):
        _Log("[InAppPurchase] pay {!r}...".format(product_id), optional=True)

        if SystemiOSServices.canUserMakePurchases() is False:
            Notification.notify(Notificator.onPayFailed, product_id)
            Notification.notify(Notificator.onPayComplete, product_id)
            Trace.log("System", 0, "This user can't use payment (product_id={})".format(product_id))
            return

        product = SystemiOSServices._products.get(product_id)
        if product is None:
            Notification.notify(Notificator.onPayFailed, product_id)
            Notification.notify(Notificator.onPayComplete, product_id)
            Trace.log("System", 0, "Product with id {} not found in responded products {}!!!".format(product_id, list(SystemiOSServices._products.iterkeys())))
            return

        account_token = SystemMonetization.getPurchaseAccountToken(product_id)
        if account_token:
            initiated = Mengine.iOSStoreInAppPurchasePurchaseProductForAccount(product, account_token)
        else:
            initiated = Mengine.iOSStoreInAppPurchasePurchaseProduct(product)
        if initiated is False:
            Notification.notify(Notificator.onPayFailed, product_id)
            Notification.notify(Notificator.onPayComplete, product_id)

    # callbacks

    @staticmethod
    def _cbProductResponse(request, products):
        """Publish store prices and retain native products for purchase requests."""

        if len(products) == 0:
            _Log("[InAppPurchase] (callback) Product Response Empty", err=True, force=True)
            return

        _Log("[InAppPurchase] (CALLBACK) Product Response: {}".format([p.getProductIdentifier() for p in products]))

        game_products = {}

        for product in products:
            product_id = product.getProductIdentifier()
            price = product.getProductPrice()
            formatted_price = product.getProductPriceFormatted()
            subscription_period = product.getProductSubscriptionPeriod()
            description = product.getProductDescription()
            title = product.getProductTitle()

            params = {
                "price": price,
                "formatted_price": formatted_price,
                "subscription_period": subscription_period,
                "descr": description,
                "name": title
            }
            game_products[product_id] = params

            SystemiOSServices._products[product_id] = product

        currency = products[0].getProductCurrencyCode()
        Notification.notify(Notificator.onProductsUpdate, game_products, currency)

    @staticmethod
    def _cbProductFinish(request):
        """ (CALLBACK) Product Response Finish"""
        _Log("[InAppPurchase] (callback) Product Response Finish")
        SystemiOSServices.EVENT_PRODUCTS_RESPONDED(True)

    @staticmethod
    def _cbProductFail(request):
        """ (CALLBACK) Product Response Fail"""
        _Log("[InAppPurchase] (callback) Product Response Fail", err=True)
        SystemiOSServices.EVENT_PRODUCTS_RESPONDED(False)

    @staticmethod
    def _cbPaymentPurchasing(transaction):
        """ (CALLBACK onPaymentQueueUpdatedTransactionPurchasing) start purchase process """
        product_id = transaction.getProductIdentifier()
        _Log("[InAppPurchase] (callback) Payment Purchasing start {}".format(product_id))

    @staticmethod
    def _cbPaymentPurchased(transaction):
        """ (CALLBACK onPaymentQueueUpdatedTransactionPurchased) payment complete """
        product_id = transaction.getProductIdentifier()
        transaction_id = transaction.getTransactionIdentifier()

        if transaction_id is None:
            message = "StoreKit returned purchase without transaction identifier for {!r}".format(product_id)
            raise RuntimeError(message)

        _Log("[InAppPurchase] (callback) Payment Purchased (success) {}".format(product_id))

        if SystemiOSServices._beginTransaction(transaction_id, transaction) is False:
            return

        account_token = transaction.getAccountToken()
        SystemiOSServices._finishPaymentTransaction(product_id, transaction_id, account_token)

    @staticmethod
    def _cbPaymentFailed(transaction):
        """ (CALLBACK onPaymentQueueUpdatedTransactionFailed) payment failed """
        product_id = transaction.getProductIdentifier()
        _Log("[InAppPurchase] (callback) Payment purchase Failed {}".format(product_id))

        if transaction.isCancelled() is True:
            Notification.notify(Notificator.onPayCancelled, product_id)
        # Keep legacy payment listeners informed; newer clients retain the
        # more specific cancellation result before the completion event.
        Notification.notify(Notificator.onPayFailed, product_id)
        Notification.notify(Notificator.onPayComplete, product_id)
        transaction.finish()

    @staticmethod
    def _cbPaymentRestored(transaction):
        """ (CALLBACK onPaymentQueueUpdatedTransactionRestored) purchased product """
        product_id = transaction.getProductIdentifier()
        transaction_id = transaction.getTransactionIdentifier()

        if transaction_id is None:
            message = "StoreKit returned restore without transaction identifier for {!r}".format(product_id)
            raise RuntimeError(message)

        _Log("[InAppPurchase] (callback) Product Restored {}".format(product_id))

        if SystemiOSServices._beginTransaction(transaction_id, transaction) is False:
            return

        if SystemiOSServices._restore_in_progress is True:
            SystemiOSServices._restore_pending_transactions += 1

        SystemiOSServices._finishProductRestoreTransaction(product_id, transaction_id)

    @staticmethod
    def _cbRestoreFinished():
        _Log("[InAppPurchase] (callback) Restore transactions queue finished")
        SystemiOSServices._restore_queue_finished = True
        SystemiOSServices._tryCompleteRestore()

    @staticmethod
    def _cbRestoreFailed():
        _Log("[InAppPurchase] (callback) Restore transactions queue failed", err=True, force=True)
        SystemiOSServices._restore_failed = True
        SystemiOSServices._restore_queue_finished = True
        SystemiOSServices._tryCompleteRestore()

    @staticmethod
    def _tryCompleteRestore():
        if SystemiOSServices._restore_in_progress is False:
            return
        if SystemiOSServices._restore_queue_finished is False:
            return
        if SystemiOSServices._restore_pending_transactions != 0:
            return

        successful = SystemiOSServices._restore_failed is False
        SystemiOSServices._restore_in_progress = False
        Notification.notify(Notificator.onRestorePurchasesResult, successful)

    @staticmethod
    def _completeRestoreTransaction(successful):
        if SystemiOSServices._restore_in_progress is False:
            return

        if successful is False:
            SystemiOSServices._restore_failed = True

        SystemiOSServices._restore_pending_transactions -= 1
        SystemiOSServices._tryCompleteRestore()

    @staticmethod
    def _beginTransaction(transaction_id, transaction):
        transactions = SystemiOSServices._processing_transactions.get(transaction_id)

        if transactions is not None:
            transactions.append(transaction)

            return False

        SystemiOSServices._processing_transactions[transaction_id] = [transaction]

        return True

    @staticmethod
    def _finishTransactions(transaction_id):
        transactions = SystemiOSServices._processing_transactions.pop(transaction_id, [])

        for transaction in transactions:
            transaction.finish()
            product_id = transaction.getProductIdentifier()
            Notification.notify(Notificator.onPayFinalized, product_id, transaction_id)

    @staticmethod
    def _releaseTransactions(transaction_id):
        SystemiOSServices._processing_transactions.pop(transaction_id, None)

    @staticmethod
    def _cbPaymentDeferred(transaction):
        """ (CALLBACK onPaymentQueueUpdatedTransactionDeferred) something went wrong during purchase """
        product_id = transaction.getProductIdentifier()
        _Log("[InAppPurchase] (callback) Payment Deferred {}".format(product_id))
        Notification.notify(Notificator.onPayPending, product_id)
        Notification.notify(Notificator.onPayComplete, product_id)

    @staticmethod
    def _finishPaymentTransaction(product_id, transaction_id, account_token):
        successful_holder = Holder(False)

        def _filter(rewarded_product_id, rewarded_transaction_id, successful):
            if rewarded_product_id != product_id:
                return False

            if rewarded_transaction_id != transaction_id:
                return False

            successful_holder.set(successful)

            return True

        def _complete():
            if successful_holder.get() is False:
                SystemiOSServices._releaseTransactions(transaction_id)
                Notification.notify(Notificator.onPayFailed, product_id)
                Notification.notify(Notificator.onPayComplete, product_id)

                return

            SystemiOSServices._finishTransactions(transaction_id)
            Notification.notify(Notificator.onPayComplete, product_id)

        with TaskManager.createTaskChain(Global=True) as tc:
            with tc.addParallelTask(2) as (reward, complete):
                reward.addListener(Notificator.onPayRewardResult, Filter=_filter)
                complete.addFunction(SystemMonetization.deliverStorePurchase, product_id, transaction_id, account_token)

            tc.addFunction(_complete)

    @staticmethod
    def _finishProductRestoreTransaction(product_id, transaction_id):
        successful_holder = Holder(False)

        def _filter(rewarded_product_id, rewarded_transaction_id, successful):
            if rewarded_product_id != product_id:
                return False

            if rewarded_transaction_id != transaction_id:
                return False

            successful_holder.set(successful)

            return True

        def _complete():
            successful = successful_holder.get()

            if successful is True:
                SystemiOSServices._finishTransactions(transaction_id)
            else:
                SystemiOSServices._releaseTransactions(transaction_id)

            SystemiOSServices._completeRestoreTransaction(successful)

        with TaskManager.createTaskChain(Global=True) as tc:
            with tc.addParallelTask(2) as (response, request):
                response.addListener(Notificator.onPayRewardResult, Filter=_filter)
                request.addNotify(Notificator.onProductAlreadyOwned, product_id, transaction_id)

            tc.addFunction(_complete)

    # --- DevToDebug ---------------------------------------------------------------------------------------------------

    def __addDevToDebug(self):
        if Mengine.isAvailablePlugin("DevToDebug") is False:
            return
        if Mengine.hasDevToDebugTab("iOSServices"):
            return
        if any([self.b_plugins[PLUGIN_GAME_CENTER], self.b_plugins[PLUGIN_STORE_REVIEW], self.b_plugins[PLUGIN_IN_APP_PURCHASE]]) is False:
            return

        tab = Mengine.addDevToDebugTab("iOSServices")
        widgets = []

        # achievements
        if self.b_plugins[PLUGIN_GAME_CENTER] is True:
            def _send_achievement(text):
                """ input text allow 2 words separated by space:
                        first word - achievement_id
                        second optional word - is percentage digits from 0 to 100 """
                params = text.split(" ")
                achievement_name = params[0]
                percent_complete = int(params[1]) if len(params) > 1 else 100
                self._sendAchievementToGameCenter(achievement_name, percent_complete)

            w_achievement = Mengine.createDevToDebugWidgetCommandLine("send_achievement")
            w_achievement.setTitle("Send achievement to GameCenter")
            w_achievement.setPlaceholder("syntax: <achievement_id> [0-100]")
            w_achievement.setCommandEvent(_send_achievement)
            widgets.append(w_achievement)

        # purchases
        if self.b_plugins[PLUGIN_IN_APP_PURCHASE] is True:
            w_restore = Mengine.createDevToDebugWidgetButton("restore_purchases")
            w_restore.setTitle("Restore Purchases")
            w_restore.setClickEvent(self.restorePurchases)
            widgets.append(w_restore)

            w_buy = Mengine.createDevToDebugWidgetCommandLine("buy")
            w_buy.setTitle("Buy product")
            w_buy.setPlaceholder("syntax: <prod_id>")
            w_buy.setCommandEvent(self.pay)
            widgets.append(w_buy)

        # rateApp
        if self.b_plugins[PLUGIN_STORE_REVIEW] is True:
            w_rate = Mengine.createDevToDebugWidgetButton("rate_app")
            w_rate.setTitle("Show Rate App window")
            w_rate.setClickEvent(self.rateApp)
            widgets.append(w_rate)

        for widget in widgets:
            tab.addWidget(widget)

    def __remDevToDebug(self):
        if Mengine.isAvailablePlugin("DevToDebug") is False:
            return

        if Mengine.hasDevToDebugTab("iOSServices"):
            Mengine.removeDevToDebugTab("iOSServices")
