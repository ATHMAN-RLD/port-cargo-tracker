from django.conf import settings
from django.http import Http404
from django.urls import include, path, re_path
from django.views.static import serve
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("vessels", views.VesselViewSet)
router.register("berths", views.BerthViewSet)
router.register("vessel-calls", views.VesselCallViewSet)
router.register("yard-slots", views.YardSlotViewSet)
router.register("tariffs", views.TariffViewSet)
router.register("containers", views.ContainerViewSet)
router.register("gate-events", views.GateEventViewSet)
router.register("invoices", views.InvoiceViewSet)
router.register("payments", views.PaymentViewSet)



def dev_media(request, path):
    """Shows uploaded photos, while developing only (DEBUG on).

    The address is /api/media/..., so the React dev server's existing /api
    proxy already passes it through. With DEBUG off (a real server) this
    answers 404: a real server should serve these files itself.
    """
    if not settings.DEBUG:
        raise Http404("Media files are served by the web server in production.")
    return serve(request, path, document_root=settings.MEDIA_ROOT)


urlpatterns = [
    re_path(r"^media/(?P<path>.*)$", dev_media),
    path("", include(router.urls)),
] 