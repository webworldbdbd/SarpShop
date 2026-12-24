import cloudinary
import cloudinary.uploader
from django.core.files.storage import Storage

def kind(name):
    return "video" if name.lower().endswith((".mp4", ".webm")) else "image"

class CloudinaryStorage(Storage):
    """Image uploads go to Cloudinary. Credentials come from CLOUDINARY_URL."""
    def _save(self, name, content):
        r = cloudinary.uploader.upload(content, folder="sarpshop", resource_type=kind(name))
        return f'{r["public_id"]}.{r["format"]}'
    def exists(self, name):
        return False
    def url(self, name):
        media = cloudinary.CloudinaryVideo if kind(name) == "video" else cloudinary.CloudinaryImage
        return media(name).build_url(secure=True)
    def delete(self, name):
        cloudinary.uploader.destroy(name.rsplit(".", 1)[0], resource_type=kind(name))
