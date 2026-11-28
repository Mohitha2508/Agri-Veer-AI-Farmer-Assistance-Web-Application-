import logging

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from . import security
from .forms import LoginForm, RegistrationForm

logger = logging.getLogger("agriveer.accounts")


@require_http_methods(["GET", "POST"])
def register_view(request):
    if request.user.is_authenticated:
        return redirect("farmers:dashboard")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Welcome to Agri Veer! Your farmer account has been created. Complete your profile below.")
        logger.info("New farmer registered: id=%s", user.id)
        return redirect("farmers:profile")
    return render(request, "accounts/register.html", {"form": form})


@require_http_methods(["GET", "POST"])
def login_view(request):
    if request.user.is_authenticated:
        return redirect("farmers:dashboard")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        ip = security.client_ip(request)
        if security.is_locked(email, ip):
            form.add_error(None, "Too many failed attempts. Please wait 15 minutes and try again.")
        else:
            user = authenticate(request, email=email, password=form.cleaned_data["password"])
            if user is None:
                security.record_failure(email, ip)
                form.add_error(None, "Invalid email or password.")
            else:
                security.reset(email, ip)
                login(request, user)
                nxt = request.GET.get("next")
                if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
                    return redirect(nxt)
                return redirect("core:admin_dashboard" if user.is_staff else "farmers:dashboard")
    return render(request, "accounts/login.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect("core:landing")
