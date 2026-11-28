from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.core.api import call_service
from apps.core.responses import ok
from services import model_registry, price_service

from .models import PriceForecast
from .serializers import PriceForecastInputSerializer


class PriceOptionsAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["price"], summary="Commodities and markets available for forecasting")
    def get(self, request):
        return ok(call_service(price_service.options))


class PriceForecastAPI(APIView):
    throttle_scope = "ml"

    @extend_schema(responses=OpenApiTypes.OBJECT, request=PriceForecastInputSerializer, tags=["price"], summary="Forecast weekly mandi prices")
    def post(self, request):
        ser = PriceForecastInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        res = call_service(price_service.forecast, d["commodity"], d["market"], d["horizon_weeks"], d["history_weeks"])
        record_id = None
        if d["save"]:
            rec = PriceForecast.objects.create(
                user=request.user, commodity=res["commodity"], market=res["market"], horizon_weeks=res["horizon_weeks"],
                last_actual_date=res["last_actual"]["week"], last_actual_price=res["last_actual"]["price"],
                predicted_price=res["predicted_price"], trend=res["trend"], trend_pct=res["trend_pct"],
                forecast=res["forecast"], history=res["history"][-52:], model_name=res["model"]["name"],
                metrics=res["model"],
            )
            record_id = rec.id
        return ok({"record_id": record_id, **res}, status=201 if record_id else 200)


class PriceModelInfoAPI(APIView):
    @extend_schema(responses=OpenApiTypes.OBJECT, tags=["price"], summary="Price model comparison and evaluation")
    def get(self, request):
        meta = call_service(model_registry.read_metadata, "price_forecasting")
        keys = ["model_name", "version", "trained_at", "target", "selection_metric", "selected_beats_naive_on_validation",
                "split", "comparison", "test_one_step", "test_one_step_naive", "test_by_horizon", "test_per_commodity",
                "interval", "data", "max_horizon_weeks"]
        return ok({k: meta.get(k) for k in keys})
