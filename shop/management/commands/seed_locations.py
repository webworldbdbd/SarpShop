from django.core.management.base import BaseCommand
from shop.models import Location

DATA = {
 "Barishal": "Barguna Barishal Bhola Jhalokathi Patuakhali Pirojpur",
 "Chattogram": "Bandarban Brahmanbaria Chandpur Chattogram Cumilla Cox's_Bazar Feni Khagrachhari Lakshmipur Noakhali Rangamati",
 "Dhaka": "Dhaka Faridpur Gazipur Gopalganj Kishoreganj Madaripur Manikganj Munshiganj Narayanganj Narsingdi Rajbari Shariatpur Tangail",
 "Khulna": "Bagerhat Chuadanga Jashore Jhenaidah Khulna Kushtia Magura Meherpur Narail Satkhira",
 "Mymensingh": "Jamalpur Mymensingh Netrokona Sherpur",
 "Rajshahi": "Bogura Chapainawabganj Joypurhat Naogaon Natore Pabna Rajshahi Sirajganj",
 "Rangpur": "Dinajpur Gaibandha Kurigram Lalmonirhat Nilphamari Panchagarh Rangpur Thakurgaon",
 "Sylhet": "Habiganj Moulvibazar Sunamganj Sylhet",
}
KUSHTIA = ["Bheramara", "Daulatpur", "Khoksa", "Kumarkhali", "Kushtia Sadar", "Mirpur"]

def get(parent, name):
    return Location.objects.get_or_create(parent=parent, name=name)[0]

class Command(BaseCommand):
    help = "Add divisions, districts and Kushtia upazilas"
    def handle(self, *args, **options):
        for division, districts in DATA.items():
            parent = get(None, division)
            for name in districts.split():
                district = get(parent, name.replace("_", " "))
                if name == "Kushtia":
                    for upazila in KUSHTIA:
                        get(district, upazila)
        self.stdout.write("Locations ready")
