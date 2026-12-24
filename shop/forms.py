from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
import re
from .models import SavedAddress, ContactMessage, Order, PaymentMethod, Profile, Review

class L:
    """Lets a form speak Bengali or English."""
    def __init__(self, *args, lang="bn", **kwargs):
        self.en = lang == "en"
        super().__init__(*args, **kwargs)
    def tr(self, bn, en):
        return en if self.en else bn

class CheckoutForm(L, forms.ModelForm):
    phone = forms.CharField()
    coupon = forms.CharField(required=False, label="কুপন কোড")
    payment = forms.ChoiceField(label="পেমেন্ট")
    trx_id = forms.CharField(required=False, max_length=30, label="Transaction ID (বিকাশ/নগদ/রকেট হলে)")
    def __init__(self, *args, site, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["coupon"].label = self.tr("কুপন কোড", "Coupon code")
        self.fields["payment"].label = self.tr("পেমেন্ট", "Payment")
        self.fields["payer_number"].label = self.tr("যে নম্বর থেকে টাকা পাঠিয়েছেন", "Number you sent the money from")
        self.fields["payer_number"].required = False
        self.fields["trx_id"].label = self.tr("Transaction ID (বিকাশ/নগদ/রকেট হলে)", "Transaction ID (for bKash / Nagad / Rocket)")
        self.methods = list(PaymentMethod.objects.filter(active=True).order_by("order"))
        self.fields["payment"].choices = [("COD", self.tr("ক্যাশ অন ডেলিভারি", "Cash on delivery"))] + [(x.name, x.name) for x in self.methods]
    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if not re.match(r"^(\+?88)?01[3-9]\d{8}$", phone):
            raise forms.ValidationError(self.tr("সঠিক মোবাইল নম্বর দিন।", "Enter a valid mobile number."))
        return phone
    def clean(self):
        d = super().clean()
        if d.get("payment") == "COD": d["trx_id"] = ""
        else:
            t = d.get("trx_id", "").strip().upper()
            d["trx_id"] = t
            if not t or Order.objects.filter(trx_id=t).exists():
                self.add_error("trx_id", self.tr("সঠিক ও নতুন Transaction ID দিন।", "Enter a valid, unused Transaction ID."))
        if d.get("payment") == "COD":
            d["payer_number"] = ""
        else:
            payer = re.sub(r"\D", "", d.get("payer_number") or "")[-11:]
            if not re.match(r"^01[3-9]\d{8}$", payer):
                self.add_error("payer_number", self.tr("যে নম্বর থেকে টাকা পাঠিয়েছেন তা দিন।", "Enter the number you sent the money from."))
            d["payer_number"] = payer
        return d
    class Meta:
        model = Order
        fields = ["name", "phone", "email", "division", "district", "area", "union", "address", "note", "payment", "payer_number", "trx_id"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}

class ReviewForm(L, forms.ModelForm):
    class Meta:
        model = Review
        fields = ["rating", "text"]
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rating"].label = self.tr("রেটিং", "Rating")
        self.fields["text"].label = self.tr("আপনার মতামত", "Your review")

class RegisterForm(L, UserCreationForm):
    email = forms.EmailField()
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].label = "Email"
    class Meta(UserCreationForm.Meta):
        fields = ("username", "email")
    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(self.tr("এই ইমেইল আগে ব্যবহার হয়েছে।", "This email is already used."))
        return email

class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["name", "phone", "district", "area", "address"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}

class ContactForm(L, forms.ModelForm):
    class Meta:
        model = ContactMessage
        fields = ["name", "phone", "message"]
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].label = self.tr("নাম", "Name")
        self.fields["phone"].label = self.tr("ফোন", "Phone")
        self.fields["message"].label = self.tr("বার্তা", "Message")

class AddressForm(L, forms.ModelForm):
    class Meta:
        model = SavedAddress
        fields = ["label", "name", "phone", "division", "district", "area", "union", "address"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3})}
    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if not re.match(r"^(\+?88)?01[3-9]\d{8}$", phone):
            raise forms.ValidationError(self.tr("সঠিক মোবাইল নম্বর দিন।", "Enter a valid mobile number."))
        return phone
