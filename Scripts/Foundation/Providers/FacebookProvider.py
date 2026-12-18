from Foundation.Providers.BaseProvider import BaseProvider

class FacebookProvider(BaseProvider):
    s_allowed_methods = [
        "getAccessToken"
        , "isLoggedIn"
        , "performLogin"
        , "shareLink"
        , "logout"
        , "getUser"
        , "getProfilePictureLink"
        , "getProfileUserPictureLink"
    ]

    @staticmethod
    def __scopeIsLoggedIn(source):
        return source.addIfTask(FacebookProvider.isLoggedIn)

    @classmethod
    def getTaskSourceInjections(cls):
        return (
            ("addFacebookProviderGetProfileUserPictureLink", "TaskFunction", dict(Fn=cls.getProfileUserPictureLink)),
            ("addFacebookProviderIsLoggedIn", cls.__scopeIsLoggedIn, {}),
        )

    @staticmethod
    def _setDevProvider():
        from Foundation.Providers.DummyFacebook import DummyFacebook
        DummyFacebook.setProvider()

    @staticmethod
    def getConfigShareLink():
        return Mengine.getConfigString("Facebook", "ShareLink", "https://www.wonderland-games.com")

    @staticmethod
    def getAccessToken():
        return FacebookProvider._call("getAccessToken")

    @staticmethod
    def isLoggedIn():
        return FacebookProvider._call("isLoggedIn")

    @staticmethod
    def _isLoggedInNotFoundCb():
        Trace.log("Provider", 0, "No provider for isLoggedIn!!!!")
        return False

    @staticmethod
    def performLogin(permissions=('email', 'public_profile'), _cb_success=None, _cb_cancel=None, _cb_error=None):
        return FacebookProvider._call("performLogin", permissions, _cb_success, _cb_cancel, _cb_error)

    @staticmethod
    def shareLink(link=None, msg='', _cb_success=None, _cb_cancel=None, _cb_error=None):
        if link is None:
            link = FacebookProvider.getConfigShareLink()
        return FacebookProvider._call("shareLink", link, msg, _cb_success, _cb_cancel, _cb_error)

    @staticmethod
    def logout(_cb_success=None, _cb_error=None):
        return FacebookProvider._call("logout", _cb_success, _cb_error)

    @staticmethod
    def getUser(_cb_success=None, _cb_error=None):
        return FacebookProvider._call("getUser", _cb_success, _cb_error)

    @staticmethod
    def getProfilePictureLink(type_parameter="large", _cb_success=None, _cb_error=None):
        return FacebookProvider._call("getProfilePictureLink", type_parameter, _cb_success, _cb_error)

    @staticmethod
    def getProfileUserPictureLink(user_id, type_parameter="large", _cb_success=None, _cb_error=None):
        return FacebookProvider._call("getProfileUserPictureLink", user_id, type_parameter, _cb_success, _cb_error)
