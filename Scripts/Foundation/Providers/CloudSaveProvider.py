from Foundation.Providers.BaseProvider import BaseProvider


class CloudSaveProvider(BaseProvider):
    """Game Center and Google Play Games reply through onCloudSaveResult.

    Subscribe before sending a request. A reply can arrive during the call.
    """

    s_allowed_methods = ["read", "write", "delete", "cancel"]

    @staticmethod
    def read(slot, request_id, owner, interactive):
        """An empty owner allows the first read. Interactive reads may prompt for sign-in."""
        return CloudSaveProvider._call("read", slot, request_id, owner, interactive)

    @staticmethod
    def write(slot, request_id, owner, fingerprint, payload):
        """Use the last read's fingerprint to detect concurrent changes."""
        return CloudSaveProvider._call("write", slot, request_id, owner, fingerprint, payload)

    @staticmethod
    def delete(slot, request_id, owner):
        return CloudSaveProvider._call("delete", slot, request_id, owner)

    @staticmethod
    def cancel(request_id):
        """Stop further work where supported. An already submitted change can still finish."""
        if CloudSaveProvider.hasMethod("cancel") is False:
            return
        CloudSaveProvider._call("cancel", request_id)
