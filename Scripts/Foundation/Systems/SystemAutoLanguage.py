from Foundation.System import System
from Foundation.SceneManager import SceneManager

class SystemAutoLanguage(System):
    def __init__(self):
        super(SystemAutoLanguage, self).__init__()
        self._default_locale = Mengine.getLocale()
        self._is_enabled = Mengine.getGameParamBool("AutoLanguage", True) is True
        self._has_locale_option = Mengine.hasOption("locale") is True
        self.disabled = False
        if self._has_locale_option is True:
            self.disabled = True

    def _onSave(self):
        save = {"disabled": self.disabled}
        return save

    def _onLoad(self, save):
        if self._has_locale_option is True or self._is_enabled is False:
            return

        if Mengine.hasCurrentAccountSetting("AutoLanguageDisable"):
            self.disabled = Mengine.getCurrentAccountSettingBool("AutoLanguageDisable")
        else:
            self.disabled = save.get("disabled", False)

    def _onRun(self):
        if self._is_enabled is True:
            self.addObserver(Notificator.onSelectAccount, self._cbSelectAccount)
        return True

    def _cbSelectAccount(self, account_id):
        if self.disabled is False:
            self.setGameLangAsDevice()

        elif self._has_locale_option is False and Mengine.hasCurrentAccountSetting("SelectedLanguage"):
            locale = Mengine.getCurrentAccountSettingString("SelectedLanguage")
            if locale != "":
                self._setLocale(locale)

        return True

    def setDisabled(self, disabled):
        self.disabled = disabled

        if Mengine.hasCurrentAccount() is False:
            return

        if Mengine.hasCurrentAccountSetting("AutoLanguageDisable") is False:
            return

        Mengine.changeCurrentAccountSettingBool("AutoLanguageDisable", disabled)
        Mengine.saveAccounts()
        pass

    def disable(self):
        self.setDisabled(True)
        pass

    def setGameLangAsDevice(self):
        self._setLocale(self._default_locale)

    def _setLocale(self, locale):
        if locale == "":
            return

        if Mengine.getLocale() == locale:
            # already set to this locale
            return

        if Mengine.hasLocale(locale) is False:
            Trace.log("System", 2, "Can't set locale to {} - not exists in game".format(locale))
            return

        # set locale can only work when current scene is None
        if Mengine.getCurrentScene() is None:
            Mengine.setLocale(locale)
        else:
            def __cbOnSceneRestartChangeLocale():
                Mengine.setLocale(locale)

            SceneManager.reloadCurrentScene(None, cb_removed=__cbOnSceneRestartChangeLocale)
