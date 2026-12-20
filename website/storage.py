from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateDocumentStorage(FileSystemStorage):
    def __init__(self, location=None):
        super().__init__(location=location or settings.PRIVATE_MEDIA_ROOT)

    def url(self, name):
        raise ValueError("Private documents are only available through admin downloads.")


private_document_storage = PrivateDocumentStorage()
