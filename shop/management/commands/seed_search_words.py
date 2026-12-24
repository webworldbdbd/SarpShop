from django.core.management.base import BaseCommand
from shop.models import SearchWord

WORDS = """ghori/ghoree=ঘড়ি,watch,clock
alarm=অ্যালার্ম,alarm,clock
joota/juta/jutha=জুতা,shoe,shoes,sneaker
sandal/sendal=স্যান্ডেল,sandal
jama/jamaa=জামা,dress,shirt
shirt/sart=শার্ট,shirt
tshirt/t-shirt=টি-শার্ট,tshirt
pant/pent=প্যান্ট,pant,trouser
panjabi/punjabi=পাঞ্জাবি,panjabi
saree/shari/sari=শাড়ি,saree
orna/orna=ওড়না
burka/borka=বোরকা,burqa
hijab=হিজাব
topi/tupi=টুপি,cap
chosma/chashma=চশমা,glasses,sunglass
bag/byag=ব্যাগ,bag
backpack=ব্যাকপ্যাক,backpack
wallet/purse=ওয়ালেট,wallet,purse
belt=বেল্ট,belt
mobile/phone/fon=মোবাইল,phone,smartphone
charger/chargar=চার্জার,charger
cable/cabel=ক্যাবল,cable
cover/case/kovar=কভার,cover,case
protector=প্রটেক্টর,protector
earphone/earfon=ইয়ারফোন,earphone
headphone/headfon=হেডফোন,headphone
earbuds/airpods=ইয়ারবাড,earbuds,airpods
powerbank=পাওয়ার ব্যাংক,power bank
speaker/spikar=স্পিকার,speaker
torch/tarch=টর্চ,torch
bati/light/lait=বাতি,light,lamp
led=এলইডি,led
fan/fyan=ফ্যান,fan
heater/hitar=হিটার,heater
iron/istri=ইস্ত্রি,iron
blender=ব্লেন্ডার,blender
juicer=জুসার,juicer
cooker/kukar=কুকার,cooker
kettle/ketli=কেটলি,kettle
kodai/korai=কড়াই,pan
hari/handi=হাঁড়ি,pot
chamoch/chamach=চামচ,spoon
plate/pleat=প্লেট,plate
glass/glas=গ্লাস,glass
bottle/botol=বোতল,bottle
tiffin=টিফিন,lunch box
knife/churi=ছুরি,knife
kolom/pen/kalam=কলম,pen
khata/notebook=খাতা,notebook
pencil/pensil=পেনসিল,pencil
rong/colour/color=রং,color,colour
khelna/toy/toys=খেলনা,toy
gari/car=গাড়ি,car
putul/doll=পুতুল,doll
baby/bebi=বেবি,baby,শিশু
shishu/shisu=শিশু,baby,kids
diaper/daipar=ডায়াপার,diaper
feeder/fidar=ফিডার,feeder
cream/krim=ক্রিম,cream
lotion=লোশন,lotion
sabon/soap=সাবান,soap
shampoo/shampu=শ্যাম্পু,shampoo
perfume/attor/atar=পারফিউম,আতর,perfume
lipstick=লিপস্টিক,lipstick
facewash=ফেসওয়াশ,face wash
trimmer=ট্রিমার,trimmer
shaver/shevar=শেভার,shaver
chiruni=চিরুনি,comb
dumbbell/dambel=ডাম্বেল,dumbbell
yoga/joga=যোগ,yoga
ball/bol=বল,ball
bat=ব্যাট,bat
gift/gipht/upohar=গিফট,উপহার,gift
combo/kombo=কম্বো,combo
offer/ofar=অফার,offer
decor/dekor=ডেকর,decor
showpiece=শোপিস,showpiece
wall/dewal=দেয়াল,wall
table/tebil=টেবিল,table
chair/chair=চেয়ার,chair
bed/bichana=বিছানা,bed
pillow/balish=বালিশ,pillow
curtain/porda=পর্দা,curtain
towel/tawal=তোয়ালে,towel
shoe=জুতা,shoe
"""

class Command(BaseCommand):
    help = "Adds starter words so customers can search Bengali products in English letters"
    def handle(self, *args, **options):
        added = 0
        for line in WORDS.strip().splitlines():
            keys, meaning = line.split("=", 1)
            for key in keys.split("/"):
                if key and not SearchWord.objects.filter(word=key).exists():
                    SearchWord.objects.create(word=key, meaning=meaning)
                    added += 1
        self.stdout.write(f"{added} search word(s) added")
