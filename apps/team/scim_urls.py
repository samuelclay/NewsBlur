"""SCIM 2.0 for a Premium Team Enterprise team's identity provider, included at ^scim/v2/ in newsblur_web/urls.py
(apps/team/scim.py). Every path matches with or without a trailing slash, since a provider's PUT, PATCH or DELETE can't
follow CommonMiddleware's redirect to add one, and any other path under it answers in SCIM's shape."""

from django.conf.urls import url

from apps.team import scim

urlpatterns = [
    url(r"^ServiceProviderConfig/?$", scim.service_provider_config, name="scim-service-provider-config"),
    url(r"^ResourceTypes/?$", scim.resource_types, name="scim-resource-types"),
    url(r"^ResourceTypes/(?P<name>[^/]+)/?$", scim.resource_types, name="scim-resource-type"),
    url(r"^Schemas/?$", scim.schemas, name="scim-schemas"),
    url(r"^Schemas/(?P<urn>[^/]+)/?$", scim.schemas, name="scim-schema"),
    url(r"^Users/?$", scim.users, name="scim-users"),
    url(r"^Users/(?P<scim_id>[^/]+)/?$", scim.user, name="scim-user"),
    url(r"^Groups(?:/.*)?$", scim.groups, name="scim-groups"),
    url(r"^.*$", scim.unknown, name="scim-unknown"),
]
