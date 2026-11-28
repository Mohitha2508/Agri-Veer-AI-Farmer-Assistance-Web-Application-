from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.farmers import history

from .builder import SOURCES, create_report
from .models import SavedReport


@login_required
def reports_page(request):
    sections = [(k, history.TYPES[k].label, list(m.objects.filter(user=request.user).order_by("-created_at")[:10]))
                for k, m in SOURCES.items()]
    return render(request, "reports.html", {
        "reports": SavedReport.objects.filter(user=request.user)[:30], "sections": sections, "active": "reports",
    })


@login_required
@require_POST
def report_create(request):
    # Each select is "latest" (default), "none" or a specific record id owned by the farmer.
    ids = {}
    for k, model in SOURCES.items():
        v = request.POST.get(f"{k}_id", "latest")
        if v.isdigit():
            ids[f"{k}_id"] = int(v)
        elif v != "none":
            latest = model.objects.filter(user=request.user).order_by("-created_at").first()
            ids[f"{k}_id"] = latest.id if latest else None
    rep = create_report(request.user, title=request.POST.get("title", "")[:150], notes=request.POST.get("notes", "")[:2000],
                        use_latest=False, **ids)
    messages.success(request, f"Report '{rep.title}' generated.")
    return redirect("reports:page")


@login_required
def report_download(request, pk):
    qs = SavedReport.objects.all() if request.user.is_staff else SavedReport.objects.filter(user=request.user)
    rep = get_object_or_404(qs, pk=pk)
    try:
        return FileResponse(rep.file.open("rb"), as_attachment=True, filename=f"agri-veer-report-{rep.id}.pdf",
                            content_type="application/pdf")
    except FileNotFoundError:
        raise Http404("Report file missing")


@login_required
@require_POST
def report_delete(request, pk):
    rep = get_object_or_404(SavedReport, pk=pk, user=request.user)
    rep.file.delete(save=False)
    rep.delete()
    messages.info(request, "Report deleted.")
    return redirect("reports:page")
