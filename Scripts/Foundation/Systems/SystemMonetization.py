from Foundation.DemonManager import DemonManager
from Foundation.GroupManager import GroupManager
from Foundation.MonetizationManager import MonetizationManager
from Foundation.MonetizationTransaction import MonetizationTransaction
from Foundation.AccountManager import AccountManager
from Foundation.SecureStringValue import SecureStringValue
from Foundation.SecureValue import SecureValue
from Foundation.System import System
from Foundation.SystemManager import SystemManager
from Foundation.Systems.SystemAnalytics import SystemAnalytics
from Foundation.TaskManager import TaskManager
from Foundation.Utils import SimpleLogger, getCurrentPublisher
from Foundation.Providers.PaymentProvider import PaymentProvider

_Log = SimpleLogger("SystemMonetization", option="monetization")

ALIAS_GLOBAL_ADVERT_COUNTER = "$AliasGlobalAdvertCounter"

class SystemMonetization(System):
    storage = {}
    components = {}
    s_reward_types = {}
    s_storage_types = {}  # key -> (secure value type, default)
    _storage_error = False
    _loaded_account = None
    _pending_account_purchases = []  # purchases waiting for their account or reward systems
    _pending_purchase_timer = None
    _applying_pending_purchases = False
    _repeat_pending_purchase_pass = False
    _purchase_delivery_enabled = True
    _revoked_products = set()

    game_store_name = None

    @staticmethod
    def __isActive():
        if MonetizationManager.isMonetizationEnable() is False:
            if _DEVELOPMENT is False:
                return False

            # send possible reasons for developers
            _Log("Monetization is enabled in Config, but it doesn't work. Possible reasons:"
                 "\n - you tries to enable it on PC, but `OnlyMobile` is True (set it to False)"
                 "\n - game is not CE, but `OnlyCE` is True (set it to False)", err=True)

            return False
        return True

    def _onInitialize(self):
        super(SystemMonetization, self)._onInitialize()

        SystemMonetization.addRewardType("Gold", SystemMonetization._prepareGold, SystemMonetization._validAmount, additive=True)
        SystemMonetization.addRewardType("DisableInterstitialAds", SystemMonetization._prepareDisableAds,
                                         SystemMonetization._validEnableFlag, restore=SystemMonetization._prepareDisableAds,
                                         revoke=SystemMonetization._revokeDisableAds)

        if SystemMonetization.__isActive() is False:
            return

        SystemMonetization.game_store_name = MonetizationManager.getGeneralSetting("GameStoreName", "GameStore")

        AccountManager.addCreateAccountExtra(SystemMonetization.addExtraAccountSettings)

    def _onFinalize(self):
        super(SystemMonetization, self)._onFinalize()
        SystemMonetization._clearPendingPurchases()

        SystemMonetization.s_reward_types = {}
        SystemMonetization.s_storage_types = {}
        SystemMonetization._storage_error = False
        SystemMonetization._loaded_account = None
        SystemMonetization._purchase_delivery_enabled = True
        SystemMonetization._revoked_products = set()

        if SystemMonetization.__isActive() is False:
            return

        SystemMonetization.storage = {}
        SystemMonetization.components = {}
        SystemMonetization._pending_account_purchases = []

    def _onRun(self):
        if SystemMonetization.__isActive() is False:
            return True

        self._setupParams()
        self.setupObservers()
        self.setupPolicies()
        self._addAnalytics()

        # self.__addDevToDebug()

        return True

    def _onStop(self):
        SystemMonetization._clearPendingPurchases()
        for component in SystemMonetization.components.values():
            component.stop()
        SystemMonetization.components = {}

        # self.__remDevToDebug()

        return True

    def setupPolicies(self):
        self._setupPolicies()

    @staticmethod
    def _setupPolicies():
        """ override it for specific behaviour """
        pass

    # --- Payment ------------------------------------------------------------------------------------------------------

    @classmethod
    def pay(cls, prod_id):
        if cls.__isActive() is False:
            return

        real_prod_id = MonetizationManager.getProductRealId(prod_id)

        if cls.checkPurchaseReady(real_prod_id) is False:
            return False

        if cls.isPurchaseDelayed(real_prod_id) is True:
            Notification.notify(Notificator.onReleasePurchased, real_prod_id)
            return

        PaymentProvider.pay(real_prod_id)

    @classmethod
    def scopePay(cls, source, prod_id, scopeSuccess=None, scopeFail=None, scopeTimeout=None):
        TIMEOUT = 30 * 1000  # ms
        real_prod_id = MonetizationManager.getProductRealId(prod_id)

        def __filter(_id, transaction_id=None):
            return str(_id) == str(real_prod_id)

        with source.addParallelTask(2) as (respond, pay):
            with respond.addRaceTask(5) as (timeout, success, fail, cancel, pending):
                timeout.addDelay(TIMEOUT)
                timeout.addFunction(_Log, "[pay] timeout {}ms: {}".format(TIMEOUT, prod_id))
                if callable(scopeTimeout) is True:
                    timeout.addScope(scopeTimeout)

                success.addListener(Notificator.onPaySuccess, Filter=__filter)
                if callable(scopeSuccess) is True:
                    success.addScope(scopeSuccess)

                fail.addListener(Notificator.onPayFailed, Filter=__filter)
                if callable(scopeFail) is True:
                    fail.addScope(scopeFail)

                cancel.addListener(Notificator.onPayCancelled, Filter=__filter)
                pending.addListener(Notificator.onPayPending, Filter=__filter)

            pay.addFunction(cls.pay, prod_id=prod_id)

    # observers

    @staticmethod
    def setPurchaseDeliveryEnabled(enabled):
        """Allow a game to own store delivery while keeping direct rewards available."""
        SystemMonetization._purchase_delivery_enabled = enabled

    @staticmethod
    def getCurrentAccountPurchaseToken():
        if Mengine.hasCurrentAccount() is False or Mengine.isCurrentDefaultAccount() is True:
            return ""

        account_id = Mengine.getCurrentAccountName()
        return Mengine.getAccountPurchaseToken(account_id)

    @staticmethod
    def getPurchaseAccountToken(prod_id):
        if SystemMonetization._purchase_delivery_enabled is False:
            return ""

        account_token = SystemMonetization.getCurrentAccountPurchaseToken()
        if not account_token:
            return ""

        product = MonetizationManager.getProductInfo(prod_id)
        if product is None or product.isConsumable() is False:
            return ""

        return account_token

    @staticmethod
    def deliverStorePurchase(prod_id, transaction_id, account_token=None):
        if not account_token or SystemMonetization._purchase_delivery_enabled is False:
            Notification.notify(Notificator.onPaySuccess, prod_id, transaction_id)
            return

        SystemMonetization._revoked_products.discard(prod_id)
        SystemMonetization._receivePurchase(prod_id, transaction_id, False, account_token.lower())

    @staticmethod
    def _onPaySuccess(prod_id, transaction_id=None):
        if SystemMonetization._purchase_delivery_enabled is False:
            return False
        SystemMonetization._revoked_products.discard(prod_id)
        result = SystemMonetization._receivePurchase(prod_id, transaction_id, False)
        return result

    @staticmethod
    def _deliverPurchase(product, transaction_id=None):
        try:
            return SystemMonetization._applyPurchase(product, transaction_id)
        except Exception as ex:
            Trace.log_exception("System", 0, "Unable to apply purchase {!r}: {}".format(product.id, ex))
            return False

    @staticmethod
    def _applyPurchase(product, transaction_id):
        if SystemMonetization._isStorageReady() is False:
            return False if SystemMonetization._storage_error else None

        if product.isConsumable() is True and product.getCurrency() == "Real" and not transaction_id:
            _Log("Consumable {!r} has no store transaction id".format(product.id), err=True, force=True)
            return False

        receipts = SystemMonetization._loadRewardReceipts()
        finalized = SystemMonetization._loadFinalizedPurchases()
        purchase_key = Mengine.encodeJSON([product.id, transaction_id], None) if transaction_id or product.isConsumable() is False else None
        receipt = receipts.get(purchase_key)
        if purchase_key in finalized and product.isConsumable() is True:
            return True

        transaction = MonetizationTransaction(SystemMonetization.storage)
        owned = product.isConsumable() is False and SystemMonetization.isProductPurchased(product.id) is True
        complete = purchase_key in finalized or (receipt is not None and receipt["complete"] is True)
        first_in_group = product.group_id is not None and SystemMonetization.isProductGroupPurchased(product.group_id) is False
        repeats = 2 if first_in_group and product.group_id in MonetizationManager.getGeneralSetting("DoubledGroupOnFirstPurchase", []) else 1

        if owned is False and complete is False:
            reward = product.reward if receipt is None else receipt["reward"]
            repeats = repeats if receipt is None else receipt["repeats"]
            applied = [] if receipt is None else receipt["applied"]
            if SystemMonetization._validateReward(reward) is False:
                return False
            if SystemMonetization._isRewardReady(reward) is False:
                return None
            if SystemMonetization._prepareReward(transaction, reward, repeats, applied, product.id) is False:
                return False

        if owned is False and complete is True:
            SystemMonetization._restoreProductEntitlements(transaction, product)

        if first_in_group:
            transaction.addListValue("PurchasedProductGroups", product.group_id)
        if product.isConsumable() is False:
            transaction.addListValue("purchased", product.id)
        if SystemMonetization.isPurchaseDelayed(product.id) is True:
            transaction.removeListValue("delayed", product.id)
            transaction.afterCommit(Notification.notify, Notificator.onDelayedPurchaseReleased, product.id)
        if purchase_key is not None and not complete and not owned and transaction_id:
            receipts[purchase_key] = {"complete": True}
            encoded_receipts = Mengine.encodeJSON(receipts, None)
            transaction.setValue("purchaseRewards", encoded_receipts)

        committed = transaction.commit()
        return committed

    @staticmethod
    def _onProductAlreadyOwned(prod_id, transaction_id=None):
        if SystemMonetization._purchase_delivery_enabled is False:
            return False
        SystemMonetization._revoked_products.discard(prod_id)
        result = SystemMonetization._receivePurchase(prod_id, transaction_id, True)
        return result

    @staticmethod
    def _deliverOwnedPurchase(product, transaction_id):
        if SystemMonetization._isStorageReady() is False:
            return False if SystemMonetization._storage_error else None

        if SystemMonetization.isProductPurchased(product.id) is True:
            return True

        if product.isDelayPurchase() is True:
            # Persist the delayed entitlement before updating restore buttons or answering the store.
            transaction = MonetizationTransaction(SystemMonetization.storage)
            transaction.addListValue("delayed", product.id)
            transaction.afterCommit(Notification.notify, Notificator.onDelayPurchased, product.id)
            return transaction.commit()

        successful = SystemMonetization._deliverPurchase(product, transaction_id)
        if successful is True:
            # Keep the UI event; the pending entry suppresses its delivery observer's duplicate request.
            Notification.notify(Notificator.onPaySuccess, product.id, transaction_id)
        return successful

    @staticmethod
    def _onDelayPurchased(prod_id):
        """ these products already purchased, but we shouldn't send rewards at this moment """

        if MonetizationManager.hasProductInfo(prod_id) is False:
            _Log("Unknown product id {!r} ({})".format(prod_id, type(prod_id)), err=True, force=True)
            return False

        if SystemMonetization.isPurchaseDelayed(prod_id) is True:
            _Log("Purchase already delayed {!r}".format(prod_id), err=True, optional=True)
            return False

        if SystemMonetization._isStorageReady() is False:
            return False
        try:
            transaction = MonetizationTransaction(SystemMonetization.storage)
            transaction.addListValue("delayed", prod_id)
            transaction.commit()
        except Exception as ex:
            Trace.log_exception("System", 0, "Unable to delay purchase {!r}: {}".format(prod_id, ex))

        return False

    @staticmethod
    def _onReleasePurchased(prod_id):
        if SystemMonetization.isPurchaseDelayed(prod_id) is False:
            _Log("Product {!r} not purchased or delayed".format(prod_id), err=True, force=True)
            return False

        product = MonetizationManager.getProductInfo(prod_id)
        if product is None or product.isConsumable() is True:
            return False

        _Log("Release delayed purchase {!r}...".format(prod_id), optional=True)

        if SystemMonetization.checkPurchaseReady(prod_id) is False:
            return False

        # onPaySuccess also notifies existing UI listeners. Its delivery observer sees persisted ownership
        # and acknowledges without applying or saving the reward again.
        if SystemMonetization._deliverPurchase(product) is not True:
            Notification.notify(Notificator.onPayFailed, prod_id)
            return False

        Notification.notify(Notificator.onPaySuccess, prod_id)

        return False

    @staticmethod
    def _onPayFailed(prod_id):
        _Log("Failed purchase launch flow {!r}".format(prod_id), err=True, force=True)
        return False

    # --- Gold ---------------------------------------------------------------------------------------------------------

    @classmethod
    def _onPayGold(cls, gold=None, descr=None):
        """ Main method for pay gold, where 'gold' may be None, but you need
            setup special 'descr' (i.e. 'Hint', 'SkipPuzzle'... check more in class attr 'components') """
        component = cls.components[descr] if descr in cls.components else None

        if component is not None:
            gold = component.getProductPrice()

        if isinstance(gold, (int, float)) is False:
            Trace.log("System", 0, "SystemMonetization.payGold: can't pay gold if it's None or NaN (gold={!r}, descr={!r})".format(gold, descr))
            Notification.notify(Notificator.onGameStorePayGoldFailed, descr)
            return False

        if gold > 0:
            balance = cls.getBalance()
            if balance < gold:
                _Log("Not enough money: you have {} only, but you need {} (descr: {!r})".format(balance, gold, descr), err=True, optional=True)

                if MonetizationManager.getGeneralSetting("AllowPayGoldAfterPurchase", False) is False:
                    Notification.notify(Notificator.onGameStorePayGoldFailed, descr)

                Notification.notify(Notificator.onGameStoreNotEnoughGold, gold - balance, descr)
                return False

            cls.withdrawGold(gold)
        else:
            _Log("gold wasn't withdrawn - current price for {} is 0".format(descr), optional=True)

        Notification.notify(Notificator.onGameStorePayGoldSuccess, gold, descr)

        return False

    @classmethod
    def scopePayGold(cls, source, gold=None, descr=None, scopeSuccess=None, scopeFail=None, **kwargs):
        """ Payment logic. Params 'gold' and 'descr' are must have.
                - scopeSuccess: scope method will be called if gold is paid successfully;
                - scopeFail: scope method will be called if gold payment failed;
            Use this kwargs:
                - ShouldAcceptPrice: if user decline - payment will be failed;
        """
        if cls.isGameStoreEnable() is False:
            Trace.log("System", 0, "Try to pay gold while store is not enable!!!!!!!!!!!!")
            return False

        should_accept_price = kwargs.get("ShouldAcceptPrice", False) or cls.shouldAcceptPrice()
        price = cls.components[descr].getProductPrice() if descr in cls.components else gold

        def _isPriceAccepted():
            if price == 0:
                return True
            if should_accept_price is False:
                return True
            return cls.isPriceAccepted(descr) is True

        if price != 0 and should_accept_price is True:
            source.addScope(cls.scopeTryAcceptPrice, amount=price, currency="Gold", descr=descr)

        with source.addIfTask(_isPriceAccepted) as (true, false):
            with true.addParallelTask(2) as (response, pay):
                response.addScope(cls._scopePGResponse, scopeSuccess, scopeFail)
                pay.addNotify(Notificator.onGameStorePayGold, gold=gold, descr=descr)
            false.addDummy()
        return True

    @classmethod
    def scopeTryAcceptPrice(cls, source, amount, currency, descr):
        if cls.isPriceAccepted(descr) is True:
            return

        if DemonManager.hasDemon("DialogWindow") is False:
            _Log("scopeTryAcceptPrice demon DialogWindow not found", err=True, force=True)
            return

        GameStore = DemonManager.getDemon(SystemMonetization.game_store_name)
        DialogWindow = DemonManager.getDemon("DialogWindow")

        # ----------------------------------------
        # setup icon
        prototype_template = {
            "Gold": "Movie2_Coin_{publisher}",
            "default": "Movie2_{currency}_{publisher}",
        }
        prototype_name = prototype_template.get(currency, prototype_template["default"]).format(
            publisher=getCurrentPublisher(),
            currency=currency
        )
        icon = GameStore.generateIcon("Icon", prototype_name, Enable=True)

        # setup text
        text_args = dict(icon_value=[amount])

        # find and setup preset
        preset_names = [
            "{}AcceptPrice_{}".format(descr, currency),
            "{}AcceptPrice".format(descr),
            "AcceptPrice_{}".format(currency),
            "AcceptPrice"
        ]
        preset_name = next((name for name in preset_names if DialogWindow.hasPreset(name)), None)
        if preset_name is None:
            _Log("Not found any presets for AcceptPrice. Looked for: {!r}".format(preset_names), err=True, force=True)
            return
        # ----------------------------------------

        source.addFunction(DialogWindow.runPreset, preset_name,
                           content_style="icon", icon_obj=icon, text_args=text_args)

        with source.addRaceTask(2) as (confirm, cancel):
            confirm.addListener(Notificator.onDialogWindowConfirm)
            confirm.addFunction(cls.acceptPrice, descr)
            cancel.addListener(Notificator.onDialogWindowCancel)

        with source.addRaceTask(2) as (close, leave):
            close.addEvent(DialogWindow.EVENT_WINDOW_DISAPPEAR)
            leave.addListener(Notificator.onSceneDeactivate)

        source.addTask("TaskObjectDestroy", Object=icon)

    @staticmethod
    def _scopePGResponse(source, scopeSuccess=None, scopeFail=None):
        """ Used for scopePayGold - responses on payGold """
        with source.addRaceTask(3) as (success, fail, no_money):
            success.addListener(Notificator.onGameStorePayGoldSuccess)
            if scopeSuccess is not None:
                success.addScope(scopeSuccess)

            fail.addListener(Notificator.onGameStorePayGoldFailed)
            if scopeFail is not None:
                fail.addScope(scopeFail)

            no_money.addListener(Notificator.onGameStoreNotEnoughGold)
            with no_money.addRaceTask(2) as (confirm, cancel):  # wait close window
                confirm.addListener(Notificator.onDialogWindowConfirm)
                cancel.addListener(Notificator.onDialogWindowCancel)

    @classmethod
    def withdrawGold(cls, num, immediately_save=True):
        _Log("withdrawGold num={}".format(num), optional=True)
        cls.storage["gold"].subtractValue(num)
        if immediately_save is True:
            cls.saveData("gold")
        Notification.notify(Notificator.onUpdateGoldBalance, cls.getBalance())
        return True

    @classmethod
    def addGold(cls, num, immediately_save=True):
        _Log("addGold num={}".format(num), optional=True)
        cls.storage["gold"].additiveValue(num)
        if immediately_save is True:
            cls.saveData("gold")
        Notification.notify(Notificator.onUpdateGoldBalance, cls.getBalance())
        return True

    @classmethod
    def setGold(cls, num, immediately_save=True):
        _Log("set num={}".format(num), optional=True)
        cls.storage["gold"].setValue(num)
        if immediately_save is True:
            cls.saveData("gold")
        Notification.notify(Notificator.onUpdateGoldBalance, cls.getBalance())
        return True

    @classmethod
    def rollbackCurrency(cls, prod_id=None, component_tag=None):
        _prod_id = None

        if prod_id is not None:
            _prod_id = prod_id
        elif component_tag in SystemMonetization.components:
            _prod_id = SystemMonetization.components[component_tag].getProductId()

        if _prod_id is None:
            return False

        product = MonetizationManager.getProductInfo(_prod_id)
        if product is None:
            return False

        currency = product.getCurrency()
        fn = SystemMonetization.s_reward_types.get(currency)

        if fn is None:
            _Log("Can't rollback {!r}: no reward type for currency {!r}".format(_prod_id, currency), err=True, force=True)
            return False

        return cls.sendReward(rew_dict={currency: product.price})

    @classmethod
    def rollbackGold(cls, prod_id=None, component_tag=None):    # DEPRECATED
        _Log("DEPRECATED warning: `rollbackGold` is deprecated, use `rollbackCurrency` instead", err=True)
        return cls.rollbackCurrency(prod_id, component_tag)

    @staticmethod
    def getBalance():
        balance = SystemMonetization.getStorageValue("gold")
        return balance

    @staticmethod
    def isPriceAccepted(descr):
        accepted_price = SystemMonetization.getStorageListValues("acceptPrice")
        b_accept = descr in accepted_price
        return b_accept

    @staticmethod
    def acceptPrice(descr):
        accepted_price = SystemMonetization.getStorageListValues("acceptPrice")
        if descr in accepted_price:
            return

        SystemMonetization.addStorageListValue("acceptPrice", descr)
        return True

    # --- Rewards ------------------------------------------------------------------------------------------------------

    @staticmethod
    def addRewardType(reward_type, prepare, validate, additive=False, ready=None, restore=None, revoke=None):
        """Validate catalog values independently of runtime readiness; prepare changes without side effects."""
        SystemMonetization.s_reward_types[reward_type] = dict(
            prepare=prepare, validate=validate, additive=additive, ready=ready, restore=restore, revoke=revoke)

    @staticmethod
    def _restoreProductEntitlements(transaction, product):
        for reward_type, value in product.reward.items():
            handler = SystemMonetization.s_reward_types.get(reward_type)
            if handler is None:
                continue
            if handler["restore"] is None:
                continue
            if handler["validate"](value) is not True:
                message = "Invalid owned reward {!r}".format(reward_type)
                raise ValueError(message)
            handler["restore"](transaction, value)

    @staticmethod
    def _prepareProductEntitlements(transaction):
        """Apply revocations, then restore permanent grants from the remaining owned products."""
        purchased = transaction.getListValues("purchased")
        delayed = transaction.getListValues("delayed")
        for prod_id in SystemMonetization._revoked_products:
            if prod_id not in purchased and prod_id not in delayed:
                continue
            product = MonetizationManager.getProductInfo(prod_id)
            if product is None:
                continue
            if product.isConsumable() is True:
                continue

            transaction.removeListValue("purchased", prod_id)
            transaction.removeListValue("delayed", prod_id)
            transaction.afterCommit(Notification.notify, Notificator.onProductRevoked, prod_id)
            for reward_type, value in product.reward.items():
                handler = SystemMonetization.s_reward_types.get(reward_type)
                if handler is not None and handler["revoke"] is not None:
                    handler["revoke"](transaction, value)

        # Another owned product may grant the same permanent feature.
        remaining_products = transaction.getListValues("purchased")
        for prod_id in remaining_products:
            if not prod_id:
                continue
            product = MonetizationManager.getProductInfo(prod_id)
            if product is not None:
                SystemMonetization._restoreProductEntitlements(transaction, product)

    @staticmethod
    def _onProductEntitlementChanged(prod_id, owned):
        if owned is True:
            SystemMonetization._revoked_products.discard(prod_id)
            return False

        SystemMonetization._revoked_products.add(prod_id)
        if SystemMonetization._isStorageReady() is False:
            return False

        try:
            transaction = MonetizationTransaction(SystemMonetization.storage)
            SystemMonetization._prepareProductEntitlements(transaction)
            transaction.commit()
        except Exception as ex:
            SystemMonetization._storage_error = True
            Trace.log_exception("System", 0, "Unable to revoke purchase {!r}: {}".format(prod_id, ex))
        return False

    @staticmethod
    def addStorageType(key, value_type, default):
        """Register extension-owned settings before storage initialization or account loading."""
        SystemMonetization.s_storage_types[key] = (value_type, default)

    @staticmethod
    def _validEnableFlag(value):
        return type(value) is int and value == 1

    @staticmethod
    def _validAmount(value):
        return type(value) is int and value >= 0

    @staticmethod
    def isProductAvailable(prod_id):
        product = MonetizationManager.getProductInfo(prod_id)
        return product is not None and SystemMonetization._validateReward(product.reward)

    @staticmethod
    def _validateReward(reward):
        if not isinstance(reward, dict) or not reward:
            return False
        for reward_type, value in reward.items():
            handler = SystemMonetization.s_reward_types.get(reward_type)
            try:
                valid = handler is not None and handler["validate"](value) is True
            except Exception:
                valid = False
            if valid is False:
                _Log("Unsupported reward {!r}={!r}".format(reward_type, value), err=True, force=True)
                return False
        return True

    @staticmethod
    def _isRewardReady(reward):
        for reward_type, value in reward.items():
            ready = SystemMonetization.s_reward_types[reward_type]["ready"]
            try:
                if ready is not None and ready(value) is not True:
                    return False
            except Exception:
                return False
        return True

    @staticmethod
    def getPurchaseUnavailableReason(prod_id):
        if SystemMonetization._storage_error is True:
            return "storage_error"
        if SystemMonetization._isStorageReady() is False:
            return "not_ready"
        if SystemMonetization.isProductAvailable(prod_id) is False:
            return "unsupported"
        reward = MonetizationManager.getProductReward(prod_id)
        if SystemMonetization._isRewardReady(reward) is False:
            return "not_ready"
        return None

    @staticmethod
    def checkPurchaseReady(prod_id):
        reason = SystemMonetization.getPurchaseUnavailableReason(prod_id)
        if reason is None:
            return True
        Notification.notify(Notificator.onPayUnavailable, prod_id, reason)
        Notification.notify(Notificator.onPayFailed, prod_id)
        Notification.notify(Notificator.onPayComplete, prod_id)
        return False

    @staticmethod
    def _prepareReward(transaction, reward, repeats=1, applied=None, prod_id=None):
        if SystemMonetization._validateReward(reward) is False or type(repeats) is not int or repeats < 1:
            return False
        if SystemMonetization._isRewardReady(reward) is False:
            return False

        applied = applied or []
        total_reward = {}
        for reward_type, value in reward.items():
            handler = SystemMonetization.s_reward_types[reward_type]
            prepare, additive = handler["prepare"], handler["additive"]
            total_reward[reward_type] = value * repeats if additive else value
            remaining = sum(1 for index in range(repeats) if [index, reward_type] not in applied)
            if remaining == 0:
                continue
            amount = value * remaining if additive else value
            if prepare(transaction, amount) is not True:
                return False
        transaction.afterCommit(Notification.notify, Notificator.onGameStoreSentRewards, prod_id, total_reward)
        return True

    @classmethod
    def sendReward(cls, rew_dict=None, prod_id=None):
        if MonetizationManager.isMonetizationEnable() is False or cls._isStorageReady() is False:
            return False
        reward = MonetizationManager.getProductReward(prod_id) if prod_id is not None else rew_dict
        try:
            transaction = MonetizationTransaction(SystemMonetization.storage)
            if cls._prepareReward(transaction, reward, prod_id=prod_id) is False:
                return False
            return transaction.commit()
        except Exception as ex:
            Trace.log_exception("System", 0, "Unable to commit reward: {}".format(ex))
            return False

    @staticmethod
    def _decodeRewardReceipts(raw):
        # Missing settings are initialized by loadData. Corrupt history must never become an empty journal.
        receipts = Mengine.decodeJSON(raw)
        if not isinstance(receipts, dict):
            raise ValueError("Invalid purchaseRewards journal")
        for key, receipt in receipts.iteritems():
            identity = Mengine.decodeJSON(key)
            if not isinstance(identity, list) or len(identity) != 2 or not isinstance(receipt, dict):
                raise ValueError("Invalid purchase receipt")
            if receipt.get("complete") is True:
                receipts[key] = {"complete": True}
                continue
            reward = receipt.get("reward")
            repeats = receipt.get("repeats")
            applied = receipt.get("applied")
            if receipt.get("complete") is not False or not isinstance(reward, dict) or not reward or type(repeats) is not int or repeats < 1 or not isinstance(applied, list):
                raise ValueError("Invalid pending purchase receipt")
            for step in applied:
                if not isinstance(step, list) or len(step) != 2 or type(step[0]) is not int or not 0 <= step[0] < repeats or step[1] not in reward:
                    raise ValueError("Invalid purchase reward step")
        return receipts

    @staticmethod
    def _loadRewardReceipts():
        return SystemMonetization._decodeRewardReceipts(SystemMonetization.getStorageValue("purchaseRewards"))

    @staticmethod
    def _decodeFinalizedPurchases(raw):
        finalized = Mengine.decodeJSON(raw)
        if not isinstance(finalized, list) or any(not isinstance(key, basestring) for key in finalized):
            raise ValueError("Invalid finalized purchase journal")
        return finalized

    @staticmethod
    def _loadFinalizedPurchases():
        return SystemMonetization._decodeFinalizedPurchases(SystemMonetization.getStorageValue("finalizedPurchases"))

    @staticmethod
    def _onPayFinalized(prod_id, transaction_id):
        if not transaction_id:
            return False
        product = MonetizationManager.getProductInfo(prod_id)
        if product is None:
            return False
        key = Mengine.encodeJSON([product.id, transaction_id], None)
        # A store callback can arrive after the player switches profiles.
        for account_id in Mengine.getAccounts():
            try:
                SystemMonetization._finalizeAccountPurchase(account_id, key)
            except Exception as ex:
                Trace.log_exception("System", 0, "Unable to finalize purchase journal: {}".format(ex))
        return False

    @staticmethod
    def _finalizeAccountPurchase(account_id, key):
        if Mengine.hasAccountSetting(account_id, "purchaseRewards") is False:
            return
        journal = SecureStringValue("purchaseRewards", "{}")
        if journal.loadSave(Mengine.getAccountSettingString(account_id, "purchaseRewards")) is not True:
            return
        receipts = SystemMonetization._decodeRewardReceipts(journal.getValue())
        if key not in receipts or receipts[key]["complete"] is not True:
            return
        history = SecureStringValue("finalizedPurchases", "[]")
        if Mengine.hasAccountSetting(account_id, "finalizedPurchases") is False:
            return
        if history.loadSave(Mengine.getAccountSettingString(account_id, "finalizedPurchases")) is not True:
            return
        finalized = SystemMonetization._decodeFinalizedPurchases(history.getValue())
        if key not in finalized:
            finalized.append(key)
        del receipts[key]
        journal.setValue(Mengine.encodeJSON(receipts, None))
        history.setValue(Mengine.encodeJSON(finalized[-128:], None))
        previous = {}
        try:
            for value in (journal, history):
                previous[value.id] = Mengine.getAccountSettingString(account_id, value.id)
                if Mengine.changeAccountSettingString(account_id, value.id, value.getSave()) is not True:
                    raise RuntimeError("Unable to update finalized purchase journal")
            if Mengine.saveAccounts() is False:
                raise RuntimeError("Unable to save finalized purchase journal")
        except Exception:
            for name, value in previous.iteritems():
                Mengine.changeAccountSettingString(account_id, name, value)
            raise
        if SystemMonetization._loaded_account == account_id:
            SystemMonetization.storage["purchaseRewards"] = journal
            SystemMonetization.storage["finalizedPurchases"] = history

    @staticmethod
    def _prepareGold(transaction, amount):
        balance = transaction.getValue("gold") + amount
        transaction.setValue("gold", balance)
        transaction.afterCommit(Notification.notify, Notificator.onUpdateGoldBalance, balance)
        return True

    @staticmethod
    def _prepareDisableAds(transaction, value):
        if SystemMonetization._validEnableFlag(value) is False:
            return False

        if transaction.getValue("disableInterstitialAds") != 1:
            transaction.setValue("disableInterstitialAds", 1)
        return True

    @staticmethod
    def _revokeDisableAds(transaction, value):
        transaction.setValue("disableInterstitialAds", 0)

    @staticmethod
    def disableInterstitialAds(value=1):
        return SystemMonetization.sendReward(rew_dict={"DisableInterstitialAds": value})

    @staticmethod
    def _onDisableInterstitialAds():
        SystemMonetization.disableInterstitialAds()
        return False

    @staticmethod
    def areInterstitialAdsDisabled():
        value = SystemMonetization.storage.get("disableInterstitialAds")
        return value is not None and value.getValue() == 1

    # --- Advertisements -----------------------------------------------------------------------------------------------

    @staticmethod
    def updateAvailableAds():
        if MonetizationManager.isMonetizationEnable() is False:
            return

        """ resets `today_viewed_ads` if `last_viewed_date` is different from today date"""
        today_date = SystemMonetization.__getTodayDate()

        for ad_name in MonetizationManager.getAdvertNames("Rewarded"):
            storage_keys = SystemMonetization.__getAdvertStorageKeys(ad_name)
            last_viewed_date = storage_keys["last_viewed_date"]
            today_viewed_ads = storage_keys["today_viewed_ads"]

            if SystemMonetization.storage[last_viewed_date].isEqual(today_date) is True:
                continue  # reset today viewed ads only if it's another day
            SystemMonetization.storage[today_viewed_ads].setValue(0)
            SystemMonetization.saveData(today_viewed_ads)

            SystemMonetization._updateAdvertCounterText(ad_name)
            Notification.notify(Notificator.onAvailableAdsNew, ad_name)

    @staticmethod
    def __getTodayDate():
        """ :return: 'YEAR/MONTH/DAY' """
        time = Mengine.getLocalDateStruct()
        today_date = "{}/{}/{}".format(time.year, time.month, time.day)
        return today_date

    @staticmethod
    def __getAdvertStorageKeys(Placement="Rewarded"):
        """ returns storage keys for adverts """
        # deprecated keys: "lastViewedAdDate", "todayViewedAds"
        return {
            "last_viewed_date": "LastViewed{}AdDate".format(Placement),
            "today_viewed_ads": "TodayViewed{}Ads".format(Placement),
        }

    @staticmethod
    def isAdsEnded(Placement="Rewarded"):
        if MonetizationManager.isMonetizationEnable() is False:
            return False

        """ :return: True if ads ended """
        today_viewed_ads = SystemMonetization.getAdvertStorageKey(Placement, "today_viewed_ads")

        viewed_ads = SystemMonetization.getStorageValue(today_viewed_ads)
        ads_per_day = MonetizationManager.getGeneralSetting("AdsPerDay")    # todo: make it unique for each ad unit
        return viewed_ads >= ads_per_day

    @staticmethod
    def _initAdvertCounterText():
        text_id = MonetizationManager.getGeneralSetting("AdvertGlobalTextId", "ID_GLOBAL_ADVERT_COUNTER")

        for ad_name in MonetizationManager.getAdvertNames("Rewarded"):
            Mengine.setTextAlias(ad_name, ALIAS_GLOBAL_ADVERT_COUNTER, text_id)
            Mengine.setTextAliasArguments(ad_name, ALIAS_GLOBAL_ADVERT_COUNTER, 0, 0)

    @staticmethod
    def _updateAdvertCounterText(ad_name):
        today_viewed_ads = SystemMonetization.getAdvertStorageKey(ad_name, "today_viewed_ads")

        viewed_ads = int(SystemMonetization.getStorageValue(today_viewed_ads))
        max_ads = MonetizationManager.getGeneralSetting("AdsPerDay")    # todo: make it unique for each ad unit
        Mengine.setTextAliasArguments(ad_name, ALIAS_GLOBAL_ADVERT_COUNTER, viewed_ads, max_ads)

    # callbacks

    @staticmethod
    def _onRewardedAdUserRewarded(params):  # react on showAd()
        _Log("onAdvertisementReward params: {}".format(params))

        placement = params["placement"]

        advert_product = MonetizationManager.findProduct(lambda pr: pr.currency == "Advert" and pr.name == placement)
        if advert_product is None:
            Trace.log("System", 0, "Not found advert product for ad {!r} (set product currency to 'Advert' and name to {!r})".format(placement, placement))
            return False

        storage_keys = SystemMonetization.__getAdvertStorageKeys(placement)
        last_viewed_date = storage_keys["last_viewed_date"]
        today_viewed_ads = storage_keys["today_viewed_ads"]

        last_date = SystemMonetization.getStorageValue(last_viewed_date)
        today_date = SystemMonetization.__getTodayDate()
        SystemMonetization.storage[last_viewed_date].setValue(today_date)

        if SystemMonetization.isAdsEnded(placement) is False:
            SystemMonetization.sendReward(prod_id=advert_product.id)

            if last_date == today_date:
                SystemMonetization.storage[today_viewed_ads].additiveValue(1)
            else:  # imagine if today was 0 viewed ads, and we increase it by 1
                SystemMonetization.storage[today_viewed_ads].setValue(1)

        SystemMonetization.saveData(today_viewed_ads, last_viewed_date, "gold")
        SystemMonetization._updateAdvertCounterText(placement)

        if SystemMonetization.isAdsEnded(placement) is True:
            Notification.notify(Notificator.onAvailableAdsEnded, placement)
            _Log("onAvailableAdsEnded {!r}".format(placement))

        return False

    # --- Check components ---------------------------------------------------------------------------------------------

    @staticmethod
    def shouldAcceptPrice():
        if MonetizationManager.isMonetizationEnable() is False:
            return False

        return MonetizationManager.getGeneralSetting("ShouldAcceptPrice", True)

    @staticmethod
    def isGameStoreEnable():
        if MonetizationManager.isMonetizationEnable() is False:
            return False

        if GroupManager.hasGroup(SystemMonetization.game_store_name) is False:
            return False
        demon = DemonManager.getDemon(SystemMonetization.game_store_name)
        return demon.isStoreEnable()

    @staticmethod
    def isComponentEnable(name):
        if MonetizationManager.isMonetizationEnable() is False:
            return False

        if name not in SystemMonetization.components:
            return False

        b_store = SystemMonetization.isGameStoreEnable() is True
        b_component = SystemMonetization.components[name].isEnable() is True

        return all([b_store, b_component])

    @staticmethod
    def getComponent(name):
        if SystemMonetization.hasComponent(name) is False:
            return None
        return SystemMonetization.components[name]

    @staticmethod
    def hasComponent(name):
        return name in SystemMonetization.components

    @staticmethod
    def isProductPurchased(prod_id):
        if _DEVELOPMENT is True:
            if isinstance(prod_id, str) is False:
                Trace.log("System", 0, "Wrong product id type {}, must be str".format(type(prod_id)))
                return False

        if MonetizationManager.isMonetizationEnable() is False:
            return False

        items = SystemMonetization.getStorageListValues("purchased")

        if items is None:
            return False

        is_purchased = str(prod_id) in items

        return is_purchased

    @staticmethod
    def isProductGroupPurchased(group_id):
        if MonetizationManager.isMonetizationEnable() is False:
            return False

        items = SystemMonetization.getStorageListValues("PurchasedProductGroups")
        if items is None:
            return False

        is_purchased = str(group_id) in items
        return is_purchased

    @staticmethod
    def isPurchaseDelayed(prod_id):
        if MonetizationManager.isMonetizationEnable() is False:
            return False

        items = SystemMonetization.getStorageListValues("delayed")

        if items is None:
            return False

        return str(prod_id) in items

    # --- Observers ----------------------------------------------------------------------------------------------------

    def setupObservers(self):
        self.addObserver(Notificator.onSelectAccount, self._onSelectAccount)
        self.addObserver(Notificator.onSelectAccountComplete, self._onAccountChanged)
        self.addObserver(Notificator.onDeleteAccount, self._onDeleteAccount)
        self.addObserver(Notificator.onSessionLoadComplete, self._applyPendingPurchases)

        # payment
        self.addObserver(Notificator.onProductAlreadyOwned, self._onProductAlreadyOwned)
        self.addObserver(Notificator.onPaySuccess, self._onPaySuccess)
        self.addObserver(Notificator.onDelayPurchased, self._onDelayPurchased)
        self.addObserver(Notificator.onReleasePurchased, self._onReleasePurchased)
        self.addObserver(Notificator.onPayFailed, self._onPayFailed)
        self.addObserver(Notificator.onPayFinalized, self._onPayFinalized)
        self.addObserver(Notificator.onDisableInterstitialAds, self._onDisableInterstitialAds)
        self.addObserver(Notificator.onProductEntitlementChanged, self._onProductEntitlementChanged)
        self.addObserver(Notificator.onGameStorePayGold, self._onPayGold)

        # other
        self.addObserver(Notificator.onRewardedAdUserRewarded, self._onRewardedAdUserRewarded)
        self.addObserver(Notificator.onAppRated, self._onAppRated)

        self._setupObservers()

    def _setupObservers(self):
        """ override it for specific behaviour """
        pass

    def _onSelectAccount(self, account_id):
        if self._loaded_account != account_id and self.loadData() is False:
            return False

        self._initAdvertCounterText()
        self.updateAvailableAds()
        return False

    def _onDeleteAccount(self, account_id):
        for purchase in SystemMonetization._pending_account_purchases:
            if purchase["account"] != account_id:
                continue

            self._onAccountChanged()
            break

        return False

    def _onAccountChanged(self):
        if SystemMonetization._applying_pending_purchases is True:
            SystemMonetization._repeat_pending_purchase_pass = True
            return False

        return self._applyPendingPurchases()

    @staticmethod
    def _onChangeGold(account_id, value):
        """ `gold` observer in addExtraAccountSettings """
        if MonetizationTransaction.active is True:
            return
        balance = SystemMonetization.getBalance()
        Notification.notify(Notificator.onUpdateGoldBalance, balance)

    def _onAppRated(self):
        rate_reward = MonetizationManager.getGeneralSetting("RateUsReward")
        if rate_reward is not None:
            self.sendReward(rew_dict={"Gold": int(rate_reward)})
            return True

        rate_product = MonetizationManager.getGeneralProductInfo("RateUsProductID")
        if rate_product is not None:
            self.sendReward(prod_id=rate_product.id)
            return True

        return True

    # --- Other --------------------------------------------------------------------------------------------------------

    def _addAnalytics(self):
        def _getExtraParams():
            return {"current_gold": self.getBalance()}

        SystemAnalytics.addExtraAnalyticParams(_getExtraParams)

        def _cbSentRewardParams(prod_id, rewards):
            params = {"product_id": prod_id}
            params.update({str(key): value for key, value in rewards.iteritems()})
            return params

        advert_prod_id = MonetizationManager.getGeneralSetting("AdvertProductID")

        for currency in ("Gold", "Energy"):
            SystemAnalytics.addAnalytic("earn_currency_{}_by_purchase".format(currency.lower()), Notificator.onGameStoreSentRewards,
                                        service_key="earn_currency",
                                        params_method=lambda _, rewards, name=currency: {'name': name.lower(), 'amount': rewards[name]},
                                        check_method=lambda _, rewards, name=currency: name in rewards)
        SystemAnalytics.addAnalytic("spent_currency_gold", Notificator.onGameStorePayGoldSuccess,
                                    service_key="spent_currency",
                                    params_method=lambda gold, descr: {'amount': gold, 'description': descr, 'name': 'gold'})

        # `onGiftExchangeRedeemResult` notification identity is located in HOPA framework !!!!!
        if Notification.validateIdentity("onGiftExchangeRedeemResult") is True:
            SystemAnalytics.addAnalytic("got_promocode_reward", Notificator.onGiftExchangeRedeemResult, None,
                                    lambda label, result: {'type': str(label), 'result': str(result)})
        SystemAnalytics.addAnalytic("got_purchase_reward", Notificator.onGameStoreSentRewards,
                                    lambda prod_id, *_: prod_id is not None and prod_id != advert_prod_id, _cbSentRewardParams)
        SystemAnalytics.addAnalytic("got_ad_reward", Notificator.onGameStoreSentRewards,
                                    lambda prod_id, *_: prod_id == advert_prod_id,
                                    lambda prod_id, rewards: rewards.copy())
        SystemAnalytics.addAnalytic("not_enough_gold", Notificator.onGameStoreNotEnoughGold, None,
                                    lambda value, descr: {"not_enough_value": value, "description": descr})

        def _cbAdsEnded(ad_name):
            storage_keys = SystemMonetization.__getAdvertStorageKeys(ad_name)
            today_viewed_ads = storage_keys["today_viewed_ads"]
            last_viewed_date = storage_keys["last_viewed_date"]
            return {
                "today_viewed_ads": SystemMonetization.getStorageValue(today_viewed_ads),
                "fingerprint": SystemMonetization.getStorageValue(last_viewed_date)
            }
        SystemAnalytics.addAnalytic("rewarded_ads_reached_limit", Notificator.onAvailableAdsEnded, None, _cbAdsEnded)

    @staticmethod
    def __initStorage():
        storage = {
            "gold": SecureValue("gold", int(MonetizationManager.getGeneralSetting("StartBalance", 0))),
            "skippedMGs": SecureStringValue("skippedMGs", ""),
            "acceptPrice": SecureStringValue("acceptPrice", ""),
            "purchased": SecureStringValue("purchased", ""),  # "{}, "...
            "delayed": SecureStringValue("delayed", ""),  # owned, but the reward waits for the restore button
            "purchaseRewards": SecureStringValue("purchaseRewards", "{}"),  # delivered, awaiting store finalization
            "finalizedPurchases": SecureStringValue("finalizedPurchases", "[]"),  # bounded late-callback deduplication
            "disableInterstitialAds": SecureValue("disableInterstitialAds", 0),
            "PurchasedProductGroups": SecureStringValue("PurchasedProductGroups", "")
        }
        for ad_name in MonetizationManager.getAdvertNames("Rewarded"):
            storage_keys = SystemMonetization.__getAdvertStorageKeys(ad_name)
            today_viewed_ads = storage_keys["today_viewed_ads"]
            last_viewed_date = storage_keys["last_viewed_date"]
            storage[today_viewed_ads] = SecureValue(today_viewed_ads, 0)
            storage[last_viewed_date] = SecureStringValue(last_viewed_date, "")

        for key, (value_type, default) in SystemMonetization.s_storage_types.iteritems():
            if key in storage:
                raise ValueError("Duplicate monetization storage key {!r}".format(key))
            storage[key] = value_type(key, default)

        SystemMonetization.storage = storage

    def _setupParams(self):
        SystemMonetization.__initStorage()

        SystemMonetization._setDebugCurrency()

        for name, ComponentType in MonetizationManager.getComponentsType().items():
            component = ComponentType()
            if component.initialize(self) is True:
                component.run()
                SystemMonetization.components[component.component_id] = component
            else:
                component.stop()

    @staticmethod
    def _setDebugCurrency():
        MonetizationManager.setDebugCurrency()

    # --- Data Storage -------------------------------------------------------------------------------------------------

    # storage interaction ---

    @staticmethod
    def _receivePurchase(prod_id, transaction_id, restore, account_token=None):
        product = MonetizationManager.getProductInfo(prod_id)
        if product is None or (restore and product.isConsumable()):
            Notification.notify(Notificator.onPayRewardResult, prod_id, transaction_id, False)
            return False

        # Store callbacks for the same transaction share one delivery, including across profile switches.
        pending = SystemMonetization._pending_account_purchases
        duplicate = any(item["product"] == prod_id and item["transaction"] == transaction_id for item in pending)
        if duplicate is False:
            account_id = None
            if account_token is None and Mengine.hasCurrentAccount() is True and Mengine.isCurrentDefaultAccount() is False:
                account_id = Mengine.getCurrentAccountName()
            pending.append(dict(product=prod_id, transaction=transaction_id, account=account_id,
                                restore=restore, account_token=account_token))

        SystemMonetization._applyPendingPurchases()
        return False

    @staticmethod
    def getPendingPurchaseAccount(prod_id, transaction_id):
        for purchase in SystemMonetization._pending_account_purchases:
            if purchase["product"] == prod_id and purchase["transaction"] == transaction_id:
                return purchase["account"]

        return None

    @staticmethod
    def _deliverPendingPurchase(purchase):
        """Return None to keep waiting, or the final boolean result for the store."""
        try:
            if purchase["account"] is not None and purchase["account"] not in Mengine.getAccounts():
                return False
            if Mengine.hasCurrentAccount() is False or Mengine.isCurrentDefaultAccount() is True:
                return None
            account_id = Mengine.getCurrentAccountName()
            if purchase["account"] is None:
                account_token = purchase["account_token"]
                if account_token is None:
                    purchase["account"] = account_id
                else:
                    for candidate_id in Mengine.getAccounts():
                        if Mengine.getAccountPurchaseToken(candidate_id) == account_token:
                            purchase["account"] = candidate_id
                            break
                    if purchase["account"] is None:
                        return False
            if purchase["account"] != account_id:
                return None

            if purchase["product"] in SystemMonetization._revoked_products:
                return False
            product = MonetizationManager.getProductInfo(purchase["product"])
            if product is None:
                return False
            if purchase["restore"] is True:
                result = SystemMonetization._deliverOwnedPurchase(product, purchase["transaction"])
                return result
            result = SystemMonetization._deliverPurchase(product, purchase["transaction"])
            return result
        except Exception as ex:
            Trace.log_exception("System", 0, "Unable to deliver pending purchase: {}".format(ex))
            return False

    @staticmethod
    def _applyPendingPurchases():
        if SystemMonetization._applying_pending_purchases is True:
            return False

        SystemMonetization._applying_pending_purchases = True
        try:
            while True:
                SystemMonetization._repeat_pending_purchase_pass = False
                SystemMonetization._processPendingPurchases()
                if SystemMonetization._repeat_pending_purchase_pass is False:
                    break
        finally:
            SystemMonetization._applying_pending_purchases = False
            SystemMonetization._repeat_pending_purchase_pass = False
            SystemMonetization._schedulePendingPurchases()
        return False

    @staticmethod
    def _processPendingPurchases():
        for purchase in SystemMonetization._pending_account_purchases[:]:
            successful = SystemMonetization._deliverPendingPurchase(purchase)
            if purchase not in SystemMonetization._pending_account_purchases:
                continue  # A post-commit callback stopped the monetization system.
            if successful is None:
                continue  # Keep both the purchase and the SDK listener until runtime dependencies are ready.

            if successful is True and purchase["account_token"] is not None:
                if Mengine.hasCurrentAccount() is True and Mengine.getCurrentAccountName() == purchase["account"]:
                    # Keep the pending entry during this notification to suppress duplicate delivery.
                    Notification.notify(Notificator.onPaySuccess, purchase["product"], purchase["transaction"])
                    if purchase not in SystemMonetization._pending_account_purchases:
                        continue

            SystemMonetization._pending_account_purchases.remove(purchase)
            Notification.notify(Notificator.onPayRewardResult, purchase["product"], purchase["transaction"], successful)
            if purchase["restore"] is True:
                Notification.notify(Notificator.onPayComplete, purchase["product"])

    @staticmethod
    def _schedulePendingPurchases():
        pending = SystemMonetization._pending_account_purchases
        if not pending:
            SystemMonetization._cancelPendingPurchaseTimer()
            return

        if Mengine.hasCurrentAccount() is False or Mengine.isCurrentDefaultAccount() is True:
            SystemMonetization._cancelPendingPurchaseTimer()
            return

        account_id = Mengine.getCurrentAccountName()
        needs_retry = False

        for purchase in pending:
            purchase_account_id = purchase["account"]
            if purchase_account_id is None or purchase_account_id == account_id:
                needs_retry = True
                break

        if needs_retry is False:
            SystemMonetization._cancelPendingPurchaseTimer()
            return

        if SystemMonetization._pending_purchase_timer is None:
            # Poll only while deliveries are pending; systems can become ready after session load or on a new profile.
            # The global scheduler survives scene changes, which flush the local one.
            SystemMonetization._pending_purchase_timer = Mengine.scheduleGlobal(250, SystemMonetization._retryPendingPurchases)

    @staticmethod
    def _retryPendingPurchases(timer_id, successful):
        if timer_id != SystemMonetization._pending_purchase_timer:
            return
        SystemMonetization._pending_purchase_timer = None
        if successful is True:
            SystemMonetization._applyPendingPurchases()
        else:
            # The scheduler dropped the timer; keep polling while deliveries are pending.
            SystemMonetization._schedulePendingPurchases()

    @staticmethod
    def _cancelPendingPurchaseTimer():
        timer_id = SystemMonetization._pending_purchase_timer
        SystemMonetization._pending_purchase_timer = None
        if timer_id is not None:
            Mengine.scheduleGlobalRemove(timer_id)

    @staticmethod
    def cancelPendingRestorePurchases(account_id, transactions):
        pending = SystemMonetization._pending_account_purchases
        for purchase in pending[:]:
            if purchase["restore"] is False or purchase["account"] != account_id:
                continue

            if transactions.get(purchase["transaction"]) != purchase["product"]:
                continue

            pending.remove(purchase)

        SystemMonetization._schedulePendingPurchases()

    @staticmethod
    def _clearPendingPurchases():
        SystemMonetization._cancelPendingPurchaseTimer()
        purchases = SystemMonetization._pending_account_purchases
        SystemMonetization._pending_account_purchases = []
        for purchase in purchases:
            Notification.notify(Notificator.onPayRewardResult, purchase["product"], purchase["transaction"], False)

    @staticmethod
    def addStorageListValue(key, value):
        raw_items = SystemMonetization.getStorageValue(key)
        if raw_items is None:
            return

        items = raw_items.strip(", ").split(", ")

        if str(value) in items:
            _Log("value {!r} is already in '{}': {}".format(value, key, items), err=True, optional=True)
            return

        raw_items += "{}, ".format(str(value))
        SystemMonetization.storage[key].setValue(raw_items)

        SystemMonetization.saveData(key)

        _Log("successfully append {!r} to '{}' list: {}".format(value, key, raw_items), optional=True)

    @staticmethod
    def removeStorageListValue(key, value):
        raw_items = SystemMonetization.getStorageValue(key)
        if raw_items is None:
            return

        items = raw_items.strip(", ").split(", ")

        if str(value) not in items:
            _Log("value {!r} is not in '{}': {}".format(value, key, items), err=True, optional=True)
            return

        items.remove(str(value))

        raw_items = "".join("{}, ".format(item) for item in items if item != "")
        SystemMonetization.storage[key].setValue(raw_items)

        SystemMonetization.saveData(key)

        _Log("successfully remove {!r} from '{}' list: {}".format(value, key, raw_items), optional=True)

    @staticmethod
    def getStorageListValues(key):
        raw_items = SystemMonetization.getStorageValue(key)
        if raw_items is None:
            return None
        items = raw_items.strip(", ").split(", ")
        return items

    @staticmethod
    def getStorageValue(key):
        if key not in SystemMonetization.storage:
            Trace.log("System", 0, "SystemMonetization getStorageValue {!r} not found".format(key))
            return None

        value = SystemMonetization.storage[key].getValue()
        return value

    @staticmethod
    def getAdvertStorageKey(ad_name, lookup_value):
        storage_keys = SystemMonetization.__getAdvertStorageKeys(ad_name)
        lookup_storage_key = storage_keys[lookup_value]
        return lookup_storage_key

    # --- storage interaction

    @staticmethod
    def saveData(*keys):
        """ Apply Mengine.saveAccounts
            :param keys: str keys, they must be in storage.
                if 0 keys: saves all values from storage
        """

        if SystemMonetization._isStorageReady() is False:
            return False

        if len(keys) == 0:
            _Log("Saver: save all data on device...", optional=True)
            for key, value in SystemMonetization.storage.items():
                save = value.getSave()
                Mengine.changeCurrentAccountSettingString(key, save)

        else:
            for key in keys:
                if key not in SystemMonetization.storage:
                    _Log("Saver: storage key {!r} not found".format(key), err=True, optional=True)
                    continue
                save = SystemMonetization.storage[key].getSave()
                _Log("Saver: save {!r} on device... [{}]".format(key, save), optional=True)
                Mengine.changeCurrentAccountSettingString(key, save)

        Mengine.saveAccounts()
        _Log("Saver: save complete...")

    @staticmethod
    def addExtraAccountSettings(account_id, isGlobal):
        if isGlobal is True:
            return

        observers = SystemMonetization.__getStorageObservers()

        for key in SystemMonetization.storage.keys():
            fn = observers.get(key)
            Mengine.addCurrentAccountSettingString(key, 'None', fn)

        # calls only on Create Account

        _Log("added storage settings to account {} params".format(account_id), optional=True)

    @staticmethod
    def __getStorageObservers():
        """ storage key -> function that will be called if its account setting would be changed """

        return {
            "gold": SystemMonetization._onChangeGold,
        }

    @staticmethod
    def _isStorageReady():
        return (Mengine.hasCurrentAccount() is True and Mengine.isCurrentDefaultAccount() is False
                and SystemMonetization._loaded_account == Mengine.getCurrentAccountName())

    @staticmethod
    def loadData():
        SystemMonetization._storage_error = False
        SystemMonetization._loaded_account = None
        if SystemMonetization.__isActive() is False or Mengine.hasCurrentAccount() is False:
            return False
        SystemMonetization.__initStorage()
        transaction = MonetizationTransaction(SystemMonetization.storage)
        try:
            for key, value in SystemMonetization.storage.items():
                if Mengine.hasCurrentAccountSetting(key) is False:
                    _Log("--- key={!r} is missing in the account, add it".format(key))
                    default_value = value.getValue()
                    transaction.setValue(key, default_value)
                    continue
                saved = Mengine.getCurrentAccountSettingString(key)
                if saved == "None":
                    default_value = value.getValue()
                    transaction.setValue(key, default_value)
                elif value.loadSave(saved) is not True:
                    message = "Corrupt account setting {!r}".format(key)
                    raise ValueError(message)
            receipts = SystemMonetization._loadRewardReceipts()
            SystemMonetization._loadFinalizedPurchases()
            compacted = Mengine.encodeJSON(receipts, None)
            if compacted != SystemMonetization.getStorageValue("purchaseRewards"):
                transaction.setValue("purchaseRewards", compacted)
            SystemMonetization._prepareProductEntitlements(transaction)
            if transaction.values or transaction.settings:
                # Register newly created accounts before a later purchase commits only their settings file.
                if Mengine.saveAccounts() is False:
                    raise RuntimeError("Unable to save account registration before storage migration")
                transaction.commit()
            SystemMonetization._loaded_account = Mengine.getCurrentAccountName()
            return True
        except Exception as ex:
            SystemMonetization._storage_error = True
            Trace.log_exception("System", 0, "Unable to load purchase storage: {}".format(ex))
            return False

    def _onSave(self):
        if SystemMonetization.__isActive() is False:
            return {}

        # saves all data from storage
        self.saveData()

        save = {
            "components": self.saveComponents()
        }

        return save

    def _onLoad(self, save):
        if SystemMonetization.__isActive() is False:
            return

        # load saves from account params
        self.loadData()
        self.loadComponents(save.get("components", {}))

        return

    def saveComponents(self):
        save_data = {}
        for name, component in self.components.items():
            save = component.save()
            save_data[name] = save
        return save_data

    def loadComponents(self, save_data):
        for name, save in save_data.items():
            component = self.components.get(name)
            if component is None:
                _Log("[loadComponents] ERROR while load component {!r} saves: not found in components list {}."
                     " Please check your save files and game configurations.".format(
                      name, self.components.keys() if _DEVELOPMENT else len(self.components)), err=True, force=True)
                continue
            component.load(save)

    # --- DevToDebug ---------------------------------------------------------------------------------------------------

    def __addDevToDebug(self):
        if Mengine.isAvailablePlugin("DevToDebug") is False:
            return
        if self.__isActive() is False:
            return
        if Mengine.hasDevToDebugTab("Monetization") is True:
            return

        tab = Mengine.addDevToDebugTab("Monetization")

        # command lines

        def _addGold(text):
            gold = int(text)
            self.addGold(gold)

        w_add = Mengine.createDevToDebugWidgetCommandLine("add_gold")
        w_add.setTitle("Add gold")
        w_add.setPlaceholder("Input here positive integer")
        w_add.setCommandEvent(_addGold)
        tab.addWidget(w_add)

        def _withdrawGold(text):
            gold = int(text)
            self.withdrawGold(gold)

        w_withdraw = Mengine.createDevToDebugWidgetCommandLine("withdraw_gold")
        w_withdraw.setTitle("Withdraw gold")
        w_withdraw.setPlaceholder("Input here positive integer")
        w_withdraw.setCommandEvent(_withdrawGold)
        tab.addWidget(w_withdraw)

        def _setGold(text):
            gold = int(text)
            self.setGold(gold)

        w_set = Mengine.createDevToDebugWidgetCommandLine("set_gold")
        w_set.setTitle("Set gold")
        w_set.setPlaceholder("Input here positive integer")
        w_set.setCommandEvent(_setGold)
        tab.addWidget(w_set)

        def _sendReward(product_id):
            self.sendReward(prod_id=product_id)

        w_send_reward = Mengine.createDevToDebugWidgetCommandLine("send_reward")
        w_send_reward.setTitle("Send reward from product")
        w_send_reward.setPlaceholder("Syntax: <product_id>")
        w_send_reward.setCommandEvent(_sendReward)
        tab.addWidget(w_send_reward)

        def _payGold(text):
            params = [int(param) if param.isdigit() else param for param in text.split()]
            if len(params) < 1 or len(params) > 2:
                _Log("[DevToDebug] wrong params: syntax <gold_num> [descr]", err=True)
                return
            gold = params[0]
            descr = None if len(params) < 2 else params[1]
            Notification.notify(Notificator.onGameStorePayGold, gold, descr)

        w_pay_gold = Mengine.createDevToDebugWidgetCommandLine("pay_gold")
        w_pay_gold.setTitle("Pay gold")
        w_pay_gold.setPlaceholder("Syntax: <gold_num> [descr]")
        w_pay_gold.setCommandEvent(_payGold)
        tab.addWidget(w_pay_gold)

        w_pay = Mengine.createDevToDebugWidgetCommandLine("pay")
        w_pay.setTitle("Payment with `{}`".format(PaymentProvider.getName()))
        w_pay.setPlaceholder("Syntax: <product_id>")
        w_pay.setCommandEvent(self.pay)
        tab.addWidget(w_pay)

        def _showSpecialPromo(special_prod_id, demon_name="SpecialPromo"):
            if DemonManager.hasDemon(demon_name) is False:
                _Log("[DevToDebug] {} demon not found".format(demon_name), err=True)
                return
            demon = DemonManager.getDemon(demon_name)
            _Log("[DevToDebug] run {} {}".format(demon_name, special_prod_id))
            demon.run(special_prod_id)

        w_special_promo = Mengine.createDevToDebugWidgetCommandLine("show_special_promo")
        w_special_promo.setTitle("Show special promotion")
        w_special_promo.setPlaceholder("Syntax: <product_id>")
        w_special_promo.setCommandEvent(_showSpecialPromo, "SpecialPromotion")
        tab.addWidget(w_special_promo)

        w_limited_promo = Mengine.createDevToDebugWidgetCommandLine("show_limited_promo")
        w_limited_promo.setTitle("Show limited promotion")
        w_limited_promo.setPlaceholder("Syntax: <product_id>")
        w_limited_promo.setCommandEvent(_showSpecialPromo, "LimitedPromo")
        tab.addWidget(w_limited_promo)

        # info texts

        def _getSettingsWidgetTitle():
            title = "**Monetization settings**"
            title += "".join(["\n* {}: `{}`".format(key, val)
                              for key, val in MonetizationManager.getGeneralSettings().iteritems()])
            return title

        w_settings_descr = Mengine.createDevToDebugWidgetText("monetization_settings_descr")
        w_settings_descr.setText(_getSettingsWidgetTitle)
        tab.addWidget(w_settings_descr)

        def _updateSetting(text):
            params = text.split(" ")
            if len(params) != 2:
                return

            all_settings = MonetizationManager.getGeneralSettings()
            setting, raw_value = params

            if setting not in all_settings:
                _Log("[DevToDebug] setting {!r} not found".format(setting), err=True)
                return

            cast_types = [int, float, bool]
            for type_ in cast_types:
                prefix = "({})".format(type_.__name__)
                if raw_value.startswith(prefix) is True:
                    value = type_(raw_value[len(prefix):])
                    break
            else:
                # if no cast prefix found
                value = raw_value

            _Log("[DevToDebug] changed setting {!r} from {!r} to {!r}".format(setting, all_settings[setting], value))
            all_settings[setting] = value

        w_settings = Mengine.createDevToDebugWidgetCommandLine("change_settings")
        w_settings.setTitle("Change settings (from list above) | cast prefixes: (bool) (int) (float)")
        w_settings.setPlaceholder("Syntax: <setting_name> [cast_prefix]<new_value>")
        w_settings.setCommandEvent(_updateSetting)
        tab.addWidget(w_settings)

    def __remDevToDebug(self):
        if Mengine.isAvailablePlugin("DevToDebug") is False:
            return

        if Mengine.hasDevToDebugTab("Monetization") is True:
            Mengine.removeDevToDebugTab("Monetization")
