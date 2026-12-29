"""REST API endpoints for downloads using Tastypie and Django REST Framework."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status, viewsets
from rest_framework.authentication import TokenAuthentication
from rest_framework.decorators import action
from rest_framework.response import Response
from tastypie import fields
from tastypie.constants import ALL, ALL_WITH_RELATIONS
from tastypie.exceptions import BadRequest
from tastypie.validation import Validation

from apps.downloads.models import OS, Release, ReleaseFile
from apps.downloads.serializers import OSSerializer, ReleaseFileSerializer, ReleaseSerializer
from apps.pages.api import PageResource
from pydotorg.drf import BaseAPIViewSet, BaseFilterSet, IsStaffOrReadOnly
from pydotorg.resources import GenericResource, OnlyPublishedAuthorization


class ReleaseFileValidation(Validation):
    """Tastypie validation for release-file URL relationships."""

    def is_valid(self, bundle, request=None):
        """Return validation errors for hydrated release-file writes."""
        if bundle.obj is None:
            return {}
        try:
            bundle.obj.clean()
        except DjangoValidationError as exc:
            return exc.message_dict
        return {}


class OSResource(GenericResource):
    """Tastypie resource for operating systems."""

    class Meta(GenericResource.Meta):
        """Meta configuration for OSResource."""

        queryset = OS.objects.all()
        resource_name = "downloads/os"
        fields = [
            "name",
            "slug",
            # The following fields won't show up in the response
            # because there is no 'User' relation defined in the API.
            # See 'ReleaseResource.release_page' for an example.
            "creator",
            "last_modified_by",
        ]
        filtering = {
            "name": ("exact",),
            "slug": ("exact",),
        }
        abstract = False


class ReleaseResource(GenericResource):
    """Tastypie resource for Python releases."""

    release_page = fields.ToOneField(PageResource, "release_page", null=True, blank=True)

    class Meta(GenericResource.Meta):
        """Meta configuration for ReleaseResource."""

        queryset = Release.objects.all()
        resource_name = "downloads/release"
        authorization = OnlyPublishedAuthorization()
        fields = [
            "name",
            "slug",
            "creator",
            "last_modified_by",
            "version",
            "is_published",
            "release_date",
            "pre_release",
            "release_page",
            "release_notes_url",
            "show_on_download_page",
            "is_latest",
        ]
        filtering = {
            "name": ("exact",),
            "slug": ("exact",),
            "is_published": ("exact",),
            "pre_release": ("exact",),
            "version": (
                "exact",
                "startswith",
            ),
            "release_date": (ALL,),
        }
        abstract = False


class ReleaseFileResource(GenericResource):
    """Tastypie resource for individual release files."""

    os = fields.ToOneField(OSResource, "os")
    release = fields.ToOneField(ReleaseResource, "release")

    class Meta(GenericResource.Meta):
        """Meta configuration for ReleaseFileResource."""

        queryset = ReleaseFile.objects.all()
        resource_name = "downloads/release_file"
        list_allowed_methods = ["get", "post", "delete"]
        validation = ReleaseFileValidation()
        fields = [
            "name",
            "slug",
            "creator",
            "last_modified_by",
            "os",
            "release",
            "description",
            "is_source",
            "url",
            "gpg_signature_file",
            "md5_sum",
            "sha256_sum",
            "filesize",
            "download_button",
            "sigstore_signature_file",
            "sigstore_cert_file",
            "sigstore_bundle_file",
            "sbom_spdx2_file",
        ]
        filtering = {
            "name": ("exact",),
            "slug": ("exact",),
            "os": ALL_WITH_RELATIONS,
            "release": ALL_WITH_RELATIONS,
            "description": ("contains",),
        }
        abstract = False

    def delete_list(self, request, **kwargs):
        """Delete release files only when scoped to a single release."""
        if set(request.GET) != {"release"} or len(request.GET.getlist("release")) != 1:
            msg = "Deleting release files requires exactly one 'release' filter."
            raise BadRequest(msg)
        return super().delete_list(request, **kwargs)


# Django Rest Framework


class OSViewSet(viewsets.ModelViewSet):
    """DRF viewset for CRUD operations on operating systems."""

    queryset = OS.objects.all()
    serializer_class = OSSerializer
    authentication_classes = (TokenAuthentication,)
    permission_classes = (IsStaffOrReadOnly,)
    filterset_fields = ("name", "slug")




class ReleaseFilter(BaseFilterSet):
    class Meta:
        model = Release
        fields = {
            "name" : ["exact"],
            "slug" : ["exact"],
            "is_published" : ["exact"],
            "pre_release" : ["exact"],
            "version" : ["exact"],
            "release_date" : ["exact"],
        }


class ReleaseViewSet(BaseAPIViewSet):
    """DRF viewset for CRUD operations on releases."""

    model = Release
    serializer_class = ReleaseSerializer
    authentication_classes = (TokenAuthentication,)
    permission_classes = (IsStaffOrReadOnly,)
    filterset_class = ReleaseFilter



class ReleaseFileFilter(BaseFilterSet):
    """Filter set for release file queries."""

    class Meta:
        """Meta configuration for ReleaseFileFilter."""

        model = ReleaseFile
        fields = {
            "name": ["exact"],
            "slug": ["exact"],
            "description": ["contains"],
            "os": ["exact"],
            "release": ["exact"],
        }


class ReleaseFileViewSet(viewsets.ModelViewSet):
    """DRF viewset for CRUD operations on release files."""

    queryset = ReleaseFile.objects.all()
    serializer_class = ReleaseFileSerializer
    authentication_classes = (TokenAuthentication,)
    permission_classes = (IsStaffOrReadOnly,)
    filterset_class = ReleaseFileFilter

    @action(detail=False, methods=["delete"])
    def delete_by_release(self, request):
        """Delete all release files associated with a given release."""
        release = request.query_params.get("release")
        if not release:
            return Response(status=status.HTTP_400_BAD_REQUEST)
        try:
            release_id = int(release)
        except ValueError:
            return Response(status=status.HTTP_400_BAD_REQUEST)
        # TODO: We can add support for pagination in the future.
        queryset = self.get_queryset().filter(release_id=release_id)
        # This calls 'mixins.DestroyModelMixin.perform_destroy()'.
        self.perform_destroy(queryset)
        return Response(status=status.HTTP_204_NO_CONTENT)
