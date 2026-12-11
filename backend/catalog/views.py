from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from core.errors import bad_request, conflict, not_found

from . import store
from .serializers import PujaPatchSerializer, PujaWriteSerializer, valid_slug


def _public(p):
    return {k: v for k, v in p.items() if k not in ("created_at", "updated_at")}


class PujaListView(APIView):
    throttle_scope = "search"

    def get(self, request):
        category = request.query_params.get("category")
        if category and category not in ("puja", "ritual"):
            raise bad_request("invalid_category", "category must be 'puja' or 'ritual'")
        q = request.query_params.get("q", "")
        if len(q) > 100:
            raise bad_request("invalid_query", "q is too long")
        docs, source = store.search_pujas(q, category)
        return Response({"count": len(docs), "source": source, "results": [_public(p) for p in docs]})


class PujaDetailView(APIView):
    def get(self, request, slug):
        puja = store.get_puja(slug) if valid_slug(slug) else None
        if not puja:
            raise not_found("Puja not found")
        return Response(_public(puja))


class FestivalListView(APIView):
    def get(self, request):
        return Response({"results": store.list_festivals()})


class AdminPujaListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"results": store.list_pujas(include_inactive=True)})

    def post(self, request):
        s = PujaWriteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if store.get_puja(s.validated_data["slug"], include_inactive=True):
            raise conflict("slug_exists", "A puja with this slug already exists")
        store.save_puja(dict(s.validated_data))
        return Response(_public(store.get_puja(s.validated_data["slug"], include_inactive=True)), status=201)


class AdminPujaDetailView(APIView):
    permission_classes = [IsAdminUser]

    def patch(self, request, slug):
        if not valid_slug(slug) or not store.get_puja(slug, include_inactive=True):
            raise not_found("Puja not found")
        s = PujaPatchSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if not s.validated_data:
            raise bad_request("empty_update", "Nothing to update")
        store.save_puja({"slug": slug, **s.validated_data}, replace=False)
        return Response(_public(store.get_puja(slug, include_inactive=True)))
