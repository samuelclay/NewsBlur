import datetime

from django import forms
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.utils import translation
from django.utils.translation import gettext_lazy as _
from dns.resolver import NXDOMAIN, NoAnswer, NoNameservers, NoResolverConfiguration, query

from apps.profile.models import Profile, RNewUserQueue, blank_authenticate
from apps.profile.tasks import EmailNewUser
from apps.reader.models import Feature
from apps.social.models import MActivity
from apps.team import sso_policy
from apps.team.sso_accounts import closed_message_for
from utils import log as logging
from utils.languages import match_language


def _closed_account(candidates, password):
    """(the closed sentence, the account) for the account among candidates (LoginForm's accounts for what was typed, a
    User or not) whose right password was typed, when a team's single sign-on closed it (apps/team/sso_accounts.py),
    else (None, None). Asked only of an inactive account, which ModelBackend already refused, so an active one pays
    nothing."""
    for candidate in candidates:
        if isinstance(candidate, User) and not candidate.is_active and candidate.check_password(password):
            message = closed_message_for(candidate)
            if message is not None:
                return message, candidate
    return None, None


class LoginForm(forms.Form):
    username = forms.CharField(
        label=_("Username or Email"),
        # forms.py: the one field for a username or an email takes as much as an account's email holds (User.email),
        # read from the model so the two stay alike; a username past SignupForm's thirty characters finds no account.
        max_length=User._meta.get_field("email").max_length,
        widget=forms.TextInput(
            attrs={"tabindex": 1, "class": "NB-input", "placeholder": _("Username or email")}
        ),
        error_messages={"required": "Please enter a username."},
    )
    password = forms.CharField(
        label=_("Password"),
        widget=forms.PasswordInput(attrs={"tabindex": 2, "class": "NB-input", "placeholder": _("Password")}),
        required=False,
    )
    # error_messages={'required': 'Please enter a password.'})
    add = forms.CharField(required=False, widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        # forms.py: a sign in from one of the apps, whose refusal also says where the app keeps single sign-on.
        self.from_app = kwargs.pop("from_app", False)
        self.request = kwargs.pop("request", None)
        self.user_cache = None
        # forms.py: the closed account whose right password was typed, for the door to offer "Email me my sites"
        # (apps/team/sso_recovery.py closed_sites_key); None for every other refusal.
        self.closed_user = None
        super(LoginForm, self).__init__(*args, **kwargs)

    def clean(self):
        username = self.cleaned_data.get("username", "").lower()
        password = self.cleaned_data.get("password", "")

        if "@" in username:
            user = User.objects.filter(email=username)
            if not user:
                user = User.objects.filter(email__iexact=username)
        else:
            user = User.objects.filter(username=username)
            if not user:
                user = User.objects.filter(username__iexact=username)
        if user:
            user = user[0]
        if username and user:
            self.user_cache = authenticate(username=user.username, password=password)
            if self.user_cache is None:
                blank = blank_authenticate(user.username)
                if blank:
                    user.set_password(user.username)
                    user.save()
                self.user_cache = authenticate(username=user.username, password=user.username)
            if self.user_cache is None:
                email_user = User.objects.filter(email__iexact=username)
                if email_user:
                    email_user = email_user[0]
                    self.user_cache = authenticate(username=email_user.username, password=password)
                    if self.user_cache is None:
                        blank = blank_authenticate(email_user.username)
                        if blank:
                            email_user.set_password(email_user.username)
                            email_user.save()
                        self.user_cache = authenticate(
                            username=email_user.username, password=email_user.username
                        )
            if self.user_cache is None:
                # forms.py: the right password of an account a team's single sign-on closed reads why it signs nothing
                # in; a wrong one, and any other inactive account, read as before.
                closed, self.closed_user = _closed_account([user, email_user], password)
                if closed is not None:
                    raise forms.ValidationError(closed)
                logging.info(" ***> [%s] Bad Login" % username)
                raise forms.ValidationError(_("Whoopsy-daisy, wrong password. Try again."))
            # forms.py: asked only once the password proved the account, so a wrong password reads the same for every
            # account, and only someone who knew it is told the team signs in with single sign-on.
            refusal = sso_policy.sign_in_refusal(self.user_cache, "password")
            if refusal is not None:
                self.user_cache = None
                raise forms.ValidationError(refusal.message(app=self.from_app))
            from apps.team import auth_security

            totp_code = (
                self.data.get("totp_code")
                or self.data.get("two_factor_code")
                or self.data.get("otp")
                or self.data.get("login-totp_code")
            )
            sec_refusal = auth_security.check_sign_in_security(
                self.user_cache,
                request=self.request,
                method="password",
                totp_code=totp_code,
            )
            if sec_refusal is not None:
                self.user_cache = None
                raise forms.ValidationError(sec_refusal.message(app=self.from_app))
        elif username and not user:
            raise forms.ValidationError(_("That username is not registered. Please try again."))

        return self.cleaned_data

    def get_user_id(self):
        if self.user_cache:
            return self.user_cache.id
        return None

    def get_user(self):
        return self.user_cache


class SignupForm(forms.Form):
    use_required_attribute = False

    username = forms.RegexField(
        regex=r"^\w+$",
        max_length=30,
        widget=forms.TextInput(attrs={"class": "NB-input", "placeholder": _("Username")}),
        label=_("Username"),
        error_messages={
            "required": "Please enter a username.",
            "invalid": "Your username may only contain letters and numbers.",
        },
    )
    email = forms.EmailField(
        widget=forms.TextInput(
            attrs={"maxlength": 75, "class": "NB-input", "placeholder": _("Email address")}
        ),
        label=_("Email"),
        required=True,
        error_messages={"required": "Please enter an email."},
    )
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={"class": "NB-input", "placeholder": _("Password (optional)")},
            render_value=True,
        ),
        label=_("Password"),
        required=False,
    )
    # error_messages={'required': 'Please enter a password.'})

    def __init__(self, *args, **kwargs):
        # forms.py: a signup from one of the apps (apps/api/views.py), whose refusal also says where the app keeps
        # single sign-on, as LoginForm's does.
        self.from_app = kwargs.pop("from_app", False)
        self.request = kwargs.pop("request", None)
        # forms.py: the existing account clean proved by its password, which save signs in.
        self.proven_user = None
        super(SignupForm, self).__init__(*args, **kwargs)

    def clean_username(self):
        username = self.cleaned_data["username"]
        return username

    def clean_password(self):
        if not self.cleaned_data["password"]:
            return ""
        return self.cleaned_data["password"]

    def clean_email(self):
        email = self.cleaned_data.get("email", None)
        if email:
            email_exists = User.objects.filter(email__iexact=email).count()
            if email_exists:
                raise forms.ValidationError(_("Someone is already using that email address."))
            if any(
                [
                    banned in email
                    for banned in ["mailwire24", "mailbox9", "scintillamail", "bluemailboxes", "devmailing"]
                ]
            ):
                logging.info(
                    " ***> [%s] Spammer signup banned: %s/%s"
                    % (
                        self.cleaned_data.get("username", None),
                        self.cleaned_data.get("password", None),
                        email,
                    )
                )
                raise forms.ValidationError(_("Seriously, fuck off spammer."))
            try:
                domain = email.rsplit("@", 1)[-1]
                if not query(domain, "MX"):
                    raise forms.ValidationError(_("Sorry, that email is invalid."))
            except (NXDOMAIN, NoNameservers, NoAnswer):
                raise forms.ValidationError(_("Sorry, that email is invalid."))
            except NoResolverConfiguration as e:
                logging.info(f" ***> ~FRFailed to check spamminess of domain: ~FY{domain} ~FR{e}")
                pass
        return self.cleaned_data["email"]

    def clean(self):
        username = self.cleaned_data.get("username", "")
        password = self.cleaned_data.get("password", "")
        email = self.cleaned_data.get("email", None)

        exists = User.objects.filter(username__iexact=username).count()
        if exists:
            user_auth = authenticate(username=username, password=password)
            if not user_auth:
                raise forms.ValidationError(_("Someone is already using that username."))
            # forms.py: an existing username with its password signs that account in, so its team's Require single
            # sign-on is asked here, after the password, as LoginForm asks it (apps/team/sso_policy.py).
            refusal = sso_policy.sign_in_refusal(user_auth, "password")
            if refusal is not None:
                raise forms.ValidationError(refusal.message(app=self.from_app))
            from apps.team import auth_security

            sec_refusal = auth_security.check_sign_in_security(
                user_auth, request=self.request, method="password"
            )
            if sec_refusal is not None:
                raise forms.ValidationError(sec_refusal.message(app=self.from_app))
            self.proven_user = user_auth

        return self.cleaned_data

    def save(self, profile_callback=None, request=None):
        username = self.cleaned_data["username"]
        password = self.cleaned_data["password"]
        email = self.cleaned_data["email"]

        exists = User.objects.filter(username__iexact=username).count()
        if exists:
            # forms.py: the account clean proved, the same object its Require single sign-on was asked of, so signing
            # it in asks nothing again (apps/profile/session_index.py sign_in).
            user_auth = self.proven_user or authenticate(username=username, password=password)
            if not user_auth:
                raise forms.ValidationError(_("Someone is already using that username."))
            else:
                # forms.py: the account's own password signed it in, which is how its session is listed
                # (apps/profile/session_index.py).
                self.sign_in_method = "password"
                return user_auth

        self.sign_in_method = "signup"
        if not password:
            password = username

        new_user = User(username=username)
        new_user.set_password(password)
        if not getattr(settings, "AUTO_ENABLE_NEW_USERS", True):
            new_user.is_active = False
        new_user.email = email
        new_user.last_login = datetime.datetime.now()
        # forms.py records the language this signup arrived in, since the anonymous signup request never
        # reaches apps/profile/language.py:remember_device_language. One transaction holds back the trial
        # welcome email that create_profile queues on commit until the language is stored.
        with transaction.atomic():
            new_user.save()
            signup_language = match_language(translation.get_language() or "en") or "en"
            Profile.objects.filter(user=new_user).update(last_seen_language=signup_language)
            if request is not None:
                from apps.profile.language import record_signup_language

                record_signup_language(new_user, request)
        new_user = authenticate(username=username, password=password)
        new_user = User.objects.get(username=username)

        def finish_signup():
            # forms.py must not publish users that apps/api/social_auth.py may still roll back.
            from apps.static.acquisition import MUserAcquisition

            MUserAcquisition.record_signup(new_user.pk, request=request)
            MActivity.new_signup(user_id=new_user.pk)
            RNewUserQueue.add_user(new_user.pk)
            if new_user.email:
                EmailNewUser.delay(user_id=new_user.pk)
            if getattr(settings, "AUTO_PREMIUM_NEW_USERS", False):
                new_user.profile.activate_premium(record_acquisition=False)
            elif getattr(settings, "AUTO_ENABLE_NEW_USERS", False):
                new_user.profile.activate_free()

        transaction.on_commit(finish_signup)

        return new_user


class FeatureForm(forms.Form):
    use_required_attribute = False

    description = forms.CharField(required=True)

    def save(self):
        feature = Feature(
            description=self.cleaned_data["description"],
            date=datetime.datetime.utcnow() + datetime.timedelta(minutes=1),
        )
        feature.save()
        return feature
