from django.db.models import Avg, Count, Q
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.serializers import valid_slug
from core.errors import bad_request, not_found

from .models import Pandit
from .serializers import PanditAdminSerializer, PanditPublicSerializer


def eligible(puja_slug):
    """Active Pandits who perform this puja."""
    return Pandit.objects.filter(active=True, expertise__contains=[puja_slug])


class PanditListView(APIView):
    def get(self, request):
        slug = request.query_params.get("puja", "")
        if slug and not valid_slug(slug):
            raise bad_request("invalid_puja", "Unknown puja")
        qs = eligible(slug) if slug else Pandit.objects.filter(active=True)
        shown = Q(bookings__review__hidden=False)
        qs = qs.annotate(rating_average=Avg("bookings__review__rating", filter=shown),
                         rating_count=Count("bookings__review", filter=shown)).order_by("sort_order", "name", "id")
        return Response({"results": PanditPublicSerializer(qs, many=True).data})


class AdminPanditListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"results": PanditAdminSerializer(Pandit.objects.all(), many=True).data})

    def post(self, request):
        s = PanditAdminSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=201)


class AdminPanditDetailView(APIView):
    """Pandits are never deleted (bookings refer to them); set active=false instead."""
    permission_classes = [IsAdminUser]

    def patch(self, request, pandit_id):
        p = Pandit.objects.filter(pk=pandit_id).first()
        if not p:
            raise not_found("Pandit not found")
        s = PanditAdminSerializer(p, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)
