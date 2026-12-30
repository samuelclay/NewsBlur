import re

import requests
from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy

from apps.profile.models import MCustomStyling, MGiftCode, blank_authenticate, change_password
from apps.social.models import MSocialProfile
from apps.team.sso_recovery import account_for_address
from utils import json_functions as json
from vendor.zebra.forms import StripePaymentForm

PLANS = [
    ("newsblur-premium-36", mark_safe("$36 / year <span class='NB-small'>($3/month)</span>")),
    ("newsblur-premium-archive", mark_safe("$99 / year <span class='NB-small'>(~$8/month)</span>")),
    ("newsblur-premium-pro", mark_safe("$299 / year <span class='NB-small'>(~$25/month)</span>")),
]


class HorizRadioRenderer(forms.RadioSelect):
    """this overrides widget method to put radio buttons horizontally
    instead of vertically.
    """

    def render(self, name, value, attrs=None, renderer=None):
        """Outputs radios"""
        choices = "\n".join(["%s\n" % w for w in self])
        return mark_safe('<div class="NB-stripe-plan-choice">%s</div>' % choices)


class StripePlusPaymentForm(StripePaymentForm):
    def __init__(self, *args, **kwargs):
        email = kwargs.pop("email")
        plan = kwargs.pop("plan", "")
        super(StripePlusPaymentForm, self).__init__(*args, **kwargs)
        self.fields["email"].initial = email
        if plan:
            self.fields["plan"].initial = plan

    email = forms.EmailField(
        widget=forms.TextInput(attrs=dict(maxlength=75)), label=gettext_lazy("Email address"), required=False
    )
    plan = forms.ChoiceField(
        required=False, widget=forms.RadioSelect, choices=PLANS, label=gettext_lazy("Plan")
    )


class DeleteAccountForm(forms.Form):
    password = forms.CharField(
        widget=forms.PasswordInput(), label=gettext_lazy("Confirm your password"), required=False
    )
    confirm = forms.CharField(
        label=gettext_lazy('Type "Delete" to confirm'), widget=forms.TextInput(), required=False
    )

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super(DeleteAccountForm, self).__init__(*args, **kwargs)

    def clean_password(self):
        user_auth = authenticate(username=self.user.username, password=self.cleaned_data["password"])
        if not user_auth:
            user_auth = blank_authenticate(username=self.user.username)

        if not user_auth:
            raise forms.ValidationError(gettext_lazy("Your password doesn't match."))

        return self.cleaned_data["password"]

    def clean_confirm(self):
        if self.cleaned_data.get("confirm", "").lower() != "delete":
            raise forms.ValidationError(gettext_lazy('Please type "DELETE" to confirm deletion.'))

        return self.cleaned_data["confirm"]


class ForgotPasswordForm(forms.Form):
    email = forms.CharField(
        widget=forms.TextInput(), label=gettext_lazy("Your email address"), required=False
    )

    def __init__(self, *args, **kwargs):
        super(ForgotPasswordForm, self).__init__(*args, **kwargs)

    def clean_email(self):
        if not self.cleaned_data["email"]:
            raise forms.ValidationError(gettext_lazy("Please enter in an email address."))
        # forms.py: an account's own email, or the personal email a teammate confirmed (apps/team/sso_recovery.py),
        # finds its account; an address waiting for its link finds nothing, as any unknown address.
        if account_for_address(self.cleaned_data["email"]) is None:
            raise forms.ValidationError(gettext_lazy("No user has that email address."))

        return self.cleaned_data["email"]


class ForgotPasswordReturnForm(forms.Form):
    password = forms.CharField(
        widget=forms.PasswordInput(), label=gettext_lazy("Your new password"), required=False
    )


class AccountSettingsForm(forms.Form):
    use_required_attribute = False
    username = forms.RegexField(
        regex=r"^\w+$",
        max_length=30,
        widget=forms.TextInput(attrs={"class": "NB-input"}),
        label=gettext_lazy("username"),
        required=False,
        error_messages={"invalid": "Your username may only contain letters and numbers."},
    )
    email = forms.EmailField(
        widget=forms.TextInput(attrs={"maxlength": 75, "class": "NB-input"}),
        label=gettext_lazy("email address"),
        required=True,
        error_messages={"required": "Please enter an email."},
    )
    new_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "NB-input"}),
        label=gettext_lazy("password"),
        required=False,
    )
    # error_messages={'required': 'Please enter a password.'})
    old_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "NB-input"}),
        label=gettext_lazy("password"),
        required=False,
    )
    custom_js = forms.CharField(
        widget=forms.TextInput(attrs={"class": "NB-input"}), label="custom_js", required=False
    )
    custom_css = forms.CharField(
        widget=forms.TextInput(attrs={"class": "NB-input"}), label="custom_css", required=False
    )
    invoice_text = forms.CharField(widget=forms.Textarea, max_length=2000, required=False)
    send_emails = forms.BooleanField(required=False)
    notify_before_renewal = forms.BooleanField(required=False)

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super(AccountSettingsForm, self).__init__(*args, **kwargs)

    def clean_username(self):
        username = self.cleaned_data["username"]
        return username

    def clean_password(self):
        if not self.cleaned_data["password"]:
            return ""
        return self.cleaned_data["password"]

    def clean_email(self):
        return self.cleaned_data["email"]

    def clean(self):
        username = self.cleaned_data.get("username", "")
        new_password = self.cleaned_data.get("new_password", "")
        old_password = self.cleaned_data.get("old_password", "")
        email = self.cleaned_data.get("email", None)

        if username and self.user.username != username:
            try:
                User.objects.get(username__iexact=username)
            except User.DoesNotExist:
                pass
            else:
                raise forms.ValidationError(
                    gettext_lazy("This username is already taken. Try something different.")
                )

        if self.user.email != email:
            if email and User.objects.filter(email__iexact=email).count():
                raise forms.ValidationError(
                    gettext_lazy(
                        "This email is already being used by another account. Try something different."
                    )
                )

        if old_password or new_password:
            code = change_password(self.user, old_password, new_password, only_check=True)
            if code <= 0:
                raise forms.ValidationError(gettext_lazy("Your old password is incorrect."))

        return self.cleaned_data

    def save(self, profile_callback=None):
        username = self.cleaned_data["username"]
        new_password = self.cleaned_data.get("new_password", None)
        old_password = self.cleaned_data.get("old_password", None)
        email = self.cleaned_data.get("email", None)
        custom_css = self.cleaned_data.get("custom_css", None)
        custom_js = self.cleaned_data.get("custom_js", None)

        if username and self.user.username != username:
            change_password(self.user, self.user.username, username)
            self.user.username = username
            self.user.save()
            social_profile = MSocialProfile.get_user(self.user.pk)
            social_profile.username = username
            social_profile.save()

        self.user.profile.update_email(email)

        if old_password or new_password:
            change_password(self.user, old_password, new_password)

        MCustomStyling.save_user(self.user.pk, custom_css, custom_js)

        profile = self.user.profile
        preferences = json.decode(profile.preferences)
        original_preferences = preferences.copy()
        update_fields = []
        if "send_emails" in self.data and profile.send_emails != self.cleaned_data["send_emails"]:
            profile.send_emails = self.cleaned_data["send_emails"]
            update_fields.append("send_emails")
        if "notify_before_renewal" in self.data:
            preferences["notify_before_renewal"] = self.cleaned_data["notify_before_renewal"]
        if "invoice_text" in self.data:
            invoice_text = self.cleaned_data["invoice_text"]
            if invoice_text:
                preferences["invoice_text"] = invoice_text
            else:
                preferences.pop("invoice_text", None)
        if preferences != original_preferences:
            profile.preferences = json.encode(preferences)
            update_fields.append("preferences")
        if update_fields:
            profile.save(update_fields=update_fields)


class RedeemCodeForm(forms.Form):
    use_required_attribute = False
    gift_code = forms.CharField(widget=forms.TextInput(), label=gettext_lazy("Gift code"), required=True)

    def clean_gift_code(self):
        gift_code = self.cleaned_data["gift_code"]

        gift_code = re.sub(r"[^a-zA-Z0-9]", "", gift_code).lower()

        if len(gift_code) != 12:
            raise forms.ValidationError(gettext_lazy("Your gift code should be 12 characters long."))

        newsblur_gift_code = MGiftCode.objects.filter(gift_code__iexact=gift_code)

        if newsblur_gift_code:
            # Native gift codes
            newsblur_gift_code = newsblur_gift_code[0]
            return newsblur_gift_code.gift_code
        else:
            # Thinkup / Good Web Bundle
            req = requests.get("https://www.thinkup.com/join/api/bundle/", params={"code": gift_code})
            response = req.json()

            is_valid = response.get("is_valid", None)
            if is_valid:
                return gift_code
            elif is_valid == False:
                raise forms.ValidationError(gettext_lazy("Your gift code is invalid. Check it for errors."))
            elif response.get("error", None):
                raise forms.ValidationError(
                    "Your gift code is invalid, says the server: %s" % response["error"]
                )

        return gift_code
