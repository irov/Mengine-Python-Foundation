from Foundation.System import System
from Foundation.Systems.SystemMonetization import SystemMonetization
from Foundation.Utils import SimpleLogger
from Foundation.Providers.RateAppProvider import RateAppProvider
from Foundation.Providers.PaymentProvider import PaymentProvider
from Foundation.Providers.ProductsProvider import ProductsProvider
from Foundation.Providers.AchievementsProvider import AchievementsProvider
from Foundation.Providers.CloudSaveProvider import CloudSaveProvider
from Foundation.Providers.ConsentProvider import ConsentProvider
from Foundation.Providers.LeaderboardProvider import LeaderboardProvider

_Log = SimpleLogger("SystemiOSServices", option="ios")

PLUGIN_GAME_CENTER = "iOSGameCenterPlugin"
PLUGIN_STORE_REVIEW = "iOSStoreReviewPlugin"
PLUGIN_STORE_KIT = "iOSStoreKitPlugin"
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
        PLUGIN_STORE_KIT: Mengine.isAvailablePlugin(PLUGIN_STORE_KIT),
        PLUGIN_USER_MESSAGING_PLATFORM: Mengine.isAvailablePlugin(PLUGIN_USER_MESSAGING_PLATFORM)
    }

    _GameCenter_authenticated = False
    _GameCenter_synchronized = False
    _GameCenter_provider_status = False
    _CloudSave_provider_status = False
    _StoreKit_provider_status = False

    EVENT_PRODUCTS_RESPONDED = Event("iOSInAppPurchaseProductsResponded")
    _restore_account_id = None
    _restore_pending_transactions = None
    _restore_claimed_transactions = set()
    _restore_failed = False
    _subscription_callbacks = {}
    _processing_transactions = {}

    def _onInitialize(self):
        if self.b_plugins[PLUGIN_STORE_KIT] is True:
            self.addObserver(Notificator.onPayRewardResult, self._cbPayRewardResult)
            self.addObserver(Notificator.onUnselectAccount, self._cbRestoreAccountUnselect)
            self.setStoreKitProvider()

        if self.b_plugins[PLUGIN_STORE_REVIEW] is True:
            RateAppProvider.setProvider("iOS", dict(
                rateApp=self.rateApp,
                requestReviewIfEligible=self.requestReviewIfEligible,
            ))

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

            self.setCloudSaveProvider()

        # todo: promocodes handling in onRequestPromoCodeResult

        self.__addDevToDebug()

    def _onFinalize(self):
        self.__remDevToDebug()

        if self._CloudSave_provider_status is True:
            self.removeCloudSaveProvider()
        if SystemiOSServices._GameCenter_provider_status is True:
            self.removeGameCenterConnectProvider()
        if SystemiOSServices._StoreKit_provider_status is True:
            self.removeStoreKitProvider()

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

    # --- Saved games -------------------------------------------------------------------------------------------------

    def setCloudSaveProvider(self):
        methods = dict(
            read=SystemiOSServices.readSavedGame,
            write=SystemiOSServices.writeSavedGame,
            delete=SystemiOSServices.deleteSavedGame,
        )
        self._CloudSave_provider_status = CloudSaveProvider.setProvider("GameCenter", methods)

    def removeCloudSaveProvider(self):
        CloudSaveProvider.removeProvider()
        self._CloudSave_provider_status = False

    @staticmethod
    def readSavedGame(slot, request_id, owner, interactive):
        Mengine.iOSGameCenterReadSavedGame(slot, request_id, owner, interactive, SystemiOSServices.__cbSavedGame)

    @staticmethod
    def writeSavedGame(slot, request_id, owner, fingerprint, payload):
        Mengine.iOSGameCenterWriteSavedGame(slot, request_id, owner, fingerprint, payload, SystemiOSServices.__cbSavedGame)

    @staticmethod
    def deleteSavedGame(slot, request_id, owner):
        Mengine.iOSGameCenterDeleteSavedGame(slot, request_id, owner, SystemiOSServices.__cbSavedGame)

    @staticmethod
    def __cbSavedGame(request_id, status, owner, fingerprint, saves):
        _Log("[Saved game cb] request {} status {}".format(request_id, status))
        Notification.notify(Notificator.onCloudSaveResult, request_id, status, owner, fingerprint, saves)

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
    def requestReviewIfEligible():
        Mengine.iOSStoreReviewRequestIfEligible()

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
        status = Mengine.iOSStoreKitCanMakePayments()
        _Log("[StoreKit] Can user make purchases? {}".format(status), optional=True)
        return status

    @staticmethod
    def setStoreKitProvider():
        """ setup StoreKit callbacks """
        _Log("[StoreKit] set provider...", optional=True)
        callbacks = {
            "oniOSStoreKitProductsResponse": SystemiOSServices._cbProductsResponse,
            "oniOSStoreKitProductsFailed": SystemiOSServices._cbProductsFailed,
            "oniOSStoreKitTransaction": SystemiOSServices._cbTransaction,
            "oniOSStoreKitTransactionFinished": SystemiOSServices._cbTransactionFinished,
            "oniOSStoreKitRestoreResult": SystemiOSServices._cbRestoreResult,
            "oniOSStoreKitPurchaseCancelled": SystemiOSServices._cbPurchaseCancelled,
            "oniOSStoreKitPurchasePending": SystemiOSServices._cbPurchasePending,
            "oniOSStoreKitPurchaseFailed": SystemiOSServices._cbPurchaseFailed,
            "oniOSStoreKitEntitlementChanged": SystemiOSServices._cbEntitlementChanged,
            "oniOSStoreKitSubscriptionStatus": SystemiOSServices._cbSubscriptionStatus,
        }
        Mengine.iOSStoreKitSetProvider(callbacks)

        payment_provider = dict(
            pay=SystemiOSServices.pay,
            restorePurchases=SystemiOSServices.restorePurchases,
            isOwnedInAppProduct=SystemiOSServices.isOwnedInAppProduct,
            querySubscriptionStatus=SystemiOSServices.querySubscriptionStatus,
            openSubscriptionManagement=SystemiOSServices.openSubscriptionManagement,
        )
        PaymentProvider.setProvider("iOS", payment_provider)

        _Log("[StoreKit] provider is ready", optional=True)
        consumable_ids, non_consumable_ids = ProductsProvider.getQueryProductIds()
        SystemiOSServices.requestProducts(consumable_ids, non_consumable_ids)

        SystemiOSServices._StoreKit_provider_status = True

    @staticmethod
    def removeStoreKitProvider():
        _Log("[StoreKit] remove provider...", optional=True)
        Mengine.iOSStoreKitRemoveProvider()

        if PaymentProvider.getName() == "iOS":
            PaymentProvider.removeProvider()

        SystemiOSServices._restore_account_id = None
        SystemiOSServices._restore_pending_transactions = None
        SystemiOSServices._restore_claimed_transactions.clear()
        SystemiOSServices._restore_failed = False
        SystemiOSServices._processing_transactions.clear()
        SystemiOSServices._subscription_callbacks.clear()
        SystemiOSServices._StoreKit_provider_status = False

    @staticmethod
    def requestProducts(consumable_ids, non_consumable_ids):
        _Log("[StoreKit] request products: {} {}".format(consumable_ids, non_consumable_ids), optional=True)
        Mengine.iOSStoreKitRequestProducts(consumable_ids, non_consumable_ids)

    @staticmethod
    def _getRestoreAccountId():
        if Mengine.hasCurrentAccount() is False or Mengine.isCurrentDefaultAccount() is True:
            return None

        return Mengine.getCurrentAccountName()

    @staticmethod
    def restorePurchases():
        if SystemiOSServices._restore_account_id is not None:
            _Log("[StoreKit] restore purchases already in progress", optional=True)
            return False

        account_id = SystemiOSServices._getRestoreAccountId()
        if account_id is None:
            Notification.notify(Notificator.onRestorePurchasesResult, False)
            return False

        _Log("[StoreKit] restore purchases...", optional=True)
        SystemiOSServices._restore_account_id = account_id
        Mengine.iOSStoreKitRestorePurchases()
        return True

    @staticmethod
    def isOwnedInAppProduct(product_id):
        """
            Check if product with `product_id` is owned by user.
            Returns True if product is owned, False if not.
        """
        _Log("[StoreKit] isOwnedInAppProduct {!r}...".format(product_id), optional=True)
        return Mengine.iOSStoreKitIsOwnedProduct(product_id)

    @staticmethod
    def querySubscriptionStatus(product_id, callback):
        callbacks = SystemiOSServices._subscription_callbacks.setdefault(product_id, [])
        callbacks.append(callback)
        if len(callbacks) == 1:
            Mengine.iOSStoreKitQuerySubscriptionStatus(product_id)
        return True

    @staticmethod
    def _cbSubscriptionStatus(product_id, status):
        callbacks = SystemiOSServices._subscription_callbacks.pop(product_id, [])
        for callback in callbacks:
            callback(status)

    @staticmethod
    def _cbEntitlementChanged(product_id, owned):
        Notification.notify(Notificator.onProductEntitlementChanged, product_id, owned)

    @staticmethod
    def openSubscriptionManagement(product_id):
        opened = Mengine.iOSStoreKitShowManageSubscriptions()
        return opened

    @staticmethod
    def pay(product_id):
        _Log("[StoreKit] pay {!r}...".format(product_id), optional=True)

        if SystemiOSServices.canUserMakePurchases() is False:
            Notification.notify(Notificator.onPayFailed, product_id)
            Notification.notify(Notificator.onPayComplete, product_id)
            Trace.log("System", 0, "This user can't use payment (product_id={})".format(product_id))
            return

        account_token = SystemMonetization.getPurchaseAccountToken(product_id)
        initiated = Mengine.iOSStoreKitPurchase(product_id, account_token)
        if initiated is False:
            Notification.notify(Notificator.onPayFailed, product_id)
            Notification.notify(Notificator.onPayComplete, product_id)

    # callbacks

    @staticmethod
    def _cbProductsResponse(products):
        """Publish store prices; StoreKit keeps the native products for purchase requests."""

        if len(products) == 0:
            _Log("[StoreKit] (callback) Products Response Empty", err=True, force=True)
            SystemiOSServices.EVENT_PRODUCTS_RESPONDED(True)
            return

        _Log("[StoreKit] (callback) Products Response: {}".format([product["productId"] for product in products]))

        game_products = {}

        for product in products:
            product_id = product["productId"]

            params = {
                "price": product["price"],
                "formatted_price": product["priceFormatted"],
                "subscription_period": product.get("subscriptionPeriod"),
                "descr": product["description"],
                "name": product["title"]
            }
            game_products[product_id] = params

        currency = products[0]["currencyCode"]
        Notification.notify(Notificator.onProductsUpdate, game_products, currency)

        SystemiOSServices.EVENT_PRODUCTS_RESPONDED(True)

    @staticmethod
    def _cbProductsFailed():
        _Log("[StoreKit] (callback) Products Request Failed", err=True)
        SystemiOSServices.EVENT_PRODUCTS_RESPONDED(False)

    @staticmethod
    def _cbTransaction(transaction):
        product_id = transaction["productId"]
        transaction_id = transaction["transactionId"]
        processing = SystemiOSServices._processing_transactions
        if transaction_id in processing:
            return

        restoring = SystemiOSServices._restore_pending_transactions
        if restoring is not None and transaction_id in restoring:
            SystemiOSServices._restore_claimed_transactions.add(transaction_id)
            return

        _Log("[StoreKit] transaction {} product {}".format(transaction_id, product_id))
        processing[transaction_id] = product_id
        SystemMonetization.deliverStorePurchase(product_id, transaction_id, transaction.get("accountToken"))

    @staticmethod
    def _cbTransactionFinished(product_id, transaction_id):
        Notification.notify(Notificator.onPayFinalized, product_id, transaction_id)

    @staticmethod
    def _cbRestoreResult(transactions, successful):
        account_id = SystemiOSServices._restore_account_id
        if account_id is None or SystemiOSServices._restore_pending_transactions is not None:
            return

        if SystemiOSServices._getRestoreAccountId() != account_id:
            SystemiOSServices._completeRestore(False)
            return

        restoring = {}
        for transaction in transactions:
            transaction_id = transaction["transactionId"]
            product_id = transaction["productId"]
            purchase_account_id = SystemMonetization.getPendingPurchaseAccount(product_id, transaction_id)
            if purchase_account_id is not None and purchase_account_id != account_id:
                _Log("[StoreKit] product {!r} is awaiting delivery in another profile".format(product_id))
                successful = False
                continue

            restoring[transaction_id] = product_id

        if not restoring:
            SystemiOSServices._completeRestore(successful)
            return

        SystemiOSServices._restore_failed = successful is False
        SystemiOSServices._restore_pending_transactions = restoring

        for transaction_id, product_id in restoring.items():
            if SystemiOSServices._restore_pending_transactions is not restoring:
                return
            if transaction_id not in restoring or transaction_id in SystemiOSServices._processing_transactions:
                continue

            Notification.notify(Notificator.onProductAlreadyOwned, product_id, transaction_id)

    @staticmethod
    def _cbRestoreAccountUnselect(account_id):
        if account_id != SystemiOSServices._restore_account_id:
            return False

        restoring = SystemiOSServices._restore_pending_transactions
        if restoring is None:
            return False

        SystemMonetization.cancelPendingRestorePurchases(account_id, restoring)

        for transaction_id in SystemiOSServices._restore_claimed_transactions:
            Mengine.iOSStoreKitCompleteTransactionDelivery(transaction_id, False)

        SystemiOSServices._completeRestore(False)
        return False

    @staticmethod
    def _completeRestore(successful):
        SystemiOSServices._restore_account_id = None
        SystemiOSServices._restore_pending_transactions = None
        SystemiOSServices._restore_claimed_transactions.clear()
        SystemiOSServices._restore_failed = False
        Notification.notify(Notificator.onRestorePurchasesResult, successful)

    @staticmethod
    def _cbPurchaseCancelled(product_id):
        _Log("[StoreKit] (callback) Purchase Cancelled {}".format(product_id))
        Notification.notify(Notificator.onPayCancelled, product_id)
        Notification.notify(Notificator.onPayFailed, product_id)
        Notification.notify(Notificator.onPayComplete, product_id)

    @staticmethod
    def _cbPurchasePending(product_id):
        _Log("[StoreKit] (callback) Purchase Pending {}".format(product_id))
        Notification.notify(Notificator.onPayPending, product_id)
        Notification.notify(Notificator.onPayComplete, product_id)

    @staticmethod
    def _cbPurchaseFailed(product_id):
        _Log("[StoreKit] (callback) Purchase Failed {}".format(product_id), err=True)
        Notification.notify(Notificator.onPayFailed, product_id)
        Notification.notify(Notificator.onPayComplete, product_id)

    @staticmethod
    def _cbPayRewardResult(product_id, transaction_id, successful):
        processing = SystemiOSServices._processing_transactions
        restoring = SystemiOSServices._restore_pending_transactions
        is_payment = transaction_id in processing and processing[transaction_id] == product_id
        is_restore = restoring is not None and transaction_id in restoring and restoring[transaction_id] == product_id
        if is_payment is False and is_restore is False:
            return False

        if is_payment is True:
            del processing[transaction_id]
        if is_restore is True:
            del restoring[transaction_id]
            SystemiOSServices._restore_claimed_transactions.discard(transaction_id)
            if successful is False:
                SystemiOSServices._restore_failed = True

        Mengine.iOSStoreKitCompleteTransactionDelivery(transaction_id, successful is True)

        if successful is not True and is_payment is True:
            Notification.notify(Notificator.onPayFailed, product_id)

        if is_payment is True:
            Notification.notify(Notificator.onPayComplete, product_id)

        if is_restore is True and SystemiOSServices._restore_pending_transactions is restoring and not restoring:
            SystemiOSServices._completeRestore(SystemiOSServices._restore_failed is False)

        return False

    # --- DevToDebug ---------------------------------------------------------------------------------------------------

    def __addDevToDebug(self):
        if Mengine.isAvailablePlugin("DevToDebug") is False:
            return
        if Mengine.hasDevToDebugTab("iOSServices"):
            return
        if any([self.b_plugins[PLUGIN_GAME_CENTER], self.b_plugins[PLUGIN_STORE_REVIEW], self.b_plugins[PLUGIN_STORE_KIT]]) is False:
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
        if self.b_plugins[PLUGIN_STORE_KIT] is True:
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
